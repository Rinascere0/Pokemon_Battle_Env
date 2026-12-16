"""Tests of the search player (``ai/neural/search``).

Run from the repository root::

    python -m unittest tests.test_rl_search -v

They need torch; without it they are skipped.  The networks are untrained ones made here (small), so that what is
tested is the search and not a network: with untrained networks the policy's ratings are arbitrary, and the
search still has to keep its word.  Two tests read the archived networks (the policy by name with the control; the policy
and the value network by name, which must play the game their paths play) and skip when the submodule is not
checked out.

What is kept.  A game is played to its end by legal actions and comes out the same every time it is played.  With
one candidate nothing is looked at and it is the ``NetPlayer``, game for game.  The search touches nothing of the
live battle: the seat's observation, its memory, the events of the log, the ledger of what was announced and the
module's generator of random numbers are the same after a decision as before.  What it does is what it says: the
action is the candidate whose leaves the value network rated best, the policy's own unless it won by the margin,
and the report tells the candidates, the foe's replies and what each sample said.  A search that fails costs the
decision -- the policy's action is taken -- and never the game.  The control values the leaf with the strategy
AI's own valuation.  A seat is built from its spec, and the memory kept for the foe's seat is fed what the
player's own is fed.
"""
import contextlib
import copy
import importlib.util
import io
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.neural import record                                             # noqa: E402
from ai.neural import search                                             # noqa: E402
from ai.neural.search import HAND, MARGIN, SearchAI, SearchPlayer        # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
PRESETS = (1, 2, 3, 17, 37, 50)             # 37 and 50 carry U-turn and Volt Switch
TEACHER = 2                                 # simulation samples of a strategy AI in the tests: few, to be quick
PLAYED = ('decided', 'timeout')             # how a game ends when nothing went wrong
SAME = ('winner', 'outcome', 'rounds', 'trace', 'labels', 'illegal', 'aborted_by', 'seed', 'teams', 'error',
        'ai_errors', 'mapping')             # of two records: everything but the seats and the time they took


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _games(n, seed, presets=PRESETS):
    """``n`` games of two preset teams: ``(seed, team a, team b)``."""
    rng = random.Random(seed)
    return [(rng.randrange(1 << 30), rng.choice(presets), rng.choice(presets)) for _ in range(n)]


def _live(player, memory, told):
    """What a decision must leave as it found it: the seat's observation, its memory of the encoder, the ledger of the
    live battle, how many events the log keeps and the state of the module's generator."""
    log = player.log
    kept = len(log.log) if hasattr(log, 'log') else log.position()
    return (copy.deepcopy(player.get_state()), copy.deepcopy(vars(memory)),
            None if told is None else copy.deepcopy(vars(told)), kept, random.getstate())


def _watching(seen):
    """``SearchAI.decide``, keeping of every decision the live battle before and after it and the report."""
    real = SearchAI.decide

    def decide(self, player, state, x, ids, mask, mine, their, told):
        before = _live(player, mine, told)
        action = real(self, player, state, x, ids, mask, mine, their, told)
        seen.append((before, _live(player, mine, told), copy.deepcopy(self.last_report), int(action)))
        return action
    return decide


class _Nets(unittest.TestCase):
    """Two untrained networks in a folder and games played with the search players built for them kept."""

    SEAT = 'search:%s+%s'

    def setUp(self):
        import torch
        from ai.neural.encode import Encoder
        from ai.neural.structured import StructuredNet
        import ai.smart_ai.brain as brain
        self.addCleanup(setattr, brain, 'TIME_BUDGET', brain.TIME_BUDGET)
        brain.TIME_BUDGET = float('inf')                # a strategy AI's budget is its samples, never the clock
        torch.set_num_threads(1)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.policy = os.path.join(folder.name, 'policy.pt')
        self.value = os.path.join(folder.name, 'value.pt')
        StructuredNet.from_encoder(Encoder(), width=32, layers=1).save(self.policy, {'note': 'untrained'})
        StructuredNet.from_encoder(Encoder(), width=32, layers=1).save(self.value, {'note': 'untrained'})
        self.players = []

    def play(self, seats, job):
        """A recorded game through ``ai.neural.record``; every ``SearchPlayer`` built for it is kept."""
        real = record.build_seat

        def seat(spec, seed, samples=None):
            if spec == 'one:':                          # the search player with one candidate: nothing is looked at
                player = SearchPlayer(self.policy, self.value, candidates=1, seed=seed)
            elif spec.startswith(search.PREFIX):
                player = SearchPlayer.load(spec[len(search.PREFIX):], seed)
            else:
                return real(spec, seed, samples)
            self.players.append(player)
            return player

        with mock.patch.object(record, 'build_seat', seat):
            return quiet(record.play_quietly)(seats + job)

    def brain(self):
        """The search of the last player kept."""
        return self.players[-1].search


@unittest.skipUnless(TORCH, 'torch is not installed')
class TheGameTests(_Nets):
    def test_a_game_is_played_legally_and_is_the_same_again(self):
        for game_seed, ta, tb in _games(3, 3):
            seats = (self.SEAT % (self.policy, self.value), 'RandomPlayer')
            first = self.play(seats, (game_seed, ta, tb, TEACHER))
            second = self.play(seats, (game_seed, ta, tb, TEACHER))
            for field in SAME:
                self.assertEqual(first[field], second[field], field)
            self.assertIn(first['outcome'], PLAYED)
            self.assertEqual((first['illegal'], first['aborted_by']), (0, None))
            brain = self.brain()
            self.assertEqual((brain.errors, brain.engine_errors, brain.leaf_errors), (0, 0, 0))
            self.assertGreater(brain.looked, 0)
            self.assertEqual(brain.decisions, sum(1 for label in first['labels'][0] if label[0] == 1))

    def test_with_one_candidate_it_is_the_net_player(self):
        for game_seed, ta, tb in _games(4, 5):
            job = (game_seed, ta, tb, TEACHER)
            plain = self.play(('net:' + self.policy, 'RandomPlayer'), job)
            one = self.play(('one:', 'RandomPlayer'), job)
            for field in SAME:
                self.assertEqual(one[field], plain[field], field)
            self.assertEqual((self.brain().looked, self.brain().errors), (0, 0))
            self.assertEqual(self.brain().decisions, sum(1 for label in plain['labels'][0] if label[0] == 1))

    def test_a_failing_search_costs_the_decision_and_never_the_game(self):
        for game_seed, ta, tb in _games(2, 9):
            job = (game_seed, ta, tb, TEACHER)
            plain = self.play(('net:' + self.policy, 'RandomPlayer'), job)
            with mock.patch.object(SearchAI, '_search', side_effect=RuntimeError('looked too far')), \
                    contextlib.redirect_stderr(io.StringIO()):
                failed = self.play((self.SEAT % (self.policy, self.value), 'RandomPlayer'), job)
            for field in SAME:
                self.assertEqual(failed[field], plain[field], field)
            brain = self.brain()
            self.assertEqual(brain.looked, 0)
            self.assertTrue(0 < brain.errors <= sum(1 for label in failed['labels'][0] if label[0] == 1), brain.errors)

    def test_the_archived_policy_with_the_control_plays(self):
        from ai import gallery
        if not gallery.available():
            self.skipTest('the archived networks are not checked out (git submodule update --init ai/models)')
        got = self.play(('search:newx16_s0+' + HAND, 'SmartPlayer'), _games(1, 13)[0] + (TEACHER,))
        self.assertIn(got['outcome'], PLAYED)
        self.assertEqual((got['illegal'], got['aborted_by']), (0, None))
        player = self.players[-1]
        self.assertEqual((player.checkpoint, player.value_checkpoint, player.values), (gallery.path('newx16_s0'), HAND, None))
        brain = player.search
        self.assertEqual((brain.errors, brain.engine_errors, brain.leaf_errors), (0, 0, 0))
        self.assertGreater(brain.looked, 0)

    def test_the_archived_value_network_is_taken_by_name(self):
        """Both networks of the seat by name: the value network is the archived ``value_s0`` (the archive holds the value
        networks since 2026-12-12), and the game is the one the paths of the two files give."""
        from ai import gallery
        if not gallery.available():
            self.skipTest('the archived networks are not checked out (git submodule update --init ai/models)')
        policy, where = os.path.normpath(gallery.path('newx16_s0')), os.path.normpath(gallery.path('value_s0'))
        job = _games(1, 13)[0] + (TEACHER,)
        got = self.play(('search:newx16_s0+value_s0', 'SmartPlayer'), job)
        self.assertIn(got['outcome'], PLAYED)
        self.assertEqual((got['illegal'], got['aborted_by']), (0, None))
        player = self.players[-1]
        self.assertEqual((os.path.normpath(player.checkpoint), os.path.normpath(player.value_checkpoint)), (policy, where))
        brain = player.search
        self.assertEqual((brain.errors, brain.engine_errors, brain.leaf_errors), (0, 0, 0))
        self.assertGreater(brain.looked, 0)
        by_path = self.play(('search:%s+%s' % (policy, where), 'SmartPlayer'), job)
        for field in SAME:
            self.assertEqual(got[field], by_path[field], field)


@unittest.skipUnless(TORCH, 'torch is not installed')
class WhatTheSearchDoesTests(_Nets):
    def _decisions(self, value, games):
        """``seen``: of every turn decision of the search player, the live battle before and after it and the report."""
        seen = []
        with mock.patch.object(SearchAI, 'decide', _watching(seen)):
            for game_seed, ta, tb in games:
                self.play((self.SEAT % (self.policy, value), 'RandomPlayer'), (game_seed, ta, tb, TEACHER))
        return seen

    def test_nothing_of_the_live_battle_is_touched(self):
        seen = self._decisions(self.value, _games(3, 11))
        self.assertTrue(seen)
        for before, after, _, _ in seen:
            self.assertEqual(after[0], before[0], 'the observation of the seat changed')
            self.assertEqual(after[1], before[1], 'the memory of the encoder changed')
            self.assertEqual(after[2], before[2], 'the ledger of what was announced changed')
            self.assertEqual(after[3], before[3], 'the log of the live battle was told something')
            self.assertEqual(after[4], before[4], 'the generator of the module was drawn from')

    def test_what_it_does_is_what_it_says(self):
        seen = self._decisions(self.value, _games(3, 11))
        searched = 0
        for _, _, report, action in seen:
            if report is None:                           # one thing to do, or Struggle: the policy alone
                self.assertIn(action, range(18))
                continue
            searched += 1
            order, mine, draws = report['order'], report['mine'], report['draws']
            self.assertEqual(len(report['options']), len(order))
            self.assertEqual(len(report['kinds']), len(order))
            self.assertEqual(mine, sorted(mine, reverse=True))            # the policy's own order, best first
            self.assertEqual(len(draws), report['samples'])
            self.assertEqual(len({len(draw) for draw in draws}), 1)
            mean = [sum(draw[i] for draw in draws) / len(draws) for i in range(len(order))]
            self.assertEqual([score for score, _ in report['options']],
                             sorted((round(m, 4) for m in mean), reverse=True))
            best = max(range(len(order)), key=lambda i: (mean[i], -i))
            wanted = order[best] if mean[best] - mean[0] >= MARGIN else order[0]
            self.assertEqual((report['pick'], action), (wanted, wanted))
            self.assertAlmostEqual(report['value'], mean[order.index(wanted)], places=3)
        brain = self.brain()
        self.assertEqual(searched, sum(player.search.looked for player in self.players))     # every game's
        self.assertGreater(searched, 0)
        self.assertGreaterEqual(brain.overruled_mass, 0.0)
        self.assertTrue(0 <= brain.overruled <= brain.looked)

    def test_the_replies_are_the_foe_s_and_share_one_out(self):
        seen = self._decisions(self.value, _games(3, 11))
        reports = [report for _, _, report, _ in seen if report is not None]
        self.assertTrue(reports)
        switches = 0
        for report in reports:
            self.assertEqual(len(report['probs']), len(report['foe']))
            self.assertAlmostEqual(sum(report['probs']), 1.0, places=2)
            self.assertLessEqual(sum(label.startswith('switch ') for label in report['foe']), search.SWITCH_TARGETS)
            self.assertLessEqual(len(report['probs']), search.SWITCH_TARGETS + 4)
            self.assertEqual(report['sims'], report['samples'] * len(report['order']) * len(report['probs']))
            switches += any(label.startswith('switch ') for label in report['foe'])
        self.assertGreater(switches, 0, 'no decision had the foe switch in anybody')

    def test_the_control_values_the_leaf_with_the_strategy_ai(self):
        from ai.smart_ai import evaluate
        seen = []
        with mock.patch.object(search.ev, 'state_value', wraps=evaluate.state_value) as valued, \
                mock.patch.object(SearchAI, 'decide', _watching(seen)):
            self._decisions(HAND, _games(2, 19))
        player, brain = self.players[-1], self.brain()
        self.assertEqual((player.values, player.value_checkpoint), (None, HAND))
        self.assertEqual(brain.margin, search.HAND_MARGIN)
        self.assertEqual((brain.errors, brain.engine_errors), (0, 0))
        self.assertGreater(brain.looked, 0)
        self.assertGreaterEqual(valued.call_count, 2 * brain.looked)     # a leaf each, and the root
        self.assertTrue(all(report is None or abs(report['value']) <= evaluate.WIN + 1e-6 for _, _, report, _ in seen))

    def test_the_memory_of_the_foe_s_seat_is_fed_the_same_events(self):
        self._decisions(self.value, _games(1, 17))
        player = self.players[-1]
        self.assertEqual((player.memory.pid, player.their.pid), (player.pid, 1 - player.pid))
        self.assertEqual(player.memory.rounds, player.their.rounds)
        self.assertEqual(vars(player.memory.told), vars(player.their.told))          # the same announcements
        self.assertEqual(player.memory.foe_z, player.their.my_z)
        self.assertEqual(player.memory.foe_mega, player.their.my_mega)


@unittest.skipUnless(TORCH, 'torch is not installed')
class SeatTests(_Nets):
    def test_a_seat_is_built_from_its_spec(self):
        player = record.build_seat(self.SEAT % (self.policy, self.value), 5)
        self.assertIsInstance(player, SearchPlayer)
        self.assertEqual((player.checkpoint, player.value_checkpoint), (self.policy, self.value))
        self.assertIsNotNone(player.values)
        control = record.build_seat('search:%s+%s' % (self.policy, HAND), 5)
        self.assertEqual((control.checkpoint, control.value_checkpoint, control.values), (self.policy, HAND, None))
        variables = {SearchPlayer.VALUE_VARIABLE: self.value, 'POKE_RL_MODEL': self.policy}
        with mock.patch.dict(os.environ, variables):
            from ai.arena import load_player
            both = load_player('ai.neural.search:SearchPlayer', 3)          # the arena's door: both by their variables
            self.assertIsInstance(both, SearchPlayer)
            self.assertEqual((both.checkpoint, both.value_checkpoint), (self.policy, self.value))
            bare = record.build_seat('search:' + self.policy, 3)             # the value by its variable
            self.assertEqual((bare.checkpoint, bare.value_checkpoint), (self.policy, self.value))
        with mock.patch.dict(os.environ, {'POKE_RL_MODEL': self.policy}):
            os.environ.pop(SearchPlayer.VALUE_VARIABLE, None)                # put back when the block ends
            with self.assertRaises(RuntimeError):
                record.build_seat('search:' + self.policy, 3)                # no value network anywhere
        with self.assertRaises(ValueError):
            record.build_seat('search:no_such_network+' + self.value, 3)     # a name no archive holds
        self.assertEqual(self.players, [])


if __name__ == '__main__':
    unittest.main()
