# -*- coding: utf-8 -*-
"""Tests for the lobby (docs/LOBBY.md): the window ``python -m app``
opens.

What is checked, offscreen: its layout at the design's size and at the least size; that the
quick area of the sidebar and the battle centre (the setup dialog embedded as a page) are one
set-up, each side following the other; that both Start buttons start the same battle, with real
threads, and that the battle window is a page of the lobby (the lobby stays; the cross on the row
of the battle closes the window; a battle that is over makes way for the next); the replay; and the entry ``app.run``.
Also: online play from the lobby (the login, the window that connects with the lobby's team,
two lobbies that meet on the real game server and play); that a battle is started once at a
time; that the lobby writes its settings only when the sidebar is folded or unfolded; the
order Tab goes through the sidebar in; and that the battle centre reads the settings
again when the lobby is back, if a rematch changed them.
The dialog as a page is in ``tests/test_ui_setup.py`` (``EmbeddedDialogTests``).

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import faulthandler
import io
import os
import platform
import shutil
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QPoint, QRect, QSettings, Qt, QTimer, pyqtSignal, qVersion
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtNetwork import QTcpSocket
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QScrollArea, QWidget

import app.desktop as client_mod
import ui.battle_window as client_ui
import ui.dialogs.team_selection as team_selection
import app.run as run                                   # the entry ``python run.py`` starts (the root script is its shell)
import ui.games as games
import ui.lobby as lobby_mod
from ui.dialogs import setup_theme

from data.teams import TIERS, list_preset_team_ids

from app.desktop import Client
from ui.dialogs.login_diag import LoginDialog
from ai.players import RandomPlayer
from ui.dialogs.team_preview import STATUS_EMPTY, STATUS_INVALID, STATUS_VALID
from ui.dialogs.team_selection import BattleSetup, TeamChoice, TeamSelectionDialog
from tests.test_tiers import signature
from tests.test_ui_client import FakeClient
import tests.test_ui_setup as setup_tests   # the module, not its TestCase: the loader would collect it twice
from tests.test_ui_setup import BROKEN_TEXT, SAMPLE_TEXT, first_preset_that_parses, quiet, shown_team
from tests.test_ui_status import _state
from tests.test_web_server import _FakeRedis, _free_port, _qt_messages, _until, _FROM_ANOTHER_THREAD
from ui.lobby import BattleWindow, LobbyWindow

TEAM_ROLE = lobby_mod.TEAM_ROLE


def row_of(lobby, key):
    """The row of the quick area's team menu that stands for ``key``, or ``-1``."""
    model = lobby.quick_team.model()
    for row in range(model.rowCount()):
        if model.item(row).data(TEAM_ROLE) == key:
            return row
    return -1


def chosen(lobby):
    """What the quick area's team menu has chosen: ``(kind, preset id)``."""
    return lobby.quick_team.itemData(lobby.quick_team.currentIndex(), TEAM_ROLE)


def chips(lobby):
    """What the quick area says beside Start."""
    return [chip._text for chip in lobby._chips]


def replay_snapshot(loser=None):
    """One snapshot of a replay as the window saves them: a battle's state and its line.  One snapshot plays at once."""
    state = _state(loser=loser)
    state['my_team']['pkms'][0].update(alive=True, hp_perc=1.0)
    return {'state': state, 'log': 'Round 3', 'action_required': None}


_A_BATTLE = object()          # replay_file: a finished battle's snapshot


@contextlib.contextmanager
def replay_file(snapshots=_A_BATTLE, asked=None):
    """The row of the replay asks for a file of a replay first (``client_ui.ask_replay_file``): a file is handed to it as if chosen --
    ``snapshots`` (a finished battle's one snapshot, by default); ``None``: the dialog was closed with no file.  ``asked`` collects the
    window the dialog belongs to.  (The real dialog is modal: it would keep the test waiting.)"""
    def ask(parent=None):
        if asked is not None:
            asked.append(parent)
        return (None, None) if snapshots is None else ('a_replay.pbr.gz', [replay_snapshot()] if snapshots is _A_BATTLE else snapshots)
    with patch.object(client_ui, 'ask_replay_file', ask):
        yield


def icon_pixels(button):
    """Where ``button`` draws its icon, found without knowing its colours: the rectangle of the
    pixels that differ between the button with its icon and the same button with another one."""
    kind = button.kind
    with_icon = button.grab().toImage()
    button.kind = 'battle' if kind != 'battle' else 'replay'
    with_other = button.grab().toImage()
    button.kind = kind
    left, top, right, bottom = button.width(), button.height(), -1, -1
    for y in range(with_icon.height()):
        for x in range(with_icon.width()):
            if with_icon.pixel(x, y) != with_other.pixel(x, y):
                left, top, right, bottom = min(left, x), min(top, y), max(right, x), max(bottom, y)
    return QRect() if right < 0 else QRect(left, top, right - left + 1, bottom - top + 1)


class LobbyCase(unittest.TestCase):
    """A lobby of its own, on settings of its own, on a screen that has room for it."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        here = os.getcwd()
        os.chdir(tmp)                       # the battle log file is written to the working directory
        self.addCleanup(os.chdir, here)
        self.settings = QSettings(os.path.join(tmp, 'lobby.ini'), QSettings.IniFormat)
        self.setup_settings = QSettings(os.path.join(tmp, 'setup.ini'), QSettings.IniFormat)
        replays = client_ui._replays_dir()     # the autosave really writes there (pending issue 133)
        kept = set(os.listdir(replays)) if os.path.isdir(replays) else set()

        def sweep():                           # take the replays the test made back out of the checkout
            for name in set(os.listdir(replays)) - kept:
                os.remove(os.path.join(replays, name))

        for patcher in (patch.object(team_selection, 'screen_room', lambda: (1920, 1080)),
                        patch.object(client_ui, '_ensure_icon_dir', lambda: None)):    # not into the repository
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(sweep)
        self.lobbies = []

    def lobby(self):
        with contextlib.redirect_stdout(io.StringIO()):
            lobby = LobbyWindow(settings=self.settings, setup_settings=self.setup_settings)
        self.lobbies.append(lobby)
        lobby.show()
        self.app.processEvents()
        return lobby

    def tearDown(self):
        # Whatever failed, the windows go, and with them the battles: a game's thread would keep the process up.
        for lobby in self.lobbies:
            for window in lobby.windows:                          # every window on the page of the battle
                quiet(window.close)()
            lobby.close()
            lobby.deleteLater()
        quiet(self.app.processEvents)()

    def settle(self):
        for _ in range(4):
            self.app.processEvents()


class LobbyLayoutTests(LobbyCase):

    def test_the_window_is_1440_by_900_with_a_header_of_64_a_sidebar_of_248_and_a_status_bar_of_36(self):
        lobby = self.lobby()
        self.assertEqual((lobby.width(), lobby.height()), (1440, 900))
        self.assertEqual((lobby.minimumWidth(), lobby.minimumHeight()), (1024, 640))
        self.assertEqual(lobby.header.height(), 64)
        self.assertEqual(lobby.sidebar.width(), 248)
        self.assertEqual(lobby.status.height(), 36)
        for item in (lobby.nav_home, lobby.nav_center, lobby.nav_replay):   # the rows of the navigation fill the sidebar
            self.assertEqual(item.width(), lobby.sidebar.width() - 24, item)
        self.assertEqual(lobby.main.layout().itemAt(0).widget().height(), 56)       # the head of the page
        # one band under the other, and side by side: nothing over anything
        self.assertEqual(lobby.header.geometry().bottom() + 1, lobby.body.geometry().top())
        self.assertEqual(lobby.body.geometry().bottom() + 1, lobby.status.geometry().top())
        self.assertLess(lobby.sidebar.geometry().right(), lobby.main.geometry().left())
        self.assertEqual(lobby.page, 'home')                    # the lobby page is where it opens
        self.assertIsNone(lobby.battle_window)

    def test_on_a_small_screen_the_window_takes_what_the_screen_has(self):
        for room, size, least in (((1366, 728), (1342, 680), (1024, 640)), ((800, 600), (776, 552), (776, 552))):
            with patch.object(team_selection, 'screen_room', lambda room=room: room):
                lobby = self.lobby()
            self.assertEqual(((lobby.width(), lobby.height()), (lobby.minimumWidth(), lobby.minimumHeight())),
                             (size, least), room)

    def test_the_status_bar_says_what_it_looked_up(self):
        lobby = self.lobby()
        self.assertEqual(lobby.lbl_assets.text(), lobby_mod.asset_fact()[0])
        counts = [len(list_preset_team_ids(tier)) for tier in TIERS]
        self.assertEqual(lobby.lbl_presets.text(),
                         '预置队伍 %d：OU %d · Ubers %d · UU %d' % (sum(counts), counts[0], counts[1], counts[2]))
        self.assertEqual(lobby.lbl_versions.text(), 'Python %s · Qt %s' % (platform.python_version(), qVersion()))
        # what cannot be read is said as such: never "0 teams", which would be a count
        with patch.object(lobby_mod, 'list_preset_team_ids', lambda tier=None: []):
            self.assertEqual(lobby_mod.preset_fact(), '读不到预置队伍')
        with patch.object(lobby_mod, 'list_preset_team_ids', side_effect=OSError('team/ is gone')):
            self.assertEqual(lobby_mod.preset_fact(), '读不到预置队伍')
        missing = os.path.join(tempfile.gettempdir(), 'no-such-assets')
        with patch.object(lobby_mod.team_art, 'SPRITE_DIR', missing):
            self.assertEqual(lobby_mod.asset_fact(),
                             ('缺少素材（resource/assets）：git submodule update --init resource/assets', False))

    def test_the_head_names_the_page_and_the_row_of_the_page_is_marked(self):
        lobby = self.lobby()
        self.assertEqual((lobby.lbl_page.text(), lobby.lbl_eyebrow.text()), ('大厅', 'LOBBY'))
        self.assertEqual((lobby.nav_home.isChecked(), lobby.nav_center.isChecked()), (True, False))
        QTest.mouseClick(lobby.nav_center, Qt.LeftButton)
        self.assertEqual(lobby.page, 'center')
        self.assertEqual((lobby.lbl_page.text(), lobby.lbl_eyebrow.text()), ('对战中心', 'BATTLE CENTER'))
        self.assertEqual((lobby.nav_home.isChecked(), lobby.nav_center.isChecked()), (False, True))
        self.assertTrue(lobby.setup.isVisible())               # the battle centre is the dialog, as a page
        self.assertIs(lobby.pages.currentWidget(), lobby.center_page)
        QTest.mouseClick(lobby.nav_center, Qt.LeftButton)      # pressed again: it stays the page on
        self.assertEqual((lobby.page, lobby.nav_center.isChecked()), ('center', True))
        QTest.mouseClick(lobby.nav_home, Qt.LeftButton)
        self.assertEqual((lobby.page, lobby.nav_home.isChecked()), ('home', True))
        self.assertFalse(lobby.setup.isVisible())
        with self.assertRaises(ValueError):
            lobby.show_page('pokedex')                          # there is no such page

    def test_the_sidebar_folds_into_an_icon_bar_and_unfolds_again(self):
        lobby = self.lobby()
        QTest.mouseClick(lobby.nav_center, Qt.LeftButton)
        QTest.mouseClick(lobby.btn_collapse, Qt.LeftButton)
        self.settle()
        self.assertTrue(lobby.collapsed)
        self.assertEqual(lobby.sidebar.width(), 64)
        self.assertFalse(lobby.quick.isVisible())               # the quick area is not on the bar
        self.assertTrue(lobby.btn_rail.isVisible())
        for item in (lobby.nav_home, lobby.nav_center, lobby.nav_replay):
            self.assertEqual((item.width(), item.height(), item.text()), (40, 40, ''), item)
        self.assertEqual((lobby.nav_center.isChecked(), lobby.page), (True, 'center'))   # folded, all else as it was
        self.assertTrue(lobby.setup.isVisible())
        self.assertEqual(self.settings.value('sidebar/collapsed'), True)
        # the bolt unfolds the sidebar: it does not start anything
        with patch.object(lobby, 'open_local') as start, patch.object(lobby, 'open_replay') as replay:
            QTest.mouseClick(lobby.btn_rail, Qt.LeftButton)
            start.assert_not_called()
            replay.assert_not_called()
        self.settle()
        self.assertEqual(lobby.sidebar.width(), 248)
        self.assertTrue(lobby.quick.isVisible())
        self.assertFalse(lobby.btn_rail.isVisible())
        self.assertEqual(lobby.nav_center.text(), '对战中心')
        for item in (lobby.nav_home, lobby.nav_center, lobby.nav_replay):   # rows as wide as the sidebar
            self.assertEqual(item.width(), lobby.sidebar.width() - 24, item)
        self.assertEqual((lobby.nav_center.isChecked(), lobby.page), (True, 'center'))

    def test_the_icon_of_a_row_is_beside_its_text_and_centred_on_the_bar(self):
        lobby = self.lobby()
        for button, room in ((lobby.nav_home, QRect(12, 11, 18, 18)),        # before the text, which starts at 42
                             (lobby.btn_collapse, QRect(8, 9, 14, 14))):
            drawn = icon_pixels(button)
            self.assertFalse(drawn.isEmpty(), button)
            self.assertTrue(room.contains(drawn), (drawn, room))
        lobby.set_collapsed(True)
        self.settle()
        for button, room in ((lobby.nav_home, QRect(11, 11, 18, 18)),        # centred in 40 × 40
                             (lobby.btn_collapse, QRect(13, 9, 14, 14)),
                             (lobby.btn_rail, QRect(11, 11, 18, 18))):
            drawn = icon_pixels(button)
            self.assertFalse(drawn.isEmpty(), button)
            self.assertTrue(room.contains(drawn), (drawn, room))

    def test_whether_the_sidebar_is_folded_is_remembered(self):
        lobby = self.lobby()
        lobby.set_collapsed()
        self.assertTrue(self.lobby().collapsed)                 # opened again as it was left
        self.lobbies[-1].set_collapsed(False)
        self.assertFalse(self.lobby().collapsed)
        self.assertEqual(self.settings.value('sidebar/collapsed'), False)

    def test_the_settings_are_written_only_when_the_sidebar_is_folded_or_unfolded(self):
        """Opening the lobby reads what was remembered and writes nothing.  Until 2026-12-04 it
        wrote its settings as soon as it opened (the remembered value went through
        ``set_collapsed``, which writes): ``lobby.conf`` was there before the sidebar had ever
        been folded."""
        written = []

        class Counting(QSettings):
            def setValue(self, key, value):
                written.append((key, value))
                QSettings.setValue(self, key, value)

        settings = Counting(self.settings.fileName(), QSettings.IniFormat)

        def opened():
            with contextlib.redirect_stdout(io.StringIO()):
                lobby = LobbyWindow(settings=settings, setup_settings=self.setup_settings)
            self.lobbies.append(lobby)
            return lobby

        lobby = opened()
        self.assertFalse(lobby.collapsed)                     # nothing remembered: unfolded
        self.assertEqual(written, [])                         # and nothing written for it
        lobby.set_collapsed(True)
        self.assertEqual(written, [('sidebar/collapsed', True)])
        written.clear()
        self.assertTrue(opened().collapsed)                   # opened again as it was left: read, not written
        self.assertEqual(written, [])

    def test_at_the_design_size_the_battle_centre_is_whole(self):
        lobby = self.lobby()
        lobby.show_page('center')
        self.settle()
        self.assertEqual(lobby.setup.width(), lobby.center_page.viewport().width())
        self.assertEqual(lobby.setup.height(), lobby.center_page.viewport().height())
        self.assertEqual((lobby.center_page.horizontalScrollBar().maximum(), lobby.center_page.verticalScrollBar().maximum()),
                         (0, 0))
        self.assertFalse(lobby.setup.header.isVisible())        # the lobby's own head is above it
        self.assertTrue(lobby.setup.footer.isVisible())

    def test_at_the_least_size_the_battle_centre_scrolls_and_the_lobby_page_does_not(self):
        lobby = self.lobby()
        lobby.resize(1024, 640)
        lobby.show_page('center')
        self.settle()
        least = TeamSelectionDialog.MINIMUM_SIZE[0] - setup_theme.SCROLL_BAR_WIDTH
        self.assertEqual((lobby.setup.width(), lobby.setup.height()), (least, 640))   # its least size, less the bar beside it
        self.assertGreater(lobby.center_page.horizontalScrollBar().maximum(), 0)     # the sidebar, unfolded, leaves less than 900
        self.assertGreater(lobby.center_page.verticalScrollBar().maximum(), 0)
        lobby.set_collapsed(True)
        self.settle()
        self.assertEqual(lobby.center_page.horizontalScrollBar().maximum(), 0)       # beside the icon bar it fits, bar included
        self.assertGreater(lobby.center_page.verticalScrollBar().maximum(), 0)
        self.assertEqual(lobby.setup.width(), lobby.center_page.viewport().width())  # whole, though less than 900
        self.assertEqual(lobby.setup.minimumWidth(), least)
        lobby.show_page('home')
        self.settle()
        self.assertIs(lobby.home_page.parentWidget(), lobby.pages)                  # the page itself, in no scroll area
        self.assertEqual(lobby.home_page.geometry(), lobby.pages.rect())            # filling the area: nothing to scroll


class QuickAreaTests(LobbyCase):
    """The sidebar and the battle centre are one set-up (docs/LOBBY.md, section 2)."""

    def test_another_tier_in_the_sidebar_is_the_dialog_s(self):
        lobby = self.lobby()
        self.assertEqual(lobby.setup.tier(), 'ou')
        lobby.quick_tier.activated.emit(lobby.quick_tier.findData('ubers'))        # chosen in the list
        self.assertEqual(lobby.setup.tier(), 'ubers')
        self.assertEqual(lobby.setup.combo_tier.currentData(), 'ubers')
        self.assertEqual(lobby.setup.presets_shown(), list_preset_team_ids('ubers'))
        self.assertEqual(lobby.setup.shown_preset(), list_preset_team_ids('ubers')[0])
        self.assertEqual(chosen(lobby), ('preset', list_preset_team_ids('ubers')[0]))   # the menu shows the team on

    def test_a_team_chosen_in_the_sidebar_is_shown_by_the_dialog(self):
        lobby = self.lobby()
        d = lobby.setup
        tid = list_preset_team_ids('ou')[-1]
        d.toggle_favourite(tid)                                # so that the menu lists it under 收藏
        self.assertEqual(chosen(lobby), ('preset', d.shown_preset()))     # the team on did not move
        lobby.quick_team.activated.emit(row_of(lobby, ('preset', tid)))
        self.assertEqual((d.source(), d.shown_preset(), chosen(lobby)), ('preset', tid, ('preset', tid)))
        # hidden by a search: it is shown again, then chosen
        d.search.setText('no such team anywhere')
        self.assertNotIn(tid, d.presets_shown())
        lobby.quick_team.activated.emit(row_of(lobby, ('preset', tid)))
        self.assertEqual((d.source(), d.shown_preset(), d.search.text()), ('preset', tid, ''))
        # the other sources
        lobby.quick_team.activated.emit(row_of(lobby, ('random', None)))
        self.assertEqual((d.source(), chosen(lobby)), ('random', ('random', None)))
        d.txt_paste.setPlainText(SAMPLE_TEXT)                  # pasted while another source is on: still on the menu
        self.assertEqual(d.source(), 'random')
        self.assertGreater(row_of(lobby, ('paste', None)), -1)
        lobby.quick_team.activated.emit(row_of(lobby, ('paste', None)))
        self.assertEqual((d.source(), d.can_start(), chosen(lobby)), ('paste', True, ('paste', None))),

    def test_what_changes_in_the_dialog_is_shown_in_the_sidebar(self):
        lobby = self.lobby()
        d = lobby.setup
        self.assertEqual(lobby.quick_tier.currentData(), 'ou')
        self.assertEqual(chosen(lobby)[0], 'preset')
        d.combo_tier.setCurrentIndex(d.combo_tier.findData('uu'))                  # the tier
        self.assertEqual((lobby.quick_tier.currentData(), lobby.quick_tier.currentText()), ('uu', 'Gen 7 UU'))
        first = list_preset_team_ids('uu')[0]
        self.assertEqual(chosen(lobby), ('preset', first))                        # and a team of that tier: its first
        d.choose('random')                                                         # the source
        self.assertEqual(chosen(lobby), ('random', None))
        self.assertEqual(lobby.quick_team.toolTip(), '抽到 ' + d.preset_label(d.shown_preset()))
        d.choose('preset')
        other = list_preset_team_ids('uu')[-1]
        d.select_preset(other)
        self.assertEqual(chosen(lobby), ('preset', other))                        # the team chosen
        self.assertEqual(lobby.quick_team.toolTip(), '')
        d.combo_opponent.setCurrentIndex(d.combo_opponent.findData('smart'))       # the opponent
        self.assertEqual(chips(lobby), ['对手 Smart（默认 Genius）'])

    def test_the_team_menu_lists_the_team_on_the_favourites_the_recent_ones_the_other_sources_and_random(self):
        ou, ubers = list_preset_team_ids('ou'), list_preset_team_ids('ubers')
        self.setup_settings.setValue('browser/favourites', [ou[1], ubers[0]])      # only the tier's are listed
        self.setup_settings.setValue('browser/recent', [ou[2], ou[1], ubers[1]])
        self.setup_settings.setValue('team/pasted', SAMPLE_TEXT)
        lobby = self.lobby()
        d = lobby.setup
        groups = [None, ('preset', ou[1]), None, ('preset', ou[2]), None, ('paste', None), ('random', None), ('more', None)]
        # what the dialog opens on is its own rule (the one used lately): it is on the menu, chosen
        on = d.shown_preset()
        self.assertEqual(chosen(lobby), ('preset', on))
        self.assertEqual([key for key, _ in lobby._team_menu()],
                         ([] if on in (ou[1], ou[2]) else [None, ('preset', on)]) + groups)
        # a preset that is a favourite is on the menu once, under 收藏
        d.select_preset(ou[1])
        self.assertEqual([key for key, _ in lobby._team_menu()], groups)
        labels = [label for key, label in lobby._team_menu() if key == ('preset', ou[1])]
        self.assertEqual(labels, ['★ ' + d.preset_label(ou[1])])
        # a file imported is on the menu with its name
        path = os.path.join(os.path.dirname(self.settings.fileName()), 'mine.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(SAMPLE_TEXT)
        d.load_file(path)
        self.assertEqual(lobby._team_menu()[-3:], [(('file', None), '导入：mine.txt'), (('random', None), '随机队伍（OU）'),
                                                    (('more', None), '更多队伍…')])

    def test_more_teams_opens_the_battle_centre_and_the_menu_shows_the_team_on_again(self):
        lobby = self.lobby()
        on = chosen(lobby)
        QTest.mouseClick(lobby.btn_more, Qt.LeftButton)
        self.assertEqual(lobby.page, 'center')
        QTest.mouseClick(lobby.nav_home, Qt.LeftButton)
        lobby.quick_team.activated.emit(row_of(lobby, ('more', None)))
        self.assertEqual(lobby.page, 'center')
        self.assertEqual(chosen(lobby), on)                     # "more" was never the team

    def test_the_chips_say_what_is_not_the_default_and_what_keeps_a_battle_from_starting(self):
        lobby = self.lobby()
        d = lobby.setup
        self.assertEqual(chips(lobby), [])                      # the default set-up says nothing
        d.choose('random')
        self.assertEqual(chips(lobby), ['抽到 ' + d.preset_label(d.shown_preset())])
        d.combo_opponent.setCurrentIndex(d.combo_opponent.findData('alpha'))
        self.assertEqual(chips(lobby), ['抽到 ' + d.preset_label(d.shown_preset()), '对手 Alpha（默认 Genius）'])
        d.choose('paste')
        d.txt_paste.setPlainText(BROKEN_TEXT)
        self.assertEqual((d.check.status, chips(lobby)),
                         (STATUS_INVALID, ['队伍未通过检查 · 查看问题', '对手 Alpha（默认 Genius）']))
        QTest.mouseClick(lobby._chips[0], Qt.LeftButton)       # it takes to where the problem is seen
        self.assertEqual(lobby.page, 'center')
        d.txt_paste.setPlainText('')
        self.assertEqual((d.check.status, chips(lobby)),
                         (STATUS_EMPTY, ['还没有可上场的队伍 · 到对战中心选一套', '对手 Alpha（默认 Genius）']))
        d.txt_paste.setPlainText(SAMPLE_TEXT)
        self.assertEqual(chips(lobby), ['对手 Alpha（默认 Genius）'])
        d.combo_opponent.setCurrentIndex(d.combo_opponent.findData('genius'))
        self.assertEqual(chips(lobby), [])

    def test_both_start_buttons_follow_the_check_of_the_team(self):
        lobby = self.lobby()
        d = lobby.setup
        self.assertEqual((d.check.status, lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (STATUS_VALID, True, True))
        d.choose('paste')
        for text, state in ((BROKEN_TEXT, STATUS_INVALID), ('', STATUS_EMPTY)):
            d.txt_paste.setPlainText(text)
            self.assertEqual(d.check.status, state)
            self.assertFalse(lobby.btn_start.isEnabled(), state)
            self.assertFalse(d.btn_start.isEnabled(), state)
        d.txt_paste.setPlainText(SAMPLE_TEXT)
        self.assertEqual(d.check.status, STATUS_VALID)
        self.assertTrue(lobby.btn_start.isEnabled())
        self.assertTrue(d.btn_start.isEnabled())


class StartTests(LobbyCase):

    @quiet
    def test_either_start_button_hands_out_the_same_setup_once(self):
        lobby = self.lobby()
        d = lobby.setup
        tid, _ = first_preset_that_parses()
        if tid is None:
            self.skipTest('no preset team parses')
        d.select_preset(tid)
        d.combo_opponent.setCurrentIndex(d.combo_opponent.findData('alpha'))
        expected = BattleSetup(team=TeamChoice(mode='preset', preset_id=tid, tier='ou'), ai_level='alpha')
        with patch.object(lobby, 'open_local') as start:
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)            # the sidebar's
            start.assert_called_once_with(expected)
            self.assertEqual((lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (False, False))   # taken
            QTest.mouseClick(d.btn_start, Qt.LeftButton)
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
            start.assert_called_once()                                  # and taken once
            d.rearm()                                                   # back in the lobby after the battle
            QTest.mouseClick(d.btn_start, Qt.LeftButton)                # the battle centre's
            start.assert_called_with(expected)
            self.assertEqual(start.call_count, 2)
        # what was used is where the next dialog, in a window, finds it
        self.assertEqual((self.setup_settings.value('team/mode'), self.setup_settings.value('opponent/level')),
                          ('preset', 'alpha'))

    @quiet
    def test_enter_and_escape_do_nothing_to_the_page(self):
        lobby = self.lobby()
        d = lobby.setup
        d.choose('paste')
        d.txt_paste.setPlainText(SAMPLE_TEXT)
        QTest.mouseClick(lobby.nav_center, Qt.LeftButton)
        with patch.object(lobby, 'open_local') as start:
            for widget in (d, d.browser, d.search, d.combo_tier):
                QTest.keyClick(widget, Qt.Key_Return)
                QTest.keyClick(widget, Qt.Key_Enter)
            QTest.keyClick(d, Qt.Key_Escape)
            start.assert_not_called()
            self.assertEqual(lobby.page, 'center')
            self.assertFalse(d.isHidden())
            self.assertTrue(d.isVisible())
            self.assertTrue(lobby.isVisible())
            QTest.keyClick(d.btn_start, Qt.Key_Return)                  # Enter on Start, which has the focus
            start.assert_called_once()
            self.assertEqual(start.call_args[0][0].team, TeamChoice(mode='text', showdown_text=SAMPLE_TEXT, tier='ou'))

    @quiet
    def test_a_battle_is_played_with_the_team_and_the_opponent_shown_on_a_page_of_the_lobby(self):
        """With real threads.  The battle window is a page of the lobby (it used to be a window of its
        own that hid the lobby): the lobby stays, its window is on the page of the battle without the
        page head, and the row of the navigation for it is on show and marked.  The set-up is as it
        was; another battle can be started while this one is on (BattleTabsTests) and once it is gone."""
        lobby = self.lobby()
        d = lobby.setup
        tid, _ = first_preset_that_parses()
        if tid is None:
            self.skipTest('no preset team parses')
        d.select_preset(tid)
        d.combo_opponent.setCurrentIndex(d.combo_opponent.findData('random'))
        self.assertTrue(lobby.btn_start.isEnabled())
        ended = []
        self.app.lastWindowClosed.connect(lambda: ended.append(True))
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        self.assertIsInstance(window, BattleWindow)
        self.assertTrue(window.embedded)                                   # a page, not a window of its own
        self.assertTrue(lobby.isVisible())                                 # the lobby stays where it is
        self.assertEqual((lobby.page, lobby.head.isHidden(), window.isVisible(), window.window() is lobby),
                         ('battle', True, True, True))
        self.assertEqual((lobby.nav_battle.isVisible(), lobby.nav_battle.isChecked(),
                          lobby.nav_home.isChecked(), lobby.nav_center.isChecked(), lobby.nav_replay.isChecked()),
                         (True, True, False, False, False))
        self.assertIs(lobby.battle_stack.currentWidget().window, window)   # on the page, in the middle of it
        game = window.client.game
        setup_tests.LocalBattleTests.once_teams_are_loaded(game)
        self.assertEqual(game.play_mode, '1p')
        self.assertIs(type(game.players[0]), RandomPlayer)              # the opponent shown
        human = game.players[1]
        self.assertEqual((human._team_load_mode, human._team_preset_id, human._team_tier), ('preset', tid, 'ou'))
        self.assertEqual(signature(human.pkms), shown_team(tid))         # the team shown
        # the cross on the row of the battle closes the window: the lobby is on its own page again
        # (as a window of its own used to take the lobby back), for good, and another battle can be started
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton, pos=lobby.nav_battle._cross_room().center())
        self.settle()
        self.assertTrue(lobby.isVisible())
        self.assertIsNone(lobby.battle_window)
        self.assertEqual((lobby.page, lobby.head.isHidden(), lobby.nav_battle.isHidden(), lobby.nav_battle.isChecked()),
                         ('home', False, True, False))
        self.assertEqual((d.source(), d.shown_preset(), d.ai_level()), ('preset', tid, 'random'))
        self.assertEqual((lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (True, True))
        self.settle()
        self.assertEqual(ended, [])
        QTest.mouseClick(d.btn_start, Qt.LeftButton)                    # the other Start
        second = lobby.battle_window
        self.assertIsNot(second, window)
        setup_tests.LocalBattleTests.once_teams_are_loaded(second.client.game)
        self.assertIs(type(second.client.game.players[0]), RandomPlayer)
        self.assertEqual(signature(second.client.game.players[1].pkms), shown_team(tid))
        second.close()                                                   # as the lobby closing would
        self.assertTrue(lobby.isVisible())
        self.assertIsNone(lobby.battle_window)
        self.assertEqual(lobby.page, 'home')

    @quiet
    def test_other_pages_can_be_shown_while_a_battle_is_on_and_it_stays_on_its_page(self):
        """The lobby's own page and the battle centre stay within reach while the battle is on (that
        is what the page is for): the battle goes on on its page, its row in the navigation stays, and
        the page is shown again by that row.  Start stays on: another battle would get a tab of its own."""
        lobby = self.lobby()
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        QTest.mouseClick(lobby.nav_home, Qt.LeftButton)
        self.assertEqual((lobby.page, lobby.nav_battle.isChecked(), lobby.nav_home.isChecked()), ('home', False, True))
        self.assertTrue(lobby.nav_battle.isVisible())
        self.assertIs(lobby.battle_window, window)
        self.assertFalse(window.isVisible())                            # its page is not the one on
        self.assertTrue(lobby.btn_start.isEnabled())
        QTest.mouseClick(lobby.nav_center, Qt.LeftButton)
        self.assertEqual(lobby.page, 'center')
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton)               # the row of the battle, not its cross
        self.assertEqual((lobby.page, lobby.nav_battle.isChecked(), lobby.head.isHidden(), window.isVisible()),
                         ('battle', True, True, True))
        self.assertIs(lobby.battle_window, window)
        self.assertTrue(lobby.btn_pvp.isEnabled())                      # nothing of the lobby was switched off

    @quiet
    def test_closing_the_lobby_closes_the_battle_on_its_page(self):
        """The lobby can be closed with a battle on its page now that it stays in sight: the battle
        goes with it (its thread would keep the process up), and the lobby is told as by the cross."""
        lobby = self.lobby()
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        closed = []
        window.closing.connect(lambda w: closed.append(w))
        lobby.close()
        self.settle()
        self.assertEqual((closed, lobby.battle_window, lobby.launch_state), ([window], None, 'idle'))
        self.assertTrue(window._shutdown_battle_environment_done)

    @quiet
    def test_a_battle_that_cannot_be_built_leaves_the_lobby_as_it_was(self):
        lobby = self.lobby()
        shown = chosen(lobby)
        with patch.object(Client, 'start_local_battle', side_effect=ValueError("unknown AI level 'wizard'")):
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self.assertTrue(lobby.isVisible())                              # it never left
        self.assertIsNone(lobby.battle_window)
        self.assertEqual(chosen(lobby), shown)                          # the set-up as it was
        self.assertEqual((lobby.btn_start.isEnabled(), lobby.setup.btn_start.isEnabled()), (True, True))
        self.assertEqual(chips(lobby), ["开局失败（ValueError: unknown AI level 'wizard'）"])
        self.assertEqual(lobby.page, 'home')                             # no page of a battle was shown
        self.assertEqual(lobby.battle_stack.count(), 0)                  # nothing was put on that page
        self.assertTrue(all(not window.isVisible() for window in self.app.topLevelWidgets()
                            if isinstance(window, BattleWindow)))
        lobby.setup.combo_opponent.setCurrentIndex(lobby.setup.combo_opponent.findData('smart'))
        self.assertEqual(chips(lobby), ['对手 Smart（默认 Genius）'])   # the reason goes with the next change

    @quiet
    def test_the_replay_is_shown_on_the_page_of_the_battle_and_its_row_stands_for_it(self):
        """The row of the replay asks for a file of a replay first (the window of the replay has no menu and no Load: 2026-12-07):
        the replay window is on the page of the battle then, and plays the file.  The row of the navigation for the battle is not
        on show then: the replay's own row is the one marked, with the cross that closes the replay (a row of the navigation can be
        closed while it is the one on).  Asked for again while it is on the page, a file chosen takes the place of what the window
        showed -- no window is added -- and no file changes nothing.  It may be started over an ended battle (not over one that is
        going on)."""
        lobby = self.lobby()
        self.assertTrue(lobby.nav_replay.isCheckable())
        self.assertFalse(lobby.nav_replay._shows_cross())               # nothing to close while no replay is on
        with replay_file(None):                                         # no file chosen: nothing is opened
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        self.assertEqual((lobby.battle_window, lobby.windows, lobby.page, lobby.launch_state), (None, [], 'home', 'idle'))
        snapshots, asked = [replay_snapshot(loser='Satoshi')], []
        with replay_file(snapshots, asked=asked):
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        window = lobby.battle_window
        self.assertIsInstance(window, BattleWindow)
        self.assertEqual(asked, [lobby])                                # the dialog is the lobby's
        self.assertEqual((window.uid, window.online, window.replay_only, window.embedded), (0, False, True, True))
        self.assertEqual((window._replay_snapshots, window._replay_done, window.log.toPlainText().strip().splitlines()[-1]),
                         (snapshots, True, 'Round 3'))                 # one snapshot: played at once, and over
        holder = lobby._windows[0].holder
        self.assertEqual((holder.minimumWidth(), holder.minimumHeight()), (1130, 744))   # the window alone (no menu beside any since 2026-12-12)
        self.assertEqual((lobby.page, lobby.head.isHidden(), lobby.nav_replay.isChecked(), lobby.nav_replay._shows_cross(),
                          lobby.nav_battle.isHidden(), lobby.btn_start.isEnabled()), ('battle', True, True, True, True, True))
        QTest.mouseClick(lobby.nav_home, Qt.LeftButton)
        self.assertFalse(lobby.nav_replay.isChecked())                  # not the page on: its cross is not on show either
        self.assertFalse(lobby.nav_replay._shows_cross())
        with replay_file(None):                                         # asked for again, no file chosen: nothing changes
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        self.assertIs(lobby.battle_window, window)
        self.assertEqual((lobby.page, lobby.windows), ('home', [window]))     # the lobby was on its own page: it stays there
        again = [replay_snapshot()]
        with replay_file(again):                                        # a file chosen: it takes the place of what the window showed
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        self.assertEqual((lobby.battle_window, lobby.windows, window._replay_snapshots), (window, [window], again))
        self.assertEqual(lobby.page, 'battle')
        QTest.mouseClick(lobby.nav_replay, Qt.LeftButton, pos=lobby.nav_replay._cross_room().center())
        self.assertTrue(lobby.isVisible())
        self.assertIsNone(lobby.battle_window)
        self.assertEqual((lobby.page, lobby.nav_replay.isChecked(), lobby.launch_state), ('home', False, 'idle'))
        self.assertEqual([chip._text for chip in lobby._chips], [])     # nothing was said of it in the quick area

class BattleTabsTests(LobbyCase):
    """Several windows on the page of the battle at once, each in a tab of its own (docs/LOBBY.md, section 3):
    Start opens another one, the strip in the lobby's header has a tab for each (on show while there are two
    or more; where it stands is BattlePageTests), a tab shows its window and its cross closes it, a window that waits for the user is marked while
    another one is on show and the row of the battles counts them.  With real threads: every window here
    waits for its lead once its teams are loaded and the opening of the battle was shown (``opened`` waits for
    it: the window is shown its messages at the seat's pace since batch 4j of the refactor)."""

    def opened(self, lobby):
        """The quick area's Start, and the window once its teams are loaded and it was shown the ask for its
        lead: the fourth message the window is shown (its play queue paces them, session/play.py)."""
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        self.assertTrue(_until(lambda: window.action_required in lobby_mod.WAITING, 10, self.app.processEvents),
                        'the window was not asked for its lead')
        self.settle()
        return window

    @staticmethod
    def tabs(lobby):
        return [opened.tab for opened in lobby._windows]

    @quiet
    def test_a_second_battle_gets_a_tab_of_its_own_and_start_stays_on(self):
        lobby = self.lobby()
        first = self.opened(lobby)
        self.assertFalse(lobby.battle_tabs.isVisible())              # one window: no strip, the page as it was
        self.assertEqual((lobby.collapsed, lobby.nav_battle._text, lobby.nav_battle._shows_cross(), lobby.nav_battle.badge),
                         (True, '我的对战', True, 0))                    # the sidebar is folded by itself: on the icon bar the row is its icon alone
        self.assertTrue(lobby.btn_start.isEnabled())                 # a battle on the page does not keep Start
        second = self.opened(lobby)
        self.assertIsNot(second, first)
        setup_tests.LocalBattleTests.once_teams_are_loaded(second.client.game)
        self.assertEqual((lobby.windows, lobby.battle_window, lobby.launch_state, lobby.page),
                         ([first, second], second, 'in_battle', 'battle'))
        tabs = self.tabs(lobby)
        self.assertEqual([tab._text for tab in tabs], ['对战 1', '对战 2'])
        self.assertEqual([(tab.isChecked(), tab.waiting) for tab in tabs], [(False, True), (True, False)])
        # the tabs stand side by side in the strip, 4 apart
        self.assertEqual((tabs[1].x(), tabs[1].y(), tabs[1].height()), (tabs[0].width() + 4, tabs[0].y(), tabs[0].height()))
        # the strip is in the lobby's header, standing on its line: with the sidebar folded (as it is by itself while a battle is
        # on show) it begins 24 after the name of the app; the page of the battle keeps its whole height
        strip_at, main_at = lobby.battle_tabs.mapTo(lobby, QPoint(0, 0)), lobby.main.mapTo(lobby, QPoint(0, 0))
        self.assertEqual((lobby.battle_tabs.isVisible(), lobby.battle_tabs.parent(), lobby.battle_tabs.height()), (True, lobby.header, 28))
        self.assertEqual((strip_at.y() + 28, main_at.x(), lobby.header.height()), (63, 104, 64))
        self.assertEqual(strip_at.x(), max(104, lobby.brand.geometry().right() + 1 + 24))
        self.assertEqual(lobby.battle_page.geometry().getRect(), (0, 0, 1320, 772))    # the main area with the sidebar folded
        # the window (1130 x 744 since the redesign of 2026-12-12) stands at its own size in the middle of its page: the sidebar is
        # folded by itself for the battle, the page has room for it and nothing to scroll; its menu is in its toolbar behind its
        # figure (until the redesign the panel of it stood at the window's left, and the page scrolled sideways by its room)
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, True))
        self.assertEqual((lobby.battle_page.horizontalScrollBar().maximum(), lobby.battle_page.verticalScrollBar().maximum()),
                         (0, 0))
        self.assertEqual(second.geometry().getRect(), (95, 14, 1130, 744))
        self.assertEqual((second.more_button.isHidden(), [b.isHidden() for b in (
            second.connect_button, second.surrender_button, second.rematch_button, second.replay_button)]), (False, [True] * 4))
        self.assertEqual((second.isVisible(), first.isVisible()), (True, False))
        # the row of the battles: counted is the one that waits and is not on show; its cross is gone (each
        # tab has one)
        self.assertEqual((lobby.nav_battle._text, lobby.nav_battle.isChecked(), lobby.nav_battle.badge,
                          lobby.nav_battle._shows_cross()), ('我的对战', True, 1, False))
        # Start and the set-up: what the second window was handed is handed out no more
        self.assertEqual((lobby.btn_start.isEnabled(), lobby.setup.btn_start.isEnabled(), lobby.setup.can_submit()),
                         (True, True, True))

    @quiet
    def test_a_tab_shows_its_window_its_cross_closes_it_and_the_last_one_closed_leaves_the_lobby_on_its_own_page(self):
        lobby = self.lobby()
        first, second = self.opened(lobby), None
        second = self.opened(lobby)
        tabs = self.tabs(lobby)
        QTest.mouseClick(tabs[0], Qt.LeftButton)                     # the tab of the first one
        self.settle()
        self.assertEqual((lobby.battle_window, lobby.page, [tab.isChecked() for tab in tabs]),
                         (first, 'battle', [True, False]))
        self.assertEqual(([tab.waiting for tab in tabs], lobby.nav_battle.badge), ([False, True], 1))   # now the other one waits
        self.assertEqual((first.isVisible(), second.isVisible()), (True, False))
        closed = []
        second.closing.connect(lambda window: closed.append(window))
        QTest.mouseClick(tabs[1], Qt.LeftButton, pos=tabs[1]._cross_room().center())   # the one not on show
        self.settle()
        self.assertEqual((closed, lobby.windows, lobby.battle_window, lobby.page), ([second], [first], first, 'battle'))
        self.assertEqual((lobby.battle_tabs.isVisible(), lobby.nav_battle._shows_cross(), lobby.nav_battle.badge),
                         (False, True, 0))                           # one window left: no strip, the row's cross is back
        self.assertEqual(self.tabs(lobby), [tabs[0]])
        QTest.mouseClick(tabs[0], Qt.LeftButton, pos=tabs[0]._cross_room().center())   # the last one
        self.settle()
        self.assertEqual((lobby.windows, lobby.battle_window, lobby.page, lobby.launch_state),
                         ([], None, 'home', 'idle'))
        self.assertEqual((lobby.nav_battle.isHidden(), lobby.nav_battle.isChecked(), lobby.battle_tabs.isVisible(),
                          lobby.btn_start.isEnabled()), (True, False, False, True))
        self.assertTrue(lobby.isVisible())

    @quiet
    def test_closing_the_one_on_show_shows_the_one_before_it(self):
        lobby = self.lobby()
        self.opened(lobby)
        second = self.opened(lobby)
        third = self.opened(lobby)
        tabs = self.tabs(lobby)
        self.assertEqual([tab._text for tab in tabs], ['对战 1', '对战 2', '对战 3'])
        QTest.mouseClick(tabs[2], Qt.LeftButton, pos=tabs[2]._cross_room().center())   # the one on show
        self.settle()
        self.assertEqual((lobby.battle_window, [tab._text for tab in self.tabs(lobby)],
                          [tab.isChecked() for tab in self.tabs(lobby)]), (second, ['对战 1', '对战 2'], [False, True]))
        QTest.mouseClick(tabs[1], Qt.LeftButton, pos=tabs[1]._cross_room().center())   # the first of the two left
        self.settle()
        self.assertEqual((lobby.battle_window, lobby.battle_tabs.isVisible()), (lobby.windows[0], False))

    @quiet
    def test_the_replay_is_a_tab_too_and_the_rows_of_the_navigation_show_what_is_theirs(self):
        """The replay is one more tab of the page, opened while battles are on.  The row of the battles shows a
        battle again when the replay was the one on show; the replay's row shows the replay, and its cross
        closes it."""
        lobby = self.lobby()
        battle = self.opened(lobby)
        with replay_file():
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        replay = lobby.battle_window
        self.settle()
        self.assertEqual((replay.replay_only, lobby.windows, lobby.page), (True, [battle, replay], 'battle'))
        tabs = self.tabs(lobby)
        self.assertEqual(([tab._text for tab in tabs], [tab.isChecked() for tab in tabs]), (['对战 1', '回放'], [False, True]))
        self.assertEqual((lobby.nav_replay.isChecked(), lobby.nav_replay._shows_cross(), lobby.nav_battle.isChecked(),
                          lobby.nav_battle.badge), (True, True, False, 1))
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton)            # the row of the battles: a battle is on show again
        self.settle()
        self.assertEqual((lobby.battle_window, lobby.nav_battle.isChecked(), lobby.nav_replay.isChecked(),
                          lobby.nav_replay._shows_cross()), (battle, True, False, False))
        with replay_file():                                           # asked for again, a file chosen: that window plays it, none is added
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        self.settle()
        self.assertEqual((lobby.battle_window, lobby.windows), (replay, [battle, replay]))
        QTest.mouseClick(lobby.nav_replay, Qt.LeftButton, pos=lobby.nav_replay._cross_room().center())
        self.settle()
        self.assertEqual((lobby.windows, lobby.battle_window, lobby.nav_battle.badge, lobby.nav_battle._shows_cross()),
                         ([battle], battle, 0, True))

    @quiet
    def test_the_lobby_closing_closes_every_window_on_its_page(self):
        lobby = self.lobby()
        first, second = self.opened(lobby), self.opened(lobby)
        closed = []
        for window in (first, second):
            window.closing.connect(lambda window: closed.append(window))
        lobby.close()
        self.settle()
        self.assertEqual((closed, lobby.windows, lobby.launch_state), ([first, second], [], 'idle'))
        self.assertEqual([window._shutdown_battle_environment_done for window in (first, second)], [True, True])

    @quiet
    def test_a_tab_says_that_its_battle_is_over(self):
        lobby = self.lobby()
        first = self.opened(lobby)
        self.opened(lobby)
        first.update(_state(loser='Satoshi'), None)                  # ended (a whole game is not played here)
        tabs = self.tabs(lobby)
        self.assertEqual([tab.over for tab in tabs], [True, False])
        self.assertTrue(lobby.btn_start.isEnabled())                 # the page is not kept by a battle that is over


class BattlePageTests(LobbyCase):
    """The page of the battle as the page's is (docs/LOBBY.md, section 3): a battle's window at its own size (1130 x 744) in
    the middle of the page, which scrolls where the main area is smaller (until the redesign of 2026-12-12 the panel of the
    window's menu stood at its left and the page was 1252 wide), a window of the replay likewise; the strip of the tabs in the lobby's header, standing on its line, from the main area's left edge to
    before the header's badge, scrolling in itself where the tabs are more than that (the page's app.js fit and place_strip).
    The windows stand on a client that plays nothing (tests/test_ui_client.py FakeClient): the places are what is asked of here."""

    def opened(self, lobby, **kw):
        window = BattleWindow(FakeClient(), 1, ask_setup=False, embedded=True, **kw)
        window.closing.connect(lobby._window_closing)
        lobby.launch_state = 'in_battle'
        lobby._open_window(window)
        self.settle()
        return window

    @staticmethod
    def rect(widget):
        return widget.geometry().getRect()


    def test_a_battle_s_window_stands_whole_in_the_middle_of_its_page_and_the_sidebar_folds_by_itself(self):
        """Since the redesign of 2026-12-12 the window (1130 x 744) has the page to itself: when the page of a battle comes on
        the sidebar folds into its icon bar (the main area is 1320 wide then) and the window stands in the middle of the page,
        with nothing to scroll.  The player may unfold the sidebar meanwhile: the page is 1136 wide and still has room, and
        the lobby does not fold it again for that battle.  At the lobby's least size the page is smaller than the window and
        scrolls both ways.  (Until the redesign the panel of the window's menu stood at its left, the page was 1252 wide and
        scrolled sideways at the design's size.)"""
        lobby = self.lobby()
        page = lobby.battle_page
        self.assertEqual((self.rect(lobby.main), lobby.collapsed, lobby.folded_for_battle), ((288, 16, 1136, 772), False, False))
        first = self.opened(lobby)
        holder = lobby._windows[0].holder
        self.assertFalse(lobby.battle_tabs.isVisible())                # one window: no strip
        self.assertEqual((self.rect(page), lobby.collapsed, lobby.folded_for_battle), ((0, 0, 1320, 772), True, True))
        self.assertEqual((holder.minimumWidth(), holder.minimumHeight()), (1130, 744))
        self.assertEqual((page.horizontalScrollBar().maximum(), page.verticalScrollBar().maximum(),
                          page.horizontalScrollBar().value(), page.verticalScrollBar().value()), (0, 0, 0, 0))
        self.assertEqual((self.rect(first), first.parent(), hasattr(holder, 'panel')), ((95, 14, 1130, 744), holder, False))
        self.assertNotIn('sidebar/collapsed', lobby._settings.allKeys())      # the lobby's own fold is not remembered
        # the player unfolds the sidebar meanwhile: 1136 wide, still room for the window, nothing to scroll, and the lobby
        # no longer says the fold is its own (set_collapsed forgets it)
        lobby.set_collapsed(False)
        self.settle()
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle, lobby.main.width()), (False, False, 1136))
        self.assertEqual((self.rect(first), page.horizontalScrollBar().maximum(), page.verticalScrollBar().maximum()),
                         ((3, 14, 1130, 744), 0, 0))
        lobby.set_collapsed(True)
        self.settle()
        self.assertEqual((self.rect(first), lobby.main.width(), page.horizontalScrollBar().maximum()), ((95, 14, 1130, 744), 1320, 0))
        # the lobby's least size: the page is smaller than the window, and it scrolls both ways
        lobby.resize(1024, 640)
        self.settle()
        self.assertEqual((self.rect(page), page.viewport().geometry().getRect(), self.rect(holder), self.rect(first)),
                         ((0, 0, 904, 512), (0, 0, 894, 502), (0, 0, 1130, 744), (0, 0, 1130, 744)))
        self.assertEqual((page.horizontalScrollBar().maximum(), page.verticalScrollBar().maximum()), (236, 242))

    def test_the_sidebar_folds_by_itself_for_the_page_of_a_battle_and_unfolds_after_it_unless_the_player_decided(self):
        """``folded_for_battle`` says that the sidebar is folded because the page of a battle is on show, not because the player
        folded it (the design of 2026-12-12; the page's lobby.js ``fold_for_battle``).  Coming to that page from another folds
        the sidebar unless it is folded already; leaving the page unfolds it again unless the player unfolded it meanwhile --
        and a fold of the player's own before the battle stays through it.  ``set_collapsed`` is the player's: it forgets that
        the lobby folded the sidebar, and writes the setting, which the lobby's own folds never do."""
        lobby = self.lobby()
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (False, False))
        first = self.opened(lobby)                                    # from the lobby's own page: it folds by itself
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, True))
        lobby.show_page('home')
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (False, False))
        lobby.show_page('battle')
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, True))
        lobby.set_collapsed(False)                                    # the player unfolds it in the battle
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (False, False))
        lobby.show_page('home')
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (False, False))     # left as the player put it
        lobby.show_page('battle')
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, True))       # and folded again, the lobby's
        lobby.set_collapsed(True)                                     # the player folds it in the battle
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, False))
        lobby.show_page('home')
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, False))      # the player's fold stays
        self.assertEqual(lobby._settings.value('sidebar/collapsed'), True)               # the player's alone is written
        lobby.show_page('battle')
        self.assertEqual((lobby.collapsed, lobby.folded_for_battle), (True, False))     # folded by the player: not the lobby's to unfold
        lobby.set_collapsed(False)                                    # the player unfolds it before the lobby is closed
        second = self.lobby()                                        # opened as it was left: unfolded
        self.assertEqual(second.collapsed, False)
        second.set_collapsed(True)
        third = self.lobby()                                         # a player who keeps the sidebar folded
        self.assertTrue(third.collapsed)
        self.opened(third)
        self.assertEqual((third.collapsed, third.folded_for_battle), (True, False))     # folded already: not the lobby's doing
        third.show_page('home')
        self.assertEqual((third.collapsed, third.folded_for_battle), (True, False))     # and so it stays
    def test_the_strip_of_the_tabs_is_in_the_header_on_its_line(self):
        lobby = self.lobby()
        self.opened(lobby)
        self.opened(lobby)
        strip, header = lobby.battle_tabs, lobby.header
        tabs = [opened.tab for opened in lobby._windows]
        self.assertEqual((strip.isVisible(), strip.parent(), strip.y(), strip.height()), (True, header, header.height() - 1 - 28, 28))
        self.assertEqual(tabs[0].pos(), QPoint(0, 0))                  # the strip begins where its first tab does
        badge_left = lobby.header_badge.mapTo(lobby, QPoint(0, 0)).x()
        self.assertEqual((badge_left - strip.x() - 20, strip.x() + strip.width() <= badge_left - 20), (989, True))   # the sidebar folded by itself
        self.assertEqual(self.rect(lobby.battle_page), (0, 0, 1320, 772))   # the strip takes nothing from the page of the battle
        self.assertEqual([t._text for t in tabs], ['对战 1', '对战 2'])
        self.assertEqual(tabs[1].pos(), QPoint(tabs[0].width() + 4, 0))
        self.assertEqual((strip.width(), lobby.tab_row.width(), tabs[-1].geometry().right() + 1, strip.horizontalScrollBar().maximum()),
                         (tabs[0].width() + 4 + tabs[1].width(), tabs[0].width() + 4 + tabs[1].width(),
                          tabs[0].width() + 4 + tabs[1].width(), 0))   # as long as its tabs: nothing to scroll
        lobby.set_collapsed(True)                                     # the sidebar folded: the main area begins further left than
        self.settle()                                                 # the name of the app ends: 24 after it
        self.assertEqual(strip.x(), max(104, lobby.brand.geometry().right() + 1 + 24))
        lobby.set_collapsed(False)
        self.settle()
        self.assertEqual(strip.x(), lobby.main.mapTo(lobby, QPoint(0, 0)).x())

    def test_more_tabs_than_room_scroll_in_the_strip_and_the_wheel_scrolls_it(self):
        lobby = self.lobby()
        while len(lobby.windows) < 16:
            self.opened(lobby)
        strip = lobby.battle_tabs
        tabs = [opened.tab for opened in lobby._windows]
        need = tabs[-1].geometry().right() + 1
        badge_left = lobby.header_badge.mapTo(lobby, QPoint(0, 0)).x()
        self.assertEqual((strip.width(), strip.horizontalScrollBar().maximum(), strip.horizontalScrollBarPolicy(), strip.horizontalScrollBar().isVisible()),
                         (badge_left - strip.x() - 20, need - (badge_left - strip.x() - 20), Qt.ScrollBarAlwaysOff, False))
        self.assertTrue(all(t.width() == t.sizeHint().width() for t in tabs))      # the tabs keep their width
        bar, was = strip.horizontalScrollBar(), strip.horizontalScrollBar().value()
        self.settle()
        self.assertEqual(bar.value(), was)                            # nothing moved it by itself
        inside = strip.viewport().mapToGlobal(QPoint(10, 10))
        for dy, want in ((-120, was + 120), (120, was)):              # the wheel down: to the right; up: back
            # the wheel reaches a scroll area through its viewport, as the pointer's does
            QApplication.sendEvent(strip.viewport(), QWheelEvent(QPoint(10, 10), inside, QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                                                                 Qt.NoModifier, Qt.ScrollUpdate, False))
            self.assertEqual(bar.value(), want)


    def test_the_page_does_not_go_to_its_right_end_for_the_focus(self):
        """Qt's scroll area makes visible, with 50 px of margin round it, the widget that gets the focus along the chain
        (``QScrollArea::focusNextPrevChild``).  While the panel of the menu stood at the window's left (until the redesign of
        2026-12-12) the page was wider than what it showed, and when an action was sent the focus walked the slots (each is
        disabled while the one before it had the focus): it reached the last slot, at the window's right edge, and the page went
        to its right end -- the panel out of view, in every battle once its lead was chosen (found in a real battle,
        2026-12-07).  Now the window has the page to itself at the design's size (nothing to scroll); where the lobby is smaller
        than the window the page is narrower than it, and the rule is kept: the page is not moved to the right for the focus --
        where the player left it, it stays; to the left, up and down it follows the focus as Qt's does."""

        from net.ids import Signal

        lobby = self.lobby()
        page, focus = lobby.battle_page, self.app.focusWidget
        window = self.opened(lobby)
        across, down = page.horizontalScrollBar(), page.verticalScrollBar()
        self.assertEqual((across.maximum(), across.value(), down.maximum()), (0, 0, 0))   # at the design's size: nothing to scroll
        window.update(_state(), Signal.Switch)                       # a switch is asked for: the slots are to be pressed
        window.pkm_switch[3].setFocus()
        window.disable_buttons()                                     # as send_action does: the slots are disabled in order, the focus walking them
        self.assertEqual((focus(), across.value()), (window.fx.anim_box, 0))   # the focus got round to the first button to be pressed
        lobby.resize(1024, 640)                                      # the least size of the lobby: the page is smaller than the window
        self.settle()
        self.assertEqual((across.maximum(), down.maximum(), across.value()), (236, 242, 0))

        def tab_until(widget, back=False):
            """Tab (Shift+Tab when ``back``) from where the focus is until it is ``widget``: whether it got there in sixteen."""
            for _ in range(16):
                QTest.keyClick(focus(), Qt.Key_Backtab if back else Qt.Key_Tab, Qt.ShiftModifier if back else Qt.NoModifier)
                if focus() is widget:
                    return True
            return False

        # Tab from the three buttons of the animations goes out into the lobby's sidebar and comes back to the figure of the
        # menu and the log, at the window's right edge: 50 px beyond it is past what the page shows -- the page does not go to
        # the right for it (nor down for the log)
        self.assertIs(focus(), window.fx.anim_box)
        self.assertTrue(tab_until(window.more_button))
        self.assertTrue(tab_until(window.log))
        self.assertEqual((across.value(), down.value()), (0, 0))
        # scrolled to its right end by hand, then -- a move being asked for -- Tab from the log past the three buttons of the
        # animations to the first move card, at the window's left edge: the page comes back for it (Qt's own rule, kept: it
        # applies where the focus sets out inside the page)
        window.update(_state(), Signal.Move)
        across.setValue(across.maximum())
        self.assertTrue(tab_until(window.moves[0]))
        self.assertEqual((focus(), across.value()), (window.moves[0], 0))
        # A switch asked for, Shift+Tab from the last slot to the one before it -- low in the window, and its 50 px of margin past
        # what the page shows sideways: it is brought in up and down, as Qt does; sideways the page stays where it was
        window.update(_state(), Signal.Switch)
        window.pkm_switch[5].setFocus()
        self.assertTrue(tab_until(window.pkm_switch[4], back=True))
        top = window.pkm_switch[4].mapTo(page.widget(), QPoint(0, 0)).y()
        self.assertEqual((across.value(), down.value()),
                         (0, min(down.maximum(), top + window.pkm_switch[4].height() + 50 - page.viewport().height() + 1)))   # as far as it goes
    def test_a_window_of_the_replay_has_nothing_beside_it_and_the_file_is_asked_for_first(self):
        lobby = self.lobby()
        self.opened(lobby)
        with replay_file(None):
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        self.assertEqual(len(lobby.windows), 1)                       # no file chosen: no window of the replay
        with replay_file():
            QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        replay = lobby.battle_window
        self.assertEqual((replay.replay_only, len(lobby.windows), lobby._windows[-1].holder.minimumWidth(), lobby._windows[-1].holder.minimumHeight()),
                         (True, 2, 1130, 744))
        self.assertEqual([t._text for t in (lobby._windows[0].tab, lobby._windows[1].tab)], ['对战 1', '回放'])


class _ToldGamePage(QWidget):
    """The page of a stand-in game that says whether a game is on it, as the page of PokeShark does (``playing``)."""
    playing = pyqtSignal(bool)


class GamePageTests(LobbyCase):
    """A game's page and the head of the page (docs/LOBBY.md, section 9; the user's sixth list, item 4, 2026-12-12): the
    head is on the page while no game is on it and goes while one is, as it is gone on the page of a battle -- the game's page
    says so (``Game.playing``: the signal of the page made), and what was said is kept while the player is on another page.
    A game whose page says nothing (no ``playing``, or none on the page) is as it was: the head stays.  The games are
    stand-ins: the lobby asks nothing else of them."""

    def stand_in(self, told=True):
        """A game whose page is a scroll area over a plain widget that carries the signal ``playing`` -- or one that does not."""
        def open(parent, leave):
            page = QScrollArea(parent)
            page.setWidget(_ToldGamePage() if told else QWidget())
            return page
        return games.Game('told', 'Told', 'A GAME', 'cards', lambda: True, open,
                          playing=lambda page: getattr(page.widget(), 'playing', None))

    def lobby_of(self, game):
        with contextlib.redirect_stdout(io.StringIO()):
            lobby = LobbyWindow(settings=self.settings, setup_settings=self.setup_settings, games=(game,))
        self.lobbies.append(lobby)
        lobby.show()
        self.app.processEvents()
        return lobby

    def test_the_head_of_a_game_s_page_goes_while_a_game_is_on_and_comes_back(self):
        lobby = self.lobby_of(self.stand_in())
        self.assertEqual((lobby.head.isHidden(), lobby._game_on), (False, {}))
        lobby.show_page('told')
        page, told = lobby._game_pages['told'][1], lobby._game_pages['told'][1].widget()
        self.assertEqual((lobby.head.isHidden(), lobby._game_on, lobby.lbl_page.text()), (False, {}, 'Told'))   # nothing is on yet
        told.playing.emit(True)
        self.assertEqual((lobby.head.isHidden(), lobby._game_on), (True, {'told': True}))
        lobby.show_page('home')
        self.assertEqual((lobby.page, lobby.head.isHidden(), lobby._game_on), ('home', False, {'told': True}))   # the lobby's own page: its head
        lobby.show_page('told')
        self.assertEqual((lobby.page, lobby.head.isHidden()), ('told', True))            # the game still on: no head again
        told.playing.emit(False)
        self.assertEqual((lobby.head.isHidden(), lobby._game_on), (False, {'told': False}))
        lobby.show_page('home')
        told.playing.emit(True)                                    # said while another page is on: kept, not shown there
        self.assertEqual((lobby.page, lobby.head.isHidden(), lobby._game_on), ('home', False, {'told': True}))
        lobby.show_page('told')
        self.assertEqual((lobby.page, lobby.head.isHidden()), ('told', True))
        told.playing.emit(False)
        self.assertEqual(lobby.head.isHidden(), False)

    def test_a_game_whose_page_says_nothing_leaves_the_head_where_it_is(self):
        lobby = self.lobby_of(self.stand_in(told=False))
        lobby.show_page('told')
        self.assertEqual((lobby.head.isHidden(), lobby._game_on, lobby.lbl_page.text()), (False, {}, 'Told'))
        lobby.show_page('home')
        self.assertEqual((lobby.page, lobby.head.isHidden()), ('home', False))
        self.assertEqual(lobby.games[0].playing(lobby._game_pages['told'][1]), None)    # the page has no signal: nothing is heard


class OnlineTests(LobbyCase):
    """Online play from the lobby: the 联机 PVP segment, the login, and the battle window that
    connects with the lobby's team (docs/LOBBY.md, sections 2 and 3)."""

    def _fill_login(self, name, host='127.0.0.1', port='12345', password='pw'):
        """Schedule filling and accepting the active LoginDialog without asserting inside the Qt
        timer slot (pending issue 172: uncaught slot exceptions call qFatal and abort the run).
        Returns the list recording the modal widget seen when the slot fired."""
        seen = []

        def typed_in():
            dialog = QApplication.activeModalWidget()
            seen.append(dialog)
            if isinstance(dialog, LoginDialog):
                dialog.username_edit.setText(name)
                dialog.password_edit.setText(password)
                dialog.host_edit.setText(host)
                dialog.port_edit.setText(port)
                dialog.accept()

        QTimer.singleShot(0, typed_in)
        return seen

    def _assert_login_dialog(self, seen, lobby):
        self.assertTrue(
            seen and isinstance(seen[0], LoginDialog),
            'LoginDialog did not open (seen=%r, launch_state=%r, start_enabled=%r, chips=%r)' % (
                seen, lobby.launch_state, lobby.btn_start.isEnabled(), chips(lobby)))

    def login_as(self, name, host='127.0.0.1', port='12345'):
        """The login dialog, when the lobby opens it, is closed as somebody who typed these
        would close it.  Returns the recorded modal widget list for post-call assertion."""
        return self._fill_login(name, host=host, port=port, password='pw')

    def cancelled(self):
        seen = []

        def reject():
            dialog = QApplication.activeModalWidget()
            seen.append(dialog)
            if dialog is not None:
                dialog.reject()

        QTimer.singleShot(0, reject)
        return seen

    def login_windows(self):
        return [window for window in self.app.topLevelWidgets()
                if isinstance(window, LoginDialog) and window.isVisible()]

    def test_login_helpers_do_not_assert_inside_qt_timer_slot(self):
        """Pending issue 172: firing login dialog timer helpers with no modal widget open must
        record None instead of raising inside the Qt slot (which triggers qFatal / SIGABRT)."""
        import ast
        lobby = self.lobby()
        seen_accept = self.login_as('alice')
        self.app.processEvents()
        self.assertEqual(seen_accept, [None])
        seen_cancel = self.cancelled()
        self.app.processEvents()
        self.assertEqual(seen_cancel, [None])
        with self.assertRaises(AssertionError) as ctx:
            self._assert_login_dialog(seen_accept, lobby)
        message = str(ctx.exception)
        for token in ('launch_state=', 'start_enabled=', 'chips='):
            self.assertIn(token, message)

        here = os.path.dirname(os.path.abspath(__file__))
        for filename, fn_names in (
            ('test_ui_lobby.py', ('_fill_login', 'cancelled', 'go_online')),
            ('test_web_client_js.py', ('login',)),
        ):
            with open(os.path.join(here, filename), encoding='utf-8') as handle:
                tree = ast.parse(handle.read())
            found = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in fn_names:
                    found.add(node.name)
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.FunctionDef) and sub is not node:
                            src = ast.unparse(sub)
                            self.assertNotIn('self.assert', src, (filename, node.name, sub.name))
                            self.assertNotIn('activeModalWidget().', src, (filename, node.name, sub.name))
            self.assertEqual(found, set(fn_names), filename)

    @quiet
    def test_the_online_segment_takes_the_opponent_off_and_start_goes_online(self):
        lobby = self.lobby()
        d = lobby.setup
        self.assertEqual((lobby.mode, lobby.launch_state), ('pve', 'idle'))
        self.assertTrue(lobby.btn_pvp.isEnabled())
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        self.assertEqual((lobby.mode, lobby.btn_pvp.isChecked(), lobby.btn_pve.isChecked()), ('pvp', True, False))
        for widget in (d.lbl_ai_section, d.combo_opponent, d.lbl_ai_note, d.lbl_rule_ai):
            self.assertTrue(widget.isHidden(), widget)               # online the opponent is a person
        self.assertIsNone(d.ai_level())
        self.assertEqual((lobby.btn_start.text(), d.btn_start.text()), ('进入联机', '进入联机  →'))
        self.assertEqual(chips(lobby), ['登录后由服务器配对'])
        d.combo_opponent.setCurrentIndex(d.combo_opponent.findData('smart'))   # not on offer: the quick area says nothing of it
        self.assertEqual(chips(lobby), ['登录后由服务器配对'])
        tid = d.shown_preset()
        with patch.object(lobby, 'open_online') as online, patch.object(lobby, 'open_local') as local:
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
            online.assert_called_once_with(BattleSetup(team=TeamChoice(mode='preset', preset_id=tid, tier='ou'), ai_level=None))
            local.assert_not_called()
        with self.assertRaises(ValueError):
            lobby.set_mode('pvepvp')
        QTest.mouseClick(lobby.btn_pve, Qt.LeftButton)                # back against the computer
        self.assertEqual((lobby.mode, lobby.btn_pve.isChecked()), ('pve', True))
        for widget in (d.lbl_ai_section, d.combo_opponent, d.lbl_ai_note, d.lbl_rule_ai):
            self.assertFalse(widget.isHidden(), widget)
        self.assertEqual(d.ai_level(), 'smart')
        self.assertEqual((lobby.btn_start.text(), d.btn_start.text()), ('开始对战', '开始对战  →'))
        self.assertEqual(chips(lobby), ['对手 Smart（默认 Genius）'])

    @quiet
    def test_a_cancelled_login_leaves_the_lobby_as_it_was(self):
        lobby = self.lobby()
        d = lobby.setup
        ou = list_preset_team_ids('ou')
        d.select_preset(ou[5])
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        before = (d.tier(), d.source(), d.shown_preset(), d.combo_opponent.currentData(), chosen(lobby))
        seen = self.cancelled()
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self._assert_login_dialog(seen, lobby)
        self.assertEqual((lobby.launch_state, lobby.isVisible(), lobby.battle_window), ('idle', True, None))
        self.assertEqual((d.tier(), d.source(), d.shown_preset(), d.combo_opponent.currentData(), chosen(lobby)), before)
        self.assertEqual((lobby.mode, lobby.page), ('pvp', 'home'))
        self.assertEqual((d.can_submit(), lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (True, True, True))
        self.assertEqual(self.login_windows(), [])                    # the dialog is gone

    @quiet
    def test_going_online_opens_the_window_that_connects_with_the_lobby_s_team(self):
        lobby = self.lobby()
        d = lobby.setup
        ou = list_preset_team_ids('ou')
        d.select_preset(ou[7])
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        port = _free_port()                                           # nothing listens there
        seen = self.login_as('alice', port=str(port))
        QTest.mouseClick(d.btn_start, Qt.LeftButton)                  # the battle centre's Start goes online too
        self._assert_login_dialog(seen, lobby)
        window = lobby.battle_window
        self.assertIsInstance(window, BattleWindow)
        self.assertEqual((window.uid, window.online, window.replay_only), (0, True, False))
        # the window says what the seat knows before the first message arrives (issue 155)
        self.assertEqual((window.prompt_label.text(), window.prompt_label.isHidden()),
                         ('Waiting for a match…', False))
        client = window.client
        team = TeamChoice(mode='preset', preset_id=ou[7], tier='ou')
        self.assertEqual((client.team_wire_payload, client.username, client.password),
                         (team.to_wire(), 'alice', 'pw'))
        self.assertEqual((lobby.launch_state, lobby.isVisible(), lobby.page), ('in_battle', True, 'battle'))
        # the Connect button is the first of the window's menu, in its toolbar behind the figure (shut until the figure is
        # pressed; until the redesign of 2026-12-12 the lobby made a panel beside the window, always on show)
        menu = (window.connect_button, window.surrender_button, window.rematch_button, window.replay_button)
        self.assertEqual([b.objectName() for b in menu], ['ConnectBtn', 'SurrenderBtn', 'RematchBtn', 'ReplayBtn'])
        self.assertEqual((window.menu_is_open, [b.isHidden() for b in menu]), (False, [True] * 4))
        window.menu_toggle()
        self.assertEqual([b.isVisible() for b in menu], [True] * 4)
        self.assertEqual((window.connect_button.text(), window.connect_button.isEnabled(), window.connect_button.isHidden()),
                         ('Connecting...', False, False))
        self.assertTrue(_until(lambda: 'Connection refused' in window.log.toPlainText(), 10, self.app.processEvents))
        # why the server cannot be reached is said where the window's own Connect says it
        self.assertEqual((window.connect_button.text(), window.connect_button.isEnabled()), ('Connect', True))
        window.close()
        self.assertEqual((lobby.launch_state, lobby.isVisible(), lobby.battle_window), ('idle', True, None))
        self.assertEqual((chosen(lobby), lobby.btn_start.text(), lobby.btn_start.isEnabled()),
                         (('preset', ou[7]), '进入联机', True))

    @quiet
    def test_no_second_battle_is_started_while_the_login_is_asked_for(self):
        lobby = self.lobby()
        d = lobby.setup
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        asked = []

        class PressedMeanwhile(LoginDialog):
            def exec_(self):
                asked.append(self)
                lobby._start()                                        # the quick area's Start, again
                QTest.mouseClick(d.btn_start, Qt.LeftButton)          # and the battle centre's
                d.submit()
                return 0                                              # cancelled in the end
        with patch.object(lobby_mod, 'LoginDialog', PressedMeanwhile):
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self.assertEqual(len(asked), 1)
        self.assertEqual((lobby.launch_state, lobby.battle_window, lobby.isVisible()), ('idle', None, True))
        self.assertEqual((lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (True, True))
        self.assertEqual(self.login_windows(), [])

    @quiet
    def test_no_second_battle_is_started_while_one_is_being_started(self):
        lobby = self.lobby()
        d = lobby.setup
        with patch.object(lobby, 'open_local') as start:              # a start that is not over
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
            self.assertEqual(lobby.launch_state, 'starting')
            self.assertEqual((lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (False, False))
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
            QTest.mouseClick(d.btn_start, Qt.LeftButton)
            start.assert_called_once()
        lobby.launch_state = 'in_battle'
        QTest.mouseClick(d.btn_start, Qt.LeftButton)                  # taken already: that start is not over (no window
        start.assert_called_once()                                    # is up to hand the set-up back): one set-up

    @quiet
    def test_a_connection_that_cannot_be_asked_for_leaves_the_lobby_with_the_reason(self):
        lobby = self.lobby()
        d = lobby.setup
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        seen = self.login_as('alice')
        with patch.object(Client, 'connect_to_server', side_effect=OSError('no route to host')):
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self._assert_login_dialog(seen, lobby)
        self.assertEqual((lobby.launch_state, lobby.isVisible(), lobby.battle_window), ('failed', True, None))
        self.assertEqual(chips(lobby), ['开局失败（OSError: no route to host）', '登录后由服务器配对'])
        self.assertEqual((lobby.btn_start.text(), lobby.btn_start.isEnabled(), d.btn_start.isEnabled()),
                         ('进入联机', True, True))                    # it may be tried again
        self.assertEqual(d.source(), 'preset')
        QTest.mouseClick(lobby.btn_pve, Qt.LeftButton)                # the reason goes with the next change
        self.assertEqual((lobby.launch_state, chips(lobby)), ('idle', []))

    @quiet
    def test_while_a_battle_is_on_another_is_started_in_a_tab_of_its_own(self):
        lobby = self.lobby()
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self.assertEqual((lobby.launch_state, lobby.isVisible(), lobby.page), ('in_battle', True, 'battle'))
        first = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(first.client.game)
        self.assertTrue(lobby.setup.btn_start.isEnabled())            # the set-up was handed back once the window was up
        QTest.mouseClick(lobby.setup.btn_start, Qt.LeftButton)        # the battle centre's Start
        second = lobby.battle_window
        self.assertIsNot(second, first)
        setup_tests.LocalBattleTests.once_teams_are_loaded(second.client.game)
        self.assertEqual((lobby.windows, lobby.page), ([first, second], 'battle'))
        second.close()
        self.assertEqual((lobby.launch_state, lobby.battle_window), ('in_battle', first))


class OnTheServerTests(LobbyCase):
    """Two lobbies on the real game server (``net/server.py``), with a stand-in for Redis
    behind it: each goes online from its Start, they are paired, the leads are asked for and
    given, a few turns are played, and one gives up.  Nothing here needs half a minute."""

    WATCHDOG = 180
    PASSWORD = 'a-password-nobody-is-to-see'      # typed in the login dialog (the test of what is printed reads for it)

    def setUp(self):
        import net.server as server_mod
        from PyQt5.QtCore import qInstallMessageHandler
        from PyQt5.QtNetwork import QHostAddress
        from session.game import Game
        from net.server import Server
        super().setUp()
        qInstallMessageHandler(_qt_messages)                          # as the tests of the page's server do
        self.addCleanup(qInstallMessageHandler, None)
        _FROM_ANOTHER_THREAD.clear()
        faulthandler.dump_traceback_later(self.WATCHDOG, exit=True)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        silent = contextlib.redirect_stdout(io.StringIO())
        silent.__enter__()
        self.addCleanup(silent.__exit__, None, None, None)
        self.redis = _FakeRedis()
        real_game = Game

        def quick_game(*args, **kwargs):
            game = real_game(*args, **kwargs)
            game.log.set_latency(0)
            return game
        patcher = patch.object(server_mod, 'Game', quick_game)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = Server()
        self.server.connect_redis('127.0.0.1', self.redis.port)
        self.assertTrue(self.server.listen(QHostAddress.Any, 0))
        self.port = self.server.serverPort()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        for lobby in self.lobbies:                                    # whatever failed: no line is left open
            if lobby.battle_window is not None:
                lobby.battle_window.client.socket.abort()
        self.pump_until(lambda: not self.server.online_users)
        self.server.close()
        self.server.flush_server()                                    # what 停止服务器 does
        for game in list(self.server.game_temp.values()):    # a battle that never got both clients has no thread
            thread = getattr(game, 'thread', None)
            if thread is not None:
                thread.join(10)
        self.redis.stop()
        self.app.processEvents()
        self.assertEqual(dict(_FROM_ANOTHER_THREAD), {}, 'a socket of a client was used from another thread')

    def pump_until(self, condition, timeout=15.0):
        """The game server works on the Qt event loop: run it until ``condition`` holds."""
        self.assertTrue(_until(condition, timeout, self.app.processEvents), 'the game server did not come that far')

    def go_online(self, lobby, name):
        seen = []

        def typed_in():
            dialog = QApplication.activeModalWidget()
            seen.append(dialog)
            if isinstance(dialog, LoginDialog):
                dialog.username_edit.setText(name)
                dialog.password_edit.setText(self.PASSWORD)
                dialog.host_edit.setText('127.0.0.1')
                dialog.port_edit.setText(str(self.port))
                dialog.accept()

        QTimer.singleShot(0, typed_in)
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self.assertTrue(
            seen and isinstance(seen[0], LoginDialog),
            'LoginDialog did not open (seen=%r, launch_state=%r, start_enabled=%r, chips=%r)' % (
                seen, lobby.launch_state, lobby.btn_start.isEnabled(), chips(lobby)))

    def test_the_password_is_in_no_print_of_the_client(self):
        """Declared difference 4 of batch 4g (PENDING_ISSUES 73): ``Client`` printed what it wrote to the game
        server, the login frame with the password among it.  What it reads is still said."""
        alice = self.lobby()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.go_online(alice, 'alice')
            self.pump_until(lambda: 'read msg!' in printed.getvalue())       # the client is told its battle
        self.assertIn('read msg!', printed.getvalue())
        self.assertNotIn(self.PASSWORD, printed.getvalue())
        self.assertIn('alice', self.server.game_players)                     # and it was logged in all the same

    @quiet
    def test_two_lobbies_meet_on_the_server_and_play_till_one_gives_up(self):

        from net.ids import Signal

        from ui.battle_window import Client_UI
        from tests.test_web_server import ASK, _pick
        alice, bob = self.lobby(), self.lobby()
        self.go_online(alice, 'alice')
        self.go_online(bob, 'bob')
        windows = [lobby.battle_window for lobby in (alice, bob)]
        self.assertEqual([(window.online, lobby.launch_state, lobby.isVisible(), lobby.page) for window, lobby in zip(windows, (alice, bob))],
                         [(True, 'in_battle', True, 'battle')] * 2)
        self.pump_until(lambda: sorted(self.server.online_users) == ['alice', 'bob'])   # both logged in
        self.assertTrue(all(window.client.socket.state() == QTcpSocket.ConnectedState for window in windows))
        # what each window is asked, as it is asked it (the states arrive several to a reading:
        # the window keeps the last request it was given, so each one is caught as it comes)
        asked = [[], []]
        for window, mine in zip(windows, asked):
            def ask(state, action_required=None, window=window, mine=mine):
                if action_required in ASK:
                    mine.append((state, action_required))
                return Client_UI.update(window, state, action_required)
            window.update = ask
        answered = [0, 0]
        rounds = [0, 0]
        end = time.time() + 60

        def both_answered_five_turns():                             # the lead and every ask through round 5, each
            return min(rounds) >= 5
        # Each window is shown its messages at its own pace since batch 4j of the refactor (its play queue,
        # session/play.py): the two are not asked in the same turn of the event loop, so both are waited for --
        # answer by round (through round 5, skipping round 6+) so early faints that add forced switches never
        # produce [7, 5] != [6, 6] or deadlock a seat at 6 answers before round 5 (pending issue 120).
        while not both_answered_five_turns() and time.time() < end:
            self.app.processEvents()
            for at, window in enumerate(windows):
                if both_answered_five_turns():
                    break
                if len(asked[at]) <= answered[at]:
                    continue
                state, required = asked[at][answered[at]]
                if state['round'] > 5:
                    continue
                if answered[at] == 0:
                    self.assertEqual((required, state['round']), (Signal.Switch, 0))   # the lead is asked for first
                pick = _pick(state, required)
                window.client.send_action(pick['type'], pick['item'])
                answered[at] += 1
                rounds[at] = max(rounds[at], state['round'])
        # ... and a seat asked for more in between (a replacement, a forced switch) answered that too
        self.assertGreaterEqual(min(rounds), 5, 'the seats did not reach round 5: rounds=%s answered=%s' % (rounds, answered))
        self.assertGreaterEqual(min(answered), 6, 'the seats were not asked that often: %s' % (answered,))
        leads = [mine[0][0] for mine in asked]
        for mine, foe in ((0, 1), (1, 0)):                            # each sees the other's team as the foe's
            self.assertEqual([p['name'] for p in leads[mine]['foe_team']['pkms']],
                             [p['name'] for p in leads[foe]['my_team']['pkms']])
        windows[0].client.request_surrender()
        self.pump_until(lambda: all(window._battle_over for window in windows), 30)
        self.assertEqual([window._last_loser for window in windows], ['alice', 'alice'])
        self.pump_until(lambda: 'log:1' in self.redis.strings and not self.server.games)
        # closing the windows: each lobby is back, and may start again
        for lobby, window in zip((alice, bob), windows):
            window.close()
            self.assertEqual((lobby.launch_state, lobby.isVisible(), lobby.battle_window), ('idle', True, None))
            self.assertTrue(lobby.btn_start.isEnabled())
        self.assertEqual(dict((name, hashes['win']) for name, hashes in self.redis.hashes.items() if name.startswith('user:')),
                         {'user:alice': '0', 'user:bob': '1'})



class TabOrderTests(LobbyCase):
    """Tab goes through the sidebar from top to bottom, as the widgets are seen: the icon that
    unfolds it, the quick area, the rows of the navigation, the fold; then on into the page.
    Nothing sets that order: the sidebar's widgets are reached in the order they were made in,
    which is the order they are seen in.  These cases keep it so when the building is changed.
    The rows of the other games (``ui/games.py``) are stops too, where their repository is checked
    out: after 对战中心, in ``nav_games``, which is empty where it is not."""

    def tab_chain(self, lobby):
        """What Tab reaches from the lobby's first widget of the sidebar round to it: the
        lobby's own by name, the rows of the games by their page, the battle centre's as one 'set-up'."""
        names = {'rail': lobby.btn_rail, 'pve': lobby.btn_pve, 'pvp': lobby.btn_pvp, 'tier': lobby.quick_tier,
                 'team': lobby.quick_team, 'start': lobby.btn_start, 'more': lobby.btn_more, 'home': lobby.nav_home,
                 'center': lobby.nav_center, 'replay': lobby.nav_replay, 'fold': lobby.btn_collapse}
        names.update(dict((item.page, item) for item in lobby.nav_games))
        by_id = dict((id(widget), name) for name, widget in names.items())
        reached, widget, guard = [], lobby.btn_rail, 0
        while True:
            guard += 1
            self.assertLess(guard, 2000)
            if widget.focusPolicy() != Qt.NoFocus and widget.isVisible():
                place = by_id.get(id(widget), 'set-up' if lobby.setup.isAncestorOf(widget) else type(widget).__name__)
                if place != 'set-up' or not reached or reached[-1] != 'set-up':
                    reached.append(place)
            widget = widget.nextInFocusChain()
            if widget is lobby.btn_rail:
                break                                 # round: the order is a cycle
        return reached

    def test_unfolded_on_the_lobby_page(self):
        lobby = self.lobby()
        games = [item.page for item in lobby.nav_games]
        self.assertEqual(self.tab_chain(lobby), ['pve', 'pvp', 'tier', 'team', 'start', 'more', 'home', 'center'] + games
                         + ['replay', 'fold'])

    def test_folded_into_the_icon_bar(self):
        lobby = self.lobby()
        lobby.set_collapsed(True)
        self.settle()
        games = [item.page for item in lobby.nav_games]
        self.assertEqual(self.tab_chain(lobby), ['rail', 'home', 'center'] + games + ['replay', 'fold'])

    def test_on_into_the_battle_centre(self):
        lobby = self.lobby()
        QTest.mouseClick(lobby.nav_center, Qt.LeftButton)
        games = [item.page for item in lobby.nav_games]
        self.assertEqual(self.tab_chain(lobby),
                         ['pve', 'pvp', 'tier', 'team', 'start', 'more', 'home', 'center'] + games + ['replay', 'fold', 'set-up'])
        # the first of the set-up that is reached is the first of its own order
        widget = lobby.btn_collapse
        while not lobby.setup.isAncestorOf(widget) or widget.focusPolicy() == Qt.NoFocus or not widget.isVisible():
            widget = widget.nextInFocusChain()
        self.assertIs(widget, lobby.setup.combo_tier)
        lobby.set_collapsed(True)
        self.settle()
        self.assertEqual(self.tab_chain(lobby)[:5 + len(games)], ['rail', 'home', 'center'] + games + ['replay', 'fold'])
        self.assertEqual(self.tab_chain(lobby)[-1], 'set-up')


class ComingBackTests(LobbyCase):
    """Back in the lobby, the battle centre reads the settings again: the dialog the battle
    window opens for a rematch keeps its choice where the lobby's reads it.  Nothing is read
    again while they are as this dialog last read or wrote them."""

    def rematch_dialog(self):
        """The dialog the battle window opens for a rematch: a window's, on the same settings."""
        with contextlib.redirect_stdout(io.StringIO()):
            return TeamSelectionDialog(choose_opponent=True,
                                       settings=QSettings(self.setup_settings.fileName(), QSettings.IniFormat))

    @quiet
    def test_back_from_a_battle_the_dialog_reads_what_a_rematch_kept(self):
        lobby = self.lobby()
        d = lobby.setup
        ubers = list_preset_team_ids('ubers')
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        rematch = self.rematch_dialog()
        self.addCleanup(rematch.done, 0)
        rematch.combo_tier.setCurrentIndex(rematch.combo_tier.findData('ubers'))
        rematch.select_preset(ubers[-1])
        rematch.combo_opponent.setCurrentIndex(rematch.combo_opponent.findData('alpha'))
        rematch._on_ok()                                              # accepted: its choice is kept
        window.close()                                                # the lobby is back
        self.assertEqual((d.tier(), d.source(), d.shown_preset(), d.ai_level()), ('ubers', 'preset', ubers[-1], 'alpha'))
        self.assertEqual((d.combo_tier.currentData(), d.lbl_rule_tier.text(), d.lbl_rule_ai.text()),
                         ('ubers', '分级 Ubers', '对手 Alpha'))
        # the quick area shows the dialog as it is now
        self.assertEqual((lobby.quick_tier.currentData(), chosen(lobby)), ('ubers', ('preset', ubers[-1])))
        self.assertEqual(lobby._team_menu()[-2], (('random', None), '随机队伍（Ubers）'))
        self.assertEqual(chips(lobby), ['对手 Alpha（默认 Genius）'])
        self.assertEqual((lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (True, True))

    @quiet
    def test_nothing_is_read_again_while_the_settings_are_as_they_were(self):
        lobby = self.lobby()
        d = lobby.setup
        d.choose('random')
        d.redraw_random()
        d.choose('preset')
        ou = list_preset_team_ids('ou')
        d.toggle_favourite(ou[9])                                     # this dialog writes the settings itself
        d.search.setText('Mawile')
        self.assertEqual(d.shown_preset(), ou[2])                     # what the search leaves
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        window.close()                                                # back: nothing else wrote the settings
        self.assertEqual((d.search.text(), d.shown_preset(), ou[9] in d.favourite_ids()), ('Mawile', ou[2], True))
        self.assertFalse(d.reload_settings())
        rematch = self.rematch_dialog()                               # a rematch that changed nothing
        self.addCleanup(rematch.done, 0)
        rematch._on_ok()
        self.assertFalse(d.reload_settings())                         # the same choice is no change

    def test_what_is_no_longer_kept_is_taken_off_the_dialog(self):
        lobby = self.lobby()
        d = lobby.setup
        d.choose('paste')
        d.txt_paste.setPlainText(SAMPLE_TEXT)
        d.submit()
        for key in ('team/pasted', 'team/file', 'team/mode', 'opponent/level'):   # as settings from before, or cleared
            self.setup_settings.remove(key)
        self.setup_settings.sync()
        self.assertTrue(d.reload_settings())
        self.assertEqual((d.pasted_text(), d.source(), d.file_path), ('', 'preset', None))
        self.assertEqual(d.check.status, STATUS_VALID)
        self.assertEqual(d.ai_level(), 'genius')
        self.assertEqual(chosen(lobby), ('preset', d.shown_preset()))


class OnlineMatchmakingLobbyTests(LobbyCase):
    """Lobby quick-area warning chip and LoginDialog handoff when playing up in PvP (pending issue 89)."""

    @quiet
    def test_pvp_play_up_shows_warn_chip_and_hands_match_tier_to_login_and_client(self):
        lobby = self.lobby()
        d = lobby.setup
        QTest.mouseClick(lobby.btn_pvp, Qt.LeftButton)
        # Same-tier PvP has only the standard paired chip.
        self.assertEqual([(c._text, c.tone, c.actionable) for c in lobby._chips],
                         [('登录后由服务器配对', 'plain', False)])
        # Switch to UU and explicitly choose OU matchmaking tier -> amber warn chip appears.
        d.combo_tier.setCurrentIndex(d.combo_tier.findData('uu'))
        d.choose('preset')
        uu_id = d.presets_shown()[0]
        d.select_preset(uu_id)
        d.combo_match_tier.setCurrentIndex(d.combo_match_tier.findData('ou'))
        self.assertEqual([(c._text, c.tone, c.actionable) for c in lobby._chips], [
            ('登录后由服务器配对', 'plain', False),
            ('跨分级匹配 OU · 推荐 UU', 'warn', True),
        ])
        # Start online: LoginDialog receives team_tier='uu', match_tier='ou'; switching to ubers
        # in LoginDialog overrides the wire sent to the server.
        seen = []
        sent = []

        class PickUbers(LoginDialog):
            def exec_(self):
                seen.append((self.lbl_team_tier.text(), self.match_tier()))
                self.username_edit.setText('uu_player')
                self.combo_match_tier.setCurrentIndex(self.combo_match_tier.findData('ubers'))
                self.accept()
                return 1

        with patch.object(lobby_mod, 'LoginDialog', PickUbers), \
                patch.object(Client, 'connect_to_server',
                             lambda client, host, port, user, pw: sent.append(client.team_wire_payload)):
            QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        self.assertEqual(seen, [('UU', 'ou')])
        self.assertEqual(sent, ['PRESET|%d|ubers' % uu_id])
        if lobby.battle_window is not None:
            window = lobby.battle_window
            lobby._window_closing(window)
            window.close()
            window.deleteLater()


class EntryPointTests(unittest.TestCase):
    """The entry ``app.run`` (the old root ``run.py``) and ``run_client_lobby``."""

    def test_without_arguments_the_lobby_opens_and_the_terminal_is_not_asked(self):
        with patch.object(run, 'run_client_lobby') as lobby, patch('builtins.input') as asked:
            self.assertEqual(run.main([]), 0)
        lobby.assert_called_once_with()
        asked.assert_not_called()

    def test_with_menu_the_terminal_menu_is_as_it_was(self):
        prompt = '0: AI vs AI\n1: PVE\n2: PVP Online\n3: Replay (playback only)\nSelect game Mode: '
        modes = {mode: Mock() for mode in run.runners}
        with patch.dict(run.runners, modes), patch('builtins.input', side_effect=['x', '9', '3']) as asked:
            self.assertEqual(run.main(['--menu']), 0)
        self.assertEqual([call[0][0] for call in asked.call_args_list], [prompt, prompt, prompt])   # asked until a mode is typed
        modes['replay'].assert_called_once_with()
        for mode in ('test', '1p', 'ol'):
            modes[mode].assert_not_called()
        for key, mode in run.valid_modes.items():                   # and each key starts its own mode
            modes = {name: Mock() for name in run.runners}
            with patch.dict(run.runners, modes), patch('builtins.input', return_value=key):
                self.assertEqual(run.main(['--menu']), 0)
            modes[mode].assert_called_once_with()

    def test_the_modes_go_to_their_runners(self):
        for key, mode in (('0', 'test'), ('1', '1p'), ('2', 'ol'), ('3', 'replay')):
            self.assertEqual(run.valid_modes[key], mode)
            self.assertIs(run.runners[mode], getattr(client_mod, {'test': 'run_client_test', '1p': 'run_client_1p',
                                                                   'ol': 'run_client_online', 'replay': 'run_client_replay'}[mode]))
        online = Mock()
        with patch.dict(run.runners, {'ol': online}):
            run.run_mode('ol')
        online.assert_called_once_with()

    def test_the_lobby_shows_a_window_and_runs_until_it_closes(self):
        loop = Mock()
        with patch.object(client_mod, 'QApplication', lambda argv: loop), patch.object(lobby_mod, 'LobbyWindow') as window:
            client_mod.run_client_lobby()
        window.assert_called_once_with()
        window.return_value.show.assert_called_once_with()
        loop.exec_.assert_called_once_with()

    def test_help_and_what_is_not_understood(self):
        out, err = io.StringIO(), io.StringIO()
        with patch('sys.stdout', out):
            self.assertEqual(run.main(['--help']), 0)
        self.assertIn('python -m app [--menu]', out.getvalue())
        self.assertIn('--menu', out.getvalue())
        with patch('sys.stderr', err):
            self.assertEqual(run.main(['--lobby']), 2)
        self.assertIn('unknown arguments: --lobby', err.getvalue())
        self.assertIn('python -m app [--menu]', err.getvalue())


if __name__ == '__main__':
    unittest.main()
