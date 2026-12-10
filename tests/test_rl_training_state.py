"""End-to-end guarantees for imitation training recovery and replay stores."""
import contextlib
import gc
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import numpy as np
import torch

from ai.neural import train, training_state
from ai.neural.decisions import Decisions, FIELDS, named
from ai.neural.record import play_quietly
from ai.league import save_result
from ai.neural.supervise import run as supervise
from ai.neural.training_state import atomic_write, cached_store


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


class SmallTraining:
    """Four recorded games and a way to train on them from the command line, as the tests below need."""

    @classmethod
    def setUpClass(cls):
        cls.records = [play_quietly(('RandomPlayer', 'RandomPlayer', seed, 1, 2, None))
                       for seed in (11, 22, 33, 44)]

    def run_train(self, folder, name, *extra, said=None):
        data = os.path.join(folder, 'data.jsonl')
        if not os.path.exists(data):
            with open(data, 'w') as stream:
                for index, record in enumerate(self.records):
                    save_result(stream, index, record)
        out = os.path.join(folder, name)
        argv = ['train', '--data', data, '--out', out, '--epochs', '3', '--hidden', '16',
                '--blocks', '1', '--threads', '1', '--batch', '32', '--val', '.25', '--device', 'cpu']
        with mock.patch.object(sys, 'argv', argv + list(extra)), contextlib.redirect_stdout(said or io.StringIO()):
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


class TrainingRecoveryTests(SmallTraining, unittest.TestCase):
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

    def test_a_training_on_the_store_is_the_training_without_it(self):
        # the plain network and the structured policy: with the store a training takes its rows from the files
        # instead of arrays of its own; what it learns may not depend on that
        for extra in ((), ('--arch', 'structured', '--width', '32', '--layers', '1')):
            with tempfile.TemporaryDirectory() as folder:
                full = self.run_train(folder, 'full', *extra)
                kept = self.run_train(folder, 'kept', '--cache-dir', os.path.join(folder, 'cache'), *extra)
                a = torch.load(full + '.training', weights_only=False)
                b = torch.load(kept + '.training', weights_only=False)
                self.assertEqual(a['identity']['settings']['arch'], b['identity']['settings']['arch'])
                for field in ('state', 'optimizer', 'scheduler', 'epoch', 'best', 'history'):
                    self.assert_nested_equal(a[field], b[field])
                for field in ('local', 'torch', 'cuda'):
                    self.assert_nested_equal(a['rng'][field], b['rng'][field])
                last, kept_last = torch.load(full + '.last', weights_only=False), torch.load(kept + '.last', weights_only=False)
                self.assert_nested_equal(last['config'], kept_last['config'])
                self.assert_nested_equal(last['state'], kept_last['state'])
                self.assert_nested_equal(last['meta']['history'], kept_last['meta']['history'])

    def test_the_trainings_of_a_file_share_one_store_and_its_games_are_replayed_once(self):
        # two seeds split the file differently: before there was a cache a training, keyed by its split, and
        # every seed replayed every game and held a copy of all of it
        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, 'cache')
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.run_train(folder, 'one', '--cache-dir', cache, '--seed', '1', said=said)
                self.run_train(folder, 'two', '--cache-dir', cache, '--seed', '2', said=said)
            self.assertEqual(len(os.listdir(cache)), 1)
            store = os.path.join(cache, os.listdir(cache)[0])
            self.assertTrue(os.path.isdir(store))
            self.assertEqual(sorted(os.listdir(store)),
                             sorted([field + '.npy' for field in FIELDS] + ['games.json', 'meta.json', 'offsets.npy']))
            text = said.getvalue()
            self.assertEqual((text.count('replay store saved:'), text.count('replay store hit:')), (1, 1))
            self.assertNotIn('training on:', text)
            self.assertNotIn('replay cache', text)

    def test_a_training_lets_the_games_go_before_its_first_step(self):
        # the games as Python objects are 20 GB for the 204,700 games of a big file: a training does not hold them
        # while it trains -- with a store as soon as their count is known, without one once the two parts are made.
        # Every record is wrapped to say when it is gone; at the first step all must be
        from ai.neural import record as record_module
        from ai.neural import train as train_module
        gone, made, real = [0], [0], record_module.load_records

        class Gone(dict):
            def __del__(self):
                gone[0] += 1

        def watched(*paths):
            records = [Gone(record) for record in real(*paths)]
            made[0] += len(records)
            return records

        at, tensors = [], train_module.tensors

        def first_step(batch, device):
            if not at:
                gc.collect()
                at.append(gone[0])
            return tensors(batch, device)

        with mock.patch.object(record_module, 'load_records', watched), mock.patch.object(train_module, 'tensors', first_step):
            with tempfile.TemporaryDirectory() as folder:
                # the training that builds the store reads the games twice (for their count, then to build); one that
                # finds it reads them once; without a cache once -- 4 games a read: 8 gone, then 12, then 16
                for name, extra, expected in (('built', ['--cache-dir', os.path.join(folder, 'cache')], 8),
                                              ('hit', ['--cache-dir', os.path.join(folder, 'cache')], 12), ('plain', [], 16)):
                    at.clear()
                    self.run_train(folder, name, *extra)
                    self.assertEqual(at, [expected], name)
        self.assertEqual((made[0], gone[0]), (16, 16))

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


class ReplayStoreTests(SmallTraining, unittest.TestCase):
    """The store a training reads under ``--cache-dir`` (``ai.neural.training_state``)."""

    def build(self, first, size):
        return Decisions.from_records(self.records[first:first + size])

    def assert_same(self, alone, part):
        """``part`` answers what ``Decisions.from_records`` gives for the same games in the same order."""
        self.assertEqual((len(alone), len(part)), (len(alone), len(alone)))
        for field in FIELDS:
            np.testing.assert_array_equal(getattr(alone, field), part.column(field))
        for code in range(4):
            np.testing.assert_array_equal(alone.which(code), part.which(code))
        rows = np.arange(len(alone))
        for field, value in alone.batch(rows, .5).items():
            np.testing.assert_array_equal(value, part.batch(rows, .5)[field])
        self.assertEqual(alone.summary(), part.summary())
        self.assertEqual([list(game) for game in alone.games], [list(game) for game in part.games])

    def test_a_part_is_what_building_those_games_gives_in_that_order(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            store, built = cached_store(folder, 'key', len(self.records), self.build, chunk=3)
            self.assertTrue(built)
            for games in ([0, 1, 2, 3], [3, 2, 1, 0], [2, 0, 3], [1], [3, 0]):
                self.assert_same(Decisions.from_records([self.records[g] for g in games]), store.part(games))
            # by slices too, as the validation of an epoch reads a part
            part = store.part([3, 1, 2])
            alone = Decisions.from_records([self.records[g] for g in (3, 1, 2)])
            for start, stop in ((0, 2), (2, len(alone))):
                np.testing.assert_array_equal(part.column('q', slice(start, stop)), alone.q[start:stop])
                for field, value in alone.batch(slice(start, stop), .5).items():
                    np.testing.assert_array_equal(value, part.batch(slice(start, stop), .5)[field])
            with self.assertRaises(IndexError):
                store.part([0, 4])
            # a file without a game
            empty, built = cached_store(folder, 'none', 0, lambda first, size: Decisions.from_records([]))
            self.assertEqual((built, len(empty.part([])), len(empty.games)), (True, 0, 0))
            # another key is the same games looked for and not found
            builder = mock.Mock(side_effect=self.build)
            cached_store(folder, 'changed-data-or-source-key', len(self.records), builder, chunk=3)
            self.assertEqual(builder.call_args_list, [mock.call(0, 3), mock.call(3, 1)])
            builder.reset_mock()
            cached_store(folder, 'changed-data-or-source-key', len(self.records), builder, chunk=3)
            builder.assert_not_called()

    def test_the_files_are_ordinary_npy_and_the_chunks_leave_no_trace(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            cached_store(folder, 'a', len(self.records), self.build, chunk=1)
            cached_store(folder, 'b', len(self.records), self.build, chunk=3)
            whole = Decisions.from_records(self.records)
            for field in FIELDS:
                read = np.load(os.path.join(folder, 'a', field + '.npy'))
                self.assertEqual((read.dtype, read.shape), (getattr(whole, field).dtype, getattr(whole, field).shape))
                np.testing.assert_array_equal(read, getattr(whole, field))
                with open(os.path.join(folder, 'a', field + '.npy'), 'rb') as one, \
                        open(os.path.join(folder, 'b', field + '.npy'), 'rb') as other:
                    self.assertEqual(one.read(), other.read())
            offsets = np.load(os.path.join(folder, 'a', 'offsets.npy'))
            self.assertEqual(offsets.dtype, np.dtype(np.int64))
            self.assertEqual(offsets.tolist(), [0] + list(np.cumsum([len(Decisions.from_records([record])) for record in self.records])))
            self.assertEqual(sorted(os.listdir(folder)), ['a', 'b'])
            # a folder of another layout is not opened as a store
            wrong = os.path.join(folder, 'b', 'meta.json')
            meta = json.loads(open(wrong).read())
            meta['layout'] = training_state.LAYOUT + 1
            atomic_write(wrong, lambda stream: stream.write(json.dumps(meta).encode('utf-8')))
            with self.assertRaisesRegex(ValueError, 'layout'):
                training_state.Store.open(os.path.join(folder, 'b'))

    def test_an_interrupted_build_never_becomes_a_store(self):
        def cut(first, size):
            if first:
                raise RuntimeError('cut while replaying')
            return self.build(first, size)

        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'cut'):
                cached_store(folder, 'key', len(self.records), cut, chunk=3)
            self.assertEqual(os.listdir(folder), [])
            store, built = cached_store(folder, 'key', len(self.records), self.build, chunk=3)
            self.assertTrue(built)
            self.assertEqual(len(store.part(range(len(self.records)))), len(Decisions.from_records(self.records)))

    def test_a_lock_left_behind_is_taken_over_and_a_live_one_is_waited_for(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            gone = subprocess.Popen([sys.executable, '-c', 'pass'])
            gone.wait()
            os.makedirs(os.path.join(folder, 'key.building'))          # what a build that was cut left
            with open(os.path.join(folder, 'key.lock'), 'w') as stream:
                stream.write(str(gone.pid))
            with mock.patch.object(training_state, 'POLL', .01):
                store, built = cached_store(folder, 'key', len(self.records), self.build, chunk=3)
                self.assertTrue(built)
                self.assertEqual(os.listdir(folder), ['key'])
                with open(os.path.join(folder, 'later.lock'), 'w') as stream:
                    stream.write(str(os.getpid()))                      # a builder that lives
                def finish():                   # as cached_store does: built beside its place, then renamed into it
                    training_state.Store.build(os.path.join(folder, 'later.building'), len(self.records), self.build)
                    os.rename(os.path.join(folder, 'later.building'), os.path.join(folder, 'later'))

                maker = threading.Timer(.05, finish)
                maker.start()
                said = io.StringIO()
                with contextlib.redirect_stdout(said):
                    store, built = cached_store(folder, 'later', len(self.records),
                                                lambda first, size: self.fail('built over a builder that lives'))
                maker.join()
                self.assertFalse(built)
                self.assertIn('waiting for it', said.getvalue())
                self.assert_same(Decisions.from_records(self.records), store.part(range(len(self.records))))


class RowNumbersTests(unittest.TestCase):
    def test_named_is_what_arange_indexed_gives(self):
        # ``batch`` once made ``numpy.arange(n)`` to be indexed on every call: over a file of twenty million
        # decisions that was most of what a step cost
        arange = np.arange(50)
        for index in (slice(None), slice(3, 40), slice(10, 2, -3), slice(45, 60), [7, 3, 7], np.array([1, 2]),
                      arange % 3 == 0, np.zeros(0, dtype=np.int64), np.array([4, 5], dtype=np.int32), 5, np.int64(9)):
            np.testing.assert_array_equal(named(50, index), arange[index])
            if not isinstance(index, np.ndarray) or index.dtype == bool:      # numbers given as they are keep their type
                self.assertEqual(np.asarray(named(50, index)).dtype, np.dtype(np.int64))
        self.assertEqual(named(50, []).dtype, np.dtype(np.int64))


if __name__ == '__main__':
    unittest.main()
