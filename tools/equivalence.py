"""Equivalence of the engine and of the AIs, decision point by decision point.

``record`` plays a fixed list of games and stores, at every decision point, what each
side saw, what it was allowed to do, what the engine had logged since the point
before (with the text the battle log makes of it) and what was done.  ``verify`` plays
the recorded games again on the code of today and compares, field by field: the first
difference of every game that differs is reported with its game, decision point and
field.  A refactor of the engine is accepted when the record made before it verifies.

Two things are verified, separately:

* **engine** (``--mode engine``, the default): the recorded actions are replayed
  strictly on fresh seats (``ai.neural.env.replay_with``) and what the engine did
  with them is compared: observations, masks, events, text, result.
* **AI** (``--mode ai``): the players are created again with their seeds, samples and
  an unlimited time budget, and they decide again at every decision point of the
  replay; their choice, candidates and scores are compared.  The recorded action is
  what goes on, so one changed decision does not hide the others.

Two drivers, each with a record of its own (they are not compared with each other):

* ``--driver env``: ``ai.neural.env.BattleEnv``, as ``ai.neural.collect`` plays;
* ``--driver arena``: ``ai.arena.SyncGame``, as ``ai.arena`` and the league play.  The
  arena has no replay by actions: its game is played again as a whole, and what it
  reports (the log, the statistics, who won and why not) is compared too.  The same
  job is not the same game in the two: ``BattleEnv`` gives the engine a generator of
  its own, the arena draws everything from the module's ``random`` in the order it is
  asked.

What the clients are sent is recorded too (``ui``): the fixed scenarios played by the
game on this machine with the actions ``BattleEnv`` took, every message a seat gets and
every action it hands in, in order.  The samples cover the opening, moves, Mega and Z, a
switch inside the turn, both sides replacing, giving up, a rematch and a client that
comes back.  ``verify`` plays them again and compares the messages.  This is how that game
is held to ``BattleEnv`` too: a sample is made only when both played the same battle.
Since batch 4c of the refactor (2026-12-08) the game is the session's (``play_sessioned``);
the threaded game (``Game.mainloop``, ``play_threaded``) is its counterpart until batch 4e,
and the records were made by it.

The fixed scenarios of ``tests/equivalence_scenarios.json`` have a record of their own,
and so has what the engine costs: ``bench`` plays a fixed workload three times and
writes down its throughput, what the strategy AIs get done in their default time
budget, and the peak memory of a worker (the clone time is added when there is a clone).

From the repository root::

    # two corpora of 2000 games each, kept outside the repository
    python tools/equivalence.py record --games 2000 --seed 2026 --mirror --out <dir>/random.jsonl.gz
    python tools/equivalence.py record --ai AlphaPlayer --games 2000 --seed 2026 --mirror --out <dir>/alpha.jsonl.gz
    python tools/equivalence.py record --driver arena --ai AlphaPlayer --games 2000 --seed 2026 --mirror --out <dir>/arena-alpha.jsonl.gz

    # what the strategy AIs decided, with the scores they gave
    python tools/equivalence.py record --mode ai --ai SmartPlayer --samples default --games 20 --seed 2026 --out <dir>/smart.jsonl.gz

    python tools/equivalence.py record --scenarios tests/equivalence_scenarios.json --out <dir>/scenarios.jsonl.gz
    python tools/equivalence.py bench --out <dir>/performance.json

    # what the clients are sent; --corpus writes what each client gets, to drive a client with
    python tools/equivalence.py ui --out <dir>/ui/messages.jsonl.gz --corpus <dir>/ui/corpus

    python tools/equivalence.py verify <file>                 # the mode the record was made in
    python tools/equivalence.py verify <file> --mode engine   # the engine alone, of any record

The file is JSON lines, gzipped: the first line the manifest (the jobs with the texts of
their teams, the versions, a digest of everything the games depend on), then one line per
game (a record of samples: one line per sample, with the streams of its two seats).
``--games`` is the number of games in the file; with ``--mirror`` the teams come in
pairs, each pair played from both seats under its own number.  Verify never draws a team:
it plays the texts the record holds.  An observation is stored in full the first time and
afterwards as what changed in it, so the file stays small and every difference can still
be named field by field.

The record never overwrites an existing file: a baseline is made once, and a change in
behaviour gets a new record next to it.  Every command exits with 0 when all is the
same, 1 when something differs and 2 when a record cannot be used as it is.
"""
import argparse
import contextlib
import enum
import gzip
import hashlib
import inspect
import itertools
import json
import math
import multiprocessing
import os
import platform
import random
import re
import subprocess
import sys
import time
import traceback
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# The repository root goes first and this directory goes: run by its path, a script gets its
# own directory first, and no module of tools/ may stand in for what the engine imports.
sys.path[:] = [ROOT] + [path for path in sys.path
                        if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(HERE)]

FORMAT = 'pbe-equivalence'
VERSION = 1
CUT = 6                      # an observation is stored as its changes down to this depth
SAME = {'$same': True}
REMOVED = {'$removed': True}
OUTCOMES = ('decided', 'timeout', 'aborted', 'crash', 'setup-error', 'player-crash', 'no-loser',
            'record-error')
_INF = float('inf')
N_ACTIONS = 18                 # action ids as ai.neural.env numbers them (0-3 move, 4-7 mega, 8-11 Z, 12-17 switch)
ROUND_LIMIT = 300              # BattleEnv's: a game still going in this round is a timeout
SURRENDER = 'surrender'        # in the script of a seat of the threaded game: it gives up at this ask


class RecordError(Exception):
    """A record that cannot be used as it is: another format, cut short, a field missing."""


class Mismatch(Exception):
    """The game played is not the game recorded: ``(category, path, recorded, played)``.

    ``category`` names the field (``obs``, ``mask``, ``events``, ``action``, ``ai``,
    ``point``, ``points``, ``trace``, ``final.<key>``, ``output.<key>``, ``record``,
    ``error``) and ``path`` the place of the first difference (``$.points[12].obs.hp``).
    """

    def __init__(self, category, path, recorded, played):
        Exception.__init__(self)
        recorded = '<missing>' if recorded is _MISSING else recorded      # a plain value travels between processes
        played = '<missing>' if played is _MISSING else played
        self.category, self.path, self.recorded, self.played = category, path, recorded, played

    def __str__(self):
        return '%s: recorded %s, played %s' % (self.path, _short(self.recorded), _short(self.played))

    def __reduce__(self):                     # it comes back from a worker process
        return type(self), (self.category, self.path, self.recorded, self.played)


# ---------------------------------------------------------------- values as data
_ENGINE_TYPES = None


def _engine_types():
    """``(Pokemon, Player, EventMon, EventSeat)``: the engine's objects that are recorded by where they
    stand, and the two records an event tells of them (``engine.events``)."""
    global _ENGINE_TYPES
    if _ENGINE_TYPES is None:
        from main.pokemon import Pokemon
        from main.player import Player
        from engine.events import EventMon, EventSeat
        _ENGINE_TYPES = (Pokemon, Player, EventMon, EventSeat)
    return _ENGINE_TYPES


def normalize(value, depth=0):
    """A copy of an engine value as JSON data.

    Plain data is kept as it is.  A float that is not a number or is infinite, a tuple, a
    dictionary with keys that are not strings, a set, bytes and an enum are each written
    in a form of their own (``{'$float': 'nan'}``, ``{'$tuple': [...]}`` ...), so that
    nothing is lost and a difference in kind shows as a difference.  A Pokemon is
    ``{'$mon': [side, slot, name at that moment]}`` and a player ``{'$player': [side,
    name]}``, whether given as the engine's object or as the record an event carries:
    the values of the moment are not looked at again later.  A Pokemon says itself
    where it sits (``pid``, ``pkm_id``); it holds no seat.  Anything else is
    an error: nothing is written as its ``repr``.
    """
    if depth > 60:
        raise RecordError('a value nested deeper than 60 levels')
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        value = float(value)                 # a numpy float64 is a float too: it becomes a plain one
        if math.isnan(value):
            return {'$float': 'nan'}
        if math.isinf(value):
            return {'$float': 'inf' if value > 0 else '-inf'}
        return value
    pokemon, player, mon, seat = _engine_types()
    if isinstance(value, mon):
        return {'$mon': [value.player.pid, value.pkm_id, value.name]}
    if isinstance(value, seat):
        return {'$player': [value.pid, value.name]}
    if isinstance(value, pokemon):              # the engine's object: where it sits is what it says (``pid``, ``pkm_id``)
        return {'$mon': [value.pid, value.pkm_id, value.name]}
    if isinstance(value, player):
        return {'$player': [value.pid, value.name]}
    if isinstance(value, enum.Enum):
        return {'$enum': [type(value).__name__, normalize(value.value, depth + 1)]}
    if isinstance(value, (bytes, bytearray)):
        return {'$bytes': bytes(value).hex()}
    if type(value).__module__.split('.')[0] == 'numpy':
        if hasattr(value, 'tolist'):                            # an array, a numpy scalar
            return normalize(value.tolist(), depth + 1)
        raise RecordError('cannot record a value of type %s' % type(value).__name__)
    if isinstance(value, tuple):
        return {'$tuple': [normalize(item, depth + 1) for item in value]}
    if isinstance(value, list):
        return [normalize(item, depth + 1) for item in value]
    if isinstance(value, dict):
        items = [(normalize(key, depth + 1), item) for key, item in value.items()]
        if all(type(key) is str for key, _ in items):
            return dict((key, normalize(item, depth + 1)) for key, item in items)
        entries = sorted(([key, normalize(item, depth + 1)] for key, item in items), key=lambda kv: canonical(kv[0]))
        return {'$dict': entries}
    if isinstance(value, (set, frozenset)):
        return {'$set': sorted((normalize(item, depth + 1) for item in value), key=canonical)}
    raise RecordError('cannot record a value of type %s.%s' % (type(value).__module__, type(value).__name__))


def freeze(value):
    """``(tree, text)``: an engine value copied into JSON data, and that data as canonical text.

    The copy is taken through JSON itself, which leaves plain data as it is (the kind
    of every number included).  What JSON does not keep as it is -- a tuple, a key that
    is not a string, a number that is not finite, an object -- goes through
    ``normalize``.
    """
    try:
        text = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError):
        tree = normalize(value)
        return tree, canonical(tree)
    tree = json.loads(text)
    if tree != value:                      # a list is not the tuple it was written as, a "1" is not the key 1
        tree = normalize(value)
        return tree, canonical(tree)
    return tree, text


def canonical(tree):
    """JSON data on one line, keys sorted: the same data always gives the same text."""
    return json.dumps(tree, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(text):
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


def _same(old, new):
    """Whether two pieces of JSON data are the same, kind of number included (``1`` is not ``1.0``)."""
    return canonical(old) == canonical(new)


def _looks_like(tree, marker):
    """Whether a piece of data is the marker ``{'$same': True}`` or ``{'$removed': True}``, from here or from a file."""
    return isinstance(tree, dict) and tree == marker


def _changes(old, new, tokens, out):
    """Appends ``[where, value]`` to ``out`` for everything of ``new`` that differs from ``old``.

    Containers are walked down to ``CUT`` levels; deeper down a container that is not
    the same is written whole.
    """
    if type(old) is not type(new):
        out.append([tokens, new])
    elif len(tokens) >= CUT and isinstance(old, (dict, list)):
        if not _same(old, new):
            out.append([tokens, new])
    else:
        _walk(old, new, tokens, len(tokens) + 1 >= CUT, out)


def _walk(old, new, tokens, whole, out):
    """``_changes`` over the children of two containers of the same kind (``whole``: compare them whole)."""
    if type(old) is list:
        if len(old) != len(new):
            out.append([tokens, new])
            return
        items = [(i, old[i], new[i]) for i in range(len(old))]
    else:
        for key in old:
            if key not in new:
                out.append([tokens + [key], REMOVED])
        for key in new:
            if key not in old:
                out.append([tokens + [key], new[key]])
        items = [(key, old[key], new[key]) for key in old if key in new]
    for key, a, b in items:
        if type(a) is not type(b):
            out.append([tokens + [key], b])
        elif isinstance(a, (dict, list)):
            if whole:
                if not _same(a, b):
                    out.append([tokens + [key], b])
            else:
                _changes(a, b, tokens + [key], out)
        elif a != b:
            out.append([tokens + [key], b])


def encode_obs(before, tree):
    """``tree`` as it is stored: in full when it is the first of its side, else as what changed, by place."""
    if before is None:
        return tree
    out = []
    _changes(before, tree, [], out)
    if not out:
        return SAME
    out.sort(key=lambda entry: [(0, token) if isinstance(token, int) else (1, token) for token in entry[0]])
    return {'$delta': out}


def decode_obs(before, stored):
    """What ``encode_obs`` wrote, back as the full data (``before``: the full data of the point before)."""
    if not (isinstance(stored, dict) and '$delta' in stored):
        if isinstance(stored, dict) and _looks_like(stored, SAME):
            if before is None:
                raise RecordError('an observation stored as "the same" is the first of its side')
            return before
        return stored
    tree = before
    for tokens, value in stored['$delta']:
        tree = _set(tree, tokens, 0, value)
    return tree


def _set(tree, tokens, i, value):
    if i == len(tokens):
        return value
    token = tokens[i]
    if type(token) is int:
        new = list(tree)
        new[token] = value if i + 1 == len(tokens) else _set(tree[token], tokens, i + 1, value)
        return new
    new = dict(tree)
    if i + 1 == len(tokens):
        if value == REMOVED:                # by what it is, not by identity: it may come from a file
            new.pop(token, None)
        else:
            new[token] = value
    else:
        new[token] = _set(tree[token], tokens, i + 1, value)
    return new


_MISSING = object()
_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def path_text(tokens):
    """``['foe_team', 'pkms', 3, 'hp']`` as ``$.foe_team.pkms[3].hp``."""
    out = '$'
    for token in tokens:
        if type(token) is int:
            out += '[%d]' % token
        elif _NAME.match(token):
            out += '.' + token
        else:
            out += '["%s"]' % token
    return out


def first_difference(old, new, tokens=None):
    """``(tokens, old, new)`` of the first place two pieces of JSON data differ, or ``None``.

    Dictionaries are walked in the order of their keys, lists by index; a key or an
    index that one side does not have is that difference (``_MISSING`` on that side).
    A list that lost or gained elements in the middle says so at the place it
    happened, not at the first element that moved up.
    """
    tokens = tokens or []
    if type(old) is not type(new):
        return tokens, old, new
    if isinstance(old, dict):
        for key in sorted(set(old) | set(new)):
            if key not in new:
                return tokens + [key], old[key], _MISSING
            if key not in old:
                return tokens + [key], _MISSING, new[key]
            found = first_difference(old[key], new[key], tokens + [key])
            if found:
                return found
    elif isinstance(old, list):
        common = min(len(old), len(new))
        head = 0
        while head < common and first_difference(old[head], new[head]) is None:
            head += 1
        if head == common:                  # the same up to the end of the shorter one
            if len(old) == len(new):
                return None
            return tokens + [head], old[head] if head < len(old) else _MISSING, (
                new[head] if head < len(new) else _MISSING)
        if len(old) != len(new):
            tail = 0
            while tail < common - head and first_difference(old[len(old) - 1 - tail], new[len(new) - 1 - tail]) is None:
                tail += 1
            if head + tail >= min(len(old), len(new)):      # elements were taken out or put in, nothing else
                if len(old) < len(new):
                    return tokens + [head], _MISSING, new[head]
                return tokens + [head], old[head], _MISSING
        return first_difference(old[head], new[head], tokens + [head])
    elif old != new:
        return tokens, old, new
    return None


def _short(value):
    """A value for one line of report."""
    if value is _MISSING:
        return '<missing>'
    try:
        text = value if isinstance(value, str) else canonical(value)
    except (TypeError, ValueError):
        text = str(value)
    return text if len(text) <= 160 else text[:157] + '...'


# ---------------------------------------------------------------- what the engine logs
class EventTap:
    """Freezes every event a log records, at the moment ``add`` is called.

    ``log`` is the log the engine writes to (``BattleLog`` or ``EventLog``); its ``add``
    is replaced on the object, so that everything holding the log goes through here.
    The original ``add`` still runs first of all: what it does besides recording (the
    text) is not touched.  The two marks the game depends on are the engine's, made
    before this call (``engine.events.emit``): an announced ability is revealed, and the
    loser is named on the field before the log is told of the loss (the battle log sends
    the state of the game with that event).  A log takes no event once it has taken a
    loss and says so (``loss_taken``): this tap takes none then either, so the loss is the
    last event of a lost battle.  A log that has no ``loss_taken`` is taken as never
    closed.
    ``text_of(raw)`` gives the text the battle log makes of the event, or ``None`` when
    the log makes none.
    """

    def __init__(self, log, text_of=None):
        self.log, self.text_of, self.pending = log, text_of, []

    def take(self):
        """The events logged since the last ``take``; they are forgotten here."""
        out, self.pending = self.pending, []
        return out

    def install(self):
        log, tap = self.log, self
        original = log.add
        try:
            parameters = list(inspect.signature(original).parameters.values())
        except (TypeError, ValueError):
            parameters = []
        if [p.name for p in parameters] != ['actor', 'event', 'target', 'val', 'type']:
            raise RecordError('%s.add is not (actor, event, target, val, type): the events cannot be taken '
                              'without changing them' % type(log).__name__)
        names = [p.name for p in parameters]
        defaults = dict((p.name, p.default) for p in parameters if p.default is not inspect.Parameter.empty)

        def add(*args, **kwargs):
            given = dict(defaults)
            given.update(zip(names, args))
            given.update(kwargs)
            if getattr(log, 'loss_taken', False):  # the log has taken the loss: nothing is recorded any more
                return original(*args, **kwargs)
            raw = {'actor': given['actor'], 'event': given['event'], 'target': given['target'],
                   'val': given['val'], 'logType': given['type']}
            # frozen before the log gets it: whatever the log (or its translation) changes afterwards
            frozen = dict((key, normalize(raw[key])) for key in ('actor', 'event', 'target', 'val'))
            frozen['type'] = normalize(raw['logType'])
            out = original(*args, **kwargs)
            frozen['text'] = tap.text_of(raw) if tap.text_of else None
            tap.pending.append(frozen)
            return out

        log.add = add


def _translation_log(game):
    """A ``BattleLog`` for its ``translate`` alone: nothing is printed, pushed or slept for."""
    from main.log import BattleLog
    return BattleLog(game, mode='train')


# ---------------------------------------------------------------- one game through BattleEnv
def _error_parts(exc):
    """``(last line of the traceback, class of the exception, functions it went through)``.

    What is kept is what tells two crashes apart without tying the record to line numbers or
    memory addresses: the exception's class, its message and the names of the three
    innermost functions it was raised through (innermost last): the same ones whoever
    drives the game.
    """
    names, tb = [], getattr(exc, '__traceback__', None)
    while tb is not None:
        names.append(tb.tb_frame.f_code.co_name)
        tb = tb.tb_next
    lines = [line.strip() for line in traceback.format_exception(type(exc), exc, exc.__traceback__) if line.strip()]
    last = re.sub(r'0x[0-9a-fA-F]{4,}', '0x..', lines[-1]) if lines else ''
    return last, type(exc).__name__, names[-3:]


def _final_error(exc, outcome, events=(), crashed=None):
    """How a game ended that has no result: it could not be set up, or ended by an exception."""
    last, name, frames = _error_parts(exc) if exc is not None else ('', None, [])
    return {'events': list(events), 'outcome': outcome, 'winner': None, 'rounds': None, 'aborted_by': None,
            'illegal': 0, 'error': last, 'error_type': name, 'frames': frames, 'crashed_pid': crashed, 'at': None}


def _at(rec):
    """Where a game ended: the kind and the round of its last decision point."""
    last = rec.points[-1] if rec.points else None
    return [last['kind'], last['round']] if last else None


def _payload(point, tree, other):
    """What the engine is held to at a point: both observations in full, the mask, the events, the action."""
    out = {'obs': tree, 'other': other, 'mask': point['mask'], 'events': point['events']}
    if 'action' in point:
        out['action'] = point['action']
    return out


class _Points:
    """The decision points of one game, taken as the engine comes to them.

    Every seat asked at a pause is a point of its own, in the order the engine asks.
    A point holds what the seat asked saw (``obs``) and what the other side saw at
    that moment (``other``): in full the first time a side is looked at, afterwards as
    what changed since that side's point before.  ``trees[i]`` and ``others[i]`` are
    the full data behind them.
    """

    def __init__(self, tap):
        self.tap, self.points, self.trees, self.others = tap, [], [], []
        self.last = {}

    def _add(self, pid, kind, at_round, tree, other, mask, first):
        """One point: what ``pid`` is asked now (``mask``: what it may do; ``first``: the point ends a pause)."""
        self.points.append({'kind': kind, 'pid': pid, 'round': at_round,
                            'obs': encode_obs(self.last.get(pid), tree),
                            'other': encode_obs(self.last.get(1 - pid), other),
                            'mask': [bool(bit) for bit in mask],
                            'events': self.tap.take() if first else []})
        self.last[pid], self.last[1 - pid] = tree, other
        self.trees.append(tree)
        self.others.append(other)
        return len(self.points) - 1

    def seal(self, i):
        """Close point ``i`` with the digest of what the engine is held to there.

        The report of an AI is not part of it: the digest lets the engine alone be checked
        on a record made in ``ai`` mode, where that report is compared after it.
        """
        self.points[i]['digest'] = digest(canonical(_payload(self.points[i], self.trees[i], self.others[i])))


class _EnvPoints(_Points):
    """The points of a ``BattleEnv``: it says who is to act and what each may do."""

    def __init__(self, env, tap):
        _Points.__init__(self, tap)
        self.env = env

    def visit(self, pid, forced):
        """Record what player ``pid`` sees now; returns the index of the point."""
        env = self.env
        return self._add(pid, 'in_turn' if forced else env.kind, env.round, freeze(env.state(pid))[0],
                         freeze(env.state(1 - pid))[0], env.action_mask(pid),
                         forced or bool(env.to_act) and pid == env.to_act[0])


REPORT_KEYS = ('value', 'samples', 'sims', 'probs', 'options')


def _thought(seat):
    """The report a strategy AI left of the decision it just made, or ``None`` when it left none.

    The report is the AI's only when it is new: one it left at an earlier decision (it
    had nothing to choose, or fell back on its simple heuristic) is recognised by the
    object itself and counts as no report; none is ever used twice.  The time it took
    is left out: it is no part of the decision.
    """
    ai = getattr(seat, 'ai', None)
    report = getattr(ai, 'last_report', None)
    if report is None or report is getattr(seat, '_equiv_report', None):
        return None
    seat._equiv_report = report
    try:
        out = dict((key, report[key]) for key in REPORT_KEYS if key in report)
        out['options'] = [list(option) for option in report['options']]
        out['probs'] = list(report['probs'])
        return normalize(out)
    except Exception:                       # a report of another shape: the action is still worth keeping
        return {'unparsable': str(type(report).__name__)}


def play_env(job, mode='engine', follow=None):
    """One game through ``BattleEnv``: ``ai.neural.record.play_game`` with a record at every decision point.

    ``job`` is ``{'seats': [spec, spec], 'seed': int, 'teams': [text, text], 'samples': int or None}``.
    Every seat asked at a decision point is a point, in the order the engine asks: the
    leads, each turn's moves, a replacement after a faint, a switch inside a turn.

    With ``follow`` (a recorded game) the players are created again and decide at
    every point, for the comparison, but the actions of the record are what the engine
    is given.  A point the engine asks for that the record has not (or the other way
    round), an action of the record that is not legal any more and a trace that does
    not fit raise ``Mismatch``.

    Returns ``{'points', 'trees', 'others', 'final', 'trace'}``.  A point is ``{'kind',
    'pid', 'round', 'obs', 'other', 'mask', 'events', 'digest'}`` and, when the seat
    handed something in, ``action``; in ``ai`` mode also ``ai``: the report of its
    decision or ``None``.  ``obs`` is what the seat asked sees, ``other`` what the other
    side sees at that moment.  ``events`` are those logged since the point before, on
    the first point of every pause.  Nothing is raised for what went on in the game: a crash, a seat that
    handed in nothing the engine takes and a team that does not load are written into
    ``final`` (``outcome``, ``error``, ``error_type``, ``frames``, ``at``).
    """
    from ai.neural import record as R
    from ai.neural.env import IN_TURN, Aborted, BattleEnv, IllegalAction, action_id, builtin_action, builtin_in_turn
    specs, seed = job['seats'], job['seed']
    following = follow is not None
    entries = iter(R.trace_from_json(follow['trace'])) if following else None
    order = iter(follow['points']) if following else None
    random.seed(seed)                       # the built-in players draw from the module's generator
    try:
        seats = [R.build_seat(specs[0], seed, job.get('samples')), R.build_seat(specs[1], seed + 1, job.get('samples'))]
        for seat in seats:
            ai = getattr(seat, 'ai', None)
            if ai is not None:
                ai.time_budget = float('inf')        # the clock never cuts the search short
        # strict: an exception of the engine is raised here, where its class is known, not kept as text
        env = BattleEnv(seats, ROUND_LIMIT, strict=True).reset(job['teams'], seed)
    except Exception as exc:
        return {'points': [], 'trees': [], 'others': [], 'trace': [], 'final': _final_error(exc, 'setup-error')}

    tap = EventTap(env.log, _translation_log(env.game).translate)
    tap.install()
    rec = _EnvPoints(env, tap)
    failed = {}                             # the seat whose deciding raised, and what

    def asked(pid, forced):
        """The point of ``pid`` (checked against the record when following), then what the seat does."""
        i = rec.visit(pid, forced)
        point = rec.points[i]
        try:
            if following:
                want = next(order, None)
                if want is None or any(want.get(key) != point[key] for key in ('kind', 'pid', 'round')):
                    had = 'nothing' if want is None else '%s of side %s in round %s' % (
                        want.get('kind'), want.get('pid'), want.get('round'))
                    raise Mismatch('points', '$.points[%d]' % i, had, '%s of side %s in round %s' % (
                        point['kind'], pid, point['round']))
            try:
                action = builtin_in_turn(env, pid) if forced else builtin_action(env, seats[pid])
            except Aborted:
                raise
            except Exception as exc:
                failed.update(exc=exc, pid=pid)
                raise
            point['action'] = action_id(action, seats[pid])
            if mode == 'ai':
                point['ai'] = _thought(seats[pid])
            return action
        finally:
            rec.seal(i)

    def in_turn(e, pid):
        """A switch the engine forces inside the turn: what the record says goes on; the seat decides too."""
        aid = next(feed, None)
        action = asked(pid, True)
        if aid is None:                     # the record has no forced switch here: today's choice goes on
            return action
        if not e.action_mask(pid)[aid]:
            raise Mismatch('action', '$.points[%d].action' % (len(rec.points) - 1), aid, 'not legal now')
        return aid

    try:
        while not env.done:
            entry = next(entries, None) if following else None
            if entry is not None and entry[0] == IN_TURN:
                raise Mismatch('trace', '$.trace[%d]' % len(env.trace), 'a step',
                               'a forced switch without a step before it')
            forced, feed = [], iter(())
            if entry is not None:
                for ahead in entries:       # the switches the engine forced inside this step
                    if ahead[0] != IN_TURN:
                        entries = itertools.chain([ahead], entries)
                        break
                    forced.append(ahead[2])
            actions = {}
            for pid in env.to_act:
                try:
                    actions[pid] = asked(pid, False)
                except Aborted as exc:     # it handed in nothing the engine takes: the battle is over
                    env.abort(exc.pid)
                    break                   # and the other seat is asked for nothing more, as in play_game
            if env.done:
                break
            if entry is None:
                if following:              # the recorded game stopped at this step, outside the engine
                    raise Mismatch('points', '$.final.outcome', (follow.get('final') or {}).get('outcome'),
                                   'the game goes on: the record stops here and the seats of today hand in '
                                   'what the engine takes')
                env.step(actions, in_turn=in_turn)
                continue
            kind, acts = entry
            if kind != env.kind or set(acts) != set(env.to_act):
                raise Mismatch('trace', '$.trace[%d]' % len(env.trace), [kind, sorted(acts)],
                               [env.kind, sorted(env.to_act)])
            feed = iter(forced)
            env.step(acts, in_turn=in_turn)
            if next(feed, None) is not None:
                raise Mismatch('points', '$.points', 'a forced switch inside the step the record holds',
                               'the engine did not ask for it')
        if following and next(entries, None) is not None:
            raise Mismatch('trace', '$.trace[%d]' % len(env.trace), 'a recorded step',
                           'the battle ended before it')
    except Mismatch:
        raise
    except IllegalAction as exc:
        raise Mismatch('action', '$.points[%d].action' % max(0, len(rec.points) - 1), 'legal when recorded', str(exc))
    except Exception as exc:
        return _stopped(rec, env, 'player-crash' if failed.get('pid') is not None else 'crash', failed, exc)
    final = {'events': tap.take(), 'outcome': env.outcome, 'winner': env.winner, 'rounds': env.round,
             'aborted_by': env.aborted_by, 'illegal': env.illegal, 'error': None, 'error_type': None,
             'frames': None, 'crashed_pid': None, 'at': None}
    return {'points': rec.points, 'trees': rec.trees, 'others': rec.others, 'final': final,
            'trace': R.trace_to_json(env.trace) if not following else follow['trace']}


def _stopped(rec, env, outcome, failed, exc):
    """The game as far as it got: it ended by an exception, of the engine or of a seat deciding.

    The trace holds the steps the engine was given: with it the engine alone can still
    be verified on such a game, up to where it stopped.
    """
    from ai.neural.record import trace_to_json
    if failed.get('pid') is not None:
        final = _final_error(failed['exc'], outcome, rec.tap.take(), crashed=failed['pid'])
    else:
        final = _final_error(exc, outcome, rec.tap.take())
    final['rounds'], final['illegal'], final['at'] = env.round, env.illegal, _at(rec)
    return {'points': rec.points, 'trees': rec.trees, 'others': rec.others, 'final': final, 'trace': trace_to_json(env.trace)}


# ---------------------------------------------------------------- one game the way the arena plays it
def play_arena(job, mode='engine'):
    """One game as ``ai/arena.py`` plays it (``play_one``), with the same record and what the arena reports.

    The arena is left as it is; its seats and its log are wrapped so that every
    decision and every event is caught as it happens.  ``output`` is what ``play_one``
    returns without the time each side spent thinking and without the time in the
    AIs' reports.  A game the arena cannot set up is ``setup-error``; one that ends by
    an exception is ``crash`` (``player-crash`` when a seat's deciding raised).
    """
    import types
    from ai.arena import SyncGame, load_player, log_stats
    from ai.neural.env import SwitchType, action_id
    from lib.read_team import parse_team_sheet
    specs, seed, samples = job['seats'], job['seed'], job.get('samples')
    presets, teams = job['presets'], job['teams']
    random.seed(seed)
    try:
        seats = []
        for side in (0, 1):
            seat = load_player(specs[side], seed + side, presets[side], samples)
            if presets[side] is None:       # a team given by its text: loaded the way a preset is
                def set_team(seat, text=teams[side]):
                    seat.load_team(parse_team_sheet(text))
                    for pkm in seat.pkms:
                        pkm.calc_stat(seat.env)
                seat.set_team = types.MethodType(set_team, seat)
            seats.append(seat)
    except Exception as exc:
        return {'points': [], 'trees': [], 'others': [], 'final': _final_error(exc, 'setup-error'), 'output': {
            'winner': None, 'reason': 'setup-error: %s' % exc, 'rounds': 0, 'calls': [0, 0], 'errors': [0, 0],
            'log': '', 'trace': [], 'seed': seed, 'teams': list(presets), 'sides': list(specs), 'stats': [0] * 10}}
    pa, pb = seats
    game = SyncGame([pa, pb])
    g = game.g
    tap = EventTap(g.log, lambda raw, log=g.log: log.log_text[-1] if log.log_text else None)
    tap.install()
    rec = _GamePoints(g, tap)

    for seat in seats:
        for name in ('gen_valid_action', 'gen_valid_switch'):
            original = getattr(seat, name)

            def decide(*args, _original=original, _name=name, _seat=seat, **kwargs):
                switch = args[0] if args else kwargs.get('switch_type')
                if _name == 'gen_valid_action':
                    kind = 'turn'
                elif switch == SwitchType.In_turn:
                    kind = 'in_turn'
                else:
                    kind = 'lead' if g.Round == 0 else 'switch'
                i = rec.visit(_seat.pid, kind)
                try:
                    action = _original(*args, **kwargs)
                    if action is not None:
                        rec.points[i]['action'] = action_id(action, _seat)
                        if mode == 'ai':
                            rec.points[i]['ai'] = _thought(_seat)
                    return action
                finally:
                    rec.seal(i)

            setattr(seat, name, decide)

    crash, reason = None, None
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        try:
            reason = game.run()
        except Exception as exc:
            crash = exc
            reason = 'crash: %s' % traceback.format_exc().strip().splitlines()[-1]
    loser = g.log.loser
    winner = None if (loser is None or reason.startswith('crash')) else (1 if loser == pa.name else 0)
    names = [pa.name, pb.name]
    output = {
        'winner': winner, 'reason': reason, 'rounds': g.Round, 'calls': list(game.calls),
        'errors': [getattr(getattr(p, 'ai', None), 'errors', 0) for p in (pa, pb)],
        'log': g.log_text, 'trace': _decisions(game.decisions), 'seed': seed,
        'teams': [preset if preset is not None else teams[side] for side, preset in enumerate(presets)],
        'sides': list(specs), 'stats': log_stats(g.log_text, names), 'aborted_by': game.aborted_by,
        'crashed_pid': game.crashed_pid, 'names': names,
    }
    outcome = 'decided' if winner is not None else (
        'timeout' if reason == 'timeout' else ('aborted' if reason == 'aborted' else (
            'player-crash' if crash is not None and game.crashed_pid is not None else (
                'crash' if crash is not None else 'no-loser'))))
    final = {'events': tap.take(), 'outcome': outcome, 'winner': winner, 'rounds': g.Round,
             'aborted_by': game.aborted_by, 'illegal': 0, 'error': None, 'error_type': None,
             'frames': None, 'crashed_pid': game.crashed_pid if outcome == 'player-crash' else None, 'at': _at(rec)}
    if crash is not None:
        final['error'], final['error_type'], final['frames'] = _error_parts(crash)
    return {'points': rec.points, 'trees': rec.trees, 'others': rec.others, 'final': final, 'output': output}


def _decisions(decisions):
    """The arena's ``trace``: ``(round, side, report)`` of every turn decision of a strategy AI, as data."""
    out = []
    for turn, pid, report in decisions:
        try:
            item = dict((key, report[key]) for key in REPORT_KEYS if key in report)
            item['options'] = [list(option) for option in report['options']]
            item['probs'] = list(report['probs'])
            out.append([turn, pid, normalize(item)])
        except Exception:
            out.append([turn, pid, {'unparsable': True}])
    return out


class _GamePoints(_Points):
    """The points of a plain ``Game`` (the arena's, the threaded one's), as its seats are asked.

    Such a game does not say who is to act: the seat that is asked is told by its
    wrapper, with the kind of ask.  The masks are ``BattleEnv``'s own code on a view
    of the game, so that both drivers mean the same by "what the seat may do".
    """

    def __init__(self, game, tap):
        import types
        from ai.neural.env import BattleEnv
        _Points.__init__(self, tap)
        self.game = game
        self.mask_of = BattleEnv.action_mask
        view = types.SimpleNamespace(_forced=None, players=game.players, kind='turn')
        view.switch_mask = types.MethodType(BattleEnv.switch_mask, view)
        view.in_turn_mask = types.MethodType(BattleEnv.in_turn_mask, view)
        self.view = view

    def visit(self, pid, kind):
        first = bool(self.tap.pending) or not self.points
        self.view.kind = 'turn' if kind == 'turn' else 'lead'     # a lead and a replacement mask alike
        self.view._forced = pid if kind == 'in_turn' else None
        return self._add(pid, kind, self.game.Round, freeze(self.game.get_state(pid))[0],
                         freeze(self.game.get_state(1 - pid))[0], self.mask_of(self.view, pid), first)


# ---------------------------------------------------------------- one game as the real one is played
class _Fault(Exception):
    """The threaded game asked for something the script of its seat does not have."""


_SCRIPTED = None


def _scripted_class():
    """``_ScriptedPlayer``, made once the engine is imported."""
    global _SCRIPTED
    if _SCRIPTED is None:
        from lib.const import Signal, SwitchType
        from main.player import Player

        class _ScriptedPlayer(Player):
            """A seat of the threaded game that plays the actions of a record, and records what it is asked.

            ``Game.mainloop`` runs in its thread and asks each seat by a signal; the seat answers
            in a thread of its own.  This is what a client is to that game with its decisions
            taken beforehand: ``script`` is ``[(kind, action id or None), ...]`` in the order the
            record has them (``None``: the seat handed nothing in; ``SURRENDER``: it gives up
            here).  The game thread collects the actions of a pause in the order they come
            in, and that order is to be the one the record has, not the one the threads wake
            up in: a seat waits until the other has handed in as many as the record has
            before its own ask (``wait``: one number per ask; ``arrived``: what the game has
            been handed so far).

            The seat is to the game what ``UI_Player`` is: every signal it gets is passed on
            to its client as a message (``Game.update``), and what it hands in is written
            down as the client's doing.  ``sink`` is where both go.  The message goes out
            before the seat looks at the signal: a client answers what it was sent.
            """

            def __init__(self, script, wait, text, seed, sink=None):
                Player.__init__(self)
                self.script, self.wait, self.text, self.seed, self.sink = list(script), list(wait), text, seed, sink
                self.rec, self.asks, self.fault, self.arrived = None, 0, None, [0, 0]
                self.last_status = Signal.Wait

            def team_tiers(self):
                return None, 'ou'                  # the tier is named: the game does not draw it

            def set_team(self):
                from lib.read_team import parse_team_sheet
                if self.pid == 0:
                    random.seed(self.seed)         # where BattleEnv seeds the generator the engine draws from
                self.load_team(parse_team_sheet(self.text))
                for pkm in self.pkms:
                    pkm.calc_stat(self.env)

            def signal(self, sign):
                """As ``UI_Player.signal``: the client is told every signal, which is how it is asked for a move."""
                if sign != Signal.End and getattr(self.game, 'end', False):
                    return                      # a game that has ended asks its players for nothing more
                self.last_status = self.status
                self.game.update(self.pid, sign)    # the message first: a client answers what it was sent
                self.status = sign

            def mainloop(self):
                """``Player.mainloop``; it looks at its signal more often than a client's thread does."""
                while True:
                    if self.game_ended():
                        return
                    if self.status == Signal.Move:
                        self.status = Signal.Wait
                        self.game.send(self.pid, self.gen_valid_action())
                    elif self.status == Signal.Switch:
                        self.status = Signal.Wait
                        self.game.send(self.pid, self.gen_valid_switch(SwitchType.End_turn))
                    elif self.status == Signal.Switch_in_turn:
                        self.status = Signal.Wait
                        self.game.send(self.pid, self.gen_valid_switch(SwitchType.In_turn), in_turn=True)
                    time.sleep(0.001)

            def gen_valid_action(self):
                return self._answer('turn')

            def gen_valid_switch(self, switch_type):
                if switch_type == SwitchType.In_turn:
                    return self._answer('in_turn')
                return self._answer('lead' if self.game.Round == 0 else 'switch')

            def gen_action(self):             # abstract in Player; the game asks through gen_valid_action
                return self.gen_valid_action()

            def gen_switch(self, switch_type):
                return self.gen_valid_switch(switch_type)

            def _answer(self, kind):
                try:
                    other = 1 - self.pid           # asked at one pause with the other seat: as the record has it
                    deadline = time.time() + 30
                    while self.arrived[other] < self.wait[self.asks]:
                        if self.game.end:
                            return None             # the battle is over meanwhile (the other side gave up)
                        if time.time() > deadline:
                            raise _Fault('asked for a %s before seat %d handed in what the record has before it'
                                         % (kind, other))
                        time.sleep(0.0005)
                    i = self.rec.visit(self.pid, kind)
                    try:
                        if self.asks >= len(self.script):
                            raise _Fault('asked for a %s, and the script of the seat is at its end' % kind)
                        want, aid = self.script[self.asks]
                        if want != kind:
                            raise _Fault('asked for a %s, the script of the seat has a %s here' % (kind, want))
                        self.asks += 1
                        if aid == SURRENDER:
                            self.rec.points[i]['action'] = SURRENDER
                            return self._give_up()
                        if aid is not None:
                            self.rec.points[i]['action'] = aid
                            self.sink.handed(self.pid, aid)   # what its client wrote: the move by its number
                        return None if aid is None else self._take(kind, aid)
                    finally:
                        self.rec.seal(i)
                except Exception as exc:           # the game is told it is over; the point of it is kept
                    self.fault = exc
                    self.game.force_end()
                    return None

            def _give_up(self):
                """The forfeit button: the client asks the game to end the battle, and hands nothing in."""
                if self.sink is not None:
                    self.sink.note(self.pid, 'forfeit')
                self.game.request_surrender(self.pid)
                deadline = time.time() + 30
                while not self.game.end and time.time() < deadline:     # the thread of the battle sees to it
                    time.sleep(0.0005)
                if not self.game.end:
                    raise _Fault('asked to give up, and the game did not end')
                return None

            def _take(self, kind, aid):
                """The engine action of ``aid``, validated as the game validates what a client sends."""
                from ai.neural.env import engine_action
                action = engine_action(aid)
                ok = self.check_valid_action(action) if kind == 'turn' else self.check_valid_switch(action)
                if not ok:
                    raise _Fault('the engine does not take action %d here' % aid)
                return action
        _SCRIPTED = _ScriptedPlayer
    return _SCRIPTED


def _read_message(text):
    """The dictionary the game wrote to a client's socket, as the client reads it back."""
    import ast
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):         # a name Python writes for a value that is no literal (nan)
        return eval(text)                     # what the desktop client does with what it reads


class _MessageSink:
    """What the game server is to a game that has no clients: every message is kept, by seat.

    ``streams[uid]`` is what the client of seat ``uid`` gets and does, in order:
    ``['msg', {'log', 'action_required', 'state'}]`` for every message the game sends
    it (the state in full the first time, afterwards as what changed since the message
    before), ``['sent', {'type', 'item'}]`` for an action it hands in and ``['forfeit']``
    when it gives up.  A message is what a client is sent, ``{'state', 'log',
    'action_required'}`` for one seat, read back from the text the server writes to the
    socket.  ``messages`` is the same messages as one list in the order the game sent
    them, ``[uid, message]``; ``ended`` is what the server is told when the battle is over.
    """

    def __init__(self):
        import threading
        self.lock = threading.Lock()
        self.games = {}
        self.streams, self.messages, self.last, self.ended = [[], []], [], {}, None

    def send_message(self, message, game_id=1, uid=None):
        if uid is None:
            with self.lock:
                self.messages.append([None, {'text': str(message)}])
            return
        self.take(uid, _read_message(message))

    def take(self, uid, msg):
        """A message as the client of seat ``uid`` reads it -- from the text the server wrote to its socket, or
        straight from a local game (``_LocalSeat``): kept in its stream.  A beat it carries (a seat that animates
        the battle, ``play_threaded(animate=True)``) is kept with it."""
        tree = freeze(msg['state'])[0]        # a copy: the state itself changes as the game goes on
        entry = {'log': msg.get('log'), 'action_required': msg.get('action_required'),
                 'state': encode_obs(self.last.get(uid), tree)}
        if 'beat' in msg:
            entry['beat'] = freeze(msg['beat'])[0]
        self.last[uid] = tree
        with self.lock:
            self.streams[uid].append(['msg', entry])
            self.messages.append([uid, entry])

    def handed(self, uid, aid):
        """The client of seat ``uid`` wrote an action: ``{'type', 'item'}`` with the move by its number."""
        from ai.neural.env import engine_action
        action = engine_action(aid)
        with self.lock:
            self.streams[uid].append(['sent', {'type': int(action['type']), 'item': int(action['item'])}])

    def note(self, uid, what):
        """Something else the client of seat ``uid`` did (``forfeit``)."""
        with self.lock:
            self.streams[uid].append([what])

    def game_end(self, game_id, win_loss, log):
        self.ended = {'win_loss': list(win_loss), 'log': log}

    def remove_game(self, game_id):
        pass


class _LocalSeat:
    """A client of a local battle as ``main.client.Client`` is to the game (``Game(mode='1p')`` tells its
    clients straight, not through a socket): what the game sends goes to the sink as what the server
    would write."""

    def __init__(self, sink, uid):
        self.sink, self.uid = sink, uid

    def recv_msg(self, msg):
        self.sink.take(self.uid, msg)


def _script_of(recorded):
    """From the points of a record: ``(script, wait)``, what each seat is asked in order and where
    the other seat's asks fall before its own."""
    script, wait, seen = [[], []], [[], []], [0, 0]
    for point in recorded['points']:
        pid = point['pid']
        script[pid].append((point['kind'], point.get('action')))
        wait[pid].append(seen[1 - pid])
        seen[pid] += 1
    return script, wait


def play_threaded(recorded, job, script=None, wait=None, animate=False):
    """One game as the real one is played: ``Game.mainloop`` in its thread and a thread per seat.

    The seats are ``_ScriptedPlayer``: they play the actions of ``recorded`` (a game
    recorded with the ``env`` driver; or ``script`` and ``wait``, made from it by
    ``_script_of`` and changed) and the engine's generator is seeded with the seed of
    the job, so that this is the same battle with the same random stream.  The game is
    the online one without a server: every message it would send is kept, by seat.

    This is not a driver of its own for the corpora: it is how the threaded game is
    held to what ``BattleEnv`` does with the same actions (a cross-driver check on
    fixed scenarios), and where the messages of the interface baselines come from.
    The threaded game has no round limit, so a record that ran into it is refused.

    With ``animate`` the seats are clients that animate the battle (a window that switched the
    animations on, ``Client.watch``): the game is then a local one (its clients are told straight,
    not through a socket -- only a local game sends beats) whose log keeps a director
    (``Game.watch`` with the catalog of the assets), and every message carries the beat the seat is
    to play (``main/beats.py``); the battle is not kept waiting for a beat to be shown.  The events the
    log gives the seats are then grouped as beats, so the messages are not those of the same game
    without ``animate``: it is a record of its own.

    Returns ``{'points', 'trees', 'others', 'final', 'streams', 'messages', 'ended'}``.
    """
    import threading
    from main.game import Game, OFFLINE
    if recorded['final'].get('outcome') == 'timeout':
        raise RecordError('the recorded game ran into the round limit, which the threaded game has not: '
                          'it cannot play it to the end')
    if script is None:
        script, wait = _script_of(recorded)
    seat_class = _scripted_class()
    game = Game(game_id=0, mode='online')
    game.game_nums = 1
    game.log.latency = 0
    game.players.clear()
    sink = _MessageSink()
    game.set_server(sink)
    if animate:
        from main import beats
        clips = beats.catalog(os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json'))
        if not clips.get('clips'):
            raise RecordError('the assets hold no animations (resource/assets/fx/index.json): a battle cannot be '
                              'recorded as a seat that animates it takes it (git submodule update --init '
                              'resource/assets)')
        game.mode, game.client = OFFLINE, [_LocalSeat(sink, uid) for uid in (0, 1)]
        game.watch(clips)
        # These seats show a beat at once, so the battle is not kept waiting for it (``BattleLog._wait``).
        # Saying so from inside ``recv_msg`` (``log.presented``) is too early: the log clears what was said
        # only once the beat is sent (``_send``), and then waits the beat's length and its grace -- hours
        # over a sample.  The wait is timing alone: no message depends on it.
        game.log._wait = lambda beats, seconds: None
    players = []
    for pid, text in enumerate(job['teams']):
        player = seat_class(script[pid], wait[pid], text, job['seed'], sink)
        player.set_game(game, pid, game.env, game.log)
        game.players.append(player)
        players.append(player)
    arrived = [0, 0]
    for player in players:
        player.arrived = arrived
    hand_in = game.send

    def send(pid, move, in_turn=False):        # the game's own, counted: what a seat handed in is in its lists
        out = hand_in(pid, move, in_turn)
        if move:                              # a switch inside the turn counts too: the record counts every ask
            arrived[pid] += 1
        return out

    game.send = send
    tap = EventTap(game.log, lambda raw, log=game.log: log.log_text[-1] if log.log_text else None)
    tap.install()
    rec = _GamePoints(game, tap)
    for player in players:
        player.rec = rec
    crash = []

    def run():
        try:
            game.mainloop()
        except BaseException as exc:       # the thread of the battle would die and the seats would wait for ever
            crash.append(exc)
            game.force_end()

    with open(os.devnull, 'w') as sink_file, contextlib.redirect_stdout(sink_file):
        game.thread = threading.Thread(target=run)
        game.thread.start()
        game.thread.join(timeout=300)
        if game.thread.is_alive():
            game.force_end()
            raise RecordError('the threaded game did not end within 300 s')
    loser = game.log.loser
    winner = None if loser is None else (1 if loser == players[0].name else 0)
    faults = [(player.pid, player.fault) for player in players if player.fault is not None]
    final = {'events': tap.take(), 'outcome': 'decided', 'winner': winner, 'rounds': game.Round,
             'aborted_by': None, 'illegal': 0, 'error': None, 'error_type': None, 'frames': None,
             'crashed_pid': None, 'at': None}
    if crash:
        final['outcome'], final['at'] = 'crash', _at(rec)
        final['error'], final['error_type'], final['frames'] = _error_parts(crash[0])
    elif faults:
        pid, fault = faults[0]
        final.update(outcome='aborted', error=str(fault), error_type=type(fault).__name__, crashed_pid=pid)
        final['aborted_by'] = pid
    elif winner is None:
        handed = [player.pid for player in players if player.asks and player.script[player.asks - 1][1] is None]
        final.update(outcome='aborted' if handed else 'no-loser', aborted_by=handed[0] if handed else None)
    return {'points': rec.points, 'trees': rec.trees, 'others': rec.others, 'final': final,
            'streams': sink.streams, 'messages': sink.messages, 'ended': sink.ended}


# ---------------------------------------------------------------- comparing
FINAL_KEYS = ('outcome', 'winner', 'rounds', 'aborted_by', 'illegal', 'error_type', 'error', 'frames',
              'crashed_pid')


def _field(where, name, tokens=()):
    """``where`` with a field and the place inside it: ``$.points[2].obs.foe_team.pkms[0].hp``."""
    return where + '.' + name + path_text(tokens)[1:]


def compare_game(recorded, played, ai=False):
    """The first difference between the game recorded and the game played now, or ``None``.

    Points are compared in order: kind, side and round, then (with ``ai``) what the AI
    made of the decision, then observation, mask, events and action.  The digest of a
    point is taken again from the data of the record, so that a record changed after
    it was made is not trusted; a point whose data has the same digest as the one
    played is not walked into.  Then how the game ended and its last events and, for
    the arena, what the arena reports.
    """
    want, got, trees = recorded['points'], played['points'], played['trees']
    others = played['others']
    before = {}
    for i in range(min(len(want), len(got))):
        a, b = want[i], got[i]
        where = '$.points[%d]' % i
        for key in ('kind', 'pid', 'round'):
            if a.get(key) != b.get(key):
                return Mismatch('point', where + '.' + key, a.get(key), b.get(key))
        if ai:
            found = first_difference(a.get('ai'), b.get('ai'))
            if found:
                return Mismatch('ai', _field(where, 'ai', found[0]), found[1], found[2])
        full = decode_obs(before.get(a['pid']), a['obs'])
        other = decode_obs(before.get(1 - a['pid']), a['other'])
        before[a['pid']], before[1 - a['pid']] = full, other
        stored = digest(canonical(_payload(a, full, other)))  # from the data of the record, not trusted
        if stored != b.get('digest'):
            for name, old, new in (('obs', full, trees[i]), ('other', other, others[i]),
                                   ('mask', a.get('mask'), b.get('mask')),
                                   ('events', a.get('events'), b.get('events')),
                                   ('action', a.get('action'), b.get('action'))):
                found = first_difference(old, new)
                if found:
                    return Mismatch(name, _field(where, name, found[0]), found[1], found[2])
        if stored != a.get('digest'):
            return Mismatch('record', where + '.digest', a.get('digest'), stored)
    final, live = recorded.get('final') or {}, played.get('final') or {}
    # ``stopped``: the actions of the record run out where the recorded game stopped outside the
    # engine (a seat handed in nothing, or one crashed).  The engine alone cannot tell that
    # moment: it plays on to the end of the step and asks nobody, so the game played has no
    # points after it and may have others in the place of the one nobody answered.
    stopped = live.pop('stopped', False)
    if stopped and final.get('outcome') not in ('aborted', 'player-crash'):
        return Mismatch('trace', '$.trace', 'a game that ended as %s' % final.get('outcome'),
                        'the actions of the record run out before the battle does')
    if len(want) != len(got) and not (
            stopped and len(want) >= len(got) and final.get('outcome') in ('aborted', 'player-crash')):
        return Mismatch('points', '$.points', '%d points' % len(want), '%d points' % len(got))
    for key in FINAL_KEYS:
        if key in live and not (stopped and key in ('outcome', 'rounds')) and final.get(key) != live.get(key):
            return Mismatch('final.' + key, '$.final.' + key, final.get(key), live.get(key))
    if not stopped:                        # where and with what events a game stopped is the record's to say
        for key, empty in (('at', None), ('events', [])):
            found = first_difference(final.get(key, empty), live.get(key, empty))
            if found:
                return Mismatch('final.' + key, _field('$.final', key, found[0]), found[1], found[2])
    for key in sorted(recorded.get('output') or {}):
        found = first_difference(recorded['output'][key], (played.get('output') or {}).get(key))
        if found:
            return Mismatch('output.' + key, _field('$.output', key, found[0]), found[1], found[2])
    return None


def _trace_problem(trace):
    """``(index, value, what is wrong)`` of the first entry of a trace that is no action the engine can be given."""
    for i, entry in enumerate(trace):
        if not isinstance(entry, list) or len(entry) != 3:
            return i, entry, 'not [kind, action, action] or [3, side, action]'
        kind, a, b = entry
        if kind == 3:
            if b is True or not isinstance(b, int) or not 0 <= b < N_ACTIONS:
                return i, b, 'not an action id (0..17)'
            if a not in (0, 1):
                return i, a, 'not a side'
        elif kind not in (0, 1, 2):
            return i, kind, 'not a kind of decision point'
        else:
            for pid, aid in ((0, a), (1, b)):
                if aid == -1:
                    continue
                if aid is True or not isinstance(aid, int) or not 0 <= aid < N_ACTIONS:
                    return i, aid, 'not an action id (0..17) for side %d' % pid
    return None


def replay_env(recorded, job):
    """Play a recorded game again by its actions only, on fresh empty seats: what the engine does with them.

    This is ``ai.neural.env.replay_with`` (strict): at every decision point the same
    things are recorded as when the game was recorded.  Returns what ``play_env``
    returns, or a ``Mismatch`` when the trace does not fit the engine of today: an
    action that is not legal now, a step the engine does not come to, a forced switch
    it asks for that the record has not or one of the record that it does not ask for.
    """
    from ai.neural.env import IllegalAction, replay_with
    from ai.neural.record import trace_from_json, trace_to_json
    trace = recorded.get('trace')
    bad = _trace_problem(trace)
    if bad is not None:
        return Mismatch('action', '$.trace[%d]' % bad[0], bad[1], bad[2])
    state = {}

    def visit(env, pid, in_turn, action):
        if 'rec' not in state:
            tap = EventTap(env.log, _translation_log(env.game).translate)
            tap.install()
            state['rec'], state['env'] = _EnvPoints(env, tap), env
        rec = state['rec']
        rec.points[rec.visit(pid, in_turn)]['action'] = action
        rec.seal(len(rec.points) - 1)

    ended, crash, detail = 'ended', None, None
    try:
        env = replay_with(trace_from_json(trace), job['teams'], visit, job['seed'])
    except RecordError:
        raise
    except Exception as exc:
        place = exc.__traceback__
        while place.tb_next is not None:
            place = place.tb_next
        detail = str(exc)
        if exc.__class__ is ValueError and place.tb_frame.f_code.co_name == 'replay_with':
            ended = 'stopped' if str(exc) == 'the trace ends before the battle does' else 'misfit'
        elif isinstance(exc, IllegalAction):
            ended = 'illegal'
        else:
            ended, crash = 'crash', exc
    rec = state.get('rec')
    if rec is None:                        # nothing was asked: the game could not be set up, or stopped at once
        if ended == 'stopped':
            return {'points': [], 'trees': [], 'others': [],
                    'final': {'events': [], 'outcome': 'aborted', 'stopped': True}}
        return {'points': [], 'trees': [], 'others': [], 'final': _final_error(crash, 'setup-error')}
    live = state['env']
    if ended == 'misfit':
        return Mismatch('trace', '$.trace[%d]' % len(live.trace), detail, 'the engine is at %s of %s' % (
            live.kind, sorted(live.to_act)))
    if ended == 'illegal':
        return Mismatch('action', '$.points[%d].action' % (len(rec.points) - 1),
                        rec.points[-1].get('action'), 'not legal now (%s)' % detail)
    if ended == 'crash':
        final = _final_error(crash, 'crash', rec.tap.take())
        final['rounds'], final['at'] = live.round, _at(rec)
        return {'points': rec.points, 'trees': rec.trees, 'others': rec.others, 'final': final}
    if ended == 'stopped':
        return {'points': rec.points, 'trees': rec.trees, 'others': rec.others,
                'final': {'events': rec.tap.take(), 'outcome': 'aborted', 'stopped': True}}
    taken = trace_to_json(env.trace)       # every step was taken: the engine must have asked for all of them
    for i, (want, got) in enumerate(itertools.zip_longest(trace, taken, fillvalue=None)):
        if want != got:
            what = 'a step the record has not' if want is None else (
                'not a step the engine takes' if got is None else 'another step')
            return Mismatch('trace', '$.trace[%d]' % i, want, '%s (%s)' % (got, what))
    return {'points': rec.points, 'trees': rec.trees, 'others': rec.others,
            'final': {'events': rec.tap.take(), 'outcome': env.outcome, 'winner': env.winner,
                      'rounds': env.round, 'illegal': env.illegal, 'aborted_by': None, 'error': None,
                      'error_type': None, 'frames': None, 'crashed_pid': None, 'at': None}}


def record_game(driver, job, mode='engine'):
    """The record of one game: its points, its trace (to replay it), how it ended and what the arena reports."""
    if driver == 'arena':
        played = play_arena(job, mode)
        return {'points': played['points'], 'trace': [], 'final': played['final'], 'output': played['output']}
    played = play_env(job, mode)
    return {'points': played['points'], 'trace': played['trace'], 'final': played['final']}


def verify_game(driver, recorded, job, mode='engine'):
    """``None`` when the game recorded plays out the same today, else the first ``Mismatch``.

    ``engine`` mode replays the actions; ``ai`` mode also makes the players decide
    again at every point, on the actions of the record.
    """
    ai = mode == 'ai'
    if driver == 'env':
        if ai:
            try:
                played = play_env(job, 'ai', follow=recorded)
            except Mismatch as exc:
                return exc
        else:
            played = replay_env(recorded, job)
            if isinstance(played, Mismatch):
                return played
    else:
        played = play_arena(job, mode)    # the arena has no replay by actions: the whole game again
    return compare_game(recorded, played, ai)


# ---------------------------------------------------------------- the jobs
def _preset_text(tid):
    from lib.read_team import preset_team_path
    with open(preset_team_path(tid), encoding='utf-8', errors='replace') as handle:
        return handle.read()


def _tier(tid):
    """The tier preset ``tid`` belongs to, ``None`` for a team that is no preset: where a team comes from.

    The tier is written down with every game (both teams of a random game are presets of
    one tier); it is where the teams were drawn from, not something the engine reads.
    """
    if tid is None:
        return None
    from lib.read_team import preset_tier
    return preset_tier(tid)


def _team(token):
    """``(preset id or None, text)`` of a team given as a preset id or as the path of a team sheet."""
    token = token.strip()
    try:
        tid = int(token)
    except ValueError:
        try:
            with open(token, encoding='utf-8', errors='replace') as handle:
                return None, handle.read()
        except OSError as exc:
            raise RecordError('cannot read the team sheet %s: %s' % (token, exc))
    try:
        return tid, _preset_text(tid)
    except OSError as exc:
        raise RecordError('cannot read preset team %d: %s' % (tid, exc))


def make_jobs(seats, games, teams, seed, samples=None, mirror=False):
    """``games`` jobs; each holds the texts of its teams, so that nothing is drawn again later.

    ``teams`` is a pair ``(preset id or sheet path, ...)`` or ``None``: then both teams
    of a game are presets of one tier, drawn as ``ai.neural.collect.make_jobs`` draws
    them (the presets it can use).  With ``mirror`` the teams come in pairs, each pair
    played from both seats with one seed; ``games`` must then be even.
    """
    if games < 1:
        raise RecordError('--games needs at least one game')
    if mirror and games % 2:
        raise RecordError('--mirror needs an even number of games: the teams come in pairs')
    cache = {}

    def text_of(tid):
        if tid not in cache:
            cache[tid] = _preset_text(tid)
        return cache[tid]

    if teams is None:
        from ai.arena import usable_team_ids
        from ai.neural.collect import make_jobs as draw
        with contextlib.redirect_stdout(sys.stderr):
            ids = usable_team_ids()
        drawn = draw(seats, games // 2 if mirror else games, ids, seed, samples, mirror)
    else:
        pair = [_team(token) for token in teams]
        cache.update((tid, text) for tid, text in pair if tid is not None)
        rng, drawn = random.Random(seed), []
        for _ in range(games // 2 if mirror else games):
            game_seed = rng.randrange(1 << 30)
            drawn.append((seats[0], seats[1], game_seed, pair[0][0], pair[1][0], samples))
            if mirror:
                drawn.append((seats[1], seats[0], game_seed, pair[1][0], pair[0][0], samples))
    return [{'seats': [spec_a, spec_b], 'seed': game_seed, 'presets': [ta, tb], 'tiers': [_tier(ta), _tier(tb)],
             'teams': [text_of(ta), text_of(tb)], 'samples': job_samples}
            for spec_a, spec_b, game_seed, ta, tb, job_samples in drawn]


def job_of(seats, teams, seed, samples=None):
    """One job of two given teams: a fixed scenario.

    ``teams`` is a pair of preset ids, of team sheets or of the paths of team sheets
    (one value alone: both teams).
    """
    if isinstance(teams, (str, int)):
        teams = (teams, teams)
    pair = []
    for team in teams:
        if type(team) is int or (isinstance(team, str) and '\n' not in team):
            pair.append(_team(str(team)))
        else:
            pair.append((None, team))      # a team sheet
    return {'seats': list(seats), 'seed': seed, 'presets': [tid for tid, _ in pair],
            'tiers': [_tier(tid) for tid, _ in pair], 'teams': [text for _, text in pair], 'samples': samples}


# ---------------------------------------------------------------- the manifest, the file
def _git(*args):
    try:
        return subprocess.check_output(['git'] + list(args), cwd=ROOT, stderr=subprocess.DEVNULL,
                                       ).decode('utf-8', 'replace')
    except (OSError, subprocess.CalledProcessError, ValueError):
        return ''


def _version(name):
    """The version of an installed package, None when it is not installed (or does not say)."""
    try:
        from importlib import metadata
        return metadata.version(name)
    except Exception:
        return None


def _file_digest(path):
    with open(path, 'rb') as handle:
        return hashlib.sha1(handle.read()).hexdigest()


DATA_FILES = ('data/moves.py', 'data/pokedex.py', 'data/moveset.py', 'lib/const.py', 'ai/neural/ids.py')


def manifest(driver, mode, jobs, config=None):
    """The first line of a record: everything the games depend on, and what made them."""
    data = {}
    for name in DATA_FILES:
        if os.path.exists(os.path.join(ROOT, name)):
            data[name] = _file_digest(os.path.join(ROOT, name))
    from ai.neural.encode import MAPPING         # what a neural seat reads of the observation (heavy: imported here)
    change = _git('status', '--porcelain', '--untracked-files=normal') + '\n' + _git('diff', 'HEAD')
    for name in _git('ls-files', '--others', '--exclude-standard').splitlines():
        path = os.path.join(ROOT, name)
        if os.path.isfile(path) and os.path.getsize(path) < 4 << 20:
            change += '\n%s %s\n' % (name, _file_digest(path))
    return {'format': FORMAT, 'version': VERSION, 'driver': driver, 'mode': mode, 'mapping': MAPPING,
            'created': time.strftime('%Y-%m-%dT%H:%M:%S'), 'argv': sys.argv[1:],
            'commit': _git('rev-parse', 'HEAD').strip(),
            'worktree': digest(change) if change.strip() else 'clean',
            'python': platform.python_version(), 'implementation': platform.python_implementation(),
            'platform': platform.platform(),
            'packages': dict((name, _version(name)) for name in ('numpy', 'torch', 'PyQt5', 'redis', 'werkzeug')),
            'data': data, 'jobs': jobs, 'jobs_digest': digest(canonical(jobs)),
            'tool': _file_digest(os.path.abspath(__file__)),      # the tool that made the record
            'rng': 'every game seeds the module generator and its engine generator with the seed of the game; the '
                   'seats of a game get seed and seed + 1 and every sample, and no time limit',
            'round_limit': ROUND_LIMIT,
            'config': config or {}}


def write_record(path, head, games):
    """Write a record: the manifest, then one line per game ``(index, record)``.  Never overwrites a file."""
    if os.path.exists(path):
        raise RecordError('%s exists: a record is never overwritten, give the new one another name' % path)
    part = path + '.part'
    opener = gzip.open if path.endswith('.gz') else open
    try:
        handle = opener(part, 'xt', encoding='utf-8')
    except FileExistsError:
        raise RecordError('%s.part exists: a record is being written there, or one was cut short' % path)
    try:
        with handle:
            handle.write(json.dumps(head, sort_keys=True) + '\n')
            for index, record in games:
                handle.write(json.dumps({'game': index, 'record': record}, sort_keys=True) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(part, path)            # fails when the record is there already
        except OSError as exc:
            raise RecordError('cannot put the record at %s: %s' % (path, exc))
    finally:
        if os.path.exists(part):
            os.remove(part)


def _json_line(line, path, number):
    try:
        return json.loads(line)
    except ValueError as exc:
        raise RecordError('%s line %d is not whole JSON (%s): the file is cut short or is no record'
                          % (path, number, exc))


def read_record(path):
    """``(manifest, games)`` of a record; ``games`` is a list of ``(index, record)`` in the order of the file.

    A file of another format or version, a game line without what it needs, and one
    cut short raise ``RecordError``.  A record holds the data of every point: one of
    digests only (an older idea of the format) is refused.
    """
    opener = gzip.open if path.endswith('.gz') else open
    try:
        with opener(path, 'rt', encoding='utf-8') as handle:
            lines = handle.read().splitlines()
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as exc:
        raise RecordError('cannot read %s: %s' % (path, exc))
    if not lines:
        raise RecordError('%s is empty: a record holds a manifest and at least one game' % path)
    head = _json_line(lines[0], path, 1)
    if not isinstance(head, dict) or head.get('format') not in (FORMAT, UI_FORMAT):
        raise RecordError('%s is not a record of this tool (first line: %s)' % (path, _short(head)))
    ui = head['format'] == UI_FORMAT
    if head.get('version') != VERSION:
        raise RecordError('%s is a record of version %s, this tool reads version %d'
                          % (path, head.get('version'), VERSION))
    for key in (('driver', 'jobs', 'samples') if ui else ('driver', 'mode', 'jobs')):
        if key not in head:
            raise RecordError('%s: the manifest has no %s' % (path, key))
    if not isinstance(head['jobs'], list):
        raise RecordError('%s: the jobs of the manifest are no list' % path)
    games = []
    for number, line in enumerate(lines[1:], 2):
        data = _json_line(line, path, number)
        if not isinstance(data, dict) or 'game' not in data or not isinstance(data.get('record'), dict):
            raise RecordError('%s line %d is not a game' % (path, number))
        record = data['record']
        if ui:
            if not _is_ui_record(record):
                raise RecordError('%s line %d is not a sample: it holds no games and the streams of two seats'
                                  % (path, number))
            games.append((data['game'], record))
            continue
        for key in ('points', 'final'):
            if key not in record:
                raise RecordError('%s line %d: the game has no %s' % (path, number, key))
        if not isinstance(record['points'], list) or not isinstance(record['final'], dict):
            raise RecordError('%s line %d: the points or the end of the game are not data' % (path, number))
        if record['final'].get('outcome') not in OUTCOMES:
            raise RecordError('%s line %d: the game ended in a way this tool does not know (%s)'
                              % (path, number, _short(record['final'].get('outcome'))))
        if not record['points'] and record['final'].get('outcome') != 'setup-error':
            raise RecordError('%s line %d: the game has no decision point' % (path, number))
        for point in record['points']:
            if not isinstance(point, dict) or any(key not in point for key in (
                    'kind', 'pid', 'round', 'obs', 'other', 'mask', 'events', 'digest')):
                raise RecordError('%s line %d: a decision point without kind, pid, round, obs, other, mask, '
                                  'events and digest (a record holds the data of every point, not only a digest)'
                                  % (path, number))
        games.append((data['game'], record))
    if not games:
        raise RecordError('%s holds no game: an empty record verifies nothing' % path)
    return head, games


# ---------------------------------------------------------------- many games, in parallel
def _quiet_stdout():
    """The engine prints a lot; what a worker prints is thrown away."""
    sys.stdout = open(os.devnull, 'w')


def _record_task(args):
    driver, mode, index, job = args
    try:
        return index, record_game(driver, job, mode)
    except RecordError as exc:              # a value that cannot be recorded: said so, not passed over
        return index, {'points': [], 'trace': [], 'final': _final_error(exc, 'record-error')}


def _verify_task(args):
    driver, mode, index, record, job = args
    try:
        return index, verify_game(driver, record, job, mode)
    except RecordError:
        raise
    except Exception as exc:                # what verifying this game raised
        return index, Mismatch('error', '$', 'the game verified', '%s: %s' % (type(exc).__name__, exc))


def _parallel(task, work, workers, what, progress=None):
    """``task`` over ``work`` (a list of argument tuples), on ``workers`` processes, in the order of ``work``.

    Every game is waited for in its turn: a worker that dies would otherwise leave the
    pool waiting for ever, so when a game has not come back for a quarter of an hour
    the run is given up with an error.
    """
    if workers <= 1 or len(work) < 2:
        out = []
        for done, args in enumerate(work, 1):
            out.append(task(args))
            if progress:
                progress(done, len(work))
        return out
    context = multiprocessing.get_context('spawn')
    out = []
    with context.Pool(workers, initializer=_quiet_stdout) as pool:
        pending = [pool.apply_async(task, (args,)) for args in work]
        for done, result in enumerate(pending, 1):
            try:
                out.append(result.get(timeout=900))
            except multiprocessing.TimeoutError:
                raise RecordError('%s: game %d did not come back within 900 s, a worker may have died'
                                  % (what, done - 1))
            if progress:
                progress(done, len(work))
    return out


def summarize_records(records):
    """``(outcomes, why the games that did not end did not, decision points by kind)`` of recorded games."""
    outcomes, kinds, why = {}, {}, {}
    for _, record in records:
        final = record.get('final') or {}
        outcomes[final.get('outcome')] = outcomes.get(final.get('outcome'), 0) + 1
        if final.get('outcome') in ('crash', 'player-crash', 'setup-error'):
            key = '%s (%s)' % (final.get('outcome'), final.get('error_type'))
            why[key] = why.get(key, 0) + 1
        for point in record.get('points', []):
            kinds[point['kind']] = kinds.get(point['kind'], 0) + 1
    return outcomes, why, kinds


def _scenario_of(head, index):
    """The name of the fixed scenario game ``index`` is, when the record was made of scenarios."""
    names = (head.get('config') or {}).get('scenarios') or []
    return ' (%s)' % names[index] if 0 <= index < len(names) else ''


def _tell_why(why):
    """The games that ended by an exception, by the class of it: the known failures are listed, not passed over."""
    for key in sorted(why, key=lambda key: (-why[key], key)):
        print('    %s: %s' % (key, why[key]))


def _counts(counts):
    return ', '.join('%s %d' % (key, counts[key]) for key in sorted(counts, key=str))


# ---------------------------------------------------------------- what it costs
def _bench_play(args):
    """In a worker: ``args[0]`` games of a fixed workload, played plain or with the record of every point."""
    from ai.neural import record as R
    what, jobs = args
    started = time.perf_counter()
    rounds, size = 0, 0
    for job in jobs:
        if what == 'plain':
            rounds += R.play_quietly(tuple_of_job(job))['rounds']
        else:
            record = record_game('env', job)
            rounds += record['final'].get('rounds') or 0
            size += len(canonical(record))
    seconds = time.perf_counter() - started
    return {'seconds': seconds, 'games': len(jobs), 'rounds': rounds, 'bytes': size}


def tuple_of_job(job):
    """``job`` as the arena and ``ai.neural.record`` take it (presets only: the workload is drawn with them)."""
    return job['seats'][0], job['seats'][1], job['seed'], job['presets'][0], job['presets'][1], job['samples']


def _bench_decisions(spec, teams, seed, limit):
    """What a strategy AI gets done in its default time budget: the first ``limit`` turn decisions of a fixed game."""
    from ai.neural import record as R
    from ai.neural.env import Aborted, BattleEnv, builtin_action, builtin_in_turn
    random.seed(seed)
    seats = [R.build_seat(spec, seed), R.build_seat(spec, seed + 1)]
    env = BattleEnv(seats, ROUND_LIMIT).reset(teams, seed)
    times, done = [], {'samples': 0, 'sims': 0}

    def ask(pid, forced):
        started = time.perf_counter()
        action = builtin_in_turn(env, pid) if forced else builtin_action(env, seats[pid])
        if not forced and env.kind == 'turn':
            times.append(time.perf_counter() - started)
            report = getattr(getattr(seats[pid], 'ai', None), 'last_report', None)
            if report:
                done['samples'] += report['samples']
                done['sims'] += report['sims']
        return action

    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        while not env.done and len(times) < limit:
            actions = {}
            for pid in env.to_act:
                try:
                    actions[pid] = ask(pid, False)
                except Aborted as exc:
                    env.abort(exc.pid)
                    break
            if env.done:
                break
            try:
                env.step(actions, in_turn=lambda e, pid: ask(pid, True))
            except Exception:
                break
    return {'decisions': len(times), 'seconds': sum(times), 'samples': done['samples'], 'sims': done['sims']}


def _median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else None


def cmd_bench(args):
    """Throughput of the engine, the cost of the record, what the strategy AIs get done, the memory of a worker."""
    import multiprocessing
    import resource
    if args.repeats < 1 or args.games < 1 or args.decisions < 1:
        raise RecordError('--repeats, --games and --decisions need at least 1')
    if os.path.exists(args.out):
        raise RecordError('%s exists: a performance sample is never overwritten' % args.out)
    seats = ['RandomPlayer', 'RandomPlayer']
    jobs = make_jobs(seats, args.games, None, args.seed)
    plain, recorded = [], []
    context = multiprocessing.get_context('spawn')    # a worker of its own: its peak memory is what is measured
    with context.Pool(1, initializer=_quiet_stdout) as pool:
        for _ in range(args.repeats):
            plain.append(pool.apply_async(_bench_play, (('plain', jobs),)).get(timeout=3600))
            recorded.append(pool.apply_async(_bench_play, (('record', jobs),)).get(timeout=3600))
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024       # bytes, on Linux
    out = {'format': FORMAT + '-bench', 'version': VERSION, 'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
           'argv': sys.argv[1:], 'commit': _git('rev-parse', 'HEAD').strip(),
           'python': platform.python_version(), 'implementation': platform.python_implementation(),
           'platform': platform.platform(), 'cpu_count': os.cpu_count(),
           'load_average': [round(value, 1) for value in os.getloadavg()],
           'workload': {'games': args.games, 'seed': args.seed, 'seats': seats, 'presets': [job['presets'] for job in jobs]},
           'repeats': args.repeats}
    out['engine'] = {
        'games_per_second': _median([run['games'] / run['seconds'] for run in plain]),
        'turns_per_second': _median([run['rounds'] / run['seconds'] for run in plain]),
        'seconds_per_run': [round(run['seconds'], 2) for run in plain],
        'turns_per_run': [run['rounds'] for run in plain]}
    out['record'] = {
        'seconds_per_run': [round(run['seconds'], 2) for run in recorded],
        'cost_over_playing': _median([rec['seconds'] / play['seconds'] for rec, play in zip(recorded, plain)]),
        'megabytes_per_1000_games': _median([run['bytes'] / 1e6 / run['games'] * 1000 for run in recorded])}
    out['clone'] = None                             # there is no clone before the kernel of phase 2
    out['peak_rss_bytes_of_a_worker'] = peak
    for name, spec in (('smart', 'SmartPlayer'), ('genius', 'GeniusPlayer')):
        with contextlib.redirect_stdout(sys.stderr):
            runs = [_bench_decisions(spec, (217, 254), 1, args.decisions) for _ in range(args.repeats)]
        out[name] = {'seats': spec, 'teams': [217, 254], 'seed': 1, 'time_budget': 'the default of the AI',
                     'decisions': [run['decisions'] for run in runs],
                     'seconds_per_decision': _median([run['seconds'] / max(run['decisions'], 1) for run in runs]),
                     'samples_per_second': _median([run['samples'] / run['seconds'] for run in runs if run['seconds']]),
                     'simulations_per_second': _median([run['sims'] / run['seconds'] for run in runs if run['seconds']])}
    folder = os.path.dirname(os.path.abspath(args.out))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with open(args.out, 'x', encoding='utf-8') as handle:
        json.dump(out, handle, indent=1, sort_keys=True)
        handle.write('\n')
    print('engine: %.0f turns per second (%d games, %s), a record costs %.1f times playing it, %.1f MB per 1000 games'
          % (out['engine']['turns_per_second'], args.games, ', '.join(str(t) for t in out['engine']['turns_per_run']),
             out['record']['cost_over_playing'], out['record']['megabytes_per_1000_games']))
    for name in ('smart', 'genius'):
        print('%s: %.2f s per decision, %d samples and %d simulations per second, in the default time budget' % (
            name, out[name]['seconds_per_decision'], out[name]['samples_per_second'],
            out[name]['simulations_per_second']))
    print('peak memory of a worker: %.0f MB; load average %s' % (peak / 1e6, out['load_average']))
    print('written to %s' % args.out)
    return 0


# ---------------------------------------------------------------- what the clients are sent
UI_FORMAT = FORMAT + '-ui'
UI_FILE = os.path.join('tests', 'equivalence_ui_samples.json')
SCENARIO_FILE = os.path.join('tests', 'equivalence_scenarios.json')
ASKS = (1, 2, 4)                  # Signal.Move, Signal.Switch, Signal.Switch_in_turn: a client is asked for something
UI_EVENTS = ('msg', 'sent', 'forfeit', 'rematch', 'offline')


def _in_root(path):
    """A path of the command line as it is, or under the repository root."""
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def _ui_spec(path, scenarios_path):
    """The samples of ``path`` (``tests/equivalence_ui_samples.json``): ``(samples, jobs)``.

    A sample is ``{'name', 'shows', 'games', 'again'}``.  Its games are fixed scenarios
    by name, played one after another on the same seats as a rematch is; each is
    ``{'job', 'scenario', 'give_up'}``, where ``give_up`` is ``[side, round]``: that side
    gives up at its first move of that round (``None``: nobody does).  ``again`` is
    ``{'seat', 'after'}`` or ``None``: the client of that seat loses its connection and
    comes back after one of its asks, before it answered (``'asked'``) or after
    (``'answered'``).
    """
    with open(path, encoding='utf-8') as handle:
        spec = json.load(handle)
    if (not isinstance(spec, dict) or spec.get('format') != UI_FORMAT
            or not isinstance(spec.get('samples'), dict) or not spec['samples']):
        raise RecordError('%s holds no samples of the format %s' % (path, UI_FORMAT))
    scenario_jobs, config = _scenario_jobs(scenarios_path)
    by_name = dict(zip(config['scenarios'], scenario_jobs))
    samples, jobs = [], []
    for name in sorted(spec['samples']):
        item = spec['samples'][name]
        if not isinstance(item, dict) or not isinstance(item.get('games'), list) or not item['games']:
            raise RecordError('%s: the sample %s has no games' % (path, name))
        games = []
        for played in item['games']:
            if not isinstance(played, dict) or played.get('scenario') not in by_name:
                raise RecordError('%s: the sample %s plays a scenario that is not in %s'
                                  % (path, name, scenarios_path))
            give_up = played.get('give_up')
            if give_up is not None and (not isinstance(give_up, list) or len(give_up) != 2
                                        or give_up[0] not in (0, 1) or not isinstance(give_up[1], int)
                                        or isinstance(give_up[1], bool)):
                raise RecordError('%s: the sample %s gives up as %s, not as [side, round]'
                                  % (path, name, _short(give_up)))
            games.append({'job': len(jobs), 'scenario': played['scenario'], 'give_up': give_up})
            jobs.append(by_name[played['scenario']])
        again = item.get('again')
        if again is not None and (not isinstance(again, dict) or set(again) != {'seat', 'after'}
                                  or again['seat'] not in (0, 1) or again['after'] not in ('asked', 'answered')):
            raise RecordError('%s: the client of the sample %s comes back as %s, not as {"seat", "after"}'
                              % (path, name, _short(again)))
        samples.append({'name': name, 'shows': item.get('shows', ''), 'games': games, 'again': again})
    return samples, jobs


def _give_up(script, recorded, give_up):
    """In ``script``: the seat ``give_up[0]`` gives up at its first move of round ``give_up[1]``."""
    pid, at_round = give_up
    own = [point for point in recorded['points'] if point['pid'] == pid]
    index = next((k for k, point in enumerate(own) if point['kind'] == 'turn' and point['round'] == at_round), None)
    if index is None:
        raise RecordError('side %d is not asked for a move in round %s: it cannot give up there' % (pid, at_round))
    script[pid][index] = ('turn', SURRENDER)


def _held_to(recorded, played, give_up):
    """``None`` when the threaded game is the game ``BattleEnv`` played, else a line saying where it is not.

    Every point the threaded game came to is the same as the one ``BattleEnv`` came to
    before it (what the seat saw, what it was allowed, the events, the action).  Where a
    seat gives up the point of it is the same but for the action, and the game ends there.
    """
    want, got = recorded['points'], played['points']
    count = len(got) - 1 if give_up else len(got)
    if len(want) < count or (give_up and (len(got) > len(want) or got[-1].get('action') != SURRENDER)):
        return '%d points played for the %d BattleEnv came to' % (len(got), len(want))
    for i in range(count):
        if any(want[i].get(key) != got[i].get(key) for key in ('kind', 'pid', 'round', 'digest')):
            return 'point %d is not the same (%s of side %s in round %s)' % (
                i, got[i].get('kind'), got[i].get('pid'), got[i].get('round'))
    if give_up:
        a, b = dict(want[count]), dict(got[count])
        for key in ('action', 'digest'):
            a.pop(key, None)
            b.pop(key, None)
        return None if first_difference(a, b) is None else 'the point at which the seat gives up is not the same'
    a, b = recorded['final'], played['final']
    if a.get('winner') != b.get('winner') or a.get('rounds') != b.get('rounds') or b.get('outcome') != 'decided':
        return 'it ended otherwise (%s, side %s won after %s rounds; BattleEnv: side %s won after %s rounds)' % (
            b.get('outcome'), b.get('winner'), b.get('rounds'), a.get('winner'), a.get('rounds'))
    return None


def _again(streams, again):
    """Cut the streams of a sample where the client of a seat loses its line, and let it come back.

    The server keeps the last state it sent a client and writes it again when the client
    comes back (``Server.resend``).  ``offline`` is the line going; the message after it is
    what the client is given again.  It is the ask itself in both cases: after ``'asked'``
    nothing else was sent, and after ``'answered'`` nothing is sent to a seat from its
    answer until the other side has answered too.
    """
    if again is None:
        return
    stream = streams[again['seat']]
    asks = [i for i, event in enumerate(stream) if event[0] == 'msg' and event[1]['action_required'] in ASKS]
    if len(asks) < 3:
        raise RecordError('the seat is asked %d times: too few for a sample of a client that comes back' % len(asks))
    index = asks[2]                          # the third ask: the view holds a battle when the line goes
    cut = index + 1
    if again['after'] == 'answered':
        cut = index + 2
        if len(stream) <= index + 1 or stream[index + 1][0] != 'sent':
            raise RecordError('the seat does not answer the ask after which the sample has it lose its line')
    if [i for i in range(cut) if stream[i][0] == 'msg'][-1] != index:
        raise RecordError('the seat is sent something after that ask: what it is given again is not the ask')
    del stream[cut:]
    stream.append(['offline'])
    stream.append(['msg', dict(stream[index][1])])


# ---- played by the session (stage 4 of the refactor, batches 4b and 4c) --------------------------------------
# What play_threaded is for the threaded game, for the session (``session/``): the same scripted seats, the same
# records, the messages the clients are sent.  The ``ui`` command records and verifies with it since batch 4c; the
# threaded game stays as the counterpart until batch 4e deletes it.

LIMIT = 300                       # seconds the games of one call may take


def quiet(fn, *args, **kwargs):
    """The engine prints a lot; keep it out of the output."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return fn(*args, **kwargs)


def scripted(text, seed=1):
    """A maker of a scripted seat that will play the team sheet ``text`` (``game_of``)."""
    return lambda sink: _scripted_class()([], [], text, seed, sink)


def game_of(makers, server=None):
    """``(game, players, sink)``: a ``Game(mode='online')`` (no players of its own, no thread started) whose two
    seats are made by ``makers`` -- each is called with the server the game tells its result to -- and that server
    (``_MessageSink``: every message a seat is sent is kept there too, when the session's subscribers pass it on;
    ``server`` gives one of a kind of its own)."""
    from main.game import Game
    game = Game(game_id=0, mode='online')
    game.game_nums = 1
    game.log.latency = 0
    game.players.clear()
    sink = _MessageSink() if server is None else server
    game.set_server(sink)
    players = []
    for pid, make in enumerate(makers):
        player = make(sink)
        player.set_game(game, pid, game.env, game.log)
        game.players.append(player)
        players.append(player)
    return game, players, sink


def shell(texts, seed=1, seat=None, server=None):
    """``(game, players, sink)``: a game whose two seats are scripted ones (``_ScriptedPlayer``, or ``seat``, a
    subclass) that will play the team sheets ``texts``: with an empty script, a person's seat to the session."""
    return game_of([lambda sink, text=text: (_scripted_class() if seat is None else seat)([], [], text, seed, sink)
                    for text in texts], server)


def animated(game):
    """``game`` as a window that switched the animations on has it (``play_threaded(animate=True)``): its log keeps a
    director, and the battle is not kept waiting for a beat to be shown."""
    from main import beats
    clips = beats.catalog(os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json'))
    if not clips.get('clips'):
        raise RecordError('the assets hold no animations (resource/assets/fx/index.json): a battle cannot be '
                          'recorded as a seat that animates it takes it (git submodule update --init resource/assets)')
    game.watch(clips)
    game.log._wait = lambda beats, seconds: None
    return game


def session_final(outcome, events, fault):
    """How the session's game ended, in the shape of the tool's ``final`` (``play_threaded``)."""
    if outcome is None:                                 # the session did not come to this game: a client failed
        return {'events': events, 'outcome': 'not played', 'winner': None, 'rounds': None, 'aborted_by': None,
                'illegal': 0, 'error': str(fault[1]) if fault else None, 'error_type': type(fault[1]).__name__ if fault
                else None, 'frames': None, 'crashed_pid': fault[0] if fault else None, 'at': None}
    final = {'events': events, 'outcome': 'decided', 'winner': outcome.winner, 'rounds': outcome.rounds,
             'aborted_by': None, 'illegal': 0, 'error': None, 'error_type': None, 'frames': None,
             'crashed_pid': None, 'at': None}
    if fault is not None:
        pid, exc = fault
        final.update(outcome='aborted', error=str(exc), error_type=type(exc).__name__, crashed_pid=pid)
        final['aborted_by'] = pid
    elif outcome.kind == 'crash':
        final['outcome'] = 'crash'
        final['error'], final['error_type'], final['frames'] = _error_parts(outcome.error)
    elif outcome.kind == 'aborted':
        final.update(outcome='aborted', aborted_by=outcome.by, crashed_pid=outcome.by)
    elif outcome.kind == 'cancelled':
        final.update(outcome='no-loser', winner=None)
    elif outcome.winner is None:
        final['outcome'] = 'no-loser'
    return final


def play_sessioned(games, animate=False, server=None):
    """``games``: ``[(recorded, job), ...]``, played one after the other on the same seats by one session -- the
    threaded game plays one of them a time (``play_threaded``).  Each ``recorded`` is a game recorded with the
    ``env`` driver or the points of one the threaded game played (``script`` and ``wait`` are made from its points by
    ``_script_of``; a third item ``script`` replaces what is made), and ``job`` its teams and its seed: the engine's
    generator is seeded with it, so that this is the same battle with the same random stream.

    The seats are the scripted ones, to the session each is a person's seat: told by its signal, as ``UI_Player``
    is, and what its client does (answering what the record has, giving up) is done from a thread of its own through
    the session, as a client's thread would.  The order in which the answers arrive is the record's: a seat waits
    until the other seat handed in as many answers as the record has before its own ask (``wait``, ``arrived``).

    Returns ``{'points', 'trees', 'others', 'final', 'streams', 'messages', 'ended'}`` of the last game as
    ``play_threaded`` does, and ``'games'``: that of every game; ``'outcomes'``: the session's, ``'win_loss'``: its
    record.

    With ``animate`` the seats are clients that animate the battle (what ``play_threaded(animate=True)`` is).
    ``server`` is what the game tells its result to (``game_of``).
    """
    import threading
    from ai.neural.env import engine_action
    from session import Person, Session
    script, wait, deals, counts = [[], []], [[], []], [], []
    for game in games:
        recorded, job = game[0], game[1]
        own = _script_of(recorded)
        if len(game) > 2:
            own = (game[2], own[1])
        before = [len(script[1]), len(script[0])]        # the other seat's answers before this game
        for pid in (0, 1):
            script[pid].extend(own[0][pid])
            wait[pid].extend(number + before[pid] for number in own[1][pid])
        deals.append((list(job['teams']), job['seed']))
        counts.append([len(own[0][0]), len(own[0][1])])
    first = [[0], [0]]                                  # seat -> the number of its asks before each game
    for count in counts:
        for pid in (0, 1):
            first[pid].append(first[pid][-1] + count[pid])

    class Seat(_scripted_class()):
        """The tool's scripted seat; its team is that of the game being dealt."""

        def __init__(self, *args):
            _scripted_class().__init__(self, *args)
            self.dealt = 0

        def set_team(self):
            teams, seed = deals[min(self.dealt, len(deals) - 1)]
            self.text, self.seed = teams[self.pid], seed
            self.dealt += 1
            _scripted_class().set_team(self)

    game, players, sink = shell(deals[0][0], seat=Seat, server=server)
    for pid in (0, 1):
        player = players[pid]
        player.script, player.wait = list(script[pid]), list(wait[pid])
    if animate:
        animated(game)
    session = Session(game, [Person(), Person()], games=len(games))
    tap = EventTap(game.log, lambda raw, log=game.log: log.log_text[-1] if log.log_text else None)
    tap.install()
    recs = [_GamePoints(game, tap) for _ in games]
    for player in players:
        player.rec = recs[0]
    finals = [None] * (len(games) - 1) + [[]]
    arrived = [0, 0]
    for player in players:
        player.arrived = arrived

    gate = threading.Condition()                        # what a seat was told and its client did not look at yet
    told = [None, None]
    done = [False]

    def hear(pid, msg):
        sink.take(pid, msg)
        if msg.get('action_required') in ASKS:
            with gate:
                told[pid] = (msg['action_required'], session.request_of(pid))
                gate.notify_all()

    def flush(before):
        """The events told since the last point: those of the end of the game before, for its ``final``."""
        if before and finals[before - 1] is None:
            finals[before - 1] = tap.take()

    def client(pid):
        """The seat's client: what ``_ScriptedPlayer.mainloop`` and ``_answer`` do, through the session."""
        seat, other = players[pid], 1 - pid
        try:
            while True:
                with gate:
                    while told[pid] is None and not done[0]:
                        gate.wait()
                    if told[pid] is None:
                        return
                    sign, request_id = told[pid]
                    told[pid] = None
                number = next(i for i in range(len(games)) if first[pid][i] <= seat.asks < first[pid][i + 1])
                # a seat's first ask of a game is for the lead (``game.Round`` is not zeroed between the games of one
                # session, as between those of ``Game.mainloop``: it does not say which ask this is)
                kind = ('turn' if sign == 1 else 'in_turn' if sign == 4
                        else 'lead' if seat.asks == first[pid][number] else 'switch')
                deadline = time.time() + 30
                while arrived[other] < seat.wait[seat.asks]:
                    if done[0]:
                        return                         # the battle is over meanwhile (the other side gave up)
                    if time.time() > deadline:
                        raise _Fault('asked for a %s before seat %d handed in what the record has before it'
                                     % (kind, other))
                    time.sleep(0.0005)
                rec = recs[number]
                with gate:                             # one point at a time: the events told since belong to the first
                    flush(number)
                    i = rec.visit(pid, kind)
                try:
                    if seat.asks >= len(seat.script):
                        raise _Fault('asked for a %s, and the script of the seat is at its end' % kind)
                    want, aid = seat.script[seat.asks]
                    if want != kind:
                        raise _Fault('asked for a %s, the script of the seat has a %s here' % (kind, want))
                    seat.asks += 1
                    if aid == SURRENDER:
                        rec.points[i]['action'] = SURRENDER
                        sink.note(pid, 'forfeit')       # the forfeit button: the client asks, and hands nothing in
                        if not session.surrender(pid):
                            raise _Fault('asked to give up, and the session would not take it')
                    elif aid is None:
                        raise _Fault('the script has the seat hand in nothing: a person cannot')
                    else:
                        rec.points[i]['action'] = aid
                        sink.handed(pid, aid)           # what its client wrote: the move by its number
                        if not _is_taken(seat, kind, aid):
                            raise _Fault('the engine does not take action %d here' % aid)
                        if not session.submit(pid, request_id, engine_action(aid)):
                            raise _Fault('the answer was not taken for the request the seat was asked')
                        arrived[pid] += 1
                finally:
                    rec.seal(i)
        except Exception as exc:                        # the game is told it is over; the point of it is kept
            seat.fault = exc
            session.cancel()

    for pid in (0, 1):
        session.subscribe(lambda msg, pid=pid: hear(pid, msg), seat=pid)
    threads = [threading.Thread(target=client, args=(pid,), name='seat %d' % pid) for pid in (0, 1)]
    for thread in threads:
        thread.daemon = True
        thread.start()
    with open(os.devnull, 'w') as sink_file, contextlib.redirect_stdout(sink_file):
        session.start()
        if not session.join(LIMIT):
            session.cancel()
            raise RecordError('the session did not end within %d s' % LIMIT)
    with gate:
        done[0] = True
        gate.notify_all()
    for thread in threads:
        thread.join(30)
    finals[-1] = tap.take()
    faults = [(player.pid, player.fault) for player in players if player.fault is not None]
    played = []
    for number, rec in enumerate(recs):
        outcome = session.outcomes[number] if number < len(session.outcomes) else None
        played.append({'points': rec.points, 'trees': rec.trees, 'others': rec.others,
                       'final': session_final(outcome, finals[number], faults[0] if faults else None)})
    last = dict(played[-1])
    last.update(streams=sink.streams, messages=sink.messages, ended=sink.ended, games=played,
                outcomes=list(session.outcomes), win_loss=list(session.win_loss),
                faults=[(pid, str(exc)) for pid, exc in faults])
    return last


def _is_taken(seat, kind, aid):
    """Whether the seat's own check takes the action ``aid`` (asked of a copy: the session is handed the move by its
    number, as a client hands it in)."""
    from ai.neural.env import engine_action
    action = engine_action(aid)
    return seat.check_valid_action(action) if kind == 'turn' else seat.check_valid_switch(action)


def play_sample(sample, jobs, animate=False):
    """One sample of what the clients are sent (``tests/equivalence_ui_samples.json``), played by the session: what
    ``play_ui_sample`` is with ``play_threaded``.  Every game is recorded through ``BattleEnv`` (which gives the
    actions) and played by the session with them, and held to the other one (``_held_to``); a game of a sample is a
    session of its own, as a game of the threaded game was a game of its own, and ``['rematch']`` marks where the
    next begins.

    Returns ``{'games', 'streams', 'live'}`` as ``play_ui_sample`` does.
    """
    records, live, streams = [], [], [[], []]
    for number, game in enumerate(sample['games']):
        job = jobs[game['job']]
        give_up = game.get('give_up')
        recorded = quiet(record_game, 'env', job)
        if recorded['final'].get('outcome') != 'decided':
            raise RecordError('the scenario %s ends as %s: a sample is made of a battle that is decided'
                              % (game.get('scenario'), recorded['final'].get('outcome')))
        played = play_sessioned([(recorded, job)], animate) if give_up is None else play_sessioned(
            [(recorded, job, _giving_up(recorded, give_up))], animate)
        fault = _held_to(recorded, played, give_up is not None)
        if fault is not None:
            raise RecordError('the scenario %s: the session does not play the game BattleEnv played (%s)'
                              % (game.get('scenario'), fault))
        records.append({'points': played['points'], 'final': played['final']})
        live.append({'points': played['points'], 'trees': played['trees'], 'others': played['others'],
                     'final': played['final']})
        for pid in (0, 1):
            if number:
                streams[pid].append(['rematch'])
            streams[pid].extend(played['streams'][pid])
    _again(streams, sample.get('again'))
    return {'games': records, 'streams': streams, 'live': live}


def _giving_up(recorded, give_up):
    """The script of ``recorded`` with the seat ``give_up[0]`` giving up at its first move of round ``give_up[1]``."""
    script, _ = _script_of(recorded)
    _give_up(script, recorded, give_up)
    return script


def play_ui_sample(sample, jobs, animate=False, sessioned=True):
    """One sample of what the clients are sent, played: ``{'games', 'streams', 'live'}`` (``animate``:
    as seats that animate the battle are sent it).

    Every game is played twice: through ``BattleEnv``, which gives the actions, and by
    the session with those actions (``play_sample``), which sends the messages.  The session is
    held to the other one (``_held_to``): it is the same battle.  The games of a sample
    follow each other on the same seats, as they do after a rematch.

    With ``sessioned=False`` it is the threaded game that plays (``play_threaded``): the
    counterpart the session is held to in the tests, until batch 4e of the refactor deletes it.

    ``games`` holds the record of every game (``points``, ``final``) and ``streams[side]``
    what the client of that side gets and does, in order (``_MessageSink``), with
    ``['rematch']`` where the next game begins.  ``live`` is what the games recorded in
    full (``trees`` and ``others`` too): what a record is compared with.
    """
    if sessioned:
        return play_sample(sample, jobs, animate)
    records, live, streams = [], [], [[], []]
    for number, game in enumerate(sample['games']):
        job = jobs[game['job']]
        give_up = game.get('give_up')
        with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
            recorded = record_game('env', job)
            if recorded['final'].get('outcome') != 'decided':
                raise RecordError('the scenario %s ends as %s: a sample is made of a battle that is decided'
                                  % (game.get('scenario'), recorded['final'].get('outcome')))
            script, wait = _script_of(recorded)
            if give_up is not None:
                _give_up(script, recorded, give_up)
            played = play_threaded(recorded, job, script, wait, animate)
        fault = _held_to(recorded, played, give_up is not None)
        if fault is not None:
            raise RecordError('the scenario %s: the threaded game is not the game BattleEnv played (%s)'
                              % (game.get('scenario'), fault))
        records.append({'points': played['points'], 'final': played['final']})
        live.append({'points': played['points'], 'trees': played['trees'], 'others': played['others'],
                     'final': played['final']})
        for pid in (0, 1):
            if number:
                streams[pid].append(['rematch'])
            streams[pid].extend(played['streams'][pid])
    _again(streams, sample.get('again'))
    return {'games': records, 'streams': streams, 'live': live}


def full_stream(stream):
    """A seat's stream with every state in full: what its client reads, message by message."""
    out, before = [], None
    for event in stream:
        if event[0] == 'msg':
            before = decode_obs(before, event[1]['state'])
            full = {'log': event[1]['log'], 'action_required': event[1]['action_required'], 'state': before}
            if 'beat' in event[1]:
                full['beat'] = event[1]['beat']
            out.append(['msg', full])
        else:
            out.append(list(event))
    return out


def write_corpus(folder, name, streams):
    """``<folder>/<sample>.seat<uid>.jsonl.gz`` for each seat: its stream with every state in full.

    One JSON object a line, ``{"msg": {...}}``, ``{"sent": {"type", "item"}}``,
    ``{"forfeit": true}``, ``{"rematch": true}``, ``{"offline": true}``: what a client is
    driven with to see what it shows.  A message of a record made with ``--animate`` carries
    the beat too (``"beat"``): what a window that animates the battle is given.
    """
    if not os.path.isdir(folder):
        os.makedirs(folder)
    files = []
    for uid, stream in enumerate(streams):
        path = os.path.join(folder, '%s.seat%d.jsonl.gz' % (name, uid))
        try:
            handle = gzip.open(path, 'xt', encoding='utf-8')
        except FileExistsError:
            raise RecordError('%s exists: the messages of a sample are never overwritten' % path)
        with handle:
            for event in full_stream(stream):
                handle.write(json.dumps({event[0]: event[1] if len(event) > 1 else True}, ensure_ascii=False) + '\n')
        files.append(path)
    return files


def _ui_task(args):
    index, sample, jobs, animate = args
    try:
        return index, play_ui_sample(sample, jobs, animate)
    except RecordError as exc:
        return index, exc


def _ui_verify_task(args):
    """In a worker: the sample recorded, played again; ``(index, the first Mismatch or None)``."""
    index, sample, jobs, recorded, animate = args
    played = play_ui_sample(sample, jobs, animate)
    if len(recorded['games']) != len(played['games']):
        return index, Mismatch('games', '$.games', '%d games' % len(recorded['games']),
                               '%d games' % len(played['games']))
    for g, (want, got) in enumerate(zip(recorded['games'], played['live'])):
        found = compare_game(want, got)
        if found is not None:
            return index, Mismatch(found.category, '$.games[%d]' % g + found.path[1:], found.recorded, found.played)
    # with every state in full: the place of a difference is a field of the state, not of how it is stored
    found = first_difference([full_stream(stream) for stream in recorded['streams']],
                             [full_stream(stream) for stream in played['streams']])
    if found:
        return index, Mismatch('messages', '$.streams' + path_text(found[0])[1:], found[1], found[2])
    return index, None


def _is_ui_record(record):
    """Whether a line of a record of samples holds a sample: its games and the streams of its two seats."""
    if not isinstance(record, dict) or not isinstance(record.get('games'), list) or not record['games']:
        return False
    for game in record['games']:
        if (not isinstance(game, dict) or not isinstance(game.get('points'), list)
                or not isinstance(game.get('final'), dict) or game['final'].get('outcome') not in OUTCOMES):
            return False
    streams = record.get('streams')
    if not isinstance(streams, list) or len(streams) != 2:
        return False
    return all(isinstance(stream, list) and all(
        isinstance(event, list) and event and isinstance(event[0], str) and event[0] in UI_EVENTS
        for event in stream) for stream in streams)


def _sample_of(head, index):
    """The name of the sample line ``index`` holds, when the record is one of samples."""
    samples = head.get('samples') if head.get('format') == UI_FORMAT else None
    return ' (%s)' % samples[index]['name'] if samples and 0 <= index < len(samples) else ''


def cmd_ui(args):
    """Record the fixed samples of what the clients of a battle are sent."""
    started = time.time()
    samples, jobs = _ui_spec(_in_root(UI_FILE), _in_root(args.scenarios))
    if os.path.exists(args.out):
        raise RecordError('%s exists: a record is never overwritten, give the new one another name' % args.out)
    if args.corpus:
        for sample in samples:
            for uid in (0, 1):
                path = os.path.join(args.corpus, '%s.seat%d.jsonl.gz' % (sample['name'], uid))
                if os.path.exists(path):
                    raise RecordError('%s exists: the messages of a sample are never overwritten' % path)
    head = manifest('threaded', 'engine', jobs,
                    {'samples': samples, 'file': UI_FILE, 'scenarios': args.scenarios})
    head['format'] = UI_FORMAT
    head['samples'] = samples                # what every line of the record holds, by number of sample
    if args.animate:
        head['animate'] = True               # the seats animate the battle: every message carries its beat
    folder = os.path.dirname(os.path.abspath(args.out))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with contextlib.redirect_stdout(sys.stderr):     # the engine prints; its output is not the record
        records = _parallel(_ui_task, [(index, sample, jobs, args.animate) for index, sample in enumerate(samples)],
                            args.workers, 'playing')
    records.sort(key=lambda item: item[0])
    failed = [(index, why) for index, why in records if isinstance(why, RecordError)]
    if failed:
        for index, why in failed:
            print('sample %d (%s): %s' % (index, samples[index]['name'], why), file=sys.stderr)
        return 2
    write_record(args.out, head, [(index, {'games': item['games'], 'streams': item['streams']})
                                   for index, item in records])
    print('Recorded %d samples of what the clients are sent to %s in %.0fs: %.1f MB' % (
        len(records), args.out, time.time() - started, os.path.getsize(args.out) / 1e6))
    for index, record in records:
        sample = samples[index]
        print('  %-20s %d game(s), rounds %s, %s messages, %s events' % (
            sample['name'], len(record['games']), ','.join(str(game['final'].get('rounds')) for game in record['games']),
            ' and '.join(str(sum(1 for event in stream if event[0] == 'msg')) for stream in record['streams']),
            ' and '.join(str(len(stream)) for stream in record['streams'])))
    if args.corpus:
        written = []
        for index, record in records:
            written.extend(write_corpus(args.corpus, samples[index]['name'], record['streams']))
        print('  %d files of what each client gets, with every state in full, in %s' % (len(written), args.corpus))
    print('  commit %s, worktree %s, Python %s (%s)' % (
        head['commit'][:7] or '?', head['worktree'][:7], head['python'], head['implementation']))
    return 0


def _verify_ui(args, head, games, jobs, known, started):
    """``verify`` of a record of samples: every sample is played again and its messages compared."""
    samples = head.get('samples')
    if (not isinstance(samples, list) or len(samples) != len(games)
            or any(not isinstance(sample, dict) or not isinstance(sample.get('games'), list) for sample in samples)):
        raise RecordError('%s: the manifest holds %d samples for %d lines' % (args.infile, len(samples), len(games)))
    for index, record in games:
        if (not 0 <= index < len(samples)
                or any(not isinstance(game, dict) or type(game.get('job')) is not int
                       or not 0 <= game['job'] < len(jobs) for game in samples[index]['games'])
                or len(samples[index]['games']) != len(record['games'])):
            raise RecordError('%s: sample %r is not one of the %d samples of the manifest, or its games are not '
                              'among the %d jobs' % (args.infile, index, len(samples), len(jobs)))
    animate = bool(head.get('animate'))       # a record made with --animate is played again as it was made
    work = [(index, samples[index], jobs, record, animate) for index, record in games]
    with contextlib.redirect_stdout(sys.stderr):
        results = _parallel(_ui_verify_task, work, args.workers, 'verifying')
    same, by_field, expected, shown, failed = 0, {}, 0, 0, 0
    for index, found in results:
        if found is None:
            same += 1
            continue
        by_field[found.category] = by_field.get(found.category, 0) + 1
        rule = _known_match(known, index, found)
        if rule is not None:
            rule[4] += 1
            expected += 1
            continue
        failed += 1
        if shown < args.show:
            shown += 1
            print('sample %d%s: [%s] %s' % (index, _sample_of(head, index), found.category, found))
    print('%s: %d samples, %d same, %d differ%s%s  (threaded game, %s, %.0fs)' % (
        os.path.basename(args.infile), len(results), same, len(results) - same - expected,
        ', %d as known' % expected if expected else '', '  FAILED' if failed else '',
        (head['commit'][:7] or 'no commit') + (', animated' if animate else ''), time.time() - started))
    if by_field:
        print('  by field: %s' % _counts(by_field))
    if known:
        print('  known differences: %d expected, %d seen' % (len(known), expected))
    left = [rule for rule in known if not rule[4]]
    if left:
        for category, path, game, why, _ in left:
            print('  known difference that did not show: sample %s [%s] %s (%s)' % (
                'any' if game is None else game, category, path, why))
        return 1
    return 1 if failed else 0


# ---------------------------------------------------------------- the commands
def cmd_record(args):
    seats = [spec.strip() for spec in args.seats.split(',')]
    if args.scenarios:
        jobs, config = _scenario_jobs(args.scenarios)
        seats = sorted(set(seat for job in jobs for seat in job['seats']))
    else:
        if len(seats) != 2 or not all(seats):
            raise RecordError('--seats needs two players, comma separated (got %r)' % args.seats)
        if args.mode == 'ai' and args.samples is None and any(
                name in spec for spec in seats for name in ('Smart', 'Genius')):
            raise RecordError('--mode ai with a strategy AI needs --samples: how many simulations it runs is part of '
                              'what is fixed (a number, or default for what the AI is set to)')
        teams = [token for token in args.teams.split(',')] if args.teams else None
        if teams is not None and len(teams) != 2:
            raise RecordError('--teams needs two teams, comma separated (got %r)' % args.teams)
        jobs = make_jobs(seats, args.games, teams, args.seed, args.samples if args.samples != 'default' else None,
                         args.mirror)
        config = {'seats': seats, 'games': args.games, 'seed': args.seed, 'mirror': args.mirror,
                  'samples': args.samples,          # a number, or 'default': what each AI is set to
                  'teams': args.teams or 'every usable preset, both teams of a game of one tier'}
    if os.path.exists(args.out):
        raise RecordError('%s exists: a record is never overwritten, give the new one another name' % args.out)
    started = time.time()
    head = manifest(args.driver, args.mode, jobs, config)
    folder = os.path.dirname(os.path.abspath(args.out))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    last = [0.0]

    def tick(done, total):
        if time.time() - last[0] >= 15 or done == total:
            last[0] = time.time()
            print('  %d of %d games after %.0fs' % (done, total, time.time() - started), file=sys.stderr, flush=True)

    with contextlib.redirect_stdout(sys.stderr):     # the engine prints; its output is not the record
        records = _parallel(_record_task, [(args.driver, args.mode, index, job) for index, job in enumerate(jobs)],
                            args.workers, 'recording', tick)
    records.sort(key=lambda item: item[0])
    write_record(args.out, head, records)
    outcomes, why, kinds = summarize_records(records)
    print('Recorded %d games of %s (%s, %s) to %s in %.0fs: %.1f MB' % (
        len(records), 'the fixed scenarios' if args.scenarios else ', '.join(seats), args.driver, args.mode,
        args.out, time.time() - started, os.path.getsize(args.out) / 1e6))
    print('  outcomes: %s' % _counts(outcomes))
    _tell_why(why)
    print('  decision points: %s' % _counts(kinds))
    if args.scenarios:
        names = config['scenarios']
        for index, record in records:
            print('    %-18s %-14s %s' % (names[index], record['final'].get('outcome'), record['final'].get('error')
                                           or ''))
    print('  commit %s, worktree %s, Python %s (%s)' % (
        head['commit'][:7] or '?', head['worktree'][:7], head['python'], head['implementation']))
    if outcomes.get('record-error'):
        print('error: %d game(s) hold something that cannot be recorded and are not verified'
              % outcomes['record-error'], file=sys.stderr)
        return 2
    return 0


def _scenario_jobs(path):
    """The jobs of ``tests/equivalence_scenarios.json``, by name: ``(jobs, config)``.

    One record of them lists the known failures as they are: a game that stops is kept
    with what made it stop, and nothing of it is skipped.
    """
    with open(path, encoding='utf-8') as handle:
        spec = json.load(handle)
    if not isinstance(spec, dict) or not isinstance(spec.get('scenarios'), dict):
        raise RecordError('%s holds no scenarios' % path)
    jobs = []
    for name in sorted(spec['scenarios']):
        item = spec['scenarios'][name]
        if not isinstance(item, dict) or any(key not in item for key in ('seats', 'presets', 'seed')):
            raise RecordError('%s: the scenario %s has no seats, presets and seed' % (path, name))
        jobs.append(job_of(item['seats'], tuple(item['presets']), item['seed'], item.get('samples')))
    return jobs, {'scenarios': sorted(spec['scenarios']), 'file': os.path.basename(path)}


def _where(record, found):
    """`` (round R, kind, side S)`` of the point a difference is in, when it is in one."""
    match = re.search(r'points\[(\d+)\]', found.path)
    if not match or int(match.group(1)) >= len(record['points']):
        return ''
    point = record['points'][int(match.group(1))]
    return ' (round %s, %s, side %s)' % (point.get('round'), point.get('kind'), point.get('pid'))


def cmd_verify(args):
    started = time.time()
    head, games = read_record(args.infile)
    mode, driver = args.mode or head['mode'], head['driver']
    jobs = head['jobs']
    if head['format'] != UI_FORMAT:            # a sample holds several games: _verify_ui looks at them
        if len(jobs) != len(games):
            raise RecordError('%s: the manifest holds %d jobs for %d games' % (args.infile, len(jobs), len(games)))
        for index, _ in games:
            if type(index) is not int or not 0 <= index < len(jobs):
                raise RecordError('%s: game %r is not one of the %d jobs of the manifest'
                                  % (args.infile, index, len(jobs)))
    for job in jobs:
        if not isinstance(job, dict) or any(key not in job for key in ('seats', 'seed', 'presets', 'teams', 'samples')):
            raise RecordError('%s: the manifest holds a job without seats, seed, presets, teams and samples'
                              % args.infile)
    games.sort(key=lambda item: item[0])
    known = _known_rules(args.known)
    if head['python'] != platform.python_version() or head['implementation'] != platform.python_implementation():
        print('note: recorded with Python %s (%s), verified with %s (%s)' % (
            head['python'], head['implementation'], platform.python_version(), platform.python_implementation()),
            file=sys.stderr)
    if head['format'] == UI_FORMAT:
        return _verify_ui(args, head, games, jobs, known, started)
    if mode not in ('engine', 'ai'):
        raise RecordError('unknown mode %r' % mode)
    if mode == 'ai' and head['mode'] != 'ai':
        raise RecordError('%s was recorded in engine mode: it holds no decisions of the AIs' % args.infile)
    if driver not in ('env', 'arena'):
        raise RecordError('%s: unknown driver %r' % (args.infile, driver))
    work = [(driver, mode, index, record, jobs[index]) for index, record in games]
    with contextlib.redirect_stdout(sys.stderr):
        results = _parallel(_verify_task, work, args.workers, 'verifying')
    results.sort(key=lambda item: item[0])
    same, by_field, expected, shown, failed = 0, {}, 0, 0, 0
    for index, found in results:
        if found is None:
            same += 1
            continue
        by_field[found.category] = by_field.get(found.category, 0) + 1
        rule = _known_match(known, index, found)
        if rule is not None:
            rule[4] += 1
            expected += 1
            continue
        failed += 1
        if shown < args.show:
            shown += 1
            print('game %d%s%s: [%s] %s' % (index, _scenario_of(head, index), _where(dict(games)[index], found),
                                            found.category, found))
    print('%s: %d games, %d same, %d differ%s%s  (%s, mode %s, %s, %.0fs)' % (
        os.path.basename(args.infile), len(results), same, len(results) - same - expected,
        ', %d as known' % expected if expected else '', '  FAILED' if failed else '',
        driver, mode, head['commit'][:7] or 'no commit', time.time() - started))
    if by_field:
        print('  by field: %s' % _counts(by_field))
    outcomes, why, kinds = summarize_records(games)
    print('  recorded outcomes: %s' % _counts(outcomes))
    _tell_why(why)
    print('  recorded decision points: %s' % _counts(kinds))
    if known:
        print('  known differences: %d expected, %d seen' % (len(known), expected))
    left = [rule for rule in known if not rule[4]]
    if left:
        for category, path, game, why, _ in left:
            print('  known difference that did not show: game %s [%s] %s (%s)' % (
                'any' if game is None else game, category, path, why))
        return 1
    return 1 if failed else 0


def _known_rules(path):
    """The differences a file says are expected: ``[category, path, game or None, why, times seen]``.

    A rule is ``{"category", "path", "why"}`` and, when it is of one game only, ``"game"``.
    It covers the first difference of one game, at exactly that field: what comes
    before the first difference is compared field by field all the same, and a game is
    never skipped as a whole.
    """
    if not path:
        return []
    with open(path, encoding='utf-8') as handle:
        rules = json.load(handle)
    if not isinstance(rules, list):
        raise RecordError('%s: a file of known differences holds a list' % path)
    out = []
    for rule in rules:
        if not isinstance(rule, dict) or any(key not in rule for key in ('category', 'path', 'why')):
            raise RecordError('%s: a known difference needs category, path and why' % path)
        out.append([rule['category'], rule['path'], rule.get('game'), rule['why'], 0])
    return out


def _known_match(known, index, found):
    for rule in known:
        if (not rule[4] and rule[0] == found.category and rule[1] == found.path
                and (rule[2] is None or rule[2] == index)):
            return rule
    return None


def _samples(text):
    """``--samples``: how many simulations a strategy AI runs, a number, or ``default`` for what the AI is set to."""
    if text.strip().lower() == 'default':
        return 'default'
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError('%r is neither a number nor default' % text)
    if value < 1:
        raise argparse.ArgumentTypeError('--samples needs at least one simulation')
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command')
    rec = commands.add_parser('record', help='play games and record every decision point')
    rec.add_argument('--driver', choices=('env', 'arena'), default='env',
                     help='env: ai.neural.env.BattleEnv (default); arena: ai.arena.SyncGame, as the arena plays')
    rec.add_argument('--mode', choices=('engine', 'ai'), default='engine',
                     help='engine: the engine is compared on the recorded actions (default); ai: also what the '
                          'players decided and scored')
    rec.add_argument('--ai', default='RandomPlayer', help='the class of both players (RandomPlayer, AlphaPlayer, '
                                                         'BetaPlayer, SmartPlayer, GeniusPlayer, ...)')
    rec.add_argument('--seats', default='', help='the two players, comma separated, when they differ (overrides --ai)')
    rec.add_argument('--games', type=int, default=2000, help='number of games in the record')
    rec.add_argument('--seed', type=int, default=2026, help='seed the jobs are drawn with')
    rec.add_argument('--mirror', action='store_true', help='play every pair of teams from both seats')
    rec.add_argument('--teams', default='', help='two preset ids or team sheet paths, comma separated '
                                                '(default: drawn from every usable preset)')
    rec.add_argument('--samples', type=_samples, default=None,
                     help='simulations per action pair of a strategy AI: a number, or default (what the AI is set to)')
    rec.add_argument('--workers', type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    rec.add_argument('--scenarios', default='',
                     help='record the fixed scenarios of this file (tests/equivalence_scenarios.json) instead')
    rec.add_argument('--out', required=True, help='the record to write (JSON lines; .gz to gzip); never overwritten')
    ui = commands.add_parser('ui', help='record the fixed samples of what the clients of a battle are sent')
    ui.add_argument('--scenarios', default=SCENARIO_FILE,
                    help='the fixed scenarios the samples play (default: tests/equivalence_scenarios.json)')
    ui.add_argument('--workers', type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    ui.add_argument('--out', required=True,
                    help='the record of the samples to write (JSON lines; .gz to gzip); never overwritten')
    ui.add_argument('--corpus', default='',
                    help='also write <corpus>/<sample>.seat<N>.jsonl.gz: what each client gets, every state in '
                         'full, to drive a client with')
    ui.add_argument('--animate', action='store_true',
                    help='the seats animate the battle, as a window that switched the animations on: the events '
                         'reach them in beats and every message carries its beat (needs the assets of the tree); '
                         'a record of its own -- not the messages of the same samples without it')
    ver = commands.add_parser('verify', help='play the games of a record again and compare')
    ver.add_argument('infile', help='the record (also one made by ui: what the clients are sent)')
    ver.add_argument('--mode', choices=('engine', 'ai'), default=None, help='default: the mode the record was made in')
    ver.add_argument('--workers', type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    ver.add_argument('--show', type=int, default=20, help='how many differences to list')
    ver.add_argument('--known', default='', help='a JSON file of the differences a rule fix is expected to '
                                                'make, each {"category", "path", "why"} and, for one game, '
                                                '"game": they do not fail the run')
    ben = commands.add_parser('bench', help='what the engine and the AIs cost on a fixed workload: three times over')
    ben.add_argument('--games', type=int, default=60, help='random games of the workload')
    ben.add_argument('--seed', type=int, default=2026, help='seed the games of the workload are drawn with')
    ben.add_argument('--decisions', type=int, default=8, help='turn decisions of each strategy AI that are timed')
    ben.add_argument('--repeats', type=int, default=3, help='how often every number is taken (the median is kept)')
    ben.add_argument('--out', required=True, help='the JSON file to write; never overwritten')
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:                  # argparse said what is wrong with the command line
        return exc.code if isinstance(exc.code, int) else 2
    if args.command == 'record':
        args.seats = args.seats or '%s,%s' % (args.ai, args.ai)
        try:
            return cmd_record(args)
        except RecordError as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
    if args.command == 'ui':
        try:
            return cmd_ui(args)
        except RecordError as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
    if args.command == 'verify':
        try:
            return cmd_verify(args)
        except RecordError as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
    if args.command == 'bench':
        try:
            return cmd_bench(args)
        except RecordError as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
    parser.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
