# -*- coding: utf-8 -*-
"""Tests for what a player sets up before a battle (docs/plans/UI_UX_REVIEW.md, items
11 and 12): the setup dialog (the tier of the game, a team pasted in, the full preview,
how strong the opponent is, the last choice remembered) and the local battle started
from it.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import io
import os
import re
import shutil
import tempfile
import time
import types
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication, QMessageBox

import main.game as game_mod
from main import team_selection
from lib.read_team import (TIERS, TIER_LABELS, TeamParseError, list_preset_team_ids, parse_team_sheet,
                           preset_team_path, preset_tier)
from main.client import Client
from main.player import AlphaPlayer, GeniusPlayer, RandomPlayer, SmartPlayer
from main.team_selection import BattleSetup, TeamChoice, TeamSelectionDialog, describe_team
from main.ui_player import myPlayer
from tests.test_tiers import pin_random_tier, tiers_of

# the same set six times: enough for the parser, and every line of it is known
ONE_SET = (
    'Landorus-Therian @ Choice Scarf\n'
    'Ability: Intimidate\n'
    'EVs: 4 HP / 252 Atk / 252 Spe\n'
    'Jolly Nature\n'
    '- Earthquake\n'
    '- U-turn\n'
    '- Stone Edge\n'
    '- Stealth Rock'
)
TEAM_TEXT = '\n\n'.join([ONE_SET] * 6)


def quiet(fn):
    """The engine prints whatever it builds; keep that out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def preset_text(tid):
    with open(preset_team_path(tid), 'r', encoding='utf-8', errors='replace') as f:   # team/NNN_slug.txt
        return f.read()


_LOADABLE_PRESET = []


@quiet
def first_preset_that_parses():
    """``(id, text)`` of the first preset team the parser takes, or ``(None, None)``.
    A few presets do not parse, so a random one cannot be relied on in a test."""
    if not _LOADABLE_PRESET:
        for tid in list_preset_team_ids():
            try:
                parse_team_sheet(preset_text(tid))
            except TeamParseError:
                continue
            _LOADABLE_PRESET.append((tid, preset_text(tid)))
            break
        else:
            _LOADABLE_PRESET.append((None, None))
    return _LOADABLE_PRESET[0]


def loadable_team():
    """A team choice for a battle in a test: a preset that parses, never a random one."""
    tid, _ = first_preset_that_parses()
    return TeamChoice(mode='preset', preset_id=tid)


class TeamPreviewTests(unittest.TestCase):
    @quiet
    def test_it_shows_what_the_engine_loads_for_each_pokemon(self):
        lines = describe_team(parse_team_sheet(TEAM_TEXT))
        self.assertEqual(len(lines), 18)                       # three lines per Pokémon
        self.assertRegex(lines[0], r'^1\. Landorus-Therian( [♂♀])? @ Choice Scarf$')
        self.assertEqual(lines[1], '    特性 Intimidate · Jolly 性格 · 努力值 4 HP / 252 Atk / 252 Spe')
        self.assertEqual(lines[2], '    Earthquake / U-turn / Stone Edge / Stealth Rock')
        self.assertTrue(lines[15].startswith('6. Landorus-Therian'))

    @quiet
    def test_a_preset_team_is_described_as_well(self):
        tid, text = first_preset_that_parses()
        if tid is None:
            self.skipTest('no preset team parses')
        pkms = parse_team_sheet(text)
        lines = describe_team(pkms)
        shown = '\n'.join(lines)
        self.assertEqual(len([line for line in lines if re.match(r'^\d+\. ', line)]), 6)
        for i, pkm in enumerate(pkms):
            self.assertTrue(any(line.startswith('%d. %s' % (i + 1, pkm.name)) for line in lines))
            self.assertIn(' / '.join(pkm.moves), shown)
            if pkm.item:
                self.assertIn(' @ ' + pkm.item, shown)


class SetupDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.settings = QSettings(os.path.join(tmp, 'settings.ini'), QSettings.IniFormat)

    def dialog(self, **kwargs):
        """A dialog that keeps its last choice in this test's settings, not on the machine."""
        with contextlib.redirect_stdout(io.StringIO()):
            self.last = TeamSelectionDialog(settings=self.settings, **kwargs)
        return self.last

    def accept(self, dialog):
        """Press OK.  Returns the setup, or ``None`` when the dialog refused; what it
        said in that case is in ``self.warnings``."""
        self.warnings = []
        with patch.object(QMessageBox, 'warning',
                          staticmethod(lambda *args, **kwargs: self.warnings.append(args))), \
                contextlib.redirect_stdout(io.StringIO()):
            dialog._on_ok()
        return dialog.get_setup()

    @property
    def preview(self):
        """What the dialog made last shows in its preview."""
        return self.last.txt_preview.toPlainText()

    def test_pasted_text_becomes_the_team(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        self.assertIn('解析成功', self.preview)
        self.assertIn('@ Choice Scarf', self.preview)
        self.assertIn('Earthquake / U-turn / Stone Edge / Stealth Rock', self.preview)
        self.assertEqual(self.accept(dlg),
                         BattleSetup(team=TeamChoice(mode='text', showdown_text=TEAM_TEXT, tier='ou'),
                                     ai_level='genius'))

    def test_what_the_rules_do_not_allow_is_warned_about_but_not_refused(self):
        """A team the engine can load but the rules do not allow: the preview says so, after what
        it would load, and the battle can still start."""
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        over_budget = TEAM_TEXT.replace('4 HP / 252 Atk / 252 Spe', '252 HP / 252 Atk / 252 Spe')
        dlg.txt_paste.setPlainText(over_budget)
        self.assertTrue(self.preview.startswith('解析成功（6 只）:'))           # no "已通过合法性检查"
        self.assertIn('Earthquake / U-turn / Stone Edge / Stealth Rock', self.preview)
        self.assertEqual(self.preview.count('合法性警告: Landorus-Therian: 756 total EVs'), 6)
        self.assertEqual(self.accept(dlg).team, TeamChoice(mode='text', showdown_text=over_budget, tier='ou'))

    def test_every_preset_is_read_by_its_number_and_passes_the_check(self):
        """Tier by tier, the dialog finds each ``team/NNN_slug.txt`` by its number, and no
        preset trips the check."""
        dlg = self.dialog(choose_opponent=False)
        for tier in TIERS:
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData(tier))
            for tid in list_preset_team_ids(tier):
                dlg.combo_preset.setCurrentIndex(dlg.combo_preset.findData(tid))
                self.assertEqual(dlg.combo_preset.currentData(), tid)
                self.assertTrue(self.preview.startswith('解析成功（6 只），已通过合法性检查:'), tid)
            self.assertEqual(self.accept(dlg).team, TeamChoice(mode='preset', preset_id=tid, tier=tier))

    def test_text_that_does_not_parse_is_shown_and_refused(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText('this is not a team')
        self.assertTrue(self.preview.startswith('解析失败'))
        self.assertIsNone(self.accept(dlg))
        self.assertEqual(len(self.warnings), 1)

    def test_empty_pasted_text_cannot_start_a_battle(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        self.assertEqual(self.preview, '')
        self.assertIsNone(self.accept(dlg))
        self.assertEqual(len(self.warnings), 1)

    def test_the_opponent_level_is_chosen_only_when_asked(self):
        offered = self.dialog(choose_opponent=True)
        self.assertEqual(offered.windowTitle(), '对战设置')
        combo = offered.combo_opponent
        self.assertEqual([combo.itemData(i) for i in range(combo.count())], list(game_mod.AI_LEVELS))
        combo.setCurrentIndex(combo.findData('alpha'))
        offered.choose('random')
        self.assertEqual(self.accept(offered),
                         BattleSetup(team=TeamChoice(mode='random', tier='ou'), ai_level='alpha'))

        plain = self.dialog(choose_opponent=False)          # online: the opponent is a person
        self.assertEqual(plain.windowTitle(), '选择队伍')
        self.assertIsNone(plain.combo_opponent)
        plain.choose('random')
        self.assertEqual(self.accept(plain), BattleSetup(team=TeamChoice(mode='random', tier='ou'), ai_level=None))

    def test_the_last_choice_comes_back(self):
        first = self.dialog(choose_opponent=True)
        first.choose('paste')
        first.txt_paste.setPlainText(TEAM_TEXT)
        first.combo_opponent.setCurrentIndex(first.combo_opponent.findData('smart'))
        self.accept(first)

        second = self.dialog(choose_opponent=True)
        self.assertEqual(second._mode(), 'paste')
        self.assertEqual(second.txt_paste.toPlainText(), TEAM_TEXT)
        self.assertEqual(second.combo_opponent.currentData(), 'smart')
        self.assertIn('解析成功', self.preview)              # and it is previewed at once

    def test_a_preset_choice_is_remembered(self):
        tid, _ = first_preset_that_parses()
        if tid is None:
            self.skipTest('no preset team parses')
        first = self.dialog(choose_opponent=True)
        self.assertEqual(first._mode(), 'preset')          # the default when there are presets
        first.combo_preset.setCurrentIndex(first.combo_preset.findData(tid))
        self.accept(first)

        second = self.dialog(choose_opponent=True)
        self.assertEqual(second._mode(), 'preset')
        self.assertEqual(second.combo_preset.currentData(), tid)
        self.assertEqual(self.accept(second).team, TeamChoice(mode='preset', preset_id=tid, tier=preset_tier(tid)))

    def test_the_tier_decides_which_presets_are_listed(self):
        """The tier is chosen first: the presets on offer are those of that tier, and the random
        page says its teams come from it."""
        dlg = self.dialog(choose_opponent=True)
        self.assertEqual([dlg.combo_tier.itemData(i) for i in range(dlg.combo_tier.count())], list(TIERS))
        for tier in TIERS:
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData(tier))
            listed = [dlg.combo_preset.itemData(i) for i in range(dlg.combo_preset.count())]
            self.assertEqual(listed, list_preset_team_ids(tier), tier)
            self.assertTrue(all(preset_tier(tid) == tier for tid in listed), tier)
            self.assertIn(TIER_LABELS[tier], dlg.lbl_random.text())
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
        dlg.choose('preset')
        self.assertEqual(dlg.combo_preset.count(), 110)                 # the UU collection, 392-501
        self.assertTrue(self.preview.startswith('解析成功（6 只），已通过合法性检查:'))

    def test_every_way_to_get_a_team_carries_the_tier_chosen(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
        dlg.choose('random')
        self.assertEqual(self.accept(dlg).team, TeamChoice(mode='random', tier='uu'))
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        self.assertEqual(self.accept(dlg).team, TeamChoice(mode='text', showdown_text=TEAM_TEXT, tier='uu'))
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        dlg.choose('preset')
        self.assertEqual(self.accept(dlg).team,
                         TeamChoice(mode='preset', preset_id=list_preset_team_ids('ubers')[0], tier='ubers'))

    def test_the_tier_is_remembered(self):
        first = self.dialog(choose_opponent=True)
        first.combo_tier.setCurrentIndex(first.combo_tier.findData('ubers'))
        first.combo_preset.setCurrentIndex(first.combo_preset.findData(161))
        self.assertEqual(self.accept(first).team, TeamChoice(mode='preset', preset_id=161, tier='ubers'))

        second = self.dialog(choose_opponent=True)
        self.assertEqual(second.combo_tier.currentData(), 'ubers')
        self.assertEqual(second.combo_preset.currentData(), 161)
        self.assertTrue(all(preset_tier(tid) == 'ubers' for tid in
                            [second.combo_preset.itemData(i) for i in range(second.combo_preset.count())]))

        third = self.dialog(choose_opponent=True)             # a random team: only the tier is remembered
        third.combo_tier.setCurrentIndex(third.combo_tier.findData('ubers'))
        third.choose('random')
        self.assertEqual(self.accept(third).team, TeamChoice(mode='random', tier='ubers'))
        fourth = self.dialog(choose_opponent=True)
        self.assertEqual((fourth._mode(), fourth.combo_tier.currentData()), ('random', 'ubers'))

    def test_settings_from_before_there_were_tiers_take_the_tier_of_the_last_preset(self):
        self.settings.setValue('team/mode', 'preset')
        self.settings.setValue('team/preset', '500')                    # a UU team, and no tier remembered
        self.settings.sync()
        dlg = self.dialog(choose_opponent=True)
        self.assertEqual(dlg.combo_tier.currentData(), 'uu')
        self.assertEqual(dlg.combo_preset.currentData(), 500)

    def test_a_tier_that_is_already_decided_is_kept(self):
        """Local two-player: the second player sets up in the tier the first chose."""
        dlg = self.dialog(choose_opponent=False, tier='uu')
        self.assertEqual(dlg.combo_tier.currentData(), 'uu')
        self.assertFalse(dlg.combo_tier.isEnabled())
        listed = [dlg.combo_preset.itemData(i) for i in range(dlg.combo_preset.count())]
        self.assertEqual(listed, list_preset_team_ids('uu'))
        dlg.choose('random')
        self.assertEqual(self.accept(dlg).team, TeamChoice(mode='random', tier='uu'))

    def test_a_file_is_read_and_remembered(self):
        path = os.path.join(tempfile.mkdtemp(), 'team.txt')
        self.addCleanup(shutil.rmtree, os.path.dirname(path), True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(TEAM_TEXT)

        first = self.dialog(choose_opponent=False)
        first.choose('file')
        with patch.object(team_selection.QFileDialog, 'getOpenFileName',
                          staticmethod(lambda *args, **kwargs: (path, ''))):
            first.btn_browse.click()
        self.assertEqual(first.lbl_file.text(), path)
        self.assertIn('解析成功', self.preview)
        self.assertEqual(self.accept(first).team, TeamChoice(mode='text', showdown_text=TEAM_TEXT, tier='ou'))

        second = self.dialog(choose_opponent=False)
        self.assertEqual(second._mode(), 'file')
        self.assertEqual(second._file_path, path)
        self.assertIn('解析成功', second.txt_preview.toPlainText())

    def test_the_clipboard_button_pastes(self):
        QApplication.clipboard().setText(TEAM_TEXT)
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('paste')
        dlg.btn_paste.click()
        self.assertEqual(dlg.txt_paste.toPlainText(), TEAM_TEXT)
        self.assertIn('解析成功', self.preview)

    def test_each_way_to_get_a_team_has_its_own_tab(self):
        dlg = self.dialog(choose_opponent=False)
        self.assertEqual([dlg.tabs.tabText(i) for i in range(dlg.tabs.count())],
                         ['从文件导入', '粘贴 Showdown 文本', '预置队伍', '随机队伍'])
        for mode in TeamSelectionDialog.MODES:
            dlg.choose(mode)
            self.assertEqual(dlg._mode(), mode)
        dlg.choose('random')                            # and the preview follows the tab
        self.assertEqual(self.preview, '')
        dlg.choose('paste')
        self.assertEqual(self.preview, '')

    def test_nothing_is_remembered_before_a_choice_is_accepted(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        dlg.reject()
        self.settings.sync()
        self.assertEqual(self.settings.allKeys(), [])


class OpponentLevelTests(unittest.TestCase):
    def setUp(self):
        self.default = game_mod.AI_LEVEL

    def tearDown(self):
        game_mod.AI_LEVEL = self.default

    @quiet
    def test_build_ai_takes_a_level(self):
        for level, cls in (('genius', GeniusPlayer), ('smart', SmartPlayer),
                           ('alpha', AlphaPlayer), ('random', RandomPlayer)):
            self.assertIs(type(game_mod.build_ai(level)), cls, level)
        gambler = game_mod.build_ai('genius-gambler')
        self.assertIs(type(gambler), GeniusPlayer)
        self.assertEqual(gambler.ai.t.name, 'gambler')
        with self.assertRaises(ValueError):
            game_mod.build_ai('wizard')

    @quiet
    def test_without_a_level_it_follows_the_module_setting(self):
        for level, cls in (('smart', SmartPlayer), ('alpha', AlphaPlayer)):
            game_mod.AI_LEVEL = level
            self.assertIs(type(game_mod.build_ai()), cls)
            self.assertIs(type(game_mod.build_ai(None)), cls)

    @quiet
    def test_a_game_builds_its_computer_players_at_the_given_level(self):
        self.assertEqual([type(p) for p in game_mod.Game(mode='test', ai_level='random').players],
                         [RandomPlayer, RandomPlayer])
        self.assertEqual([type(p) for p in game_mod.Game(mode='1p', ai_level='alpha').players],
                         [AlphaPlayer, myPlayer])
        game_mod.AI_LEVEL = 'alpha'
        self.assertEqual([type(p) for p in game_mod.Game(mode='test').players],
                         [AlphaPlayer, AlphaPlayer])

    @quiet
    def test_every_level_on_offer_can_be_built(self):
        self.assertEqual(game_mod.AI_LEVELS, ('genius', 'smart', 'alpha', 'random'))
        self.assertNotIn('beta', game_mod.AI_LEVELS)         # it crashes in four games out of ten
        for level in game_mod.AI_LEVELS:
            game_mod.build_ai(level)


class LocalBattleTests(unittest.TestCase):
    """``Client.start_local_battle`` with a real (threaded) game: the first battle and
    a rematch both come from the chosen team and opponent level."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def client(self):
        client = Client(1)
        self.addCleanup(self.stop, client)
        return client

    @staticmethod
    def once_teams_are_loaded(game, timeout=10.0):
        """Wait for the game's thread to give both seats their team.  Ending a game
        before that raises inside the engine's own loop (see the tests of that fix)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if all(len(getattr(p, 'pkms', [])) == 6 for p in game.players):
                return
            time.sleep(0.02)
        raise AssertionError('the teams were not loaded in time')

    @quiet
    def test_the_battle_is_built_with_the_chosen_opponent_and_team(self):
        tid, _ = first_preset_that_parses()
        if tid is None:
            self.skipTest('no preset team parses')
        client = self.client()
        client.start_local_battle(loadable_team(), 'alpha')
        game = client.game
        self.once_teams_are_loaded(game)
        self.assertEqual(game.play_mode, '1p')
        self.assertIs(type(game.players[0]), AlphaPlayer)
        human = game.players[1]
        self.assertIsInstance(human, myPlayer)
        self.assertTrue(human._team_configured)
        self.assertEqual(human._team_load_mode, 'preset')

    @quiet
    def test_the_computer_plays_a_team_of_the_players_tier(self):
        """Against the computer the game is of the human's tier, whatever way the human's team
        came by: the opponent's random team is one of that tier's presets.  A game that fell
        back to a random tier would be dealt Ubers or UU in two of the three rounds here."""
        client = self.client()
        with pin_random_tier(other_than=None):                 # a drawn tier always comes out OU
            for tier in TIERS:
                for choice in (TeamChoice(mode='preset', preset_id=list_preset_team_ids(tier)[-1], tier=tier),
                               TeamChoice(mode='random', tier=tier)):
                    client.start_local_battle(choice, 'random', rematch=client.game is not None)
                    game = client.game
                    self.once_teams_are_loaded(game)
                    computer, human = game.players
                    self.assertEqual((game.match_tier, computer.team_tier, human.team_tier), (tier,) * 3, choice)
                    self.assertEqual(tiers_of(computer.pkms), [tier], choice)
                    self.assertEqual(tiers_of(human.pkms), [tier], choice)

    @quiet
    def test_in_local_two_player_the_second_player_sets_up_in_the_tier_of_the_first(self):
        """``run_client_2p``: the game is of the tier the first player chose, and the second
        player's setup is given that tier."""
        import main.client as client_mod
        windows = []
        case = self

        class Window(object):
            """A player's window: asked for its setup, it takes a random team of the tier given."""

            def __init__(self, client, uid, ask_setup=False):
                self.client, self.uid, self.asked = client, uid, None
                windows.append(self)
                case.addCleanup(case.stop, client)           # whatever fails, the game is shut down

            def ask_battle_setup(self, choose_opponent=True, tier=None):
                self.asked = (choose_opponent, tier)
                return BattleSetup(team=TeamChoice(mode='random', tier=tier or 'uu'), ai_level=None)

        def exec_():                                     # the application loop, ended once the teams are dealt
            LocalBattleTests.once_teams_are_loaded(windows[0].client.game)
            return 0

        loop = types.SimpleNamespace(exec_=exec_)
        with patch.object(client_mod, 'Client_UI', Window), \
                patch.object(client_mod, 'QApplication', lambda argv: loop), \
                pin_random_tier(other_than='uu'), \
                contextlib.redirect_stdout(io.StringIO()):
            client_mod.run_client_2p()
        self.assertEqual([window.asked for window in windows], [(False, None), (False, 'uu')])
        game = windows[0].client.game
        self.assertEqual((game.play_mode, game.match_tier), ('2p', 'uu'))
        for window in windows:
            human = game.players[window.uid]
            self.assertEqual((human._team_tier, human.team_tier), ('uu', 'uu'))
            self.assertEqual(tiers_of(human.pkms), ['uu'])

    @quiet
    def test_a_rematch_stops_the_old_battle_and_builds_the_new_one(self):
        client = self.client()
        client.start_local_battle(loadable_team(), 'random')
        old = client.game
        self.once_teams_are_loaded(old)
        client.start_local_battle(loadable_team(), 'alpha', rematch=True)
        self.once_teams_are_loaded(client.game)
        self.assertTrue(old.end)
        self.assertFalse(old.thread.is_alive())
        self.assertIsNot(client.game, old)
        self.assertIs(type(client.game.players[0]), AlphaPlayer)

    @quiet
    def test_an_unknown_level_starts_nothing(self):
        client = self.client()
        with self.assertRaises(ValueError):
            client.start_local_battle(loadable_team(), 'wizard')
        self.assertIsNone(client.game)

    @staticmethod
    @quiet
    def stop(client):
        if client.game is not None:
            client.game.shutdown_and_join()


if __name__ == '__main__':
    unittest.main()
