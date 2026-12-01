"""League of AI players: every pair against each other, one table to read.

The arena (``ai/arena.py``) answers how one player does against another.
This answers which of a set of players is the best, and who has whose number.
Every pair plays the same number of random preset team pairs, each from both
sides, so the strength of the teams cancels out.  Both teams of a pair are
presets of one tier.

Usage (from the repository root)::

    python ai/league.py                                  # the five characters and SmartPlayer
    python ai/league.py --players gambler,steady,SmartPlayer --games 40 --seed 7
    python ai/league.py --list                           # the characters of the reading AI
    python ai/league.py --save league.jsonl              # and save every game as it ends
    python ai/league.py --save league.jsonl --table      # the table of what was saved so far

A player is the name of a character of the reading AI (``balanced``, ``gambler``,
see ``ai/genius_ai/temperament.py``) or any spec the arena knows (``SmartPlayer``,
``main.player:AlphaPlayer``).  The table lists, per player, the games won of those
decided, then how often it switched, how many of its moves were wasted, how many
of its plays were *reads* (not what a foe that stays in would justify: the
reading AI only) and how long it thought per decision.

A full league takes the better part of an hour.  ``--save FILE`` writes every
game to ``FILE`` as soon as it is over; running the same command again then
only plays the games that are missing (``--table`` prints the table without
playing any).  A worker process that dies would make the pool wait for its
game for ever: such a game is noticed, played again, and reported on stderr.
"""
import argparse
import contextlib
import json
import multiprocessing
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# The repository root goes first and this directory goes: run by its path, a script gets its
# own directory first, and no module of ai/ may stand in for what the engine imports.
sys.path[:] = [ROOT] + [path for path in sys.path
                        if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(HERE)]

DEFAULT_PLAYERS = 'balanced,gambler,steady,fox,chameleon,SmartPlayer'
TRIES = 3            # a game on which its worker died is played again this often, then given up
STUCK = 900         # seconds without a finished game after which games nobody is playing are sent again


def spec_of(name):
    """The arena spec of a league player: a character of the reading AI, or the spec itself."""
    from ai.genius_ai.temperament import STYLES
    return 'GeniusPlayer@' + name if name in STYLES else name


def short(spec):
    """The name in the table.

    ``GeniusPlayer@gambler`` is ``gambler``, ``main.player:AlphaPlayer`` is ``AlphaPlayer``.
    """
    for sep in ('@', ':'):
        if sep in spec:
            return spec.split(sep)[-1]
    return spec


def make_jobs(specs, games, ids, seed, samples=None):
    """Every pair of players, ``games`` team pairs each, both seats: jobs for ``ai.arena.play_one``.

    Both teams of a pair are presets of one tier: ``ids`` of one tier are paired
    as they are, of several tiers one of them is drawn for every pair.
    """
    from lib.read_team import pool_of_one_tier
    rng = random.Random(seed)
    jobs = []
    for i, a in enumerate(specs):
        for b in specs[i + 1:]:
            for _ in range(games):
                pool = pool_of_one_tier(rng, ids)
                ta, tb = rng.choice(pool), rng.choice(pool)
                jobs.append((a, b, rng.randrange(1 << 30), ta, tb, samples))
                jobs.append((b, a, rng.randrange(1 << 30), tb, ta, samples))   # the same teams, seats swapped
    return jobs


def summarize(specs, results):
    """The league of ``results`` (as ``ai.arena.play_one`` returns them) between ``specs``.

    ``wins[i][j]`` / ``undecided[i][j]``: games player ``i`` won against / did
    not finish against player ``j``; ``per[i]``: that player's counters over all
    its games (think time, decisions, errors, switches, wasted moves, and for
    the reading AI the number of its plays that were reads and of the decisions
    in which it could have read).
    """
    n = len(specs)
    where = dict((spec, i) for i, spec in enumerate(specs))
    wins = [[0] * n for _ in range(n)]
    undecided = [[0] * n for _ in range(n)]
    reasons = {}
    per = [dict(think=0.0, decisions=0, errors=0, games=0, failed=0, noeffect=0, switches=0, kos=0, reads=0,
                choices=0) for _ in range(n)]
    for r in results:
        ia, ib = where[r['sides'][0]], where[r['sides'][1]]
        if r['winner'] is None:
            key = 'setup-error' if r['reason'].startswith('setup') else r['reason'].split(':')[0]
            undecided[ia][ib] += 1
            undecided[ib][ia] += 1
            reasons[key] = reasons.get(key, 0) + 1
        else:
            winner = ia if r['winner'] == 0 else ib
            wins[winner][ib if winner == ia else ia] += 1
        for side, i in ((0, ia), (1, ib)):
            p = per[i]
            p['think'] += r['think'][side]
            p['decisions'] += r['calls'][side]
            p['errors'] += r['errors'][side]
            p['games'] += 1
            failed, noeffect, switches, _, kos = r['stats'][side * 5:side * 5 + 5]
            p['failed'] += failed
            p['noeffect'] += noeffect
            p['switches'] += switches
            p['kos'] += kos
        for _, pid, report in r['trace']:
            if report.get('read') is not None:            # a decision of the reading AI
                p = per[ia if pid == 0 else ib]
                p['choices'] += 1
                p['reads'] += 1 if report['read'] else 0
    return {'wins': wins, 'undecided': undecided, 'reasons': reasons, 'per': per}


def render(specs, summary, games, seed, missing=0):
    """The league table: the standings, then who won what against whom.

    ``missing`` games of the league were not played yet (a table of a saved,
    unfinished league).
    """
    names = [short(s) for s in specs]
    n = len(specs)
    wins, per = summary['wins'], summary['per']
    played = [sum(row) + sum(wins[j][i] for j in range(n)) for i, row in enumerate(wins)]
    share = lambda w, g: 100.0 * w / g if g else 0.0
    out = ['League: %d players, %d team pair%s per pair of players, seed %d%s' % (
               n, games, '' if games == 1 else 's', seed,
               ' (%d games not played yet)' % missing if missing else ''), '']
    out.append('  %-11s %7s %5s %6s | %5s %5s %6s %5s | %5s %5s' % (
        'player', 'decided', 'wins', 'win %', 'sw/g', 'fail', 'no-eff', 'read%', 'ms/d', 'KOs'))
    order = sorted(range(n), key=lambda i: -share(sum(wins[i]), played[i]))
    for i in order:
        p = per[i]
        all_games = float(p['games'] or 1)
        out.append('  %-11s %7d %5d %5.1f%% | %5.2f %5.2f %6.2f %5s | %5.0f %5.2f' % (
            names[i], played[i], sum(wins[i]), share(sum(wins[i]), played[i]),
            p['switches'] / all_games, p['failed'] / all_games, p['noeffect'] / all_games,
            '%.1f' % share(p['reads'], p['choices']) if p['choices'] else '-',
            1000.0 * p['think'] / p['decisions'] if p['decisions'] else 0.0, p['kos'] / all_games))
    out += ['', 'Wins of the row against the column, of the games decided between them:']
    out.append('  %-11s%s' % ('', ''.join('%12s' % name[:11] for name in names)))
    for i in order:
        cells = []
        for j in range(n):
            if i == j:
                cells.append('%12s' % '-')
            else:
                total = wins[i][j] + wins[j][i]
                cells.append('%12s' % ('%d/%d' % (wins[i][j], total) if total else '0'))
        out.append('  %-11s%s' % (names[i], ''.join(cells)))
    lost = sum(summary['reasons'].values())
    unfinished = [[i, j] for i in range(n) for j in range(n) if i < j and summary['undecided'][i][j]]
    if lost:
        out.append('Unfinished games: %d %s' % (lost, summary['reasons']))
        out.append('  ' + ', '.join('%s vs %s: %d' % (names[i], names[j], summary['undecided'][i][j])
                                    for i, j in unfinished))
    else:
        out.append('Unfinished games: none')
    errors = sum(p['errors'] for p in per)
    out.append('AI internal errors: %d' % errors)
    return '\n'.join(out)


def run_jobs(jobs, workers, report=None, note=None, done=None, keep=None, play=None, timeout=None):
    """``ai.arena.play_one`` on every game that was not played yet; the results, in the order of the games.

    ``done`` maps a game to the result it already has (``load_results``): those
    are not played again.  ``keep(index, result)`` is told of every game as soon
    as it is over (``save_result``), ``report(done, total)`` of the progress of
    the league.  A worker that dies takes its game with it and the pool would
    wait for that game for ever: it is noticed (the worker is gone while it
    still has the game), ``note(text)`` is told, and the game is played again,
    at most ``TRIES`` times.  ``play`` is what a worker runs
    (``play(index, job, where)``, keeping its pid in ``where``): ``_tracked``.
    ``timeout`` optionally bounds the entire parallel batch in seconds; errors
    in the result receiver fail fast rather than leaving pending jobs forever.
    """
    from ai.arena import play_one
    play, results = play or _tracked, dict(done or {})

    def over(index, result):
        results[index] = result
        if keep:
            keep(index, result)
        if report:
            report(len(results), len(jobs))

    todo = [index for index in range(len(jobs)) if index not in results]
    if report:
        report(len(results), len(jobs))
    if not todo:
        return [results[index] for index in range(len(jobs))]
    if workers == 1:
        for index in todo:
            try:
                over(index, play_one(jobs[index]))
            except Exception as e:               # raised outside the game: it was not played
                over(index, _unfinished(jobs[index], 'crash: %s' % e))
        return [results[index] for index in range(len(jobs))]

    context = multiprocessing.get_context('spawn')
    pending, tries, seen = {}, {}, {}
    with context.Manager() as manager:
        where = manager.dict()                   # pid of a worker -> the game it is playing
        with context.Pool(workers, initializer=_quiet_stdout) as pool:
            def submit(index):
                tries[index] = tries.get(index, 0) + 1
                pending[index] = pool.apply_async(play, (index, jobs[index], where))

            def again(index, why):
                """Game ``index`` will never come back: play it again, or give it up."""
                pending.pop(index, None)
                a, b, seed, ta, tb, _ = jobs[index]
                if note:
                    note('%s: game %d of %d (%s vs %s, seed %s, teams %d and %d) is %s' % (
                        why, index + 1, len(jobs), a, b, seed, ta, tb,
                        'played again' if tries[index] < TRIES else 'given up'))
                if tries[index] < TRIES:
                    submit(index)
                else:
                    over(index, _unfinished(jobs[index], 'crash: %s' % why))

            for index in todo:
                submit(index)
            idle = time.time()
            deadline = None if timeout is None else time.monotonic() + timeout
            while pending:
                if deadline is not None and time.monotonic() > deadline:
                    raise RuntimeError('worker jobs timed out after %ss' % timeout)
                if not pool._result_handler.is_alive():
                    # Pool.terminate asserts if a dead receiver still has cached
                    # results. None can arrive now; discard them before cleanup.
                    pool._cache.clear()
                    raise RuntimeError('worker result receiver stopped; refusing to wait forever')
                time.sleep(0.5)
                finished = [index for index, handle in pending.items() if handle.ready()]
                for index in finished:
                    try:
                        over(index, pending.pop(index).get())
                    except Exception as e:       # raised by the game itself: it was not played
                        over(index, _unfinished(jobs[index], 'crash: %s' % e))
                if finished:
                    idle = time.time()
                for worker in pool._pool:
                    seen.setdefault(worker.pid, worker)     # kept after the pool dropped it: the exit code
                playing = _playing(where)
                if playing is None:                          # a worker changed it while it was read
                    continue
                alive = set(worker.pid for worker in pool._pool)
                for pid, game in playing:
                    if pid not in alive and game in pending:     # the worker died with the game in hand
                        where.pop(pid, None)
                        again(game, 'its worker died (exit code %s)'
                             % (seen[pid].exitcode if pid in seen else 'unknown'))
                if not finished and pending and time.time() - idle > STUCK:
                    busy = set(game for _, game in playing)
                    for index in [i for i in pending if i not in busy]:
                        again(index, 'not being played')     # a worker may have died before it got it
                    idle = time.time()
    return [results[index] for index in range(len(jobs))]


def _playing(where):
    """``[(pid, game)]`` of what the workers are playing.

    None if the dictionary changed while it was read (a worker was registering).
    """
    try:
        return list(where.items())
    except RuntimeError:
        return None


def _tracked(index, job, where):
    """``ai.arena.play_one(job)``, with the pid of the worker in ``where`` for as long as it takes."""
    where[os.getpid()] = index
    try:
        from ai.arena import play_one
        return play_one(job)
    finally:
        where.pop(os.getpid(), None)


def _unfinished(job, reason):
    """The result of a game that could not be played."""
    a, b, seed, ta, tb, _ = job
    return {'sides': [a, b], 'winner': None, 'reason': reason, 'rounds': 0, 'think': [0.0, 0.0],
            'calls': [0, 0], 'errors': [0, 0], 'log': '', 'trace': [], 'seed': seed, 'teams': [ta, tb],
            'stats': [0] * 10, 'aborted_by': None, 'crashed_pid': None, 'names': ['', '']}


def save_result(handle, index, result):
    """Append one finished game to the file ``handle``: one JSON line, without the battle log."""
    handle.write(json.dumps([index, dict((key, value) for key, value in result.items()
                                         if key != 'log')]) + '\n')
    handle.flush()


def load_results(path):
    """``{game: result}`` of the games saved in ``path``, as far as it got.

    A line cut short (the league was killed while writing) is left out: that
    game is played again.
    """
    results = {}
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            try:
                index, result = json.loads(line)
            except ValueError:
                continue
            results[index] = result
    return results


def _quiet_stdout():
    sys.stdout = open(os.devnull, 'w')


def list_styles():
    from ai.genius_ai import temperament as tm
    print('Characters of the reading AI (GeniusPlayer@<name>):')
    for name in sorted(tm.STYLES):
        t = tm.STYLES[name]
        print('  %-10s prior (wild, moody, solid, canny) %s | read hurdle %+.2f | alpha %s | mix %s'
              ' | learn %.2f noise %.2f drift %.2f' % (
                  name, ' '.join('%.2f' % x for x in t.prior), t.read_hurdle, t.alpha, t.mix,
                  t.learn, t.noise, t.drift))
    print("Anything else is a spec of ai/arena.py, e.g. SmartPlayer or AlphaPlayer.")
    print("In the game: AI_LEVEL = 'genius' draws one of them at random, 'genius-<name>' takes that one.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--players', default=DEFAULT_PLAYERS,
                    help='comma separated: a character of the reading AI or an arena player spec')
    ap.add_argument('--games', type=int, default=12,
                    help='team pairs per pair of players, each played from both sides')
    ap.add_argument('--workers', type=int, default=max(1, min(15, (os.cpu_count() or 2) - 1)))
    ap.add_argument('--samples', type=int, default=None, help='simulation samples per action pair')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--save', default='', metavar='FILE',
                    help='save every game to FILE as it ends; the games already in FILE are not played again')
    ap.add_argument('--table', action='store_true',
                    help='only print the table of the games saved with --save: none is played')
    ap.add_argument('--list', action='store_true', help='list the characters of the reading AI and exit')
    args = ap.parse_args()
    if args.list:
        list_styles()
        return
    specs = [spec_of(name.strip()) for name in args.players.split(',') if name.strip()]
    if len(set(specs)) != len(specs) or len(specs) < 2:
        ap.error('--players needs at least two different players (got %s)' % args.players)

    from ai.arena import usable_team_ids
    jobs = make_jobs(specs, args.games, usable_team_ids(), args.seed, args.samples)
    done = load_results(args.save) if args.save and os.path.exists(args.save) else {}
    if args.save and args.table:
        results = [done[index] for index in sorted(done)]
        print(render(specs, summarize(specs, results), args.games, args.seed, len(jobs) - len(results)))
        return
    t0 = time.time()

    def progress(finished, total):              # a full league takes more than an hour
        if finished % 50 == 0 or finished == total:
            print('  %d of %d games after %.0fs' % (finished, total, time.time() - t0), flush=True)

    def note(text):
        print('  ' + text, file=sys.stderr, flush=True)

    if done:
        print('%d of %d games were played before (%s): playing the rest' % (len(done), len(jobs), args.save))
    with open(args.save, 'a', encoding='utf-8') if args.save else contextlib.nullcontext() as handle:
        results = run_jobs(jobs, args.workers, progress, note, done,
                           (lambda index, result: save_result(handle, index, result)) if handle else None)
    print(render(specs, summarize(specs, results), args.games, args.seed))
    print('%.0fs with %d workers, %d games' % (time.time() - t0, args.workers, len(results)))


if __name__ == '__main__':
    main()
