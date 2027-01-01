"""CI test groups and PR path classification.

Each ``tests/test*.py`` module discovered by ``unittest`` belongs to exactly one group.  Each group declares the
minimal runtime environment its job prepares in ``.github/workflows/tests.yml``:

    python tools/test_groups.py --check                   # fail if discovery and GROUPS disagree
    python tools/test_groups.py --groups                  # human-readable summary of all groups
    python tools/test_groups.py --group engine rules      # dotted module names of the named groups
    python tools/test_groups.py --matrix                  # JSON array for GitHub Actions strategy.matrix
    python tools/test_groups.py --group-names             # JSON array of all group names
    python tools/test_groups.py --docs-only --paths ...   # 'true' iff every changed path is documentation

Standard library only.
"""
import argparse
import json
import os
import posixpath
import subprocess
import sys
import unittest
from unittest.loader import VALID_MODULE_NAME

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VALID_PIP = ('none', 'numpy', 'requirements', 'requirements-numpy', 'torch')
VALID_SUBMODULES = ('resource/assets', 'games/pokeshark', 'ai/models')
DOCS_FILES = frozenset(('README.md', 'CLAUDE.md', 'ai/README.md'))

# The exact skip reason declared by tests/test_ui_dump.py for its live-browser (Playwright) tests.
_NEEDS_SERVED_PAGE = 'needs a served page: set POKE_WEB to the address of a running server'

# Each group holds the modules its CI shard runs, the exact dependencies its shard prepares, and any
# expected skips keyed by exact unittest test ID -> exact skip reason.
GROUPS = {
    'ai': {
        'pip': 'none',
        'qt': False,
        'node': False,
        'submodules': (),
        'modules': (
            'tests.test_arena',
            'tests.test_genius_ai',
            'tests.test_genius_styles',
            'tests.test_smart_ai',
        ),
        'expected_skips': {},
    },
    'engine': {
        'pip': 'numpy',
        'qt': False,
        'node': False,
        'submodules': (),
        'modules': (
            'tests.test_battle_steps',
            'tests.test_engine_abilities',
            'tests.test_engine_actions',
            'tests.test_engine_battle',
            'tests.test_engine_events',
            'tests.test_engine_exit',
            'tests.test_engine_gastro_acid',
            'tests.test_engine_items',
            'tests.test_engine_legal',
            'tests.test_engine_mold_breaker',
            'tests.test_engine_moves',
            'tests.test_engine_observe',
            'tests.test_engine_project',
            'tests.test_engine_queries',
            'tests.test_engine_report',
            'tests.test_engine_rng',
            'tests.test_engine_skill_swap',
            'tests.test_engine_turn',
            'tests.test_engine_types',
            'tests.test_information_boundary',
        ),
        'expected_skips': {},
    },
    'rules': {
        'pip': 'numpy',
        'qt': False,
        'node': False,
        'submodules': (),
        'modules': (
            'tests.test_rules_before_move_abilities',
            'tests.test_rules_corpus',
            'tests.test_rules_damage_abilities',
            'tests.test_rules_end_turn_abilities',
            'tests.test_rules_entry_abilities',
            'tests.test_rules_field',
            'tests.test_rules_field_query',
            'tests.test_rules_field_settle',
            'tests.test_rules_fixes_41',
            'tests.test_rules_fixes_r0',
            'tests.test_rules_fixes_r1',
            'tests.test_rules_fixes_r2',
            'tests.test_rules_fixes_r3',
            'tests.test_rules_fixes_r4a',
            'tests.test_rules_fixes_r4b',
            'tests.test_rules_fixes_r5',
            'tests.test_rules_fixes_r6a',
            'tests.test_rules_fixes_r6b',
            'tests.test_rules_fixes_r7',
            'tests.test_rules_fixes_r8',
            'tests.test_rules_fixes_r9',
            'tests.test_rules_fixes_r10',
            'tests.test_rules_hit_abilities',
            'tests.test_rules_item_tables',
            'tests.test_rules_move_tables',
            'tests.test_rules_pivot_battle_end',
            'tests.test_rules_query_abilities',
            'tests.test_rules_query_items',
            'tests.test_rules_query_moves',
            'tests.test_rules_registry',
            'tests.test_rules_settle_items',
            'tests.test_rules_settle_moves',
            'tests.test_rules_status_abilities',
            'tests.test_rules_status_handlers',
            'tests.test_rules_status_moves',
            'tests.test_rules_status_tables',
            'tests.test_rules_volatiles',
        ),
        'expected_skips': {},
    },
    'lib': {
        'pip': 'numpy',
        'qt': False,
        'node': False,
        'submodules': (),
        'modules': (
            'tests.test_log_wording',
            'tests.test_net_protocol',
            'tests.test_old_ai',
            'tests.test_play',
            'tests.test_read_team',
            'tests.test_smart_ai_told',
            'tests.test_team_text',
            'tests.test_views',
        ),
        'expected_skips': {},
    },
    # test_equivalence's manifest test checks PyQt5, numpy, redis, werkzeug; test_session and test_wire use
    # tools/equivalence (numpy) and resource/assets; test_ui_dump's desktop tests use PyQt5 and resource/assets.
    'tools': {
        'pip': 'requirements-numpy',
        'qt': True,
        'node': False,
        'submodules': ('resource/assets',),
        'modules': (
            'tests.test_anim_import',
            'tests.test_ci_tools',
            'tests.test_equivalence',
            'tests.test_pick_tests',
            'tests.test_session',
            'tests.test_ui_dump',
            'tests.test_wire',
        ),
        'expected_skips': {
            'tests.test_ui_dump.PageDumpTests.test_the_page_dumps_the_same_keys_over_the_small_stream':
                _NEEDS_SERVED_PAGE,
            'tests.test_ui_dump.PageDumpTests.test_a_page_that_was_never_asked_has_nothing_to_click':
                _NEEDS_SERVED_PAGE,
            'tests.test_ui_dump.PageDumpTests.test_what_a_page_is_asked_after_it_answers_and_when_another_battle_begins':
                _NEEDS_SERVED_PAGE,
        },
    },
    # test_tiers and test_rl_gallery need PyQt5; test_rl_gallery, test_rl_search, and test_neural_ids read ai/models.
    'neural': {
        'pip': 'torch',
        'qt': True,
        'node': False,
        'submodules': ('ai/models',),
        'modules': (
            'tests.test_neural_identity',
            'tests.test_neural_ids',
            'tests.test_rl_collect',
            'tests.test_rl_comparison',
            'tests.test_rl_encode',
            'tests.test_rl_env',
            'tests.test_rl_gallery',
            'tests.test_rl_model',
            'tests.test_rl_permutation',
            'tests.test_rl_recovery',
            'tests.test_rl_search',
            'tests.test_rl_selfplay',
            'tests.test_rl_shadow',
            'tests.test_rl_structured',
            'tests.test_rl_structured_ablations',
            'tests.test_rl_structured_mixture',
            'tests.test_rl_training_state',
            'tests.test_search2',
            'tests.test_search_leaf_round',
            'tests.test_tiers',
        ),
        'expected_skips': {},
    },
    # ai/models is intentionally omitted here: test_ui_setup builds every offered AI level including 'net' when
    # ai/models is checked out, and desktop does not install torch.
    'desktop': {
        'pip': 'requirements',
        'qt': True,
        'node': False,
        'submodules': ('resource/assets', 'games/pokeshark'),
        'modules': (
            'tests.test_beats',
            'tests.test_game_pokeshark',
            'tests.test_game_shutdown',
            'tests.test_login_dialog',
            'tests.test_replay',
            'tests.test_ui_client',
            'tests.test_ui_fx',
            'tests.test_ui_lobby',
            'tests.test_ui_presenter',
            'tests.test_ui_setup',
            'tests.test_ui_setup_parts',
            'tests.test_ui_status',
            'tests.test_ui_switch_slots',
        ),
        'expected_skips': {},
    },
    # Only the web group needs node (test_web_client_js and test_ui_fx_plan); the workflow sets up node explicitly.
    'web': {
        'pip': 'requirements',
        'qt': True,
        'node': True,
        'submodules': ('resource/assets', 'games/pokeshark'),
        'modules': (
            'tests.test_server',
            'tests.test_server_session',
            'tests.test_ui_fx_plan',
            'tests.test_web_client_js',
            'tests.test_web_server',
        ),
        'expected_skips': {},
    },
}


class _DiscoveryLoader(unittest.TestLoader):
    """Follows ``unittest.TestLoader.discover`` without importing test modules (stdlib-safe in plan jobs)."""

    def __init__(self):
        super().__init__()
        self.found = []

    def _find_test_path(self, full_path, pattern, namespace=False):
        basename = os.path.basename(full_path)
        if os.path.isfile(full_path):
            if not VALID_MODULE_NAME.match(basename):
                return None, False
            if not self._match_path(basename, full_path, pattern):
                return None, False
            self.found.append(self._get_name_from_path(full_path))
            return None, False
        if os.path.isdir(full_path):
            if not namespace and not os.path.isfile(os.path.join(full_path, '__init__.py')):
                return None, False
            return None, True
        return None, False


def discover_test_modules(root=ROOT, start_dir='tests', pattern='test*.py'):
    """Return the sorted dotted module names ``python -m unittest discover -s tests -t .`` discovers."""
    root = os.path.abspath(root)
    start = os.path.join(root, start_dir)
    if not os.path.isdir(start):
        raise FileNotFoundError(f'test directory not found: {start}')
    loader = _DiscoveryLoader()
    loader._top_level_dir = root
    list(loader._find_tests(start, pattern))
    return sorted(set(loader.found))


def unpackage_test_files(root=ROOT, start_dir='tests', pattern='test*.py'):
    """Find ``test*.py`` files inside subdirectories of ``tests/`` that lack ``__init__.py``."""
    import fnmatch
    root = os.path.abspath(root)
    start = os.path.join(root, start_dir)
    hidden = []
    for dirpath, dirnames, filenames in os.walk(start):
        dirnames[:] = sorted(d for d in dirnames if d != '__pycache__')
        if dirpath == start:
            continue
        rel_parts = os.path.relpath(dirpath, start).split(os.sep)
        # Check every ancestor package between start and dirpath.
        missing_init = False
        cur = start
        for part in rel_parts:
            cur = os.path.join(cur, part)
            if not os.path.isfile(os.path.join(cur, '__init__.py')):
                missing_init = True
                break
        if missing_init:
            for name in sorted(filenames):
                if VALID_MODULE_NAME.match(name) and fnmatch.fnmatch(name, pattern):
                    hidden.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, '/'))
    return hidden


def check_groups(root=ROOT, groups=GROUPS):
    """Return a list of problems between ``groups`` and ``unittest`` discovery under ``root``."""
    errors = []
    discovered = discover_test_modules(root)
    discovered_set = set(discovered)

    for hidden in unpackage_test_files(root):
        errors.append(f'{hidden} matches test*.py but its directory has no __init__.py (unittest discover skips it)')

    if not groups:
        errors.append('GROUPS is empty')
        return errors

    seen = {}
    for gname, spec in groups.items():
        pip = spec.get('pip')
        if pip not in VALID_PIP:
            errors.append(f'group {gname!r} has unknown pip profile {pip!r}')
        for sub in spec.get('submodules', ()):
            if sub not in VALID_SUBMODULES:
                errors.append(f'group {gname!r} has unknown submodule {sub!r}')
        mods = spec.get('modules', ())
        if not mods:
            errors.append(f'group {gname!r} has no modules')
        mod_set = set(mods)
        for mod in mods:
            if mod in seen:
                errors.append(f'{mod} appears more than once (in {seen[mod]!r} and {gname!r})')
            else:
                seen[mod] = gname
            if mod not in discovered_set:
                errors.append(f'group {gname!r} names {mod}, which unittest discover did not find')
        for tid, reason in spec.get('expected_skips', {}).items():
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f'group {gname!r} expected_skip {tid!r} must have a non-empty reason string')
            if not any(tid.startswith(m + '.') for m in mod_set):
                errors.append(f'group {gname!r} expected_skip {tid!r} does not match any module in that group')

    for mod in sorted(discovered_set - set(seen)):
        errors.append(f'{mod} is in no group')

    return errors


def module_to_group(groups=GROUPS):
    """Map dotted test module name -> group name."""
    return {mod: gname for gname, spec in groups.items() for mod in spec['modules']}


def matrix_entries(groups=GROUPS):
    """Return the GitHub Actions ``strategy.matrix.include`` list."""
    return [
        {
            'group': gname,
            'pip': spec['pip'],
            'qt': bool(spec.get('qt', False)),
            'node': bool(spec.get('node', False)),
            'submodules': ' '.join(spec.get('submodules', ())),
        }
        for gname, spec in groups.items()
    ]


def normalize_repo_path(path):
    """Normalize a repository-relative path to POSIX form without leading './'."""
    text = path.strip().replace('\\', '/')
    while text.startswith('./'):
        text = text[2:]
    return posixpath.normpath(text) if text else ''


def is_doc_path(path):
    """True iff ``path`` is a documentation file (L0)."""
    norm = normalize_repo_path(path)
    if not norm or norm == '.' or norm.startswith('../') or norm.startswith('/'):
        return False
    return norm in DOCS_FILES or norm.startswith('docs/')


def non_doc_paths(paths):
    """Return the subset of ``paths`` that are NOT documentation files."""
    return [p for p in paths if not is_doc_path(p)]


def is_docs_only(paths):
    """True iff ``paths`` is non-empty and every path is strictly documentation."""
    cleaned = [p for p in paths if p and p.strip()]
    return bool(cleaned) and not non_doc_paths(cleaned)


def git_changed_paths(base, head='HEAD', root=ROOT):
    """List paths changed between ``base`` and ``head`` (using two-dot diff against merge/base commit)."""
    out = subprocess.check_output(
        ['git', '-C', root, 'diff', '--name-only', base, head],
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=ROOT, help='repository root (default: parent of tools/)')
    parser.add_argument('--check', action='store_true', help='verify GROUPS against unittest discovery')
    parser.add_argument('--groups', action='store_true', help='list every group, its count, and its environment')
    parser.add_argument('--group', nargs='+', choices=list(GROUPS), metavar='GROUP',
                        help='print dotted module names for the given group(s)')
    parser.add_argument('--matrix', action='store_true', help='print JSON matrix array (runs --check first)')
    parser.add_argument('--group-names', action='store_true', help='print JSON array of group names (runs --check first)')
    parser.add_argument('--docs-only', action='store_true', help='print true iff all changed paths are documentation')
    parser.add_argument('--paths', nargs='*', help='explicit changed paths for --docs-only')
    parser.add_argument('--base', help='base git ref/sha for --docs-only')
    parser.add_argument('--head', default='HEAD', help='head git ref/sha for --docs-only (default: HEAD)')
    parser.add_argument('--why', action='store_true', help='print non-doc paths to stderr when --docs-only is false')
    args = parser.parse_args(argv)

    if args.group:
        for gname in args.group:
            for mod in GROUPS[gname]['modules']:
                print(mod)
        return 0

    if args.docs_only:
        if args.paths is not None:
            paths = args.paths
        elif args.base:
            paths = git_changed_paths(args.base, args.head, root=args.root)
        else:
            parser.error('--docs-only requires --paths or --base')
        result = is_docs_only(paths)
        print('true' if result else 'false')
        if args.why and not result:
            blockers = non_doc_paths(paths)
            if not paths:
                print('docs-only=false: no changed paths detected (falling back to full matrix)', file=sys.stderr)
            else:
                print('docs-only=false due to non-doc paths: ' + ', '.join(blockers[:20]), file=sys.stderr)
        return 0

    if args.matrix or args.group_names:
        errors = check_groups(root=args.root)
        if errors:
            for err in errors:
                print(err, file=sys.stderr)
            return 1
        payload = matrix_entries() if args.matrix else list(GROUPS)
        print(json.dumps(payload, separators=(',', ':')))
        return 0

    if args.check or args.groups:
        errors = check_groups(root=args.root)
        if args.groups or not args.check:
            for gname, spec in GROUPS.items():
                parts = [f"pip={spec['pip']}"]
                if spec['qt']:
                    parts.append('qt')
                if spec['node']:
                    parts.append('node')
                if spec['submodules']:
                    parts.append('submodules=' + ','.join(spec['submodules']))
                if spec['expected_skips']:
                    parts.append(f"expected_skips={len(spec['expected_skips'])}")
                print(f"{gname:<8} {len(spec['modules']):>2} modules  ({'; '.join(parts)})")
        if errors:
            for err in errors:
                print('ERROR: ' + err, file=sys.stderr)
            return 1
        if args.check:
            print(f'OK: {sum(len(s["modules"]) for s in GROUPS.values())} modules in {len(GROUPS)} groups')
        return 0

    parser.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
