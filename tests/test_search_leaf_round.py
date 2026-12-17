"""Tests of the rounds the search's projections read (``ai/neural/search``, ``ai/neural/search2``).

Run from the repository root::

    python -m unittest tests.test_search_leaf_round -v

They need torch; without it they are skipped.  The networks are untrained ones made here (small), so what is
tested is the machinery and not a network.  The simulated world of a decision is one ``SimGame`` shared by the
whole search, and the engine counts its round up at the end of every replayed turn (``TurnFlow._replacements``)
-- what a projection would read of it is however many replays ran before, not the battle's round.  What is
kept, on recorded games the seeds fix: every projection the search makes reads what the seat would see at that
simulated point -- the foe's view of a decision reads the decision's round, a leaf reads one round past it, and
the second layer's view and leaves one and two past it.
"""
import contextlib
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
from ai.smart_ai.brain import SmartAI                                    # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
PRESETS = (1, 2, 3, 17, 37, 50)
TEACHER = 2                                 # simulation samples of a strategy AI in the tests: few, to be quick
SEEN = {}                                   # the projections of one spec, kept for the tests of the class


def _games(n, seed):
    """``n`` games of two preset teams: ``(seed, team a, team b)``."""
    rng = random.Random(seed)
    return [(rng.randrange(1 << 30), rng.choice(PRESETS), rng.choice(PRESETS)) for _ in range(n)]


@unittest.skipUnless(TORCH, 'torch is not installed')
class WhatAProjectionReads(unittest.TestCase):
    """The round each site of the search's projections reads, on games the seeds fix."""

    @classmethod
    def seen(cls, spec, seed=40):
        """The projections of the seat named, over two recorded games: ``(site, the decision's round, the round
        the projection read, the seat projected, the seat that searched)``.  One play for the whole class."""
        if spec in SEEN:
            return SEEN[spec]
        import torch
        torch.set_num_threads(1)
        import ai.smart_ai.brain as brain
        brain.TIME_BUDGET = float('inf')        # a strategy AI's budget is its samples, never the clock
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        from ai.neural.encode import Encoder
        from ai.neural.structured import StructuredNet
        policy = os.path.join(folder.name, 'policy.pt')
        value = os.path.join(folder.name, 'value.pt')
        StructuredNet.from_encoder(Encoder(), width=32, layers=1).save(policy, {'note': 'untrained'})
        StructuredNet.from_encoder(Encoder(), width=32, layers=1).save(value, {'note': 'untrained'})
        seat_spec = spec % (policy, value)
        ctxs, seen = {}, []
        real_new = SmartAI._new_context

        def new_context(self, side, obs):
            ctx = real_new(self, side, obs)
            ctxs[id(ctx.game)] = ctx            # a strong reference: the game's id stays its own
            return ctx

        real = record.build_seat

        def seat(spec, seed, samples=None):
            if spec.startswith(search2.PREFIX):
                return search2.TwoPlySearchPlayer.load(spec[len(search2.PREFIX):], seed)
            if spec.startswith(search.PREFIX):
                return search.SearchPlayer.load(spec[len(search.PREFIX):], seed)
            return real(spec, seed, samples)

        def watched(mod):
            original = mod.project

            def project(game, pid):
                ctx = ctxs.get(id(game))
                seen.append((sys._getframe(1).f_code.co_name, None if ctx is None else ctx.round,
                             game.Round, pid, None if ctx is None else ctx.pid))
                return original(game, pid)
            return project

        with mock.patch.object(SmartAI, '_new_context', new_context), \
                mock.patch.object(record, 'build_seat', seat), \
                mock.patch.object(search, 'project', watched(search)), \
                mock.patch.object(search2, 'project', watched(search2)):
            for game_seed, ta, tb in _games(2, seed):
                with contextlib.redirect_stdout(io.StringIO()):
                    record.play_quietly((seat_spec, 'RandomPlayer') + (game_seed, ta, tb, TEACHER))
        SEEN[spec] = seen
        return seen

    @classmethod
    def rows(cls, site, mine, spec):
        """The projections ``site`` made of the seat's own view (``mine``) or of the foe's."""
        return [row for row in cls.seen(spec) if row[0] == site and (row[3] == row[4]) == mine]

    def test_the_foe_views_the_decision_at_its_round(self):
        rows = self.rows('_replies', False, 'qsearch:%s+%s')
        self.assertTrue(rows)
        rounds = {cr for _, cr, _, _, _ in rows}
        self.assertGreater(len(rounds), 1)      # decisions of more than one round were read
        for _, cr, gr, _, _ in rows:
            self.assertEqual(gr, cr, 'the foe\'s view of a round-%s decision read round %s' % (cr, gr))

    def test_a_leaf_reads_the_round_after_the_decision(self):
        for spec, site, say in (('search:%s+%s', '_replay', 'the 1-ply leaf'),
                                ('qsearch:%s+%s', '_replay_full', 'the layer-1 leaf')):
            with self.subTest(seat=say):
                rows = self.rows(site, True, spec)
                self.assertTrue(rows)
                for _, cr, gr, _, _ in rows:
                    self.assertEqual(gr, cr + 1, '%s of a round-%s decision read round %s' % (say, cr, gr))

    def test_the_second_layer_reads_its_own_rounds(self):
        spec = 'qsearch:%s+%s'
        foe = self.rows('_layer2_setup', False, spec)
        leaf = self.rows('_layer2_replay', True, spec)
        self.assertTrue(foe and leaf)           # a decision was deepened
        for _, cr, gr, _, _ in foe:
            self.assertEqual(gr, cr + 1, 'the layer-2 view of a round-%s decision read round %s' % (cr, gr))
        for _, cr, gr, _, _ in leaf:
            self.assertEqual(gr, cr + 2, 'the layer-2 leaf of a round-%s decision read round %s' % (cr, gr))
