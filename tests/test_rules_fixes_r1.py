"""Stage 5 rule fixes, group R1 (the typo entries and the one-line rules), fixed.

Pending issues 60 (Snow Cloak), 65 (Coba Berry), 125 (Spiky Shield), 179 (Morning Sun), 187 (three move
names the data does not have) and 188 (species names with a period, an apostrophe, a colon or an accent).
Each test reproduces the entry's scenario and holds the rule the fix restores.  Written before the fix: on
the old code every one of them fails.  docs/plans/STAGE5_RULES.md section 4, group R1.

Issue 41 (Baton Pass, Parting Shot, Healing Wish, Lunar Dance) is not in this group's PR: it needs new
rules (what Baton Pass hands over, Parting Shot's drops and switch, Healing Wish/Lunar Dance slot timing),
not a corrected name.
"""
import unittest

from tests.test_engine_mold_breaker import _Pinned, _battle, _block, _lost, _mon, _pivot, _team, _turn


class SnowCloakRaisesEvasionInHail(unittest.TestCase):
    """Issue 60: the handler compared the ability with ``'Snow Clock'``."""

    def test_a_hundred_percent_move_misses_snow_cloak_in_hail(self):
        # Glaceon is Ice-type so hail deals no end-of-turn chip and any HP loss is purely from Power Gem
        g = _battle(_mon('Glaceon', None, 'Snow Cloak', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                    _mon('Mew', None, 'Synchronize', ['Power Gem', 'Splash', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        g.env.weather = g.env.real_weather = 'hail'
        g.env.weather_turn = 5
        me.calc_stat(g.env)
        self.assertEqual(me.Eva, 1.25)
        with _Pinned(0.9):                                 # effective accuracy is 1/1.25 = 0.8: 0.9 misses
            _turn(g, 'Splash', 'Power Gem')
        self.assertEqual(_lost(g, 0), 0)

        plain = _battle(_mon('Glaceon', None, 'Ice Body', ['Splash', 'Tackle', 'Bubble', 'Growl']),
                        _mon('Mew', None, 'Synchronize', ['Power Gem', 'Splash', 'Bubble', 'Growl']))
        plain.env.weather = plain.env.real_weather = 'hail'
        plain.env.weather_turn = 5
        other = _pivot(plain, 0)
        other.calc_stat(plain.env)
        self.assertEqual(other.Eva, 1.0)
        with _Pinned(0.9):
            _turn(plain, 'Splash', 'Power Gem')
        self.assertGreater(_lost(plain, 0), 0)

    def test_as_sand_veil_does_in_sandstorm(self):
        from engine.rules import field_query
        values = [100.0, 100.0, 100.0, 100.0, 100.0, 1.0, 1.0]
        field_query.hail_in_the_stats(None, 'Snow Cloak', values)
        self.assertEqual(values[field_query.EVA], 1.25)
        typo = [100.0, 100.0, 100.0, 100.0, 100.0, 1.0, 1.0]
        field_query.hail_in_the_stats(None, 'Snow Clock', typo)
        self.assertEqual(typo[field_query.EVA], 1.0)


class CobaBerryHalvesAFlyingHit(unittest.TestCase):
    """Issue 65: the berry was mapped to ``'Fighting'`` in the resist table."""

    def test_it_halves_a_super_effective_flying_hit_and_nothing_else(self):
        from engine import hooks
        halve_flying = hooks.ITEM_HOOKS['defensive_damage_item']['Coba Berry']
        self.assertEqual(halve_flying(1.0, 'Flying', 2.0), (0.5, True))
        self.assertIsNone(halve_flying(1.0, 'Fighting', 2.0))
        self.assertIsNone(halve_flying(1.0, 'Flying', 1.0))

    def test_a_flying_move_hits_a_coba_bearer_for_half_and_a_fighting_move_does_not(self):
        def lost_flying(item):
            g = _battle(_mon('Mew', None, 'Synchronize', ['Air Slash', 'Splash', 'Bubble', 'Growl']),
                        _mon('Tangrowth', item, 'Leaf Guard', ['Splash', 'Tackle', 'Bubble', 'Growl']))
            with _Pinned():
                _turn(g, 'Air Slash', 'Splash')
            return _lost(g, 1), _pivot(g, 1).item

        dmg_coba, item_after = lost_flying('Coba Berry')
        dmg_plain, _ = lost_flying(None)
        self.assertGreater(dmg_coba, 0)
        self.assertLess(dmg_coba, dmg_plain)
        self.assertIsNone(item_after)

        # Fighting must NOT trigger Coba Berry anymore
        g_fight = _battle(_mon('Mew', None, 'Synchronize', ['Aura Sphere', 'Splash', 'Bubble', 'Growl']),
                          _mon('Snorlax', 'Coba Berry', 'Immunity', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        with _Pinned():
            _turn(g_fight, 'Aura Sphere', 'Splash')
        self.assertEqual(_pivot(g_fight, 1).item, 'Coba Berry')


class SpikyShieldDecaysAndHurtsItsAttacker(unittest.TestCase):
    """Issue 125: three spellings of one move (``spikeshield``, ``Spike Shield``, ``spikyshield``)."""

    def test_the_first_use_blocks_and_hurts_a_contact_attacker(self):
        g = _battle(_mon('Magikarp', None, 'Swift Swim', ['Spiky Shield', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Machamp', None, 'Guts', ['Tackle', 'Splash', 'Bubble', 'Growl']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        with _Pinned(0.5):
            lines = _turn(g, 'Spiky Shield', 'Tackle')
        self.assertEqual(_lost(g, 0), 0)
        self.assertEqual(_lost(g, 1), foe.maxHP // 8)
        self.assertEqual(me.protect_turn, 1)
        self.assertTrue(any('protect' in line.lower() for line in lines))

    def test_used_twice_in_a_row_it_fails_the_second_time(self):
        g = _battle(_mon('Magikarp', None, 'Swift Swim', ['Spiky Shield', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Machamp', None, 'Guts', ['Tackle', 'Splash', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        with _Pinned(0.5):
            _turn(g, 'Spiky Shield', 'Splash')
            self.assertEqual(me.protect_turn, 1)
            lines = _turn(g, 'Spiky Shield', 'Tackle')     # 0.5 >= 1/3: second consecutive use fails
            self.assertEqual(me.protect_turn, 0)
            self.assertGreater(_lost(g, 0), 0)
            self.assertTrue(any('failed' in line.lower() for line in lines))


class MorningSunHeals(unittest.TestCase):
    """Issue 179: the weather-heal list said ``'Sunlight'``."""

    def test_it_heals_half_in_clear_weather_two_thirds_in_sun_and_a_quarter_in_other_weather(self):
        for weather, low, high in ((None, 0.49, 0.51), ('sunnyday', 0.65, 0.68), ('RainDance', 0.24, 0.26)):
            with self.subTest(weather=weather):
                g = _battle(_mon('Starmie', None, 'Natural Cure', ['Morning Sun', 'Splash', 'Tackle', 'Bubble']),
                            _team(_block('Magikarp', 'Leftovers', 'Swift Swim',
                                         ['Splash', 'Celebrate', 'Hold Hands', 'Swallow'])))
                me = _pivot(g, 0)
                if weather:
                    g.env.weather = g.env.real_weather = weather
                    g.env.weather_turn = 5
                start = me.maxHP // 4
                me.HP = start
                with _Pinned():
                    _turn(g, 'Morning Sun', 'Splash')
                healed = (me.HP - start) / me.maxHP
                self.assertGreaterEqual(healed, low)
                self.assertLessEqual(healed, high)


class TheThreeNamesTheDataHas(unittest.TestCase):
    """Issue 187: ``'Nature Gift'``, ``'Conversion2'`` and ``'Hidden Power [Fire]'`` matched no row of the data."""

    def test_natural_gift_fails_without_a_berry_and_deals_no_damage(self):
        g = _battle(_mon('Starmie', 'Leftovers', 'Natural Cure', ['Natural Gift', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Tangrowth', None, 'Leaf Guard', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        with _Pinned():
            lines = _turn(g, 'Natural Gift', 'Splash')
        self.assertEqual(_lost(g, 1), 0)
        self.assertEqual(me.item, 'Leftovers')
        self.assertTrue(any('failed' in line.lower() for line in lines))

    def test_natural_gift_takes_its_type_and_power_from_the_berry_and_uses_it_up(self):
        # Cheri Berry -> Fire, power 80 (super effective against pure Grass Tangrowth)
        g = _battle(_mon('Starmie', 'Cheri Berry', 'Natural Cure', ['Natural Gift', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Tangrowth', None, 'Leaf Guard', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        me = _pivot(g, 0)
        with _Pinned():
            lines = _turn(g, 'Natural Gift', 'Splash')
        first_hit = _lost(g, 1)
        self.assertGreater(first_hit, 40)
        self.assertIsNone(me.item)
        self.assertEqual(me.used_item, 'Cheri Berry')
        self.assertTrue(any('super effective' in line.lower() for line in lines))
        # Second use has no berry left: fails and deals no more damage
        with _Pinned():
            lines2 = _turn(g, 'Natural Gift', 'Splash')
        self.assertEqual(_lost(g, 1), first_hit)
        self.assertTrue(any('failed' in line.lower() for line in lines2))

        # Oran Berry -> Poison, power 80 (issue 187 reproduction: super effective against Fairy Clefable)
        g2 = _battle(_mon('Starmie', 'Oran Berry', 'Natural Cure', ['Natural Gift', 'Splash', 'Tackle', 'Bubble']),
                     _mon('Clefable', None, 'Unaware', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        with _Pinned():
            _turn(g2, 'Natural Gift', 'Splash')
        self.assertGreater(_lost(g2, 1), 40)
        self.assertIsNone(_pivot(g2, 0).item)

    def test_hidden_power_fire_thaws_a_frozen_target(self):
        g = _battle(_mon('Starmie', None, 'Natural Cure', ['Hidden Power Fire', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Tangrowth', None, 'Leaf Guard', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        foe = _pivot(g, 1)
        foe.status = 'frz'
        with _Pinned():
            _turn(g, 'Hidden Power Fire', 'Splash')
        self.assertIsNone(foe.status)

    def test_conversion_2_turns_the_user_into_a_type_that_resists_the_last_move(self):
        from lib.functions import get_attr_fac
        # Before the foe moves, Conversion 2 fails without changing type (Starmie moves before Shuckle)
        g_first = _battle(_mon('Starmie', None, 'Natural Cure', ['Conversion 2', 'Splash', 'Tackle', 'Bubble']),
                          _mon('Shuckle', None, 'Sturdy', ['Splash', 'Tackle', 'Bubble', 'Growl']))
        with _Pinned():
            lines_no_last = _turn(g_first, 'Conversion 2', 'Splash')
        self.assertEqual(_pivot(g_first, 0).attr, ['Water', 'Psychic'])
        self.assertTrue(any('failed' in line.lower() for line in lines_no_last))

        # After foe used Tackle (Normal), user becomes a type that resists/is immune to Normal (Steel/Rock/Ghost)
        g = _battle(_mon('Porygon2', None, 'Download', ['Conversion 2', 'Splash', 'Tackle', 'Bubble']),
                    _mon('Mew', None, 'Synchronize', ['Tackle', 'Splash', 'Bubble', 'Growl']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        with _Pinned():
            _turn(g, 'Conversion 2', 'Tackle')             # Mew moves first with Tackle, then Porygon2 converts
        self.assertEqual(foe.last_move, 'Tackle')
        self.assertEqual(len(me.attr), 1)
        self.assertNotEqual(me.attr[0], 'Normal')
        self.assertLess(get_attr_fac('Normal', me.attr[0]), 1)

        # If the user already holds every type resisting the foe's last move (Steel/Fairy vs Dragon), it fails
        g_full = _battle(_mon('Magearna', None, 'Soul-Heart', ['Conversion 2', 'Splash', 'Tackle', 'Bubble']),
                         _mon('Mew', None, 'Synchronize', ['Dragon Pulse', 'Splash', 'Bubble', 'Growl']))
        with _Pinned():
            lines_full = _turn(g_full, 'Conversion 2', 'Dragon Pulse')   # Mew moves first with Dragon Pulse
        self.assertEqual(_pivot(g_full, 0).attr, ['Steel', 'Fairy'])
        self.assertTrue(any('failed' in line.lower() for line in lines_full))


class SpeciesNamesWithSignsBuild(unittest.TestCase):
    """Issue 188: the team reader and the dex key kept letters, spaces and hyphens only."""

    # All 13 pokedex entries named in pending issue 188 (including ASCII/curly apostrophe & NFC/NFD Flabebe)
    THE_THIRTEEN = (
        ('Mr. Mime', 'Filter', True),
        ("Farfetch'd", 'Keen Eye', True),
        ('Farfetch’d', 'Keen Eye', True),
        ('Mr. Mime-Galar', 'Screen Cleaner', True),
        ("Farfetch'd-Galar", 'Steadfast', True),
        ('Farfetch’d-Galar', 'Steadfast', True),
        ('Mime Jr.', 'Filter', True),
        ('Flabébé', 'Flower Veil', True),                  # NFC
        ('Flabébé', 'Flower Veil', True),      # NFD (as data/pokedex.py spells it)
        ('Zygarde-10%', 'Aura Break', True),
        ("Oricorio-Pa'u", 'Dancer', True),
        ('Type: Null', 'Battle Armor', True),
        ("Sirfetch'd", 'Steadfast', True),
        ('Mr. Rime', 'Screen Cleaner', True),
        ('MissingNo.', 'Pressure', False),                 # abilities {'0': ''} in pokedex
        ('Pokestar UFO-ex', 'Levitate', True),
        ('Pokestar UFO-2', 'Levitate', True),
    )

    def test_each_one_is_built_from_a_team_sheet_and_legality_checks_its_abilities(self):
        from lib.read_team import legality_errors, parse_team_sheet
        for name, ability, check_legal in self.THE_THIRTEEN:
            with self.subTest(species=name):
                sheet = _team(_block(name, 'Leftovers', ability, ['Splash', 'Tackle', 'Bubble', 'Growl']))
                pkms = parse_team_sheet(sheet)
                self.assertEqual(pkms[0].name, name)
                if check_legal:
                    self.assertEqual(legality_errors(pkms), [])
        # Legality also catches an illegal ability on a punctuated species (proves _species_abilities resolves it)
        bad = parse_team_sheet(_team(_block('Mr. Mime', 'Leftovers', 'Intimidate',
                                            ['Splash', 'Tackle', 'Bubble', 'Growl'])))
        self.assertTrue(any('Mr. Mime' in msg and 'Intimidate' in msg for msg in legality_errors(bad)))

    def test_the_dex_key_follows_the_dex_for_every_species(self):
        from lib.functions import dex_key
        from data.pokedex import pokedex
        wrong = [(key, row['name']) for key, row in pokedex.items() if dex_key(row['name']) != key]
        self.assertEqual(wrong, [])


if __name__ == '__main__':
    unittest.main()
