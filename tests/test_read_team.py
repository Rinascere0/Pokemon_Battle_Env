"""Tests for lib/read_team: sheet normalization, data-level legality and the
NNN_slug.txt preset naming."""
import contextlib
import io
import os
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from data import teams as read_team

from data.teams import TeamParseError, legality_errors, legality_problems, list_preset_team_ids, normalize_team_text, parse_team_sets, parse_team_sheet, preset_team_path, validate_team_legality


# Preset 41 used to fail on the Gastrodon-East forme missing from the pokedex
# and 49 used to carry the fake ability "Transposer" (former PENDING_ISSUES
# #4); both are fixed, so every preset must load and pass the legality check.
EXPECTED_BROKEN_PRESETS = set()
EXPECTED_ILLEGAL_PRESETS = set()

MON_BLOCKS = [
    'Ditto @ Choice Scarf\nAbility: Imposter\nEVs: 252 HP / 4 Def / 252 Spe\nJolly Nature\nIVs: 0 Atk\n'
    + '\n'.join(['- Transform'] * 4),
    'Toxapex @ Black Sludge\nAbility: Regenerator\nEVs: 252 HP / 4 Def / 252 SpD\nCalm Nature\nIVs: 0 Atk\n'
    '- Scald\n- Recover\n- Toxic\n- Haze',
    'Heatran @ Leftovers\nAbility: Flash Fire\nEVs: 252 HP / 4 SpA / 252 Spe\nModest Nature\nIVs: 0 Atk\n- Fire Blast\n- Earth Power\n- Stealth Rock\n- Toxic',
    'Tapu Fini @ Leftovers\nAbility: Misty Surge\nEVs: 252 HP / 4 SpA / 252 Spe\nBold Nature\nIVs: 0 Atk\n- Moonblast\n- Scald\n- Defog\n- Protect',
    'Kartana @ Choice Scarf\nAbility: Beast Boost\nEVs: 252 Atk / 4 SpD / 252 Spe\nJolly Nature\n- Leaf Blade\n- Knock Off\n- Sacred Sword\n- Defog',
    'Landorus-Therian @ Choice Scarf\nAbility: Intimidate\nEVs: 252 Atk / 4 SpD / 252 Spe\nJolly Nature\n- Earthquake\n- Stone Edge\n- U-turn\n- Defog',
]


def team_text(blocks=MON_BLOCKS):
    return '\n\n'.join(blocks)


class NormalizeTests(unittest.TestCase):
    def test_trailing_whitespace_is_stripped(self):
        text = 'Magearna @ Fairium Z  \nAbility: Soul-Heart  \nEVs: 252 HP / 4 Def / 252 SpA  \n' \
               'Quiet Nature  \nIVs: 0 Atk / 0 Spe  \n- Trick Room  \n\n- Fleur Cannon  '
        self.assertEqual(
            normalize_team_text(text),
            'Magearna @ Fairium Z\nAbility: Soul-Heart\nEVs: 252 HP / 4 Def / 252 SpA\n'
            'Quiet Nature\nIVs: 0 Atk / 0 Spe\n- Trick Room\n\n- Fleur Cannon')

    def test_metadata_lines_are_dropped_and_first_line_kept(self):
        text = 'Kartana @ Choice Scarf\nPokeball: healball\nAbility: Beast Boost\nEVs: 252 Atk / 4 SpD / 252 Spe\n' \
               'Jolly Nature\nHappiness: 255\n- Leaf Blade'
        self.assertEqual(
            normalize_team_text(text),
            'Kartana @ Choice Scarf\nAbility: Beast Boost\nEVs: 252 Atk / 4 SpD / 252 Spe\n'
            'Jolly Nature\n- Leaf Blade')

    def test_nicknames_are_stripped(self):
        self.assertEqual(
            normalize_team_text('Battlerole (Kommo-o) (M) @ Leftovers\nAbility: Bulletproof\n- Close Combat'),
            'Kommo-o (M) @ Leftovers\nAbility: Bulletproof\n- Close Combat')
        # a gender mark is not a nickname
        self.assertEqual(
            normalize_team_text('Landorus-Therian (M) @ Rocky Helmet\nAbility: Intimidate\n- Earthquake'),
            'Landorus-Therian (M) @ Rocky Helmet\nAbility: Intimidate\n- Earthquake')
        # nor on a species whose own name has a dot in it
        self.assertEqual(
            normalize_team_text('Mr. Mime (M) @ Leftovers\nAbility: Magic Guard\n- Psychic'),
            'Mr. Mime (M) @ Leftovers\nAbility: Magic Guard\n- Psychic')

    def test_a_nickname_without_an_item_is_stripped_too(self):
        self.assertEqual(
            normalize_team_text('Dreadnought (Scizor-Mega) (M)\nAbility: Light Metal\n- U-turn'),
            'Scizor-Mega (M)\nAbility: Light Metal\n- U-turn')
        self.assertEqual(
            normalize_team_text('Gold Leaf (Kartana)\nAbility: Beast Boost\n- Leaf Blade'),
            'Kartana\nAbility: Beast Boost\n- Leaf Blade')

    def test_line_endings_and_extra_blank_lines_survive_the_other_steps(self):
        # what _tidy_team_text does must hold after the metadata lines are gone: one line
        # ending, nothing blank around the team, and the sets still one or more blank lines apart
        text = '\r\n\r\n' + '\r\n\r\n'.join(MON_BLOCKS).replace('\n', '\r\n') + '\r\n'
        normalized = normalize_team_text(text)
        self.assertTrue(normalized.startswith('Ditto @') and normalized.endswith('- Defog'))
        self.assertNotIn('\r', normalized)
        self.assertEqual([set_text.strip() for set_text in re.split(r'\n\s*\n', normalized)], MON_BLOCKS)
        self.assertEqual(len(parse_team_sheet(text)), 6)

    def test_pokepast_sheet_parses_end_to_end(self):
        # trailing blanks and a Happiness line on every block, like pokepast.es exports
        blocks = [b.replace('\n', '  \n') + '  \nHappiness: 255' for b in MON_BLOCKS]
        pkms = parse_team_sheet(team_text(blocks))
        self.assertEqual([p.name for p in pkms],
                         ['Ditto', 'Toxapex', 'Heatran', 'Tapu Fini', 'Kartana', 'Landorus-Therian'])


class MoveSlotTests(unittest.TestCase):
    """The engine plays four move slots and nothing else: a set that does not fill them is
    refused, with the reason."""

    def test_a_set_with_three_moves_is_refused_with_the_reason(self):
        blocks = list(MON_BLOCKS)
        blocks[1] = blocks[1].replace('\n- Haze', '')
        with self.assertRaisesRegex(TeamParseError, 'Toxapex 没有读到 4 个招式'):
            parse_team_sheet(team_text(blocks))

    def test_a_set_with_a_stray_line_between_its_moves_is_refused_with_how_many_were_read(self):
        # Only the move before the stray line is read.  This used to fail too, with
        # "构建宝可梦失败: 'NoneType' object has no attribute 'replace'"
        blocks = list(MON_BLOCKS)
        blocks[1] = blocks[1].replace('- Scald\n', '- Scald\n(a line no export has)\n')
        with self.assertRaisesRegex(TeamParseError, 'Toxapex 没有读到 4 个招式（读到 1 个）'):
            parse_team_sheet(team_text(blocks))

    def test_an_undecided_move_line_is_refused_instead_of_losing_moves(self):
        # The regex stops a move name at a "/": "Toxic/Haze" read as Toxic and every move
        # line after it was dropped (preset 98's Toxapex lost its Recover this way)
        for undecided in ('Toxic/Haze', 'Toxic / Haze'):
            blocks = list(MON_BLOCKS)
            blocks[1] = blocks[1].replace('- Toxic\n- Haze', '- ' + undecided + '\n- Haze')
            with self.assertRaisesRegex(TeamParseError, undecided):
                parse_team_sheet(team_text(blocks))

    def test_a_set_with_more_than_four_move_lines_is_refused_with_the_count(self):
        # The engine plays four slots; a fifth "- " line used to be dropped silently
        # (former PENDING_ISSUES #198)
        blocks = list(MON_BLOCKS)
        blocks[1] = blocks[1] + '\n- Haze'
        with self.assertRaisesRegex(TeamParseError, 'Toxapex 写了 5 个招式'):
            parse_team_sheet(team_text(blocks))
        blocks[1] = blocks[1] + '\n- Sludge Bomb'
        with self.assertRaisesRegex(TeamParseError, 'Toxapex 写了 6 个招式'):
            parse_team_sheet(team_text(blocks))

    def test_every_preset_fills_its_four_slots(self):
        for tid in list_preset_team_ids():
            with contextlib.redirect_stdout(io.StringIO()):      # the engine prints what it builds
                pkms = parse_team_sheet(open(preset_team_path(tid), encoding='utf-8').read())
            self.assertEqual([len(p.moves) for p in pkms], [4] * 6, tid)


class LegalityTests(unittest.TestCase):
    def _errors(self, blocks):
        return legality_errors(parse_team_sheet(team_text(blocks)))

    def test_unknown_ability_reported(self):
        blocks = list(MON_BLOCKS)
        blocks[0] = blocks[0].replace('Ability: Imposter', 'Ability: Transposer')
        errors = self._errors(blocks)
        self.assertEqual(len(errors), 1)
        self.assertIn('Transposer', errors[0])

    def test_ev_overflow_reported(self):
        blocks = list(MON_BLOCKS)
        blocks[0] = blocks[0].replace('EVs: 252 HP / 4 Def / 252 Spe', 'EVs: 300 HP / 4 Def / 252 Spe')
        errors = self._errors(blocks)
        self.assertTrue(any('EVs' in e for e in errors))

    def test_neutral_and_unset_natures_are_legal(self):
        blocks = list(MON_BLOCKS)
        blocks[0] = blocks[0].replace('Jolly Nature', 'Serious Nature')
        self.assertEqual(self._errors(blocks), [])
        blocks[0] = 'Ditto @ Choice Scarf\nAbility: Imposter\nEVs: 252 HP / 4 Def / 252 Spe\n' + '\n'.join(['- Transform'] * 4)
        self.assertEqual(self._errors(blocks), [])

    def test_unknown_nature_is_reported_as_a_typo(self):
        blocks = list(MON_BLOCKS)
        blocks[0] = blocks[0].replace('Jolly Nature', 'Jolky Nature')
        errors = self._errors(blocks)
        self.assertEqual(len(errors), 1)
        self.assertIn('Jolky', errors[0])

    def test_the_nature_line_is_found_before_or_after_the_ivs(self):
        # pokepast.es writes it before the IVs, data.pkmn.cc after them
        block = ('Groudon-Primal @ Red Orb\nAbility: Desolate Land\nEVs: 252 HP / 252 Atk / 4 Def\n'
                 'IVs: 0 Spe\nAdamant Nature\n- Precipice Blades\n- Fire Punch\n- Stone Edge\n- Stealth Rock')
        for variant in (block, block.replace('IVs: 0 Spe\nAdamant Nature', 'Adamant Nature\nIVs: 0 Spe')):
            blocks = list(MON_BLOCKS)
            blocks[0] = variant
            pkms = parse_team_sheet(team_text(blocks))
            self.assertEqual((pkms[0].nature, pkms[0].ivs['spe']), ('Adamant', 0))
            # the ability a forme is exported with is the one it has before transforming
            self.assertEqual(self._errors(blocks), [])

    def test_repeated_species_are_allowed(self):
        # the engine accepts clones and the test suites build cloned-mon teams
        # on purpose, so the legality layer must not enforce the species clause
        blocks = list(MON_BLOCKS)
        blocks[1] = blocks[0]
        self.assertEqual(self._errors(blocks), [])

    def test_legal_team_is_clean_and_validates_true(self):
        pkms = parse_team_sheet(team_text())
        self.assertEqual(legality_errors(pkms), [])
        self.assertTrue(validate_team_legality(pkms))

    def test_exported_mega_ability_is_legal(self):
        # mega formes are exported with their mega ability; the pool must accept it
        blocks = list(MON_BLOCKS)
        blocks[0] = 'Charizard-Mega-X @ Charizardite X\nAbility: Tough Claws\nEVs: 252 Atk / 4 SpD / 252 Spe\n' \
                    'Jolly Nature\n- Flare Blitz\n- Dragon Claw\n- Roost\n- Earthquake'
        self.assertEqual(self._errors(blocks), [])

    def test_species_formes_share_the_ability_pool(self):
        # Ash-Greninja is exported as Battle Bond on plain Greninja
        blocks = list(MON_BLOCKS)
        blocks[0] = 'Greninja-Ash @ Choice Specs\nAbility: Battle Bond\nEVs: 252 SpA / 4 SpD / 252 Spe\n' \
                    'Timid Nature\nIVs: 0 Atk\n- Surf\n- Dark Pulse\n- Water Shuriken\n- Spikes'
        self.assertEqual(self._errors(blocks), [])


class PlacedProblemsTests(unittest.TestCase):
    """``legality_problems``: the check of ``legality_errors``, each problem placed with the
    Pokémon and the part of its set it is about, and ``parse_team_sets``, which reads a sheet
    set by set and goes on past one that cannot be read (both for the setup dialog)."""

    def _parse(self, blocks):
        return parse_team_sheet(team_text(blocks))

    def test_a_clean_team_has_no_problem_to_place(self):
        self.assertEqual(legality_problems(self._parse(MON_BLOCKS)), [])

    def test_each_problem_says_which_pokemon_and_which_part_of_its_set(self):
        blocks = list(MON_BLOCKS)
        blocks[1] = blocks[1].replace('Ability: Regenerator', 'Ability: Transposer')          # Toxapex
        blocks[2] = blocks[2].replace('Modest Nature', 'Moldest Nature')                      # Heatran
        blocks[3] = blocks[3].replace('252 HP / 4 SpA / 252 Spe', '300 HP / 4 SpA / 252 Spe')  # Tapu Fini
        blocks[4] = blocks[4].replace('Jolly Nature', 'IVs: 40 Atk\nJolly Nature')           # Kartana
        pkms = self._parse(blocks)
        problems = legality_problems(pkms)
        self.assertEqual([(slot, field) for slot, field, _ in problems],
                         [(1, 'ability'), (2, 'nature'), (3, 'evs'), (3, 'evs'), (4, 'ivs')])
        self.assertIn('Toxapex: ability Transposer', problems[0][2])
        self.assertIn('Tapu Fini: 556 total EVs', problems[2][2])
        self.assertIn('more than 252 EVs in one stat', problems[3][2])
        self.assertIn('Kartana: more than 31 IVs in one stat', problems[4][2])
        self.assertEqual([message for _, _, message in problems], legality_errors(pkms))

    def test_a_team_that_parses_is_six_pokemon_and_no_error(self):
        sets, error = parse_team_sets(team_text())
        self.assertEqual((len(sets), error), (6, None))
        self.assertEqual([pokemon.name for pokemon, _ in sets],
                         ['Ditto', 'Toxapex', 'Heatran', 'Tapu Fini', 'Kartana', 'Landorus-Therian'])
        self.assertEqual([problem for _, problem in sets], [None] * 6)

    def test_set_by_set_reading_goes_on_past_a_set_that_cannot_be_read(self):
        blocks = list(MON_BLOCKS)
        blocks[2] = 'Heatran @ Leftovers\nAbility: Flash Fire\n- Fire Blast\n- Earth Power'   # two moves only
        sets, error = parse_team_sets(team_text(blocks))
        self.assertEqual(len(sets), 6)
        self.assertEqual([pokemon.name if pokemon else None for pokemon, _ in sets],
                         ['Ditto', 'Toxapex', None, 'Tapu Fini', 'Kartana', 'Landorus-Therian'])
        self.assertIsInstance(sets[2][1], TeamParseError)
        self.assertIn('Heatran 没有读到 4 个招式（读到 2 个）', str(sets[2][1]))
        self.assertIsNone(error)                               # six sets: the count is right
        with self.assertRaises(TeamParseError):                # what a battle may load is still the sheet reader's to say
            parse_team_sheet(team_text(blocks))

    def test_set_by_set_reading_says_when_there_are_not_six_sets(self):
        sets, error = parse_team_sets(team_text(MON_BLOCKS[:5]))
        self.assertEqual((len(sets), [pokemon is None for pokemon, _ in sets]), (5, [False] * 5))
        self.assertIsInstance(error, TeamParseError)
        self.assertIn('当前为 5 只', str(error))
        sets, error = parse_team_sets(team_text(MON_BLOCKS[:4]) + '\n\nthis is not a set')
        self.assertEqual((len(sets), [pokemon is None for pokemon, _ in sets]), (5, [False] * 4 + [True]))
        self.assertIsInstance(sets[4][1], TeamParseError)
        self.assertIsInstance(error, TeamParseError)
        for no_text in ('', '  \n\n ', None):                # nothing to read: no set, and said
            sets, error = parse_team_sets(no_text)
            self.assertEqual((sets, type(error).__name__), ([], 'TeamParseError'))


class PresetNamingTests(unittest.TestCase):
    def test_ids_read_from_file_prefixes(self):
        ids = list_preset_team_ids()
        self.assertIn(1, ids)
        self.assertIn(152, ids)
        self.assertIn(391, ids)
        self.assertIn(501, ids)
        self.assertNotIn(180, ids)
        self.assertNotIn(502, ids)
        self.assertEqual(len(ids), 500)
        # the UU collection is one preset per scraped file, source id + 391, with no gap;
        # twelve of its teams are in the collection twice and are imported twice
        self.assertEqual([i for i in ids if i >= 392], list(range(392, 502)))

    def test_the_uu_pastes_are_written_the_way_the_engine_reads_them(self):
        # The UU pastes had "Florges-White" (a cosmetic forme; the dex has Florges only),
        # "Fightinium-Z", "Fightnium Z" and "Leftover".  The first did not build at all, the
        # other three would have loaded as an item that does nothing.  One EV line had lost
        # the space before a stat ("4SpD") and would have loaded with no EVs there.
        for tid, species, item in ((430, 'Florges', 'Leftovers'), (464, 'Terrakion', 'Fightinium Z'),
                                   (468, 'Seismitoad', 'Leftovers'), (485, 'Cobalion', 'Fightinium Z')):
            with contextlib.redirect_stdout(io.StringIO()):
                pkms = read_team.read_team_by_id(tid)
            self.assertEqual([p.item for p in pkms if p.name == species], [item], tid)
        with contextlib.redirect_stdout(io.StringIO()):
            pkms = read_team.read_team_by_id(442)
        self.assertEqual([p.evs['spd'] for p in pkms if p.name == 'Quagsire'], [4])

    def test_paths_resolve_by_prefix(self):
        self.assertTrue(preset_team_path(1).endswith('001_hawlucha_psychic_seed_ho.txt'))
        self.assertTrue(preset_team_path(41).endswith('041_mega_scizor_gastrodon_balance.txt'))
        self.assertTrue(preset_team_path(152).endswith('152_azelf_blaziken_ho.txt'))
        self.assertTrue(os.path.isfile(preset_team_path(98)))

    def test_unknown_preset_id_raises(self):
        with self.assertRaises(TeamParseError):
            preset_team_path(999)

    def test_a_bare_number_file_still_counts_as_a_preset(self):
        """A leftover of the old ``team/<数字>`` naming still loads; NNN_slug.txt wins over it."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        os.mkdir(os.path.join(tmp, 'team'))
        for name in ('7_old_style.txt', '7', 'ou.txt', '77x.txt', 'notes.md'):
            with open(os.path.join(tmp, 'team', name), 'w', encoding='utf-8') as f:
                f.write(team_text())
        with patch.object(read_team, 'path', tmp):
            self.assertEqual(read_team.list_preset_team_ids(), [7])
            self.assertTrue(read_team.preset_team_path(7).endswith('7_old_style.txt'))
            self.assertEqual(len(read_team.read_team_by_id(7)), 6)

    def test_every_preset_parses_and_is_legal(self):
        broken, illegal = set(), set()
        for tid in list_preset_team_ids():
            try:
                with open(preset_team_path(tid), encoding='utf-8') as f:
                    pkms = parse_team_sheet(f.read())
            except TeamParseError:
                broken.add(tid)
                continue
            if legality_errors(pkms):
                illegal.add(tid)
        self.assertEqual(broken, EXPECTED_BROKEN_PRESETS)
        self.assertEqual(illegal, EXPECTED_ILLEGAL_PRESETS)

    def test_gastrodon_east_forme_matches_the_species(self):
        # former PENDING_ISSUES #4: the East forme was missing from the dex and
        # broke preset 41 and one imported team
        from data.pokedex import pokedex
        west, east = pokedex['gastrodon'], pokedex['gastrodoneast']
        self.assertEqual(east['name'], 'Gastrodon-East')
        self.assertEqual(east['baseStats'], west['baseStats'])
        self.assertEqual(east['types'], west['types'])
        self.assertEqual(east['abilities'], west['abilities'])
        self.assertEqual(east['weightkg'], west['weightkg'])
        pkms = parse_team_sheet(open(preset_team_path(41), encoding='utf-8').read())
        self.assertIn('Gastrodon-East', [p.name for p in pkms])


class CosmeticFormesTests(unittest.TestCase):
    """Pending issue 87: Showdown cosmetic form names (``Florges-White``, ``Vivillon-Meadow``,
    ``Unown-A``, ``Deerling-Summer``, ...) and Showdown default battle-form suffixes normalize
    to their canonical pokedex species without altering distinct battle forms."""

    @staticmethod
    def _sheet_with_lead(lead_line, ability='Flower Veil', moves=('Moonblast', 'Wish', 'Protect', 'Aromatherapy')):
        filler = 'Magikarp @ Leftovers\nAbility: Swift Swim\n- Splash\n- Tackle\n- Flail\n- Bubble'
        lead = lead_line + '\nAbility: ' + ability + '\n' + '\n'.join('- ' + m for m in moves)
        return '\n\n'.join([lead] + [filler] * 5)

    def test_cosmetic_and_default_form_names_parse_to_canonical_species(self):
        cases = (
            ('Florges-White @ Leftovers', 'Flower Veil', ('Moonblast', 'Wish', 'Protect', 'Aromatherapy'), 'Florges'),
            ('Vivillon-Meadow @ Leftovers', 'Compound Eyes', ('Hurricane', 'Sleep Powder', 'Quiver Dance', 'Bug Buzz'), 'Vivillon'),
            ('Vivillon-Polar @ Leftovers', 'Compound Eyes', ('Hurricane', 'Sleep Powder', 'Quiver Dance', 'Bug Buzz'), 'Vivillon'),
            ('Unown-A @ Leftovers', 'Levitate', ('Hidden Power Fire', 'Hidden Power Ice', 'Protect', 'Rest'), 'Unown'),
            ('Unown-B @ Leftovers', 'Levitate', ('Hidden Power Fire', 'Hidden Power Ice', 'Protect', 'Rest'), 'Unown'),
            ('Deerling-Summer @ Leftovers', 'Chlorophyll', ('Return', 'Jump Kick', 'Leech Seed', 'Synthesis'), 'Deerling'),
            ('Deerling-Spring @ Leftovers', 'Chlorophyll', ('Return', 'Jump Kick', 'Leech Seed', 'Synthesis'), 'Deerling'),
            ('Flabébé-White @ Leftovers', 'Flower Veil', ('Moonblast', 'Wish', 'Protect', 'Aromatherapy'), 'Flabébé'),
            ('Flabébé-Blue @ Leftovers', 'Flower Veil', ('Moonblast', 'Wish', 'Protect', 'Aromatherapy'), 'Flabébé'),
            ('Furfrou-Dandy @ Leftovers', 'Fur Coat', ('Return', 'Cotton Guard', 'Toxic', 'Rest'), 'Furfrou'),
            ('Minior-Red @ Leftovers', 'Shields Down', ('Shell Smash', 'Acrobatics', 'Power Gem', 'Earth Power'), 'Minior'),
            ('Minior-Blue-Meteor @ Leftovers', 'Shields Down', ('Shell Smash', 'Acrobatics', 'Power Gem', 'Earth Power'), 'Minior-Meteor'),
            ('Aegislash-Shield @ Leftovers', 'Stance Change', ("King's Shield", 'Shadow Ball', 'Flash Cannon', 'Shadow Sneak'), 'Aegislash'),
        )
        for header, ability, moves, expected in cases:
            with self.subTest(header=header):
                pkms = parse_team_sheet(self._sheet_with_lead(header, ability, moves))
                self.assertEqual(pkms[0].name, expected)

    def test_nickname_gender_and_item_survive_cosmetic_normalization(self):
        text = self._sheet_with_lead('Snowy (Florges-White) (F) @ Leftovers')
        pkms = parse_team_sheet(text)
        self.assertEqual((pkms[0].name, pkms[0].gender, pkms[0].item), ('Florges', 'F', 'Leftovers'))

    def test_distinct_forms_and_unknown_species_are_not_remapped(self):
        eternal = parse_team_sheet(self._sheet_with_lead(
            'Floette-Eternal @ Leftovers', 'Flower Veil', ('Moonblast', 'Light of Ruin', 'Wish', 'Protect')))
        self.assertEqual(eternal[0].name, 'Floette-Eternal')
        east = parse_team_sheet(self._sheet_with_lead(
            'Gastrodon-East @ Leftovers', 'Storm Drain', ('Scald', 'Earth Power', 'Recover', 'Clear Smog')))
        self.assertEqual(east[0].name, 'Gastrodon-East')
        blade = parse_team_sheet(self._sheet_with_lead(
            'Aegislash-Blade @ Leftovers', 'Stance Change', ("King's Shield", 'Shadow Ball', 'Flash Cannon', 'Shadow Sneak')))
        self.assertEqual(blade[0].name, 'Aegislash-Blade')
        with self.assertRaises(TeamParseError):
            parse_team_sheet(self._sheet_with_lead('NotARealMon-Blue @ Leftovers'))


if __name__ == '__main__':
    unittest.main()
