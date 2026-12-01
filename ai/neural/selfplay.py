"""Self-play reinforcement learning, the command line of plan B (``docs/plans/DNN_AI_PLAN.md`` 7).

    python ai/neural/selfplay.py --run first --init ai/models/some.pt --rounds 20 --workers 4

Every round plays a batch of battles, teaches the network PPO on their
trajectories (``ai.neural.rollout``, ``ai.neural.ppo``) and saves the weights:

    ai/models/<run>/latest.pt       the current policy; the next round starts from it
    ai/models/<run>/net_<n>.pt      a snapshot every ``--snap-every`` rounds
    ai/models/<run>/log.txt         one line per round

The opponent of a game is drawn from the pool of ``--pool`` (a comma list of
``kind:weight``, weights add up to 100 or less):

* ``mirror`` the current policy itself: the game has two learned seats and both
  trajectories teach;
* ``snap``   a snapshot of an earlier round, drawn among those there are;
* ``alpha``  the built-in ``AlphaPlayer``: cheap games that pull the policy back
  if self-play drifts away from what wins.

An invocation of ``--rounds`` plays that many rounds and leaves; the next one
with a ``latest.pt`` in the run directory continues where this stopped,
snapshots and all.  ``SmartPlayer`` and ``GeniusPlayer`` are not in the pool on
purpose (they decide a hundred times slower); they are opponents of the arena,
not of the training loop.

Both teams of a battle are presets of one tier, in the rounds and in the
evaluation.
"""
import argparse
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

import numpy as np
import torch

from ai.neural.encode import Encoder
from ai.neural.model import Net, device_of
from ai.neural import ppo
from ai.neural import rollout
from lib.read_team import pool_of_one_tier


# --------------------------------------------------------------------- the pool and the jobs

def read_pool(text):
    """``'mirror:70,snap:20,alpha:10'`` into ``[('mirror', 70), ...]``, weights as given."""
    pool = []
    for part in text.split(','):
        kind, _, weight = part.strip().partition(':')
        pool.append((kind or 'mirror', int(weight) if weight else 1))
    known = ('mirror', 'snap', 'alpha')
    for kind, _ in pool:
        if kind not in known:
            raise ValueError('a pool entry is one of %s with a weight, not %r' % (', '.join(known), kind))
    return pool


def draw_opponent(pool, snaps, rng):
    """One draw of the pool: ``(kind, path)``, the path of a snapshot or ``None``.

    A ``snap`` without snapshots falls back to the mirror.
    """
    total = sum(weight for _, weight in pool) or 1
    pick = rng.uniform(0, total)
    for kind, weight in pool:
        if pick < weight:
            if kind == 'snap':
                return ('snap', rng.choice(snaps)) if snaps else ('mirror', None)
            return (kind, None)
        pick -= weight
    return ('mirror', None)


def play_several(jobs, workers, timeout=300):
    """Join batches; terminate the pool on a deadline or an unexpected worker error.

    Rollout jobs are dictionaries, unlike arena jobs. Never turn a failed
    rollout into an arena result: fail the round and retain its last checkpoint.
    """
    if workers <= 1:
        parts = [rollout.play_games(job) for job in jobs]
    else:
        import multiprocessing
        context = multiprocessing.get_context('spawn')
        with context.Pool(workers) as pool:
            try:
                parts = pool.map_async(rollout.play_games, jobs).get(timeout=timeout)
            except multiprocessing.TimeoutError:
                if not pool._result_handler.is_alive():
                    pool._cache.clear()
                raise RuntimeError('self-play sampling timed out after %ss; checkpoint retained' % timeout)
    return {'trajectories': [t for part in parts for t in part['trajectories']],
            'games': [g for part in parts for g in part['games']]}


def snapshots(directory):
    """The snapshot files of the run, oldest first."""
    names = [name for name in os.listdir(directory) if name.startswith('net_') and name.endswith('.pt')]
    return [os.path.join(directory, name) for name in sorted(names, key=lambda n: int(n[4:-3]))]


def join(trajectories):
    """The trajectories of a round as flat arrays for ``ppo.update``."""
    names = trajectories[0].keys()
    return dict((name, np.concatenate([t[name] for t in trajectories])) for name in names)


# --------------------------------------------------------------------- the round loop

def run(args):
    """Round after round: play, update, save; an interrupted run goes on where it stopped."""
    from ai.arena import usable_team_ids
    directory = os.path.join(ROOT, 'ai', 'models', args.run)
    if not os.path.isdir(directory):
        os.makedirs(directory)
    current = os.path.join(directory, 'latest.pt')
    device = device_of(args.device)
    pool = read_pool(args.pool)
    if os.path.exists(current):
        net, meta = Net.load(current, device=device)
        args.start = meta.get('round', 0)
        print('continuing run %s from round %d' % (args.run, args.start))
    elif args.init:
        net, _ = Net.load(args.init, device=device)
        args.start = 0
        print('started from %s' % args.init)
    else:
        net = Net.from_tables(Encoder()).to(device)
        args.start = 0
        print('started from a fresh network')
    optimizer = torch.optim.AdamW(net.parameters(), lr=args.lr)
    rng = random.Random(args.seed * 7919 + 13)
    teams = choose_teams(usable_team_ids(), args.teams, random.Random(args.seed))
    if not os.path.exists(current):                # the seats of the games read the policy from here:
        net.save(current, meta={'kind': 'selfplay', 'run': args.run, 'round': args.start})

    for number in range(args.start + 1, args.start + args.rounds + 1):
        started = time.time()
        batch = round_batch(current, number, pool, snapshots(directory), teams, args, rng)
        statistics = None
        if batch['trajectories']:
            joined = join(batch['trajectories'])
            set_lr(optimizer, lr_of(args, number))
            statistics = ppo.update(net, joined, optimizer,
                                    epochs=args.epochs, batch_size=args.batch, clip=args.clip,
                                    entropy_coef=entropy_of(args, number), rng=np.random.RandomState(number))
            net.save(current, meta={'kind': 'selfplay', 'run': args.run, 'round': number,
                                    'decisions': len(joined['action']), 'device': device})
        if number % args.snap_every == 0:
            net.save(os.path.join(directory, 'net_%d.pt' % number), meta={'round': number})
        evaluated = []
        if args.eval_every and number % args.eval_every == 0 and os.path.exists(current):
            evaluated = evaluate(current, directory, teams, args, rng)
        log(directory, round_line(number, batch, statistics, evaluated, time.time() - started))


def round_batch(current, number, pool, snaps, teams, args, rng):
    """The games of one round: opponents drawn from the pool, seeds and teams paired."""
    jobs = []
    seeds = args.seed * 100000 + number * 1000
    for index in range(args.batches):
        kind, path = draw_opponent(pool, snaps, rng)
        seats, learn = (('net', current), ('net', path or current)), (True, True)
        if kind == 'snap':
            seats, learn = (('net', current), ('net', path)), (True, False)
        elif kind == 'alpha':
            seats, learn = (('net', current), ('alpha', None)), (True, False)
        jobs.append({'seats': seats, 'learn': learn, 'games': args.games_per_batch,
                     'teams': teams, 'seed': seeds + index * args.games_per_batch,
                     'temperature': args.temperature, 'max_rounds': args.max_rounds,
                     'gamma': args.gamma, 'lam': args.lam})
    return play_several(jobs, args.workers, getattr(args, 'sample_timeout', 300))


def choose_teams(usable, count, rng):
    """The team ids of the run: all of them, or ``--teams`` drawn at random."""
    if count and count < len(usable):
        return sorted(rng.sample(usable, count))
    return list(usable)


def set_lr(optimizer, value):
    """The learning rate of every group of the optimizer."""
    for group in optimizer.param_groups:
        group['lr'] = value


# --------------------------------------------------------------------- schedules

def lr_of(args, number):
    """The learning rate of a round: cosine from ``--lr`` down to a tenth of it."""
    start = getattr(args, 'schedule_start', None)
    rounds = getattr(args, 'schedule_rounds', None)
    progress = (number - (args.start if start is None else start) - 1) / float(max((args.rounds if rounds is None else rounds) - 1, 1))
    progress = min(1.0, max(0.0, progress))
    return args.lr * (0.1 + 0.9 * 0.5 * (1.0 + np.cos(np.pi * progress)))


def entropy_of(args, number):
    """The entropy coefficient of a round: linear from ``--ent`` down to ``--ent-min``."""
    start = getattr(args, 'schedule_start', None)
    rounds = getattr(args, 'schedule_rounds', None)
    progress = (number - (args.start if start is None else start) - 1) / float(max((args.rounds if rounds is None else rounds) - 1, 1))
    progress = min(1.0, max(0.0, progress))
    return args.ent + (args.ent_min - args.ent) * progress


# --------------------------------------------------------------------- evaluation

def win_credit(game):
    """The score of one evaluated game: 1 a win, 0.5 an honest tie, 0 a loss or a crash.

    A crash is a game the net broke out of, not a tie: it counts nothing.  The keys
    are the ones ``ai.arena.play_one`` returns (``winner``, ``reason``).
    """
    if game['winner'] == 0:
        return 1.0
    if game['winner'] is None and not game['reason'].startswith(('crash', 'setup', 'aborted')):
        return 0.5
    return 0.0


def evaluate(current, directory, teams, args, rng):
    """The current policy against ``RandomPlayer`` and ``AlphaPlayer``, few games each.

    The arena's workers read the model from ``POKE_RL_MODEL``; the variable is
    set around the run, the games are paired over the sides of the teams.
    """
    temporary = os.path.join(directory, 'eval.pt')
    net, _ = Net.load(current)
    net.save(temporary, meta={'round': args.start})
    old = os.environ.get('POKE_RL_MODEL')
    os.environ['POKE_RL_MODEL'] = temporary
    try:
        from ai.arena import play_one
        spec = 'ai.neural.player:NetPlayer'
        jobs = []
        for foe in ('RandomPlayer', 'AlphaPlayer'):
            for index in range(args.eval_games):
                a, b = rng.sample(pool_of_one_tier(rng, teams), 2)     # both of one tier
                for first, second in ((a, b), (b, a)):     # one team pair and one seed, from both sides
                    jobs.append((spec, foe, args.seed * 100000 + index, first, second, None))
        if args.workers <= 1:
            results = [play_one(job) for job in jobs]
        else:
            from ai.league import run_jobs
            results = run_jobs(jobs, min(args.workers, 4), timeout=getattr(args, 'sample_timeout', 300))
    finally:
        if old is None:
            del os.environ['POKE_RL_MODEL']
        else:
            os.environ['POKE_RL_MODEL'] = old
    rates = []
    half = len(results) // 2
    for name, part in (('random', results[:half]), ('alpha', results[half:])):
        wins = sum(win_credit(game) for game in part)
        rates.append('%s %.0f%%' % (name, 100.0 * wins / len(part)))
    os.remove(temporary)
    return rates


# --------------------------------------------------------------------- the log lines

def round_line(number, batch, statistics, evaluated, seconds):
    """One line on a round: what was played, what the update did, how the games went."""
    text = 'round %3d  %s  %.0fs' % (number, rollout.count_games(batch['games']), seconds)
    text += '  %d decisions' % sum(len(t['action']) for t in batch['trajectories'])
    if statistics:
        text += ('  policy %.4f  value %.4f  entropy %.3f  kl %.4f  clipped %.1f%%'
                 % (statistics['policy'], statistics['value'], statistics['entropy'],
                    statistics['kl'], 100.0 * statistics['clipped']))
    if evaluated:
        text += '  vs ' + '  vs '.join(evaluated)
    return text


def log(directory, line):
    """A line to the terminal and to the run's log file."""
    print(line, flush=True)
    with open(os.path.join(directory, 'log.txt'), 'a') as handle:
        handle.write(line + '\n')


# --------------------------------------------------------------------- the command line

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--run', required=True, help='the name of the run, under ai/models/')
    parser.add_argument('--init', help='a checkpoint to start the weights from (a run with a '
                          'latest.pt continues there instead)')
    parser.add_argument('--rounds', type=int, default=10, help='rounds to play in this invocation')
    parser.add_argument('--batches', type=int, default=4, help='game batches per round, one to a worker')
    parser.add_argument('--games-per-batch', type=int, default=8, help='games in one batch')
    parser.add_argument('--workers', type=int, default=4, help='worker processes (1: in this process)')
    parser.add_argument('--pool', default='mirror:70,snap:20,alpha:10', help='opponents of a game')
    parser.add_argument('--teams', type=int, default=0, help='team ids to draw from (0: all usable)')
    parser.add_argument('--seed', type=int, default=0, help='the seed of the teams, the games and the draws')
    parser.add_argument('--temperature', type=float, default=1.0, help='the softmax temperature of the nets')
    parser.add_argument('--max-rounds', type=int, default=150, help='the turn cap of a training game')
    parser.add_argument('--lr', type=float, default=3e-4, help='the learning rate, cosine down to a tenth')
    parser.add_argument('--epochs', type=int, default=3, help='epochs over the round per update')
    parser.add_argument('--batch', type=int, default=1024, help='the minibatch size')
    parser.add_argument('--clip', type=float, default=0.2, help='the PPO clip')
    parser.add_argument('--gamma', type=float, default=0.995, help='the discount')
    parser.add_argument('--lam', type=float, default=0.95, help='the GAE decay')
    parser.add_argument('--ent', type=float, default=0.01, help='the entropy bonus, annealed to --ent-min')
    parser.add_argument('--ent-min', type=float, default=0.003, help='where the entropy bonus ends')
    parser.add_argument('--snap-every', type=int, default=2, help='snapshot every this many rounds')
    parser.add_argument('--eval-every', type=int, default=4, help='evaluate every this many rounds (0: never)')
    parser.add_argument('--eval-games', type=int, default=20, help='games per opponent of an evaluation')
    parser.add_argument('--sample-timeout', type=float, default=300, help='sampling deadline in seconds')
    parser.add_argument('--schedule-start', type=int, default=None, help='original starting round of schedules')
    parser.add_argument('--schedule-rounds', type=int, default=None, help='original schedule length when running a shorter segment')
    parser.add_argument('--device', default='auto', help="'cpu' or 'cuda'")
    args = parser.parse_args()
    args.games_per_batch = max(1, args.games_per_batch // 2 * 2)   # pairs: every game is played from both sides
    args.start = 0
    run(args)


if __name__ == '__main__':
    main()
