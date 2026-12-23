"""The field states as the engine keeps them (stage 5 of the refactor, batch 5b): the weather, the terrain, the
pseudo-weathers, the side conditions and the slot conditions -- how each is set, how long it lasts, how it ends.

Run from the repository root::

    python -m unittest tests.test_rules_field -v

These are the characteristic tests the plan asks for before the rules of the field are moved (docs/plans/STAGE5_RULES.md,
section 5b): for every field state -- set, run out, replaced, on the right side and on the wrong side -- the state
left in the field and what the log is told.  They were written and passed on master ``52cf2af``, before
``engine/rules/field.py`` existed and before ``Env`` read it.  What they say is what the engine does today, right or
wrong: six side conditions are announced and never read (pending issue 42), Aurora Veil can be laid over a wall
(189).  The tables of batch 5b and the handlers after them are held against them.
"""
import ast
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import engine.rules.field as field                                             # noqa: E402
from engine.utils import Utils                                                 # noqa: E402
import tools.rule_names as rule_names                                          # noqa: E402
from data.moves import Moves                                                   # noqa: E402
from tests.fixtures import _Pinned, _battle, _block, _pivot, _team    # noqa: E402
from tests.fixtures import quiet                                               # noqa: E402

MOVES = ['Splash', 'Tackle', 'Flail', 'Bubble']          # none of them touches the field
WEATHER = (('sunnyday', 'Heat Rock'), ('RainDance', 'Damp Rock'), ('Sandstorm', 'Smooth Rock'), ('hail', 'Icy Rock'))
TERRAIN = ('electricterrain', 'grassyterrain', 'mistyterrain', 'psychicterrain')
PSEUDO = ('fairylock', 'gravity', 'iondeluge', 'magicroom', 'mudsport', 'trickroom', 'watersport', 'wonderroom')
ROOMS = ('magicroom', 'trickroom', 'wonderroom')         # setting one again switches it off
ONE_ROUND = ('iondeluge',)                              # pseudo-weathers that last one round
TWO_ROUNDS = ('fairylock',)                             # pseudo-weathers that last two rounds (pending issue 199)
# every move that sets a side condition, by the key it is stored under, and what today's code makes of them
SIDE = tuple(sorted((row['sideCondition'], row['name']) for row in Moves.values() if 'sideCondition' in row))
WALLS = ('lightscreen', 'reflect', 'auroraveil')        # Light Clay makes these three last longer
HAZARDS = ('stealthrock', 'toxicspikes', 'spikes', 'stickyweb')      # never counted down; what Rapid Spin clears
WALL_GROUP = ('reflect', 'lightscreen', 'auroraveil', 'safeguard', 'mist')      # what Defog clears
LAYERS = {'spikes': 3, 'toxicspikes': 2}                 # how many may be laid; one of every other
UNREAD = ()                                             # every field state is read by at least one rule (R6-b)
VEILLESS = tuple(key for key, _ in SIDE if key != 'auroraveil')      # every side condition but Aurora Veil


def _duration(key):
    """What ``Env.add_sidecond`` makes of the move row of the side condition ``key`` today: its condition's
    duration, or one round when the row has none (the hazards: a layer)."""
    cond = Moves[key].get('condition')
    return cond['duration'] if cond else 1


class _Told(object):
    """A log that keeps what it is told: ``(the seat of the one it is told of, the event, what it carries)``."""
    keeps_events = True

    def __init__(self):
        self.events = []

    def add(self, actor=None, event=None, target=None, val=0, type=0):
        seat = None if actor is None else actor.pid if hasattr(actor, 'pid') else actor.player.pid
        self.events.append((seat, event, val))


def _field(item='Leftovers', bench=None):
    """The field of a battle at rest (round 1 open, nothing set), its two seats (seat 0 first), the two leads and
    a log that keeps what it is told.  ``bench``: the Pokemon behind the lead of seat 0 (Magikarp by default)."""
    with contextlib.redirect_stdout(io.StringIO()):
        g = _battle(_team(_block('Magikarp', item, 'Swift Swim', MOVES), *([bench] if bench else [])),
                    _team(_block('Magikarp', item, 'Swift Swim', MOVES)))
    return g.env, list(g.players), [_pivot(g, 0), _pivot(g, 1)], _Told()


class _TheField(unittest.TestCase):
    """A battle's field at rest, with its seats, its leads and a log that keeps what it is told."""

    def setUp(self):
        self.env, self.players, self.leads, self.log = _field()

    def told(self):
        """What the log was told since it was last asked."""
        told, self.log.events = self.log.events, []
        return told

    def set_side(self, key, pid=1, cond='its move row', item=None):
        """``Env.add_sidecond`` as a move sets it (its own row by default); the lead may be given another item first."""
        pkm = self.leads[pid]
        if item is not None:
            pkm.item = item
        return self.env.add_sidecond(key, pkm, Moves[key]['condition'] if cond == 'its move row' else cond, self.log,
                                     self.players)


class TheWeather(_TheField):
    """Four weathers; one is in force at a time; each lasts five rounds, eight with its rock."""

    def test_setting_it_tells_of_it_and_gives_it_five_rounds(self):
        for weather, _ in WEATHER:
            self.setUp()
            self.assertTrue(self.env.set_weather(weather, None, self.log), weather)
            self.assertEqual((self.env.weather, self.env.real_weather, self.env.weather_turn), (weather, weather, 5),
                             weather)
            self.assertEqual(self.told(), [(None, weather, 0)], weather)

    def test_its_own_rock_makes_it_last_eight_rounds_and_nothing_else_does(self):
        for weather, rock in WEATHER:
            for item, rounds in ((rock, 8), ('Leftovers', 5), (None, 5)):
                self.setUp()
                self.env.set_weather(weather, item, self.log)
                self.assertEqual(self.env.weather_turn, rounds, (weather, item))
            for _, other_rock in WEATHER:
                if other_rock != rock:
                    self.setUp()
                    self.env.set_weather(weather, other_rock, self.log)
                    self.assertEqual(self.env.weather_turn, 5, (weather, other_rock))

    def test_the_same_weather_again_changes_nothing(self):
        for weather, rock in WEATHER:
            self.setUp()
            self.env.set_weather(weather, None, self.log)
            self.env.step(self.players, self.log)
            self.env.step(self.players, self.log)
            self.told()
            self.assertFalse(self.env.set_weather(weather, rock, self.log), weather)
            self.assertEqual((self.env.weather, self.env.weather_turn, self.told()), (weather, 3, []), weather)

    def test_another_weather_replaces_it_without_a_word_for_the_old_one(self):
        for weather, _ in WEATHER:
            for other, _ in WEATHER:
                if other == weather:
                    continue
                self.setUp()
                self.env.set_weather(weather, 'Damp Rock', self.log)
                self.env.step(self.players, self.log)
                self.told()
                self.assertTrue(self.env.set_weather(other, None, self.log), (weather, other))
                self.assertEqual((self.env.weather, self.env.real_weather, self.env.weather_turn),
                                 (other, other, 5), (weather, other))
                self.assertEqual(self.told(), [(None, other, 0)], (weather, other))

    def test_it_is_counted_down_at_the_end_of_each_round_told_so_and_told_over_when_it_ends(self):
        for weather, rock in WEATHER:
            for item, rounds in ((None, 5), (rock, 8)):
                self.setUp()
                self.env.set_weather(weather, item, self.log)
                self.told()
                for left in range(rounds - 1, 0, -1):
                    self.env.step(self.players, self.log)
                    self.assertEqual((self.env.weather_turn, self.told()), (left, [(None, '=' + weather, 0)]),
                                     (weather, rounds, left))
                self.env.step(self.players, self.log)
                self.assertEqual((self.env.weather, self.env.real_weather, self.env.weather_turn), (None, None, 0),
                                 weather)
                self.assertEqual(self.told(), [(None, '-' + weather, 0)], weather)
                self.env.step(self.players, self.log)
                self.assertEqual(self.told(), [], weather)


class TheTerrain(_TheField):
    """Four terrains; one is in force at a time; each lasts five rounds, eight with a Terrain Extender."""

    def test_setting_it_tells_of_it_and_gives_it_five_rounds(self):
        for terrain in TERRAIN:
            self.setUp()
            self.assertTrue(self.env.set_terrain(terrain, None, self.log), terrain)
            self.assertEqual((self.env.terrain, self.env.terrain_turn), (terrain, 5), terrain)
            self.assertEqual(self.told(), [(None, terrain, 0)], terrain)

    def test_a_terrain_extender_makes_it_last_eight_rounds_and_nothing_else_does(self):
        for terrain in TERRAIN:
            for item, rounds in (('Terrain Extender', 8), ('Heat Rock', 5), (None, 5)):
                self.setUp()
                self.env.set_terrain(terrain, item, self.log)
                self.assertEqual(self.env.terrain_turn, rounds, (terrain, item))

    def test_the_same_terrain_again_changes_nothing_and_another_replaces_it(self):
        for terrain in TERRAIN:
            self.setUp()
            self.env.set_terrain(terrain, None, self.log)
            self.env.step(self.players, self.log)
            self.told()
            self.assertFalse(self.env.set_terrain(terrain, 'Terrain Extender', self.log), terrain)
            self.assertEqual((self.env.terrain, self.env.terrain_turn, self.told()), (terrain, 4, []), terrain)
            for other in TERRAIN:
                if other != terrain:
                    self.assertTrue(self.env.set_terrain(other, None, self.log), (terrain, other))
                    self.assertEqual((self.env.terrain, self.env.terrain_turn, self.told()),
                                     (other, 5, [(None, other, 0)]), (terrain, other))

    def test_it_is_counted_down_and_told_over_only_when_it_ends(self):
        for terrain in TERRAIN:
            for item, rounds in ((None, 5), ('Terrain Extender', 8)):
                self.setUp()
                self.env.set_terrain(terrain, item, self.log)
                self.told()
                for left in range(rounds - 1, 0, -1):
                    self.env.step(self.players, self.log)
                    self.assertEqual((self.env.terrain_turn, self.told()), (left, []), (terrain, rounds, left))
                self.env.step(self.players, self.log)
                self.assertEqual((self.env.terrain, self.env.terrain_turn), (None, 0), terrain)
                self.assertEqual(self.told(), [(None, '-' + terrain, 0)], terrain)


class ThePseudoWeathers(_TheField):
    """Eight pseudo-weathers; several are in force at once; each is counted down on its own."""

    def test_setting_it_tells_of_it(self):
        for pseudo in PSEUDO:
            self.setUp()
            self.assertIsNone(self.env.set_pseudo_weather(pseudo, self.log), pseudo)
            self.assertEqual(self.told(), [(None, pseudo, 0)], pseudo)

    def test_two_last_one_round_and_the_others_five(self):
        for pseudo in PSEUDO:
            self.setUp()
            self.env.set_pseudo_weather(pseudo, self.log)
            want = 1 if pseudo in ONE_ROUND else 2 if pseudo in TWO_ROUNDS else 5
            self.assertEqual(self.env.pseudo_weather[pseudo], want, pseudo)

    def test_setting_a_room_again_switches_it_off_and_setting_any_other_again_fails(self):
        for pseudo in PSEUDO:
            self.setUp()
            self.env.set_pseudo_weather(pseudo, self.log)
            for _ in range(self.env.pseudo_weather[pseudo] - 1):        # one round before it ends: still on
                self.env.step_pseudo_weather(self.log)
            left = self.env.pseudo_weather[pseudo]
            self.told()
            self.env.set_pseudo_weather(pseudo, self.log)
            if pseudo in ROOMS:
                self.assertEqual((self.env.pseudo_weather[pseudo], self.told()), (0, [(None, '-' + pseudo, 0)]), pseudo)
            else:
                self.assertEqual((self.env.pseudo_weather[pseudo], self.told()), (left, [(None, 'fail', 0)]), pseudo)

    def test_each_is_counted_down_on_its_own_and_told_over_when_it_ends(self):
        for pseudo in PSEUDO:
            self.setUp()
            other = 'gravity' if pseudo in ONE_ROUND + TWO_ROUNDS else 'mudsport' if pseudo == 'gravity' else 'gravity'
            self.env.set_pseudo_weather(pseudo, self.log)
            self.env.set_pseudo_weather(other, self.log)
            self.told()
            rounds = self.env.pseudo_weather[pseudo]
            for left in range(rounds - 1, 0, -1):
                self.env.step_pseudo_weather(self.log)
                self.assertEqual((self.env.pseudo_weather[pseudo], self.told()), (left, []), (pseudo, left))
            self.env.step_pseudo_weather(self.log)
            ending = [pseudo] if pseudo in ONE_ROUND + TWO_ROUNDS else sorted((pseudo, other), key=PSEUDO.index)
            self.assertEqual(self.env.pseudo_weather[pseudo], 0, pseudo)
            self.assertEqual(self.told(), [(None, '-' + key, 0) for key in ending], pseudo)
            self.assertEqual(self.env.pseudo_weather[other], 5 - rounds, (pseudo, other))

    def test_what_ends_in_one_round_is_told_in_the_order_of_the_field(self):
        for pseudo in PSEUDO:
            self.env.set_pseudo_weather(pseudo, self.log)
        self.told()
        self.env.step_pseudo_weather(self.log)
        self.assertEqual(self.told(), [(None, '-' + pseudo, 0) for pseudo in ONE_ROUND])
        self.env.step_pseudo_weather(self.log)
        self.assertEqual(self.told(), [(None, '-' + pseudo, 0) for pseudo in TWO_ROUNDS])
        self.assertEqual(self.told(), [])
        for _ in range(3):
            self.env.step_pseudo_weather(self.log)
        self.assertEqual(self.told(), [(None, '-' + pseudo, 0) for pseudo in PSEUDO if pseudo not in ONE_ROUND + TWO_ROUNDS])
        self.assertEqual(self.env.pseudo_weather, {pseudo: 0 for pseudo in PSEUDO})


class WhatAStepTells(_TheField):
    """The end of a round counts down, in this order: the conditions of each side, the weather, the terrain, the
    pseudo-weathers."""

    @quiet
    def test_the_order_of_what_is_told_when_everything_ends_together(self):
        self.env.set_weather('sunnyday', None, self.log)
        self.env.set_terrain('grassyterrain', None, self.log)
        self.env.set_pseudo_weather('iondeluge', self.log)
        self.set_side('craftyshield', 0)
        self.set_side('quickguard', 1)
        self.told()
        self.env.step(self.players, self.log)
        self.assertEqual(self.told(), [(0, '-craftyshield', 0), (1, '-quickguard', 0), (None, '=sunnyday', 0),
                                       (None, '-iondeluge', 0)])
        for _ in range(3):                        # the weather is told of every round; the terrain only when it ends
            self.env.step(self.players, self.log)
            self.assertEqual(self.told(), [(None, '=sunnyday', 0)])
        self.env.step(self.players, self.log)
        self.assertEqual(self.told(), [(None, '-sunnyday', 0), (None, '-grassyterrain', 0)])
        self.assertEqual((self.env.weather, self.env.terrain, self.env.pseudo_weather['iondeluge']), (None, None, 0))


class TheSideConditions(_TheField):
    """Fifteen conditions of a side: what lasts is counted down, the hazards stay, layers are added up to a limit.
    Aurora Veil, which needs hail, has tests of its own."""

    def test_each_is_set_on_the_side_of_its_user_for_what_its_move_row_says(self):
        for key in VEILLESS:
            self.setUp()
            self.assertTrue(self.set_side(key), key)
            self.assertEqual(self.env.side_condition[1][key], _duration(key), key)
            self.assertEqual(self.env.side_condition[0][key], 0, key)
            self.assertEqual(self.told(), [(1, key, 0)], key)

    def test_layers_are_added_up_to_a_limit_and_then_it_fails_without_a_word(self):
        for key in VEILLESS:
            self.setUp()
            limit = LAYERS.get(key, 1)
            for layer in range(1, limit + 1):
                self.assertTrue(self.set_side(key, cond=None), key)
                self.assertEqual(self.env.side_condition[1][key], layer, key)
            self.told()
            self.assertFalse(self.set_side(key, cond=None), key)
            self.assertEqual((self.env.side_condition[1][key], self.told()), (limit, []), key)

    def test_what_lasts_is_counted_down_at_the_end_of_a_round_and_told_over_when_it_ends(self):
        for key in VEILLESS:
            if key in HAZARDS:
                continue
            self.setUp()
            self.set_side(key)
            self.told()
            for left in range(_duration(key) - 1, 0, -1):
                self.env.step(self.players, self.log)
                self.assertEqual((self.env.side_condition[1][key], self.told()), (left, []), (key, left))
            self.env.step(self.players, self.log)
            self.assertEqual((self.env.side_condition[1][key], self.told()), (0, [(1, '-' + key, 0)]), key)
            self.assertEqual(self.env.side_condition[0][key], 0, key)

    def test_the_hazards_stay_until_something_clears_them(self):
        for key in HAZARDS:
            self.setUp()
            self.set_side(key, cond=None)
            self.told()
            for _ in range(8):
                self.env.step(self.players, self.log)
            self.assertEqual((self.env.side_condition[1][key], self.told()), (1, []), key)

    def test_both_sides_are_kept_apart_and_told_in_the_order_of_the_seats(self):
        self.set_side('lightscreen', 0)
        self.set_side('lightscreen', 1)
        self.set_side('reflect', 1)
        self.told()
        self.assertEqual(self.env.side_condition[0], dict({key: 0 for key, _ in SIDE}, lightscreen=5))
        self.assertEqual(self.env.side_condition[1], dict({key: 0 for key, _ in SIDE}, lightscreen=5, reflect=5))
        for _ in range(4):
            self.env.step(self.players, self.log)
            self.assertEqual(self.told(), [])
        self.env.step(self.players, self.log)
        self.assertEqual(self.told(), [(0, '-lightscreen', 0), (1, '-lightscreen', 0), (1, '-reflect', 0)])

    def test_light_clay_makes_the_two_walls_last_eight_rounds_and_nothing_else(self):
        for key in VEILLESS:
            for item in ('Light Clay', 'Leftovers'):
                self.setUp()
                self.set_side(key, item=item)
                want = 8 if key in WALLS and item == 'Light Clay' else _duration(key)
                self.assertEqual(self.env.side_condition[1][key], want, (key, item))

    def test_a_wall_set_without_a_move_row_lasts_one_round_whatever_is_held(self):
        for key in ('lightscreen', 'reflect'):
            self.setUp()
            self.assertTrue(self.set_side(key, cond=None, item='Light Clay'), key)
            self.assertEqual(self.env.side_condition[1][key], 1, key)

    def test_aurora_veil_needs_hail_in_force(self):
        for weather, _ in WEATHER:
            self.setUp()
            self.env.set_weather(weather, None, self.log)
            self.told()
            self.assertEqual(self.set_side('auroraveil'), weather == 'hail', weather)
            self.assertEqual((self.env.side_condition[1]['auroraveil'], self.told()),
                             (5 if weather == 'hail' else 0, [(1, 'auroraveil', 0)] if weather == 'hail' else []), weather)
        self.setUp()
        self.assertFalse(self.set_side('auroraveil'))
        self.assertEqual((self.env.side_condition[1]['auroraveil'], self.told()), (0, []))
        # the hail is there and not in force (Air Lock): no veil
        self.env.set_weather('hail', None, self.log)
        self.env.set_air_lock(1)
        self.told()
        self.assertFalse(self.set_side('auroraveil'))
        self.assertEqual((self.env.side_condition[1]['auroraveil'], self.told()), (0, []))

    def test_aurora_veil_lasts_like_the_walls_and_is_counted_down_with_the_hail_told_after_it(self):
        for item, rounds in (('Leftovers', 5), ('Light Clay', 8)):
            self.setUp()
            self.env.set_weather('hail', 'Icy Rock', self.log)            # eight rounds: it outlasts the veil
            self.assertTrue(self.set_side('auroraveil', item=item), item)
            self.assertEqual(self.env.side_condition[1]['auroraveil'], rounds, item)
            self.assertFalse(self.set_side('auroraveil', item=item))      # one on a side
            self.told()
            for left in range(rounds - 1, 0, -1):
                self.env.step(self.players, self.log)
                self.assertEqual((self.env.side_condition[1]['auroraveil'], self.told()), (left, [(None, '=hail', 0)]),
                                 (item, left))
            self.env.step(self.players, self.log)
            # the hail is told after the condition of the side; it ends with a veil of eight rounds, not with one of five
            self.assertEqual(self.told(), [(1, '-auroraveil', 0), (None, ('=' if rounds == 5 else '-') + 'hail', 0)], item)

    def test_rapid_spin_and_defog_clear_their_groups_and_tell_each_one_they_clear(self):
        self.env.set_weather('hail', None, self.log)            # the veil can be laid only in hail
        for pid in (0, 1):
            for key, _ in SIDE:
                self.set_side(key, pid)
        self.told()
        self.env.clear_field(self.players[1], 'spike', self.log)
        self.assertEqual(self.told(), [(1, 'clear', 'Stealth Rock'), (1, 'clear', 'Toxic Spikes'),
                                       (1, 'clear', 'Spikes'), (1, 'clear', 'Sticky Web')])
        self.assertEqual([self.env.side_condition[1][key] for key in HAZARDS], [0, 0, 0, 0])
        self.assertEqual([self.env.side_condition[0][key] for key in HAZARDS], [1, 1, 1, 1])
        self.assertEqual([self.env.side_condition[1][key] for key in VEILLESS if key not in HAZARDS],
                         [_duration(key) for key in VEILLESS if key not in HAZARDS])
        self.env.clear_field(self.players[1], 'wall', self.log)
        self.assertEqual(self.told(), [(1, 'clear', 'Reflect'), (1, 'clear', 'Light Screen'),
                                       (1, 'clear', 'Aurora Veil'), (1, 'clear', 'Safeguard'), (1, 'clear', 'Mist')])
        self.assertEqual([self.env.side_condition[1][key] for key in WALL_GROUP], [0, 0, 0, 0, 0])
        self.assertEqual([self.env.side_condition[0][key] for key in WALL_GROUP], [5, 5, 5, 5, 5])
        self.env.clear_field(self.players[1], 'wall', self.log)
        self.env.clear_field(self.players[1], 'spike', self.log)
        self.assertEqual(self.told(), [])


class TheSlotConditions(_TheField):
    """What a side keeps for the one that comes in next: Wish waits two rounds; Healing Wish and Lunar Dance wait
    for the next Pokemon."""

    def test_wish_is_kept_two_rounds_for_half_of_what_its_user_has_and_heals_the_one_in_then(self):
        def end_of_turn():
            # The Wish is counted in the stream (order 4).  The two leads are as fast, and as fast the stream
            # draws a coin for who is judged first: it is pinned to seat 1 here, so the order told below is
            # always the same (left to the generator the test came out either way).
            with _Pinned(1.0):
                Utils(self.log).residuals(self.log, self.env, self.players, self.players)

        me = self.leads[1]
        self.assertTrue(self.env.add_slotcond('Wish', me))
        self.assertEqual(self.env.slot_condition[1]['Wish'], {'turn': 2, 'val': me.maxHP / 2})
        self.assertEqual(self.env.slot_condition[0]['Wish'], None)
        self.assertFalse(self.env.add_slotcond('Wish', me))               # once on a side
        self.assertTrue(self.env.add_slotcond('Wish', self.leads[0]))    # the other side has its own
        self.assertEqual(self.told(), [])
        me.HP -= 60
        hurt = me.HP
        end_of_turn()
        self.assertEqual(self.env.slot_condition[1]['Wish'], {'turn': 1, 'val': me.maxHP / 2})
        # the stream also mends the hurt seat with its Leftovers (order 5, behind the Wish's countdown)
        mend = min(me.maxHP - hurt, max(1, int(me.maxHP / 16)))
        after_mend = hurt + mend
        self.assertEqual(me.HP, after_mend)
        self.assertEqual(self.told(), [(1, 'leftovers', 0), (1, 'heal', round(100 * mend / me.maxHP, 1))])
        end_of_turn()
        healed = min(me.maxHP, after_mend + int(me.maxHP / 2))
        self.assertEqual((self.env.slot_condition[1]['Wish'], me.HP), (None, healed))
        # the other side's wish ends in the same round; the stream visits seat 1 first, so its wish lands first
        self.assertEqual(self.told(), [(1, '+wish', 0),
                                       (1, 'heal', round(100 * (healed - after_mend) / me.maxHP, 1)),
                                       (0, '+wish', 0)])
        end_of_turn()
        self.assertEqual(self.told(), [])

    def test_a_wish_heals_the_pokemon_in_when_it_ends_not_the_one_that_wished(self):
        self.env, self.players, self.leads, self.log = _field(bench=_block('Vaporeon', 'Leftovers', 'Water Absorb', MOVES))
        self.env.add_slotcond('Wish', self.leads[0])
        other = self.players[0].pkms[1]                # the next Pokemon of that side: it comes in for the lead
        self.assertNotEqual(other.maxHP, self.leads[0].maxHP)
        other.HP -= 1
        hurt = other.HP
        Utils(self.log).residuals(self.log, self.env, self.players, self.players)
        self.players[0].pivot = 1                      # between the rounds: the other Pokemon is in now
        Utils(self.log).residuals(self.log, self.env, self.players, self.players)
        self.assertEqual(other.HP, min(other.maxHP, hurt + int(self.leads[0].maxHP / 2)))      # the user's half
        self.assertEqual(self.told(), [(0, '+wish', 0), (0, 'heal', round(100 * (other.HP - hurt) / other.maxHP, 1))])
        self.assertEqual(self.env.slot_condition[0]['Wish'], None)

    def test_healing_wish_and_lunar_dance_wait_for_the_next_pokemon_and_are_not_counted(self):
        for key in ('healingwish', 'lunardance'):
            self.setUp()
            self.assertTrue(self.env.add_slotcond(key, self.leads[1]), key)
            self.assertEqual(self.env.slot_condition[1][key], 1, key)
            self.assertEqual(self.env.slot_condition[0][key], 0, key)
            self.assertFalse(self.env.add_slotcond(key, self.leads[1]), key)
            for _ in range(6):
                self.env.step(self.players, self.log)
            self.assertEqual((self.env.slot_condition[1][key], self.told()), (1, []), key)
        self.assertTrue(self.env.add_slotcond('healingwish', self.leads[1]))
        self.assertEqual((self.env.slot_condition[1]['healingwish'], self.env.slot_condition[1]['lunardance']), (1, 1))


class WhatTheFieldKeeps(_TheField):
    """The keys of the field, their order and what they start as: the copies and the observations keep that order."""

    @quiet
    def test_the_keys_and_their_order(self):
        env = self.env
        self.assertEqual(list(env.side_condition[0]), [key for key, _ in SIDE])
        self.assertEqual(list(env.slot_condition[0]), ['healingwish', 'Wish', 'lunardance', 'heal', 'future'])
        self.assertEqual(list(env.pseudo_weather), list(PSEUDO))
        self.assertEqual(env.slot_condition[0], {'healingwish': 0, 'Wish': None, 'lunardance': 0, 'heal': 0, 'future': None})
        self.assertEqual(env.side_condition[1], {key: 0 for key, _ in SIDE})
        self.assertEqual(env.pseudo_weather, {pseudo: 0 for pseudo in PSEUDO})
        self.assertIsNot(env.side_condition[0], env.side_condition[1])
        self.assertIsNot(env.slot_condition[0], env.slot_condition[1])
        self.assertEqual((env.weather, env.real_weather, env.weather_turn, env.terrain, env.terrain_turn, env.air_lock),
                         (None, None, 0, None, 0, False))


class TheDeclarationTables(unittest.TestCase):
    """``engine/rules/field.py`` (batch 5b) declares every state of the field: its key, the move that sets it, how
    long it lasts, who reads it.  ``Env`` keeps the field by these tables -- the classes above hold what it does --,
    so the tables are held against the data and against the code: what the move table says a move sets is a row, a
    row's name is the move table's, the readers a row names are there and read its key, and no state is called
    "read by nothing" that a rule reads."""

    @staticmethod
    def _functions(rel):
        """``{function: its node}`` of a file of the tree; a method as ``Class.function``."""
        with open(os.path.join(ROOT, rel), encoding='utf-8') as handle:
            tree = ast.parse(handle.read())
        found = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                found[node.name] = node
            elif isinstance(node, ast.ClassDef):
                found.update({node.name + '.' + sub.name: sub for sub in node.body if isinstance(sub, ast.FunctionDef)})
        return found

    def test_every_state_of_the_field_is_one_row_of_one_table(self):
        for kind, n in (('weather', 7), ('terrain', 4), ('pseudo', 8), ('side', 15), ('slot', 5)):
            self.assertEqual(list(field.TABLES[kind]), [row.key for row in field.TABLES[kind].values()], kind)
            self.assertEqual(len(field.TABLES[kind]), n, kind)
            for key in field.TABLES[kind]:
                self.assertEqual(field.kind_of(key), kind)
        keys = [key for table in field.TABLES.values() for key in table]
        self.assertEqual(len(keys), len(set(keys)))                      # no key in two tables
        self.assertEqual((len(keys), [key for key in keys if key.lower() not in Moves]),
                         (39, ['desolateland', 'primordialsea', 'deltastream', 'heal', 'future']))
        with self.assertRaises(KeyError):
            field.kind_of('sunny')

    def test_the_keys_are_what_the_moves_set_and_the_names_are_the_move_table_s(self):
        set_by = {kind: set() for kind in field.TABLES}
        for row in Moves.values():
            for what, kind in (('weather', 'weather'), ('terrain', 'terrain'), ('pseudoWeather', 'pseudo'),
                               ('sideCondition', 'side'), ('slotCondition', 'slot')):
                if what in row:
                    set_by[kind].add(row[what])
        for kind, table in field.TABLES.items():
            self.assertEqual(set_by[kind], set(table) - {'heal', 'future'} - field.PRIMAL_WEATHERS, kind)
            for key, state in table.items():
                self.assertEqual(state.name, Moves[key.lower()]['name'] if key.lower() in Moves else None, key)

    def test_the_order_of_the_rows_is_the_order_the_field_keeps_and_tells_them_in(self):
        self.assertEqual(list(field.SIDE_CONDITIONS), [key for key, _ in SIDE])
        self.assertEqual(list(field.PSEUDO_WEATHER), list(PSEUDO))
        self.assertEqual(list(field.SLOT_CONDITIONS), ['healingwish', 'Wish', 'lunardance', 'heal', 'future'])
        self.assertEqual(sorted(field.CLEARED), ['spike', 'wall'])
        self.assertEqual(sorted(key for group in field.CLEARED.values() for key in group), sorted(HAZARDS + WALL_GROUP))
        self.assertTrue(all(key in field.SIDE_CONDITIONS for group in field.CLEARED.values() for key in group))

    def test_what_a_row_says_of_how_long_it_lasts(self):
        # the numbers the classes above found ``Env`` making of the moves, as the rows hold them
        for weather, rock in WEATHER:
            self.assertEqual((field.WEATHER[weather].turns, field.WEATHER[weather].longer), (5, {rock: 8}), weather)
        for terrain in TERRAIN:
            self.assertEqual((field.TERRAIN[terrain].turns, field.TERRAIN[terrain].longer),
                             (5, {'Terrain Extender': 8}), terrain)
        for pseudo in PSEUDO:
            want = 1 if pseudo in ONE_ROUND else 2 if pseudo in TWO_ROUNDS else 5
            self.assertEqual(field.PSEUDO_WEATHER[pseudo].turns, want, pseudo)
            self.assertEqual(field.PSEUDO_WEATHER[pseudo].again, 'off' if pseudo in ROOMS else 'fail', pseudo)
        for key, state in field.SIDE_CONDITIONS.items():
            self.assertEqual((state.layers, state.needs, state.counted,
                              state.longer if key in WALLS else {}), (LAYERS.get(key, 1), 'hail' if key == 'auroraveil' else None,
                                                                      None if key in HAZARDS else 'Env.step',
                                                                      {'Light Clay': 8} if key in WALLS else {}), key)
            row = Moves[key].get('condition')
            for item in ('Light Clay', 'Leftovers', None):
                self.assertEqual(state.rounds_of(row, item), 8 if key in WALLS and item == 'Light Clay' else _duration(key),
                                 (key, item))
            self.assertEqual(state.rounds_of(None, 'Light Clay'), 1, key)        # a layer, without a move row
        # where each is counted down, as the classes above found ``Env`` doing it
        for table, where in ((field.WEATHER, 'Env.step'), (field.TERRAIN, 'Env.step'),
                             (field.PSEUDO_WEATHER, 'Env.step_pseudo_weather')):
            for key, state in table.items():
                self.assertEqual(state.counted, None if key in field.PRIMAL_WEATHERS else where, key)
        # the slot conditions: a Wish keeps its rounds and half of what its user has; the others are a mark
        me = type('Pokemon', (), {'maxHP': 301})()
        for key, state in field.SLOT_CONDITIONS.items():
            if key == 'Wish':
                expected = (2, 'Env.step', None, {'turn': 2, 'val': 150.5})
            elif key == 'future':
                expected = (3, 'Utils.step_future', None, 1)
            else:
                expected = (1, None, 0, 1)
            self.assertEqual((state.turns, state.counted, state.initial, state.kept(me)), expected, key)

    def test_the_readers_a_row_names_are_there_and_read_its_key(self):
        # every wrong entry is collected and they are reported together: a table of rows has more than one mistake
        # at a time, and a test that stops at the first costs one run per entry (tools/check_rows_5b.py of the round
        # of 5b prints them before a run)
        wrong = []
        for table in field.TABLES.values():
            for key, state in table.items():
                for reader in state.read_by:
                    rel, _, function = reader.partition(':')
                    functions = self._functions(rel)
                    if function not in functions:
                        wrong.append('%s names %s: no such function' % (key, reader))
                        continue
                    literals = {node.value for node in ast.walk(functions[function])
                                if isinstance(node, ast.Constant) and isinstance(node.value, str)}
                    if rel in ('engine/rules/field_query.py', 'engine/rules/field_settle.py'):
                        # a handler of the field reads its state by being registered for it (batch 5b): the key is
                        # the one it is registered with; handlers of other kinds (such as weather abilities in
                        # engine/rules/abilities.py) read the field state by its literal, checked in the branch below
                        registered = [decorator.args[1].value for decorator in functions[function].decorator_list
                                      if isinstance(decorator, ast.Call) and ast.unparse(decorator.func).endswith('field')
                                      and len(decorator.args) == 2 and isinstance(decorator.args[1], ast.Constant)]
                        if key not in registered:
                            wrong.append('%s names %s, which is not a handler registered for it' % (key, reader))
                    elif key not in literals:
                        wrong.append('%s names %s, which does not hold the key' % (key, reader))
        self.assertEqual(wrong, [])

    def test_a_state_no_row_names_a_reader_for_is_read_by_no_rule(self):
        # every read the inventory finds in the rule code (``Env`` keeps the field by the tables: not counted) is
        # named by the row of what it read
        classes = {'weather': field.WEATHER, 'terrain': field.TERRAIN, 'field': {}}
        for table in (field.PSEUDO_WEATHER, field.SIDE_CONDITIONS, field.SLOT_CONDITIONS):
            classes['field'].update(table)
        sites = rule_names.scan(ROOT, rule_names.files_of(ROOT), rule_names.tables_of_names(ROOT))
        for site in sites:
            if site['scope'] != 'rule' or site['class'] not in classes or site['file'] == 'engine/env.py':
                continue
            for key in site['names']:
                if key in classes[site['class']]:
                    self.assertIn('%s:%s' % (site['file'], site['function']), classes[site['class']][key].read_by,
                                  (key, site['file'], site['line']))
        unread = {key for table in (field.PSEUDO_WEATHER, field.SIDE_CONDITIONS, field.SLOT_CONDITIONS)
                  for key, state in table.items() if not state.read_by}
        self.assertEqual(sorted(unread), sorted(UNREAD))                 # the eight the engine announces and never reads
        self.assertTrue(all(state.read_by for state in list(field.WEATHER.values()) + list(field.TERRAIN.values())))
        # and the other way round: a read that became a handler is named by the row of its state (the inventory
        # cannot see it any more -- nothing compares the key --, so the registry says who reads)
        import engine.hooks as hooks
        for point, by_key in hooks.FIELD_HOOKS.items():
            for key, handler in by_key.items():
                reader = '%s:%s' % (handler.__module__.replace('.', '/') + '.py', handler.__name__)
                self.assertIn(reader, classes.get(field.kind_of(key), classes['field'])[key].read_by, (point, key))


if __name__ == '__main__':
    unittest.main()
