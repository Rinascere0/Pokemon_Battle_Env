"""Tests of the battle loops of the tests (``tests/battle_steps.py``): the bound that ends a battle which never ends.

Run from the repository root::

    python -m unittest tests.test_battle_steps -v

A loop over a battle that ends yields once for each of its requests.  A battle that is still going at the
bound fails the test with what it was doing; it is never taken for a battle that ended.  The bound is
measured against the longest kind of battle there is: one that runs out of the environment's rounds.

``round_of`` plays one round of the engine's ``Game`` for a test.  It is held to the arena: with the same
teams, the same actions and the same answers, the round it plays is the round the arena plays (the seats
asked for everything the flow requests, as in a battle of the arena).
"""
import os
import random
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import ai.arena as arena                                                     # noqa: E402
from ai.neural import DECIDED, TIMEOUT, TURN, BattleEnv, EnvPlayer                   # noqa: E402

from engine.ids import ActionType
from ui.display import names as GAME_NAMES


from data.teams import parse_team_sheet

from ai.players import RandomPlayer # noqa: E402
import tests.test_engine_turn as flow_tests                                  # noqa: E402
from tests.battle_steps import LIMIT, asking, requests, round_of             # noqa: E402
from tests.fixtures import _Pinned                                           # noqa: E402
from tests.fixtures import _two_teams, quiet                                 # noqa: E402

STALLED = (71, 71)        # with seed 13 a battle runs out of rounds (old 68/150 ended early once Struggle #36 recoiled): 334 requests
STUCK_MESSAGE = ('the battle is not over after 25 requests: round 17 of at most 300, where it has been for the last 25 '
                 'requests; a turn request to seats (0, 1) is pending; the last 200 requests were turn 200; the last step '
                 'told 3 events (move 2, damage 1)')


def _random(env, rng):
    """One request of a battle on random legal actions."""
    env.step({pid: env.random_action(pid, rng) for pid in env.to_act}, in_turn=lambda e, pid: e.random_action(pid, rng))


def _stuck():
    """A battle stuck where a mutation of the flow leaves it: the round does not move and the same request is asked again."""
    return types.SimpleNamespace(
        done=False, kind=TURN, to_act=(0, 1), max_rounds=300, game=types.SimpleNamespace(Round=17),
        trace=[(TURN, {0: 1, 1: 2})] * 300, events=[(0, 'move', None, 0, 0), (1, 'damage', None, 12, 0), (0, 'move', None, 0, 0)])


def _sheet(species, item, ability, moves, times=6):
    """A team of alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: 252 HP\nAdamant Nature\n%s' % (species, item, ability, '\n'.join('- ' + m for m in moves))
    return '\n\n'.join(block for _ in range(times))


GYARADOS = _sheet('Gyarados', 'Leftovers', 'Intimidate', ['Waterfall', 'Crunch', 'Ice Fang', 'Earthquake'])
MAGIKARP = _sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bounce'])


class ABattleThatEnds(unittest.TestCase):
    def test_it_yields_once_for_each_request_and_stops_where_the_battle_does(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((1, 2), 0)
        rng, stepped = random.Random(0), 0
        for _ in requests(env):
            _random(env, rng)
            stepped += 1
        self.assertTrue(env.done)
        self.assertEqual(stepped, len(env.trace))            # every request the battle asked is in its trace
        self.assertEqual(list(requests(env)), [])            # a battle that is over: nothing is stepped

    def test_the_longest_battle_there_is_stays_far_under_the_bound(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset(STALLED, 13)
        rng = random.Random(13)
        for _ in requests(env):
            _random(env, rng)
        # the residual order decides this stall earlier now (the round limit was 301 before): the game
        # comes out at round 243, and the trace stays far under the bound all the same
        self.assertEqual((env.outcome, env.game.Round), (DECIDED, 243))
        self.assertLess(len(env.trace), LIMIT // 4)

    def test_two_battles_stepped_in_turn_keep_a_count_each(self):
        envs = [BattleEnv([EnvPlayer(), EnvPlayer()]).reset(teams, seed) for seed, teams in enumerate(((1, 2), (3, 5)))]
        rngs, runs = [random.Random(5), random.Random(6)], [requests(env) for env in envs]
        while any(not env.done for env in envs):
            for env, rng, run in zip(envs, rngs, runs):
                if not env.done:
                    next(run)
                    _random(env, rng)
        self.assertTrue(all(env.done for env in envs))

    def test_a_flow_is_answered_until_its_battle_is_over(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((GYARADOS, MAGIKARP), 1)
        env.flow.stop_between_rounds = False
        answered = 0
        for _ in asking(env.flow):
            flow_tests._submit(env.flow, flow_tests.Plan({}))
            answered += 1
        self.assertIsNone(env.flow.pending)
        self.assertGreater(answered, 0)
        self.assertEqual(env.log.loser, env.players[1].name)     # the Magikarp side


class ABattleThatNeverEnds(unittest.TestCase):
    """A battle that never ends is a stub: so these loops carry a bound of their own, and a helper whose bound is
    broken fails here instead of turning for ever."""

    def _until_it_fails(self, loop, bound):
        made = []
        with self.assertRaises(AssertionError) as caught:
            for _ in loop:
                made.append(1)
                self.assertLessEqual(len(made), bound, 'the loop went on past its bound')
        return made, str(caught.exception)

    def test_the_loop_fails_at_the_bound_and_says_what_the_battle_was_doing(self):
        made, message = self._until_it_fails(requests(_stuck(), limit=25), 25)
        self.assertEqual(len(made), 25)                        # every request before the bound was made
        self.assertEqual(message, STUCK_MESSAGE)

    def test_with_the_bound_the_tests_play_with_the_words_are_the_same(self):
        _, message = self._until_it_fails(requests(_stuck()), LIMIT)
        self.assertEqual(message, STUCK_MESSAGE.replace('after 25 requests', 'after %d requests' % LIMIT)
                         .replace('for the last 25 ', 'for the last %d ' % LIMIT))

    def test_a_battle_that_is_over_from_the_start_is_not_stepped_at_all(self):
        done = types.SimpleNamespace(done=True)
        self.assertEqual(list(requests(done)), [])

    def test_a_flow_that_still_asks_fails_the_same_way(self):
        flow = types.SimpleNamespace(game=types.SimpleNamespace(Round=3), pending=types.SimpleNamespace(kind=TURN, seats=(1,)))
        made, message = self._until_it_fails(asking(flow, limit=5), 5)
        self.assertEqual(len(made), 5)
        self.assertEqual(message, 'the battle still waits after 5 requests: round 3, where it has been for the '
                                  'last 5 requests; a turn request to seats (1,) is pending')

    def test_a_flow_whose_battle_is_over_is_not_stepped(self):
        self.assertEqual(list(asking(types.SimpleNamespace(game=None, pending=None))), [])


class _Scripted(RandomPlayer):
    """A seat that does what it is told, in order: what ``gen_action`` returns is its next action of a turn; any
    switch it is asked for (a replacement, one the engine forces) brings in the next place of ``switches``."""

    def __init__(self, turns, switches):
        RandomPlayer.__init__(self)
        self.turns, self.switches = list(turns), list(switches)

    def gen_action(self):
        return dict(self.turns.pop(0))

    def gen_switch(self, switch_type):
        return {'type': ActionType.Switch, 'item': self.switches.pop(0)}


def _stood(game):
    """What the rounds so far left on ``game``: the round, who is on the field, and of every Pokemon its HP, its
    status and whether it is alive."""
    return (game.Round, [player.pivot for player in game.players],
            [[(pkm.HP, pkm.status, pkm.alive) for pkm in player.pkms] for player in game.players])


def _told(game):
    """What the battle told so far."""
    return [line.strip() for line in game.log.log_text if line.strip()]


def _lost_of(game):
    """How many Pokemon fainted on each side."""
    return [player.alive.count(False) for player in game.players]

def _move(number):
    """The action of using the move number ``number`` of the Pokemon on the field, as a seat of the arena hands it in
    (what its check makes of it is the move itself)."""
    return {'type': ActionType.Common, 'item': number}


def _moves_of(game, numbers):
    """The actions of both seats using the move number ``numbers[pid]`` of the Pokemon on the field: the moves
    themselves, as the tests of the engine hand them in."""
    return [{'type': ActionType.Common, 'item': game.players[pid].get_pivot().move_infos[number]} for pid, number in enumerate(numbers)]


U_TURN, ICE_SHARD, SPLASH, TACKLE = _move(0), _move(1), _move(0), _move(1)       # of BREAKER, of SWEEPER, of FODDER
LEADS = [{'type': ActionType.Switch, 'item': 0}] * 2


def _to(place):
    return lambda player: place


def _at_half(game):
    """Seat 1's active Pokemon is just above half its HP: the next hit takes it out."""
    lead = game.players[1].get_pivot()
    lead.HP = lead.maxHP // 2 + 1


def _one_left_at_half(game):
    """Seat 1 has its active Pokemon left alone, just above half its HP: the next knockout ends the battle."""
    player = game.players[1]
    for pkm in player.pkms[1:]:
        pkm.HP, pkm.alive = 0, False
    player.alive[1:] = [False] * 5
    _at_half(game)


class ARoundOfTheEnginesGame(unittest.TestCase):
    """``round_of`` plays one round of the engine's ``Game`` as the arena plays one.  The tests of the engine used
    to play a turn by ``Utils.step_turn``, a switch inside it by a call back, and to write the end of the turn
    by hand.  Here the same teams, actions and answers go to a ``Game`` played by ``round_of`` and to a battle
    of the arena whose seats are scripted the same way: what the round leaves must be the same."""

    @staticmethod
    def _by_hand(sheet_a, sheet_b, moves, before=None, **answers):
        """One round of the engine's ``Game``, played by ``round_of``: both sides use the move number
        ``moves[pid]`` (``before``: what a test does to the battle first)."""
        with _Pinned():
            game = _two_teams(sheet_a, sheet_b).g
            if before is not None:
                before(game)
            flow = round_of(game, _moves_of(game, moves), **answers)
        return game, flow

    @staticmethod
    def _by_the_arena(sheet_a, sheet_b, turns, switches, before=None):
        """One round of a battle of the arena, the same teams and actions: the seats are asked for the actions
        of the turn, then for every switch the engine forces inside it and every replacement after a faint."""
        with _Pinned():
            game = arena.SyncGame([_Scripted([turn], list(places)) for turn, places in zip(turns, switches)])
            for player, text in zip(game.g.players, (sheet_a, sheet_b)):
                player.load_team(parse_team_sheet(text))
                for pkm in player.pkms:
                    pkm.calc_stat(game.g.env)
                player.set_team = lambda: None                     # the teams are in place
            game.start(LEADS)
            if before is not None:
                before(game.g)
            while True:
                game._decide()
                if game.battle.done or game.battle.kind == TURN:
                    return game

    def assert_the_same(self, by_hand, by_arena):
        """The same battle after the round.  The arena's flow opens the next round where ``round_of`` stops: one
        line more in its log when the battle goes on."""
        game, flow = by_hand
        self.assertEqual(_stood(game), _stood(by_arena.g))
        self.assertEqual(_told(by_arena.g), _told(game) + ([] if flow.done else ['Round %d' % game.Round]))
        self.assertEqual((flow.done, flow.pending), (by_arena.battle.done, None))

    @quiet
    def test_a_switch_inside_the_turn_and_a_replacement_are_the_arenas(self):
        """The Magikarp that leads is just above half its HP: Haxorus' U-turn knocks it out.  Haxorus gives way to
        the next of its bench (a switch the engine forces inside the turn) and the other side sends in its next
        Magikarp.  Said by the test, and said by nobody (the first of the bench comes in): the round the arena
        plays with the same answers."""
        by_arena = self._by_the_arena(flow_tests.BREAKER, flow_tests.FODDER, (U_TURN, SPLASH), ([1], [1]), _at_half)
        said = self._by_hand(flow_tests.BREAKER, flow_tests.FODDER, (0, 0), _at_half, serve=_to(1), send_in=_to(1))
        self.assert_the_same(said, by_arena)
        unsaid = self._by_hand(flow_tests.BREAKER, flow_tests.FODDER, (0, 0), _at_half)
        self.assert_the_same(unsaid, by_arena)
        self.assertEqual((unsaid[0].Round, [player.pivot for player in unsaid[0].players], _lost_of(unsaid[0])),
                         (2, [1, 1], [0, 1]))
        other = self._by_the_arena(flow_tests.BREAKER, flow_tests.FODDER, (U_TURN, SPLASH), ([1], [2]), _at_half)
        named = self._by_hand(flow_tests.BREAKER, flow_tests.FODDER, (0, 0), _at_half, send_in=_to(2))
        self.assert_the_same(named, other)                        # the third Magikarp: the one the test names
        self.assertEqual([player.pivot for player in named[0].players], [1, 2])

    @quiet
    def test_a_switch_inside_the_turn_can_be_declined(self):
        """The test says nobody switches: the U-turn user stays where it is and the round goes on to its end."""
        game, flow = self._by_hand(flow_tests.BREAKER, flow_tests.FODDER, (0, 0), serve=_to(None))
        self.assertEqual((flow.done, flow.pending, game.Round), (False, None, 2))
        self.assertEqual(([player.pivot for player in game.players], _lost_of(game)), ([0, 0], [0, 0]))
        self.assertTrue(any('used U-turn' in line for line in _told(game)))

    @quiet
    def test_emergency_exit_is_asked_for_inside_the_turn(self):
        """Golisopod is hit below half by Ice Shard: it gives way, to the Pokemon the test names, as the arena's
        seat names it."""
        def below_half(game):
            golisopod = game.players[1].get_pivot()
            golisopod.HP = golisopod.maxHP // 2 + 1

        by_arena = self._by_the_arena(flow_tests.SWEEPER, flow_tests.ESCAPER, (ICE_SHARD, SPLASH), ([], [2]), below_half)
        by_hand = self._by_hand(flow_tests.SWEEPER, flow_tests.ESCAPER, (1, 0), below_half, serve=_to(2))
        self.assert_the_same(by_hand, by_arena)
        self.assertEqual([player.pivot for player in by_hand[0].players], [0, 2])
        self.assertEqual(_lost_of(by_hand[0]), [0, 0])             # nobody fainted

    @quiet
    def test_the_round_that_ends_the_battle(self):
        """The last Pokemon of a side faints: the round is over and so is the battle; nothing is asked for."""
        by_arena = self._by_the_arena(flow_tests.BREAKER, flow_tests.FODDER, (U_TURN, SPLASH), ([1], []),
                                      _one_left_at_half)
        by_hand = self._by_hand(flow_tests.BREAKER, flow_tests.FODDER, (0, 0), _one_left_at_half, serve=_to(1))
        self.assert_the_same(by_hand, by_arena)
        self.assertTrue(by_hand[1].done)

    @quiet
    def test_the_round_over_the_flow_asks_for_nothing(self):
        """The flow stops with the round: the next one is the next call's, and it plays it from where the battle
        stands."""
        game, flow = self._by_hand(flow_tests.FODDER, flow_tests.FODDER, (0, 0))
        self.assertEqual((flow.done, flow.pending, game.Round), (False, None, 2))
        flow = round_of(game, _moves_of(game, (0, 0)))
        self.assertEqual((flow.done, flow.pending, game.Round), (False, None, 3))

    @quiet
    def test_the_end_of_the_turn_goes_by_speed(self):
        """Both sides are hurt and both hold Leftovers: the end of the turn heals the faster one first -- one
        stream over the field in speed order (the official order, the user's word 2026-12-22; it used to heal
        seat 0 first, seat by seat).  The Gyarados of seat 1 is a point faster than the Magikarp of seat 0:
        no coin is drawn, and the slower seat's heal comes second."""
        by_arena = self._by_the_arena(MAGIKARP, GYARADOS, (TACKLE, TACKLE), ([], []))
        by_hand = self._by_hand(MAGIKARP, GYARADOS, (1, 1))
        self.assert_the_same(by_hand, by_arena)
        heals = [line for line in _told(by_hand[0]) if 'Leftovers' in line]
        self.assertEqual([line.split("'s ")[0] for line in heals], list(reversed(GAME_NAMES)))   # the fast one first


if __name__ == '__main__':
    unittest.main()
