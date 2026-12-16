"""``tools/pick_tests.py``: the groups come from the registry, and what a change is said to reach.

Run from the repository root::

    python -m unittest tests.test_pick_tests -v

Standard library only.
"""
import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import pick_tests, test_groups                                   # noqa: E402


def reached(paths, deleted=()):
    return sorted(pick_tests.pick(paths, deleted=deleted)[0])


class TheGroups(unittest.TestCase):
    """The registry is the single source of truth; the selector only reads it."""

    def test_the_registry_is_the_single_source_of_truth(self):
        self.assertIs(pick_tests.test_groups, test_groups)
        self.assertEqual(pick_tests.groups_check(), [])

    def test_the_groups_hold_every_test_module_exactly_once(self):
        named = [m for group in test_groups.GROUPS.values() for m in group['modules']]
        self.assertEqual(len(test_groups.GROUPS), 8)
        self.assertEqual(sorted(named), sorted(pick_tests.test_modules()))
        self.assertEqual(len(set(named)), len(named))


class WhatAChangeIsSaidToReach(unittest.TestCase):
    def test_documentation_reaches_nothing(self):
        self.assertEqual(reached(['docs/README.md', 'CLAUDE.md', 'docs/plans/A_PLAN.md', '.gitignore']), [])

    def test_what_every_test_is_written_on_reaches_every_test(self):
        every = sorted(pick_tests.test_modules())
        for path in ('engine/turn.py', 'session/session.py', 'net/protocol.py', 'engine/utils.py',
                     'engine/pokemon.py', 'session/game.py', 'engine/queries.py', 'data/pokedex.py',
                     'team/001_hawlucha_psychic_seed_ho.txt', 'tests/fixtures.py',
                     'tools/test_groups.py', 'tools/run_tests.py',
                     'requirements.txt', '.python-version', '.github/workflows/tests.yml'):
            self.assertEqual(reached([path]), every, path)

    def test_the_scripts_of_the_page_reach_what_reads_them_and_nothing_else(self):
        self.assertEqual(reached(['web/app.js', 'web/fx.js']),
                         ['tests.test_ui_fx_plan', 'tests.test_web_client_js', 'tests.test_web_server'])

    def test_an_entry_point_reaches_the_tests_that_run_it(self):
        self.assertEqual(reached(['app/serve.py']), ['tests.test_web_server'])
        self.assertEqual(sorted(reached(['app/__main__.py'])), ['tests.test_ui_client', 'tests.test_ui_lobby'])

    def test_the_assets_reach_the_eight_modules_that_read_them(self):
        self.assertEqual(len(reached(['resource/assets'])), 8)
        self.assertEqual(reached(['resource/assets/fx/tackle/0.gif']), reached(['resource/assets']))
        self.assertEqual(reached(['.gitmodules']), reached(['resource/assets']))

    def test_a_built_fixture_name_reaches_the_test_that_reads_it(self):
        """``presenter_<sample>.json.gz`` is spelled by no test: the rule carries it."""
        self.assertEqual(reached(['tests/presenter_whatever.json.gz']), ['tests.test_ui_presenter'])

    def test_a_data_file_named_by_a_test_reaches_the_tests_that_name_it(self):
        self.assertIn('tests.test_rules_corpus', reached(['tests/equivalence_rules.json.gz']))
        self.assertEqual(reached(['tests/nope.bin']), sorted(pick_tests.test_modules()))

    def test_a_module_reaches_the_tests_whose_imports_hold_it(self):
        """``app/web_server.py`` serves the pages: the web and interface tests, not the engine's.

        The desktop drawing files sit on every battle's import path (``session/game.py`` pulls in
        ``ui/battle_window.py`` for the in-game window, which draws with ``ui/battle_widgets.py`` and
        plans cues with ``ui/fx_plan.py``), so a change there reaches almost every test -- that is
        what the tool says today, and the test says so too.
        """
        got = reached(['app/web_server.py'])
        self.assertIn('tests.test_web_server', got)
        self.assertIn('tests.test_server_session', got)
        self.assertNotIn('tests.test_engine_turn', got)
        self.assertNotIn('tests.test_rules_corpus', got)
        self.assertIn('tests.test_pick_tests', reached(['tools/pick_tests.py']))

    def test_a_changed_test_module_picks_itself(self):
        self.assertIn('tests.test_views', reached(['tests/test_views.py']))

    def test_a_file_no_rule_knows_reaches_every_test_and_says_so(self):
        picked, why, unknown, everything = pick_tests.pick(['notes/anything.txt'])
        self.assertEqual(unknown, ['notes/anything.txt'])
        self.assertEqual(sorted(picked), sorted(pick_tests.test_modules()))

    def test_a_python_file_that_nothing_imports_yet_reaches_nothing(self):
        """What will run it is in the same change, and that file's change picks the test."""
        picked, why, unknown, everything = pick_tests.pick(['brand_new_tool.py'])
        self.assertEqual((picked, unknown), ([], []))

    def test_a_deleted_path_reaches_every_test_and_says_so(self):
        gone = {'tests/test_gone.py', 'engine/rules/gone.py'}
        picked, why, unknown, everything = pick_tests.pick(sorted(gone), deleted=gone)
        self.assertEqual(sorted(picked), sorted(pick_tests.test_modules()))
        self.assertEqual(sorted(everything), sorted(gone))
        self.assertEqual((unknown, why), ([], {}))

    def test_an_import_inside_a_function_counts(self):
        """``ai/players.py`` imports the strategy AIs inside functions only; they are on the way all the same."""
        self.assertIn('ai/smart_ai/brain.py', pick_tests.graph()['ai/players.py'])
        self.assertIn('tests.test_arena', reached(['ai/smart_ai/brain.py']))


class TheCommandLine(unittest.TestCase):
    def test_why_output_and_exit_zero(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = pick_tests.main(['--paths', 'web/fx.js', '--why'])
        self.assertEqual(code, 0)
        self.assertIn('tests.test_ui_fx_plan  <-', out.getvalue())

    def test_groups_group_and_check(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = pick_tests.main(['--groups'])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.getvalue().strip().splitlines()), 8)
        out = io.StringIO()
        with redirect_stdout(out):
            code = pick_tests.main(['--group', 'lib'])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(out.getvalue().split()), sorted(test_groups.GROUPS['lib']['modules']))
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = pick_tests.main(['--check'])
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), '')


if __name__ == '__main__':
    unittest.main()
