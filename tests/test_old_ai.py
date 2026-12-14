"""Tests of the old AIs: ``lib/tool.py`` (``AlphaPlayer``) and ``lib/tool2.py`` (``BetaPlayer``).

Run from the repository root::

    python -m unittest tests.test_old_ai -v

What they guard against: both AIs scored only the moves the engine's mask allowed, but when
nothing was worth choosing they played move slot 0 without looking at the mask.  A Garchomp
locked into Outrage with a Fairy in front of it (Outrage cannot touch a Fairy) played Stealth
Rock, the engine rejected the action (``Garchomp cannot use Stealth Rock now!``) and the game
was aborted.  The same happened under Taunt, with the other moves out of PP, and after a Choice
item locked the user into a move that had nothing left to do.

And: AlphaPlayer, asked for a switch with no counter on its bench, used to name place 0 whatever
its state (pending issue 83).  When that one had fainted -- it is the one that just went down,
as a rule -- the engine refused, and the game was aborted.
"""
import copy
import os
import random
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lib import tool                                               # noqa: E402
from lib.const import ActionType, SwitchType                       # noqa: E402
from lib.functions import allowed_move                             # noqa: E402
from lib.read_team import parse_team_sheet                         # noqa: E402
from main.player import AlphaPlayer, BetaPlayer, RandomPlayer      # noqa: E402
from ai.arena import SyncGame                                      # noqa: E402
from tests.fixtures import _Pinned, _block, _mon, _pivot, _turn                   # noqa: E402
from tests.fixtures import _send_leads, quiet                      # noqa: E402

# the Garchomp of preset team 40: Outrage is its third move, the one it could not keep to
GARCHOMP = _mon('Garchomp', 'Yache Berry', 'Rough Skin',
                ['Stealth Rock', 'Earthquake', 'Outrage', 'Swords Dance'], evs='4 HP / 252 Atk / 252 Spe', nature='Jolly')
# frail enough for that Outrage to knock it out, so the lock is set and the foe sends in another Pokemon
BLACEPHALON = _block('Blacephalon', 'Choice Scarf', 'Beast Boost', ['Mind Blown', 'Fire Blast', 'Shadow Ball', 'Calm Mind'])
TAPU_FINI = _block('Tapu Fini', 'Leftovers', 'Misty Surge', ['Taunt', "Nature's Madness", 'Moonblast', 'Defog'])
FOES = '\n\n'.join([BLACEPHALON] + [TAPU_FINI] * 5)


def _game(player_cls):
    """A battle of hand written teams, leads on the field, round 1 open; side 0 is played by ``player_cls``."""
    players = [player_cls(), RandomPlayer()]
    game = SyncGame(players)
    for player, text in zip(players, (GARCHOMP, FOES)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
    _send_leads(game)
    return game.g


def _locked_garchomp_and_a_fairy(player_cls):
    """Round 2 of a battle in which Garchomp's first Outrage knocked Blacephalon out and the foe
    answered with Tapu Fini."""
    g = _game(player_cls)
    with _Pinned():
        _turn(g, 'Outrage', 'Calm Mind')
    g.utils.check_switch(g.env, [g.players[1], g.players[0]], [{'type': ActionType.Switch, 'item': 1}, None])
    return g


class LockedMoveTests(unittest.TestCase):
    """Garchomp is locked into Outrage and a Fairy is out: the one move it may use is worth nothing,
    and it has to use it anyway."""

    def _decision(self, player_cls):
        g = _locked_garchomp_and_a_fairy(player_cls)
        me = _pivot(g, 0)
        # what the engine says: locked, only Outrage, no switching out of it
        self.assertEqual((me.lock_move, list(me.move_mask), me.can_switch), ('Outrage', [False, False, True, False], False))
        self.assertEqual(_pivot(g, 1).name, 'Tapu Fini')
        return g, g.players[0].gen_valid_action()

    @quiet
    def test_alpha_player_keeps_to_outrage(self):
        g, action = self._decision(AlphaPlayer)
        self.assertIsNotNone(action, 'the engine ended the game on an invalid action of AlphaPlayer')
        self.assertEqual((action['type'], action['item']['name']), (ActionType.Common, 'Outrage'))
        self.assertFalse(g.end)

    @quiet
    def test_beta_player_keeps_to_outrage(self):
        g, action = self._decision(BetaPlayer)
        self.assertIsNotNone(action, 'the engine ended the game on an invalid action of BetaPlayer')
        self.assertEqual((action['type'], action['item']['name']), (ActionType.Common, 'Outrage'))
        self.assertFalse(g.end)

    @quiet
    def test_this_state_leaves_alpha_player_nothing_to_choose(self):
        """The fixture keeps what made the old code fall back to slot 0: no allowed move is worth
        choosing against the Pokemon that is out, nor against the one it expects next."""
        state = _locked_garchomp_and_a_fairy(AlphaPlayer).get_state(0)
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        mask, pivot, out = mine['masks']['move'], mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']]
        expected_next, _ = tool.find_best_foe(pivot, foes['pkms'], env)
        self.assertEqual(expected_next['name'], 'Tapu Fini')
        for target in (out, expected_next):
            self.assertIsNone(tool.find_best_move(pivot, target, env, mask)[0], target['name'])
            self.assertEqual(tool.find_status_move(pivot, target, env, mask), [], target['name'])
            self.assertIsNone(tool.check_utvs(pivot, target, env, mask), target['name'])


class AllowedMoveTests(unittest.TestCase):
    """``allowed_move``: the first move the mask still allows, slot 0 when it allows none."""

    MOVES = [{'move_id': i, 'name': name}
             for i, name in enumerate(['Stealth Rock', 'Earthquake', 'Outrage', 'Swords Dance'])]

    def test_it_is_the_first_move_the_mask_allows(self):
        for mask, move_id in (([False, False, True, False], 2),        # locked into Outrage
                              ([False, True, False, False], 1),        # Taunt left one attacking move
                              ([False, False, False, True], 3),        # the others are out of PP
                              ([True] * 4, 0)):
            self.assertEqual(allowed_move(self.MOVES, mask), {'type': ActionType.Common, 'item': move_id}, mask)

    def test_it_is_slot_0_when_nothing_is_allowed(self):
        # the engine turns that into Struggle (Player.check_valid_action)
        self.assertEqual(allowed_move(self.MOVES, [False] * 4), {'type': ActionType.Common, 'item': 0})


DITTO = _block('Ditto', 'Choice Scarf', 'Imposter', ['Transform'] * 4)          # as in preset team 172
LEAD = _block('Garchomp', 'Yache Berry', 'Rough Skin', ['Stealth Rock', 'Earthquake', 'Outrage', 'Swords Dance'])
ONE_ATTACKER = '\n\n'.join([LEAD] + [DITTO] * 5)         # the lead attacks; the other five have nothing but Transform
TAPU_FINI_TEAM = '\n\n'.join([TAPU_FINI] * 6)
GHOSTS = '\n\n'.join([_block('Gengar', 'Leftovers', 'Cursed Body', ['Shadow Ball', 'Sludge Bomb', 'Focus Blast', 'Taunt'])] * 6)


def _state_of_alpha(sheet=ONE_ATTACKER):
    """What AlphaPlayer sees in a battle of hand written teams (round 1 open, the leads on the field): a deep copy
    to change as a test needs.  The foe is a Ghost: Transform, the Ditto's only move, is worth nothing against it."""
    players = [AlphaPlayer(), RandomPlayer()]
    game = SyncGame(players)
    for player, text in zip(players, (sheet, GHOSTS)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
    _send_leads(game)
    return copy.deepcopy(game.g.get_state(0))


class SwitchWithoutACounterTests(unittest.TestCase):
    """AlphaPlayer is asked for a switch and nobody on its bench is a counter: the five behind its lead are Ditto."""

    def _switch(self, state, switch_type):
        mine, foes = state['my_team'], state['foe_team']
        return tool.find_best_switch(mine['pkms'], foes['pkms'], mine['pivot'], foes['pivot'], state['env'], switch_type)

    @staticmethod
    def _counters(first, second):
        """A ``find_best_counter`` for a switch that has ``first`` against the Pokemon the foe has out and ``second``
        against the one it expects next (``find_best_switch`` asks in that order)."""
        def counter(team, target, env, except_pivot=True):
            counter.calls += 1
            return first if counter.calls % 2 else second
        counter.calls = 0
        return counter

    def test_the_fixture_leaves_alpha_player_no_counter(self):
        state = _state_of_alpha()
        mine, foes, env = state['my_team'], state['foe_team'], state['env']
        self.assertEqual((mine['pivot'], [pkm['name'] for pkm in mine['pkms']]), (0, ['Garchomp'] + ['Ditto'] * 5))
        out = foes['pkms'][foes['pivot']]
        expected_next, _ = tool.find_best_foe(mine['pkms'][0], foes['pkms'], env)
        for target in (out, expected_next):
            self.assertIsNone(tool.find_best_counter(mine['pkms'], target, env), target['name'])

    def test_after_a_faint_it_sends_in_the_first_pokemon_that_can_come_in(self):
        """The lead (place 0) went down and its place is to be filled.  It used to be named again; the engine
        refused (``Cannot switch to exhausted pokemon!``) and the game was aborted."""
        state = _state_of_alpha()
        state['my_team']['pkms'][0]['alive'] = False
        self.assertEqual(self._switch(state, SwitchType.End_turn), {'type': ActionType.Switch, 'item': 1})

    def test_made_to_give_way_inside_a_turn_it_does_not_name_the_pokemon_on_the_field(self):
        """Roar, U-turn, the Eject Button: the lead is alive and has to give way.  It used to be named."""
        self.assertEqual(self._switch(_state_of_alpha(), SwitchType.In_turn), {'type': ActionType.Switch, 'item': 1})

    def test_when_nobody_can_come_in_it_names_the_pokemon_on_the_field(self):
        """Nobody left but the one on the field: there is nothing to hand in that the engine takes (a side with one
        Pokemon is not asked to switch), and, as RandomPlayer does then, that one is named."""
        state = _state_of_alpha()
        for pkm in state['my_team']['pkms'][1:]:
            pkm['alive'] = False
        self.assertEqual(self._switch(state, SwitchType.In_turn), {'type': ActionType.Switch, 'item': 0})

    def test_a_common_switch_with_no_counter_does_not_fail(self):
        """It used to fail on ``None['id']``."""
        self.assertEqual(self._switch(_state_of_alpha(), SwitchType.Common), {'type': ActionType.Switch, 'item': 1})

    def test_a_switch_with_both_candidates_keeps_its_shares(self):
        """With a candidate on both sides nothing changes: a common switch takes the counter to the Pokemon out
        with 0.7 and the counter to the one expected next with 0.3, a forced switch takes whichever there is."""
        state = _state_of_alpha()
        mine = state['my_team']['pkms']
        first, second, both = mine[1], mine[2], []
        with mock.patch.object(tool, 'find_best_counter', self._counters(first, second)):
            for seed in range(200):
                random.seed(seed)
                got = self._switch(state, SwitchType.Common)['item']
                random.seed(seed)
                self.assertEqual(got, random.choices([first, second], [0.7, 0.3])[0]['id'])
                both.append(got)
            for kind in (SwitchType.End_turn, SwitchType.In_turn):      # a forced switch takes the counter to the Pokemon out
                self.assertEqual(self._switch(state, kind), {'type': ActionType.Switch, 'item': 1})
        self.assertGreater(both.count(1), both.count(2))       # 0.7 against 0.3: each seed decided as above
        with mock.patch.object(tool, 'find_best_counter', self._counters(None, second)):
            self.assertEqual(self._switch(state, SwitchType.End_turn), {'type': ActionType.Switch, 'item': 2})
            self.assertEqual(self._switch(state, SwitchType.In_turn), {'type': ActionType.Switch, 'item': 2})

    def test_a_common_switch_with_one_candidate_takes_it(self):
        """Only one of the two counters is there.  It used to be drawn with its share against nothing, and to fail
        when nothing was drawn."""
        state = _state_of_alpha()
        first, second = state['my_team']['pkms'][1], state['my_team']['pkms'][2]
        for counters, place in ((self._counters(first, None), 1), (self._counters(None, second), 2)):
            with mock.patch.object(tool, 'find_best_counter', counters):
                for seed in range(20):
                    random.seed(seed)
                    self.assertEqual(self._switch(state, SwitchType.Common), {'type': ActionType.Switch, 'item': place})


class GamesThatWereAbortedTests(unittest.TestCase):
    """Games AlphaPlayer against itself through the training environment (preset teams) that were aborted on ``master``
    before the fix of pending issue 83: AlphaPlayer had to send in a Pokemon, had no counter on its bench, and named a
    place that could not come in -- three times the one that had just gone down, once the one on the field.  The engine
    refused, and the game was aborted at the round named here.  Four are of a record of 2,000 such games; the other two
    were the fixed scenarios ``aborted`` and ``aborted_replacement`` of the equivalence tool.  Now each is played to
    its end.

    The games take other paths since Alpha rates a move through the engine's queries (stage 3 of the architecture
    refactor), and other paths again since a seat is told of the other side only what the information contract leaves
    (the close-out of stage 3): so they are played twice.  With the scoring Alpha had when they were recorded
    (``tests/old_ai_scoring.py``, verbatim) five of the six still go through the very situation and past the round each
    was aborted in, and are checked to; the sixth (``ANOTHER_PATH``) ends in round 27 with that scoring now, twenty
    rounds short of the one it was aborted in, and is checked to end without an abort only.  With the scoring of today
    the games take other paths since #58 (three of the six end before that round), so each is only checked to end
    without an abort."""

    JOBS = ((602309627, 463, 488, 0, 23), (73104308, 289, 273, 0, 35), (73104308, 273, 289, 1, 63), (484965265, 315, 330, 1, 23),
            (1, 321, 351, 0, 20), (786918579, 330, 179, 0, 47))
    # (the seed of the game, the two preset teams, the side that was aborted, the round it was)
    ANOTHER_PATH = ((602309627, 463, 488), (73104308, 273, 289))
    # of JOBS, (the seed, the two teams): with the scoring as recorded the game ends cleanly before the round it was
    # aborted in (under stage 5 R2 Gen 7 rolls: 602309627 ends in round 21, 73104308/273/289 in round 51)

    def test_they_are_played_to_their_end(self):
        from ai.neural.record import play_quietly
        from tests import old_ai_scoring
        state = random.getstate()
        try:
            as_recorded = mock.patch.multiple(tool, calc_dmg=old_ai_scoring.calc_dmg, check_useful=old_ai_scoring.check_useful)
            with as_recorded:
                for seed, team_a, team_b, side, aborted_in in self.JOBS:
                    game = play_quietly(('AlphaPlayer', 'AlphaPlayer', seed, team_a, team_b, None))
                    self.assertIn(game['outcome'], ('decided', 'timeout'), (seed, team_a, team_b, game['outcome'], game['rounds']))
                    self.assertIsNone(game['aborted_by'], (seed, team_a, team_b, side, aborted_in))
                    if (seed, team_a, team_b) not in self.ANOTHER_PATH:
                        self.assertGreater(game['rounds'], aborted_in, (seed, team_a, team_b, game['rounds'], aborted_in))
            for seed, team_a, team_b, side, aborted_in in self.JOBS:
                game = play_quietly(('AlphaPlayer', 'AlphaPlayer', seed, team_a, team_b, None))
                self.assertIn(game['outcome'], ('decided', 'timeout'), (seed, team_a, team_b, game['outcome'], game['rounds']))
                self.assertIsNone(game['aborted_by'], (seed, team_a, team_b, side, aborted_in))
        finally:
            random.setstate(state)


if __name__ == '__main__':
    unittest.main()
