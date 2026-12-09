# -*- coding: utf-8 -*-
"""The game server plays its battles on a session (``session/``, stage 4 of the refactor, batch 4d).

    python -m unittest tests.test_server_session -v

The real ``Server`` (``main/server.py``) with a stand-in for Redis behind it and the Qt event loop turned by hand,
as ``tests/test_web_server.py``'s ``GameServerTests`` has it, and clients on the game server's own protocol -- what
the desktop client writes and reads over its line.  What ``tests/test_server.py`` checks with stand-ins for the
battles (the book of the server, what a client that comes back is given) is not gone over here; this is what changed
when the battles came onto a session:

* a battle is played by a session from its second client on, and by nobody before: ``game.thread`` is the session's;
* an action a client wrote before its seat had a session, a second answer to one ask: kept for the next ask, as the
  threaded game's ``myPlayer`` kept it (PENDING_ISSUES 95: the online protocol carries no number of the ask until
  batch 4g);
* a surrender that comes while a turn is played lands between two lines, the same ones for both seats, and the end
  follows it with no ask in between (``docs/plans/STAGE4_SESSION.md``, 4d: the first two differences of the batch);
* the engine raising in a battle: both seats are told that it is over, the battle is taken off the server and nothing
  is counted (the third difference);
* a seat taken out, the server stopped: the session is cancelled and ends; an action a seat cannot hand in aborts the
  battle and nothing is counted; a battle that waits for its second client is left as it was.

Run with a Qt-capable interpreter (QT_QPA_PLATFORM is set here).
"""
import ast
import contextlib
import faulthandler
import io
import os
import random
import socket
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from lib.const import Signal                                                                   # noqa: E402
from session import Session                                                                    # noqa: E402
from tests.test_web_server import _FROM_ANOTHER_THREAD, _Qt, _pick, _qt_messages, _quiet, _until  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ASK, END, MOVE, IN_TURN, LEAD = (Signal.Move, Signal.Switch, Signal.Switch_in_turn), Signal.End, Signal.Move, Signal.Switch_in_turn, Signal.Switch
COMMON, SWITCH = 0, 3             # what a client writes: ActionType.Common (a move by its slot), ActionType.Switch
PASSWORD = 'pw'                       # the stand-in for Redis takes any password a new name comes with
TEAMS = ('PRESET|1', 'PRESET|2')
SEED = 7                              # the engine's generator, seeded in the first seat's ``set_team`` (as tools/wire.py)
NEEDS = 'PyQt5, redis and werkzeug are needed for the game server (as for tests/test_web_server.py)'
SURRENDERED = 'surrendered!'


def has(*modules):
    try:
        for module in modules:
            __import__(module)
    except ImportError:
        return False
    return True


def _read(text):
    """A message as the desktop client reads it back (``eval``); read as the literal it is where that can be."""
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return eval(text)


def opens(text):
    """Whether a line of the log is the one that opens a round."""
    return text.strip().startswith('Round ')


def ended(outcome):
    """``(kind, winner, loser, by)`` of a session's outcome."""
    return outcome.kind, outcome.winner, outcome.loser, outcome.by


class _Line(object):
    """A desktop client's line to the game server: it logs in as ``Client.on_connected`` does, keeps every whole
    message the server sent it (``messages``, in order) and what it wrote (``wrote``).  Nothing is read by itself: the
    test turns the event loop and reads (``take``).  ``pending``: it was asked for something and its client did not
    answer since; ``asks``: how often it was asked; ``ended``: it was told that the battle is over; ``silent``: the
    test's play leaves its asks to the test."""

    def __init__(self, port, name, team):
        self.name = name
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=20)
        self.sock.sendall(('$%s$%s|TEAM|%s' % (name, PASSWORD, team)).encode('utf-8'))
        self.sock.setblocking(False)
        self.buf, self.messages, self.wrote = b'', [], []
        self.pending, self.asks, self.ended, self.silent = False, 0, False, False

    def take(self):
        """What the server wrote since, every whole message; whether anything did."""
        if self.sock is None:
            return False
        try:
            data = self.sock.recv(1 << 16)
        except (BlockingIOError, InterruptedError):
            return False
        except OSError:
            data = b''
        if not data:
            raise AssertionError('%s: the server closed its line' % self.name)
        self.buf += data
        came = False
        while b'^' in self.buf:
            text, self.buf = self.buf.split(b'^', 1)
            if not text.strip():
                continue
            message = _read(text.decode('utf-8'))
            self.messages.append(message)
            asked = message.get('action_required')
            self.pending, self.asks = asked in ASK, self.asks + (asked in ASK)
            self.ended = self.ended or asked == END
            came = True
        return came

    def write(self, text):
        self.wrote.append(text)
        self.sock.sendall(text.encode('utf-8'))

    def answer(self):
        """Answer the ask it was sent last, as the page picks one (``tests/test_web_server._pick``)."""
        assert self.pending, '%s is asked for nothing' % self.name
        message = self.messages[-1]
        self.pending = False
        self.write(str(_pick(message['state'], message['action_required'])))

    def told(self):
        """``(the text of the log, what it was asked for)`` of every message it was sent."""
        return [(message.get('log') or '', message.get('action_required')) for message in self.messages]

    def lines(self):
        """The lines of the log it was sent, stripped."""
        return [text.strip() for text, asked in self.told() if asked is None and text.strip()]

    def asked_for(self):
        """The messages it was asked by, in order."""
        return [message for message in self.messages if message.get('action_required') in ASK]

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


def turn_until(told, who):
    """Where the surrender of ``who`` stands in one seat's stream (``_Line.told``): ``(what the seat was sent from the
    line that opens the turn the surrender is in up to the surrender, the surrender, what came after it)``."""
    places = [i for i, (text, _) in enumerate(told) if text.strip().endswith(who + ' ' + SURRENDERED)]
    assert len(places) == 1, [text for text, _ in told if SURRENDERED in text]
    opened = [i for i in range(places[0]) if opens(told[i][0])][-1]
    return told[opened + 1:places[0]], told[places[0]], told[places[0] + 1:]


@unittest.skipUnless(has('PyQt5', 'redis', 'werkzeug'), NEEDS)
class OnTheServer(unittest.TestCase):
    """A game server of the test's own.  ``make`` (set by a test before a client logs in) is given every battle the
    server makes and gives back what it is to play with; the battles are listed in ``games``."""

    LATENCY = 0                         # the pauses between the lines of the log (0.2 in a server)
    WATCHDOG = 120                      # a test of this class that takes longer is ended with every stack printed

    def setUp(self):
        import main.server as server_mod
        from PyQt5.QtCore import qInstallMessageHandler
        from PyQt5.QtNetwork import QHostAddress
        from tools.standins import _FakeRedis
        qInstallMessageHandler(_qt_messages)
        _FROM_ANOTHER_THREAD.clear()
        faulthandler.dump_traceback_later(self.WATCHDOG, exit=True)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        self.silent = _quiet()
        self.silent.__enter__()
        self.app = _Qt.get()
        self.server_mod = server_mod
        self.redis = _FakeRedis()
        self.lines, self.games, self.make = [], [], lambda game: game
        real_game, latency = server_mod.Game, self.LATENCY

        def quick_game(game_id, mode='test', ai_level=None):
            game = real_game(game_id, mode, ai_level)
            game.log.set_latency(latency)
            add = game.add_player

            def add_player(player=None, name=None):
                uid = add(player, name)
                if uid == 0:                        # the engine's generator seeded before the first team is read
                    set_team = game.get_player(uid).set_team

                    def seeded():
                        random.seed(SEED)
                        set_team()
                    game.get_player(uid).set_team = seeded
                return uid
            game.add_player = add_player
            self.games.append(game)
            return self.make(game)

        self.patcher = patch.object(server_mod, 'Game', quick_game)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.server = server_mod.Server()
        self.server.connect_redis('127.0.0.1', self.redis.port)
        self.assertTrue(self.server.listen(QHostAddress.Any, 0))
        self.port = self.server.serverPort()
        self.addCleanup(self.stop)

    def stop(self):
        """What stopping the server does, then what its tests wait for: the threads of the battles, the seats gone."""
        for line in self.lines:
            line.close()
        self.server.close()
        self.server.flush_server()
        for game in self.games:
            thread = getattr(game, 'thread', None)
            if thread is not None:
                thread.join(10)
                self.assertFalse(thread.is_alive(), 'the session of game %s did not end' % game.game_id)
        for _ in range(300):
            self.pump()
            if not self.server.game_players:
                break
            time.sleep(0.01)
        self.redis.stop()
        self.silent.__exit__(None, None, None)
        from PyQt5.QtCore import qInstallMessageHandler
        qInstallMessageHandler(None)
        self.app.processEvents()
        self.assertEqual(dict(_FROM_ANOTHER_THREAD), {}, 'a socket of a client was used from another thread')

    # ---------------------------------------------------------------- turning the server
    def pump(self):
        self.app.processEvents()

    def settle(self, condition, timeout=10.0, what='the game server did not come that far'):
        """Turn the event loop until ``condition`` holds."""
        self.assertTrue(_until(condition, timeout, self.pump), what)

    def until(self, lines, condition, timeout=10.0, what='the game server did not come that far'):
        """Turn the event loop and read the ``lines`` until ``condition()`` holds."""
        def check():
            for line in lines:
                line.take()
            return condition()
        self.assertTrue(_until(check, timeout, self.pump), what)

    def read(self, lines, seconds):
        """Read the ``lines`` for the next ``seconds``, the event loop turned."""
        end = time.time() + seconds
        while time.time() < end:
            for line in lines:
                line.take()
            self.pump()
            time.sleep(0.002)

    def quietly(self, lines, seconds=0.3):
        """That the ``lines`` are sent nothing more in ``seconds``."""
        before = [len(line.messages) for line in lines]
        self.read(lines, seconds)
        for line, had in zip(lines, before):
            self.assertEqual(len(line.messages), had, '%s was sent %s' % (line.name, line.told()[had:]))

    def client(self, name, team=TEAMS[0]):
        """A client logs in and is given a seat."""
        line = _Line(self.port, name, team)
        self.lines.append(line)
        self.settle(lambda: name in self.server.game_players, what='%s was not given a seat' % name)
        return line

    def asked(self, *lines):
        """Every line is asked for something and its client did not answer since."""
        for line in lines:
            self.until((line,), lambda: line.pending, what='%s was not asked' % line.name)

    def over(self, *lines):
        """Every line is told that the battle is over, and nothing more comes."""
        for line in lines:
            self.until((line,), lambda: line.ended, what='%s was not told that the battle is over' % line.name)
        self.quietly(lines)

    def play(self, count, *lines):
        """Whatever seat is asked next answers, ``count`` answers in all (a silent line is left alone)."""
        end, gave = time.time() + 30, 0
        while gave < count:
            for line in lines:
                line.take()
                if line.pending and not line.silent:
                    line.answer()
                    gave += 1
            if time.time() >= end:
                self.fail('the seats were not asked for %d answers' % count)
            self.pump()
            time.sleep(0.002)

    # ---------------------------------------------------------------- what the server keeps
    def totals(self):
        """``{name: (win, total)}`` as Redis has them."""
        return dict((name.split(':', 1)[1], (book['win'], book['total']))
                    for name, book in sorted(self.redis.hashes.items()) if name.startswith('user:'))

    def held(self, at, marker='Round 1'):
        """The next battle's thread is held after line ``at`` of the round ``marker`` opens was handed to both seats
        (``0``: right after that line itself), until ``go`` is set: ``(inside, go)``.  Meanwhile the server is driven
        by the test's own thread, the one that turns the event loop."""
        inside, go = threading.Event(), threading.Event()
        where = {'round': None, 'n': 0, 'done': False}

        def hold():
            where['done'] = True
            inside.set()
            go.wait(30)                              # the surrender is handed to the server meanwhile

        def make(game):
            tell = game.send_log

            def send_log(line):
                tell(line)
                if opens(line):
                    where['round'], where['n'] = int(line.split()[1]), 0
                    if at == 0 and line.strip() == marker:
                        hold()
                elif where['round'] == int(marker.split()[1]) and not where['done']:
                    where['n'] += 1
                    if where['n'] == at:
                        hold()
            game.send_log = send_log
            return game
        self.make = make
        return inside, go


class TheBattleIsOnASession(OnTheServer):

    def test_a_battle_is_played_by_a_session_from_its_second_client_on(self):
        """Alone, a client's battle is played by nobody: no session, no thread.  The session starts when the second
        client is seated, on the thread the server and its tests wait for (``game.thread``); the session's book is
        the server's: a battle one side gives up is counted for the other, as the threaded game counted it."""
        alone = self.client('Satoshi')
        game, = self.server.games.values()
        self.assertEqual((game.session, getattr(game, 'thread', None), game.status, game.end), (None, None, 0, False))
        foe = self.client('BJK', TEAMS[1])
        self.assertEqual(list(self.server.games.values()), [game])
        self.assertIsInstance(game.session, Session)
        self.assertIs(game.thread, game.session.thread)
        self.assertTrue(game.thread.is_alive())
        self.assertEqual([player.name for player in game.players], ['Satoshi', 'BJK'])
        self.asked(alone, foe)
        for line in (alone, foe):
            self.assertEqual((line.messages[-1]['action_required'], line.messages[-1]['state']['round']), (LEAD, 0))
        self.play(2, alone, foe)                      # the leads
        self.play(2, alone, foe)                      # the moves of a turn
        foe.write('__SURRENDER__')
        self.over(alone, foe)
        self.settle(lambda: not self.server.games)
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        self.assertEqual(ended(game.session.outcome), ('surrender', 0, 1, 1))
        self.assertEqual(self.totals(), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')})
        self.assertEqual(self.redis.strings['log_counter'], '1')
        self.assertTrue(self.redis.strings['log:1'].rstrip().endswith('BJK surrendered!'))

    def test_an_action_written_before_the_opponent_logs_in_answers_the_first_ask(self):
        """A client alone in its battle writes an action.  It is kept, as ``myPlayer`` kept it (PENDING_ISSUES 95), and
        when the battle is on and the seat is asked for its lead, that is its answer: it writes nothing more."""
        first = self.client('Satoshi')
        game, = self.server.games.values()
        first.write(str({'type': SWITCH, 'item': 1}))
        second = self.client('BJK', TEAMS[1])
        self.assertEqual(list(self.server.games.values()), [game])
        self.play(1, second)                          # the second client answers its lead; the first one's is kept
        self.until((first,), lambda: first.asks == 2, what='%s was not asked for its first move' % first.name)
        self.assertEqual((first.wrote, first.pending), ([str({'type': SWITCH, 'item': 1})], True))
        first.answer()
        self.play(1, second)
        self.assertEqual((game.get_player(0).pivot, first.asked_for()[1]['state']['my_team']['pivot']), (1, 1))

    def test_a_second_answer_to_one_ask_is_kept_for_the_next_ask(self):
        """Asked for its lead, a client writes two answers one after the other.  The first is its lead; the second is
        kept for the next ask, as the threaded game's ``myPlayer`` kept it (PENDING_ISSUES 95): asked for its first
        move, the seat hands that switch in without its client writing a word, and the Pokémon out for it is the
        second answer's."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(1, first)                           # the first client's lead
        self.asked(second)
        second.write(str({'type': SWITCH, 'item': 1}))
        second.write(str({'type': SWITCH, 'item': 2}))
        second.pending, second.silent = False, True
        self.play(1, first)                           # the first turn's moves: the first client answers
        self.until((first, second), lambda: first.asks == 3 and second.asks == 3, what='the second turn did not open')
        asks = first.asked_for()
        self.assertEqual((first.wrote, second.wrote), (
            [str(_pick(asks[0]['state'], LEAD)), str(_pick(asks[1]['state'], MOVE))],
            [str({'type': SWITCH, 'item': 1}), str({'type': SWITCH, 'item': 2})]))
        for line, team in ((second, 'my_team'), (first, 'foe_team')):
            self.assertEqual((line.messages[-1]['action_required'], line.messages[-1]['state']['round'],
                              line.messages[-1]['state'][team]['pivot']), (MOVE, 2, 2), line.name)
        self.assertEqual(second.told().count(('', MOVE)), 2)      # asked for a move twice; the first was not its client's
        self.assertTrue(any(text.startswith('BJK withdrew ') for text in second.lines()))
        first.write('__SURRENDER__')
        self.over(first, second)

    def test_an_action_a_seat_cannot_hand_in_aborts_the_battle_and_nothing_is_counted(self):
        """Asked for its lead, a client writes a move.  The seat's own check refuses it, and the battle is aborted as
        it always was: both are told that it is over, the battle is taken off the server, nobody's book is touched."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(1, first)                           # its lead
        self.asked(second)
        second.write(str({'type': COMMON, 'item': 0}))
        second.pending = False
        self.over(first, second)
        game, = self.games
        self.assertEqual(ended(game.session.outcome), ('aborted', None, None, 1))
        self.assertEqual((game.end, self.server.games), (True, {}))
        self.assertEqual(self.totals(), {'BJK': ('0', '0'), 'Satoshi': ('0', '0')})
        self.assertNotIn('log_counter', self.redis.strings)

    def test_a_battle_that_waits_for_its_second_client_is_left_as_it_was(self):
        """Alone in a battle that waits, a client gives up and writes an action: nothing comes of the surrender, as
        before (a battle is on only from its second client), and the action is kept for the seat's first ask.  The
        second client seats itself: from there a session plays the battle."""
        alone = self.client('Satoshi')
        game, = self.server.games.values()
        alone.write('__SURRENDER__')
        alone.write(str({'type': SWITCH, 'item': 2}))
        self.quietly((alone,))
        self.assertEqual((game.session, game.end, game.get_status(), len(game.players), list(self.server.games)),
                         (None, False, 0, 1, [game.game_id]))
        second = self.client('BJK', TEAMS[1])
        self.assertIs(game.thread, game.session.thread)
        self.asked(second)
        self.play(1, second)                          # its lead; the first client's is the action it wrote
        self.until((alone,), lambda: alone.asks == 2, what='%s was not asked for its first move' % alone.name)
        self.assertEqual((alone.wrote, alone.messages[-1]['state']['my_team']['pivot']),
                         (['__SURRENDER__', str({'type': SWITCH, 'item': 2})], 2))
        self.assertEqual((game.end, list(self.server.games)), (False, [game.game_id]))

    def test_a_session_asked_for_on_a_battle_that_is_over_already_is_not_started(self):
        """A battle can be over already when its session is asked for: a seat taken out in the moment between the
        seating and the session (``remove_player``, from another thread) ended it and told the seats so.  No session
        is started for it then -- one would wait for ever for answers nobody is asked --; nothing is sent, nothing is
        counted twice."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        game, = self.games
        played = game.session
        second.write('__SURRENDER__')
        self.over(first, second)
        self.assertTrue(played.join(10))
        self.assertEqual(ended(played.outcome), ('surrender', 0, 1, 1))
        before = (game.status, game.end)
        self.server.start_session(game)               # what the seating does: the battle is over already
        self.assertIsNot(game.session, played)
        self.assertEqual((game.session.running, game.session.outcome, game.thread, game.thread.is_alive(),
                          (game.status, game.end)), (False, None, played.thread, False, before))
        self.quietly((first, second))
        self.assertEqual(self.totals(), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')})


class TheSurrenderMidTurn(OnTheServer):

    def test_a_surrender_that_comes_while_a_turn_is_played_lands_between_two_lines(self):
        """Both seats answered the moves of the first turn.  After its second line the battle is held, and the second
        client's surrender reaches the server there, as one does that comes in the pause after a line.  The line of
        the surrender comes right after that line, for both seats; the end comes right after it; nobody is asked for
        anything in between (the seat that stayed was, before: PENDING_ISSUES 162); the win is the other seat's."""
        inside, go = self.held(at=2)
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)                   # the leads and the moves of the first turn
        self.settle(inside.is_set, what='the battle was not held')
        self.read((first, second), 0.05)              # both have the line the battle is held after
        heard = []
        self.server.signals.new_message.connect(heard.append)
        second.write('__SURRENDER__')                 # read by the event loop, as a client's surrender is
        self.settle(lambda: len(heard) == 1, what='the server did not read the surrender')
        go.set()
        self.over(first, second)
        game, = self.games
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        streams = [turn_until(line.told(), 'BJK') for line in (first, second)]
        for line, (before, surrender, after) in zip((first, second), streams):
            self.assertEqual((surrender, after), (('BJK surrendered!', None), [('', END)]), line.name)
            self.assertEqual([asked for _, asked in before], [MOVE, None, None], line.name)   # the turn's ask, two lines
        self.assertEqual([text.strip() for text, _ in streams[0][0]], [text.strip() for text, _ in streams[1][0]])
        self.assertEqual((ended(game.session.outcome), self.server.games), (('surrender', 0, 1, 1), {}))
        self.assertEqual(self.totals(), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')})
        self.assertTrue(self.redis.strings['log:1'].rstrip().endswith('BJK surrendered!'))

    def test_a_surrender_in_the_pause_after_a_round_opens_is_seen_before_that_round_asks(self):
        """Both seats answered the moves of the first turn; right after the line that opens the second turn was handed
        to them the battle is held -- a server's pause there is 0.2 s --, and the first client's surrender reaches the
        server.  The surrender comes right after that line and the end right after it; the moves of the second turn
        are not asked for; the battle is off the server and the thread of its session is gone."""
        inside, go = self.held(at=0, marker='Round 2')
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)                   # the leads and the moves of the first turn
        self.settle(inside.is_set, what='the battle was not held')
        self.read((first, second), 0.05)              # both have the line the battle is held after
        heard = []
        self.server.signals.new_message.connect(heard.append)
        first.write('__SURRENDER__')                  # read by the event loop, as a client's surrender is
        self.settle(lambda: len(heard) == 1, what='the server did not read the surrender')
        go.set()
        self.over(first, second)
        game, = self.games
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        for line in (first, second):
            self.assertEqual([(text.strip(), asked) for text, asked in line.told()[-3:]],
                             [('Round 2', None), ('Satoshi surrendered!', None), ('', END)], line.name)
            self.assertEqual(line.asks, 2, line.name)             # the lead and the first turn's moves: nothing of the second
        self.assertEqual((ended(game.session.outcome), self.server.games, self.totals()),
                         (('surrender', 1, 0, 0), {}, {'BJK': ('1', '1'), 'Satoshi': ('0', '1')}))
        self.assertTrue(self.redis.strings['log:1'].rstrip().endswith('Satoshi surrendered!'))


class WithThePausesOfAServer(OnTheServer):
    """The same surrender with the pauses between the lines that a server runs with."""

    LATENCY = 0.2

    def test_a_surrender_written_in_a_pause_lands_after_a_whole_line_for_both_seats(self):
        """The second client gives up 0.05 s after it was sent the first line of the first turn: in the pause after
        that line.  Before the batch the server wrote the surrender the moment it read it, from the thread of the
        event loop, in the middle of what the battle was telling: the seats could get it at different places, and the
        seat that stayed was asked for its next move before it was told the battle was over.  Now it comes after a
        whole line, the same one for both seats, and the end follows it."""
        def in_the_turn(line):
            lines_ = line.lines()
            return bool(lines_) and not opens(lines_[-1]) and any(opens(text) for text in lines_)
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)                   # the leads and the moves of the first turn
        self.until((second,), lambda: in_the_turn(second), what='the first turn did not begin')
        time.sleep(0.05)
        second.write('__SURRENDER__')
        self.over(first, second)
        game, = self.games
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        streams = [turn_until(line.told(), 'BJK') for line in (first, second)]
        for line, (before, surrender, after) in zip((first, second), streams):
            self.assertEqual((surrender, after), (('BJK surrendered!', None), [('', END)]), line.name)
            self.assertEqual([asked for _, asked in before if asked is not None], [MOVE], line.name)   # the turn's ask only
            self.assertGreaterEqual(len(before), 2, line.name)                                       # ... and at least one line
        self.assertEqual([text.strip() for text, _ in streams[0][0]], [text.strip() for text, _ in streams[1][0]])
        self.assertEqual((ended(game.session.outcome), self.totals()),
                         (('surrender', 0, 1, 1), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')}))


class WhenItGoesWrong(OnTheServer):

    def test_when_the_engine_raises_both_seats_are_told_the_battle_is_over(self):
        """The engine raises in the first move of the first turn.  There the thread of the threaded game died: the
        seats were told nothing and waited, the battle stayed on the server (PENDING_ISSUES 73).  On a session both
        are told that the battle is over once, the battle is taken off the server, and nothing is counted."""
        error, made = RuntimeError('the engine broke'), []

        def breaking(game):
            use_move = game.utils.use_move

            def broken(*args, **kwargs):
                if game.Round == 1:
                    raise error
                return use_move(*args, **kwargs)
            game.utils.use_move = broken
            made.append(game)
            return game
        self.make = breaking
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.play(4, first, second)               # the leads and the moves of the turn the engine fails in
            self.over(first, second)
        game, = made
        self.assertEqual((ended(game.session.outcome), game.session.outcomes), (('crash', None, None, None), [game.session.outcome]))
        self.assertIs(game.session.outcome.error, error)
        self.assertIn('RuntimeError: the engine broke', said.getvalue())
        self.assertEqual((self.server.games, self.totals(), 'log_counter' in self.redis.strings),
                         ({}, {'BJK': ('0', '0'), 'Satoshi': ('0', '0')}, False))

    def test_a_seat_taken_out_ends_the_session_and_the_seat_that_stays_can_go_on(self):
        """Both are asked for their leads and neither answers (the test's clients).  The server takes a seat out, as
        it does two minutes after a client that left for good: the seat that stays is told at once that the battle is
        over, the session ends as cancelled -- nothing is counted --, and the battle is off the server.  The other
        client logs in anew and the seat that stays asks for a rematch -- the second client of that battle: they meet
        in a new battle, on a session of its own."""
        from main.server import DISCONNECT, READY
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        game, = self.games
        self.server.game_players['Satoshi']['status'] = DISCONNECT      # its line went: ``remove_player`` noted it
        with patch.object(self.server_mod, 'time', SimpleNamespace(sleep=lambda seconds: None)):
            self.server.remove_player_timeout('Satoshi')                # what the server does two minutes later
        self.over(second)
        game.thread.join(10)
        self.assertEqual(game.session.outcomes, [game.session.outcome])       # wound up once
        self.assertEqual((ended(game.session.outcome), game.thread.is_alive(), self.server.games,
                          self.server.game_players, self.totals()),
                         (('cancelled', None, None, None), False, {},
                          {'BJK': {'uid': 1, 'game_id': game.game_id, 'status': READY}},
                          {'BJK': ('0', '0'), 'Satoshi': ('0', '0')}))
        first.close()
        self.settle(lambda: 'Satoshi' not in self.server.online_users)
        again = self.client('Satoshi', TEAMS[0])         # logs in anew: a battle that waits for its second client
        new, = [other for other in self.games if other is not game]
        self.assertEqual((new.session, getattr(new, 'thread', None)), (None, None))
        second.write('__REMATCH__|TEAM|' + TEAMS[1])     # the second client of that battle: it is played from now
        self.settle(lambda: getattr(new, 'thread', None) is not None, what='the rematch did not start the new battle')
        self.assertIs(new.thread, new.session.thread)
        second.ended = False                             # a new battle: what the last one told is told
        self.asked(again, second)
        self.play(2, again, second)                   # the leads of the new battle
        again.write('__SURRENDER__')
        self.over(again, second)
        self.assertEqual(self.totals(), {'BJK': ('1', '1'), 'Satoshi': ('0', '1')})

    def test_stopping_the_server_ends_the_sessions(self):
        """Both are asked for their leads: what stopping the server does tells them that the battle is over and ends
        the sessions -- cancelled, nothing counted --; no thread of a battle is left."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        game, = self.games
        self.server.flush_server()                    # what stopping the server does
        self.over(first, second)
        game.thread.join(10)
        self.assertEqual(game.session.outcomes, [game.session.outcome])       # wound up once
        self.assertEqual((ended(game.session.outcome), game.thread.is_alive(), self.server.games, self.totals()),
                         (('cancelled', None, None, None), False, {}, {'BJK': ('0', '0'), 'Satoshi': ('0', '0')}))
