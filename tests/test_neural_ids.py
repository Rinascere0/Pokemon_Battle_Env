"""The numbers the neural players know species, moves, items and abilities by (``ai/neural/ids.py``).

Run from the repository root::

    python -m unittest tests.test_neural_ids -v

What they guard against: the numbers used to be made afresh from the sorted data every time the
encoder was imported, so one new entry in the data moved the numbers of every name behind it, and
a saved network then looked up other names' embeddings without a word.  They are written down in
``ai/neural/ids.py`` now and only appended to.  These tests hold the first numbers as they were,
see that nothing the data knows lacks one, that the command appends and touches nothing else, and
that a network saved when the lists were shorter is grown, not broken.  Those that need torch are
skipped without it.
"""
import contextlib
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                  # noqa: E402

from ai.neural import ids                                           # noqa: E402
from ai.neural.encode import Encoder, Tables, tables                # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
# the numbers every checkpoint trained before ai/neural/ids.py exists keeps: how many there are
# of each, and what their names come to written one a line
FIRST = {
    'SPECIES': (1239, '02caac69103cb65caa9f9c384ca05051bcb87bcd7e7366ef9068c1ed42d038e0'),
    'MOVES': (860, 'd1119c7ca4c74633a8bb7f28c77c4f764ba86fd3f01f24f77cc6092930503be1'),
    'ITEMS': (149, 'd289987694639d428e800bd7db243e86880bf30c61c9b6c23bd24a541f45687b'),
    'ABILITIES': (271, 'd94b16a3185443ec2081d12620e8d7e1cf8b65f68726943263a79d27e4735c42'),
}


def _digest(names):
    return hashlib.sha256('\n'.join(names).encode('utf-8')).hexdigest()


def _lists():
    return dict((table, list(getattr(ids, table))) for table in ids.TABLES)


class NumberTests(unittest.TestCase):
    """What has a number, and that the numbers there are do not move."""

    def test_nothing_the_data_knows_lacks_a_number(self):
        self.assertEqual(ids.missing(), dict((table, []) for table in ids.TABLES),
                         'a name without a number is the unknown to every network; '
                         '``python -m ai.neural.ids --write`` gives it one')

    def test_the_numbers_of_the_old_checkpoints_are_kept(self):
        for table, (count, digest) in FIRST.items():
            names = list(getattr(ids, table))
            self.assertGreaterEqual(len(names), count, table)
            self.assertEqual(_digest(names[:count]), digest,
                             '%s: the first %d numbers are what every checkpoint trained before this file keeps'
                             % (table, count))

    def test_a_name_that_left_the_data_keeps_its_number(self):
        self.assertEqual(ids.ABILITIES[249], 'Transposer')            # Ditto's ability in preset 49 until #18
        self.assertEqual(tables().abilities['Transposer'], 250)

    def test_the_tables_give_the_lists_their_numbers(self):
        t = tables()
        for i, name in enumerate(ids.SPECIES, 1):
            self.assertEqual(t.species[name], i)
        for i, name in enumerate(ids.MOVES, 1):
            self.assertEqual(t.moves[name], i)
        for i, name in enumerate(ids.ITEMS, 1):
            self.assertEqual(t.items[name], i)
        for i, name in enumerate(ids.ABILITIES, 1):
            self.assertEqual(t.abilities[name], i)

    def test_a_name_without_a_number_is_the_unknown(self):
        """What the data knows and the lists do not yet: 0 in the tables, and listed by ``missing``."""
        added = ids.ITEMS[-6:]                                       # six names the data knows
        with mock.patch.object(ids, 'ITEMS', ids.ITEMS[:-6]):
            gone, t = ids.missing(), Tables()
        self.assertEqual(gone, dict(SPECIES=[], MOVES=[], ITEMS=sorted(added), ABILITIES=[]))
        for name in added:
            self.assertEqual(t.items[name], 0)
        self.assertEqual(t.items[ids.ITEMS[0]], 1)                   # every number there is keeps its name


class WritingTests(unittest.TestCase):
    """``python -m ai.neural.ids --write`` appends what is missing and touches nothing else."""

    def setUp(self):
        with open(ids.__file__, encoding='utf-8') as handle:
            self.text = handle.read()
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, 'ids.py')

    def tearDown(self):
        shutil.rmtree(self.folder)

    def _copy(self):
        with open(self.path, 'w', encoding='utf-8', newline='') as handle:
            handle.write(self.text)

    def _head(self):
        """Of the copy: everything up to the line ``MARKER``."""
        with open(self.path, encoding='utf-8') as handle:
            text = handle.read()
        return text[:text.index('\n' + ids.MARKER + '\n') + 1]

    def _module(self):
        """The copy, run as a module: its lists and its functions as they are in the file."""
        with open(self.path, encoding='utf-8') as handle:
            text = handle.read()
        module = types.ModuleType('ids_copy')
        module.__file__ = self.path
        exec(compile(text, self.path, 'exec'), module.__dict__)
        return module

    def test_the_lists_in_the_repository_are_as_the_command_writes_them(self):
        self.assertTrue(self.text.endswith(ids.MARKER + '\n' + ids.render(_lists())))

    def test_it_says_what_is_missing_and_writes_nothing_without_the_flag(self):
        self._copy()
        before = open(self.path, 'rb').read()
        known = dict(ids.known())
        known['ITEMS'] = known['ITEMS'] + ['No Such Item']
        with mock.patch.object(ids, 'known', return_value=known), contextlib.redirect_stdout(io.StringIO()) as out:
            code = ids.main([], path=self.path)
        self.assertEqual(code, 1)
        self.assertIn("item has no number: 'No Such Item'", out.getvalue())
        self.assertEqual(open(self.path, 'rb').read(), before)

    def test_new_numbers_go_after_the_last_one_and_nothing_else_changes(self):
        self._copy()
        head = self._head()
        before = _lists()
        known = dict(ids.known())
        known['SPECIES'] = known['SPECIES'] + ['A New Pokemon']
        known['ABILITIES'] = known['ABILITIES'] + ['A New Ability']
        with mock.patch.object(ids, 'known', return_value=known), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ids.main(['--write'], path=self.path), 0)
        module = self._module()
        for table in ids.TABLES:
            self.assertEqual(list(getattr(module, table)), before[table] + sorted(set(known[table]) - set(before[table])))
        self.assertEqual(self._head(), head)                        # the docstring, the constant, the functions
        names = lambda module: sorted(n for n in vars(module) if not n.startswith('__'))   # noqa: E731
        self.assertEqual(names(module), names(ids))
        self.assertEqual(module.ITEMS[-1], ids.ITEMS[-1])
        self.assertEqual(module.MARKER, ids.MARKER)

    def test_writing_twice_changes_nothing(self):
        self._copy()
        ids.write(_lists(), path=self.path)
        with open(self.path, 'rb') as handle:
            once = handle.read()
        ids.write(_lists(), path=self.path)
        with open(self.path, 'rb') as handle:
            self.assertEqual(handle.read(), once)
        self.assertEqual(self._module().SPECIES, ids.SPECIES)

    def test_the_command_runs_from_the_repository_root(self):
        """As a user runs it.  The entry comes after the lists: run from above them it finds none."""
        run = subprocess.run([sys.executable, '-m', 'ai.neural.ids'], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        said = run.stdout.decode('utf-8', 'replace')
        self.assertEqual((run.returncode, 'has a number' in said), (0, True),
                         said[-300:] + run.stderr.decode('utf-8', 'replace')[-300:])
        self.assertTrue(self.text.rstrip().endswith("sys.exit(main())"))


@unittest.skipUnless(TORCH, 'needs torch')
class LoadingTests(unittest.TestCase):
    """A network saved when the lists were shorter is grown to those of today."""

    def setUp(self):
        import torch
        from ai.neural.model import Net
        self.torch, self.Net = torch, Net
        self.had = [n - 3 for n in Net.sizes_now()]                 # three numbers fewer in every table
        self.folder = tempfile.mkdtemp()
        self.encoder = Encoder()

    def tearDown(self):
        shutil.rmtree(self.folder)

    def _saved(self, sizes, name='old.pt', note='saved when the lists were shorter'):
        torch = self.torch
        torch.manual_seed(0)
        net = self.Net(self.encoder.dim, self.encoder.n_ids, sizes, hidden=16, blocks=1)
        path = os.path.join(self.folder, name)
        net.save(path, {'note': note})
        return path, net

    def _inputs(self, limits, n=6):
        """A batch of observations whose numbers are all below ``limits`` (per kind, in the order of an observation)."""
        rng = np.random.RandomState(0)
        x = rng.rand(n, self.encoder.dim).astype(np.float32)
        kinds = [limits[0], limits[3], limits[2], limits[1], limits[1], limits[1], limits[1]] * 12 + [limits[1]] * 2
        numbers = np.floor(rng.rand(n, self.encoder.n_ids) * (np.array(kinds) - 1)).astype(np.int64) + 1
        mask = np.ones((n, 18), dtype=bool)
        return x, numbers, mask

    def _same(self, first, second):
        for a, b in zip(first, second):
            np.testing.assert_allclose(a.detach().numpy(), b.detach().numpy(), rtol=1e-5, atol=1e-6)

    def test_an_old_checkpoint_is_grown_and_keeps_its_rows(self):
        path, old = self._saved(self.had)
        net, meta = self.Net.load(path)
        self.assertEqual(meta, {'note': 'saved when the lists were shorter'})
        self.assertEqual(net.config['sizes'], list(self.Net.sizes_now()))
        for table, had in zip(('species', 'move', 'item', 'ability'), self.had):
            rows = getattr(net, table).weight
            self.assertTrue(self.torch.equal(rows[:had], getattr(old, table).weight))
            self.assertEqual(float(rows[had:].abs().sum()), 0.0)      # the numbers it never had: the unknown

    def test_it_plays_as_it_did_and_takes_a_new_name_as_unknown(self):
        path, old = self._saved(self.had)
        net, _ = self.Net.load(path)
        x, numbers, mask = self._inputs(self.had)
        self._same(net(x, numbers, mask), old(x, numbers, mask))
        newer = numbers.copy()
        newer[:, :12 * 7:7] = self.had[0] + 1                        # species numbered since the lists grew
        unknown = newer.copy()
        unknown[:, :12 * 7:7] = 0
        self._same(net(x, newer, mask), net(x, unknown, mask))

    def test_a_checkpoint_of_longer_lists_is_not_cut(self):
        """The lists only grow, so a checkout can meet a checkpoint saved with more numbers than it knows."""
        future = [n + 2 for n in self.Net.sizes_now()]
        path, old = self._saved(future)
        net, _ = self.Net.load(path)
        self.assertEqual(net.config['sizes'], future)
        for table in ('species', 'move', 'item', 'ability'):
            self.assertTrue(self.torch.equal(getattr(net, table).weight, getattr(old, table).weight))

    def test_a_grown_checkpoint_saves_and_loads_as_it_is(self):
        path, _ = self._saved(self.had)
        net, _ = self.Net.load(path)
        again = os.path.join(self.folder, 'again.pt')
        net.save(again)
        reloaded, meta = self.Net.load(again)
        self.assertEqual(reloaded.config, net.config)
        self.assertEqual(meta, {})
        for name, value in net.state_dict().items():
            self.assertTrue(self.torch.equal(value, reloaded.state_dict()[name]), name)

    def test_an_archived_checkpoint_loads(self):
        """Where the archived weights are (``ai/models``: the archived networks of the submodule, or a checkpoint
        dropped there): one of them loads unchanged.  Every archived one is read in ``tests/test_rl_gallery.py``."""
        folder = os.path.join(ROOT, 'ai', 'models')
        archived = [n for n in sorted(os.listdir(folder)) if n.endswith('.pt')] if os.path.isdir(folder) else []
        if not archived:
            self.skipTest('no archived checkpoint in ai/models')
        path = os.path.join(folder, archived[0])
        blob = self.torch.load(path, map_location='cpu')
        net, _ = self.Net.load(path)
        for table, had in zip(('species', 'move', 'item', 'ability'), blob['config']['sizes']):
            self.assertTrue(self.torch.equal(getattr(net, table).weight[:had], blob['state'][table + '.weight']))


if __name__ == '__main__':
    unittest.main()
