# -*- coding: utf-8 -*-
"""Tests for the lobby (docs/plans/LOBBY_DESIGN.md, stage 1): the window ``python run.py`` opens.

What is checked, offscreen: its layout at the design's size and at the least size; that the
quick area of the sidebar and the battle centre (the setup dialog embedded as a page) are one
set-up, each side following the other; that both Start buttons start the same battle, with real
threads, and that closing the battle window brings the lobby back; the replay; and ``run.py``.
The dialog as a page is in ``tests/test_ui_setup.py`` (``EmbeddedDialogTests``).

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import io
import os
import platform
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QRect, QSettings, Qt, qVersion
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

import main.client as client_mod
import main.client_ui as client_ui
import main.team_selection as team_selection
import run
import ui.lobby as lobby_mod
from main import setup_theme
from lib.read_team import TIERS, list_preset_team_ids
from main.client import Client
from main.player import RandomPlayer
from main.team_preview import STATUS_EMPTY, STATUS_INVALID, STATUS_VALID
from main.team_selection import BattleSetup, TeamChoice, TeamSelectionDialog
from tests.test_tiers import signature
from tests.test_ui_setup import BROKEN_TEXT, SAMPLE_TEXT, LocalBattleTests, first_preset_that_parses, quiet, shown_team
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
        for patcher in (patch.object(team_selection, 'screen_room', lambda: (1920, 1080)),
                        patch.object(client_ui, '_ensure_icon_dir', lambda: None)):    # not into the repository
            patcher.start()
            self.addCleanup(patcher.stop)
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
            if lobby.battle_window is not None:
                quiet(lobby.battle_window.close)()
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
    """The sidebar and the battle centre are one set-up (docs/plans/LOBBY_DESIGN.md, section 7)."""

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
    def test_a_battle_is_played_with_the_team_and_the_opponent_shown_and_closing_it_brings_the_lobby_back(self):
        """With real threads.  The lobby hides while the battle is on; its window closing
        brings the lobby back at once (the application is not ended with its last visible
        window), with the set-up as it was, and another battle can be started."""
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
        self.assertFalse(lobby.isVisible())
        game = window.client.game
        LocalBattleTests.once_teams_are_loaded(game)
        self.assertEqual(game.play_mode, '1p')
        self.assertIs(type(game.players[0]), RandomPlayer)              # the opponent shown
        human = game.players[1]
        self.assertEqual((human._team_load_mode, human._team_preset_id, human._team_tier), ('preset', tid, 'ou'))
        self.assertEqual(signature(human.pkms), shown_team(tid))         # the team shown
        # the window closing: the lobby is back before the event is over, and for good
        window.close()
        self.assertTrue(lobby.isVisible())
        self.assertIsNone(lobby.battle_window)
        self.assertEqual((d.source(), d.shown_preset(), d.ai_level()), ('preset', tid, 'random'))
        self.assertEqual((lobby.btn_start.isEnabled(), d.btn_start.isEnabled()), (True, True))
        self.settle()
        self.assertEqual(ended, [])
        QTest.mouseClick(d.btn_start, Qt.LeftButton)                    # the other Start
        second = lobby.battle_window
        self.assertIsNot(second, window)
        LocalBattleTests.once_teams_are_loaded(second.client.game)
        self.assertIs(type(second.client.game.players[0]), RandomPlayer)
        self.assertEqual(signature(second.client.game.players[1].pkms), shown_team(tid))
        second.close()
        self.assertTrue(lobby.isVisible())
        self.assertIsNone(lobby.battle_window)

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
        self.assertTrue(all(not window.isVisible() for window in self.app.topLevelWidgets()
                            if isinstance(window, BattleWindow)))
        lobby.setup.combo_opponent.setCurrentIndex(lobby.setup.combo_opponent.findData('smart'))
        self.assertEqual(chips(lobby), ['对手 Smart（默认 Genius）'])   # the reason goes with the next change

    @quiet
    def test_the_replay_opens_its_window_and_the_lobby_is_back_when_it_closes(self):
        lobby = self.lobby()
        self.assertFalse(lobby.nav_replay.isCheckable())               # it is not a page of the main area
        QTest.mouseClick(lobby.nav_replay, Qt.LeftButton)
        window = lobby.battle_window
        self.assertIsInstance(window, BattleWindow)
        self.assertEqual((window.uid, window.online, window.replay_only), (0, False, True))
        self.assertEqual(lobby.page, 'home')
        self.assertFalse(lobby.isVisible())
        window.close()
        self.assertTrue(lobby.isVisible())
        self.assertIsNone(lobby.battle_window)


class EntryPointTests(unittest.TestCase):
    """``run.py`` and ``run_client_lobby``."""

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
        self.assertIn('python run.py [--menu]', out.getvalue())
        self.assertIn('--menu', out.getvalue())
        with patch('sys.stderr', err):
            self.assertEqual(run.main(['--lobby']), 2)
        self.assertIn('unknown arguments: --lobby', err.getvalue())
        self.assertIn('python run.py [--menu]', err.getvalue())


if __name__ == '__main__':
    unittest.main()
