"""Train a neural player on recorded games: imitation of the players that played them.

From the repository root, with games recorded by ``ai/neural/collect.py``::

    python ai/neural/train.py --data ai/games/genius.jsonl --epochs 30 --out ai/models/genius.pt

For every decision of the players named with ``--teachers`` it learns three
things at once: the action they took (the policy), how they rated every
candidate (q, when they are a strategy AI that tells), and how the game went
(the value).  The games are split by game and a share of them is held out
(``--val``): what is printed every epoch is measured on those, so it tells how
well the network does on battles it has not seen.  ``--games N`` trains on the
first N of the recorded games only, by their number: run it with a growing N on
one file to see what more games buy.

The checkpoint plays as ``ai.neural.player:NetPlayer`` in ``ai/arena.py``
and ``ai/league.py`` (name it in the environment variable ``POKE_RL_MODEL``).

``--arch structured`` trains the structured policy (``ai/neural/structured``) instead of the plain
network on the same data and with the same losses: ``--width``, ``--layers`` and ``--heads`` are its
size.  ``--structured-moves``, ``--structured-entity``, ``--structured-scorer`` and ``--structured-flags``
take one of its ideas out, for an ablation; they are part of what a resumed training must agree on.
``--structured-experts`` puts a mixture of small experts on its scorer (``--structured-routing`` weighs them),
``--structured-scorer-width`` makes the scorer wider.

``--warm-start <checkpoint>`` continues a training of the structured policy from the weights of a
checkpoint, in the network the command line asks for: with experts or a wider scorer than the
checkpoint, what the two have in common is copied and the rest begins as ``ai/neural/structured.py``
says, so that the network answers what the checkpoint answered -- looked at on a fixed batch
before the first step, and the training does not start if it does not.  The optimizer and the
schedule are new (as with ``--resume``, which keeps the checkpoint's network as it was).  With
experts their correction is weighed ``--alpha-start`` at the first step, rising linearly to 1 over
``--alpha-epochs`` epochs.

``--cache-dir <folder>`` keeps on disk what replaying the games costs: a store of the decisions of the
whole file, read through the page cache and shared by every training of that file, whatever its seed and
its split.  A training maps the store instead of holding a copy of the arrays, so the trainings of a file
hold the data once between them (``ai/neural/training_state``).  The games themselves are read as Python
objects while the decisions are found -- 20 GB for the 204,700 games of a big file -- and are let go of
before the first epoch, with or without ``--cache-dir``.
"""
import argparse
import contextlib
import math
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))     # ai/neural/ sits two directories deep
# The repository root goes first and this directory goes: run by its path, a script gets its
# own directory first, and no module of ai/ may stand in for what the engine imports.
sys.path[:] = [ROOT] + [path for path in sys.path
                        if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(HERE)]

KIND_NAMES = {'lead': 'lead', 'turn': 'turn', 'replace': 'replace', 'switch': 'replace', 'replacement': 'replace',
              'forced': 'in_turn', 'in_turn': 'in_turn'}
KINDS = ('lead', 'turn', 'replace', 'forced')


def parse_kinds(text):
    """``'turn,lead'`` to the codes of those kinds of decision; ``'all'``: every kind."""
    from ai.neural.record import KIND_CODE
    if not text or text == 'all':
        return None
    return sorted(KIND_CODE[KIND_NAMES[name.strip()]] for name in text.split(',') if name.strip())


def build(records, index, encoder, teachers, kinds, name):
    """The decisions of the games ``records[index]`` (``ai.neural.decisions.Decisions``)."""
    from ai.neural.decisions import Decisions
    started = time.time()
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        part = Decisions.from_records([records[i] for i in index], encoder, teachers, kinds)
    if name:
        print('%s: %d games, %d decisions, made in %.0fs' % (name, len(index), len(part), time.time() - started))
    return part


def tensors(batch, device):
    import torch
    return dict((name, torch.from_numpy(value).to(device)) for name, value in batch.items())


def new_net(args, encoder):
    """A new network of the architecture asked for, for the observations ``encoder`` makes: the plain one
    (``--hidden``, ``--blocks``) or the structured one (``--width``, ``--layers``, ``--heads``, and its
    switches ``--structured-moves``, ``--structured-entity``, ``--structured-scorer``, ``--structured-flags``,
    ``--structured-experts``, ``--structured-routing``, ``--structured-scorer-width``)."""
    from ai.neural.model import Net
    if args.arch == 'mlp':
        return Net.from_tables(encoder, hidden=args.hidden, blocks=args.blocks)
    from ai.neural.structured import StructuredNet
    return StructuredNet.from_encoder(
        encoder, width=args.width, layers=args.layers, heads=args.heads, flags=args.structured_flags == 'known',
        moves=args.structured_moves, entity=args.structured_entity, scorer=args.structured_scorer,
        experts=args.structured_experts, routing=args.structured_routing, scorer_width=args.structured_scorer_width or None)


def has_experts(net):
    """Whether ``net`` is a structured policy with experts: what it prints of them and ``alpha`` are then its to keep."""
    return bool(len(getattr(net, 'experts', ())))


def alpha_at(step, per_epoch, start=0.1, epochs=3.0):
    """How much the experts' correction counts at optimizer step ``step`` (the first is 0): ``start`` at the
    first step, rising linearly to 1 over ``epochs`` epochs of ``per_epoch`` steps, 1 from then on."""
    if epochs <= 0:
        return 1.0
    return start + (1.0 - start) * min(1.0, step / (epochs * per_epoch))


def begins_as(net, blob, batch, tolerance=1e-5):
    """Whether ``net``, begun from the checkpoint ``blob`` (``StructuredNet.start_from``), answers what the
    checkpoint answers on ``batch`` (a batch as ``tensors`` makes it): the first step of a continued training
    must not begin anywhere else.  Both are read in double precision on the cpu, so that only the weights can
    differ; with experts their correction weighs nothing here.  ``{'logits', 'value', 'q'}``: the greatest
    difference over the batch; ``ValueError`` when one is above ``tolerance``."""
    import copy
    import torch
    from ai.neural.structured import StructuredNet
    base, mine = StructuredNet.load_blob(blob, 'cpu')[0], copy.deepcopy(net).cpu().eval()
    inputs = tuple(value.cpu() for value in batch)
    if has_experts(mine):
        mine.alpha.zero_()
    with torch.no_grad():
        want = [value.double() for value in base.double()(*inputs)]
        got = [value.double() for value in mine.double()(*inputs)]
    far = dict(zip(('logits', 'value', 'q'), [float((a - b).abs().max()) for a, b in zip(want, got)]))
    if max(far.values()) > tolerance:
        raise ValueError('the network does not begin as the checkpoint: on %d decisions they differ at most %s, more than '
                         '%g' % (len(inputs[0]), ', '.join('%s %.3g' % (name, value) for name, value in far.items()), tolerance))
    return far


def losses(net, batch, weights):
    """``(total, policy, q, value)``: what a batch costs the network."""
    import torch
    logits, value, q = net(batch['x'], batch['ids'], batch['mask'])
    policy = -(batch['pi'] * torch.log_softmax(logits, dim=-1)).sum(dim=-1).mean()
    known = batch['has_q']
    q_loss = ((q - batch['q']).pow(2) * known).sum() / known.sum().clamp(min=1)
    value_loss = (value - batch['z']).pow(2).mean()
    total = weights['pi'] * policy + weights['q'] * q_loss + weights['v'] * value_loss
    return total, policy, q_loss, value_loss


def measure(net, part, device, soft, tau, q_scale, size=4096, near=0.1):
    """How the network does on ``part``: its losses; how often it takes the action that was
    taken (on the whole and per kind of decision); on the turns a strategy AI scored, how far
    its action is from the best by that AI's scores ("regret", in those scores) and how often
    it is not among the candidates at all; how far its q is from the scores; how its value
    holds up against how the games went."""
    import numpy as np
    import torch
    sums, count = [0.0] * 4, 0
    hits, scored_hits, q_error, q_count, sq, decided, right = [0] * 4, 0, 0.0, 0, 0.0, 0, 0
    scored_n, listed, close, regret_sum, ties = 0, 0, 0, 0.0, 0
    experts = has_experts(net)          # with experts: what they did on these decisions as well, to explain and not to choose by
    weighed = np.zeros(len(net.experts)) if experts else None
    by_kind = [np.zeros(len(net.experts)) for _ in range(4)] if experts else None
    kinds_n, entropy, spread, shift, legal_n = [0] * 4, 0.0, 0.0, 0.0, 0
    with torch.no_grad():
        for start in range(0, len(part), size):
            batch = tensors(part.batch(slice(start, start + size), soft, tau, q_scale), device)
            out = net.explain(batch['x'], batch['ids'], batch['mask']) if experts else net(
                batch['x'], batch['ids'], batch['mask'])
            logits, value, q = out[:3]
            if experts:                # how much each expert counted; how much the experts differ and move the logits
                gate, delta = out[3], out[4]
                legal = batch['mask'] > 0.5
                weighed += gate.sum(dim=0).cpu().numpy()
                entropy += float(-(gate * torch.log(gate.clamp_min(1e-30))).sum())
                for code in range(4):
                    mine = batch['kind'] == code
                    by_kind[code] += gate[mine].sum(dim=0).cpu().numpy()
                    kinds_n[code] += int(mine.sum())
                spread += float(delta.std(dim=1)[legal].sum())
                shift += float((net.alpha * (gate[:, :, None] * delta).sum(dim=1)).abs()[legal].sum())
                legal_n += int(legal.sum())
            policy = -(batch['pi'] * torch.log_softmax(logits, dim=-1)).sum(dim=-1).mean()
            known = batch['has_q']
            squared = (q - batch['q']).pow(2) * known
            q_loss = squared.sum() / known.sum().clamp(min=1)
            value_loss = (value - batch['z']).pow(2).mean()
            for i, number in enumerate((policy + q_loss + value_loss, policy, q_loss, value_loss)):
                sums[i] += float(number) * len(value)
            count += len(value)
            pick = torch.argmax(logits, dim=-1).cpu().numpy()
            ok = (pick == batch['action'].cpu().numpy())
            kind = batch['kind'].cpu().numpy()
            scored = known.cpu().numpy().any(axis=1)
            for code in range(4):
                hits[code] += int(ok[kind == code].sum())
            scored_hits += int(ok[scored].sum())
            q_error += float(squared.sum())
            q_count += int(known.sum())
            z, v = batch['z'].cpu().numpy(), value.cpu().numpy()
            sq += float(((v - z) ** 2).sum())
            decided += int((z != 0).sum())
            right += int(((v > 0) == (z > 0))[z != 0].sum())
            # the scores the strategy AI gave, next to what the network would do
            raw = part.column('q', slice(start, start + size))
            rated = ~np.isnan(raw)
            some = rated.any(axis=1)
            ranked = np.sort(np.where(rated, raw, -np.inf), axis=1)
            taken = np.take_along_axis(raw, pick[:, None], axis=1)[:, 0]
            scored_n += int(some.sum())
            listed += int((some & ~np.isnan(taken)).sum())
            # off the candidate list: counted as the whole spread of the scores, at the least
            low = np.where(rated, raw, np.inf).min(axis=1)
            regret = np.where(some, np.where(np.isnan(taken), ranked[:, -1] - low, ranked[:, -1] - taken), 0.0)
            close += int((some & (regret <= near)).sum())
            regret_sum += float(regret.sum())
            two = ranked[:, -2] > -np.inf         # a second candidate, to be nearly tied with the best
            ties += int((ranked[two, -1] - ranked[two, -2] <= near).sum())
    found = {'loss': sums[0] / max(1, count), 'policy': sums[1] / max(1, count),
             'q': sums[2] / max(1, count), 'value': sums[3] / max(1, count),
             'hit': sum(hits) / max(1, count),
             'hit_kind': [hits[code] / max(1, len(part.which(code))) for code in range(4)],
             'hit_scored': scored_hits / max(1, scored_n), 'scored': scored_n,
             'listed': listed / max(1, scored_n), 'near': close / max(1, scored_n),
             'regret': regret_sum / max(1, scored_n), 'ties': ties / max(1, scored_n),
             'q_rmse': math.sqrt(q_error / max(1, q_count)), 'value_mse': sq / max(1, count),
             'value_right': right / max(1, decided)}
    if experts:
        found['experts'] = dict(
            usage=(weighed / max(1, count)).tolist(),                        # how much of every decision each expert was
            entropy=entropy / max(1, count),                                 # nats a decision is unsure of its expert
            by_kind=[(by_kind[code] / max(1, kinds_n[code])).tolist() for code in range(4)],
            spread=spread / max(1, legal_n),                                 # how far apart the experts' corrections are
            shift=shift / max(1, legal_n))                                   # how far they move a legal action's logit
    return found


def line(name, m):
    kinds = ' / '.join('%.0f%%' % (100 * hit) for hit in m['hit_kind'])
    line = ('  %-5s loss %.3f (policy %.3f, q %.3f, value %.3f) | takes the action that was taken: %.1f%% of all, '
            '%s by kind, %.1f%% of the %d scored turns | scored turns: its action is one of the candidates %.1f%%, '
            'within 0.1 of the best %.1f%% (mean regret %.2f; the AI itself had a near tie %.1f%%) | '
            'q rmse %.2f | value mse %.3f, sees the winner %.1f%%' % (
                name, m['loss'], m['policy'], m['q'], m['value'], 100 * m['hit'], kinds, 100 * m['hit_scored'],
                m['scored'], 100 * m['listed'], 100 * m['near'], m['regret'], 100 * m['ties'], m['q_rmse'],
                m['value_mse'], 100 * m['value_right']))
    if 'experts' in m:
        line += (' | experts counted %s (routing entropy %.2f nats); their corrections are %.2f apart and move a '
                 'legal logit by %.2f' % (' / '.join('%.0f%%' % (100 * share) for share in m['experts']['usage']),
                                          m['experts']['entropy'], m['experts']['spread'], m['experts']['shift']))
    return line


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data', nargs='+', required=True, help='recorded games (JSON lines, from ai/neural/collect.py)')
    ap.add_argument('--out', required=True, help='the checkpoint to write (the best epoch; the last in <out>.last)')
    ap.add_argument('--teachers', default=None,
                    help='learn only from the sides that played one of these specs (comma separated)')
    ap.add_argument('--kinds', default='all',
                    help='kinds of decision to learn from: lead, turn, replace, forced (comma separated)')
    ap.add_argument('--epochs', type=int, default=30)
    ap.add_argument('--batch', type=int, default=512)
    ap.add_argument('--lr', type=float, default=1e-3)
    ap.add_argument('--weight-decay', type=float, default=1e-4)
    ap.add_argument('--soft', type=float, default=0.5,
                    help='how much of the policy target is a draw by the candidate scores, not the action taken')
    ap.add_argument('--tau', type=float, default=0.1, help='sharpness of that draw, in candidate scores')
    ap.add_argument('--q-scale', type=float, default=3.0,
                    help='candidate scores and expected values are squashed to -1..1 with tanh(score / this)')
    ap.add_argument('--w-pi', type=float, default=1.0, help='weight of the policy loss')
    ap.add_argument('--w-q', type=float, default=0.5, help='weight of the q loss')
    ap.add_argument('--w-v', type=float, default=0.5, help='weight of the value loss')
    ap.add_argument('--hidden', type=int, default=512)
    ap.add_argument('--blocks', type=int, default=3)
    ap.add_argument('--arch', default='mlp', choices=('mlp', 'structured'),
                    help='the architecture trained: the network of ai/neural/model, or the structured policy of '
                         'ai/neural/structured (--width, --layers, --heads)')
    ap.add_argument('--width', type=int, default=192, help='structured: the width of its representations')
    ap.add_argument('--layers', type=int, default=3, help='structured: layers of attention over the Pokemon')
    ap.add_argument('--heads', type=int, default=4, help='structured: attention heads a layer')
    from ai.neural.structured import ENTITIES, MOVES, ROUTINGS, SCORERS   # the words the options of the structured policy take
    ap.add_argument('--structured-moves', default=MOVES[0], choices=MOVES,
                    help='structured: the four moves of a Pokemon pooled as a set (pooled) or concatenated in the '
                         'order of their slots (ordered)')
    ap.add_argument('--structured-entity', default=ENTITIES[0], choices=ENTITIES,
                    help='structured: every token attends to every token (full), or a Pokemon attends to the global '
                         'token only (summary)')
    ap.add_argument('--structured-scorer', default=SCORERS[0], choices=SCORERS,
                    help='structured: every action scored from the state and what it does (structured), or the '
                         'eighteen read from the state alone (flat)')
    ap.add_argument('--structured-flags', default='known', choices=('known', 'filled'),
                    help='structured: the known flags are inputs (known) or left out (filled)')
    ap.add_argument('--structured-experts', type=int, default=0,
                    help='structured: this many small experts correct the logits, each reading what the scorer made of '
                         'an action (0: none)')
    ap.add_argument('--structured-routing', default=ROUTINGS[0], choices=ROUTINGS,
                    help='structured: how much each expert counts in a decision -- by a router on the position (soft), '
                         'or the same for all (uniform)')
    ap.add_argument('--structured-scorer-width', type=int, default=0,
                    help='structured: the width of the scorer\'s hidden layer (0: twice --width)')
    ap.add_argument('--alpha-start', type=float, default=0.1,
                    help='with experts: how much their correction counts at the first step, rising linearly to 1')
    ap.add_argument('--alpha-epochs', type=float, default=3.0,
                    help='with experts: over how many epochs --alpha-start rises to 1 (0: 1 from the first step)')
    ap.add_argument('--val', type=float, default=0.1, help='share of the games held out')
    ap.add_argument('--games', type=int, default=0,
                    help='use only this many of the recorded games, the first by their number (0: all of them)')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--device', default='auto', help='auto, cpu or cuda')
    ap.add_argument('--threads', type=int, default=0, help='torch threads on the cpu (0: up to eight)')
    ap.add_argument('--resume', default='', help='weights-only warm start (new optimizer and schedule)')
    ap.add_argument('--warm-start', default='',
                    help='begin with the weights of this checkpoint of the structured policy, in the network the command '
                         'line asks for: with experts or a wider scorer than the checkpoint, what they share is copied and '
                         'the rest begins as ai/neural/structured.py says (new optimizer and schedule)')
    ap.add_argument('--resume-training', default='', help='complete epoch state from <out>.training')
    ap.add_argument('--cache-dir', default='',
                    help='keep the decisions of the games on disk in a replay store, read through the page cache and '
                         'shared by every training of that data; bound to data and source hashes')
    ap.add_argument('--stop-after', type=int, default=0, help='stop after this epoch without changing the total schedule')
    args = ap.parse_args()
    if sum(1 for option in (args.resume, args.resume_training, args.warm_start) if option) > 1:
        ap.error('--resume, --resume-training and --warm-start are mutually exclusive')
    if args.warm_start and args.arch != 'structured':
        ap.error('--warm-start begins a training of the structured policy (--arch structured)')
    if args.alpha_start < 0 or args.alpha_start > 1 or args.alpha_epochs < 0:
        ap.error('alpha-start must be in [0, 1] and alpha-epochs at least 0')
    if args.epochs < 1 or args.batch < 1 or not 0 <= args.val < 1:
        ap.error('epochs/batch must be positive and val must be in [0, 1)')
    args.kinds = parse_kinds(args.kinds)
    args.teachers = [spec.strip() for spec in args.teachers.split(',')] if args.teachers else None
    folder = os.path.dirname(os.path.abspath(args.out))
    if not os.path.isdir(folder):
        os.makedirs(folder)

    import torch
    from ai.neural.record import load_records
    from ai.neural.encode import MAPPING, Encoder
    from ai.neural.model import Net, device_of
    from ai.neural.model import build as build_net
    from ai.neural.training_state import (atomic_write, save_json, identity, store_key, cached_store,
                                          random_state, restore_random)

    recovery = torch.load(args.resume_training, map_location='cpu', weights_only=False) if args.resume_training else None
    binding = identity(args, ROOT)
    if recovery and recovery.get('format') == 1:
        binding['warm_start'] = recovery['identity'].get('warm_start')
    if recovery and (recovery.get('format') != 1 or recovery.get('identity') != binding):
        raise ValueError('Training state is incompatible with this data, source or configuration')
    started = time.time()

    def progress(phase, **extra):
        save_json(args.out + '.progress.json', dict(phase=phase, pid=os.getpid(), updated=time.time(),
                                                   elapsed=time.time() - started, **extra))

    progress('preprocessing')

    torch.set_num_threads(args.threads or min(8, os.cpu_count() or 1))
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    device = device_of(args.device)
    encoder = Encoder()

    def decisions():
        """``(train, val, held, games)``: the decisions of the recorded games, how many of them are held out
        (``--val``) and how many games there are.

        The games as Python objects -- 20 GB for the 204,700 games of a big file -- are not held while the training
        runs.  With ``--cache-dir`` they are let go of as soon as the count of them is known, before anything that
        lives as long as the training is made (a small object made in a slot the games leave among them keeps their
        memory from being given back: ``ai.neural.record.load_records``); the training that has to build the store
        reads them once more for that and lets them go of once it is built.  Without a cache they are let go of once
        the two parts are made."""
        def read():
            """The games that can be trained on: the first ``--games`` of them by their number, if that is given."""
            records = [r for r in load_records(*args.data) if r.get('outcome') in ('decided', 'timeout')]
            return records[:args.games] if args.games else records

        def under_of(records):
            """How many games were played under each version of the encoder's mapping."""
            under = {}
            for record in records:
                under[record.get('mapping', 0)] = under.get(record.get('mapping', 0), 0) + 1
            return under

        def said(games, under):
            print('%d games that can be replayed, from %s' % (games, ', '.join(args.data)))
            # a record older than the mapping says nothing of it (0): those seats read the counts as the truth made them
            print('The seats read the observation under encoder mapping %s; the features are made under %d' % (
                ', '.join('%d: %d games' % (version, under[version]) for version in sorted(under)), MAPPING))

        if args.cache_dir:
            # one store for the file, whatever the split: every training of the file reads the same pages of it, and
            # the games are replayed once for all of them, not once a seed (ai.neural.training_state.Store)
            read_games = read()
            games, under = len(read_games), under_of(read_games)
            del read_games                # nothing more is asked of them once the store is there: let go of before it is opened
            said(games, under)
            key = store_key(binding, games, args.teachers, args.kinds, encoder)
            order, held = rng.sample(range(games), games), int(round(games * args.val))
            kept = []

            def from_the_games(first, size):
                """A chunk of the store: the games are read again here, once, by the training that has to build it."""
                if not kept:
                    kept.append(read())
                return build(kept[0], range(first, first + size), encoder, args.teachers, args.kinds, '')

            whole, built = cached_store(args.cache_dir, key, games, from_the_games)
            train, val = whole.part(order[held:]), whole.part(order[:held]) if held else None
            print(train.summary())
        else:
            records = read()
            games, under = len(records), under_of(records)
            said(games, under)
            order, held = rng.sample(range(games), games), int(round(games * args.val))

            def part(indices, name):
                return build(records, indices, encoder, args.teachers, args.kinds, name)

            train = part(order[held:], 'training on')
            print(train.summary())
            val = part(order[:held], 'held out') if held else None
        return train, val, held, games

    train, val, held, games = decisions()
    preprocessing_seconds = time.time() - started
    if not len(train):
        raise ValueError('No training decisions')

    net = (build_net(recovery['config']) if recovery else Net.load(args.resume, device)[0] if args.resume else
           new_net(args, encoder)).to(device)
    begun = torch.load(args.warm_start, map_location='cpu') if args.warm_start else None
    if begun is not None:
        net.start_from(begun)
    net.train()
    print('%d parameters on %s' % (net.parameters_count(), device))
    if begun is not None:                          # looked at before the first step: a training that does not begin as its checkpoint does not start
        fixed = tensors(train.batch(list(range(min(len(train), 2048))), args.soft, args.tau, args.q_scale), device)
        far = begins_as(net, begun, (fixed['x'], fixed['ids'], fixed['mask']))
        print('warm start from %s: on %d decisions this network and the checkpoint differ at most %s' % (
            args.warm_start, len(fixed['x']), ', '.join('%s %.3g' % (name, value) for name, value in far.items())))
    weights = {'pi': args.w_pi, 'q': args.w_q, 'v': args.w_v}
    optimizer = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    per_epoch = max(1, (len(train) + args.batch - 1) // args.batch)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, args.epochs * per_epoch)
    meta = {'args': vars(args), 'train_games': games - held, 'val_games': held, 'decisions': len(train),
            'mapping': MAPPING}           # the mapping the features were made under (ai.neural.encode)
    best, history, best_model, first = None, [], None, 1
    if recovery:
        net.load_state_dict(recovery['state'])
        optimizer.load_state_dict(recovery['optimizer'])
        scheduler.load_state_dict(recovery['scheduler'])
        best, history, best_model = recovery['best'], recovery['history'], recovery['best_model']
        first = recovery['epoch'] + 1
        restore_random(recovery['rng'], rng)
        atomic_write(args.out, lambda stream: torch.save(best_model, stream))
        print('Resumed complete training state after epoch %d' % recovery['epoch'], flush=True)
    mixture = has_experts(net)
    for epoch in range(first, args.epochs + 1):
        epoch_started = time.time()
        last_progress = 0
        progress('training', epoch=epoch, epochs=args.epochs, batch=0, batches=per_epoch,
                 preprocessing_seconds=preprocessing_seconds)
        net.train()
        order = rng.sample(range(len(train)), len(train))
        running = [0.0] * 4
        for start in range(0, len(order), args.batch):
            batch = tensors(train.batch(order[start:start + args.batch], args.soft, args.tau, args.q_scale), device)
            if mixture:
                net.alpha.fill_(alpha_at((epoch - 1) * per_epoch + start // args.batch, per_epoch, args.alpha_start,
                                         args.alpha_epochs))
            numbers = losses(net, batch, weights)
            optimizer.zero_grad()
            numbers[0].backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            for i, number in enumerate(numbers):
                running[i] += float(number)
            if time.time() - last_progress >= 10:
                progress('training', epoch=epoch, epochs=args.epochs, batch=start // args.batch + 1,
                         batches=per_epoch, preprocessing_seconds=preprocessing_seconds)
                last_progress = time.time()
        net.eval()
        seen = [number / per_epoch for number in running]
        on_val = measure(net, val, device, args.soft, args.tau, args.q_scale) if val is not None else None
        print('epoch %2d  lr %.2e  train loss %.3f (policy %.3f, q %.3f, value %.3f)' % (
            epoch, scheduler.get_last_lr()[0], seen[0], seen[1], seen[2], seen[3]))
        if on_val:
            print(line('val', on_val))
        history.append({'epoch': epoch, 'train': seen, 'val': on_val})
        score = on_val['policy'] if on_val else seen[1]
        if best is None or score < best[0]:
            best = (score, epoch)
            meta.update({'epoch': epoch, 'validation': on_val, 'history': history})
            import copy
            best_model = copy.deepcopy(dict(config=net.config, state=net.state_dict(), meta=meta))
            atomic_write(args.out, lambda stream: torch.save(best_model, stream))
        checkpoint = dict(format=1, identity=binding, config=net.config, state=net.state_dict(),
                          optimizer=optimizer.state_dict(), scheduler=scheduler.state_dict(),
                          epoch=epoch, best=best, history=history, best_model=best_model, rng=random_state(rng))
        atomic_write(args.out + '.training', lambda stream: torch.save(checkpoint, stream))
        progress('epoch_complete', epoch=epoch, epochs=args.epochs, epoch_seconds=time.time() - epoch_started,
                 preprocessing_seconds=preprocessing_seconds)
        if args.stop_after and epoch >= args.stop_after and epoch < args.epochs:
            progress('paused', epoch=epoch, epochs=args.epochs)
            return
    on_val = history[-1]['val']
    last = dict(config=net.config, state=net.state_dict(),
                meta=dict(meta, epoch=args.epochs, validation=on_val, history=history))
    atomic_write(args.out + '.last', lambda stream: torch.save(last, stream))
    progress('complete', epoch=args.epochs, epochs=args.epochs, preprocessing_seconds=preprocessing_seconds)
    print('best epoch %d (validation policy loss %.3f): %s.  The last epoch: %s.last' % (
        best[1], best[0], args.out, args.out))


if __name__ == '__main__':
    main()
