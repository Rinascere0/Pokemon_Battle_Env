# -*- coding: utf-8 -*-
"""The battle window in a browser: ``web/`` is the page and this module serves it.

One HTTP port carries three things:

* **The page**: the files of ``web/`` and the art of ``resource/assets/`` (sprites,
  switch icons, the backdrop).  ``web/`` is a port of ``main/client_ui.py``.
* **``/ws/online``**: a WebSocket that stands in for the desktop client's TCP socket.
  The page speaks JSON; every message is checked here, written in the wire format of
  ``main/server.py`` and sent to the game server over TCP.  Nothing in the game server
  knows the difference, so a browser and a desktop client meet in the same queue under
  the same accounts, and the reconnect of the one is the reconnect of the other.
* **``/ws/pve``**: a battle against the computer.  The engine cannot run in a browser,
  so the battle is played on this machine by ``Game(mode='1p')``, the way
  ``Client.start_local_battle`` plays it in the desktop client.

Four small HTTP endpoints do what the dialogs of the desktop client do in Python:
parsing and previewing a team (``/api/team/preview``, ``/api/team/check``), saving a
replay in the format of the desktop client (``/api/replay/save``) and opening one
(``/api/replay/open``).

Only the standard library is needed.  ``python main/web_server.py`` serves the page
together with the game server and without a window; the server window of
``main/server.py`` starts one as well.  ``tests/test_web_server.py`` drives this module.
"""
import os
import sys

if __package__ in (None, ''):
    # Run by its path (python main/web_server.py): a script gets its own directory first on
    # sys.path, and the modules below are imported from the repository root.
    _HERE = os.path.dirname(os.path.abspath(__file__))
    _ROOT = os.path.dirname(_HERE)
    sys.path[:] = [_ROOT] + [path for path in sys.path
                             if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(_HERE)]

import argparse
import ast
import base64
import binascii
import codecs
import contextlib
import gzip
import hashlib
import io
import json
import os
import pickle
import re
import signal
import socket
import struct
import threading
import time
import zipfile
from datetime import datetime
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from lib.const import Color, WeatherNames, names, upper_stat
from lib.read_team import (
    TIERS, TIER_LABELS, TeamParseError, legality_errors, list_preset_team_ids, parse_team_sheet,
    preset_team_path,
)
from main.game import AI_LEVELS, Game
from main.team_selection import (
    AI_LEVEL_LABELS, TeamChoice, describe_team,
)

DEFAULT_WEB_PORT = 8080          # the page; 12345 stays the game server's (main/server.py)
DEFAULT_GAME_PORT = 12345
# A battle against the computer is played on this machine, with a set of threads of its
# own, and the reading AI takes seconds to decide: a limit keeps a few visitors from
# owning the machine.
DEFAULT_MAX_PVE = 8

MAX_TEAM_TEXT = 256 * 1024       # bytes of Showdown text accepted as a team
MAX_REPLAY_BYTES = 64 * 1024 * 1024
_MAX_WS_FRAME = 1024 * 1024
_TCP_TIMEOUT = 5                 # seconds to reach the game server

_WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
_STATIC_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.png': 'image/png',
    '.gif': 'image/gif',
    '.ico': 'image/x-icon',
    '.svg': 'image/svg+xml',
}
# Sprite files carry '.', apostrophes and a '%' (mr.-mime, farfetch’d, zygarde-10%).
_SPRITE_NAME = re.compile(r"[A-Za-z0-9.'’%\-]+\.gif\Z")
_ICON_NAME = re.compile(r'[a-z0-9]+\.png\Z')
_PRESET_WIRE = re.compile(r'PRESET\|\d{1,9}\Z')
# RANDOM|tier, and TEXT|base64 or TEXT|tier|base64 (TeamChoice.to_wire): the tier is one of
# TIERS, as the game server reads it; base64 holds no '|', so the two forms cannot be confused
_RANDOM_WIRE = re.compile(r'RANDOM\|([a-z]+)\Z')
_TEXT_WIRE = re.compile(r'TEXT\|(?:([a-z]+)\|)?([A-Za-z0-9+/=\r\n]+)\Z')


def _project_root():
    """Where ``web/``, ``resource/``, ``team/`` and ``replays/`` are: the repository."""
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def lan_ip():
    """The address other machines can reach this one on, as well as it can be told."""
    try:
        with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as s:
            s.connect(('10.255.255.255', 1))       # picks a route only: nothing is sent
            return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'


def valid_snapshots(data):
    """Whether ``data`` is a replay: what ``Client_UI._validate_replay_snapshots`` accepts."""
    if not isinstance(data, list) or not data:
        return False
    for snap in data:
        if not isinstance(snap, dict) or 'state' not in snap:
            return False
    return True


MAX_REPLAY_NODES = 8000000          # a battle of 400 moves holds about a million


def count_nodes(data, limit=None):
    """How many values ``data`` holds, a shared one counted as often as it is met; ValueError
    past ``limit`` (``MAX_REPLAY_NODES`` unless given).  A pickle may say "the same list" a
    thousand times, and the JSON the page gets then repeats it a thousand times."""
    if limit is None:
        limit = MAX_REPLAY_NODES
    count = 0
    stack = [data]
    while stack:
        value = stack.pop()
        count += 1
        if count > limit:
            raise ValueError('the replay holds more than %d values' % limit)
        if type(value) is dict:
            stack.extend(value.keys())
            stack.extend(value.values())
        elif type(value) in (list, tuple):
            stack.extend(value)
    return count


class ReplayUnpickler(pickle.Unpickler):
    """Reads a replay file without running anything in it.

    A replay holds plain data only (dicts, lists, strings, numbers), and plain data
    needs no class to be loaded.  A file that asks for one is not a replay but code,
    and a replay opened through ``/api/replay/open`` comes from whoever is browsing.
    """

    def find_class(self, module, name):
        raise pickle.UnpicklingError('replay files hold plain data only (%s.%s)' % (module, name))

    def persistent_load(self, pid):
        raise pickle.UnpicklingError('replay files hold plain data only')


def team_wire_problem(wire):
    """Why ``wire`` cannot be passed on as a team (the form of ``TeamChoice.to_wire``), else None.

    The setup dialog of the desktop client has checked the team by the time it is sent;
    a page could send anything, and the game server hands what it reads to the engine.
    """
    if not isinstance(wire, str):
        return 'the team is missing'
    wire = wire.strip()
    if wire.upper() == 'RANDOM' or _PRESET_WIRE.match(wire):
        return None
    match = _RANDOM_WIRE.match(wire)
    if match:
        return None if match.group(1) in TIERS else 'there is no such tier'
    match = _TEXT_WIRE.match(wire)
    if not match:
        return 'the team is not in the wire form'
    if match.group(1) is not None and match.group(1) not in TIERS:
        return 'there is no such tier'
    try:
        text = base64.b64decode(match.group(2), validate=True).decode('utf-8')
    except (binascii.Error, UnicodeDecodeError):
        return 'the team text is not valid'
    if len(text) > MAX_TEAM_TEXT:
        return 'the team text is too long'
    try:
        parse_team_sheet(text)
    except TeamParseError as e:
        return str(e)
    return None


def connect_error(e):
    """What the desktop client shows when ``connectToHost`` fails (``errorString``)."""
    if isinstance(e, socket.timeout):
        return 'Network operation timed out'
    if isinstance(e, socket.gaierror):
        return 'Host not found'
    return 'Connection refused'


def _is_int(value):
    return type(value) is int             # not bool, which is an int in Python


# ---------------------------------------------------------------------------
# WebSocket (RFC 6455): one accepted connection
# ---------------------------------------------------------------------------

class _Idle(Exception):
    """Nothing has arrived for a while: the peer may be gone."""


class _Gone(Exception):
    """The peer closed the connection."""


class _WebSocket(object):
    TEXT, BINARY, CLOSE, PING, PONG = 0x1, 0x2, 0x8, 0x9, 0xA

    def __init__(self, sock, leftover, wfile, idle_seconds=120):
        self._sock = sock
        self._wfile = wfile
        self._buf = leftover
        self._lock = threading.Lock()          # one frame on the wire at a time
        self.alive = True
        sock.settimeout(idle_seconds)

    def send(self, opcode, payload):
        """Put one frame on the wire.  False once the connection is gone."""
        with self._lock:
            if not self.alive:
                return False
            try:
                self._wfile.write(frame(opcode, payload))
                return True
            except OSError:
                self.alive = False
                return False

    def send_json(self, message):
        return self.send(self.TEXT, json.dumps(message).encode('ascii'))

    def close(self, code=1000, reason=''):
        """End the connection; safe from any thread, also while ``messages`` waits."""
        self.send(self.CLOSE, struct.pack('>H', code) + reason.encode('utf-8')[:120])
        self.alive = False
        try:
            self._sock.shutdown(socket.SHUT_RDWR)             # wakes a waiting recv()
        except OSError:
            pass

    def messages(self):
        """Yield ``(opcode, bytes)`` of every text and binary message until the peer goes."""

        def fill(n):
            while len(self._buf) < n:
                try:
                    chunk = self._sock.recv(65536)
                except socket.timeout:
                    if not self._buf:
                        raise _Idle()
                    raise _Gone()            # a frame cut in half for this long is dead
                if not chunk:
                    raise _Gone()
                self._buf += chunk
            data, self._buf = self._buf[:n], self._buf[n:]
            return data

        misses = 0
        parts, kind = [], None
        try:
            while True:
                try:
                    head = fill(2)
                except _Idle:
                    # Ask whether the peer is still there; three unanswered pings end it.
                    misses += 1
                    if misses >= 3 or not self.send(self.PING, b''):
                        return
                    continue
                misses = 0
                fin, opcode = head[0] & 0x80, head[0] & 0x0F
                length = head[1] & 0x7F
                if length == 126:
                    length = struct.unpack('>H', fill(2))[0]
                elif length == 127:
                    length = struct.unpack('>Q', fill(8))[0]
                if length > _MAX_WS_FRAME:
                    return
                if head[1] & 0x80:                             # what a browser sends is masked:
                    key = fill(4)                              # the key comes first, then the payload
                    payload = unmask(fill(length), key)
                else:
                    payload = fill(length)
                if opcode == self.CLOSE:
                    self.send(self.CLOSE, payload[:2])
                    return
                if opcode == self.PING:
                    self.send(self.PONG, payload)
                    continue
                if opcode == self.PONG:
                    continue
                if opcode in (self.TEXT, self.BINARY):
                    parts, kind = [payload], opcode
                elif opcode == 0 and parts:
                    parts.append(payload)                     # a continuation
                else:
                    continue
                if fin:
                    yield kind, b''.join(parts)
                    parts, kind = [], None
        except (_Gone, OSError, ValueError):
            return
        finally:
            self.alive = False


def frame(opcode, payload):
    """One unmasked frame to send; ``tests/test_web_server.py`` uses it for its own client."""
    head = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack('>H', n)
    else:
        head += bytes([127]) + struct.pack('>Q', n)
    return head + payload


def unmask(payload, mask):
    if not payload:
        return payload
    n = len(payload)
    key = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(payload, 'big') ^ int.from_bytes(key, 'big')).to_bytes(n, 'big')


def _ws_accept(key):
    return base64.b64encode(hashlib.sha1((key + _WS_GUID).encode('ascii')).digest()).decode('ascii')


# ---------------------------------------------------------------------------
# /ws/online: the browser's socket to the game server
# ---------------------------------------------------------------------------

class OnlineLink(object):
    """One page connected to the game server, as ``main.client.Client`` is one window's.

    What the page sends: ``login`` (user name, password, team), ``action``, ``surrender``,
    ``rematch`` and ``disconnect``.  What it gets back: ``open``, ``error`` and ``closed``
    for the connection itself, ``text`` for a message of the server that is not a game
    state (a wrong password, a line the operator typed), and ``game`` for a state.
    """

    def __init__(self, web, ws):
        self._web = web
        self._ws = ws
        self._tcp = None                      # the _TcpSession to the game server
        self._lock = threading.Lock()

    def run(self):
        for opcode, payload in self._ws.messages():
            if opcode != _WebSocket.TEXT:
                continue
            try:
                message = json.loads(payload.decode('utf-8'))
            except (UnicodeDecodeError, ValueError):
                continue
            if isinstance(message, dict):
                self._handle(message)

    def close(self):
        self._disconnect()

    # ---- what the page sends -------------------------------------------------

    def _handle(self, message):
        kind = message.get('kind')
        if kind == 'login':
            self._login(message)
        elif kind == 'action':
            self._action(message)
        elif kind == 'surrender':
            self._to_game('__SURRENDER__')
        elif kind == 'rematch':
            wire = message.get('team')
            problem = team_wire_problem(wire) if wire is not None else None
            if problem is None:
                self._to_game('__REMATCH__|TEAM|' + (wire.strip() if wire else 'RANDOM'))
        elif kind == 'disconnect':
            self._disconnect()

    def _login(self, message):
        with self._lock:
            if self._tcp is not None:
                return
        username, password, wire = message.get('username'), message.get('password'), message.get('team')
        # '$' separates the fields of the login line and '|TEAM|' ends the password
        # (Server._parse_login_payload).  The desktop client sends them unchecked and the
        # server then reads a user name that was never typed.
        if not isinstance(username, str) or not username.strip() or '$' in username or len(username) > 64:
            problem = 'the user name is empty, too long or holds a "$"'
        elif not isinstance(password, str) or '$' in password or '|TEAM|' in password or len(password) > 256:
            problem = 'the password holds a "$" or "|TEAM|", or is too long'
        else:
            problem = team_wire_problem(wire)
        if problem is not None:
            self._ws.send_json({'kind': 'error', 'text': problem})
            return
        try:
            tcp = socket.create_connection((self._web.game_host, self._web.game_port), _TCP_TIMEOUT)
        except OSError as e:
            self._ws.send_json({'kind': 'error', 'text': connect_error(e)})
            return
        tcp.settimeout(None)
        session = _TcpSession(tcp)
        with self._lock:
            self._tcp = session
        pump = threading.Thread(target=self._pump, args=(session,), name='web-online-link')
        pump.daemon = True
        pump.start()
        self._ws.send_json({'kind': 'open'})
        # what Client.on_connected sends, down to the characters
        self._to_game('$%s$%s|TEAM|%s' % (username.strip(), password, wire.strip()))

    def _action(self, message):
        action_type, item = message.get('type'), message.get('item')
        # Whole numbers only.  The game server hands what it reads to eval()
        # (PENDING_ISSUES 72): so nothing a page sends becomes anything but a move.
        if not (_is_int(action_type) and _is_int(item) and 0 <= action_type <= 4 and 0 <= item <= 5):
            return
        self._to_game(str({'type': action_type, 'item': item}))

    def _to_game(self, text):
        with self._lock:
            session = self._tcp
        if session is not None:
            try:
                session.sock.sendall(text.encode('utf-8'))
            except OSError:
                pass

    def _disconnect(self):
        with self._lock:
            session, self._tcp = self._tcp, None
        if session is not None:
            session.report = False              # the page asked for it: it knows
            try:
                session.sock.shutdown(socket.SHUT_RDWR)     # the pump thread closes the socket
            except OSError:
                pass

    # ---- what the game server sends -------------------------------------------

    def _pump(self, session):
        """Read the game server and hand the page what ``Client_UI.update_messages`` would get."""
        decoder = codecs.getincrementaldecoder('utf-8')('replace')
        buf = ''
        try:
            while True:
                chunk = session.sock.recv(65536)
                if not chunk:
                    break
                buf = self._drain(buf + decoder.decode(chunk), final=False)
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                session.sock.close()
            with self._lock:
                if self._tcp is session:
                    self._tcp = None
            if session.report:
                self._drain(buf + decoder.decode(b'', True), final=True)
                self._ws.send_json({'kind': 'closed'})

    def _drain(self, buf, final):
        """Deal with every complete message in ``buf`` (they end with '^'); return the rest."""
        while True:
            end = buf.find('^')
            if end < 0:
                # A line the server signals with '~' ends with '^' when the operator
                # types one (ServerWindow.send_message) and with the connection
                # otherwise (Server._turn_away): what is left at the end is that line.
                if final and buf.startswith('~'):
                    self._ws.send_json({'kind': 'text', 'text': buf[1:]})
                    buf = ''
                return buf
            piece, buf = buf[:end], buf[end + 1:]
            if piece.startswith('~'):
                self._ws.send_json({'kind': 'text', 'text': piece[1:]})
                continue
            try:
                message = ast.literal_eval(piece)          # what the window's eval() reads
            except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                continue
            if isinstance(message, dict) and isinstance(message.get('state'), dict):
                self._ws.send_json({'kind': 'game', 'state': message['state'],
                                    'log': message.get('log'),
                                    'action_required': message.get('action_required')})


class _TcpSession(object):
    """The socket to the game server, and whether its end is news for the page."""

    def __init__(self, sock):
        self.sock = sock
        self.report = True


# ---------------------------------------------------------------------------
# /ws/pve: a battle against the computer, played on this machine
# ---------------------------------------------------------------------------

class _Sink(object):
    """The computer seat's client: the engine sends it every message too."""

    def set_game(self, game):
        pass

    def recv_msg(self, msg):
        pass


class LocalBattle(object):
    """One page's battles against the computer: ``Client`` of ``main/client.py`` for a seat
    that is played in a browser.  What ``Game`` needs of a client is ``set_game`` and
    ``recv_msg``; what the page needs is everything ``Client_UI`` calls on ``Client``."""

    uid = 1                                   # the human sits at seat 1 (names[1])

    def __init__(self, web, ws):
        self._web = web
        self._ws = ws
        self.game = None

    # ---- the side Game talks to -----------------------------------------------

    def set_game(self, game):
        self.game = game

    def recv_msg(self, msg):
        self._ws.send_json({'kind': 'game', 'state': msg.get('state'), 'log': msg.get('log'),
                            'action_required': msg.get('action_required')})

    # ---- the side the page talks to -------------------------------------------

    def run(self):
        for opcode, payload in self._ws.messages():
            if opcode != _WebSocket.TEXT:
                continue
            try:
                message = json.loads(payload.decode('utf-8'))
            except (UnicodeDecodeError, ValueError):
                continue
            if not isinstance(message, dict):
                continue
            kind = message.get('kind')
            if kind == 'start':
                self.start_local_battle(team_choice(message.get('team')), message.get('ai_level'),
                                        message.get('rematch') is True)
            elif kind == 'action':
                action_type, item = message.get('type'), message.get('item')
                if (_is_int(action_type) and _is_int(item) and 0 <= action_type <= 4
                        and 0 <= item <= 5 and self.game is not None):
                    self.game.send_action(self.uid, {'type': action_type, 'item': item})
            elif kind == 'surrender':
                self.request_surrender()

    def start_local_battle(self, team_choice=None, ai_level=None, rematch=False):
        """``Client.start_local_battle``, behind what the setup dialog checks before it
        accepts (the team parses, the level is one on offer): a page could send anything."""
        if rematch:
            old = self.game
            if old is None:
                return
            if getattr(old, 'play_mode', '1p') != '1p':
                self._status('Rematch is only available in 1P vs AI.')
                return
            old.shutdown_and_join()
        if team_choice is None or (ai_level is not None and ai_level not in AI_LEVELS):
            self._status('The battle was not started: the team or the opponent is not one on offer.')
            return
        if self.game is not None and not self.game.end:
            # The page asks for this never (Rematch is the way to a next battle), and the
            # battle that is on would keep running with nothing left to stop it.
            self._status('The battle was not started: one is already being played.')
            return
        game = Game(mode='1p', ai_level=ai_level)
        game.set_client(_Sink())
        game.set_client(self)
        self.apply_team_choice_to_player(team_choice)
        game.start()
        game.ui_init(self.uid)
        # The desktop window waits for ever when the battle's thread dies on an engine
        # error (PENDING_ISSUES 73).  Here that would leave the seat's two threads and
        # this object behind for as long as the page stays open, so the battle is ended.
        watcher = threading.Thread(target=self._watch, args=(game,), name='web-pve-watch')
        watcher.daemon = True
        watcher.start()

    def apply_team_choice_to_player(self, choice):
        if self.game is None or self.uid >= len(self.game.players):
            return
        player = self.game.players[self.uid]
        if hasattr(player, 'apply_team_choice'):
            player.apply_team_choice(choice)

    def request_surrender(self):
        if self.game is not None:
            self.game.request_surrender(self.uid)

    def close(self):
        """The page went away: stop its battle (``Client_UI._shutdown_battle_environment``)."""
        game, self.game = self.game, None
        if game is not None:
            game.shutdown_and_join()

    def _watch(self, game):
        thread = getattr(game, 'thread', None)
        if thread is None:
            return
        thread.join()
        try:
            if not game.end:
                game.force_end()                # tells the page "Battle ended" (Signal.End)
                if not all(player.pkms for player in game.players):
                    # no team, no state to send: the page would wait for the first one for ever
                    self._status('The battle ended before it started.')
        except Exception:
            pass

    def _status(self, text):
        self._ws.send_json({'kind': 'status', 'text': text})


def team_choice(obj):
    """The team a page sends for a local battle, as ``TeamChoice``, or None when it is none.
    Only what the setup dialog would have let through gets through here: the tier is one of
    ``TIERS`` or none."""
    if not isinstance(obj, dict):
        return None
    mode = obj.get('mode')
    tier = obj.get('tier')
    if tier is not None and tier not in TIERS:
        return None
    if mode == 'random':
        return TeamChoice(mode='random', tier=tier)
    if mode == 'preset':
        preset = obj.get('preset_id')
        if not _is_int(preset) or preset not in list_preset_team_ids():
            return None
        try:
            with open(preset_team_path(preset), 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()                # what does not parse is refused, as in the dialog
        except (OSError, TeamParseError):
            return None
    elif mode == 'text':
        text = obj.get('showdown_text')
        if not isinstance(text, str) or len(text) > MAX_TEAM_TEXT:
            return None
        preset = None
    else:
        return None
    try:
        parse_team_sheet(text)
    except TeamParseError:
        return None
    if preset is not None:
        return TeamChoice(mode='preset', preset_id=preset, tier=tier)
    return TeamChoice(mode='text', showdown_text=text, tier=tier)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class _RequestHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'PBE-web'
    sys_version = ''
    timeout = 70                                # an idle keep-alive connection gives up its thread

    @property
    def web(self):
        return self.server.web

    def setup(self):
        BaseHTTPRequestHandler.setup(self)
        try:
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    def log_message(self, fmt, *args):
        pass                                    # a battle asks for a dozen sprites per move

    # ---- replies ---------------------------------------------------------------

    def _reply(self, status, body, content_type='text/plain; charset=utf-8', headers=(), head=False):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _json(self, obj, status=200, head=False, packed=None):
        """Answer with JSON.  ``packed`` is ``obj`` already gzipped, for the big tables."""
        body = packed or json.dumps(obj, ensure_ascii=False).encode('utf-8')
        headers = [('Cache-Control', 'no-cache')]
        if packed is not None:
            headers += [('Content-Encoding', 'gzip'), ('Vary', 'Accept-Encoding')]
        self._reply(status, body, 'application/json; charset=utf-8', headers, head)

    def _fail(self, status, message, head=False):
        self._json({'error': message}, status, head)

    def _accepts_gzip(self):
        return 'gzip' in (self.headers.get('Accept-Encoding') or '')

    def _body(self, limit):
        """The body of a POST, or None after answering a request that has none to take."""
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if length < 0:
            self.close_connection = True
            self._fail(400, 'bad Content-Length')
            return None
        if length > limit:
            self.close_connection = True         # the body is still coming: this one is over
            self._fail(413, 'the request holds more than %d bytes' % limit)
            return None
        data = self.rfile.read(length) if length else b''
        if data is None or len(data) != length:
            self.close_connection = True
            return None
        return data

    def _json_body(self, limit):
        data = self._body(limit)
        if data is None:
            return None
        try:
            obj = json.loads(data.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            self._fail(400, 'the body is not JSON')
            return None
        if not isinstance(obj, dict):
            self._fail(400, 'the body is not a JSON object')
            return None
        return obj

    # ---- routing ---------------------------------------------------------------

    def do_GET(self):
        self._route(head=False)

    def do_HEAD(self):
        self._route(head=True)

    def _route(self, head):
        try:
            path = unquote(urlsplit(self.path).path)
            if path in self.web.ws_paths:
                if not head and self.headers.get('Upgrade', '').lower() == 'websocket':
                    self._websocket(path)
                else:
                    self._reply(426, 'This is a WebSocket endpoint.\n', head=head)
            elif path == '/api/config':
                self._json(self.web.config(), head=head)
            elif path == '/api/moves':
                if self._accepts_gzip():
                    self._json(None, head=head, packed=self.web.moves_gzipped())
                else:
                    self._json(self.web.moves(), head=head)
            elif path.startswith('/api/'):
                self._fail(404, 'no such endpoint', head)
            elif path.startswith('/assets/'):
                self.web.asset(self, path[len('/assets/'):], head)
            else:
                self.web.page_file(self, path, head)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:                   # a bug in one answer must not stop the server
            self.web.log('error answering %s: %r' % (self.path, e))
            try:
                self._fail(500, 'internal error', head)
            except OSError:
                self.close_connection = True

    def do_POST(self):
        handlers = {'/api/team/preview': self.web.team_preview,
                    '/api/team/check': self.web.team_check,
                    '/api/replay/save': self.web.replay_save,
                    '/api/replay/open': self.web.replay_open}
        try:
            path = unquote(urlsplit(self.path).path)
            if path not in handlers:
                self._body(MAX_REPLAY_BYTES)
                self._fail(404, 'no such endpoint')
            else:
                handlers[path](self)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:
            self.web.log('error answering %s: %r' % (self.path, e))
            try:
                self._fail(500, 'internal error')
            except OSError:
                self.close_connection = True

    def _websocket(self, path):
        key = self.headers.get('Sec-WebSocket-Key')
        if not key or self.headers.get('Sec-WebSocket-Version') != '13':
            self._reply(400, 'Expected a WebSocket handshake.\n')
            return
        # A page on another site must not use this connection through the visitor's browser.
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc.lower() != (self.headers.get('Host') or '').lower():
            self._reply(403, 'This page is served elsewhere.\n')
            return
        self.send_response(101, 'Switching Protocols')
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', _ws_accept(key))
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(0.2)
        try:                                    # frames a non-browser client sent early
            buffered = self.rfile.peek(65536) or b''
            leftover = self.rfile.read(len(buffered)) if buffered else b''
        except OSError:
            leftover = b''
        self.web.attach(path, _WebSocket(self.connection, leftover, self.wfile))


class _Http(ThreadingHTTPServer):
    daemon_threads = True


class WebServer(object):
    """Serves the page on ``web_host:web_port``.

    ``game_host``/``game_port`` is where the online mode finds the game server
    (``main/server.py``): usually the same process, over the loopback interface.
    ``game_host=None`` offers no online play.
    """

    def __init__(self, web_host='0.0.0.0', web_port=DEFAULT_WEB_PORT, game_host='127.0.0.1',
                 game_port=DEFAULT_GAME_PORT, project_root=None, max_pve=DEFAULT_MAX_PVE):
        self.web_host = web_host
        self.web_port = web_port
        self.game_host = game_host
        self.game_port = game_port
        self.project_root = os.path.normpath(project_root) if project_root else _project_root()
        self.max_pve = max_pve
        self.port = None
        self.ws_paths = ('/ws/online', '/ws/pve')
        self._http = None
        self._thread = None
        self._links = set()
        self._lock = threading.RLock()         # _links, _pve, _icons, _moves and the gzip cache
        self._pve = 0
        self._icons = None                     # name -> bytes, read from icon.zip on first use
        self._moves = None                     # the move table, plain and gzipped
        self._gzip_cache = {}

    # ---- life cycle ------------------------------------------------------------

    @property
    def running(self):
        return self._http is not None

    @property
    def pve_open(self):
        """Battles against the computer being played right now (at most ``max_pve``)."""
        with self._lock:
            return self._pve

    @property
    def url(self):
        host = self.web_host if self.web_host not in ('', '0.0.0.0', '::') else lan_ip()
        return 'http://%s:%d/' % (host, self.port if self.port is not None else self.web_port)

    def start(self):
        """Bind and serve.  Raises OSError when the port is taken."""
        if self._http is not None:
            return
        http = _Http((self.web_host, self.web_port), _RequestHandler)
        http.web = self
        self._http = http
        self.port = http.server_address[1]
        self._thread = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': 0.2},
                                        name='web-server')
        self._thread.daemon = True
        self._thread.start()

    def stop(self):
        http, self._http = self._http, None
        if http is None:
            return
        with self._lock:
            links = list(self._links)
        for ws in links:
            ws.close(1001, 'server stopped')
        for _ in range(100):                    # let the links run what they have to close
            with self._lock:
                if not self._links:
                    break
            time.sleep(0.02)
        http.shutdown()
        http.server_close()
        self._thread.join(timeout=5)
        self.port = None

    def log(self, text):
        print(text)

    # ---- the WebSocket endpoints --------------------------------------------------

    def attach(self, path, ws):
        """Run the endpoint of ``path`` for ``ws`` until the connection is gone."""
        link = None
        pve = path == '/ws/pve'
        with self._lock:
            if self._http is None:                 # stopped while the handshake was under way
                ws.close(1001, 'server stopped')
                return
            self._links.add(ws)
            busy = pve and self._pve >= self.max_pve
            if pve and not busy:
                self._pve += 1
        try:
            if busy:
                ws.send_json({'kind': 'status', 'text': 'Too many battles against the computer are being played; try again later.'})
                ws.close(1013, 'busy')
                return
            if pve:
                link = LocalBattle(self, ws)
            elif self.game_host is None:
                ws.send_json({'kind': 'status', 'text': 'Online play is not running on this server.'})
                ws.close(1000, 'no online play')
                return
            else:
                link = OnlineLink(self, ws)
            link.run()
        finally:
            if link is not None:
                try:
                    link.close()
                except Exception:
                    pass
            with self._lock:
                if pve and not busy:
                    self._pve -= 1
                self._links.discard(ws)
            ws.close()

    # ---- what the dialogs of the desktop client do in Python -----------------------

    def config(self):
        """What the page takes from this repository: the lists and tables of its dialogs
        and of its wording (``lib/const.py``), so they are written down once."""
        return {
            'game': None if self.game_host is None else {'port': self.game_port},
            'presets': list_preset_team_ids(),
            # the tiers of the setup dialog, each with the presets it puts on offer
            'tiers': [{'name': name, 'label': TIER_LABELS[name], 'presets': list_preset_team_ids(name)}
                     for name in TIERS],
            'ai_levels': list(AI_LEVELS),
            'ai_labels': dict(AI_LEVEL_LABELS),
            'color': dict(Color),
            'upper_stat': dict(upper_stat),
            'weather_names': dict(WeatherNames),
            'names': list(names),
            'assets': os.path.isdir(self._asset_root('pkm')),
            'max_replay_bytes': MAX_REPLAY_BYTES,
        }

    def moves(self):
        """``data/moves.py`` as the tooltips read it (``Client_UI.update``, ``move_to_tip``):
        only the fields they show, and numbers as ``str()`` writes them ("True" for a
        move that cannot miss)."""
        with self._lock:
            if self._moves is None:
                from data.moves import Moves
                table = {}
                for key, info in Moves.items():
                    row = {
                        'name': info.get('name', key),
                        'type': info.get('type'),
                        'category': info.get('category'),
                        'basePower': str(info.get('basePower')),
                        'accuracy': str(info.get('accuracy')),
                    }
                    if 'desc' in info:              # the tooltip shows it only where there is one
                        row['desc'] = info['desc']
                    table[key] = row
                self._moves = (table, gzip.compress(
                    json.dumps(table, ensure_ascii=False).encode('utf-8'), 6))
            return self._moves[0]

    def moves_gzipped(self):
        with self._lock:
            self.moves()
            return self._moves[1]

    def _team_text(self, body):
        """``TeamSelectionDialog._team_text``: the Showdown text chosen, or why there is none."""
        if body.get('mode') == 'preset':
            preset = body.get('preset')
            if not _is_int(preset) or preset not in list_preset_team_ids():
                return None, '没有可用的预置队伍'
            try:
                with open(preset_team_path(preset), 'r', encoding='utf-8', errors='replace') as f:
                    return f.read(), None            # team/NNN_slug.txt, found by its number
            except (OSError, TeamParseError) as e:
                return None, '读取失败: %s' % e
        text = body.get('text')
        if not isinstance(text, str):
            return None, '还没有队伍文本。'
        if len(text) > MAX_TEAM_TEXT:
            return None, '队伍文本太长'
        return text, None

    @staticmethod
    def _parse_preview(text):
        """``TeamSelectionDialog._show_parse_preview``: what the preview shows, or None to clear it."""
        if not text or not text.strip():
            return None
        try:
            pkms = parse_team_sheet(text)
        except TeamParseError as e:
            return '解析失败:\n' + str(e)
        problems = legality_errors(pkms)       # what the engine would load, but the rules do not allow
        lines = ['解析成功（6 只）' + ('，已通过合法性检查' if not problems else '') + ':']
        lines += describe_team(pkms)
        for problem in problems:
            lines.append('    合法性警告: ' + problem)
        return '\n'.join(lines)

    def team_preview(self, handler):
        """POST ``{"mode": "preset"|"text", "preset": id, "text": str}``: the team preview of a tab."""
        body = handler._json_body(MAX_TEAM_TEXT * 4)
        if body is None:
            return
        text, placeholder = self._team_text(body)
        shown = None
        if placeholder is None:
            shown = self._parse_preview(text)
            if shown is None:
                placeholder = '还没有队伍文本。'
        handler._json({'text': shown or '', 'placeholder': placeholder})

    def team_check(self, handler):
        """POST the same: why the team cannot start a battle (``_on_ok``), None when it can."""
        body = handler._json_body(MAX_TEAM_TEXT * 4)
        if body is None:
            return
        text, problem = self._team_text(body)
        if problem is None:
            try:
                parse_team_sheet(text)             # raises on anything the engine cannot load
            except TeamParseError as e:
                problem = str(e)
        handler._json({'problem': problem})

    def replay_save(self, handler):
        """POST ``{"snapshots": [...]}``: a replay, written as the desktop client writes it."""
        body = handler._json_body(MAX_REPLAY_BYTES)
        if body is None:
            return
        snapshots = body.get('snapshots')
        if not valid_snapshots(snapshots):
            handler._fail(400, 'Invalid replay file (expected a non-empty list of snapshot dicts '
                               'with a "state" key).')
            return
        out_dir = os.path.join(self.project_root, 'replays')
        os.makedirs(out_dir, exist_ok=True)
        name = datetime.now().strftime('battle_%Y%m%d_%H%M%S_%f') + '.pkl'   # as the desktop client
        path = os.path.join(out_dir, name)
        with open(path, 'wb') as f:
            pickle.dump(snapshots, f, protocol=4)
        handler._json({'path': path})

    def replay_open(self, handler):
        """POST the bytes of a ``.pkl`` file: the replay as JSON, for the page to play."""
        data = handler._body(MAX_REPLAY_BYTES)
        if data is None:
            return
        invalid = 'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).'
        try:
            snapshots = ReplayUnpickler(io.BytesIO(data)).load()
            if not valid_snapshots(snapshots):
                handler._fail(400, invalid)
                return
            count_nodes(snapshots)
            json.dumps(snapshots)                  # the page cannot show what JSON cannot carry
        except Exception as e:                     # a damaged file fails in many ways
            handler._fail(400, 'Could not read file:\n%s' % e)
            return
        handler._json({'snapshots': snapshots})

    # ---- files ---------------------------------------------------------------------

    @property
    def web_dir(self):
        return os.path.join(self.project_root, 'web')

    def _asset_root(self, *parts):
        return os.path.join(self.project_root, 'resource', 'assets', *parts)

    def page_file(self, handler, path, head):
        """A file of ``web/``; ``/`` is ``index.html``."""
        rel = 'index.html' if path in ('', '/') else path.lstrip('/')
        target = os.path.normpath(os.path.join(self.web_dir, rel.replace('/', os.sep)))
        kind = _STATIC_TYPES.get(os.path.splitext(target)[1])
        if kind is None or not target.startswith(self.web_dir + os.sep):
            handler._reply(404, 'Not found\n', head=head)
            return
        headers = []
        if kind.startswith('text/html'):
            # The page's scripts are its own and it talks to its own origin only.  Styles may
            # be inline: Qt's rich text (the coloured tokens of the status rows) is.
            host = (handler.headers.get('Host') or '').strip().lower()
            policy = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                      "script-src 'self'; "
                      "connect-src 'self'%s; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
                      % ((' ws://%s wss://%s' % (host, host)) if host else ''))
            headers += [('Content-Security-Policy', policy), ('X-Frame-Options', 'DENY')]
        self._send_file(handler, target, kind, 'no-cache', headers, head, revalidate=True)

    def asset(self, handler, rest, head):
        """``/assets/...``: the art under ``resource/``."""
        parts = rest.split('/')
        path = None
        if parts == ['avatar.png']:
            path = os.path.join(self.project_root, 'resource', 'avatar.png')
        elif parts == ['bg.png']:
            path = self._asset_root('bg.png')
        elif len(parts) == 2 and parts[0] == 'pkm' and _SPRITE_NAME.match(parts[1]):
            path = self._asset_root('pkm', parts[1])
        elif len(parts) == 3 and parts[:2] == ['pkm', 'back'] and _SPRITE_NAME.match(parts[2]):
            path = self._asset_root('pkm', 'back', parts[2])
        elif len(parts) == 2 and parts[0] == 'icon' and _ICON_NAME.match(parts[1]):
            data = self._icon(parts[1])
            if data is not None:
                handler._reply(200, data, 'image/png', [('Cache-Control', 'public, max-age=86400')], head)
                return
        if path is not None:
            kind = 'image/gif' if path.endswith('.gif') else 'image/png'
            self._send_file(handler, path, kind, 'public, max-age=86400', (), head)
            return
        handler._reply(404, 'Not found\n', head=head)

    def _icon(self, name):
        """A switch icon out of ``icon.zip``, read into memory once.  The desktop client
        unpacks the same zip into ``resource/icon/`` on its first start."""
        with self._lock:
            if self._icons is None:
                icons = {}
                try:
                    with zipfile.ZipFile(self._asset_root('icon.zip')) as archive:
                        for entry in archive.namelist():
                            if entry.startswith('icon/') and _ICON_NAME.match(entry[5:]):
                                icons[entry[5:]] = archive.read(entry)
                except (OSError, zipfile.BadZipFile):
                    pass
                self._icons = icons
            return self._icons.get(name)

    def _send_file(self, handler, path, content_type, cache, headers, head, revalidate=False):
        try:
            with open(path, 'rb') as f:
                body = f.read()
            mtime = os.path.getmtime(path)
        except OSError:
            handler._reply(404, 'Not found\n', head=head)
            return
        headers = list(headers) + [('Cache-Control', cache)]
        if revalidate:
            modified = formatdate(mtime, usegmt=True)
            if handler.headers.get('If-Modified-Since') == modified:
                handler.send_response(304)
                for name, value in headers:
                    handler.send_header(name, value)
                handler.end_headers()
                return
            headers.append(('Last-Modified', modified))
        if content_type.startswith(('text/', 'application/json', 'application/javascript')) \
                and len(body) > 1024 and handler._accepts_gzip():
            key = (path, mtime)
            with self._lock:
                packed = self._gzip_cache.get(key)
                if packed is None:
                    packed = gzip.compress(body, 6)
                    if len(self._gzip_cache) > 64:
                        self._gzip_cache.clear()
                    self._gzip_cache[key] = packed
            body = packed
            headers += [('Content-Encoding', 'gzip'), ('Vary', 'Accept-Encoding')]
        handler._reply(200, body, content_type, headers, head)


# ---------------------------------------------------------------------------
# Without a window: the game server and the page in one process
# ---------------------------------------------------------------------------

def main(argv=None):
    """``python main/web_server.py``: serve the page, and with it the game server of
    the online mode unless ``--no-online`` is given (it needs Redis, see ``main/server.py``)."""
    parser = argparse.ArgumentParser(
        description='Serve the web battle client, and with it the game server of the online mode.')
    parser.add_argument('--web-host', default='0.0.0.0', help='where the page is served (default: every interface)')
    parser.add_argument('--web-port', type=int, default=DEFAULT_WEB_PORT,
                        help='port of the page (default %(default)s)')
    parser.add_argument('--port', type=int, default=DEFAULT_GAME_PORT,
                        help='port of the game server, as in the server window (default %(default)s)')
    parser.add_argument('--redis-host', default='127.0.0.1')
    parser.add_argument('--redis-port', type=int, default=6380)
    parser.add_argument('--no-online', action='store_true',
                        help='do not start the game server: the page serves battles against '
                             'the computer and replays')
    parser.add_argument('--max-pve', type=int, default=DEFAULT_MAX_PVE,
                        help='battles against the computer played at the same time (default %(default)s)')
    args = parser.parse_args(argv)

    # Started with its output going to a file or a pipe (nohup, a service manager) rather than
    # a terminal, Python holds back what is printed until 8 KiB of it are there: "Web client:
    # http://…" and every line of the game server would stay unseen for hours.  Line by line, as on a terminal.
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(line_buffering=True)

    from PyQt5.QtCore import QCoreApplication, QTimer
    from PyQt5.QtNetwork import QHostAddress
    # The game server is a QTcpServer: it needs the event loop, not a display.
    app = QCoreApplication(sys.argv)

    game = None
    if not args.no_online:
        from redis.exceptions import RedisError
        from main.server import Server
        game = Server()
        try:
            game.connect_redis(args.redis_host, args.redis_port)
        except (RedisError, OSError) as e:
            game = None
            print('The game server was not started: Redis at %s:%d is not available (%r). '
                  'The online mode is off.' % (args.redis_host, args.redis_port, e))
        else:
            if game.listen(QHostAddress.Any, args.port):
                print('Game server listening on port %d (Redis %s:%d)'
                      % (args.port, args.redis_host, args.redis_port))
            else:
                print('The game server was not started: %s. The online mode is off.' % game.errorString())
                game = None

    web = WebServer(args.web_host, args.web_port,
                    game_host='127.0.0.1' if game is not None else None, game_port=args.port,
                    max_pve=args.max_pve)
    try:
        web.start()
    except OSError as e:
        print('The page could not be served on port %d: %s' % (args.web_port, e))
        return 1
    print('Web client: %s   (Ctrl+C stops)' % web.url)

    def stop(signum, frame):
        app.quit()

    signal.signal(signal.SIGINT, stop)
    heartbeat = QTimer()                        # lets Python run, so that the signal above is seen
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(100)
    app.exec_()
    web.stop()
    if game is not None:
        game.close()                            # what the server window does on 停止服务器
        game.flush_server()
    print('Stopped.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
