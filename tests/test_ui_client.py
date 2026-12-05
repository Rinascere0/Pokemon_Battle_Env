# -*- coding: utf-8 -*-
"""Regression tests for the client UI state machine (offscreen, no display needed).

Covers three P0 fixes from docs/plans/UI_UX_REVIEW.md:
  * online Rematch clears the finished battle (log + replay snapshots),
  * the Connect button shows a pending state and recovers on error,
  * Load replay is refused while a live battle is in progress.
Plus the bundled-icon auto-extraction helper.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import io
import os
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QEvent, QObject, pyqtSignal, qInstallMessageHandler, Qt
from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtNetwork import QTcpSocket, QAbstractSocket
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from lib import const
from lib.const import Signal, ActionType
from main import client_ui
from main.client_ui import Client_UI
from main.team_selection import BattleSetup, TeamChoice


class FakeSignals(QObject):
    new_message = pyqtSignal(str)
    status_updated = pyqtSignal(str)


class FakeClient(object):
    """Minimal stand-in for main.client.Client (no network, no game thread)."""

    def __init__(self):
        self.signals = FakeSignals()
        self.socket = QTcpSocket()
        self.ui = None
        self.game = None
        self.rematch_requests = 0
        self.pending_choice = None
        self.my_name = 'BJK'          # what the engine would report as this seat's name
        self.local_battles = []       # (team, opponent level, rematch) of every battle asked for
        self.watching = []            # what the window asked of ``watch`` (the battle animated: main/client.py)
        self.shown = 0                # how many beats it said were shown (``presented``)

    def my_player_name(self):
        return self.my_name

    def watch(self, on):
        self.watching.append(bool(on))

    def presented(self):
        self.shown += 1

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
    def __init__(self, parent=None):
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

    def test_load_replay_blocked_during_live_battle(self):
        ui = _make_ui()
        ui._battle_started = True
        ui._battle_over = False
        self.assertFalse(ui._load_replay_allowed())
        warnings = []
        with patch.object(QMessageBox, 'warning',
                          staticmethod(lambda *a, **k: warnings.append(a))), \
                patch.object(QFileDialog, 'getOpenFileName',
                             staticmethod(lambda *a, **k: self.fail('file dialog opened'))):
            ui.on_load_replay_clicked()
        self.assertEqual(len(warnings), 1)
        # Once the battle is over, loading is allowed again.
        ui._battle_over = True
        self.assertTrue(ui._load_replay_allowed())

    def test_flush_resets_battle_flags(self):
        ui = _make_ui()
        ui._battle_started = True
        ui._battle_over = True
        ui.flush_ui()
        self.assertFalse(ui._battle_started)
        self.assertFalse(ui._battle_over)
        # Not connected and not started -> loading allowed.
        self.assertTrue(ui._load_replay_allowed())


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
        self.assertEqual(_StubTeamDialog.asked, [{'choose_opponent': False}])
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
        from main.client import Client
        from main.player import RandomPlayer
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
            deadline = time.time() + 10
            while time.time() < deadline and not ui.prompt_label.text():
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
        ui = _make_ui()
        foe = _pkm('Raichu', 0, status='par', vstatus=dict(self.VOLATILES))
        del foe['hp'], foe['maxhp']            # the other side is only known as a percentage
        tip = ui.pkm_to_tip(foe)
        self.assertIn('\nStatus: par\n', tip)
        self.assertTrue(tip.endswith('\nVStatus: confusion, leechseed'), tip)

    def test_own_side_lists_them_the_same_way(self):
        from tests.test_ui_status import _pkm
        ui = _make_ui()
        tip = ui.pkm_to_tip(_pkm('Pikachu', 1, status='brn', vstatus=dict(self.VOLATILES)))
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
            plain = ui.moves[2].styleSheet()       # U-turn, a Bug move
            ui.send_action(action_type, 2)
            self.assertFalse(ui.moves[2].isEnabled(), action_type)
            self.assertEqual(ui.moves[2].styleSheet(),
                             client_ui._qss_move_chosen(const.Color['bug']), action_type)
            # the next state from the engine takes the mark off again
            ui.update(_state(), None)
            self.assertEqual(ui.moves[2].styleSheet(), plain, action_type)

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

    def test_a_short_name_is_shown_in_full(self):
        cap = self._caption('Mew', 'F')
        self.assertEqual(cap.text(), 'Mew ♀ ' + self.LEVEL)
        self.assertEqual(cap.toolTip(), cap.text())

    def test_a_long_name_fits_the_tag_and_keeps_gender_and_level(self):
        cap = self._caption('Landorus-Therian', 'F')
        full = 'Landorus-Therian ♀ ' + self.LEVEL
        fm = QFontMetrics(cap.font())
        room = cap.width() - 16                          # the tag style's padding and border
        self.assertLessEqual(fm.boundingRect(cap.text()).width(), room, cap.text())
        if fm.boundingRect(full).width() <= room:
            self.assertEqual(cap.text(), full)           # it fits on this machine
        else:
            self.assertTrue(cap.text().endswith('♀ ' + self.LEVEL), cap.text())
            self.assertIn('…', cap.text())
        self.assertEqual(cap.toolTip(), full)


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
    """Where the battle window opens on the screen (UI_UX_REVIEW.md, item 15)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_the_window_opens_in_the_middle_of_the_screen(self):
        ui = _make_ui()
        screen = QApplication.primaryScreen()
        self.assertEqual(ui.pos(), screen.availableGeometry().center() - ui.rect().center())
        self.assertEqual(ui.size(), ui.minimumSize())        # it is still a fixed-size window


class BattleControlsTests(unittest.TestCase):
    """How the battle window is laid out since its menu went into a drawer at the right edge
    (ui/battle_widgets.py): the moves fill the lower left, one row is under them, and the drawer shows the
    menu when the pointer is on its tab and keeps it there while the tab is clicked.  The animation buttons
    alone are in tests/test_ui_fx.py."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self, online=True):
        # ask_setup=False: a window against the computer asks for its set-up otherwise, and that is the real
        # dialog (it keeps its choice where the player's own is); the places asked of here need none
        with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
            ui = Client_UI(FakeClient(), 0, online=online, ask_setup=False)
        self.addCleanup(ui.close)
        self.addCleanup(self.app.processEvents)
        return ui

    @staticmethod
    def _rects(widgets):
        return [widget.geometry().getRect() for widget in widgets]

    def _pointer(self, drawer, on):
        """The pointer comes onto the drawer's tab, or leaves the drawer: Qt tells it to every widget from
        the one under the pointer up to where the pointer came from or goes."""
        for widget in (drawer, drawer.handle):
            QApplication.sendEvent(widget, QEvent(QEvent.Enter if on else QEvent.Leave))

    def test_the_moves_fill_the_lower_left_and_one_row_is_under_them(self):
        """The moves are two columns as wide as the field above them (the column of buttons that stood at
        the left of the window is in the drawer now); under them Mega and Z-Move at the left and the three
        icon buttons at the right end of the row; the row of switches under that."""
        ui = self._window(online=False)
        self.assertEqual(self._rects(ui.moves), [(10, 382, 289, 98), (311, 382, 289, 98), (10, 490, 289, 98), (311, 490, 289, 98)])
        last = ui.moves[3].geometry()
        self.assertEqual(last.right(), ui.bg.geometry().right())           # as wide as the field above them
        self.assertEqual([(ui.mega.x(), ui.mega.y()), (ui.z_move.x(), ui.z_move.y())], [(16, 598), (126, 598)])
        buttons = (ui.fx.anim_box, ui.fx.sound_box, ui.fx.speed_box)
        self.assertEqual(self._rects(buttons), [(510, 598, 26, 26), (542, 598, 26, 26), (574, 598, 26, 26)])
        self.assertEqual(buttons[2].geometry().right(), last.right())      # the row ends with the moves
        self.assertEqual((ui.label.objectName(), self._rects((ui.label, ui.pkm_switch[0]))), ('SwitchTitle', [(18, 636, 96, 44), (108, 632, 156, 62)]))

    def test_the_switch_title_is_written_in_the_font_of_the_window(self):
        """SWITCH is a small letter-spaced caption in the window's own font, as its other captions are (it
        was in a display face of its own)."""
        ui = self._window(online=False)
        font = ui.label.font()
        self.assertEqual(ui.label.text(), 'SWITCH')
        self.assertEqual((font.family(), font.pointSize(), font.weight(), font.letterSpacingType()),
                         (client_ui._ui_font_family(), 10, QFont.Bold, QFont.AbsoluteSpacing))
        self.assertAlmostEqual(font.letterSpacing(), 1.4, places=1)

    def test_the_menu_of_the_battle_is_in_a_drawer_at_the_right_edge(self):
        ui = self._window()                              # online: Connect is the first of the five buttons
        drawer, log = ui.drawer, ui.log
        self.assertEqual([button.objectName() for button in drawer.buttons()],
                         ['ConnectBtn', 'SurrenderBtn', 'RematchBtn', 'ReplayBtn', 'LoadReplayBtn'])
        whole, tab = (612, 12, 506, 524), (1112, 316, 18, 88)
        # shut: the tab alone, upright in the middle of the right edge; the buttons out of sight
        self.assertEqual((drawer.geometry().getRect(), drawer.shown, drawer.pinned, drawer.panel.isHidden()), (tab, False, False, True))
        self.assertEqual([button.isVisible() for button in drawer.buttons()], [False] * 5)
        self.assertEqual(log.geometry().getRect(), whole)
        # the pointer on the tab: the menu lies over the right part of the log; nothing gives way
        self._pointer(drawer, True)
        self.assertEqual((drawer.shown, drawer.geometry().getRect(), drawer.panel.geometry().getRect()), (True, (956, 249, 174, 223), (0, 0, 156, 223)))
        self.assertEqual([button.text() for button in drawer.buttons() if button.isVisible()], ['Connect', 'Forfeit', 'Rematch', 'Replay', 'Load'])
        self.assertEqual(log.geometry().getRect(), whole)
        # the pointer gone: after a moment the tab is alone again
        self._pointer(drawer, False)
        QTest.qWait(drawer.LEAVE_MS + 60)
        self.assertEqual((drawer.shown, drawer.geometry().getRect()), (False, tab))
        # a click on the tab while the menu is shown pins it: the log and the conditions give it room
        self._pointer(drawer, True)
        QTest.mouseClick(drawer.handle, Qt.LeftButton)
        self.assertEqual((drawer.pinned, drawer.shown, drawer.handle.toolTip()), (True, True, 'Battle menu: pinned. Click to unpin.'))
        self.assertEqual((log.geometry().getRect(), ui.cond_panel.geometry().getRect()), ((612, 12, 332, 524), (612, 544, 332, 78)))
        self.assertEqual(self._rects((ui.cond_field, ui.cond_my, ui.cond_foe)), [(62, 3, 258, 22), (62, 27, 258, 22), (62, 51, 258, 22)])
        # it stays with the pointer gone...
        self._pointer(drawer, False)
        QTest.qWait(drawer.LEAVE_MS + 60)
        self.assertEqual((drawer.pinned, drawer.shown), (True, True))
        # ... until the tab is clicked again: the log has its width back at once, and the menu goes once the pointer is
        QTest.mouseClick(drawer.handle, Qt.LeftButton)
        self.assertEqual((drawer.pinned, drawer.shown, drawer.handle.toolTip(), log.geometry().getRect()), (False, True, 'Battle menu', whole))
        QTest.qWait(drawer.LEAVE_MS + 60)
        self.assertEqual((drawer.shown, drawer.geometry().getRect()), (False, tab))

    def test_a_window_that_is_not_online_has_no_connect_in_the_drawer(self):
        ui = self._window(online=False)
        drawer = ui.drawer
        drawer._show()
        self.assertEqual([button.text() for button in drawer.buttons() if button.isVisible()], ['Forfeit', 'Rematch', 'Replay', 'Load'])
        self.assertEqual(drawer.geometry().getRect(), (956, 268, 174, 184))


if __name__ == '__main__':
    unittest.main()