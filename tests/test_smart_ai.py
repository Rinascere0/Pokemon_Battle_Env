"""Tests of the strategy AI (``main.player.SmartPlayer`` / ``ai.smart_ai``).

Run from the repository root::

    python -m unittest tests.test_smart_ai -v

They need nothing but the engine itself: no pytest, no network.
"""
import contextlib
import copy
import io
import os
import random
import sys
import threading
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import main.pokemon as pkm_mod                               # noqa: E402
import main.utils as utils_mod                               # noqa: E402
from lib.const import ActionType                             # noqa: E402
from engine.mon import add_status                            # noqa: E402
from engine.turn import TURN                                      # noqa: E402
from lib.read_team import parse_team_sheet, read_team_by_id  # noqa: E402
from ai.smart_ai import knowledge as kn                     # noqa: E402
import ai.smart_ai.brain as brain_mod                        # noqa: E402
from ai.smart_ai.brain import SmartAI, _is_setup            # noqa: E402
from ai.smart_ai.model import FoeMon, Memory                # noqa: E402
from ai.smart_ai.sim import (Sandbox, SeqRandom, SimGame, by_pid, clone_env, clone_player,   # noqa: E402
                             link_traps, replay_turn, simulated_battle)
from main.env import Env                                     # noqa: E402
from main.player import AlphaPlayer, GeniusPlayer, RandomPlayer, SmartPlayer   # noqa: E402
from ai.arena import SyncGame, load_player, log_stats  # noqa: E402

REAL_RANDOM = utils_mod.random
PRESETS = (20, 19, 1, 2)           # preset team ids the engine can load


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _send_leads(game):
    """Open round 1 with the first slot of both teams.  The teams are already in place (loaded by
    hand, or by ``set_team``), so a seat that would deal its own is told not to."""
    for player in game.g.players:
        if 'set_team' not in vars(player):
            player.set_team = lambda: None
    game.start([{'type': ActionType.Switch, 'item': 0}] * 2)


def _freeze(x):
    """Hashable picture of nested dict / list state (other objects: by identity)."""
    if isinstance(x, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in x.items()))
    if isinstance(x, (list, tuple)):
        return tuple(_freeze(v) for v in x)
    if isinstance(x, (set, frozenset)):
        return tuple(sorted(repr(v) for v in x))
    if x is None or isinstance(x, (str, bytes, int, float, bool)):
        return x
    return ('object', id(x))


def _live_state(game):
    """Everything of the real battle the AI may only read: field, players, teams, round."""
    g = game.g
    out = [_freeze(g.env.__dict__), (g.Round, len(g.moves))]
    for player in g.players:
        out.append((player.pivot, tuple(player.alive), tuple(player.mega),
                    tuple(id(p) for p in player.pkms), _freeze(tuple(p.__dict__ for p in player.pkms))))
    return out


def _sheet(species, item, ability, evs, nature, moves, times=6):
    """A team of six alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (
        species, item, ability, evs, nature, '\n'.join('- ' + m for m in moves))
    return '\n\n'.join(block for _ in range(times))


FODDER = _sheet('Magikarp', 'Leftovers', 'Swift Swim', '252 HP', 'Adamant',
                ['Splash', 'Tackle', 'Flail', 'Bubble'])
SWEEPER = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', '252 HP / 252 Atk', 'Adamant',
                 ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'])
TURNER = _sheet('Crobat', 'Leftovers', 'Inner Focus', '252 Spe', 'Jolly',
                ['U-turn', 'Taunt', 'Roost', 'Brave Bird'])
BOOMER = _sheet('Forretress', 'Leftovers', 'Sturdy', '252 HP', 'Relaxed',
                ['Explosion', 'Protect', 'Rest', 'Toxic'])


def _action_of(smart):
    """One (validated) decision of ``smart``: ('move', name) or ('switch', index)."""
    action = smart.gen_valid_action()
    if action['type'] == ActionType.Switch:
        return 'switch', action['item']
    return 'move', action['item']['name']


def _two_teams(sheet_a, sheet_b):
    """A battle of two scripted RandomPlayers with hand written teams, leads on the field."""
    players = [RandomPlayer(), RandomPlayer()]
    game = SyncGame(players)
    for player, text in zip(players, (sheet_a, sheet_b)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
    _send_leads(game)
    return game


def _one_turn(game, move_ids):
    """Both sides use move number ``move_ids[pid]``; one turn of the engine's loop."""
    g = game.g
    for player in g.players:
        move = player.get_pivot().move_infos[move_ids[player.pid]]
        g.send(player.pid, {'type': ActionType.Common, 'item': move})
    done, to_switch = g.utils.step_turn(g, g.env, g.round_players, g.moves)
    g.reset_round()
    g.env.step(g.players, g.log)
    g.utils.finish_turn(g.env, g.players)
    g.Round += 1
    return done


class SandboxTests(unittest.TestCase):
    """A simulated battle draws from the sandbox and reports nowhere; the live battle keeps its generator."""

    def test_the_engine_s_modules_are_never_touched(self):
        world = REAL_RANDOM.getstate()
        with Sandbox() as sb:
            sb.rng = SeqRandom(0.3)
            self.assertIs(utils_mod.random, REAL_RANDOM)
            self.assertIs(pkm_mod.random, REAL_RANDOM)
            sb.uniform(0, 1)                                 # a draw of a simulation
        self.assertEqual((utils_mod.random, pkm_mod.random), (REAL_RANDOM, REAL_RANDOM))
        self.assertEqual(REAL_RANDOM.getstate(), world)      # the module's generator drew nothing
        self.assertNotIn('print', utils_mod.__dict__)
        self.assertNotIn('print', pkm_mod.__dict__)

    def test_a_copy_of_the_field_draws_from_the_sandbox_and_prints_nowhere(self):
        live = Env(rng=random.Random(7))                     # a battle that owns its generator, as BattleEnv gives one
        before = live.rng.getstate()
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink), Sandbox() as sb:
            sb.rng = SeqRandom(0.25)
            copy = clone_env(live, sb)
            first = copy.rng.uniform(0, 1)
            copy.outlet('nothing to see here')
            self.assertIs(clone_env(copy, sb).rng, sb)       # a copy of a simulated field is simulated too
            bare = clone_env(live)                           # a copy given nothing draws from the default
        self.assertIs(copy.rng, sb)
        self.assertEqual(first, SeqRandom(0.25).uniform(0, 1))
        self.assertEqual(live.rng.getstate(), before)        # the live battle did not draw
        self.assertIs(bare.rng, Env.default_rng)
        self.assertIsNot(bare.rng, live.rng)
        self.assertEqual(sink.getvalue(), '')

    def test_after_an_exception_in_a_sandbox_the_live_battle_is_as_before(self):
        live = Env(rng=random.Random(8))
        before = live.rng.getstate()
        with self.assertRaises(RuntimeError):
            with Sandbox() as sb:
                sb.rng = SeqRandom(0.4)
                clone_env(live, sb).rng.uniform(0, 1)
                raise RuntimeError('boom')
        self.assertEqual(live.rng.getstate(), before)
        self.assertIs(utils_mod.random, REAL_RANDOM)
        self.assertIs(pkm_mod.random, REAL_RANDOM)

    def test_the_sandbox_is_a_thing_the_engine_can_copy(self):
        """The engine copies a simulated battle itself when the second look wants a copy (``TurnFlow.clone`` copies the
        generator of the field with it): a copy of the sandbox is one of its own, with a generator of its own, and a
        sandbox with no generator yet -- the copy before it is filled in -- says of anything that it has it not, instead
        of asking its generator for it for ever."""
        empty = copy.deepcopy(Sandbox())                         # a copy of a sandbox, as deepcopy makes one
        self.assertEqual(vars(empty), {'rng': None})
        with self.assertRaises(AttributeError):
            empty.random                                        # it has no generator to draw from
        with Sandbox() as sb:
            sb.rng = SeqRandom(0.25)
            other = copy.deepcopy(sb)
            self.assertIsNot(other, sb)
            self.assertIsNot(other.rng, sb.rng)
            self.assertEqual(other.uniform(0, 1), SeqRandom(0.25).uniform(0, 1))
            self.assertEqual(sb.rng.n, 0)                        # the copy drew from its own generator


class BookkeepingTests(unittest.TestCase):
    """The engine's hidden per-turn flags of the foe, replayed from what it was seen using."""

    def setUp(self):
        self.ai = SmartAI(seed=1)
        self.mem = self.ai.memory

    def test_two_turn_moves_follow_the_engine(self):
        track = self.ai._track_move
        track('Solar Beam', 2, None)                     # first turn: charging, forced to go on
        self.assertEqual(self.mem.charge[2], 'Solar Beam')
        track('Solar Beam', 2, None)                     # second turn: the attack
        self.assertIsNone(self.mem.charge.get(2))
        self.assertEqual(self.mem.charge_round[2], 1)    # the engine leaves its counter standing
        track('Solar Beam', 2, None)                     # so the next one runs out after one turn
        self.assertIsNone(self.mem.charge.get(2))
        self.assertEqual(self.mem.charge_round[2], 0)
        track('Solar Beam', 2, None)                     # ... and takes three turns
        self.assertEqual(self.mem.charge[2], 'Solar Beam')
        track('Solar Beam', 2, None)
        self.assertIsNone(self.mem.charge.get(2))

    def test_sun_skips_the_charging_turn(self):
        self.ai._track_move('Solar Beam', 4, 'sunnyday')
        self.assertIsNone(self.mem.charge.get(4))

    def test_fly_leaves_the_user_unreachable_until_it_attacks_again(self):
        track = self.ai._track_move
        track('Fly', 3, None)
        self.assertNotIn(3, self.mem.off_field)          # charging: it can still be hit
        track('Fly', 3, None)
        self.assertEqual(self.mem.off_field[3], 'Fly')   # attack landed: unreachable from now on
        track('Earthquake', 3, None)
        self.assertEqual(self.mem.off_field[3], 'Fly')
        track('Fly', 3, None)                          # the next Fly takes three turns as well
        self.assertEqual(self.mem.off_field[3], 'Fly')
        track('Fly', 3, None)
        self.assertEqual(self.mem.off_field[3], 'Fly')
        track('Fly', 3, None)
        self.assertIsNone(self.mem.off_field[3])

    def test_switching_in_clears_them(self):
        self.mem.track_pivot(3, 1)
        self.ai._track_move('Fly', 3, None)
        self.ai._track_move('Fly', 3, None)
        self.mem.track_pivot(5, 2)
        self.mem.track_pivot(3, 3)
        self.assertNotIn(3, self.mem.off_field)
        self.assertNotIn(3, self.mem.charge)

    def test_switches_of_the_foe_in_a_row(self):
        track = self.ai._track_foe_switch
        alive = [{'alive': True} for _ in range(3)]
        track({'foe_pivot': 0}, {'foe_team': {'pivot': 1, 'pkms': alive}})
        self.assertEqual(self.mem.foe_sw_streak, 1)
        track({'foe_pivot': 1}, {'foe_team': {'pivot': 2, 'pkms': alive}})
        self.assertEqual(self.mem.foe_sw_streak, 2)
        track({'foe_pivot': 2}, {'foe_team': {'pivot': 2, 'pkms': alive}})      # it stayed
        self.assertEqual(self.mem.foe_sw_streak, 0)
        track({'foe_pivot': 0}, {'foe_team': {'pivot': 1, 'pkms': alive}})
        track({'foe_pivot': 1}, {'foe_team': {'pivot': 2, 'pkms': alive}})
        gone = [{'alive': True}, {'alive': True}, {'alive': False}]
        track({'foe_pivot': 2}, {'foe_team': {'pivot': 0, 'pkms': gone}})      # a faint is no switch
        self.assertEqual(self.mem.foe_sw_streak, 0)

    def test_used_move_is_read_from_the_pp(self):
        used = self.ai._foe_used_move
        prev = {'my_pressure': False,
                'foe_pp': [(0, 'unrevealed', None), (1, 'Crunch', 20), (2, 'Stone Edge', 8)]}
        reveal = {'moves': [{'name': 'Earthquake', 'pp': 15}, {'name': 'Crunch', 'pp': 20},
                            {'name': 'Stone Edge', 'pp': 8}]}
        self.assertEqual(used(prev, reveal), 'Earthquake')
        spent = {'moves': [{'name': 'unrevealed'}, {'name': 'Crunch', 'pp': 19},
                           {'name': 'Stone Edge', 'pp': 8}]}
        self.assertEqual(used(prev, spent), 'Crunch')
        both = {'moves': [{'name': 'Earthquake', 'pp': 15}, {'name': 'Crunch', 'pp': 19},
                          {'name': 'Stone Edge', 'pp': 8}]}
        self.assertIsNone(used(prev, both))              # two slots changed: no way to tell
        idle = {'moves': [{'name': 'unrevealed'}, {'name': 'Crunch', 'pp': 20},
                          {'name': 'Stone Edge', 'pp': 8}]}
        self.assertIsNone(used(prev, idle))

    def test_boosting_moves(self):
        for name in ('Swords Dance', 'Dragon Dance', 'Nasty Plot', 'Quiver Dance'):
            self.assertTrue(_is_setup(kn.move_info(name)), name)
        for name in ('Earthquake', 'Protect', 'Growl', 'Close Combat'):
            self.assertFalse(_is_setup(kn.move_info(name)), name)


class EngineFlagTests(unittest.TestCase):
    """The foe model replays the engine's hidden flags; this pins the engine behaviour it mirrors."""

    @quiet
    def test_flags_of_a_fly_user(self):
        wall = _sheet('Blissey', 'Leftovers', 'Natural Cure', '252 HP / 252 Def', 'Bold',
                      ['Splash', 'Growl', 'Tail Whip', 'Sing'])
        flyer = _sheet('Braviary', 'Leftovers', 'Keen Eye', '252 HP', 'Careful',
                       ['Fly', 'Roost', 'Toxic', 'Protect'])
        game = _two_teams(wall, flyer)
        ai = SmartAI(seed=1)
        seen = []
        for _ in range(6):                              # the flyer goes for Fly every turn
            self.assertFalse(_one_turn(game, (0, 0)))
            ai._track_move('Fly', 0, None)
            live = game.g.players[1].get_pivot()
            seen.append((live.off_field, ai.memory.off_field.get(0), live.charge,
                         ai.memory.charge.get(0), live.charge_round, ai.memory.charge_round.get(0, 0)))
        # first Fly: one turn charging, then the attack; it stays unreachable afterwards.
        # The second one takes three turns (the engine's charge counter), the attack
        # landing on turn 5 is what makes it reachable again.
        self.assertEqual([off for off, *_ in seen], [None, 'Fly', 'Fly', 'Fly', None, None])
        self.assertEqual([charge for _, _, charge, *_ in seen],
                         ['Fly', None, None, 'Fly', None, None])
        for live_off, mem_off, live_charge, mem_charge, live_round, mem_round in seen:
            self.assertEqual((mem_off, mem_charge, mem_round), (live_off, live_charge, live_round))


class SpeedModelTests(unittest.TestCase):
    """Speed of a foe: certain with a clean prior, a range once something contradicts it."""

    @staticmethod
    def _foe(**evidence):
        mem = Memory()
        for key, value in evidence.items():
            getattr(mem, key)[0] = value
        return FoeMon({'name': 'Tyranitar', 'hp_perc': 1.0, 'alive': True,
                       'moves': [{'name': 'Crunch', 'pp': 24}]}, 0, mem)

    def test_untouched_prior_is_certain(self):
        fp = self._foe()
        self.assertFalse(fp.uncertain_speed)
        self.assertIs(fp.stats_fast, fp.stats)

    def test_another_set_means_unknown_speed(self):
        fp = self._foe(set_mismatch=1)
        self.assertTrue(fp.uncertain_speed)
        self.assertLessEqual(fp.stats_slow['spe'], fp.stats['spe'])
        self.assertGreaterEqual(fp.stats_fast['spe'], fp.stats['spe'])
        self.assertTrue(0.25 <= fp.p_fast <= 0.75)

    def test_an_outsped_mon_is_at_least_that_fast(self):
        slow = self._foe().stats['spe']
        fp = self._foe(spe_lo=slow + 40)
        self.assertTrue(fp.uncertain_speed)
        self.assertEqual(fp.stats_slow['spe'], slow + 40)

    def test_bounds_that_agree_pin_the_speed(self):
        fp = self._foe(spe_lo=200, spe_hi=203)
        self.assertFalse(fp.uncertain_speed)
        self.assertTrue(200 <= fp.stats['spe'] <= 203)

    def test_species_without_statistics_is_a_coin_flip(self):
        self.assertIsNone(kn.usage_prior('eevee'))
        fp = FoeMon({'name': 'Eevee', 'hp_perc': 1.0, 'alive': True}, 0, Memory())
        self.assertTrue(fp.uncertain_speed)
        self.assertGreater(fp.stats_fast['spe'], fp.stats_slow['spe'])


class BehaviourTests(unittest.TestCase):
    """Hand made match-ups: the kind of turns that made the old AI look dumb."""

    @staticmethod
    def _battle(my_sheet, seed=1, foe_sheet=FODDER):
        """SmartPlayer with a hand written team against a RandomPlayer with ``foe_sheet``."""
        smart = SmartPlayer(ai=SmartAI(seed=seed))
        foe = RandomPlayer()
        game = SyncGame([smart, foe])
        for player, text in ((smart, my_sheet), (foe, foe_sheet)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
            player.set_team = lambda: None               # the teams are already in place
        return game, smart, foe

    @quiet
    def test_free_ko_beats_entry_hazards(self):
        mamo = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', '252 HP / 252 Atk', 'Adamant',
                      ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'])
        game, smart, foe = self._battle(mamo)
        _send_leads(game)
        self.assertIn(_action_of(smart), [('move', 'Earthquake'), ('move', 'Superpower')])   # a KO
        self.assertEqual(game.play(), 'ok')              # the rest of the battle
        self.assertEqual(sum(foe.alive), 0)              # the foe is swept
        log = game.g.log_text
        self.assertEqual(log.count('used Stealth Rock'), 0)
        self.assertEqual(log_stats(log, [smart.name, foe.name])[0], 0)      # no failed move

    @quiet
    def test_no_healing_at_full_health(self):
        slowbro = _sheet('Slowbro', 'Leftovers', 'Regenerator', '252 HP / 252 Def', 'Bold',
                         ['Scald', 'Slack Off', 'Toxic', 'Psyshock'])
        game, smart, foe = self._battle(slowbro)
        _send_leads(game)
        self.assertEqual(smart.get_pivot().HP, smart.get_pivot().maxHP)
        self.assertNotEqual(_action_of(smart), ('move', 'Slack Off'))

    @quiet
    def test_no_substitute_behind_a_standing_one(self):
        quick = _sheet('Jolteon', 'Leftovers', 'Volt Absorb', '252 Spe', 'Timid',
                       ['Substitute', 'Thunderbolt', 'Shadow Ball', 'Quick Attack'])
        game, smart, foe = self._battle(quick)
        _send_leads(game)
        ctx = smart.ai._new_context(smart, smart.get_state())
        me, other, fp = ctx.me0.get_pivot(), ctx.foe0.get_pivot(), ctx.foe[ctx.foe_pivot]
        mv = kn.move_info('Substitute')
        self.assertFalse(smart.ai._sub_will_fail(mv, me, other, fp, ctx))      # nothing up yet
        me.vstatus['substitute'] = 100
        # I am the quicker one here (Jolteon, faster than any build of the fodder team):
        # the old one can not be broken before I act, so a new one would just fail
        self.assertTrue(smart.ai._sub_will_fail(mv, me, other, fp, ctx))

    @quiet
    def test_no_second_poison(self):
        umbreon = _sheet('Umbreon', 'Leftovers', 'Synchronize', '252 HP / 252 SpD', 'Calm',
                         ['Foul Play', 'Toxic', 'Protect', 'Wish'])
        game, smart, foe = self._battle(umbreon)
        _send_leads(game)
        target = foe.get_pivot()
        add_status(game.g.log, target, game.g.env, game.g.players, 'tox')
        self.assertEqual(target.status, 'tox')
        action = _action_of(smart)
        self.assertNotEqual(action, ('move', 'Toxic'))
        self.assertNotEqual(action, ('move', 'Wish'))                # nothing to heal either


class CalibrationTests(unittest.TestCase):
    """Damage the AI measured is turned into what it assumes about the foe."""

    def setUp(self):
        self._sink = contextlib.redirect_stdout(io.StringIO())
        self._sink.__enter__()
        self.addCleanup(self._sink.__exit__, None, None, None)
        mamo = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', '252 HP / 252 Atk', 'Adamant',
                      ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'])
        self.game, self.smart, self.foe = BehaviourTests._battle(mamo)
        _send_leads(self.game)
        self.ai = self.smart.ai
        self.mem = self.ai.memory

    def _hurt(self, player, idx, frac):
        mon = player.pkms[idx]
        mon.HP = int(frac * mon.maxHP)

    def test_damage_on_the_mon_i_brought_in_is_measured(self):
        prev = {'my_pivot': 0, 'taken_in': {1: {'Earthquake': 0.30}}, 'bench_hp': {1: 1.0},
                'pred_taken': {}, 'my_hp': 1.0, 'my_residual': 0.0, 'my_contact': False}
        self._hurt(self.smart, 1, 0.55)
        self.smart.pivot = 1                              # it came in last turn and took the hit
        obs = self.smart.get_state()
        self.ai._learn_offense(prev, obs, self.smart, obs['foe_team']['pkms'][0], 0, 'Earthquake')
        self.assertAlmostEqual(self.mem.offense[0][0], 1.5, delta=0.03)
        self.assertEqual(self.mem.offense[0][2], 1)

    def test_entry_hazards_are_not_mistaken_for_damage(self):
        self.game.g.env.side_condition[self.smart.pid]['stealthrock'] = 1
        prev = {'my_pivot': 0, 'taken_in': {1: {'Earthquake': 0.30}}, 'bench_hp': {1: 1.0},
                'pred_taken': {}, 'my_hp': 1.0, 'my_residual': 0.0, 'my_contact': False}
        self._hurt(self.smart, 1, 0.425)                  # 12.5 % Stealth Rock + a 45 % hit
        self.smart.pivot = 1
        obs = self.smart.get_state()
        self.ai._learn_offense(prev, obs, self.smart, obs['foe_team']['pkms'][0], 0, 'Earthquake')
        self.assertAlmostEqual(self.mem.offense[0][0], 1.5, delta=0.04)

    def test_hazard_damage_alone_is_no_hit(self):
        self.game.g.env.side_condition[self.smart.pid]['stealthrock'] = 1
        prev = {'my_pivot': 0, 'taken_in': {1: {'Earthquake': 0.30}}, 'bench_hp': {1: 1.0},
                'pred_taken': {}, 'my_hp': 1.0, 'my_residual': 0.0, 'my_contact': False}
        self._hurt(self.smart, 1, 0.875)                  # only the hazards, the hit missed it
        self.smart.pivot = 1
        obs = self.smart.get_state()
        self.ai._learn_offense(prev, obs, self.smart, obs['foe_team']['pkms'][0], 0, 'Earthquake')
        self.assertNotIn(0, self.mem.offense)

    def test_damage_on_my_active_is_measured(self):
        prev = {'my_pivot': 0, 'taken_in': {}, 'bench_hp': {}, 'pred_taken': {'Earthquake': 0.30},
                'my_hp': 1.0, 'my_residual': 0.0, 'my_contact': False}
        self._hurt(self.smart, 0, 0.55)
        obs = self.smart.get_state()
        self.ai._learn_offense(prev, obs, self.smart, obs['foe_team']['pkms'][0], 1, 'Earthquake')
        self.assertAlmostEqual(self.mem.offense[1][0], 1.5, delta=0.03)

    def test_my_hit_on_the_foes_switch_in_measures_that_one(self):
        prev = {'kind': 'attack', 'clean': True, 'cat': 'Physical', 'foe_pivot': 0, 'dealt_in': {1: 0.40}}
        self._hurt(self.foe, 1, 0.70)
        self.foe.pivot = 1
        obs = self.smart.get_state()
        self.ai._learn_bulk_on_entry(self.smart, obs, prev)
        self.assertAlmostEqual(self.mem.bulk[1][0], 0.75, delta=0.03)      # lost 0.30 where 0.40 was predicted: bulkier

    def test_a_flying_replacement_over_my_spikes_is_measured(self):
        mamo = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', '252 HP / 252 Atk', 'Adamant',
                      ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'])
        skarmory = _sheet('Skarmory', 'Leftovers', 'Keen Eye', '252 HP', 'Impish',
                          ['Spikes', 'Roost', 'Brave Bird', 'Iron Head'])
        game, smart, foe = BehaviourTests._battle(mamo, foe_sheet=skarmory)
        _send_leads(game)
        game.g.env.side_condition[foe.pid]['spikes'] = 1      # my Spikes, on the foe's side
        foe.pkms[1].HP = int(0.70 * foe.pkms[1].maxHP)
        foe.pivot = 1                                         # it came in on them and took my hit: a Flying type pays nothing
        prev = {'kind': 'attack', 'clean': True, 'cat': 'Physical', 'foe_pivot': 0, 'dealt_in': {1: 0.40}}
        smart.ai._learn_bulk_on_entry(smart, smart.get_state(), prev)
        self.assertAlmostEqual(smart.ai.memory.bulk[1][0], 0.75, delta=0.03)    # had it paid the Spikes: about 0.44

    def test_a_replacement_at_full_health_teaches_nothing(self):
        prev = {'kind': 'attack', 'clean': True, 'cat': 'Physical', 'foe_pivot': 0, 'dealt_in': {1: 0.40}}
        self._hurt(self.foe, 0, 0.0)
        self.foe.alive[0] = False
        self.foe.pivot = 1                                 # my hit KO'd it: the next one came in
        obs = self.smart.get_state()
        self.ai._learn_bulk_on_entry(self.smart, obs, prev)
        self.assertNotIn(1, self.mem.bulk)

    def test_the_assumed_scarf_is_dropped_when_it_hits_harder(self):
        self.assertEqual(kn.usage_prior('kartana')['item'], 'Choice Scarf')
        self.mem.offense[2] = [1.05, 1.0, 1, 0]
        self.ai._flag_mismatch(2, 'Kartana')
        self.assertNotIn(2, self.mem.no_scarf)             # within what its stats explain
        self.mem.offense[2] = [1.4, 1.0, 2, 0]
        self.ai._flag_mismatch(2, 'Kartana')
        self.assertIn(2, self.mem.no_scarf)
        fp = FoeMon({'name': 'Kartana', 'hp_perc': 1.0, 'alive': True}, 2, self.mem)
        self.assertIsNone(fp.item)
        self.assertTrue(fp.uncertain_speed)

    def test_grassy_terrain_healing_is_part_of_the_residual(self):
        from ai.smart_ai.brain import _AS_IF_SWITCH
        self.game.g.env.terrain = 'grassyterrain'
        self._hurt(self.smart, 0, 0.5)
        live = types.SimpleNamespace(env0=self.game.g.env)
        residual = self.ai._my_residual(self.smart, 0, live, _AS_IF_SWITCH)
        self.assertIsNotNone(residual)
        self.assertAlmostEqual(residual, -0.0625)

    def test_snapshot_covers_the_bench(self):
        self.assertEqual(_action_of(self.smart)[0], 'move')
        snap = self.mem.snapshot
        self.assertEqual(sorted(snap['bench_hp']), [1, 2, 3, 4, 5])
        self.assertEqual(sorted(snap['taken_in']), [1, 2, 3, 4, 5])
        self.assertEqual(sorted(snap['dealt_in']), [1, 2, 3, 4, 5])

    def test_intimidate_on_entry_scales_the_hit(self):
        from ai.smart_ai.brain import _entry_factor
        mon = lambda ability: types.SimpleNamespace(current_ability=ability)
        self.assertAlmostEqual(_entry_factor(mon('Intimidate'), mon('Thick Fat'), True), 2 / 3)
        self.assertEqual(_entry_factor(mon('Intimidate'), mon('Thick Fat'), False), 1.0)    # special
        self.assertEqual(_entry_factor(mon('Levitate'), mon('Thick Fat'), True), 1.0)
        self.assertEqual(_entry_factor(mon('Intimidate'), mon('Clear Body'), True), 1.0)
        self.assertAlmostEqual(_entry_factor(mon('Intimidate'), mon('Defiant'), True), 1.5)

    def test_end_of_turn_of_a_switch_in(self):
        env = self.game.g.env
        est = FoeMon({'name': 'Amoonguss', 'hp_perc': 1.0, 'alive': True}, 0, Memory())
        ctx = types.SimpleNamespace(env0=env, pid=self.smart.pid)
        env.terrain = 'grassyterrain'
        # Amoonguss is assumed to hold Black Sludge (usage statistics): both it and the grass heal
        self.assertAlmostEqual(self.ai._entry_residual(est, ctx), -0.125)
        env.terrain = None
        est.item = 'Leftovers'
        self.assertAlmostEqual(self.ai._entry_residual(est, ctx), -0.0625)
        env.weather = 'Sandstorm'
        self.assertAlmostEqual(self.ai._entry_residual(est, ctx), 0.0)                # + leftovers - sand


class LiveGameTests(unittest.TestCase):
    """Whole battles through the engine loop: legal actions, and a live battle never touched."""

    @staticmethod
    def _battle(spec_a, spec_b, team_a, team_b, seed):
        random.seed(seed)
        a = load_player(spec_a, seed, team_a, None)
        b = load_player(spec_b, seed + 1, team_b, None)
        return SyncGame([a, b]), a, b

    @quiet
    def test_whole_games_are_played_with_legal_actions(self):
        for seed, teams in zip((11, 23), ((PRESETS[0], PRESETS[1]), (PRESETS[2], PRESETS[3]))):
            game, smart, other = self._battle('SmartPlayer', 'RandomPlayer', teams[0], teams[1], seed)
            self.assertEqual(game.run(), 'ok')
            self.assertEqual((smart.ai.errors, smart.ai.engine_errors), (0, 0))
            loser = game.g.log.loser
            self.assertIn(loser, (smart.name, other.name))
            winner = other if loser == smart.name else smart
            self.assertTrue(any(winner.alive))

    @quiet
    def test_decisions_never_touch_the_live_battle(self):
        game, smart, other = self._battle('SmartPlayer', 'RandomPlayer', PRESETS[1], PRESETS[0], 5)
        checks = [0]

        def guard(fn):
            def wrapped(*args, **kwargs):
                before = _live_state(game)
                action = fn(*args, **kwargs)
                self.assertEqual(_live_state(game), before, 'the live battle changed during a decision')
                self.assertIs(utils_mod.random, REAL_RANDOM)
                self.assertIs(pkm_mod.random, REAL_RANDOM)
                self.assertNotIn('print', utils_mod.__dict__)
                checks[0] += 1
                return action
            return wrapped

        smart.ai.decide_action = guard(smart.ai.decide_action)
        smart.ai.decide_switch = guard(smart.ai.decide_switch)
        self.assertEqual(game.run(), 'ok')
        self.assertGreater(checks[0], 20)

    @quiet
    def test_two_ai_deciding_at_the_same_time(self):
        """Separate battles share the engine sandbox behind one lock."""
        first = self._battle('SmartPlayer', 'RandomPlayer', PRESETS[0], PRESETS[1], 3)[0]
        second = self._battle('SmartPlayer', 'RandomPlayer', PRESETS[2], PRESETS[3], 4)[0]
        for game in (first, second):
            for player in game.g.players:
                player.set_team()
            _send_leads(game)
        results = [None, None]

        def think(game, slot):
            barrier.wait()
            results[slot] = game.g.players[0].gen_valid_action()

        barrier = threading.Barrier(2)
        threads = [threading.Thread(target=think, args=(g, i)) for i, g in enumerate((first, second))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        for game, action in zip((first, second), results):     # gen_valid_action already validated them
            self.assertIsNotNone(action)
            self.assertEqual((game.g.players[0].ai.errors, game.g.players[0].ai.engine_errors), (0, 0))
        self.assertIs(utils_mod.random, REAL_RANDOM)

    @quiet
    def test_mirror_match(self):
        game, a, b = self._battle('SmartPlayer', 'SmartPlayer', PRESETS[0], PRESETS[1], 6)
        self.assertEqual(game.run(), 'ok')
        self.assertEqual((a.ai.errors, b.ai.errors), (0, 0))
        self.assertIs(utils_mod.random, REAL_RANDOM)


class HarnessTests(unittest.TestCase):
    """The benchmark's waste counters only blame the move that caused the message."""

    LOG = "\n".join([
        "Round 1",
        "Satoshi 's Tapu Fini used Taunt!",
        "BJK 's Crawdaunt is already taunted!",          # a wasted status move
        "Satoshi 's Tapu Fini used Hydro Pump!",
        "BJK 's Crawdaunt avoided the attack!",
        "Satoshi withdrew Tapu Fini!",                   # counted for whoever moved last: BJK now
        "BJK 's Crawdaunt used U-turn!",
        "(Satoshi 's Magikarp lost 10.0% of it's health!)",
        "Satoshi 's Magikarp was influenced by Toxic Spikes!",
        "Satoshi 's Magikarp is already poisoned!",      # not a move of the last mover (BJK)
        "BJK withdrew Crawdaunt!",                       # the pivot
        "BJK sent out Heatran!",
        "BJK 's Heatran used Magma Storm!",
        "(Satoshi 's Latias lost 10.0% of it's health!)",
        "Satoshi 's Latias was already trapped!",        # the move did land: no wasted turn
        "Satoshi 's Latias used Recover!",
        "Satoshi 's Heatran used Stealth Rock!",
        "But it failed!",
    ])

    def test_wasted_turns_are_attributed_to_their_move(self):
        # per side: failed, no-effect, switch, missed, fainted
        self.assertEqual(log_stats(self.LOG, ['Satoshi', 'BJK']),
                         [1, 1, 1, 1, 0,       # Satoshi: failed Stealth Rock, second Taunt, a switch, a miss
                          0, 0, 1, 0, 0])      # BJK: only its U-turn pivot; the two "already" lines are none


class PlayerTests(unittest.TestCase):
    def test_default_computer_player(self):
        import main.game as G
        self.assertIs(type(G.build_ai()), GeniusPlayer)
        old = G.AI_LEVEL
        try:
            for level, cls in (('genius', GeniusPlayer), ('smart', SmartPlayer), ('alpha', AlphaPlayer)):
                G.AI_LEVEL = level
                self.assertIs(type(G.build_ai()), cls)
            G.AI_LEVEL = 'nonsense'
            self.assertRaises(ValueError, G.build_ai)
        finally:
            G.AI_LEVEL = old

    @quiet
    def test_preset_teams_load(self):
        for tid in PRESETS:
            self.assertEqual(len(read_team_by_id(tid)), 6)


class TheSeatsOfASimulation(unittest.TestCase):
    def test_the_seats_are_given_by_pid_whichever_seat_the_ai_sits_in(self):
        """No Pokemon holds its seat (stage 2g): a rule finds the seat of a Pokemon by its number among the two
        seats it is given, so the simulation layer hands them over by ``pid`` (``by_pid``), whichever seat the AI
        itself sits in.  Handed over as they are (mutation check 18 of stage 2g), the strategy AI decided otherwise
        in most of the games of its records, and the tests of the AI saw nothing."""
        game = _two_teams(FODDER, FODDER)
        field = clone_env(game.g.env, Sandbox())
        sim = SimGame()
        me, foe = (clone_player(player, field, sim.log, sim) for player in game.g.players)
        self.assertEqual((me.pid, foe.pid), (0, 1))
        for ai, other in ((me, foe), (foe, me)):             # the AI as seat 0, and as seat 1
            seats = by_pid(ai, other)
            self.assertEqual([seat.pid for seat in seats], [0, 1])
            for pkm in me.pkms + foe.pkms:
                self.assertIs(seats[pkm.pid].pkms[pkm.pkm_id], pkm)     # every Pokemon is reached by its two numbers


def _simulation(game, box):
    """A simulated battle of the live ``game``, made as the AI makes one: the game's stand-in, the field (a copy that
    draws from ``box``) and the two seats (copies)."""
    sim = SimGame()
    box.rng = SeqRandom(0.3)
    field = clone_env(game.g.env, box)
    seats = [clone_player(player, field, sim.log, sim) for player in game.g.players]
    link_traps(seats)
    return sim, field, seats


def _first_move(seat):
    return {'type': ActionType.Common, 'item': seat.get_pivot().move_infos[0]}


def _watching(calls, pickers):
    """The pickers of a simulation, each noting the seat it was asked for."""
    return dict((pid, (lambda seat, pid=pid: calls.append(pid) or pickers[pid](seat))) for pid in pickers)


def _never(question):
    """A picker for a seat that must not be asked for a Pokemon: the test fails where it is asked (``question`` says
    which seat)."""
    def picker(seat):
        raise AssertionError(question)
    return picker


class TheSimulationOnTheFlow(unittest.TestCase):
    """A turn of a simulated battle is the engine's own (``engine/turn.py``), driven a request at a time: the battle
    stands at the request for the actions of a turn (``simulated_battle``), the turn is handed in, and what the engine
    asks on the way -- a switch it forces inside the turn, the Pokemon that comes in for one that fainted -- is
    answered by the pickers until the battle stands at the request of the next turn or is over (``replay_turn``).  What
    the way it was did by hand after ``Utils.step_turn`` (the end of the turn, the replacements) is the flow's now."""

    @quiet
    def test_the_battle_stands_at_the_turn_and_touches_nothing_getting_there(self):
        game = _two_teams(SWEEPER, FODDER)
        live = _live_state(game)
        with Sandbox() as box:
            sim, field, seats = _simulation(game, box)
            sim.Round = 7
            before = _freeze(field.__dict__)
            battle = simulated_battle(sim, field, seats)
            self.assertEqual((battle.pending.kind, battle.pending.seats), (TURN, (0, 1)))
            self.assertEqual((battle.done, battle.round, battle.players), (False, 7, tuple(seats)))
            self.assertEqual(_freeze(field.__dict__), before)          # standing there changed nothing
        self.assertEqual(_live_state(game), live)

    @quiet
    def test_one_turn_is_played_to_the_next_one_with_its_end(self):
        game = _two_teams(FODDER, FODDER)
        with Sandbox() as box:
            sim, field, (me, foe) = _simulation(game, box)
            sim.Round = 3
            field.real_weather = field.weather = 'raindance'           # a weather with nine turns left ...
            field.weather_turn = 9
            pp = me.get_pivot().pp[0]
            battle = simulated_battle(sim, field, [me, foe])
            over = replay_turn(battle, {0: _first_move(me), 1: _first_move(foe)}, {})      # Splash; Splash
            self.assertEqual((over, battle.pending.kind, battle.pending.seats, battle.done),
                             (False, TURN, (0, 1), False))
            self.assertEqual(battle.round, 4)                          # the next round, as after every turn
            self.assertEqual(field.weather_turn, 8)                   # the field was stepped: one turn less of it
            self.assertEqual(me.get_pivot().pp[0], pp - 1)

    @quiet
    def test_a_switch_the_engine_forces_inside_the_turn_is_the_picker_s_place_or_is_declined(self):
        game = _two_teams(TURNER, FODDER)
        never = _never('the seat that has nothing to bring in was asked')
        cases = (({0: lambda seat: 3}, [0], 3),                # the place the picker names
                 ({0: lambda seat: None}, [0], 0),             # nobody: the switch is declined
                 ({}, [], 0),                                  # no picker: declined, and nobody is asked
                 ({0: lambda seat: 3, 1: never}, [0], 3))      # the other seat's picker is not asked
        with Sandbox() as box:
            for pickers, asked, pivot in cases:
                with self.subTest(pickers=list(pickers), pivot=pivot):
                    sim, field, (me, foe) = _simulation(game, box)
                    calls = []
                    battle = simulated_battle(sim, field, [me, foe])
                    over = replay_turn(battle, {0: _first_move(me), 1: _first_move(foe)}, _watching(calls, pickers))
                    self.assertEqual((over, calls, me.pivot, foe.pivot), (False, asked, pivot, 0))   # U-turn; Splash
                    self.assertEqual(battle.pending.kind, TURN)

    @quiet
    def test_the_pokemon_that_comes_in_for_one_that_fainted_is_the_picker_s_or_the_first_one_living(self):
        game = _two_teams(SWEEPER, FODDER)
        never = _never('the seat that lost nobody was asked')
        cases = (({1: lambda seat: 4}, [1], 4), ({1: lambda seat: None}, [1], 1), ({}, [], 1),
                 ({0: never, 1: lambda seat: 4}, [1], 4))
        with Sandbox() as box:
            for pickers, asked, pivot in cases:
                with self.subTest(pickers=list(pickers), pivot=pivot):
                    sim, field, (me, foe) = _simulation(game, box)
                    calls = []
                    battle = simulated_battle(sim, field, [me, foe])
                    over = replay_turn(battle, {0: _first_move(me), 1: _first_move(foe)}, _watching(calls, pickers))
                    self.assertEqual((over, calls, me.pivot, foe.pivot), (False, asked, 0, pivot))  # Earthquake; Splash
                    self.assertEqual((battle.pending.kind, battle.round, sim.Round), (TURN, 1, 1))

    @quiet
    def test_two_replacements_are_one_answer_and_the_seats_are_asked_in_their_order(self):
        game = _two_teams(BOOMER, FODDER)
        with Sandbox() as box:
            sim, field, (me, foe) = _simulation(game, box)
            calls = []
            pickers = {0: lambda seat: calls.append(0) or 2, 1: lambda seat: calls.append(1) or 5}
            battle = simulated_battle(sim, field, [me, foe])
            over = replay_turn(battle, {0: _first_move(me), 1: _first_move(foe)}, pickers)      # Explosion; Splash
            self.assertEqual((over, calls, me.pivot, foe.pivot), (False, [0, 1], 2, 5))
            self.assertEqual(battle.pending.kind, TURN)

    @quiet
    def test_inside_the_turn_and_after_it_the_pickers_are_asked_once_each_in_the_engine_s_order(self):
        """A U-turn that knocks the foe out: the switch it makes me do is asked for in the turn, the one that comes in
        for the foe after it -- each seat once, by its own picker."""
        game = _two_teams(TURNER, FODDER)
        with Sandbox() as box:
            sim, field, (me, foe) = _simulation(game, box)
            foe.get_pivot().HP = 1
            calls = []
            pickers = {0: lambda seat: calls.append(0) or 2, 1: lambda seat: calls.append(1) or 4}
            battle = simulated_battle(sim, field, [me, foe])
            over = replay_turn(battle, {0: _first_move(me), 1: _first_move(foe)}, pickers)
            self.assertEqual((over, calls, me.pivot, foe.pivot), (False, [0, 1], 2, 4))
            self.assertEqual(battle.pending.kind, TURN)

    @quiet
    def test_a_turn_that_ends_the_battle_is_over_and_nothing_is_asked_after_it(self):
        game = _two_teams(SWEEPER, FODDER)
        never = _never('a seat was asked for a Pokemon after the battle was over')
        with Sandbox() as box:
            sim, field, (me, foe) = _simulation(game, box)
            for mon in foe.pkms[1:]:
                mon.HP, mon.alive = 0, False
            foe.alive = [True] + [False] * 5
            battle = simulated_battle(sim, field, [me, foe])
            over = replay_turn(battle, {0: _first_move(me), 1: _first_move(foe)}, {0: never, 1: never})
            self.assertTrue(over)
            self.assertEqual((battle.pending, battle.done, field.loser), (None, True, foe.name))

    @quiet
    def test_the_actions_are_handed_in_seat_0_first_whatever_order_they_are_given_in(self):
        """The order of the seats is the turn's own (what the end of the turn does to seat 0 is done first): both sides
        are knocked out by the poison at the end of the turn, and seat 0 is the first asked for its replacement.  (Handed
        in as the AI sits -- seat 1 first when it is seat 1 -- the strategy AI decided otherwise in a third of the games
        of its records from the other seat, and the tests saw nothing.)"""
        game = _two_teams(FODDER, FODDER)
        with Sandbox() as box:
            for given in ({0: None, 1: None}, {1: None, 0: None}):
                with self.subTest(order=list(given)):
                    sim, field, (me, foe) = _simulation(game, box)
                    for seat in (me, foe):
                        seat.get_pivot().status = 'psn'                     # poisoned
                        seat.get_pivot().HP = 2                             # the poison of the end of the turn finishes it
                    moves = {0: _first_move(me), 1: _first_move(foe)}
                    battle = simulated_battle(sim, field, [me, foe])
                    calls = []
                    over = replay_turn(battle, dict((pid, moves[pid]) for pid in given), {0: lambda seat: calls.append(0) or 2,
                                                                                         1: lambda seat: calls.append(1) or 5})
                    self.assertEqual((over, calls, me.pivot, foe.pivot), (False, [0, 1], 2, 5))

    @staticmethod
    def _at_a_decision(spec_a, spec_b, seed):
        """A battle of the two players, preset teams, leads on the field: the first turn's actions are waited for."""
        random.seed(seed)
        a = load_player(spec_a, seed, PRESETS[0], None)
        b = load_player(spec_b, seed + 1, PRESETS[1], None)
        game = SyncGame([a, b])
        with contextlib.redirect_stdout(io.StringIO()):
            for player in (a, b):
                player.set_team()
            _send_leads(game)
        return a, b

    @quiet
    def test_in_a_simulation_of_the_ai_each_seat_is_answered_by_its_own_picker(self):
        """``SmartAI._simulate`` makes the battle stand at the request of the turn, hands the flow both seats' actions by
        ``pid``, and binds the picker of the seat the AI sits in to the Pokemon it would bring in and the other seat's to
        what the foe is assumed to bring in -- whichever seat the AI sits in."""
        for seat, specs in ((0, ('SmartPlayer', 'RandomPlayer')), (1, ('RandomPlayer', 'SmartPlayer'))):
            with self.subTest(seat=seat):
                a, b = self._at_a_decision(specs[0], specs[1], 11)
                me = (a, b)[seat]
                ai = me.ai
                with contextlib.redirect_stdout(io.StringIO()), Sandbox() as sb:
                    ai.sandbox = sb
                    obs = me.get_state()
                    ctx = ai._new_context(me, obs)
                    usable = [i for i in range(len(me.get_pivot().move_infos)) if obs['my_team']['masks']['move'][i]]
                    acts = ai._my_actions(ctx, me, obs, usable)
                    ai._pick_me = lambda *args: 5
                    ai._pick_foe = lambda *args: 3
                    handed = []
                    with mock.patch.object(brain_mod, 'replay_turn',
                                           lambda battle, actions, pickers: handed.append((battle, actions, pickers)) or False):
                        ai._simulate(ctx, acts[0], 'move', ctx.foe[ctx.foe_pivot].moves[0]['move'], None, 0.5, {}, sb, -50.0)
                battle, actions, pickers = handed[0]
                self.assertEqual([player.pid for player in battle.players], [0, 1])
                self.assertEqual(battle.pending.kind, TURN)                 # the turn was waited for when it was handed in
                self.assertIs(actions[seat], acts[0].engine)                # my action goes to my seat ...
                self.assertEqual(actions[1 - seat]['type'], ActionType.Common)    # ... the foe's reply to the other
                mine = battle.players[seat]
                self.assertEqual((mine.pid, mine.name, mine.pivot), (seat, me.name, me.pivot))
                self.assertIsNot(mine.pkms[0], me.pkms[0])                  # a copy of my team, not my team
                self.assertEqual((pickers[seat](None), pickers[1 - seat](None)), (5, 3))
                self.assertEqual(ai.engine_errors, 0)


if __name__ == '__main__':
    unittest.main()
