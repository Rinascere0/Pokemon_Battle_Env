"""Tests of the ablation switches of the structured policy (``ai/neural/structured``).

Run from the repository root::

    python -m unittest tests.test_rl_structured_ablations -v

They need torch; without torch they are skipped.

Four switches take one of the ideas of the structured policy out: ``moves='ordered'``,
``entity='summary'``, ``scorer='flat'`` and ``flags=False``; ``ai/neural/train.py`` has
``--structured-moves``, ``--structured-entity``, ``--structured-scorer`` and ``--structured-flags`` for
them.  These tests hold:

* that with every switch at its default the network is the one it was before the switches existed (master
  ``7129cf4``): the layers seed 0 draws are the numbers printed there, what it computes is what the module
  says, written out here once more one Pokemon and one action at a time, and a checkpoint whose config names no
  switch is loaded as that network;
* what each switch changes -- its parameters, what a token or a head reads -- and what it leaves of the renaming
  equivalence of ``tests/test_rl_structured.py``: ``summary`` keeps all of it, ``ordered`` loses the move slots,
  ``flat`` loses the places of the player's team and the move slots;
* that every parameter of every variant is used, that each one trains from the command line and that its
  checkpoint plays, and that a training state belongs to the switches it was made with.
"""
import contextlib
import importlib.util
import io
import json
import math
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402

from ai.league import save_result                           # noqa: E402
from ai.neural.record import play_quietly                   # noqa: E402
from tests.test_rl_structured import CLOSE, REPLAYABLE, SMART, _jobs, _points, _policy   # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
MOVED = 1e-3                                 # a policy this far (total variation) from the original under a renaming: moved
RENAMEINGS = ('the bench', 'the other bench', 'the moves of the active', 'the moves of the team',
              'the moves of the other team', 'everything')                       # the kinds ``_renamings`` draws, in their order
SWITCHES = dict(structured={}, ordered=dict(moves='ordered'), summary=dict(entity='summary'),   # as the constructor takes them
                flat=dict(scorer='flat'), filled=dict(flags=False))
WORDS = dict(structured=[], ordered=['--structured-moves', 'ordered'], summary=['--structured-entity', 'summary'],
             flat=['--structured-scorer', 'flat'], filled=['--structured-flags', 'filled'])    # the same, on the command line
DEFAULT = dict(moves='pooled', entity='full', scorer='structured', flags=True)

# What master 7129cf4 prints for the network with every switch at its default, made under seed 0 at its full
# size: the first three weights of every layer.  (The four number tables are left out: their draws come after
# these and follow the lengths of the tables of the day.)
DRAWN = dict(move_in=(-0.14208937, 0.24292026, 0.37137347), move_out=(-0.19956367, 0.063134134, -0.00098694453),
             move_to=(-0.065002844, -0.15325709, 0.045370404), mon_in=(-0.024597781, -0.13211484, 0.060184035),
             mon_out=(-0.10925969, 0.056512296, 0.11917038), field_in=(0.13750358, 0.25897801, 0.17040011),
             score_in=(-0.014447434, 0.046966035, 0.025783304), policy=(0.0046419185, 0.045709584, -0.041297264),
             q=(0.027716387, -0.025586372, 0.00332822), value=(-0.0017128433, -0.035208654, 0.018518837))
OWN = 1847107                               # the parameters of the default other than the tables: no new number in the data moves it


def _batch(encoder, points, rows=None):
    """``(x, ids, mask)`` of ``points`` (``rows``: the ones to take), as arrays, as ``forward`` takes them."""
    made = [encoder.encode(look['state'], look['memory']) for look, _ in points]
    x, ids = [np.concatenate([piece]) for piece in zip(*made)]
    mask = np.concatenate([look['mask'][None] for look, _ in points])
    return (x, ids, mask) if rows is None else (x[rows], ids[rows], mask[rows])


def _distances(net, encoder, points, seed=0):
    """How far the policy moves under renaming: for every decision point of ``points`` and every kind of renaming of
    ``tests.test_rl_permutation._renamings``, the total variation between the policy under the renaming, brought
    back under the old names (``restore``), and the original.  ``{kind: [distance, ...]}`` over the renamings that
    renamed something."""
    import torch
    from ai.neural.permutation import relabelled, restore, struggling
    from tests.test_rl_permutation import _renamings
    rng = random.Random(seed)
    xs, numbers, masks, notes = [], [], [], []
    for look, _ in points:
        state, memory = look['state'], look['memory']
        pivot, out_of_moves = state['my_team']['pivot'], struggling(state)
        renamings = [relabel for _, relabel in _renamings(rng, state)]      # six, an identity where there is nothing
        x, ids = encoder.encode(state, memory)
        xs.append(x[None]), numbers.append(ids[None]), masks.append(look['mask'][None])
        for relabel in renamings:
            x, ids, mask = relabelled(state, memory, relabel, encoder, look['in_turn'])
            xs.append(x[None]), numbers.append(ids[None]), masks.append(mask[None])
        notes.append((pivot, out_of_moves, look['mask'], renamings))
    logits = []
    with torch.no_grad():
        for start in range(0, len(xs), 7 * 64):                            # a batch never cuts a decision point
            a, _, _ = net(np.concatenate(xs[start:start + 7 * 64]), np.concatenate(numbers[start:start + 7 * 64]),
                          np.concatenate(masks[start:start + 7 * 64]))
            logits.append(a.numpy())
    logits = np.concatenate(logits)
    out = dict((kind, []) for kind in RENAMEINGS)
    for i, (pivot, out_of_moves, mask, renamings) in enumerate(notes):
        base = 7 * i
        mine = _policy(logits[base], mask)
        for j, relabel in enumerate(renamings):
            if not relabel.identity:
                back = restore(logits[base + 1 + j], relabel, pivot, out_of_moves)
                out[RENAMEINGS[j]].append(0.5 * float(np.abs(_policy(back, mask) - mine).sum()))
    return out


def _reference(net, x, ids, mask):
    """What the module says the default network computes, from the weights of ``net`` (a default one), written out
    one Pokemon, one layer and one action at a time: the attention by its definition, no
    ``nn.MultiheadAttention``, nothing gathered across the batch.  ``(logits, value, q)`` as arrays."""
    import torch
    from torch.nn import functional as F
    from ai.neural.env import N_ACTIONS, SWITCH
    from ai.neural.model import LOGIT_OFF
    from ai.neural.structured import PLACES, SLOTS, parts

    def linear(layer, *vectors):
        return layer.weight @ torch.cat(vectors) + layer.bias

    def normalised(norm, vector):
        return norm.weight * (vector - vector.mean()) / (vector.var(unbiased=False) + norm.eps).sqrt() + norm.bias

    p = parts(x, ids, mask)
    logits, values, qs = [], [], []
    for b in range(x.shape[0]):
        moves = [[linear(net.move_out, F.relu(linear(net.move_in, p['move_x'][b, mon, slot],
                                                   net.move.weight[p['moves']][b, mon, slot])))
                  for slot in range(SLOTS)] for mon in range(2 * PLACES)]         # every move of every Pokemon
        entities = []
        for mon in range(2 * PLACES):                                   # a Pokemon: its features, numbers, set, summary, role
            pooled = normalised(net.move_set, torch.cat([sum(moves[mon]) / SLOTS, torch.stack(moves[mon]).amax(0)]))
            entities.append(linear(net.mon_out, F.relu(linear(
                net.mon_in, p['mon'][b, mon], p['known'][b, mon], net.species.weight[p['species']][b, mon],
                net.item.weight[p['item']][b, mon], net.ability.weight[p['ability']][b, mon], pooled,
                p['summary'][b, mon], p['role'][b, mon]))))
        tokens = [linear(net.field_in, p['field'][b], p['memory'][b], p['kind_x'][b],
                         net.move.weight[p['last_move']][b].flatten())] + entities        # the global token, then the twelve
        for layer in net.layers:
            asked = torch.stack([normalised(layer.norm[0], token) for token in tokens])         # [13, width]
            width, heads = asked.shape[1], layer.attention.num_heads
            asked, key, value = torch.chunk(asked @ layer.attention.in_proj_weight.T + layer.attention.in_proj_bias,
                                            3, dim=-1)
            asked, key, value = [piece.reshape(-1, heads, width // heads).transpose(0, 1) for piece in (asked, key, value)]
            weights = (asked @ key.transpose(-1, -2) / math.sqrt(width // heads)).softmax(-1)  # [heads, 13, 13]
            seen = (weights @ value).transpose(0, 1).reshape(-1, width) @ layer.attention.out_proj.weight.T \
                + layer.attention.out_proj.bias
            after = [token + look for token, look in zip(tokens, seen)]
            tokens = [token + linear(layer.ff[1], F.relu(linear(layer.ff[0], normalised(layer.norm[1], one))))
                      for token, one in zip(after, after)]
        tokens = torch.stack([normalised(net.norm, token) for token in tokens])
        state, entity = tokens[0], tokens[1:]
        active = entity[p['active'][b]] * float(p['has_active'][b])         # nothing on the field: zeros
        against = entity[p['foe_active'][b]] * float(p['has_foe_active'][b])
        if p['struggle'][b]:                                                # out of moves: every move action is Struggle
            own = [net.move_own(net.struggle.weight[0])] * SLOTS
        else:
            own = [normalised(net.move_own, linear(net.move_to, moves[p['active'][b]][slot])) * float(p['has_active'][b])
                   for slot in range(SLOTS)]
        here = []
        for action in range(N_ACTIONS):
            if action < SWITCH:                     # a move, as it is, as a Mega move or as a Z move: the same move
                who, what = active, own[action % SLOTS]
            else:                                   # a switch: who comes in; the one that goes out (zeros at the lead)
                who, what = entity[action - SWITCH], active
            scored = F.relu(linear(net.score_in, state, who, what, against, net.kinds.weight[net.marks[action]]))
            here.append((float(linear(net.policy, scored)), float(linear(net.q, scored))))
        logits.append([number for number, _ in here]), qs.append([number for _, number in here])
        values.append(math.tanh(float(linear(net.value, state))))
    logits = np.where(np.asarray(mask), np.array(logits, dtype=np.float64), LOGIT_OFF)
    return logits, np.array(values), np.array(qs)


@unittest.skipUnless(TORCH, 'torch is not installed')
class SwitchTests(unittest.TestCase):
    """The decision points of three random battles on preset teams (``tests.test_rl_structured._points``)."""

    @classmethod
    def setUpClass(cls):
        from ai.neural.encode import Encoder
        cls.encoder = Encoder()
        cls.points = _points('presets')

    def test_the_words_the_switches_take_and_what_a_checkpoint_says(self):
        import torch
        from ai.neural.model import Net, build
        from ai.neural.structured import ENTITIES, MOVES, SCORERS, StructuredNet
        self.assertEqual((MOVES, ENTITIES, SCORERS), (('pooled', 'ordered'), ('full', 'summary'), ('structured', 'flat')))
        for unknown in (dict(moves='set'), dict(entity='none'), dict(scorer='wide')):
            with self.assertRaises(ValueError):
                StructuredNet.from_encoder(self.encoder, width=32, layers=1, **unknown)
        x, ids, mask = _batch(self.encoder, self.points[:5])
        for moves in MOVES:
            for entity in ENTITIES:
                for scorer in SCORERS:
                    for flags in (True, False):
                        torch.manual_seed(1)
                        net = StructuredNet.from_encoder(self.encoder, width=32, layers=1, flags=flags, moves=moves,
                                                         entity=entity, scorer=scorer).eval()
                        want = dict(DEFAULT, moves=moves, entity=entity, scorer=scorer, flags=flags)
                        self.assertEqual({key: net.config[key] for key in DEFAULT}, want)
                        again = build(net.config).eval()                  # made again from what it says of itself
                        again.load_state_dict(net.state_dict())
                        self.assertEqual(again.config, net.config)
                        for a, b in zip(net(x, ids, mask), again(x, ids, mask)):
                            np.testing.assert_array_equal(a.detach().numpy(), b.detach().numpy())
        # a checkpoint made before the switches existed says none of them: it is the default network
        torch.manual_seed(1)
        net = StructuredNet.from_encoder(self.encoder, width=32, layers=1)
        old = {key: value for key, value in net.config.items() if key not in ('moves', 'entity', 'scorer')}
        self.assertEqual(sorted(old), ['arch', 'dim', 'emb', 'flags', 'heads', 'layers', 'move_width', 'n_ids', 'sizes', 'width'])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'old.pt')
            torch.save(dict(config=old, state=net.state_dict(), meta={'note': 'made before the switches'}), path)
            loaded, meta = Net.load(path)
            self.assertEqual((meta, type(loaded)), ({'note': 'made before the switches'}, StructuredNet))
            self.assertEqual({key: loaded.config[key] for key in DEFAULT}, DEFAULT)
            for a, b in zip(loaded(x, ids, mask), net(x, ids, mask)):
                np.testing.assert_allclose(a.detach().numpy(), b.detach().numpy(), rtol=1e-5, atol=1e-6)
            again = os.path.join(folder, 'again.pt')                       # saved again, it says the switches
            loaded.save(again, {'note': 'saved again'})
            self.assertEqual((Net.load(again)[0].config, Net.load(again)[1]), (net.config, {'note': 'saved again'}))

    def test_with_every_switch_at_its_default_it_is_the_network_it_was(self):
        # The network of master 7129cf4: what it is made of, what seed 0 draws for its layers, and -- against
        # ``_reference`` -- what it computes on the decision points of a random battle.  This one passes on master
        # as well: it holds the default, which the switches must not touch.
        import torch
        from ai.neural.model import EMBEDDINGS
        from ai.neural.structured import StructuredNet
        torch.manual_seed(0)
        net = StructuredNet.from_encoder(self.encoder).eval()
        self.assertEqual(net.parameters_count(), 1884339)
        self.assertEqual(sum(p.numel() for name, p in net.named_parameters() if name.split('.')[0] not in EMBEDDINGS), OWN)
        state = net.state_dict()
        self.assertEqual(len(state), 68)
        self.assertEqual([name for name in state if 'sight' in name or 'flat' in name], [])
        self.assertEqual([tuple(state[name].shape) for name in ('mon_in.weight', 'move_set.weight', 'score_in.weight',
                                                                'policy.weight', 'q.weight', 'value.weight')],
                         [(288, 350), (192,), (384, 784), (1, 384), (1, 384), (1, 192)])
        for name, drawn in DRAWN.items():
            got = getattr(net, name).weight.detach().numpy().flatten()[:3]
            np.testing.assert_allclose(got, drawn, rtol=1e-5, atol=1e-7, err_msg=name)
        x, ids, mask = _batch(self.encoder, self.points[:40])
        with torch.no_grad():
            got = net(x, ids, mask)
        worst = [float(np.abs(a.detach().numpy() - b).max()) for a, b in zip(got, _reference(net, x, ids, mask))]
        print('\nthe default against the reference on %d decision points: logits %.2e, value %.2e, q %.2e' % (
            len(x), worst[0], worst[1], worst[2]))
        self.assertLess(worst[0], 1e-4)
        self.assertLess(worst[1], 1e-5)
        self.assertLess(worst[2], 1e-4)

    def test_ordered_moves_depend_on_their_slots(self):
        import torch
        from torch.nn import functional as F
        from ai.neural.structured import StructuredNet, parts
        torch.manual_seed(0)
        base = StructuredNet.from_encoder(self.encoder, width=64, layers=2)
        torch.manual_seed(0)
        ordered = StructuredNet.from_encoder(self.encoder, width=64, layers=2, moves='ordered').eval()
        self.assertEqual((ordered.move_set.normalized_shape[0], base.move_set.normalized_shape[0]), (4 * 96, 2 * 96))
        self.assertEqual(ordered.mon_in.in_features - base.mon_in.in_features, 2 * 96)
        full = (StructuredNet.from_encoder(self.encoder, moves='ordered').parameters_count(),
                StructuredNet.from_encoder(self.encoder).parameters_count())
        self.assertEqual(full, (1940019, 1884339))                          # +55,680: +2.95 %
        # the set of a Pokemon is its four slots where they sit, in the order of the slots
        x, ids, mask = _batch(self.encoder, self.points[:40])
        seen = []
        hook = ordered.move_set.register_forward_pre_hook(lambda module, args: seen.append(args[0]))
        with torch.no_grad():
            ordered(x, ids, mask)
            move = ordered.move_out(F.relu(ordered.move_in(torch.cat([parts(x, ids, mask)['move_x'], ordered.move(parts(x, ids, mask)['moves'])], dim=-1))))
        hook.remove()
        self.assertTrue(torch.equal(seen[0], move.flatten(2)))
        self.assertFalse(torch.equal(seen[0][:, :, :96], seen[0][:, :, 96:192]))      # the first slot is not the second
        # nothing else changed its shape
        def shapes(net):
            return {name: tuple(value.shape) for name, value in net.state_dict().items()}

        other = ('move_set.weight', 'move_set.bias', 'mon_in.weight')
        self.assertEqual(sorted(shapes(ordered)), sorted(shapes(base)))
        self.assertEqual({k: v for k, v in shapes(ordered).items() if k not in other},
                         {k: v for k, v in shapes(base).items() if k not in other})

    def test_under_summary_a_pokemon_sees_the_global_token_only(self):
        import torch
        from torch.nn import functional as F
        from ai.neural.structured import AT, MON, PLACES, StructuredNet, _Layer
        torch.manual_seed(0)
        base = StructuredNet.from_encoder(self.encoder, width=64, layers=2)
        torch.manual_seed(0)
        summary = StructuredNet.from_encoder(self.encoder, width=64, layers=2, entity='summary').eval()
        # the parameters of the default and the numbers seed 0 draws for them: a mask and nothing else
        self.assertEqual(summary.parameters_count(), base.parameters_count())
        self.assertEqual(sorted(summary.state_dict()), sorted(base.state_dict()))
        for name, value in base.state_dict().items():
            self.assertTrue(torch.equal(summary.state_dict()[name], value), name)
        self.assertFalse(hasattr(base, 'sight'))
        sight = summary.sight
        self.assertEqual((tuple(sight.shape), sight.dtype), ((2 * PLACES + 1, 2 * PLACES + 1), torch.float32))
        self.assertEqual(float(sight[0].abs().max()), 0.0)                 # the global token sees every token
        self.assertEqual(float(sight[1:, 0].abs().max()), 0.0)             # a Pokemon sees the global token ...
        self.assertTrue(torch.isinf(sight[1:, 1:]).all())                  # ... and no other Pokemon
        # the layer under the mask is the attention by its definition, in training and in play
        torch.manual_seed(3)
        layer, tokens = _Layer(192, 4), torch.randn(3, 2 * PLACES + 1, 192)
        asked = layer.norm[0](tokens)
        asked, key, value = torch.chunk(asked @ layer.attention.in_proj_weight.T + layer.attention.in_proj_bias, 3, dim=-1)
        asked, key, value = [piece.reshape(3, 2 * PLACES + 1, 4, 48).transpose(1, 2) for piece in (asked, key, value)]
        weights = ((asked @ key.transpose(-1, -2) / math.sqrt(48)) + sight).softmax(-1)
        seen = (weights @ value).transpose(1, 2).reshape(3, 2 * PLACES + 1, 192) @ layer.attention.out_proj.weight.T \
            + layer.attention.out_proj.bias
        after = tokens + seen
        want = after + layer.ff[1](F.relu(layer.ff[0](layer.norm[1](after))))
        worst = []
        for training in (True, False):
            layer.train(training)
            with torch.no_grad():
                worst.append(float((layer(tokens, sight) - want).abs().max()))
        print('\none layer under the mask against the attention by its definition: %s' % worst)
        self.assertLess(max(worst), 1e-5)
        # in one layer the global token comes out the same under both wirings; the Pokemon do not
        layer.train(True)
        with torch.no_grad():
            whole, star = layer(tokens), layer(tokens, sight)
        self.assertLess(float((whole[:, 0] - star[:, 0]).abs().max()), 1e-6)
        self.assertGreater(float((whole[:, 1:] - star[:, 1:]).abs().max()), 1e-2)
        # through a network of one layer: what is told of a Pokemon on the bench reaches the global token and that
        # Pokemon; under ``summary`` no other Pokemon, in the default every one
        x, ids, mask = _batch(self.encoder, self.points)
        keep = np.array([look['state']['my_team']['pivot'] != 1 for look, _ in self.points])
        x, ids, mask = x[keep], ids[keep], mask[keep]
        told = x.copy()
        told[:, MON + AT['hp']] *= 0.5
        rows = np.arange(len(x))[(told != x).any(axis=1)]
        self.assertGreater(len(rows), 100)
        others = [1 + place for place in range(2 * PLACES) if place != 1]
        for name, options in (('summary', dict(entity='summary')), ('full', {})):
            torch.manual_seed(0)
            one = StructuredNet.from_encoder(self.encoder, width=64, layers=1, **options).eval()
            seen = []
            hook = one.norm.register_forward_hook(lambda module, args, out: seen.append(out))
            with torch.no_grad():
                one(x[rows], ids[rows], mask[rows])
                one(told[rows], ids[rows], mask[rows])
            hook.remove()
            before, after = seen
            print('%s, one layer, the HP of the Pokemon at the place 1 halved on %d decision points: the global token moves '
                  '%.4f, that Pokemon %.4f, the other eleven %.2e' % (
                      name, len(rows), float((after[:, 0] - before[:, 0]).abs().max()),
                      float((after[:, 2] - before[:, 2]).abs().max()), float((after[:, others] - before[:, others]).abs().max())))
            self.assertGreater(float((after[:, 0] - before[:, 0]).abs().max()), 1e-4)
            self.assertGreater(float((after[:, 2] - before[:, 2]).abs().max()), 1e-2)
            if options:
                self.assertEqual(float((after[:, others] - before[:, others]).abs().max()), 0.0)
            else:
                self.assertGreater(float((after[:, others] - before[:, others]).abs().max()), 1e-4)

    def test_the_flat_scorer_reads_the_state_alone(self):
        import torch
        from torch.nn import functional as F
        from ai.neural.structured import StructuredNet, flat_width, scorer_size
        for width in (32, 64, 128, 192):
            base = StructuredNet.from_encoder(self.encoder, width=width)
            flat = StructuredNet.from_encoder(self.encoder, width=width, scorer='flat').eval()
            scorer = sum(p.numel() for module in (base.score_in, base.policy, base.q) for p in module.parameters())
            part = sum(p.numel() for module in (flat.flat_in, flat.policy, flat.q) for p in module.parameters())
            self.assertEqual((scorer, flat.flat_in.out_features), (scorer_size(width, 16), flat_width(width, 16)))
            self.assertLess(abs(part - scorer), scorer // 100, width)      # as many parameters, within one per cent
        self.assertEqual(flat_width(192, 16), 1320)
        base = StructuredNet.from_encoder(self.encoder)
        flat = StructuredNet.from_encoder(self.encoder, scorer='flat').eval()
        # 1,865,181 against 1,884,339: the scorer is 106 the richer, and what only described an action is gone
        self.assertEqual((base.parameters_count(), flat.parameters_count() - base.parameters_count()), (1884339, -19158))
        gone = {name + '.' + key for name, module in (('kinds', base.kinds), ('struggle', base.struggle),
                                                       ('move_to', base.move_to), ('move_own', base.move_own),
                                                       ('score_in', base.score_in)) for key in module.state_dict()}
        self.assertEqual(len(gone), 8)
        self.assertEqual(set(flat.state_dict()), (set(base.state_dict()) - gone) | {'flat_in.weight', 'flat_in.bias'})
        self.assertFalse(hasattr(flat, 'marks'))
        self.assertEqual([tuple(flat.state_dict()[name].shape) for name in ('flat_in.weight', 'policy.weight', 'q.weight')],
                         [(1320, 192), (18, 1320), (18, 1320)])
        # the eighteen actions come from the state the value reads, through one hidden layer: nothing else is asked
        x, ids, mask = _batch(self.encoder, self.points[:60])
        seen = {}
        hooks = [getattr(flat, name).register_forward_pre_hook(
            lambda module, args, name=name: seen.setdefault(name, args[0])) for name in ('value', 'flat_in', 'policy', 'q')]
        with torch.no_grad():
            logits, value, q = flat(x, ids, mask)
        for hook in hooks:
            hook.remove()
        self.assertTrue(torch.equal(seen['value'], seen['flat_in']))
        self.assertTrue(torch.equal(seen['policy'], seen['q']))
        with torch.no_grad():
            hidden = F.relu(flat.flat_in(seen['value']))
            from_logits, from_q = flat.policy(hidden).detach().numpy(), flat.q(hidden).detach().numpy()
        got = logits.detach().numpy()
        np.testing.assert_array_equal(got[mask], from_logits[mask])
        self.assertTrue((got[~mask] <= -1e8).all())                         # illegal: out of the race
        np.testing.assert_array_equal(q.detach().numpy(), from_q)
        # untrained, it is undecided, as the default is
        print('\nuntrained flat on %d decision points: max |logit| of a legal action %.3f, max |q| %.3f, max |value| %.3f' % (
            len(x), float(np.abs(got[mask]).max()), float(np.abs(from_q).max()), float(np.abs(value.detach().numpy()).max())))
        self.assertLess(float(np.abs(got[mask]).max()), 4.0)
        self.assertLess(float(np.abs(from_q).max()), 4.0)
        self.assertLess(float(np.abs(value.detach().numpy()).max()), 0.95)

    def test_what_each_switch_takes_out_of_the_renaming_equivalence(self):
        from ai.neural.structured import StructuredNet
        import torch
        worst = {}
        for name, options in SWITCHES.items():
            torch.manual_seed(0)
            net = StructuredNet.from_encoder(self.encoder, width=64, layers=2, **options).eval()
            worst[name] = dict((kind, (max(far), sum(1 for d in far if d > MOVED), len(far)))
                               for kind, far in _distances(net, self.encoder, self.points, seed=11).items())
            print('\n%s, untrained: ' % name + '; '.join('%s: %d of %d renamings move it, farthest %.4f' % (
                kind, count, len_, far) for kind, (far, count, len_) in worst[name].items()))
        for name in ('structured', 'summary'):                              # the default, and ``summary``: all of it kept
            self.assertLess(max(far for far, _, _ in worst[name].values()), CLOSE, name)
        lost = dict(ordered=RENAMEINGS[2:], flat=(RENAMEINGS[0],) + RENAMEINGS[2:4] + (RENAMEINGS[5],))
        for name in ('ordered', 'flat'):
            for kind, (far, count, len_) in worst[name].items():
                if kind in lost[name]:      # more than eight renamings in ten move it, and some by more than 0.05
                    self.assertGreater(count / len_, 0.8, '%s under %s' % (name, kind))
                    self.assertGreater(far, 0.05, '%s under %s' % (name, kind))
                else:                       # the others do not touch what it kept
                    self.assertLess(far, CLOSE, '%s under %s' % (name, kind))

    def test_every_parameter_of_every_variant_is_used(self):
        import torch
        from ai.neural.structured import StructuredNet
        x, ids, mask = _batch(self.encoder, self.points[:24])
        for name, options in SWITCHES.items():
            torch.manual_seed(0)
            net = StructuredNet.from_encoder(self.encoder, width=32, layers=1, **options)
            logits, value, q = net(x, ids, mask)
            (logits.sum() + value.sum() + q.sum()).backward()
            unused = sorted(piece[0] for piece in net.named_parameters()
                            if piece[1].grad is None or not torch.isfinite(piece[1].grad).all())
            self.assertEqual(unused, [], name)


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
        quietly; the path of the checkpoint."""
        import ai.neural.train
        out = os.path.join(self.folder.name, name + '.pt')
        argv = ['ai/neural/train.py', '--data', self.data, '--arch', 'structured', '--width', '32', '--layers', '1',
                '--epochs', str(epochs), '--batch', '32', '--val', '0.25', '--threads', '1', '--out', out,
                '--teachers', 'SmartPlayer', '--device', 'cpu'] + list(extra)
        with mock.patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()):
            ai.neural.train.main()
        return out

    def test_each_variant_trains_from_the_command_line_and_plays(self):
        import torch
        from ai.neural.model import Net
        from ai.neural.structured import StructuredNet
        for name, words in WORDS.items():
            out = self._train(name, *words)
            net, meta = Net.load(out)                           # Net.load gives the structured one back
            self.assertIs(type(net), StructuredNet)
            want = dict(DEFAULT, **SWITCHES[name])
            self.assertEqual({key: net.config[key] for key in DEFAULT}, want, name)
            self.assertEqual([meta['args'][key] for key in ('structured_moves', 'structured_entity', 'structured_scorer',
                                                            'structured_flags')],
                             [want['moves'], want['entity'], want['scorer'], 'known' if want['flags'] else 'filled'], name)
            seen = meta['validation']                           # the checkpoint keeps the epoch with the best validation loss
            self.assertTrue(np.isfinite([seen[key] for key in ('loss', 'policy', 'q', 'value', 'value_mse')]).all(), name)
            history = torch.load(out + '.last', weights_only=False)['meta']['history']       # every epoch: the last one's meta
            first, last = history[0]['train'], history[-1]['train']
            print('\n%s: %d parameters, epoch %d kept; train loss (total, policy, q, value) of epoch 1 %s, of epoch %d %s' % (
                name, net.parameters_count(), meta['epoch'], [round(v, 4) for v in first], len(history), [round(v, 4) for v in last]))
            self.assertEqual(len(history), 4)
            self.assertTrue(all(last[i] < first[i] for i in (1, 2, 3)), (name, first, last))     # all three learn
            record = play_quietly(('RandomPlayer', 'net:' + out, 77, 3, 2, None))
            self.assertIn(record['outcome'], REPLAYABLE, (name, record['error']))
            self.assertEqual((record['illegal'], record['calls'][1] > 0), (0, True), name)

    def test_a_training_state_belongs_to_its_switches(self):
        # What ``tests.test_rl_structured.TrainingTests`` asks of the default's training state, asked of a variant's;
        # and a state made with other switches, or with the default's, is refused.
        import torch

        def same(left, right):
            if torch.is_tensor(left):
                return torch.equal(left, right)
            if isinstance(left, np.ndarray):
                return np.array_equal(left, right)
            if isinstance(left, dict):
                return set(left) == set(right) and all(same(left[key], right[key]) for key in left)
            if isinstance(left, (tuple, list)):
                return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
            return left == right

        full = self._train('summary-whole', *WORDS['summary'], epochs=3)
        cut = self._train('summary-cut', *WORDS['summary'], '--stop-after', '1', epochs=3)
        self.assertFalse(os.path.exists(cut + '.last'))
        with self.assertRaises(ValueError):                    # the state of ``summary`` is not resumed as another network
            self._train('summary-cut', *WORDS['ordered'], '--resume-training', cut + '.training', epochs=3)
        with self.assertRaises(ValueError):                    # nor as the default
            self._train('summary-cut', '--resume-training', cut + '.training', epochs=3)
        with open(cut + '.progress.json') as stream:           # the refusals wrote nothing: the state is where the cut left it
            self.assertEqual(json.load(stream)['phase'], 'paused')
        self._train('summary-cut', *WORDS['summary'], '--resume-training', cut + '.training', epochs=3)
        a, b = torch.load(full + '.training', weights_only=False), torch.load(cut + '.training', weights_only=False)
        for field in ('state', 'optimizer', 'scheduler', 'epoch', 'best', 'history'):
            self.assertTrue(same(a[field], b[field]), field)
        self.assertTrue(same(a['best_model']['state'], b['best_model']['state']))
        self.assertTrue(same(torch.load(full + '.last')['state'], torch.load(cut + '.last')['state']))


if __name__ == '__main__':
    unittest.main()
