#!/usr/bin/env python3
"""The coverage report of the rules (stage 5 of the refactor, docs/plans/STAGE5_RULES.md, section 3.7): of every place
the rule code compares by name (the inventory of ``tools/rule_names.py``), whether the games of the corpora made the
code ask about a name while a Pokemon, a move or the field had it.

How it is seen.  In the processes that replay the games the modules with sites are not loaded from their files as
they are: every place the inventory marks (``probes``) is wrapped -- in memory only, the files are not touched -- in
a call that notes what the expression came to: the ability a Pokemon had when the code asked whether it is one, the
answer of a lookup or of a membership test, the moment a key is written under.  A site is REACHED in a game when
what it compared was one of its names (or its lookup found its key, or its key was written): whatever the test it is
part of then did, the rule was asked about that name with the name at hand.  A site whose probes saw other values
only was ASKED; one whose probes saw nothing never ran in that game.

That the wraps change nothing is checked on every run: each game replayed under them is compared with its record,
and the report says how many came out the same.

The handlers registered for a state of the field are sites of the report too (stage 5, batch 5b: the plan's section 9,
item 2).  A read that became a handler is not in the inventory any more -- nothing compares the key --; so for every
handler ``engine.hooks`` has registered the report has one site of its own: it is REACHED in a game when the handler
ran (the state was on when its point was asked), ASKED when the point was asked with the state off, and never asked
when the point was not asked at all.  The workers watch them as they watch the places of the inventory: in memory only.

Each game is replayed by its actions alone (``tools/equivalence.py``'s ``replay_env``): no seat decides.  For every
move, ability and item the preset teams carry the report says how many of its sites were reached in a game made for
that name (a rule corpus names the rules it is made for in ``shows``), in some other game, or in none.  A name
reached nowhere is a rule a structural batch has no net under until its game is made.

    python tools/rule_coverage.py <tree> --sites <sites.json> --corpus <record.jsonl.gz> [--corpus ...]
                                   [--scopes rule] [--limit N] [--workers 8] --out <report.md> [--json <out.json>]
"""
import argparse
import collections
import gzip
import importlib.abc
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MARK = b'__rule_probe__('
PROBES = 8                              # a site may have this many probes: the key of one is the site's index * PROBES + its number
VALUE, RESULT, WRITTEN = 'v', 'r', 'b'
NEGATIVE = ('NotIn', 'NotEq')
KINDS = ('move', 'ability', 'item')
_STATE = {}


# ---------------------------------------------------------------- wrapping the places the inventory marks
def patched(raw, sites):
    """``raw`` (the bytes of one file) with every probe of ``sites`` (``[(index, probes)]``) wrapped in a call that
    notes what the expression came to.  A wrap sits exactly where the parser said its expression is (the columns
    count bytes, as the parser's do); one inside another is wrapped first, as the expressions are nested."""
    starts, at = [], 0
    for line in raw.split(b'\n'):
        starts.append(at)
        at += len(line) + 1
    marks = sorted((starts[line - 1] + col, starts[end_line - 1] + end_col, b'%s%d, ' % (MARK, index * PROBES + number))
                   for index, probes in sites for number, (_, line, col, end_line, end_col) in enumerate(probes))

    def wrap(inner, pos, limit):
        """The bytes from ``pos`` to ``limit`` with the wraps of ``inner`` (sorted, each starting before ``limit``)."""
        out, i = b'', 0
        while i < len(inner) and inner[i][0] < limit:
            start, end, head = inner[i]
            if start < pos:                      # it starts inside the one before it: it was wrapped there
                i += 1
                continue
            j = i + 1
            while j < len(inner) and inner[j][0] < end:       # those that start inside this one
                j += 1
            out += raw[pos:start] + head + wrap(inner[i + 1:j], start, end) + b')'
            pos, i = end, j
        return out + raw[pos:limit]

    return wrap(marks, 0, len(raw))


class Recorder:
    """What the probes saw in the game being played: ``{key of the probe: {the values it came to}}``."""

    def __init__(self):
        self.seen = {}

    def __call__(self, key, value):
        seen = self.seen.get(key)
        if seen is None:
            seen = self.seen[key] = set()
        seen.add(value if isinstance(value, str) else bool(value))
        return value                          # the expression is worth what it was worth: nothing else changes


class RuleLoader(importlib.abc.Loader):
    """A module of the rule code, loaded with the wraps of its sites."""

    def __init__(self, path, sites, recorder):
        with open(path, 'rb') as handle:
            raw = handle.read()
        self.path, self.recorder = path, recorder
        self.code = compile(patched(raw, sites), path, 'exec', dont_inherit=True)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        module.__dict__['__rule_probe__'] = self.recorder
        exec(self.code, module.__dict__)               # the module's own code, wrapped where its sites are

    def get_filename(self, fullname=None):
        return self.path


class RuleFinder(importlib.abc.MetaPathFinder):
    """Answers for the modules that have sites; everything else is found as ever."""

    def __init__(self, tree, wanted, recorder):
        self.modules, self.recorder = {}, recorder
        for rel, sites in wanted.items():
            name = rel[:-3].replace(os.sep, '.')
            self.modules[name[:-len('.__init__')] if name.endswith('.__init__') else name] = (os.path.join(tree, rel), sites)

    def find_spec(self, fullname, path=None, target=None):
        got = self.modules.get(fullname)
        if got is None:
            return None
        place, sites = got
        spec = importlib.util.spec_from_loader(fullname, RuleLoader(place, sites, self.recorder), origin=place)
        if os.path.basename(place) == '__init__.py':
            spec.submodule_search_locations = [os.path.dirname(place)]
        return spec


def read_sites(path):
    """The sites of an inventory file (``tools/rule_names.py --json``)."""
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        return json.load(handle)['sites']


def install(tree, sites, scopes):
    """In this process, from now on: the modules with sites load wrapped.  Must come before any of them is imported."""
    if _STATE.get('recorder') is not None:
        return
    wanted = {}
    for index, site in enumerate(sites):
        if site['scope'] in scopes and site['probes']:
            wanted.setdefault(site['file'], []).append((index, site['probes']))
    finder = RuleFinder(tree, wanted, Recorder())
    late = [name for name in finder.modules if name in sys.modules]
    if late:
        raise RuntimeError('imported before their sites could be wrapped: %s' % ', '.join(late))
    sys.meta_path.insert(0, finder)
    _STATE['recorder'], _STATE['sites'] = finder.recorder, sites


def prepare(tree, sites_path, scopes):
    """What a process needs before it replays: the tree on the path, the modules wrapped, the handlers watched."""
    os.chdir(tree)
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    real = read_sites(sites_path)
    install(os.getcwd(), real, scopes)
    if _STATE.get('handlers') is None:
        watch_handlers(_registered_here(), _STATE['recorder'], first=len(real))
        _STATE['handlers'] = True


# ---------------------------------------------------------------- the handlers registered for the field
def _registered_here():
    """The sites of the registered handlers, read from ``engine.hooks`` of this process -- which
    must have imported it after ``install`` wrapped the modules with sites (a worker), or be a process of its own (the
    one ``registered_sites`` starts): a process that means to replay a game in itself must not import the engine before
    its sites are wrapped."""
    import engine.hooks as hooks
    import engine.rules.field as field_states
    out = []
    for family, registry in (('field', hooks.FIELD_HOOKS), ('status', hooks.STATUS_HOOKS),
                             ('volatile', hooks.VOLATILE_HOOKS), ('ability', hooks.ABILITY_HOOKS),
                             ('item', hooks.ITEM_HOOKS), ('move', hooks.MOVE_POINT_HOOKS)):
        for point, by_key in registry.items():
            for key, handler in by_key.items():
                kind = field_states.kind_of(key) if family == 'field' else family
                label = kind if family != 'field' or kind in ('weather', 'terrain') else 'field'
                probes = [[VALUE, 0, 0, 0, 0]]
                if family == 'field':
                    probes.append([RESULT, 0, 0, 0, 0])
                out.append({'file': handler.__module__.replace('.', '/') + '.py', 'line': handler.__code__.co_firstlineno,
                            'function': handler.__name__, 'class': label,
                            'names': [key], 'kind': 'handler', 'ops': 'registered',
                            'expr': '@%s(%r, %r)' % (family, point, key), 'probes': probes,
                            'scope': 'rule', 'registered': [point, key, kind]})
    for key, handler in hooks.MOVE_HOOKS.items():
        out.append({'file': handler.__module__.replace('.', '/') + '.py', 'line': handler.__code__.co_firstlineno,
                    'function': handler.__name__, 'class': 'move',
                    'names': [key], 'kind': 'handler', 'ops': 'registered',
                    'expr': '@move(%r)' % (key,), 'probes': [[VALUE, 0, 0, 0, 0]],
                    'scope': 'rule', 'registered': ['move', key, 'move']})
    return out


def registered_sites(tree):
    """A site for every registered handler, in the order ``engine.hooks``
    keeps them -- the same in every process of one run, so the index of a site is the same everywhere.  Its two probes
    are not places in a file: the first is written when the handler runs, and field handlers have a second probe when
    their point is asked with the state off.  The registries are read in a process of their own, so that this process may still replay a game."""
    import subprocess
    asked = subprocess.run([sys.executable, '-B', '-Wignore', '-c',
                            'import json, sys; sys.path.insert(0, "."); import tools.rule_coverage as R; '
                            'print(json.dumps(R._registered_here()))'],
                           cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    if asked.returncode != 0:
        raise RuntimeError('the handlers registered could not be read: %s' % asked.stderr.decode('utf-8', 'replace')[-400:])
    return json.loads(asked.stdout.decode('utf-8').strip().splitlines()[-1])


def watch_handlers(sites, recorder, first):
    """In this process, from now on: every handler of a site made by ``_registered_here`` notes that it ran, and
    every ask of the field notes the handlers of that point whose state was off.  ``first`` is the index the first of
    these sites has in the run (they follow the sites of the inventory).  The handlers answer what they answered and
    the asks what they answered; the files are not touched."""
    import engine.hooks as hooks
    named = {'status': hooks.STATUS_HOOKS, 'volatile': hooks.VOLATILE_HOOKS,
             'ability': hooks.ABILITY_HOOKS, 'item': hooks.ITEM_HOOKS,
             'move': hooks.MOVE_POINT_HOOKS}
    watched = collections.defaultdict(dict)          # {hook point: {the key: (the site's index, the kind of the state)}}
    for index, site in enumerate(sites, first):
        if site['kind'] == 'handler':
            point, key, kind = site['registered']
            if kind == 'move' and point == 'move':
                def applied_move(*args, handler=hooks.MOVE_HOOKS[key], probe=index * PROBES, name=key, **given):
                    recorder(probe, name)
                    return handler(*args, **given)

                hooks.MOVE_HOOKS[key] = applied_move
            elif kind in named:
                by_key = named[kind][point]

                def applied(*args, handler=by_key[key], probe=index * PROBES, name=key, **given):
                    recorder(probe, name)
                    return handler(*args, **given)

                by_key[key] = applied
            else:
                watched[point][key] = (index, kind)

    def on(env, kind, key, pkm=None):
        """Whether the state is on, as the registries read it."""
        if kind == 'weather':
            return env.weather == key
        if kind == 'terrain':
            return env.terrain == key
        if kind == 'pseudo':
            return bool(env.pseudo_weather[key])
        return bool((env.get_sidecond if kind == 'side' else env.get_slotcond)(pkm)[key])

    for point, by_key in watched.items():
        for key, (index, kind) in by_key.items():
            def running(*args, handler=hooks.FIELD_HOOKS[point][key], probe=index * PROBES, name=key, **given):
                recorder(probe, name)
                return handler(*args, **given)
            hooks.FIELD_HOOKS[point][key] = running
            if kind in hooks.ONE_AT_A_TIME:                     # looked up by the state in force
                hooks.FIELD_AT[point][kind][key] = running
            else:                                              # a tuple of (the key, its handler): made anew
                hooks.FIELD_AT[point][kind] = tuple((other, running if other == key else was)
                                                    for other, was in hooks.FIELD_AT[point][kind])
    ask_field, ask_side, ask_slot = hooks.ask_field, hooks.ask_side, hooks.ask_slot

    def field_asked(point, env, kinds=hooks.THE_FIELD, /, *given, **named):
        out = ask_field(point, env, kinds, *given, **named)
        for key, (index, kind) in watched.get(point, {}).items():
            if kind in kinds and not on(env, kind, key):
                recorder(index * PROBES + 1, False)
        return out

    def side_asked(point, env, pkm, /, *given, **named):
        out = ask_side(point, env, pkm, *given, **named)
        for key, (index, kind) in watched.get(point, {}).items():
            if kind == 'side' and not on(env, kind, key, pkm):
                recorder(index * PROBES + 1, False)
        return out

    def slot_asked(point, env, pkm, /, *given, **named):
        out = ask_slot(point, env, pkm, *given, **named)
        for key, (index, kind) in watched.get(point, {}).items():
            if kind == 'slot' and not on(env, kind, key, pkm):
                recorder(index * PROBES + 1, False)
        return out

    hooks.ask_field, hooks.ask_side, hooks.ask_slot = field_asked, side_asked, slot_asked


# ---------------------------------------------------------------- one game
def one_game(args):
    """``(index, name, outcome, same as recorded, shows, {key of a probe: [the values it came to]})``."""
    tree, sites_path, scopes, index, record, job, name, shows = args
    if _STATE.get('recorder') is None:
        prepare(tree, sites_path, scopes)
    import tools.equivalence as E
    recorder = _STATE['recorder']
    recorder.seen = {}
    try:
        played = E.replay_env(record, job)
    except Exception as exc:                       # what replaying this game raised
        return index, name, 'error: %s' % type(exc).__name__, False, shows, {}
    same = E.compare_game(record, played) is None if isinstance(played, dict) and 'final' in played else False
    final = played.get('final') or {} if isinstance(played, dict) else {}
    return (index, name, final.get('outcome', 'mismatch'), same, shows,
            {key: sorted(values, key=repr) for key, values in recorder.seen.items()})


def split(seen):
    """``{site index: {number of a probe: [the values it came to]}}`` from what a game noted."""
    out = {}
    for key, values in seen.items():
        index, number = divmod(key, PROBES)
        out.setdefault(index, {})[number] = values
    return out


def verdict(site, values):
    """'reached', 'asked' or 'never' for a site in one game, from the values its probes came to."""
    asked = False
    for number, (mode, _, _, _, _) in enumerate(site['probes']):
        got = values.get(number)
        if not got:
            continue
        asked = True
        if mode == VALUE:
            if set(got) & set(site['names']):
                return 'reached'
        elif mode == WRITTEN:
            return 'reached'
        elif (False if site['ops'] in NEGATIVE else True) in got:
            return 'reached'
    return 'asked' if asked else 'never'


# ---------------------------------------------------------------- many games
def games_of(path, limit, tag):
    """``(the manifest's jobs, [(index, name, shows, record)])`` of a record, read line by line; the first ``limit``
    games only.  A game of a rule corpus is named by its scenario; any other by its corpus and its number."""
    opener = gzip.open if path.endswith('.gz') else open
    out = []
    with opener(path, 'rt', encoding='utf-8') as handle:
        head = json.loads(handle.readline())
        jobs = head['jobs']
        names = (head.get('config') or {}).get('scenarios') or []
        for line in handle:
            data = json.loads(line)
            index = data['game']
            out.append((index, names[index] if names and 0 <= index < len(names) else '%s#%s' % (tag, index),
                        (jobs[index].get('shows') or []) if 0 <= index < len(jobs) else [], data['record']))
            if limit and len(out) >= limit:
                break
    return jobs, out


def replay_all(tree, sites_path, sites, scopes, corpora, limit, workers, block, progress=None):
    """Replays every game; returns ``(games, reach, asked, values, by_game)``: the games as ``(corpus, index, name,
    outcome, same, shows)``; for each site's index the names of the games that reached it and that asked it, and what
    its probes came to in how many games; and ``{name of a game: {the sites it reached}}``."""
    import tools.equivalence as E
    games, reach, asked, by_game = [], collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(set)
    values = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    began = time.time()
    for path in corpora:
        tag = os.path.basename(path).split('.')[0]
        jobs, listed = games_of(path, limit, tag)
        for at in range(0, len(listed), block):
            work = [(tree, sites_path, scopes, index, record, jobs[index], name, shows)
                    for index, name, shows, record in listed[at:at + block]]
            results = E._parallel(one_game, work, workers, 'replaying %s' % tag)
            results.sort(key=lambda result: result[0])
            for index, name, outcome, same, shows, seen in results:
                games.append((tag, index, name, outcome, same, shows))
                seen = split(seen)
                for i, site in enumerate(sites):
                    got = verdict(site, seen.get(i, {}))
                    if got != 'never':
                        asked[i].append(name)
                    if got == 'reached':
                        reach[i].append(name)
                        by_game[name].add(i)
                    for number, came_to in seen.get(i, {}).items():
                        values[i][number].update(set(came_to))
            if progress:
                progress(len(games), time.time() - began)
    return games, reach, asked, values, by_game


# ---------------------------------------------------------------- the report
def where(site):
    """``file:line function [ops] expr``: how a site is named in the report."""
    return '%s:%d %s [%s] %s' % (site['file'], site['line'], site['function'].split('.')[-1], site['ops'], site['expr'][:60])


def report(tree, sites, scopes, carried, games, reach, asked):
    """The report as lines of Markdown.  The places where a table of names is DEFINED are not counted among the sites:
    nothing is compared there; its uses are sites, and carry the table's names."""
    shown = [i for i, site in enumerate(sites) if site['scope'] in scopes and site['kind'] != 'table']
    sites_of = collections.defaultdict(list)
    for i in shown:
        for name in sites[i]['names']:
            sites_of[(sites[i]['class'], name)].append(i)
    same = sum(1 for g in games if g[4] is True)
    other = [g for g in games if g[4] is not True]
    made_for = collections.defaultdict(set)          # {(class, name): the games whose ``shows`` name it}
    for g in games:
        for one in g[5]:
            kind, _, name = one.partition(':')
            made_for[(kind, name)].add(g[2])

    def row(kind, name):
        mine = sites_of.get((kind, name), [])
        own = [i for i in mine if set(reach[i]) & made_for[(kind, name)]]
        return mine, own, [i for i in mine if reach[i]]

    out = ['# Did the games make the rule code ask about each name with the name at hand? (%s, %s)\n' % (
        os.path.basename(os.path.abspath(tree)), time.strftime('%Y-%m-%d %H:%M')),
           '%d sites of the rule code (tools/rule_names.py; the %d tables of names it defines are not counted), %d of the '
           'sites watched; %d games replayed under the wraps from %d corpora (%s).  The game replayed under the wraps was '
           'the one recorded in %d of them.\n' % (
               len(shown), sum(1 for site in sites if site['scope'] in scopes and site['kind'] == 'table'),
               sum(1 for i in shown if sites[i]['probes']), len(games), len({g[0] for g in games}),
               ', '.join('%s %d' % pair for pair in sorted(collections.Counter(g[0] for g in games).items())), same)]
    handlers = [i for i in shown if sites[i]['kind'] == 'handler']
    if handlers:
        out.append('%d of the sites are handlers registered in ``engine.hooks``: a read that became a '
                   'handler is in no inventory any more, so each has a site of its own here -- REACHED when the handler '
                   'ran. Field handlers also record an ask with the state off.\n' % len(handlers))
    if other:
        out.append('**Under the wraps %d games came out other than recorded: %s.**\n' % (
            len(other), ', '.join('%s %s' % (g[2], g[3]) for g in other[:12])))
    out += ['A site is REACHED in a game when what it compared was one of its names (or its lookup found its key, or '
            'its key was written); ASKED when its probes saw other values only.  A game is made for the rules its '
            '``shows`` names; every other game counts as another game.\n',
            '| class | sites | reached in some game | asked only without the name | never asked | not watchable |',
            '|---|---:|---:|---:|---:|---:|']
    for cls in sorted({sites[i]['class'] for i in shown}):
        mine = [i for i in shown if sites[i]['class'] == cls]
        out.append('| %s | %d | %d | %d | %d | %d |' % (
            cls, len(mine), sum(1 for i in mine if reach[i]), sum(1 for i in mine if not reach[i] and asked[i]),
            sum(1 for i in mine if not asked[i] and sites[i]['probes']),
            sum(1 for i in mine if not sites[i]['probes'])))
    if handlers:
        out += ['', '## Registered handlers', '',
                '| hook point | state | handler | ran in games | asked with the state off only | never asked |',
                '|---|---|---|---:|---:|---|']
        for i in handlers:
            point, key, _ = sites[i]['registered']
            out.append('| %s | %s | %s:%d %s | %d | %d | %s |' % (
                point, key, sites[i]['file'], sites[i]['line'], sites[i]['function'], len(set(reach[i])),
                len(set(asked[i]) - set(reach[i])), 'never asked' if not asked[i] else ''))
    out += ['', '## The names the 500 preset teams carry', '',
            '| class | names | no site in the rule code | every site reached in a game made for them | some of their sites | '
            'reached in another game only | reached nowhere |',
            '|---|---:|---:|---:|---:|---:|---:|']
    weak = collections.defaultdict(list)
    for kind in KINDS:
        tally, sites_total, sites_own = collections.Counter(), 0, 0
        for name in sorted(carried[kind], key=str):
            if not isinstance(name, str) or not name:      # a Pokemon of the presets that carries no item
                continue
            tally['names'] += 1
            mine, own, any_game = row(kind, name)
            sites_total += len(mine)
            sites_own += len(own)
            got = ('no site' if not mine else 'every site' if len(own) == len(mine) else 'some sites' if own
                   else 'other' if any_game else 'never')
            tally[got] += 1
            if got not in ('no site', 'every site'):
                weak[kind].append(name)
        out.append('| %s | %d | %d | %d | %d | %d | %d |' % (kind, tally['names'], tally['no site'], tally['every site'],
                                                             tally['some sites'], tally['other'], tally['never']))
        out.append('| %s: sites of these names | %d | | %d of %d | | | %d |' % (
            kind, sites_total, sites_own, sites_total, sites_total - sites_own))
    for kind in KINDS:
        if not weak[kind]:
            continue
        out += ['', '### %s: a site not reached by a game made for them (%d)' % (kind, len(weak[kind])), '']
        for name in weak[kind]:
            mine, own, any_game = row(kind, name)
            out.append('- %s (%d of %d sites reached in a game made for it)' % (name, len(own), len(mine)))
            for i in mine:
                if i in own:
                    continue
                state = 'reached in %d other games only' % len(reach[i]) if reach[i] else (
                    'asked in %d games, without the name' % len(asked[i]) if asked[i] else 'never asked')
                out.append('    - %s -- %s' % (where(sites[i]), state))
    out += ['', '## Other names with a site that was reached nowhere', '']
    rest = sorted((sites[i]['class'], name, i) for (cls, name), mine in sites_of.items()
                  if cls not in KINDS for i in mine if not reach[i])
    out.append('; '.join('%s %s (%s)' % (cls, name, where(sites[i])) for cls, name, i in rest) or '(none)')
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description='Did the games make the rule code ask about each name with it at hand?')
    parser.add_argument('tree')
    parser.add_argument('--sites', required=True, help='the inventory (tools/rule_names.py --json)')
    parser.add_argument('--corpus', action='append', default=[], help='a record of tools/equivalence.py (repeatable)')
    parser.add_argument('--scopes', default='rule', help='the scopes of sites watched (rule, rule,ai, all)')
    parser.add_argument('--limit', type=int, default=0, help='only the first N games of each corpus')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--block', type=int, default=200, help='games handed to the workers at a time')
    parser.add_argument('--out', required=True)
    parser.add_argument('--json', dest='js', help='also what each site saw, and the sites each game reached')
    args = parser.parse_args(argv)
    scopes = {'all': ('rule', 'ai', 'ui')}.get(args.scopes, tuple(s for s in args.scopes.split(',') if s))
    os.chdir(args.tree)
    sites = read_sites(args.sites) + registered_sites(os.getcwd())     # the inventory, then the handlers registered
    sys.path.insert(0, os.getcwd())
    import tools.rule_corpus as rule_corpus            # before the games: nothing of the tree changes while they run
    carried = rule_corpus.what_the_presets_carry()

    def progress(done, seconds):
        print('  %d games, %d s' % (done, seconds), file=sys.stderr)
    games, reach, asked, values, by_game = replay_all(os.getcwd(), os.path.abspath(args.sites), sites, scopes, args.corpus,
                                                      args.limit, args.workers, args.block, progress)
    lines = report(args.tree, sites, scopes, carried, games, reach, asked)
    with open(args.out, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')
    if args.js:
        with open(args.js, 'w', encoding='utf-8') as handle:
            json.dump({'sites': {str(i): {'reached': sorted(set(reach[i])), 'asked': sorted(set(asked[i])),
                                          'values': [{str(value): n for value, n in counter.items()}
                                                     for counter in values[i].values()]}
                               for i in range(len(sites)) if reach[i] or asked[i]},
                       'games': [list(g[:6]) + [sorted(by_game[g[2]])] for g in games]}, handle, ensure_ascii=False)
    print('\n'.join(lines[:22]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
