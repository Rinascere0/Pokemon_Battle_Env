"""What a seat is told of the other side is what the announcements, the visible effects and the public history
determine: the projection of the information contract (``engine/project.py``) and the ledger it counts from.

Run from the repository root::

    python -m unittest tests.test_engine_project -v

Three things are held here.  The ledger (``Told``): what each announcement tells, of whom and in which round, and
that it is told exactly what the log takes.  The projection rule by rule, on battles arranged by hand: of the other
side only what is public is told, and the seat's own side whole.  And over whole battles: the answer has the shape
of ``observe``'s, differs from it only where the contract says, and asking it changes nothing.  The marks the engine
makes of an announced ability are the announcement's (contract 5.6), ability by ability.  What does not reach a seat
at all is ``tests/test_information_boundary.py``.
"""
import fnmatch
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                                    # noqa: E402
from engine import observe, project                                                             # noqa: E402
from engine.events import EventMon, EventSeat, emit                                             # noqa: E402
from engine.project import LEFT, SCREENS, STONE, TERRAINS, WEATHERS, Told                        # noqa: E402
from engine.turn import TURN                                                                     # noqa: E402

from engine.ids import ActionType, logType, vstatus_turn
from engine.rules.items import MEGA_STONES as mega_stones

from engine.env import Env                                                                         # noqa: E402
import session.game as main_game # noqa: E402
from tests.test_engine_observe import _shape                                                     # noqa: E402
import tests.test_engine_queries as query_tests                                                  # noqa: E402
import tests.test_engine_report as report_tests                                                  # noqa: E402
import tests.test_engine_turn as flow_tests                                                      # noqa: E402
from tests.fixtures import quiet                                                                 # noqa: E402

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
BITER = flow_tests._sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Bite', 'Splash', 'Growl', 'Rest'])
FODDER = flow_tests._sheet('Magikarp', 'Leftovers', 'Swift Swim', WAIT)
TACKLER = flow_tests._sheet('Magikarp', 'Leftovers', 'Swift Swim', ['Tackle', 'Splash', 'Growl', 'Rest'])
KARP = flow_tests._sheet('Magikarp', 'Leftovers', 'Swift Swim', WAIT, times=1)
ZOROARK = flow_tests._sheet('Zoroark', 'Leftovers', 'Illusion', ['Tackle', 'Splash', 'Growl', 'Dark Pulse'], times=1)

# What ``project`` may write otherwise than ``observe``, by the path of the value in the answer (contract, section 5).
DECLARED = ('.foe_team.pkms[].item', '.foe_team.pkms[].vstatus.*', '.foe_team.pkms[].status_turn',
            '.foe_team.pkms[].weight', '.foe_team.pkms[].type', '.foe_team.pkms[].gender',
            '.foe_team.pkms[].moves[].pp', '.env.weather.remain', '.env.terrain.remain',
            '.env.sidecond[].reflect', '.env.sidecond[].lightscreen', '.env.sidecond[].auroraveil',
            '.env.slotcond[].Wish')


def _record(who):
    """A Pokemon as an event tells of it, from ``(seat, place)``; a seat, from its number."""
    if who is None:
        return None
    if isinstance(who, int):
        return EventSeat(who, 'One')
    return EventMon(EventSeat(who[0], 'One'), who[1], 'Mon')


def _told(*events, **rounds):
    """A ledger told of ``events`` (``(actor, event[, target[, val]])``: a Pokemon is ``(seat, place)``, a seat its
    number), with ``before`` rounds counted down before them and ``after`` after them."""
    told = Told()
    for _ in range(rounds.get('before', 0)):
        told.over()
    for event in events:
        actor, name, target, val = (tuple(event) + (None, 0))[:4]
        told.note(_record(actor), name, _record(target), val)
    for _ in range(rounds.get('after', 0)):
        told.over()
    return told


def _kept(log):
    """Every event a log of the training environment keeps."""
    return [event for turn in log.turns for event in turn] + list(log.turn)


def _public_abilities(log):
    """``(seat, place, ability)`` the log was told a Pokemon has: by an event of the ability kind, or by a change
    of ability that names the one it has from now."""
    out = set()
    for actor, event, target, val, type_ in _kept(log):
        if actor is not None and getattr(actor, 'pkm_id', None) is not None:
            if type_ == logType.ability:
                out.add((actor.player.pid, actor.pkm_id, event.lower()))      # some are told in lower case (Intimidate)
            elif event == 'change_ability':
                out.add((actor.player.pid, actor.pkm_id, val if val is None else val.lower()))   # None: suppressed
    return out


def _differ(truth, told, path, out):
    """The paths of every value where ``told`` is not what ``truth`` is."""
    if type(truth) is not type(told) and not (isinstance(truth, (int, float)) and isinstance(told, (int, float))):
        out.append(path)
    elif isinstance(truth, dict):
        for key in truth:
            _differ(truth[key], told[key], '%s.%s' % (path, key), out)
    elif isinstance(truth, list):
        for a, b in zip(truth, told):
            _differ(a, b, path + '[]', out)
    elif truth != told:
        out.append(path)


def _play(build, ask, plan, limit=90):
    """Play the battle ``build()`` makes with ``plan`` (a generator of the engine's own rng: ``Steady``), asking
    ``ask(flow)`` at every stop, to its end or ``limit`` stops."""
    env = build()
    flow = env.flow
    flow.env.rng = flow_tests.Steady()
    asked = 0
    for _ in range(limit):
        if flow.pending is None:
            if flow.done:
                break
            flow.next_round()
        asked += 1
        ask(flow)
        try:
            flow_tests._submit(flow, plan)
        except (RuntimeError, StopIteration):          # the plan has no move left that the seat may choose
            break
    return asked


def _over_the_battery(ask):
    """``ask(flow)`` at every stop of the twelve battles of ``tests/test_engine_turn.py``."""
    stops = 0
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
            ask(flow)
            flow_tests._submit(flow, plan)
    return stops


class TheLedger(unittest.TestCase):
    """``Told``: what each announcement tells, of whom and in which round."""

    def test_the_rounds_are_counted_as_the_field_counts_them_down(self):
        told = Told()
        self.assertEqual((told.rounds, told.told_of), (0, 0))
        told.note(None, 'RainDance', None, 0)
        for number in (2, 3, 4):                        # the round event is the log's header, not the clock
            told.note(None, 'round', None, number)
            told.over()
        told.note(None, 'Sandstorm', None, 0)
        self.assertEqual((told.rounds, told.weather, told.told_of), (3, 3, 5))     # the weather told of last

    def test_the_weather_the_terrain_and_the_screens(self):
        told = _told((None, 'RainDance'), (None, 'electricterrain'), (1, 'reflect'), (1, 'lightscreen'), (1, 'spikes'),
                     before=2)
        self.assertEqual((told.weather, told.terrain), (2, 2))
        self.assertEqual(told.sides, {(1, 'reflect'): 2, (1, 'lightscreen'): 2})     # layers are not told: they are counted
        nothing = _told((None, '=RainDance'), (None, '-trickroom'))   # a weather that goes on, a pseudo-weather that ends
        self.assertEqual((nothing.weather, nothing.terrain, nothing.sides), (None, None, {}))
        told.note(_record(1), '-reflect', None, 0)
        told.note(None, '-RainDance', None, 0)
        self.assertEqual((told.weather, told.sides), (None, {(1, 'lightscreen'): 2}))
        told = _told((None, 'hail'), (None, 'psychicterrain'), (0, 'auroraveil'), after=1)
        told.note(None, '-hail', None, 0)
        told.note(None, '-psychicterrain', None, 0)
        told.note(_record(0), '-auroraveil', None, 0)
        self.assertEqual((told.weather, told.terrain, told.sides), (None, None, {}))

    def test_what_names_an_item_and_what_says_it_is_gone(self):
        def items(*events, **rounds):
            return _told(*events, **rounds).items
        self.assertEqual(items(((1, 0), 'leftovers')), {(1, 0): (True, 'Leftovers')})
        for event, name in (('shellbell', 'Shell Bell'), ('toxicorb', 'Toxic Orb'), ('flameorb', 'Flame Orb'),
                            ('+blacksludge', 'Black Sludge'), ('-blacksludge', 'Black Sludge'), ('balloon', 'Air Balloon')):
            self.assertEqual(items(((1, 0), event)), {(1, 0): (True, name)}, event)
        self.assertEqual(items(((1, 0), 'balloon'), ((1, 0), '-balloon')), {(1, 0): (False, 'Air Balloon')})
        self.assertEqual(items(((1, 0), 'use_item', None, 'Sitrus Berry')), {(1, 0): (False, 'Sitrus Berry')})
        self.assertEqual(items(((1, 0), 'obtain', None, 'Choice Scarf')), {(1, 0): (True, 'Choice Scarf')})
        self.assertEqual(items(((1, 0), 'mega', None, 'Gyarados-Mega')), {(1, 0): (True, 'Gyaradosite')})
        self.assertEqual(items(((1, 0), 'mega', None, 'Charizard-Mega-X')), {(1, 0): (True, 'Charizardite X')})
        self.assertEqual(items(((1, 0), 'mega', None, 'Not a form')), {})
        # of another Pokemon: the one the event names as its target
        self.assertEqual(items(((0, 0), 'rockyhelmet', (1, 2))), {(1, 2): (True, 'Rocky Helmet')})
        self.assertEqual(items(((0, 0), 'knockoff', (1, 2), 'Leftovers')), {(1, 2): (False, 'Leftovers')})
        self.assertEqual(items(((0, 0), 'trick', (1, 2)), ((0, 0), 'obtain', None, 'Leftovers')),
                         {(1, 2): (False, None), (0, 0): (True, 'Leftovers')})
        self.assertEqual(items(((0, 0), 'trick', (1, 2)), ((1, 2), 'obtain', None, 'Choice Scarf')),
                         {(1, 2): (True, 'Choice Scarf')})          # it got the other one: told after
        # an event that makes no text announces nothing, though it carries the item's name
        for event in ('use item', 'fling'):
            self.assertEqual(items(((0, 0), event, (1, 2), 'Leftovers')), {}, event)
        # Frisk tells what it saw of the one it frisked; Incinerate tells what burned (pending issue 139)
        self.assertEqual(items(((0, 0), '+frisk', (1, 2), 'Leftovers')), {(1, 2): (True, 'Leftovers')})
        self.assertEqual(items(((1, 2), 'burnitem', None, 'Sitrus Berry')), {(1, 2): (False, 'Sitrus Berry')})

    def test_a_flinch_from_its_announcement_and_a_counted_status_from_its(self):
        told = _told((1, 'flinch'), (1, '++taunt'), (1, 'confusion'), (1, 'laserfocus'), before=1)
        self.assertEqual((told.flinched, told.counts), ({}, {}))     # the hit that wrote the flinch told nothing
        told.note(_record((1, 0)), 'taunt', None, 0)
        told.note(_record((1, 0)), '+flinch', None, 0)
        self.assertEqual((told.flinched, told.counts), ({(1, 0): 1}, {(1, 0, 'taunt'): 1}))
        # Taunt landing AFTER the target already attempted its turn (+flinch/use) gets the 4-turn slower-Taunt duration
        told.note(_record((1, 0)), 'taunt', None, 0)
        self.assertEqual(told.counts[(1, 0, 'taunt')], 2)
        told.note(_record((1, 0)), '-vstatus', None, 'taunt')
        self.assertEqual(told.counts, {})
        told.note(_record((1, 0)), 'disable', None, 0)
        told.note(_record((1, 0)), '-disable', None, 0)
        self.assertEqual(told.counts, {})

    def test_an_event_of_the_ability_kind_is_only_counted(self):
        told = _told((1, 'leftovers'), type=logType.ability)
        self.assertEqual((told.items, told.told_of), ({}, 1))

    def test_the_round_of_an_announcement_is_the_one_it_was_told_in(self):
        told = _told(((1, 0), 'taunt'), (None, 'RainDance'), before=4)
        told.over()
        self.assertEqual((told.counts, told.weather, told.rounds), ({(1, 0, 'taunt'): 4}, 4, 5))

    @quiet
    def test_the_ledger_is_told_exactly_what_the_log_takes(self):
        """At every stop of twelve battles: one line in the ledger for every event the log keeps; after the loss of
        a battle -- the log takes nothing then -- the ledger is told nothing either."""
        stops = _over_the_battery(lambda flow: self.assertEqual(
            flow.log.announced.told_of, len(_kept(flow.log)), flow.pending))
        env = report_tests._played()                       # to the end: the loss is the last event taken
        told = env.log.announced.told_of
        emit(env.log, actor=env.players[0].get_pivot(), event='heal', players=env.players)
        self.assertGreaterEqual(told, 30)
        self.assertEqual((env.log.announced.told_of, len(_kept(env.log))), (told, told))
        self.assertGreaterEqual(stops, 500)

    @quiet
    def test_the_two_logs_keep_one_a_log_that_keeps_nothing_keeps_none(self):
        game = main_game.Game(mode='test', ai_level='random')   # nothing plays it: no session is started for it
        first = game.log.announced
        self.assertIsInstance(first, Told)
        game.log.reset(game.players)                           # a new battle: a new ledger
        self.assertIsInstance(game.log.announced, Told)
        self.assertIsNot(game.log.announced, first)
        flow = flow_tests._battle(TACKLER, FODDER).flow
        self.assertIsInstance(flow.log.announced, Told)
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        self.assertEqual(flow.log.announced.told_of, len(_kept(flow.log)))
        self.assertFalse(hasattr(report_tests.NullLog(), 'announced'))
        self.assertFalse(hasattr(report_tests.Recording(), 'announced'))   # a log told of events is told of them by emit only

    @quiet
    def test_a_copy_holds_a_copy(self):
        flow = flow_tests._battle(TACKLER, FODDER).flow
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        other = flow.clone()
        mine, its = flow.log.announced, other.log.announced
        self.assertIsNot(its, mine)
        self.assertEqual(vars(its), vars(mine))
        self.assertEqual(its, mine)                        # told the same: the same ledger
        for name in ('sides', 'counts', 'flinched', 'items'):
            self.assertIsNot(getattr(its, name), getattr(mine, name))
        emit(other.log, actor=other.players[1].get_pivot(), event='leftovers', players=other.players)
        self.assertNotEqual(its, mine)                     # told otherwise since
        self.assertEqual((mine.items, its.items), ({}, {(1, 0): (True, 'Leftovers')}))
        self.assertEqual(observe.observe(flow.game, 0)['foe_team']['pkms'][0]['item'], 'unrevealed')
        self.assertEqual(project.project(other.game, 0)['foe_team']['pkms'][0]['item'], 'Leftovers')


class WhatTheLedgerReads(unittest.TestCase):
    """The tables the ledger and the projection count from are the engine's."""

    def test_the_names_the_engine_announces(self):
        self.assertEqual(WEATHERS, {move['weather'] for move in Moves.values() if move.get('weather')}
                         | {'desolateland', 'primordialsea', 'deltastream'})
        self.assertEqual(WEATHERS, {'RainDance', 'sunnyday', 'Sandstorm', 'hail',
                                    'desolateland', 'primordialsea', 'deltastream'})
        self.assertEqual(TERRAINS, {move['terrain'] for move in Moves.values() if move.get('terrain')})
        self.assertEqual(TERRAINS, {'electricterrain', 'grassyterrain', 'mistyterrain', 'psychicterrain'})
        for side in Env().side_condition:
            self.assertTrue(set(SCREENS) <= set(side))          # conditions of a side, as the engine names them
        self.assertEqual(SCREENS, ('reflect', 'lightscreen', 'auroraveil'))

    def test_the_statuses_that_are_counted_and_how_long_they_last(self):
        self.assertEqual(LEFT, {'taunt': 3, 'encore': 3, 'disable': 5, 'embargo': 5, 'healblock': 5,
                                'magnetrise': 5, 'telekinesis': 3, 'yawn': 2})
        for status in LEFT:
            self.assertIn(status, vstatus_turn)                # the engine counts it down every round ...
        for status in ('laserfocus', 'bide', 'charge'):
            self.assertNotIn(status, LEFT)                     # ... short move-internal volatiles stay flags under MAPPING=1
        self.assertNotIn('confusion', LEFT)                    # drawn at random

    def test_a_mega_form_names_its_stone(self):
        self.assertEqual(STONE, dict((species + '-Mega' + ('-' + stone[-1] if stone.endswith((' X', ' Y')) else ''), stone)
                                     for stone, species in mega_stones.items()))
        self.assertEqual((STONE['Gyarados-Mega'], STONE['Charizard-Mega-X'], STONE['Mewtwo-Mega-Y']),
                         ('Gyaradosite', 'Charizardite X', 'Mewtwonite Y'))


class WhatASeatIsTold(unittest.TestCase):
    """In examples arranged by hand: of the other side only what is public, and the seat's own side whole."""

    @staticmethod
    def _in(spec=None):
        flow = query_tests._arranged(spec or {})
        return flow, flow.players[0].get_pivot(), flow.players[1].get_pivot()

    @staticmethod
    def _foe(flow, key, pid=0):
        return project.project(flow.game, pid)['foe_team']['pkms'][0][key]

    @quiet
    def test_the_turns_left_of_a_sleep_are_not_told_and_the_rest_of_a_status_is(self):
        flow, me, foe = self._in({'user': {'status': 'slp', 'status_turn': 1}, 'foe': {'status': 'slp', 'status_turn': 2}})
        self.assertEqual(observe.observe(flow.game, 0)['foe_team']['pkms'][0]['status_turn'], 2)   # the truth says two
        self.assertEqual((self._foe(flow, 'status'), self._foe(flow, 'status_turn')), ('slp', 0))
        own = project.project(flow.game, 1)['my_team']['pkms'][0]      # its own sleep was drawn in the dark too (136)
        self.assertEqual((own['status'], own['status_turn']), ('slp', 0))
        for status, turns in (('tox', 4), ('brn', 1), ('par', 1), ('frz', 1)):
            flow = query_tests._arranged({'foe': {'status': status, 'status_turn': turns}})
            self.assertEqual((self._foe(flow, 'status'), self._foe(flow, 'status_turn')), (status, turns), status)

    @quiet
    def test_what_is_drawn_or_never_counted_down_is_a_flag_and_the_own_side_s_drawn_ones_too(self):
        hidden = {'confusion': 3, 'partiallytrapped': 4, 'substitute': 61.5, 'leechseed': 1, 'curse': 10000,
                  'magnetrise': 5, 'embargo': 3}
        flow, me, foe = self._in({'foe': {'vstatus': dict(hidden)}, 'user': {'vstatus': {'confusion': 3, 'substitute': 5.5}}})
        truth = observe.observe(flow.game, 0)['foe_team']['pkms'][0]['vstatus']
        for name, value in hidden.items():
            self.assertEqual(truth[name], value, name)                       # the truth gives the counts
            self.assertEqual(self._foe(flow, 'vstatus')[name], 1, name)       # the seat gets a flag
        self.assertEqual(self._foe(flow, 'vstatus')['taunt'], 0)
        own = project.project(flow.game, 1)['my_team']['pkms'][0]['vstatus']  # its own drawn counts are flags too (136)
        self.assertEqual((own['confusion'], own['substitute'], own['embargo']), (1, 1, 3))
        other = project.project(flow.game, 0)['my_team']['pkms'][0]['vstatus']
        self.assertEqual((other['confusion'], other['substitute']), (1, 1))
        self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['vstatus']['confusion'], 1)

    def test_a_flinch_from_its_announcement_on(self):
        flow = query_tests._arranged({'foe': {'vstatus': {'flinch': 1}}})
        self.assertEqual(observe.observe(flow.game, 0)['foe_team']['pkms'][0]['vstatus']['flinch'], 1)   # written at the hit
        self.assertEqual(self._foe(flow, 'vstatus')['flinch'], 0)                       # not told before it is announced
        flow.log.announced = _told(((1, 0), '+flinch'))
        self.assertEqual(self._foe(flow, 'vstatus')['flinch'], 1)
        flow.log.announced = _told(((1, 0), '+flinch'), after=1)                       # last round's flinch is over
        self.assertEqual(self._foe(flow, 'vstatus')['flinch'], 0)

    @quiet
    def test_what_is_counted_is_what_the_announcement_leaves(self):
        flow = query_tests._arranged({'foe': {'vstatus': {'taunt': 2, 'disable': 4, 'healblock': 5}}})

        def told():
            seen = self._foe(flow, 'vstatus')
            return [seen[name] for name in ('taunt', 'disable', 'healblock')]

        self.assertEqual(told(), [1, 1, 1])                       # nothing was announced: flags
        flow.log.announced = _told(((1, 0), 'taunt'), ((1, 0), 'disable'), ((1, 0), 'healblock'))
        self.assertEqual(told(), [2, 4, 5])                       # announced this round: the duration, at most the truth
        for since, truth, expected in ((0, 3, 3), (0, 2, 2), (1, 2, 2), (1, 3, 2), (2, 1, 1), (2, 2, 1), (3, 1, 0),
                                       (5, 3, 0)):
            flow = query_tests._arranged({'foe': {'vstatus': {'taunt': truth}}})
            flow.log.announced = _told(((1, 0), 'taunt'), after=since)
            self.assertEqual((observe.observe(flow.game, 0)['foe_team']['pkms'][0]['vstatus']['taunt'],
                              self._foe(flow, 'vstatus')['taunt']), (truth, expected), (since, truth))
        flow = query_tests._arranged({'foe': {'vstatus': {'taunt': 2}}})
        flow.log.announced = _told(((1, 0), 'taunt'), ((1, 0), '-vstatus', None, 'taunt'))
        self.assertEqual(self._foe(flow, 'vstatus')['taunt'], 1)     # over, and on again unannounced: a flag

    @quiet
    def test_in_a_battle_taunt_is_counted_as_the_engine_counts_it(self):
        crobat = flow_tests._sheet('Crobat', 'Leftovers', 'Inner Focus', ['Tackle', 'Taunt', 'Roost', 'Brave Bird'])
        flow = flow_tests._battle(crobat, FODDER).flow
        flow.env.rng = flow_tests.Steady()
        plan = flow_tests.Plan({0: ['Taunt', 'Roost', 'Roost', 'Roost'], 1: ['Tackle', 'Tackle', 'Tackle', 'Tackle']})
        flow_tests._reach(flow, plan, TURN, 1)                      # round 1 was played: the Taunt of round 1 is on
        for left in (2, 1, 0):
            foe = flow.players[1].get_pivot()
            self.assertEqual((foe.vstatus['taunt'], self._foe(flow, 'vstatus')['taunt']), (left, left), flow.game.Round)
            flow_tests._reach(flow, plan, TURN, 1)

    @quiet
    def test_what_a_replacement_announces_at_the_end_of_a_round_is_of_the_next(self):
        """A Pokemon that comes in for one that fainted at the end of a round is after that round's count-down: the
        weather its ability sets is told with all its rounds at the next turn, as the engine has it."""
        toxic = flow_tests._sheet('Crobat', 'Leftovers', 'Inner Focus', ['Toxic', 'Roost', 'Growl', 'Tailwind'],
                                  evs='252 HP')
        karp = flow_tests._sheet('Magikarp', 'Choice Band', 'Swift Swim', WAIT, times=1)
        drizzler = flow_tests._sheet('Pelipper', 'Leftovers', 'Drizzle', ['Splash', 'Protect', 'Roost', 'Toxic'], times=1)
        flow = flow_tests._battle(toxic, '\n\n'.join([karp, drizzler] + [KARP] * 4)).flow
        flow.env.rng = flow_tests.Steady()
        plan = flow_tests.Plan({0: ['Toxic'] + ['Growl'] * 30, 1: ['Splash'] * 30})
        flow_tests._reach(flow, plan, 'switch')            # the Magikarp fainted at the end of a round, poisoned
        self.assertEqual((flow.game.Round, flow.log.announced.rounds, flow.log.announced.weather), (6, 6, None))
        flow_tests._reach(flow, plan, 'turn')              # the Pelipper came in: its Drizzle is told since
        self.assertEqual((flow.log.announced.weather, flow.game.Round), (6, 7))   # after the count-down of round 6: of round 7
        for left, played in ((5, 7), (4, 8), (3, 9)):
            self.assertEqual(flow.env.weather_turn, left, flow.game.Round)
            self.assertEqual(project.project(flow.game, 0)['env']['weather'], {'name': 'RainDance', 'remain': left})
            self.assertEqual(flow.game.Round, played)
            flow_tests._reach(flow, plan, 'turn', 1)

    @quiet
    def test_what_the_engine_keeps_after_the_announcement_is_over_is_not_told(self):
        """A Pokemon that fainted now clears its volatile statuses immediately (pending issue 137 fixed in R3),
        so both the engine truth and what the seat is told become 0 on faint."""
        crobat = flow_tests._sheet('Crobat', 'Leftovers', 'Inner Focus', ['Tackle', 'Taunt', 'Roost', 'Brave Bird'])
        flow = flow_tests._battle(crobat, FODDER).flow
        flow.env.rng = flow_tests.Steady()
        plan = flow_tests.Plan({0: ['Taunt', 'Brave Bird', 'Roost', 'Roost', 'Roost'], 1: ['Tackle'] * 5})
        flow_tests._reach(flow, plan, 'turn', 2)           # taunted in round 1, fainted in round 2
        fallen = flow.players[1].pkms[0]
        self.assertFalse(fallen.alive)
        seen = lambda: project.project(flow.game, 0)['foe_team']['pkms'][0]['vstatus']['taunt']   # noqa: E731
        self.assertEqual((fallen.vstatus['taunt'], seen()), (0, 0))
        flow_tests._reach(flow, plan, 'turn', 1)
        self.assertEqual((fallen.vstatus['taunt'], seen()), (0, 0))

    @quiet
    def test_the_weight_is_the_dex_s_unless_the_ability_was_announced(self):
        for species, ability, dex, by_ability in (('Scizor', 'Light Metal', 118.0, 59.0), ('Aron', 'Heavy Metal', 60.0, 120.0)):
            sheet = flow_tests._sheet(species, 'Leftovers', ability, WAIT)
            flow = query_tests._arranged({'sheets': (query_tests.USER, sheet)})
            foe = flow.players[1].get_pivot()
            self.assertEqual(foe.base_weight, dex)
            self.assertEqual(observe.observe(flow.game, 0)['foe_team']['pkms'][0]['weight'], by_ability)   # used to tell it
            self.assertEqual(self._foe(flow, 'weight'), dex)
            foe.ability_revealed = True
            self.assertEqual(self._foe(flow, 'weight'), by_ability)
            self.assertEqual(project.project(flow.game, 1)['my_team']['pkms'][0]['weight'], by_ability)   # its own
        flow = query_tests._arranged({'foe': {'current_ability': 'Intimidate', 'ability': 'Intimidate', 'ability_revealed': True}})
        self.assertEqual(self._foe(flow, 'weight'), flow.players[1].get_pivot().base_weight)   # announced, and no weight ability

    def test_the_item_in_three_states(self):
        flow = query_tests._arranged({'foe': {'item': 'Choice Band', 'base_item': 'Choice Band'}})
        self.assertEqual((observe.observe(flow.game, 0)['foe_team']['pkms'][0]['item'], self._foe(flow, 'item')),
                         ('unrevealed', 'unrevealed'))                # unknown: not "none"
        for events, expected in (((((1, 0), 'leftovers'),), 'Leftovers'),
                                 ((((1, 0), 'obtain', None, 'Choice Scarf'),), 'Choice Scarf'),
                                 ((((1, 0), 'mega', None, 'Scizor-Mega'),), 'Scizorite'),
                                 ((((1, 0), 'use_item', None, 'Choice Band'),), None),
                                 ((((0, 0), 'knockoff', (1, 0), 'Choice Band'),), None),
                                 ((((1, 0), 'balloon'), ((1, 0), '-balloon')), None),
                                 ((((0, 0), 'trick', (1, 0)),), None),
                                 ((((0, 0), '+frisk', (1, 0), 'Choice Band'),), 'Choice Band'),
                                 ((((1, 0), 'burnitem', None, 'Choice Band'),), None)):
            flow.log.announced = _told(*events)
            self.assertEqual(self._foe(flow, 'item'), expected, events)
        flow.log.announced = _told(((0, 0), 'rockyhelmet', (1, 2)))
        self.assertEqual(self._foe(flow, 'item'), 'unrevealed')       # another Pokemon's
        self.assertEqual(project.project(flow.game, 0)['foe_team']['pkms'][2]['item'], 'Rocky Helmet')
        self.assertEqual(project.project(flow.game, 1)['my_team']['pkms'][0]['item'], 'Choice Band')   # its own

    @quiet
    def test_under_an_illusion_it_is_what_it_shows_itself(self):
        flow = flow_tests._battle(TACKLER, '\n\n'.join([ZOROARK] + [KARP] * 5)).flow
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        zoroark, shown_as = flow.players[1].get_pivot(), flow.players[1].pkms[5]
        self.assertEqual((zoroark.name, zoroark.base_name), ('Magikarp', 'Zoroark'))   # it shows itself as the last that lives
        truth = observe.observe(flow.game, 0)['foe_team']['pkms'][0]
        self.assertEqual((truth['name'], truth['type'], truth['weight']), ('Magikarp', ['Dark'], 81.1))
        seen = project.project(flow.game, 0)['foe_team']['pkms'][0]
        self.assertEqual((seen['name'], seen['type'], seen['weight'], seen['gender']), ('Magikarp', ['Water'], 10.0, shown_as.gender))
        own = project.project(flow.game, 1)['my_team']['pkms'][0]
        self.assertEqual((own['name'], own['type'], own['weight']), ('Magikarp', ['Dark'], 81.1))   # its own, whole

    def test_the_pp_of_a_move_is_never_below_zero(self):
        flow = query_tests._arranged({})
        foe = flow.players[1].get_pivot()
        foe.pp[0] = -3
        self.assertEqual(observe.observe(flow.game, 0)['foe_team']['pkms'][0]['moves'][0]['pp'], -3)
        self.assertEqual(project.project(flow.game, 0)['foe_team']['pkms'][0]['moves'][0],
                         {'name': foe.moves[0], 'pp': 0, 'maxpp': foe.maxpp[0]})
        self.assertEqual(project.project(flow.game, 1)['my_team']['pkms'][0]['moves'][0]['pp'], -3)   # its own

    def test_the_field(self):
        flow = query_tests._arranged({'field': {'weather': 'RainDance', 'terrain': 'grassyterrain', 'side': ['reflect']}})
        env = flow.env
        env.weather_turn, env.terrain_turn = 8, 8                      # with what makes it last eight
        env.side_condition[1]['reflect'] = 8
        self.assertEqual(observe.observe(flow.game, 0)['env']['weather'], {'name': 'RainDance', 'remain': 8})

        def env_of(pid=0):
            return project.project(flow.game, pid)['env']

        self.assertEqual((env_of()['weather']['remain'], env_of()['terrain']['remain'], env_of()['sidecond'][1]['reflect']),
                         (5, 5, 5))                                    # nothing was announced: at most five
        flow.log.announced = _told((None, 'RainDance'), (None, 'grassyterrain'), (1, 'reflect'))
        self.assertEqual((env_of()['weather']['remain'], env_of()['terrain']['remain'], env_of()['sidecond'][1]['reflect']),
                         (5, 5, 5))                                    # announced this round: not the eighth round
        for since, left, expected in ((1, 7, 4), (2, 6, 3), (3, 5, 2), (4, 4, 1), (5, 3, 3)):
            env.weather_turn = left
            flow.log.announced = _told((None, 'RainDance'), after=since)
            self.assertEqual((observe.observe(flow.game, 0)['env']['weather']['remain'], env_of()['weather']['remain']),
                             (left, expected), (since, left))         # after five rounds the weather outlasted five: told
        for since, left in ((0, 5), (1, 4), (2, 3), (3, 2), (4, 1)):    # without it the truth is told all along
            env.weather_turn = left
            flow.log.announced = _told((None, 'RainDance'), after=since)
            self.assertEqual(env_of()['weather']['remain'], left)
        env.terrain_turn = 8
        flow.log.announced = _told((None, 'grassyterrain'), after=2)
        self.assertEqual(env_of()['terrain']['remain'], 3)
        env.side_condition[1]['reflect'] = 8
        flow.log.announced = _told((1, 'reflect'), after=2)
        self.assertEqual(env_of()['sidecond'][1]['reflect'], 3)
        # the seat's own screens are its own to know (the items of its Pokemon are told whole): told as they are
        env.side_condition[0]['reflect'], env.side_condition[1]['lightscreen'] = 8, 6
        flow.log.announced = _told((1, 'reflect'), (0, 'reflect'), (0, 'lightscreen'), (1, 'lightscreen'), after=2)
        self.assertEqual((env_of(0)['sidecond'][0]['reflect'], env_of(0)['sidecond'][1]['reflect'],
                          env_of(0)['sidecond'][1]['lightscreen']), (8, 3, 3))
        self.assertEqual((env_of(1)['sidecond'][0]['reflect'], env_of(1)['sidecond'][0]['lightscreen'],
                          env_of(1)['sidecond'][1]['reflect'], env_of(1)['sidecond'][1]['lightscreen']), (3, 0, 8, 6))
        flow.log.announced = Told()                     # nothing announced: at most five, and of the other side only
        self.assertEqual((env_of(0)['sidecond'][0]['reflect'], env_of(0)['sidecond'][1]['reflect']), (8, 5))
        self.assertEqual((env_of(1)['sidecond'][0]['reflect'], env_of(1)['sidecond'][1]['reflect']), (5, 8))
        env.side_condition[0]['reflect'], env.side_condition[1]['lightscreen'] = 0, 0
        # what is public anyway is as it is; what the other side's Wish will heal is not told, the seat's own is
        env.side_condition[1]['tailwind'], env.side_condition[1]['spikes'] = 3, 2
        env.pseudo_weather['trickroom'] = 4
        env.slot_condition[1]['Wish'], env.slot_condition[0]['Wish'] = {'turn': 2, 'val': 150.5}, {'turn': 1, 'val': 70.0}
        flow.log.announced = Told()
        self.assertEqual(observe.observe(flow.game, 0)['env']['slotcond'][1]['Wish'], {'turn': 2, 'val': 150.5})
        truth, seen = observe.observe(flow.game, 0), project.project(flow.game, 0)   # the shape of the answer is
        truth['env']['slotcond'][1]['Wish'] = {'turn': 2}                              # the truth's, but for the one key
        self.assertEqual(_shape(seen), _shape(truth))                                  # the contract takes out
        whole = ({'turn': 1, 'val': 70.0}, {'turn': 2, 'val': 150.5})                  # each seat's own Wish
        for pid in (0, 1):
            self.assertEqual((env_of(pid)['sidecond'][1]['tailwind'], env_of(pid)['sidecond'][1]['spikes']), (3, 2))
            self.assertEqual(env_of(pid)['pseudo_weather']['trickroom'], 4)
            self.assertEqual(env_of(pid)['slotcond'][1 - pid]['Wish'], {'turn': 2 - pid})   # the other side's: its rounds
            self.assertEqual(env_of(pid)['slotcond'][pid]['Wish'], whole[pid])            # its own: whole

    @quiet
    def test_the_shape_of_the_answer_and_asking_changes_nothing(self):
        flow = query_tests._arranged({})
        before = flow_tests._picture(flow)
        for pid in (0, 1):
            seen, truth = project.project(flow.game, pid), observe.observe(flow.game, pid)
            self.assertEqual(_shape(seen), _shape(truth))
            self.assertEqual(seen['my_team'], truth['my_team'])
            self.assertEqual((seen['round'], seen['loser']), (truth['round'], truth['loser']))
            self.assertIsNot(seen['foe_team']['pkms'][0]['vstatus'], flow.players[1 - pid].get_pivot().vstatus)
            self.assertIsNot(seen, project.project(flow.game, pid))
        self.assertEqual(flow_tests._picture(flow), before)
        other = flow.clone()
        for pid in (0, 1):
            self.assertEqual(project.project(other.game, pid), project.project(flow.game, pid))


class OverWholeBattles(unittest.TestCase):
    """The twelve battles of ``tests/test_engine_turn.py``, stop by stop."""

    @quiet
    def test_only_what_the_contract_declares_differs_and_asking_changes_nothing(self):
        found = set()

        def ask(flow):
            for pid in (0, 1):
                truth, seen = observe.observe(flow.game, pid), project.project(flow.game, pid)
                self.assertEqual(_shape(seen), _shape(truth), pid)
                self.assertEqual(seen['my_team'], truth['my_team'])
                self.assertEqual(seen['env']['sidecond'][pid], truth['env']['sidecond'][pid])   # its own side: whole
                without_screens = lambda side: {k: v for k, v in side.items() if k not in SCREENS}   # noqa: E731
                self.assertEqual(without_screens(seen['env']['sidecond'][1 - pid]),
                                 without_screens(truth['env']['sidecond'][1 - pid]))   # the other side's: screens only
                out = []
                _differ(truth, seen, '', out)
                for path in out:
                    self.assertTrue(any(fnmatch.fnmatch(path, allowed) for allowed in DECLARED),
                                    (path, flow.pending, pid))    # an undeclared difference
                found.update(out)
            before = flow_tests._picture(flow)
            for pid in (0, 1):
                project.project(flow.game, pid)
            self.assertEqual(flow_tests._picture(flow), before)
        self.assertGreaterEqual(_over_the_battery(ask), 500)
        self.assertEqual(found, {'.foe_team.pkms[].item'})


class TheCallSites(unittest.TestCase):
    """``Game.get_state``, the shell of a copy's ``get_state`` and ``Battle.observe`` answer ``project``."""

    @quiet
    def test_over_whole_battles_the_game_and_a_copy_answer_the_projection(self):
        def ask(flow):
            copy = flow.clone()
            for pid in (0, 1):
                self.assertEqual(flow.game.get_state(pid), project.project(flow.game, pid), pid)
                self.assertEqual(copy.game.get_state(pid), project.project(copy.game, pid), pid)
        self.assertGreaterEqual(_over_the_battery(ask), 500)

    @quiet
    def test_the_training_environment_and_its_battle_answer_the_projection(self):
        from ai.neural import BattleEnv, EnvPlayer
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset([1, 2], seed=3)
        rng = random.Random(9)
        asked = 0
        while not env.done:
            for pid in env.to_act:
                told = project.project(env.game, pid)
                self.assertEqual(env.state(pid), told, pid)
                self.assertEqual(env.battle.observe(pid), told, pid)
                asked += 1
            env.step({pid: env.random_action(pid, rng) for pid in env.to_act})
        self.assertGreater(asked, 20)


class TheMarkIsTheAnnouncement(unittest.TestCase):
    """The mark an announced ability leaves is the announcement's.  An ability is marked only when it is public:
    announced by an event of the ability kind, named by a change of ability -- or given by a form the seats saw (a
    Mega Evolution whose ability nothing announces: public by the form, as the form's types are) or by a rule they
    saw (Mummy).  The last two change an ability with no announcement of their own, and the mark is left as it was
    (contract 3.4 and 5.6): so an ability may be public and not marked (the attacker that caught Mummy, a Mega form
    whose base ability was never announced), never marked and not public."""

    @staticmethod
    def _announced(flow):
        return [(actor.player.pid, actor.pkm_id, event) for actor, event, target, val, type_ in _kept(flow.log)
                if type_ == logType.ability]

    def _hit(self, defender, attacker=None, move='Tackle'):
        """A battle whose first round was a hit on the Pokemon with the ability, waiting for round 2."""
        flow = flow_tests._battle(attacker or TACKLER, defender).flow
        flow.env.rng = flow_tests.Steady()                # every move lands, nothing else follows
        flow_tests._reach(flow, flow_tests.Plan({0: [move], 1: ['Splash']}), TURN, 1)
        return flow

    @quiet
    def test_illusion_color_change_and_weak_armor_are_announced_of_their_own_pokemon(self):
        for defender, ability, attacker, move in (
                ('\n\n'.join([ZOROARK] + [KARP] * 5), 'Illusion', TACKLER, 'Tackle'),
                (flow_tests._sheet('Kecleon', 'Leftovers', 'Color Change', WAIT), 'Color Change', BITER, 'Bite'),
                (flow_tests._sheet('Dwebble', 'Leftovers', 'Weak Armor', WAIT), 'Weak Armor', TACKLER, 'Tackle')):
            flow = self._hit(defender, attacker, move)
            owner, attacker = flow.players[1].get_pivot(), flow.players[0].get_pivot()
            self.assertEqual([event for event in self._announced(flow) if event[2] == ability], [(1, 0, ability)], ability)
            self.assertEqual((owner.ability_revealed, attacker.ability_revealed), (True, False), ability)
            self.assertEqual(project.project(flow.game, 0)['foe_team']['pkms'][0]['ability'], ability)
            self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['ability'], 'unrevealed')
            self.assertFalse(attacker.ability_revealed)        # nobody announced the attacker's

    @quiet
    def test_a_change_of_ability_names_the_new_one(self):
        for move, given, user_s in (('Worry Seed', 'Insomnia', 'Rattled'), ('Simple Beam', 'Simple', 'Rattled'),
                                    ('Skill Swap', 'Rattled', 'Swift Swim')):
            seeder = flow_tests._sheet('Magikarp', 'Leftovers', 'Rattled', [move, 'Tackle', 'Splash', 'Growl'])
            flow = flow_tests._battle(seeder, FODDER).flow
            flow.env.rng = flow_tests.Steady()
            flow_tests._reach(flow, flow_tests.Plan({0: [move], 1: ['Splash']}), TURN, 1)
            user, target = flow.players[0].get_pivot(), flow.players[1].get_pivot()
            self.assertEqual((target.current_ability, user.current_ability), (given, user_s), move)
            self.assertEqual((target.ability_revealed, user.ability_revealed), (True, move == 'Skill Swap'), move)
            self.assertEqual(project.project(flow.game, 0)['foe_team']['pkms'][0]['ability'], given, move)
            self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['ability'],
                             'Swift Swim' if move == 'Skill Swap' else 'unrevealed')
            self.assertIn((1, 0, given.lower()), _public_abilities(flow.log))
        seeder = flow_tests._sheet('Magikarp', 'Leftovers', 'Rattled', ['Gastro Acid', 'Tackle', 'Splash', 'Growl'])
        flow = flow_tests._battle(seeder, FODDER).flow
        flow.env.rng = flow_tests.Steady()
        flow_tests._reach(flow, flow_tests.Plan({0: ['Gastro Acid'], 1: ['Splash']}), TURN, 1)
        target = flow.players[1].get_pivot()
        self.assertIsNone(target.current_ability)
        self.assertFalse(target.ability_revealed)              # suppressed: no ability is named
        self.assertEqual(project.project(flow.game, 0)['foe_team']['pkms'][0]['ability'], 'unrevealed')

    @quiet
    def test_the_rocky_helmet_s_event_names_the_holder(self):
        """The event of a Rocky Helmet carries the Pokemon that wears it (contract 3.4): from the hit on, the
        attacker's seat is told the holder's item; the text of the log is as it was."""
        flow = self._hit(flow_tests._sheet('Magikarp', 'Rocky Helmet', 'Swift Swim', WAIT))
        told = [(actor.player.pid, actor.pkm_id, event, None if target is None else (target.player.pid, target.pkm_id))
                for actor, event, target, val, type_ in _kept(flow.log) if event == 'rockyhelmet']
        self.assertEqual(told, [(0, 0, 'rockyhelmet', (1, 0))])
        self.assertEqual(project.project(flow.game, 0)['foe_team']['pkms'][0]['item'], 'Rocky Helmet')
        self.assertEqual(project.project(flow.game, 1)['my_team']['pkms'][0]['item'], 'Rocky Helmet')   # its own, whole

    @quiet
    def test_what_a_form_or_a_rule_gives_is_public_and_the_mark_stays(self):
        leaders = flow_tests._sheet('Gyarados', 'Gyaradosite', 'Intimidate', ['Waterfall', 'Splash', 'Growl', 'Rest'])
        flow = flow_tests._battle(leaders, FODDER).flow
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['ability'], 'Intimidate')   # on entry
        flow_tests._reach(flow, flow_tests._Showy({1: ['Splash']}, ActionType.Mega), TURN, 1)   # seat 0 mega evolves
        mega = flow.players[0].get_pivot()
        self.assertEqual((mega.name, mega.current_ability, mega.ability_revealed), ('Gyarados-Mega', 'Mold Breaker', True))
        self.assertIn((0, 0, 'mold breaker'), _public_abilities(flow.log))      # announced as the Mega comes in
        self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['ability'], 'Mold Breaker')
        mawile = flow_tests._sheet('Mawile', 'Mawilite', 'Intimidate', ['Growl', 'Splash', 'Rest', 'Tackle'])
        flow = flow_tests._battle(mawile, FODDER).flow
        flow_tests._reach(flow, flow_tests._Showy({0: ['Growl'], 1: ['Splash']}, ActionType.Mega), TURN, 1)
        mega = flow.players[0].get_pivot()
        self.assertEqual((mega.name, mega.current_ability, mega.ability_revealed), ('Mawile-Mega', 'Huge Power', True))
        self.assertEqual(_public_abilities(flow.log), {(0, 0, 'intimidate')})   # nothing announces Huge Power
        self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['ability'], 'Huge Power')   # the form's own
        flow = flow_tests._battle(BITER, flow_tests._sheet('Cofagrigus', 'Leftovers', 'Mummy', WAIT)).flow
        flow.env.rng = flow_tests.Steady()
        flow_tests._reach(flow, flow_tests.Plan({0: ['Bite'], 1: ['Splash']}), TURN, 1)   # a Ghost: a Normal move misses it
        attacker, holder = flow.players[0].get_pivot(), flow.players[1].get_pivot()
        self.assertEqual((attacker.current_ability, attacker.ability_revealed, holder.ability_revealed),
                         ('Mummy', False, True))               # the rule gives the attacker Mummy: nobody announced it
        self.assertEqual(project.project(flow.game, 1)['foe_team']['pkms'][0]['ability'], 'unrevealed')

    @quiet
    def test_over_whole_battles_the_mark_is_true_only_of_a_public_ability(self):
        """At every stop of the twelve battles and of battles of a Mega Evolution, Mummy, a changed ability and the
        three abilities announced of their own Pokemon."""
        marked, by_form_or_rule = set(), set()

        def ask(flow):
            told = _public_abilities(flow.log)
            for player in flow.players:
                for pkm in player.pkms:
                    now = (pkm.pid, pkm.pkm_id, (pkm.current_ability or '').lower())
                    if now in told:
                        self.assertTrue(pkm.ability_revealed, now)      # announced: marked
                    if pkm.ability_revealed:
                        marked.add(pkm.current_ability)
                        if now not in told:
                            self.assertTrue('-Mega' in pkm.name or pkm.current_ability == 'Mummy', (now, pkm.name))
                            by_form_or_rule.add(pkm.current_ability)
        _over_the_battery(ask)
        fodder = flow_tests._sheet('Magikarp', 'Leftovers', 'Rattled', ['Skill Swap', 'Tackle', 'Splash', 'Growl'])
        mawile = flow_tests._sheet('Mawile', 'Mawilite', 'Intimidate', ['Growl', 'Splash', 'Rest', 'Tackle'])
        for sheets, moves, kind in ((((mawile, FODDER), {0: ['Growl'] * 30, 1: ['Splash']}, ActionType.Mega)),   # a Mega
                                    # whose ability nothing announces
                                    (((BITER, flow_tests._sheet('Cofagrigus', 'Leftovers', 'Mummy', WAIT)),
                                      {0: ['Bite'], 1: ['Splash']}, ActionType.Common)),
                                    (((fodder, FODDER), {0: ['Skill Swap', 'Tackle'], 1: ['Splash']}, ActionType.Common)),
                                    (((BITER, flow_tests._sheet('Kecleon', 'Leftovers', 'Color Change', WAIT)),
                                      {0: ['Bite'], 1: ['Splash']}, ActionType.Common)),
                                    (((TACKLER, '\n\n'.join([ZOROARK] + [KARP] * 5)), {0: ['Tackle'], 1: ['Splash']},
                                      ActionType.Common)),
                                    (((TACKLER, flow_tests._sheet('Dwebble', 'Leftovers', 'Weak Armor', WAIT)),
                                      {0: ['Tackle'], 1: ['Splash']}, ActionType.Common)),
                                    (((flow_tests._sheet('Magikarp', 'Leftovers', 'Rattled', ['Gastro Acid', 'Tackle', 'Splash', 'Growl']),
                                      FODDER), {0: ['Gastro Acid', 'Tackle'], 1: ['Splash']}, ActionType.Common))):
            _play(lambda sheets=sheets: flow_tests._battle(*sheets), ask, flow_tests._Showy(moves, kind))
        self.assertTrue({'Intimidate', 'Mold Breaker', 'Mummy', 'Illusion', 'Color Change', 'Weak Armor', 'Rattled'} <= marked,
                        marked)
        self.assertEqual(by_form_or_rule, {'Huge Power'})               # a Mega form's ability: public by the form alone


if __name__ == '__main__':
    unittest.main()
