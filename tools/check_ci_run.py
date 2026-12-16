"""Aggregate verification and timing report for the fixed-name ``tests`` CI check.

Called by the final ``tests`` job in ``.github/workflows/tests.yml``.  It verifies BOTH GitHub Actions
``needs.*.result`` values AND the actual list of completed jobs in this workflow attempt (via the Actions
API), ensuring:
- ``plan`` succeeded and declared a non-empty expected group list,
- on a docs-only PR: ``docs`` succeeded and ``group`` was skipped,
- on a code PR / push to master: EVERY expected ``group / <name>`` shard actually ran and concluded
  ``success`` (a missing shard, cancelled shard, empty matrix, or failed shard fails ``tests``),
- timing metrics (queue, setup, test execution, total, slowest shard) are printed and written to
  ``$GITHUB_STEP_SUMMARY`` when available.

Standard library only.
"""
import argparse
from datetime import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

GROUP_JOB_PREFIX = 'group / '
NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


def _parse_iso(ts):
    if not ts:
        return None
    if ts.endswith('Z'):
        ts = ts[:-1] + '+00:00'
    return datetime.fromisoformat(ts)


def _seconds(start, end):
    a, b = _parse_iso(start), _parse_iso(end)
    if a is None or b is None:
        return None
    return max(0.0, (b - a).total_seconds())


def fetch_attempt_jobs(repo, run_id, run_attempt, token, api_base='https://api.github.com'):
    """Fetch all jobs for a workflow run attempt from the GitHub Actions REST API."""
    url = f'{api_base}/repos/{repo}/actions/runs/{run_id}/attempts/{run_attempt}/jobs?per_page=100'
    headers = {
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'Pokemon_Battle_Env-ci-check',
    }
    if token:
        headers['Authorization'] = f'Bearer {token}'

    jobs = []
    while url:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
            jobs.extend(payload.get('jobs', []))
            link = resp.headers.get('Link', '')
            match = NEXT_LINK_RE.search(link)
            url = match.group(1) if match else None
    return jobs


def verify_run(plan_result, docs_only, group_result, docs_result, expected_groups, jobs):
    """Return a list of error strings (empty iff the workflow attempt satisfied every check)."""
    errors = []
    if plan_result != 'success':
        errors.append(f'plan job did not succeed (result={plan_result!r})')

    if not isinstance(expected_groups, list) or not expected_groups or not all(isinstance(g, str) and g for g in expected_groups):
        errors.append(f'expected_groups must be a non-empty list of group names, got {expected_groups!r}')
        return errors

    expected_set = set(expected_groups)
    if len(expected_set) != len(expected_groups):
        errors.append(f'expected_groups contains duplicates: {expected_groups!r}')

    by_name = {}
    for job in jobs:
        name = job.get('name', '')
        by_name.setdefault(name, []).append(job)

    if docs_only:
        if docs_result != 'success':
            errors.append(f'docs job did not succeed on docs-only PR (result={docs_result!r})')
        if group_result != 'skipped':
            errors.append(f'group job was expected to be skipped on docs-only PR (result={group_result!r})')
        docs_jobs = by_name.get('docs', [])
        if len(docs_jobs) != 1:
            errors.append(f'expected 1 docs job in Actions API response, found {len(docs_jobs)}')
        elif docs_jobs[0].get('status') != 'completed' or docs_jobs[0].get('conclusion') != 'success':
            errors.append(
                f"docs job did not conclude success (status={docs_jobs[0].get('status')!r}, "
                f"conclusion={docs_jobs[0].get('conclusion')!r})"
            )
        # GitHub Actions still emits a skipped placeholder job (e.g. ``group / ${{ matrix.group }}``) when
        # a matrix job is skipped via ``if:``; only flag group jobs that actually ran (non-skipped).
        ran_groups = sorted(
            n for n, entries in by_name.items()
            if n.startswith(GROUP_JOB_PREFIX) and any(e.get('conclusion') != 'skipped' for e in entries)
        )
        if ran_groups:
            errors.append(f'unexpected group jobs ran on docs-only PR: {ran_groups}')
        return errors

    # Code PR / push to master: every expected shard must have run and concluded success.
    if group_result != 'success':
        errors.append(f'group matrix job did not succeed (result={group_result!r})')
    if docs_result != 'skipped':
        errors.append(f'docs job was expected to be skipped on code run (result={docs_result!r})')

    found_groups = {}
    for name, entries in by_name.items():
        if not name.startswith(GROUP_JOB_PREFIX):
            continue
        gname = name[len(GROUP_JOB_PREFIX):]
        if len(entries) != 1:
            errors.append(f'expected 1 job for shard {gname!r}, found {len(entries)}')
            continue
        found_groups[gname] = entries[0]

    missing = sorted(expected_set - set(found_groups))
    extra = sorted(set(found_groups) - expected_set)
    if missing:
        errors.append('missing group shard(s) in workflow attempt: ' + ', '.join(missing))
    if extra:
        errors.append('unexpected extra group shard(s) in workflow attempt: ' + ', '.join(extra))

    for gname in sorted(set(found_groups) & expected_set):
        job = found_groups[gname]
        status = job.get('status')
        conclusion = job.get('conclusion')
        if status != 'completed' or conclusion != 'success':
            errors.append(f'shard {gname!r} did not succeed (status={status!r}, conclusion={conclusion!r})')

    return errors


def _fmt_sec(val):
    return '-' if val is None else f'{val:.1f}s'


def format_timing_report(jobs, docs_only):
    """Build a Markdown timing summary (queue, setup, test execution, total, slowest shard)."""
    rows = []
    for job in sorted(jobs, key=lambda j: j.get('name', '')):
        name = job.get('name', '')
        if name == 'tests':
            continue
        queue_s = _seconds(job.get('created_at'), job.get('started_at'))
        total_s = _seconds(job.get('started_at'), job.get('completed_at'))
        test_s = None
        for step in job.get('steps') or ():
            if step.get('name') == 'Tests':
                test_s = _seconds(step.get('started_at'), step.get('completed_at'))
                break
        setup_s = None if (total_s is None or test_s is None) else max(0.0, total_s - test_s)
        rows.append({
            'name': name,
            'conclusion': job.get('conclusion') or job.get('status') or '-',
            'queue_s': queue_s,
            'setup_s': setup_s,
            'test_s': test_s,
            'total_s': total_s,
        })

    mode = 'docs-only' if docs_only else 'full-matrix'
    lines = [
        f'### CI timing summary ({mode})',
        '',
        '| Job | Result | Queue | Setup | Tests | Total |',
        '|---|---|---:|---:|---:|---:|',
    ]
    for row in rows:
        lines.append(
            f"| {row['name']} | {row['conclusion']} | {_fmt_sec(row['queue_s'])} | "
            f"{_fmt_sec(row['setup_s'])} | {_fmt_sec(row['test_s'])} | {_fmt_sec(row['total_s'])} |"
        )

    shard_rows = [
        r for r in rows
        if r['name'].startswith(GROUP_JOB_PREFIX) and r['conclusion'] != 'skipped' and r['total_s'] is not None
    ]
    if shard_rows:
        slowest_total = max(shard_rows, key=lambda r: r['total_s'])
        lines.append('')
        lines.append(
            f"Slowest shard (total): **{slowest_total['name']}** ({slowest_total['total_s']:.1f}s; "
            f"queue {_fmt_sec(slowest_total['queue_s'])}, setup {_fmt_sec(slowest_total['setup_s'])}, "
            f"tests {_fmt_sec(slowest_total['test_s'])})"
        )
        with_tests = [r for r in shard_rows if r['test_s'] is not None]
        if with_tests:
            slowest_tests = max(with_tests, key=lambda r: r['test_s'])
            lines.append(
                f"Slowest shard (tests step): **{slowest_tests['name']}** ({slowest_tests['test_s']:.1f}s)"
            )

    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--plan-result', required=True)
    parser.add_argument('--docs-only', default='')
    parser.add_argument('--group-result', required=True)
    parser.add_argument('--docs-result', required=True)
    parser.add_argument('--expected-groups', default='', help='JSON array of expected group names')
    parser.add_argument('--repo', help='owner/repo for Actions API lookup')
    parser.add_argument('--run-id', help='GitHub Actions run ID')
    parser.add_argument('--run-attempt', default='1', help='GitHub Actions run attempt')
    parser.add_argument('--jobs-json', help='offline JSON file with {"jobs": [...]} or [...] instead of calling API')
    args = parser.parse_args(argv)

    if args.plan_result != 'success':
        print(f"Aggregate check FAILED:\n  - plan job did not succeed (result={args.plan_result!r})", file=sys.stderr)
        return 1

    if args.docs_only not in ('true', 'false'):
        print(f"Aggregate check FAILED:\n  - invalid --docs-only output from plan: {args.docs_only!r}", file=sys.stderr)
        return 1
    docs_only = args.docs_only == 'true'

    try:
        expected_groups = json.loads(args.expected_groups)
    except json.JSONDecodeError as exc:
        print(f'Aggregate check FAILED:\n  - invalid --expected-groups JSON: {exc}', file=sys.stderr)
        return 1

    if args.jobs_json:
        raw = json.load(open(args.jobs_json, encoding='utf-8'))
        jobs = raw['jobs'] if isinstance(raw, dict) else raw
    else:
        if not args.repo or not args.run_id:
            print('ERROR: --repo and --run-id are required when --jobs-json is not set', file=sys.stderr)
            return 1
        token = os.environ.get('GITHUB_TOKEN', '')
        try:
            jobs = fetch_attempt_jobs(args.repo, args.run_id, args.run_attempt, token)
        except urllib.error.HTTPError as exc:
            print(f'ERROR: GitHub Actions API returned HTTP {exc.code}', file=sys.stderr)
            return 1
        except Exception as exc:
            print(f'ERROR: failed to query GitHub Actions jobs API ({type(exc).__name__})', file=sys.stderr)
            return 1

    report = format_timing_report(jobs, docs_only)
    print(report)
    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_path:
        with open(summary_path, 'a', encoding='utf-8') as handle:
            handle.write(report + '\n')

    errors = verify_run(
        plan_result=args.plan_result,
        docs_only=docs_only,
        group_result=args.group_result,
        docs_result=args.docs_result,
        expected_groups=expected_groups,
        jobs=jobs,
    )
    if errors:
        print('\nAggregate check FAILED:', file=sys.stderr)
        for err in errors:
            print('  - ' + err, file=sys.stderr)
        return 1

    print('\nAggregate check OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
