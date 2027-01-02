import threading
import time
from threading import Thread
import redis

from PyQt5.QtNetwork import QTcpServer, QTcpSocket
from PyQt5.QtCore import pyqtSignal, QObject, Qt, QTimer
from werkzeug.security import generate_password_hash, check_password_hash

from data.teams import TIER_RANK, tier_mismatch_notice
from session.game import Game
from ui.setup_choices import apply_team_wire_to_my_player, parse_team_wire
from ui.ui_player import myPlayer

from net.ids import Signal

from net import protocol
from session.human import Person
from session.session import Session

WAIT, START, END= 0,1,2
DISCONNECT, READY = 0,1
ASKS = (Signal.Move, Signal.Switch, Signal.Switch_in_turn)      # what a seat is asked for through the wire
class ServerSignals(QObject):
    new_message = pyqtSignal(str)
    status_updated = pyqtSignal(str)


# how long a disconnected seat is waited for before its game moves on (seconds)
RECONNECT_SECONDS = 120


class Server(QTcpServer):
    # What wants a line written to a client, be it a game's thread (every log line and every
    # state), or the thread of the event loop itself: ``_write`` does it on the thread of the
    # event loop, which owns the clients' sockets, in the order asked.
    # A QTcpSocket is a QObject and is to be used on its own thread only: written to from a
    # game's thread, a socket's notifiers were changed under the event loop's feet, Qt warned
    # ("Socket notifiers cannot be enabled or disabled from another thread"), and now and
    # then the event loop crashed or turned for ever.  The thread of the event loop is made to
    # queue its own lines too: written at once, they overtook what a game's thread had asked
    # for a moment before, and a client was asked for a move after it was told the battle
    # was over.
    #
    # The wire is the online protocol, version 2 (``net/protocol.py``, ``docs/ONLINE_PROTOCOL.md``): one frame of
    # JSON a line.  What the game tells a seat is made a frame of, numbered and kept (``Outgoing``: a client that
    # comes back is given what it missed), by the thread that sends; the thread of the event loop writes it.  What a
    # client writes is read on the thread of the event loop, where its login is dealt with too: no thread per
    # connection any more, and a login that comes late is seated all the same (former PENDING_ISSUES 91).
    _writing = pyqtSignal(object, bytes)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._writing.connect(self._write, Qt.QueuedConnection)
        self.signals = ServerSignals()
        self.clients = []
        # {socket:client_key}
        self.client_key = {}
        # {socket:Lines}: the ends of the frames not whole yet
        self._reading = {}
        # {game_id:game}
        self.games = {}
        # {game_id:[socket0,socket1]}
        self.game_clients = {}
        self.game_status = []
        # {queue_tier_or_None: Game}: one waiting game per matchmaking tier (pending issues 89, 163)
        self.waiting_games = {}
        # {client_key:{'game_id':,'uid':,'status':,'wire':,'socket':}} -- ``wire`` is what the seat was sent
        # (``protocol.Outgoing``), kept after the battle is gone
        self.game_players = {}
        self.game_id = 0
        # {username:password}
        # username = client_key
        self.online_users = []
        # the game that waits for its second client: taken by one login at a time (``_waiting_lock``)
        self._waiting_lock = threading.Lock()
        # A seat's socket and what it was sent: the thread of the battle writes them (``send_message``), the thread
        # of the event loop replaces them when a client comes back (``verify_client``).  One at a time: a state sent
        # in between used to be lost.
        self._seats_lock = threading.Lock()

        # 在启动监听前由 connect_redis 赋值；启动前会 ping 测试
        self.redis_client = None
        self.lock = threading.Lock()
        self.log_counter_key = "log_counter"
        self.pending_team_wire = {}
        self.last_team_wire = {}
        # {game_id:(name0,name1)}: the seat names of games no longer on the books, kept for the
        # session that records their result a moment after they are gone (issues 154, 167)
        self.ended_names = {}

    def connect_redis(self, host='127.0.0.1', port=6380):
        """创建 Redis 连接并 ping；失败时抛出 redis 异常。"""
        client = redis.Redis(
            host=host,
            port=int(port),
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        client.ping()
        self.redis_client = client

    def __del__(self):
        pass

    def stop(self):
        """What ends this server: the listener is closed, the battles on are ended and the book
        is cleared (``flush_server``), and the clients still connected are disconnected.  Call
        it while the event loop runs: a client's socket says that it went in a slot of the
        server (``client_disconnected``), and a socket that is still connected when the server
        is deleted says so to a server that is gone, which ends the process (PyQt5)."""
        self.close()
        sockets = list(self.clients)
        self.flush_server()
        for socket in sockets:
            socket.disconnectFromHost()

    def flush_server(self):
        self.clients = []
        self.client_key = {}
        self.game_temp = self.games
        # over a copy: told that it is over, the thread of a battle takes it off the list a
        # moment later (remove_game) while this is still going through it, which raised
        # RuntimeError in a slot of the server
        for game in list(self.games.values()):
            game.force_end(False)
            session = getattr(game, 'session', None)
            if session is not None:
                session.cancel()              # what plays it is woken; it winds the battle up where it looks next
        print('All games forced end since server close.')
        # the sessions record their results as they wind theirs up: the seats' names stay
        # readable for them (issues 154, 167)
        self.ended_names.update({gid: (game.get_player(0).name, game.get_player(1).name)
                                 for gid, game in self.games.items()
                                 if len(game.players) >= 2})
        self.games = {}
        self.game_clients = {}
        self.game_status = []
        self.waiting_games = {}
        self.game_players = {}
        self.game_id = 0
        self.pending_team_wire.clear()
        self.last_team_wire.clear()

    def create_redis_user(self,user_id, pwd):
        print(f'[Redis]Start create user: {user_id}')
        user_key = f"user:{user_id}"
        hashed_pwd = generate_password_hash(pwd)
        created = self.redis_client.hmset(
            user_key,
            mapping={
                "pwd": hashed_pwd,
                "win": 0,
                "total": 0
            }
        )
        if created:
            logs_key = f"logs:{user_id}"
            self.redis_client.delete(logs_key)
            print(f'[Redis]Finish create user: {user_id}')
            return True
        print(f'[Redis]Failed create user: {user_id}')
        return False

    def update_redis_result(self,user_id, win, log_id):
        # update win loss
        user_key = f"user:{user_id}"
        if win:
            self.redis_client.hincrby(user_key,'win',win)
        self.redis_client.hincrby(user_key, 'total', 1)
        # save log
        log_key = f"logs:{user_id}"
        self.redis_client.rpush(log_key,log_id)

    def get_redis_user(self,user_id):
        print(f'[Redis]Start find user: {user_id}')
        user_key = f"user:{user_id}"

        user_data = self.redis_client.hgetall(user_key)
        if user_data:
            print(f'[Redis]Find user: {user_id}')
            return user_data['pwd']
        print(f'[Redis]Not found user: {user_id}')
        return None

    def game_end(self,game_id,win_loss,log):
        log_id = self.redis_client.incr(self.log_counter_key)

        # 存储日志内容
        log_key = f"log:{log_id}"
        self.redis_client.set(log_key, log)

        # The game can be off the books while this records it: a client that disconnects right at the
        # end has its seat taken and the game removed (remove_game) before the session gets here, and
        # a server that stops (flush_server) clears the games while the sessions wind theirs up
        # (issues 154, 167).  Both seats' names are kept for this moment: the second seat's result is
        # recorded all the same, and the session's thread does not die of a KeyError.
        game = self.games.get(game_id)
        if game is not None:
            names = (game.get_player(0).name, game.get_player(1).name)
        else:
            names = self.ended_names.pop(game_id, None)
        if names is None:
            print(f'game_end: game {game_id} is gone and its seats unknown; the log is kept (log:{log_id})')
            return
        self.update_redis_result(names[0], win_loss[0], log_id)
        self.update_redis_result(names[1], win_loss[1], log_id)
        self.ended_names.pop(game_id, None)       # recorded: the kept copy has done its work

    def create_game(self):
        """A battle for the next client: listed here and played by nobody until its second client is seated
        (``start_session``)."""
        self.game_id += 1
        game_id = self.game_id
        game = Game(self.game_id,'online')
        game.set_server(self)
        self.games[game_id] = game
        self.game_clients[game_id]=[]
        return game

    def start_session(self, game):
        """The second client of ``game`` is seated: from here a session plays the battle (``session/session.py``) on a
        thread of its own.  Both seats are persons whose answers come through the sockets: an answer names the request
        it answers, and one that does not name the seat's open request is neither taken nor kept (``_answered``; since
        the online protocol, version 2).  What the game tells a seat is written to its client here, made a frame of as
        it always went (``_seat_is_told``); what a client writes is handed to the session; the session counts the result
        and tells Redis.  Between two events the session looks for a surrender, which the thread of the event loop
        handed in before (docs/plans/STAGE4_SESSION.md, section 4d).  ``game.thread`` is the thread of the
        session.  A battle whose seat was taken out between the seating and here is over already and was told so then
        (``remove_player``): no session is started for it."""
        agents = [Person(), Person()]
        session = Session(game, agents, games=1, between_events=True)
        game.session = session
        for seat in (0, 1):
            told, ended = self._seat_is_told(game, seat)
            session.subscribe(told, seat, ended)
        if game.end:
            return
        session.start()
        game.thread = session.thread

    def _seat_is_told(self, game, seat):
        """``(told, ended)`` for seat ``seat`` of ``game`` (``Session.subscribe``), called on the thread of the session.
        ``told``: the game sent the seat a message -- the client is written it as a frame, as ``Game.send_log`` and
        ``Game.update`` wrote it themselves while the thread of the battle played.  ``ended``: the session wound the
        game up -- the last frame of the seat's stream says how it ended, when the frame of its end did not know yet
        (``_outcome_told``)."""
        def told(message, seat=seat):
            self.send_message(message, game.game_id, seat)

        def ended(outcome, seat=seat):
            self._outcome_told(game.game_id, seat, outcome)
        return told, ended

    def _outcome_told(self, game_id, uid, outcome):
        """The session of battle ``game_id`` wound its game up with ``outcome``: seat ``uid`` is sent an ``end`` frame
        that names it -- unless the ``end`` it was sent already does.  By then the battle may be off the server
        (``remove_game`` runs in ``force_end``, before the session tells its subscribers): the seat is found by name."""
        with self._seats_lock:
            for name, seat in list(self.game_players.items()):
                if seat['game_id'] == game_id and seat['uid'] == uid:
                    wire, client = seat['wire'], seat.get('socket')
                    if client is not None and wire.outcome != protocol.outcome_json(outcome):
                        self._writing.emit(client, wire.add(protocol.end(outcome)))

    @property
    def game_waiting(self):
        """Backwards-compatible view of the per-tier waiting queues (``waiting_games``):
        prefers the untiered legacy queue if present, else the first waiting game, else None."""
        if None in self.waiting_games:
            return self.waiting_games[None]
        for game in self.waiting_games.values():
            if game is not None:
                return game
        return None

    @game_waiting.setter
    def game_waiting(self, game):
        """Backwards-compatible setter for tests that inspect or reset ``server.game_waiting`` directly."""
        self.waiting_games.clear()
        if game is not None:
            self.waiting_games[getattr(game, 'match_tier', None)] = game

    def remove_game(self,game_id):
        # A battle can be ended from two threads at once, its own and the one that takes a
        # seat out: whoever comes second finds it gone.  The session records the result a
        # moment from now: the seats' names stay readable for it (issues 154, 167).
        game = self.games.get(game_id)
        if game is not None and len(game.players) >= 2:
            self.ended_names[game_id] = (game.get_player(0).name, game.get_player(1).name)
        with self._waiting_lock:
            waiting_games = getattr(self, 'waiting_games', None)
            if waiting_games is not None:
                for key, waiting in list(waiting_games.items()):
                    if waiting is not None and getattr(waiting, 'game_id', None) == game_id:
                        del waiting_games[key]
        self.games.pop(game_id, None)
        self.game_clients.pop(game_id, None)
        print('remove game:',game_id)

    def gen_client_key(self,socket):
        #client_key = socket.peerAddress().toString() + str(socket.peerPort())
        #client_key = socket.socketDescriptor()
        if socket not in self.client_key:
            return None
        client_key = self.client_key[socket]
        return client_key

    def remove_player_timeout(self, client_key):
        client_info = self.game_players.get(client_key)
        if client_info is None:
            return                     # dealt with meanwhile: a rematch, or the server being stopped (flush_server)
        # get game_id and uid
        game_id,uid=client_info['game_id'],client_info['uid']
        game = self.games.get(game_id)
        if game is None:
            # The battle is over and gone: there is nothing to come back to.  (This used to
            # raise KeyError in the thread for every client that left after its battle.)
            del(self.game_players[client_key])
            return
        # wait for the client to come back if the battle is on: a line when the wait begins and
        # one when it ends in the seat gone (pending issue 168: a line a second was 120 lines a
        # seat, over half of one acceptance log)
        if game.get_status() == START:
            print(client_key, 'disconnected: waiting', RECONNECT_SECONDS, 's for reconnect')
            came_back = False
            for _ in range(RECONNECT_SECONDS):
                info = self.game_players.get(client_key)
                if info is None or info['status'] != DISCONNECT:
                    came_back = True           # back again, or the server being stopped (flush_server) cleared the seats
                    break
                time.sleep(1)
            if not came_back:
                print(client_key, 'did not come back')

        # if client status DISCONNECT, delete client
        if self.game_players.get(client_key, {'status': READY})['status'] == DISCONNECT:
            was_waiting = game.get_status() == WAIT and len(game.players) <= 1 and (
                getattr(game, 'session', None) is None or not getattr(game.session, 'running', False)
            )
            # remove player from game
            try:
                game.remove_player(uid)
            finally:
                # delete client player info, whatever the game did: a seat that stays here
                # makes the next login of that name a reconnect to a battle that is gone,
                # and the client then waits for ever
                self.game_players.pop(client_key, None)
                if was_waiting:
                    # Pending issue 163: clean up the disconnected socket from game_clients and remove
                    # an empty waiting game from the tier queue so the next two players pair cleanly.
                    with self._waiting_lock:
                        if game_id in self.games and game.get_status() == WAIT and (
                            getattr(game, 'session', None) is None or not getattr(game.session, 'running', False)
                        ):
                            self.game_clients[game_id] = [
                                self.game_players[p.name]['socket']
                                for p in game.players
                                if p.name in self.game_players and self.game_players[p.name].get('socket') is not None
                            ]
                            queue_keys = [k for k, v in self.waiting_games.items() if v is game]
                            queue_tier = queue_keys[0] if queue_keys else getattr(game, 'match_tier', None)
                            if len(game.players) == 0:
                                if queue_tier in self.waiting_games and self.waiting_games[queue_tier] is game:
                                    del self.waiting_games[queue_tier]
                                self.games.pop(game_id, None)
                                self.game_clients.pop(game_id, None)
                            elif len(game.players) == 1:
                                self.waiting_games[queue_tier] = game

    # if a player disconnect after a game start, wait 300s until deletion
    # else, just remove player
    def remove_player(self, socket):
        client_key = self.gen_client_key(socket)
        # (A KeyError here is an exception in a Qt slot, and PyQt5 ends the process on one.)
        if client_key is None or client_key not in self.game_players:
            return                  # not logged in, or its seat was cleared already (the server being stopped: flush_server)
        # set client status DISCONNECT
        self.game_players[client_key]['status'] = DISCONNECT
        print('start remove')
        thread = Thread(target=self.remove_player_timeout, args=(client_key,))
        thread.start()


    def incomingConnection(self, socketDescriptor):
        client_socket = QTcpSocket(self)
        client_socket.setSocketDescriptor(socketDescriptor)
        self.clients.append(client_socket)
        self._reading[client_socket] = protocol.Lines(protocol.MAX_CLIENT_FRAME)

        client_socket.readyRead.connect(lambda: self.read_client(client_socket))
        client_socket.disconnected.connect(lambda: self.client_disconnected(client_socket))

        print('connect')
        # a connection is to say its login within ``LOGIN_WAIT`` seconds: one that says nothing is closed (it used to
        # sit on the port with no name for ever, and a client whose login came late was seated never: former PENDING_ISSUES 91)
        QTimer.singleShot(int(protocol.LOGIN_WAIT * 1000), lambda: self._closed_if_silent(client_socket))

    def _closed_if_silent(self, socket):
        """``LOGIN_WAIT`` went by and ``socket`` sent no login frame: it is closed."""
        if socket in self.clients and socket not in self.client_key:
            print('close a connection that sent no login')
            socket.close()

    def _enqueue_client(self, client_key, client_socket, wire, *, rematch=False):
        """Validate ``wire`` tier rules and seat ``client_key`` in the waiting game for its
        matchmaking tier (pending issues 89, 163).  Returns True when seated, False if refused.

        Under ``_waiting_lock``, ``waiting_games[queue_tier]`` is cleared ONLY once the game has
        two players (len == 2), so an empty or single-seat waiting game never strands the next
        two players in separate games.
        """
        parsed = parse_team_wire(wire, strict=True)
        if parsed['error'] is not None:
            if rematch:
                self._writing.emit(client_socket, protocol.encode(protocol.notice(parsed['error'])))
            else:
                reason = 'tier' if (parsed['team_tier'] in TIER_RANK and parsed['match_tier'] in TIER_RANK) else 'login'
                self._turn_away(client_socket, reason, client_key, detail=parsed['error'])
            return False

        queue_tier = parsed['match_tier']
        with self._waiting_lock:
            game = self.waiting_games.get(queue_tier)
            if (game is None or game.game_id not in self.games or getattr(game, 'end', False)
                    or game.get_status() != WAIT or len(game.players) >= 2):
                self.waiting_games.pop(queue_tier, None)
                game = self.create_game()
                game.match_tier = queue_tier
                if queue_tier is not None:
                    game._fixed_match_tier = queue_tier
                self.waiting_games[queue_tier] = game
            uid = game.add_player(player=None, name=client_key)
            seats = self.game_clients[game.game_id]
            while len(seats) < uid:
                seats.append(None)
            if uid < len(seats):
                seats[uid] = client_socket
            else:
                seats.append(client_socket)
            if len(game.players) == 2:          # both clients are here: the battle is played from now
                self.waiting_games.pop(queue_tier, None)
                self.start_session(game)

        self.game_players[client_key] = {
            'uid': uid,
            'game_id': game.game_id,
            'status': READY,
            'wire': protocol.Outgoing(),
            'socket': client_socket,
        }
        self.last_team_wire[client_key] = wire
        self._writing.emit(client_socket, protocol.encode(protocol.hello(game.game_id, uid)))
        pl = self.games[game.game_id].get_player(uid)
        if isinstance(pl, myPlayer):
            apply_team_wire_to_my_player(pl, wire)
        else:
            pl._team_configured = True
        mismatch = tier_mismatch_notice(parsed['team_tier'], parsed['match_tier'])
        if mismatch:
            self._writing.emit(client_socket, protocol.encode(protocol.notice(mismatch)))
        return True

    def verify_client(self,client_socket, game=None, seq=None):
        """A client logged in as ``self.client_key[client_socket]``: it is given a seat, or the seat it had.  Called on
        the thread of the event loop, as soon as the login frame came.

        One that comes back to its seat (``game_players`` has its name) is given what it missed: the frames kept of
        what its seat was sent since it dealt with frame ``seq`` of battle ``game`` (all that was kept when it names
        another battle or none), and then a ``resume``: the request open for its seat and whether it answered it.  Of
        the ``request`` frames only the one of the ask it is still waited for is given again (``protocol.waited_for``):
        the asks it answered are not, as a window keeps what it was asked last until a message says otherwise and
        the ``resume`` of a seat that answered says nothing of an ask (a page that was reloaded after it answered used
        to be asked again).
        The seat gets its new socket under the lock in which a battle sends to it (``send_message``): what was sent before
        is among the frames it is given again, what comes after goes to the new socket; in between it used to be
        dropped, and the client came back to the state from before it left.  The battle may be over and off the server
        (``remove_game``) while the client was away: then there is no socket of a seat to put it into; it keeps its
        place (a rematch is how it goes on, as for a client that stayed) and is given the end of its battle.

        A new client is put into the game that waits for its second client, or makes one, and told its battle and seat
        (``hello``)."""
        client_key = self.gen_client_key(client_socket)
        print('new connect client_key',client_key)
        if client_key is None:
            return                  # it was turned away since (not logged in)
        seat = self.game_players.get(client_key)
        if seat is not None:
            # reconnect
            print(client_key,'reconnect!!')
            with self._seats_lock:
                seat['status'] = READY
                seat['socket'] = client_socket
                game_id, uid = seat['game_id'], seat['uid']
                if game_id in self.games:
                    self.game_clients[game_id][uid]= client_socket
                wire = seat['wire']
                after = seq if game == game_id else None
                frame = self._resume_frame(seat)       # as of the last frame kept, under the lock: before anything is given again
                for number, cell in wire.since(after, protocol.waited_for(frame)):
                    self._writing.emit(client_socket, cell)
                self._writing.emit(client_socket, protocol.encode(frame))
        else:
            # New client: queued by matchmaking tier (pending issues 89, 163).
            wire = self.pending_team_wire.pop(client_key, None)
            if wire is None:
                wire = self.last_team_wire.get(client_key, 'RANDOM')
            if not self._enqueue_client(client_key, client_socket, wire, rematch=False):
                return
            self.signals.status_updated.emit(f"New Connection: {client_socket.peerAddress().toString()}:{client_socket.peerPort()}")
            return

        uid = self.game_players[client_key]['uid']
        game_id = self.game_players[client_key]['game_id']
        if game_id not in self.games:
            # the battle is over and gone (see above): there is no player to give the team to
            self.signals.status_updated.emit(f"New Connection: {client_socket.peerAddress().toString()}:{client_socket.peerPort()}")
            return
        pl = self.games[game_id].get_player(uid)
        if client_key in self.pending_team_wire:
            wire = self.pending_team_wire.pop(client_key)
            self.last_team_wire[client_key] = wire
        else:
            wire = self.last_team_wire.get(client_key, 'RANDOM')
        if isinstance(pl, myPlayer):
            apply_team_wire_to_my_player(pl, wire)
        else:
            pl._team_configured = True

        self.signals.status_updated.emit(f"New Connection: {client_socket.peerAddress().toString()}:{client_socket.peerPort()}")

    def _resume_frame(self, seat):
        """What a client that comes back is told about its seat, made under the lock of the seats (so that it is as of
        the last frame in the seat's ``wire``): the request open for the seat with what it may hand in -- when the
        request the seat was sent last is still the one it is asked --, whether the seat answered it, and the state of
        the last frame it was sent (not read from the battle, which may be playing: the battle's own thread writes
        what it sends)."""
        game = self.games.get(seat['game_id'])
        ask, answered = None, False
        session = getattr(game, 'session', None) if game is not None else None
        if session is not None:
            request = session.request_of(seat['uid'])
            answered = session.mailbox.answered(seat['uid'])
            if request is not None and seat['wire'].ask is not None and seat['wire'].ask['id'] == request:
                ask = seat['wire'].ask
        return protocol.resume(seat['game_id'], seat['uid'], seat['wire'].seq, ask, answered,
                               seat['wire'].last_state())

    def client_disconnected(self, socket):
        client_key = self.gen_client_key(socket)
        if client_key:
            self.pending_team_wire.pop(client_key, None)
            self.last_team_wire.pop(client_key, None)
        if client_key and client_key in self.online_users:
            self.online_users.remove(client_key)
        self.signals.status_updated.emit(f"Client Disconnected: {socket.peerAddress().toString()}:{socket.peerPort()}")
        if socket in self.clients:         # the server being stopped (flush_server) empties the list while sockets are still open
            self.clients.remove(socket)
        self._reading.pop(socket, None)
        self.remove_player(socket)
        socket.deleteLater()

    def handle_rematch(self, socket, team_wire=None):
        client_key = self.gen_client_key(socket)
        if not client_key or client_key not in self.game_players:
            return
        old_gid = self.game_players[client_key]['game_id']
        if old_gid in self.games:
            g = self.games[old_gid]
            if not getattr(g, 'end', False) and g.get_status() != END:
                return
        if team_wire is not None:
            wire = team_wire if team_wire else 'RANDOM'
        else:
            wire = self.last_team_wire.get(client_key, 'RANDOM')
        parsed = parse_team_wire(wire, strict=True)
        if parsed['error'] is not None:
            self._writing.emit(socket, protocol.encode(protocol.notice(parsed['error'])))
            return
        del self.game_players[client_key]
        if self._enqueue_client(client_key, socket, wire, rematch=True):
            self.signals.status_updated.emit(f'Rematch queue: {client_key}')

    def _unreadable(self, what, error):
        """Something a client sent could not be dealt with.  An exception that leaves a slot of the event loop ends the
        process (PyQt5 hands it on to qFatal): it is passed on as a message instead.  ``what`` is a few words of the
        server's own, never the frame: a login frame holds the password."""
        self.signals.new_message.emit(f'Client: could not read {what} ({error!r})')

    def read_client(self, socket):
        """What ``socket`` wrote since: every whole frame is dealt with, as it comes (an action and a surrender sent
        close together arrive as one read and are two frames)."""
        print('read client')
        lines = self._reading.get(socket)
        if lines is None:
            lines = self._reading[socket] = protocol.Lines(protocol.MAX_CLIENT_FRAME)
        try:
            while socket.bytesAvailable() > 0:
                data = socket.readAll().data()
                if data[:1] == protocol.OLD_LOGIN and socket not in self.client_key:
                    self._turn_away_old_client(socket)     # the protocol before this one: a client of it cannot read a frame
                    return
                for line in lines.feed(data):
                    self._read_line(socket, line)
        except protocol.TooLong:
            # a frame longer than any of the protocol's: the line is closed (nothing is waited for to its end)
            self.signals.new_message.emit(f'Client: a frame longer than {protocol.MAX_CLIENT_FRAME} bytes: closed')
            socket.close()
        except Exception as e:
            self._unreadable('what a client sent', e)

    def _read_line(self, socket, line):
        """One whole frame of ``socket``: the login when nothing was logged in on this line, then what a logged-in
        client writes."""
        if socket not in self.client_key:
            try:
                version, user, password, team, game, seq = protocol.read_login(protocol.decode(line))
            except protocol.BadFrame:
                self._turn_away(socket, 'login', None)
                return
            if version != protocol.VERSION:
                self._turn_away(socket, 'version', None)
                return
            self._login(socket, user, password, team, game, seq)
            return
        client_key = self.client_key.get(socket)
        if client_key is None or client_key not in self.game_players:
            return
        try:
            self._read_frame(socket, client_key, protocol.decode(line))
        except protocol.BadFrame:
            self._unreadable('a frame that is not one of the protocol', 'BadFrame')

    def _login(self, socket, user, password, team, game, seq):
        """The login frame of a client that speaks the protocol: looked up in Redis as before (a new name makes an
        account, any password), turned away when its name is online already, its password is wrong, or its team tier
        is disallowed for the requested matchmaking tier (pending issue 89), seated otherwise.
        The password is not printed, here or anywhere (PENDING_ISSUES 73: it was, with the name)."""
        print('Incoming user', user, 'team', team[:40] if len(team) > 40 else team)
        parsed = parse_team_wire(team, strict=True)
        if parsed['error'] is not None:
            reason = 'tier' if (parsed['team_tier'] in TIER_RANK and parsed['match_tier'] in TIER_RANK) else 'login'
            self._turn_away(socket, reason, user, detail=parsed['error'])
            return
        cur_pwd = self.get_redis_user(user)
        if cur_pwd:
            if user in self.online_users:
                self._turn_away(socket, 'name', user)
                return
            elif not check_password_hash(cur_pwd, password):
                self._turn_away(socket, 'password', user)
                return
        else:
            self.create_redis_user(user, password)

        self.pending_team_wire[user] = team
        self.online_users.append(user)
        keys_to_update = [k for k, v in self.client_key.items() if v == user]
        if len(keys_to_update) > 0:
            self.client_key.pop(keys_to_update[0])
        self.client_key[socket] = user
        self.verify_client(socket, game, seq)

    def _read_frame(self, socket, client_key, frame):
        """One frame of a client that is logged in.  Nothing it says is taken on trust: the frame names the client's
        battle, an answer names the request it answers, and what it hands in is two whole numbers where a move's go;
        anything else is said on the console and dropped."""
        kind = frame['type']
        seat = self.game_players.get(client_key)
        if seat is None or kind == 'login':      # a login on a line that is logged in: nothing comes of it
            return
        game_id, uid = seat['game_id'], seat['uid']
        if kind == 'rematch':                     # for the battle that is over, and gone from the server: so first
            got = protocol.read_rematch(frame)
            if got is None or got[0] != game_id:
                self._unreadable('a rematch (not for the seat\'s battle)', 'rematch')
                return
            self.handle_rematch(socket, got[1])
            return
        if game_id not in self.games:
            return                               # the battle is over and gone: nothing to answer, to give up
        if kind == 'answer':
            got = protocol.read_answer(frame)
            if got is None or got[0] != game_id:
                self._unreadable('an answer (not a well-formed one for the seat\'s battle)', 'answer')
                return
            if not self._answered(game_id, uid, got[1], got[2]):
                self.signals.new_message.emit(f"Client: an answer to request {got[1]} was dropped (seat {uid} is not asked for it)")
            self.signals.new_message.emit(f"Client: {got[2]}")
        elif kind == 'surrender':
            if protocol.read_surrender(frame) != game_id:
                self._unreadable('a surrender (not for the seat\'s battle)', 'surrender')
                return
            self._given_up(game_id, uid)
            self.signals.new_message.emit(f"Client: __SURRENDER__ uid={uid}")
        else:
            self._unreadable('a frame only a server sends', kind)

    def _given_up(self, game_id, uid):
        """Seat ``uid`` gives its battle up.  Played by a session, the battle takes it where the session looks next: at
        its ask, or between two events while a turn is played (docs/plans/STAGE4_SESSION.md, 4d); a battle that has no
        session (its second client is waited for) is told as before, which changes nothing there."""
        game = self.games[game_id]
        session = getattr(game, 'session', None)
        if session is not None:
            session.surrender(uid)
        else:
            game.surrender(uid)

    def _answered(self, game_id, uid, request, action):
        """Seat ``uid`` hands ``action`` in as its answer to request ``request``: taken when that is the request the
        seat is asked now and its first answer to it (``Session.submit``); anything else -- a late answer, a second
        one, a click while the seat is asked for nothing, anything before the battle has a session -- is dropped, not
        kept for a next ask (it was kept until the online protocol carried the number of the ask: former PENDING_ISSUES 95).
        What is taken is looked at by the session where it looks next: one the seat cannot hand in ends the game
        there, as aborted."""
        game = self.games.get(game_id)
        if game is None:
            return False
        session = getattr(game, 'session', None)
        return session is not None and session.submit(uid, request, action)

    def _write(self, client, cell):
        """Write ``cell`` to ``client`` on the thread that owns its socket (``_writing``)."""
        try:
            if client.state() == QTcpSocket.ConnectedState:
                client.write(cell)
                client.flush()
        except RuntimeError:
            return                  # the socket is gone: its client left and it was deleted

    def _turn_away(self, socket, reason, user=None, detail=None):
        """Tell a client that is not let in why, and close its line (on the thread of the event loop:
        the line is written at once, it would not be read after the socket is closed)."""
        self._write(socket, protocol.encode(protocol.refused(reason, user, detail=detail)))
        socket.close()

    def _turn_away_old_client(self, socket):
        """A client of the protocol before this one: it cannot read a frame, so it is given the line that protocol
        turned a client away with (``protocol.old_client_line``), which its window shows as it is, and its line is
        closed."""
        print('a client of the old protocol: turned away')
        self._write(socket, protocol.old_client_line('version'))
        socket.close()

    def send_message(self, message, game_id=1, uid=None):
        """``uid is None``: a line to every client that is logged in (``message`` is the text).  Otherwise a message of
        the game for one seat (``game_id``, ``uid``): the dictionary ``Game.send_log`` and ``Game.update`` make.  It is
        made a frame of, numbered and kept -- what the client is given again when it comes back -- and written to the
        seat's socket by the thread of the event loop.

        Called on the thread of the battle: the frame is written there and then, with the state as it is at that
        moment.  A state that cannot be written as JSON (a NaN) raises here, and the session ends the game as a crash:
        nothing of that frame is kept or sent (docs/plans/STAGE4_SESSION.md, section 7).  The end of the battle is the
        one message told without its state then: it is what the crash ends with."""
        print('send message game_id',game_id,'uid',uid)
        print(self.game_clients)
        if uid is None:
            cell = protocol.encode(protocol.notice(str(message)))
            for client in list(self.clients):
                if self.client_key.get(client) is not None:
                    self._writing.emit(client, cell)
            return
        # Under the lock of the seats: a client that comes back takes what its seat was sent up to
        # now and puts its new socket in (``verify_client``); what is sent after goes to that socket.
        with self._seats_lock:
            client, client_key = self._seat(game_id, uid)
            seat = self.game_players.get(client_key)
            if client is None or client_key is None or seat is None:
                return                # the battle is off the server, or the seat has no client (yet)
            frame = self._frame_of(self.games.get(game_id), uid, message)
            try:
                cell = seat['wire'].add(frame)
            except (ValueError, TypeError):
                if message.get('action_required') != protocol.END:
                    raise            # nothing of it is kept: the error is the session's to end the game with
                # The end of the battle, and its state cannot be written -- the NaN that ends it is in the state the
                # seats are told it is over with: told without the state, and the client locks its window on the
                # last state it had.
                cell = seat['wire'].add(protocol.end(frame.get('outcome')))
            self._writing.emit(client, cell)

    def _frame_of(self, game, uid, message):
        """The frame the server sends for a message of the game to seat ``uid`` (``protocol.frame_of``): an ask says
        the number of the request the seat is asked (as the session has it now, on its own thread) and what the seat
        may hand in; the end of the battle says how the session wound it up, when it did already."""
        request = legal = outcome = None
        session = getattr(game, 'session', None)
        if session is not None:
            required = message.get('action_required')
            if required in protocol.KIND_OF:
                request = session.request_of(uid)
                legal = protocol.legal_json(session.battle.legal(uid))
            elif required == protocol.END:
                outcome = session.outcome
        return protocol.frame_of(message, request, legal, outcome)

    def _seat(self, game_id, uid):
        """``(socket, name)`` of a seat. The name is on the socket that is in the seat, except
        while the client is coming back: its login line has moved the name to its new socket,
        which is put into the seat a moment later (``verify_client``).  The seat's name is
        looked up in ``game_players`` then, so that what the battle sends it is not dropped.
        ``(None, None)`` when the server lists the battle no more (it is over, or the server
        is being stopped: ``flush_server``)
        while its thread still sends."""
        sockets = self.game_clients.get(game_id)
        if sockets is None or uid >= len(sockets):
            return None, None
        socket = sockets[uid]
        name = self.client_key.get(socket)
        if name is None:
            for key, seat in list(self.game_players.items()):
                if seat['game_id'] == game_id and seat['uid'] == uid:
                    return socket, key
        return socket, name
