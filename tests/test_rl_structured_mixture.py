"""Tests of the experts and the router on the scorer of the structured policy, of a wider scorer, and of a
training that begins from a checkpoint (``ai/neural/structured``, ``ai/neural/train.py``).

Run from the repository root::

    python -m unittest tests.test_rl_structured_mixture -v

They need torch; without torch they are skipped.

A training of the structured policy is continued in four ways: the policy as it is (``moe_base``), with the
scorer's hidden layer widened (``moe_wide``), with ``experts`` small networks on it that a router weighs
(``moe_soft``), and with the same experts weighed alike (``moe_uniform``).  ``ai/neural/train.py`` has
``--structured-experts``, ``--structured-routing``, ``--structured-scorer-width`` and ``--warm-start`` for them,
and ``--alpha-start`` and ``--alpha-epochs`` for the ramp by which the experts' correction comes in.  These tests
hold:

* what the options take and what a checkpoint says of them; that with no expert and the scorer's own width the
  network is the one of pull request #85;
* what each of the four adds in parameters; that the logits are the scorer's plus ``alpha`` times the weighed
  corrections; what the router reads -- and that no place of a team and no slot of a set is among it: a mixture
  follows a renaming as the scorer does;
* that every parameter is used; that a wider scorer, experts with a router and experts weighed alike begin as the
  checkpoint they are started from (``StructuredNet.start_from``, ``train.begins_as``), and what is refused;
* the ramp of ``alpha``; that each of the four continues a training from the command line and that its checkpoint
  plays; that a cut training goes on where it was and belongs to its options.
"""
import contextlib
import importlib.util
import io
import math
import os
import random
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402

from ai.league import save_result                           # noqa: E402
from ai.neural.model import LOGIT_OFF                       # noqa: E402
from ai.neural.record import play_quietly                   # noqa: E402
from tests.test_rl_structured import CLOSE, REPLAYABLE, SMART, _jobs, _points   # noqa: E402
from tests.test_rl_structured_ablations import RENAMEINGS, _batch, _distances  # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
WIDE = 638                                 # the scorer's hidden layer of moe_wide at the full size: 384 and 254 more
ARMS = dict(moe_base={}, moe_wide=dict(scorer_width=WIDE), moe_soft=dict(experts=4),      # as the constructor takes them
            moe_uniform=dict(experts=4, routing='uniform'))
WORDS = dict(moe_base=[], moe_wide=['--structured-scorer-width', str(WIDE)], moe_soft=['--structured-experts', '4'],
             moe_uniform=['--structured-experts', '4', '--structured-routing', 'uniform'])   # on the command line
ADDED = dict(moe_base=0, moe_wide=199898, moe_soft=200744, moe_uniform=199940)   # parameters over the policy, at the full size
PLAIN = ['arch', 'dim', 'n_ids', 'sizes', 'width', 'layers', 'heads', 'move_width', 'emb', 'flags', 'moves', 'entity', 'scorer']
STARTED = re.compile(r'warm start from (\S+): on (\d+) decisions this network and the checkpoint differ at most '
                     r'logits ([0-9.e+-]+), value ([0-9.e+-]+), q ([0-9.e+-]+)')


def _same(left, right):
    """Whether two states are the same to the bit: tensors, arrays, dictionaries, sequences, numbers."""
    import torch
    if torch.is_tensor(left):
        return torch.is_tensor(right) and torch.equal(left, right)
    if isinstance(left, np.ndarray):
        return isinstance(right, np.ndarray) and np.array_equal(left, right)
    if isinstance(left, dict):
        return isinstance(right, dict) and set(left) == set(right) and all(_same(left[key], right[key]) for key in left)
    if isinstance(left, (tuple, list)):
        return type(left) is type(right) and len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return type(left) is type(right) and left == right


def _gate_moves(net, encoder, points, seed=11):
    """``{kind: the farthest the weights a mixture gives its experts move under the renamings of that kind}``: for
    every decision point of ``points`` and every renaming of ``tests.test_rl_permutation._renamings``."""
    import torch
    from ai.neural.permutation import relabelled
    from tests.test_rl_permutation import _renamings
    rng = random.Random(seed)
    xs, numbers, masks, notes = [], [], [], []
    for look, _ in points[:60]:
        state, memory = look['state'], look['memory']
        renamings = [relabel for _, relabel in _renamings(rng, state)]      # six, an identity where there is nothing
        x, ids = encoder.encode(state, memory)
        xs.append(x[None]), numbers.append(ids[None]), masks.append(look['mask'][None])
        for relabel in renamings:
            x, ids, mask = relabelled(state, memory, relabel, encoder, look['in_turn'])
            xs.append(x[None]), numbers.append(ids[None]), masks.append(mask[None])
        notes.append(renamings)
    gates = []
    with torch.no_grad():
        for start in range(0, len(xs), 7 * 32):                            # a batch never cuts a decision point
            state, scored, kind, mask = net._read(np.concatenate(xs[start:start + 7 * 32]),
                                                   np.concatenate(numbers[start:start + 7 * 32]),
                                                   np.concatenate(masks[start:start + 7 * 32]))
            gates.append(net.mixture(state, scored, kind, mask)[0].numpy())
    gates = np.concatenate(gates)
    far = dict((kind, 0.0) for kind in RENAMEINGS)
    for i, renamings in enumerate(notes):
        for j, relabel in enumerate(renamings):
            if not relabel.identity:
                far[RENAMEINGS[j]] = max(far[RENAMEINGS[j]], float(np.abs(gates[7 * i + 1 + j] - gates[7 * i]).max()))
    return far


@unittest.skipUnless(TORCH, 'torch is not installed')
class MixtureTests(unittest.TestCase):
    """The decision points of three random battles on preset teams (``tests.test_rl_structured._points``)."""

    @classmethod
    def setUpClass(cls):
        from ai.neural.encode import Encoder
        cls.encoder = Encoder()
        cls.points = _points('presets')

    def test_the_options_and_what_a_checkpoint_says(self):
        import torch
        from ai.neural.model import Net, build
        from ai.neural.structured import POOLED, ROUTINGS, StructuredNet
        self.assertEqual((ROUTINGS, POOLED), (('soft', 'uniform'), 4))
        for unknown in (dict(experts=-1), dict(experts=1), dict(experts=4, routing='top'), dict(experts=4, scorer='flat'),
                        dict(scorer_width=63), dict(scorer_width=70, scorer='flat')):
            with self.assertRaises(ValueError, msg=str(unknown)):
                StructuredNet.from_encoder(self.encoder, width=32, layers=1, **unknown)
        for fine in (dict(experts=2), dict(experts=2, routing='uniform'), dict(scorer_width=70),
                     dict(experts=2, scorer_width=70), dict(scorer='flat')):
            StructuredNet.from_encoder(self.encoder, width=32, layers=1, **fine)
        x, ids, mask = _batch(self.encoder, self.points[:5])
        for name, options in ARMS.items():
            torch.manual_seed(1)
            net = StructuredNet.from_encoder(self.encoder, width=32, layers=1, **options).eval()
            # the config names what is not the default: a default checkpoint's is what it is on #85
            self.assertEqual(net.config.get('experts', 0), options.get('experts', 0), name)
            self.assertEqual(net.config.get('routing', 'soft'), options.get('routing', 'soft'), name)
            self.assertEqual(net.config.get('scorer_width', 64), options.get('scorer_width', 64), name)
            self.assertEqual(('experts' in net.config, 'scorer_width' in net.config),
                             ('experts' in options, 'scorer_width' in options), name)
            again = build(net.config).eval()                  # made again from what it says of itself
            again.load_state_dict(net.state_dict())
            self.assertEqual(again.config, net.config)
            for a, b in zip(net(x, ids, mask), again(x, ids, mask)):
                np.testing.assert_array_equal(a.detach().numpy(), b.detach().numpy())
        torch.manual_seed(1)
        self.assertEqual(sorted(StructuredNet.from_encoder(self.encoder, width=32, layers=1).config), sorted(PLAIN))
        # a mixture whose experts weigh alike, made of a checkpoint whose experts are routed (what a study may ask
        # of a trained mixture).  The router's weights have to go with it, or the load is refused.
        torch.manual_seed(1)
        soft = StructuredNet.from_encoder(self.encoder, width=32, layers=1, experts=4).eval()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'soft.pt')
            soft.save(path, {'note': 'made here'})
            blob = torch.load(path, weights_only=False)
            blob['config']['routing'] = 'uniform'
            moved = os.path.join(folder, 'with-router.pt')
            torch.save(blob, moved)
            with self.assertRaises(RuntimeError):
                Net.load(moved)
            blob['state'] = {name: value for name, value in blob['state'].items() if not name.startswith('router.')}
            alike = os.path.join(folder, 'alike.pt')
            torch.save(blob, alike)
            net, meta = Net.load(alike)
            self.assertEqual((meta, net.config['routing'], hasattr(net, 'router')), ({'note': 'made here'}, 'uniform', False))
            with torch.no_grad():
                state, scored, kind, told = soft._read(x, ids, mask)
                want = soft.policy(scored).squeeze(-1) + 0.25 * soft.mixture(state, scored, kind, told)[1].sum(dim=1)
                got, was = net(x, ids, mask), soft(x, ids, mask)
            np.testing.assert_allclose(got[0].numpy(), want.masked_fill(~told, LOGIT_OFF).numpy(), rtol=1e-5, atol=1e-5)
            for a, b in zip(got[1:], was[1:]):                # the value and the q are the scorer's
                np.testing.assert_allclose(a.numpy(), b.numpy(), rtol=1e-5, atol=1e-6)

    def test_with_no_experts_and_the_scorer_s_width_it_is_the_network_it_was(self):
        # What pull request #85 makes with every switch at its default, seed 0: the same parameters and the same
        # answer, and nothing in its state that was not there.  What that network computes is held by the
        # characterisation of tests/test_rl_structured_ablations.py.
        import torch
        from ai.neural.structured import StructuredNet
        torch.manual_seed(0)
        was = StructuredNet.from_encoder(self.encoder).eval()
        self.assertEqual((was.parameters_count(), len(was.experts)), (1884339, 0))
        self.assertEqual([name for name in was.state_dict() if 'alpha' in name or name.startswith(('experts.', 'router.'))], [])
        x, ids, mask = _batch(self.encoder, self.points[:40])
        with torch.no_grad():
            answer = was(x, ids, mask)
        for said in (dict(experts=0, routing='uniform'), dict(experts=0, routing='soft', scorer_width=384)):
            torch.manual_seed(0)
            net = StructuredNet.from_encoder(self.encoder, **said).eval()
            self.assertEqual((net.config, sorted(net.state_dict())), (was.config, sorted(was.state_dict())))
            for name, value in was.state_dict().items():
                self.assertTrue(torch.equal(net.state_dict()[name], value), name)
            with torch.no_grad():
                for a, b in zip(net(x, ids, mask), answer):
                    np.testing.assert_array_equal(a.numpy(), b.numpy())

    def test_what_each_of_the_four_adds_in_parameters(self):
        from ai.neural.structured import StructuredNet, expert_size, router_size
        base = StructuredNet.from_encoder(self.encoder).parameters_count()
        for name, options in ARMS.items():
            self.assertEqual(StructuredNet.from_encoder(self.encoder, **options).parameters_count() - base, ADDED[name], name)
        self.assertEqual((expert_size(384), router_size(192, 4)), (49985, 804))
        self.assertEqual(4 * expert_size(384) + router_size(192, 4), ADDED['moe_soft'])
        for width in (32, 64, 192):
            one = StructuredNet.from_encoder(self.encoder, width=width, layers=1).parameters_count()
            self.assertEqual(StructuredNet.from_encoder(self.encoder, width=width, layers=1, experts=4).parameters_count() - one,
                             4 * expert_size(2 * width) + router_size(width, 4), width)
            self.assertEqual(StructuredNet.from_encoder(self.encoder, width=width, layers=1, experts=4,
                                                        routing='uniform').parameters_count() - one, 4 * expert_size(2 * width), width)
        expert = StructuredNet.from_encoder(self.encoder, experts=4).experts[0]
        self.assertEqual([(layer.in_features, layer.out_features) for layer in (expert.up, expert.back, expert.read)],
                         [(384, 64), (64, 384), (384, 1)])
        wide = StructuredNet.from_encoder(self.encoder, scorer_width=WIDE)
        self.assertEqual((wide.score_in.out_features, wide.policy.in_features, wide.q.in_features), (WIDE, WIDE, WIDE))
        self.assertEqual((4 * 192 + 16 + 1) * (WIDE - 384) + 2 * (WIDE - 384), ADDED['moe_wide'])   # 254 units in, out of two heads

    def test_the_logits_are_the_scorer_s_plus_alpha_times_the_weighed_corrections(self):
        import torch
        from torch.nn import functional as F
        from ai.neural.structured import StructuredNet, pooled_mask
        torch.manual_seed(0)
        soft = StructuredNet.from_encoder(self.encoder, width=64, layers=2, experts=4).eval()
        torch.manual_seed(0)
        alike = StructuredNet.from_encoder(self.encoder, width=64, layers=2, experts=4, routing='uniform').eval()
        x, ids, mask = _batch(self.encoder, self.points[:40])
        told = torch.as_tensor(mask, dtype=torch.bool)
        heads = {}
        for name, net in (('soft', soft), ('uniform', alike)):
            for alpha in (0.0, 0.3, 1.0):
                net.alpha.fill_(alpha)
                with torch.no_grad():
                    state, scored, kind, legal = net._read(x, ids, mask)
                    logits, value, q = net(x, ids, mask)
                    explained = net.explain(x, ids, mask)
                    of_each = [expert.read(F.relu(expert.back(F.relu(expert.up(scored))))).squeeze(-1) for expert in net.experts]
                    corrections = torch.stack(of_each, dim=1) * legal[:, None, :]            # [B, 4, 18]: 0 where illegal
                    if name == 'soft':
                        gate = torch.softmax(net.router(torch.cat([state, kind, pooled_mask(legal)], dim=-1)), dim=-1)
                    else:
                        gate = torch.full((len(x), 4), 0.25)
                    want = net.policy(scored).squeeze(-1) + alpha * (gate[:, :, None] * corrections).sum(dim=1)
                np.testing.assert_allclose(logits.numpy(), want.masked_fill(~told, LOGIT_OFF).numpy(), rtol=1e-5, atol=2e-5,
                                           err_msg='%s %s' % (name, alpha))
                self.assertTrue((logits[~told] == LOGIT_OFF).all())
                for a, b in zip(explained[:3], (logits, value, q)):     # explain: forward, and what the experts did
                    self.assertTrue(torch.equal(a, b))
                np.testing.assert_array_equal(explained[3].numpy(), gate.numpy())
                np.testing.assert_array_equal(explained[4].numpy(), corrections.numpy())
                heads[name, alpha] = (value.clone(), q.clone())
            print('\n%s, untrained, alpha 1: the corrections of the four experts are %.3f apart on a legal action, and '
                  'together they move a logit by %.3f at the most' % (
                      name, float(corrections.std(dim=1)[told].mean()),
                      float((gate[:, :, None] * corrections).sum(dim=1)[told].abs().max())))
        for name in ('soft', 'uniform'):                # the value and the q are the scorer's: no alpha, no expert in them
            for alpha in (0.3, 1.0):
                for a, b in zip(heads[name, alpha], heads[name, 0.0]):
                    self.assertTrue(torch.equal(a, b))
        for a, b in zip(heads['soft', 0.0], heads['uniform', 0.0]):     # one network but for the router, under one seed
            self.assertTrue(torch.equal(a, b))

    def test_the_router_reads_the_state_the_kind_and_what_the_mask_says_not_a_number(self):
        import torch
        from ai.neural.structured import POOLED, StructuredNet, pooled_mask
        torch.manual_seed(0)
        net = StructuredNet.from_encoder(self.encoder, width=64, layers=2, experts=4).eval()
        self.assertEqual((net.router.in_features, net.router.out_features), (64 + 4 + POOLED, 4))
        x, ids, mask = _batch(self.encoder, self.points[:60])
        pooled = np.stack([mask[:, :4].sum(1), mask[:, 4:8].sum(1), mask[:, 8:12].sum(1), mask[:, 12:].sum(1)], 1).astype(np.float32)
        np.testing.assert_array_equal(pooled_mask(mask).numpy(), pooled)
        seen = []
        hook = net.router.register_forward_pre_hook(lambda module, args: seen.append(args[0]))
        with torch.no_grad():
            state, scored, kind, legal = net._read(x, ids, mask)
            gate, _ = net.mixture(state, scored, kind, legal)
        hook.remove()
        torch.testing.assert_close(seen[0], torch.cat([state, kind, torch.from_numpy(pooled)], dim=-1))
        self.assertTrue(torch.allclose(gate.sum(dim=-1), torch.ones(len(gate))))
        print('\nuntrained router on %d decision points: the experts count %s on average, %.3f from 1/4 each; the greatest '
              'share %.3f' % (len(x), np.round(gate.mean(dim=0).numpy(), 3).tolist(), float((gate - 0.25).abs().mean()),
                              float(gate.max())))
        self.assertLess(float((gate - 0.25).abs().mean()), 0.2)            # it begins roughly alike

    def test_a_mixture_follows_a_renaming_as_the_policy_does(self):
        # The equivalence of tests/test_rl_structured.py, asked of the three networks that change the scorer, and of
        # the weights the router gives their experts.  (With the legal mask by action number for the router's input
        # an untrained mixture moved under a renaming of the bench in 254 of 473 renamings.)
        import torch
        from ai.neural.structured import StructuredNet
        for name, options in (('soft', dict(experts=4)), ('uniform', dict(experts=4, routing='uniform')),
                              ('wide', dict(scorer_width=2 * 64 + 50))):
            torch.manual_seed(0)
            net = StructuredNet.from_encoder(self.encoder, width=64, layers=2, **options).eval()
            far = _distances(net, self.encoder, self.points, seed=11)
            print('\n%s, untrained: ' % name + '; '.join('%s: %d of %d renamings move it, farthest %.2e' % (
                kind, sum(1 for distance in moved if distance > CLOSE), len(moved), max(moved)) for kind, moved in far.items()))
            self.assertLess(max(max(moved) for moved in far.values()), CLOSE, name)
            if 'experts' in options:
                gate = _gate_moves(net, self.encoder, self.points)
                print('   the weights it gives its experts move at most: %s' % ', '.join(
                    '%s %.2e' % (kind, distance) for kind, distance in gate.items()))
                self.assertLess(max(gate.values()), 1e-5, name)

    def test_every_parameter_of_the_three_arms_is_used(self):
        import torch
        from ai.neural.structured import StructuredNet
        x, ids, mask = _batch(self.encoder, self.points[:24])
        for name in ('moe_wide', 'moe_soft', 'moe_uniform'):
            torch.manual_seed(0)
            net = StructuredNet.from_encoder(self.encoder, width=32, layers=1, **ARMS[name])
            logits, value, q = net(x, ids, mask)
            (logits.sum() + value.sum() + q.sum()).backward()
            unused = sorted(piece[0] for piece in net.named_parameters()
                            if piece[1].grad is None or not torch.isfinite(piece[1].grad).all())
            self.assertEqual(unused, [], name)

    def test_a_wider_scorer_and_experts_begin_as_the_checkpoint_they_start_from(self):
        import torch
        from ai.neural import train
        from ai.neural.model import Net
        from ai.neural.structured import StructuredNet
        width, layers = 64, 2
        torch.manual_seed(0)
        was = StructuredNet.from_encoder(self.encoder, width=width, layers=layers).eval()
        blob = dict(config=dict(was.config), state=was.state_dict())
        x, ids, mask = _batch(self.encoder, self.points[:50])
        fixed = train.tensors(dict(x=x, ids=ids, mask=mask), 'cpu')
        batch = (fixed['x'], fixed['ids'], fixed['mask'])
        with torch.no_grad():
            answer = was(x, ids, mask)

        def fresh(options, seed=1):
            torch.manual_seed(seed)
            return StructuredNet.from_encoder(self.encoder, width=width, layers=layers, **options)

        def begun(options, seed=1, other=blob):
            net = fresh(options, seed)
            net.start_from(other)
            return net

        for name, options in (('moe_wide', dict(scorer_width=2 * width + 50)), ('moe_soft', dict(experts=4)),
                              ('moe_uniform', dict(experts=4, routing='uniform'))):
            net = begun(options)
            far = train.begins_as(net, blob, batch)
            print('\n%s begun from the checkpoint: they differ at most %s' % (
                name, ' '.join('%s %.2e' % kv for kv in far.items())))
            self.assertLessEqual(max(far.values()), 1e-5, name)
            mine, theirs = net.state_dict(), blob['state']
            new = sorted(set(mine) - set(theirs))
            self.assertTrue(all(key.startswith(('experts.', 'router.')) or key == 'alpha' for key in new), new)
            self.assertEqual(sum(key.startswith('experts.') for key in new), 0 if name == 'moe_wide' else 24)
            self.assertEqual(hasattr(net, 'router'), name == 'moe_soft')
            net.eval()                                     # as it plays: in float32, the experts left out
            if name != 'moe_wide':
                self.assertEqual(float(net.alpha), 1.0)    # alpha is not the checkpoint's to give
                with torch.no_grad():
                    net.alpha.zero_()
            with torch.no_grad():
                got = net(x, ids, mask)
            for a, b in zip(got, answer):
                np.testing.assert_allclose(a.numpy(), b.numpy(), rtol=1e-4, atol=1e-4, err_msg=name)
            if name == 'moe_wide':                         # the units the checkpoint had not: random in, nothing to say out
                for key in ('score_in.weight', 'score_in.bias'):
                    self.assertTrue(torch.equal(mine[key][:2 * width], theirs[key]), key)
                self.assertFalse(torch.equal(mine['score_in.weight'][2 * width:], theirs['score_in.weight'][:50]))
                self.assertEqual((float(mine['policy.weight'][:, 2 * width:].abs().max()),
                                  float(mine['q.weight'][:, 2 * width:].abs().max())), (0.0, 0.0))
        # under one seed the mixture that routes and the one that weighs alike are one network but for the router
        for seed in (0, 5):
            pair = dict((routing, begun(dict(experts=4, routing=routing), seed)) for routing in ('soft', 'uniform'))
            for key, value in pair['soft'].state_dict().items():
                if not key.startswith('router.'):
                    self.assertTrue(torch.equal(pair['uniform'].state_dict()[key], value), '%s under seed %d' % (key, seed))
        # a checkpoint whose number tables were three rows shorter: grown as Net.load grows them, and the same function
        torch.manual_seed(5)
        older = StructuredNet(self.encoder.dim, self.encoder.n_ids, [max(1, n - 3) for n in StructuredNet.sizes_now()],
                              width=width, layers=layers)
        grown = dict(config=dict(older.config), state=older.state_dict())
        far = train.begins_as(begun(dict(experts=4), 2, grown), grown, batch)
        print('\nfrom a checkpoint whose tables were three rows shorter: %s' % ' '.join('%s %.2e' % kv for kv in far.items()))
        self.assertLessEqual(max(far.values()), 1e-5)
        # a network that is not the checkpoint any more does not pass, whatever it is said to be
        moved = begun(dict(experts=4))
        with torch.no_grad():
            moved.policy.weight.add_(0.1)
        for net in (moved, fresh(dict(experts=4), 9)):
            with self.assertRaises(ValueError):
                train.begins_as(net, blob, batch)
        # what a warm start refuses
        mixture = fresh(dict(experts=4), 4)
        wider = fresh(dict(scorer_width=2 * width + 50), 4)
        another = fresh(dict(entity='summary'), 4)
        plain = Net.from_tables(self.encoder, hidden=32, blocks=1)
        for note, other in (('a checkpoint with experts of its own', dict(config=dict(mixture.config), state=mixture.state_dict())),
                            ('the wider scorer', dict(config=dict(wider.config), state=wider.state_dict())),
                            ('another switch', dict(config=dict(another.config), state=another.state_dict())),
                            ('another size', dict(config=dict(was.config, width=96), state=was.state_dict())),
                            ('the plain network', dict(config=dict(plain.config), state=plain.state_dict())),
                            ('a tensor missing', dict(config=dict(was.config),
                                                      state={k: v for k, v in was.state_dict().items() if k != 'value.bias'}))):
            with self.assertRaises(ValueError, msg=note):
                fresh(dict(experts=4)).start_from(other)

    def test_the_ramp_of_alpha(self):
        from ai.neural import train
        per_epoch = 2300

        def at(step, epochs=3.0):
            return train.alpha_at(step, per_epoch, 0.1, epochs)

        for step, want in ((0, 0.1), (per_epoch, 0.4), (int(1.5 * per_epoch), 0.55), (2 * per_epoch, 0.7),
                           (3 * per_epoch - 1, 1.0 - 0.9 / (3 * per_epoch)), (3 * per_epoch, 1.0), (40 * per_epoch, 1.0)):
            self.assertAlmostEqual(at(step), want, places=9, msg=str(step))
        self.assertEqual([train.alpha_at(step, per_epoch, 0.1, 0) for step in (0, 5, per_epoch)], [1.0, 1.0, 1.0])
        self.assertEqual((train.alpha_at(0, per_epoch, 0.0, 3.0), train.alpha_at(7 * per_epoch, per_epoch, 0.5, 2.0)), (0.0, 1.0))


@unittest.skipUnless(TORCH, 'torch is not installed')
class TrainingTests(unittest.TestCase):
    """Four games of a strategy AI against a random player, recorded once."""

    @classmethod
    def setUpClass(cls):
        kept = [r for r in (play_quietly(job) for job in _jobs(('SmartPlayer', 'RandomPlayer'), 4, 5, SMART))
                if r['outcome'] in REPLAYABLE]
        cls.folder = tempfile.TemporaryDirectory()
        cls.data = os.path.join(cls.folder.name, 'games.jsonl')
        with open(cls.data, 'w', encoding='utf-8') as handle:
            for index, record in enumerate(kept):
                save_result(handle, index, record)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def _train(self, name, *extra, epochs=4):
        """``ai/neural/train.py --arch structured`` (width 32, one layer) with ``extra`` on the command line, run
        quietly: the path of the checkpoint and what it printed."""
        import ai.neural.train
        out = os.path.join(self.folder.name, name + '.pt')
        argv = ['ai/neural/train.py', '--data', self.data, '--arch', 'structured', '--width', '32', '--layers', '1',
                '--epochs', str(epochs), '--batch', '32', '--val', '0.25', '--threads', '1', '--out', out,
                '--teachers', 'SmartPlayer', '--device', 'cpu'] + list(extra)
        said = io.StringIO()
        with mock.patch.object(sys, 'argv', argv), contextlib.redirect_stdout(said):
            ai.neural.train.main()
        return out, said.getvalue()

    def _base(self, name):
        """A training of two epochs: its last checkpoint is what the four continue from."""
        base, _ = self._train(name, epochs=2)
        return base + '.last'

    def test_each_of_the_four_continues_a_training_from_the_command_line_and_plays(self):
        import torch
        from ai.neural import train
        from ai.neural.model import Net
        from ai.neural.structured import StructuredNet
        start = self._base('base')
        for name in ARMS:
            out, said = self._train(name, '--warm-start', start, *WORDS[name])
            found = STARTED.search(said)
            self.assertIsNotNone(found, name)
            net, meta = Net.load(out)                           # Net.load gives the structured one back
            best, last = torch.load(out, weights_only=False), torch.load(out + '.last', weights_only=False)
            per_epoch = max(1, (meta['decisions'] + 32 - 1) // 32)
            self.assertEqual((found.group(1), int(found.group(2))), (start, min(meta['decisions'], 2048)), name)
            self.assertTrue(all(float(found.group(k)) <= 1e-5 for k in (3, 4, 5)), found.group(0))
            self.assertIs(type(net), StructuredNet)
            self.assertEqual([meta['args'][key] for key in (
                'structured_experts', 'structured_routing', 'structured_scorer_width', 'alpha_start', 'alpha_epochs', 'warm_start')],
                [ARMS[name].get('experts', 0), ARMS[name].get('routing', 'soft'), ARMS[name].get('scorer_width', 0), 0.1, 3.0,
                 start], name)
            history = last['meta']['history']
            first, now = history[0]['train'], history[-1]['train']
            print('\n%s: %d parameters; %s; train loss (total, policy, q, value) of the first epoch %s, of the fourth %s; '
                  'the experts on the held-out games of the fourth: %s' % (
                      name, net.parameters_count(), found.group(0).split(': ', 1)[1], [round(v, 4) for v in first],
                      [round(v, 4) for v in now], history[-1]['val'].get('experts')))
            self.assertEqual(len(history), 4, name)
            self.assertLess(now[1], first[1], name)             # the policy goes on learning
            # alpha is kept with the weights: what the ramp had reached when that epoch ended, and 1 at the end
            self.assertEqual('alpha' in best['state'], 'experts' in ARMS[name], name)
            if 'experts' in ARMS[name]:
                self.assertAlmostEqual(float(best['state']['alpha']), train.alpha_at(meta['epoch'] * per_epoch - 1, per_epoch),
                                       places=6, msg=name)
                self.assertEqual(float(last['state']['alpha']), 1.0, name)
            # what the training measured of the experts on the held-out games: with experts only
            self.assertEqual(['experts' in row['val'] for row in history], ['experts' in ARMS[name]] * 4, name)
            if 'experts' in ARMS[name]:
                seen = history[-1]['val']['experts']
                self.assertEqual((len(seen['usage']), [len(row) for row in seen['by_kind']]), (4, [4] * 4))
                self.assertAlmostEqual(sum(seen['usage']), 1.0, places=5)
                self.assertTrue(np.isfinite(seen['usage'] + [seen['entropy'], seen['spread'], seen['shift']]
                                            + [value for row in seen['by_kind'] for value in row]).all())
                self.assertTrue(-1e-6 <= seen['entropy'] <= math.log(4) + 1e-6)
            record = play_quietly(('RandomPlayer', 'net:' + out, 77, 3, 2, None))
            self.assertIn(record['outcome'], REPLAYABLE, (name, record['error']))
            self.assertEqual((record['illegal'], record['calls'][1] > 0), (0, True), name)
        # the trained mixture with its experts weighed alike at play: a copy of its checkpoint without the router
        blob = torch.load(os.path.join(self.folder.name, 'moe_soft.pt'), weights_only=False)
        blob['config']['routing'] = 'uniform'
        blob['state'] = {key: value for key, value in blob['state'].items() if not key.startswith('router.')}
        alike = os.path.join(self.folder.name, 'moe_soft_alike.pt')
        torch.save(blob, alike)
        record = play_quietly(('RandomPlayer', 'net:' + alike, 77, 3, 2, None))
        self.assertIn(record['outcome'], REPLAYABLE, record['error'])

    def test_a_cut_training_goes_on_where_it_was_and_belongs_to_its_options(self):
        # What tests/test_rl_structured_ablations.py asks of a variant's training state, asked of a mixture's.
        import hashlib
        import json
        import torch
        from ai.neural import train
        start = self._base('base')
        words = WORDS['moe_soft']
        whole, _ = self._train('soft-whole', '--warm-start', start, *words, epochs=3)
        cut, _ = self._train('soft-cut', '--warm-start', start, *words, '--stop-after', '1', epochs=3)
        self.assertFalse(os.path.exists(cut + '.last'))
        state = torch.load(cut + '.training', weights_only=False)
        per_epoch = max(1, (state['best_model']['meta']['decisions'] + 32 - 1) // 32)
        at_cut = float(state['state']['alpha'])
        self.assertAlmostEqual(at_cut, train.alpha_at(per_epoch - 1, per_epoch), places=6)     # where the ramp was
        with open(start, 'rb') as stream:
            self.assertEqual(state['identity']['warm_start'], hashlib.sha256(stream.read()).hexdigest())
        with self.assertRaises(SystemExit):                    # a warm start and a training state together
            self._train('soft-cut', '--warm-start', start, '--resume-training', cut + '.training', epochs=3)
        for other in (['--alpha-start', '0.2'], ['--alpha-epochs', '2'], ['--structured-experts', '2'],
                      ['--structured-routing', 'uniform']):
            with self.assertRaises(ValueError):                # not resumed as another network or another ramp
                self._train('soft-cut', *words, *other, '--resume-training', cut + '.training', epochs=3)
        with open(cut + '.progress.json') as stream:           # the refusals wrote nothing: the state is where the cut left it
            self.assertEqual(json.load(stream)['phase'], 'paused')
        self._train('soft-cut', *words, '--resume-training', cut + '.training', epochs=3)
        a, b = torch.load(whole + '.training', weights_only=False), torch.load(cut + '.training', weights_only=False)
        for field in ('state', 'optimizer', 'scheduler', 'epoch', 'best', 'history'):
            self.assertTrue(_same(a[field], b[field]), field)
        self.assertTrue(_same(a['best_model']['state'], b['best_model']['state']))
        self.assertTrue(_same(torch.load(whole + '.last', weights_only=False)['state'],
                              torch.load(cut + '.last', weights_only=False)['state']))
        end = train.alpha_at(3 * per_epoch - 1, per_epoch)   # the ramp is over at the first step of the fourth epoch
        for one in (a, b):
            self.assertAlmostEqual(float(one['state']['alpha']), end, places=6)
        print('\na mixture trained in one go and in two segments (cut after epoch 1, where alpha was %.3f; after three epochs '
              'of %d steps it is %.3f): the states are the same to the bit' % (at_cut, per_epoch, end))


if __name__ == '__main__':
    unittest.main()
