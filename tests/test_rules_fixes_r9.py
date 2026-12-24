"""Regression tests for Stage 5 rule fix R9 (pending issue 211): an Assault Vest keeps its holder from status
moves.  The engine had only the item's Sp. Def boost, so its holder chose and used status moves like any other
Pokemon; as in Showdown (``data/items.ts``, ``assaultvest``: every status move is disabled, Me First excepted)
the holder may now choose attacking moves only, and with none of them it struggles.

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r9 -v
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import legality                                                      # noqa: E402
from engine.actions import Refused, take_move                                    # noqa: E402
from engine.ids import ActionType                                                # noqa: E402

from tests.battle_steps import round_of                                          # noqa: E402
from tests.fixtures import _Pinned, _battle, _mentions, _mon, _move_action, _pivot  # noqa: E402

VEST, STATUS, ATTACK = 'Assault Vest', ('Protect', 'Growl'), ('Tackle', 'Bubble')


def _turn(g, move_a, move_b, pin=0.5):
    """One round, both sides using the move named; the round's log lines, stripped."""
    return _round(g, [_move_action(player, name) for player, name in zip(g.players, (move_a, move_b))], pin)


def _round(g, actions, pin=0.5):
    """One round with the actions given (as a seat hands them in after the engine's check); the round's lines."""
    n = len(g.log.log_text)
    with contextlib.redirect_stdout(io.StringIO()), _Pinned(pin):
        round_of(g, actions)
    return [line.strip() for line in g.log.log_text[n:] if line.strip()]


def _slot(pkm, name):
    return {'type': ActionType.Common, 'item': pkm.moves.index(name)}


def _offered(g, pid=0):
    with contextlib.redirect_stdout(io.StringIO()):
        return legality.legal(g.players[pid], g.env, g.players)


def _sdef(g, pkm):
    with contextlib.redirect_stdout(io.StringIO()):
        pkm.calc_stat(g.env)
    return pkm.Sdef


def _holder(item=VEST):
    """A Snorlax with two status moves and two attacking ones."""
    return _mon('Snorlax', item, 'Thick Fat', ['Protect', 'Tackle', 'Growl', 'Bubble'])


def _foe(*moves):
    return _mon('Magikarp', 'Leftovers', 'Swift Swim', list(moves) or ['Splash', 'Tackle', 'Flail', 'Bubble'])


class TheAssaultVestKeepsItsHolderFromStatusMoves(unittest.TestCase):
    """What the vest forbids, from the first turn on: its holder's status moves may not be chosen."""

    def test_status_moves_may_not_be_chosen_from_the_first_turn(self):
        g = _battle(_holder(), _foe())
        me = _pivot(g, 0)
        self.assertEqual(me.item, VEST)                                      # the item is in force
        self.assertEqual(legality.move_limits(me),
                         [legality.BY_AN_ITEM, None, legality.BY_AN_ITEM, None])   # Protect, Tackle, Growl, Bubble
        self.assertEqual(me.move_mask, [False, True, False, True])
        offered = _offered(g)
        self.assertEqual([(choice.may, choice.why) for choice in offered.moves],
                         [(False, legality.BY_AN_ITEM), (True, None), (False, legality.BY_AN_ITEM), (True, None)])
        self.assertFalse(offered.struggle)
        with self.assertRaises(Refused) as refused:
            take_move(g.players[0], _slot(me, 'Protect'))
        self.assertIn('cannot use Protect now', str(refused.exception))
        take_move(g.players[0], _slot(me, 'Tackle'))                         # an attacking move is taken as before

    def test_the_limit_stays_turn_after_turn_and_the_foe_is_told_nothing(self):
        """Nothing is announced: the vest is not revealed by keeping its holder from a move it never names."""
        g = _battle(_holder(), _foe())
        me = _pivot(g, 0)
        for _ in range(3):
            lines = _turn(g, 'Tackle', 'Splash')
            self.assertEqual(me.move_mask, [False, True, False, True])
        self.assertFalse(_mentions(lines, 'Assault Vest'), lines)
        self.assertTrue(_mentions(lines, 'used Tackle'), lines)

    def test_me_first_is_the_one_status_move_it_may_choose(self):
        g = _battle(_mon('Snorlax', VEST, 'Thick Fat', ['Me First', 'Protect', 'Tackle', 'Growl']), _foe())
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [True, False, True, False])           # Me First, Protect, Tackle, Growl
        self.assertEqual(legality.move_limits(me), [None, legality.BY_AN_ITEM, None, legality.BY_AN_ITEM])

    def test_with_no_attacking_move_it_struggles(self):
        g = _battle(_mon('Snorlax', VEST, 'Thick Fat', ['Protect', 'Growl', 'Toxic', 'Splash']), _foe())
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [False] * 4)
        self.assertTrue(_offered(g).struggle)
        action = _slot(me, 'Protect')                                        # handed in anyway: the check takes it as Struggle
        take_move(g.players[0], action)
        self.assertEqual(action['item']['name'], 'Struggle')
        lines = _round(g, [action, _move_action(g.players[1], 'Splash')])    # what the engine is given, then
        self.assertTrue(_mentions(lines, 'used Struggle'), lines)
        self.assertFalse(_mentions(lines, 'used Protect'), lines)

    def test_the_foe_side_sees_the_same_limits_of_its_own_holder(self):
        """The vest is asked of whoever holds it, not of a seat: the other seat's holder is kept the same way."""
        g = _battle(_foe(), _holder())
        its = _pivot(g, 1)
        self.assertEqual(its.move_mask, [False, True, False, True])
        self.assertEqual([choice.why for choice in _offered(g, 1).moves],
                         [legality.BY_AN_ITEM, None, legality.BY_AN_ITEM, None])
        with self.assertRaises(Refused):
            take_move(g.players[1], _slot(its, 'Growl'))


class WhatTheVestStillDoesAndWhenItIsNotInForce(unittest.TestCase):
    """The one rule the engine had is kept, and the new one follows the item in force."""

    def test_the_special_defense_boost_is_still_there(self):
        with_vest, without = _battle(_holder(), _foe()), _battle(_holder('Leftovers'), _foe())
        raised, plain = _sdef(with_vest, _pivot(with_vest, 0)), _sdef(without, _pivot(without, 0))
        self.assertLess(abs(raised / plain - 1.5), 0.01)                      # Sp. Def x1.5, as before
        self.assertEqual([choice.may for choice in _offered(without).moves], [True] * 4)   # and no limit without it

    def test_under_embargo_the_holder_may_choose_everything_again(self):
        """The vest's rule is the item's: while Embargo negates the item (``item_in_force`` is none) nothing is kept."""
        g = _battle(_holder(), _foe('Embargo', 'Splash', 'Tackle', 'Flail'))
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [False, True, False, True])
        _turn(g, 'Tackle', 'Embargo')
        self.assertEqual(me.vstatus['embargo'], 4)
        self.assertIsNone(me.item)                                           # the item in force: none
        self.assertEqual(me.move_mask, [True] * 4)
        self.assertEqual(legality.move_limits(me), [None] * 4)
        lines = _turn(g, 'Protect', 'Splash')                                 # and the status move goes through
        self.assertTrue(_mentions(lines, 'used Protect'), lines)
        self.assertTrue(_mentions(lines, 'protected itself'), lines)

    def test_in_a_magic_room_nothing_is_kept_either(self):
        """As under Embargo: the vest's rule is the item's own, and Magic Room negates the item."""
        g = _battle(_holder(), _foe('Magic Room', 'Splash', 'Tackle', 'Flail'))
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [False, True, False, True])
        _turn(g, 'Tackle', 'Magic Room')
        self.assertIsNone(me.item)
        self.assertEqual(me.move_mask, [True] * 4)
        self.assertEqual(legality.move_limits(me), [None] * 4)

    def test_once_the_vest_is_knocked_off_its_former_holder_is_free(self):
        g = _battle(_holder(), _foe('Knock Off', 'Splash', 'Tackle', 'Flail'))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        self.assertEqual(me.move_mask, [False, True, False, True])
        lines = _turn(g, 'Tackle', 'Knock Off')
        self.assertTrue(_mentions(lines, 'Assault Vest'), lines)              # the knock-off is what tells the vest
        self.assertIsNone(me.base_item)
        self.assertEqual(me.move_mask, [True] * 4)
        self.assertEqual(foe.base_item, 'Leftovers')                         # knocked off is gone: it is not handed over

    def test_with_trick_the_limit_follows_the_vest_to_the_other_side(self):
        """A holder cannot even give the vest away itself: Trick is a status move too.  The other side can."""
        giver = _mon('Snorlax', 'Leftovers', 'Thick Fat', ['Trick', 'Protect', 'Tackle', 'Growl'])
        g = _battle(giver, _mon('Magikarp', VEST, 'Swift Swim', ['Trick', 'Splash', 'Tackle', 'Bubble']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        self.assertEqual(me.move_mask, [True] * 4)
        self.assertEqual(foe.move_mask, [False, False, True, True])           # Trick, Splash, Tackle, Bubble
        _turn(g, 'Trick', 'Tackle')                                           # the foe is faster: it hits, then gets the vest
        self.assertEqual((me.base_item, foe.base_item), (VEST, 'Leftovers'))
        self.assertEqual(me.move_mask, [False, False, True, False])            # Trick, Protect, Tackle, Growl
        self.assertEqual(foe.move_mask, [True] * 4)

    def test_a_choice_item_still_keeps_nothing_before_its_holder_has_chosen(self):
        """The vest is asked on the line the Choice lock was asked on, and the Choice lock now carries its own
        guard: a Choice item keeps its holder from nothing until it has chosen a move, then from the others."""
        g = _battle(_holder('Choice Band'), _foe())
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [True] * 4)                            # Protect, Tackle, Growl, Bubble
        _turn(g, 'Tackle', 'Splash')
        self.assertEqual(me.choice_move, 'Tackle')
        self.assertEqual(legality.move_limits(me),
                         [legality.BY_AN_ITEM, None, legality.BY_AN_ITEM, legality.BY_AN_ITEM])
        with self.assertRaises(Refused) as refused:
            take_move(g.players[0], _slot(me, 'Protect'))
        self.assertIn('cannot use Protect now', str(refused.exception))


if __name__ == '__main__':
    unittest.main()
