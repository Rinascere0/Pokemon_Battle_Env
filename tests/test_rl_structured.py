"""Tests of the structured policy (``ai/neural/structured``).

Run from the repository root::

    python -m unittest tests.test_rl_structured -v

They need torch; without it they are skipped.

The policy is built to see one position under every renaming of the places of a team and of the
slots of a set of moves (``ai/neural.permutation``).  At the decision points of random battles --
on presets, with every Pokemon out of moves, and on a team that puts the other side to sleep and
switches out inside the turn -- the policy, the q and the value of a renamed observation, brought
back under the old names, must be the original's within the rounding of float32.  The kind of a
decision read off the features must be the one the environment asked for.  The network must play
wherever the plain one plays, train with ``ai/neural/train.py --arch structured``, and resume as it
does.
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

import numpy as np                                          # noqa: E402

from ai.neural import DECIDED, TIMEOUT                          # noqa: E402
from ai.neural.record import play_quietly, replay_labels       # noqa: E402
from main.player import RandomPlayer                        # noqa: E402
from ai.arena import SyncGame                         # noqa: E402

TORCH = importlib.util.find_spec('torch') is not None
PRESETS = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)
SMART = 2                                   # simulation samples of a strategy AI in the tests: few, to be quick
REPLAYABLE = (DECIDED, TIMEOUT)
BATTLES = 3                                 # battles of random actions of each kind
LEAD, TURN, REPLACE, FORCED = range(4)
CLOSE = 1e-4                                # what two float32 computations of one position may differ (seen: 1e-6)

# a team that puts the other side to sleep (Spore) and switches out inside the turn (U-turn)
SLEEPY = '\n\n'.join('%s @ %s\nAbility: %s\nEVs: 252 HP\nAdamant Nature\n%s' % (who, item, ability, '\n'.join('- ' + m for m in moves))
                     for who, item, ability, moves in (
                         ('Gyarados', 'Leftovers', 'Intimidate', ['U-turn', 'Waterfall', 'Crunch', 'Ice Fang']),
                         ('Jirachi', 'Leftovers', 'Serene Grace', ['U-turn', 'Iron Head', 'Body Slam', 'Fire Punch']),
                         ('Heatran', 'Leftovers', 'Flash Fire', ['Flamethrower', 'Earth Power', 'Stealth Rock', 'Protect']),
                         ('Amoonguss', 'Black Sludge', 'Regenerator', ['Spore', 'Giga Drain', 'Clear Smog', 'Synthesis']),
                         ('Breloom', 'Focus Sash', 'Technician', ['Spore', 'Mach Punch', 'Bullet Seed', 'Swords Dance']),
                         ('Dragonite', 'Leftovers', 'Multiscale', ['Dragon Claw', 'Roost', 'Stone Edge', 'Earthquake'])))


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
    return [(seats[0], seats[1], rng.randrange(1 << 30), rng.choice((1, 2, 3, 37, 50)), rng.choice((1, 2, 3, 37, 50)),
             samples) for _ in range(n)]


def _points(kind, battles=BATTLES):
    """The decision points of ``battles`` random battles: ``[(look, code)]``, ``look`` as
    ``tests.test_rl_permutation._Battle`` makes one and ``code`` the kind the environment asked for.

    ``kind`` is ``'presets'`` (battles on preset teams), ``'no moves'`` (every Pokemon begins out of moves, so
    it can only Struggle) or ``'sleepy'`` (the team ``SLEEPY`` on both sides).
    """
    from ai.neural import BattleEnv, EnvPlayer
    from ai.neural.env import IN_TURN
    from ai.neural.record import KIND_CODE
    from lib.read_team import read_team_by_id
    from tests.battle_steps import requests
    from tests.test_rl_permutation import _Battle

    def team(rng):
        out = read_team_by_id(rng.choice(PRESETS), rng=random.Random(0))
        if kind == 'no moves':
            for pkm in out:
                pkm.pp = [0] * len(pkm.pp)
        return out

    rng = random.Random({'presets': 11, 'no moves': 17, 'sleepy': 3}[kind])
    env, battle, out = BattleEnv([EnvPlayer(), EnvPlayer()]), None, []
    for game in range(battles):
        teams = (SLEEPY, SLEEPY) if kind == 'sleepy' else (team(rng), team(rng))
        if battle is None:
            battle = _Battle(env, rng)
        battle.start(teams, seed=game)
        for _ in requests(env):
            forced, asked = [], env.kind               # before the step: nothing is asked once the battle ended
            looks = battle.play_on(forced)
            out += [(look, KIND_CODE[IN_TURN if look['in_turn'] else asked]) for look, _ in
                    forced + [(item, None) for item in looks]]
    return out


def _policy(logits, mask):
    out = np.zeros(len(logits))
    out[mask] = np.exp(logits[mask] - logits[mask].max())
    return out / out.sum()


def _under_renaming(net, encoder, points, seed=0, rows=1024):
    """Every renaming of ``tests.test_rl_permutation._renamings`` at every decision point, in batches: how far
    the logits, the q and the value of the renamed observation are from the original's once brought back under
    the old names, and how far the policy is (total variation).  A dictionary of the maxima and of the counts."""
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
    logits, values, qs = [], [], []
    size = rows // 7 * 7                                   # a batch never cuts a decision point
    with torch.no_grad():
        for start in range(0, len(xs), size):
            a, value, q = net(np.concatenate(xs[start:start + size]), np.concatenate(numbers[start:start + size]),
                              np.concatenate(masks[start:start + size]))
            logits.append(a.numpy()), values.append(value.numpy()), qs.append(q.numpy())
    logits, values, qs = np.concatenate(logits), np.concatenate(values), np.concatenate(qs)
    worst = dict(logits=0.0, q=0.0, value=0.0, tv=0.0, renamings=0, nothing=0, points=len(notes))
    for i, (pivot, out_of_moves, mask, renamings) in enumerate(notes):
        base = 7 * i
        mine = _policy(logits[base], mask)
        for j, relabel in enumerate(renamings):
            worst['nothing' if relabel.identity else 'renamings'] += 1
            back = restore(logits[base + 1 + j], relabel, pivot, out_of_moves)
            worst['logits'] = max(worst['logits'], float(np.abs(back - logits[base]).max()))
            worst['q'] = max(worst['q'], float(np.abs(restore(qs[base + 1 + j], relabel, pivot, out_of_moves) - qs[base]).max()))
            worst['value'] = max(worst['value'], abs(float(values[base + 1 + j] - values[base])))
            worst['tv'] = max(worst['tv'], 0.5 * float(np.abs(_policy(back, mask) - mine).sum()))
    return worst


@unittest.skipUnless(TORCH, 'torch is not installed')
class NetTests(unittest.TestCase):

    def _net(self, **kwargs):
        from ai.neural.encode import Encoder
        from ai.neural.structured import StructuredNet
        encoder = Encoder()
        return encoder, StructuredNet.from_encoder(encoder, **kwargs)

    def _inputs(self, encoder, n, seed):
        rng = np.random.RandomState(seed)
        x = rng.randn(n, encoder.dim).astype(np.float32)
        ids = rng.randint(0, 140, size=(n, encoder.n_ids)).astype(np.int64)    # small enough for every table
        mask = rng.rand(n, 18) > 0.5
        mask[:, 0] = True                                                      # never empty
        return x, ids, mask

    def test_what_it_gives_for_a_batch(self):
        from ai.neural.model import LOGIT_OFF
        from ai.neural.structured import StructuredNet
        encoder, net = self._net()
        x, ids, mask = self._inputs(encoder, 5, 0)
        net.eval()
        logits, value, q = net(x, ids, mask)
        numbers = logits.detach().numpy()
        self.assertEqual((tuple(numbers.shape), tuple(value.shape), tuple(q.shape)), ((5, 18), (5,), (5, 18)))
        self.assertTrue((numbers[~mask] <= LOGIT_OFF + 1.0).all())              # illegal: out of the race
        self.assertTrue(np.isfinite(q.detach().numpy()).all())
        best = int(np.argmax(numbers[0]))
        self.assertTrue(mask[0, best])
        self.assertEqual(net.choose(x[0], ids[0], mask[0]), best)               # temperature 0: the best
        for seed in range(20):                                                  # temperature 1: any legal one
            self.assertTrue(mask[2, net.choose(x[2], ids[2], mask[2], 1.0, random.Random(seed))])
        count = net.parameters_count()
        self.assertTrue(1000000 < count < 3000000, count)                      # the plan's range for a first size
        print('\nparameters of the first size: %d' % count)
        with self.assertRaises(ValueError):                                     # the width must split into the heads
            StructuredNet.from_encoder(encoder, width=30, layers=1, heads=4)
        with self.assertRaises(ValueError):
            StructuredNet(encoder.dim - 1, encoder.n_ids, net.config['sizes'])
        without = StructuredNet.from_encoder(encoder, width=64, layers=1, flags=False)
        self.assertFalse(without.config['flags'])
        self.assertLess(without.parameters_count(), StructuredNet.from_encoder(encoder, width=64, layers=1).parameters_count())

    @quiet
    def test_an_untrained_one_starts_out_undecided(self):
        # What the heads give on real positions before any training (``tests.test_rl_model`` asks it of ``Net``).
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
        print('\nuntrained on %d positions: max |logit| of a legal action %.3f, max |value| %.3f, max |q| %.3f' % (
            len(data), float(np.abs(logits.numpy()[batch['mask']]).max()), float(np.abs(value).max()),
            float(np.abs(q.numpy()).max())))

    def test_saved_and_loaded_again_and_its_tables_grow(self):
        from ai.neural.model import EMBEDDINGS, Net, build
        encoder, net = self._net(width=32, layers=1)
        x, ids, mask = self._inputs(encoder, 3, 1)
        net.eval()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'net.pt')
            net.save(path, {'note': 'a test'})
            again, meta = type(net).load(path)
            self.assertEqual(meta, {'note': 'a test'})
            self.assertFalse(again.training)                                        # loaded to play
            # ``Net.load`` gives the structured one back for its checkpoint, and ``build`` makes it again
            by_net, _ = Net.load(path)
            self.assertIs(type(by_net), type(net))
            self.assertEqual((by_net.config['arch'], by_net.config['width'], by_net.config['layers']),
                             ('structured', 32, 1))
            self.assertEqual(build(by_net.config).config, by_net.config)
            self.assertEqual(len(by_net.state_dict()), len(net.state_dict()))
            for a, b in zip(net(x, ids, mask), again(x, ids, mask)):
                np.testing.assert_allclose(a.detach().numpy(), b.detach().numpy(), rtol=1e-5, atol=1e-6)
            for a, b in zip(by_net(x, ids, mask), net(x, ids, mask)):
                np.testing.assert_allclose(a.detach().numpy(), b.detach().numpy(), rtol=1e-5, atol=1e-6)
            # saved when the tables were shorter: grown to longer ones, the new rows zero, the outputs the same
            longer = [size + 2 for size in net.config['sizes']]
            grown, _ = Net.load(path, sizes=longer)
            self.assertEqual(grown.config['sizes'], longer)
            for table, had, now in zip(EMBEDDINGS, net.config['sizes'], longer):
                rows = getattr(grown, table).weight.detach()
                self.assertEqual((rows.shape[0], float(rows[had:].abs().sum())), (now, 0.0))
                np.testing.assert_array_equal(rows[:had].numpy(), getattr(net, table).weight.detach().numpy())
            for a, b in zip(grown(x, ids, mask), net(x, ids, mask)):
                np.testing.assert_allclose(a.detach().numpy(), b.detach().numpy(), rtol=1e-5, atol=1e-6)


@unittest.skipUnless(TORCH, 'torch is not installed')
class RenamingTests(unittest.TestCase):
    """The decision points of three kinds of random battles, looked at under every renaming."""

    @classmethod
    def setUpClass(cls):
        from ai.neural.encode import Encoder
        cls.encoder = Encoder()
        cls.points = dict((kind, _points(kind)) for kind in ('presets', 'no moves', 'sleepy'))

    def test_the_kind_of_decision_is_read_off_the_features(self):
        from ai.neural.structured import KINDS, kinds
        seen = dict((kind, [0, 0, 0, 0]) for kind in self.points)
        for name, points in self.points.items():
            for look, code in points:
                x, ids = self.encoder.encode(look['state'], look['memory'])
                read = int(kinds(x[None], look['mask'][None])[0])
                self.assertEqual(read, code, '%s, round %d: asked for %s, read %s' % (
                    name, look['state']['round'], KINDS[code], KINDS[read]))
                seen[name][code] += 1
        print('\ndecision points by kind (lead, turn, replace, forced): ' + ', '.join(
            '%s %s' % (name, counts) for name, counts in seen.items()))
        self.assertGreater(seen['presets'][LEAD], 0)
        self.assertGreater(seen['presets'][TURN], 100)
        self.assertGreater(seen['presets'][REPLACE], 0)
        self.assertGreater(seen['sleepy'][FORCED], 5)
        self.assertGreater(seen['no moves'][TURN], 100)

    def test_what_a_pokemon_is_given_and_what_is_flagged_as_known(self):
        from ai.neural import encode
        from ai.neural.structured import (AT, FIELD_AT, FLAGS, KINDS, MEM_AT, PLAIN, SLOT_FEATS, TOLD, parts)
        self.assertEqual((PLAIN, SLOT_FEATS, FLAGS), (90, 11, 30))
        look, _ = next(point for point in self.points['presets'] if point[1] == TURN)     # a turn: two actives
        x, ids = self.encoder.encode(look['state'], look['memory'])
        whole = parts(x[None], ids[None], look['mask'][None])
        shapes = dict(mon=(1, 12, PLAIN), known=(1, 12, FLAGS), summary=(1, 12, 2), role=(1, 12, 4), species=(1, 12),
                      ability=(1, 12), item=(1, 12), moves=(1, 12, 4), move_x=(1, 12, 4, SLOT_FEATS), field=(1, 51),
                      memory=(1, 24), last_move=(1, 2), kind_x=(1, 4))
        for name, shape in shapes.items():
            self.assertEqual(tuple(whole[name].shape), shape, name)
        numbers = ids[:84].reshape(12, 7)                                    # the numbers of the encoder, by Pokemon
        for name, column in (('species', 0), ('ability', 1), ('item', 2), ('moves', slice(3, 7))):
            np.testing.assert_array_equal(whole[name][0].numpy(), numbers[:, column])
        np.testing.assert_array_equal(whole['last_move'][0].numpy(), ids[84:86])
        self.assertEqual((FIELD_AT, MEM_AT), (1632, 1683))
        np.testing.assert_array_equal(whole['field'][0].numpy(), x[FIELD_AT:MEM_AT])
        np.testing.assert_array_equal(whole['memory'][0].numpy(), x[MEM_AT:])
        # where the actives are: the ones on the field, and only they have the role of an active
        on = whole['role'][0].numpy()[:, [0, 2]].sum(axis=1) > 0.5
        self.assertEqual(int(on[whole['active'][0]]), 1)
        self.assertEqual(int(on[whole['foe_active'][0]]), 1)
        self.assertEqual(int(on.sum()), 2)
        # the known flags, on battles in which both sides fall asleep
        table = np.zeros((2, 2, 2), dtype=int)                # side (own, foe) x asleep x turns of the status told
        for look, _ in self.points['sleepy']:
            x, ids = self.encoder.encode(look['state'], look['memory'])
            whole = parts(x[None], ids[None], look['mask'][None])
            known = whole['known'][0].numpy()
            np.testing.assert_array_equal(known[:6], np.ones((6, FLAGS)))
            np.testing.assert_array_equal(known[6:, 2:], np.tile(TOLD, (6, 1)))
            self.assertEqual((known[:6, 0].min(), known[6:, 0].max(), known[6:, 1].max()), (1.0, 0.0, 1.0))
            for side in (0, 1):
                for place in range(6):
                    asleep = whole['mon'][0, side * 6 + place, AT['status'] + 2].item() > 0.5
                    table[side, int(asleep), int(known[side * 6 + place, 1] > 0.5)] += 1
        print('\nPokemon at the decision points of the sleepy battles (rows own, foe; columns awake, asleep; cells turns '
              'not told, told):\n%s' % table)
        print('statuses of which a foe is told the count: %s' % [name for name, told in zip(encode.VSTATUS, TOLD) if told])
        self.assertGreater(table[0, 1, 1], 0)                 # own and asleep: told how long it sleeps
        self.assertGreater(table[1, 1, 0], 0)                 # the other side's, asleep: not told
        self.assertEqual(table[0, 1, 0] + table[1, 1, 1] + table[:, 0, 0].sum(), 0)
        self.assertEqual([name for name, told in zip(encode.VSTATUS, TOLD) if told],
                         ['taunt', 'encore', 'disable', 'yawn', 'embargo', 'healblock', 'magnetrise', 'telekinesis'])
        self.assertEqual(set(name for name, told in zip(encode.VSTATUS, TOLD) if told), set(encode.COUNTED))
        self.assertEqual(len(KINDS), 4)

    def test_it_sees_one_position_under_every_renaming(self):
        import torch
        from ai.neural.structured import StructuredNet
        for flags in (True, False):
            torch.manual_seed(0)
            net = StructuredNet.from_encoder(self.encoder, width=64, layers=2, flags=flags).eval()
            for name, points in self.points.items():
                worst = _under_renaming(net, self.encoder, points, seed=11)
                print('\nflags %s, %s: %d decision points, %d renamings (%d with nothing to rename): logits %.2e, '
                      'q %.2e, value %.2e, policy %.2e' % (flags, name, worst['points'], worst['renamings'],
                                                           worst['nothing'], worst['logits'], worst['q'], worst['value'],
                                                           worst['tv']))
                self.assertGreater(worst['renamings'], 100)
                self.assertLess(worst['logits'], CLOSE)
                self.assertLess(worst['q'], CLOSE)
                self.assertLess(worst['value'], CLOSE)
                self.assertLess(worst['tv'], CLOSE / 10)


@unittest.skipUnless(TORCH, 'torch is not installed')
class PlayerTests(unittest.TestCase):

    def setUp(self):
        import torch
        from ai.neural.encode import Encoder
        from ai.neural.structured import StructuredNet
        self.folder = tempfile.TemporaryDirectory()
        self.checkpoint = os.path.join(self.folder.name, 'untrained.pt')
        torch.manual_seed(0)                                  # the same untrained network every time
        StructuredNet.from_encoder(Encoder(), width=64, layers=1).save(self.checkpoint, {'note': 'untrained'})

    def tearDown(self):
        self.folder.cleanup()

    def test_it_plays_through_the_environment_and_every_action_is_legal(self):
        # An untrained structured policy asked for every decision: the games end, nothing illegal, what it did is
        # legal by the mask a Player makes of its own observation, and the games replay.
        from ai.neural.encode import mask_from_state
        from ai.neural.env import IN_TURN
        records = [play_quietly(job) for job in _jobs(('net:' + self.checkpoint, 'RandomPlayer'), 4, 21)]
        asked = [0, 0, 0, 0]
        for record in records:
            self.assertIn(record['outcome'], REPLAYABLE, record['error'])
            self.assertEqual(record['illegal'], 0)
            self.assertEqual(record['sides'][0], 'net:' + self.checkpoint)
            self.assertGreater(record['calls'][0], 0)
            for kind, action, options, value in record['labels'][0]:
                self.assertEqual((options, value), (None, None))     # it does not tell what it thought
                asked[kind] += 1

            def legal(env, pid, kind, label):
                self.assertTrue(mask_from_state(env.state(pid), kind == IN_TURN)[label[1]],
                                'its action %d at round %d' % (label[1], env.round))

            env = replay_labels(record, legal)
            self.assertEqual((env.winner, env.outcome, env.round),
                             (record['winner'], record['outcome'], record['rounds']))
        print('\ndecisions of the network in four games by kind (lead, turn, replace, forced): %s' % asked)
        self.assertGreater(asked[LEAD], 0)
        self.assertGreater(asked[TURN], 10)
        again = play_quietly(_jobs(('net:' + self.checkpoint, 'RandomPlayer'), 1, 21)[0])   # the first, once more
        self.assertEqual((again['winner'], again['outcome'], again['trace']),
                         (records[0]['winner'], records[0]['outcome'], records[0]['trace']))

    @quiet
    def test_it_plays_in_the_arena_and_the_arena_finds_it(self):
        from ai.neural.player import NetPlayer
        from ai.neural.structured import StructuredNet
        from ai.arena import load_player
        player = NetPlayer(self.checkpoint, temperature=0.8, seed=3)
        random.seed(4)
        game = SyncGame([player, RandomPlayer()])
        reason = game.run()
        self.assertIn(reason, ('ok', 'timeout'), reason)
        self.assertEqual((game.aborted_by, game.crashed_pid), (None, None))
        self.assertGreater(player.calls, 5)
        self.assertGreater(player.think, 0.0)
        saved = os.environ.get(NetPlayer.MODEL_VARIABLE)
        os.environ[NetPlayer.MODEL_VARIABLE] = self.checkpoint
        try:
            found = load_player('ai.neural.player:NetPlayer', 1)
        finally:
            if saved is None:
                del os.environ[NetPlayer.MODEL_VARIABLE]
            else:
                os.environ[NetPlayer.MODEL_VARIABLE] = saved
        self.assertIsInstance(found, NetPlayer)
        self.assertIsInstance(found.net, StructuredNet)


@unittest.skipUnless(TORCH, 'torch is not installed')
class TrainingTests(unittest.TestCase):

    def test_recorded_games_train_it_and_the_checkpoint_loads(self):
        # The games are played and the training is run quietly by themselves; what is printed here is its own.
        import ai.neural.train
        from ai.neural.decisions import Decisions
        from ai.neural.encode import Encoder
        from ai.neural.model import Net
        from ai.neural.structured import StructuredNet
        from ai.neural.record import load_records
        from ai.league import save_result
        kept = [r for r in (play_quietly(job) for job in _jobs(('SmartPlayer', 'RandomPlayer'), 4, 5, SMART))
                if r['outcome'] in REPLAYABLE]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'games.jsonl')
            with open(path, 'w', encoding='utf-8') as handle:
                for index, record in enumerate(kept):
                    save_result(handle, index, record)
            data = Decisions.from_records(load_records(path))
            self.assertTrue((~np.isnan(data.q)).any())         # the strategy AI scored its turns
            out = os.path.join(folder, 'net.pt')
            argv, sys.argv = sys.argv, [
                'ai/neural/train.py', '--data', path, '--arch', 'structured', '--width', '32', '--layers', '1',
                '--epochs', '6', '--batch', '32', '--val', '0.25', '--threads', '1', '--out', out, '--teachers',
                'SmartPlayer', '--device', 'cpu']
            try:
                ai.neural.train.main()
            finally:
                sys.argv = argv
            net, meta = Net.load(out)                           # Net.load gives the structured one back
            self.assertIsInstance(net, StructuredNet)
            self.assertEqual((net.config['arch'], net.config['width'], net.config['layers']), ('structured', 32, 1))
            self.assertEqual((net.config['dim'], net.config['n_ids']), (Encoder().dim, Encoder().n_ids))
            seen = meta['validation']                           # the losses are numbers, never NaN
            self.assertTrue(np.isfinite([seen[name] for name in ('loss', 'policy', 'q', 'value', 'value_mse')]).all())
            self.assertEqual(meta['train_games'] + meta['val_games'], len(kept))
            self.assertEqual(meta['val_games'], 1)
            self.assertTrue(0 < meta['decisions'] < len(data))
            self.assertTrue(1 <= meta['epoch'] <= 6)
            first, last = meta['history'][0]['train'], meta['history'][-1]['train']
            self.assertTrue(all(last[i] < first[i] for i in (1, 2, 3)), (first, last))   # all three learn
            print('\ntrain loss of epoch 1 %s, of epoch %d %s; validation of the epoch kept: policy %.4f, takes the action '
                  'that was taken %.1f%%' % ([round(v, 4) for v in first], len(meta['history']), [round(v, 4) for v in last],
                                             seen['policy'], 100 * seen['hit']))
            self.assertTrue(os.path.exists(out + '.last'))
            self.assertTrue(os.path.exists(out + '.training'))
            # the trained one still sees one position under renaming, and plays
            worst = _under_renaming(net.eval(), Encoder(), _points('presets', 1), seed=5)
            print('the trained one under renaming: %s' % worst)
            self.assertLess(worst['logits'], CLOSE)
            self.assertLess(worst['q'], CLOSE)
            self.assertLess(worst['value'], CLOSE)
            record = play_quietly(('RandomPlayer', 'net:' + out, 77, 3, 2, None))
            self.assertIn(record['outcome'], REPLAYABLE, record['error'])
            self.assertEqual(record['illegal'], 0)

    def test_a_training_cut_short_goes_on_where_it_was(self):
        # What ``tests.test_rl_training_state`` asks of the plain network, asked of the structured one.
        import json
        import torch
        from ai.neural import train
        from ai.neural.record import play_quietly
        from ai.league import save_result
        records = [play_quietly(('RandomPlayer', 'RandomPlayer', seed, 1, 2, None)) for seed in (11, 22, 33, 44)]

        def run(folder, name, *extra):
            data = os.path.join(folder, 'data.jsonl')
            if not os.path.exists(data):
                with open(data, 'w') as stream:
                    for index, record in enumerate(records):
                        save_result(stream, index, record)
            out = os.path.join(folder, name)
            argv = ['train', '--data', data, '--out', out, '--epochs', '3', '--arch', 'structured', '--width', '32',
                    '--layers', '1', '--threads', '1', '--batch', '32', '--val', '.25', '--device', 'cpu'] + list(extra)
            with mock.patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()):
                train.main()
            return out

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

        with tempfile.TemporaryDirectory() as folder:
            full = run(folder, 'full')
            cut = run(folder, 'cut', '--stop-after', '1')
            self.assertFalse(os.path.exists(cut + '.last'))
            run(folder, 'cut', '--resume-training', cut + '.training')
            a, b = torch.load(full + '.training', weights_only=False), torch.load(cut + '.training', weights_only=False)
            for field in ('state', 'optimizer', 'scheduler', 'epoch', 'best', 'history'):
                self.assertTrue(same(a[field], b[field]), field)
            for field in ('local', 'torch', 'cuda'):
                self.assertTrue(same(a['rng'][field], b['rng'][field]), field)
            self.assertTrue(same(a['best_model']['state'], b['best_model']['state']))
            os.unlink(cut + '.last')
            run(folder, 'cut', '--resume-training', cut + '.training')      # a finished checkpoint only republishes
            self.assertTrue(same(torch.load(full + '.last')['state'], torch.load(cut + '.last')['state']))
            with open(cut + '.progress.json') as stream:
                self.assertEqual(json.load(stream)['phase'], 'complete')


if __name__ == '__main__':
    unittest.main()
