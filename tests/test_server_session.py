# -*- coding: utf-8 -*-
"""The game server plays its battles on a session (``session/``, stage 4 of the refactor, batch 4d).

    python -m unittest tests.test_server_session -v

The real ``Server`` (``net/server.py``) with a stand-in for Redis behind it and the Qt event loop turned by hand,
as ``tests/test_web_server.py``'s ``GameServerTests`` has it, and clients on the game server's own protocol -- the
online protocol, version 2 (``net/protocol.py``, ``docs/ONLINE_PROTOCOL.md``; batch 4g), as the desktop client
speaks it.  What ``tests/test_server.py`` checks with stand-ins for the battles (the book of the server, the frames
themselves) is not gone over here; this is what changed when the battles came onto a session:

* a battle is played by a session from its second client on, and by nobody before: ``game.thread`` is the session's;
* an action a client wrote before its seat had a session, a second answer to one ask: dropped -- an answer names
  the request it answers and nothing else is taken (until batch 4g they were kept for the next ask, as the threaded
  game's ``myPlayer`` kept them: former PENDING_ISSUES 95);
* a surrender that comes while a turn is played lands between two lines, the same ones for both seats, and the end
  follows it with no ask in between (``docs/plans/STAGE4_SESSION.md``, 4d: the first two differences of the batch);
* the engine raising in a battle: both seats are told that it is over, the battle is taken off the server and nothing
  is counted (the third difference);
* a seat taken out, the server stopped: the session is cancelled and ends; an action a seat cannot hand in aborts the
  battle and nothing is counted; a battle that waits for its second client is left as it was;

and what the second version of the protocol changed on a real line (``OnTheSecondProtocol``: the declared differences
of batch 4g, each with its test).

Run with a Qt-capable interpreter (QT_QPA_PLATFORM is set here).
"""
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


from net.ids import Signal

from net import protocol                                                                       # noqa: E402
from session import Session                                                                    # noqa: E402
from tests.test_web_server import _FROM_ANOTHER_THREAD, _Qt, _pick, _qt_messages, _quiet, _until  # noqa: E402
from tools.ui_fixture import read_window                                                            # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ASK, END, MOVE, IN_TURN, LEAD = (Signal.Move, Signal.Switch, Signal.Switch_in_turn), Signal.End, Signal.Move, Signal.Switch_in_turn, Signal.Switch
COMMON, SWITCH = 0, 3             # what a client writes: ActionType.Common (a move by its slot), ActionType.Switch
PASSWORD = 'pw'                       # the stand-in for Redis takes any password a new name comes with
SECRET = 'a-password-nobody-is-to-see'   # of the client whose login is looked at for what the server prints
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


def opens(text):
    """Whether a line of the log is the one that opens a round."""
    return text.strip().startswith('Round ')


def ended(outcome):
    """``(kind, winner, loser, by)`` of a session's outcome."""
    return outcome.kind, outcome.winner, outcome.loser, outcome.by


class _Line(object):
    """A desktop client's line to the game server, as ``app.desktop.Client`` speaks the online protocol, version 2:
    it logs in as ``Client.on_connected`` does, reads what the server sends with ``protocol.Reader`` and keeps every
    message ``protocol.Messages`` makes of it (``messages``, in order), the numbered frames (``frames``:
    ``(number, kind)``) and every byte (``raw``); what it wrote is kept as the frames it wrote (``wrote``).  Nothing
    is read by itself: the test turns the event loop and reads (``take``).  ``pending``: it was asked for something
    and its client did not answer since; ``asks``: how often it was asked; ``silent``: the test's play leaves its
    asks to the test; ``ended``: it was told that the battle is over."""

    def __init__(self, port, name, team, sock=None, password=PASSWORD):
        self.name, self.team, self.password = name, team, password
        self.protocol, self.reader = protocol.Messages(), protocol.Reader()
        self.sock = sock if sock is not None else socket.create_connection(('127.0.0.1', port), timeout=20)
        self.sock.setblocking(False)
        self.raw, self.frames, self.messages, self.wrote, self.notices = b'', [], [], [], []
        self.pending, self.asks, self.silent, self.ended, self.resumes = False, 0, False, False, 0
        self.login()

    def login(self):
        """The login frame ``Client.on_connected`` sends: naming the battle and the frame it stopped at, for a client
        that comes back."""
        self.sock.sendall(protocol.encode(self.protocol.login(self.name, self.password, self.team)))

    def take(self):
        """What the server wrote since: every whole frame, and the messages it makes; whether anything did."""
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
        self.raw += data
        came = False
        for frame in self.reader.feed(data):
            kind = frame.get('type')
            if kind in ('events', 'request', 'end'):
                self.frames.append((frame['seq'], kind))
            elif kind == 'hello':
                self.ended = False                          # a battle of its own
            elif kind == 'resume':
                self.resumes += 1
            elif kind == 'notice':
                self.notices.append(frame.get('text', ''))
            elif kind == 'refused':
                self.notices.append('refused:%s:%s' % (frame.get('reason', ''), frame.get('text', '')))
            message = self.protocol.take(frame)
            if message is None or isinstance(message, str):  # what names the battle, a line for the window
                continue
            self.messages.append(message)
            asked = message['action_required']
            self.pending, self.asks = asked in ASK, self.asks + (asked in ASK)
            self.ended = self.ended or asked == END
            came = True
        return came

    def write(self, frame):
        self.wrote.append(frame)
        self.sock.sendall(protocol.encode(frame))

    def answer(self):
        """Answer the request it was asked by last, as the page picks one (``tests/test_web_server._pick``)."""
        assert self.pending, '%s is asked for nothing' % self.name
        message = self.messages[-1]
        self.pending = False
        pick = _pick(message['state'], message['action_required'])
        self.write({'type': 'answer', 'game': self.protocol.game, 'request': self.protocol.asked,
                    'action': {'type': pick['type'], 'item': pick['item']}})

    def actions(self):
        """What it handed in, in order."""
        return [frame['action'] for frame in self.wrote if frame['type'] == 'answer']

    def surrender(self):
        self.write({'type': 'surrender', 'game': self.protocol.game})

    def rematch(self, team):
        self.write({'type': 'rematch', 'game': self.protocol.game, 'team': team})

    def away(self):
        """Its line goes, as ``Client`` sees it go: the window forgot what it was shown (``Client.line_went``)."""
        self.close()
        self.protocol.forget()
        self.pending = False                            # the window shows no ask any more

    def back(self, port):
        """It comes back on a new socket, as ``Client`` does: its login names its battle and the frame it stopped at,
        and it is given what it missed."""
        self.reader = protocol.Reader()
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=20)
        self.sock.setblocking(False)
        self.login()

    def anew(self, port):
        """It comes back as another process (a page that was reloaded): nothing of the battle is remembered, its
        login names no frame, and it is given all that the server kept for its seat."""
        self.protocol, self.reader = protocol.Messages(), protocol.Reader()
        self.back(port)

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
        import net.server as server_mod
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
        self.lines, self.raw, self.games, self.make = [], [], [], lambda game: game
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
        for sock in self.raw:
            with contextlib.suppress(OSError):
                sock.close()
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

    # ---------------------------------------------------------------- a window of the messages
    def window(self, seat=1):
        """A desktop battle window as a client that is online makes one (nothing shown yet), for messages to be set on
        as a client sets them (``update``)."""
        from ui import battle_window as client_ui
        from ui.battle_window import Client_UI
        from tests.test_ui_client import FakeClient
        with contextlib.redirect_stdout(io.StringIO()), patch.object(client_ui, '_ensure_icon_dir', lambda: None):
            return Client_UI(FakeClient(), seat, online=True, ask_setup=False)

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

    def client(self, name, team=TEAMS[0], password=PASSWORD):
        """A client logs in and is given a seat."""
        line = _Line(self.port, name, team, password=password)
        self.lines.append(line)
        self.settle(lambda: name in self.server.game_players, what='%s was not given a seat' % name)
        return line

    def raw_line(self, data=None, silent=0.0):
        """A connection to the game server's port that is no client of the protocol's, for the test to read itself:
        ``silent`` seconds with nothing on it (the event loop turned), then ``data`` if any."""
        sock = socket.create_connection(('127.0.0.1', self.port), timeout=20)
        sock.setblocking(False)
        self.raw.append(sock)
        if silent:
            _until(lambda: False, silent, self.pump)
        if data:
            sock.setblocking(True)                           # all of it goes out, however long it is
            sock.sendall(data)
            sock.setblocking(False)
        return sock

    def said_then_closed(self, sock, what):
        """Turn the event loop until the server closes ``sock``: everything it was sent until then."""
        sock.setblocking(False)                        # read a little at a time, the event loop turned in between
        raw = []

        def closed():
            try:
                data = sock.recv(1 << 16)
            except (BlockingIOError, InterruptedError):
                return False
            if data:
                raw.append(data)
                return False
            return True
        self.settle(closed, what=what)
        return b''.join(raw)

    def away(self, line):
        """``line``'s line goes, and the server noted that its client is away."""
        from net.server import DISCONNECT
        line.away()
        self.settle(lambda: self.server.game_players[line.name]['status'] == DISCONNECT,
                    what='%s was not noted as away' % line.name)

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

    def unwritable_from(self, marker='Round 1'):
        """Every message the server is to send a seat from the line of the log ``marker`` on (the line itself among
        them) carries a NaN in its state: for the next battle, made before a client logs in."""
        real = self.server.send_message

        def breaking(game):
            broken = []

            def send_message(message, game_id=1, uid=None):
                if isinstance(message, dict) and (broken or (message.get('log') or '').strip() == marker):
                    broken.append(1)
                    message = dict(message, state=dict(message['state'], hp=float('nan')))
                real(message, game_id, uid)
            self.server.send_message = send_message
            return game
        self.make = breaking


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
        foe.surrender()
        self.over(alone, foe)
        self.settle(lambda: not self.server.games)
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        self.assertEqual(ended(game.session.outcome), ('surrender', 0, 1, 1))
        self.assertEqual(self.totals(), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')})
        self.assertEqual(self.redis.strings['log_counter'], '1')
        self.assertTrue(self.redis.strings['log:1'].rstrip().endswith('BJK surrendered!'))

    def test_a_game_taken_away_while_its_result_is_recorded_loses_no_seat(self):
        """A client that disconnects right at the battle's end has its seat taken and the game removed
        before the session records the result: both seats' names are kept for that moment, both results
        reach Redis, and the session's thread does not die of a KeyError (pending issue 167)."""
        alone = self.client('Satoshi')
        game, = self.server.games.values()
        foe = self.client('BJK', TEAMS[1])
        self.asked(alone, foe)
        self.play(2, alone, foe)
        self.play(2, alone, foe)
        real_remove, real_end = type(self.server).remove_game, type(self.server).game_end

        def remove_first(server, game_id, win_loss, log):
            real_remove(server, game_id)                 # the seat is taken: the game is off the books
            real_end(server, game_id, win_loss, log)     # before the session records

        with patch.object(type(self.server), 'game_end', remove_first):
            foe.surrender()
        self.over(alone, foe)
        self.settle(lambda: not self.server.games)
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        self.assertEqual(ended(game.session.outcome), ('surrender', 0, 1, 1))
        self.assertEqual(self.totals(), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')})
        self.assertTrue(self.redis.strings['log:1'].rstrip().endswith('BJK surrendered!'))

    def test_a_result_recorded_after_the_server_was_flushed_still_finds_the_seats(self):
        """A server that stops clears its games while the sessions wind theirs up; the recording that
        follows finds the seats it kept and records both, instead of a KeyError (pending issue 154)."""
        alone = self.client('Satoshi')
        game, = self.server.games.values()
        foe = self.client('BJK', TEAMS[1])
        self.asked(alone, foe)
        self.play(2, alone, foe)
        self.play(2, alone, foe)
        game_id = game.game_id
        names = (game.get_player(0).name, game.get_player(1).name)
        self.server.flush_server()
        self.assertEqual(self.server.games, {})
        self.server.game_end(game_id, (1, 0), 'the log of a flushed battle')
        self.assertEqual(self.totals(), {'BJK': ('0', '1'), 'Satoshi': ('1', '1')})
        self.assertEqual(self.server.ended_names, {})    # recorded: the kept copy has done its work
        self.assertEqual(names, ('Satoshi', 'BJK'))

    def test_an_action_written_before_the_opponent_logs_in_is_dropped(self):
        """A client alone in its battle writes an answer.  Nothing is asked of it yet: the answer is dropped (it was
        kept for the seat's first ask until the protocol carried the number of the ask: former PENDING_ISSUES 95), and when
        the battle is on and the seat is asked for its lead, its lead is what its client answers then."""
        first = self.client('Satoshi')
        game, = self.server.games.values()
        first.write({'type': 'answer', 'game': game.game_id, 'request': 1, 'action': {'type': SWITCH, 'item': 1}})
        second = self.client('BJK', TEAMS[1])
        self.assertEqual(list(self.server.games.values()), [game])
        self.asked(first, second)
        self.play(1, second)                          # the second client answers its lead
        self.read((first,), 0.3)
        self.assertTrue(first.pending, 'the first seat was not waited for')   # nothing was kept for it
        first.answer()
        self.play(2, first, second)                   # the moves of the first turn: asked for, and answered
        self.asked(first, second)                     # and the second turn's moves are asked for
        self.assertEqual((first.asks, second.asks, game.end), (3, 3, False))
        pick = _pick(first.asked_for()[0]['state'], LEAD)
        self.assertEqual(first.actions()[1], {'type': pick['type'], 'item': pick['item']})   # its lead, from its client

    def test_a_second_answer_to_one_ask_is_dropped_not_kept_for_the_next_ask(self):
        """Asked for its lead, a client writes its answer and then the same again.  The first is its lead; the second
        is dropped: it names a request the seat answered (until batch 4g it was kept for the next ask, as the threaded
        game's ``myPlayer`` kept it: former PENDING_ISSUES 95).  Asked for its first move, the seat is waited for like any
        other: nothing is handed in for it until its client writes."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(1, first)                           # the first client's lead
        self.asked(second)
        second.answer()                               # its lead
        second.write(second.wrote[-1])                # and the same answer once more
        self.asked(first, second)                     # the moves of the first turn
        self.assertEqual((first.asks, second.asks, second.pending), (2, 2, True))   # the seat is waited for
        lead = _pick(second.asked_for()[0]['state'], LEAD)
        self.assertEqual(second.actions(), [{'type': lead['type'], 'item': lead['item']}] * 2)   # nothing handed in for it
        second.answer()
        self.play(1, first)                           # the first client's move of the turn
        self.asked(first, second)                     # the second turn is asked for: the first was played
        first.surrender()
        self.over(first, second)

    def test_an_action_a_seat_cannot_hand_in_aborts_the_battle_and_nothing_is_counted(self):
        """Asked for its lead, a client writes a move.  The seat's own check refuses it, and the battle is aborted as
        it always was: both are told that it is over, the battle is taken off the server, nobody's book is touched."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(1, first)                           # its lead
        self.asked(second)
        second.write({'type': 'answer', 'game': second.protocol.game, 'request': second.protocol.asked,
                      'action': {'type': COMMON, 'item': 0}})
        second.pending = False
        self.over(first, second)
        game, = self.games
        self.assertEqual(ended(game.session.outcome), ('aborted', None, None, 1))
        self.assertEqual((game.end, self.server.games), (True, {}))
        self.assertEqual(self.totals(), {'BJK': ('0', '0'), 'Satoshi': ('0', '0')})
        self.assertNotIn('log_counter', self.redis.strings)

    def test_a_battle_that_waits_for_its_second_client_is_left_as_it_was(self):
        """Alone in a battle that waits, a client gives up and writes an action: nothing comes of either, as before
        (a battle is on only from its second client, and nothing is asked of the seat before).  The second client
        seats itself: from there a session plays the battle, and the first seat's lead is its client's to answer."""
        alone = self.client('Satoshi')
        game, = self.server.games.values()
        alone.surrender()
        alone.write({'type': 'answer', 'game': game.game_id, 'request': 1, 'action': {'type': SWITCH, 'item': 2}})
        self.quietly((alone,))
        self.assertEqual((game.session, game.end, game.get_status(), len(game.players), list(self.server.games)),
                         (None, False, 0, 1, [game.game_id]))
        second = self.client('BJK', TEAMS[1])
        self.assertIs(game.thread, game.session.thread)
        self.asked(alone, second)
        self.play(1, second)                          # its lead
        self.assertTrue(alone.pending)                # the first seat is waited for still: nothing was kept for it
        alone.answer()
        self.play(2, alone, second)                   # the moves of the first turn
        self.assertEqual((game.end, list(self.server.games)), (False, [game.game_id]))
        self.assertEqual([frame['type'] for frame in alone.wrote], ['surrender', 'answer', 'answer', 'answer'])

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
        second.surrender()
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
        second.surrender()                            # read by the event loop, as a client's surrender is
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
        first.surrender()                             # read by the event loop, as a client's surrender is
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


class WithThePaceOfAServer(OnTheServer):
    """The same surrender in a battle whose log has the pace a server runs with (0.2) -- which pauses nothing since
    batch 4j of the refactor: the battle tells a whole turn at once."""

    LATENCY = 0.2

    def test_a_surrender_written_once_the_seats_have_the_whole_turn_lands_after_it_for_both_seats(self):
        """The second client gives up once both seats were sent the first turn and asked for the next. Until batch 4j
        of the refactor the server paused 0.2 s between the lines, and a surrender that came in a pause had to land
        after a whole line, the same one for both seats: before batch 4d it was written the moment it was read, from
        the thread of the event loop, in the middle of what the battle was telling -- the seats could get it at
        different places, and the seat that stayed was asked for its next move before it was told the battle was over
        (``TheSurrenderMidTurn`` holds the battle's thread by hand and says that the surrender that comes while a turn
        is told lands after a whole line still). The server does not pause since batch 4j, so a pause is not where one
        can come any more: it comes after all that the seats were sent, the same for both, and the end follows it;
        nobody is asked for anything in between."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)                   # the leads and the moves of the first turn
        self.until((first, second), lambda: first.pending and second.pending,
                   what='the first turn was not played to its ask')
        self.quietly((first, second), 0.3)            # nothing more comes: the battle waits for the answers
        second.surrender()
        self.over(first, second)
        game, = self.games
        game.thread.join(10)
        self.assertFalse(game.thread.is_alive())
        told = [line.told() for line in (first, second)]
        self.assertEqual([text.strip() for text, _ in told[0]], [text.strip() for text, _ in told[1]])   # the same, both
        opened = [i for i, (text, _) in enumerate(told[0]) if opens(text)]
        self.assertGreaterEqual(opened[-1] - opened[-2], 2)         # the first turn: its ask and at least one line ...
        self.assertEqual([(text.strip(), asked) for text, asked in told[0][opened[-1]:]],
                         [('Round 2', None), ('', MOVE), ('BJK surrendered!', None), ('', END)])   # ... then the next round's ask, the surrender, the end
        self.assertEqual((first.asks, second.asks), (3, 3))         # the lead, the first turn's moves, the next round's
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
        it does two minutes after a client that left for good: the seat that stays is told at once that the battle
        is over, the session ends as cancelled -- nothing is counted --, and the battle is off the server.  The other
        client logs in anew and the seat that stays asks for a rematch -- the second client of that battle: they meet
        in a new battle, on a session of its own."""
        from net.server import DISCONNECT, READY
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
        stayed = [(name, seat['uid'], seat['game_id'], seat['status'])
                  for name, seat in self.server.game_players.items()]
        self.assertEqual((ended(game.session.outcome), game.thread.is_alive(), self.server.games, stayed, self.totals()),
                         (('cancelled', None, None, None), False, {}, [('BJK', 1, game.game_id, READY)],
                          {'BJK': ('0', '0'), 'Satoshi': ('0', '0')}))
        first.close()
        self.settle(lambda: 'Satoshi' not in self.server.online_users)
        again = self.client('Satoshi', TEAMS[0])         # logs in anew: a battle that waits for its second client
        new, = [other for other in self.games if other is not game]
        self.assertEqual((new.session, getattr(new, 'thread', None)), (None, None))
        second.rematch(TEAMS[1])                         # the second client of that battle: it is played from now
        self.settle(lambda: getattr(new, 'thread', None) is not None, what='the rematch did not start the new battle')
        self.assertIs(new.thread, new.session.thread)
        self.asked(again, second)
        self.play(2, again, second)                   # the leads of the new battle
        again.surrender()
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


class OnTheSecondProtocol(OnTheServer):
    """What the online protocol, version 2, changed on a real line (``docs/plans/STAGE4_SESSION.md``, 4g): the
    declared differences of the batch, each with its test here."""

    # ---------------------------------------------------------------- the login
    def test_a_client_of_the_protocol_before_this_one_is_turned_away_with_a_sentence(self):
        """Declared difference 1: a client of the protocol before cannot read a frame.  It is given the line that
        protocol turned a client away with (``~`` and a sentence, no end of line), which its window shows as it is,
        and its line is closed: it is not logged in."""
        said = self.said_then_closed(self.raw_line(b'$Satoshi$pw|TEAM|PRESET|1'),
                                     'the line of a client of the old protocol was not closed')
        self.assertEqual(said, protocol.old_client_line('version'))
        self.assertEqual(said, b'~This server speaks the online protocol version 2: update your client')
        self.assertEqual((self.server.client_key, self.server.game_players, self.server.games), ({}, {}, {}))

    def test_a_login_frame_of_another_version_is_refused_and_the_line_closed(self):
        said = self.said_then_closed(self.raw_line(protocol.encode(protocol.login(1, 'Satoshi', PASSWORD, TEAMS[0]))),
                                     'the line of a login of another version was not closed')
        self.assertEqual(said, protocol.encode(protocol.refused('version')))
        self.assertEqual((self.server.client_key, self.server.game_players, self.server.games), ({}, {}, {}))

    def test_a_first_frame_that_is_no_login_frame_is_refused(self):
        for data in (b'nonsense\n', protocol.encode({'type': 'login', 'version': 2, 'user': 'Satoshi'}),
                     protocol.encode(protocol.hello(1, 0)), b'\xff\xfe\n'):
            said = self.said_then_closed(self.raw_line(data), 'the line of what is no login frame was not closed')
            self.assertEqual(said, protocol.encode(protocol.refused('login')), data)
        self.assertEqual((self.server.client_key, self.server.game_players, self.server.games), ({}, {}, {}))

    def test_a_connection_that_says_nothing_is_closed_when_the_wait_is_over(self):
        """Declared difference 3 (former PENDING_ISSUES 91): a connection that never sent a login frame sat on the port for
        ever.  It is closed after ``LOGIN_WAIT``, and nothing came of it."""
        with patch.object(protocol, 'LOGIN_WAIT', 0.3):
            sock = self.raw_line()
            self.settle(lambda: len(self.server.clients) == 1, what='the connection was not taken')
            said = self.said_then_closed(sock, 'a connection that sent no login was not closed')
        self.assertEqual((said, self.server.client_key, self.server.game_players, self.server.games), (b'', {}, {}, {}))

    def test_a_login_that_comes_after_a_while_is_seated_all_the_same(self):
        """Declared difference 3 (former PENDING_ISSUES 91): the login frame used to be waited for by a thread of the
        connection, which gave up after three seconds -- a login that came later was registered and never seated.
        It is seated where it is read, whenever it comes."""
        sock = self.raw_line(silent=0.6)               # a connection with nothing on it for a while
        self.assertEqual((len(self.server.clients), self.server.game_players), (1, {}))
        line = _Line(self.port, 'Satoshi', TEAMS[0], sock=sock)
        self.lines.append(line)
        self.settle(lambda: 'Satoshi' in self.server.game_players, what='a login that came late was not given a seat')
        foe = self.client('BJK', TEAMS[1])
        self.play(4, line, foe)                        # a battle as any: the leads and the moves of a turn
        line.surrender()
        self.over(line, foe)
        self.assertEqual(self.totals(), {'BJK': ('1', '1'), 'Satoshi': ('0', '1')})

    def test_a_frame_longer_than_the_protocol_allows_closes_the_line(self):
        """A frame over ``MAX_CLIENT_FRAME`` is not waited for to its end (nothing of it is dealt with): the line
        is closed, and the client's seat is given up as that of a client that left."""
        line = self.client('Satoshi')
        self.read((line,), 0.1)                      # its ``hello``, read by the line itself
        self.assertEqual(line.wrote, [])
        sock = line.sock
        line.sock = None                              # closed by the server: not by the test
        with contextlib.suppress(OSError):
            sock.setblocking(True)
            sock.sendall(b'{"type": "answer", "pad": "' + b'x' * protocol.MAX_CLIENT_FRAME)
        self.raw.append(sock)
        said = self.said_then_closed(sock, 'the line of a frame too long was not closed')
        self.assertEqual((said, line.wrote), (b'', []))
        self.settle(lambda: not self.server.game_players, what='the seat of the client was not given up')

    def test_the_password_is_in_no_print(self):
        """Declared difference 4 (PENDING_ISSUES 73): the server printed the login line it was given, password and
        all.  Who logged in is said still; the password is nowhere."""
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.lines.append(self.client('Satoshi', password=SECRET))
        self.assertIn('Satoshi', printed.getvalue())
        self.assertNotIn(SECRET, printed.getvalue())
        # logging in again -- the first seat gone, so this is a login and not a reconnect -- reads
        # the account back out of Redis: neither the stored password (its hash) nor the field
        # that names it is printed either (pending issue 169)
        self.lines[0].sock.close()
        self.settle(lambda: not self.server.game_players, what='the seat of the client was not given up')
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.lines.append(self.client('Satoshi', password=SECRET))
        self.assertIn('Satoshi', printed.getvalue())
        self.assertNotIn(SECRET, printed.getvalue())
        self.assertNotIn('pwd', printed.getvalue())

    # ---------------------------------------------------------------- what a client writes
    def test_an_answer_to_a_request_the_seat_is_not_asked_for_is_dropped(self):
        """Nothing a client says is taken on trust: an answer is taken only when it names the battle, the request
        the seat is asked for now, and is the seat's first to it; the others are said on the console and dropped."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        heard = []
        self.server.signals.new_message.connect(heard.append)
        open_request = second.protocol.asked
        game_id = second.protocol.game
        for frame in ({'type': 'answer', 'game': game_id + 1, 'request': open_request,
                       'action': {'type': SWITCH, 'item': 1}},
                      {'type': 'answer', 'game': game_id, 'request': open_request, 'action': {'type': 9, 'item': 0}},
                      {'type': 'answer', 'game': game_id, 'request': open_request, 'action': {'type': SWITCH}},
                      {'type': 'surrender', 'game': game_id + 1}):
            second.write(frame)
        self.settle(lambda: len(heard) == 4, what='the server did not read the four frames')
        self.assertEqual([line.split(' (')[0] for line in heard],
                         ['Client: could not read an answer'] * 3 + ['Client: could not read a surrender'])
        del heard[:]
        second.write({'type': 'answer', 'game': game_id, 'request': open_request - 1,
                      'action': {'type': SWITCH, 'item': 1}})          # the request before the one it is asked for
        self.settle(lambda: len(heard) == 2, what='the server did not read the answer')
        self.assertEqual(heard, ['Client: an answer to request %d was dropped (seat 1 is not asked for it)'
                                 % (open_request - 1), "Client: {'type': 3, 'item': 1}"])
        self.assertEqual((game_id in self.server.games, second.pending), (True, True))   # nothing came of any of it
        second.answer()                               # the request it is asked for: taken
        self.play(1, first)
        self.play(2, first, second)                   # the moves of the first turn: the battle goes on
        first.surrender()
        self.over(first, second)
        self.assertEqual(self.totals(), {'BJK': ('1', '1'), 'Satoshi': ('0', '1')})

    # ---------------------------------------------------------------- a client that comes back
    def test_one_that_comes_back_before_it_answered_is_asked_again(self):
        """Asked for its lead, its line goes before it answers: the battle waits for it, and on its return it is
        given its ask again -- as it was before the second version of the protocol (the record's ``reconnect_asked``
        is unchanged by the batch)."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        dealt = len(second.frames)
        self.away(second)
        self.assertFalse(second.pending)
        second.back(self.port)
        self.until((second,), lambda: second.pending, what='BJK was not asked again')
        self.quietly((second,))
        self.assertEqual((second.asks, second.resumes, len(second.frames)), (2, 1, dealt))   # no frame: the resume asks
        self.assertEqual(second.asked_for()[-1], second.asked_for()[0])     # the same ask: the battle waited
        self.play(4, first, second)
        self.asked(first, second)
        self.assertEqual([line.asks for line in (first, second)], [3, 4])

    def test_one_that_comes_back_after_it_answered_is_not_asked_again(self):
        """Declared difference 2 (former PENDING_ISSUES 95): asked, it answered, its line went, and the battle still waits
        for the other seat.  It is not asked again: it is given the state and nothing is asked of it (its window
        says that it waits for the opponent), and the battle goes on for it when the other seat answers."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        second.answer()                               # its lead; Satoshi has not answered
        self.away(second)
        had = len(second.messages)
        second.back(self.port)
        self.until((second,), lambda: len(second.messages) > had, what='BJK was told nothing on its return')
        self.quietly((second,))
        told = second.messages[-1]
        self.assertEqual((told['action_required'], told['log'], told['state']['round']), (None, '', 0))
        self.assertEqual((second.asks, second.pending, second.resumes), (1, False, 1))
        first.answer()                                # the other seat answers: the battle goes on for both
        self.play(2, first, second)                   # the moves of the first turn
        self.asked(first, second)                     # and the second turn is asked for
        self.assertEqual([line.asks for line in (first, second)], [3, 3])

    def test_one_that_comes_back_as_another_client_after_it_answered_is_not_asked_again(self):
        """The same, as a page that was reloaded: a new client that remembers nothing.  It is given all that the server
        kept for its seat, but not the ``request`` frame of the ask it answered -- given it (as until PR #92), the ask
        stayed standing, for a window keeps the last ask it was shown and the ``resume`` that tells the client to wait
        says nothing of an ask, and the page came back asked again.  Nothing asks of it, as a window shows."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.asked(first, second)
        second.answer()                               # its lead; Satoshi has not answered
        before, dealt = list(second.messages), len(second.frames)
        self.away(second)
        second.anew(self.port)
        self.until((second,), lambda: second.resumes, what='BJK was not told where its seat stands')
        self.quietly((second,))
        again = second.messages[len(before):]
        # the battle from its first line as it was sent, then where its seat stands: the ask it answered is not among them
        self.assertEqual(again[:-1], before[:-1])
        self.assertEqual((again[-1]['log'], again[-1]['action_required'], again[-1]['state']['round']), ('', None, 0))
        self.assertEqual((len(again), second.frames[dealt:]), (len(before), second.frames[:dealt - 1]))   # frames 1 to 3: not the ask's
        self.assertEqual((second.asks, second.pending, second.protocol.asked, second.protocol.seq), (1, False, None, dealt))
        # a window of a new process, given what this client was: it waits for the opponent and no move is to be chosen
        ui = self.window()
        for message in again:
            ui.update(message['state'], message['action_required'])
        shown = read_window(ui)
        self.assertEqual((shown['action_required'], shown['prompt'], [move[2] for move in shown['moves']]),
                         (False, ['Waiting for the opponent…', True], [False] * 4))
        first.answer()                                # the other seat answers: the battle goes on for both
        self.play(2, first, second)                   # the moves of the first turn
        self.asked(first, second)                     # and the second turn is asked for
        self.assertEqual([line.asks for line in (first, second)], [3, 3])

    def test_one_that_comes_back_as_another_client_in_the_middle_of_a_battle_is_asked_for_nothing(self):
        """The page that was reloaded after it answered a move, both Pokemon on the field.  It is given the lines of
        the battle without the asks it answered (its lead's and its move's) and told that it waits.  A window of a
        new process, given what this client was, waits for the opponent: the prompt says so, and no move, no power
        and no switch is to be clicked, although the masks would allow them -- the window was asked for nothing in
        its life (until PR #92 its buttons were lit by the masks: ``False`` is what a window starts with)."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(2, first, second)                   # the leads
        self.asked(first, second)                     # the moves of the first turn
        second.answer()                               # its move; Satoshi has not answered
        before, dealt, asked = list(second.messages), len(second.frames), second.asks
        self.away(second)
        second.anew(self.port)
        self.until((second,), lambda: second.resumes, what='BJK was not told where its seat stands')
        self.quietly((second,))
        told = second.told()
        # the battle from its first line as it was sent, without the two asks it answered, then where its seat stands
        self.assertEqual(told[len(before):], [what for what in told[:len(before)] if what[1] not in ASK] + [('', None)])
        again = second.frames[dealt:]
        self.assertEqual([cell for cell in again if cell[1] == 'request'], [])        # no request frame: it answered both
        self.assertEqual([cell for cell in again if cell[1] != 'request'],
                         [cell for cell in second.frames[:dealt] if cell[1] != 'request'])   # every other frame, in order
        self.assertEqual((second.asks, second.pending, second.protocol.asked), (asked, False, None))
        # a window of a new process, given what this client was
        ui = self.window()
        for message in second.messages[len(before):]:
            ui.update(message['state'], message['action_required'])
        shown = read_window(ui)
        self.assertEqual((shown['action_required'], shown['prompt'], [move[2] for move in shown['moves']],
                          shown['powers'][:2], [slot[0] for slot in shown['switch']]),
                         (False, ['Waiting for the opponent…', True], [False] * 4, [False, False], [False] * 6))
        first.answer()                                # the other seat answers: the battle goes on for both
        self.play(2, first, second)                   # the first turn is played out, the second one's moves asked for
        self.asked(first, second)                     # and the third turn's
        self.assertEqual([line.asks for line in (first, second)], [4, 4])

    def test_one_that_missed_a_turn_is_given_what_it_missed(self):
        """Declared difference 5: it answered, its line went, and the battle played on while it was away.  It is
        given what its seat was sent since the frame it dealt with last -- in order -- and asked for what the battle
        waits for (until the batch it was given the last message only)."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)                   # the leads and the moves of the first turn
        self.asked(first, second)                     # the moves of the second
        second.answer()
        self.away(second)
        first.answer()                                # the turn is played while BJK is away

        def asked_for_the_third_turn():
            if first.pending and first.messages[-1]['state']['round'] < 3:
                first.answer()                        # a switch forced inside the turn
            return first.pending and first.messages[-1]['state']['round'] == 3
        self.until((first,), asked_for_the_third_turn, what='the third turn did not open')
        dealt = second.protocol.seq
        self.assertEqual([number for number, kind in second.frames], list(range(1, dealt + 1)))   # frames 1..dealt
        second.back(self.port)
        self.until((second,), lambda: second.pending, what='BJK was not asked for its move of the third turn')
        self.quietly((second,))
        missed = second.frames[dealt:]
        self.assertEqual([number for number, kind in missed], list(range(dealt + 1, dealt + 1 + len(missed))))
        self.assertEqual((second.asked_for()[-1]['state']['round'], second.frames[-1][1]), (3, 'request'))
        self.assertEqual(len(second.asked_for()), len(first.asked_for()))        # asked as often as the seat that stayed
        self.assertTrue(any(text.startswith('Round 3') for text in second.lines()))
        second.answer()
        first.answer()
        self.play(2, first, second)                   # asked again, both: the battle goes on
        self.assertTrue(all(line.asks >= 5 for line in (first, second)), [line.asks for line in (first, second)])

    def test_one_that_comes_back_as_another_client_is_given_all_that_was_kept(self):
        """A page that was reloaded is a new client of its gateway: its login names no frame, and it is given all
        that the server kept for its seat -- the battle from its first line (declared difference 5) --, but the
        ``request`` frames of the asks it answered: the ask that is open for it comes again, and it is asked for it
        (PR #92)."""
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)                   # the leads and the moves of the first turn
        self.asked(first, second)                     # asked for the moves of the second: neither answers
        before, dealt, asked = list(second.messages), len(second.frames), second.asks
        self.away(second)
        second.anew(self.port)
        self.until((second,), lambda: second.pending and second.resumes, what='BJK was not given its battle again')
        self.quietly((second,))
        told = second.told()
        # the battle from its first line as it was sent, without the asks it answered, and the one that is open for it
        self.assertEqual(told[len(before):], [what for what in told[:len(before)] if what[1] not in ASK]
                         + [told[len(before) - 1]])
        again = second.frames[dealt:]
        self.assertEqual([cell for cell in again if cell[1] == 'request'], [second.frames[dealt - 1]])   # the open ask's frame only
        self.assertEqual([cell for cell in again if cell[1] != 'request'],
                         [cell for cell in second.frames[:dealt] if cell[1] != 'request'])   # every other frame, in order
        self.assertEqual((second.asks, second.protocol.asked), (asked + 1, 3))     # asked again once: for what is open
        self.play(2, first, second)                   # the moves of the second turn: the battle goes on
        self.asked(first, second)
        self.assertEqual(first.asks, 4)
        self.assertGreaterEqual(second.asks, 4)       # asked again for what it was given again

    def test_one_that_comes_back_after_its_battle_ended_is_told_so_again(self):
        """The end came while it was away: it is given what it missed -- the line of the surrender and the end, and
        how the battle ended --, it keeps its seat, and it goes on by a rematch, as a client that stayed does."""
        from net.server import READY
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        self.play(4, first, second)
        self.asked(first, second)                     # the moves of the second turn: what the test's clients leave
        self.away(second)
        had = len(second.messages)
        first.surrender()
        self.over(first)
        self.settle(lambda: not self.server.games)    # the battle is over and gone
        self.assertEqual([kind for number, kind in first.frames].count('end'), 2)     # the end, then how it ended
        second.back(self.port)
        self.until((second,), lambda: second.ended, what='BJK was not told that its battle is over')
        self.quietly((second,))
        self.assertEqual([(text.strip(), asked) for text, asked in second.told()[had:]],
                         [('Satoshi surrendered!', None), ('', END)])
        self.assertEqual((second.protocol.outcome['kind'], second.protocol.outcome['by'],
                          self.server.game_players['BJK']['status']), ('surrender', 0, READY))
        second.rematch(TEAMS[1])
        self.settle(lambda: self.server.game_waiting is not None, what='the rematch was not taken')
        self.assertEqual(self.totals(), {'BJK': ('1', '1'), 'Satoshi': ('0', '1')})

    # ---------------------------------------------------------------- a state that cannot be written
    def test_a_state_that_cannot_be_written_ends_the_battle_as_a_crash(self):
        """A NaN gets into the state of one line of the log.  The frame of it is not written -- nothing of it is
        numbered, kept or sent --, the error goes back to the session, which ends the battle as a crash: both seats
        are told that it is over once, with how, the battle is taken off the server, nothing is counted, and no
        ``NaN`` is on the wire."""
        self.unwritable_from('Round 1')
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.play(2, first, second)               # the leads: the line that opens the turn cannot be sent
            self.over(first, second)
        game, = self.games
        self.assertEqual((ended(game.session.outcome), game.session.outcomes), (('crash', None, None, None), [game.session.outcome]))
        self.assertIsInstance(game.session.outcome.error, ValueError)
        self.assertIn('ValueError: Out of range float values are not JSON compliant', said.getvalue())
        for line in (first, second):
            self.assertNotIn(b'NaN', line.raw)
            self.assertEqual((line.messages[-1]['action_required'], line.frames[-1][1]), (END, 'end'))
            self.assertEqual([kind for number, kind in line.frames].count('end'), 1)   # a crash is told by one frame
            self.assertEqual(line.protocol.outcome['kind'], 'crash')
        self.assertEqual((self.server.games, self.totals(), 'log_counter' in self.redis.strings),
                         ({}, {'BJK': ('0', '0'), 'Satoshi': ('0', '0')}, False))

    def test_the_end_of_a_battle_whose_state_cannot_be_written_is_told_without_it(self):
        """The NaN is in the state of the battle for good: the end would carry it too.  The end is told without a
        state, and each client locks its window on the last state it had; the battle is taken off the server all the
        same, and no ``NaN`` is on the wire."""
        self.unwritable_from('Round 1')
        first = self.client('Satoshi')
        second = self.client('BJK', TEAMS[1])
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.play(2, first, second)               # the leads: the line that opens the turn cannot be sent
            self.over(first, second)
        game, = self.games
        self.assertEqual(ended(game.session.outcome), ('crash', None, None, None))
        self.assertIn('ValueError: Out of range float values are not JSON compliant', said.getvalue())
        for line in (first, second):
            self.assertNotIn(b'NaN', line.raw)
            shown = line.messages[-2]['state']        # the state it was shown last: that of the line before the end
            self.assertEqual(line.messages[-1], {'state': shown, 'log': '', 'action_required': END})
            self.assertEqual((line.frames[-1][1], line.protocol.outcome['kind']), ('end', 'crash'))
        self.assertEqual((self.server.games, game.end, self.totals(), 'log_counter' in self.redis.strings),
                         ({}, True, {'BJK': ('0', '0'), 'Satoshi': ('0', '0')}, False))

    def test_waiting_disconnect_and_cross_tier_play_up_on_real_server(self):
        """Pending issues 89 & 163 over real localhost TCP sockets:
        1) Alice logs in with UU and disconnects while waiting -> empty waiting game is cleaned up.
        2) Bob (UU playing up in OU) and Carol (OU preset) log in -> paired in the same OU game,
           Bob receives the lower-tier recommendation notice, both are asked for leads, and game.match_tier == 'ou'."""
        from data.teams import tier_mismatch_notice

        alice = self.client('AliceWait', 'PRESET|392')
        self.settle(lambda: 'AliceWait' in self.server.game_players, what='AliceWait was not seated')
        alice.close()
        alice.sock = None
        alice.protocol.forget()
        self.settle(lambda: not self.server.games and not self.server.waiting_games,
                    what='empty waiting game was not cleaned up after disconnect')

        bob = self.client('BobUU', 'PRESET|392|ou')
        carol = self.client('CarolOU', 'PRESET|3')
        self.asked(bob, carol)
        game = self.games[-1]
        self.assertEqual((game.match_tier, game._fixed_match_tier), ('ou', 'ou'))
        self.assertIn(tier_mismatch_notice('uu', 'ou'), bob.notices)
        self.assertEqual(carol.notices, [])
        self.assertEqual(self.server.waiting_games, {})
        carol.surrender()
        self.over(bob, carol)
        self.settle(lambda: not self.server.games)

    def test_higher_tier_team_is_refused_from_lower_tier_on_real_server(self):
        """Pending issue 89 over a real socket: an OU preset asking for UU is refused with reason 'tier'."""
        from ui.setup_choices import tier_down_message
        frame = protocol.encode(protocol.login(protocol.VERSION, 'DaveOU', PASSWORD, 'PRESET|3|uu'))
        said = self.said_then_closed(self.raw_line(frame), 'tier-down login was not refused and closed')
        self.assertEqual(said, protocol.encode(protocol.refused('tier', 'DaveOU', tier_down_message('ou', 'uu'))))
        self.assertEqual((self.server.client_key, self.server.games, self.server.waiting_games,
                          self.server.game_players), ({}, {}, {}, {}))


if __name__ == '__main__':
    unittest.main()
