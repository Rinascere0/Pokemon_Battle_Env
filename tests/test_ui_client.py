# -*- coding: utf-8 -*-
"""Tests of the desktop battle window (``main/client_ui.py``, ``ui/battle_widgets.py``), offscreen.

Covers three P0 fixes from docs/plans/UI_UX_REVIEW.md:
  * online Rematch clears the finished battle (log + replay snapshots),
  * the Connect button shows a pending state and recovers on error,
  * the setup dialog is asked before a local battle and a cancelled one closes the window.
Plus the bundled-icon auto-extraction helper; the way to a file of a replay since the window's menu lost its Load
(``ask_replay_file``, ``open_replay``) and how one is saved (the file of ``session/replay.py``, stage 4, batch 4i);
the name tag of a Pokémon on the field in two parts; where the window opens (in a frame with the panel of its menu);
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
from PyQt5.QtGui import QColor, QFontMetrics, QIcon, QImage, QPainter
from PyQt5.QtNetwork import QTcpSocket, QAbstractSocket
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QFrame, QMessageBox

from lib import const
from lib.const import Signal, ActionType
from main import client_ui
from main.client_ui import Client_UI
from ui import styles as ui_styles
from ui.format import pkm_to_tip
from main.team_selection import BattleSetup, TeamChoice
from session import replay as pbr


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
            plain = ui.moves[2].styleSheet()       # U-turn, a Bug move
            ui.send_action(action_type, 2)
            self.assertFalse(ui.moves[2].isEnabled(), action_type)
            self.assertEqual(ui.moves[2].styleSheet(),
                             ui_styles._qss_move_chosen(const.Color['bug']), action_type)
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
    """Where the battle window opens on the screen (UI_UX_REVIEW.md, item 15), in the frame that holds it and the panel
    of its menu (``ui/battle_widgets.py``)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_the_window_opens_in_the_middle_of_the_screen_with_the_panel_beside_it(self):
        ui = _make_ui()                               # online: the panel has four buttons
        frame = ui._frame
        self.addCleanup(ui.close)
        self.addCleanup(self.app.processEvents)
        screen = QApplication.primaryScreen()
        self.assertEqual(frame.pos(), screen.availableGeometry().center() - frame.rect().center())
        self.assertEqual((frame.size(), ui.size(), ui.minimumSize(), ui.pos()), (QSize(1252, 720), QSize(1130, 720), QSize(1130, 720), QPoint(116, 0)))
        self.assertEqual((frame.isVisible(), ui.isVisible()), (True, True))      # it is still a fixed-size window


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
    """How the battle window is laid out, as the page's is (``web/client.css``; the places are read from that style sheet here):
    the field and the right column 12 under the window's top, two rows of moves under the field with the two powers in a column
    at their left, the row of switches under them with a Poké Ball at its left, the three buttons of the animations at the
    field's top right.  The menu of the battle is a panel beside the window, always on show (``ui/battle_widgets.py``): a window
    of its own is shown in a frame with it (``python run.py --menu``), a window of the lobby's page has none and the lobby makes
    it, and a window of the replay has no menu -- the lobby's row of the replay asks for the file (2026-12-07; there was a drawer
    at the window's right edge with a tab, and a Load).  What the animation buttons do is in tests/test_ui_fx.py; where the plates
    of the field stand in tests/test_ui_status.py and tests/test_ui_fx.py."""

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

    def test_the_window_is_laid_out_as_the_page_s_style_sheet_says(self):
        """Every part of the window that stands still is where ``web/client.css`` puts it in the page's window (1130 x 720)."""
        rules, ui = _page_rules(), self._window(online=False)
        parts = [(getattr(ui, name), where, size) for name, where, size in (
            ('bg', '.field-backdrop', None), ('left_margin', '#left_margin', '.side-vignette'),
            ('right_margin', '#right_margin', '.side-vignette'), ('log', '.battle-log', None), ('cond_panel', '.cond-panel', None),
            ('round_label', '.round-badge', None), ('prompt_label', '.turn-prompt', None),
            ('mega', '#mega', '.power'), ('z_move', '#z_move', '.power'), ('switch_label', '.slot-label', None))]
        parts += [(move, '#move_%d' % i, '.move') for i, move in enumerate(ui.moves)]
        parts += [(slot, '#pkm_switch_%d' % i, '.slot') for i, slot in enumerate(ui.pkm_switch)]
        parts += [(thumb, '#mypkm_mini_%d' % i, '.pkm-thumb') for i, thumb in enumerate(ui.mypkm_mini)]
        parts += [(thumb, '#foepkm_mini_%d' % i, '.pkm-thumb') for i, thumb in enumerate(ui.foepkm_mini)]
        for widget, where, size in parts:
            self.assertEqual(widget.geometry().getRect(), _page_box(rules, where, size), where)
        # the three buttons of the animations (ui/fx_player.py): a row where .fx-toggles is, each .fx-button, the strip's gap apart
        x, y, _, _ = _page_box(rules, '.fx-toggles')
        side = round(float(rules['.fx-button']['width'].rstrip('px')))
        gap = round(float(rules['.fx-toggles']['gap'].rstrip('px')))
        self.assertEqual(self._rects((ui.fx.anim_box, ui.fx.sound_box, ui.fx.speed_box)),
                         [(x + i * (side + gap), y, side, side) for i in range(3)])
        self.assertFalse(hasattr(ui, 'drawer') or hasattr(ui, 'load_replay_button'))       # no drawer, no Load

    def test_the_label_of_the_slots_is_a_poke_ball_and_says_nothing(self):
        """At the left of the row of switches, in the column of the powers and as high as a slot: a drawn Poké Ball, 32 pixels,
        with no box of its own and no word; its tooltip names the row (the page's #switch_label)."""
        ui = self._window(online=False)
        label = ui.switch_label
        self.assertEqual((label.objectName(), label.geometry().getRect(), label.text(), label.toolTip()),
                         ('SwitchLabel', (10, 644, 52, 62), '', 'Switch'))
        pixmap = label.pixmap()
        self.assertFalse(pixmap.isNull())
        self.assertEqual((round(pixmap.width() / pixmap.devicePixelRatio()), round(pixmap.height() / pixmap.devicePixelRatio())), (32, 32))
        self.assertEqual((label.frameShape(), label.autoFillBackground()), (QFrame.NoFrame, False))
        self.assertNotIn('SwitchLabel', ui.styleSheet())
        self.assertFalse(hasattr(ui, 'label'))                      # the SWITCH caption is gone with it

    def test_the_powers_are_two_upright_buttons_with_the_marks_in_them(self):
        """Mega and Z-Move: two buttons in a column at the left of the moves, one to a row and as high as it, with the mark of the
        power in each (the assets' powers/mega.png, 38 x 38; z.png, 40 x 50) and no word; grey where a power cannot be used now,
        its mark faint (45 % of its opacity and 30 % of its colour, as the page has it)."""
        ui = self._window(online=False)
        mega, z = ui.mega, ui.z_move
        self.assertEqual([(b.objectName(), b.geometry().getRect(), b.isCheckable(), b.text(), b.isChecked(), b.isEnabled()) for b in (mega, z)],
                         [('MegaBtn', (10, 394, 52, 114), True, '', False, False), ('ZMoveBtn', (10, 518, 52, 114), True, '', False, False)])
        self.assertEqual([(b.iconSize().width(), b.iconSize().height(), b.icon().isNull(), b.property('noMark')) for b in (mega, z)],
                         [(38, 38, False, None), (40, 50, False, None)])
        self.assertEqual((mega.toolTip(), z.toolTip()), ('Mega Evolution: cannot be used now.', 'Z-Move: cannot be used now.'))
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

    def test_where_a_mark_is_missing_the_button_says_the_power_s_name(self):
        """Without the assets' file a button is not empty: it says the power's name (the page's .no-mark)."""
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(client_ui, 'assets_root', tmp + os.sep):
                ui = self._window(online=False)
        self.assertEqual([(b.text(), b.property('noMark'), b.icon().isNull()) for b in (ui.mega, ui.z_move)],
                         [('Mega', True, True), ('Z-Move', True, True)])

    # what the two buttons show over the pictures of ``_assets_tree``
    MEGA_MARK = (((38, 38), _tone('#ff0000'), _tone('#ff0000')), '', None)
    Z_MARK = (((40, 50), _tone('#ff9100'), _tone('#ff9100')), '', None)
    # a stone's 80 x 40 fitted into the box of a stone's picture, 48 x 48 on both buttons (client_ui._STONE_BOX) --
    # as wide as the button, wider than the marks' boxes
    STONE_IN_MEGA = STONE_IN_Z = (((48, 24), _tone('#00c853'), _tone('#2962ff')), '', None)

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
        """With the state of a battle: the Mega button shows the picture of the Mega Stone the Pokémon on the field
        holds (the assets' powers/mega/<the stone's name>.png), fitted into a square box as wide as the button
        (48 x 48) keeping its proportions -- the marks keep their boxes, 38 x 38 and 40 x 50; the Z-Move button keeps
        its own mark, which takes a Z-Crystal only -- and the other way round for one that
        holds a Z-Crystal.  Another item, none: the marks.  The tooltip still names the power; no button has a word.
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

    def test_the_menu_of_the_battle_is_a_panel_beside_the_window(self):
        """A window of its own is shown in a frame: the window in the middle of it and, at its left -- flush with it, 6 of air on
        either side of the two -- the panel of the menu, 110 wide and always on show, its four buttons (84 x 28, 6 apart) with
        their middle level with the middle of the first row of the moves (451).  Online, Connect is the first.  The menu takes no
        room of the window's."""
        ui = self._window()                              # online: Connect is the first of the four buttons
        frame, panel = ui._frame, ui._frame.panel
        self.assertEqual((frame.size(), ui.pos(), ui.geometry().getRect()), (QSize(1252, 720), QPoint(116, 0), (116, 0, 1130, 720)))
        self.assertEqual((panel.geometry().getRect(), panel.parent()), ((6, 376, 110, 150), frame))
        self.assertEqual((panel.x() + panel.width(), panel.y() + panel.height() // 2 - ui.y()), (ui.x(), 451))
        buttons = panel.buttons()
        self.assertEqual([b.objectName() for b in buttons], ['ConnectBtn', 'SurrenderBtn', 'RematchBtn', 'ReplayBtn'])
        self.assertEqual([b.text() for b in buttons if not b.isHidden()], ['Connect', 'Forfeit', 'Rematch', 'Replay'])
        self.assertEqual([(b.geometry().getRect(), b.parent() is panel, b.isVisible()) for b in buttons],
                         [((13, 10 + 34 * i, 84, 28), True, True) for i in range(4)])     # 12 of padding and the edge of 1
        self.assertEqual((frame.isVisible(), ui.isVisible(), panel.isVisible()), (True, True, True))
        self.assertEqual((frame.windowTitle(), frame.windowIcon().cacheKey() == ui.windowIcon().cacheKey()), ('Pokémon Battle Env', True))
        self.assertEqual((ui.log.geometry().getRect(), ui.cond_panel.geometry().getRect()), ((612, 12, 506, 534), (612, 554, 506, 78)))

    def test_a_window_that_is_not_online_has_no_connect_in_the_panel(self):
        ui = self._window(online=False)
        panel = ui._frame.panel
        self.assertEqual([b.text() for b in panel.buttons() if not b.isHidden()], ['Forfeit', 'Rematch', 'Replay'])
        self.assertEqual((panel.geometry().getRect(), panel.y() + panel.height() // 2 - ui.y()), ((6, 393, 110, 116), 451))
        self.assertTrue(ui.connect_button.isHidden())

    def test_a_window_of_the_replay_has_no_menu(self):
        """The window of the replay has no panel and no button on show: its file comes from the lobby's row of the replay
        (``open_replay``).  Its frame is the window alone."""
        ui = self._window(online=False, replay_only=True)
        frame = ui._frame
        self.assertEqual((frame.size(), frame.panel, ui.pos()), (QSize(1130, 720), None, QPoint(0, 0)))
        self.assertEqual((ui.windowTitle(), frame.windowTitle()), ('Pokémon Battle Env — Replay',) * 2)
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        self.assertTrue(all(b.isHidden() and b.parent() is ui for b in menu))          # no button on show
        self.assertFalse(any(b.isEnabled() for b in menu[1:]))
        self.assertNotIn('Replay mode', ui.log.toPlainText())     # nothing of a Load any more

    def test_a_window_of_the_lobby_s_page_has_no_frame(self):
        """On the lobby's page of the battle the window is not shown by itself and has no frame: the lobby makes the panel of
        a battle's window on that page (tests/test_ui_lobby.py)."""
        ui = self._window(online=False, embedded=True)
        self.assertIsNone(ui._frame)
        self.assertFalse(ui.isVisible())
        menu = (ui.connect_button, ui.surrender_button, ui.rematch_button, ui.replay_button)
        self.assertEqual([b.parent() is ui for b in menu], [True] * 4)        # the window's own until the lobby makes the panel
        self.assertEqual([b.isHidden() for b in menu], [True, False, False, False])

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
        from lib.const import mega_stones, z_crystals
        from lib.functions import item_to_key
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