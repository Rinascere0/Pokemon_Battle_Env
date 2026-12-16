"""Which test modules a change can reach (advisory; the CI still runs the full matrix on every PR).

    python tools/pick_tests.py --base origin/master     # what this branch changed since it left master
    python tools/pick_tests.py --working-tree           # what is not committed yet
    python tools/pick_tests.py --paths web/app.js tests/fixtures.py --why

A test module is picked when its import closure holds a changed Python file (every ``import`` and
``from ... import`` counts, in a function too: the choice has to be safe), or when a rule says a test
reads the changed file without importing it (the scripts of the page, the assets, the entry points,
the data files of the tests).  Some paths reach every test: the engine, the session, the net protocol
and the shared fixtures of ``tests/fixtures.py`` -- whatever most of the suite is written on.  A
changed test module picks itself as well.  A file that is neither a module of the repository nor
anything a rule names reaches every test too, and is said so -- a rule is added for it rather than a
change going untested.  A Python file that nothing imports yet reaches nothing: whatever will run it
is in the same change, and that file's change picks the test.  A path deleted from the tree reaches
every test as well: what its importers do now is exactly what needs running, and the tree no longer
says who they are (git says which paths a change deleted; a path named by ``--paths`` is taken at its
word and treated as a file that will exist).

The groups are the workflow's own: ``tools/test_groups.py`` is the single source of truth and this
tool does not copy it.

    python tools/pick_tests.py --groups            # every group with its modules
    python tools/pick_tests.py --group engine web  # the modules of a group, one a line
    python tools/pick_tests.py --check             # exit 1 when the group registry is wrong

Standard library only.  The answer is on stdout, one module a line or ``all``.  Exit status 0 always
(except ``--check``): whether the tests pass is for the test runner to say.
"""
import argparse
import ast
import fnmatch
import os
import subprocess
import sys
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {'.git', '__pycache__', 'resource', 'build', 'dist', '.idea', 'node_modules', 'games'}

try:
    from tools import test_groups        # imported as a module of the repository
except ImportError:                      # run as a script: python tools/pick_tests.py
    import test_groups

T = 'tests.'                              # how a module is named on the command line of the runner

# What reaches every test, whatever else changed: the engine and what it is written on, the session
# every local and online battle goes through, the protocol both clients speak, the shared fixtures,
# the tables and the teams every test reads, the group registry and the runner the workflow executes.
# ``net/`` is spelled file by file since stage 6d (2026-12-15) put the game server there: ``net/server.py``
# is reached by the tests that import it, as ``net/server.py`` was; the two ends' entries (``app/``)
# are reached by import as well.
EVERYTHING = ('engine/', 'session/',
              'net/protocol.py', 'net/ids.py', 'net/__init__.py',
              'ai/players.py',
              'ai/legacy/', 'data/', 'team/',
              'tests/fixtures.py', 'tools/test_groups.py', 'tools/run_tests.py',
              'requirements.txt', '.python-version', '.github/')
# What reaches no test: documentation (level L0 of docs/agent_docs/ACCEPTANCE.md).
NOTHING = ('docs/', '*.md', '.gitignore', '.gitattributes', '.idea/')
# Files that no module imports and tests read anyway: pattern -> the modules that read them.
ASSETS = tuple(T + name for name in (
    'test_anim_import', 'test_beats', 'test_ui_client', 'test_ui_fx', 'test_ui_lobby', 'test_ui_setup_parts',
    'test_web_client_js', 'test_web_server'))
READ_BY = {
    'web/*': (T + 'test_ui_fx_plan', T + 'test_web_client_js', T + 'test_web_server'),
    'resource/assets': ASSETS,                 # the submodule's pointer, and what is under it
    'resource/assets/*': ASSETS,
    '.gitmodules': ASSETS,
    'app/__main__.py': (T + 'test_ui_client', T + 'test_ui_lobby'),   # python -m app: no import names it
    # the entries themselves, under app/ since stage 6d (2026-12-15); the two rows above are their root launchers
    'app/run.py': (T + 'test_ui_client', T + 'test_ui_lobby'),
    'app/serve.py': (T + 'test_web_server',),
    'tests/presenter_*': (T + 'test_ui_presenter',),   # the fixture's name is built, not spelled out
}


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, '/')


def py_files():
    for where, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if name.endswith('.py'):
                yield os.path.join(where, name)


def module_of(path):
    parts = rel(path)[:-3].split('/')
    return parts[:-1] if parts[-1] == '__init__' else parts


def file_of(parts):
    base = os.path.join(ROOT, *parts)
    if os.path.isfile(base + '.py'):
        return base + '.py'
    if os.path.isfile(os.path.join(base, '__init__.py')):
        return os.path.join(base, '__init__.py')
    return None


def package_inits(parts):
    """``__init__.py`` of every package on the way to ``parts``: it runs when the module is imported."""
    for i in range(1, len(parts)):
        path = os.path.join(ROOT, *parts[:i], '__init__.py')
        if os.path.isfile(path):
            yield path


def imports_of(path):
    """The files of the repository that ``path`` imports."""
    package = module_of(path)[:-1] if os.path.basename(path) != '__init__.py' else module_of(path)
    out = set()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', SyntaxWarning)       # only the tree is read
        tree = ast.parse(open(path, encoding='utf-8').read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets = [alias.name.split('.') for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:                                      # from . import x, from ..y import z
                base = package[:len(package) - (node.level - 1)] if node.level > 1 else package
                parts = base + (node.module.split('.') if node.module else [])
            else:
                parts = (node.module or '').split('.') if node.module else []
            targets = [parts] + [parts + [alias.name] for alias in node.names]
        else:
            continue
        for parts in targets:
            for init in package_inits(parts):
                out.add(rel(init))
            target = file_of(parts)
            if target:
                out.add(rel(target))
    out.discard(rel(path))
    return out


def matches(path, pattern):
    if pattern.endswith('/'):
        return path.startswith(pattern)
    if pattern.startswith('*.'):
        return path.endswith(pattern[1:]) and '/' not in path
    return fnmatch.fnmatchcase(path, pattern)


def dotted(test):
    return test[:-3].replace('/', '.')


def git_status_paths(base=None):
    """(changed paths against ``base`` or the working tree, the set of deleted ones)."""
    def git(*words):
        return subprocess.run(['git', '-C', ROOT] + list(words), capture_output=True, text=True,
                              check=True).stdout
    deleted, paths = set(), []
    if base is None:
        diff = git('diff', '--name-status', 'HEAD')
        others = git('ls-files', '--others', '--exclude-standard')
        for line in diff.splitlines():
            status, _, path = line.partition('\t')
            paths.append(path.strip())
            if status.startswith('D'):
                deleted.add(path.strip())
        paths.extend(line.strip() for line in others.splitlines() if line.strip())
    else:
        diff = git('diff', '--name-status', base + '...HEAD')
        for line in diff.splitlines():
            status, _, path = line.partition('\t')
            paths.append(path.strip())
            if status.startswith('D'):
                deleted.add(path.strip())
    return [p for p in paths if p], deleted


_GRAPH = None


def graph():
    """file -> the files of the repository it imports, every ``.py`` of the repository; built once."""
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = {f: imports_of(os.path.join(ROOT, f)) for f in (rel(p) for p in py_files())}
    return _GRAPH


def reached_by(path):
    """The test modules whose import closure holds ``path`` (a changed test module holds itself)."""
    files = sorted(graph())
    out = set()
    for test in (f for f in files if f.startswith('tests/test_')):
        seen, stack = {test}, [test]
        while stack:
            for edge in graph().get(stack.pop(), ()):
                if edge not in seen:
                    seen.add(edge)
                    stack.append(edge)
        if path in seen:
            out.add(dotted(test))
    return sorted(out)


def data_readers(name):
    """The test modules whose text names a data file under ``tests/`` (the literal spellings)."""
    out = []
    for f in sorted(graph()):
        if not (f.startswith('tests/test_') and f.count('/') == 1):
            continue
        if name in open(os.path.join(ROOT, f), encoding='utf-8').read():
            out.append(dotted(f))
    return out


def pick(paths, deleted=(), everything_at=60):
    """(the modules to run, why each was picked, the paths no rule knows, the paths that reach every test).

    ``everything_at``: when the paths reach that many modules by imports alone, every test is picked:
    what most of the suite is written on makes the enumeration longer than the run.
    """
    files = sorted(graph())
    tests = [f for f in files if f.startswith('tests/test_')]
    data_of_tests = {}
    for name in sorted(os.listdir(os.path.join(ROOT, 'tests'))):
        if not name.endswith('.py'):
            data_of_tests['tests/' + name] = data_readers(name)

    picked, why, unknown, everything = [], {}, [], []
    for path in sorted(set(paths)):
        gone = path in deleted
        if any(matches(path, pattern) for pattern in NOTHING):
            continue
        here = None
        if gone:
            everything.append(path)                 # deleted from the tree: run everything
        elif any(matches(path, pattern) for pattern in EVERYTHING):
            everything.append(path)
        else:
            if path in data_of_tests:
                here = data_of_tests[path]
            else:
                for pattern, modules in READ_BY.items():
                    if matches(path, pattern):
                        here = list(modules)
                        break
            if here is None and (path.endswith('.py') or path.startswith('tests/')):
                here = reached_by(path)             # a module, a test, a helper: who imports it
                if path.startswith('tests/') and not path.endswith('.py') and not here:
                    here = None                     # a data file of the tests no test names: say so, run all
            if here is None:
                unknown.append(path)                # a file of the repository no rule knows
        for module in here or ():
            if module not in picked:
                picked.append(module)
            why.setdefault(module, []).append(path)
    by_imports = len(picked)
    if everything or unknown or by_imports >= everything_at:
        for test in tests:
            if dotted(test) not in picked:
                picked.append(dotted(test))
    return picked, why, unknown, everything


def test_modules():
    return [dotted(f) for f in sorted(graph()) if f.startswith('tests/test_')]


def groups_check():
    """The registry's own check (``tools/test_groups.py`` is the single source of truth)."""
    return test_groups.check_groups(ROOT)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', default=None, help="the branch this one is compared with, e.g. origin/master")
    parser.add_argument('--working-tree', action='store_true', help='what is not committed yet, against HEAD')
    parser.add_argument('--paths', nargs='*', help='these changed paths, instead of asking git')
    parser.add_argument('--why', action='store_true', help='say which changed path picked each module')
    parser.add_argument('--group', nargs='+', choices=list(test_groups.GROUPS), metavar='GROUP',
                        help='the modules of these groups of the workflow, one a line (what a job runs)')
    parser.add_argument('--groups', action='store_true', help='every group: its modules and what its job prepares')
    parser.add_argument('--check', action='store_true', help='exit 1 when the group registry disagrees with discovery')
    args = parser.parse_args(argv)
    if not os.path.isdir(os.path.join(ROOT, 'tests')):
        sys.exit('run it from a checkout of the repository')
    if args.group:
        for name in args.group:
            for module in test_groups.GROUPS[name]['modules']:
                print(module)
        return 0
    if args.groups or args.check:
        wrong = groups_check()
        for name, spec in test_groups.GROUPS.items():
            what = (['Qt'] if spec.get('qt') else []) + ([spec['pip']] if spec['pip'] != 'none' else []) \
                + (['node'] if spec.get('node') else []) \
                + (['submodules: ' + ' '.join(spec['submodules'])] if spec.get('submodules') else [])
            print('%-8s %2d modules  prepares: %s' % (name, len(spec['modules']), ', '.join(what) or 'nothing'))
        for line in wrong:
            print(line, file=sys.stderr)
        return 1 if wrong else 0
    if args.paths is not None:
        paths, deleted = list(args.paths), []
    elif args.working_tree:
        paths, deleted = git_status_paths(base=None)
    else:
        paths, deleted = git_status_paths(base=args.base or 'origin/master')
    picked, why, unknown, everything = pick(paths, deleted=deleted)
    if args.why:
        for module in picked:
            cause = why.get(module) or everything + (['no rule for ' + p for p in unknown] if unknown else [])
            print('%s  <-  %s' % (module, ', '.join(cause)))
        for path in unknown:
            print('no rule for %s: every test is picked' % path, file=sys.stderr)
    else:
        for module in picked:
            print(module)
    return 0


if __name__ == '__main__':
    sys.exit(main())
