"""Tests for the CI test-group registry, unittest runner, docs check, and aggregate check.

Run from the repository root::

    python -m unittest tests.test_ci_tools -v

Standard library only.
"""
import collections
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests.fixtures import quiet  # noqa: E402
from tools import check_ci_run, check_docs, run_tests, test_groups  # noqa: E402


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)


def _real_unittest_modules(root):
    """Run real ``unittest.TestLoader.discover`` on a small stdlib-only temporary test tree."""
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=os.path.join(root, 'tests'), pattern='test*.py', top_level_dir=root)
    self_mods = set()

    def walk(node):
        if isinstance(node, unittest.TestSuite):
            for child in node:
                walk(child)
        else:
            self_mods.add(node.__class__.__module__)

    walk(suite)
    return sorted(self_mods)


class TestGroupsTests(unittest.TestCase):
    """Group membership, unittest discovery parity, matrix output, and docs-only classification."""

    def test_repository_groups_match_discovery_with_no_errors(self):
        self.assertEqual(test_groups.check_groups(ROOT), [])

    def test_discovery_matches_real_unittest_discover_on_nested_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, 'tests', '__init__.py'), '')
            _write(os.path.join(tmp, 'tests', 'test_alpha.py'),
                   'import unittest\nclass A(unittest.TestCase):\n    def test_ok(self): pass\n')
            _write(os.path.join(tmp, 'tests', 'testbeta.py'),
                   'import unittest\nclass B(unittest.TestCase):\n    def test_ok(self): pass\n')
            _write(os.path.join(tmp, 'tests', 'helper.py'), 'X = 1\n')
            _write(os.path.join(tmp, 'tests', 'sub', '__init__.py'), '')
            _write(os.path.join(tmp, 'tests', 'sub', 'test_nested.py'),
                   'import unittest\nclass C(unittest.TestCase):\n    def test_ok(self): pass\n')
            _write(os.path.join(tmp, 'tests', 'notpkg', 'test_ignored.py'),
                   'import unittest\nclass D(unittest.TestCase):\n    def test_ok(self): pass\n')

            sys_path_before = list(sys.path)
            mods_before = set(sys.modules)
            try:
                sys.path.insert(0, tmp)
                # Temporarily hide the repo's tests package so real unittest discover imports tmp/tests.
                saved_tests = {k: v for k, v in sys.modules.items() if k == 'tests' or k.startswith('tests.')}
                for k in saved_tests:
                    del sys.modules[k]
                try:
                    real = _real_unittest_modules(tmp)
                finally:
                    for k in list(sys.modules):
                        if k == 'tests' or k.startswith('tests.'):
                            del sys.modules[k]
                    sys.modules.update(saved_tests)
            finally:
                sys.path[:] = sys_path_before
                for k in set(sys.modules) - mods_before:
                    if k.startswith('tests.'):
                        del sys.modules[k]

            got = test_groups.discover_test_modules(tmp)
            self.assertEqual(got, ['tests.sub.test_nested', 'tests.test_alpha', 'tests.testbeta'])
            self.assertEqual(got, real)
            self.assertEqual(test_groups.unpackage_test_files(tmp), ['tests/notpkg/test_ignored.py'])

    def test_check_groups_catches_missing_extra_duplicate_and_orphan_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, 'tests', '__init__.py'), '')
            _write(os.path.join(tmp, 'tests', 'test_one.py'), '')
            _write(os.path.join(tmp, 'tests', 'test_two.py'), '')
            groups = {
                'g1': {
                    'pip': 'none', 'qt': False, 'node': False, 'submodules': (),
                    'modules': ('tests.test_one', 'tests.test_ghost'),
                    'expected_skips': {'tests.test_other.C.test_x': 'reason'},
                },
                'g2': {
                    'pip': 'none', 'qt': False, 'node': False, 'submodules': (),
                    'modules': ('tests.test_one',),
                    'expected_skips': {},
                },
            }
            errors = test_groups.check_groups(tmp, groups=groups)
            joined = '\n'.join(errors)
            self.assertIn('tests.test_two is in no group', joined)
            self.assertIn('tests.test_ghost', joined)
            self.assertIn('tests.test_one appears more than once', joined)
            self.assertIn('tests.test_other.C.test_x', joined)

    def test_check_groups_catches_hidden_test_in_non_package_subdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, 'tests', '__init__.py'), '')
            _write(os.path.join(tmp, 'tests', 'test_one.py'), '')
            _write(os.path.join(tmp, 'tests', 'loose', 'test_hidden.py'), '')
            groups = {
                'g1': {
                    'pip': 'none', 'qt': False, 'node': False, 'submodules': (),
                    'modules': ('tests.test_one',), 'expected_skips': {},
                },
            }
            errors = test_groups.check_groups(tmp, groups=groups)
            self.assertTrue(any('tests/loose/test_hidden.py' in e for e in errors), errors)

    def test_matrix_and_group_names_cli_output_valid_json(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = test_groups.main(['--matrix'])
        self.assertEqual(code, 0)
        entries = json.loads(out.getvalue())
        self.assertEqual([e['group'] for e in entries], list(test_groups.GROUPS))
        for entry in entries:
            self.assertEqual(set(entry), {'group', 'pip', 'qt', 'node', 'submodules'})
            self.assertIsInstance(entry['qt'], bool)
            self.assertIsInstance(entry['node'], bool)
            self.assertIsInstance(entry['submodules'], str)

        out2 = io.StringIO()
        with redirect_stdout(out2):
            code2 = test_groups.main(['--group-names'])
        self.assertEqual(code2, 0)
        self.assertEqual(json.loads(out2.getvalue()), list(test_groups.GROUPS))

    def test_docs_only_classification(self):
        self.assertTrue(test_groups.is_docs_only(['README.md', 'CLAUDE.md', 'ai/README.md', 'docs/CHANGELOG.md']))
        self.assertTrue(test_groups.is_docs_only(['docs/plans/TESTS_OVERHAUL.md']))
        self.assertFalse(test_groups.is_docs_only([]))
        self.assertFalse(test_groups.is_docs_only(['docs/CHANGELOG.md', 'tests/test_ui_fx.py']))
        self.assertFalse(test_groups.is_docs_only(['.github/workflows/tests.yml']))
        self.assertFalse(test_groups.is_docs_only(['requirements.txt']))
        self.assertFalse(test_groups.is_docs_only(['../README.md']))
        self.assertEqual(test_groups.non_doc_paths(['docs/a.md', 'tools/run_tests.py']), ['tools/run_tests.py'])


class RunTestsRunnerTests(unittest.TestCase):
    """Exact skip verification, load-error failure, stdout restoration, and per-module timings."""

    def test_verify_skips_checks_exact_ids_and_reasons(self):
        expected = {'tests.m.C.test_a': 'needs server'}
        self.assertEqual(run_tests.verify_skips([('tests.m.C.test_a', 'needs server')], expected), [])

        # Unexpected skip fails
        errs = run_tests.verify_skips([('tests.m.C.test_a', 'needs server'), ('tests.m.C.test_b', 'no torch')], expected)
        self.assertTrue(any('unexpected skip: tests.m.C.test_b' in e for e in errs), errs)

        # Changed reason fails
        errs = run_tests.verify_skips([('tests.m.C.test_a', 'needs playwright')], expected)
        self.assertTrue(any('skip reason changed' in e for e in errs), errs)

        # Missing expected skip fails (even if another test skipped to keep count == 1!)
        errs = run_tests.verify_skips([('tests.m.C.test_b', 'needs server')], expected)
        self.assertTrue(any('unexpected skip: tests.m.C.test_b' in e for e in errs), errs)
        self.assertTrue(any('expected skip did not skip: tests.m.C.test_a' in e for e in errs), errs)

    def test_run_modules_executes_checks_skips_and_restores_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = '_tmp_ci_runner_pkg'
            _write(os.path.join(tmp, pkg, '__init__.py'), '')
            _write(os.path.join(tmp, pkg, 'test_good.py'), '\n'.join([
                'import io, sys, unittest',
                'class Good(unittest.TestCase):',
                '    def test_passes_and_clobbers_stdout(self):',
                '        sys.stdout = io.StringIO()',
                '        self.assertEqual(1 + 1, 2)',
                '    @unittest.skip("expected reason")',
                '    def test_known_skip(self):',
                '        pass',
            ]) + '\n')
            _write(os.path.join(tmp, pkg, 'test_broken_import.py'), 'import nonexistent_package_xyz_12345\n')

            sys.path.insert(0, tmp)
            orig_out = sys.stdout
            try:
                # 1. Exact expected skip -> ok, stdout restored
                rep = run_tests.run_modules(
                    [f'{pkg}.test_good'],
                    expected_skips={f'{pkg}.test_good.Good.test_known_skip': 'expected reason'},
                    verbosity=0,
                    stream=io.StringIO(),
                )
                self.assertIs(sys.stdout, orig_out)
                self.assertTrue(rep['ok'], rep)
                self.assertEqual((rep['ran'], rep['passed'], rep['skipped']), (2, 1, 1))
                self.assertEqual(len(rep['modules']), 1)

                # 2. Without expected skip declared -> fails
                rep_unexp = run_tests.run_modules(
                    [f'{pkg}.test_good'],
                    expected_skips={},
                    verbosity=0,
                    stream=io.StringIO(),
                )
                self.assertFalse(rep_unexp['ok'])
                self.assertTrue(rep_unexp['skip_errors'])

                # 3. Module import failure -> fails
                rep_err = run_tests.run_modules(
                    [f'{pkg}.test_broken_import'],
                    expected_skips={},
                    verbosity=0,
                    stream=io.StringIO(),
                )
                self.assertFalse(rep_err['ok'])
                self.assertTrue(rep_err['load_errors'])
            finally:
                sys.stdout = orig_out
                sys.path.remove(tmp)
                for k in list(sys.modules):
                    if k == pkg or k.startswith(pkg + '.'):
                        del sys.modules[k]


class CheckDocsTests(unittest.TestCase):
    """Documentation checks on the real repository and synthetic failure fixtures."""

    def test_repository_docs_pass(self):
        errors, stats = check_docs.check_docs(ROOT)
        self.assertEqual(errors, [])
        self.assertGreater(stats['markdown_files'], 10)
        self.assertGreater(stats['links_checked'], 10)

    def test_catches_broken_link_unlisted_doc_root_md_and_changed_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, 'README.md'), 'See [ok](docs/README.md) and [missing](docs/nope.md).\n')
            _write(os.path.join(tmp, 'CLAUDE.md'), '```md\n[ignored](does/not/exist.md)\n```\n`[inline](nope.md)`\n')
            _write(os.path.join(tmp, 'STRAY.md'), 'should not be at root\n')
            _write(os.path.join(tmp, 'docs', 'README.md'), '[listed](listed.md)\n')
            _write(os.path.join(tmp, 'docs', 'listed.md'), 'ok\n')
            _write(os.path.join(tmp, 'docs', 'unlisted.md'), '[outside](../../outside.txt)\n')

            errors, _ = check_docs.check_docs(tmp, changed=['docs/unlisted.md'], check_test_groups=False)
            joined = '\n'.join(errors)
            self.assertIn('STRAY.md', joined)
            self.assertIn('docs/unlisted.md is not listed in docs/README.md', joined)
            self.assertIn('docs/nope.md', joined)
            self.assertIn('escapes repository root', joined)
            self.assertNotIn('does/not/exist.md', joined)
            self.assertNotIn('inline', joined)


class CheckCiRunTests(unittest.TestCase):
    """Aggregate `tests` job verification across code, docs-only, missing-shard, and failure scenarios."""

    def _job(self, name, conclusion='success', status='completed', total_s=30, test_s=20):
        return {
            'name': name,
            'status': status,
            'conclusion': conclusion,
            'created_at': '2026-12-13T10:00:00Z',
            'started_at': '2026-12-13T10:00:05Z',
            'completed_at': f'2026-12-13T10:00:{5 + total_s:02d}Z',
            'steps': [
                {'name': 'Tests', 'started_at': '2026-12-13T10:00:15Z',
                 'completed_at': f'2026-12-13T10:00:{15 + test_s:02d}Z'},
            ],
        }

    def test_full_matrix_all_green_passes_and_formats_slowest_shard(self):
        expected = ['ai', 'engine', 'web']
        jobs = [
            self._job('plan', total_s=8, test_s=0),
            self._job('group / ai', total_s=40, test_s=35),
            self._job('group / engine', total_s=25, test_s=15),
            self._job('group / web', total_s=50, test_s=20),
            self._job('tests', status='in_progress', conclusion=None),
        ]
        self.assertEqual(check_ci_run.verify_run('success', False, 'success', 'skipped', expected, jobs), [])
        summary = check_ci_run.format_timing_report(jobs, docs_only=False)
        self.assertIn('group / web', summary)
        self.assertIn('Slowest shard (total): **group / web**', summary)
        self.assertIn('Slowest shard (tests step): **group / ai**', summary)

    def test_missing_shard_fails_aggregate_even_if_group_result_says_success(self):
        expected = ['ai', 'engine', 'web']
        jobs = [
            self._job('plan'),
            self._job('group / ai'),
            self._job('group / engine'),
        ]
        errs = check_ci_run.verify_run('success', False, 'success', 'skipped', expected, jobs)
        self.assertTrue(any('missing group shard(s)' in e and 'web' in e for e in errs), errs)

    def test_failed_shard_fails_aggregate(self):
        expected = ['ai', 'engine']
        jobs = [self._job('plan'), self._job('group / ai'), self._job('group / engine', conclusion='failure')]
        errs = check_ci_run.verify_run('success', False, 'failure', 'skipped', expected, jobs)
        self.assertTrue(any("shard 'engine' did not succeed" in e for e in errs), errs)

    def test_docs_only_path_passes_only_when_docs_succeeds(self):
        expected = ['ai', 'engine']
        jobs = [self._job('plan'), self._job('docs')]
        self.assertEqual(check_ci_run.verify_run('success', True, 'skipped', 'success', expected, jobs), [])

        bad_jobs = [self._job('plan'), self._job('docs', conclusion='failure')]
        errs = check_ci_run.verify_run('success', True, 'skipped', 'failure', expected, bad_jobs)
        self.assertTrue(errs)

    def test_docs_only_path_allows_skipped_group_placeholder_and_rejects_ran_group(self):
        expected = ['ai', 'engine']
        skipped_placeholder = {
            'name': 'group / ${{ matrix.group }}',
            'status': 'completed',
            'conclusion': 'skipped',
            'created_at': '2026-12-14T01:35:00Z',
            'started_at': '2026-12-14T01:35:00Z',
            'completed_at': '2026-12-14T01:35:00Z',
            'steps': [],
        }
        jobs = [self._job('plan'), self._job('docs'), skipped_placeholder]
        self.assertEqual(check_ci_run.verify_run('success', True, 'skipped', 'success', expected, jobs), [])
        summary = check_ci_run.format_timing_report(jobs, docs_only=True)
        self.assertNotIn('Slowest shard', summary)

        ran_jobs = [self._job('plan'), self._job('docs'), self._job('group / ai')]
        errs = check_ci_run.verify_run('success', True, 'skipped', 'success', expected, ran_jobs)
        self.assertTrue(any('unexpected group jobs ran' in e for e in errs), errs)

    def test_failed_plan_fails_cli_cleanly_even_with_empty_outputs(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = check_ci_run.main([
                '--plan-result', 'failure', '--docs-only', '', '--group-result', 'skipped',
                '--docs-result', 'skipped', '--expected-groups', '',
            ])
        self.assertEqual(code, 1)
        self.assertIn('plan job did not succeed', err.getvalue())

    def test_cli_offline_jobs_json_passes_and_fails(self):
        expected = ['ai', 'engine']
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, 'jobs.json')
            _write(jpath, json.dumps({'jobs': [
                self._job('plan'), self._job('group / ai'), self._job('group / engine'),
            ]}))
            out = io.StringIO()
            with redirect_stdout(out):
                code = check_ci_run.main([
                    '--plan-result', 'success', '--docs-only', 'false', '--group-result', 'success',
                    '--docs-result', 'skipped', '--expected-groups', json.dumps(expected), '--jobs-json', jpath,
                ])
            self.assertEqual(code, 0, out.getvalue())

            # Remove one shard from jobs.json -> CLI exits 1
            _write(jpath, json.dumps({'jobs': [self._job('plan'), self._job('group / ai')]}))
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code2 = check_ci_run.main([
                    '--plan-result', 'success', '--docs-only', 'false', '--group-result', 'success',
                    '--docs-result', 'skipped', '--expected-groups', json.dumps(expected), '--jobs-json', jpath,
                ])
            self.assertEqual(code2, 1)
            self.assertIn('engine', err.getvalue())


class DiscoveryTests(unittest.TestCase):
    """The whole suite collects each case once: no test module's namespace holds a TestCase class
    another module defines (a plain ``from … import LocalBattleTests`` gets collected twice,
    former PENDING_ISSUES #140/#160)."""

    @quiet
    def test_no_case_is_collected_twice(self):
        suite = unittest.defaultTestLoader.discover('tests', top_level_dir=ROOT)
        seen = collections.Counter()

        def walk(node):
            for item in node:
                if isinstance(item, unittest.TestSuite):
                    walk(item)
                else:
                    seen[item.id()] += 1

        walk(suite)
        self.assertEqual(sum(seen.values()), len(seen))
        self.assertGreater(len(seen), 2000)


if __name__ == '__main__':
    unittest.main()
