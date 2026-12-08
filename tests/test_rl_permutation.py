"""Tests of the relabelling of a battle (``ai.neural.permutation``).

Run from the repository root::

    python -m unittest tests.test_rl_permutation -v

They need nothing but the engine itself and numpy.

At every decision point of battles of random actions, renamings are drawn (the bench, the other side's
bench, the move slots) and what the encoder makes of the renamed observation the long way -- through a
renamed state and a renamed memory -- must be what the short way makes by moving coordinates; the mask
must be the renamed mask, the engine's own included.  And a second battle is played with every place of
both teams renamed before the lead, the actions of the first renamed as they are handed to it: what it
tells a seat must be the first battle's observation under the renaming, all game.
"""
import random
import sys
import unittest

import numpy as np

ROOT = __file__[:__file__.rindex('/tests/')]
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lib.read_team import read_team_by_id   # noqa: E402
from ai.neural import BattleEnv, Encoder, EnvPlayer, Memory   # noqa: E402
from ai.neural.encode import mask_from_state   # noqa: E402
from ai.neural.env import since   # noqa: E402
from ai.neural.permutation import (Relabel, bench_of, relabel_ids, relabel_mask, relabel_state, relabel_x,  # noqa: E402
                                   relabelled, restore, struggling)
from tests.battle_steps import requests   # noqa: E402

PRESETS = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)
GAMES = 4                 # battles of random actions


def _same(a, b):
    return np.array_equal(np.asarray(a), np.asarray(b))


class _Battle:
    """The decision points of battles of random actions on ``env``, with a memory fed as
    ``ai.neural.decisions`` feeds one: every public event exactly once, before the decision is looked at."""

    def __init__(self, env, rng):
        self.env, self.rng, self.memories, self.cursor, self.actions = env, rng, [Memory(0), Memory(1)], (0, 0), {}

    def start(self, teams, seed):
        self.env.reset(teams, seed)
        self.memories, self.cursor = [Memory(0), Memory(1)], (0, 0)

    def look(self, pid, in_turn):
        events, self.cursor = since(self.env.log, self.cursor)
        if events:
            for memory in self.memories:
                memory.feed(events)
        return {'pid': pid, 'in_turn': in_turn, 'state': self.env.state(pid), 'mask': self.env.action_mask(pid),
                'memory': self.memories[pid]}

    def play_on(self, forced):
        """One request answered with random actions (left in ``self.actions``, by pid).  ``forced`` collects, in
        order, ``(the look, the action)`` of every switch the engine asked for inside the turn.  The looks of
        the request are returned."""
        looks = [self.look(pid, False) for pid in self.env.to_act]
        self.actions = dict((pid, self.env.random_action(pid, self.rng)) for pid in self.env.to_act)

        def in_turn(env, pid):
            action = self.env.random_action(pid, self.rng)
            forced.append((self.look(pid, True), action))
            return action
        self.env.step(self.actions, in_turn=in_turn)
        return looks

    def follow(self, actions, inside, forced):
        """One request answered with ``actions`` (by pid); a switch the engine asks for inside the turn gets the
        next of ``inside[pid]``.  ``forced`` collects the looks of those; the looks of the request are returned."""
        looks = [self.look(pid, False) for pid in self.env.to_act]

        def in_turn(env, pid):
            forced.append((self.look(pid, True), None))
            return inside[pid].pop(0)
        self.env.step(actions, in_turn=in_turn)
        return looks


def _renamings(rng, state):
    """A renaming of every kind for the observation ``state``."""
    mine, foe, pivot = state['my_team'], state['foe_team'], state['my_team']['pivot']
    return [
        ('the bench', Relabel.draw(rng, bench=bench_of(mine))),
        ('the other bench', Relabel.draw(rng, foe_bench=bench_of(foe))),
        ('the moves of the active', Relabel.draw(rng, moves=(pivot,) if pivot >= 0 else ())),
        ('the moves of the team', Relabel.draw(rng, moves=range(6))),
        ('the moves of the other team', Relabel.draw(rng, foe_moves=range(6))),
        ('everything', Relabel.draw(rng, bench=bench_of(mine), foe_bench=bench_of(foe), moves=range(6),
                                    foe_moves=range(6))),
    ]


def _set(info):
    """The moves of a Pokemon as a set, whatever their places."""
    return sorted((move.get('name'), move.get('pp')) for move in info['moves'] if move.get('name'))


def _placed(preset, to):
    """The preset team built again (so that it is its own) with its Pokemon where ``to`` names them."""
    team = read_team_by_id(preset, rng=random.Random(0))
    out = [None] * len(team)
    for place, pkm in enumerate(team):
        out[to[place]] = pkm
    return out


class RenamingTests(unittest.TestCase):
    def setUp(self):
        self.env = BattleEnv([EnvPlayer(), EnvPlayer()])
        self.encoder = Encoder()

    def _check(self, look, game, encoder):
        """Every kind of renaming at the decision point ``look``; how many were drawn and had nothing to rename."""
        state, pivot = look['state'], look['state']['my_team']['pivot']
        x, ids = encoder.encode(state, look['memory'])
        drawn, skipped = 0, 0
        for name, relabel in _renamings(self.rng, state):
            if relabel.identity:
                skipped += 1
                continue
            drawn += 1
            where = 'game %d, seat %d, round %d, %s, %s' % (game, look['pid'], state['round'],
                                                           'a forced switch' if look['in_turn'] else self.env.kind, name)
            other, other_ids, other_mask = relabelled(state, look['memory'], relabel, encoder, look['in_turn'])
            self.assertTrue(_same(other, relabel_x(x, relabel)), 'the features: ' + where)
            self.assertTrue(_same(other_ids, relabel_ids(ids, relabel)), 'the ids: ' + where)
            out_of_moves = struggling(state)
            self.assertTrue(_same(other_mask, relabel_mask(look['mask'], relabel, pivot, out_of_moves)),
                            "the engine's mask: " + where)
            self.assertTrue(_same(other_mask, relabel_mask(mask_from_state(state, look['in_turn']), relabel, pivot,
                                                           out_of_moves)), "the state's mask: " + where)
            back = relabel.inverse()
            self.assertTrue(_same(relabel_x(other, back), x), 'the features, undone: ' + where)
            self.assertTrue(_same(relabel_ids(other_ids, back), ids), 'the ids, undone: ' + where)
            self.assertTrue(_same(relabel_mask(other_mask, back, relabel.mine[pivot], out_of_moves), look['mask']),
                            'the mask, undone: ' + where)
            self.assertTrue(_same(restore(other_mask, relabel, pivot, out_of_moves), look['mask']),
                            'a policy brought back: ' + where)
            # the same Pokemon, where their new names put them
            renamed = relabel_state(state, relabel)
            for side, to in (('my_team', relabel.mine), ('foe_team', relabel.foe)):
                old, new = state[side]['pkms'], renamed[side]['pkms']
                self.assertEqual(renamed[side]['pivot'], to[state[side]['pivot']] if state[side]['pivot'] >= 0 else -1,
                                 where)
                for place, info in enumerate(old):
                    moved = new[to[place]]
                    self.assertEqual((moved['name'], moved['hp_perc'], moved['alive'], moved['id']),
                                     (info['name'], info['hp_perc'], info['alive'], to[place]), where)
                    self.assertEqual(_set(moved), _set(info), where)
        return drawn, skipped

    def test_the_short_way_is_the_long_way(self):
        self.rng = random.Random(11)
        battle, looked, drawn, skipped = _Battle(self.env, self.rng), 0, 0, 0
        for game in range(GAMES):
            battle.start((rng_team(self.rng), rng_team(self.rng)), seed=game)
            for _ in requests(self.env):
                forced = []
                looks = battle.play_on(forced)
                for look, _ in forced + [(item, None) for item in looks]:
                    looked += 1
                    a, b = self._check(look, game, self.encoder)
                    drawn, skipped = drawn + a, skipped + b
        print('\ndecision points %d: relabelings drawn %d, nothing to rename %d' % (looked, drawn, skipped))
        self.assertGreater(looked, 150)
        self.assertGreater(drawn, 800)

    def test_the_engine_plays_the_renamed_battle_the_same(self):
        """Two battles of one seed: the second with every place of both teams renamed before the lead and the
        actions renamed.  What the second tells a seat is the first's observation under its renaming, all game."""
        rng = random.Random(5)
        env_a, env_b = BattleEnv([EnvPlayer(), EnvPlayer()]), BattleEnv([EnvPlayer(), EnvPlayer()])
        points = 0
        for game in range(GAMES):
            presets = (rng.choice(PRESETS), rng.choice(PRESETS))
            mine = [Relabel.draw(rng, bench=range(6)) for _ in range(2)]
            named = lambda pid, action: int(mine[pid].action_ids()[action])
            battle_a, battle_b = _Battle(env_a, rng), _Battle(env_b, rng)
            battle_a.start([read_team_by_id(preset, rng=random.Random(0)) for preset in presets], seed=game)
            battle_b.start([_placed(preset, relabel.mine) for preset, relabel in zip(presets, mine)], seed=game)
            for _ in requests(env_a):
                self.assertEqual((env_b.kind, env_b.to_act), (env_a.kind, env_a.to_act), 'game %d' % game)
                forced_a, forced_b = [], []
                looks_a = battle_a.play_on(forced_a)
                looks_b = battle_b.follow(
                    dict((pid, named(pid, battle_a.actions[pid])) for pid in battle_a.actions),
                    dict((pid, [named(pid, action) for look, action in forced_a if look['pid'] == pid]) for pid in (0, 1)),
                    forced_b)
                for look_a, look_b in zip(looks_a + [look for look, _ in forced_a],
                                          looks_b + [look for look, _ in forced_b]):
                    pid, state = look_a['pid'], look_a['state']
                    both = Relabel(mine=mine[pid].mine, foe=mine[1 - pid].mine)
                    x_a, ids_a = self.encoder.encode(state, look_a['memory'])
                    x_b, ids_b = self.encoder.encode(look_b['state'], look_b['memory'])
                    where = 'game %d, seat %d, round %d' % (game, pid, state['round'])
                    self.assertTrue(_same(x_b, relabel_x(x_a, both)), 'the features: ' + where)
                    self.assertTrue(_same(ids_b, relabel_ids(ids_a, both)), 'the ids: ' + where)
                    self.assertTrue(_same(look_b['mask'], relabel_mask(look_a['mask'], both, state['my_team']['pivot'],
                                                                    struggling(state))), 'the mask: ' + where)
                    points += 1
            self.assertEqual(env_b.illegal, 0, 'game %d: a renamed action was not legal in the renamed battle' % game)
            self.assertEqual((env_b.winner, env_b.outcome, len(env_b.trace)),
                             (env_a.winner, env_a.outcome, len(env_a.trace)), 'game %d' % game)
        print('\nbattles played twice: %d, decision points compared: %d' % (GAMES, points))
        self.assertGreater(points, 150)

    def test_an_action_that_names_no_slot_keeps_its_name(self):
        """Battles in which every Pokemon begins out of moves: its action 0 is Struggle, whatever the slots of
        its set are called, and the renaming of a slot must not move it."""
        self.rng = random.Random(17)
        rng = self.rng
        battle, looked, out_of_moves, drawn = _Battle(self.env, rng), 0, 0, 0
        for game in range(GAMES):
            teams = []
            for _ in range(2):
                team = read_team_by_id(rng_team(rng), rng=random.Random(0))
                for pkm in team:
                    pkm.pp = [0] * len(pkm.pp)
                teams.append(team)
            battle.start(teams, seed=game)
            for _ in requests(self.env):
                forced = []
                looks = battle.play_on(forced)
                for look, _ in forced + [(item, None) for item in looks]:
                    looked += 1
                    out_of_moves += struggling(look['state'])
                    drawn += self._check(look, game, self.encoder)[0]
        print('\ndecision points %d, of a Pokemon out of moves %d: relabelings drawn %d' % (looked, out_of_moves, drawn))
        self.assertGreater(out_of_moves, 20)
        self.assertGreater(drawn, 800)

    def test_what_is_asked_is_renamed_and_nothing_else(self):
        rng = random.Random(3)
        full = Relabel.draw(rng, bench=(1, 3, 5), foe_bench=(0, 2), moves=(4,), foe_moves=(1, 1, 5))
        self.assertEqual([full.mine[place] for place in (0, 2, 4)], [0, 2, 4])          # not asked: keep their names
        self.assertEqual(sorted(full.mine[place] for place in (1, 3, 5)), [1, 3, 5])    # asked: a renaming of those
        self.assertEqual([full.foe[place] for place in (1, 3, 4, 5)], [1, 3, 4, 5])
        self.assertEqual([place for place in range(6) if full.my_moves[place] != (0, 1, 2, 3)], [4])
        self.assertEqual([place for place in range(6) if full.foe_moves[place] != (0, 1, 2, 3)], [1, 5])
        one = Relabel.draw(rng, moves=(2, 2))
        self.assertEqual((one.mine, one.foe), (tuple(range(6)), tuple(range(6))))
        self.assertEqual([place for place in range(6) if one.my_moves[place] != (0, 1, 2, 3)], [2])
        self.assertFalse(one.identity)
        self.assertTrue(Relabel().identity)
        self.assertTrue(Relabel.draw(rng).identity)
        self.assertEqual(Relabel(mine=full.mine, foe=full.foe).inverse().inverse(), Relabel(mine=full.mine, foe=full.foe))
        plain, cycle = (0, 1, 2, 3), (1, 2, 3, 0)
        turned = Relabel(mine=(1, 0, 2, 3, 4, 5), my_moves=[cycle] + [plain] * 5)
        # undone: the places back, and the move slots of the Pokemon that was renamed, where it is now
        self.assertEqual(turned.inverse().my_moves, tuple([plain, (3, 0, 1, 2)] + [plain] * 4))
        self.assertEqual(turned.inverse().inverse(), turned)
        self.assertTrue(_same(Relabel().index(), np.arange(self.encoder.dim)))
        self.assertTrue(_same(Relabel().id_index(), np.arange(self.encoder.n_ids)))
        self.assertTrue(_same(Relabel().action_ids(), np.arange(18)))
        with self.assertRaises(ValueError):
            Relabel(mine=(0, 1, 2))
        with self.assertRaises(ValueError):
            Relabel(my_moves=[(0, 1, 2)] * 6)
        # a mask over renamed ids comes back under the old names
        relabel = Relabel(mine=(1, 0, 2, 3, 4, 5), my_moves=[(2, 3, 0, 1)] * 6)
        mask = np.array([1, 0, 1, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0], dtype=bool)   # legal: 0 2 3 8 10 13 15 16
        self.assertEqual(np.flatnonzero(relabel_mask(mask, relabel, pivot=0)).tolist(), [0, 1, 2, 8, 10, 12, 15, 16])
        self.assertTrue(_same(restore(relabel_mask(mask, relabel, 0), relabel, 0), mask))
        # out of moves: only the 0 is legal and it is Struggle, not the first slot
        struggle = np.array([1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0], dtype=bool)
        self.assertEqual(np.flatnonzero(relabel_mask(struggle, relabel, pivot=0, struggle=True)).tolist(), [0, 13])
        self.assertEqual(np.flatnonzero(relabel_mask(struggle, relabel, pivot=0, struggle=False)).tolist(), [2, 13])
        self.assertTrue(_same(restore(relabel_mask(struggle, relabel, 0, True), relabel, 0, True), struggle))


def rng_team(rng):
    return rng.choice(PRESETS)


if __name__ == '__main__':
    unittest.main()
