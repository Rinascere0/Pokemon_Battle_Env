"""Failing-first regression tests for Stage 5 rule fixes R2 (pending issues 47, 48, 49, 50).

Covers all four Gen 7 constant fixes wired through ``data/rules/gen7.py`` plus AI calibration:
  - #47: Terrain power multiplier 1.5x (Electric/Grassy/Psychic) & Grassy Terrain halving only
    Earthquake, Bulldoze, and Magnitude against grounded targets.
  - #48: Base critical hit rate 1/24 (stages 1/24, 1/8, 1/2, 1) & confusion self-hit rate 1/3
    (plus SmartAI ``act_prob`` calibrated to 2/3).
  - #49: Accuracy and evasion stage multipliers use thirds ((3 + lv) / 3 vs 3 / (3 - lv)) across
    ``engine/queries.py`` and ``lib/views.py``.
  - #50: Damage random roll uses discrete 16-step ``85..100 / 100`` (plus SmartAI
    ``FixedRandom(1.0)`` returning max roll 100/100 for ``Evaluator.damage``).
"""
import contextlib
import io
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.smart_ai import evaluate as smart_eval                               # noqa: E402
from ai.smart_ai.sim import FixedRandom                                      # noqa: E402
from data.moves import Moves                                                 # noqa: E402
from data.rules import gen7                                                  # noqa: E402
from engine import queries                                                   # noqa: E402
from lib import views                                                        # noqa: E402
from lib.functions import calc_stat_lv, get_ct                               # noqa: E402
from main.utils import Utils                                                 # noqa: E402
from tests.test_engine_mold_breaker import (                                 # noqa: E402
    _Pinned, _battle, _block, _mon, _pivot, _team, _turn,
)


def _quiet_battle(sheet_a, sheet_b):
    with contextlib.redirect_stdout(io.StringIO()):
        return _battle(sheet_a, sheet_b)


class TerrainConstantsTests(unittest.TestCase):
    """Pending issue 47: Gen 7 terrain multiplier (1.5x) and Grassy Terrain halving."""

    def test_electric_grassy_psychic_terrain_boost_is_1_5_for_grounded_user(self):
        for terrain, move_key in (
            ('electricterrain', 'shockwave'),
            ('grassyterrain', 'magicalleaf'),
            ('psychicterrain', 'confusion'),
        ):
            g = _quiet_battle(
                _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
                _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
            )
            g.env.terrain, g.env.terrain_turn = terrain, 5
            me, foe = _pivot(g, 0), _pivot(g, 1)
            asked = queries.damage(me, foe, Moves[move_key], g.env, False)
            self.assertEqual(asked.other, 1.5, (terrain, move_key))
            # Ungrounded user gets no boost
            me.ability = me.current_ability = 'Levitate'
            asked_air = queries.damage(me, foe, Moves[move_key], g.env, False)
            self.assertEqual(asked_air.other, 1.0, (terrain, move_key, 'air'))

    def test_grassy_terrain_halves_only_earthquake_bulldoze_magnitude(self):
        g = _quiet_battle(
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        g.env.terrain, g.env.terrain_turn = 'grassyterrain', 5
        me, foe = _pivot(g, 0), _pivot(g, 1)
        for key in ('earthquake', 'bulldoze', 'magnitude'):
            asked = queries.damage(me, foe, Moves[key], g.env, False)
            self.assertEqual(asked.other, 0.5, key)
        for key in ('earthpower', 'mudshot', 'highhorsepower', 'drillrun'):
            asked = queries.damage(me, foe, Moves[key], g.env, False)
            self.assertEqual(asked.other, 1.0, key)

    def test_grassy_terrain_halving_checks_target_groundedness(self):
        # Flying/Levitate user using Earthquake on a grounded target is still halved (Gen 7 Showdown)
        g = _quiet_battle(
            _team(_block('Gyarados', 'Leftovers', 'Intimidate', ['Earthquake', 'Splash', 'Tackle', 'Bubble'])),
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        g.env.terrain, g.env.terrain_turn = 'grassyterrain', 5
        me, foe = _pivot(g, 0), _pivot(g, 1)
        self.assertEqual(queries.damage(me, foe, Moves['earthquake'], g.env, False).other, 0.5)
        # Grounded user hitting an ungrounded target (e.g. Mold Breaker bypassing Levitate) is NOT halved
        me2 = _pivot(g, 1)
        foe_air = _pivot(g, 0)
        self.assertEqual(queries.damage(me2, foe_air, Moves['earthquake'], g.env, False).other, 1.0)


class CritAndConfusionConstantsTests(unittest.TestCase):
    """Pending issue 48: Gen 7 base crit rate (1/24) and confusion self-hit rate (1/3)."""

    def test_base_crit_rate_is_one_in_twenty_four_and_stages_match_gen7(self):
        self.assertEqual(get_ct(0), 1 / 24)
        self.assertEqual([get_ct(lv) for lv in range(4)], list(gen7.CRIT_RATE))
        self.assertEqual(get_ct(5), 1)
        g = _quiet_battle(
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        self.assertEqual(queries.crit_chance(me, foe, Moves['tackle']), (1 / 24, 1.5))
        self.assertEqual(queries.crit_chance(me, foe, Moves['slash']), (1 / 8, 1.5))

    def test_confusion_self_hit_probability_is_one_third(self):
        # 0.32 is between old 0.30 and Gen 7 1/3 (0.3333...): must self-hit in Gen 7
        g = _quiet_battle(
            _mon('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
        )
        me = _pivot(g, 0)
        me.vstatus['confusion'] = 3
        hp_before = me.HP
        with _Pinned(0.32):
            lines = _turn(g, 'Splash', 'Splash')
        self.assertLess(me.HP, hp_before, lines)
        self.assertTrue(any('confusion' in ln.lower() for ln in lines), lines)

        # 0.34 is above 1/3: must act normally without self-hitting
        g2 = _quiet_battle(
            _mon('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
        )
        me2 = _pivot(g2, 0)
        me2.vstatus['confusion'] = 3
        hp_before2 = me2.HP
        with _Pinned(0.34):
            lines2 = _turn(g2, 'Splash', 'Splash')
        self.assertEqual(me2.HP, hp_before2, lines2)
        self.assertTrue(any('used Splash!' in ln for ln in lines2), lines2)

    def test_smart_ai_act_prob_matches_one_third_confusion_rate(self):
        g = _quiet_battle(
            _mon('Starmie', None, 'Natural Cure', ['Splash', 'Tackle', 'Bubble', 'Growl']),
            _mon('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
        )
        me = _pivot(g, 0)
        me.vstatus['confusion'] = 3
        self.assertAlmostEqual(smart_eval.act_prob(me), 2 / 3, places=12)


class AccuracyEvasionStageTests(unittest.TestCase):
    """Pending issue 49: accuracy and evasion stages use thirds (3+lv)/3, not halves."""

    def test_accuracy_and_evasion_stages_use_thirds_across_all_stages(self):
        g = _quiet_battle(
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        me = _pivot(g, 0)
        expected = {
            -6: 3 / 9, -5: 3 / 8, -4: 3 / 7, -3: 3 / 6, -2: 3 / 5, -1: 3 / 4,
            0: 1.0,
            1: 4 / 3, 2: 5 / 3, 3: 6 / 3, 4: 7 / 3, 5: 8 / 3, 6: 9 / 3,
        }
        for lv, want in expected.items():
            me.stat_lv['accuracy'] = lv
            me.stat_lv['evasion'] = lv
            me.stat_lv['atk'] = lv
            st = queries.stats(me, g.env)
            self.assertAlmostEqual(gen7.ACC_STAGE_MULT(lv), want, places=12, msg=('gen7', lv))
            self.assertAlmostEqual(st.acc, want, places=12, msg=('acc', lv))
            self.assertAlmostEqual(st.eva, want, places=12, msg=('eva', lv))
            # Battle stats still use halves
            self.assertEqual(st.atk, int(me.stats['atk'] * calc_stat_lv(lv)), ('atk', lv))

    def test_accuracy_query_and_views_use_thirds_formula(self):
        g = _quiet_battle(
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
            _team(_block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        # Hydro Pump: base accuracy 80
        move = Moves['hydropump']
        me.stat_lv['accuracy'] = 1
        me.calc_stat(g.env, foe)
        foe.calc_stat(g.env, me)
        self.assertAlmostEqual(queries.accuracy(me, foe, move, g.env, False), 0.8 * (4 / 3), places=12)

        me.stat_lv['accuracy'] = 0
        foe.stat_lv['evasion'] = 1
        me.calc_stat(g.env, foe)
        foe.calc_stat(g.env, me)
        self.assertAlmostEqual(queries.accuracy(me, foe, move, g.env, False), 0.8 / (4 / 3), places=12)

        # lib/views.py _own view must agree with engine/queries.py
        obs = g.get_state(0)
        me.stat_lv['accuracy'] = 2
        me.stat_lv['evasion'] = -1
        obs = g.get_state(0)
        seen = views._own(obs['my_team']['pkms'][0])
        self.assertAlmostEqual(seen.Acc, 5 / 3, places=12)
        self.assertAlmostEqual(seen.Eva, 3 / 4, places=12)


class DamageRollSixteenStepsTests(unittest.TestCase):
    """Pending issue 50: damage roll is discrete 16-step 85..100 / 100 (never continuous)."""

    def test_damage_rolls_are_strictly_the_sixteen_gen7_steps_including_100_percent(self):
        g = _quiet_battle(
            _mon('Garchomp', None, 'Sand Veil', ['Earthquake', 'Splash', 'Tackle', 'Bubble']),
            _mon('Magikarp', None, 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        move = Moves['earthquake']
        asked = queries.damage(me, foe, move, g.env, False)
        expected_set = {asked.roll(1, r / 100) for r in gen7.DAMAGE_ROLLS}
        self.assertEqual(len(expected_set), 16)                    # base damage is high enough that all 16 rolls differ
        max_roll = asked.roll(1, 1.0)
        self.assertIn(max_roll, expected_set)

        # Prevent crits while drawing 2,000 real damage rolls
        foe.ability = foe.current_ability = 'Shell Armor'
        g.env.rng = random.Random(20261213)
        utils = Utils(g.log)
        seen = set()
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(2000):
                seen.add(utils.calc_dmg(me, foe, move, g.env, g.players, False))
        # Every single draw must belong to the 16 discrete rolls, AND all 16 (including 100%) must appear
        self.assertEqual(seen, expected_set)
        self.assertIn(max_roll, seen)

    def test_smart_ai_fixed_random_pins_damage_roll_to_max_at_1_0(self):
        # Evaluator uses FixedRandom(1.0) to ask calc_dmg for d_hi (100% roll)
        self.assertEqual(FixedRandom(1.0).choice(gen7.DAMAGE_ROLLS), 100)
        self.assertEqual(FixedRandom(0.0).choice(gen7.DAMAGE_ROLLS), 85)
        self.assertEqual(FixedRandom(1.0).randint(85, 100), 100)
        self.assertEqual(FixedRandom(0.0).randint(85, 100), 85)


if __name__ == '__main__':
    unittest.main()
