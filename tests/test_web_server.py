# -*- coding: utf-8 -*-
"""Tests of the web battle client's server (``app/web_server.py``).

* the helpers that need no socket: the WebSocket frame, the check of a team, what counts as a replay
  (the file of one is ``session/replay.py``: ``tests/test_replay.py``);
* the HTTP side over a real socket: the page, the art, the endpoints and what they refuse;
* ``/ws/pve``: a battle against the computer, played over a WebSocket by a client of this
  module, with a real game of the engine;
* ``/ws/online``: the gateway to the game server, first over a stand-in for its wire protocol
  and then against the real ``Server`` with a stand-in for Redis;
* ``/shark/ws``: a game of PokeShark, a game of the lobby that is not the battle, played over a
  WebSocket by a client of this module with the game's own link;
* the entry point: ``python -m app.serve``, without and with ``--online`` (the game server then).

The WebSocket client speaks the protocol (RFC 6455) by hand with the standard library, so
the page itself is not needed here; ``tests/test_web_client_js.py`` is about the page.

Run with a Qt-capable interpreter (QT_QPA_PLATFORM=offscreen is set here).  The battles of
the engine play at full speed in these tests: the window paces its log lines, a test need not.
"""
import base64
import collections
import contextlib
import faulthandler
import gzip
import http.client
import io
import json
import os
import pickle
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from data.moves import Moves

from net.ids import Signal
from ui.display import names

from app import web_server
from app.web_server import (
    DEFAULT_WEB_PORT, MAX_REPLAY_BYTES, MAX_TEAM_TEXT, PageView, WebServer, _ws_accept,
    connect_error, count_nodes, frame, team_choice, team_wire_problem, unmask, valid_snapshots,
)

from data.teams import TeamParseError, list_preset_team_ids, parse_team_sheet, preset_team_path

from session.game import Game
from ui.dialogs.team_selection import TeamChoice
from ui import games as lobby_games
from net import protocol
from session import replay as pbr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD_REPLAY = os.path.join(ROOT, 'tests', 'replay_old_format.pkl.gz')     # a replay as saved until batch 4i of the refactor
NEW_REPLAY = os.path.join(ROOT, 'tests', 'replay_new_format.pbr.gz')     # the same, converted (tools/convert_replay.py)
ASK = (Signal.Move, Signal.Switch, Signal.Switch_in_turn)
SWITCH, MOVE = 3, 0                  # ActionType.Switch, ActionType.Common
PVE, ONLINE = '/ws/pve', '/ws/online'
# a game of PokeShark on a page, and the files of its page (ui/games.py: the game's own repository, games/pokeshark)
SHARK, SHARK_FILES = '/shark/ws', '/shark/'
# whether the game is checked out with its page for a browser: the three files ui/games.py looks for
SHARK_HERE = all(os.path.isfile(os.path.join(ROOT, 'games', 'pokeshark', 'pokeshark', *parts))
                 for parts in (('server.py',), ('web', 'shark.js'), ('web', 'shark.css')))
# whether the game's theme has its art with it (ui/games.py gives it under /shark/art/): two files every theme with
# art has
SHARK_ART_HERE = SHARK_HERE and all(os.path.isfile(os.path.join(ROOT, 'games', 'pokeshark', 'pokeshark', 'themes',
                                                                'sanguosha', 'art', *parts))
                                    for parts in (('table.jpg',), ('card', 'tao.png')))
# a five-seat game as the page sends it to be opened; the whole of it under the computer is a known game
SHARK_GAME = {'mode': 'five_player_identity', 'difficulty': 'medium', 'hero': 'ganning', 'identity': 'rebel',
              'seed': 20261207}
# the same as a duel: a duel has no identities to choose, and the player leads
SHARK_DUEL = {'mode': 'duel', 'identity': None, 'seed': 5}
BUSY_SHARK = '同时开的牌局太多，请稍后再试。'
NO_SHARK = '这个服务器上没有 PokeShark 的网页（games/pokeshark 没有检出，或者检出的是还没有网页的版本）。'
NOT_ON_OFFER = 'The battle was not started: the team or the opponent is not one on offer.'
NOT_STARTED = 'The battle was not started: one is already being played.'
NO_ONLINE = 'Online play is not running on this server.'
BUSY = 'Too many battles against the computer are being played; try again later.'
NAME_PROBLEM = 'the user name is empty, too long or holds a "$"'
# the Z-Crystals of single species: they are not in the engine's table (docs/PENDING_ISSUES.md, 82) but preset
# teams hold them, so they are among the stones whose picture the assets carry (resource/assets/powers/z/)
Z_CRYSTALS_OF_SINGLE_SPECIES = [
    'Pikanium Z', 'Pikashunium Z', 'Eevium Z', 'Snorlium Z', 'Mewnium Z', 'Decidium Z', 'Incinium Z',
    'Primarium Z', 'Lycanium Z', 'Kommonium Z', 'Mimikium Z', 'Tapunium Z', 'Marshadium Z', 'Solganium Z',
    'Lunalium Z', 'Aloraichium Z', 'Ultranecrozium Z']
PASSWORD_PROBLEM = 'the password holds a "$" or "|TEAM|", or is too long'
TEAM_PROBLEM = 'the team is not in the wire form'
OPENING = 'The game between Satoshi and BJK started!'          # the first line of a battle
# six times the same set, with more effort values than a Pokémon may have
ILLEGAL_SET = (
    'Landorus-Therian @ Choice Scarf\n'
    'Ability: Intimidate\n'
    'EVs: 252 HP / 252 Atk / 252 Spe\n'
    'Jolly Nature\n'
    '- Earthquake\n'
    '- U-turn\n'
    '- Stone Edge\n'
    '- Stealth Rock'
)
ILLEGAL_TEAM = '\n\n'.join([ILLEGAL_SET] * 6)


def _http(port, path, method='GET', body=None, headers=None):
    """``(status, headers in lower case, body)`` of one request to the server on ``port``."""
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=15)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        return response.status, dict((k.lower(), v) for k, v in response.getheaders()), response.read()
    finally:
        conn.close()


def _json_post(port, path, obj):
    return _http(port, path, 'POST', json.dumps(obj), {'Content-Type': 'application/json'})


def _free_port():
    with contextlib.closing(socket.socket()) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _quiet():
    """The engine prints whatever it builds; keep that out of the test output."""
    return contextlib.redirect_stdout(io.StringIO())


_SILENCE = None


def setUpModule():
    """Battles are started from the tests and from the threads that answer the page: all
    that the engine prints is kept out of the test output (unittest writes to stderr)."""
    global _SILENCE
    _SILENCE = _quiet()
    _SILENCE.__enter__()


def tearDownModule():
    _SILENCE.__exit__(None, None, None)


def _until(condition, timeout=10.0, step=None):
    """Whether ``condition`` held within ``timeout`` seconds (``step`` runs between looks)."""
    end = time.time() + timeout
    while True:
        if condition():
            return True
        if step is not None:
            step()
        if time.time() >= end:
            return condition()
        time.sleep(0.01)


# the first preset team of a tier the parser takes: a battle of a test must be able to load
# its team (``None`` as the tier: any preset)
_TEAM = {}


def _loadable_preset(tier=None):
    """``{'mode': 'preset', 'preset_id': id}`` of the first preset of ``tier`` the parser takes,
    or None where none does."""
    if tier not in _TEAM:
        for tid in list_preset_team_ids(tier):
            try:
                with open(preset_team_path(tid), encoding='utf-8', errors='replace') as f:
                    text = f.read()
                with _quiet():
                    parse_team_sheet(text)
            except TeamParseError:
                continue
            _TEAM[tier] = (tid, text)
            break
        else:
            _TEAM[tier] = None
    return {'mode': 'preset', 'preset_id': _TEAM[tier][0]} if _TEAM[tier] else None


def _preset_text(tier=None):
    _loadable_preset(tier)
    return _TEAM[tier][1] if _TEAM[tier] else None


class _Qt(object):
    """The one QApplication of the tests."""

    app = None

    @classmethod
    def get(cls):
        if cls.app is None:
            from PyQt5.QtWidgets import QApplication
            cls.app = QApplication.instance() or QApplication([])
        return cls.app


# _ThreadedSocket, _FakeRedis and WsClient are in tools/standins.py since stage 4, batch 4a: tools/wire.py
# records what the servers put on the wire through them too.  Imported here again: this module's own
# tests use them by these names.
from tools.standins import WsClient, _FakeRedis, _ThreadedSocket  # noqa: F401


def _wait_for(clients, wanted, timeout=10.0, pump=None):
    """``(client, message)`` for the first message of any of ``clients`` that ``wanted``
    accepts; ``(None, None)`` when none came in time."""
    end = time.time() + timeout
    while time.time() < end:
        for client in clients:
            message = client.recv(0.01, pump)
            if message is not None and wanted(message):
                return client, message
    return None, None


def _pick(state, required):
    """A legal answer to ``required`` for the seat that got ``state``, as the page sends it:
    the first other Pokémon that is alive, or the strongest move it has left (so that a
    battle of a test is over in a reasonable number of turns)."""
    team = state['my_team']
    if required in (Signal.Switch, Signal.Switch_in_turn):
        alive = [i for i, pkm in enumerate(team['pkms']) if pkm['alive'] and i != team['pivot']]
        if alive:
            return {'kind': 'action', 'type': SWITCH, 'item': alive[0]}
    if not _POWER:
        from data.moves import Moves
        for info in Moves.values():
            _POWER[info['name']] = info.get('basePower') or 0
    best = None
    for i, on in enumerate(team['masks']['move']):
        if on:
            power = _POWER.get(team['pkms'][team['pivot']]['moves'][i]['name'], 0)
            if best is None or power > best[0]:
                best = (power, i)
    # no move left is Struggle to the engine, whatever number is sent with it
    return {'kind': 'action', 'type': MOVE, 'item': 0 if best is None else best[1]}


_POWER = {}                                   # a move's name (data/moves.py): its base power


def _may_switch(state):
    """Whether the page may send its Pokémon back now and bring another out (what the state says of
    the move: the engine's mask, and a Pokémon alive on the bench)."""
    team = state['my_team']
    return bool(team['masks']['switch']) and any(
        pkm['alive'] for i, pkm in enumerate(team['pkms']) if i != team['pivot'])


def _is_end(message):
    return message.get('kind') == 'game' and message.get('action_required') == Signal.End




class _FakeGameServer(_ThreadedSocket):
    """What ``net/server.py`` is from the other end of a socket, for the gateway alone: it
    notes every byte it is given and says what the test tells it to (frames of the online
    protocol, ``net/protocol.py``, or raw bytes for what is not one)."""

    def __init__(self):
        _ThreadedSocket.__init__(self)
        self.received = []

    def serve(self, conn):
        try:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                with self.lock:
                    self.received.append(chunk.decode('utf-8'))
        except OSError:
            pass
        finally:
            self._forget(conn)
            conn.close()

    def said(self):
        """Everything the gateway wrote so far."""
        with self.lock:
            return ''.join(self.received)

    def said_within(self, text, timeout=10.0):
        """Whether ``text`` is among the bytes the gateway wrote within ``timeout`` seconds."""
        return _until(lambda: text in self.said(), timeout)

    def say(self, text):
        """``text`` (or bytes: what is no frame, or not a whole one) goes to the gateway as it is."""
        with self.lock:
            conns = list(self.conns)
        if not conns:
            raise AssertionError('_FakeGameServer.say called before any gateway connection was accepted')
        for conn in conns:
            conn.sendall(text if isinstance(text, bytes) else text.encode('utf-8'))

    def say_frame(self, *frames):
        """The game server sends the ``frames`` (``net/protocol.py``), as the lines frames are."""
        with self.lock:
            conns = list(self.conns)
        if not conns:
            raise AssertionError('_FakeGameServer.say_frame called before any gateway connection was accepted')
        for conn in conns:
            conn.sendall(b''.join(protocol.encode(frame) for frame in frames))

    def frames(self):
        """The frames the gateway wrote so far, as ``net/protocol.py`` reads them (an unfinished end left out)."""
        with self.lock:
            said = ''.join(self.received)
        return [protocol.decode(line) for line in said.split('\n') if line]

    def said_frame_within(self, frame, timeout=10.0):
        """Whether ``frame`` is among the frames the gateway wrote within ``timeout`` seconds."""
        return _until(lambda: frame in self.frames(), timeout)




class FrameTests(unittest.TestCase):

    def test_a_frame_and_its_masking(self):
        self.assertEqual(frame(0x1, b''), b'\x81\x00')
        self.assertEqual(frame(0x1, b'abc'), b'\x81\x03abc')
        self.assertEqual(frame(0x8, b'\x03\xe8bye'), b'\x88\x05\x03\xe8bye')
        self.assertEqual(frame(0x1, b'x' * 125), b'\x81\x7d' + b'x' * 125)
        self.assertEqual(frame(0x1, b'x' * 126), b'\x81\x7e\x00\x7e' + b'x' * 126)
        self.assertEqual(frame(0x1, b'x' * 65535)[:4], b'\x81\x7e\xff\xff')
        big = frame(0x2, b'y' * 70000)
        self.assertEqual(big[:10], b'\x82\x7f' + struct.pack('>Q', 70000))
        self.assertEqual(big[10:], b'y' * 70000)
        for n in (0, 1, 2, 3, 4, 5, 7, 8, 9, 300):
            payload = os.urandom(n)
            for mask in (b'\x12\x34\x56\x78', b'\0\0\0\0', os.urandom(4)):
                masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
                self.assertEqual(unmask(masked, mask), payload, (n, mask))

    def test_the_handshake_key(self):
        self.assertEqual(_ws_accept('dGhlIHNhbXBsZSBub25jZQ=='), 's3pPLMBiTxaQ9kYGzzhZRbK+xOo=')  # RFC 6455, 1.3


class TeamAndErrorTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = _preset_text()
        if cls.text is None:
            raise unittest.SkipTest('no preset team parses')

    @staticmethod
    def _b64(text):
        return base64.b64encode(text.encode('utf-8')).decode('ascii')

    def test_what_may_be_passed_on_as_a_team(self):
        tid = list_preset_team_ids()[0]
        for wire in ('RANDOM', 'random', ' RANDOM ', 'PRESET|%d' % tid, 'TEXT|' + self._b64(self.text),
                     'RANDOM|ou', 'RANDOM|uu', 'TEXT|ubers|' + self._b64(self.text),
                     'PRESET|392|ou', 'RANDOM|uu|ou', 'RANDOM|uu|ubers', 'RANDOM||ou',
                     'TEXT|uu|' + self._b64(self.text) + '|ou'):   # with tier & play-up match tier (#24, #89)
            self.assertIsNone(team_wire_problem(wire), wire)
        refused = [None, 5, '', '   ', 'PRESET', 'PRESET|abc', 'PRESET|-1', 'PRESET|99999999999',
                   'PRESET|%d x' % tid, 'TEXT|', 'TEXT|not base64!', 'TEXT|' + self._b64('not a team'),
                   'TEXT|%%%', '__SURRENDER__', ['RANDOM'],
                   'RANDOM|nu', 'RANDOM|OU', 'TEXT|nu|' + self._b64(self.text),   # no such tier, as the game server reads it
                   'TEXT|uu', 'RANDOM|uu|RANDOM', 'TEXT|uu|' + self._b64('not a team'),
                   'PRESET|3|uu', 'PRESET|153|ou', 'RANDOM|ou|uu', 'RANDOM|ubers|ou',
                   'PRESET|392|nu', 'RANDOM|uu|OU', 'RANDOM|uu|ou|ubers',
                   'TEXT|ubers|' + self._b64(self.text) + '|ou']
        for wire in refused:
            self.assertIsInstance(team_wire_problem(wire), str, repr(wire))
        self.assertIsNone(team_wire_problem('TEXT|' + self._b64(ILLEGAL_TEAM)))
        self.assertEqual(team_wire_problem('TEXT|' + self._b64('x' * (MAX_TEAM_TEXT + 2))),
                         'the team text is too long')

    def test_a_team_as_the_page_sends_it(self):
        preset = _loadable_preset()
        self.assertEqual(team_choice({'mode': 'random'}), TeamChoice(mode='random'))
        self.assertEqual(team_choice(preset), TeamChoice(mode='preset', preset_id=preset['preset_id']))
        self.assertEqual(team_choice({'mode': 'text', 'showdown_text': self.text}),
                         TeamChoice(mode='text', showdown_text=self.text))
        # with the tier chosen in the dialog: one of TIERS, or none
        self.assertEqual(team_choice({'mode': 'random', 'tier': 'uu'}), TeamChoice(mode='random', tier='uu'))
        self.assertEqual(team_choice(dict(preset, tier='ubers')),
                         TeamChoice(mode='preset', preset_id=preset['preset_id'], tier='ubers'))
        self.assertEqual(team_choice({'mode': 'text', 'showdown_text': self.text, 'tier': 'ou'}),
                         TeamChoice(mode='text', showdown_text=self.text, tier='ou'))
        self.assertEqual(team_choice({'mode': 'random', 'tier': None}), TeamChoice(mode='random'))
        # the team the dialog drew for a random choice and showed (#25): named by its number, it is
        # the one played in a battle on this machine
        drawn = _loadable_preset('ou')['preset_id']
        self.assertEqual(team_choice({'mode': 'random', 'preset_id': drawn, 'tier': 'ou'}),
                         TeamChoice(mode='random', preset_id=drawn, tier='ou'))
        self.assertEqual(team_choice({'mode': 'random', 'preset_id': None, 'tier': 'ou'}),
                         TeamChoice(mode='random', tier='ou'))
        with _quiet():                                            # what the parser says of what it builds
            for bad in (None, 'random', {}, {'mode': 'nope'}, {'mode': 'preset'},
                        {'mode': 'preset', 'preset_id': True}, {'mode': 'preset', 'preset_id': 987654},
                        {'mode': 'preset', 'preset_id': '3'}, {'mode': 'text'},
                        {'mode': 'text', 'showdown_text': 3},
                        {'mode': 'text', 'showdown_text': 'x' * (MAX_TEAM_TEXT + 1)},
                        {'mode': 'text', 'showdown_text': 'this is not a team'},
                        {'mode': 'text', 'showdown_text': ILLEGAL_TEAM},   # the rules refuse it: so does the dialog's OK (#25)
                        {'mode': 'random', 'preset_id': True}, {'mode': 'random', 'preset_id': 987654},
                        {'mode': 'random', 'preset_id': '3'},
                        {'mode': 'random', 'tier': 'nu'}, {'mode': 'random', 'tier': 'OU'},   # the dialog offers TIERS only
                        {'mode': 'random', 'tier': 3}, {'mode': 'text', 'showdown_text': self.text, 'tier': 'x'}):
                self.assertIsNone(team_choice(bad), bad)
        # a preset that does not pass the check (none is in team/: one is put in its place) is refused, drawn or chosen
        with patch.object(web_server, '_preset_text', lambda tid: ILLEGAL_TEAM), _quiet():
            self.assertIsNone(team_choice({'mode': 'preset', 'preset_id': 1}))
            self.assertIsNone(team_choice({'mode': 'random', 'preset_id': 1, 'tier': 'ou'}))
        with patch.object(web_server, '_preset_text', lambda tid: None), _quiet():    # not there at all
            self.assertIsNone(team_choice({'mode': 'preset', 'preset_id': 1}))
            self.assertIsNone(team_choice({'mode': 'random', 'preset_id': 1, 'tier': 'ou'}))

    def test_what_a_failed_connection_is_called(self):
        self.assertEqual(connect_error(socket.timeout()), 'Network operation timed out')
        self.assertEqual(connect_error(socket.gaierror(8, 'name')), 'Host not found')
        self.assertEqual(connect_error(ConnectionRefusedError(111, 'refused')), 'Connection refused')
        self.assertEqual(connect_error(OSError()), 'Connection refused')

    def test_the_address_of_this_machine(self):
        self.assertIsInstance(web_server.lan_ip(), str)
        self.assertTrue(web_server.lan_ip())


class ReplayFileTests(unittest.TestCase):

    def test_no_pickle_is_read(self):
        """Until stage 4, batch 4i of the refactor the server read a replay with an unpickler that refused every class
        (``ReplayUnpickler``).  A replay is JSON lines since (``session/replay.py``): no pickle is read at all.  A file
        that begins as the old ones did is refused with what to do, and nothing in it is run."""
        self.assertFalse(hasattr(web_server, 'ReplayUnpickler'))
        with tempfile.TemporaryDirectory() as tmp:
            marker = os.path.join(tmp, 'MARKER')
            body = b"cos\nsystem\n(S'touch %s'\ntR." % marker.encode('utf-8')        # os.system('touch <the marker>')
            hostile = b'\x80\x04\x95' + struct.pack('<Q', len(body)) + body + b'.'    # as the clients wrote their pickles
            path = os.path.join(tmp, 'battle.pkl')
            with open(path, 'wb') as f:
                f.write(hostile)
            with open(path, 'rb') as f:
                pickle.load(f)                                  # a plain reader runs what the file holds
            self.assertTrue(os.path.exists(marker))
            os.remove(marker)
            with self.assertRaises(pbr.ReplayError) as caught:
                pbr.read(path)
            self.assertEqual(str(caught.exception), pbr.OLD_FORMAT)
            self.assertFalse(os.path.exists(marker))            # nothing of it was run

    def test_what_counts_as_a_replay(self):
        self.assertTrue(valid_snapshots([{'state': 1}]))
        self.assertTrue(valid_snapshots([{'state': {}, 'log': '', 'action_required': None}]))
        for bad in (None, [], {}, 'x', [{'log': ''}], [{'state': 1}, {'nope': 2}], [1]):
            self.assertFalse(valid_snapshots(bad), bad)

    def test_shared_values_are_counted_as_often_as_met(self):
        self.assertEqual(count_nodes([{'a': 1}, 'xy']), 5)
        self.assertEqual(count_nodes([{'state': 1}]), 4)
        self.assertEqual(count_nodes([{'state': list(range(50))}]), 54)
        shared = [1, 2]
        self.assertEqual(count_nodes([shared, shared]), 7)
        with self.assertRaises(ValueError):
            count_nodes([[1, 2]] * 3, limit=6)
        cyclic = []
        cyclic.append(cyclic)
        with self.assertRaises(ValueError):
            count_nodes(cyclic, limit=10)
        with patch.object(web_server, 'MAX_REPLAY_NODES', 5):
            with self.assertRaises(ValueError):
                count_nodes([1, 2, 3, 4, 5, 6])            # the budget of the module unless one is given


class PageTests(unittest.TestCase):
    """The page and the art over HTTP; nothing here runs the engine."""

    @classmethod
    def setUpClass(cls):
        cls.web = WebServer('127.0.0.1', 0, game_host=None)
        cls.web.start()
        cls.port = cls.web.port

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()

    def test_the_page(self):
        status, headers, body = _http(self.port, '/')
        self.assertEqual(status, 200)
        self.assertTrue(headers['content-type'].startswith('text/html'), headers)
        self.assertEqual(headers['x-frame-options'], 'DENY')
        self.assertEqual(headers['cache-control'], 'no-cache')
        self.assertIn('last-modified', headers)
        # only the page's own scripts, styles and (WebSocket) server: nothing of another site
        self.assertEqual(headers['content-security-policy'],
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self'; connect-src 'self' ws://127.0.0.1:%d wss://127.0.0.1:%d; "
                         "base-uri 'self'; form-action 'self'; frame-ancestors 'none'" % (self.port, self.port))
        self.assertEqual(headers['x-content-type-options'], 'nosniff')
        self.assertEqual(headers.get('content-encoding'), None)
        text = body.decode('utf-8')
        for piece in ('<title>Pokémon Battle Env</title>', 'id="window"', 'id="lobby"', '<script src="app.js">',
                      '<script src="setup.js">', '<script src="lobby.js">', '<link rel="stylesheet" href="setup.css">',
                      '<link rel="stylesheet" href="lobby.css">',
                      '<script src="arena.js"></script>\n<script src="app.js"></script>',
                      '<link rel="stylesheet" href="lobby.css">\n<link rel="stylesheet" href="arena.css">',
                      'id="pkm_switch_5"', 'id="log_view"'):
            self.assertIn(piece, text)
        self.assertEqual(len(body), int(headers['content-length']))
        # the page is asked for again before it is used: not changed is answered so
        status, headers2, body2 = _http(self.port, '/', headers={'If-Modified-Since': headers['last-modified']})
        self.assertEqual((status, body2, headers2['cache-control']), (304, b'', 'no-cache'))
        status, _, _ = _http(self.port, '/', headers={'If-Modified-Since': 'Thu, 01 Jan 1970 00:00:00 GMT'})
        self.assertEqual(status, 200)
        # only the page carries the policy of what it may load
        status, headers, _ = _http(self.port, '/client.css')
        self.assertEqual((status, 'content-security-policy' in headers, 'x-frame-options' in headers),
                         (200, False, False))

    def test_its_files_and_what_is_not_one(self):
        for name, kind in (('client.css', 'text/css'), ('dialogs.css', 'text/css'), ('setup.css', 'text/css'),
                           ('lobby.css', 'text/css'),
                           ('pbe.js', 'application/javascript'), ('format.js', 'application/javascript'),
                           ('battle.js', 'application/javascript'), ('dialogs.js', 'application/javascript'),
                           ('net.js', 'application/javascript'), ('setup.js', 'application/javascript'),
                           ('lobby.js', 'application/javascript'), ('app.js', 'application/javascript'),
                           ('index.html', 'text/html'),
                           ('arena.css', 'text/css'),                   # the arena themes of the battle window and their selector
                           ('arena.js', 'application/javascript')):
            status, headers, body = _http(self.port, '/' + name)
            self.assertEqual(status, 200, name)
            self.assertTrue(headers['content-type'].startswith(kind), (name, headers))
            self.assertGreater(len(body), 100, name)
        status, headers, packed = _http(self.port, '/battle.js', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((status, headers['content-encoding'], headers['vary']), (200, 'gzip', 'Accept-Encoding'))
        with gzip.GzipFile(fileobj=io.BytesIO(packed)) as f, \
                open(os.path.join(ROOT, 'web', 'battle.js'), 'rb') as same:
            self.assertEqual(f.read(), same.read())
        status, headers, body = _http(self.port, '/battle.js')
        self.assertEqual((status, headers.get('content-encoding'), int(headers['content-length'])), (200, None, len(body)))
        self.assertGreater(len(body), 1000)
        self.assertLess(len(packed), len(body) // 3)           # a third of it on the wire
        # the pictures of the field under the themes (web/skins/): files of the page in their own kind
        for name in ('obsidian_arena.webp', 'ember_arena.webp'):
            with open(os.path.join(ROOT, 'web', 'skins', name), 'rb') as f:
                arena = f.read()
            status, headers, body = _http(self.port, '/skins/' + name)
            self.assertEqual((status, headers['content-type'], body), (200, 'image/webp', arena), name)
            self.assertEqual((body[:4], body[8:12]), (b'RIFF', b'WEBP'), name)
        for path in ('/nope.js', '/../main/server.py', '/..%2fmain%2fserver.py', '/..%5cmain%5cserver.py',
                     '/%2e%2e/main/server.py', '/web/../main/server.py', '/.git/config', '/index.html/x',
                     '/README.md', '/..'):
            status, _, _ = _http(self.port, path)
            self.assertEqual(status, 404, path)
        status, _, body = _http(self.port, '/api/nothing')
        self.assertEqual((status, json.loads(body)), (404, {'error': 'no such endpoint'}))

    @unittest.skipUnless(SHARK_HERE, 'PokeShark is not checked out with its page for a browser')
    def test_the_files_of_pokesharks_page(self):
        """``/shark/``: the page of a game of the lobby, given as the lobby's own files are and from where the
        game's repository is mounted (``ui/games.py``) -- and nothing else from there."""
        folder = os.path.join(ROOT, 'games', 'pokeshark', 'pokeshark', 'web')
        for name, kind in (('shark.js', 'application/javascript'), ('shark.css', 'text/css')):
            with open(os.path.join(folder, name), 'rb') as f:
                disk = f.read()
            status, headers, body = _http(self.port, SHARK_FILES + name)
            self.assertEqual((status, body, int(headers['content-length'])), (200, disk, len(disk)), name)
            self.assertTrue(headers['content-type'].startswith(kind), (name, headers))
            # the policy of what may be loaded is the lobby page's own (the game is mounted on it)
            self.assertEqual((headers['cache-control'], 'content-security-policy' in headers,
                              'x-frame-options' in headers), ('no-cache', False, False))
            self.assertNotIn('content-encoding', headers)
            status, _, body = _http(self.port, SHARK_FILES + name, method='HEAD')
            self.assertEqual((status, body), (200, b''), name)
        status, headers, _ = _http(self.port, SHARK_FILES + 'shark.js')
        status, _, body = _http(self.port, SHARK_FILES + 'shark.js',
                                headers={'If-Modified-Since': headers['last-modified']})
        self.assertEqual((status, body), (304, b''))                   # asked again before it is used
        with open(os.path.join(folder, 'shark.js'), 'rb') as f:
            script = f.read()
        status, headers, packed = _http(self.port, SHARK_FILES + 'shark.js', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((status, headers['content-encoding'], headers['vary']), (200, 'gzip', 'Accept-Encoding'))
        self.assertEqual(gzip.decompress(packed), script)                # what is on the disk, unpacked
        self.assertLess(len(packed), len(script) // 3)                   # a third of it on the wire
        # no page of the game's own (the lobby is the page), nothing of its code, nothing from under another
        # directory or with another name
        for name in ('', 'index.html', 'nope.js', 'server.py', 'ui/page.py', '../web/app.js', '..%2fweb%2fapp.js',
                     '%2e%2e/web/app.js', 'sub/x.js', '.hidden.js', 'shark.js%00', 'SHARK.JS', 'shark%20js',
                     'shark.js.', 'shark.js;x'):
            status, _, body = _http(self.port, SHARK_FILES + name)
            self.assertEqual((status, body), (404, b'Not found\n'), name)

    @unittest.skipUnless(SHARK_ART_HERE, 'PokeShark is not checked out with art in its theme')
    def test_the_art_of_pokesharks_theme(self):
        """``/shark/art/``: the pictures and the font of the game's theme, by the addresses its model carries, as
        the game says they are (``ui/games.py`` ``pokeshark_art`` asks it: where the file is and its kind) -- and
        nothing else: not a file the theme does not have, not a way out of its directory, not its code."""
        asked = [('art/table.jpg', 'image/jpeg'), ('art/card/tao.png', 'image/png'), ('art/hero/guanyu.png', 'image/png'),
                 ('art/card_back.png', 'image/png'), ('art/key.png', 'image/png'), ('art/key_gold.png', 'image/png')]
        font = lobby_games.pokeshark_art('art/display.ttf')
        if font is not None:                                   # the theme has a font: given in a kind of a font
            asked.append(('art/display.ttf', 'font/ttf' if font[0].suffix == '.ttf' else 'font/otf'))
        self.assertGreaterEqual(len(asked), 6)
        for address, kind in asked:
            found = lobby_games.pokeshark_art(address)
            self.assertIsNotNone(found, address)
            with open(found[0], 'rb') as f:
                disk = f.read()
            status, headers, body = _http(self.port, SHARK_FILES + 'art/' + address)
            self.assertEqual((status, body, int(headers['content-length'])), (200, disk, len(disk)), address)
            self.assertEqual((headers['content-type'], headers['cache-control'], 'content-encoding' in headers,
                              headers['x-content-type-options']), (kind, 'no-cache', False, 'nosniff'), address)
            status, _, body = _http(self.port, SHARK_FILES + 'art/' + address, method='HEAD')
            self.assertEqual((status, body), (200, b''), address)
        for address in ('', 'art', 'art/', 'art/nope.png', 'art/display.ttf%00', 'art/../serve.py', 'art/art/../../serve.py',
                        'art/serve.py', 'art/pokeshark/presenter.py', 'art/ART/table.jpg', 'art//table.jpg', 'art/card/tao.png;x'):
            status, _, body = _http(self.port, SHARK_FILES + 'art/' + address)
            self.assertEqual((status, body), (404, b'Not found\n'), address)
        with patch.object(lobby_games, 'POKESHARK_ROOT', os.path.join(ROOT, 'games', 'nowhere')):
            status, _, body = _http(self.port, SHARK_FILES + 'art/art/table.jpg')
            self.assertEqual((status, body), (404, b'Not found\n'))

    def test_where_pokeshark_is_not_nothing_of_its_page_is_given(self):
        """The submodule not checked out, or at a version that has no page for a browser: the lobby's page is
        told so (no row: ui/games.py's sentence says how to get it), and what would ask for it gets nothing."""
        with patch.object(lobby_games, 'POKESHARK_ROOT', os.path.join(ROOT, 'games', 'nowhere')):
            status, _, body = _http(self.port, '/api/config')
            self.assertEqual((status, json.loads(body)['games']), (200, [{
                'page': 'pokeshark', 'name': 'PokeShark', 'caption': 'CARD GAME', 'icon': 'cards', 'here': False,
                'missing': '缺少 PokeShark（games/pokeshark）：git submodule update --init games/pokeshark'}]))
            status, _, body = _http(self.port, SHARK_FILES + 'shark.js')
            self.assertEqual((status, body), (404, b'Not found\n'))
            client = WsClient(self.port, SHARK)
            self.assertEqual((client.status, client.recv(5), client.recv(5), client.close_code),
                             (101, {'kind': 'status', 'text': NO_SHARK}, None, 1000))
            client.drop()                                                     # the server closed its side; close ours too
            self.assertTrue(_until(lambda: self.web.shark_open == 0, 10))     # nothing of it stays counted
        status, _, body = _http(self.port, '/api/config')
        self.assertEqual(json.loads(body)['games'][0]['here'], SHARK_HERE)     # as it was before

    def test_head(self):
        status, headers, body = _http(self.port, '/', method='HEAD')
        self.assertEqual((status, body), (200, b''))
        self.assertGreater(int(headers['content-length']), 1000)

    def test_a_websocket_address_is_not_a_page(self):
        for path in (PVE, ONLINE, SHARK):
            status, _, body = _http(self.port, path)
            self.assertEqual(status, 426, path)
            self.assertIn(b'WebSocket', body)

    def test_the_art(self):
        if not os.path.isdir(os.path.join(ROOT, 'resource', 'assets', 'pkm')):
            self.skipTest('resource/assets is not checked out')
        # the names carry dots, apostrophes and a percent sign
        for path in ('/assets/pkm/diancie.gif', '/assets/pkm/back/diancie.gif',
                     '/assets/pkm/mr.-mime.gif', '/assets/pkm/mime-jr..gif', '/assets/pkm/farfetch%E2%80%99d.gif',
                     '/assets/pkm/oricorio-pa%27u.gif', '/assets/pkm/zygarde-10%25.gif'):
            status, headers, body = _http(self.port, path)
            self.assertEqual((status, headers['cache-control'], len(body) > 100),
                             (200, 'public, max-age=86400', True), path)
            self.assertTrue(headers['content-type'].startswith('image/'), path)
        with open(os.path.join(ROOT, 'resource', 'assets', 'pkm', 'zygarde-10%.gif'), 'rb') as f:
            self.assertEqual(_http(self.port, '/assets/pkm/zygarde-10%25.gif')[2], f.read())
        # a form without a sprite of its own is served its species', front and back alike
        # (pending issue 142); a name the assets have nothing of, not even a species, is a 404
        for path, on_disk in (('/assets/pkm/gastrodon-east.gif', 'pkm/gastrodon.gif'),
                              ('/assets/pkm/back/gastrodon-east.gif', 'pkm/back/gastrodon.gif')):
            with open(os.path.join(ROOT, 'resource', 'assets', on_disk), 'rb') as f:
                self.assertEqual(_http(self.port, path)[2], f.read(), path)
        self.assertEqual(_http(self.port, '/assets/pkm/missingno.gif')[0], 404)
        # the battle backdrop: a random file of resource/assets/bg/ per request, so the
        # browser keeps none of it (the older single bg.png when the folder has none)
        bg_dir = os.path.join(ROOT, 'resource', 'assets', 'bg')
        if os.path.isdir(bg_dir):
            contents = {}
            for name in os.listdir(bg_dir):
                if name.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif')):
                    with open(os.path.join(bg_dir, name), 'rb') as f:
                        contents[name] = f.read()
            self.assertTrue(contents, 'no battle BG in resource/assets/bg')
            seen = set()
            for _ in range(8):
                status, headers, body = _http(self.port, '/assets/bg.png')
                self.assertEqual((status, headers['cache-control']), (200, 'no-store'))
                self.assertTrue(headers['content-type'].startswith('image/'))
                names = [n for n, data in contents.items() if data == body]
                self.assertTrue(names, 'the backdrop served is none of the files in bg/')
                seen.update(names)
            self.assertGreaterEqual(len(seen), 2)          # a fresh pick per request, not one file
        elif os.path.isfile(os.path.join(ROOT, 'resource', 'assets', 'bg.png')):
            status, headers, body = _http(self.port, '/assets/bg.png')
            self.assertEqual((status, headers['cache-control']), (200, 'no-store'))
            with open(os.path.join(ROOT, 'resource', 'assets', 'bg.png'), 'rb') as f:
                self.assertEqual(body, f.read())
        else:
            self.assertEqual(_http(self.port, '/assets/bg.png')[0], 404)
        self.assertEqual(_http(self.port, '/assets/avatar.png')[0], 200)     # the program icon
        for name in ('mega.png', 'z.png'):                                 # the marks of Mega and Z-Move, as the files hold them
            with open(os.path.join(ROOT, 'resource', 'assets', 'powers', name), 'rb') as f:
                status, headers, body = _http(self.port, '/assets/powers/' + name)
                self.assertEqual((status, headers['content-type'], body), (200, 'image/png', f.read()), name)
        # the stones the Pokémon on the field holds (web/battle.js _power_stone): a picture under powers/mega/ or
        # powers/z/, by the name the clients give the item, as the files hold them
        for part in ('mega/abomasite', 'z/electrium_z'):
            with open(os.path.join(ROOT, 'resource', 'assets', 'powers', *part.split('/')) + '.png', 'rb') as f:
                status, headers, body = _http(self.port, '/assets/powers/' + part + '.png')
                self.assertEqual((status, headers['content-type'], headers['cache-control'], body),
                                 (200, 'image/png', 'public, max-age=86400', f.read()), part)
        for path in ('/assets/pkm/../../main/server.py', '/assets/pkm/..%2f..%2fmain%2fserver.py',
                     '/assets/pkm/..%5c..%5cmain%5cserver.py', '/assets/pkm/nothing.gif', '/assets/pkm/sub/x.gif',
                     '/assets/pkm/back/sub/x.gif', '/assets/nope.png', '/assets/icon/../../x.png',
                     '/assets/pkm/diancie.png', '/assets/icon/nope.gif', '/assets/pkm/../avatar.png',
                     '/assets/avatar.png/x', '/assets/powers/nope.png', '/assets/powers/mega.gif',
                     '/assets/powers/sub/mega.png',
                     # a stone's picture by any other name: one that is not there, a folder that is not a power's, a
                     # capital, a folder under a folder, a way out, a name the clients do not make
                     '/assets/powers/mega/nope.png', '/assets/powers/other/abomasite.png', '/assets/powers/mega/Abomasite.png',
                     '/assets/powers/mega/sub/abomasite.png', '/assets/powers/mega/../mega.png',
                     '/assets/powers/mega/..%2f..%2fmega.png', '/assets/powers/mega/-abomasite.png',
                     '/assets/powers/mega/abomasite.png/x', '/assets/powers/mega/_abomasite.png'):
            status, _, _ = _http(self.port, path)
            self.assertEqual(status, 404, path)
        # the switch icons come out of the zip, as the desktop client unpacks it on its first start
        with zipfile.ZipFile(os.path.join(ROOT, 'resource', 'assets', 'icon.zip')) as archive:
            first = sorted(name for name in archive.namelist()
                           if name.startswith('icon/') and name.endswith('.png'))[0]
            wanted = archive.read(first)
        status, headers, body = _http(self.port, '/assets/' + first)
        self.assertEqual((status, body, headers['content-type']), (200, wanted, 'image/png'))
        # what the server names as a Pokémon's art (the setup dialog's cards and rows) is served:
        # the sprites whatever their names carry, the icons where there is one that is a picture
        for name in ('Landorus-Therian', 'Gastrodon-East', 'Ho-Oh', 'Mr. Mime', 'Farfetch’d', "Oricorio-Pa'u", 'Zygarde-10%'):
            status, headers, data = _http(self.port, '/' + self.web.sprite_url(name))
            self.assertEqual((status, headers['content-type'], len(data) > 100), (200, 'image/gif', True), name)
        for name in ('Landorus-Therian', 'Gastrodon-East', 'Ho-Oh', "Oricorio-Pa'u", 'Zygarde-10%', 'Tapu Lele'):
            status, headers, data = _http(self.port, '/' + self.web.icon_url(name))
            self.assertEqual((status, headers['content-type'], data.startswith(b'\x89PNG')), (200, 'image/png', True), name)

    def test_what_is_served_of_a_sprite_is_always_a_real_gif(self):
        """/assets/pkm never serves a file that is no GIF: where the assets keep a 404 page
        (a stale checkout), the species' sprite is served under the form's name instead."""
        for name, prefix in (('basculin-blue-striped.gif', ('pkm', 'back')),
                             ('basculin.gif', ('pkm', 'back')), ('pichu-spiky-eared.gif', ('pkm',))):
            status, headers, body = _http(self.port, '/assets/' + '/'.join(prefix + (name,)))
            if status != 200:
                continue                              # the checkout holds neither file: the 404 is right
            self.assertEqual(headers['content-type'], 'image/gif', name)
            self.assertIn(body[:6], (b'GIF87a', b'GIF89a'), name)
            try:
                with open(os.path.join(ROOT, 'resource', 'assets', *prefix, name), 'rb') as f:
                    own = f.read()
            except OSError:
                own = b''                             # the checkout holds no file of its own at all
            if own[:6] in (b'GIF87a', b'GIF89a'):
                self.assertEqual(body, own, name)     # its own file, whatever it is, is what is served
            else:                                     # no file, or a 404 page: the species' sprite under the form's name
                stem = name.rpartition('.')[0]
                while '-' in stem:
                    stem = stem.rsplit('-', 1)[0]
                    try:
                        with open(os.path.join(ROOT, 'resource', 'assets', *prefix, stem + '.gif'), 'rb') as f:
                            fallen = f.read()
                    except OSError:
                        continue
                    if fallen[:6] in (b'GIF87a', b'GIF89a'):
                        self.assertEqual(body, fallen, name)
                        break

    def test_an_icon_entry_that_is_no_picture_is_never_served(self):
        """The zip of the assets once kept 404 pages inside (pending issue 98); the address of
        what is not a picture is None, and /assets/icon answers 404 rather than the page."""
        self.assertIsNone(self.web.icon_url('MissingNo.'))       # no icon anywhere: none is named
        status, headers, body = _http(self.port, '/assets/icon/missingno.png')
        self.assertEqual(status, 404)
        self.assertNotEqual(body[:5], b'<html')

    def test_the_tables_the_page_starts_from(self):
        from data.moves import Moves

        from engine.rules.items import MEGA_STONES as mega_stones, Z_CRYSTALS as z_crystals
        from ui.display import Color


        from data.keys import item_to_key


        from data.teams import TIERS, TIER_LABELS

        from session.game import AI_LEVELS
        from ui.dialogs.team_browser import TAGS
        from ui.dialogs.team_selection import AI_LEVEL_LABELS, AI_LEVEL_NAMES, AI_LEVEL_NOTES
        from ui import format as ui_format
        status, headers, body = _http(self.port, '/api/config')
        config = json.loads(body)
        self.assertEqual((status, headers['cache-control']), (200, 'no-cache'))
        self.assertEqual(config, {
            'game': None, 'presets': list_preset_team_ids(),
            'tiers': [{'name': name, 'label': TIER_LABELS[name], 'presets': list_preset_team_ids(name)}
                     for name in TIERS],
            'ai_levels': list(AI_LEVELS),
            'ai_labels': dict(AI_LEVEL_LABELS), 'color': dict(Color), 'names': list(names),
            'assets': os.path.isdir(os.path.join(ROOT, 'resource', 'assets', 'pkm')),
            'max_replay_bytes': MAX_REPLAY_BYTES,
            # what a window that was cleared, or opened and waiting for its first message, says in its turn prompt,
            # by the mode of the window (ui/presenter.py Presenter.prompts: since batch 4h of the refactor the page
            # works no wording out itself -- ``upper_stat`` and ``weather_names`` went with what read them)
            'cleared_prompt': {'offline': {'kind': 'idle', 'text': ''},
                               'online': {'kind': 'waiting', 'text': 'Waiting for a match…'}},
            # the words of the window's own chrome (ui/format.py LABELS)
            'labels': dict(ui_format.LABELS),
            # whether the assets carry battle animations (web/fx.js); what the setup dialog asks besides:
            # the name and the note of each opponent, the tags (#25)
            'ai_names': dict(AI_LEVEL_NAMES), 'ai_notes': dict(AI_LEVEL_NOTES), 'preset_tags': list(TAGS),
            'fx': os.path.isfile(os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')),
            # the stones whose picture the assets carry (resource/assets/powers/mega/ and powers/z/): every Mega
            # Stone of the engine's table, and its Z-Crystals and those of single species
            'power_stones': {'mega': sorted(item_to_key(stone) for stone in mega_stones),
                             'z': sorted(item_to_key(stone) for stone in list(z_crystals) + Z_CRYSTALS_OF_SINGLE_SPECIES)},
            # the games the lobby lists besides the battle (ui/games.py): one row each, and whether its page for
            # a browser is in this checkout
            'games': [{'page': 'pokeshark', 'name': 'PokeShark', 'caption': 'CARD GAME', 'icon': 'cards',
                       'here': SHARK_HERE,
                       'missing': '缺少 PokeShark（games/pokeshark）：git submodule update --init games/pokeshark'}],
        })
        self.assertTrue(config['presets'])
        self.assertTrue(all(config['tiers'][i]['presets'] for i in range(len(TIERS))))
        self.assertEqual([t['label'] for t in config['tiers']], ['OU', 'Ubers', 'UU'])
        status, headers, body = _http(self.port, '/api/moves')
        moves = json.loads(body)
        self.assertEqual((status, headers['content-type'], headers['cache-control']),
                         (200, 'application/json; charset=utf-8', 'no-cache'))
        self.assertEqual(set(moves), set(Moves))
        self.assertEqual(moves['thunderbolt'], {
            'name': 'Thunderbolt', 'type': 'Electric', 'category': 'Special', 'basePower': '90',
            'accuracy': '100', 'desc': Moves['thunderbolt']['desc']})
        self.assertEqual(moves['protect']['accuracy'], 'True')      # str(True), as the tooltip prints it
        self.assertNotIn('desc', moves['hiddenpowerfire'])          # data/moves.py has none for it
        status, headers, packed = _http(self.port, '/api/moves', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((status, headers['content-encoding'], headers['vary']), (200, 'gzip', 'Accept-Encoding'))
        self.assertEqual(json.loads(gzip.decompress(packed).decode('utf-8')), moves)
        self.assertLess(len(packed), len(body) // 5)

    def test_a_team_is_shown_with_the_check_the_dialog_makes_of_it(self):
        """``POST /api/team/preview``: what the setup dialog shows of the team its source points
        at (#25), made as the desktop dialog makes it: the text, the check of it
        (``ui.dialogs.team_preview.check_team``) with each of its six places, and the text view."""
        from ui.dialogs.team_preview import check_team, describe_check, sheet_heads
        text = _preset_text()
        if text is None:
            self.skipTest('no preset team parses')

        def preview(sent):
            status, headers, body = _json_post(self.port, '/api/team/preview', sent)
            return status, headers, json.loads(body)

        with _quiet():                                            # the parser says what it builds
            wanted = check_team(text)
            heads = sheet_heads(text)
            view = describe_check(wanted, [head[1] for head in heads])
        status, headers, shown = preview({'mode': 'text', 'text': text})
        self.assertEqual((status, headers['cache-control'], 'error' in shown), (200, 'no-cache', False))
        self.assertEqual(sorted(shown), ['check', 'text', 'text_view'])
        self.assertEqual(shown['text'], text)
        self.assertEqual(shown['text_view'], view)
        self.assertTrue(shown['text_view'].startswith('解析成功（6 只），已通过合法性检查:'), shown['text_view'])
        self.assertIn('\n1. ', shown['text_view'])
        check = shown['check']
        self.assertEqual(sorted(check), ['built', 'issues', 'reason', 'sets', 'status'])
        self.assertEqual((check['status'], check['built'], check['issues'], check['reason']), ('valid', 6, [], ''))
        self.assertEqual(len(check['sets']), 6)
        self.assertEqual([place['pokemon']['name'] for place in check['sets']], [pokemon.name for pokemon, _ in wanted.sets])
        first = check['sets'][0]['pokemon']
        self.assertEqual(sorted(first), ['ability', 'evs', 'gender', 'item', 'ivs', 'lv', 'mega', 'moves', 'name',
                                         'nature', 'nature_text', 'problems', 'sprite', 'stats', 'types', 'written'])
        pokemon = wanted.sets[0][0]
        self.assertEqual((first['item'], first['ability'], first['nature'], first['types'], first['lv']),
                         (pokemon.item, pokemon.ability, pokemon.nature, list(pokemon.base_attr), pokemon.lv))
        self.assertEqual([move['name'] for move in first['moves']], list(pokemon.moves))
        self.assertEqual(sorted(first['moves'][0]), ['meta', 'name', 'type'])
        self.assertEqual(first['problems'], [])
        self.assertTrue(first['sprite'] is None or first['sprite'].startswith('assets/pkm/'))
        # a preset is read on the server by its number: the same of its text
        tid = list_preset_team_ids()[0]
        status, _, of_preset = preview({'mode': 'preset', 'preset': tid})
        self.assertEqual((status, 'error' in of_preset, of_preset['check']['status']), (200, False, 'valid'))
        self.assertEqual(_preset_text(), of_preset['text'])
        # what the rules do not allow is shown with an issue per Pokémon, placed as the status line names it
        status, _, refused = preview({'mode': 'text', 'text': ILLEGAL_TEAM})
        self.assertEqual((status, refused['check']['status'], refused['check']['built']), (200, 'invalid', 6))
        self.assertEqual([(issue['code'], issue['slot'], issue['where']) for issue in refused['check']['issues']],
                         [('evs', slot, '第 %d 只 · 努力值' % (slot + 1)) for slot in range(6)])
        self.assertEqual([place['pokemon']['problems'] for place in refused['check']['sets']],
                         [[issue['message'] for issue in refused['check']['issues'] if issue['slot'] == slot]
                          for slot in range(6)])
        self.assertTrue(refused['text_view'].startswith('解析成功（6 只），但有不合规则之处:'), refused['text_view'])
        # a set that cannot be read sits in its place, saying why; the places after the last are empty
        status, _, short = preview({'mode': 'text', 'text': ILLEGAL_SET + '\n\n' + ILLEGAL_SET + '\n\nGreninja @ Life Orb\n- Hydro Pump'})
        self.assertEqual((short['check']['status'], short['check']['built']), ('invalid', 2))
        self.assertEqual([place['pokemon']['name'] if place and 'pokemon' in place else None
                          for place in short['check']['sets']],
                         ['Landorus-Therian', 'Landorus-Therian', None, None, None, None])
        self.assertTrue(short['check']['sets'][2]['problem'].startswith('无法解析队伍片段:'), short['check']['sets'][2])
        self.assertEqual(short['check']['sets'][3:], [None, None, None])
        self.assertEqual([issue['where'] for issue in short['check']['issues']], ['第 3 只 · 无法解析', '整支队伍 · 数量'])
        self.assertTrue(short['text_view'].startswith('队伍无法载入（读到 2 只）:'), short['text_view'])
        # nothing to show: said so, and what the page makes of it needs no more
        status, _, nothing = preview({'mode': 'text', 'text': 'this is not a team'})
        self.assertEqual((status, nothing['check']['status'], nothing['check']['built']),
                         (200, 'invalid', 0))
        self.assertEqual([issue['code'] for issue in nothing['check']['issues']], ['parse', 'count'])
        status, _, blank = preview({'mode': 'text', 'text': '  \n '})
        self.assertEqual((status, blank), (200, {'text': '  \n ', 'text_view': '',
                                                 'check': {'status': 'empty', 'built': 0, 'reason': '', 'issues': [], 'sets': []}}))
        with _quiet():                                            # no battle from any of them (team_choice)
            for not_a_team in ({'mode': 'text', 'text': 'this is not a team'}, {'mode': 'text', 'text': ILLEGAL_TEAM},
                               {'mode': 'text', 'text': ILLEGAL_SET}, {'mode': 'preset', 'preset': 987654}):
                self.assertIsNone(team_choice(not_a_team), not_a_team)

    def test_what_the_source_may_ask_for(self):
        """What is not a team the source points at: said in the one key the page looks at."""
        for sent, error in (({'mode': 'random'}, '还没有队伍文本。'),
                            ({'mode': 'text', 'text': 3}, '还没有队伍文本。'),
                            ({'mode': 'text'}, '还没有队伍文本。'),
                            ({'mode': 'preset'}, '没有可用的预置队伍'),
                            ({'mode': 'preset', 'preset': '1'}, '没有可用的预置队伍'),
                            ({'mode': 'preset', 'preset': True}, '没有可用的预置队伍'),
                            ({'mode': 'preset', 'preset': 987654}, '没有可用的预置队伍'),
                            ({'mode': 'text', 'text': 'x' * (MAX_TEAM_TEXT + 1)}, '队伍文本太长')):
            status, _, body = _json_post(self.port, '/api/team/preview', sent)
            answer = json.loads(body)
            self.assertEqual((status, answer), (200, {'error': error}), sent)
        status, _, body = _json_post(self.port, '/api/team/preview', [1, 2])
        self.assertEqual((status, json.loads(body)), (400, {'error': 'the body is not a JSON object'}))
        # the yes or no of before the dialog was rebuilt is gone: the page reads the check itself
        for method in ('POST', 'GET'):
            status, _, body = _http(self.port, '/api/team/check', method, b'{}' if method == 'POST' else None)
            self.assertEqual((status, json.loads(body)), (404, {'error': 'no such endpoint'}), method)

    def test_the_presets_are_listed_for_the_browser(self):
        """``/api/presets``: what the browser of the setup dialog shows of each preset
        (``ui.dialogs.team_browser.load_presets``), by id, with the icon of each of its six species as
        the assets have it.  Read from team/ each time, so that a preset added while the server
        runs is on the list as well."""
        import ui.dialogs.team_browser as browser
        with _quiet():
            presets = browser.load_presets(list_preset_team_ids())
        status, headers, body = _http(self.port, '/api/presets')
        listed = json.loads(body)
        self.assertEqual((status, headers['content-type'], headers['cache-control']),
                         (200, 'application/json; charset=utf-8', 'no-cache'))
        self.assertEqual(list(listed), [str(preset.tid) for preset in presets])     # by id, in the order they are listed
        self.assertGreater(len(listed), 100)
        for preset in presets:
            self.assertEqual(listed[str(preset.tid)], {
                'label': preset.label, 'slug': preset.slug, 'file': preset.file, 'species': list(preset.species),
                'icons': [self.web.icon_url(name) for name in preset.species],
                'tags': list(preset.tags), 'named': sorted(preset.named), 'tier': preset.tier})
        one = listed[str(presets[0].tid)]
        self.assertEqual(len(one['species']), 6)
        self.assertTrue(all(url and url.startswith('assets/icon/') and url.endswith('.png') for url in one['icons']), one)
        status, headers, packed = _http(self.port, '/api/presets', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((status, headers['content-encoding'], headers['vary']), (200, 'gzip', 'Accept-Encoding'))
        self.assertEqual(json.loads(gzip.decompress(packed).decode('utf-8')), listed)
        self.assertLess(len(packed), len(body) // 5)
        # every icon named is served, and is a picture
        icons = set(url for entry in listed.values() for url in entry['icons'] if url)
        self.assertGreater(len(icons), 50)
        for url in sorted(icons):
            status, headers, data = _http(self.port, '/' + url)
            self.assertEqual((status, headers['content-type'], len(data) > 100), (200, 'image/png', True), url)
        # read again when asked again
        with patch.object(web_server, 'load_presets', return_value=presets[:3]) as asked, _quiet():
            self.assertEqual(len(json.loads(_http(self.port, '/api/presets')[2])), 3)
            asked.assert_called_once_with(list_preset_team_ids())

    def test_what_a_request_may_not_be(self):
        for path in ('/api/team/preview', '/api/replay/save'):
            status, _, body = _http(self.port, path, 'POST', b'this is not json')
            self.assertEqual((status, json.loads(body)), (400, {'error': 'the body is not JSON'}), path)
        status, _, body = _http(self.port, '/api/replay/save', 'POST', b'{"snapshots": "no"}')
        self.assertEqual(status, 400)
        self.assertTrue(json.loads(body)['error'].startswith('Invalid replay file'))
        status, _, body = _http(self.port, '/api/nothing', 'POST', b'{}')
        self.assertEqual((status, json.loads(body)), (404, {'error': 'no such endpoint'}))
        # too long a body is refused before it is read
        status, _, _ = _http(self.port, '/api/team/preview', 'POST',
                             headers={'Content-Length': str(MAX_TEAM_TEXT * 4 + 1)})
        self.assertEqual(status, 413)
        status, _, body = _http(self.port, '/api/team/preview', 'POST', headers={'Content-Length': 'abc'})
        self.assertEqual((status, json.loads(body)), (400, {'error': 'bad Content-Length'}))

    def test_who_may_open_a_websocket(self):
        for origin in ('https://evil.example', 'null', 'http://127.0.0.1:%d.example.com' % self.port):
            client = WsClient(self.port, PVE, origin=origin)
            self.assertEqual((client.status, client.body), (403, 'This page is served elsewhere.\n'), origin)
        client = WsClient(self.port, PVE, origin='http://127.0.0.1:%d' % self.port)
        self.assertEqual(client.status, 101)
        self.assertEqual(client.accept, _ws_accept(client.key))
        client.close()
        # without the online mode on this server: said so, and the connection is closed
        client = WsClient(self.port, ONLINE)
        self.assertEqual(client.recv(5), {'kind': 'status', 'text': NO_ONLINE})
        self.assertEqual((client.recv(5), client.close_code), (None, 1000))
        client.drop()

    def test_starting_twice_and_stopping_once(self):
        self.assertEqual(WebServer().url, 'http://%s:%d/' % (web_server.lan_ip(), DEFAULT_WEB_PORT))
        other = WebServer('127.0.0.1', 0, game_host=None)
        other.start()
        port = other.port
        other.start()                                  # already running: nothing changes
        self.assertEqual((other.port, other.running), (port, True))
        self.assertEqual(other.url, 'http://127.0.0.1:%d/' % port)
        self.assertEqual(_http(port, '/')[0], 200)
        # when the server stops, the pages it holds are told to go
        client = WsClient(port, PVE)
        other.stop()
        self.assertEqual((client.recv(5), client.close_code), (None, 1001))
        client.drop()                                  # the server is gone; our socket must not outlive the test
        other.stop()                                   # not running any more: nothing to do
        self.assertFalse(other.running)


class PageViewTests(unittest.TestCase):
    """What the server works out for the window of a page with each message of its seat (``PageView``; batch 4h of
    the refactor): the view model of ``ui/presenter.py`` and the wording of the prompt for the moments at which no
    message comes, as the desktop window works them out for itself (``ui/battle_window.py``).  No socket: the messages
    are handed to it as the channels hand them (``PveChannelTests``, ``GameServerTests`` play real ones)."""

    def setUp(self):
        from tests.test_ui_presenter import _state
        self.state = _state
        self.said = []
        self.view = PageView(False, 'BJK', self.said.append)

    def test_a_message_is_given_its_view_model_and_the_prompts_of_the_moments_between(self):
        from ui.presenter import Presenter
        state = self.state()
        message = self.view.message({'state': state, 'log': 'x', 'action_required': Signal.Move})
        self.assertEqual(sorted(message), ['action_required', 'log', 'prompts', 'state', 'view'])
        self.assertIs(message['state'], state)                     # the page keeps it as the snapshot of its replay
        # what the window is set to is the presenter's, asked for a move, under the seat's own name; and what the
        # prompt says once the page answered, while the round is played, and while a replay of it is shown
        shown = Presenter().feed(state, Signal.Move, me='BJK')
        web_server._asset_urls(shown)      # the page's pictures are the URLs the assets have
        self.assertEqual(message['view'], shown)
        self.assertEqual((message['view']['prompt'], message['prompts']), (
            {'kind': 'action', 'text': 'Choose a move or switch'},
            {'sent': {'kind': 'waiting', 'text': 'Resolving turn…'},
             'replay': {'kind': 'replay', 'text': 'Replay · Round 3'},
             'replay_done': {'kind': 'replay', 'text': 'Replay finished'}}))
        self.view.answered()                                        # the page sent its action
        message = self.view.message({'state': self.state(loser='Raichu'), 'log': 'y', 'action_required': None})
        self.assertEqual((message['view']['prompt'], message['prompts']['sent'], message['view']['flags']), (
            {'kind': 'won', 'text': 'Victory!'}, {'kind': 'won', 'text': 'Victory!'},
            {'started': True, 'over': True, 'loser': 'Raichu', 'aborted': False}))
        self.assertEqual(message['prompts']['replay'], {'kind': 'replay', 'text': 'Replay · Round 3'})

    def test_what_the_page_was_asked_lasts_until_it_answers(self):
        """A message says what the page is asked only when it asks: one that asks nothing leaves the question open
        (PR #92), and the page's answer closes it (``LocalBattle``, ``OnlineLink`` call ``answered``)."""
        first = self.view.message({'state': self.state(), 'log': '', 'action_required': Signal.Switch})
        second = self.view.message({'state': dict(self.state(), round=4), 'log': '', 'action_required': None})
        self.assertEqual(([slot['enabled'] for slot in first['view']['switch']], first['view']['prompt']), (
            [False, True, True, True, True, True], {'kind': 'action', 'text': 'Choose a Pokémon to send out'}))
        self.assertEqual(second['view']['prompt'], {'kind': 'action', 'text': 'Choose a Pokémon to send out'})
        self.assertEqual(second['prompts']['sent'], {'kind': 'waiting', 'text': 'Resolving turn…'})
        self.view.answered()
        third = self.view.message({'state': dict(self.state(), round=5), 'log': '', 'action_required': None})
        self.assertEqual(([slot['enabled'] for slot in third['view']['switch']], third['view']['prompt']), (
            [False] * 6, {'kind': 'waiting', 'text': 'Resolving turn…'}))

    def test_another_battle_begins_with_nothing_remembered_and_nothing_asked(self):
        self.view.message({'state': self.state(), 'log': '', 'action_required': Signal.Switch})   # asked, never answered
        self.view.message({'state': self.state(loser='Raichu'), 'log': 'y', 'action_required': None})
        self.view.reset()                                           # the window's ``flush_ui``: a rematch, a login
        message = self.view.message({'state': self.state(), 'log': '', 'action_required': None})
        self.assertEqual(message['view']['flags'], {'started': True, 'over': False, 'loser': None, 'aborted': False})
        self.assertEqual([move['enabled'] for move in message['view']['moves']], [None] * 4)    # nothing is lit
        self.assertEqual(message['view']['prompt'], {'kind': 'waiting', 'text': 'Resolving turn…'})
        # the presenter's memory went with it: both Pokémon are ones that just came in (the message before the
        # reset said of the same two that they were the ones already on the field)
        self.assertEqual((message['view']['my']['changed'], message['view']['foe']['changed']), (True, True))

    def test_online_the_seat_s_own_name_says_who_lost(self):
        lost = {'kind': 'lost', 'text': 'You lost the battle'}
        won = {'kind': 'won', 'text': 'Victory!'}
        for me, loser, prompt in (('alice', 'alice', lost), ('alice', 'bob', won), ('BJK', 'alice', won)):
            message = PageView(True, me).message({'state': self.state(loser=loser), 'log': '', 'action_required': None})
            self.assertEqual((message['view']['prompt'], message['view']['flags']['loser'], message['prompts']['sent']),
                             (prompt, loser, prompt), (me, loser))

    def test_a_beat_brings_the_view_models_of_the_points_at_which_the_window_is_set(self):
        """A message that is a beat (a page that animates the battle) comes with ``cues``: one entry for each cue of
        the beat's plan (``ui/fx_plan.plan``), the view model of the state the window is set to at that cue where it
        sets one and None elsewhere -- the HP the beat tells of there, and what was on the field before."""
        from ui import fx_plan
        beat = {'v': 1, 'kind': 'move', 'parts': [
            {'lines': [['log', 'Round 3']]},
            {'kind': 'move', 'clip': 'move:earthquake', 'user': ['foe', 0], 'target': ['my', 0], 'move': 'earthquake',
             'start': [['log', 'Theirs used Earthquake!']],
             'hit': [['log', '(Mine lost 50% of its health!)'], ['hp', 'my', 0, -50.0]], 'end': []}]}
        state = self.state()
        state['my_team']['pkms'][0]['hp_perc'] = 0.5
        message = self.view.message({'state': state, 'log': 'the beat', 'action_required': None, 'beat': beat})
        self.assertEqual(sorted(message), ['action_required', 'beat', 'cues', 'log', 'prompts', 'state', 'view'])
        cues = message['cues']
        self.assertEqual(len(cues), len(fx_plan.plan(beat, None, 1)['cues']))
        self.assertEqual([k for k, at in enumerate(cues) if at is not None], [2])      # the cue at which the move lands
        at = cues[2]
        self.assertEqual((at['round'], at['prompt'], at['my']['hp'], at['my']['fainted'], at['my']['changed'],
                          [move['enabled'] for move in at['moves']]),
                         (3, {'kind': 'waiting', 'text': 'Resolving turn…'}, 0.5, False, True, [None] * 4))
        self.assertEqual((message['view']['my']['hp'], message['view']['prompt']), (
            0.5, {'kind': 'waiting', 'text': 'Resolving turn…'}))
        self.assertEqual(state['my_team']['pkms'][0]['hp_perc'], 0.5)                       # the state is not touched
        # the states along the beat are fed to a copy of the presenter: the page's own remembers the message before,
        # not the beat's last cue -- this first message still says that its Pokémon came in
        self.assertIs(message['view']['my']['changed'], True)
        # without a beat there are no cues: the key is not there
        self.assertNotIn('cues', self.view.message({'state': self.state(), 'log': '', 'action_required': None}))

    def test_a_state_no_window_can_read_is_sent_as_it_was_and_said_in_the_log(self):
        """A state that is no state of this engine (the stand-ins of the game server send such): the page is sent the
        message as it was sent before the batch, without a view model, and the server's log says why -- the battle
        goes on.  With a beat the beat stays: the page keeps it as the snapshot of its replay."""
        state = {'round': 1}
        message = self.view.message({'state': state, 'log': 'z', 'action_required': None})
        self.assertEqual(message, {'state': state, 'log': 'z', 'action_required': None})
        message = self.view.message({'state': state, 'log': 'z', 'action_required': None, 'beat': {'parts': []}})
        self.assertEqual(sorted(message), ['action_required', 'beat', 'log', 'state'])
        self.assertEqual(self.said, ["the view of a message for the page could not be worked out: KeyError('my_team')"] * 2)


class ReplayEndpointTests(unittest.TestCase):

    @staticmethod
    def _snapshots(count, **more):
        """``count`` snapshots of a replay over states a window can show (the shape of ``Game.get_state``)."""
        from tests.test_ui_presenter import _state
        return [dict({'state': dict(_state(loser=None), round=n), 'action_required': None, 'log': 'line %d\n' % n}, **more)
                for n in range(count)]

    def test_a_replay_saved_while_the_page_animated_keeps_its_beats(self):
        """A page that animates the battle keeps the beat of a message with its snapshot (``web/battle.js``).
        A replay like that, saved here and opened again, comes back as it was -- the page plays its beats
        again (``web/fx.js``) --, as a replay of the desktop client's, which carries none, does.  With the
        snapshots come what the window is set to for each and, of a beat, the points at which it is set
        (``views``, ``prompts``, ``cues``: batch 4h of the refactor)."""
        from ui import fx_plan
        root = tempfile.mkdtemp()
        web = WebServer('127.0.0.1', 0, game_host=None, project_root=root)
        web.start()
        try:
            beat = {'v': 1, 'kind': 'move', 'parts': [
                {'kind': 'move', 'clip': 'move:earthquake', 'user': ['foe', 0], 'target': ['my', 2], 'move': 'earthquake',
                 'start': [['log', "Bob's Garchomp used Earthquake!"]],
                 'hit': [['log', "(Alice's Talonflame lost 50.0% of its health!)"], ['hp', 'my', 2, -50.0]], 'end': []},
                {'kind': 'other', 'clip': None, 'user': None, 'target': None, 'start': [], 'hit': [], 'end': []},
                {'lines': [['log', 'Round 3']]}]}
            replay = self._snapshots(40, beat=beat)
            status, _, body = _json_post(web.port, '/api/replay/save', {'snapshots': replay})
            self.assertEqual(status, 200, body)
            with open(json.loads(body)['path'], 'rb') as f:
                written = f.read()
            status, _, body = _http(web.port, '/api/replay/open', 'POST', written)
            opened = json.loads(body)
            self.assertEqual(status, 200, body)
            self.assertEqual(opened.pop('snapshots'), replay)
            self.assertEqual(sorted(opened), ['cues', 'prompts', 'views'])
            self.assertEqual([len(opened[key]) for key in ('views', 'prompts', 'cues')], [40, 40, 40])
            # a window of the lobby's row of the replay: the inputs locked, the prompt the replay's; asked for nothing
            self.assertEqual([(view['round'], view['prompt'], view['buttons'], view['flags']) for view in opened['views'][:2]],
                             [(0, {'kind': 'replay', 'text': 'Replay · Round 0'}, None, opened['views'][0]['flags']),
                              (1, {'kind': 'replay', 'text': 'Replay · Round 1'}, None, opened['views'][0]['flags'])])
            self.assertEqual(opened['views'][0]['flags'], {'started': False, 'over': False, 'loser': None, 'aborted': False})
            self.assertEqual(opened['prompts'][0], {
                'sent': {'kind': 'idle', 'text': ''}, 'replay': {'kind': 'replay', 'text': 'Replay · Round 0'},
                'replay_done': {'kind': 'replay', 'text': 'Replay finished'}})
            # the cues of each beat: one entry for each cue of the beat's plan, a view model where the beat sets the
            # window (as the move lands) and None elsewhere
            cues_of_the_plan = len(fx_plan.plan(beat, None, 1)['cues'])
            self.assertEqual([(len(cues), [k for k, at in enumerate(cues) if at is not None]) for cues in opened['cues']],
                             [(cues_of_the_plan, [1])] * 40)
            at = opened['cues'][0][1]
            self.assertEqual((at['round'], at['prompt'], at['buttons'], at['my']['field']), (
                0, {'kind': 'replay', 'text': 'Replay · Round 0'}, None, [0, 'Pikachu']))
        finally:
            web.stop()

    def test_a_replay_round_trip_and_what_is_refused(self):
        """``/api/replay/save`` writes the file of a replay as ``session/replay.py`` writes it (since stage 4, batch 4i
        of the refactor: JSON lines gzipped, ``.pbr.gz``, a header with the seat's name -- a pickle until then);
        ``/api/replay/open`` reads one: saved here, or converted from the old format by the script.  What cannot be
        read or saved is refused with the reason."""
        root = tempfile.mkdtemp()
        web = WebServer('127.0.0.1', 0, game_host=None, project_root=root)
        web.start()
        try:
            saved_replays = os.path.join(root, 'replays')
            replayed = [dict(snapshot, action_required=1) for snapshot in self._snapshots(40)]
            status, _, body = _json_post(web.port, '/api/replay/save', {'snapshots': replayed, 'seat': 'BJK'})
            self.assertEqual((status, sorted(json.loads(body))), (200, ['path']), body)
            path = json.loads(body)['path']
            self.assertEqual(os.path.dirname(path), saved_replays)
            self.assertRegex(os.path.basename(path), r'^battle_\d{8}_\d{6}_\d{6}\.pbr\.gz$')   # as the desktop client
            with open(path, 'rb') as f:
                written = f.read()
            header, saved = pbr.loads(written)                  # what the desktop client reads (session/replay.py)
            self.assertEqual((pbr.is_gzipped(written), saved, header['format'], header['version'], header['seat'],
                              header['messages']), (True, replayed, 'pbe-replay', 1, 'BJK', 40))
            # the seat's name is the header's; nothing, or what is no name, is no seat
            for given, said in (({'seat': 'BJK'}, 'BJK'), ({'seat': ''}, None), ({'seat': None}, None), ({'seat': 7}, None),
                                ({'seat': ['x']}, None), ({}, None)):
                status, _, body = _json_post(web.port, '/api/replay/save', dict({'snapshots': self._snapshots(1)}, **given))
                with open(json.loads(body)['path'], 'rb') as f:
                    self.assertEqual((status, pbr.loads(f.read())[0]['seat']), (200, said), given)
            invalid = 'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).'
            for name, given in (('no snapshots', {}), ('a number', {'snapshots': 7}), ('no state', {'snapshots': [{'log': ''}]}),
                                ('nothing', {'snapshots': []})):
                status, _, body = _json_post(web.port, '/api/replay/save', given)
                self.assertEqual((status, json.loads(body)['error']), (400, invalid), name)
            # a state that holds a NaN is not saved either since the batch: the reason is said, and nothing is left behind
            before = sorted(os.listdir(saved_replays))
            status, _, body = _http(web.port, '/api/replay/save', 'POST',         # JSON's own writers let a NaN by
                                    b'{"snapshots": [{"state": {"hp": NaN}}], "seat": "BJK"}',
                                    {'Content-Type': 'application/json'})
            self.assertEqual((status, json.loads(body)['error']), (400, 'Could not save replay:\nthe replay holds a number '
                             'that is not a number (NaN or an infinity): it cannot be saved (Out of range float values '
                             'are not JSON compliant: nan)'))
            self.assertEqual(sorted(os.listdir(saved_replays)), before)
            status, _, body = _http(web.port, '/api/replay/open', 'POST', written)
            opened = json.loads(body)
            self.assertEqual(status, 200, body)
            self.assertEqual(opened.pop('snapshots'), replayed)
            self.assertEqual([(view['round'], view['prompt']) for view in opened['views'][:2]], [
                (0, {'kind': 'replay', 'text': 'Replay · Round 0'}), (1, {'kind': 'replay', 'text': 'Replay · Round 1'})])
            self.assertEqual(len(opened['views']), 40)
            # a file opened is shown by a window of replays only: nothing is lit in it, though every snapshot asked
            # for a move (a window that shows battles too lights what a snapshot asks for: the test of /api/replay/views)
            self.assertEqual((opened['views'][0]['buttons'], [move['enabled'] for move in opened['views'][0]['moves']],
                              [slot['enabled'] for slot in opened['views'][0]['switch']]), (None, [False] * 4, [False] * 6))
            status, _, body = _http(web.port, '/api/replay/open', 'POST', pbr.dumps(replayed, 'BJK', None))
            self.assertEqual((status, json.loads(body)['snapshots']), (200, replayed))            # plain, not gzipped
            # a file of the desktop client's, converted from the old format by tools/convert_replay.py (165 messages of
            # a real battle, 119 with a beat), opens as any other
            with open(NEW_REPLAY, 'rb') as f:
                status, _, body = _http(web.port, '/api/replay/open', 'POST', f.read())
            opened = json.loads(body)
            self.assertEqual((status, [len(opened[key]) for key in ('snapshots', 'views', 'prompts', 'cues')],
                              sum(1 for snapshot in opened['snapshots'] if snapshot.get('beat')),
                              sum(1 for cues in opened['cues'] if cues)), (200, [165] * 4, 119, 119))
            head, one = pbr.dumps(self._snapshots(1), 'BJK', None).split(b'\n')[:2]
            says_two = json.dumps(dict(json.loads(head), messages=2), separators=(',', ':')).encode('utf-8') + b'\n' + one
            with open(OLD_REPLAY, 'rb') as f:
                old_format = f.read()
            refused = [
                ('empty', b'', 'Could not read file:\nthe file is empty: it holds no replay'),
                ('no text of any replay', b'(((', 'Could not read file:\nthis is no replay of this format: its first '
                                                 'line is not whole JSON ('),
                ('a number', b'7', 'Could not read file:\nthe first line is not the header of a replay (no "format")'),
                ('another format', b'{"format": "x", "version": 1}',
                 "Could not read file:\nthe file is of the format 'x', not 'pbe-replay'"),
                ('version 2', b'{"format": "pbe-replay", "version": 2}',
                 'Could not read file:\nthis program reads version 1 of the replay format; the file has 2'),
                ('the header alone', head, 'Could not read file:\nthe replay holds no message'),
                ('a line with no state', head + b'\n{"log": ""}',
                 'Could not read file:\nline 2 is no message of a seat (it has no state)'),
                ('says two, holds one', says_two,
                 'Could not read file:\nthe file holds 1 messages; its header says 2'),
                ('cut', pbr.dumps(self._snapshots(40))[:-30],
                 'Could not read file:\nline 41 is not whole JSON (Unterminated string'),
                ('not UTF-8', b'\xff\xfe', "Could not read file:\nthe file is not text in the UTF-8 encoding ("),
                ('NaN in a line', head + b'\n{"state": {"hp": NaN}}',
                 'Could not read file:\nline 2 is not whole JSON (NaN has no place in a replay)'),
                # a file of the old format (a pickle) is not opened since batch 4i: the page says to convert it
                ('the old format', old_format, 'Could not read file:\n' + pbr.OLD_FORMAT),
                # a snapshot whose state no window can read (since batch 4h the server works out what the
                # window shows of each snapshot, and cannot of this one; the page used to stop on it while
                # playing, in the browser)
                ('a state no window can read', pbr.dumps([{'state': {'round': 1}, 'action_required': 2, 'log': ''}]),
                 "Could not read file:\n'my_team'")]
            for name, data, error in refused:
                status, _, body = _http(web.port, '/api/replay/open', 'POST', data)
                self.assertEqual((status, json.loads(body)['error'].startswith(error)), (400, True), (name, body))
            # a bound on what a page sends: the values of what it opens are counted (written out, a value that is met
            # twice is there twice)
            with patch.object(web_server, 'MAX_REPLAY_NODES', 3000):
                status, _, body = _http(web.port, '/api/replay/open', 'POST',
                                        pbr.dumps([{'state': {'x': list(range(3000))}}]))
            self.assertTrue((status == 400 and json.loads(body)['error'].startswith(
                'Could not read file:\nthe replay holds more than 3000 values')), body)
            self.assertEqual(len(os.listdir(saved_replays)), 7)        # what was saved, and nothing else
        finally:
            web.stop()

    def test_the_views_of_a_replay_the_page_kept_itself(self):
        """``POST /api/replay/views``: what the window is set to when the page replays the snapshots it kept of its
        own battle (its Replay button; batch 4h of the refactor) -- the snapshots as the page kept them, the mode of
        the window (online or against the computer) and whether it shows replays only; nothing is kept.  A snapshot
        whose state no window can read is refused with the reason."""
        root = tempfile.mkdtemp()
        web = WebServer('127.0.0.1', 0, game_host=None, project_root=root)
        web.start()
        try:
            snapshots = self._snapshots(3)
            status, _, body = _json_post(web.port, '/api/replay/views', {'snapshots': snapshots, 'online': False,
                                                                        'replay_only': True})
            shown = json.loads(body)
            self.assertEqual(status, 200, body)
            self.assertEqual(sorted(shown), ['cues', 'prompts', 'views'])
            self.assertEqual([(view['round'], view['prompt'], view['buttons']) for view in shown['views']], [
                (n, {'kind': 'replay', 'text': 'Replay · Round %d' % n}, None) for n in range(3)])
            self.assertEqual(shown['prompts'][0], {
                'sent': {'kind': 'idle', 'text': ''}, 'replay': {'kind': 'replay', 'text': 'Replay · Round 0'},
                'replay_done': {'kind': 'replay', 'text': 'Replay finished'}})
            self.assertEqual(shown['cues'], [None] * 3)                # no snapshot carries a beat
            self.assertEqual(os.listdir(root), [])                     # nothing was kept
            # the window's mode and kind are those of the view models: a window that shows battles too lights what
            # the snapshots ask for (the page keeps its inputs locked over them), one of replays only lights nothing;
            # one online waits for a match
            asked = [dict(snapshot, action_required=(Signal.Move if n == 0 else None)) for n, snapshot in enumerate(snapshots)]

            def of(**more):
                status, _, body = _json_post(web.port, '/api/replay/views', dict({'snapshots': asked}, **more))
                self.assertEqual(status, 200, body)
                return json.loads(body)
            replays_only, battles, online = of(replay_only=True), of(), of(online=True)
            def lit(shown_):                  # of each view: the switch slots and the moves, enabled
                return [([slot['enabled'] for slot in view['switch']], [m['enabled'] for m in view['moves']])
                        for view in shown_['views']]
            self.assertEqual(lit(replays_only), [([False] * 6, [False] * 4)] * 3)
            self.assertEqual(lit(battles), [([False, True, True, True, True, True], [True] * 4)] * 3)
            self.assertEqual([prompt['sent'] for prompt in battles['prompts']], [{'kind': 'idle', 'text': ''}] * 3)
            self.assertEqual([prompt['sent'] for prompt in online['prompts']],
                             [{'kind': 'waiting', 'text': 'Waiting for a match…'}] * 3)
            invalid = 'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).'
            refused = [({}, invalid), ([1], 'the body is not a JSON object'), ('x', 'the body is not a JSON object'),
                       ({'snapshots': [{'state': 1}]}, "Could not read the replay:\n'int' object is not subscriptable"),
                       ({'snapshots': [{'state': {'round': 1}}]}, "Could not read the replay:\n'my_team'")]
            for body, error in refused:
                status, _, said = _json_post(web.port, '/api/replay/views', body)
                self.assertEqual((status, json.loads(said)['error'].startswith(error)), (400, True), (body, said))
        finally:
            web.stop()


@unittest.skipIf(_loadable_preset() is None, 'no preset team parses')
class ArtAddressTests(unittest.TestCase):
    """Where the server says the art of a Pokémon is (``sprite_url``, ``icon_url``): found under
    the assets as the desktop dialog finds it (``ui.dialogs.team_art.sprite_path`` and ``mini_icon``),
    so that the page asks for no file that is not there."""

    def setUp(self):
        if not os.path.isdir(os.path.join(ROOT, 'resource', 'assets', 'pkm')):
            self.skipTest('resource/assets is not checked out')
        self.web = WebServer('127.0.0.1', 0, game_host=None)    # never started: these ask for no socket

    def test_a_form_without_art_of_its_own_gets_that_of_its_species(self):
        self.assertEqual(self.web.sprite_url('Landorus-Therian'), 'assets/pkm/landorus-therian.gif')
        self.assertEqual(self.web.icon_url('Landorus-Therian'), 'assets/icon/landorustherian.png')
        self.assertEqual(self.web.sprite_url('Gastrodon-East'), 'assets/pkm/gastrodon.gif')      # no sprite of its own
        self.assertEqual(self.web.icon_url('Gastrodon-East'), 'assets/icon/gastrodon.png')       # no icon of its own
        self.assertEqual(self.web.sprite_url('Ho-Oh'), 'assets/pkm/ho-oh.gif')                   # as the engine names it
        self.assertEqual(self.web.icon_url('Ho-Oh'), 'assets/icon/hooh.png')

    def test_what_is_not_there_is_none_and_what_is_there_is_written_as_a_page_may_ask(self):
        for name in ('Not a Pokemon', 'Nothing-Much', 'Nothing-Much-Still'):   # a form of a species that is not: none either
            self.assertIsNone(self.web.sprite_url(name), name)
            self.assertIsNone(self.web.icon_url(name), name)
        # the names carry dots, apostrophes and a percent sign: written as a page may ask for them
        self.assertEqual(self.web.sprite_url('Farfetch’d'), 'assets/pkm/farfetch%E2%80%99d.gif')
        self.assertEqual(self.web.sprite_url("Oricorio-Pa'u"), 'assets/pkm/oricorio-pa%27u.gif')
        self.assertEqual(self.web.sprite_url('Zygarde-10%'), 'assets/pkm/zygarde-10%25.gif')
        self.assertEqual(self.web.sprite_url('Mr. Mime'), 'assets/pkm/mr.-mime.gif')
        # an icon that is not a picture (icon.zip holds a few files that are not PNGs) is none, as
        # the desktop shows none; a form then gets its species'
        self.assertIsNone(self.web.icon_url('Farfetch’d'))
        self.assertEqual(self.web.icon_url("Oricorio-Pa'u"), 'assets/icon/oricorio.png')
        self.assertEqual(self.web.icon_url('Zygarde-10%'), 'assets/icon/zygarde.png')
        # a form without an icon of its own gets its species' (pending issue 100); an entry that
        # is not a picture counts as missing, for the form and for the species (pending issue 98)
        self.assertEqual(self.web.icon_url('Gastrodon-East'), 'assets/icon/gastrodon.png')
        self.assertIsNone(self.web.icon_url('Mr. Mime'))       # mrmime.png is a 404 page in the zip
        self.assertIsNone(self.web.icon_url('Mime Jr.'))

    def test_a_form_walks_back_one_hyphen_segment_at_a_time(self):
        """A form without art of its own gets its species' -- one hyphen segment less at a time
        (Necrozma-Dawn-Wings: Necrozma-Dawn, then Necrozma), and a file that holds no GIF counts
        as missing (the assets once kept 404 pages, pending issues 18 and 98).  Stood in by a
        stubbed ``_sprite_is_gif``, so the assets' own state does not matter."""
        import app.web_server as W
        gifs = {'pichu.gif', 'pikachu.gif'}
        with patch.object(W, '_sprite_is_gif', lambda prefix, name: name in gifs):
            self.assertEqual(W._sprite_file_of('Pichu-Spiky-eared'), 'pichu.gif')     # two segments less
            self.assertEqual(W._sprite_file_of('Pikachu-Rock-Star'), 'pikachu.gif')   # its own is not a GIF
            self.assertIsNone(W._sprite_file_of('Nothing-Much-Still'))
        with patch.object(W, '_icon_is_picture', lambda key: key in ('pikachu', 'toxtricitylowkey')):
            self.assertEqual(W._icon_file_of('Pikachu-Rock-Star'), 'pikachu.png')     # two segments less
            self.assertEqual(W._icon_file_of('Toxtricity-Low-Key-Gmax'), 'toxtricitylowkey.png')
            self.assertIsNone(W._icon_file_of('Nothing-Much-Still'))

    def test_it_is_what_the_desktop_dialog_shows(self):
        try:
            import ui.dialogs.team_art as team_art
        except ImportError:
            self.skipTest('PyQt5 is not installed')
        _Qt.get()
        from urllib.parse import quote
        names = ('Landorus-Therian', 'Gastrodon-East', 'Ho-Oh', 'Mr. Mime', 'Farfetch’d', "Oricorio-Pa'u", 'Zygarde-10%',
                 'Mawile-Mega', 'Mewtwo-Mega', 'Necrozma-Dusk-Mane', 'Kommo-o', 'Tapu Lele', 'Not a Pokemon',
                 'Nothing-Much', "Farfetch'd")                  # the last: not how the engine writes it
        for name in names:
            path = team_art.sprite_path(name)
            self.assertEqual(self.web.sprite_url(name),
                             'assets/pkm/' + quote(os.path.basename(path)) if path is not None else None, name)
            self.assertEqual(self.web.icon_url(name) is None, team_art.mini_icon(name) is None, name)


class PveChannelTests(unittest.TestCase):
    """``/ws/pve``: the page's battles against the computer, with the real engine."""

    @classmethod
    def setUpClass(cls):
        cls.here = os.getcwd()
        cls.tmp = tempfile.mkdtemp()                 # whatever the engine writes goes here

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls.here)

    def setUp(self):
        os.chdir(PveChannelTests.tmp)
        self.battles = []
        real_battle, real_game = web_server.LocalBattle, Game

        def remember(web, ws):                       # the battles the server opens, to look inside
            battle = real_battle(web, ws)
            self.battles.append(battle)
            return battle

        def quick_game(*args, **kwargs):
            game = real_game(*args, **kwargs)
            game.log.set_latency(0)                  # the window paces its lines; a test need not
            return game

        self.patchers = [patch.object(web_server, 'LocalBattle', remember),
                         patch.object(web_server, 'Game', quick_game)]
        for patcher in self.patchers:
            patcher.start()
        self.web = WebServer('127.0.0.1', 0, game_host=None)
        self.web.start()
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.drop()
        for battle in self.battles:
            battle.close()
        self.web.stop()
        for patcher in self.patchers:
            patcher.stop()

    def page(self):
        client = WsClient(self.web.port, PVE)
        self.clients.append(client)
        return client

    def _start(self, client, **more):
        client.send(dict({'kind': 'start', 'team': _loadable_preset(), 'ai_level': 'random'}, **more))

    def _lead(self, client):
        """The message that asks the page for its lead: a battle's first question (the
        line that opens the battle comes before it)."""
        _, message = _wait_for([client], lambda m: m.get('action_required') == Signal.Switch, 30)
        self.assertIsNotNone(message, 'the lead was never asked for')
        self.assertEqual(message['state']['round'], 0)
        return message

    def _played(self, client, asked=None, timeout=180):
        """Play on until the battle is over (or ``asked`` questions were answered): the messages."""
        got = []
        end = time.time() + timeout
        while time.time() < end:
            message = client.recv(10)
            self.assertIsNotNone(message, 'the server fell silent after %d messages' % len(got))
            self.assertEqual(message['kind'], 'game', message)
            got.append(message)
            if message['action_required'] == Signal.End:
                return got
            if message['action_required'] in ASK:
                if asked is not None and asked <= 0:
                    return got
                client.send(_pick(message['state'], message['action_required']))
                if asked is not None:
                    asked -= 1
        self.fail('the battle did not get to an end in time')

    def test_a_battle_against_the_computer_to_its_end_and_a_rematch(self):
        client = self.page()
        self._start(client)
        started = time.time()
        with _quiet():
            opened = client.recv(20)
            got = self._played(client)
        self.assertLess(time.time() - started, 60)                    # at full speed, a minute is plenty
        self.assertEqual((opened['kind'], opened['log'], opened['action_required']),
                         ('game', OPENING, None))                      # the battle opens with a line
        lead = next(m for m in got if m['action_required'] == Signal.Switch)
        self.assertEqual((lead['state']['round'], lead['log']), (0, ''))   # the lead is asked for first
        final = got[-1]
        self.assertEqual(final['action_required'], Signal.End)
        self.assertIn(final['state']['loser'], names)                  # a seat has lost
        self.assertGreater(final['state']['round'], 3)
        self.assertTrue(any(message['log'] for message in got))        # the lines of the battle
        self.assertEqual(len(self.battles), 1)
        battle = self.battles[0]
        self.assertTrue(battle.game.end)
        self.assertTrue(_until(lambda: not battle.game.session.running, 10))   # told the page, then wound up
        # Rematch plays the same seats again, as the window's Rematch does
        old = battle.game
        self._start(client, rematch=True)
        with _quiet():
            reopened = client.recv(20)             # the line that opens it (the window says "New battle started." itself)
            again = self._lead(client)
            client.send(_pick(again['state'], again['action_required']))
            rest = self._played(client, asked=2)
        self.assertIsNot(battle.game, old)
        self.assertTrue(old.end)
        self.assertEqual([p['name'] for p in again['state']['my_team']['pkms']],
                         [p['name'] for p in lead['state']['my_team']['pkms']])
        self.assertEqual(self.web.pve_open, 1)
        # Since batch 4h of the refactor every message carries what the window shows of it (``PageView``): a
        # PageView of this test, fed the messages in their order and told of each answer as the page gave it, is told
        # the same of every one -- of the battle and of its rematch, which begins with nothing remembered and
        # nothing asked; nothing of the battle was a state the window could not read
        logs = []
        twin = PageView(False, names[1], logs.append)

        def same(message):
            mine = json.loads(json.dumps(twin.message(message)))
            self.assertEqual((mine['view'], mine['prompts']), (message['view'], message['prompts']), message['log'][-60:])
            self.assertEqual(sorted(message), ['action_required', 'kind', 'log', 'prompts', 'state', 'view'])
            if message['action_required'] in ASK:
                twin.answered()
        for message in [opened] + got:
            same(message)
        twin.reset()
        self.assertEqual(reopened['log'], OPENING)
        for message in [reopened, again] + rest:
            same(message)
        self.assertEqual(logs, [])
        # asked for its lead, the page may send out any one, and once it answered it waits; the last message says how
        # the battle ended, under the seat's own name
        i_lost = final['state']['loser'] == names[1]
        ended = {'kind': 'lost', 'text': 'You lost the battle'} if i_lost else {'kind': 'won', 'text': 'Victory!'}
        self.assertEqual((lead['view']['prompt'], [slot['enabled'] for slot in lead['view']['switch']], lead['prompts']['sent']), (
            {'kind': 'action', 'text': 'Choose a Pokémon to send out'}, [True] * 6,
            {'kind': 'waiting', 'text': 'Resolving turn…'}))
        self.assertEqual((final['view']['prompt'], final['prompts']['sent'], final['view']['buttons']), (
            ended, ended, {'rematch': True, 'replay': True, 'surrender': False}))
        client.close()
        # stopped with the page: its place is given back by the thread that served it, once the
        # battle is wound up (so a moment after that on a busy machine)
        self.assertTrue(_until(lambda: self.web.pve_open == 0, 20))
        self.assertIsNone(battle.game)

    def test_the_battle_is_of_the_tier_the_dialog_chose(self):
        """``Game.give_tier``: both teams come from the tier chosen, or from that of a preset named."""
        import ai.players as player_mod
        import ui.ui_player as ui_player_mod
        client = self.page()
        with _quiet(), patch.object(player_mod, 'read_team', wraps=player_mod.read_team) as computer_draw, \
                patch.object(ui_player_mod, 'read_team', wraps=ui_player_mod.read_team) as page_draw:
            client.send({'kind': 'start', 'team': {'mode': 'random', 'tier': 'uu'}, 'ai_level': 'random'})
            self._lead(client)
        game = self.battles[-1].game
        self.assertEqual((game.match_tier, [player.team_tier for player in game.players]), ('uu', ['uu', 'uu']))
        self.assertEqual([call[1].get('tier') for call in computer_draw.call_args_list], ['uu'])
        self.assertEqual([call[1].get('tier') for call in page_draw.call_args_list], ['uu'])
        client.close()                                            # its battle stops with the page
        ou = _loadable_preset('ou')
        client = self.page()
        # a preset names the tier of the game, whatever the combo said (as in the client): the
        # page plays that team, the computer's is drawn from the preset's tier
        with _quiet(), patch.object(player_mod, 'read_team', wraps=player_mod.read_team) as computer_draw:
            client.send({'kind': 'start', 'team': dict(ou, tier='uu'), 'ai_level': 'random'})
            self._lead(client)
        game = self.battles[-1].game
        self.assertEqual((game.match_tier, game.players[1]._team_preset_id), ('ou', ou['preset_id']))
        self.assertEqual([call[1].get('tier') for call in computer_draw.call_args_list], ['ou'])

    def test_the_random_team_the_dialog_drew_is_the_team_played(self):
        """A random team drawn in the dialog is drawn by the page and shown (#25): the battle on
        this machine plays that one when the game is of its tier (myPlayer.apply_team_choice), as
        the desktop does; in another tier the page's is drawn there, as the computer's is."""
        ou = _loadable_preset('ou')
        client = self.page()
        client.send({'kind': 'start', 'team': {'mode': 'random', 'preset_id': ou['preset_id'], 'tier': 'ou'},
                     'ai_level': 'random'})
        with _quiet():
            lead = self._lead(client)
        mine = [pokemon['name'] for pokemon in lead['state']['my_team']['pkms']]
        with _quiet():
            wanted = [pokemon.name for pokemon in parse_team_sheet(_preset_text('ou'))]
        self.assertEqual(mine, wanted)
        self.assertEqual(self.battles[-1].game.players[1]._team_drawn_id, ou['preset_id'])
        client.close()                                            # its battle stops with the page
        client = self.page()
        client.send({'kind': 'start', 'team': {'mode': 'random', 'preset_id': ou['preset_id'], 'tier': 'uu'},
                     'ai_level': 'random'})
        with _quiet():
            lead = self._lead(client)
        game = self.battles[-1].game
        self.assertEqual(game.match_tier, 'uu')
        self.assertEqual([player.team_tier for player in game.players], ['uu', 'uu'])
        self.assertNotEqual([pokemon['name'] for pokemon in lead['state']['my_team']['pkms']], wanted)
        client.close()

    def test_giving_up_and_a_page_that_goes_away(self):
        client = self.page()
        self._start(client)
        with _quiet():
            self._lead(client)                                        # the lead is asked for
            battle = self.battles[-1]
            client.send({'kind': 'surrender'})                        # before the lead is chosen
            got = self._played(client, asked=0)
        self.assertEqual(got[-1]['action_required'], Signal.End)
        self.assertEqual(got[-1]['state']['loser'], names[1])          # the page sits at seat 1
        self.assertIn(names[1] + ' surrendered!', [message['log'] for message in got])
        self.assertTrue(battle.game.end)
        # nothing is asked of the page any more, and whatever it sends changes nothing
        client.send({'kind': 'action', 'type': MOVE, 'item': 0})
        client.send({'kind': 'surrender'})
        self.assertIsNone(client.recv(1))
        client.close()
        # a page that goes away takes its battle with it (Client_UI._shutdown_battle_environment)
        client = self.page()
        self._start(client)
        with _quiet():
            self._lead(client)
            battle = self.battles[-1]
            session = battle.game.session             # what plays the battle since stage 4c (session/match.py)
            self.assertTrue(session.running)
            client.close()
            self.assertTrue(_until(lambda: not session.running, 20))
        self.assertFalse(session.running)
        self.assertIsNone(battle.game)
        # ... and the thread that served the page gives the page's place back after that join: on
        # a busy machine that is a moment after the battle's thread has ended
        self.assertTrue(_until(lambda: self.web.pve_open == 0, 20))

    def test_what_does_not_start_a_battle(self):
        client = self.page()
        team = _loadable_preset()
        refused = [{'kind': 'start', 'team': team, 'ai_level': 'god'},           # no such opponent
                   {'kind': 'start', 'team': {'mode': 'preset', 'preset_id': 987654}, 'ai_level': 'random'},
                   {'kind': 'start', 'team': {'mode': 'text', 'showdown_text': 'not a team'}, 'ai_level': 'random'},
                   {'kind': 'start'}]
        for message in refused + ['nonsense', [1, 2],
                                  {'kind': 'start', 'team': team, 'ai_level': 'random', 'rematch': True}]:   # nothing to rematch
            client.send(message)
        for _ in refused:
            self.assertEqual(client.recv(10), {'kind': 'status', 'text': NOT_ON_OFFER})
        self.assertIsNone(client.recv(1))                             # nothing else was said, no game began
        self.assertEqual(len(self.battles), 1)
        self.assertIsNone(self.battles[0].game)
        # an action is only ever a type and an item that are whole numbers in range
        for action in ({'kind': 'action', 'type': 0, 'item': 0}, {'kind': 'action', 'type': '__import__', 'item': 'os'},
                       {'kind': 'action', 'type': 1.5, 'item': 0}, {'kind': 'action', 'type': True, 'item': 0},
                       {'kind': 'action', 'type': 0, 'item': 99}, {'kind': 'action'}, 'action'):
            client.send(action)
        self.assertIsNone(client.recv(1))
        with _quiet():
            self._start(client)                                       # a rematch flag need not be there
            self._lead(client)
            # a second start while the first battle is on is refused: Rematch is the way to a next one
            self._start(client)
            self.assertEqual(client.recv(10), {'kind': 'status', 'text': NOT_STARTED})
            self.assertEqual(len(self.battles), 1)
        client.close()

    def test_how_many_battles_are_played_at_once(self):
        self.web.stop()
        self.web = WebServer('127.0.0.1', 0, game_host=None, max_pve=1)
        self.web.start()
        first = self.page()
        # a page is counted a moment after its handshake (the server first gathers the frames a client sent
        # early): on a busy machine a second page that connects within that moment can be the one that gets
        # the place, so the first page is waited for
        self.assertTrue(_until(lambda: self.web.pve_open == 1, 20))
        second = self.page()
        self.assertEqual((second.recv(5), second.recv(5), second.close_code),
                         ({'kind': 'status', 'text': BUSY}, None, 1013))   # "try again later"
        self.assertEqual(self.web.pve_open, 1)
        first.close()
        self.assertTrue(_until(lambda: self.web.pve_open == 0, 10))
        third = self.page()                                            # a place is free again
        self.assertIsNone(third.recv(1))
        self.assertEqual(self.web.pve_open, 1)
        online = WsClient(self.web.port, ONLINE)                       # the other endpoint is not counted
        self.assertEqual(online.recv(5), {'kind': 'status', 'text': NO_ONLINE})
        online.close()
        third.close()

    def test_frames_and_what_is_not_a_message(self):
        client = self.page()
        client.send_frame(True, 0x9, b'hi')                            # a ping
        self.assertEqual(client.frame(5), (True, 0xA, b'hi'))          # is answered with a pong
        client.send_frame(True, 0x2, b'\x00\x01')                      # a binary frame is no message
        client.send_frame(True, 0x1, b'not json')                      # nor is text that is not JSON
        client.send_frame(True, 0x1, b'[1, 2]')                        # nor a JSON list
        client.send_frame(True, 0x1, b'{"kind": "nope"}')
        client.send_frame(False, 0x1, b'{"kind": "start", "team": {"mode": "preset", "preset_i')   # three frames
        client.send_frame(False, 0x0, b'd": %d}, "ai_level": "random"}' % list_preset_team_ids()[0])
        client.send_frame(True, 0x0, b'')
        with _quiet():
            message = self._lead(client)                               # the battle began all the same
        self.assertEqual(message['kind'], 'game')
        # a frame longer than the server takes ends the connection, and with it the battle
        client.send_raw(b'\x81\xff' + struct.pack('>Q', 2 * 1024 * 1024) + b'\0\0\0\0')
        self.assertEqual((client.recv(5), client.closed), (None, True))
        battle = self.battles[0]
        self.assertTrue(_until(lambda: battle.game is None, 20))

    def test_a_battle_whose_engine_fails_is_ended(self):
        # PENDING_ISSUES 73, the page's half: the engine's failing is caught and the page is
        # told that the battle ended (the session does it since stage 4c of the refactor, and
        # the desktop window gets the same)
        class Dying(Game):
            def send_log(self, log):
                if self.Round >= 2:
                    raise RuntimeError('the engine failed')
                Game.send_log(self, log)

        class DeadOnArrival(Game):
            def give_tier(self):                       # where the session first touches the game
                raise RuntimeError('the engine failed')

        client = self.page()
        with patch.object(web_server, 'Game', Dying), contextlib.redirect_stderr(io.StringIO()):
            self._start(client)
            with _quiet():
                got = self._played(client)
        self.assertEqual(got[-1]['action_required'], Signal.End)
        self.assertIsNone(got[-1]['state']['loser'])
        self.assertGreaterEqual(got[-1]['state']['round'], 2)
        battle = self.battles[-1]
        self.assertTrue(battle.game.end)
        self.assertTrue(_until(lambda: not battle.game.session.running, 10))
        client.close()
        # dead before the teams were there: no state could be sent, so it is said in words
        client = self.page()
        with patch.object(web_server, 'Game', DeadOnArrival), contextlib.redirect_stderr(io.StringIO()):
            self._start(client)
            self.assertEqual(client.recv(20), {'kind': 'status', 'text': 'The battle ended before it started.'})
        self.assertIsNone(client.recv(1))
        client.close()


def _refused(request, reason, detail):
    """What the game's page is told when what it sent was not taken (the shape is the game's, ``SharkLink``)."""
    return {'v': 1, 'kind': 'refused', 'request': request, 'reason': reason, 'detail': detail}


@unittest.skipUnless(SHARK_HERE, 'PokeShark is not checked out with its page for a browser')
class SharkChannelTests(unittest.TestCase):
    """``/shark/ws``: PokeShark, a game of the lobby that is not the battle, on the page of the lobby in a
    browser.  What the page and the game say to each other is the game's own (its ``tests/test_shark_server.py``);
    here is whether this server carries it whole, as the game's own ``serve.py`` does: what the page is told
    first, what it may not send, a whole game and the record kept of it, a page that goes away, how many games
    at once, and who may connect.  Each test gives the server a root of its own: the records of the games end up
    there, never in the repository."""

    @classmethod
    def setUpClass(cls):
        # The whole game below is a known one (the game's own tests/test_shark_server.py), played by the computer
        # of the starting point of the AI plan (the game's tests/frozen_ai.py, its own doctrine since its #27):
        # what is pinned here is the channel, not the computer of the day (2026-12-16, submodule at f490711).
        import importlib.util
        from ui import games as lobby_games
        assert lobby_games.pokeshark_page() is not None      # the game is here; every test below needs it
        spec = importlib.util.spec_from_file_location(
            'shark_frozen_ai', os.path.join(ROOT, 'games', 'pokeshark', 'tests', 'frozen_ai.py'))
        cls._frozen_ai = importlib.util.module_from_spec(spec)
        sys.modules['shark_frozen_ai'] = cls._frozen_ai
        spec.loader.exec_module(cls._frozen_ai)
        cls._fixed_games = cls._frozen_ai.fixed_games()
        cls._fixed_games.start()

    @classmethod
    def tearDownClass(cls):
        cls._fixed_games.stop()
        del sys.modules['shark_frozen_ai']

    def setUp(self):
        self.here, self.root = os.getcwd(), tempfile.mkdtemp()
        os.chdir(self.root)                     # whatever the game writes goes here as well
        self.web = WebServer('127.0.0.1', 0, game_host=None, project_root=self.root)
        self.web.start()
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.drop()
        self.web.stop()
        os.chdir(self.here)
        shutil.rmtree(self.root, True)

    def page(self, origin=None):
        client = WsClient(self.web.port, SHARK, origin=origin)
        self.clients.append(client)
        return client

    def _opened(self, client, **changes):
        """Open a game as the page asks for one (``SHARK_GAME`` with ``changes``): the first model of it."""
        client.send(dict({'v': 1, 'kind': 'open'}, **dict(SHARK_GAME, **changes)))
        message = client.recv(30)
        self.assertEqual(message['kind'], 'table', message)
        return message['view']

    def _played(self, client, view):
        """Play on from the model ``view`` under the computer (托管) until the game is over: the requests that were
        answered, by kind, and the last model.  The request of each model is answered as it comes -- a pause is
        acknowledged at once and a spectator's stop is answered: a page holds the pauses itself."""
        answered = collections.Counter()
        while True:
            request = view['request']
            self.assertIsNotNone(request, 'a model that neither ended the game nor waits for an answer')
            answered[request['kind']] += 1
            client.send({'v': 1, 'kind': 'answer', 'request': request['id'],
                         'answer': {'present': {'type': 'presented'}, 'spectate': {'type': 'next'}}.get(
                             request['kind'], {'type': 'auto'})})
            message = client.recv(30)
            self.assertIsNotNone(message, 'the server fell silent after %d answers' % sum(answered.values()))
            self.assertEqual(message['kind'], 'table', message)
            view = message['view']
            if view['result'] is not None:
                return answered, view

    def _kept(self):
        """The records of the games that ended, as the game writes them (one JSON line a game)."""
        path = os.path.join(self.root, 'saves', 'pokeshark', 'records.jsonl')
        if not os.path.isfile(path):
            return None                               # nothing was kept
        with open(path, encoding='utf-8') as f:
            return [json.loads(line) for line in f]

    def test_the_page_is_told_what_the_set_up_offers(self):
        client = self.page()
        self.assertEqual((client.status, client.accept), (101, _ws_accept(client.key)))
        message = client.recv(10)
        self.assertEqual((message['v'], message['kind'], message['name'], message['stats']),
                         (1, 'form', '标准：三国杀', {'games': 0, 'win': 0, 'loss': 0, 'draw': 0, 'unfinished': 0}))
        # ... and its pools of heroes (2026-12-11: the form says which heroes a game may be drawn from)
        # -- and its packs of the wild kingdom (PokeShark #24, 2026-12-15)
        # -- and five modes since PokeShark #36-#38 (the eight-player identity game, 斗地主, 欢乐成双)
        self.assertEqual(sorted(message['form']), ['art', 'difficulties', 'heroes', 'modes', 'packs', 'pools', 'roles', 'view'])
        self.assertEqual([mode['id'] for mode in message['form']['modes']],
                         ['duel', 'two_heroes', 'happy_pair', 'five_player_identity', 'eight_player_identity'])
        # the page's game is counted where a battle against the computer is not
        self.assertEqual((self.web.shark_open, self.web.pve_open), (1, 0))

    def test_what_a_page_may_not_send(self):
        client = self.page()
        client.recv(10)
        for raw in (b'\xff\xfe\xfd', b'not json'):                     # not UTF-8, not JSON
            client.send_frame(True, 0x1, raw)
            self.assertEqual(client.recv(5), _refused(None, 'message', 'a message is JSON'), raw)
        for message, detail in (([1, 2], 'a message is an object'),
                                ({'v': 2, 'kind': 'leave'}, 'a message is one of open, answer, leave of version 1'),
                                ({'v': 1, 'kind': 'nope'}, 'a message is one of open, answer, leave of version 1'),
                                ({'v': 1, 'kind': 'leave', 'more': 1}, 'a message of kind leave has the keys v, kind')):
            client.send(message)
            self.assertEqual(client.recv(5), _refused(None, 'message', detail), message)
        self.assertIsNone(client.recv(0.2))                           # each was said once, and the page stays
        # a set-up: its shape is looked at here, whether the game knows its words is the game's to say
        for changes, detail in (({'mode': 'x' * 65}, 'mode is a word of the form'),
                                ({'mode': 'no_such_mode'}, 'unknown mode: no_such_mode'),
                                ({'seed': 10 ** 9}, 'seed is a whole number from 0 to 999999999, or nothing'),
                                ({'mode': 'duel'}, 'an identity is chosen in an identity game only')):
            client.send(dict({'v': 1, 'kind': 'open'}, **dict(SHARK_GAME, **changes)))
            self.assertEqual(client.recv(5), _refused(None, 'setup', detail), changes)
        client.send({'v': 1, 'kind': 'answer', 'request': 1, 'answer': {'type': 'next'}})
        self.assertEqual(client.recv(5), _refused(1, 'no_request', 'no game is waiting for an answer'))
        client.send_frame(True, 0x2, b'\x00\x01')                      # a binary frame is no message
        self.assertIsNone(client.recv(0.5))
        # none of it began a game: the page is at its set-up still and may open one
        self.assertEqual(self._opened(client)['request']['id'], 1)

    def test_a_whole_game_under_the_computer_is_carried_whole_and_kept(self):
        client = self.page()
        form = client.recv(10)
        view = self._opened(client)
        # the first model is the opening pause, which the page holds itself (request.ms)
        self.assertEqual((view['seq'], view['seed'], view['result'], len(view['log'])), (6, 20261207, None, 3))
        self.assertEqual((view['request']['id'], view['request']['kind'], view['request']['ms']),
                         (1, 'present', 950))
        answered, last = self._played(client, view)
        # the game the table plays with these answers is a known one (PokeShark's tests/test_shark_server.py):
        # every one of its 489 steps came through, and it came out the same
        self.assertEqual(answered, {'present': 424, 'prompt': 4, 'spectate': 61})
        self.assertEqual({key: last['result'][key] for key in ('outcome', 'result', 'end_reason', 'turns')},
                         {'outcome': 'loss', 'result': 'turncoat_side_win', 'end_reason': 'normal', 'turns': 65})
        self.assertEqual((last['seed'], self.web.shark_open), (20261207, 1))
        # kept as the desktop lobby keeps it: under saves/pokeshark, and said to be a game of the lobby
        kept = self._kept()
        self.assertEqual((len(kept), kept[0]['where'], kept[0]['seed'], kept[0]['outcome']['turns']),
                         (1, 'lobby', 20261207, 65))
        # the page leaves the game that ended: the set-up again, this game among the kept ones
        client.send({'v': 1, 'kind': 'leave'})
        self.assertEqual(client.recv(5), {'v': 1, 'kind': 'form', 'form': form['form'], 'name': '标准：三国杀',
                                          'stats': {'games': 1, 'win': 0, 'loss': 1, 'draw': 0, 'unfinished': 0}})
        self.assertEqual(len(self._kept()), 1)

    def test_an_answer_is_checked_before_anything_moves(self):
        client = self.page()
        client.recv(10)
        view = self._opened(client, seed=7)
        number = view['request']['id']

        def say(request, answer):
            client.send({'v': 1, 'kind': 'answer', 'request': request, 'answer': answer})
            return client.recv(5)

        self.assertEqual(say(number + 5, {'type': 'presented'}),
                         _refused(number + 5, 'stale_request', 'waiting for %d, not %d' % (number, number + 5)))
        for answer, reason, detail in (
                ('resign', 'bad_answer', 'an answer is an object with a type'),
                ({'type': 'auto'}, 'not_allowed', "the computer answers for the player's own play or prompt only"),
                ({'type': 'end'}, 'not_allowed', "a present request takes presented, resign, not 'end'")):
            self.assertEqual(say(number, answer), _refused(number, reason, detail), answer)
        # nothing moved: the request refused three times is the one still waited for
        message = say(number, {'type': 'resign'})
        self.assertEqual((message['kind'], message['view']['result']['end_reason']), ('table', 'resigned'))
        self.assertIsNone(client.recv(0.5))                            # nothing follows the game's last model
        kept = self._kept()
        self.assertEqual((len(kept), kept[0]['outcome']['result']), (1, 'player_side_loss'))

    def test_a_page_that_goes_away_drops_its_game(self):
        client = self.page()
        client.recv(10)
        view = self._opened(client, **SHARK_DUEL)
        self.assertEqual((view['seq'], view['seed'], view['request']['kind'], view['request']['seat']),
                         (4, 5, 'play', 'P1'))                         # in a duel the player leads
        client.drop()                                                  # the browser is closed: no word is said
        self.assertTrue(_until(lambda: self.web.shark_open == 0, 10))
        self.assertIsNone(self._kept())                                # a game that did not end is not kept
        next_page = self.page()
        self.assertEqual((next_page.recv(10)['stats']['games'], self.web.shark_open), (0, 1))

    def test_how_many_games_are_played_at_once(self):
        self.web.stop()
        self.web = WebServer('127.0.0.1', 0, game_host=None, project_root=self.root, max_shark=1)
        self.web.start()
        self.assertEqual(self.page().recv(10)['kind'], 'form')
        second = self.page()
        self.assertEqual((second.status, second.recv(5), second.recv(5), second.close_code),
                         (101, {'kind': 'status', 'text': BUSY_SHARK}, None, 1013))    # "try again later"
        self.assertEqual(self.web.shark_open, 1)
        self.clients[0].close()
        self.assertTrue(_until(lambda: self.web.shark_open == 0, 10))
        self.assertEqual(self.page().recv(10)['kind'], 'form')        # a place is free again
        battle = WsClient(self.web.port, PVE)                         # a battle is not counted with the games
        self.assertIsNone(battle.recv(1))
        self.assertEqual((self.web.pve_open, self.web.shark_open), (1, 1))
        battle.close()
        self.assertEqual(WebServer('127.0.0.1', 0, game_host=None).max_shark, 16)

    def test_who_may_open_the_games_socket(self):
        for origin in ('https://evil.example', 'null', 'http://127.0.0.1:%d.example.com' % self.web.port):
            client = WsClient(self.web.port, SHARK, origin=origin)
            self.assertEqual((client.status, client.body), (403, 'This page is served elsewhere.\n'), origin)
        client = self.page(origin='http://127.0.0.1:%d' % self.web.port)
        self.assertEqual((client.status, client.accept), (101, _ws_accept(client.key)))
        self.assertEqual(client.recv(10)['kind'], 'form')


class OnlineGatewayTests(unittest.TestCase):
    """``/ws/online`` between the page and a stand-in for the game server: to the page as it always was, to the game
    server in the online protocol, version 2 (``net/protocol.py``)."""

    def setUp(self):
        self.game = _FakeGameServer()
        self.web = WebServer('127.0.0.1', 0, game_host='127.0.0.1', game_port=self.game.port)
        self.web.start()

    def tearDown(self):
        self.web.stop()
        self.game.stop()

    def _login(self, client, **fields):
        client.send(dict({'kind': 'login', 'username': 'alice', 'password': 'pw', 'team': 'RANDOM'}, **fields))
        return client.recv(10)

    def test_the_login_frame_and_what_comes_back(self):
        client = WsClient(self.web.port, ONLINE)
        self.assertEqual(self._login(client, team='PRESET|3'), {'kind': 'open'})
        self.assertTrue(self.game.said_frame_within(protocol.login(2, 'alice', 'pw', 'PRESET|3')))   # what Client.on_connected sends
        self.game.say_frame(protocol.hello(1, 0))                 # its battle and seat: the page is told nothing
        self.game.say_frame({'type': 'events', 'seq': 1, 'state': {'round': 1}, 'log': 'Round 1'})
        self.assertEqual(client.recv(10), {'kind': 'game', 'state': {'round': 1}, 'log': 'Round 1',
                                           'action_required': None})
        self.game.say_frame({'type': 'request', 'seq': 2, 'request': {'id': 3, 'kind': 'move'},
                             'legal': {'moves': []}, 'state': {'round': 1}})
        self.assertEqual(client.recv(10), {'kind': 'game', 'state': {'round': 1}, 'log': '', 'action_required': 1})
        self.game.say_frame(protocol.notice('Welcome to the server'))   # the operator's line (Server.send_message)
        self.assertEqual(client.recv(10), {'kind': 'text', 'text': 'Welcome to the server'})
        self.game.say(b'{"type":"refused","reason":"log')              # a frame cut in two by the socket
        time.sleep(0.05)
        self.assertIsNone(client.recv(0.1))                          # kept until it is whole
        self.game.say(b'in","text":"operator: closing"}\n')
        self.assertEqual(client.recv(10), {'kind': 'text', 'text': 'operator: closing'})
        self.game.say(b'garbage\n[1, 2]\n{"type": "no-such-frame"}\n'
                      b'{"type": "events", "seq": 3, "state": 5, "log": ""}\n')
        self.game.say_frame({'type': 'events', 'seq': 4, 'state': {'round': 2}, 'log': ''})
        self.game.say(b'{"type": "events", "seq": 5, "state": {"round": 2}, "log": "x')   # not whole yet
        self.assertEqual(client.recv(10), {'kind': 'game', 'state': {'round': 2}, 'log': '',
                                           'action_required': None})
        self.assertIsNone(client.recv(0.3))                          # the rest is dropped as it comes, or kept
        self.game.stop()                                           # the game server goes away
        self.assertEqual(client.recv(10), {'kind': 'closed'})
        self.assertIsNone(client.recv(2))
        client.close()

    def test_what_the_page_is_told_of_a_state_a_window_can_show_and_of_one_it_cannot(self):
        """Since batch 4h of the refactor the gateway works out for the page what its window shows of each message
        (``PageView``: the view model and the prompts), under the name the page logged in with.  A state that is no
        state of this engine -- the stand-in for the game server sends such -- is passed on as it was before the
        batch, without them, and the server's log says so; the battle goes on."""
        from tests.test_ui_presenter import _state
        said = []
        with patch.object(self.web, 'log', said.append):
            client = WsClient(self.web.port, ONLINE)
            self.assertEqual(self._login(client), {'kind': 'open'})
            self.assertTrue(self.game.said_frame_within(protocol.login(2, 'alice', 'pw', 'RANDOM')))
            self.game.say_frame({'type': 'events', 'seq': 1, 'state': {'round': 1}, 'log': 'Round 1'})
            self.assertEqual(client.recv(10), {'kind': 'game', 'state': {'round': 1}, 'log': 'Round 1',
                                               'action_required': None})
            self.assertEqual(said, ["the view of a message for the page could not be worked out: KeyError('my_team')"])
            self.game.say_frame({'type': 'request', 'seq': 2, 'request': {'id': 3, 'kind': 'move'},
                                 'legal': {'moves': []}, 'state': _state()})
            message = client.recv(10)
            self.assertEqual((sorted(message), message['action_required'], message['view']['prompt'],
                              message['prompts']['sent']), (
                ['action_required', 'kind', 'log', 'prompts', 'state', 'view'], 1,
                {'kind': 'action', 'text': 'Choose a move or switch'},
                {'kind': 'waiting', 'text': 'Waiting for the opponent…'}))     # what it says once the page answered
            client.send({'kind': 'action', 'type': 0, 'item': 0})
            self.game.say_frame({'type': 'events', 'seq': 3, 'state': _state(loser='alice'), 'log': 'alice lost!'})
            message = client.recv(10)
            # the page's own name says who lost
            self.assertEqual((message['view']['prompt'], message['view']['flags']['loser'], message['prompts']['sent']), (
                {'kind': 'lost', 'text': 'You lost the battle'}, 'alice', {'kind': 'lost', 'text': 'You lost the battle'}))
            self.assertEqual(len(said), 1)
            client.close()

    def test_a_refusal_is_shown_and_then_the_end_of_the_line(self):
        client = WsClient(self.web.port, ONLINE)
        self.assertEqual(self._login(client), {'kind': 'open'})
        self.assertTrue(self.game.said_frame_within(protocol.login(2, 'alice', 'pw', 'RANDOM')))
        self.game.say_frame(protocol.refused('password', 'alice'))    # Server._turn_away: the frame, then the end of the line
        self.assertEqual(client.recv(10), {'kind': 'text', 'text': 'Wrong Password for user: alice!'})
        self.game.stop()
        self.assertEqual(client.recv(10), {'kind': 'closed'})
        client.close()

    def test_what_the_page_sends_on(self):
        client = WsClient(self.web.port, ONLINE)
        self.assertEqual(self._login(client), {'kind': 'open'})
        login = protocol.login(2, 'alice', 'pw', 'RANDOM')
        self.assertTrue(self.game.said_frame_within(login))
        # told no battle yet: a rematch is kept for the moment the battle is named (pending issue 170), an
        # answer goes nowhere, a second login changes nothing
        for message in ({'kind': 'action', 'type': 1, 'item': 2}, {'kind': 'rematch', 'team': 'PRESET|3'},
                        {'kind': 'login', 'username': 'mallory', 'password': 'x', 'team': 'RANDOM'}):
            client.send(message)
        self.assertIsNone(client.recv(0.5))
        self.assertEqual(self.game.frames(), [login])
        # told its battle: what was kept is handed in (the rematch), and what the page sends names the battle,
        # an answer the request -- the page does not know its number, the gateway does
        self.game.say_frame(protocol.hello(1, 0),
                            {'type': 'request', 'seq': 1, 'request': {'id': 5, 'kind': 'move'},
                             'legal': {'moves': []}, 'state': {'round': 1}})
        self.assertEqual(client.recv(10)['action_required'], 1)
        kept = {'type': 'rematch', 'game': 1, 'team': 'PRESET|3'}
        client.send({'kind': 'action', 'type': 1, 'item': 2})
        client.send({'kind': 'action', 'type': 4, 'item': 5})
        client.send({'kind': 'surrender'})
        client.send({'kind': 'rematch', 'team': 'PRESET|3'})
        last = {'type': 'rematch', 'game': 1, 'team': 'PRESET|3'}
        self.assertTrue(self.game.said_frame_within(last))
        time.sleep(0.1)
        first = {'type': 'answer', 'game': 1, 'request': 5, 'action': {'type': 1, 'item': 2}}
        self.assertEqual(self.game.frames(), [login, kept, first, dict(first, action={'type': 4, 'item': 5}),
                                              {'type': 'surrender', 'game': 1}, last])
        # what is not a move as the page sends one is not written (the game server reads nothing but JSON since
        # the online protocol's second version, so no frame can carry code: the page's own checks stood before)
        for message in ({'kind': 'action', 'type': '__import__', 'item': 'os'},
                        {'kind': 'action', 'type': 0, 'item': '__import__("os").system("true")'},
                        {'kind': 'action', 'type': 1.5, 'item': 0}, {'kind': 'action', 'type': True, 'item': 0},
                        {'kind': 'action', 'type': 0, 'item': 6}, {'kind': 'action', 'type': 5, 'item': 0},
                        {'kind': 'action', 'type': -1, 'item': 0}, {'kind': 'action'},
                        {'kind': 'rematch', 'team': '__import__("os").system("true")'},
                        {'kind': 'rematch', 'team': 'RANDOM$'}, {'kind': 'rematch', 'team': {'a': 1}},
                        {'kind': 'rematch', 'team': ['x']}, {'kind': 'nope'}, 'action', [1]):
            client.send(message)
        self.assertIsNone(client.recv(0.5))                        # refused without a word
        self.assertEqual(len(self.game.frames()), 6)
        # a rematch without a team is the random team, as Client.request_rematch_online sends it
        client.send({'kind': 'rematch'})
        client.send({'kind': 'rematch', 'team': None})
        random_ = {'type': 'rematch', 'game': 1, 'team': 'RANDOM'}
        self.assertTrue(self.game.said_frame_within(random_))
        time.sleep(0.1)
        self.assertEqual(self.game.frames()[-2:], [random_, random_])
        self.assertEqual(len(self.game.conns), 1)                  # still the one connection
        client.send({'kind': 'disconnect'})                        # the window's Disconnect
        self.assertTrue(_until(lambda: not self.game.conns, 10))
        self.assertIsNone(client.recv(0.5))                        # the page asked for it: no news
        self.assertFalse(client.closed)
        client.close()

    def test_a_surrender_asked_for_before_the_battle_is_named_is_kept(self):
        """A page that comes back is given what it missed first and told its battle at the end of it (``resume``: no
        ``hello`` for a seat that is not new).  A surrender it asks for meanwhile -- the menu's is at hand at any
        time -- is handed in when the battle is named, not dropped: a page that had just come back could not give
        up."""
        client = WsClient(self.web.port, ONLINE)
        self.assertEqual(self._login(client), {'kind': 'open'})
        login = protocol.login(2, 'alice', 'pw', 'RANDOM')
        self.assertTrue(self.game.said_frame_within(login))
        self.game.say_frame({'type': 'events', 'seq': 1, 'state': {'round': 1}, 'log': 'Round 1'})   # what it missed
        self.assertEqual(client.recv(10)['kind'], 'game')
        client.send({'kind': 'surrender'})
        client.send({'kind': 'surrender'})
        self.assertIsNone(client.recv(0.3))
        self.assertEqual(self.game.frames(), [login])                # the battle is not named yet
        self.game.say_frame(protocol.resume(1, 0, 1, None, False, {'round': 1}))
        gave_up = {'type': 'surrender', 'game': 1}
        self.assertTrue(self.game.said_frame_within(gave_up))
        time.sleep(0.1)
        self.assertEqual(self.game.frames()[1:], [gave_up])          # once
        client.send({'kind': 'surrender'})                           # from now on as any other
        self.assertTrue(_until(lambda: len(self.game.frames()) == 3, 10))
        client.close()

    def test_a_rematch_asked_for_before_the_battle_is_named_is_kept(self):
        """A page that comes back is told its battle at the end of what it is given again (``resume``).  A
        rematch it asks for meanwhile is handed in then, as its giving up is -- it used to be dropped
        without a word, and the rematch of a page that had just come back did nothing (pending issue 170).
        One asked for by a page that has only logged in is kept the same way: the server ignores a rematch
        for a battle that has not ended."""
        client = WsClient(self.web.port, ONLINE)
        self.assertEqual(self._login(client), {'kind': 'open'})
        login = protocol.login(2, 'alice', 'pw', 'RANDOM')
        self.assertTrue(self.game.said_frame_within(login))
        self.game.say_frame({'type': 'events', 'seq': 1, 'state': {'round': 1}, 'log': 'Round 1'})
        self.assertEqual(client.recv(10)['kind'], 'game')
        client.send({'kind': 'rematch', 'team': 'PRESET|3'})
        self.assertIsNone(client.recv(0.3))
        self.assertEqual(self.game.frames(), [login])                # the battle is not named yet
        self.game.say_frame(protocol.resume(1, 0, 1, None, False, {'round': 1}))
        rematch = {'type': 'rematch', 'game': 1, 'team': 'PRESET|3'}
        self.assertTrue(self.game.said_frame_within(rematch))
        client.close()

    def test_what_is_refused_before_the_game_server_hears_of_it(self):
        client = WsClient(self.web.port, ONLINE)
        for fields, problem in (({'username': ''}, NAME_PROBLEM), ({'username': '   '}, NAME_PROBLEM),
                                ({'username': 'al$ice'}, NAME_PROBLEM), ({'username': 'a' * 65}, NAME_PROBLEM),
                                ({'username': 5}, NAME_PROBLEM),
                                ({'password': 'p$w'}, PASSWORD_PROBLEM), ({'password': 'pw|TEAM|x'}, PASSWORD_PROBLEM),
                                ({'password': 'p' * 257}, PASSWORD_PROBLEM), ({'password': None}, PASSWORD_PROBLEM),
                                ({'team': 'PRESET|999999999999'}, TEAM_PROBLEM), ({'team': None}, 'the team is missing'),
                                ({'team': {'mode': 'random'}}, 'the team is missing'),
                                ({'team': 'TEXT|not base64!'}, TEAM_PROBLEM)):
            self.assertEqual(self._login(client, **fields), {'kind': 'error', 'text': problem}, fields)
        self.assertEqual(self.game.conns, [])                      # nothing reached the game server
        client.close()
        # what is allowed is trimmed, as the game server would read it
        client = WsClient(self.web.port, ONLINE)
        self.assertEqual(self._login(client, username='  alice  ', password=' pw ', team=' PRESET|3 '),
                         {'kind': 'open'})
        self.assertTrue(self.game.said_frame_within(protocol.login(2, 'alice', ' pw ', 'PRESET|3')))
        client.close()
        self.assertTrue(_until(lambda: not self.game.conns, 10))

    def test_no_game_server_to_reach(self):
        web = WebServer('127.0.0.1', 0, game_host='127.0.0.1', game_port=_free_port())
        web.start()
        try:
            client = WsClient(web.port, ONLINE)
            self.assertEqual(self._login(client), {'kind': 'error', 'text': 'Connection refused'})
            client.close()
        finally:
            web.stop()


# Qt's warning that a client's socket was used from a thread other than the event loop's, and
# what its threads ask for
_FROM_ANOTHER_THREAD = collections.Counter()
_REPEATED = collections.Counter()


def _qt_messages(mode, context, message):
    """Qt's message handler while a test runs the real game server.  A warning that says a
    socket was used from another thread is counted (the server writes on the thread of the
    event loop only, and a test ends on one that says otherwise); a message is printed ten
    times at most: a socket notifier of a socket that is gone can be reported again and
    again."""
    if message.startswith(('QSocketNotifier: Socket notifiers cannot be enabled or disabled from another thread',
                           'QObject: Cannot create children for a parent that is in a different thread.',
                           'QObject::connect: Cannot queue arguments of type',
                           'QObject::setParent: Cannot set parent, new parent is in a different thread')):
        _FROM_ANOTHER_THREAD[message] += 1
        return
    if message.startswith(('(Parent is ', '(Make sure ')):
        return                              # the second line of a warning counted above
    _REPEATED[message] += 1
    if _REPEATED[message] <= 10:
        sys.stderr.write(message + '\n')


@unittest.skipIf(_loadable_preset() is None, 'no preset team parses')
class GameServerTests(unittest.TestCase):
    """Pages in the real game server, with a stand-in for Redis behind it.

    A test of this class that takes longer than ``WATCHDOG`` seconds is ended, with the
    stacks of every thread printed: when the battles' threads still wrote to the clients'
    sockets themselves, once in a few runs of this class Qt's event loop turned for ever
    (a socket notifier of a socket that is gone was reported again and again) and a test
    that runs the loop never returned.  Nothing of this class needs more than half a
    minute."""

    WATCHDOG = 240

    @classmethod
    def setUpClass(cls):
        try:
            import redis  # noqa: F401
        except ImportError:
            raise unittest.SkipTest('redis is not installed')
        cls.here = os.getcwd()
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        from PyQt5.QtCore import qInstallMessageHandler
        qInstallMessageHandler(None)
        os.chdir(cls.here)

    def setUp(self):
        import net.server as server_mod
        from PyQt5.QtCore import qInstallMessageHandler
        from PyQt5.QtNetwork import QHostAddress
        from net.server import Server
        qInstallMessageHandler(_qt_messages)
        _FROM_ANOTHER_THREAD.clear()
        faulthandler.dump_traceback_later(GameServerTests.WATCHDOG, exit=True)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        os.chdir(GameServerTests.tmp)
        self.app = _Qt.get()
        self.silent = _quiet()
        self.silent.__enter__()
        self.clients = []
        self.redis = _FakeRedis()
        real_game = Game

        def quick_game(*args, **kwargs):
            game = real_game(*args, **kwargs)
            game.log.set_latency(0)
            return game

        self.patcher = patch.object(server_mod, 'Game', quick_game)
        self.patcher.start()
        self.server = Server()
        self.server.connect_redis('127.0.0.1', self.redis.port)
        self.assertTrue(self.server.listen(QHostAddress.Any, 0))
        self.web = WebServer('127.0.0.1', 0, game_host='127.0.0.1', game_port=self.server.serverPort())
        self.web.start()

    def tearDown(self):
        self.web.stop()                      # closes what the pages hold: the game server sees them go
        self.settle(lambda: not self.server.online_users)
        for client in self.clients:
            client.drop()
        self.server.close()
        self.server.flush_server()           # what stopping the server does
        for game in list(self.server.game_temp.values()):   # their threads end with the games (a battle that never
            thread = getattr(game, 'thread', None)          # got both clients has none: its session starts at the second)
            if thread is not None:
                thread.join(10)
        self.settle(lambda: not self.server.game_players)
        self.redis.stop()
        self.patcher.stop()
        self.silent.__exit__(None, None, None)
        self.app.processEvents()
        # the battles' threads and the clients' threads used to write to the sockets
        # themselves; Qt said so with every state, and its event loop crashed now and then
        self.assertEqual(dict(_FROM_ANOTHER_THREAD), {}, 'a socket of a client was used from another thread')

    def pump(self):
        self.app.processEvents()

    def settle(self, condition, timeout=15.0):
        """The game server works on the Qt event loop: run it until ``condition`` holds."""
        self.assertTrue(_until(condition, timeout, self.pump), 'the game server did not come that far')

    def page(self):
        client = WsClient(self.web.port, ONLINE)
        self.clients.append(client)
        return client

    def _login(self, client, name, password='pw', team='RANDOM'):
        client.send({'kind': 'login', 'username': name, 'password': password, 'team': team})
        self.assertEqual(client.recv(15, self.pump), {'kind': 'open'}, name)

    def _play(self, count, *clients, **options):
        """A battle from its start for these pages: the leads are asked for first, then
        whatever seat is asked next is answered, ``count`` answers in all.  The messages
        that asked for the leads, by page (``starts=False``: the battle is already on)."""
        answered, leads = 0, {}
        end = time.time() + 60
        while answered < count and time.time() < end:
            for client in clients:
                message = client.recv(0.02, self.pump)
                if message is None:
                    continue
                self.assertEqual(message['kind'], 'game', message)
                if message['action_required'] not in ASK:
                    continue
                if client not in leads:
                    leads[client] = message
                    if options.get('starts', True):
                        self.assertEqual((message['action_required'], message['state']['round']),
                                         (Signal.Switch, 0))
                client.send(_pick(message['state'], message['action_required']))
                answered += 1
                if answered >= count:
                    break
        self.assertEqual(answered, count, 'the seats were not asked that often')
        return leads

    def _the_end(self, clients):
        for client in clients:
            _, message = _wait_for([client], _is_end, 60, self.pump)
            self.assertIsNotNone(message, 'a page was not told that the battle is over')

    def test_two_pages_meet_and_play_till_one_gives_up(self):
        self.assertEqual(json.loads(_http(self.web.port, '/api/config')[2])['game'],
                         {'port': self.server.serverPort()})
        alice, bob = self.page(), self.page()
        self._login(alice, 'alice')
        self._login(bob, 'bob')
        leads = self._play(12, alice, bob)                           # the leads and five turns
        for mine, foe in ((alice, bob), (bob, alice)):             # each sees the other's team as the foe's
            self.assertEqual([p['name'] for p in leads[mine]['state']['foe_team']['pkms']],
                             [p['name'] for p in leads[foe]['state']['my_team']['pkms']])
        # since batch 4h of the refactor each page is told what its window shows of a message (``PageView``): asked
        # for its lead it is told so, and what the prompt will say once it answered -- it waits for the other seat
        for page in (alice, bob):
            self.assertEqual((sorted(leads[page]), leads[page]['view']['prompt'], leads[page]['prompts']['sent']), (
                ['action_required', 'kind', 'log', 'prompts', 'state', 'view'],
                {'kind': 'action', 'text': 'Choose a Pokémon to send out'},
                {'kind': 'waiting', 'text': 'Waiting for the opponent…'}))
        self.assertEqual(sorted(self.server.game_players), ['alice', 'bob'])
        alice.send({'kind': 'surrender'})
        ends = {}
        for page, name in ((alice, 'alice'), (bob, 'bob')):
            _, ends[name] = _wait_for([page], _is_end, 60, self.pump)
            self.assertIsNotNone(ends[name], 'a page was not told that the battle is over')
        # the end is told in the words of the seat's own name: the one that gave up lost
        self.assertEqual([(ends[name]['view']['prompt'], ends[name]['prompts']['sent'], ends[name]['view']['flags']['loser'])
                          for name in ('alice', 'bob')], [
            ({'kind': 'lost', 'text': 'You lost the battle'}, {'kind': 'lost', 'text': 'You lost the battle'}, 'alice'),
            ({'kind': 'won', 'text': 'Victory!'}, {'kind': 'won', 'text': 'Victory!'}, 'alice')])
        self.settle(lambda: 'log:1' in self.redis.strings and not self.server.games)
        # the result is where the game server keeps it: a win for the seat that did not lose
        users = self.redis.hashes
        self.assertEqual((users['user:alice']['win'], users['user:alice']['total']), ('0', '1'))
        self.assertEqual((users['user:bob']['win'], users['user:bob']['total']), ('1', '1'))
        self.assertEqual(self.redis.strings['log_counter'], '1')
        self.assertIn('alice surrendered!', self.redis.strings['log:1'])
        self.assertEqual(self.redis.lists, {'logs:alice': ['1'], 'logs:bob': ['1']})

    def test_a_name_taken_twice_and_a_page_that_comes_back(self):
        from net.server import DISCONNECT
        carol, twin = self.page(), self.page()
        self._login(carol, 'carol')
        self._login(twin, 'carol')
        _, message = _wait_for([twin], lambda m: m.get('kind') == 'text', 20, self.pump)
        self.assertEqual(message, {'kind': 'text', 'text': 'User: carol is already online!'})
        self.assertEqual(twin.recv(10, self.pump), {'kind': 'closed'})   # the game server closes the line
        dave = self.page()
        self._login(dave, 'dave')
        self._play(2, carol, dave)                                     # the leads are chosen
        self.server.send_message('Server goes down in a minute')      # the operator's 发送 button
        for client in (carol, dave):
            _, message = _wait_for([client], lambda m: m.get('kind') == 'text', 20, self.pump)
            self.assertEqual(message, {'kind': 'text', 'text': 'Server goes down in a minute'})
        self._play(4, carol, dave, starts=False)                        # and two turns are played since
        # carol's page goes away and comes back -- another link, which remembers nothing: the
        # game server gives it all that it kept of what its seat was sent, the battle from its
        # first line (the online protocol's buffer: docs/plans/STAGE4_SESSION.md, 4g), and not
        # the line that came for everybody since
        carol.drop()
        self.settle(lambda: 'carol' not in self.server.online_users)
        self.assertEqual(self.server.game_players['carol']['status'], DISCONNECT)
        back = self.page()
        self._login(back, 'carol')
        _, message = _wait_for([back], lambda m: m.get('kind') in ('game', 'text'), 30, self.pump)
        self.assertEqual((message['kind'], message['action_required'], message['state']['round']),
                         ('game', None, 0))                           # the first line of the battle
        seen = []
        back.send({'kind': 'surrender'})

        def ended(message):
            seen.append(message)
            return _is_end(message)
        self.assertIsNotNone(_wait_for([back], ended, 60, self.pump)[1],
                             'the page that came back was not told that the battle is over')
        self.assertEqual(([m['log'] for m in seen if m.get('log') == 'carol surrendered!'],
                          [m['text'] for m in seen if m.get('kind') == 'text']),
                         (['carol surrendered!'], []))               # how the battle ended; no line for everybody
        # a wrong password is the game server's answer, shown as it is (once the seat is free)
        erin = self.page()
        self._login(erin, 'erin')                                   # a new account: any password makes it
        self.settle(lambda: 'erin' in self.server.game_players)
        erin.drop()
        self.settle(lambda: 'erin' not in self.server.online_users)
        wrong = self.page()
        self._login(wrong, 'erin', 'nope')
        _, message = _wait_for([wrong], lambda m: m.get('kind') in ('text', 'game'), 20, self.pump)
        self.assertEqual(message, {'kind': 'text', 'text': 'Wrong Password for user: erin!'})
        self.assertEqual(wrong.recv(10, self.pump), {'kind': 'closed'})

    def test_a_page_that_comes_back_after_its_battle_ended(self):
        """A page is away when its battle ends, here because the other seat gives up (a battle
        that is played out ends the same way): it comes back to a battle that is over and gone.
        The thread of its connection used to raise KeyError, and the page then waited for a
        state for ever."""
        from net.server import DISCONNECT, READY
        grace, harry = self.page(), self.page()
        self._login(grace, 'grace')
        self._login(harry, 'harry')
        self._play(4, grace, harry)                                    # the leads and a turn
        grace.drop()                                                   # away ...
        self.settle(lambda: self.server.game_players['grace']['status'] == DISCONNECT)
        harry.send({'kind': 'surrender'})                              # ... while its battle ends
        self._the_end((harry,))
        self.settle(lambda: not self.server.games)                     # and is taken off the server
        back = self.page()
        self._login(back, 'grace')
        # another link, given all that the server kept of its seat: the battle from its first line, the end among it
        _, message = _wait_for([back], _is_end, 30, self.pump)
        self.assertIsNotNone(message, 'the page that came back was not told that its battle is over')
        self.assertEqual(message['state']['loser'], 'harry')           # how its battle ended
        self.assertEqual(self.server.game_players['grace']['status'], READY)   # seated still, as one that stayed
        # it asks for a rematch, as a page that stayed may: it is put in a battle that waits
        back.send({'kind': 'rematch', 'team': 'RANDOM'})
        self.settle(lambda: self.server.game_waiting is not None)
        harry.send({'kind': 'rematch', 'team': 'RANDOM'})
        self._play(2, back, harry)                                     # the leads of the new battle
        harry.send({'kind': 'surrender'})
        self._the_end((back, harry))

    def test_rematch_after_a_battle(self):
        dave, erin = self.page(), self.page()
        self._login(dave, 'dave')
        self._login(erin, 'erin')
        self._play(6, dave, erin)                                     # the leads and two turns
        erin.send({'kind': 'surrender'})
        self._the_end((dave, erin))
        self.settle(lambda: not self.server.games)                  # the first battle is over and gone
        # each asks for a rematch: they meet in a new battle, with the teams they name
        first = list_preset_team_ids()[0]
        for client in (dave, erin):
            client.send({'kind': 'rematch', 'team': 'PRESET|%d' % first})
        self._play(2, dave, erin)                                     # the leads of the new battle
        self.assertEqual(self.server.last_team_wire, {'dave': 'PRESET|%d' % first, 'erin': 'PRESET|%d' % first})
        self.assertEqual(sorted(self.server.game_players), ['dave', 'erin'])
        self.assertIsNone(self.server.game_waiting)
        self.assertEqual(len(self.server.games), 1)
        dave.send({'kind': 'surrender'})
        self._the_end((dave, erin))

    def test_the_tier_travels_with_the_team_of_a_login(self):
        """The tier in the team string of a login reaches the game server (``TeamChoice.to_wire``)."""
        gina = self.page()
        self._login(gina, 'gina', team='RANDOM|uu')
        self.settle(lambda: 'gina' in self.server.game_players)
        self.assertEqual((self.server.game_waiting.get_player(0)._team_load_mode,
                          self.server.game_waiting.get_player(0)._team_tier), ('random', 'uu'))
        wire = 'TEXT|uu|%s' % base64.b64encode(_preset_text('uu').encode('utf-8')).decode('ascii')
        hank = self.page()
        self._login(hank, 'hank', team=wire)
        game = list(self.server.games.values())[0]
        self._play(2, gina, hank)                                     # the leads are chosen: the teams are there
        self.assertEqual([player._team_tier for player in game.players], ['uu', 'uu'])
        self.assertEqual((game.match_tier, game.players[1]._team_load_mode), ('uu', 'text'))
        self.assertEqual(self.server.last_team_wire, {'gina': 'RANDOM|uu', 'hank': wire})   # kept for a rematch
        gina.send({'kind': 'surrender'})
        self._the_end((gina, hank))

    def test_a_client_is_written_to_by_the_event_loop_s_thread_only(self):
        """``send_message`` is called from threads of the server (a battle's): it only asks, and
        the socket is written when the thread of the event loop gets to it."""
        import net.server as server_mod
        alice = self.page()
        self._login(alice, 'alice')
        self.settle(lambda: 'alice' in self.server.game_players)
        server, real, writes = self.server, server_mod.Server._write, []

        def noting(client, cell):                        # what the signal is answered with
            writes.append((threading.current_thread() is threading.main_thread(), cell))
            real(server, client, cell)
        server._writing.disconnect(server._write)
        server._writing.connect(noting)
        with _quiet():
            asker = threading.Thread(target=lambda: server.send_message(
                {'state': {'round': 0}, 'log': '', 'action_required': None}, 1, 0))
            asker.start()
            asker.join(10)
            self.assertFalse(asker.is_alive())
            self.assertEqual((writes, alice.recv(0.5)), ([], None))   # the thread that asked did not write
            self.pump()                                             # the thread of the event loop gets to it
        self.assertEqual(writes, [(True, protocol.encode(
            {'type': 'events', 'log': '', 'state': {'round': 0}, 'seq': 1}))])      # numbered by the seat
        self.assertEqual(alice.recv(5, self.pump),
                         {'kind': 'game', 'state': {'round': 0}, 'log': '', 'action_required': None})

    def test_what_was_asked_for_first_is_written_first(self):
        """A state a battle's thread asked for, then a line the thread of the event loop asks
        for (the operator's, or the end of the battle): they reach the page in that order.
        Written at once by that thread and only queued for the others, the second used to
        overtake the first, and a page was asked for a move after it was told the battle was
        over."""
        alice = self.page()
        self._login(alice, 'alice')
        self.settle(lambda: 'alice' in self.server.game_players)
        with _quiet():
            asker = threading.Thread(target=lambda: self.server.send_message(
                {'state': {'n': 1}, 'log': '', 'action_required': None}, 1, 0))
            asker.start()
            asker.join(10)
            self.assertFalse(asker.is_alive())
            self.server.send_message({'state': {'n': 2}, 'log': '', 'action_required': None}, 1, 0)   # the event loop's thread
        self.assertEqual([alice.recv(5, self.pump)['state'] for _ in range(2)], [{'n': 1}, {'n': 2}])

    def test_a_page_that_leaves_while_no_opponent_is_there(self):
        alone = self.page()
        self._login(alone, 'frank')
        self.settle(lambda: 'frank' in self.server.game_players)
        self.assertEqual(list(self.server.game_players), ['frank'])
        self.assertIsNotNone(self.server.game_waiting)
        alone.drop()                                            # no opponent came: its seat is given up at once
        self.settle(lambda: not self.server.game_players)
        self.assertNotIn('frank', self.server.online_users)

    def _slow_first_create(self):
        """The next game the server makes takes a second, made but not yet put up as the one
        that waits: whoever looks for the waiting game during that second finds none, unless
        it waits for the maker.  The game is listed as usual meanwhile, so that it is ended
        with the others whoever the test ends."""
        making = threading.Event()
        real_create = self.server.create_game

        def slow_create():
            game = real_create()
            if not making.is_set():
                making.set()
                time.sleep(1.0)
            return game
        self.server.create_game = slow_create
        return making

    def test_two_clients_that_log_in_at_once_get_one_game(self):
        """Two clients that logged in at the same moment used to each find no game waiting, each make one, and
        each wait for an opponent for ever.  A login is dealt with on the thread of the event loop since the online
        protocol's second version (it ran in a thread per connection); what keeps the two apart is the lock on the
        game that waits, as it was."""
        making = self._slow_first_create()
        ivy, jack = self.page(), self.page()
        self._login(ivy, 'ivy')
        self.settle(making.is_set)                                   # ivy's login is making the game
        self._login(jack, 'jack')
        self.settle(lambda: len(self.server.game_players) == 2)
        self.assertEqual((len(self.server.games), self.server.game_waiting), (1, None))
        game = list(self.server.games.values())[0]
        self.assertEqual(sorted(player.name for player in game.players), ['ivy', 'jack'])
        self._play(2, ivy, jack)                                     # the leads: one battle, both are asked
        ivy.send({'kind': 'surrender'})
        self._the_end((ivy, jack))

    def test_a_rematch_and_a_login_at_once_get_one_game(self):
        """The same from the other side: a rematch (``handle_rematch``, on the thread of the
        event loop) and a client that logs in while the game of one of them is being made."""
        xena, yol = self.page(), self.page()
        self._login(xena, 'xena')
        self._login(yol, 'yol')
        self._play(2, xena, yol)
        yol.send({'kind': 'surrender'})
        self._the_end((xena, yol))
        self.settle(lambda: not self.server.games)                  # over and gone: a rematch may be asked
        making = self._slow_first_create()
        ann = self.page()
        self._login(ann, 'ann')
        self.settle(making.is_set)                                   # ann's thread is making the game
        old_game = self.server.game_players['xena']['game_id']
        xena.send({'kind': 'rematch', 'team': 'RANDOM'})
        self.settle(lambda: self.server.game_players.get('xena', {}).get('game_id') not in (None, old_game))   # seated anew
        self.assertEqual((len(self.server.games), self.server.game_waiting), (1, None))
        game = list(self.server.games.values())[0]
        self.assertEqual(sorted(player.name for player in game.players), ['ann', 'xena'])
        self._play(2, ann, xena)
        ann.send({'kind': 'surrender'})
        self._the_end((ann, xena))

    def test_a_connection_that_does_not_log_in_gets_no_seat(self):
        """A connection to the game server's port that logs in neither right away nor at all
        (a probe of the port, a client that hangs) gets no seat.  It used to get one with no
        name: the next client to log in was put in its game and waited for its lead for ever.
        Since the online protocol's second version it is closed when ``LOGIN_WAIT`` went by (it
        stayed on the port for ever: former PENDING_ISSUES 91)."""
        with patch.object(protocol, 'LOGIN_WAIT', 0.3), \
                contextlib.closing(socket.create_connection(('127.0.0.1', self.server.serverPort()))) as probe:
            probe.setblocking(False)
            self.settle(lambda: len(self.server.clients) == 1)      # the server took the connection
            self.assertEqual((self.server.games, self.server.game_waiting, self.server.game_players),
                             ({}, None, {}))                        # no seat, while it says nothing

            def closed():
                try:
                    return probe.recv(1) == b''                    # the server closed the line when the wait was over
                except BlockingIOError:
                    return False
            self.settle(closed, 10)
        kim = self.page()
        self._login(kim, 'kim')
        self.settle(lambda: 'kim' in self.server.game_players)
        self.assertEqual(list(self.server.game_players), ['kim'])    # alone in a game of its own
        self.assertEqual([player.name for player in self.server.game_waiting.players], ['kim'])

    def test_two_pages_that_leave_a_battle_and_do_not_come_back(self):
        """Both pages go in the middle of a battle: two minutes later the game server takes
        their seats out, and the next time they log in they are new clients again."""
        import net.server as server_mod
        from net.server import DISCONNECT, Server

        class _NotStarted(object):
            """The server's threads that wait the two minutes: run by hand below."""
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                pass
        gina, hank = self.page(), self.page()
        self._login(gina, 'gina')
        self._login(hank, 'hank')
        self._play(4, gina, hank)                                     # the leads and a turn
        game = list(self.server.games.values())[0]
        with patch.object(server_mod, 'Thread', _NotStarted):
            gina.drop()
            hank.drop()
            self.settle(lambda: not self.server.online_users)
        self.assertEqual(sorted(name for name, seat in self.server.game_players.items()
                                if seat['status'] == DISCONNECT), ['gina', 'hank'])
        errors = []

        def two_minutes_later(name):
            try:
                with _quiet():
                    Server.remove_player_timeout(self.server, name)   # what the thread would do
            except Exception as e:                                    # used to be IndexError, for both seats
                errors.append(e)
        takers = [threading.Thread(target=two_minutes_later, args=(name,)) for name in ('gina', 'hank')]
        # the minute hand of the server's clock is moved on by both threads at once: patched
        # here once, around them (patched in each thread it stayed patched for good, and the
        # server then waited no time at all for a login to come)
        with patch.object(server_mod, 'time', SimpleNamespace(sleep=lambda seconds: None)):
            for taker in takers:
                taker.start()
            for taker in takers:
                taker.join(60)
        self.assertEqual(errors, [])
        self.assertFalse(any(taker.is_alive() for taker in takers))
        self.assertEqual(self.server.game_players, {})                # used to keep both seats for ever
        self.assertEqual((self.server.games, game.end), ({}, True))   # the battle they left is over and gone
        # the two log in again: new clients, and they meet in a new battle (they used to wait for ever)
        gina, hank = self.page(), self.page()
        self._login(gina, 'gina')
        self._login(hank, 'hank')
        self._play(2, gina, hank)
        self.assertEqual(sorted(self.server.game_players), ['gina', 'hank'])


class _Run(object):
    """``python -m app.serve args``, started by a test from another directory, with what it
    printed.  Its output is read by a thread of its own, and what makes a line is looked at
    only once the line is whole: the output is unbuffered, so a print is two writes, the
    text and its newline, and the two can come as two pieces."""

    def __init__(self, args):
        self.process = subprocess.Popen(
            [sys.executable, '-m', 'app.serve'] + args,
            cwd=ROOT, env=EntryPointTests._plain_env(),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self._pieces, self._lock = [], threading.Lock()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for raw in self.process.stdout:
            with self._lock:
                self._pieces.append(raw)

    def text(self):
        """Everything printed so far."""
        with self._lock:
            pieces = list(self._pieces)
        return b''.join(pieces).decode('utf-8', 'replace')

    @property
    def lines(self):
        return self.text().splitlines(keepends=True)

    def until(self, wanted, timeout):
        """The lines once a whole one makes ``wanted`` true, or the process ended, or
        ``timeout`` seconds are over."""
        end = time.time() + timeout
        while time.time() < end and self.process.poll() is None and not any(
                wanted(line) for line in self.lines if line.endswith('\n')):
            time.sleep(0.05)
        return self.lines

    def end(self, timeout=60):
        """Wait for it to end (it was sent a signal): everything it printed."""
        self.process.wait(timeout=timeout)
        self.reader.join(10)
        return self.text()

    def stop(self):
        """Make sure nothing of it is left."""
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(10)
        self.reader.join(10)
        self.process.stdout.close()


class EntryPointTests(unittest.TestCase):
    """``python -m app.serve``: the page and, with ``--online``, the game server, in one process
    (``app.web_server.main``).  The script is run by its path from another directory."""

    @staticmethod
    def _plain_env():
        env = dict(os.environ)
        env.pop('PYTHONPATH', None)                       # a plain checkout, run by its path
        env['QT_QPA_PLATFORM'] = 'offscreen'
        # Not "python -u": the output is a pipe here, as it is when the server is started with nohup
        # or by a service manager, and what it prints has to come out all the same.
        for name in ('PYTHONUNBUFFERED', 'PYTHONIOENCODING'):
            env.pop(name, None)
        return env

    @staticmethod
    def _run(args, until, timeout=120):
        """``python -m app.serve args`` run until a whole line of its output makes ``until`` true
        (``EntryPointTests._Run``); it is still running then."""
        run = _Run(args)
        run.until(until, timeout)
        return run

    @staticmethod
    def _ended(args):
        """``(status, output)`` of ``python -m app.serve args`` that ends by itself."""
        result = subprocess.run([sys.executable, '-m', 'app.serve'] + args,
                                cwd=ROOT, env=EntryPointTests._plain_env(),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        return result.returncode, result.stdout.decode('utf-8', 'replace')

    def _redis(self):
        """A stand-in for Redis on a port of its own (stopped with the test)."""
        redis = _FakeRedis()
        self.addCleanup(redis.stop)
        return redis

    def test_without_online_the_page_is_served_and_online_is_off(self):
        port = _free_port()
        run = self._run(['--web-port', str(port), '--web-host', '127.0.0.1'],
                        lambda line: 'Web client:' in line or 'Traceback' in line)
        process = run.process
        try:
            self.assertIn('Web client: http://127.0.0.1:%d/' % port + '   (Ctrl+C stops)\n', run.lines, run.lines[-5:])
            status, _, body = _http(port, '/api/config')
            self.assertEqual((status, json.loads(body)['game']), (200, None))    # the online mode is off
            self.assertEqual(_http(port, '/')[0], 200)
            client = WsClient(port, ONLINE)
            self.assertEqual(client.recv(5), {'kind': 'status', 'text': NO_ONLINE})
            client.close()
            process.send_signal(signal.SIGINT)
            out = run.end()
            self.assertEqual(process.returncode, 0, out[-2000:])
            self.assertIn('Stopped.\n', out)
        finally:
            run.stop()

    def test_online_starts_the_game_server_with_the_page(self):
        """With ``--online`` the game server listens in the same process: the page's lobby
        offers online play (a login is taken), and the port a desktop client connects to
        is open.  Redis is a stand-in of this module."""
        redis = self._redis()
        port, game_port = _free_port(), _free_port()
        run = self._run(['--online', '--web-port', str(port), '--web-host', '127.0.0.1',
                         '--port', str(game_port), '--redis-port', str(redis.port)],
                        lambda line: 'Web client:' in line or 'Traceback' in line)
        process = run.process
        try:
            # what it says of itself first, and nothing else
            self.assertEqual(run.lines, ['Game server listening on port %d (Redis 127.0.0.1:%d)\n' % (game_port, redis.port),
                                         'Web client: http://127.0.0.1:%d/   (Ctrl+C stops)\n' % port], run.lines)
            status, _, body = _http(port, '/api/config')
            self.assertEqual((status, json.loads(body)['game']), (200, {'port': game_port}))
            client = WsClient(port, ONLINE)                       # a page logs in through the gateway
            client.send({'kind': 'login', 'username': 'gina', 'password': 'pw', 'team': 'RANDOM'})
            self.assertEqual(client.recv(15), {'kind': 'open'})
            client.close()
            socket.create_connection(('127.0.0.1', game_port), timeout=10).close()   # a desktop client's port
            process.send_signal(signal.SIGINT)
            out = run.end()
            self.assertEqual(process.returncode, 0, out[-2000:])
            self.assertIn('Stopped.\n', out)
        finally:
            run.stop()

    def test_ctrl_c_ends_the_process_cleanly_with_battles_on(self):
        """A battle against the computer, an online battle between two pages and a connection
        that has not logged in: the page stops first and the game server after it, while the
        event loop runs, so that the sockets of the clients say that they went to a server that
        is alive (stopped after the loop, a page that was logged in ended the process with an
        abort).  What the server has to say about its clients is on the output."""
        redis = self._redis()
        port, game_port = _free_port(), _free_port()
        run = self._run(['--online', '--web-port', str(port), '--web-host', '127.0.0.1',
                         '--port', str(game_port), '--redis-port', str(redis.port)],
                        lambda line: 'Web client:' in line or 'Traceback' in line)
        process = run.process
        clients, raw = [], None

        def asked(client, kinds, timeout=60):
            """The first message of ``client`` that asks for one of ``kinds``."""
            end = time.time() + timeout
            message = None
            while time.time() < end:
                message = client.recv(2)
                if message is not None and message.get('action_required') in kinds:
                    return message
            self.fail('the page was not asked within %d s (last message %r)' % (timeout, message))

        try:
            pve = WsClient(port, PVE)
            clients.append(pve)
            pve.send({'kind': 'start', 'team': _loadable_preset(), 'ai_level': 'random'})
            for _ in range(2):                                   # the battle against the computer is on
                message = asked(pve, ASK)
                pve.send(_pick(message['state'], message['action_required']))
            gina, hank = WsClient(port, ONLINE), WsClient(port, ONLINE)
            clients += [gina, hank]
            for client, name in ((gina, 'gina'), (hank, 'hank')):
                client.send({'kind': 'login', 'username': name, 'password': 'pw', 'team': 'RANDOM'})
                self.assertEqual(client.recv(15), {'kind': 'open'}, name)
            for client in (gina, hank):                          # the leads
                message = asked(client, {Signal.Switch})
                client.send(_pick(message['state'], message['action_required']))
            message = asked(gina, {Signal.Move})                 # a turn is on
            gina.send(_pick(message['state'], message['action_required']))
            raw = socket.create_connection(('127.0.0.1', game_port), timeout=10)   # a client that does not log in
            process.send_signal(signal.SIGINT)
            out = run.end(120)
            self.assertEqual(process.returncode, 0, out[-2000:])
            self.assertNotIn('Traceback', out)
            self.assertIn('\nStopped.\n', out)
            self.assertEqual(out.count('New Connection: '), 2, out[-1200:])          # the two that logged in
            self.assertEqual(out.count('Client Disconnec'), 3, out[-1200:])          # and the three that went
        finally:
            if raw is not None:
                raw.close()
            for client in clients:
                client.drop()
            run.stop()

    def test_online_without_redis_is_an_error_and_nothing_is_served(self):
        """``--online`` asks for the game server: without Redis the process says why and ends
        with status 1; it does not serve the page without what was asked for."""
        port, redis_port = _free_port(), _free_port()
        code, out = self._ended(['--online', '--web-port', str(port), '--web-host', '127.0.0.1',
                                 '--redis-port', str(redis_port)])
        self.assertEqual(code, 1, out[-2000:])
        # one line, the reason in it (the repr of Redis's error), and nothing else
        self.assertEqual(out.count('\n'), 1, out)
        self.assertTrue(out.startswith('The game server was not started: Redis at 127.0.0.1:%d is not available ('
                                        % redis_port) and out.endswith(').\n'), out)
        with self.assertRaises(OSError):                         # nothing listens for the page
            socket.create_connection(('127.0.0.1', port), timeout=2)

    def test_a_taken_port_of_the_game_server_is_an_error_with_online(self):
        redis = self._redis()
        with contextlib.closing(socket.socket()) as taken:
            taken.bind(('127.0.0.1', 0))
            taken.listen(1)
            code, out = self._ended(['--online', '--web-port', str(_free_port()), '--web-host', '127.0.0.1',
                                     '--port', str(taken.getsockname()[1]), '--redis-port', str(redis.port)])
        self.assertEqual(code, 1, out[-2000:])
        self.assertIn('The game server was not started:', out)

    def test_the_help_names_the_script_and_its_options(self):
        code, out = self._ended(['--help'])
        self.assertEqual(code, 0, out[-2000:])
        self.assertIn('usage: serve.py', out)
        for option in ('--online', '--web-host', '--web-port', '--port', '--redis-host', '--redis-port', '--max-pve',
                       '--max-shark'):
            self.assertIn(option, out)

    def test_what_it_prints_comes_out_line_by_line_without_a_terminal(self):
        """Its output is a pipe here, as it is under nohup or a service manager: Python keeps
        a whole page of it back unless it is told otherwise (see ``main``)."""
        port = _free_port()
        run = self._run(['--web-port', str(port), '--web-host', '127.0.0.1'],
                        lambda line: 'Web client:' in line or 'Traceback' in line, timeout=30)
        process = run.process
        try:
            self.assertEqual([line.strip() for line in run.lines],
                             ['Web client: http://127.0.0.1:%d/   (Ctrl+C stops)' % port], run.lines)
            process.send_signal(signal.SIGINT)
            out = run.end()
            self.assertEqual(process.returncode, 0, out[-2000:])
            self.assertEqual(out.splitlines()[-1], 'Stopped.')
        finally:
            run.stop()

    def test_a_taken_port_is_reported(self):
        with contextlib.closing(socket.socket()) as taken:
            taken.bind(('127.0.0.1', 0))
            taken.listen(1)
            code, out = self._ended(['--web-port', str(taken.getsockname()[1]), '--web-host', '127.0.0.1'])
        self.assertEqual(code, 1, out[-2000:])
        self.assertIn('could not be served', out)


class AnimationChannelTests(unittest.TestCase):
    """A page that animates the battle (``web/fx.js``) on ``/ws/pve``: it says so, gets what the battle told
    in beats (``ui/beats.py``), says of each one when it has shown it, and has the files of the animations
    served (``resource/assets/fx``).  The battle is the same one ``PveChannelTests`` sets up."""

    @classmethod
    def setUpClass(cls):
        PveChannelTests.setUpClass()

    @classmethod
    def tearDownClass(cls):
        PveChannelTests.tearDownClass()

    def setUp(self):
        PveChannelTests.setUp(self)

    def tearDown(self):
        PveChannelTests.tearDown(self)

    page = PveChannelTests.page
    _start = PveChannelTests._start
    _lead = PveChannelTests._lead

    def _played(self, client):
        """Play on until the battle is over, saying of every beat that it was shown: the messages.  The
        page sends its Pokémon back the first time it may and brings another out: so every battle has a
        step of a Pokémon going back (the computer switches when it feels like it; one battle in six
        has none)."""
        got = []
        switched = False
        end = time.time() + 150
        while time.time() < end:
            message = client.recv(10)
            self.assertIsNotNone(message, 'the server fell silent after %d messages; the last said %r' % (
                len(got), [(m['action_required'], m['log'][-50:], 'beat' in m) for m in got[-3:]]))
            self.assertEqual(message['kind'], 'game', message)
            got.append(message)
            if 'beat' in message:
                client.send({'kind': 'presented'})
            if message['action_required'] == Signal.End:
                return got
            if message['action_required'] in ASK:
                pick = _pick(message['state'], message['action_required'])
                if not switched and message['action_required'] == Signal.Move and _may_switch(message['state']):
                    pick, switched = _pick(message['state'], Signal.Switch), True
                client.send(pick)
        self.fail('the battle did not get to an end in time: %d messages, the last of round %s (%s)' % (
            len(got), got[-1]['state']['round'], message['log'][-80:]))

    @staticmethod
    def _told(beat):
        """The lines of a beat as the log shows them: in the order they were told."""
        out = []
        for part in beat['parts']:
            items = part['lines'] if 'lines' in part else part['start'] + part['hit'] + part['end']
            out.extend(it[1] for it in items if it[0] == 'log')
        return out

    def test_a_page_that_animates_gets_beats_and_the_whole_log(self):
        from ui import fx_plan
        catalog = self.web.fx()
        if catalog is None:                            # this checkout's assets carry no animations yet
            self.skipTest('the assets carry no animations (resource/assets/fx)')
        page = self.page()
        page.send({'kind': 'watch', 'on': True})
        self._start(page)
        got = self._played(page)
        beats = [m for m in got if 'beat' in m]
        self.assertGreater(len(beats), 10)
        self.assertTrue(self.battles[0]._watching)
        game = self.battles[0].game
        self.assertIs(game.log.beats.director.clips, catalog)
        clips, steps = set(), set()
        for message in beats:                           # what a beat is sent as (ui/beats.py for_seat)
            self.assertEqual(sorted(k for k in message if k != 'fields'),
                             ['action_required', 'beat', 'cues', 'kind', 'log', 'prompts', 'state', 'view'])
            self.assertIsNone(message['action_required'])     # a beat asks for nothing
            beat = message['beat']
            self.assertIn(beat['v'], (1, 2))
            self.assertIn(beat['kind'], ('move', 'sendout', 'text'))
            self.assertEqual(message['log'], '\n'.join(self._told(beat)))
            # what the window is set to along the beat (``PageView``: batch 4h of the refactor): one entry for each
            # cue of the beat's plan (``ui/fx_plan.plan``), a view model where the beat sets the window -- it asks
            # for nothing, so the prompt waits or says how the battle stands -- and None elsewhere
            cues = message['cues']
            self.assertEqual(len(cues), len(fx_plan.plan(beat, None, 1)['cues']))
            self.assertTrue(all(at is None or (sorted(at) == sorted(message['view'])
                                               and at['prompt']['kind'] in ('waiting', 'won', 'lost')) for at in cues),
                            [(at or {}).get('prompt') for at in cues])
            for part in beat['parts']:
                if 'lines' in part:
                    self.assertEqual([it[0] for it in part['lines']][:1], ['log'] if part['lines'] else [])
                    continue
                steps.add(part['kind'])
                self.assertIn(part['kind'], ('move', 'sendout', 'withdraw', 'faint', 'other'))
                if part['kind'] == 'other':
                    self.assertTrue(part['user'] is None or part['user'][0] in ('my', 'foe'),
                                    part)      # the weather is told of nobody: played on the whole field
                else:
                    self.assertIn(part['user'][0], ('my', 'foe'))
                self.assertTrue(part['target'] is None or part['target'][0] in ('my', 'foe'))
                if part['kind'] == 'move':
                    # the other side's Pokémon on the field is the target -- unless the move's data says it is made
                    # on the user itself (Slack Off, Protect; the engine's own rule, Utils.resolve_move): then
                    # the user is, and the clip is played on it alone
                    self.assertEqual(part['target'][0] == part['user'][0],
                                     Moves.get(part['move'], {}).get('target') in ('self', 'allySide'), part)
                    key = part['move']
                    self.assertTrue(part['clip'] is None or part['clip'] in (catalog['moves'][key]['move'],
                                                                             catalog['moves'][key].get('opp')))
                elif part['clip']:
                    self.assertTrue(part['clip'].startswith('fx:') or part['clip'] in catalog['clips'], part['clip'])
                if part['clip'] and not part['clip'].startswith('fx:'):
                    clips.add(part['clip'])
                for when in ('start', 'hit', 'end'):
                    for item in part[when]:
                        if item[0] == 'hp':
                            self.assertEqual(len(item), 4)
                            self.assertIn(item[1], ('my', 'foe'))
        # a move came out, one fainted, moves were played with clips of the catalog and without
        self.assertTrue({'sendout', 'withdraw', 'faint', 'move'} <= steps, steps)
        self.assertTrue(clips <= set(catalog['clips']), clips - set(catalog['clips']))
        self.assertTrue(any(clip.startswith('move:') for clip in clips), clips)
        # every message carries what the window shows of it and the prompts of the moments between (``PageView``:
        # batch 4h of the refactor), and a beat its cues: a beat that tells of HP sets the window at its cue, a
        # beat that tells of none (a status move, the lines of a round) at none
        self.assertTrue(all(sorted(m) == ['action_required', 'kind', 'log', 'prompts', 'state', 'view']
                            for m in got if 'beat' not in m))
        told = [sum(1 for at in m['cues'] if at is not None) for m in beats]
        self.assertGreater(sum(told), 0)
        # what the page was sent from the first Pokémon on is the battle's own log (``Game.log_text``,
        # which begins there), line for line, as without animations
        shown = ''.join(m['log'] + '\n' for m in got if m['log'])     # a question carries no line
        self.assertTrue(shown.endswith(game.log_text), (shown[-300:], game.log_text[-300:]))
        # the last message is the end, as ever
        self.assertEqual(got[-1]['action_required'], Signal.End)

    def test_every_move_the_preset_teams_carry_has_a_clip(self):
        """The catalog the page is served: a clip for every move the preset teams carry, written as they
        write it (stage B of docs/plans/BATTLE_ANIMATION.md stops here)."""
        if self.web.fx() is None:                      # what the server looks at, as the test above
            self.skipTest('the assets carry no animations (resource/assets/fx)')
        status, _, body = _http(self.web.port, '/assets/fx/index.json')
        index = json.loads(body)
        from tools.anim_import import preset_spellings
        spellings = preset_spellings()
        self.assertGreaterEqual(len(spellings), 290)
        self.assertEqual(sorted((spelling, key) for spelling, key in spellings.items() if key not in index['moves']), [])
        # what it names is served: every fiftieth clip with its sheet
        for ident, info in list(sorted(index['clips'].items()))[::50]:
            for path in (info['file'], info['sheet']):
                if path:
                    status, _, body = _http(self.web.port, '/assets/fx/' + path)
                    self.assertEqual(status, 200, path)
            self.assertLess(info['hit'], info['n'], ident)

    def test_what_an_animated_page_keeps_is_a_replay(self):
        """The page keeps every message as the snapshot of a replay, a beat with it when there is one
        (web/battle.js).  What it keeps for a battle, saved and opened through the server, is that replay:
        its beats as they were sent."""
        if self.web.fx() is None:
            self.skipTest('the assets carry no animations (resource/assets/fx)')
        self.web.replays_dir = tempfile.mkdtemp()    # the save lands here, not in the repository (pending issue 133)
        self.addCleanup(shutil.rmtree, self.web.replays_dir, True)
        page = self.page()
        page.send({'kind': 'watch', 'on': True})
        self._start(page)
        got = self._played(page)
        kept = [{'state': m['state'], 'action_required': m['action_required'], 'log': m['log']} for m in got]
        for snap, message in zip(kept, got):
            if 'beat' in message:
                snap['beat'] = message['beat']
        status, _, body = _json_post(self.web.port, '/api/replay/save', {'snapshots': kept})
        self.assertEqual(status, 200, body)
        with open(json.loads(body)['path'], 'rb') as f:
            written = f.read()
        status, _, body = _http(self.web.port, '/api/replay/open', 'POST', written)
        back = json.loads(body)['snapshots']
        self.assertEqual((status, back), (200, kept))
        self.assertGreater(sum(1 for snap in back if 'beat' in snap), 10)
        self.assertTrue(all('beat' not in snap for snap in back if snap['action_required'] is not None))  # a question carries no beat

    def test_a_page_that_stops_animating_gets_events_again(self):
        page = self.page()
        page.send({'kind': 'watch', 'on': True})
        self._start(page)
        asked = self._lead(page)                        # the opening lines came in a beat
        page.send({'kind': 'watch', 'on': False})
        page.send(_pick(asked['state'], asked['action_required']))
        end = time.time() + 150
        asked, seen = 0, 0
        while time.time() < end:
            message = page.recv(10)
            self.assertIsNotNone(message, 'the server fell silent')
            seen += 1
            self.assertNotIn('beat', message)
            if message['action_required'] == Signal.End:
                break
            if message['action_required'] in ASK:
                asked += 1
                page.send(_pick(message['state'], message['action_required']))
        else:
            self.fail('the battle did not get to an end in time')
        self.assertGreater(seen, 20)
        self.assertGreater(asked, 0)
        self.assertFalse(self.battles[0]._watching)
        self.assertIsNone(self.battles[0].game.log.beats)

    def test_the_files_of_the_animations_are_served(self):
        fx = os.path.join(ROOT, 'resource', 'assets', 'fx')
        if self.web.fx() is None:                      # what the server looks at, as the test above
            self.skipTest('the assets carry no animations (resource/assets/fx)')
        status, _, body = _http(self.web.port, '/api/config')
        self.assertEqual((status, json.loads(body)['fx']), (200, True))
        status, headers, body = _http(self.web.port, '/assets/fx/index.json')
        self.assertEqual((status, headers['content-type']), (200, 'application/json; charset=utf-8'))
        self.assertIn('max-age', headers['cache-control'])
        index = json.loads(body)
        clip = index['clips']['move:earthquake']
        sheet = clip['sheet']
        for path, kind in ((clip['file'], 'application/json; charset=utf-8'), (sheet, 'image/png'),
                          ('planes/pras-earthquake-bg.png', 'image/png')):
            status, headers, body = _http(self.web.port, '/assets/fx/' + path)
            self.assertEqual((status, headers['content-type']), (200, kind), path)
            self.assertGreater(len(body), 100)
        status, _, body = _http(self.web.port, '/assets/fx/' + clip['file'])     # the file itself, as it is
        with open(os.path.join(fx, clip['file']), 'rb') as f:
            self.assertEqual(body, f.read())
        sounds = sorted(name for name in os.listdir(os.path.join(fx, 'se')))
        status, headers, body = _http(self.web.port, '/assets/fx/se/' + sounds[0])
        self.assertEqual(status, 200)
        self.assertTrue(headers['content-type'].startswith('audio/'), headers['content-type'])
        # nothing else under fx/ is: not by another name, not outside it
        for path in ('clips/Move:Earthquake.json', 'clips/move-earthquake.json/', 'sheets/' + sheet.split('/')[1][:-4] + '.gif',
                     'se/nothing.wav', 'index.json/', 'CREDITS.md', 'clips/../index.json', '../../main/web_server.py'):
            status, _, _ = _http(self.web.port, '/assets/fx/' + path)
            self.assertEqual(status, 404, path)


class _Clock(object):
    """The play queue's ``later`` for a test of the page's channels (``session/play.py``): what the queue asks for is
    run when the test turns the clock, and what was asked for before the queue moved on is not run."""

    def __init__(self):
        self.jobs, self.now, self.waits = [], 0.0, []

    def later(self, seconds, run):
        self.jobs.append((seconds, run))

    def turn(self, queue):
        """One step of the clock: the seconds it was turned for, None when nothing is asked for."""
        while self.jobs:
            seconds, run = self.jobs.pop(0)
            if run.token != queue.token:
                continue
            self.now += seconds
            self.waits.append(seconds)
            run()
            return seconds
        return None


class _Page(object):
    """What a channel sends its page: every frame with when it was sent, on which thread, and how often the session
    had been told of an ask by then (``told``, counted by the test)."""

    def __init__(self):
        self.sent, self.told, self._lock = [], 0, threading.Lock()

    def send(self, opcode, payload):
        with self._lock:
            self.sent.append((time.perf_counter(), threading.current_thread().name, json.loads(payload.decode('ascii')),
                              self.told))
        return True

    def send_json(self, message):
        return self.send(web_server._WebSocket.TEXT, json.dumps(message).encode('ascii'))

    def frames(self):
        return [frame for _, _, frame, _ in self.sent]

    def said(self):
        """``(kind, log, text, asked)`` of every frame sent, a log cut to 34 characters."""
        return [(frame.get('kind'), (frame.get('log') or '')[:34], frame.get('text'), frame.get('action_required'))
                for frame in self.frames()]


class ThePageIsPlayedItsBattle(unittest.TestCase):
    """The page's two channels play what they are told at the page's pace (``session/play.py``; stage 4, batch 4j of
    the refactor).  The engine of a battle against the computer no longer waits between its lines nor for a beat to
    be shown: it tells the page's seat a whole step at once, and ``LocalBattle`` sends the page one message after
    another -- an ask told to the session as it is sent, so that the page's answer counts from then and not before --,
    and what it still holds is sent at once when the game is given up.  Online, the game server sends a step at once
    and ``OnlineLink`` paces it: a line of the server and ``closed`` go right after what came before.  No socket: the
    page is a stand-in that keeps what it is sent.  With the clock of the test in place of a channel's ticker nothing
    is sent until the test turns it; with the ticker, the frames are timed."""

    SEED = 20261211        # the engine's generator seeded before the tier is dealt: the computer's team is always the same
    OPENED = [('game', 'The game between Satoshi and BJK s', None, None),
              ('game', "Satoshi's Pokémon: Groudon-Primal/", None, None),
              ('game', "BJK's Pokémon: Magikarp/Magikarp/M", None, None)]
    LEAD_STEP = [('game', 'Satoshi sent out Necrozma-Dusk-Man', None, None), ('game', 'BJK sent out Magikarp!', None, None),
                 ('game', '\nRound 1', None, None)]

    def setUp(self):
        self.page = _Page()
        self.web = SimpleNamespace(log=lambda text: None, fx=lambda: None)

    def battle(self, one, latency):
        """A battle of the page's ``LocalBattle`` ``one`` against the random computer, its lines ``latency`` apart,
        played by the session as ``LocalBattle.start_local_battle`` plays one; each time the session is told the page
        was sent an ask is counted (``_Page.told``).  The battle is stopped when the test ends."""
        import random
        from session import match
        from tests.test_engine_turn import FODDER
        with _quiet():
            game = Game(mode='1p', ai_level='random')
        game.log.set_latency(latency)
        game.players[1].apply_team_choice(SimpleNamespace(mode='text', showdown_text=FODDER, preset_id=None, tier=None))
        give_tier = game.give_tier

        def seeded():
            random.seed(self.SEED)
            give_tier()
        game.give_tier = seeded
        game.set_client(web_server._Sink())
        game.set_client(one)
        session = match.play(game, ended=[None, one._ended])
        self.addCleanup(game.shutdown_and_join, 30)
        ask_shown = game.session.ask_shown

        def told(seat):
            self.page.told += 1
            ask_shown(seat)
        game.session.ask_shown = told
        return game, session

    def pending(self, session, kind=None):
        """The session's battle waits for an answer (to a request of ``kind``)."""
        battle = getattr(session, 'battle', None)
        return battle is not None and battle.pending is not None and (kind is None or battle.pending.kind == kind)

    def turned(self, queue, clock):
        """One turn of the clock: the seconds it was turned for, and what the channel sent with it."""
        sent = len(self.page.sent)
        return clock.turn(queue), self.page.said()[sent:]

    def lead_asked(self):
        return len([frame for frame in self.page.frames() if frame['action_required'] == Signal.Switch]) == 1

    def test_the_engine_goes_ahead_the_page_s_answer_counts_from_the_ask_sent_to_it_and_a_give_up_shows_all_at_once(self):
        clock = _Clock()
        one = web_server.LocalBattle(self.web, self.page)
        one._play._later = clock.later                      # the clock of the test instead of the ticker
        self.assertFalse(one._ticker.alive)
        game, session = self.battle(one, latency=0.2)
        self.assertTrue(_until(lambda: self.pending(session, 'lead') and one._play.waiting == 4),
                        'the battle did not begin')
        self.assertEqual((len(self.page.sent), one._play.waiting, one._play._pending), (0, 4, True))    # told all, sent none
        one.answer(SWITCH, 1)                               # before the ask was sent to the page: it counts for nothing
        self.assertEqual((len(self.page.sent), one._play.waiting), (0, 4))
        self.assertEqual([self.turned(one._play, clock) for _ in range(4)],
                         [(0.0, [self.OPENED[0]]), (0.2, [self.OPENED[1]]), (0.2, [self.OPENED[2]]),
                          (0.2, [('game', '', None, Signal.Switch)])])
        self.assertEqual([sent[3] for sent in self.page.sent], [0, 0, 0, 1])           # the session told as the ask was sent, not before
        self.assertEqual((session.request_of(1), sorted(self.page.frames()[3])),
                         (1, ['action_required', 'kind', 'log', 'prompts', 'state', 'view']))
        one.answer(SWITCH, 1)
        self.assertTrue(_until(lambda: self.pending(session, 'turn') and one._play.waiting == 4),
                        'the step of the lead was not played')
        self.assertEqual((len(self.page.sent), one._play.waiting, session.request_of(1)), (4, 4, None))   # the engine is ahead
        one.request_surrender()
        self.assertTrue(_until(lambda: not session.running and one._play.waiting == 1), 'the battle did not end')
        self.assertEqual((len(self.page.sent), one._play.waiting, session.outcome.kind), (4, 1, 'surrender'))
        self.assertEqual(self.turned(one._play, clock), (          # the step, the line and the end: sent at once, in order
            0.0, self.LEAD_STEP + [('game', '', None, Signal.Move), ('game', 'BJK surrendered!', None, None),
                                   ('game', '', None, Signal.End)]))
        self.assertEqual((self.turned(one._play, clock), clock.turn(one._play)), ((0.2, []), None))
        self.assertEqual(self.page.frames()[-1]['state']['loser'], names[1])
        self.assertEqual({sent[1] for sent in self.page.sent}, {threading.current_thread().name})
        one.close()
        self.assertEqual((one.game, one._ticker.alive, one._play.put((b'{}', False)), len(self.page.sent)),
                         (None, False, False, 10))

    def test_the_page_that_goes_away_is_sent_nothing_more_and_its_battle_stops(self):
        clock = _Clock()
        one = web_server.LocalBattle(self.web, self.page)
        one._play._later = clock.later
        game, session = self.battle(one, latency=0.2)
        self.assertTrue(_until(lambda: self.pending(session, 'lead') and one._play.waiting == 4),
                        'the battle did not begin')
        for _ in range(4):
            clock.turn(one._play)                           # the opening and the lead are sent
        one.answer(SWITCH, 1)
        self.assertTrue(_until(lambda: self.pending(session, 'turn') and one._play.waiting == 4),
                        'the step of the lead was not played')
        self.assertEqual((len(self.page.sent), one._play.waiting, session.running), (4, 4, True))
        one.close()                                         # the page went away (the thread that served it calls this)
        self.assertEqual((one.game, one._play.waiting, one._play.closed, one._ticker.alive, session.running,
                          len(self.page.sent), session.outcome.kind), (None, 0, True, False, False, 4, 'cancelled'))
        self.assertIsNone(clock.turn(one._play))
        self.assertEqual(len(self.page.sent), 4)

    def test_the_page_is_sent_what_it_is_told_at_the_pace_by_the_channel_s_own_thread(self):
        one = web_server.LocalBattle(self.web, self.page)
        game, session = self.battle(one, latency=0.05)
        self.assertTrue(_until(lambda: self.lead_asked() and self.page.told == 1, 30),
                        'the page was not asked for its lead')
        self.assertEqual([(kind, action) for kind, _, _, action in self.page.said()],
                         [('game', None)] * 3 + [('game', Signal.Switch)])
        self.assertEqual((self.page.frames()[0]['log'], self.page.frames()[-1]['state']['round']), (OPENING, 0))
        self.assertEqual({sent[1] for sent in self.page.sent}, {'web-pve'})
        at = [sent[0] for sent in self.page.sent]
        self.assertTrue(all(later - sooner >= 0.04 for sooner, later in zip(at, at[1:])), at)     # the game's pace, never shorter
        self.assertEqual(session.request_of(1), session.battle.pending.id)      # the answer counts from the ask the page was sent
        self.assertTrue(one._ticker.alive)
        one.close()
        self.assertEqual((one.game, one._ticker.alive, session.running, one._play.put((b'{}', False))),
                         (None, False, False, False))

    def test_online_the_link_paces_the_game_s_messages_and_a_line_of_the_server_goes_right_after_what_came_before(self):
        from tests.test_ui_presenter import _state
        clock = _Clock()
        link = web_server.OnlineLink(self.web, self.page)
        link._play._later = clock.later
        state, pace = _state(), web_server.LATENCY
        link._deal([{'type': 'events', 'seq': 1, 'state': state, 'log': 'Round 1'},
                    {'type': 'request', 'seq': 2, 'state': state, 'request': {'id': 3, 'kind': 'move'}},
                    {'type': 'notice', 'text': 'a line of the server'},
                    {'type': 'events', 'seq': 3, 'state': state, 'log': ''}])
        self.assertEqual((len(self.page.sent), link._play.waiting, link._ticker.alive), (0, 4, False))   # the server sends a step at once
        self.assertEqual([self.turned(link._play, clock) for _ in range(5)], [
            (0.0, [('game', 'Round 1', None, None)]), (pace, [('game', '', None, Signal.Move)]),
            (pace, [('text', '', 'a line of the server', None)]), (0.0, [('game', '', None, None)]), (pace, [])])
        self.assertEqual((sorted(self.page.frames()[0]), sorted(self.page.frames()[2])),
                         (['action_required', 'kind', 'log', 'prompts', 'state', 'view'], ['kind', 'text']))
        class Line(object):
            """What ``_pump`` needs of the socket to the game server: at its end, nothing more to read."""
            def recv(self, n):
                return b''

            def close(self):
                pass
        session = SimpleNamespace(sock=Line(), report=True)   # the game server went away
        link._tcp = session
        link._pump(session)
        self.assertEqual((link._tcp, link._play.waiting), (None, 1))   # its end is news for the page, behind what was held
        self.assertEqual(self.turned(link._play, clock), (0.0, [('closed', '', None, None)]))
        self.assertEqual(self.turned(link._play, clock), (0.0, []))      # what closes that entry: nothing behind it
        self.assertIsNone(clock.turn(link._play))
        link.close()
        self.assertEqual((link._ticker.alive, link._play.put(b'{"kind": "game"}'), len(self.page.sent)), (False, False, 5))

    def test_the_page_is_sent_a_beat_and_the_next_waits_for_its_presented(self):
        """A beat holds the next message back until the page says it showed it (``presented``), and at most for the
        beat's own length and a moment more: what the battle used to wait for itself until batch 4j."""
        from session.play import GRACE
        from tests.test_ui_presenter import _state
        beat = {'v': 1, 'kind': 'text', 'parts': [{'lines': [['log', 'Round 3'], ['log', 'a line of the beat']]}]}
        for shown in (False, True):
            self.page, clock = _Page(), _Clock()
            one = web_server.LocalBattle(self.web, self.page)
            one._play._later = clock.later
            one.set_game(SimpleNamespace(beat_seconds=lambda how: 30.0, log=SimpleNamespace(latency=0.2), session=None))
            one.recv_msg({'state': _state(), 'log': 'Round 3\na line of the beat', 'action_required': None, 'beat': beat})
            one.recv_msg({'state': _state(), 'log': 'after the beat', 'action_required': None})
            self.assertEqual((len(self.page.sent), one._play.waiting), (0, 2))
            self.assertEqual(self.turned(one._play, clock), (0.0, [('game', 'Round 3\na line of the beat', None, None)]))
            self.assertEqual((sorted(self.page.frames()[0]), self.page.frames()[0]['beat']),
                             (['action_required', 'beat', 'cues', 'kind', 'log', 'prompts', 'state', 'view'], beat))
            if shown:
                one.presented()                             # the page's player is done with it
            self.assertEqual(self.turned(one._play, clock),
                             (0.0 if shown else 30.0 + GRACE, [('game', 'after the beat', None, None)]))
            self.assertEqual((self.turned(one._play, clock), one._play.waiting), ((0.2, []), 0))

    def test_online_the_frames_are_sent_at_the_pace_by_the_link_s_own_thread(self):
        from tests.test_ui_presenter import _state
        link = web_server.OnlineLink(self.web, self.page)
        link._deal([{'type': 'events', 'seq': 1, 'state': _state(), 'log': 'Round 1'},
                    {'type': 'events', 'seq': 2, 'state': _state(), 'log': ''},
                    {'type': 'notice', 'text': 'a line of the server'}])
        link._tell({'kind': 'closed'}, pace=0)
        self.assertTrue(_until(lambda: len(self.page.sent) == 4, 10), 'the page was not sent everything')
        self.assertEqual(self.page.said(), [('game', 'Round 1', None, None), ('game', '', None, None),
                                           ('text', '', 'a line of the server', None), ('closed', '', None, None)])
        self.assertEqual({sent[1] for sent in self.page.sent}, {'web-online'})
        at = [sent[0] for sent in self.page.sent]
        self.assertTrue(all(later - sooner >= 0.16 for sooner, later in zip(at, at[1:3])), at)    # a game message holds the queue for the pace
        self.assertTrue(at[3] >= at[2], at)                     # ... and what is not a game message waits only for its turn
        link.close()
        self.assertFalse(link._ticker.alive)


class NoQtDependencyTests(unittest.TestCase):
    """Pending issue 165: ``app.web_server`` must import and serve ``/api/config``,
    ``/api/presets`` and ``/api/team/preview`` in a fresh interpreter with PyQt5 blocked."""

    def test_web_server_imports_and_serves_without_pyqt5(self):
        import subprocess
        code = (
            "import json, sys, urllib.request\n"
            "class _BlockQt:\n"
            "    def find_spec(self, name, path, target=None):\n"
            "        if name == 'PyQt5' or name.startswith('PyQt5.'):\n"
            "            raise ModuleNotFoundError(\"No module named 'PyQt5'\")\n"
            "sys.meta_path.insert(0, _BlockQt())\n"
            "import app.web_server as ws\n"
            "srv = ws.WebServer(web_host='127.0.0.1', web_port=0)\n"
            "srv.start()\n"
            "try:\n"
            "    port = srv.port\n"
            "    cfg = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}/api/config').read())\n"
            "    presets = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}/api/presets').read())\n"
            "    req = urllib.request.Request(f'http://127.0.0.1:{port}/api/team/preview',\n"
            "        data=json.dumps({'text': 'bad'}).encode(), headers={'Content-Type': 'application/json'})\n"
            "    prev = json.loads(urllib.request.urlopen(req).read())\n"
            "    assert len(cfg['preset_tags']) > 0 and len(presets) == 500 and prev['check']['status'] == 'invalid'\n"
            "finally:\n"
            "    srv.stop()\n"
        )
        proc = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)


if __name__ == '__main__':
    unittest.main()
