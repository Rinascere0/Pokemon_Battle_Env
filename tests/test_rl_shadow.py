"""Tests of the strategy AI watching a network play (``ai/neural/shadow``).

Run from the repository root::

    python -m unittest tests.test_rl_shadow -v

They need torch for the games a network plays; without it those are skipped.  The teacher answering over
a recorded game needs no network.

Three things are kept.  A game is the same with the teacher at the seat of the network and without it:
the winner, the trace, what the network did and what the other side thought.  Asked over a recorded game
of the teacher in which the seat takes the teacher's own actions, the teacher at the seat answers exactly
as the teacher did -- its candidates with their scores, the value of its pick and its pick, leads,
replacements and switches forced inside a turn included -- which says that its memory of the battle is a
player's, not a spectator's.  And the notes are what they say they are: one for every decision of the
seat, a pick among the candidates; a query that fails costs its label, never the game.
"""
import contextlib
import importlib.util
import io
import json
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
from ai.neural import shadow                                             # noqa: E402
from ai.neural.shadow import PREFIX, ShadowedPlayer, notes_of, shadowed_quietly     # noqa: E402
from ai.smart_ai.brain import SmartAI, TIE_EPS                           # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
PRESETS = (1, 2, 3, 17, 37, 50)             # 37 and 50 carry U-turn and Volt Switch; 17 has a Tough Claws Pokemon
PIVOT_MOVES = (37, 50)                      # their U-turn and Volt Switch make the user switch inside the turn
SMART = 2                                   # simulation samples of a strategy AI in the tests: few, to be quick
LEAD, TURN, REPLACE, FORCED = range(4)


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


def _replayed(job):
    """The recorded game again, with the teacher at seat 0 watching a seat that takes the teacher's own
    actions.  The other seat is the strategy AI, deciding as it did."""
    recorded = quiet(record.play_quietly)(('SmartPlayer', 'SmartPlayer') + tuple(job))
    actions = [label[1] for label in recorded['labels'][0]]
    real = record.build_seat

    def seat(spec, s, samples=None):
        if spec == PREFIX + 'replay':
            return ShadowedPlayer(seed=s, samples=samples, policy=lambda: actions.pop(0))
        return real(spec, s, samples)

    with mock.patch.object(record, 'build_seat', seat):
        watched = quiet(shadow.shadowed_game)((PREFIX + 'replay', 'SmartPlayer') + tuple(job))
    assert actions == [], 'not every action of the seat was asked for'
    return recorded, watched


class _Budget(unittest.TestCase):
    """The budget of every strategy AI is its samples: under load nothing may depend on the clock."""

    def setUp(self):
        import ai.smart_ai.brain as brain
        self.addCleanup(setattr, brain, 'TIME_BUDGET', brain.TIME_BUDGET)
        brain.TIME_BUDGET = float('inf')


class TheTeacherAnswersTests(_Budget):
    """Over a recorded game of the teacher, with the seat taking the teacher's actions, the teacher at the
    seat answers as the teacher did."""

    def _check(self, job):
        recorded, watched = _replayed(job)
        self.assertEqual(watched['trace'], recorded['trace'])           # the game went as it was recorded
        notes = notes_of(watched)
        self.assertEqual(len(notes), len(recorded['labels'][0]))
        for (kind, action, options, value, pick), label in zip(notes, recorded['labels'][0]):
            self.assertEqual((kind, action), (label[0], label[1]))
            self.assertEqual(options, label[2], 'the candidates and their scores, a decision of kind %d' % kind)
            self.assertEqual(value, label[3])
            self.assertEqual(pick, label[1], 'the pick, tie-break and all, a decision of kind %d' % kind)
        self.assertEqual(watched['shadow'][0]['errors'], 0)
        return notes

    def test_candidates_scores_and_picks_are_the_teacher_s_own(self):
        kinds, scored = set(), 0
        for game in _games(3, 11):
            for kind, _, options, _, _ in self._check(game + (SMART,)):
                kinds.add(kind)
                scored += options is not None
        self.assertTrue({LEAD, TURN, REPLACE} <= kinds, kinds)
        self.assertGreater(scored, 0)

    def test_a_switch_forced_inside_a_turn_is_picked_as_it_was(self):
        rng, forced = random.Random(5), 0          # the seat's team carries U-turn or Volt Switch: seen in 16 of 24 games
        for _ in range(12):
            for _ in range(2):
                job = (rng.randrange(1 << 30), rng.choice(PIVOT_MOVES), rng.choice(PRESETS), SMART)
                for kind, _, _, _, _ in self._check(job):
                    forced += kind == FORCED
            if forced:
                break
        self.assertGreater(forced, 0, 'no game made the seat switch inside a turn')

    def test_nothing_is_kept_of_the_players(self):
        for game in _games(2, 31):
            self._check(game + (SMART,))
        self.assertIsNone(shadow._WATCH)

    def test_a_game_without_a_shadowed_seat_is_refused(self):
        job = ('SmartPlayer', 'SmartPlayer') + _games(1, 41)[0] + (SMART,)
        with self.assertRaises(ValueError):
            quiet(shadow.shadowed_game)(job)
        self.assertIsNone(shadow._WATCH)


class NotesTests(_Budget):
    """What the notes say of themselves: one a decision, the pick among the candidates."""

    @unittest.skipUnless(TORCH, 'torch is not installed')
    def test_one_note_a_decision_and_the_pick_among_the_candidates(self):
        from ai.neural.encode import Encoder
        from ai.neural.structured import StructuredNet
        with tempfile.TemporaryDirectory() as folder:
            checkpoint = os.path.join(folder, 'untrained.pt')
            StructuredNet.from_encoder(Encoder(), width=64, layers=1).save(checkpoint, {'note': 'untrained'})
            scored = 0
            for game in _games(3, 13):
                watched = shadowed_quietly((PREFIX + checkpoint, 'SmartPlayer', game[0], game[1], game[2], SMART))
                notes = notes_of(watched)
                self.assertEqual([(kind, action) for kind, action, *_ in notes],
                                 [(label[0], label[1]) for label in watched['labels'][0]])
                self.assertEqual(watched['shadow'][0]['samples'], SMART)
                self.assertEqual(watched['shadow'][0]['errors'], 0)
                for kind, _, options, value, pick in notes:
                    if kind != TURN:
                        self.assertIsNone(options)                        # only a turn is scored
                        self.assertIn(pick, range(12, 18))               # a lead, a replacement, a forced switch
                    elif options is None:
                        self.assertIsInstance(pick, int)                 # nothing it could rate (Struggle)
                    else:
                        scored += 1
                        scores = dict(options)
                        self.assertEqual([score for _, score in options], sorted(scores.values(), reverse=True))   # best first
                        self.assertGreaterEqual(scores[pick], options[0][1] - TIE_EPS)
                        self.assertIsNotNone(value)
                json.dumps(watched)                                     # plain data
            self.assertGreater(scored, 0)


@unittest.skipUnless(TORCH, 'torch is not installed')
class SameGameTests(_Budget):
    """With the teacher at the seat of the network it is the same game."""

    def setUp(self):
        _Budget.setUp(self)
        from ai.neural.encode import Encoder
        from ai.neural.structured import StructuredNet
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.checkpoint = os.path.join(folder.name, 'untrained.pt')
        StructuredNet.from_encoder(Encoder(), width=64, layers=1).save(self.checkpoint, {'note': 'untrained'})

    def _same(self, plain_seats, watched_seats, games):
        for game_seed, ta, tb in games:
            plain = quiet(record.play_quietly)(plain_seats + (game_seed, ta, tb, SMART))
            watched = shadowed_quietly(watched_seats + (game_seed, ta, tb, SMART))
            for field in ('winner', 'outcome', 'rounds', 'aborted_by', 'illegal', 'trace', 'labels'):
                self.assertEqual(plain[field], watched[field], field)
        return watched

    def test_the_same_game_with_the_teacher_at_the_seat_of_the_network(self):
        watched = self._same(('net:' + self.checkpoint, 'SmartPlayer'), (PREFIX + self.checkpoint, 'SmartPlayer'), _games(4, 5))
        self.assertEqual(sorted(watched['shadow']), [0])
        self.assertEqual([label[2:] for label in watched['labels'][0]], [[None, None]] * len(watched['labels'][0]))
        self.assertEqual(watched['ai_errors'], [0, 0])                     # the teacher is not the network's strategy AI

    def test_the_same_game_with_a_teacher_at_both_seats(self):
        watched = self._same(('net:' + self.checkpoint,) * 2, (PREFIX + self.checkpoint,) * 2, _games(2, 7))
        self.assertEqual(sorted(watched['shadow']), [0, 1])

    def test_a_failed_query_costs_its_label_and_never_the_game(self):
        game_seed, ta, tb = _games(1, 29)[0]
        job = (game_seed, ta, tb, SMART)
        with mock.patch.object(SmartAI, '_choose', side_effect=RuntimeError('asked too much')):
            plain = quiet(record.play_quietly)(('net:' + self.checkpoint, 'RandomPlayer') + job)
            watched = shadowed_quietly((PREFIX + self.checkpoint, 'RandomPlayer') + job)
        for field in ('winner', 'outcome', 'trace', 'rounds'):
            self.assertEqual(plain[field], watched[field], field)
        notes = notes_of(watched)
        turns = [note for note in notes if note[0] == TURN]
        self.assertTrue(turns)
        self.assertTrue(all(options is None and pick is None for _, _, options, _, pick in turns))
        self.assertTrue(all(pick is not None for kind, _, _, _, pick in notes if kind != TURN))
        self.assertEqual(watched['shadow'][0]['errors'], len(turns))
        json.dumps(watched)


if __name__ == '__main__':
    unittest.main()
