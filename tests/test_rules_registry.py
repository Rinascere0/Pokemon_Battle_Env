"""The registries of the rule layer, the tables of names and the account of the data's fields (stage 5 of the
refactor, batch 5a: docs/plans/STAGE5_RULES.md, sections 3.2, 3.5 and 3.7).

Run from the repository root::

    python -m unittest tests.test_rules_registry -v

What they guard:

* self-check 1, a registered name must be in the data: a handler registered for an id that is not in the tables of
  names is refused when it is registered (``TheFirstSelfCheck``), and the registries are indexed by the names the
  engine compares by, hyphen kept (``TheRegistriesAreIndexedByTheNamesOfTheData``);
* self-check 2, every field of the data has a line in the account: the account and the tables have the same keys,
  a field called ``unwired`` is read by no file of the rule code, one called ``read`` by at least one
  (``TheSecondSelfCheck``);
* the tables of names hold every name the preset teams carry (``TheTablesOfNames``);
* the inventory finds every class of name when it reads the code (``TheInventoryTool``);
* the numbers of the seventh generation are written down and say where the engine differs today
  (``TheNumbersOfTheSeventhGeneration``);
* the state of batch 5a: the registries are empty and nothing in the engine asks them (``TheStateOfBatch5a``);
* every file of the rule layer is entered in the test, imports only what it is given, and tells nothing, draws
  nothing, reads no clock and opens no file (``TheLayerIsInnocuous``).
"""
import ast
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import data.dex as dex                                                  # noqa: E402
import data.rules.gen7 as gen7                                          # noqa: E402
import engine.hooks as hooks                                            # noqa: E402
import tools.rule_corpus as rule_corpus                                 # noqa: E402
import tools.rule_names as rule_names                                   # noqa: E402
from data.moves import Moves                                            # noqa: E402
from data.pokedex import pokedex                                        # noqa: E402
from lib.functions import calc_stat_lv, get_ct                          # noqa: E402

RULE_CODE = ['engine', 'main/utils.py', 'main/env.py', 'main/pokemon.py', 'lib']
STATUSES = ('read', 'read by the team reader', 'unwired', 'text', 'later', 'number')


def rule_files():
    """The path of every Python file of the rule code (the data tables and the rule layer's own new files left out)."""
    found = []
    for one in RULE_CODE:
        path = os.path.join(ROOT, one)
        if os.path.isdir(path):
            found += [os.path.join(path, name) for name in sorted(os.listdir(path))
                      if name.endswith('.py') and name not in ('hooks.py', '__init__.py')]
        else:
            found.append(path)
    return found


def readers_of(key):
    """The names of the files of the rule code that write ``key`` as a string."""
    pattern = re.compile(r'''['"]%s['"]''' % re.escape(key))
    return [os.path.basename(path) for path in rule_files()
            if pattern.search(open(path, encoding='utf-8').read())]


class TheFirstSelfCheck(unittest.TestCase):
    """A handler is registered for a name the engine can meet: anything else is refused when it is registered."""

    def test_an_id_that_is_not_in_the_tables_is_refused_for_every_kind(self):
        # the decorator refuses when it is called, before a handler is even given
        for refuse in (lambda: hooks.ability('end_of_turn', 'nosuchability'), lambda: hooks.item('damage', 'nosuchitem'),
                       lambda: hooks.move('nosuchmove')):
            with self.assertRaises(hooks.UnknownName):
                refuse()
        self.assertEqual(hooks.registered(), {'move': {'move': []}, 'ability': {}, 'item': {}, 'field': {}, 'volatile': {}})

    def test_a_name_misspelt_in_the_engine_is_not_an_id(self):
        # 'Snow Clock' (pending entry 60) and 'Boton Pass' (pending entry 41) are compared by in the engine today
        for refuse in (lambda: hooks.ability('switch_in', 'snowclock'), lambda: hooks.move('botonpass')):
            with self.assertRaises(hooks.UnknownName):
                refuse()

    def test_a_hook_point_that_does_not_exist_is_refused(self):
        # the point is looked up when the handler is given: there is nothing to register before a handler exists
        for refuse in (lambda: hooks.ability('nowhere', 'intimidate')(lambda **given: None),
                       lambda: hooks.item('nowhere', 'leftovers')(lambda **given: None),
                       lambda: hooks.field('nowhere', 'sunnyday')(lambda **given: None),
                       lambda: hooks.volatile('nowhere', 'taunt')(lambda **given: None)):
            with self.assertRaises(ValueError):
                refuse()

    def test_one_name_at_one_point_has_one_handler(self):
        hooks.ability('end_of_turn', 'speedboost')(lambda **given: 'first')
        try:
            with self.assertRaises(hooks.RegisteredTwice):
                hooks.ability('end_of_turn', 'speedboost')(lambda **given: 'second')
            # the same name at another point is another rule
            hooks.ability('switch_in', 'speedboost')(lambda **given: 'on entry')
            self.assertEqual(hooks.ask(hooks.ABILITY_HOOKS, 'end_of_turn', 'Speed Boost'), 'first')
            self.assertEqual(hooks.ask(hooks.ABILITY_HOOKS, 'switch_in', 'Speed Boost'), 'on entry')
        finally:
            del hooks.ABILITY_HOOKS['end_of_turn']['Speed Boost']
            del hooks.ABILITY_HOOKS['switch_in']['Speed Boost']


class TheRegistriesAreIndexedByTheNamesOfTheData(unittest.TestCase):

    def test_the_name_keeps_what_the_data_writes(self):
        hooks.move('freezedry')(lambda **given: 4)
        try:
            self.assertEqual(list(hooks.MOVE_HOOKS), ['Freeze-Dry'])
            self.assertEqual(hooks.ask_move('Freeze-Dry'), 4)
        finally:
            del hooks.MOVE_HOOKS['Freeze-Dry']
        self.assertEqual((dex.name_of('ability', 'speedboost'), dex.id_of('ability', 'Speed Boost'),
                          dex.id_of('item', 'Air Balloon')), ('Speed Boost', 'speedboost', 'airballoon'))

    def test_nothing_registered_answer_nothing(self):
        self.assertIsNone(hooks.ask(hooks.ITEM_HOOKS, 'damage', 'Focus Sash'))
        self.assertIsNone(hooks.ask(hooks.ITEM_HOOKS, 'damage', None))       # no item, or not in force
        self.assertIsNone(hooks.ask_move('Tackle'))

    def test_a_handler_is_given_what_the_point_gives(self):
        seen = []
        hooks.item('damage', 'focussash')(lambda **given: seen.append(given) or 'kept at one')
        try:
            self.assertEqual(hooks.ask(hooks.ITEM_HOOKS, 'damage', 'Focus Sash', pkm='a', damage=40), 'kept at one')
        finally:
            del hooks.ITEM_HOOKS['damage']['Focus Sash']
        self.assertEqual(seen, [{'pkm': 'a', 'damage': 40}])


class TheSecondSelfCheck(unittest.TestCase):
    """Every field of the move table and of the pokedex has one line in the account, and the line is true."""

    def check(self, account, rows):
        keys = {key for row in rows.values() if isinstance(row, dict) for key in row}
        self.assertEqual(set(account), keys, 'the fields without a line, or lines without a field')
        for field, (status, note) in account.items():
            self.assertIn(status, STATUSES, field)
            self.assertTrue(note.strip(), 'the line of %s says nothing' % field)

    def test_every_field_of_the_move_table_has_a_line(self):
        self.check(dex.MOVE_FIELDS, Moves)

    def test_every_field_of_the_pokedex_has_a_line(self):
        self.check(dex.DEX_FIELDS, pokedex)

    def test_an_unwired_field_is_read_by_no_file_of_the_rule_code(self):
        # when a rule fix makes the engine read one, its line becomes 'read' here and the difference is declared
        for account, rows in ((dex.MOVE_FIELDS, Moves), (dex.DEX_FIELDS, pokedex)):
            for field, (status, _) in account.items():
                if status == 'unwired' and any(field in row for row in rows.values() if isinstance(row, dict)):
                    self.assertEqual(readers_of(field), [], '%s is called unwired but is read' % field)

    def test_a_read_field_is_read_by_the_rule_code(self):
        for account in (dex.MOVE_FIELDS, dex.DEX_FIELDS):
            for field, (status, _) in account.items():
                if status in ('read', 'read by the team reader'):
                    self.assertTrue(readers_of(field), '%s is called read but no file of the rule code has it' % field)


class TheTablesOfNames(unittest.TestCase):
    """The tables of names come from the data the move table and the pokedex come from."""

    def test_every_name_the_presets_carry_is_in_the_tables(self):
        # (that the 500 presets load is held by tests/test_read_team.py and tests/test_team_text.py)
        carry = rule_corpus.what_the_presets_carry()
        self.assertGreater(len(carry['ability']), 100)
        for kind in ('ability', 'item', 'move'):
            names = {name for name in carry[kind] if name}
            missing = sorted(name for name in names if dex.id_of(kind, name) is None)
            self.assertEqual(missing, [], 'names of %s the data tables do not have' % kind)

    def test_no_two_ids_have_one_name(self):
        for kind in hooks.KINDS:
            names = [dex.name_of(kind, one) for one in dex.rows(kind)]
            self.assertEqual(len(names), len(set(names)), kind)

    def test_what_is_of_the_seventh_generation(self):
        for kind, known, later in (('move', 'freezedry', 'maxflare'), ('ability', 'speedboost', 'wellbakedbody'),
                                   ('item', 'leftovers', 'blunderpolicy'), ('item', 'airballoon', 'punchingglove')):
            self.assertTrue(dex.of_the_generation(kind, known), known)
            self.assertFalse(dex.of_the_generation(kind, later), later)
        self.assertEqual(dex.of_the_generation('move', 'freezedry'), True)       # num 554: of the seventh generation
        self.assertEqual([dex.id_of('move', name) for name in ('Hidden Power Fire', 'Hidden Power [Fire]')],
                         ['hiddenpowerfire', None])


class TheInventoryTool(unittest.TestCase):
    """``tools/rule_names.py`` finds a comparison of every class of name there is."""

    SAMPLE = '''
def f(pkm, move, env, target, players):
    ability = pkm.ability
    if ability == 'Intimidate':
        pass
    if pkm.item == 'Leftovers':
        pass
    if move['name'] == 'Tackle':
        pass
    if env.weather == 'RainDance':
        pass
    if env.terrain == 'grassyterrain':
        pass
    if pkm.status == 'brn':
        pass
    if pkm.vstatus['taunt']:
        pass
    if env.sidecond['spikes']:
        pass
    if target.attr == 'Flying':
        pass
    if pkm.name == 'Ditto':
        pass
    if pkm.move_infos[2]['name'] == 'Splash':
        pass
    return ability in ('Sturdy', 'Rock Head')
'''

    def test_every_class_is_found(self):
        tables = rule_names.tables_of_names(ROOT)
        with tempfile.TemporaryDirectory() as folder:
            os.makedirs(os.path.join(folder, 'engine'))
            with open(os.path.join(folder, 'engine', 'sample.py'), 'w', encoding='utf-8') as handle:
                handle.write(self.SAMPLE)
            sites = rule_names.scan(folder, ['engine/sample.py'], tables)
        found = {site['class'] for site in sites}
        self.assertLessEqual({'ability', 'item', 'move', 'weather', 'terrain', 'status', 'volatile', 'field', 'type',
                              'species'}, found)
        self.assertEqual(len([s for s in sites if s['class'] == 'ability']), 2)      # the alias compared, and looked up in a tuple
        self.assertEqual(len([s for s in sites if s['class'] == 'move']), 2)         # by its row's name, and by the name of a slot

    def test_a_string_that_is_no_name_of_the_game_is_no_site(self):
        tables = rule_names.tables_of_names(ROOT)
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'sample.py'), 'w', encoding='utf-8') as handle:
                handle.write("def g(x, env):\n    return x.kind == 'withdraw' or env.round == 3\n")
            self.assertEqual(rule_names.scan(folder, ['sample.py'], tables), [])

    def test_the_inventory_of_the_engine_names_what_the_plan_counted(self):
        # the numbers of docs/plans/STAGE5_RULES.md section 2.2 are of another, coarser count; these must stay close
        sites = [s for s in rule_names.scan(ROOT, rule_names.files_of(ROOT), rule_names.tables_of_names(ROOT))
                 if s['scope'] == 'rule']
        by_class = {}
        for site in sites:
            by_class.setdefault(site['class'], set()).update(site['names'])
        self.assertGreater(len(by_class['ability']), 150)
        self.assertGreater(len(by_class['item']), 30)
        self.assertGreater(len(by_class['move']), 90)
        self.assertIn('Speed Boost', by_class['ability'])
        self.assertIn('Freeze-Dry', by_class['move'])


class TheNumbersOfTheSeventhGeneration(unittest.TestCase):
    """The constants are written down with what the engine uses today: where the two differ it is a rule fix to come
    (pending entries 47-50), and this test is changed with that fix, never before."""

    def test_where_the_engine_already_plays_by_them(self):
        self.assertEqual([gen7.STAGE_MULT(n) for n in range(-6, 7)], [calc_stat_lv(n) for n in range(-6, 7)])
        self.assertEqual(len(gen7.DAMAGE_ROLLS), 16)

    def test_where_it_does_not_yet(self):
        self.assertNotEqual(gen7.CRIT_RATE[0], get_ct(0))            # 1/24 against 1/16
        self.assertNotEqual(gen7.ACC_STAGE_MULT(1), calc_stat_lv(1))  # 4/3 against 3/2
        self.assertEqual((gen7.TERRAIN_POWER, gen7.CONFUSION_SELF_HIT, gen7.PP_MULTIPLIER), (1.5, 1 / 3, 1.6))


class TheStateOfBatch5a(unittest.TestCase):
    """Batch 5a lays the skeleton down and changes no line of the engine's rule code: the registries are empty and
    nothing asks them.  The first batch that moves a rule in (5b) changes this test with its first ask."""

    def test_the_registries_are_empty(self):
        self.assertEqual(hooks.registered(), {'move': {'move': []}, 'ability': {}, 'item': {}, 'field': {}, 'volatile': {}})

    def test_no_file_of_the_rule_code_imports_the_registries(self):
        for path in rule_files():
            with open(path, encoding='utf-8') as handle:
                source = handle.read()
            self.assertIsNone(re.search(r'^\s*(from|import)\s+engine\.hooks\b|^\s*from\s+engine\s+import\s+.*\bhooks\b',
                                        source, re.M), os.path.basename(path))

    def test_of_the_layer_only_the_tables_of_the_field_are_imported_and_by_env_only(self):
        """Batch 5b, its first pull request: ``Env`` reads the declaration tables of the field states
        (``engine/rules/field.py``) and nothing else of the rule code imports anything of the layer.  The second
        pull request of 5b changes this with its first handler module."""
        importers = {}
        for path in rule_files():
            with open(path, encoding='utf-8') as handle:
                source = handle.read()
            for module in re.findall(r'^\s*(?:from\s+(engine\.(?:hooks|rules|effects)[\w.]*)\s+import|import\s+'
                                     r'(engine\.(?:hooks|rules|effects)[\w.]*))', source, re.M):
                importers.setdefault(os.path.basename(path), set()).add(module[0] or module[1])
        self.assertEqual(importers, {'env.py': {'engine.rules.field'}})


class TheLayerIsInnocuous(unittest.TestCase):
    """Every file of the rule layer is known here and imports only what it is given; nothing in the layer tells, draws,
    reads the clock or opens a file.  A rule that does one of these stays in the code that settles (``engine/mon.py``,
    ``main/utils.py``) or asks for it at a hook point that says so (the plan's section 3.3); a module added to the layer
    is guarded from the day it is added, and must be entered here first."""

    GIVEN = {
        'engine/hooks.py': {'data.dex'},
        'engine/effects/__init__.py': set(),
        'engine/rules/__init__.py': set(),
        'engine/rules/field.py': set(),
        'data/dex.py': {'data.abilities', 'data.items', 'data.moves'},
        'data/rules/__init__.py': set(),
        'data/rules/gen7.py': set(),
    }

    def _tree(self, rel):
        with open(os.path.join(ROOT, rel), encoding='utf-8') as handle:
            return ast.parse(handle.read())

    def imports_of(self, rel):
        tree = self._tree(rel)
        got = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        got |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        return got

    def test_every_file_of_the_layer_is_entered_here(self):
        self.assertEqual(rule_names.layer_files(ROOT), sorted(self.GIVEN),
                         'a file of the rule layer was added or removed: enter it here with what it may import')

    def test_each_imports_only_what_it_is_given(self):
        for rel in sorted(self.GIVEN):
            self.assertEqual(self.imports_of(rel), self.GIVEN[rel], rel)

    def test_nothing_in_the_layer_tells_draws_reads_the_clock_or_opens_a_file(self):
        for rel in sorted(self.GIVEN):
            tree = self._tree(rel)
            names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
            self.assertEqual(names & {'print', 'open', 'input', 'emit', 'random', 'time'}, set(), rel)
            self.assertEqual(attributes & {'rng', 'outlet', 'uniform', 'randint', 'choice', 'random', 'time'}, set(), rel)

    def test_a_module_of_the_layer_that_draws_is_seen(self):
        # the guard reads the files of the tree: a copy of one that draws is caught by the same reading
        with tempfile.TemporaryDirectory() as folder:
            copy = os.path.join(folder, 'hooks.py')
            with open(os.path.join(ROOT, 'engine', 'hooks.py'), encoding='utf-8') as handle:
                text = handle.read()
            with open(copy, 'w', encoding='utf-8') as handle:
                handle.write(text + '\n\ndef a_rule(env):\n    return env.rng.uniform(0.85, 1)\n')
            tree = ast.parse(open(copy, encoding='utf-8').read())
            attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        self.assertTrue(attributes & {'rng', 'uniform'}, 'the reading of the guard sees a draw')


if __name__ == '__main__':
    unittest.main()
