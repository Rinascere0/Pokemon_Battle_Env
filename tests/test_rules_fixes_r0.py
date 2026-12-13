"""The nine crashes of pending issues 1, 3, 19, 20, 21, 22, 23, 26 and 174, fixed.

Each test reproduces the entry's scenario and holds the rule the fix restores.  Written before
the fix: on the old code every one of them fails (most raise the very exception the entry
records).  docs/plans/STAGE5_RULES.md section 4, group R0.
"""
import unittest

from tests.test_engine_mold_breaker import _Pinned, _battle, _mon, _pivot, _team, _turn, _block


def _sleeper_sheet():
    return _mon('Snorlax', 'None', 'Immunity', ['Rest', 'Splash', 'Tackle', 'Growl'])


class NightmareWorksOnASleepingFoe(unittest.TestCase):
    """Issue 1: Nightmare crashed on use (``pkm.status['slp']``), and its end-of-turn damage
    fired while the bearer was awake and double-billed while asleep."""

    def test_nightmare_applies_and_costs_a_quarter_while_asleep(self):
        g = _battle(_mon('Gengar', 'None', 'Levitate', ['Nightmare', 'Bubble', 'Growl', 'Splash']),
                    _sleeper_sheet())
        foe = _pivot(g, 1)
        with _Pinned():
            _turn(g, 'Bubble', 'Rest')            # hurt first: Rest fails at full HP
        self.assertEqual(foe.status, 'slp')
        with _Pinned():
            _turn(g, 'Nightmare', 'Splash')
        self.assertTrue(foe.vstatus['nightmare'])
        # a quarter of max HP across the round (plus Leftovers is not held here: item None)
        self.assertLess(foe.HP, foe.maxHP * 0.80)
        self.assertGreater(foe.HP, foe.maxHP * 0.70)

    def test_a_nightmare_on_an_awake_pokemon_ends_and_costs_nothing(self):
        g = _battle(_mon('Snorlax', 'None', 'Immunity', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                    _mon('Magikarp', 'None', 'Swift Swim', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        me.vstatus['nightmare'] = 2
        hp = me.HP
        with _Pinned():
            _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.vstatus['nightmare'], 0)
        self.assertEqual(me.HP, hp)


class ZeroTargetWeightDoesNotDivideByZero(unittest.TestCase):
    """Issue 3 (the R0 half): ``*-Gmax`` forms carry weight 0 in the dex; Heavy Slam divided by it.
    The data itself is left to the R7 fix."""

    def test_an_unknown_target_weight_weighs_as_much_as_the_user(self):
        from engine.rules.moves_query import weight_ratio_power

        class _W(object):
            def __init__(self, weight):
                self.weight = weight

        self.assertEqual(weight_ratio_power(_W(500.0), _W(0.0), None, None), 40)
        self.assertEqual(weight_ratio_power(_W(500.0), _W(100.0), None, None), 120)

    def test_heavy_slam_into_a_gmax_form_plays_the_round(self):
        g = _battle(_mon('Avalugg', 'Leftovers', 'Sturdy', ['Heavy Slam', 'Splash', 'Bubble', 'Growl']),
                    _team(_block_gmax()))
        with _Pinned():
            _turn(g, 'Heavy Slam', 'Splash')


class MoodyChangesTwoStatsAndSurvives(unittest.TestCase):
    """Issue 19: Moody's end-of-turn sample was called without ``k``."""

    def test_the_round_ends_with_one_stat_up_two_and_another_down_one(self):
        g = _battle(_mon('Mew', 'None', 'Moody', ['Tackle', 'Splash', 'Bubble', 'Growl']),
                    _mon('Magikarp', 'None', 'Swift Swim', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Tackle', 'Splash')
        values = list(me.stat_lv.values())
        self.assertIn(2, values)
        self.assertIn(-1, values)


class DownloadComparesDefenseWithSpecialDefense(unittest.TestCase):
    """Issue 20: Download read ``target.SpD``; the cached attribute is ``Sdef``."""

    def test_the_lead_gets_the_attack_rise_against_a_special_wall(self):
        # Blissey: Def 10 far below Sdef 135 -> Download raises Attack
        g = _battle(_mon('Mew', 'None', 'Download', ['Tackle', 'Splash', 'Bubble', 'Growl']),
                    _mon('Blissey', 'None', 'Healer', ['Soft-Boiled', 'Splash', 'Seismic Toss', 'Growl']))
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Tackle', 'Splash')
        self.assertEqual(me.stat_lv['atk'], 1)
        self.assertEqual(me.stat_lv['spa'], 0)


class ToxicBoostReadsTheStatus(unittest.TestCase):
    """Issue 21: Toxic Boost read ``user.poison or user.toxic``."""

    def test_poisoned_or_badly_poisoned_physical_moves_get_the_half_again(self):
        from engine.rules.ability_query import toxic_boost
        from types import SimpleNamespace

        for status in ('psn', 'tox'):
            user = SimpleNamespace(status=status)
            self.assertEqual(toxic_boost(100.0, user, None, None, 'Physical', None, None), 150.0)
            self.assertEqual(toxic_boost(100.0, user, None, None, 'Special', None, None), 100.0)
        healthy = SimpleNamespace(status=None)
        self.assertEqual(toxic_boost(100.0, healthy, None, None, 'Physical', None, None), 100.0)
        burned = SimpleNamespace(status='brn')
        self.assertEqual(toxic_boost(100.0, burned, None, None, 'Physical', None, None), 100.0)

    def test_a_poisoned_toxic_boost_user_attacks_without_crashing(self):
        g = _battle(_mon('Mew', 'None', 'Toxic Boost', ['Tackle', 'Splash', 'Bubble', 'Growl']),
                    _mon('Magikarp', 'None', 'Swift Swim', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        me.status = 'psn'
        with _Pinned():
            _turn(g, 'Tackle', 'Splash')


class NormalizeConvertsTheTypeAndMultipliesThePower(unittest.TestCase):
    """Issue 22: Normalize multiplied the type string by 1.2 instead of the power."""

    def test_every_move_becomes_normal_at_one_and_a_fifth_power(self):
        from engine.rules.ability_move import normalize

        self.assertEqual(normalize('Dark', 50, {'flags': {}}), ('Normal', 60.0))
        self.assertEqual(normalize('Normal', 50, {'flags': {}}), ('Normal', 60.0))

    def test_a_normalize_user_attacks_without_crashing(self):
        g = _battle(_mon('Mew', 'None', 'Normalize', ['Tackle', 'Splash', 'Bubble', 'Growl']),
                    _mon('Magikarp', 'None', 'Swift Swim', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        with _Pinned():
            _turn(g, 'Tackle', 'Splash')


class HarvestRestoresTheBerry(unittest.TestCase):
    """Issue 23: Harvest tested ``'Berry' in pkm.use_item`` -- a method, not the used item."""

    def test_the_berry_eaten_under_the_sun_comes_back_at_the_end_of_the_turn(self):
        g = _battle(_mon('Exeggutor', 'Sitrus Berry', 'Harvest',
                         ['Sunny Day', 'Splash', 'Bubble', 'Growl'], evs='252 HP'),
                    _mon('Machamp', 'Expert Belt', 'Guts', ['Close Combat', 'Splash', 'Growl', 'Bubble']))
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Splash', 'Splash')
        me.HP = me.maxHP * 2 // 3             # above half: the berry stays held
        with _Pinned():
            _turn(g, 'Splash', 'Close Combat')  # the hit takes it below half: eaten
        self.assertIsNotNone(me.used_item)
        self.assertIsNone(me.item)
        with _Pinned():
            _turn(g, 'Sunny Day', 'Splash')
        self.assertEqual(me.item, 'Sitrus Berry')
        self.assertIsNone(me.used_item)


class IllusionBreaksOnDirectHitsOnly(unittest.TestCase):
    """Issue 26: Illusion broke on indirect damage too (poison, weather, recoil)."""

    @staticmethod
    def _game(foe_moves):
        lead = _block('Snorlax', 'Leftovers', 'Illusion', ['Splash', 'Tackle', 'Bubble', 'Growl'])
        mate = _block('Magikarp', 'None', 'Swift Swim', ['Splash', 'Celebrate', 'Hold Hands', 'Swallow'])
        illusion_team = '\n\n'.join([lead] + [mate] * 5)   # the disguise takes the last teammate's name
        foe = _mon('Gengar', 'None', 'Levitate', foe_moves)
        g = _battle(illusion_team, foe)
        return g, _pivot(g, 0)

    def test_indirect_damage_keeps_the_disguise(self):
        g, me = self._game(['Toxic', 'Splash', 'Bubble', 'Growl'])
        self.assertEqual(me.name, 'Magikarp')
        with _Pinned():
            _turn(g, 'Splash', 'Toxic')
        with _Pinned():
            _turn(g, 'Splash', 'Splash')          # the poison tick at the end of the round
        self.assertEqual(me.status, 'tox')
        self.assertEqual(me.name, 'Magikarp')

    def test_a_direct_hit_breaks_it_as_before(self):
        g, me = self._game(['Bubble', 'Splash', 'Toxic', 'Growl'])
        self.assertEqual(me.name, 'Magikarp')
        with _Pinned():
            _turn(g, 'Splash', 'Bubble')
        self.assertEqual(me.name, 'Snorlax')


class SpeedBoostFiresBehindASubstitute(unittest.TestCase):
    """Issue 174: Speed Boost passed its own name where ``boost`` wants the causing Pokemon."""

    def test_the_round_ends_with_the_speed_rise_and_no_crash(self):
        g = _battle(_mon('Ninjask', 'None', 'Speed Boost', ['Substitute', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Magikarp', 'None', 'Swift Swim', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.stat_lv['spe'], 1)
        with _Pinned():
            _turn(g, 'Substitute', 'Splash')
        self.assertGreater(me.vstatus['substitute'], 0)   # the substitute stands
        self.assertEqual(me.stat_lv['spe'], 2)


def _block_gmax():
    """Venusaur-Gmax, parseable by the team reader (the dex gives its weight as 0: issue 3)."""
    from tests.test_engine_mold_breaker import _block
    return _block('Venusaur-Gmax', 'None', 'Chlorophyll', ['Tackle', 'Splash', 'Growl', 'Bubble'])


if __name__ == '__main__':
    unittest.main()
