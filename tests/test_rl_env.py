"""Tests of the training environment (``ai.neural.env``).

Run from the repository root::

    python -m unittest tests.test_rl_env -v

They need nothing but the engine itself and numpy: no pytest, no torch.

The central test plays battles through ``BattleEnv`` and then the very same
actions, with the very same random seed, through ``ai.arena.SyncGame`` with
the real ``BattleLog``: both must end in the same state, field for field.  The
other tests check the masks against the engine's own validation, that the engine's
modules are never touched and two battles in one process do not disturb each other,
and how an illegal action, a crash and an aborted game are reported.
"""
import contextlib
import io
import os
import random
import sys
import threading
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                          # noqa: E402

import session.game as game_mod # noqa: E402
import ai.players as player_mod # noqa: E402
import engine.pokemon as pkm_mod                              # noqa: E402
import engine.mon as engine_mon                             # noqa: E402
import engine.utils as utils_mod                              # noqa: E402

from engine.ids import ActionType, SwitchType


from data.teams import read_team_by_id

from ai.neural import (ABORTED, CRASH, DECIDED, IN_TURN, LEAD, MEGA, MOVE, N_ACTIONS, SWITCH, TURN, Z_MOVE,
                    BattleEnv, EnvPlayer, IllegalAction, builtin_action, engine_action, mask_from_state,
                    scripted)                                 # noqa: E402
from ai.players import Player, RandomPlayer # noqa: E402
from ai.arena import SyncGame                         # noqa: E402
from tests.battle_steps import requests               # noqa: E402

REAL = {mod: mod.random for mod in (utils_mod, pkm_mod, game_mod, player_mod)}
PRESETS = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)   # team/49 is the Ditto team
LINKS = ('player', 'log', 'env')                             # what differs between two runs of one battle
OUTLETS = ('_rng', '_outlet')                                # the generator and the outlet: not state of the battle


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _freeze(x, who=None):
    """Hashable picture of nested dict / list state.

    A reference to another object of the battle (the ``trap_user`` of a trapped
    Pokemon) is named by where it is (``who``: ``id(obj) -> (pid, slot)``), so that
    two runs of one battle compare equal; anything else is taken by identity.
    """
    if isinstance(x, dict):
        return tuple(sorted((k, _freeze(v, who)) for k, v in x.items() if k not in LINKS))
    if isinstance(x, (list, tuple)):
        return tuple(_freeze(v, who) for v in x)
    if isinstance(x, (set, frozenset)):
        return tuple(sorted(repr(v) for v in x))
    if x is None or isinstance(x, (str, bytes, int, float, bool)):
        return x
    return ('object', (who or {}).get(id(x), id(x)))


def _final_state(players, env):
    """Everything the battle changed: field and every field of every Pokemon of both sides."""
    who = {id(pkm): (pid, slot) for pid, player in enumerate(players) for slot, pkm in enumerate(player.pkms)}
    out = [_freeze({key: value for key, value in env.__dict__.items() if key not in OUTLETS}, who)]
    for player in players:
        out.append((player.pivot, tuple(player.alive), tuple(player.mega), _freeze(player.zmove, who)))
        out.append(_freeze(tuple(pkm.__dict__ for pkm in player.pkms), who))
    return out


def _sheet(species, item, ability, moves, times=6):
    """A team of six alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: 252 HP\nAdamant Nature\n%s' % (
        species, item, ability, '\n'.join('- ' + m for m in moves))
    return '\n\n'.join(block for _ in range(times))


def _play(env, rng, forced=None):
    """A whole battle on random legal actions; ``forced`` (a list) notes the switches inside turns."""
    turns = 0
    for _ in requests(env):
        actions = {pid: env.random_action(pid, rng) for pid in env.to_act}
        if forced is None:
            env.step(actions)
        else:
            def in_turn(e, pid, note=forced):
                note.append((pid, e.round))
                return e.random_action(pid, rng)
            env.step(actions, in_turn=in_turn)
        turns += 1
    return turns


def _game(env, teams, seed, rng, forced=None):
    env.reset(teams, seed)
    _play(env, rng, forced)
    return env


def _reason_of(env):
    """What ``SyncGame.run`` reports for a battle that ended as ``env`` did."""
    return 'ok' if env.outcome == DECIDED else env.outcome


def _counter(callback):
    """Wrap an ``in_turn`` callback so that it also counts its calls."""
    state = {'n': 0}

    def in_turn(e, pid):
        state['n'] += 1
        return callback(e, pid)
    in_turn.state = state
    return in_turn


class Scripted(RandomPlayer):
    """Plays a recorded list of engine actions (moves by number), as ``SyncGame`` asks for them."""

    def __init__(self, actions, forced):
        RandomPlayer.__init__(self)
        self.actions, self.forced = list(actions), list(forced)

    def gen_action(self):
        return self.actions.pop(0)

    def gen_switch(self, switch_type):
        return (self.forced if switch_type == SwitchType.In_turn else self.actions).pop(0)


def _in_arena(trace, teams, seed):
    """The same battle through the arena's loop and the real ``BattleLog``."""
    actions, forced = scripted(trace)
    players = [Scripted(actions[0], forced[0]), Scripted(actions[1], forced[1])]
    game = SyncGame(players)                   # draws from `random` itself: seed only afterwards
    for player, tid in zip(players, teams):
        def set_team(self, tid=tid):
            self.load_team(read_team_by_id(tid))
            for pkm in self.pkms:
                pkm.calc_stat(self.env)
        player.set_team = types.MethodType(set_team, player)
    random.seed(seed)
    reason = game.run()
    return reason, game


class ParityWithTheArenaLoop(unittest.TestCase):
    """The env must be the arena's loop with another log: same actions, same seed, same battle."""

    def test_same_battle_as_sync_game_and_the_real_log(self):
        rng = random.Random(3)
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        forced, outcomes = [], {}
        for k in range(40):
            teams = (PRESETS[k % len(PRESETS)], PRESETS[(k * 7 + 5) % len(PRESETS)])
            _game(env, teams, 100 + k, rng, forced)
            outcomes[env.outcome] = outcomes.get(env.outcome, 0) + 1
            reason, game = quiet(_in_arena)(env.trace, teams, 100 + k)
            self.assertEqual(reason, _reason_of(env), 'game %d' % k)
            self.assertEqual(game.g.log.loser, env.log.loser, 'game %d' % k)
            self.assertEqual(game.g.Round, env.round, 'game %d' % k)
            self.assertEqual(_final_state(game.g.players, game.g.env), _final_state(env.players, env.game.env),
                             'game %d: the two loops end in different states' % k)
        self.assertEqual(outcomes, {DECIDED: 40})
        self.assertTrue(forced, 'no switch inside a turn happened in 40 battles')

    def test_replay_is_the_same_battle(self):
        rng = random.Random(4)
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        for k in range(12):
            _game(env, (PRESETS[k], PRESETS[k + 1]), 200 + k, rng, forced=[])
            again = env.replay()
            self.assertEqual(again.trace, env.trace)
            self.assertEqual((again.winner, again.outcome, again.round), (env.winner, env.outcome, env.round))
            self.assertEqual(_final_state(again.players, again.game.env), _final_state(env.players, env.game.env))

    def test_same_seed_same_actions_same_battle_regardless_of_order(self):
        # two environments interleaved turn by turn: each keeps its own random stream
        a = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((3, 17), seed=5)
        b = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((3, 17), seed=5)
        rng = random.Random(5)
        for _ in requests(a):
            actions = {pid: a.random_action(pid, rng) for pid in a.to_act}
            b.step(actions)                    # b first, a second: the order must not matter
            a.step(actions)
        self.assertEqual((b.done, b.outcome), (True, DECIDED))
        self.assertEqual(a.trace, b.trace)
        self.assertEqual(_final_state(b.players, b.game.env), _final_state(a.players, a.game.env))
        self.assertEqual(a.trace, a.replay().trace)


class Masks(unittest.TestCase):
    """The mask is exactly what the engine's own validation accepts."""

    def _check_all(self, env, player):
        """Every id in the mask passes the engine's check; the others fail (save the known exceptions)."""
        checked = refused = 0
        pivot = player.get_pivot()
        struggle = env.kind == TURN and not any(pivot.move_mask[:len(pivot.move_infos)])
        alone = sum(player.alive) == 1
        for aid in range(N_ACTIONS):
            action = engine_action(aid)
            with contextlib.redirect_stdout(io.StringIO()):
                if env.kind == TURN:
                    ok = player.check_valid_action(action)
                else:
                    ok = player.check_valid_switch(action, common_action=False)
            if env.action_mask(player.pid)[aid]:
                self.assertTrue(ok, 'pid %d: the mask allows %d, the engine does not' % (player.pid, aid))
                checked += 1
            else:
                excused = (struggle and MOVE <= aid < SWITCH) or (alone and aid == SWITCH + player.pivot)
                if excused:
                    continue
                self.assertFalse(ok, 'pid %d: the mask forbids %d, the engine would take it' % (player.pid, aid))
                refused += 1
        return checked, refused

    def test_masks_match_the_engine_on_random_battles(self):
        rng = random.Random(6)
        env = BattleEnv([EnvPlayer(), EnvPlayer()], strict=True)
        in_turn = _counter(lambda e, pid: e.random_action(pid, rng))
        checked = refused = forced = 0
        for k in range(12):
            env.reset((PRESETS[k], PRESETS[k + 2]), 300 + k)
            for _ in requests(env):
                self.assertEqual(len(set(env.to_act)), len(env.to_act))
                self.assertIn(len(env.to_act), (1, 2))
                for pid in env.to_act:
                    a, b = self._check_all(env, env.players[pid])
                    checked += a
                    refused += b
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=in_turn)
            forced += sum(1 for entry in env.trace if entry[0] == IN_TURN)
            self.assertEqual(env.outcome, DECIDED)
            self.assertEqual(env.illegal, 0)
        self.assertEqual(in_turn.state['n'], forced)
        self.assertGreater(checked, 2000)
        self.assertGreater(refused, 5000)
        self.assertGreater(forced, 0)

    def test_without_a_usable_move_it_may_still_switch_out(self):
        # Out of PP, or locked out of every move (Taunt, Encore ...): the engine makes a
        # Pokemon Struggle, but it is still allowed to switch.  Random play rarely gets
        # there, so the masks are asked directly.
        rng, env = random.Random(11), BattleEnv([EnvPlayer(), EnvPlayer()], strict=True)
        for teams, seed in (((1, 2), 9), ((17, 3), 4)):
            env.reset(teams, seed)
            env.step({0: SWITCH, 1: SWITCH})                        # the leads
            player = env.players[0]
            player.get_pivot().move_mask = [False] * len(player.get_pivot().move_infos)
            mask = env.action_mask(0)
            self.assertEqual(mask[:SWITCH].sum(), 1, mask.astype(int))
            self.assertTrue(mask[MOVE], mask.astype(int))              # Struggle, once
            self.assertGreater(mask[SWITCH:].sum(), 0, mask.astype(int))
            self._check_all(env, player)                               # the engine agrees on every id
            state = env.state(0)
            self.assertTrue(np.array_equal(mask_from_state(state), mask))   # and so does the observation alone
            # playing it: the switch is taken as it is, not replaced by Struggle
            switch = SWITCH + int(np.flatnonzero(mask[SWITCH:])[0])
            env.step({0: switch, 1: env.random_action(1, rng)})
            self.assertEqual(env.illegal, 0)
            self.assertEqual(env.trace[-1][1][0], switch)

    def test_inside_an_in_turn_callback_the_players_random_is_not_the_engines(self):
        # The engine asks for that switch while it runs, drawing from the generator of the battle.
        # A built-in player draws from the module's `random`: its own, not the battle's, or a replay
        # of the battle (where nobody draws) would take another course.
        rng, env = random.Random(12), BattleEnv([EnvPlayer(), EnvPlayer()])
        seen = []

        def in_turn(e, pid):
            before, world = e.rng.getstate(), random.getstate()
            player_mod.random.random()            # what a RandomPlayer does to pick its replacement
            seen.append((e.rng.getstate() == before, random.getstate() != world))
            return e.random_action(pid, rng)

        for seed in range(40):                    # until a battle has a U-turn or a Volt Switch in it
            env.reset((37, 50), seed)             # both teams carry such moves
            for _ in requests(env):
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=in_turn)
            if seen:
                break
        self.assertTrue(seen, 'no switch forced inside a turn in 40 battles')
        self.assertEqual(set(seen), {(True, True)})

    def test_masks_are_wide_enough(self):
        """Over a few battles the mask covers Mega, Z, Struggle-free moves and every number of switches."""
        rng = random.Random(7)
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        kinds = set()
        for k in range(30):
            env.reset((PRESETS[k % len(PRESETS)], PRESETS[(k * 3 + 1) % len(PRESETS)]), 400 + k)
            for _ in requests(env):
                for pid in env.to_act:
                    mask = env.action_mask(pid)
                    self.assertEqual(mask.shape, (N_ACTIONS,))
                    self.assertGreater(int(mask.sum()), 0, 'an empty mask')
                    if env.kind == TURN:
                        if mask[MEGA:MEGA + 4].any():
                            kinds.add('mega')
                        if mask[Z_MOVE:Z_MOVE + 4].any():
                            kinds.add('z')
                        kinds.add('switches-%d' % int(mask[SWITCH:].sum()))
                        if mask[:MOVE + 4].sum() == 1 and mask[0]:
                            kinds.add('one-move')
                    else:
                        self.assertFalse(mask[:SWITCH].any(), 'a switch decision offers moves')
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act},
                         in_turn=lambda e, pid: e.random_action(pid, rng))
        self.assertTrue({'mega', 'z', 'one-move', 'switches-0', 'switches-5'} <= kinds, kinds)

    def test_lead_offers_six_switches_and_nothing_else(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((3, 17), seed=1)
        self.assertEqual((env.kind, env.to_act), (LEAD, (0, 1)))
        for pid in (0, 1):
            self.assertEqual(env.action_mask(pid).tolist(), [False] * SWITCH + [True] * 6)
            self.assertEqual(env.players[pid].pivot, -1)

    def test_illegal_action_is_replaced_or_raised(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((3, 17), seed=1)
        env.step({0: SWITCH, 1: SWITCH + 1})       # both leads come in
        self.assertEqual(env.kind, TURN)
        mask = env.action_mask(0)
        bad = next(aid for aid in range(N_ACTIONS) if not mask[aid])
        strict = BattleEnv([EnvPlayer(), EnvPlayer()], strict=True).reset((3, 17), seed=1)
        strict.step({0: SWITCH, 1: SWITCH + 1})
        good = int(np.flatnonzero(strict.action_mask(1))[0])
        with self.assertRaises(IllegalAction):
            strict.step({0: bad, 1: good})
        env.step({0: bad, 1: 0})                   # lenient: the first legal action is taken instead
        self.assertEqual(env.illegal, 1)
        self.assertEqual(env.trace[-1][1][0], int(np.flatnonzero(mask)[0]))


class InTurnSwitches(unittest.TestCase):
    """U-turn and friends: the engine asks for the replacement in the middle of the turn."""

    def test_callback_sees_the_state_at_that_moment_and_its_mask_is_legal(self):
        rng = random.Random(8)
        env = BattleEnv([EnvPlayer(), EnvPlayer()], strict=True)
        seen = []

        def in_turn(e, pid):
            mask = e.in_turn_mask(pid)
            player = e.players[pid]
            self.assertFalse(mask[:SWITCH].any())
            self.assertEqual(mask[SWITCH:].tolist(), [bool(a) and i != player.pivot
                                                      for i, a in enumerate(player.alive)])
            self.assertGreater(mask.sum(), 0)
            # the ordinary mask answers for the forced switch while it is asked
            self.assertEqual(e.action_mask(pid).tolist(), mask.tolist())
            self.assertFalse(e.action_mask(1 - pid).any())
            self.assertGreaterEqual(e.round, 1)
            self.assertEqual(e.log.loser, None)
            seen.append((pid, e.round))
            return e.random_action(pid, rng)
        total = 0
        for k in range(8):
            env.reset((PRESETS[k], PRESETS[k + 1]), 500 + k)
            before = len(seen)
            for _ in requests(env):
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=in_turn)
            total += sum(1 for entry in env.trace if entry[0] == IN_TURN)
            self.assertEqual(len(seen) - before, sum(1 for entry in env.trace if entry[0] == IN_TURN))
            # every forced switch of the trace goes to a living bench slot
            for entry in env.trace:
                if entry[0] == IN_TURN:
                    self.assertGreaterEqual(entry[2], SWITCH)
        self.assertTrue(seen)
        self.assertEqual(len(seen), total)

    def test_without_a_callback_the_first_living_bench_pokemon_comes_in(self):
        rng = random.Random(9)
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        n = 0
        for k in range(6):
            env.reset((PRESETS[k], PRESETS[k + 1]), 600 + k)
            _play(env, rng)
            for entry in env.trace:
                if entry[0] == IN_TURN:
                    n += 1
            self.assertIn(env.outcome, (DECIDED, 'timeout'))
        self.assertGreater(n, 0)


class EngineGlobals(unittest.TestCase):
    """The engine's modules are nobody's to swap: a battle has its generator and its outlet on its field."""

    def test_the_engine_s_modules_keep_their_random_and_get_no_print(self):
        rng = random.Random(10)
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        _game(env, (3, 17), 700, rng)
        for mod in (utils_mod, pkm_mod, game_mod, player_mod):
            self.assertIs(mod.random, REAL[mod])
            self.assertNotIn('print', mod.__dict__)

    def test_the_battle_owns_its_generator_and_is_silent(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((3, 17), seed=705)
        self.assertIs(env.game.env.rng, env.rng)
        self.assertIsNot(env.rng, REAL[utils_mod])            # not the module's generator
        self.assertIsNot(env.game.env.outlet, print)

    def test_a_pokemon_without_a_given_gender_takes_it_from_the_battle_s_generator(self):
        # the gender is drawn when the Pokemon is built, before it is part of the battle: in
        # BattleEnv the teams are built with the generator of the battle, twelve draws for two teams
        world = random.getstate()
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        teams = (_sheet('Blastoise', 'Leftovers', 'Torrent', ['Surf', 'Protect', 'Rest', 'Toxic']),
                 _sheet('Steelix', 'Leftovers', 'Sturdy', ['Earthquake', 'Protect', 'Rest', 'Toxic']))
        env.reset(teams, seed=706)
        alone = random.Random(706)
        for _ in range(12):
            alone.choice(['M', 'F'])
        self.assertEqual(env.rng.getstate(), alone.getstate())
        self.assertEqual(random.getstate(), world)                 # the module's generator drew nothing
        self.assertTrue(all(pkm.gender in ('M', 'F') for player in env.players for pkm in player.pkms))

    def test_engine_prints_nothing_outside_its_turns(self):
        # the battle's outlet is silent and no module is touched: this test would show a print
        rng = random.Random(11)
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            env = _game(BattleEnv([EnvPlayer(), EnvPlayer()]), (3, 17), 701, rng)
        self.assertEqual(sink.getvalue(), '')
        self.assertEqual(env.outcome, DECIDED)


def _shown(env):
    """The events of the last step by name: the same battle in another environment has other objects."""
    def name(x):
        return getattr(x, 'name', None) or repr(x)
    return [(name(a), e, None if t is None else name(t), name(v) if isinstance(v, (dict, list)) else v, kind)
            for a, e, t, v, kind in env.events]


def _step(env, rng):
    """One step on actions drawn from ``rng``, the switches inside turns included."""
    env.step({pid: env.random_action(pid, rng) for pid in env.to_act},
             in_turn=lambda e, pid: e.random_action(pid, rng))


def _fight(seed, teams, action_seed):
    """A whole battle played alone, and what it showed at every step."""
    rng, history = random.Random(action_seed), []
    env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset(teams, seed)
    for _ in requests(env):
        _step(env, rng)
        history.append(_shown(env))
    return env, history


class IsolationTests(unittest.TestCase):
    """Two battles of the environment in one process, interleaved or in two threads, are each the
    battle played alone: the generator of a battle is its own, and no module is swapped while it runs."""

    JOBS = ((21, (3, 17), 31), (22, (19, 23), 32))            # (seed, teams, seed of the actions)

    def _check(self, envs, histories):
        for env, history, job in zip(envs, histories, self.JOBS):
            alone, expected = _fight(*job)
            self.assertEqual(history, expected)
            self.assertEqual((env.trace, env.outcome, env.winner), (alone.trace, alone.outcome, alone.winner))
            self.assertEqual(env.rng.getstate(), alone.rng.getstate())

    @quiet
    def test_interleaved_step_by_step(self):
        envs = [BattleEnv([EnvPlayer(), EnvPlayer()]).reset(teams, seed) for seed, teams, _ in self.JOBS]
        rngs = [random.Random(action_seed) for _, _, action_seed in self.JOBS]
        histories = [[] for _ in envs]
        runs = [requests(env) for env in envs]                         # each battle's count of requests, and its bound
        while any(not env.done for env in envs):
            for env, rng, history, run in zip(envs, rngs, histories, runs):        # one step of each, in turn
                if not env.done:
                    next(run)
                    _step(env, rng)
                    history.append(_shown(env))
        self._check(envs, histories)

    @quiet
    def test_in_two_threads(self):
        # threads switch as often as they can: before the engine drew from its own generator, each
        # step swapped the modules for its battle, and a switch in the middle of it mixed the two
        envs = [BattleEnv([EnvPlayer(), EnvPlayer()]).reset(teams, seed) for seed, teams, _ in self.JOBS]
        histories = [None, None]
        errors = []
        switch = sys.getswitchinterval()
        sys.setswitchinterval(0.000001)

        def run(i):
            rng = random.Random(self.JOBS[i][2])
            history = []
            try:
                for _ in requests(envs[i]):
                    _step(envs[i], rng)
                    history.append(_shown(envs[i]))
                histories[i] = history
            except Exception as exc:                        # reported in the main thread
                errors.append(repr(exc))
        threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
        sys.setswitchinterval(switch)
        self.assertEqual(errors, [])
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self._check(envs, histories)


class FailureReports(unittest.TestCase):
    def test_engine_exception_is_recorded_or_raised(self):
        # Moody used to BE the crash here (issue 19: sample() without k); the R0 batch fixed it,
        # so the crash is injected: a broken handler stands in for the engine raising.
        moody = _sheet('Magikarp', 'Leftovers', 'Moody', ['Splash', 'Tackle', 'Flail', 'Bubble'])
        rng = random.Random(12)
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((moody, PRESETS[0]), seed=800)
        whole = engine_mon.boost

        def broken(*args, **kwargs):
            raise RuntimeError('injected: the failure report needs an engine that raises')

        engine_mon.boost = broken
        try:
            for _ in requests(env):
                env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
            self.assertEqual((env.outcome, env.winner), (CRASH, None))
            self.assertIn('injected', env.error)
        finally:
            engine_mon.boost = whole
        strict = BattleEnv([EnvPlayer(), EnvPlayer()], strict=True).reset((moody, PRESETS[0]), seed=800)
        strict.step({0: SWITCH, 1: SWITCH})       # the leads come in without a problem
        engine_mon.boost = broken
        try:
            with self.assertRaises(RuntimeError):    # the end of the first turn is where it breaks
                strict.step({0: 0, 1: 0})
        finally:
            engine_mon.boost = whole

    def test_invalid_action_of_a_builtin_player_aborts_the_battle(self):
        class Bully(Player):
            """Hands in a Mega Evolution it can not do; a session's game stops the battle here too."""

            def gen_action(self):
                return {'type': ActionType.Mega, 'item': 0}

            def gen_switch(self, switch_type):
                return {'type': ActionType.Switch, 'item': 0}
        env = BattleEnv([Bully(), EnvPlayer()]).reset((3, 17), seed=900)
        env.step({0: SWITCH, 1: SWITCH})
        self.assertEqual(env.kind, TURN)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(env.builtin_actions(), {})
        self.assertEqual((env.outcome, env.aborted_by, env.winner), (ABORTED, 0, None))
        self.assertTrue(env.done)
        # the same when the invalid action reaches ``step`` after the engine refused it
        env = BattleEnv([Bully(), EnvPlayer()]).reset((3, 17), seed=900)
        env.step({0: SWITCH, 1: SWITCH})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(env.players[0].gen_valid_action())    # refused: the engine ended the game
            env.step({0: env.players[0].gen_action(), 1: 0})        # step reports the abort
        self.assertEqual((env.outcome, env.aborted_by), (ABORTED, 0))

    def test_step_after_the_end_is_an_error(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        rng = random.Random(13)
        _game(env, (3, 17), 901, rng)
        with self.assertRaises(RuntimeError):
            env.step({0: 0, 1: 0})


class AStalledFlowCrashes(unittest.TestCase):
    """``_go_on`` used to turn for ever when the flow could not move (the four mutation cases the
    entry lists): now a lap that neither changes the request nor counts a round raises, and
    ``step`` reports a crash with where the battle stood (pending issue 113)."""

    def _env_at(self, battle):
        env = BattleEnv([EnvPlayer(), EnvPlayer()])
        _game(env, (3, 17), 902, random.Random(15))
        battle.game = env.game
        env.battle = battle
        env._call_switch = lambda player: None      # the watchdog is the point, not the switch
        return env

    def test_waiting_for_nothing_and_no_round_counting(self):
        """A flow that waits for nothing, is not done, and whose rounds do not count: the next
        round it opens led nowhere, as when ``Battle.next_round`` was mutated to a no-op."""
        stuck = types.SimpleNamespace(done=False, pending=None, round=0,
                                      next_round=lambda: types.SimpleNamespace(events=[]))
        env = self._env_at(stuck)
        with self.assertRaises(RuntimeError) as cm:
            env._go_on()
        self.assertIn('stopped moving', str(cm.exception))
        self.assertIn('waits for nothing', str(cm.exception))

    def test_an_in_turn_request_a_served_switch_does_not_pass(self):
        """A switch the engine forces inside a turn, where ``Battle.served`` was mutated not to
        move the flow: the same request stands there again, and the loop says so instead of
        turning for ever."""
        request = types.SimpleNamespace(id=7, kind=IN_TURN, seats=(0,))
        stuck = types.SimpleNamespace(done=False, pending=request, round=0,
                                      served=lambda request_id: types.SimpleNamespace(events=[]))
        env = self._env_at(stuck)
        with self.assertRaises(RuntimeError) as cm:
            env._go_on()
        self.assertIn('stopped moving', str(cm.exception))
        self.assertIn('in_turn', str(cm.exception))


class BuiltInPlayers(unittest.TestCase):
    """The existing AIs can sit at the table unchanged."""

    def test_random_and_alpha_play_through_the_env(self):
        from ai.players import AlphaPlayer, RandomPlayer
        from ai.neural import builtin_in_turn
        random.seed(14)
        for cls in (RandomPlayer, AlphaPlayer):
            env = BattleEnv([cls(), cls()])
            stats = {}
            for k in range(4):
                env.reset((PRESETS[k], PRESETS[k + 3]), 1000 + k)
                for _ in requests(env):
                    env.step({pid: builtin_action(env, env.players[pid]) for pid in env.to_act},
                             in_turn=builtin_in_turn)
                stats[env.outcome] = stats.get(env.outcome, 0) + 1
            self.assertGreaterEqual(stats.get(DECIDED, 0), 3, stats)
            self.assertNotIn(CRASH, stats)

    def test_their_actions_map_onto_action_ids(self):
        from ai.neural import action_id, builtin_in_turn
        random.seed(15)
        env = BattleEnv([RandomPlayer(), RandomPlayer()])
        env.reset((PRESETS[0], PRESETS[1]), seed=1100)
        for _ in requests(env):
            actions = {pid: builtin_action(env, env.players[pid]) for pid in env.to_act}
            for pid, action in actions.items():
                aid = action_id(action, env.players[pid])
                self.assertTrue(env.action_mask(pid)[aid], '%r is not in the mask' % (action,))
            env.step(actions, in_turn=builtin_in_turn)


if __name__ == '__main__':
    unittest.main()
