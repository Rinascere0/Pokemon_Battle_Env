"""What a seat may hand in (``engine/legality.py``): the limits of a Pokemon are asked there at the end of a
turn, and what a seat may hand in is answered in one place, from what the engine keeps (stage 3a of the
architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_legal -v

What it holds:

* The way it was and the way it is agree.  Before this batch ``engine/mon.py``'s ``finish_turn`` held the
  whole of its rule: which of a Pokemon's moves it may choose next, whether it can act and choose one,
  whether its side may switch it out.  The way it was written is kept at the end of this file, verbatim.  At
  every third stop of the twelve battles of ``tests/test_engine_turn.py``, and in situations made by hand
  (every limit the rule knows), the old way is run on one copy of the battle and the new way on another:
  what the Pokemon keeps is the same, and so is everything the engine keeps after it.  While that runs, the
  lines of the queries that run are kept: every line that runs only when a rule says so must have run in one
  of the situations -- a rule nobody compares is held by nothing.  A new branch in ``engine/legality.py``
  fails this until a situation is made for it.
* What the queries say, in examples: each limit and its reason; what is kept is what the rule says, at every
  stop of those battles.
* ``legal()`` says what is enforced: at every stop of those battles, for every action a seat can hand in, the
  verdict of the seat's own check and the masks of the training environment and of ``Game.get_state`` are what
  ``legal()`` answers.
* Asking changes nothing: what the engine keeps, where the generator is, what is printed.
* Nothing in ``engine/legality.py`` can tell, draw or write; ``finish_turn`` holds no rule of its own any more.
"""
import ast
import io
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                  # noqa: E402
from engine import legality                                                   # noqa: E402
from engine.mon import finish_turn                                            # noqa: E402
from engine.turn import IN_TURN, LEAD, REPLACE, TURN                           # noqa: E402
from lib.const import ActionType                                              # noqa: E402
from lib.functions import imm_ground                                          # noqa: E402
from tests.test_smart_ai import quiet                                         # noqa: E402
import tests.test_engine_queries as query_tests                               # noqa: E402
import tests.test_engine_turn as flow_tests                                   # noqa: E402

try:
    import numpy
    from ai.neural.env import BattleEnv, N_ACTIONS, engine_action
except ImportError:                                                           # numpy is not there: the masks are not looked at
    numpy, BattleEnv, N_ACTIONS, engine_action = None, None, 18, None

LEGALITY = os.path.join(ROOT, 'engine', 'legality.py')
QUERIES = ('move_limits', 'can_act', 'can_choose', 'switch_limit', 'may_send_in', 'legal')
MOVE, MEGA, Z_MOVE, SWITCH = 0, 4, 8, 12          # the first id of each block, as ai/neural/env.py has them
ITEM = query_tests._with_item
DUGTRIO = flow_tests._sheet('Dugtrio', 'Leftovers', 'Arena Trap', ['Earthquake', 'Stone Edge', 'Shadow Claw',
                                                                   'Sand Attack'])

# what the two on the field are given in a situation made by hand (``query_tests._arranged``)
SITUATIONS = (
    ('free', {}),
    ('locked into a move', {'user': {'lock_move': 'Earthquake'}}),
    ('locked, the locked move out of PP', {'user': {'lock_move': 'Earthquake', 'pp': [0, 10, 10, 10]}}),
    ('a choice item', {'user': dict(ITEM('Choice Band'), choice_move='Ice Shard')}),
    ('the choice item is gone', {'user': dict(ITEM('Leftovers'), choice_move='Ice Shard')}),
    ('Encore, the move locked as the rule keeps it', {'user': {'encore_move': 'Ice Shard', 'vstatus': {'encore': 3}}}),
    ('Encore without a move', {'user': {'vstatus': {'encore': 3}}}),
    ('charging', {'user': {'charge': 'Ice Shard'}}),
    ('disabled', {'user': {'disable_move': 'Superpower'}}),
    ('taunted', {'user': {'vstatus': {'taunt': 2}}}),
    ('taunted and out of PP: Taunt is asked first', {'user': {'vstatus': {'taunt': 2}, 'pp': [10, 10, 10, 0]}}),
    ('tormented', {'user': {'vstatus': {'torment': 10000}, 'last_move': 'Ice Shard'}}),
    ('out of PP', {'user': {'pp': [0, 10, 10, 10]}}),
    ('every move out of PP', {'user': {'pp': [0, 0, 0, 0]}}),
    ('must recharge', {'user': {'vstatus': {'mustrecharge': 1}}}),
    ('about to loaf around', {'user': {'truant_loaf': True, 'current_ability': 'Truant'}}),
    ('Truant, ready to move', {'user': {'current_ability': 'Truant'}}),
    ('the foe holds it with Magnet Pull', {'user': {'attr': ['Steel']}, 'foe': {'current_ability': 'Magnet Pull'}}),
    ('Magnet Pull, the victim not of Steel', {'foe': {'current_ability': 'Magnet Pull', 'attr': ['Electric', 'Steel']}}),
    ('Arena Trap', {'foe': {'current_ability': 'Arena Trap'}}),
    ('Arena Trap, the victim off the ground',
     {'user': {'attr': ['Flying']}, 'foe': {'current_ability': 'Arena Trap'}}),
    ('Arena Trap, the victim off the ground by Magnet Rise',
     {'user': dict(ITEM('Leftovers'), vstatus={'magnetrise': 2}), 'foe': {'current_ability': 'Arena Trap'}}),
    ('Shadow Tag', {'foe': {'current_ability': 'Shadow Tag'}}),
    ('trapped by a move', {'user': {'vstatus': {'partiallytrapped': 3}}}),
    ('a Shed Shell', {'user': ITEM('Shed Shell')}),
    ('a Shed Shell against Arena Trap and a trap',
     {'user': dict(ITEM('Shed Shell'), vstatus={'partiallytrapped': 3}), 'foe': {'current_ability': 'Arena Trap'}}),
    ('a Shed Shell and a move to finish', {'user': dict(ITEM('Shed Shell'), lock_move='Earthquake')}),
    ('a Shed Shell and a recharge', {'user': dict(ITEM('Shed Shell'), vstatus={'mustrecharge': 1})}),
    ('under Heal Block', {'user': {'vstatus': {'healblock': 5}}, 'sheets': (flow_tests._sheet('Blissey', 'Leftovers', 'Natural Cure', ['Recover', 'Splash', 'Tackle', 'Growl']), flow_tests.SWEEPER)}),
    ('rooted with Ingrain', {'user': {'vstatus': {'ingrain': 10000}}}),
    ('trapped by Fairy Lock', {'field': {'pseudo': ['fairylock']}}),
    ('the foe too', {'foe': {'lock_move': 'Shadow Ball', 'vstatus': {'taunt': 1}, 'pp': [0, 5, 5, 5]}}),
)


def _kept(pkm):
    """What ``finish_turn`` leaves on the Pokemon."""
    return list(pkm.move_mask), pkm.can_gen_action, pkm.can_gen_move, pkm.can_switch


def _pivots(flow):
    return [player.get_pivot() for player in flow.players]


def _ask_the_end_of_the_turn(two):
    """``finish_turn`` of the Pokemon on the field, both sides, the old way on one copy and the new way on the
    other; then ``legal()`` of both seats, which reads what was kept."""
    a, b = two.a, two.b
    for seat in (0, 1):
        def was(seat=seat):
            _was_finish_turn(a.flow.log, a.pkm[seat], a.env, a.players, a.pkm[1 - seat])
            return _kept(a.pkm[seat])

        def is_(seat=seat):
            finish_turn(b.flow.log, b.pkm[seat], b.env, b.players, b.pkm[1 - seat])
            return _kept(b.pkm[seat])
        two.ask(was, is_)
        two.ask(lambda seat=seat: legality.legal(a.players[seat], a.env, a.players),
                lambda seat=seat: legality.legal(b.players[seat], b.env, b.players))


def _asked(flow):
    """Ask everything of the battle as it stands."""
    for player in flow.players:
        legality.legal(player, flow.env, flow.players)
    for player in flow.players:
        for pkm in player.pkms:
            legality.move_limits(pkm)
            legality.can_act(pkm)
            legality.can_choose(pkm)
            for other in flow.players:
                legality.switch_limit(pkm, flow.env, other.get_pivot())


def _guarded():
    """The first line of the body of every ``if`` and every ``for`` of the queries, and of its ``else``: lines
    that run only when a rule says so."""
    lines = set()
    tree = ast.parse(open(LEGALITY, encoding='utf-8').read())
    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef) and fn.name in QUERIES:
            for node in ast.walk(fn):
                if isinstance(node, (ast.If, ast.For)):
                    lines.add(node.body[0].lineno)
                    if node.orelse and not isinstance(node.orelse[0], ast.If):
                        lines.add(node.orelse[0].lineno)
    return lines


class _Traced(object):
    """The lines of the queries that run in the block: ``sys.monitoring`` (Python 3.12), with a line event on
    those functions and on nothing else in the interpreter."""

    def __enter__(self):
        self.seen = set()
        self.line = sys.monitoring.events.LINE

        def on_line(code, number):
            self.seen.add(number)

        # a tool is taken by its name and given back by its number (3.12 names them so; 3.13 ``use`` and
        # ``free_tool``), and is taken by registering a callback on it in between
        for tool in (sys.monitoring.PROFILER_ID, 5, 6):
            try:
                sys.monitoring.use_tool_id(tool, 'engine/legality.py')
            except ValueError:                                      # taken: another one
                continue
            self.tool = tool
            break
        sys.monitoring.register_callback(self.tool, self.line, on_line)
        for name in QUERIES:
            sys.monitoring.set_local_events(self.tool, getattr(legality, name).__code__, self.line)
        return self

    def __exit__(self, *exc):
        for name in QUERIES:
            sys.monitoring.set_local_events(self.tool, getattr(legality, name).__code__, 0)
        sys.monitoring.register_callback(self.tool, self.line, None)
        sys.monitoring.free_tool_id(self.tool)


def _taken(action, actions):
    """What the seat's own check says of ``action`` in a turn, from what ``legal()`` answers."""
    if action['type'] == ActionType.Switch:
        return actions.bench[action['item']].may and actions.switch.may
    slot = action['item']
    if action['type'] == ActionType.Mega and not actions.mega:
        return False
    if action['type'] == ActionType.Z_Move and not actions.z[slot]:
        return False
    return actions.moves[slot].may or actions.struggle


def _bench_of(actions, player):
    """The bench of the training environment (``BattleEnv.switch_mask``) from what ``legal()`` answers: the
    living Pokemon that are not on the field.  The seat's check also takes a switch to the Pokemon on the
    field when it is the side's last one, and takes any place of a side that has none left; ``legal()`` says
    so, as it answers what that check takes.  The training environment offers none of it.  In those two states,
    and only there, the two differ -- as they always did."""
    return [choice.may and bool(is_alive) and place != player.pivot
            for place, (choice, is_alive) in enumerate(zip(actions.bench, player.alive))]


def _mask_of(actions, kind, player, forced=False):
    """``BattleEnv.action_mask``, from what ``legal()`` answers: in a turn what the seat's check takes, in a
    canonical form (with no usable move only the first move id stands, for Struggle); else the bench."""
    mask = [False] * N_ACTIONS
    bench = _bench_of(actions, player)
    if kind == TURN and not forced:
        if actions.struggle:
            mask[MOVE] = True
        else:
            for slot, choice in enumerate(actions.moves):
                if choice.may:
                    mask[MOVE + slot] = True
                    if actions.mega:
                        mask[MEGA + slot] = True
                    if actions.z[slot]:
                        mask[Z_MOVE + slot] = True
        if actions.switch.may:
            mask[SWITCH:] = bench
    else:
        mask[SWITCH:] = bench
    return mask


def _masks_of(flow, kind):
    """The training environment's masks, as ``BattleEnv`` makes them for a battle waiting at a request of
    ``kind``: its three methods on a view of the battle (they read the seats, the kind and nothing else)."""
    view = types.SimpleNamespace(_forced=None, kind=kind, players=flow.players)
    for name in ('action_mask', 'switch_mask', 'in_turn_mask'):
        setattr(view, name, types.MethodType(getattr(BattleEnv, name), view))
    return view


class TheWayItWasAndTheWayItIs(unittest.TestCase):
    """``finish_turn`` asks ``engine/legality.py``; what the Pokemon keeps is what it was, when the rule was
    written in it (the way it was is at the end of this file)."""

    @quiet
    def test_at_every_third_stop_of_battles_of_many_mechanics(self):
        """The twelve battles of ``tests/test_engine_turn.py`` (U-turn, Roar, Pursuit, the Eject Button, a Mega
        Evolution, a Z move, Emergency Exit, Imposter, Future Sight, the rocks), played on: at every third stop
        the old way and the new way are run on two copies of the battle there."""
        stops, compared, calls, kinds = 0, 0, 0, set()
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            flow = flow_tests._battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                kinds.add(flow.pending.kind)
                if stops % 3 == 0 and flow.pending.kind != LEAD and all(player.pivot >= 0 for player in flow.players):
                    two = query_tests.TwoCopies(self, flow, '%s, stop %d' % (where, stops))
                    _ask_the_end_of_the_turn(two)
                    calls += two.done()
                    compared += 1
                flow_tests._submit(flow, plan)
        self.assertEqual(kinds, {LEAD, TURN, REPLACE, IN_TURN})
        self.assertGreaterEqual(compared, 200)
        self.assertGreaterEqual(calls, 800)

    @quiet
    def test_in_situations_made_by_hand(self):
        """Every limit the rule knows: a battle is made for each, and the old way and the new way are run on two
        copies of it."""
        self.assertGreaterEqual(len(SITUATIONS), 25)
        calls = 0
        with _Traced() as traced:
            for name, spec in SITUATIONS:
                two = query_tests.TwoCopies(self, query_tests._arranged(spec), name)
                _ask_the_end_of_the_turn(two)
                calls += two.done()
            # a Pokemon with three moves: the fourth slot may not be chosen
            flow = query_tests._arranged({})
            me = flow.players[0].get_pivot()
            for kept in ('moves', 'move_infos', 'pp', 'maxpp'):
                getattr(me, kept).pop()
            two = query_tests.TwoCopies(self, flow, 'three moves')
            _ask_the_end_of_the_turn(two)
            calls += two.done()
            legality.legal(flow.players[0], flow.env, flow.players)
            # a place that fainted: the other way of ``may_send_in`` (the one on the field ran with every ``legal``)
            me = flow.players[0]
            me.alive[2] = 0
            legality.legal(me, flow.env, flow.players)
        self.assertGreaterEqual(calls, 2 * (len(SITUATIONS) + 1))
        source = open(LEGALITY, encoding='utf-8').read().split('\n')
        missing = sorted(_guarded() - traced.seen)
        self.assertEqual(missing, [], 'no situation runs these lines of engine/legality.py:\n' + '\n'.join(
            '%d: %s' % (number, source[number - 1].strip()) for number in missing))


class WhatTheQueriesSay(unittest.TestCase):
    """In examples: each limit and its reason, what is kept of it, and what ``legal()`` answers."""

    @staticmethod
    def _in(spec=None):
        flow = query_tests._arranged(spec or {})
        return flow, flow.players[0].get_pivot(), flow.players[1].get_pivot()

    def test_why_a_move_may_not_be_chosen(self):
        flow, me, foe = self._in()
        self.assertEqual(legality.move_limits(me), [None, None, None, None])
        flow, me, foe = self._in({'user': {'lock_move': 'Earthquake'}})
        self.assertEqual(legality.move_limits(me), [None, legality.LOCKED, legality.LOCKED, legality.LOCKED])
        flow, me, foe = self._in({'user': {'lock_move': 'Earthquake', 'pp': [0, 10, 10, 10]}})
        self.assertEqual(legality.move_limits(me), [legality.NO_PP] + [legality.LOCKED] * 3, 'the lock comes first')
        flow, me, foe = self._in({'user': dict(ITEM('Choice Specs'), choice_move='Ice Shard')})
        self.assertEqual(legality.move_limits(me), [legality.BY_AN_ITEM, None, legality.BY_AN_ITEM, legality.BY_AN_ITEM])
        flow, me, foe = self._in({'user': {'encore_move': 'Ice Shard', 'vstatus': {'encore': 3}}})
        self.assertEqual(legality.move_limits(me), [legality.ENCORED, None, legality.ENCORED, legality.ENCORED])
        flow, me, foe = self._in({'user': {'vstatus': {'torment': 10000}, 'last_move': 'Ice Shard'}})
        self.assertEqual(legality.move_limits(me), [None, legality.TORMENTED, None, None])
        flow, me, foe = self._in({'user': {'charge': 'Superpower'}})
        self.assertEqual(legality.move_limits(me), [legality.CHARGING, legality.CHARGING, None, legality.CHARGING])
        flow, me, foe = self._in({'user': {'disable_move': 'Ice Shard'}})
        self.assertEqual(legality.move_limits(me), [None, legality.DISABLED, None, None])
        flow, me, foe = self._in({'user': {'vstatus': {'taunt': 2}, 'pp': [10, 10, 10, 0]}})
        self.assertEqual(legality.move_limits(me), [None, None, None, legality.TAUNTED], 'Taunt is asked before the PP')
        flow, me, foe = self._in({'user': {'pp': [0, 10, 0, 10]}})
        self.assertEqual(legality.move_limits(me), [legality.NO_PP, None, legality.NO_PP, None])
        flow, me, foe = self._in({'foe': {'vstatus': {'taunt': 1}, 'lock_move': 'Soft-Boiled'}})
        self.assertEqual(legality.move_limits(foe), [legality.LOCKED, legality.TAUNTED, legality.LOCKED, legality.LOCKED],
                         'Soft-Boiled does not attack')

    def test_whether_it_can_act_and_choose(self):
        flow, me, foe = self._in()
        self.assertEqual((legality.can_act(me), legality.can_choose(me)), (True, True))
        me.vstatus['mustrecharge'] = 1
        me.current_ability = me.ability = 'Truant'
        self.assertEqual((legality.can_act(me), legality.can_choose(me)), (False, True), 'ready to act')
        me.truant_loaf = True
        self.assertEqual((legality.can_act(me), legality.can_choose(me)), (False, False))

    def test_why_it_may_not_be_switched_out(self):
        flow, me, foe = self._in()
        env = flow.env
        self.assertIsNone(legality.switch_limit(me, env, foe))
        # pending issue 51 fixed: Magnet Pull checks victim's Steel type (not trapper's)
        flow, me, foe = self._in({'foe': {'current_ability': 'Magnet Pull', 'attr': ['Electric', 'Steel']}})
        self.assertIsNone(legality.switch_limit(me, flow.env, foe))
        flow, me, foe = self._in({'user': {'attr': ['Steel']}, 'foe': {'current_ability': 'Magnet Pull'}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), 'Magnet Pull')
        flow, me, foe = self._in({'foe': {'current_ability': 'Arena Trap'}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), 'Arena Trap')
        # pending issue 110 fixed: Arena Trap checks victim's groundedness (not trapper's)
        flow, me, foe = self._in({'user': {'attr': ['Flying']}, 'foe': {'current_ability': 'Arena Trap'}})
        self.assertIsNone(legality.switch_limit(me, flow.env, foe))
        flow, me, foe = self._in({'foe': {'current_ability': 'Arena Trap', 'attr': ['Flying']}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), 'Arena Trap')
        flow, me, foe = self._in({'foe': {'current_ability': 'Shadow Tag'}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), 'Shadow Tag')
        flow, me, foe = self._in({'user': {'attr': ['Ghost']}, 'foe': {'current_ability': 'Shadow Tag'}})
        self.assertIsNone(legality.switch_limit(me, flow.env, foe))
        flow, me, foe = self._in({'user': {'current_ability': 'Shadow Tag'}, 'foe': {'current_ability': 'Shadow Tag'}})
        self.assertIsNone(legality.switch_limit(me, flow.env, foe))
        flow, me, foe = self._in({'user': {'vstatus': {'partiallytrapped': 3}}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), legality.TRAPPED)
        flow, me, foe = self._in({'user': dict(ITEM('Shed Shell'), vstatus={'partiallytrapped': 3}),
                                  'foe': {'current_ability': 'Arena Trap'}})
        self.assertIsNone(legality.switch_limit(me, flow.env, foe))
        flow, me, foe = self._in({'user': dict(ITEM('Shed Shell'), lock_move='Earthquake')})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), legality.LOCKED)
        flow, me, foe = self._in({'user': {'lock_move': 'Earthquake', 'vstatus': {'mustrecharge': 1}}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), legality.LOCKED, 'the lock is named first')
        flow, me, foe = self._in({'user': {'vstatus': {'mustrecharge': 1}}})
        self.assertEqual(legality.switch_limit(me, flow.env, foe), legality.RECHARGE)

    @quiet
    def test_what_is_kept_is_what_the_rule_says(self):
        """The end of a turn keeps the answers, and nothing else is the rule's."""
        for name, spec in SITUATIONS:
            flow = query_tests._arranged(spec)
            me, foe = _pivots(flow)
            flow.utils.finish_turn(flow.env, list(flow.players))
            self.assertEqual((list(me.move_mask), me.can_gen_action, me.can_gen_move, me.can_switch),
                             ([why is None for why in legality.move_limits(me)] + [True] * (4 - len(me.moves)),
                              legality.can_act(me), legality.can_choose(me),
                              legality.switch_limit(me, flow.env, foe) is None), name)
            self.assertFalse(me.vstatus['roost'])

    @quiet
    def test_what_a_seat_may_hand_in(self):
        flow = query_tests._arranged({'user': dict(ITEM('Choice Band'), choice_move='Ice Shard', pp=[10, 10, 0, 10])})
        flow.utils.finish_turn(flow.env, list(flow.players))
        me, foe = _pivots(flow)
        mine, its = legality.legal(flow.players[0], flow.env, flow.players), legality.legal(flow.players[1], flow.env, flow.players)
        self.assertEqual(mine.moves, (legality.Choice(False, legality.BY_AN_ITEM), legality.Choice(True, None),
                                      legality.Choice(False, legality.BY_AN_ITEM), legality.Choice(False, legality.BY_AN_ITEM)))
        self.assertEqual((mine.mega, mine.z, mine.struggle, mine.switch), (False, (False,) * 4, False, legality.Choice(True, None)))
        self.assertEqual(its.moves, (legality.Choice(True, None),) * 4)
        self.assertEqual(mine.bench, (legality.Choice(False, legality.ON_THE_FIELD),) + (legality.Choice(True, None),) * 5)
        self.assertEqual(its.bench, (legality.Choice(False, legality.ON_THE_FIELD),) + (legality.Choice(True, None),) * 5)

    @quiet
    def test_mega_z_and_struggle(self):
        """A Scizor with its stone against a Pokemon with a Z crystal of every move's type: the Mega Evolution
        and the Z moves are read as the seats keep them."""
        flow = query_tests._arranged({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)})
        scizor, karp = _pivots(flow)
        scizor.pp[0] = 0                                  # Bullet Punch out of PP: Swords Dance is a status move
        flow.utils.finish_turn(flow.env, list(flow.players))
        mine = legality.legal(flow.players[0], flow.env, flow.players)
        its = legality.legal(flow.players[1], flow.env, flow.players)
        self.assertEqual([choice.may for choice in mine.moves], [False, True, True, True])
        self.assertEqual(mine.moves[0], legality.Choice(False, legality.NO_PP))
        self.assertEqual((mine.mega, mine.z, mine.struggle), (True, (False,) * 4, False))
        self.assertEqual((its.mega, its.z, its.struggle), (False, (True, True, True, False), False), 'Bubble is Water')
        karp.pp[:] = [0, 0, 0, 0]
        karp.move_mask[:] = [False, False, False, False]
        its = legality.legal(flow.players[1], flow.env, flow.players)
        self.assertEqual((its.moves, its.struggle, its.z),
                         ((legality.Choice(False, legality.NO_PP),) * 4, True, (True, True, True, False)))

    @quiet
    def test_a_pokemon_locked_by_an_item_into_a_move_it_cannot_use_struggles(self):
        """A Choice item locks a Pokemon into the move it chose.  With that move out of PP, or Disabled, none of
        its moves may be chosen: any slot the seat hands in is taken as Struggle, as when none of them has PP,
        and it may still switch out.  The engine always did so; until 2026-12-13 the window offered the four
        moves grey and nothing to click for it (``ui/presenter.py``)."""
        for spec, why in ((dict(ITEM('Choice Scarf'), choice_move='Ice Shard', pp=[10, 0, 10, 10]), legality.NO_PP),
                          (dict(ITEM('Choice Specs'), choice_move='Ice Shard', disable_move='Ice Shard'), legality.DISABLED)):
            flow, me, foe = self._in({'user': spec})
            flow.utils.finish_turn(flow.env, list(flow.players))       # what it keeps is decided at the end of a turn
            mine = legality.legal(flow.players[0], flow.env, flow.players)
            self.assertEqual([choice.may for choice in mine.moves], [False] * 4, why)
            self.assertEqual([choice.why for choice in mine.moves], [legality.BY_AN_ITEM, why] + [legality.BY_AN_ITEM] * 2)
            self.assertTrue(mine.struggle)
            self.assertTrue(mine.switch.may)
            for slot in range(4):                                # the seat's own check takes any slot ...
                action = {'type': ActionType.Common, 'item': slot}
                self.assertTrue(flow.players[0].check_valid_action(action), slot)
                self.assertIs(action['item'], Moves['struggle'], slot)
            # ... and the training environment's mask has the one move id stand for it
            self.assertEqual(_mask_of(mine, TURN, flow.players[0])[MOVE:MOVE + 4], [True, False, False, False])

    @quiet
    def test_a_pokemon_with_three_moves(self):
        flow = query_tests._arranged({})
        me = flow.players[0].get_pivot()
        for kept in ('moves', 'move_infos', 'pp', 'maxpp'):
            getattr(me, kept).pop()
        me.move_mask[:] = [True, True, True, True]
        mine = legality.legal(flow.players[0], flow.env, flow.players)
        self.assertEqual(mine.moves[3], legality.Choice(False, legality.NO_MOVE))
        self.assertEqual([choice.may for choice in mine.moves[:3]], [True, True, True])

    @quiet
    def test_before_the_leads_are_chosen(self):
        env = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER)
        mine = legality.legal(env.flow.players[0], env.flow.env, env.flow.players)
        self.assertEqual(mine.bench, (legality.Choice(True, None),) * 6)
        self.assertEqual(mine.switch, legality.Choice(True, None))

    @quiet
    def test_the_bench(self):
        """Fainted places and the place on the field may not be chosen; the one on the field may when it is
        the only one left, as the seat's check always took it."""
        flow = query_tests._arranged({})
        me = flow.players[0]
        me.alive[2] = me.alive[3] = 0
        mine = legality.legal(me, flow.env, flow.players)
        self.assertEqual(mine.bench, (legality.Choice(False, legality.ON_THE_FIELD), legality.Choice(True, None),
                                      legality.Choice(False, legality.FAINTED), legality.Choice(False, legality.FAINTED),
                                      legality.Choice(True, None), legality.Choice(True, None)))
        for place, taken in enumerate((False, True, False, False, True, True)):
            action = {'type': ActionType.Switch, 'item': place}
            self.assertEqual(me.check_valid_switch(dict(action), common_action=True), taken, place)
        me.alive[:] = [1, 0, 0, 0, 0, 0]
        self.assertEqual(legality.legal(me, flow.env, flow.players).bench[0], legality.Choice(True, None))
        self.assertTrue(me.check_valid_switch({'type': ActionType.Switch, 'item': 0}, common_action=True))
        me.alive[:] = [0, 0, 0, 0, 0, 0]
        self.assertEqual(legality.legal(me, flow.env, flow.players).bench, (legality.Choice(True, None),) * 6)
        self.assertTrue(me.check_valid_switch({'type': ActionType.Switch, 'item': 3}, common_action=False))

    @quiet
    def test_a_lead_is_not_held_before_the_first_turn_has_ended(self):
        """Pending issue 109.  The limits are decided at the end of a turn; a lead comes in with ``can_switch``
        set and nothing has asked the rule yet.  ``legal()`` answers what is kept -- the seat may switch out of
        Arena Trap on the first turn -- and the reason it would give is there all the same."""
        env = flow_tests._battle(flow_tests.FODDER, DUGTRIO)
        flow = env.flow
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        me, dugtrio = _pivots(flow)
        self.assertEqual(legality.switch_limit(me, flow.env, dugtrio), 'Arena Trap')
        mine = legality.legal(flow.players[0], flow.env, flow.players)
        self.assertEqual(mine.switch, legality.Choice(True, None))
        flow_tests._submit(flow, flow_tests.Plan({0: ['Tackle'], 1: ['Sand Attack']}))
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        self.assertEqual(legality.legal(flow.players[0], flow.env, flow.players).switch,
                         legality.Choice(False, 'Arena Trap'))


class LegalSaysWhatIsEnforced(unittest.TestCase):
    """``legal()`` answers what the engine goes by: the seat's own check, the masks of the training environment
    and of ``Game.get_state`` say of every action what it says, at every stop of the battles of many
    mechanics."""

    @unittest.skipIf(numpy is None, 'numpy is not installed: the masks of the training environment need it')
    @quiet
    def test_at_every_stop_of_battles_of_many_mechanics(self):
        stops, verdicts, masks = 0, 0, 0
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            env = flow_tests._battle(sheet_a, sheet_b)
            flow = env.flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                pending = flow.pending
                masks_of = _masks_of(flow, pending.kind)
                for pid in (0, 1):
                    player = flow.players[pid]
                    actions = legality.legal(player, flow.env, flow.players)
                    where_ = '%s, stop %d, seat %d' % (where, stops, pid)
                    self.assertEqual([bool(on) for on in masks_of.action_mask(pid)],
                                     _mask_of(actions, pending.kind, player), where_)
                    self.assertEqual([bool(on) for on in masks_of.switch_mask(pid)], _bench_of(actions, player), where_)
                    self.assertEqual([bool(on) for on in masks_of.in_turn_mask(pid)],
                                     [False] * SWITCH + _bench_of(actions, player), where_)
                    masks += 3
                    kept = flow.game.get_state(pid)['my_team']['masks']
                    self.assertEqual(kept, {'switch': actions.switch.may, 'move': [choice.may for choice in actions.moves],
                                            'mega': actions.mega, 'z': list(actions.z)}, where_)
                    for aid in range(N_ACTIONS):
                        action = engine_action(aid)
                        if pending.kind == TURN:
                            self.assertEqual(player.check_valid_action(dict(action)), _taken(action, actions), (where_, aid))
                        else:
                            self.assertEqual(player.check_valid_switch(dict(action), common_action=False),
                                             actions.bench[action['item']].may if aid >= SWITCH else False, (where_, aid))
                        verdicts += 1
                    if pending.kind == TURN:
                        # a switch as an action of a turn is checked with the limit of the Pokemon on the field
                        for place in range(6):
                            action = {'type': ActionType.Switch, 'item': place}
                            self.assertEqual(player.check_valid_switch(dict(action), common_action=True),
                                             actions.bench[place].may and actions.switch.may, (where_, place))
                            verdicts += 1
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(stops, 300)
        self.assertGreaterEqual(verdicts, 15000)

    @unittest.skipIf(numpy is None, 'numpy is not installed: the masks of the training environment need it')
    @quiet
    def test_in_situations_made_by_hand(self):
        """The same in situations made by hand, after the end of a turn has decided the limits: every limit the
        rule knows, with a Scizor and a Z crystal for the Mega and Z parts."""
        for name, spec in SITUATIONS:
            flow = query_tests._arranged(spec)
            masks_of = _masks_of(flow, TURN)
            flow.utils.finish_turn(flow.env, list(flow.players))
            for pid in (0, 1):
                player = flow.players[pid]
                actions = legality.legal(player, flow.env, flow.players)
                where = '%s, seat %d' % (name, pid)
                self.assertEqual([bool(on) for on in masks_of.action_mask(pid)], _mask_of(actions, TURN, player), where)
                self.assertEqual([bool(on) for on in masks_of.switch_mask(pid)], _bench_of(actions, player), where)
                self.assertEqual(flow.game.get_state(pid)['my_team']['masks'],
                                 {'switch': actions.switch.may, 'move': [choice.may for choice in actions.moves],
                                  'mega': actions.mega, 'z': list(actions.z)}, where)
                for aid in range(N_ACTIONS):
                    action = engine_action(aid)
                    self.assertEqual(player.check_valid_action(dict(action)), _taken(action, actions), (where, aid))

    def test_where_the_engine_says_no_the_reason_is_there(self):
        """At every stop: a limit that is not allowed has a reason, and what is kept is what the rule says of
        the battle as it stands.  (A lead before its first turn has ended is the one the engine has always
        decided otherwise, pending issue 109.)"""
        stops, late = 0, []
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            flow = flow_tests._battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                if flow.pending.kind != LEAD:
                    stops += 1
                    for player in flow.players:
                        actions = legality.legal(player, flow.env, flow.players)
                        for choice in actions.moves + actions.bench + (actions.switch,):
                            if not choice.may:
                                self.assertIsNotNone(choice.why, (flow.round, player.pid, choice))
                    if flow.pending.kind == TURN:               # the limits of the moves are asked where they are used
                        for player in flow.players:
                            pkm = player.get_pivot()
                            self.assertEqual(list(pkm.move_mask[:len(pkm.moves)]),
                                             [why is None for why in legality.move_limits(pkm)], (flow.round, player.pid))
                            if pkm.can_switch != (legality.switch_limit(
                                    pkm, flow.env, flow.players[1 - player.pid].get_pivot()) is None):
                                late.append((flow.round, pkm.name))
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(stops, 300)
        self.assertTrue(all(round_ == 1 for round_, _ in late), late)


class AskingChangesNothing(unittest.TestCase):
    """The queries are asked of a battle as it stands and leave it as it was: nothing the engine keeps, and
    nothing drawn."""

    def _untouched(self, flow, where):
        before = flow_tests._picture(flow)
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            _asked(flow)
        finally:
            sys.stdout = stdout
        self.assertEqual(out.getvalue(), '', where)
        after = flow_tests._picture(flow)
        if before != after:
            self.fail('%s: asking changed %s' % (where, flow_tests._apart(before, after)))

    @quiet
    def test_in_the_situations(self):
        for name, spec in SITUATIONS:
            self._untouched(query_tests._arranged(spec), name)

    @quiet
    def test_at_stops_of_battles_of_many_mechanics(self):
        stops, asked = 0, 0
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            flow = flow_tests._battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(60):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                if stops % 5 == 0:
                    self._untouched(flow, where)
                    asked += 1
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(asked, 50)


class TheQueriesCannotTouchAnything(unittest.TestCase):
    """The shape of the code: the queries import nothing that can act, tell no log, draw nothing, write
    nothing; and the rule that acts holds no rule of its own any more."""

    @staticmethod
    def _tree(path):
        return ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())

    def test_it_imports_the_helpers_only(self):
        """The registry, ``typing`` and ``lib.functions``, at the top of the module and nowhere else: nothing of ``main``,
        nothing of the other engines (not ``engine.events``, which is the door to the log), nothing that draws."""
        tree = self._tree('engine/legality.py')
        modules = {node.module for node in tree.body if isinstance(node, ast.ImportFrom)}
        modules |= {alias.name for node in tree.body if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(modules, {'typing', 'lib.functions', 'engine.hooks'})
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.assertIn(node, tree.body, node.lineno)

    def test_nothing_in_it_tells_draws_or_writes(self):
        """No ``emit``, no ``print``, no ``random``; no field's generator or outlet is looked at.  Nothing is
        written: no attribute, no slot, nothing of what the queries are given; and they call their own
        functions and classes, ``imm_ground`` and the builtins only."""
        tree = self._tree('engine/legality.py')
        own = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        builtins_ = {'bool', 'enumerate', 'sum', 'range', 'len', 'any', 'tuple'}
        asked = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in QUERIES]
        self.assertEqual(len(asked), len(QUERIES))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ('emit', 'print', 'random'), node.lineno)
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ('rng', 'outlet', 'default_rng', 'default_outlet', 'keeps_events'),
                                 node.lineno)
        for fn in asked:
            given = {arg.arg for arg in fn.args.args}
            for node in ast.walk(fn):
                if isinstance(node, (ast.Assign, ast.AugAssign)):
                    # what is written must be the query's own (a local): nothing of what it is given
                    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                        root = target
                        while isinstance(root, (ast.Attribute, ast.Subscript)):
                            root = root.value
                        if isinstance(root, ast.Attribute) or isinstance(root, ast.Name) and root.id in given:
                            self.fail('%s writes %s, line %d' % (fn.name, ast.unparse(target), node.lineno))
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        self.assertIn(node.func.id, own | classes | {'imm_ground', 'ask', 'ask_field'} | builtins_, (fn.name, node.lineno))
                    elif isinstance(node.func, ast.Subscript):
                        self.assertEqual(ast.unparse(node.func.value), 'STATUS_LIMITS', (fn.name, node.lineno))
                    else:
                        # the calls on something given: the Pokemon on the field of a seat, and a local list
                        self.assertIn((ast.unparse(node.func.value), node.func.attr),
                                      (('player', 'get_pivot'), ('players[1 - player.pid]', 'get_pivot'),
                                       ('out', 'append')),
                                      (fn.name, node.lineno))

    def test_the_rule_that_acts_holds_no_rule_of_its_own(self):
        """``finish_turn`` names no ability, item, move or volatile status any more (since stage 5, batch 5c: the
        volatile status it ends, Roost, is read from ``engine/rules/volatiles.py``), and asks the four queries.  (Elsewhere in
        ``engine/mon.py`` Truant is still named, by the rule that changes an ability.  Shadow Tag is named
        nowhere: the condition that was written for it could never be true, pending issue 51.)"""
        names = ('Magnet Pull', 'Arena Trap', 'Choice Band', 'Choice Specs', 'Choice Scarf', 'Shed Shell', 'Truant')
        for name in ('Magnet Pull', 'Arena Trap', 'Shadow Tag'):
            self.assertIn(name, legality.ABILITY_HOOKS['trap_opponent'])
        self.assertIn('Truant', legality.ABILITY_HOOKS['can_choose'])
        for name in ('Choice Band', 'Choice Specs', 'Choice Scarf'):
            self.assertIn(name, legality.ITEM_HOOKS['may_switch_or_act'])
        self.assertIn('Shed Shell', legality.ITEM_HOOKS['bypass_trap'])
        source = open(os.path.join(ROOT, 'engine/mon.py'), encoding='utf-8').read()
        for name in names[:-1] + ('Shadow Tag',):
            self.assertNotIn("'%s'" % name, source, name)
            self.assertNotIn('"%s"' % name, source, name)
        fn = next(node for node in self._tree('engine/mon.py').body
                  if isinstance(node, ast.FunctionDef) and node.name == 'finish_turn')
        said = [node.value for part in fn.body[1:] for node in ast.walk(part)        # the docstring aside
                if isinstance(node, ast.Constant) and isinstance(node.value, str)]
        self.assertEqual(said, [], 'the rule names nothing: even the volatile status it ends is a row of the table')
        asked = {node.func.attr for part in fn.body for node in ast.walk(part)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                 and ast.unparse(node.func.value) == 'legality'}
        self.assertEqual(asked, {'move_limits', 'can_act', 'can_choose', 'switch_limit'})


# ---- the way it was: made by a script from 7587ed3:engine/mon.py, do not edit --------------------

def _was_finish_turn(log, pkm, env, players, target):
    """``finish_turn`` of ``engine/mon.py`` at 7587ed3, verbatim: it decided the limits here.  Nothing of this is the engine's; it is kept for the comparisons above."""
    pkm.move_mask = [True for _ in range(4)]
    for move_id, move in enumerate(pkm.moves):
        if pkm.lock_move and move != pkm.lock_move:
            pkm.move_mask[move_id] = False
        elif pkm.choice_move and pkm.item in ['Choice Band', 'Choice Specs',
                                                'Choice Scarf'] and move != pkm.choice_move:
            pkm.move_mask[move_id] = False
        elif pkm.vstatus['encore'] and pkm.encore_move and move != pkm.encore_move:
            pkm.move_mask[move_id] = False
        elif pkm.charge and move != pkm.charge:
            pkm.move_mask[move_id] = False
        elif move == pkm.disable_move:
            pkm.move_mask[move_id] = False
        elif pkm.vstatus['taunt'] > 0 and pkm.move_infos[move_id]['category'] == 'Status':
            pkm.move_mask[move_id] = False
        elif pkm.vstatus['healblock'] > 0 and 'heal' in pkm.move_infos[move_id]['flags']:
            pkm.move_mask[move_id] = False
        elif pkm.vstatus['torment'] and pkm.last_move and pkm.last_move != 'Struggle' and move == pkm.last_move:
            pkm.move_mask[move_id] = False
        elif pkm.pp[move_id] <= 0:
            pkm.move_mask[move_id] = False

    pkm.can_gen_action = not pkm.vstatus['mustrecharge']
    pkm.can_gen_move = not (pkm.truant_loaf and pkm.ability == 'Truant')

    pkm.can_switch = True
    if target.ability == 'Magnet Pull' and 'Steel' in pkm.attr and 'Ghost' not in pkm.attr:
        pkm.can_switch = False
    if target.ability == 'Arena Trap' and not imm_ground(pkm, env) and 'Ghost' not in pkm.attr:
        pkm.can_switch = False
    if target.ability == 'Shadow Tag' and 'Ghost' not in pkm.attr and pkm.ability != 'Shadow Tag':
        pkm.can_switch = False
    if pkm.vstatus['partiallytrapped'] or pkm.vstatus['ingrain']:
        pkm.can_switch = False
    if env.pseudo_weather['fairylock'] and 'Ghost' not in pkm.attr:
        pkm.can_switch = False
    if pkm.item == 'Shed Shell':
        pkm.can_switch = True
    if pkm.lock_move or pkm.vstatus['mustrecharge']:
        pkm.can_switch = False

    pkm.vstatus['roost'] = False
    pkm.calc_stat(env)

# ---- the end of the way it was ------------------------------------------------------------
