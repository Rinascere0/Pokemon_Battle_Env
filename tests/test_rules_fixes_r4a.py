"""Regression tests for Stage 5 rule fixes R4-a (19 broken abilities: pending issues
34, 51, 52, 54-59, 61, 106, 108, 110, 124, 127, 166, 182, 184, 185).
"""
import unittest

from engine import legality, mon, queries
from engine.turn import IN_TURN, TURN
from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _mon, _pivot, _team, _turn
from tests.test_engine_turn import Plan, _battle as _flow_battle, _reach, _sheet, _submit


class TruantTests(unittest.TestCase):
    """Pending issue 34: Truant loafs every other turn."""

    def test_truant_loafs_every_other_turn_and_resets_on_switch(self):
        team0 = _team(
            _block('Slaking', None, 'Truant', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        team1 = _mon('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl'])
        g = _battle(team0, team1)
        slaking, foe = _pivot(g, 0), _pivot(g, 1)

        # Turn 1: acts
        hp0 = foe.HP
        pp0 = slaking.pp[0]
        with _Pinned():
            lines1 = _turn(g, 'Tackle', 'Splash')
        self.assertLess(foe.HP, hp0)
        self.assertEqual(slaking.pp[0], pp0 - 1)
        self.assertFalse(slaking.can_gen_move)
        self.assertFalse(any('loafing' in l for l in lines1))

        # Turn 2: loafs (no damage, no PP deducted)
        hp1 = foe.HP
        with _Pinned():
            lines2 = _turn(g, 'Tackle', 'Splash')
        self.assertEqual(foe.HP, hp1)
        self.assertEqual(slaking.pp[0], pp0 - 1)
        self.assertTrue(slaking.can_gen_move)
        self.assertTrue(any('Truant' in l for l in lines2), lines2)
        self.assertTrue(any('loafing' in l for l in lines2), lines2)

        # Turn 3: acts again
        with _Pinned():
            lines3 = _turn(g, 'Tackle', 'Splash')
        self.assertLess(foe.HP, hp1)
        self.assertEqual(slaking.pp[0], pp0 - 2)
        self.assertFalse(slaking.can_gen_move)
        self.assertFalse(any('loafing' in l for l in lines3))

        # Turn 4: loafs again
        hp3 = foe.HP
        with _Pinned():
            lines4 = _turn(g, 'Tackle', 'Splash')
        self.assertEqual(foe.HP, hp3)
        self.assertEqual(slaking.pp[0], pp0 - 2)
        self.assertTrue(any('loafing' in l for l in lines4), lines4)


class TrappingAbilityTests(unittest.TestCase):
    """Pending issues 51 & 110: Shadow Tag, Magnet Pull, Arena Trap."""

    def test_shadow_tag_traps_normal_but_not_ghost_or_shadow_tag_or_shed_shell(self):
        g = _battle(
            _team(_block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Gengar', None, 'Cursed Body', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Wobbuffet', None, 'Shadow Tag', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Chansey', 'Shed Shell', 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl'])),
            _mon('Wobbuffet', None, 'Shadow Tag', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        foe = _pivot(g, 1)
        blissey, gengar, wobb, chansey = g.players[0].pkms[:4]
        self.assertEqual(legality.switch_limit(blissey, g.env, foe), 'Shadow Tag')
        self.assertIsNone(legality.switch_limit(gengar, g.env, foe))
        self.assertIsNone(legality.switch_limit(wobb, g.env, foe))
        self.assertIsNone(legality.switch_limit(chansey, g.env, foe))

    def test_magnet_pull_checks_victim_steel_type_not_trapper(self):
        g = _battle(
            _team(_block('Skarmory', None, 'Keen Eye', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Aegislash', None, 'Stance Change', ['Splash', 'Tackle', 'Bubble', 'Growl'])),
            _mon('Nosepass', None, 'Magnet Pull', ['Splash', 'Tackle', 'Bubble', 'Growl']),  # pure Rock trapper
        )
        foe = _pivot(g, 1)
        skarmory, blissey, aegislash = g.players[0].pkms[:3]
        self.assertEqual(legality.switch_limit(skarmory, g.env, foe), 'Magnet Pull')
        self.assertIsNone(legality.switch_limit(blissey, g.env, foe))
        self.assertIsNone(legality.switch_limit(aegislash, g.env, foe))  # Ghost immune to trapping

    def test_arena_trap_checks_victim_groundedness_not_trapper(self):
        g = _battle(
            _team(_block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Skarmory', None, 'Keen Eye', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Rotom', None, 'Levitate', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Gengar', None, 'Cursed Body', ['Splash', 'Tackle', 'Bubble', 'Growl'])),
            _mon('Dugtrio', None, 'Arena Trap', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        foe = _pivot(g, 1)
        blissey, skarmory, rotom, gengar = g.players[0].pkms[:4]
        self.assertEqual(legality.switch_limit(blissey, g.env, foe), 'Arena Trap')
        self.assertIsNone(legality.switch_limit(skarmory, g.env, foe))
        self.assertIsNone(legality.switch_limit(rotom, g.env, foe))
        self.assertIsNone(legality.switch_limit(gengar, g.env, foe))
        # Trapper itself floating does not disable Arena Trap on grounded victim
        foe.attr = ['Flying']
        self.assertEqual(legality.switch_limit(blissey, g.env, foe), 'Arena Trap')


class SturdyTests(unittest.TestCase):
    """Pending issue 52: Sturdy survives fatal hit at full HP and blocks OHKO moves."""

    def test_sturdy_survives_fatal_hit_at_full_hp_and_preserves_focus_sash(self):
        g = _battle(
            _mon('Skarmory', 'Focus Sash', 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Machamp', None, 'Guts', ['Close Combat', 'Splash', 'Tackle', 'Growl']),
        )
        me = _pivot(g, 0)
        me.maxHP = me.HP = 10
        with _Pinned():
            lines = _turn(g, 'Splash', 'Close Combat')
        self.assertTrue(me.alive)
        self.assertEqual(me.HP, 1)
        self.assertEqual(me.base_item, 'Focus Sash')
        self.assertTrue(any('Sturdy' in l for l in lines), lines)
        self.assertTrue(any('endured' in l for l in lines), lines)

    def test_sturdy_blocks_ohko_moves_unless_mold_breaker(self):
        g = _battle(
            _mon('Skarmory', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Excadrill', None, 'Sand Rush', ['Horn Drill', 'Splash', 'Tackle', 'Growl']),
        )
        me = _pivot(g, 0)
        with _Pinned(0.05):
            lines = _turn(g, 'Splash', 'Horn Drill')
        self.assertTrue(me.alive)
        self.assertEqual(me.HP, me.maxHP)
        self.assertTrue(any('Sturdy' in l for l in lines), lines)

        # Mold Breaker bypasses Sturdy both for OHKO and fatal damage
        g2 = _battle(
            _mon('Skarmory', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Excadrill', None, 'Mold Breaker', ['Close Combat', 'Splash', 'Tackle', 'Growl']),
        )
        me2 = _pivot(g2, 0)
        me2.maxHP = me2.HP = 10
        with _Pinned():
            _turn(g2, 'Splash', 'Close Combat')
        self.assertFalse(me2.alive)


class SandForceRecklessHustleTests(unittest.TestCase):
    """Pending issues 54, 55, 56: Sand Force, Reckless, Hustle."""

    def test_sand_force_boosts_damage_and_grants_sandstorm_immunity(self):
        g_sf = _battle(
            _mon('Gastrodon', None, 'Sand Force', ['Power Gem', 'Splash', 'Tackle', 'Growl']),
            _mon('Registeel', None, 'Clear Body', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        g_ctl = _battle(
            _mon('Gastrodon', None, 'Storm Drain', ['Power Gem', 'Splash', 'Tackle', 'Growl']),
            _mon('Registeel', None, 'Clear Body', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        for g in (g_sf, g_ctl):
            g.env.set_weather('Sandstorm', None, g.log)
            # Change to pure Water so Sandstorm immunity comes strictly from Sand Force
            _pivot(g, 0).attr = ['Water']
        me_sf, foe_sf = _pivot(g_sf, 0), _pivot(g_sf, 1)
        me_ctl, foe_ctl = _pivot(g_ctl, 0), _pivot(g_ctl, 1)
        hp_sf0, hp_ctl0 = foe_sf.HP, foe_ctl.HP
        with _Pinned():
            _turn(g_sf, 'Power Gem', 'Splash')
        with _Pinned():
            _turn(g_ctl, 'Power Gem', 'Splash')
        dmg_sf = hp_sf0 - foe_sf.HP
        dmg_ctl = hp_ctl0 - foe_ctl.HP
        self.assertGreater(dmg_sf, dmg_ctl)
        self.assertAlmostEqual(dmg_sf / dmg_ctl, 1.3, delta=0.05)
        # Sand Force user takes zero sandstorm chip, control takes 1/16
        self.assertEqual(me_sf.HP, me_sf.maxHP)
        self.assertLess(me_ctl.HP, me_ctl.maxHP)

    def test_reckless_boosts_recoil_and_crash_damage_moves_not_struggle(self):
        from data.moves import Moves
        g = _battle(
            _mon('Staraptor', None, 'Reckless', ['Brave Bird', 'High Jump Kick', 'Tackle', 'Splash']),
            _mon('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.calc_stat(g.env, foe)
        foe.calc_stat(g.env, me)
        d_bb = queries.damage(me, foe, Moves['bravebird'], g.env, False)
        d_hjk = queries.damage(me, foe, Moves['highjumpkick'], g.env, False)
        d_str = queries.damage(me, foe, Moves['struggle'], g.env, False)
        d_tkl = queries.damage(me, foe, Moves['tackle'], g.env, False)
        self.assertAlmostEqual(d_bb.other, 1.2, places=6)
        self.assertAlmostEqual(d_hjk.other, 1.2, places=6)
        self.assertAlmostEqual(d_str.other, 1.0, places=6)
        self.assertAlmostEqual(d_tkl.other, 1.0, places=6)

    def test_hustle_boosts_attack_by_50_percent(self):
        g = _battle(
            _mon('Durant', None, 'Hustle', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _mon('Durant', None, 'Swarm', ['Tackle', 'Splash', 'Bubble', 'Growl']),
        )
        hustle_mon, swarm_mon = _pivot(g, 0), _pivot(g, 1)
        s_h = queries.stats(hustle_mon, g.env)
        s_s = queries.stats(swarm_mon, g.env)
        self.assertEqual(s_h.atk, int(s_s.atk * 1.5))


class StatAndVolatileAbilityTests(unittest.TestCase):
    """Pending issues 57, 58, 59, 61: Big Pecks, Cute Charm, Oblivious, Clear Body vs Sticky Web."""

    def test_big_pecks_protects_defense_not_attack(self):
        g = _battle(
            _mon('Mandibuzz', None, 'Big Pecks', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Blissey', None, 'Natural Cure', ['Leer', 'Growl', 'Splash', 'Tackle']),
        )
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Splash', 'Leer')
        with _Pinned():
            _turn(g, 'Splash', 'Growl')
        self.assertEqual(me.stat_lv['def'], 0)
        self.assertEqual(me.stat_lv['atk'], -1)

    def test_cute_charm_infatuates_opposite_gender_attacker_on_contact(self):
        g = _battle(
            _mon('Mew', None, 'Synchronize', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _mon('Mew', None, 'Cute Charm', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        attacker, defender = _pivot(g, 0), _pivot(g, 1)
        attacker.gender = 'M'
        defender.gender = 'F'
        with _Pinned(0.1):
            lines = _turn(g, 'Tackle', 'Splash')
        self.assertGreater(attacker.vstatus['attract'], 0)
        self.assertIs(attacker.attract_user, defender)
        self.assertTrue(any('Cute Charm' in l for l in lines), lines)

    def test_oblivious_blocks_taunt_and_attract(self):
        g = _battle(
            _mon('Slowbro', None, 'Oblivious', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Taunt', 'Attract', 'Splash', 'Tackle']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.gender = 'M'
        foe.gender = 'F'
        with _Pinned():
            _turn(g, 'Splash', 'Taunt')
        self.assertEqual(me.vstatus['taunt'], 0)
        with _Pinned():
            _turn(g, 'Splash', 'Attract')
        self.assertEqual(me.vstatus['attract'], 0)

    def test_clear_body_white_smoke_full_metal_body_block_sticky_web(self):
        for name, ability in (('Registeel', 'Clear Body'), ('Torkoal', 'White Smoke'), ('Solgaleo', 'Full Metal Body')):
            with self.subTest(ability=ability):
                g = _battle(
                    _team(_block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                          _block(name, None, ability, ['Splash', 'Tackle', 'Bubble', 'Growl'])),
                    _mon('Galvantula', None, 'Compound Eyes', ['Sticky Web', 'Splash', 'Tackle', 'Growl']),
                )
                with _Pinned():
                    _turn(g, 'Splash', 'Sticky Web')
                # Switch into Sticky Web
                incoming = g.players[0].pkms[1]
                mon.switch(g.log, incoming, g.env, g.players, old_pivot=_pivot(g, 0), foe=_pivot(g, 1))
                self.assertEqual(incoming.stat_lv['spe'], 0, ability)


class EmergencyExitTests(unittest.TestCase):
    """Pending issue 106: Emergency Exit vs confusion self-hit, Sheer Force, Mold Breaker."""

    def test_confusion_self_hit_does_not_trigger_emergency_exit(self):
        flow = _flow_battle(
            _sheet('Golisopod', None, 'Emergency Exit', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _sheet('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        ).flow
        _reach(flow, Plan({}), TURN)
        goli = flow.players[0].get_pivot()
        goli.HP = goli.maxHP // 2 + 1
        goli.vstatus['confusion'] = 3
        with _Pinned(0.1):
            flow.env.rng._point = 0.1 if hasattr(flow.env.rng, '_point') else None
            # Pin confusion self-hit roll (< 1/3)
            from tests.test_engine_turn import Steady
            flow.env.rng = Steady(0.1)
            _submit(flow, Plan({0: ['Tackle'], 1: ['Splash']}))
        self.assertEqual(flow.pending.kind, TURN)
        self.assertIs(flow.players[0].get_pivot(), goli)
        self.assertLess(goli.HP, goli.maxHP / 2)
        self.assertFalse(goli.to_give_way)

    def test_sheer_force_boosted_move_suppresses_emergency_exit(self):
        flow = _flow_battle(
            _sheet('Nidoking', None, 'Sheer Force', ['Sludge Wave', 'Earthquake', 'Splash', 'Tackle']),
            _sheet('Golisopod', None, 'Emergency Exit', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        ).flow
        _reach(flow, Plan({}), TURN)
        goli = flow.players[1].get_pivot()
        goli.HP = goli.maxHP // 2 + 1
        _submit(flow, Plan({0: ['Sludge Wave'], 1: ['Splash']}))
        self.assertEqual(flow.pending.kind, TURN)
        self.assertIs(flow.players[1].get_pivot(), goli)
        self.assertLess(goli.HP, goli.maxHP / 2)

    def test_mold_breaker_does_not_suppress_emergency_exit(self):
        flow = _flow_battle(
            _sheet('Excadrill', None, 'Mold Breaker', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _sheet('Golisopod', None, 'Emergency Exit', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        ).flow
        _reach(flow, Plan({}), TURN)
        goli = flow.players[1].get_pivot()
        goli.HP = goli.maxHP // 2 + 1
        _submit(flow, Plan({0: ['Tackle'], 1: ['Splash']}))
        self.assertEqual(flow.pending.kind, IN_TURN)
        self.assertEqual(flow.pending.seats, (1,))


class UnnerveAirLockPickpocketTests(unittest.TestCase):
    """Pending issues 108, 124, 127: Unnerve, Air Lock / Cloud Nine, Pickpocket & Magician."""

    def test_unnerve_consistently_blocks_berry_and_restores_when_gone(self):
        flow = _flow_battle(
            _sheet('Blissey', 'Sitrus Berry', 'Natural Cure', ['Soft-Boiled', 'Toxic', 'Protect', 'Splash']),
            _sheet('Mamoswine', 'Leftovers', 'Unnerve', ['Earthquake', 'Ice Shard', 'Protect', 'Splash']),
        ).flow
        _reach(flow, Plan({}), TURN)
        me, foe = [p.get_pivot() for p in flow.players]
        results = []
        for _ in range(4):
            me.calc_stat(flow.env, foe)
            results.append(me.item)
        self.assertEqual(results, [None, None, None, None])
        # Once foe loses Unnerve, berry is consistently back
        foe.ability = foe.current_ability = 'Thick Fat'
        after = []
        for _ in range(4):
            me.calc_stat(flow.env, foe)
            after.append(me.item)
        self.assertEqual(after, ['Sitrus Berry'] * 4)

    def test_air_lock_and_cloud_nine_suppress_on_entry_and_restore_on_leave_without_going_negative(self):
        flow = _flow_battle(
            _sheet('Pelipper', None, 'Drizzle', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _team(_block('Rayquaza', None, 'Air Lock', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl'])),
        ).flow
        _reach(flow, Plan({}), TURN)
        self.assertEqual(flow.env.real_weather, 'RainDance')
        self.assertIsNone(flow.env.weather)
        self.assertEqual(flow.env.air_lock, 1)

        # Rayquaza switches out to Blissey -> air_lock drops to 0 (not negative), rain resumes
        _submit(flow, Plan({0: ['Splash'], 1: ['switch']}))
        self.assertEqual(flow.env.air_lock, 0)
        self.assertEqual(flow.env.weather, 'RainDance')

        # Setting a new weather afterwards takes effect immediately
        flow.env.set_weather('sunnyday', None, flow.log)
        self.assertEqual(flow.env.real_weather, 'sunnyday')
        self.assertEqual(flow.env.weather, 'sunnyday')

        # Cloud Nine fainting lifts air_lock cleanly and never double-decrements on replacement switch-in
        flow2 = _flow_battle(
            _sheet('Pelipper', None, 'Drizzle', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _team(_block('Golduck', None, 'Cloud Nine', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl'])),
        ).flow
        _reach(flow2, Plan({}), TURN)
        self.assertEqual((flow2.env.air_lock, flow2.env.weather), (1, None))
        flow2.players[1].get_pivot().HP = 1
        _submit(flow2, Plan({0: ['Tackle'], 1: ['Splash']}))
        self.assertEqual((flow2.env.air_lock, flow2.env.weather), (0, 'RainDance'))
        _submit(flow2, Plan({1: ['switch']}))
        self.assertEqual((flow2.env.air_lock, flow2.env.weather), (0, 'RainDance'))

        # Trace copying Air Lock increments air_lock once (not twice)
        flow3 = _flow_battle(
            _sheet('Gardevoir', None, 'Trace', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _sheet('Rayquaza', None, 'Air Lock', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        ).flow
        _reach(flow3, Plan({}), TURN)
        self.assertEqual(flow3.env.air_lock, 2)

    def test_pickpocket_defender_steals_on_contact_and_attacker_pickpocket_does_not(self):
        # Defender with Pickpocket steals attacker's Leftovers on contact
        g1 = _battle(
            _mon('Blissey', 'Leftovers', 'Natural Cure', ['Tackle', 'Bubble', 'Splash', 'Growl']),
            _mon('Weavile', None, 'Pickpocket', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        atk1, dfn1 = _pivot(g1, 0), _pivot(g1, 1)
        dfn1.item = dfn1.base_item = None
        # Non-contact move (Bubble) must NOT trigger Pickpocket
        with _Pinned():
            _turn(g1, 'Bubble', 'Splash')
        self.assertEqual(atk1.base_item, 'Leftovers')
        self.assertIsNone(dfn1.base_item)
        # Contact move (Tackle) triggers Pickpocket
        with _Pinned():
            lines1 = _turn(g1, 'Tackle', 'Splash')
        self.assertIsNone(atk1.base_item)
        self.assertEqual(dfn1.base_item, 'Leftovers')
        self.assertTrue(any("Weavile 's Pickpocket" in l for l in lines1), lines1)
        # Observation reflects victim lost its item (Told tracks 'steal')
        self.assertIsNone(g1.get_state(1)['foe_team']['pkms'][0]['item'])

        # Attacker with Pickpocket does NOT steal defender's Leftovers
        g2 = _battle(
            _mon('Weavile', None, 'Pickpocket', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _mon('Blissey', 'Leftovers', 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        atk2, dfn2 = _pivot(g2, 0), _pivot(g2, 1)
        atk2.item = atk2.base_item = None
        with _Pinned():
            _turn(g2, 'Tackle', 'Splash')
        self.assertIsNone(atk2.base_item)
        self.assertEqual(dfn2.base_item, 'Leftovers')

        # Attacker with Magician steals defender's item and announces Magician (not defender's ability)
        g3 = _battle(
            _mon('Hoopa', None, 'Magician', ['Tackle', 'Splash', 'Bubble', 'Growl']),
            _mon('Blissey', 'Leftovers', 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        atk3, dfn3 = _pivot(g3, 0), _pivot(g3, 1)
        atk3.item = atk3.base_item = None
        with _Pinned():
            lines3 = _turn(g3, 'Tackle', 'Splash')
        self.assertEqual(atk3.base_item, 'Leftovers')
        self.assertIsNone(dfn3.base_item)
        self.assertTrue(any("Hoopa 's Magician" in l for l in lines3), lines3)
        self.assertFalse(any("Natural Cure" in l for l in lines3), lines3)
        self.assertIsNone(g3.get_state(0)['foe_team']['pkms'][0]['item'])


class PressureColorChangeMagicGuardDestinyBondTests(unittest.TestCase):
    """Pending issues 166, 182, 184, 185."""

    def test_pressure_clamps_pp_at_zero_and_blocks_reuse(self):
        g = _battle(
            _mon('Altaria', None, 'Natural Cure', ['Roost', 'Tackle', 'Splash', 'Growl']),
            _mon('Suicune', None, 'Pressure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
        )
        me = _pivot(g, 0)
        me.pp[0] = 1
        with _Pinned():
            _turn(g, 'Roost', 'Splash')
        self.assertEqual(me.pp[0], 0)
        self.assertEqual(legality.move_limits(me)[0], legality.NO_PP)
        self.assertFalse(me.move_mask[0])

    def test_color_change_takes_move_type_not_no_attr(self):
        g = _battle(
            _mon('Kecleon', None, 'Color Change', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Magikarp', None, 'Swift Swim', ['Bubble', 'Tackle', 'Splash', 'Flail']),
        )
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Splash', 'Bubble')
        self.assertEqual(me.attr, ['Water'])
        with _Pinned():
            _turn(g, 'Splash', 'Tackle')
        self.assertEqual(me.attr, ['Normal'])

    def test_leech_seed_against_magic_guard_heals_nothing(self):
        g = _battle(
            _mon('Starmie', None, 'Magic Guard', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Magikarp', None, 'Swift Swim', ['Leech Seed', 'Splash', 'Tackle', 'Flail']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        with _Pinned():
            _turn(g, 'Splash', 'Leech Seed')
        foe.HP -= 60
        before_foe = foe.HP
        with _Pinned():
            lines = _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.HP, me.maxHP)
        self.assertEqual(foe.HP, before_foe)
        self.assertFalse(any('leech seed' in l or 'healed' in l for l in lines), lines)

    def test_fainted_attacker_does_not_activate_moxie_beast_boost_or_battle_bond(self):
        for species, ability in (('Garchomp', 'Moxie'), ('Kartana', 'Beast Boost'), ('Greninja', 'Battle Bond')):
            with self.subTest(ability=ability):
                g = _battle(
                    _mon(species, None, ability, ['Tackle', 'Splash', 'Bubble', 'Growl']),
                    _mon('Magikarp', None, 'Swift Swim', ['Destiny Bond', 'Splash', 'Tackle', 'Flail']),
                )
                me, foe = _pivot(g, 0), _pivot(g, 1)
                with _Pinned():
                    _turn(g, 'Splash', 'Destiny Bond')
                foe.HP = 1
                with _Pinned():
                    lines = _turn(g, 'Tackle', 'Splash')
                self.assertFalse(me.alive)
                self.assertEqual(me.name, species)
                self.assertFalse(any(ability in l or 'Greninja-Ash' in l for l in lines), lines)


if __name__ == '__main__':
    unittest.main()
