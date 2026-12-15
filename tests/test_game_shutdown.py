# -*- coding: utf-8 -*-
"""A game that is ended before it has properly started has to wind down: shutting it
down must not raise, and every thread of it must stop.  Found while PR #8 was built:
the window can be closed while the battle it started is still waiting for its team
or still loading it.  (The other ways a game can be left waiting are pending issue 73.)

Since batch 4e of the refactor (2026-12-09) a game has no thread of its own: ``Game.mainloop`` and the
players' threads are gone, what is started for a battle on this machine is a session
(``session/match.py``), and what is shut down is that.  ``NoThreadOfTheGame`` holds the deletion.
Until that batch the waits of the game's own were tested here (the game's thread, a player's loop, its
waiting for the team choice and for the window): they are gone with it, and what is left is the session's.

The tests use real threads.  Whatever fails, each test unsticks what it started, so
that a failure never keeps the test process alive.
"""
import ast
import contextlib
import io
import os
import threading
import time
import unittest
from unittest import mock

import session.game as game_mod
import ai.players as player_mod
import ui.ui_player as ui_player_mod
import session.match as match
import session.session as session_mod

from engine.ids import ActionType
from net.ids import Signal

from session import CANCELLED

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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

    def game(self, preset=None):
        """A battle against the random computer, a client for each seat, no pacing in the log.  The person's seat
        waits for its team choice, or plays the preset ``preset`` (as the setup dialog hands one)."""
        with contextlib.redirect_stdout(io.StringIO()):
            game = game_mod.Game(mode='1p', ai_level='random')
        game.log.set_latency(0)
        if preset is not None:
            human = game.players[1]
            human._team_load_mode, human._team_preset_id, human._team_configured = 'preset', preset, True
        self.seats = [Seat(), Seat()]
        for seat in self.seats:
            game.set_client(seat)
        self.gates = []
        self.addCleanup(self.settle, game)
        return game

    def settle(self, game):
        """Let the game's session finish whatever a test held up, then stop it: whatever fails, no thread of the
        game stays."""
        for gate in self.gates:
            gate.set()
        with contextlib.redirect_stdout(io.StringIO()):
            game.shutdown_and_join(30)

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

    # ---- played by a session ----------------------------------------------------------
    # A session waits for the team choice itself and deals the teams on its own thread: ``Game.shutdown_and_join``
    # cancels it there.

    @quiet
    def test_a_game_that_still_waits_for_its_teams_can_be_shut_down(self):
        game = self.game()
        looked = threading.Event()             # set when the session looks for what was handed in: that is its wait
        real_look = session_mod.Session._look

        def look(session):
            looked.set()
            return real_look(session)

        with mock.patch.object(session_mod.Session, '_look', look):
            session = match.play(game)
            self.assertTrue(looked.wait(10), 'the session did not get to its wait for the teams')
        self.assertEqual((session.running, session.battle, game.players[1].pkms), (True, None, []))   # it waits
        game.shutdown_and_join(3)
        self.assertEqual((game.end, game.status, session.running, session.join(0)), (True, game_mod.END, False, True))
        self.assertEqual(session.outcomes, [(CANCELLED, None, None, 0, None, None)])
        self.assertEqual([seat.signals for seat in self.seats], [[], []])     # there was nothing to show
        self.assert_threads_gone()

    @quiet
    def test_a_game_that_is_still_dealing_its_teams_can_be_shut_down(self):
        game = self.game(preset=1)
        human = game.players[1]
        reached, gate = self.hold(human, 'set_team')
        session = match.play(game)
        self.assertTrue(reached.wait(10))
        game.shutdown_and_join(0.5)             # returns when its wait runs out: the session's thread is held
        self.assertTrue(session.running)
        gate.set()
        self.assertTrue(session.join(10))
        self.assertEqual((game.end, session.outcomes), (True, [(CANCELLED, None, None, 0, None, None)]))
        self.assertEqual([seat.signals for seat in self.seats], [[], []])     # no opening log, no ask for a lead
        self.assert_threads_gone()

    @quiet
    def test_nothing_is_handed_in_once_the_game_is_over(self):
        """The battle is over (the window closed while the person was asked for its lead); a click that was on its
        way hands nothing in: the session takes no answer once it is over, and no lead enters."""
        game = self.game(preset=1)
        session = match.play(game)
        self.assertTrue(wait_until(lambda: self.seats[1].signals[-1:] == [Signal.Switch]), 'the person was not asked')
        game.shutdown_and_join(10)
        self.assertFalse(session.agents[1].answer({'type': ActionType.Switch, 'item': 0}))
        self.assertEqual((game.players[1].pivot, session.outcome[:4]), (-1, (CANCELLED, None, None, 0)))

    @quiet
    def test_closing_a_game_whose_battle_is_in_a_turn_tells_the_window_at_once_and_waits_for_the_session(self):
        """The session's thread is held in the first turn (a window closed then): ``shutdown_and_join`` ends the
        game at once -- the window's seat is told the End before anything else reaches it -- and returns only when
        the session has wound up or its wait ran out (the session does not look while a step is played)."""
        game = self.game(preset=1)
        inside, gate = self.hold(game.utils, 'use_move')
        session = match.play(game)
        person = session.agents[1]
        self.assertTrue(wait_until(lambda: self.seats[1].signals[-1:] == [Signal.Switch]), 'the person was not asked')
        self.assertTrue(person.answer({'type': ActionType.Switch, 'item': 0}))
        self.assertTrue(wait_until(lambda: self.seats[1].signals[-1:] == [Signal.Move]), 'the person was not asked for a move')
        self.assertTrue(person.answer({'type': ActionType.Common, 'item': 0}))
        self.assertTrue(inside.wait(20), 'the battle did not get to its turn')
        began = time.time()
        game.shutdown_and_join(0.5)
        waited = time.time() - began
        self.assertEqual(self.seats[1].signals[-1], Signal.End)      # told at once: the session is still in its turn
        self.assertTrue(session.running)
        self.assertGreaterEqual(waited, 0.4)                          # and the call waited for the session, up to its time
        gate.set()
        self.assertTrue(session.join(10))
        self.assertEqual(session.outcome.kind, CANCELLED)
        self.assert_threads_gone()

    # ---- without a session ------------------------------------------------------------

    @quiet
    def test_ending_a_game_before_its_teams_does_not_raise(self):
        game = self.game()
        game.force_end()
        self.assertEqual([p.status for p in game.players], [Signal.End, Signal.End])
        self.assertEqual([seat.signals for seat in self.seats], [[], []])

    @quiet
    def test_nothing_is_asked_of_the_players_once_the_game_is_over(self):
        game = self.game()
        computer, human = game.players
        game.force_end()
        for sign in (Signal.Wait, Signal.Move, Signal.Switch, Signal.Switch_in_turn):
            computer.signal(sign)
            human.signal(sign)
        self.assertEqual([computer.status, human.status], [Signal.End, Signal.End])
        self.assertEqual([seat.signals for seat in self.seats], [[], []])

    @quiet
    def test_the_window_is_told_when_a_dealt_game_ends(self):
        game = self.game()
        computer, human = game.players
        computer.set_team()
        human._team_load_mode, human._team_preset_id, human._team_configured = 'preset', 1, True
        human.set_team()
        game.force_end()
        self.assertEqual([seat.signals for seat in self.seats], [[], [Signal.End]])     # only the window's seat is told


class NoThreadOfTheGame(unittest.TestCase):
    """Batch 4e of the refactor (2026-12-09) deleted the threaded game: ``main/`` starts no thread for a battle and
    has no loop of the game's, nothing of the game, of a player and of the window's player sleeps in a loop, the ways
    into it that went with it are gone, and the signals are the numbers the clients read (``action_required``)."""

    def test_nothing_of_the_game_starts_a_thread_or_sleeps(self):
        for folder, name in (('session', 'game.py'), ('ai', 'players.py'), ('ui', 'ui_player.py')):
            with open(os.path.join(ROOT, folder, name), encoding='utf-8') as handle:
                tree = ast.parse(handle.read(), name)
            started, slept = [], []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    called = node.func.id if isinstance(node.func, ast.Name) else (
                        node.func.attr if isinstance(node.func, ast.Attribute) else None)
                    if called in ('Thread', 'Timer'):
                        started.append(node.lineno)
                    if called == 'sleep':
                        slept.append(node.lineno)
            self.assertEqual((started, slept), ([], []), name)

    def test_the_game_and_the_players_have_no_loop(self):
        for folder in ('main', 'session'):
            for path in sorted(os.listdir(os.path.join(ROOT, folder))):
                if path.endswith('.py'):
                    with open(os.path.join(ROOT, folder, path), encoding='utf-8') as handle:
                        tree = ast.parse(handle.read(), path)
                    loops = ['%s:%d' % (node.name, node.lineno) for node in ast.walk(tree)
                             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == 'mainloop']
                    self.assertEqual(loops, [], path)

    def test_what_went_with_the_loop_is_gone(self):
        """``Game``: the loop and what only it used.  ``Player``: its thread's start, loop and waits.  (``Session._play``
        is the session's own.)  The window's seat (``UI_Player``, ``myPlayer``) no longer has ``last_status`` or the asks
        of its thread (``gen_valid_action``, ``gen_valid_switch``, ``_wait_for_action``); no seat has the flag the game
        set for it (``ui_inited``)."""
        of_game = ('mainloop', '_play', '_asked', '_switch_in_turn', 'send', 'append_move', 'reset_round', 'force_wait',
                   'ui_init', 'start', 'request_surrender', '_drain_surrender_request', '_finalize_aborted_round',
                   'set_ui', 'get_ui_player')
        of_player = ('mainloop', 'start', 'wait_team_config_if_needed', 'game_ended')
        of_window = ('mainloop', 'last_status', 'gen_valid_action', 'gen_valid_switch', '_wait_for_action')
        self.assertEqual([name for name in of_game if hasattr(game_mod.Game, name)], [])
        self.assertEqual([name for name in of_player if hasattr(player_mod.Player, name)], [])
        for seat in (ui_player_mod.UI_Player, ui_player_mod.myPlayer):
            self.assertEqual([name for name in of_window if name in vars(seat)], [], seat.__name__)
        with contextlib.redirect_stdout(io.StringIO()):
            game = game_mod.Game(mode='2p')
        self.assertFalse([name for name in ('moves', 'move_exist_pid', 'round_players', 'switch_in_turn',
                                            'surrender_requested_uid', 'flow', 'ui') if hasattr(game, name)])
        self.assertEqual([type(player) for player in game.players], [ui_player_mod.myPlayer] * 2)
        self.assertFalse([name for player in game.players for name in ('ui_inited', 'last_status')
                          if hasattr(player, name)])

    def test_the_signals_are_the_numbers_the_clients_read(self):
        self.assertEqual((Signal.Wait, Signal.Move, Signal.Switch, Signal.End, Signal.Switch_in_turn), (0, 1, 2, 3, 4))


if __name__ == '__main__':
    unittest.main()
