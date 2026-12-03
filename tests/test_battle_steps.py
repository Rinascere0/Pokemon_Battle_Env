"""Tests of the battle loops of the tests (``tests/battle_steps.py``): the bound that ends a battle which never ends.

Run from the repository root::

    python -m unittest tests.test_battle_steps -v

A loop over a battle that ends yields once for each of its requests.  A battle that is still going at the
bound fails the test with what it was doing; it is never taken for a battle that ended.  The bound is
measured against the longest kind of battle there is: one that runs out of the environment's rounds.
"""
import os
import random
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.neural import TIMEOUT, TURN, BattleEnv, EnvPlayer                   # noqa: E402
import tests.test_engine_turn as flow_tests                                  # noqa: E402
from tests.battle_steps import LIMIT, asking, requests                       # noqa: E402

STALLED = (471, 452)      # with seed 22 a battle runs out of rounds: 311 requests on 2026-12-04
STUCK_MESSAGE = ('the battle is not over after 25 requests: round 17 of at most 300, where it has been for the last 25 '
                 'requests; a turn request to seats (0, 1) is pending; the last 200 requests were turn 200; the last step '
                 'told 3 events (move 2, damage 1)')


def _random(env, rng):
    """One request of a battle on random legal actions."""
    env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=lambda e, pid: e.random_action(pid, rng))


def _stuck():
    """A battle stuck where a mutation of the flow leaves it: the round does not move and the same request is asked again."""
    return types.SimpleNamespace(
        done=False, kind=TURN, to_act=(0, 1), max_rounds=300, game=types.SimpleNamespace(Round=17),
        trace=[(TURN, {0: 1, 1: 2})] * 300, events=[(0, 'move', None, 0, 0), (1, 'damage', None, 12, 0), (0, 'move', None, 0, 0)])


def _sheet(species, item, ability, moves, times=6):
    """A team of alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: 252 HP\nAdamant Nature\n%s' % (species, item, ability, '\n'.join('- ' + m for m in moves))
    return '\n\n'.join(block for _ in range(times))


GYARADOS = _sheet('Gyarados', 'Leftovers', 'Intimidate', ['Waterfall', 'Crunch', 'Ice Fang', 'Earthquake'])
MAGIKARP = _sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bounce'])


class ABattleThatEnds(unittest.TestCase):
    def test_it_yields_once_for_each_request_and_stops_where_the_battle_does(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((1, 2), 0)
        rng, stepped = random.Random(0), 0
        for _ in requests(env):
            _random(env, rng)
            stepped += 1
        self.assertTrue(env.done)
        self.assertEqual(stepped, len(env.trace))            # every request the battle asked is in its trace
        self.assertEqual(list(requests(env)), [])            # a battle that is over: nothing is stepped

    def test_the_longest_battle_there_is_stays_far_under_the_bound(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset(STALLED, 22)
        rng = random.Random(22)
        for _ in requests(env):
            _random(env, rng)
        self.assertEqual((env.outcome, env.game.Round), (TIMEOUT, 301))
        self.assertLess(len(env.trace), LIMIT // 4)

    def test_two_battles_stepped_in_turn_keep_a_count_each(self):
        envs = [BattleEnv([EnvPlayer(), EnvPlayer()]).reset(teams, seed) for seed, teams in enumerate(((1, 2), (3, 5)))]
        rngs, runs = [random.Random(5), random.Random(6)], [requests(env) for env in envs]
        while any(not env.done for env in envs):
            for env, rng, run in zip(envs, rngs, runs):
                if not env.done:
                    next(run)
                    _random(env, rng)
        self.assertTrue(all(env.done for env in envs))

    def test_a_flow_is_answered_until_its_battle_is_over(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((GYARADOS, MAGIKARP), 1)
        env.flow.stop_between_rounds = False
        answered = 0
        for _ in asking(env.flow):
            flow_tests._submit(env.flow, flow_tests.Plan({}))
            answered += 1
        self.assertIsNone(env.flow.pending)
        self.assertGreater(answered, 0)
        self.assertEqual(env.log.loser, env.players[1].name)     # the Magikarp side


class ABattleThatNeverEnds(unittest.TestCase):
    """A battle that never ends is a stub: so these loops carry a bound of their own, and a helper whose bound is
    broken fails here instead of turning for ever."""

    def _until_it_fails(self, loop, bound):
        made = []
        with self.assertRaises(AssertionError) as caught:
            for _ in loop:
                made.append(1)
                self.assertLessEqual(len(made), bound, 'the loop went on past its bound')
        return made, str(caught.exception)

    def test_the_loop_fails_at_the_bound_and_says_what_the_battle_was_doing(self):
        made, message = self._until_it_fails(requests(_stuck(), limit=25), 25)
        self.assertEqual(len(made), 25)                        # every request before the bound was made
        self.assertEqual(message, STUCK_MESSAGE)

    def test_with_the_bound_the_tests_play_with_the_words_are_the_same(self):
        _, message = self._until_it_fails(requests(_stuck()), LIMIT)
        self.assertEqual(message, STUCK_MESSAGE.replace('after 25 requests', 'after %d requests' % LIMIT)
                         .replace('for the last 25 ', 'for the last %d ' % LIMIT))

    def test_a_battle_that_is_over_from_the_start_is_not_stepped_at_all(self):
        done = types.SimpleNamespace(done=True)
        self.assertEqual(list(requests(done)), [])

    def test_a_flow_that_still_asks_fails_the_same_way(self):
        flow = types.SimpleNamespace(game=types.SimpleNamespace(Round=3), pending=types.SimpleNamespace(kind=TURN, seats=(1,)))
        made, message = self._until_it_fails(asking(flow, limit=5), 5)
        self.assertEqual(len(made), 5)
        self.assertEqual(message, 'the battle still waits after 5 requests: round 3, where it has been for the '
                                  'last 5 requests; a turn request to seats (1,) is pending')

    def test_a_flow_whose_battle_is_over_is_not_stepped(self):
        self.assertEqual(list(asking(types.SimpleNamespace(game=None, pending=None))), [])


if __name__ == '__main__':
    unittest.main()
