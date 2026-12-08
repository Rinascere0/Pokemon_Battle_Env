"""Tests of teams by name (``ai.neural.identity``).

Run from the repository root::

    python -m unittest tests.test_neural_identity -v

They need nothing but the engine's team reader.
"""
import sys
import unittest

ROOT = __file__[:__file__.rindex('/tests/')]
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lib.read_team import read_team_by_id   # noqa: E402
from ai.neural.identity import Known, Team, config_key, team   # noqa: E402

PRESETS = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)


class IdentityTests(unittest.TestCase):
    def test_a_configuration_is_what_plays_a_part(self):
        first = team(10).pokemon
        same = [read_team_by_id(10, rng=__import__('random').Random(0))[place] for place in range(6)]
        self.assertEqual([config_key(pkm) for pkm in first], [config_key(pkm) for pkm in same])
        other = read_team_by_id(11, rng=__import__('random').Random(0))[0]
        self.assertNotEqual(config_key(first[0]), config_key(other))
        # the order of the moves is not part of it; the item, the ability, the EVs and the nature are
        moved = read_team_by_id(10, rng=__import__('random').Random(0))[0]
        moved.moves = list(reversed(moved.moves))
        self.assertEqual(config_key(moved), config_key(first[0]))
        for change in ('item', 'ability', 'evs', 'nature', 'lv'):
            altered = read_team_by_id(10, rng=__import__('random').Random(0))[0]
            setattr(altered, {'item': 'base_item', 'ability': 'ability', 'evs': 'evs', 'nature': 'nature', 'lv': 'lv'}[change],
                    {'item': 'Leftovers', 'ability': 'Stench', 'evs': {'hp': 4}, 'nature': 'Timid', 'lv': 50}[change])
            self.assertNotEqual(config_key(altered), config_key(first[0]), change)

    def test_a_team_is_named_by_its_order_and_as_a_set(self):
        one = team(10)
        self.assertEqual((len(one.pokemon), len(one.configs)), (6, 6))
        self.assertIs(team(10), one)                                   # parsed once
        other = one.renamed((5, 4, 3, 2, 1, 0))
        self.assertEqual(other.key, one.key)
        self.assertNotEqual(other.ordered, one.ordered)
        self.assertEqual([pkm.name for pkm in other.pokemon][::-1], [pkm.name for pkm in one.pokemon])

    def test_how_new_a_team_is(self):
        known = Known(PRESETS[:12])
        self.assertEqual(len(known), 12)
        seen = known.how_new(PRESETS[3])
        self.assertEqual((seen['level'], seen['same_order'], seen['orders']), ('team', True, 1))
        turned = known.how_new(team(PRESETS[3]).renamed((5, 4, 3, 2, 1, 0)))
        self.assertEqual((turned['level'], turned['same_order'], turned['core']), ('team', False, 6))
        # six known configurations that never stood together: a new combination
        mixed = [team(preset).pokemon[place] for place, preset in enumerate(PRESETS[:6])]
        mix = known.how_new(Team(mixed))
        self.assertEqual((mix['level'], mix['new_configs'], mix['new_species']), ('combination', 0, 0))
        # a known species with a move it was never given: a new configuration
        altered = list(team(13).pokemon)
        altered[0].moves = list(altered[0].moves[:3]) + ['Splash']
        new = known.how_new(Team(altered))
        self.assertEqual((new['level'], new['new_configs'], new['new_species']), ('configuration', 1, 0))
        # a team the corpus does not hold, with a species it never saw: a new species (two of its six are known)
        stranger = known.how_new(39)
        self.assertEqual(stranger['level'], 'species')
        self.assertEqual((stranger['new_configs'], stranger['new_species'], stranger['core']), (6, 4, 0))
        # counted again, the same team is one team
        known.add(PRESETS[3])
        self.assertEqual((len(known), known.size), (12, 13))

    def test_a_team_is_a_preset_or_a_sheet(self):
        sheet = '\n\n'.join('%s @ Leftovers\nAbility: Levitate\n- Earthquake\n- Dragon Claw\n- Stealth Rock\n'
                            '- Swords Dance' % species for species in ('Garchomp',) * 6)
        self.assertEqual(len(team(sheet).pokemon), 6)
        with self.assertRaises(TypeError):
            Team.of([None])


if __name__ == '__main__':
    unittest.main()
