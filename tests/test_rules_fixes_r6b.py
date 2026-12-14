"""Regression tests for Stage 5 rule fixes R6-b (pending issues #42, #43, #85, #138, #191, #199).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r6b -v
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                # noqa: E402
from engine import legality, queries                                        # noqa: E402
from lib.const import ActionType                                            # noqa: E402
from lib.functions import imm_ground                                        # noqa: E402
from tests.battle_steps import round_of                                     # noqa: E402
from tests.fixtures import (                                                # noqa: E402
    _Pinned, _battle, _block, _mon, _move_action, _pivot, _team,
    _turn)


def _round(g, a, b):
    handed = [
        {'type': ActionType.Switch, 'item': x[1]} if isinstance(x, tuple) else _move_action(player, x)
        for player, x in zip(g.players, (a, b))
    ]
    with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
        n = len(g.log.log_text)
        round_of(g, handed)
    return [line.strip() for line in g.log.log_text[n:]]


class Stage5R6bStatusAndFieldFixes(unittest.TestCase):
    """All six pending issues of Stage 5 batch R6-b (#42, #43, #85, #138, #191, #199)."""

    # ---- #42: Tailwind, Safeguard, Mat Block, Mist, Ghost Curse, Ingrain, Aqua Ring, Perish Song

    def test_42_tailwind_doubles_speed(self):
        # Snorlax (low Spe) with Tailwind outspeeds faster base-Spe opponent; stat_values doubles Spe
        g = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Tailwind', 'Tackle', 'Splash', 'Growl']),
            _mon('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me = _pivot(g, 0)
        before_spe = queries.stats(me, g.env).spe
        _round(g, 'Tailwind', 'Splash')
        self.assertEqual(g.env.side_condition[0]['tailwind'], 3)
        after_spe = queries.stats(me, g.env).spe
        self.assertEqual(after_spe, before_spe * 2)

    def test_42_safeguard_blocks_foe_status_not_self_or_infiltrator(self):
        # Safeguard blocks opponent Thunder Wave and Confusion, allows own Rest, bypassed by Infiltrator
        g = _battle(
            _mon('Blissey', None, 'Natural Cure', ['Safeguard', 'Rest', 'Splash', 'Tackle']),
            _mon('Snorlax', None, 'Thick Fat', ['Thunder Wave', 'Confuse Ray', 'Tackle', 'Splash']),
        )
        _round(g, 'Safeguard', 'Thunder Wave')
        self.assertIsNone(_pivot(g, 0).status)
        _round(g, 'Splash', 'Confuse Ray')
        self.assertEqual(_pivot(g, 0).vstatus['confusion'], 0)
        # Self-inflicted Rest still succeeds under own Safeguard
        _pivot(g, 0).HP = _pivot(g, 0).maxHP // 2
        _round(g, 'Rest', 'Splash')
        self.assertEqual(_pivot(g, 0).status, 'slp')
        self.assertEqual(_pivot(g, 0).HP, _pivot(g, 0).maxHP)

        # Infiltrator bypasses Safeguard
        g2 = _battle(
            _mon('Blissey', None, 'Natural Cure', ['Safeguard', 'Splash', 'Tackle', 'Growl']),
            _mon('Crobat', None, 'Infiltrator', ['Toxic', 'Splash', 'Tackle', 'Growl']),
        )
        _round(g2, 'Safeguard', 'Splash')
        _round(g2, 'Splash', 'Toxic')
        self.assertEqual(_pivot(g2, 0).status, 'tox')

    def test_42_mat_block_first_turn_blocks_attacks_not_status(self):
        # Mat Block succeeds on Turn 1, blocks damaging attack, lets Status move through, fails on Turn 2
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Mat Block', 'Splash', 'Tackle', 'Growl']),
            _mon('Snorlax', None, 'Thick Fat', ['Tackle', 'Thunder Wave', 'Splash', 'Growl']),
        )
        me = _pivot(g, 0)
        _round(g, 'Mat Block', 'Tackle')
        self.assertEqual(me.HP, me.maxHP)
        # Turn 2: Mat Block fails because not first turn on field -> Tackle hits
        _round(g, 'Mat Block', 'Tackle')
        self.assertLess(me.HP, me.maxHP)

        # Status moves bypass Mat Block even on Turn 1
        g2 = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Mat Block', 'Splash', 'Tackle', 'Growl']),
            _mon('Snorlax', None, 'Thick Fat', ['Thunder Wave', 'Tackle', 'Splash', 'Growl']),
        )
        _round(g2, 'Mat Block', 'Thunder Wave')
        self.assertEqual(_pivot(g2, 0).status, 'par')

    def test_42_mist_blocks_foe_stat_drops_not_infiltrator(self):
        # Mist blocks foe's Growl / Screech / Defog, allows self drops, bypassed by Infiltrator
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Mist', 'Splash', 'Tackle', 'Growl']),
            _mon('Snorlax', None, 'Thick Fat', ['Growl', 'Screech', 'Splash', 'Tackle']),
        )
        _round(g, 'Mist', 'Growl')
        self.assertEqual(_pivot(g, 0).stat_lv['atk'], 0)
        _round(g, 'Splash', 'Screech')
        self.assertEqual(_pivot(g, 0).stat_lv['def'], 0)

        # Infiltrator bypasses Mist
        g2 = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Mist', 'Splash', 'Tackle', 'Growl']),
            _mon('Crobat', None, 'Infiltrator', ['Screech', 'Splash', 'Tackle', 'Growl']),
        )
        _round(g2, 'Mist', 'Splash')
        _round(g2, 'Splash', 'Screech')
        self.assertEqual(_pivot(g2, 0).stat_lv['def'], -2)

    def test_42_ghost_curse_end_of_turn_quarter_hp(self):
        g = _battle(
            _mon('Gengar', None, 'Cursed Body', ['Curse', 'Splash', 'Tackle', 'Growl']),
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        foe = _pivot(g, 1)
        _round(g, 'Curse', 'Splash')
        self.assertTrue(foe.vstatus['curse'])
        self.assertEqual(foe.HP, foe.maxHP - foe.maxHP // 4)

    def test_42_ingrain_heals_traps_grounds_and_blocks_phaze(self):
        g = _battle(
            _team(_block('Crobat', None, 'Inner Focus', ['Ingrain', 'Splash', 'Tackle', 'Growl']),
                  _block('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
            _team(_block('Snorlax', None, 'Thick Fat', ['Splash', 'Roar', 'Earthquake', 'Growl'])),
        )
        me = _pivot(g, 0)
        self.assertTrue(imm_ground(me, g.env))
        me.HP = me.maxHP // 2
        _round(g, 'Ingrain', 'Splash')
        # Healed 1/16 max HP at end of turn
        self.assertEqual(me.HP, me.maxHP // 2 + me.maxHP // 16)
        # Grounded despite Flying type
        self.assertFalse(imm_ground(me, g.env))
        # Cannot voluntarily switch
        self.assertIsNotNone(legality.switch_limit(me, g.env, _pivot(g, 1)))
        self.assertFalse(me.can_switch)
        # Roar cannot force switch an Ingrained mon
        _round(g, 'Splash', 'Roar')
        self.assertEqual(g.players[0].pivot, 0)

    def test_42_aqua_ring_heals_one_sixteenth(self):
        g = _battle(
            _mon('Blastoise', None, 'Torrent', ['Aqua Ring', 'Splash', 'Tackle', 'Growl']),
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me = _pivot(g, 0)
        me.HP = me.maxHP // 2
        _round(g, 'Aqua Ring', 'Splash')
        self.assertEqual(me.HP, me.maxHP // 2 + me.maxHP // 16)

    def test_42_perish_song_faints_in_three_turns_and_soundproof_immune(self):
        g = _battle(
            _team(_block('Blissey', None, 'Natural Cure', ['Perish Song', 'Splash', 'Tackle', 'Growl']),
                  _block('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
            _team(_block('Electrode', None, 'Soundproof', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
                  _block('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        _round(g, 'Perish Song', 'Splash')
        # End of Turn 1: Blissey count 3, Soundproof Electrode unaffected (0)
        self.assertEqual(me.perish_count, 3)
        self.assertEqual(foe.perish_count, 0)
        _round(g, 'Splash', 'Splash')
        self.assertEqual(me.perish_count, 2)
        _round(g, 'Splash', 'Splash')
        self.assertEqual(me.perish_count, 1)
        self.assertTrue(me.alive)
        _round(g, 'Splash', 'Splash')
        self.assertFalse(me.alive)
        self.assertTrue(foe.alive)

    # ---- #43: 22 status moves

    def test_43_after_you_quash_and_instruct(self):
        # Instruct makes foe immediately repeat its last move (consuming 1 PP)
        g = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Instruct', 'After You', 'Quash', 'Splash']),
            _mon('Crobat', None, 'Inner Focus', ['Swords Dance', 'Splash', 'Tackle', 'Growl']),
        )
        foe = _pivot(g, 1)
        pp_before = foe.pp[0]
        _round(g, 'Instruct', 'Swords Dance')
        # Crobat used Swords Dance (+2) and Instruct made it use Swords Dance again (+4, 2 PP spent)
        self.assertEqual(foe.stat_lv['atk'], 4)
        self.assertEqual(foe.pp[0], pp_before - 2)
        # After You / Quash fail when moving second (Snorlax slower than Crobat)
        lines1 = _round(g, 'After You', 'Splash')
        self.assertTrue(any('fail' in ln.lower() for ln in lines1), lines1)
        lines2 = _round(g, 'Quash', 'Splash')
        self.assertTrue(any('fail' in ln.lower() for ln in lines2), lines2)

    def test_43_power_split_and_guard_split(self):
        g = _battle(
            _mon('Shuckle', None, 'Sturdy', ['Power Split', 'Guard Split', 'Splash', 'Tackle']),
            _mon('Garchomp', None, 'Rough Skin', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        want_atk = (me.stats['atk'] + foe.stats['atk']) // 2
        want_spa = (me.stats['spa'] + foe.stats['spa']) // 2
        want_def = (me.stats['def'] + foe.stats['def']) // 2
        want_spd = (me.stats['spd'] + foe.stats['spd']) // 2
        _round(g, 'Power Split', 'Splash')
        self.assertEqual((me.stats['atk'], foe.stats['atk']), (want_atk, want_atk))
        self.assertEqual((me.stats['spa'], foe.stats['spa']), (want_spa, want_spa))
        _round(g, 'Guard Split', 'Splash')
        self.assertEqual((me.stats['def'], foe.stats['def']), (want_def, want_def))
        self.assertEqual((me.stats['spd'], foe.stats['spd']), (want_spd, want_spd))

    def test_43_psycho_shift_and_refresh(self):
        # Psycho Shift transfers burn to foe and cures user
        g = _battle(
            _mon('Alakazam', None, 'Synchronize', ['Psycho Shift', 'Refresh', 'Splash', 'Tackle']),
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.status = 'brn'
        _round(g, 'Psycho Shift', 'Splash')
        self.assertIsNone(me.status)
        self.assertEqual(foe.status, 'brn')

        # Refresh cures own paralysis/burn/poison, fails on sleep
        me.status = 'par'
        _round(g, 'Refresh', 'Splash')
        self.assertIsNone(me.status)

    def test_43_entrainment_bestow_switcheroo_and_recycle(self):
        # Entrainment copies user ability onto foe
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Entrainment', 'Switcheroo', 'Bestow', 'Recycle']),
            _mon('Snorlax', 'Leftovers', 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.base_item = me.item = None
        _round(g, 'Entrainment', 'Splash')
        self.assertEqual(foe.current_ability, 'Inner Focus')

        # Switcheroo swaps items (Crobat None <-> Snorlax Leftovers)
        _round(g, 'Switcheroo', 'Splash')
        self.assertEqual((me.base_item, foe.base_item), ('Leftovers', None))

        # Bestow gives Crobat's Leftovers back to itemless Snorlax
        _round(g, 'Bestow', 'Splash')
        self.assertEqual((me.base_item, foe.base_item), (None, 'Leftovers'))

        # Recycle restores a consumed berry
        me.base_item = None
        me.item = None
        me.used_item = 'Sitrus Berry'
        _round(g, 'Recycle', 'Splash')
        self.assertEqual(me.base_item, 'Sitrus Berry')
        self.assertIsNone(me.used_item)

    def test_43_venom_drench_acupressure_camouflage_reflect_type_and_spite(self):
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Venom Drench', 'Acupressure', 'Camouflage', 'Reflect Type']),
            _mon('Snorlax', None, 'Thick Fat', ['Spite', 'Splash', 'Tackle', 'Growl']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # Venom Drench fails on unpoisoned foe, drops Atk/SpA/Spe on poisoned foe
        _round(g, 'Venom Drench', 'Splash')
        self.assertEqual((foe.stat_lv['atk'], foe.stat_lv['spa'], foe.stat_lv['spe']), (0, 0, 0))
        foe.status = 'psn'
        _round(g, 'Venom Drench', 'Splash')
        self.assertEqual((foe.stat_lv['atk'], foe.stat_lv['spa'], foe.stat_lv['spe']), (-1, -1, -1))

        # Acupressure boosts one random stat of user by +2
        before_sum = sum(me.stat_lv.values())
        _round(g, 'Acupressure', 'Splash')
        self.assertEqual(sum(me.stat_lv.values()), before_sum + 2)

        # Camouflage changes type based on terrain (Electric Terrain -> Electric; none -> Normal)
        g.env.terrain = 'electricterrain'
        g.env.terrain_turn = 5
        _round(g, 'Camouflage', 'Splash')
        self.assertEqual(me.attr, ['Electric'])

        # Reflect Type copies target's type (Snorlax -> Normal)
        _round(g, 'Reflect Type', 'Splash')
        self.assertEqual(me.attr, ['Normal'])

        # Spite deducts 4 PP from target's last move (Reflect Type, slot 3)
        pp_before = me.pp[3]
        _round(g, 'Reflect Type', 'Spite')
        # 1 PP spent using Reflect Type + 4 PP deducted by Spite = -5
        self.assertEqual(me.pp[3], max(0, pp_before - 5))

    def test_43_copycat_me_first_mimic_mirror_move_nature_power_and_assist(self):
        # Copycat calls the last move used in battle (Swords Dance)
        sd_ally = _block('Snorlax', None, 'Thick Fat', ['Swords Dance', 'Swords Dance', 'Swords Dance', 'Swords Dance'])
        g = _battle(
            _team(_block('Crobat', None, 'Inner Focus', ['Copycat', 'Mirror Move', 'Nature Power', 'Assist']),
                  sd_ally, sd_ally, sd_ally, sd_ally, sd_ally),
            _team(_block('Blissey', None, 'Natural Cure', ['Calm Mind', 'Splash', 'Tackle', 'Growl'])),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        _round(g, 'Assist', 'Calm Mind')
        # Assist called teammate Snorlax's Swords Dance -> Crobat Atk +2
        self.assertEqual(me.stat_lv['atk'], 2)
        # Copycat calls last move used (Blissey's Calm Mind) -> Crobat SpA +1, SpD +1
        _round(g, 'Copycat', 'Splash')
        self.assertEqual((me.stat_lv['spa'], me.stat_lv['spd']), (1, 1))
        # Mirror Move calls foe's last move with 'mirror' flag (Tackle) -> deals damage to Blissey
        _round(g, 'Copycat', 'Tackle')
        hp_before = foe.HP
        _round(g, 'Mirror Move', 'Splash')
        self.assertLess(foe.HP, hp_before)
        # Nature Power under Electric Terrain calls Thunderbolt -> deals damage to Blissey
        g.env.terrain = 'electricterrain'
        g.env.terrain_turn = 5
        hp_before2 = foe.HP
        lines_np = _round(g, 'Nature Power', 'Splash')
        self.assertTrue(any('Thunderbolt' in ln for ln in lines_np), lines_np)
        self.assertLess(foe.HP, hp_before2)

        # Me First steals foe's attacking move at 1.5x power; Mimic copies foe's last move with 5 PP
        g2 = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Me First', 'Mimic', 'Splash', 'Growl']),
            _mon('Snorlax', None, 'Thick Fat', ['Tackle', 'Splash', 'Growl', 'Tail Whip']),
        )
        me2, foe2 = _pivot(g2, 0), _pivot(g2, 1)
        _round(g2, 'Me First', 'Tackle')
        self.assertLess(foe2.HP, foe2.maxHP)
        _round(g2, 'Mimic', 'Splash')
        self.assertEqual(me2.moves[1], 'Tackle')
        self.assertEqual(me2.pp[1], 5)

    # ---- #85: Heal Block

    def test_85_heal_block_blocks_moves_and_healing(self):
        g = _battle(
            _mon('Klefki', None, 'Prankster', ['Heal Block', 'Splash', 'Tackle', 'Growl']),
            _mon('Alomomola', None, 'Healer', ['Recover', 'Wish', 'Splash', 'Tackle']),
        )
        foe = _pivot(g, 1)
        foe.HP = foe.maxHP // 2
        # Turn 1: Klefki (Prankster +1) uses Heal Block before Alomomola's Recover -> Recover fails before use!
        lines = _round(g, 'Heal Block', 'Recover')
        self.assertGreater(foe.vstatus['healblock'], 0)
        self.assertEqual(foe.HP, foe.maxHP // 2)
        self.assertTrue(any('Heal Block' in ln for ln in lines), lines)
        self.assertFalse(any('used Recover' in ln for ln in lines), lines)
        # Legal move mask disables Recover & Wish while Heal Block is active
        limits = legality.move_limits(foe)
        self.assertEqual(limits[0], legality.HEAL_BLOCKED)
        self.assertEqual(limits[1], legality.HEAL_BLOCKED)
        self.assertIsNone(limits[2])

    # ---- #138: Laser Focus, Bide, Charge, Electrify, Helping Hand, Powder, Rage Powder, Snatch, Spotlight

    def test_138_laser_focus_and_charge_effects_and_countdown(self):
        # Laser Focus: guarantees crit next turn, counts down to 0 after 2 rounds
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Laser Focus', 'Charge', 'Thunderbolt', 'Tackle']),
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        _round(g, 'Laser Focus', 'Splash')
        self.assertEqual(me.vstatus['laserfocus'], 1)
        self.assertEqual(queries.crit_chance(me, foe, Moves['tackle'], g.env)[0], 1.0)
        _round(g, 'Tackle', 'Splash')
        self.assertEqual(me.vstatus['laserfocus'], 0)

        # Charge: raises SpD +1, doubles Electric move power next turn, counts down to 0
        base_power = queries.power(me, foe, Moves['thunderbolt'], False)
        _round(g, 'Charge', 'Splash')
        self.assertEqual(me.stat_lv['spd'], 1)
        self.assertEqual(me.vstatus['charge'], 1)
        self.assertEqual(queries.power(me, foe, Moves['thunderbolt'], False), base_power * 2)
        _round(g, 'Tackle', 'Splash')
        self.assertEqual(me.vstatus['charge'], 0)

    def test_138_bide_stores_damage_and_unleashes_double(self):
        g = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Bide', 'Splash', 'Tackle', 'Growl']),
            _mon('Gengar', None, 'Cursed Body', ['Tackle', 'Splash', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # Turn 1: Snorlax uses Bide (+1 priority), stores damage from Gengar's Tackle
        _round(g, 'Bide', 'Tackle')
        self.assertEqual(me.vstatus['bide'], 2)
        dmg1 = me.maxHP - me.HP
        self.assertGreater(dmg1, 0)
        self.assertEqual(me.bide_damage, dmg1)
        # Turn 2: Snorlax locked in Bide, stores second Tackle
        _round(g, 'Bide', 'Tackle')
        self.assertEqual(me.vstatus['bide'], 1)
        total_taken = me.maxHP - me.HP
        self.assertEqual(me.bide_damage, total_taken)
        # Turn 3: Snorlax unleashes 2x total_taken, hitting Ghost-type Gengar!
        _round(g, 'Bide', 'Splash')
        self.assertEqual(me.vstatus['bide'], 0)
        self.assertIsNone(me.lock_move)
        self.assertEqual(foe.maxHP - foe.HP, min(foe.maxHP, total_taken * 2))

    def test_138_electrify_powder_and_snatch(self):
        # Electrify turns foe's Normal Tackle into Electric, blocked by Ground-type Garchomp, expires at EoT
        g = _battle(
            _mon('Garchomp', None, 'Rough Skin', ['Electrify', 'Powder', 'Snatch', 'Splash']),
            _mon('Snorlax', None, 'Thick Fat', ['Tackle', 'Flamethrower', 'Recover', 'Splash']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        _round(g, 'Electrify', 'Tackle')
        self.assertEqual(me.HP, me.maxHP)
        self.assertEqual(foe.vstatus['electrify'], 0)

        # Powder cancels foe's Fire move and deals 1/4 max HP damage to foe, expires at EoT
        _round(g, 'Powder', 'Flamethrower')
        self.assertEqual(me.HP, me.maxHP)
        self.assertEqual(foe.HP, foe.maxHP - foe.maxHP // 4)
        self.assertEqual(foe.vstatus['powder'], 0)

        # Snatch steals foe's Recover and heals Snatch user instead
        me.HP = me.maxHP // 2
        foe_hp = foe.HP
        _round(g, 'Snatch', 'Recover')
        self.assertEqual(me.HP, me.maxHP)
        self.assertEqual(foe.HP, foe_hp)
        self.assertEqual(me.vstatus['snatch'], 0)

    def test_138_helping_hand_fails_and_rage_powder_spotlight_expire(self):
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Helping Hand', 'Rage Powder', 'Spotlight', 'Splash']),
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        lines = _round(g, 'Helping Hand', 'Splash')
        self.assertTrue(any('fail' in ln.lower() for ln in lines), lines)
        self.assertEqual(foe.vstatus['helpinghand'], 0)
        _round(g, 'Rage Powder', 'Splash')
        self.assertEqual(me.vstatus['ragepowder'], 0)
        _round(g, 'Spotlight', 'Splash')
        self.assertEqual(foe.vstatus['spotlight'], 0)

    # ---- #191: Crafty Shield

    def test_191_crafty_shield_blocks_status_not_attacks_or_hazards(self):
        g = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Thunder Wave', 'Tackle', 'Stealth Rock', 'Splash']),
            _mon('Magikarp', None, 'Swift Swim', ['Crafty Shield', 'Splash', 'Tackle', 'Bubble']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # Blocks Thunder Wave (Status targeting foe)
        _round(g, 'Thunder Wave', 'Crafty Shield')
        self.assertIsNone(foe.status)
        # Does NOT block damaging Tackle
        _round(g, 'Tackle', 'Crafty Shield')
        self.assertLess(foe.HP, foe.maxHP)
        # Does NOT block Stealth Rock (foeSide hazard)
        _round(g, 'Stealth Rock', 'Crafty Shield')
        self.assertEqual(g.env.side_condition[1]['stealthrock'], 1)

    # ---- #199: Fairy Lock, Lucky Chant, Ion Deluge / Plasma Fists, Wide Guard

    def test_199_fairy_lock_traps_next_turn_and_lucky_chant_blocks_crit(self):
        g = _battle(
            _team(_block('Clefable', None, 'Magic Guard', ['Fairy Lock', 'Lucky Chant', 'Splash', 'Tackle']),
                  _block('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
            _team(_block('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # Fairy Lock lasts 2 turns -> still 1 after Turn 1 -> both sides trapped on Turn 2
        _round(g, 'Fairy Lock', 'Splash')
        self.assertEqual(g.env.pseudo_weather['fairylock'], 1)
        self.assertIsNotNone(legality.switch_limit(foe, g.env, me))
        self.assertFalse(foe.can_switch)
        # End of Turn 2: Fairy Lock ends -> can switch again
        _round(g, 'Splash', 'Splash')
        self.assertEqual(g.env.pseudo_weather['fairylock'], 0)
        self.assertIsNone(legality.switch_limit(foe, g.env, me))
        self.assertTrue(foe.can_switch)

        # Lucky Chant zeros critical hit chance against protected side
        self.assertGreater(queries.crit_chance(foe, me, Moves['slash'], g.env)[0], 0)
        _round(g, 'Lucky Chant', 'Splash')
        self.assertEqual(queries.crit_chance(foe, me, Moves['slash'], g.env), (0, 1))

    def test_199_ion_deluge_plasma_fists_and_wide_guard(self):
        # Ion Deluge converts Normal Tackle to Electric -> blocked by Ground-type Garchomp
        g = _battle(
            _mon('Garchomp', None, 'Rough Skin', ['Ion Deluge', 'Plasma Fists', 'Splash', 'Bubble']),
            _mon('Snorlax', None, 'Thick Fat', ['Tackle', 'Earthquake', 'Splash', 'Growl']),
        )
        me = _pivot(g, 0)
        _round(g, 'Ion Deluge', 'Tackle')
        self.assertEqual(me.HP, me.maxHP)
        # Plasma Fists deals damage AND activates Ion Deluge -> slower Tackle becomes Electric and has no effect
        _round(g, 'Plasma Fists', 'Tackle')
        self.assertEqual(me.HP, me.maxHP)
        self.assertLess(_pivot(g, 1).HP, _pivot(g, 1).maxHP)

        # Wide Guard blocks spread Earthquake, does NOT block single-target Tackle
        g2 = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Wide Guard', 'Splash', 'Tackle', 'Growl']),
            _mon('Garchomp', None, 'Rough Skin', ['Earthquake', 'Tackle', 'Splash', 'Growl']),
        )
        snor = _pivot(g2, 0)
        _round(g2, 'Wide Guard', 'Earthquake')
        self.assertEqual(snor.HP, snor.maxHP)
        _round(g2, 'Wide Guard', 'Tackle')
        self.assertLess(snor.HP, snor.maxHP)


if __name__ == '__main__':
    unittest.main()
