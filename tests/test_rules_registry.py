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
* the state of the batches: only the field has handlers, where the query side reads the field (batch 5b); only
  ``engine/queries.py`` and ``data/keys.py`` ask the registries (``TheStateOfTheBatch``);
* a handler of the field is registered for a key of the field's tables only, the field is asked as states that may
  be on together, and the handler modules load whichever module is imported first (``TheFieldIsAsked``);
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
from engine.queries import calc_acc_lv, calc_stat_lv, get_ct               # noqa: E402

RULE_CODE = ['engine', 'ai/players.py', 'data/teams.py']
STATUSES = ('read', 'read by the team reader', 'unwired', 'text', 'later', 'number')


def rule_files():
    """The path of every Python file of the rule code (the registries and package markers left out)."""
    found = []
    for one in RULE_CODE:
        path = os.path.join(ROOT, one)
        if os.path.isdir(path):
            for base, _, names in sorted(os.walk(path)):
                found += [os.path.join(base, name) for name in sorted(names)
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
        # the decorator refuses when it is called, before a handler is even given; nothing is registered by what
        # was refused
        before = hooks.registered()
        for refuse in (lambda: hooks.ability('end_of_turn', 'nosuchability'), lambda: hooks.item('damage', 'nosuchitem'),
                       lambda: hooks.move('nosuchmove'), lambda: hooks.field('stats', 'sunny'),
                       lambda: hooks.status('before_move', 'sleep')):
            with self.assertRaises(hooks.UnknownName):
                refuse()
        self.assertEqual(hooks.registered(), before)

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
            self.assertIn('Freeze-Dry', hooks.MOVE_HOOKS)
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
        # Migrated handlers are tracked in the registry instead of literal comparisons.
        known_abilities = by_class['ability'].union(*hooks.registered()['ability'].values())
        known_items = by_class['item'].union(*hooks.registered()['item'].values())
        known_moves = by_class['move'].union(*hooks.registered()['move'].values())
        self.assertGreater(len(known_abilities), 150)
        self.assertGreater(len(known_items), 30)
        self.assertGreater(len(known_moves), 90)
        self.assertIn('Speed Boost', known_abilities)
        self.assertIn('Freeze-Dry', known_moves)


class TheNumbersOfTheSeventhGeneration(unittest.TestCase):
    """The constants of ``data/rules/gen7.py`` are wired into the engine since stage 5 rule fixes R2
    (pending entries 47-50)."""

    def test_where_the_engine_already_plays_by_them(self):
        self.assertEqual([gen7.STAGE_MULT(n) for n in range(-6, 7)], [calc_stat_lv(n) for n in range(-6, 7)])
        self.assertEqual([gen7.ACC_STAGE_MULT(n) for n in range(-6, 7)], [calc_acc_lv(n) for n in range(-6, 7)])
        self.assertEqual(list(gen7.CRIT_RATE), [get_ct(n) for n in range(4)])
        self.assertEqual(len(gen7.DAMAGE_ROLLS), 16)
        self.assertEqual((gen7.TERRAIN_POWER, gen7.GRASSY_TERRAIN_HALVED, gen7.CONFUSION_SELF_HIT, gen7.PP_MULTIPLIER),
                         (1.5, ('Earthquake', 'Bulldoze', 'Magnitude'), 1 / 3, 1.6))


class TheStateOfTheBatch(unittest.TestCase):
    """Registrations after field-state and status migration."""

    ABILITY = {
        'block_held_item': ['Klutz'],
        'block_berry_use': ['Unnerve'],
        'keep_item': ['Sticky Hold'],
        'paralysis_speed': ['Quick Feet'],
        'grounded': ['Levitate'],
        'poison_immunity': ['Immunity'],
        'always_hits': ['No Guard'],
        'block_ohko': ['Sturdy'],
        'ignore_burn_damage_penalty': ['Guts'],
        'reverse_aura': ['Aura Break'],
        'suppress_abilities': ['Neutralizing Gas'],
        'sleep_countdown': ['Early Bird'],
        'turned_away': ['Telepathy'],
        'bypass_status_immunity': ['Corrosion'],
        'extra_hit': ['Parental Bond'],
        'can_choose': ['Truant'],
        'trap_opponent': ['Arena Trap', 'Magnet Pull', 'Shadow Tag'],
        'stats': ['Defeatist', 'Guts', 'Huge Power', 'Hustle', 'Marvel Scale', 'Pure Power', 'Quick Feet', 'Tangled Feet'],
        'weight': ['Heavy Metal', 'Light Metal'],
        'critical_stage': ['Super Luck'],
        'critical_hit': ['Merciless', 'Sniper'],
        'stab': ['Adaptability'],
        'offensive_damage_early': ['Analytic', 'Blaze', 'Flare Boost', 'Flash Fire', 'Mega Launcher',
                                   'Overgrow', 'Sheer Force', 'Swarm', 'Torrent', 'Toxic Boost'],
        'damage_aura': ['Dark Aura', 'Fairy Aura'],
        'offensive_damage_late': ['Iron Fist', 'Neuroforce', 'Reckless', 'Rivalry', 'Sand Force',
                                  'Strong Jaw', 'Technician', 'Tinted Lens', 'Tough Claws', 'Water Bubble'],
        'defensive_damage': ['Dry Skin', 'Filter', 'Fluffy', 'Heatproof', 'Multiscale', 'Prism Armor',
                             'Shadow Shield', 'Solid Rock', 'Thick Fat', 'Water Bubble'],
        'absorb_move': ['Dry Skin', 'Flash Fire', 'Lightning Rod', 'Motor Drive', 'Sap Sipper', 'Storm Drain',
                        'Volt Absorb', 'Water Absorb'],
        'block_by_move_flag': ['Bulletproof', 'Soundproof'],
        'bypass_type_immunity': ['Scrappy'],
        'block_by_effectiveness': ['Wonder Guard'],
        'accuracy': ['Compound Eyes', 'Victory Star'],
        'accuracy_target': ['Wonder Skin'],
        'accuracy_late': ['Hustle'],
        'priority': ['Gale Wings', 'Prankster', 'Triage'],
        'hit_count': ['Skill Link'],
        'contact_before_item': ['Iron Barbs', 'Mummy', 'Rough Skin'],
        'contact_after_item': ['Aftermath', 'Cute Charm', 'Effect Spore', 'Flame Body', 'Gooey', 'Pickpocket',
                               'Poison Point', 'Poison Touch', 'Static'],
        'item_after_hit': ['Magician'],
        'after_hit_by_move': ['Cursed Body'],
        'remove_secondary_effects': ['Sheer Force'],
        'prevent_secondary_effect': ['Shield Dust'],
        'secondary_chance': ['Serene Grace'],
        'after_secondary_effect': ['Stench'],
        'prevent_recoil': ['Rock Head'],
        'block_critical_hit': ['Battle Armor', 'Shell Armor'],
        'ignore_target_ability': ['Mold Breaker', 'Teravolt', 'Turboblaze'],
        'ignore_stat_stages': ['Unaware'],
        'before_move': ['Truant'],
        'prevent_flinch': ['Inner Focus'],
        'after_flinch': ['Steadfast'],
        'pp_cost': ['Pressure'],
        'move_type': ['Aerilate', 'Galvanize', 'Liquid Voice', 'Normalize', 'Pixilate', 'Refrigerate'],
        'block_self_destruct': ['Damp'],
        'prepare_move': ['Protean', 'Stance Change'],
        'reflect_move': ['Magic Bounce'],
        'before_priority': ['Queenly Majesty'],
        'before_entry_hazards': ['Illusion'],
        'switch_in': ['Air Lock', 'Anticipation', 'Aura Break', 'Cloud Nine', 'Dark Aura', 'Delta Stream',
                      'Desolate Land', 'Download', 'Drizzle', 'Drought', 'Electric Surge', 'Fairy Aura', 'Frisk',
                      'Grassy Surge', 'Imposter', 'Intimidate', 'Misty Surge', 'Mold Breaker', 'Neutralizing Gas',
                      'Pressure', 'Primordial Sea', 'Psychic Surge', 'Sand Stream', 'Snow Warning', 'Trace',
                      'Unnerve'],
        'before_field_status': ['Flower Veil', 'Leaf Guard'],
        'before_status': ['Immunity', 'Insomnia', 'Sweet Veil', 'Vital Spirit', 'Water Bubble', 'Water Veil'],
        'after_status_type': ['Limber', 'Magma Armor'],
        'after_status': ['Synchronize'],
        'before_volatile': ['Oblivious'],
        'before_volatile_duration': ['Own Tempo'],
        'heal': ['Liquid Ooze'],
        'boost': ['Contrary', 'Simple'],
        'before_stat_drop': ['Big Pecks', 'Clear Body', 'Flower Veil', 'Full Metal Body', 'Hyper Cutter',
                             'Keen Eye', 'Mirror Armor', 'White Smoke'],
        'after_stat_drop': ['Competitive', 'Defiant'],
        'item_used_or_lost': ['Unburden'],
        'ally_item_used': ['Symbiosis'],
        'before_ability_replaced': ['Battle Bond', 'Comatose', 'Disguise', 'Flower Gift', 'Forecast', 'Illusion',
                                    'Multitype', 'Power Construct', 'Power of Alchemy', 'RKS System', 'Receiver',
                                    'Schooling', 'Shields Down', 'Stance Change', 'Trace', 'Truant', 'Zen Mode'],
        'ability_replaced': ['Air Lock', 'Cloud Nine', 'Delta Stream', 'Desolate Land', 'Neutralizing Gas',
                             'Primordial Sea'],
        'before_damage': ['Magic Guard'],
        'damage': ['Heatproof'],
        'bypass_substitute': ['Infiltrator'],
        'block_hit': ['Disguise'],
        'after_dealing_damage': ['Battle Bond', 'Beast Boost', 'Moxie'],
        'after_opponent_faints': ['Soul-Heart'],
        'after_damage': ['Color Change', 'Illusion', 'Justified', 'Weak Armor'],
        'berry_threshold': ['Gluttony'],
        'after_recovery_berries': ['Emergency Exit'],
        'before_faint': ['Sturdy'],
        'before_forced_switch': ['Suction Cups'],
        'before_residual': ['Poison Heal'],
        'poison_damage': ['Magic Guard', 'Poison Heal'],
        'weather_at_end_of_turn': ['Dry Skin', 'Hydration', 'Ice Body', 'Overcoat', 'Rain Dish', 'Sand Force', 'Solar Power'],
        'boost_at_end_of_turn': ['Moody', 'Speed Boost'],
        'end_of_turn': ['Bad Dreams', 'Harvest', 'Shed Skin'],
        'before_switch_out': ['Air Lock', 'Cloud Nine', 'Delta Stream', 'Desolate Land', 'Neutralizing Gas',
                              'Primordial Sea'],
        'switch_out': ['Natural Cure', 'Regenerator'],
    }
    STATUS = {'before_move': ['frz', 'par', 'slp']}
    VOLATILE = {
        'before_status': ['substitute', 'uproar'],
        'before_volatile_guard': ['substitute'],
        'before_volatile': ['attract', 'banefulbunker', 'confusion', 'disable', 'encore', 'endure', 'kingsshield',
                            'nightmare', 'partiallytrapped', 'protect', 'spikyshield', 'substitute', 'taunt', 'yawn'],
        'before_move': ['attract', 'confusion', 'encore', 'flinch', 'healblock', 'mustrecharge', 'powder', 'snatch', 'taunt'],
        'before_heal': ['healblock'],
        'before_forced_switch': ['ingrain'],
        'protect_contact': ['banefulbunker', 'kingsshield', 'spikyshield'],
        'end_of_turn': ['aquaring', 'curse', 'ingrain', 'nightmare', 'partiallytrapped', 'yawn'],
        'may_switch_or_act': ['disable', 'encore', 'healblock', 'ingrain', 'mustrecharge', 'partiallytrapped', 'taunt', 'torment'],
        'critical_stage': ['laserfocus'],
        'power': ['charge'],
        'move_type': ['electrify'],
    }

    FIELD = {
        'stats': ['RainDance', 'Sandstorm', 'desolateland', 'electricterrain', 'hail', 'primordialsea', 'sunnyday',
                  'tailwind', 'wonderroom'],
        'power_and_damage': ['RainDance', 'auroraveil', 'desolateland', 'electricterrain', 'grassyterrain',
                             'lightscreen', 'mistyterrain', 'mudsport', 'primordialsea', 'psychicterrain', 'reflect',
                             'sunnyday', 'watersport'],
        'accuracy': ['RainDance', 'desolateland', 'hail', 'primordialsea', 'sunnyday'],
        'turned_away': ['desolateland', 'primordialsea'],
        'type_effectiveness': ['deltastream'],
        'priority': ['trickroom'],
        'grounded': ['gravity'],
        'item_in_force': ['magicroom'],
        'may_switch_or_act': ['fairylock'],
        'move_type': ['iondeluge'],
        'block_critical_hit': ['luckychant'],
        'before_status': ['electricterrain', 'mistyterrain', 'safeguard'],
        'before_stat_drop': ['mist'],
        'end_of_turn': ['Sandstorm', 'Wish', 'grassyterrain', 'hail'],
        'future_attack': ['future'],
        'switch_in': ['electricterrain', 'grassyterrain', 'heal', 'healingwish', 'lunardance', 'mistyterrain',
                      'psychicterrain'],
        'entry_hazards': ['spikes', 'stealthrock', 'stickyweb', 'toxicspikes'],
        'before_move': ['craftyshield', 'matblock', 'wideguard'],
        'before_priority': ['psychicterrain', 'quickguard'],
    }

    @staticmethod
    def rule_code_outside_the_layer():
        """The files of the rule code that are not the rule layer's own (a handler module is of the layer)."""
        layer = set(rule_names.layer_files(ROOT))
        return [path for path in rule_files() if os.path.relpath(path, ROOT) not in layer]

    def what_they_import(self, paths):
        """``{the file: what it imports of the rule layer}`` -- the registries and the packages of effects and rules."""
        importers = {}
        for path in paths:
            with open(path, encoding='utf-8') as handle:
                source = handle.read()
            for module in re.findall(r'^\s*(?:from\s+(engine\.(?:hooks|rules|effects)[\w.]*)\s+import|import\s+'
                                     r'(engine\.(?:hooks|rules|effects)[\w.]*))|^\s*from\s+engine\s+import\s+(hooks)\b',
                                     source, re.M):
                importers.setdefault(os.path.basename(path), set()).add(
                    module[0] or module[1] or 'engine.' + module[2])
        return importers

    ITEM = {
        'may_switch_or_act': ['Assault Vest', 'Choice Band', 'Choice Scarf', 'Choice Specs'],
        'bypass_trap': ['Shed Shell'],
        'grounded': ['Air Balloon'],
        'stats': ['Assault Vest', 'Choice Band', 'Choice Scarf', 'Choice Specs', 'Eviolite', 'Thick Club'],
        'critical_stage': ['Razor Claw', 'Scope Lens'],
        'offensive_damage_item': [
            'Black Belt', 'Black Glasses', 'Charcoal', 'Draco Plate', 'Dragon Fang', 'Dread Plate',
            'Earth Plate', 'Expert Belt', 'Fist Plate', 'Flame Plate', 'Hard Stone', 'Icicle Plate',
            'Insect Plate', 'Iron Plate', 'Life Orb', 'Magnet', 'Meadow Plate', 'Metal Coat', 'Metronome',
            'Mind Plate', 'Miracle Seed', 'Muscle Band', 'Mystic Water', 'Never-Melt Ice', 'Normal Gem',
            'Odd Incense', 'Pixie Plate', 'Poison Barb', 'Rock Incense', 'Rose Incense', 'Sea Incense',
            'Sharp Beak', 'Silk Scarf', 'Silver Powder', 'Sky Plate', 'Soft Sand', 'Soul Dew', 'Spell Tag',
            'Splash Plate', 'Spooky Plate', 'Stone Plate', 'Toxic Plate', 'Twisted Spoon',
            'Wave Incense', 'Wise Glasses', 'Zap Plate',
        ],
        'defensive_damage_item': [
            'Babiri Berry', 'Charti Berry', 'Chilan Berry', 'Chople Berry', 'Coba Berry', 'Colbur Berry',
            'Haban Berry', 'Kasib Berry', 'Kebia Berry', 'Occa Berry', 'Passho Berry', 'Payapa Berry',
            'Rindo Berry', 'Shuca Berry', 'Tanga Berry', 'Wacan Berry', 'Yache Berry',
        ],
        'accuracy': ['Wide Lens', 'Zoom Lens'],
        'accuracy_target': ['Bright Powder'],
        'after_status': ['Lum Berry'],
        'after_volatile': ['Mental Herb'],
        'heal': ['Big Root'],
        'after_stat_drop': ['White Herb'],
        'after_damage': ['Air Balloon', 'Weakness Policy'],
        'recovery_berry': ['Aguav Berry', 'Figy Berry', 'Iapapa Berry', 'Mago Berry', 'Sitrus Berry', 'Wiki Berry'],
        'stat_berry': ['Apicot Berry', 'Ganlon Berry', 'Liechi Berry', 'Petaya Berry', 'Salac Berry'],
        'before_residual': ['Leftovers'],
        'after_terrain_end_of_turn': ['Black Sludge'],
        'end_of_turn': ['Flame Orb', 'Toxic Orb'],
        'before_faint': ['Focus Sash'],
        'switch_in': ['Air Balloon'],
        'before_charge': ['Power Herb'],
        'before_move': ['Choice Band', 'Choice Scarf', 'Choice Specs'],
        'after_hit_switch': ['Eject Button', 'Red Card'],
        'contact_item': ['Rocky Helmet'],
        'after_move_damage': ['Life Orb'],
        'after_move_heal': ['Shell Bell'],
    }

    MOVE = {
        'move': [
            'Acupressure', 'After You', 'Aromatherapy', 'Assist', 'Belly Drum', 'Bestow', 'Block', 'Camouflage',
            'Conversion', 'Conversion ex', 'Copycat', 'Curse', 'Defog', 'Entrainment', "Forest's Curse",
            'Gastro Acid', 'Guard Split', 'Guard Swap', 'Haze', 'Heal Bell', 'Heart Swap', 'Instruct', 'Lock-On',
            'Me First', 'Mean Look', 'Mimic', 'Mind Reader', 'Mirror Move', 'Moonlight', 'Morning Sun',
            'Nature Power', 'Pain Split', 'Parting Shot', 'Perish Song', 'Power Split', 'Power Swap', 'Psych Up',
            'Psycho Shift', 'Quash', 'Recycle', 'Reflect Type', 'Refresh', 'Rest', 'Roar', 'Roost', 'Shore Up',
            'Simple Beam', 'Skill Swap', 'Soak', 'Speed Swap', 'Spider Web', 'Spite', 'Strength Sap', 'Switcheroo',
            'Synthesis', 'Topsy-Turvy', 'Trick', 'Trick-or-Treat', 'Venom Drench', 'Whirlwind', 'Worry Seed',
        ],
        'before_turn': ['Focus Punch'],
        'move_type': ['Natural Gift', 'Weather Ball'],
        'before_move_use': ['Burn Up'],
        'break_protect': ['Feint'],
        'before_move_gate': [
            'Baton Pass', 'Bide', 'Celebrate', 'Destiny Bond', 'Electrify', 'Fake Out', 'First Impression',
            'Focus Punch', 'Happy Hour', 'Healing Wish', 'Helping Hand', 'Lunar Dance', 'Mat Block',
            'Natural Gift', 'Sleep Talk', 'Snore', 'Splash', 'Sucker Punch', 'Transform',
        ],
        'before_hit_effect': ['Mind Blown'],
        'on_miss': ['Bide', 'High Jump Kick', 'Jump Kick'],
        'hit_count': ['Water Shuriken'],
        'hit_powers': ['Beat Up'],
        'before_hits': ['Brick Break', 'Ice Ball', 'Psychic Fangs', 'Rollout'],
        'on_hit': [
            'Anchor Shot', 'Covet', 'Hidden Power Fire', 'Knock Off', 'Scald', 'Spirit Shackle', 'Steam Eruption',
            'Thief', 'Thousand Waves',
        ],
        'after_hit_switch': ['Baton Pass', 'Circle Throw', 'Dragon Tail', 'U-turn', 'Volt Switch'],
        'after_attack': [
            'Bide', 'Clangorous Soulblaze', 'Genesis Supernova', 'Ice Ball', 'Outrage', 'Petal Dance',
            'Plasma Fists', 'Rapid Spin', 'Rollout', 'Thrash', 'Triple Axel', 'Triple Kick', 'Uproar',
        ],
        'after_attack_item': ['Burn Up', 'Incinerate'],
        'secondary_effect': ['Tri Attack'],
        'fixed_damage': ['Bide', 'Counter', 'Endeavor', 'Guardian of Alola', 'Mirror Coat', "Nature's Madness", 'Super Fang'],
        'power': [
            'Acrobatics', 'Avalanche', 'Beat Up', 'Crush Grip', 'Earthquake', 'Electro Ball', 'Flail', 'Frustration',
            'Grass Knot', 'Gyro Ball', 'Heat Crash', 'Heavy Slam', 'Knock Off', 'Low Kick', 'Payback', 'Punishment',
            'Pursuit', 'Return', 'Revenge', 'Reversal', 'Stored Power', 'Water Shuriken', 'Wring Out',
        ],
        'attack_defense': ['Foul Play'],
        'damage_modifier': ['Facade', 'Ice Ball', 'Rollout', 'Triple Axel', 'Triple Kick'],
        'ignore_burn_damage_penalty': ['Facade'],
        'reaches_off_field': ['Earthquake', 'Thunder'],
        'turned_away_status': ['Thunder Wave'],
        'type_effectiveness': ['Flying Press', 'Freeze-Dry', 'Struggle'],
        'bypass_type_immunity': ['Bide', 'Struggle'],
        'targets_self': ['Bide', 'Curse'],
    }

    def test_field_status_and_ability_registrations(self):
        self.assertEqual(hooks.registered(), {
            'move': self.MOVE, 'ability': self.ABILITY, 'item': self.ITEM, 'field': self.FIELD,
            'status': self.STATUS, 'volatile': self.VOLATILE,
        })
        for point, keys in self.VOLATILE.items():
            module = 'status_query' if point in hooks.QUERY_POINTS else 'status_settle'
            for key in keys:
                self.assertEqual(hooks.VOLATILE_HOOKS[point][key].__module__, 'engine.rules.' + module)


    def test_the_ones_who_ask_the_registries(self):
        """The files outside the layer that ask the registries (query side: queries.py, legality.py, keys.py;
        settle side: mon.py, env.py, utils.py); env.py also reads the field tables, mon.py the tables of 5c/5e
        (``engine.rules``), pokemon.py the volatile table, utils.py the shared move effects and move tables,
        data/derived.py the Z-power overrides table, and engine/ids.py re-exports the item and move tables."""
        paths = self.rule_code_outside_the_layer()
        importers = self.what_they_import(paths)
        self.assertEqual(importers, {'env.py': {'engine.hooks', 'engine.rules.field'},
                                     'legality.py': {'engine.hooks'},
                                     'mon.py': {'engine.hooks', 'engine.rules', 'engine.rules.moves'},
                                     'players.py': {'engine.rules.items'},      # ai/players.py, the seats' base class (stage 6d)
                                     'pokemon.py': {'engine.rules', 'engine.rules.items'},
                                     'project.py': {'engine.rules.items'},
                                     'queries.py': {'engine.hooks', 'engine.rules.items', 'engine.rules.moves'},
                                     'turn.py': {'engine.rules.items'},
                                     'utils.py': {'engine.effects', 'engine.hooks', 'engine.rules.moves'}})

    def test_the_rest_of_the_rule_code_does_not_ask_yet(self):
        """Pokemon and turn flow still ask no registry (their batches come later)."""
        importers = self.what_they_import(rule_files())
        for name in ('pokemon.py', 'turn.py'):
            self.assertNotIn('engine.hooks', importers.get(name, set()), name)


class TheFieldIsAsked(unittest.TestCase):
    """The field is not one name but states that may be on together: they are asked by kind, in the order their
    handlers registered, and only those that are on answer."""

    def setUp(self):
        from engine.env import Env
        self.env = Env()

    def on(self, **states):
        """Set states as the engine leaves them: ``weather=…``, ``terrain=…``, ``pseudo={'key': rounds}``,
        ``side=(pid, {'key': rounds})``, ``slot=(pid, {'key': value})``."""
        if 'weather' in states:
            self.env.weather = self.env.real_weather = states['weather']
        if 'terrain' in states:
            self.env.terrain = states['terrain']
        for key, value in states.get('pseudo', {}).items():
            self.env.pseudo_weather[key] = value
        pid, told = states.get('side', (0, {}))
        self.env.side_condition[pid].update(told)
        pid, told = states.get('slot', (0, {}))
        self.env.slot_condition[pid].update(told)

    def test_a_key_that_is_not_a_state_of_the_field_is_refused(self):
        for refuse in (lambda: hooks.field('stats', 'sunny'), lambda: hooks.field('stats', 'Weather.Sandstorm'),
                       lambda: hooks.field('stats', 'Speed Boost')):
            with self.assertRaises(hooks.UnknownName):
                refuse()

    def test_every_handler_of_the_field_lives_in_the_module_of_its_side(self):
        # query-side handlers live in field_query (read-only), settle-side handlers live in field_settle
        for point, keys in TheStateOfTheBatch.FIELD.items():
            self.assertIn(point, hooks.POINTS, point)
            self.assertTrue(keys, point)
            want = 'engine.rules.field_query' if point in hooks.QUERY_POINTS else 'engine.rules.field_settle'
            for key in keys:
                self.assertEqual(hooks.FIELD_HOOKS[point][key].__module__, want, (point, key))

    def test_the_one_in_force_answers_and_the_others_do_not(self):
        grounded = lambda pkm: True                                  # noqa: E731  (the point gives it; here: always)
        self.assertEqual(hooks.ask_field('priority', self.env), [])
        self.on(pseudo={'trickroom': 3})
        self.assertEqual(hooks.ask_field('priority', self.env), [True])
        self.on(pseudo={'trickroom': 0, 'fairylock': 3})
        self.assertEqual(hooks.ask_field('priority', self.env), [])             # registered for nothing at this point
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, move_type='Fire', category='Special',
                                         grounded=grounded), [])
        self.on(weather='sunnyday')
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, move_type='Fire', category='Special',
                                         grounded=grounded), [1.5])
        self.on(terrain='grassyterrain')
        grass = dict(move_type='Grass', category='Physical', user='the user', target='the target')
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, grounded=grounded, **grass),
                         [1.5])                # the grassy terrain answers for Grass; the sun does not (it answers Fire)
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, grounded=lambda pkm: False, **grass),
                         [])                   # the user is not on the ground: nothing answers for Grass
        fire = dict(move_type='Fire', category='Special', user='the user', target='the target')
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, grounded=grounded, **fire),
                         [1.5])                # the terrain answers nothing for Fire; the sun does
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, ('pseudo',), move_type='Grass',
                                         category='Physical', grounded=grounded), [])
        self.on(pseudo={'mudsport': 3, 'watersport': 3})
        fire = dict(move_type='Fire', category='Special', grounded=grounded)
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, ('pseudo',), **fire), [0.5])   # water sport
        self.on(weather=None)
        self.assertEqual(hooks.ask_field('power_and_damage', self.env, ('pseudo',), move_type='Electric',
                                         category='Special', grounded=grounded), [0.5])             # mud sport

    def test_a_side_is_asked_by_its_pokemon_and_a_slot_too(self):
        # the conditions of a side are had from the field by the Pokemon that sits there, as the rule had them
        # (``env.get_sidecond(pkm)``): a field may answer that its own way
        class There(object):
            pid = 1

        class Here(object):
            pid = 0

        self.on(side=(1, {'lightscreen': 3, 'reflect': 3}))
        given = dict(move_type='Normal', category='Physical')
        self.assertEqual(hooks.ask_side('power_and_damage', self.env, Here, **given), [])
        self.assertEqual(hooks.ask_side('power_and_damage', self.env, There, **given), [0.5])

        class OfTheOtherSide(object):              # a field that answers for the side it is asked of, whoever asks
            def __init__(self, field, pid):
                self._field, self._pid = field, pid

            def __getattr__(self, name):
                return getattr(self._field, name)

            def get_sidecond(self, pkm):
                return self._field.side_condition[self._pid]

        self.assertEqual(hooks.ask_side('power_and_damage', OfTheOtherSide(self.env, 1), Here, **given), [0.5])
        self.assertEqual(hooks.ask_side('power_and_damage', OfTheOtherSide(self.env, 0), There, **given), [])
        # ask_slot on an unused point with two handlers: all run by default, first=True stops after the first answer
        def first_h(env, **given):
            return 'first'

        def second_h(env, **given):
            return 'second'

        hooks.FIELD_HOOKS['before_move']['healingwish'] = first_h
        hooks.FIELD_HOOKS['before_move']['lunardance'] = second_h
        hooks.FIELD_AT['before_move']['slot'] = (('healingwish', first_h), ('lunardance', second_h))
        try:
            self.assertEqual(hooks.ask_slot('before_move', self.env, Here), [])
            self.on(slot=(0, {'healingwish': 1, 'lunardance': 1}))
            self.assertEqual(hooks.ask_slot('before_move', self.env, Here), ['first', 'second'])
            self.assertEqual(hooks.ask_slot('before_move', self.env, Here, first=True), ['first'])
            self.assertEqual(hooks.ask_slot('before_move', self.env, There), [])
        finally:
            del hooks.FIELD_HOOKS['before_move']['healingwish']
            del hooks.FIELD_HOOKS['before_move']['lunardance']
            hooks.FIELD_AT['before_move']['slot'] = ()
        self.assertEqual(hooks.ask_slot('before_move', self.env, Here), [])

    def test_what_the_point_gives_is_handed_on_positionally_or_by_keyword(self):
        # the questions the engine asks most pass what the point gives positionally (a third less than by keyword)
        seen = []
        SPE = 5

        def taking(env, ability, values, **rest):
            seen.append((ability, list(values), rest))
            values[SPE] = values[SPE] * 2

        hooks.FIELD_HOOKS['stats']['fairylock'] = taking
        hooks.FIELD_AT['stats']['pseudo'] += (('fairylock', taking),)
        try:
            self.on(pseudo={'fairylock': 1})
            values = [1, 2, 3, 4, 5, 6, 7]
            self.assertEqual(hooks.ask_field('stats', self.env, ('pseudo',), 'Swift Swim', values), [])     # it answers nothing: left out
            self.assertEqual(seen, [('Swift Swim', [1, 2, 3, 4, 5, 6, 7], {})])
            self.assertEqual(hooks.ask_field('stats', self.env, ('pseudo',), ability='Chlorophyll', values=values), [])
            self.assertEqual(hooks.ask_field('stats', self.env, ('pseudo',), 'Sand Rush', [9] * 7, extra='kept'), [])
        finally:
            del hooks.FIELD_HOOKS['stats']['fairylock']
            hooks.FIELD_AT['stats']['pseudo'] = hooks.FIELD_AT['stats']['pseudo'][:-1]
        self.assertEqual(seen[1:], [('Chlorophyll', [1, 2, 3, 4, 5, 12, 7], {}),
                                    ('Sand Rush', [9] * 7, {'extra': 'kept'})])
        self.assertEqual((values, hooks.registered()['field']), ([1, 2, 3, 4, 5, 24, 7], TheStateOfTheBatch.FIELD))

    def test_where_factors_multiply_the_handlers_are_asked_in_the_order_the_rules_multiplied(self):
        # the order of the lines of ``damage`` before the move: the terrain (Psychic, Electric, Grassy, Misty), the
        # weather (sun, rain), Mud Sport, Water Sport; and the walls of the side that is hit: Light Screen, Reflect,
        # Aurora Veil.  Today every factor but two is a half, which commutes exactly; a handler that answers anything
        # else depends on this order, so it is held.
        at = hooks.FIELD_AT['power_and_damage']
        self.assertEqual(list(at['terrain']), ['psychicterrain', 'electricterrain', 'grassyterrain', 'mistyterrain'])
        self.assertEqual(list(at['weather']), ['sunnyday', 'desolateland', 'RainDance', 'primordialsea'])
        self.assertEqual([key for key, _ in at['pseudo']], ['mudsport', 'watersport'])
        self.assertEqual([key for key, _ in at['side']], ['lightscreen', 'reflect', 'auroraveil'])
        self.assertEqual(hooks.THE_FIELD, ('terrain', 'weather', 'pseudo'))
        self.assertEqual(list(hooks.FIELD_AT['stats']['weather']),
                         ['sunnyday', 'desolateland', 'RainDance', 'primordialsea', 'Sandstorm', 'hail'])
        # settle-side order: switch slot elif chain and entry hazards
        self.assertEqual([key for key, _ in hooks.FIELD_AT['switch_in']['slot']], ['healingwish', 'lunardance', 'heal'])
        self.assertEqual([key for key, _ in hooks.FIELD_AT['entry_hazards']['side']],
                         ['toxicspikes', 'spikes', 'stickyweb', 'stealthrock'])

    def test_whichever_module_is_imported_first_the_handlers_are_there(self):
        # the registries import the handler modules at their end, and a handler module takes its decorator from the
        # registries: each of these was a way to make a cycle
        import json
        import subprocess
        import sys
        for first in ('engine.ids', 'data.keys', 'engine.hooks', 'engine.effects.status', 'engine.effects.attack',
                      'engine.rules.field_query', 'engine.rules.field_settle', 'engine.rules.status_query',
                      'engine.rules.status_settle', 'engine.rules.abilities', 'engine.rules.ability_status',
                      'engine.rules.ability_entry', 'engine.rules.ability_move', 'engine.rules.ability_hit',
                      'engine.rules.ability_query', 'engine.rules.items', 'engine.rules.item_settle',
                      'engine.rules.item_query', 'engine.rules.moves', 'engine.rules.moves_status',
                      'engine.rules.moves_settle', 'engine.rules.moves_query', 'engine.queries', 'engine.mon', 'engine.env', 'engine.utils'):
            done = subprocess.run([sys.executable, '-B', '-Wignore', '-c',
                                   'import %s; import engine.hooks as h, json; print(json.dumps(h.registered()))' % first],
                                  cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            self.assertEqual(done.returncode, 0, (first, done.stderr.decode('utf-8', 'replace')[-400:]))
            registries = json.loads(done.stdout.decode('utf-8').strip().splitlines()[-1])
            for kind in ('move', 'ability', 'item', 'field', 'status', 'volatile'):
                self.assertEqual(registries[kind], getattr(TheStateOfTheBatch, kind.upper()), first)


class TheLayerIsInnocuous(unittest.TestCase):
    """Every file of the rule layer is known here and imports only what it is given; nothing in the layer tells, draws,
    reads the clock or opens a file.  A rule that does one of these stays in the code that settles (``engine/mon.py``,
    ``engine/utils.py``) or asks for it at a hook point that says so (the plan's section 3.3); a module added to the layer
    is guarded from the day it is added, and must be entered here first."""

    GIVEN = {
        'engine/hooks.py': {'data.dex', 'engine.rules.field', 'engine.rules.field_query', 'engine.rules.field_settle',
                           'engine.rules.volatiles', 'engine.rules.statuses', 'engine.rules.status_query',
                           'engine.rules.status_settle', 'engine.rules.abilities', 'engine.rules.ability_status',
                           'engine.rules.ability_entry', 'engine.rules.ability_move', 'engine.rules.ability_hit',
                           'engine.rules.ability_query', 'engine.rules.item_settle', 'engine.rules.item_query',
                           'engine.rules.moves_status', 'engine.rules.moves_settle', 'engine.rules.moves_query'},
        'engine/effects/__init__.py': set(),
        'engine/effects/attack.py': {'engine.events', 'engine.hooks', 'engine.rules.moves'},
        'engine/effects/status.py': {'engine.events'},
        'engine/rules/__init__.py': set(),
        'engine/rules/abilities.py': {'engine.events', 'engine.hooks', 'engine.ids'},
        'engine/rules/ability_entry.py': {'engine.events', 'engine.hooks', 'engine.ids'},
        'engine/rules/ability_hit.py': {'engine.events', 'engine.hooks', 'engine.rules.items', 'engine.ids'},
        'engine/rules/ability_move.py': {'engine.events', 'engine.hooks', 'engine.ids'},
        'engine/rules/ability_query.py': {'engine.hooks'},
        'engine/rules/ability_status.py': {'engine.events', 'engine.hooks', 'engine.ids'},
        'engine/rules/field.py': set(),
        'engine/rules/field_query.py': {'data.rules.gen7', 'engine.hooks'},
        'engine/rules/field_settle.py': {'engine.events', 'engine.hooks', 'engine.ids'},
        'engine/rules/item_query.py': {'engine.hooks', 'engine.rules.items'},
        'engine/rules/item_settle.py': {'engine.events', 'engine.hooks'},
        'engine/rules/items.py': set(),
        'engine/rules/moves.py': set(),
        'engine/rules/moves_query.py': {'math', 'engine.hooks', 'engine.rules.items'},
        'engine/rules/moves_settle.py': {'engine.events', 'engine.hooks', 'engine.rules.items'},
        'engine/rules/moves_status.py': {'engine.events', 'engine.hooks', 'engine.rules.items',
                                         'engine.rules.moves', 'engine.ids'},
        'engine/rules/statuses.py': set(),
        'engine/rules/status_query.py': {'engine.hooks'},
        'engine/rules/status_settle.py': {'math', 'data.rules.gen7', 'engine.events', 'engine.hooks',
                                          'engine.rules.moves', 'engine.ids'},
        'engine/rules/volatiles.py': set(),
        'data/dex.py': {'data.abilities', 'data.items', 'data.moves'},
        'data/rules/__init__.py': set(),
        'data/rules/gen7.py': set(),
    }
    # settle-side handler modules may tell the log via engine.events.emit (guarded by tests/test_engine_report.py);
    # every other file of the layer forbids emit as well, and no file of the layer draws, prints, reads the clock or
    # opens a file
    SETTLE = {'engine/effects/attack.py', 'engine/effects/status.py', 'engine/rules/ability_entry.py',
              'engine/rules/abilities.py', 'engine/rules/ability_status.py', 'engine/rules/ability_move.py',
              'engine/rules/ability_hit.py', 'engine/rules/field_settle.py', 'engine/rules/item_settle.py',
              'engine/rules/moves_settle.py', 'engine/rules/moves_status.py', 'engine/rules/status_settle.py'}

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
            forbidden = {'print', 'open', 'input', 'random', 'time'}
            if rel not in self.SETTLE:
                forbidden.add('emit')
            self.assertEqual(names & forbidden, set(), rel)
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
