"""Regression tests for Stage 5 rule fix R10 (pending issue 210): what a Pokemon may do at its next turn is
asked after the turn's last change, not as the end of the turn began.

A Choice item's lock, the Assault Vest's limit (R9) and Shed Shell's escape follow the item in force.  What a
Pokemon may do is kept at the end of its turn (``engine/mon.py``'s ``finish_turn``), and it used to be asked
before the stats were worked out once more: it saw the item as it was at the head of the end-of-turn stream,
where a Magic Room (counted down after the stream, in ``Env.step``) or an Embargo (counted down inside it) was
still up.  So the request that followed the last of their turns was one request late: free, where Showdown
locks (``data/conditions.ts``: ``choicelock`` is asked of ``pokemon.ignoringItem()`` at every request).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r10 -v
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
from engine.mon import add_status                                                # noqa: E402

from tests.battle_steps import round_of                                          # noqa: E402
from tests.fixtures import _Pinned, _battle, _mentions, _mon, _pivot, _team, _turn  # noqa: E402

SCARF, VEST, SHELL = 'Choice Scarf', 'Assault Vest', 'Shed Shell'


def _blk(name, item, ability, nature, evs, moves):
    """One Pokemon of the engine's team sheet format, its nature and EVs as given."""
    return '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (
        name, item, ability, evs, nature, '\n'.join('- ' + move for move in moves))


def _slot(pkm, name):
    return {'type': ActionType.Common, 'item': pkm.moves.index(name)}


def _move_action(player, name):
    return {'type': ActionType.Common, 'item': player.get_pivot().move_infos[player.get_pivot().moves.index(name)]}


def _round(g, actions, serve=None):
    """One round with the actions as a seat hands them in; the switch the engine forces inside it brings in
    the Pokemon ``serve`` names.  The round's lines, stripped."""
    n = len(g.log.log_text)
    with contextlib.redirect_stdout(io.StringIO()), _Pinned():
        round_of(g, actions, serve=serve)
    return [line.strip() for line in g.log.log_text[n:] if line.strip()]


def _offered(g, pid=0):
    with contextlib.redirect_stdout(io.StringIO()):
        return legality.legal(g.players[pid], g.env, g.players)


def _calc(g, pkm):
    with contextlib.redirect_stdout(io.StringIO()):
        pkm.calc_stat(g.env)


def _scarf_holder(foe_moves, foe='Magikarp'):
    """A Choice Scarf Yveltal (99 base Speed, x1.5) that has not chosen a move yet, against a slower one."""
    return _battle(_mon('Yveltal', SCARF, 'Dark Aura', ['Splash', 'Tackle', 'Growl', 'Taunt']),
                   _mon(foe, 'Leftovers', 'Swift Swim' if foe == 'Magikarp' else 'Psychic Surge', foe_moves))


class TheLimitsFollowTheItemBackInForce(unittest.TestCase):
    """Magic Room and Embargo each last their turn and four more; from the first request after that the item is
    in force again, and so is everything it keeps its holder from."""

    def test_the_choice_lock_is_back_at_the_first_request_after_the_room_wears_off(self):
        g = _scarf_holder(['Magic Room', 'Splash', 'Tackle', 'Growl'], foe='Tapu Lele')
        me = _pivot(g, 0)
        lines = _turn(g, 'Splash', 'Magic Room')                             # the Scarf is faster: its move comes first
        self.assertEqual(me.choice_move, 'Splash')
        for left in (4, 3, 2, 1):                                            # the Room's turns: nothing is kept
            self.assertEqual(g.env.pseudo_weather['magicroom'], left)
            self.assertIsNone(me.item)
            self.assertEqual(me.move_mask, [True] * 4)
            lines = _turn(g, 'Splash', 'Splash')
        self.assertEqual(g.env.pseudo_weather['magicroom'], 0)
        self.assertTrue(_mentions(lines, 'Magic Room wore off'), lines)
        self.assertEqual(me.item, SCARF)                                     # the item is back in force ...
        self.assertEqual(me.move_mask, [True, False, False, False])          # ... and the lock with it, at the first
        self.assertEqual(legality.move_limits(me), [None] + [legality.BY_AN_ITEM] * 3)   # request after
        with self.assertRaises(Refused) as refused:
            take_move(g.players[0], _slot(me, 'Tackle'))
        self.assertIn('cannot use Tackle now', str(refused.exception))
        take_move(g.players[0], _slot(me, 'Splash'))                         # the move it chose is taken

    def test_the_choice_lock_is_back_at_the_first_request_after_the_embargo_ends(self):
        g = _scarf_holder(['Embargo', 'Splash', 'Tackle', 'Flail'])
        me = _pivot(g, 0)
        _turn(g, 'Splash', 'Embargo')
        for left in (4, 3, 2, 1):                                            # the Embargo's turns: nothing is kept
            self.assertEqual(me.vstatus['embargo'], left)
            self.assertIsNone(me.item)
            self.assertEqual(me.move_mask, [True] * 4)
            _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.vstatus['embargo'], 0)
        self.assertEqual(me.item, SCARF)
        self.assertEqual(me.move_mask, [True, False, False, False])
        self.assertEqual(legality.move_limits(me), [None] + [legality.BY_AN_ITEM] * 3)

    def test_the_vests_limit_is_back_at_the_first_request_after_the_room_wears_off(self):
        """The vest's limit is asked on the same line (R9): under the Room the status moves may be chosen, and
        they may not again from the first request after it."""
        g = _battle(_mon('Snorlax', VEST, 'Thick Fat', ['Protect', 'Tackle', 'Growl', 'Bubble']),
                    _mon('Magikarp', 'Leftovers', 'Swift Swim', ['Magic Room', 'Splash', 'Tackle', 'Flail']))
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [False, True, False, True])
        _turn(g, 'Tackle', 'Magic Room')
        for left in (4, 3, 2, 1):
            self.assertEqual(g.env.pseudo_weather['magicroom'], left)
            self.assertEqual(me.move_mask, [True] * 4)
            lines = _turn(g, 'Protect', 'Splash')                            # the status move goes through ...
            self.assertTrue(_mentions(lines, 'used Protect'), lines)
        self.assertEqual(g.env.pseudo_weather['magicroom'], 0)
        self.assertEqual(me.item, VEST)
        self.assertEqual(me.move_mask, [False, True, False, True])           # ... and is kept again at the first
        self.assertEqual([choice.why for choice in _offered(g).moves],       # request after the Room
                         [legality.BY_AN_ITEM, None, legality.BY_AN_ITEM, None])
        with self.assertRaises(Refused) as refused:
            take_move(g.players[0], _slot(me, 'Growl'))
        self.assertIn('cannot use Growl now', str(refused.exception))

    def test_shed_shell_lets_its_holder_go_again_at_the_first_request_after_the_room_wears_off(self):
        """The shell's escape is the item's too: under the Room Shadow Tag holds its holder, and from the first
        request after the Room it does not."""
        g = _battle(_mon('Snorlax', SHELL, 'Thick Fat', ['Tackle', 'Growl', 'Protect', 'Bubble']),
                    _mon('Wobbuffet', 'Leftovers', 'Shadow Tag', ['Magic Room', 'Splash', 'Tackle', 'Flail']))
        me = _pivot(g, 0)
        self.assertTrue(me.can_switch)                                       # a Shed Shell leaves Shadow Tag
        _turn(g, 'Growl', 'Magic Room')
        for left in (4, 3, 2, 1):
            self.assertEqual(g.env.pseudo_weather['magicroom'], left)
            self.assertIsNone(me.item)
            self.assertFalse(me.can_switch)                                  # the shell is negated: held
            self.assertEqual((_offered(g).switch.may, _offered(g).switch.why), (False, 'Shadow Tag'))
            _turn(g, 'Growl', 'Splash')
        self.assertEqual(g.env.pseudo_weather['magicroom'], 0)
        self.assertEqual(me.item, SHELL)
        self.assertTrue(me.can_switch)                                       # free again, at the first request after
        self.assertEqual((_offered(g).switch.may, _offered(g).switch.why), (True, None))


class WhatDidNotChange(unittest.TestCase):
    """Guards: the rest of what ``finish_turn`` does is as it was."""

    def test_the_stats_kept_on_the_pokemon_are_still_those_of_after_the_turn(self):
        """The stats are still worked out once more after the turn's last change: what is kept on the Pokemon is
        what a fresh ``calc_stat`` says then (the item gives nothing under the Room, everything after it)."""
        g = _battle(_mon('Snorlax', 'Choice Band', 'Thick Fat', ['Tackle', 'Growl', 'Protect', 'Bubble']),
                    _mon('Magikarp', 'Leftovers', 'Swift Swim', ['Magic Room', 'Splash', 'Tackle', 'Flail']))
        me = _pivot(g, 0)
        with_band = me.Atk
        _turn(g, 'Tackle', 'Magic Room')
        self.assertIsNone(me.item)
        self.assertLess(me.Atk, with_band)                                   # no Choice Band while the Room is up
        self.assertEqual((me.Atk, me.Sdef, me.Spe), self._fresh(g, me))
        for _ in range(4):
            _turn(g, 'Tackle', 'Splash')
        self.assertEqual(g.env.pseudo_weather['magicroom'], 0)
        self.assertEqual(me.Atk, with_band)
        self.assertEqual((me.Atk, me.Sdef, me.Spe), self._fresh(g, me))

    @staticmethod
    def _fresh(g, pkm):
        _calc(g, pkm)
        return pkm.Atk, pkm.Sdef, pkm.Spe

    def test_roost_is_over_before_the_stats_are_worked_out_again(self):
        """The order inside ``finish_turn`` is: Roost is over, the stats are worked out, the limits are asked.
        A Roost used this turn is over at the end of it, as before, and the stats kept on the Pokemon are those
        worked out after that."""
        g = _battle(_mon('Zapdos', 'Leftovers', 'Static', ['Roost', 'Tackle', 'Growl', 'Bubble']),
                    _mon('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']))
        me = _pivot(g, 0)
        lines = _turn(g, 'Roost', 'Splash')
        self.assertTrue(_mentions(lines, 'used Roost'), lines)
        self.assertFalse(me.vstatus['roost'])
        self.assertEqual((me.Atk, me.Sdef, me.Spe), self._fresh(g, me))

    def test_whether_it_may_choose_is_kept_right_when_the_gas_goes_off_in_the_turns_end(self):
        """``can_gen_move`` (Truant) is asked of the ability in force, and the engine keeps that itself when a
        Neutralizing Gas comes and goes (``Env.set_neutralizing_gas`` sets ``ability`` on both pivots), so
        nothing of it is one request late.  Slaking acted with Truant in force (it is about to loaf), the foe's
        U-turn brought in a Gas holder behind that move, and the holder burns out in the end-of-turn stream: the
        flag kept says it loafs next turn.  A guard -- the same before this fix and after it."""
        g = _battle(_team(_blk('Slaking', 'Leftovers', 'Truant', 'Jolly', '252 Spe', ['Growl', 'Tackle', 'Splash', 'Protect'])),
                    _team(_blk('Crobat', 'Leftovers', 'Inner Focus', 'Adamant', '252 HP', ['U-turn', 'Splash', 'Growl', 'Tackle']),
                          _blk('Weezing-Galar', None, 'Neutralizing Gas', 'Adamant', '252 HP',
                               ['Splash', 'Tackle', 'Bubble', 'Growl'])))
        me, holder = _pivot(g, 0), g.players[1].pkms[1]
        holder.HP = 5
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(add_status(g.log, holder, g.env, g.players, 'brn', me))
        lines = _round(g, [_move_action(g.players[0], 'Growl'), _move_action(g.players[1], 'U-turn')], serve=lambda player: 1)
        self.assertEqual(g.env.neutralizing_gas, 0)                         # up behind Slaking's move, gone in its turn's end
        self.assertTrue(me.truant_loaf)                                     # it acted with Truant in force
        self.assertTrue(_mentions(lines, 'neutralizing gas wore off'), lines)
        self.assertEqual(me.ability, 'Truant')
        self.assertFalse(me.can_gen_move)                                   # the next turn it loafs: it may not choose
        lines = _turn(g, 'Splash', 'Splash')
        self.assertTrue(_mentions(lines, 'loafing'), lines)                # and it does loaf


if __name__ == '__main__':
    unittest.main()
