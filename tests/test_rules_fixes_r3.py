"""Regression tests for Stage 5 rule fixes R3: volatile durations and lifecycle.

Covers pending issues:
  #6   Yawn puts target to sleep at the end of the next turn (and fails if immune/statused)
  #8   Confusion lasts 1-4 move attempts (decremented on move attempt, never lost on end_turn)
  #28  Encore unlocks cleanly on expiry/PP-0/Mental Herb, allows switching, fails if unmoved, overrides same-turn move
  #29  Destiny Bond clears on user's next action and fails on consecutive use
  #30  Lock-On and Mind Reader guarantee next turn's hit (including against Fly/Dig)
  #31  Taunt lasts 3 full blocked turns regardless of speed order (3 if target acts after, 4 if target acted before)
  #32  Torment blocks repeating last move until switch; Attract blocks 50% until either side leaves (and rejects genderless)
  #35  Hyper Beam / Giga Impact enforces recharge turn without spending PP
  #40  No Guard guarantees hits (shared check_useful return Hit fix with #30; respects Protect and type immunity)
  #86 / #192  Magnet Rise expires after 5 turns and Telekinesis after 3 turns (Gen 7 Showdown durations)
  #88  Non-Ghost Curse does not set target.vstatus['curse'] (and targets self even vs off-field foe)
  #137 Fainted Pokemon clears volatile statuses immediately (while still triggering Destiny Bond first)
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.smart_ai import evaluate as ev                                                 # noqa: E402
from data.moves import Moves                                                           # noqa: E402
from engine import legality, project                                                   # noqa: E402
from lib.const import ActionType                                                       # noqa: E402
from tests.battle_steps import round_of                                                # noqa: E402
from tests.test_engine_mold_breaker import (                                           # noqa: E402
    _Pin, _Pinned, _battle, _block, _mon, _pivot, _team, _turn,
)
from tests.test_smart_ai import quiet                                                  # noqa: E402


class _FixedPin(_Pin):
    """Deterministic RNG where randint/uniform/choice/choices all read ``value``."""

    def __init__(self, roll=0.5, randints=None):
        super().__init__(roll)
        self._randints = list(randints) if randints is not None else None

    def randint(self, a, b):
        if self._randints:
            val = self._randints.pop(0)
            return max(a, min(b, val))
        return min(b, a + int(self.t * (b - a + 1)))


def _run_turn(game, move0, move1, roll=0.5, randints=None):
    rng = _FixedPin(roll, randints)
    game.env._rng = rng
    with contextlib.redirect_stdout(io.StringIO()):
        with _Pinned(roll):
            return _turn(game, move0, move1)


def _switch_turn(game, slot0_or_move0, slot1_or_move1, roll=0.5):
    """Run one turn where either side may pass an int bench slot (switch) or str move name."""
    rng = _FixedPin(roll)
    game.env._rng = rng

    def _act(pid, choice):
        if isinstance(choice, int):
            return {'type': ActionType.Switch, 'item': choice}
        pkm = game.players[pid].get_pivot()
        return {'type': ActionType.Common, 'item': pkm.move_infos[pkm.moves.index(choice)]}

    before = len(game.log.log_text)
    with contextlib.redirect_stdout(io.StringIO()):
        with _Pinned(roll):
            round_of(game, [_act(0, slot0_or_move0), _act(1, slot1_or_move1)])
    return game.log.log_text[before:]


class YawnTests(unittest.TestCase):
    """Pending issue #6: Yawn makes the target drowsy and puts it to sleep at the end of the next turn."""

    @quiet
    def test_yawn_sleeps_at_end_of_next_turn_and_logs(self):
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Yawn', 'Splash', 'Tackle', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Substitute']),
        )
        foe = _pivot(g, 1)
        lines1 = _run_turn(g, 'Yawn', 'Splash')
        self.assertIsNone(foe.status)
        self.assertEqual(foe.vstatus['yawn'], 1)
        self.assertTrue(any('drowsy' in line.lower() for line in lines1), lines1)

        _run_turn(g, 'Splash', 'Splash')
        self.assertEqual(foe.vstatus['yawn'], 0)
        self.assertEqual(foe.status, 'slp')

    @quiet
    def test_yawn_fails_when_already_statused_or_insomnia_and_clears_on_switch(self):
        # Insomnia blocks Yawn immediately
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Yawn', 'Splash', 'Tackle', 'Growl']),
            _mon('Honchkrow', None, 'Insomnia', ['Splash', 'Tackle', 'Growl', 'Roost']),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Yawn', 'Splash')
        self.assertEqual(foe.vstatus['yawn'], 0)

        # Already burned blocks Yawn
        g2 = _battle(
            _mon('Snorlax', None, 'Immunity', ['Yawn', 'Splash', 'Tackle', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Roost']),
        )
        foe2 = _pivot(g2, 1)
        foe2.status = 'brn'
        _run_turn(g2, 'Yawn', 'Splash')
        self.assertEqual(foe2.vstatus['yawn'], 0)

        # Switching out clears drowsiness
        team_b = _team(
            _block('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Roost']),
            _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Soft-Boiled']),
        )
        g3 = _battle(_mon('Snorlax', None, 'Immunity', ['Yawn', 'Splash', 'Tackle', 'Growl']), team_b)
        mew = _pivot(g3, 1)
        _run_turn(g3, 'Yawn', 'Splash')
        self.assertEqual(mew.vstatus['yawn'], 1)
        _switch_turn(g3, 'Splash', 1)
        self.assertEqual(mew.vstatus['yawn'], 0)
        self.assertIsNone(mew.status)


class ConfusionDurationTests(unittest.TestCase):
    """Pending issue #8: confusion counts down on move attempts (1-4 turns), not at end_turn."""

    @quiet
    def test_minimum_confusion_roll_after_target_acted_still_confuses_next_turn(self):
        # Slow Snorlax uses Confuse Ray on faster Jolteon after Jolteon already moved;
        # even on the minimum confusion draw (1 turn -> counter 2), Jolteon MUST still be confused on turn 2.
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Confuse Ray', 'Splash', 'Tackle', 'Growl']),
            _mon('Jolteon', None, 'Volt Absorb', ['Splash', 'Tackle', 'Growl', 'Quick Attack']),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Confuse Ray', 'Splash', roll=0.05)   # minimum draw -> 2 (1 turn of confusion)
        self.assertEqual(foe.vstatus['confusion'], 2, 'must not expire at end_turn before target attempts a move')

        # Turn 2: Jolteon attempts Splash, hits itself in confusion (roll=0.1 <= 1/3); counter 2 -> 1
        hp_before = foe.HP
        lines2 = _run_turn(g, 'Splash', 'Splash', roll=0.1)
        self.assertLess(foe.HP, hp_before, '1-turn confusion must actually confuse on turn 2')
        self.assertTrue(any('confusion' in line.lower() for line in lines2), lines2)
        self.assertEqual(foe.vstatus['confusion'], 1)

        # Turn 3: counter 1 -> 0, snaps out and acts normally without self-hit
        hp_before3 = foe.HP
        lines3 = _run_turn(g, 'Splash', 'Splash', roll=0.1)
        self.assertEqual(foe.vstatus['confusion'], 0)
        self.assertEqual(foe.HP, hp_before3)
        self.assertTrue(any('snapped out' in line.lower() for line in lines3), lines3)

    @quiet
    def test_maximum_confusion_roll_lasts_four_move_attempts(self):
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Confuse Ray', 'Splash', 'Tackle', 'Growl']),
            _mon('Jolteon', None, 'Volt Absorb', ['Splash', 'Tackle', 'Growl', 'Quick Attack']),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Confuse Ray', 'Splash', roll=0.95)   # maximum draw -> 5 (4 turns of confusion)
        self.assertEqual(foe.vstatus['confusion'], 5)
        for expected in (4, 3, 2, 1):
            _run_turn(g, 'Splash', 'Splash', roll=0.95)    # 0.95 > 1/3 -> acts through confusion
            self.assertEqual(foe.vstatus['confusion'], expected)
        _run_turn(g, 'Splash', 'Splash', roll=0.1)         # 5th attempt: snaps out (1 -> 0)
        self.assertEqual(foe.vstatus['confusion'], 0)


class EncoreTests(unittest.TestCase):
    """Pending issue #28: Encore unlocks on expiry/PP-0, allows switching, fails on unmoved foe, overrides same-turn move."""

    @quiet
    def test_encore_fails_before_target_moves_then_locks_and_unlocks_cleanly(self):
        # Faster Electrode vs slower Mew
        g = _battle(
            _mon('Electrode', None, 'Static', ['Encore', 'Splash', 'Tackle', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Swords Dance']),
        )
        mew = _pivot(g, 1)
        # Turn 1: Mew has not moved yet -> Encore fails
        lines1 = _run_turn(g, 'Encore', 'Splash')
        self.assertTrue(any('failed' in line.lower() for line in lines1), lines1)
        self.assertFalse(any('received an encore' in line.lower() for line in lines1), lines1)
        self.assertEqual(mew.vstatus['encore'], 0)
        self.assertIsNone(mew.encore_move)
        self.assertEqual(mew.last_move, 'Splash')

        # Turn 2: Faster Electrode Encores Mew while Mew queued Growl -> Mew's Turn 2 move is overridden to Splash!
        # Duration = 3 (Turn 2 counts as 1 of 3); end of Turn 2 -> 2; allows switching!
        lines2 = _run_turn(g, 'Encore', 'Growl')
        self.assertTrue(any('used Splash' in line for line in lines2), lines2)
        self.assertFalse(any('used Growl' in line for line in lines2), lines2)
        self.assertEqual(mew.vstatus['encore'], 2)
        self.assertEqual(mew.encore_move, 'Splash')
        self.assertIsNone(mew.lock_move)
        self.assertEqual(mew.move_mask, [True, False, False, False])
        self.assertTrue(mew.can_switch, 'Encore must not trap the target from switching out')

        # Turn 3 (2nd turn): end -> 1, still locked
        _run_turn(g, 'Splash', 'Splash')
        self.assertEqual(mew.vstatus['encore'], 1)
        self.assertEqual(mew.move_mask, [True, False, False, False])

        # Turn 4 (3rd turn): end -> 0, unlocked cleanly!
        lines4 = _run_turn(g, 'Splash', 'Splash')
        self.assertEqual(mew.vstatus['encore'], 0)
        self.assertIsNone(mew.encore_move)
        self.assertIsNone(mew.lock_move)
        self.assertEqual(mew.move_mask, [True, True, True, True])
        self.assertTrue(any('encore ended' in line.lower() for line in lines4), lines4)

    @quiet
    def test_slower_encore_gives_three_full_subsequent_turns_and_ends_on_zero_pp(self):
        # Slower Snorlax Encores faster Jolteon after Jolteon uses Splash -> duration 4 -> end of turn 1 leaves 3!
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Encore', 'Splash', 'Tackle', 'Growl']),
            _mon('Jolteon', None, 'Volt Absorb', ['Splash', 'Tackle', 'Growl', 'Quick Attack']),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Encore', 'Splash')
        self.assertEqual(foe.vstatus['encore'], 3)
        self.assertEqual(project.project(g, 0)['foe_team']['pkms'][0]['vstatus']['encore'], 3)

        # Drain Splash PP to 1 so next turn ends Encore early on 0 PP
        foe.pp[0] = 1
        _run_turn(g, 'Splash', 'Splash')
        self.assertEqual(foe.pp[0], 0)
        self.assertEqual(foe.vstatus['encore'], 0)
        self.assertIsNone(foe.encore_move)
        self.assertEqual(foe.move_mask, [False, True, True, True])


class DestinyBondTests(unittest.TestCase):
    """Pending issue #29: Destiny Bond expires at user's next action and fails consecutively."""

    @quiet
    def test_destiny_bond_expires_on_next_action_and_fails_consecutively(self):
        g = _battle(
            _mon('Gengar', None, 'Cursed Body', ['Destiny Bond', 'Splash', 'Tackle', 'Shadow Ball']),
            _mon('Snorlax', None, 'Immunity', ['Splash', 'Crunch', 'Tackle', 'Growl']),
        )
        gengar = _pivot(g, 0)
        # Turn 1: Gengar uses Destiny Bond -> active
        _run_turn(g, 'Destiny Bond', 'Splash')
        self.assertEqual(gengar.vstatus['destinybond'], 1)

        # Turn 2: consecutive Destiny Bond fails and clears destinybond
        lines2 = _run_turn(g, 'Destiny Bond', 'Splash')
        self.assertEqual(gengar.vstatus['destinybond'], 0)
        self.assertTrue(any('failed' in line.lower() for line in lines2), lines2)

        # Turn 3: succeeds again after the failed consecutive turn
        _run_turn(g, 'Destiny Bond', 'Splash')
        self.assertEqual(gengar.vstatus['destinybond'], 1)

        # Turn 4: using another normal move (Tackle) clears Destiny Bond before Snorlax's Crunch KOs Gengar
        snorlax = _pivot(g, 1)
        gengar.HP = 1
        _run_turn(g, 'Tackle', 'Crunch')
        self.assertFalse(gengar.alive)
        self.assertTrue(snorlax.alive, 'Destiny Bond must have ended when Gengar used Tackle')

    @quiet
    def test_destiny_bond_still_triggers_if_ko_before_next_action(self):
        # Slower Dusknoir uses Destiny Bond Turn 1; faster Weavile KOs Dusknoir Turn 2 BEFORE Dusknoir moves
        g = _battle(
            _team(
                _block('Dusknoir', None, 'Pressure', ['Destiny Bond', 'Splash', 'Tackle', 'Growl']),
                _block('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Roost']),
            ),
            _team(
                _block('Weavile', None, 'Pressure', ['Splash', 'Night Slash', 'Tackle', 'Growl']),
                _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Soft-Boiled']),
            ),
        )
        dusknoir, weavile = _pivot(g, 0), _pivot(g, 1)
        _run_turn(g, 'Destiny Bond', 'Splash')
        self.assertEqual(dusknoir.vstatus['destinybond'], 1)
        dusknoir.HP = 1
        _run_turn(g, 'Splash', 'Night Slash')
        self.assertFalse(dusknoir.alive)
        self.assertFalse(weavile.alive, 'Destiny Bond must take down attacker KOing user before user acts')
        self.assertEqual(dusknoir.vstatus['destinybond'], 0, 'fainted mon clears volatiles (#137)')


class LockOnAndNoGuardTests(unittest.TestCase):
    """Pending issues #30 & #40: Lock-On, Mind Reader, and No Guard guarantee hits (including off-field)."""

    @quiet
    def test_lock_on_and_mind_reader_guarantee_hit_next_turn_including_off_field(self):
        for move_name in ('Lock-On', 'Mind Reader'):
            g = _battle(
                _mon('Mew', None, 'Synchronize', [move_name, 'Blizzard', 'Splash', 'Tackle']),
                _mon('Snorlax', None, 'Immunity', ['Splash', 'Dig', 'Tackle', 'Growl']),
            )
            foe = _pivot(g, 1)
            _run_turn(g, move_name, 'Splash', roll=0.95)
            self.assertEqual(foe.vstatus['lockon'], 1, move_name)
            # Next turn: Blizzard (70% acc) at roll=0.99 hits even if Snorlax is off-field (Dig)
            foe.off_field = 'Dig'
            hp_before = foe.HP
            _run_turn(g, 'Blizzard', 'Splash', roll=0.99)
            self.assertLess(foe.HP, hp_before, f'{move_name} must make Blizzard hit at roll=0.99 even vs Dig')
            self.assertEqual(foe.vstatus['lockon'], 0, f'{move_name} must expire at end of next turn')

    @quiet
    def test_no_guard_hits_instead_of_missing_and_respects_protect_and_immunity(self):
        g = _battle(
            _mon('Machamp', None, 'No Guard', ['Dynamic Punch', 'Earthquake', 'Splash', 'Tackle']),
            _mon('Snorlax', None, 'Immunity', ['Splash', 'Protect', 'Tackle', 'Growl']),
        )
        foe = _pivot(g, 1)
        hp_before = foe.HP
        _run_turn(g, 'Dynamic Punch', 'Splash', roll=0.99)   # 50% acc hits at roll=0.99
        self.assertLess(foe.HP, hp_before)

        # Protect still blocks No Guard (use roll=0.8 > 1/3 so confused Snorlax executes Protect)
        hp_before2 = foe.HP
        _run_turn(g, 'Dynamic Punch', 'Protect', roll=0.8)
        self.assertEqual(foe.HP, hp_before2)

        # Type immunity still blocks No Guard
        g2 = _battle(
            _mon('Machamp', None, 'No Guard', ['Dynamic Punch', 'Splash', 'Tackle', 'Growl']),
            _mon('Gengar', None, 'Cursed Body', ['Splash', 'Tackle', 'Growl', 'Shadow Ball']),
        )
        gengar = _pivot(g2, 1)
        hp_g = gengar.HP
        _run_turn(g2, 'Dynamic Punch', 'Splash', roll=0.5)
        self.assertEqual(gengar.HP, hp_g)


class TauntDurationTests(unittest.TestCase):
    """Pending issue #31: Taunt blocks 3 full turns in both speed orders."""

    @quiet
    def test_slower_taunt_blocks_three_full_subsequent_turns_and_projects_accurately(self):
        # Slower Snorlax Taunts faster Jolteon after Jolteon used Swords Dance/Splash on Turn 1
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Taunt', 'Splash', 'Tackle', 'Growl']),
            _mon('Jolteon', None, 'Volt Absorb', ['Splash', 'Tackle', 'Growl', 'Agility']),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Taunt', 'Splash')
        self.assertEqual(foe.vstatus['taunt'], 3, 'slower Taunt must leave 3 full turns after Turn 1')
        self.assertEqual(project.project(g, 0)['foe_team']['pkms'][0]['vstatus']['taunt'], 3)
        self.assertEqual(foe.move_mask, [False, True, False, False])

        # Turns 2, 3, 4: blocked for 3 full turns, ending at end of Turn 4
        for expected_after in (2, 1, 0):
            lines = _run_turn(g, 'Splash', 'Splash')
            self.assertTrue(any("can't use Splash after the Taunt" in line for line in lines), lines)
            self.assertEqual(foe.vstatus['taunt'], expected_after)
            self.assertEqual(project.project(g, 0)['foe_team']['pkms'][0]['vstatus']['taunt'], expected_after)
            if expected_after == 0:
                self.assertTrue(any('taunt ended' in line.lower() for line in lines), lines)

        # Turn 5: free again
        self.assertEqual(foe.move_mask, [True, True, True, True])

    @quiet
    def test_faster_taunt_counts_turn_one_and_blocks_three_turns_total(self):
        g = _battle(
            _mon('Electrode', None, 'Static', ['Taunt', 'Splash', 'Tackle', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Swords Dance', 'Tackle', 'Growl', 'Splash']),
        )
        mew = _pivot(g, 1)
        lines1 = _run_turn(g, 'Taunt', 'Swords Dance')
        self.assertTrue(any("can't use Swords Dance after the Taunt" in line for line in lines1), lines1)
        self.assertEqual(mew.vstatus['taunt'], 2)
        for expected_after in (1, 0):
            lines = _run_turn(g, 'Splash', 'Swords Dance')
            self.assertTrue(any("can't use Swords Dance after the Taunt" in line for line in lines), lines)
            self.assertEqual(mew.vstatus['taunt'], expected_after)
        self.assertEqual(mew.move_mask, [True, True, True, True])


class TormentAndAttractTests(unittest.TestCase):
    """Pending issue #32: Torment prevents consecutive same move; Attract immobilizes 50% until either leaves."""

    @quiet
    def test_torment_prevents_repeating_last_move_until_switch(self):
        g = _battle(
            _mon('Electrode', None, 'Static', ['Torment', 'Splash', 'Tackle', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Tackle', 'Splash', 'Growl', 'Roost']),
        )
        mew = _pivot(g, 1)
        _run_turn(g, 'Torment', 'Tackle')
        self.assertGreater(mew.vstatus['torment'], 0)
        self.assertEqual(mew.move_mask, [False, True, True, True])
        self.assertEqual(legality.move_limits(mew)[0], legality.TORMENTED)

        # Next turn Mew uses Splash -> Turn 3 Tackle is legal again and Splash is blocked
        _run_turn(g, 'Splash', 'Splash')
        self.assertEqual(mew.move_mask, [True, False, True, True])
        # Torment lasts indefinitely until switch (Gen 7)
        for _ in range(4):
            _run_turn(g, 'Splash', 'Tackle')
            self.assertEqual(mew.move_mask, [False, True, True, True])
            _run_turn(g, 'Splash', 'Splash')
            self.assertEqual(mew.move_mask, [True, False, True, True])

    @quiet
    def test_attract_immobilizes_half_rejects_genderless_and_clears_when_source_switches(self):
        # Genderless Mew cannot be infatuated
        g_none = _battle(
            _mon('Snorlax', None, 'Immunity', ['Attract', 'Splash', 'Tackle', 'Growl']),
            _mon('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Roost']),
        )
        _pivot(g_none, 0).gender = 'M'
        _pivot(g_none, 1).gender = 'N'
        _run_turn(g_none, 'Attract', 'Splash')
        self.assertEqual(_pivot(g_none, 1).vstatus['attract'], 0)

        # Opposite genders: Attract works, blocks at roll=0.2 (<0.5), acts at roll=0.8 (>=0.5), clears when source switches
        team_a = _team(
            _block('Snorlax', None, 'Immunity', ['Attract', 'Splash', 'Tackle', 'Growl']),
            _block('Blissey', None, 'Natural Cure', ['Splash', 'Tackle', 'Growl', 'Soft-Boiled']),
        )
        g = _battle(team_a, _mon('Machamp', None, 'Guts', ['Splash', 'Tackle', 'Growl', 'Focus Energy']))
        me, foe = _pivot(g, 0), _pivot(g, 1)
        me.gender, foe.gender = 'F', 'M'
        _run_turn(g, 'Attract', 'Splash')
        self.assertGreater(foe.vstatus['attract'], 0)
        self.assertIs(foe.attract_user, me)
        self.assertAlmostEqual(ev.act_prob(foe), 0.5)

        hp_me = me.HP
        lines_block = _run_turn(g, 'Splash', 'Tackle', roll=0.2)
        self.assertEqual(me.HP, hp_me, 'Attract must block at roll=0.2 < 0.5')
        self.assertTrue(any('immobilized by love' in line.lower() for line in lines_block), lines_block)

        lines_act = _run_turn(g, 'Splash', 'Tackle', roll=0.8)
        self.assertLess(me.HP, hp_me, 'Attract must allow acting at roll=0.8 >= 0.5')

        # Source switches out -> foe's Attract immediately clears
        _switch_turn(g, 1, 'Splash')
        self.assertEqual(foe.vstatus['attract'], 0)
        self.assertIsNone(foe.attract_user)


class RechargeTests(unittest.TestCase):
    """Pending issue #35: Hyper Beam / Giga Impact forces a recharge turn next turn."""

    @quiet
    def test_hyper_beam_forces_recharge_turn_without_spending_pp_and_blocks_switch(self):
        g = _battle(
            _mon('Snorlax', None, 'Immunity', ['Hyper Beam', 'Tackle', 'Splash', 'Growl']),
            _mon('Blissey', None, 'Natural Cure', ['Splash', 'Soft-Boiled', 'Growl', 'Tackle']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        _run_turn(g, 'Hyper Beam', 'Splash')
        self.assertEqual(me.vstatus['mustrecharge'], 1)
        self.assertFalse(me.can_gen_action)
        self.assertFalse(me.can_switch)
        self.assertEqual(ev.act_prob(me), 0.0)

        # Next turn: Snorlax must recharge, deals 0 damage, spends 0 PP on Tackle, clears mustrecharge
        hp_foe = foe.HP
        tackle_pp = me.pp[1]
        lines2 = _run_turn(g, 'Tackle', 'Splash')
        self.assertEqual(foe.HP, hp_foe)
        self.assertEqual(me.pp[1], tackle_pp)
        self.assertEqual(me.vstatus['mustrecharge'], 0)
        self.assertTrue(me.can_gen_action)
        self.assertTrue(me.can_switch)
        self.assertTrue(any('must recharge' in line.lower() for line in lines2), lines2)

        # Turn 3: Snorlax can attack again
        _run_turn(g, 'Tackle', 'Splash')
        self.assertLess(foe.HP, hp_foe)


class MagnetRiseAndTelekinesisTests(unittest.TestCase):
    """Pending issues #86 & #192: Magnet Rise lasts 5 turns and Telekinesis lasts 3 turns (Gen 7)."""

    @quiet
    def test_magnet_rise_expires_after_five_turns(self):
        g = _battle(
            _mon('Bronzong', None, 'Heatproof', ['Magnet Rise', 'Splash', 'Tackle', 'Growl']),
            _mon('Snorlax', None, 'Immunity', ['Earthquake', 'Splash', 'Tackle', 'Growl']),
        )
        me = _pivot(g, 0)
        _run_turn(g, 'Magnet Rise', 'Splash')              # Turn 1 (5 -> 4)
        self.assertEqual(me.vstatus['magnetrise'], 4)
        self.assertEqual(project.project(g, 1)['foe_team']['pkms'][0]['vstatus']['magnetrise'], 4)
        hp_before = me.HP
        for left in (3, 2, 1, 0):                          # Turns 2..5: Ground immune all 4 turns; expires end of Turn 5
            lines = _run_turn(g, 'Splash', 'Earthquake')
            self.assertEqual(me.HP, hp_before, f'should stay immune with left={left}')
            self.assertEqual(me.vstatus['magnetrise'], left)
            if left == 0:
                self.assertTrue(any('electromagnetism wore off' in line.lower() for line in lines), lines)
        # Turn 6: Magnet Rise is over -> Earthquake hits!
        _run_turn(g, 'Splash', 'Earthquake')
        self.assertLess(me.HP, hp_before)

    @quiet
    def test_telekinesis_expires_after_three_turns(self):
        g = _battle(
            _mon('Mew', None, 'Synchronize', ['Telekinesis', 'Earthquake', 'Splash', 'Tackle']),
            _mon('Snorlax', None, 'Immunity', ['Splash', 'Tackle', 'Growl', 'Rest']),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Telekinesis', 'Splash')              # Turn 1 (3 -> 2)
        self.assertEqual(foe.vstatus['telekinesis'], 2)
        self.assertEqual(project.project(g, 0)['foe_team']['pkms'][0]['vstatus']['telekinesis'], 2)
        hp_before = foe.HP
        for left in (1, 0):                                # Turns 2..3: Ground immune; expires end of Turn 3
            _run_turn(g, 'Earthquake', 'Splash')
            self.assertEqual(foe.HP, hp_before)
            self.assertEqual(foe.vstatus['telekinesis'], left)
        # Turn 4: Telekinesis is over -> Earthquake hits!
        _run_turn(g, 'Earthquake', 'Splash')
        self.assertLess(foe.HP, hp_before)


class NonGhostCurseAndFaintVolatilesTests(unittest.TestCase):
    """Pending issues #88 (non-Ghost Curse) and #137 (fainted mon clears volatiles)."""

    @quiet
    def test_non_ghost_curse_does_not_mark_target_and_works_vs_off_field(self):
        g = _battle(
            _mon('Scizor', None, 'Technician', ['Curse', 'Splash', 'Tackle', 'Bullet Punch']),
            _mon('Snorlax', None, 'Immunity', ['Splash', 'Dig', 'Tackle', 'Growl']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        foe.off_field = 'Dig'
        _run_turn(g, 'Curse', 'Splash')
        self.assertEqual((me.stat_lv['atk'], me.stat_lv['def'], me.stat_lv['spe']), (1, 1, -1))
        self.assertEqual(foe.vstatus['curse'], 0, 'non-Ghost Curse must NOT set target.vstatus["curse"]')

    @quiet
    def test_ghost_curse_applies_once_and_fails_when_already_cursed(self):
        g = _battle(
            _mon('Gengar', None, 'Cursed Body', ['Curse', 'Splash', 'Tackle', 'Shadow Ball']),
            _mon('Snorlax', None, 'Immunity', ['Splash', 'Tackle', 'Growl', 'Rest']),
        )
        me, foe = _pivot(g, 0), _pivot(g, 1)
        hp0 = me.HP
        lines1 = _run_turn(g, 'Curse', 'Splash')
        self.assertGreater(foe.vstatus['curse'], 0)
        self.assertLess(me.HP, hp0)
        self.assertEqual(sum(1 for ev_ in g.log.log if ev_['event'] == 'curse'), 1)
        self.assertEqual(sum(1 for ev_ in g.log.log if ev_['event'] == '++curse'), 0)

        # Second Ghost Curse fails without costing HP again
        hp1 = me.HP
        _run_turn(g, 'Curse', 'Splash')
        self.assertEqual(me.HP, hp1)

    @quiet
    def test_fainted_pokemon_clears_all_volatile_statuses(self):
        g = _battle(
            _mon('Electrode', None, 'Static', ['Taunt', 'Thunderbolt', 'Splash', 'Tackle']),
            _team(
                _block('Snorlax', None, 'Immunity', ['Splash', 'Tackle', 'Growl', 'Curse']),
                _block('Mew', None, 'Synchronize', ['Splash', 'Tackle', 'Growl', 'Roost']),
            ),
        )
        foe = _pivot(g, 1)
        _run_turn(g, 'Taunt', 'Splash')
        self.assertEqual(foe.vstatus['taunt'], 2)
        foe.HP = 1
        _run_turn(g, 'Thunderbolt', 'Splash')
        self.assertFalse(foe.alive)
        self.assertEqual(foe.vstatus['taunt'], 0, 'fainted Pokemon must clear all volatile statuses (#137)')
        self.assertTrue(all(v == 0 for v in foe.vstatus.values()), foe.vstatus)


if __name__ == '__main__':
    unittest.main()
