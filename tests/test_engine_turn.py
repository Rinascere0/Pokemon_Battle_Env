"""Tests of the turn flow as an explicit state machine (phases 2a and 2b of the architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_turn -v

``engine.turn.TurnFlow`` is the one place the turn flow is written.  It stops at every request
(the leads, the actions of a turn, a Pokemon for one that fainted, a switch the engine forces
inside a turn) with its position kept as data, so that a battle at a request can be copied and
both go on the same way.  These hold:

* where it stops, and what is asked there (the leads, a turn, U-turn before the foe's move is
  resolved, Roar, the Eject Button of a Pokemon that gives way to Pursuit, the other hits of a
  Triple Kick that set one off, one replacement, two, a replacement that steps on the rocks and
  faints, between two rounds when the driver wants to decide); that the answers are played in
  the order the seats gave them, and that a side with one Pokemon left is not asked to switch;
* that at every one of those stops a copy goes on exactly as the battle does: the same events,
  observations, requests and draws, and that it touches nothing of the original (a copy and the
  battle share the definitions of the data and nothing else; the copy draws from a generator
  of its own);
* how a copy is made: what is one object in the battle is one object in the copy, a container
  of every plain kind is copied and a dict is keyed by the copies of its keys, and the copies
  are of the classes of the battle; that the copy is made by the shape of the state (what a
  Pokemon, a seat, the field and the flow hold, attribute by attribute: ``engine.turn``) and
  is the copy the walk made: from one battle, at every stop, both are made and held to agree in
  every value, in what is one object in the copy and in what is shared with the battle; and that
  the shape names all the engine gives these objects, and copies once what it hands from one
  Pokemon to another;
* that the training environment hands the flow the answers in the order of the seats it asked;
* that the threaded game (``Game.mainloop``) and the flow log the same for the same teams, the same
  seed and the same actions: the game asks its players and hands the answers to the flow, and
  nothing of the turns is played in ``main/game.py``;
* that a Z move is converted once, however the action comes in;
* that answers that are not the pending request's, and looking at the battle, change nothing;
* that the engine calls nothing back for a switch: Emergency Exit is a request like the others,
  asked for where the engine is at rest (once the move is over, after the effects of the end of
  the turn, after the switch that brought the Pokemon in);
* the frames of a move that stopped inside another (a branch no game reaches); what goes on once a
  switch was made or declined (what follows the effect of a hit; the foe's move hits what came in;
  the ability is back when what follows raises);
* the shape of the code: no generator keeps the position of a battle, nothing in the flow
  sleeps or knows a thread, and what the engine reads of a player and of a game is what a
  copy carries.

The baselines of the equivalence tool hold whole games; these hold what whole games of the old
players do not show.
"""
import ast
import copy
import inspect
import os
import random
import sys
import threading
import time
from types import BuiltinFunctionType, FunctionType, MethodType, ModuleType
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import engine.turn as turn_mod                                               # noqa: E402
from ai.neural.env import BattleEnv, EnvPlayer, since                        # noqa: E402
from engine.events import EventMon, EventSeat                                             # noqa: E402
from engine.mon import add_vstate                                                        # noqa: E402
from engine.turn import IN_TURN, LEAD, REPLACE, TURN, OF_A_PLAYER                                  # noqa: E402
from lib.const import ActionType, Signal                                     # noqa: E402
from lib.functions import gen_z_move                                         # noqa: E402
import main.game as main_game                                                # noqa: E402
from main.env import Env                                                     # noqa: E402
from main.pokemon import Pokemon                                             # noqa: E402
from main.player import Player                                               # noqa: E402
from main.utils import Utils                                                 # noqa: E402
from tests.battle_steps import asking                                        # noqa: E402
from tests.test_smart_ai import quiet                                        # noqa: E402
import tools.equivalence as E                                                # noqa: E402

ENGINE_FILES = ('main/env.py', 'main/utils.py', 'main/pokemon.py', 'main/log.py', 'main/player.py',
                'engine/mon.py', 'engine/turn.py')
METHODS_OF_A_PLAYER = ('get_pivot', 'switch', 'lose', 'faint', 'use_mega', 'use_z', 'cure_all', 'get_last_alive',
                      'get_opponent_pivot')


def _sheet(species, item, ability, moves, evs='252 HP', nature='Adamant', times=6):
    """A team of six alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (
        species, item, ability, evs, nature, '\n'.join('- ' + move for move in moves))
    return '\n\n'.join(block for _ in range(times))


FODDER = _sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])
EJECT = _sheet('Magikarp', 'Eject Button', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])
BREAKER = _sheet('Haxorus', 'Leftovers', 'Mold Breaker', ['U-turn', 'Protect', 'Rest', 'Splash'],
                 evs='252 Atk / 252 Spe', nature='Jolly')
FLOATING_EJECT = _sheet('Latias', 'Eject Button', 'Levitate', ['Splash', 'Protect', 'Rest', 'Toxic'])
CHASER = _sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Pursuit', 'Splash', 'Flail', 'Bubble'])
SWEEPER = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'],
                 evs='252 HP / 252 Atk')
TURNER = _sheet('Crobat', 'Leftovers', 'Inner Focus', ['U-turn', 'Taunt', 'Roost', 'Brave Bird'])
ROARER = _sheet('Snorlax', 'Leftovers', 'Immunity', ['Roar', 'Protect', 'Rest', 'Earthquake'])
BOOMER = _sheet('Forretress', 'Leftovers', 'Sturdy', ['Explosion', 'Protect', 'Rest', 'Toxic'])
ESCAPER = _sheet('Golisopod', 'Leftovers', 'Emergency Exit', ['First Impression', 'Splash', 'Flail', 'Bubble'])
KICKER = _sheet('Hitmonlee', 'Leftovers', 'Limber', ['Triple Kick', 'Protect', 'Rest', 'Blaze Kick'],
                evs='252 Atk / 252 Spe', nature='Jolly')
EJECT_WALL = _sheet('Blissey', 'Eject Button', 'Natural Cure', ['Splash', 'Soft-Boiled', 'Toxic', 'Protect'])
Z_USER = _sheet('Magikarp', 'Normalium Z', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])
DITTO = _sheet('Ditto', 'Leftovers', 'Imposter', ['Transform', 'Tackle', 'Splash', 'Growl'])   # Imposter: transposes as it comes in
SEER = _sheet('Slowbro', 'Leftovers', 'Regenerator', ['Future Sight', 'Slack Off', 'Psychic', 'Toxic'], nature='Bold')
SCIZOR = _sheet('Scizor', 'Scizorite', 'Technician', ['Bullet Punch', 'U-turn', 'Swords Dance', 'Protect'])
KARP = _sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'], times=1)
GOLISOPOD = _sheet('Golisopod', 'Leftovers', 'Emergency Exit', ['First Impression', 'Splash', 'Flail', 'Bubble'],
                   times=1)
ONE_ESCAPER = '\n\n'.join([KARP, GOLISOPOD] + [KARP] * 4)     # a Magikarp leads, Golisopod is second
ROCKER = _sheet('Mamoswine', 'Leftovers', 'Thick Fat', ['Splash', 'Stealth Rock', 'Earthquake', 'Protect'],
                evs='252 HP / 252 Atk')
DRAGGER = _sheet('Mamoswine', 'Leftovers', 'Thick Fat', ['Dragon Tail', 'Splash', 'Protect', 'Rest'],
                 evs='252 HP / 252 Atk')
TURNING_ESCAPER = _sheet('Golisopod', 'Life Orb', 'Emergency Exit', ['U-turn', 'Splash', 'Flail', 'Bubble'])
WALL = _sheet('Blissey', 'Leftovers', 'Natural Cure', ['Splash', 'Soft-Boiled', 'Toxic', 'Protect'])
ZAPPER = _sheet('Zapdos', 'Leftovers', 'Pressure', ['Shock Wave', 'Splash', 'Growl', 'Tail Whip'], nature='Timid')
EXIT_JOB = (('AlphaPlayer', 'RandomPlayer'), (ZAPPER, ESCAPER), 1)   # Golisopod is hit below half in the first turn
ROCK_WALL = _sheet('Blissey', 'Leftovers', 'Natural Cure', ['Stealth Rock', 'Splash', 'Soft-Boiled', 'Protect'])
SWITCHER = '\n\n'.join([_sheet('Mamoswine', 'Leftovers', 'Thick Fat', ['Splash', 'Protect', 'Rest', 'Earthquake'], times=1),
                        GOLISOPOD] + [KARP] * 4)     # a Mamoswine leads, Golisopod is second
ON_THE_ROCKS = (((ROCKER, ONE_ESCAPER), 1),           # the Magikarp side gives way to Golisopod: the second switch of the turn
                ((ONE_ESCAPER, ROCKER), 0),           # the same from seat 0
                ((SWITCHER, ROCK_WALL), 0))           # the faster side gives way: the first switch of the turn


def _freeze(x):
    """The battle as data that compares: containers by what they hold, a Pokemon by (seat, place), a seat by its
    number, a generator by its state."""
    if isinstance(x, EventMon):                       # a Pokemon as an event tells of it
        return ('mon', x.player.pid, x.pkm_id)
    if isinstance(x, EventSeat):
        return ('seat', x.pid)
    if isinstance(x, dict):
        return tuple(sorted((str(key), _freeze(value)) for key, value in x.items()))
    if isinstance(x, (list, tuple)):
        return tuple(_freeze(value) for value in x)
    if isinstance(x, (set, frozenset)):
        return ('set', tuple(sorted(repr(_freeze(value)) for value in x)))
    if x is None or isinstance(x, (str, bytes, int, float, bool)):
        return x
    if isinstance(x, Pokemon):
        return ('mon', x.pid, x.pkm_id)
    if isinstance(x, Player):
        return ('seat', x.pid)
    if isinstance(x, Env):
        return ('env',)
    if isinstance(x, Utils):
        return ('utils',)
    if isinstance(x, random.Random):
        return ('random', x.getstate())
    if hasattr(x, 'add') and hasattr(x, 'loser'):
        return ('log', _freeze(vars(x)))
    state = getattr(x, '__dict__', None)
    if state is not None and 'players' in state and 'Round' in state:      # the game
        return ('game', x.Round, getattr(x, 'end', None), getattr(x, 'status', None), x.log_text)
    if callable(x):
        return ('callable', getattr(x, '__name__', repr(x)))
    slots = getattr(x, '__slots__', ())
    if slots and not state:
        return (type(x).__name__, tuple((name, _freeze(getattr(x, name))) for name in slots))
    return (type(x).__name__, _freeze(state or {}))


def _picture(flow, with_flow=True):
    """Everything the engine keeps of the battle: the field, both seats, their teams, the log, and where the flow
    and the generator are."""
    out = [_freeze(vars(flow.env)), _freeze(flow.game), _freeze(vars(flow.log)), _freeze(flow.env.rng)]
    for player in flow.players:
        out.append(_freeze(dict((name, vars(player)[name]) for name in OF_A_PLAYER if name in vars(player))))
    for player in flow.players:
        out.extend(_freeze(vars(pkm)) for pkm in player.pkms)
    if with_flow:
        out.append(_freeze(dict((name, value) for name, value in vars(flow).items()
                                if name not in ('game', 'env', 'log', 'utils', 'players'))))
    return tuple(out)


class Plan(object):
    """What the two seats do, by name: at a turn the next move of the seat's list (``'switch'``: it gives way), at
    any other request the first living place of the bench."""

    def __init__(self, moves):
        self.moves = copy.deepcopy(moves)

    def action(self, flow, pid):
        player = flow.players[pid]
        if flow.pending.kind == TURN:
            names = self.moves.get(pid) or []
            pivot = player.get_pivot()
            name = names.pop(0) if names else next(
                move for i, move in enumerate(pivot.moves) if pivot.move_mask[i])
            if name == 'switch':
                action = {'type': ActionType.Switch, 'item': self._place(player)}
                assert player.check_valid_switch(action, common_action=True), action
                return action
            action = {'type': ActionType.Common, 'item': pivot.moves.index(name)}
            assert player.check_valid_action(action), (name, pivot.moves, pivot.move_mask)
            return action
        action = {'type': ActionType.Switch, 'item': self._place(player)}
        assert player.check_valid_switch(action), action
        return action

    @staticmethod
    def _place(player):
        return next(i for i, alive in enumerate(player.alive) if alive and i != player.pivot)


class _Showy(Plan):
    """``Plan`` whose seat 0 makes its first action a Mega Evolution or a Z move (``kind``, as a player hands it
    in: one a battle is the rule), then does as the ``Plan`` says."""

    def __init__(self, moves, kind=ActionType.Common):
        Plan.__init__(self, moves)
        self.kind, self.showy = kind, kind != ActionType.Common

    def action(self, flow, pid):
        action = Plan.action(self, flow, pid)                        # validated: its move is the move table's dict
        if pid == 0 and self.showy and action['type'] == ActionType.Common:
            self.showy = False
            player = flow.players[0]
            action = {'type': self.kind, 'item': player.get_pivot().move_infos.index(action['item'])}
            assert player.check_valid_action(action), action         # as a player hands it in: the move itself
        return action


class Steady(random.Random):
    """A generator of the battle that rolls in the middle every time, seeded: a battle it drives is the same
    from run to run.  Every move lands and none lands a critical hit (the engine asks ``choices`` for both, "yes"
    first), the damage roll is the middle one, no secondary effect follows.  ``t`` is how sure: the answer is yes
    while the weight of "yes" reaches ``t`` of the whole.  What is left to the seed is the order of the sides in
    a tie of speed."""

    def __init__(self, t=0.9, seed=3):
        random.Random.__init__(self, seed)
        self.t = t

    def uniform(self, a, b):
        return a + (b - a) * self.t

    def choices(self, population, weights):
        up, whole = 0.0, self.t * sum(weights)
        for item, weight in zip(population, weights):
            up += weight
            if up >= whole:
                return [item]
        return [population[-1]]


def _battle(sheet_a, sheet_b, seed=1):
    """A battle of two outside agents (nothing is asked of the seats), waiting for the leads.  The flow is
    the kernel's own: it goes from one request to the next by itself."""
    env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((sheet_a, sheet_b), seed)
    env.flow.stop_between_rounds = False
    return env


def _submit(flow, plan):
    """Answer the pending request as the plan says."""
    flow.submit(dict((pid, plan.action(flow, pid)) for pid in flow.pending.seats))


class Tape(object):
    """The events of a flow, read stop by stop (each exactly once)."""

    def __init__(self, flow):
        self.flow, self.all = flow, []
        self.cursor = (len(flow.log.turns), len(flow.log.turn))   # from now on

    def read(self):
        """The events logged since the stop before, as ``(actor, event, target, val, type)`` with the engine's
        objects frozen."""
        events, self.cursor = since(self.flow.log, self.cursor)
        frozen = [(None if actor is None else _freeze(actor), event,
                   None if target is None else _freeze(target), _freeze(val), type_) for actor, event, target, val, type_ in events]
        self.all.extend(frozen)
        return frozen


def _walk(flow, plan, limit=60):
    """Play on to the end of the battle (or ``limit`` stops).  One record per stop: the request, the events since
    the stop before, what both seats see, everything the engine keeps, where the generator is."""
    cursor, out = (0, 0), []
    while (flow.pending is not None or not flow.done) and len(out) < limit:
        if flow.pending is None:
            flow.next_round()                                          # the flow stopped between two rounds
        request = flow.pending
        events, cursor = since(flow.log, cursor)
        out.append(((request.kind, request.seats), _freeze(events), _freeze(flow.game.get_state(0)),
                    _freeze(flow.game.get_state(1)), _picture(flow)))
        _submit(flow, plan)
    events, cursor = since(flow.log, cursor)
    out.append(((None, None), _freeze(events), _freeze(flow.game.get_state(0)), _freeze(flow.game.get_state(1)),
                _picture(flow)))
    return out


def _reach(flow, plan, kind, n=0):
    """Answer the requests of the flow with the plan until it waits for the ``(n + 1)``-th request of kind ``kind``.
    Returns the kinds met, the one waited for last.  A flow that never waits for it fails the test where it stands
    (``tests.battle_steps.asking``): no loop turns until the runner's time limit."""
    kinds = []
    for _ in asking(flow):
        if flow.pending.kind == kind and kinds.count(kind) >= n:
            break
        kinds.append(flow.pending.kind)
        _submit(flow, plan)
    kinds.append(flow.pending.kind)
    return kinds


def _play(flow, plan, limit):
    """Answer ``limit`` requests with the plan, whatever the log is."""
    while flow.pending is not None and limit > 0:
        _submit(flow, plan)
        limit -= 1


def _same_from(flow, moves):
    """The rest of the battle from where ``flow`` waits, played twice: by the flow and by a copy made now."""
    other = flow.clone()
    return _walk(flow, Plan(moves)), _walk(other, Plan(moves))


WALK_OF = ('the request', 'the events', 'what seat 0 sees', 'what seat 1 sees', 'what the engine keeps')


def _apart(mine, its):
    """``(place, here, there)``: the first place two frozen records differ and what each has there.  ``place``
    is the way there, an index at each level ([] when the records are not both sequences).  ``here`` and
    ``there`` are None when the records are the same; ``'<nothing>'`` when one of them ends where the other
    goes on."""
    place = []
    while isinstance(mine, (tuple, list)) and isinstance(its, (tuple, list)):
        first = next((i for i, (x, y) in enumerate(zip(mine, its)) if x != y), None)
        if first is None:                                # the same as far as both go
            if len(mine) == len(its):
                return place, None, None
            first = min(len(mine), len(its))
            place.append(first)
            if len(mine) < len(its):
                return place, '<nothing>', its[first]
            return place, mine[first], '<nothing>'
        place.append(first)
        mine, its = mine[first], its[first]
    return place, mine, its


def assert_same_walks(test, mine, its):
    """Two walks of one battle are the same, stop by stop.
    Not ``assertEqual``: two walks that differ are long sequences of nested tuples, and the diff it makes to
    say so takes minutes (a copy that is broken looks like a test that never ends).  This says the stop, what
    is kept there, and the first line that differs."""
    if mine == its:
        return
    stop = next((i for i, (here, there) in enumerate(zip(mine, its)) if here != there), None)
    if stop is None:
        test.fail('the walks have %d and %d stops, the same as far as both go' % (len(mine), len(its)))
    here, there = mine[stop], its[stop]
    for what, a, b in zip(WALK_OF, here, there):
        if a == b:
            continue
        place, x, y = _apart(a, b)
        where = ''.join('[%d]' % i for i in place)
        if x == '<nothing>' or y == '<nothing>':
            test.fail('the walks part at stop %d (%r), in %s at %s: one ends there, the other goes on with %.900s'
                      % (stop, here[0], what, where, repr(y if x == '<nothing>' else x)))
        if x is None:
            test.fail('the walks part at stop %d (%r), in %s: %.900s versus %.900s'
                      % (stop, here[0], what, repr(a), repr(b)))
        test.fail('the walks part at stop %d (%r), in %s at %s: %.900s versus %.900s'
                  % (stop, here[0], what, where, repr(x), repr(y)))


def walking_clone(flow):
    """The copy of ``flow`` as ``TurnFlow.clone`` made it before the copy was made by the shape of the state
    (``6ae5377``): every value of the battle walked (``engine.turn._copy_data``), the attributes of the teams and
    of the seats among them.  It is what the copy by shape is held against."""
    memo = {}
    rng = turn_mod._copy_of(flow.env.rng)
    memo[id(flow.env.rng)] = rng
    mons = []
    for player in flow.players:
        for pkm in player.pkms:
            for definition in [pkm.sp, pkm.base_attr] + list(pkm.move_infos):
                memo.setdefault(id(definition), definition)
            mons.append((pkm, turn_mod._blank(pkm, type(pkm), memo)))
    env = copy.deepcopy(flow.env, memo)
    env.rng = rng
    memo[id(flow.env)] = env
    game = turn_mod._Shell()
    memo[id(flow.game)] = game
    players = [turn_mod._blank(player, turn_mod._Seat, memo) for player in flow.players]
    log = turn_mod._blank(flow.log, type(flow.log), memo)
    for pkm, mine in mons:
        mine.__dict__ = turn_mod._copy_data(vars(pkm), memo)
    for old, new in zip(flow.players, players):
        state = vars(old)
        for name in OF_A_PLAYER:
            if name in state:
                setattr(new, name, turn_mod._copy_data(state[name], memo))
    kept = vars(flow.log)
    log.__dict__ = dict((name, turn_mod._copy_data(value, memo)) for name, value in kept.items()
                        if name not in turn_mod.KEPT_BY_A_LOG)
    for name in turn_mod.KEPT_BY_A_LOG:
        if name in kept:
            setattr(log, name, list(kept[name]))
    for name, value in list(vars(log).items()):
        if callable(value) and callable(getattr(type(log), name, None)):
            delattr(log, name)
    utils = type(flow.utils)(log)
    memo[id(flow.utils)] = utils
    game.players, game.env, game.log, game.utils = players, env, log, utils
    game.Round = flow.game.Round
    game.end = getattr(flow.game, 'end', False)
    game.status = getattr(flow.game, 'status', 0)
    game.log_text = getattr(flow.game, 'log_text', '')
    new = object.__new__(type(flow))
    new.__dict__ = turn_mod._copy_data(flow.__dict__, memo)
    return new


def _mirror(flow):
    """Where a battle and each of its copies are looked at from, in one order: the flow and what it holds, the
    field and what it holds, the game as far as the engine and the log touch it, the log and what it holds, the
    rule functions, the generator, each seat as far as the engine reads it, and each Pokemon with what it holds."""
    game = flow.game
    return (flow, vars(flow), flow.env, vars(flow.env), game,
            (getattr(game, 'Round', None), getattr(game, 'end', False), getattr(game, 'status', 0),
             getattr(game, 'log_text', ''), game.players, game.env, game.log, game.utils),
            flow.log, vars(flow.log), flow.utils, flow.env.rng,
            tuple((player, tuple((name, vars(player)[name]) for name in OF_A_PLAYER if name in vars(player)))
                  for player in flow.players),
            tuple((pkm, vars(pkm)) for player in flow.players for pkm in player.pkms))


class _Look(object):
    """What ``_mirror`` gives of a battle or of a copy, as one nested tuple: a value as it is; a function, a
    method or a class as what it is; and a container or an object as ``(its class, its number, what it holds)``,
    the numbers given in the order they are met.  Two looks are equal when every value is the same and what is
    one object in the one is one object in the other.  Looked into: the containers, a Pokemon, a generator and an
    object of slots; the rest is met as it is (the battle's own parts are named by ``_mirror``, and a copy
    mirrors nothing else of a ``Game`` or of a player).  ``shared``: the numbers of the objects that are the
    battle's own, told by their addresses; the battle is kept alive (``kept``) while its copies are looked at."""

    def __init__(self, battle=None):
        self.battle = None if battle is None else set(map(id, battle))
        self.numbers, self.kept, self.shared = {}, [], set()

    def look(self, x):
        kind = type(x)
        if isinstance(x, (str, bytes, int, float, bool, complex)) or x is None:
            return x
        if isinstance(x, (FunctionType, BuiltinFunctionType, MethodType, type, ModuleType)):
            return ('as it is', kind.__name__, getattr(x, '__qualname__', None) or x.__name__)
        number = self.numbers.get(id(x))
        if number is not None:
            return ('again', number)
        number = len(self.numbers)
        self.numbers[id(x)] = number
        self.kept.append(x)
        if self.battle is not None and id(x) in self.battle:
            self.shared.add(number)
        if isinstance(x, random.Random):
            inside = (x.getstate(), tuple(self.look(value) for value in vars(x).values()))
        elif isinstance(x, (list, tuple)):
            inside = tuple(self.look(value) for value in x)
        elif isinstance(x, dict):
            inside = tuple((self.look(key), self.look(value)) for key, value in x.items())
        elif isinstance(x, (set, frozenset)):
            inside = tuple(sorted(repr(self.look(value)) for value in x))
        elif isinstance(x, Pokemon):
            inside = self.look(vars(x))
        elif getattr(x, '__slots__', ()):
            inside = tuple((name, self.look(getattr(x, name))) for name in x.__slots__)
        else:
            inside = None
        return (kind.__name__, number, inside)


MIRROR_GOES_BY = ('the flow', 'what the flow holds', 'the field', 'what the field holds', 'the game',
                  'what the game holds', 'the log', 'what the log holds', 'the rule functions', 'the generator',
                  'the seats', 'the teams')


def assert_copied_whole(test, flow):
    """What the copy by shape takes for granted of the battle, checked at this stop: the containers it copies by
    their own ``copy`` hold nothing but values (and, in the moves of a team, the move table's dicts) -- anything
    else in one of them would be one object on the copy and on the battle.  ``future`` is left out: it is walked
    as soon as it holds anything."""
    atoms = turn_mod._ATOMS
    holders = [(name, state[name]) for player in flow.players for pkm in player.pkms for state in (vars(pkm),)
               for name in turn_mod.MON_ONCE + turn_mod.MON_OWN if name != 'future']
    holders += [(name, vars(player)[name]) for player in flow.players for name in turn_mod.SEAT_OWN if name in vars(player)]
    holders += [('a side condition', side) for side in flow.env.side_condition] + [('the pseudo weather', flow.env.pseudo_weather)]
    for name, container in holders:
        for value in (container.values() if isinstance(container, dict) else container):
            if type(value) not in atoms and not (name == 'move_infos' and type(value) is dict):
                test.fail('%s holds %r: copied by its own copy, it would be one object on the copy and on the battle'
                          % (name, value))


def assert_seated(test, flow):
    """What the copy by shape takes for granted of a Pokemon, checked at this stop: it holds nothing of the
    battle (no seat, no log, no field, no game: stage 2g), and where it sits is two values that are true -- the
    seat whose team it is in, and the place it has in it."""
    for pid, player in enumerate(flow.players):
        for place, pkm in enumerate(player.pkms):
            test.assertEqual((pkm.pid, pkm.pkm_id), (pid, place), (pkm.name, pkm.pid, pkm.pkm_id))
            test.assertFalse({'player', 'log', 'env', 'game'} & set(vars(pkm)), (pkm.name, sorted(vars(pkm))))


def assert_same_copy(test, flow):
    """The copy ``TurnFlow.clone`` makes of ``flow`` is the copy the walk made (``walking_clone``): looked at
    from ``_mirror``, the same in every value, in what is one object in the copy and in what is shared with the
    battle.  Returns the copy ``clone`` made.  (Not through ``_picture``: it names a dict's keys by ``str``, and
    a copy has other addresses than its battle.)"""
    assert_copied_whole(test, flow)
    assert_seated(test, flow)
    battle = _Look()
    battle.look(_mirror(flow))
    by_shape, walked = flow.clone(), walking_clone(flow)
    mine, its = _Look(battle.kept), _Look(battle.kept)      # the battle's objects, alive all the while
    here, there = mine.look(_mirror(by_shape)), its.look(_mirror(walked))
    if here != there:
        place, x, y = _apart(here, there)
        test.fail('the copy by shape and the walking copy part at %s (%s): %.900s versus %.900s'
                  % (''.join('[%d]' % i for i in place), MIRROR_GOES_BY[place[0]], repr(x), repr(y)))
    test.assertEqual(mine.shared, its.shared, 'what the copy shares with the battle')
    test.assertGreaterEqual(len(mine.shared), 4, 'the dex\'s and the move table\'s are shared with the copy')
    return by_shape


class WhereItStops(unittest.TestCase):

    @quiet
    def test_it_waits_for_the_leads_and_then_for_the_first_turn(self):
        flow = _battle(FODDER, FODDER).flow
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.pending.id, flow.game.Round), (LEAD, (0, 1), 1, 0))
        _submit(flow, Plan({}))
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.pending.id, flow.game.Round), (TURN, (0, 1), 2, 1))
        self.assertEqual([player.pivot for player in flow.players], [0, 0])

    @quiet
    def test_the_answers_are_taken_in_the_order_the_seats_gave_them(self):
        """The order is the driver's to say (the threaded game takes the actions as they arrive): the
        seats come in, and are played, in the order of the answers."""
        flow = _battle(FODDER, FODDER).flow
        tape = Tape(flow)
        lead = {'type': ActionType.Switch, 'item': 0}
        flow.submit({1: lead, 0: lead})                                 # seat 1 answered first
        self.assertEqual([actor for actor, event, _, _, _ in tape.read() if event == 'switch'],
                         [('seat', 1), ('seat', 0)])
        tape = Tape(flow)
        acts = {}
        for pid, slot in ((1, 1), (0, 0)):                             # seat 1 answered first
            acts[pid] = {'type': ActionType.Common, 'item': slot}
            assert flow.players[pid].check_valid_action(acts[pid])
        flow.submit(acts)
        self.assertEqual(sorted((actor, val) for actor, event, _, val, _ in tape.read() if event == 'use'),
                         [(('mon', 0, 0), 'Splash'), (('mon', 1, 0), 'Tackle')])   # each seat's own move, whatever the order

    @quiet
    def test_the_env_hands_the_flow_the_answers_in_the_order_of_the_seats(self):
        """``BattleEnv.step`` takes the actions in any order and hands them to the flow in the order of the seats
        it asked, as the loop of the env did: of two Pokemon of one speed, which one moves first depends on it."""
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((FODDER, FODDER), 1)
        env.step({0: 12, 1: 12})                                      # the first of each team leads
        tape = Tape(env.flow)
        env.step({1: 0, 0: 1})                                        # seat 1's answer is handed in first
        mine = [row[:2] for row in tape.read() if row[1] == 'use']
        direct = _battle(FODDER, FODDER, 1).flow                      # the flow asked itself: seat 0, then seat 1
        _reach(direct, Plan({}), TURN)
        tape = Tape(direct)
        _submit(direct, Plan({0: ['Tackle'], 1: ['Splash']}))
        theirs = [row[:2] for row in tape.read() if row[1] == 'use']
        self.assertEqual(mine, theirs)
        self.assertEqual(sorted(theirs), [(('mon', 0, 0), 'use'), (('mon', 1, 0), 'use')])

    @quiet
    def test_u_turn_stops_the_turn_before_the_foe_moves(self):
        flow = _battle(TURNER, FODDER).flow
        tape, plan = Tape(flow), Plan({0: ['U-turn'], 1: ['Splash']})
        self.assertEqual(_reach(flow, plan, IN_TURN), [LEAD, TURN, IN_TURN])
        self.assertEqual(flow.pending.seats, (0,))
        self.assertEqual(flow.players[0].pivot, 0)                       # still on the field: the switch is not made
        names = [event for _, event, _, _, _ in tape.read()]
        self.assertIn('use', names)
        self.assertIn('lost', names)                                   # the foe took the hit ...
        self.assertEqual([actor for actor, event, _, _, _ in tape.all if event == 'use'], [('mon', 0, 0)])   # ... and has not moved
        flow.submit({0: {'type': ActionType.Switch, 'item': 1}})
        names = [(actor, event) for actor, event, _, _, _ in tape.read()]
        sent = names.index((('seat', 0), 'switch'))
        self.assertLess(sent, names.index((('mon', 1, 0), 'use')))      # the foe's move is resolved after the switch
        self.assertEqual([(actor, event) for actor, event in names if event in ('withdraw', 'switch')],
                         [(('seat', 0), 'withdraw'), (('seat', 0), 'switch')])

    @quiet
    def test_the_foe_s_move_after_a_u_turn_hits_what_came_in(self):
        """The user gives way, then the foe's move of the turn is resolved: at the Pokemon that came in, not
        at the one that left."""
        flow = _battle(TURNER, FODDER).flow
        self.assertEqual(_reach(flow, Plan({0: ['U-turn'], 1: ['Tackle']}), IN_TURN), [LEAD, TURN, IN_TURN])
        tape = Tape(flow)
        flow.submit({0: {'type': ActionType.Switch, 'item': 1}})
        names = [(actor, event) for actor, event, _, _, _ in tape.read()]
        self.assertEqual(names[0], (('seat', 0), 'withdraw'))
        self.assertLess(names.index((('seat', 0), 'switch')), names.index((('mon', 1, 0), 'use')))
        self.assertEqual([actor for actor, event in names if event == 'lost'], [('mon', 0, 1)])

    @quiet
    def test_roar_stops_the_turn_after_its_effect(self):
        flow = _battle(ROARER, FODDER).flow
        self.assertEqual(_reach(flow, Plan({0: ['Roar'], 1: ['Splash']}), IN_TURN), [LEAD, TURN, IN_TURN])
        self.assertEqual(flow.pending.seats, (1,))
        self.assertEqual(flow.players[1].pivot, 0)

    @quiet
    def test_what_follows_the_effect_of_a_hit_runs_once_its_switch_was_made(self):
        """Roar forces the target out; what follows the effect of the hit runs then, as the engine always
        played it: the Pokemon that was forced out is looked at for its item, though it sits on the bench, and
        its Eject Button is used, so its side gives way again at once (``docs/PENDING_ISSUES.md``, 105)."""
        flow = _battle(ROARER, EJECT).flow
        self.assertEqual(_reach(flow, Plan({0: ['Roar'], 1: ['Splash']}), IN_TURN), [LEAD, TURN, IN_TURN])
        forced = flow.players[1].pkms[0]
        flow.submit({1: {'type': ActionType.Switch, 'item': 1}})
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.pending.id), (IN_TURN, (1,), 4))
        self.assertEqual(flow.players[1].pivot, 1)                   # the first switch was made ...
        self.assertIsNone(forced.item)                                # ... and the button of the one on the bench was used

    @quiet
    def test_the_ability_is_put_back_when_what_follows_a_declined_switch_raises(self):
        """A Mold Breaker user's damaging move stopped for the Eject Button of the target, whose ability is
        still switched off: the target is on the field until the switch is made, and a switch that is made
        puts the ability back by itself.  The switch is declined here and what goes on then raises: the
        ability is back all the same, and the error reaches the driver."""
        flow = _battle(BREAKER, FLOATING_EJECT).flow
        self.assertEqual(_reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN), [LEAD, TURN, IN_TURN])
        foe = flow.players[1].get_pivot()
        self.assertIsNone(foe.ability)                                # Levitate is off while the move is on

        def raise_(user, target, move, *args):
            raise RuntimeError('the engine went wrong once the switch was declined')
        flow.utils.move_hits = raise_
        with self.assertRaises(RuntimeError):
            flow.served()                                              # nobody switched: the move goes on where it stopped
        self.assertEqual(foe.ability, 'Levitate')
        self.assertEqual(flow.players[1].pivot, 0)

    @quiet
    def test_the_eject_button_of_a_pokemon_that_gives_way_to_pursuit_stops_the_turn(self):
        flow = _battle(CHASER, EJECT).flow
        self.assertEqual(_reach(flow, Plan({0: ['Pursuit'], 1: ['switch']}), IN_TURN), [LEAD, TURN, IN_TURN])
        self.assertEqual(flow.pending.seats, (1,))
        self.assertEqual(flow.players[1].pkms[0].item, None)           # the button was used first

    @quiet
    def test_the_engine_logs_the_round_when_it_opens_one(self):
        flow = _battle(FODDER, FODDER).flow
        tape = Tape(flow)
        _submit(flow, Plan({}))                                          # the leads
        self.assertEqual(tape.read()[-1:], [(None, 'round', None, 1, 0)])
        self.assertEqual(flow.pending.kind, TURN)
        _submit(flow, Plan({}))                                          # the turn
        self.assertEqual(tape.read()[-1:], [(None, 'round', None, 2, 0)])
        self.assertEqual((flow.pending.kind, flow.game.Round), (TURN, 2))

    @quiet
    def test_the_other_hits_of_a_triple_kick_follow_the_eject_button(self):
        """A move of three hits whose first one sets off the target's Eject Button: the target gives way, and
        the other two hits are still played (at the Pokemon that left, as the engine always played it)."""
        flow = _battle(KICKER, EJECT_WALL).flow
        flow.env.rng = Steady(0.5)                                      # every hit lands, none critically
        self.assertEqual(_reach(flow, Plan({0: ['Triple Kick'], 1: ['Splash']}), IN_TURN), [LEAD, TURN, IN_TURN])
        tape = Tape(flow)
        tape.cursor = (len(flow.log.turns), 0)                          # the whole turn so far
        self.assertEqual([event for actor, event, _, _, _ in tape.read() if actor == ('mon', 1, 0) and event == 'lost'],
                         ['lost'])
        _submit(flow, Plan({}))
        taken = [event for actor, event, _, _, _ in tape.read() if actor == ('mon', 1, 0) and event == 'lost']
        self.assertEqual(taken, ['lost', 'lost'])
        self.assertEqual(flow.players[1].pkms[0].item, None)
        self.assertEqual(flow.pending.kind, TURN)

    @quiet
    def test_one_side_and_then_two_sides_have_to_send_in_another_pokemon(self):
        one = _battle(SWEEPER, FODDER).flow
        self.assertEqual(_reach(one, Plan({0: ['Earthquake'], 1: ['Splash']}), REPLACE), [LEAD, TURN, REPLACE])
        self.assertEqual(one.pending.seats, (1,))
        two = _battle(BOOMER, FODDER).flow
        self.assertEqual(_reach(two, Plan({0: ['Explosion'], 1: ['Splash']}), REPLACE), [LEAD, TURN, REPLACE])
        self.assertEqual(two.pending.seats, (0, 1))

    @quiet
    def test_a_replacement_that_faints_on_the_rocks_is_asked_for_again(self):
        flow = _battle(SWEEPER, FODDER).flow
        flow.players[1].pkms[1].HP = 1                                 # the first of the bench: one hit point left
        plan, tape = Plan({0: ['Stealth Rock', 'Earthquake'], 1: ['Splash']}), None
        self.assertEqual(_reach(flow, plan, REPLACE), [LEAD, TURN, TURN, REPLACE])
        first, tape = flow.pending, Tape(flow)
        _submit(flow, plan)                                            # the Magikarp with one hit point comes in
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.pending.id), (REPLACE, (1,), first.id + 1))
        happened = [(actor, event) for actor, event, _, _, _ in tape.read()]
        self.assertEqual([pair for pair in happened if pair[0] in (('seat', 1), ('mon', 1, 1))][:4],
                         [(('seat', 1), 'switch'), (('mon', 1, 1), '+stealthrock'), (('mon', 1, 1), 'lost'),
                          (('mon', 1, 1), 'faint')])
        self.assertEqual(flow.players[1].alive[1], 0)
        _submit(flow, plan)                                            # the next one stays
        self.assertEqual((flow.pending.kind, flow.players[1].pivot, flow.game.Round), (TURN, 2, 3))

    @quiet
    def test_between_two_rounds_when_the_driver_wants_to_decide(self):
        flow = _battle(TURNER, FODDER).flow
        self.assertEqual(_reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN), [LEAD, TURN, IN_TURN])
        flow.stop_between_rounds = True
        flow.submit({0: {'type': ActionType.Switch, 'item': 1}})
        self.assertEqual((flow.pending, flow.done, flow.round), (None, False, 2))     # a round is over, nobody is asked
        self.assertEqual([player.pivot for player in flow.players], [1, 0])
        flow.next_round()
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.pending.id), (TURN, (0, 1), 4))

    @quiet
    def test_a_side_with_one_pokemon_left_is_not_asked_to_switch(self):
        flow = _battle(TURNER, FODDER).flow
        for pkm in flow.players[0].pkms[1:]:
            pkm.alive = False
        flow.players[0].alive = [1, 0, 0, 0, 0, 0]
        self.assertEqual(_reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), TURN, n=1), [LEAD, TURN, TURN])


class ACopyGoesOnTheSameWay(unittest.TestCase):
    """At every kind of stop a copy goes on as the battle does: events, observations, requests, draws."""

    @quiet
    def test_at_the_leads(self):
        mine, its = _same_from(_battle(FODDER, FODDER).flow, {0: ['Tackle', 'Bubble'], 1: ['Splash', 'Tackle']})
        assert_same_walks(self, mine, its)
        self.assertGreater(len(mine), 20)

    @quiet
    def test_in_an_ordinary_turn(self):
        flow = _battle(SWEEPER, FODDER).flow
        _reach(flow, Plan({}), TURN)
        assert_same_walks(self, *_same_from(flow, {0: ['Ice Shard', 'Superpower'], 1: ['Splash', 'Tackle']}))

    @quiet
    def test_in_the_middle_of_a_turn_u_turn(self):
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        mine, its = _same_from(flow, {0: ['Brave Bird', 'Taunt'], 1: ['Splash', 'Tackle']})
        assert_same_walks(self, mine, its)
        self.assertEqual([request for request, *_ in mine[:2]], [(IN_TURN, (0,)), (TURN, (0, 1))])

    @quiet
    def test_in_the_middle_of_a_turn_roar_and_the_eject_button(self):
        flow = _battle(ROARER, FODDER).flow
        _reach(flow, Plan({0: ['Roar'], 1: ['Splash']}), IN_TURN)
        assert_same_walks(self, *_same_from(flow, {0: ['Protect', 'Earthquake'], 1: ['Splash', 'Tackle']}))
        flow = _battle(CHASER, EJECT).flow
        _reach(flow, Plan({0: ['Pursuit'], 1: ['switch']}), IN_TURN)
        assert_same_walks(self, *_same_from(flow, {0: ['Pursuit'], 1: ['switch', 'Splash']}))

    @quiet
    def test_at_one_replacement_and_at_two(self):
        flow = _battle(SWEEPER, FODDER).flow
        _reach(flow, Plan({0: ['Earthquake'], 1: ['Splash']}), REPLACE)
        mine, its = _same_from(flow, {0: ['Ice Shard', 'Superpower'], 1: ['Splash', 'Tackle']})
        assert_same_walks(self, mine, its)
        self.assertEqual([request for request, *_ in mine[:2]], [(REPLACE, (1,)), (TURN, (0, 1))])
        flow = _battle(BOOMER, FODDER).flow
        _reach(flow, Plan({0: ['Explosion'], 1: ['Splash']}), REPLACE)
        assert_same_walks(self, *_same_from(flow, {0: ['Protect', 'Toxic'], 1: ['Splash', 'Tackle']}))

    @quiet
    def test_at_a_replacement_that_faints_on_the_rocks(self):
        flow = _battle(SWEEPER, FODDER).flow
        flow.players[1].pkms[1].HP = 1
        _reach(flow, Plan({0: ['Stealth Rock', 'Earthquake'], 1: ['Splash']}), REPLACE)
        mine, its = _same_from(flow, {0: ['Ice Shard'], 1: ['Splash']})
        assert_same_walks(self, mine, its)
        self.assertEqual([request for request, *_ in mine[:3]], [(REPLACE, (1,)), (REPLACE, (1,)), (TURN, (0, 1))])

    @quiet
    def test_between_two_rounds(self):
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        flow.stop_between_rounds = True
        flow.submit({0: {'type': ActionType.Switch, 'item': 1}})
        mine, its = _same_from(flow, {0: ['Brave Bird'], 1: ['Splash']})
        assert_same_walks(self, mine, its)
        self.assertGreater(len(mine), 20)
        self.assertEqual(mine[0][0], (TURN, (0, 1)))                  # the copy opens the next round like the battle

    @quiet
    def test_a_battle_env_decides_between_the_rounds_on_its_flow(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((TURNER, FODDER), 1)
        self.assertTrue(env.flow.stop_between_rounds)                # the round limit and an end from outside are the env's
        env.step({0: 12, 1: 12})                                      # the first of each team leads
        env.step({0: 0, 1: 0})                                        # U-turn, answered with the first of the bench
        self.assertEqual((env.flow.pending.kind, env.flow.pending.seats, env.flow.pending.id, env.kind, env.to_act,
                          env.round, [player.pivot for player in env.players]), (TURN, (0, 1), 4, TURN, (0, 1), 2, [1, 0]))

    @quiet
    def test_a_copy_at_the_request_of_emergency_exit_goes_on_the_same_way(self):
        """The flow stopped for the switch Emergency Exit asks for: a copy made there is asked the same and
        goes on the same.  (It used to be a call back from inside the move, which a copy answered with the
        first of the bench.)"""
        flow = _battle(SWEEPER, ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        flow.players[1].get_pivot().HP = flow.players[1].get_pivot().maxHP // 2 + 1
        mine, its = _same_from(flow, {0: ['Earthquake', 'Ice Shard'], 1: ['Splash', 'Flail']})
        assert_same_walks(self, mine, its)
        self.assertEqual(mine[1][0], (IN_TURN, (1,)))                # the move over, the flow asks for the switch
        happened = [(line[0], line[1]) for line in mine[1][1]]        # the events of the turn, up to that request
        self.assertIn((('mon', 1, 0), 'lost'), happened)
        self.assertEqual([line for line in happened if line[1] in ('Emergency Exit', 'withdraw')], [(('mon', 1, 0), 'Emergency Exit')])
        after = [(line[0], line[1]) for line in mine[2][1] if line[1] in ('withdraw', 'switch')]
        self.assertEqual(after, [(('seat', 1), 'withdraw'), (('seat', 1), 'switch')])   # Golisopod gave way


class ACopyTouchesNothing(unittest.TestCase):

    def _mutable(self, flow, stop):
        """Ids of the lists, dicts and sets of the battle, not looking into the definitions of the data.

        What a seat holds of a player is walked one value at a time: a dict made here to hold them
        would be counted among the battle's, and its address is free again when this returns, so
        the walk of the copy could be handed it and the two would seem to share something."""
        seen, out, stack = set(), set(), [vars(flow.env), vars(flow.log), flow.pending, flow._switch, flow._turn,
                                         flow._to_switch]
        for player in flow.players:
            stack.extend(vars(player)[name] for name in OF_A_PLAYER if name in vars(player))
        for player in flow.players:
            stack.extend(vars(pkm) for pkm in player.pkms)
        while stack:
            item = stack.pop()
            if id(item) in seen or isinstance(item, (str, bytes, int, float, bool, type(None))):
                continue
            if id(item) in stop:
                continue
            seen.add(id(item))
            if isinstance(item, dict):
                out.add(id(item))
                stack.extend(item.values())
            elif isinstance(item, (list, set, frozenset)):
                out.add(id(item))
                stack.extend(item)
            elif isinstance(item, tuple):
                stack.extend(item)
            elif isinstance(item, (Env, Player, Pokemon, random.Random)) or callable(item) or inspect.ismodule(item):
                continue
            elif getattr(item, '__slots__', ()):
                stack.extend(getattr(item, name) for name in item.__slots__)
            elif hasattr(item, '__dict__'):
                stack.append(vars(item))
        return out

    @staticmethod
    def _definitions(flow):
        out = set()
        for player in flow.players:
            for pkm in player.pkms:
                out.update(id(definition) for definition in [pkm.sp, pkm.base_attr] + list(pkm.move_infos))
        return out

    @quiet
    def test_a_copy_that_went_its_own_way_moved_nothing_of_the_battle(self):
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        _submit(flow, Plan({}))                                        # the turn goes on; the next round opens
        _reach(flow, Plan({0: ['switch'], 1: ['Splash']}), TURN)      # a Pokemon that left the field once
        moves = {0: ['Brave Bird', 'Taunt'], 1: ['Tackle', 'Splash']}
        before, twin = _picture(flow), flow.clone()
        other = flow.clone()
        _walk(other, Plan(moves), limit=40)
        self.assertEqual(_picture(flow), before)                       # not the teams, not the log, not the generator
        assert_same_walks(self, _walk(flow, Plan(moves)), _walk(twin, Plan(moves)))   # and it goes on as it would have

    @quiet
    def test_a_copy_shares_the_definitions_of_the_data_and_nothing_else(self):
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        _submit(flow, Plan({}))
        _reach(flow, Plan({0: ['switch'], 1: ['Splash']}), TURN)
        other = flow.clone()
        over = [id(turn) for turn in flow.log.turns]            # what the log keeps of the turns that are over:
        definitions = self._definitions(flow) | set(over)        # events are data, and a copy shares them
        self.assertTrue(len(over) >= 2 and all(a is b for a, b in zip(flow.log.turns, other.log.turns)))
        shared = self._mutable(flow, definitions) & self._mutable(other, definitions)
        self.assertEqual(shared, set())
        for player in flow.players:                                    # what is shared is the dex's and the move table's
            for pkm in player.pkms:
                self.assertIn(id(pkm.sp), definitions)
                self.assertIn(id(pkm.base_attr), definitions)

    @quiet
    def test_the_copy_has_a_generator_of_its_own(self):
        flow = _battle(FODDER, FODDER).flow
        other = flow.clone()
        self.assertIsNot(other.env.rng, flow.env.rng)
        self.assertEqual(other.env.rng.getstate(), flow.env.rng.getstate())
        _walk(other, Plan({}), limit=30)
        self.assertEqual(flow.env.rng.getstate(), _battle(FODDER, FODDER).flow.env.rng.getstate())

    @quiet
    def test_a_battle_that_draws_from_the_modules_random_gets_a_copy_with_one_of_its_own(self):
        import ai.arena as arena
        from lib.read_team import parse_team_sheet
        from main.player import RandomPlayer
        game = arena.SyncGame([RandomPlayer(), RandomPlayer()])
        for player, text in zip(game.g.players, (FODDER, TURNER)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
            player.set_team = lambda: None
        game.start()
        flow = game.battle.flow
        self.assertIs(flow.env.rng, random)
        random.seed(7)
        other = flow.clone()
        self.assertIsInstance(other.env.rng, random.Random)
        state = random.getstate()
        _play(other, Plan({}), 40)
        self.assertEqual(random.getstate(), state)                     # the copy drew from its own
        _play(flow, Plan({}), 40)


class HowACopyIsMade(unittest.TestCase):
    """The plain data of a battle is copied whole, without ``copy.deepcopy`` (with it a copy cost two
    milliseconds): what is one object in the battle is one object in the copy, as in a deep copy, and
    a container of every plain kind is copied.  How the copy is made since (by the shape of the state) and
    that it is the copy this walk made: ``ACopyByTheShapeOfTheState``."""

    @quiet
    def test_what_is_one_object_in_the_battle_is_one_object_in_the_copy(self):
        flow = _battle(FODDER, FODDER).flow
        me, field = flow.players[0].get_pivot(), flow.env
        foe = flow.players[1].pkms[0]
        me.first = me.second = ['shared']                               # two names of one list
        field.tags = {me: 'mine'}                                       # a dict keyed by a Pokemon
        me.tags, flow.tags = {foe: 'the foe'}, {me: 'mine'}              # on what is copied as plain data
        field.note = (['in a tuple'], {'k': {'in a set'}}, frozenset(['frozen']))
        other = flow.clone()
        twin, field_copy = other.players[0].get_pivot(), other.env
        self.assertIsNot(twin.first, me.first)
        self.assertIs(twin.first, twin.second)
        self.assertIs(next(iter(field_copy.tags)), twin)                # keyed by the copy's, not the battle's
        self.assertIs(next(iter(twin.tags)), other.players[1].pkms[0])   # so is one on a Pokemon, and one on the flow
        self.assertIs(next(iter(other.tags)), twin)
        self.assertEqual(field_copy.tags[twin], 'mine')
        self.assertEqual(field_copy.note, field.note)
        self.assertIsNot(field_copy.note[0], field.note[0])
        self.assertIsNot(field_copy.note[1]['k'], field.note[1]['k'])
        twin.first.append('by the copy')
        field_copy.note[0].append('changed')
        field_copy.note[1]['k'].add('changed')
        self.assertEqual(me.first, ['shared'])
        self.assertEqual(field.note, (['in a tuple'], {'k': {'in a set'}}, frozenset(['frozen'])))

    @quiet
    def test_the_copies_are_of_the_classes_of_the_battle(self):
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)     # a copy in the middle of a turn
        other = flow.clone()
        for name in ('env', 'log', 'utils'):
            self.assertIs(type(getattr(other, name)), type(getattr(flow, name)))
        for mine, twin in zip(flow.players, other.players):
            self.assertEqual([type(pkm) for pkm in twin.pkms], [type(pkm) for pkm in mine.pkms])
        mine, its = _same_from(flow, {0: ['Brave Bird', 'Taunt'], 1: ['Splash', 'Tackle']})
        assert_same_walks(self, mine, its)


# Battles for the copy by shape and the walking copy to be made of, stop by stop: the two teams, what the seats do
# (``Plan``), the Mega Evolution or the Z move seat 0 makes first (``_Showy``), and whether the generator is the
# tests' (``Steady``: no critical hit).
BATTERY = (
    (FODDER, FODDER, {}, ActionType.Common, False),
    (TURNER, FODDER, {0: ['U-turn', 'Brave Bird', 'Taunt', 'Roost'], 1: ['Splash', 'Tackle']}, ActionType.Common, False),
    (ROARER, EJECT, {0: ['Roar', 'Earthquake', 'Protect'], 1: ['Splash', 'switch', 'Tackle']}, ActionType.Common, False),
    (CHASER, EJECT, {0: ['Pursuit'], 1: ['switch', 'Splash']}, ActionType.Common, False),
    (SWEEPER, FODDER, {0: ['Stealth Rock', 'Earthquake', 'Ice Shard', 'Superpower'], 1: ['Splash', 'Tackle']},
     ActionType.Common, False),
    (BOOMER, FODDER, {0: ['Explosion', 'Protect', 'Toxic'], 1: ['Splash', 'Tackle']}, ActionType.Common, False),
    (BREAKER, FLOATING_EJECT, {0: ['U-turn', 'Protect', 'Rest'], 1: ['Splash', 'Toxic']}, ActionType.Common, False),
    (DITTO, SEER, {}, ActionType.Common, False),
    (SEER, DITTO, {0: ['Future Sight', 'Psychic', 'Slack Off'], 1: ['Slack Off']}, ActionType.Common, False),
    (SCIZOR, EJECT_WALL, {0: ['Bullet Punch', 'U-turn', 'Swords Dance'], 1: ['Splash', 'Soft-Boiled']},
     ActionType.Mega, False),
    (Z_USER, EJECT_WALL, {0: ['Tackle', 'Splash', 'Flail'], 1: ['Splash']}, ActionType.Z_Move, False),
    (SWEEPER, ESCAPER, {0: ['Earthquake', 'Ice Shard', 'Superpower'], 1: ['Splash', 'Flail']}, ActionType.Common, True),
)


class ACopyByTheShapeOfTheState(unittest.TestCase):
    """``TurnFlow.clone`` is made by the shape of the state (``engine.turn``: ``OF_A_MON`` and what follows it)
    and no longer by walking every value of the battle.  It is the copy the walk made: from one battle, at every
    stop, both are made and held to agree in every value, in what is one object in the copy and in what is shared
    with the battle."""

    def _same(self, flow, where):
        """Both copies of ``flow`` are the same (``assert_same_copy``); the copy by shape is returned."""
        try:
            return assert_same_copy(self, flow)
        except AssertionError as apart:
            self.fail('%s, waiting for %r: %s' % (where, flow.pending, apart))

    @quiet
    def test_at_every_stop_of_battles_of_many_mechanics(self):
        """Each battle is played on (to its end when it has one within ninety stops), and at every stop, and at
        the end, the copy by shape and the walking copy of it are made and held against each other: at the four
        kinds of request and stopped inside a turn (U-turn, Roar, Pursuit, the Eject Button, a Mega Evolution, a
        Z move, Emergency Exit), with Imposter, Future Sight, the rocks and a replacement that faints on them."""
        stops, kinds, rare = 0, set(), dict(inside=0, base_info=0, future=0, other=0, z=0, mega=0)
        for sheet_a, sheet_b, moves, kind, steady in BATTERY:
            flow = _battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = Steady()
            plan = _Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops, request = stops + 1, flow.pending
                self._same(flow, '%s, stop %d' % (where, stops))
                kinds.add(request.kind)
                mons = [pkm for player in flow.players for pkm in player.pkms]
                rare['inside'] += flow._switch is not None                        # stopped inside a turn
                rare['base_info'] += any('base_info' in vars(pkm) for pkm in mons)   # one that transformed
                rare['future'] += any(pkm.future for pkm in mons)                 # Future Sight aimed at one
                rare['other'] += any(pkm.next_move is not None and not any(pkm.next_move is own for own in pkm.move_infos)
                                     for pkm in mons)                            # a move that is not one of its own
                for frame in (flow._switch.frames if flow._switch is not None else ()):
                    move, user = getattr(frame, 'move', None), getattr(frame, 'user', None)
                    rare['z'] += isinstance(move, dict) and bool(move.get('is_z_move'))
                    rare['mega'] += user is not None and user.name.endswith('-Mega')
                _submit(flow, plan)
            if flow.done:
                self._same(flow, '%s, the battle over' % where)
        self.assertGreaterEqual(stops, 300)
        self.assertEqual(kinds, {LEAD, TURN, REPLACE, IN_TURN})
        self.assertGreaterEqual(rare['inside'], 10)
        self.assertGreaterEqual(rare['base_info'], 20)
        self.assertGreaterEqual(rare['future'], 20)
        self.assertGreaterEqual(rare['other'], 5)
        self.assertGreaterEqual(rare['z'], 1)
        self.assertGreaterEqual(rare['mega'], 1)

    @quiet
    def test_between_two_rounds_and_with_the_equivalence_tool_s_tap_on_the_log(self):
        """The training environment's own flow stops between two rounds (nothing pending, the battle not over);
        and the equivalence tool's tap is an ``add`` installed on the log itself: it is tied to the original, so
        a copy does not carry it."""
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((TURNER, ROARER), 1)
        flow = env.flow
        self.assertTrue(flow.stop_between_rounds)
        taps = []
        flow.log.add = lambda **event: taps.append(event)
        plan = Plan({0: ['U-turn', 'Brave Bird'], 1: ['Roar', 'Protect']})
        between = 0
        for _ in range(40):
            if flow.pending is None:
                between += 1
                self.assertFalse(flow.done)
                self._same(flow, 'between two rounds')
                flow.next_round()
            other = self._same(flow, 'a request, the log tapped')
            self.assertNotIn('add', vars(other.log))
            _submit(flow, plan)
        self.assertGreaterEqual(between, 2)
        self.assertGreater(len(taps), 0)

    @quiet
    def test_with_what_transform_and_baton_pass_hand_over(self):
        """Ditto with Imposter transposes as it comes in: the types and the moves with their PP are the foe's, one
        object on the two, and what they were is kept in ``base_info``; they are one object in the copy too.  Baton
        Pass hands the stat levels over, but no move of the table reaches that line (the engine compares the name
        with a misspelt one: ``docs/PENDING_ISSUES.md``, 41): the hand-over is made here by hand, as the engine
        makes it."""
        flow = _battle(DITTO, SEER).flow
        _submit(flow, Plan({}))
        ditto, foe, bench = flow.players[0].get_pivot(), flow.players[1].get_pivot(), flow.players[1].pkms[1]
        self.assertTrue(ditto.transform)
        bench.stat_lv = foe.stat_lv
        other = self._same(flow, 'Ditto transposed')
        mine, theirs, second = other.players[0].get_pivot(), other.players[1].get_pivot(), other.players[1].pkms[1]
        for name in ('attr', 'moves', 'move_infos', 'pp', 'maxpp'):
            self.assertIs(getattr(ditto, name), getattr(foe, name))
            self.assertIs(getattr(mine, name), getattr(theirs, name))
            self.assertIsNot(getattr(mine, name), getattr(foe, name))
        self.assertIs(theirs.stat_lv, second.stat_lv)
        self.assertIsNot(theirs.stat_lv, foe.stat_lv)
        _submit(flow, Plan({0: ['switch'], 1: ['Slack Off']}))           # Ditto gives way: its own moves are back
        ditto = flow.players[0].pkms[0]
        self.assertFalse(ditto.transform)
        other = self._same(flow, 'Ditto itself again, on the bench')
        mine = other.players[0].pkms[0]
        for name in ('stats', 'moves', 'move_infos', 'pp', 'maxpp'):
            self.assertIs(getattr(ditto, name), ditto.base_info[name])
            self.assertIs(getattr(mine, name), mine.base_info[name])
            self.assertIsNot(getattr(mine, name), getattr(ditto, name))

    @quiet
    def test_a_battle_of_the_arena_with_the_threaded_game_s_log(self):
        """The arena's battles (``SyncGame``): the ``BattleLog`` of the threaded game and a flow that draws from the
        module's ``random``; stopped inside a turn by the Eject Button of a side that gives way to Pursuit.  The two
        copies are made at every one of forty stops."""
        import ai.arena as arena
        from lib.read_team import parse_team_sheet
        from main.player import RandomPlayer
        game = arena.SyncGame([RandomPlayer(), RandomPlayer()])
        for player, text in zip(game.g.players, (CHASER, EJECT)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
            player.set_team = lambda: None
        game.start()
        flow = game.battle.flow
        self.assertIs(flow.env.rng, random)
        plan, inside = Plan({0: ['Pursuit'], 1: ['switch', 'Splash']}), 0
        for _ in range(40):
            inside += flow._switch is not None
            self._same(flow, 'the arena\'s battle')
            if flow.pending is None:
                break
            _submit(flow, plan)
        self.assertGreater(inside, 0)

    @quiet
    def test_with_a_pokemon_that_is_about_to_struggle(self):
        """Struggle is a move of the table that the Pokemon does not have: ``next_move`` is copied, as the walk
        copied it, not shared."""
        from data.moves import Moves
        flow = _battle(FODDER, FODDER).flow
        _reach(flow, Plan({}), TURN)
        me = flow.players[0].get_pivot()
        me.next_move = Moves['struggle']
        other = self._same(flow, 'a Pokemon about to Struggle')
        twin = other.players[0].get_pivot()
        self.assertEqual(twin.next_move, Moves['struggle'])
        self.assertIsNot(twin.next_move, Moves['struggle'])

    @quiet
    def test_with_what_traps_a_pokemon_and_what_is_foreseen(self):
        """Future Sight aimed at the first Magikarp (played; the engine keeps the aim although the hit came at
        once: ``docs/PENDING_ISSUES.md``, 24), and two living Pokemon trapped by the pivot: no move of the table
        traps in the engine, so ``add_vstate`` is called as the engine calls it.  Both name Pokemon of the battle,
        and the copies name the copies."""
        flow = _battle(SEER, FODDER).flow
        _reach(flow, Plan({0: ['Future Sight', 'Splash'], 1: ['Splash']}), TURN, 1)
        me, aimed, foe, bench = (flow.players[0].get_pivot(), flow.players[1].pkms[0], flow.players[1].get_pivot(),
                                 flow.players[1].pkms[2])
        self.assertTrue(aimed.future)                              # the entry names the user: the Pokemon itself is the key
        me.next_move = me.move_infos[2]                          # Psychic: what the engine reads of the one that traps
        for trapped in (foe, bench):
            self.assertTrue(add_vstate(flow.log, trapped, flow.env, flow.players, 'partiallytrapped', user=me))
            self.assertIs(trapped.trap_user, me)
        other = self._same(flow, 'two Pokemon trapped, Future Sight aimed at one that fainted')
        twin = other.players[0].get_pivot()
        theirs = [pkm for pkm in other.players[1].pkms if pkm.trap_user is not None]
        self.assertEqual([pkm.pkm_id for pkm in theirs], [foe.pkm_id, bench.pkm_id])
        for trapped in theirs:
            self.assertIs(trapped.trap_user, twin)
            self.assertIsNot(trapped.trap_user, me)
        self.assertIs(other.players[1].pkms[0].future[0]['Future Sight'][twin], twin)

    @quiet
    def test_with_what_is_put_beyond_the_shape(self):
        """What is put on a part beyond its shape is copied by the walk, as everything was before: a list two names
        of one Pokemon share, dicts keyed by a Pokemon, a tuple, a set; the dex's entry of another Pokemon is
        shared, and a container of another Pokemon is one object in the copy.  (A seat of a copy has what the
        engine reads of a player and nothing else, as before: nothing is put on it here.)"""
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        me, field = flow.players[0].get_pivot(), flow.env
        foe = flow.players[1].pkms[0]
        me.first = me.second = ['shared']
        field.tags = {me: 'mine'}
        me.tags, flow.tags = {foe: 'the foe'}, {me: 'mine'}
        field.note = (['in a tuple'], {'k': {'in a set'}}, frozenset(['frozen']))
        me.the_dex, me.their_types = foe.sp, foe.attr

        class Outlet(object):                                       # where the field reports, not a function: walked
            said = []

            def __call__(self, *text):
                Outlet.said.append(text)
        field._outlet = Outlet()
        other = self._same(flow, 'attributes beyond the shape')
        twin = other.players[0].get_pivot()
        self.assertIs(twin.first, twin.second)
        self.assertIsNot(twin.first, me.first)
        self.assertIs(next(iter(other.env.tags)), twin)
        self.assertIs(next(iter(twin.tags)), other.players[1].pkms[0])
        self.assertIs(next(iter(other.tags)), twin)
        self.assertEqual(other.env.note, field.note)
        self.assertIsNot(other.env.note[1]['k'], field.note[1]['k'])
        self.assertIs(twin.their_types, other.players[1].pkms[0].attr)     # one object in the battle, one in the copy
        self.assertIsNot(twin.their_types, foe.attr)
        self.assertIs(twin.the_dex, foe.sp)

    @quiet
    def test_a_copy_walks_almost_nothing(self):
        """That is the point of the copy by shape: at rest the teams, the seats and the field are copied each by
        its own copy, and what goes through the walk (``_copy_data``) is the two slots of the field and what the log
        holds besides the turns; stopped in a turn, not much more.  (Every value of the battle went through it
        before: 344 of them.)"""
        walked, real = [], turn_mod._copy_data

        def counting(x, memo):
            walked.append(x)
            return real(x, memo)
        turn_mod._copy_data = counting
        try:
            flow = _battle(FODDER, FODDER).flow
            _reach(flow, Plan({}), TURN, 1)
            flow.clone()
            at_rest = len(walked)
            del walked[:]
            flow = _battle(TURNER, FODDER).flow
            _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
            flow.clone()
            in_a_turn = len(walked)
        finally:
            turn_mod._copy_data = real
        self.assertLessEqual(at_rest, 10)
        self.assertLessEqual(in_a_turn, 10)


def _reached(roots):
    """Every plain container reachable from ``roots`` -- through containers and the ``__dict__`` of the objects that
    have one -- by ``id``."""
    out, stack = {}, list(roots)
    while stack:
        x = stack.pop()
        kind = type(x)
        if kind is dict:
            items = list(x.keys()) + list(x.values())
        elif kind in (list, tuple, set, frozenset):
            items = list(x)
        else:
            state = getattr(x, '__dict__', None)
            items = [state] if type(state) is dict else []
        if kind in (dict, list, tuple, set, frozenset):
            if id(x) in out:
                continue
            out[id(x)] = x
        stack.extend(items)
    return out


def assert_the_side(test, side, twin, where):
    """``side`` (of ``side_of``) is what ``twin`` -- the same seat's side in a copy of the whole battle -- is: the seat's
    values, and of every Pokemon every attribute: the same value; what is one object in the copy one object in the side;
    what the copy shares with the battle (the dex's and the move table's) the same object; a Pokemon of the copy's side
    the side's own Pokemon; a Pokemon of the copy's other side -- the one that traps it, the one in an entry of
    ``future``, one put on it beyond the shape -- nothing in the side."""
    test.assertEqual((side.name, side.pid, side.pivot, side.alive, side.mega),
                     (twin.name, twin.pid, twin.pivot, twin.alive, twin.mega), where)
    test.assertEqual(len(side.pkms), len(twin.pkms), where)
    pairs = dict((id(pkm), mine) for pkm, mine in zip(twin.pkms, side.pkms))
    seen = {}

    def same(mine, its, place):
        if its is None or type(its) in (str, bytes, int, float, bool, complex):
            test.assertEqual(mine, its, '%s: %s' % (where, place))
        elif isinstance(its, Pokemon):
            if id(its) in pairs:
                test.assertIs(mine, pairs[id(its)], '%s: %s is one of the side, not another copy' % (where, place))
            else:
                test.assertIsNone(mine, '%s: %s names a Pokemon of the other side' % (where, place))
        elif type(its) in (dict, list, tuple, set, frozenset):
            test.assertIs(type(mine), type(its), '%s: %s' % (where, place))
            if id(its) in seen:
                test.assertIs(mine, seen[id(its)], '%s: %s is one object in the copy and two in the side' % (where, place))
            else:
                seen[id(its)] = mine
                test.assertEqual(len(mine), len(its), '%s: %s' % (where, place))
                if type(its) is dict:
                    for (key, value), (told, theirs) in zip(mine.items(), its.items()):
                        same(key, told, place + ', a key')
                        same(value, theirs, '%s[%r]' % (place, told))
                else:
                    for a, b in zip(mine, its):
                        same(a, b, place)
        else:
            test.assertIs(mine, its, '%s: %s' % (where, place))

    for mine, its in zip(side.pkms, twin.pkms):
        test.assertEqual(set(vars(mine)), set(vars(its)), where)
        for name in vars(its):
            if name in turn_mod.MON_TABLE:
                test.assertIs(vars(mine)[name], vars(its)[name], '%s: %s is the dex\'s, shared' % (where, name))
            else:
                same(vars(mine)[name], vars(its)[name], 'Pokemon %d.%s' % (its.pid, name))


DRIZZLER = _sheet('Pelipper', 'Leftovers', 'Drizzle', ['Splash', 'Protect', 'Rest', 'Toxic'])
LOCKJAW = _sheet('Rayquaza', 'Leftovers', 'Air Lock', ['Splash', 'Protect', 'Rest', 'Toxic'])


class TheSideOfASeat(unittest.TestCase):
    """``side_of``: a seat's own side as the engine copies one, without a battle around it -- what the strategy AI makes
    the world of a decision of (stage 3).  At every stop of the battles of the battery it is held against the same seat's
    side in a copy of the whole battle (``assert_the_side``); it shares no container with the battle but the dex's and
    the move table's; and there is no battle on it."""

    @quiet
    def test_at_every_stop_it_is_the_side_of_a_copy_and_of_nothing_else(self):
        stops, kinds, rare = 0, set(), dict(inside=0, base_info=0, future=0, other=0, z=0, mega=0)
        for sheet_a, sheet_b, moves, kind, steady in BATTERY:
            flow = _battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = Steady()
            plan = _Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops, request = stops + 1, flow.pending
                self._the_sides(flow, '%s, stop %d' % (where, stops))
                kinds.add(request.kind)
                rare['inside'] += flow._switch is not None
                rare['base_info'] += any('base_info' in vars(pkm) for player in flow.players for pkm in player.pkms)
                rare['future'] += any(pkm.future for player in flow.players for pkm in player.pkms)
                rare['other'] += any(pkm.next_move is not None
                                     and not any(pkm.next_move is own for own in pkm.move_infos)
                                     for player in flow.players for pkm in player.pkms)
                _submit(flow, plan)
            if flow.done:
                self._the_sides(flow, '%s, the battle over' % where)
        self.assertGreaterEqual(stops, 300)
        self.assertEqual(kinds, {LEAD, TURN, REPLACE, IN_TURN})
        self.assertGreaterEqual(rare['inside'], 10)
        self.assertGreaterEqual(rare['base_info'], 20)
        self.assertGreaterEqual(rare['future'], 20)
        self.assertGreaterEqual(rare['other'], 5)

    def _the_sides(self, flow, where):
        """Both seats' sides are the sides of a copy of the battle; the battle did not move; nothing of the battle is in
        a side but the data tables; and playing on a side's copies moves nothing of the battle."""
        before = _picture(flow)
        other = flow.clone()
        tables = _reached([table for player in flow.players for pkm in player.pkms
                           for table in (pkm.sp, pkm.base_attr) + tuple(pkm.move_infos)])
        battle = _reached([state for player in flow.players
                           for state in [vars(player)] + [vars(pkm) for pkm in player.pkms]] + [vars(flow.env)])
        for seat in (0, 1):
            side = turn_mod.side_of(flow.players[seat])
            assert_the_side(self, side, other.players[seat], '%s, seat %d' % (where, seat))
            self.assertEqual(set(vars(side)), {'name', 'pid', 'pivot', 'alive', 'mega', 'pkms'}, where)
            mine = _reached([vars(side)] + [vars(pkm) for pkm in side.pkms])
            self.assertFalse(set(mine) & set(battle) - set(tables),
                             '%s, seat %d: a container of the battle is in the side' % (where, seat))
            side.pivot, side.alive[0], side.pkms[0].HP = 3, False, 1      # the world goes its own way ...
            with self.assertRaises(AttributeError):
                side.env                                                # ... and there is no battle to reach
        self.assertEqual(_picture(flow), before, where)

    @quiet
    def test_what_names_a_pokemon_of_the_other_side_is_cut(self):
        """Future Sight aimed at the first Magikarp and two living Pokemon trapped by the foe's pivot (by hand, as in the
        test of the copy: no move of the table traps in the engine).  The side keeps the aim and the trap -- the move that
        holds and the count of it -- and not the Pokemon: the one that traps is nothing in the side, so a world made of it
        ends the trap, until the maker of the world points it at that world's foe: then the engine holds the trap as it
        does in the battle."""
        from ai.smart_ai.sim import (Sandbox, SeqRandom, SimGame, by_pid, clone_env, clone_player, link_traps,
                                     replay_turn, simulated_battle)
        flow = _battle(SEER, FODDER).flow
        _reach(flow, Plan({0: ['Future Sight', 'Splash'], 1: ['Splash']}), TURN, 1)
        me, aimed = flow.players[0].get_pivot(), flow.players[1].pkms[0]
        foe, bench = flow.players[1].get_pivot(), flow.players[1].pkms[2]
        self.assertTrue(aimed.future)
        me.next_move = me.move_infos[2]                          # Psychic: what the engine reads of the one that traps
        for trapped in (foe, bench):
            self.assertTrue(add_vstate(flow.log, trapped, flow.env, flow.players, 'partiallytrapped', user=me))
        side = turn_mod.side_of(flow.players[1])
        held = [(pkm.trap_move, pkm.vstatus['partiallytrapped']) for pkm in side.pkms if pkm.trap_move is not None]
        self.assertEqual(held, [(pkm.trap_move, pkm.vstatus['partiallytrapped'])
                                for pkm in flow.players[1].pkms if pkm.trap_move is not None])
        self.assertEqual(len(held), 2)
        self.assertTrue(all(pkm.trap_user is None for pkm in side.pkms))     # the one that traps: not in the side
        self.assertEqual(side.pkms[0].future, [{'Future Sight': dict([(round, 2), (None, None)])}])   # the aim stays, the one that aims is cut

        def pointed(link):
            """One turn of a world made of the side (and of a copy of the trapper's): is the trap still held?"""
            with Sandbox() as box:
                box.rng = SeqRandom(0.3)
                sim = SimGame()
                field = clone_env(flow.env, box)
                mine = clone_player(side, field, sim.log, sim)                    # the trapped side, as the AI is given it
                theirs = clone_player(flow.players[0], field, sim.log, sim)       # the trapper's: copied as a copy of a battle would
                seats = by_pid(theirs, mine)
                if link:
                    link_traps(seats)
                a, b = mine.get_pivot(), theirs.get_pivot()
                if link:
                    self.assertIs(a.trap_user, b)
                    self.assertIs(mine.pkms[bench.pkm_id].trap_user, b)
                hp = a.HP
                battle = simulated_battle(sim, field, seats)
                over = replay_turn(battle, {0: {'type': ActionType.Common, 'item': b.move_infos[1]},      # Slack Off
                                            1: {'type': ActionType.Common, 'item': a.move_infos[0]}}, {})    # Splash
                self.assertFalse(over)
                return a, hp

        a, hp = pointed(True)
        self.assertEqual(a.vstatus['partiallytrapped'], foe.vstatus['partiallytrapped'] - 1)   # held: one turn less of it
        self.assertLess(a.HP, hp)                                        # ... and it paid an eighth for it at the end
        a, hp = pointed(False)
        self.assertEqual((a.vstatus['partiallytrapped'], a.trap_move, a.HP), (0, None, hp))   # nobody it names: the trap ends

    @quiet
    def test_with_what_is_put_beyond_the_shape(self):
        """What is put on a Pokemon beyond its shape is copied by the walk, as a copy of a battle copies it: a list two
        names of one Pokemon share is one object in the side too, this side's own entry of the dex is shared, and what
        is another side's -- its entry of the dex, a list of its Pokemon's -- is copied, equal and nobody else's; and a
        Pokemon of the other side in it -- as a key or as a value -- is cut, where a copy of the whole battle has that
        side's copy there."""
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        me, foe = flow.players[0].get_pivot(), flow.players[1].pkms[0]
        me.first = me.second = ['shared']
        me.tags = {foe: 'the foe', 'own': me}
        me.my_dex, me.the_dex, me.their_types = me.sp, foe.sp, foe.attr
        side = turn_mod.side_of(flow.players[0])
        twin = side.pkms[0]
        self.assertIs(twin.first, twin.second)
        self.assertIsNot(twin.first, me.first)
        self.assertEqual(twin.tags, {None: 'the foe', 'own': twin})
        self.assertIs(twin.my_dex, me.sp)
        self.assertEqual(twin.the_dex, foe.sp)
        self.assertIsNot(twin.the_dex, foe.sp)
        self.assertEqual(twin.their_types, foe.attr)
        self.assertIsNot(twin.their_types, foe.attr)


class AFieldAsTold(unittest.TestCase):
    """``field_like``: a field of the engine's that says what an observation says of the field -- the other way round from
    ``observe``, for the world a seat makes of what it sees (stage 3).  At every stop of the battles of the battery it is
    the battle's field, attribute by attribute, but for what no observation tells (the generator, the outlet, the count of
    Emergency Exit, who lost); and under an Air Lock it has none of the weather the battle keeps behind it."""

    HIDDEN = ('_rng', '_outlet', 'marks', 'loser')

    def _assert_the_field(self, flow, where):
        for pid in (0, 1):
            told = flow.game.get_state(pid)['env']
            mine = turn_mod.field_like(told)
            self.assertEqual(set(vars(mine)), set(turn_mod.OF_THE_FIELD), where)
            for name in turn_mod.OF_THE_FIELD:
                if name not in self.HIDDEN:
                    self.assertEqual(vars(mine)[name], vars(flow.env)[name], '%s, seat %d: %s' % (where, pid, name))
            self.assertEqual((mine.marks, mine.loser), (0, None), where)
            self.assertIs(mine.rng, Env.default_rng)                 # as a fresh field: given nothing of its own
            self.assertIs(mine.outlet, Env.default_outlet)
            self.assertFalse(set(_reached([vars(mine)])) & set(_reached([told])))       # nothing of the observation's is its own
            for side in told['sidecond'] + told['slotcond']:
                side.clear()                                      # what the caller does to its observation afterwards ...
            told['pseudo_weather']['gravity'] = 3
            self.assertEqual(vars(mine)['pseudo_weather']['gravity'], vars(flow.env)['pseudo_weather']['gravity'])

    @quiet
    def test_at_every_stop_it_is_the_field_of_the_battle(self):
        stops = 0
        for sheet_a, sheet_b, moves, kind, steady in BATTERY:
            flow = _battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = Steady()
            plan = _Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                self._assert_the_field(flow, '%s, stop %d' % (where, stops))
                _submit(flow, plan)
        self.assertGreaterEqual(stops, 300)

    def test_the_generator_and_the_outlet_are_given(self):
        rng, outlet = random.Random(4), (lambda *text: None)
        mine = turn_mod.field_like({'weather': {'name': None, 'remain': 0}, 'terrain': {'name': None, 'remain': 0},
                                    'sidecond': [{}, {}], 'slotcond': [{}, {}], 'pseudo_weather': {}}, rng, outlet)
        self.assertIs(mine.rng, rng)
        self.assertIs(mine.outlet, outlet)
        self.assertEqual(mine.side_condition, Env().side_condition)  # what the observation leaves out is the field's own
        self.assertEqual(mine.slot_condition, Env().slot_condition)
        self.assertEqual(mine.pseudo_weather, Env().pseudo_weather)

    def test_a_wish_is_kept_in_a_dict_of_the_field_s_own(self):
        """A Wish is the one condition the engine counts down where it stands (``Env.step``: the ``turn`` of its
        dictionary), and the dictionary the observation hands over is the one nested container of the conditions.  The
        field as told keeps the Wish in a dictionary of its own: what the engine does to it does not reach the
        observation.  (No battle of the battery has a Wish on the field, so the look at every stop does not see it.)"""
        told = {'weather': {'name': None, 'remain': 0}, 'terrain': {'name': None, 'remain': 0}, 'sidecond': [{}, {}],
                'slotcond': [{'Wish': None}, {'Wish': {'turn': 2, 'val': 90}}], 'pseudo_weather': {}}
        mine = turn_mod.field_like(told)
        self.assertEqual(mine.slot_condition[1]['Wish'], {'turn': 2, 'val': 90})
        self.assertIsNot(mine.slot_condition[1]['Wish'], told['slotcond'][1]['Wish'])
        mine.slot_condition[1]['Wish']['turn'] -= 1                   # what Env.step does to it at the end of a turn
        self.assertEqual((mine.slot_condition[1]['Wish'], told['slotcond'][1]['Wish']), ({'turn': 1, 'val': 90}, {'turn': 2, 'val': 90}))

    @quiet
    def test_under_an_air_lock_it_has_no_weather_where_the_battle_keeps_one(self):
        """Pelipper's Drizzle sets the rain; an Air Lock on the field hides it.  (The engine comes to that only when an
        ability changes into an Air Lock -- ``set_ability``: one a Pokemon has from the start does not take effect when
        it comes in, ``docs/PENDING_ISSUES.md`` -- so the lock is put on here as ``set_ability`` puts it.)  The battle
        keeps the weather behind the lock and counts its turns, and the observation names none while counting them too.
        The field as told has no weather -- the one thing a world made of the observation has not where the battle has
        something -- and the engine plays a turn on it as it does on the battle's own."""
        flow = _battle(DRIZZLER, LOCKJAW).flow
        _reach(flow, Plan({}), TURN)
        flow.env.set_air_lock(1)
        self.assertEqual((flow.env.real_weather, flow.env.weather, bool(flow.env.air_lock)), ('RainDance', None, True))
        told = flow.game.get_state(0)['env']
        self.assertEqual(told['weather'], {'name': None, 'remain': 5})
        mine = turn_mod.field_like(told)
        self.assertEqual((mine.weather, mine.real_weather, mine.weather_turn, bool(mine.air_lock)),
                         (None, None, 0, False))
        other = flow.clone()
        for holder in [other, other.game] + list(other.players):     # the world of the copy has the field as told
            holder.env = mine
        other.resume()
        _submit(other, Plan({0: ['Splash'], 1: ['Protect']}))
        self.assertEqual((other.pending.kind, mine.weather_turn), (TURN, 0))
        _submit(flow, Plan({0: ['Splash'], 1: ['Protect']}))
        self.assertEqual((flow.pending.kind, flow.env.weather_turn, flow.env.real_weather), (TURN, 4, 'RainDance'))


class TheShapeOfTheState(unittest.TestCase):
    """The copy is made by the shape of the state (``engine.turn``: ``OF_A_MON`` for a Pokemon, ``OF_THE_FIELD``
    for the field, ``OF_A_FLOW`` for the flow; of a seat ``OF_A_PLAYER``).  The shape is the engine's objects as
    the engine writes them, all of them.  An attribute the engine gave one of them and the shape did not name would
    still be copied (by the walk), and nobody would be told; and a container the engine hands from one Pokemon to
    another under a name that is not copied once would be one object in the battle and two in the copy."""

    @staticmethod
    def _given(path, name):
        """What the methods of the class give to ``self``: every ``self.<attribute> = ...``, those of ``__init__``
        included, an assignment to several at a time counted for each."""
        klass = next(node for node in WrittenOnce._tree(path).body if isinstance(node, ast.ClassDef) and node.name == name)
        out = set()
        for method in klass.body:
            if not isinstance(method, ast.FunctionDef):
                continue
            for node in ast.walk(method):
                targets = node.targets if isinstance(node, ast.Assign) else (
                    [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else [])
                for target in targets:
                    for part in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else (target,)):
                        if isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name) and part.value.id == 'self':
                            out.add(part.attr)
        return out

    @staticmethod
    def _given_by_functions(path):
        """What the functions of a module give to what they are handed: every ``<parameter>.<attribute> = ...``
        in a function of the module (an assignment to several at a time counted for each), the log, the field
        and the seats excepted.  The functions of ``engine.mon`` work on the Pokemon they are given."""
        out = set()
        for func in WrittenOnce._tree(path).body:
            if not isinstance(func, ast.FunctionDef):
                continue
            names = {arg.arg for arg in func.args.args} - {'log', 'env', 'players'}     # not what the function is given of the battle
            for node in ast.walk(func):
                targets = node.targets if isinstance(node, ast.Assign) else (
                    [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else [])
                for target in targets:
                    for part in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else (target,)):
                        if isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name) and part.value.id in names:
                            out.add(part.attr)
        return out

    def test_the_shape_names_every_attribute_the_engine_gives(self):
        """A Pokemon, the field and the flow: what their methods give them -- and, for a Pokemon, what the
        functions of ``engine.mon`` give to the one they are handed (Transform's ``base_info`` is given there) --
        is what the shape names, no more (a name of nothing would be a stale shape) and no less.  What a seat is
        to the engine is what the engine reads of it, and each of its names is told what it is (a value, a list
        of its own, the team, one of the battle's)."""
        for path, name, shape in (('main.pokemon', 'Pokemon', turn_mod.OF_A_MON),
                                  ('main.env', 'Env', turn_mod.OF_THE_FIELD),
                                  ('engine.turn', 'TurnFlow', turn_mod.OF_A_FLOW)):
            given = self._given(path, name)
            if name == 'Pokemon':
                given |= self._given_by_functions('engine.mon')
            self.assertEqual(given, set(shape), '%s.%s: given and not in the shape %s; in the shape and never given %s'
                             % (path, name, sorted(given - set(shape)), sorted(set(shape) - given)))
        told = turn_mod.SEAT_VALUE + turn_mod.SEAT_OWN + turn_mod.SEAT_TEAM + turn_mod.SEAT_BATTLE
        self.assertEqual(sorted(told), sorted(OF_A_PLAYER))
        self.assertEqual(len(told), len(set(told)))

    def test_what_the_engine_hands_from_one_pokemon_to_another_is_copied_once(self):
        """Transform hands over the types and the moves with their PP (``X.<name> = Y.<name>``); a Pokemon that
        transformed gets its own back from ``base_info`` (``X.<name> = Y[<name>]``); Baton Pass hands the stat
        levels over.  A container of a Pokemon under such a name is copied once (``MON_ONCE``), and no other
        container of a Pokemon is handed over that way (``MON_OWN``: copied by its own copy)."""
        carried = set()
        for path in ENGINE_FILES:
            for node in ast.walk(WrittenOnce._tree(path[:-3].replace('/', '.'))):
                if not isinstance(node, ast.Assign):
                    continue
                for target in node.targets:
                    value = node.value
                    if not isinstance(target, ast.Attribute):
                        continue
                    if (isinstance(value, ast.Attribute) and value.attr == target.attr
                            or isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Constant)
                            and value.slice.value == target.attr):
                        carried.add(target.attr)
        once, own = set(turn_mod.MON_ONCE), set(turn_mod.MON_ONCE) | set(turn_mod.MON_OWN)
        self.assertEqual(carried & own, once, 'handed over and copied by its own copy: %s; copied once and never handed over: %s'
                         % (sorted((carried & own) - once), sorted(once - carried)))


class APokemonHoldsNoBattle(unittest.TestCase):
    """Stage 2g: a Pokemon holds nothing of the battle -- no seat, no log, no field.  What happens to it is asked
    with the log, the field and the two seats (``engine.mon``).  ``assert_seated`` holds it of every battle the
    copies above are made of; these look at the code."""

    BATTLE = ('player', 'log', 'env', 'game')

    @staticmethod
    def _touched(tree, names):
        """``(line, name)`` of every attribute called one of ``names`` that is read or written in ``tree``."""
        return [(node.lineno, node.attr) for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr in names]

    def test_the_class_gives_a_pokemon_nothing_of_the_battle(self):
        """``Pokemon`` neither gives itself a seat, a log, a field or a game nor reads one through itself: where it
        sits is two numbers, which ``setup`` is given."""
        klass = next(node for node in WrittenOnce._tree('main.pokemon').body
                     if isinstance(node, ast.ClassDef) and node.name == 'Pokemon')
        self.assertEqual(self._touched(klass, self.BATTLE), [])
        setup = next(node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == 'setup')
        self.assertEqual([arg.arg for arg in setup.args.args], ['self', 'pkm_id', 'pid'])
        given = TheShapeOfTheState._given('main.pokemon', 'Pokemon')
        self.assertTrue({'pkm_id', 'pid'} <= given)
        self.assertFalse(given & set(self.BATTLE))

    def test_what_happens_to_a_pokemon_is_asked_with_the_log_the_field_and_the_seats(self):
        """Every function of ``engine.mon`` starts ``(log, pkm, env, players)``, and the battle is reached through
        those names only: none of them is read as an attribute of anything in there (a seat is ``players[pkm.pid]``)."""
        tree = WrittenOnce._tree('engine.mon')
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
        self.assertGreaterEqual(len(functions), 25)
        for func in functions:
            self.assertEqual([arg.arg for arg in func.args.args[:4]], ['log', 'pkm', 'env', 'players'], func.name)
        self.assertEqual(self._touched(tree, self.BATTLE + ('players',)), [])

    def test_nothing_of_the_engine_reaches_a_seat_as_an_attribute(self):
        """A seat is reached as ``players[pid]``, or is the object a driver holds, never as a Pokemon's attribute:
        the name is neither read nor written in the engine's files (the battle log reads it off a record)."""
        for path in ENGINE_FILES:
            if path == 'main/log.py':
                continue                                    # ``EventMon.player``: the record's seat
            self.assertEqual(self._touched(WrittenOnce._tree(path[:-3].replace('/', '.')), ('player',)), [], path)


class NothingChanges(unittest.TestCase):

    @quiet
    def test_answers_that_are_not_the_pending_request_s_are_refused(self):
        flow = _battle(FODDER, FODDER).flow
        lead = {'type': ActionType.Switch, 'item': 0}
        before = _picture(flow)
        for bad in ({}, {0: lead}, {0: lead, 2: lead}, {0: None, 1: lead}, {0: lead, 1: None}):
            with self.assertRaises(ValueError):
                flow.submit(bad)
        with self.assertRaises(ValueError):
            flow.submit({0: lead, 1: lead}, request_id=2)              # the next request's number is not this one's
        self.assertEqual(_picture(flow), before)
        flow.submit({0: lead, 1: lead}, request_id=1)                  # the number of the request, or none: taken
        with self.assertRaises(RuntimeError):
            flow.served()                                              # no switch is waited for
        with self.assertRaises(ValueError):
            flow.submit({0: {'type': ActionType.Switch, 'item': 1}}, request_id=1)      # the leads are answered
        with self.assertRaises(RuntimeError):
            flow.next_round()                                          # a round is on, none just ended

    @quiet
    def test_looking_at_the_battle_changes_nothing(self):
        flow = _battle(TURNER, FODDER).flow
        _reach(flow, Plan({0: ['U-turn'], 1: ['Splash']}), IN_TURN)
        before = _picture(flow)
        for pid in (0, 1):
            state = flow.game.get_state(pid)
            state['my_team']['pkms'][0]['name'] = 'changed by the onlooker'
        self.assertEqual((flow.pending.kind, flow.round, flow.done), (IN_TURN, 1, False))
        self.assertEqual(_picture(flow), before)


class EmergencyExitAsARequest(unittest.TestCase):
    """The engine calls nothing back for a switch any more.  Emergency Exit used to be the one: ``Pokemon.damage``
    switched the Pokemon out where the damage landed, from the middle of any effect.  ``damage`` marks it now, and
    the flow asks for the switch where the engine is next at rest: once the move is over (every hit, and what
    follows the hit), after the effects of the end of the turn, after the switch that brought it in.  Every
    driver answers it as it answers U-turn or Roar."""

    def _hurt(self):
        """A battle waiting for the first turn, Golisopod just above half: the Earthquake takes it below."""
        env = _battle(SWEEPER, ESCAPER)
        env.flow.env.rng = Steady()                                   # no critical hit: Golisopod is hurt, not knocked out
        _submit(env.flow, Plan({}))
        golisopod = env.players[1].get_pivot()
        golisopod.HP = golisopod.maxHP // 2 + 1
        return env, Plan({0: ['Earthquake', 'Ice Shard'], 1: ['Splash', 'Flail']})

    @staticmethod
    def _vulnerable(pkm):
        """Hurt already: the rocks (an eighth of its HP) take it below half when it comes in."""
        pkm.HP = pkm.maxHP * 3 // 5

    @staticmethod
    def _of(tape, actor, events):
        """The events ``events`` of ``actor`` in what the tape reads, in order."""
        return [line[1] for line in tape.read() if line[0] == actor and line[1] in events]

    @quiet
    def test_the_env_answers_it_through_its_callback_as_any_switch_inside_a_turn(self):
        env, plan = self._hurt()
        asked, pending_then = [], []

        def in_turn(e, pid):
            asked.append(pid)
            pending_then.append(e.flow.pending)
            return {'type': ActionType.Switch, 'item': 1}
        tape = Tape(env.flow)
        env.step({pid: plan.action(env.flow, pid) for pid in env.flow.pending.seats}, in_turn=in_turn)
        self.assertEqual(asked, [1])
        self.assertEqual([(request.kind, request.seats) for request in pending_then], [(IN_TURN, (1,))])
        self.assertEqual(env.trace[-1][:2], (IN_TURN, 1))
        self.assertEqual(env.players[1].pivot, 1)
        self.assertEqual([(line[0], line[1]) for line in tape.read() if line[1] in ('Emergency Exit', 'withdraw', 'switch')],
                         [(('mon', 1, 0), 'Emergency Exit'), (('seat', 1), 'withdraw'), (('seat', 1), 'switch')])

    @quiet
    def test_the_switch_is_made_only_once_the_request_is_answered(self):
        """The request comes once the move is over, and Golisopod is on the field until its seat answered."""
        env, plan = self._hurt()
        flow = env.flow
        tape = Tape(flow)
        tape.read()                                                   # nothing of the turn is logged yet
        _submit(flow, plan)
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (IN_TURN, (1,), 1))
        self.assertIs(flow.players[1].get_pivot(), flow.players[1].pkms[0])
        self.assertEqual([line[1] for line in tape.read() if line[0] == ('mon', 1, 0)], ['lost', 'Emergency Exit'])
        self.assertEqual(self._of(tape, ('seat', 1), ('withdraw', 'switch')), [])
        _submit(flow, plan)                                           # the first of the bench comes in
        self.assertEqual(self._of(tape, ('seat', 1), ('withdraw', 'switch')), ['withdraw', 'switch'])
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))

    @quiet
    def test_when_both_give_way_seat_0_does_first(self):
        """The user of the move drops below half on its Life Orb, the foe on the hit: both give way, seat 0
        first, and the turn goes on only then."""
        flow = _battle(TURNING_ESCAPER.replace('U-turn', 'Earthquake'), ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        for player in flow.players:
            player.get_pivot().HP = player.get_pivot().maxHP * 11 // 20     # a little above half
        _submit(flow, Plan({0: ['Earthquake'], 1: ['Splash']}))
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (0,)))
        _submit(flow, Plan({}))
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))
        _submit(flow, Plan({}))
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))

    @quiet
    def test_it_gives_way_after_the_effects_of_the_end_of_the_turn(self):
        """Poisoned and just above half: the poison of the end of the turn takes it below half, and only then
        does it give way, before the next turn is asked for."""
        flow = _battle(FODDER, ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        golisopod = flow.players[1].get_pivot()
        golisopod.HP = golisopod.maxHP // 2 + 5                       # Leftovers heal it, the poison takes more
        golisopod.status = 'psn'
        tape = Tape(flow)
        _submit(flow, Plan({}))                                       # both Splash: the poison comes at the end of the turn
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (IN_TURN, (1,), 1))
        self.assertEqual(self._of(tape, ('mon', 1, 0), ('leftovers', '+psn', 'lost', 'Emergency Exit')),
                         ['leftovers', '+psn', 'lost', 'Emergency Exit'])

    @quiet
    def test_it_gives_way_before_the_turn_is_judged(self):
        """The end of a turn in which two things happen: the last Pokemon of the other side falls to its poison,
        and Golisopod's poison takes it below half.  It gives way first; the turn is judged after that: the loss
        is the last thing told, and nothing is asked for once it is named."""
        flow = _battle(FODDER, '\n\n'.join([GOLISOPOD] + [KARP] * 5)).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        karp = flow.players[0].get_pivot()
        karp.status, karp.HP = 'psn', karp.maxHP // 20               # the poison of the end of the turn ends it ...
        flow.players[0].alive = [1, 0, 0, 0, 0, 0]                   # ... and it is the last one of its side
        golisopod = flow.players[1].get_pivot()
        golisopod.status = 'psn'
        golisopod.HP = golisopod.maxHP // 2 + 5                      # Leftovers heal it, the poison takes more
        tape = Tape(flow)
        _submit(flow, Plan({0: ['Splash'], 1: ['Splash']}))          # both faint or get marked at the end of the turn
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))
        told = tape.read()
        self.assertEqual([line[1] for line in told if line[0] == ('mon', 1, 0) and line[1] in ('lost', 'Emergency Exit')],
                         ['lost', 'Emergency Exit'])
        self.assertEqual([line for line in told if line[1] == 'lose'], [])            # the turn is not judged yet
        self.assertFalse(flow.done)
        _submit(flow, Plan({}))                                       # what comes in for Golisopod
        self.assertEqual([(line[0], line[1]) for line in tape.read() if line[1] in ('withdraw', 'switch', 'lose')],
                         [(('seat', 1), 'withdraw'), (('seat', 1), 'switch'), (('seat', 0), 'lose')])
        self.assertEqual((flow.done, flow.pending), (True, None))
        self.assertEqual(flow.log.loser, flow.players[0].name)

    @quiet
    def test_it_gives_way_as_soon_as_the_second_move_of_the_turn_is_over(self):
        """The slower side's move is the second of the turn: when that one takes Golisopod below half, it gives
        way at once, before anything the end of the turn does to it (its Leftovers)."""
        flow = _battle(SWEEPER, ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        flow.players[0].get_pivot().stat_lv['spe'] = -6              # Mamoswine moves second
        golisopod = flow.players[1].get_pivot()
        golisopod.HP = golisopod.maxHP // 2 + 1
        tape = Tape(flow)
        _submit(flow, Plan({0: ['Earthquake'], 1: ['Splash']}))
        told = tape.read()
        self.assertEqual([line[0] for line in told if line[1] == 'use'], [('mon', 1, 0), ('mon', 0, 0)])
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))
        self.assertEqual([line[1] for line in told if line[0] == ('mon', 1, 0) and line[1] != 'use'],
                         ['lost', 'Emergency Exit'])

    @quiet
    def test_it_gives_way_as_soon_as_it_comes_in_below_half(self):
        """On the rocks, hurt already: the switch that brought it in is no sooner over than the flow asks for
        the next one, before anything else of the turn is resolved (the other seat's move): whether the switch
        was the first or the second of the turn, from either seat."""
        for teams, seat in ON_THE_ROCKS:
            flow = _battle(*teams).flow
            flow.env.rng = Steady()
            plan = Plan({1 - seat: ['Stealth Rock', 'Splash'], seat: ['Splash', 'switch']})
            _reach(flow, plan, TURN, 1)                               # the rocks are up; the second turn is waited for
            self._vulnerable(flow.players[seat].pkms[1])
            tape = Tape(flow)
            _submit(flow, plan)                                       # the seat gives way to Golisopod
            self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (IN_TURN, (seat,), 2), (teams, seat))
            self.assertEqual(self._of(tape, ('mon', seat, 1), ('+stealthrock', 'lost', 'Emergency Exit')),
                             ['+stealthrock', 'lost', 'Emergency Exit'], (teams, seat))
            self.assertEqual(self._of(tape, ('mon', 1 - seat, 0), ('use',)), [], (teams, seat))   # no move was made yet
            _submit(flow, plan)                                       # what came in gives way at once
            self.assertEqual(self._of(tape, ('seat', seat), ('withdraw', 'switch')), ['withdraw', 'switch'])
            self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 3))

    @quiet
    def test_it_gives_way_as_soon_as_the_slower_side_s_switch_brought_it_in(self):
        """The same when the switch that brought it in is the second of the turn (the side that gives way to it
        is the slower one): the flow asks before the other seat's move is made."""
        flow = _battle(ROCKER, ONE_ESCAPER).flow
        flow.env.rng = Steady()
        plan = Plan({0: ['Stealth Rock', 'Splash'], 1: ['Splash', 'switch']})
        _reach(flow, plan, TURN, 1)
        flow.players[1].get_pivot().stat_lv['spe'] = -6              # the Magikarp that gives way is the slower one
        self._vulnerable(flow.players[1].pkms[1])
        tape = Tape(flow)
        _submit(flow, plan)
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (IN_TURN, (1,), 2))
        told = tape.read()
        self.assertEqual([line[0] for line in told if line[1] == 'use'], [])         # no move was made yet
        self.assertEqual([line[1] for line in told if line[0] == ('mon', 1, 1)],
                         ['+stealthrock', 'lost', 'Emergency Exit'])

    @quiet
    def test_a_lead_that_comes_in_below_half_gives_way_before_the_first_turn(self):
        flow = _battle(ROCKER, ONE_ESCAPER).flow
        flow.env.rng = Steady()
        flow.env.side_condition[1]['stealthrock'] = 1                 # as if the rocks had been laid before
        self._vulnerable(flow.players[1].pkms[1])
        tape = Tape(flow)
        flow.submit({0: {'type': ActionType.Switch, 'item': 0}, 1: {'type': ActionType.Switch, 'item': 1}})
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (IN_TURN, (1,), 1))
        self.assertEqual(self._of(tape, ('mon', 1, 1), ('+stealthrock', 'lost', 'Emergency Exit')),
                         ['+stealthrock', 'lost', 'Emergency Exit'])
        _submit(flow, Plan({}))                                       # what comes in leads instead
        self.assertEqual(self._of(tape, ('seat', 1), ('withdraw', 'switch')), ['withdraw', 'switch'])
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 1))

    @quiet
    def test_a_replacement_that_comes_in_below_half_gives_way_before_the_next_turn(self):
        flow = _battle(ROCKER, ONE_ESCAPER).flow
        flow.env.rng = Steady()
        plan = Plan({0: ['Stealth Rock', 'Earthquake'], 1: ['Splash', 'Splash']})
        _reach(flow, plan, REPLACE)                                   # the rocks go up; Earthquake ends Magikarp
        self._vulnerable(flow.players[1].pkms[1])
        tape = Tape(flow)
        _submit(flow, plan)                                           # Golisopod is sent in for it
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (IN_TURN, (1,), 2))
        self.assertEqual(self._of(tape, ('mon', 1, 1), ('+stealthrock', 'lost', 'Emergency Exit')),
                         ['+stealthrock', 'lost', 'Emergency Exit'])
        _submit(flow, plan)
        self.assertEqual(self._of(tape, ('seat', 1), ('withdraw', 'switch')), ['withdraw', 'switch'])
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 3))

    @quiet
    def test_a_move_that_sends_it_out_comes_first_and_no_second_switch_is_asked(self):
        """Dragon Tail takes it below half and sends it out: the move's switch is the one made, the ability
        says nothing and asks for nothing more."""
        flow = _battle(DRAGGER, ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        flow.players[1].get_pivot().HP = flow.players[1].get_pivot().maxHP // 2 + 1
        tape = Tape(flow)
        _submit(flow, Plan({0: ['Dragon Tail'], 1: ['Splash']}))
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))
        self.assertEqual(self._of(tape, ('mon', 1, 0), ('lost', 'Emergency Exit')), ['lost'])
        _submit(flow, Plan({}))
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))
        self.assertEqual(self._of(tape, ('seat', 1), ('withdraw',)), ['withdraw'])   # one switch, not two

    @quiet
    def test_the_ability_says_nothing_of_the_pokemon_a_move_sent_out_when_the_other_side_gives_way(self):
        """Both are marked by one move: seat 0's Golisopod by the Dragon Tail that sends it out, seat 1's by the
        recoil of its own Life Orb.  The move's switch is seat 0's, so its ability says nothing; the other one
        gives way first, and the move's switch follows."""
        dragger = _sheet('Golisopod', 'Life Orb', 'Emergency Exit', ['Dragon Tail', 'Splash', 'Flail', 'Bubble'],
                         times=1)
        flow = _battle(ESCAPER, '\n\n'.join([dragger] + [KARP] * 5)).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        for player in flow.players:
            player.get_pivot().HP = player.get_pivot().maxHP // 2 + 1
        tape = Tape(flow)
        _submit(flow, Plan({0: ['Splash'], 1: ['Dragon Tail']}))
        told = tape.read()
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))     # the recoil first
        self.assertEqual([line[1] for line in told if line[0] == ('mon', 0, 0)], ['use', 'lost'])   # sent out: the ability is silent
        self.assertEqual([line[1] for line in told if line[0] == ('mon', 1, 0)], ['use', 'lost', 'Emergency Exit'])
        _submit(flow, Plan({}))                                       # what comes in for it
        self.assertEqual(self._of(tape, ('seat', 1), ('withdraw', 'switch')), ['withdraw', 'switch'])
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (0,)))   # then the move's own switch
        _submit(flow, Plan({}))
        self.assertEqual(self._of(tape, ('seat', 0), ('withdraw', 'switch')), ['withdraw', 'switch'])
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))

    @quiet
    def test_the_user_of_u_turn_stays_when_it_gives_way_over_that_move(self):
        """By the rules: hit below half by U-turn, Golisopod gives way and the user of the U-turn is not
        switched out."""
        flow = _battle(TURNER, ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        flow.players[1].get_pivot().HP = flow.players[1].get_pivot().maxHP // 2 + 1
        tape = Tape(flow)
        _submit(flow, Plan({0: ['U-turn'], 1: ['Splash']}))
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))
        self.assertEqual(self._of(tape, ('mon', 1, 0), ('lost', 'Emergency Exit')), ['lost', 'Emergency Exit'])
        _submit(flow, Plan({}))
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))
        self.assertEqual(flow.players[0].pivot, 0)                    # Crobat stayed

    @quiet
    def test_the_user_of_u_turn_that_gives_way_itself_switches_once(self):
        """Its own Life Orb takes the user below half: it gives way once (the U-turn's switch is that one) and
        the ability says nothing."""
        flow = _battle(TURNING_ESCAPER, WALL).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        flow.players[0].get_pivot().HP = flow.players[0].get_pivot().maxHP * 11 // 20
        tape = Tape(flow)
        _submit(flow, Plan({0: ['U-turn'], 1: ['Splash']}))
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (0,)))
        self.assertEqual(self._of(tape, ('mon', 0, 0), ('lost', 'Emergency Exit')), ['lost'])   # the orb's recoil only
        _submit(flow, Plan({}))
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))
        self.assertEqual(self._of(tape, ('seat', 0), ('withdraw',)), ['withdraw'])   # one switch, not two

    @quiet
    def test_the_last_one_of_a_side_gives_way_nowhere(self):
        env, plan = self._hurt()
        flow = env.flow
        flow.players[1].alive = [1, 0, 0, 0, 0, 0]
        golisopod = flow.players[1].get_pivot()
        tape = Tape(flow)
        _submit(flow, plan)
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))
        self.assertEqual(self._of(tape, ('mon', 1, 0), ('lost', 'Emergency Exit')), ['lost'])
        self.assertFalse(golisopod.to_give_way)                       # the mark is gone: it gives way nowhere later

    @quiet
    def test_one_that_fainted_of_the_damage_gives_way_nowhere(self):
        env, plan = self._hurt()
        flow = env.flow
        flow.players[1].get_pivot().HP = 1                            # the hit ends it
        tape = Tape(flow)
        _submit(flow, plan)
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (REPLACE, (1,), 1))
        self.assertEqual(self._of(tape, ('mon', 1, 0), ('lost', 'Emergency Exit')), ['lost'])

    @quiet
    def test_one_that_a_later_hit_of_the_move_ended_gives_way_nowhere(self):
        """Golisopod just above half, its Defence at the lowest stage: the first hit of a Triple Kick takes it below
        half (it is marked) and the third ends it.  A mark on a Pokemon that is down when the engine comes to rest
        asks for nothing: only what comes in for it."""
        flow = _battle(KICKER, ESCAPER).flow
        flow.env.rng = Steady()
        _reach(flow, Plan({}), TURN)
        golisopod = flow.players[1].get_pivot()
        golisopod.HP = golisopod.maxHP // 2 + 1
        golisopod.stat_lv['def'] = -6                                 # 7.9 % with the first hit, 50.3 % with the three
        tape = Tape(flow)
        _submit(flow, Plan({0: ['Triple Kick'], 1: ['Splash']}))
        self.assertEqual((golisopod.alive, golisopod.to_give_way), (False, False))
        self.assertEqual((flow.pending.kind, flow.pending.seats), (REPLACE, (1,)))
        self.assertEqual(self._of(tape, ('mon', 1, 0), ('Emergency Exit', 'faint')), ['faint'])

    @quiet
    def test_one_that_was_below_half_already_gives_way_nowhere(self):
        """The ability asks for the hit points to have dropped below half: a Pokemon that was below half
        already and takes damage gives way nowhere."""
        env, plan = self._hurt()
        flow = env.flow
        golisopod = flow.players[1].get_pivot()
        golisopod.HP = golisopod.maxHP * 2 // 5
        tape = Tape(flow)
        _submit(flow, plan)
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))
        self.assertIs(flow.players[1].get_pivot(), golisopod)
        self.assertNotIn('Emergency Exit', [line[1] for line in tape.read()])

    @quiet
    def test_what_comes_in_owes_no_switch(self):
        """A mark is for the Pokemon on the field when the engine comes to rest.  One that carries a mark from
        before (damage marked it and it left the field unseen) gives way nowhere when it comes in."""
        env, plan = self._hurt()
        flow = env.flow
        bench = flow.players[1].pkms[1]
        bench.to_give_way, flow.env.marks = True, flow.env.marks + 1
        _submit(flow, Plan({0: ['Earthquake'], 1: ['switch']}))          # seat 1 gives way to it as its action
        self.assertEqual((flow.pending.kind, flow.pending.seats, flow.round), (TURN, (0, 1), 2))
        self.assertIs(flow.players[1].get_pivot(), bench)
        self.assertFalse(bench.to_give_way)

    @quiet
    def test_the_pivots_are_looked_at_only_when_something_was_marked(self):
        """``_exits_first`` keeps the field's count of the marks it saw last and returns at once when the count
        did not move: a turn in which nothing is marked reads no Pokemon's mark.  (Three comparisons a turn
        instead of three looks.)"""
        class Counted(Pokemon):
            reads = 0

            @property
            def to_give_way(self):
                Counted.reads += 1
                return self._to_give_way

            @to_give_way.setter
            def to_give_way(self, value):
                self._to_give_way = value

        env, plan = self._hurt()
        flow = env.flow
        for player in flow.players:
            for pkm in player.pkms:
                marked = pkm.__dict__.pop('to_give_way')
                pkm.__class__ = Counted
                pkm._to_give_way = marked
        _submit(flow, Plan({0: ['Stealth Rock'], 1: ['Splash']}))    # a turn in which nothing is marked
        self.assertEqual((Counted.reads, flow.pending.kind), (0, TURN))
        _submit(flow, plan)                                           # the Earthquake takes Golisopod below half
        self.assertEqual((flow.pending.kind, flow.pending.seats), (IN_TURN, (1,)))
        self.assertGreater(Counted.reads, 0)


class TheFramesOfANestedMove(unittest.TestCase):
    """U-turn is resolved while the foe still has Pursuit to play, and the U-turn user holds an Eject Button: the
    foe's Pursuit is a move of its own and stops for a switch, and the U-turn stops for one after it.  No game
    reaches it (Pursuit has priority and is played first); the engine keeps the branch, and with it the engine's
    place is a stack of frames, the outermost first."""

    def _stopped(self):
        from data.moves import Moves
        flow = _battle(TURNER, CHASER).flow
        _reach(flow, Plan({}), TURN)
        me, foe = flow.players[0].get_pivot(), flow.players[1].get_pivot()
        me.item = me.base_item = 'Eject Button'
        me.turn, foe.turn, foe.next_move = True, True, Moves['pursuit']
        return flow, me, foe

    @quiet
    def test_the_switches_come_nested_and_in_order(self):
        flow, me, foe = self._stopped()
        utils = flow.utils
        switch = utils.use_move(me, foe, me.move_infos[0], flow.env, flow.players, True)
        self.assertEqual(switch.seat, 0)                              # the Eject Button of the user, hit by the Pursuit
        self.assertEqual([type(frame).__name__ for frame in switch.frames],
                         ['AbilityBack', 'PursuitTail', 'AbilityBack', 'MoveFrame'])
        self.assertEqual(switch.frames[-1].user, foe)                 # the inner move is the foe's Pursuit
        met = []
        while switch is not None:                                     # the first living place of the bench comes in
            met.append((switch.seat, [player.pivot for player in flow.players]))
            player = flow.players[switch.seat]
            place = Plan._place(player)
            utils.check_switch(flow.env, [player, flow.players[1 - player.pid]],
                               [{'type': ActionType.Switch, 'item': place}, None], check=False)
            switch = switch.go(utils)
        self.assertEqual(met, [(0, [0, 0]), (0, [1, 0])])              # Eject Button, then U-turn itself
        self.assertEqual([player.pivot for player in flow.players], [0, 0])   # the first place switched to was 1, the next 0
        self.assertIsNone(me.item)
        self.assertEqual((me.ability, me.current_ability), ('Inner Focus', 'Inner Focus'))

    @quiet
    def test_declined_the_engine_goes_on_and_asks_for_the_next(self):
        flow, me, foe = self._stopped()
        switch = flow.utils.use_move(me, foe, me.move_infos[0], flow.env, flow.players, True)
        met = []
        while switch is not None:                                     # nobody switches
            met.append(switch.seat)
            switch = switch.go(flow.utils)
        self.assertEqual(met, [0, 0])
        self.assertEqual([player.pivot for player in flow.players], [0, 0])
        self.assertIsNone(me.item)
        self.assertEqual(me.ability, 'Inner Focus')




class ABattleTakenOverWhereItStands(unittest.TestCase):
    """The strategy AI's simulations take a battle over where it stands (``TurnFlow.resume``): from the seats, the field
    and the round of a battle that waits for the actions of a turn, a flow of its own plays that turn as the battle's own
    flow does -- a switch the engine forces inside the turn answered through ``submit``, a replacement after a faint, the
    end of the turn -- and stands where it stands.  (``ai.smart_ai.sim.simulated_battle`` does this for a field and seats
    the AI made; here the field and the seats are a copy of a real battle, so that there is something to compare with.)"""

    @staticmethod
    def _half(flow):
        """The seat 1's active is one point above half: the next hit makes it give way (Emergency Exit)."""
        pivot = flow.players[1].get_pivot()
        pivot.HP = pivot.maxHP // 2 + 1

    @staticmethod
    def _last_one(flow):
        """Seat 1 has its active left alone: the next knockout ends the battle."""
        player = flow.players[1]
        for pkm in player.pkms[1:]:
            pkm.HP, pkm.alive = 0, False
        player.alive = [True] + [False] * 5

    # name, the teams, what is set up by hand, the moves of the plan, the requests met in the turn (None: not looked)
    CASES = (
        ('an ordinary turn', SWEEPER, FODDER, None, {0: ['Ice Shard', 'Superpower'], 1: ['Splash', 'Tackle']},
         [(TURN, (0, 1)), (TURN, (0, 1))]),
        ('U-turn', TURNER, FODDER, None, {0: ['U-turn'], 1: ['Splash']},
         [(TURN, (0, 1)), (IN_TURN, (0,)), (TURN, (0, 1))]),
        ('Roar', ROARER, FODDER, None, {0: ['Roar'], 1: ['Splash']},
         [(TURN, (0, 1)), (IN_TURN, (1,)), (TURN, (0, 1))]),
        ('Pursuit on a seat that switches out and holds an Eject Button', CHASER, EJECT, None,
         {0: ['Pursuit'], 1: ['switch']}, [(TURN, (0, 1)), (IN_TURN, (1,)), (TURN, (0, 1))]),
        ('one replacement', SWEEPER, FODDER, None, {0: ['Earthquake'], 1: ['Splash']},
         [(TURN, (0, 1)), (REPLACE, (1,)), (TURN, (0, 1))]),
        ('Explosion', BOOMER, FODDER, None, {0: ['Explosion'], 1: ['Splash']}, None),
        ('Emergency Exit', SWEEPER, ESCAPER, _half, {0: ['Earthquake'], 1: ['Splash']},
         [(TURN, (0, 1)), (IN_TURN, (1,)), (TURN, (0, 1))]),
        ('the last turn of the battle', SWEEPER, FODDER, _last_one, {0: ['Earthquake'], 1: ['Splash']},
         [(TURN, (0, 1)), None]),
    )

    @staticmethod
    def _one_round(flow, in_turn, plan):
        """The turn ``flow`` waits for, played twice: by the battle itself and by a flow that took a copy of it over where
        it stood.  Both have the same generator (``Steady``) and the same answers, made on the battle's state: at a request
        inside the turn the place ``in_turn`` names for the seat, anywhere else what the plan says.  Returns ``(the
        battle's, the other's)``: per stop the request, the events since the stop before and everything the engine keeps;
        at the end what each waits for, whether it is over, and the round."""
        copy = flow.clone()
        taken = turn_mod.TurnFlow(copy.game, copy.env, list(copy.players), utils=copy.utils)
        taken.resume()
        flows, out, cursor = (flow, taken), ([], []), []
        for f in flows:
            f.env.rng = Steady()
            cursor.append((len(f.log.turns), len(f.log.turn)))
        for stop in range(12):                                    # a turn with every request it can hold
            for i, f in enumerate(flows):
                events, cursor[i] = since(f.log, cursor[i])
                request = f.pending
                out[i].append((None if request is None else (request.kind, request.seats), _freeze(events),
                               _picture(f, with_flow=False)))
            if stop and (flow.pending is None or flow.pending.kind == TURN):
                break                                             # the turn is over: the next one is waited for, or nothing is
            answers = {}
            for pid in flow.pending.seats:
                answers[pid] = ({'type': ActionType.Switch, 'item': in_turn[pid]} if flow.pending.kind == IN_TURN
                                else plan.action(flow, pid))
            for f in flows:
                f.submit(dict((pid, dict(action)) for pid, action in answers.items()), f.pending.id)
        for i, f in enumerate(flows):
            out[i].append((None if f.pending is None else (f.pending.kind, f.pending.seats), f.done, f.game.Round))
        return out

    @quiet
    def test_it_stands_at_the_request_of_the_turn_and_changes_nothing_getting_there(self):
        flow = _battle(SWEEPER, FODDER).flow
        _reach(flow, Plan({}), TURN)
        copy = flow.clone()
        before = _picture(copy)
        taken = turn_mod.TurnFlow(copy.game, copy.env, list(copy.players), utils=copy.utils)
        self.assertIsNone(taken.pending)
        taken.resume()
        self.assertEqual((taken.pending.kind, taken.pending.seats), (TURN, (0, 1)))
        self.assertEqual((taken.round, taken.done, taken.game.Round), (flow.round, False, flow.game.Round))
        self.assertEqual(_picture(copy), before)

    @quiet
    def test_the_turn_it_plays_is_the_battle_s_own_turn(self):
        for name, sheet_a, sheet_b, set_up, moves, kinds in self.CASES:
            with self.subTest(name):
                flow = _battle(sheet_a, sheet_b).flow
                _reach(flow, Plan({}), TURN)
                if set_up is not None:
                    set_up(flow)
                mine, its = self._one_round(flow, {0: 2, 1: 3}, Plan(moves))
                self.assertEqual(mine, its)
                met = [stop[0] for stop in mine[:-1]]
                self.assertEqual(met[0], (TURN, (0, 1)))
                if kinds is not None:
                    self.assertEqual(met, kinds)
                if name == 'the last turn of the battle':
                    self.assertEqual(mine[-1], (None, True, 2))     # nothing is waited for; the round was counted


class WrittenOnce(unittest.TestCase):
    """What the shape of the code promises."""

    @staticmethod
    def _tree(path):
        return ast.parse(inspect.getsource(__import__(path, fromlist=['*'])))

    def test_the_position_of_a_battle_is_never_kept_by_a_generator(self):
        for path in ('engine.turn', 'ai.neural.env', 'main.utils'):
            tree = self._tree(path)
            self.assertFalse([node for node in ast.walk(tree) if isinstance(node, (ast.Yield, ast.YieldFrom))], path)
        tree = self._tree('engine.turn')
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertFalse(imported & {'threading', 'time', 'socket', 'queue', 'asyncio'}, imported)
        self.assertNotIn('sleep', {node.func.id for node in ast.walk(tree)
                                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)})

    def test_nothing_of_the_engine_calls_the_game_back_for_a_switch(self):
        """Every switch is a request the flow stops for: no function of the engine's files calls ``call_switch``,
        and neither the ``Game`` nor the game of a copy has one.  (``Utils.step_turn``, the shell by which a
        driver that waited -- once the simulations of the strategy AI, last the tests of the engine -- served
        the switches of a turn it played through, is gone.)  Emergency Exit, the last call back, marks the
        Pokemon (``to_give_way``) and the flow asks."""
        asking = {}
        for path in ENGINE_FILES:
            for node in ast.walk(self._tree(path[:-3].replace('/', '.'))):
                if isinstance(node, ast.FunctionDef) and any(
                        isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and call.func.attr == 'call_switch' for call in ast.walk(node)):
                    asking.setdefault(path, []).append(node.name)
        self.assertEqual(asking, {})
        tree = self._tree('main.game')
        game = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Game')
        self.assertNotIn('call_switch', [method.name for method in game.body if isinstance(method, ast.FunctionDef)])
        self.assertFalse(hasattr(turn_mod._Shell(), 'call_switch'))
        damage = next(node for node in ast.walk(self._tree('engine.mon'))
                      if isinstance(node, ast.FunctionDef) and node.name == 'damage')
        self.assertIn('to_give_way', {target.attr for target in ast.walk(damage)
                                      if isinstance(target, ast.Attribute) and isinstance(target.ctx, ast.Store)})
        utils = self._tree('main.utils')
        handed_back = [node for node in ast.walk(utils) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                       and node.func.id in ('Switch', 'UsersOwn')]
        self.assertGreaterEqual(len(handed_back), 5)

    def _attributes_read(self, receivers):
        """``attribute`` names read off whatever ``receivers`` names in the engine's files."""
        out = set()
        for path in ENGINE_FILES:
            for node in ast.walk(self._tree(path[:-3].replace('/', '.'))):
                if isinstance(node, ast.Attribute) and receivers(node.value):
                    out.add(node.attr)
        return out

    def test_the_engine_reads_of_a_player_what_a_copy_gives_it(self):
        def of_a_player(node):
            if isinstance(node, ast.Name):
                return node.id == 'player'
            if isinstance(node, ast.Attribute):
                return node.attr == 'player'
            if isinstance(node, ast.Subscript):                # ``players[...]`` or ``self.players[...]``
                return isinstance(node.value, ast.Name) and node.value.id == 'players' \
                    or isinstance(node.value, ast.Attribute) and node.value.attr == 'players'
            return False
        read = self._attributes_read(of_a_player)
        self.assertTrue(read <= set(OF_A_PLAYER) | set(METHODS_OF_A_PLAYER),
                        'the engine reads of a player what a copy does not carry: %s' % sorted(read - set(OF_A_PLAYER) - set(METHODS_OF_A_PLAYER)))

    def test_the_game_of_a_copy_has_what_the_engine_touches_of_a_game(self):
        def of_a_game(node):
            return isinstance(node, ast.Name) and node.id == 'game' or isinstance(node, ast.Attribute) and node.attr == 'game'
        read = self._attributes_read(of_a_game) - {'send', 'force_end'}      # the threads of the seats', not the engine's
        shell = turn_mod._Shell()
        for name in sorted(read):
            self.assertTrue(hasattr(shell, name), 'the game of a copy lacks %r' % name)


THE_TURNS = ('match_up', 'check_switch', 'finish_turn', 'switch', 'switch_on', 'use_move', 'step',
             'step_print')


def _wait_until(condition, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()



class TheThreadedGame(unittest.TestCase):
    """``Game.mainloop`` drives the flow (``Game._play``): it asks its players as it always did (a signal to each
    player's thread, then a wait for what the seat hands in) and gives the answers to the flow.  So for the same
    teams, the same seed and the same actions the threaded game logs what the training environment logs when it
    drives the flow itself."""

    @quiet
    def test_same_teams_seed_and_actions_the_threaded_game_and_the_env_log_the_same(self):
        """The seats of the threaded game play the actions the env took (``play_threaded`` of the equivalence
        tool); at every decision point what each seat is asked, what it sees, what it may do, what happened and
        what it did are compared, and how the game ended."""
        jobs, config = E._scenario_jobs(os.path.join(ROOT, 'tests', 'equivalence_scenarios.json'))
        compared, records = [], {}
        for name, job in zip(config['scenarios'], jobs):
            record = E.play_env(job)
            if record['final']['outcome'] != 'decided':
                continue        # a seat that handed in nothing or crashed, or the round limit (the threaded game has none)
            records[name] = record
            played = E.play_threaded(record, job)
            found = E.compare_game({'points': record['points'], 'final': dict(record['final'], rounds=None)},
                                   dict(played, final=dict(played['final'], rounds=None)))
            self.assertIsNone(found, '%s: %s' % (name, found))
            self.assertEqual(played['final']['rounds'], record['final']['rounds'], name)
            compared.append(name)
        self.assertEqual(compared, ['both_in_turn', 'both_replacement', 'forced_by_foe', 'hazard_faint', 'mega_z',
                                    'several_pauses', 'short_game', 'smart', 'struggle', 'u_turn', 'voluntary_switch'])
        asked = [point['kind'] for record in records.values() for point in record['points']]
        self.assertGreaterEqual(asked.count('in_turn'), 10)              # switches forced inside a turn are among them
        self.assertGreaterEqual(asked.count('switch'), 10)               # and replacements

    @quiet
    def test_the_same_when_emergency_exit_sends_a_pokemon_out(self):
        """Golisopod is hit below half in the first turn: the flow asks its seat for the Pokemon that comes in
        (as it does for U-turn), the thread of the battle asks the seat's thread, and what is logged is what
        the env logs with the same answers."""
        job = E.job_of(*EXIT_JOB)
        record = E.play_env(job)
        exits = [point for point in record['points'] if point['kind'] == 'in_turn'
                 and any(event.get('event') == 'Emergency Exit' for event in point['events'])]
        self.assertEqual((record['final']['outcome'], len(exits), exits[0]['round'], exits[0]['pid']), ('decided', 9, 1, 1))
        played = E.play_threaded(record, job)
        found = E.compare_game({'points': record['points'], 'final': dict(record['final'], rounds=None)},
                               dict(played, final=dict(played['final'], rounds=None)))
        self.assertIsNone(found, found)
        self.assertEqual(played['final']['rounds'], record['final']['rounds'])

    def test_nothing_of_the_turns_is_played_in_the_game(self):
        """The turns are the flow's: ``Game.mainloop`` and what it calls ask for answers and hand them in.  Of
        the turns ``main/game.py`` plays nothing itself (it used to answer one switch by a call back,
        Emergency Exit: that is a request now too)."""
        tree = ast.parse(inspect.getsource(main_game))
        game = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Game')
        played = ['%s: self.%s.%s' % (method.name, call.func.value.attr, call.func.attr)
                  for method in game.body if isinstance(method, ast.FunctionDef)
                  for call in ast.walk(method)
                  if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                  and isinstance(call.func.value, ast.Attribute) and isinstance(call.func.value.value, ast.Name)
                  and call.func.value.value.id == 'self' and call.func.value.attr in ('utils', 'env', 'log')
                  and call.func.attr in THE_TURNS]
        self.assertEqual(played, [])

    @quiet
    def test_the_answers_are_handed_to_the_flow_in_the_order_the_seats_gave_them(self):
        """The order is the seats' (the threads wake as they wake), not the flow's to choose: seat 1 answers
        first here, so it is first in what the game hands in."""
        game = main_game.Game(mode='online')                 # no players of its own, no thread started
        handed = []

        class Seat(object):
            def __init__(self, pid, after):
                self.pid, self.after, self.answered = pid, after, False

            def signal(self, sign):
                thread = threading.Thread(target=self.answer)
                thread.start()

            def answer(self):
                while self.after is not None and not self.after.answered:
                    time.sleep(0.001)
                self.answered = True
                game.send(self.pid, {'type': ActionType.Switch, 'item': self.pid})

        first, late = Seat(1, None), Seat(0, None)
        late.after = first                                     # seat 0 waits for seat 1's answer
        game.players = [late, first]

        class Asking(object):
            """A flow that waits for the leads."""
            pending, done = turn_mod.Request(LEAD, (0, 1), 1), False

            def submit(self, actions, request_id=None):
                handed.append((list(actions), request_id))
                self.pending, self.done = None, True

        game._play(Asking(), [0, 0], 0)
        self.assertEqual(handed, [([1, 0], 1)])

    def test_a_game_ended_between_two_rounds_is_not_taken_into_another(self):
        """The battle is over for this game (a window that closed, the server stopped): when the flow stopped
        between two rounds the game does not open the next one for it."""
        game = main_game.Game(mode='online')

        class BetweenTwoRounds(object):
            done, pending, opened = False, None, 0

            def next_round(self):
                self.opened += 1

        flow = BetweenTwoRounds()
        game.status = main_game.END
        self.assertTrue(game._play(flow, [0, 0], 0))
        self.assertEqual(flow.opened, 0)

    @staticmethod
    def _within(seconds, call):
        """What ``call`` returns, in a thread of its own, within ``seconds``; ``'<still waiting>'`` when it does not
        return (a game that waits for a seat it never asked is what these guard against)."""
        out = []
        thread = threading.Thread(target=lambda: out.append(call()))
        thread.daemon = True
        thread.start()
        thread.join(seconds)
        return out[0] if out else '<still waiting>'

    def test_each_seat_of_the_request_is_asked_as_the_request_says(self):
        """The leads and the replacements are asked for with ``Signal.Switch``, the actions of a turn with
        ``Signal.Move``: every seat of the request, and nobody else."""
        game = main_game.Game(mode='online')
        asked = []
        switch = {'type': ActionType.Switch, 'item': 0}
        move = {'type': ActionType.Common, 'item': 0}

        class Seat(object):
            def __init__(self, pid, action):
                self.pid, self.action = pid, action

            def signal(self, sign):
                asked.append((self.pid, sign))
                game.send(self.pid, self.action)

        for kind, seats, action, sign in ((LEAD, (0, 1), switch, Signal.Switch), (REPLACE, (1,), switch, Signal.Switch),
                                          (TURN, (0, 1), move, Signal.Move)):
            game.reset_round()
            game.players = [Seat(0, action), Seat(1, action)]
            del asked[:]
            out = self._within(5, lambda: game._asked(turn_mod.Request(kind, seats, 1)))
            self.assertEqual((asked, out), ([(pid, sign) for pid in seats], dict((pid, action) for pid in seats)))

    def _asking_for_the_leads(self, game, seats, end_after=None):
        """``Game._play`` on a flow that waits for the leads, with stub seats: what it returned and what was
        finalized.  With ``end_after`` the game is ended from outside that many seconds into the wait."""
        finalized = []
        game._finalize_aborted_round = lambda win_loss, game_id: finalized.append((win_loss, game_id))
        game.players = seats
        if end_after is not None:
            ender = threading.Timer(end_after, setattr, args=(game, 'end', True))
            ender.daemon = True
            ender.start()
            self.addCleanup(ender.cancel)

        class Asking(object):
            """A flow that waits for the leads."""
            pending, done = turn_mod.Request(LEAD, (0, 1), 1), False

        game.reset_round()
        return self._within(5, lambda: game._play(Asking(), [0, 0], 7)), finalized

    def test_a_seat_that_hands_in_nothing_ends_the_game(self):
        """A player's thread that has nothing to hand in (it ended, or failed) ends the game: the wait for the
        answers is given up and the round is finalized as aborted."""
        game = main_game.Game(mode='online')

        class Seat(object):
            def __init__(self, pid, action):
                self.pid, self.action = pid, action

            def signal(self, sign):
                game.send(self.pid, self.action)

        played, finalized = self._asking_for_the_leads(
            game, [Seat(0, {'type': ActionType.Switch, 'item': 0}), Seat(1, None)])
        self.assertEqual((played, finalized, game.end), (False, [([0, 0], 7)], True))

    def test_the_wait_for_answers_ends_once_the_game_is_ended(self):
        """The game is ended from outside while it waits for answers (a window that closed, the server stopped):
        the seats' threads hand nothing in then, and the wait ends all the same."""
        game = main_game.Game(mode='online')

        class Silent(object):
            def __init__(self, pid):
                self.pid = pid

            def signal(self, sign):
                pass

        played, finalized = self._asking_for_the_leads(game, [Silent(0), Silent(1)], end_after=0.3)
        self.assertEqual((played, finalized), (False, [([0, 0], 7)]))

    @quiet
    def test_the_game_opens_each_round_itself(self):
        """Between two rounds the flow stops (``stop_between_rounds``): whether the battle goes on is the game's to
        decide, and it opens the next round (``TurnFlow.next_round``), once a round.  With the flag off the flow
        would go from one round to the next by itself and nothing would show it today: the game ended from
        outside would be seen a moment later, with the same result.  This holds the contract."""
        opened = []
        real = main_game.TurnFlow

        class Counting(real):
            def next_round(self):
                opened.append(self.round)
                real.next_round(self)

        jobs, config = E._scenario_jobs(os.path.join(ROOT, 'tests', 'equivalence_scenarios.json'))
        job = jobs[config['scenarios'].index('short_game')]
        record = E.play_env(job)
        self.assertEqual(record['final']['outcome'], 'decided')
        saved, main_game.TurnFlow = main_game.TurnFlow, Counting
        try:
            played = E.play_threaded(record, job)
        finally:
            main_game.TurnFlow = saved
        self.assertEqual(opened, list(range(1, played['final']['rounds'])))   # a round a time, the first included

    @quiet
    def test_a_switch_asked_for_inside_a_turn_is_not_waited_for_once_the_battle_is_over(self):
        """The flow asks for a switch inside the turn (U-turn and the like) and the game waits for the seat's
        thread.  When the battle is given up meanwhile, the seat hands nothing in: the game must stop waiting."""
        game = main_game.Game(mode='test', ai_level='random')   # the players' threads are never started
        game.log.set_latency(0)
        asked, back = [], threading.Event()

        def asked_for(sign):
            asked.append(sign)
        for player in game.players:
            player.signal = asked_for                           # nobody answers
        game.status = main_game.START

        def ask():
            game._switch_in_turn(0)
            back.set()
        threading.Thread(target=ask, daemon=True).start()
        self.assertTrue(_wait_until(lambda: asked == [Signal.Switch_in_turn]), 'the seat was not asked')
        self.assertFalse(back.wait(0.2), 'the game did not wait for the switch')
        game.surrender(1)                                       # the other seat gives up meanwhile
        self.assertTrue(back.wait(5), "the battle's thread still waits for the switch")


class AZMoveIsConvertedOnce(unittest.TestCase):
    """A player hands a Z move in as the move it is made from; the strategy AI's simulations hand theirs in
    converted.  However the action comes to the flow (``submit``: the one way of every driver now), the Z move
    is played as the Z move, once (a damaging one converted twice would be a harder move still), and the
    caller's action is not rewritten."""

    @quiet
    def test_by_submit_raw_or_converted(self):
        flow = _battle(Z_USER, FODDER).flow
        _reach(flow, Plan({}), TURN)
        pivot = flow.players[0].get_pivot()                              # holds a Normalium Z
        foe = {'type': ActionType.Common, 'item': 1}
        assert flow.players[1].check_valid_action(foe)

        def logged(action):
            """The events of one turn: ``action`` for seat 0, by ``submit``."""
            other = flow.clone()
            tape = Tape(other)
            other.submit({0: dict(action), 1: dict(foe)})
            return tape.read()

        def mine(events):
            """The Z move of the user and what it did to the user."""
            return [(event, val) for actor, event, target, val, type_ in events
                    if actor == ('mon', 0, 0) and event in ('zmove', '+3')]

        def theirs(events):
            """What the foe lost."""
            return [val for actor, event, target, val, type_ in events if actor == ('mon', 1, 0) and event == 'lost']

        for move_id, boost in ((0, [('+3', 'Atk')]), (1, [])):            # Z-Splash (a status move), Z-Tackle
            move = pivot.move_infos[move_id]
            raw = {'type': ActionType.Z_Move, 'item': move}
            converted = {'type': ActionType.Z_Move, 'item': gen_z_move(move)}
            ways = dict((kind, logged(action)) for kind, action in (('raw', raw), ('converted', converted)))
            for kind, events in ways.items():
                self.assertEqual(mine(events), [('zmove', 0)] + boost, (move['name'], kind))
            self.assertEqual(repr(theirs(ways['raw'])), repr(theirs(ways['converted'])), move['name'])   # one damage
            self.assertEqual(bool(theirs(ways['raw'])), not boost, move['name'])   # Tackle hits, Splash does not
            plain = logged({'type': ActionType.Common, 'item': move})
            self.assertEqual(mine(plain), [], move['name'])                                 # no Z move without the Z
            self.assertEqual(bool(theirs(plain)), not boost, move['name'])
        self.assertIs(raw['item'], move)                                   # the caller's action is not rewritten
