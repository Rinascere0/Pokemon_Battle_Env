"""Documentation checks for docs-only pull requests and L0 validation.

    python tools/check_docs.py
    python tools/check_docs.py --changed docs/README.md docs/plans/TESTS_OVERHAUL.md

Checks:
1. ``tools/test_groups.py --check`` passes (no ungrouped test modules).
2. Root directory contains no Markdown files besides ``README.md`` and ``CLAUDE.md``.
3. Every Markdown file directly under ``docs/`` or ``docs/plans/`` (except ``docs/README.md``) is referenced in
   ``docs/README.md``.
4. Relative Markdown links resolve to existing files or directories inside the repository (in-repo links are
   checked across all Markdown files; if ``--changed`` is given, changed Markdown files may not introduce new
   relative links escaping the repository root).

Standard library only.
"""
import argparse
import os
import posixpath
import re
import sys
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import test_groups  # noqa: E402

ALLOWED_ROOT_MDS = frozenset(('README.md', 'CLAUDE.md'))
SKIP_DIRS = frozenset(('.git', '__pycache__', 'build', 'dist', 'node_modules', 'temp'))
SKIP_SUBMODULES = frozenset(('resource/assets', 'games/pokeshark', 'ai/models'))
LINK_RE = re.compile(r'!?\[[^\]]*\]\(([^)]+)\)')
EXTERNAL_PREFIXES = ('http://', 'https://', 'mailto:', '#')


def iter_markdown_files(root=ROOT):
    """Yield sorted repository-relative POSIX paths to all tracked/workspace ``.md`` files."""
    found = []
    root = os.path.abspath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, '/')
        kept = []
        for d in sorted(dirnames):
            if d in SKIP_DIRS:
                continue
            sub_rel = d if rel_dir == '.' else f'{rel_dir}/{d}'
            if sub_rel in SKIP_SUBMODULES:
                continue
            kept.append(d)
        dirnames[:] = kept
        for name in sorted(filenames):
            if name.endswith('.md'):
                rel = name if rel_dir == '.' else f'{rel_dir}/{name}'
                found.append(rel)
    return sorted(found)


def iter_relative_links(text):
    """Yield ``(lineno, raw_target)`` for non-external Markdown links outside code fences and inline code."""
    in_fence = False
    fence_char = None
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith('```') or stripped.startswith('~~~'):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
            elif marker[0] == fence_char:
                in_fence = False
                fence_char = None
            continue
        if in_fence:
            continue
        clean = re.sub(r'`[^`]*`', '', line)
        for match in LINK_RE.finditer(clean):
            raw = match.group(1).strip()
            if not raw or raw.startswith(EXTERNAL_PREFIXES):
                continue
            # Strip optional Markdown link title: (path "title")
            if ' ' in raw and (raw.endswith('"') or raw.endswith("'")):
                raw = raw.split(' ', 1)[0]
            yield lineno, raw


def check_docs(root=ROOT, changed=None, check_test_groups=True):
    """Return ``(errors, stats)`` after validating documentation under ``root``."""
    root = os.path.abspath(root)
    errors = []
    changed_set = {test_groups.normalize_repo_path(p) for p in (changed or ()) if p and p.strip()}

    if check_test_groups and os.path.isdir(os.path.join(root, 'tests')):
        errors.extend(test_groups.check_groups(root=root))

    # 1. Root markdown rule
    for name in sorted(os.listdir(root)):
        if name.endswith('.md') and os.path.isfile(os.path.join(root, name)) and name not in ALLOWED_ROOT_MDS:
            errors.append(f'unexpected root Markdown file {name} (only README.md and CLAUDE.md belong at root)')

    # 2. docs/README.md index rule
    docs_readme_path = os.path.join(root, 'docs', 'README.md')
    md_files = iter_markdown_files(root)
    if os.path.isfile(docs_readme_path):
        docs_readme = open(docs_readme_path, encoding='utf-8').read()
        for rel in md_files:
            if not rel.startswith('docs/') or rel == 'docs/README.md':
                continue
            if rel.startswith(('docs/ai/', 'docs/agent_docs/')):
                continue
            doc_rel = rel[len('docs/'):]
            if doc_rel not in docs_readme:
                errors.append(f'{rel} is not listed in docs/README.md')

    # 3. Relative link checks
    links_checked = 0
    for rel in md_files:
        full = os.path.join(root, rel)
        text = open(full, encoding='utf-8').read()
        base_dir = posixpath.dirname(rel)
        for lineno, raw in iter_relative_links(text):
            target = unquote(raw.split('#', 1)[0]).strip()
            if not target:
                continue
            links_checked += 1
            resolved = posixpath.normpath(posixpath.join(base_dir, target)) if base_dir else posixpath.normpath(target)
            if resolved == '..' or resolved.startswith('../'):
                if rel in changed_set:
                    errors.append(f'{rel}:{lineno}: relative link escapes repository root: {raw}')
                continue
            if resolved == '.':
                continue
            target_path = os.path.join(root, *resolved.split('/'))
            if not os.path.exists(target_path):
                errors.append(f'{rel}:{lineno}: broken relative link {raw!r} (resolved {resolved!r})')

    stats = {'markdown_files': len(md_files), 'links_checked': links_checked}
    return errors, stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=ROOT, help='repository root')
    parser.add_argument('--changed', nargs='*', default=None, help='changed repo-relative paths in this PR')
    parser.add_argument('--base', help='base git ref/sha for computing changed paths')
    parser.add_argument('--head', default='HEAD', help='head git ref/sha for --base (default: HEAD)')
    parser.add_argument('--no-group-check', action='store_true', help='skip tools/test_groups.py --check')
    args = parser.parse_args(argv)

    if args.changed is not None:
        changed = args.changed
    elif args.base:
        changed = test_groups.git_changed_paths(args.base, args.head, root=args.root)
    else:
        changed = []

    errors, stats = check_docs(root=args.root, changed=changed, check_test_groups=not args.no_group_check)
    if errors:
        for err in errors:
            print('ERROR: ' + err, file=sys.stderr)
        print(
            f"FAILED: {len(errors)} documentation error(s) "
            f"({stats['markdown_files']} files, {stats['links_checked']} links checked)",
            file=sys.stderr,
        )
        return 1
    print(f"OK: {stats['markdown_files']} Markdown files, {stats['links_checked']} relative links verified")
    return 0


if __name__ == '__main__':
    sys.exit(main())
