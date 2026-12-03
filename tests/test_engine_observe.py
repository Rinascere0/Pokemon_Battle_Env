"""What a seat sees of the battle (``engine/observe.py``): asked of the engine in one place, and it is what
``Game.get_state`` always answered (stage 3b of the architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_observe -v

What it holds:

* The way it was and the way it is agree.  Before this batch ``Game.get_state`` (``main/game.py``) held the
  whole of it.  The way it was written is kept at the end of this file, verbatim.  At every stop of the twelve
  battles of ``tests/test_engine_turn.py``, for both seats, and in situations made by hand, the old way and the
  new way answer the same dictionary: the same keys in the same order, the same values, and the same lists and
  dictionaries of the engine where there always were ones.  The shell of a copy answers the same.
* What a seat sees, in examples: its own side whole, the other side as a game shows it (never its item, a move
  only once it used PP, an ability only once it was shown), the field, the round, who lost.
* The keys of the answer are pinned.  A field added to what a seat sees fails the test until the list is changed
  on purpose.  What the answer gives that a game does not show is named here and not changed: pending issues 16
  and 71 are to be fixed on their own, as changes that are declared.
* Asking changes nothing.
* Nothing in ``engine/observe.py`` imports anything, tells, draws or writes; ``Game.get_state`` and the shell
  of a copy ask it and make nothing of the observation themselves.
"""
import ast
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import observe                                                    # noqa: E402
from tests.test_smart_ai import quiet                                         # noqa: E402
import tests.test_engine_queries as query_tests                               # noqa: E402
import tests.test_engine_turn as flow_tests                                   # noqa: E402

OBSERVE = os.path.join(ROOT, 'engine', 'observe.py')
OWN = ('name', 'id', 'lv', 'type', 'gender', 'nature', 'item', 'ability', 'weight', 'hp', 'maxhp', 'hp_perc',
       'atk', 'def', 'spa', 'spd', 'spe', 'status', 'status_turn', 'stat_lv', 'alive', 'belong', 'is_pivot',
       'moves', 'vstatus')
FOE = ('name', 'gender', 'id', 'type', 'lv', 'hp_perc', 'status', 'status_turn', 'stat_lv', 'weight', 'alive',
       'belong', 'is_pivot', 'item', 'ability', 'moves', 'vstatus')


def _shape(thing):
    """The keys of every dictionary of the answer, in their order, and where the lists are: the values are
    compared apart."""
    if isinstance(thing, dict):
        return tuple((key, _shape(value)) for key, value in thing.items())
    if isinstance(thing, list):
        return tuple(_shape(item) for item in thing)
    return None


def _asked(flow):
    """Ask everything of the battle as it stands."""
    for pid in (0, 1):
        flow.game.get_state(pid)
    copy = flow.clone()
    for pid in (0, 1):
        copy.game.get_state(pid)
        observe.observe(copy.game, pid)


class TheWayItWasAndTheWayItIs(unittest.TestCase):
    """``Game.get_state`` asks ``engine/observe.py``; what it answers is what it was, when the observation was
    made in the game itself (the way it was is at the end of this file)."""

    @quiet
    def test_at_every_stop_of_battles_of_many_mechanics(self):
        """The twelve battles of ``tests/test_engine_turn.py``, played on: at every stop both seats are asked
        what they see, the old way and the new way; at every third stop the same is asked of a copy."""
        stops, compared, copies = 0, 0, 0
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            env = flow_tests._battle(sheet_a, sheet_b)
            flow = env.flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                for pid in (0, 1):
                    was, is_ = _was_get_state(flow.game, pid), flow.game.get_state(pid)
                    self.assertEqual(_shape(was), _shape(is_), (stops, pid))
                    self.assertEqual(was, is_, (stops, pid))
                    compared += 1
                if stops % 3 == 0:
                    copy = flow.clone()
                    for pid in (0, 1):
                        self.assertEqual(_was_get_state(copy.game, pid), copy.game.get_state(pid), (stops, pid))
                        copies += 1
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(compared, 1200)
        self.assertGreaterEqual(copies, 400)

    @quiet
    def test_in_situations_made_by_hand(self):
        """Every kind of thing a seat can see: a battle is made for each, and the old way and the new way
        are asked of both seats."""
        situations = (
            ('free', {}),
            ('the foe has shown its ability', {'foe': {'ability_revealed': True}}),
            ('both have shown their ability', {'user': {'ability_revealed': True}, 'foe': {'ability_revealed': True}}),
            ('hurt', {'user': {'hp': 0.37}, 'foe': {'hp': 0.125}}),
            ('a status on each', {'user': {'status': 'brn', 'status_turn': 2}, 'foe': {'status': 'tox'}}),
            ('stages', {'user': {'stages': {'atk': 2, 'spe': -1}}, 'foe': {'stages': {'def': -2}}}),
            ('in the sun', {'field': {'weather': 'sunnyday'}}),
            ('on electric terrain, in Trick Room', {'field': {'terrain': 'Electric', 'pseudo': ['trickroom']}}),
            ('behind a Reflect', {'field': {'side': ['reflect']}}),
            ('in Magic Room: no item is in force', {'field': {'pseudo': ['magicroom']}}),
            ('Klutz and Embargo: their items are out of force',
             {'user': {'current_ability': 'Klutz'}, 'foe': {'vstatus': {'embargo': 1}}}),
            ('a berry under Unnerve is out of force',
             {'foe': {'item': 'Sitrus Berry', 'base_item': 'Sitrus Berry', 'current_ability': 'Unnerve'}}),
            ('Mega and Z', {'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)}),
        )
        for name, spec in situations:
            flow = query_tests._arranged(spec)
            flow.game.Round = 9
            flow.env.weather_turn, flow.env.terrain_turn = 3, 2
            flow.env.side_condition[0]['reflect'] = 4
            flow.env.slot_condition[1]['heal'] = 1
            for pid in (0, 1):
                foe = flow.players[1 - pid]
                foe.get_pivot().pp[0] -= 1                      # the foe has used its first move
                foe.get_pivot().ability_revealed = True
                was, is_ = _was_get_state(flow.game, pid), flow.game.get_state(pid)
                self.assertEqual(_shape(was), _shape(is_), name)
                self.assertEqual(was, is_, name)
            flow.env.loser = flow.players[1].name
            for pid in (0, 1):
                self.assertEqual(_was_get_state(flow.game, pid), flow.game.get_state(pid), name)
                self.assertEqual(flow.game.get_state(pid)['loser'], flow.players[1].name)

    def test_it_holds_the_engine_s_own_lists_and_dictionaries(self):
        """As it always did (pending issue 71): the types, the stages and the volatile statuses of a Pokemon, the
        conditions of the field and the masks are the engine's own, not copies."""
        flow = query_tests._arranged({})
        for pid in (0, 1):
            player, foe = flow.players[pid], flow.players[1 - pid]
            seen, was = flow.game.get_state(pid), _was_get_state(flow.game, pid)
            for info, before, pkm in zip(seen['my_team']['pkms'], was['my_team']['pkms'], player.pkms):
                for key, kept in (('vstatus', 'vstatus'), ('stat_lv', 'stat_lv'), ('type', 'attr')):
                    self.assertIs(info[key], getattr(pkm, kept))
                    self.assertIs(before[key], info[key])
            for info, before, pkm in zip(seen['foe_team']['pkms'], was['foe_team']['pkms'], foe.pkms):
                for key, kept in (('vstatus', 'vstatus'), ('stat_lv', 'stat_lv'), ('type', 'attr')):
                    self.assertIs(info[key], getattr(pkm, kept))
                    self.assertIs(before[key], info[key])
            for key, kept in (('slotcond', 'slot_condition'), ('sidecond', 'side_condition'), ('pseudo_weather', 'pseudo_weather')):
                self.assertIs(seen['env'][key], getattr(flow.env, kept))
                self.assertIs(was['env'][key], seen['env'][key])
            for key, kept in (('move', 'move_mask'), ('z', 'z_mask')):
                self.assertIs(seen['my_team']['masks'][key], getattr(player.get_pivot(), kept))
                self.assertIs(was['my_team']['masks'][key], seen['my_team']['masks'][key])
        # the answer is a new dictionary every time: what a seat does to it is not what the next one sees
        self.assertIsNot(flow.game.get_state(0), flow.game.get_state(0))


class WhatASeatSees(unittest.TestCase):
    """In examples."""

    @staticmethod
    def _in(spec=None):
        flow = query_tests._arranged(spec or {})
        return flow, flow.players[0].get_pivot(), flow.players[1].get_pivot()

    def test_its_own_side_whole_and_the_other_as_a_game_shows_it(self):
        flow, me, foe = self._in()
        mine = flow.game.get_state(0)
        own = mine['my_team']['pkms'][0]
        self.assertEqual((own['name'], own['item'], own['ability'], own['hp'], own['maxhp'], own['is_pivot']),
                         (me.name, me.base_item, me.current_ability, me.HP, me.maxHP, True))
        self.assertEqual(own['hp_perc'], me.HP / me.maxHP)
        self.assertEqual((own['atk'], own['def'], own['spa'], own['spd'], own['spe']), (me.Atk, me.Def, me.Satk, me.Sdef, me.Spe))
        self.assertEqual(own['moves'], [{'move_id': i, 'name': name, 'pp': pp, 'maxpp': maxpp}
                                        for i, (name, pp, maxpp) in enumerate(zip(me.moves, me.pp, me.maxpp))])
        self.assertEqual((mine['my_team']['pivot'], mine['my_team']['masks']),
                         (0, {'switch': me.can_switch, 'move': me.move_mask, 'mega': bool(flow.players[0].mega[0]),
                              'z': me.z_mask}))
        seen = mine['foe_team']['pkms'][0]
        self.assertEqual((seen['name'], seen['item'], seen['ability'], seen['hp_perc'], seen['belong']),
                         (foe.name, 'unrevealed', 'unrevealed', round(foe.HP / foe.maxHP, 2), 1))
        self.assertEqual(seen['moves'], [{'name': 'unrevealed'}] * 4)
        for key in ('nature', 'hp', 'maxhp', 'atk', 'def', 'spa', 'spd', 'spe'):
            self.assertNotIn(key, seen)
        # once the ability was shown and the move used: both are told
        foe.ability_revealed = True
        foe.pp[1] -= 1
        foe.HP = foe.HP * 3 // 4
        seen = flow.game.get_state(0)['foe_team']['pkms'][0]
        self.assertEqual((seen['ability'], seen['hp_perc']), (foe.ability, round(foe.HP / foe.maxHP, 2)))
        self.assertEqual(seen['moves'][1], {'name': foe.moves[1], 'pp': foe.pp[1], 'maxpp': foe.maxpp[1]})
        self.assertEqual(seen['moves'][0], {'name': 'unrevealed'})
        self.assertEqual(seen['item'], 'unrevealed')
        self.assertEqual(_was_get_state(flow.game, 0), flow.game.get_state(0))

    def test_the_field_and_the_round(self):
        flow = query_tests._arranged({'field': {'weather': 'sunnyday', 'terrain': 'Electric', 'pseudo': ['trickroom']}})
        env = flow.env
        env.weather_turn, env.terrain_turn = 4, 3
        env.side_condition[0]['reflect'] = 3
        env.side_condition[1]['lightscreen'] = 5
        env.slot_condition[1]['heal'] = 2
        flow.game.Round = 7
        for pid in (0, 1):
            seen = flow.game.get_state(pid)
            self.assertEqual(tuple(seen['env']), ('weather', 'terrain', 'slotcond', 'sidecond', 'pseudo_weather'))
            self.assertEqual(seen['env']['weather'], {'name': 'sunnyday', 'remain': 4})
            self.assertEqual(seen['env']['terrain'], {'name': 'Electric', 'remain': 3})
            self.assertEqual(seen['env']['sidecond'][1]['lightscreen'], 5)
            self.assertEqual(seen['env']['pseudo_weather']['trickroom'], 1)
            self.assertEqual(seen['round'], 7)
            self.assertEqual(_was_get_state(flow.game, pid), seen)

    @quiet
    def test_before_the_leads_are_chosen(self):
        env = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER)
        for pid in (0, 1):
            seen = env.game.get_state(pid)
            self.assertEqual((seen['my_team']['pivot'], seen['foe_team']['pivot']), (-1, -1))
            self.assertEqual([info['is_pivot'] for info in seen['my_team']['pkms']], [False] * 6)
            self.assertEqual(_was_get_state(env.game, pid), seen)

    def test_who_lost(self):
        flow = query_tests._arranged({})
        self.assertIsNone(flow.game.get_state(0)['loser'])
        flow.env.loser = flow.players[1].name
        self.assertEqual(flow.game.get_state(0)['loser'], flow.players[1].name)
        self.assertEqual(flow.game.get_state(1)['loser'], flow.players[1].name)

    def test_the_places_on_the_field_as_the_old_way_worked_them_out(self):
        """Pending issue 71: the other side's ``is_pivot`` is worked out with the seat's own place on the field.
        Not changed here."""
        flow = query_tests._arranged({})
        flow.players[1].pivot = 3
        seen = flow.game.get_state(0)
        self.assertEqual(seen['foe_team']['pivot'], 3)
        self.assertEqual([info['is_pivot'] for info in seen['foe_team']['pkms']], [True, False, False, False, False, False])
        self.assertEqual(_was_get_state(flow.game, 0), seen)
        self.assertEqual([info['is_pivot'] for info in seen['my_team']['pkms']], [True, False, False, False, False, False])

    def test_the_item_it_holds_not_the_one_in_force(self):
        """Of its own Pokemon a seat sees the item it holds (``base_item``), as it always was -- not the one the
        rules consult at that moment (``item``, what the last ``calc_stat`` left), which is none in Magic Room, with
        Klutz or Embargo, and for a berry under Unnerve."""
        flow, me, foe = self._in()
        self.assertEqual((me.item, me.base_item), ('Leftovers', 'Leftovers'))
        flow.env.pseudo_weather['magicroom'] = 1
        me.calc_stat(flow.env, foe)
        self.assertIsNone(me.item)                              # out of force: that is what the engine keeps
        self.assertEqual(flow.game.get_state(0)['my_team']['pkms'][0]['item'], me.base_item)
        self.assertEqual(_was_get_state(flow.game, 0), flow.game.get_state(0))
        situations = (({'user': {'current_ability': 'Klutz'}}, 0, 'Leftovers'),
                      ({'user': {'vstatus': {'embargo': 1}}}, 0, 'Leftovers'),
                      ({'foe': {'item': 'Sitrus Berry', 'base_item': 'Sitrus Berry', 'current_ability': 'Unnerve'}}, 1,
                       'Sitrus Berry'))
        for spec, seat, item in situations:
            flow = query_tests._arranged(spec)
            player = flow.players[seat]
            self.assertIsNone(player.get_pivot().item), spec       # the item is out of force there: the situation meant
            for pid in (0, 1):
                seen = flow.game.get_state(pid)
                self.assertEqual(seen['my_team']['pkms'][flow.players[pid].pivot]['item'], flow.players[pid].get_pivot().base_item,
                                 (spec, pid))
                self.assertEqual(_was_get_state(flow.game, pid), seen, (spec, pid))
            self.assertEqual(flow.game.get_state(seat)['my_team']['pkms'][player.pivot]['item'], item)

    def test_whether_its_pokemon_may_be_switched_out(self):
        """Of its Pokemon on the field a seat is told whether it may be switched out, as the engine kept it
        (``can_switch``, what the end of a turn left there): the engine's own value, and not always yes."""
        flow, me, foe = self._in()
        self.assertTrue(me.can_switch)
        for can_switch in (False, True):
            me.can_switch = can_switch                          # as the end of a turn leaves it on a trapped Pokemon
            seen = flow.game.get_state(0)
            self.assertIs(seen['my_team']['masks']['switch'], me.can_switch)
            self.assertEqual(_was_get_state(flow.game, 0), seen)


class WhatASeatSeesIsPinned(unittest.TestCase):
    """The keys of the answer, in their order.  What it gives that a game does not show: the other side's
    volatile statuses and the count of its status, its place on the field worked out with the seat's own (pending
    issue 71), and stats that are those of the last ``calc_stat`` (pending issue 16).  Each is to be changed on
    its own; a field added here fails this test until the lists above are changed on purpose."""

    @quiet
    def test_the_keys_of_the_answer(self):
        flow = query_tests._arranged({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)})
        for pid in (0, 1):
            foe = flow.players[1 - pid].get_pivot()
            foe.pp[0] -= 1
            foe.ability_revealed = True
            seen = flow.game.get_state(pid)
            self.assertEqual(tuple(seen), ('round', 'my_team', 'foe_team', 'env', 'loser'))
            self.assertEqual(tuple(seen['my_team']), ('pkms', 'pivot', 'masks'))
            self.assertEqual(tuple(seen['foe_team']), ('pkms', 'pivot'))
            self.assertEqual(tuple(seen['my_team']['masks']), ('switch', 'move', 'mega', 'z'))
            self.assertEqual(len(seen['my_team']['pkms']), 6)
            self.assertEqual(len(seen['foe_team']['pkms']), 6)
            for info in seen['my_team']['pkms']:
                self.assertEqual(tuple(info), OWN)
                self.assertEqual([tuple(move) for move in info['moves']], [('move_id', 'name', 'pp', 'maxpp')] * 4)
            for number, info in enumerate(seen['foe_team']['pkms']):
                self.assertEqual(tuple(info), FOE)
                shapes = [tuple(move) for move in info['moves']]
                self.assertEqual(shapes, ([('name', 'pp', 'maxpp')] if number == 0 else [])
                                 + [('name',)] * (3 if number == 0 else 4))
            self.assertEqual(tuple(seen['env']), ('weather', 'terrain', 'slotcond', 'sidecond', 'pseudo_weather'))
            self.assertEqual(tuple(seen['env']['weather']), ('name', 'remain'))
            self.assertEqual(tuple(seen['env']['terrain']), ('name', 'remain'))
        # what the other side is not told of: all of this and nothing else (its level it is told)
        self.assertEqual(tuple(name for name in OWN if name not in FOE),
                         ('nature', 'hp', 'maxhp', 'atk', 'def', 'spa', 'spd', 'spe'))


class AskingChangesNothing(unittest.TestCase):
    """The observation is asked of a battle as it stands and leaves it as it was: nothing the engine keeps, and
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
    def test_in_situations_made_by_hand(self):
        for spec in ({}, {'foe': {'ability_revealed': True}}, {'field': {'weather': 'RainDance', 'side': ['reflect']}},
                     {'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)}):
            self._untouched(query_tests._arranged(spec), repr(spec)[:60])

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
                if stops % 7 == 0:
                    self._untouched(flow, where)
                    asked += 1
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(asked, 30)


class TheObservationCannotTouchAnything(unittest.TestCase):
    """The shape of the code: the observation imports nothing, tells no log, draws nothing, writes nothing; and
    the game and the shell of a copy make nothing of it themselves."""

    @staticmethod
    def _tree(path):
        return ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())

    def test_it_imports_nothing_and_tells_draws_or_writes_nothing(self):
        tree = self._tree('engine/observe.py')
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom), getattr(node, 'lineno', 0))
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ('emit', 'print', 'random', 'copy', 'deepcopy'), node.lineno)
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ('rng', 'outlet', 'default_rng', 'default_outlet', 'keeps_events'), node.lineno)
        own = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        self.assertEqual(own, {'own_mon', 'foe_mon', 'field_of', 'observe'})
        builtins_ = {'enumerate', 'zip', 'bool', 'round'}
        for fn in tree.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            given = {arg.arg for arg in fn.args.args}
            for node in ast.walk(fn):
                if isinstance(node, (ast.Assign, ast.AugAssign)):
                    # what is written must be the function's own (a local) or a slot of a dictionary it made
                    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                        root = target
                        while isinstance(root, (ast.Attribute, ast.Subscript)):
                            root = root.value
                        if isinstance(root, ast.Attribute) or isinstance(root, ast.Name) and root.id in given:
                            self.fail('%s writes %s, line %d' % (fn.name, ast.unparse(target), node.lineno))
                        if isinstance(target, ast.Subscript) and not (
                                isinstance(target.value, ast.Name) and target.value.id == 'info'):
                            self.fail('%s writes into %s, line %d' % (fn.name, ast.unparse(target), node.lineno))
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        self.assertIn(node.func.id, own | builtins_, (fn.name, node.lineno))
                    else:
                        # the one call on something given: where the Pokemon on the field of a seat is read
                        self.assertEqual((ast.unparse(node.func.value), node.func.attr), ('player', 'get_pivot'),
                                         (fn.name, node.lineno))

    def test_the_game_and_the_shell_of_a_copy_make_nothing_of_it(self):
        """``Game.get_state`` and ``_Shell.get_state`` ask ``observe`` and do nothing else: neither names what is
        kept from a seat, which is written once, in ``engine/observe.py``."""
        game = open(os.path.join(ROOT, 'main/game.py'), encoding='utf-8').read()
        method = game[game.index('    def get_state(self, pid):\n'):]
        method = method[:method.index('\n\n', 1)].rstrip()
        self.assertTrue(method.endswith('        return observe(self, pid)'), method)
        turn = open(os.path.join(ROOT, 'engine/turn.py'), encoding='utf-8').read()
        shell = turn[turn.index('    def get_state(self, pid):\n'):]
        shell = shell[:shell.index('\n\n', 1)].rstrip()
        self.assertTrue(shell.endswith('        return observe(self, pid)'), shell)
        self.assertNotIn('import', shell)
        self.assertNotIn("'unrevealed'", game)
        self.assertNotIn("'unrevealed'", turn)
        said = [node for node in ast.walk(self._tree('engine/observe.py'))
                if isinstance(node, ast.Constant) and node.value == 'unrevealed']
        self.assertEqual(len(said), 1, 'written once, as the constant')


# ---- the way it was: made by a script from 534d60c:main/game.py, do not edit --------------------

def _was_get_state(self, pid):
    """``Game.get_state`` of ``main/game.py`` at 534d60c, verbatim: it made the observation here.  Nothing of this is the engine's; it is kept for the comparisons above."""
    player = self.players[pid]
    foe = self.players[1 - pid]
    state = {}
    my_team = {}
    pkms = []
    for pkm_id, pkm in enumerate(player.pkms):
        pkm_info = {'name': pkm.name,
                    'id': pkm_id,
                    'lv': pkm.lv,
                    'type': pkm.attr,
                    'gender': pkm.gender,
                    'nature': pkm.nature,
                    'item': pkm.base_item,
                    'ability': pkm.current_ability,
                    'weight': pkm.weight,
                    'hp': pkm.HP,
                    'maxhp': pkm.maxHP,
                    'hp_perc': pkm.HP / pkm.maxHP,
                    'atk': pkm.Atk,
                    'def': pkm.Def,
                    'spa': pkm.Satk,
                    'spd': pkm.Sdef,
                    'spe': pkm.Spe,
                    'status': pkm.status,
                    'status_turn': pkm.status_turn,
                    'stat_lv': pkm.stat_lv,
                    'alive': pkm.alive,
                    'belong': pid,
                    'is_pivot': player.pivot == pkm_id}
        moves = []
        for move_id, move in enumerate(pkm.moves):
            moves.append(
                {'move_id': move_id, 'name': move, 'pp': pkm.pp[move_id], 'maxpp': pkm.maxpp[move_id]})
        pkm_info['moves'] = moves
        #    total_vstatus = {}
        #    for vstatus, turn in pkm.vstatus.items():
        #        if turn:
        #            total_vstatus[vstatus] = turn
        pkm_info['vstatus'] = pkm.vstatus
        pkms.append(pkm_info)

    sideconds = {}
    for sidecond, turn in self.env.side_condition[pid].items():
        if turn > 0:
            sideconds[sidecond] = turn

    slotconds = {}
    for slotcond, turn in self.env.slot_condition[pid].items():
        if turn:
            slotconds[slotcond] = turn

    my_pivot_id = player.pivot
    my_pivot = player.get_pivot()
    masks = {'switch': my_pivot.can_switch, 'move': my_pivot.move_mask,
             'mega': bool(player.mega[my_pivot_id]), 'z': my_pivot.z_mask}
    my_team['pkms'] = pkms
    my_team['pivot'] = player.pivot
    my_team['masks'] = masks

    foe_team = {}
    foe_pkms = []
    for pkm_id, pkm in enumerate(foe.pkms):
        pkm_info = {'name': pkm.name,
                    'gender': pkm.gender,
                    'id': pkm_id,
                    'type': pkm.attr,
                    'lv': pkm.lv,
                    'hp_perc': round(pkm.HP / pkm.maxHP, 2),
                    'status': pkm.status,
                    'status_turn': pkm.status_turn,
                    'stat_lv': pkm.stat_lv,
                    'weight': pkm.weight,
                    'alive': pkm.alive,
                    'belong': 1 - pid,
                    'is_pivot': player.pivot == pkm_id
                    }
        if True:
            pkm_info['item'] = 'unrevealed'

        if pkm.ability_revealed:
            pkm_info['ability'] = pkm.ability
        else:
            pkm_info['ability'] = 'unrevealed'

        moves = []
        for move_id, (move, pp, maxpp) in enumerate(zip(pkm.moves, pkm.pp, pkm.maxpp)):
            if pp < maxpp:
                moves.append({'name': move, 'pp': pkm.pp[move_id], 'maxpp': pkm.maxpp[move_id]})
            else:
                moves.append({'name': 'unrevealed'})
        pkm_info['moves'] = moves

        pkm_info['vstatus'] = pkm.vstatus
        foe_pkms.append(pkm_info)

    foe_sideconds = {}
    for sidecond, turn in self.env.side_condition[1 - pid].items():
        if turn > 0:
            foe_sideconds[sidecond] = turn

    foe_slotconds = {}
    for slotcond, turn in self.env.slot_condition[1 - pid].items():
        if turn:
            foe_slotconds[slotcond] = turn

    foe_team['pkms'] = foe_pkms
    foe_team['pivot'] = foe.pivot

    env = {'weather': {'name': self.env.weather, 'remain': self.env.weather_turn},
           'terrain': {'name': self.env.terrain, 'remain': self.env.terrain_turn},
           'slotcond': self.env.slot_condition,
           'sidecond': self.env.side_condition,
           'pseudo_weather': self.env.pseudo_weather}

    state['round'] = self.Round
    state['my_team'] = my_team
    state['foe_team'] = foe_team
    state['env'] = env
    state['loser'] = self.log.loser

    return state

# ---- the end of the way it was ------------------------------------------------------------
