# -*- coding: utf-8 -*-
"""What a player sets up before a battle.

The tier comes first: a game is between two teams of one tier, so the presets
on offer, a random team and the computer's team all come from the tier chosen.
The team then comes from a Showdown file, from Showdown text pasted in, from a
preset, or is a random preset of that tier.  Against the computer the player
also picks how strong the opponent is.  The dialog remembers the last choice,
so the next battle, a rematch included, starts from what was used before.
"""
import base64
import os
from dataclasses import dataclass

from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QTextEdit,
    QPlainTextEdit, QFileDialog, QMessageBox, QGroupBox, QApplication, QTabWidget,
    QWidget,
)

from lib.read_team import (TeamParseError, legality_errors, list_preset_team_ids, parse_team_sheet,
                           preset_team_path, preset_tier, TIERS, TIER_LABELS)
from main.game import AI_LEVELS


@dataclass
class TeamChoice:
    mode: str  # 'random' | 'preset' | 'text'
    preset_id: int = None
    showdown_text: str = None
    tier: str = None  # one of ``lib.read_team.TIERS``: the game is played in it, whoever picks a team at random

    def to_wire(self) -> str:
        """The team as a client hands it to the server: ``RANDOM|tier``, ``PRESET|id`` (its tier is
        the preset's) or ``TEXT|tier|base64``.  Without a tier: ``RANDOM`` or ``TEXT|base64``."""
        if self.mode == 'random':
            return 'RANDOM|' + self.tier if self.tier else 'RANDOM'
        if self.mode == 'preset':
            return f'PRESET|{self.preset_id}'
        if self.mode == 'text':
            raw = self.showdown_text.encode('utf-8')
            return 'TEXT|' + (self.tier + '|' if self.tier else '') + base64.b64encode(raw).decode('ascii')
        return 'RANDOM'


@dataclass
class BattleSetup:
    """What the setup dialog hands back: the team to use and, against the computer,
    the opponent's level (one of ``main.game.AI_LEVELS``; ``None`` means the default)."""
    team: TeamChoice
    ai_level: str = None


def apply_team_wire_to_my_player(player, wire: str):
    """Parse server/client wire string and set myPlayer team load fields + _team_configured.

    ``RANDOM|tier``, ``PRESET|id`` or ``TEXT|tier|base64`` (``TeamChoice.to_wire``).  The
    strings of a client from before there were tiers (``RANDOM``, ``TEXT|base64``) carry no
    tier and read as they did; anything else is a random team.
    """
    wire = (wire or '').strip()
    kind, _, rest = wire.partition('|')
    kind, tier = kind.upper(), None
    if kind == 'PRESET':
        player._team_load_mode = 'preset'
        player._team_preset_id = int(rest)
        player._team_showdown_text = None
    elif kind == 'TEXT':
        first, _, payload = rest.partition('|')
        if first in TIERS:                                # the tier, when the string carries one
            tier, rest = first, payload
        player._team_load_mode = 'text'
        player._team_showdown_text = base64.b64decode(rest).decode('utf-8')
        player._team_preset_id = None
    else:
        player._team_load_mode = 'random'
        player._team_preset_id = None
        player._team_showdown_text = None
        if kind == 'RANDOM' and rest in TIERS:
            tier = rest
    player._team_tier = tier
    player._team_configured = True


def team_base_dir():
    p = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(p, '..', 'team'))


# how the opponent's levels are named in the dialog
AI_LEVEL_LABELS = {
    'genius': 'Genius — 会预读你的出招（默认）',
    'smart': 'Smart — 逐个推演这一回合的走法',
    'alpha': 'Alpha — 简单的经验规则',
    'random': 'Random — 随机出招',
}

_EV_NAMES = (('hp', 'HP'), ('atk', 'Atk'), ('def', 'Def'), ('spa', 'SpA'), ('spd', 'SpD'), ('spe', 'Spe'))


def _spread(values, default):
    """'4 HP / 252 Atk' from a parsed Pokémon's effort or individual values, '' where they are all default."""
    parts = []
    for key, name in _EV_NAMES:
        value = (values or {}).get(key)
        if value and value != default:
            parts.append('%d %s' % (int(value), name))
    return ' / '.join(parts)


def describe_team(pkms):
    """The preview of a parsed team: for each Pokémon what the engine loads from the
    text (item, ability, nature, spreads and moves), as plain lines."""
    lines = []
    for i, pkm in enumerate(pkms):
        head = '%d. %s' % (i + 1, pkm.name)
        if pkm.gender == 'M':
            head += ' ♂'
        elif pkm.gender == 'F':
            head += ' ♀'
        if pkm.item:
            head += ' @ %s' % pkm.item
        lines.append(head)
        facts = []
        if pkm.ability:
            facts.append('特性 %s' % pkm.ability)
        if pkm.nature:
            facts.append('%s 性格' % pkm.nature)
        evs = _spread(getattr(pkm, 'evs', None), 0)
        if evs:
            facts.append('努力值 ' + evs)
        ivs = _spread(getattr(pkm, 'ivs', None), 31)
        if ivs:
            facts.append('个体值 ' + ivs)
        if facts:
            lines.append('    ' + ' · '.join(facts))
        lines.append('    ' + ' / '.join(pkm.moves))
    return lines


def _read_text(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return f.read()


class TeamSelectionDialog(QDialog):
    """The setup before a battle: the tier of the game, one tab per way of getting a team,
    the preview of what the engine would load, and with ``choose_opponent`` (the 1p mode) how
    strong the computer is.  ``settings`` keeps the last choice: a ``QSettings`` on this
    machine unless one is given, as the tests do.

    ``tier`` is the tier of a game that is already decided (a second player joining one the
    first set up): it is chosen and cannot be changed."""

    MODES = ('file', 'paste', 'preset', 'random')

    def __init__(self, parent=None, choose_opponent=False, settings=None, tier=None):
        super().__init__(parent)
        self.setWindowTitle('对战设置' if choose_opponent else '选择队伍')
        self.setMinimumWidth(640)
        self._settings = settings if settings is not None else QSettings('Pokemon_Battle_Env', 'battle setup')
        self._file_path = None

        layout = QVBoxLayout(self)

        # the tier of the battle: the presets on offer, a random team and the computer's team
        # all come from it
        tier_row = QHBoxLayout()
        tier_row.addWidget(QLabel('分级:'))
        self.combo_tier = QComboBox()
        for name in TIERS:
            self.combo_tier.addItem(TIER_LABELS[name], name)
        self.combo_tier.setToolTip('这一局双方的队伍都来自这个分级：预置队伍只列出它的，'
                                   '电脑对手和随机队伍也从里面抽。')
        tier_row.addWidget(self.combo_tier)
        tier_row.addStretch()
        layout.addLayout(tier_row)

        # how strong the computer is: only in the mode that has a computer opponent
        self.combo_opponent = None
        if choose_opponent:
            opponent_row = QHBoxLayout()
            opponent_row.addWidget(QLabel('对手强度:'))
            self.combo_opponent = QComboBox()
            for level in AI_LEVELS:
                self.combo_opponent.addItem(AI_LEVEL_LABELS.get(level, level), level)
            self.combo_opponent.setToolTip('对接下来这一局的电脑对手生效。')
            opponent_row.addWidget(self.combo_opponent, 1)
            layout.addLayout(opponent_row)

        # where the team comes from
        self.tabs = QTabWidget()
        self.tabs.addTab(self._file_page(), '从文件导入')
        self.tabs.addTab(self._paste_page(), '粘贴 Showdown 文本')
        self.tabs.addTab(self._preset_page(), '预置队伍')
        self.tabs.addTab(self._random_page(), '随机队伍')
        layout.addWidget(self.tabs)

        preview_box = QGroupBox('队伍预览（解析校验）')
        pv_layout = QVBoxLayout(preview_box)
        self.txt_preview = QTextEdit()
        self.txt_preview.setReadOnly(True)
        preview_font = QFont()
        preview_font.setPointSize(9)                 # the same size on every desktop
        self.txt_preview.setFont(preview_font)
        self.txt_preview.setMinimumHeight(350)       # a whole team, three lines per Pokémon
        pv_layout.addWidget(self.txt_preview)
        layout.addWidget(preview_box)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        ok_btn = QPushButton('开始对战' if choose_opponent else '确定')
        cancel_btn = QPushButton('取消')
        btn_row.addWidget(ok_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

        self.combo_tier.currentIndexChanged.connect(self._on_tier_change)
        self._restore()
        if tier is not None:
            # the tier of this game was decided before the dialog opened: shown, and kept
            self.combo_tier.setCurrentIndex(self.combo_tier.findData(tier))
            self.combo_tier.setEnabled(False)
            self.combo_tier.setToolTip('这一局的分级已经定下：双方的队伍都从这个分级里出。')

        self.tabs.currentChanged.connect(self._on_mode_change)
        self.btn_browse.clicked.connect(self._browse_file)
        self.btn_paste.clicked.connect(self._paste_clipboard)
        self.txt_paste.textChanged.connect(self._on_paste_changed)
        self.combo_preset.currentIndexChanged.connect(self._on_mode_change)
        ok_btn.clicked.connect(self._on_ok)
        cancel_btn.clicked.connect(self.reject)

        self._on_mode_change()

    # ---- the pages ------------------------------------------------------------

    def _file_page(self):
        page = QWidget()
        row = QHBoxLayout(page)
        self.btn_browse = QPushButton('浏览…')
        self.lbl_file = QLabel('还没有选择文件。选一个 Showdown 导出的队伍文本。')
        self.lbl_file.setWordWrap(True)
        row.addWidget(self.btn_browse)
        row.addWidget(self.lbl_file, 1)
        return page

    def _paste_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        self.txt_paste = QPlainTextEdit()
        self.txt_paste.setPlaceholderText('把 Showdown 导出的队伍文本粘贴到这里（Ctrl+V，或用右边的按钮）')
        self.txt_paste.setMinimumHeight(120)
        box.addWidget(self.txt_paste)
        row = QHBoxLayout()
        row.addWidget(QLabel('联机时队伍会原样发给服务器。'), 1)
        self.btn_paste = QPushButton('粘贴剪贴板')
        row.addWidget(self.btn_paste)
        box.addLayout(row)
        return page

    def _preset_page(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.addWidget(QLabel('预置编号:'))
        self.combo_preset = QComboBox()
        self._fill_presets()
        row.addWidget(self.combo_preset, 1)
        return page

    def _random_page(self):
        page = QWidget()
        row = QHBoxLayout(page)
        self.lbl_random = QLabel('每局从 %s 分级的预置队伍里随机抽一套。' % TIER_LABELS[self._tier()])
        row.addWidget(self.lbl_random)
        row.addStretch()
        return page

    # ---- the tier -------------------------------------------------------------

    def _tier(self):
        """The tier chosen in the dialog."""
        return self.combo_tier.currentData()

    def _fill_presets(self, keep=None):
        """List the presets of the chosen tier, ``keep`` (a preset id) selected when it is one of them."""
        self._preset_ids = list_preset_team_ids(self._tier())
        self.combo_preset.blockSignals(True)         # one preview once the list is complete, not one per row
        self.combo_preset.clear()
        for tid in self._preset_ids:
            self.combo_preset.addItem(f'#{tid}', tid)
        if not self._preset_ids:
            self.combo_preset.addItem('(无预置文件)', None)
        self.combo_preset.setEnabled(bool(self._preset_ids))
        index = self.combo_preset.findData(keep)
        self.combo_preset.setCurrentIndex(index if index >= 0 else 0)
        self.combo_preset.blockSignals(False)

    def _on_tier_change(self, *args):
        """Another tier: its presets are listed, the one chosen so far kept when it is one of them."""
        keep = self.combo_preset.currentData() if self.combo_preset.count() else None
        self._fill_presets(keep)
        self.lbl_random.setText('每局从 %s 分级的预置队伍里随机抽一套。' % TIER_LABELS[self._tier()])
        self._on_mode_change()

    # ---- what is chosen -------------------------------------------------------

    def _mode(self):
        return self.MODES[self.tabs.currentIndex()]

    def choose(self, mode):
        """Show the tab of ``mode`` ('file', 'paste', 'preset' or 'random')."""
        self.tabs.setCurrentIndex(self.MODES.index(mode))

    def _team_text(self, mode):
        """The Showdown text of the team chosen in ``mode``, or ``(None, why there is none)``."""
        if mode == 'file':
            if not self._file_path:
                return None, '请先选择文件'
            try:
                return _read_text(self._file_path), None
            except OSError as e:
                return None, f'读取失败: {e}'
        if mode == 'paste':
            return self.txt_paste.toPlainText(), None
        if mode == 'preset':
            tid = self.combo_preset.currentData()
            if tid is None:
                return None, '没有可用的预置队伍'
            try:
                return _read_text(preset_team_path(tid)), None      # team/NNN_slug.txt, found by its number
            except (OSError, TeamParseError) as e:
                return None, f'读取失败: {e}'
        return None, None

    # ---- the preview ----------------------------------------------------------

    def _show_parse_preview(self, text):
        """Parse ``text`` and show what the engine would load, or why it cannot."""
        if not text or not text.strip():
            self.txt_preview.setPlaceholderText('还没有队伍文本。')
            self.txt_preview.clear()
            return
        try:
            pkms = parse_team_sheet(text)
        except TeamParseError as e:
            self.txt_preview.setPlainText('解析失败:\n' + str(e))
            return
        problems = legality_errors(pkms)       # what the engine would load, but the rules do not allow
        lines = ['解析成功（6 只）' + ('，已通过合法性检查' if not problems else '') + ':']
        lines += describe_team(pkms)
        for problem in problems:
            lines.append('    合法性警告: ' + problem)
        self.txt_preview.setPlainText('\n'.join(lines))

    def _on_mode_change(self, *args):
        mode = self._mode()
        if mode == 'random':
            self.txt_preview.setPlaceholderText('随机模式无预览。')
            self.txt_preview.clear()
        elif mode == 'paste':
            self._show_parse_preview(self.txt_paste.toPlainText())
        else:
            text, problem = self._team_text(mode)
            if problem is not None:
                self.txt_preview.setPlaceholderText(problem)
                self.txt_preview.clear()
            else:
                self._show_parse_preview(text)

    def _on_paste_changed(self):
        if self._mode() == 'paste':
            self._show_parse_preview(self.txt_paste.toPlainText())

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '选择队伍文件',
            os.path.dirname(self._file_path) if self._file_path else team_base_dir(),
            'Text (*.txt);;All (*.*)'
        )
        if not path:
            return
        self._file_path = path
        self.lbl_file.setText(path)
        self._on_mode_change()                 # shows what the file holds, or why it cannot be read

    def _paste_clipboard(self):
        text = QApplication.clipboard().text()
        if text.strip():
            self.txt_paste.setPlainText(text)

    # ---- accepting ------------------------------------------------------------

    def _on_ok(self):
        mode = self._mode()
        tier = self._tier()
        if mode == 'random':
            team = TeamChoice(mode='random', tier=tier)
        else:
            text, problem = self._team_text(mode)
            if problem is None:
                try:
                    parse_team_sheet(text)            # raises on anything the engine cannot load
                except TeamParseError as e:
                    problem = str(e)
            if problem is not None:
                QMessageBox.warning(self, '队伍', problem)
                return
            if mode == 'preset':
                team = TeamChoice(mode='preset', preset_id=int(self.combo_preset.currentData()), tier=tier)
            else:
                team = TeamChoice(mode='text', showdown_text=text, tier=tier)
        level = self.combo_opponent.currentData() if self.combo_opponent is not None else None
        self._setup = BattleSetup(team=team, ai_level=level)
        self._remember(mode, team, level)
        self.accept()

    def get_setup(self) -> BattleSetup:
        """What was chosen when the dialog was accepted; ``None`` if it was not."""
        return getattr(self, '_setup', None)

    def get_choice(self) -> TeamChoice:
        """The team of ``get_setup()``, for callers that only need the team."""
        setup = self.get_setup()
        return setup.team if setup is not None else None

    # ---- the last choice ------------------------------------------------------

    def _remember(self, mode, team, level):
        """Keep where the team came from (``mode`` is the dialog's: a file and pasted
        text are both a 'text' team to the engine, but come back as what was used)."""
        s = self._settings
        s.setValue('team/mode', mode)
        s.setValue('team/tier', team.tier or '')
        s.setValue('team/preset', team.preset_id if team.preset_id is not None else '')
        s.setValue('team/file', self._file_path or '')
        s.setValue('team/pasted', self.txt_paste.toPlainText())
        if level is not None:
            s.setValue('opponent/level', level)
        s.sync()

    def _restore(self):
        s = self._settings
        # the tier comes first: the presets on offer depend on it
        try:
            tid = int(s.value('team/preset', '', type=str))
        except ValueError:
            tid = None
        last_tier = s.value('team/tier', '', type=str)
        if last_tier not in TIERS and tid is not None:
            last_tier = preset_tier(tid)          # settings from before there were tiers: the last preset's
        self.combo_tier.setCurrentIndex(self.combo_tier.findData(last_tier) if last_tier in TIERS else 0)

        last = s.value('team/mode', '', type=str)
        if last not in self.MODES:
            last = 'preset' if self._preset_ids else 'random'
        self.tabs.setCurrentIndex(self.MODES.index(last))

        index = self.combo_preset.findData(tid)
        self.combo_preset.setCurrentIndex(index if index >= 0 else 0)

        path = s.value('team/file', '', type=str)
        if path and os.path.isfile(path):
            self._file_path = path
            self.lbl_file.setText(path)

        pasted = s.value('team/pasted', '', type=str)
        if pasted:
            self.txt_paste.setPlainText(pasted)

        if self.combo_opponent is not None:
            level = s.value('opponent/level', '', type=str)
            index = self.combo_opponent.findData(level)
            if index < 0:
                index = self.combo_opponent.findData('genius')
            self.combo_opponent.setCurrentIndex(max(index, 0))
