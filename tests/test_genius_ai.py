"""Tests of the reading AI (``ai.players.GeniusPlayer`` / ``ai.genius_ai``).

Run from the repository root::

    python -m unittest tests.test_genius_ai -v

The belief arithmetic is tested on hand made payoff matrices; the decisions on
hand made match-ups through the real engine (the fire-against-grass example of
"reading": a thinking foe switches its threatened mon out, so answer the
counter it will bring in instead of attacking into it).
"""
import contextlib
import io
import os
import sys
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import engine.pokemon as pkm_mod                               # noqa: E402
import engine.utils as utils_mod                               # noqa: E402

from engine.ids import ActionType

from engine.turn import TURN, side_of                                      # noqa: E402
from ai.genius_ai import belief as bl                       # noqa: E402
import ai.genius_ai.brain as genius_mod                       # noqa: E402
from ai.genius_ai.brain import GeniusAI                     # noqa: E402

from data.teams import parse_team_sheet, read_team_by_id

from ai.smart_ai.brain import SmartAI                       # noqa: E402
from ai.smart_ai.sim import Sandbox, by_pid                 # noqa: E402
from ai.players import GeniusPlayer, RandomPlayer # noqa: E402
from tests.fixtures import (                                                                            # noqa: E402
                                 PRESETS, REAL_RANDOM, _action_of, _freeze, _live_state, _send_leads, _sheet,
                                 quiet)
from ai.arena import SyncGame, load_player             # noqa: E402

WILD, MOODY, SOLID, CANNY = bl.TYPES
SURE = [0.03, 0.94, 0.03]


class Stayer(RandomPlayer):
    """A wild opponent: never switches its active out and always uses the same attack."""

    def gen_action(self):
        pivot = self.get_pivot()
        ids = [i for i in range(len(pivot.move_infos)) if pivot.move_mask[i]] or [0]
        power = lambda i: (pivot.move_infos[i]['category'] != 'Status',
                           pivot.move_infos[i].get('basePower') or 0)
        return {'type': ActionType.Common, 'item': max(ids, key=power)}


def _sure(kind):
    """A belief that is sure the foe is of ``kind``."""
    return [0.94 if h == kind else 0.03 for h in bl.TYPES]


def _block(name, item, ability, evs, nature, moves):
    return '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (
        name, item, ability, evs, nature, '\n'.join('- ' + m for m in moves))


FODDER = _block('Magikarp', 'Leftovers', 'Swift Swim', '252 HP', 'Adamant',
                ['Splash', 'Tackle', 'Flail', 'Bubble'])
# my fire type has nothing that hurts a water type; my grass type beats it
FIRE_LEAD = '\n\n'.join([
    _block('Charizard', 'Life Orb', 'Blaze', '252 SpA / 4 SpD / 252 Spe', 'Timid',
           ['Flamethrower', 'Fire Blast', 'Roost', 'Will-O-Wisp']),
    _block('Sceptile', 'Life Orb', 'Overgrow', '252 SpA / 4 SpD / 252 Spe', 'Timid',
           ['Energy Ball', 'Giga Drain', 'Dragon Pulse', 'Focus Blast']),
    FODDER, FODDER, FODDER, FODDER])
# a grass type the fire type knocks out, with a water type waiting on the bench

# Magnet Pull in my lead; the foe's lead is steel with a bench mate: it can not switch out
MAGNET_LEAD = '\n\n'.join([
    _block('Magnezone', 'Leftovers', 'Magnet Pull', '252 HP / 252 SpA', 'Quiet',
           ['Thunderbolt', 'Flash Cannon', 'Body Slam', 'Rest']),
    FODDER, FODDER, FODDER, FODDER, FODDER])
STEEL_LEAD = '\n\n'.join([
    _block('Scizor', 'Leftovers', 'Technician', '252 Atk', 'Adamant',
           ['Bullet Punch', 'U-turn', 'Swords Dance', 'Roost']),
    _block('Blissey', 'Leftovers', 'Natural Cure', '252 HP', 'Bold',
           ['Soft-Boiled', 'Seismic Toss', 'Toxic', 'Protect']),
    FODDER, FODDER, FODDER, FODDER])

GRASS_LEAD = '\n\n'.join([
    _block('Lilligant', 'Life Orb', 'Chlorophyll', '252 SpA / 4 SpD / 252 Spe', 'Timid',
           ['Giga Drain', 'Sleep Powder', 'Petal Dance', 'Synthesis']),
    _block('Swampert', 'Leftovers', 'Torrent', '252 HP / 252 Atk', 'Adamant',
           ['Earthquake', 'Waterfall', 'Ice Punch', 'Stealth Rock']),
    FODDER, FODDER, FODDER, FODDER])


def _battle(sheet_a, sheet_b, seed=1, deep=True):
    """GeniusPlayer (slot 0) with a hand written team against a RandomPlayer, leads on the field."""
    me = GeniusPlayer(ai=GeniusAI(seed=seed, deep=deep))
    foe = RandomPlayer()
    game = SyncGame([me, foe])
    with contextlib.redirect_stdout(io.StringIO()):
        for player, text in ((me, sheet_a), (foe, sheet_b)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.g.env)
            player.set_team = lambda: None               # the teams are already in place
        _send_leads(game)
    return game, me, foe


def _decide(me, kinds):
    """One decision of ``me`` under the belief ``kinds``: (action, report)."""
    me.ai.types = list(kinds)
    action = _action_of(me)
    return action, me.ai.last_report


def _score(report, label):
    return dict((name, value) for value, name in report['options'])[label]


class BeliefTests(unittest.TestCase):
    """The prediction of the foe's reply, on paper."""

    @staticmethod
    def matrix():
        """My actions (attack, read) x the foe's replies (stay, switch)."""
        #           stay   switch
        return [[1.0,    0.3],     # attack: the KO if it stays, chip damage on the counter
                [-0.6,   0.8]]     # read: switch to what beats the counter it brings in

    def test_a_thinking_foe_switches_its_threatened_mon_out(self):
        dist = bl.predicted(self.matrix(), [1.0, 1.0], [False, True], [1.0, 1.0])
        self.assertGreater(dist[SOLID][1], 0.8)
        self.assertLess(dist[SOLID][1], 1.0)             # never a certainty

    def test_a_wild_foe_stays_in_even_when_it_is_doomed(self):
        doomed, comfy = self._doomed_and_comfy()
        self.assertLess(doomed[WILD][1], 0.3)
        self.assertGreater(doomed[WILD][0], doomed[SOLID][0])

    def test_a_moody_foe_switches_whatever_the_stakes(self):
        doomed, comfy = self._doomed_and_comfy()
        for dist in (doomed, comfy):
            self.assertTrue(0.3 < dist[MOODY][1] < 0.5)       # the odds hardly move with the stakes
        self.assertGreater(doomed[MOODY][1], doomed[WILD][1])

    def _doomed_and_comfy(self):
        """Predictions with its active doomed (my attack knocks it out) and with it on top."""
        comfy = [[-0.9, 0.3], [-0.2, 0.1]]      # I am outmatched: attacking just gets me knocked out
        return (bl.predicted(self.matrix(), [1.0, 1.0], [False, True], [1.0, 1.0]),
                bl.predicted(comfy, [1.0, 1.0], [False, True], [1.0, 1.0]))

    def test_a_counter_reading_foe_stays_in_when_it_expects_my_read(self):
        dist = bl.predicted(self.matrix(), [1.0, 1.0], [False, True], [1.0, 1.0])
        self.assertGreater(dist[CANNY][0], 0.5)          # it stays and hits what I switch in
        self.assertLess(dist[CANNY][1], dist[SOLID][1] / 2)

    def test_a_foe_that_holds_the_advantage_stays(self):
        self.assertGreater(self._doomed_and_comfy()[1][SOLID][0], 0.8)

    def test_a_move_never_shown_is_a_surprise_the_foe_does_not_play_around(self):
        #           stay   switch
        matrix = [[1.0,   0.0],      # the hidden move: it would punish the foe for staying
                  [0.5,   0.5]]      # my shown, plain attack
        prior, sw = [1.0, 1.0], [False, True]
        q = bl.natural(prior, sw)
        shown = bl.naive_policy(matrix, q, [1.0, 1.0])
        hidden = bl.naive_policy(matrix, q, [bl.UNSEEN_MOVE, 1.0])
        self.assertGreater(shown[0], 0.75)
        self.assertLess(hidden[0], 0.5)                 # the foe counts on the attack it has seen

    def test_boosting_moves_keep_a_share_of_the_prediction(self):
        probs = bl.floor_setup([0.9, 0.1], [1], [False, False], 0.3)
        self.assertAlmostEqual(probs[1], 0.3)
        self.assertAlmostEqual(sum(probs), 1.0)

    def test_predictions_are_distributions(self):
        matrix = [[1.0, 0.5, 0.3], [-0.6, 0.0, 0.8]]       # two of its moves, one switch
        dist = bl.predicted(matrix, [1.0, 0.6, 1.0], [False, False, True], [1.0, 1.0])
        for kind in bl.TYPES:
            self.assertAlmostEqual(sum(dist[kind]), 1.0)
        r = bl.mixture([0.1, 0.2, 0.3, 0.4], dist)
        self.assertAlmostEqual(sum(r), 1.0)

    def test_a_share_of_the_score_goes_to_the_worst_reply(self):
        self.assertAlmostEqual(bl.value([1.0, 0.3], [0.5, 0.5], [0], 0.25), 0.75 * 0.65 + 0.25 * 1.0)
        self.assertAlmostEqual(bl.value([1.0, 0.3], [0.5, 0.5], [], 0.25), 0.65)

    def test_the_safety_margin_shrinks_as_the_foe_becomes_known(self):
        ai = GeniusAI(seed=1)
        unsure = ai._alpha()
        ai.types = SURE
        sure = ai._alpha()
        self.assertGreater(unsure, 0.15)
        self.assertLess(sure, 0.1)


class LearningTests(unittest.TestCase):
    """What the foe did is evidence for the kinds of opponent that saw it coming."""

    DIST = {WILD: [0.9, 0.1], MOODY: [0.6, 0.4], SOLID: [0.1, 0.9], CANNY: [0.3, 0.7]}   # stay, switch

    def test_switching_out_when_threatened_is_what_a_thinking_foe_does(self):
        w = list(bl.PRIOR)
        for _ in range(3):
            w = bl.explained(w, self.DIST, 1)
        self.assertGreater(w[2], bl.PRIOR[2] + 0.15)
        self.assertLess(w[0], 0.15)

    def test_staying_in_is_what_a_wild_foe_does(self):
        w = list(bl.PRIOR)
        for _ in range(3):
            w = bl.explained(w, self.DIST, 0)
        self.assertGreater(w[0], bl.PRIOR[0] + 0.15)
        self.assertLess(w[2], 0.12)

    def test_a_foe_that_never_switches_is_known_after_a_few_turns(self):
        w = list(bl.PRIOR)
        for _ in range(6):
            w = bl.explained(w, self.DIST, 0)
        self.assertGreater(w[0], 0.6)

    def test_a_mon_that_went_down_on_the_field_did_not_switch_out(self):
        w = list(bl.PRIOR)
        for _ in range(3):
            w = bl.stayed(w, self.DIST, [1])
        stayed_by_move = list(bl.PRIOR)
        for _ in range(3):
            stayed_by_move = bl.explained(stayed_by_move, self.DIST, 0)
        self.assertAlmostEqual(w[0], stayed_by_move[0])      # as good as having seen it stay
        self.assertEqual(bl.stayed(list(bl.PRIOR), self.DIST, []), list(bl.PRIOR))   # no switch was possible

    def test_an_action_nobody_predicted_says_nothing_about_how_the_foe_decides(self):
        self.assertEqual(bl.explained(bl.PRIOR, self.DIST, None), list(bl.PRIOR))

    def test_no_kind_is_ever_written_off(self):
        dist = dict((h, [0.5, 0.5]) for h in bl.TYPES)
        dist[WILD] = [0.001, 0.999]           # only a wild foe would not have switched here
        w = list(bl.PRIOR)
        for _ in range(10):
            w = bl.explained(w, dist, 0)
        self.assertGreaterEqual(w[0], bl.FLOOR)
        self.assertAlmostEqual(sum(w), 1.0)

    @staticmethod
    def _seen(ai, what, forced=False):
        """Tell ``ai`` that last round the foe did ``what``: 'switch', the move 'Giga Drain', or nothing."""
        ai.memory.snapshot = {'round': 2, 'foe_pivot': 0, 'foe_pp': [(0, 'unrevealed', None)],
                              'my_pressure': False}
        ai.belief = {'round': 2, 'forced': forced,
                     'cols': {('move', 'Giga Drain'): 0, ('switch', 1): 1}, 'dist': LearningTests.DIST}
        if what == 'switch':
            pivot, pkms = 1, [{'alive': True}, {'alive': True}]
        elif what == 'fainted':
            pivot, pkms = 1, [{'alive': False}, {'alive': True}]   # it stayed in until it went down
        elif what:
            pivot, pkms = 0, [{'alive': True, 'moves': [{'name': what, 'pp': 3}]}]
        else:
            pivot, pkms = 0, [{'alive': True, 'moves': []}]   # asleep: no move was revealed
        ai._learn_type({'round': 3, 'foe_team': {'pivot': pivot, 'pkms': pkms}})

    def test_the_game_teaches_the_same_thing(self):
        switched, stayed, slept, down = GeniusAI(seed=1), GeniusAI(seed=1), GeniusAI(seed=1), GeniusAI(seed=1)
        self._seen(switched, 'switch')
        self._seen(stayed, 'Giga Drain')
        self._seen(slept, None)
        self._seen(down, 'fainted')
        self.assertGreater(switched.types[2], bl.PRIOR[2])
        self.assertGreater(stayed.types[0], bl.PRIOR[0])
        self.assertGreater(down.types[0], bl.PRIOR[0])
        self.assertEqual(slept.types, list(bl.PRIOR))          # it could not act: its choice stayed hidden

    def test_a_forced_move_teaches_nothing(self):
        ai = GeniusAI(seed=1)
        self._seen(ai, 'Giga Drain', forced=True)
        self.assertEqual(ai.types, list(bl.PRIOR))
        self._seen(ai, 'Giga Drain', forced=False)
        self.assertGreater(ai.types[0], bl.PRIOR[0])


class ReadingTests(unittest.TestCase):
    """Hand made match-ups: the fire-against-grass example."""

    def _fire_vs_grass(self, kinds, deep=True, seed=1):
        game, me, foe = _battle(FIRE_LEAD, GRASS_LEAD, seed, deep)
        return _decide(me, kinds) + (me,)

    @quiet
    def test_it_reads_a_thinking_foe_and_keeps_the_initiative(self):
        action, report, me = self._fire_vs_grass(_sure(SOLID))
        self.assertEqual(action, ('switch', 1))          # Sceptile: it expects Swampert to come in
        self.assertGreater(report['foe'][0][0], 0.8)          # it is sure Swampert comes in
        self.assertEqual((me.ai.errors, me.ai.engine_errors), (0, 0))

    @quiet
    def test_it_takes_the_ko_against_a_foe_that_stays_in(self):
        action, report, me = self._fire_vs_grass(_sure(WILD))
        self.assertEqual(action[0], 'move')
        self.assertIn(action[1], ('Flamethrower', 'Fire Blast'))     # Lilligant is knocked out

    @quiet
    def test_it_does_not_read_a_foe_that_may_counter_read(self):
        action, report, me = self._fire_vs_grass(_sure(CANNY))
        self.assertEqual(action[0], 'move')              # it may stay in and hit what I switch to

    @quiet
    def test_it_plays_straight_until_it_knows_the_foe(self):
        action, report, me = self._fire_vs_grass(bl.PRIOR)
        self.assertEqual(action[0], 'move')              # nothing is read on the first turn

    @quiet
    def test_the_second_look_is_what_makes_the_read(self):
        """Who holds the initiative next turn is worth more than the static picture shows."""
        read = 'switch Sceptile'
        best = 'Fire Blast'
        _, plain, me = self._fire_vs_grass(_sure(SOLID), deep=False)
        gap_plain = _score(plain, read) - max(value for value, name in plain['options'] if name != read)
        _, deep, me = self._fire_vs_grass(_sure(SOLID), deep=True)
        gap_deep = _score(deep, read) - max(value for value, name in deep['options'] if name != read)
        self.assertGreater(gap_plain, -0.05)              # without it the two plays are a coin flip
        self.assertLess(gap_plain, 0.08)
        self.assertGreater(gap_deep, gap_plain + 0.03)

    @quiet
    def test_a_coverage_move_is_kept_for_what_the_foe_may_bring_in(self):
        landorus = _block('Landorus-Therian', 'Choice Scarf', 'Intimidate', '252 Atk / 4 SpD / 252 Spe',
                          'Jolly', ['Earthquake', 'Stone Edge', 'U-turn', 'Stealth Rock'])
        tornadus = _block('Tornadus-Therian', 'Life Orb', 'Regenerator', '252 SpA / 4 SpD / 252 Spe', 'Timid',
                          ['Hurricane', 'Focus Blast', 'U-turn', 'Taunt'])
        heatran = _block('Heatran', 'Leftovers', 'Flash Fire', '252 HP / 252 SpD', 'Calm',
                         ['Magma Storm', 'Earth Power', 'Toxic', 'Protect'])
        game, me, foe = _battle('\n\n'.join([landorus] + [FODDER] * 5),
                                '\n\n'.join([tornadus, heatran] + [FODDER] * 4))
        me.ai.types = _sure(SOLID)
        obs = me.get_state()
        with contextlib.redirect_stdout(io.StringIO()), Sandbox() as sb:
            me.ai.sandbox = sb
            ctx = me.ai._new_context(side_of(me), obs)
            mask = obs['my_team']['masks']['move']
            usable = [i for i, m in enumerate(me.get_pivot().move_infos) if mask[i]]
            smart = [a.label for a in SmartAI._my_actions(me.ai, ctx, ctx.side, obs, usable)]
            genius = [a.label for a in me.ai._my_actions(ctx, ctx.side, obs, usable)]
        self.assertNotIn('Earthquake', smart)            # the smart AI drops it: Tornadus is immune
        self.assertIn('Earthquake', genius)              # the reading AI keeps it for Heatran


def _stands(battle, generator=True):
    """Everything a simulated battle holds, and where it waits: the field (its generator only when ``generator`` is asked
    for: a copy the engine makes has one of its own), the round, the seats and their teams."""
    field = dict((name, value) for name, value in vars(battle.env).items() if generator or name != '_rng')
    return (_freeze(field), battle.round, None if battle.pending is None else battle.pending.kind, battle.done,
            tuple((seat.pivot, tuple(seat.alive), _freeze(tuple(vars(pkm) for pkm in seat.pkms))) for seat in battle.players))


class TheSecondLookOnACopy(unittest.TestCase):
    """The second look replays one more turn from the way the first one ended, on a copy of its own of the simulated
    battle (the field and the two seats copied as every simulated battle is made): every pair of leaf actions gets a copy,
    the battle of the first look stays where that one ended, and the copy draws from the sandbox.  The engine's own copy
    (``TurnFlow.clone``) of a simulated battle is kept as a property: it cost three and a half times the copy the
    simulation layer makes when it was measured, so the second look does not use it yet."""

    @staticmethod
    def _first_look(seat=0):
        """One pair of the first look, up to the battle it ended in: ``(the context, the AI, that battle, the leaf actions
        of both sides from it, the value of the pair)``.  The AI sits in seat ``seat``."""
        me = GeniusPlayer(ai=GeniusAI(seed=1))
        foe = RandomPlayer()
        game = SyncGame([me, foe] if seat == 0 else [foe, me])
        with contextlib.redirect_stdout(io.StringIO()):
            for player, text in ((me, FIRE_LEAD), (foe, GRASS_LEAD)):
                player.load_team(parse_team_sheet(text))
                for pkm in player.pkms:
                    pkm.calc_stat(game.g.env)
                player.set_team = lambda: None               # the teams are already in place
            _send_leads(game)
            obs = me.get_state()
            with Sandbox() as sb:
                me.ai.sandbox = sb
                ctx = me.ai._new_context(side_of(me), obs)
                battle = me.ai._root(ctx, {})
                me_s, foe_s = battle.players[seat], battle.players[1 - seat]
                seats = by_pid(me_s, foe_s)
                mine = me.ai._leaf_actions(ctx, battle.env, seats, me_s, foe_s.get_pivot(), False)
                theirs = me.ai._leaf_actions(ctx, battle.env, seats, foe_s, me_s.get_pivot(), True)
                value, over, battle = me.ai._play(ctx, battle, mine[0][0], theirs[0][0], 0.5, sb, -50.0, copy=False)
        return ctx, me.ai, battle, mine, theirs, value, over

    @quiet
    def test_every_pair_of_the_second_look_is_played_on_a_copy_of_its_own(self):
        for seat in (0, 1):
            with self.subTest(seat=seat):
                ctx, ai, battle, mine, theirs, value, over = self._first_look(seat)
                self.assertFalse(over)
                before = _stands(battle)
                rounds = 0
                for i, (mact, _, _) in enumerate(mine):
                    for j, (fact, _, _) in enumerate(theirs):
                        _, over, played = ai._play(ctx, battle, mact, fact, (0.5 + 0.29 * i + 0.47 * j) % 1.0,
                                                   ctx.sandbox, value)
                        self.assertIsNot(played, battle)              # a copy, never the battle of the first look
                        self.assertEqual((played.done, played.pending is None), (over, over))
                        stood = _stands(battle)
                        # the first look's battle did not move -- but for the round: the game that the simulations of a
                        # decision share counts the rounds played on the copies too
                        self.assertEqual(stood[0] + stood[2:], before[0] + before[2:])
                        rounds += 1
                        self.assertEqual(stood[1], before[1] + rounds)
                self.assertEqual((ai.errors, ai.engine_errors), (0, 0))

    @quiet
    def test_a_trapped_side_is_not_handed_a_switch(self):
        """Magnet Pull holds the foe's steel lead: the leaves of the second look hand that side no
        switch (pending issue 122: the estimate used to switch the trapped away in its evaluation)."""
        me = GeniusPlayer(ai=GeniusAI(seed=1))
        foe = RandomPlayer()
        game = SyncGame([me, foe])
        with contextlib.redirect_stdout(io.StringIO()):
            for player, text in ((me, MAGNET_LEAD), (foe, STEEL_LEAD)):
                player.load_team(parse_team_sheet(text))
                for pkm in player.pkms:
                    pkm.calc_stat(game.g.env)
                player.set_team = lambda: None
            _send_leads(game)
            obs = me.get_state()
            with Sandbox() as sb:
                me.ai.sandbox = sb
                ctx = me.ai._new_context(side_of(me), obs)
                battle = me.ai._root(ctx, {})
                me_s, foe_s = battle.players[0], battle.players[1]
                seats = by_pid(me_s, foe_s)
                mine = me.ai._leaf_actions(ctx, battle.env, seats, me_s, foe_s.get_pivot(), False)
                theirs = me.ai._leaf_actions(ctx, battle.env, seats, foe_s, me_s.get_pivot(), True)
            self.assertTrue(any(isinstance(act, dict) and act['type'] == ActionType.Switch
                                for act, _, _ in mine))          # my own side is free to switch
            self.assertFalse(any(isinstance(act, dict) and act['type'] == ActionType.Switch
                                 for act, _, _ in theirs))       # the trapped side is not

    @quiet
    def test_a_copy_draws_from_the_sandbox(self):
        """The generator of a copy is the copy's own: the second look gives the copy the sandbox again, so that the turn
        played on the copy is the turn played on the battle itself with the same generator."""
        ctx, ai, battle, mine, theirs, value, over = self._first_look()
        sb = ctx.sandbox
        from_copy, _, played = ai._play(ctx, battle, mine[0][0], theirs[0][0], 0.37, sb, value)
        self.assertGreater(sb.rng.n, 0)                               # the turn of the copy drew from the sandbox
        self.assertEqual(played.pending.kind, TURN)
        on_the_battle, _, _ = ai._play(ctx, battle, mine[0][0], theirs[0][0], 0.37, sb, value, copy=False)
        self.assertEqual(from_copy, on_the_battle)

    @quiet
    def test_the_seats_of_a_copy_are_answered_by_the_ai_s_pickers(self):
        """In the copy the seat the AI sits in is answered by what the AI would bring in and the other seat by what the
        foe is assumed to bring in; the actions go to the flow by ``pid``, whichever seat the AI sits in."""
        for seat in (0, 1):
            with self.subTest(seat=seat):
                ctx, ai, battle, mine, theirs, value, over = self._first_look(seat)
                asked = []
                ai._pick_me = lambda *args: asked.append(('me', args[2])) or 5       # (ctx, env, me, foe, sb)
                ai._pick_foe = lambda *args: asked.append(('foe', args[3])) or 3
                handed = []
                with mock.patch.object(genius_mod, 'replay_turn',
                                       lambda played, actions, pickers: handed.append((played, actions, pickers)) or False):
                    ai._play(ctx, battle, mine[0][0], theirs[0][0], 0.5, ctx.sandbox, value)
                played, actions, pickers = handed[0]
                self.assertIsNot(played, battle)
                self.assertEqual([type(player).__name__ for player in played.players], ['SimPlayer', 'SimPlayer'])
                self.assertEqual([player.pid for player in played.players], [0, 1])
                self.assertEqual(actions, {seat: mine[0][0], 1 - seat: theirs[0][0]})
                self.assertEqual((pickers[seat](None), pickers[1 - seat](None)), (5, 3))
                self.assertEqual(asked, [('me', played.players[seat]), ('foe', played.players[1 - seat])])
                self.assertEqual(ai.engine_errors, 0)

    @quiet
    def test_the_engine_can_copy_a_simulated_battle(self):
        """A simulated battle is a battle like any other: the engine's copy of it stands where it stands, is played on
        from there as the battle itself is, and has a sandbox of its own."""
        ctx, ai, battle, mine, theirs, value, over = self._first_look()
        before = _stands(battle, generator=False)
        copy = battle.clone()
        self.assertIsNot(copy, copy.env.rng)
        self.assertIsNot(copy.env.rng, ctx.sandbox)
        self.assertEqual(_stands(copy, generator=False), before)
        on_the_copy, over_copy, played = ai._play(ctx, copy, mine[0][0], theirs[0][0], 0.37, ctx.sandbox, value, copy=False)
        on_the_battle, over_battle, _ = ai._play(ctx, battle, mine[0][0], theirs[0][0], 0.37, ctx.sandbox, value, copy=False)
        self.assertEqual((on_the_copy, over_copy), (on_the_battle, over_battle))
        self.assertEqual((ai.errors, ai.engine_errors), (0, 0))


class LateGameTests(unittest.TestCase):
    """A Pokemon out of PP Struggles: that has to be what is replayed, or the late game never ends."""

    @staticmethod
    def _out_of_pp(foe):
        for mon in foe.pkms:
            mon.pp = [0] * len(mon.pp)

    @quiet
    def test_a_foe_without_pp_is_expected_to_struggle(self):
        game, me, foe = _battle(FIRE_LEAD, GRASS_LEAD)
        self._out_of_pp(foe)
        obs = me.get_state()
        with contextlib.redirect_stdout(io.StringIO()), Sandbox() as sb:
            me.ai.sandbox = sb
            ctx = me.ai._new_context(side_of(me), obs)
            replies = me.ai._foe_actions(ctx, ctx.foe[ctx.foe_pivot])
        names = [fa[1]['name'] for fa in replies if fa[0] == 'move']
        self.assertIn('Struggle', names)
        self.assertNotIn('pass', [fa[0] for fa in replies])

    @quiet
    def test_it_finishes_a_foe_that_can_only_struggle(self):
        mamo = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', '252 HP / 252 Atk', 'Adamant',
                      ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'])
        umbreon = _sheet('Umbreon', 'Leftovers', 'Synchronize', '252 HP / 252 SpD', 'Calm',
                         ['Foul Play', 'Toxic', 'Protect', 'Wish'])
        game, me, foe = _battle(mamo, umbreon)
        self._out_of_pp(foe)
        self.assertEqual(game.play(), 'ok')
        self.assertLess(game.g.Round, 40)                # no drifting through equal-valued turns
        self.assertFalse(any(foe.alive))
        self.assertEqual((me.ai.errors, me.ai.engine_errors), (0, 0))


def _replay_game(engine_seed, spec_a, spec_b, team_a, team_b, ai_seed):
    """A game of ``LiveGameTests._battle`` played to the end, the same one every time.

    The engine's randomness is seeded, and the AIs get no time budget: a busy machine
    would otherwise make them take fewer samples and decide (and learn) differently, so
    what the Genius believes after the game was a matter of luck.  Returns ``(result,
    game, a, b)``; the state of the random generator is given back afterwards.
    """
    state = REAL_RANDOM.getstate()
    REAL_RANDOM.seed(engine_seed)
    try:
        game, a, b = LiveGameTests._battle(spec_a, spec_b, team_a, team_b, ai_seed)
        for player in game.g.players:
            if getattr(player, 'ai', None) is not None:
                player.ai.time_budget = float('inf')
        result = game.run()
    finally:
        REAL_RANDOM.setstate(state)
    return result, game, a, b


class LiveGameTests(unittest.TestCase):
    """Whole battles through the engine loop: legal actions, and a live battle never touched."""

    @staticmethod
    def _battle(spec_a, spec_b, team_a, team_b, seed):
        a = load_player(spec_a, seed, team_a, 4)
        b = Stayer() if spec_b == 'Stayer' else load_player(spec_b, seed + 1, team_b, None)
        game = SyncGame([a, b])
        if spec_b == 'Stayer':
            b.load_team(read_team_by_id(team_b))
            for pkm in b.pkms:
                pkm.calc_stat(game.g.env)
            b.set_team = lambda: None                 # the team is already in place
        return game, a, b

    @quiet
    def test_whole_games_are_played_with_legal_actions(self):
        # Through _replay_game, like the tests below: with the engine's randomness unseeded
        # and the Genius's second look cut short on a busy machine, "it won" was luck.
        for seed, teams in zip((11, 23), ((PRESETS[0], PRESETS[1]), (PRESETS[2], PRESETS[3]))):
            result, game, genius, other = _replay_game(
                seed, 'GeniusPlayer', 'RandomPlayer', teams[0], teams[1], seed)
            self.assertEqual(result, 'ok')
            self.assertEqual((genius.ai.errors, genius.ai.engine_errors), (0, 0))
            self.assertTrue(any(genius.alive))            # it won

    @quiet
    def test_it_learns_what_the_opponent_is_like_over_a_game(self):
        # these two teams can stall each other (walls without attacking PP left): a round limit is no failure
        # (engine seed 7: the game is decided and the belief moves clearly off its starting point)
        result, game, genius, other = _replay_game(7, 'GeniusPlayer', 'SmartPlayer', PRESETS[0], PRESETS[1], 7)
        self.assertIn(result, ('ok', 'timeout'))
        self.assertEqual((genius.ai.errors, genius.ai.engine_errors), (0, 0))
        # it answers the situation, so no kind describes it perfectly: all that can be
        # counted on is that the belief moved off its starting point
        self.assertGreater(max(abs(a - b) for a, b in zip(genius.ai.types, bl.PRIOR)), 0.05)

    @quiet
    def test_it_learns_that_a_foe_never_switches(self):
        result, game, genius, stayer = _replay_game(4, 'GeniusPlayer', 'Stayer', PRESETS[1], PRESETS[0], 9)
        self.assertIn(result, ('ok', 'timeout'))
        self.assertGreater(genius.ai.types[0], bl.PRIOR[0] + 0.1)

    @quiet
    def test_decisions_never_touch_the_live_battle(self):
        game, genius, other = self._battle('GeniusPlayer', 'RandomPlayer', PRESETS[1], PRESETS[0], 5)
        checks = [0]

        def guard(fn):
            def wrapped(*args, **kwargs):
                before = _live_state(game)
                action = fn(*args, **kwargs)
                self.assertEqual(_live_state(game), before, 'the live battle changed during a decision')
                self.assertIs(utils_mod.random, REAL_RANDOM)
                self.assertIs(pkm_mod.random, REAL_RANDOM)
                checks[0] += 1
                return action
            return wrapped

        genius.ai.decide_action = guard(genius.ai.decide_action)
        genius.ai.decide_switch = guard(genius.ai.decide_switch)
        self.assertEqual(game.run(), 'ok')
        self.assertGreater(checks[0], 10)

    @quiet
    def test_a_mirror_match_never_breaks(self):
        game, a, b = self._battle('GeniusPlayer', 'GeniusPlayer', PRESETS[0], PRESETS[1], 6)
        self.assertIn(game.run(), ('ok', 'timeout'))        # a stall is possible (see above), an abort is not
        self.assertEqual((a.ai.errors, b.ai.errors), (0, 0))
        self.assertEqual((a.ai.engine_errors, b.ai.engine_errors), (0, 0))

    @quiet
    def test_two_of_them_deciding_at_the_same_time(self):
        first = self._battle('GeniusPlayer', 'RandomPlayer', PRESETS[0], PRESETS[1], 3)[0]
        second = self._battle('GeniusPlayer', 'RandomPlayer', PRESETS[2], PRESETS[3], 4)[0]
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
            thread.join(120)
        for game, action in zip((first, second), results):     # gen_valid_action already validated them
            self.assertIsNotNone(action)
            self.assertEqual((game.g.players[0].ai.errors, game.g.players[0].ai.engine_errors), (0, 0))
        self.assertIs(utils_mod.random, REAL_RANDOM)


class PlayerTests(unittest.TestCase):
    def test_it_builds_with_and_without_the_second_look(self):
        self.assertTrue(GeniusPlayer().ai.deep)
        self.assertFalse(GeniusPlayer(deep=False).ai.deep)
        self.assertIsInstance(GeniusPlayer().ai, GeniusAI)


if __name__ == '__main__':
    unittest.main()
