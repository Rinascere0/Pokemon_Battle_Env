"""Tests of self-play reinforcement learning: the trajectories (``ai.neural.rollout``),
the PPO update (``ai.neural.ppo``) and the round loop of ``ai/neural/selfplay.py``.

Run from the repository root::

    python -m unittest tests.test_rl_selfplay -v

They need torch; without it they are skipped.
"""
import contextlib
import importlib.util
import io
import locale
import os
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
TEAMS = (3, 17)


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def mirror_job(folder, games=2, seed=5):
    """A mirror job on a small untrained network: both seats learn."""
    return {'seats': (('net', _untrained(folder)), ('net', _untrained(folder))),
            'learn': (True, True), 'games': games, 'teams': TEAMS, 'seed': seed}


def _untrained(folder):
    """A small untrained network, saved in ``folder``: the path of the checkpoint."""
    import torch
    from ai.neural.encode import Encoder
    from ai.neural.model import Net
    path = os.path.join(folder, 'untrained.pt')
    torch.manual_seed(0)                                  # the same untrained network every time
    Net.from_tables(Encoder(), hidden=32, blocks=1).save(path, {'note': 'untrained'})
    return path


class GaeTests(unittest.TestCase):
    """The advantages and returns of one seat's trajectory."""

    def test_a_small_case_by_hand(self):
        from ai.neural.rollout import gae
        advantage, ret = gae(np.array([0.5, 1.0], dtype=np.float32), np.array([0.2, 0.4], dtype=np.float32),
                             gamma=0.5, lam=0.5)
        np.testing.assert_allclose(advantage, [0.65, 0.6], atol=1e-6)
        np.testing.assert_allclose(ret, [0.85, 1.0], atol=1e-6)

    def test_with_no_values_it_is_the_discounted_reward(self):
        from ai.neural.rollout import gae
        rewards = np.array([0.1, -0.2, 2.0], dtype=np.float32)
        advantage, ret = gae(rewards, np.zeros(3, dtype=np.float32), gamma=0.5, lam=0.9)
        discounted = np.array([0.1 + 0.5 * 0.9 * -0.2 + 0.25 * 0.81 * 2.0,
                               -0.2 + 0.5 * 0.9 * 2.0, 2.0])
        np.testing.assert_allclose(advantage, discounted, atol=1e-5)
        np.testing.assert_allclose(ret, discounted, atol=1e-5)      # values of 0: return = advantage


class SeatRewardTests(unittest.TestCase):
    """The shaping of the plan and the terminal reward of the last decision."""

    def test_shaping_and_a_won_game(self):
        import ai.neural.rollout as module
        env = types.SimpleNamespace(winner=0)
        settings = dict(gamma=0.995, win=1.0, loss=-1.0, timeout=-0.1)
        rewards = module.seat_rewards([0.2, 0.3], 0.5, settings, env, pid=0)
        np.testing.assert_allclose(rewards, [0.995 * 0.3 - 0.2, 0.995 * 0.5 - 0.3 + 1.0], atol=1e-6)

    def test_a_timeout_is_rewarded_slightly_below_zero(self):
        import ai.neural.rollout as module
        env = types.SimpleNamespace(winner=None)
        settings = dict(gamma=0.995, win=1.0, loss=-1.0, timeout=-0.1)
        rewards = module.seat_rewards([0.0], 0.0, settings, env, pid=1)
        np.testing.assert_allclose(rewards, [-0.1], atol=1e-6)


@unittest.skipUnless(TORCH, 'torch is not installed')
class RolloutTests(unittest.TestCase):
    """What a played battle hands to the update."""

    @quiet
    def test_a_mirror_game_teaches_both_seats_and_keeps_to_the_masks(self):
        import ai.neural.rollout as module
        with tempfile.TemporaryDirectory() as folder:
            result = module.play_games(mirror_job(folder))
        self.assertEqual(len(result['games']), 2)
        self.assertEqual(len(result['trajectories']), 4)        # two learned seats, two games
        for seat in result['trajectories']:
            self.assertTrue(seat['mask'][np.arange(len(seat['action'])), seat['action']].all())
            self.assertTrue((seat['logp'] <= 0.0).all())     # 0 when one action was the only legal one
            self.assertTrue(((seat['value'] > -1.0) & (seat['value'] < 1.0)).all())
            self.assertTrue(np.isfinite(seat['adv']).all())
            self.assertTrue((np.abs(seat['ret']) < 2.0).all())
            self.assertTrue(set(seat['kind'].tolist()) <= {0, 1, 2, 3})
    @quiet
    def test_the_same_job_plays_the_same_games(self):
        import ai.neural.rollout as module
        with tempfile.TemporaryDirectory() as folder:
            first = module.play_games(mirror_job(folder))
            second = module.play_games(mirror_job(folder))
        for a, b in zip(first['trajectories'], second['trajectories']):
            for name in ('action', 'logp', 'value', 'reward', 'kind'):
                np.testing.assert_array_equal(a[name], b[name], err_msg=name)
        for a, b in zip(first['games'], second['games']):
            self.assertEqual((a['winner'], a['outcome'], a['rounds']), (b['winner'], b['outcome'], b['rounds']))

    @quiet
    def test_against_a_built_in_only_the_learner_writes(self):
        import ai.neural.rollout as module
        with tempfile.TemporaryDirectory() as folder:
            job = {'seats': (('net', _untrained(folder)), ('alpha', None)), 'learn': (True, False),
                   'games': 2, 'teams': TEAMS, 'seed': 7}
            result = module.play_games(job)
        self.assertEqual(len(result['trajectories']), 2)        # one seat of each game
        for game in result['games']:
            self.assertIn(game['outcome'], ('decided', 'timeout'))


@unittest.skipUnless(TORCH, 'torch is not installed')
class PpoTests(unittest.TestCase):
    """The update of one round's trajectories."""

    def _batch(self, net, n=64):
        import torch
        from ai.neural.encode import Encoder
        encoder = Encoder()
        rng = np.random.RandomState(0)
        with torch.no_grad():
            logits, _, _ = net.forward(np.zeros((n, encoder.dim), dtype=np.float16),
                                       np.zeros((n, encoder.n_ids), dtype=np.int64),
                                       np.ones((n, 18), dtype=bool))
        probabilities = np.exp((logits - logits.max(dim=1, keepdim=True)[0]).numpy())
        probabilities /= probabilities.sum(axis=1, keepdims=True)
        actions = np.array([rng.choice(18, p=row) for row in probabilities])
        logp = np.log(np.maximum(probabilities[np.arange(n), actions], 1e-12)).astype(np.float32)
        return {'x': rng.randn(n, encoder.dim).astype(np.float16),
                'ids': rng.randint(0, 4, size=(n, encoder.n_ids)),
                'mask': np.ones((n, 18), dtype=bool), 'action': actions, 'logp': logp,
                'adv': rng.randn(n).astype(np.float32),
                'ret': np.clip(rng.randn(n).astype(np.float32), -1.0, 1.0)}

    def test_repeated_updates_drive_the_policy_loss_down(self):
        import torch
        from ai.neural.encode import Encoder
        from ai.neural.model import Net
        from ai.neural import ppo
        torch.manual_seed(0)
        net = Net.from_tables(Encoder(), hidden=32, blocks=1)
        before = net.q.weight.detach().clone()
        batch = self._batch(net)
        optimizer = torch.optim.AdamW(net.parameters(), lr=1e-3)
        losses = [ppo.update(net, batch, optimizer, epochs=1, batch_size=32,
                             rng=np.random.RandomState(1))['policy'] for _ in range(8)]
        self.assertTrue(np.isfinite(losses).all())
        self.assertLess(losses[-1], losses[0])
        np.testing.assert_array_equal(before.numpy(), net.q.weight.detach().numpy())   # q is not taught

    def test_the_update_reports_what_it_did(self):
        import torch
        from ai.neural.encode import Encoder
        from ai.neural.model import Net
        from ai.neural import ppo
        torch.manual_seed(0)
        net = Net.from_tables(Encoder(), hidden=32, blocks=1)
        batch = self._batch(net)
        optimizer = torch.optim.AdamW(net.parameters(), lr=1e-4)
        stats = ppo.update(net, batch, optimizer, epochs=1, batch_size=64, rng=np.random.RandomState(2))
        for name in ('policy', 'value', 'entropy', 'kl', 'clipped'):
            self.assertTrue(np.isfinite(stats[name]), name)
        self.assertGreaterEqual(stats['entropy'], 0.0)
        self.assertLessEqual(stats['clipped'], 1.0)


@unittest.skipUnless(TORCH, 'torch is not installed')
class SelfplayTests(unittest.TestCase):
    """The pool, the schedules and one round of the command line's loop."""

    def test_the_pool_is_read_and_checked(self):
        from ai.neural import selfplay
        self.assertEqual(selfplay.read_pool('mirror:70,snap:20,alpha:10'),
                         [('mirror', 70), ('snap', 20), ('alpha', 10)])
        self.assertEqual(selfplay.read_pool('alpha'), [('alpha', 1)])
        with self.assertRaises(ValueError):
            selfplay.read_pool('champion:50')

    def test_the_schedules_run_from_their_start_to_their_end(self):
        from ai.neural import selfplay
        args = types.SimpleNamespace(lr=3e-4, ent=0.01, ent_min=0.003, rounds=10, start=0)
        self.assertAlmostEqual(selfplay.lr_of(args, 1), 3e-4, places=7)
        self.assertAlmostEqual(selfplay.entropy_of(args, 1), 0.01, places=7)
        self.assertAlmostEqual(selfplay.lr_of(args, 10), 0.3e-4, places=7)   # a tenth of the start
        self.assertAlmostEqual(selfplay.entropy_of(args, 10), 0.003, places=7)
        args.start = 5
        self.assertAlmostEqual(selfplay.lr_of(args, 6), 3e-4, places=7)   # a continued run starts over

    def test_a_draw_of_the_pool_falls_back_to_the_mirror(self):
        from ai.neural import selfplay
        rng = __import__('random').Random(0)
        self.assertEqual(selfplay.draw_opponent([('alpha', 100)], [], rng), ('alpha', None))
        self.assertEqual(selfplay.draw_opponent([('snap', 100)], [], rng), ('mirror', None))
        snaps = ['a', 'b']
        self.assertEqual(selfplay.draw_opponent([('snap', 100)], snaps, rng)[0], 'snap')

    def test_the_snapshots_of_a_run_come_out_oldest_first(self):
        from ai.neural import selfplay
        with tempfile.TemporaryDirectory() as folder:
            for name in ('net_12.pt', 'latest.pt', 'net_3.pt', 'log.txt', 'eval.pt'):
                open(os.path.join(folder, name), 'w').close()
            self.assertEqual(selfplay.snapshots(folder),
                             [os.path.join(folder, 'net_3.pt'), os.path.join(folder, 'net_12.pt')])

    def test_an_evaluated_game_scores_win_tie_crash_and_loss(self):
        """The keys are the ones ``ai.arena.play_one`` returns; there is no ``outcome``."""
        from ai.neural.selfplay import win_credit
        self.assertEqual(win_credit({'winner': 0, 'reason': 'Foe fainted'}), 1.0)
        self.assertEqual(win_credit({'winner': None, 'reason': 'the round cap was reached'}), 0.5)
        self.assertEqual(win_credit({'winner': None, 'reason': 'crash: IndexError'}), 0.0)
        self.assertEqual(win_credit({'winner': 1, 'reason': 'Our fainted'}), 0.0)

    @quiet
    def test_one_round_plays_updates_saves_and_continues(self):
        import torch
        from ai.neural import selfplay
        from ai.neural.model import Net
        with tempfile.TemporaryDirectory() as folder:
            module_root = os.path.join(folder, 'repo')
            os.makedirs(os.path.join(module_root, 'ai', 'models'))
            init = os.path.join(folder, 'init.pt')
            torch.manual_seed(0)
            from ai.neural.encode import Encoder
            Net.from_tables(Encoder(), hidden=32, blocks=1).save(init, {'note': 'init'})
            args = types.SimpleNamespace(
                run='pilot', init=init, rounds=1, batches=1, games_per_batch=2, workers=1,
                pool='alpha:100', teams=0, seed=0, temperature=1.0, max_rounds=150,
                lr=3e-4, epochs=2, batch=64, clip=0.2, gamma=0.995, lam=0.95,
                ent=0.01, ent_min=0.003, snap_every=1, eval_every=0, eval_games=4,
                device='cpu', start=0)
            old = selfplay.ROOT
            selfplay.ROOT = module_root
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    selfplay.run(args)                          # round 1, from the init weights
                    selfplay.run(args)                          # round 2: continues from latest.pt
            finally:
                selfplay.ROOT = old
            run_dir = os.path.join(module_root, 'ai', 'models', 'pilot')
            net, meta = Net.load(os.path.join(run_dir, 'latest.pt'))
            self.assertEqual(meta['round'], 2)
            self.assertTrue(os.path.exists(os.path.join(run_dir, 'net_1.pt')))
            with open(os.path.join(run_dir, 'log.txt'), encoding='utf-8') as handle:
                lines = handle.readlines()
            self.assertEqual(len(lines), 2)
            self.assertIn('round   1', lines[0])
            self.assertIn('decisions', lines[0])


@unittest.skipUnless(TORCH, 'torch is not installed')
class CommandLineTests(unittest.TestCase):
    """``python ai/neural/selfplay.py`` in a fresh interpreter, as the documentation runs it."""

    def test_the_help_runs_by_the_path(self):
        done = subprocess.run([sys.executable, '-B', 'ai/neural/selfplay.py', '--help'], cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
        said = done.stdout.decode(locale.getpreferredencoding(False), 'replace')
        self.assertEqual(done.returncode, 0, said[-3000:])
        self.assertIn('--rounds', said)


if __name__ == '__main__':
    unittest.main()
