"""What a seat hands in, taken or refused (``engine/actions.py``): the rule of the seat's own checks, in the
engine (stage 3c of the architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_actions -v

What it holds:

* The way it was and the way it is agree.  Before this batch ``Player.check_valid_action`` and
  ``Player.check_valid_switch`` (``main/player.py``) held the rule themselves, each in its own ``try``.  The way it
  was written is kept at the end of this file, verbatim.  At every third stop of the twelve battles of
  ``tests/test_engine_turn.py``, and in situations made by hand (every limit the rule knows), the old way is run on
  one copy of the battle and the new way on the other, for both seats, with every action a seat can hand in and
  with actions made wrong by hand: the answer is the same, so is what the check said (what it printed, in order),
  so is the action after the call (the move written into it, or Struggle), and when all is asked everything the
  engine keeps is the same -- and the same as before anything was asked.  While the situations run, the lines
  where the rule ends a path of its own are kept: every one of them must have run.
* What the rule says, in examples: each refusal with its message and what was said before it; the move written
  into the action; a move handed in as itself (``move_slot``).
* The window's player decides the same: ``UI_Player.check_valid_switch``, which keeps its own wording and prints
  itself, says of every switch what the rule says, wherever the two are compared.
* Nothing in ``engine/actions.py`` can tell, draw or print, and writes nothing but the move into the action it is
  given; ``Player``'s two checks hold no rule of their own any more; ``legal()`` and the checks ask one rule for
  the places of a team.
"""
import ast
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                     # noqa: E402
from engine import actions, legality                                             # noqa: E402
from lib.const import ActionType                                                 # noqa: E402
from lib.functions import gen_z_move                                             # noqa: E402
from main.player import Player                                                   # noqa: E402
from main.ui_player import UI_Player                                             # noqa: E402
from tests.test_smart_ai import quiet                                            # noqa: E402
import tests.test_engine_legal as legal_tests                                    # noqa: E402
import tests.test_engine_queries as query_tests                                  # noqa: E402
import tests.test_engine_turn as flow_tests                                      # noqa: E402

try:
    from ai.neural.env import N_ACTIONS, engine_action
except ImportError:                                                               # numpy is not there: 18 ids all the same
    N_ACTIONS, engine_action = 18, None

ACTIONS = os.path.join(ROOT, 'engine', 'actions.py')
LEGALITY = os.path.join(ROOT, 'engine', 'legality.py')
PLAYER = os.path.join(ROOT, 'main', 'player.py')
# the rule: (its file, its name, the function)
RULE = ((ACTIONS, 'take_switch', actions.take_switch), (ACTIONS, 'take_move', actions.take_move),
        (ACTIONS, 'move_slot', actions.move_slot), (LEGALITY, 'may_send_in', legality.may_send_in))
CHECKS = (('check_valid_action', False), ('check_valid_switch', False), ('check_valid_switch', True))
# actions made wrong by hand
HAND_MADE = (
    {'type': ActionType.Switch, 'item': 6}, {'type': ActionType.Switch, 'item': -1}, {'type': ActionType.Switch, 'item': 99},
    {'type': ActionType.Switch, 'item': 1.5}, {'type': ActionType.Switch, 'item': 'x'},
    {'type': ActionType.Common, 'item': 4}, {'type': ActionType.Common, 'item': -1}, {'type': ActionType.Common, 'item': 'x'},
    {'type': ActionType.Mega, 'item': 9}, {'type': ActionType.Z_Move, 'item': 7},
    {'type': 99, 'item': 0}, {'type': 'x', 'item': 1}, {'type': None, 'item': 2}, {'type': True, 'item': 3},
    {}, {'type': ActionType.Switch}, {'type': ActionType.Common}, None,
)


def _handed_in():
    """Every action a seat can hand in, and some made wrong by hand."""
    by_id = [engine_action(aid) for aid in range(N_ACTIONS)] if engine_action else []
    return by_id + [dict(action) if action is not None else None for action in HAND_MADE]


def _after(action, pivot):
    """What ``action['item']`` is after a check: the slot it still is, or the move it became (``('move', slot)``),
    or Struggle."""
    item = action['item']
    if not hasattr(item, 'get'):
        return item
    for slot, move in enumerate(pivot.move_infos):
        if item is move:
            return ('move', slot)
    return 'struggle' if item is Moves['struggle'] else repr(item)


class _Heard(object):
    """Where the checks of the two copies say what they refuse: one outlet for the two, so that the engine keeps
    the same thing on both sides.  What it heard is read after each call."""

    def __init__(self, two):
        self.said = []
        two.a.env.outlet = two.b.env.outlet = self

    def __call__(self, *words):
        self.said.append(words)


def _ask(two, heard, seat, action, check, common):
    """One check with ``action``: the old way on one copy and the new way on the other.  The answer, the action
    after it and what was said must be the same (or the same error)."""
    def one(side, old):
        def rule():
            player = side.players[seat]
            me = _the_way_it_was(player) if old else player
            mine = dict(action) if action is not None else None
            del heard.said[:]
            if check == 'check_valid_action':
                answer = me.check_valid_action(mine)
            else:
                answer = me.check_valid_switch(mine, common_action=common)
            return answer, None if mine is None else _after(mine, side.pkm[seat]), list(heard.said)
        return side.run(rule)

    was, is_ = one(two.a, True), one(two.b, False)
    two.calls += 1
    if was != is_:
        two.test.fail('%s, call %d, seat %d, %s(%s) of %r: the way it was gave %r, the way it is gives %r' % (
            two.where, two.calls, seat, check, common, action, was, is_))


def _ask_all(two, heard, seat):
    for action in _handed_in():
        for check, common in CHECKS:
            _ask(two, heard, seat, action, check, common)


def _ask_the_window(two, seat):
    """The window's player (its own wording, printed by itself) says of every switch what the rule says."""
    window = object.__new__(_Window)
    window.__dict__ = two.b.players[seat].__dict__
    with contextlib.redirect_stdout(io.StringIO()):
        for place in list(range(6)) + [6, -1]:
            action = {'type': ActionType.Switch, 'item': place}
            for common in (False, True):
                two.test.assertEqual(window.check_valid_switch(dict(action), common_action=common),
                                     two.b.players[seat].check_valid_switch(dict(action), common_action=common),
                                     (two.where, seat, place, common))


def _concluding():
    """Of the rule: the first line of the body of every ``if`` and of its ``else``, and every line that raises,
    returns or writes the move into the action -- the lines where a path of the rule ends.
    ``{(file, function, line)}``."""
    out, trees = set(), {}
    for path, name, _ in RULE:
        if path not in trees:
            trees[path] = ast.parse(open(path, encoding='utf-8').read())
        fn = next(node for node in trees[path].body if isinstance(node, ast.FunctionDef) and node.name == name)
        for node in ast.walk(fn):
            if isinstance(node, ast.If):
                out.add((path, name, node.body[0].lineno))
                if node.orelse and not isinstance(node.orelse[0], ast.If):
                    out.add((path, name, node.orelse[0].lineno))
            elif isinstance(node, (ast.Raise, ast.Return)):
                out.add((path, name, node.lineno))
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript):
                out.add((path, name, node.lineno))
    return out


class _Traced(object):
    """The lines of the rule that run in the block: ``sys.monitoring`` (Python 3.12), with a line event on those
    functions and on nothing else in the interpreter.  ``seen`` is ``{(file, function, line)}``."""

    def __enter__(self):
        self.seen = set()
        self.line = sys.monitoring.events.LINE

        def on_line(code, number):
            self.seen.add((os.path.join(ROOT, 'engine', os.path.basename(code.co_filename)), code.co_name, number))

        # a tool is taken by its name and given back by its number (3.12 names them so; 3.13 ``use`` and
        # ``free_tool``), and is taken by registering a callback on it in between
        for tool in (sys.monitoring.PROFILER_ID, 5, 6):
            try:
                sys.monitoring.use_tool_id(tool, 'engine/actions.py')
            except ValueError:                                      # taken: another one
                continue
            self.tool = tool
            break
        sys.monitoring.register_callback(self.tool, self.line, on_line)
        for _, _, fn in RULE:
            sys.monitoring.set_local_events(self.tool, fn.__code__, self.line)
        return self

    def __exit__(self, *exc):
        for _, _, fn in RULE:
            sys.monitoring.set_local_events(self.tool, fn.__code__, 0)
        sys.monitoring.register_callback(self.tool, self.line, None)
        sys.monitoring.free_tool_id(self.tool)


def _settled(flow):
    """The limits of the Pokemon on the field are decided, as the end of a turn does."""
    flow.utils.finish_turn(flow.env, list(flow.players))


class _Window(UI_Player):
    """The window's player, with nothing but its checks: nobody is asked of it."""

    def gen_action(self):
        raise RuntimeError('nobody is asked here')

    def gen_switch(self, switch_type):
        raise RuntimeError('nobody is asked here')


def _situations():
    """``[(name, flow)]``: every limit the rule knows; a Scizor with its stone against a Pokemon with a Z crystal;
    a Pokemon with three moves; a place that fainted on each side."""
    made = [(name, query_tests._arranged(spec)) for name, spec in legal_tests.SITUATIONS]
    made.append(('a Scizor with its stone against a Z crystal',
                 query_tests._arranged({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)})))
    flow = query_tests._arranged({})
    me = flow.players[0].get_pivot()
    for kept in ('moves', 'move_infos', 'pp', 'maxpp'):
        getattr(me, kept).pop()
    made.append(('three moves', flow))
    flow = query_tests._arranged({})
    flow.players[0].alive[2] = flow.players[1].alive[4] = 0
    made.append(('a place that fainted on each side', flow))
    return made


def _the_way_it_was(seat):
    """The seat of a copy, with the checks of the way it was: the same objects (nothing is written by a check),
    the old rule."""
    old = object.__new__(_TheWayItWas)
    old.__dict__ = seat.__dict__
    return old


class TheWayItWasAndTheWayItIs(unittest.TestCase):
    """The seat's checks ask ``engine/actions.py``; what they answer, say and write is what they did when the rule
    was written in them (the way it was is at the end of this file)."""

    @quiet
    def test_at_every_third_stop_of_battles_of_many_mechanics(self):
        """The twelve battles of ``tests/test_engine_turn.py`` (U-turn, Roar, Pursuit, the Eject Button, a Mega
        Evolution, a Z move, Emergency Exit, Imposter, Future Sight, the rocks), played on: at every third stop
        the old way and the new way are asked on two copies of the battle there."""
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
                if stops % 3 == 0:
                    two = query_tests.TwoCopies(self, flow, '%s, stop %d' % (where, stops))
                    heard = _Heard(two)
                    for seat in (0, 1):
                        _ask_all(two, heard, seat)
                        _ask_the_window(two, seat)
                    calls += two.done()
                    compared += 1
                flow_tests._submit(flow, plan)
        self.assertEqual(kinds, {flow_tests.LEAD, flow_tests.TURN, flow_tests.REPLACE, flow_tests.IN_TURN})
        self.assertGreaterEqual(compared, 200)
        self.assertGreaterEqual(calls, 40000)

    @quiet
    def test_in_situations_made_by_hand(self):
        """Every limit the rule knows, a battle for each: the old way and the new way are asked on two copies.
        While that runs, every line where the rule ends a path of its own must run."""
        made = _situations()
        self.assertGreaterEqual(len(made), 25)
        calls = 0
        with _Traced() as traced:
            for name, flow in made:
                _settled(flow)
                two = query_tests.TwoCopies(self, flow, name)
                heard = _Heard(two)
                before = flow_tests._picture(two.b.flow)
                for seat in (0, 1):
                    _ask_all(two, heard, seat)
                    _ask_the_window(two, seat)
                calls += two.done()
                self.assertEqual(flow_tests._picture(two.b.flow), before, name)      # asking changed nothing
            # a move handed in as itself: the move, the Z move it was converted to, Struggle, and none of them
            player = made[0][1].players[0]
            move = player.get_pivot().move_infos[1]
            for item in (move, gen_z_move(move), Moves['struggle'], {'name': 'no such move'}):
                actions.move_slot(player, item)
        self.assertGreaterEqual(calls, 200 * len(made))              # 222 asks a battle, and the picture at the end
        missing = sorted(_concluding() - traced.seen)
        self.assertEqual(missing, [], 'no situation runs these lines of the rule:\n' + '\n'.join(
            '%s, %s, line %d: %s' % (os.path.basename(path), name, number,
                                     open(path, encoding='utf-8').read().split('\n')[number - 1].strip())
            for path, name, number in missing))


class WhatTheRuleSays(unittest.TestCase):
    """In examples: what is refused and why, what is said, what is written into the action."""

    @staticmethod
    def _in(spec=None):
        flow = query_tests._arranged(spec or {})
        _settled(flow)
        return flow, flow.players[0], flow.players[0].get_pivot()

    @staticmethod
    def _refused(rule, *args, **kwargs):
        """``(why, said)`` of the ``Refused`` that ``rule`` raises -- a ``ValueError``, and nothing else is raised."""
        try:
            rule(*args, **kwargs)
        except actions.Refused as refused:
            return refused.why, refused.said
        raise AssertionError('%s took what it was given' % rule.__name__)

    def test_a_switch(self):
        flow, me, pivot = self._in()
        self.assertIsInstance(actions.Refused('why'), ValueError)
        self.assertEqual((actions.Refused('why', 3).why, actions.Refused('why', 3).said), ('why', 3))
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Common, 'item': 0}),
                         ('Invalid switch action type!', None))
        for item in (6, -1, 99):
            self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': item}),
                             ('Invalid switch action index!', None), item)
        me.alive[2] = 0
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 2}),
                         ('Cannot switch to exhausted pokemon! (' + me.pkms[2].name + ')', 5))
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 0}),
                         ('Cannot switch to the pokemon on field!', None))
        action = {'type': ActionType.Switch, 'item': 1}
        actions.take_switch(me, action)                                      # taken, and not rewritten
        self.assertEqual(action, {'type': ActionType.Switch, 'item': 1})

    def test_the_limit_of_the_pokemon_on_the_field_is_for_an_action_of_a_turn(self):
        """``as_an_action_of_a_turn``: the switch of a turn asks too whether the Pokemon on the field may be
        switched out; a forced switch (a lead, a replacement, a switch inside the turn) does not.  A side whose
        last Pokemon is on the field, or that has none left, switches anywhere, as it always could."""
        flow, me, pivot = self._in({'user': {'vstatus': {'partiallytrapped': 3}}})
        self.assertFalse(pivot.can_switch)
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 1},
                                       as_an_action_of_a_turn=True), (pivot.name + ' cannot switch now！', None))
        actions.take_switch(me, {'type': ActionType.Switch, 'item': 1})
        me.alive[:] = [1, 0, 0, 0, 0, 0]
        # the last Pokemon of the side on the field: a forced switch to its place is taken, as it always was; as the
        # action of a turn the limit of the Pokemon on the field is asked all the same
        actions.take_switch(me, {'type': ActionType.Switch, 'item': 0})
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 0},
                                       as_an_action_of_a_turn=True), (pivot.name + ' cannot switch now！', None))
        me.alive[:] = [0, 0, 0, 0, 0, 0]                           # a side with nothing left: any place
        actions.take_switch(me, {'type': ActionType.Switch, 'item': 3})

    def test_a_move(self):
        flow, me, pivot = self._in({'user': {'pp': [10, 0, 10, 10]}})
        for slot in (4, -1):
            self.assertEqual(self._refused(actions.take_move, me, {'type': ActionType.Common, 'item': slot}),
                             ('Invalid move id!', None), slot)
        action = {'type': ActionType.Mega, 'item': 0}
        self.assertEqual(self._refused(actions.take_move, me, action), (pivot.name + ' cannot mega now!', None))
        self.assertIs(action['item'], pivot.move_infos[0], 'the move was written in before the rest was asked')
        action = {'type': ActionType.Z_Move, 'item': 2}
        self.assertEqual(self._refused(actions.take_move, me, action), (pivot.name + ' cannot use Z now!', None))
        action = {'type': ActionType.Common, 'item': 1}
        self.assertEqual(self._refused(actions.take_move, me, action),
                         (pivot.name + ' cannot use ' + pivot.move_infos[1]['name'] + ' now!', None))
        action = {'type': 99, 'item': 2}                                     # any other type is a plain move
        actions.take_move(me, action)
        self.assertIs(action['item'], pivot.move_infos[2])

    def test_struggle(self):
        """With no move to choose any slot is taken, and Struggle is written in: as a plain move; as the Mega move
        of a Pokemon that still may; as the Z move of a seat whose Z move is still to come.  The Mega Evolution and
        the Z move are asked first, as they always were: where they are not to be had, that is the refusal."""
        flow, me, pivot = self._in({'user': {'pp': [0, 0, 0, 0]}})
        self.assertEqual(self._refused(actions.take_move, me, {'type': ActionType.Mega, 'item': 3}),
                         (pivot.name + ' cannot mega now!', None))
        self.assertEqual(self._refused(actions.take_move, me, {'type': ActionType.Z_Move, 'item': 3}),
                         (pivot.name + ' cannot use Z now!', None))
        action = {'type': ActionType.Common, 'item': 3}
        actions.take_move(me, action)
        self.assertIs(action['item'], Moves['struggle'])
        flow, me, pivot = self._in({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER), 'user': {'pp': [0, 0, 0, 0]}})
        action = {'type': ActionType.Mega, 'item': 0}
        actions.take_move(me, action)
        self.assertIs(action['item'], Moves['struggle'], 'the Mega move of a turn, taken as Struggle')
        flow, me, pivot = self._in({'sheets': (flow_tests.Z_USER, flow_tests.SCIZOR), 'user': {'pp': [0, 0, 0, 0]}})
        action = {'type': ActionType.Z_Move, 'item': 0}
        actions.take_move(me, action)
        self.assertIs(action['item'], Moves['struggle'], 'the Z move of a turn, taken as Struggle')

    def test_the_seat_says_what_the_engine_refused(self):
        """``Player.check_valid_action`` and ``check_valid_switch`` keep what is theirs: the message goes where the
        seat reports, with the count before it when there is one, and ``False`` is the answer; what is taken is
        the action with its move written in, and ``True``."""
        flow, me, pivot = self._in({'user': {'pp': [10, 0, 10, 10]}})
        said = []
        flow.env.outlet = said.append
        self.assertFalse(me.check_valid_action({'type': ActionType.Mega, 'item': 0}))
        action = {'type': ActionType.Common, 'item': 1}
        self.assertFalse(me.check_valid_action(action))
        self.assertIs(action['item'], pivot.move_infos[1], 'refused, with its move written in all the same')
        me.alive[2] = 0
        self.assertFalse(me.check_valid_action({'type': ActionType.Switch, 'item': 2}))
        self.assertFalse(me.check_valid_switch({'type': ActionType.Switch, 'item': 0}))
        self.assertEqual(said, ["ValueError('%s cannot mega now!')" % pivot.name,
                                "ValueError('%s cannot use %s now!')" % (pivot.name, pivot.move_infos[1]['name']),
                                5, "ValueError('Cannot switch to exhausted pokemon! (%s)')" % me.pkms[2].name,
                                "ValueError('Cannot switch to the pokemon on field!')"])
        del said[:]
        action = {'type': ActionType.Common, 'item': 0}
        self.assertTrue(me.check_valid_action(action))
        self.assertIs(action['item'], pivot.move_infos[0])
        self.assertTrue(me.check_valid_switch({'type': ActionType.Switch, 'item': 1}, common_action=True))
        self.assertEqual(said, [])

    def test_a_move_handed_in_as_itself(self):
        """``move_slot``: the move (the very dict of the table), the Z move it was converted to (by its name), a
        copy of the move (by its name), Struggle; ``None`` for anything else."""
        flow, me, pivot = self._in({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)})
        move = pivot.move_infos[1]
        self.assertEqual(actions.move_slot(me, move), 1)
        self.assertEqual(actions.move_slot(me, gen_z_move(move)), 1)
        self.assertEqual(actions.move_slot(me, dict(move)), 1)
        self.assertEqual(actions.move_slot(me, Moves['struggle']), 0)
        self.assertIsNone(actions.move_slot(me, {'name': 'no such move'}))
        self.assertIsNone(actions.move_slot(me, Moves['splash']))             # a move the Pokemon has not

    def test_the_window_keeps_its_own_wording(self):
        """``UI_Player.check_valid_switch`` is defined in ``main/ui_player.py``, and the rule is written nowhere
        else any more: the comparisons above hold that the window decides as the engine does."""
        self.assertIn('check_valid_switch', vars(UI_Player))
        self.assertNotIn('check_valid_action', vars(UI_Player))
        source = open(PLAYER, encoding='utf-8').read()
        for said in ('Invalid switch action', 'Invalid move id', 'cannot mega now', 'cannot use Z now', 'Cannot switch to'):
            self.assertNotIn(said, source, said)


class TheRuleCannotTouchAnything(unittest.TestCase):
    """The shape of the code: the rule imports nothing that can act, tells no log, draws nothing, prints nothing
    and writes nothing but the move into the action it is given; the seat's checks hold no rule of their own any
    more; the rule of the places of a team is asked of one function."""

    @staticmethod
    def _tree(path):
        return ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())

    def test_it_imports_the_tables_and_the_legality_only(self):
        """The move table (Struggle), ``lib.const`` and ``engine.legality``, at the top of the module and nowhere
        else: nothing of ``main``, nothing that draws, no door to the log."""
        tree = self._tree('engine/actions.py')
        modules = {node.module for node in tree.body if isinstance(node, ast.ImportFrom)}
        modules |= {alias.name for node in tree.body if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(modules, {'data.moves', 'lib.const', 'engine'})
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.assertIn(node, tree.body, node.lineno)

    def test_nothing_in_it_tells_draws_or_prints(self):
        """No ``emit``, no ``print``, no ``random``; no field's generator or outlet is looked at.  It calls its
        own functions and class, ``legality.may_send_in`` and the builtins; on what it is given it calls nothing
        but ``player.get_pivot()`` and ``item.get()``.  What it writes is ``action['item']``, and the two fields
        of a ``Refused``."""
        tree = self._tree('engine/actions.py')
        own = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        builtins_ = {'sum', 'any', 'enumerate'}
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ('emit', 'print', 'random'), node.lineno)
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ('rng', 'outlet', 'default_rng', 'default_outlet', 'keeps_events'),
                                 node.lineno)
            if isinstance(node, ast.Assign):
                targets = node.targets[0].elts if isinstance(node.targets[0], ast.Tuple) else node.targets
                for target in targets:
                    if isinstance(target, ast.Name):
                        continue                                  # a local of the rule
                    root = target
                    while isinstance(root, (ast.Attribute, ast.Subscript)):
                        root = root.value
                    if isinstance(root, ast.Name) and root.id == 'self':
                        continue                                  # the fields of the Refused being made
                    self.assertTrue(isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                                    and target.value.id == 'action' and isinstance(target.slice, ast.Constant)
                                    and target.slice.value == 'item',
                                    'line %d writes %s' % (node.lineno, ast.unparse(target)))
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertIn(node.func.id, own | classes | builtins_, (node.func.id, node.lineno))
                else:
                    self.assertIn((ast.unparse(node.func.value), node.func.attr),
                                  (('legality', 'may_send_in'), ('player', 'get_pivot'), ('ValueError', '__init__'),
                                   ('item', 'get')), (node.lineno, ast.unparse(node.func)))

    def test_the_seat_holds_no_rule_of_its_own(self):
        """``check_valid_action``, ``check_valid_switch`` and ``_say`` read no limit and name no message: they ask
        the rule and say what it refused."""
        tree = self._tree('main/player.py')
        game = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Player')
        asked_of = {'check_valid_action': {('actions', 'take_move'), ('self', 'check_valid_switch'), ('self', '_say')},
                    'check_valid_switch': {('actions', 'take_switch'), ('self', '_say')},
                    '_say': {('self', 'outlet'), 'repr', 'ValueError'}}
        looked = set()
        for method in game.body:
            if not isinstance(method, ast.FunctionDef) or method.name not in asked_of:
                continue
            asked = set()
            for node in ast.walk(method):
                if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                    looked.add((method.name, node.attr))
                    self.assertNotIn(node.attr, ('move_mask', 'z_mask', 'move_infos', 'alive', 'mega', 'can_switch',
                                                 'pkms', 'pp', 'move_limits', 'may_send_in'), (method.name, node.lineno))
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotRegex(node.value, r'cannot|Invalid|Cannot', (method.name, node.lineno))
                if isinstance(node, ast.Call):
                    asked.add((ast.unparse(node.func.value), node.func.attr) if isinstance(node.func, ast.Attribute)
                              else node.func.id)
            self.assertEqual(asked, asked_of[method.name], method.name)
        self.assertEqual(looked, {('check_valid_action', 'Switch'), ('check_valid_action', 'take_move'),
                                  ('check_valid_action', 'Refused'), ('check_valid_action', 'check_valid_switch'),
                                  ('check_valid_action', '_say'), ('check_valid_switch', 'take_switch'),
                                  ('check_valid_switch', 'Refused'), ('check_valid_switch', '_say'),
                                  ('_say', 'said'), ('_say', 'outlet'), ('_say', 'why')}, 'what the three read')

    def test_one_rule_for_the_places_of_a_team(self):
        """``legal()`` answers the bench by ``may_send_in``, which the seat's check asks too; the two reasons are
        written once each."""
        tree = self._tree('engine/legality.py')
        legal = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'legal')
        asked = {node.func.id for node in ast.walk(legal) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        self.assertIn('may_send_in', asked)
        source = open(LEGALITY, encoding='utf-8').read()
        self.assertEqual(source.count("'fainted'"), 1)
        self.assertEqual(source.count("'on the field'"), 1)


# ---- the way it was: made by a script from 7587ed3:main/player.py, do not edit --------------------

class _TheWayItWas(Player):
    """The seat's own checks as ``main/player.py`` had them at 7587ed3, verbatim: the rule was written here.  Nothing of this
    is the engine's; it is kept for the comparisons above."""

    def gen_action(self):
        raise RuntimeError('nobody is asked here')

    def gen_switch(self, switch_type):
        raise RuntimeError('nobody is asked here')

    def check_valid_action(self, action):
        try:
            if action['type'] == ActionType.Switch:
                return self.check_valid_switch(action, common_action=True)
            else:
                pivot = self.get_pivot()
                move_id = action['item']

                # check valid move index
                if not 0 <= move_id < 4:
                    raise ValueError('Invalid move id!')

                move = pivot.move_infos[move_id]
                action['item'] = move

                # check valid mega
                if action['type'] == ActionType.Mega:
                    if not self.mega[self.pivot]:
                        raise ValueError(pivot.name + ' cannot mega now!')

                # check valid z
                if action['type'] == ActionType.Z_Move and not pivot.z_mask[move_id]:
                    raise ValueError(pivot.name + ' cannot use Z now!')

                # check valid move
                if not pivot.move_mask[move_id]:
                    if not any(pivot.move_mask):
                        action['item'] = Moves['struggle']
                    else:
                        raise ValueError(pivot.name + ' cannot use ' + move['name'] + ' now!')

        except ValueError as e:
            self.outlet(repr(e))
            return False
        else:
            return True

    def check_valid_switch(self, action, common_action=False):
        try:
            pivot = action['item']
            if action['type'] != ActionType.Switch:
                raise ValueError('Invalid switch action type!')
            elif not 0 <= action['item'] < 6:
                raise ValueError('Invalid switch action index!')
            elif not self.alive[action['item']] and sum(self.alive) > 0:
                self.outlet(sum(self.alive))
                raise ValueError('Cannot switch to exhausted pokemon! (' + self.pkms[pivot].name + ')')
            elif action['item'] == self.pivot and sum(self.alive) > 1:
                raise ValueError('Cannot switch to the pokemon on field!')
            elif not self.get_pivot().can_switch and common_action:
                raise ValueError(self.get_pivot().name + ' cannot switch now！')
        except ValueError as e:
            self.outlet(repr(e))
            return False
        else:
            return True

# ---- the end of the way it was ------------------------------------------------------------
