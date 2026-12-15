"""Tests of the selective 2-ply search (``ai/neural/search2``).

Run from the repository root::

    python -m unittest tests.test_search2 -v

They need torch; without it they are skipped.  The networks are untrained ones made here (small), so that
what is tested is the search and not a network.  What is kept.  The default seat is the 1-ply search: the
``search:`` spec builds the parent player and no second layer, and the new module without deepening plays the
parent's game, game for game.  The second layer runs only when the ``qsearch:`` spec opts in: it deepens what
it says (the counts add up, the report's values are the ones the backup made), it costs nothing of the live
battle (the observation, the memory, the ledger, the log and the generator are as they were found), and it
never asks for a projection of the live battle -- every projection it makes is of a simulated world.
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
from ai.neural import search, search2                                    # noqa: E402
from ai.neural.search import SearchAI, SearchPlayer                      # noqa: E402
from ai.neural.search2 import TwoPlySearchAI, TwoPlySearchPlayer         # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
PRESETS = (1, 2, 3, 17, 37, 50)             # 37 and 50 carry U-turn and Volt Switch
TEACHER = 2                                 # simulation samples of a strategy AI in the tests: few, to be quick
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
        """A recorded game through ``ai.neural.record``; every search player built for it is kept.  ``qzero:`` is
        the round's preset with the deepening off (``top2`` 0): the layer-1 twin of the parent search."""
        real = record.build_seat

        def seat(spec, seed, samples=None):
            if spec == 'one:':
                player = SearchPlayer(self.policy, self.value, candidates=1, seed=seed)
            elif spec == 'qzero:':
                player = TwoPlySearchPlayer(self.policy, self.value, candidates=4, samples=2, top2=0, seed=seed)
            elif spec.startswith(search.PREFIX):
                player = SearchPlayer.load(spec[len(search.PREFIX):], seed)
            elif spec.startswith(search2.PREFIX):
                player = TwoPlySearchPlayer.load(spec[len(search2.PREFIX):], seed)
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
class TheDefaultStaysOnePly(_Nets):
    def test_the_default_seat_is_the_one_ply_search(self):
        player = record.build_seat('search:%s+%s' % (self.policy, self.value), 5)
        self.assertIsInstance(player, SearchPlayer)
        self.assertNotIsInstance(player.search, TwoPlySearchAI)
        player = record.build_seat('qsearch:%s+%s' % (self.policy, self.value), 5)
        self.assertIsInstance(player, TwoPlySearchPlayer)
        self.assertIsInstance(player.search, TwoPlySearchAI)
        self.assertEqual((player.search.candidates, player.search.samples, player.search.top2, player.search.k2,
                          player.search.s2), (4, 2, 2, 2, 1))          # the preset the round measured

    def test_a_plain_search_report_says_nothing_of_a_second_layer(self):
        self.play(('search:%s+%s' % (self.policy, self.value), 'RandomPlayer'), _games(1, 5)[0] + (TEACHER,))
        brain = self.brain()
        self.assertIsInstance(brain, SearchAI)
        self.assertNotIsInstance(brain, TwoPlySearchAI)
        self.assertFalse(any(hasattr(brain, name) for name in ('deepened', 'sims2', 'deep2_errors')))


@unittest.skipUnless(TORCH, 'torch is not installed')
class TheLayerOneIsUntouched(_Nets):
    def test_without_deepening_it_is_the_parent_search(self):
        for game_seed, ta, tb in _games(2, 23):
            parent = self.play(('search:%s+%s' % (self.policy, self.value), 'RandomPlayer'),
                               (game_seed, ta, tb, TEACHER))
            mine = self.play(('qzero:', 'RandomPlayer'), (game_seed, ta, tb, TEACHER))
            for field in SAME:
                self.assertEqual(mine[field], parent[field], 'the field %s differs' % field)


@unittest.skipUnless(TORCH, 'torch is not installed')
class TheSecondLayer(_Nets):
    def _decisions(self, games):
        """``seen``: of every turn decision of the qsearch player, the live battle before and after it and the report."""
        seen = []
        with mock.patch.object(SearchAI, 'decide', _watching(seen)):
            for game_seed, ta, tb in games:
                self.play(('qsearch:%s+%s' % (self.policy, self.value), 'RandomPlayer'),
                          (game_seed, ta, tb, TEACHER))
        return seen

    def test_the_second_layer_runs_when_opted_in(self):
        seen = self._decisions(_games(2, 7))
        brains = [player.search for player in self.players]
        self.assertTrue(brains)
        self.assertGreater(sum(b.looked for b in brains), 0)
        self.assertGreater(sum(b.deepened for b in brains), 0)    # something was looked at one turn deeper
        self.assertGreater(sum(b.sims2 for b in brains), 0)
        for b in brains:
            self.assertEqual((b.errors, b.engine_errors, b.leaf_errors, b.deep2_errors), (0, 0, 0, 0))
        searched = [report for _, _, report, _ in seen if report is not None]
        self.assertTrue(searched)
        for _, _, report, _ in seen:
            if report is None:
                continue
            self.assertEqual(report['sims'], report['samples'] * len(report['order']) * len(report['probs'])
                             + report['sims2'])                   # the counts of both layers add up
        self.assertEqual(sum(report['sims2'] for _, _, report, _ in seen if report is not None),
                         sum(b.sims2 for b in brains))

    def test_what_it_says_is_what_the_backup_made(self):
        seen = self._decisions(_games(2, 7))
        deepened_reports = 0
        for _, _, report, action in seen:
            if report is None:                                    # one thing to do, or Struggle
                self.assertIn(action, range(18))
                continue
            order, draws = report['order'], report['draws']
            mean = [sum(draw[i] for draw in draws) / len(draws) for i in range(len(order))]
            best = max(range(len(order)), key=lambda i: (mean[i], -i))
            wanted = order[best] if mean[best] - mean[0] >= search.MARGIN else order[0]
            self.assertEqual((report['pick'], action), (wanted, wanted))     # the margin rule, on the backup
            self.assertEqual([score for score, _ in report['options']],
                             sorted((round(m, 4) for m in mean), reverse=True))
            if report['sims2'] > 0:
                deepened_reports += 1
        self.assertGreater(deepened_reports, 0)


@unittest.skipUnless(TORCH, 'torch is not installed')
class TheSecondLayerReadsItsOwnWorld(_Nets):
    def test_nothing_of_the_live_battle_is_touched(self):
        seen = self._decisions(_games(3, 11))
        self.assertTrue(seen)
        for before, after, _, _ in seen:
            self.assertEqual(after[0], before[0], 'the observation of the seat changed')
            self.assertEqual(after[1], before[1], 'the memory of the encoder changed')
            self.assertEqual(after[2], before[2], 'the ledger of what was announced changed')
            self.assertEqual(after[3], before[3], 'the log of the live battle was told something')
            self.assertEqual(after[4], before[4], 'the generator of the module was drawn from')

    def _decisions(self, games):
        seen = []
        with mock.patch.object(SearchAI, 'decide', _watching(seen)):
            for game_seed, ta, tb in games:
                self.play(('qsearch:%s+%s' % (self.policy, self.value), 'RandomPlayer'),
                          (game_seed, ta, tb, TEACHER))
        return seen

    def test_a_game_through_the_real_seat_builder(self):
        result = quiet(record.play_quietly)(('qsearch:%s+%s' % (self.policy, self.value), 'RandomPlayer')
                                            + _games(1, 31)[0] + (TEACHER,))
        self.assertIn(result['winner'], (0, 1, None))
        self.assertIn(result['outcome'], ('decided', 'timeout'))

    def test_the_second_layer_never_projects_the_live_battle(self):
        live = []
        seen = []
        with mock.patch.object(search2, 'project', wraps=search2.project) as seen_projects, \
                mock.patch.object(SearchAI, 'decide', _watching(seen)):
            for game_seed, ta, tb in _games(2, 7):
                self.play(('qsearch:%s+%s' % (self.policy, self.value), 'RandomPlayer'),
                          (game_seed, ta, tb, TEACHER))
            live = [player.env for player in self.players]
        self.assertGreater(seen_projects.call_count, 0)
        for call in seen_projects.call_args_list:
            game = call.args[0]
            env = getattr(game, 'env', None)
            for player_env in live:
                self.assertIsNot(env, player_env,
                                 'a projection was asked of the live battle, not of a simulated world')
