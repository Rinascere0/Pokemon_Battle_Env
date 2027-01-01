"""Regression tests for Stage 5 rule fixes R8 (the end of the turn: the official residual order -- one
stream over the field in speed order, not one whole sequence per seat -- and a Magic Guard that says
nothing for the damage it never takes).

Run from the repository root::

    python -m unittest tests.test_rules_fixes_r8 -v
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.effects.attack import apply_recoil                              # noqa: E402
from engine.mon import add_status, damage                                   # noqa: E402
from engine.rules.moves_settle import crash_on_miss                         # noqa: E402

from tests.battle_steps import round_of                                     # noqa: E402
from tests.fixtures import (                                                # noqa: E402
    _Pinned, _battle, _mentions, _mon, _move_action, _pivot,
)


def _turn(g, move_a, move_b, pin=0.5):
    """One round, both sides using the move named; the round's log lines, stripped."""
    n = len(g.log.log_text)
    with contextlib.redirect_stdout(io.StringIO()), _Pinned(pin):
        round_of(g, [_move_action(player, name) for player, name in zip(g.players, (move_a, move_b))])
    return [line.strip() for line in g.log.log_text[n:] if line.strip()]


def _first(lines, part):
    """The index of the first line that says ``part``, or -1."""
    return next((i for i, line in enumerate(lines) if part in line), -1)


def _sceptile():
    """A fast poisoned-to-be Sceptile (120 base Speed, nothing else of its own)."""
    return _mon('Sceptile', 'White Herb', 'Overgrow', ['Toxic', 'Splash', 'Protect', 'Bulk Up'])


def _reuniclus():
    """A slow Reuniclus with Magic Guard (55 base Speed against the Sceptile's 120)."""
    return _mon('Reuniclus', 'Leftovers', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic'])


class TheResidualStream(unittest.TestCase):
    """The end of the turn runs as one official stream over the field, not one sequence per seat."""

    def test_the_weather_is_judged_first_and_in_speed_order(self):
        """The user's round: a sandstorm up, my faster Sceptile poisoned, the slower Reuniclus behind a
        Magic Guard with Leftovers.  The stream now goes: the weather (my buffet first -- I am faster),
        the Leftovers, then my poison tick; and the Reuniclus says nothing of the sandstorm, losing
        nothing to it."""
        g = _battle(_sceptile(), _reuniclus())
        me, foe = _pivot(g, 0), _pivot(g, 1)
        with contextlib.redirect_stdout(io.StringIO()), _Pinned():
            add_status(g.log, me, g.env, g.players, 'tox', foe)          # I carry the toxic counter
            foe.HP -= 60                                                 # the Leftovers will have work
            g.env.set_weather('Sandstorm', None, g.log)                  # a sandstorm is up
        lines = _turn(g, 'Splash', 'Splash')
        sand = _first(lines, 'was buffeted by sandstorm')
        left = _first(lines, 'restored HP with Leftovers.')
        psn = _first(lines, "hurt by it's posion")
        self.assertGreater(sand, -1, lines)
        self.assertLess(sand, left, lines)                               # the weather before the heals
        self.assertLess(left, psn, lines)                                # the heals before the status
        self.assertEqual(sum('buffeted by sandstorm' in line for line in lines), 1, lines)
        self.assertFalse(_mentions(lines, 'Reuniclus was buffeted'))     # no line for a damage it never took
        self.assertGreater(foe.HP, foe.maxHP - 60)                       # mended, never buffeted

    def test_hail_is_kept_off_a_magic_guard_too(self):
        """The other weather's buffet: the Sceptile is told of it and pays, the Reuniclus neither."""
        g = _battle(_sceptile(), _reuniclus())
        me, foe = _pivot(g, 0), _pivot(g, 1)
        before_me, before_foe = me.HP, foe.HP
        with contextlib.redirect_stdout(io.StringIO()), _Pinned():
            g.env.set_weather('hail', None, g.log)
        lines = _turn(g, 'Splash', 'Splash')
        self.assertTrue(_mentions(lines, "Sceptile was buffeted by hail"), lines)
        self.assertFalse(_mentions(lines, 'Reuniclus was buffeted'), lines)
        self.assertLess(me.HP, before_me)
        self.assertEqual(foe.HP, before_foe)

    def test_the_wish_mends_before_the_status_damage(self):
        """Order 4 ahead of order 9: a poisoned, nearly-fainted seat whose Wish comes due survives the
        round -- the Wish used to land only after everything, including the faint judgment."""
        g = _battle(_mon('Snorlax', 'White Herb', 'Thick Fat', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                    _mon('Sceptile', 'White Herb', 'Overgrow', ['Toxic', 'Splash', 'Protect', 'Bulk Up']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        with contextlib.redirect_stdout(io.StringIO()), _Pinned():
            add_status(g.log, me, g.env, g.players, 'tox', foe)          # the tick (order 9) would finish me
            me.HP = 5
            g.env.get_slotcond(me)['Wish'] = {'turn': 1, 'val': 999}     # the Wish comes due now (order 4)
        lines = _turn(g, 'Splash', 'Splash')
        wish = _first(lines, 'A wish came true')
        psn = _first(lines, "hurt by it's posion")
        self.assertGreater(wish, -1, lines)
        self.assertLess(wish, psn, lines)
        self.assertGreater(me.HP, 0)                                     # mended in time, alive

    def test_the_delayed_strike_lands_ahead_of_the_heals(self):
        """Order 3 ahead of order 5: the Future Sight that comes due this round strikes before the
        target of the other side mends with its Leftovers (the strike used to land after everything)."""
        g = _battle(_sceptile(), _reuniclus())
        me, foe = _pivot(g, 0), _pivot(g, 1)
        foe.HP -= 40
        with contextlib.redirect_stdout(io.StringIO()):
            g.env.get_slotcond(me)['future'] = {'turn': 1, 'move': 'Future Sight', 'user_pid': 1, 'user_id': 0}
        lines = _turn(g, 'Splash', 'Splash')
        future = _first(lines, 'took the Future Sight')
        left = _first(lines, 'restored HP with Leftovers.')
        self.assertGreater(future, -1, lines)
        self.assertLess(future, left, lines)


class MagicGuardStaysSilent(unittest.TestCase):
    """A Magic Guard keeps every indirect damage off and says nothing of it: the lines used to be told
    for damage the funnel kept off (the user's word 2026-12-22: Reuniclus must not be buffeted at all)."""

    def test_the_tolls_keep_off_and_say_nothing(self):
        cases = (
            ('poison', lambda g, f, m: add_status(g.log, f, g.env, g.players, 'psn', m), "hurt by it's posion"),
            ('burn', lambda g, f, m: add_status(g.log, f, g.env, g.players, 'brn', m), "hurt by it's burn"),
            ('nightmare', lambda g, f, m: (setattr(f, 'status', 'slp'), f.vstatus.__setitem__('nightmare', 1)),
             'tortured by nightmare'),
            ('curse', lambda g, f, m: f.vstatus.__setitem__('curse', 1), 'afflicted by the curse'),
            ('binding', lambda g, f, m: (f.vstatus.__setitem__('partiallytrapped', 1), setattr(f, 'trap_user', m),
                                         setattr(f, 'trap_move', 'Wrap')), 'hurt by Wrap'),
        )
        for name, setup, part in cases:
            with self.subTest(name):
                g = _battle(_mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                            _mon('Reuniclus', 'White Herb', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic']))
                f = _pivot(g, 1)
                before = f.HP
                with contextlib.redirect_stdout(io.StringIO()), _Pinned():
                    setup(g, f, _pivot(g, 0))
                lines = _turn(g, 'Splash', 'Splash')
                self.assertFalse(any(part in line and 'Reuniclus' in line for line in lines), (name, lines))
                self.assertEqual(f.HP, before, name)

    def test_the_toxic_counter_still_rises_under_magic_guard(self):
        g = _battle(_mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                    _mon('Reuniclus', 'White Herb', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic']))
        f = _pivot(g, 1)
        with contextlib.redirect_stdout(io.StringIO()), _Pinned():
            add_status(g.log, f, g.env, g.players, 'tox', _pivot(g, 0))
        self.assertEqual(f.status_turn, 1)
        lines = _turn(g, 'Splash', 'Splash')
        self.assertEqual(f.status_turn, 2)                               # the counter rises though nothing hurts
        self.assertEqual(f.HP, f.maxHP)
        self.assertFalse(_mentions(lines, 'posion'))

    def test_the_seeder_of_a_magic_guard_feeds_on_nothing(self):
        """Leech Seed: the damage is kept off and, with it, the seeder's meal (Showdown's ``if (damage)``)."""
        g = _battle(_mon('Reuniclus', 'White Herb', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic']),
                    _mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.vstatus['leechseed'] = 1
        before_me, before_foe = me.HP, foe.HP
        lines = _turn(g, 'Splash', 'Splash')
        self.assertFalse(_mentions(lines, 'sapped by leech seed'))
        self.assertEqual(me.HP, before_me)
        self.assertEqual(foe.HP, before_foe)

    def test_recoil_keeps_off_but_struggle_recoil_lands(self):
        """Regular recoil is indirect damage (Showdown's ``battle.damage`` with the recoil effect → the
        Damage event → Magic Guard); the Struggle's toll is dealt by ``directDamage`` there and lands
        here too -- the reference is the one case the funnel must not keep off."""
        g = _battle(_mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                    _mon('Reuniclus', 'White Herb', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic']))
        user = _pivot(g, 1)
        before = user.HP
        with contextlib.redirect_stdout(io.StringIO()), _Pinned():
            told = len(g.log.log_text)
            apply_recoil(g.log, user, g.env, g.players, {'name': 'Brave Bird', 'recoil': [1, 3]}, 90, damage=damage)
            self.assertEqual(user.HP, before)                            # kept off
            self.assertFalse(_mentions(g.log.log_text[told:], 'recoil'), g.log.log_text[told:])   # and nothing told
            apply_recoil(g.log, user, g.env, g.players, {'name': 'Struggle', 'struggleRecoil': True}, 0, damage=damage)
            self.assertEqual(user.maxHP - user.HP, max(1, round(user.maxHP / 4)))  # lands

    def test_the_crash_of_a_missed_jump_keeps_off(self):
        """Jump Kick and High Jump Kick missing: the crash is dealt as a condition's damage in Showdown (the
        Damage event, which a Magic Guard keeps off; Bulbapedia lists the crash damage), so nothing is
        lost and nothing is told -- the miss itself is the other handler's."""
        g = _battle(_mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                    _mon('Reuniclus', 'White Herb', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic']))
        user = _pivot(g, 1)
        before = user.HP
        with contextlib.redirect_stdout(io.StringIO()):
            told = len(g.log.log_text)
            crash_on_miss(g.log, user, g.env, g.players, damage)
        self.assertEqual(user.HP, before)
        self.assertFalse(_mentions(g.log.log_text[told:], 'dropped to the ground'), g.log.log_text[told:])

    def test_the_confusion_self_hit_lands_too(self):
        """The one other toll that keeps its course: the self-hit in confusion is dealt as a move's damage
        (Showdown's ``confused`` condition is of the Move kind; Bulbapedia: Magic Guard "does not prevent
        confusion damage"), so it is told and it lands -- the line and the HP were kept off once in R8."""
        g = _battle(_mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                    _mon('Reuniclus', 'White Herb', 'Magic Guard', ['Splash', 'Psyshock', 'Protect', 'Toxic']))
        f = _pivot(g, 1)
        before = f.HP
        f.vstatus['confusion'] = 4
        lines = _turn(g, 'Splash', 'Splash', pin=0.2)                    # 0.2 < 1/3: it hurts itself
        self.assertTrue(any('Reuniclus' in line and 'hit itself in confusion' in line for line in lines), lines)
        self.assertLess(f.HP, before, lines)

    def test_shed_skin_cures_after_the_poison_toll(self):
        """Shed Skin moved from the head of the end of the turn to the free end (Showdown gives it no
        order): the poison tick lands first, then the cure."""
        g = _battle(_mon('Snorlax', 'White Herb', 'Shed Skin', ['Splash', 'Tackle', 'Flail', 'Bubble']),
                    _mon('Magikarp', 'White Herb', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble']))
        me = _pivot(g, 0)
        with contextlib.redirect_stdout(io.StringIO()):
            add_status(g.log, me, g.env, g.players, 'psn', _pivot(g, 1))
        lines = _turn(g, 'Splash', 'Splash', pin=0.2)                    # 0.2 < 1/3: Shed Skin cures
        self.assertIsNone(me.status, lines)                              # cured, at the end
        self.assertGreaterEqual(me.maxHP - me.HP, me.maxHP // 8 - 1)     # the toll landed before the cure
        self.assertTrue(_mentions(lines, "hurt by it's posion"))


class TheChoiceLockFollowsTheItemInForce(unittest.TestCase):
    """A behaviour that came with the last fix of R8, not declared there and first seen by the post-merge audit
    (2026-12-24, ``engine_random`` game 701).  The head of the end-of-turn stream asks both pivots' stats once more,
    and asking them keeps ``item`` = the item in force; legality's Choice lock (``move_limits``) reads that, so it now
    sees the item as it is when the next turn is asked for, not as it was when the Pokemon last moved.  Before, a
    Choice item's holder stayed locked for the first request made under a Magic Room that came up behind its move.
    While the item is negated no request is locked, as in Showdown (``choicelock`` lets a move through while the item
    is being ignored).  The one request that follows the Room's last turn was still free on this engine until rule
    fix R10 (pending issue 210); ``tests/test_rules_fixes_r10.py`` holds that it is locked, so nothing of it
    is asserted here."""

    @staticmethod
    def _scarf_against_a_room():
        """A Choice Scarf Yveltal (99 base Speed, x1.5) against a slower Tapu Lele that knows Magic Room."""
        return _battle(_mon('Yveltal', 'Choice Scarf', 'Dark Aura', ['Splash', 'Tackle', 'Growl', 'Taunt']),
                       _mon('Tapu Lele', 'Leftovers', 'Psychic Surge', ['Magic Room', 'Splash', 'Tackle', 'Growl']))

    def test_no_request_is_locked_while_magic_room_negates_the_item(self):
        """The Scarf is the faster: it has used Splash by the time the Room comes up behind it.  On every one of
        the Room's turns the item in force is none and all four moves are offered; the move it chose is kept in
        mind, and once the item is back the lock is back with it."""
        g = self._scarf_against_a_room()
        me = _pivot(g, 0)
        lines = _turn(g, 'Splash', 'Magic Room')
        self.assertTrue(_mentions(lines, 'used Magic Room'), lines)
        self.assertEqual(me.choice_move, 'Splash')                      # what it chose is kept in mind
        for left in (4, 3, 2, 1):                                       # the Room lasts its turn and four more
            self.assertEqual(g.env.pseudo_weather['magicroom'], left)
            self.assertIsNone(me.item)                                  # the item in force: none
            self.assertEqual(me.move_mask, [True] * 4)                  # so nothing holds it to the move it chose
            lines = _turn(g, 'Splash', 'Splash')
        self.assertEqual(g.env.pseudo_weather['magicroom'], 0)
        self.assertTrue(_mentions(lines, 'Magic Room wore off'), lines)
        self.assertEqual(me.item, 'Choice Scarf')                       # the item is back in force
        _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.move_mask, [True, False, False, False])     # and the lock is back with it

    def test_the_lock_holds_from_the_first_request_after_the_move(self):
        """The same two without a Room: from the second turn on only the move the Scarf's holder chose is offered."""
        g = self._scarf_against_a_room()
        me = _pivot(g, 0)
        self.assertEqual(me.move_mask, [True] * 4)                      # nothing has been chosen yet
        _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.choice_move, 'Splash')
        self.assertEqual(me.move_mask, [True, False, False, False])
        _turn(g, 'Splash', 'Splash')
        self.assertEqual(me.move_mask, [True, False, False, False])
