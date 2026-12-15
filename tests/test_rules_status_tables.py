"""The tables of the statuses and of the volatile statuses (stage 5 of the refactor, batch 5c, its first pull
request).

Run from the repository root::

    python -m unittest tests.test_rules_status_tables -v

``engine/rules/statuses.py`` declares the six statuses and ``engine/rules/volatiles.py`` the 59 volatile statuses a
Pokemon keeps: what the move table names, how long each lasts today and where it is counted down, what ``add_vstate``
stores for it, which lists the engine held as literals, and who reads it.  The engine keeps a Pokemon's volatile
statuses by these tables -- tests/test_rules_volatiles.py holds what ``add_vstate``, ``end_turn``, ``finish_turn``,
``reset`` and ``add_status`` do --, so the tables are held here against the data and against the code: the keys are
the dict's, as it was written on ``46912f3`` (``THE_59``), the names are the move table's, what is counted down is
``lib.const.vstatus_turn``, every read the inventory (``tools/rule_names.py``) finds in the rule code is named by the
row of what it read, every reader a row names is there and holds the key, and the keys no rule reads are the ones
the table says.
"""
import ast
import collections
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import engine.hooks as hooks                                               # noqa: E402
import tools.rule_names as rule_names                                      # noqa: E402
from data.moves import Moves                                               # noqa: E402
from engine.rules import statuses, volatiles                               # noqa: E402
from lib.const import full_status, vstatus_turn                            # noqa: E402
from tests.fixtures import _battle, _block, _pivot, _team                  # noqa: E402
from tests.fixtures import THE_59                                          # noqa: E402
from tests.fixtures import quiet                                           # noqa: E402

# the lists engine/mon.py held on 46912f3, as they were written
KEPT_OFF_ON_46912F3 = ['confusion', 'flinch', 'leechseed', 'drowsy', 'nightmare', 'lockon', 'healblock', 'embargo',
                       'telekinesis', 'cantescape']
THE_PROTECTIONS_ON_46912F3 = ['protect', 'spikeshield', 'kingsshield', 'banefulbunker', 'endure']
THE_HERB_ON_46912F3 = ['attract', 'disable', 'encore', 'healblock', 'taunt', 'torment']
# the keys no rule reads: announced when they are set, and that is all
# (R3 wired curse, torment, and yawn; R6-b wired aquaring, bide, charge, electrify, healblock, ingrain, laserfocus, powder, snatch)
ANNOUNCED_ONLY = ['defensecurl', 'cantescape', 'followme',
                  'foresight', 'gastroacid', 'grudge', 'helpinghand', 'imprison',
                  'lockedmove', 'maxguard', 'minimize', 'miracleeye', 'noretreat', 'obstruct',
                  'octolock', 'powertrick', 'ragepowder', 'spotlight', 'stockpile', 'tarshot']


def _functions(rel):
    """``{function: its node}`` of a file of the tree; a method as ``Class.function``."""
    with open(os.path.join(ROOT, rel), encoding='utf-8') as handle:
        tree = ast.parse(handle.read())
    found = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            found[node.name] = node
        elif isinstance(node, ast.ClassDef):
            found.update({node.name + '.' + sub.name: sub for sub in node.body if isinstance(sub, ast.FunctionDef)})
    return found


def _sites():
    return rule_names.scan(ROOT, rule_names.files_of(ROOT), rule_names.tables_of_names(ROOT))


class TheStatuses(unittest.TestCase):
    """``engine/rules/statuses.py``: six rows, told as ``lib.const.full_status`` tells them."""

    def test_the_six_in_the_order_of_full_status_and_told_as_it_says(self):
        self.assertEqual(list(statuses.STATUSES), list(full_status))
        self.assertEqual(len(statuses.STATUSES), 6)
        for key, row in statuses.STATUSES.items():
            self.assertEqual((row.key, row.name), (key, full_status[key]))

    def test_what_a_row_says_of_the_counter_and_of_the_types_it_cannot_touch(self):
        # what add_status did on 46912f3 (tests/test_rules_volatiles.py holds it): 1 to 3 drawn for sleep and 1
        # for the rest; the counter of toxic counted at the end of a round and put back when the Pokemon leaves;
        # the Fire type, Poison and Steel kept off as the row says, Electric and Ice not (pending issue 62)
        RESOLVE, END = 'engine/utils.py:Utils.resolve_move', 'engine/mon.py:end_turn'
        for key, turns, counted, back, types in (
                ('brn', 1, None, False, ('Fire',)), ('slp', ('random', 1, 3), RESOLVE, False, ()),
                ('tox', 1, END, True, ('Poison', 'Steel')), ('psn', 1, None, False, ('Poison', 'Steel')),
                ('par', 1, None, False, ('Electric',)), ('frz', 1, None, False, ('Ice',))):
            row = statuses.STATUSES[key]
            self.assertEqual((row.turns, row.counted, row.back_on_switch, row.immune_types), (turns, counted, back, types), key)

    def test_a_row_declares_the_range_and_the_code_that_settles_draws(self):
        self.assertEqual(statuses.STATUSES['slp'].drawn_from(), (1, 3))
        for key in ('brn', 'tox', 'psn', 'par', 'frz'):
            self.assertIsNone(statuses.STATUSES[key].drawn_from(), key)

    def test_every_read_the_inventory_finds_is_named_and_every_reader_holds_the_key(self):
        wrong = []
        for site in _sites():
            if site['scope'] != 'rule' or site['class'] != 'status':
                continue
            for key in site['names']:
                if key in statuses.STATUSES:
                    reader = '%s:%s' % (site['file'], site['function'])
                    if reader not in statuses.STATUSES[key].read_by:
                        wrong.append('%s is read at %s:%d, which its row does not name' % (key, reader, site['line']))
        for key, row in statuses.STATUSES.items():
            self.assertTrue(row.read_by, key)                      # every status is read by a rule
            for reader in row.read_by:
                rel, _, function = reader.partition(':')
                node = _functions(rel).get(function)
                if node is None:
                    wrong.append('%s names %s: no such function' % (key, reader))
                else:
                    literals = {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
                    if key not in literals:
                        wrong.append('%s names %s, which does not hold the key' % (key, reader))
        self.assertEqual(wrong, [])


class TheVolatiles(unittest.TestCase):
    """``engine/rules/volatiles.py``: the 59 keys of a Pokemon, how long each lasts today, the lists, the readers."""

    @quiet
    def test_every_key_of_a_pokemon_is_one_row_in_its_order(self):
        self.assertEqual(list(volatiles.VOLATILES), list(THE_59))
        self.assertEqual(len(volatiles.VOLATILES), 59)
        with contextlib.redirect_stdout(io.StringIO()):
            g = _battle(_team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bounce'])),
                        _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bounce'])))
        self.assertEqual(list(_pivot(g, 0).vstatus), list(THE_59))       # a new Pokemon: the table's keys, all 0
        self.assertEqual(set(_pivot(g, 0).vstatus.values()), {0})
        for key, row in volatiles.VOLATILES.items():
            self.assertEqual(row.key, key)

    def test_the_names_are_the_move_table_s(self):
        named = collections.defaultdict(set)
        for entry in Moves.values():
            if isinstance(entry.get('volatileStatus'), str):
                named[entry['volatileStatus']].add(entry['name'])
        self.assertFalse(set(named) - set(volatiles.VOLATILES))        # every name a move row has is a key
        for key, row in volatiles.VOLATILES.items():
            self.assertEqual(set(row.names), named.get(key, set()), key)
        self.assertEqual([key for key, row in volatiles.VOLATILES.items() if not row.names],
                         ['cantescape', 'flinch', 'lockedmove', 'lockon', 'rage', 'uproar', 'roost', 'mustrecharge'])

    def test_what_is_counted_down_and_how_long_each_lasts_today(self):
        self.assertEqual(volatiles.COUNTED, tuple(vstatus_turn))         # the list of lib.const.py
        self.assertEqual(len(volatiles.COUNTED), 28)
        classes = collections.Counter(row.lasts for row in volatiles.VOLATILES.values())
        self.assertEqual((classes[volatiles.BY_ROUND], classes[volatiles.ITS_OWN], classes[volatiles.UNTIL_IT_LEAVES]),
                         (28, 3, 28))                                    # R6-b: 9 #138 volatiles moved to BY_ROUND
        self.assertEqual([key for key, row in volatiles.VOLATILES.items() if row.lasts == volatiles.ITS_OWN],
                         ['confusion', 'substitute', 'uproar'])
        for key, row in volatiles.VOLATILES.items():
            self.assertEqual((row.counted, row.lasts == volatiles.BY_ROUND),
                             (key in volatiles.COUNTED, key in volatiles.COUNTED), key)
        self.assertEqual(volatiles.ENDED_AT_FINISH, ('roost',))

    def test_the_lists_the_engine_held(self):
        kept = volatiles.kept_off_by_a_substitute()
        self.assertEqual(sorted(kept), sorted(KEPT_OFF_ON_46912F3))        # the same ten names, ``drowsy`` among them
        self.assertEqual(kept[-1], 'drowsy')
        self.assertEqual(sorted(volatiles.taken_off_by_mental_herb()), sorted(THE_HERB_ON_46912F3))
        # Pending issue 125 fixed in R1: spikyshield is now one of the five protections (was misspelled spikeshield).
        self.assertEqual(sorted(volatiles.protections()),
                         ['banefulbunker', 'endure', 'kingsshield', 'protect', 'spikyshield'])
        self.assertEqual(volatiles.NOT_KEYS, ('drowsy',))
        for name in volatiles.NOT_KEYS:
            self.assertNotIn(name, volatiles.VOLATILES)
            self.assertFalse([row['name'] for row in Moves.values() if row.get('volatileStatus') == name])

    def test_what_is_stored_for_it_and_what_is_told_when_it_ends(self):
        U = volatiles.UNTIL_SWITCH
        stored = {key: row.turns for key, row in volatiles.VOLATILES.items()}
        self.assertEqual({key for key, turns in stored.items() if turns == U},
                         {'smackdown', 'foresight', 'curse', 'attract', 'nightmare', 'rage', 'torment'})
        self.assertEqual({key: turns for key, turns in stored.items() if isinstance(turns, tuple)},
                         {'confusion': ('random', 2, 5), 'partiallytrapped': ('random', 4, 5)})
        self.assertEqual({key: stored[key] for key in ('disable', 'encore', 'substitute', 'uproar', 'taunt',
                                                       'lockon', 'magnetrise', 'telekinesis', 'yawn',
                                                       'healblock', 'laserfocus', 'bide', 'charge')},
                         {'disable': 5, 'encore': 3, 'substitute': 'pool', 'uproar': None, 'taunt': 3,
                          'lockon': 2, 'magnetrise': 5, 'telekinesis': 3, 'yawn': 2,
                          'healblock': 5, 'laserfocus': 2, 'bide': 3, 'charge': 2})
        self.assertEqual(sum(1 for turns in stored.values() if turns == 1), 37)
        self.assertEqual(volatiles.VOLATILES['confusion'].drawn_from(), (2, 5))
        self.assertIsNone(volatiles.VOLATILES['taunt'].drawn_from())
        self.assertEqual({key: row.end_told for key, row in volatiles.VOLATILES.items() if row.end_told},
                         {'confusion': '-confusion', 'encore': '-encore', 'magnetrise': '-magnetrise',
                          'partiallytrapped': '-partiallytrapped', 'taunt': '-taunt', 'telekinesis': '-telekinesis'})
        self.assertEqual([key for key, row in volatiles.VOLATILES.items() if row.untraps], ['partiallytrapped'])
        self.assertEqual({key: row.needs for key, row in volatiles.VOLATILES.items() if row.needs},
                         {'attract': 'the genders differ', 'nightmare': 'it is asleep'})

    def test_every_read_the_inventory_finds_is_named_and_every_reader_holds_the_key(self):
        wrong = []
        for site in _sites():
            if site['scope'] != 'rule' or site['class'] != 'volatile':
                continue
            for key in site['names']:
                if key in volatiles.VOLATILES:
                    reader = '%s:%s' % (site['file'], site['function'])
                    if reader not in volatiles.VOLATILES[key].read_by:
                        wrong.append('%s is read at %s:%d, which its row does not name' % (key, reader, site['line']))
        for key, row in volatiles.VOLATILES.items():
            for reader in row.read_by:
                rel, _, function = reader.partition(':')
                node = _functions(rel).get(function)
                if node is None:
                    wrong.append('%s names %s: no such function' % (key, reader))
                else:
                    literals = {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
                    if key not in literals:
                        wrong.append('%s names %s, which does not hold the key' % (key, reader))
        self.assertEqual(wrong, [])

    def test_the_keys_no_rule_reads_are_the_ones_the_table_says(self):
        self.assertEqual([key for key, row in volatiles.VOLATILES.items() if not row.read_by], ANNOUNCED_ONLY)
        self.assertEqual(len(ANNOUNCED_ONLY), 20)
        # ... and the other way: what a rule reads by the table (give, count down, clear) is no read of a rule
        for reader in volatiles.READ_BY_TABLE:
            rel, _, function = reader.partition(':')
            self.assertIn(function, _functions(rel), reader)


class TheRegistryRefusesWhatIsNoRow(unittest.TestCase):
    """``engine.hooks`` ``volatile`` registers a handler for a key of ``engine/rules/volatiles.py`` and for nothing
    else, as ``field`` does for a state of the field."""

    def test_a_key_that_is_not_a_volatile_status_is_refused(self):
        for name in ('taunted', 'drowsy', 'spikeshield', 'Slp', None):
            with self.assertRaises(hooks.UnknownName):
                hooks.volatile('before_volatile', name)

    def test_a_key_of_the_table_is_taken_and_the_registries_are_left_as_they_were(self):
        before = hooks.registered()
        try:
            hooks.volatile('before_volatile', 'laserfocus')(lambda pkm, **given: None)
            self.assertEqual(hooks.registered()['volatile']['before_volatile'],
                             sorted(before['volatile']['before_volatile'] + ['laserfocus']))
        finally:
            del hooks.VOLATILE_HOOKS['before_volatile']['laserfocus']
        self.assertEqual(hooks.registered(), before)


if __name__ == '__main__':
    unittest.main()
