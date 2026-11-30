"""Engine tests of held items: the berries that raise a stat.

Run from the repository root::

    python -m unittest tests.test_engine_items -v

What they guard against: a stat berry (Liechi, Ganlon, Salac, Petaya, Apicot) ended the game with
``KeyError: None`` as soon as it was eaten.  ``Pokemon.damage`` consumed the item with ``use_item()``
first and only then looked up which stat the berry raises: by then the item was gone.  No preset
team holds one of these berries, so no benchmark or test met it; games on other Gen 7 OU teams did.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests.test_engine_mold_breaker import (                     # noqa: E402
    FODDER, _Pinned, _battle, _mon, _pivot, _team, _turn)
from tests.test_smart_ai import quiet                           # noqa: E402

STARMIE_MOVES = ['Reflect', 'Scald', 'Thunderbolt', 'Ice Beam']       # no move of it changes a stat stage
BERRIES = (('Liechi Berry', 'atk'), ('Ganlon Berry', 'def'), ('Salac Berry', 'spe'),
           ('Petaya Berry', 'spa'), ('Apicot Berry', 'spd'))


def _holder(item):
    return _mon('Starmie', item, 'Natural Cure', STARMIE_MOVES, nature='Timid')


class StatBerryTests(unittest.TestCase):
    """A stat berry eaten at the last quarter of the HP raises its stat, and the game goes on."""

    def _bite(self, item):
        """Starmie holding ``item``, one point above the last quarter of its HP, takes Magikarp's Tackle."""
        g = _battle(_holder(item), _team(FODDER))
        me = _pivot(g, 0)
        me.HP = me.maxHP // 4 + 1
        with _Pinned():
            _turn(g, 'Reflect', 'Tackle')              # Starmie is faster: it screens itself, Magikarp answers
        return g, me

    @quiet
    def test_each_berry_raises_its_stat(self):
        for berry, stat in BERRIES:
            g, me = self._bite(berry)
            self.assertGreater(me.HP, 0, berry)
            self.assertLessEqual(me.HP, me.maxHP // 4, berry)          # the hit reached the berry's range
            self.assertEqual((me.item, me.stat_lv[stat]), (None, 1), berry)

    @quiet
    def test_the_game_goes_on_after_the_berry(self):
        g, me = self._bite('Salac Berry')
        with _Pinned():
            _turn(g, 'Scald', 'Tackle')
        foe = _pivot(g, 1)
        self.assertGreater(foe.maxHP - foe.HP, 0)                        # the next turn was played

    @quiet
    def test_nothing_changes_over_an_ordinary_item(self):
        g, me = self._bite('Leftovers')
        self.assertEqual((me.item, me.stat_lv['spe']), ('Leftovers', 0))


if __name__ == '__main__':
    unittest.main()
