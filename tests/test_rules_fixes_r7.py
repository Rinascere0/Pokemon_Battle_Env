"""Regression tests for Stage 5 rule fixes R7 (final batch: pending issues #3, #62, #63, #64, #103, #109, #176, #177, #189).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r7 -v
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
from data.pokedex import pokedex                                            # noqa: E402
from engine import legality, queries                                        # noqa: E402
from engine.mon import add_status                                           # noqa: E402
from engine.turn import IN_TURN, TURN                                       # noqa: E402
from lib.const import ActionType                                            # noqa: E402
from lib.functions import calc_type_buff, imm_ground                        # noqa: E402
from tests.battle_steps import round_of                                     # noqa: E402
from tests.test_engine_mold_breaker import (                                # noqa: E402
    _Pinned, _battle, _block, _mon, _move_action, _pivot, _team, _two_teams,
)


def _round(g, a, b):
    handed = [
        {'type': ActionType.Switch, 'item': x[1]} if isinstance(x, tuple) else _move_action(player, x)
        for player, x in zip(g.players, (a, b))
    ]
    with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
        n = len(g.log.log_text)
        round_of(g, handed)
    return [line.strip() for line in g.log.log_text[n:]]


class Stage5R7FinalRuleFixes(unittest.TestCase):
    """All nine final pending issues of Stage 5 batch R7."""

    def test_3_gmax_entries_have_positive_base_species_weight(self):
        zero_entries = [k for k, v in pokedex.items() if v.get('weightkg', 0) <= 0]
        self.assertEqual(zero_entries, [])
        self.assertEqual(pokedex['venusaurgmax']['weightkg'], pokedex['venusaur']['weightkg'])
        self.assertEqual(pokedex['snorlaxgmax']['weightkg'], pokedex['snorlax']['weightkg'])
        self.assertEqual(pokedex['eternatuseternamax']['weightkg'], pokedex['eternatus']['weightkg'])

    def test_62_ice_immune_to_freeze_and_electric_immune_to_paralysis(self):
        g = _battle(
            _mon('Glalie', None, 'Inner Focus', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
            _mon('Electrode', None, 'Soundproof', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        glalie, electrode = _pivot(g, 0), _pivot(g, 1)
        # Ice type immune to freeze; Electric type immune to paralysis
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(add_status(g.log, glalie, g.env, g.players, 'frz', electrode))
            self.assertIsNone(glalie.status)
            self.assertFalse(add_status(g.log, electrode, g.env, g.players, 'par', glalie))
            self.assertIsNone(electrode.status)
            # Non-Ice can still be frozen; non-Electric can still be paralyzed
            self.assertTrue(add_status(g.log, electrode, g.env, g.players, 'frz', glalie))
            self.assertEqual(electrode.status, 'frz')
            self.assertTrue(add_status(g.log, glalie, g.env, g.players, 'par', electrode))
            self.assertEqual(glalie.status, 'par')

    def test_63_thawing_move_clears_freeze_and_executes(self):
        g = _battle(
            _mon('Mew', None, 'Synchronize', ['Scald', 'Flamethrower', 'Splash', 'Tackle']),
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # With _Pinned() (0.5 > 0.2 natural thaw threshold), Scald must still thaw and hit!
        me.status = 'frz'
        lines = _round(g, 'Scald', 'Splash')
        self.assertIsNone(me.status)
        self.assertLess(foe.HP, foe.maxHP)
        self.assertFalse(any('frozen solid' in ln for ln in lines), lines)
        # Non-thawing Fire move (Flamethrower) stays frozen when roll > 0.2
        me.status = 'frz'
        hp_before = foe.HP
        lines2 = _round(g, 'Flamethrower', 'Splash')
        self.assertEqual(me.status, 'frz')
        self.assertEqual(foe.HP, hp_before)
        self.assertTrue(any('frozen solid' in ln for ln in lines2), lines2)

    def test_64_psychic_terrain_only_blocks_positive_priority_on_grounded_targets(self):
        # Negative-priority Circle Throw is NOT blocked by Psychic Terrain
        g = _battle(
            _mon('Clefable', None, 'Magic Guard', ['Circle Throw', 'Quick Attack', 'Splash', 'Tackle']),
            _mon('Snorlax', None, 'Thick Fat', ['Psychic Terrain', 'Splash', 'Tackle', 'Growl']),
        )
        foe = _pivot(g, 1)
        _round(g, 'Splash', 'Psychic Terrain')
        hp_before = foe.HP
        _round(g, 'Circle Throw', 'Splash')
        self.assertLess(foe.HP, hp_before)
        # Positive-priority Quick Attack IS blocked against grounded Snorlax
        hp_before2 = foe.HP
        lines = _round(g, 'Quick Attack', 'Splash')
        self.assertEqual(foe.HP, hp_before2)
        self.assertTrue(any('Psychic Terrain' in ln for ln in lines), lines)

        # Positive-priority Quick Attack is NOT blocked against ungrounded Flying-type Crobat
        g2 = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Quick Attack', 'Psychic Terrain', 'Splash', 'Tackle']),
            _mon('Crobat', None, 'Inner Focus', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
        )
        crobat = _pivot(g2, 1)
        _round(g2, 'Psychic Terrain', 'Splash')
        _round(g2, 'Quick Attack', 'Splash')
        self.assertLess(crobat.HP, crobat.maxHP)

    def test_103_phaze_moves_and_red_card_switch_randomly_without_asking(self):
        # Roar forces a random bench switch without pausing for an IN_TURN request
        env = _two_teams(
            _team(_block('Snorlax', None, 'Thick Fat', ['Roar', 'Dragon Tail', 'Tackle', 'Splash']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
            _team(_block('Clefable', None, 'Magic Guard', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
                  _block('Garchomp', None, 'Rough Skin', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
                  _block('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        g, flow = env.g, env.battle.flow
        self.assertEqual(flow.pending.kind, TURN)
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            flow.submit({0: _move_action(g.players[0], 'Roar'), 1: _move_action(g.players[1], 'Splash')})
        # Must NOT pause on IN_TURN: goes straight to end of round / next TURN with a bench mon switched in
        self.assertNotEqual(flow.pending.kind if flow.pending else None, IN_TURN)
        self.assertNotEqual(g.players[1].pivot, 0)

        # Dragon Tail also switches randomly without IN_TURN pause
        if flow.pending is None and not flow.done:
            flow.next_round()
        prev_pivot = g.players[1].pivot
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            flow.submit({0: _move_action(g.players[0], 'Dragon Tail'), 1: _move_action(g.players[1], 'Splash')})
        self.assertNotEqual(flow.pending.kind if flow.pending else None, IN_TURN)
        self.assertNotEqual(g.players[1].pivot, prev_pivot)

        # Red Card also switches attacker randomly without IN_TURN pause
        env2 = _two_teams(
            _team(_block('Snorlax', None, 'Thick Fat', ['Tackle', 'Splash', 'Growl', 'Tail Whip']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
            _team(_block('Clefable', 'Red Card', 'Magic Guard', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
        )
        g2, flow2 = env2.g, env2.battle.flow
        with _Pinned(), contextlib.redirect_stdout(io.StringIO()):
            flow2.submit({0: _move_action(g2.players[0], 'Tackle'), 1: _move_action(g2.players[1], 'Splash')})
        self.assertNotEqual(flow2.pending.kind if flow2.pending else None, IN_TURN)
        self.assertNotEqual(g2.players[0].pivot, 0)

    def test_109_turn_1_lead_trapped_by_arena_trap_shadow_tag_magnet_pull(self):
        # Right after leads are sent out (Turn 1, before any turn ends), Arena Trap traps grounded lead!
        g = _battle(
            _team(_block('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
                  _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
            _team(_block('Dugtrio', None, 'Arena Trap', ['Splash', 'Tackle', 'Growl', 'Tail Whip'])),
        )
        me = _pivot(g, 0)
        self.assertEqual(g.Round, 1)
        self.assertFalse(me.can_switch)
        self.assertFalse(legality.legal(g.players[0], g.env, g.players).switch.may)

    def test_176_gravity_grounds_all_pokemon_and_lets_ground_hit_flying(self):
        g = _battle(
            _mon('Crobat', None, 'Inner Focus', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
            _mon('Snorlax', None, 'Thick Fat', ['Gravity', 'Earthquake', 'Grassy Terrain', 'Splash']),
        )
        crobat = _pivot(g, 0)
        self.assertTrue(imm_ground(crobat, g.env))
        self.assertEqual(calc_type_buff(Moves['earthquake'], crobat, g.env), 0)
        _round(g, 'Splash', 'Gravity')
        # Under Gravity, Flying-type Crobat is grounded and takes super-effective Ground damage (Poison/Flying -> 2x)
        self.assertFalse(imm_ground(crobat, g.env))
        self.assertEqual(calc_type_buff(Moves['earthquake'], crobat, g.env), 2)
        _round(g, 'Splash', 'Earthquake')
        self.assertLess(crobat.HP, crobat.maxHP)

        # Grounded non-Flying mon also stays grounded and heals under Grassy Terrain + Gravity
        g2 = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
            _mon('Blissey', None, 'Natural Cure', ['Grassy Terrain', 'Gravity', 'Splash', 'Tackle']),
        )
        snor = _pivot(g2, 0)
        _round(g2, 'Splash', 'Grassy Terrain')
        snor.HP = snor.maxHP // 2
        _round(g2, 'Splash', 'Gravity')
        self.assertEqual(snor.HP, snor.maxHP // 2 + snor.maxHP // 16)

    def test_177_electric_terrain_only_blocks_sleep_for_grounded_pokemon(self):
        # Ungrounded Levitate Bronzong CAN be put to sleep under Electric Terrain; grounded Snorlax CANNOT
        g = _battle(
            _mon('Bronzong', None, 'Levitate', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
            _mon('Snorlax', None, 'Thick Fat', ['Electric Terrain', 'Spore', 'Splash', 'Tackle']),
        )
        _round(g, 'Splash', 'Electric Terrain')
        _round(g, 'Splash', 'Spore')
        self.assertEqual(_pivot(g, 0).status, 'slp')

        g2 = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
            _mon('Blissey', None, 'Natural Cure', ['Electric Terrain', 'Spore', 'Splash', 'Tackle']),
        )
        _round(g2, 'Splash', 'Electric Terrain')
        _round(g2, 'Splash', 'Spore')
        self.assertIsNone(_pivot(g2, 0).status)

    def test_189_reflect_and_aurora_veil_do_not_stack_to_quarter(self):
        g = _battle(
            _mon('Snorlax', None, 'Thick Fat', ['Tackle', 'Flamethrower', 'Splash', 'Growl']),
            _mon('Blissey', None, 'Natural Cure', ['Reflect', 'Light Screen', 'Aurora Veil', 'Splash']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.calc_stat(g.env, foe)
        foe.calc_stat(g.env, me)
        # Reflect alone: 0.5x
        g.env.side_condition[1]['reflect'] = 5
        d_reflect = queries.damage(me, foe, Moves['tackle'], g.env, False)
        self.assertAlmostEqual(d_reflect.other, 0.5)
        # Reflect + Aurora Veil together: still 0.5x (NOT 0.25x!)
        g.env.side_condition[1]['auroraveil'] = 5
        d_both = queries.damage(me, foe, Moves['tackle'], g.env, False)
        self.assertAlmostEqual(d_both.other, 0.5)
        # Light Screen + Aurora Veil together on Special move: still 0.5x (NOT 0.25x!)
        g.env.side_condition[1]['lightscreen'] = 5
        d_spec = queries.damage(me, foe, Moves['flamethrower'], g.env, False)
        self.assertAlmostEqual(d_spec.other, 0.5)


if __name__ == '__main__':
    unittest.main()
