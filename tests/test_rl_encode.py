"""Tests of the observation encoder (``ai.neural.encode``).

Run from the repository root::

    python -m unittest tests.test_rl_encode -v

They need nothing but the engine itself and numpy.

The central test plays random battles and checks at every decision point (the
lead, a turn, a replacement, a switch forced inside a turn) that the mask the
encoder derives from the observation alone is the one the engine allows.  The
others check that the features say what the observation says, that nothing
hidden about the foe goes in, and what the ``Memory`` makes of the events.
"""
import contextlib
import io
import os
import random
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402

from lib.read_team import list_preset_team_ids, read_team_by_id   # noqa: E402
from ai.neural import BattleEnv, Encoder, EnvPlayer, Memory      # noqa: E402
from ai.neural.encode import (EFFECT, FIELD_FEATS, MEM_FEATS, MEGA_EVOLUTION, MON_FEATS, MOVE_FEATS, NONE,  # noqa: E402
                           PLAIN, STAGES, STATUSES, SWITCHED, TERRAINS, TYPES, VSTATUS, WEATHERS, Z_USED,
                           _side, mask_from_state, tables)
from tests.battle_steps import requests                                     # noqa: E402

PRESETS = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)   # team/49 is the Ditto team
STATS_OF = ('atk', 'def', 'spa', 'spd', 'spe')

# where the single features sit in a Pokemon's block, counted as ``Encoder.LAYOUT`` tells it
TYPE_AT = 6 + 2
ABILITY_KNOWN = TYPE_AT + len(TYPES)
ITEM_KNOWN, ITEM_GONE, HP = ABILITY_KNOWN + 1, ABILITY_KNOWN + 2, ABILITY_KNOWN + 3
STATS = HP + 1
STATUS = STATS + 6 + 2 + 1 + 1
STAGES_AT = STATUS + len(STATUSES) + 1
VSTATUS_AT = STAGES_AT + len(STAGES)
ALIVE = VSTATUS_AT + len(VSTATUS)
USABLE, Z_OK = ALIVE + 4, ALIVE + 8
MOVES = Z_OK + 4
assert MOVES + 4 * MOVE_FEATS + 2 == MON_FEATS
FIELD_AT = 12 * MON_FEATS + 24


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


def _actor(pid, slot=None):
    """A stand-in for the Player of ``pid`` or, with ``slot``, for the Pokemon in that team slot."""
    if slot is None:
        return types.SimpleNamespace(pid=pid)
    return types.SimpleNamespace(pkm_id=slot, player=types.SimpleNamespace(pid=pid))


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
                self.assertEqual(block[STATUS + n_statuses], turns * 0.25 if 0 <= turns <= 4 else
                                 (1.0 if turns > 4 else 0.0))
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
        t = tables()
        foe, mine = _actor(1, 3), _actor(0, 0)

        def memory(*events):
            mem = Memory(0)
            mem.feed([dict(zip(('actor', 'event', 'target', 'val'), event)) for event in events])
            return mem.foe_item

        self.assertEqual(memory((foe, 'use_item', None, 'Leftovers')), {3: [t.items['Leftovers'], 1.0, 1.0]})
        self.assertEqual(memory((foe, 'Figy Berry', None, 0)), {3: [t.items['Figy Berry'], 1.0, 1.0]})   # a berry
        self.assertEqual(memory((foe, 'Something Odd', None, 0)), {})                    # not an item: nothing
        self.assertEqual(memory((mine, 'knockoff', foe, 'Focus Sash')), {3: [t.items['Focus Sash'], 1.0, 1.0]})
        self.assertEqual(memory((foe, 'obtain', None, 'Choice Specs')), {3: [t.items['Choice Specs'], 1.0, 0.0]})
        self.assertEqual(memory((foe, 'balloon', None, 0), (foe, '-balloon', None, 0)),
                         {3: [t.items['Air Balloon'], 1.0, 1.0]})
        # what my Pokemon did, and what was done to them, tells nothing about what the foe holds
        self.assertEqual(memory((mine, 'use_item', None, 'Leftovers'), (foe, 'knockoff', mine, 'Leftovers')), {})
        self.assertEqual(memory((foe, 'switch', None, 'Something')), {})

    @quiet
    def test_the_foe_items_show_in_its_block_and_nowhere_else(self):
        encoder, t = Encoder(), tables()
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        env.step({0: 2, 1: 0})
        my_pivot, slot = env.players[0].pivot, env.players[1].pivot
        mine, foe = env.players[0].pkms[my_pivot], env.players[1].pkms[slot]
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
        # Frisk tells the item of the foe's active as it comes in: known, and still held
        frisked = Memory(0)
        frisked.feed([(mine, 'identify', None, 'Focus Sash')])
        x, ids = encoder.encode(env.state(0), frisked)
        block = x[(6 + slot) * MON_FEATS:(7 + slot) * MON_FEATS]
        self.assertEqual((block[ITEM_KNOWN], block[ITEM_GONE], ids[7 * (6 + slot) + 2]),
                         (1.0, 0.0, t.items['Focus Sash']))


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
