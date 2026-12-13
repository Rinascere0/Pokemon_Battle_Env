"""The engine tells what happened through one door, and the two marks the game used to get from the
text of its log are the engine's.

Run from the repository root::

    python -m unittest tests.test_engine_report -v

What they guard against: the marks going back into the log.  ``BattleLog.translate`` made them while
it made the text of an event, and the game depended on that: a log that made no text had to repeat
them (the training environment's ``EventLog`` did), and a battle the strategy AI simulates, whose log
takes nothing, had neither.  Now ``engine.events.emit`` makes them for every log (``TheDoor``), the
loss naming the loser before the log hears of it, because the battle log sends the state of the
game with that event and the clients read who lost off it; the logs read who lost off the field of
their game and take no event after the loss by their own count (``TheLogsReadItOffTheField``), a
simulated battle has the marks on its own objects (``ASimulatedBattle``), and the shape of the code
holds it (``WrittenOnce``).
"""
import ast
import inspect
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.neural.env import BattleEnv, EnvPlayer, since                                          # noqa: E402
from ai.smart_ai.sim import NullLog, Sandbox, SeqRandom, SimGame, clone_env, clone_player, link_traps, replay_turn, simulated_battle  # noqa: E402
from engine.events import EventMon, EventSeat, emit, spoken_of                                # noqa: E402
from engine.project import Told                                                                  # noqa: E402
from engine.turn import TURN, TurnFlow                                                          # noqa: E402
from lib.const import ActionType, logType                                                       # noqa: E402
from lib.read_team import parse_team_sheet                                                      # noqa: E402
from main.env import Env                                                                         # noqa: E402
from main.utils import Utils                                                                      # noqa: E402
import main.game as main_game                                                                    # noqa: E402
from tests.battle_steps import asking                                                            # noqa: E402
from tests.test_engine_mold_breaker import _block, _pivot, _team, quiet                         # noqa: E402
import tests.test_engine_turn as flow_tests                                                      # noqa: E402
from tests.test_smart_ai import _two_teams                                                       # noqa: E402
import tools.equivalence as E                                                                    # noqa: E402

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
FODDER = _block('Magikarp', 'Leftovers', 'Swift Swim', WAIT)
INTIMIDATOR = _block('Gyarados', 'Leftovers', 'Intimidate', ['Waterfall', 'Crunch', 'Dragon Dance', 'Earthquake'])
SWEEPER = _block('Mamoswine', 'Leftovers', 'Thick Fat', ['Earthquake', 'Ice Shard', 'Superpower', 'Protect'])
ABSORBER = _block('Vaporeon', 'Leftovers', 'Water Absorb', ['Wish', 'Scald', 'Ice Beam', 'Protect'])
THE_FODDER = _team(FODDER)
THE_LEADERS = _team(INTIMIDATOR)
SPEAKING = ('main/env.py', 'main/utils.py', 'engine/mon.py', 'engine/rules/field_settle.py', 'engine/rules/status_settle.py',
            'engine/rules/abilities.py', 'engine/rules/ability_status.py', 'engine/rules/ability_entry.py', 'engine/rules/ability_move.py', 'engine/rules/ability_hit.py',
            'engine/rules/item_settle.py', 'engine/rules/moves_status.py', 'engine/rules/moves_settle.py',
            'engine/effects/status.py', 'engine/effects/attack.py',
            'main/player.py', 'engine/turn.py', 'ai/smart_ai/sim.py', 'main/game.py')


class _Sink(object):
    """A log as the door takes it, that makes no mark of its own: it keeps what it is given, and what
    the field and the actor said at that moment."""

    def __init__(self, field, watch=None):
        self.field, self.events, self.named_when, self.revealed_when = field, [], [], []
        self.watch = watch                    # says what is to be seen of the engine's object at that moment

    @property
    def loser(self):
        return self.field.loser

    def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
        self.events.append((actor, event, target, val, type))
        self.named_when.append(self.field.loser)
        self.revealed_when.append(None if self.watch is None else self.watch())


class Recording(object):
    """A log for the training environment that does one thing: keep what it is given.  (``EventLog``
    does the same now; this one never did either of the marks, and it does not stop by itself.)"""

    latency = 0

    def __init__(self):
        self.reset()

    def reset(self, players=()):
        self.turn, self.turns = [], []

    def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
        self.turn.append((actor, event, target, val, type))

    def step_print(self):
        self.turns.append(self.turn)
        self.turn = []


def _to_the_end(env):
    """Play a battle on ``BattleEnv`` to its end: every seat takes its first usable move and sends in the
    first Pokemon of its bench."""
    env.flow.stop_between_rounds = False
    for _ in asking(env.flow):
        flow_tests._submit(env.flow, flow_tests.Plan({}))
    return env


def _played(log=None):
    """A battle Gyarados leads against six Magikarp, played to its end on ``BattleEnv``: the env.
    Gyarados' Intimidate is announced when it comes in; the Magikarp side loses."""
    return _to_the_end(BattleEnv([EnvPlayer(), EnvPlayer()], log=log).reset((THE_LEADERS, THE_FODDER), 1))


def _all(log):
    """Every event the log was given, as ``(frozen actor, event)``."""
    events, _ = since(log, (0, 0))
    return [(None if actor is None else flow_tests._freeze(actor), event) for actor, event, _, _, _ in events]


THE_LOSS = (('seat', 1), 'lose')                   # seat 1 ("BJK" on the bare shell) says it lost
THE_LOSS_AS_RECORDED = ({'$player': [1, 'BJK']}, 'lose')   # the same, as the tool freezes it


class TheDoor(unittest.TestCase):
    """``engine.events.emit``: what the engine tells a log, and the two marks made on the way."""

    @staticmethod
    def _seat(name, field, pid=0):
        """A player of the engine as the door needs it: where it sits, what it is called, its field."""
        return SimpleNamespace(name=name, env=field, pid=pid)

    @staticmethod
    def _seats(*seats):
        """The seats of a battle as the door is given them: by ``pid``."""
        out = [None, None]
        for seat in seats:
            out[seat.pid] = seat
        return out

    @staticmethod
    def _mon(seat, place=0, name='Gyarados'):
        """A Pokemon of the engine as the door needs it: no seat of its own, only the number of the one it
        sits in."""
        return SimpleNamespace(ability_revealed=False, pid=seat.pid, pkm_id=place, name=name)

    def test_an_ability_that_is_announced_is_revealed(self):
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 1))
        mon = self._mon(seats[1])
        log = _Sink(field, watch=lambda: mon.ability_revealed)
        emit(log, actor=mon, event='intimidate', type=logType.ability, players=seats)
        self.assertTrue(mon.ability_revealed)
        self.assertEqual(log.events, [(EventMon(EventSeat(1, 'One'), 0, 'Gyarados'), 'intimidate', None, 0,
                                      logType.ability)])                              # told of as data
        self.assertEqual(log.revealed_when, [True])                                     # decided before it was told

    def test_no_other_event_reveals_an_ability(self):
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 1))
        mon = self._mon(seats[1])
        log = _Sink(field)
        emit(log, actor=mon, event='intimidate', players=seats)     # an ordinary event with that name
        emit(log, event='drizzle', type=logType.ability)            # nobody's ability
        emit(log, actor=mon, event='change_ability', players=seats) # a change that names nothing (a suppressed ability)
        self.assertFalse(mon.ability_revealed)
        self.assertEqual([event[0] for event in log.events], [EventMon(EventSeat(1, 'One'), 0, 'Gyarados'), None,
                                                              EventMon(EventSeat(1, 'One'), 0, 'Gyarados')])

    def test_an_ability_a_change_of_ability_names_is_revealed(self):
        """``change_ability`` is an ordinary event whose text names the ability the Pokemon has from now (Worry Seed,
        Skill Swap, ...): it announces that ability as an event of the ability kind does (contract 3.4)."""
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 1))
        mon = self._mon(seats[1])
        log = _Sink(field, watch=lambda: mon.ability_revealed)
        emit(log, actor=mon, event='change_ability', val='Insomnia', players=seats)
        self.assertEqual(log.revealed_when, [True])                 # decided before the log was told

    def test_the_ledger_of_a_log_is_told_before_the_log_and_of_nothing_after_the_loss(self):
        """A log that keeps events keeps a ledger of what it was told (``announced``): the door tells it first, so that
        the state the log sends with an event is read through it; once the log took the loss it is told nothing, as the
        log takes nothing."""
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 1))
        mon = self._mon(seats[1])
        log = _Sink(field)
        log.announced = Told()
        seen_when = []
        log.watch = lambda: (seen_when.append(log.announced.told_of), mon.ability_revealed)[1]
        emit(log, actor=mon, event='leftovers', players=seats)
        self.assertEqual((log.revealed_when, log.announced.told_of, log.announced.items),
                         ([False, ], 1, {(1, 0): (True, 'Leftovers')}))
        self.assertEqual(seen_when, [1])                            # told of the event before the log was
        log.loss_taken = True
        emit(log, actor=mon, event='heal', players=seats)
        self.assertEqual((log.announced.told_of, log.announced.items), (1, {(1, 0): (True, 'Leftovers')}))

    def test_the_first_loss_names_the_loser_before_the_log_hears_of_it(self):
        """The battle log pushes the state of the game with every line it makes, and the clients
        read who lost off it: so the name is on the field before the log is given the loss."""
        field = SimpleNamespace(loser=None)
        log = _Sink(field)
        emit(log, actor=self._seat('One', field, 0), event='lose')
        self.assertEqual(log.named_when, ['One'])                   # the name was on the field when it was told
        self.assertEqual((field.loser, log.loser), ('One', 'One'))
        self.assertEqual(log.events, [(EventSeat(0, 'One'), 'lose', None, 0, logType.common)])

    def test_a_second_loss_names_nobody_else(self):
        field = SimpleNamespace(loser=None)
        log = _Sink(field)
        emit(log, actor=self._seat('One', field), event='lose')
        emit(log, actor=self._seat('Two', field), event='lose')
        emit(log, actor=self._seat('Two', field), event='surrender')
        self.assertEqual(field.loser, 'One')

    def test_a_surrender_names_the_loser_too(self):
        field = SimpleNamespace(loser=None)
        log = _Sink(field)
        emit(log, actor=self._seat('Two', field), event='surrender')
        self.assertEqual((field.loser, log.named_when), ('Two', ['Two']))

    def test_a_log_that_takes_nothing_changes_nothing_of_this(self):
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 1))
        mon = self._mon(seats[1])
        emit(NullLog(), actor=mon, event='intimidate', type=logType.ability)     # no seats given: none are needed
        emit(NullLog(), actor=seats[1], event='lose')
        self.assertEqual((mon.ability_revealed, field.loser), (True, 'One'))

    def test_a_pokemon_is_told_of_by_the_seats_the_door_is_given(self):
        """A Pokemon holds no seat (stage 2g).  The seat it is told of is looked up where the engine says the
        seats of its battle are, and the seat's name is read then: it is the seat's, not something kept on the
        Pokemon."""
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 1))
        mon = self._mon(seats[1])
        log = _Sink(field)
        emit(log, actor=mon, event='first', players=seats)
        emit(log, actor=mon, event='second', target=seats[1], players=seats)
        seats[1].name = 'Renamed'
        emit(log, actor=mon, event='third', players=seats)
        self.assertEqual([event[:3] for event in log.events], [
            (EventMon(EventSeat(1, 'One'), 0, 'Gyarados'), 'first', None),
            (EventMon(EventSeat(1, 'One'), 0, 'Gyarados'), 'second', EventSeat(1, 'One')),
            (EventMon(EventSeat(1, 'Renamed'), 0, 'Gyarados'), 'third', None)])
        self.assertIs(log.events[0][0], log.events[1][0])         # one seat, one name: one record

    def test_a_pokemon_is_not_told_of_without_the_seats_of_its_battle(self):
        """A Pokemon is told of only with the seats of its battle, its own among them: the door refuses
        otherwise, and the log is given nothing.  A log that keeps nothing is handed the objects as they are
        and needs none."""
        field = SimpleNamespace(loser=None)
        seats = self._seats(self._seat('One', field, 0))
        mon = self._mon(self._seats(self._seat('Two', field, 1))[1])     # it sits in seat 1
        log = _Sink(field)
        for given in (None, seats):                                      # no seats; seat 1 is not among them
            with self.assertRaises(ValueError):
                emit(log, actor=mon, event='x', players=given)
            with self.assertRaises(ValueError):
                emit(log, event='x', target=mon, players=given)
        self.assertEqual(log.events, [])
        emit(NullLog(), actor=mon, event='x')                            # keeps nothing: told all the same


class TheLogsReadItOffTheField(unittest.TestCase):
    """``log.loser`` is the field's; the text of the log makes no mark; the records still get the loss."""

    @quiet
    def test_the_battle_log_says_who_lost_by_its_field(self):
        game = main_game.Game(mode='test', ai_level='random')   # nothing plays it: no session is started for it
        game.log.set_latency(0)
        self.assertIsNone(game.log.loser)
        game.env.loser = 'Somebody'
        self.assertEqual(game.log.loser, 'Somebody')
        game.env.reset()
        self.assertIsNone(game.log.loser)

    @quiet
    def test_the_text_of_an_event_changes_nothing_of_the_game(self):
        g = _two_teams(THE_LEADERS, THE_FODDER).g
        gyarados = _pivot(g, 0)
        gyarados.ability_revealed = False                       # as if its ability had not been announced
        text = g.log.translate({'actor': spoken_of(gyarados, g.players), 'event': 'intimidate', 'target': None, 'val': 0,
                                'logType': logType.ability})
        self.assertIn('intimidate', text)
        self.assertFalse(gyarados.ability_revealed)              # the text alone reveals nothing
        text = g.log.translate({'actor': spoken_of(g.players[1]), 'event': 'lose', 'target': None, 'val': 0,
                                'logType': logType.common})
        self.assertEqual(text.strip(), 'BJK lost!')
        self.assertEqual((g.env.loser, g.log.loser), (None, None))   # and names nobody

    @quiet
    def test_to_the_end_of_a_battle(self):
        env = _played()
        self.assertTrue(env.flow.done)
        self.assertEqual(env.log.loser, env.players[1].name)                       # the Magikarp side
        self.assertEqual(env.game.env.loser, env.players[1].name)
        self.assertEqual(_all(env.log)[-1], THE_LOSS)                              # the loss is the last event
        revealed = [(pid, i) for pid, player in enumerate(env.players) for i, pkm in enumerate(player.pkms)
                    if pkm.ability_revealed]
        self.assertEqual(revealed, [(0, 0)])                     # Gyarados' Intimidate, and nobody else

    @quiet
    def test_a_log_that_makes_no_mark_gets_them_all_the_same(self):
        log = Recording()
        env = _played(log)
        self.assertTrue(env.players[0].pkms[0].ability_revealed)
        self.assertEqual(env.game.env.loser, env.players[1].name)
        self.assertEqual(_all(log)[-1], THE_LOSS)

    @quiet
    def test_the_tap_of_the_tool_still_takes_the_loss_itself(self):
        """The loser is named before the loss is told.  The tool freezes an event before the log
        gets it and takes none once the log has taken a loss, so the last event of a lost battle
        is the loss."""
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((THE_LEADERS, THE_FODDER), 1)
        tap = E.EventTap(env.log)
        tap.install()
        _to_the_end(env)
        frozen = tap.take()
        self.assertEqual([(event['actor'], event['event']) for event in frozen[-1:]], [THE_LOSS_AS_RECORDED])
        self.assertEqual([event['event'] for event in frozen if event['type'] == logType.ability], ['intimidate'])
        self.assertEqual(env.log.loser, env.players[1].name)
        self.assertGreater(env.log.loss_taken, False)              # what the tap reads

    @quiet
    def test_the_state_sent_with_the_loss_says_who_lost(self):
        """The battle log pushes the state of the game with every line it makes, and the clients
        read ``loser`` off it to know that the game is over and who won.  The first version of
        the batch named the loser only after the log had heard of the loss: the last message of
        every battle of the threaded game said that nobody had lost, and the window client took
        a finished battle for one that was stopped."""
        game = main_game.Game(mode='test', ai_level='random')   # nothing plays it: no session is started for it
        game.log.set_latency(0)
        for player, text in zip(game.players, (THE_LEADERS, THE_FODDER)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.env)
        game.log.reset(game.players)
        sent = []
        game.send_log = lambda line: sent.append((line.strip(), game.get_state(0)['loser']))
        flow = TurnFlow(game, game.env, game.players)
        flow.begin()
        for _ in asking(flow):
            flow_tests._submit(flow, flow_tests.Plan({}))
        loser = game.players[1].name                             # the Magikarp side
        self.assertEqual(game.log.loser, loser)
        self.assertEqual(sent[-1], (loser + ' lost!', loser))     # the loss is the last line sent, and the state
        self.assertEqual([state for _, state in sent[:-1]], [None] * (len(sent) - 1))   # sent with it names the loser

    def test_the_battle_log_takes_the_loss_and_nothing_after(self):
        """The loser is on the field before the log is told, so the log cannot ask the field whether
        the game is over: it counts the loss itself."""
        game = main_game.Game(mode='test', ai_level='random')   # nothing plays it: no session is started for it
        game.log.set_latency(0)
        sent = []
        game.send_log = sent.append
        loser = game.players[1]
        game.env.loser = loser.name
        game.log.add(actor=loser, event='lose')
        game.log.add(actor=loser, event='lose')                 # told again: nothing is taken
        game.log.add(event='round', val=2)
        self.assertEqual([line.strip() for line in sent], [loser.name + ' lost!'])
        game.log.reset(game.players)                            # a new battle (it sends its opening lines): the log
        del sent[:]                                             # takes again
        game.log.add(event='round', val=1)
        self.assertEqual(len(sent), 1)

    @quiet
    def test_the_event_log_takes_the_loss_and_nothing_after(self):
        env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((THE_LEADERS, THE_FODDER), 1)
        log, loser = env.log, env.players[1]
        env.game.env.loser = loser.name
        log.add(actor=loser, event='lose')
        log.add(event='round', val=2)
        self.assertEqual([(event[0], event[1]) for event in log.turn], [(loser, 'lose')])
        log.reset(env.players)
        log.add(event='round', val=1)
        self.assertEqual([(event[0], event[1]) for event in log.turn], [(None, 'round')])

    @quiet
    def test_a_copy_names_the_loser_on_its_own_field(self):
        flow = flow_tests._battle(THE_LEADERS, THE_FODDER).flow
        flow_tests._reach(flow, flow_tests.Plan({}), TURN)
        other = flow.clone()
        other.env.loser = 'Somebody'
        self.assertEqual(other.log.loser, 'Somebody')
        self.assertIsNone(flow.log.loser)
        self.assertIs(other.log.game, other.game)
        self.assertIsNot(other.log.game, flow.game)

    @quiet
    def test_a_surrender_of_the_threaded_game_names_the_loser(self):
        game = main_game.Game(mode='test', ai_level='random')   # nothing plays it: no session is started for it
        game.log.set_latency(0)
        game.status = main_game.START
        game.surrender(1)
        self.assertEqual((game.env.loser, game.log.loser), (game.players[1].name, game.players[1].name))
        self.assertEqual((game.status, game.end), (main_game.END, True))
        self.assertEqual(game.log.log_text[-1].strip(), game.players[1].name + ' surrendered!')
        game.surrender(0)                                        # the battle is over: nobody else loses
        self.assertEqual(game.log.loser, game.players[1].name)

    def test_a_new_field_has_nobody_losing(self):
        field = Env()
        field.loser = 'One'
        field.reset()
        self.assertIsNone(field.loser)


def _simulation(game, box):
    """A simulated battle of the live ``game``: the field (a copy that draws from ``box``), the two seats
    (copies) and the game they are played in."""
    sim = SimGame()
    box.rng = SeqRandom(0.3)
    field = clone_env(game.env, box)
    seats = [clone_player(player, field, sim.log, sim) for player in game.players]
    link_traps(seats)
    return sim, field, seats


def _replay(sim, field, seats, moves):
    """One turn of the simulated battle, through the engine's own flow (what the strategy AI does for a pair of actions);
    whether the battle is over."""
    return replay_turn(simulated_battle(sim, field, seats), dict(zip((seat.pid for seat in seats), moves)), {})


def _first_move(seat):
    return {'type': ActionType.Common, 'item': seat.get_pivot().move_infos[0]}


class ASimulatedBattle(unittest.TestCase):
    """The strategy AI replays turns on copies whose log takes nothing: the marks are made there too, on
    the copies and their field, and on nothing of the live battle.  (Before, a simulated battle had
    neither: the marks were made by logs that make text.)"""

    @quiet
    def test_an_ability_announced_in_a_simulation_is_revealed_there_only(self):
        g = _two_teams(_team(ABSORBER), THE_LEADERS).g
        vaporeon = _pivot(g, 0)
        self.assertFalse(vaporeon.ability_revealed)              # Water Absorb was not announced yet
        with Sandbox() as box:
            sim, field, (me, foe) = _simulation(g, box)
            _replay(sim, field, [me, foe], [_first_move(me), _first_move(foe)])   # Wish; Waterfall on Vaporeon
            self.assertTrue(me.get_pivot().ability_revealed)     # the simulated Vaporeon announced it
            self.assertIsNone(field.loser)
        self.assertFalse(vaporeon.ability_revealed)              # the live one did not
        self.assertIsNone(g.env.loser)

    @quiet
    def test_the_loser_of_a_simulation_is_named_on_its_field_only(self):
        g = _two_teams(_team(SWEEPER), THE_FODDER).g
        with Sandbox() as box:
            sim, field, (me, foe) = _simulation(g, box)
            for _ in range(60):
                if _replay(sim, field, [me, foe], [_first_move(me), _first_move(foe)]):   # Earthquake; Splash
                    break
            self.assertEqual(field.loser, foe.name)              # the simulated battle names its loser ...
        self.assertIsNone(g.env.loser)                           # ... on its own field
        self.assertFalse(g.players[1].lose())
        self.assertIsNone(g.log.loser)

    @quiet
    def test_with_a_log_that_keeps_events_a_simulation_tells_of_records(self):
        """A simulated Pokemon holds no seat, as no Pokemon does: the engine gives the door the seats whenever
        it tells of a Pokemon.  The log of a simulation keeps nothing, so a seat that was not given would not
        be missed there; with a log that keeps what it is given (as the logs of real battles do), a simulated
        battle played to its end tells of records only, by the seats of the simulation."""
        g = _two_teams(_team(SWEEPER), THE_FODDER).g
        told = []

        class Keeping(object):
            keeps_events = True

            def __init__(self, field):
                self.field = field

            @property
            def loser(self):
                return self.field.loser

            def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
                told.append((actor, event, target, val, type))

            def step_print(self):
                pass

        with Sandbox() as box:
            box.rng = SeqRandom(0.3)
            field = clone_env(g.env, box)
            log = Keeping(field)
            sim = SimGame()
            sim.log, sim.utils = log, Utils(log)
            me, foe = (clone_player(player, field, log, sim) for player in g.players)
            link_traps([me, foe])
            for _ in range(60):
                if _replay(sim, field, [me, foe], [_first_move(me), _first_move(foe)]):   # Earthquake; Splash
                    break
        self.assertEqual(field.loser, foe.name)                        # the simulated battle was played to its end
        self.assertGreater(len(told), 25, len(told))
        for event in told:                        # nothing but records and plain values reached the log
            for value in (event[0], event[2]):
                self.assertTrue(value is None or isinstance(value, (EventMon, EventSeat)), (value, event))
        told_of = {record.player for event in told for record in (event[0], event[2]) if isinstance(record, EventMon)}
        self.assertEqual(told_of, {EventSeat(0, g.players[0].name), EventSeat(1, g.players[1].name)})


class WrittenOnce(unittest.TestCase):
    """What the shape of the code promises."""

    @staticmethod
    def _tree(path):
        return ast.parse(inspect.getsource(__import__(path, fromlist=['*'])))

    def test_the_engine_speaks_through_the_door(self):
        """No file of the engine calls ``add`` on a log itself: every event goes through ``emit``, which
        is imported from ``engine.events`` and from nowhere else."""
        direct, doors = {}, 0
        for path in SPEAKING:
            name = path[:-3].replace('/', '.')
            tree = self._tree(name)
            file_doors = 0
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if isinstance(node.func, ast.Name) and node.func.id == 'emit':
                    file_doors += 1
                if (isinstance(node.func, ast.Attribute) and node.func.attr == 'add'
                        and (isinstance(node.func.value, ast.Name) and node.func.value.id == 'log'
                             or isinstance(node.func.value, ast.Attribute) and node.func.value.attr == 'log')):
                    direct.setdefault(path, []).append(node.lineno)
            imported = [alias.name for node in tree.body if isinstance(node, ast.ImportFrom)
                        and node.module == 'engine.events' for alias in node.names]
            self.assertTrue({'emit'} <= set(imported) <= {'emit', 'EventMon', 'EventSeat'}, (path, imported))
            self.assertGreater(file_doors, 0, path)
            doors += file_doors
        self.assertEqual(direct, {})
        # Shared ability handlers now announce several rules from one call site. The scripted
        # ability tests separately compare event subjects, values and order with old-engine recordings.
        # 216 -> 215: the two end-of-turn nightmare emits of engine/mon.py moved into one handler
        # (issue 1), which speaks once through the same door.
        self.assertGreaterEqual(doors, 215)

    def test_what_tells_of_a_pokemon_gives_the_seats(self):
        """A Pokemon is told of by its seat, which it does not hold: every ``emit`` of the engine that tells of
        something that is not evidently a seat is given the seats of the battle (``players``).  What is
        evidently a seat is said here; anything else is taken for a Pokemon, and a seat written in a new way
        fails this until it is added."""
        seats = {'self', 'player', 'me', 'players[first]'} | {'players[%s.pid]' % who for who in ('target', 'pkm', 'user')}
        missing = []
        for path in SPEAKING:
            name = path[:-3].replace('/', '.')
            source = inspect.getsource(__import__(name, fromlist=['*']))
            for node in ast.walk(ast.parse(source)):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'emit'):
                    continue
                for keyword in node.keywords:
                    if keyword.arg not in ('actor', 'target') or keyword.value is None:
                        continue
                    if ast.get_source_segment(source, keyword.value) not in seats and \
                            'players' not in [k.arg for k in node.keywords]:
                        missing.append((path, node.lineno))
        self.assertEqual(missing, [])

    def test_the_logs_make_no_mark(self):
        """Neither log writes ``ability_revealed`` or ``loser``; the engine marks a Pokemon in one place
        of its own (where it is built) and at the door.  The mark is looked for in the code, as the attribute
        it is (read or written): the shape of the state in ``engine.turn`` names every attribute of a Pokemon
        in a string, this one among them."""
        for path in ('main.log', 'ai.neural.env'):
            stored = [target.attr for target in ast.walk(self._tree(path))
                      if isinstance(target, ast.Attribute) and isinstance(target.ctx, ast.Store)]
            self.assertNotIn('ability_revealed', stored, path)
            self.assertNotIn('loser', stored, path)
        marking = [path for path in flow_tests.ENGINE_FILES + ('engine/events.py',)
                   if any(isinstance(node, ast.Attribute) and node.attr == 'ability_revealed'
                          for node in ast.walk(self._tree(path[:-3].replace('/', '.'))))]
        self.assertEqual(marking, ['main/pokemon.py', 'engine/events.py'])


if __name__ == '__main__':
    unittest.main()


