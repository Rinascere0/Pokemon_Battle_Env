# -*- coding: utf-8 -*-
"""What a player sets up before a battle.

The tier comes first: a game is between two teams of one tier, so the presets
on offer, a random team and the computer's team all come from the tier chosen.
The team then comes from a preset of that tier, from a Showdown file, from
Showdown text pasted in, or is a random preset of that tier.  Against the
computer the player also picks how strong the opponent is.

``TeamSelectionDialog`` is two columns: the rules, the opponent and the source
of the team on the left; on the right what the source needs (the browser of the
presets, a file, an editor, a random draw) over the preview of the team.  A team
is checked in one place (``ui.dialogs.team_preview.check_team``) before it is shown,
and a battle starts only from the team checked last.  The dialog remembers the
last choice, so the next battle, a rematch included, starts from what was used
before.
"""
import os
import random

from PyQt5.QtCore import QEvent, QModelIndex, QPoint, QRect, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QCursor, QIcon, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QDialog, QFileDialog, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QListView, QPlainTextEdit, QPushButton, QScrollArea,
                             QSizePolicy, QStackedLayout, QStackedWidget, QVBoxLayout, QWidget)


from data.teams import (
    TIERS, TIER_LABELS, TIER_RANK, TeamParseError, can_play_in_tier,
    list_preset_team_ids, preset_team_path, preset_tier,
)

from session.game import AI_LEVELS
from ui.dialogs import setup_theme
from ui.dialogs.setup_widgets import ComboBox, ElidedLabel, SearchBox
from ui.dialogs.team_browser import TAGS, PresetDelegate, PresetFilter, PresetModel, load_presets
from ui.dialogs.team_preview import (STATUS_EMPTY, STATUS_INVALID, STATUS_VALID, PokemonDetail, TeamCheck, TeamPreview,
                               check_team, empty_check, sheet_heads, unreadable_check)
from ui.dialogs.team_preview import describe_team    # noqa: F401  (re-exported: app.web_server imports it from here)
from ui.setup_choices import (                                # noqa: E402
    AI_LEVEL_LABELS, AI_LEVEL_NAMES, AI_LEVEL_NOTES, BattleSetup, TeamChoice,
    apply_team_wire_to_my_player, tier_mismatch_notice_zh,
)


def team_base_dir():
    p = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(p, '..', '..', 'team'))


# what the status line says while no team is chosen, per source
EMPTY_HINTS = {
    'preset': '还没有选择队伍',
    'file': '还没有选择队伍文件',
    'paste': '还没有粘贴队伍文本',
    'random': '这个分级没有预置队伍，抽不出随机队伍',
}
# what the check looked at, once a team has passed it
CHECK_SCOPE = '已查：能否解析、EV/IV 上限、性格、特性；未查：分级禁用表（引擎没有）'


def _read_text(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return f.read()


def screen_room():
    """``(width, height)`` of the screen the pointer is on, without the task bar: what a
    window has room for.  The pointer's screen, as the battle window is placed."""
    screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
    if screen is None:
        return 1920, 1080
    geometry = screen.availableGeometry()
    return geometry.width(), geometry.height()


def _read_ids(settings, key):
    """A list of whole numbers kept in the settings, or ``[]``."""
    value = settings.value(key, [])
    if value is None:
        return []
    if isinstance(value, str):                      # a list the settings kept as one line: ``7, 9, 3``
        value = [part.strip() for part in value.split(',')]
    ids = []
    for item in value:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    return ids


def _dropped_file(mime):
    """The first local file among the URLs dragged, or ``None``."""
    for url in mime.urls():
        if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
            return url.toLocalFile()
    return None


def _section(text):
    label = QLabel(text)
    label.setObjectName('SectionTitle')
    return label


def _icon(kind, colour=None):
    return QIcon(setup_theme.icon(kind, colour or setup_theme.t('muted'), 14))


class DropZone(QFrame):
    """Where a team file is dropped on, or clicked to browse for one."""
    browseRequested = pyqtSignal()
    fileDropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('DropZone')
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumHeight(112)
        self.setCursor(Qt.PointingHandCursor)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(6)
        self.lbl_icon = QLabel()
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        self.lbl_icon.setPixmap(setup_theme.icon('copy', setup_theme.rgba(setup_theme.t('muted'), 0.9), 30))
        self.lbl_hint = QLabel('把 Showdown 导出的队伍文件拖到这里，或')
        self.lbl_hint.setObjectName('DropHint')
        self.lbl_hint.setAlignment(Qt.AlignCenter)
        self.btn_browse = QPushButton('选择文件…')
        self.btn_browse.setObjectName('SecondaryButton')
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.btn_browse)
        row.addStretch()
        box.addWidget(self.lbl_icon)
        box.addWidget(self.lbl_hint)
        box.addLayout(row)

    def _drag_over(self, over):
        state = 'over' if over else ''
        if state != self.property('drag'):
            self.setProperty('drag', state)
            self.style().unpolish(self)
            self.style().polish(self)

    def dragEnterEvent(self, event):
        if _dropped_file(event.mimeData()):
            event.acceptProposedAction()
            self._drag_over(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._drag_over(False)

    def dropEvent(self, event):
        path = _dropped_file(event.mimeData())
        self._drag_over(False)
        if path:
            self.fileDropped.emit(path)
            event.acceptProposedAction()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.browseRequested.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ChipStrip(QScrollArea):
    """One row of the tags the presets are filtered by, that scrolls sideways when it does
    not fit (the wheel over it scrolls it)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('ChipStrip')
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.NoFocus)
        content = QWidget()
        self.row = QHBoxLayout(content)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        self.row.addStretch()
        self.setWidget(content)

    def wheelEvent(self, event):
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - event.angleDelta().y() // 3)
        event.accept()


class Body(QWidget):
    """What the dialog scrolls when the window is too small for it.

    A layout with height-for-width in it (a word-wrapped label) makes a scroll area treat
    the layout's whole height at that width as the least it will show, so the body would
    scroll whenever the window is shorter than everything it would like to show.  It answers
    with its minimum instead: the scroll bars come only when even that does not fit."""

    def heightForWidth(self, width):
        return self.minimumSizeHint().height()


class TeamSelectionDialog(QDialog):
    """The setup before a battle.  On the left the tier of the game (it decides where the
    presets, a random team and the computer's team come from), with ``choose_opponent``
    (the 1p mode) how strong the computer is, and the source of the team.  On the right
    what that source needs over the preview of the team and the result of its check.
    ``settings`` keeps the last choice: a ``QSettings`` on this machine unless one is
    given, as the tests do.

    ``tier`` is the tier of a game that is already decided (a second player joining one the
    first set up): it is shown and cannot be changed.

    ``embedded``: the dialog is a page of the lobby (``ui/lobby.py``), not a window of its
    own.  It still holds the one copy of the set-up and says what changed (``changed``);
    Start does not accept but hands the set-up out (``started``, ``submit()``); Enter and
    Escape never hide the page; whether the opponent is on offer follows the lobby's mode
    (``show_opponent``).  The settings are read again when the lobby is back
    (``reload_settings``): the dialog the battle window opens for a rematch keeps its choice
    where this one reads it."""

    changed = pyqtSignal()          # the tier, the source or the team shown, the favourites, or the opponent changed
    started = pyqtSignal(object)    # embedded only: Start was pressed, with the ``BattleSetup`` to start from

    # what the last choice is kept under: read again by ``reload_settings`` when any of it changed
    REMEMBERED = ('team/mode', 'team/tier', 'team/preset', 'team/file', 'team/pasted', 'opponent/level',
                  'browser/favourites', 'browser/recent', 'browser/sort')

    MODES = ('file', 'paste', 'preset', 'random')         # as the settings keep the last source
    SOURCE_ORDER = ('preset', 'file', 'paste', 'random')  # as the left column lists them
    SOURCE_LABELS = {'preset': '预置队伍', 'file': '从文件导入', 'paste': '粘贴 Showdown 文本',
                     'random': '随机队伍'}
    SORT_LABELS = (('default', '默认顺序'), ('favourites', '收藏优先'), ('recent', '最近使用'))
    DEFAULT_SIZE = (1080, 760)
    MINIMUM_SIZE = (900, 640)
    RECENT_KEPT = 20
    HOVER_DELAY = 450                                 # ms on a card before its set shows
    LEAVE_DELAY = 260                                 # ms for the pointer to get from the card on to the set

    def __init__(self, parent=None, choose_opponent=False, settings=None, tier=None, *, embedded=False, online=False):
        super().__init__(parent)
        self.setObjectName('SetupRoot')
        self._settings = settings if settings is not None else QSettings('Pokemon_Battle_Env', 'battle setup')
        self._choose_opponent = bool(choose_opponent)
        self._embedded = bool(embedded)
        self._online = bool(online) or self._embedded
        # whether the opponent is on offer: fixed by ``choose_opponent`` in a window, the lobby's
        # mode (against the computer or online) in a page
        self._opponent_shown = self._choose_opponent or self._embedded
        self._match_tier_shown = self._online and not self._opponent_shown
        self._explicit_match_tier = None
        self.setWindowTitle('对战设置' if self._choose_opponent else '选择队伍')
        self._locked_tier = tier
        self._file_path = None
        self._random_id, self._random_tier = None, None
        self._favourites, self._recent = set(), []
        self._preset_ids = []
        self._tag = None
        self._check = empty_check()
        self._check_key = None
        self._revision = 0
        self._heads = []
        self._setup = None
        self._hover_slot = None
        self._closed_slot = None
        self._building = True

        self.setStyleSheet(setup_theme.stylesheet(embedded=self._embedded))
        self._build()
        if self._embedded:
            # A page: its head is the lobby's and it has no Cancel
            self.header.hide()
            self.btn_cancel.hide()
        self._restore()
        self._connect()
        self._building = False
        self._refresh(force=True)
        self._place()
        self._initial_focus()
        self._signature = self._settings_signature()

    # ---- the layout -----------------------------------------------------------

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.header = self._build_header()
        root.addWidget(self.header)

        self.scroll = QScrollArea()
        self.scroll.setObjectName('SetupBody')
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setFocusPolicy(Qt.NoFocus)          # Tab goes to the controls, not to the area they are scrolled in
        body = Body()
        body.setObjectName('SetupBodyContent')
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)   # so the scroll area sizes it to itself
        self.scroll.setWidget(body)
        row = QHBoxLayout(body)
        row.setContentsMargins(16, 8, 16, 8)
        row.setSpacing(16)
        row.addWidget(self._build_side())
        row.addWidget(self._build_main(), 1)
        root.addWidget(self.scroll, 1)

        self.footer = self._build_footer()
        root.addWidget(self.footer)
        self.detail = PokemonDetail(self)
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._on_hover_timeout)
        self._leave_timer = QTimer(self)              # the pointer left a card: its set goes after a moment
        self._leave_timer.setSingleShot(True)
        self._leave_timer.timeout.connect(self._hide_hovered_detail)

    def _build_header(self):
        header = QFrame()
        header.setObjectName('SetupHeader')
        box = QHBoxLayout(header)
        box.setContentsMargins(20, 10, 20, 6)
        box.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.lbl_title = QLabel('对战准备' if self._choose_opponent else '选择队伍')
        self.lbl_title.setObjectName('SetupTitle')
        self.lbl_subtitle = QLabel('一局只打一个分级：你和对手的队伍都从这里出')
        self.lbl_subtitle.setObjectName('SetupSubtitle')
        titles.addWidget(self.lbl_title)
        titles.addWidget(self.lbl_subtitle)
        self.lbl_gen = QLabel('GEN VII · USUM')
        self.lbl_gen.setObjectName('GenBadge')
        box.addLayout(titles)
        box.addStretch()
        box.addWidget(self.lbl_gen, 0, Qt.AlignVCenter)
        return header

    def _build_side(self):
        side = QFrame()
        side.setObjectName('SidePanel')
        side.setFixedWidth(280)
        box = QVBoxLayout(side)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(10)
        box.addWidget(_section('对战规则'))
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        self.combo_tier = ComboBox()
        self.combo_tier.setAccessibleName('分级')
        for name in TIERS:
            self.combo_tier.addItem(TIER_LABELS[name], name)
        self.combo_tier.setToolTip('这一局双方的队伍都来自这个分级：预置队伍只列它的，电脑对手和随机队伍也从里面抽。')
        form.addWidget(self._field_label('世代'), 0, 0)
        form.addWidget(self._value('Gen 7 · USUM'), 0, 1)
        form.addWidget(self._field_label('分级'), 1, 0)
        form.addWidget(self.combo_tier, 1, 1)
        form.addWidget(self._field_label('模式'), 2, 0)
        form.addWidget(self._value('单打 6v6 · Lv.100'), 2, 1)
        self.lbl_match_tier = self._field_label('匹配分级')
        self.combo_match_tier = ComboBox()
        self.combo_match_tier.setAccessibleName('匹配分级')
        self.combo_match_tier.setToolTip('联机排队的分级：低分级队伍可跨级挑战更高分级（不推荐），高分级队伍不可进低分级。')
        form.addWidget(self.lbl_match_tier, 3, 0)
        form.addWidget(self.combo_match_tier, 3, 1)
        box.addLayout(form)
        self.lbl_tier_note = QLabel('预置队伍、随机队伍和电脑对手的队伍都来自这个分级。')
        self.lbl_tier_note.setObjectName('FieldNote')
        self.lbl_tier_note.setWordWrap(True)
        box.addWidget(self.lbl_tier_note)
        self.lbl_match_warn = QLabel()
        self.lbl_match_warn.setObjectName('FieldWarn')
        self.lbl_match_warn.setWordWrap(True)
        self.lbl_match_warn.setStyleSheet('color: %s;' % setup_theme.t('warning'))
        self.lbl_match_warn.setVisible(False)
        box.addWidget(self.lbl_match_warn)
        self._sync_match_tiers()

        # the opponent's level: in a window only against the computer; in a page whatever mode it is in (show_opponent)
        self.lbl_ai_section, self.lbl_ai_note = None, None
        if self._choose_opponent or self._embedded:
            self.lbl_ai_section = _section('AI 对手')
            box.addWidget(self.lbl_ai_section)
            self.combo_opponent = ComboBox()
            self.combo_opponent.setAccessibleName('AI 对手')
            for level in AI_LEVELS:
                self.combo_opponent.addItem(AI_LEVEL_NAMES.get(level, level) + ('（默认）' if level == 'genius' else ''),
                                            level)
            self.combo_opponent.setToolTip('对接下来这一局的电脑对手生效。')
            box.addWidget(self.combo_opponent)
            self.lbl_ai_note = QLabel(AI_LEVEL_NOTES.get('genius', ''))
            self.lbl_ai_note.setObjectName('FieldNote')
            self.lbl_ai_note.setWordWrap(True)
            box.addWidget(self.lbl_ai_note)
        else:
            self.combo_opponent = None

        box.addWidget(_section('队伍来源'))
        self.sources = QButtonGroup(self)
        self.sources.setExclusive(True)
        self.source_buttons = {}
        for mode in self.SOURCE_ORDER:
            button = QPushButton(self.SOURCE_LABELS[mode])
            button.setObjectName('SourceItem')
            button.setCheckable(True)
            button.setProperty('mode', mode)
            self.sources.addButton(button)
            self.source_buttons[mode] = button
            box.addWidget(button)
        box.addStretch()
        return side

    @staticmethod
    def _field_label(text):
        label = QLabel(text)
        label.setObjectName('FieldLabel')
        return label

    @staticmethod
    def _value(text):
        """A rule the engine offers one way only (its generation, its mode): stated, not chosen."""
        label = QLabel(text)
        label.setObjectName('FieldValue')
        return label

    def _build_main(self):
        main = QWidget()
        box = QVBoxLayout(main)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.pages = QStackedWidget()
        self._page_index = {}
        for mode in self.SOURCE_ORDER:
            self._page_index[mode] = self.pages.count()
            self.pages.addWidget(getattr(self, '_build_%s_page' % mode)())
        self.preview = TeamPreview()
        box.addWidget(self.pages, 1)                 # the source's own area: what the preview leaves
        box.addWidget(self.preview)
        return main

    def _build_preset_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.search = SearchBox()
        self.search.setPlaceholderText('搜索预置队伍：名称、编号、精灵或标签')
        self.search.setAccessibleName('搜索预置队伍')
        self.combo_sort = ComboBox()
        self.combo_sort.setAccessibleName('排序')
        for key, text in self.SORT_LABELS:
            self.combo_sort.addItem(text, key)
        self.combo_sort.setMinimumWidth(130)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(self.search, 1)
        head.addWidget(self.combo_sort)
        box.addLayout(head)

        self.chip_strip = ChipStrip()
        self.chips = QButtonGroup(self)
        self.chips.setExclusive(True)
        self.tag_chips = {}
        self._chip('全部', None).setChecked(True)
        for tag in TAGS:
            self.tag_chips[tag] = self._chip(tag, tag)
        self.lbl_count = QLabel()                      # how many presets the tier has, and how many are shown
        self.lbl_count.setObjectName('PageMeta')
        tags = QHBoxLayout()
        tags.setSpacing(8)
        tags.addWidget(self.chip_strip, 1)
        tags.addWidget(self.lbl_count, 0, Qt.AlignVCenter)
        box.addLayout(tags)

        self.model = PresetModel()
        self.filter = PresetFilter()
        self.filter.setSourceModel(self.model)
        self.browser = QListView()
        self.browser.setObjectName('PresetList')
        self.browser.setModel(self.filter)
        self.browser.setItemDelegate(PresetDelegate(self.browser))
        self.browser.setUniformItemSizes(True)
        self.browser.setSelectionMode(QAbstractItemView.SingleSelection)
        self.browser.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.browser.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list_stack = QStackedLayout()
        self.list_stack.setContentsMargins(0, 0, 0, 0)
        self.list_stack.addWidget(self.browser)
        empty = QWidget()
        centre = QVBoxLayout(empty)
        centre.setContentsMargins(0, 0, 0, 0)
        centre.addStretch()
        self.lbl_empty = QLabel('没有匹配的队伍')
        self.lbl_empty.setObjectName('EmptyState')
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.btn_clear_filter = QPushButton('清空搜索和筛选')
        self.btn_clear_filter.setObjectName('GhostButton')
        centre.addWidget(self.lbl_empty)
        centre.addWidget(self.btn_clear_filter, 0, Qt.AlignHCenter)
        centre.addStretch()
        self.list_stack.addWidget(empty)
        box.addLayout(self.list_stack, 1)
        return page

    def _chip(self, text, tag):
        chip = QPushButton(text)
        chip.setObjectName('Chip')
        chip.setCheckable(True)
        chip.setProperty('tag', tag)
        chip.setVisible(tag is None)
        self.chips.addButton(chip)
        self.chip_strip.row.insertWidget(self.chip_strip.row.count() - 1, chip)
        return chip

    def _build_file_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.drop_zone = DropZone()
        self.btn_browse = self.drop_zone.btn_browse
        self.lbl_file = ElidedLabel('还没有选择文件。')
        self.lbl_file.setObjectName('FilePath')
        box.addWidget(self.drop_zone, 1)                # the page is the target: what is dropped on it is read
        box.addWidget(self.lbl_file)
        return page

    def _build_paste_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.txt_paste = QPlainTextEdit()
        self.txt_paste.setObjectName('TeamEditor')
        self.txt_paste.setPlaceholderText('把 Showdown 导出的队伍文本粘贴到这里（Ctrl+V，或用下面的按钮）')
        self.txt_paste.setMinimumHeight(96)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.lbl_paste_hint = QLabel(self._pasted_hint())
        hint = self.lbl_paste_hint
        hint.setObjectName('Hint')
        self.btn_paste = QPushButton('粘贴剪贴板')
        self.btn_paste.setObjectName('SecondaryButton')
        self.btn_clear_paste = QPushButton('清空')
        self.btn_clear_paste.setObjectName('SecondaryButton')
        row.addWidget(hint, 1)
        row.addWidget(self.btn_paste)
        row.addWidget(self.btn_clear_paste)
        box.addWidget(self.txt_paste, 1)
        box.addLayout(row)
        return page

    def _build_random_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        card = QFrame()
        card.setObjectName('InfoCard')
        body = QHBoxLayout(card)
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(14)
        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignTop)
        icon_label.setPixmap(setup_theme.icon('dice', setup_theme.t('special'), 34))
        text = QVBoxLayout()
        text.setSpacing(4)
        self.lbl_random = QLabel()
        self.lbl_random.setObjectName('InfoText')
        self.lbl_random.setWordWrap(True)
        self.lbl_random_note = QLabel(self._random_note())
        note = self.lbl_random_note
        note.setObjectName('Hint')
        note.setWordWrap(True)
        text.addWidget(self.lbl_random)
        text.addWidget(note)
        self.btn_reroll = QPushButton(' 换一套')
        self.btn_reroll.setObjectName('SecondaryButton')
        self.btn_reroll.setIcon(_icon('refresh'))
        body.addWidget(icon_label)
        body.addLayout(text, 1)
        body.addWidget(self.btn_reroll, 0, Qt.AlignVCenter)
        box.addStretch()
        box.addWidget(card)
        box.addStretch()
        return page

    def _build_footer(self):
        footer = QFrame()
        footer.setObjectName('SetupFooter')
        box = QHBoxLayout(footer)
        box.setContentsMargins(20, 8, 20, 10)
        box.setSpacing(8)
        self.lbl_rule_mode = QLabel('单打 6v6 · Lv.100')
        self.lbl_rule_mode.setObjectName('SummaryChip')
        self.lbl_rule_tier = QLabel()
        self.lbl_rule_tier.setObjectName('SummaryChip')
        for label in (self.lbl_rule_mode, self.lbl_rule_tier):
            box.addWidget(label)
        self.lbl_rule_ai = None
        if self._choose_opponent or self._embedded:
            self.lbl_rule_ai = QLabel()
            self.lbl_rule_ai.setObjectName('SummaryChip')
            box.addWidget(self.lbl_rule_ai)
        box.addStretch()
        self.btn_cancel = QPushButton('取消')
        self.btn_cancel.setObjectName('SecondaryButton')
        self.btn_start = QPushButton('开始对战  →' if self._choose_opponent or self._embedded else '确定')
        self.btn_start.setObjectName('PrimaryButton')
        # In a window Start is the default button.  As a page it is not, so that Enter starts
        # a battle only from Start itself once it has the focus (``keyPressEvent``).
        self.btn_start.setDefault(not self._embedded)
        self.btn_start.setAutoDefault(True)
        box.addWidget(self.btn_cancel)
        box.addWidget(self.btn_start)
        return footer

    def _connect(self):
        self.combo_tier.currentIndexChanged.connect(self._on_tier_change)
        self.combo_match_tier.currentIndexChanged.connect(self._on_match_tier_change)
        if self.combo_opponent is not None:
            self.combo_opponent.currentIndexChanged.connect(self._on_ai_change)
        self.sources.buttonClicked.connect(lambda button: self.choose(button.property('mode')))
        self.search.textChanged.connect(self._on_filter_changed)
        self.search.returnPressed.connect(self._focus_list)
        self.combo_sort.currentIndexChanged.connect(self._on_sort_changed)
        self.chips.buttonClicked.connect(lambda button: self.set_tag_filter(button.property('tag')))
        self.btn_clear_filter.clicked.connect(self.clear_filter)
        self.browser.selectionModel().currentRowChanged.connect(lambda current, previous: self._refresh())
        self.browser.itemDelegate().favouriteToggled.connect(self.toggle_favourite)
        for signal in (self.filter.rowsInserted, self.filter.rowsRemoved, self.filter.modelReset):
            signal.connect(self._on_rows_changed)
        self.btn_browse.clicked.connect(self._browse_file)
        self.drop_zone.browseRequested.connect(self._browse_file)
        self.drop_zone.fileDropped.connect(self.load_file)
        self.btn_paste.clicked.connect(self._paste_clipboard)
        self.btn_clear_paste.clicked.connect(self.txt_paste.clear)
        self.txt_paste.textChanged.connect(self._on_paste_changed)
        self.btn_reroll.clicked.connect(self.redraw_random)
        self.preview.cardClicked.connect(self._on_card_clicked)
        self.preview.cardHovered.connect(self._on_card_hovered)
        self.preview.issueActivated.connect(self._locate)
        self.preview.btn_copy.clicked.connect(self.copy_text)
        self.preview.btn_export.clicked.connect(self.export_text)
        self.preview.btn_favourite.clicked.connect(self.toggle_favourite)
        self.preview.btn_recheck.clicked.connect(lambda: self._refresh(force=True))
        self.btn_start.clicked.connect(self._on_ok)
        self.btn_cancel.clicked.connect(self.reject)

    # ---- what is chosen -------------------------------------------------------

    def _mode(self):
        checked = self.sources.checkedButton()
        return checked.property('mode') if checked is not None else None

    def _tier(self):
        """The tier chosen in the dialog."""
        return self.combo_tier.currentData()

    # what the lobby's quick area reads to show the set-up as this dialog has it

    def tier(self):
        return self._tier()

    def source(self):
        """Where the team comes from: 'preset', 'file', 'paste' or 'random'."""
        return self._mode()

    def ai_level(self):
        """The opponent's level chosen; ``None`` when no opponent is on offer."""
        if self.combo_opponent is None or not self._opponent_shown:
            return None
        return self.combo_opponent.currentData()

    @property
    def file_path(self):
        """The file the team was imported from, or ``None``."""
        return self._file_path

    def pasted_text(self):
        """The text of the paste editor."""
        return self.txt_paste.toPlainText()

    def preset_label(self, tid):
        """``#003 Mawile Magearna HO``: the number of a preset and the name the browser shows
        for it (the number alone when its file name gives none)."""
        tid = int(tid)
        preset = self._preset_of(tid)
        return '#%03d' % tid + (' ' + preset.label if preset is not None and preset.name else '')

    def match_tier(self):
        """Online matchmaking tier selected in this dialog, or ``None`` when not in online mode."""
        if not self._match_tier_shown:
            return None
        return self.combo_match_tier.currentData()

    def _sync_match_tiers(self):
        """Populate and show/hide the online matchmaking tier selector for ``self._tier()`` (pending issue 89).
        Lower tiers than the team's own tier are disabled so higher-tier teams cannot enter them."""
        shown = self._online and not self._opponent_shown
        self._match_tier_shown = shown
        for widget in (self.lbl_match_tier, self.combo_match_tier):
            widget.setVisible(shown)
        team_tier = self._tier()
        prev = self._explicit_match_tier
        wanted = prev if (prev in TIERS and can_play_in_tier(team_tier, prev)) else team_tier
        if wanted != prev:
            self._explicit_match_tier = None
        model = QStandardItemModel(self.combo_match_tier)
        for name in TIERS:
            allowed = can_play_in_tier(team_tier, name)
            label = TIER_LABELS[name] if allowed else '%s（不可低于队伍分级）' % TIER_LABELS[name]
            item = QStandardItem(label)
            item.setData(name, Qt.UserRole)
            if not allowed:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            model.appendRow(item)
        self.combo_match_tier.blockSignals(True)
        self.combo_match_tier.setModel(model)
        idx = self.combo_match_tier.findData(wanted)
        if idx >= 0:
            self.combo_match_tier.setCurrentIndex(idx)
        self.combo_match_tier.blockSignals(False)
        self._update_match_warn()
        if self.lbl_tier_note is not None and not self._locked_tier:
            if shown:
                self.lbl_tier_note.setText('联机按匹配分级配对：低分级队伍可越级挑战高分级，高分级不可降级。')
            else:
                self.lbl_tier_note.setText('预置队伍、随机队伍和电脑对手的队伍都来自这个分级。')

    def _update_match_warn(self):
        if not self._match_tier_shown:
            self.lbl_match_warn.setText('')
            self.lbl_match_warn.setVisible(False)
            return
        notice = tier_mismatch_notice_zh(self._tier(), self.combo_match_tier.currentData())
        self.lbl_match_warn.setText(notice)
        self.lbl_match_warn.setVisible(bool(notice))

    def _on_match_tier_change(self, *args):
        if self._building:
            return
        team_tier = self._tier()
        chosen = self.combo_match_tier.currentData()
        self._explicit_match_tier = chosen if (chosen in TIERS and chosen != team_tier and can_play_in_tier(team_tier, chosen)) else None
        self._update_match_warn()
        self._update_summary()
        self.changed.emit()

    def show_opponent(self, shown):
        """Whether the 'AI 对手' part is on offer: against the computer it is, online (the
        server pairs the players and the opponent's team is not seen) it is not.  A dialog in
        a window was built for one or the other; in a page the lobby's mode decides."""
        shown = bool(shown)
        if self.combo_opponent is None or shown == self._opponent_shown:
            return
        self._opponent_shown = shown
        for widget in (self.lbl_ai_section, self.combo_opponent, self.lbl_ai_note, self.lbl_rule_ai):
            widget.setVisible(shown)
        self._sync_match_tiers()
        self._update_summary()
        self.lbl_paste_hint.setText(self._pasted_hint())
        self.lbl_random_note.setText(self._random_note())
        self.btn_start.setText(self._start_text())
        self.changed.emit()

    def _pasted_hint(self):
        return '粘贴的文本会留到下一次打开。' if self._opponent_shown else '联机时队伍会原样发给服务器。'

    def _random_note(self):
        if self._opponent_shown:
            return '开局用的就是预览里的这一套；对手的队伍同样从这个分级里随机抽。'
        return '同一台机器上的对局用的就是预览里的这一套；联机时服务器按这一局的分级另抽一套，不一定是这一套。'

    def _start_text(self):
        """What Start says: online the battle is not started here but waited for on the server."""
        if not self._embedded:
            return '开始对战  →' if self._choose_opponent else '确定'
        return '开始对战  →' if self._opponent_shown else '进入联机  →'


    def choose(self, mode):
        """Show the page of ``mode`` ('file', 'paste', 'preset' or 'random')."""
        if mode not in self.MODES:
            raise ValueError('no such source: %r' % (mode,))
        self.source_buttons[mode].setChecked(True)
        self.pages.setCurrentIndex(self._page_index[mode])
        if not self._building:
            self._hide_detail()
            self._refresh()
            self._update_actions()

    def select_preset(self, tid):
        """Make preset ``tid`` the current row of the browser (when the filter shows it)."""
        row = None
        if tid is not None:
            ids = self.filter.ids()
            tid = int(tid)
            row = ids.index(tid) if tid in ids else None
        index = self.filter.index(row, 0) if row is not None else QModelIndex()
        self.browser.setCurrentIndex(index)
        if row is not None:
            self.browser.scrollTo(index, QAbstractItemView.EnsureVisible)

    def selected_preset(self):
        """The id of the preset on the browser's current row, or ``None``."""
        preset = self.filter.preset_at(self.browser.currentIndex())
        return preset.tid if preset is not None else None

    def presets_shown(self):
        """The ids on the browser's rows, in their order."""
        return self.filter.ids()

    def set_tag_filter(self, tag):
        """Show only the presets with the tag ``tag``, all of them with ``None``."""
        self._tag = tag
        for chip in self.chips.buttons():
            chip.setChecked(chip.property('tag') == tag)
        self.filter.set_tag(tag)

    def clear_filter(self):
        """Show all the presets again."""
        self.set_tag_filter(None)
        self.search.clear()

    def load_file(self, path):
        """Make the file ``path`` the team (dropped on the page or browsed for)."""
        self._file_path = path
        self.lbl_file.setText(path)
        self._refresh(force=True)

    def redraw_random(self):
        """Draw another random team of the tier."""
        self._random_id = None
        self._refresh(force=True)

    def favourite_ids(self):
        return sorted(self._favourites)

    def recent_ids(self):
        return list(self._recent)

    # ---- the list of presets --------------------------------------------------

    def _fill_presets(self, keep=None):
        """List the presets of the chosen tier.  The current one is ``keep`` when it is one of
        them, else the one used lately among them, else the first."""
        self._preset_ids = list_preset_team_ids(self._tier())
        self.model.set_presets(load_presets(self._preset_ids))
        target = keep if keep in self._preset_ids else next(
            (tid for tid in self._recent if tid in self._preset_ids), None)
        if target is None:
            target = self._preset_ids[0] if self._preset_ids else None
        self.select_preset(target)
        self._update_tag_chips()
        self._update_count()

    def _update_tag_chips(self):
        """Only the tags that a preset of the tier has are offered; a filter that no longer
        can match anything is dropped."""
        present = set()
        for preset in self.model.presets:
            present.update(preset.tags)
        for tag, chip in self.tag_chips.items():
            chip.setVisible(tag in present)
        if self._tag is not None and self._tag not in present:
            self.set_tag_filter(None)

    def _update_count(self):
        total, shown = len(self.model.presets), self.filter.rowCount()
        self.lbl_count.setText('%d 套' % total if shown == total else '%d / %d 套' % (shown, total))
        self.list_stack.setCurrentIndex(0 if shown else 1)
        self.lbl_empty.setText('没有匹配的队伍' if total else '这个分级没有预置队伍')

    def _on_filter_changed(self, *args):
        self.filter.set_query(self.search.text())
        self._on_rows_changed()

    def _on_rows_changed(self, *args):
        """The rows changed shape (filtered, sorted, refilled): a row is current whenever
        there is one, and what is shown follows the current row."""
        if not self.browser.currentIndex().isValid() and self.filter.rowCount():
            self.browser.setCurrentIndex(self.filter.index(0, 0))
        self._update_count()
        self._refresh()
        if self._check.status == STATUS_EMPTY:       # why nothing is shown may have changed with the rows
            self._show_status()

    def _on_paste_changed(self):
        """The text of the editor: the team shown when the editor is the source, and on the
        lobby's menu of teams whenever there is any of it."""
        self._refresh()
        self.changed.emit()

    def _on_sort_changed(self, *args):
        self.filter.set_order(self.combo_sort.currentData())
        self._on_rows_changed()

    def _focus_list(self):
        """Return in the search field: on to what was found."""
        if not self.browser.currentIndex().isValid() and self.filter.rowCount():
            self.browser.setCurrentIndex(self.filter.index(0, 0))
        self.browser.setFocus()

    def _preset_of(self, tid):
        for preset in self.model.presets:
            if preset.tid == tid:
                return preset
        return None

    def toggle_favourite(self, tid=None):
        """Mark preset ``tid`` (the one the team shown is, without it) a favourite, or unmark it."""
        tid = self.shown_preset() if tid is None else int(tid)
        if tid is None:
            return
        if tid in self._favourites:
            self._favourites.discard(tid)
        else:
            self._favourites.add(tid)
        self.model.set_favourites(self._favourites)
        self._settings.setValue('browser/favourites', sorted(self._favourites))
        self._settings.sync()
        self._signature = self._settings_signature()
        self._update_actions()
        self.changed.emit()

    # ---- the tier and the opponent --------------------------------------------

    def _on_tier_change(self, *args):
        """Another tier: its presets are listed, the preset chosen so far kept when it is one
        of them (and said when it is not), and the team shown follows."""
        before = self.selected_preset()
        self._explicit_match_tier = None
        self._fill_presets(keep=before)
        self._sync_match_tiers()
        self._update_summary()
        self._refresh()
        if before is not None and before not in self._preset_ids:
            now = self.selected_preset()
            self.preview.say('分级改成了 %s：原先选的 #%03d 不在其中%s。' % (
                TIER_LABELS[self._tier()], before,
                '，已换选 #%03d' % now if now is not None else ''), 'warn')
        self.changed.emit()

    def _on_ai_change(self, *args):
        self._update_ai_note()
        self._update_summary()
        self.changed.emit()

    def _update_ai_note(self):
        if self.combo_opponent is None:
            return
        level = self.combo_opponent.currentData()
        self.lbl_ai_note.setText(AI_LEVEL_NOTES.get(level, ''))

    def _update_summary(self):
        tier_name = self._tier()
        tier = TIER_LABELS[tier_name]
        match = self.match_tier()
        if match in TIERS and match != tier_name:
            self.lbl_rule_tier.setText('分级 %s → 匹配 %s' % (tier, TIER_LABELS[match]))
        else:
            self.lbl_rule_tier.setText('分级 %s' % tier)
        self.lbl_random.setText('从 %s 的 %d 套预置队伍里随机抽一套' % (tier, len(self._preset_ids)) if self._preset_ids
                                else '这个分级没有预置队伍，抽不出随机队伍')
        if self.lbl_rule_ai is not None:
            self.lbl_rule_ai.setText('对手 %s' % AI_LEVEL_NAMES.get(self.combo_opponent.currentData(), ''))

    # ---- the team and its check -----------------------------------------------

    def _random_preset(self):
        """The id of the random team: drawn once for the tier the dialog is on, again by
        ``redraw_random`` and when the tier changes."""
        if self._random_tier != self._tier():
            self._random_tier, self._random_id = self._tier(), None
        if self._random_id is None:
            ids = list_preset_team_ids(self._tier())
            self._random_id = random.choice(ids) if ids else None
        return self._random_id

    def _preset_text(self, tid):
        """``(text, title, read error)`` of preset ``tid``."""
        preset = self._preset_of(tid)
        title = '#%03d' % tid + (' · ' + preset.label if preset is not None else '')
        try:
            return _read_text(preset_team_path(tid)), title, None
        except (OSError, TeamParseError) as e:
            return None, title, '读取失败: %s' % e

    def _team_text(self):
        """``(text, title, read error)`` of the team the source points at: no text while
        nothing is chosen, a read error when what was chosen cannot be read."""
        mode = self._mode()
        if mode == 'preset':
            tid = self.selected_preset()
            return (None, '', None) if tid is None else self._preset_text(tid)
        if mode == 'random':
            tid = self._random_preset()
            return (None, '', None) if tid is None else self._preset_text(tid)
        if mode == 'file':
            if not self._file_path:
                return None, '', None
            try:
                return _read_text(self._file_path), os.path.basename(self._file_path), None
            except OSError as e:
                return None, os.path.basename(self._file_path), '读取失败: %s' % e
        return self.txt_paste.toPlainText(), '粘贴的队伍', None

    @property
    def check(self) -> TeamCheck:
        """The check of the team shown."""
        return self._check

    def can_start(self) -> bool:
        """Whether a battle may start from the team shown: it was checked and nothing is
        wrong with it."""
        return self._check.status == STATUS_VALID

    def can_submit(self) -> bool:
        """Whether Start would hand out a set-up now: a battle may start, and the one set-up
        this dialog gives was not taken yet (``rearm`` gives it again)."""
        return self._setup is None and self.can_start()

    def _refresh(self, force=False, *args):
        """Check the team the source points at and show it: the one place the dialog does.
        The same text is not checked twice unless ``force``.  Each check is numbered
        (``revision``), so one that was made for another team is never taken for this one."""
        text, title, read_error = self._team_text()
        key = (self._mode(), text, read_error)
        if not force and key == self._check_key:
            return
        self._check_key = key
        self._hide_detail()
        self._revision += 1
        if read_error is not None:
            self._check = unreadable_check(read_error, self._revision)
        else:
            self._check = check_team(text, self._revision)
        self._heads = sheet_heads(text) if self._check.built else []
        self.preview.show_check(self._check, title, self._heads)
        self._show_status()
        self._update_actions()
        self.preview.say('')
        self.changed.emit()

    def status_text(self):
        """What the status line says."""
        return self.preview.lbl_status.text()

    def _invalid_title(self):
        check = self._check
        codes = [issue.code for issue in check.issues]
        unreadable = codes.count('parse')
        if 'read' in codes:
            return '读取失败'
        if 'count' in codes:
            return '队伍不完整 · 读到 %d 只%s' % (check.built, '，其中 %d 只无法解析' % unreadable if unreadable else '')
        if unreadable == len(codes):
            return '解析失败' if check.built == 0 else '%d 只无法解析' % unreadable
        return '队伍不合法 · %d 处问题' % len(check.issues)

    def _show_status(self):
        check, mode = self._check, self._mode()
        count = '' if check.status == STATUS_EMPTY else '%d / 6' % check.built
        if check.status == STATUS_EMPTY:
            hint = EMPTY_HINTS[mode]
            if mode == 'preset':                     # a tier without presets, a filter that matches none, or no row chosen
                hint = self.lbl_empty.text() if not self.filter.rowCount() else hint
            self.preview.set_status('empty', hint, count=count)
        elif check.status == 'unchecked':
            self.preview.set_status('unchecked', '无法校验', note=check.reason, count=count)
        elif check.status == STATUS_INVALID:
            self.preview.set_status('invalid', self._invalid_title(), note=check.issues[0].message, count=count)
        else:
            note = CHECK_SCOPE
            if mode == 'random':
                note = '随机抽取自 %s 的 %d 套预置队伍。%s' % (TIER_LABELS[self._tier()], len(self._preset_ids), CHECK_SCOPE)
            self.preview.set_status('valid', '队伍完整 · 数据检查通过', note=note, count=count)

    def shown_preset(self):
        """The id of the preset the team shown is, when it is one (the browser's row, or the
        random draw), else ``None``."""
        if self._mode() == 'preset':
            return self.selected_preset()
        if self._mode() == 'random':
            return self._random_preset()
        return None

    def _update_actions(self):
        self.btn_start.setEnabled(self.can_submit())
        has_team = self._check.status != STATUS_EMPTY
        self.preview.btn_copy.setEnabled(has_team)
        self.preview.btn_export.setEnabled(has_team)
        tid = self.shown_preset()
        favourite = tid is not None and tid in self._favourites
        self.preview.btn_favourite.setEnabled(tid is not None)
        self.preview.btn_favourite.setText(' 已收藏' if favourite else ' 收藏')
        self.preview.btn_favourite.setIcon(_icon('star' if favourite else 'star_outline',
                                                 setup_theme.t('warning') if favourite else None))

    # ---- the detail of one Pokémon --------------------------------------------

    def _detail_bounds(self):
        """Between the head and the footer; a page has no head of its own, so from its top edge."""
        header, footer = self.header.geometry(), self.footer.geometry()
        top = 0 if self._embedded else header.bottom() + 1
        return QRect(8, top + 8, max(self.width() - 16, 1), max(footer.top() - top - 16, 1))

    def _show_detail(self, slot, pinned):
        """Show the set of the Pokémon in ``slot``: kept there by a click (``pinned``), or
        while the pointer is on its card."""
        if slot >= len(self._check.sets) or self._check.sets[slot][0] is None:
            return False
        pkm = self._check.sets[slot][0]
        written, mark = self._heads[slot] if slot < len(self._heads) else (None, None)
        self.detail.pinned = pinned
        self.detail.show_pokemon(slot, pkm, self._check.problems_at(slot), written, mark)
        card = self.preview.card(slot)
        area = QRect(card.mapTo(self, QPoint(0, 0)), card.size())
        if not self.detail.present(area, self._detail_bounds(), may_cover=pinned):
            self.detail.pinned = False
            return False
        for other, widget in enumerate(self.preview.cards):
            widget.set_active(other == slot)
        QApplication.instance().installEventFilter(self)      # for the pointer leaving the set again
        return True

    def _hide_detail(self):
        if QApplication.instance() is not None:
            QApplication.instance().removeEventFilter(self)
        if self.detail.pinned or self.detail.isVisible():
            self.detail.dismiss()
            for widget in self.preview.cards:
                widget.set_active(False)

    def _on_hover_timeout(self):
        if self._hover_slot is not None and not self.detail.pinned:
            self._show_detail(self._hover_slot, pinned=False)

    def _hide_hovered_detail(self):
        """The pointer left the card whose set is shown: the set goes, unless the pointer
        has moved on to it."""
        if self.detail.isVisible() and not self.detail.pinned and not self.detail.underMouse():
            self._hide_detail()

    def _on_card_hovered(self, slot, entered):
        if entered:
            self._leave_timer.stop()
            was_other = self.detail.isVisible() and self.detail.slot != slot
            self._hover_slot = slot
            if not self.detail.pinned:
                if was_other:                           # from one card to the next: that set at once
                    self._show_detail(slot, pinned=False)
                else:
                    self._hover_timer.start(self.HOVER_DELAY)
        else:
            if self._hover_slot == slot:
                self._hover_slot = None
                self._hover_timer.stop()
            if self.detail.slot == slot and self.detail.isVisible() and not self.detail.pinned:
                self._leave_timer.start(self.LEAVE_DELAY)

    def _on_card_clicked(self, slot):
        self._hover_timer.stop()
        self._leave_timer.stop()
        if self._closed_slot == slot:                   # the press of this click closed it (``eventFilter``)
            self._closed_slot = None
            return
        if self.detail.pinned and self.detail.slot == slot and self.detail.isVisible():
            self._hide_detail()
            return
        self._show_detail(slot, pinned=True)

    def _locate(self, issue):
        """An issue was clicked: show the Pokémon it is about, with what is wrong beside it."""
        if issue.slot is None or issue.slot >= 6:
            return
        if self._check.sets[issue.slot][0] is None:
            self.preview.card(issue.slot).setFocus()
            return
        self._show_detail(issue.slot, pinned=True)

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.detail and not self.detail.pinned:
            if kind == QEvent.Leave:
                self._leave_timer.start(self.LEAVE_DELAY)       # off the set, shown while hovering: it goes
        elif kind == QEvent.MouseButtonPress and self.detail.pinned \
                and not self.detail.isAncestorOf(watched):
            # a press anywhere else lets the set go.  On its own card, that is the press of a
            # click that means "close", not one that asks for the set again (``_on_card_clicked``).
            self._closed_slot = self.detail.slot if watched is self.preview.card(self.detail.slot) else None
            self._hide_detail()
        return False

    def keyPressEvent(self, event):
        """Escape closes the set of a Pokémon shown over the cards.  As a page of the lobby
        Enter and Escape never go on to ``QDialog``: there they press the default button and
        hide the page (``reject``).  Enter reaches this dialog only because the widget that
        had the focus did not want it: a button that has the focus presses itself, and that
        is the Start button when it is the one focused."""
        if event.key() == Qt.Key_Escape and self.detail.isVisible():
            self._hide_detail()
            event.accept()
            return
        if self._embedded and event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            event.accept()
            return
        super().keyPressEvent(event)

    # ---- the actions on the team ----------------------------------------------

    def copy_text(self):
        """Put the Showdown text of the team shown on the clipboard."""
        if self._check.text:
            QApplication.clipboard().setText(self._check.text)
            self.preview.say('已复制队伍的 Showdown 文本')

    def export_text(self):
        """Save the Showdown text of the team shown to a file."""
        if not self._check.text:
            return
        path, _ = QFileDialog.getSaveFileName(self, '导出队伍', self._export_name(), 'Text (*.txt);;All (*.*)')
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(self._check.text)
        except OSError as e:
            self.preview.say('导出失败: %s' % e, 'danger')
            return
        self.preview.say('已导出到 %s' % path)

    def _export_name(self):
        mode = self._mode()
        if mode in ('preset', 'random') and self.shown_preset() is not None:
            preset = self._preset_of(self.shown_preset())
            return preset.file if preset is not None else 'team.txt'
        if mode == 'file' and self._file_path:
            return os.path.basename(self._file_path)
        return 'team.txt'

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '选择队伍文件',
            os.path.dirname(self._file_path) if self._file_path else team_base_dir(),
            'Text (*.txt);;All (*.*)'
        )
        if path:
            self.load_file(path)

    def _paste_clipboard(self):
        text = QApplication.clipboard().text()
        if text.strip():
            self.txt_paste.setPlainText(text)

    # ---- accepting ------------------------------------------------------------

    def _on_ok(self):
        """Accept with the team checked last (nothing is read again), when a battle may
        start from it.  Pressed again it does nothing: one dialog, one setup."""
        if self._setup is not None or not self.can_start():
            return
        mode, tier = self._mode(), self._tier()
        if mode == 'preset':
            team = TeamChoice(mode='preset', preset_id=int(self.shown_preset()), tier=tier)
        elif mode == 'random':
            team = TeamChoice(mode='random', preset_id=self.shown_preset(), tier=tier)   # drawn, and shown
        else:
            team = TeamChoice(mode='text', showdown_text=self._check.text, tier=tier)
        chosen_match = self.match_tier()
        if chosen_match in TIERS and chosen_match != team.effective_team_tier():
            team = team.with_match_tier(chosen_match)
        level = self.ai_level()
        self._setup = BattleSetup(team=team, ai_level=level)
        self._remember(mode, team, level)
        self.btn_start.setEnabled(False)
        if self._embedded:
            self.started.emit(self._setup)      # the page stays: the lobby starts the battle
        else:
            self.accept()

    def submit(self) -> bool:
        """What Start does: hand out the set-up of the team shown.  ``False`` when a battle
        may not start from it, or when this dialog's one set-up was taken already.  The
        lobby's own Start button calls it; in a window this is pressing Start."""
        if not self.can_submit():
            return False
        self._on_ok()
        return True

    def rearm(self):
        """Let the dialog hand out a set-up again: the battle started from the last one is
        over and the lobby is back."""
        self._setup = None
        self._update_actions()

    def get_setup(self) -> BattleSetup:
        """What was chosen when the dialog was accepted; ``None`` if it was not."""
        return self._setup

    def get_choice(self) -> TeamChoice:
        """The team of ``get_setup()``, for callers that only need the team."""
        setup = self.get_setup()
        return setup.team if setup is not None else None

    def done(self, result):
        self._hover_timer.stop()
        self._leave_timer.stop()
        self._hide_detail()
        super().done(result)

    # ---- the last choice ------------------------------------------------------

    def _remember(self, mode, team, level):
        """Keep where the team came from (``mode`` is the dialog's: a file and pasted
        text are both a 'text' team to the engine, but come back as what was used)."""
        s = self._settings
        s.setValue('team/mode', mode)
        s.setValue('team/tier', team.tier or '')
        shown = self.selected_preset()             # what the browser has on its current row, kept for the next time
        s.setValue('team/preset', shown if shown is not None else '')
        s.setValue('team/file', self._file_path or '')
        s.setValue('team/pasted', self.txt_paste.toPlainText())
        if level is not None:
            s.setValue('opponent/level', level)
        if mode == 'preset' and team.preset_id is not None:
            self._recent = [team.preset_id] + [tid for tid in self._recent if tid != team.preset_id]
            del self._recent[self.RECENT_KEPT:]
            s.setValue('browser/recent', self._recent)
        s.sync()
        self._signature = self._settings_signature()

    def _settings_signature(self):
        """What the settings hold for the keys of ``REMEMBERED``, to tell whether another
        dialog changed them since this one last read or wrote them."""
        return tuple(self._settings.value(key, None) for key in self.REMEMBERED)

    def reload_settings(self):
        """Read the settings again: the dialog the battle window opens for a rematch keeps its
        choice where this one reads it, so the lobby's page may be behind when the lobby is
        back.  Nothing is done while they are as this dialog last read or wrote them; then the
        choice is restored as it was when the dialog was built, the search and the tag cleared
        (they could hide the team that was kept), the team drawn at random kept.  Returns
        whether the dialog was made over."""
        self._settings.sync()
        signature = self._settings_signature()
        if signature == self._signature:
            return False
        self._signature = signature
        building, self._building = self._building, True
        changed_by_restore = [self.combo_tier, self.combo_sort, self.txt_paste]
        if self.combo_opponent is not None:
            changed_by_restore.append(self.combo_opponent)
        for widget in changed_by_restore:
            widget.blockSignals(True)          # the restore sets everything itself
        try:
            self._hide_detail()
            self.clear_filter()
            self._explicit_match_tier = None
            self._restore()
        finally:
            for widget in changed_by_restore:
                widget.blockSignals(False)
            self._building = building
        self._sync_match_tiers()
        self._update_summary()
        self._refresh(force=True)
        self._update_actions()
        self.changed.emit()
        return True

    def _restore(self):
        """The last choice from the settings.  Made to be made again (``reload_settings``):
        what is not kept there any more is taken off the dialog."""
        s = self._settings
        # the tier comes first: the presets on offer depend on it
        try:
            tid = int(s.value('team/preset', '', type=str))
        except ValueError:
            tid = None
        last_tier = s.value('team/tier', '', type=str)
        if last_tier not in TIERS and tid is not None:
            last_tier = preset_tier(tid)          # settings from before there were tiers: the last preset's
        index = self.combo_tier.findData(last_tier)
        self.combo_tier.setCurrentIndex(index if index >= 0 else 0)
        if self._locked_tier is not None:
            # the tier of this game was decided before the dialog opened: shown, and kept
            self.combo_tier.setCurrentIndex(max(self.combo_tier.findData(self._locked_tier), 0))
            self.combo_tier.setEnabled(False)
            self.lbl_tier_note.setText('这一局的分级已经定下：双方的队伍都从这个分级里出。')

        self._favourites = set(_read_ids(s, 'browser/favourites'))
        self._recent = _read_ids(s, 'browser/recent')
        self.model.set_favourites(self._favourites)
        self.model.set_recent(self._recent)
        self.combo_sort.setCurrentIndex(max(self.combo_sort.findData(s.value('browser/sort', 'default', type=str)), 0))
        self._fill_presets(keep=tid)

        last = s.value('team/mode', '', type=str)
        if last not in self.MODES:
            last = 'preset' if self._preset_ids else 'random'

        path = s.value('team/file', '', type=str)
        self._file_path = path if path and os.path.isfile(path) else None
        self.lbl_file.setText(self._file_path if self._file_path is not None else '还没有选择文件。')

        pasted = s.value('team/pasted', '', type=str)
        if pasted:
            self.txt_paste.setPlainText(pasted)
        else:
            self.txt_paste.clear()

        if self.combo_opponent is not None:
            level = s.value('opponent/level', '', type=str)
            index = self.combo_opponent.findData(level)
            if index < 0:
                index = self.combo_opponent.findData('genius')
            self.combo_opponent.setCurrentIndex(max(index, 0))

        self.choose(last)
        self._update_summary()
        self._update_ai_note()

    # ---- where it opens -------------------------------------------------------

    def _place(self):
        """The design's size, 1080 × 760, on a screen that has room for it: never more than
        the screen has, and never less than 900 × 640 where it does."""
        if self._embedded:
            # A page: the lobby gives it what its main area has, and scrolls when that is
            # less than the design's least size, whatever the screen
            self.setMinimumSize(*self.MINIMUM_SIZE)
            self.resize(*self.DEFAULT_SIZE)
            return
        room_width, room_height = screen_room()
        room_width, room_height = room_width - 24, room_height - 48
        minimum = (min(self.MINIMUM_SIZE[0], room_width), min(self.MINIMUM_SIZE[1], room_height))
        self.setMinimumSize(*minimum)
        self.resize(max(min(self.DEFAULT_SIZE[0], room_width), minimum[0]),
                    max(min(self.DEFAULT_SIZE[1], room_height), minimum[1]))

    def _initial_focus(self):
        mode = self._mode()
        if mode == 'preset':
            target = self.browser if self.filter.rowCount() else self.search
        elif mode == 'paste':
            target = self.txt_paste
        elif mode == 'file':
            target = self.btn_browse
        else:
            target = self.btn_reroll
        target.setFocus()
