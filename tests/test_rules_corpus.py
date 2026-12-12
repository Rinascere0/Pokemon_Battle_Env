"""The rule corpus of stage 5 of the refactor (docs/plans/STAGE5_RULES.md, section 5a).

Run from the repository root::

    python -m unittest tests.test_rules_corpus -v

``tests/equivalence_rules.json.gz`` holds scripted games for the moves, abilities and items the 500 preset teams carry
and the rule code compares by (one game or more for each; ``shows`` names the one a game is there for);
``tests/equivalence_rules.expected.json.gz`` holds what every game came to when the corpus was recorded.  What they
guard:

* every name the presets carry and the rule code compares by has a game, no game is kept twice for one name, and
  every game is a short scripted one (``TheCorpus``);
* every game comes out as recorded -- how it ended, what both sides saw at every decision point, and every line of
  the battle (``TheGames``): a structural batch of stage 5 that changes what a rule does is seen here;
* the comparison sees a changed line, a changed state and a changed end (``TheComparison``);
* the wraps ``tools/rule_coverage.py`` puts around the places the rule code compares by name change nothing: under
  them a recorded game replays as recorded; and they tell what was compared (``TheWrapsChangeNothing``).

The games are made by ``tools/rule_corpus.py``; the whole file is recorded again with::

    python tools/equivalence.py record --scenarios tests/equivalence_rules.json.gz --out <outside the repository>.jsonl.gz
"""
import copy
import gzip
import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.equivalence as E                                      # noqa: E402
import tools.rule_corpus as corpus                                 # noqa: E402
import tools.rule_names as rule_names                              # noqa: E402
from lib.read_team import parse_team_sheet                         # noqa: E402

CORPUS = os.path.join('tests', 'equivalence_rules.json.gz')
EXPECTED = os.path.join('tests', 'equivalence_rules.expected.json.gz')
WORKERS = max(1, min(4, (os.cpu_count() or 2) - 1))
HELD = ('outcome', 'winner', 'rounds', 'points', 'digest', 'events')


def read_gz(path):
    with gzip.open(path, 'rt', encoding='utf-8') as handle:
        return json.load(handle)


def differences(recorded, now):
    """What differs between what a game was recorded to come to and what it comes to now: a line for each of the
    simple fields and the digest, and the first line of the battle that is other."""
    out = ['%s: recorded %r, now %r' % (key, recorded.get(key), now.get(key))
           for key in HELD[:-1] if recorded.get(key) != now.get(key)]
    for number, (was, is_) in enumerate(itertools.zip_longest(recorded.get('events') or [], now.get('events') or []), 1):
        if was != is_:
            out.append('line %d of the battle: recorded %r, now %r' % (number, was, is_))
            break
    return out


def play_all():
    """``(jobs, their names, what every game came to now)`` of the corpus: every game played again, a few processes
    at a time."""
    jobs, config = E._scenario_jobs(CORPUS)
    records = E.quiet(E._parallel, E._record_task, [('env', 'engine', index, job) for index, job in enumerate(jobs)],
                      WORKERS, 'the rule corpus')
    return jobs, config['scenarios'], [corpus.came_to(record) for _, record in records]


class TheCorpus(unittest.TestCase):
    """A scripted game for every name the presets carry and the rule code compares by, and nothing but short scripted games."""

    @classmethod
    def setUpClass(cls):
        cls.scenarios = read_gz(CORPUS)['scenarios']
        cls.jobs, cls.config = E._scenario_jobs(CORPUS)

    def named_by_the_rule_code(self):
        """``{'class:Name'}`` of every move, ability and item the rule code compares by (the inventory of
        ``tools/rule_names.py``): what a game can be there to reach."""
        tables = rule_names.tables_of_names(ROOT)
        return {'%s:%s' % (site['class'], name) for site in rule_names.scan(ROOT, rule_names.files_of(ROOT), tables)
                if site['scope'] == 'rule' and site['kind'] != 'table' for name in site['names']}

    def test_a_game_for_every_name_the_rule_code_names(self):
        # a name the rule code never names has nothing to reach (its effect, if it has one, is in the data): no game.
        # When a rule written later compares by a name of the presets, this fails until the corpus has a game for it.
        shown = {job['shows'][0] for job in self.jobs}
        named = self.named_by_the_rule_code()
        missing = sorted('%s:%s' % (kind, name) for kind in ('move', 'ability', 'item')
                         for name in corpus.what_the_presets_carry()[kind]
                         if name and '%s:%s' % (kind, name) in named and '%s:%s' % (kind, name) not in shown)
        self.assertEqual(missing, [], 'names the rule code compares by and no game is made for')

    def test_one_game_is_not_there_twice_for_one_name(self):
        # one and the same game may be there for two names of one Pokemon (its item and its ability): it shows each
        played = {}
        for job in self.jobs:
            key = (tuple(job['teams']), tuple(tuple(side) for side in job['scripts']), job['seed'])
            played.setdefault(key, []).append(job['shows'][0])
        self.assertEqual([shows for shows in played.values() if len(shows) != len(set(shows))], [],
                         'one game kept twice for one name')

    def test_every_game_is_a_short_scripted_one(self):
        parsed = {}
        for name, job in zip(self.config['scenarios'], self.jobs):
            where = name
            self.assertEqual(job['seats'], [corpus.SCRIPTED, corpus.SCRIPTED], where)
            kind, _, shown = job['shows'][0].partition(':')
            self.assertEqual((len(job['shows']), kind in ('move', 'ability', 'item')), (1, True), where)
            self.assertTrue(name.startswith('%s-%s-' % (kind, corpus.key(shown))), where)
            scripts = job['scripts']
            self.assertEqual((len(scripts), all(isinstance(step, str) for side in scripts for step in side)),
                             (2, True), where)
            self.assertEqual(job['rounds'], max(len(side) for side in scripts) + 2, where)
            self.assertLessEqual(job['rounds'], 24, where)
            for text in job['teams']:
                if text not in parsed:
                    parsed[text] = len(parse_team_sheet(text))
                self.assertEqual(parsed[text], 6, where)


class TheGames(unittest.TestCase):
    """Every game of the corpus comes out as it did when the corpus was recorded."""

    def test_every_game_comes_out_as_recorded(self):
        jobs, names, now = play_all()
        recorded = read_gz(EXPECTED)['games']
        self.assertEqual(len(now), len(recorded), 'the corpus and its expected results hold another number of games')
        bad = []
        for name, job, came_to in zip(names, jobs, now):
            want = recorded.get('%s (%s)' % (job['shows'][0], name))
            found = differences(want, came_to) if want else ['no expected results for this game']
            if found:
                bad.append('%s (shows %s):\n    %s' % (name, job['shows'][0], '\n    '.join(found)))
        self.assertEqual(bad, [], '%d of %d games came out other than recorded:\n%s' % (
            len(bad), len(jobs), '\n'.join(bad[:12])))


class TheComparison(unittest.TestCase):
    """The comparison of a game with what it was recorded to come to sees a changed line, state and end."""

    def setUp(self):
        self.recorded = next(iter(read_gz(EXPECTED)['games'].values()))
        self.now = copy.deepcopy(self.recorded)

    def test_nothing_changed_is_no_difference(self):
        self.assertEqual(differences(self.recorded, self.now), [])

    def test_a_changed_line_of_the_battle_is_seen(self):
        text = next(line for line in self.now['events'] if line.strip())
        self.now['events'][self.now['events'].index(text)] = text + ' (changed)'
        found = differences(self.recorded, self.now)
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith('line ') and '(changed)' in found[0], found)

    def test_a_line_missing_or_added_is_seen(self):
        self.now['events'].append('one more line')
        self.assertEqual(len(differences(self.recorded, self.now)), 1)

    def test_a_changed_state_a_changed_mask_and_a_changed_end_are_seen(self):
        for key, value in (('digest', 'another'), ('outcome', 'another'), ('rounds', 99), ('points', 0), ('winner', 1)):
            self.assertEqual([key], [line.split(':')[0] for line in differences(self.recorded, dict(self.now, **{key: value}))])


class TheWrapsChangeNothing(unittest.TestCase):
    """``tools/rule_coverage.py`` loads the rule code with every watched place wrapped; under the wraps a game is
    the game it was recorded to be, and the wraps tell what each place compared."""

    @classmethod
    def setUpClass(cls):
        jobs, _ = E._scenario_jobs(CORPUS)
        picked = jobs[:1] + jobs[len(jobs) // 2:len(jobs) // 2 + 1] + jobs[-1:]
        records = E.quiet(E._parallel, E._record_task, [('env', 'engine', index, job) for index, job in enumerate(picked)],
                          1, 'three games')
        head = E.manifest('env', 'engine', picked, {})
        with tempfile.TemporaryDirectory() as folder:
            record, report, sites, found = (os.path.join(folder, one)
                                            for one in ('three.jsonl.gz', 'report.md', 'sites.json', 'report.json'))
            E.write_record(record, head, records)
            with open(sites, 'w', encoding='utf-8') as handle:
                json.dump({'sites': rule_names.scan('.', rule_names.files_of('.'), rule_names.tables_of_names('.'))},
                          handle, ensure_ascii=False)
            done = subprocess.run([sys.executable, '-B', '-W', 'ignore', 'tools/rule_coverage.py', '.', '--sites', sites,
                                   '--corpus', record, '--out', report, '--json', found, '--workers', '2'],
                                  cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
            with open(report, encoding='utf-8') as handle:
                cls.lines = handle.read().split('\n')
            with open(found, encoding='utf-8') as handle:
                cls.found = json.load(handle)
            cls.failed = done.stderr.decode('utf-8', 'replace')[-2000:] if done.returncode else ''

    def test_under_the_wraps_a_recorded_game_replays_as_recorded(self):
        self.assertEqual(self.failed, '', self.failed)
        self.assertTrue(any('3 games replayed under the wraps' in line and 'the one recorded in 3 of them' in line
                            for line in self.lines), '\n'.join(self.lines[:8]))
        self.assertFalse(any('came out other than recorded' in line for line in self.lines), '\n'.join(self.lines[:8]))
        self.assertEqual([game[4] for game in self.found['games']], [True, True, True])

    def test_the_wraps_tell_what_was_compared(self):
        # these three games made the rule code compare a few dozen names with the name at hand (43 when 5a was
        # written) and ask hundreds of remaining literal sites (down from ~1,000 in 5a as batches 5b–5g moved rules
        # into O(1) registries); a wrap that notes nothing leaves zero here and fails this test
        self.assertEqual(self.failed, '', self.failed)
        sites = self.found['sites'].values()
        reached = sum(len(site['reached']) for site in sites)
        asked = sum(len(site['asked']) for site in sites)
        self.assertGreaterEqual(reached, 20, '%d places reached, %d asked' % (reached, asked))
        self.assertGreaterEqual(asked, 150, '%d places reached, %d asked' % (reached, asked))


if __name__ == '__main__':
    unittest.main()
