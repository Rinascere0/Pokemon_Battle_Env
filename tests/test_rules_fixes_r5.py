"""Regression tests for Stage 5 rule fixes R5: items (#82, #84, #105, #175, #181, #183, #195, #196, #197, #203).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r5 -v
"""
import contextlib
import io
import unittest

from data.moves import Moves
from engine import mon, queries
from engine.rules import items as item_rules
from lib.const import ActionType, SwitchType
from lib.functions import gen_z_move, imm_ground
from lib.read_team import parse_team_sheet
from main.log import BattleLog
from main.utils import Utils
from tests.test_engine_mold_breaker import _Pinned, _battle as _mb_battle, _pivot, _turn
from tests.test_engine_turn import _battle as _flow_battle


PASS = ['Splash', 'Celebrate', 'Hold Hands', 'Swallow']


def _sheet(species, item, ability, moves, nature='Adamant', evs='252 HP'):
    head = species if item is None else '%s @ %s' % (species, item)
    block = '\n'.join(
        [head, 'Ability: ' + ability, 'EVs: ' + evs, nature + ' Nature']
        + ['- ' + m for m in moves]
    )
    return '\n\n'.join([block] * 6)


def _step_turn(flow, move0, move1, type0=ActionType.Common, type1=ActionType.Common):
    """Run one turn on a TurnFlow, answering moves by name (or switch index)."""
    def _act(seat, m, t):
        if t == ActionType.Switch:
            return {'type': ActionType.Switch, 'item': m}
        pkm = flow.players[seat].get_pivot()
        slot = pkm.moves.index(m)
        return {'type': t, 'item': pkm.move_infos[slot]}

    with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
        if flow.pending is None:
            flow.start()
        if flow.pending and flow.pending.kind == 'lead':
            flow.submit({0: {'type': ActionType.Switch, 'item': 0},
                         1: {'type': ActionType.Switch, 'item': 0}})
        flow.submit({0: _act(0, move0, type0), 1: _act(1, move1, type1)})
    return flow


class WhiteHerbBattleLogTests(unittest.TestCase):
    """#203: White Herb must not crash BattleLog, restores negative stages, ignores +1 -> 0."""

    def test_white_herb_restores_drops_without_crashing_battle_log(self):
        t0 = _sheet('Blissey', 'White Herb', 'Healer', ['Close Combat'] + PASS[:3])
        t1 = _sheet('Snorlax', None, 'Thick Fat', ['Parting Shot'] + PASS[:3])
        g = _mb_battle(t0, t1)
        me, foe = _pivot(g, 0), _pivot(g, 1)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            lines = _turn(g, 'Splash', 'Parting Shot')
        # Parting Shot lowers BOTH atk and spa by 1; White Herb restores BOTH to 0 and emits cleanly
        self.assertIsNone(me.item)
        self.assertEqual((me.stat_lv['atk'], me.stat_lv['spa']), (0, 0))
        self.assertTrue(any('White Herb' in ln or 'prevented' in ln for ln in lines), lines)

    def test_white_herb_does_not_trigger_when_stat_stays_non_negative(self):
        t0 = _sheet('Blissey', 'White Herb', 'Healer', PASS)
        t1 = _sheet('Snorlax', None, 'Thick Fat', ['Growl'] + PASS[:3])
        g = _mb_battle(t0, t1)
        me = _pivot(g, 0)
        me.stat_lv['atk'] = 1
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Growl')
        self.assertEqual(me.stat_lv['atk'], 0)
        self.assertEqual(me.item, 'White Herb')


class ExclusiveZCrystalsTests(unittest.TestCase):
    """#82: All 8 preset exclusive Z-Crystals enable z_mask, generate signature Z-moves, and resist removal."""

    CASES = (
        ('Mew', 'Mewnium Z', 'Synchronize', 'Psychic', 'Genesis Supernova'),
        ('Kommo-o', 'Kommonium Z', 'Bulletproof', 'Clanging Scales', 'Clangorous Soulblaze'),
        ('Lunala', 'Lunalium Z', 'Shadow Shield', 'Moongeist Beam', 'Menacing Moonraze Maelstrom'),
        ('Marshadow', 'Marshadium Z', 'Technician', 'Spectral Thief', 'Soul-Stealing 7-Star Strike'),
        ('Necrozma-Dusk-Mane', 'Solganium Z', 'Prism Armor', 'Sunsteel Strike', 'Searing Sunraze Smash'),
        ('Necrozma-Dusk-Mane', 'Ultranecrozium Z', 'Prism Armor', 'Photon Geyser', 'Light That Burns the Sky'),
        ('Raichu-Alola', 'Aloraichium Z', 'Surge Surfer', 'Thunderbolt', 'Stoked Sparksurfer'),
        ('Decidueye', 'Decidium Z', 'Overgrow', 'Spirit Shackle', 'Sinister Arrow Raid'),
    )

    def test_exclusive_z_crystals_enable_z_mask_only_on_signature_move_and_species(self):
        for species, crystal, ability, base_move, z_name in self.CASES:
            with self.subTest(crystal=crystal):
                mon_ok = parse_team_sheet(_sheet(species, crystal, ability, [base_move, 'Splash', 'Celebrate', 'Hold Hands']))[0]
                self.assertEqual(mon_ok.z_mask, [True, False, False, False], crystal)
                z_move = gen_z_move(mon_ok.move_infos[0], mon_ok.item)
                self.assertEqual(z_move['name'], z_name)
                self.assertTrue(z_move.get('is_z_move'))
                # Wrong species holding the exclusive Z-Crystal cannot activate Z-Move
                mon_wrong = parse_team_sheet(_sheet('Smeargle', crystal, 'Own Tempo', [base_move, 'Splash', 'Celebrate', 'Hold Hands']))[0]
                self.assertEqual(mon_wrong.z_mask, [False, False, False, False], crystal)

    def test_exclusive_z_crystal_fires_in_battle_and_cannot_be_knocked_off(self):
        # Mewnium Z -> Genesis Supernova sets Psychic Terrain; Kommonium Z -> Clangorous Soulblaze boosts all 5 stats
        t0 = _sheet('Mew', 'Mewnium Z', 'Synchronize', ['Psychic'] + PASS[:3], nature='Modest', evs='252 SpA')
        t1 = _sheet('Blissey', None, 'Healer', ['Knock Off'] + PASS[:3])
        flow = _flow_battle(t0, t1).flow
        _step_turn(flow, 'Psychic', 'Knock Off', type0=ActionType.Z_Move)
        self.assertEqual(flow.env.terrain, 'psychicterrain')
        self.assertEqual(flow.players[0].get_pivot().item, 'Mewnium Z')

        t2 = _sheet('Kommo-o', 'Kommonium Z', 'Bulletproof', ['Clanging Scales'] + PASS[:3], nature='Modest', evs='252 SpA')
        flow2 = _flow_battle(t2, t1).flow
        _step_turn(flow2, 'Clanging Scales', 'Splash', type0=ActionType.Z_Move)
        kommo = flow2.players[0].get_pivot()
        for stat in ('atk', 'def', 'spa', 'spd', 'spe'):
            self.assertEqual(kommo.stat_lv[stat], 1, stat)


class FiveUnimplementedItemsTests(unittest.TestCase):
    """#84: Thick Club, Soul Dew (Gen 7), Bright Powder, Weakness Policy, Power Herb."""

    def test_thick_club_doubles_marowak_and_cubone_atk_only(self):
        g_tc = _mb_battle(_sheet('Marowak-Alola', 'Thick Club', 'Lightning Rod', PASS, evs='252 Atk'),
                          _sheet('Blissey', None, 'Healer', PASS))
        g_no = _mb_battle(_sheet('Marowak-Alola', 'Leftovers', 'Lightning Rod', PASS, evs='252 Atk'),
                          _sheet('Blissey', None, 'Healer', PASS))
        self.assertEqual(_pivot(g_tc, 0).Atk, _pivot(g_no, 0).Atk * 2)
        g_other = _mb_battle(_sheet('Snorlax', 'Thick Club', 'Thick Fat', PASS, evs='252 Atk'),
                             _sheet('Blissey', None, 'Healer', PASS))
        g_other_no = _mb_battle(_sheet('Snorlax', 'Leftovers', 'Thick Fat', PASS, evs='252 Atk'),
                                _sheet('Blissey', None, 'Healer', PASS))
        self.assertEqual(_pivot(g_other, 0).Atk, _pivot(g_other_no, 0).Atk)

    def test_soul_dew_gen7_boosts_latias_latios_psychic_and_dragon_moves_by_1_2x(self):
        g_sd = _mb_battle(_sheet('Latias', 'Soul Dew', 'Levitate', ['Psychic', 'Draco Meteor', 'Ice Beam', 'Splash'],
                                 nature='Timid', evs='252 SpA'),
                          _sheet('Blissey', None, 'Healer', PASS))
        g_no = _mb_battle(_sheet('Latias', 'Leftovers', 'Levitate', ['Psychic', 'Draco Meteor', 'Ice Beam', 'Splash'],
                                 nature='Timid', evs='252 SpA'),
                          _sheet('Blissey', None, 'Healer', PASS))
        lat_sd, foe_sd = _pivot(g_sd, 0), _pivot(g_sd, 1)
        lat_no, foe_no = _pivot(g_no, 0), _pivot(g_no, 1)
        # Gen 7 Soul Dew does NOT boost SpA/SpD stats directly; boosts Psychic & Dragon damage by 1.2x
        self.assertEqual((lat_sd.Satk, lat_sd.Sdef), (lat_no.Satk, lat_no.Sdef))
        for mv in ('psychic', 'dracometeor'):
            d_sd = queries.damage(lat_sd, foe_sd, Moves[mv], g_sd.env, False)
            d_no = queries.damage(lat_no, foe_no, Moves[mv], g_no.env, False)
            self.assertAlmostEqual(d_sd.other, d_no.other * 1.2, places=6, msg=mv)
        # Non-Psychic/Dragon move (Ice Beam) is unaffected
        d_ice_sd = queries.damage(lat_sd, foe_sd, Moves['icebeam'], g_sd.env, False)
        d_ice_no = queries.damage(lat_no, foe_no, Moves['icebeam'], g_no.env, False)
        self.assertAlmostEqual(d_ice_sd.other, d_ice_no.other, places=6)

    def test_bright_powder_reduces_incoming_move_accuracy_by_10_percent(self):
        g_bp = _mb_battle(_sheet('Snorlax', None, 'Thick Fat', ['Rock Slide'] + PASS[:3]),
                          _sheet('Alomomola', 'Bright Powder', 'Regenerator', PASS))
        g_no = _mb_battle(_sheet('Snorlax', None, 'Thick Fat', ['Rock Slide'] + PASS[:3]),
                          _sheet('Alomomola', 'Leftovers', 'Regenerator', PASS))
        acc_bp = queries.accuracy(_pivot(g_bp, 0), _pivot(g_bp, 1), Moves['rockslide'], g_bp.env, False)
        acc_no = queries.accuracy(_pivot(g_no, 0), _pivot(g_no, 1), Moves['rockslide'], g_no.env, False)
        self.assertAlmostEqual(acc_bp, acc_no * 0.9, places=6)

    def test_weakness_policy_triggers_on_super_effective_hit_only(self):
        # Super-effective Earthquake hits Magearna @ Weakness Policy -> +2 Atk, +2 SpA, item consumed
        g = _mb_battle(_sheet('Magearna', 'Weakness Policy', 'Soul-Heart', PASS, nature='Bold', evs='252 HP / 252 Def'),
                       _sheet('Magikarp', None, 'Swift Swim', ['Earthquake', 'Tackle', 'Seismic Toss', 'Splash']))
        me = _pivot(g, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Tackle')
        self.assertEqual((me.item, me.stat_lv['atk'], me.stat_lv['spa']), ('Weakness Policy', 0, 0))
        # Fixed-damage Fighting move (Seismic Toss) against Normal-type Snorlax does NOT trigger Weakness Policy
        g_fix = _mb_battle(_sheet('Snorlax', 'Weakness Policy', 'Thick Fat', PASS),
                           _sheet('Magikarp', None, 'Swift Swim', ['Seismic Toss'] + PASS[:3]))
        snor = _pivot(g_fix, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g_fix, 'Splash', 'Seismic Toss')
        self.assertEqual((snor.item, snor.stat_lv['atk'], snor.stat_lv['spa']), ('Weakness Policy', 0, 0))
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Earthquake')
        self.assertIsNone(me.item)
        self.assertEqual((me.stat_lv['atk'], me.stat_lv['spa']), (2, 2))

    def test_power_herb_completes_geomancy_in_one_turn_and_yields_to_sun_for_solar_beam(self):
        # Geomancy completes turn 1 and consumes Power Herb
        g = _mb_battle(_sheet('Xerneas', 'Power Herb', 'Fairy Aura', ['Geomancy'] + PASS[:3]),
                       _sheet('Blissey', None, 'Healer', PASS))
        xern = _pivot(g, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Geomancy', 'Splash')
        self.assertIsNone(xern.item)
        self.assertIsNone(xern.charge)
        self.assertEqual((xern.stat_lv['spa'], xern.stat_lv['spd'], xern.stat_lv['spe']), (2, 2, 2))

        # Solar Beam in Sun uses Sun, NOT Power Herb
        g2 = _mb_battle(_sheet('Venusaur', 'Power Herb', 'Overgrow', ['Solar Beam'] + PASS[:3]),
                        _sheet('Blissey', None, 'Healer', PASS))
        g2.env.weather = g2.env.real_weather = 'sunnyday'
        venu = _pivot(g2, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g2, 'Solar Beam', 'Splash')
        self.assertEqual(venu.item, 'Power Herb')
        self.assertIsNone(venu.charge)


class AirBalloonTests(unittest.TestCase):
    """#175: Air Balloon works on normal strings (switch-in, Ground immunity, pops on direct hit, not indirect)."""

    def test_air_balloon_blocks_ground_announces_and_pops_on_direct_hit(self):
        # Parse from plain team sheet (non-interned 'Air Balloon' string)
        t0 = _sheet('Starmie', 'Air Balloon', 'Natural Cure', PASS)
        t1 = _sheet('Magikarp', None, 'Swift Swim', ['Earthquake', 'Tackle', 'Splash', 'Celebrate'])
        g = _mb_battle(t0, t1)
        me = _pivot(g, 0)
        self.assertTrue(imm_ground(me, g.env))
        self.assertTrue(any('Air Balloon' in ln for ln in g.log.log_text), g.log.log_text)
        hp_before = me.HP
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Earthquake')
        self.assertEqual(me.HP, hp_before)
        self.assertEqual(me.item, 'Air Balloon')
        # Direct Tackle pops Air Balloon
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Tackle')
        self.assertIsNone(me.item)
        self.assertFalse(imm_ground(me, g.env))
        self.assertTrue(any('popped' in ln for ln in g.log.log_text), g.log.log_text)

    def test_air_balloon_does_not_pop_on_indirect_damage(self):
        t0 = _sheet('Starmie', 'Air Balloon', 'Natural Cure', PASS)
        t1 = _sheet('Blissey', None, 'Healer', ['Toxic'] + PASS[:3])
        g = _mb_battle(t0, t1)
        me = _pivot(g, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Toxic')
        self.assertEqual(me.status, 'tox')
        self.assertLess(me.HP, me.maxHP)
        self.assertEqual(me.item, 'Air Balloon')


class EjectButtonAndRedCardTests(unittest.TestCase):
    """#105 & #181: Eject Button and Red Card do not trigger on Status moves or after being phased out."""

    def test_status_moves_do_not_trigger_eject_button_or_red_card(self):
        for item_name in ('Eject Button', 'Red Card'):
            with self.subTest(item=item_name):
                t0 = _sheet('Starmie', None, 'Natural Cure', ['Thunder Wave', 'Tackle', 'Splash', 'Celebrate'])
                t1 = _sheet('Blissey', item_name, 'Healer', PASS)
                flow = _flow_battle(t0, t1).flow
                _step_turn(flow, 'Thunder Wave', 'Splash')
                self.assertEqual(flow.pending.kind, 'turn')
                self.assertEqual(flow.players[1].pivot, 0)
                self.assertEqual(flow.players[1].get_pivot().item, item_name)

    def test_roar_does_not_trigger_benched_eject_button(self):
        t0 = _sheet('Snorlax', None, 'Thick Fat', ['Roar'] + PASS[:3])
        t1 = _sheet('Blissey', 'Eject Button', 'Healer', PASS)
        flow = _flow_battle(t0, t1).flow
        _step_turn(flow, 'Roar', 'Splash')
        self.assertEqual(flow.pending.kind, 'in_turn')
        self.assertEqual(flow.pending.seats, (1,))
        benched = flow.players[1].pkms[0]
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            flow.submit({1: {'type': ActionType.Switch, 'item': 1}})
        # Must go straight to next turn, NOT ask seat 1 to switch a second time
        self.assertEqual(flow.pending.kind, 'turn')
        self.assertEqual(flow.players[1].pivot, 1)
        self.assertEqual(benched.item, 'Eject Button')


class BigRootTests(unittest.TestCase):
    """#183: Big Root boosts drain/Leech Seed/Strength Sap by 1.3x, NOT Recover/Leftovers."""

    def test_big_root_ignores_recover_and_boosts_giga_drain(self):
        def _recover_gain(item_name):
            g = _mb_battle(_sheet('Starmie', item_name, 'Natural Cure', ['Recover'] + PASS[:3]),
                           _sheet('Blissey', None, 'Healer', PASS))
            me = _pivot(g, 0)
            me.HP = me.maxHP // 4
            with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
                _turn(g, 'Recover', 'Splash')
            return me.HP - me.maxHP // 4

        self.assertEqual(_recover_gain('Big Root'), _recover_gain(None))

        def _drain_gain(item_name):
            g = _mb_battle(_sheet('Venusaur', item_name, 'Overgrow', ['Giga Drain'] + PASS[:3],
                                  nature='Modest', evs='252 SpA'),
                           _sheet('Blissey', None, 'Healer', PASS))
            me = _pivot(g, 0)
            me.HP = 10
            with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
                _turn(g, 'Giga Drain', 'Splash')
            return me.HP - 10

        plain = _drain_gain(None)
        boosted = _drain_gain('Big Root')
        self.assertGreater(boosted, plain)
        self.assertAlmostEqual(boosted / plain, 1.3, delta=0.05)


class ItemRemovalTrickAndStealTests(unittest.TestCase):
    """#195, #196, #197: unified unremovable-item protection, Trick order, Thief & Covet."""

    def _after(self, holder, move, user_ability='Healer', user_item='Sitrus Berry'):
        g = _mb_battle(_sheet(holder[0], holder[1], holder[2], PASS),
                       _sheet('Blissey', user_item, user_ability, [move] + PASS[:3]))
        target, user = _pivot(g, 0), _pivot(g, 1)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', move)
        return target.item, user.item

    def test_unremovable_items_and_sticky_hold_protected_everywhere(self):
        protected = (
            ('Arceus-Fire', 'Flame Plate', 'Multitype'),
            ('Silvally', 'Fire Memory', 'RKS System'),
            ('Genesect', 'Burn Drive', 'Download'),
            ('Golem', 'Leftovers', 'Sticky Hold'),
            ('Kyogre-Primal', 'Blue Orb', 'Primordial Sea'),
            ('Groudon-Primal', 'Red Orb', 'Desolate Land'),
            ('Giratina-Origin', 'Griseous Orb', 'Levitate'),
            ('Charizard', 'Charizardite X', 'Blaze'),
            ('Charizard', 'Firium Z', 'Blaze'),
            ('Marshadow', 'Marshadium Z', 'Technician'),
        )
        for holder in protected:
            with self.subTest(holder=holder[0], item=holder[1]):
                # Knock Off cannot remove
                self.assertEqual(self._after(holder, 'Knock Off')[0], holder[1])
                # Trick fails without duplicating or swapping either item (#195 & #196)
                self.assertEqual(self._after(holder, 'Trick'), (holder[1], 'Sitrus Berry'))
                # Magician cannot steal
                self.assertEqual(self._after(holder, 'Quick Attack', 'Magician', None), (holder[1], None))
                # Thief cannot steal
                self.assertEqual(self._after(holder, 'Thief', 'Healer', None), (holder[1], None))

        # Foreign Mega Stone held by another species CAN be knocked off / stolen (#195)
        self.assertEqual(self._after(('Snorlax', 'Charizardite X', 'Thick Fat'), 'Knock Off')[0], None)

    def test_knock_off_power_does_not_boost_on_arceus_plate_or_orbs_but_does_on_foreign_mega_stone(self):
        def _power(species, item, ability='Multitype'):
            g = _mb_battle(_sheet(species, item, ability, PASS),
                           _sheet('Blissey', 'Sitrus Berry', 'Healer', ['Knock Off'] + PASS[:3]))
            return queries.power(_pivot(g, 1), _pivot(g, 0), Moves['knockoff'], False)

        self.assertEqual(_power('Arceus-Fire', 'Flame Plate'), 65)
        self.assertEqual(_power('Groudon-Primal', 'Red Orb', 'Desolate Land'), 65)
        self.assertEqual(_power('Kyogre-Primal', 'Blue Orb', 'Primordial Sea'), 65)
        self.assertEqual(_power('Giratina-Origin', 'Griseous Orb', 'Levitate'), 65)
        self.assertAlmostEqual(_power('Snorlax', 'Charizardite X', 'Thick Fat'), 65 * 1.5)

    def test_trick_fails_when_both_itemless_and_transfers_when_one_side_holds_item(self):
        # Both itemless -> fail
        g0 = _mb_battle(_sheet('Snorlax', None, 'Thick Fat', PASS),
                        _sheet('Blissey', None, 'Healer', ['Trick'] + PASS[:3]))
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            lines0 = _turn(g0, 'Splash', 'Trick')
        self.assertIn('But it failed!', lines0)
        self.assertEqual((_pivot(g0, 0).item, _pivot(g0, 1).item), (None, None))

        # One side holds removable item, other holds None -> succeeds (official Gen 7 rule)
        self.assertEqual(self._after(('Snorlax', None, 'Thick Fat'), 'Trick'), ('Sitrus Berry', None))

        # User holding unremovable Mega Stone against Charizard -> fails, neither changes
        self.assertEqual(
            self._after(('Charizard', 'Leftovers', 'Blaze'), 'Trick', 'Healer', 'Charizardite X'),
            ('Leftovers', 'Charizardite X'),
        )

    def test_thief_and_covet_steal_removable_item_when_user_has_none(self):
        for move in ('Thief', 'Covet'):
            with self.subTest(move=move):
                # User has no item -> steals target's Leftovers
                self.assertEqual(
                    self._after(('Snorlax', 'Leftovers', 'Thick Fat'), move, 'Healer', None),
                    (None, 'Leftovers'),
                )
                # User already holds an item -> does NOT steal
                self.assertEqual(
                    self._after(('Snorlax', 'Leftovers', 'Thick Fat'), move, 'Healer', 'Sitrus Berry'),
                    ('Leftovers', 'Sitrus Berry'),
                )


if __name__ == '__main__':
    unittest.main()
