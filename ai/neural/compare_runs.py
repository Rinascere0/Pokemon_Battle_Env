"""Evaluate frozen checkpoints on identical paired games and save auditable results."""
import argparse
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def interval(values, seed=73):
    """Bootstrap pairs, keeping the two seats of a battle together."""
    import numpy as np
    values = np.asarray(values, dtype=float)
    rng = np.random.RandomState(seed)
    means = [values[rng.randint(len(values), size=len(values))].mean() for _ in range(2000)]
    return [float(x) for x in np.percentile(means, [2.5, 97.5])]


def game_score(result, seat):
    failed = result['reason'].startswith(('crash', 'setup', 'aborted'))
    if failed:
        return 0.0, True
    return (0.5 if result['winner'] is None else float(result['winner'] == seat)), False


def team_pairs(ids, count, seed):
    """``count`` team pairs with an engine seed each, for the paired evaluation: both teams of
    a pair are presets of one tier."""
    from lib.read_team import pool_of_one_tier
    rng = random.Random(seed)
    return [(rng.sample(pool_of_one_tier(rng, ids), 2), rng.randrange(1 << 30)) for _ in range(count)]


def compare_selected(report, pair_scores, reference, candidate):
    """Report an explicitly named comparison, independent of model order."""
    comparison = {}
    for foe in ('RandomPlayer', 'AlphaPlayer'):
        delta = [a - b for a, b in zip(pair_scores[candidate][foe], pair_scores[reference][foe])]
        comparison[foe] = dict(delta=sum(delta) / len(delta), ci95=interval(delta))
    report['comparisons']['%s minus %s' % (candidate, reference)] = comparison
    reliable = all(report['models'][name][foe]['failure_rate'] < 0.01
                   for name in (reference, candidate) for foe in ('RandomPlayer', 'AlphaPlayer'))
    if not reliable:
        return 'Fix evaluation failures before interpreting the selected comparison.'
    if comparison['AlphaPlayer']['ci95'][0] > 0:
        return '%s improves on %s against Alpha; validate across training seeds.' % (candidate, reference)
    return 'No clear Alpha improvement for %s over %s; retain the reference and review the results.' % (candidate, reference)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', required=True, help='name=checkpoint')
    parser.add_argument('--out', required=True)
    parser.add_argument('--games', type=int, default=1000, help='games per opponent, must be even')
    parser.add_argument('--seed', type=int, default=918273645)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--reference', help='reference model name for a new comparison')
    parser.add_argument('--candidate', help='candidate model name for a new comparison')
    args = parser.parse_args()
    if args.games < 2 or args.games % 2:
        parser.error('--games must be a positive even number')
    names = [entry.split('=', 1)[0] for entry in args.models]
    if bool(args.reference) != bool(args.candidate):
        parser.error('--reference and --candidate must be supplied together')
    if args.reference and (args.reference not in names or args.candidate not in names
                           or args.reference == args.candidate):
        parser.error('reference and candidate must name two different supplied models')
    from ai.arena import usable_team_ids
    from ai.league import run_jobs
    directory = Path(args.out)
    directory.mkdir(parents=True, exist_ok=True)
    pairs = team_pairs(usable_team_ids(), args.games // 2, args.seed)
    spec = 'ai.neural.player:NetPlayer'
    report = {'seed': args.seed, 'games_per_opponent': args.games,
              'note': 'Fresh evaluation seeds; preset teams overlap training. Failures score zero.',
              'models': {}, 'comparisons': {}}
    pair_scores = {}
    for entry in args.models:
        name, checkpoint = entry.split('=', 1)
        os.environ['POKE_RL_MODEL'] = str(Path(checkpoint).resolve())
        model_report = {'checkpoint': os.environ['POKE_RL_MODEL']}
        pair_scores[name] = {}
        for foe in ('RandomPlayer', 'AlphaPlayer'):
            jobs = []
            for (a, b), seed in pairs:
                jobs.extend([(spec, foe, seed, a, b, None), (foe, spec, seed, b, a, None)])
            results = run_jobs(jobs, args.workers, timeout=1800)
            scores, failures, rows = [], 0, []
            for index, result in enumerate(results):
                seat = index % 2
                score, failed = game_score(result, seat)
                scores.append(score)
                failures += int(failed)
                rows.append(dict(pair=index // 2, seat=seat, seed=result['seed'], teams=result['teams'],
                                 winner=result['winner'], reason=result['reason'], score=score))
            paired = [(scores[i] + scores[i + 1]) / 2.0 for i in range(0, len(scores), 2)]
            pair_scores[name][foe] = paired
            model_report[foe] = dict(score=sum(scores) / len(scores), ci95=interval(paired),
                                     failures=failures, failure_rate=failures / len(scores))
            (directory / ('%s_%s.json' % (name, foe))).write_text(json.dumps(rows, indent=2))
            print(name, foe, json.dumps(model_report[foe]), flush=True)
        report['models'][name] = model_report
        (directory / 'summary.json').write_text(json.dumps(report, indent=2))
    names = list(pair_scores)
    for i, name in enumerate(names):
        for reference in names[:i]:
            key = '%s minus %s' % (name, reference)
            report['comparisons'][key] = {}
            for foe in ('RandomPlayer', 'AlphaPlayer'):
                delta = [a - b for a, b in zip(pair_scores[name][foe], pair_scores[reference][foe])]
                report['comparisons'][key][foe] = dict(delta=sum(delta) / len(delta), ci95=interval(delta))
    candidates = [name for name in names if name in ('baseline', 'alpha40', 'teacher1000')]
    reliable = all(report['models'][name][foe]['failure_rate'] < 0.01
                   for name in candidates for foe in ('RandomPlayer', 'AlphaPlayer'))
    improving = any(report['comparisons'].get('%s minus initial' % name, {}).get(
        'AlphaPlayer', {}).get('ci95', [-1])[0] > 0 for name in ('baseline', 'alpha40'))
    teacher_gain = report['comparisons'].get('teacher1000 minus teacher300', {}).get(
        'AlphaPlayer', {}).get('ci95', [-1])[0] > 0
    if args.reference:
        decision = compare_selected(report, pair_scores, args.reference, args.candidate)
    elif not reliable:
        decision = 'Fix evaluation/training failures before deciding on search.'
    elif improving or teacher_gain:
        decision = 'Prioritize the improving PPO/data direction; defer search investment.'
    else:
        decision = ('No clear gain from these pilots: a small search+network prototype is reasonable, '
                    'but repeat training seeds before committing substantial resources.')
    report['recommendation'] = decision
    (directory / 'summary.json').write_text(json.dumps(report, indent=2))
    print(decision, flush=True)


if __name__ == '__main__':
    main()
