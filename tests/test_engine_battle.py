"""One battle as one object (``engine/battle.py``): a ``Battle`` around the turns, answers checked as a whole,
what a seat may hand in and what it sees, a copy, how it ended (stage 3c of the architecture refactor); and every
step of it answering a ``Transition``: the events of the step and where the battle stands (stage 3d).

Run from the repository root::

    python -m unittest tests.test_engine_battle -v

What it holds:

* A battle driven through ``Battle`` is the battle driven through the flow, as the training environment drove it
  before: at every stop of the twelve battles of ``tests/test_engine_turn.py`` two copies of the battle are driven
  on, one by the flow and one by the ``Battle`` -- half of the battles stopped between two rounds, as the training
  environment stops them; a switch inside the turn handed to ``step`` or made and ``served``; a move handed in by
  its slot to the ``Battle`` and as itself to the flow -- and the request waited for and everything the engine
  keeps are the same.
* A batch that is not taken is refused as a whole and leaves everything as it was: the picture of the engine, the
  request, where the generator is.  The battle then goes on as one that was never refused.
* A move handed in as itself (the move, a Z move converted already, Struggle) is checked and left as it is, and
  the battle is the one of the move handed in by its slot.
* ``legal``, ``observe``, ``clone`` and ``result`` answer what they should.
* The training environment drives the battle and no longer the flow.
* Every step answers a ``Transition``: the events of the step are those the flow told on a copy driven the way
  the environment kept its own place in the log, at every stop (a switch inside the turn made by the driver
  among them); over a whole battle each event comes once, in order; nothing is waited for between two rounds and
  the result comes with the step that ended the battle; a copy starts at the copy; a refused batch and a step in
  which the engine raised answer nothing (``told_so_far`` has what was told); a log that keeps no events answers
  none; ``BattleEnv.events`` is what the environment always handed out.
"""
import ast
import inspect
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                     # noqa: E402
from engine import legality                                                      # noqa: E402
from engine.battle import Battle, Refused, Result, Transition                    # noqa: E402
from engine.events import emit                                                   # noqa: E402
from engine.turn import IN_TURN, LEAD, TURN                                      # noqa: E402
from lib.const import ActionType, logType                                        # noqa: E402
from lib.functions import gen_z_move                                             # noqa: E402
from tests.battle_steps import requests                                          # noqa: E402
from tests.test_smart_ai import quiet                                            # noqa: E402
import ai.arena as arena                                                         # noqa: E402
import ai.neural.env as neural_env                                               # noqa: E402
from ai.smart_ai.sim import NullLog                                              # noqa: E402
import tests.test_engine_queries as query_tests                                  # noqa: E402
import tests.test_engine_turn as flow_tests                                      # noqa: E402

ENV = os.path.join(ROOT, 'ai', 'neural', 'env.py')


def _said(request):
    """A request as data that compares (``None`` stays ``None``)."""
    return None if request is None else (request.kind, request.seats, request.id)


def _by_slot(player, action):
    """A validated action of a seat (a move as itself, or Struggle) as the training environment hands moves to the
    battle: by its slot."""
    if action['type'] == ActionType.Switch:
        return dict(action)
    move = action['item']
    slot = next((i for i, kept in enumerate(player.get_pivot().move_infos) if kept is move), 0)
    return {'type': action['type'], 'item': slot}


def _at_a_turn(sheets=(flow_tests.SWEEPER, flow_tests.FODDER)):
    """A battle waiting for the actions of its first turn."""
    flow = flow_tests._battle(*sheets).flow
    flow_tests._reach(flow, flow_tests.Plan({}), TURN)
    return flow


def _kept(log):
    """Every event a log that keeps them turn by turn kept, in their order."""
    return [event for turn in log.turns for event in turn] + list(log.turn)


def _loser_of(flow):
    """The seat that lost, as the log names it."""
    return next(pid for pid, player in enumerate(flow.players) if flow.log.loser == player.name)


class _KeepsText(object):
    """A log of the other kind, as the battle log of the window is to the engine: told of every event, it makes
    something else of them and keeps no events to hand out (it answers neither ``position`` nor ``kept_since``)."""

    latency = 0
    loser = None

    def __init__(self):
        self.told = 0

    def reset(self, players=()):
        self.told = 0

    def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
        self.told += 1

    def step_print(self):
        pass


class ABattleAndTheTurnsItHolds(unittest.TestCase):
    """``Battle`` drives the flow; what the battle comes to is what it came to when the flow was driven itself."""

    @quiet
    def test_at_every_stop_of_battles_of_many_mechanics(self):
        """The twelve battles of ``tests/test_engine_turn.py`` (U-turn, Roar, Pursuit, the Eject Button, a Mega
        Evolution, a Z move, Emergency Exit, Imposter, Future Sight, the rocks), played on: at every stop two copies
        of the battle are made, the flow is driven on one as the training environment drove it, the ``Battle`` on
        the other."""
        stops, compared, calls, kinds, inside = 0, 0, 0, set(), [0, 0]
        for index, (sheet_a, sheet_b, moves, kind, steady) in enumerate(flow_tests.BATTERY):
            flow = flow_tests._battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            between = index % 2 == 1                             # every other battle stops between two rounds
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                kinds.add(flow.pending.kind)
                answers = dict((pid, plan.action(flow, pid)) for pid in flow.pending.seats)       # a move as itself
                handed = dict((pid, dict(answer)) for pid, answer in answers.items())
                two = query_tests.TwoCopies(self, flow, '%s, stop %d' % (where, stops))
                two.a.flow.stop_between_rounds = between
                two.a.flow.submit(dict((pid, dict(answer)) for pid, answer in answers.items()))
                if two.a.flow.pending is None and not two.a.flow.done:
                    two.a.flow.next_round()
                battle = Battle.around(two.b.flow)
                battle.stop_between_rounds = between
                request = battle.pending
                if request.kind == IN_TURN and inside[0] > inside[1]:
                    # as the training environment does it: the driver makes the switch, then serves the request
                    pid = request.seats[0]
                    player = two.b.players[pid]
                    two.b.utils.check_switch(two.b.env, [player, two.b.players[1 - pid]], [handed[pid], None], check=False)
                    found = battle.served(request.id)
                    inside[1] += 1
                else:
                    found = battle.step(request.id, dict((pid, _by_slot(two.b.players[pid], answer))
                                                         for pid, answer in answers.items()))
                    inside[0] += request.kind == IN_TURN
                if found.request is None and not battle.done:
                    self.assertTrue(between, '%s, stop %d: the battle stopped between two rounds' % (where, stops))
                    found = battle.next_round()
                self.assertEqual(_said(found.request), _said(two.a.flow.pending), '%s, stop %d' % (where, stops))
                self.assertEqual((battle.done, battle.round), (two.a.flow.done, two.a.flow.round),
                                 '%s, stop %d' % (where, stops))
                # a Future Sight aimed in this step is kept keyed by the Pokemon that aims it (pending issue 24):
                # the two copies are made plain, as ``TwoCopies`` makes them before its first comparison
                query_tests._plain(two.a.flow)
                query_tests._plain(two.b.flow)
                two.done()
                calls += 1
                compared += 1
                flow.submit(handed)
        self.assertEqual(kinds, {LEAD, TURN, flow_tests.REPLACE, IN_TURN})
        self.assertEqual((compared, calls), (stops, stops))
        self.assertGreaterEqual(compared, 600)
        self.assertGreaterEqual(inside[0], 5)                               # switches inside the turn handed to step
        self.assertGreaterEqual(inside[1], 5)                               # ... and made, then served

    @quiet
    def test_a_batch_that_is_not_taken_is_refused_as_a_whole(self):
        """At a turn: every answer is checked before anything is touched.  A batch with a wrong request id, a seat
        missing or one too many, a seat that was not asked, a seat that handed in nothing, a move that may not be
        chosen, a switch to a place that may not be sent in, a dict that is no move of the Pokemon -- each is
        refused, and the battle is as it was."""
        flow = _at_a_turn()
        battle = Battle.around(flow)
        request = battle.pending
        self.assertEqual(request.kind, TURN)
        plan = flow_tests.Plan({})
        good = dict((pid, plan.action(flow, pid)) for pid in request.seats)
        flow.players[1].get_pivot().can_switch = False             # trapped: its switch, as an action of a turn, is refused
        bad = [
            ('the request id', request.id + 1, dict((pid, dict(answer)) for pid, answer in good.items())),
            ('a seat missing', request.id, {0: dict(good[0])}),
            ('a seat too many', request.id, dict(list(good.items()) + [(2, {'type': ActionType.Switch, 'item': 0})])),
            ('a seat that was not asked', request.id, {0: dict(good[0]), 7: dict(good[1])}),
            ('nothing handed in', request.id, {0: dict(good[0]), 1: None}),
            ('a slot that is no move slot', request.id, {0: dict(good[0]), 1: {'type': ActionType.Common, 'item': 4}}),
            ('the Mega move, which is not to be had', request.id,
             {0: dict(good[0]), 1: {'type': ActionType.Mega, 'item': 0}}),
            ('the Z move, which is not to be had', request.id, {0: dict(good[0]), 1: {'type': ActionType.Z_Move, 'item': 1}}),
            ('the place on the field', request.id,
             {0: dict(good[0]), 1: {'type': ActionType.Switch, 'item': flow.players[1].pivot}}),
            ('a switch of a Pokemon that may not be switched out, as an action of a turn', request.id,
             {0: dict(good[0]), 1: {'type': ActionType.Switch, 'item': 1}}),
            ('a dict that is no move of the Pokemon', request.id,
             {0: dict(good[0]), 1: {'type': ActionType.Common, 'item': dict(Moves['flamethrower'])}}),
        ]
        self.assertIsNone(battle.result)
        before = flow_tests._picture(flow)
        for name, batch_id, batch in bad:
            with self.assertRaises(Refused, msg=name) as caught:
                battle.step(batch_id, batch)
            self.assertIsInstance(caught.exception, ValueError, name)
            self.assertTrue(str(caught.exception), name)
            self.assertEqual((flow_tests._picture(flow), _said(battle.pending), battle.done),
                             (before, _said(request), False), name)
        twin = flow.clone()
        twin.submit(dict((pid, dict(answer)) for pid, answer in good.items()))
        found = battle.step(request.id, dict((pid, _by_slot(flow.players[pid], answer)) for pid, answer in good.items()))
        self.assertEqual(_said(found.request), _said(twin.pending))
        self.assertEqual(flow_tests._picture(flow), flow_tests._picture(twin))      # as if nothing had been refused

    @quiet
    def test_a_switch_is_waited_for(self):
        """At the lead: a move handed in is refused (a switch is waited for), ``served`` is refused, and so is
        ``next_round`` before a round ended."""
        flow = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER).flow
        battle = Battle.around(flow)
        request = battle.pending
        self.assertEqual(request.kind, LEAD)
        before = flow_tests._picture(flow)
        with self.assertRaises(Refused) as caught:
            battle.step(request.id, {0: {'type': ActionType.Common, 'item': 0}, 1: {'type': ActionType.Switch, 'item': 0}})
        self.assertEqual(str(caught.exception), 'seat 0: a switch is waited for')
        with self.assertRaises(Refused) as caught:
            battle.served(request.id)
        self.assertIn('waits for lead, not for a switch inside the turn', str(caught.exception))
        with self.assertRaises(RuntimeError):
            battle.next_round()
        self.assertEqual(flow_tests._picture(flow), before)
        found = battle.step(request.id, {1: {'type': ActionType.Switch, 'item': 2}, 0: {'type': ActionType.Switch, 'item': 1}})
        self.assertEqual(found.request.kind, TURN)

    @quiet
    def test_the_limit_of_the_pokemon_on_the_field_is_not_asked_of_a_replacement(self):
        """A switch the engine asks for -- a Pokemon sent in for one that fainted, a lead -- is taken whatever the
        Pokemon on the field may do: that it may not be switched out is asked of a switch that is the seat's action of
        a turn only, as the seat's own check asked it.  In a battle the engine makes, the one that fainted may be
        switched out (``faint`` sets it): held here.  The limit is then put on it by hand, and the replacement is taken
        all the same."""
        flow = flow_tests._battle(flow_tests.SWEEPER, flow_tests.FODDER).flow
        plan = flow_tests.Plan({})
        flow_tests._reach(flow, plan, flow_tests.REPLACE)
        request = flow.pending
        seat = request.seats[0]
        player = flow.players[seat]
        self.assertFalse(player.get_pivot().alive)
        self.assertTrue(player.get_pivot().can_switch)            # the engine sets it when the Pokemon fainted
        player.get_pivot().can_switch = False                     # a limit kept from the turn before, by hand
        switch = dict(plan.action(flow, seat))
        self.assertEqual(switch['type'], ActionType.Switch)
        self.assertTrue(player.check_valid_switch(dict(switch)))  # the seat's own check of a switch it is asked for
        two = query_tests.TwoCopies(self, flow, 'a replacement for a Pokemon that may not be switched out')
        two.a.flow.submit({seat: dict(switch)})
        battle = Battle.around(two.b.flow)
        battle.step(request.id, {seat: dict(switch)})
        self.assertEqual(_said(battle.pending), _said(two.a.flow.pending))
        two.done()
        # the leads too
        flow = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER).flow
        battle = Battle.around(flow)
        request = battle.pending
        self.assertEqual(request.kind, LEAD)
        flow.players[1].get_pivot().can_switch = False
        battle.step(request.id, {0: {'type': ActionType.Switch, 'item': 1}, 1: {'type': ActionType.Switch, 'item': 2}})
        self.assertEqual((battle.pending.kind, flow.players[1].pivot), (TURN, 2))
        self.assertTrue(flow.players[1].pkms[2].alive)

    @quiet
    def test_a_move_handed_in_as_itself(self):
        """The move (the very dict of the table), a copy of it, a Z move converted already, Struggle: checked, and
        left as it is; the battle is the one of the move handed in by its slot."""
        for sheets, kind in (((flow_tests.SWEEPER, flow_tests.FODDER), ActionType.Common),
                             ((flow_tests.Z_USER, flow_tests.FODDER), ActionType.Z_Move)):
            flow = _at_a_turn(sheets)
            pivot = flow.players[0].get_pivot()
            slot = next(i for i, move in enumerate(pivot.moves) if pivot.move_mask[i])
            foe = flow_tests.Plan({}).action(flow, 1)
            self.assertEqual(pivot.z_mask[slot], kind == ActionType.Z_Move, (kind, slot))
            items = [slot, pivot.move_infos[slot], dict(pivot.move_infos[slot])]
            if kind == ActionType.Z_Move:
                items.append(gen_z_move(pivot.move_infos[slot]))         # converted already, as the strategy AI hands them in
            for item in items:
                two = query_tests.TwoCopies(self, flow, '%s as %r' % (kind, item))
                two.a.flow.submit({0: {'type': kind, 'item': pivot.move_infos[slot]}, 1: dict(foe)})
                battle = Battle.around(two.b.flow)
                mine = {'type': kind, 'item': item}
                found = battle.step(battle.pending.id, {0: mine, 1: dict(foe)})
                self.assertEqual(_said(found.request), _said(two.a.flow.pending))
                self.assertIs(mine['item'], item, 'not rewritten')
                two.done()
        # Struggle, when no move may be chosen
        flow = _at_a_turn((flow_tests.FODDER, flow_tests.FODDER))
        foe = flow_tests.Plan({}).action(flow, 1)
        me = flow.players[0].get_pivot()
        me.pp[:] = [0, 0, 0, 0]
        flow.utils.finish_turn(flow.env, list(flow.players))
        self.assertFalse(any(me.move_mask))
        two = query_tests.TwoCopies(self, flow, 'Struggle')
        two.a.flow.submit({0: {'type': ActionType.Common, 'item': Moves['struggle']}, 1: dict(foe)})
        battle = Battle.around(two.b.flow)
        mine = {'type': ActionType.Common, 'item': Moves['struggle']}
        found = battle.step(battle.pending.id, {0: mine, 1: dict(foe)})
        self.assertEqual(_said(found.request), _said(two.a.flow.pending))
        self.assertIs(mine['item'], Moves['struggle'])
        two.done()
        # a Z move of a seat whose Z move is not for that move: refused
        flow = _at_a_turn((flow_tests.SWEEPER, flow_tests.FODDER))
        foe = flow_tests.Plan({}).action(flow, 1)
        battle = Battle.around(flow)
        with self.assertRaises(Refused) as caught:
            battle.step(battle.pending.id, {0: {'type': ActionType.Z_Move, 'item': gen_z_move(flow.players[0].get_pivot().move_infos[0])},
                                            1: dict(foe)})
        self.assertEqual(str(caught.exception), flow.players[0].get_pivot().name + ' cannot use Z now!')

    def test_what_a_seat_is_told_and_a_copy(self):
        flow = _at_a_turn()
        battle = Battle.around(flow)
        self.assertIs(battle.flow, flow)
        self.assertIs(battle.game, flow.game)
        self.assertIs(battle.env, flow.env)
        self.assertIs(battle.players, flow.players)
        self.assertIs(battle.log, flow.log)
        self.assertIs(battle.utils, flow.utils)
        self.assertEqual((battle.round, battle.pending is flow.pending, battle.done, battle.result, battle.loser),
                         (1, True, False, None, None))
        self.assertEqual(str(battle), 'Battle(round 1, %r)' % flow.pending)
        # the two seats are not alike: the first move of the first has no PP left (a limit asked at the end of a turn)
        me = flow.players[0].get_pivot()
        me.pp[0] = 0
        flow.utils.finish_turn(flow.env, list(flow.players))
        self.assertNotEqual(legality.legal(flow.players[0], flow.env, flow.players), legality.legal(flow.players[1], flow.env, flow.players))
        for seat in (0, 1):
            self.assertEqual(battle.legal(seat), legality.legal(flow.players[seat], flow.env, flow.players))
            self.assertEqual(battle.observe(seat), flow.game.get_state(seat))
        self.assertFalse(battle.stop_between_rounds)
        battle.stop_between_rounds = True
        self.assertTrue(flow.stop_between_rounds)
        battle.stop_between_rounds = False
        copy = battle.clone()
        self.assertIsInstance(copy, Battle)
        self.assertIsNot(copy.flow, battle.flow)
        self.assertEqual((copy.legal(0), copy.observe(0), copy.round), (battle.legal(0), battle.observe(0), battle.round))
        self.assertIsInstance(Battle(flow.game, flow.env, flow.players, utils=flow.utils), Battle)

    @quiet
    def test_how_it_ended(self):
        flow = _at_a_turn()
        battle = Battle.around(flow)
        plan = flow_tests.Plan({})
        rounds = 0
        while battle.pending is not None and rounds < 60:
            battle.step(battle.pending.id, dict((pid, plan.action(flow, pid)) for pid in battle.pending.seats))
            rounds += 1
        self.assertTrue(battle.done)
        self.assertEqual(battle.pending, None)
        self.assertEqual((battle.result, battle.loser), (Result(1, battle.round), 1))
        self.assertEqual(battle.result.rounds, flow.game.Round)
        self.assertFalse(any(flow.players[1].alive))
        self.assertEqual(str(battle), 'Battle(round %d, over)' % battle.round)

    def test_a_battle_is_made_by_the_training_environment(self):
        env = neural_env.BattleEnv([neural_env.EnvPlayer(), neural_env.EnvPlayer()])
        self.assertIsNone(env.flow)
        env.reset((flow_tests.FODDER, flow_tests.FODDER), seed=1)
        self.assertIsInstance(env.battle, Battle)
        self.assertIs(env.flow, env.battle.flow)
        self.assertTrue(env.battle.stop_between_rounds)
        self.assertEqual((env.kind, env.to_act), (env.battle.pending.kind, env.battle.pending.seats))


class TheTrainingEnvironmentDrivesTheBattle(unittest.TestCase):

    def test_it_touches_the_flow_through_the_battle_only(self):
        """``BattleEnv`` no longer drives the flow itself: nothing of it reads or writes ``self.flow`` (the
        property hands out the battle's: ``self.battle.flow``); ``TurnFlow`` is not made there."""
        tree = ast.parse(open(ENV, encoding='utf-8').read())
        self.assertEqual([node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id == 'TurnFlow'], [])
        game = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'BattleEnv')
        reads, writes = [], []
        for method in game.body:
            if not isinstance(method, ast.FunctionDef):
                continue
            for node in ast.walk(method):
                if isinstance(node, ast.Attribute) and ast.unparse(node.value) == 'self' and node.attr == 'flow':
                    (writes if isinstance(node.ctx, ast.Store) else reads).append(method.name)
        self.assertEqual((reads, writes), ([], []), 'nothing of BattleEnv reads or writes self.flow: the battle holds it')
        source = inspect.getsource(neural_env.BattleEnv)
        self.assertNotIn('TurnFlow(', source)
        for asked_of in ('self.battle.start()', 'self.battle.step(', 'self.battle.served(', 'self.battle.next_round()',
                         'self.battle.pending', 'self.battle.done'):
            self.assertIn(asked_of, source, asked_of)

    def test_it_keeps_no_place_in_the_log_of_its_own(self):
        """The events of a step come from the battle: the environment keeps no place in the log and reads none
        (what it took from the log itself, ``_cursor`` and ``since``, is gone from it); what a step that raised in
        the engine told it takes from ``told_so_far``.  The arena's battle, on the text log, overrides nothing for
        them any more."""
        source = inspect.getsource(neural_env.BattleEnv)
        self.assertNotIn('_cursor', source)
        self.assertNotIn('since(', source)
        for where in ('self._took(self.battle.step(', 'self._took(self.battle.served(', 'self._took(self.battle.next_round()',
                      'self.battle.told_so_far()'):
            self.assertIn(where, source, where)
        self.assertNotIn('_drain', inspect.getsource(arena._ArenaBattle))


class TheTransitionOfAStep(unittest.TestCase):
    """Every step of a ``Battle`` answers a ``Transition``: what the engine told since the transition the battle
    answered before -- the events of the step -- and where the battle stands (stage 3d).  The way it was: a driver
    that wanted the events of a step kept a place in the log itself, as the training environment did."""

    @quiet
    def test_at_every_stop_of_battles_of_many_mechanics(self):
        """The twelve battles of ``tests/test_engine_turn.py``, played on: at every stop two copies of the battle
        are made; the flow is driven on one, with the place in its log taken as the environment took it, the
        ``Battle`` on the other -- a switch inside the turn handed to ``step`` on some stops and made by the driver
        and ``served`` on others; every other battle stopped between two rounds.  The events of the step and the
        request waited for are the same; the result comes with the step that ended the battle."""
        stops, compared, ended, between, inside = 0, 0, 0, 0, [0, 0]
        for index, (sheet_a, sheet_b, moves, kind, steady) in enumerate(flow_tests.BATTERY):
            flow = flow_tests._battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            stop_between = index % 2 == 1
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                answers = dict((pid, plan.action(flow, pid)) for pid in flow.pending.seats)
                two = query_tests.TwoCopies(self, flow, '%s, stop %d' % (where, stops))
                two.a.flow.stop_between_rounds = stop_between
                mark = two.a.flow.log.position()                       # the way the environment kept its place
                two.a.flow.submit(dict((pid, dict(answer)) for pid, answer in answers.items()))
                if two.a.flow.pending is None and not two.a.flow.done:
                    two.a.flow.next_round()
                expected = neural_env.since(two.a.flow.log, mark)[0]
                battle = Battle.around(two.b.flow)
                battle.stop_between_rounds = stop_between
                request = battle.pending
                if request.kind == IN_TURN and inside[0] > inside[1]:
                    # as the training environment does it: the driver makes the switch (telling of it), then serves
                    # the request: what the driver told belongs to the step that follows it
                    pid = request.seats[0]
                    player = two.b.players[pid]
                    two.b.utils.check_switch(two.b.env, [player, two.b.players[1 - pid]], [dict(answers[pid]), None], check=False)
                    found = battle.served(request.id)
                    inside[1] += 1
                else:
                    found = battle.step(request.id, dict((pid, _by_slot(two.b.players[pid], answer))
                                                         for pid, answer in answers.items()))
                    inside[0] += request.kind == IN_TURN
                events = list(found.events)
                if found.request is None and not battle.done:
                    between += 1                                        # the battle stopped between two rounds
                    found = battle.next_round()
                    events += list(found.events)
                over = two.a.flow.done
                self.assertIsInstance(found, Transition)
                self.assertEqual((flow_tests._freeze(events), _said(found.request), battle.done, battle.round, found.result),
                                 (flow_tests._freeze(expected), _said(two.a.flow.pending), over, two.a.flow.round,
                                  (_loser_of(two.a.flow), two.a.flow.game.Round) if over else None),
                                 '%s, stop %d' % (where, stops))
                ended += over
                query_tests._plain(two.a.flow)
                query_tests._plain(two.b.flow)
                two.done()
                compared += 1
                flow.submit(dict((pid, dict(answer)) for pid, answer in answers.items()))
        self.assertEqual(compared, stops)
        self.assertGreaterEqual(compared, 600)
        self.assertGreaterEqual(inside[0], 5)                           # switches inside the turn handed to step
        self.assertGreaterEqual(inside[1], 5)                           # ... and made by the driver, then served
        self.assertGreaterEqual(between, 5)
        self.assertGreaterEqual(ended, 8)                              # the other battles are cut at 90 stops

    @quiet
    def test_a_whole_battle_each_event_once_in_order(self):
        """From the lead to the end: the events of the transitions, one after the other, are the events of the
        log, each once and in their order; nothing is waited for once the battle is over, and the result comes
        with the step that ended it; nothing is left to read."""
        env = neural_env.BattleEnv([neural_env.EnvPlayer(), neural_env.EnvPlayer()])
        env.reset((flow_tests.SWEEPER, flow_tests.FODDER), seed=3)
        battle = Battle(env.game, env.game.env, env.players, utils=env.game.utils)
        plan = flow_tests.Plan({})
        steps = [battle.start()]
        self.assertEqual((steps[0].request.kind, steps[0].result, steps[0].events), (LEAD, None, ()))
        while battle.pending is not None and len(steps) < 80:
            steps.append(battle.step(battle.pending.id, dict((pid, plan.action(battle, pid)) for pid in battle.pending.seats)))
        self.assertTrue(battle.done)
        self.assertGreater(len(steps), 10)
        self.assertEqual([(step.request is None, step.result is None) for step in steps],
                         [(False, True)] * (len(steps) - 1) + [(True, False)])
        self.assertEqual(steps[-1].result, Result(_loser_of(battle.flow), battle.round))
        told = [event for step in steps for event in step.events]
        self.assertEqual(told, _kept(battle.log))
        self.assertGreater(len(told), 30)
        self.assertEqual(sum(1 for event in told if event[1] == 'round'), battle.round - 1)  # every round after the first, once
        self.assertEqual(battle.told_so_far(), ())

    @quiet
    def test_between_two_rounds_and_from_a_copy(self):
        """A battle made around a flow answers, from its first step on, what it told itself.  Asked to stop between
        two rounds, the step that ends a round answers no request and no result (the driver decides whether the
        battle goes on), and ``next_round`` answers the round and the request.  A copy starts at the copy: its
        first step answers what it told itself, and what the original told with the same answer."""
        flow = _at_a_turn((flow_tests.FODDER, flow_tests.FODDER))
        mark = flow.log.position()
        battle = Battle.around(flow)
        battle.stop_between_rounds = True
        plan = flow_tests.Plan({})
        found = battle.step(battle.pending.id, dict((pid, plan.action(flow, pid)) for pid in battle.pending.seats))
        self.assertEqual(found.events, tuple(neural_env.since(flow.log, mark)[0]))
        self.assertEqual((found.request, found.result, battle.done, battle.pending), (None, None, False, None))
        self.assertTrue(found.events)
        again = battle.next_round()
        self.assertEqual((again.request.kind, again.result, [event[1] for event in again.events]), (TURN, None, ['round']))
        copy = battle.clone()
        own = copy.log.position()
        for _ in range(3):
            answers = dict((pid, flow_tests.Plan({}).action(battle, pid)) for pid in battle.pending.seats)
            self.assertEqual(_said(copy.pending), _said(battle.pending))
            mine = battle.step(battle.pending.id, dict(answers))
            its = copy.step(copy.pending.id, dict((pid, dict(answer)) for pid, answer in answers.items()))
            self.assertEqual((its.request, mine.request), (None, None))            # the round is over: the battle stops again
            self.assertEqual(its.events, tuple(neural_env.since(copy.log, own)[0]))
            self.assertEqual(flow_tests._freeze(its.events), flow_tests._freeze(mine.events))
            self.assertEqual((_said(its.request), copy.done, copy.round), (_said(mine.request), battle.done, battle.round))
            own = copy.log.position()
            mine, its = battle.next_round(), copy.next_round()
            self.assertEqual(([event[1] for event in its.events], _said(its.request)), (['round'], _said(mine.request)))
            own = copy.log.position()
        self.assertEqual(copy.told_so_far(), ())

    @quiet
    def test_what_answers_nothing(self):
        """A batch that is refused answers nothing, and nothing is told; the step that is taken then answers what
        the flow told on a copy.  A step in which the engine raises answers nothing too, and what was told before
        the error stays to be read (``told_so_far``): a driver that ends the battle there has the events of the
        step.  Reading marks them told."""
        flow = _at_a_turn()
        mark = flow.log.position()
        battle = Battle.around(flow)
        good = dict((pid, flow_tests.Plan({}).action(flow, pid)) for pid in battle.pending.seats)
        with self.assertRaises(Refused):
            battle.step(battle.pending.id + 1, dict((pid, dict(answer)) for pid, answer in good.items()))
        self.assertEqual(battle.told_so_far(), ())
        twin = flow.clone()
        twin.submit(dict((pid, dict(answer)) for pid, answer in good.items()))
        found = battle.step(battle.pending.id, dict((pid, _by_slot(flow.players[pid], answer)) for pid, answer in good.items()))
        self.assertEqual(flow_tests._freeze(found.events), flow_tests._freeze(neural_env.since(twin.log, mark)[0]))
        # the engine fails inside a step, after telling something
        flow = _at_a_turn((flow_tests.FODDER, flow_tests.FODDER))
        battle = Battle.around(flow)

        def failing(actions, request_id=None):
            emit(flow.log, event='round', val=flow.game.Round)
            raise RuntimeError('the engine failed')
        flow.submit = failing
        with self.assertRaises(RuntimeError) as caught:
            battle.step(battle.pending.id, {0: {'type': ActionType.Common, 'item': 0}, 1: {'type': ActionType.Common, 'item': 1}})
        self.assertEqual(str(caught.exception), 'the engine failed')
        self.assertEqual([event[1] for event in battle.told_so_far()], ['round'])
        self.assertEqual(battle.told_so_far(), ())

    @quiet
    def test_a_log_that_keeps_no_events_answers_none(self):
        """The battle reads the events of its steps off its log: one that keeps nothing (a simulated battle's)
        and one that makes text of what it is told (as the window's) answer no events; the battle goes on as the
        one on the event log, and the engine tells as many events."""
        for log in (NullLog(), _KeepsText()):
            flow = _at_a_turn()
            two = query_tests.TwoCopies(self, flow, 'on %s' % type(log).__name__)
            answers = dict((pid, flow_tests.Plan({}).action(two.a.flow, pid)) for pid in two.a.flow.pending.seats)
            mark = two.a.flow.log.position()
            two.a.flow.submit(dict((pid, dict(answer)) for pid, answer in answers.items()))
            told = neural_env.since(two.a.flow.log, mark)[0]
            two.b.flow.log = log                        # the driver's log, as the simulation and the window give theirs
            two.b.flow.utils.log = log
            battle = Battle.around(two.b.flow)
            found = battle.step(battle.pending.id, dict((pid, _by_slot(two.b.players[pid], answer))
                                                        for pid, answer in answers.items()))
            self.assertEqual((found.events, battle.told_so_far()), ((), ()), type(log).__name__)
            self.assertEqual((_said(found.request), battle.done, battle.round), (_said(two.a.flow.pending), two.a.flow.done, two.a.flow.round))
            self.assertEqual(flow_tests._freeze(vars(battle.flow.env)), flow_tests._freeze(vars(two.a.flow.env)))
            for seat in (0, 1):
                self.assertEqual(battle.observe(seat), two.a.flow.game.get_state(seat))
            self.assertEqual(getattr(log, 'told', len(told)), len(told))           # it was told as many events

    @quiet
    def test_the_training_environment_hands_out_what_it_always_did(self):
        """``BattleEnv.events`` after every step is what the environment made of the place it kept in the log
        itself (``since``, from the decision point before -- the way it was, kept here): at every decision point of
        the twelve battles, with the switches inside the turn the environment makes itself and the stops between
        two rounds; nothing after the reset and after a step that was aborted; what was told before the error
        after a step that crashed in the engine."""
        steps, told, ended = 0, 0, 0
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            env = flow_tests._battle(sheet_a, sheet_b)
            if steady:
                env.flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            cursor = (0, 0)                                           # the way it was: the environment's own place
            self.assertEqual(env.events, [])
            for _ in range(90):                                        # a step plays a whole turn; some battles last longer
                if env.done:
                    break
                env.step(dict((pid, plan.action(env.flow, pid)) for pid in env.to_act))
                expected, cursor = neural_env.since(env.log, cursor)
                self.assertEqual(env.events, expected)
                steps += 1
                told += len(expected)
            ended += env.done
        self.assertGreater(steps, 100)
        self.assertGreater(told, 1000)
        self.assertGreaterEqual(ended, 8)
        env = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER)
        env.step({0: None, 1: {'type': ActionType.Switch, 'item': 1}})                 # a seat hands in nothing
        self.assertEqual((env.done, env.outcome, env.aborted_by, env.events), (True, neural_env.ABORTED, 0, []))
        env = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER)

        def failing(actions, request_id=None):
            emit(env.log, event='round', val=1)
            raise RuntimeError('the engine failed')
        env.battle.flow.submit = failing
        env.step({0: {'type': ActionType.Switch, 'item': 1}, 1: {'type': ActionType.Switch, 'item': 0}})
        self.assertEqual((env.done, env.outcome), (True, neural_env.CRASH))
        self.assertEqual(env.events, neural_env.since(env.log, (0, 0))[0])             # what was told before the error
        self.assertEqual([event[1] for event in env.events], ['round'])
        self.assertIn('the engine failed', env.error)

    @quiet
    def test_on_a_text_log_the_environment_hands_out_none(self):
        """On a log that makes text of what it is told (as the arena's battle has) the environment hands out no
        events, as it always did; the battle is the one on the event log, and the engine tells as many events."""
        text = _KeepsText()
        env = neural_env.BattleEnv([neural_env.EnvPlayer(), neural_env.EnvPlayer()], log=text)
        env.reset((flow_tests.SWEEPER, flow_tests.FODDER), 1)
        other = flow_tests._battle(flow_tests.SWEEPER, flow_tests.FODDER)
        plan = flow_tests.Plan({})
        for _ in requests(env):
            env.step(dict((pid, plan.action(env.flow, pid)) for pid in env.to_act))
            other.step(dict((pid, plan.action(other.flow, pid)) for pid in other.to_act))
            self.assertEqual(env.events, [])
            self.assertEqual((env.kind, env.to_act, env.round), (other.kind, other.to_act, other.round))
        self.assertEqual((env.outcome, env.round), (other.outcome, other.round))
        self.assertEqual(text.told, len(_kept(other.log)))
