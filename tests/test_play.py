# -*- coding: utf-8 -*-
"""The play queue of a seat (``session/play.py``): stage 4 of the refactor, batch 4j -- the pauses and the wait for
the animation left the engine's call path (``BattleLog``), the engine plays a step in one go, and the seat is shown
what it was told at its own pace.

* the queue with a clock of its own: a line and the next one a pace later; a beat waited for until the seat says it
  showed it, and not past its own length and the grace; an ask shown in its turn and shown together with what is
  queued behind it; the limit and what is shown together past it; ``drain``, ``beats``, ``clear``, ``close``;
* ``Ticker``, the thread that calls what is due where no event loop of a window runs;
* the mailbox: an answer counts from the moment the seat was shown the ask;
* a battle on this machine with a seat played by a queue: the engine goes ahead while the seat shows nothing, the
  answer counts from the ask shown, and a give-up while the seat still holds a step shows the rest at once.

The expectations here were written from what ``~/workspace/pbe_stage4j/tools/probe_play_4j.py`` and
``probe_session_4j.py`` printed before the tests were written.
"""

import contextlib
import copy
import os
import random
import sys
import threading
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import main.game as main_game  # noqa: E402
import session.match as match  # noqa: E402
from lib.const import Signal  # noqa: E402
from session import SURRENDER  # noqa: E402
from session.human import Mailbox  # noqa: E402
from session.play import GRACE, LATENCY, LIMIT, PlayQueue, Ticker  # noqa: E402
from tests.test_engine_turn import FODDER  # noqa: E402

LEAD, MOVE, END = Signal.Switch, Signal.Move, Signal.End
SWITCH, COMMON = 3, 0                        # ActionType.Switch, ActionType.Common


class Clock(object):
    """``later`` for a play queue of a test: what is asked for is kept, and ``tick`` calls the oldest of it that is
    still asked for (what was asked for before the queue moved on carries an old token and is not run).  The clock
    counts the seconds the queue asked for."""

    def __init__(self):
        self.jobs, self.now, self.waits = [], 0.0, []

    def later(self, seconds, run):
        self.jobs.append((seconds, run))

    def tick(self, queue):
        while self.jobs:
            seconds, run = self.jobs.pop(0)
            if run.token != queue.token:
                continue
            self.now += seconds
            self.waits.append(seconds)
            run()
            return seconds
        return None


def played(limit=LIMIT, latency=LATENCY):
    """``(queue, clock, shown)``: a play queue whose seat keeps what it was shown and when (the clock's seconds)."""
    shown, clock = [], Clock()

    def show(held):
        shown.append((list(held), round(clock.now, 2)))
    return PlayQueue(show, clock.later, latency=latency, limit=limit, grace=GRACE), clock, shown


def lines(shown):
    return [text for held, _ in shown for text in held]


class PlayQueueTests(unittest.TestCase):
    """The queue: what is shown when."""

    def test_a_line_is_shown_and_the_next_one_a_pace_later(self):
        queue, clock, shown = played()
        for text in ('a', 'b', 'c'):
            queue.put(text)
        self.assertEqual((queue.waiting, queue.on_show, len(clock.jobs)), (3, None, 1))   # nothing shown before the clock
        queue.put('ASK', asked=True)
        self.assertEqual((queue.waiting, queue.on_show), (4, None))
        ticks = []
        while clock.tick(queue) is not None:
            ticks.append((lines(shown)[-1], shown[-1][1], queue.waiting, queue.on_show))
        self.assertEqual(ticks, [('a', 0.0, 3, ['a']), ('b', 0.2, 2, ['b']), ('c', 0.4, 1, ['c']), ('ASK', 0.6, 0, None)])
        self.assertEqual(clock.waits, [0, 0.2, 0.2, 0.2])
        clock.tick(queue)
        self.assertIsNone(queue.on_show)                    # the ask shown, the queue is free: nothing is waited for

    def test_the_pace_of_one_entry_may_be_its_own(self):
        queue, clock, shown = played()
        queue.put('a line of the server', pace=0)
        queue.put('another')
        clock.tick(queue)
        clock.tick(queue)
        self.assertEqual(shown, [(['a line of the server'], 0.0), (['another'], 0.0)])

    def test_a_beat_is_waited_for_until_the_seat_says_it_showed_it(self):
        queue, clock, shown = played()
        queue.put('BEAT', beat=2.5)
        self.assertEqual(clock.tick(queue), 0)
        self.assertEqual((queue.on_show, [seconds for seconds, _ in clock.jobs]), (['BEAT'], [2.5 + GRACE]))
        queue.put('next')
        queue.put('later')
        self.assertEqual(queue.waiting, 2)
        queue.shown()                                       # the seat says it now: the next one is shown at once
        stale = [run for _, run in clock.jobs if run.token != queue.token]
        self.assertEqual((len(stale), [(seconds, run.token == queue.token) for seconds, run in clock.jobs]),
                         (1, [(2.5 + GRACE, False), (0, True)]))       # the beat's time is still asked for, stale
        self.assertEqual(clock.tick(queue), 0)
        self.assertEqual((shown[-1], queue.waiting, queue.on_show), ((['next'], 0.0), 1, ['next']))
        stale[0]()              # the time of the beat comes while a line is on show and one is held: nothing comes of it
        self.assertEqual((len(shown), queue.on_show, queue.waiting), (2, ['next'], 1))
        self.assertEqual((clock.tick(queue), shown[-1]), (0.2, (['later'], 0.2)))     # each line its own pace
        queue.shown()                                       # nothing is on show to be waited for: nothing comes of it

    def test_a_beat_the_seat_never_says_it_showed_is_not_waited_for_past_its_time(self):
        queue, clock, shown = played()
        queue.put('BEAT', beat=2.5)
        clock.tick(queue)
        queue.put('next')
        self.assertEqual(clock.tick(queue), 2.5 + GRACE)    # the beat's own length and the moment more
        self.assertEqual(shown[-1], (['next'], 3.5))
        self.assertEqual((clock.tick(queue), len(shown), queue.on_show), (0.2, 2, None))   # the pace of that line, nothing more
        self.assertIsNone(clock.tick(queue))

    def test_an_ask_with_something_behind_it_is_shown_with_it(self):
        """The engine does not wait for the answer: an ask with something behind it was not answered -- the game was
        given up, aborted or ended.  The buttons of a window light and lock in one event."""
        queue, clock, shown = played()
        queue.put('line')
        queue.put('ASK', asked=True)
        queue.put('BJK surrendered!')
        queue.put('END', asked=True)
        waits, at = [], []
        while clock.tick(queue) is not None:
            waits.append(clock.waits[-1])
            at.append((lines(shown)[-1], shown[-1][1]))
        self.assertEqual(at, [('line', 0.0), ('ASK', 0.2), ('BJK surrendered!', 0.2), ('END', 0.4)])
        self.assertEqual(waits, [0, 0.2, 0, 0.2])

    def test_an_ask_with_nothing_behind_it_leaves_the_queue_free(self):
        queue, clock, shown = played()
        queue.put('ASK', asked=True)
        clock.tick(queue)
        self.assertEqual((shown, clock.jobs, queue.on_show), ([(['ASK'], 0.0)], [], None))
        queue.put('the answer\'s first line')
        self.assertEqual(clock.tick(queue), 0)              # shown as it comes, not a pace after the ask
        self.assertEqual(shown[-1], (["the answer's first line"], 0.0))

    def test_what_is_told_while_an_ask_is_shown_is_shown_after_it(self):
        """The seat answers in the moment the ask is shown (a thread of the battle tells the step's first line while
        the host shows the ask): it is shown then, and nothing is left standing in the queue."""
        seen = []
        queue, clock, shown = played()

        def show(held):
            seen.append(list(held))
            if held == ['ASK']:
                queue.put('the first line of the step')
        queue._show = show
        queue.put('ASK', asked=True)
        self.assertEqual(clock.tick(queue), 0)
        self.assertEqual((queue.waiting, queue.on_show, [seconds for seconds, _ in clock.jobs], clock.waits), (1, None, [0], [0]))
        self.assertEqual(clock.tick(queue), 0)
        self.assertEqual((seen, queue.on_show, len(clock.jobs), clock.waits),
                         ([['ASK'], ['the first line of the step']], ['the first line of the step'], 1, [0, 0]))

    def test_over_the_limit_what_waits_is_shown_together(self):
        queue, clock, shown = played(limit=4)
        waiting = []
        for text in ('1', '2', '3', '4', '5', '6'):
            queue.put(text)
            waiting.append(queue.waiting)
        self.assertEqual(waiting, [1, 2, 3, 4, 1, 2])        # past the limit the five are one entry
        clock.tick(queue)
        self.assertEqual(shown[-1], (['1', '2', '3', '4', '5'], 0.0))
        clock.tick(queue)
        self.assertEqual(shown[-1], (['6'], 0.2))

    def test_an_ask_is_never_put_with_others_and_no_line_is_lost(self):
        queue, clock, shown = played(limit=4)
        waiting = []
        for text, asked in (('1', False), ('2', False), ('ASK', True), ('surrendered', False), ('END', True)):
            queue.put(text, asked=asked)
            waiting.append(queue.waiting)
        self.assertEqual(waiting, [1, 2, 3, 4, 4])           # the two lines before the ask became one entry
        while clock.tick(queue) is not None:
            pass
        self.assertEqual([(held, at) for held, at in shown],
                         [(['1', '2'], 0.0), (['ASK'], 0.2), (['surrendered'], 0.2), (['END'], 0.4)])

    def test_asks_one_behind_the_other_go_over_the_limit_rather_than_be_dropped(self):
        queue, clock, shown = played(limit=2)
        for text in ('ASK', 'END', 'one more'):
            queue.put(text, asked=True)
        self.assertEqual(queue.waiting, 3)                   # nothing can be put together: all are kept
        self.assertEqual(clock.waits, [])
        while clock.tick(queue) is not None:
            pass
        self.assertEqual(lines(shown), ['ASK', 'END', 'one more'])
        self.assertEqual(clock.waits, [0, 0, 0])             # each has something behind it: shown together with it

    def test_a_beat_past_the_limit_is_not_waited_for(self):
        queue, clock, shown = played(limit=2)
        for text in ('beat 1', 'beat 2', 'beat 3'):
            queue.put(text, beat=30.0)
        self.assertEqual((queue.waiting, clock.tick(queue)), (1, 0))
        self.assertEqual(shown[-1], (['beat 1', 'beat 2', 'beat 3'], 0.0))
        self.assertEqual((clock.tick(queue), clock.waits), (0.2, [0, 0.2]))   # no animation: the pace of a line
        self.assertIsNone(queue.on_show)

    def test_a_beat_behind_an_ask_is_shown_with_it(self):
        queue, clock, shown = played()
        queue.put('ASK', asked=True)
        queue.put('beat', beat=30.0)
        queue.put('END', asked=True)
        clock.tick(queue)
        self.assertEqual((shown[-1], [seconds for seconds, _ in clock.jobs]), ((['ASK'], 0.0), [0]))

    def test_drain_shows_what_is_held_as_one_thing_now(self):
        queue, clock, shown = played()
        queue.put('line 1')
        clock.tick(queue)
        for text in ('line 2', 'line 3', 'BJK surrendered!'):
            queue.put(text)
        queue.drain()
        self.assertEqual((queue.waiting, sorted(seconds for seconds, _ in clock.jobs)), (1, [0, 0.2]))
        self.assertEqual(clock.tick(queue), 0)               # the time of line 1 is not waited for
        self.assertEqual(shown[-1], (['line 2', 'line 3', 'BJK surrendered!'], 0.0))
        self.assertEqual((clock.tick(queue), len(shown), queue.on_show), (0.2, 2, None))   # the pace of the last of them, nothing more
        self.assertIsNone(clock.tick(queue))
        queue.drain()                                       # nothing is held: nothing comes of it
        self.assertIsNone(clock.tick(queue))

    def test_drain_does_not_wait_for_the_beat_on_show(self):
        queue, clock, shown = played()
        queue.put('BEAT', beat=30.0)
        clock.tick(queue)
        queue.put('BJK surrendered!')
        queue.put('END', asked=True)
        queue.drain()
        self.assertEqual((queue.on_show, clock.tick(queue)), (None, 0))
        self.assertEqual(shown[-1], (['BJK surrendered!', 'END'], 0.0))

    def test_the_animations_go_off_while_a_beat_is_on_show(self):
        """The window cut the beat short and will not say it showed it: the queue does not wait for it."""
        queue, clock, shown = played()
        queue.put('BEAT', beat=30.0)
        clock.tick(queue)
        queue.beats(False)
        self.assertEqual((queue.on_show, [seconds for seconds, _ in clock.jobs]), (None, [30.0 + GRACE]))   # left to grow stale
        queue.put('BEAT again', beat=30.0)                  # told before the change-over reached the game
        self.assertEqual(clock.tick(queue), 0)
        self.assertEqual(shown[-1], (['BEAT again'], 0.0))
        clock.tick(queue)
        self.assertEqual(clock.waits[-1], 0.2)              # shown like a line: not waited for
        queue.beats(True)                                   # nothing on show: nothing comes of it

    def test_what_is_asked_for_before_the_queue_was_cleared_is_not_run(self):
        queue, clock, shown = played()
        queue.put('old 1')
        clock.tick(queue)
        asked = [run for _, run in clock.jobs][0]
        queue.put('old 2')
        queue.clear()
        self.assertEqual((queue.waiting, queue.on_show), (0, None))
        asked()
        self.assertEqual(lines(shown), ['old 1'])
        queue.put('new 1')
        self.assertEqual(clock.tick(queue), 0)
        self.assertEqual(shown[-1], (['new 1'], 0.0))

    def test_a_closed_queue_takes_nothing(self):
        queue, clock, shown = played()
        queue.put('a line')
        clock.tick(queue)
        queue.close()
        self.assertEqual((queue.put('never'), queue.waiting, queue.on_show, [seconds for seconds, _ in clock.jobs]),
                         (False, 0, None, [0.2]))            # the line's job is still with the clock, stale
        self.assertIsNone(clock.tick(queue))
        queue.drain()
        self.assertEqual(lines(shown), ['a line'])

    def test_a_show_that_raises_does_not_leave_the_queue_standing(self):
        def boom(held):
            raise RuntimeError('the window is gone')
        clock = Clock()
        queue = PlayQueue(boom, clock.later)
        queue.put('one')
        queue.put('two')
        with self.assertRaises(RuntimeError):
            clock.tick(queue)
        self.assertEqual((len(clock.jobs), queue.waiting, queue.on_show), (1, 1, ['one']))   # the next one is still asked for
        with self.assertRaises(RuntimeError):                # shown (and it raises again): the queue was not left standing
            clock.tick(queue)


class TickerTests(unittest.TestCase):
    """The thread that calls what a play queue asks for where no event loop of a window runs."""

    def test_what_is_asked_for_is_called_when_it_is_due_and_in_order(self):
        calls, ticker, began = [], Ticker('test-ticker'), time.monotonic()
        self.assertFalse(ticker.alive)                      # no thread before anything is asked
        ticker.later(0.05, lambda: calls.append(('first', time.monotonic() - began)))
        ticker.later(0.02, lambda: calls.append(('second', time.monotonic() - began)))
        ticker.later(0.0, lambda: calls.append(('third', time.monotonic() - began)))
        ticker.later(0.3, lambda: calls.append(('fourth', time.monotonic() - began)))
        self.assertTrue(ticker.alive)
        until = time.monotonic() + 5
        while len(calls) < 4 and time.monotonic() < until:
            time.sleep(0.01)
        self.addCleanup(ticker.close)
        self.assertEqual([name for name, _ in calls], ['third', 'second', 'first', 'fourth'])
        at = dict(calls)
        self.assertLess(at['second'], 0.05)
        self.assertGreater(at['first'], 0.045)
        self.assertGreater(at['fourth'], 0.29)
        self.assertLess(at['fourth'], 1.0)

    def test_a_job_that_raises_is_said_and_the_thread_goes_on(self):
        calls, ticker = [], Ticker('test-ticker')
        ticker.later(0.0, lambda: (_ for _ in ()).throw(ValueError('a job that raises')))
        ticker.later(0.02, lambda: calls.append('after'))
        until = time.monotonic() + 5
        while not calls and time.monotonic() < until:
            time.sleep(0.01)
        self.addCleanup(ticker.close)
        self.assertEqual(calls, ['after'])

    def test_close_ends_the_thread_and_nothing_asked_for_after_it_is_called(self):
        calls, ticker = [], Ticker('test-ticker')
        ticker.later(10.0, lambda: calls.append('never'))
        self.assertTrue(ticker.alive)
        ticker.close()
        self.assertFalse(ticker.alive)
        ticker.later(0.0, lambda: calls.append('never either'))
        time.sleep(0.05)
        self.assertEqual(calls, [])

    def test_the_ticker_may_close_itself_from_a_job(self):
        ticker = Ticker('test-ticker')
        ticker.later(0.0, ticker.close)                     # a job closes the ticker: its thread is not waited for
        until = time.monotonic() + 5
        while ticker.alive and time.monotonic() < until:
            time.sleep(0.01)
        self.assertFalse(ticker.alive)

    def test_the_queue_s_thread_may_ask_while_the_ticker_shows(self):
        """One lock is not held over the other: a put from another thread while an entry is shown does not deadlock."""
        seen, ticker = [], Ticker('test-ticker')
        queue = PlayQueue(seen.append, ticker.later, latency=0.0)
        self.addCleanup(ticker.close)

        def show(held):
            seen.append(list(held))
            if held == ['one']:
                putter.start()
        queue._show = show
        putter = threading.Thread(target=lambda: queue.put('two'))
        queue.put('one')
        until = time.monotonic() + 5
        while len(seen) < 2 and time.monotonic() < until:
            time.sleep(0.01)
        putter.join(5)
        self.assertEqual(seen, [['one'], ['two']])


class TheAnswerCountsFromTheAskShown(unittest.TestCase):
    """The mailbox: a seat is asked from the moment the session asks, and its answers count from the moment it was
    shown the ask -- a seat taken as shown with the ask (a computer's, a seat told its messages) at once."""

    class Asked(object):
        def __init__(self, *seats):
            self.seats, self.id = list(seats), 7

    def test_a_seat_shown_with_the_ask_counts_at_once(self):
        box = Mailbox()
        box.asking(self.Asked(0, 1))
        self.assertEqual((box.answer(0, 7, 'a'), box.current(1), box.answered(1)), (True, 7, False))
        self.assertEqual(box.answer(1, 7, 'b'), True)

    def test_a_seat_not_shown_yet_is_asked_for_nothing_as_far_as_its_answers_go(self):
        box = Mailbox()
        box.asking(self.Asked(0, 1), shown=[0])
        self.assertEqual((box.current(0), box.current(1)), (7, None))
        self.assertEqual(box.answer(1, 7, 'too early'), False)   # neither taken nor kept
        box.shown(1)
        self.assertEqual((box.current(1), box.answer(1, 7, 'now')), (7, True))
        self.assertEqual(box.answer(1, 7, 'twice'), False)
        self.assertEqual([entry[1:] for entry in box.take() if entry[0] == 'answer'], [(1, 'now')])

    def test_what_is_shown_of_a_seat_that_is_asked_for_nothing_is_forgotten_and_the_ask_set_aside_ends_it(self):
        box = Mailbox()
        box.shown(1)                                       # the End of a battle is shown like an ask
        self.assertIsNone(box.current(1))
        box.asking(self.Asked(1), shown=[])
        box.shown(0)                                       # not a seat of this request
        self.assertIsNone(box.current(1))
        box.shown(1)
        self.assertEqual(box.current(1), 7)
        box.set_aside(self.Asked(1))
        self.assertIsNone(box.current(1))
        box.asking(self.Asked(1), shown=[])                 # the next ask: not shown yet
        self.assertIsNone(box.current(1))


def team_choice(text):
    """What ``myPlayer.apply_team_choice`` reads of a ``TeamChoice`` (``main/team_selection.py`` imports Qt: this
    module does not)."""
    return types.SimpleNamespace(mode='text', showdown_text=text, preset_id=None, tier=None)


SEED = 20261211             # the engine's generator before the tier is dealt: the computer's team is Groudon-Primal,
NECROZMA = 'Necrozma-Dusk-Mane'   # its lead (what ``probe_session_4j.py`` printed with this seed)


def seeded(game):
    """``Game.give_tier`` with the engine's generator seeded first, as the records of ``tools/wire.py`` seed it: the
    tier, the computer's team and what the engine draws on the way are always the same."""
    give_tier = game.give_tier

    def seeded_give_tier():
        random.seed(SEED)
        give_tier()
    game.give_tier = seeded_give_tier


def cut(text):
    """The first 16 letters of a line: enough to tell the lines of a step apart."""
    return text[:16]


class ToldSeat(object):
    """A seat told its messages, as the computer's seat is and as a recorder is: shown at once."""

    def __init__(self):
        self.game, self.told = None, []

    def set_game(self, game):
        self.game = game

    def recv_msg(self, msg):
        self.told.append(msg)


class PlayedSeat(ToldSeat):
    """A seat shown what it is told at its own pace, as the desktop window's client and the page's ``LocalBattle``
    are: its messages go into a play queue as copies, with the time a beat takes; an ask is told to the session before
    it is shown.  The clock is the test's: nothing is shown until it ticks."""

    def __init__(self, uid=1):
        ToldSeat.__init__(self)
        self.uid = uid
        self.clock = Clock()
        self.shown_at = []                                  # (the message, the clock's seconds) of each shown
        self.play = PlayQueue(self._show, self.clock.later)

    def recv_msg(self, msg):
        beat = msg.get('beat')
        self.play.put(copy.deepcopy(msg), beat=self.game.beat_seconds(beat) if beat else None,
                      asked=bool(msg.get('action_required')), pace=self.game.log.latency)

    def _show(self, held):
        for msg in held:
            if msg.get('action_required'):
                self.game.session.ask_shown(self.uid)
            self.shown_at.append((msg, round(self.clock.now, 2)))

    def shown(self):
        return [msg for msg, _ in self.shown_at]

    def tick(self):
        return self.clock.tick(self.play)


def wait_for(condition, timeout=10.0, tick=None):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        if tick is not None:
            tick()
        time.sleep(0.005)
    return condition()


class ASeatPlayedByAQueue(unittest.TestCase):
    """A battle on this machine, the computer against a person whose seat is played by a queue (``session.match.play``
    gives the queue to the session), with the pace a game has (0.2 s a line) and a clock of the test's: the engine
    goes ahead while the seat shows nothing, the seat's answer counts from the moment it is shown the ask, and a
    give-up while the seat still holds a step is shown at once with how the game ended.  Whatever fails, the battle
    is stopped when the test ends, and the engine's prints never reach the output of the tests."""

    def battle(self):
        quiet = open(os.devnull, 'w')
        with contextlib.redirect_stdout(quiet):
            game = main_game.Game(mode='1p', ai_level='random')
        game.players[1].apply_team_choice(team_choice(FODDER))
        seeded(game)            # always the same computer's team: the lines a step brings are always the same
        redirect = contextlib.redirect_stdout(quiet)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.computer, self.seat = ToldSeat(), PlayedSeat()
        for seat in (self.computer, self.seat):
            game.set_client(seat)
        self.game = game
        self.session = match.play(game)
        self.addCleanup(game.shutdown_and_join, 30)
        self.assertIs(self.session._plays[1], self.seat.play)
        self.assertIsNone(self.session._plays[0])
        self.assertTrue(wait_for(lambda: self.seat.play.waiting >= 4 and len(self.computer.told) >= 3),
                         'the battle did not begin')        # nothing is shown: the clock has not ticked
        return game

    def play_all(self):
        """Turn the clock until nothing is shown any more; what was shown by the turn."""
        before = len(self.seat.shown_at)
        while self.seat.tick() is not None:
            pass
        return self.seat.shown_at[before:]

    def test_the_engine_goes_ahead_while_the_seat_shows_nothing_and_the_answer_counts_from_the_ask_shown(self):
        self.battle()
        session, seat, computer = self.session, self.seat, self.computer
        self.assertEqual((seat.play.waiting, seat.shown_at, session.request_of(1)), (4, [], None))
        self.assertEqual([msg['log'].startswith(start) for msg, start in zip(
            computer.told[:3], ('The game between ', "Satoshi's pokemons: ", "BJK's pokemons: "))], [True, True, True])
        self.assertEqual((len(computer.told), session.request_of(0)), (3, 1))   # a computer's seat is asked through its adapter: shown at once
        self.assertEqual((session.submit(1, 1, {'type': SWITCH, 'item': 1}), session.agents[1].answer({'type': SWITCH, 'item': 1}),
                          session.agents[1].asked), (False, False, None))          # not shown the ask yet: neither taken nor kept
        self.assertEqual([(cut(msg['log']), msg['action_required'], at) for msg, at in self.play_all()],
                         [(cut('The game between Satoshi and BJK started!'), None, 0.0), (cut("Satoshi's pokemons: Groudon-Primal/Arceus"), None, 0.2),
                          (cut("BJK's pokemons: Magikarp/Magikarp/Magikarp/Magikarp/Magikarp/Magikarp"), None, 0.4),
                          ('', LEAD, 0.6)])
        self.assertEqual((session.request_of(1), session.agents[1].asked), (1, 1))
        self.assertEqual(session.agents[1].answer({'type': SWITCH, 'item': 1}), True)
        self.assertTrue(wait_for(lambda: seat.play.waiting >= 4), 'the step of the lead was not told')
        self.assertEqual((session.battle.pending.kind, session.request_of(1)), ('turn', None))
        self.assertEqual([(cut(msg['log']), msg['action_required'], at) for msg, at in self.play_all()],
                         [(cut('Satoshi sent out %s!' % NECROZMA), None, 0.6), (cut('BJK sent out Magikarp!'), None, 0.8),
                          ('\nRound 1', None, 1.0), ('', MOVE, 1.2)])
        self.assertEqual(session.request_of(1), session.battle.pending.id)
        self.assertEqual(session.agents[1].answer({'type': COMMON, 'item': 0}), True)

    def seat_holds_an_ask(self):
        """The engine told the seat a whole step, up to its ask: the last entry the seat's queue holds asks
        something (an ask is the last message of a step) -- two entries held may be the middle of a step."""
        held = self.seat.play._held
        return wait_for(lambda: bool(held) and held[-1][2] and 1 in self.session.battle.pending.seats)

    def asked_again_while_the_seat_shows_nothing_of_it(self):
        """The turn was played by the engine and the person is asked again while its seat still holds the turn."""
        return self.seat_holds_an_ask()

    def test_a_give_up_while_the_seat_still_holds_a_step_is_shown_at_once_with_the_end(self):
        game = self.battle()
        session, seat = self.session, self.seat
        self.play_all()
        self.assertEqual(session.agents[1].answer({'type': SWITCH, 'item': 1}), True)
        self.assertTrue(self.seat_holds_an_ask(), 'the step of the lead was not told')
        self.play_all()
        self.assertEqual(session.agents[1].answer({'type': COMMON, 'item': 0}), True)
        self.assertTrue(self.asked_again_while_the_seat_shows_nothing_of_it(), 'the turn was not played')
        held = seat.play.waiting
        self.assertEqual(held, 8)                           # the turn's six lines, the line of Round 2, and the ask
        self.assertEqual(session.surrender(1), True)
        self.assertEqual(session.join(10), True)
        self.assertEqual((session.outcome.kind, session.outcome.by, seat.play.waiting), (SURRENDER, 1, 1))
        self.assertEqual(seat.clock.jobs[-1][0], 0)         # what is held is one thing, to be shown now
        shown = self.play_all()
        self.assertEqual(len(shown), 10)                    # what was held, the line of the surrender, the End
        self.assertEqual(len(set(at for _, at in shown)), 1)  # all at one time
        self.assertEqual([(msg['log'], msg['action_required']) for msg, _ in shown[-2:]],
                         [('BJK surrendered!', None), ('', END)])
        self.assertEqual((seat.play.waiting, seat.play.on_show, seat.clock.jobs), (0, None, []))
        # every line the game told is on the seat, in its order (the three that open a battle are not kept by the game)
        on_the_seat = [line for msg in seat.shown() for line in msg['log'].split('\n') if line]
        self.assertEqual(on_the_seat[3:], [line for line in game.log_text.split('\n') if line])

    def test_only_a_game_not_decided_on_the_field_shows_what_the_seat_holds_at_once(self):
        """How a game ends says whether a seat that is played its messages is shown what it still holds at once
        (``Session._wind_up``): given up, aborted, cancelled or a crash -- yes; a side losing on the field -- no,
        the last of the battle is played as the rest was."""
        from session.session import ABORTED, CANCELLED, CRASH, DECIDED, Outcome
        self.battle()
        drains = []

        class Held(object):
            def drain(self):
                drains.append(1)
        self.session._plays[1] = Held()          # in the seat's place: what the session asks of a queue is all that is looked at
        for kind, calls in ((DECIDED, 0), (SURRENDER, 1), (DECIDED, 0), (ABORTED, 1), (CANCELLED, 1), (CRASH, 1)):
            before = len(drains)
            self.session._wind_up(Outcome(kind, None, None, 3, None, None))
            self.assertEqual((len(drains) - before, self.session._open, self.session._on, self.session.outcome.kind),
                             (calls, False, False, kind), kind)

    def test_a_seat_without_a_queue_is_asked_as_it_always_was(self):
        quiet = open(os.devnull, 'w')
        with contextlib.redirect_stdout(quiet):
            game = main_game.Game(mode='1p', ai_level='random')
        game.players[1].apply_team_choice(team_choice(FODDER))
        redirect = contextlib.redirect_stdout(quiet)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        seats = [ToldSeat(), ToldSeat()]
        for seat in seats:
            game.set_client(seat)
        self.addCleanup(game.shutdown_and_join, 30)
        session = match.play(game)
        self.assertEqual(session._plays, [None, None])
        self.assertTrue(wait_for(lambda: session.request_of(1) == 1 and seats[1].told), 'the lead was not asked')
        self.assertEqual(session.agents[1].answer({'type': SWITCH, 'item': 1}), True)   # told, not played: taken at once


if __name__ == '__main__':
    unittest.main()
