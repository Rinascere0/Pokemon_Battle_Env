# -*- coding: utf-8 -*-
"""Tests for the games the lobby lists besides the battle (``ui/games.py``): PokeShark, its own
repository mounted at ``games/pokeshark``.

Checked offscreen: the row of the game in the navigation and the page its click opens -- made once,
which is when the game is loaded, by name and without the root of its repository on ``sys.path``;
what the lobby hands the game (a directory of its own for what the game writes; the game keeps its
own settings and styles itself, and the application's style and the lobby's own pages are the same
with the game loaded); that the page fits the main area where the lobby's window is 1366 × 768 or
larger and scrolls under it, and that while a game is on its page has no head -- the game then has the
whole height of the main area (2026-12-12); that a game in progress goes on while the player is on another page
and that a game the computer plays out to its end is kept where the lobby said; the game's
"返回大厅"; that a battle on its page and the game on its own stay apart; that closing the lobby
stops the page and the process can end; and that where the submodule is not checked out there is no
row and the status bar says how to get it.

The tests that need the game are skipped where its submodule is not checked out (the two about the
missing submodule run everywhere).  The game's own tests stay in its repository:
``python -m unittest discover -s games/pokeshark/tests -t games/pokeshark``.
"""
import contextlib
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtGui import QPalette
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QScrollArea

import tests.test_ui_setup as setup_tests
import ui.games as games
import ui.lobby as lobby_mod
from ui.dialogs import setup_theme
from tests.test_ui_lobby import LobbyCase
from tests.test_ui_setup import quiet

CHECKED_OUT = games.POKESHARK.checked_out()
PAGE = 'pokeshark'
ROW = ('pokeshark', 'PokeShark', 'cards', True)
MISSING_ROWS = [('大厅', True), ('对战中心', True), ('回放', True), ('我的对战', False)]
OWN_ROWS = [('home', '大厅', 'home', True), ('center', '对战中心', 'battle', True)]
LAST_ROWS = [(None, '回放', 'replay', True), ('battle', '我的对战', 'battle', False)]
FIVE = {'mode': 'five_player_identity', 'difficulty': 'medium', 'hero': 'ganning', 'identity': 'rebel', 'pool': 'standard',
        'seed': 20261207}          # 甘宁 is of the Three Kingdoms: the game names its pool, for the page chooses 宝可梦 where nothing is kept (2026-12-11)
STYLE_ROLES = (QPalette.Window, QPalette.WindowText, QPalette.Base, QPalette.Text, QPalette.Button, QPalette.ButtonText,
               QPalette.Highlight, QPalette.HighlightedText, QPalette.ToolTipBase, QPalette.ToolTipText)


def style_of(app):
    """What the application's palette and font are (a ``QPalette`` equals itself only)."""
    return ([app.palette().color(QPalette.Active, role).name() for role in STYLE_ROLES], app.font().toString())


class GameCase(LobbyCase):
    """A lobby of its own (as the lobby's tests make one) and a directory of its own for what the game
    writes: never this repository's ``saves/``, nor the game's own checkout."""

    def setUp(self):
        super().setUp()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.data = os.path.join(self.root, 'data', 'pokeshark')
        patcher = patch.object(games, 'POKESHARK_DATA', self.data)
        patcher.start()
        self.addCleanup(patcher.stop)


class MissingGameTests(GameCase):
    """Where the game's submodule is not checked out (a clone without it): hidden, not greyed out."""

    def test_there_is_no_row_and_the_status_bar_says_how_to_get_it(self):
        with patch.object(games, 'POKESHARK_ROOT', os.path.join(self.root, 'nowhere')):
            lobby = self.lobby()
            self.assertEqual(games.POKESHARK.checked_out(), False)
        self.assertEqual([(item.text(), item.isVisible()) for item in lobby.nav_rows()], MISSING_ROWS)
        self.assertEqual((lobby.nav_games, lobby.lbl_games.text(), lobby.lbl_games.isHidden()),
                         ([], games.POKESHARK.missing, False))
        self.assertIn('git submodule update --init games/pokeshark', lobby.lbl_games.text())
        self.assertEqual((lobby.pages.count(), lobby._game_pages), (3, {}))
        with patch.object(games, 'POKESHARK_ROOT', os.path.join(self.root, 'nowhere')):
            with self.assertRaises(ValueError):
                lobby.show_page(PAGE)                     # nothing to show: no page was made for it
        self.assertEqual((lobby.pages.count(), lobby._game_pages, lobby.page), (3, {}, 'home'))

    def test_the_sentence_is_whole_where_the_bar_has_room_and_yields_where_it_has_not(self):
        """At the design's size the sentence is drawn whole.  The least window with the assets missing as well is
        more than the bar has room for: the sentence is the one that yields (it ends in an ellipsis, the whole of it
        is its tool tip)."""
        def lobby_without(assets_too):
            """A lobby with the game not checked out, the assets not either when ``assets_too``: it, and what
            the status bar then says of the assets."""
            with patch.object(games, 'POKESHARK_ROOT', os.path.join(self.root, 'nowhere')):
                hidden = patch.object(lobby_mod.team_art, 'SPRITE_DIR', os.path.join(self.root, 'no-such-assets'))
                with hidden if assets_too else contextlib.nullcontext():
                    return self.lobby()
        lobby = lobby_without(assets_too=False)
        self.assertEqual(lobby.lbl_games.elided(lobby.lbl_games.width()), lobby.lbl_games.text())
        self.assertEqual((lobby.lbl_games.toolTip(), lobby.lbl_games.objectName()),
                         (lobby.lbl_games.text(), 'StatusFact'))
        lobby = lobby_without(assets_too=True)
        lobby.resize(1024, 640)
        self.settle()
        self.assertEqual((lobby.width(), lobby.height(), lobby.minimumWidth(), lobby.minimumHeight()),
                         (1024, 640, 1024, 640))
        self.assertLess(lobby.lbl_games.width(), lobby.lbl_games.sizeHint().width())    # less room than its text takes
        shown = lobby.lbl_games.elided(lobby.lbl_games.width())
        self.assertEqual((shown.startswith('缺少'), shown.endswith('…'), shown != lobby.lbl_games.text(),
                          lobby.lbl_games.toolTip() == games.POKESHARK.missing), (True, True, True, True), shown)
        self.assertLessEqual(lobby.lbl_games.geometry().right(), lobby.lbl_versions.geometry().left())


@unittest.skipUnless(CHECKED_OUT, games.POKESHARK.missing)
class GameTests(GameCase):

    def setUp(self):
        super().setUp()
        # The page keeps its settings in the QSettings it makes for itself: here that is a file of this test's
        # directory, never the player's own.
        self.package = games._load_pokeshark()
        self.page_module = importlib.import_module('pokeshark.ui.page')
        file = os.path.join(self.root, 'shark-settings.ini')

        class Kept(QSettings):
            def __init__(self, *_args, **_kwargs):
                super().__init__(file, QSettings.IniFormat)

        patcher = patch.object(self.page_module, 'QSettings', Kept)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pacing = importlib.import_module('pokeshark.pacing')
        self.presenter = importlib.import_module('pokeshark.presenter')
        self.records = importlib.import_module('pokeshark.records')

    def game_page(self, lobby):
        """The row of the game clicked (the first time: its page is made), and that page."""
        QTest.mouseClick(lobby.nav_games[0], Qt.LeftButton)
        self.settle()
        return lobby._game_pages[PAGE][1]

    def started(self, lobby):
        """The quick area's Start, and the battle's window once its teams are loaded.  (``LocalBattleTests`` is taken
        through its module: a test class named in a test module's namespace is collected a second time, pending 140.)"""
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        self.settle()
        return window

    def turn(self, until, limit=120.0):
        """Turn the event loop until ``until()`` holds (the page's timer answers by itself); fail after ``limit`` seconds."""
        start = time.monotonic()
        while not until():
            self.app.processEvents()
            if time.monotonic() - start > limit:
                raise AssertionError(f'the game did not get there in {limit} seconds')
        self.settle()

    def quick(self):
        """Nothing is waited for: every stop of the game is over at once, and the computer answers for the player
        under 托管 without a pause (what the game's own tests give their pages as ``pace``)."""
        return [patch.object(self.pacing, name, {kind: 0 for kind in self.pacing.HOLD_MS} if name == 'HOLD_MS' else 0)
                for name in ('HOLD_MS', 'UNKNOWN_HOLD_MS', 'SPECTATE_MS', 'AUTO_MS')]

    def held(self):
        """Every pause of the game lasts ten minutes (the other end of ``quick``): an opening pause is still being
        held whenever a test reads it, on a machine however busy."""
        return [patch.object(self.pacing, name, {kind: 600000 for kind in self.pacing.HOLD_MS} if name == 'HOLD_MS' else 600000)
                for name in ('HOLD_MS', 'UNKNOWN_HOLD_MS')]

    def start(self, lobby):
        """Begin a five-player game from the widgets of the set-up, on a fixed seed."""
        panel = lobby._game_pages[PAGE][1].shark.setup_panel
        panel.select({key: FIVE[key] for key in ('mode', 'difficulty', 'hero', 'identity', 'pool')})
        panel.seed.setText(str(FIVE['seed']))
        panel.btn_start.click()
        self.settle()

    def test_the_row_is_after_the_battle_centre_and_its_page_is_made_once(self):
        lobby = self.lobby()
        self.assertEqual([(item.page, item.text(), item.kind, item.isVisible()) for item in lobby.nav_rows()],
                         OWN_ROWS + [ROW] + LAST_ROWS)
        self.assertEqual((lobby.lbl_games.text(), lobby.lbl_games.isHidden()), ('', True))      # here: nothing to say
        self.assertEqual((lobby._game_pages, lobby.pages.count()), ({}, 3))                      # nothing of the game yet
        page = self.game_page(lobby)
        self.assertEqual(lobby._game_pages, {PAGE: (games.POKESHARK, page)})
        self.assertEqual((lobby.page, lobby.pages.count(), lobby.pages.currentIndex(), lobby._page_index[PAGE]),
                         (PAGE, 4, 3, 3))
        self.assertIs(lobby.pages.currentWidget(), page)
        for row in (lobby.nav_home, lobby.nav_center):            # the lobby's own pages still show, by their rows
            QTest.mouseClick(row, Qt.LeftButton)
            self.assertEqual(lobby.pages.currentWidget(), lobby.pages.widget(lobby._page_index[row.page]))
        self.assertIs(self.game_page(lobby), page)                # and the game's is the same page
        self.assertEqual((lobby.pages.count(), lobby._game_pages), (4, {PAGE: (games.POKESHARK, page)}))

    def test_the_page_is_the_game_in_a_scrolling_area_that_fits_from_1366_by_768_and_scrolls_under_it(self):
        lobby = self.lobby()
        page = self.game_page(lobby)
        shark = page.shark
        self.assertIsInstance(page, QScrollArea)
        self.assertEqual((page.objectName(), page.widgetResizable(), page.frameShape()), ('GamePage', True, QScrollArea.NoFrame))
        self.assertIs(page.widget(), shark)
        self.assertEqual((lobby.lbl_page.text(), lobby.lbl_eyebrow.text(), lobby.head.isHidden()), ('PokeShark', 'CARD GAME', False))
        self.assertEqual([item.isChecked() for item in lobby.nav_rows()], [False, False, True, False, False])
        self.assertEqual((shark._embedded, shark.minimumWidth(), shark.minimumHeight()), (True, 900, 560))
        for size, room in (((1440, 900), (1136, 716)), ((1366, 768), (1062, 584))):
            lobby.resize(*size)                                  # the design's size and the common laptop's: the page
            self.settle()                                        # has room for the whole game and nothing scrolls
            self.assertEqual((page.viewport().width(), page.viewport().height()), room, size)
            self.assertEqual((shark.width(), shark.height()), room, size)
            self.assertEqual((page.horizontalScrollBar().maximum(), page.verticalScrollBar().maximum()), (0, 0), size)
        self.assertTrue(shark.isVisible())
        lobby.resize(1024, 640)                                   # the least window: the game keeps its least size, the page scrolls
        self.settle()
        self.assertEqual((shark.width(), shark.height()), (900, 560))
        self.assertGreater(page.horizontalScrollBar().maximum(), 0)
        self.assertGreater(page.verticalScrollBar().maximum(), 0)

    @quiet
    def test_while_a_game_is_on_the_page_of_the_game_has_no_head_and_the_game_has_the_whole_height(self):
        """The user's sixth list, item 4 (2026-12-12): the head of the page -- PokeShark, CARD GAME -- is on the page while
        its set-up is and goes while a game is on, as it is gone on the page of a battle: the game then has the whole height of
        the main area.  The game's page says so (``Game.playing``: the signal ``playing`` of the game), and the lobby keeps what
        was said: shown again while the game goes on elsewhere, the page has no head still; the lobby's own pages keep theirs;
        back at the set-up (the game's 离开), the head is back and the page has the room of the set-up again."""
        lobby = self.lobby()
        page = self.game_page(lobby)
        shark = page.shark
        heard = []
        told = games.POKESHARK.playing(page)                    # what the game gives is the page's own signal: the lobby hears it
        self.assertIsNotNone(told)
        self.assertEqual(told.signal, shark.playing.signal)
        told.connect(heard.append)
        self.assertEqual((lobby._game_on, lobby.head.isHidden()), ({}, False))
        for patcher in self.held():                                           # an opening pause is being held, whenever this reads
            patcher.start()
            self.addCleanup(patcher.stop)
        self.start(lobby)
        self.assertEqual((lobby._game_on, lobby.head.isHidden(), heard), ({PAGE: True}, True, [True]))
        for size, room in (((1440, 900), (1136, 772)), ((1366, 768), (1062, 640))):
            lobby.resize(*size)                                  # the head's room is the game's
            self.settle()
            self.assertEqual((page.viewport().width(), page.viewport().height()), room, size)
            self.assertEqual((shark.width(), shark.height()), room, size)
            self.assertEqual((page.horizontalScrollBar().maximum(), page.verticalScrollBar().maximum()), (0, 0), size)
        QTest.mouseClick(lobby.nav_home, Qt.LeftButton)         # elsewhere in the lobby: its own page keeps its head
        self.settle()
        self.assertEqual((lobby.page, lobby.head.isHidden(), lobby._game_on), ('home', False, {PAGE: True}))
        self.assertIs(self.game_page(lobby), page)                # the game's page again, the game still on: no head still
        self.assertEqual((lobby.page, lobby.head.isHidden(), shark.isVisible()), (PAGE, True, True))
        shark.top_bar.leave_clicked.emit()                        # the game's 离开: back at its set-up
        self.settle()
        self.assertEqual((heard, lobby._game_on, lobby.head.isHidden(), shark.showing_setup()), ([True, False], {PAGE: False}, False, True))
        self.assertEqual((lobby.page, lobby.lbl_page.text(), lobby.lbl_eyebrow.text()), (PAGE, 'PokeShark', 'CARD GAME'))
        lobby.resize(1366, 768)
        self.settle()
        self.assertEqual((shark.width(), shark.height()), (1062, 584))        # the room of the set-up again

    def test_the_lobby_hands_the_game_a_directory_of_its_own_and_leaves_the_rest_to_it(self):
        page = self.game_page(self.lobby())
        shark = page.shark
        self.assertEqual(Path(shark._data_dir), Path(self.data))
        self.assertIsInstance(shark._settings, QSettings)
        self.assertEqual(Path(shark._settings.fileName()), Path(self.root) / 'shark-settings.ini')   # not the player's own
        self.assertEqual((shark.showing_setup(), shark.top_bar.lbl_title.isHidden(), shark.setup_panel.btn_leave.text(),
                          shark.setup_panel.btn_leave.isVisible()), (True, True, '返回大厅', True))  # the head of the page names it
        self.assertEqual([path for path in sys.path if path and os.path.exists(path)
                          and os.path.samefile(path, games.POKESHARK_ROOT)], [])   # its root is never on the path

    def test_opening_the_lobby_does_not_load_the_game(self):
        """In a process of its own (another test may have loaded the game already): the lobby comes up, and nothing
        of the game was imported for that."""
        code = 'import sys; import ui.lobby; print([name for name in sys.modules if name.split(".")[0] == "pokeshark"])'
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1')
        with open(os.devnull, 'w') as sink:
            done = subprocess.run([sys.executable, '-c', code], cwd=games.ROOT, env=env, stdout=subprocess.PIPE,
                                  stderr=sink, text=True)
        self.assertEqual(done.stdout.strip().splitlines()[-1], '[]')

    def test_the_game_is_loaded_by_its_name_from_its_submodule_once_per_process(self):
        root = games.POKESHARK_ROOT
        with patch.object(games, '_package', None), patch.dict(sys.modules):
            for name in [name for name in sys.modules if name.split('.')[0] == PAGE]:
                del sys.modules[name]                       # an earlier test may have the game loaded already
            first = games._load_pokeshark()
            self.assertIs(games._load_pokeshark(), first)
            self.assertIs(sys.modules[PAGE], first)
            self.assertTrue(os.path.samefile(os.path.dirname(first.__file__), os.path.join(root, PAGE)))
            self.assertEqual([name for name in sys.modules if name.split('.')[0] == PAGE], [PAGE])   # the package alone
            self.assertEqual(sys.modules[PAGE].__path__, [os.path.join(root, PAGE)])
        with patch.object(games, '_package', None), patch.dict(sys.modules):
            broken = SimpleNamespace(exec_module=Mock(side_effect=ImportError('half of it is missing')))
            with patch.object(games.importlib.util, 'spec_from_file_location', return_value=SimpleNamespace(loader=broken)), \
                    patch.object(games.importlib.util, 'module_from_spec', return_value=type(sys)(PAGE)):
                with self.assertRaises(ImportError):
                    games._load_pokeshark()
            self.assertEqual((PAGE in sys.modules, games._package), (False, None))       # not answered the next time
        with patch.object(games, 'POKESHARK_ROOT', os.path.join(self.root, 'nowhere')), patch.object(games, '_package', None):
            self.assertIsNone(games._load_pokeshark())

    def test_what_the_lobby_knows_of_the_game_is_read_without_qt(self):
        """The server of the lobby's page in a browser (``main/web_server.py``) asks this module for the same --
        what the row is called, whether the game's page for a browser is here, the module that handles what that
        page says -- where no page is ever made: in a process of its own, where Qt cannot be imported, all of it
        is had (Qt is imported where a desktop page is made, not above)."""
        code = '\n'.join([
            'import sys',
            'class NoQt:',
            '    def find_spec(self, name, path=None, target=None):',
            '        if name == "PyQt5" or name.startswith("PyQt5."):',
            '            raise ImportError("Qt is not needed for what the lobby knows of a game")',
            'sys.meta_path.insert(0, NoQt())',
            'import ui.games as games',
            'game = games.POKESHARK',
            'print(game.page, game.name, game.caption, game.icon, game.checked_out(), game.web())',
            'print(games.pokeshark_page().__name__, games.pokeshark_page().SharkLink.__name__)',
            'print([name for name in sys.modules if name.split(".")[0] == "PyQt5"])',
        ])
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        done = subprocess.run([sys.executable, '-c', code], cwd=games.ROOT, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip().splitlines()),
                         (0, ['pokeshark PokeShark CARD GAME cards True True', 'pokeshark.server SharkLink', '[]']),
                         done.stderr[-2000:])

    def test_whether_its_page_for_a_browser_is_here(self):
        """Checked out at a version that has the desktop page and no page for a browser yet: the desktop keeps its
        row, and the lobby's page in a browser is told that the game's is not here.  What the game writes between
        runs is one directory of this repository, for the desktop page and for the server alike."""
        self.assertEqual((games.POKESHARK.web(), games.pokeshark_page().__name__), (True, 'pokeshark.server'))
        with patch.object(games, 'POKESHARK_PAGE_FILES', ('shark.js', 'a file of a later version.css')):
            self.assertEqual((games.POKESHARK.checked_out(), games.POKESHARK.web(), games.pokeshark_page()),
                             (True, False, None))
        with patch.object(games, 'POKESHARK_ROOT', os.path.join(self.root, 'nowhere')):
            self.assertEqual((games.POKESHARK.checked_out(), games.POKESHARK.web(), games.pokeshark_page()),
                             (False, False, None))
        self.assertEqual((games.POKESHARK_RECORDS, games.pokeshark_page().__name__),
                         ('saves/pokeshark', 'pokeshark.server'))              # as they were

    def test_the_row_has_the_icon_of_two_cards_and_it_is_not_one_blob(self):
        """The icon at the size the rows draw it (two device pixels to one): the card in front outlined with its
        diamond, the top and right edge of the card behind it, and clear pixels between them."""
        image = setup_theme.icon('cards', '#FFFFFF', 18).toImage()
        self.assertEqual((image.width(), image.height()), (36, 36))

        def painted(x, y):
            return image.pixel(x, y) >> 24 != 0

        for x, y in ((22, 4), (7, 20), (16, 20)):              # the edge of the card behind, the card's left edge, the diamond
            self.assertTrue(painted(x, y), (x, y))
        for x, y in ((16, 14), (23, 7), (33, 33)):             # inside the card above the diamond, between the two cards, outside
            self.assertFalse(painted(x, y), (x, y))
        self.assertLess(sum(painted(x, y) for x in range(36) for y in range(36)), 36 * 36 // 2)

    @quiet
    def test_with_the_game_loaded_the_application_style_and_the_lobbys_own_pages_are_the_same(self):
        lobby = self.lobby()
        app = self.app

        def grab(row):                                        # the page of ``row``, its row clicked as a player would (it has the focus)
            QTest.mouseClick(row, Qt.LeftButton)
            QTest.mouseMove(lobby.header)                    # off the rows: none of them shows as hovered
            self.settle()
            return lobby.grab().toImage()
        rows = (lobby.nav_home, lobby.nav_center)
        before = [grab(row) for row in rows]
        style = (app.styleSheet(), style_of(app))
        page = self.game_page(lobby)
        shark = page.shark
        self.assertTrue(shark.isVisible())
        self.assertTrue(lobby.isActiveWindow())                              # nothing took the focus from the lobby
        self.assertNotEqual(shark.styleSheet(), app.styleSheet())            # its style is its page's, not the application's
        self.assertEqual((app.styleSheet(), style_of(app)), style)            # the application's is what it was
        for row, image in zip(rows, before):
            self.assertEqual(grab(row), image)                              # the same page, pixel for pixel
            self.assertFalse(shark.isVisible())                             # its page is not on show: it is not drawn

    @quiet
    def test_the_games_back_to_the_lobby_brings_the_lobby_home_and_the_game_stays_for_next_time(self):
        lobby = self.lobby()
        page = self.game_page(lobby)
        shark = page.shark
        QTest.mouseClick(shark.setup_panel.btn_leave, Qt.LeftButton)         # its "返回大厅", as its set-up wires it
        self.settle()
        self.assertEqual((lobby.page, lobby.pages.currentWidget()), ('home', lobby.pages.widget(0)))
        self.assertEqual((lobby.nav_home.isChecked(), shark.isVisible()), (True, False))
        self.assertIs(self.game_page(lobby), page)                          # next time: the same page and the same game
        self.assertTrue(shark.showing_setup())
        self.assertEqual(os.listdir(self.data) if os.path.isdir(self.data) else [], [])   # nothing was written to get here

    @quiet
    def test_a_battle_on_its_page_and_the_game_on_its_own_stay_apart(self):
        lobby = self.lobby()
        battle = self.started(lobby)
        self.assertEqual((lobby.page, battle.isVisible()), ('battle', True))
        page = self.game_page(lobby)
        shark = page.shark
        self.assertEqual((lobby.page, battle.isVisible(), shark.isVisible()), (PAGE, False, True))
        self.assertEqual([item.isChecked() for item in (lobby.nav_games[0], lobby.nav_battle)], [True, False])
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton)                   # back to the battle: it went on
        self.settle()
        self.assertEqual((lobby.page, lobby.pages.currentIndex()), ('battle', lobby._page_index['battle']))
        self.assertEqual((battle.isVisible(), shark.isVisible(), battle.client.game is not None), (True, False, True))
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton, pos=lobby.nav_battle._cross_room().center())   # the battle's cross
        self.settle()
        self.assertEqual((lobby.windows, lobby.page), ([], 'home'))
        self.assertIs(self.game_page(lobby), page)                          # the game is where it was
        self.assertTrue(shark.showing_setup())

    @quiet
    def test_a_game_in_progress_goes_on_while_the_player_is_elsewhere_and_is_kept_when_it_ends(self):
        lobby = self.lobby()
        page = self.game_page(lobby)
        shark = page.shark
        for patcher in self.quick():
            patcher.start()
            self.addCleanup(patcher.stop)
        self.start(lobby)
        self.assertTrue(shark.in_game())
        table = shark.table()
        QTest.mouseClick(lobby.nav_home, Qt.LeftButton)                     # away at once: the opening pauses pass by themselves
        self.turn(lambda: self.presenter.waits_for_person(shark.model()))
        asked = shark.model()['request']['id']
        self.assertEqual((lobby.page, shark.isVisible()), ('home', False))
        self.assertGreater(asked, 1)                                         # it went on with nobody looking
        self.assertIs(self.game_page(lobby), page)                           # back: the same game, waiting where it waited
        self.assertEqual((shark.table() is table, shark.model()['request']['id']), (True, asked))
        shark.top_bar.btn_auto.click()                                       # 托管: the computer plays the player's hand
        self.turn(lambda: shark.model()['result'] is not None)
        self.assertEqual((shark.overlay.isVisible(), self.records.summary(self.data)),
                         (True, {'games': 1, 'win': 0, 'loss': 1, 'draw': 0, 'unfinished': 0}))
        kept = self.records.read(self.data)
        self.assertEqual([(record['where'], record['outcome']['end_reason']) for record in kept], [('lobby', 'normal')])
        self.assertEqual(os.listdir(self.data), ['records.jsonl'])
        for folder in (os.path.join(games.ROOT, 'saves'), os.path.join(games.POKESHARK_ROOT, 'saves')):   # neither this
            self.assertFalse(os.path.exists(folder), folder)                             # repository nor the game's checkout

    @quiet
    def test_closing_the_lobby_stops_what_the_page_waited_for_and_the_process_can_end(self):
        lobby = self.lobby()
        shark = self.game_page(lobby).shark
        for patcher in self.held():                                           # an opening pause is being held, whenever this reads
            patcher.start()
            self.addCleanup(patcher.stop)
        self.start(lobby)
        self.assertTrue(shark.in_game())
        self.assertGreater(shark.waiting(), 0)
        lobby.close()
        self.settle()
        self.assertEqual((shark.waiting(), shark._timer.isActive()), (0, False))

    def test_a_process_that_opens_the_game_begins_one_and_closes_the_lobby_ends(self):
        """In a process of its own, so that what keeps a process up is seen: a page with a game in progress, a lobby
        that closes over it, and the interpreter's end (nothing of the game runs in a thread, and its timer is the
        page's own).  The game is one of a fixed seed, begun as the other tests begin it, with every pause held ten
        minutes: the page holds an opening pause whenever its values are read -- begun from the set-up as it opens
        (a duel, the seed left empty), the person is the first to act in some drawn games, and the page then waits
        for the person, rightly, with nothing being held."""
        code = '\n'.join([
            'import os, sys, tempfile',
            'sys.path.insert(0, %r)' % games.ROOT,
            'os.chdir(tempfile.mkdtemp())',
            'os.environ["QT_QPA_PLATFORM"] = "offscreen"',
            'from PyQt5.QtCore import QSettings',
            'from PyQt5.QtWidgets import QApplication',
            'from unittest.mock import patch',
            'import ui.games as games',
            'games.POKESHARK_DATA = os.path.join(os.getcwd(), "data", "pokeshark")',
            'import ui.lobby as lobby_mod',
            'from ui import battle_window as client_ui',
            'from ui.dialogs import team_selection',
            'app = QApplication([])',
            'with patch.object(team_selection, "screen_room", lambda: (1920, 1080)), patch.object(client_ui, "_ensure_icon_dir", lambda: None):',
            '    lobby = lobby_mod.LobbyWindow(settings=QSettings("lobby.ini", QSettings.IniFormat), setup_settings=QSettings("setup.ini", QSettings.IniFormat))',
            '    games._load_pokeshark()',
            '    import pokeshark.ui.page as page_module',
            '    page_module.QSettings = type("Kept", (QSettings,), {"__init__": lambda self, *a, **k: QSettings.__init__(self, "shark.ini", QSettings.IniFormat)})',
            '    import pokeshark.pacing as pacing',
            '    pacing.HOLD_MS = {kind: 600000 for kind in pacing.HOLD_MS}; pacing.UNKNOWN_HOLD_MS = 600000',
            '    lobby.show()',
            '    app.processEvents()',
            '    lobby.nav_games[0].click()',
            '    app.processEvents()',
            '    shark = lobby._game_pages["pokeshark"][1].shark',
            '    shark.setup_panel.select(%r)' % {key: FIVE[key] for key in ('mode', 'difficulty', 'hero', 'identity', 'pool')},
            '    shark.setup_panel.seed.setText(%r)' % str(FIVE['seed']),
            '    shark.setup_panel.btn_start.click()',
            '    for _ in range(20):',
            '        app.processEvents()',
            '    print("IN A GAME", shark.in_game(), shark.model()["request"] is not None, shark.waiting() > 0, flush=True)',
            '    lobby.close()',
            '    for _ in range(20):',
            '        app.processEvents()',
            '    print("CLOSED", shark.waiting(), shark._timer.isActive(), flush=True)',
            'print("THE END", flush=True)',
        ])
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1')
        with open(os.devnull, 'w') as sink:
            done = subprocess.run([sys.executable, '-c', code], cwd=games.ROOT, env=env, stdout=subprocess.PIPE,
                                  stderr=sink, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stdout.strip().splitlines()[-3:]),
                         (0, ['IN A GAME True True True', 'CLOSED 0 False', 'THE END']))


if __name__ == '__main__':
    unittest.main()
