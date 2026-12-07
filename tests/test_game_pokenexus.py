# -*- coding: utf-8 -*-
"""Tests for the games the lobby lists besides the battle (``ui/games.py``): PokeNexus, its own
repository mounted at ``games/pokenexus``.

Checked offscreen: the row of the game in the navigation and the page its click opens -- made once,
which is when the game is loaded, by name and without the root of its repository on ``sys.path``;
what the lobby hands the game (the assets repository this repository reads its sprites from, a
directory of its own for what the game writes, its own style and nobody else's); that the
application's style and the lobby's own pages are the same with the game loaded; the game's
"返回大厅"; that a battle on its page and the game on its own stay apart; that a game in progress is
saved quietly when the lobby closes; and that where the submodule is not checked out there is no row
and the status bar says how to get it.

The tests that need the game are skipped where its submodule is not checked out (the one about the
missing submodule runs everywhere).  The game's own tests stay in its repository:
``python -m unittest discover -s games/pokenexus/tests -t games/pokenexus``.
"""
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPalette
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QScrollArea

import tests.test_ui_setup as setup_tests
import ui.games as games
import ui.lobby as lobby_mod
from main import team_art
from tests.test_ui_lobby import LobbyCase
from tests.test_ui_setup import quiet

CHECKED_OUT = games.POKENEXUS.checked_out()
NEW_GAME = {'ai_players': [], 'intercept': [True, True], 'seed': 5, 'audience': None, 'scenario': 0}   # hotseat: it waits for a player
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
        self.data = os.path.join(self.root, 'data', 'pokenexus')
        patcher = patch.object(games, 'POKENEXUS_DATA', self.data)
        patcher.start()
        self.addCleanup(patcher.stop)

    def game_page(self, lobby):
        """The row of the game clicked (the first time: its page is made), and that page."""
        QTest.mouseClick(lobby.nav_games[0], Qt.LeftButton)
        self.settle()
        return lobby._game_pages['nexus'][1]

    def started(self, lobby):
        """The quick area's Start, and the battle's window once its teams are loaded.  (``LocalBattleTests`` is taken
        through its module: a test class named in a test module's namespace is collected a second time, pending 140.)"""
        QTest.mouseClick(lobby.btn_start, Qt.LeftButton)
        window = lobby.battle_window
        setup_tests.LocalBattleTests.once_teams_are_loaded(window.client.game)
        self.settle()
        return window


class MissingGameTests(GameCase):
    """Where the game's submodule is not checked out (a clone without it): hidden, not greyed out."""

    def test_there_is_no_row_and_the_status_bar_says_how_to_get_it(self):
        with patch.object(games, 'POKENEXUS_ROOT', os.path.join(self.root, 'nowhere')):
            lobby = self.lobby()
            self.assertEqual(games.POKENEXUS.checked_out(), False)
        self.assertEqual([(item.text(), item.isVisible()) for item in lobby.nav_rows()],
                         [('大厅', True), ('对战中心', True), ('回放', True), ('我的对战', False)])
        self.assertEqual((lobby.nav_games, lobby.lbl_games.text(), lobby.lbl_games.isHidden()),
                         ([], games.POKENEXUS.missing, False))
        self.assertIn('git submodule update --init games/pokenexus', lobby.lbl_games.text())
        self.assertEqual((lobby.pages.count(), lobby._game_pages), (3, {}))
        with patch.object(games, 'POKENEXUS_ROOT', os.path.join(self.root, 'nowhere')):
            with self.assertRaises(ValueError):
                lobby.show_page('nexus')                    # nothing to show: no page was made for it
        self.assertEqual((lobby.pages.count(), lobby._game_pages), (3, {}))

    def test_the_sentence_is_whole_where_the_bar_has_room_and_yields_where_it_has_not(self):
        """At the design's size the sentence is drawn whole.  The least window with the assets missing as well is
        more than the bar has room for: the sentence is the one that yields (it ends in an ellipsis, the whole of it
        is its tool tip); the assets' sentence and the window's least size are as before."""
        def lobby_without(assets_too):
            """A lobby with the game not checked out, the assets not either when ``assets_too``: it, and what
            the status bar then says of the assets."""
            with patch.object(games, 'POKENEXUS_ROOT', os.path.join(self.root, 'nowhere')):
                hidden = patch.object(lobby_mod.team_art, 'SPRITE_DIR', os.path.join(self.root, 'no-such-assets'))
                with hidden if assets_too else contextlib.nullcontext():
                    return self.lobby(), lobby_mod.asset_fact()[0]
        lobby, _ = lobby_without(assets_too=False)
        self.assertEqual(lobby.lbl_games.elided(lobby.lbl_games.width()), lobby.lbl_games.text())
        self.assertEqual((lobby.lbl_games.toolTip(), lobby.lbl_games.objectName()),
                         (lobby.lbl_games.text(), 'StatusFact'))
        lobby, assets_sentence = lobby_without(assets_too=True)
        lobby.resize(1024, 640)
        self.settle()
        self.assertEqual((lobby.width(), lobby.height(), lobby.minimumWidth(), lobby.minimumHeight()),
                         (1024, 640, 1024, 640))
        self.assertEqual(lobby.lbl_assets.text(), assets_sentence)
        self.assertLess(lobby.lbl_games.width(), lobby.lbl_games.sizeHint().width())    # less room than its text takes
        shown = lobby.lbl_games.elided(lobby.lbl_games.width())
        self.assertEqual((shown.startswith('缺少'), shown.endswith('…'), shown != lobby.lbl_games.text(),
                          lobby.lbl_games.toolTip() == games.POKENEXUS.missing), (True, True, True, True), shown)
        self.assertLessEqual(lobby.lbl_games.geometry().right(), lobby.lbl_versions.geometry().left())


@unittest.skipUnless(CHECKED_OUT, games.POKENEXUS.missing)
class GameTests(GameCase):

    def test_the_row_is_after_the_battle_centre_and_its_page_is_made_once(self):
        lobby = self.lobby()
        self.assertEqual([(item.page, item.text(), item.kind, item.isVisible()) for item in lobby.nav_rows()],
                         [('home', '大厅', 'home', True), ('center', '对战中心', 'battle', True), ('nexus', '超融合战棋', 'board', True),
                          (None, '回放', 'replay', True), ('battle', '我的对战', 'battle', False)])
        self.assertEqual((lobby.lbl_games.text(), lobby.lbl_games.isHidden()), ('', True))      # here: nothing to say
        self.assertEqual((lobby._game_pages, lobby.pages.count()), ({}, 3))                      # nothing of the game yet
        page = self.game_page(lobby)
        self.assertEqual(lobby._game_pages, {'nexus': (games.POKENEXUS, page)})
        self.assertEqual((lobby.page, lobby.pages.count(), lobby.pages.currentIndex(), lobby._page_index['nexus']),
                         ('nexus', 4, 3, 3))
        self.assertIs(lobby.pages.currentWidget(), page)
        self.assertIn('nexus', sys.modules)                       # loaded now, by its name
        for row in (lobby.nav_home, lobby.nav_center):            # the lobby's own pages still show, by their rows
            QTest.mouseClick(row, Qt.LeftButton)
            self.assertEqual(lobby.pages.currentWidget(), lobby.pages.widget(lobby._page_index[row.page]))
        self.assertIs(self.game_page(lobby), page)                # and the game's is the same page
        self.assertEqual((lobby.pages.count(), lobby._game_pages), (4, {'nexus': (games.POKENEXUS, page)}))

    def test_the_page_is_the_game_at_its_least_size_in_a_scrolling_area_under_the_lobbys_head(self):
        lobby = self.lobby()
        page = self.game_page(lobby)
        window = page.game_window
        self.assertIsInstance(page, QScrollArea)
        self.assertEqual((page.objectName(), page.widgetResizable(), page.frameShape()), ('GamePage', True, QScrollArea.NoFrame))
        self.assertIs(page.widget(), window)
        self.assertEqual((lobby.lbl_page.text(), lobby.lbl_eyebrow.text(), lobby.head.isHidden()), ('超融合战棋', 'POKÉNEXUS', False))
        self.assertEqual([item.isChecked() for item in lobby.nav_rows()], [False, False, True, False, False])
        self.assertEqual((window.embedded, window.minimumWidth(), window.minimumHeight()), (True, 1130, 700))
        # the design's size, the sidebar unfolded: the page has room for the whole game and nothing scrolls
        self.assertEqual((page.viewport().width(), page.viewport().height()), (1136, 716))
        self.assertEqual((window.width(), window.height()), (page.viewport().width(), page.viewport().height()))
        self.assertTrue(window.isVisible())
        self.assertEqual((page.horizontalScrollBar().maximum(), page.verticalScrollBar().maximum()), (0, 0))
        lobby.resize(1024, 640)                                   # the least window: the game keeps its size, the page scrolls
        self.settle()
        self.assertEqual((window.width(), window.height()), (1130, 700))
        self.assertGreater(page.horizontalScrollBar().maximum(), 0)
        self.assertGreater(page.verticalScrollBar().maximum(), 0)

    def test_the_lobby_hands_the_game_the_assets_repository_and_a_directory_of_its_own(self):
        window = self.game_page(self.lobby()).game_window
        data = Path(self.data)
        self.assertEqual((window.save_dir, window.replay_dir, window.settings.path),
                         (data / 'saves', data / 'replays', data / 'saves' / 'settings.json'))
        self.assertTrue(os.path.samefile(window.assets.shared, team_art.ASSETS_DIR))      # the battle window's own
        frames = window.assets.frames('pikachu', 60)
        self.assertEqual((len(frames), frames[0].width(), frames[0].height()), (33, 60, 60))
        self.assertEqual(window.menu.buttons['quit'].text(), '返回大厅')
        self.assertEqual([path for path in sys.path if path and os.path.exists(path)
                          and os.path.samefile(path, games.POKENEXUS_ROOT)], [])

    def test_opening_the_lobby_does_not_load_the_game(self):
        """In a process of its own (another test may have loaded the game already): the lobby comes up, and nothing
        of the game was imported for that."""
        code = 'import sys; import ui.lobby; print([name for name in sys.modules if name.split(".")[0] == "nexus"])'
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1')
        with open(os.devnull, 'w') as sink:
            done = subprocess.run([sys.executable, '-c', code], cwd=games.ROOT, env=env, stdout=subprocess.PIPE,
                                  stderr=sink, text=True)
        self.assertEqual(done.stdout.strip().splitlines()[-1], '[]')

    def test_the_game_is_loaded_by_its_name_from_its_submodule_once_per_process(self):
        root = games.POKENEXUS_ROOT
        with patch.object(games, '_package', None), patch.dict(sys.modules):
            for name in [name for name in sys.modules if name.split('.')[0] == 'nexus']:
                del sys.modules[name]                       # an earlier test may have the game loaded already
            first = games._load_pokenexus()
            self.assertIs(games._load_pokenexus(), first)
            self.assertIs(sys.modules['nexus'], first)
            self.assertTrue(os.path.samefile(os.path.dirname(first.__file__), os.path.join(root, 'nexus')))
            self.assertEqual([name for name in sys.modules if name.split('.')[0] == 'nexus'], ['nexus'])   # the package alone
            self.assertEqual(sys.modules['nexus'].__path__, [os.path.join(root, 'nexus')])
        with patch.object(games, '_package', None), patch.dict(sys.modules):
            broken = SimpleNamespace(exec_module=Mock(side_effect=ImportError('half of it is missing')))
            with patch.object(games.importlib.util, 'spec_from_file_location', return_value=SimpleNamespace(loader=broken)), \
                    patch.object(games.importlib.util, 'module_from_spec', return_value=type(sys)('nexus')):
                with self.assertRaises(ImportError):
                    games._load_pokenexus()
            self.assertEqual(('nexus' in sys.modules, games._package), (False, None))       # not answered the next time
        with patch.object(games, 'POKENEXUS_ROOT', os.path.join(self.root, 'nowhere')), patch.object(games, '_package', None):
            self.assertIsNone(games._load_pokenexus())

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
        window = page.game_window
        self.assertTrue(window.isVisible())
        self.assertNotEqual(window.styleSheet(), app.styleSheet())            # its style is its window's, not the application's
        self.assertEqual((app.styleSheet(), style_of(app)), style)            # the application's is what it was
        for row, image in zip(rows, before):
            self.assertEqual(grab(row), image)                              # the same page, pixel for pixel
            self.assertFalse(window.isVisible())                            # its page is not on show: it is not drawn

    @quiet
    def test_the_games_back_to_the_lobby_brings_the_lobby_home_and_the_game_stays_for_next_time(self):
        lobby = self.lobby()
        page = self.game_page(lobby)
        window = page.game_window
        window.to_menu()
        QTest.mouseClick(window.menu.buttons['quit'], Qt.LeftButton)         # its last button, as its own menu wires it
        self.settle()
        self.assertEqual((lobby.page, lobby.pages.currentWidget()), ('home', lobby.pages.widget(0)))
        self.assertEqual((lobby.nav_home.isChecked(), window.isVisible()), (True, False))
        self.assertEqual((window.controller.state, window.controller.engine), ('IDLE', None))
        self.assertIs(self.game_page(lobby), page)                          # next time: the same page and the same window
        self.assertTrue(window.isVisible())
        self.assertEqual(os.listdir(self.data) if os.path.isdir(self.data) else [], [])   # nothing was written to get here

    @quiet
    def test_a_battle_on_its_page_and_the_game_on_its_own_stay_apart(self):
        lobby = self.lobby()
        battle = self.started(lobby)
        self.assertEqual((lobby.page, battle.isVisible()), ('battle', True))
        page = self.game_page(lobby)
        window = page.game_window
        self.assertEqual((lobby.page, battle.isVisible(), window.isVisible()), ('nexus', False, True))
        self.assertEqual([item.isChecked() for item in (lobby.nav_games[0], lobby.nav_battle)], [True, False])
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton)                   # back to the battle: it went on
        self.settle()
        self.assertEqual((lobby.page, lobby.pages.currentIndex()), ('battle', lobby._page_index['battle']))
        self.assertEqual((battle.isVisible(), window.isVisible(), battle.client.game is not None), (True, False, True))
        QTest.mouseClick(lobby.nav_battle, Qt.LeftButton, pos=lobby.nav_battle._cross_room().center())   # the battle's cross
        self.settle()
        self.assertEqual((lobby.windows, lobby.page), ([], 'home'))
        self.assertIs(self.game_page(lobby), page)                          # the game is where it was
        self.assertEqual(window.controller.state, 'IDLE')

    @quiet
    def test_a_game_in_progress_is_saved_quietly_and_ended_when_the_lobby_closes(self):
        lobby = self.lobby()
        window = self.game_page(lobby).game_window
        window.notify, window.ask = Mock(), Mock()
        window.start(dict(NEW_GAME))
        self.settle()
        self.assertEqual(window.controller.state, 'HANDOFF')                # on, and waiting for its first player
        self.assertEqual(os.listdir(os.path.join(self.data, 'saves')) if os.path.isdir(self.data) else [], [])
        lobby.close()
        self.settle()
        self.assertEqual((window.controller.state, window.controller.engine), ('IDLE', None))
        saves = sorted(os.listdir(os.path.join(self.data, 'saves')))
        self.assertEqual(len(saves), 1, saves)
        self.assertEqual((window.notify.call_count, window.ask.call_count), (0, 0))
        written = sorted(str(path.relative_to(self.data)) for path in Path(self.data).rglob('*') if path.is_file())
        self.assertEqual(written, ['saves/' + saves[0]])
        for folder in (os.path.join(games.ROOT, 'saves'), os.path.join(games.POKENEXUS_ROOT, 'saves'),
                       os.path.join(games.POKENEXUS_ROOT, 'replays')):      # neither this repository nor the game's checkout
            self.assertFalse(os.path.exists(folder), folder)


if __name__ == '__main__':
    unittest.main()
