"""Tests of the arena's game (``ai.arena.SyncGame``): its loop is ``BattleEnv``'s, and what the arena
has always had around a battle is still there.

Run from the repository root::

    python -m unittest tests.test_arena -v

The baselines of the equivalence tool hold the arena's games (``docs/plans/EQUIVALENCE_TOOL.md``).
These hold what the games of the old players do not show: a seat that hands in nothing for a switch
the engine forces inside a turn, a battle decided in its last allowed round, what the arena keeps
about a battle, and that the arena needs no numpy.
"""
import ast
import contextlib
import inspect
import io
import os
import random
import subprocess
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import ai.arena as arena                                                     # noqa: E402
from ai.neural.env import ABORTED, TURN, BattleEnv                           # noqa: E402

from engine.ids import ActionType, SwitchType


from data.teams import parse_team_sheet

from session.log import BattleLog # noqa: E402
from ai.players import RandomPlayer # noqa: E402
from tests.battle_steps import requests                                      # noqa: E402
from tests.fixtures import quiet                                             # noqa: E402


def _sheet(species, item, ability, moves, evs='252 HP', nature='Adamant', times=6):
    """A team of six alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (
        species, item, ability, evs, nature, '\n'.join('- ' + move for move in moves))
    return '\n\n'.join(block for _ in range(times))


FODDER = _sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])
TURNER = _sheet('Blissey', 'Leftovers', 'Natural Cure', ['U-turn', 'Soft-Boiled', 'Toxic', 'Protect'])
SWEEPER = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'],
                 evs='252 HP / 252 Atk')


def _teams(game, sheet_a, sheet_b):
    """Hand written teams on the seats of ``game``, as the tests of the AIs load them."""
    for player, text in zip(game.g.players, (sheet_a, sheet_b)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
        player.set_team = lambda: None                # the teams are in place


class UsesFirstMove(RandomPlayer):
    """Uses its first move every turn; switches at random."""

    def gen_action(self):
        return {'type': ActionType.Common, 'item': 0}


class RefusesTheForcedSwitch(UsesFirstMove):
    """For a switch the engine forces inside a turn (after its U-turn) it names the Pokemon on the
    field, which the engine refuses."""

    def __init__(self):
        UsesFirstMove.__init__(self)
        self.refusals = 0

    def gen_switch(self, switch_type):
        if switch_type == SwitchType.In_turn:
            self.refusals += 1
            return {'type': ActionType.Switch, 'item': self.pivot}
        return RandomPlayer.gen_switch(self, switch_type)


class HandsInNothing(UsesFirstMove):
    def gen_action(self):
        return {'type': ActionType.Common, 'item': 99}      # no such move: the engine refuses it


class Crashes(RandomPlayer):
    def gen_action(self):
        raise RuntimeError('the seat crashed')


class OneLoop(unittest.TestCase):
    """The arena plays on ``BattleEnv``; it drives the engine at no point itself."""

    def test_the_arena_has_no_turn_loop_of_its_own(self):
        tree = ast.parse(inspect.getsource(arena))
        called = {node.func.attr for node in ast.walk(tree)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        for name in ('check_switch', 'match_up', 'finish_turn', 'mainloop'):
            self.assertNotIn(name, called, 'the arena drives the engine itself: ' + name)

    @quiet
    def test_the_battle_is_a_battle_env_as_the_arena_always_played_one(self):
        random.seed(1)
        game = arena.SyncGame([RandomPlayer(), RandomPlayer()])
        self.assertIsInstance(game.battle, BattleEnv)
        self.assertNotIn('_loop', vars(type(game.battle)))        # BattleEnv's own loop, not a copy
        self.assertIs(game.g, game.battle.game)
        self.assertIs(game.g.log, game.battle.log)
        self.assertIsInstance(game.g.log, BattleLog)              # the text the arena reports is written
        self.assertEqual((game.g.log.latency, game.g.log.print_log), (0, False))
        self.assertTrue(game.battle.strict)                       # an exception is left to the caller
        self.assertEqual(game.battle.max_rounds, arena.MAX_ROUNDS)
        _teams(game, FODDER, FODDER)
        game.start()
        self.assertIs(game.g.env.rng, random)                     # every draw: the module's random
        self.assertEqual((game.g.Round, game.battle.kind, game.battle.to_act), (1, TURN, (0, 1)))
        self.assertTrue(game.g.log_text.startswith('The game between '))
        self.assertIn(game.play(), ('ok', 'timeout'))

    @quiet
    def test_the_leads_given_are_the_leads_sent(self):
        game = arena.SyncGame([RandomPlayer(), RandomPlayer()])
        _teams(game, FODDER, FODDER)
        game.start([{'type': ActionType.Switch, 'item': 1}, {'type': ActionType.Switch, 'item': 2}])
        self.assertEqual([player.pivot for player in game.g.players], [1, 2])
        self.assertEqual(game.g.Round, 1)


class ForcedSwitch(unittest.TestCase):
    """A switch the engine forces inside a turn, and a seat that hands in nothing for it."""

    @quiet
    def test_the_seat_is_passed_over_and_the_turn_is_played_to_its_end(self):
        me, foe = RefusesTheForcedSwitch(), RandomPlayer()
        game = arena.SyncGame([me, foe])
        _teams(game, TURNER, FODDER)
        self.assertEqual(game.run(), 'ok')
        self.assertEqual((me.refusals, game.aborted_by, game.crashed_pid), (1, None, None))
        self.assertIsNone(game.g.log.loser)                      # nobody lost: the game was ended inside the turn
        self.assertEqual((game.g.status, game.g.Round), (arena.END, 2))

    @quiet
    def test_a_plain_battle_env_aborts_there(self):
        """What the arena is spared by its adapter: a session's game ends there, and so does a ``BattleEnv``."""
        env = BattleEnv([RefusesTheForcedSwitch(), RandomPlayer()]).reset((TURNER, FODDER), 1)
        for _ in requests(env):
            env.step(env.builtin_actions(),
                     in_turn=lambda e, pid: e.players[pid].gen_valid_switch(SwitchType.In_turn))
        self.assertEqual((env.outcome, env.aborted_by), (ABORTED, 0))


class TheLastRound(unittest.TestCase):
    """A battle decided in its last allowed round counts as a timeout: the arena always counted it so."""

    def _play(self, limit=None, seed=3):
        random.seed(seed)
        game = arena.SyncGame([UsesFirstMove(), RandomPlayer()])
        _teams(game, SWEEPER, FODDER)
        if limit is not None:
            game.battle.max_rounds = limit
        return game.run(), game

    @quiet
    def test_the_round_it_is_decided_in_decides(self):
        reason, game = self._play()
        self.assertEqual(reason, 'ok')
        last = game.g.Round - 1                               # the round the last Pokemon fainted in
        self.assertGreater(last, 1)
        reason, short = self._play(last - 1)
        self.assertEqual((reason, short.g.log.loser), ('timeout', None))
        reason, edge = self._play(last)
        self.assertEqual(reason, 'timeout')
        self.assertEqual(edge.g.log.loser, edge.g.players[1].name)      # and still says who lost
        self.assertEqual(self._play(last + 1)[0], 'ok')


class WhatTheArenaKeeps(unittest.TestCase):

    @quiet
    def test_think_calls_and_the_reports_of_the_strategy_ais(self):
        random.seed(5)
        players = [RandomPlayer(), RandomPlayer()]
        report = {'value': 0.5}
        players[1].ai = types.SimpleNamespace(last_report=report, errors=0)     # what a strategy AI leaves behind
        game = arena.SyncGame(players)
        _teams(game, FODDER, FODDER)
        asked = [[0, 0], [0, 0]]                              # per seat: turn decisions, other questions
        order = []                                            # the seats in the order they were asked
        for player in players:
            for name in ('gen_valid_action', 'gen_valid_switch'):
                original = getattr(player, name)

                def counted(*args, _original=original, _name=name, _seat=player, **kwargs):
                    asked[_seat.pid][0 if _name == 'gen_valid_action' else 1] += 1
                    order.append(_seat.pid)
                    return _original(*args, **kwargs)

                setattr(player, name, counted)
        self.assertIn(game.run(), ('ok', 'timeout'))
        self.assertEqual(order[:4], [0, 1, 0, 1])             # the leads, then the first turn: seat by seat
        self.assertEqual(game.calls, [sum(asked[pid]) for pid in (0, 1)])
        self.assertEqual([pid for _, pid, _ in game.decisions], [1] * asked[1][0])
        self.assertTrue(all(entry[2] is report for entry in game.decisions))
        rounds = [entry[0] for entry in game.decisions]
        self.assertEqual(rounds, sorted(rounds))
        self.assertTrue(all(think >= 0 for think in game.think))

    @quiet
    def test_the_same_seed_plays_the_same_game(self):
        job = ('RandomPlayer', 'AlphaPlayer', 4242, 3, 17, None)
        first, second = arena.play_one(job), arena.play_one(job)
        self.assertEqual(dict((k, v) for k, v in first.items() if k != 'think'),
                         dict((k, v) for k, v in second.items() if k != 'think'))
        self.assertEqual(first['reason'], 'ok')
        self.assertIn(first['winner'], (0, 1))


class BuildingALeavesTheGlobalStreamAlone(unittest.TestCase):
    """Constructing a game and its players used to draw from the module's random (the smart AI's
    seed, a genius's character): how many had been built moved the whole seeded stream, so a
    seeded run only reproduced when it built the same number first (pending issue 75)."""

    def test_a_game_of_two_given_players_draws_nothing(self):
        random.seed(100)
        state = random.getstate()
        arena.SyncGame([RandomPlayer(), RandomPlayer()])
        self.assertEqual(random.getstate(), state)

    def test_the_same_seed_builds_the_same_brain(self):
        from ai.genius_ai.brain import GeniusAI
        from ai.smart_ai.brain import SmartAI
        self.assertEqual(SmartAI(seed=5).rng.random(), random.Random(5).random())
        self.assertEqual(GeniusAI(seed=5).rng.random(), random.Random(5).random())


class ASetupErrorReadsLikeAResult(unittest.TestCase):
    """A seat that cannot be built still returns a result with the keys the summary reads:
    it used to miss ``crashed_pid``, ``aborted_by`` and ``names``, so the KeyError hid the
    setup-error list itself (pending issue 201)."""

    def test_play_one_of_an_unbuildable_seat_has_the_summary_keys(self):
        r = arena.play_one(('no.such.module:Thing', 'ai.players:RandomPlayer', 1, 3, 17, None))
        self.assertIn('setup-error', r['reason'])
        self.assertEqual((r['aborted_by'], r['crashed_pid']), (None, None))
        self.assertEqual(r['names'], ['no.such.module:Thing', 'ai.players:RandomPlayer'])
        self.assertEqual(r['winner'], None)


class WhatTheSummarySays(unittest.TestCase):
    """The summary's team pairs and sides say what was actually built: with --game-seed one job
    of one team pair is built and the mirror is skipped (pending issue 79)."""

    def _summary(self, argv):
        sink = io.StringIO()
        with mock.patch.object(sys, 'argv', ['arena'] + argv), contextlib.redirect_stdout(sink):
            arena.main()
        return sink.getvalue()

    def test_a_game_seed_plays_one_pair_on_one_side(self):
        out = self._summary(['--a', 'RandomPlayer', '--b', 'RandomPlayer', '--game-seed', '12345',
                             '--teams', '3,17', '--workers', '1'])
        self.assertIn('1 games (1 team pairs, one side)', out)

    def test_plain_games_keep_their_pair_count(self):
        out = self._summary(['--a', 'RandomPlayer', '--b', 'RandomPlayer', '--games', '2',
                             '--teams', '3,17', '--workers', '1'])
        self.assertIn('4 games (2 team pairs, both sides)', out)      # mirrored: two games a pair


class WhoStoppedIt(unittest.TestCase):

    @quiet
    def test_the_seat_that_handed_in_nothing_aborted_the_battle(self):
        game = arena.SyncGame([HandsInNothing(), RandomPlayer()])
        _teams(game, FODDER, FODDER)
        self.assertEqual(game.run(), 'aborted')
        self.assertEqual((game.aborted_by, game.crashed_pid), (0, None))

    @quiet
    def test_the_seat_that_raised_crashed(self):
        game = arena.SyncGame([Crashes(), RandomPlayer()])
        _teams(game, FODDER, FODDER)
        with self.assertRaises(RuntimeError):
            game.run()
        self.assertEqual((game.aborted_by, game.crashed_pid), (None, 0))

    @quiet
    def test_an_exception_of_the_engine_is_no_seat_s(self):
        game = arena.SyncGame([RandomPlayer(), RandomPlayer()])
        _teams(game, FODDER, FODDER)
        with mock.patch.object(game.g.utils, 'use_move', side_effect=RuntimeError('the engine crashed')):
            with self.assertRaises(RuntimeError):
                game.run()
        self.assertEqual((game.aborted_by, game.crashed_pid), (None, None))


class AsTheEngineTestsKnowIt(unittest.TestCase):
    """The tests of the engine build their battles through the arena's game
    (``tests.test_smart_ai._two_teams``) and play their rounds through the flow
    (``tests.battle_steps.round_of``): what they rely on is the arena's own."""

    @quiet
    def test_the_battle_has_no_generator_of_its_own_and_reports_as_every_game(self):
        from tests.fixtures import _Pinned
        game = arena.SyncGame([RandomPlayer(), RandomPlayer()])
        _teams(game, FODDER, FODDER)
        game.start()
        self.assertIs(game.g.env.rng, random)                  # the default: the module's random
        self.assertIs(game.g.env.outlet, print)
        with _Pinned(0.5):
            self.assertEqual(game.g.env.rng.uniform(0, 1), 0.5)      # a pinned default is what it draws from
        self.assertIs(game.g.env.rng, random)


class WithoutNumpy(unittest.TestCase):

    def test_the_arena_needs_no_numpy(self):
        """``ai.arena`` plays on ``ai.neural.env.BattleEnv``: that must not cost numpy, which the
        arena, the league and the strategy AIs never needed."""
        code = '\n'.join([
            "import sys",
            "sys.modules['numpy'] = None            # from now on `import numpy` raises ImportError",
            "import ai.arena, ai.smart_ai.brain, ai.genius_ai.brain",
            "from ai.neural import BattleEnv",
            "result = ai.arena.play_one(('RandomPlayer', 'RandomPlayer', 4242, 3, 17, None))",
            "print(result['reason'], result['winner'])",
        ])
        out = subprocess.check_output([sys.executable, '-W', 'ignore', '-c', code], cwd=ROOT, stderr=subprocess.STDOUT)
        last = out.decode('utf-8', 'replace').strip().splitlines()[-1]
        self.assertIn(last, ('ok 0', 'ok 1'), out.decode('utf-8', 'replace')[-600:])


if __name__ == '__main__':
    unittest.main()
