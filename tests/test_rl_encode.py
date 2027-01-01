"""Tests of the observation encoder (``ai.neural.encode``).

Run from the repository root::

    python -m unittest tests.test_rl_encode -v

They need nothing but the engine itself and numpy.

The central test plays random battles and checks at every decision point (the
lead, a turn, a replacement, a switch forced inside a turn) that the mask the
encoder derives from the observation alone is the one the engine allows.  The
others check that the features say what the observation says, that nothing
hidden about the foe goes in, and what the ``Memory`` makes of the events.

``Mapping`` is of the mapping (``ai.neural.encode.MAPPING``): an observation made under the information
contract (``engine.project.project``) against the truth (``engine.observe.observe``) of the same battle, at every
decision point: the features differ nowhere but where the seat is told otherwise, and there they are the mean.
"""
import contextlib
import copy
import io
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402


from data.teams import list_preset_team_ids, read_team_by_id

from engine import observe, project                                       # noqa: E402
from engine.events import EventMon, EventSeat, spoken_of                  # noqa: E402
from engine.project import LEFT                                           # noqa: E402
from ai.neural import BattleEnv, Encoder, EnvPlayer, Memory      # noqa: E402
from ai.neural.encode import (A_FLAG, COUNTED, EFFECT, FIELD_FEATS, MEAN, MEM_FEATS, MEGA_EVOLUTION,  # noqa: E402
                           MON_FEATS, MOVE_FEATS, MAPPING, NONE, PLAIN, PSEUDO_WEATHER, SIDE_CONDITIONS,
                           STAGES, STATUSES, SWITCHED, TERRAINS, TYPES, VSTATUS, VSTATUS_INDEX, WEATHERS,
                           Z_USED, _side, mask_from_state, tables)
from tests.battle_steps import requests                                     # noqa: E402

PRESETS = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)   # team/49 is the Ditto team
STATS_OF = ('atk', 'def', 'spa', 'spd', 'spe')

# where the single features sit in a Pokemon's block, counted as ``Encoder.LAYOUT`` tells it
TYPE_AT = 6 + 2
ABILITY_KNOWN = TYPE_AT + len(TYPES)
ITEM_KNOWN, ITEM_GONE, HP = ABILITY_KNOWN + 1, ABILITY_KNOWN + 2, ABILITY_KNOWN + 3
STATS = HP + 1
STATUS = STATS + 6 + 2 + 1 + 1
TURNS = STATUS + len(STATUSES)
STAGES_AT = STATUS + len(STATUSES) + 1
WEIGHT_AT = STATS + 6 + 1 + 2
VSTATUS_AT = STAGES_AT + len(STAGES)
ALIVE = VSTATUS_AT + len(VSTATUS)
USABLE, Z_OK = ALIVE + 4, ALIVE + 8
MOVES = Z_OK + 4
assert MOVES + 4 * MOVE_FEATS + 2 == MON_FEATS
FIELD_AT = 12 * MON_FEATS + 24
WEATHER_LEFT = FIELD_AT + len(WEATHERS)
TERRAIN_LEFT = WEATHER_LEFT + 1 + len(TERRAINS)
SCREENS_AT = tuple(FIELD_AT + 2 * (len(WEATHERS) + 1) + len(PSEUDO_WEATHER) + side * len(SIDE_CONDITIONS)
                   + SIDE_CONDITIONS.index(name)
                   for side in (0, 1) for name in ('reflect', 'lightscreen', 'auroraveil'))


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _public(state):
    """The observation as plain data (the dicts inside a state change as the battle goes on)."""

    def mon(info, mine):
        out = {'name': info['name'], 'type': tuple(info['type'] or ()), 'alive': bool(info['alive']),
               'gender': info['gender'], 'hp': info['hp_perc'], 'status': info['status'],
               'status_turn': info['status_turn'] or 0, 'lv': info['lv'], 'weight': info['weight'],
               'stages': dict(info['stat_lv'] or {}), 'vstatus': dict(info['vstatus'] or {}),
               'moves': [(m.get('name'), m.get('pp'), m.get('maxpp')) for m in info['moves']],
               'ability': info['ability']}
        if mine:
            out.update(item=info['item'], maxhp=info['maxhp'], stats=tuple(info[k] for k in STATS_OF))
        return out

    mine, foe, masks, env = state['my_team'], state['foe_team'], state['my_team']['masks'], state['env']
    return {'mine': [mon(info, True) for info in mine['pkms']], 'foe': [mon(info, False) for info in foe['pkms']],
            'pivots': (mine['pivot'], foe['pivot']),
            'masks': {'switch': bool(masks['switch']), 'mega': bool(masks['mega']), 'move': list(masks['move']),
                      'z': list(masks['z'])},
            'weather': (env['weather']['name'], env['weather']['remain']),
            'terrain': (env['terrain']['name'], env['terrain']['remain']), 'round': state['round']}


def _look(env, encoder, memory, pid, in_turn):
    """What the encoder makes of the decision ``pid`` faces now, next to what the engine allows."""
    state = env.state(pid)
    x, ids = encoder.encode(state, memory)
    return {'kind': env.kind, 'pid': pid, 'in_turn': in_turn, 'x': x, 'ids': ids,
            'mask': mask_from_state(state, in_turn), 'allowed': env.action_mask(pid), 'state': _public(state),
            'foe_item': dict((slot, list(seen)) for slot, seen in memory.foe_item.items()),
            'last_move': list(memory.last_move)}


def _decisions(env, rng, encoder, games):
    """Random battles; at every decision point yield what ``_look`` gives for the player to act.

    A switch the engine forces inside a turn is looked at while the engine is
    waiting for it; those come after the step, in the order they happened.
    """
    for g in range(games):
        env.reset((rng.choice(PRESETS), rng.choice(PRESETS)), seed=g)
        mems = [Memory(0), Memory(1)]
        for _ in requests(env):
            for pid in env.to_act:
                yield _look(env, encoder, mems[pid], pid, False)
            forced = []

            def in_turn(e, pid, note=forced):
                note.append(_look(e, encoder, mems[pid], pid, True))
                return e.random_action(pid, rng)

            env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=in_turn)
            for pid in (0, 1):
                mems[pid].feed(env.events)
            for item in forced:
                yield item


def _sheet(species, item, ability, evs, nature):
    """A team of six alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n- Earthquake\n- Dragon Claw\n- Stealth Rock\n- Swords Dance' % (
        species, item, ability, evs, nature)
    return '\n\n'.join(block for _ in range(6))


def _logged(env):
    """Every event of the battle in order: the turns that were played and the one in progress."""
    return [event for turn in env.log.turns for event in turn] + env.log.turn


def _closed_turns(events):
    """The events of the turns that ended, each without its 'round' marker.

    What came before the first marker is the lead; the turn that was on when
    the battle ended was never ended by a following marker.
    """
    turns, current = [], None
    for event in events:
        if event[1] == 'round':
            if current is not None:
                turns.append(current)
            current = []
        elif current is not None:
            current.append(event)
    return turns


def _team_of(species, item, ability, moves):
    """A team of six alike Pokemon with these moves, in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: 252 HP / 252 Spe\nTimid Nature\n%s' % (
        species, item, ability, '\n'.join('- ' + move for move in moves))
    return '\n\n'.join(block for _ in range(6))


def _actor(pid, slot=None):
    """The player of ``pid`` as an event tells of it (``EventSeat``) or, with ``slot``, the Pokemon in that team
    slot (``EventMon``)."""
    if slot is None:
        return EventSeat(pid, 'p%d' % pid)
    return EventMon(EventSeat(pid, 'p%d' % pid), slot, 'Something')


# six alike that put a substitute up, confuse and poison: every third battle of the mapping is against them
SUBSTITUTE_USERS = _team_of('Gengar', 'Leftovers', 'Levitate', ('Substitute', 'Confuse Ray', 'Shadow Ball', 'Toxic'))


def _told_and_truth(env, rng, games):
    """Random battles; at every decision point, for the player to act: what it is told (``project``), the truth
    (``observe``) and the memory a player has (fed the events of every step)."""
    for g in range(games):
        env.reset((rng.choice(PRESETS), SUBSTITUTE_USERS if g % 3 == 2 else rng.choice(PRESETS)), seed=g)
        mems = [Memory(0), Memory(1)]
        for _ in requests(env):
            for pid in env.to_act:
                yield project.project(env.game, pid), observe.observe(env.game, pid), mems[pid]
            env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
            for pid in (0, 1):
                mems[pid].feed(env.events)


def _as_the_truth_has_it(told, truth):
    """``told``, an observation made under the contract, with what the contract tells otherwise put back as the
    truth has it (the other side's statuses, counts, item and moves; the field)."""
    back = copy.deepcopy(told)
    for info, real in zip(back['foe_team']['pkms'], truth['foe_team']['pkms']):
        for key in ('status_turn', 'vstatus', 'item', 'weight', 'moves'):
            info[key] = real[key]
    back['env'] = truth['env']
    return back


def _state(my_pivot, my_hp, foe_pivot, foe_hp):
    """The least a ``Memory`` reads of an observation."""
    return {'my_team': {'pivot': my_pivot, 'pkms': [{'hp_perc': hp, 'alive': hp > 0} for hp in my_hp]},
            'foe_team': {'pivot': foe_pivot, 'pkms': [{'hp_perc': hp, 'alive': hp > 0} for hp in foe_hp]}}


class Masks(unittest.TestCase):

    @quiet
    def test_the_mask_is_the_one_the_engine_allows_at_every_decision(self):
        rng, env, encoder = random.Random(1), BattleEnv([EnvPlayer(), EnvPlayer()]), Encoder()
        kinds = set()
        for look in _decisions(env, rng, encoder, games=16):
            kinds.add((look['kind'], look['in_turn']))
            self.assertEqual(look['mask'].dtype, bool)
            self.assertTrue(np.array_equal(look['mask'], look['allowed']),
                            (look['kind'], look['pid'], look['mask'].astype(int), look['allowed'].astype(int)))
        self.assertEqual(kinds, {('lead', False), ('turn', False), ('switch', False), ('turn', True)})

    @quiet
    def test_nothing_is_pending_once_the_battle_is_over(self):
        rng, env = random.Random(5), BattleEnv([EnvPlayer(), EnvPlayer()])
        for seed, teams in enumerate([(1, 2), (17, 3)]):
            env.reset(teams, seed)
            for _ in requests(env):
                self.assertTrue(env.to_act)
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
            self.assertEqual((env.kind, env.to_act), (None, ()))


class Features(unittest.TestCase):

    @quiet
    def test_shape_dtype_and_size(self):
        rng, env, encoder = random.Random(2), BattleEnv([EnvPlayer(), EnvPlayer()]), Encoder()
        self.assertEqual(encoder.dim, FIELD_AT + FIELD_FEATS + MEM_FEATS)
        self.assertEqual(encoder.n_ids, 12 * 7 + 2)
        self.assertEqual(len(Memory(0).features(_state(0, [1.0] * 6, 1, [1.0] * 6))), MEM_FEATS)
        seen = 0
        for look in _decisions(env, rng, encoder, games=4):
            seen += 1
            self.assertEqual((look['x'].shape, look['x'].dtype), ((encoder.dim,), np.float32))
            self.assertEqual((look['ids'].shape, look['ids'].dtype), ((encoder.n_ids,), np.int64))
            self.assertTrue(np.all(np.isfinite(look['x'])), (look['kind'], look['pid']))
            self.assertGreaterEqual(float(look['x'].min()), -2.5)
            self.assertLessEqual(float(look['x'].max()), 2.5)
        self.assertGreater(seen, 100)

    @quiet
    def test_the_same_observation_gives_the_same_features(self):
        encoder = Encoder()
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        first = encoder.encode(env.state(0), Memory(0))
        again = encoder.encode(env.state(0), Memory(0))
        self.assertTrue(np.array_equal(first[0], again[0]) and np.array_equal(first[1], again[1]))

    @quiet
    def test_features_and_ids_say_what_the_observation_says(self):
        rng, env, encoder = random.Random(4), BattleEnv([EnvPlayer(), EnvPlayer()]), Encoder()
        t = encoder.t
        n_types, n_statuses = len(TYPES), len(STATUSES)

        def same(a, b, where):
            """Equal as numbers put into float32 are equal."""
            self.assertAlmostEqual(float(a), float(b), places=6, msg=where)

        checked = 0
        for look in _decisions(env, rng, encoder, games=6):
            x, ids, state = look['x'], look['ids'], look['state']
            mine, foe, pivots, masks = state['mine'], state['foe'], state['pivots'], state['masks']
            actives = (tuple(foe[pivots[1]]['type']) if pivots[1] >= 0 else (),
                       tuple(mine[pivots[0]]['type']) if pivots[0] >= 0 else ())
            for k in range(12):
                is_me, slot = k < 6, k % 6
                mon = mine[slot] if is_me else foe[slot]
                block = x[k * MON_FEATS:(k + 1) * MON_FEATS].tolist()
                where = (look['kind'], look['pid'], k)
                on_field = slot == pivots[0 if is_me else 1]
                same(block[HP], mon['hp'], where)
                self.assertEqual(block[TYPE_AT:TYPE_AT + n_types], [float(name in mon['type']) for name in TYPES])
                known = mon['ability'] not in (None, 'unrevealed')
                self.assertEqual(block[ABILITY_KNOWN], float(known), where)
                turns = mon['status_turn']
                self.assertEqual(block[STATUS + n_statuses],
                                 MEAN['sleep'] if not is_me and mon['status'] == 'slp' and not turns else
                                 turns * 0.25 if 0 <= turns <= 4 else (1.0 if turns > 4 else 0.0))
                self.assertEqual(block[STATUS:STATUS + n_statuses],
                                 [float(i == (STATUSES.index(mon['status']) if mon['status'] in STATUSES else 0))
                                  for i in range(n_statuses)])
                for i, key in enumerate(STAGES):
                    same(block[STAGES_AT + i], max(-1.0, min(1.0, (mon['stages'].get(key) or 0) / 6.0)), (where, key))
                for i, key in enumerate(VSTATUS):
                    self.assertEqual(block[VSTATUS_AT + i] > 0.0, bool(mon['vstatus'].get(key)), (where, key))
                self.assertEqual(block[ALIVE], float(mon['alive']), where)
                self.assertEqual(block[ALIVE + 1], float(on_field), where)
                seen = look['foe_item'].get(slot, [0, 0.0, 0.0])
                if is_me:
                    self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE]), (1.0, float(mon['item'] is None)), where)
                    self.assertEqual(block[STATS + 5], 1.0)                     # my stats are known
                    self.assertEqual(block[ALIVE + 2], float(on_field and masks['switch']), where)
                    self.assertEqual(block[ALIVE + 3], float(on_field and masks['mega']), where)
                    for i in range(4):
                        # usable: by the engine's mask on the field, by the pp on the bench
                        listed = i < len(mon['moves'])
                        usable = masks['move'][i] if on_field and i < len(masks['move']) else \
                            listed and (mon['moves'][i][1] or 0) > 0
                        self.assertEqual(block[USABLE + i], float(usable), (where, i))
                        self.assertEqual(block[Z_OK + i], float(on_field and i < len(masks['z']) and masks['z'][i]))
                    self.assertEqual(ids[7 * k + 2], t.items[mon['item']] if mon['item'] else 0)
                else:
                    self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE]), (seen[1], seen[2]), where)
                    self.assertEqual(block[STATS:STATS + 6], [0.0] * 6)         # the foe's stats are secret
                    self.assertEqual(block[ALIVE + 2:ALIVE + 4], [0.0, 0.0])
                    self.assertEqual(block[USABLE:Z_OK + 4], [0.0] * 8)
                    self.assertEqual(ids[7 * k + 2], seen[0])
                self.assertEqual(ids[7 * k], t.species.get(mon['name'], 0), where)
                self.assertEqual(ids[7 * k + 1], t.abilities[mon['ability']] if known else 0)
                for i in range(4):
                    name, pp, maxpp = mon['moves'][i] if i < len(mon['moves']) else (None, None, None)
                    mid = t.moves[name] if name not in (None, 'unrevealed') else 0
                    feats = block[MOVES + MOVE_FEATS * i:MOVES + MOVE_FEATS * (i + 1)]
                    self.assertEqual(ids[7 * k + 3 + i], mid)
                    if not mid:                          # an empty slot, or a move the foe has not shown
                        self.assertEqual(feats, [0.0] * MOVE_FEATS, (where, i))
                        continue
                    self.assertEqual(feats[0], 1.0)
                    same(feats[1], min((pp or 0) / float(maxpp or 1), 1.0), (where, i))
                    for a, b in zip(feats[2:7], t.move[mid][1]):
                        same(a, b, (where, i))
                    move_type = t.move[mid][2]
                    self.assertEqual(feats[7], float(move_type >= 0 and TYPES[move_type] in mon['type']))
                    same(feats[8], t.effect(mid, actives[0] if is_me else actives[1])[1], (where, i))
                checked += 1
            # the field
            name, remain = state['weather']
            self.assertEqual(x[FIELD_AT:FIELD_AT + len(WEATHERS)].tolist(), [float(name == k) for k in WEATHERS])
            same(x[FIELD_AT + len(WEATHERS)], min(max(remain or 0, 0), 8) / 8.0, 'weather')
            at = FIELD_AT + len(WEATHERS) + 1
            name, remain = state['terrain']
            self.assertEqual(x[at:at + len(TERRAINS)].tolist(), [float(name == k) for k in TERRAINS])
            same(x[at + len(TERRAINS)], min(max(remain or 0, 0), 8) / 8.0, 'terrain')
            same(x[FIELD_AT + FIELD_FEATS - 1], min(state['round'], 200) / 200.0, 'round')
            self.assertEqual(ids[-2:].tolist(), look['last_move'])
        self.assertGreater(checked, 1000)

    @quiet
    def test_hidden_facts_of_the_foe_do_not_show(self):
        # The same foe, built two ways: other item, ability, EVs and nature.  Nothing of that is
        # public before it shows in play, so the features of its opponent must be the same.
        encoder = Encoder()
        leads = []
        for build in (('Choice Band', 'Rough Skin', '252 Atk / 252 Spe', 'Jolly'),
                      ('Leftovers', 'Sand Veil', '252 HP / 252 Def', 'Impish')):
            env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, _sheet('Garchomp', *build)], seed=5)
            env.step({0: 2, 1: 0})                                   # the leads
            leads.append((env, encoder.encode(env.state(0), Memory(0))))
        (first, a), (second, b) = leads
        foe_a, foe_b = first.players[1].pkms[0], second.players[1].pkms[0]
        self.assertEqual((foe_a.item, foe_a.ability), ('Choice Band', 'Rough Skin'))
        self.assertEqual((foe_b.item, foe_b.ability), ('Leftovers', 'Sand Veil'))
        self.assertNotEqual((foe_a.Atk, foe_a.Def), (foe_b.Atk, foe_b.Def))    # the builds really differ
        self.assertTrue(np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]),
                        np.flatnonzero(a[0] != b[0]))


class MemoryTests(unittest.TestCase):

    def close(self, got, expected):
        """Number for number, up to rounding."""
        self.assertEqual(len(got), len(expected))
        for a, b in zip(got, expected):
            self.assertAlmostEqual(a, b)

    @quiet
    def test_every_event_is_reported_once_in_order(self):
        rng, env = random.Random(3), BattleEnv([EnvPlayer(), EnvPlayer()])
        for seed, teams in enumerate([(1, 2), (17, 3), (49, 5)]):
            env.reset(teams, seed)
            reported = []
            for _ in requests(env):
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
                reported += env.events
            self.assertTrue(reported)
            self.assertEqual(reported, _logged(env))

    @quiet
    def test_remembers_what_the_events_said(self):
        rng, env, encoder = random.Random(6), BattleEnv([EnvPlayer(), EnvPlayer()]), Encoder()
        t = encoder.t
        for seed, teams in enumerate([(1, 2), (17, 3), (13, 49)]):
            env.reset(teams, seed)
            mems = [Memory(0), Memory(1)]
            for _ in requests(env):
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
                for pid in (0, 1):
                    mems[pid].feed(env.events)
                    mems[pid].features(env.state(pid))             # as a player deciding after every step
            closed = _closed_turns(_logged(env))
            for pid in (0, 1):
                mem = mems[pid]

                def rel(event, pid=pid):
                    side = _side(event[0])
                    return None if side is None else (0 if side == pid else 1)

                z, mega, last_move, last = [False, False], [False, False], [0, 0], [NONE, NONE]
                first, moved_first = [None, None], None
                for turn in closed:                               # turn by turn, as the memory does
                    first, moved_first = [None, None], None
                    did = [[False] * 4, [False] * 4]               # switched, mega, Z, used a move
                    for event in turn:
                        side = rel(event)
                        if side is None:
                            continue
                        name = event[1]
                        if name == 'use':
                            did[side][3] = True
                            if moved_first is None:
                                moved_first = side
                            mid = t.moves[event[3]]
                            if mid:
                                last_move[side] = mid
                            if first[side] is None:
                                first[side] = t.move[mid][1][4]   # the priority of its first move
                        elif name == 'switch':
                            did[side][0] = True
                        elif name == 'mega':
                            did[side][1] = True
                        elif name == 'zmove':
                            did[side][2] = True
                    for side in (0, 1):
                        z[side], mega[side] = z[side] or did[side][2], mega[side] or did[side][1]
                        last[side] = SWITCHED if did[side][0] else Z_USED if did[side][2] else \
                            MEGA_EVOLUTION if did[side][1] else PLAIN if did[side][3] else NONE
                # who was faster: who moved first, when both moved at the same priority
                faster = (moved_first == 0) if None not in first and first[0] == first[1] else None
                self.assertEqual(mem.last, last)
                self.assertEqual(mem.last_move, last_move)
                self.assertEqual((mem.foe_z, mem.foe_mega, mem.my_z, mem.my_mega), (z[1], mega[1], z[0], mega[0]))
                self.assertEqual(mem.faster, faster)
                self.assertEqual(sum(mem.my_turns), len(closed))
                self.assertEqual(sum(mem.foe_turns), len(closed))
                self.assertEqual(mem.rounds, len(closed) + 1)

    @quiet
    def test_fed_after_every_step_or_all_at_once_or_as_the_arena_logs_it(self):
        rng, env = random.Random(7), BattleEnv([EnvPlayer(), EnvPlayer()])
        env.reset([17, 3], seed=0)
        stepwise = [Memory(0), Memory(1)]
        everything = []
        for _ in requests(env):
            env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
            everything += env.events
            for pid in (0, 1):
                stepwise[pid].feed(env.events)
        events = _logged(env)
        self.assertEqual(events, everything)
        for pid in (0, 1):
            whole, as_logged = Memory(pid), Memory(pid)
            whole.feed(events)
            as_logged.feed([dict(actor=e[0], event=e[1], target=e[2], val=e[3], logType=e[4]) for e in events])
            for other in (whole, as_logged):
                self.assertEqual(other.last, stepwise[pid].last)
                self.assertEqual(other.last_move, stepwise[pid].last_move)
                self.assertEqual(other.foe_item, stepwise[pid].foe_item)
                self.assertEqual((other.foe_z, other.foe_mega, other.my_z, other.my_mega, other.rounds),
                                 (stepwise[pid].foe_z, stepwise[pid].foe_mega, stepwise[pid].my_z,
                                  stepwise[pid].my_mega, stepwise[pid].rounds))

    def test_turns_on_the_field_and_hp_lost(self):
        t = tables()
        me, foe = _actor(0), _actor(1)
        mem = Memory(0)
        f = mem.features(_state(0, [1.0] * 6, 1, [1.0] * 6))       # the lead decision
        self.assertEqual(f[0:8], [0.0] * 8)
        mem.feed([(None, 'round', None, 1)])                        # turn 1 starts: nothing to close yet
        self.assertFalse(mem.pending)
        # turn 1: I used Earthquake; the foe switched to slot 2.  Who is faster a turn with a switch does not tell
        mem.feed([(foe, 'withdraw', None, 'Old'), (foe, 'switch', None, 'New'), (me, 'use', None, 'Earthquake')])
        mem.feed([(None, 'round', None, 2)])                        # turn 1 ended, turn 2 starts
        self.assertTrue(mem.pending)
        after = _state(0, [0.7] + [1.0] * 5, 2, [1.0, 1.0, 0.9, 1.0, 1.0, 1.0])
        f = mem.features(after)
        self.assertEqual(f[0:2], [0.1, 0.1])                        # both actives: one ended turn on the field
        self.assertEqual(f[2], 1.0 / 3)                             # the foe switched, once in a row
        self.assertEqual((f[4], f[5]), (0.0, 0.0))
        self.assertAlmostEqual(f[6], 0.3)                           # I lost 30 % ...
        self.assertEqual(f[7], 0.0)                                 # ... the new foe was not on the field
        # what the sides did last, for none, a move, a Mega Evolution, a Z move, a switch: (mine, foe)
        self.assertEqual(f[8:18], [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
        self.assertEqual(mem.last_move, [t.moves['Earthquake'], 0])
        self.assertEqual(mem.foe_entries, [0, 0, 1, 0, 0, 0])
        self.assertEqual(mem.features(after), f)                    # the same decision: the same answer
        # turn 2: both stayed in, the foe protected and lost 40 %.  Protect always goes first: that tells nothing
        mem.feed([(foe, 'protect', None, 1), (me, 'use', None, 'Earthquake')])
        mem.feed([(None, 'round', None, 3)])
        hurt = _state(0, [0.7] + [1.0] * 5, 2, [1.0, 1.0, 0.5, 1.0, 1.0, 1.0])
        f = mem.features(hurt)
        self.close(f[0:4], [0.2, 0.2, 0.0, 1.0 / 3])                # no switch; it protected, once in a row
        self.close(f[4:8], [0.0, 0.0, 0.0, 0.4])                    # Protect goes first; the foe lost 40 %
        self.assertEqual(mem.last_move, [t.moves['Earthquake'], 0])
        self.assertEqual(mem.foe_entries, [0, 0, 1, 0, 0, 0])
        self.assertEqual((mem.my_turns, mem.foe_turns), ([2, 0, 0, 0, 0, 0], [0, 0, 2, 0, 0, 0]))
        # turn 3: I moved first with a move of the same priority
        mem.feed([(me, 'use', None, 'Earthquake'), (foe, 'use', None, 'Dragon Claw')])
        mem.feed([(None, 'round', None, 4)])
        f = mem.features(hurt)
        self.close(f[0:4], [0.3, 0.3, 0.0, 0.0])                    # neither switched nor protected again
        self.close(f[4:8], [1.0, 0.0, 0.0, 0.0])                    # I was faster; nobody lost HP

    def test_items_of_the_foe_from_events(self):
        """What the announcements named of the foe's items: the engine's own rules (``engine.project.Told``), the
        ones the projection is made by."""
        t = tables()
        foe, mine = _actor(1, 3), _actor(0, 0)

        def memory(*events):
            mem = Memory(0)
            mem.feed([dict(zip(('actor', 'event', 'target', 'val'), event)) for event in events])
            return mem.foe_item

        def held(name):
            return {3: [t.items[name], 1.0, 0.0]}

        def gone(name):
            return {3: [t.items[name], 1.0, 1.0]}

        self.assertEqual(memory((foe, 'use_item', None, 'Focus Sash')), gone('Focus Sash'))
        self.assertEqual(memory((foe, 'obtain', None, 'Choice Specs')), held('Choice Specs'))   # Trick, Switcheroo
        self.assertEqual(memory((foe, 'balloon', None, 0)), held('Air Balloon'))
        self.assertEqual(memory((foe, 'balloon', None, 0), (foe, '-balloon', None, 0)), gone('Air Balloon'))
        # what it holds is named while it goes on holding it: the last event told is the one that stands
        self.assertEqual(memory((foe, 'toxicorb', None, 0), (foe, 'flameorb', None, 0), (foe, 'shellbell', None, 0)),
                         held('Shell Bell'))
        self.assertEqual(memory((foe, '+blacksludge', None, 0), (foe, '-blacksludge', None, 0)), held('Black Sludge'))
        self.assertEqual(memory((foe, 'mega', None, 'Scizor-Mega')), held('Scizorite'))  # the stone, not the form
        # done to the foe's Pokemon: the one the event names as its target
        self.assertEqual(memory((mine, 'knockoff', foe, 'Choice Band')), gone('Choice Band'))
        self.assertEqual(memory((mine, 'rockyhelmet', foe, 0)), held('Rocky Helmet'))
        self.assertEqual(memory((mine, 'trick', foe, 0), (foe, 'obtain', None, 'Leftovers')), held('Leftovers'))
        self.assertEqual(memory((mine, 'trick', foe, 0)), {})            # gone, and which one was never told
        # what makes no text tells nothing, though the engine logs it: a berry eaten, a thrown item
        for quiet in ((foe, 'Figy Berry', None, 0), (foe, 'fling', None, 'Choice Band')):
            self.assertEqual(memory(quiet), {}, quiet)
        # Frisk tells what it saw of the one it frisked; Incinerate tells what burned (pending issue 139)
        self.assertEqual(memory((mine, '+frisk', foe, 'Focus Sash')), held('Focus Sash'))
        self.assertEqual(memory((foe, 'burnitem', None, 'Sitrus Berry')), gone('Sitrus Berry'))
        # what my Pokemon did, and what was done to them, tells nothing about what the foe holds
        self.assertEqual(memory((mine, 'use_item', None, 'Leftovers'), (foe, 'knockoff', mine, 'Leftovers')), {})
        self.assertEqual(memory((foe, 'switch', None, 'Something')), {})
        self.assertEqual(memory((foe, 'leftovers', None, 0)), held('Leftovers'))

    @quiet
    def test_the_foe_items_show_in_its_block_and_nowhere_else(self):
        encoder, t = Encoder(), tables()
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        env.step({0: 2, 1: 0})
        my_pivot, slot = env.players[0].pivot, env.players[1].pivot
        players = env.game.players
        mine = spoken_of(env.players[0].pkms[my_pivot], players)      # as the log is told of them
        foe = spoken_of(env.players[1].pkms[slot], players)
        knocked = Memory(0)
        knocked.feed([(mine, 'knockoff', foe, 'Choice Band')])
        self.assertEqual(knocked.foe_item, {slot: [t.items['Choice Band'], 1.0, 1.0]})
        x, ids = encoder.encode(env.state(0), knocked)
        for k in range(12):
            block = x[k * MON_FEATS:(k + 1) * MON_FEATS]
            known, gone = (1.0, float(env.players[0].pkms[k].item is None)) if k < 6 else \
                (float(k == 6 + slot), float(k == 6 + slot))
            self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE]), (known, gone), k)
        self.assertEqual(ids[7 * (6 + slot) + 2], t.items['Choice Band'])
        self.assertEqual(set(ids[7 * k + 2] for k in range(6, 12) if k != 6 + slot), {0})
        # Frisk names the item of the foe's active (pending issue 139): told as held
        frisked = Memory(0)
        frisked.feed([(mine, '+frisk', foe, 'Focus Sash')])
        x, ids = encoder.encode(env.state(0), frisked)
        block = x[(6 + slot) * MON_FEATS:(7 + slot) * MON_FEATS]
        self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE], ids[7 * (6 + slot) + 2]),
                         (1.0, 0.0, t.items['Focus Sash']))


class Mapping(unittest.TestCase):
    """What the encoder makes of an observation made under the information contract."""

    @quiet
    def test_the_constants(self):
        self.assertEqual(MAPPING, 1)
        self.assertEqual(COUNTED, frozenset(LEFT))
        self.assertEqual(sorted(COUNTED), ['disable', 'embargo', 'encore', 'healblock',
                                           'magnetrise', 'taunt', 'telekinesis', 'yawn'])
        for name, mean in MEAN.items():
            self.assertTrue(name == 'sleep' or (name in VSTATUS and name not in COUNTED), name)
            self.assertTrue(0.0 < mean <= 1.0, name)
        self.assertEqual(A_FLAG, 0.25)
        self.assertEqual(sorted(MEAN), ['confusion', 'curse', 'partiallytrapped', 'sleep', 'smackdown', 'substitute'])
        # mapping 1 is this table: a checkpoint's meta says 1 and it is to see these features for it.  Another
        # number here is another mapping (``MAPPING``), not a correction
        self.assertEqual(MEAN, {'sleep': 0.2535, 'confusion': 0.4889, 'partiallytrapped': 0.7734,
                                'substitute': 0.8314, 'curse': 1.0, 'smackdown': 1.0})

    def _foe(self, **info):
        """The features and the ids of the foe's first Pokemon in an observation made by hand."""
        encoder = Encoder()
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        env.step({0: 2, 1: 0})                                   # the leads
        state = copy.deepcopy(env.state(0))
        info = dict({'status': None, 'status_turn': 0, 'vstatus': {}, 'item': 'unrevealed'}, **info)
        state['foe_team']['pkms'][0].update(info)
        x, ids = encoder.encode(state, None)
        return x[6 * MON_FEATS:7 * MON_FEATS].tolist(), ids[6 * 7:7 * 7].tolist(), info

    def test_by_hand_what_is_filled(self):
        block, _, _ = self._foe(status='slp', status_turn=0)           # a sleeping foe: its turns are not told
        self.assertAlmostEqual(block[TURNS], MEAN['sleep'], places=6)
        block, _, _ = self._foe(status='slp', status_turn=2)           # told after all: the count, as before
        self.assertEqual(block[TURNS], 0.5)
        block, _, _ = self._foe(status='tox', status_turn=3)           # a bad poison is counted in the open
        self.assertEqual(block[TURNS], 0.75)
        for name, expected in (('confusion', MEAN['confusion']), ('partiallytrapped', MEAN['partiallytrapped']),
                               ('substitute', MEAN['substitute']), ('curse', MEAN['curse']),
                               ('smackdown', MEAN['smackdown']),
                               ('leechseed', A_FLAG), ('flinch', A_FLAG), ('attract', A_FLAG)):
            block, _, _ = self._foe(vstatus={name: 1})
            self.assertAlmostEqual(block[VSTATUS_AT + VSTATUS_INDEX[name]], expected, places=6)
            self.assertAlmostEqual(sum(block[VSTATUS_AT:VSTATUS_AT + len(VSTATUS)]), expected, places=6)
        for name in sorted(COUNTED):                                     # counted from the announcements
            for count, expected in ((1, 0.25), (3, 0.75), (5, 1.0)):
                block, _, _ = self._foe(vstatus={name: count})
                self.assertEqual(block[VSTATUS_AT + VSTATUS_INDEX[name]], expected, (name, count))

    def test_by_hand_the_item_in_three_states(self):
        t = tables()
        for item, expected in (('unrevealed', (0.0, 0.0, 0)), ('Focus Sash', (1.0, 0.0, t.items['Focus Sash'])),
                               (None, (0.0, 1.0, 0))):                  # gone, and which one was never told
            block, ids, _ = self._foe(item=item)
            self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE], ids[2]), expected, item)

    def test_by_hand_the_memory_names_a_gone_item(self):
        t = tables()
        encoder, t = Encoder(), tables()
        block, the_ids, _ = self._foe(item=None, status='slp')         # gone and asleep: neither told as the truth
        self.assertAlmostEqual(block[TURNS], MEAN['sleep'], places=6)
        self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE], the_ids[2]), (0.0, 1.0, 0))
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        env.step({0: 2, 1: 0})
        state = copy.deepcopy(env.state(0))
        state['foe_team']['pkms'][0].update(item=None, status='slp')
        memory = Memory(0)
        memory.feed([(_actor(0, 0), 'knockoff', _actor(1, 0), 'Choice Band')])
        x, ids = encoder.encode(state, memory)
        block, the_ids = x[6 * MON_FEATS:7 * MON_FEATS].tolist(), ids[6 * 7:7 * 7].tolist()
        self.assertAlmostEqual(block[TURNS], MEAN['sleep'], places=6)
        self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE], the_ids[2]), (1.0, 1.0, t.items['Choice Band']))

    @quiet
    def test_the_own_side_differs_from_the_truth_only_in_what_is_drawn(self):
        """Over whole battles, mine as told against mine by the truth: the same features except what the contract
        hides of the seat's own side too (pending issue 136) -- the sleeper's turns and the drawn counts, told as
        flags and zeros."""
        encoder = Encoder()
        rng, env = random.Random(12), BattleEnv([EnvPlayer(), EnvPlayer()])
        points = differing = 0
        drawn = {TURNS} | set(VSTATUS_AT + i for i in range(len(VSTATUS)))
        for told, truth, memory in _told_and_truth(env, rng, games=6):
            x, ids = encoder.encode(told, memory)
            back = dict(told, my_team=truth['my_team'], foe_team=told['foe_team'])
            y, ids_y = encoder.encode(back, memory)
            self.assertEqual(ids[:6 * 7].tolist(), ids_y[:6 * 7].tolist())   # no ids on my side are hidden
            for k in range(6):
                block_told, block_truth = x[k * MON_FEATS:(k + 1) * MON_FEATS], y[k * MON_FEATS:(k + 1) * MON_FEATS]
                for at in range(MON_FEATS):
                    if block_told[at] != block_truth[at]:
                        self.assertIn(at, drawn, (k, at, block_told[at], block_truth[at]))
                        differing += 1
                points += 1
        self.assertGreater(points, 800)
        self.assertGreater(differing, 0)

    def test_by_hand_the_own_side_is_encoded_as_it_always_was(self):
        """The encoder maps what it is given, mine included, and nothing is filled on my side: the count it is
        given is the count it feeds, the sleeper's turns are its turns, the substitute is its blood over the
        quarter of my maximum HP (the formulas of before the mapping).  What the projection hands my side since
        pending issue 136 (flags, a sleeper's 0) maps through the same table: the flag test below."""
        encoder = Encoder()
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        env.step({0: 2, 1: 0})                                   # the leads
        state = copy.deepcopy(env.state(0))
        mine = state['my_team']['pkms'][0]
        maxhp = mine['maxhp']
        mine.update(status='slp', status_turn=2, vstatus={'confusion': 2, 'taunt': 1, 'substitute': maxhp / 8.0,
                                                          'leechseed': 1, 'flinch': 1})
        block = encoder.encode(state, None)[0][:MON_FEATS].tolist()
        self.assertEqual(block[TURNS], 0.5)                      # two rounds left: told, and fed as told
        for name, expected in (('confusion', 0.5), ('taunt', 0.25), ('substitute', 0.5), ('leechseed', 0.25),
                               ('flinch', 0.25)):
            self.assertEqual(block[VSTATUS_AT + VSTATUS_INDEX[name]], expected, name)
        mine.update(status=None, status_turn=0, vstatus={})
        block = encoder.encode(state, None)[0][:MON_FEATS].tolist()
        self.assertEqual((block[TURNS], sum(block[VSTATUS_AT:VSTATUS_AT + len(VSTATUS)])), (0.0, 0.0))
        mine.update(status='slp', status_turn=0)                # asleep and told nothing is left: 0, not the mean
        self.assertEqual(encoder.encode(state, None)[0][TURNS], 0.0)

    @quiet
    def test_what_differs_from_the_truth_is_what_is_not_told_and_there_it_is_the_mean(self):
        encoder = Encoder()
        t = encoder.t
        rng, env = random.Random(13), BattleEnv([EnvPlayer(), EnvPlayer()])
        # where the features may differ: the other side's counts, flags, item, weight and pp, and the field's counts
        # (the other side's screens: the seat's own are told whole)
        allowed = {WEATHER_LEFT, TERRAIN_LEFT}
        for k in range(6, 12):
            at = k * MON_FEATS
            allowed |= {at + TURNS, at + ITEM_KNOWN, at + ITEM_GONE, at + WEIGHT_AT}
            allowed |= set(at + VSTATUS_AT + i for i in range(len(VSTATUS)))   # a flag, or the public count
            allowed |= set(at + MOVES + MOVE_FEATS * i + 1 for i in range(4))
        told_of = dict((name, [float('inf'), float('-inf'), 0]) for name in ['sleep'] + list(VSTATUS))   # truth: least, most, n

        def span(name, value):
            """The truth made ``value`` of the status ``name`` once."""
            low, high, n = told_of[name]
            told_of[name] = [min(low, value), max(high, value), n + 1]

        points = filled = items = 0
        for told, truth, memory in _told_and_truth(env, rng, games=12):
            x, ids = encoder.encode(told, memory)
            y, ids_y = encoder.encode(_as_the_truth_has_it(told, truth), memory)
            self.assertEqual((x.shape, ids.shape), (y.shape, ids_y.shape))
            differing = set(np.flatnonzero(x != y).tolist())
            self.assertTrue(differing <= allowed | set(SCREENS_AT[3 * (1 - memory.pid):3 * (2 - memory.pid)]),
                            sorted(differing - allowed)[:5])     # the screens of the other side, at most
            for k in range(6, 12):                     # the ids: the item of a Pokemon of the other side, at most
                a, b = ids[7 * k:7 * k + 7].tolist(), ids_y[7 * k:7 * k + 7].tolist()
                self.assertEqual(a[:2] + a[3:], b[:2] + b[3:], k)
            at = 6 * MON_FEATS
            for slot, (info, real) in enumerate(zip(told['foe_team']['pkms'], truth['foe_team']['pkms'])):
                at = (6 + slot) * MON_FEATS
                if info['status'] == 'slp' and not info['status_turn']:
                    self.assertAlmostEqual(float(x[at + TURNS]), MEAN['sleep'], places=6)
                    filled += 1
                if real['status'] == 'slp':            # what the truth made of it, for the mean to lie in
                    span('sleep', float(y[at + TURNS]))
                for i, name in enumerate(VSTATUS):
                    if not real['vstatus'].get(name):
                        continue
                    span(name, float(y[at + VSTATUS_AT + i]))
                    if name not in COUNTED:
                        self.assertAlmostEqual(float(x[at + VSTATUS_AT + i]), MEAN.get(name, A_FLAG), places=6, msg=name)
                    else:                              # what the announcements leave, by the old formula
                        count = info['vstatus'].get(name, 0)
                        self.assertEqual(x[at + VSTATUS_AT + i], (count if count < 4.0 else 4.0) * 0.25, name)
                    filled += 1
                # the item: what the observation says and what the announcements told the memory are one answer
                entry = memory.told.items.get((1 - memory.pid, slot))
                expected = 'unrevealed' if entry is None else (entry[1] if entry[0] else None)
                self.assertEqual(info['item'], expected, (slot, info['item'], entry))
                known, gone = (0.0, 0.0) if entry is None else (1.0, 0.0 if entry[0] else 1.0)
                self.assertEqual((x[at + ITEM_KNOWN], x[at + ITEM_GONE]), (known, gone), slot)
                self.assertEqual(ids[7 * (6 + slot) + 2], t.items[entry[1]] if entry and entry[1] else 0)
                items += entry is not None
            points += 1
        self.assertGreater(points, 1500)
        self.assertGreater(filled, 100)
        self.assertGreater(items, 100)
        # every fill lies within the range of what the truth made of the status in these battles
        for name, (low, high, n) in told_of.items():
            if n and name not in COUNTED:
                mean = MEAN.get(name, A_FLAG)
                self.assertTrue(low - 1e-6 <= mean <= high + 1e-6, (name, low, high, n))
        for name in ('sleep', 'confusion', 'substitute'):       # there was something to fill
            self.assertGreater(told_of[name][2], 0, name)


class TablesTests(unittest.TestCase):

    def test_ids_are_unique_and_start_at_one(self):
        t = tables()
        for names in (t.species, t.moves, t.items, t.abilities):
            ids = sorted(set(names.values()))          # a name with blanks around it shares its id
            self.assertEqual(ids, list(range(1, len(ids) + 1)))
        self.assertEqual(len(t.base), len(t.species) + 1)
        self.assertEqual(len(t.move), len(set(t.moves.values())) + 1)
        self.assertIs(tables(), t)

    def test_move_facts_and_type_effects(self):
        t = tables()
        self.assertEqual(t.move[t.moves['Earthquake']][1:], ((1.0, 0.0, 0.5, 1.0, 0.0), TYPES.index('Ground')))
        self.assertEqual(t.move[t.moves['Thunderbolt']][1], (0.0, 1.0, 0.45, 1.0, 0.0))
        self.assertEqual(t.move[t.moves['Toxic']][1], (0.0, 0.0, 0.0, 0.9, 0.0))
        doubled, none, plain = (2.0, EFFECT[2.0]), (0.0, -1.0), (1.0, 0.0)
        halved, quarter = (0.5, EFFECT[0.5]), (0.25, EFFECT[0.25])
        self.assertEqual(t.effect(t.moves['Earthquake'], ('Electric',)), doubled)
        self.assertEqual(t.effect(t.moves['Thunderbolt'], ('Ground', 'Flying')), none)
        self.assertEqual(t.effect(t.moves['Waterfall'], ('Water',)), halved)
        self.assertEqual(t.effect(t.moves['Waterfall'], ('Water', 'Dragon')), quarter)
        self.assertEqual(t.effect(t.moves['Waterfall'], ('Water', 'Fire')), (1.0, 0.0))     # 0.5 x 2
        self.assertEqual(t.effect(t.moves['Close Combat'], ('Normal',)), doubled)
        self.assertEqual(t.effect(t.moves['Hyper Beam'], ('Ghost',)), none)
        self.assertEqual(t.effect(t.moves['Toxic'], ('Steel',)), plain)           # a status move

    def test_names_with_blanks_and_names_nobody_has(self):
        t = tables()
        self.assertEqual(t.moves['Substitute  '], t.moves['Substitute '])
        self.assertGreater(t.moves['Substitute '], 0)
        self.assertEqual(t.moves['unrevealed'], 0)
        self.assertEqual(t.moves['No Such Move'], 0)
        self.assertEqual(t.items[None], 0)
        self.assertEqual(t.abilities['unrevealed'], 0)

    @quiet
    def test_every_preset_team_is_covered(self):
        t = tables()
        teams = 0
        for tid in list_preset_team_ids():
            try:
                team = read_team_by_id(tid)
            except Exception:                  # no preset should fail any more; kept as a guard
                continue
            teams += 1
            for pkm in team:
                self.assertIn(pkm.name, t.species, (tid, pkm.name))
                if pkm.item is not None:       # an itemless slot is legal (preset 152 has one)
                    self.assertTrue(t.items[pkm.item] > 0, (tid, pkm.item))
                self.assertTrue(t.abilities[pkm.ability] > 0, (tid, pkm.ability))
                for move in pkm.moves:
                    self.assertTrue(t.moves[move] > 0, (tid, move))
        self.assertGreater(teams, 40)


if __name__ == '__main__':
    unittest.main()
