# -*- coding: utf-8 -*-
"""Tests of the game server (``main/server.py``) and of how a battle's result is counted
for it (``main/game.py``).  Found while the web client (``main/web_server.py``) was built,
which sits on both:

* the win of an online battle was written to Redis for the seat that *lost*, and a battle
  that nobody lost was counted as a win for the second seat;
* a line the operator sent to everybody took the place of the last state that a client
  coming back is given again, and the line stopped at the first client not logged in yet;
* a client that left after its battle was over, or after 停止服务器, raised in a thread or
  a slot of the server (PyQt5 ends the process on an exception in a slot);
* two messages a client sent close together arrived as one read and were read as one: an
  action followed by a surrender raised out of the slot, which ended the server;
* ``python main/server.py``, the way the README starts the window, could not find the
  repository's modules;
* a client that left a battle that was on and did not come back had its seat taken out
  before the battle was ended; with seat 0 that raised IndexError in the thread of the
  client and again in the other seat's, so both seats stayed in the server's book and
  the next login of those names was a reconnect to a battle that was gone;
* a window's player whose battle ended while it waited for the window's answer raised
  TypeError in its thread;
* the threads of the battles wrote to the clients' ``QTcpSocket`` themselves, which Qt
  does not allow: the event loop of the window crashed now and then, or turned for ever;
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
* 停止服务器 went through the list of the battles while the thread of one of them took
  it off the list: RuntimeError in the slot of the window, which ends the server;
* a client that came back after its battle had ended and been taken off the server
  (it was away at the time): the thread of its connection raised KeyError, and the
  client waited for a state for ever.

No Redis and no event loop are needed: the server is given the few attributes these
methods read, and a battle records its result itself.  The web client's own tests, with
the real server and a stand-in for Redis, are in ``tests/test_web_server.py``.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import FunctionType, SimpleNamespace
from unittest.mock import patch

from PyQt5.QtNetwork import QTcpSocket

import lib.read_team as read_team_mod
import main.player as player_mod
from lib.const import Signal, SwitchType
from main.game import Game
from main.server import DISCONNECT, END, READY, START, WAIT, Server
from main.team_selection import TeamChoice
from main.ui_player import myPlayer
from tests.test_engine_mold_breaker import _Pin, _Pinned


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


def server_last(server):
    """The last state of alice's seat as the server keeps it."""
    return server.last_msg['alice']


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
        self.addCleanup(chance.__exit__, None, None, None)   # after the battle's threads have stopped
        game = Game(mode='test', ai_level='random')
        game.game_nums = 1
        game.log.set_latency(0)                 # the window paces its lines; a test need not
        server = _Recording()
        server.games[game.game_id] = game          # as the server lists a battle it has made
        game.set_server(server)
        seats = [_Seat(), _Seat()]
        for seat in seats:
            game.set_client(seat)
        game.start()
        self.addCleanup(game.shutdown_and_join)  # whatever fails, the threads of the battle stop
        return game, server, seats

    def test_a_battle_that_is_given_up_is_a_win_for_the_other_seat(self):
        game, server, seats = self.battle()
        with _quiet():
            self.assertTrue(_wait_until(lambda: all(seat.asked for seat in seats)))   # the leads are asked for
            game.surrender(1)
            game.thread.join(20)
        self.assertEqual(game.log.loser, game.players[1].name)
        self.assertEqual(server.results, [[1, 0]])          # used to be [0, 1]: the seat that gave up

    def test_a_battle_that_is_played_out_is_a_win_for_the_seat_that_did_not_lose(self):
        game, server, seats = self.battle()
        with _quiet():
            game.thread.join(120)
        self.assertFalse(game.thread.is_alive(), 'the pinned battle did not end')
        loser = game.log.loser
        # the round limit leaves nobody the loser: nobody has won either (it used to be seat 1)
        self.assertEqual(server.results, [[0, 0] if loser is None else
                                          [0, 1] if loser == game.players[0].name else [1, 0]])


class _Line(object):
    """A client's socket as ``send_message`` needs it."""

    def __init__(self, connected=True):
        self.connected, self.written = connected, []

    def state(self):
        return QTcpSocket.ConnectedState if self.connected else QTcpSocket.UnconnectedState

    def write(self, data):
        self.written.append(bytes(data))

    def flush(self):
        pass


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


class _Battle(object):
    def __init__(self, status, players=2):
        self.status, self.removed = status, []
        self.actions, self.surrendered = [], []
        self.players = [SimpleNamespace(_team_configured=False) for _ in range(players)]
        self.game_id = None

    def get_player(self, uid):
        return self.players[uid]

    def add_player(self, player=None, name=None):
        self.players.append(SimpleNamespace(_team_configured=False, name=name))
        return len(self.players) - 1

    def get_status(self):
        return self.status

    def remove_player(self, uid):
        self.removed.append(uid)

    def send_action(self, uid, action):
        self.actions.append((uid, action))

    def surrender(self, uid):
        self.surrendered.append(uid)


class _Incoming(object):
    """A logged-in client's socket as ``read_client`` reads it: what came over the wire."""

    def __init__(self, data=''):
        self.batches = []
        self.hold(data)

    def hold(self, data):
        """``data`` arrives, all of it in one read."""
        if data:
            self.batches.append(data.encode('utf-8'))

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
    asks for is written at once, as the window's thread would write it."""

    def __init__(self, server):
        self.server = server

    def emit(self, client, cell):
        Server._write(self.server, client, cell)


def _server_with(clients=(), names=(), battles=None, seats=None):
    """A ``Server`` that is no QTcpServer: ``client_key`` maps a socket to its user name."""
    server = _bind(_StandIn())
    server._writing = _AtOnce(server)
    server.clients = list(clients)
    server.client_key = dict((client, name) for client, name in zip(clients, names) if name)
    server.game_clients = {1: [client for client, name in zip(clients, names) if name]}
    server.last_msg = {}
    server.games = battles if battles is not None else {}
    server.game_players = seats if seats is not None else {}
    server.pending_team_wire = {}
    server.last_team_wire = {}
    server.online_users = []
    server.removed_socket = []
    server.game_waiting = None
    server._waiting_lock = threading.Lock()
    server._seats_lock = threading.Lock()
    said = []
    server.signals = SimpleNamespace(status_updated=SimpleNamespace(emit=lambda text: None),
                                     new_message=SimpleNamespace(emit=said.append))
    server.said = said                              # what the server window is told
    return server


class _NoThread(object):
    """``Thread`` that starts nothing: what the thread would do has its own tests."""

    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass


class LinesToEverybodyTests(unittest.TestCase):
    """What the server's threads ask to have written (``send_message``, ``resend``): who gets
    it, and what is kept to be given again; the writing itself is ``_write``, on the window's
    thread (``tests/test_web_server.py`` has the real server)."""

    def test_what_is_asked_for_is_written_by_the_window_s_thread_alone(self):
        alice = _Line()
        server = _server_with([alice], ['alice'])
        asked = []
        server._writing = SimpleNamespace(emit=lambda client, cell: asked.append((client, cell)))
        with patch('builtins.print'):                 # the server says what it sends
            Server.send_message(server, "{'state': 1}", 1, 0)
            server.last_msg['alice'] = b"{'state': 1}^"
            Server.resend(server, alice)
        self.assertEqual(asked, [(alice, b"{'state': 1}^"), (alice, b"{'state': 1}^")])
        self.assertEqual(alice.written, [])            # nothing was written by whoever asked
        Server._write(server, alice, b'later^')
        alice.connected = False
        Server._write(server, alice, b'too late^')
        self.assertEqual(alice.written, [b'later^'])    # only while the client is connected

    def test_a_line_to_everybody_leaves_the_last_state_of_a_seat_alone(self):
        newcomer, alice, gone, bob = _Line(), _Line(), _Line(connected=False), _Line()
        server = _server_with([newcomer, alice, gone, bob], [None, 'alice', None, 'bob'])
        with _quiet():
            Server.send_message(server, "{'state': 1}", 1, 0)             # a state of alice's seat
            Server.send_message(server, '~Server goes down in a minute')   # the operator's 发送 button
        self.assertEqual(alice.written, [b"{'state': 1}^", b'~Server goes down in a minute^'])
        self.assertEqual(bob.written, [b'~Server goes down in a minute^'])
        self.assertEqual((newcomer.written, gone.written), ([], []))       # not logged in yet, no longer there
        # what a client that comes back is given again (resend) is the state of its seat, not the line
        self.assertEqual(server.last_msg, {'alice': b"{'state': 1}^"})


class ComingBackTests(unittest.TestCase):
    """A client that comes back to its battle is given the newest state of its seat again.
    The state the battle sent in the moment between the client's login and its new socket
    being put into the seat (``verify_client``) used to be dropped, and the client was given
    the one from before."""

    def setUp(self):
        self.away = _Client(connected=False)              # the socket alice left on
        self.server = _server_with([self.away, _Client()], ['alice', 'bob'], battles={1: _Battle(START)},
                                   seats={'alice': {'uid': 0, 'game_id': 1, 'status': DISCONNECT},
                                          'bob': {'uid': 1, 'game_id': 1, 'status': READY}})

    def login_again(self, socket):
        """The login line alice writes on ``socket``, read as the window reads it."""
        self.server.get_redis_user = lambda name: {'pwd': 'kept'}
        socket.hold('$alice$pw|TEAM|PRESET|1')
        with patch('main.server.check_password_hash', lambda kept, given: True), _quiet():
            self.server.read_client(socket)

    def test_it_is_the_newest_state_of_the_seat_that_the_client_comes_back_to(self):
        back = _Client()
        with _quiet():
            Server.send_message(self.server, "{'round': 2}", 1, 0)           # while alice is away
            self.login_again(back)                                           # the window reads her line
            Server.send_message(self.server, "{'round': 2, 'ask': 'switch'}", 1, 0)   # the battle, just before
            Server.verify_client(self.server, back)                          # the thread of her connection
            Server.send_message(self.server, "{'round': 3}", 1, 0)           # from now on to her new socket
        self.assertEqual(self.away.written, [])                              # nobody writes to a socket that is gone
        self.assertEqual(back.written, [b"{'round': 2, 'ask': 'switch'}^", b"{'round': 3}^"])
        self.assertEqual(server_last(self.server), b"{'round': 3}^")

    def test_a_state_sent_while_the_seat_is_handed_over_is_not_lost(self):
        """Two threads: the battle's, held in the middle of looking the seat up, and the one
        of the client's new connection, which puts her new socket into the seat meanwhile."""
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
        sender = threading.Thread(target=Server.send_message, args=(self.server, "{'round': 3}", 1, 0),
                                  name='the battle')
        with _quiet():
            Server.send_message(self.server, "{'round': 2}", 1, 0)           # while alice is away
            self.server.client_key = _Held(self.server.client_key)
            sender.start()
            self.assertTrue(inside.wait(10))
            self.login_again(back)                                           # her name goes to her new socket
            hers = threading.Thread(target=Server.verify_client, args=(self.server, back), name='her connection')
            hers.start()
            go.set()
            sender.join(20)
            hers.join(20)
        self.assertEqual(held, ['the battle'])                               # it was the battle's thread that was held
        self.assertFalse(sender.is_alive() or hers.is_alive())
        self.assertEqual((self.away.written, back.written), ([], [b"{'round': 3}^"]))   # the newest state, once

    def test_one_that_comes_back_after_its_battle_is_over_and_gone(self):
        """The battle ended and was taken off the server (``remove_game``) while the client
        was away.  It is given the end of its battle again, keeps its seat (a rematch is how
        it goes on, as for a client that stayed), and is put in a new battle when it asks.
        ``verify_client`` used to raise KeyError in the thread of the connection."""
        back = _Client()
        server = self.server
        ended = b"{'state': {'loser': 'bob'}, 'action_required': 3}^"      # what its seat was told last
        server.games, server.game_clients, server.game_id = {}, {}, 1     # the battle is over and gone
        server.last_msg['alice'] = ended

        def create_game():                     # the server's, without the engine and its thread
            server.game_id += 1
            battle = _Battle(WAIT, players=0)
            battle.game_id = server.game_id
            server.games[battle.game_id] = battle
            server.game_clients[battle.game_id] = []
            return battle
        server.create_game = create_game
        with _quiet():
            self.login_again(back)
            Server.verify_client(server, back)                # used to raise KeyError: the battle is gone
            self.assertEqual(back.written, [ended])           # it is told that its battle is over
            self.assertEqual(server.game_players['alice']['status'], READY)
            back.hold('__REMATCH__|TEAM|PRESET|1')            # and a rematch is not ignored
            server.read_client(back)
        self.assertEqual(server.game_players, {'bob': {'uid': 1, 'game_id': 1, 'status': READY},     # as it was
                                               'alice': {'uid': 0, 'game_id': 2, 'status': READY}})
        self.assertEqual((server.game_waiting.game_id, server.game_clients), (2, {2: [back]}))

    def test_a_battle_the_server_lists_no_more(self):
        """停止服务器 while the thread of a battle is still sending, or a battle that is over
        and gone: there is nobody to send to.  The thread used to raise KeyError."""
        alice = _Line()
        server = _server_with([alice], ['alice'])
        with _quiet():
            Server.send_message(server, "{'round': 2}", 1, 0)
            server.games, server.game_clients = {}, {}        # what flush_server leaves meanwhile
            Server.send_message(server, "{'round': 3}", 1, 0)
        self.assertEqual(alice.written, [b"{'round': 2}^"])


class MessagesOfAClientTests(unittest.TestCase):
    """The messages of a client, one at a time, whatever the socket handed over together."""

    def test_what_arrives_together_is_read_one_message_at_a_time(self):
        split = Server.split_messages
        move = "{'type': 0, 'item': 3}"
        self.assertEqual(split(move), [move])
        self.assertEqual(split('__SURRENDER__'), ['__SURRENDER__'])
        self.assertEqual(split(' __REMATCH__|TEAM|PRESET|7 '), ['__REMATCH__|TEAM|PRESET|7'])
        # an action and a surrender sent one after the other: two messages, read as two
        self.assertEqual(split(move + '__SURRENDER__'), [move, '__SURRENDER__'])
        self.assertEqual(split(move + ' ' + move), [move, move])
        wire = '__REMATCH__|TEAM|TEXT|' + 'cGVrYS8v' * 40
        self.assertEqual(split(wire + move + '__SURRENDER____REMATCH__'),
                         [wire, move, '__SURRENDER__', '__REMATCH__'])
        self.assertEqual(split('__REMATCH__' + move), ['__REMATCH__', move])
        for odd in ('nonsense', "{'type': 'a', 'item': 1}", "{'type': 1.5, 'item': 0}__SURRENDER__"):
            self.assertEqual(split(odd), [odd])        # not an action as the clients write them: as before
        self.assertEqual(split(''), [])

    def test_a_message_that_cannot_be_read_is_said_in_the_window_not_raised(self):
        battle = _Battle(START)
        incoming = _Incoming("{'type': 0, 'item': 0}__SURRENDER__")     # sent one after the other
        server = _server_with([incoming], ['alice'], battles={1: battle},
                              seats={'alice': {'uid': 0, 'game_id': 1, 'status': READY}})
        with _quiet():
            server.read_client(incoming)                # used to raise SyntaxError: read as one message
            for odd in ('nonsense', "{'type': 0, 'item': "):
                incoming.hold(odd)                      # used to raise out of the slot of readyRead,
                server.read_client(incoming)            # which ends the process (PyQt5)
        self.assertEqual(battle.actions, [(0, {'type': 0, 'item': 0})])   # the move was made
        self.assertEqual(battle.surrendered, [0])                         # and then given up
        self.assertEqual(server.said[:2], ["Client: {'type': 0, 'item': 0}", 'Client: __SURRENDER__ uid=0'])
        self.assertEqual(len(server.said), 4)
        self.assertTrue(all(line.startswith('Client: could not read ') for line in server.said[2:]), server.said)


class StoppingTheServerTests(unittest.TestCase):

    def test_a_battle_that_leaves_the_list_while_the_others_are_ended(self):
        """停止服务器 ends every battle that is listed, one after the other.  Told that it is
        over, the thread of a battle takes it off the list a moment later (``remove_game``),
        while the window is still going through the list: that used to raise RuntimeError
        in the slot of the window, and PyQt5 ends the process on one."""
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
        with patch('main.server.time.sleep', side_effect=lambda seconds: server.game_players.clear()), _quiet():
            Server.remove_player_timeout(server, 'carol')       # 停止服务器 clears the seats meanwhile
        self.assertEqual((server.game_players, battle.removed), ({}, []))

    def test_a_socket_whose_seat_is_gone(self):
        socket = _Socket()
        alice = {'uid': 0, 'game_id': 1, 'status': READY}
        server = _server_with([socket], ['alice'], seats={'alice': alice})
        with patch('main.server.Thread', _NoThread), _quiet():
            Server.client_disconnected(server, socket)         # the ordinary way out
            self.assertEqual((alice['status'], server.clients), (DISCONNECT, []))
            Server.client_disconnected(server, socket)         # used to raise ValueError: listed no more
            server.game_players = {}                            # what 停止服务器 leaves
            Server.remove_player(server, socket)                # used to raise KeyError
        self.assertEqual(server.clients, [])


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
        game.start()
        self.addCleanup(game.shutdown_and_join)     # whatever fails, the threads of the battle stop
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
        used to be left with one player, going on to die in its thread."""
        game = Game(mode='2p')
        server = _Recording()
        server.games[game.game_id] = game
        game.set_server(server)
        for uid in range(2):
            game.set_client(_Seat())
            game.players[uid].apply_team_choice(TeamChoice(mode='preset', preset_id=uid + 1))
        self.assertEqual((game.status, len(game.players)), (WAIT, 2))
        self.addCleanup(game.shutdown_and_join)
        with _quiet():
            game.remove_player(0)
        self.assertTrue(game.end)
        self.assertEqual([player.pid for player in game.players], [0, 1])   # left as it is: its thread may still be in it
        self.assertEqual(server.games, {})
        game.start()                                 # its thread finds the battle over and returns
        game.thread.join(20)
        self.assertFalse(game.thread.is_alive())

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

    def test_a_switch_asked_for_inside_a_turn_is_not_waited_for_once_the_battle_is_over(self):
        """U-turn and the like: the turn flow asks a seat for its next Pokémon inside the turn and the
        game waits for it (``Game._switch_in_turn``).  When the battle ends meanwhile (a surrender,
        a window that closes), the seat's thread hands nothing in: the thread of the battle
        used to wait for ever, and so did every process that had started such a battle."""
        game, server, seats = self.battle()
        back = threading.Event()

        def ask():
            with _quiet():
                game._switch_in_turn(0)
            back.set()
        asker = threading.Thread(target=ask, daemon=True)
        asker.start()
        self.assertTrue(_wait_until(lambda: game.players[0].status == Signal.Switch_in_turn), 'the seat was not asked')
        with _quiet():
            game.surrender(1)                     # the other seat gives up while the choice is waited for
        self.assertTrue(back.wait(5), "the battle's thread still waits for the switch")
        game.thread.join(5)
        self.assertFalse(game.thread.is_alive())

    def test_a_seat_taken_out_while_the_battle_is_in_a_turn(self):
        """The thread of the battle is in the middle of a turn when the server takes a seat
        out.  The players that are left are found by their place (``get_state``): with the
        seat gone the thread raised IndexError.  What it went on to do was to count the
        battle, which ``force_end`` had taken off the server: KeyError."""
        chance = _no_chance()
        chance.__enter__()
        self.addCleanup(chance.__exit__, None, None, None)
        outcome, finished = [], threading.Event()
        real_mainloop = Game.mainloop

        def noted(game):
            try:
                real_mainloop(game)
            except Exception as e:                 # what the thread would only print
                outcome.append(repr(e))
            else:
                outcome.append('ended')
            finally:
                finished.set()
        with patch.object(Game, 'mainloop', noted):
            game, server, seats = self.battle()
            inside, go = threading.Event(), threading.Event()
            real_move = game.utils.use_move        # the first move of the turn is where the battle is held

            def held_move(*args, **kwargs):
                inside.set()                       # the battle is in its turn, and stays there ...
                go.wait(20)
                return real_move(*args, **kwargs)
            game.utils.use_move = held_move
            with _quiet():
                for uid in (0, 1):                 # both leads are handed in ...
                    game.send_action(uid, {'type': 3, 'item': 0})
                self.assertTrue(_wait_until(lambda: [seat.asked[-1] for seat in seats] == [Signal.Move] * 2),
                                'the moves were not asked for')
                for uid in (0, 1):                 # ... and both moves: the turn is played
                    game.send_action(uid, {'type': 0, 'item': 0})
                self.assertTrue(inside.wait(20), 'the battle did not get to its turn')
                game.remove_player(0)              # the server takes seat 0 out meanwhile
                go.set()                           # ... until the seat is out
            self.assertTrue(finished.wait(20), 'the thread of the battle did not end')
        self.assertEqual(outcome, ['ended'])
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


class _EndedBattle(object):
    """What a player reads of its game: over, without the player's own status saying so."""

    def __init__(self):
        self.end = True


class PlayerOfAnEndedBattleTests(unittest.TestCase):
    """A window's player waits for the window's answer; the battle may end while it does."""

    def test_nothing_is_handed_in_once_the_battle_is_over(self):
        player = myPlayer()
        player.set_game(_EndedBattle(), 0, None, None, 'ann')
        with _quiet():
            player.status = Signal.Switch          # asked for a lead; the window never answered
            self.assertIsNone(player.gen_valid_switch(SwitchType.End_turn))   # used to raise TypeError
            player.status = Signal.Move
            self.assertIsNone(player.gen_valid_action())


class RunningByPathTests(unittest.TestCase):
    """``python main/server.py``: the window, started the way the README says."""

    def test_the_window_starts_when_the_file_is_run_by_its_path(self):
        # A script run by its path has its own directory first on sys.path, not the
        # repository root: the imports of the window used to end in ModuleNotFoundError
        # as soon as it was started.
        env = dict(os.environ)
        env.pop('PYTHONPATH', None)                   # a plain checkout, started from anywhere
        env['QT_QPA_PLATFORM'] = 'offscreen'
        env['PYTHONUNBUFFERED'] = '1'
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              'main', 'server.py')
        process = subprocess.Popen([sys.executable, script], cwd=tempfile.mkdtemp(), env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        lines = []
        reader = threading.Thread(target=lambda: lines.extend(
            raw.decode('utf-8', 'replace') for raw in process.stdout), daemon=True)
        reader.start()
        try:
            end = time.time() + 120                  # the window prints this when it is built
            while (time.time() < end and process.poll() is None
                   and not any('server init' in line or 'Traceback' in line for line in lines)):
                time.sleep(0.05)
            output = ''.join(lines)
            self.assertIn('server init', output, output[-2000:])
            self.assertNotIn('Traceback', output, output[-2000:])
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=60)


if __name__ == '__main__':
    unittest.main()
