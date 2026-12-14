"""Declaration table checks for move tables in engine/rules/moves.py (stage 5, batch 5g-1).

Run from the repository root::

    python -m unittest tests.test_rules_move_tables -v
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import data.dex as dex                                                  # noqa: E402
from data.moves import Moves                                            # noqa: E402
import engine.rules.moves as move_tables                                # noqa: E402
import lib.const as const                                               # noqa: E402
from lib.functions import gen_z_move                                    # noqa: E402


class MoveDeclarationTables(unittest.TestCase):

    def test_lib_const_reexports_same_objects(self):
        self.assertIs(const.protect_moves, move_tables.PROTECT_MOVES)
        self.assertIs(const.pulse_move, move_tables.PULSE_MOVES)
        self.assertIs(const.recoil_move, move_tables.RECOIL_MOVES)
        self.assertIs(const.biting_move, move_tables.BITING_MOVES)
        self.assertIs(const.ct_move, move_tables.CRIT_MOVES)

    def test_z_power_overrides_and_sets_are_valid_moves(self):
        for name in move_tables.Z_POWER_OVERRIDES:
            self.assertIsNotNone(dex.id_of('move', name), name)
        for group in (move_tables.PROTECT_MOVES, move_tables.SELF_DESTRUCT_MOVES, move_tables.CHARGE_SUN_MOVES,
                      move_tables.OFF_FIELD_MOVES, move_tables.SLEEP_TALK_UNUSABLE, move_tables.ENCORE_FAIL_MOVES,
                      move_tables.COPYCAT_SKIP_RECORD, move_tables.COPYCAT_FAIL_MOVES, move_tables.ASSIST_FAIL_MOVES,
                      move_tables.INSTRUCT_FAIL_MOVES, move_tables.ME_FIRST_FAIL_MOVES, move_tables.MIMIC_FAIL_MOVES,
                      move_tables.PULSE_MOVES, move_tables.BITING_MOVES, move_tables.CRIT_MOVES):
            for name in group:
                self.assertIsNotNone(dex.id_of('move', name), name)

    def test_gen_z_move_uses_z_power_overrides(self):
        for name, expected in move_tables.Z_POWER_OVERRIDES.items():
            key = dex.id_of('move', name)
            self.assertEqual(gen_z_move(Moves[key])['basePower'], expected, name)
        self.assertEqual(gen_z_move(Moves['sheercold'])['basePower'], 180)
        self.assertEqual(gen_z_move(Moves['tackle'])['basePower'], 100)


if __name__ == '__main__':
    unittest.main()
