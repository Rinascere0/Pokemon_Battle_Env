# -*- coding: utf-8 -*-
"""Tests of the desktop battle window (``ui/battle_window.py``, ``ui/battle_widgets.py``), offscreen.

Covers three P0 fixes from docs/plans/UI_UX_REVIEW.md:
  * online Rematch clears the finished battle (log + replay snapshots),
  * the Connect button shows a pending state and recovers on error,
  * the setup dialog is asked before a local battle and a cancelled one closes the window.
Plus the bundled-icon auto-extraction helper; the way to a file of a replay since the window's menu lost its Load
(``ask_replay_file``, ``open_replay``) and how one is saved (the file of ``session/replay.py``, stage 4, batch 4i);
the name tag of a Pokémon on the field in two parts; where the window opens (in a frame of its own);
and the window's layout, read from the page's style sheet.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import io
import os
import pickle
import re
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QObject, QPoint, QSize, pyqtSignal, qInstallMessageHandler
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QPainter
from PyQt5.QtNetwork import QTcpSocket, QAbstractSocket
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QFrame, QMessageBox

from ui.display import Color

from engine.ids import ActionType
from net.ids import Signal

from ui import battle_window as client_ui
from ui.battle_window import Client_UI
from ui import battle_widgets
from ui import fx_player
from ui import styles as ui_styles
from ui.format import pkm_to_tip
from ui.dialogs.team_selection import BattleSetup, TeamChoice
from session import replay as pbr

class _Choice(object):
    """What the player of the animations keeps of the user's choice, in memory: the two calls it makes on its
    settings (``value`` and ``setValue``, ui/fx_player.py), and no file -- a store of this module's own, in which
    nothing of the user's is read and nothing of this module's is kept."""

    def __init__(self):
        self.kept = {'on': False, 'sound': True, 'speed': 1}       # the animations off, as this module asks of the window

    def value(self, key, default=None, type=None):
        return self.kept.get(key, default)

    def setValue(self, key, value):
        self.kept[key] = value


def setUpModule():
    """The windows of this module are made with the animations off, whatever the user's own choice is and whatever
    a module that ran before in this process left.  The player of the animations reads ``QSettings`` when it is made
    (``ui/fx_player.py`` ``Player.__init__``): the user's store, or an empty one where the settings were moved --
    and empty says on.  While a battle is animated the plates of the two Pokémon stand right over their sprites
    (``Player.plates``), not where the page's canvas has them: so the test of the field's places failed in the
    whole suite and passed alone (2026-12-12), and anything this module's tests toggled was written into the user's
    own store.  Here each window reads a choice of its own, in memory (``_Choice``).  What the animations do is
    tests/test_ui_fx.py, with a store of its own."""
    patcher = patch.object(fx_player, 'QSettings', lambda *_: _Choice())
    patcher.start()
    setUpModule.patcher = patcher


def tearDownModule():
    setUpModule.patcher.stop()


class FakeSignals(QObject):
    new_message = pyqtSignal(str)
    status_updated = pyqtSignal(str)


class FakeClient(object):
    """Minimal stand-in for app.desktop.Client (no network, no game thread)."""

    def __init__(self):
        self.signals = FakeSignals()
        self.socket = QTcpSocket()
        self.ui = None
        self.game = None
        self.rematch_requests = 0
        self.pending_choice = None
        self.my_name = 'BJK'          # what the engine would report as this seat's name
        self.local_battles = []       # (team, opponent level, rematch) of every battle asked for
        self.watching = []            # what the window asked of ``watch`` (the battle animated: app/desktop.py)
        self.shown = 0                # how many beats it said were shown (``presented``)

    def my_player_name(self):
        return self.my_name

    def watch(self, on):
        self.watching.append(bool(on))

    def presented(self):
        self.shown += 1

    def window_gone(self):
        self.gone = getattr(self, 'gone', 0) + 1     # the window closed: nothing more is played to it

    def set_ui(self, ui):
        self.ui = ui

    def set_pending_team_choice(self, choice):
        self.pending_choice = choice

    def apply_team_choice_to_player(self, choice):
        pass

    def request_rematch_online(self):
        self.rematch_requests += 1

    def connect_to_server(self, *args):
        pass

    def disconnect_from_server(self):
        pass

    def start_local_battle(self, team_choice=None, ai_level=None, rematch=False):
        self.local_battles.append((team_choice, ai_level, rematch))

    def request_surrender(self):
        pass

    def send_action(self, action_type, item):
        pass


class _StubTeamDialog(object):
    """Stands in for TeamSelectionDialog: accepts at once with ``setup``."""

    setup = BattleSetup(team=TeamChoice(mode='random'), ai_level=None)
    asked = []                      # the keyword arguments of every construction

    def __init__(self, parent=None, **kwargs):
        _StubTeamDialog.asked.append(kwargs)

    def exec_(self):
        return QDialog.Accepted

    def get_setup(self):
        return self.setup


class _StubLoginDialog(object):
    def __init__(self, parent=None, **kwargs):
        pass

    def exec_(self):
        return True

    def get_user_info(self):
        return 'user', 'pass', '127.0.0.1', '12345'


def _make_ui(online=True):
    # Do not touch the real resource/ tree while constructing widgets in tests.
    # Tolerate a pre-fix baseline that lacks the helper entirely.
    if hasattr(client_ui, '_ensure_icon_dir'):
        with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
            return Client_UI(FakeClient(), 0, online=online)
    return Client_UI(FakeClient(), 0, online=online)


class ClientUIStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_online_rematch_flushes_previous_battle(self):
        ui = _make_ui()
        ui._replay_snapshots = [{'state': {}, 'log': 'old', 'action_required': None}]
        ui._replay_auto_saved = True
        ui.log.append('old battle line')
        with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
            ui.on_rematch_clicked()
        self.assertEqual(ui.client.rematch_requests, 1)
        self.assertEqual(ui._replay_snapshots, [])
        self.assertFalse(ui._replay_auto_saved)
        self.assertEqual(ui.log.toPlainText(), '')

    def test_connect_button_pending_then_connected_then_error(self):
        ui = _make_ui()
        with patch.object(client_ui, 'LoginDialog', _StubLoginDialog), \
                patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
            ui.toggle_connection()
        self.assertEqual(ui.connect_button.text(), 'Connecting...')
        self.assertFalse(ui.connect_button.isEnabled())
        ui.client.socket.connected.emit()
        self.assertEqual(ui.connect_button.text(), 'Disconnect')
        self.assertTrue(ui.connect_button.isEnabled())
        ui.client.socket.errorOccurred.emit(QAbstractSocket.ConnectionRefusedError)
        self.assertEqual(ui.connect_button.text(), 'Connect')
        self.assertTrue(ui.connect_button.isEnabled())

    def test_flush_resets_battle_flags(self):
        ui = _make_ui()
        ui._battle_started = True
        ui._battle_over = True
        ui.flush_ui()
        self.assertFalse(ui._battle_started)
        self.assertFalse(ui._battle_over)

    def test_a_replay_file_opens_in_the_window_and_plays_it_from_its_start(self):
        """``open_replay`` is what the lobby's row of the replay and the terminal's menu 3 hand the window (``ask_replay_file``
        asked for the file and read it): the file takes the place of what the window showed -- the battle before, a file before --
        and plays from its start.  The window's menu has no Load any more (2026-12-07)."""
        from tests.test_ui_status import _state
        state = _state()
        state['my_team']['pkms'][0].update(alive=True, hp_perc=1.0)
        ui = _make_ui()
        self.addCleanup(ui._cancel_replay)
        ui._replay_snapshots = [{'state': {}, 'log': 'old', 'action_required': None}]
        ui.log.append('old battle line')
        snaps = [{'state': state, 'log': 'Round 1', 'action_required': None}]
        ui.open_replay('a_replay.pbr.gz', snaps)
        self.assertEqual(ui._replay_snapshots, snaps)
        self.assertIsNot(ui._replay_snapshots[0], snaps[0])            # the window's own copy of the file
        self.assertTrue(ui._replay_auto_saved)
        self.assertEqual(ui.log.toPlainText().strip().splitlines()[-1], 'Round 1')   # the battle before is gone
        self.assertNotIn('old battle line', ui.log.toPlainText())
        self.assertEqual((ui._replay_done, ui._replay_active), (True, False))      # one snapshot: played at once, and over
        self.assertEqual((ui.rematch_button.isEnabled(), ui.replay_button.isEnabled(), ui.surrender_button.isEnabled()),
                         (True, True, False))
        self.assertFalse(ui.mega.isEnabled() or ui.z_move.isEnabled() or ui.mega.isChecked() or ui.z_move.isChecked())

    def test_the_way_to_a_replay_file_says_why_a_file_is_none(self):
        """``ask_replay_file``: a file of a replay is asked for under 'Open battle replay' (*.pbr, *.pbr.gz) and read
        through ``session/replay.py`` (stage 4, batch 4i).  None chosen, one that cannot be read, one that is no replay,
        one of the old format: ``(None, None)`` -- and why, under 'Open replay'; of the old format it says to convert it."""
        self.assertEqual([client_ui.valid_replay_snapshots(data) for data in (None, [], [1], [{'state': {}}], [{'log': 'x'}])],
                         [False, False, False, True, False])
        asked, said = [], []
        with tempfile.TemporaryDirectory() as tmp:
            no_replay, good, unreadable, old = (os.path.join(tmp, name) for name in
                                                ('no_replay.pbr', 'good.pbr.gz', 'broken.pbr', 'old.pkl'))
            with open(no_replay, 'wb') as f:
                f.write(b'{"format": "pbe-replay", "version": 1, "messages": 1}\n{"log": ""}\n')
            pbr.write(good, [{'state': {}}])
            with open(unreadable, 'wb') as f:
                f.write(b'not a replay at all')
            with open(old, 'wb') as f:
                pickle.dump([{'state': {}}], f, protocol=4)              # what the window saved until batch 4i
            cases = [('none chosen', ('', ''), (None, None), None),
                     ('no replay', (no_replay, ''), (None, None),
                      'Could not read file:\nline 2 is no message of a seat (it has no state)'),
                     ('unreadable', (unreadable, ''), (None, None),
                      'Could not read file:\nthis is no replay of this format: its first line is not whole JSON ('),
                     ('the old format', (old, ''), (None, None), 'Could not read file:\n' + pbr.OLD_FORMAT),
                     ('a file of the new format', (good, ''), ('good.pbr.gz', [{'state': {}}]), None)]
            for name, chosen, want, why in cases:
                with patch.object(QFileDialog, 'getOpenFileName', staticmethod(lambda *a, **k: asked.append(a) or chosen)), \
                        patch.object(QMessageBox, 'critical', staticmethod(lambda *a, **k: said.append(a[1:]))):
                    self.assertEqual(client_ui.ask_replay_file(None), want, name)
                self.assertEqual((asked[-1][1], asked[-1][3]),
                                 ('Open battle replay', 'Pokemon battle replay (*.pbr *.pbr.gz);;All files (*)'))
                if why is None:
                    self.assertEqual(said, [], name)
                else:
                    self.assertEqual((len(said), said[0][0], said[0][1].startswith(why)), (1, 'Open replay', True), (name, said))
                said.clear()

    def test_the_replay_is_saved_as_the_file_of_the_new_format_with_the_seat_s_name(self):
        """``_save_replay_autosave`` (stage 4, batch 4i): the replay of the battle is saved as ``session/replay.py``
        writes it -- ``.pbr.gz`` under replays/, a header with the seat's name -- and the status line says where; the
        window's own file is one ``ask_replay_file`` reads.  A state that holds a NaN is not saved: nothing is left,
        and the window says why."""
        ui = _make_ui()
        ui._replay_snapshots = [{'state': {'round': 1}, 'log': 'line', 'action_required': None, 'beat': None}]
        ui.client.my_name = 'BJK'
        said, status = [], []
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(client_ui, '_replays_dir', lambda: tmp), \
                    patch.object(QMessageBox, 'warning', staticmethod(lambda *a, **k: said.append(a[1:]))), \
                    patch.object(ui, 'update_status', status.append):
                ui._save_replay_autosave()
                self.assertEqual(len(os.listdir(tmp)), 1)
                name = os.listdir(tmp)[0]
                self.assertRegex(name, r'^battle_\d{8}_\d{6}_\d{6}\.pbr\.gz$')
                path = os.path.join(tmp, name)
                header, snapshots = pbr.read(path)
                with open(path, 'rb') as f:
                    self.assertEqual((pbr.is_gzipped(f.read()), header, snapshots), (
                        True, {'format': 'pbe-replay', 'version': 1, 'seat': 'BJK', 'program': pbr.program_version(),
                               'messages': 1}, ui._replay_snapshots))
                self.assertEqual((status, said), (['Replay saved: ' + path], []))
                # a state that holds a NaN is not saved: nothing is left, and the window says why
                ui._replay_snapshots.append({'state': {'hp': float('nan')}, 'log': 'x', 'action_required': None})
                ui._save_replay_autosave()
                self.assertEqual((os.listdir(tmp), status, said), ([name], ['Replay saved: ' + path], [
                    ('Save replay', 'Could not save replay:\nthe replay holds a number that is not a number (NaN or an '
                     'infinity): it cannot be saved (Out of range float values are not JSON compliant: nan)')]))
                # nothing kept of a battle: nothing is asked, nothing is said
                ui._replay_snapshots = []
                ui._save_replay_autosave()
                self.assertEqual((os.listdir(tmp), len(status), len(said)), ([name], 1, 1))
                # the window reads its own file again as a replay
                with patch.object(QFileDialog, 'getOpenFileName', staticmethod(lambda *a, **k: (path, ''))):
                    self.assertEqual(client_ui.ask_replay_file(None), (name, snapshots))


class KoBarOwedClearTests(unittest.TestCase):
    """A faint HP tween cut short by the next cue keeps the clear it owed (pending issue 153):
    cut at its end -- the bar visually empty -- the clear happens at once, so the flushed
    "0.0%" is cleared again; cut midway the clear stays owed and the next look at a zero
    target, or the tween the next cue drives running to its end, pays it; another Pokémon on
    the field drops it.  The page's copy of the same logic has its own test
    (tests/test_web_client_js.py, ``test_a_faint_bar_cut_short_keeps_the_clear_it_owed``)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_a_faint_tween_cut_at_its_end_clears_the_side_at_once(self):
        ui = _make_ui()
        self.addCleanup(ui.close)
        ui._my_ko_cleared = False
        ui.myPivotPct.setText('72.0%')
        ui._update_pivot_hp_bar('my', ui.myPivotMaxHP, ui.myPivotHP, 0.0, False,
                                zero_finish_callback=ui._finish_my_ko_hp_anim)
        anim = ui._hp_anim_my
        anim.setCurrentTime(anim.duration() - 1)     # OutCubic: the bar visually empty, not finished
        self.assertLessEqual(float(anim.currentValue()), 1e-6)
        ui._stop_hp_anim('my', (ui.myPivotMaxHP, ui.myPivotHP, 'my'))   # the flush of the next cue
        self.assertIsNone(ui._hp_anim_my)
        self.assertTrue(ui._my_ko_cleared)           # the clear it owed still happened
        self.assertEqual(ui.myPivotPct.text(), '')

    def test_a_faint_tween_cut_midway_stays_owed_and_is_paid_when_the_re_driven_tween_ends(self):
        ui = _make_ui()
        self.addCleanup(ui.close)
        ui._my_ko_cleared = False
        ui._my_hp_display_perc = 1.0
        ui._update_pivot_hp_bar('my', ui.myPivotMaxHP, ui.myPivotHP, 0.0, False,
                                zero_finish_callback=ui._finish_my_ko_hp_anim)
        ui._hp_anim_my.setCurrentTime(1)             # barely begun: the bar visibly up
        ui._stop_hp_anim('my')
        self.assertIsNotNone(ui._my_ko_pending)      # the clear is still owed
        self.assertFalse(ui._my_ko_cleared)
        ui._update_pivot_hp_bar('my', ui.myPivotMaxHP, ui.myPivotHP, 0.0, False,
                                zero_finish_callback=ui._finish_my_ko_hp_anim)
        anim = ui._hp_anim_my
        self.assertIsNotNone(anim)
        anim.setCurrentTime(anim.duration())
        self.assertTrue(ui._my_ko_cleared)           # paid as the re-driven tween ran to its end
        self.assertIsNone(ui._my_ko_pending)
        self.assertIsNone(ui._hp_anim_my)

    def test_another_pokemon_on_the_field_drops_the_owed_clear(self):
        ui = _make_ui()
        self.addCleanup(ui.close)
        ui._my_hp_display_perc = 1.0
        ui._update_pivot_hp_bar('my', ui.myPivotMaxHP, ui.myPivotHP, 0.0, False,
                                zero_finish_callback=ui._finish_my_ko_hp_anim)
        ui._hp_anim_my.setCurrentTime(1)
        ui._stop_hp_anim('my')
        self.assertIsNotNone(ui._my_ko_pending)
        ui._update_pivot_hp_bar('my', ui.myPivotMaxHP, ui.myPivotHP, 1.0, True)
        self.assertIsNone(ui._my_ko_pending)


class BattleSetupFlowTests(unittest.TestCase):
    """The window asks for the setup before a local battle and starts the battle from
    it: the team, and how strong the opponent is (UI_UX_REVIEW.md, items 11 and 12)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        _StubTeamDialog.asked = []
        _StubTeamDialog.setup = BattleSetup(team=TeamChoice(mode='random'), ai_level='smart')

    def test_a_local_window_asks_for_the_setup_and_starts_the_battle_from_it(self):
        with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
            ui = _make_ui(online=False)
        self.assertEqual(ui.client.local_battles, [(TeamChoice(mode='random'), 'smart', False)])
        self.assertEqual(_StubTeamDialog.asked, [{'choose_opponent': True, 'tier': None}])   # no tier decided yet

    def test_a_window_that_should_not_ask_starts_nothing(self):
        with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
            with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
                ui = Client_UI(FakeClient(), 1, online=False, ask_setup=False)
        self.assertEqual(ui.client.local_battles, [])
        self.assertEqual(_StubTeamDialog.asked, [])

    def test_an_offline_rematch_hands_the_new_setup_to_the_new_battle(self):
        # Everything that opens the dialog runs inside the patch: outside it the real
        # dialog opens and, modal, never returns.
        setup = BattleSetup(team=TeamChoice(mode='text', showdown_text='a team'), ai_level='alpha')
        with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
            ui = _make_ui(online=False)
            _StubTeamDialog.asked = []
            _StubTeamDialog.setup = setup
            ui.on_rematch_clicked()
        self.assertEqual(ui.client.local_battles[-1], (setup.team, 'alpha', True))
        self.assertEqual(_StubTeamDialog.asked, [{'choose_opponent': True}])
        self.assertEqual(ui.log.toPlainText(), '')                # the old battle was cleared
        self.assertFalse(ui.rematch_button.isEnabled())           # the new battle is on
        self.assertFalse(ui.replay_button.isEnabled())

    def test_an_online_rematch_only_passes_the_team_on(self):
        with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
            ui = _make_ui(online=True)
            _StubTeamDialog.asked = []
            ui.on_rematch_clicked()
        self.assertEqual(_StubTeamDialog.asked, [{'choose_opponent': False, 'online': True}])
        self.assertEqual(ui.client.pending_choice, TeamChoice(mode='random'))
        self.assertEqual(ui.client.rematch_requests, 1)
        self.assertEqual(ui.client.local_battles, [])

    def test_a_setup_dialog_that_is_cancelled_or_gives_no_team_changes_nothing(self):
        class Cancelled(_StubTeamDialog):
            def exec_(self):
                return QDialog.Rejected

        class NoTeam(_StubTeamDialog):
            def get_setup(self):
                return None

        for stub in (Cancelled, NoTeam):
            with patch.object(client_ui, 'TeamSelectionDialog', stub):
                ui = _make_ui(online=True)
                ui.on_rematch_clicked()                     # a rematch just stays where it was
            self.assertEqual(ui.client.local_battles, [], stub.__name__)
            self.assertEqual(ui.client.rematch_requests, 0, stub.__name__)
            self.assertTrue(ui.rematch_button.isEnabled(), stub.__name__)

    def test_cancelling_the_setup_at_startup_closes_the_window_and_starts_nothing(self):
        class Cancelled(_StubTeamDialog):
            def exec_(self):
                return QDialog.Rejected

        with patch.object(client_ui, 'TeamSelectionDialog', Cancelled):
            ui = _make_ui(online=False)
        self.assertEqual(ui.client.local_battles, [])
        self.assertFalse(ui.isVisible())

    def test_from_the_window_to_the_first_prompt_with_a_real_game(self):
        """With real threads: the setup starts the game at the chosen level, the game
        asks the window for the lead, and closing the window stops everything."""
        from app.desktop import Client
        from ai.players import RandomPlayer
        from tests.test_ui_setup import LocalBattleTests, quiet
        from tests.test_ui_setup import loadable_team
        _StubTeamDialog.setup = BattleSetup(team=loadable_team(), ai_level='random')
        client = Client(1)
        here = os.getcwd()
        os.chdir(tempfile.mkdtemp())            # the battle log file is written to the working directory
        try:
            with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog), \
                    patch.object(client_ui, '_ensure_icon_dir', lambda: None), \
                    contextlib.redirect_stdout(io.StringIO()):
                ui = Client_UI(client, 1, online=False)
            game = client.game
            self.assertIsNotNone(game)
            self.assertIs(type(game.players[0]), RandomPlayer)
            LocalBattleTests.once_teams_are_loaded(game)
            # the lines reach the window at the seat's pace (its play queue, session/play.py): the ask for the lead is
            # the fourth message shown, not the first wording on the prompt
            deadline = time.time() + 10
            while time.time() < deadline and ui.prompt_label.text() != 'Choose a Pokémon to send out':
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(ui.prompt_label.text(), 'Choose a Pokémon to send out')
            self.assertTrue(any(button.isEnabled() for button in ui.pkm_switch))
            ui.close()
            self.app.processEvents()
        finally:
            os.chdir(here)
            quiet(lambda: client.game and client.game.shutdown_and_join())()


class StylesheetWarningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_no_stylesheet_parse_warnings_while_the_ui_updates(self):
        from tests.test_ui_status import _state
        messages = []
        previous = qInstallMessageHandler(lambda kind, context, message: messages.append(message))
        try:
            ui = _make_ui()
            ui.flush_ui()                              # hides the HP bars
            ui.update(_state(), Signal.Move)
            ui.update(_state(loser='Satoshi'), None)
            self.app.processEvents()
        finally:
            qInstallMessageHandler(previous)
        self.assertEqual([m for m in messages if 'QCssParser' in m], [])


class PokemonTooltipTests(unittest.TestCase):
    """The hover text of a Pokémon (pkm_to_tip), on both sides of the field."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    VOLATILES = {'confusion': 2, 'leechseed': 1, 'substitute': 0}

    def test_opponent_lines_have_a_space_after_the_colon(self):
        from tests.test_ui_status import _pkm
        foe = _pkm('Raichu', 0, status='par', vstatus=dict(self.VOLATILES))
        del foe['hp'], foe['maxhp']            # the other side is only known as a percentage
        tip = pkm_to_tip(foe)
        self.assertIn('\nStatus: par\n', tip)
        self.assertTrue(tip.endswith('\nVStatus: confusion, leechseed'), tip)

    def test_own_side_lists_them_the_same_way(self):
        from tests.test_ui_status import _pkm
        tip = pkm_to_tip(_pkm('Pikachu', 1, status='brn', vstatus=dict(self.VOLATILES)))
        self.assertIn('\nStatus: brn\n', tip)
        self.assertTrue(tip.endswith('\nVStatus: confusion, leechseed'), tip)


class ChoiceFeedbackTests(unittest.TestCase):
    """What marks the button the player just picked while the engine has not answered."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_the_chosen_move_is_marked_for_every_kind_of_move(self):
        from tests.test_ui_status import _state
        ui = _make_ui()
        for action_type in (ActionType.Common, ActionType.Z_Move, ActionType.Mega):
            ui.update(_state(), Signal.Move)
            plain = ui.moves[2].look()             # U-turn, a Bug move: its card in the type's strip (ui/battle_widgets.py MoveCard)
            self.assertEqual(plain, 'typed:' + Color['bug'])
            ui.send_action(action_type, 2)
            self.assertFalse(ui.moves[2].isEnabled(), action_type)
            self.assertEqual(ui.moves[2].look(), 'chosen:' + Color['bug'], action_type)   # framed in it
            # the next state from the engine takes the mark off again
            ui.update(_state(), None)
            self.assertEqual(ui.moves[2].look(), plain, action_type)

    def test_the_chosen_switch_is_marked_in_bold(self):
        from tests.test_ui_status import _state
        ui = _make_ui()
        ui.update(_state(), Signal.Switch)
        self.assertFalse(ui.pkm_switch[3].font().bold())
        ui.send_action(ActionType.Switch, 3)
        self.assertTrue(ui.pkm_switch[3].font().bold())
        ui.update(_state(), None)
        self.assertFalse(ui.pkm_switch[3].font().bold())


class FieldCaptionTests(unittest.TestCase):
    """The name tag above a Pokémon's HP bar.  Its gender and level never give way;
    a name too long for the tag is elided, and the tag's tooltip holds the whole text."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    LEVEL = 'Lv.100'

    def _caption(self, name, gender):
        from tests.test_ui_status import _state
        ui = _make_ui()
        st = _state()
        st['my_team']['pkms'][0]['name'] = name
        st['my_team']['pkms'][0]['gender'] = gender
        ui.update(st, Signal.Move)
        return ui.myPivotCaption

    def test_a_short_name_is_shown_in_full_with_gender_and_level_at_the_right(self):
        """The tag is in two parts, as the page's is: the name at the tag's left edge, what follows it -- the gender sign and
        the level -- at its right edge, without the space the tooltip has before them."""
        cap = self._caption('Mew', 'F')
        self.assertEqual((cap.text(), cap._rest.text(), cap._rest.isVisible()), ('Mew', '♀ ' + self.LEVEL, True))
        self.assertEqual((cap._rest.objectName(), cap._rest.parent(), cap._rest.geometry().getRect()), ('FieldPkmRest', cap, (11, 3, 132, 12)))
        self.assertEqual(cap.toolTip(), 'Mew ♀ ' + self.LEVEL)

    def test_a_long_name_gives_way_and_gender_and_level_stay(self):
        cap = self._caption('Landorus-Therian', 'F')
        full, rest = 'Landorus-Therian ♀ ' + self.LEVEL, '♀ ' + self.LEVEL
        self.assertEqual((cap._rest.text(), cap.toolTip()), (rest, full))
        shown = cap.text()
        # the two side by side: the name's width, the 4 between, and the rest's, within the tag's room (150 less its padding and border)
        self.assertLessEqual(QFontMetrics(cap.font()).boundingRect(shown).width() + 4
                             + QFontMetrics(cap._rest.font()).boundingRect(rest).width(), cap.width() - 14)
        if shown != 'Landorus-Therian':                              # elided where the two do not fit side by side
            self.assertTrue(shown.endswith('…'), shown)
            self.assertTrue('Landorus-Therian'.startswith(shown[:-1]), shown)
        # nothing shown: the tag is off, and its second part with it
        from tests.test_ui_status import _state
        ui = _make_ui()
        state = _state()
        state['foe_team']['pivot'] = -1                      # the other side's Pokémon fainted, the next one not chosen yet
        ui.update(state, Signal.Switch)
        cap = ui.foePivotCaption
        self.assertEqual((cap.text(), cap._rest.text(), cap._rest.isVisible(), cap.toolTip()), ('', '', False, ''))


class IconExtractionTests(unittest.TestCase):
    def test_extracts_bundled_zip_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = tmp + os.sep
            zip_path = root + 'icon.zip'
            with zipfile.ZipFile(zip_path, 'w') as z:
                z.writestr('icon/', '')
                z.writestr('icon/abra.png', b'png-bytes')
            with patch.object(client_ui, 'path', root), \
                    patch.object(client_ui, 'assets_root', root), \
                    patch.object(client_ui, 'icon_path', root + 'icon/'):
                client_ui._ensure_icon_dir()
                target = root + 'icon' + os.sep + 'abra.png'
                self.assertTrue(os.path.isfile(target))
                with open(target, 'rb') as f:
                    self.assertEqual(f.read(), b'png-bytes')
                # Second call is a no-op (dir already present).
                client_ui._ensure_icon_dir()
                self.assertTrue(os.path.isfile(target))

    def test_missing_zip_is_tolerated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = tmp + os.sep
            with patch.object(client_ui, 'path', root), \
                    patch.object(client_ui, 'assets_root', root), \
                    patch.object(client_ui, 'icon_path', root + 'icon/'):
                client_ui._ensure_icon_dir()  # no zip present: must not raise
                self.assertFalse(os.path.isdir(root + 'icon'))


class SpriteFallbackTests(unittest.TestCase):
    """A form without a sprite of its own is shown its species', one hyphen segment less at a
    time (Necrozma-Dawn-Wings: Necrozma-Dawn, then Necrozma) -- and a file that holds no GIF
    (the assets once kept 404 pages, pending issues 18 and 98) counts as missing, so the
    species' sprite shows instead of a blank.  Stood in by a stubbed ``_is_gif``, so the assets'
    own state does not matter."""

    GIFS = {'back/necrozma.gif', 'pikachu.gif'}

    def _stub(self):
        return lambda file_name: file_name.replace(client_ui.pkm_path, '') in self.GIFS

    def test_a_form_walks_back_one_hyphen_segment_at_a_time(self):
        with patch.object(client_ui, '_is_gif', self._stub()):
            # the window's pivots: back sprites too
            self.assertEqual(client_ui.Client_UI._sprite_file(None, 'Necrozma-Dawn-Wings', True),
                             ('necrozma.gif', client_ui.pkm_path + 'back/necrozma.gif'))
            self.assertEqual(client_ui.Client_UI._sprite_file(None, 'Necrozma-Dawn-Wings', False),
                             ('necrozma.gif', client_ui.pkm_path + 'necrozma.gif'))
            # a name the stubbed assets have nothing of: the species of the species is itself
            self.assertEqual(client_ui.Client_UI._sprite_file(None, 'Nothing-Much-Still', False),
                             ('nothing.gif', client_ui.pkm_path + 'nothing.gif'))
            # the thumbnail rows take the same walk
            self.assertTrue(client_ui._mini_sprite('Necrozma-Dawn-Wings', None)
                            .endswith('pkm' + os.sep + 'necrozma.gif'))
            self.assertTrue(client_ui._mini_sprite('Pikachu-Rock-Star', None)
                            .endswith('pkm' + os.sep + 'pikachu.gif'))
            self.assertTrue(client_ui._mini_sprite(None, 'pikachu.gif').endswith('pikachu.gif'))

    def test_a_file_that_is_no_gif_counts_as_missing(self):
        stub = lambda file_name: False               # nothing on disk is a GIF: nothing exists
        with patch.object(client_ui, '_is_gif', stub):
            self.assertEqual(client_ui.Client_UI._sprite_file(None, 'Pikachu', False),
                             ('pikachu.gif', client_ui.pkm_path + 'pikachu.gif'))   # the name stands, as 'none.gif' does
            self.assertEqual(client_ui._mini_sprite(None, 'pikachu.gif'),
                             client_ui.pkm_path + 'pikachu.gif')


class BackdropTests(unittest.TestCase):
    """A new battle window draws its field backdrop from resource/assets/bg/ at random,
    falling back to the single bg.png of the older assets when the folder has none."""

    def test_picks_one_of_the_bg_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = tmp + os.sep
            folder = os.path.join(tmp, 'bg')
            os.makedirs(folder)
            for name in ('bg-forest.jpg', 'bg-meadow.png'):
                with open(os.path.join(folder, name), 'wb') as f:
                    f.write(b'bytes-' + name.encode())
            with patch.object(client_ui, 'assets_root', root):
                picks = {client_ui.random_backdrop() for _ in range(20)}
            self.assertEqual(picks, {root + 'bg/bg-forest.jpg', root + 'bg/bg-meadow.png'})

    def test_ignores_non_image_files_in_the_bg_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = tmp + os.sep
            folder = os.path.join(tmp, 'bg')
            os.makedirs(folder)
            with open(os.path.join(folder, 'readme.txt'), 'w') as f:
                f.write('not a picture')
            with open(os.path.join(folder, 'bg-icecave.jpg'), 'wb') as f:
                f.write(b'jpg-bytes')
            with patch.object(client_ui, 'assets_root', root):
                self.assertEqual(client_ui.random_backdrop(), root + 'bg/bg-icecave.jpg')

    def test_falls_back_to_the_single_bg_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = tmp + os.sep
            with open(os.path.join(tmp, 'bg.png'), 'wb') as f:
                f.write(b'png-bytes')
            with patch.object(client_ui, 'assets_root', root):
                self.assertEqual(client_ui.random_backdrop(), root + 'bg.png')

    def test_none_when_the_assets_have_neither(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = tmp + os.sep
            with patch.object(client_ui, 'assets_root', root):
                self.assertIsNone(client_ui.random_backdrop())


class WindowPlacementTests(unittest.TestCase):
    """Where the battle window opens on the screen (UI_UX_REVIEW.md, item 15), in the frame that holds it
    (``ui/battle_widgets.py``; since the redesign of 2026-12-12 the frame is the window alone: its menu is in its
    toolbar)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_the_window_opens_in_the_middle_of_the_screen_in_a_frame_of_its_own_size(self):
        ui = _make_ui()
        frame = ui._frame
        self.addCleanup(ui.close)
        self.addCleanup(self.app.processEvents)
        screen = QApplication.primaryScreen()
        self.assertEqual(frame.pos(), screen.availableGeometry().center() - frame.rect().center())
        self.assertEqual((frame.size(), ui.size(), ui.minimumSize(), ui.pos()),
                         (QSize(1130, 744), QSize(1130, 744), QSize(1130, 744), QPoint(0, 0)))
        self.assertFalse(hasattr(frame, 'panel'))     # no panel of the menu beside the window: it is in the toolbar
        self.assertEqual((frame.isVisible(), ui.isVisible()), (True, True))      # it is still a fixed-size window


class CardTests(unittest.TestCase):
    """The two cards of the window since the redesign of 2026-12-12 (``ui/battle_widgets.py`` ``MoveCard``, ``TeamCard``): what
    each says is the view model's (``ui/presenter.py``) and the text of each button is what it always was; what is painted is
    looked at here by pixels of a grab of the card."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _pixel(self, widget, x, y):
        """The colour of a pixel of the card as it is painted."""
        self.app.processEvents()
        return widget.grab().toImage().pixelColor(x, y)

    @staticmethod
    def _tinted(rgb, ground, share):
        """``ground`` with ``share`` of the type's colour ``'r,g,b'`` in it: the card's ground as it is painted."""
        r, g, b = (int(v) for v in rgb.split(','))
        return tuple(round(share * c + (1 - share) * d) for c, d in zip((r, g, b), QColor(ground).getRgb()[:3]))

    def _near(self, got, want):
        return max(abs(g - w) for g, w in zip(got, want)) <= 1

    def _in_the_ink(self, card):
        """What the type's name on a card is painted with.  The card is grabbed as it is and again with the colour the
        type is named in (``ui.format.type_ink``) forced to another: the pixels that changed are the type's word, if
        nothing else on the card takes that colour.  Says where they are and how much of the ink the most covered of
        them carries."""
        self.app.processEvents()
        plain = card.grab().toImage()
        with patch.object(battle_widgets.ui_format, 'type_ink', lambda rgb: '255,0,255'):
            forced = card.grab().toImage()
        self.assertEqual(plain.size(), forced.size())
        changed = [(x, y) for y in range(plain.height()) for x in range(plain.width()) if plain.pixel(x, y) != forced.pixel(x, y)]
        return plain, changed

    def test_a_move_card_is_a_dark_card_with_a_strip_of_its_type_its_name_and_its_type_and_pp_under(self):
        from tests.test_ui_status import _state
        from ui.format import TYPE_TINT
        ui = _make_ui()
        ui.update(_state(), Signal.Move)
        for i, (name, colour, info) in enumerate((
                ('Earthquake', Color['ground'], 'Ground · Physical'), ('Stone Edge', Color['rock'], 'Rock · Physical'),
                ('U-turn', Color['bug'], 'Bug · Physical'), ('Stealth Rock', Color['rock'], 'Rock · Status'))):
            card = ui.moves[i]
            self.assertEqual((card.text(), card._info, card.look()), (name + '\n16/16', info, 'typed:' + colour), name)
            r, g, b = (int(v) for v in colour.split(','))
            # the strip of the type down the left edge; the card's ground beside it with a tenth of the type's colour in
            # it (the page's .move.typed: the same share, tests/test_web_client_js.py)
            self.assertEqual(tuple(self._pixel(card, 2, 40).getRgb()[:3]), (r, g, b), name)
            self.assertTrue(self._near(self._pixel(card, card.width() - 12, 8).getRgb()[:3], self._tinted(colour, ui_styles.C_CARD, TYPE_TINT)), name)
        # one that cannot be clicked now (the engine's mask says so: the page's .move.typed:disabled): its strip is 55 % of
        # the type's colour, over its ground -- the panel's with half the tint of that colour (the page paints the strip
        # over the tinted background, the same way)
        state = _state()
        state['my_team']['masks']['move'][3] = False
        ui.update(state, Signal.Move)
        card = ui.moves[3]
        r, g, b = (int(v) for v in Color['rock'].split(','))
        self.assertEqual([m.isEnabled() for m in ui.moves], [True, True, True, False])
        ground = self._tinted(Color['rock'], ui_styles.C_PANEL, TYPE_TINT * 0.5)
        for got, want in zip(self._pixel(card, 2, 40).getRgb()[:3], (0.55 * r + 0.45 * ground[0], 0.55 * g + 0.45 * ground[1],
                                                                      0.55 * b + 0.45 * ground[2])):
            self.assertLessEqual(abs(got - want), 1)
        self.assertTrue(self._near(self._pixel(card, card.width() - 12, 8).getRgb()[:3], ground))
        # a blank card (a switch is asked for; the other side has fainted): no strip of a type, nothing of a move
        state = _state()
        state['foe_team']['pkms'][0]['alive'] = False
        ui.update(state, Signal.Move)
        self.assertEqual([(m.text(), m._info, m.look()) for m in ui.moves], [('', None, 'idle')] * 4)
        self.assertEqual(self._pixel(ui.moves[0], 2, 40).name(), QColor(ui_styles.C_LINE).name())
        self.assertEqual(self._pixel(ui.moves[0], ui.moves[0].width() - 12, 8).name(), QColor(ui_styles.C_PANEL).name())   # no tint either

    def test_a_move_card_names_its_type_in_its_colour_and_takes_more_of_it_where_it_is_chosen(self):
        """The user's trial of the window (2026-12-12): four cards on one ground could not be told apart.  Under the
        move's name its type is written in the type's colour taken towards white (``ui.format.type_ink``), at the start
        of the second line, and nothing else on the card is in that colour; the card that was clicked (``chosen``) takes
        1.6 of the tint of its type's colour in its ground.  The page's cards say the same (web/client.css ``.move``,
        ``.m-sub``; tests/test_web_client_js.py keeps its sum of the colour like this one)."""
        from tests.test_ui_status import _state
        from ui.format import TYPE_TINT, type_ink
        ui = _make_ui()
        ui.update(_state(), Signal.Move)
        for i, name in enumerate(('Earthquake', 'Stone Edge', 'U-turn')):
            card = ui.moves[i]
            colour, info = card._rgb, card._info
            plain, changed = self._in_the_ink(card)
            self.assertGreater(len(changed), 100, name)                           # the type's word is painted in the ink
            xs, ys = zip(*changed)
            small, big = card._font(9), card._font(11, QFont.DemiBold)
            fm_small, fm_big = QFontMetrics(small), QFontMetrics(big)
            top = (card.height() - (fm_big.height() + 3 + fm_small.height())) / 2
            line, left = top + fm_big.height() + 3, card.STRIP + card.RADIUS - 2
            # the first thing on the second line, where the pen is put (a font may start its first glyph a pixel or two to the right)
            self.assertTrue(left <= min(xs) <= left + 3, (name, min(xs), left))
            self.assertLess(max(xs), left + fm_small.horizontalAdvance(info.partition(' · ')[0] + ' · '), name)
            self.assertGreaterEqual(min(ys), line, name)                          # and on that line alone
            self.assertLess(max(ys), line + fm_small.height(), name)
            ground, ink = self._tinted(colour, ui_styles.C_CARD, TYPE_TINT), tuple(int(v) for v in type_ink(colour).split(','))
            covered = max(sum((p - g) * (c - g) for p, g, c in zip(plain.pixelColor(x, y).getRgb()[:3], ground, ink))
                           for x, y in changed) / sum((c - g) ** 2 for g, c in zip(ground, ink))
            self.assertGreaterEqual(covered, 0.6, name)                          # a pixel of the word is the ink over the ground
        # the one that was clicked: its ground is framed and takes 1.6 of the tint over the chosen ground
        card = ui.moves[1]
        colour = card._rgb
        card.click()
        self.assertEqual(card.look(), 'chosen:' + colour)
        self.assertTrue(self._near(self._pixel(card, card.width() - 12, 8).getRgb()[:3], self._tinted(colour, '#2B374B', TYPE_TINT * 1.6)))
        self.assertEqual(tuple(self._pixel(card, 1, card.height() // 2).getRgb()[:3]), tuple(int(v) for v in colour.split(',')))
        _, changed = self._in_the_ink(card)
        self.assertGreater(len(changed), 100)
        first = min(x for x, _ in changed)
        self.assertTrue(15 <= first <= 18, first)                     # inside the frame: three to the right of the others

    def test_a_team_card_has_its_icon_its_name_and_hp_its_hp_bar_its_status_and_says_which_one_is_on_the_field(self):
        from tests.test_ui_status import _pkm
        ui = _make_ui()
        team = [_pkm('Pikachu', 1) for _ in range(6)]
        team[1].update(hp=150, maxhp=300)
        team[2].update(hp=60, maxhp=300, status='brn')
        team[3].update(hp=0, alive=False)
        state = {
            'round': 1, 'loser': None,
            'my_team': {'pkms': team, 'pivot': 0, 'masks': {'switch': True, 'move': [True] * 4, 'mega': False, 'z': [False] * 4}},
            'foe_team': {'pkms': [_pkm('Raichu', 0) for _ in range(6)], 'pivot': 0},
            'env': {'weather': {'name': None, 'remain': 0}, 'terrain': {'name': None, 'remain': 0}, 'pseudo_weather': {},
                    'sidecond': [{}, {}], 'slotcond': [{}, {}]},
        }
        ui.update(state, Signal.Move)
        self.app.processEvents()
        cards = ui.pkm_switch
        self.assertEqual([c.text() for c in cards], ['Pikachu\n100/100', 'Pikachu\n150/300', 'Pikachu\n60/300',
                                                     'Pikachu\n0/100', 'Pikachu\n100/100', 'Pikachu\n100/100'])
        self.assertEqual([(c.colour(), round(c._hp, 3), c._status, c._active, c._faint, c.lock_mark.isHidden()) for c in cards], [
            ('101,196,140', 1.0, '', True, False, True), ('223,185,87', 0.5, '', False, False, True),
            ('219,113,120', 0.2, 'BRN', False, False, True), ('145,153,161', 0.0, '', False, True, True),
            ('101,196,140', 1.0, '', False, False, True), ('101,196,140', 1.0, '', False, False, True)])
        # the HP bar along the bottom edge: as wide as the HP is full and in the colour of it; the empty track beside it
        card = cards[1]                                  # half: the bar to the middle of the track, yellow
        y = card.height() - 5                                 # the bar, 3 high, 4 over the card's bottom edge
        track = card.width() - 16
        self.assertEqual(tuple(self._pixel(card, 9 + int(track * 0.25), y).getRgb()[:3]), (223, 185, 87))
        self.assertNotEqual(tuple(self._pixel(card, 9 + int(track * 0.75), y).getRgb()[:3]), (223, 185, 87))
        self.assertEqual(tuple(self._pixel(cards[2], 9 + int(track * 0.1), y).getRgb()[:3]), (219, 113, 120))
        self.assertEqual(tuple(self._pixel(cards[0], card.width() - 1, 30).getRgb()[:3]),
                         tuple(QColor(ui_styles.C_ACCENT).getRgb()[:3]))                 # the one on the field: the accent's edge
        self.assertNotEqual(self._pixel(cards[1], card.width() - 1, 30).name(), QColor(ui_styles.C_ACCENT).name())
        self.assertNotIn(tuple(self._pixel(cards[3], 9 + int(track * 0.5), y).getRgb()[:3]), [(101, 196, 140), (223, 185, 87)])   # fainted: no bar
        # the tag of the status condition is set on the top right corner, half over the card's edge (the room above the card)
        tag = cards[2]
        top = self._pixel(tag, tag.width() - 12, 2).name()
        self.assertEqual(top, QColor('#ff8a5c').name())
        self.assertEqual(self._pixel(cards[1], cards[1].width() - 12, 2).name(), self._pixel(cards[0], cards[0].width() - 12, 2).name())
        self.assertNotEqual(self._pixel(cards[1], cards[1].width() - 12, 2).name(), top)      # no status: nothing there
        self.assertEqual((cards[3].icon().isNull(), cards[1].icon().isNull()), (False, False))

    def test_the_one_on_the_field_says_why_it_cannot_be_switched_out(self):
        """While a move is asked for and the one on the field cannot be switched out, a lock is on its card with the reason as its
        hover text (as far as the seat is told: ``ui/presenter.py``); where it can be switched out there is no lock."""
        from tests.test_ui_status import _state
        ui = _make_ui()
        state = _state()
        ui.update(state, Signal.Move)
        self.assertTrue(ui.pkm_switch[0].lock_mark.isHidden())
        state['my_team']['masks']['switch'] = False
        state['my_team']['pkms'][0]['vstatus']['partiallytrapped'] = 1
        ui.update(state, Signal.Move)
        mark = ui.pkm_switch[0].lock_mark
        self.assertEqual((mark.isHidden(), mark.toolTip(), mark.parent() is ui.pkm_switch[0]),
                         (False, 'It is trapped: it cannot switch out this turn', True))
        self.assertTrue(all(c.lock_mark.isHidden() for c in ui.pkm_switch[1:]))
        state['my_team']['masks']['switch'] = True
        ui.update(state, Signal.Move)
        self.assertTrue(mark.isHidden())

    def test_the_states_of_the_field_are_a_strip_of_chips_under_the_field_on_show_only_where_there_are_any(self):
        """Until the redesign of 2026-12-12 the three rows (FIELD, YOU, FOE) stood on show all the time under the log, each a label
        432 wide with what did not fit elided; now they are groups side by side in a strip under the field, each on show only
        where it has something, and the strip neither where none has.  What a row says is read by the tools of the dumps as it
        was (its text and its hover text)."""
        from tests.test_ui_status import _state
        ui = _make_ui()
        rows = (ui.cond_field, ui.cond_my, ui.cond_foe)
        self.assertEqual((ui.cond_panel.isHidden(), [r._group.isHidden() for r in rows]), (True, [True, True, True]))
        state = _state()
        state['env']['weather'] = {'name': 'RainDance', 'remain': 5}
        ui.update(state, Signal.Move)
        self.assertEqual((ui.cond_panel.isHidden(), [r._group.isHidden() for r in rows]), (False, [False, True, True]))
        self.assertEqual(rows[0].toolTip(), 'Rain: 5 turns left')
        self.assertIn('Rain', rows[0].text())          # the token's text is in its rich text
        state['env']['sidecond'] = [{}, {'spikes': 2}]                     # seat 1 is mine
        ui.update(state, Signal.Move)
        self.assertEqual([r._group.isHidden() for r in rows], [False, False, True])
        self.assertEqual((rows[1].toolTip(), 'Spikes ×2' in rows[1].text()), ('Spikes: 2 layers', True))
        state['env']['sidecond'] = [{'reflect': 4}, {'spikes': 2}]
        ui.update(state, Signal.Move)
        self.assertEqual([r._group.isHidden() for r in rows], [False, False, False])
        self.assertEqual(rows[2].toolTip(), 'Reflect: 4 turns left')
        ui.flush_ui()
        self.assertEqual((ui.cond_panel.isHidden(), [r._group.isHidden() for r in rows]), (True, [True, True, True]))

    def test_the_toolbar_says_what_the_battle_is_and_the_head_of_the_log_the_round(self):
        """The toolbar names the tier of a battle against the computer as the set-up dialog's list has it (``apply_setup``), with the
        window's word for the generation before it; the head of the log says the round the log is in as its lines of a round are
        added, and nothing before the first."""
        from ui.format import LABELS
        ui = _make_ui()
        self.assertEqual(ui.mode_label.text(), '')
        ui.apply_setup(BattleSetup(team=TeamChoice(mode='random', tier='uu'), ai_level=None))
        self.assertEqual(ui.mode_label.text(), LABELS['tier_prefix'] + 'UU')
        self.assertEqual((ui.log_head.text(), ui._log_round), (LABELS['log'], 0))
        with contextlib.redirect_stdout(io.StringIO()):
            ui._append_battle_log_line('Round 3')
            ui._append_battle_log_line('Something happened.')
        self.assertEqual(ui._log_round, 3)
        self.assertIn('Round 3', ui.log_head.text())
        ui.flush_ui()
        self.assertEqual((ui.log_head.text(), ui._log_round), (LABELS['log'], 0))



class LogReaderTests(unittest.TestCase):
    """The log waits for its reader (the design of 2026-12-12, its document 4.3; the page's battle.js ``_log_follow``):
    lines come, the log goes to its end -- unless its reader scrolled up to read what is there: then it stays where they
    put it, and the pill over its bottom edge says how many lines came since and goes to the end when pressed.  Until the
    redesign it went to its end after every message, and the history could not be read while the battle went on."""

    LINES = 150

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
            ui = Client_UI(FakeClient(), 0, online=False, ask_setup=False)
        self.addCleanup(ui.close)
        self.addCleanup(self.app.processEvents)
        return ui

    def _say(self, ui, *lines):
        with contextlib.redirect_stdout(io.StringIO()):
            for line in lines:
                ui._append_battle_log_line(line)
        self.app.processEvents()

    def test_the_log_follows_the_battle_unless_its_reader_is_back_in_the_history(self):
        ui = self._window()
        log, bar, pill = ui.log, ui.log.verticalScrollBar(), ui.log_new
        self.assertEqual((pill.objectName(), pill.parent(), pill.isHidden(), ui._log_reading, ui._log_new),
                         ('LogNew', ui, True, False, 0))
        self._say(ui, *['Line %d of the battle, long enough to be a line of the log.' % n for n in range(self.LINES)])
        self.assertGreater(bar.maximum(), 0)                              # enough to scroll
        self.assertEqual(bar.value(), bar.maximum())                       # it followed to its end
        bar.setValue(0)                                                    # the reader goes back to the start
        self.assertEqual((ui._log_reading, pill.isHidden()), (True, True))
        # lines while they read: the log stays; the pill counts them (a round's divider is one line, as the page's
        # paragraph of it) and stands at the foot of the log, in the middle
        self._say(ui, 'Round 5', 'A line while they read.', 'Another one.')
        with contextlib.redirect_stdout(io.StringIO()):
            ui.add_log('from the server')
        self.app.processEvents()
        self.assertEqual((bar.value(), pill.isHidden(), pill.text(), pill.isVisible()),
                         (0, False, '4 unread · Jump to latest', True))
        self.assertIn('Round 5', log.toPlainText())
        x, y, w, h = pill.geometry().getRect()
        self.assertLessEqual(abs(x + w / 2 - (battle_widgets.LOG[0] + battle_widgets.LOG[2] / 2)), 1)   # the middle of the log
        self.assertEqual(y + h + 12, battle_widgets.LOG[1] + battle_widgets.LOG[3])                      # 12 over its bottom edge
        # pressed: the log to its end, the pill away, and it follows from there
        pill.click()
        self.assertEqual((bar.value(), pill.isHidden(), ui._log_new, ui._log_reading), (bar.maximum(), True, 0, False))
        self._say(ui, 'A line after that.')
        self.assertEqual((bar.value(), pill.isHidden()), (bar.maximum(), True))
        # back again by hand: the pill counts; the bar's coming to its end by hand does what the pill does
        bar.setValue(0)
        self._say(ui, 'One more.')
        self.assertEqual((bar.value(), pill.text(), pill.isHidden()), (0, '1 unread · Jump to latest', False))
        bar.setValue(bar.maximum())
        self.assertEqual((pill.isHidden(), ui._log_new, ui._log_reading), (True, 0, False))
        # another battle in the window (flush_ui): the log follows again, whatever the reader was doing
        bar.setValue(0)
        self._say(ui, 'A line of the old battle.')
        self.assertFalse(pill.isHidden())
        ui.flush_ui()
        self.assertEqual((pill.isHidden(), ui._log_new, ui._log_reading), (True, 0, False))
        self._say(ui, 'The first line of the next battle.')
        self.assertEqual(bar.value(), bar.maximum())


def _page_rules():
    """``web/client.css`` without its comments, rule by rule: selector -> what it says (of two rules of one selector the later wins)."""
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web', 'client.css'), encoding='utf-8') as f:
        css = re.sub(r'/\*.*?\*/', '', f.read(), flags=re.S)
    rules = {}
    for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
        said = dict(re.findall(r'([-a-z]+)\s*:\s*([^;]+);', body))
        for one in selector.split(','):
            rules.setdefault(one.strip(), {}).update(said)
    return rules


def _page_box(rules, where, size=None):
    """``(x, y, width, height)`` the page's style sheet gives an element of its window: the rule ``where`` (where it stands) over
    the rule ``size`` (how big it is; the same rule unless said); whole pixels, as the window's are."""
    said = dict(rules[size or where], **rules[where])
    return tuple(round(float(said[key].rstrip('px'))) for key in ('left', 'top', 'width', 'height'))


def _tone(color):
    """A colour as ``(red, green, blue)``, each to the nearest multiple of 8: the pictures of the powers are
    compared by it (a smooth scaling may be a unit off)."""
    c = QColor(color)
    return tuple((v + 4) // 8 * 8 for v in (c.red(), c.green(), c.blue()))


def _assets_tree(tmp, marks=True, stones=()):
    """An assets folder for the powers under ``tmp``, as resource/assets/ is to the window -- to patch
    ``client_ui.assets_root`` with; it returns the root, ending in a separator.  Where ``marks``, the two marks of
    the powers (powers/mega.png, 38 x 38, red; powers/z.png, 40 x 50, orange), and for each of ``stones``
    (``(folder, name)``) a stone's picture powers/<folder>/<name>.png: 80 x 40, green in its left half and blue
    in its right, so that how it is fitted into a box can be read off its size and its two ends."""
    root = os.path.join(tmp, 'assets') + os.sep

    def put(rel, width, height, left, right=None):
        path = os.path.join(root, 'powers', rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        image = QImage(width, height, QImage.Format_ARGB32)
        image.fill(QColor(left))
        if right is not None:
            painter = QPainter(image)
            painter.fillRect(width // 2, 0, width - width // 2, height, QColor(right))
            painter.end()
        assert image.save(path), path

    if marks:
        put('mega.png', 38, 38, '#ff0000')
        put('z.png', 40, 50, '#ff9100')
    for folder, name in stones:
        put(os.path.join(folder, name + '.png'), 80, 40, '#00c853', '#2962ff')
    return root


class BattleControlsTests(unittest.TestCase):
    """How the battle window is laid out, as the page's is (``web/client.css``): since the redesign of 2026-12-12 a toolbar
    over a board (``ui/battle_widgets.py``: WINDOW, TOOLBAR, FIELD and the places below) -- the round and what is asked for in
    the toolbar with the three buttons of the animations and the figure of the menu; the field's widgets where they always
    stood, which is where the page's canvas (``#field``) has them; the states of the field as chips under it; the two powers at
    the right of the moves' title, on show only where the one on the field can take them; the move cards two rows of two; the
    team as a row of cards as wide as the window.  The menu of the battle is a list under the toolbar's figure while the
    battle is on, and Rematch and Replay stand in the toolbar once it is over (``Client_UI._sync_menu``); a window of its own is
    shown in a frame that is the window alone, and a window of the replay has its Replay/Stop in the toolbar and nothing else of
    the menu -- the lobby's row of the replay asks for the file.  What the animation buttons do is in tests/test_ui_fx.py; where
    the plates of the field stand in tests/test_ui_status.py and tests/test_ui_fx.py; the cards in CardTests."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self, online=True, **kw):
        # ask_setup=False: a window against the computer asks for its set-up otherwise, and that is the real
        # dialog (it keeps its choice where the player's own is); the places asked of here need none
        with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
            ui = Client_UI(FakeClient(), 0, online=online, ask_setup=False, **kw)
        self.addCleanup(ui.close)
        self.addCleanup(self.app.processEvents)
        return ui

    @staticmethod
    def _rects(widgets):
        return [widget.geometry().getRect() for widget in widgets]


    def test_the_window_is_a_toolbar_over_a_board(self):
        """The field's widgets are where the page's canvas has them (``web/client.css`` ``#field``: the places of the client's
        600 x 370 field), in a box of their own under the toolbar; everything round them is where ``ui/battle_widgets.py``
        puts it (1130 x 744: a toolbar 40 high over the board)."""
        rules, ui = _page_rules(), self._window(online=False)
        parts = [(getattr(ui, name), where, size) for name, where, size in (
            ('bg', '.field-backdrop', None), ('left_margin', '#left_margin', '.side-vignette'),
            ('right_margin', '#right_margin', '.side-vignette'))]
        parts += [(getattr(ui, side + 'Pivot' + group), '#%sPivot%s' % (side, group), '.hp-track')
                  for side in ('my', 'foe') for group in ('MaxHP', 'Pct')]
        parts += [(getattr(ui, side + name + 'Caption'), '#%s%sCaption' % (side, name), '.field-caption')
                  for side in ('my', 'foe') for name in ('Pivot',)]
        parts += [(thumb, '#mypkm_mini_%d' % i, '.pkm-thumb') for i, thumb in enumerate(ui.mypkm_mini)]
        parts += [(thumb, '#foepkm_mini_%d' % i, '.pkm-thumb') for i, thumb in enumerate(ui.foepkm_mini)]
        for widget, where, size in parts:
            self.assertEqual(widget.geometry().getRect(), _page_box(rules, where, size), where)
        # the field's box: the canvas with its 12 above the backdrop, 4 under the toolbar; what is the field's is in it
        self.assertEqual((ui.size(), ui.field.geometry().getRect(), ui.toolbar.geometry().getRect()),
                         (QSize(1130, 744), (0, 32, 612, 382), (0, 0, 1130, 40)))
        for widget, _, _ in parts:
            self.assertIs(widget.parent(), ui.field, widget.objectName())
        for name in ('myPivot', 'foePivot', 'myPivotBadges', 'foePivotBadges', 'myPivotHP', 'foePivotHP'):
            self.assertIs(getattr(ui, name).parent(), ui.field, name)
        # the HP bar stands 2 within its track and is at most 96 wide of the track's 150 (the percentage beside it);
        # the tracks stand where the plates do over the feet line (ui/fx_plan.py PLATES['off'], pending issue 206)
        self.assertEqual((ui.myPivotHP.geometry().getRect(), ui.foePivotHP.geometry().getRect()),
                         ((74, 205, 96, 12), (352, 106, 96, 12)))
        # the toolbar: what the battle is, the round, what is asked for, and at its right the figure of the menu
        self.assertEqual([getattr(ui, name).geometry().getRect() for name in (
            'mode_label', 'round_label', 'prompt_label', 'more_button')], [(16, 0, 150, 40), (170, 7, 120, 26), (300, 6, 440, 28), (1088, 6, 28, 28)])
        # the board: the log under its head, the states under the field, the moves' title and cards, the team
        self.assertEqual([getattr(ui, name).geometry().getRect() for name in (
            'log_head', 'log', 'cond_panel', 'moves_label', 'moves_title', 'powers_box', 'switch_label', 'team_title')],
                         [(612, 40, 506, 28), (612, 68, 506, 578), (12, 420, 600, 28), (12, 457, 20, 20), (40, 456, 572, 22),
                          (12, 454, 600, 26), (12, 653, 20, 20), (40, 652, 400, 22)])
        self.assertEqual([move.geometry().getRect() for move in ui.moves],
                         [(12, 484, 295, 76), (317, 484, 295, 76), (12, 568, 295, 76), (317, 568, 295, 76)])
        # a team card is 176 x 58 as it is seen; the 8 above are the room of its tag, set half over the card's edge
        self.assertEqual([slot.geometry().getRect() for slot in ui.pkm_switch],
                         [(12 + 186 * i, 670, 176, 66) for i in range(6)])
        # the three buttons of the animations (ui/fx_player.py): in the toolbar at its right, 28 each and 3 apart, 6 before the figure
        self.assertEqual(self._rects((ui.fx.anim_box, ui.fx.sound_box, ui.fx.speed_box)), [(992, 6, 28, 28), (1023, 6, 28, 28), (1054, 6, 28, 28)])
        for box in (ui.fx.anim_box, ui.fx.sound_box, ui.fx.speed_box, ui.more_button, ui.round_label, ui.prompt_label, ui.mode_label):
            self.assertIs(box.parent(), ui.toolbar, box.objectName())
        for widget in (ui.log, ui.log_head, ui.cond_panel, ui.moves_label, ui.moves_title, ui.powers_box, ui.switch_label,
                       ui.team_title) + tuple(ui.moves) + tuple(ui.pkm_switch):
            self.assertIs(widget.parent(), ui, widget.objectName())
        # what says what the sections are: the window's words (ui/format.py LABELS), as the page's are
        from ui.format import LABELS
        self.assertEqual((ui.moves_title.text(), ui.team_title.text(), ui.log_head.text()), (LABELS['moves'], LABELS['team'], LABELS['log']))
        self.assertFalse(hasattr(ui, 'drawer') or hasattr(ui, 'load_replay_button'))       # no drawer, no Load

    def test_the_label_of_the_moves_is_two_swords_and_says_nothing(self):
        """Before the title of the moves: the lobby's figure of a battle, two swords crossed, 14 pixels, with no
        box of its own and no word -- as the team's is a Poké Ball (the user's word of 2026-12-13); its tooltip
        names the row (the page's #moves_label, before the title's word).  It stands above the box of the powers,
        which lies over the title's whole row: the tooltip is the figure's, not the box's."""
        ui = self._window(online=False)
        label = ui.moves_label
        self.assertEqual((label.objectName(), label.geometry().getRect(), label.text(), label.toolTip()),
                         ('MovesLabel', (12, 457, 20, 20), '', 'Moves'))
        pixmap = label.pixmap()
        self.assertFalse(pixmap.isNull())
        self.assertEqual((round(pixmap.width() / pixmap.devicePixelRatio()), round(pixmap.height() / pixmap.devicePixelRatio())), (14, 14))
        # the order of the window's children is the order they are painted in: raise_ moved the figure past the box of
        # the powers when it was raised (the box was made before it) -- above it; the widgets made after it follow
        # it in the order, and none of them lies over it
        order = ui.children()
        self.assertGreater(order.index(label), order.index(ui.powers_box))
        self.assertNotIn('MovesLabel', ui.styleSheet())
        # the title's word stands 28 right of the figure, as the team's does
        self.assertEqual((ui.moves_title.geometry().x() - label.geometry().x(), ui.team_title.geometry().x() - ui.switch_label.geometry().x()), (28, 28))

    def test_the_label_of_the_team_is_a_poke_ball_and_says_nothing(self):
        """Before the title of the team: a drawn Poké Ball, 14 pixels, with no box of its own and no word; its tooltip names the
        row (the page's #switch_label, before the title's word)."""
        ui = self._window(online=False)
        label = ui.switch_label
        self.assertEqual((label.objectName(), label.geometry().getRect(), label.text(), label.toolTip()),
                         ('SwitchLabel', (12, 653, 20, 20), '', 'Switch'))
        pixmap = label.pixmap()
        self.assertFalse(pixmap.isNull())
        self.assertEqual((round(pixmap.width() / pixmap.devicePixelRatio()), round(pixmap.height() / pixmap.devicePixelRatio())), (14, 14))
        self.assertEqual((label.frameShape(), label.autoFillBackground()), (QFrame.NoFrame, False))
        self.assertNotIn('SwitchLabel', ui.styleSheet())
        self.assertFalse(hasattr(ui, 'label'))                      # the SWITCH caption is gone with it

    def test_the_powers_are_two_small_switches_with_the_marks_in_them(self):
        """Mega and Z-Move: two switches at the right of the moves' title (until the redesign of 2026-12-12 two upright buttons in
        a column at the left of the moves), each with the mark of the power in it (the assets' powers/mega.png and z.png, both
        18 x 18) and no word; on show only where the one on the field can take the power -- nothing is on the field yet, and
        neither is; grey where a power cannot be used now, its mark faint (45 % of its opacity and 30 % of its colour, as the
        page has it)."""
        ui = self._window(online=False)
        mega, z = ui.mega, ui.z_move
        self.assertEqual([(b.objectName(), b.isCheckable(), b.text(), b.isChecked(), b.isEnabled()) for b in (mega, z)],
                         [('MegaBtn', True, '', False, False), ('ZMoveBtn', True, '', False, False)])
        self.assertEqual([(b.iconSize().width(), b.iconSize().height(), b.icon().isNull(), b.property('noMark')) for b in (mega, z)],
                         [(18, 18, False, None), (18, 18, False, None)])
        self.assertEqual((mega.toolTip(), z.toolTip()), ('Mega Evolution: cannot be used now.', 'Z-Move: cannot be used now.'))
        self.assertEqual((mega.isHidden(), z.isHidden(), ui.powers_box.isHidden(), ui.powers_box.geometry().getRect()),
                         (True, True, True, (12, 454, 600, 26)))
        for button in (mega, z):
            normal = button.icon().pixmap(button.iconSize(), QIcon.Normal).toImage().convertToFormat(QImage.Format_ARGB32)
            faint = button.icon().pixmap(button.iconSize(), QIcon.Disabled).toImage().convertToFormat(QImage.Format_ARGB32)
            solid = [(x, y) for x in range(normal.width()) for y in range(normal.height()) if normal.pixelColor(x, y).alpha() == 255]
            self.assertTrue(solid)
            self.assertTrue(all(abs(faint.pixelColor(x, y).alpha() - 0.45 * 255) <= 1 for x, y in solid))

            def spread(image, x, y):                 # how far the colours of a pixel are apart: none, once it is grey
                rgb = image.pixelColor(x, y).getRgb()[:3]
                return max(rgb) - min(rgb)

            self.assertTrue(all(spread(faint, x, y) <= 0.3 * spread(normal, x, y) + 3 for x, y in solid))

    def test_the_switches_are_on_show_only_where_the_one_on_the_field_can_take_the_power(self):
        """``masks.mega`` and ``masks.z`` of the view model say whether the one on the field can take the power at all, whatever is
        asked: only then is the switch on show (the design of 2026-12-12); whether it can be used now is still disabled."""
        from tests.test_ui_status import _state
        ui = self._window(online=False)
        state = _state()
        state['my_team']['masks'].update(mega=True, z=[False, True, False, False])
        ui.update(state, None)                                   # nothing is asked
        self.assertEqual((ui.mega.isHidden(), ui.z_move.isHidden(), ui.powers_box.isHidden(),
                          ui.mega.isEnabled(), ui.z_move.isEnabled()), (False, False, False, False, False))
        # together at the right of the title, Mega then Z-Move, 6 apart (the page's .ph-tools)
        self.assertEqual((ui.mega.geometry().getRect(), ui.z_move.geometry().getRect()), ((518, 0, 38, 26), (562, 0, 38, 26)))
        self.assertEqual(ui.z_move.geometry().right() + 1, ui.powers_box.width())
        ui.update(state, Signal.Move)
        self.assertEqual((ui.mega.isEnabled(), ui.z_move.isEnabled()), (True, True))
        state['my_team']['masks'].update(mega=False)                 # it has evolved, or holds no stone
        ui.update(state, Signal.Move)
        self.assertEqual((ui.mega.isHidden(), ui.z_move.isHidden(), ui.powers_box.isHidden()), (True, False, False))
        state['my_team']['masks'].update(z=[False] * 4)
        ui.update(state, Signal.Move)
        self.assertEqual((ui.mega.isHidden(), ui.z_move.isHidden(), ui.powers_box.isHidden()), (True, True, True))
        state['my_team']['pivot'] = -1                              # nothing on the field
        ui.update(state, Signal.Switch)
        self.assertEqual((ui.mega.isHidden(), ui.z_move.isHidden()), (True, True))
    def test_where_a_mark_is_missing_the_button_says_the_power_s_name(self):
        """Without the assets' file a button is not empty: it says the power's name (the page's .no-mark)."""
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(client_ui, 'assets_root', tmp + os.sep):
                ui = self._window(online=False)
        self.assertEqual([(b.text(), b.property('noMark'), b.icon().isNull()) for b in (ui.mega, ui.z_move)],
                         [('Mega', True, True), ('Z-Move', True, True)])

    # what the two switches show over the pictures of ``_assets_tree``: the marks in the switches' box, 18 x 18
    # (until the redesign of 2026-12-12 the buttons were 52 wide and the marks 38 x 38 and 40 x 50)
    MEGA_MARK = (((18, 18), _tone('#ff0000'), _tone('#ff0000')), '', None)
    Z_MARK = (((18, 18), _tone('#ff9100'), _tone('#ff9100')), '', None)
    # a stone's 80 x 40 fitted into the box of a stone's picture, 18 x 18 on both switches (client_ui._STONE_BOX),
    # keeping its proportions
    STONE_IN_MEGA = STONE_IN_Z = (((18, 9), _tone('#00c853'), _tone('#2962ff')), '', None)

    def _window_over(self, assets):
        """A window whose assets are ``_assets_tree``'s, for as long as the test runs."""
        patcher = patch.object(client_ui, 'assets_root', assets)
        patcher.start()
        self.addCleanup(patcher.stop)
        return self._window(online=False)

    @classmethod
    def _shown(cls, button):
        """What a power button shows: its picture -- the size and the colour a fifth of the way in from each side,
        None where it has none -- its word, and whether the assets had no picture for it (noMark)."""
        icon = button.icon()
        if icon.isNull():
            return (None, button.text(), button.property('noMark'))
        image = icon.pixmap(button.iconSize()).toImage()
        w, h = image.width(), image.height()
        ends = tuple(_tone(image.pixelColor(x, h // 2).name()) for x in (w // 5, w * 4 // 5))
        return (((w, h),) + ends, button.text(), button.property('noMark'))

    def test_the_stone_the_one_on_the_field_holds_is_the_mark_of_the_power_that_takes_it(self):
        """With the state of a battle: the Mega switch shows the picture of the Mega Stone the Pokémon on the field
        holds (the assets' powers/mega/<the stone's name>.png), fitted into the box of a stone's picture (18 x 18)
        keeping its proportions -- the marks keep theirs; the Z-Move switch keeps its own mark, which takes a
        Z-Crystal only -- and the other way round for one that holds a Z-Crystal.  Another item, none: the marks.  The tooltip still names the power; no button has a word.
        Where the power cannot be used now the stone is faint, as the mark is: 45 % of its opacity and 30 % of its
        colour."""
        from tests.test_ui_status import _state
        with tempfile.TemporaryDirectory() as tmp:
            ui = self._window_over(_assets_tree(tmp, stones=[('mega', 'abomasite'), ('z', 'electrium_z')]))
            state = _state()
            state['my_team']['masks'] = {'switch': True, 'move': [True] * 4, 'mega': True, 'z': [True] * 4}
            for item, mega, z in (('Abomasite', self.STONE_IN_MEGA, self.Z_MARK),
                                  ('Electrium Z', self.MEGA_MARK, self.STONE_IN_Z),
                                  ('Leftovers', self.MEGA_MARK, self.Z_MARK),
                                  (None, self.MEGA_MARK, self.Z_MARK)):
                state['my_team']['pkms'][0]['item'] = item
                ui.update(state, Signal.Move)
                self.assertEqual((self._shown(ui.mega), self._shown(ui.z_move)), (mega, z), item)
            self.assertEqual((ui.mega.isEnabled(), ui.z_move.isEnabled(), ui.mega.toolTip(), ui.z_move.toolTip()),
                             (True, True, 'Mega Evolution: press, then click the move that is to use it.',
                              'Z-Move: press, then click a move that can become a Z move.'))
            state['my_team']['pkms'][0]['item'] = 'Abomasite'
            state['my_team']['masks'].update(mega=False)                 # it cannot Mega Evolve now: the stone, faint
            ui.update(state, Signal.Move)
            self.assertEqual((ui.mega.isEnabled(), ui.mega.toolTip()), (False, 'Mega Evolution: cannot be used now.'))
            stone = ui.mega.icon().pixmap(ui.mega.iconSize(), QIcon.Normal).toImage().convertToFormat(QImage.Format_ARGB32)
            faint = ui.mega.icon().pixmap(ui.mega.iconSize(), QIcon.Disabled).toImage().convertToFormat(QImage.Format_ARGB32)
            solid = [(x, y) for x in range(stone.width()) for y in range(stone.height()) if stone.pixelColor(x, y).alpha() == 255]
            self.assertTrue(solid)
            self.assertTrue(all(abs(faint.pixelColor(x, y).alpha() - 0.45 * 255) <= 1 for x, y in solid))

            def spread(image, x, y):                                     # how far the colours of a pixel are apart
                rgb = image.pixelColor(x, y).getRgb()[:3]
                return max(rgb) - min(rgb)

            self.assertTrue(all(spread(faint, x, y) <= 0.3 * spread(stone, x, y) + 3 for x, y in solid))

    def test_the_mark_follows_the_one_on_the_field_and_what_it_holds_and_is_set_again_where_the_stone_changed_only(self):
        """At every state the mark is the stone the one on the field holds, and where that is the same as before the
        button is left alone.  A stone the assets have no picture of, another item, none (Knock Off, a berry eaten),
        nothing on the field: the power's own mark again."""
        from tests.test_ui_status import _state
        with tempfile.TemporaryDirectory() as tmp:
            ui = self._window_over(_assets_tree(tmp, stones=[('mega', 'abomasite')]))
            state = _state()
            mine = state['my_team']['pkms']
            set_again = []
            real = ui._power_show

            def count(button, file, fitted):                             # what the window set again, and when
                set_again.append((button.objectName(), file))
                real(button, file, fitted)

            def comes(pivot, item):
                """The next state -- the Pokémon ``pivot`` on the field and holding ``item`` -- and what the window
                set again for it."""
                if pivot >= 0:
                    mine[pivot]['item'] = item
                state['my_team']['pivot'] = pivot
                del set_again[:]
                ui.update(state, Signal.Move)
                return self._shown(ui.mega), sorted(set_again)

            stone_again = [('MegaBtn', 'mega/abomasite.png'), ('ZMoveBtn', 'z.png')]
            mark_again = [('MegaBtn', 'mega.png'), ('ZMoveBtn', 'z.png')]
            with patch.object(ui, '_power_show', count):
                self.assertEqual(comes(0, 'Abomasite'), (self.STONE_IN_MEGA, stone_again))
                self.assertEqual(comes(0, 'Abomasite'), (self.STONE_IN_MEGA, []))
                self.assertEqual(comes(0, None), (self.MEGA_MARK, mark_again))
                self.assertEqual(comes(0, 'Abomasite'), (self.STONE_IN_MEGA, stone_again))
                self.assertEqual(comes(0, 'Leftovers'), (self.MEGA_MARK, mark_again))
                self.assertEqual(comes(1, 'Charizardite X'), (self.MEGA_MARK, mark_again))    # the assets have no picture of it
                self.assertEqual(comes(1, 'Charizardite X'), (self.MEGA_MARK, []))
                self.assertEqual(comes(-1, None), (self.MEGA_MARK, mark_again))                # nothing on the field
                self.assertEqual(comes(-1, None), (self.MEGA_MARK, []))
                self.assertEqual(comes(1, 'Abomasite'), (self.STONE_IN_MEGA, stone_again))
            self.assertEqual(self._shown(ui.z_move), self.Z_MARK)                            # the Z-Move button throughout

    def test_where_the_assets_have_no_picture_of_a_stone_the_mark_of_the_power_is_and_where_they_have_neither_its_name(self):
        """A stone the assets hold no picture of is to a button as any other item: the power's own mark.  Where the
        assets have neither, it says the power's name, stone or no stone."""
        from tests.test_ui_status import _state
        state = _state()
        state['my_team']['pkms'][0]['item'] = 'Abomasite'
        with tempfile.TemporaryDirectory() as tmp:
            ui = self._window_over(_assets_tree(tmp))                    # the marks, no picture of the stone
            ui.update(state, Signal.Move)
            self.assertEqual([self._shown(b) for b in (ui.mega, ui.z_move)], [self.MEGA_MARK, self.Z_MARK])
        with tempfile.TemporaryDirectory() as tmp:
            ui = self._window_over(_assets_tree(tmp, marks=False))       # nothing of the powers
            ui.update(state, Signal.Move)
            self.assertEqual([self._shown(b) for b in (ui.mega, ui.z_move)], [(None, 'Mega', True), (None, 'Z-Move', True)])

    def test_the_stone_stays_while_the_turn_is_played_and_gives_way_to_the_mark_where_the_window_is_cleared(self):
        """The powers are turned off once an action is sent and when a battle is over: the stone stays on the button, grey.
        Another battle in the window (flush_ui): nothing is on the field, the powers carry their own marks."""
        from tests.test_ui_status import _state
        with tempfile.TemporaryDirectory() as tmp:
            ui = self._window_over(_assets_tree(tmp, stones=[('mega', 'abomasite')]))
            state = _state()
            state['my_team']['pkms'][0]['item'] = 'Abomasite'
            ui.update(state, Signal.Move)
            ui.send_action(ActionType.Common, 0)
            self.assertEqual((ui.mega.isEnabled(), self._shown(ui.mega)), (False, self.STONE_IN_MEGA))
            state['loser'] = 'Satoshi'                                    # the battle is over
            ui.update(state, Signal.End)
            self.assertEqual((ui.mega.isEnabled(), self._shown(ui.mega)), (False, self.STONE_IN_MEGA))
            ui.flush_ui()                                                 # another battle in the window
            self.assertEqual((self._shown(ui.mega), self._shown(ui.z_move)), (self.MEGA_MARK, self.Z_MARK))


    def test_the_menu_of_the_battle_is_a_list_behind_the_figure_in_the_toolbar(self):
        """Since the redesign of 2026-12-12 the menu of the battle is in the window: its four buttons in a list under the "more"
        figure at the right of the toolbar, shut until the figure is pressed (until then the menu was a panel beside the
        window, always on show, and the frame of a window of its own held the two).  A window of its own is shown in a frame
        that is the window alone.  Online, Connect is the first of the four.  The figure opens the list under it, level with its
        right edge, and shuts it; a press of one of its buttons shuts it too (their slots call ``menu_shut``)."""
        ui = self._window()                              # online: Connect is the first of the four buttons
        frame = ui._frame
        self.assertEqual((frame.size(), ui.pos(), ui.geometry().getRect()), (QSize(1130, 744), QPoint(0, 0), (0, 0, 1130, 744)))
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        self.assertEqual([b.objectName() for b in menu], ['ConnectBtn', 'SurrenderBtn', 'RematchBtn', 'ReplayBtn'])
        self.assertEqual([b.text() for b in menu], ['Connect', 'Forfeit', 'Rematch', 'Replay'])
        # shut: none of the four is on show, and the figure is
        self.assertEqual((ui.menu_is_open, ui.battle_menu.isVisible(), [b.isHidden() for b in menu], ui.more_button.isHidden()),
                         (False, False, [True] * 4, False))
        self.assertTrue(all(b.parent() is ui.battle_menu for b in menu))
        self.assertEqual((frame.isVisible(), ui.isVisible(), ui.more_button.isVisible()), (True, True, True))
        self.assertEqual((frame.windowTitle(), frame.windowIcon().cacheKey() == ui.windowIcon().cacheKey()), ('Pokémon Battle Env', True))
        self.assertEqual((ui.log.geometry().getRect(), ui.log_head.geometry().getRect(), ui.cond_panel.geometry().getRect()),
                         ((612, 68, 506, 578), (612, 40, 506, 28), (12, 420, 600, 28)))
        # the figure opens the list under it, its right edge level with the figure's
        ui.menu_toggle()
        self.app.processEvents()
        corner = ui.more_button.mapToGlobal(QPoint(ui.more_button.width(), ui.more_button.height() - 4))
        self.assertEqual((ui.menu_is_open, ui.battle_menu.isVisible(), [b.isHidden() for b in menu], [b.isVisible() for b in menu]),
                         (True, True, [False] * 4, [True] * 4))
        self.assertLessEqual(abs(ui.battle_menu.x() + ui.battle_menu.width() - corner.x()), 2)   # the offscreen platform's 2 pixels of frame
        self.assertLessEqual(abs(ui.battle_menu.y() - corner.y()), 2)
        self.assertEqual([(b.width(), b.height()) for b in menu], [(150, 34)] * 4)
        # ... and pressed again shuts it, as does a press of one of the buttons of it (what their slots do first)
        ui.menu_toggle()
        self.assertEqual((ui.menu_is_open, ui.battle_menu.isVisible(), [b.isHidden() for b in menu]), (False, False, [True] * 4))
        ui.menu_toggle()
        ui.menu_shut()
        self.assertEqual((ui.menu_is_open, [b.isHidden() for b in menu]), (False, [True] * 4))
        # a press outside the list shuts it (Qt's way with a popup): the window is told, and the buttons are not on show
        ui.menu_toggle()
        self.app.processEvents()
        ui.battle_menu.hide()
        self.app.processEvents()
        self.assertEqual((ui.menu_is_open, [b.isHidden() for b in menu]), (False, [True] * 4))

    def test_once_the_battle_is_over_rematch_and_replay_stand_in_the_toolbar(self):
        """The battle over, the menu is no menu: Rematch and Replay (and Connect, online) stand in the toolbar itself, before the
        buttons of the animations; Forfeit and the figure are not on show.  Another battle (``flush_ui``): the menu is a list again."""
        from tests.test_ui_status import _state
        for online in (True, False):
            ui = self._window(online=online)
            menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
            state = _state()
            state['loser'] = 'Satoshi'
            ui.update(state, Signal.End)
            self.assertEqual([b.isHidden() for b in menu], [not online, True, False, False], online)
            self.assertEqual([b.parent() is ui.toolbar for b in menu], [True, False, True, True], online)   # Forfeit stays in the list
            self.assertEqual((ui.more_button.isHidden(), ui.battle_menu.isHidden(), ui.menu_is_open), (True, True, False), online)
            # their places: at the right of the toolbar, before the three buttons of the animations, 8 apart
            self.assertEqual([b.geometry().getRect() for b in (ui.replay_button, ui.rematch_button, ui.connect_button)],
                             [(882, 6, 110, 28), (764, 6, 110, 28), (646, 6, 110, 28)], online)
            self.assertLessEqual(ui.prompt_label.geometry().right(), ui.rematch_button.x() - 8, online)   # not over what is asked for
            ui.flush_ui()                                                 # another battle in the window
            self.assertEqual(([b.isHidden() for b in menu], ui.more_button.isHidden()), ([True] * 4, False), online)
            self.assertTrue(all(b.parent() is ui.battle_menu for b in menu), online)

    def test_while_a_replay_is_played_the_window_has_its_stop_in_the_toolbar(self):
        """A window playing a replay of its battle has Replay/Stop in the toolbar and nothing else of the menu; the replay
        over, the toolbar is as the battle left it."""
        from tests.test_ui_status import _state
        ui = self._window(online=False)
        self.addCleanup(ui._cancel_replay)
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        state = _state()
        snaps = [{'state': state, 'log': 'Round 1', 'action_required': None},
                 {'state': state, 'log': 'Round 2', 'action_required': None}]          # two: it stays on show after the first
        with contextlib.redirect_stdout(io.StringIO()):
            ui.open_replay('a_replay.pbr.gz', snaps)
        self.assertTrue(ui._replay_active)
        self.assertEqual([b.isHidden() for b in menu], [True, True, True, False])
        self.assertEqual((ui.replay_button.text(), ui.more_button.isHidden(), ui.replay_button.parent() is ui.toolbar,
                          ui.replay_button.isEnabled(), ui.prompt_label.text()), ('Stop', True, True, True, 'Replay · Round 3'))
        with contextlib.redirect_stdout(io.StringIO()):
            ui._cancel_replay()
        self.assertEqual([b.isHidden() for b in menu], [True] * 4)
        self.assertEqual((ui.replay_button.text(), ui.more_button.isHidden(), ui.replay_button.parent() is ui.battle_menu),
                         ('Replay', False, True))

    def test_a_window_that_is_not_online_has_no_connect_in_its_menu(self):
        ui = self._window(online=False)
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        self.assertTrue(ui.connect_button.isHidden())
        ui.menu_toggle()
        self.assertEqual([b.text() for b in menu if not b.isHidden()], ['Forfeit', 'Rematch', 'Replay'])

    def test_a_window_of_the_replay_has_its_replay_button_in_the_toolbar_and_nothing_else_of_the_menu(self):
        """The window of the replay has no menu but its Replay/Stop in the toolbar: its file comes from the lobby's row of the
        replay (``open_replay``).  Its frame is the window alone."""
        ui = self._window(online=False, replay_only=True)
        frame = ui._frame
        self.assertEqual((frame.size(), ui.pos()), (QSize(1130, 744), QPoint(0, 0)))
        self.assertEqual((ui.windowTitle(), frame.windowTitle()), ('Pokémon Battle Env — Replay',) * 2)
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        self.assertEqual([b.isHidden() for b in menu], [True, True, True, False])          # Replay only, in the toolbar
        self.assertTrue(all(b.parent() is ui.toolbar for b in (ui.rematch_button, ui.replay_button)))
        self.assertEqual((ui.more_button.isHidden(), ui.battle_menu.isHidden()), (True, True))
        self.assertFalse(any(b.isEnabled() for b in menu[1:]))
        ui.menu_toggle()                                   # the figure is not on show: nothing opens
        self.assertFalse(ui.battle_menu.isVisible())
    def test_a_window_of_the_lobby_s_page_has_no_frame(self):
        """On the lobby's page of the battle the window is not shown by itself and has no frame; since the redesign of 2026-12-12
        its menu is its own, in its toolbar (until then the lobby made a panel for the four buttons at the window's left:
        tests/test_ui_lobby.py)."""
        ui = self._window(online=False, embedded=True)
        self.assertIsNone(ui._frame)
        self.assertFalse(ui.isVisible())
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        self.assertEqual([b.parent() is ui.battle_menu for b in menu], [True] * 4)   # in the list behind the figure, shut
        self.assertEqual([b.isHidden() for b in menu], [True] * 4)
        self.assertIs(ui.battle_menu.parent(), ui.toolbar)

    def test_closing_the_window_closes_its_frame_and_closing_the_frame_the_window(self):
        for which in ('window', 'frame'):
            ui = self._window()
            frame = ui._frame
            self.assertEqual((frame.isVisible(), ui.isVisible()), (True, True), which)
            (ui.close if which == 'window' else frame.close)()
            self.assertFalse(ui.isVisible() or frame.isVisible(), which)
            self.assertTrue(ui._shutdown_battle_environment_done, which)     # the battle is stopped, once either way
            self.assertFalse(frame.closing, which)


class StonePicturesTests(unittest.TestCase):
    """What the assets carry of the stones (resource/assets/powers/mega/ and powers/z/): a picture of every Mega Stone of the
    engine's table and of every Z-Crystal -- the 18 of type and the 17 of single species -- under the name the clients give
    the item (``item_to_key``), and nothing else; each a PNG of 80 x 80.  The server tells the page the same list
    (tests/test_web_server.py: ``power_stones`` of ``/api/config``)."""

    def test_every_stone_has_its_picture_and_nothing_else_is_there(self):

        from engine.rules.items import MEGA_STONES as mega_stones, Z_CRYSTALS as z_crystals


        from data.keys import item_to_key

        from tests.test_web_server import Z_CRYSTALS_OF_SINGLE_SPECIES
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resource', 'assets', 'powers')
        self.assertEqual((len(mega_stones), len(z_crystals), len(Z_CRYSTALS_OF_SINGLE_SPECIES)), (47, 18, 17))
        for kind, stones in (('mega', mega_stones), ('z', list(z_crystals) + Z_CRYSTALS_OF_SINGLE_SPECIES)):
            there = sorted(name for name in os.listdir(os.path.join(root, kind)) if name.endswith('.png'))
            self.assertEqual(there, sorted(item_to_key(stone) + '.png' for stone in stones), kind)
            for name in there:
                with open(os.path.join(root, kind, name), 'rb') as f:
                    self.assertEqual(f.read(8), b'\x89PNG\r\n\x1a\n', name)
                image = QImage(os.path.join(root, kind, name))
                self.assertEqual((image.isNull(), image.width(), image.height()), (False, 80, 80), name)


class PowerTests(unittest.TestCase):
    """The two powers of a move (Mega, Z-Move) as the page has them (web/battle.js _press_power, _set_power, update): a press on
    one chooses the power the move clicked next is given, and takes the other back; pressed again, it is given up; what cannot
    be used is disabled and takes no press; with Z-Move only the moves that can be a Z move are left to click.  The powers can be
    used while a move is asked and the one on the field can take it -- grey while the turn is being played, as the moves are
    disabled."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from tests.test_ui_status import _state
        self.state = _state()                           # a mid-battle state, both sides on the field
        self.state['my_team']['masks'] = {'switch': True, 'move': [True] * 4, 'mega': True, 'z': [True, False, True, False]}
        with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
            self.ui = Client_UI(FakeClient(), 0, online=False, ask_setup=False)
        self.addCleanup(self.ui.close)
        self.addCleanup(self.app.processEvents)

    def moves(self):
        return [move.isEnabled() for move in self.ui.moves]

    def test_a_press_chooses_a_power_and_takes_the_other_back(self):
        ui = self.ui
        ui.update(self.state, Signal.Move)
        self.assertEqual((ui.mega.isEnabled(), ui.z_move.isEnabled(), ui.mega.isChecked(), ui.z_move.isChecked()), (True, True, False, False))
        self.assertEqual((ui.mega.toolTip(), ui.z_move.toolTip()),
                         ('Mega Evolution: press, then click the move that is to use it.', 'Z-Move: press, then click a move that can become a Z move.'))
        self.assertEqual(self.moves(), [True] * 4)
        ui.mega.click()
        self.assertEqual((ui.mega.isChecked(), ui.z_move.isChecked(), ui.gen_action_type(), self.moves()), (True, False, ActionType.Mega, [True] * 4))
        ui.z_move.click()
        self.assertEqual((ui.mega.isChecked(), ui.z_move.isChecked(), ui.gen_action_type(), self.moves()),
                         (False, True, ActionType.Z_Move, [True, False, True, False]))
        ui.z_move.click()                               # pressed again: given up
        self.assertEqual((ui.mega.isChecked(), ui.z_move.isChecked(), ui.gen_action_type(), self.moves()), (False, False, ActionType.Common, [True] * 4))
        ui.mega.click()
        ui.mega.click()                                 # pressed, with the other one already given up: given up as well
        self.assertEqual((ui.mega.isChecked(), ui.z_move.isChecked()), (False, False))

    def test_what_cannot_be_used_is_grey_and_takes_no_press(self):
        ui = self.ui
        self.state['my_team']['masks'].update(mega=False, z=[False] * 4)
        ui.update(self.state, Signal.Move)
        self.assertEqual((ui.mega.isEnabled(), ui.z_move.isEnabled(), ui.mega.toolTip(), ui.z_move.toolTip()),
                         (False, False, 'Mega Evolution: cannot be used now.', 'Z-Move: cannot be used now.'))
        ui.mega.click()
        ui.z_move.click()
        self.assertEqual((ui.mega.isChecked(), ui.z_move.isChecked(), self.moves()), (False, False, [True] * 4))

    def test_nothing_stays_pressed_once_the_next_state_comes_and_the_powers_are_grey_while_the_turn_is_played(self):
        ui = self.ui
        ui.update(self.state, Signal.Move)
        ui.mega.click()
        ui.update(self.state, Signal.Move)              # the next state of the same turn: the press is not kept
        self.assertEqual((ui.mega.isChecked(), ui.mega.isEnabled()), (False, True))
        ui.mega.click()
        ui.action_required = None                       # the move was sent: states come with every beat and nothing is asked
        ui.update(self.state)
        self.assertEqual((ui.mega.isChecked(), ui.mega.isEnabled(), ui.z_move.isEnabled()), (False, False, False))
        self.assertEqual(self.moves(), [True] * 4)      # nothing asked: the moves stay as they were (the page's rule too)
        ui.update(self.state, Signal.Move)
        ui.z_move.click()
        ui.send_action(ui.gen_action_type(), 0)         # the move is sent: all is given up until the next request
        self.assertEqual((ui.z_move.isChecked(), ui.z_move.isEnabled(), self.moves()), (False, False, [False] * 4))
        from tests.test_ui_status import _state
        ui.update(_state(loser='Satoshi'), Signal.End)  # the battle is over
        self.assertEqual((ui.mega.isEnabled(), ui.z_move.isEnabled(), ui.mega.isChecked()), (False, False, False))


if __name__ == '__main__':
    unittest.main()