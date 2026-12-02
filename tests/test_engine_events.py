"""An event is data, and a copy of a battle shares what its log keeps.

Run from the repository root::

    python -m unittest tests.test_engine_events -v

What they guard against: an event that carries a Pokemon or a player of the engine.  It used to, so
a log held the engine's objects (what it read of a Pokemon was what that Pokemon had become, not
what it was when the event was told), and a copy of a battle had to copy its log event by event,
the more the longer the battle had gone on.  ``engine.events.emit`` tells of a player as an
``EventSeat`` and of a Pokemon as an ``EventMon``: its seat, its place in the team and its name at
that moment (``AnEventIsData``).  A record is made once for every value and shared by every battle
of the process, by two dicts of values (``ARecordOnceAValue``).  What reads events reads the same
off a record as off the object, and the text of the battle log is the same (``WhatReadsEvents``).
Nothing changes an event once it is told (its record is immutable, and the logs only append), so a
copy shares the events, in lists of its own to add to, and does not copy them one by one
(``ACopySharesTheLog``).  The one log that keeps nothing of what it is told, the one of a simulated
battle, is handed the objects and makes no record (``ALogThatKeepsNothing``).  The shape of the code
holds it (``WrittenOnce``).
"""
import ast
import contextlib
import inspect
import io
import os
import sys
import threading
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.neural.encode import Memory, PLAIN                                                  # noqa: E402
from engine import events as events_mod                                                      # noqa: E402
from engine import turn as turn_mod                                                         # noqa: E402
from engine.events import EventMon, EventSeat, spoken_of                                     # noqa: E402
from engine.turn import TurnFlow                                                             # noqa: E402
from lib.const import logType                                                                # noqa: E402
from lib.read_team import parse_team_sheet                                                   # noqa: E402
import main.game as main_game                                                                # noqa: E402
from tests.test_engine_mold_breaker import _block, _team, quiet                              # noqa: E402
import tests.test_engine_report as door_tests                                                # noqa: E402
import tests.test_engine_turn as flow_tests                                                 # noqa: E402
from tests.test_smart_ai import _one_turn, _two_teams                                        # noqa: E402
import tools.equivalence as E                                                                # noqa: E402

MIMIKYU = _block('Mimikyu', 'Leftovers', 'Disguise', ['Play Rough', 'Protect', 'Splash', 'Shadow Claw'])
THE_DISGUISED = _team(MIMIKYU)
DATA = (EventMon, EventSeat, str, int, float, type(None))
# battles that end by themselves when every seat takes its first usable move (``tests/test_engine_turn.py``)
ENDING = (('SWEEPER', 'FODDER'), ('KICKER', 'WALL'), ('BOOMER', 'FODDER'), ('ROARER', 'FODDER'),
          ('BREAKER', 'ESCAPER'), ('TURNER', 'ESCAPER'))


def _walked(sheet_a, sheet_b, seed=1):
    """A battle played to its end on ``BattleEnv`` (the event log): the env."""
    return door_tests._to_the_end(flow_tests._battle(sheet_a, sheet_b, seed))


def _events(log):
    """Every event a log keeps: those of the turns that are over and those of the turn being
    played.  The event log keeps tuples, the battle log dicts."""
    if hasattr(log, 'turns'):                                   # the event log
        return [event for turn in log.turns for event in turn] + list(log.turn)
    return [event for turn in log.total_logs for event in turn] + list(log.log)   # the battle log


def _carried(event):
    """What one event tells of: its actor, its target and what it carries."""
    if isinstance(event, dict):
        return [event['actor'], event['target'], event['val']]
    return [event[0], event[2], event[3]]


def _told_of(events, pid, place):
    """The names the events tell of the Pokemon at seat ``pid``'s ``place`` as, in their order."""
    return [event[0].name for event in events
            if isinstance(event[0], EventMon) and (event[0].player.pid, event[0].pkm_id) == (pid, place)]


def _live(players, actor, target=None):
    """The two records of one event put back as the engine's objects (what a log used to keep)."""
    def who(record):
        if record is None:
            return None
        seat = players[record.player.pid] if isinstance(record, EventMon) else players[record.pid]
        return seat.pkms[record.pkm_id] if isinstance(record, EventMon) else seat
    return who(actor), who(target)


def _sources():
    """``(path, text)`` of every module of the engine, of the AI and of the tool."""
    for directory in ('main', 'engine', 'ai', 'lib', 'tools'):
        for base, _, files in os.walk(os.path.join(ROOT, directory)):
            for name in sorted(files):
                if name.endswith('.py'):
                    path = os.path.join(base, name)
                    with open(path, encoding='utf-8') as handle:
                        yield os.path.relpath(path, ROOT), handle.read()


class AnEventIsData(unittest.TestCase):
    """What the engine tells a log holds no object of the engine; a record says where and who, as
    of the moment it was told."""

    @quiet
    def test_the_event_log_holds_no_object_of_the_engine(self):
        told = 0
        for sheet_a, sheet_b in ENDING:
            env = _walked(getattr(flow_tests, sheet_a), getattr(flow_tests, sheet_b))
            self.assertTrue(env.flow.done, (sheet_a, sheet_b))
            events = _events(env.log)
            self.assertGreater(len(events), 40, (sheet_a, sheet_b, len(events)))
            for event in events:
                self.assertEqual(len(event), 5, event)
                for value in _carried(event):
                    self.assertIsInstance(value, DATA, (sheet_a, event))
            told += len(events)
        self.assertGreater(told, 1000, told)

    @quiet
    def test_the_battle_log_holds_no_object_of_the_engine(self):
        """The other log, on the engine's ``Game``: a battle to its end, Roar sending the foe's
        Pokemon out again and again, Explosion."""
        for sheet_a, sheet_b, turns in (('SWEEPER', 'FODDER', 8), ('BOOMER', 'FODDER', 8), ('ROARER', 'FODDER', 5)):
            game = _two_teams(getattr(flow_tests, sheet_a), getattr(flow_tests, sheet_b))
            for _ in range(turns):
                if _one_turn(game, {0: 0, 1: 0}):               # the battle is over
                    break
            events = _events(game.g.log)
            self.assertGreater(len(events), 25, (sheet_a, len(events)))
            for event in events:
                self.assertEqual(sorted(event), ['actor', 'event', 'logType', 'target', 'val'], event)
                for value in _carried(event):
                    self.assertIsInstance(value, DATA, (sheet_a, event))

    @quiet
    def test_a_pokemon_is_told_of_by_its_seat_its_place_and_its_name(self):
        env = door_tests._played()                              # Gyarados leads against six Magikarp
        told = [(event[0], event[1]) for event in _events(env.log) if event[1] == 'intimidate']
        gyarados = EventMon(EventSeat(0, env.players[0].name), 0, 'Gyarados')
        self.assertEqual(told, [(gyarados, 'intimidate')])
        self.assertEqual(spoken_of(env.players[0].pkms[0], env.players), gyarados)
        self.assertEqual(spoken_of(env.players[1]), EventSeat(1, env.players[1].name))

    @quiet
    def test_the_record_keeps_the_name_of_that_moment(self):
        """A Pokemon is renamed in a battle (here: the disguise of Mimikyu is bust by the first
        hit it takes).  An event keeps the name it was told with; what reads the log later reads
        that one, not what the Pokemon is called by then."""
        env = flow_tests._battle(THE_DISGUISED, flow_tests.SWEEPER)
        flow_tests._reach(env.flow, flow_tests.Plan({}), flow_tests.TURN, 1)     # one turn is over
        names = _told_of(_events(env.log), 0, 0)
        self.assertEqual(env.players[0].pkms[0].name, 'Mimikyu-Busted')          # what it is called now
        self.assertGreaterEqual(len(names), 2)                                    # Disguise, and its breaking
        self.assertEqual(set(names), {'Mimikyu'})                                 # and the events say Mimikyu
        flow_tests._submit(env.flow, flow_tests.Plan({}))                         # one turn more
        names = _told_of(_events(env.log), 0, 0)
        self.assertEqual(names[-1], 'Mimikyu-Busted')
        self.assertEqual(names, sorted(names, key=lambda name: name != 'Mimikyu'))   # Mimikyu first, then the
        self.assertGreaterEqual(names.count('Mimikyu-Busted'), 1)                 # bust one: never back

    @quiet
    def test_the_record_of_a_copy_is_the_battle_s(self):
        """What the copy's log holds is what the battle's does: the same records."""
        env = flow_tests._battle(flow_tests.TURNER, flow_tests.ESCAPER)
        flow_tests._reach(env.flow, flow_tests.Plan({}), flow_tests.TURN, 2)
        other = env.flow.clone()
        self.assertEqual(_events(other.log), _events(env.log))
        self.assertIs(_events(other.log)[0], _events(env.log)[0])


def _stand_in(pid, name, place=None):
    """What the door reads of a player (``pid``, ``name``) or of a Pokemon (``pid``, ``pkm_id``, ``name``),
    without a battle around it."""
    return SimpleNamespace(pid=pid, name=name, pkm_id=place)


_THE_SEAT = [SimpleNamespace(pid=0, name='the seat'), None]      # the seats a stand-in Pokemon is told of with


class ARecordOnceAValue(unittest.TestCase):
    """A record is made once for every value (a seat, a place in the team, a name): every event that tells
    of the same Pokemon under the same name holds one record.  ``spoken_of`` keeps them in two dicts of
    the module, bounded, that hold values only and are shared by every battle of the process.  (Making two
    records for every event that tells of a Pokemon cost the engine without interface or text about six
    per cent; this gives most of it back.)"""

    @quiet
    def test_events_that_tell_of_one_pokemon_hold_one_record(self):
        env = door_tests._played()                              # Gyarados leads against six Magikarp
        told = [event[0] for event in _events(env.log)
                if isinstance(event[0], EventMon) and event[0].player.pid == 0]
        self.assertGreater(len(told), 3, len(told))
        self.assertTrue(all(record is told[0] for record in told))
        self.assertIs(spoken_of(env.players[0].pkms[0], env.players), told[0])

    @quiet
    def test_a_renamed_pokemon_is_told_of_by_another_record(self):
        """The disguise of Mimikyu is bust in the first turn (the engine renames it).  The events told
        before hold the record of the name it had and the ones told after another; the Mimikyu of a new
        battle, not renamed yet, is told of by the first again."""
        env = flow_tests._battle(THE_DISGUISED, flow_tests.SWEEPER)
        first = spoken_of(env.players[0].pkms[0], env.players)
        flow_tests._reach(env.flow, flow_tests.Plan({}), flow_tests.TURN, 1)     # one turn is over
        bust = spoken_of(env.players[0].pkms[0], env.players)
        self.assertEqual([record.name for record in (first, bust)], ['Mimikyu', 'Mimikyu-Busted'])
        self.assertIsNot(bust, first)
        told = [event[0] for event in _events(env.log)
                if isinstance(event[0], EventMon) and event[0].player.pid == 0]
        self.assertGreaterEqual(len(told), 2, len(told))
        self.assertTrue(all(record is (bust if record.name == 'Mimikyu-Busted' else first) for record in told))
        other = flow_tests._battle(THE_DISGUISED, flow_tests.SWEEPER)
        self.assertIs(spoken_of(other.players[0].pkms[0], other.players), first)

    @quiet
    def test_two_copies_renamed_apart_are_told_of_apart(self):
        """Two copies of a battle rename their Pokemon apart (here by hand, as the engine does on a Mega
        Evolution): each is told of by a record of its own, and the battle by the one of its own name."""
        env = flow_tests._battle(flow_tests.TURNER, flow_tests.SWEEPER)
        flow_tests._reach(env.flow, flow_tests.Plan({}), flow_tests.TURN, 2)
        mine, yours = env.flow.clone(), env.flow.clone()
        for flow, name in ((mine, 'Crobat-One'), (yours, 'Crobat-Two')):
            flow.players[0].pkms[0].name = name
        original = spoken_of(env.flow.players[0].pkms[0], env.flow.players)
        self.assertEqual(original.name, 'Crobat')
        one, two = spoken_of(mine.players[0].pkms[0], mine.players), spoken_of(yours.players[0].pkms[0], yours.players)
        self.assertEqual([record.name for record in (one, two)], ['Crobat-One', 'Crobat-Two'])
        self.assertEqual(len(set(map(id, (original, one, two)))), 3)
        self.assertTrue(all(record.player is original.player for record in (one, two)))   # one seat, one record
        mine.players[0].pkms[0].name = 'Crobat'
        self.assertIs(spoken_of(mine.players[0].pkms[0], mine.players), original)                  # the name is back, so is the record

    @quiet
    def test_what_tells_two_records_apart(self):
        """The dicts are the module's: two battles whose players are called alike are told of by the same
        records.  What tells records apart is the seat, the place in the team and the name: six alike
        Pokemon are six records, and two players called alike are two."""
        envs = [door_tests._played(), door_tests._played()]
        self.assertIs(spoken_of(envs[1].players[0].pkms[0], envs[1].players), spoken_of(envs[0].players[0].pkms[0], envs[0].players))
        self.assertIs(spoken_of(envs[1].players[0]), spoken_of(envs[0].players[0]))
        records = [spoken_of(pkm, envs[0].players) for pkm in envs[0].players[1].pkms]
        self.assertEqual([record.pkm_id for record in records], [0, 1, 2, 3, 4, 5])
        self.assertEqual(len(set(map(id, records))), 6)
        game = _two_teams(door_tests.THE_FODDER, door_tests.THE_FODDER).g
        game.players[1].name = game.players[0].name
        self.assertIsNot(spoken_of(game.players[0]), spoken_of(game.players[1]))
        self.assertIsNot(spoken_of(game.players[0].pkms[0], game.players), spoken_of(game.players[1].pkms[0], game.players))

    def test_each_dict_is_emptied_when_it_is_full(self):
        seats, records, limit = events_mod._SEATS, events_mod._RECORDS, events_mod._LIMIT
        saved_seats, saved_records = dict(seats), dict(records)
        ways = ((seats, lambda i: EventSeat(0, 'player %d' % i)),
                (records, lambda i: EventMon(EventSeat(0, 'the seat'), i % 6, 'mon %d' % i)))

        def told(cache, i):
            """What the door tells of the ``i``-th stand-in: a player on the way of the seats, a Pokemon of
            one seat on the way of the records."""
            if cache is records:
                return spoken_of(_stand_in(0, 'mon %d' % i, i % 6), _THE_SEAT)
            return spoken_of(_stand_in(0, 'player %d' % i))

        try:
            for cache, expected in ways:
                cache.clear()
                first = told(cache, 0)
                for i in range(1, limit):
                    told(cache, i)
                self.assertEqual(len(cache), limit)                  # full, and nothing emptied yet
                self.assertIs(told(cache, 0), first)
                beyond = told(cache, limit)                          # one more: the dict starts over
                self.assertEqual((len(cache), beyond), (1, expected(limit)))
                self.assertIs(told(cache, limit), beyond)            # made once
                self.assertIsNot(told(cache, 0), first)              # the first went with the emptying ...
                self.assertEqual(told(cache, 0), first)              # ... and was made again, the same
        finally:
            seats.clear()
            seats.update(saved_seats)
            records.clear()
            records.update(saved_records)
        self.assertEqual((len(seats), len(records)), (len(saved_seats), len(saved_records)))   # as they were

    def test_the_dicts_hold_no_object_of_the_engine(self):
        """Values only: numbers and strings in the keys, a record in each value.  (A Pokemon or a player kept
        here would live as long as the process, and every battle would be handed it.)"""
        door_tests._played()

        def plain(value):
            return type(value) in (int, str) or isinstance(value, tuple) and all(plain(item) for item in value)

        for cache, kind, fields in ((events_mod._SEATS, EventSeat, lambda r: (r.pid, r.name)),
                                    (events_mod._RECORDS, EventMon,
                                     lambda r: (r.player.pid, r.player.name, r.pkm_id, r.name))):
            self.assertTrue(cache)
            for key, record in cache.items():
                self.assertTrue(plain(key) and type(record) is kind and plain(fields(record)), (key, record))

    def test_battles_told_of_in_six_threads_at_once(self):
        """The server plays several games at once, one in a thread, and they share the two dicts.  The six
        battles that end by themselves are played twice: all at once, in six threads, and one after another
        (a battle on ``BattleEnv`` is the same wherever it is played).  What their logs hold is the same."""
        at_once = [flow_tests._battle(getattr(flow_tests, sheet_a), getattr(flow_tests, sheet_b))
                   for sheet_a, sheet_b in ENDING]
        faults = []

        def play(env):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    door_tests._to_the_end(env)
            except BaseException as fault:                      # the test's own report, not the thread's
                faults.append(fault)

        threads = [threading.Thread(target=play, args=(env,)) for env in at_once]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(faults, [])
        for (sheet_a, sheet_b), env in zip(ENDING, at_once):
            alone = _walked(getattr(flow_tests, sheet_a), getattr(flow_tests, sheet_b))
            self.assertTrue(env.flow.done, (sheet_a, sheet_b))
            self.assertEqual(_events(env.log), _events(alone.log), (sheet_a, sheet_b))


class WhatReadsEvents(unittest.TestCase):
    """What reads what a log keeps reads a record as it read the object: the memory of the neural
    player, the text of the battle log, and the equivalence tool."""

    @quiet
    def test_what_reads_events_reads_the_record(self):
        env = door_tests._played()
        events = door_tests.since(env.log, (0, 0))[0]
        as_records, as_objects = Memory(0), Memory(0)
        as_records.feed(events)
        as_objects.feed([(actor,) + event[1:2] + (target,) + event[3:] for event in events
                        for actor, target in [_live(env.players, event[0], event[2])]])
        self.assertEqual(vars(as_records), vars(as_objects))
        self.assertEqual((as_records.rounds, as_records.last), (len(env.log.turns) - 1, [PLAIN, PLAIN]))   # it read

    @quiet
    def test_the_text_is_made_of_the_record(self):
        game = _two_teams(door_tests.THE_LEADERS, door_tests.THE_FODDER)
        for _ in range(3):
            _one_turn(game, {0: 0, 1: 0})
        g = game.g
        lines = [line.strip() for line in g.log.log_text]
        satoshi = g.players[0].name
        self.assertIn('[%s \'s Gyarados \'s intimidate]' % satoshi, lines)
        self.assertIn('%s \'s Gyarados used Waterfall!' % satoshi, lines)
        self.assertIn('%s sent out Gyarados!' % satoshi, lines)
        for event in _events(g.log):                                # every event has its text (none is left as it is)
            text = g.log.translate(event)
            self.assertTrue(text is None or isinstance(text, str), (event, text))

    @quiet
    def test_the_text_of_a_pokemon_that_was_renamed_names_it_as_it_was_then(self):
        game = _two_teams(THE_DISGUISED, flow_tests.SWEEPER)
        _one_turn(game, {0: 0, 1: 0})                               # Play Rough; Earthquake busts the disguise
        g = game.g
        satoshi = g.players[0].name
        self.assertEqual(g.players[0].get_pivot().name, 'Mimikyu-Busted')
        lines = [line.strip() for line in g.log.log_text]
        self.assertIn('[%s \'s Mimikyu \'s Disguise]' % satoshi, lines)
        self.assertIn('%s \'s Mimikyu used Play Rough!' % satoshi, lines)
        _one_turn(game, {0: 0, 1: 0})
        self.assertIn('%s \'s Mimikyu-Busted used Play Rough!' % satoshi,
                      [line.strip() for line in g.log.log_text])

    @quiet
    def test_the_tool_freezes_the_record_as_it_froze_the_object(self):
        env = _walked(flow_tests.TURNER, flow_tests.ESCAPER)
        seen = 0
        for event in _events(env.log):
            for record in (event[0], event[2]):
                if isinstance(record, EventMon):
                    live = env.players[record.player.pid].pkms[record.pkm_id]
                    self.assertEqual(E.normalize(record), {'$mon': [record.player.pid, record.pkm_id, record.name]})
                    self.assertEqual(E.normalize(record), E.normalize(live))
                    seen += 1
                elif isinstance(record, EventSeat):
                    self.assertEqual(E.normalize(record), E.normalize(env.players[record.pid]))
        self.assertGreater(seen, 300, seen)

    @quiet
    def test_the_target_of_an_event_is_told_of_as_a_record_too(self):
        """Few events are done to a Pokemon (Pain Split here): the target is told of as a record, and the
        line of the battle log names its seat.  (The battles the other tests play to their end have no
        such event.)"""
        splitter = _block('Gyarados', 'Leftovers', 'Intimidate', ['Pain Split', 'Protect', 'Splash', 'Rest'])
        game = _two_teams(_team(splitter), door_tests.THE_FODDER)
        g = game.g
        _one_turn(game, {0: 0, 1: 0})                               # Pain Split; Splash
        satoshi, bjk = g.players[0].name, g.players[1].name
        told = [event for event in _events(g.log) if event['event'] == 'painsplit']
        self.assertEqual([(event['actor'], event['target']) for event in told], [
            (EventMon(EventSeat(0, satoshi), 0, 'Gyarados'), EventMon(EventSeat(1, bjk), 0, 'Magikarp'))])
        self.assertIn("%s 's Gyarados split the pain with %s 's Magikarp!" % (satoshi, bjk),
                      [line.strip() for line in g.log.log_text])

    @quiet
    def test_the_text_of_an_event_that_names_its_target_names_its_seat_too(self):
        """Nine events make their line with the name of the Pokemon they are done to (Knock Off, Transform,
        the swaps, Pain Split, a substitute that stands a lowering).  The battle log knows the target
        as the record of a Pokemon, and names its seat as it always did."""
        g = _two_teams(door_tests.THE_LEADERS, door_tests.THE_FODDER).g
        gyarados, karp = g.players[0].pkms[0], g.players[1].pkms[0]
        satoshi, bjk = g.players[0].name, g.players[1].name
        lines = (('+substitute_block', 'Atk', "'s substitute prevented %s 's Magikarp's Atk from being lowered!"),
                 ('transform', None, "transformed into %s 's Magikarp!"),
                 ('knockoff', 'Leftovers', "knocked off %s 's Magikarp's Leftovers!"),
                 ('trick', None, "switched its item with %s 's Magikarp!"),
                 ('heartswap', None, "swapped its stat changes with %s 's Magikarp!"),
                 ('powerswap', None, "swapped its Atk. and Spa. stat changes with %s 's Magikarp!"),
                 ('guardswap', None, "swapped its Def. and Spd. stat changes with %s 's Magikarp!"),
                 ('speedswap', None, "swapped its Spd. stat with %s 's Magikarp!"),
                 ('painsplit', None, "split the pain with %s 's Magikarp!"))
        for event, val, text in lines:
            line = g.log.translate({'actor': spoken_of(gyarados, g.players), 'event': event, 'target': spoken_of(karp, g.players),
                                    'val': val or 0, 'logType': logType.common})
            self.assertEqual(line.strip(), ("%s 's Gyarados " % satoshi + text % bjk).strip(), event)


class ACopySharesTheLog(unittest.TestCase):
    """What a copy shares with the battle: the definitions of the data and every event the log was
    told.  The lists the log adds to are the copy's own."""

    @quiet
    def test_the_event_log_of_a_copy(self):
        env = flow_tests._battle(flow_tests.TURNER, flow_tests.FODDER)
        flow = env.flow
        flow_tests._reach(flow, flow_tests.Plan({}), flow_tests.TURN, 3)     # four rounds are open: three are over
        mine, its = flow.log, flow.clone().log
        self.assertEqual(len(mine.turns), 4)                                # the leads' events and three turns
        for event in _events(mine):                                         # every event is the battle's own object
            self.assertIn(id(event), [id(told) for told in _events(its)])
        self.assertIsNot(its.turns, mine.turns)                            # in lists of the copy's own ...
        self.assertTrue(all(a is b for a, b in zip(its.turns, mine.turns)))  # ... of the battle's turns
        self.assertIsNot(its.turn, mine.turn)
        self.assertEqual((len(its.turn), len(its.turns)), (len(mine.turn), len(mine.turns)))

    @quiet
    def test_the_battle_log_of_a_copy(self):
        """The log of the threaded game archives every turn when the next one opens."""
        game = main_game.Game(mode='test', ai_level='random')   # the players' threads are never started
        game.log.set_latency(0)
        for player, text in zip(game.players, (door_tests.THE_LEADERS, door_tests.THE_FODDER)):
            player.load_team(parse_team_sheet(text))
            for pkm in player.pkms:
                pkm.calc_stat(game.env)
        game.log.reset(game.players)
        flow = TurnFlow(game, game.env, game.players)
        flow.begin()
        flow_tests._reach(flow, flow_tests.Plan({}), flow_tests.TURN, 2)     # the leads and two turns are over
        self.assertEqual(len(game.log.total_logs), 4)
        its = flow.clone().log
        kept = [name for name in turn_mod.KEPT_BY_A_LOG if name in vars(game.log)]
        self.assertEqual(kept, ['total_logs', 'total_log_texts', 'log_text', 'log'])
        for name in kept:                                        # a list of the copy's own ...
            self.assertIsNot(getattr(its, name), getattr(game.log, name), name)
        for name in ('total_logs', 'total_log_texts'):          # ... of the lists of the battle
            self.assertTrue(all(a is b for a, b in zip(getattr(its, name), getattr(game.log, name))), name)
        self.assertTrue(all(a is b for a, b in zip(its.log, game.log.log)))      # and of the battle's events
        self.assertEqual((len(its.log), len(its.total_logs)), (len(game.log.log), len(game.log.total_logs)))

    @quiet
    def test_what_the_copy_adds_is_its_own(self):
        env = flow_tests._battle(flow_tests.TURNER, flow_tests.FODDER)
        flow = env.flow
        flow_tests._reach(flow, flow_tests.Plan({}), flow_tests.TURN, 2)
        other = flow.clone()
        mine, over = list(flow.log.turn), len(flow.log.turns)
        flow_tests._reach(other, flow_tests.Plan({}), flow_tests.TURN, 1)    # the copy plays a turn of its own
        self.assertEqual((len(flow.log.turns), flow.log.turn), (over, mine))   # the battle's log is as it was
        self.assertEqual(len(other.log.turns), over + 1)                     # the copy's has the turn it played
        self.assertTrue(all(a is b for a, b in zip(other.log.turns, flow.log.turns)))
        flow_tests._reach(flow, flow_tests.Plan({}), flow_tests.TURN, 1)     # the battle plays the same turn
        self.assertEqual(len(flow.log.turns), over + 1)
        self.assertIsNot(flow.log.turns[over], other.log.turns[over])        # each in a list of its own
        self.assertEqual(flow.log.turns[over], other.log.turns[over])

    @quiet
    def test_a_copy_does_not_copy_the_log_event_by_event(self):
        """The work a copy does through ``_copy_data`` is the battle, not the length of its log: a copy
        made when the log holds 400 events walks as many values as one made when it holds three (it
        used to walk three times as many).  The lists of the log are copied still, one pointer each
        (``list(...)`` in ``clone``): that grows with the number of turns, not with the events, and
        is not what is counted here."""
        env = flow_tests._battle(flow_tests.FODDER, flow_tests.FODDER)      # Splash: the battle lasts
        flow = env.flow
        calls = []
        real = turn_mod._copy_data

        def counting(value, memo):
            calls.append(1)
            return real(value, memo)

        turn_mod._copy_data = counting
        try:
            flow_tests._reach(flow, flow_tests.Plan({}), flow_tests.TURN, 1)   # round 2: a short log
            flow.clone()
            early, kept_early = len(calls), len(_events(flow.log))
            calls.clear()
            flow_tests._reach(flow, flow_tests.Plan({}), flow_tests.TURN, 72)  # round 73
            flow.clone()
            late, kept_late = len(calls), len(_events(flow.log))
        finally:
            turn_mod._copy_data = real
        self.assertGreater(kept_late, kept_early * 50, (kept_early, kept_late))   # the log did grow
        self.assertLessEqual(late, early * 1.1, (early, late))


class ALogThatKeepsNothing(unittest.TestCase):
    """The log of a simulated battle keeps nothing of what it is told (``NullLog``).  It is handed
    the engine's objects then, not records made to be thrown away: the strategy AI simulates
    thousands of turns a second, and making a record of every event of a simulated turn cost
    about four per cent of the turn while this batch was made."""

    @quiet
    def test_a_simulated_turn_makes_no_record(self):
        g = _two_teams(_team(door_tests.SWEEPER), door_tests.THE_FODDER).g
        made = []
        real = events_mod.spoken_of
        events_mod.spoken_of = lambda x, players=None: made.append(x) or real(x, players)
        told = []

        def add(**event):
            told.append(event)

        try:
            with door_tests.Sandbox() as box:
                sim, field, (me, foe) = door_tests._simulation(g, box)
                sim.log.add = add
                play = door_tests.play_turn
                play(sim, field, [me, foe], [door_tests._first_move(me), door_tests._first_move(foe)])
        finally:
            events_mod.spoken_of = real
        self.assertGreater(len(told), 3, told)                         # the turn told its events ...
        self.assertEqual(made, [])                                      # ... and no record was made for them
        self.assertEqual(vars(sim.log), {'add': add})                   # ... and the log keeps nothing but that counter


class WrittenOnce(unittest.TestCase):
    """What the shape of the code promises."""

    def test_the_battle_log_knows_no_class_of_the_engine(self):
        """``main/log.py`` neither imports nor names ``Pokemon`` or ``Player``: what it makes the
        text of an event with is the record (``EventMon``), and nothing else of the engine."""
        tree = ast.parse(inspect.getsource(__import__('main.log', fromlist=['*'])))
        named = set(alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names)
        named |= set(node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom))
        named |= set(node.id for node in ast.walk(tree) if isinstance(node, ast.Name))
        named |= set(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute))
        self.assertTrue(named.isdisjoint({'Pokemon', 'Player', 'main.pokemon', 'main.player'}), named)

    def test_the_records_are_made_at_the_door_only(self):
        """``engine.events`` is the only module that makes a record: the objects of the engine
        become data where it tells a log what happened, and nowhere else."""
        made = [path for path, text in _sources() if 'EventMon(' in text or 'EventSeat(' in text]
        self.assertEqual(made, ['engine/events.py'])

    def test_only_the_log_of_a_simulation_keeps_nothing(self):
        """``keeps_events`` is assigned in one module only, and to false there: the log of a
        simulated battle.  Every other log is told of records (the attribute is looked up with a
        default of true), so a new log cannot be handed the engine's objects by forgetting the
        attribute."""
        set_to = dict((path, [ast.unparse(node.value) for node in ast.walk(ast.parse(text))
                              if isinstance(node, ast.Assign)
                              for target in node.targets if isinstance(target, ast.Name)
                              and target.id == 'keeps_events'])
                      for path, text in _sources() if 'keeps_events' in text)
        set_to = dict((path, values) for path, values in set_to.items() if values)
        self.assertEqual(set_to, {'ai/smart_ai/sim.py': ['False']})


if __name__ == '__main__':
    unittest.main()
