import copy
import os
import random

from PyQt5.QtCore import QObject, pyqtSignal, QTimer, Qt, QThread
from PyQt5.QtNetwork import QTcpSocket, QAbstractSocket
from PyQt5.QtWidgets import QApplication
import sys

from ui import beats
from ui import battle_window as client_ui
from ui.battle_window import Client_UI
from session.game import Game
from net import protocol
from session.match import play as play_local
from session.play import LATENCY, PlayQueue
from session.session import DECIDED, SURRENDER

LOG, STATE = 0, 1
# seconds a client waits for the server to answer its login (``hello``, ``resume`` or ``refused``) before it hangs up
# itself: the server closes a line that says nothing for ``protocol.LOGIN_WAIT``; longer than that, for a slow answer
LOGIN_ANSWER_WAIT = protocol.LOGIN_WAIT + 5.0


class ClientSignals(QObject):
    # ``new_message``: a message of the game for the window (a dict: ``state``, ``log``, ``action_required``), or a
    # line for it (a string: "Server: ...") -- what ``net/protocol.Messages`` makes of the frames of the server
    new_message = pyqtSignal(object)
    status_updated = pyqtSignal(str)

class Client(QObject):
    # to the thread of the window: ``(seconds, run)``, what the play queue asks for (``_later``)
    _due = pyqtSignal(object)

    def __init__(self, uid):
        super().__init__()
        # plyaer id
        self.uid= uid
        self.inited = True
        self.ui = None

        # offline
        self.game = None
        self.team_wire_payload = 'RANDOM'
        self._offline_team_choice = None
        self._watching = False        # the window animates the battle: the events reach it in beats (see ``watch``)
        # what this seat is told of its battle, shown at the seat's pace (session/play.py): the game's messages are
        # put here as they are told and the frames of a server as they are read; the window is shown them, one by one,
        # on its own thread.  The engine of a battle on this machine goes on meanwhile.
        self._due.connect(self._on_due, Qt.QueuedConnection)
        self._play = PlayQueue(self._shown, self._later, latency=LATENCY)

        # online
        self.socket = QTcpSocket(self)
        self.signals = ClientSignals()
        # key of client socket in server
        self.key_id = random.randint(1,10000)
        # the online protocol (net/protocol.py): what the frames of the server mean for the window, and the frames as
        # they come over the socket
        self.protocol = protocol.Messages()
        self.reader = protocol.Reader()
        self.username = self.password = None
        self._waiting_for_login_answer = False
        self.socket.readyRead.connect(self.read_data)
        self.socket.connected.connect(self.on_connected)
        self.socket.connected.connect(lambda: self.signals.status_updated.emit("Connected to server!"))
        self.socket.disconnected.connect(self.line_went)
        self.socket.disconnected.connect(lambda: self.signals.status_updated.emit("Disconnected from server!"))
        self.socket.errorOccurred.connect(self.handle_error)

    def connect_to_server(self, host, port, username, password):
        self.username = username
        self.password = password
        self.socket.connectToHost(host, port)

    def on_connected(self):
        self.socket.setSocketOption(QAbstractSocket.ReceiveBufferSizeSocketOption, 65536)
        tw = getattr(self, 'team_wire_payload', None) or 'RANDOM'
        # The login frame: the version, the name, the password and the team -- and, for a client that comes back, the
        # battle and the frame it stopped at, so that it is given what it missed and not all that was kept for it.
        # (None of it is printed: the frame holds the password.)
        self.reader = protocol.Reader()
        self._waiting_for_login_answer = True
        self.send_frame(self.protocol.login(self.username, self.password, tw))
        QTimer.singleShot(int(LOGIN_ANSWER_WAIT * 1000), self._no_login_answer)

    def _no_login_answer(self):
        """The server said nothing to the login within ``LOGIN_ANSWER_WAIT`` seconds: a server of the protocol before
        this one reads no frame and answers nothing.  The line is hung up, and the window is told."""
        if self._waiting_for_login_answer:
            self.signals.status_updated.emit('The server did not answer the login.')
            self.disconnect_from_server()

    def line_went(self):
        """The line to the server went: the window shows another battle from scratch when one comes (it is told by
        ``Client_UI.onDisconnect``), so an ask it was shown is shown no more; what came over the line so far is dealt
        with -- the play queue shows what it still holds at once, before the window is cleared --, the unfinished end
        of it is dropped."""
        self._play.drain()
        self.protocol.forget()
        self.reader = protocol.Reader()

    def disconnect_from_server(self):
        self.socket.disconnectFromHost()

    def set_ui(self,ui):
        self.ui = ui
        self.socket.disconnected.connect(self.ui.onDisconnect)

    # send a frame to the server
    def send_frame(self, frame):
        """``frame`` (``net/protocol.py``) on the line, ended as a frame is.  Not printed: the login holds the
        password (it used to be printed, PENDING_ISSUES 73)."""
        if self.socket.state() == QTcpSocket.ConnectedState:
            self.socket.write(protocol.encode(frame))
            self.socket.flush()

    # receive message from server
    def read_data(self):
        while self.socket.bytesAvailable() > 0:
            print('read msg!')
            try:
                frames = self.reader.feed(self.socket.readAll().data())
            except protocol.TooLong:
                # a frame longer than any of the protocol's: not from a server that speaks it
                self.signals.status_updated.emit('The server sent a frame longer than the protocol allows.')
                self.disconnect_from_server()
                return
            for frame in frames:
                if self._waiting_for_login_answer and frame.get('type') in ('hello', 'resume', 'refused'):
                    self._waiting_for_login_answer = False
                message = self.protocol.take(frame)
                if message is not None and self.ui is not None:
                    # a message of the game waits its turn behind what came before it (the server sends a step at
                    # once); a line for the window is shown as soon as what came before it was
                    self._play.put(message, pace=None if isinstance(message, dict) else 0)

    def handle_error(self, socket_error):
        self.signals.status_updated.emit(f"Error: {self.socket.errorString()}")

    # used in local mode
    def set_game(self,game):
        self.game = game

    def my_player_name(self):
        """The local player's name as the engine reports it in state['loser']:
        the seat's name in a local game, the login username online (the server
        names the seat after it)."""
        game = self.game
        if game is not None and 0 <= self.uid < len(game.players):
            return getattr(game.players[self.uid], 'name', None)
        return getattr(self, 'username', None)

    def set_pending_team_choice(self, choice):
        if choice is None:
            self.team_wire_payload = 'RANDOM'
        else:
            self.team_wire_payload = choice.to_wire()

    def apply_team_choice_to_player(self, choice):
        self._offline_team_choice = choice
        if self.game is None or self.uid >= len(self.game.players):
            return
        pl = self.game.players[self.uid]
        if hasattr(pl, 'apply_team_choice'):
            pl.apply_team_choice(choice)

    def start_local_battle(self, team_choice=None, ai_level=None, rematch=False):
        """Start a battle on this machine against the computer (the '1p' mode).

        ``team_choice`` is what the local player uses (None keeps whatever the seat
        was given), ``ai_level`` how strong the opponent is (None: the default of
        ``session.game.AI_LEVEL``).  With ``rematch`` the battle that was, if any, is
        stopped first.
        """
        if self.socket.state() == QTcpSocket.ConnectedState:
            return
        if rematch:
            old = self.game
            if old is None:
                return
            if getattr(old, 'play_mode', '1p') != '1p':
                self.signals.status_updated.emit('Rematch is only available in 1P vs AI.')
                return
            old.shutdown_and_join()
            self._play.clear()                # another battle: nothing of the one before is shown to the window
        game = Game(mode='1p', ai_level=ai_level)
        game.set_client(Client(0))
        game.set_client(self)
        self.set_game(game)
        window = getattr(self.ui, 'fx', None)     # ui/fx_player.py: what the window's "Animation" box says now
        if window is not None:                    # (a battle started from the lobby does not go by apply_setup)
            self._watching = bool(window.on)
        self._watch_game()                        # what was asked holds for every battle that follows
        if team_choice is not None:
            self.apply_team_choice_to_player(team_choice)
        # The session plays it (session/session.py): the computer's seat answers where it is asked, this
        # client's answers through ``send_action``, and what the game tells a seat goes to the client of that
        # seat.  It ends the battle itself should the engine raise (the window used to wait for ever,
        # PENDING_ISSUES 73).
        play_local(game)
        if rematch:
            self.signals.status_updated.emit('New battle started.')

    # ---- the battle animated (ui/fx_player.py, ui/beats.py) -------------------------------------------

    def watch(self, on):
        """The window animates the battle from now on (``on``) or takes it event by event again.  It holds for the
        battle being played and for those that follow; the events reach the window in beats (``ui/beats.py``),
        which is what lets it play a move as one thing.  Without animations in the assets there is nothing to
        play, and the events go on one by one.  A beat the window was being shown is not waited for any more (the
        window cut it short when its animations went off, and will not say it showed it)."""
        self._watching = bool(on)
        self._play.beats(self._watching)
        self._watch_game()

    def _watch_game(self):
        if self.game is not None:
            self.game.watch(self._catalog() if self._watching else None)

    def _catalog(self):
        """What can be played (``main/beats.catalog``): fx/index.json of the assets."""
        return beats.catalog(os.path.join(client_ui.assets_root, 'fx', 'index.json'))

    def presented(self):
        """The window has shown the beat it was given (``ui/fx_player.py``): what is queued behind it is shown next."""
        self._play.shown()

    def window_gone(self):
        """The window is gone (``Client_UI._shutdown_battle_environment``): nothing more is played to it."""
        self._play.close()

    # ---- the pace of this seat (session/play.py) ------------------------------------------------------------
    # What the seat is told is played to the window at the seat's pace: the engine of a battle on this machine no
    # longer waits for the window (stage 4, batch 4j).  The queue is fed from the thread that tells (the battle's, the
    # socket's) and plays on the thread of the window: what it asks for is brought there by ``_due`` and timed by a
    # timer of the window's.

    @property
    def play(self):
        """This seat's play queue: what the seat is told, shown at its pace.  Given to the session of a battle on this
        machine (``session/match.py``), so that the seat's answer counts only once it was shown the ask."""
        return self._play

    def _later(self, seconds, run):
        """The play queue asks for ``run`` in ``seconds``, on the thread of the window.  What is due now and is asked
        for there runs at once (the line went: what is held is shown before the window is cleared for the next
        battle); the rest is brought to the window's thread, where a timer of its own waits."""
        if seconds <= 0 and QThread.currentThread() == self.thread():
            run()
        else:
            self._due.emit((seconds, run))

    def _on_due(self, job):
        """(The thread of the window.) What the play queue asked for: now, or once a timer of the window's has waited."""
        seconds, run = job
        if seconds <= 0:
            run()
        else:
            QTimer.singleShot(int(seconds * 1000 + 0.5), run)

    def _shown(self, messages):
        """(The thread of the window.)  The play queue shows the seat these messages, as one thing: each goes to the
        window as a frame of the server's does (``Client_UI.update_messages``) -- at once, for this is the thread of
        the window.  A message that asks the seat something is told to the session before the window gets it: from
        here the seat's answer counts, and nobody can answer before the window shows the ask."""
        for message in messages:
            if isinstance(message, dict) and message.get('action_required'):
                self._ask_shown()
            self.signals.new_message.emit(message)

    def _ask_shown(self):
        session = self._session()
        if session is not None:
            session.ask_shown(self.uid)

    def request_rematch_online(self):
        if self.socket.state() != QTcpSocket.ConnectedState or self.protocol.game is None:
            return
        self.send_frame({'type': 'rematch', 'game': self.protocol.game, 'team': self.team_wire_payload})
        self.signals.status_updated.emit('Waiting for opponent…')

    def _session(self):
        """The session that plays this client's local battle (``session/match.py``), None for any other."""
        game = self.game
        return getattr(game, 'session', None) if game is not None else None

    def request_surrender(self):
        session = self._session()
        if session is not None:                 # handed to the session: seen to where it looks next
            session.surrender(self.uid)
        elif (self.game is None and self.socket.state() == QTcpSocket.ConnectedState
              and self.protocol.game is not None):
            self.send_frame({'type': 'surrender', 'game': self.protocol.game})   # online, to the server, naming the
            #                                                              battle (a battle on this machine that has no
            #                                                              session yet is not on: nothing to give up)

    # used in local mode
    # receive message from server, flush ui state or add log(or both)
    def recv_msg(self,msg):
        """A message of this seat from the battle on this machine (``Game.send_log``, ``send_beat``, ``update``), on the
        thread that plays the battle: it goes into the play queue as a copy of itself as it is now -- the engine goes
        on, and the state holds lists of its own --, and the window is shown it at the seat's pace (``session/play.py``).
        How long a beat takes to show is what the queue waits for the window to say it showed it.  A client without a
        window shows nothing: an ask is taken as shown as it comes."""
        if self.ui is None:
            if msg.get('action_required'):
                self._ask_shown()
            return
        beat = msg.get('beat')
        self._play.put(copy.deepcopy(msg), beat=self.game.beat_seconds(beat) if beat else None,
                       asked=bool(msg.get('action_required')), pace=self.game.log.latency)

    # send action to server, activated by ui signal
    def send_action(self,action_type,item):
        action = {'type':action_type,'item':item}
        session = self._session()
        if session is not None:                 # a battle on this machine: this seat's answer to the request
            session.agents[self.uid].answer(action)   # it is asked now, and to no other (session/human.py)
        elif self.game is None:
            # online: the answer names the request the window was asked by last; nothing is sent while the window was
            # asked for nothing (the server drops an answer that names no open request)
            if self.protocol.game is not None and self.protocol.asked is not None:
                self.send_frame({'type': 'answer', 'game': self.protocol.game, 'request': self.protocol.asked,
                                 'action': action})


def run_client_test():
    """The terminal's AI against AI (the menu's 0): printed as each game goes, played by a session on this
    thread until the games are over.  The record of the games is printed at the end as the threaded game (until batch 4e of
    the refactor) printed it; the lines that thread wrote of its own (what each seat handed in) are not: the
    session writes none."""
    game = Game(mode='test')
    game.set_client(Client(0))
    game.set_client(Client(1))
    session = play_local(game, wait=True)
    if session.outcome is not None and session.outcome.kind in (DECIDED, SURRENDER):
        game.env.outlet(session.win_loss)

def run_client_1p():
    app = QApplication(sys.argv)
    client1 = Client(1)
    # The window asks for the setup first (team, opponent) and then starts the battle
    # with what was chosen; the game does not exist until then.
    Client_UI(client1, 1)
    if client1.game is None:            # the setup was cancelled and the window closed
        return

    app.exec_()
    live = client1.game
    if live is not None:
        live.shutdown_and_join()

def run_client_2p():
    app = QApplication(sys.argv)
    game = Game(mode='2p')
    client0 = Client(0)
    client1 = Client(1)
    game.set_client(client0)
    game.set_client(client1)
    play_local(game)                           # it waits for both teams; stopped by ``shutdown_and_join``
    # two humans: each window asks for its player's team; there is no computer
    # opponent to set up.  The game is of the tier the first player chose, so the
    # second sets up in that tier.
    tier = None
    for client, uid in ((client0, 0), (client1, 1)):
        ui = Client_UI(client, uid, ask_setup=False)
        setup = ui.ask_battle_setup(choose_opponent=False, tier=tier)
        if setup is None:                    # cancelled: stop the game that was waiting
            game.shutdown_and_join()
            return
        client.apply_team_choice_to_player(setup.team)
        tier = setup.team.tier
    app.exec_()
    live = client0.game
    if live is not None:
        live.shutdown_and_join()

def run_client_online():
    app = QApplication(sys.argv)
    client = Client(0)
    Client_UI(client, 0, True)             # the client keeps its window (Client.set_ui)
    app.exec_()
    if client.socket.state() == QTcpSocket.ConnectedState:
        client.disconnect_from_server()


def run_client_replay():
    """The window of the replay (``--menu``, 3): a file of a replay is asked for first -- the window's menu had a
    Load for that and has none since 2026-12-07 -- and the window plays it.  No file chosen, or one that is no
    replay (said why): nothing is opened."""
    app = QApplication(sys.argv)
    client = Client(0)
    file_name, snapshots = client_ui.ask_replay_file()
    if file_name is None:
        return
    window = Client_UI(client, 0, online=False, replay_only=True)
    window.open_replay(file_name, snapshots)
    app.exec_()


def run_client_lobby():
    """The lobby (``ui/lobby.py``): the window ``python -m app`` opens.  A battle against the
    computer, online play and the replay are started from it, each in the window it always
    had."""
    from ui.lobby import LobbyWindow     # imported here, not above: ui.lobby imports this module's Client
    app = QApplication(sys.argv)
    lobby = LobbyWindow()
    lobby.show()
    app.exec_()


if __name__ == '__main__':
    run_client_online()
