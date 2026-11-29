"""Regression tests for self-play worker failures and invalid built-in actions."""
import contextlib
import io
import pickle
import time
import unittest
from unittest import mock

from ai.neural.env import Aborted, ABORTED
from ai.neural import rollout, selfplay


class BrokenTransport(Exception):
    def __init__(self, number):
        super(BrokenTransport, self).__init__('broken %d' % number)


def broken_worker(index, job, where):
    raise BrokenTransport(1)


def slow_worker(index, job, where):
    time.sleep(10)


class RecoveryTests(unittest.TestCase):
    def test_aborted_survives_worker_transport(self):
        restored = pickle.loads(pickle.dumps(Aborted(1)))
        self.assertEqual(restored.pid, 1)
        self.assertEqual(str(restored), 'player 1 made an invalid move')

    def test_invalid_builtin_action_is_an_aborted_game_without_training_data(self):
        job = dict(seats=(('alpha', None), ('alpha', None)), learn=(False, False),
                   teams=(3, 17), seed=0)
        with mock.patch.object(rollout, 'builtin_action', side_effect=Aborted(0)):
            result = rollout.play_one(job)
        self.assertEqual(result['trajectories'], [])
        self.assertEqual(result['games'][0]['outcome'], ABORTED)

    def test_failed_evaluation_is_not_a_tie(self):
        for reason in ('aborted', 'setup-error', 'crash: bad move'):
            self.assertEqual(selfplay.win_credit(dict(winner=None, reason=reason)), 0.0)

    def test_segment_preserves_the_original_schedules(self):
        from types import SimpleNamespace
        original = SimpleNamespace(start=148, rounds=2000, lr=3e-4, ent=0.005, ent_min=0.002)
        segment = SimpleNamespace(start=159, rounds=200, lr=3e-4, ent=0.005, ent_min=0.002,
                                  schedule_start=148, schedule_rounds=2000)
        for number in (160, 200, 359):
            self.assertEqual(selfplay.lr_of(original, number), selfplay.lr_of(segment, number))
            self.assertEqual(selfplay.entropy_of(original, number), selfplay.entropy_of(segment, number))

    def test_real_spawn_transports_rollout_results(self):
        job = dict(seats=(('alpha', None), ('alpha', None)), learn=(False, False),
                   teams=(3, 17), seed=0, games=2)
        result = selfplay.play_several([job], 2, timeout=30)
        self.assertEqual(len(result['games']), 2)
        self.assertEqual(result['trajectories'], [])

    def test_evaluation_deadline_terminates_workers(self):
        from ai.league import run_jobs
        job = ('AlphaPlayer', 'AlphaPlayer', 0, 3, 17, None)
        with self.assertRaisesRegex(RuntimeError, 'timed out'):
            run_jobs([job], 2, play=slow_worker, timeout=0.01)

    def test_dead_result_receiver_fails_fast(self):
        from ai.league import run_jobs
        job = ('AlphaPlayer', 'AlphaPlayer', 0, 3, 17, None)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'result receiver stopped'):
                run_jobs([job], 2, play=broken_worker, timeout=30)

    def test_worker_deadline_is_bounded(self):
        import multiprocessing
        with mock.patch.object(multiprocessing, 'get_context') as context:
            pool = context.return_value.Pool.return_value.__enter__.return_value
            pool.map_async.return_value.get.side_effect = multiprocessing.TimeoutError
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                selfplay.play_several([{}], 2, timeout=0.01)

    def test_worker_exception_stops_the_round_instead_of_returning_arena_data(self):
        import multiprocessing
        with mock.patch.object(multiprocessing, 'get_context') as context:
            pool = context.return_value.Pool.return_value.__enter__.return_value
            pool.map_async.return_value.get.side_effect = ValueError('broken worker')
            with self.assertRaisesRegex(ValueError, 'broken worker'):
                selfplay.play_several([{}], 2)


if __name__ == '__main__':
    unittest.main()
