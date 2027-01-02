# -*- coding: utf-8 -*-
"""Tests for what a player sets up before a battle (docs/plans/UI_UX_REVIEW.md, items
11, 12 and the redesign of the dialog): the setup dialog (the tier of the game, a team
from a preset, a file, pasted text or a random draw, the preview as six cards, the
check of the team and what it refuses, the browser of the presets, how strong the
opponent is, the last choice remembered), how it is laid out, and the local battle
started from it.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import io
import os
import random
import re
import shutil
import tempfile
import time
import types
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QPoint, QRect, QSettings, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QStyleOptionViewItem

from ai import gallery
import session.game as game_mod
import ai.players as player_mod
from ui.dialogs import team_selection
from data import teams as read_team

from data.teams import TIERS, TIER_LABELS, list_preset_team_ids, parse_team_sheet, preset_team_path, preset_tier

from app.desktop import Client
from ai.players import AlphaPlayer, GeniusPlayer, RandomPlayer, SmartPlayer
from ui.dialogs.team_browser import FAVOURITE_ROLE, TAGS, matches
from ui.dialogs.team_selection import (AI_LEVEL_LABELS, BattleSetup, TeamChoice, TeamSelectionDialog, apply_team_wire_to_my_player,
                                  describe_team)
from ui.dialogs.team_preview import (STATUS_EMPTY, STATUS_INVALID, STATUS_VALID, check_team, describe_check, empty_check,
                                  sheet_heads)
from ui.ui_player import myPlayer
from tests.test_tiers import pin_random_tier, signature, tiers_of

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
# six different Pokémon, the design's sample team: what the cards are checked with
SAMPLE_SETS = [
    'Landorus-Therian @ Focus Sash\nAbility: Intimidate\nEVs: 252 HP / 112 Def / 144 Spe\nImpish Nature\n'
    '- Stealth Rock\n- Earthquake\n- Hidden Power [Ice]\n- U-turn',
    'Mawile-Mega @ Mawilite\nAbility: Intimidate\nEVs: 92 HP / 252 Atk / 164 Spe\nJolly Nature\n'
    '- Sucker Punch\n- Knock Off\n- Iron Head\n- Swords Dance',
    'Greninja @ Life Orb\nAbility: Protean\nEVs: 4 HP / 252 SpA / 252 Spe\nTimid Nature\n'
    '- Hydro Pump\n- Ice Beam\n- Hidden Power [Fire]\n- Spikes',
    'Magearna @ Fairium Z\nAbility: Soul-Heart\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Trick Room\n- Fleur Cannon\n- Thunderbolt\n- Focus Blast',
    'Kartana @ Choice Scarf\nAbility: Beast Boost\nEVs: 4 HP / 252 Atk / 252 Spe\nJolly Nature\n'
    '- Leaf Blade\n- Sacred Sword\n- Smart Strike\n- Knock Off',
    'Tapu Lele @ Twisted Spoon\nAbility: Psychic Surge\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Calm Mind\n- Psyshock\n- Moonblast\n- Hidden Power [Fire]',
]
SAMPLE_TEXT = '\n\n'.join(SAMPLE_SETS)
# the team six times, every set over the budget of 510 effort values
OVER_BUDGET = TEAM_TEXT.replace('4 HP / 252 Atk / 252 Spe', '252 HP / 252 Atk / 252 Spe')
# the sample with an ability the species cannot carry (Kartana) and a nature that is a typo (Tapu Lele)
UNALLOWED = SAMPLE_TEXT.replace('Timid Nature\n- Calm Mind', 'Jolky Nature\n- Calm Mind').replace(
    'Ability: Beast Boost', 'Ability: Transposer')
# the sample with one set missing and one set that cannot be read (two moves only)
BROKEN_SETS = SAMPLE_SETS[:2] + ['Greninja @ Life Orb\nAbility: Protean\n- Hydro Pump\n- Ice Beam'] + SAMPLE_SETS[3:5]
BROKEN_TEXT = '\n\n'.join(BROKEN_SETS)

PASSED = '队伍完整 · 数据检查通过'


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


def tags_of(card):
    """The type tags on a card of the preview, in order."""
    return [card.tags.itemAt(i).widget().text() for i in range(card.tags.count()) if card.tags.itemAt(i).widget()]


def chips_of(preview):
    """The issue chips the status line shows (not the ``+n`` that counts the rest)."""
    return [chip for chip in preview._chips[:-1] if not chip.isHidden()]


def tags_among(presets):
    return {tag for preset in presets for tag in preset.tags}


def game_with(*players):
    """A game of the 'test' mode whose seats are ``players``; no thread is started."""
    with contextlib.redirect_stdout(io.StringIO()):
        game = game_mod.Game(mode='test', ai_level='random')
    game.players = []
    for uid, player in enumerate(players):
        player.set_game(game, uid, game.env, game.log)
        game.players.append(player)
    return game


def shown_team(tid):
    """What tells the preset ``tid`` from another team (``tests.test_tiers.signature``)."""
    with contextlib.redirect_stdout(io.StringIO()):
        return signature(read_team.read_team_by_id(tid))


_LOADABLE_PRESET = []


@quiet
def first_preset_that_parses():
    """``(id, text)`` of the first preset team the parser takes, or ``(None, None)``.
    A few presets do not parse, so a random one cannot be relied on in a test."""
    if not _LOADABLE_PRESET:
        for tid in list_preset_team_ids():
            try:
                parse_team_sheet(preset_text(tid))
            except Exception:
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


_DIALOG_INIT = TeamSelectionDialog.__init__


def setUpModule():
    """A dialog built without ``settings=`` keeps its last choice where the player's own is kept
    (the registry on Windows).  Every dialog of this module is given a file of its own; one that
    is not fails here instead of writing there."""
    def init(self, *args, **kwargs):
        if 'settings' not in kwargs and len(args) < 3:             # parent, choose_opponent, settings
            raise AssertionError('a setup dialog was built without settings=: it would write the player\'s own settings')
        _DIALOG_INIT(self, *args, **kwargs)
    TeamSelectionDialog.__init__ = init


def tearDownModule():
    TeamSelectionDialog.__init__ = _DIALOG_INIT


class TeamCheckTests(unittest.TestCase):
    """``check_team``: the one place a team text is read and checked for the dialog."""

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

    @quiet
    def test_a_team_that_passes(self):
        check = check_team(SAMPLE_TEXT, 7)
        self.assertEqual((check.status, check.built, check.issues, check.revision), (STATUS_VALID, 6, [], 7))
        self.assertEqual(check.text, SAMPLE_TEXT)
        self.assertEqual([pokemon.name for pokemon, _ in check.sets],
                         ['Landorus-Therian', 'Mawile', 'Greninja', 'Magearna', 'Kartana', 'Tapu Lele'])
        self.assertEqual(len(check.sets), 6)
        self.assertTrue(all(problem is None for _, problem in check.sets))

    def test_no_text_is_no_team(self):
        for text in (None, '', '  \n\n '):
            self.assertEqual(check_team(text).status, STATUS_EMPTY)
        self.assertEqual(check_team('').built, 0)
        self.assertEqual(empty_check().sets, [])

    @quiet
    def test_what_the_rules_do_not_allow_is_placed_with_the_pokemon_it_is_about(self):
        check = check_team(UNALLOWED)
        self.assertEqual(check.status, STATUS_INVALID)
        self.assertEqual([(issue.code, issue.slot) for issue in check.issues], [('ability', 4), ('nature', 5)])
        self.assertEqual(check.issues[0].message, 'Kartana: ability Transposer is not one of the species abilities')
        self.assertEqual(check.issues[0].where, '第 5 只 · 特性')
        self.assertEqual(check.issues[1].where, '第 6 只 · 性格')
        self.assertEqual(check.problems_at(4), [check.issues[0].message])
        self.assertEqual(check.problems_at(0), [])

    @quiet
    def test_a_set_that_does_not_parse_sits_in_its_place_and_the_rest_is_read(self):
        check = check_team(BROKEN_TEXT, revision=3)
        self.assertEqual(check.status, STATUS_INVALID)
        self.assertEqual(check.built, 4)                       # sets 1, 2, 4 and 5
        self.assertEqual([pokemon.name if pokemon else None for pokemon, _ in check.sets],
                         ['Landorus-Therian', 'Mawile', None, 'Magearna', 'Kartana', None])
        self.assertIn('Greninja 没有读到 4 个招式（读到 2 个）', str(check.sets[2][1]))
        self.assertEqual([(issue.code, issue.slot) for issue in check.issues], [('parse', 2), ('count', None)])
        self.assertIn('当前为 5 只', check.issues[1].message)
        self.assertEqual(check.issues[0].where, '第 3 只 · 无法解析')
        self.assertEqual(check.issues[1].where, '整支队伍 · 数量')

    @quiet
    def test_a_check_that_cannot_be_made_says_so_instead_of_raising(self):
        with patch('ui.dialogs.team_preview.parse_team_sets', side_effect=RuntimeError('reader down')):
            check = check_team(TEAM_TEXT)
        self.assertEqual(check.status, 'unchecked')
        self.assertIn('reader down', check.reason)

    @quiet
    def test_the_text_view_tells_how_the_check_went(self):
        self.assertEqual(describe_check(empty_check()), '')
        passed = describe_check(check_team(SAMPLE_TEXT))
        self.assertTrue(passed.startswith('解析成功（6 只），已通过合法性检查:'))
        refused = describe_check(check_team(OVER_BUDGET))
        self.assertTrue(refused.startswith('解析成功（6 只），但有不合规则之处:'))
        self.assertEqual(refused.count('合法性警告: Landorus-Therian: 756 total EVs'), 6)
        self.assertTrue(describe_check(check_team(BROKEN_TEXT)).startswith('队伍无法载入（读到 4 只）:'))

    @quiet
    def test_the_text_view_shows_the_gender_a_set_was_written_with_not_one_drawn_at_random(self):
        """A set that names no gender gets one at random when it is loaded; the text view does
        not pass that draw off as what the set says."""
        written = SAMPLE_TEXT.replace('Greninja @ Life Orb', 'Greninja (F) @ Life Orb')
        check = check_team(written)
        marks = [mark for _, mark in sheet_heads(written)]
        self.assertEqual(marks, [None, None, 'F', None, None, None])
        lines = {line.split('.')[0]: line for line in describe_check(check, marks).splitlines()
                 if re.match(r'^\d+\. ', line)}
        self.assertTrue(lines['3'].startswith('3. Greninja ♀ @ Life Orb'), lines['3'])
        self.assertTrue(lines['2'].startswith('2. Mawile @ Mawilite'), lines['2'])      # Mawile has two genders: none shown
        for _ in range(4):                                                              # without the marks: the engine's draw
            self.assertRegex(describe_team(check.pokemon)[3], r'^2\. Mawile [♂♀] @ Mawilite$')


class SetupDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.settings = QSettings(os.path.join(tmp, 'settings.ini'), QSettings.IniFormat)
        # a screen the dialog fits on: its least size is the least size, whatever this machine has
        patcher = patch.object(team_selection, 'screen_room', lambda: (1920, 1080))
        patcher.start()
        self.addCleanup(patcher.stop)

    def dialog(self, **kwargs):
        """A dialog that keeps its last choice in this test's settings, not on the machine."""
        with contextlib.redirect_stdout(io.StringIO()):
            self.last = TeamSelectionDialog(settings=self.settings, **kwargs)
        self.addCleanup(self.last.done, 0)
        return self.last

    def show(self, dialog):
        dialog.show()
        for _ in range(4):
            self.app.processEvents()
        self.addCleanup(dialog.hide)

    def accept(self, dialog):
        """Press Start.  Returns the setup, or ``None`` when the dialog refused (the dialog
        itself says why; nothing is asked)."""
        with contextlib.redirect_stdout(io.StringIO()):
            dialog._on_ok()
        return dialog.get_setup()

    def preset_of(self, dialog, tid):
        return next(preset for preset in dialog.model.presets if preset.tid == tid)

    @property
    def preview(self):
        """What the dialog made last shows in its text view."""
        return describe_check(self.last.check)

    # ---- the team and its check ------------------------------------------------

    @quiet
    def test_pasted_text_becomes_the_team(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        self.assertEqual(dlg.status_text(), PASSED)
        self.assertIn('@ Choice Scarf', self.preview)
        self.assertIn('Earthquake / U-turn / Stone Edge / Stealth Rock', self.preview)
        self.assertEqual(self.accept(dlg),
                         BattleSetup(team=TeamChoice(mode='text', showdown_text=TEAM_TEXT, tier='ou'),
                                     ai_level='genius'))

    @quiet
    def test_the_cards_show_what_the_engine_loads(self):
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(SAMPLE_TEXT)
        cards = [dlg.preview.card(slot) for slot in range(6)]
        self.assertEqual([card.lbl_name.text() for card in cards],
                         ['Landorus-Therian', 'Mawile', 'Greninja', 'Magearna', 'Kartana', 'Tapu Lele'])
        self.assertEqual([card.lbl_item.text() for card in cards],
                         ['Focus Sash', 'Mawilite', 'Life Orb', 'Fairium Z', 'Choice Scarf', 'Twisted Spoon'])
        self.assertEqual([tags_of(card) for card in cards],
                         [['Ground', 'Flying'], ['Steel', 'Fairy'], ['Water', 'Dark'], ['Steel', 'Fairy'],
                          ['Grass', 'Steel'], ['Psychic', 'Fairy']])
        self.assertEqual([card.state for card in cards], ['ok'] * 6)
        self.assertEqual(dlg.preview.lbl_count.text(), '6 / 6')
        self.assertIn('文本中写作 Mawile-Mega，引擎按 Mawile 载入', cards[1].toolTip())   # the card tells of the form

    @quiet
    def test_the_text_view_is_there_for_whole_lines(self):
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(SAMPLE_TEXT)
        self.assertEqual(dlg.preview.stack.currentIndex(), 0)             # cards by default
        dlg.preview.view_text.click()
        self.assertEqual(dlg.preview.stack.currentIndex(), 1)
        shown = dlg.preview.txt_preview.toPlainText()
        self.assertIn('1. Landorus-Therian', shown)
        self.assertIn('Hidden Power Ice / U-turn', shown)       # the engine drops the bracket

    @quiet
    def test_what_the_rules_do_not_allow_is_shown_and_refused(self):
        """A team the engine can load but the rules do not allow: shown on the cards and marked
        where it is wrong, and no battle starts from it.  (It used to start, with a warning.)"""
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(OVER_BUDGET)
        self.assertEqual(dlg.check.status, STATUS_INVALID)
        self.assertEqual(dlg.status_text(), '队伍不合法 · 6 处问题')
        self.assertEqual([(issue.code, issue.slot) for issue in dlg.check.issues], [('evs', slot) for slot in range(6)])
        self.assertIn('756 total EVs', dlg.check.issues[0].message)
        self.assertEqual(dlg.check.issues[0].where, '第 1 只 · 努力值')
        cards = [dlg.preview.card(slot) for slot in range(6)]
        self.assertEqual([card.state for card in cards], ['error'] * 6)   # the team is still shown, each marked
        self.assertEqual(cards[0].lbl_name.text(), 'Landorus-Therian')
        self.assertIn('756 total EVs', cards[0].lbl_alert.toolTip())
        self.assertEqual(dlg.preview.lbl_count.text(), '6 / 6')
        self.assertFalse(dlg.btn_start.isEnabled())
        self.assertIsNone(self.accept(dlg))
        self.settings.sync()
        self.assertEqual(self.settings.allKeys(), [])                     # and nothing of it was remembered

    @quiet
    def test_a_set_that_cannot_be_read_is_placed_and_said(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(BROKEN_TEXT)
        self.assertEqual(dlg.check.status, STATUS_INVALID)
        self.assertEqual(dlg.status_text(), '队伍不完整 · 读到 4 只，其中 1 只无法解析')
        self.assertEqual(dlg.preview.lbl_count.text(), '4 / 6')
        cards = [dlg.preview.card(slot) for slot in range(6)]
        self.assertEqual([card.state for card in cards], ['ok', 'ok', 'error', 'ok', 'ok', 'empty'])
        self.assertEqual(cards[2].lbl_empty.text(), '第 3 只 · 无法解析')
        self.assertEqual(cards[5].lbl_empty.text(), '第 6 只')
        self.assertIn('读到 2 个', cards[2].toolTip())
        self.assertFalse(dlg.btn_start.isEnabled())
        self.assertIsNone(self.accept(dlg))

    @quiet
    def test_every_issue_is_reachable_from_the_status_line(self):
        dlg = self.dialog(choose_opponent=True)
        self.show(dlg)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(OVER_BUDGET)
        self.app.processEvents()
        shown = chips_of(dlg.preview)
        self.assertTrue(shown)
        more = dlg.preview._chips[-1]
        rest = [] if more.isHidden() else [''] * int(more.text()[1:])
        self.assertEqual([chip.text() for chip in shown] + rest, ['第 %d 只 · 努力值' % (slot + 1) for slot in range(6)])
        for chip in shown:
            self.assertIn('756 total EVs', chip.toolTip())
        self.assertTrue(dlg.preview.lbl_note.isHidden())                 # the note makes way for them

    @quiet
    def test_an_issue_takes_you_to_its_pokemon_and_what_is_wrong_with_it(self):
        dlg = self.dialog(choose_opponent=True)
        self.show(dlg)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(UNALLOWED)
        self.app.processEvents()
        chips = chips_of(dlg.preview)
        self.assertEqual([chip.text() for chip in chips], ['第 5 只 · 特性', '第 6 只 · 性格'])
        chips[0].click()
        self.assertTrue(dlg.detail.pinned)
        self.assertEqual(dlg.detail.slot, 4)
        self.assertEqual(dlg.detail.lbl_name.text(), 'Kartana')
        self.assertEqual(dlg.detail.lbl_issues.text(), dlg.check.issues[0].message)
        self.assertEqual(dlg.preview.card(4).state, 'active')
        chips[1].click()
        self.assertEqual((dlg.detail.slot, dlg.preview.card(5).state), (5, 'active'))

    @quiet
    def test_an_issue_about_an_empty_place_takes_you_there(self):
        dlg = self.dialog(choose_opponent=True)
        self.show(dlg)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(BROKEN_TEXT)
        self.app.processEvents()
        chip = [chip for chip in chips_of(dlg.preview) if chip.text() == '第 3 只 · 无法解析']
        self.assertTrue(chip)
        chip[0].click()
        self.assertFalse(dlg.detail.isVisible())                         # there is no set to show
        self.assertIs(self.app.focusWidget(), dlg.preview.card(2))

    @quiet
    def test_text_that_does_not_parse_is_shown_and_refused(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText('this is not a team')
        self.assertEqual(dlg.status_text(), '队伍不完整 · 读到 0 只，其中 1 只无法解析')
        self.assertEqual(dlg.preview.card(0).lbl_empty.text(), '第 1 只 · 无法解析')
        self.assertFalse(dlg.btn_start.isEnabled())
        self.assertIsNone(self.accept(dlg))

    def test_empty_pasted_text_cannot_start_a_battle(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        self.assertEqual(dlg.preview.txt_preview.toPlainText(), '')
        self.assertEqual(dlg.status_text(), '还没有粘贴队伍文本')
        self.assertEqual(dlg.check.status, STATUS_EMPTY)
        self.assertFalse(dlg.btn_start.isEnabled())
        self.assertIsNone(self.accept(dlg))

    @quiet
    def test_start_follows_the_check(self):
        """Start and the actions that need a team are on exactly while there is one."""
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        self.assertFalse(dlg.btn_start.isEnabled() or dlg.preview.btn_copy.isEnabled()
                         or dlg.preview.btn_export.isEnabled())
        for text, may_start in ((SAMPLE_TEXT, True), (UNALLOWED, False), ('', False), (OVER_BUDGET, False),
                                (TEAM_TEXT, True)):
            dlg.txt_paste.setPlainText(text)
            self.assertEqual(dlg.btn_start.isEnabled(), may_start, (text or 'empty')[:24])
            self.assertEqual(dlg.preview.btn_copy.isEnabled(), bool(text), (text or 'empty')[:24])

    @quiet
    def test_the_team_shown_is_the_one_checked_last(self):
        """Team after team: each one is checked as it is shown, and what is on screen is the
        check made last, never one made for the team before it."""
        dlg = self.dialog(choose_opponent=False)
        self.assertEqual(dlg.check.revision, 1)
        dlg.select_preset(4)
        dlg.select_preset(9)
        dlg.select_preset(13)
        self.assertEqual(dlg.check.revision, 4)
        self.assertEqual(dlg.check.text, preset_text(13))
        self.assertEqual([card.lbl_name.text() for card in (dlg.preview.card(slot) for slot in range(6))],
                         [pokemon.name for pokemon, _ in dlg.check.sets])
        self.assertTrue(dlg.preview.lbl_team.text().startswith('#013 · '))

    @quiet
    def test_the_same_team_is_not_checked_twice(self):
        dlg = self.dialog(choose_opponent=False)
        dlg.select_preset(13)
        checked = dlg.check
        dlg.search.setText('#013')                           # narrowed to it, and wide again
        dlg.search.clear()
        dlg.combo_sort.setCurrentIndex(dlg.combo_sort.findData('recent'))
        dlg.choose('preset')                                 # the page chosen anew
        self.assertIs(dlg.check, checked)                    # the same team: the check made for it stands
        dlg.preview.btn_recheck.click()                      # asked for: made again, for the same team
        self.assertIsNot(dlg.check, checked)
        self.assertEqual((dlg.check.text, dlg.check.revision), (checked.text, checked.revision + 1))
        dlg.select_preset(14)
        self.assertEqual(dlg.check.text, preset_text(14))

    @quiet
    def test_every_preset_is_read_by_its_number_and_passes_the_check(self):
        """Tier by tier, the dialog finds each ``team/NNN_slug.txt`` by its number, and no
        preset trips the check."""
        for tier in TIERS:
            dlg = self.dialog(choose_opponent=False)
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData(tier))
            for tid in list_preset_team_ids(tier):
                dlg.select_preset(tid)
                self.assertEqual((dlg.selected_preset(), dlg.shown_preset()), (tid, tid))
                self.assertEqual((dlg.check.status, dlg.check.built), (STATUS_VALID, 6), tid)
                self.assertTrue(dlg.btn_start.isEnabled(), tid)
            setup = self.accept(dlg)
            self.assertEqual(setup.team, TeamChoice(mode='preset', preset_id=tid, tier=tier))
            self.assertIs(self.accept(dlg), setup)           # pressed again: still the one setup

    # ---- the sources -----------------------------------------------------------

    def test_each_way_to_get_a_team_has_its_own_page(self):
        dlg = self.dialog(choose_opponent=False)
        self.assertEqual([button.text() for button in dlg.sources.buttons()],
                         ['预置队伍', '从文件导入', '粘贴 Showdown 文本', '随机队伍'])
        for mode in TeamSelectionDialog.MODES:
            dlg.choose(mode)
            self.assertEqual(dlg._mode(), mode)
            self.assertEqual(dlg.pages.currentIndex(), dlg._page_index[mode])
            self.assertTrue(dlg.source_buttons[mode].isChecked())
        dlg.choose('file')                                  # and the status follows the page
        self.assertEqual(dlg.status_text(), '还没有选择队伍文件')
        dlg.choose('paste')
        self.assertEqual(dlg.status_text(), '还没有粘贴队伍文本')
        dlg.choose('preset')
        self.assertEqual(dlg.status_text(), PASSED)

    @quiet
    def test_what_each_source_holds_stays_with_it_when_another_is_chosen(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        dlg.select_preset(13)
        dlg.choose('preset')
        self.assertEqual(dlg.check.text, preset_text(13))
        dlg.choose('random')
        random_id = dlg.shown_preset()
        self.assertIn(random_id, list_preset_team_ids('ou'))
        dlg.choose('paste')
        self.assertEqual(dlg.check.text, TEAM_TEXT)         # the draft is where it was left
        dlg.choose('random')
        self.assertEqual(dlg.shown_preset(), random_id)     # and the draw is not drawn again
        dlg.choose('preset')
        self.assertEqual(dlg.selected_preset(), 13)

    @quiet
    def test_a_random_team_is_drawn_once_and_shown_and_stays_a_random_team(self):
        """The random page draws a team of the tier when it is first shown and previews it, but
        the choice stays a random team of the tier: on the wire it is ``RANDOM|tier``, as before.
        (Sent by its number it would name the tier of an online game, and two players who drew in
        different tiers would play Ubers against OU.)  The team drawn travels with the choice
        for a game on this machine (``test_what_a_random_choice_comes_to_on_this_machine_and_on_the_wire``)."""
        uu, ubers = list_preset_team_ids('uu'), list_preset_team_ids('ubers')
        dlg = self.dialog(choose_opponent=True)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
        with patch.object(team_selection.random, 'choice', lambda ids: ids[-1]):
            dlg.choose('random')
            self.assertEqual(dlg.shown_preset(), uu[-1])
            self.assertIn(TIER_LABELS['uu'], dlg.lbl_random.text())
            self.assertEqual(dlg.status_text(), PASSED)
            dlg.btn_reroll.click()
            self.assertEqual(dlg.shown_preset(), uu[-1])    # the draw of the page, by the tier
        with patch.object(team_selection.random, 'choice', lambda ids: ids[0]):
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))   # another tier: drawn in it
            self.assertEqual(dlg.shown_preset(), ubers[0])
            team = self.accept(dlg).team
        self.assertEqual(team, TeamChoice(mode='random', preset_id=ubers[0], tier='ubers'))
        self.assertEqual(team.to_wire(), 'RANDOM|ubers')                     # what a client from before sent

    @quiet
    def test_what_a_random_choice_comes_to_on_this_machine_and_on_the_wire(self):
        """The string carries the tier only: the player a server builds from it has no team drawn
        and takes a random team of the tier, as before.  The player of a game on this machine
        keeps the team the dialog drew and asks for the same (it does not name the tier of the
        game); the game being of that tier, the team played is the one shown, not a new draw."""
        drawn = TeamChoice(mode='random', preset_id=500, tier='uu')
        served, human = myPlayer(), myPlayer()
        apply_team_wire_to_my_player(served, drawn.to_wire())
        human.apply_team_choice(drawn)
        self.assertEqual((served._team_load_mode, served._team_preset_id, served._team_drawn_id, served.team_tiers()),
                         ('random', None, None, (None, 'uu')))
        self.assertEqual((human._team_load_mode, human._team_preset_id, human.team_tiers()), ('random', None, (None, 'uu')))
        self.assertEqual(human._team_drawn_id, 500)
        game = game_with(served, human)
        with pin_random_tier(other_than='uu'), patch.object(random, 'choice', lambda seq: seq[0]):
            game.give_tier()
            self.assertEqual((game.match_tier, human.team_tier), ('uu', 'uu'))
            served.set_team()
            human.set_team()
        self.assertEqual(signature(served.pkms), shown_team(list_preset_team_ids('uu')[0]))   # drawn, the first of the tier
        self.assertEqual(signature(human.pkms), shown_team(500))                              # shown, so played

    @quiet
    def test_the_random_team_shown_is_played_only_in_a_game_of_its_tier(self):
        """A game is of one tier, whoever names it.  The computer given a fixed team of another
        tier (``ai.players.test_team``) names the tier of the game, and the human's random team
        is drawn from it, as before the dialog drew one: the team the page showed is not played.
        Two humans who drew in different tiers are of the same case."""
        with patch.object(player_mod, 'test_team', 7):                      # an OU team
            computer = AlphaPlayer()
            human = myPlayer()
            human.apply_team_choice(TeamChoice(mode='random', preset_id=392, tier='uu'))    # drawn in the tier chosen
            game = game_with(computer, human)
            with pin_random_tier(other_than='ou'):
                game.give_tier()
            self.assertEqual((game.match_tier, human.team_tiers()), ('ou', (None, 'uu')))
            with patch.object(random, 'choice', lambda seq: seq[0]):
                human.set_team()
            self.assertEqual(tiers_of(human.pkms), ['ou'])
        self.assertNotEqual(signature(human.pkms), shown_team(392))
        first, second = myPlayer(), myPlayer()
        first.apply_team_choice(TeamChoice(mode='random', preset_id=392, tier='uu'))
        second.apply_team_choice(TeamChoice(mode='random', preset_id=3, tier='ou'))
        game = game_with(first, second)
        with pin_random_tier(other_than='uu'):
            game.give_tier()
            self.assertEqual(game.match_tier, 'uu')                         # the first seat's tier, as on the wire
            second.set_team()
        self.assertEqual(tiers_of(second.pkms), ['uu'])
        self.assertNotEqual(signature(second.pkms), shown_team(3))

    @quiet
    def test_two_seats_that_each_drew_a_random_team_still_play_teams_of_one_tier(self):
        """Through the dialog's own choices: what the server does with the two strings is as it was
        before the dialog drew the teams (the game is of the first seat's tier, the other seat's
        random team follows it)."""
        ou = self.dialog(choose_opponent=False)
        ou.choose('random')
        first = self.accept(ou).team
        uu = self.dialog(choose_opponent=False)
        uu.combo_tier.setCurrentIndex(uu.combo_tier.findData('uu'))
        uu.choose('random')
        second = self.accept(uu).team
        self.assertEqual((first.tier, second.tier, preset_tier(second.preset_id)), ('ou', 'uu', 'uu'))
        with pin_random_tier(other_than='uu'):
            game = game_mod.Game(1, 'online')
            for team in (second, first):                     # the UU seat came first
                apply_team_wire_to_my_player(game.get_player(game.add_player()), team.to_wire())
            game.give_tier()
        for player in game.players:
            player.set_team()
        self.assertEqual(game.match_tier, 'uu')
        self.assertEqual([tiers_of(player.pkms) for player in game.players], [['uu'], ['uu']])

    @quiet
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
        self.assertEqual(first.status_text(), PASSED)
        self.assertEqual(self.accept(first).team, TeamChoice(mode='text', showdown_text=TEAM_TEXT, tier='ou'))

        second = self.dialog(choose_opponent=False)
        self.assertEqual(second._mode(), 'file')
        self.assertEqual(second._file_path, path)
        self.assertEqual(second.status_text(), PASSED)

    @quiet
    def test_a_file_dropped_on_the_page_is_read_too(self):
        path = os.path.join(tempfile.mkdtemp(), 'team.txt')
        self.addCleanup(shutil.rmtree, os.path.dirname(path), True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(SAMPLE_TEXT)
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('file')
        dlg.drop_zone.fileDropped.emit(path)
        self.assertEqual((dlg.lbl_file.text(), dlg.status_text()), (path, PASSED))

    def test_a_file_that_cannot_be_read_says_so(self):
        path = os.path.join(tempfile.mkdtemp(), 'team.txt')
        self.addCleanup(shutil.rmtree, os.path.dirname(path), True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(TEAM_TEXT)
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('file')
        dlg.load_file(path)
        self.assertEqual(dlg.status_text(), PASSED)
        os.remove(path)
        dlg.load_file(path)                                 # chosen again after it went missing
        self.assertEqual(dlg.status_text(), '读取失败')
        self.assertEqual([(issue.code, issue.slot) for issue in dlg.check.issues], [('read', None)])
        self.assertEqual(dlg.check.status, STATUS_INVALID)
        self.assertFalse(dlg.btn_start.isEnabled())
        self.assertIsNone(self.accept(dlg))

    @quiet
    def test_the_clipboard_button_pastes(self):
        QApplication.clipboard().setText(TEAM_TEXT)
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('paste')
        dlg.btn_paste.click()
        self.assertEqual(dlg.txt_paste.toPlainText(), TEAM_TEXT)
        self.assertEqual(dlg.status_text(), PASSED)
        dlg.btn_clear_paste.click()
        self.assertEqual(dlg.status_text(), '还没有粘贴队伍文本')
        QApplication.clipboard().setText('   ')
        dlg.btn_paste.click()                               # nothing on the clipboard: the draft is left alone
        self.assertEqual(dlg.txt_paste.toPlainText(), '')

    # ---- the actions on the team -----------------------------------------------

    @quiet
    def test_copy_puts_the_text_of_the_team_shown_on_the_clipboard(self):
        dlg = self.dialog(choose_opponent=False)
        dlg.select_preset(13)
        dlg.preview.btn_copy.click()
        self.assertEqual(QApplication.clipboard().text(), preset_text(13))
        self.assertEqual(dlg.preview.lbl_message.text(), '已复制队伍的 Showdown 文本')
        dlg.choose('paste')
        dlg.preview.btn_copy.click()                        # off: nothing is put on the clipboard
        self.assertEqual(QApplication.clipboard().text(), preset_text(13))

    @quiet
    def test_export_writes_the_text_of_the_team_shown(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, 'export.txt')
        dlg = self.dialog(choose_opponent=False)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(SAMPLE_TEXT)
        with patch.object(team_selection.QFileDialog, 'getSaveFileName',
                          staticmethod(lambda *args, **kwargs: (path, ''))):
            dlg.preview.btn_export.click()
        with open(path, 'r', encoding='utf-8') as f:
            self.assertEqual(f.read(), SAMPLE_TEXT)
        self.assertIn('已导出到', dlg.preview.lbl_message.text())
        nowhere = os.path.join(folder, 'no', 'such', 'folder', 'team.txt')
        with patch.object(team_selection.QFileDialog, 'getSaveFileName',
                          staticmethod(lambda *args, **kwargs: (nowhere, ''))):
            dlg.preview.btn_export.click()                  # cannot be written: said, and nothing is lost
        self.assertTrue(dlg.preview.lbl_message.text().startswith('导出失败'))
        self.assertEqual(dlg.txt_paste.toPlainText(), SAMPLE_TEXT)

    # ---- the browser -----------------------------------------------------------

    @quiet
    def test_the_tier_decides_which_presets_are_listed(self):
        """The tier is chosen first: the presets on offer are those of that tier, and the random
        page says its teams come from it."""
        dlg = self.dialog(choose_opponent=True)
        self.assertEqual([dlg.combo_tier.itemData(i) for i in range(dlg.combo_tier.count())], list(TIERS))
        for tier in TIERS:
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData(tier))
            listed = dlg.presets_shown()
            self.assertEqual(listed, list_preset_team_ids(tier), tier)
            self.assertEqual([preset.tid for preset in dlg.model.presets], listed, tier)
            self.assertTrue(all(preset.tier == tier for preset in dlg.model.presets), tier)
            self.assertIn(TIER_LABELS[tier], dlg.lbl_random.text())
            self.assertEqual(dlg.lbl_count.text(), '%d 套' % len(listed))
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
        self.assertEqual(len(dlg.presets_shown()), 110)                 # the UU collection, 392-501
        self.assertEqual(dlg.status_text(), PASSED)

    @quiet
    def test_search_and_tags_narrow_the_rows_and_the_team_follows(self):
        dlg = self.dialog(choose_opponent=False)

        def found(tokens, tag=None):
            return [preset.tid for preset in dlg.model.presets if matches(preset, tokens, tag)]

        self.assertIn(3, dlg.presets_shown())                          # the design's sample team is preset 3
        self.assertIn('Mawile', self.preset_of(dlg, 3).species)
        dlg.search.setText('Mawile')
        self.assertEqual(dlg.presets_shown(), found(['mawile']))
        self.assertIn(3, dlg.presets_shown())
        self.assertEqual(dlg.selected_preset(), dlg.presets_shown()[0])   # the first of them is the team shown
        self.assertEqual(dlg.status_text(), PASSED)
        self.assertEqual(dlg.lbl_count.text(), '%d / %d 套' % (len(dlg.presets_shown()), len(dlg.model.presets)))
        dlg.search.setText('mawile greninja')                          # every word has to be found
        self.assertEqual(dlg.presets_shown(), found(['mawile', 'greninja']))
        self.assertIn(3, dlg.presets_shown())
        dlg.search.setText('#003')                                     # a number is a preset's own
        self.assertEqual(dlg.presets_shown(), [3])
        dlg.search.setText('16')
        self.assertEqual(dlg.presets_shown(), [16])

        dlg.set_tag_filter('Trick Room')
        self.assertEqual(dlg.presets_shown(), found(['16'], 'Trick Room'))
        dlg.search.clear()
        self.assertEqual(dlg.presets_shown(), found([], 'Trick Room'))
        self.assertTrue(dlg.tag_chips['Trick Room'].isChecked())
        self.assertIn(3, dlg.presets_shown())                          # inferred from what the team holds
        self.assertNotIn('Trick Room', self.preset_of(dlg, 3).named)
        self.assertIn('Trick Room', self.preset_of(dlg, 3).tooltip())  # and said to be, where it is named

        dlg.search.setText('zzzzqqqq')                                # nothing matches
        self.assertEqual(dlg.presets_shown(), [])
        self.assertEqual((dlg.status_text(), dlg.btn_start.isEnabled()), ('没有匹配的队伍', False))
        self.assertEqual(dlg.check.status, STATUS_EMPTY)
        self.assertEqual(dlg.list_stack.currentIndex(), 1)
        dlg.btn_clear_filter.click()
        self.assertEqual(dlg.presets_shown(), list_preset_team_ids('ou'))
        self.assertIsNone(dlg.chips.checkedButton().property('tag'))                # every tag again
        self.assertEqual((dlg.status_text(), dlg.btn_start.isEnabled()), (PASSED, True))

    @quiet
    def test_only_the_tags_a_tier_has_are_offered(self):
        dlg = self.dialog(choose_opponent=False)
        for tier in TIERS:
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData(tier))
            offered = {tag for tag, chip in dlg.tag_chips.items() if not chip.isHidden()}
            self.assertEqual(offered, tags_among(dlg.model.presets), tier)
            self.assertTrue(offered <= set(TAGS))

        # a tag filter that cannot match anything in the tier turned to is dropped, not kept as an empty list
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ou'))
        ou_tags = tags_among(dlg.model.presets)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        gone = [tag for tag in TAGS if tag in ou_tags and tag not in tags_among(dlg.model.presets)]
        self.assertTrue(gone)                              # OU has teams the Ubers collection has no kind of
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ou'))
        dlg.set_tag_filter(gone[0])
        self.assertTrue(dlg.presets_shown())
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        self.assertIsNone(dlg.chips.checkedButton().property('tag'))     # every tag is on offer again
        self.assertEqual(dlg.presets_shown(), list_preset_team_ids('ubers'))
        self.assertEqual(dlg.status_text(), PASSED)

    @quiet
    def test_filtering_and_sorting_never_change_which_team_is_chosen(self):
        dlg = self.dialog(choose_opponent=False)
        dlg.select_preset(13)
        dlg.toggle_favourite(20)
        dlg.toggle_favourite(40)
        for order, first in (('favourites', 20), ('recent', 1), ('default', 1)):
            dlg.combo_sort.setCurrentIndex(dlg.combo_sort.findData(order))
            self.assertEqual(dlg.selected_preset(), 13, order)        # the row moved, the team is the same
            self.assertEqual(dlg.check.text, preset_text(13))
            self.assertEqual(dlg.presets_shown()[0], first, order)
            self.assertEqual(sorted(dlg.presets_shown()), list_preset_team_ids('ou'), order)
        self.assertEqual(self.accept(dlg).team, TeamChoice(mode='preset', preset_id=13, tier='ou'))

    @quiet
    def test_a_favourite_is_marked_at_once_and_comes_back(self):
        dlg = self.dialog(choose_opponent=False)
        self.assertEqual(dlg.favourite_ids(), [])
        dlg.toggle_favourite(7)
        self.assertEqual(dlg.favourite_ids(), [7])
        row = dlg.presets_shown().index(7)
        self.assertTrue(dlg.filter.index(row, 0).data(FAVOURITE_ROLE))
        dlg.toggle_favourite(9)
        dlg.toggle_favourite(7)                             # again: unmarked
        self.assertEqual(dlg.favourite_ids(), [9])
        self.assertEqual(team_selection._read_ids(self.settings, 'browser/favourites'), [9])

        second = self.dialog(choose_opponent=False)
        self.assertEqual(second.favourite_ids(), [9])
        second.combo_sort.setCurrentIndex(second.combo_sort.findData('favourites'))
        self.assertEqual(second.presets_shown()[0], 9)
        self.assertEqual(second.shown_preset(), 1)            # the row the browser has current is another
        second.toggle_favourite(9)
        self.assertEqual(second.favourite_ids(), [])

    @quiet
    def test_the_presets_used_lately_come_first_when_asked(self):
        first = self.dialog(choose_opponent=False)
        first.select_preset(7)
        self.accept(first)
        first = self.dialog(choose_opponent=False)
        first.select_preset(9)
        self.accept(first)
        first.choose('random')
        self.accept(first)                                  # a random draw is not a preset the player picked
        first.choose('paste')
        first.txt_paste.setPlainText(TEAM_TEXT)
        self.accept(first)
        self.assertEqual(first.recent_ids(), [9, 7])

        second = self.dialog(choose_opponent=False)
        self.assertEqual(second.recent_ids(), [9, 7])
        second.combo_sort.setCurrentIndex(second.combo_sort.findData('recent'))
        self.assertEqual(second.presets_shown()[:2], [9, 7])
        self.assertEqual(sorted(second.presets_shown()), list_preset_team_ids('ou'))
        second.select_preset(7)                             # used again: it comes first now
        self.accept(second)
        self.assertEqual(second.recent_ids(), [7, 9])
        third = self.dialog(choose_opponent=False)
        self.assertEqual(third.recent_ids(), [7, 9])

    @quiet
    def test_a_preset_whose_file_name_gives_no_name_is_still_listed(self):
        dlg = self.dialog(choose_opponent=False)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        unnamed = [preset for preset in dlg.model.presets if preset.name is None]
        self.assertTrue(unnamed)
        self.assertEqual(unnamed[0].label, 'Team #%d' % unnamed[0].tid)
        self.assertEqual(dlg.model.presets[0].label, 'Team #153')

    def test_return_in_the_search_field_starts_nothing(self):
        dlg = self.dialog(choose_opponent=True)
        self.show(dlg)
        dlg.search.setFocus()
        QTest.keyClick(dlg.search, Qt.Key_Return)
        self.assertIsNone(dlg.get_setup())
        self.assertEqual(dlg.result(), 0)
        self.assertIs(self.app.focusWidget(), dlg.browser)
        dlg.search.setText('mawile')
        QTest.keyClick(dlg.search, Qt.Key_Escape)           # Escape empties the field; the dialog stays
        self.assertEqual(dlg.search.text(), '')
        self.assertTrue(dlg.isVisible())

    @quiet
    def test_enter_in_the_editor_starts_nothing_either(self):
        dlg = self.dialog(choose_opponent=True)
        self.show(dlg)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        dlg.txt_paste.setFocus()
        QTest.keyClick(dlg.txt_paste, Qt.Key_Return)
        QTest.keyClick(dlg.txt_paste, Qt.Key_Enter)
        self.assertIsNone(dlg.get_setup())
        self.assertEqual(dlg.result(), 0)

    @quiet
    def test_a_battle_is_started_once(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        dlg.btn_start.click()
        setup = dlg.get_setup()
        self.assertIsNotNone(setup)
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.assertFalse(dlg.btn_start.isEnabled())
        dlg._on_ok()
        dlg.btn_start.click()
        self.assertIs(dlg.get_setup(), setup)
        self.assertEqual(dlg.result(), QDialog.Accepted)

    # ---- the opponent and the rules --------------------------------------------

    @quiet
    def test_the_opponent_level_is_chosen_only_when_asked(self):
        offered = self.dialog(choose_opponent=True)
        self.assertEqual(offered.windowTitle(), '对战设置')
        combo = offered.combo_opponent
        self.assertEqual([combo.itemData(i) for i in range(combo.count())], list(game_mod.AI_LEVELS))
        self.assertEqual(combo.currentData(), 'genius')
        self.assertIn('预读', offered.lbl_ai_note.text())
        combo.setCurrentIndex(combo.findData('alpha'))
        self.assertIn('经验规则', offered.lbl_ai_note.text())
        self.assertIn('Alpha', offered.lbl_rule_ai.text())
        offered.choose('random')
        setup = self.accept(offered)
        self.assertEqual(setup.ai_level, 'alpha')
        self.assertEqual((setup.team.mode, setup.team.tier), ('random', 'ou'))
        self.assertIn(setup.team.preset_id, list_preset_team_ids('ou'))       # the team the page showed

        plain = self.dialog(choose_opponent=False)          # online: the opponent is a person
        self.assertEqual(plain.windowTitle(), '选择队伍')
        self.assertIsNone(plain.combo_opponent)
        self.assertEqual([label.text() for label in plain.findChildren(QLabel) if label.text() == 'AI 对手'], [])
        plain.choose('random')
        self.assertIsNone(self.accept(plain).ai_level)

    @quiet
    def test_the_rules_the_engine_offers_one_way_are_stated_not_chosen(self):
        dlg = self.dialog(choose_opponent=True)
        texts = [label.text() for label in dlg.findChildren(QLabel)]
        for stated in ('Gen 7 · USUM', '单打 6v6 · Lv.100'):
            self.assertIn(stated, texts)
        for not_offered in ('Gen 8', '双打', 'Lv.50'):
            self.assertNotIn(not_offered, texts)
        self.assertEqual([dlg.combo_tier.itemText(i) for i in range(dlg.combo_tier.count())],
                         [TIER_LABELS[tier] for tier in TIERS])

    # ---- what is remembered ----------------------------------------------------

    @quiet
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
        self.assertEqual(second.status_text(), PASSED)      # and it is checked and shown at once

    @quiet
    def test_a_preset_choice_is_remembered(self):
        first = self.dialog(choose_opponent=True)
        self.assertEqual(first._mode(), 'preset')          # the default when there are presets
        first.select_preset(5)
        self.accept(first)

        second = self.dialog(choose_opponent=True)
        self.assertEqual(second._mode(), 'preset')
        self.assertEqual(second.selected_preset(), 5)
        self.assertEqual(self.accept(second).team, TeamChoice(mode='preset', preset_id=5, tier='ou'))

    @quiet
    def test_every_way_to_get_a_team_carries_the_tier_chosen(self):
        for mode, expected in (('random', ('random', 'uu')), ('paste', ('text', 'uu'))):
            dlg = self.dialog(choose_opponent=True)
            dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
            dlg.choose(mode)
            if mode == 'paste':
                dlg.txt_paste.setPlainText(TEAM_TEXT)
            team = self.accept(dlg).team
            self.assertEqual((team.mode, team.tier), expected, mode)
            if mode == 'random':
                self.assertIn(team.preset_id, list_preset_team_ids('uu'))
        dlg = self.dialog(choose_opponent=True)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        dlg.choose('preset')
        self.assertEqual(self.accept(dlg).team,
                         TeamChoice(mode='preset', preset_id=list_preset_team_ids('ubers')[0], tier='ubers'))

    @quiet
    def test_the_tier_is_remembered(self):
        first = self.dialog(choose_opponent=True)
        first.combo_tier.setCurrentIndex(first.combo_tier.findData('ubers'))
        first.select_preset(161)
        self.assertEqual(self.accept(first).team, TeamChoice(mode='preset', preset_id=161, tier='ubers'))

        second = self.dialog(choose_opponent=True)
        self.assertEqual(second.combo_tier.currentData(), 'ubers')
        self.assertEqual(second.selected_preset(), 161)
        self.assertTrue(all(preset_tier(tid) == 'ubers' for tid in second.presets_shown()))

        third = self.dialog(choose_opponent=True)             # a random team: the tier and the page are remembered
        third.combo_tier.setCurrentIndex(third.combo_tier.findData('ubers'))
        third.choose('random')
        team = self.accept(third).team
        self.assertEqual((team.mode, team.tier), ('random', 'ubers'))
        fourth = self.dialog(choose_opponent=True)
        self.assertEqual((fourth._mode(), fourth.combo_tier.currentData()), ('random', 'ubers'))

    @quiet
    def test_the_tier_chosen_again_leaves_a_text_team_as_it_is(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        self.assertEqual(dlg.check.text, TEAM_TEXT)
        self.assertEqual(self.accept(dlg).team.tier, 'ubers')

    @quiet
    def test_another_tier_says_when_it_cost_the_team_chosen(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.select_preset(13)
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))
        self.assertNotEqual(dlg.selected_preset(), 13)
        message = dlg.preview.lbl_message.text()
        self.assertTrue(message.startswith('分级改成了 Ubers：原先选的 #013 不在其中，已换选 #'), message)
        self.assertIn('#%03d' % dlg.selected_preset(), message)
        self.assertEqual(dlg.status_text(), PASSED)

    def test_settings_from_before_there_were_tiers_take_the_tier_of_the_last_preset(self):
        self.settings.setValue('team/preset', '500')                    # a UU team, and no tier remembered
        self.settings.setValue('team/mode', 'preset')
        self.settings.sync()
        dlg = self.dialog(choose_opponent=True)
        self.assertEqual(dlg.combo_tier.currentData(), 'uu')
        self.assertEqual(dlg.selected_preset(), 500)

    @quiet
    def test_a_tier_that_is_already_decided_is_kept(self):
        """Local two-player: the second player sets up in the tier the first chose."""
        dlg = self.dialog(choose_opponent=False, tier='uu')
        self.assertEqual(dlg.combo_tier.currentData(), 'uu')
        self.assertFalse(dlg.combo_tier.isEnabled())
        self.assertEqual(dlg.presets_shown(), list_preset_team_ids('uu'))
        self.assertIn('已经定下', dlg.lbl_tier_note.text())
        dlg.choose('random')
        team = self.accept(dlg).team
        self.assertEqual((team.mode, team.tier), ('random', 'uu'))
        self.assertIn(team.preset_id, list_preset_team_ids('uu'))             # drawn in the tier decided

    @quiet
    def test_nothing_is_remembered_before_a_choice_is_accepted(self):
        dlg = self.dialog(choose_opponent=True)
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(TEAM_TEXT)
        dlg.reject()
        self.settings.sync()
        self.assertEqual(self.settings.allKeys(), [])

    def test_what_the_web_client_imports_is_still_there(self):
        """``app.web_server`` takes these from here; the web client's dialog mirrors this one."""
        # the tables name the archive's levels always; the list offers them only when the
        # archived networks are checked out
        self.assertEqual(set(AI_LEVEL_LABELS), set(game_mod.AI_LEVELS) | {'net', 'search', 'qsearch'})
        self.assertEqual(TeamChoice(mode='random', tier='uu').to_wire(), 'RANDOM|uu')
        self.assertEqual(TeamChoice(mode='random', preset_id=500, tier='uu').to_wire(), 'RANDOM|uu')


class DialogLayoutTests(unittest.TestCase):
    """The dialog as it is laid out offscreen: its size, and that at the design's size and
    at the least one nothing is cut, whatever the source and whatever the check found."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.settings = QSettings(os.path.join(tmp, 'settings.ini'), QSettings.IniFormat)
        patcher = patch.object(team_selection, 'screen_room', lambda: (1920, 1080))
        patcher.start()
        self.addCleanup(patcher.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            self.dlg = TeamSelectionDialog(choose_opponent=True, settings=self.settings)
        self.dlg.show()
        self.addCleanup(self.dlg.close)

    def settle(self):
        for _ in range(6):
            self.app.processEvents()

    def place(self, width, height):
        self.dlg.resize(width, height)
        self.settle()

    def assertInDialog(self, widget):
        name = widget.objectName() or type(widget).__name__
        top_left = widget.mapTo(self.dlg, QPoint(0, 0))
        bottom_right = widget.mapTo(self.dlg, QPoint(widget.width() - 1, widget.height() - 1))
        self.assertTrue(self.dlg.rect().contains(top_left) and self.dlg.rect().contains(bottom_right),
                        '%s at %s..%s' % (name, top_left, bottom_right))

    def row_height(self):
        option = QStyleOptionViewItem()
        option.initFrom(self.dlg.browser)
        return self.dlg.browser.itemDelegate().sizeHint(option, self.dlg.filter.index(0, 0)).height()

    def test_it_opens_at_the_size_of_the_design(self):
        self.settle()
        self.assertEqual((self.dlg.width(), self.dlg.height()), (1080, 760))
        self.assertEqual((self.dlg.minimumWidth(), self.dlg.minimumHeight()), (900, 640))

    def test_nothing_is_cut_at_the_size_of_the_design(self):
        self.place(1080, 760)
        for mode in TeamSelectionDialog.SOURCE_ORDER:
            self.dlg.choose(mode)
            self.settle()
            self.assertFits(mode)
        self.dlg.choose('preset')
        self.settle()
        self.assertGreaterEqual(self.dlg.browser.height(), 3 * self.row_height())     # a list to browse

    def test_nothing_is_cut_at_the_least_size(self):
        self.place(900, 640)
        for mode in TeamSelectionDialog.SOURCE_ORDER:
            self.dlg.choose(mode)
            self.settle()
            self.assertFits(mode)
        self.dlg.choose('preset')
        self.settle()
        self.assertGreaterEqual(self.dlg.browser.height(), self.row_height())          # at least one whole row

    @quiet
    def test_nothing_is_cut_with_a_team_that_does_not_pass(self):
        self.place(900, 640)
        self.dlg.choose('paste')
        self.dlg.txt_paste.setPlainText(OVER_BUDGET)
        self.settle()
        self.assertFits('paste')
        self.assertTrue(chips_of(self.dlg.preview))
        self.assertEqual(self.dlg.preview.lbl_count.text(), '6 / 6')
        self.assertFalse(self.dlg.btn_start.isEnabled())

    def assertFits(self, mode):
        dlg = self.dlg
        self.assertEqual((dlg.scroll.verticalScrollBar().maximum(), dlg.scroll.horizontalScrollBar().maximum()),
                         (0, 0), mode)                                # nothing to scroll
        widgets = [dlg.btn_start, dlg.btn_cancel, dlg.preview.btn_copy, dlg.preview.btn_export,
                   dlg.preview.btn_recheck, dlg.preview.btn_favourite, dlg.preview.lbl_status, dlg.preview.lbl_count,
                   dlg.combo_tier, dlg.combo_opponent, dlg.lbl_ai_note, dlg.source_buttons[mode], dlg.lbl_rule_tier,
                   dlg.lbl_rule_ai]
        widgets += {'preset': [dlg.search, dlg.combo_sort, dlg.chip_strip, dlg.lbl_count, dlg.browser],
                    'file': [dlg.drop_zone, dlg.lbl_file],
                    'paste': [dlg.txt_paste, dlg.btn_paste, dlg.btn_clear_paste],
                    'random': [dlg.lbl_random, dlg.btn_reroll]}[mode]
        for widget in widgets:
            self.assertInDialog(widget)
            self.assertFalse(widget.isHidden(), widget.objectName() or type(widget).__name__)
            if widget is not dlg.chip_strip:                 # one row of chips by design, whatever a scroll area asks
                self.assertGreaterEqual(widget.height(), widget.minimumSizeHint().height(),
                                        widget.objectName() or type(widget).__name__)
        for chip in dlg.tag_chips.values():                  # the chips are whole; those past the strip's end scroll into view
            if not chip.isHidden():
                self.assertEqual(chip.height(), chip.sizeHint().height())
                self.assertLessEqual(chip.height(), dlg.chip_strip.height())
        for slot in range(6):
            self.assertInDialog(dlg.preview.card(slot))
        card = dlg.preview.card(0)
        self.assertGreaterEqual(card.width(), card.minimumSizeHint().width())
        self.assertGreaterEqual(card.height(), card.minimumSizeHint().height())

    def test_it_never_opens_larger_than_the_screen(self):
        for room, expected in (((1920, 1080), (1080, 760)), ((1024, 700), (1000, 652)), ((800, 600), (776, 552))):
            with patch.object(team_selection, 'screen_room', lambda room=room: room):
                with contextlib.redirect_stdout(io.StringIO()):
                    dlg = TeamSelectionDialog(choose_opponent=True, settings=self.settings)
            self.addCleanup(dlg.deleteLater)
            self.addCleanup(dlg.close)
            self.assertEqual((dlg.width(), dlg.height()), expected, room)
            dlg.show()
            for _ in range(6):
                self.app.processEvents()
            self.assertEqual(dlg.scroll.verticalScrollBar().maximum() > 0, room == (800, 600))

    @quiet
    def test_hover_shows_the_set_of_a_card_and_a_click_keeps_it_there(self):
        dlg = self.dlg
        dlg.choose('preset')
        self.settle()
        self.assertFalse(dlg.detail.isVisible())
        with patch.object(TeamSelectionDialog, 'HOVER_DELAY', 0):
            dlg.preview.cardHovered.emit(1, True)
            self.settle()
        self.assertTrue(dlg.detail.isVisible())
        self.assertEqual((dlg.detail.pinned, dlg.detail.slot), (False, 1))
        pokemon = dlg.check.sets[1][0]
        self.assertEqual(dlg.detail.lbl_name.text(), pokemon.name)
        self.assertEqual(dlg.detail.fields['item'][1].text(), pokemon.item)
        self.assertEqual(dlg.detail.fields['ability'][1].text(), pokemon.ability)
        self.assertIn(pokemon.nature, dlg.detail.fields['nature'][1].text())
        self.assertEqual([name.text() for _, name, _ in dlg.detail.move_rows], list(pokemon.moves))
        self.assertIn('合计 %d / 510' % sum(v or 0 for v in (pokemon.evs or {}).values()), dlg.detail.lbl_ev_total.text())
        with patch.object(TeamSelectionDialog, 'LEAVE_DELAY', 0):
            dlg.preview.cardHovered.emit(1, False)
            self.settle()
        self.assertFalse(dlg.detail.isVisible())
        QTest.mouseClick(dlg.preview.card(1), Qt.LeftButton)
        self.assertEqual((dlg.detail.isVisible(), dlg.detail.pinned, dlg.detail.slot), (True, True, 1))
        self.assertEqual(dlg.preview.card(1).state, 'active')
        QTest.mouseClick(dlg.preview.card(1), Qt.LeftButton)          # the same card again: it goes
        self.assertFalse(dlg.detail.isVisible())
        QTest.mouseClick(dlg.preview.card(2), Qt.LeftButton)
        self.assertTrue(dlg.detail.pinned)
        QTest.keyClick(dlg, Qt.Key_Escape)                             # Escape closes the set first
        self.assertFalse(dlg.detail.isVisible())
        self.assertTrue(dlg.isVisible())

    @quiet
    def test_the_set_shown_stays_inside_the_dialog_and_off_its_own_card(self):
        for width, height in ((1080, 760), (900, 640)):
            self.place(width, height)
            for slot in range(6):
                self.assertTrue(self.dlg._show_detail(slot, pinned=True), (width, slot))
                self.settle()
                card = self.dlg.preview.card(slot)
                card_rect = QRect(card.mapTo(self.dlg, QPoint(0, 0)), card.size())
                self.assertFalse(self.dlg.detail.geometry().intersects(card_rect), (width, slot))
                self.assertInDialog(self.dlg.detail)
                self.dlg._hide_detail()

    @quiet
    def test_a_press_elsewhere_lets_a_pinned_set_go(self):
        dlg = self.dlg
        dlg.choose('paste')
        dlg.txt_paste.setPlainText(SAMPLE_TEXT)
        QTest.mouseClick(dlg.preview.card(0), Qt.LeftButton)
        self.assertTrue(dlg.detail.pinned)
        QTest.mouseClick(dlg.preview.card(3), Qt.LeftButton)           # another card: that one's set
        self.assertEqual(dlg.detail.slot, 3)
        QTest.mouseClick(dlg.source_buttons['file'], Qt.LeftButton)    # anything else: it goes
        self.assertFalse(dlg.detail.isVisible())
        self.assertEqual(dlg._mode(), 'file')


class EmbeddedDialogTests(unittest.TestCase):
    """The dialog as a page of the lobby (``ui/lobby.py``; docs/LOBBY.md, section 2).
    It has no window of its own there: Start hands the set-up out instead of accepting, Enter
    and Escape never hide the page, whether the opponent is on offer follows the lobby's mode,
    and it says what changed.  The lobby around it is in ``tests/test_ui_lobby.py``."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.settings = QSettings(os.path.join(tmp, 'settings.ini'), QSettings.IniFormat)
        # a screen too small for the dialog: a page has the room of the lobby, not of the screen
        patcher = patch.object(team_selection, 'screen_room', lambda: (800, 600))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.changes = []
        with contextlib.redirect_stdout(io.StringIO()):
            self.dlg = TeamSelectionDialog(embedded=True, settings=self.settings)
        self.addCleanup(self.dlg.done, 0)
        self.dlg.changed.connect(lambda: self.changes.append(1))
        self.dlg.show()
        for _ in range(4):
            self.app.processEvents()
        self.addCleanup(self.dlg.hide)

    def changed(self, action):
        """How many times the dialog said it changed while ``action`` was done."""
        before = len(self.changes)
        action()
        return len(self.changes) - before

    def paste(self, dialog):
        dialog.choose('paste')
        dialog.txt_paste.setPlainText(TEAM_TEXT)

    @quiet
    def test_a_page_has_no_head_and_no_cancel_and_start_is_not_the_default_button(self):
        dlg = self.dlg
        self.assertTrue(dlg.header.isHidden())
        self.assertTrue(dlg.btn_cancel.isHidden())
        self.assertEqual(dlg.btn_start.text(), '开始对战  →')
        self.assertFalse(dlg.btn_start.isDefault())           # not while the focus is elsewhere
        self.assertEqual((dlg.minimumWidth(), dlg.minimumHeight()), TeamSelectionDialog.MINIMUM_SIZE)   # the screen above is smaller
        # the opponent is on offer, though choose_opponent was not asked: the lobby's mode says so
        for widget in (dlg.lbl_ai_section, dlg.combo_opponent, dlg.lbl_ai_note, dlg.lbl_rule_ai):
            self.assertFalse(widget.isHidden(), widget)
        self.assertEqual(dlg.ai_level(), 'genius')
        self.assertEqual(dlg.lbl_paste_hint.text(), '粘贴的文本会留到下一次打开。')
        self.assertIn('对手的队伍同样从这个分级里随机抽', dlg.lbl_random_note.text())
        # a window asked for neither is as it was
        with contextlib.redirect_stdout(io.StringIO()):
            plain = TeamSelectionDialog(settings=self.settings)
        self.addCleanup(plain.done, 0)
        self.assertIsNone(plain.combo_opponent)
        self.assertIsNone(plain.lbl_ai_section)
        self.assertIsNone(plain.lbl_rule_ai)
        self.assertEqual(plain.btn_start.text(), '确定')
        self.assertTrue(plain.btn_start.isDefault())

    @quiet
    def test_start_hands_the_setup_out_and_the_page_stays(self):
        dlg = self.dlg
        self.paste(dlg)
        got = []
        dlg.started.connect(got.append)
        self.assertTrue(dlg.submit())
        self.assertEqual(got, [BattleSetup(team=TeamChoice(mode='text', showdown_text=TEAM_TEXT, tier='ou'),
                                           ai_level='genius')])
        self.assertIs(dlg.get_setup(), got[0])
        self.assertEqual(dlg.result(), 0)               # neither accepted nor rejected
        self.assertTrue(dlg.isVisible())                # the page is where it was
        self.assertFalse(dlg.btn_start.isEnabled())
        self.assertFalse(dlg.submit())                  # one dialog, one setup
        dlg.rearm()                                     # the battle is over and the lobby is back
        self.assertTrue(dlg.can_submit())
        self.assertTrue(dlg.btn_start.isEnabled())

    @quiet
    def test_enter_and_escape_do_nothing_to_the_page_but_enter_on_start_is_pressing_it(self):
        dlg = self.dlg
        self.paste(dlg)                                 # a team a battle may start from
        for widget in (dlg, dlg.browser, dlg.combo_tier, dlg.source_buttons['paste']):
            QTest.keyClick(widget, Qt.Key_Return)
            QTest.keyClick(widget, Qt.Key_Enter)
        QTest.keyClick(dlg, Qt.Key_Escape)
        self.assertEqual(dlg.result(), 0)
        self.assertTrue(dlg.isVisible())
        self.assertIsNone(dlg.get_setup())
        self.assertTrue(dlg.btn_start.isEnabled())
        dlg.btn_start.setFocus()
        self.assertTrue(dlg.btn_start.isDefault())    # and the default button while it has the focus
        QTest.keyClick(dlg.btn_start, Qt.Key_Return)
        self.assertIsNotNone(dlg.get_setup())          # the button with the focus presses itself
        self.assertEqual(dlg.result(), 0)
        self.assertTrue(dlg.isVisible())
        # in a window, Escape closes it (docs: README, the dialog's keys)
        with contextlib.redirect_stdout(io.StringIO()):
            window = TeamSelectionDialog(choose_opponent=True, settings=self.settings)
        self.addCleanup(window.done, 0)
        window.show()
        self.addCleanup(window.hide)
        QTest.keyClick(window, Qt.Key_Escape)
        self.assertFalse(window.isVisible())

    @quiet
    def test_the_opponent_follows_the_mode(self):
        dlg = self.dlg
        dlg.show_opponent(False)                        # online: the server pairs the players
        for widget in (dlg.lbl_ai_section, dlg.combo_opponent, dlg.lbl_ai_note, dlg.lbl_rule_ai):
            self.assertFalse(widget.isVisible(), widget)
        self.assertIsNone(dlg.ai_level())
        self.assertEqual(dlg.lbl_paste_hint.text(), '联机时队伍会原样发给服务器。')
        self.assertIn('服务器按这一局的分级另抽一套', dlg.lbl_random_note.text())
        self.assertEqual(dlg.btn_start.text(), '进入联机  →')             # online the battle is not started here
        self.paste(dlg)
        dlg.submit()
        self.assertIsNone(dlg.get_setup().ai_level)    # the level chosen before is not handed out
        dlg.rearm()
        self.assertGreater(self.changed(lambda: dlg.show_opponent(True)), 0)   # the lobby's quick area follows
        for widget in (dlg.lbl_ai_section, dlg.combo_opponent, dlg.lbl_ai_note, dlg.lbl_rule_ai):
            self.assertTrue(widget.isVisible(), widget)
        self.assertEqual(dlg.ai_level(), 'genius')
        self.assertEqual(dlg.lbl_paste_hint.text(), '粘贴的文本会留到下一次打开。')
        self.assertEqual(dlg.btn_start.text(), '开始对战  →')

    @quiet
    def test_the_settings_are_read_again_when_another_dialog_changed_them(self):
        """``reload_settings``: the dialog the battle window opens for a rematch keeps its choice
        where this one reads it.  Nothing is done while they are as this dialog last read or
        wrote them; then the choice is restored as when the dialog was built: the search is
        cleared, which could hide the team that was kept."""
        dlg = self.dlg
        ubers = list_preset_team_ids('ubers')
        self.assertFalse(dlg.reload_settings())                         # as they were when it was built
        dlg.toggle_favourite(dlg.shown_preset())                        # its own writing is not another's
        self.assertFalse(dlg.reload_settings())
        dlg.choose('random')
        dlg.redraw_random()
        dlg.choose('preset')
        dlg.search.setText('Mawile')
        self.assertEqual(dlg.shown_preset(), 3)
        with contextlib.redirect_stdout(io.StringIO()):
            rematch = TeamSelectionDialog(choose_opponent=True,
                                          settings=QSettings(self.settings.fileName(), QSettings.IniFormat))
        self.addCleanup(rematch.done, 0)
        rematch.combo_tier.setCurrentIndex(rematch.combo_tier.findData('ubers'))
        rematch.select_preset(ubers[-1])
        rematch.combo_opponent.setCurrentIndex(rematch.combo_opponent.findData('alpha'))
        rematch._on_ok()                                                # accepted: its choice is kept
        self.assertGreater(self.changed(lambda: self.assertTrue(dlg.reload_settings())), 0)   # the lobby's quick area follows
        self.assertEqual((dlg.tier(), dlg.source(), dlg.shown_preset(), dlg.ai_level()),
                         ('ubers', 'preset', ubers[-1], 'alpha'))
        self.assertEqual(dlg.search.text(), '')                         # it hid nothing of the tier kept: cleared all the same
        self.assertFalse(dlg.reload_settings())                         # the same choice again is no change
        dlg.search.setText('Mawile')                                    # a search that hides the team kept
        rematch.rearm()
        rematch.select_preset(ubers[0])
        rematch._on_ok()
        self.assertTrue(dlg.reload_settings())
        self.assertEqual((dlg.source(), dlg.shown_preset(), dlg.search.text()), ('preset', ubers[0], ''))

    @quiet
    def test_what_is_no_longer_kept_is_taken_off_the_dialog(self):
        dlg = self.dlg
        self.paste(dlg)
        dlg._on_ok()                                                    # keeps the pasted text
        dlg.rearm()                                                     # the lobby is back
        for key in ('team/pasted', 'team/file', 'team/mode', 'opponent/level'):   # cleared, as settings from before
            self.settings.remove(key)
        self.settings.sync()
        self.assertTrue(dlg.reload_settings())
        self.assertEqual((dlg.pasted_text(), dlg.source(), dlg.file_path, dlg.ai_level()), ('', 'preset', None, 'genius'))
        self.assertEqual((dlg.check.status, dlg.can_submit()), (STATUS_VALID, True))

    @quiet
    def test_it_says_what_changed(self):
        dlg = self.dlg
        ubers = list_preset_team_ids('ubers')
        self.assertGreater(self.changed(lambda: dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('ubers'))), 0)
        self.assertGreater(self.changed(lambda: dlg.select_preset(ubers[-1])), 0)     # the team shown
        self.assertGreater(self.changed(lambda: dlg.choose('random')), 0)             # the source
        self.assertGreater(self.changed(lambda: dlg.redraw_random()), 0)
        self.assertGreater(self.changed(lambda: dlg.combo_opponent.setCurrentIndex(dlg.combo_opponent.findData('smart'))), 0)
        self.assertGreater(self.changed(lambda: dlg.toggle_favourite(dlg.shown_preset())), 0)
        self.assertEqual(self.changed(lambda: dlg.select_preset(dlg.shown_preset())), 0)     # the same team again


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
        # 'net', 'search' and 'qsearch' are on offer when the archived networks are checked out (ai/models, a
        # submodule), and only then -- building the search levels needs torch too, which the desktop CI group
        # has not, with the archive unchecked out
        self.assertEqual(game_mod.AI_LEVELS,
                         ('genius', 'smart', 'alpha', 'random')
                         + (('net', 'search', 'qsearch') if gallery.available() else ()))
        self.assertNotIn('beta', game_mod.AI_LEVELS)         # it crashes in four games out of ten
        for level in game_mod.AI_LEVELS:
            game_mod.build_ai(level)


class LocalBattleTests(unittest.TestCase):
    """``Client.start_local_battle`` with a real game -- played by a session since stage 4c of the refactor
    (``session/match.py``): the first battle and a rematch both come from the chosen team and opponent level."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def client(self):
        client = Client(1)
        self.addCleanup(self.stop, client)
        return client

    @staticmethod
    def once_teams_are_loaded(game, timeout=10.0):
        """Wait for both seats to be given their team: the tests look at them."""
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
        import app.desktop as client_mod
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
    def test_against_the_computer_the_random_team_shown_is_the_team_played(self):
        """The page drew a team and showed it: in a game on this machine that is the team the
        player gets (not another draw of the tier), and the game is of the tier chosen."""
        client = self.client()
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        with patch.object(team_selection, 'screen_room', lambda: (1920, 1080)), \
                patch.object(team_selection.random, 'choice', lambda ids: ids[-1]), \
                contextlib.redirect_stdout(io.StringIO()):
            dlg = TeamSelectionDialog(choose_opponent=True,
                                      settings=QSettings(os.path.join(tmp, 'settings.ini'), QSettings.IniFormat))
            dlg.choose('random')
            drawn = dlg.shown_preset()
            dlg._on_ok()
            team = dlg.get_setup().team
            dlg.done(0)
        self.assertEqual((team.mode, team.preset_id), ('random', list_preset_team_ids('ou')[-1]))
        client.start_local_battle(team, 'alpha')
        game = client.game
        self.once_teams_are_loaded(game)
        computer, human = game.players
        self.assertEqual((human._team_load_mode, human._team_preset_id, human._team_drawn_id, human._team_tier),
                         ('random', None, drawn, 'ou'))
        self.assertEqual((game.match_tier, computer.team_tier, human.team_tier), ('ou',) * 3)
        self.assertEqual(signature(human.pkms), shown_team(drawn))
        self.assertEqual(tiers_of(computer.pkms), ['ou'])

    @quiet
    def test_against_a_computer_given_a_fixed_team_of_another_tier_the_team_shown_is_not_played(self):
        """``ai.players.test_team`` is the team the computer plays whatever tier the game deals,
        and its tier is the game's: the human's random team is drawn from that tier, as before
        the dialog drew one.  The team the page showed is of the tier chosen, so it is not played."""
        client = self.client()
        with patch.object(player_mod, 'test_team', 7), contextlib.redirect_stdout(io.StringIO()):
            client.start_local_battle(TeamChoice(mode='random', preset_id=392, tier='uu'), 'alpha')
            game = client.game
            self.once_teams_are_loaded(game)
        computer, human = game.players
        self.assertEqual((game.match_tier, computer.team_tier, human.team_tier), ('ou',) * 3)
        self.assertEqual((tiers_of(computer.pkms), tiers_of(human.pkms)), (['ou'], ['ou']))
        self.assertNotEqual(signature(human.pkms), shown_team(392))

    @quiet
    def test_a_rematch_stops_the_old_battle_and_builds_the_new_one(self):
        client = self.client()
        client.start_local_battle(loadable_team(), 'random')
        old = client.game
        self.once_teams_are_loaded(old)
        client.start_local_battle(loadable_team(), 'alpha', rematch=True)
        self.once_teams_are_loaded(client.game)
        self.assertTrue(old.end)
        self.assertFalse(old.session.running)         # played by a session: it has wound up
        self.assertTrue(old.session.join(0))
        self.assertIsNot(client.game, old)
        self.assertIs(type(client.game.players[0]), AlphaPlayer)

    @quiet
    def test_an_unknown_level_starts_nothing(self):
        client = self.client()
        with self.assertRaises(ValueError):
            client.start_local_battle(loadable_team(), 'wizard')
        self.assertIsNone(client.game)

    def once(self, condition, timeout=10.0, what='it did not happen in time'):
        """Wait for ``condition`` to come true; the test fails saying ``what`` when it does not."""
        deadline = time.time() + timeout
        while time.time() < deadline and not condition():
            time.sleep(0.01)
        self.assertTrue(condition(), what)

    def test_a_click_is_the_answer_to_the_ask_that_is_on_and_a_second_click_counts_for_nothing(self):
        """The window's click (``Client.send_action``) is this seat's answer to the request it is asked now, through
        the session that plays the battle since stage 4c of the refactor: taken once.  A second click on the same ask
        is neither taken nor kept for the next ask -- the battle waits for a click there --, and the first click is
        what is played."""

        from engine.ids import ActionType

        from session.session import Session
        client = self.client()
        handed = []
        submit = Session.submit

        def recording(session, seat, request_id, action):
            taken = submit(session, seat, request_id, action)
            handed.append((request_id, action['item'], taken))
            return taken

        with patch.object(Session, 'submit', recording), contextlib.redirect_stdout(io.StringIO()):
            client.start_local_battle(loadable_team(), 'random')
            game = client.game
            game.log.set_latency(0)
            session = game.session
            self.once(lambda: session.request_of(1) == 1, what='the person was not asked for the lead')
            client.send_action(ActionType.Switch, 1)
            client.send_action(ActionType.Switch, 2)
            self.assertEqual(handed, [(1, 1, True), (1, 2, False)])
            self.once(lambda: session.request_of(1) == 2, what='the person was not asked for a move')
            time.sleep(0.3)
            self.assertEqual((session.request_of(1), game.Round, handed[2:], game.players[1].pivot), (2, 1, [], 1))
            client.send_action(ActionType.Common, 0)
            self.assertEqual(handed[2:], [(2, 0, True)])
            self.once(lambda: session.request_of(1) not in (None, 2), timeout=30, what='the battle did not go on')
            client.request_surrender()
            self.assertTrue(session.join(10))
        self.assertEqual((session.outcome.kind, session.outcome.by), ('surrender', 1))

    @staticmethod
    @quiet
    def stop(client):
        if client.game is not None:
            client.game.shutdown_and_join()


class OnlineMatchmakingTierTests(unittest.TestCase):
    """Online matchmaking tier selector in ``TeamSelectionDialog`` (pending issue 89)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_dialog(self, **kwargs):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        settings = QSettings(os.path.join(tmp, 'settings.ini'), QSettings.IniFormat)
        with contextlib.redirect_stdout(io.StringIO()):
            dlg = TeamSelectionDialog(settings=settings, **kwargs)
        self.addCleanup(dlg.done, 0)
        return dlg

    @quiet
    def test_online_dialog_allows_play_up_blocks_play_down_and_resets_on_tier_change(self):
        dlg = self.make_dialog(online=True)
        self.assertFalse(dlg.lbl_match_tier.isHidden())
        self.assertFalse(dlg.combo_match_tier.isHidden())
        self.assertEqual(dlg.match_tier(), 'ou')
        self.assertTrue(dlg.lbl_match_warn.isHidden())
        # OU team cannot select UU.
        uu_idx = dlg.combo_match_tier.findData('uu')
        self.assertGreaterEqual(uu_idx, 0)
        self.assertFalse(dlg.combo_match_tier.model().item(uu_idx).isEnabled())
        self.assertIn('不可低于队伍分级', dlg.combo_match_tier.itemText(uu_idx))
        # OU team can select Ubers with amber recommendation warning.
        dlg.combo_match_tier.setCurrentIndex(dlg.combo_match_tier.findData('ubers'))
        self.assertEqual(dlg.match_tier(), 'ubers')
        self.assertFalse(dlg.lbl_match_warn.isHidden())
        self.assertIn('推荐选择更低分级（OU）', dlg.lbl_match_warn.text())
        self.assertEqual(dlg.lbl_rule_tier.text(), '分级 OU → 匹配 Ubers')
        # Switching team tier resets match tier back to same tier (never silently playing up).
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
        self.assertEqual(dlg.match_tier(), 'uu')
        self.assertTrue(dlg.lbl_match_warn.isHidden())
        self.assertEqual(dlg.lbl_rule_tier.text(), '分级 UU')
        # Explicitly choosing OU for a UU team emits PRESET|<id>|ou.
        uu_id = dlg.presets_shown()[0]
        dlg.select_preset(uu_id)
        dlg.combo_match_tier.setCurrentIndex(dlg.combo_match_tier.findData('ou'))
        self.assertIn('推荐选择更低分级（UU）', dlg.lbl_match_warn.text())
        self.assertEqual(dlg.lbl_rule_tier.text(), '分级 UU → 匹配 OU')
        dlg._on_ok()
        team = dlg.get_setup().team
        self.assertEqual((team.tier, team.match_tier, team.preset_id), ('uu', 'ou', uu_id))
        self.assertEqual(team.to_wire(), 'PRESET|%d|ou' % uu_id)

        # Offline dialog hides matchmaking tier completely.
        offline = self.make_dialog(choose_opponent=True, online=False)
        self.assertTrue(offline.lbl_match_tier.isHidden())
        self.assertTrue(offline.combo_match_tier.isHidden())
        self.assertIsNone(offline.match_tier())

    @quiet
    def test_embedded_dialog_toggles_matchmaking_tier_between_pve_and_pvp(self):
        dlg = self.make_dialog(embedded=True)
        # Starts in PvE: matchmaking tier hidden.
        self.assertTrue(dlg.lbl_match_tier.isHidden())
        self.assertIsNone(dlg.match_tier())
        # Switch to PvP: matchmaking tier shown.
        dlg.show_opponent(False)
        self.assertFalse(dlg.lbl_match_tier.isHidden())
        self.assertEqual(dlg.match_tier(), dlg.tier())
        dlg.combo_tier.setCurrentIndex(dlg.combo_tier.findData('uu'))
        dlg.combo_match_tier.setCurrentIndex(dlg.combo_match_tier.findData('ou'))
        self.assertEqual(dlg.match_tier(), 'ou')
        # Switch to PvE and back to PvP: follows team tier cleanly.
        dlg.show_opponent(True)
        self.assertIsNone(dlg.match_tier())
        self.assertEqual(dlg.lbl_rule_tier.text(), '分级 UU')
        dlg.show_opponent(False)
        self.assertEqual(dlg.match_tier(), 'ou')
        self.assertEqual(dlg.lbl_rule_tier.text(), '分级 UU → 匹配 OU')


if __name__ == '__main__':
    unittest.main()
