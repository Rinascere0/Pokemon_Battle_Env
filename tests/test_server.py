# -*- coding: utf-8 -*-
"""Tests of the game server (``net/server.py``) and of how a battle's result is counted
for it (``session/game.py``).  Found while the web client (``app/web_server.py``) was built,
which sits on both:

* the win of an online battle was written to Redis for the seat that *lost*, and a battle
  that nobody lost was counted as a win for the second seat;
* a line the operator sent to everybody took the place of the last state that a client
  coming back is given again, and the line stopped at the first client not logged in yet;
* a client that left after its battle was over, or after the server was stopped, raised in
  a thread or a slot of the server (PyQt5 ends the process on an exception in a slot);
* two messages a client sent close together arrived as one read and were read as one: an
  action followed by a surrender raised out of the slot, which ended the server;
* a client that left a battle that was on and did not come back had its seat taken out
  before the battle was ended; with seat 0 that raised IndexError in the thread of the
  client and again in the other seat's, so both seats stayed in the server's book and
  the next login of those names was a reconnect to a battle that was gone;
* a window's player whose battle ended while it waited for the window's answer raised
  TypeError in its thread;
* the threads of the battles wrote to the clients' ``QTcpSocket`` themselves, which Qt
  does not allow: the event loop crashed now and then, or turned for ever;
* a switch asked for inside a turn (U-turn and the like) was waited for even once the
  battle was over: the thread of the battle never ended, and neither did a process that
  had started such a battle;
* a battle ended from two threads at once (its own, and the one that takes out a seat)
  raised KeyError in the second;
* a client that came back to its battle was given an old state of its seat when the
  battle sent one in the moment between the client's login and its new socket being
  put into the seat: that state was dropped.  With the old state the client then made
  a move where the battle waited for a switch, and the battle ended for both;
* a seat taken out while the thread of the battle was playing a turn: the thread found
  the seat gone (IndexError), and what it went on to do was to count the battle, which
  the server no longer listed (KeyError);
* stopping the server went through the list of the battles while the thread of one of them
  took it off the list: RuntimeError in the slot of the event loop, which ends the server;
* a client that came back after its battle had ended and been taken off the server
  (it was away at the time): the thread of its connection raised KeyError, and the
  client waited for a state for ever.

The online protocol is version 2 since batch 4g of the refactor (``net/protocol.py``,
``docs/ONLINE_PROTOCOL.md``): frames of JSON, one a line, numbered for each seat and kept by the
server, so that a client that comes back is given what it missed; an answer names the request it
answers and any other is dropped (it was kept for the next ask until then: former PENDING_ISSUES 95); a
login is seated where it is read (former PENDING_ISSUES 91); the password is printed nowhere
(PENDING_ISSUES 73).  What the server does with the frames on a real line -- and what the session
makes of a state that cannot be written -- is in ``tests/test_server_session.py``.

No Redis and no event loop are needed: the server is given the few attributes these
methods read, and a battle records its result itself.  The web client's own tests, with
the real server and a stand-in for Redis, are in ``tests/test_web_server.py``.

The battles these tests start are played by a session (``session/match.py``; since batch 4e of the
refactor, 2026-12-09; until then a thread of the game did).  Two tests whose subject was a wait of the threaded game
went with it (4e, 2026-12-09): a switch asked for inside a turn that was waited for once the battle was
over (``tests/test_session.py`` has the session's: the battle ends at once) and a window's player that
waited for the window's answer (``tests/test_game_shutdown.py`` has the session's: nothing is handed in
once the game is over).
"""
import contextlib
import io
import threading
import time
import unittest
from types import FunctionType, SimpleNamespace
from unittest.mock import patch

from PyQt5.QtNetwork import QTcpSocket

import data.teams as read_team_mod
import ai.players as player_mod

from engine.ids import ActionType
from net.ids import Signal

from session.game import Game
from net.server import DISCONNECT, END, READY, START, WAIT, Server
from ui.dialogs.team_selection import TeamChoice
import session.match as match
from net import protocol
from session import CANCELLED, Outcome
from tests.fixtures import _Pin, _Pinned


class _StandIn(object):
    """The attributes of ``Server`` that the methods under test read, and nothing else:
    every method of ``Server`` is bound to it, so they run as on the real object."""


def _bind(server):
    for name, attr in list(vars(Server).items()):
        if name.startswith('__'):
            continue
        if type(attr) is FunctionType:
            setattr(server, name, attr.__get__(server))
        elif type(attr) in (classmethod, staticmethod):
            setattr(server, name, attr.__get__(None, Server))
    return server


def _quiet():
    """The engine and the server print whatever they do; keep that out of the test output."""
    return contextlib.redirect_stdout(io.StringIO())


@contextlib.contextmanager
def _no_chance(t=0.1):
    """Every random draw of a battle returns ``t``: the engine's (what ``_Pinned`` does),
    and the choices of the computer players and the team a random preset deals as well.
    The battle is then the same every time.  With 0.1 this one ends in 63 rounds; left to
    chance, a random battle against a random one goes on for ever in about one run in
    twenty (PENDING_ISSUES.md, issue 36: both sides down to Struggle against a Ghost)."""
    pin = _Pin(t)
    with patch.object(read_team_mod, 'random', pin), patch.object(player_mod, 'random', pin), _Pinned(t):
        yield


def _wait_until(condition, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def last_frame(server, name='alice'):
    """The last frame of ``name``'s seat as the server keeps it (the last a client that comes back is given)."""
    return server.game_players[name]['wire'].last()


def seat(uid, game_id, status, socket=None):
    """A seat's record as the server keeps it (``game_players[name]``): what its seat was sent is kept in ``wire``."""
    return {'uid': uid, 'game_id': game_id, 'status': status, 'wire': protocol.Outgoing(), 'socket': socket}


def message(state, log='', **more):
    """A message of the game to a seat, as ``Game.send_log`` and ``Game.update`` make it."""
    return dict({'state': state, 'log': log, 'action_required': None}, **more)


def events(number, state, log=''):
    """The frame the server makes of such a message (a line of the log with the state), numbered by the seat."""
    return protocol.encode({'type': 'events', 'log': log, 'state': state, 'seq': number})


def _new_battle(server):
    """What ``Server.create_game`` makes here: a battle that waits for its clients, without the engine."""
    server.game_id += 1
    battle = _Battle(WAIT, players=0)
    battle.game_id = server.game_id
    server.games[battle.game_id] = battle
    server.game_clients[battle.game_id] = []
    return battle


class _Recording(object):
    """What ``Game`` needs of a ``Server``: it notes the result of the battle."""

    def __init__(self):
        self.results = []
        self.games = {}                       # a battle is gone once it has ended

    def game_end(self, game_id, win_loss, log):
        self.games[game_id]               # the real one looks the battle up for its players' names
        self.results.append(list(win_loss))

    def remove_game(self, game_id):
        self.games.pop(game_id, None)


class _Seat(object):
    """What a seat's window is to ``Game``: it notes what it is asked for."""

    def __init__(self):
        self.asked = []

    def set_game(self, game):
        self.game = game

    def recv_msg(self, msg):
        self.asked.append(msg['action_required'])


class ResultCountTests(unittest.TestCase):
    """``Server.game_end`` adds ``win_loss[seat]`` to the seat's ``win`` in Redis."""

    def battle(self):
        chance = _no_chance()
        chance.__enter__()
        self.addCleanup(chance.__exit__, None, None, None)   # after the battle is over
        game = Game(mode='test', ai_level='random')
        game.game_nums = 1
        game.log.set_latency(0)                 # the window paces its lines; a test need not
        server = _Recording()
        server.games[game.game_id] = game          # as the server lists a battle it has made
        game.set_server(server)
        seats = [_Seat(), _Seat()]
        for seat in seats:
            game.set_client(seat)
        match.play(game)                          # a session plays it
        self.addCleanup(game.shutdown_and_join, 30)   # whatever fails, the battle stops
        return game, server, seats

    def test_a_battle_that_is_given_up_is_a_win_for_the_other_seat(self):
        game, server, seats = self.battle()
        with _quiet():
            self.assertTrue(_wait_until(lambda: all(seat.asked for seat in seats)))   # the leads are asked for
            self.assertTrue(game.session.surrender(1))       # a client's forfeit: handed to the session
            self.assertTrue(game.session.join(20))
        self.assertEqual(game.log.loser, game.players[1].name)
        self.assertEqual(server.results, [[1, 0]])          # used to be [0, 1]: the seat that gave up

    def test_a_battle_that_is_played_out_is_a_win_for_the_seat_that_did_not_lose(self):
        game, server, seats = self.battle()
        with _quiet():
            self.assertTrue(game.session.join(120), 'the pinned battle did not end')
        loser = game.log.loser
        # the round limit leaves nobody the loser: nobody has won either (it used to be seat 1)
        self.assertEqual(server.results, [[0, 0] if loser is None else
                                          [0, 1] if loser == game.players[0].name else [1, 0]])


class _Line(object):
    """A client's socket as ``send_message`` needs it."""

    def __init__(self, connected=True):
        self.connected, self.written, self.closed = connected, [], False

    def state(self):
        return QTcpSocket.ConnectedState if self.connected else QTcpSocket.UnconnectedState

    def write(self, data):
        self.written.append(bytes(data))

    def flush(self):
        pass

    def close(self):
        self.closed, self.connected = True, False


class _Socket(object):
    """A client's socket as ``client_disconnected`` needs it."""

    def peerAddress(self):
        return self

    def toString(self):
        return '127.0.0.1'

    def peerPort(self):
        return 40000

    def deleteLater(self):
        pass


class _Asked(object):
    """What the server reads of a session's mailbox: whether a seat answered."""

    def __init__(self, session):
        self._session = session

    def answered(self, uid):
        return uid in self._session.answers


class _Session(object):
    """What ``Server`` reads of a battle's session: the request a seat is asked for (``asks``), whether it answered
    it (``answers``), and ``submit``, which takes an answer only when it names the seat's open request and the seat
    did not answer it yet (the rule of ``Session.submit``) and notes what it took in ``battle.actions``."""

    def __init__(self, battle):
        self.battle, self.asks, self.answers, self.outcome = battle, {}, set(), None
        self.mailbox = _Asked(self)

    def request_of(self, uid):
        return self.asks.get(uid)

    def submit(self, uid, request, action):
        if self.asks.get(uid) != request or uid in self.answers:
            return False
        self.answers.add(uid)
        self.battle.actions.append((uid, request, action))
        return True

    def surrender(self, uid):
        self.battle.surrendered.append(uid)

    def cancel(self):
        pass                                  # what it does to the battle has its own tests


class _Battle(object):
    def __init__(self, status, players=2):
        self.status, self.removed = status, []
        self.actions, self.surrendered = [], []
        self.players = [SimpleNamespace(_team_configured=False, name='seat%d' % seat) for seat in range(players)]
        self.game_id = None
        self.session = _Session(self)         # what plays it once its second client is seated

    def get_player(self, uid):
        return self.players[uid]

    def add_player(self, player=None, name=None):
        self.players.append(SimpleNamespace(_team_configured=False, name=name))
        return len(self.players) - 1

    def get_status(self):
        return self.status

    def remove_player(self, uid):
        self.removed.append(uid)

    def legal(self, uid):
        """What ``engine.legality.legal`` answers, as a stand-in: nothing may be chosen, and why."""
        return SimpleNamespace(
            moves=tuple(SimpleNamespace(may=False, why='no move') for _ in range(4)), mega=False,
            z=(False, False, False, False), struggle=False,
            switch=SimpleNamespace(may=False, why='trapped'),
            bench=tuple(SimpleNamespace(may=False, why='fainted') for _ in range(6)))

    def surrender(self, uid):
        self.surrendered.append(uid)


class _Incoming(object):
    """A logged-in client's socket as ``read_client`` reads it: what came over the wire."""

    def __init__(self, data=''):
        self.batches = []
        self.hold(data)

    def hold(self, data):
        """``data`` (text or bytes) arrives, all of it in one read."""
        if data:
            self.batches.append(data.encode('utf-8') if isinstance(data, str) else bytes(data))

    def bytesAvailable(self):
        return len(self.batches)

    def readAll(self):
        return SimpleNamespace(data=lambda: self.batches.pop(0))


class _Client(_Line, _Socket, _Incoming):
    """A client's socket whole: what ``send_message`` writes, ``client_disconnected``
    says and ``read_client`` reads."""

    def __init__(self, connected=True):
        _Line.__init__(self, connected)
        _Incoming.__init__(self)


class _AtOnce(object):
    """The server's ``_writing`` signal for a server that is no QTcpServer: what a thread
    asks for is written at once, as the thread of the event loop would write it."""

    def __init__(self, server):
        self.server = server

    def emit(self, client, cell):
        Server._write(self.server, client, cell)


_SERVER_PROPS = {name: attr for name, attr in vars(Server).items() if type(attr) is property}


def _server_with(clients=(), names=(), battles=None, seats=None):
    """A ``Server`` that is no QTcpServer: ``client_key`` maps a socket to its user name."""
    server = _bind(type('_StandIn', (_StandIn,), _SERVER_PROPS)())
    server._writing = _AtOnce(server)
    server.clients = list(clients)
    server.client_key = dict((client, name) for client, name in zip(clients, names) if name)
    server.game_clients = {1: [client for client, name in zip(clients, names) if name]}
    server._reading = {}
    server.games = battles if battles is not None else {}
    server.game_players = seats if seats is not None else {}
    server.game_id = 1                     # the next battle the server makes is number 2 (``_new_battle``)
    server.create_game = lambda: _new_battle(server)
    server.pending_team_wire = {}
    server.last_team_wire = {}
    server.ended_names = {}                # the seats of games gone off the books, for game_end
    server.online_users = []
    server.waiting_games = {}
    server.game_waiting = None
    server._waiting_lock = threading.Lock()
    server._seats_lock = threading.Lock()
    said = []
    server.signals = SimpleNamespace(status_updated=SimpleNamespace(emit=lambda text: None),
                                     new_message=SimpleNamespace(emit=said.append))
    server.said = said                              # what the server says is collected here
    return server


class _NoThread(object):
    """``Thread`` that starts nothing: what the thread would do has its own tests."""

    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass


class LinesToEverybodyTests(unittest.TestCase):
    """What the server's threads ask to have written (``send_message``): who gets it, and what is kept to be given
    again; the writing itself is ``_write``, on the thread of the event loop (``tests/test_web_server.py`` has the
    real server).  A message of the game is made a frame of the online protocol, version 2 (``net/protocol.py``),
    numbered and kept by the seat's ``Outgoing``."""

    def test_what_is_asked_for_is_written_by_the_event_loop_s_thread_alone(self):
        alice = _Client()
        server = _server_with([alice], ['alice'], seats={'alice': seat(0, 1, READY, alice)})
        asked = []
        server._writing = SimpleNamespace(emit=lambda client, cell: asked.append((client, cell)))
        with patch('builtins.print'):                 # the server says what it sends
            Server.send_message(server, message({'round': 1}), 1, 0)
        self.assertEqual(asked, [(alice, events(1, {'round': 1}))])
        self.assertEqual(alice.written, [])            # nothing was written by whoever asked
        # what a client that comes back is given again: the frames of its seat, numbered
        self.assertEqual(server.game_players['alice']['wire'].since(0), [(1, events(1, {'round': 1}))])
        Server._write(server, alice, b'later\n')
        alice.connected = False
        Server._write(server, alice, b'too late\n')
        self.assertEqual(alice.written, [b'later\n'])    # only while the client is connected

    def test_a_line_to_everybody_is_not_kept_for_a_seat_that_comes_back(self):
        newcomer, alice, gone, bob = _Client(), _Client(), _Client(connected=False), _Client()
        server = _server_with([newcomer, alice, gone, bob], [None, 'alice', None, 'bob'],
                              seats={'alice': seat(0, 1, READY, alice)})
        with _quiet():
            Server.send_message(server, message({'round': 1}), 1, 0)             # a state of alice's seat
            Server.send_message(server, 'Server goes down in a minute')           # the operator's 发送 button
        kept, notice = events(1, {'round': 1}), protocol.encode(protocol.notice('Server goes down in a minute'))
        self.assertEqual(alice.written, [kept, notice])
        self.assertEqual(bob.written, [notice])
        self.assertEqual((newcomer.written, gone.written), ([], []))       # not logged in yet, no longer there
        # what a client that comes back is given again is what its seat was sent, not the line that came for everybody
        self.assertEqual(server.game_players['alice']['wire'].since(0), [(1, kept)])

    def test_the_end_of_a_battle_whose_state_cannot_be_written_is_told_without_it(self):
        """The NaN that ends a battle is in the state its end would carry: the end is told without a state (the
        client locks its window on the last it had), so that the battle's thread, which ends the battle there, is
        not stopped by an error (``tests/test_server_session.py`` has it on a real line)."""
        alice = _Client()
        battle, outcome = _Battle(END), Outcome('crash', None, None, 4, None, None)
        battle.session.outcome = outcome
        server = _server_with([alice], ['alice'], battles={1: battle}, seats={'alice': seat(0, 1, READY, alice)})
        with _quiet():
            Server.send_message(server, message({'round': 0}, 'Round 1'), 1, 0)
            Server.send_message(server, message({'hp': float('nan')}, '', action_required=Signal.End), 1, 0)
        self.assertEqual(alice.written, [events(1, {'round': 0}, 'Round 1'), protocol.encode({
            'type': 'end', 'outcome': {'kind': 'crash', 'winner': None, 'loser': None, 'by': None}, 'seq': 2})])
        self.assertEqual((last_frame(server).get('state'), server.game_players['alice']['wire'].last_state()),
                         (None, {'round': 0}))


class ComingBackTests(unittest.TestCase):
    """A client that comes back to its battle is given what it missed -- the frames kept of what its seat was sent
    after the one it dealt with last -- and then a ``resume`` that says where its seat stands; both under the lock in
    which a battle sends to the seat.  The state the battle sent in the moment between the client's login and its new
    socket being put into the seat (``verify_client``) used to be dropped, and the client came back to the state from
    before."""

    def setUp(self):
        self.away = _Client(connected=False)              # the socket alice left on
        self.bob = _Client()
        self.server = _server_with([self.away, self.bob], ['alice', 'bob'], battles={1: _Battle(START)},
                                   seats={'alice': seat(0, 1, DISCONNECT, self.away),
                                          'bob': seat(1, 1, READY, self.bob)})
        self.alice = self.server.game_players['alice']

    def login_again(self, socket, seq=0, game=1):
        """The login frame alice writes on ``socket`` -- naming battle ``game`` and the last frame she dealt with
        (``seq``) --, read as the server reads it: she is seated in the step that reads it.  Her line before went (as
        ``client_disconnected`` notes: she is off the list of who is online), so that the login is not turned away."""
        if 'alice' in self.server.online_users:
            self.server.online_users.remove('alice')
        self.server.get_redis_user = lambda name: {'pwd': 'kept'}
        socket.hold(protocol.encode(protocol.login(protocol.VERSION, 'alice', 'pw', 'PRESET|1', game, seq)))
        with patch('net.server.check_password_hash', lambda kept, given: True), _quiet():
            self.server.read_client(socket)

    def resume(self, number, state, ask=None, answered=False):
        """The frame the server ends what alice is given again with when her stream stood at frame ``number``."""
        return protocol.encode(protocol.resume(1, 0, number, ask, answered, state))

    def test_it_comes_back_to_the_newest_state_of_its_seat(self):
        back = _Client()
        with _quiet():
            Server.send_message(self.server, message({'round': 2}), 1, 0)           # while alice is away
            self.login_again(back, seq=1)                                           # dealt with before her line went
            Server.send_message(self.server, message({'round': 3}), 1, 0)           # from now on to her new socket
        self.assertEqual(self.away.written, [])                              # nobody writes to a socket that is gone
        self.assertEqual(back.written, [self.resume(1, {'round': 2}), events(2, {'round': 3})])
        self.assertEqual(last_frame(self.server), {'type': 'events', 'log': '', 'state': {'round': 3}, 'seq': 2})
        self.assertEqual((self.alice['status'], self.alice['socket'], self.server.game_clients),
                         (READY, back, {1: [back, self.bob]}))

    def test_it_is_given_what_it_missed_in_order_and_then_told_where_its_seat_stands(self):
        back = _Client()
        with _quiet():
            Server.send_message(self.server, message({'round': 1}, 'Round 1'), 1, 0)
            Server.send_message(self.server, message({'round': 2}, 'Pikachu used Thunderbolt!'), 1, 0)
            self.login_again(back)                        # it dealt with nothing: all that was kept
            Server.send_message(self.server, message({'round': 3}), 1, 0)
        self.assertEqual(back.written, [events(1, {'round': 1}, 'Round 1'),
                                        events(2, {'round': 2}, 'Pikachu used Thunderbolt!'),
                                        self.resume(2, {'round': 2}), events(3, {'round': 3})])
        another = _Client()
        with _quiet():
            self.login_again(another, seq=1, game=9)      # it names another battle: all that was kept
        self.assertEqual(another.written, [events(1, {'round': 1}, 'Round 1'),
                                           events(2, {'round': 2}, 'Pikachu used Thunderbolt!'),
                                           events(3, {'round': 3}), self.resume(3, {'round': 3})])

    def test_a_state_sent_while_the_seat_is_handed_over_is_not_lost(self):
        """Two threads: the battle's, held in the middle of looking the seat up, and the one that reads the client's
        new login, which puts her new socket into the seat meanwhile.  What the battle sent is among the frames she
        is given again: she has the newest state, once."""
        back = _Client()
        inside, go = threading.Event(), threading.Event()
        held = []

        class _Held(dict):
            """``client_key`` whose first lookup waits: the battle's thread is held there."""
            first = True

            def get(self, key, default=None):
                if self.first:
                    self.first = False
                    held.append(threading.current_thread().name)
                    inside.set()
                    go.wait(10)
                return dict.get(self, key, default)
        sender = threading.Thread(target=Server.send_message, args=(self.server, message({'round': 3}), 1, 0),
                                  name='the battle')
        with _quiet():
            Server.send_message(self.server, message({'round': 2}), 1, 0)           # while alice is away
            self.server.client_key = _Held(self.server.client_key)
            sender.start()
            self.assertTrue(inside.wait(10))
            hers = threading.Thread(target=self.login_again, args=(back,), kwargs={'seq': 1},   # dealt with that one
                                    name='her connection')
            hers.start()
            go.set()
            sender.join(20)
            hers.join(20)
        self.assertEqual(held, ['the battle'])                               # it was the battle's thread that was held
        self.assertFalse(sender.is_alive() or hers.is_alive())
        # what the battle sent while she was coming back, once, and where her seat stands
        self.assertEqual((self.away.written, back.written), ([], [events(2, {'round': 3}),
                                                                 self.resume(2, {'round': 3})]))

    def test_an_ask_that_is_open_for_the_seat_goes_into_the_resume(self):
        """What the seat was asked last is in the ``resume`` while it is the request the session waits for (with
        what the seat may hand in), and says whether the seat answered it; asked for nothing, or for another request
        it was not told of yet: asked for nothing."""
        back = _Client()
        battle = self.server.games[1]
        battle.session.asks[0] = 5
        with _quiet():
            Server.send_message(self.server, message({'round': 2}), 1, 0)
            Server.send_message(self.server, message({'round': 2}, '', action_required=Signal.Switch_in_turn), 1, 0)
            self.login_again(back, seq=2)                    # it was given the ask before its line went
        legal = protocol.legal_json(battle.legal(0))
        ask = {'id': 5, 'kind': 'switch', 'legal': legal}
        self.assertEqual(back.written, [self.resume(2, {'round': 2}, ask)])
        another = _Client()
        battle.session.answers.add(0)                        # it answered since
        with _quiet():
            self.login_again(another, seq=2)
        self.assertEqual(another.written, [self.resume(2, {'round': 2}, ask, answered=True)])
        third = _Client()
        battle.session.asks[0] = 6                           # asked for something else since, and not told yet
        with _quiet():
            self.login_again(third, seq=2)
        self.assertEqual(third.written, [self.resume(2, {'round': 2}, answered=True)])

    def test_a_request_frame_is_given_again_only_while_its_ask_is_waited_for(self):
        """A client that dealt with nothing of its battle (a page that was reloaded) is given every frame kept of its
        seat but a ``request`` frame only for the ask it is still waited for.  The asks it answered are not given
        again: a window keeps what it was asked last until a message says otherwise, and the ``resume`` of a seat that
        answered says nothing of an ask, so a page that was reloaded after it answered was asked again."""
        legal = protocol.legal_json(self.server.games[1].legal(0))
        ask = {'id': 5, 'kind': 'lead', 'legal': legal}
        request = protocol.encode({'type': 'request', 'request': {'id': 5, 'kind': 'lead'}, 'legal': legal,
                                   'state': {'round': 0}, 'seq': 2})           # as ``frame_of`` makes it, numbered by the seat
        self.server.games[1].session.asks[0] = 5             # its lead is asked
        with _quiet():
            Server.send_message(self.server, message({'round': 0}, 'Round 0'), 1, 0)
            Server.send_message(self.server, message({'round': 0}, '', action_required=Signal.Switch), 1, 0)
            Server.send_message(self.server, message({'round': 1}, 'Round 1'), 1, 0)
        kept = [events(1, {'round': 0}, 'Round 0'), request, events(3, {'round': 1}, 'Round 1')]
        first = _Client()
        with _quiet():
            self.login_again(first)                          # it dealt with nothing: all that was kept
        self.assertEqual(first.written, kept + [self.resume(3, {'round': 1}, ask)])       # waited for its lead still
        self.server.games[1].session.answers.add(0)          # it answered
        second = _Client()
        with _quiet():
            self.login_again(second)
        self.assertEqual(second.written, [kept[0], kept[2], self.resume(3, {'round': 1}, ask, answered=True)])
        self.server.games[1].session.asks[0] = 6             # asked for nothing now (another request, not told yet)
        third = _Client()
        with _quiet():
            self.login_again(third)
        self.assertEqual(third.written, [kept[0], kept[2], self.resume(3, {'round': 1}, answered=True)])
        self.assertEqual([number for number, cell in self.alice['wire'].since(0, 5)], [1, 2, 3])   # the seat's own record is whole

    def test_how_the_battle_ended_is_sent_when_the_end_did_not_know_it(self):
        """The seat is told that the battle is over before the session wound it up (``outcome`` not known then); when
        the session has the outcome, an ``end`` frame naming it follows -- unless the one before does already."""
        with _quiet():
            Server.send_message(self.server, message({'loser': 'alice'}, '', action_required=Signal.End), 1, 1)
            Server.send_message(self.server, message({'loser': 'alice'}, '', action_required=Signal.End), 1, 0)
            Server._outcome_told(self.server, 1, 1, Outcome('surrender', 0, 1, 9, 1, None))
            Server._outcome_told(self.server, 1, 1, Outcome('surrender', 0, 1, 9, 1, None))     # said already
            Server._outcome_told(self.server, 1, 0, Outcome('surrender', 0, 1, 9, 1, None))     # alice is away
        self.assertEqual(self.bob.written, [
            protocol.encode({'type': 'end', 'state': {'loser': 'alice'}, 'outcome': None, 'seq': 1}),
            protocol.encode({'type': 'end', 'outcome': {'kind': 'surrender', 'winner': 0, 'loser': 1, 'by': 1},
                             'seq': 2})])
        self.assertEqual((self.away.written, self.alice['wire'].seq), ([], 2))   # kept: a client that comes back is told how it ended

    def test_one_that_comes_back_after_its_battle_is_over_and_gone(self):
        """The battle ended and was taken off the server (``remove_game``) while the client was away.  It is given the
        end of its battle again, keeps its seat (a rematch is how it goes on, as for a client that stayed), and is put
        in a new battle when it asks.  ``verify_client`` used to raise KeyError in the thread of the connection."""
        back = _Client()
        server = self.server
        ended = protocol.encode({'type': 'end', 'state': {'loser': 'bob'}, 'outcome': None, 'seq': 1})   # told last
        with _quiet():
            Server.send_message(server, message({'loser': 'bob'}, '', action_required=Signal.End), 1, 0)
        server.games, server.game_clients = {}, {}        # the battle is over and gone
        with _quiet():
            self.login_again(back)                         # seated where the login is read
            self.assertEqual(back.written, [ended, self.resume(1, {'loser': 'bob'})])   # it is told that its battle is over
            self.assertEqual(self.alice['status'], READY)
            back.hold(protocol.encode({'type': 'rematch', 'game': 1, 'team': 'PRESET|1'}))   # and a rematch is not ignored
            server.read_client(back)
        self.assertEqual([(one['uid'], one['game_id'], one['status']) for one in server.game_players.values()],
                         [(1, 1, READY), (0, 2, READY)])                  # bob as it was; alice in a new battle
        self.assertEqual((server.game_waiting.game_id, server.game_clients), (2, {2: [back]}))
        self.assertEqual(back.written[-1], protocol.encode(protocol.hello(2, 0)))

    def test_a_battle_the_server_lists_no_more(self):
        """Stopping the server while the thread of a battle is still sending, or a battle that is over
        and gone: there is nobody to send to.  The thread used to raise KeyError."""
        alice = _Client()
        server = _server_with([alice], ['alice'], seats={'alice': seat(0, 1, READY, alice)})
        with _quiet():
            Server.send_message(server, message({'round': 2}), 1, 0)
            server.games, server.game_clients = {}, {}        # what flush_server leaves meanwhile
            Server.send_message(server, message({'round': 3}), 1, 0)
        self.assertEqual(alice.written, [events(1, {'round': 2})])

    def test_a_state_that_cannot_be_written_raises_and_nothing_of_it_is_kept(self):
        """A NaN in the state: the error is raised where the frame is made, and the frame is neither numbered nor
        kept nor sent -- the session that is told it ends the battle as a crash (``tests/test_server_session.py``)."""
        alice = _Client()
        server = _server_with([alice], ['alice'], seats={'alice': seat(0, 1, READY, alice)})
        with _quiet():
            Server.send_message(server, message({'round': 1}), 1, 0)
            with self.assertRaises(ValueError):
                Server.send_message(server, message({'hp': float('nan')}), 1, 0)
            Server.send_message(server, message({'round': 2}), 1, 0)
        self.assertEqual(alice.written, [events(1, {'round': 1}), events(2, {'round': 2})])


class WhatAClientWritesTests(unittest.TestCase):
    """The frames of a client that is logged in, one at a time whatever the socket handed over together; nothing a
    client says is taken on trust -- the battle it names, the request an answer names, what it hands in
    (``docs/plans/STAGE4_SESSION.md``, 4g)."""

    ANSWER = {'type': 'answer', 'game': 1, 'request': 8, 'action': {'type': 0, 'item': 0}}

    def seated(self):
        """A server with alice on seat 0 of battle 1 (a stand-in that is on): ``(server, her socket, the battle)``."""
        socket = _Client()
        battle = _Battle(START)
        server = _server_with([socket], ['alice'], battles={1: battle}, seats={'alice': seat(0, 1, READY, socket)})
        return server, socket, battle

    def send(self, server, socket, *frames):
        """The client writes the ``frames``, all of them in one read."""
        if frames:
            socket.hold(b''.join(protocol.encode(frame) for frame in frames))
            with _quiet():
                server.read_client(socket)

    def test_what_arrives_together_is_dealt_with_one_frame_at_a_time(self):
        """An action and a surrender sent one after the other arrive as one read: two frames, dealt with as two
        (they were read as one message, which raised out of the slot of ``readyRead`` and ended the server)."""
        server, socket, battle = self.seated()
        battle.session.asks[0] = 7
        self.send(server, socket, dict(self.ANSWER, request=7), {'type': 'surrender', 'game': 1})
        self.assertEqual(battle.actions, [(0, 7, {'type': 0, 'item': 0})])   # the move was made
        self.assertEqual(battle.surrendered, [0])                         # and then given up
        self.assertEqual(server.said, ["Client: {'type': 0, 'item': 0}", 'Client: __SURRENDER__ uid=0'])

    def test_a_line_that_is_no_frame_is_said_not_raised(self):
        server, socket, battle = self.seated()
        for odd in ('nonsense', "{'type': 0, 'item: "):            # used to raise out of the slot of readyRead,
            socket.hold(odd + '\n')                                # which ends the process (PyQt5)
            with _quiet():
                server.read_client(socket)
        self.assertEqual((battle.actions, battle.surrendered), ([], []))
        self.assertEqual(len(server.said), 2)
        self.assertTrue(all(line.startswith('Client: could not read ') for line in server.said), server.said)

    def test_an_answer_is_taken_only_when_it_names_the_open_request_and_is_the_first(self):
        server, socket, battle = self.seated()
        battle.session.asks[0] = 8
        answer = self.ANSWER
        self.send(server, socket, dict(answer, request=7))          # the request before: dropped, and said so
        self.assertEqual(server.said, ["Client: an answer to request 7 was dropped (seat 0 is not asked for it)",
                                       "Client: {'type': 0, 'item': 0}"])
        del server.said[:]
        self.send(server, socket, dict(answer, game=2), dict(answer, request=1.5),
                  dict(answer, action={'type': 9, 'item': 0}), dict(answer, action={'type': 0}),
                  dict(answer, action=[0, 0]), {'type': 'answer', 'game': 1})       # not as an answer is written
        self.assertEqual(battle.actions, [])
        self.assertEqual(len(server.said), 6)                      # said on the console, each one
        self.assertTrue(all(line.startswith('Client: could not read an answer') for line in server.said), server.said)
        del server.said[:]
        self.send(server, socket, answer)                         # the request the seat is asked for, the first
        self.send(server, socket, answer)                         # answer to it: taken.  A second one: dropped (it
        self.assertEqual(battle.actions, [(0, 8, {'type': 0, 'item': 0})])   # was kept for the next ask until protocol
        self.assertEqual(server.said, ["Client: {'type': 0, 'item': 0}",                              # v2: former PENDING_ISSUES 95)
                                       'Client: an answer to request 8 was dropped (seat 0 is not asked for it)',
                                       "Client: {'type': 0, 'item': 0}"])

    def test_an_answer_before_the_battle_has_a_session_is_dropped(self):
        socket = _Client()
        battle = _Battle(WAIT)                                   # alone in a battle that waits for its second client
        server = _server_with([socket], ['alice'], battles={1: battle}, seats={'alice': seat(0, 1, READY, socket)})
        battle.session = None
        self.send(server, socket, self.ANSWER)
        self.assertEqual(battle.actions, [])

    def test_a_surrender_names_the_battle(self):
        server, socket, battle = self.seated()
        self.send(server, socket, {'type': 'surrender', 'game': 2}, {'type': 'surrender'},
                 {'type': 'surrender', 'game': 'one'})
        self.assertEqual(battle.surrendered, [])
        self.assertTrue(all(line.startswith('Client: could not read a surrender') for line in server.said))
        self.send(server, socket, {'type': 'surrender', 'game': 1})
        self.assertEqual((battle.surrendered, server.said[-1]), ([0], 'Client: __SURRENDER__ uid=0'))

    def test_what_only_a_server_sends_and_a_login_on_a_line_that_is_logged_in(self):
        server, socket, battle = self.seated()
        self.send(server, socket, {'type': 'events', 'seq': 1, 'log': 'x', 'state': {}},
                 protocol.login(protocol.VERSION, 'mallory', 'x', 'RANDOM'))
        self.assertEqual((server.client_key[socket], list(server.game_players), server.said),
                         ('alice', ['alice'],
                          ["Client: could not read a frame only a server sends ('events')"]))


class TheLoginFrameTests(unittest.TestCase):
    """The first frame of a connection is the login, or the line is turned away with a sentence; the password is in
    no print; a frame longer than the protocol allows closes the line."""

    SECRET = 'a-password-nobody-is-to-see'

    def stranger(self):
        """A server and a socket that said nothing yet: a new name makes an account, whatever the password."""
        socket = _Client()
        server = _server_with([socket], [])
        server.game_id = 0
        server.get_redis_user = lambda name: None
        server.create_redis_user = lambda user, password: None
        return server, socket

    def turned_away(self, server, socket, data):
        """The client writes ``data`` and the server reads it."""
        socket.hold(data)
        with _quiet():
            server.read_client(socket)

    def test_a_client_of_the_protocol_before_this_one_is_turned_away_with_a_sentence(self):
        """Declared difference 1: it cannot read a frame, so it is given the line that protocol turned a client away
        with (``~`` and a sentence, no end of line), which its window shows as it is."""
        server, socket = self.stranger()
        server.get_redis_user = lambda name: self.fail('a client of the old protocol was logged in')
        self.turned_away(server, socket, b'$alice$pw|TEAM|PRESET|1')
        self.assertEqual(socket.written, [protocol.old_client_line('version')])
        self.assertEqual(socket.written[0], b'~This server speaks the online protocol version 2: update your client')
        self.assertTrue(socket.closed)
        self.assertEqual((server.client_key, server.game_players), ({}, {}))

    def test_a_login_frame_of_another_version_is_refused_and_the_line_closed(self):
        for version in (1, 3, 0):
            server, socket = self.stranger()
            server.get_redis_user = lambda name: self.fail('a login of another version was looked up')
            self.turned_away(server, socket, protocol.encode(protocol.login(version, 'alice', 'pw', 'PRESET|1')))
            self.assertEqual(socket.written, [protocol.encode(protocol.refused('version'))])
            self.assertIn('version 2', socket.written[0].decode('utf-8'))
            self.assertTrue(socket.closed)
            self.assertEqual((server.client_key, server.game_players), ({}, {}))

    def test_a_first_line_that_is_no_login_frame(self):
        answer = {'type': 'answer', 'game': 1, 'request': 1, 'action': {'type': 0, 'item': 0}}
        for data in (b'nonsense\n', protocol.encode(answer), protocol.encode({'type': 'login', 'version': 2,
                                                                             'user': 'alice'}), b'\xff\xfe\n'):
            server, socket = self.stranger()
            self.turned_away(server, socket, data)
            self.assertEqual(socket.written, [protocol.encode(protocol.refused('login'))], data)
            self.assertTrue(socket.closed, data)
            self.assertEqual(server.game_players, {})

    def test_a_login_is_seated_where_it_is_read(self):
        """No thread of a connection waits for the login frame: there was one per connection, and it gave up after
        three seconds -- a login that came later was registered and never seated (former PENDING_ISSUES 91)."""
        server, socket = self.stranger()
        with patch('net.server.Thread', _NoThread), _quiet():
            server.read_client(socket)                          # the connection said nothing yet
            self.assertEqual((server.client_key, socket.written), ({}, []))
            socket.hold(protocol.encode(protocol.login(protocol.VERSION, 'alice', 'pw', 'PRESET|1')))
            server.read_client(socket)
        self.assertEqual(server.client_key, {socket: 'alice'})
        self.assertEqual(socket.written, [protocol.encode(protocol.hello(1, 0))])
        self.assertEqual([(one['uid'], one['game_id'], one['status']) for one in server.game_players.values()],
                         [(0, 1, READY)])

    def test_the_password_is_in_no_print(self):
        """Declared difference 4 (PENDING_ISSUES 73): the server said the name and the password of who logged in."""
        server, socket = self.stranger()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            socket.hold(protocol.encode(protocol.login(protocol.VERSION, 'alice', self.SECRET, 'PRESET|1')))
            server.read_client(socket)
        said = printed.getvalue()
        self.assertIn('alice', said)                             # the name is said, as before
        self.assertNotIn(self.SECRET, said)                      # the password is not
        self.assertNotIn(self.SECRET, ' '.join(server.said))
        self.assertEqual(server.client_key, {socket: 'alice'})   # and it was logged in all the same

    def test_a_name_that_is_online_and_a_wrong_password_are_turned_away_as_before(self):
        for online, right, reason in ((['alice'], True, 'name'), ([], False, 'password')):
            server, socket = self.stranger()
            server.get_redis_user = lambda name: {'pwd': 'kept'}
            server.online_users = list(online)
            with patch('net.server.check_password_hash', lambda kept, given: right):
                self.turned_away(server, socket,
                                 protocol.encode(protocol.login(protocol.VERSION, 'alice', 'pw', 'PRESET|1')))
            self.assertEqual(socket.written, [protocol.encode(protocol.refused(reason, 'alice'))])
            self.assertTrue(socket.closed)
            self.assertEqual((server.client_key, server.game_players, server.online_users), ({}, {}, online))

    def test_a_frame_longer_than_the_protocol_allows_closes_the_line(self):
        """Declared in the plan: a frame over ``MAX_CLIENT_FRAME`` is not waited for to its end: the line is closed."""
        server, socket = self.stranger()
        self.turned_away(server, socket, b'{"type": "answer", "pad": "' + b'x' * protocol.MAX_CLIENT_FRAME)
        self.assertTrue(socket.closed)
        self.assertEqual((server.client_key, server.game_players), ({}, {}))   # nothing of it was dealt with
        self.assertEqual(server.said, ['Client: a frame longer than %d bytes: closed' % protocol.MAX_CLIENT_FRAME])


class StoppingTheServerTests(unittest.TestCase):

    def test_a_battle_that_leaves_the_list_while_the_others_are_ended(self):
        """Stopping the server ends every battle that is listed, one after the other.  Told that
        it is over, the thread of a battle takes it off the list a moment later (``remove_game``),
        while the event loop is still going through the list: that used to raise RuntimeError
        in the slot of the event loop, and PyQt5 ends the process on one."""
        server = _server_with()

        class _Ending(_Battle):
            def force_end(self, rmv=True):
                server.remove_game(self.number)       # what the thread of the battle does then

        battles = {}
        for number in (1, 2, 3):
            battles[number] = _Ending(START)
            battles[number].number = number
        server.games, server.game_clients, server.game_waiting = battles, {1: []}, battles[1]
        with patch('builtins.print'):
            Server.flush_server(server)
        self.assertEqual((server.games, server.game_clients, server.game_waiting, server.game_players),
                         ({}, {}, None, {}))


class LeavingClientsTests(unittest.TestCase):

    def test_a_battle_that_is_removed_twice(self):
        """A battle is ended from its own thread and, at the same moment, from the thread
        that takes out a seat: the second used to raise KeyError."""
        server = _server_with(battles={1: _Battle(END)}, seats={})
        server.game_clients = {1: []}
        with patch('builtins.print'):
            Server.remove_game(server, 1)
            Server.remove_game(server, 1)
        self.assertEqual((server.games, server.game_clients), ({}, {}))

    def test_one_that_leaves_after_its_battle(self):
        server = _server_with(seats={'alice': {'uid': 0, 'game_id': 1, 'status': DISCONNECT}})
        with _quiet():
            Server.remove_player_timeout(server, 'alice')       # used to raise KeyError: the battle is gone
        self.assertEqual(server.game_players, {})

    def test_one_that_leaves_before_the_battle_starts_is_taken_out_at_once(self):
        battle = _Battle(WAIT)
        server = _server_with(battles={1: battle}, seats={'bob': {'uid': 0, 'game_id': 1, 'status': DISCONNECT}})
        with _quiet():
            Server.remove_player_timeout(server, 'bob')
        self.assertEqual((server.game_players, battle.removed), ({}, [0]))

    def test_one_that_is_back_keeps_its_seat(self):
        battle = _Battle(START)
        carol = {'uid': 1, 'game_id': 1, 'status': READY}
        server = _server_with(battles={1: battle}, seats={'carol': carol})
        with _quiet():
            Server.remove_player_timeout(server, 'carol')
        self.assertEqual((server.game_players, battle.removed), ({'carol': carol}, []))

    def test_stopping_the_server_while_a_seat_is_waited_for(self):
        battle = _Battle(START)
        server = _server_with(battles={1: battle}, seats={'carol': {'uid': 1, 'game_id': 1, 'status': DISCONNECT}})
        with patch('net.server.time.sleep', side_effect=lambda seconds: server.game_players.clear()), _quiet():
            Server.remove_player_timeout(server, 'carol')       # stopping the server clears the seats meanwhile
        self.assertEqual((server.game_players, battle.removed), ({}, []))

    def test_a_socket_whose_seat_is_gone(self):
        socket = _Socket()
        alice = {'uid': 0, 'game_id': 1, 'status': READY}
        server = _server_with([socket], ['alice'], seats={'alice': alice})
        with patch('net.server.Thread', _NoThread), _quiet():
            Server.client_disconnected(server, socket)         # the ordinary way out
            self.assertEqual((alice['status'], server.clients), (DISCONNECT, []))
            Server.client_disconnected(server, socket)         # used to raise ValueError: listed no more
            server.game_players = {}                            # what stopping the server leaves
            Server.remove_player(server, socket)                # used to raise KeyError
        self.assertEqual(server.clients, [])


class TierMatchmakingAndWaitDisconnectTests(unittest.TestCase):
    """Online per-tier matchmaking queues (pending issue 89) and waiting-room disconnect cleanup
    (pending issue 163): lower-tier teams may play up with a lower-tier recommendation notice,
    higher-tier teams may not play down, different tiers wait in separate queues, and a client
    disconnecting while waiting never strands the next two clients in separate games."""

    def make_server(self):
        server = _server_with([], [])
        server.game_id = 0
        server.game_clients = {}
        server.get_redis_user = lambda name: None
        server.create_redis_user = lambda user, password: None
        started = []

        def create_waiting():
            server.game_id += 1
            battle = _Battle(WAIT, players=0)
            battle.game_id = server.game_id
            battle.session = None
            battle.end = False
            battle.match_tier = None
            battle.remove_player = lambda uid: (battle.removed.append(uid), battle.players.pop(uid))
            server.games[battle.game_id] = battle
            server.game_clients[battle.game_id] = []
            return battle

        server.create_game = create_waiting
        server.start_session = lambda game: (started.append(game), setattr(game, 'session', _Session(game)))
        return server, started

    def login_client(self, server, name, wire):
        sock = _Client()
        server.clients.append(sock)
        sock.hold(protocol.encode(protocol.login(protocol.VERSION, name, 'pw', wire)))
        with _quiet():
            server.read_client(sock)
        return sock

    def disconnect_waiting(self, server, sock):
        with patch('net.server.Thread', _NoThread), _quiet():
            Server.client_disconnected(server, sock)
            name = server.game_players and next((k for k, v in server.game_players.items() if v['socket'] is sock), None)
        return name

    def test_different_tiers_do_not_cross_pair_and_same_tier_pairs(self):
        server, started = self.make_server()
        ou1 = self.login_client(server, 'ou1', 'PRESET|3')
        uu1 = self.login_client(server, 'uu1', 'PRESET|392')
        self.assertEqual(started, [])
        self.assertEqual(server.game_players['ou1']['game_id'], 1)
        self.assertEqual(server.game_players['uu1']['game_id'], 2)
        self.assertEqual(set(server.waiting_games), {'ou', 'uu'})
        ou2 = self.login_client(server, 'ou2', 'RANDOM|ou')
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0].game_id, 1)
        self.assertEqual(server.game_players['ou2']['game_id'], 1)
        self.assertNotIn('ou', server.waiting_games)
        self.assertIn('uu', server.waiting_games)
        uu2 = self.login_client(server, 'uu2', 'RANDOM|uu')
        self.assertEqual(len(started), 2)
        self.assertEqual(started[1].game_id, 2)
        self.assertEqual(server.waiting_games, {})
        self.assertEqual(len(ou1.written), 1)
        self.assertEqual(len(uu1.written), 1)

    def test_uu_team_can_play_up_in_ou_with_notice_and_preserves_match_tier(self):
        from data.teams import tier_mismatch_notice
        server, started = self.make_server()
        ou1 = self.login_client(server, 'ou_player', 'RANDOM|ou')
        uu_up = self.login_client(server, 'uu_player', 'PRESET|392|ou')
        self.assertEqual(len(started), 1)
        game = started[0]
        self.assertEqual(server.game_players['uu_player']['game_id'], game.game_id)
        self.assertEqual((game.match_tier, game._fixed_match_tier), ('ou', 'ou'))
        self.assertEqual(server.waiting_games, {})
        # Seat 0 got hello only; seat 1 got hello + lower-tier recommendation notice.
        self.assertEqual(ou1.written, [protocol.encode(protocol.hello(game.game_id, 0))])
        self.assertEqual(uu_up.written, [
            protocol.encode(protocol.hello(game.game_id, 1)),
            protocol.encode(protocol.notice(tier_mismatch_notice('uu', 'ou'))),
        ])

    def test_higher_tier_team_is_refused_on_login_and_rematch_when_playing_down(self):
        from ui.setup_choices import tier_down_message
        server, started = self.make_server()
        bad = self.login_client(server, 'ou_down', 'PRESET|3|uu')
        expected = protocol.encode(protocol.refused('tier', 'ou_down', tier_down_message('ou', 'uu')))
        self.assertEqual(bad.written, [expected])
        self.assertTrue(bad.closed)
        self.assertEqual((server.online_users, server.game_players, server.waiting_games, server.games), ([], {}, {}, {}))

        # Rematch play-down is also rejected without seating the player in a waiting game.
        alice = _Client()
        server = _server_with([alice], ['alice'], seats={'alice': seat(0, 1, END, alice)})
        server.game_id = 1
        server.game_clients = {1: [alice]}
        server.get_redis_user = lambda name: None
        alice.hold(protocol.encode({'type': 'rematch', 'game': 1, 'team': 'PRESET|153|ou'}))
        with _quiet():
            server.read_client(alice)
        self.assertEqual(alice.written, [protocol.encode(protocol.notice(tier_down_message('ubers', 'ou')))])
        self.assertEqual((server.waiting_games, server.game_players['alice']['game_id']), ({}, 1))

    def test_disconnect_while_waiting_login_does_not_strand_next_two(self):
        """Pending issue 163: Alice logs in, disconnects while waiting; Bob and Carol then log in
        and must pair in the same game rather than being split across two waiting games."""
        server, started = self.make_server()
        alice = self.login_client(server, 'alice', 'PRESET|3')
        self.assertEqual(server.game_players['alice']['game_id'], 1)
        with patch('net.server.Thread', _NoThread), _quiet():
            Server.client_disconnected(server, alice)
            Server.remove_player_timeout(server, 'alice')
        self.assertEqual((server.waiting_games, server.games, server.game_clients, server.game_players),
                         ({}, {}, {}, {}))
        bob = self.login_client(server, 'bob', 'PRESET|3')
        carol = self.login_client(server, 'carol', 'RANDOM|ou')
        self.assertEqual(len(started), 1)
        self.assertEqual(server.game_players['bob']['game_id'], server.game_players['carol']['game_id'])
        self.assertEqual(started[0].game_id, server.game_players['bob']['game_id'])
        self.assertEqual(server.waiting_games, {})
        self.assertEqual(len(bob.written), 1)
        self.assertEqual(len(carol.written), 1)

    def test_disconnect_while_waiting_rematch_does_not_strand_next_two(self):
        """Pending issue 163 (rematch path): after game 1 ends, Alice rematches and disconnects
        while waiting; Bob and Carol then rematch and must pair in the same new game."""
        server, started = self.make_server()
        a0, b0, c0 = _Client(), _Client(), _Client()
        ended_battle = _Battle(END)
        ended_battle.game_id = 1
        ended_battle.end = True
        server.games = {1: ended_battle}
        server.game_clients = {1: [a0, b0]}
        server.game_id = 1
        server.clients = [a0, b0, c0]
        server.client_key = {a0: 'alice', b0: 'bob', c0: 'carol'}
        server.game_players = {
            'alice': seat(0, 1, READY, a0),
            'bob': seat(1, 1, READY, b0),
            'carol': seat(0, 1, READY, c0),
        }
        a0.hold(protocol.encode({'type': 'rematch', 'game': 1, 'team': 'PRESET|3'}))
        with _quiet():
            server.read_client(a0)
        self.assertIn('ou', server.waiting_games)
        with patch('net.server.Thread', _NoThread), _quiet():
            Server.client_disconnected(server, a0)
            Server.remove_player_timeout(server, 'alice')
        # Alice's new waiting game (2) is removed; ended game 1 remains untouched.
        self.assertEqual((server.waiting_games, server.games, server.game_clients),
                         ({}, {1: ended_battle}, {1: [a0, b0]}))
        b0.hold(protocol.encode({'type': 'rematch', 'game': 1, 'team': 'PRESET|3'}))
        c0.hold(protocol.encode({'type': 'rematch', 'game': 1, 'team': 'RANDOM|ou'}))
        with _quiet():
            server.read_client(b0)
            server.read_client(c0)
        self.assertEqual(len(started), 1)
        self.assertEqual(server.game_players['bob']['game_id'], server.game_players['carol']['game_id'])
        self.assertEqual(server.waiting_games, {})


class LeavingMidBattleTests(unittest.TestCase):
    """A client that left a battle that was on and did not come back: two minutes later
    the server takes its seat out (``remove_player_timeout`` → ``Game.remove_player``)."""

    def battle(self):
        """A battle of two windows (the '2p' mode), on and waiting for both leads."""
        game = Game(mode='2p')
        game.log.set_latency(0)
        server = _Recording()
        server.games[game.game_id] = game          # as the server lists a battle it has made
        game.set_server(server)
        seats = [_Seat(), _Seat()]
        for uid, seat in enumerate(seats):
            game.set_client(seat)
            game.players[uid].apply_team_choice(TeamChoice(mode='preset', preset_id=uid + 1))
        self.addCleanup(game.shutdown_and_join, 30)     # whatever fails, the battle stops
        match.play(game)                                # a session plays it
        with _quiet():
            self.assertTrue(_wait_until(lambda: all(seat.asked for seat in seats)), 'the leads were not asked for')
        self.assertEqual(game.status, START)
        return game, server, seats

    def test_the_seat_is_taken_out_and_the_one_that_stays_is_told_the_battle_is_over(self):
        game, server, seats = self.battle()
        with _quiet():
            game.remove_player(0)               # used to raise IndexError: seat 1 had moved to place 0
        self.assertTrue(game.end)
        self.assertEqual([seat.asked[-1] for seat in seats], [Signal.End, Signal.End])
        self.assertEqual(server.games, {})      # no longer listed: nothing more is written to it
        with _quiet():
            game.remove_player(1)               # used to raise IndexError: there is no place 1 any more
        self.assertEqual([player.pid for player in game.players], [0, 1])   # a battle that is over is left as it is

    def test_one_that_leaves_as_the_second_client_comes(self):
        """Both clients are there and the battle is not marked as started yet (a moment
        after the second login): the one that leaves takes the battle down with it.  It
        used to be left with one player, going on to die in its thread.  Nothing starts a
        session for a battle that is over."""
        game = Game(mode='2p')
        server = _Recording()
        server.games[game.game_id] = game
        game.set_server(server)
        for uid in range(2):
            game.set_client(_Seat())
            game.players[uid].apply_team_choice(TeamChoice(mode='preset', preset_id=uid + 1))
        self.assertEqual((game.status, len(game.players)), (WAIT, 2))
        self.addCleanup(game.shutdown_and_join, 30)
        with _quiet():
            game.remove_player(0)
        self.assertTrue(game.end)
        self.assertEqual([player.pid for player in game.players], [0, 1])   # left as it is
        self.assertEqual(server.games, {})
        with _quiet():
            game.shutdown_and_join(10)            # closing it again hurts nothing: there is nothing playing it
        self.assertEqual((game.end, game.session), (True, None))

    def test_a_battle_that_waits_for_its_second_client_keeps_waiting(self):
        """A client that leaves while no opponent is there is taken out of the battle, which
        stays for whoever logs in next: only a battle that had both clients ends with one."""
        game = Game(mode='online')
        self.addCleanup(game.shutdown_and_join)
        self.assertEqual(game.add_player(name='alice'), 0)
        with _quiet():
            game.remove_player(0)
        self.assertEqual((game.end, game.players), (False, []))
        self.assertEqual(game.add_player(name='bob'), 0)            # the next client to log in
        self.assertEqual([player.name for player in game.players], ['bob'])

    def test_a_seat_taken_out_while_the_battle_is_in_a_turn(self):
        """The session's thread is in the middle of a turn when the server takes a seat out.  The
        players that are left are found by their place (``get_state``): with the seat gone the
        thread raised IndexError.  What it went on to do was to count the battle, which
        ``force_end`` had taken off the server: KeyError."""
        chance = _no_chance()
        chance.__enter__()
        self.addCleanup(chance.__exit__, None, None, None)
        game, server, seats = self.battle()
        session = game.session
        inside, go = threading.Event(), threading.Event()
        real_move = game.utils.use_move         # the first move of the turn is where the battle is held

        def held_move(*args, **kwargs):
            inside.set()                       # the battle is in its turn, and stays there ...
            go.wait(20)
            return real_move(*args, **kwargs)
        game.utils.use_move = held_move
        with _quiet():
            for uid in (0, 1):                 # both leads are handed in, as the windows hand them in ...
                self.assertTrue(session.agents[uid].answer({'type': ActionType.Switch, 'item': 0}))
            self.assertTrue(_wait_until(lambda: [seat.asked[-1] for seat in seats] == [Signal.Move] * 2),
                            'the moves were not asked for')
            for uid in (0, 1):                 # ... and both moves: the turn is played
                self.assertTrue(session.agents[uid].answer({'type': ActionType.Common, 'item': 0}))
            self.assertTrue(inside.wait(20), 'the battle did not get to its turn')
            game.remove_player(0)              # the server takes seat 0 out meanwhile
            go.set()                           # ... until the seat is out
            self.assertTrue(session.join(20), 'the session did not end')
        self.assertEqual(session.outcome.kind, CANCELLED)   # ended there: no turn of it raised
        self.assertEqual([player.pid for player in game.players], [0, 1])    # a battle that is over is left as it is
        self.assertEqual((server.games, server.results), ({}, []))            # off the server, and not counted
        self.assertEqual([seat.asked[-1] for seat in seats], [Signal.End] * 2)

    def test_the_seats_are_taken_out_one_at_a_time(self):
        game, server, seats = self.battle()
        ending, go_on = threading.Event(), threading.Event()
        force_end = game.force_end

        def slow_end(rmv=True):
            if not ending.is_set():             # the first seat: in the middle of ending the battle ...
                ending.set()
                go_on.wait(20)
            force_end(rmv)
        game.force_end = slow_end
        errors, second_out = [], threading.Event()

        def take_out(uid, after=None):
            if after is not None:
                after.wait(20)                  # the second seat, once the first is in there
            try:
                with _quiet():
                    game.remove_player(uid)
            except Exception as e:
                errors.append(e)
            finally:
                if after is not None:
                    second_out.set()
        first = threading.Thread(target=take_out, args=(0,))
        second = threading.Thread(target=take_out, args=(1, ending))
        first.start()
        second.start()
        try:
            self.assertTrue(ending.wait(20))
            second.join(0.5)
            self.assertFalse(second_out.is_set())    # ... and the second seat waits for it
        finally:
            go_on.set()
            first.join(20)
            second.join(20)
        self.assertEqual(errors, [])
        self.assertTrue(game.end)
        self.assertEqual([player.pid for player in game.players], [0, 1])

    def test_the_seat_is_forgotten_whatever_the_battle_did(self):
        class _Angry(_Battle):
            def remove_player(self, uid):
                raise RuntimeError('the battle is in a bad way')
        dan = {'uid': 0, 'game_id': 1, 'status': DISCONNECT}
        server = _server_with(battles={1: _Angry(END)}, seats={'dan': dan})
        with self.assertRaises(RuntimeError):
            Server.remove_player_timeout(server, 'dan')
        self.assertEqual(server.game_players, {})  # it used to keep the seat: dan could never log in again




if __name__ == '__main__':
    unittest.main()
