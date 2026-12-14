"""The old AIs against the way they were: Alpha (``lib/tool.py``) and Beta (``lib/tool2.py``) score a move through
the engine's queries since stage 3 of the architecture refactor; ``tests/old_ai_scoring.py`` keeps the formula each
kept before, verbatim.

Run from the repository root::

    python -m unittest tests.test_old_ai_queries -v

What they hold, on what the seats were asked on in seeded games of preset teams (every move of every Pokemon of
the seat against every Pokemon of the other side, and the other way round for Beta, which asks what the foe would
do):

* With every declared difference (``DECLARED``) turned off, the score of today is the score of the way it was, to
  the last digit.  So the list is the whole of what changed in the scores.
* Every difference between the two scores lies under one of the declared differences, or under a combination of
  them; nothing under none.  The same for whether a move can reach its target (``REACH``).
* A decision is the same, with the generator in the same state, whenever nothing the AI rates differs.
* What an AI keeps of its asks during a decision (``views.OfThisDecision``) is what a direct ask answers, and the
  decision is the same when nothing is kept.

A difference is said to lie under a declared difference when turning that one off (``rated`` with it in ``off``)
makes the new score the old one; under a combination when no one of them does but a set of them does.
"""
import contextlib
import copy
import io
import math
import os
import random
import sys
import unittest
from collections import Counter, OrderedDict, namedtuple
from contextlib import ExitStack
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                # noqa: E402
from engine import queries                                                  # noqa: E402
from engine.observe import UNREVEALED                                        # noqa: E402
from lib import tool, tool2, views                                           # noqa: E402
from lib.const import mega_stones, memories, plates                          # noqa: E402
from lib.functions import move_to_key, pkm_to_key                            # noqa: E402
from tests import old_ai_scoring as old                                      # noqa: E402

# The differences the refactor declared.  Each is turned off below by making the new way compute what the old one
# did (``rated`` and ``reaches`` with the name in ``off``).
DECLARED = OrderedDict((
    ('weather', 'the weather counts now: it was compared with its name, as a dictionary, so the sun, the rain, '
                'the sandstorm and the hail never did'),
    ('terrain', 'the terrain counts now: it was compared with its name, as a dictionary, so it never did'),
    ('sports', 'Mud Sport and Water Sport count when they are up: they were always up, halving every Electric and '
               'every Fire move'),
    ('screens', 'the screens are read on the side of the Pokemon that is hit: they were read on the side of the '
                'attacker'),
    ('knock_off', 'Knock Off is stronger only when the other side is known to hold an item: its item is never told, '
                  'and Knock Off was always stronger'),
    ('weight_moves', 'Low Kick, Grass Knot, Heavy Slam and Heat Crash go by weight: the first two had their base '
                     'power, the other two 120'),
    ('triple', 'Triple Kick and Triple Axel are rated as one hit: they were rated as six'),
    ('fixed', 'Counter, Mirror Coat, the one-hit KOs and Guardian of Alola are rated by their damage: 0 for Counter '
              'and Mirror Coat (nothing has hit yet when the AI decides), the whole HP of the target for a one-hit '
              'KO; they were rated by the formula with a base power of 0'),
    ('other_stats', "the stats of a Pokemon of the other side are worked out as the engine works a Pokemon's: its "
                    'Speed halved by paralysis, Tangled Feet, Unburden, Wonder Room, an item out of force under Magic '
                    'Room, with Klutz or Embargo, a berry under Unnerve; and cut to whole numbers -- whether it is the '
                    'one hit or, for Beta, the one hitting'),
    ('user_item', "the item of the AI's own Pokemon is asked of the engine: it is out of force under Magic Room, "
                  'with Klutz or Embargo, a berry under Unnerve (and Acrobatics doubles then)'),
    ('fraction_twice', "Beta took the fraction of the HP that is seen twice over for Endeavor and Nature's Madness "
                       '(the HP it had estimated for the target already held it), so a hurt target was taken for '
                       "better protected than it was"),
    ('zero_bp', 'R6-a (#44): zero-BP moves (Super Fang, Flail, Reversal, Wring Out, Crush Grip, Punishment, '
                'Frustration, Beat Up) now compute their true Gen 7 power/fixed damage instead of 0 BP'),
    ('ignore_defensive', 'R6-a (#46): ignoreDefensive moves (Sacred Sword, Chip Away, Darkest Lariat) ignore target '
                         'defensive stat stages'),
))
REACH = OrderedDict((
    ('smackdown', 'a Flying Pokemon is safe from Ground unless Smack Down brought it down: it was safe only when '
                  'Smack Down had brought it down'),
    ('weather', 'primal weather (Desolate Land / Primordial Sea) turns away damaging Water / Fire moves'),
))
ALL = tuple(DECLARED)
EVERYTHING = {tool: tuple(name for name in ALL if name != 'fraction_twice'), tool2: ALL}     # what each AI declares
POWER, FIXED_DAMAGE, ATTACK_DEFENSE = queries.power, queries.fixed_damage, queries.attack_defense
LOW_KICKS, HEAVY_SLAMS = ('Low Kick', 'Grass Knot'), ('Heavy Slam', 'Heat Crash')
TRIPLE = ('Triple Kick', 'Triple Axel')
FIXED_BY_NAME = ('Counter', 'Mirror Coat', 'Guardian of Alola')
ZERO_BP_POWER = ('Flail', 'Reversal', 'Wring Out', 'Crush Grip', 'Punishment', 'Frustration', 'Beat Up')
ZERO_BP_FIXED = ('Super Fang',)
BY_SPEED = ('Electro Ball', 'Gyro Ball')
BY_THE_FRACTION = ('Endeavor', "Nature's Madness")
STATS = ('atk', 'def', 'spa', 'spd', 'spe')              # the keys the old way gave a stat, and the slot of a view
ON_THE_VIEW = dict(zip(STATS, ('Atk', 'Def', 'Satk', 'Sdef', 'Spe')))
DRAWN_FROM = random.Random(20261204).getstate()       # every decision is drawn from the generator in this state
# games of preset teams whose decision points are the states compared on: (the seed, the two preset teams).  The
# first six are of teams Beta can play (every species of theirs is in the usage statistics: 40 of the 500 presets,
# all of them OU -- pending issue 76 says why), chosen for what they hold: screens, the sand, Heavy Slam, Light
# Metal, Endeavor and Nature's Madness, the terrains.  The others are for Alpha alone: other tiers, rain, sun,
# Low Kick, Counter.
GAMES = ((11, 136, 12), (12, 26, 11), (13, 27, 20), (14, 66, 76), (15, 16, 138), (16, 137, 71),
         (17, 1, 60), (18, 90, 153), (19, 200, 260), (20, 300, 392), (21, 420, 480), (22, 15, 134))
STRIDE = 1                                           # every decision point of them is compared
STATES = None

Pair = namedtuple('Pair', 'user_old target_old user_new target_new stats_of_target stats_of_user mine foe beta')
# a user and a target: the dictionaries the old way is given, those the new way is given, the stats the old way gave
# the target and the user (None for a Pokemon of the seat itself: the observation gives its stats), the two views,
# and whether the AI is Beta


def _close(a, b):
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


class _ScreensOfTheAttacker(object):
    """A field whose side conditions are always the attacker's: the way the old AIs read them."""

    def __init__(self, field, pid):
        self._field, self._pid = field, pid

    def __getattr__(self, name):
        return getattr(self._field, name)

    def get_sidecond(self, pkm):
        return self._field.sides[self._pid]


def _knockoff_as_it_was(base_fn):
    def wrapped(user, target, move, last):
        if move['name'] == 'Knock Off':
            if (target.item and target.item not in mega_stones
                    and not (target.name == 'Arceus' and target.item in plates)
                    and not (target.name == 'Silvally' and target.item in memories)
                    and 'ium Z' not in target.item
                    and not target.vstatus['substitute']):
                return move['basePower'] * 1.5
            return move['basePower']
        return base_fn(user, target, move, last)
    return wrapped


def _zero_bp_power_as_it_was(base_fn):
    def wrapped(user, target, move, last):
        if move['name'] in ZERO_BP_POWER:
            return move['basePower']
        return base_fn(user, target, move, last)
    return wrapped


def _zero_bp_fixed_as_it_was(base_fn):
    def wrapped(user, target, move):
        if move['name'] in ZERO_BP_FIXED:
            return None
        return base_fn(user, target, move)
    return wrapped


def _attack_defense_as_it_was(user, target, move, crit=False):
    if 'ignoreDefensive' in move:
        move = {k: v for k, v in move.items() if k != 'ignoreDefensive'}
    return ATTACK_DEFENSE(user, target, move, crit=crit)


def _power_as_it_was(user, target, move, last):
    power = POWER(user, target, move, last)
    if move['name'] in LOW_KICKS:
        return move['basePower']
    if move['name'] in HEAVY_SLAMS:
        return 120
    return power


def _fixed_as_it_was(user, target, move):
    if 'damage' in move:
        return user.lv if move['damage'] == 'level' else int(move['damage'])
    if move['name'] == 'Endeavor':
        return target.HP - user.HP
    if move['name'] == "Nature's Madness":
        return max(target.HP // 2, 1)
    return None


def _fixed_with_the_fraction_twice(fraction):
    """``fixed_damage`` as Beta had it: the HP of the target taken as the fraction seen of an HP that already held
    it."""
    def fixed(user, target, move):
        if 'damage' in move:
            return user.lv if move['damage'] == 'level' else int(move['damage'])
        if move['name'] == 'Endeavor':
            return target.HP * fraction - user.HP
        if move['name'] == "Nature's Madness":
            return max(target.HP * fraction // 2, 1)
        return None
    return fixed


def _immune_to_ground_as_it_was(pkm, env):
    # the old copy, which had lost the ``not`` before Smack Down
    return bool(pkm.vstatus['smackdown']) and 'Flying' in pkm.attr and not pkm.vstatus['roost'] or \
        pkm.ability == 'Levitate' or pkm.item == 'Air Balloon' or pkm.vstatus['magnetrise'] or \
        pkm.vstatus['telekinesis'] or env.pseudo_weather['gravity']


def views_of(pair, env):
    """The user, the target and the field as the AI sees them now: built afresh each time (``rated`` writes on
    them to turn a declared difference off)."""
    target = pair.target_new
    raw = None if 'raw' in target or 'maxhp' in target else tool.gen_stats(target)
    return views.ask(pair.user_new, target, env, raw)


def rated(pair, move, env, off=()):
    """What an AI rates ``move`` at, as it does now, with the declared differences in ``off`` made as they were.
    With none off it is what its ``calc_dmg`` answers."""
    mine, foe, field = views_of(pair, env)
    if 'other_stats' in off:
        for stat in STATS:
            if pair.stats_of_target is not None:
                setattr(foe, ON_THE_VIEW[stat], pair.stats_of_target[stat])
            if pair.stats_of_user is not None:
                setattr(mine, ON_THE_VIEW[stat], pair.stats_of_user[stat])
    if 'user_item' in off:
        mine.item = mine.base_item
    if 'knock_off' in off and foe.item is None and pair.target_old.get('item') == UNREVEALED and pair.stats_of_target is not None:
        foe.item = UNREVEALED          # the other side's item is never told: the old way found that, not nothing
    if 'triple' in off and move['name'] in TRIPLE:
        mine.multi_count = math.log2(6)
    if 'weather' in off:
        field.weather = None
    if 'terrain' in off:
        field.terrain = None
    if 'sports' in off:
        field.pseudo_weather = dict(field.pseudo_weather, mudsport=1, watersport=1)
    with ExitStack() as stack:
        power_fn = _power_as_it_was if 'weight_moves' in off else POWER
        if 'knock_off' in off:
            power_fn = _knockoff_as_it_was(power_fn)
        if 'zero_bp' in off:
            power_fn = _zero_bp_power_as_it_was(power_fn)
        if power_fn is not POWER:
            stack.enter_context(mock.patch.object(queries, 'power', power_fn))
        fixed_fn = FIXED_DAMAGE
        if 'fraction_twice' in off:
            fixed_fn = _fixed_with_the_fraction_twice(pair.target_new['hp_perc'])
        elif 'fixed' in off:
            fixed_fn = _fixed_as_it_was
        if 'zero_bp' in off:
            fixed_fn = _zero_bp_fixed_as_it_was(fixed_fn)
        if fixed_fn is not FIXED_DAMAGE:
            stack.enter_context(mock.patch.object(queries, 'fixed_damage', fixed_fn))
        if 'ignore_defensive' in off:
            stack.enter_context(mock.patch.object(queries, 'attack_defense', _attack_defense_as_it_was))
        asked = queries.damage(mine, foe, move, _ScreensOfTheAttacker(field, mine.pid) if 'screens' in off else field, False)
    if asked.fixed is not None:
        return asked.fixed
    return asked.before * asked.stab * asked.type_buff * asked.other


def reaches(pair, move, env, off=()):
    """Whether the move can reach its target, as the AI says now, with ``off`` as it was."""
    mine, foe, _ = views_of(pair, env)
    field = views.Field(env)
    if 'weather' in off:
        field.weather = None
    with ExitStack() as stack:
        if 'smackdown' in off:
            stack.enter_context(mock.patch.object(queries, 'imm_ground', _immune_to_ground_as_it_was))
        return queries.turned_away(mine, foe, move, field) is None


def could_matter(pair, move, field):
    """The declared differences that can make a difference for this move here -- by what the state holds, so that
    the others are not asked.  A superset of those that do: what they are is decided by asking."""
    mine, foe = pair.mine, pair.foe
    name, category = move['name'], move['category']
    could = []
    if field.weather is not None:
        could.append('weather')
    if field.terrain is not None:
        could.append('terrain')
    if move['type'] in ('Electric', 'Fire'):
        could.append('sports')
    if mine.ability != 'Infiltrator' and name != 'ConfusionHit':
        here, there = field.sides[mine.pid], field.sides[foe.pid]
        if here['auroraveil'] != there['auroraveil'] or \
                category == 'Special' and here['lightscreen'] != there['lightscreen'] or \
                category == 'Physical' and here['reflect'] != there['reflect']:
            could.append('screens')
    if name == 'Knock Off' and (
            (foe.item is None and pair.target_old.get('item') == UNREVEALED and pair.stats_of_target is not None)
            or foe.item is not None):
        could.append('knock_off')
    if name in LOW_KICKS or name in HEAVY_SLAMS:
        could.append('weight_moves')
    if name in TRIPLE:
        could.append('triple')
    if name in FIXED_BY_NAME or 'ohko' in move:
        could.append('fixed')
    if name in ZERO_BP_POWER or name in ZERO_BP_FIXED:
        could.append('zero_bp')
    if 'ignoreDefensive' in move and move['ignoreDefensive']:
        could.append('ignore_defensive')
    # the stats of the other side's Pokemon the damage reads: of the target its defense (its attack for Foul Play;
    # its speed, by speed), of the user its attack (its speed, by speed)
    read_of_target = (['atk'] if name == 'Foul Play' else []) + ['def' if category == 'Physical' or move.get('defensiveCategory') == 'Physical' else 'spd']
    read_of_user = ['atk' if category == 'Physical' else 'spa']
    if name in BY_SPEED:
        read_of_target.append('spe')
        read_of_user.append('spe')
    if pair.stats_of_target is not None and any(getattr(foe, ON_THE_VIEW[s]) != pair.stats_of_target[s] for s in read_of_target) or \
            pair.stats_of_user is not None and any(getattr(mine, ON_THE_VIEW[s]) != pair.stats_of_user[s] for s in read_of_user):
        could.append('other_stats')
    if mine.item != mine.base_item:
        could.append('user_item')
    if pair.beta and name in BY_THE_FRACTION:
        could.append('fraction_twice')
    return tuple(could)


def _one_of(names, again, value):
    """The names in ``names`` that, off alone, make ``again`` answer ``value``."""
    return [name for name in names if _close(again((name,)), value)]


def _least(names, again, value):
    """A set of ``names`` that, off together, make ``again`` answer ``value``, each of them needed."""
    off = set(names)
    for name in names:
        if _close(again(tuple(off - {name})), value):
            off.discard(name)
    return tuple(name for name in names if name in off)


def under_which(again, was, could, everything):
    """Why a rating differs, knowing that with every declared difference off (``again(everything)``) it does not:
    those of ``could`` that explain it alone; else the least set of them that explains it together; and
    ``('unpredicted',)`` with the least set of everything that does when ``could`` left one out (``could_matter``
    is at fault then)."""
    if could and _close(again(could), was):
        return tuple(_one_of(could, again, was)) or _least(could, again, was)
    return ('unpredicted',) + _least(everything, again, was)


def moves_of(user):
    """The moves an AI rates for ``user``: those its dictionary names -- the observation's list, or the dictionary
    of a set Beta guessed for a Pokemon of the other side."""
    moves = user['moves']
    names = moves if isinstance(moves, dict) else [info['name'] for info in moves if isinstance(info, dict)]
    return [Moves[move_to_key(name)] for name in names]


class OnOneState(object):
    """The old way and the new on one state (what a seat was asked on), for an AI: a ``Pair`` for every user and
    target it may rate a move against.  ``usable`` is False when Beta cannot play the state: there is no set of the
    usage statistics for a Pokemon of the other side (its game ends as a crash of the player)."""

    def __init__(self, ai, state):
        self.ai, self.state, self.env = ai, state, state['env']
        self.field = views.Field(self.env)
        self.usable = True
        self.pairs = []
        mine = [pkm for pkm in state['my_team']['pkms'] if pkm['alive']]
        foes = state['foe_team']['pkms']
        given = []
        if ai is tool2:
            # Beta gives every Pokemon of the other side a set from the usage statistics; the old way and the new
            # each work on their own copy of its dictionary
            try:
                for pkm in foes:
                    moveset = tool2.get_moveset(pkm_to_key(pkm['name']))
                    was, now = dict(pkm), dict(pkm)
                    with contextlib.redirect_stdout(io.StringIO()):
                        old.beta_calc_stats(was, copy.deepcopy(moveset), self.env)
                        tool2.calc_stats(now, copy.deepcopy(moveset), self.env)
                    given.append((was, now))
            except KeyError:
                self.usable = False
                return
        # the Pokemon of the seat against the other side ...
        for user in mine:
            for tplace, target in enumerate(foes):
                if given:
                    old_target, new_target, stats = given[tplace][0], given[tplace][1], given[tplace][0]
                    raw = None
                else:
                    old_target = new_target = target
                    stats, raw = old.calc_stats(target, self.env), tool.gen_stats(target)
                self._pair(user, user, old_target, new_target, stats, None, raw)
        # ... and for Beta, what each Pokemon of the other side would do to each of the seat's
        for was, now in given:
            for target in mine:
                self._pair(was, now, target, target, None, was, None)

    def _pair(self, user_old, user_new, target_old, target_new, stats_of_target, stats_of_user, raw):
        mine, foe, _ = views.ask(user_new, target_new, self.env, raw)
        self.pairs.append(Pair(user_old, target_old, user_new, target_new, stats_of_target, stats_of_user, mine, foe,
                               self.ai is tool2))


def score_old(ai, pair, move, env):
    user, target = pair.user_old, pair.target_old
    return old.calc_dmg(user, target, move, env) if ai is tool else old.beta_calc_dmg(user, target, move, env)


def reach_old(pair, move, env):
    return old.check_useful(pair.user_old, pair.target_old, move, env)


def decide(ai, state, as_it_was):
    """What ``ai`` hands in on ``state``, asked for a move: the action, and every draw it made (how many candidates
    it drew from, with their weights).  The generator starts from the same state every time.  ``as_it_was``: the AI
    with the scoring of the way it was."""
    draws = []
    choices = random.choices

    def recording(population, weights=None, *, cum_weights=None, k=1):
        draws.append((len(population), None if weights is None else [round(w, 9) for w in weights]))
        return choices(population, weights, cum_weights=cum_weights, k=k)

    patches = [mock.patch.object(random, 'choices', recording)]
    if as_it_was:
        if ai is tool:
            patches += [mock.patch.object(tool, 'calc_dmg', old.calc_dmg), mock.patch.object(tool, 'check_useful', old.check_useful)]
        else:
            patches += [mock.patch.object(tool2, 'calc_stats', old.beta_calc_stats), mock.patch.object(tool2, 'calc_dmg', old.beta_calc_dmg),
                        mock.patch.object(tool2, 'check_useful', old.check_useful)]
    random.setstate(DRAWN_FROM)
    with ExitStack() as stack:
        for patch in patches:
            stack.enter_context(patch)
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        try:
            action = ai.gen_action(copy.deepcopy(state))
        except Exception as exc:                   # noqa: BLE001 -- Beta crashes on some states (pending issue 76), as it always did
            action = ('crashes', type(exc).__name__, str(exc))
    return action, draws


def _where(entry, pair, move, was, is_):
    state = entry['state']
    return {'round': state['round'], 'kind': entry['kind'], 'user': pair.user_new['name'], 'move': move['name'],
            'target': pair.target_new['name'], 'was': was, 'is': is_}


def survey(ai, states, stride=STRIDE, decide_too=True):
    """On every ``stride``-th of ``states``: every move of every ``Pair`` is rated the old way and the new and asked
    whether it reaches its target both ways; each difference is said to lie under declared differences.  With
    ``decide_too`` the AI decides on every state it was asked for a move on, both ways, from the same state of the
    generator.  Answers the counts, and examples where a difference lies under none."""
    out = {'states': 0, 'unusable': 0, 'ratings': 0, 'differ': Counter(), 'reach': 0, 'reach_differ': Counter(),
           'under_none': [], 'unpredicted': 0, 'decisions': Counter(), 'decision_unexplained': []}
    everything = EVERYTHING[ai]
    for entry in states[::stride]:
        on = OnOneState(ai, entry['state'])
        if not on.usable:
            out['unusable'] += 1
            continue
        out['states'] += 1
        env, rated_differently = on.env, False
        for pair in on.pairs:
            for move in moves_of(pair.user_new):
                was, is_ = score_old(ai, pair, move, env), ai.calc_dmg(pair.user_new, pair.target_new, move, env)
                out['ratings'] += 1
                if not _close(was, is_):
                    rated_differently = True
                    again = lambda off, pair=pair, move=move: rated(pair, move, env, off)      # noqa: E731
                    if _close(again(everything), was):
                        under = under_which(again, was, could_matter(pair, move, on.field), everything)
                        out['differ'][' + '.join(under)] += 1
                        out['unpredicted'] += 'unpredicted' in under
                    else:
                        under = ('none',)
                        out['differ']['none'] += 1
                    if 'none' in under:
                        out['under_none'].append(_where(entry, pair, move, was, is_))
                reached, now = reach_old(pair, move, env), ai.check_useful(pair.user_new, pair.target_new, move, env)
                out['reach'] += 1
                if reached != now:
                    rated_differently = True
                    again = lambda off, pair=pair, move=move: reaches(pair, move, env, off)     # noqa: E731
                    flying = 'Flying' in pair.foe.attr and not pair.foe.vstatus['roost'] and move['type'] == 'Ground'
                    reach_could = (('smackdown',) if flying else ()) + (('weather',) if on.field.weather is not None else ())
                    if _close(again(tuple(REACH)), reached):
                        under = under_which(again, reached, reach_could, tuple(REACH))
                        out['reach_differ'][' + '.join(under)] += 1
                        out['unpredicted'] += 'unpredicted' in under
                    else:
                        under = ('none',)
                        out['reach_differ']['none'] += 1
                    if 'none' in under:
                        out['under_none'].append(_where(entry, pair, move, reached, now))
        if decide_too and entry['kind'] == 'action':
            before, now = decide(ai, entry['state'], True), decide(ai, entry['state'], False)
            if isinstance(before[0], tuple) or isinstance(now[0], tuple):
                # Beta's policy crashes on some states, as it always did (pending issue 76), by what its draw reaches:
                # the same both ways is not of this batch; one way only is a decision that differs
                same = 'crashes both ways (pending issue 76)' if before == now else 'crashes one way only (a decision that differs)'
            else:
                same = 'same' if before == now else 'other weights, the same move' if before[0] == now[0] else 'another move'
            out['decisions'][same] += 1
            if same != 'same' and same != 'crashes both ways (pending issue 76)' and not rated_differently:
                out['decision_unexplained'].append((entry['state']['round'], same))
    return out


def the_states(games=GAMES):
    """What the seats were asked on, at every decision point of games of preset teams through the training
    environment (Random against Random: the states are what matters here, not who played): ``{'kind': 'action' or
    'switch', 'state': what ``get_state`` gave}``.  The generator of the module is set back at the end."""
    from ai.neural.record import play_quietly
    from main.player import Player
    seen = []
    was_action, was_switch = Player.gen_valid_action, Player.gen_valid_switch

    def gen_valid_action(self):
        seen.append({'kind': 'action', 'state': copy.deepcopy(self.game.get_state(self.pid))})
        return was_action(self)

    def gen_valid_switch(self, switch_type):
        seen.append({'kind': 'switch', 'state': copy.deepcopy(self.game.get_state(self.pid))})
        return was_switch(self, switch_type)

    state = random.getstate()
    try:
        with mock.patch.object(Player, 'gen_valid_action', gen_valid_action), \
                mock.patch.object(Player, 'gen_valid_switch', gen_valid_switch):
            for seed, team_a, team_b in games:
                play_quietly(('RandomPlayer', 'RandomPlayer', seed, team_a, team_b, None))
    finally:
        random.setstate(state)
    return seen


def states():
    global STATES
    if STATES is None:
        STATES = the_states()
    return STATES

def names_in(counts):
    """Every name in the keys of ``counts`` (sets of names are joined with ``' + '``)."""
    return {name for key in counts for name in key.split(' + ')}


RESULTS = {}


class NotKeeping(object):
    """In place of ``views.OfThisDecision``: an AI deciding with nothing kept between its asks."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TheScoreOfTodayAgainstTheWayItWas(unittest.TestCase):

    def _survey(self, ai):
        if ai not in RESULTS:
            RESULTS[ai] = survey(ai, states())
        return RESULTS[ai]

    # (states compared, ratings compared) that the games of GAMES give, give or take a tenth: Alpha on all of them,
    # Beta on those its usage statistics let it play
    ENOUGH = {tool: (1000, 100000), tool2: (700, 200000)}

    def _hold(self, ai):
        result = self._survey(ai)
        self.assertGreater(result['states'], self.ENOUGH[ai][0], result['states'])
        self.assertGreater(result['ratings'], self.ENOUGH[ai][1], result['ratings'])
        self.assertEqual(result['under_none'][:3], [], 'a difference under no declared difference')
        self.assertEqual(result['unpredicted'], 0, 'a difference under one that could_matter did not name')
        self.assertEqual(result['decision_unexplained'][:3], [], 'a decision differs where nothing it rates does')

    def test_alpha(self):
        self._hold(tool)

    def test_beta(self):
        self._hold(tool2)

    def test_what_says_where_a_difference_lies_is_what_the_ais_say(self):
        """``rated`` and ``reaches`` with nothing off are the AIs' own answers."""
        for ai in (tool, tool2):
            checked = 0
            for entry in states()[::8]:
                on = OnOneState(ai, entry['state'])
                if not on.usable:
                    continue
                for pair in on.pairs:
                    for move in moves_of(pair.user_new):
                        is_ = ai.calc_dmg(pair.user_new, pair.target_new, move, on.env)
                        self.assertTrue(_close(rated(pair, move, on.env), is_), (ai.__name__, move['name'], is_))
                        self.assertEqual(reaches(pair, move, on.env),
                                         ai.check_useful(pair.user_new, pair.target_new, move, on.env))
                        checked += 1
            self.assertGreater(checked, 1000, ai.__name__)

    def test_the_declared_differences_are_seen_to_make_one(self):
        """Each declared difference that a game of these presets comes across is seen to make a difference, so
        turning it off is put to the proof, not just written down."""
        seen = set()
        for ai in (tool, tool2):
            result = self._survey(ai)
            seen |= names_in(result['differ']) | names_in(result['reach_differ'])
        self.assertEqual(seen, {'weather', 'terrain', 'sports', 'screens', 'knock_off', 'weight_moves', 'fixed',
                                'other_stats', 'fraction_twice', 'smackdown', 'zero_bp'}, seen)

    def test_the_two_no_game_of_these_presets_comes_across(self):
        """Triple Kick (no preset of these games has it) and the item of the AI's own Pokemon out of force (a berry
        under its own Unnerve: Acrobatics finds no item and doubles): made by hand on a state of one game, each
        makes the difference it declares, for both AIs, and with it off there is none (for Beta, with it and the
        whole-number stats off: its estimate of the target's stats differs too)."""
        first = next(entry['state'] for entry in states() if entry['kind'] == 'action')
        for name, given, declared in (('Triple Kick', {'moves': [{'move_id': 0, 'name': 'Triple Kick'}]}, 'triple'),
                                      ('Acrobatics', {'item': 'Sitrus Berry', 'ability': 'Unnerve'}, 'user_item')):
            move = Moves[move_to_key(name)]
            for ai in (tool, tool2):
                state = copy.deepcopy(first)
                state['my_team']['pkms'][0].update(given)
                on = OnOneState(ai, state)
                self.assertTrue(on.usable)
                pair = on.pairs[0]                      # the first Pokemon of the seat against the first of the other side
                was, is_ = score_old(ai, pair, move, on.env), ai.calc_dmg(pair.user_new, pair.target_new, move, on.env)
                self.assertTrue(is_ > 0 and is_ != was, (ai.__name__, name, was, is_))
                if ai is tool:                          # Alpha's estimate of the target is the same both ways
                    self.assertTrue(_close(was, 6 * is_) if name == 'Triple Kick' else is_ > was, (name, was, is_))
                again = lambda off, pair=pair, move=move: rated(pair, move, on.env, off)      # noqa: E731
                self.assertTrue(_close(again(EVERYTHING[ai]), was), (ai.__name__, name))
                under = under_which(again, was, could_matter(pair, move, on.field), EVERYTHING[ai])
                self.assertIn(declared, under, (ai.__name__, name, under))
                self.assertLessEqual(set(under), {declared, 'other_stats'}, (ai.__name__, name, under))

    def test_what_the_ais_keep_during_a_decision_is_what_a_direct_ask_answers(self):
        """A decision keeps what it worked out of the Pokemon it asks of (``views.OfThisDecision``).  Every rating
        and every reach an AI asked inside its decision is what it answers when asked directly, outside any
        decision, for the same dictionaries; and the decision -- the action and every draw -- is the same when
        nothing is kept."""
        for ai in (tool, tool2):
            originals, asked = (ai.calc_dmg, ai.check_useful), []
            damage, reach = originals

            def asked_damage(user, target, move, env):
                answer = damage(user, target, move, env)
                asked.append((0, user, target, move, env, answer))
                return answer

            def asked_reach(user, target, move, env):
                answer = reach(user, target, move, env)
                asked.append((1, user, target, move, env, answer))
                return answer

            kept, compared = [], 0
            for entry in states()[::8]:
                if entry['kind'] != 'action':
                    continue
                asked.clear()
                with mock.patch.object(ai, 'calc_dmg', asked_damage), mock.patch.object(ai, 'check_useful', asked_reach):
                    kept.append(decide(ai, entry['state'], False))
                for what, user, target, move, env, answer in asked:
                    direct = originals[what](user, target, move, env)
                    if what:
                        self.assertEqual(answer, direct, (ai.__name__, move['name']))
                    else:
                        self.assertTrue(_close(answer, direct), (ai.__name__, move['name'], answer, direct))
                compared += len(asked)
            with mock.patch.object(views, 'OfThisDecision', NotKeeping):
                plain = [decide(ai, entry['state'], False) for entry in states()[::8] if entry['kind'] == 'action']
            self.assertGreater(len(kept), 100, ai.__name__)
            self.assertGreater(compared, 5000, ai.__name__)
            self.assertEqual(kept, plain, 'a decision is not the same when nothing is kept')


if __name__ == '__main__':
    unittest.main()
