# -*- coding: utf-8 -*-
"""Regression tests for the client UI state machine (offscreen, no display needed).

Covers three P0 fixes from docs/plans/UI_UX_REVIEW.md:
  * online Rematch clears the finished battle (log + replay snapshots),
  * the Connect button shows a pending state and recovers on error,
  * Load replay is refused while a live battle is in progress.
Plus the bundled-icon auto-extraction helper.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QObject, pyqtSignal, qInstallMessageHandler
from PyQt5.QtGui import QFontMetrics
from PyQt5.QtNetwork import QTcpSocket, QAbstractSocket
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from lib import const
from lib.const import Signal, ActionType
from main import client_ui
from main.client_ui import Client_UI
from main.team_selection import TeamChoice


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

    def my_player_name(self):
        return self.my_name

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

    def restart_local_battle(self):
        pass

    def request_surrender(self):
        pass

    def send_action(self, action_type, item):
        pass


class _StubTeamDialog(object):
    def __init__(self, parent=None):
        pass

    def exec_(self):
        return QDialog.Accepted

    def get_choice(self):
        return TeamChoice(mode='random')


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


if __name__ == '__main__':
    unittest.main()