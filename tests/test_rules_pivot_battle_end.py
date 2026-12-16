"""A pivot move whose hit ended the battle does not switch its user out.

U-turn, Volt Switch, Baton Pass and Parting Shot replace the user after the hit (``Utils.move_after_hit``
asks ``Utils._pivot_switch``).  When the hit took the foe's last Pokemon down, the battle is decided
before the user gives way: the user stays on the field, no replacement is asked of its seat, and the
loss is judged at the end of the round (``Utils.check_switch``).  A pivot against a foe that still has
a Pokemon left keeps switching, as it always did.

The user asked for this on 2026-12-17 ("U-turn 击倒对方最后一只宝可梦时，游戏结束，不触发后续效果").
"""
import unittest

from tests.battle_steps import round_of
from tests.fixtures import (
    _battle, _block, _mon, _move_action, _pivot, _team,
)
from tests.fixtures import quiet

SCIZOR = _block('Scizor', 'Leftovers', 'Technician', ['U-turn', 'Bullet Punch', 'Swords Dance', 'Splash'])
RAICHU = _block('Raichu', 'Leftovers', 'Static', ['Volt Switch', 'Thunderbolt', 'Nuzzle', 'Splash'])
KARPS = _mon('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])
                                           # a team sheet of six frail Magikarp: any hit takes one down


def _frail_last_foe(sheet):
    """A battle whose seat 1 has one living Magikarp (the rest of its team is fainted already)."""
    g = _battle(sheet, KARPS)
    for p in g.players[1].pkms[1:]:
        p.alive = False
        g.players[1].alive[p.pkm_id] = 0
    _pivot(g, 1).HP = 1                     # any hit takes it down
    return g


def _frail_foe_with_bench(sheet):
    """The same, but seat 1 has living Magikarp on the bench."""
    g = _battle(sheet, KARPS)
    _pivot(g, 1).HP = 1
    return g


class PivotBattleEndTests(unittest.TestCase):
    """The pivot that decided the battle stays; one against a side with a bench still switches."""

    @quiet
    def test_uturn_that_knocks_out_the_last_foe_does_not_switch(self):
        g = _frail_last_foe(_team(SCIZOR))
        flow = round_of(g, [_move_action(g.players[0], 'U-turn'), _move_action(g.players[1], 'Splash')])
        self.assertTrue(flow.done)                     # the foe's last Pokemon is down: the battle is over
        self.assertIs(_pivot(g, 0), g.players[0].pkms[0])   # the user stayed on the field
        self.assertTrue(g.players[0].alive[0])

    @quiet
    def test_uturn_against_a_foe_with_a_bench_still_switches(self):
        g = _frail_foe_with_bench(_team(SCIZOR))
        flow = round_of(g, [_move_action(g.players[0], 'U-turn'), _move_action(g.players[1], 'Splash')])
        self.assertFalse(flow.done)
        self.assertIsNot(_pivot(g, 0), g.players[0].pkms[0])    # the user gave way as it always did
        self.assertTrue(_pivot(g, 0).alive)

    @quiet
    def test_voltswitch_that_knocks_out_the_last_foe_does_not_switch(self):
        g = _frail_last_foe(_team(RAICHU))
        flow = round_of(g, [_move_action(g.players[0], 'Volt Switch'), _move_action(g.players[1], 'Splash')])
        self.assertTrue(flow.done)
        self.assertIs(_pivot(g, 0), g.players[0].pkms[0])


if __name__ == '__main__':
    unittest.main()
