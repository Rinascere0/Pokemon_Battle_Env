"""What a seat sees of the battle (``engine/observe.py``): asked of the engine in one place (stage 3b of the
architecture refactor).  It is the truth as the engine keeps it, cut to what a game shows of the other side.

Run from the repository root::

    python -m unittest tests.test_engine_observe -v

Since the close-out of stage 3 ``Game.get_state`` answers ``engine.project.project``: this answer with what the
information contract tells otherwise rewritten (``docs/INFORMATION_CONTRACT.md``; pinned by
``tests/test_engine_project.py``, rule by rule and over whole battles).  ``observe`` stays as it was: it is what
the projection is made of and what it is compared with.  So what this module holds of "what a seat sees" is asked
of ``observe`` here (``_seen``), and of the call sites only where it says so.

What it holds:

* The way it was and the way it is agree.  Before stage 3b ``Game.get_state`` (``main/game.py``) held the whole
  of it.  The way it was written is kept at the end of this file, verbatim.  At every stop of the twelve
  battles of ``tests/test_engine_turn.py``, for both seats, and in situations made by hand, the old way and
  ``observe`` answer the same dictionary: the same keys in the same order, the same values, and the same lists
  and dictionaries of the engine where there always were ones.  The shell of a copy's ``get_state`` answers the
  projection, as a battle's does.  The way it was is kept verbatim but at two places: the stats and the weight,
  where pending issue 16 was fixed, and the other side's place on the field and the copies, where pending issue
  71 was fixed.
* The stats and the weight of its own Pokemon that a seat sees are what they are when the state is asked (the fix
  of pending issue 16): worked out by ``engine.queries.stats`` then, kept nowhere.  What a Pokemon keeps of them is
  as old as the last time the engine worked them out for it -- on the bench, the day it left the field.  The weight
  of a Pokemon of the other side is worked out the same way.
* The other side's place on the field, and copies (the fix of pending issue 71): of a Pokemon of the other side
  ``is_pivot`` names the one that side has on the field -- it used to be worked out with the seat's own place.  The
  stages and the volatile statuses of every Pokemon and the conditions of the field are copies: what a caller does
  to them does not reach the battle, where they used to be the engine's own.
* What a seat sees, in examples: its own side whole, the other side as a game shows it (never its item, a move
  only once it used PP, an ability only once it was shown), the field, the round, who lost.
* The keys of the answer are pinned.  A field added to what a seat sees fails the test until the list is changed
  on purpose.  The truth gives whole what a game does not show -- the other side's volatile statuses and the count
  of its status: what was left of pending issue 71, told otherwise by the projection since the close-out.
* Asking changes nothing.
* ``engine/observe.py`` imports the queries of the engine only, tells, draws or writes nothing; ``Game.get_state``
  and the shell of a copy ask ``engine.project.project`` and make nothing of the observation themselves.
"""
import ast
import io
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import observe, queries                                           # noqa: E402
from engine import mon                                                           # noqa: E402
from tests.battle_steps import requests                                          # noqa: E402
from tests.fixtures import quiet                                              # noqa: E402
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


def _seen(game, pid):
    """The truth of ``observe`` of the battle ``game`` holds: what this module pins.  (``Game.get_state`` answers
    ``engine.project.project``: this answer with what the information contract tells otherwise rewritten.)"""
    return observe.observe(game, pid)


def _asked(flow):
    """Ask everything of the battle as it stands: the call sites and the truth."""
    for pid in (0, 1):
        flow.game.get_state(pid)
        _seen(flow.game, pid)
    copy = flow.clone()
    for pid in (0, 1):
        copy.game.get_state(pid)
        _seen(copy.game, pid)


class TheWayItWasAndTheWayItIs(unittest.TestCase):
    """``observe`` answers what ``Game.get_state`` answered before the close-out, when the observation was
    made in the game itself (the way it was is at the end of this file, its stats and weights as the fix of pending
    issue 16 has them, the other side's place on the field and the copies as the fix of pending issue 71 has them:
    everywhere else verbatim)."""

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
                    was, is_ = _was_get_state(flow.game, pid), _seen(flow.game, pid)
                    self.assertEqual(_shape(was), _shape(is_), (stops, pid))
                    self.assertEqual(was, is_, (stops, pid))
                    compared += 1
                if stops % 3 == 0:
                    copy = flow.clone()
                    for pid in (0, 1):
                        self.assertEqual(_was_get_state(copy.game, pid), _seen(copy.game, pid), (stops, pid))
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
                was, is_ = _was_get_state(flow.game, pid), _seen(flow.game, pid)
                self.assertEqual(_shape(was), _shape(is_), name)
                self.assertEqual(was, is_, name)
            flow.env.loser = flow.players[1].name
            for pid in (0, 1):
                self.assertEqual(_was_get_state(flow.game, pid), _seen(flow.game, pid), name)
                self.assertEqual(flow.game.get_state(pid)['loser'], flow.players[1].name)   # the projection's too

    def test_the_types_and_the_masks_are_the_engine_s_own_and_the_rest_are_copies(self):
        """The types of a Pokemon and the masks are the engine's own, as they always were.  The stages and the
        volatile statuses of a Pokemon and the conditions of the field are copies, equal to what the engine keeps
        and not it (pending issue 71: they were the engine's own)."""
        flow = query_tests._arranged({'field': {'side': ['reflect'], 'pseudo': ['trickroom']}})
        flow.env.slot_condition[1]['Wish'] = {'turn': 2, 'val': 10}
        for pid in (0, 1):
            player, foe = flow.players[pid], flow.players[1 - pid]
            seen, was = _seen(flow.game, pid), _was_get_state(flow.game, pid)
            for team, before, side in (('my_team', was['my_team'], player), ('foe_team', was['foe_team'], foe)):
                for info, old, pkm in zip(seen[team]['pkms'], before['pkms'], side.pkms):
                    self.assertIs(info['type'], pkm.attr)
                    self.assertIs(old['type'], info['type'])
                    for key in ('stat_lv', 'vstatus'):
                        self.assertEqual(info[key], getattr(pkm, key))
                        self.assertIsNot(info[key], getattr(pkm, key))
                        self.assertEqual(old[key], info[key])
                        self.assertIsNot(old[key], info[key])
            for key, kept in (('slotcond', 'slot_condition'), ('sidecond', 'side_condition'), ('pseudo_weather', 'pseudo_weather')):
                self.assertEqual(seen['env'][key], getattr(flow.env, kept))
                self.assertIsNot(seen['env'][key], getattr(flow.env, kept))
                self.assertEqual(was['env'][key], seen['env'][key])
                self.assertIsNot(was['env'][key], seen['env'][key])
            self.assertIsNot(seen['env']['slotcond'][1]['Wish'], flow.env.slot_condition[1]['Wish'])
            self.assertEqual(seen['env']['slotcond'][1]['Wish'], {'turn': 2, 'val': 10})
            for key, kept in (('move', 'move_mask'), ('z', 'z_mask')):
                self.assertIs(seen['my_team']['masks'][key], getattr(player.get_pivot(), kept))
                self.assertIs(was['my_team']['masks'][key], seen['my_team']['masks'][key])
            self.assertIs(seen['my_team']['masks']['switch'], player.get_pivot().can_switch)
        # the answer is a new dictionary every time: what a seat does to it is not what the next one sees
        self.assertIsNot(_seen(flow.game, 0), _seen(flow.game, 0))


class WhatASeatSees(unittest.TestCase):
    """In examples."""

    @staticmethod
    def _in(spec=None):
        flow = query_tests._arranged(spec or {})
        return flow, flow.players[0].get_pivot(), flow.players[1].get_pivot()

    def test_its_own_side_whole_and_the_other_as_a_game_shows_it(self):
        flow, me, foe = self._in()
        mine = _seen(flow.game, 0)
        own = mine['my_team']['pkms'][0]
        self.assertEqual((own['name'], own['item'], own['ability'], own['hp'], own['maxhp'], own['is_pivot']),
                         (me.name, me.base_item, me.current_ability, me.HP, me.maxHP, True))
        self.assertEqual(own['hp_perc'], me.HP / me.maxHP)
        now = queries.stats(me, flow.env)
        self.assertEqual((own['atk'], own['def'], own['spa'], own['spd'], own['spe'], own['weight']),
                         (now.atk, now.def_, now.satk, now.sdef, now.spe, now.weight))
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
        seen = _seen(flow.game, 0)['foe_team']['pkms'][0]
        self.assertEqual((seen['ability'], seen['hp_perc']), (foe.ability, round(foe.HP / foe.maxHP, 2)))
        self.assertEqual(seen['moves'][1], {'name': foe.moves[1], 'pp': foe.pp[1], 'maxpp': foe.maxpp[1]})
        self.assertEqual(seen['moves'][0], {'name': 'unrevealed'})
        self.assertEqual(seen['item'], 'unrevealed')
        self.assertEqual(_was_get_state(flow.game, 0), _seen(flow.game, 0))

    def test_the_field_and_the_round(self):
        flow = query_tests._arranged({'field': {'weather': 'sunnyday', 'terrain': 'Electric', 'pseudo': ['trickroom']}})
        env = flow.env
        env.weather_turn, env.terrain_turn = 4, 3
        env.side_condition[0]['reflect'] = 3
        env.side_condition[1]['lightscreen'] = 5
        env.slot_condition[1]['heal'] = 2
        flow.game.Round = 7
        for pid in (0, 1):
            seen = _seen(flow.game, pid)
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
            seen = _seen(env.game, pid)
            self.assertEqual((seen['my_team']['pivot'], seen['foe_team']['pivot']), (-1, -1))
            self.assertEqual([info['is_pivot'] for info in seen['my_team']['pkms']], [False] * 6)
            self.assertEqual(_was_get_state(env.game, pid), seen)

    def test_who_lost(self):
        flow = query_tests._arranged({})
        self.assertIsNone(flow.game.get_state(0)['loser'])
        flow.env.loser = flow.players[1].name
        self.assertEqual(flow.game.get_state(0)['loser'], flow.players[1].name)
        self.assertEqual(flow.game.get_state(1)['loser'], flow.players[1].name)

    def test_the_places_on_the_field_of_each_side(self):
        """Pending issue 71, fixed: of a Pokemon of the other side ``is_pivot`` names the one that side has on the
        field.  It used to be worked out with the seat's own place, so as soon as the two sides had changed their
        Pokemon a different number of times it named a Pokemon that was sitting on the bench (or nobody)."""
        flow = query_tests._arranged({})
        flow.players[1].pivot = 3
        for pid in (0, 1):
            seen = _seen(flow.game, pid)
            mine, theirs = flow.players[pid].pivot, flow.players[1 - pid].pivot
            self.assertEqual((seen['my_team']['pivot'], seen['foe_team']['pivot']), (mine, theirs))
            self.assertEqual([info['is_pivot'] for info in seen['my_team']['pkms']], [place == mine for place in range(6)])
            self.assertEqual([info['is_pivot'] for info in seen['foe_team']['pkms']], [place == theirs for place in range(6)])
            self.assertEqual(_was_get_state(flow.game, pid), seen)
        seen = _seen(flow.game, 0)['foe_team']['pkms']
        self.assertEqual(([info['is_pivot'] for info in seen].index(True), seen[3]['id'], seen[3]['belong']), (3, 3, 1))
        flow.players[0].pivot = 3                              # the same place on both sides: as it always came out
        for pid in (0, 1):
            self.assertEqual(_was_get_state(flow.game, pid), _seen(flow.game, pid))

    def test_the_item_it_holds_not_the_one_in_force(self):
        """Of its own Pokemon a seat sees the item it holds (``base_item``), as it always was -- not the one the
        rules consult at that moment (``item``, what the last ``calc_stat`` left), which is none in Magic Room, with
        Klutz or Embargo, and for a berry under Unnerve."""
        flow, me, foe = self._in()
        self.assertEqual((me.item, me.base_item), ('Leftovers', 'Leftovers'))
        flow.env.pseudo_weather['magicroom'] = 1
        me.calc_stat(flow.env, foe)
        self.assertIsNone(me.item)                              # out of force: that is what the engine keeps
        self.assertEqual(flow.game.get_state(0)['my_team']['pkms'][0]['item'], me.base_item)   # told whole
        self.assertEqual(_was_get_state(flow.game, 0), _seen(flow.game, 0))
        situations = (({'user': {'current_ability': 'Klutz'}}, 0, 'Leftovers'),
                      ({'user': {'vstatus': {'embargo': 1}}}, 0, 'Leftovers'),
                      ({'foe': {'item': 'Sitrus Berry', 'base_item': 'Sitrus Berry', 'current_ability': 'Unnerve'}}, 1,
                       'Sitrus Berry'))
        for spec, seat, item in situations:
            flow = query_tests._arranged(spec)
            player = flow.players[seat]
            self.assertIsNone(player.get_pivot().item), spec       # the item is out of force there: the situation meant
            for pid in (0, 1):
                seen = _seen(flow.game, pid)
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
            seen = _seen(flow.game, 0)
            self.assertIs(seen['my_team']['masks']['switch'], me.can_switch)
            self.assertEqual(_was_get_state(flow.game, 0), seen)


class TheStatsAreWhatThePokemonHasNow(unittest.TestCase):
    """Pending issue 16, fixed.  Of its own Pokemon a seat sees the stats and the weight the Pokemon has when the
    state is asked: ``engine.queries.stats`` works them out then, with the stages, the status, the ability, the item
    and the field as they are, and nothing is kept.  Not what the Pokemon's last ``calc_stat`` left on it: the
    engine works a Pokemon's stats out when it comes in, when a move is resolved and at the end of a turn; when the
    Pokemon leaves the field its stages are cleared and nothing is worked out again, so on the bench it kept the
    values it had there.  The weight of a Pokemon of the other side is worked out the same way."""

    KEPT = ('Atk', 'Def', 'Satk', 'Sdef', 'Spe', 'weight')
    SEEN = ('atk', 'def', 'spa', 'spd', 'spe', 'weight')

    def _kept(self, pkm):
        return tuple(getattr(pkm, name) for name in self.KEPT)

    def _seen(self, info):
        return tuple(info[name] for name in self.SEEN)

    def test_one_that_left_the_field_with_its_stages(self):
        """Raised on the field, then sent out: ``engine.mon.reset`` clears its stages and what it keeps is still the
        raised values; the state gives the others, and keeps nothing."""
        flow = query_tests._arranged({'user': {'stages': {'atk': 2, 'spe': -1}}})
        player = flow.players[0]
        me = player.get_pivot()
        self.assertEqual((me.Atk, me.Spe), (2 * me.stats['atk'], int(me.stats['spe'] * 2 / 3)))
        mon.reset(flow.log, me, flow.env, list(flow.players))    # what engine.mon.switch does to the one that leaves
        player.pivot = 1                                          # another of the seat is on the field now
        self.assertEqual({stat: stage for stat, stage in me.stat_lv.items() if stage}, {})
        kept = self._kept(me)
        self.assertEqual(kept, (2 * me.stats['atk'], me.Def, me.Satk, me.Sdef, int(me.stats['spe'] * 2 / 3), me.weight))
        seen = _seen(flow.game, 0)['my_team']['pkms']
        self.assertEqual((seen[0]['is_pivot'], seen[1]['is_pivot']), (False, True))
        self.assertEqual(self._seen(seen[0]), (me.stats['atk'], me.Def, me.Satk, me.Sdef, me.stats['spe'], me.weight))
        self.assertEqual(kept[0] / seen[0]['atk'], 2)             # what it kept is twice what it has
        self.assertEqual(self._kept(me), kept)                    # asking kept nothing
        self.assertEqual(_was_get_state(flow.game, 0), _seen(flow.game, 0))

    def test_the_one_on_the_field_after_a_move_against_an_unaware_pokemon(self):
        """``Utils.calc_dmg`` works the attacker's stats out without their boosts when the target is Unaware, and
        leaves that on the Pokemon: until the next turn begins, the state used to show them without the boosts."""
        flow = query_tests._arranged({'user': {'stages': {'atk': 2}}, 'foe': {'current_ability': 'Unaware'}})
        me, foe = flow.players[0].get_pivot(), flow.players[1].get_pivot()
        self.assertEqual(me.Atk, 2 * me.stats['atk'])
        me.calc_stat(flow.env, foe, raw=True)                    # as engine/utils.py calc_dmg does for the attacker
        self.assertEqual(me.Atk, me.stats['atk'])                 # what the move left: without the boost ...
        seen = _seen(flow.game, 0)['my_team']['pkms'][0]
        self.assertEqual((seen['atk'], seen['stat_lv']['atk']), (2 * me.stats['atk'], 2))
        self.assertEqual(me.Atk, me.stats['atk'])                 # ... and the state kept nothing

    def test_the_bench_under_another_weather_and_with_a_status(self):
        """The stats of the bench are those of the day the team was made: a Pokemon on it whose ability doubles its
        speed in the rain was shown at its plain speed with the rain up; one with Guts, burned on the field before it
        left, at the attack it had without the burn."""
        flow = query_tests._arranged({})
        player = flow.players[0]
        swimmer, burned = player.pkms[1], player.pkms[2]
        swimmer.current_ability = 'Swift Swim'
        burned.current_ability = 'Guts'
        burned.status = 'brn'
        self.assertEqual((swimmer.Spe, burned.Atk), (swimmer.stats['spe'], burned.stats['atk']))
        flow.env.weather = 'RainDance'
        seen = _seen(flow.game, 0)['my_team']['pkms']
        self.assertEqual((seen[1]['spe'], seen[2]['atk']), (2 * swimmer.stats['spe'], int(1.5 * burned.stats['atk'])))
        self.assertEqual((seen[1]['atk'], seen[2]['spe']), (swimmer.stats['atk'], burned.stats['spe']))
        self.assertEqual((swimmer.Spe, burned.Atk), (swimmer.stats['spe'], burned.stats['atk']))
        self.assertEqual(_was_get_state(flow.game, 0), _seen(flow.game, 0))

    def test_an_ability_a_mold_breaker_would_see_through_is_in_force_for_its_own_seat(self):
        """Marvel Scale raises the defense of a Pokemon that has a status, and the damaging move of a Mold Breaker
        user is computed without that ability.  For its own seat the Pokemon has it: the state gives the defense with
        it, on the bench and on the field."""
        flow = query_tests._arranged({})
        player = flow.players[0]
        on_bench, on_field = player.pkms[2], player.get_pivot()
        for pkm, status in ((on_bench, 'brn'), (on_field, 'psn')):
            pkm.current_ability = 'Marvel Scale'
            pkm.status = status
        self.assertEqual((on_bench.Def, on_field.Def), (on_bench.stats['def'], on_field.stats['def']))   # what they keep
        seen = _seen(flow.game, 0)['my_team']['pkms']
        for place, pkm in ((2, on_bench), (player.pivot, on_field)):
            self.assertEqual(seen[place]['def'], int(1.5 * pkm.stats['def']), place)
            self.assertEqual(self._seen(seen[place]), self._now(pkm, flow.env), place)
        self.assertEqual(_was_get_state(flow.game, 0), _seen(flow.game, 0))

    def test_the_weight_of_a_pokemon_of_the_other_side(self):
        """A Ditto that transformed and then left the field is itself again as to what it weighs (``engine.mon.switch``
        puts its own weight back) while what it keeps is the weight of the Pokemon it had become; and it is asked
        with the ability in force, as the engine asks it (Heavy Metal, Light Metal)."""
        flow = query_tests._arranged({})
        foe = flow.players[1].get_pivot()
        foe.weight = 52.0                                          # left by its last calc_stat, as another Pokemon
        seen = _seen(flow.game, 0)['foe_team']['pkms'][0]
        self.assertEqual(seen['weight'], foe.base_weight)
        foe.current_ability = 'Heavy Metal'
        seen = _seen(flow.game, 0)['foe_team']['pkms'][0]
        self.assertEqual(seen['weight'], 2 * foe.base_weight)
        self.assertEqual((seen['ability'], foe.weight), ('unrevealed', 52.0))
        self.assertEqual(_was_get_state(flow.game, 0), _seen(flow.game, 0))

    @quiet
    def test_at_every_stop_of_battles_of_many_mechanics(self):
        """The twelve battles of ``tests/test_engine_turn.py``, played on: at every stop and for both seats, what
        the state gives of every Pokemon of the seat is what the engine works out for it at that moment, and asking
        keeps nothing.  In these battles nothing is out of date at the stops, so the fix changes nothing here: what
        the state gives is also what the Pokemon keeps, as it was."""
        stops = 0
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            env = flow_tests._battle(sheet_a, sheet_b)
            flow = env.flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            for _ in range(90):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                for pid in (0, 1):
                    player = flow.players[pid]
                    kept = [self._kept(pkm) for pkm in player.pkms]
                    seen = _seen(flow.game, pid)['my_team']['pkms']
                    for place, pkm in enumerate(player.pkms):
                        self.assertEqual(self._seen(seen[place]), self._now(pkm, flow.env), (stops, pid, place))
                        self.assertEqual(self._seen(seen[place]), kept[place], (stops, pid, place))
                    self.assertEqual([self._kept(pkm) for pkm in player.pkms], kept, (stops, pid))
        self.assertGreaterEqual(stops, 600)

    @quiet
    def test_in_battles_played_at_random(self):
        """Battles of preset teams played by random players through the training environment, seeds 5000 up: at
        every decision point and for both seats, what the state gives is what the engine works out at that moment,
        and asking keeps nothing.  And the difference the fix makes is there to be seen: at hundreds of these points
        what a Pokemon keeps is not what it has -- on the bench (it left the field with its stages up or down, the
        weather turned since) and on the field (a move against an Unaware Pokemon leaves the attacker without its
        boosts)."""
        from ai.neural import BattleEnv, builtin_action, builtin_in_turn
        from ai.players import RandomPlayer
        random.seed(16)
        presets = (1, 2, 3, 5, 7, 11, 13, 17, 19, 20, 23, 31, 39, 49)
        stops, on_field, on_bench = 0, 0, 0
        for k in range(40):
            battle = BattleEnv([RandomPlayer(), RandomPlayer()])
            battle.reset((presets[(3 * k) % 14], presets[(5 * k + 4) % 14]), 5000 + k)
            for _ in requests(battle):
                stops += 1
                for pid in (0, 1):
                    player = battle.players[pid]
                    kept = [self._kept(pkm) for pkm in player.pkms]
                    seen = _seen(battle.game, pid)['my_team']['pkms']
                    for place, pkm in enumerate(player.pkms):
                        self.assertEqual(self._seen(seen[place]), self._now(pkm, battle.game.env), (k, stops, pid, place))
                        if self._seen(seen[place]) != kept[place]:
                            if place == player.pivot:
                                on_field += 1
                            else:
                                on_bench += 1
                    self.assertEqual([self._kept(pkm) for pkm in player.pkms], kept, (k, stops, pid))
                battle.step({pid: builtin_action(battle, battle.players[pid]) for pid in battle.to_act},
                            in_turn=builtin_in_turn)
        # R8 (the end of the turn as one stream, with a coin for a speed tie) plays these forty battles out
        # another way: 1,972 stops, where it were 2,077.  The floor is what the sample needs, not a number
        # of these battles: 1,900 keeps it short of any seed.  And R8 asks the stats of both pivots at the
        # head of every end of a turn (the speed order compares Speeds): what a Pokemon keeps is now fresh
        # at far more of the points, and the on-field leftovers are 3 of these battles where they were 64
        # (the Unaware case of the docstring is what remains: it leaves the attacker without its boosts
        # right after the move, and the next end of a turn is the next time anyone asks again).
        self.assertGreaterEqual(stops, 1900)
        self.assertGreaterEqual(on_bench, 400)
        self.assertGreater(on_field, 0)

    @staticmethod
    def _now(pkm, env):
        """What the engine works out for the Pokemon now, in the order of the state's keys."""
        now = queries.stats(pkm, env)
        return (now.atk, now.def_, now.satk, now.sdef, now.spe, now.weight)


class WhatTheStateHoldsIsTheSeatS(unittest.TestCase):
    """Pending issue 71, fixed.  The stages and the volatile statuses of every Pokemon and the conditions of the
    field used to be the engine's own dictionaries: a caller that changed what it was handed changed the battle.
    They are copies now: the same values, and nothing of the engine's."""

    def _apart(self, copied, kept, where):
        """``copied`` is a copy of ``kept``: it says the same and, at every depth, is another object wherever
        ``kept`` has a dictionary or a list (a number is nobody's to change)."""
        if isinstance(kept, dict):
            self.assertIsInstance(copied, dict, where)
            self.assertIsNot(copied, kept, where)
            self.assertEqual(tuple(copied), tuple(kept), where)
            for key in kept:
                self._apart(copied[key], kept[key], where)
        elif isinstance(kept, list):
            self.assertIsInstance(copied, list, where)
            self.assertIsNot(copied, kept, where)
            self.assertEqual(len(copied), len(kept), where)
            for one, other in zip(copied, kept):
                self._apart(one, other, where)
        else:
            self.assertEqual(copied, kept, where)

    def _copies(self, flow, pid, where):
        """Check the five copies of the state of the seat ``pid``; says how many containers were looked at."""
        seen, count = _seen(flow.game, pid), 0
        for team, side in (('my_team', flow.players[pid]), ('foe_team', flow.players[1 - pid])):
            for info, pkm in zip(seen[team]['pkms'], side.pkms):
                for key in ('stat_lv', 'vstatus'):
                    self._apart(info[key], getattr(pkm, key), (where, team, key))
                    count += 1
        for key, kept in (('slotcond', 'slot_condition'), ('sidecond', 'side_condition'), ('pseudo_weather', 'pseudo_weather')):
            self._apart(seen['env'][key], getattr(flow.env, kept), (where, key))
            count += 1
        return count

    def test_what_a_caller_changes_does_not_reach_the_battle(self):
        flow = query_tests._arranged({'field': {'side': ['reflect'], 'pseudo': ['trickroom']}})
        flow.env.slot_condition[1]['Wish'] = {'turn': 2, 'val': 10}    # the one nested dictionary the field keeps
        flow.env.slot_condition[0]['heal'] = 1
        flow.env.side_condition[1]['lightscreen'] = 5
        me, foe = flow.players[0].get_pivot(), flow.players[1].get_pivot()
        me.stat_lv['atk'], foe.vstatus['confusion'] = 2, 3
        before = flow_tests._picture(flow)
        seen = _seen(flow.game, 0)
        mine, theirs = seen['my_team']['pkms'], seen['foe_team']['pkms']
        mine[0]['stat_lv']['atk'] = -1                                  # what a caller might do to what it was handed
        mine[1]['vstatus']['confusion'] = 4
        theirs[0]['stat_lv']['atk'] = 6
        theirs[0]['vstatus']['confusion'] = 0
        seen['env']['slotcond'][0]['heal'] = 3
        seen['env']['slotcond'][1]['Wish']['val'] = 999
        seen['env']['sidecond'][0]['reflect'] = 0
        seen['env']['pseudo_weather']['trickroom'] = 7
        del seen['env']['sidecond'][1]['lightscreen']
        after = flow_tests._picture(flow)
        self.assertEqual(after, before, flow_tests._apart(before, after))
        self.assertEqual((me.stat_lv['atk'], foe.vstatus['confusion'], flow.env.slot_condition[1]['Wish']),
                         (2, 3, {'turn': 2, 'val': 10}))
        again = _seen(flow.game, 0)
        self.assertEqual((again['my_team']['pkms'][0]['stat_lv']['atk'], again['my_team']['pkms'][1]['vstatus']['confusion'],
                          again['foe_team']['pkms'][0]['stat_lv']['atk'], again['foe_team']['pkms'][0]['vstatus']['confusion']),
                         (2, 0, 0, 3))
        self.assertEqual((again['env']['slotcond'][0]['heal'], again['env']['sidecond'][1]['lightscreen'],
                          again['env']['pseudo_weather']['trickroom']), (1, 5, 1))
        self._copies(flow, 0, 'after the changes')
        self.assertEqual(_was_get_state(flow.game, 0), again)

    @quiet
    def test_at_every_stop_every_container_of_the_copies_is_a_new_one(self):
        """The twelve battles of ``tests/test_engine_turn.py``, played on: at every stop and for both seats, every
        dictionary of the copies says what the engine keeps and is another object -- the ``Wish`` of a slot too when
        one is there --; and nothing else of the engine's is handed out where a copy is."""
        stops, containers = 0, 0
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
                    containers += self._copies(flow, pid, (stops, pid))
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(stops, 600)
        self.assertGreaterEqual(containers, 7000)                # 31 containers at every seat asked


class WhatASeatSeesIsPinned(unittest.TestCase):
    """The keys of the answer, in their orders.  What it still gives that a game does not show: the other side's
    volatile statuses and the count of its status (what is left of pending issue 71).  That is to be changed on its
    own; a field added here fails this test until the lists above are changed on purpose."""

    @quiet
    def test_the_keys_of_the_answer(self):
        flow = query_tests._arranged({'sheets': (flow_tests.SCIZOR, flow_tests.Z_USER)})
        for pid in (0, 1):
            foe = flow.players[1 - pid].get_pivot()
            foe.pp[0] -= 1
            foe.ability_revealed = True
            seen = _seen(flow.game, pid)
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
    """The shape of the code: the observation imports the queries of the engine and nothing else, tells no log,
    draws nothing, writes nothing; and the game and the shell of a copy make nothing of it themselves."""

    @staticmethod
    def _tree(path):
        return ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())

    def test_it_imports_the_queries_only_and_tells_draws_or_writes_nothing(self):
        tree = self._tree('engine/observe.py')
        # the one import, at the top of the module: the queries of the engine, pure functions (stage 2h), for the
        # stats and the weight a Pokemon has now
        imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual([(type(node).__name__, getattr(node, 'module', None), [alias.name for alias in node.names])
                          for node in imports], [('ImportFrom', 'engine', ['queries'])])
        self.assertTrue(all(node in tree.body for node in imports))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ('emit', 'print', 'random', 'copy', 'deepcopy'), node.lineno)
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ('rng', 'outlet', 'default_rng', 'default_outlet', 'keeps_events'), node.lineno)
        own = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        self.assertEqual(own, {'own_mon', 'foe_mon', 'field_of', 'observe', '_copies'})
        builtins_ = {'enumerate', 'zip', 'bool', 'round', 'dict', 'type'}       # dict: the copies (pending issue 71)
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
                        # the calls on something given: where the Pokemon on the field of a seat is read, what a
                        # Pokemon is now (asked of the engine's queries), and the entries of one side's conditions
                        # (the copy of them, pending issue 71)
                        self.assertIn((ast.unparse(node.func.value), node.func.attr),
                                      {('player', 'get_pivot'), ('queries', 'stats'), ('queries', 'weight_of'),
                                       ('queries', 'ability_in_force'), ('side', 'items')}, (fn.name, node.lineno))

    def test_the_game_and_the_shell_of_a_copy_make_nothing_of_it(self):
        """``Game.get_state`` and ``_Shell.get_state`` ask ``project`` and do nothing else: neither names what is
        kept from a seat, which is written once, in ``engine/observe.py`` and ``engine/project.py``."""
        game = open(os.path.join(ROOT, 'session/game.py'), encoding='utf-8').read()
        method = game[game.index('    def get_state(self, pid):\n'):]
        method = method[:method.index('\n\n', 1)].rstrip()
        self.assertTrue(method.endswith('        return project(self, pid)'), method)
        turn = open(os.path.join(ROOT, 'engine/turn.py'), encoding='utf-8').read()
        shell = turn[turn.index('    def get_state(self, pid):\n'):]
        shell = shell[:shell.index('\n\n', 1)].rstrip()
        self.assertTrue(shell.endswith('        return project(self, pid)'), shell)
        battle = open(os.path.join(ROOT, 'engine/battle.py'), encoding='utf-8').read()
        asked = battle[battle.index('    def observe(self, seat):\n'):]
        asked = asked[:asked.index('\n\n', 1)].rstrip()
        self.assertTrue(asked.endswith('        return project(self.game, seat)'), asked)   # the third call site
        self.assertNotIn('import', shell)
        self.assertNotIn("'unrevealed'", game)
        self.assertNotIn("'unrevealed'", turn)
        said = [node for node in ast.walk(self._tree('engine/observe.py'))
                if isinstance(node, ast.Constant) and node.value == 'unrevealed']
        self.assertEqual(len(said), 1, 'written once, as the constant')


# ---- the way it was: made by a script from 7587ed3:main/game.py; do not edit --------------------
# Changed at two places.  By the fix of pending issue 16: the stats and the weight of the seat's own Pokemon and the
# weight of the other side's are as the fix has them (what the Pokemon is now, asked of the engine's queries) where
# the way it was read what the Pokemon's last ``calc_stat`` had left on it (``pkm.Atk`` ... ``pkm.weight``).  By the
# fix of pending issue 71: ``is_pivot`` of a Pokemon of the other side is worked out with the other side's place on the
# field where the way it was took the seat's own (``player.pivot == pkm_id`` in the second loop); and the stages and
# the volatile statuses of a Pokemon and the three conditions of the field are copies where the way it was handed out
# the engine's own dictionaries.  Everywhere else it is verbatim, and it is kept for the comparisons above.

def _copies(conditions):
    """As ``engine/observe.py`` makes the copies of the conditions of a side: a dictionary of a side holds counts, and
    ``Wish`` a dictionary of its own."""
    return [{key: dict(value) if type(value) is dict else value for key, value in side.items()} for side in conditions]

def _was_get_state(self, pid):
    """``Game.get_state`` of ``main/game.py`` at 7587ed3, verbatim but for the two places named above: it made the observation here.  Nothing of this is the engine's; it is kept for the comparisons above."""
    player = self.players[pid]
    foe = self.players[1 - pid]
    state = {}
    my_team = {}
    pkms = []
    for pkm_id, pkm in enumerate(player.pkms):
        now = queries.stats(pkm, self.env)
        pkm_info = {'name': pkm.name,
                    'id': pkm_id,
                    'lv': pkm.lv,
                    'type': pkm.attr,
                    'gender': pkm.gender,
                    'nature': pkm.nature,
                    'item': pkm.base_item,
                    'ability': pkm.current_ability,
                    'weight': now.weight,
                    'hp': pkm.HP,
                    'maxhp': pkm.maxHP,
                    'hp_perc': pkm.HP / pkm.maxHP,
                    'atk': now.atk,
                    'def': now.def_,
                    'spa': now.satk,
                    'spd': now.sdef,
                    'spe': now.spe,
                    'status': pkm.status,
                    'status_turn': pkm.status_turn,
                    'stat_lv': dict(pkm.stat_lv),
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
        pkm_info['vstatus'] = dict(pkm.vstatus)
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
                    'stat_lv': dict(pkm.stat_lv),
                    'weight': queries.weight_of(pkm, queries.ability_in_force(pkm)),
                    'alive': pkm.alive,
                    'belong': 1 - pid,
                    'is_pivot': foe.pivot == pkm_id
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

        pkm_info['vstatus'] = dict(pkm.vstatus)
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
           'slotcond': _copies(self.env.slot_condition),
           'sidecond': _copies(self.env.side_condition),
           'pseudo_weather': dict(self.env.pseudo_weather)}

    state['round'] = self.Round
    state['my_team'] = my_team
    state['foe_team'] = foe_team
    state['env'] = env
    state['loser'] = self.log.loser

    return state

# ---- the end of the way it was ------------------------------------------------------------
