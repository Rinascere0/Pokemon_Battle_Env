# -*- coding: utf-8 -*-
"""A game that is ended before it has properly started has to wind down: shutting it
down must not raise, and every thread of it must stop.  Found while PR #8 was built:
the window can be closed while the battle it started is still waiting for its team
or still loading it.  (The other ways a game thread can be left waiting are
pending issue 73.)

The tests use real threads.  Whatever fails, each test unsticks what it started, so
that a failure never keeps the test process alive.
"""
import contextlib
import io
import threading
import time
import unittest

import main.game as game_mod
from lib.const import Signal
from main.ui_player import myPlayer


def quiet(fn):
    """The engine prints whatever it does; keep that out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def wait_until(condition, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


class Seat(object):
    """What a game sends to one seat's window, kept as a list of the signals."""

    def __init__(self):
        self.signals = []
        self.game = None

    def set_game(self, game):
        self.game = game

    def recv_msg(self, msg):
        self.signals.append(msg['action_required'])


class EndedGameTests(unittest.TestCase):
    def setUp(self):
        self.threads_before = threading.active_count()

    def game(self):
        """A battle against the random computer, its window up, no pacing in the log."""
        with contextlib.redirect_stdout(io.StringIO()):
            game = game_mod.Game(mode='1p', ai_level='random')
            game.log.set_latency(0)
            seats = [Seat(), Seat()]
            for seat in seats:
                game.set_client(seat)
            game.ui_init(1)
        self.gates = []
        self.addCleanup(self.settle, game)
        return game, seats

    def settle(self, game):
        """Let the game thread finish whatever a test held up, then tell every player to stop."""
        for gate in self.gates:
            gate.set()
        for player in game.players:
            player._team_configured = True
        thread = getattr(game, 'thread', None)
        if thread is not None:
            thread.join(5)
        for player in game.players:
            player.status = Signal.End
        wait_until(lambda: threading.active_count() <= self.threads_before)

    def assert_threads_gone(self):
        self.assertTrue(wait_until(lambda: threading.active_count() <= self.threads_before),
                        '%d threads for %d before' % (threading.active_count(), self.threads_before))

    def hold(self, obj, name):
        """Make ``obj.name`` wait on an event; returns (reached, gate)."""
        reached, gate = threading.Event(), threading.Event()
        self.gates.append(gate)
        inner = getattr(obj, name)

        def held(*args, **kwargs):
            reached.set()
            gate.wait(10)
            return inner(*args, **kwargs)
        setattr(obj, name, held)
        return reached, gate

    # ---- with the game's own threads -------------------------------------------------

    @quiet
    def test_a_game_that_still_waits_for_its_teams_can_be_shut_down(self):
        game, seats = self.game()
        game.start()
        self.assertTrue(wait_until(lambda: game.status == game_mod.START))
        time.sleep(0.1)                       # the game thread is in the wait for the team choice
        game.shutdown_and_join(3)             # used to raise IndexError from the state it cannot build
        self.assertFalse(game.thread.is_alive())
        self.assertEqual([seat.signals for seat in seats], [[], []])     # there was nothing to show
        self.assert_threads_gone()

    @quiet
    def test_a_game_that_is_still_dealing_its_teams_can_be_shut_down(self):
        game, seats = self.game()
        game.players[1]._team_configured = True
        reached, gate = self.hold(game.players[1], 'set_team')
        game.start()
        self.assertTrue(reached.wait(10))
        game.shutdown_and_join(3)             # returns when its wait runs out: the game thread is held
        gate.set()
        game.thread.join(5)
        self.assertFalse(game.thread.is_alive())
        self.assertEqual([seat.signals for seat in seats], [[], []])
        self.assert_threads_gone()            # used to stay behind, asked for a lead although the game was over

    # ---- without threads --------------------------------------------------------------

    @quiet
    def test_ending_a_game_before_its_teams_does_not_raise(self):
        game, seats = self.game()
        game.force_end()
        self.assertEqual([p.status for p in game.players], [Signal.End, Signal.End])
        self.assertEqual([seat.signals for seat in seats], [[], []])

    @quiet
    def test_nothing_is_asked_of_the_players_once_the_game_is_over(self):
        game, seats = self.game()
        computer, human = game.players
        game.force_end()
        for sign in (Signal.Wait, Signal.Move, Signal.Switch, Signal.Switch_in_turn):
            computer.signal(sign)
            human.signal(sign)
        self.assertEqual([computer.status, human.status], [Signal.End, Signal.End])
        self.assertEqual([seat.signals for seat in seats], [[], []])

    @quiet
    def test_the_window_is_told_when_a_dealt_game_ends(self):
        game, seats = self.game()
        computer, human = game.players
        computer.set_team()
        human._team_load_mode, human._team_preset_id, human._team_configured = 'preset', 1, True
        human.set_team()
        game.force_end()
        self.assertEqual([seat.signals for seat in seats], [[], [Signal.End]])     # only the window's seat is told

    @quiet
    def test_waiting_for_a_team_choice_ends_with_the_game(self):
        game, seats = self.game()
        human = game.players[1]
        self.addCleanup(setattr, human, '_team_configured', True)        # lets the old wait go
        game.end = True
        done = threading.Event()
        threading.Thread(target=lambda: (human.wait_team_config_if_needed(), done.set()), daemon=True).start()
        self.assertTrue(done.wait(2))
        self.assertFalse(human._team_configured)                         # it gave up waiting, nothing was chosen

    @quiet
    def test_a_player_waiting_for_the_window_stops_once_the_game_is_over(self):
        game, seats = self.game()
        human = game.players[1]
        self.addCleanup(setattr, human, 'status', Signal.End)            # lets the old wait go
        human.status = Signal.Switch            # a signal that was already on its way
        game.end = True
        done = threading.Event()
        threading.Thread(target=lambda: (human.gen_switch(0), done.set()), daemon=True).start()
        self.assertTrue(done.wait(2))

    @quiet
    def test_the_player_loops_end_with_the_game_whatever_their_status_says(self):
        game, seats = self.game()
        computer, human = game.players
        game.end = True
        for player in (computer, human):
            self.addCleanup(setattr, player, 'status', Signal.End)
            player.status = Signal.Move
            thread = threading.Thread(target=player.mainloop, daemon=True)
            thread.start()
            thread.join(2)
            self.assertFalse(thread.is_alive(), player.name)


if __name__ == '__main__':
    unittest.main()
