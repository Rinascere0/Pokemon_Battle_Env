"""Stage 5 rule fixes, pending issue 41: Baton Pass, Parting Shot, Healing Wish, Lunar Dance.

Each test reproduces one of the broken or missing behaviors in pending issue 41 and holds the Gen 7
Showdown rule restored by the fix.  Written before the fix: on unmodified ``fd67066`` every test
here fails.  docs/plans/STAGE5_RULES.md section 4.
"""
import unittest

from lib.const import ActionType
from tests.test_engine_mold_breaker import (
    _Pinned, _battle, _block, _lost, _mon, _move_action, _pivot, _team, _turn,
)
from tests.test_smart_ai import quiet


class BatonPassTests(unittest.TestCase):
    """Baton Pass switches out and hands stat stages + Gen 7 copyable volatiles to the replacement."""

    @quiet
    def test_passes_stat_stages_and_resets_outgoing_user_without_wiping_incoming(self):
        g = _battle(
            _team(
                _block('Mew', 'Leftovers', 'Synchronize', ['Swords Dance', 'Baton Pass', 'Splash', 'Tackle']),
                _block('Machamp', 'Leftovers', 'Guts', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', 'Leftovers', 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        mew, machamp = g.players[0].pkms[0], g.players[0].pkms[1]
        with _Pinned():
            _turn(g, 'Swords Dance', 'Splash')
            self.assertEqual(mew.stat_lv['atk'], 2)
            _turn(g, 'Baton Pass', 'Splash', serve=lambda seat: 1)
        self.assertIs(_pivot(g, 0), machamp)
        self.assertEqual(machamp.stat_lv['atk'], 2)
        self.assertEqual(mew.stat_lv['atk'], 0)            # outgoing reset did not wipe incoming (no dict alias)

    @quiet
    def test_passes_copyable_volatiles_and_drops_non_copyable_ones(self):
        g = _battle(
            _team(
                _block('Mew', 'Leftovers', 'Synchronize', ['Substitute', 'Baton Pass', 'Focus Energy', 'Splash']),
                _block('Machamp', 'Leftovers', 'Guts', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', 'Leftovers', 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        mew, machamp = g.players[0].pkms[0], g.players[0].pkms[1]
        # Set a mix of copyable and non-copyable volatiles on Mew
        mew.vstatus['substitute'] = 85.0
        mew.vstatus['leechseed'] = 1
        mew.vstatus['confusion'] = 3
        mew.vstatus['focusenergy'] = 1
        mew.vstatus['magnetrise'] = 5
        mew.vstatus['cantescape'] = 1
        mew.vstatus['disable'] = 4
        mew.vstatus['encore'] = 2
        mew.vstatus['partiallytrapped'] = 3
        with _Pinned(0.9):                                 # avoid confusion self-hit (0.9 > 0.3)
            _turn(g, 'Baton Pass', 'Splash', serve=lambda seat: 1)
        self.assertIs(_pivot(g, 0), machamp)
        # Copyable volatiles transferred
        self.assertEqual(machamp.vstatus['substitute'], 85.0)
        self.assertEqual(machamp.vstatus['leechseed'], 1)
        self.assertGreater(machamp.vstatus['confusion'], 0)   # decremented on move attempt (R3 #8)
        self.assertEqual(machamp.vstatus['focusenergy'], 1)
        self.assertEqual(machamp.vstatus['magnetrise'], 4)    # counted down at end_turn (R3 #86/#192: 5 -> 4)
        self.assertEqual(machamp.vstatus['cantescape'], 1)
        # Non-copyable volatiles NOT transferred
        self.assertEqual(machamp.vstatus['disable'], 0)
        self.assertEqual(machamp.vstatus['encore'], 0)
        self.assertEqual(machamp.vstatus['partiallytrapped'], 0)

    @quiet
    def test_fails_when_user_is_the_last_unfainted_pokemon(self):
        g = _battle(
            _mon('Mew', 'Leftovers', 'Synchronize', ['Baton Pass', 'Splash', 'Tackle', 'Bubble']),
            _mon('Shuckle', 'Leftovers', 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        for p in g.players[0].pkms[1:]:
            p.alive = False
            g.players[0].alive[p.pkm_id] = 0
        with _Pinned():
            lines = _turn(g, 'Baton Pass', 'Splash')
        self.assertEqual(_pivot(g, 0).name, 'Mew')
        self.assertTrue(any('failed' in line.lower() for line in lines))

    @quiet
    def test_pursuit_hits_baton_pass_user_before_switching(self):
        g = _battle(
            _team(
                _block('Mew', None, 'Synchronize', ['Swords Dance', 'Baton Pass', 'Splash', 'Tackle']),
                _block('Machamp', None, 'Guts', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Tyranitar', None, 'Sand Stream', ['Pursuit', 'Splash', 'Bubble', 'Growl']),
        )
        mew, machamp = g.players[0].pkms[0], g.players[0].pkms[1]
        mew.stat_lv['atk'] = 2
        with _Pinned():
            _turn(g, 'Baton Pass', 'Pursuit', serve=lambda seat: 1)
        # Mew is faster than Tyranitar, so Baton Pass runs first and Tyranitar's Pursuit hits Mew before it leaves
        self.assertLess(mew.HP, mew.maxHP)
        self.assertIs(_pivot(g, 0), machamp)
        self.assertEqual(machamp.stat_lv['atk'], 2)

    @quiet
    def test_baton_pass_transfers_through_battle_env_and_cloned_flow(self):
        from ai.neural.env import BattleEnv, EnvPlayer, SWITCH
        from engine.turn import IN_TURN, BatonPass
        sheet_a = _team(
            _block('Mew', None, 'Synchronize', ['Swords Dance', 'Baton Pass', 'Splash', 'Tackle']),
            _block('Machamp', None, 'Guts', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        sheet_b = _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl'])
        env = BattleEnv((EnvPlayer(), EnvPlayer()))
        env.reset((sheet_a, sheet_b), seed=7)
        env.step({0: SWITCH + 0, 1: SWITCH + 0})           # lead 0 vs lead 0 -> TURN
        env.step({0: 0, 1: 0})                             # Swords Dance vs Splash
        self.assertEqual(env.players[0].get_pivot().stat_lv['atk'], 2)
        env.step({0: 1, 1: 0}, in_turn=lambda e, pid: SWITCH + 1)   # Baton Pass -> slot 1
        self.assertEqual(env.players[0].get_pivot().name, 'Machamp')
        self.assertEqual(env.players[0].get_pivot().stat_lv['atk'], 2)

        # Also verify clone() at the IN_TURN BatonPass stop preserves BatonPass handoff
        g = _battle(sheet_a, sheet_b)
        from engine.turn import TurnFlow
        flow = TurnFlow(g, g.env, g.players)
        flow.resume()
        g.players[0].get_pivot().stat_lv['spe'] = 3
        flow.submit({0: _move_action(g.players[0], 'Baton Pass'), 1: _move_action(g.players[1], 'Splash')})
        self.assertEqual(flow.pending.kind, IN_TURN)
        self.assertIsInstance(flow._switch, BatonPass)
        copied = flow.clone()
        self.assertIsInstance(copied._switch, BatonPass)
        copied.submit({0: {'type': ActionType.Switch, 'item': 1}})
        self.assertEqual(copied.players[0].get_pivot().name, 'Machamp')
        self.assertEqual(copied.players[0].get_pivot().stat_lv['spe'], 3)


class PartingShotTests(unittest.TestCase):
    """Parting Shot lowers target's Atk and SpA by 1 and switches user out when at least one stat changes."""

    @quiet
    def test_lowers_atk_and_spa_and_switches_user_out(self):
        g = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        foe = _pivot(g, 1)
        with _Pinned():
            _turn(g, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual(foe.stat_lv['atk'], -1)
        self.assertEqual(foe.stat_lv['spa'], -1)
        self.assertEqual(foe.stat_lv['spd'], 0)            # Sp. Atk, NOT Sp. Def
        self.assertEqual(_pivot(g, 0).name, 'Starmie')

    @quiet
    def test_bypasses_substitute(self):
        g = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        foe = _pivot(g, 1)
        foe.vstatus['substitute'] = 60.0
        with _Pinned():
            _turn(g, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual(foe.stat_lv['atk'], -1)
        self.assertEqual(foe.stat_lv['spa'], -1)
        self.assertEqual(_pivot(g, 0).name, 'Starmie')

    @quiet
    def test_does_not_switch_when_clear_body_blocks_both_drops_or_already_at_minus_six(self):
        # Clear Body blocks both drops -> fails, user stays
        g = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Metagross', None, 'Clear Body', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        foe = _pivot(g, 1)
        with _Pinned():
            lines = _turn(g, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual((foe.stat_lv['atk'], foe.stat_lv['spa']), (0, 0))
        self.assertEqual(_pivot(g, 0).name, 'Incineroar')
        self.assertTrue(any('failed' in line.lower() for line in lines))

        # Already at -6 Atk and -6 SpA -> neither changes -> fails, user stays
        g2 = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        foe2 = _pivot(g2, 1)
        foe2.stat_lv['atk'] = foe2.stat_lv['spa'] = -6
        with _Pinned():
            _turn(g2, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual(_pivot(g2, 0).name, 'Incineroar')

    @quiet
    def test_switches_when_hyper_cutter_blocks_atk_only_or_defiant_or_contrary_triggers(self):
        # Hyper Cutter blocks Atk only; SpA still drops -> user switches
        g_hc = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Pinsir', None, 'Hyper Cutter', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        with _Pinned():
            _turn(g_hc, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual((_pivot(g_hc, 1).stat_lv['atk'], _pivot(g_hc, 1).stat_lv['spa']), (0, -1))
        self.assertEqual(_pivot(g_hc, 0).name, 'Starmie')

        # Contrary flips drops into +1/+1 -> stats changed -> user switches
        g_con = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', None, 'Contrary', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        with _Pinned():
            _turn(g_con, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual((_pivot(g_con, 1).stat_lv['atk'], _pivot(g_con, 1).stat_lv['spa']), (1, 1))
        self.assertEqual(_pivot(g_con, 0).name, 'Starmie')

        # Defiant triggers on each drop (Atk -1 +2 +2 = +3, SpA -1) -> stats changed -> user switches
        g_def = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Bisharp', None, 'Defiant', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        with _Pinned():
            _turn(g_def, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual((_pivot(g_def, 1).stat_lv['atk'], _pivot(g_def, 1).stat_lv['spa']), (3, -1))
        self.assertEqual(_pivot(g_def, 0).name, 'Starmie')

    @quiet
    def test_blocked_by_soundproof_and_lowers_stats_without_switching_on_last_pokemon(self):
        # Soundproof blocks sound move Parting Shot -> no drops, no switch
        g_sp = _battle(
            _team(
                _block('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Kommo-o', None, 'Soundproof', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        with _Pinned():
            _turn(g_sp, 'Parting Shot', 'Splash', serve=lambda seat: 1)
        self.assertEqual((_pivot(g_sp, 1).stat_lv['atk'], _pivot(g_sp, 1).stat_lv['spa']), (0, 0))
        self.assertEqual(_pivot(g_sp, 0).name, 'Incineroar')

        # Last alive Pokemon: still lowers target's Atk and SpA, stays on field
        g_last = _battle(
            _mon('Incineroar', None, 'Blaze', ['Parting Shot', 'Splash', 'Tackle', 'Bubble']),
            _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        for p in g_last.players[0].pkms[1:]:
            p.alive = False
            g_last.players[0].alive[p.pkm_id] = 0
        with _Pinned():
            _turn(g_last, 'Parting Shot', 'Splash')
        self.assertEqual((_pivot(g_last, 1).stat_lv['atk'], _pivot(g_last, 1).stat_lv['spa']), (-1, -1))
        self.assertEqual(_pivot(g_last, 0).name, 'Incineroar')


class HealingWishAndLunarDanceTests(unittest.TestCase):
    """Healing Wish & Lunar Dance: fail on last mon, bypass Magic Guard/Focus Sash, Lunar Dance restores PP."""

    @quiet
    def test_lunar_dance_restores_hp_status_and_pp_while_healing_wish_does_not_restore_pp(self):
        for move_name, restores_pp in (('Lunar Dance', True), ('Healing Wish', False)):
            with self.subTest(move=move_name):
                g = _battle(
                    _team(
                        _block('Cresselia', None, 'Levitate', [move_name, 'Splash', 'Tackle', 'Bubble']),
                        _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                    ),
                    _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                )
                starmie = g.players[0].pkms[1]
                starmie.HP = 50
                starmie.status = 'brn'
                starmie.pp = [3, 5, 1, 2]
                with _Pinned():
                    _turn(g, move_name, 'Splash', serve=lambda seat: 1)
                self.assertIs(_pivot(g, 0), starmie)
                self.assertEqual(starmie.HP, starmie.maxHP)
                self.assertIsNone(starmie.status)
                if restores_pp:
                    self.assertEqual(starmie.pp, starmie.maxpp)
                else:
                    self.assertEqual(starmie.pp, [3, 5, 1, 2])

    @quiet
    def test_fail_without_fainting_when_user_is_the_last_alive_pokemon(self):
        for move_name, slot_key in (('Healing Wish', 'healingwish'), ('Lunar Dance', 'lunardance')):
            with self.subTest(move=move_name):
                g = _battle(
                    _mon('Cresselia', None, 'Levitate', [move_name, 'Splash', 'Tackle', 'Bubble']),
                    _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                )
                for p in g.players[0].pkms[1:]:
                    p.alive = False
                    g.players[0].alive[p.pkm_id] = 0
                with _Pinned():
                    lines = _turn(g, move_name, 'Splash')
                self.assertTrue(g.players[0].pkms[0].alive)
                self.assertIsNone(g.env.loser)
                self.assertEqual(g.env.slot_condition[0][slot_key], 0)
                self.assertTrue(any('failed' in line.lower() for line in lines))

    @quiet
    def test_self_faint_ignores_magic_guard_and_focus_sash(self):
        # Magic Guard Clefable must still faint and heal its replacement
        g_mg = _battle(
            _team(
                _block('Clefable', None, 'Magic Guard', ['Healing Wish', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        g_mg.players[0].pkms[1].HP = 40
        with _Pinned():
            _turn(g_mg, 'Healing Wish', 'Splash', serve=lambda seat: 1)
        self.assertFalse(g_mg.players[0].pkms[0].alive)
        self.assertEqual(_pivot(g_mg, 0).name, 'Starmie')
        self.assertEqual(_pivot(g_mg, 0).HP, _pivot(g_mg, 0).maxHP)

        # Focus Sash Cresselia must still faint without consuming Focus Sash
        g_fs = _battle(
            _team(
                _block('Cresselia', 'Focus Sash', 'Levitate', ['Lunar Dance', 'Splash', 'Tackle', 'Bubble']),
                _block('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            ),
            _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        g_fs.players[0].pkms[1].HP = 40
        g_fs.players[0].pkms[1].pp[0] = 2
        with _Pinned():
            _turn(g_fs, 'Lunar Dance', 'Splash', serve=lambda seat: 1)
        self.assertFalse(g_fs.players[0].pkms[0].alive)
        self.assertEqual(g_fs.players[0].pkms[0].item, 'Focus Sash')
        self.assertEqual(_pivot(g_fs, 0).name, 'Starmie')
        self.assertEqual(_pivot(g_fs, 0).HP, _pivot(g_fs, 0).maxHP)
        self.assertEqual(_pivot(g_fs, 0).pp[0], _pivot(g_fs, 0).maxpp[0])


if __name__ == '__main__':
    unittest.main()
