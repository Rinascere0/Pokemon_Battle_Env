"""The hypotheses of the strategy AI about what the information contract no longer tells a seat
(``ai.smart_ai.model``, ``ai.smart_ai.evaluate``).

Run from the repository root::

    python -m unittest tests.test_smart_ai_told -v

They need nothing but the engine itself: no pytest, no network.
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.mon import add_status                                          # noqa: E402
from engine.observe import observe                                         # noqa: E402
from engine.project import project                                         # noqa: E402
from engine.turn import side_of                                             # noqa: E402
from ai.genius_ai import brain as genius_mod                                   # noqa: E402
from ai.genius_ai.brain import GeniusAI                                       # noqa: E402
from ai.smart_ai.sim import simulated_battle                                  # noqa: E402
from ai.smart_ai import brain as brain_mod                                   # noqa: E402
from ai.smart_ai import evaluate as ev                                      # noqa: E402
from ai.smart_ai import knowledge as kn                                     # noqa: E402
from ai.smart_ai.model import FoeMon, Memory, sleep_left, sleep_odds         # noqa: E402
from ai.smart_ai.sim import Sandbox, SeqRandom, SimGame, SimPlayer           # noqa: E402
from main.player import GeniusPlayer, SmartPlayer                            # noqa: E402
import tests.test_smart_ai as smart_tests                                     # noqa: E402
from tests.test_smart_ai import SWEEPER, _action_of, _send_leads, quiet       # noqa: E402
# (BehaviourTests is reached through the module, not imported by name: a TestCase class in the namespace of this file would be
# collected from here a second time, and its tests would run twice in the whole suite)

# a foe seen asleep at the first decision, then at the second, ...: what it may still sleep (this round counted),
# and of that the chance it wakes and acts this round and the mean of the rounds it still sleeps
SLEEP = [((1, 3), (0.0, 2.0)), ((1, 3), (0.0, 2.0)), ((0, 2), (1.0 / 3, 1.0)), ((0, 1), (0.5, 0.5)), ((0, 0), (1.0, 0.0))]
ASLEEP = {'name': 'Magikarp', 'hp_perc': 1.0, 'alive': True, 'status': 'slp', 'status_turn': 0}


def _seen_asleep(seen):
    """A memory of a foe that was on the field and asleep at ``seen`` decisions, one to a round."""
    memory = Memory()
    for round_no in range(1, seen + 1):
        memory.track_pivot(0, round_no, asleep=True)
    return memory


def _template():
    """The AI's attribute template of a freshly built Pokemon."""
    with contextlib.redirect_stdout(io.StringIO()):
        game, smart, foe = smart_tests.BehaviourTests._battle(SWEEPER)
    return smart.ai.template


class TheCountOfSleep(unittest.TestCase):

    def test_the_table(self):
        for seen in range(7):
            span = sleep_left(seen)
            self.assertEqual((span, sleep_odds(span)), SLEEP[min(seen, 4)], seen)

    def test_the_memory_counts_the_decisions_one_to_a_round(self):
        memory = Memory()
        memory.track_pivot(2, 1, asleep=True)
        self.assertEqual((memory.slept, memory.pivot_seen), (1, 1))
        memory.track_pivot(2, 1, asleep=True)
        self.assertEqual(memory.slept, 1)              # a second decision in the same round (a forced switch)
        memory.track_pivot(2, 2, asleep=True)
        self.assertEqual(memory.slept, 2)
        memory.track_pivot(2, 3, asleep=False)
        self.assertEqual(memory.slept, 0)              # it woke
        memory.track_pivot(2, 4, asleep=True)
        self.assertEqual(memory.slept, 1)
        memory.track_pivot(4, 5, asleep=True)
        self.assertEqual((memory.slept, memory.pivot_seen), (1, 1))   # another sleeper came in: a count of its own
        memory.track_pivot(4, 6, asleep=True)
        self.assertEqual(memory.slept, 2)
        memory.track_pivot(2, 7, asleep=True)
        self.assertEqual(memory.slept, 1)              # and the first one, back, starts again


class AHypotheticalSleep(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.template, cls.seat = _template(), SimPlayer(1, SimGame())

    def _foe(self, seen, **info):
        estimate = FoeMon(dict(ASLEEP, **info), 0, _seen_asleep(seen))
        estimate.prepare(self.template)
        return estimate

    def test_what_the_estimate_says_of_a_sleeper_whose_sleep_is_not_told(self):
        for seen in range(6):
            span, odds = SLEEP[min(seen, 4)]
            estimate = self._foe(seen)
            self.assertEqual(estimate.sleep, span, seen)
            root = estimate.spawn(self.seat)           # the static picture: not told, so nothing is left ...
            self.assertEqual((root.status, root.status_turn), ('slp', 0))
            self.assertEqual(root.__dict__['_asleep'], odds, seen)   # ... but the evaluation reads the hypothesis
            self.assertEqual(ev.act_prob(root), odds[0], seen)
            self.assertAlmostEqual(ev.status_penalty(root), 0.12 * min(odds[1], 3), places=9)

    def test_every_simulation_draws_a_length_within_what_is_left(self):
        samples = 900
        for seen in range(5):
            span, odds = SLEEP[min(seen, 4)]
            estimate = self._foe(seen)
            draws = [estimate.spawn(self.seat, rng=SeqRandom((s + 0.5) / samples)).status_turn for s in range(samples)]
            self.assertEqual((min(draws), max(draws)), span, seen)
            self.assertAlmostEqual(sum(draws) / float(samples), odds[1], delta=0.06, msg=seen)     # the mean ...
            self.assertAlmostEqual(draws.count(0) / float(samples), odds[0], delta=0.06, msg=seen)  # ... and the waking

    def test_a_sleeper_whose_count_is_told_is_taken_at_its_word(self):
        estimate = self._foe(3, status_turn=2)
        self.assertIsNone(estimate.sleep)
        root = estimate.spawn(self.seat, rng=SeqRandom(0.25))
        self.assertEqual((root.status_turn, '_asleep' in root.__dict__), (2, False))
        self.assertEqual((ev.act_prob(root), ev.status_penalty(root)), (0.0, 0.24))

    def test_one_that_is_awake_is_not_a_sleeper(self):
        estimate = self._foe(4, status=None)
        self.assertIsNone(estimate.sleep)
        root = estimate.spawn(self.seat, rng=SeqRandom(0.25))
        self.assertEqual((ev.act_prob(root), '_asleep' in root.__dict__), (1.0, False))

    def test_a_sleeper_on_the_bench_has_a_count_of_its_own(self):
        memory = _seen_asleep(3)                       # the one on the field (0) was seen asleep three times ...
        estimate = FoeMon(dict(ASLEEP, hp_perc=0.5), 1, memory)
        self.assertEqual(estimate.sleep, (1, 3))       # ... another Pokemon asleep on the bench counts as seen once,
        self.assertEqual(FoeMon(dict(ASLEEP, hp_perc=0.5), 0, memory).sleep, (0, 1))   # whatever the field one's count
        memory = _seen_asleep(3)
        memory.slept = 0                               # the one on the field woke: a bench sleeper is seen once still
        self.assertEqual(FoeMon(dict(ASLEEP, hp_perc=0.5), 1, memory).sleep, (1, 3))


class ASubstituteToldAsAFlag(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.template = _template()

    def _spawned(self, value):
        estimate = FoeMon(dict(ASLEEP, status=None, vstatus={'substitute': value}), 0, Memory())
        estimate.prepare(self.template)
        return estimate.spawn(SimPlayer(1, SimGame()))

    def test_a_flag_is_the_blood_of_a_new_substitute(self):
        mon = self._spawned(1)
        self.assertEqual(mon.vstatus['substitute'], mon.maxHP * 0.25)
        self.assertAlmostEqual(ev.mon_value(mon), 1.0 + 0.125, places=9)   # valued as a new one is

    def test_a_count_that_is_told_stands(self):
        self.assertEqual(self._spawned(40.0).vstatus['substitute'], 40.0)


class AWishOfTheFoeToldByItsRounds(unittest.TestCase):

    @quiet
    def test_in_a_world_it_heals_half_of_what_the_foe_on_the_field_is_estimated_at(self):
        game, smart, foe = smart_tests.BehaviourTests._battle(SWEEPER)
        _send_leads(game)
        game.g.env.slot_condition[foe.pid]['Wish'] = {'turn': 1, 'val': 999}   # the wisher's half: the engine's
        obs = project(game.g, smart.pid)
        self.assertEqual(obs['env']['slotcond'][foe.pid]['Wish'], {'turn': 1})             # told by its rounds only
        with contextlib.redirect_stdout(io.StringIO()), Sandbox() as box:
            smart.ai.sandbox = box
            ctx = smart.ai._new_context(side_of(smart), obs)
            wish = ctx.env0.slot_condition[foe.pid]['Wish']
            self.assertEqual((wish['turn'], wish['val']), (1, 0.5 * ctx.foe[ctx.foe_pivot].stats['hp']))
            usable = [i for i in range(len(ctx.side.get_pivot().move_infos)) if obs['my_team']['masks']['move'][i]]
            acts = smart.ai._my_actions(ctx, ctx.side, obs, usable)
            move = ctx.foe[ctx.foe_pivot].moves[0]['move']
            # the turn the Wish fires in is simulated: the engine reads the heal, and finds one
            smart.ai._simulate(ctx, acts[0], 'move', move, None, 0.5, {}, box, -50.0)
            self.assertEqual(smart.ai.engine_errors, 0)


class TheItemAsTold(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.template = _template()

    def test_the_prior_only_while_nothing_is_told(self):
        info = {'name': 'Kartana', 'hp_perc': 1.0, 'alive': True}
        self.assertEqual(kn.usage_prior('kartana')['item'], 'Choice Scarf')
        self.assertEqual(FoeMon(info, 2, Memory()).item, 'Choice Scarf')                  # the usage statistics
        self.assertEqual(FoeMon(dict(info, item='unrevealed'), 2, Memory()).item, 'Choice Scarf')
        self.assertEqual(FoeMon(dict(info, item='Leftovers'), 2, Memory()).item, 'Leftovers')   # announced: held
        self.assertIsNone(FoeMon(dict(info, item=None), 2, Memory()).item)                # announced: gone

    def test_what_was_told_is_not_corrected_by_what_was_measured(self):
        info = {'name': 'Kartana', 'hp_perc': 1.0, 'alive': True}
        memory = Memory()
        memory.no_scarf[2] = True                       # its hits say it does not hold the Scarf the prior gives it
        self.assertIsNone(FoeMon(info, 2, memory).item)
        told = FoeMon(dict(info, item='Choice Scarf'), 2, memory)
        self.assertEqual(told.item, 'Choice Scarf')     # it was announced: what was told stands
        told.prepare(self.template)
        self.assertEqual(told.spawn(SimPlayer(1, SimGame())).item, 'Choice Scarf')


class InABattle(unittest.TestCase):
    """The foe asleep in a battle the engine plays, seen through the projection."""

    def _at_a_decision(self):
        game, smart, foe = smart_tests.BehaviourTests._battle(SWEEPER)
        _send_leads(game)
        target = foe.get_pivot()
        self.assertTrue(add_status(game.g.log, target, game.g.env, game.g.players, 'slp'))
        self.assertIn(target.status_turn, (1, 2, 3))    # the engine drew how long it sleeps ...
        return game, smart, foe

    @staticmethod
    def _told(game, smart):
        return project(game.g, smart.pid)               # ... and the seat is not told it

    def _world(self, game, smart, foe, rounds=0):
        obs = self._told(game, smart)
        self.assertEqual(obs['foe_team']['pkms'][foe.pivot]['status_turn'], 0)
        obs['round'] += rounds                          # the AI's own count: one more decision, one round later
        with contextlib.redirect_stdout(io.StringIO()), Sandbox() as box:
            smart.ai.sandbox = box
            return smart.ai._new_context(side_of(smart), obs)

    @quiet
    def test_the_world_is_made_of_the_hypothesis(self):
        game, smart, foe = self._at_a_decision()
        ctx = self._world(game, smart, foe)
        self.assertEqual(ctx.foe[ctx.foe_pivot].sleep, (1, 3))            # seen asleep once
        root = ctx.foe0.get_pivot()
        self.assertEqual((root.status, root.status_turn, root.__dict__['_asleep']), ('slp', 0, (0.0, 2.0)))
        self.assertEqual((ev.act_prob(root), ev.status_penalty(root)), (0.0, 0.24))
        worlds = [ctx] + [self._world(game, smart, foe, rounds=n) for n in (1, 2, 3)]   # still asleep, decision after decision
        self.assertEqual([w.foe[w.foe_pivot].sleep for w in worlds], [(1, 3), (0, 2), (0, 1), (0, 0)])
        self.assertEqual([ev.act_prob(w.foe0.get_pivot()) for w in worlds], [0.0, 1.0 / 3, 0.5, 1.0])

    @quiet
    def test_two_lengths_of_the_same_sleep_make_the_same_world(self):
        first, second = self._at_a_decision(), self._at_a_decision()
        first[2].get_pivot().status_turn, second[2].get_pivot().status_turn = 1, 3
        def truth(pair):
            return observe(pair[0].g, pair[1].pid)['foe_team']['pkms'][pair[2].pivot]['status_turn']
        told = lambda pair: [info['status_turn'] for info in self._told(pair[0], pair[1])['foe_team']['pkms']]   # noqa: E731
        self.assertEqual((truth(first), truth(second)), (1, 3))          # the truth differs ...
        self.assertEqual(told(first), told(second))                      # ... what the seat is told does not
        self.assertNotIn(1, told(first))                                 # and nothing of the lengths is there
        worlds = []
        for game, smart, foe in (first, second):
            with contextlib.redirect_stdout(io.StringIO()), Sandbox() as box:
                smart.ai.sandbox = box
                ctx = smart.ai._new_context(side_of(smart), self._told(game, smart))
            root = ctx.foe0.get_pivot()
            worlds.append((ctx.foe[ctx.foe_pivot].sleep, root.status_turn, root.__dict__.get('_asleep')))
        self.assertEqual(worlds[0], worlds[1])                          # ... and the world does not

    def _at_a_sleeping_foe(self, player):
        """A battle of ``SWEEPER`` against fodder with the foe asleep, told as the seat is told, and the world of a
        decision of it (``SmartPlayer``, or ``GeniusPlayer`` in the same seat)."""
        game, smart, foe = smart_tests.BehaviourTests._battle(SWEEPER)
        if player is GeniusPlayer:
            smart.ai = GeniusAI(seed=1)                   # the same seat, deciding as Genius
            smart.ai.on_team_loaded(smart)
        _send_leads(game)
        self.assertTrue(add_status(game.g.log, foe.get_pivot(), game.g.env, game.g.players, 'slp'))
        return game, smart, self._told(game, smart)

    def _decided_world(self, game, smart, obs):
        """The world of the decision, in a sandbox of its own."""
        with contextlib.redirect_stdout(io.StringIO()), Sandbox() as box:
            smart.ai.sandbox = box
            return smart.ai._new_context(side_of(smart), obs), box

    def _left_in(self, battles, smart):
        """What the foe's sleeper has left in each simulated battle handed to the engine's turn."""
        return [battle.players[1 - smart.pid].get_pivot().status_turn for battle in battles]

    @quiet
    def test_every_simulation_of_the_first_look_draws_the_length_of_the_sleep(self):
        """SmartAI: each simulation draws, from its own stratified base, how long the sleeper has left (one to three at
        the first sighting: never nothing, or every simulation would have it wake)."""
        game, smart, obs = self._at_a_sleeping_foe(SmartPlayer)
        ctx, box = self._decided_world(game, smart, obs)
        usable = [i for i in range(len(ctx.side.get_pivot().move_infos)) if obs['my_team']['masks']['move'][i]]
        acts = smart.ai._my_actions(ctx, ctx.side, obs, usable)
        move = ctx.foe[ctx.foe_pivot].moves[0]['move']
        battles = []
        with mock.patch.object(brain_mod, 'replay_turn', lambda battle, actions, pickers: battles.append(battle) or False):
            for s in range(300):
                smart.ai._simulate(ctx, acts[0], 'move', move, None, (s + 0.5) / 300, {}, box, -50.0)
        drawn = self._left_in(battles, smart)
        self.assertEqual((len(drawn), sorted(set(drawn))), (300, [1, 2, 3]))
        self.assertEqual([drawn.count(n) for n in (1, 2, 3)], [100, 100, 100])

    @quiet
    def test_every_battle_of_the_second_look_is_made_with_a_draw_too(self):
        """GeniusAI: the root of its second look draws as the first look does, from the base of that sample."""
        game, smart, obs = self._at_a_sleeping_foe(GeniusPlayer)
        ctx, _ = self._decided_world(game, smart, obs)
        made = []
        with mock.patch.object(genius_mod, 'simulated_battle',
                               lambda game_, env, players: made.append(simulated_battle(game_, env, players)) or made[-1]):
            for k in range(300):
                smart.ai._root(ctx, {}, (k + 0.5) / 300)
        drawn = self._left_in(made, smart)
        self.assertEqual((len(drawn), sorted(set(drawn))), (300, [1, 2, 3]))

    @quiet
    def test_it_decides_against_a_sleeping_foe(self):
        game, smart, foe = self._at_a_decision()
        self.assertIn(_action_of(smart)[0], 'move')
        self.assertEqual((smart.ai.errors, smart.ai.engine_errors), (0, 0))


if __name__ == '__main__':
    unittest.main()
