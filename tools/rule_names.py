#!/usr/bin/env python3
"""Where the rule code compares by NAME (stage 5 of the refactor, batch 5a): the inventory the plan of stage 5 works
with (docs/plans/STAGE5_RULES.md, sections 2.2 and 3.7).

The code of a tree is read with Python's own parser; only the data tables are imported, nothing of the engine is
run.  A SITE is one place where a name of the game (an ability, an item, a move, a field state, a status, a volatile
status, a species, a type) is compared with something, looked for in a literal of names, or read as the key of a
lookup (``vstatus['taunt']``, ``pkm.vstatus.get('leechseed')``); a TABLE is a literal of such names assigned to a
name (the tables of engine/ids.py, the lists inside functions), and every place the name is read is a use of it.

Each site says what it compares (``expr``) and what that is (``roots``: the attribute chains it comes from, aliases
followed inside the function: ``ability = pkm.ability`` makes ``ability == 'Intimidate'`` a comparison of an
ability), its class, the names, and -- when the comparison is the test of an ``if`` -- the first line of the body
and of the ``else``.  A test joined by ``or`` is marked ``weak``: its body may run because of another half.

A site also says what to watch to know whether it ran with the name at hand (``probes``): the place of the
expression whose VALUE says what was compared (the ability a Pokemon had when the code asked about one), the place
of the whole comparison when the name stands on the left of an ``in`` (its result says whether the name was there),
of a lookup (its result says whether the key was there), or of what a key is written into (``vstatus['x'] = ...``).
``tools/rule_coverage.py`` wraps those places and counts what they saw.

    python tools/rule_names.py <tree> [--json <file>] [--name <Name>] [--class ability,item,...] [--scope rule|all]

Without --json the summary is printed: sites by class and file for the rule code (``engine/`` -- ``engine/pokemon.py``, ``engine/env.py`` and
``engine/utils.py`` are in the package since stage 6a -- and engine/ids.py, engine/queries.py), and with --scope all for the AI's code too.
"""
import argparse
import ast
import collections
import json
import os
import re
import sys

RULE = ('engine/', 'main/player.py', 'engine/ids.py', 'engine/queries.py',
        'data/teams.py')
AI = ('ai/', 'ai/legacy/tool.py', 'ai/legacy/tool2.py', 'engine/views.py')
LOOKUPS = ('get', 'pop', 'setdefault')
ENDS = collections.OrderedDict([                 # the end of an attribute chain -> the class of what it holds
    ('current_ability', 'ability'), ('base_ability', 'ability'), ('ability', 'ability'),
    ('base_item', 'item'), ('item', 'item'),
    ('weather', 'weather'), ('terrain', 'terrain'), ('status', 'status'), ('vstatus', 'volatile'),
    ('sidecond', 'field'), ('sideconds', 'field'), ('slotcond', 'field'), ('slotconds', 'field'), ('pseudo_weather', 'field'),
    ('attr', 'type'), ('types', 'type'), ('type', 'type'),
])
STATES = ('volatile', 'weather', 'terrain', 'status', 'field')
STRONG = ('ability', 'item', 'volatile', 'weather', 'terrain', 'status', 'field', 'move')
ORDER = ('ability', 'item', 'volatile', 'status', 'weather', 'terrain', 'field', 'move', 'species', 'type')
MOVE_BASES = ('move', 'mv', 'sk', 'm', 'moves', 'move_info', 'move_infos', 'last_move', 'used_move', 'the_move')
VALUE, RESULT, WRITTEN = 'v', 'r', 'b'            # what a probe watches: a value, the result of a test or lookup, a write
AMBIGUOUS = object()                             # a name that two files give different tables


def scope_of(rel):
    if rel.startswith(RULE):
        return 'rule'
    return 'ai' if rel.startswith(AI) else 'ui'


def chain(node):
    """`a.b['c'](d).e` for a chain of Name, Attribute, Subscript and Call nodes; None for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = chain(node.value)
        return base + '.' + node.attr if base else None
    if isinstance(node, ast.Subscript):
        base = chain(node.value)
        if base is None:
            return None
        part = node.slice
        if isinstance(part, ast.Constant) and isinstance(part.value, str):
            return base + '[' + repr(part.value) + ']'
        if isinstance(part, ast.Name):
            return base + '[' + part.id + ']'
        if isinstance(part, ast.Constant) and type(part.value) is int:
            return base + '[' + str(part.value) + ']'
        return None
    if isinstance(node, ast.Call):
        base = chain(node.func)
        return base + '()' if base else None
    return None


def literal_names(node):
    """The string constants of a tuple, a list, a set, and of a dict its keys and its values of strings; None when
    it is none of these."""
    if isinstance(node, (ast.Tuple, ast.Set, ast.List)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    if isinstance(node, ast.Dict):
        return [e.value for e in list(node.keys) + list(node.values)
                if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return None


def is_literal(node):
    """The side of a comparison that is a constant or a literal of names: a tuple, a list or a set whose every element
    is a string, a dict whose every key is one.  ``[user.ability, target.ability]`` is an expression, not a literal."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.Tuple, ast.Set, ast.List)):
        return all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(isinstance(key, ast.Constant) and isinstance(key.value, str) for key in node.keys)
    return False


def span(node):
    """Where a node is in its file, as the patcher of tools/rule_coverage.py wants it: [line, column, end line,
    end column]; the columns count bytes of the line, as Python's parser counts them."""
    return [node.lineno, node.col_offset, node.end_lineno, node.end_col_offset]


def scope_map(module):
    """For every line: (the name of the innermost function, ``Class.function`` or ``(module)``; the function node)."""
    where = {}

    def visit(node, name, func):
        for child in ast.iter_child_nodes(node):
            if not hasattr(child, 'lineno'):          # contexts and operators have no place of their own
                continue
            here, own = name, func
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                here = (name + '.' if name else '') + child.name
                own = child
            elif isinstance(child, ast.ClassDef):
                here = child.name
            if own is child:
                for line in range(child.lineno, (child.end_lineno or child.lineno) + 1):
                    where[line] = (here, child)
            else:
                where.setdefault(child.lineno, (name, func))
            visit(child, here, own)
    visit(module, '', None)
    return where


def aliases_of(func):
    """{local name: {root chains}} of a function: every simple name it is given an attribute chain by, and its
    parameters whose name says what they hold."""
    found = collections.defaultdict(set)
    if func is None:
        return found
    args = getattr(func, 'args', None)
    if args is not None:
        for a in list(args.args) + list(args.kwonlyargs) + list(getattr(args, 'posonlyargs', [])):
            if a.arg in ('ability', 'item', 'sk_name', 'move_name', 'weather', 'terrain', 'attr'):
                found[a.arg].add('(' + a.arg + ')')
    for node in ast.walk(func):
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            targets, value = [node.target], node.iter
        elif isinstance(node, ast.comprehension):
            targets, value = [node.target], node.iter
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            targets = [node.optional_vars]
        for target in targets:
            names = [target] if isinstance(target, ast.Name) else (
                [e for e in target.elts if isinstance(e, ast.Name)] if isinstance(target, ast.Tuple) else [])
            roots = set()
            for part in (value.elts if isinstance(value, ast.Tuple) else [value] if value is not None else []):
                got = chain(part)
                if got is not None:
                    roots.add(got)
            for name in names:
                found[name.id].update(roots)
    return found


def class_of_chain(text):
    """The class of what an attribute chain holds, from its end; None when the end says nothing."""
    while text and text.endswith(']'):                 # a lookup: the class is that of what is looked into
        text = text[:text.rfind('[')]
    if not text:
        return None
    end = re.split(r'[.\[(]', text)[-1]
    if end in ENDS:
        return ENDS[end]
    if end == 'name':
        last = re.split(r'[.\[(]', text[:-5])[-1]
        if last in MOVE_BASES or last.endswith('move_infos'):
            return 'move'
    return None


def name_classes(text, tables):
    """The classes a string is a name of, by the tables of names of the game."""
    return sorted(kind for kind, names in tables.items() if text in names)


def read_source(tree, rel):
    path = os.path.join(tree, rel)
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def tables_in(module, tables):
    """[(name, [the names of its literal])] of every assignment of a literal of names in a module, at the top level
    or in a function."""
    found = []
    for node in ast.walk(module):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
            continue
        got = literal_names(node.value)
        if not got or len(got) < 2 or not any(name_classes(name, tables) for name in got):
            continue
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
            for one in (target.elts if isinstance(target, ast.Tuple) else [target]):
                if isinstance(one, ast.Name):
                    found.append((one.id, got))
    return found


def shared_tables(tree, files, tables):
    """``{name: [names]}`` of the tables defined at the top level of a file, when every file that assigns the name
    at the top level gives it the same literal of names: the tables of engine/ids.py are imported under their own
    name, and a use of one in another file is a use of the table.  A name that is given anything else anywhere (another
    table, or a plain value) is left out."""
    found = {}
    aliases = []
    for rel in files:
        source = read_source(tree, rel)
        if source is None:
            continue
        module = ast.parse(source, rel)
        for node in module.body:
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.asname and alias.asname != alias.name:
                        aliases.append((alias.name, alias.asname))
                continue
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            got = literal_names(node.value) if node.value is not None else None
            if not got or len(got) < 2 or not any(name_classes(name, tables) for name in got):
                got = None
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                for one in (target.elts if isinstance(target, ast.Tuple) else [target]):
                    if isinstance(one, ast.Name):
                        if one.id in found and found[one.id] is not AMBIGUOUS and (got is None or set(found[one.id]) != set(got)):
                            found[one.id] = AMBIGUOUS              # another table, or no table of names, somewhere
                        else:
                            found.setdefault(one.id, got if got is not None else AMBIGUOUS)
    for src_name, dst_name in aliases:
        got = found.get(src_name)
        if got is not None and got is not AMBIGUOUS:
            if dst_name in found and found[dst_name] is not AMBIGUOUS and set(found[dst_name]) != set(got):
                found[dst_name] = AMBIGUOUS
            else:
                found.setdefault(dst_name, got)
    return found


def scan(tree, files, tables):
    sites = []
    shared = shared_tables(tree, files, tables)
    for rel in files:
        source = read_source(tree, rel)
        if source is None:
            continue
        module = ast.parse(source, rel)
        where = scope_map(module)
        cache = {}
        own = {name for name, _ in tables_in(module, tables)}       # the tables this file defines, wherever it does
        # the tables of other files are known from the start; one this file defines is known from its definition on
        table_names = {name: got for name, got in shared.items() if got is not AMBIGUOUS and name not in own}
        consumed = set()                        # the table names a site recorded here already stands for

        def aliases(func):
            if func not in cache:
                cache[func] = aliases_of(func)
            return cache[func]

        def roots_of(node, func):
            """{chain} an expression comes from: itself when it is a chain, the chains of its alias otherwise."""
            got = chain(node)
            if got is not None:
                return {got}
            if isinstance(node, ast.Name):
                return set(aliases(func).get(node.id, ()))
            return set()

        def record(node, kind, expr, roots, names, ops, test, probes):
            """One site; nothing when no name is a name of the game (a key of a record, the kind of an event...)."""
            held = {class_of_chain(root) for root in roots} - {None}
            by_name = set()
            for name in names:
                by_name.update(name_classes(name, tables))
            # what the chain holds counts when its names are known to be of that class, or when it holds a state of
            # the battle (a move's name may be misspelt, a volatile status has no table of its own)
            cls = next((c for c in ORDER if c in held and (c in by_name or c in STRONG)), None)
            # by the names alone: the class of the first of them, when the others agree with it
            first = set(name_classes(names[0], tables)) if names else set()
            cls = cls or next((c for c in ORDER if c in by_name and c in first), None)
            cls = cls or next((c for c in ORDER if c in by_name), None)
            if cls is None:
                return
            here, _ = where.get(node.lineno, ('(module)', None))
            owner, body, els, weak = test or ('expr', None, None, False)
            sites.append({
                'file': rel, 'line': node.lineno, 'function': here or '(module)', 'scope': scope_of(rel),
                'kind': kind, 'class': cls, 'expr': ' '.join(expr.split())[:120],
                'roots': sorted(roots), 'names': sorted(set(names)), 'unknown': sorted(n for n in names if not name_classes(n, tables)),
                'ops': ops, 'owner': owner, 'body': body, 'else': els, 'weak': weak, 'probes': probes,
            })

        def visit(node, test):
            """test: (owner, first line of the body, first line of the else, weak) while inside a test."""
            for field, value in ast.iter_fields(node):
                for item in (value if isinstance(value, list) else [value]):
                    if not isinstance(item, ast.AST) or not hasattr(item, 'lineno'):
                        continue
                    inner = test
                    if isinstance(node, ast.If) and field == 'test':
                        inner = ('if', node.body[0].lineno if node.body else None,
                                 node.orelse[0].lineno if node.orelse else None, False)
                    elif isinstance(node, ast.While) and field == 'test':
                        inner = ('while', node.body[0].lineno if node.body else None, None, False)
                    elif isinstance(node, ast.IfExp) and field == 'test':
                        inner = ('ifexp', node.lineno, node.lineno, False)
                    elif isinstance(node, ast.comprehension) and field == 'ifs':
                        inner = ('comprehension', item.lineno, None, False)
                    elif isinstance(node, ast.Assert) and field == 'test':
                        inner = ('assert', node.lineno, None, False)
                    elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and test is not None:
                        inner = (test[0], test[1], test[2], True)
                    _, func = where.get(item.lineno, ('', None))
                    table = isinstance(item, ast.Name) and item.id in table_names
                    if isinstance(item, ast.Compare):
                        sides = [item.left] + list(item.comparators)
                        consts = [s.value for s in sides if isinstance(s, ast.Constant) and isinstance(s.value, str)]
                        in_names, exprs, roots, tables_here = [], [], set(), []
                        for side in sides:
                            if isinstance(side, ast.Name) and side.id in table_names:
                                tables_here.append(side.id)
                            elif is_literal(side):
                                in_names.extend(literal_names(side) or [])
                            else:
                                exprs.append(side)
                                roots |= roots_of(side, func)
                        ops = ','.join(type(o).__name__ for o in item.ops)
                        text = ' '.join(ast.get_source_segment(source, s) or '' for s in sides)
                        container = list(consts or in_names)
                        if tables_here and not exprs:             # `'Protect' in protect_moves`: the table is the literal
                            container += sorted(set().union(*(set(table_names[t]) for t in tables_here)))
                        if container:
                            # the name on the left of an ``in``: the result of the whole test says whether it was there
                            probes = ([[RESULT] + span(item)] if is_literal(item.left) and exprs
                                       else [[VALUE] + span(s) for s in exprs])
                            consumed.update(id(s) for s in sides if isinstance(s, ast.Name) and s.id in table_names)
                            record(item, 'compare', text, roots, container, ops, inner, probes)
                        elif tables_here:
                            names = sorted(set().union(*(set(table_names[t]) for t in tables_here)))
                            consumed.update(id(s) for s in sides if isinstance(s, ast.Name) and s.id in table_names)
                            record(item, 'table-use', text, roots, names, ops, inner, [[VALUE] + span(s) for s in exprs])
                    elif isinstance(item, ast.Call) and isinstance(item.func, ast.Attribute) and item.func.attr in LOOKUPS:
                        base = chain(item.func.value)
                        plain = base is not None and "['" not in base      # `x['Wish'].get('turn')` is one lookup, of 'Wish'
                        keys = [a.value for a in item.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                        key_roots = set()
                        for a in item.args:
                            if not isinstance(a, ast.Constant):
                                key_roots |= roots_of(a, func)
                        if plain and keys and (any(name_classes(k, tables) for k in keys) or class_of_chain(base) in STATES):
                            record(item, 'lookup', ast.get_source_segment(source, item) or '', {base}, keys, 'key', inner,
                                   [[RESULT] + span(item)])
                        elif base is not None and not keys and item.args and key_roots and (
                                class_of_chain(base) in STATES or any(class_of_chain(r) for r in key_roots)):
                            record(item, 'lookup', ast.get_source_segment(source, item) or '', {base} | key_roots, [], 'key', inner,
                                   [[VALUE] + span(item.args[0])])
                        elif base in table_names and item.args and not isinstance(item.args[0], ast.Constant):
                            # a table asked by a key: ``TURNED_AWAY_BY.get(sk_type, ())``
                            consumed.add(id(item.func.value))
                            record(item, 'table-use', ast.get_source_segment(source, item) or '',
                                   roots_of(item.args[0], func), table_names[base], 'key', inner, [[VALUE] + span(item.args[0])])
                    elif isinstance(item, ast.Subscript):
                        base = chain(item.value)
                        if base is not None and "['" not in base and isinstance(item.slice, ast.Constant) \
                                and isinstance(item.slice.value, str) and (
                                class_of_chain(base) in STATES or name_classes(item.slice.value, tables)):
                            # a key read (its result says whether the key was there), or written: what it is written into is watched
                            probes = [[WRITTEN] + span(item.value)] if not isinstance(item.ctx, ast.Load) else [[RESULT] + span(item)]
                            record(item, 'lookup', ast.get_source_segment(source, item) or '', {base}, [item.slice.value], 'key',
                                   inner, probes)
                        elif base is not None and base in table_names and not isinstance(item.slice, ast.Constant):
                            # a table read by a key: the key is watched against the names of the table
                            consumed.add(id(item.value))
                            record(item, 'table-use', ast.get_source_segment(source, item) or '',
                                   {base} | roots_of(item.slice, func), table_names[base], 'key', inner,
                                   [[VALUE] + span(item.slice)])
                    elif table and isinstance(item.ctx, ast.Load) and id(item) not in consumed:
                        record(item, 'table-use', item.id, {item.id}, table_names[item.id], 'read', inner, [])
                    elif isinstance(item, (ast.Assign, ast.AnnAssign)) and item.value is not None:
                        got = literal_names(item.value)
                        if got and len(got) >= 2 and any(name_classes(name, tables) for name in got):
                            for target in (item.targets if isinstance(item, ast.Assign) else [item.target]):
                                for t in (target.elts if isinstance(target, ast.Tuple) else [target]):
                                    if isinstance(t, ast.Name):
                                        table_names[t.id] = got
                            record(item, 'table', ' = '.join(ast.get_source_segment(source, t) or ''
                                                             for t in (item.targets if isinstance(item, ast.Assign) else [item.target])),
                                   set(), got, 'define', inner, [])
                    visit(item, inner if inner is not test else test)
        visit(module, None)
    return sites


def tables_of_names(tree):
    """{class: set of names}: the moves of the move table, the abilities and the species of the pokedex, the items of
    the item table when data/items.py is there, the types."""
    sys.path.insert(0, os.path.abspath(tree))
    out = collections.defaultdict(set)
    from data.moves import Moves
    out['move'] = {row['name'] for row in Moves.values() if isinstance(row, dict) and isinstance(row.get('name'), str)}
    from data.pokedex import pokedex
    for entry in pokedex.values():
        if not isinstance(entry, dict):
            continue
        if isinstance(entry.get('name'), str):
            out['species'].add(entry['name'])
        abilities = entry.get('abilities')
        if isinstance(abilities, dict):
            out['ability'].update(a for a in abilities.values() if isinstance(a, str))
    try:
        from data.items import items
    except ImportError:
        items = None
    if items is not None:
        for row in (items.values() if isinstance(items, dict) else items):
            name = row.get('name') if isinstance(row, dict) else row if isinstance(row, str) else None
            if name:
                out['item'].add(name)
    out['type'] = {'Normal', 'Fire', 'Water', 'Electric', 'Grass', 'Ice', 'Fighting', 'Poison', 'Ground', 'Flying',
                   'Psychic', 'Bug', 'Rock', 'Ghost', 'Dragon', 'Dark', 'Steel', 'Fairy', 'NoAttr'}
    try:                                      # the tables of names of stage 5 (data/dex.py): every ability and item
        import data.dex as dex
    except ImportError:
        return out
    for kind in ('ability', 'item'):
        out[kind].update(row[0] for row in dex.rows(kind).values() if isinstance(row, tuple) and isinstance(row[0], str))
    return out


def files_of(tree):
    """Every Python file below the folders of the program, the data tables and tools left out."""
    files = []
    for folder in ('engine', 'main', 'ai', 'session', 'ui', 'net', 'data'):
        base = os.path.join(tree, folder)
        for d, _, names in os.walk(base):
            for name in sorted(names):
                if name.endswith('.py'):
                    rel = os.path.relpath(os.path.join(d, name), tree)
                    if rel not in ('data/moves.py', 'data/pokedex.py', 'data/moveset.py'):
                        files.append(rel)
    return sorted(files)


LAYER = ('engine/hooks.py', 'data/dex.py', 'data/rules/', 'engine/effects/', 'engine/rules/')


def layer_files(tree):
    """The Python files of the rule layer of stage 5: the registries, the account of the data's fields, the numbers of
    the generation, and what the batches after 5a put in (the handlers of effects and of rules).  The guards of the
    engine read the layer with this list, so a module added to it is guarded from the day it is added."""
    out = []
    for one in LAYER:
        path = os.path.join(tree, one)
        if os.path.isdir(path):
            for d, _, names in os.walk(path):
                out += [os.path.relpath(os.path.join(d, name), tree) for name in sorted(names) if name.endswith('.py')]
        elif os.path.isfile(path):
            out.append(one)
    return sorted(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Where the rule code compares by name.')
    parser.add_argument('tree')
    parser.add_argument('--json', help='write every site to this file')
    parser.add_argument('--name', help='the sites that name this one')
    parser.add_argument('--class', dest='classes', default='', help='only these classes (comma separated)')
    parser.add_argument('--scope', default='rule', choices=('rule', 'rule,ai', 'all'),
                        help='the rule code only (default), with the AI\'s code, or every file')
    args = parser.parse_args(argv)
    tables = tables_of_names(args.tree)
    files = files_of(args.tree)
    sites = scan(args.tree, files, tables)
    wanted = {c for c in args.classes.split(',') if c}
    if args.name:
        for site in sites:
            if args.name in site['names']:
                print('%s:%d  %s  %s %s  %s' % (site['file'], site['line'], site['function'], site['kind'], site['ops'],
                                                site['expr']))
    scopes = {'rule': ('rule',), 'rule,ai': ('rule', 'ai'), 'all': ('rule', 'ai', 'ui')}[args.scope]
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as handle:
            json.dump({'tree': os.path.abspath(args.tree), 'files': files, 'sites': sites}, handle, indent=0, ensure_ascii=False)
    shown = [s for s in sites if s['scope'] in scopes and (not wanted or s['class'] in wanted)]
    by = collections.Counter((s['class'], s['file']) for s in shown)
    names = collections.defaultdict(set)
    for s in shown:
        names[s['class']].update(s['names'])
    print('%d sites in %d of the %d files read: %s' % (len(sites), len({s['file'] for s in sites}), len(files), ', '.join(
        '%s %d' % (scope, sum(1 for s in sites if s['scope'] == scope)) for scope in ('rule', 'ai', 'ui'))))
    for cls in sorted(names):
        files_here = sorted({f for (k, f) in by if k == cls})
        print('  %-9s %4d sites, %3d names: %s' % (cls, sum(n for (k, _), n in by.items() if k == cls), len(names[cls]),
                                                   ', '.join('%s (%d)' % (f, by[(cls, f)]) for f in files_here)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
