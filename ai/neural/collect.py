"""Play battles through the training environment and record them for the neural players.

The games are saved as JSON lines, one per game (``ai.neural.record``): every
action with the seed and the teams, and what a strategy AI thought of its
choices.  Games already in the file are not played again, so an interrupted
run is continued by the same command.

Examples, from the repository root::

    # the self-check of the environment: random players, ten thousand games
    python ai/neural/collect.py --seats RandomPlayer,RandomPlayer --games 10000

    # games of the reading AI for imitation learning, kept in ai/games/
    python ai/neural/collect.py --seats GeniusPlayer,GeniusPlayer --games 1000 --save ai/games/genius.jsonl

A seat is what ``ai/arena.py`` takes (``RandomPlayer``, ``AlphaPlayer``,
``SmartPlayer``, ``GeniusPlayer``, ``GeniusPlayer@gambler``, ...) or
``net:<checkpoint>`` for a neural player.

Never write the games into the temp folder of the system (``ai/README.md`` says why).
"""
import argparse
import contextlib
import functools
import os
import random
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))     # ai/neural/ sits two directories deep
# The repository root goes first and this directory goes: run by its path, a script gets its
# own directory first, and no module of ai/ may stand in for what the engine imports.
sys.path[:] = [ROOT] + [path for path in sys.path
                        if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(HERE)]


def make_jobs(seats, games, ids, seed, samples=None, mirror=False):
    """``games`` team pairs for the pair of ``seats``, each with its own seed of the engine.

    With ``mirror`` every pair is also played with the seats swapped.  Both teams
    of a pair are presets of one tier (``lib.read_team.pool_of_one_tier``).
    """
    from lib.read_team import pool_of_one_tier
    rng = random.Random(seed)
    jobs = []
    for _ in range(games):
        pool = pool_of_one_tier(rng, ids)
        seed, ta, tb = rng.randrange(1 << 30), rng.choice(pool), rng.choice(pool)
        jobs.append((seats[0], seats[1], seed, ta, tb, samples))
        if mirror:
            jobs.append((seats[1], seats[0], seed, tb, ta, samples))
    return jobs


def _play(strict, index, job, where):
    """What a worker runs: the game, with its pid in ``where`` for as long as it takes."""
    from ai.neural.record import play_quietly
    where[os.getpid()] = index
    try:
        return play_quietly(job, strict=strict)
    finally:
        where.pop(os.getpid(), None)


def labels_line_up(record):
    """Do the labels of a record tell the same decisions, in the same order, as its trace?"""
    labels, seen = record.get('labels'), [0, 0]
    if not labels:
        return True                                  # a game that could not be played
    if any(len(label) != 4 for side in labels for label in side):
        return False                                 # an older record: no expected value with the scores
    for code, a, b in record['trace']:
        pairs = [(a, b)] if code == 3 else [(pid, aid) for pid, aid in ((0, a), (1, b)) if aid >= 0]
        for pid, aid in pairs:
            if seen[pid] >= len(labels[pid]):
                return False
            kind, action, _, _ = labels[pid][seen[pid]]
            seen[pid] += 1
            if kind != code or action != aid:
                return False
    return seen == [len(labels[0]), len(labels[1])]


def summarize(results, seconds=None):
    """What the games came to: outcomes, bugs, the seats, and how fast it went."""
    out = []
    played = [r for r in results if 'labels' in r]
    outcomes = Counter(r.get('outcome', 'not played') for r in results)     # a game its worker never finished
    out.append('Games: %d  (%s)' % (len(results), ', '.join('%s %d' % kv for kv in sorted(outcomes.items()))))
    illegal = sum(r.get('illegal', 0) for r in played)
    out.append('Illegal actions the environment had to replace: %d%s' % (
        illegal, '' if not illegal else '   <- its mask and the engine disagree: a bug of ai/neural/env.py'))
    for text, n in Counter(r['error'] for r in played if r['outcome'] == 'crash').most_common(6):
        out.append('  engine crash, %d games: %s' % (n, (text or '')[:150]))
    for spec, n in Counter(r['sides'][r['aborted_by']] for r in played if r['outcome'] == 'aborted').items():
        out.append('  aborted by an invalid action of %s: %d games' % (spec, n))
    for text, n in Counter(r['reason'] for r in results if 'reason' in r).most_common(3):
        out.append('  not played: %d games, %s' % (n, text[:150]))
    off = sum(1 for r in played if not labels_line_up(r))
    if off:
        out.append('Records whose labels do not line up with their trace: %d' % off)
    seats = {}
    for r in played:
        for pid in (0, 1):
            s = seats.setdefault(r['sides'][pid], Counter())
            s['games'] += 1
            s['decisions'] += r['calls'][pid]
            s['think'] += r['think'][pid]
            s['ai_errors'] += r['ai_errors'][pid]
            s['scored'] += sum(1 for label in r['labels'][pid] if label[2] is not None)
            if r['winner'] is not None:
                s['wins' if r['winner'] == pid else 'losses'] += 1
    out.append('  %-28s %7s %7s %6s %9s %8s %8s %9s' % (
        'seat', 'games', 'wins', 'losses', 'win %', 'ms/dec.', 'scored', 'ai err.'))
    for spec, s in sorted(seats.items()):
        decided = s['wins'] + s['losses']
        out.append('  %-28s %7d %7d %6d %8.1f%% %8.2f %8d %9d' % (
            spec, s['games'], s['wins'], s['losses'], 100.0 * s['wins'] / decided if decided else 0.0,
            1000.0 * s['think'] / s['decisions'] if s['decisions'] else 0.0, s['scored'], s['ai_errors']))
    rounds = sum(r['rounds'] for r in played)
    decisions = sum(sum(r['calls']) for r in played)
    if seconds:
        out.append('%.0fs: %.1f games/s, %.0f turns/s, %.0f decisions/s' % (
            seconds, len(played) / seconds, rounds / seconds, decisions / seconds))
    out.append('Per game: %.1f turns, %.1f decisions' % (rounds / max(1, len(played)), decisions / max(1, len(played))))
    # what the strategy AIs expected: the scale of their scores (the unit is a fraction of a Pokemon)
    best, worst, values, gaps = [], [], [], []
    for r in played:
        for pid in (0, 1):
            for kind, action, options, value in r['labels'][pid]:
                if options:
                    best.append(options[0][1])
                    worst.append(options[-1][1])
                    values.append(value)
                    gaps.append(options[0][1] - options[-1][1])
    if best:
        best.sort()

        def share(limit):
            return 100.0 * sum(1 for score in best if score >= limit) / len(best)
        out.append('Scored decisions: %d.  Best option: median %.2f, 10%% below %.2f, 90%% below %.2f, %.0f%% above 0, '
                   '%.0f%% above 0.5' % (len(best), best[len(best) // 2], best[len(best) // 10], best[-len(best) // 10],
                                         share(0), share(0.5)))
        out.append('  Of the scored decisions: best minus worst averages %.2f; the expected value of the action '
                   'taken averages %.2f' % (sum(gaps) / len(gaps), sum(values) / max(1, len(values))))
    return '\n'.join(out)


def check_replay(records, n=20, seed=0):
    """Replay ``n`` recorded games from their trace: the same battle must come out."""
    from ai.neural.record import trace_from_json
    from ai.neural.env import DECIDED, TIMEOUT, replay
    good = [r for r in records if r.get('outcome') in (DECIDED, TIMEOUT)]
    sample = random.Random(seed).sample(good, min(n, len(good)))
    same = 0
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        for r in sample:
            env = replay(trace_from_json(r['trace']), r['teams'], r['seed'])
            same += env.winner == r['winner'] and env.round == r['rounds'] and env.outcome == r['outcome']
    return len(sample), same


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seats', default='RandomPlayer,RandomPlayer', help='the two players, comma separated')
    ap.add_argument('--games', type=int, default=100, help='team pairs to play')
    ap.add_argument('--mirror', action='store_true', help='play every pair of teams from both seats')
    ap.add_argument('--teams', default='',
                    help='preset team ids, comma separated (default: every usable preset); both teams of '
                         'a game are presets of one tier')
    ap.add_argument('--samples', type=int, default=None, help='simulation samples per action pair of a strategy AI')
    ap.add_argument('--workers', type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--strict', action='store_true',
                    help='an engine exception is raised (and the game played again) instead of recorded as a crash')
    ap.add_argument('--save', default='', metavar='FILE', help='save every game to FILE as it ends (JSON lines)')
    ap.add_argument('--summary', action='store_true',
                    help='only summarize the games saved with --save: none is played')
    ap.add_argument('--check', type=int, default=20, metavar='N',
                    help='replay N recorded games to make sure they come out the same (0: none)')
    args = ap.parse_args()
    seats = [spec.strip() for spec in args.seats.split(',')]
    if len(seats) != 2 or not all(seats):
        ap.error('--seats needs two players (got %s)' % args.seats)
    done = {}
    if args.save and os.path.exists(args.save):
        from ai.league import load_results
        done = load_results(args.save)
    if args.summary:
        if not done:
            ap.error('--summary needs the games of an existing --save file')
        results = [done[index] for index in sorted(done)]
        print(summarize(results))
        if args.check:
            print('Replayed %d games: %d came out the same.' % check_replay(results, args.check))
        return

    from ai.arena import usable_team_ids
    ids = [int(x) for x in args.teams.split(',') if x.strip()] or usable_team_ids()
    jobs = make_jobs(seats, args.games, ids, args.seed, args.samples, args.mirror)
    if done:
        print('%d of %d games were played before (%s): playing the rest' % (len(done), len(jobs), args.save))
    t0 = time.time()

    def progress(finished, total):
        if finished % 200 == 0 or finished == total:
            print('  %d of %d games after %.0fs' % (finished, total, time.time() - t0), flush=True)

    def note(text):
        print('  ' + text, file=sys.stderr, flush=True)

    play = functools.partial(_play, args.strict)
    if args.workers > 1:
        from ai.league import run_jobs, save_result
        with open(args.save, 'a', encoding='utf-8') if args.save else contextlib.nullcontext() as handle:
            results = run_jobs(jobs, args.workers, progress, note, done,
                               (lambda index, result: save_result(handle, index, result)) if handle else None, play)
    else:
        results = []
        for index, job in enumerate(jobs):
            results.append(done[index] if index in done else _play(args.strict, index, job, {}))
            if args.save and index not in done:
                from ai.league import save_result
                with open(args.save, 'a', encoding='utf-8') as handle:
                    save_result(handle, index, results[-1])
            progress(index + 1, len(jobs))
    print(summarize(results, time.time() - t0))
    if args.check:
        print('Replayed %d games: %d came out the same.' % check_replay(results, args.check))


if __name__ == '__main__':
    main()
