# -*- coding: utf-8 -*-
"""The lobby: the window the desktop client opens with.

It is a thin layer over three things that exist and are not rewritten here
(docs/LOBBY.md):

* the set-up of a battle: ``TeamSelectionDialog`` embedded as the page 对战中心 (the battle
  centre).  It holds the one copy of the configuration (the tier, where the team comes from, the team, the
  opponent's level) and runs the check of the team.  The quick area of the sidebar is only a
  view on it: what is chosen there is written into the dialog, and it is redrawn whenever the
  dialog says it changed;
* the battle window, ``Client_UI``, as it is, on the page of the battle in the main area
  (``embedded=True``): the lobby stays -- its sidebar, its other pages -- while a battle or the
  replay is on, and the cross on the row of the navigation that stands for that page closes the
  window.  A battle that is over does not keep another from being started over it
  (``battle_is_over``);
* the entries of ``main.client``: ``Client.start_local_battle`` (against the computer),
  ``Client.connect_to_server`` (online: the battle window connects with the lobby's team once
  the login was given) and the replay window.
"""
import os
import platform

from PyQt5.QtCore import QSettings, QPointF, QRect, QRectF, QSize, Qt, qVersion, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap, QStandardItem,
                         QStandardItemModel)
from PyQt5.QtNetwork import QTcpSocket
from PyQt5.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea,
                             QSizePolicy, QStackedWidget, QStyledItemDelegate, QVBoxLayout, QWidget)

from lib.read_team import TIERS, TIER_LABELS, list_preset_team_ids, preset_tier
from main import client_ui, setup_theme, team_art, team_selection
from main.client import Client
from main.client_ui import Client_UI
from main.login_diag import LoginDialog
from main.setup_widgets import ComboBox
from main.team_preview import STATUS_EMPTY, STATUS_VALID
from main.team_selection import AI_LEVEL_NAMES, TeamSelectionDialog

DEFAULT_SIZE = (1440, 900)
MINIMUM_SIZE = (1024, 640)                # the battle centre's page (900) beside an icon bar, the margins and the gap
SIDEBAR_WIDTH, RAIL_WIDTH = 248, 64       # the sidebar, and folded into an icon bar
HEADER_HEIGHT, STATUS_HEIGHT, PAGE_HEAD_HEIGHT = 64, 36, 56
QWIDGETSIZE_MAX = 16777215

PAGES = {'home': ('大厅', 'LOBBY'), 'center': ('对战中心', 'BATTLE CENTER'), 'battle': ('对战', 'BATTLE')}   # page: (name, small caption)
MODES = {'pve': '人机 PVE', 'pvp': '联机 PVP'}                # against the computer, online
START_TEXT = {'pve': '开始对战', 'pvp': '进入联机'}             # the Start of the quick area
LAUNCH_STATES = ('idle', 'starting', 'in_battle', 'failed')   # a battle: not being started, being started, on, could not be
MODE_TIPS = {
    'pve': '对手是电脑：强度在对战中心里选',
    'pvp': '登录以后由服务器配对：对手的队伍看不到，也没有对手强度',
}

TEAM_ROLE = Qt.UserRole + 1               # a row of the quick area's team menu: ``(kind, preset id)``; none for a group's name


def asset_fact():
    """``(text, fine)``: whether the art assets are where the battle window looks for them
    (``resource/assets/pkm``)."""
    if os.path.isdir(team_art.SPRITE_DIR):
        return '素材已就绪', True
    return '缺少素材（resource/assets）：git submodule update --init resource/assets', False


def preset_fact():
    """How many preset teams there are in each tier.  When ``team/`` cannot be read that is
    what it says: never ``0`` teams, which would be a count."""
    try:
        counts = [len(list_preset_team_ids(tier)) for tier in TIERS]
    except OSError:
        return '读不到预置队伍'
    if not any(counts):
        return '读不到预置队伍'
    return '预置队伍 %d：%s' % (sum(counts), ' · '.join('%s %d' % (TIER_LABELS[tier], count) for tier, count in zip(TIERS, counts)))


def _repolish(widget):
    """Take a dynamic property the style sheet selects on (``[rail="true"]``) into account."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _dot(colour, size=8):
    """A round mark for the status bar."""
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    pixmap.setDevicePixelRatio(2.0)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(colour))
    painter.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    painter.end()
    return pixmap


def _with_alpha(hex_color, alpha):
    colour = QColor(hex_color)
    colour.setAlphaF(alpha)
    return colour


class BattleWindow(Client_UI):
    """The battle window opened from the lobby: the window as it is, on the lobby's page of the
    battle (``embedded=True``), with two things added.  When it closes -- the cross on the row of
    the navigation, or the lobby closing -- the lobby is told at once, inside the close event.
    And a connection to the game server that is still being made is given up when the window
    closes: the window's own shutdown only ends one that is made; the lobby stays on, so that one
    would have logged in with nobody looking."""

    closing = pyqtSignal(object)          # this window, as it closes
    over = pyqtSignal(object)             # this window, once its battle is over (``update`` says so)

    def update(self, state, action_required=None):
        was_over = self._battle_over
        super().update(state, action_required)
        if self._battle_over and not was_over:
            self.over.emit(self)           # the lobby lets its set-up be handed out again (LobbyWindow._battle_gone_over)

    def closeEvent(self, event):
        # Before the base class, which stops the battle and joins its thread: the lobby is
        # to be back before that.
        self.closing.emit(self)
        socket = self.client.socket
        if socket.state() in (QTcpSocket.HostLookupState, QTcpSocket.ConnectingState):
            socket.abort()
        super().closeEvent(event)


class _IconButton(QPushButton):
    """A button with one of the theme's drawn icons before its text, or alone when the
    button is on the icon bar.  The icon takes the button's colour: white on a row that is
    on, the text's when the pointer is over it, muted otherwise."""

    ICON, ICON_X = 18, 12
    REST = 'muted'                       # the token of the icon at rest

    def __init__(self, kind, text='', parent=None):
        super().__init__(text, parent)
        self.kind, self._text = kind, text
        self.rail = False

    def set_rail(self, rail):
        """``True``: the icon alone, centred (the sidebar is folded); ``False``: icon and text."""
        rail = bool(rail)
        if rail == self.rail:
            return
        self.rail = rail
        self.setProperty('rail', rail)
        self.setText('' if rail else self._text)
        _repolish(self)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        x = (self.width() - self.ICON) // 2 if self.rail else self.ICON_X
        y = (self.height() - self.ICON) // 2
        painter.translate(x, y)
        setup_theme.draw_icon(painter, self.kind, self._colour(), float(self.ICON))

    def _colour(self):
        if self.isChecked():
            return '#FFFFFF'
        return setup_theme.t('text') if self.underMouse() else setup_theme.t(self.REST)


class NavItem(_IconButton):
    """A row of the navigation.  ``page`` is the page of the main area it shows; ``None`` for
    the replay, which shows the replay window on the page of the battle.  Checkable, so that the
    row of the page on is marked; on the icon bar it is the icon alone, 40 × 40.

    ``closable``: the row has a cross (``setup_theme``'s ``cross``) at its right end that closes
    what the page holds (``closeClicked``): on the row of the battle always, on the replay's while
    its page is the one on (``only_when_checked``).  On the icon bar the cross is a small mark in
    the top right corner of the row.  The property ``cross`` says which, for the style sheet of the
    lobby, which keeps the words off the cross's room."""

    CLOSE_ROOM = (24, 6)             # the cross's room: its width, and the space between it and the row's edge

    closeClicked = pyqtSignal()

    def __init__(self, page, text, parent=None, closable=False, only_when_checked=False):
        super().__init__({'home': 'home', 'center': 'battle', 'battle': 'battle', None: 'replay'}[page], text, parent)
        self.page = page
        self.closable, self.only_when_checked = bool(closable), bool(only_when_checked)
        self._over_cross = self._press_cross = False
        self.setProperty('cross', 'always' if closable and not only_when_checked else 'checked' if closable else '')
        self.setObjectName('NavButton')
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)     # a row as wide as the sidebar
        self.setCheckable(True)               # the replay's row is marked too, while the replay is on the page
        if self.closable:
            self.setMouseTracking(True)       # the cross is lit while the pointer is on it

    def set_rail(self, rail):
        super().set_rail(rail)
        if rail:
            self.setFixedWidth(40)
        else:
            self.setMinimumWidth(0)
            self.setMaximumWidth(QWIDGETSIZE_MAX)

    # ---- the cross -------------------------------------------------------------------------------

    def _shows_cross(self):
        return self.closable and (not self.only_when_checked or self.isChecked())

    def _cross_room(self):
        """Where the cross is, in the row; an empty rectangle where there is none."""
        if not self._shows_cross():
            return QRect()
        if self.rail:                          # the icon bar: the row is the 40 x 40 icon
            return QRect(self.width() - 20, 0, 20, 20)
        width, edge = self.CLOSE_ROOM
        return QRect(self.width() - width - edge, (self.height() - width) // 2, width, width)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._shows_cross():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        room = self._cross_room()
        centre = QRectF(room).center()
        on = self.isChecked()
        if self.rail:                          # a mark of its own over the icon: a disc in the row's ground
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(setup_theme.t('selected') if on else setup_theme.t('surface')))
            painter.drawEllipse(centre, 9.0, 9.0)
        elif self._over_cross or self._press_cross:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 46 if self._press_cross else 28))
            painter.drawRoundedRect(QRectF(room).adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)
        size = 10.0 if self.rail else 12.0
        if on or self._over_cross:
            colour = '#FFFFFF'
        else:
            colour = setup_theme.t('text') if self.underMouse() else setup_theme.t('muted')
        painter.translate(centre - QPointF(size / 2.0, size / 2.0))
        setup_theme.draw_icon(painter, 'cross', colour, size)

    def mousePressEvent(self, event):
        if self._shows_cross() and event.button() == Qt.LeftButton and self._cross_room().contains(event.pos()):
            self._press_cross = True           # on the cross: not a press on the row
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._press_cross:
            self._press_cross = False
            self.update()
            if event.button() == Qt.LeftButton and self._cross_room().contains(event.pos()):
                self.closeClicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self._shows_cross():
            over = self._cross_room().contains(event.pos())
            if over != self._over_cross:
                self._over_cross = over
                self.update(self._cross_room())

    def leaveEvent(self, event):
        super().leaveEvent(event)
        if self._over_cross:
            self._over_cross = False
            self.update()


class CollapseButton(_IconButton):
    """Folds the sidebar into the icon bar, and, on the bar, unfolds it."""

    ICON, ICON_X = 14, 8

    def __init__(self, parent=None):
        super().__init__('chevrons', '折叠侧栏', parent)
        self.setObjectName('CollapseButton')
        self.setFixedHeight(32)
        self.setToolTip('折叠侧栏')

    def set_rail(self, rail):
        super().set_rail(rail)
        self.kind = 'chevrons_right' if rail else 'chevrons'
        self.setToolTip('展开侧栏' if rail else '折叠侧栏')
        if rail:
            self.setFixedWidth(40)
        else:
            self.setMinimumWidth(0)
            self.setMaximumWidth(QWIDGETSIZE_MAX)


class QuickChip(QWidget):
    """A small rounded line in the quick area: what is not the default about the set-up (the
    opponent's level, the team drawn), or what keeps a battle from starting.  Elided when it
    is longer than the card.  ``actionable``, it is a button: ``clicked`` takes to the battle
    centre, where the problem is to be seen."""

    HEIGHT, PAD_X = 22, 10
    TONES = {                               # tone: (text, ground, outline)
        'plain': (setup_theme.t('muted'), QColor(setup_theme.t('surface')), QColor(setup_theme.t('border'))),
        'bad': ('#F0A3AA', _with_alpha(setup_theme.t('danger'), 0.13), _with_alpha(setup_theme.t('danger'), 0.55)),
    }
    clicked = pyqtSignal()

    def __init__(self, text='', tone='plain', actionable=False, parent=None):
        super().__init__(parent)
        self._text, self.tone, self.actionable = text, tone, bool(actionable)
        self.setToolTip(text)
        self.setCursor(Qt.PointingHandCursor if self.actionable else Qt.ArrowCursor)

    def _font(self):
        font = QFont(self.font())
        font.setPixelSize(12)
        return font

    def sizeHint(self):
        return QSize(QFontMetrics(self._font()).horizontalAdvance(self._text) + 2 * self.PAD_X, self.HEIGHT)

    def minimumSizeHint(self):
        return QSize(0, self.HEIGHT)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        text, ground, outline = self.TONES[self.tone]
        painter.setPen(QPen(outline, 1.0))
        painter.setBrush(ground)
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), 11.0, 11.0)
        font = self._font()
        painter.setFont(font)
        painter.setPen(QColor(text))
        room = self.width() - 2 * self.PAD_X
        painter.drawText(QRectF(self.PAD_X, 0, room, self.height()), Qt.AlignLeft | Qt.AlignVCenter,
                         QFontMetrics(font).elidedText(self._text, Qt.ElideRight, room))

    def mouseReleaseEvent(self, event):
        if self.actionable and event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _TeamMenuDelegate(QStyledItemDelegate):
    """The rows of the quick area's team menu: the names of the groups (当前、收藏…) in small
    type, and rows tall enough to read."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(TEAM_ROLE) is None:              # a group's name
            font = QFont(option.font)
            font.setPixelSize(11)
            font.setBold(True)
            option.font = font
            muted = QColor(setup_theme.t('muted'))
            for group in (QPalette.Normal, QPalette.Disabled, QPalette.Inactive):
                option.palette.setColor(group, QPalette.Text, muted)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(18 if index.data(TEAM_ROLE) is None else 26)
        return size


class LobbyWindow(QMainWindow):
    """The lobby: a header, a sidebar (the quick area of a battle and the navigation), the
    pages of the main area and a status bar.

    ``settings`` keeps what is the lobby's own (whether the sidebar is folded); the set-up
    of the battle is kept by the dialog where it always was.  ``setup_settings`` is the
    dialog's, as ``TeamSelectionDialog`` takes it.

    ``mode`` is against the computer (``'pve'``) or online (``'pvp'``); ``launch_state`` says
    whether a battle is being started (``'starting'``: Start does nothing), is on (``'in_battle'``:
    its window is on the page of the battle), could not be (``'failed'``: ``error`` says why) or
    none of these (``'idle'``).  A battle that is over (``battle_is_over``) does not keep another
    from being started: that one is closed for it."""

    def __init__(self, settings=None, setup_settings=None, parent=None):
        super().__init__(parent)
        self.setObjectName('LobbyRoot')
        self.setWindowTitle('Pokémon Battle Env')
        self.setWindowIcon(QIcon(client_ui.path + 'avatar.png'))
        self._settings = settings if settings is not None else QSettings('Pokemon_Battle_Env', 'lobby')
        self._setup_settings = setup_settings
        self.page, self.collapsed = 'home', False
        self.mode = 'pve'                   # 'pve' (against the computer) or 'pvp' (online); not remembered
        self.launch_state = 'idle'          # see ``LAUNCH_STATES``
        self.error = ''                     # why the last battle could not be started, '' when it could
        self._battle = None                 # ``(client, window)`` of the battle or the replay that is on
        self._chips = []
        self._closing = False              # the lobby itself is closing: its window on the page goes with it
        self._retiring = False             # a window that is over is being closed for the next one (``_retire_finished``)
        self.setStyleSheet(setup_theme.lobby_stylesheet())
        self._build()
        self._place()
        self.show_page('home')
        self._fold_sidebar(self._settings.value('sidebar/collapsed', False, type=bool))   # as it was left: not written
        self._refresh_quick()

    # ---- the layout -----------------------------------------------------------

    def _build(self):
        root = QWidget()
        box = QVBoxLayout(root)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.setCentralWidget(root)
        self.header = self._build_header()
        box.addWidget(self.header)

        self.body = QWidget()
        row = QHBoxLayout(self.body)
        row.setContentsMargins(16, 16, 16, 12)
        row.setSpacing(24)
        box.addWidget(self.body, 1)
        self.sidebar = self._build_sidebar()
        row.addWidget(self.sidebar)
        self.main = self._build_main()
        row.addWidget(self.main, 1)

        self.status = self._build_status()
        box.addWidget(self.status)

    def _build_header(self):
        header = QFrame()
        header.setObjectName('LobbyHeader')
        header.setFixedHeight(HEADER_HEIGHT)
        box = QHBoxLayout(header)
        box.setContentsMargins(16, 0, 16, 0)
        box.setSpacing(12)
        mark = QLabel()
        mark.setFixedSize(32, 32)
        mark.setPixmap(QPixmap(client_ui.path + 'avatar.png').scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        brand = QLabel('Pokémon Battle Env')
        brand.setObjectName('Brand')
        badge = QLabel('GEN VII · USUM')
        badge.setObjectName('GenBadge')
        badge.setToolTip('引擎只有这一种世代和模式')
        box.addWidget(mark, 0, Qt.AlignVCenter)
        box.addWidget(brand, 0, Qt.AlignVCenter)
        box.addStretch()
        box.addWidget(badge, 0, Qt.AlignVCenter)
        return header

    def _build_sidebar(self):
        side = QFrame()
        side.setObjectName('LobbySidebar')
        side.setFixedWidth(SIDEBAR_WIDTH)
        box = QVBoxLayout(side)
        box.setContentsMargins(12, 12, 12, 12)
        box.setSpacing(20)

        # the quick area: a view on the set-up the dialog holds
        self.quick = QFrame()
        self.quick.setObjectName('QuickCard')
        area = QVBoxLayout(self.quick)
        area.setContentsMargins(12, 12, 12, 12)
        area.setSpacing(8)
        title = QLabel('快捷对战')
        title.setObjectName('QuickTitle')
        area.addWidget(title)

        self.mode_bar = QFrame()
        self.mode_bar.setObjectName('ModeBar')
        modes = QHBoxLayout(self.mode_bar)
        modes.setContentsMargins(3, 3, 3, 3)
        modes.setSpacing(4)
        self.btn_pve = QPushButton('人机 PVE')
        self.btn_pvp = QPushButton('联机 PVP')
        group = QButtonGroup(self.mode_bar)
        for button, mode in ((self.btn_pve, 'pve'), (self.btn_pvp, 'pvp')):
            button.setObjectName('ModeSegment')
            button.setCheckable(True)
            button.setToolTip(MODE_TIPS[mode])
            button.clicked.connect(lambda checked=False, mode=mode: self.set_mode(mode))
            group.addButton(button)
            modes.addWidget(button)
        self.btn_pve.setChecked(True)
        area.addWidget(self.mode_bar)

        self.quick_tier = self._quick_combo('对战规则')
        for tier in TIERS:
            self.quick_tier.addItem('Gen 7 ' + TIER_LABELS[tier], tier)
        self.quick_tier.setToolTip('单打 6v6 · Lv.100：一局双方的队伍都来自这个分级')
        self.quick_tier.activated[int].connect(self._on_tier_activated)
        area.addWidget(self._quick_label('对战规则'))
        area.addWidget(self.quick_tier)

        self.quick_team = self._quick_combo('使用队伍')
        self.quick_team.setModel(QStandardItemModel(self.quick_team))
        self.quick_team.view().setItemDelegate(_TeamMenuDelegate(self.quick_team))
        self.quick_team.view().setMinimumWidth(280)      # the names of the teams are longer than the sidebar
        self.quick_team.activated[int].connect(self._on_team_activated)
        area.addWidget(self._quick_label('使用队伍'))
        area.addWidget(self.quick_team)

        self.btn_start = QPushButton('开始对战')
        self.btn_start.setObjectName('LobbyPrimary')
        self.btn_start.setFixedHeight(40)
        self.btn_start.clicked.connect(self._start)
        area.addWidget(self.btn_start)

        self.btn_more = QPushButton('更多对战设置 ›')
        self.btn_more.setObjectName('MoreLink')
        self.btn_more.clicked.connect(lambda checked=False: self.show_page('center'))
        area.addWidget(self.btn_more, 0, Qt.AlignLeft)

        # the quick area folded: one icon that unfolds the sidebar, it does not start a battle
        self.btn_rail = _IconButton('bolt', parent=side)
        self.btn_rail.setObjectName('RailButton')
        self.btn_rail.REST = 'text'
        self.btn_rail.setFixedSize(40, 40)
        self.btn_rail.set_rail(True)
        self.btn_rail.setToolTip('快捷对战：展开侧栏')
        self.btn_rail.clicked.connect(lambda checked=False: self.set_collapsed(False))
        self.btn_rail.setVisible(False)
        box.addWidget(self.btn_rail, 0, Qt.AlignHCenter)
        box.addWidget(self.quick)

        self.nav_box = QVBoxLayout()
        self.nav_box.setContentsMargins(0, 0, 0, 0)
        self.nav_box.setSpacing(4)
        self.nav_home = NavItem('home', '大厅')
        self.nav_center = NavItem('center', '对战中心')
        self.nav_replay = NavItem(None, '回放', closable=True, only_when_checked=True)
        self.nav_replay.setToolTip('打开回放窗口')
        # the row of the battle page: on show while a battle is; its cross closes the window on it
        self.nav_battle = NavItem('battle', '对战', closable=True)
        self.nav_battle.setVisible(False)
        self.nav_battle.closeClicked.connect(self.close_battle)
        self.nav_replay.closeClicked.connect(self.close_battle)
        for item in (self.nav_home, self.nav_center, self.nav_battle):
            item.clicked.connect(lambda checked=False, page=item.page: self.show_page(page))
        self.nav_replay.clicked.connect(self.open_replay)
        for item in (self.nav_home, self.nav_center, self.nav_replay, self.nav_battle):
            self.nav_box.addWidget(item)
        box.addLayout(self.nav_box)

        box.addStretch()
        self.btn_collapse = CollapseButton(side)
        self.btn_collapse.clicked.connect(lambda checked=False: self.set_collapsed(not self.collapsed))
        box.addWidget(self.btn_collapse, 0, Qt.AlignLeft | Qt.AlignBottom)
        return side

    @staticmethod
    def _quick_combo(name):
        combo = ComboBox()
        combo.setObjectName('QuickCombo')
        combo.setAccessibleName(name)
        combo.setFixedHeight(38)
        return combo

    @staticmethod
    def _quick_label(text):
        label = QLabel(text)
        label.setObjectName('QuickLabel')
        return label

    def _build_main(self):
        main = QWidget()
        box = QVBoxLayout(main)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        head = QFrame()
        head.setObjectName('PageHead')
        head.setFixedHeight(PAGE_HEAD_HEIGHT)
        titles = QHBoxLayout(head)
        titles.setContentsMargins(0, 8, 0, 12)
        titles.setSpacing(24)
        self.lbl_page = QLabel()
        self.lbl_page.setObjectName('PageTitle')
        self.lbl_eyebrow = QLabel()
        self.lbl_eyebrow.setObjectName('PageEyebrow')
        font = QFont(self.lbl_eyebrow.font())
        font.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)          # 0.14 em of 11 px
        self.lbl_eyebrow.setFont(font)
        titles.addWidget(self.lbl_page, 0, Qt.AlignLeft | Qt.AlignBaseline)
        titles.addWidget(self.lbl_eyebrow, 0, Qt.AlignLeft | Qt.AlignBaseline)
        titles.addStretch()
        box.addWidget(head)

        self.pages = QStackedWidget()
        self._page_index = {}
        home = QFrame()
        home.setObjectName('Workspace')
        self.home_page = home
        centre = QVBoxLayout(home)
        centre.setContentsMargins(24, 24, 24, 24)
        centre.addStretch()
        title = QLabel('主内容区先留空')
        title.setObjectName('HomeTitle')
        title.setAlignment(Qt.AlignCenter)
        hint = QLabel('一局对战从左侧的「快捷对战」开始；要挑队伍、换对手，进「对战中心」。')
        hint.setObjectName('HomeHint')
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        centre.addWidget(title)
        centre.addWidget(hint)
        centre.addStretch()
        self._page_index['home'] = self.pages.count()
        self.pages.addWidget(home)

        # the battle centre: the set-up dialog as a page; it scrolls when the page is smaller than the dialog's least size
        self.center_page = QScrollArea()
        self.center_page.setObjectName('CenterPage')
        self.center_page.setWidgetResizable(True)
        self.center_page.setFrameShape(QFrame.NoFrame)
        self.center_page.setFocusPolicy(Qt.NoFocus)     # Tab goes on to the page's controls, not to what scrolls them
        self.setup = TeamSelectionDialog(embedded=True, settings=self._setup_settings)
        self.setup.changed.connect(self._setup_changed)
        self.setup.started.connect(self._on_started)
        # The dialog is never less than 900 wide.  Where that makes the page scroll, the scroll
        # bar takes its place: beside the icon bar the least window would be 6 pixels short of
        # it and scroll sideways by those 6.
        self.setup.setMinimumWidth(TeamSelectionDialog.MINIMUM_SIZE[0] - setup_theme.SCROLL_BAR_WIDTH)
        self.center_page.setWidget(self.setup)
        self._page_index['center'] = self.pages.count()
        self.pages.addWidget(self.center_page)

        # the battle window: a page too (docs/LOBBY.md, section 3).  The window is 1130 × 720 and stands at
        # its own size -- Qt cannot scale a tree of widgets laid out by coordinates -- in the middle of
        # the page; where the main area is smaller than it the page scrolls, as this one does.
        self.battle_page = QScrollArea()
        self.battle_page.setObjectName('BattlePage')
        self.battle_page.setWidgetResizable(True)
        self.battle_page.setFrameShape(QFrame.NoFrame)
        self.battle_page.setFocusPolicy(Qt.NoFocus)
        self.battle_page.setWidget(QWidget())      # nothing on it until a battle or the replay is opened
        self._page_index['battle'] = self.pages.count()
        self.pages.addWidget(self.battle_page)
        self.head = head
        box.addWidget(self.pages, 1)
        return main

    def _build_status(self):
        status = QFrame()
        status.setObjectName('LobbyStatus')
        status.setFixedHeight(STATUS_HEIGHT)
        box = QHBoxLayout(status)
        box.setContentsMargins(16, 0, 16, 0)
        box.setSpacing(20)
        text, fine = asset_fact()
        self.lbl_asset_dot = QLabel()
        self.lbl_asset_dot.setObjectName('StatusDot')
        self.lbl_asset_dot.setFixedSize(8, 8)
        self.lbl_asset_dot.setPixmap(_dot(setup_theme.t('success') if fine else setup_theme.t('danger')))
        self.lbl_assets = QLabel(text)
        self.lbl_presets = QLabel(preset_fact())
        self.lbl_versions = QLabel('Python %s · Qt %s' % (platform.python_version(), qVersion()))
        for label in (self.lbl_assets, self.lbl_presets, self.lbl_versions):
            label.setObjectName('StatusFact')
        for widget in (self.lbl_asset_dot, self.lbl_assets, self.lbl_presets):
            box.addWidget(widget, 0, Qt.AlignVCenter)
        box.addStretch()
        box.addWidget(self.lbl_versions, 0, Qt.AlignVCenter)
        return status

    def _place(self):
        """The design's size, 1440 × 900, on a screen that has room for it: never more than
        the screen has, and never less than 1024 × 640 where it does (as the dialog is placed)."""
        room_width, room_height = team_selection.screen_room()
        room_width, room_height = room_width - 24, room_height - 48
        self.setMinimumSize(min(MINIMUM_SIZE[0], room_width), min(MINIMUM_SIZE[1], room_height))
        self.resize(min(DEFAULT_SIZE[0], room_width), min(DEFAULT_SIZE[1], room_height))

    # ---- pages and the sidebar -----------------------------------------------

    def show_page(self, page):
        """Show the page ``page`` of the main area: ``'home'`` (the lobby), ``'center'`` (the battle
        centre) or ``'battle'`` (the battle window, a battle or the replay: the row of the navigation
        that stands for it is the one marked)."""
        if page not in self._page_index:
            raise ValueError('no such page: %r' % (page,))
        self.page = page
        self.pages.setCurrentIndex(self._page_index[page])
        name, caption = PAGES[page]
        self.lbl_page.setText(name)
        self.lbl_eyebrow.setText(caption)
        # the battle window is 1130 × 720 and takes the whole height of the main area: its page has no head
        self.head.setVisible(page != 'battle')
        on = self.battle_window
        for item in (self.nav_home, self.nav_center):
            item.setChecked(item.page == page)
        self.nav_battle.setChecked(page == 'battle' and on is not None and not on.replay_only)
        self.nav_replay.setChecked(page == 'battle' and on is not None and on.replay_only)
        self.nav_replay.update()             # its cross is on show only while its row is marked

    def _fold_sidebar(self, collapsed):
        """Fold the sidebar into an icon bar 64 wide, or unfold it, and nothing else: what
        ``set_collapsed`` does without remembering it, for the lobby's opening."""
        collapsed = bool(collapsed)
        self.collapsed = collapsed
        box = self.sidebar.layout()
        margin = 6 if collapsed else 12
        self.sidebar.setFixedWidth(RAIL_WIDTH if collapsed else SIDEBAR_WIDTH)
        box.setContentsMargins(margin, margin, margin, margin)
        box.setSpacing(12 if collapsed else 20)
        self.nav_box.setSpacing(6 if collapsed else 4)
        self.quick.setVisible(not collapsed)
        self.btn_rail.setVisible(collapsed)
        # on the bar the buttons are centred in it; unfolded they fill its width (no alignment)
        align = Qt.AlignHCenter if collapsed else Qt.Alignment()
        for item in (self.nav_home, self.nav_center, self.nav_replay, self.nav_battle):
            item.set_rail(collapsed)
            self.nav_box.setAlignment(item, align)
        self.btn_collapse.set_rail(collapsed)
        box.setAlignment(self.btn_collapse, align)

    def set_collapsed(self, collapsed=True):
        """Fold the sidebar into an icon bar 64 wide, or unfold it.  It is remembered: the
        settings are written here and only here, so a lobby that is opened and closed writes
        nothing."""
        self._fold_sidebar(collapsed)
        self._settings.setValue('sidebar/collapsed', self.collapsed)
        self._settings.sync()

    def set_mode(self, mode):
        """Against the computer (``'pve'``) or online (``'pvp'``).  The dialog follows: online
        the opponent is a person the server pairs, so its 'AI 对手' part is not on offer and
        Start does not start a battle but goes online."""
        if mode not in MODES:
            raise ValueError('no such mode: %r' % (mode,))
        self.mode = mode
        (self.btn_pvp if mode == 'pvp' else self.btn_pve).setChecked(True)
        self.setup.show_opponent(mode == 'pve')
        self._refresh_quick()

    # ---- the quick area: what the dialog holds, seen from the sidebar -----------------

    def _team_on(self):
        """The key of the team menu's row that is the team the dialog shows."""
        mode, shown = self.setup.source(), self.setup.shown_preset()
        if mode == 'preset':
            return ('preset', shown) if shown is not None else ('none', None)
        return ({'random': 'random', 'paste': 'paste'}.get(mode, 'file'), None)

    def _team_menu(self):
        """``[(key, label)]`` of the team menu, in its order: the team on (when it is in none
        of the groups), the favourites, the ones used lately, the team pasted or imported, a
        random team, and "more".  Only the presets of the tier on are listed."""
        d = self.setup
        tier, mode, shown = d.tier(), d.source(), d.shown_preset()
        favourites = [tid for tid in d.favourite_ids() if preset_tier(tid) == tier]
        recent = [tid for tid in d.recent_ids() if preset_tier(tid) == tier and tid not in favourites]
        rows = []
        if mode == 'preset' and shown is None:
            rows.append((('none', None), '没有匹配的队伍'))
        elif mode == 'preset' and shown not in favourites and shown not in recent:
            rows += [(None, '当前'), (('preset', shown), d.preset_label(shown))]
        if favourites:
            rows += [(None, '收藏')] + [(('preset', tid), '★ ' + d.preset_label(tid)) for tid in favourites]
        if recent:
            rows += [(None, '最近使用')] + [(('preset', tid), d.preset_label(tid)) for tid in recent]
        others = []
        if d.pasted_text().strip():
            others.append((('paste', None), '粘贴的队伍'))
        if d.file_path:
            others.append((('file', None), '导入：' + os.path.basename(d.file_path)))
        if others:
            rows.append((None, '其他来源'))
            rows += others
        rows.append((('random', None), '随机队伍（%s）' % TIER_LABELS[tier]))
        rows.append((('more', None), '更多队伍…'))
        return rows

    def _fill_team_menu(self):
        model = self.quick_team.model()
        on, row_of = self._team_on(), -1
        model.clear()
        for row, (key, label) in enumerate(self._team_menu()):
            item = QStandardItem(label)
            if key is None:
                item.setFlags(Qt.NoItemFlags)              # a group's name: not a choice
            else:
                item.setData(key, TEAM_ROLE)
                row_of = row if key == on else row_of
            model.appendRow(item)
        self.quick_team.setCurrentIndex(row_of)

    def _chip(self, text, tone='plain', actionable=False):
        chip = QuickChip(text, tone, actionable, self.quick)
        chip.clicked.connect(lambda: self.show_page('center'))
        self.quick.layout().insertWidget(self.quick.layout().count() - 1, chip)      # before "more"
        self._chips.append(chip)

    def _clear_chips(self):
        for chip in self._chips:
            self.quick.layout().removeWidget(chip)
            chip.hide()
            chip.setParent(None)
            chip.deleteLater()
        self._chips = []

    def _setup_changed(self):
        """The dialog says its set-up changed.  Why a battle could not be started was said of
        the set-up as it was: it goes with the next change."""
        if self.launch_state == 'failed':
            self.launch_state, self.error = 'idle', ''
        self._refresh_quick()

    def _refresh_quick(self):
        """The set-up changed, or the quick area is to be drawn: it shows the dialog as it is."""
        d = self.setup
        index = self.quick_tier.findData(d.tier())
        if index != self.quick_tier.currentIndex():
            self.quick_tier.setCurrentIndex(index)        # shown only: the dialog is not told again
        self._fill_team_menu()
        shown = d.shown_preset()
        self.quick_team.setToolTip('抽到 ' + d.preset_label(shown) if d.source() == 'random' and shown is not None else '')
        self._clear_chips()
        if self.error:
            self._chip(self.error, tone='bad')
        check = d.check
        if check.status != STATUS_VALID:
            # what keeps a battle from starting, said here; it is seen in the battle centre
            empty = check.status == STATUS_EMPTY
            self._chip('还没有可上场的队伍 · 到对战中心选一套' if empty else '队伍未通过检查 · 查看问题',
                       tone='bad', actionable=True)
        elif d.source() == 'random' and shown is not None:
            self._chip('抽到 ' + d.preset_label(shown))
        level = d.ai_level()
        if self.mode == 'pvp':
            self._chip('登录后由服务器配对')
        elif level is not None and level != 'genius':
            self._chip('对手 %s（默认 Genius）' % AI_LEVEL_NAMES.get(level, level))
        self.btn_start.setText(START_TEXT[self.mode])
        # the quick area's Start is the battle centre's: off as well while its set-up is taken, and while a
        # battle that is not over is on the page of the battle (one that is over is closed for the next)
        self.btn_start.setEnabled(d.can_submit() and (self.launch_state in ('idle', 'failed') or self.battle_is_over()))

    def _on_tier_activated(self, index):
        """Another tier in the quick area: written into the dialog, which does everything it
        does when the tier is chosen there."""
        self.setup.combo_tier.setCurrentIndex(index)

    def _on_team_activated(self, index):
        key = self.quick_team.itemData(index, TEAM_ROLE)
        d = self.setup
        if key is not None:
            kind, tid = key
            if kind == 'more':
                self.show_page('center')
            elif kind == 'preset':
                if tid not in d.presets_shown():
                    d.clear_filter()                      # hidden by the search or by a tag: shown again
                d.choose('preset')
                d.select_preset(tid)
            elif kind in ('random', 'paste', 'file'):
                d.choose(kind)
        self._refresh_quick()                             # a choice that changed nothing is taken off the menu again

    # ---- starting ----------------------------------------------------------------

    def _start(self, *args):
        """The Start of the quick area: the same as the Start of the battle centre.  It does nothing
        while a battle is being started, or one that is not over is on; one that is over makes way."""
        if self.launch_state not in ('idle', 'failed') and not (self.launch_state == 'in_battle' and self.battle_is_over()):
            return
        self.setup.submit()

    def _on_started(self, setup):
        """Start was pressed (in the battle centre; the quick area's comes here through
        ``submit``): a battle from what the dialog holds, online or against the computer."""
        self.launch_state, self.error = 'starting', ''
        self._refresh_quick()                             # the set-up is taken: Start is off until the lobby is back
        if self.mode == 'pvp':
            self.open_online(setup)
        else:
            self.open_local(setup)

    def _fail(self, error):
        """A battle could not be started: the lobby stays as it was, the set-up may be started
        from again, and the reason is in the quick area."""
        self.launch_state, self.error = 'failed', '开局失败（%s: %s）' % (type(error).__name__, error)
        self.setup.rearm()
        self._refresh_quick()

    @property
    def battle_window(self):
        """The window of the battle or the replay that is on, or ``None``."""
        return self._battle[1] if self._battle is not None else None

    def open_local(self, setup):
        """Start a battle on this machine from ``setup`` (what the dialog hands out) in the
        battle window on the page of the battle.  When the battle cannot be built the lobby
        stays as it was, the reason in the quick area."""
        self._retire_finished()               # the window of a battle that is over makes way for this one
        client = Client(1)
        window = BattleWindow(client, 1, ask_setup=False, embedded=True)
        window.closing.connect(self._battle_closed)
        window.over.connect(self._battle_gone_over)
        self._battle = (client, window)
        try:
            client.start_local_battle(setup.team, setup.ai_level)
        except Exception as e:                # the set-up came out of the dialog: a defect, not something to correct
            window.close()                    # the lobby is as it was (the page was not shown yet)
            self._fail(e)
            return
        self.launch_state = 'in_battle'
        self._show_battle(window)
        self._refresh_quick()                 # the state changed: the quick area says whether Start is back on

    def open_online(self, setup):
        """Go online with the team of ``setup`` (what the dialog hands out), as the battle
        window's own Connect does: asked where to log in first.  The login cancelled, the lobby
        is as it was and a battle may be started again.  Otherwise the battle window is on the
        page of the battle and connects with the team; why the server cannot be reached is said
        in that window's log, as it is there."""
        self._refresh_quick()
        login = LoginDialog(self)
        if not login.exec_():
            self.launch_state = 'idle'
            self.setup.rearm()                # the set-up was not used
            self._refresh_quick()
            return
        username, password, host, port = login.get_user_info()
        self._retire_finished()
        client = Client(0)
        window = BattleWindow(client, 0, online=True, embedded=True)
        window.closing.connect(self._battle_closed)
        window.over.connect(self._battle_gone_over)
        self._battle = (client, window)
        try:
            client.set_pending_team_choice(setup.team)
            client.connect_to_server(host, int(port), username, password)   # the dialog checked the port
            # connectToHost is asynchronous: the window says so until it is connected or failed
            window.connect_button.setText('Connecting...')
            window.connect_button.setEnabled(False)
        except Exception as e:
            window.close()
            self._fail(e)
            return
        self.launch_state = 'in_battle'
        self._show_battle(window)
        self._refresh_quick()

    def open_replay(self, *args):
        """The replay window on the page of the battle, as ``run_client_replay`` opens it; the
        page stays until it is closed.  Asked for while it is on that page already, the page is
        shown.  It is not opened over a battle that is not over (one that is over is closed for it)."""
        if self._battle is not None:
            if self.battle_window.replay_only:
                self.show_page('battle')      # it is on the page already: shown, not opened again
                return
            if not self.battle_is_over():
                return                        # not over a battle that is going on
        self._retire_finished()
        client = Client(0)
        window = BattleWindow(client, 0, online=False, replay_only=True, embedded=True)
        window.closing.connect(self._battle_closed)
        self._battle = (client, window)
        self.launch_state = 'in_battle'
        self._show_battle(window)
        self._refresh_quick()

    def _battle_gone_over(self, window):
        """The battle on the page is over (``BattleWindow.over``): the set-up may be handed out again,
        and Start says so (``battle_is_over``)."""
        if self.battle_is_over():
            self.setup.rearm()
            self._refresh_quick()

    def battle_is_over(self):
        """The window on the page of the battle is over, and nothing more will happen in it: a
        replay whenever, a battle once it is ended and the line to the game server is closed
        (online the other side may still ask for a rematch).  Another battle may be started over it."""
        window = self.battle_window
        if window is None:
            return False
        if window.replay_only:
            return True
        return bool(window._battle_over) and window.client.socket.state() != QTcpSocket.ConnectedState

    def _retire_finished(self):
        """The window of a battle that is over is closed for the next one (``battle_is_over``).
        Only the page gives it up: the set-up the next one was handed stays taken, and the page
        stays for the next window (``_battle_closed`` is told by ``_retiring``)."""
        if self.battle_is_over():
            self._retiring = True
            try:
                self.close_battle()
            finally:
                self._retiring = False

    def close_battle(self):
        """The cross on the row of the battle in the navigation: the window on that page is closed,
        as a window of its own was by its close button, and the lobby is on its own page again."""
        window = self.battle_window
        if window is not None:
            window.close()

    def _show_battle(self, window):
        """The window (a battle's or the replay's) is put on the page of the battle and the page is
        shown: the window in the middle of the page at its own size (docs/LOBBY.md, section 4)."""
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setAlignment(Qt.AlignCenter)
        window.setParent(holder)
        box.addWidget(window)
        old = self.battle_page.takeWidget()
        if old is not None:
            old.deleteLater()
        self.battle_page.setWidget(holder)
        self.nav_battle.setVisible(not window.replay_only)
        self.show_page('battle')

    def _battle_closed(self, window):
        """The window of the battle or of the replay is closing (its cross, the lobby's own
        closing, or to make way for the next one).  The page gives it up; unless the next one
        takes the page (``_retiring``), the lobby is on its own page again, the set-up is as it
        was, and a battle may be started from it again."""
        if self._battle is not None and self._battle[1] is window:
            self._battle = None
        holder = self.battle_page.takeWidget()    # with the window in it; it is deleted once this event is over
        if holder is not None:
            holder.deleteLater()
        self.battle_page.setWidget(QWidget())     # nothing on the page again
        self.nav_battle.setVisible(False)
        if self._retiring:
            return                               # the next window takes the page: the set-up stays taken, the page stays
        self.launch_state = 'idle'
        self.setup.rearm()
        # the battle window may have opened the set-up dialog for a rematch: what it kept there
        # is kept where this dialog reads
        self.setup.reload_settings()
        if not self._closing:
            self.show_page('home')
            self.raise_()
            self.activateWindow()
        self._refresh_quick()

    def closeEvent(self, event):
        """The lobby closes: the window on the page of the battle goes with it, and its battle
        with that (its thread would keep the process up)."""
        self._closing = True
        window = self.battle_window
        if window is not None:
            window.close()
        self._closing = False
        super().closeEvent(event)
