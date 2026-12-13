"""Declaration-table checks for ``engine/rules/items.py`` and ``hooks.item`` (stage 5, batch 5e-1)."""

import unittest

from data.items import ITEMS
from engine import hooks
from engine.rules import items
import lib.const as const


class TheItemTables(unittest.TestCase):
    """The eight item tables live in ``engine/rules/items.py`` and are re-exported by ``lib/const.py``."""

    def test_lib_const_reexports_the_same_objects(self):
        pairs = (
            ('z_crystals', 'Z_CRYSTALS'),
            ('mega_stones', 'MEGA_STONES'),
            ('memories', 'MEMORIES'),
            ('plates', 'TYPE_PLATES'),
            ('hp_berry', 'HP_BERRIES'),
            ('stat_berry', 'STAT_BERRIES'),
            ('attr_berry', 'ATTR_BERRIES'),
            ('nature_gift', 'NATURE_GIFT'),
        )
        for old_name, new_name in pairs:
            self.assertIs(getattr(const, old_name), getattr(items, new_name), old_name)

    def test_every_entry_is_a_known_item_in_data_tables(self):
        valid = {row[0] for row in ITEMS.values()}
        for name, table, expected_len in (
                ('Z_CRYSTALS', items.Z_CRYSTALS, 18),
                ('EXCLUSIVE_Z_CRYSTALS', items.EXCLUSIVE_Z_CRYSTALS, 17),
                ('MEGA_STONES', items.MEGA_STONES, 47),
                ('MEMORIES', items.MEMORIES, 17),
                ('TYPE_PLATES', items.TYPE_PLATES, 17),
                ('DRIVES', items.DRIVES, 4),
                ('SPECIES_ORBS', items.SPECIES_ORBS, 3),
                ('HP_BERRIES', items.HP_BERRIES, 5),
                ('STAT_BERRIES', items.STAT_BERRIES, 5),
                ('ATTR_BERRIES', items.ATTR_BERRIES, 17),
                ('NATURE_GIFT', items.NATURE_GIFT, 67)):
            self.assertEqual(len(table), expected_len, name)
            self.assertEqual(set(table) - valid, set(), name)

    def test_legacy_quirks_and_helpers_preserved(self):
        # Pending issue 65 fixed in R1: Coba Berry resists Flying (was Fighting).
        self.assertEqual(items.ATTR_BERRIES['Coba Berry'], 'Flying')
        self.assertTrue(items.is_unremovable('Abomasite'))
        self.assertTrue(items.is_unremovable('Abomasite', 'Abomasnow'))
        self.assertFalse(items.is_unremovable('Abomasite', 'Snorlax'))
        self.assertTrue(items.is_unremovable('Firium Z', 'Snorlax'))
        self.assertTrue(items.is_unremovable('Mewnium Z', 'Snorlax'))
        self.assertTrue(items.is_unremovable('Flame Plate', 'Arceus-Fire'))
        self.assertFalse(items.is_unremovable('Flame Plate', 'Snorlax'))
        self.assertTrue(items.is_unremovable('Red Orb', 'Groudon-Primal'))
        self.assertFalse(items.is_unremovable('Leftovers', 'Snorlax'))


class TheItemRegistryChecksNames(unittest.TestCase):
    def test_unknown_item_id_is_refused(self):
        for bad in ('leftover', 'notanitem', 'Air Balloon', None):
            with self.assertRaises(hooks.UnknownName):
                hooks.item('end_of_turn', bad)

    def test_valid_item_registers_and_restores(self):
        before = hooks.registered()
        try:
            hooks.item('end_of_turn', 'leftovers')(lambda *a, **kw: None)
            self.assertIn('Leftovers', hooks.registered()['item']['end_of_turn'])
        finally:
            del hooks.ITEM_HOOKS['end_of_turn']['Leftovers']
        self.assertEqual(hooks.registered(), before)


if __name__ == '__main__':
    unittest.main()
