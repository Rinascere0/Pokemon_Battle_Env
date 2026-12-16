"""Unittest runner with exact skip accounting (by test ID and reason) and per-module timings.

    python tools/run_tests.py --group engine
    python tools/run_tests.py --group engine rules --json /tmp/report.json
    python tools/run_tests.py --modules tests.test_ui_dump

Runs standard-library ``unittest`` inside one process (matching ``python -m unittest <modules>``), records
per-module wall times, restores stdout/stderr around each module, and fails non-zero on:
- any module load/import error,
- any test failure, error, or unexpected success,
- zero tests run,
- any skipped test whose ``(test_id, reason)`` does not match the declared ``expected_skips`` (unless
  ``--allow-any-skip`` is passed for ad-hoc local runs).

Standard library only.
"""
import argparse
import json
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import test_groups  # noqa: E402


def _iter_tests(suite):
    """Yield every leaf TestCase inside a possibly nested TestSuite."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_tests(item)
        else:
            yield item


def _failed_test_ids(suite):
    """Return IDs of any ``_FailedTest`` placeholders produced by unittest's loader."""
    failed = []
    for case in _iter_tests(suite):
        if type(case).__name__ == '_FailedTest':
            failed.append(case.id())
    return failed


def verify_skips(actual_skips, expected_skips):
    """Compare actual ``[(test_id, reason), ...]`` skips against ``{test_id: expected_reason}``.

    Returns a list of error strings (empty iff the sets of test IDs and their exact reasons match).
    """
    errors = []
    actual_map = {}
    for tid, reason in actual_skips:
        if tid in actual_map:
            errors.append(f'duplicate skip recorded for {tid!r}')
        actual_map[tid] = reason

    for tid, reason in sorted(actual_map.items()):
        if tid not in expected_skips:
            errors.append(f'unexpected skip: {tid} ({reason!r})')
        elif reason != expected_skips[tid]:
            errors.append(
                f'skip reason changed for {tid}: got {reason!r}, expected {expected_skips[tid]!r}'
            )

    for tid, reason in sorted(expected_skips.items()):
        if tid not in actual_map:
            errors.append(f'expected skip did not skip: {tid} (declared {reason!r})')

    return errors


def expected_skips_for(modules, groups=test_groups.GROUPS):
    """Collect declared ``expected_skips`` entries whose test ID belongs to one of ``modules``."""
    mod_set = set(modules)
    expected = {}
    for spec in groups.values():
        for tid, reason in spec.get('expected_skips', {}).items():
            if any(tid.startswith(m + '.') for m in mod_set):
                expected[tid] = reason
    return expected


def run_modules(modules, expected_skips=None, check_skips=True, verbosity=1, stream=None):
    """Load and run ``modules`` in one process; return a structured report dict."""
    if expected_skips is None:
        expected_skips = {}
    orig_out, orig_err = sys.stdout, sys.stderr
    out = stream if stream is not None else orig_err

    loader = unittest.TestLoader()
    runner = unittest.TextTestRunner(stream=out, verbosity=verbosity)
    result = runner._makeResult()
    load_errors = []
    module_stats = []

    t_total_start = time.monotonic()
    try:
        for mod in modules:
            t0 = time.monotonic()
            before_run = result.testsRun
            before_fail = len(result.failures)
            before_err = len(result.errors)
            before_skip = len(result.skipped)
            before_loader_errs = len(loader.errors)
            try:
                suite = loader.loadTestsFromName(mod)
            except Exception as exc:
                load_errors.append(f'{mod}: {type(exc).__name__}: {exc}')
                module_stats.append({
                    'module': mod, 'ran': 0, 'failures': 0, 'errors': 1, 'skipped': 0,
                    'seconds': round(time.monotonic() - t0, 3), 'load_error': f'{type(exc).__name__}: {exc}',
                })
                continue
            finally:
                sys.stdout, sys.stderr = orig_out, orig_err

            if len(loader.errors) > before_loader_errs:
                for msg in loader.errors[before_loader_errs:]:
                    load_errors.append(f'{mod}: {msg}')
            failed_placeholders = _failed_test_ids(suite)
            for fid in failed_placeholders:
                load_errors.append(f'{mod}: failed to load ({fid})')

            try:
                suite.run(result)
            finally:
                sys.stdout, sys.stderr = orig_out, orig_err

            elapsed = time.monotonic() - t0
            module_stats.append({
                'module': mod,
                'ran': result.testsRun - before_run,
                'failures': len(result.failures) - before_fail,
                'errors': len(result.errors) - before_err,
                'skipped': len(result.skipped) - before_skip,
                'seconds': round(elapsed, 3),
            })
    finally:
        sys.stdout, sys.stderr = orig_out, orig_err

    total_seconds = round(time.monotonic() - t_total_start, 3)

    if verbosity > 0:
        out.write('\n')
        result.printErrors()

    actual_skips = [(test.id(), reason) for test, reason in result.skipped]
    skip_errors = verify_skips(actual_skips, expected_skips) if check_skips else []

    ran = result.testsRun
    failures = len(result.failures)
    errors = len(result.errors)
    unexpected_successes = len(result.unexpectedSuccesses)
    expected_failures = len(result.expectedFailures)
    skipped = len(actual_skips)
    passed = ran - failures - errors - skipped - unexpected_successes - expected_failures

    ok = (
        ran > 0
        and not load_errors
        and failures == 0
        and errors == 0
        and unexpected_successes == 0
        and not skip_errors
    )

    return {
        'ok': ok,
        'ran': ran,
        'passed': passed,
        'failures': failures,
        'errors': errors,
        'expected_failures': expected_failures,
        'unexpected_successes': unexpected_successes,
        'skipped': skipped,
        'expected_skip_count': len(expected_skips) if check_skips else None,
        'skips': [{'id': tid, 'reason': reason} for tid, reason in actual_skips],
        'skip_errors': skip_errors,
        'load_errors': load_errors,
        'seconds': total_seconds,
        'modules': module_stats,
    }


def format_report(report):
    """Format a human-readable summary of per-module timings, skips, and problems."""
    lines = ['Per-module timings:']
    for item in report['modules']:
        extra = []
        if item['failures']:
            extra.append(f"FAIL={item['failures']}")
        if item['errors']:
            extra.append(f"ERR={item['errors']}")
        if item['skipped']:
            extra.append(f"skip={item['skipped']}")
        if item.get('load_error'):
            extra.append('LOAD_ERROR')
        suffix = ('  [' + ', '.join(extra) + ']') if extra else ''
        lines.append(f"  {item['seconds']:7.2f}s  {item['ran']:4d} tests  {item['module']}{suffix}")

    if report['skips']:
        lines.append('Skipped tests:')
        for entry in report['skips']:
            lines.append(f"  SKIP  {entry['id']}  —  {entry['reason']}")

    if report['load_errors']:
        lines.append('Load errors:')
        for err in report['load_errors']:
            lines.append(f'  LOAD_ERROR  {err}')

    if report['skip_errors']:
        lines.append('Skip check failures:')
        for err in report['skip_errors']:
            lines.append(f'  SKIP_MISMATCH  {err}')

    if report['ran'] == 0:
        lines.append('ERROR: zero tests were run')

    exp = report['expected_skip_count']
    exp_part = f' (expected={exp})' if exp is not None else ' (skip check disabled)'
    status = 'OK' if report['ok'] else 'FAILED'
    lines.append(
        f"{status}: ran={report['ran']} passed={report['passed']} failures={report['failures']} "
        f"errors={report['errors']} unexpected_successes={report['unexpected_successes']} "
        f"skipped={report['skipped']}{exp_part} time={report['seconds']:.2f}s"
    )
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument('--group', nargs='+', choices=list(test_groups.GROUPS), metavar='GROUP',
                     help='run all modules in the named group(s) with their expected_skips')
    src.add_argument('--modules', nargs='+', metavar='MODULE',
                     help='run explicit dotted test module names')
    parser.add_argument('--allow-any-skip', action='store_true',
                        help='do not fail on unexpected or missing expected skips (local ad-hoc runs)')
    parser.add_argument('--json', dest='json_path', help='write structured JSON report to this path')
    parser.add_argument('-v', '--verbose', action='store_true', help='verbose unittest output')
    args = parser.parse_args(argv)

    if args.group:
        modules = []
        expected_skips = {}
        for gname in args.group:
            spec = test_groups.GROUPS[gname]
            modules.extend(spec['modules'])
            expected_skips.update(spec['expected_skips'])
    else:
        modules = list(args.modules)
        expected_skips = expected_skips_for(modules)

    orig_out = sys.stdout
    report = run_modules(
        modules,
        expected_skips=expected_skips,
        check_skips=not args.allow_any_skip,
        verbosity=2 if args.verbose else 1,
    )
    print(format_report(report), file=orig_out, flush=True)

    if args.json_path:
        parent = os.path.dirname(os.path.abspath(args.json_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.json_path, 'w', encoding='utf-8') as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
            handle.write('\n')

    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
