"""What a seat hands in, taken or refused (``engine/actions.py``): the rule of the seat's own checks, in the
engine (stage 3c of the architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_actions -v

What it holds:

* What the rule says, in examples: each refusal with its message and what was said before it; the move written
  into the action; a move handed in as itself (``move_slot``).
* The window's player decides the same: ``UI_Player.check_valid_switch``, which keeps its own wording and prints
  itself, says of every switch what the rule says, in every situation made by hand.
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

from engine.ids import ActionType


from engine.queries import gen_z_move

from ui.ui_player import UI_Player                                            # noqa: E402
from tests.fixtures import quiet                                                 # noqa: E402
import tests.test_engine_legal as legal_tests                                    # noqa: E402
import tests.test_engine_queries as query_tests                                  # noqa: E402
import tests.test_engine_turn as flow_tests                                      # noqa: E402

try:
    from ai.neural.env import N_ACTIONS, engine_action
except ImportError:                                                               # numpy is not there: 18 ids all the same
    N_ACTIONS, engine_action = 18, None

ACTIONS = os.path.join(ROOT, 'engine', 'actions.py')
LEGALITY = os.path.join(ROOT, 'engine', 'legality.py')
PLAYER = os.path.join(ROOT, 'ai', 'players.py')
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


def _settled(flow):
    """The limits of the Pokemon on the field are decided, as the end of a turn does."""
    flow.utils.finish_turn(flow.env, list(flow.players))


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
        switched out; a forced switch (a lead, a replacement, a switch inside the turn) does not.  The place
        on the field is refused whatever is left (pending issue 111: the last one on the field and a side
        with none left used to be taken anywhere, as the training environment's masks never did)."""
        flow, me, pivot = self._in({'user': {'vstatus': {'partiallytrapped': 3}}})
        self.assertFalse(pivot.can_switch)
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 1},
                                       as_an_action_of_a_turn=True), (pivot.name + ' cannot switch now！', None))
        actions.take_switch(me, {'type': ActionType.Switch, 'item': 1})
        me.alive[:] = [1, 0, 0, 0, 0, 0]
        # the last Pokemon of the side on the field: its place is refused, forced switch or not (the masks
        # have never given it); the place is asked before the limit of the one on the field
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 0}),
                         ('Cannot switch to the pokemon on field!', None))
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 0},
                                       as_an_action_of_a_turn=True), ('Cannot switch to the pokemon on field!', None))
        me.alive[:] = [0, 0, 0, 0, 0, 0]                           # a side with nothing left: nothing to switch to
        self.assertEqual(self._refused(actions.take_switch, me, {'type': ActionType.Switch, 'item': 3}),
                         ('Cannot switch to exhausted pokemon! (' + me.pkms[3].name + ')', 0))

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
        """``UI_Player.check_valid_switch`` is defined in ``ui/ui_player.py``, and the rule is written nowhere
        else any more: the comparisons above hold that the window decides as the engine does."""
        self.assertIn('check_valid_switch', vars(UI_Player))
        self.assertNotIn('check_valid_action', vars(UI_Player))
        source = open(PLAYER, encoding='utf-8').read()
        for said in ('Invalid switch action', 'Invalid move id', 'cannot mega now', 'cannot use Z now', 'Cannot switch to'):
            self.assertNotIn(said, source, said)


class _WindowShim(UI_Player):
    """The window's player with nothing but its checks: nobody is asked of it (as the oracle's ``_Window`` was)."""

    def gen_action(self):
        raise RuntimeError('nobody is asked here')

    def gen_switch(self, switch_type):
        raise RuntimeError('nobody is asked here')


class WhatTheWindowSays(unittest.TestCase):
    """The window's player keeps its own wording for a refused switch, and its verdict is the rule's."""

    @quiet
    def test_of_every_switch_in_situations_made_by_hand(self):
        """Every limit the rule knows, a battle for each: the window's player and the seat agree on every
        switch they are asked of, in every place and in common-action form."""
        made = [(name, query_tests._arranged(spec)) for name, spec in legal_tests.SITUATIONS]
        made.append(('a Scizor with its stone against a Z crystal',
                     query_tests._arranged({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)})))
        self.assertGreaterEqual(len(made), 25)
        for name, flow in made:
            _settled(flow)
            for seat in (0, 1):
                seat_player = flow.players[seat]
                window = object.__new__(_WindowShim)
                window.__dict__ = seat_player.__dict__
                with contextlib.redirect_stdout(io.StringIO()):
                    for place in list(range(6)) + [6, -1]:
                        action = {'type': ActionType.Switch, 'item': place}
                        for common in (False, True):
                            self.assertEqual(window.check_valid_switch(dict(action), common_action=common),
                                             seat_player.check_valid_switch(dict(action), common_action=common),
                                             (name, seat, place, common))


class TheRuleCannotTouchAnything(unittest.TestCase):
    """The shape of the code: the rule imports nothing that can act, tells no log, draws nothing, prints nothing
    and writes nothing but the move into the action it is given; the seat's checks hold no rule of their own any
    more; the rule of the places of a team is asked of one function."""

    @staticmethod
    def _tree(path):
        return ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())

    def test_it_imports_the_tables_and_the_legality_only(self):
        """The move table (Struggle), ``engine.ids`` and ``engine.legality``, at the top of the module and nowhere
        else: nothing of ``main``, nothing that draws, no door to the log."""
        tree = self._tree('engine/actions.py')
        modules = {node.module for node in tree.body if isinstance(node, ast.ImportFrom)}
        modules |= {alias.name for node in tree.body if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(modules, {'data.moves', 'engine.ids', 'engine'})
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
        tree = self._tree('ai/players.py')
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


