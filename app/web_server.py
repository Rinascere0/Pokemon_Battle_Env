# -*- coding: utf-8 -*-
"""The battle window in a browser: ``web/`` is the page and this module serves it.

One HTTP port carries three things:

* **The page**: the files of ``web/`` and the art of ``resource/assets/`` (sprites,
  switch icons, the backdrop), and under ``/shark/`` the files of the page of PokeShark
  (below) and, under ``/shark/art/``, the art of its theme -- which files there are is
  the game's own to say (``ui/games.py``, ``pokeshark_art``).  ``web/`` is a port of
  ``ui/battle_window.py``.
* **``/ws/online``**: a WebSocket that stands in for the desktop client's TCP socket.
  The page speaks JSON; every message is checked here, written in the wire format of
  ``net/server.py`` and sent to the game server over TCP.  Nothing in the game server
  knows the difference, so a browser and a desktop client meet in the same queue under
  the same accounts, and the reconnect of the one is the reconnect of the other.
* **``/ws/pve``**: a battle against the computer.  The engine cannot run in a browser,
  so the battle is played on this machine by ``Game(mode='1p')``, the way
  ``Client.start_local_battle`` plays it in the desktop client.
* **``/shark/ws``**: a game of PokeShark, the card game the lobby lists besides the battle
  (its own repository, mounted at ``games/pokeshark``).  The game is played in this
  process, and what the page and the game say to each other is handled in one place of
  the game's own (``pokeshark.server.SharkLink``): this module hands that link the
  connection -- the same one as every WebSocket here, checks and limits included -- and
  counts the games on.  What the lobby knows of the game is in ``ui/games.py``, which is
  written to be read without Qt: no page is made for it here.

Small HTTP endpoints do what the dialogs of the desktop client do in Python, each by
calling the function the dialog calls: checking and previewing a team
(``/api/team/preview``, ``ui.team_check.check_team``) and listing the preset teams for
the browser of the setup dialog (``/api/presets``, ``ui.preset_catalog.load_presets``);
saving a replay as the desktop client saves one (``/api/replay/save``, the format of ``session/replay.py``
since stage 4, batch 4i) and opening one (``/api/replay/open``).

What the page's battle window shows is worked out here, not in its scripts: every state a
seat is sent is turned into the view model of the window (``ui/presenter.py``, the desktop
window's own: ``PageView`` below), and the page only sets it onto its controls.  The
wording of the turn prompt for the moments at which no message comes comes with each
message, and the one of a window that was cleared with ``/api/config``.  The view models
of a replay are the server's too (``/api/replay/views``, and ``views`` in the answer of
``/api/replay/open``).

A page that animates the battle (``web/fx.js``) takes the events of a battle against the
computer in beats (``ui/beats.py``): it says so on ``/ws/pve`` (``{"kind": "watch"}``),
gets one message per beat with it, and says when it has shown one (``{"kind": "presented"}``).
The clips it plays are served from ``resource/assets/fx/`` (``/assets/fx/...``).

The pace is the page's own (stage 4, batch 4j): the engine of a battle against the computer does not wait for the
page.  What the page's seat is told goes into a play queue (``session/play.py``) as it is told and is sent to the
page at the pace the engine used to hold it to -- a line every 0.2 seconds, a beat until the page says it showed
it --, by ``LocalBattle`` on the page's channel and by ``OnlineLink`` for the frames of a game server (which sends a
step at once).  ``presented`` tells the queue; it does not tell the engine.

Only the standard library is needed for HTTP/WebSocket (PyQt5 is never imported).  ``python -m app.serve`` runs
``main``: it serves the page, and with ``--online`` the game server of the online mode in the
same process (it needs Redis, see ``net/server.py``).  ``tests/test_web_server.py`` drives
this module.
"""
import argparse
import base64
import binascii
import contextlib
import copy
import gzip
import hashlib
import json
import os
import re
import secrets
import signal
import socket
import struct
import sys
import threading
import time
import zipfile
from datetime import datetime
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

from data.pokedex import pokedex

from ui.display import Color, names


from data.keys import icon_key, pkm_to_key


from data.teams import (
    TIERS, TIER_LABELS, TeamParseError,
    list_preset_team_ids, parse_team_sheet, preset_team_path,
)

from ui import beats
from session.game import AI_LEVELS, Game
from session.match import play as play_local
from session.play import LATENCY, PlayQueue, Ticker
from session.session import CRASH
from ui.preset_catalog import TAGS, load_presets
from ui.setup_choices import (
    AI_LEVEL_LABELS, AI_LEVEL_NAMES, AI_LEVEL_NOTES, TeamChoice, parse_team_wire,
)
from ui import games as lobby_games    # the lobby's games besides the battle: read without Qt, as this module is run
from ui.team_check import (
    STATS, STATUS_UNCHECKED, STATUS_VALID, check_team, describe_check, dex_key, gender_symbol,
    mega_form, nature_text, sheet_heads, stat_line,
)
from net import protocol
from ui import fx_plan
from session import replay
from ui.presenter import Presenter
from ui.format import LABELS

DEFAULT_WEB_PORT = 8080          # the page; 12345 stays the game server's (net/server.py)
DEFAULT_GAME_PORT = 12345
# A battle against the computer is played on this machine by a session on a thread of its own (session/session.py;
# until batch 4e of the refactor, 2026-12-09, by the game's own thread and one per player), and the reading AI
# takes seconds to decide: a limit keeps a few visitors from owning the machine.
DEFAULT_MAX_PVE = 8
# A game of PokeShark is played on this machine for the page that asked for it, on the thread of its
# connection as every link here is: a limit keeps a crowd from holding them all.
DEFAULT_MAX_SHARK = 16
SHARK_WS = '/shark/ws'             # a page's game of PokeShark (SharkGame)
SHARK_FILES = '/shark/'            # the files of that game's page, from its repository (ui/games.py)
SHARK_ART = '/shark/art/'          # the art of the game's theme (its pictures and its font), which the game says it has
# the name of one file straight in that directory: no slash, nothing that begins with a dot
_SHARK_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*\Z')
# What the game's page is told in its own words (that page is Chinese, whatever this server's others say)
BUSY_SHARK = '同时开的牌局太多，请稍后再试。'
NO_SHARK = '这个服务器上没有 PokeShark 的网页（games/pokeshark 没有检出，或者检出的是还没有网页的版本）。'

MAX_TEAM_TEXT = 256 * 1024       # bytes of Showdown text accepted as a team
MAX_REPLAY_BYTES = 64 * 1024 * 1024
_MAX_WS_FRAME = 1024 * 1024
_TCP_TIMEOUT = 5                 # seconds to reach the game server
_STOP_PAUSE = 0.3                # seconds: on Ctrl+C the page stops, then the game server, then the loop (main)

_WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
_STATIC_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.png': 'image/png',
    '.gif': 'image/gif',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.bmp': 'image/bmp',
    '.ico': 'image/x-icon',
    '.svg': 'image/svg+xml',
    '.webp': 'image/webp',          # a picture of a skin of the battle window (web/skins/)
}
# The files of PokeShark's page (SHARK_FILES) are given in the kinds the lobby's own files are, but never as
# HTML: the lobby is the page, and the game's page is mounted on it
_SHARK_TYPES = dict((ext, kind) for ext, kind in _STATIC_TYPES.items() if ext != '.html')
# The battle BGs of resource/assets/bg/ the page's backdrop is drawn from at random;
# secrets keeps the pick off the random sequence of a local game in this process.
_BACKDROP_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.gif')
# Sprite files carry '.', apostrophes and a '%' (mr.-mime, farfetch’d, zygarde-10%).
_SPRITE_NAME = re.compile(r"[A-Za-z0-9.'’%\-]+\.gif\Z")
_ICON_NAME = re.compile(r'[a-z0-9]+\.png\Z')
# the marks of Mega and Z-Move on the page's two buttons (resource/assets/powers/): the two files, nothing else
# under powers/ -- and the pictures of the stones the Pokémon on the field holds, under powers/mega/ and
# powers/z/, named as the clients name an item (engine/queries.py item_to_key: web/battle.js _power_stone)
_POWER_MARKS = ('mega.png', 'z.png')
_POWER_STONE_KINDS = ('mega', 'z')
_POWER_STONE_NAME = re.compile(r'[a-z0-9]+(?:_[a-z0-9]+)*\.png\Z')
# the files of the animations (resource/assets/fx/, written by tools/anim_import.py): their names are made
# by the importer alone -- small letters, digits and dashes
_FX_IMAGE = re.compile(r'[a-z0-9\-]+\.png\Z')
_FX_CLIP = re.compile(r'[a-z0-9\-]+\.json\Z')
_FX_SOUND = re.compile(r'[a-z0-9\-]+\.(wav|ogg|mp3)\Z')
_FX_SOUND_TYPES = {'wav': 'audio/wav', 'ogg': 'audio/ogg', 'mp3': 'audio/mpeg'}
_PRESET_WIRE = re.compile(r'PRESET\|\d{1,9}(?:\|[a-z]+)?\Z')
# RANDOM|tier[|match_tier], and TEXT|[tier|]base64[|match_tier] (TeamChoice.to_wire): the tier is
# one of TIERS, as the game server reads it; base64 holds no '|', so the forms cannot be confused.
_RANDOM_WIRE = re.compile(r'RANDOM\|([a-z]*)(?:\|([a-z]+))?\Z')
_TEXT_WIRE = re.compile(r'TEXT\|(?:([a-z]*)\|)?([A-Za-z0-9+/=\r\n]+)(?:\|([a-z]+))?\Z')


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


valid_snapshots = replay.valid_replay_snapshots    # what a replay is: session/replay.py (the desktop client's rule too)
MAX_REPLAY_NODES = replay.MAX_NODES                # a battle of 400 moves holds about a million


def count_nodes(data, limit=None):
    """``session.replay.count_nodes`` with this module's limit unless one is given: a bound on what a page sends or
    opens, whatever the file (written out, a value that is met twice is there twice)."""
    return replay.count_nodes(data, MAX_REPLAY_NODES if limit is None else limit)


def team_wire_problem(wire):
    """Why ``wire`` cannot be passed on as a team (the form of ``TeamChoice.to_wire``), else None.

    The setup dialog of the desktop client has checked the team by the time it is sent;
    a page could send anything, and the game server hands what it reads to the engine.
    Also enforces tier direction (pending issue 89: lower-tier teams may play up, higher-tier
    teams may not enter a lower tier).
    """
    if not isinstance(wire, str):
        return 'the team is missing'
    wire = wire.strip()
    if not wire:
        return 'the team is not in the wire form'
    if wire.upper() == 'RANDOM':
        return None
    if wire.upper().startswith('PRESET|'):
        if not _PRESET_WIRE.match(wire):
            parts = wire.split('|')
            if len(parts) >= 2 and parts[1].isdigit() and len(parts[1]) <= 9:
                parsed = parse_team_wire(wire, strict=True)
                return parsed['error']
            return 'the team is not in the wire form'
    elif wire.upper().startswith('TEXT|') and not _TEXT_WIRE.match(wire):
        return 'the team is not in the wire form'
    parsed = parse_team_wire(wire, strict=True)
    if parsed['error'] is not None:
        return parsed['error']
    if parsed['mode'] == 'text':
        text = parsed['showdown_text']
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


def _preset_text(tid):
    """The text of preset ``tid`` (``team/NNN_slug.txt``), or None when there is no such preset
    or it cannot be read."""
    try:
        with open(preset_team_path(tid), 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    except (OSError, TeamParseError):
        return None


def _set_json(pkm, problems, head, sprite):
    """One place of the team preview as the page shows it: what ``PokemonCard.show_pokemon``
    and ``PokemonDetail.show_pokemon`` show of the Pokémon the engine builds from the set.
    ``head`` is ``(species, gender mark)`` as the text writes the set; ``sprite`` is
    ``WebServer.sprite_url``, which says where its sprite is served from."""
    form = mega_form(pkm)
    return {
        'name': pkm.name,
        'sprite': sprite(pkm.name),
        'item': pkm.item,
        'ability': pkm.ability,
        'nature': pkm.nature,
        'nature_text': nature_text(pkm),
        'gender': gender_symbol(pkm, head[1] if head else None),
        'lv': pkm.lv,
        'types': list(pkm.base_attr),
        'written': head[0] if head else None,      # the species as the text names it (Mawile-Mega)
        'problems': list(problems),
        'evs': {key: int(value or 0) for key, value in (pkm.evs or {}).items()},
        'ivs': {key: int(value or 0) for key, value in (pkm.ivs or {}).items()},
        'stats': {key: int(round((pkm.base_stats or {}).get(key) or 0)) for key, _ in STATS},
        'moves': [_move_json(info) for info in pkm.move_infos],
        'mega': None if form is None else {
            'form': form, 'item': pkm.item, 'stats': stat_line(pokedex[dex_key(form)].get('baseStats')),
            'sprite': sprite(form)},
    }


def _move_json(info):
    """One move of the detail: its name, its type (for the tag) and the line beside the name
    (``PokemonDetail.show_pokemon``: 物理 · 威力 90 · 命中 100)."""
    power = info.get('basePower') or 0
    accuracy = info.get('accuracy')
    return {
        'name': info.get('name'), 'type': info.get('type'),
        'meta': '%s · 威力 %s · 命中 %s' % (
            {'Physical': '物理', 'Special': '特殊'}.get(info.get('category'), '变化'),
            power if power else '—', accuracy if isinstance(accuracy, (int, float)) else '—'),
    }


def check_json(check, sprite, heads=()):
    """A checked team (``ui.dialogs.team_preview.TeamCheck``) for the page: how its check went, each
    of its places, and its issues placed as the dialog's status line names them.  A place is
    ``{"pokemon": …}`` (what the engine builds from the set), ``{"problem": …}`` for a set that
    could not be read, or None for one that is not there.  ``sprite`` is
    ``WebServer.sprite_url``."""
    sets = []
    for slot, (pkm, problem) in enumerate(check.sets):
        if pkm is None:
            sets.append({'problem': str(problem)} if problem is not None else None)
        else:
            sets.append({'pokemon': _set_json(pkm, check.problems_at(slot),
                                              heads[slot] if slot < len(heads) else None, sprite)})
    return {
        'status': check.status,
        'built': check.built,
        'reason': check.reason,
        'issues': [{'code': issue.code, 'slot': issue.slot, 'message': issue.message, 'where': issue.where}
                   for issue in check.issues],
        'sets': sets,
    }


def team_problem(text):
    """Why no battle may start from the team text ``text``, as the setup dialog decides it
    before it accepts (``ui.team_check.check_team``: a team passes its check or it is
    refused, #25), else None."""
    check = check_team(text)
    if check.status == STATUS_VALID:
        return None
    if check.status == STATUS_UNCHECKED:
        return check.reason
    return '; '.join(issue.message for issue in check.issues) or 'the team did not pass its check'


# ---------------------------------------------------------------------------
# What the page's battle window is told of each message of its seat
# ---------------------------------------------------------------------------

def _field_of(shown, end):
    """What stays on the field -- the weather and the terrain, by the engine's names -- at a point of a beat, as the
    state of that point tells of them and the state of the beat's end does not: ``[weather, terrain]`` (None where a
    side has none), or None where it is the same.  The page's stage is told of it as the window is set to the cue
    (``web/fx.js``); a view model says of the weather only what the condition panel shows."""
    env, last = (shown or {}).get('env') or {}, (end or {}).get('env') or {}
    told = [(env.get('weather') or {}).get('name'), (env.get('terrain') or {}).get('name')]
    was = [(last.get('weather') or {}).get('name'), (last.get('terrain') or {}).get('name')]
    return None if told == was else told


def _shown_with(presenter, state, asked, beat=None, me=None, **flags):
    """``(view, prompts, cues, fields)`` of one message of a seat fed to ``presenter``: its view model and the prompts of
    the moments between messages (``Presenter.feed``, ``Presenter.prompts``), and for a message that is a beat the view
    models ``cues`` of the states the window is set to along it (``ui/fx_plan.cue_states``: a list with an entry for
    each cue of the beat) and ``fields``, what stays on the field at each cue where that is not as at the beat's end
    (``_field_of``) -- worked out with a copy of the presenter as the beat is played to its end, from what it remembers
    of the message before; the state of the message itself is fed to the presenter given.  A cue that sets no window
    (a beat recorded before 2026-12-13), and a cue that comes to what the cue before did, has None: the page leaves its
    window as it is.  ``flags`` are ``feed``'s own (``replay_only``, ``replaying``)."""
    cues = fields = None
    if beat is not None:
        along = copy.deepcopy(presenter)
        cues, fields, fed, last = [], [], None, None
        for at in fx_plan.cue_states(beat, state):
            if at is None or at is last:
                cues.append(None)                # as the window is: the cue sets nothing, or what the cue before did
                fields.append(None)
                continue
            fed, last = along.feed(at, asked, me=me, **flags), at
            cues.append(fed)
            fields.append(_field_of(at, state))
    view = presenter.feed(state, asked, me=me, **flags)
    return view, presenter.prompts(asked, me=me, round_no=view['round']), cues, fields


_ASSET_SPRITES = None    # the file names under resource/assets/pkm/, listed once
_ASSET_ICONS = None      # icon/<file> -> bytes, read from icon.zip once
_ASSET_NO_GIF = set()    # sprite files (prefix, name) on disk that hold no GIF (an old checkout kept 404 pages)


def _asset_root(*parts):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        'resource', 'assets', *parts)


def _asset_sprite_files():
    global _ASSET_SPRITES
    if _ASSET_SPRITES is None:
        try:
            _ASSET_SPRITES = set(os.listdir(_asset_root('pkm')))
        except OSError:                        # the assets are not there
            _ASSET_SPRITES = set()
    return _ASSET_SPRITES


def _sprite_is_gif(prefix, name):
    """Whether the sprite file ``prefix/name`` on disk holds a GIF.  The assets once kept 404
    pages where Showdown had no art (pending issues 18 and 98): a file that is no GIF counts as
    missing, and the species' sprite is served instead."""
    at = (tuple(prefix), name)
    if at in _ASSET_NO_GIF:
        return False
    try:
        with open(_asset_root(*prefix, name), 'rb') as f:
            head = f.read(6)
    except OSError:
        return False
    if head not in (b'GIF87a', b'GIF89a'):
        _ASSET_NO_GIF.add(at)
        return False
    return True


def _icon_entry(name):
    """An entry of ``icon.zip`` (``icon/<file>``) as bytes, or None.  Read once, shared by every
    page; the desktop client unpacks the same zip into ``resource/icon/`` on its first start.
    An entry that holds no PNG counts as none: the assets once kept 404 pages in the zip
    (pending issue 98), and they are never served as a picture."""
    global _ASSET_ICONS
    if _ASSET_ICONS is None:
        icons = {}
        try:
            with zipfile.ZipFile(_asset_root('icon.zip')) as archive:
                for entry in archive.namelist():
                    if entry.startswith('icon/') and _ICON_NAME.match(entry[5:]):
                        data = archive.read(entry)
                        if data.startswith(b'\x89PNG\r\n\x1a\n'):
                            icons[entry[5:]] = data
        except (OSError, zipfile.BadZipFile):
            pass
        _ASSET_ICONS = icons
    return _ASSET_ICONS.get(name)


def _sprite_file_of(name):
    """The sprite file of ``name`` as the assets have it, or None: a form without a sprite
    of its own gets that of its species (pending issue 142) -- one hyphen segment less at a
    time down to the species (Necrozma-Dawn-Wings: Necrozma-Dawn, then Necrozma)."""
    stem = str(name).replace(' ', '-').lower()
    while True:
        fname = stem + '.gif'
        if _sprite_is_gif(('pkm',), fname):
            return fname
        if '-' not in stem:
            return None
        stem = stem.rsplit('-', 1)[0]


def sprite_url_of(name):
    """Where the front sprite of ``name`` is served from (``/assets/pkm/<name>.gif``), or
    None when the assets have none."""
    fname = _sprite_file_of(name)
    return None if fname is None else 'assets/pkm/' + quote(fname)


def _icon_is_picture(key):
    data = _icon_entry(key + '.png')
    return data is not None and data.startswith(b'\x89PNG\r\n\x1a\n')


def _icon_file_of(name):
    """The file of ``name``'s small icon as ``icon.zip`` has it, or None: a form with no icon
    of its own gets that of its species -- one hyphen segment less at a time down to the
    species --, and an entry that is not a picture counts as missing, for the form and for
    the species (pending issues 98, 99 and 100).  As ``team_art.mini_icon`` resolves them."""
    key = icon_key(name)
    stem = str(name)
    while not _icon_is_picture(key) and '-' in stem:
        stem = stem.rsplit('-', 1)[0]
        key = icon_key(stem)
    return key + '.png' if _icon_is_picture(key) else None


def icon_url_of(name):
    """Where the small icon of ``name`` is served from (``/assets/icon/<key>.png``), or
    None when the assets have none that is a picture."""
    key = _icon_file_of(name)
    return None if key is None else 'assets/icon/' + key


def _asset_urls(view):
    """The pictures of a view model become the files the assets really have (pending issues
    100 and 142): a form without art of its own gets that of its species, an entry that is not
    a picture gets none -- what the setup dialog's previews already showed.  The switch slots
    take the small icons of ``icon.zip``, the two team rows the sprites of ``pkm/``; the page
    prefixes the directories as it did (web/battle.js)."""
    if not isinstance(view, dict):
        return
    for slot in view.get('switch', ()):
        slot['picture'] = _icon_file_of(slot['name']) or ''
    for row in ('team', 'foe_team'):
        for one in view.get(row, ()):
            # the foe's entries carry no name (the view model does not have one): their picture
            # already is the file's name, and the file's name round-trips through the same rule
            fname = _sprite_file_of(one.get('name') or one['picture'][:-4])
            one['picture'] = fname or ''


class PageView(object):
    """What the server works out for the battle window of one page, as the desktop window works it out for itself
    (``ui/battle_window.py``: ``present`` and ``_refresh_prompt``): with each message of the seat the page is given its
    view model (``ui/presenter.py``, ``Presenter.feed``) and the wording of the turn prompt for the moments at which no
    message comes (``Presenter.prompts``); with a message that is a beat, the view models of the states the window is
    set to along it (``cues``) and where the weather or the terrain is another at a cue than at the beat's end
    (``fields``).  ``LocalBattle`` and ``OnlineLink`` have one each; ``tools/ui_dump.py`` stands in with the same.

    The window's memory is kept here, as the desktop window keeps it: what it was asked last, until it answers
    (``answered``) or another battle begins (``reset``) -- a message says what it is asked only when it asks, so
    between an answer and the next ask nothing is lit.  What was on the field at the message before, the presenter
    remembers; the page compares that itself for the two edges of its HP bars (a beat cut short: the page was set to
    what the server cannot know).  ``me`` is the seat's own name, for the prompts that say who lost.

    A message is fed from the thread that reads the game and answered from the thread that reads the page: guarded.
    """

    def __init__(self, online, me, log=None):
        self._lock = threading.Lock()
        self._me = me
        self._presenter = Presenter(online=online)
        self._asked = None                 # what the page was asked last (an ``action_required``); None: nothing
        self._log = log or (lambda text: None)

    def reset(self):
        """Another battle (the window's ``flush_ui``): nothing was seen of it yet, and it is asked for nothing."""
        with self._lock:
            self._presenter.reset()
            self._asked = None

    def answered(self):
        """The page sent an action (``Client_UI.send_action``): it is asked for nothing until a message says so."""
        with self._lock:
            self._asked = None

    def message(self, msg):
        """What the page is sent for a message of the seat: ``msg`` as it was sent so far -- its ``state``, ``log``,
        ``action_required`` and a ``beat`` (the page keeps these as the snapshots of its replay and animates from
        them) -- with ``view`` and ``prompts``, and for a beat its ``cues`` (and ``fields``, where any of its cues
        has the field another than at its end).  A state the presenter cannot read (no state of this engine) is sent
        as it was, without them, and said in the log: the page shows of it what it can, as it did when it worked the
        view out itself, and the battle goes on."""
        message = {'state': msg.get('state'), 'log': msg.get('log'),
                   'action_required': msg.get('action_required')}
        beat = msg.get('beat')
        if beat is not None:
            message['beat'] = beat
        try:
            with self._lock:
                if msg.get('action_required'):
                    self._asked = msg['action_required']     # what it was asked lasts until it is told otherwise
                view, prompts, cues, fields = _shown_with(self._presenter, msg['state'], self._asked, beat, self._me)
        except Exception as e:
            self._log('the view of a message for the page could not be worked out: %r' % e)
            return message
        message['view'], message['prompts'] = view, prompts
        _asset_urls(view)
        if beat is not None:
            for cue in cues or ():
                _asset_urls(cue)
            message['cues'] = cues
            if any(field is not None for field in fields):
                message['fields'] = fields
        return message


def views_of_replay(snapshots, online, replay_only):
    """``{'views', 'prompts', 'cues'}`` of the snapshots of a replay: three lists with an entry a snapshot -- what
    ``PageView.message`` gives a page for a message of its battle, as the page's window shows a replay (``replaying``:
    ``buttons`` is None and the flags of no battle are touched; ``replay_only``: a window opened from the lobby's row
    of the replay) -- and ``fields`` where a snapshot's beat has the field another at a cue than at its end.  A
    presenter of its own, fed the snapshots in their order and asked for nothing before the first ask a snapshot comes
    with; the two edges of the HP bars it says are not the page's (``PageView``).  Raises on a snapshot whose state the
    presenter cannot read."""
    presenter, asked, out = Presenter(online=online), None, {'views': [], 'prompts': [], 'cues': []}
    fields = []
    for snap in snapshots:
        if snap.get('action_required'):
            asked = snap['action_required']
        view, prompts, cues, field = _shown_with(presenter, snap['state'], asked, snap.get('beat'), None,
                                                 replay_only=bool(replay_only), replaying=True)
        _asset_urls(view)
        for cue in cues or ():
            _asset_urls(cue)
        out['views'].append(view)
        out['prompts'].append(prompts)
        out['cues'].append(cues)
        fields.append(field)
    if any(field is not None for field in fields for field in field or []):
        out['fields'] = fields
    return out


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
    """One page connected to the game server, as ``app.desktop.Client`` is one window's.

    What the page sends: ``login`` (user name, password, team), ``action``, ``surrender``,
    ``rematch`` and ``disconnect``.  What it gets back: ``open``, ``error`` and ``closed``
    for the connection itself, ``text`` for a message of the server that is not a game
    state (a wrong password, a line the operator typed), and ``game`` for a state.

    To the game server it speaks the online protocol, version 2 (``net/protocol.py``: frames of JSON, one a line).
    To the page it speaks as it did, and since batch 4h of the refactor (2026-12-10) each state goes with the view
    model of its window (``PageView``): the page does not know the number of the request it answers -- the gateway
    does (``protocol.Messages``), and names it in the answer.
    """

    def __init__(self, web, ws):
        self._web = web
        self._ws = ws
        self._tcp = None                      # the _TcpSession to the game server
        self._lock = threading.Lock()
        self.protocol = protocol.Messages()   # what the frames of the game server mean for the page
        self._gave_up = False                 # the page gave up before the server named its battle: said then
        self._rematch_kept = None             # the page asked for another battle before it was named: sent then
        # what the page's window is told of each message (PageView); made anew at the login, with the seat's name
        self._view = PageView(True, None, web.log)
        # what this link tells the page, in the order it comes to it, sent at the page's pace (session/play.py): the
        # game server sends a step at once; a message of the game is sent 0.2 seconds after the one before it, the
        # rest (a line of the server, ``closed``) as soon as what came before it was.  Fed on the thread that reads
        # the game server, sent by the ticker's thread.
        self._ticker = Ticker('web-online')
        self._play = PlayQueue(self._send, self._ticker.later, latency=LATENCY)

    def _send(self, held):
        """(The ticker's thread.)  The play queue sends the page these frames, as one thing."""
        for frame in held:
            self._ws.send(_WebSocket.TEXT, frame)

    def _tell(self, message, pace=None):
        """The page is to be told ``message``: queued behind what came before it, sent after ``pace`` seconds (the
        pace of a line when ``None``; 0 for what is not a message of the game)."""
        self._play.put(json.dumps(message).encode('ascii'), pace=pace)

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
        self._play.close()
        self._ticker.close()

    # ---- what the page sends -------------------------------------------------

    def _handle(self, message):
        kind = message.get('kind')
        if kind == 'login':
            self._login(message)
        elif kind == 'action':
            self._action(message)
        elif kind == 'surrender':
            self._surrender()
        elif kind == 'rematch':
            wire = message.get('team')
            problem = team_wire_problem(wire) if wire is not None else None
            if problem is None:
                self._rematch(wire.strip() if wire else 'RANDOM')
        elif kind == 'disconnect':
            self._disconnect()

    def _login(self, message):
        with self._lock:
            if self._tcp is not None:
                return
        username, password, wire = message.get('username'), message.get('password'), message.get('team')
        # The page is not allowed a "$" in its name or "|TEAM|" in its password (nor may they be empty or long):
        # the desktop client sends them unchecked.  It made no login the server could read while the login was
        # one line of the server's own (a "$" separated its fields); the frame of the protocol takes them as they
        # are, and the page's messages are what they were.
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
        # the login frame, as ``Client.on_connected`` sends it; a page that comes back (it was reloaded) is a new
        # link and names no frame it dealt with: it is given all that the server kept for its seat
        self.protocol, self._gave_up = protocol.Messages(), False
        # its window's view models from here: a page that comes back is a new link, asked for nothing yet, and it
        # is its seat's name that says who lost (``Client.my_player_name``: the login name online)
        self._view = PageView(True, username.strip(), self._web.log)
        with self._lock:
            self._tcp = session
        pump = threading.Thread(target=self._pump, args=(session,), name='web-online-link')
        pump.daemon = True
        pump.start()
        self._ws.send_json({'kind': 'open'})
        self._to_frame(self.protocol.login(username.strip(), password, wire.strip()))

    def _action(self, message):
        action_type, item = message.get('type'), message.get('item')
        # Whole numbers only, where a move's go.  The frame the game server answers names a request; the answer of
        # the page names the request of the ask handed to it last -- the server drops an answer to any other.
        if not (_is_int(action_type) and _is_int(item) and 0 <= action_type <= 4 and 0 <= item <= 5):
            return
        # the page's window keeps the ask no longer (``Client_UI.send_action``), whatever the game server does with it
        self._view.answered()
        game, request = self.protocol.game, self.protocol.asked
        if game is None or request is None:
            return                            # the page was asked for nothing: there is nothing to answer
        self._to_frame({'type': 'answer', 'game': game, 'request': request,
                        'action': {'type': action_type, 'item': item}})

    def _surrender(self):
        """The page gives its battle up.  The frame names the battle, which the server says with the seat (``hello``)
        or at the end of what a page that comes back is given again (``resume``): asked before that, it is kept
        and handed in then -- it used to be dropped, and the page that had just come back could not give up."""
        if self.protocol.game is None:
            self._gave_up = True
            return
        self._to_frame({'type': 'surrender', 'game': self.protocol.game})

    def _rematch(self, wire):
        """The page asks its battle again.  The frame names the battle, which the server says with the seat
        (``hello``) or at the end of what a page that comes back is given again (``resume``): asked before
        that, it is kept and handed in then, as its giving up is -- it used to be dropped without a word,
        and the rematch of a page that had just come back did nothing (pending issue 170).  A page that is
        not seated yet (it has only logged in) keeps it too: the server ignores a rematch for a battle
        that has not ended, and the seat's own battle is named as it is dealt a seat."""
        if self.protocol.game is None:
            self._rematch_kept = wire
            return
        self._to_frame({'type': 'rematch', 'game': self.protocol.game, 'team': wire})

    def _seated(self):
        """What was asked for before the server named the battle is handed in now (``_deal``)."""
        if self._rematch_kept is not None:
            wire, self._rematch_kept = self._rematch_kept, None
            self._rematch(wire)

    def _to_frame(self, frame):
        """``frame`` (``net/protocol.py``) on the line to the game server."""
        with self._lock:
            session = self._tcp
        if session is not None:
            try:
                session.sock.sendall(protocol.encode(frame))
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
        reader = protocol.Reader()
        try:
            while True:
                chunk = session.sock.recv(65536)
                if not chunk:
                    break
                self._deal(reader.feed(chunk))
        except (OSError, protocol.TooLong):
            pass
        finally:
            with contextlib.suppress(OSError):
                session.sock.close()
            with self._lock:
                if self._tcp is session:
                    self._tcp = None
            if session.report:
                self._tell({'kind': 'closed'}, pace=0)    # after what the page was not sent yet of its battle

    def _deal(self, frames):
        """The frames of the game server as the page reads them: what ``protocol.Messages`` makes of them.  Each
        goes to the page through the play queue, in this order."""
        for frame in frames:
            # a battle of its own begins (``hello``): the page cleared its window for it when it asked for the rematch
            if isinstance(frame, dict) and frame.get('type') == 'hello':
                self._view.reset()
            message = self.protocol.take(frame)
            if message is None:
                continue
            if isinstance(message, str):
                self._tell({'kind': 'text', 'text': message}, pace=0)
            else:
                message = self._view.message(message)
                message['kind'] = 'game'
                self._tell(message)
        if self._gave_up and self.protocol.game is not None:
            self._gave_up = False                          # the page gave up while it was given what it missed
            self._surrender()
        self._seated()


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
    """One page's battles against the computer: ``Client`` of ``app/desktop.py`` for a seat
    that is played in a browser.  What ``Game`` needs of a client is ``set_game`` and
    ``recv_msg``; what the page needs is everything ``Client_UI`` calls on ``Client``."""

    uid = 1                                   # the human sits at seat 1 (names[1])

    def __init__(self, web, ws):
        self._web = web
        self._ws = ws
        self.game = None
        self._watching = False    # the page asked to animate the battle (``watch``)
        # what the page's window is told of each message (PageView): the page sits at seat ``uid``, and that seat's
        # name says who lost (``Client.my_player_name``)
        self._view = PageView(False, names[self.uid], web.log)
        # what the page is told of its seat, sent at the seat's pace (session/play.py): put as the game tells it,
        # on the thread of the battle, and sent by the ticker's thread when its turn comes
        self._ticker = Ticker('web-pve')
        self._play = PlayQueue(self._send, self._ticker.later, latency=LATENCY)

    # ---- the side Game talks to -----------------------------------------------

    @property
    def play(self):
        """This seat's play queue: what the page is told, sent at its pace.  Given to the session of the battle
        (``session/match.py``), so that the page's answer counts only once the ask was sent to it."""
        return self._play

    def set_game(self, game):
        self.game = game

    def recv_msg(self, msg):
        """A message of the seat, as the game tells it (the thread of the battle): what the game said, with the view
        model of the page's window (``PageView.message``), worked out here and now.  It goes into the play queue as
        the JSON the page will read -- a copy, for the engine goes on and changes the state --, and is sent when its
        turn comes.  How long a beat takes the page to show is what the queue waits for ``presented``, and the
        pace of a line is the game's (``BattleLog.latency``)."""
        message = self._view.message(msg)
        message['kind'] = 'game'
        game = self.game
        if game is None:
            return                  # the page went away and its battle is being stopped: nothing more is sent
        beat = msg.get('beat')
        self._play.put((json.dumps(message).encode('ascii'), bool(message['action_required'])),
                       beat=game.beat_seconds(beat) if beat else None,
                       asked=bool(message['action_required']), pace=game.log.latency)

    def _send(self, held):
        """(The ticker's thread.)  The play queue sends the page these frames, as one thing.  An ask is told to the
        session first: from here the page's answer counts, and the page cannot answer before it has the ask."""
        for frame, asked in held:
            if asked:
                session = getattr(self.game, 'session', None)
                if session is not None:
                    session.ask_shown(self.uid)
            self._ws.send(_WebSocket.TEXT, frame)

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
            if kind == 'watch':
                self.watch(message.get('on') is True)
            elif kind == 'presented':
                self.presented()
            elif kind == 'start':
                # another battle: the page cleared its window before it asked (``flush_ui``) -- asked for nothing yet
                self._view.reset()
                self.start_local_battle(team_choice(message.get('team')), message.get('ai_level'),
                                        message.get('rematch') is True)
            elif kind == 'action':
                action_type, item = message.get('type'), message.get('item')
                if (_is_int(action_type) and _is_int(item) and 0 <= action_type <= 4
                        and 0 <= item <= 5):
                    # the page's window keeps the ask no longer (``Client_UI.send_action``); said before the answer
                    # is handed in, so that what the session sends next is worked out asked for nothing
                    self._view.answered()
                    if self.game is not None:
                        self.answer(action_type, item)
            elif kind == 'surrender':
                self.request_surrender()

    def start_local_battle(self, team_choice=None, ai_level=None, rematch=False):
        """``Client.start_local_battle``, behind what the setup dialog checks before it
        accepts (the team passed its check, the level is one on offer): a page could send
        anything."""
        if rematch:
            old = self.game
            if old is None:
                return
            if getattr(old, 'play_mode', '1p') != '1p':
                self._status('Rematch is only available in 1P vs AI.')
                return
            old.shutdown_and_join()
            self._play.clear()                  # another battle: nothing of the one before is sent to the page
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
        self._watch_game(game)               # what the page asked for before: it holds for every battle
        # The session plays it (session/session.py): the computer's seat answers where it is asked, the page's
        # answers come in through ``answer``, and what the game tells a seat goes to the client of that seat.
        # It ends the battle itself should the engine raise: the page is told that it is over (the desktop
        # window used to wait for ever, PENDING_ISSUES 73), and in words when it ended before it began.
        play_local(game, ended=[None, self._ended])

    def apply_team_choice_to_player(self, choice):
        if self.game is None or self.uid >= len(self.game.players):
            return
        player = self.game.players[self.uid]
        if hasattr(player, 'apply_team_choice'):
            player.apply_team_choice(choice)

    def answer(self, action_type, item):
        """The page chose a move or a Pokémon to come in: this seat's answer to the request it is asked now, and
        to no other (``session/human.py``), as the desktop window's click is."""
        session = self.game.session
        session.agents[self.uid].answer({'type': action_type, 'item': item})

    def watch(self, on):
        """The page animates the battle from now on (``on``) or takes it event by event again.  It holds
        for the battle being played and for those that follow; the events reach the page in beats
        (``ui/beats.py``), which is what lets it play a move as one thing.  Without animations in the
        assets there is nothing to play, and the events go on one by one.  A beat the page is being sent is
        not waited for any more (the page cut it short when its animations went off, and will not say it
        showed it)."""
        self._watching = on
        self._play.beats(on)
        self._watch_game(self.game)

    def _watch_game(self, game):
        if game is not None:
            game.watch(self._web.fx() if self._watching else None)

    def presented(self):
        """The page has shown the beat it was sent (``web/fx.js``): what is queued behind it is sent next.  The
        battle itself goes on without waiting for it (``session/play.py``)."""
        self._play.shown()

    def request_surrender(self):
        if self.game is not None:
            self.game.session.surrender(self.uid)      # handed to the session: seen to where it looks next

    def close(self):
        """The page went away: stop its battle (``Client_UI._shutdown_battle_environment``), and send it nothing
        more of it."""
        game, self.game = self.game, None
        self._play.close()
        self._ticker.close()
        if game is not None:
            game.shutdown_and_join()

    def _ended(self, outcome):
        """The session is over (``Outcome`` of the game that ended last).  A battle the engine's error ended before
        the teams were there sends the page no state to show -- a seat is told nothing before it has a team -- so
        it is told in words."""
        game = self.game
        if outcome.kind == CRASH and game is not None and not all(player.pkms for player in game.players):
            self._status('The battle ended before it started.')

    def _status(self, text):
        self._ws.send_json({'kind': 'status', 'text': text})


# ---------------------------------------------------------------------------
# A game of PokeShark for one page: the connection of the game's own link
# ---------------------------------------------------------------------------

class SharkGame(object):
    """One page's game of PokeShark (``/shark/ws``).  What the page and the game say to each other is the
    game's own to handle: ``ui/games.py`` loads its package, and ``pokeshark.server.SharkLink`` takes what the
    page sends, checks it, hands it to the game and sends the page what to draw -- nothing of it is looked at
    here.  This carries what the connection yields to that link and ends the game with the page, as the game's
    own ``serve.py`` does.  One connection is one game: a game that ended is kept under ``saves/pokeshark``
    (where the desktop lobby keeps it), one that did not end is dropped.  ``table`` is the game being played,
    for a test to look at."""

    def __init__(self, web, ws, game):
        self._ws = ws
        self._gone = game.Gone                     # the link's word for a page that can no longer be written to
        self.link = game.SharkLink(self._send, data_dir=os.path.join(web.project_root, lobby_games.POKESHARK_RECORDS),
                                   where='lobby')

    def _send(self, message):
        """Put one message of the link on the wire; ``Gone`` when that could not be (the WebSocket here says so
        by its return, the link by an exception)."""
        if not self._ws.send_json(message):
            raise self._gone('the page is gone')

    @property
    def table(self):
        return self.link.table

    def run(self):
        link = self.link
        try:
            link.hello()                          # what the set-up offers: the page is at its set-up then
            for opcode, payload in self._ws.messages():
                if opcode != _WebSocket.TEXT:
                    continue
                try:
                    message = json.loads(payload.decode('utf-8'))
                except (UnicodeDecodeError, ValueError):
                    link.refuse('a message is JSON')
                    continue
                link.handle(message)
        except self._gone:
            pass

    def close(self):
        """The page went away (or the server stops): the game is dropped, one that had ended being kept."""
        self.link.close()


def team_choice(obj):
    """The team a page sends for a local battle, as ``TeamChoice``, or None when it is none.
    Only what the setup dialog would have let through gets through here: the tier is one of
    ``TIERS`` or none, a preset is one there is, and the team passed the check the dialog
    makes before it accepts (``team_problem``).  A random team may name the preset the dialog
    drew and showed (``preset_id``): the battle plays it when the game is of its tier, as the
    desktop client does (``ui.ui_player.myPlayer.apply_team_choice``)."""
    if not isinstance(obj, dict):
        return None
    mode = obj.get('mode')
    tier = obj.get('tier')
    if tier is not None and tier not in TIERS:
        return None
    if mode == 'random':
        drawn = obj.get('preset_id')
        if drawn is not None and (not _is_int(drawn) or team_problem(_preset_text(drawn)) is not None):
            return None
        return TeamChoice(mode='random', preset_id=drawn, tier=tier)
    if mode == 'preset':
        preset = obj.get('preset_id')
        if not _is_int(preset):
            return None
        text = _preset_text(preset)                   # what does not pass the check is refused, as in the dialog
        if text is None:
            return None
    elif mode == 'text':
        text = obj.get('showdown_text')
        if not isinstance(text, str) or len(text) > MAX_TEAM_TEXT:
            return None
        preset = None
    else:
        return None
    if team_problem(text) is not None:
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
            elif path == '/api/presets':
                if self._accepts_gzip():
                    self._json(None, head=head, packed=self.web.presets_gzipped())
                else:
                    self._json(self.web.presets(), head=head)
            elif path.startswith('/api/'):
                self._fail(404, 'no such endpoint', head)
            elif path.startswith('/assets/'):
                self.web.asset(self, path[len('/assets/'):], head)
            elif path.startswith(SHARK_FILES):
                self.web.shark_file(self, path[len(SHARK_FILES):], head)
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
                    '/api/replay/save': self.web.replay_save,
                    '/api/replay/open': self.web.replay_open,
                    '/api/replay/views': self.web.replay_views}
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
    (``net/server.py``): usually the same process, over the loopback interface.
    ``game_host=None`` offers no online play.
    """

    def __init__(self, web_host='0.0.0.0', web_port=DEFAULT_WEB_PORT, game_host='127.0.0.1',
                 game_port=DEFAULT_GAME_PORT, project_root=None, max_pve=DEFAULT_MAX_PVE,
                 max_shark=DEFAULT_MAX_SHARK):
        self.web_host = web_host
        self.web_port = web_port
        self.game_host = game_host
        self.game_port = game_port
        self.project_root = os.path.normpath(project_root) if project_root else _project_root()
        # where /api/replay/save writes (a test points this at a temporary directory: pending issue 133)
        self.replays_dir = os.path.join(self.project_root, 'replays')
        self.max_pve = max_pve
        self.max_shark = max_shark
        self.port = None
        self.ws_paths = ('/ws/online', '/ws/pve', SHARK_WS)
        self._http = None
        self._thread = None
        self._links = set()
        self._lock = threading.RLock()         # _links, _pve, _shark, _icons, _sprites, _moves, the gzip cache
        self._pve = 0
        self._shark = 0
        self._icons = None                     # name -> bytes, read from icon.zip on first use
        self._sprites = None                   # the names of the files under pkm/, listed once
        self._moves = None                     # the move table, plain and gzipped
        self._fx = False                       # the animations of the assets (fx/index.json); False: not looked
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
    def shark_open(self):
        """Games of PokeShark on the pages right now (at most ``max_shark``)."""
        with self._lock:
            return self._shark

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
        shark = path == SHARK_WS
        game = self.shark_page() if shark else False    # False: not looked for; None: the game has no page here
        with self._lock:
            if self._http is None:                 # stopped while the handshake was under way
                ws.close(1001, 'server stopped')
                return
            self._links.add(ws)
            busy = (pve and self._pve >= self.max_pve) or (shark and self._shark >= self.max_shark)
            if pve and not busy:
                self._pve += 1
            if shark and not busy:
                self._shark += 1
        try:
            if busy:
                ws.send_json({'kind': 'status', 'text': BUSY_SHARK if shark else
                              'Too many battles against the computer are being played; try again later.'})
                ws.close(1013, 'busy')
                return
            if pve:
                link = LocalBattle(self, ws)
            elif shark:
                if game is None:                   # its repository is not checked out, or has no page for a browser yet
                    ws.send_json({'kind': 'status', 'text': NO_SHARK})
                    ws.close(1000, 'no game')
                    return
                link = SharkGame(self, ws, game)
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
                if shark and not busy:
                    self._shark -= 1
                self._links.discard(ws)
            ws.close()

    # ---- the lobby's other games (ui/games.py) -------------------------------------

    def games(self):
        """The games the lobby lists besides the battle, as its page in a browser needs to know them
        (``web/lobby.js``): a row each -- the page it is on, what its row and its page are called, its icon --
        and whether its page for a browser is here; where it is not, the sentence that says how to get it
        (the desktop's status bar says the same, ``ui/games.py``)."""
        return [{'page': game.page, 'name': game.name, 'caption': game.caption, 'icon': game.icon,
                 'here': bool(game.web and game.web()), 'missing': game.missing} for game in lobby_games.GAMES]

    def shark_page(self):
        """What handles the messages of PokeShark's page in a browser (the game's ``server`` module), or
        ``None`` where the game's page for a browser is not here (``ui/games.py``)."""
        return lobby_games.pokeshark_page()

    # ---- what the dialogs of the desktop client do in Python -----------------------

    def config(self):
        """What the page takes from this repository: the lists and tables of its dialogs
        and of its wording (``engine/ids.py``), so they are written down once."""
        return {
            'game': None if self.game_host is None else {'port': self.game_port},
            'presets': list_preset_team_ids(),
            # the tiers of the setup dialog, each with the presets it puts on offer
            'tiers': [{'name': name, 'label': TIER_LABELS[name], 'presets': list_preset_team_ids(name)}
                      for name in TIERS],
            'ai_levels': list(AI_LEVELS),
            'ai_labels': dict(AI_LEVEL_LABELS),
            # what the setup dialog says of each level: its name on the list and the note under it
            'ai_names': dict(AI_LEVEL_NAMES),
            'ai_notes': dict(AI_LEVEL_NOTES),
            # the tags the presets are filtered by, in the order the dialog offers them
            'preset_tags': list(TAGS),
            'color': dict(Color),
            'names': list(names),
            # the turn prompt of a window that was cleared and has no message yet (web/battle.js flush_ui): by the
            # mode of the window, as ui/presenter.py words it.  The rest of the wording comes with each message
            # since batch 4h of the refactor, worked out by the server (PageView)
            'cleared_prompt': {mode: Presenter(online=mode == 'online').prompts()['sent']
                               for mode in ('offline', 'online')},
            # the words of the window's own chrome (ui/format.py LABELS: the titles of its sections and the names
            # of its ways into what is not on show), that the page and the desktop window say the same
            'labels': dict(LABELS),
            'assets': os.path.isdir(self._asset_root('pkm')),
            # whether the assets carry battle animations (resource/assets/fx/): a page can animate then
            'fx': self.fx() is not None,
            # the stones whose picture the assets carry, by the power that takes them (resource/assets/powers/
            # mega/ and powers/z/): the page's two powers show them on their buttons (web/battle.js _power_stone)
            'power_stones': self.power_stones(),
            'max_replay_bytes': MAX_REPLAY_BYTES,
            # the games the lobby lists besides the battle (ui/games.py): a row each where its page for a browser is here
            'games': self.games(),
        }

    def power_stones(self):
        """The stones whose picture the assets carry, for each of the two powers: ``{'mega': [...], 'z': [...]}``
        with the names of the pictures in resource/assets/powers/<power>/ (powers/mega.png and z.png are the
        marks themselves and are not among them), sorted.  An empty list where the assets have no such folder."""
        stones = {}
        for kind in _POWER_STONE_KINDS:
            try:
                names = os.listdir(self._asset_root('powers', kind))
            except OSError:
                names = []
            stones[kind] = sorted(name[:-4] for name in names if _POWER_STONE_NAME.match(name))
        return stones

    def fx(self):
        """The animations the assets carry: what ``tools/anim_import.py`` wrote into
        ``resource/assets/fx/index.json`` (``main/beats.catalog``), looked at once; None when there are
        none."""
        with self._lock:
            if self._fx is False:
                path = self._asset_root('fx', 'index.json')
                self._fx = beats.catalog(path) if os.path.isfile(path) else None
            return self._fx

    def moves(self):
        """``data/moves.py`` as the tooltips read it (``ui/presenter.py``, ``ui.format.move_to_tip``):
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

    def presets(self):
        """What the browser of the preset teams shows of each preset
        (``ui.preset_catalog.load_presets``, as the desktop dialog lists them): its name, its
        six species with the icon of each as the assets have it (``icon_url``), and its tags,
        by preset id.  Read from ``team/`` each time it is asked for, so a preset added while
        the server runs is on the list as well."""
        table = {}
        for preset in load_presets(list_preset_team_ids()):
            table[preset.tid] = {'label': preset.label, 'slug': preset.slug, 'file': preset.file,
                                 'species': preset.species,
                                 'icons': [self.icon_url(name) for name in preset.species],
                                 'tags': preset.tags, 'named': sorted(preset.named), 'tier': preset.tier}
        return table

    def presets_gzipped(self):
        # not kept from one request to the next: see presets()
        return gzip.compress(json.dumps(self.presets(), ensure_ascii=False).encode('utf-8'), 6)

    def _team_text(self, body):
        """``TeamSelectionDialog._team_text``: the Showdown text the source points at, or why
        there is none (a preset that is not one of this repository's, or cannot be read)."""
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

    def team_preview(self, handler):
        """POST ``{"mode": "preset"|"text", "preset": id, "text": str}``: the team the setup
        dialog previews, checked the one way the desktop dialog checks a team
        (``ui.team_check.check_team``).  ``{"text", "check", "text_view"}``: what was
        checked, how its check went with each of its places (``check_json``), and the text
        view of it (``describe_check``); ``{"error"}`` when a preset cannot be read."""
        body = handler._json_body(MAX_TEAM_TEXT * 4)
        if body is None:
            return
        text, error = self._team_text(body)
        if error is not None:
            handler._json({'error': error})
            return
        check = check_team(text)
        heads = sheet_heads(text) if check.built else []
        handler._json({'text': text, 'check': check_json(check, self.sprite_url, heads),
                       'text_view': describe_check(check, [head[1] for head in heads])})

    def replay_save(self, handler):
        """POST ``{"snapshots": [...], "seat": <the seat's name>}``: a replay, written as the desktop client writes it
        (``session/replay.py``: ``.pbr.gz`` under ``replays/``); ``{"path"}`` is answered.  ``{"error"}`` (400) for
        what is no replay, and for a state that holds what a replay cannot carry (a NaN): nothing is left on disk."""
        body = handler._json_body(MAX_REPLAY_BYTES)
        if body is None:
            return
        snapshots, seat = body.get('snapshots'), body.get('seat')
        if not valid_snapshots(snapshots):
            handler._fail(400, 'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).')
            return
        out_dir = self.replays_dir
        os.makedirs(out_dir, exist_ok=True)
        name = datetime.now().strftime('battle_%Y%m%d_%H%M%S_%f') + replay.SAVE_SUFFIX   # as the desktop client
        path = os.path.join(out_dir, name)
        try:
            replay.write(path, snapshots, seat if isinstance(seat, str) else None, limit=MAX_REPLAY_BYTES)
        except replay.ReplayError as e:
            handler._fail(400, 'Could not save replay:\n%s' % (e,))
            return
        handler._json({'path': path})

    def replay_open(self, handler):
        """POST the bytes of a file of a replay (``.pbr`` or ``.pbr.gz``, ``session/replay.py``; until batch 4i of the
        refactor a pickle ``.pkl``, which the program no longer opens -- ``tools/convert_replay.py`` turns it into
        this): the replay as JSON for the page to play -- with what its window is set to on each snapshot
        (``views_of_replay``: a window of the lobby's row of the replay shows replays only).  ``{"error"}`` (400) with
        the reason for what cannot be read: a file of the old format, a damaged or cut one, one that is no replay,
        and a snapshot whose state is no state of this engine."""
        data = handler._body(MAX_REPLAY_BYTES)
        if data is None:
            return
        try:
            header, snapshots = replay.loads(data, MAX_REPLAY_BYTES)
            count_nodes(snapshots)
            json.dumps(snapshots)                  # the page cannot show what JSON cannot carry
            shown = views_of_replay(snapshots, False, True)
        except replay.ReplayError as e:            # said with its reason (the old format among them)
            handler._fail(400, 'Could not read file:\n%s' % (e,))
            return
        except Exception as e:                     # a state the window cannot read, or what JSON cannot carry
            handler._fail(400, 'Could not read file:\n%s' % e)
            return
        handler._json(dict(shown, snapshots=snapshots))

    def replay_views(self, handler):
        """POST ``{"snapshots": [...], "online": bool, "replay_only": bool}``: what the page's window is set to when
        it replays snapshots of its own (the Replay button of a battle: the page kept each message),
        ``views_of_replay`` -- ``{"views", "prompts", "cues"}``; worked out here and kept nowhere.  ``{"error"}``
        (400) for what is no replay, and for a snapshot whose state is no state of this engine."""
        body = handler._json_body(MAX_REPLAY_BYTES)
        if body is None:
            return
        snapshots = body.get('snapshots')
        if not valid_snapshots(snapshots):
            handler._fail(400, 'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).')
            return
        try:
            count_nodes(snapshots)
            shown = views_of_replay(snapshots, body.get('online') is True, body.get('replay_only') is True)
            json.dumps(shown)                      # the page cannot show what JSON cannot carry
        except Exception as e:
            handler._fail(400, 'Could not read the replay:\n%s' % e)
            return
        handler._json(shown)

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

    def shark_file(self, handler, name, head):
        """``/shark/<file>``: a file of the page of PokeShark, straight from its directory in the game's repository
        (``ui/games.py`` POKESHARK_WEB) and only where that page is here: one file of that directory, by its name
        and in a kind the lobby's own files are given in -- never a page of its own.  ``/shark/art/<address>``: a
        picture or the font of the game's theme, by an address of its model -- only what the game says it has."""
        if name.startswith(lobby_games.POKESHARK_ART):
            # the art of the game's theme: the game says which files it has and in what kind (ui/games.py) -- a
            # picture or a font of its theme, never anything else from its repository
            found = lobby_games.pokeshark_art(name[len(lobby_games.POKESHARK_ART):])
            if found is None:
                handler._reply(404, 'Not found\n', head=head)
                return
            self._send_file(handler, str(found[0]), found[1], 'no-cache', [], head, revalidate=True)
            return
        kind = _SHARK_TYPES.get(os.path.splitext(name)[1])
        if kind is None or not (_SHARK_NAME.match(name) and lobby_games.POKESHARK.web()):
            handler._reply(404, 'Not found\n', head=head)
            return
        self._send_file(handler, os.path.join(lobby_games.POKESHARK_WEB, name), kind, 'no-cache', [], head,
                        revalidate=True)

    def _sprite_path(self, parts, prefix):
        """The file of ``/assets/pkm/...`` as the assets have it: a form without a sprite of its
        own is served its species' (pending issue 142) -- one hyphen segment less at a time down
        to the species (Necrozma-Dawn-Wings: Necrozma-Dawn, then Necrozma) --, the same rule
        ``sprite_url_of`` follows, and a file that holds no GIF counts as missing (pending issue
        18: the assets once kept 404 pages).  Nothing else falls back."""
        name = parts[-1]
        if _sprite_is_gif(prefix, name):
            return self._asset_root(*prefix, name)
        stem, dot, ext = name.rpartition('.')
        while '-' in stem:
            stem = stem.rsplit('-', 1)[0]
            if _sprite_is_gif(prefix, stem + dot + ext):
                return self._asset_root(*prefix, stem + dot + ext)
        return self._asset_root(*prefix, name)     # the 404 says the missing name

    def asset(self, handler, rest, head):
        """``/assets/...``: the art under ``resource/`` (and the animations of ``resource/assets/fx/``)."""
        parts = rest.split('/')
        path = None
        if parts == ['avatar.png']:
            path = os.path.join(self.project_root, 'resource', 'avatar.png')
        elif parts == ['bg.png']:
            path = self._random_backdrop()
        elif len(parts) == 2 and parts[0] == 'pkm' and _SPRITE_NAME.match(parts[1]):
            path = self._sprite_path(parts, ['pkm'])
        elif len(parts) == 3 and parts[:2] == ['pkm', 'back'] and _SPRITE_NAME.match(parts[2]):
            path = self._sprite_path(parts[1:], ['pkm', 'back'])
        elif len(parts) == 2 and parts[0] == 'icon' and _ICON_NAME.match(parts[1]):
            data = self._icon(parts[1])
            if data is not None:
                handler._reply(200, data, 'image/png', [('Cache-Control', 'public, max-age=86400')], head)
                return
        elif len(parts) == 2 and parts[0] == 'powers' and parts[1] in _POWER_MARKS:
            path = self._asset_root('powers', parts[1])         # the marks of Mega and Z-Move (web/battle.js)
        elif (len(parts) == 3 and parts[0] == 'powers' and parts[1] in _POWER_STONE_KINDS
              and _POWER_STONE_NAME.match(parts[2])):
            # a stone the Pokémon on the field holds (web/battle.js _power_stone)
            path = self._asset_root('powers', parts[1], parts[2])
        elif parts == ['fx', 'index.json']:
            path = self._asset_root('fx', 'index.json')
        elif len(parts) == 3 and parts[0] == 'fx' and (
                parts[1] == 'clips' and _FX_CLIP.match(parts[2])
                or parts[1] in ('sheets', 'planes') and _FX_IMAGE.match(parts[2])
                or parts[1] == 'se' and _FX_SOUND.match(parts[2])):
            path = self._asset_root('fx', parts[1], parts[2])      # the animations (tools/anim_import.py)
        if path is not None:
            ext = os.path.splitext(path)[1].lower()
            kind = _FX_SOUND_TYPES.get(ext[1:], _STATIC_TYPES.get(ext, 'image/png'))
            # The backdrop is redrawn per request, so the browser must keep none of it;
            # the sprites, the icons and the animations are fixed art and cache for a day.
            cache = 'no-store' if parts == ['bg.png'] else 'public, max-age=86400'
            self._send_file(handler, path, kind, cache, (), head)
            return
        handler._reply(404, 'Not found\n', head=head)

    # ---- the art the page shows ---------------------------------------------------------
    # Where the page finds the art of a Pokémon, so that it does not have to guess at a file
    # for every form: found as the desktop dialog finds it (``ui.dialogs.team_art.sprite_path`` and
    # ``mini_icon``), a form without art of its own (Gastrodon-East) getting that of its species.

    def _random_backdrop(self):
        """The file of the battle backdrop the page is served under ``/assets/bg.png``:
        one of the battle BGs in ``resource/assets/bg/`` picked at random per request,
        or the single ``bg.png`` of the older assets when the folder has none."""
        folder = self._asset_root('bg')
        try:
            names = [n for n in os.listdir(folder) if n.lower().endswith(_BACKDROP_EXTS)]
        except OSError:
            names = []
        if names:
            return os.path.join(folder, secrets.choice(names))
        return self._asset_root('bg.png')

    def _sprite_files(self):
        return _asset_sprite_files()

    def sprite_url(self, name):
        return sprite_url_of(name)

    def icon_url(self, name):
        return icon_url_of(name)

    def _is_icon(self, key):
        return _icon_entry(key + '.png') is not None and _icon_entry(key + '.png').startswith(b'\x89PNG\r\n\x1a\n')

    def _icon(self, name):
        return _icon_entry(name)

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
# The entry point: the page, and with --online the game server, in one process
# ---------------------------------------------------------------------------

def main(argv=None):
    """``python serve.py``: serve the page, and with ``--online`` the game server of the
    online mode in the same process (it needs Redis, see ``net/server.py``).  Returns the
    exit status: 0 when stopped with Ctrl+C, 1 when a port could not be served or the game
    server asked for could not start."""
    parser = argparse.ArgumentParser(
        description='Serve the web battle client, and with --online the game server of the online mode.')
    parser.add_argument('--web-host', default='0.0.0.0', help='where the page is served (default: every interface)')
    parser.add_argument('--web-port', type=int, default=DEFAULT_WEB_PORT,
                        help='port of the page (default %(default)s)')
    parser.add_argument('--online', action='store_true',
                        help='start the game server too, in this process: online play for the pages and '
                             'for the desktop clients (run.py); it needs Redis')
    parser.add_argument('--port', type=int, default=DEFAULT_GAME_PORT,
                        help='port of the game server, with --online (default %(default)s)')
    parser.add_argument('--redis-host', default='127.0.0.1',
                        help='where the game server finds Redis, with --online (default %(default)s)')
    parser.add_argument('--redis-port', type=int, default=6380,
                        help='port of Redis, with --online (default %(default)s)')
    parser.add_argument('--max-pve', type=int, default=DEFAULT_MAX_PVE,
                        help='battles against the computer played at the same time (default %(default)s)')
    parser.add_argument('--max-shark', type=int, default=DEFAULT_MAX_SHARK,
                        help='games of PokeShark played at the same time (default %(default)s)')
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
    if args.online:
        # It was asked for: a game server that cannot start is an error, not a page without the online mode.
        from redis.exceptions import RedisError
        from net.server import Server
        game = Server()
        try:
            game.connect_redis(args.redis_host, args.redis_port)
        except (RedisError, OSError) as e:
            print('The game server was not started: Redis at %s:%d is not available (%r).'
                  % (args.redis_host, args.redis_port, e))
            return 1
        if not game.listen(QHostAddress.Any, args.port):
            print('The game server was not started: %s.' % game.errorString())
            return 1
        print('Game server listening on port %d (Redis %s:%d)'
              % (args.port, args.redis_host, args.redis_port))
        # What the server has to say (a client came or went, a rematch is waited for, a line it
        # could not read) was shown in the message area of the server window there used to be:
        # it goes to the output now.
        game.signals.status_updated.connect(print)
        game.signals.new_message.connect(print)

    web = WebServer(args.web_host, args.web_port,
                    game_host='127.0.0.1' if game is not None else None, game_port=args.port,
                    max_pve=args.max_pve, max_shark=args.max_shark)
    try:
        web.start()
    except OSError as e:
        print('The page could not be served on port %d: %s' % (args.web_port, e))
        return 1
    print('Web client: %s   (Ctrl+C stops)' % web.url)

    pressed = []

    def stop(signum, frame):
        """Ctrl+C: the stop itself is begun from the event loop (``stop_the_page``), not here."""
        if not pressed:
            pressed.append(signum)               # pressed again meanwhile: the stop is on its way
            QTimer.singleShot(0, stop_the_page)

    def stop_the_page():
        """The page stops first and the loop goes on running: the game server is told that the
        pages' connections went by a slot of its own, and such a slot must find the server
        alive (PyQt5 ends the process on an exception in a slot).  Stopped after the loop, as
        it used to be, a page that was logged in ended the process with an abort."""
        web.stop()
        if game is None:
            app.quit()
        else:
            QTimer.singleShot(int(_STOP_PAUSE * 1000), stop_the_game_server)

    def stop_the_game_server():
        game.stop()                              # the clients still connected say that they went: the loop runs on
        QTimer.singleShot(int(_STOP_PAUSE * 1000), app.quit)

    signal.signal(signal.SIGINT, stop)
    heartbeat = QTimer()                        # lets Python run, so that the signal above is seen
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(100)
    app.exec_()
    print('Stopped.')
    return 0
