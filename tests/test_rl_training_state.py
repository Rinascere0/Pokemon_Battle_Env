"""End-to-end guarantees for imitation training recovery and replay caching."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import torch

from ai.neural import train
from ai.neural.decisions import Decisions, FIELDS
from ai.neural.record import play_quietly
from ai.league import save_result
from ai.neural.training_state import atomic_write, cached_build
from ai.neural.supervise import run as supervise


class SupervisorTests(unittest.TestCase):
    def test_failed_child_is_recorded_and_prevents_next_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            config = dict(stages=[dict(name='training', jobs=[dict(name='bad', command=[sys.executable,
                           '-c', 'raise SystemExit(7)'])]), dict(name='evaluation', jobs=[])])
            with self.assertRaises(RuntimeError):
                supervise(config, folder, interval=.01)
            with open(os.path.join(folder, 'status.json')) as stream:
                state = json.load(stream)
            self.assertEqual(state['phase'], 'failed')
            self.assertEqual(state['jobs']['bad']['exit_code'], 7)
            self.assertEqual(len(state['jobs']['bad']['attempts']), 1)

    def test_recovery_is_bounded_and_requires_checkpoint(self):
        for checkpoint_exists, attempts in ((False, 1), (True, 2)):
            with tempfile.TemporaryDirectory() as folder:
                checkpoint = os.path.join(folder, 'state')
                if checkpoint_exists:
                    with open(checkpoint, 'w') as stream:
                        stream.write('invalid state')
                job = dict(name='bad', command=[sys.executable, '-c', 'raise SystemExit(3)'],
                           training_state=checkpoint, retries=1)
                with self.assertRaises(RuntimeError):
                    supervise(dict(stages=[dict(name='training', jobs=[job])]), folder, interval=.01)
                with open(os.path.join(folder, 'status.json')) as stream:
                    state = json.load(stream)
                self.assertEqual(len(state['jobs']['bad']['attempts']), attempts)
                self.assertEqual(state['phase'], 'failed')

    def test_deadline_terminates_child_and_records_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            job = dict(name='slow', command=[sys.executable, '-c', 'import time; time.sleep(60)'], timeout=.05)
            with self.assertRaises(RuntimeError):
                supervise(dict(stages=[dict(name='training', jobs=[job])]), folder, interval=.01)
            with open(os.path.join(folder, 'status.json')) as stream:
                state = json.load(stream)
            self.assertEqual(state['jobs']['slow']['error'], 'deadline exceeded')
            self.assertNotEqual(state['jobs']['slow']['exit_code'], 0)


class TrainingRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = [play_quietly(('RandomPlayer', 'RandomPlayer', seed, 1, 2, None))
                       for seed in (11, 22, 33, 44)]

    def run_train(self, folder, name, *extra):
        data = os.path.join(folder, 'data.jsonl')
        if not os.path.exists(data):
            with open(data, 'w') as stream:
                for index, record in enumerate(self.records):
                    save_result(stream, index, record)
        out = os.path.join(folder, name)
        argv = ['train', '--data', data, '--out', out, '--epochs', '3', '--hidden', '16',
                '--blocks', '1', '--threads', '1', '--batch', '32', '--val', '.25', '--device', 'cpu']
        with mock.patch.object(sys, 'argv', argv + list(extra)), contextlib.redirect_stdout(io.StringIO()):
            train.main()
        return out

    def assert_nested_equal(self, left, right):
        if torch.is_tensor(left):
            self.assertTrue(torch.equal(left, right))
        elif isinstance(left, np.ndarray):
            np.testing.assert_array_equal(left, right)
        elif isinstance(left, dict):
            self.assertEqual(set(left), set(right))
            for key in left:
                self.assert_nested_equal(left[key], right[key])
        elif isinstance(left, (tuple, list)):
            self.assertEqual(len(left), len(right))
            for a, b in zip(left, right):
                self.assert_nested_equal(a, b)
        else:
            self.assertEqual(left, right)

    def test_resume_is_identical_to_uninterrupted_training_and_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, 'cache')
            full = self.run_train(folder, 'full')
            resumed = self.run_train(folder, 'resumed', '--cache-dir', cache, '--stop-after', '1')
            self.assertFalse(os.path.exists(resumed + '.last'))
            self.run_train(folder, 'resumed', '--cache-dir', cache, '--resume-training', resumed + '.training')
            a = torch.load(full + '.training', weights_only=False)
            b = torch.load(resumed + '.training', weights_only=False)
            for field in ('state', 'optimizer', 'scheduler', 'epoch', 'best', 'history'):
                self.assert_nested_equal(a[field], b[field])
            for field in ('local', 'torch', 'cuda'):
                self.assert_nested_equal(a['rng'][field], b['rng'][field])
            # Completing a finished checkpoint only republishes the final model.
            os.unlink(resumed + '.last')
            self.run_train(folder, 'resumed', '--cache-dir', cache, '--resume-training', resumed + '.training')
            self.assert_nested_equal(torch.load(full + '.last')['state'], torch.load(resumed + '.last')['state'])
            with open(resumed + '.progress.json') as stream:
                self.assertEqual(json.load(stream)['phase'], 'complete')

    def test_incompatible_data_or_schedule_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            out = self.run_train(folder, 'net', '--stop-after', '1')
            with self.assertRaisesRegex(ValueError, 'incompatible'):
                self.run_train(folder, 'net', '--resume-training', out + '.training', '--epochs', '4')
            with open(os.path.join(folder, 'data.jsonl'), 'a') as stream:
                stream.write('\n')
            with self.assertRaisesRegex(ValueError, 'incompatible'):
                self.run_train(folder, 'net', '--resume-training', out + '.training')

    def test_warm_started_training_can_later_resume_without_original_weights(self):
        with tempfile.TemporaryDirectory() as folder:
            initial = self.run_train(folder, 'initial')
            full = self.run_train(folder, 'full', '--resume', initial)
            partial = self.run_train(folder, 'partial', '--resume', initial, '--stop-after', '1')
            os.unlink(initial)
            self.run_train(folder, 'partial', '--resume-training', partial + '.training')
            a, b = torch.load(full + '.training', weights_only=False), torch.load(partial + '.training', weights_only=False)
            for field in ('state', 'optimizer', 'scheduler', 'history'):
                self.assert_nested_equal(a[field], b[field])

    def test_failed_atomic_write_keeps_previous_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'checkpoint')
            atomic_write(path, lambda stream: stream.write(b'previous'))

            def fail(stream):
                stream.write(b'partial')
                raise OSError('disk failure')

            with self.assertRaises(OSError):
                atomic_write(path, fail)
            with open(path, 'rb') as stream:
                self.assertEqual(stream.read(), b'previous')
            self.assertEqual(os.listdir(folder), ['checkpoint'])

    def test_cache_roundtrip_preserves_every_field_and_targets(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            original = Decisions.from_records(self.records)
            cached_build(folder, 'key', lambda: original)
            restored = cached_build(folder, 'key', lambda: self.fail('unexpected replay'))
            for field in FIELDS:
                np.testing.assert_array_equal(getattr(original, field), getattr(restored, field))
            for field, value in original.batch(slice(None), .5).items():
                np.testing.assert_array_equal(value, restored.batch(slice(None), .5)[field])
            builder = mock.Mock(return_value=original)
            cached_build(folder, 'changed-data-or-source-key', builder)
            builder.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
