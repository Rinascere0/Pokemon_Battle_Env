"""Regression tests for Stage 5 Rule Fixes R4-b (pending issues #126 and #186).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r4b -v

Covers all 15 abilities added in R4-b:
- #126: Desolate Land, Primordial Sea, Delta Stream
- #186: Justified, Cursed Body, Early Bird, Queenly Majesty, Telepathy,
  Aura Break, Bad Dreams, Corrosion, Parental Bond, Surge Surfer,
  Symbiosis, Neutralizing Gas.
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
from engine import hooks, mon, queries                                      # noqa: E402
from engine.turn import TURN                                                # noqa: E402
from lib.const import ActionType                                            # noqa: E402
from lib.functions import calc_type_buff                                    # noqa: E402
from tests.test_engine_mold_breaker import _battle, _block, _pivot, _team   # noqa: E402
from tests.test_engine_turn import Steady, _battle as _flow_battle          # noqa: E402

WAIT = ['Splash', 'Tackle', 'Growl', 'Tail Whip']


def _act(kind, item):
    return {'type': kind, 'item': item}


def _move_act(slot=0):
    return _act(ActionType.Common, slot)


def _switch_act(slot=1):
    return _act(ActionType.Switch, slot)


def _make(team0, team1, rng_val=0.5):
    with contextlib.redirect_stdout(io.StringIO()):
        game = _battle(team0, team1)
    game.env.rng = Steady(rng_val)
    return game


def _flow(team0, team1, rng_val=0.5):
    with contextlib.redirect_stdout(io.StringIO()):
        env = _flow_battle(team0, team1)
        game = env.flow.game
        flow = env.flow
        flow.env.rng = Steady(rng_val)
        flow.submit({0: _switch_act(0), 1: _switch_act(0)}, flow.pending.id)
    return game, flow


def _run_turn(flow, a0, a1):
    with contextlib.redirect_stdout(io.StringIO()):
        if flow.pending is None and not flow.done:
            flow.next_round()
        assert flow.pending is not None and flow.pending.kind == TURN, flow.pending
        resolved = {}
        for pid, act in ((0, a0), (1, a1)):
            if act['type'] == ActionType.Common and isinstance(act['item'], int):
                resolved[pid] = {'type': ActionType.Common, 'item': flow.players[pid].get_pivot().move_infos[act['item']]}
            else:
                resolved[pid] = act
        flow.submit(resolved, flow.pending.id)


def _events(game):
    log = game.log
    if hasattr(log, 'log'):
        return [(e['event'], e['val']) for e in log.log]
    raw = [e for turn in log.turns for e in turn] + list(log.turn)
    return [(e[1], e[3]) for e in raw]


# ===================================================================== #126 Primal Weathers

class PrimalWeatherTests(unittest.TestCase):
    """Pending #126: Desolate Land, Primordial Sea, Delta Stream."""

    def test_desolate_land_sets_harsh_sun_blocks_water_boosts_fire_and_ends_on_switch(self):
        t0 = _team(
            _block('Groudon-Primal', 'Red Orb', 'Desolate Land', ['Flamethrower', 'Solar Beam', 'Splash', 'Tackle']),
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
        )
        t1 = _team(_block('Blissey', 'Leftovers', 'Natural Cure', ['Surf', 'Rain Dance', 'Will-O-Wisp', 'Splash']))
        game, flow = _flow(t0, t1)
        g0, b1 = _pivot(game, 0), _pivot(game, 1)

        # Permanent harsh sun set on entry
        self.assertEqual(game.env.weather, 'desolateland')
        self.assertEqual(game.env.real_weather, 'desolateland')
        self.assertEqual(game.env.weather_turn, 0)

        # Normal weather move (Rain Dance) fails under Desolate Land
        _run_turn(flow, _move_act(2), _move_act(1))
        self.assertEqual(game.env.weather, 'desolateland')
        self.assertEqual(game.env.weather_turn, 0)

        # Damaging Water move (Surf) evaporates and deals 0 damage
        hp_before = g0.HP
        _run_turn(flow, _move_act(2), _move_act(0))
        self.assertEqual(g0.HP, hp_before)
        self.assertIn(('evaporate', 0), _events(game))

        # Fire damage boosted 1.5x (same as Sunny Day) and Solar Beam fires in 1 turn
        b1.item = b1.base_item = None
        g0.calc_stat(game.env, b1)
        b1.calc_stat(game.env, g0)
        d_harsh = queries.damage(g0, b1, Moves['flamethrower'], game.env, False)
        self.assertAlmostEqual(d_harsh.other, 1.5, places=5)
        hp_b1 = b1.HP
        _run_turn(flow, _move_act(1), _move_act(3))
        self.assertLess(b1.HP, hp_b1, 'Solar Beam should fire immediately under Desolate Land')

        # Switching out Groudon-Primal ends Desolate Land immediately
        _run_turn(flow, _switch_act(1), _move_act(3))
        self.assertIsNone(game.env.weather)
        self.assertIsNone(game.env.real_weather)
        self.assertIn(('-desolateland', 0), _events(game))

    def test_new_r4b_events_translate_in_battle_log(self):
        game = _make(
            _team(_block('Groudon-Primal', 'Red Orb', 'Desolate Land', WAIT)),
            _team(_block('Blissey', 'Leftovers', 'Natural Cure', WAIT)),
        )
        p0, p1 = _pivot(game, 0), _pivot(game, 1)
        log = game.log
        for ev in ('desolateland', '-desolateland', 'primordialsea', '-primordialsea',
                   'deltastream', '-deltastream', 'evaporate', 'fizzle', '-neutralizinggas'):
            txt = log.translate({'actor': None, 'event': ev, 'target': None, 'val': 0, 'logType': 0})
            self.assertTrue(txt.strip(), f'empty translation for field event {ev}')
        txt_bd = log.translate({'actor': p1, 'event': '+baddreams', 'target': None, 'val': 0, 'logType': 0})
        self.assertIn('Bad Dreams', txt_bd)
        txt_sym = log.translate({'actor': p0, 'event': 'symbiosis', 'target': p1, 'val': 'Leftovers', 'logType': 0})
        self.assertIn('Leftovers', txt_sym)

    def test_primordial_sea_blocks_fire_boosts_water_and_replaces_desolate_land(self):
        t0 = _team(
            _block('Groudon-Primal', 'Red Orb', 'Desolate Land', ['Flamethrower', 'Splash', 'Tackle', 'Growl']),
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
        )
        t1 = _team(
            _block('Blissey', 'Leftovers', 'Natural Cure', ['Splash', 'Sunny Day', 'Thunder', 'Surf']),
            _block('Kyogre-Primal', 'Blue Orb', 'Primordial Sea', ['Surf', 'Thunder', 'Splash', 'Tackle']),
        )
        game, flow = _flow(t0, t1)
        self.assertEqual(game.env.weather, 'desolateland')

        # Primal Kyogre switches in: Primordial Sea replaces Desolate Land
        _run_turn(flow, _move_act(1), _switch_act(1))
        self.assertEqual(game.env.weather, 'primordialsea')
        self.assertEqual(game.env.weather_turn, 0)

        g0, k1 = _pivot(game, 0), _pivot(game, 1)
        # Fire move (Flamethrower) fizzles out
        hp_k1 = k1.HP
        _run_turn(flow, _move_act(0), _move_act(2))
        self.assertEqual(k1.HP, hp_k1)
        self.assertIn(('fizzle', 0), _events(game))

        # Water move boosted 1.5x and Thunder has 100 accuracy
        k1.calc_stat(game.env, g0)
        g0.calc_stat(game.env, k1)
        d_water = queries.damage(k1, g0, Moves['surf'], game.env, False)
        self.assertAlmostEqual(d_water.other, 1.5, places=5)
        self.assertAlmostEqual(queries.accuracy(k1, g0, Moves['thunder'], game.env, False), 1.0, places=5)

        # Normal weather ability (Drought) also fails under Primordial Sea
        self.assertFalse(game.env.set_weather('sunnyday', None, game.log))
        self.assertEqual(game.env.weather, 'primordialsea')

    def test_delta_stream_neutralizes_flying_weaknesses_and_clears_on_faint(self):
        t0 = _team(
            _block('Rayquaza-Mega', 'Leftovers', 'Delta Stream', ['Splash', 'Tackle', 'Growl', 'Tail Whip']),
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
        )
        t1 = _team(_block('Blissey', 'Leftovers', 'Natural Cure', ['Ice Beam', 'Rock Slide', 'Thunderbolt', 'Sunny Day']))
        game, flow = _flow(t0, t1)
        ray, b1 = _pivot(game, 0), _pivot(game, 1)

        self.assertEqual(game.env.weather, 'deltastream')
        self.assertEqual(game.env.weather_turn, 0)

        # Rayquaza-Mega is Dragon/Flying:
        # Ice Beam: Dragon 2x * Flying (2x -> 1x) = 2x (instead of 4x)
        # Rock Slide: Dragon 1x * Flying (2x -> 1x) = 1x (instead of 2x)
        # Thunderbolt: Dragon 0.5x * Flying (2x -> 1x) = 0.5x (instead of 1x)
        self.assertAlmostEqual(calc_type_buff(Moves['icebeam'], ray, game.env), 2.0)
        self.assertAlmostEqual(calc_type_buff(Moves['rockslide'], ray, game.env), 1.0)
        self.assertAlmostEqual(calc_type_buff(Moves['thunderbolt'], ray, game.env), 0.5)

        # Without Delta Stream (e.g. suppressed by Air Lock), Ice Beam is 4x again
        game.env.set_air_lock(1)
        self.assertAlmostEqual(calc_type_buff(Moves['icebeam'], ray, game.env), 4.0)
        game.env.set_air_lock(-1)
        self.assertAlmostEqual(calc_type_buff(Moves['icebeam'], ray, game.env), 2.0)

        # Fainting Rayquaza-Mega clears Delta Stream immediately
        with contextlib.redirect_stdout(io.StringIO()):
            mon.faint(game.log, ray, game.env, game.players)
        self.assertIsNone(game.env.weather)
        self.assertIsNone(game.env.real_weather)
        self.assertIn(('-deltastream', 0), _events(game))

    def test_primal_weather_stays_if_other_active_shares_same_ability(self):
        t0 = _team(
            _block('Groudon-Primal', 'Red Orb', 'Desolate Land', WAIT),
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
        )
        t1 = _team(_block('Groudon-Primal', 'Red Orb', 'Desolate Land', WAIT))
        game, flow = _flow(t0, t1)
        self.assertEqual(game.env.weather, 'desolateland')
        _run_turn(flow, _switch_act(1), _move_act(0))
        # Seat 1 still has Desolate Land active -> weather stays!
        self.assertEqual(game.env.weather, 'desolateland')


# ===================================================================== #186 12 Abilities

class TwelveNewAbilitiesTests(unittest.TestCase):
    """Pending #186: 12 previously unimplemented abilities."""

    def test_justified_raises_attack_on_dark_damage_not_status(self):
        t0 = _team(_block('Terrakion', 'Leftovers', 'Justified', WAIT))
        t1 = _team(_block('Tyranitar', 'Leftovers', 'Unnerve', ['Crunch', 'Taunt', 'Tackle', 'Splash']))
        game, flow = _flow(t0, t1, rng_val=0.99)
        terrakion = _pivot(game, 0)

        # Dark Status move (Taunt) must NOT trigger Justified
        _run_turn(flow, _move_act(0), _move_act(1))
        self.assertEqual(terrakion.stat_lv['atk'], 0)

        # Non-Dark damaging move (Tackle) must NOT trigger Justified
        _run_turn(flow, _move_act(0), _move_act(2))
        self.assertEqual(terrakion.stat_lv['atk'], 0)

        # Dark damaging move (Crunch) raises Attack by +1
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertEqual(terrakion.stat_lv['atk'], 1)

    def test_cursed_body_disables_attackers_damaging_move_even_on_ko(self):
        t0 = _team(_block('Gengar', 'Leftovers', 'Cursed Body', WAIT),
                   _block('Blissey', 'Leftovers', 'Natural Cure', WAIT))
        t1 = _team(_block('Tyranitar', 'Leftovers', 'Sand Stream', ['Crunch', 'Splash', 'Tackle', 'Growl']))
        # rng_val = 0.1 < 0.3 triggers Cursed Body
        game, flow = _flow(t0, t1, rng_val=0.1)
        gengar, ttar = _pivot(game, 0), _pivot(game, 1)
        gengar.HP = 1  # Ensure Crunch KOs Gengar

        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertFalse(gengar.alive)
        self.assertGreater(ttar.vstatus['disable'], 0)
        self.assertEqual(ttar.disable_move, 'Crunch')

    def test_early_bird_halves_sleep_duration(self):
        t0 = _team(_block('Kangaskhan', 'Leftovers', 'Early Bird', ['Tackle', 'Splash', 'Growl', 'Tail Whip']))
        t1 = _team(_block('Blissey', 'Leftovers', 'Natural Cure', WAIT))
        game, flow = _flow(t0, t1)
        kang, blissey = _pivot(game, 0), _pivot(game, 1)
        blissey.item = blissey.base_item = None

        # status_turn == 1 -> wakes immediately on Turn 1 and attacks
        kang.status = 'slp'
        kang.status_turn = 1
        hp_before = blissey.HP
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertIsNone(kang.status)
        self.assertLess(blissey.HP, hp_before, 'Early Bird with status_turn=1 should wake and hit on turn 1')

        # status_turn == 3 -> sleeps Turn 1 (3 -> 2 -> 1), wakes Turn 2 (1 -> 0 -> awake)
        kang.status = 'slp'
        kang.status_turn = 3
        hp_mid = blissey.HP
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertEqual(kang.status, 'slp')
        self.assertEqual(blissey.HP, hp_mid)
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertIsNone(kang.status)
        self.assertLess(blissey.HP, hp_mid, 'Early Bird with status_turn=3 should wake on turn 2')

    def test_queenly_majesty_blocks_priority_moves_and_mold_breaker_bypasses(self):
        t0 = _team(_block('Tsareena', 'Leftovers', 'Queenly Majesty', WAIT))
        t1 = _team(_block('Scizor', 'Leftovers', 'Technician', ['Bullet Punch', 'Tackle', 'Swords Dance', 'Splash']))
        game, flow = _flow(t0, t1)
        tsareena = _pivot(game, 0)
        hp0 = tsareena.HP

        # Priority move (Bullet Punch, priority +1) is blocked
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertEqual(tsareena.HP, hp0)

        # Normal priority move (Tackle, priority 0) hits normally
        _run_turn(flow, _move_act(0), _move_act(1))
        self.assertLess(tsareena.HP, hp0)

        # Prankster-boosted priority Status move (Thunder Wave, effective priority +1) is also blocked
        t2 = _team(_block('Tsareena', 'Leftovers', 'Queenly Majesty', WAIT))
        t3 = _team(_block('Sableye', 'Leftovers', 'Prankster', ['Thunder Wave', 'Splash', 'Tackle', 'Growl']))
        game2, flow2 = _flow(t2, t3)
        _run_turn(flow2, _move_act(0), _move_act(0))
        self.assertIsNone(_pivot(game2, 0).status)

        # Mold Breaker bypasses Queenly Majesty
        t4 = _team(_block('Tsareena', 'Leftovers', 'Queenly Majesty', WAIT))
        t5 = _team(_block('Excadrill', 'Leftovers', 'Mold Breaker', ['Quick Attack', 'Splash', 'Tackle', 'Growl']))
        game3, flow3 = _flow(t4, t5)
        ts3 = _pivot(game3, 0)
        hp3 = ts3.HP
        _run_turn(flow3, _move_act(0), _move_act(0))
        self.assertLess(ts3.HP, hp3, 'Mold Breaker should bypass Queenly Majesty')

    def test_telepathy_blocks_ally_damaging_move_only(self):
        t0 = _team(
            _block('Gardevoir', 'Leftovers', 'Telepathy', WAIT),
            _block('Garchomp', 'Leftovers', 'Rough Skin', ['Earthquake', 'Thunder Wave', 'Splash', 'Tackle']),
        )
        t1 = _team(_block('Garchomp', 'Leftovers', 'Rough Skin', ['Earthquake', 'Splash', 'Tackle', 'Growl']))
        game = _make(t0, t1)
        gard = _pivot(game, 0)
        ally = game.players[0].pkms[1]
        foe = _pivot(game, 1)

        # Ally damaging move -> turned away by Telepathy
        ta_ally = queries.turned_away(ally, gard, Moves['earthquake'], game.env)
        self.assertIsNotNone(ta_ally)
        self.assertEqual((ta_ally.why, ta_ally.ability), ('ability', 'Telepathy'))

        # Ally status move -> NOT blocked by Telepathy
        self.assertIsNone(queries.turned_away(ally, gard, Moves['thunderwave'], game.env))

        # Foe damaging move -> NOT blocked by Telepathy (singles foe hits normally)
        self.assertIsNone(queries.turned_away(foe, gard, Moves['earthquake'], game.env))

        # Self hit -> NOT blocked by Telepathy
        self.assertIsNone(queries.turned_away(gard, gard, Moves['ConfusionHit'], game.env))

    def test_aura_break_reverses_dark_and_fairy_aura(self):
        # Yveltal (Dark Aura) vs Zygarde (Aura Break) vs control Blissey (no Aura Break)
        g_ctrl = _make(
            _team(_block('Yveltal', 'Leftovers', 'Dark Aura', ['Dark Pulse', 'Splash', 'Tackle', 'Growl'])),
            _team(_block('Blissey', 'Leftovers', 'Natural Cure', WAIT)),
        )
        y_ctrl, b_ctrl = _pivot(g_ctrl, 0), _pivot(g_ctrl, 1)
        d_boosted = queries.damage(y_ctrl, b_ctrl, Moves['darkpulse'], g_ctrl.env, False)
        self.assertAlmostEqual(d_boosted.other, 1.3, places=5)

        g_ab = _make(
            _team(_block('Yveltal', 'Leftovers', 'Dark Aura', ['Dark Pulse', 'Splash', 'Tackle', 'Growl'])),
            _team(_block('Zygarde', 'Leftovers', 'Aura Break', WAIT)),
        )
        y_ab, z_ab = _pivot(g_ab, 0), _pivot(g_ab, 1)
        d_reversed = queries.damage(y_ab, z_ab, Moves['darkpulse'], g_ab.env, False)
        self.assertAlmostEqual(d_reversed.other, 0.75, places=5)

        # Without Dark Aura or Fairy Aura, Aura Break does not weaken Dark/Fairy moves
        g_plain = _make(
            _team(_block('Blissey', 'Leftovers', 'Natural Cure', ['Dark Pulse', 'Moonblast', 'Splash', 'Tackle'])),
            _team(_block('Zygarde', 'Leftovers', 'Aura Break', WAIT)),
        )
        b_p, z_p = _pivot(g_plain, 0), _pivot(g_plain, 1)
        self.assertAlmostEqual(queries.damage(b_p, z_p, Moves['darkpulse'], g_plain.env, False).other, 1.0, places=5)
        self.assertAlmostEqual(queries.damage(b_p, z_p, Moves['moonblast'], g_plain.env, False).other, 1.0, places=5)

    def test_bad_dreams_damages_sleeping_foe_at_end_of_turn_except_magic_guard(self):
        t0 = _team(_block('Darkrai', 'Leftovers', 'Bad Dreams', WAIT))
        t1 = _team(
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
            _block('Clefable', 'Leftovers', 'Magic Guard', WAIT),
        )
        game, flow = _flow(t0, t1)
        blissey = _pivot(game, 1)
        blissey.status = 'slp'
        blissey.status_turn = 3
        blissey.item = blissey.base_item = None  # no Leftovers heal noise
        hp_before = blissey.HP
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertEqual(hp_before - blissey.HP, int(blissey.maxHP / 8))

        # Magic Guard blocks Bad Dreams indirect damage
        clef = game.players[1].pkms[1]
        clef.status = 'slp'
        clef.status_turn = 3
        clef.item = clef.base_item = None
        _run_turn(flow, _move_act(0), _switch_act(1))
        self.assertEqual(clef.HP, clef.maxHP)

    def test_corrosion_poisons_steel_and_poison_types_but_respects_immunity_and_damage_chart(self):
        t0 = _team(_block('Salazzle', 'Leftovers', 'Corrosion', ['Toxic', 'Sludge Bomb', 'Splash', 'Tackle']))
        t1 = _team(
            _block('Ferrothorn', 'Leftovers', 'Iron Barbs', WAIT),
            _block('Toxapex', 'Leftovers', 'Regenerator', WAIT),
            _block('Snorlax', 'Leftovers', 'Immunity', WAIT),
        )
        game, flow = _flow(t0, t1, rng_val=0.1)
        ferro = _pivot(game, 1)

        # Corrosion lets Toxic badly poison Steel-type Ferrothorn
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertEqual(ferro.status, 'tox')

        # Corrosion does NOT let Poison damaging move (Sludge Bomb) hit Steel-type
        hp_ferro = ferro.HP
        _run_turn(flow, _move_act(1), _move_act(0))
        # Ferrothorn took only toxic chip, not Sludge Bomb (still turned away by type)
        self.assertIsNotNone(queries.turned_away(_pivot(game, 0), ferro, Moves['sludgebomb'], game.env))

        # Corrosion lets Toxic poison Poison-type Toxapex
        _run_turn(flow, _move_act(2), _switch_act(1))
        tox = _pivot(game, 1)
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertEqual(tox.status, 'tox')

        # Corrosion does NOT bypass Immunity ability
        _run_turn(flow, _move_act(2), _switch_act(2))
        snor = _pivot(game, 1)
        _run_turn(flow, _move_act(0), _move_act(0))
        self.assertIsNone(snor.status)

    def test_parental_bond_hits_twice_quarter_second_hit_and_double_power_up_punch(self):
        t0 = _team(_block('Kangaskhan-Mega', 'Kangaskhanite', 'Parental Bond',
                          ['Return', 'Power-Up Punch', 'Seismic Toss', 'Splash']))
        t1 = _team(_block('Blissey', 'Leftovers', 'Natural Cure', WAIT))
        game, flow = _flow(t0, t1, rng_val=0.99)
        kang, blissey = _pivot(game, 0), _pivot(game, 1)
        blissey.item = blissey.base_item = None

        # Seismic Toss hits TWICE for 100 + 100 = 200 fixed damage!
        hp0 = blissey.HP
        _run_turn(flow, _move_act(2), _move_act(0))
        self.assertEqual(hp0 - blissey.HP, 200)

        # Power-Up Punch hits TWICE and boosts Attack by +2 total
        blissey.HP = blissey.maxHP
        _run_turn(flow, _move_act(1), _move_act(0))
        self.assertEqual(kang.stat_lv['atk'], 2)

        # Return deals 1st hit + 0.25x 2nd hit (two 'lost' events, second ~25% of first)
        kang.reset_stat_lv()
        blissey.HP = blissey.maxHP
        before_len = len(_events(game))
        _run_turn(flow, _move_act(0), _move_act(0))
        lost_events = [val for ev, val in _events(game)[before_len:] if ev == 'lost']
        self.assertEqual(len(lost_events), 2)
        self.assertGreater(lost_events[0], 0)
        self.assertAlmostEqual(lost_events[1] / lost_events[0], 0.25, delta=0.06)

    def test_surge_surfer_doubles_speed_in_electric_terrain(self):
        game = _make(
            _team(_block('Raichu-Alola', 'Air Balloon', 'Surge Surfer', WAIT)),
            _team(_block('Blissey', 'Leftovers', 'Natural Cure', WAIT)),
        )
        raichu = _pivot(game, 0)
        base_spe = queries.stats(raichu, game.env).spe
        game.env.set_terrain('electricterrain', None, game.log)
        boosted_spe = queries.stats(raichu, game.env).spe
        # Works even while ungrounded (Air Balloon)
        self.assertEqual(boosted_spe, base_spe * 2)

    def test_symbiosis_passes_removable_item_to_ally_not_self_or_foe(self):
        t0 = _team(
            _block('Florges', 'Leftovers', 'Symbiosis', WAIT),
            _block('Blissey', 'Sitrus Berry', 'Natural Cure', WAIT),
        )
        t1 = _team(_block('Garchomp', 'Sitrus Berry', 'Rough Skin', WAIT))
        game = _make(t0, t1)
        florges = _pivot(game, 0)
        ally = game.players[0].pkms[1]
        foe = _pivot(game, 1)

        # Consuming foe's item does NOT trigger Symbiosis
        with contextlib.redirect_stdout(io.StringIO()):
            mon.use_item(game.log, foe, game.env, game.players)
        self.assertEqual(florges.base_item, 'Leftovers')
        self.assertIsNone(foe.base_item)

        # Direct ally hook passes Florges's Leftovers to ally when ally uses its berry
        with contextlib.redirect_stdout(io.StringIO()):
            mon.use_item(game.log, ally, game.env, game.players, allies=[florges])
        self.assertIsNone(florges.base_item)
        self.assertEqual(ally.base_item, 'Leftovers')

    def test_neutralizing_gas_suppresses_entry_and_passive_abilities_and_restores_on_leave(self):
        # 1. Lead match-up: Seat 1 has Neutralizing Gas, Seat 0 has Intimidate -> Intimidate suppressed!
        t0 = _team(
            _block('Gyarados', 'Leftovers', 'Intimidate', WAIT),
            _block('Azumarill', 'Leftovers', 'Huge Power', WAIT),
        )
        t1 = _team(
            _block('Weezing', 'Leftovers', 'Neutralizing Gas', WAIT),
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
        )
        game, flow = _flow(t0, t1)
        gyara, weez = _pivot(game, 0), _pivot(game, 1)
        self.assertEqual(game.env.neutralizing_gas, 1)
        self.assertEqual(weez.stat_lv['atk'], 0, 'Intimidate must be suppressed by Neutralizing Gas on lead')
        self.assertIsNone(gyara.ability)

        # 2. Azumarill switches in under Neutralizing Gas -> Huge Power suppressed!
        _run_turn(flow, _switch_act(1), _move_act(0))
        azu = _pivot(game, 0)
        azu.calc_stat(game.env, weez)
        suppressed_atk = azu.Atk
        self.assertIsNone(azu.ability)

        # 3. Weezing switches out -> Neutralizing Gas ends, Huge Power restored!
        _run_turn(flow, _move_act(0), _switch_act(1))
        self.assertEqual(game.env.neutralizing_gas, 0)
        azu.calc_stat(game.env, _pivot(game, 1))
        self.assertEqual(azu.ability, 'Huge Power')
        self.assertEqual(azu.Atk, suppressed_atk * 2)

        # 4. Neutralizing Gas switching into active Desolate Land lifts Desolate Land!
        t2 = _team(_block('Groudon-Primal', 'Red Orb', 'Desolate Land', WAIT))
        t3 = _team(
            _block('Blissey', 'Leftovers', 'Natural Cure', WAIT),
            _block('Weezing', 'Leftovers', 'Neutralizing Gas', WAIT),
        )
        game2, flow2 = _flow(t2, t3)
        self.assertEqual(game2.env.weather, 'desolateland')
        _run_turn(flow2, _move_act(0), _switch_act(1))
        self.assertIsNone(game2.env.weather)
        self.assertEqual(game2.env.neutralizing_gas, 1)
        # Switching Weezing back out restores Desolate Land!
        _run_turn(flow2, _move_act(0), _switch_act(0))
        self.assertEqual(game2.env.neutralizing_gas, 0)
        self.assertEqual(game2.env.weather, 'desolateland')


if __name__ == '__main__':
    unittest.main()
