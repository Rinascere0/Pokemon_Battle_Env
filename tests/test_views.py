"""Tests of ``engine/views.py``: what the old AIs (``ai/legacy/tool.py``, ``ai/legacy/tool2.py``) hand to the engine's queries.

Run from the repository root::

    python -m unittest tests.test_views -v

A ``Seen`` is a Pokemon as an AI believes it is, built from the observation (dictionaries); a ``Field`` is the
field of the observation.  What is guarded here:

- every attribute ``engine/queries.py`` (and the two helpers it asks of ``engine/queries.py``) reads of a Pokemon
  is on a ``Seen`` -- the list is read off the source, so that a query that starts reading something new fails
  here until the views carry it; and what the queries -- with the registries that read the field for them since
  batch 5b of the refactor -- ask of the field is on a ``Field``;
- an own view answers as the Pokemon does: on the twelve battles of ``tests/test_engine_turn.py``, at every stop,
  ``queries.damage`` and ``queries.turned_away`` answer the same for the views as for the real objects, except
  where the observation does not say what the real object holds (the neutral defaults of ``engine/views.py``: nothing
  has hit it this turn, it is not about to switch ...) -- and every difference there is under such an attribute;
- a believed view made with the truth (the raw stats, the ability and the item of the real Pokemon) has the stats
  the engine works out;
- a view is what the observation says, and nothing more; asking the queries of views changes nothing and draws
  nothing;
- what a decision keeps (``views.OfThisDecision``): the same dictionaries asked of again get the views worked out
  before, inside the block only, and the dictionaries themselves are not kept.
"""
import contextlib
import copy
import gc
import io
import ast
import os
import random
import sys
import threading
import unittest
import weakref

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                           # noqa: E402
from data.pokedex import pokedex                                       # noqa: E402
from engine import queries                                             # noqa: E402
from engine import views# noqa: E402

from data.keys import icon_key, pkm_to_key
from engine.queries import calc_stat_lv

import tests.test_engine_queries as query_tests                        # noqa: E402
import tests.test_engine_turn as flow_tests                            # noqa: E402

QUERIES = os.path.join(ROOT, 'engine', 'queries.py')
FUNCTIONS = os.path.join(ROOT, 'engine', 'queries.py')
HOOKS = os.path.join(ROOT, 'engine', 'hooks.py')                       # the registries read the field for the queries
HANDLERS = os.path.join(ROOT, 'engine', 'rules', 'field_query.py')     # the handlers of the field on the query side
ABILITY_HANDLERS = os.path.join(ROOT, 'engine', 'rules', 'ability_query.py')  # the handlers of abilities on the query side
ITEM_HANDLERS = os.path.join(ROOT, 'engine', 'rules', 'item_query.py')  # the handlers of items on the query side
MOVE_HANDLERS = os.path.join(ROOT, 'engine', 'rules', 'moves_query.py')  # the handlers of moves on the query side
THE_POKEMON = ('pkm', 'user', 'target', 'first', 'second')       # what engine/queries.py calls a Pokemon
THE_ASKED_MOVES = ('earthquake', 'thunderbolt', 'pursuit', 'closecombat', 'knockoff', 'heavyslam', 'psychic',
                   'return', 'thunderwave')
# what a view takes neutral, and when the real object is not at that default
DEFAULTS = (('round_dmg', lambda p: p.round_dmg == {'Physical': 0, 'Special': 0}),
            ('flash_fire', lambda p: not p.flash_fire),
            ('lock_round', lambda p: p.lock_round in (0, 1)),
            ('multi_count', lambda p: p.multi_count == 0),
            ('metronome', lambda p: p.metronome == 0),
            ('off_field', lambda p: p.off_field is None),
            ('to_switch', lambda p: not p.to_switch),
            ('used_move', lambda p: not p.used_move),
            ('unburden', lambda p: not p.unburden))
RAW = {'hp': 301, 'atk': 200, 'def': 150, 'spa': 120, 'spd': 170, 'spe': 130}      # an estimate of six raw stats


def _tree(path):
    with open(path, encoding='utf-8') as handle:
        return ast.parse(handle.read())


def _read_of(tree, names):
    """The attributes read, in ``tree``, of the variables called ``names``."""
    return {node.attr for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in names}


def _function(tree, name):
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _not_at_default(pkm):
    return [name for name, at_default in DEFAULTS if not at_default(pkm)]


def _values(value):
    """What a ``__slots__`` object holds, in its slots' order."""
    return [getattr(value, name) for name in type(value).__slots__]


def _state(spec=None):
    """A battle waiting for the moves of its first turn, arranged as ``spec`` says (``tests/test_engine_queries.py``):
    the flow and what each seat sees."""
    flow = query_tests._arranged(spec or {})
    return flow, {pid: flow.game.get_state(pid) for pid in (0, 1)}


def _mine(seen):
    """What seat 0 sees of the Pokemon it has on the field, and of the one across from it."""
    mine, foes = seen[0]['my_team'], seen[0]['foe_team']
    return mine['pkms'][mine['pivot']], foes['pkms'][foes['pivot']]


class EveryAttributeTheQueriesReadIsOnASeen(unittest.TestCase):

    def test_it_is(self):
        read = _read_of(_tree(QUERIES), THE_POKEMON)
        # since batch 5d-7/5e-2/5g-2 the query-side ability, item and move handlers read Pokemon attributes FOR the
        # queries; loafs, choice_lock_move and assault_vest_keeps_status_moves are asked only by engine/legality.py
        # (which does not take a Seen view)
        ability_tree = _tree(ABILITY_HANDLERS)
        item_tree = _tree(ITEM_HANDLERS)
        move_tree = _tree(MOVE_HANDLERS)
        only_of_legality = ('choice_lock_move', 'assault_vest_keeps_status_moves')
        query_handlers = ast.Module(
            body=[node for node in ability_tree.body
                  if not (isinstance(node, ast.FunctionDef) and node.name == 'loafs')]
                 + [node for node in item_tree.body
                    if not (isinstance(node, ast.FunctionDef) and node.name in only_of_legality)]
                 + list(move_tree.body),
            type_ignores=[])
        read |= _read_of(query_handlers, THE_POKEMON)
        functions = _tree(FUNCTIONS)
        for name in ('calc_type_buff', 'imm_ground'):
            read |= _read_of(_function(functions, name), THE_POKEMON)
        self.assertEqual(read - set(views.Seen.__slots__), set())
        # the list was read off the source: it holds what the queries ask of a Pokemon
        # (poison and toxic left it with issue 21's fix: the queries read `status` again;
        # the views keep their own derived slots for the old AIs' scoring)
        self.assertLessEqual({'Atk', 'Satk', 'Def', 'Sdef', 'Spe', 'Acc', 'Eva', 'stats', 'stat_lv', 'vstatus',
                              'status', 'round_dmg', 'weight', 'base_weight', 'current_ability',
                              'off_field', 'to_switch', 'used_move', 'lock_round', 'metronome', 'multi_count'}, read)

    def test_the_field_has_what_the_queries_ask_of_it(self):
        asked = _read_of(_tree(QUERIES), ('env',))
        # since batch 5b/5d-7 of the refactor the registries read the field FOR the queries (the asks of the field in
        # engine/hooks.py and the query-side handlers of the rule layer): a view is handed to them as an Env.
        # A module of the settle side is not to be added here: the old AIs ask the queries only.
        tree = _tree(HOOKS)
        read = ast.Module(body=[_function(tree, name) for name in ('ask_field', 'ask_side', 'ask_slot')]
                          + list(_tree(HANDLERS).body) + list(_tree(ABILITY_HANDLERS).body), type_ignores=[])
        asked |= _read_of(read, ('env',))
        # the registries ask a side's and a slot's conditions of the field itself (``get_sidecond``, ``get_slotcond``),
        # as the rule did before it moved: a field may answer them its own way (tests/test_old_ai_queries.py does)
        how = {'get_sidecond', 'get_slotcond'}
        self.assertEqual(asked, {'weather', 'terrain', 'pseudo_weather', 'neutralizing_gas'} | how)
        self.assertLessEqual(asked - how, set(views.Field.__slots__))
        self.assertTrue(callable(views.Field.__getattribute__))


class AnOwnViewAnswersAsThePokemonDoes(unittest.TestCase):
    """On the twelve battles of ``tests/test_engine_turn.py``: at every stop, of a copy whose Pokemon have their
    stats worked out as they are at the stop (as ``prep`` does before a turn), every Pokemon of a seat as the user
    and every Pokemon of the other seat as the target -- the target taken as its own seat sees it, so that
    everything is told.  What ``queries.damage`` and ``queries.turned_away`` answer for the views is what they
    answer for the real objects."""

    @staticmethod
    def _walk():
        """``(stops, pairs compared, differences by the default that is not what the real object holds,
        differences under no default)``."""
        stops, compared, by_default, unexplained = 0, 0, {}, []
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
                stops += 1
                copy_of = flow.clone()
                env = copy_of.env
                for player in copy_of.players:
                    across = copy_of.players[1 - player.pid].get_pivot()
                    for pkm in player.pkms:
                        pkm.calc_stat(env, across if pkm is player.get_pivot() else None)
                seen = {pid: copy_of.game.get_state(pid) for pid in (0, 1)}
                for pid in (0, 1):
                    theirs = copy_of.players[1 - pid]
                    field = views.Field(seen[pid]['env'])
                    for place, pkm in enumerate(copy_of.players[pid].pkms):
                        user = views.own(seen[pid]['my_team']['pkms'][place], field)
                        for tplace, tpkm in enumerate(theirs.pkms):
                            # the target as its own seat sees it: with its item and its real stats
                            target = views.own(seen[1 - pid]['my_team']['pkms'][tplace], field)
                            views.in_force(user, field, target)
                            compared += 1
                            for move in pkm.move_infos:
                                was = queries.damage(pkm, tpkm, move, env, False)
                                is_ = queries.damage(user, target, move, field, False)
                                if _values(was) != _values(is_):
                                    under = sorted(set(_not_at_default(pkm)) | set(_not_at_default(tpkm)))
                                    if under:
                                        by_default[under[0]] = by_default.get(under[0], 0) + 1
                                    else:
                                        unexplained.append((moves, move['name'], was, is_))
                                turned = queries.turned_away(pkm, tpkm, move, env)
                                turned_seen = queries.turned_away(user, target, move, field)
                                if repr(turned) != repr(turned_seen):
                                    unexplained.append((moves, move['name'], 'turned away', turned, turned_seen))
                flow_tests._submit(flow, plan)
        return stops, compared, by_default, unexplained

    def test_at_every_stop_of_battles_of_many_mechanics(self):
        with contextlib.redirect_stdout(io.StringIO()):
            stops, compared, by_default, unexplained = self._walk()
        self.assertGreaterEqual(stops, 600)
        self.assertGreaterEqual(compared, 44000)
        self.assertEqual(unexplained[:6], [], '%d differences under no default' % len(unexplained))
        # where the observation does not say it: a Pokemon about to switch (Pursuit hits it twice as hard)
        self.assertLessEqual(set(by_default), {'to_switch', 'round_dmg', 'used_move', 'metronome'}, by_default)
        self.assertLessEqual(sum(by_default.values()), 20, by_default)

    def test_a_believed_view_made_with_the_truth_has_the_engine_s_stats(self):
        """A Pokemon of the other side, as its foe sees it, given its real raw stats, ability and item: the battle
        stats a belief works out are those its own seat's observation gives (the engine's, as they are now)."""
        lefties, berry = {'item': 'Leftovers'}, {'item': 'Sitrus Berry', 'base_item': 'Sitrus Berry'}
        situations = (
            ('plain', {}),
            ('hurt, with a status and stages', {'foe': {'hp': 0.41, 'status': 'par', 'stages': {'atk': 2, 'spe': -1, 'def': -2}}}),
            ('badly poisoned, confused, behind screens in the rain', {'foe': {'status': 'tox', 'vstatus': {'confusion': 2}},
                                                                      'field': {'weather': 'RainDance', 'side': ['reflect', 'lightscreen']}}),
            ('burned, with a Choice item', {'foe': {'status': 'brn', 'item': 'Choice Band', 'base_item': 'Choice Band'}}),
            ('in Magic Room', {'user': lefties, 'field': {'pseudo': ['magicroom']}}),
            ('Embargo on it, a berry in hand, its foe under Unnerve', {'foe': dict(berry, vstatus={'embargo': 2}),
                                                                      'user': {'current_ability': 'Unnerve'}}),
            ('in Wonder Room', {'field': {'pseudo': ['wonderroom']}}),
        )
        for name, spec in situations:
            flow, seen = _state(spec)
            for pid in (0, 1):
                foe = flow.players[1 - pid].get_pivot()
                foes = seen[pid]['foe_team']
                shown, truth_info = foes['pkms'][foes['pivot']], seen[1 - pid]['my_team']['pkms'][seen[1 - pid]['my_team']['pivot']]
                field = views.Field(seen[pid]['env'])
                belief = views.believed(dict(shown, item=foe.base_item, ability=foe.current_ability), dict(foe.stats), field)
                truth = views.own(truth_info, field)
                for stat in ('Atk', 'Def', 'Satk', 'Sdef', 'Spe', 'Eva', 'Acc', 'weight', 'item'):
                    self.assertEqual(getattr(belief, stat), getattr(truth, stat), (name, stat))
                self.assertEqual(belief.maxHP, foe.stats['hp'], name)
                self.assertEqual(belief.HP, foe.stats['hp'] * shown['hp_perc'], name)


class AViewIsWhatTheObservationSays(unittest.TestCase):
    """Hand-made situations (``tests/test_engine_queries.py``): what a view holds is what the observation's
    dictionary says, what the pokedex says of its species, and the neutral defaults."""

    def test_an_own_view(self):
        flow, seen = _state({'user': {'hp': 0.37, 'status': 'brn', 'status_turn': 2}})
        info, _ = _mine(seen)
        field = views.Field(seen[0]['env'])
        mine = views.own(info, field)
        entry = pokedex[pkm_to_key(info['name'])]
        self.assertEqual((mine.name, mine.attr, mine.lv, mine.gender), (info['name'], info['type'], info['lv'], info['gender']))
        self.assertEqual((mine.ability, mine.current_ability), (info['ability'], info['ability']))
        self.assertEqual((mine.HP, mine.maxHP), (info['hp'], info['maxhp']))
        self.assertEqual((mine.Atk, mine.Def, mine.Satk, mine.Sdef, mine.Spe),
                         (info['atk'], info['def'], info['spa'], info['spd'], info['spe']))
        self.assertEqual((mine.status, mine.status_turn, mine.pid), (info['status'], info['status_turn'], info['belong']))
        self.assertIs(mine.vstatus, info['vstatus'])
        self.assertIs(mine.stat_lv, info['stat_lv'])
        self.assertEqual((mine.base_item, mine.item), (info['item'], info['item']))
        self.assertEqual(mine.weight, info['weight'])
        self.assertEqual(mine.base_weight, entry['weightkg'])
        self.assertEqual(mine.can_evo, 'evos' in entry)
        self.assertEqual((mine.Eva, mine.Acc), (calc_stat_lv(info['stat_lv']['evasion']), calc_stat_lv(info['stat_lv']['accuracy'])))
        self.assertIsNone(mine.stats)                 # the raw stats are not in the observation
        self.assertEqual(_not_at_default(mine), [])   # (and the Pokemon it was made from holds the defaults too)
        self.assertEqual((mine.off_field, mine.to_switch, mine.used_move), (None, False, None))
        self.assertEqual(mine.lock_round, 1)          # not locked: the first round of a lock, not 0 (Rollout halves on 0)

    def test_poison_and_toxic_follow_the_status(self):
        """``queries.damage`` reads ``poison`` and ``toxic``; a Pokemon has neither (pending issue 21)."""
        for status, poison, toxic in ((None, False, False), ('psn', True, False), ('tox', False, True), ('par', False, False)):
            _, seen = _state({'user': {'status': status}})
            mine = views.own(_mine(seen)[0], views.Field(seen[0]['env']))
            self.assertEqual((mine.poison, mine.toxic), (poison, toxic), status)

    def test_the_item_in_force(self):
        """The item the engine would consult: none under Magic Room, with Klutz or Embargo, a berry under Unnerve."""
        lefties, berry = {'item': 'Leftovers', 'base_item': 'Leftovers'}, {'item': 'Sitrus Berry', 'base_item': 'Sitrus Berry'}
        for name, spec, unnerve_across, in_force in (
                ('Leftovers', {'user': lefties}, False, 'Leftovers'),
                ('Magic Room', {'user': lefties, 'field': {'pseudo': ['magicroom']}}, False, None),
                ('Klutz', {'user': dict(lefties, current_ability='Klutz')}, False, None),
                ('Embargo', {'user': dict(lefties, vstatus={'embargo': 2})}, False, None),
                ('a berry', {'user': berry}, False, 'Sitrus Berry'),
                ('a berry under its own Unnerve', {'user': dict(berry, current_ability='Unnerve')}, False, None),
                ('a berry under the other side\'s Unnerve', {'user': berry}, True, None),
                ('Leftovers under the other side\'s Unnerve', {'user': lefties}, True, 'Leftovers')):
            _, seen = _state(spec)
            field = views.Field(seen[0]['env'])
            across = views.Seen()
            across.ability = 'Unnerve' if unnerve_across else 'Natural Cure'
            mine = views.own(_mine(seen)[0], field, other=across)
            self.assertEqual(mine.item, in_force, name)
            self.assertEqual(mine.base_item, spec['user']['item'], name)

    def test_a_believed_view(self):
        """A Pokemon of the other side as the observation shows it: its stats from the estimate, its HP the estimated
        maximum times the fraction seen, no item while none is named, the weight as the observation gives it."""
        flow, seen = _state({'foe': {'hp': 0.53, 'status': 'par', 'stages': {'atk': 1, 'def': -1}}})
        _, shown = _mine(seen)
        field = views.Field(seen[0]['env'])
        belief = views.believed(shown, RAW, field)
        self.assertEqual(belief.stats, RAW)
        self.assertEqual((belief.maxHP, belief.HP), (RAW['hp'], RAW['hp'] * shown['hp_perc']))
        self.assertEqual((belief.base_item, belief.item), (None, None))
        self.assertEqual((belief.pid, belief.weight, belief.attr), (shown['belong'], shown['weight'], shown['type']))
        self.assertEqual((belief.Atk, belief.Def, belief.Satk, belief.Sdef, belief.Spe),
                         (int(200 * 1.5), int(150 * 2 / 3), 120, 170, int(130 * 0.5)))
        # the numbers the engine gives a Pokemon that really has these raw stats
        foe = flow.players[1].get_pivot()
        foe.stats.update(RAW)
        foe.calc_stat(flow.env, flow.players[0].get_pivot())
        self.assertEqual((belief.Atk, belief.Def, belief.Satk, belief.Sdef, belief.Spe), (foe.Atk, foe.Def, foe.Satk, foe.Sdef, foe.Spe))
        # the item and the ability the dictionary names are consulted (Beta writes its guesses there)
        guessed = views.believed(dict(shown, item='Choice Specs', ability='Levitate'), RAW, field)
        self.assertEqual((guessed.item, guessed.Satk, guessed.ability), ('Choice Specs', 180, 'Levitate'))
        # without an estimate no stat is asked
        bare = views.believed(shown, None, field)
        self.assertEqual((bare.stats, bare.Atk, bare.HP), (None, 0, 0))
        self.assertEqual(bare.attr, shown['type'])

    def test_the_field(self):
        _, seen = _state({'field': {'weather': 'sunnyday', 'terrain': 'Electric', 'pseudo': ['trickroom'], 'side': ['reflect']}})
        field = views.Field(seen[0]['env'])
        self.assertEqual((field.weather, field.terrain), ('sunnyday', 'Electric'))
        self.assertIs(field.pseudo_weather, seen[0]['env']['pseudo_weather'])
        self.assertIs(field.sides, seen[0]['env']['sidecond'])
        self.assertIs(field.slots, seen[0]['env']['slotcond'])
        mine, _ = _mine(seen)
        user = views.own(mine, field)
        self.assertIs(field.get_sidecond(user), seen[0]['env']['sidecond'][0])
        self.assertIs(field.get_slotcond(user), seen[0]['env']['slotcond'][0])
        theirs = views.Seen()
        theirs.pid = 1
        self.assertIs(field.get_sidecond(theirs), seen[0]['env']['sidecond'][1])
        self.assertEqual((seen[0]['env']['sidecond'][1]['reflect'], seen[0]['env']['sidecond'][0]['reflect']), (3, 0))

    def test_a_weight_of_zero_is_one(self):
        """A weight the observation hides is told as 1 in a view, and the estimate does not divide by zero.
        (Since R7 (#3) the Gmax forms carry their species' real weights in the pokedex; the projection keeps
        the view's fallback for a Pokemon whose weight is still hidden.)"""
        _, seen = _state({})
        field = views.Field(seen[0]['env'])
        mine, shown = _mine(seen)
        self.assertEqual(views.own(dict(mine, weight=0), field).weight, 1.0)
        gmax = views.believed(dict(shown, name='Venusaur-Gmax', weight=0, hp_perc=1.0), RAW, field)
        self.assertEqual(gmax.weight, 1.0)
        asked = queries.damage(views.own(mine, field), gmax, Moves['heavyslam'], field, False)
        self.assertEqual(asked.power, 120)            # the user (a Mamoswine, 297 kg) is the heavier by far


class AskTellsTheKindsOfDictionaryApart(unittest.TestCase):
    """``views.ask``: ``(user, target, field)`` for a move, from the dictionaries of an observation -- an own
    Pokemon (``'maxhp'``), a Pokemon of the other side given an estimate (``'raw'``, what Beta writes), and one as
    the observation shows it (Alpha passes its estimate, or none when no stat is asked)."""

    def test_own_against_the_foe_as_shown(self):
        flow, seen = _state()
        mine, shown = _mine(seen)
        raw = dict(flow.players[1].get_pivot().stats)
        user, target, field = views.ask(mine, shown, seen[0]['env'], raw)
        self.assertEqual((user.pid, target.pid), (0, 1))
        self.assertEqual((user.HP, user.maxHP), (mine['hp'], mine['maxhp']))
        self.assertEqual(target.stats, {stat: raw[stat] for stat in views.STATS})
        self.assertEqual(target.maxHP, raw['hp'])
        self.assertEqual((target.item, target.attr), (None, shown['type']))
        self.assertIs(field.sides, seen[0]['env']['sidecond'])

    def test_without_an_estimate_no_stat_is_asked(self):
        _, seen = _state()
        mine, shown = _mine(seen)
        user, target, _ = views.ask(mine, shown, seen[0]['env'])
        self.assertIsNone(target.stats)
        self.assertEqual((target.Atk, target.Def, target.HP), (0, 0, 0))
        self.assertEqual(target.attr, shown['type'])
        self.assertEqual(user.Atk, mine['atk'])

    def test_either_side_in_either_place(self):
        """Beta asks what the foe would do to its own: a Pokemon of the other side as the user, an own one as the
        target."""
        flow, seen = _state()
        mine, shown = _mine(seen)
        raw = dict(flow.players[1].get_pivot().stats)
        user, target, _ = views.ask(dict(shown, raw=raw), mine, seen[0]['env'])
        self.assertEqual((user.pid, user.stats, target.pid, target.stats), (1, raw, 0, None))
        self.assertEqual((target.Atk, target.item), (mine['atk'], mine['item']))
        # what the other seat sees of its own Pokemon is an own Pokemon whoever asks
        _, target, _ = views.ask(mine, seen[1]['my_team']['pkms'][0], seen[0]['env'], raw)
        self.assertEqual((target.pid, target.stats, target.item), (1, None, seen[1]['my_team']['pkms'][0]['item']))

    def test_the_item_of_an_own_pokemon_is_asked_with_the_other_side(self):
        """A berry is not in force under Unnerve -- of the Pokemon itself or of the one across the field."""
        berry = {'item': 'Sitrus Berry', 'base_item': 'Sitrus Berry'}
        shown_nerve = {'current_ability': 'Unnerve', 'ability_revealed': True}
        for name, spec, in_force in (
                ('under the other side\'s Unnerve, once it is shown', {'user': berry, 'foe': shown_nerve}, None),
                ('under an Unnerve across the field that is not shown yet', {'user': berry, 'foe': {'current_ability': 'Unnerve'}},
                 'Sitrus Berry'),
                ('under its own Unnerve', {'user': dict(berry, current_ability='Unnerve')}, None),
                ('under no Unnerve', {'user': berry}, 'Sitrus Berry')):
            _, seen = _state(spec)
            mine, shown = _mine(seen)
            user, _, _ = views.ask(mine, shown, seen[0]['env'])
            self.assertEqual(user.item, in_force, name)


class WhatADecisionKeepsOfTheAsks(unittest.TestCase):
    """``views.OfThisDecision``: asked of the same dictionaries again, ``ask`` answers with what it worked out before
    -- inside the block only, for the same dictionaries only, in the thread that keeps them only, and the
    dictionaries themselves are not kept."""

    @staticmethod
    def _asking():
        _, seen = _state()
        mine, shown = _mine(seen)
        return mine, shown, seen[0]['env']

    def test_the_same_dictionaries_get_what_was_worked_out_before(self):
        mine, shown, env = self._asking()
        fresh = views.ask(mine, shown, env) + views.ask(mine, shown, env)
        self.assertIsNot(fresh[0], fresh[3])              # outside a decision every ask builds anew
        self.assertEqual(_values(fresh[0]), _values(fresh[3]))
        with views.OfThisDecision():
            first = views.ask(mine, shown, env)
            again = views.ask(mine, shown, env)
            for was, is_ in zip(first, again):
                self.assertIs(is_, was)
            # with an estimate of the target's stats is another ask, kept apart
            with_raw = views.ask(mine, shown, env, RAW)
            self.assertIsNot(with_raw[1], first[1])
            self.assertEqual(with_raw[1].stats, RAW)
            self.assertIs(views.ask(mine, shown, env, RAW)[1], with_raw[1])
            # so is the other way round (Beta asks what the foe would do to its own, with the guess it wrote)
            back = views.ask(dict(shown, raw=RAW), mine, env)
            self.assertIsNot(back[0], first[1])
            self.assertEqual(back[0].stats, RAW)
            # other dictionaries with the same words are other Pokemon: built anew, and the same
            other = views.ask(dict(mine), dict(shown), dict(env))
            self.assertIsNot(other[0], first[0])
            self.assertEqual(_values(other[0]), _values(first[0]))
        after = views.ask(mine, shown, env)
        self.assertIsNot(after[0], first[0])              # nothing is kept past the block
        self.assertEqual(_values(after[0]), _values(first[0]))
        self.assertIsNone(getattr(views._thread, 'views', None))

    def test_an_estimate_given_by_a_function_is_worked_out_once(self):
        """Alpha passes a function that gives its estimate of the target's stats: it is called when the views are
        worked out, not when they are kept, and the view is the one the estimate itself gives."""
        mine, shown, env = self._asking()
        calls = []

        def estimate():
            calls.append(1)
            return RAW

        with views.OfThisDecision():
            first = views.ask(mine, shown, env, estimate)
            second = views.ask(mine, shown, env, estimate)
        self.assertEqual((len(calls), second[1] is first[1], first[1].stats), (1, True, RAW))
        self.assertEqual(_values(views.ask(mine, shown, env, RAW)[1]), _values(first[1]))

    def test_one_inside_another(self):
        mine, shown, env = self._asking()
        with views.OfThisDecision():
            outer = views.ask(mine, shown, env)
            with views.OfThisDecision():
                views.ask(dict(mine), dict(shown), dict(env))
            self.assertIs(views.ask(mine, shown, env)[0], outer[0])      # the inner one kept its own and gave the outer its back
        self.assertIsNone(getattr(views._thread, 'views', None))

    def test_nothing_is_kept_past_a_block_left_by_an_exception(self):
        """Beta's policy crashes on some states (pending issue 76): the block is left all the same."""
        mine, shown, env = self._asking()
        with self.assertRaises(RuntimeError):
            with views.OfThisDecision():
                views.ask(mine, shown, env)
                raise RuntimeError('as its policy does')
        self.assertIsNone(getattr(views._thread, 'views', None))
        self.assertIsNot(views.ask(mine, shown, env)[0], views.ask(mine, shown, env)[0])

    def test_the_dictionaries_are_not_kept(self):
        """After the decision nothing holds its observation: a later decision may be asked with dictionaries
        allocated where these were."""
        class Dictionary(dict):
            pass
        mine, shown, env = self._asking()
        env_of = Dictionary(env)
        with views.OfThisDecision():
            views.ask(mine, shown, env_of)
        guard = weakref.ref(env_of)
        del env_of
        gc.collect()
        self.assertIsNone(guard(), 'a dictionary the decision was asked with is still held')

    def test_a_thread_keeps_its_own(self):
        mine, shown, env = self._asking()
        answers, ready, go = {}, threading.Event(), threading.Event()

        def in_another_thread():
            ready.set()
            go.wait(5)
            answers['outside'] = views.ask(mine, shown, env)
            with views.OfThisDecision():
                answers['inside'] = views.ask(mine, shown, env)
                answers['again'] = views.ask(mine, shown, env)

        with views.OfThisDecision():
            kept = views.ask(mine, shown, env)
            worker = threading.Thread(target=in_another_thread)
            worker.start()
            ready.wait(5)
            go.set()
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertIs(views.ask(mine, shown, env)[0], kept[0])        # the other thread's asks took nothing of this one's
        self.assertIsNot(answers['outside'][0], kept[0])
        self.assertIsNot(answers['inside'][0], kept[0])
        self.assertIs(answers['again'][0], answers['inside'][0])


class AskingChangesNothing(unittest.TestCase):
    """Building views and asking the queries of them changes nothing -- not the battle, not the observation, not the
    views -- and draws no number."""

    def test_it_does(self):
        flow, seen = _state({'field': {'weather': 'RainDance', 'side': ['reflect']}, 'foe': {'hp': 0.6}})
        battle = copy.deepcopy([[pkm.__dict__ for pkm in player.pkms] for player in flow.players])
        names = ('weather', 'terrain', 'pseudo_weather', 'side_condition', 'slot_condition')
        the_field = copy.deepcopy({name: getattr(flow.env, name) for name in names})
        observation = copy.deepcopy(seen)
        state, rng = random.getstate(), flow.env.rng.getstate()
        asked = 0
        for pid in (0, 1):
            for mine in seen[pid]['my_team']['pkms']:
                for foe in seen[pid]['foe_team']['pkms']:
                    for raw in (None, RAW):
                        user, target, field = views.ask(mine, foe, seen[pid]['env'], raw)
                        before = copy.deepcopy([_values(user), _values(target)])
                        for move in THE_ASKED_MOVES:
                            if raw is not None or 'maxhp' in foe or 'raw' in foe:      # the target's stats were asked
                                queries.damage(user, target, Moves[move], field, False)
                                queries.accuracy(user, target, Moves[move], field, False)
                                asked += 2
                            queries.turned_away(user, target, Moves[move], field)
                            asked += 1
                        if user.stats is not None:
                            queries.stat_values(user, field, user.ability, user.item)
                        queries.quicker_of(user, target)
                        field.get_sidecond(target)
                        asked += 2
                        self.assertEqual([_values(user), _values(target)], before)
        self.assertGreater(asked, 1000)
        self.assertEqual([[pkm.__dict__ for pkm in player.pkms] for player in flow.players], battle)
        self.assertEqual({name: getattr(flow.env, name) for name in names}, the_field)
        self.assertEqual(seen, observation)
        self.assertEqual(random.getstate(), state)
        self.assertEqual(flow.env.rng.getstate(), rng)


class TheIconKeys(unittest.TestCase):
    """The keys the small icons are filed under (``icon_key``, pending issue 99): the dots,
    apostrophes, colons and percent signs of the display names gone and the accents ASCII-folded.
    The dex key stays ``pkm_to_key``'s: the legacy AI reads the dex through it."""

    def test_the_names_the_files_are_spelled_for(self):
        for name, key in [('Mr. Mime', 'mrmime'), ('Mr. Mime-Galar', 'mrmimegalar'), ('Mime Jr.', 'mimejr'),
                          ('MissingNo.', 'missingno'), ('Type: Null', 'typenull'), ('Zygarde-10%', 'zygarde10'),
                          ("Oricorio-Pa'u", 'oricoriopau'), ('Flab\u00e9b\u00e9', 'flabebe'),
                          ('Farfetch\u2019d', 'farfetchd'), ('Gastrodon-East', 'gastrodoneast')]:
            self.assertEqual(icon_key(name), key, name)

    def test_the_dex_key_is_untouched(self):
        self.assertEqual(pkm_to_key('Mr. Mime'), 'mr.mime')
        self.assertEqual(pkm_to_key('Gastrodon-East'), 'gastrodoneast')


if __name__ == '__main__':
    unittest.main()
