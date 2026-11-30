"""Tests of the old AIs: ``lib/tool.py`` (``AlphaPlayer``) and ``lib/tool2.py`` (``BetaPlayer``).

Run from the repository root::

    python -m unittest tests.test_old_ai -v

What they guard against: both AIs scored only the moves the engine's mask allowed, but when
nothing was worth choosing they played move slot 0 without looking at the mask.  A Garchomp
locked into Outrage with a Fairy in front of it (Outrage cannot touch a Fairy) played Stealth
Rock, the engine rejected the action (``Garchomp cannot use Stealth Rock now!``) and the game
was aborted.  The same happened under Taunt, with the other moves out of PP, and after a Choice
item locked the user into a move that had nothing left to do.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lib import tool                                               # noqa: E402
from lib.const import ActionType                                   # noqa: E402
from lib.functions import allowed_move                             # noqa: E402
from lib.read_team import parse_team_sheet                         # noqa: E402
from main.player import AlphaPlayer, BetaPlayer, RandomPlayer      # noqa: E402
from ai.arena import SyncGame                                      # noqa: E402
from tests.test_engine_mold_breaker import _Pinned, _block, _mon, _pivot, _turn   # noqa: E402
from tests.test_smart_ai import _send_leads, quiet                 # noqa: E402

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


if __name__ == '__main__':
    unittest.main()
