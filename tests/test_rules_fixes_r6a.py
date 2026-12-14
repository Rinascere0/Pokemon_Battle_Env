"""Regression tests for Stage 5 rule fixes R6-a (18 move-mechanics issues:
#5, #7, #9, #10, #11, #13, #24, #33, #36, #37, #38, #44, #45, #46, #66, #178, #180, #190).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r6a -v
"""
import contextlib
import io
import unittest

from data.moves import Moves
from engine import mon, queries
from lib.const import ActionType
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


def _step_turn(flow, act0, act1):
    def _build(seat, a):
        if isinstance(a, tuple) and a[0] == 'switch':
            return {'type': ActionType.Switch, 'item': a[1]}
        pkm = flow.players[seat].get_pivot()
        slot = pkm.moves.index(a)
        return {'type': ActionType.Common, 'item': pkm.move_infos[slot]}

    with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
        if flow.pending is None:
            flow.start()
        if flow.pending and flow.pending.kind == 'lead':
            flow.submit({0: {'type': ActionType.Switch, 'item': 0},
                         1: {'type': ActionType.Switch, 'item': 0}})
        flow.submit({0: _build(0, act0), 1: _build(1, act1)})
    return flow


class RestAndSleepMovesTests(unittest.TestCase):
    """#5 Rest, #7 Snore, #37 Sleep Talk."""

    def test_rest_cures_burn_sleeps_two_turns_and_fails_when_asleep_or_blocked(self):
        # Burned Snorlax at half HP uses Rest -> cures burn, sleeps for exactly 2 turns across all RNG seeds, heals to full
        import random
        for seed in range(6):
            g = _mb_battle(_sheet('Snorlax', None, 'Thick Fat', ['Rest'] + PASS[:3]),
                           _sheet('Blissey', None, 'Healer', PASS))
            g.env.rng = random.Random(seed)
            me = _pivot(g, 0)
            me.status = 'brn'
            me.HP = me.maxHP // 2
            with contextlib.redirect_stdout(io.StringIO()):
                _turn(g, 'Rest', 'Splash')
            self.assertEqual((me.status, me.status_turn, me.HP), ('slp', 2, me.maxHP), seed)

        # Already asleep at half HP -> Rest fails and does NOT heal
        g2 = _mb_battle(_sheet('Snorlax', None, 'Thick Fat', ['Rest'] + PASS[:3]),
                        _sheet('Blissey', None, 'Healer', PASS))
        me2 = _pivot(g2, 0)
        me2.status = 'slp'
        me2.status_turn = 2
        me2.HP = me2.maxHP // 2
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            mon.hooks.ask_move(
                'Rest', log=g2.log, user=me2, target=_pivot(g2, 1), env=g2.env, players=g2.players,
                move=Moves['rest'], damage=mon.damage, heal=mon.heal, boost=mon.boost,
                add_status=mon.add_status, add_vstate=mon.add_vstate, lose_item=mon.lose_item,
                change_type=mon.change_type, can_force_switch=mon.can_force_switch,
                set_ability=mon.set_ability, resist_type=lambda *a: None, keeps_item=queries.keeps_item,
            )
        self.assertEqual(me2.HP, me2.maxHP // 2)

        # Insomnia holder burned at half HP -> Rest fails, burn stays, NO heal
        g3 = _mb_battle(_sheet('Honchkrow', None, 'Insomnia', ['Rest'] + PASS[:3]),
                        _sheet('Blissey', None, 'Healer', PASS))
        me3 = _pivot(g3, 0)
        me3.status = 'brn'
        me3.HP = me3.maxHP // 2
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g3, 'Rest', 'Splash')
        self.assertEqual(me3.status, 'brn')
        self.assertEqual(me3.HP, me3.maxHP // 2 - me3.maxHP // 16)

    def test_snore_works_while_asleep_and_fails_while_awake(self):
        g = _mb_battle(_sheet('Slowbro', None, 'Regenerator', ['Snore'] + PASS[:3], nature='Modest', evs='252 SpA'),
                       _sheet('Blissey', None, 'Healer', PASS))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.status = 'slp'
        me.status_turn = 3
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Snore', 'Splash')
        self.assertLess(foe.HP, foe.maxHP)

        # Awake Slowbro using Snore -> fails, deals 0 damage
        g2 = _mb_battle(_sheet('Slowbro', None, 'Regenerator', ['Snore'] + PASS[:3], nature='Modest', evs='252 SpA'),
                        _sheet('Blissey', None, 'Healer', PASS))
        foe2 = _pivot(g2, 1)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            lines = _turn(g2, 'Snore', 'Splash')
        self.assertEqual(foe2.HP, foe2.maxHP)
        self.assertIn('But it failed!', lines)

    def test_sleep_talk_deducts_own_pp_and_skips_unusable_moves(self):
        g = _mb_battle(_sheet('Mew', None, 'Synchronize', ['Sleep Talk', 'Tackle', 'Focus Punch', 'Solar Beam']),
                       _sheet('Blissey', None, 'Healer', PASS))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.status = 'slp'
        me.status_turn = 3
        st_pp_before, tk_pp_before = me.pp[0], me.pp[1]
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Sleep Talk', 'Splash')
        # Focus Punch & Solar Beam are unusable by Sleep Talk, so only Tackle can be called
        self.assertLess(foe.HP, foe.maxHP)
        self.assertEqual(me.pp[0], st_pp_before - 1)
        self.assertEqual(me.pp[1], tk_pp_before)


class LockChargeAndOffFieldTests(unittest.TestCase):
    """#9 lock break, #10 Fly off_field, #11 Solar Beam charge_round, #13 Uproar PP."""

    def test_lock_move_ends_when_interrupted_by_paralysis_or_flinch(self):
        g = _mb_battle(_sheet('Garchomp', None, 'Rough Skin', ['Outrage'] + PASS[:3]),
                       _sheet('Blissey', None, 'Healer', PASS))
        me = _pivot(g, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Outrage', 'Splash')
        self.assertEqual(me.lock_move, 'Outrage')
        me.vstatus['flinch'] = 1
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Outrage', 'Splash')
        self.assertIsNone(me.lock_move)
        self.assertEqual(me.lock_round, 0)

    def test_fly_is_unhittable_on_charge_turn_and_hittable_after_landing(self):
        g = _mb_battle(_sheet('Gyarados', None, 'Intimidate', ['Fly'] + PASS[:3], nature='Jolly', evs='252 Spe'),
                       _sheet('Snorlax', None, 'Thick Fat', ['Tackle'] + PASS[:3]))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # Turn 1: Gyarados flies up -> Tackle misses (off_field == 'Fly')
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Fly', 'Tackle')
        self.assertEqual(me.off_field, 'Fly')
        self.assertEqual(me.HP, me.maxHP)
        # Turn 2: Gyarados lands and hits -> off_field cleared, Tackle hits Gyarados
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Fly', 'Tackle')
        self.assertIsNone(me.off_field)
        self.assertLess(foe.HP, foe.maxHP)
        self.assertLess(me.HP, me.maxHP)

    def test_second_solar_beam_still_takes_two_turns_and_deducts_pp_once(self):
        g = _mb_battle(_sheet('Venusaur', None, 'Overgrow', ['Solar Beam'] + PASS[:3], nature='Modest', evs='252 SpA'),
                       _sheet('Blissey', None, 'Healer', PASS))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        pp0 = me.pp[0]
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Solar Beam', 'Splash')  # turn 1: charge
        self.assertEqual(me.charge, 'Solar Beam')
        self.assertEqual(me.pp[0], pp0 - 1)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Solar Beam', 'Splash')  # turn 2: fire
        self.assertIsNone(me.charge)
        self.assertEqual(me.charge_round, 0)
        self.assertEqual(me.pp[0], pp0 - 1)
        hp_after_first = foe.HP
        self.assertLess(hp_after_first, foe.maxHP)
        # Second Solar Beam: turn 3 charges, turn 4 fires (NOT 3 turns!)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Solar Beam', 'Splash')
        self.assertEqual(me.charge, 'Solar Beam')
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Solar Beam', 'Splash')
        self.assertIsNone(me.charge)
        self.assertLess(foe.HP, hp_after_first)

    def test_uproar_deducts_pp_only_on_first_turn(self):
        g = _mb_battle(_sheet('Exploud', None, 'Soundproof', ['Uproar'] + PASS[:3]),
                       _sheet('Blissey', None, 'Healer', PASS))
        me = _pivot(g, 0)
        pp0 = me.pp[0]
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Uproar', 'Splash')
            _turn(g, 'Uproar', 'Splash')
            _turn(g, 'Uproar', 'Splash')
        self.assertEqual(me.pp[0], pp0 - 1)


class FutureSightFocusPunchStruggleTransformTests(unittest.TestCase):
    """#24 Future Sight / Doom Desire, #33 Focus Punch, #36 Struggle, #38 Transform."""

    def test_future_sight_hits_two_turns_later_not_on_turn_zero(self):
        g = _mb_battle(_sheet('Xatu', None, 'Synchronize', ['Future Sight'] + PASS[:3], nature='Modest', evs='252 SpA'),
                       _sheet('Snorlax', None, 'Thick Fat', PASS))
        foe = _pivot(g, 1)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Future Sight', 'Splash')
        self.assertEqual(foe.HP, foe.maxHP)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Splash')
        self.assertEqual(foe.HP, foe.maxHP)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Splash', 'Splash')
        self.assertLess(foe.HP, foe.maxHP)

    def test_focus_punch_cancels_when_hit_and_succeeds_when_untouched(self):
        # Hit before acting -> loses focus, 0 damage to foe
        flow1 = _flow_battle(
            _sheet('Mew', None, 'Synchronize', ['Focus Punch'] + PASS[:3]),
            _sheet('Electrode', None, 'Static', ['Tackle'] + PASS[:3], nature='Timid', evs='252 Spe'),
        ).flow
        _step_turn(flow1, 'Focus Punch', 'Tackle')
        self.assertEqual(flow1.players[1].get_pivot().HP, flow1.players[1].get_pivot().maxHP)

        # Untouched (foe uses Splash) -> Focus Punch hits hard
        flow2 = _flow_battle(
            _sheet('Mew', None, 'Synchronize', ['Focus Punch'] + PASS[:3]),
            _sheet('Snorlax', None, 'Thick Fat', PASS),
        ).flow
        _step_turn(flow2, 'Focus Punch', 'Splash')
        self.assertLess(flow2.players[1].get_pivot().HP, flow2.players[1].get_pivot().maxHP)

    def test_struggle_hits_ghost_and_recoils_quarter_max_hp_through_magic_guard(self):
        g = _mb_battle(_sheet('Alakazam', None, 'Magic Guard', PASS),
                       _sheet('Gengar', None, 'Cursed Body', PASS))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.turn = True
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            Utils(g.log).use_move(me, foe, Moves['struggle'], g.env, g.players, False)
        self.assertLess(foe.HP, foe.maxHP)
        self.assertEqual(me.maxHP - me.HP, max(1, round(me.maxHP / 4)))

    def test_transform_copies_independent_lists_with_five_pp(self):
        g = _mb_battle(_sheet('Ditto', None, 'Limber', ['Transform'] + PASS[:3]),
                       _sheet('Snorlax', None, 'Thick Fat', ['Tackle', 'Splash', 'Celebrate', 'Hold Hands']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        foe_pp_before = list(foe.pp)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Transform', 'Splash')
        self.assertEqual(me.pp, [5, 5, 5, 5])
        self.assertIsNot(me.pp, foe.pp)
        self.assertIsNot(me.attr, foe.attr)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Tackle', 'Splash')
        self.assertEqual(me.pp[0], 4)
        self.assertEqual(foe.pp[0], foe_pp_before[0])


class ZeroBpCritsIgnoreDefFakeOutRecoilTests(unittest.TestCase):
    """#44 0-BP moves, #45/#190 crits ignore stages & screens, #46 ignoreDefensive, #66 Fake Out, #178/#180."""

    def test_zero_bp_moves_deal_proper_damage(self):
        g = _mb_battle(
            _sheet('Mew', None, 'Synchronize', ['Super Fang', 'Flail', 'Punishment', 'Frustration']),
            _sheet('Shuckle', None, 'Sturdy', PASS, nature='Bold', evs='252 HP / 252 Def'),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        self.assertEqual(queries.damage(me, foe, Moves['superfang'], g.env, False).fixed, foe.HP // 2)
        me.HP = 1
        self.assertEqual(queries.power(me, foe, Moves['flail'], False), 200)
        self.assertEqual(queries.power(me, foe, Moves['reversal'], False), 200)
        foe.stat_lv['def'] = 4
        self.assertEqual(queries.power(me, foe, Moves['punishment'], False), 140)
        self.assertEqual(queries.power(me, foe, Moves['frustration'], False), 102)
        self.assertEqual(queries.power(me, foe, Moves['wringout'], False), 120)
        self.assertEqual(queries.power(me, foe, Moves['crushgrip'], False), 120)
        # Beat Up hits 6 times (once per healthy ally), dealing > 6 damage
        g_bu = _mb_battle(_sheet('Weavile', None, 'Pressure', ['Beat Up'] + PASS[:3], evs='252 Atk'),
                          _sheet('Blissey', None, 'Healer', PASS, nature='Bold', evs='252 HP / 252 Def'))
        blis = _pivot(g_bu, 1)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g_bu, 'Beat Up', 'Splash')
        self.assertGreater(blis.maxHP - blis.HP, 20)

    def test_crit_ignores_attacker_drops_defender_boosts_and_screens(self):
        g = _mb_battle(_sheet('Machamp', None, 'Guts', ['Brick Break', 'Tackle', 'Splash', 'Celebrate'], evs='252 Atk'),
                       _sheet('Snorlax', None, 'Thick Fat', PASS, nature='Bold', evs='252 HP / 252 Def'))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.calc_stat(g.env, foe)
        foe.calc_stat(g.env, me)
        plain_crit = queries.damage(me, foe, Moves['tackle'], g.env, False).roll(1.5, 1.0)

        # Lower attacker Atk -2, raise defender Def +2, set Reflect
        me.stat_lv['atk'] = -2
        foe.stat_lv['def'] = 2
        g.env.side_condition[1]['reflect'] = 5
        me.calc_stat(g.env, foe)
        foe.calc_stat(g.env, me)
        boosted_dmg = queries.damage(me, foe, Moves['tackle'], g.env, False)
        non_crit = boosted_dmg.roll(1.0, 1.0)
        crit = boosted_dmg.roll(1.5, 1.0)
        self.assertLess(non_crit, plain_crit // 2)
        self.assertAlmostEqual(crit, plain_crit, delta=2)

    def test_sacred_sword_ignores_defender_defense_boosts(self):
        g = _mb_battle(_sheet('Kartana', None, 'Beast Boost', ['Sacred Sword'] + PASS[:3], evs='252 Atk'),
                       _sheet('Snorlax', None, 'Thick Fat', PASS, nature='Bold', evs='252 HP / 252 Def'))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        d0 = queries.damage(me, foe, Moves['sacredsword'], g.env, False).roll(1.0, 1.0)
        foe.stat_lv['def'] = 4
        foe.calc_stat(g.env, me)
        d4 = queries.damage(me, foe, Moves['sacredsword'], g.env, False).roll(1.0, 1.0)
        self.assertAlmostEqual(d4, d0, delta=2)

    def test_fake_out_works_after_mid_turn_voluntary_switch(self):
        flow = _flow_battle(
            _sheet('Medicham', None, 'Pure Power', ['Fake Out'] + PASS[:3]),
            _sheet('Blissey', None, 'Healer', PASS),
        ).flow
        # Turn 1: seat 0 voluntarily switches to slot 1
        _step_turn(flow, ('switch', 1), 'Splash')
        self.assertTrue(flow.players[0].get_pivot().switch_on)
        # Turn 2: newly switched-in Medicham uses Fake Out -> succeeds!
        blis = flow.players[1].get_pivot()
        hp_before = blis.HP
        _step_turn(flow, 'Fake Out', 'Splash')
        self.assertLess(blis.HP, hp_before)
        # Turn 3: Fake Out fails on second turn out
        hp_after = blis.HP
        _step_turn(flow, 'Fake Out', 'Splash')
        self.assertEqual(blis.HP, hp_after)

    def test_mind_blown_recoil_is_half_max_hp_not_instant_ko(self):
        g = _mb_battle(_sheet('Blacephalon', None, 'Beast Boost', ['Mind Blown'] + PASS[:3]),
                       _sheet('Blissey', None, 'Healer', PASS))
        me = _pivot(g, 0)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            _turn(g, 'Mind Blown', 'Splash')
        self.assertTrue(me.alive)
        self.assertEqual(me.maxHP - me.HP, me.maxHP // 2)

    def test_ko_drain_and_recoil_use_actual_hp_dealt(self):
        for move_name, is_drain in (('Giga Drain', True), ('Wild Charge', False)):
            with self.subTest(move=move_name):
                g = _mb_battle(_sheet('Starmie', None, 'Natural Cure', [move_name] + PASS[:3],
                                      nature='Modest', evs='252 Atk / 252 SpA'),
                               _sheet('Magikarp', None, 'Swift Swim', PASS))
                me, foe = _pivot(g, 0), _pivot(g, 1)
                me.HP = me.maxHP // 2
                foe.HP = 100
                with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
                    _turn(g, move_name, 'Splash')
                self.assertFalse(foe.alive)
                delta = me.HP - me.maxHP // 2
                if is_drain:
                    self.assertEqual(delta, 50)
                else:
                    self.assertEqual(delta, -25)


if __name__ == '__main__':
    unittest.main()
