"""Tests of the neural player: the network (``ai.neural.model``), ``NetPlayer`` (``ai.neural.player``),
the training data (``ai.neural.decisions``), and a run of ``ai/neural/train.py``.

Run from the repository root::

    python -m unittest tests.test_rl_model -v

They need torch; without it they are skipped.
"""
import contextlib
import importlib.util
import io
import locale
import os
import random
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402

from ai.neural import DECIDED, TIMEOUT                          # noqa: E402
from ai.neural.record import play_quietly, replay_labels       # noqa: E402
from main.player import RandomPlayer                        # noqa: E402
from ai.arena import SyncGame                         # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
PRESETS = (1, 2, 3, 37, 50)
SMART = 2                                   # simulation samples of a strategy AI in the tests: few, to be quick
REPLAYABLE = (DECIDED, TIMEOUT)


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _jobs(seats, n, seed, samples=None):
    """``n`` arena jobs for the pair of ``seats`` on random presets."""
    rng = random.Random(seed)
    return [(seats[0], seats[1], rng.randrange(1 << 30), rng.choice(PRESETS), rng.choice(PRESETS), samples)
            for _ in range(n)]


def _untrained(folder):
    """A small untrained network, saved in ``folder``: the path of the checkpoint."""
    import torch
    from ai.neural.encode import Encoder
    from ai.neural.model import Net
    path = os.path.join(folder, 'untrained.pt')
    torch.manual_seed(0)                                  # the same untrained network every time
    Net.from_tables(Encoder(), hidden=32, blocks=1).save(path, {'note': 'untrained'})
    return path


def _remembered(memory):
    return (memory.rounds, memory.last, memory.last_move, memory.foe_z, memory.foe_mega, memory.my_z,
            memory.my_mega)


@unittest.skipUnless(TORCH, 'torch is not installed')
class NetTests(unittest.TestCase):

    def _net(self, **kwargs):
        from ai.neural.encode import Encoder
        from ai.neural.model import Net
        return Encoder(), Net.from_tables(Encoder(), **kwargs)

    def _inputs(self, encoder, n, seed):
        rng = np.random.RandomState(seed)
        x = rng.randn(n, encoder.dim).astype(np.float32)
        ids = rng.randint(0, 140, size=(n, encoder.n_ids)).astype(np.int64)    # small enough for every table
        mask = rng.rand(n, 18) > 0.5
        mask[:, 0] = True                                                      # never empty
        return x, ids, mask

    def test_what_it_gives_for_a_batch(self):
        from ai.neural.model import LOGIT_OFF
        encoder, net = self._net(hidden=32, blocks=2)
        x, ids, mask = self._inputs(encoder, 5, 0)
        net.eval()
        logits, value, q = net(x, ids, mask)
        numbers = logits.detach().numpy()
        self.assertEqual((tuple(numbers.shape), tuple(value.shape), tuple(q.shape)), ((5, 18), (5,), (5, 18)))
        self.assertTrue((numbers[~mask] <= LOGIT_OFF + 1.0).all())              # illegal: out of the race
        self.assertTrue((np.abs(value.detach().numpy()) < 1.0).all())          # a value between a loss and a win
        self.assertTrue(np.isfinite(q.detach().numpy()).all())
        best = int(np.argmax(numbers[0]))
        self.assertTrue(mask[0, best])
        self.assertEqual(net.choose(x[0], ids[0], mask[0]), best)               # temperature 0: the best
        for seed in range(20):                                                  # temperature 1: any legal one
            self.assertTrue(mask[2, net.choose(x[2], ids[2], mask[2], 1.0, random.Random(seed))])
        self.assertGreater(net.parameters_count(), 100000)

    def test_saved_and_loaded_again(self):
        encoder, net = self._net(hidden=32, blocks=1)
        x, ids, mask = self._inputs(encoder, 3, 1)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'net.pt')
            net.save(path, {'note': 'a test'})
            again, meta = type(net).load(path)
        self.assertEqual(meta, {'note': 'a test'})
        self.assertFalse(again.training)                                        # loaded to play
        for a, b in zip(net(x, ids, mask), again(x, ids, mask)):
            np.testing.assert_allclose(a.detach().numpy(), b.detach().numpy(), rtol=1e-5, atol=1e-6)

    def test_its_tables_cover_what_the_encoder_names(self):
        from ai.neural.encode import tables
        encoder, net = self._net(hidden=16, blocks=1)
        t = tables()
        self.assertEqual(tuple(net.config['sizes']), (len(t.species) + 1, len(set(t.moves.values())) + 1,
                                                      len(t.items) + 1, len(t.abilities) + 1))
        self.assertEqual((net.config['dim'], net.config['n_ids']), (encoder.dim, encoder.n_ids))

    @quiet
    def test_an_untrained_network_starts_out_undecided(self):
        # What the heads give on real positions before any training.  The trunk's output is
        # normalised before the heads and the heads start small, so the value begins well inside
        # -1..1.  It used to begin at +1 or -1 on many a position, and a saturated tanh gets no
        # gradient back: in one training run the value head never moved from one value.
        import torch
        from ai.neural.decisions import Decisions
        records = [play_quietly(('RandomPlayer', 'RandomPlayer', seed, 3, 17, None)) for seed in (5, 6)]
        data = Decisions.from_records(records)
        self.assertGreater(len(data), 50)
        batch = data.batch(np.arange(len(data)))
        torch.manual_seed(0)
        _, net = self._net()
        with torch.no_grad():
            logits, value, q = net(batch['x'], batch['ids'], batch['mask'])
        value = value.numpy()
        self.assertEqual(int((np.abs(value) > 0.99).sum()), 0)                 # nothing saturated
        self.assertLess(float(np.abs(value).max()), 0.95)
        self.assertLess(float(np.abs(q.numpy()).max()), 4.0)
        self.assertLess(float(np.abs(logits.numpy()[batch['mask']]).max()), 4.0)  # no action preferred yet


@unittest.skipUnless(TORCH, 'torch is not installed')
class PlayerTests(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.checkpoint = _untrained(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    @quiet
    def test_plays_through_the_environment_and_the_game_replays(self):
        # An untrained network asked for every decision: the games end, nothing illegal, and they replay.
        records = [play_quietly(job) for job in _jobs(('net:' + self.checkpoint, 'RandomPlayer'), 4, 21)]
        for record in records:
            self.assertIn(record['outcome'], REPLAYABLE, record['error'])
            self.assertEqual(record['illegal'], 0)
            self.assertEqual(record['sides'][0], 'net:' + self.checkpoint)
            self.assertGreater(record['calls'][0], 0)
            for kind, action, options, value in record['labels'][0]:
                self.assertEqual((options, value), (None, None))     # it does not tell what it thought
            env = replay_labels(record, lambda e, pid, kind, label: None)
            self.assertEqual((env.winner, env.outcome, env.round),
                             (record['winner'], record['outcome'], record['rounds']))
        again = play_quietly(_jobs(('net:' + self.checkpoint, 'RandomPlayer'), 1, 21)[0])   # the first, once more
        self.assertEqual((again['winner'], again['outcome'], again['trace']),
                         (records[0]['winner'], records[0]['outcome'], records[0]['trace']))

    @quiet
    def test_plays_in_the_arena_and_keeps_up_with_its_log(self):
        # The arena is the loop of the real game with the real BattleLog: the player must work from that too,
        # and remember the battle as well as if it had been handed every event at once.
        from ai.neural.encode import Memory
        from ai.neural.player import NetPlayer
        for temperature in (0.0, 0.8):
            player = NetPlayer(self.checkpoint, temperature=temperature, seed=3)
            random.seed(4)
            game = SyncGame([player, RandomPlayer()])
            reason = game.run()
            self.assertIn(reason, ('ok', 'timeout'), reason)
            self.assertEqual((game.aborted_by, game.crashed_pid), (None, None))
            self.assertGreater(player.calls, 5)
            self.assertGreater(player.think, 0.0)
            reference = Memory(0)
            reference.feed(game.g.log.log)                         # the whole battle, in one go
            self.assertEqual(_remembered(player.memory), _remembered(reference))

    def test_the_memory_is_fed_from_either_kind_of_log(self):
        from ai.neural.encode import Memory
        from ai.neural.player import NetPlayer
        me, foe = types.SimpleNamespace(pid=0, name='me'), types.SimpleNamespace(pid=1, name='foe')
        my_mon, foe_mon = types.SimpleNamespace(player=me, pkm_id=0), types.SimpleNamespace(player=foe, pkm_id=2)
        events = [dict(actor=None, event='round', target=None, val=1),
                  dict(actor=my_mon, event='use', target=None, val='Earthquake'),
                  dict(actor=foe_mon, event='mega', target=None, val='X'),
                  dict(actor=foe_mon, event='zmove', target=None, val=0),
                  dict(actor=None, event='round', target=None, val=2),
                  dict(actor=my_mon, event='switch', target=None, val='Me')]
        tuples = [(e['actor'], e['event'], e['target'], e['val'], 0) for e in events]
        player = NetPlayer(self.checkpoint)
        player.pid = 0
        player.forget()
        reference = Memory(0)
        reference.feed(tuples[:4])
        player.log = types.SimpleNamespace(log=events[:4])         # BattleLog: a growing list of dicts
        player._catch_up()
        self.assertEqual(_remembered(player.memory), _remembered(reference))
        player.log = types.SimpleNamespace(log=events)             # the rest arrived since
        player._catch_up()
        reference.feed(tuples[4:])
        self.assertEqual(_remembered(player.memory), _remembered(reference))
        player._catch_up()                                        # nothing new: nothing changes
        self.assertEqual(_remembered(player.memory), _remembered(reference))
        # the game's own log is cleared turn by turn: what was cleared is gone, and it goes on from there
        player.log = types.SimpleNamespace(log=[dict(actor=my_mon, event='use', target=None, val='Roost')])
        player._catch_up()
        self.assertEqual(_remembered(player.memory), _remembered(reference))     # that turn is still open

    @quiet
    def test_what_it_sees_playing_is_what_the_data_is_made_of(self):
        import ai.neural.player as module
        from ai.neural.decisions import Decisions
        seen, encode = [], module.Encoder.encode

        def spy(self, state, memory=None):
            out = encode(self, state, memory)
            seen.append((memory.pid, out[0].copy(), out[1].copy()))
            return out
        module.Encoder.encode = spy
        try:
            record = play_quietly(_jobs(('net:' + self.checkpoint, 'net:' + self.checkpoint), 1, 8)[0])
        finally:
            module.Encoder.encode = encode
        self.assertIn(record['outcome'], REPLAYABLE, record['error'])
        data = Decisions.from_records([record])
        self.assertEqual(len(seen), len(record['labels'][0]) + len(record['labels'][1]))
        self.assertEqual(len(data), len(seen))
        for row, (pid, x, ids) in enumerate(seen):                # decision for decision, the same numbers
            self.assertEqual(int(data.seat[row]), pid, row)
            self.assertTrue(np.array_equal(data.x[row], x.astype(np.float16)), row)
            self.assertTrue(np.array_equal(data.ids[row], ids), row)
        self.assertTrue(np.isnan(data.q).all())                   # an untrained network scores nothing

    def test_the_arena_finds_it_by_its_name(self):
        # What the documentation says: --a ai.neural.player:NetPlayer, the checkpoint in the environment variable.
        from ai.neural.player import NetPlayer
        from ai.arena import load_player
        saved = os.environ.get(NetPlayer.MODEL_VARIABLE)
        os.environ[NetPlayer.MODEL_VARIABLE] = self.checkpoint
        try:
            player = load_player('ai.neural.player:NetPlayer', 1)
        finally:
            if saved is None:
                del os.environ[NetPlayer.MODEL_VARIABLE]
            else:
                os.environ[NetPlayer.MODEL_VARIABLE] = saved
        self.assertIsInstance(player, NetPlayer)


@unittest.skipUnless(TORCH, 'torch is not installed')
class TrainingTests(unittest.TestCase):

    @quiet
    def test_recorded_games_become_training_data_and_a_checkpoint(self):
        import ai.neural.train
        from ai.neural.record import load_records
        from ai.neural.decisions import Decisions
        from ai.neural.model import Net
        from ai.league import save_result
        kept = [r for r in (play_quietly(job) for job in _jobs(('SmartPlayer', 'RandomPlayer'), 4, 5, SMART))
                if r['outcome'] in REPLAYABLE]
        self.assertTrue(kept)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'games.jsonl')
            with open(path, 'w', encoding='utf-8') as handle:
                for index, record in enumerate(kept):
                    save_result(handle, index, record)
            data = Decisions.from_records(load_records(path))
            self.assertEqual(len(data), sum(len(r['labels'][0]) + len(r['labels'][1]) for r in kept))
            self.assertEqual(len(data.games), len(kept))
            self.assertEqual((data.x.dtype, data.x.shape[1], data.ids.shape[1], data.mask.shape[1]),
                             (np.float16, 1707, 86, 18))
            self.assertTrue(data.mask[np.arange(len(data)), data.action].all())      # it was legal
            scored = (~np.isnan(data.q)).any(axis=1)                 # decisions on which the AI scored its options
            self.assertTrue(scored.any())
            self.assertTrue((data.seat[scored] == 0).all() and (data.kind[scored] == 1).all())
            self.assertTrue(np.isnan(data.q[data.seat == 1]).all())   # RandomPlayer scores nothing
            self.assertTrue((np.isnan(data.value) == ~scored).all())  # an expected value exactly then
            self.assertTrue(set(np.unique(data.z)) <= {-1.0, 0.0, 1.0})
            rows = np.arange(len(data))
            hard = data.batch(rows)
            np.testing.assert_allclose(hard['pi'].sum(axis=1), 1.0, rtol=1e-5)
            self.assertTrue((hard['pi'][rows, data.action] == 1.0).all())
            soft = data.batch(rows, soft=1.0, tau=0.1)
            has = soft['has_q']
            with_scores = has.any(axis=1)
            self.assertTrue((soft['pi'][with_scores][~has[with_scores]] == 0.0).all())   # only what the AI considered
            np.testing.assert_allclose(soft['pi'].sum(axis=1), 1.0, rtol=1e-5)
            unscored = ~with_scores
            self.assertTrue((soft['pi'][rows[unscored], data.action[unscored]] == 1.0).all())   # nothing to weigh there: the action taken, undiluted
            first = int(np.flatnonzero(with_scores)[0])
            scores = data.q[first][has[first]]
            expected = np.exp((scores - scores.max()) / 0.1)
            expected /= expected.sum()
            np.testing.assert_allclose(soft['pi'][first][has[first]], expected, rtol=1e-4)
            np.testing.assert_allclose(soft['q'][first][has[first]], np.tanh(scores / 3.0), rtol=1e-6)   # squashed
            scaled = data.batch(rows, q_scale=2.0)
            np.testing.assert_allclose(scaled['q'][first][has[first]], np.tanh(scores / 2), rtol=1e-6)
            self.assertTrue(np.isfinite(scaled['q']).all())           # no score given: 0, never NaN
            np.testing.assert_allclose(scaled['value'][first], np.tanh(data.value[first] / 2), rtol=1e-6)
            taught = Decisions.from_records(kept, teachers=['SmartPlayer'], kinds=[1])
            self.assertEqual(set(np.unique(taught.seat)), {0})
            self.assertEqual(set(np.unique(taught.kind)), {1})
            self.assertEqual(len(taught), sum(1 for r in kept for kind, _, _, _ in r['labels'][0] if kind == 1))
            self.assertEqual(len(Decisions.concat([data, taught])), len(data) + len(taught))
            # the training script, end to end, on this little set: thirty epochs, enough to fit these few games
            out = os.path.join(folder, 'net.pt')
            argv, sys.argv = sys.argv, [
                'ai/neural/train.py', '--data', path, '--epochs', '30', '--batch', '64', '--hidden', '32', '--blocks', '1',
                '--val', '0.25', '--threads', '1', '--out', out, '--teachers', 'SmartPlayer', '--device', 'cpu']
            try:
                ai.neural.train.main()
            finally:
                sys.argv = argv
            net, meta = Net.load(out)
            self.assertEqual((net.config['hidden'], net.config['blocks']), (32, 1))
            seen = meta['validation']                              # the losses are numbers, never NaN
            self.assertTrue(np.isfinite([seen[name] for name in ('loss', 'policy', 'q', 'value', 'value_mse')]).all())
            self.assertEqual(meta['train_games'] + meta['val_games'], len(kept))
            self.assertEqual(meta['val_games'], 1)                 # a quarter of the four games, rounded
            every = sum(len(r['labels'][0]) for r in kept)         # every decision of the strategy AI ...
            self.assertTrue(0 < meta['decisions'] < every)         # ... less those of the game held out
            self.assertTrue(1 <= meta['epoch'] <= 30)
            first, by_then = meta['history'][0]['train'], meta['history'][-1]['train']   # up to the epoch kept
            self.assertTrue(all(by_then[i] < first[i] for i in (1, 2, 3)), (first, by_then))   # all three learn
            self.assertLess(by_then[3], 0.25)                      # the value too: it is not stuck at one output
            self.assertTrue(os.path.exists(out + '.last'))
            # --games: only the first games by their number, and --val 0: nothing held out
            argv, sys.argv = sys.argv, [
                'ai/neural/train.py', '--data', path, '--games', '2', '--epochs', '1', '--val', '0', '--threads', '1',
                '--device', 'cpu', '--hidden', '16', '--blocks', '1', '--out', out + '.two']
            try:
                ai.neural.train.main()
            finally:
                sys.argv = argv
            _, meta = Net.load(out + '.two')
            self.assertEqual((meta['train_games'], meta['val_games']), (2, 0))
            record = play_quietly(('RandomPlayer', 'net:' + out, 77, 3, 2, None))
            self.assertIn(record['outcome'], REPLAYABLE, record['error'])


@unittest.skipUnless(TORCH, 'torch is not installed')
class CommandLineTests(unittest.TestCase):
    """``python ai/neural/collect.py`` and ``python ai/neural/train.py`` in a fresh interpreter, as the documentation
    runs them.  A script run by its path gets its own directory first on sys.path, and nothing in
    ai/ may stand in for what the engine imports from there: a module ai/data.py once stood in for
    the engine's ``data`` package, and neither script could even import the engine."""

    def _run(self, *args):
        done = subprocess.run([sys.executable, '-B'] + list(args), cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=300,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
        said = done.stdout.decode(locale.getpreferredencoding(False), 'replace')
        self.assertEqual(done.returncode, 0, said[-3000:])

    def test_collect_and_train_run_by_their_path(self):
        with tempfile.TemporaryDirectory() as folder:
            games, out = os.path.join(folder, 'games.jsonl'), os.path.join(folder, 'net.pt')
            self._run('ai/neural/collect.py', '--seats', 'RandomPlayer,RandomPlayer', '--games', '4', '--workers', '2',
                      '--save', games)                           # two workers: they are started the Windows way
            with open(games, encoding='utf-8') as handle:
                self.assertEqual(len(handle.readlines()), 4)
            self._run('ai/neural/train.py', '--data', games, '--epochs', '1', '--device', 'cpu', '--threads', '1',
                      '--hidden', '16', '--blocks', '1', '--out', out)
            self.assertTrue(os.path.exists(out))


if __name__ == '__main__':
    unittest.main()
