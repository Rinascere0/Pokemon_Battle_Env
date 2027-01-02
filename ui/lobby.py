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
  replay is on.  Several windows can be on that page at once, each in a tab of its own (a strip
  of tabs in the lobby's header, standing on its line, on show while there are two or more):
  Start opens another one, the cross of a tab closes it, and a tab whose window waits for the
  user is marked while another one is on show.  While that page is on show the sidebar
  folds by itself into its icon bar (``_fold_for_battle``, 2026-12-12).  The menu of a
  battle -- Forfeit, Rematch, Replay (and Connect online) -- is in the window's toolbar,
  behind a figure (``ui/battle_widgets.py``; until 2026-12-12 it was a panel at its left);
* the entries of ``app.desktop``: ``Client.start_local_battle`` (against the computer),
  ``Client.connect_to_server`` (online: the battle window connects with the lobby's team once
  the login was given) and the replay: the lobby's row of it asks for the file first, and the
  window of the replay plays it -- it has no menu, and no Load;
* the games besides the battle (``ui/games.py``): a row of the navigation after 对战中心 and a page of the main
  area each.  PokeShark is its own repository, mounted as a submodule: it is loaded when its row is first
  clicked, and where it is not checked out the lobby has no row for it and says so in the status bar.  While a
  game is on, its page has no head, as the battle's page has none: the game's page says so (``Game.playing``).
"""
import functools
import os
import platform

from PyQt5.QtCore import QEvent, QSettings, QPointF, QRect, QRectF, QSize, Qt, QTimer, qVersion, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap, QStandardItem,
                         QStandardItemModel)
from PyQt5.QtNetwork import QTcpSocket
from PyQt5.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                             QScrollArea,
                             QSizePolicy, QStackedWidget, QStyledItemDelegate, QVBoxLayout, QWidget)


from net.ids import Signal


from data.teams import TIERS, TIER_LABELS, TIER_RANK, list_preset_team_ids, preset_tier

from ui import battle_window as client_ui
from ui.dialogs import setup_theme, team_art, team_selection
from app.desktop import Client
from ui.battle_window import Client_UI
from ui.dialogs.login_diag import LoginDialog
from ui.dialogs.setup_widgets import ComboBox, ElidedLabel
from ui.dialogs.team_preview import STATUS_EMPTY, STATUS_VALID
from ui.dialogs.team_selection import AI_LEVEL_NAMES, TeamSelectionDialog
from ui.battle_widgets import WINDOW
from ui.games import GAMES

DEFAULT_SIZE = (1440, 900)
MINIMUM_SIZE = (1024, 640)                # the battle centre's page (900) beside an icon bar, the margins and the gap
SIDEBAR_WIDTH, RAIL_WIDTH = 248, 64       # the sidebar, and folded into an icon bar
HEADER_HEIGHT, STATUS_HEIGHT, PAGE_HEAD_HEIGHT = 64, 36, 56
QWIDGETSIZE_MAX = 16777215

PAGES = {'home': ('大厅', 'LOBBY'), 'center': ('对战中心', 'BATTLE CENTER'), 'battle': ('我的对战', 'BATTLES')}   # page: (name, small caption)
MODES = {'pve': '人机 PVE', 'pvp': '联机 PVP'}                # against the computer, online
START_TEXT = {'pve': '开始对战', 'pvp': '进入联机'}             # the Start of the quick area
LAUNCH_STATES = ('idle', 'starting', 'in_battle', 'failed')   # a window on the page of the battle: none, one being started, one on, one that could not be
WAITING = (Signal.Move, Signal.Switch, Signal.Switch_in_turn)   # what Client_UI.action_required is while the window waits for the user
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
            self.over.emit(self)           # the lobby looks at its tabs again (LobbyWindow._poll_windows)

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
    what the page holds (``closeClicked``): on the row of the battles while one battle is on them,
    on the replay's while its page is the one on (``only_when_checked``).  ``icon`` is the icon of a game's
    row (``ui/games.py``), which is not one of these pages.  ``set_cross_allowed``
    takes the cross off a row that has nothing for it to close (several battles: each tab of the
    page has its own).  On the icon bar the cross is a small mark in the top right corner of the
    row.  The property ``cross`` says which, for the style sheet of the lobby, which keeps the
    words off the cross's room.

    ``badge`` (``set_badge``): a count to be seen at a glance, in the cross's room -- on the row of
    the battles, how many of them wait for the user while another page or window is on.  The
    property ``badge`` makes the style sheet keep the words off its room."""

    CLOSE_ROOM = (24, 6)             # the cross's room: its width, and the space between it and the row's edge
    BADGE_H = 16                    # unfolded: a pill as high; on the icon bar a disc of radius 9

    closeClicked = pyqtSignal()

    def __init__(self, page, text, parent=None, closable=False, only_when_checked=False, icon=None):
        super().__init__(icon or {'home': 'home', 'center': 'battle', 'battle': 'battle', None: 'replay'}[page],
                         text, parent)
        self.page = page
        self.closable, self.only_when_checked = bool(closable), bool(only_when_checked)
        self.cross_allowed = True
        self.badge = 0
        self._over_cross = self._press_cross = False
        self.setProperty('cross', 'always' if closable and not only_when_checked else 'checked' if closable else '')
        self.setProperty('badge', False)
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

    def set_cross_allowed(self, allowed):
        """``False``: the row has nothing for its cross to close just now -- the cross is not on show and the
        row's words take its room back (the property ``cross`` is what the style sheet reads)."""
        allowed = bool(allowed)
        if allowed == self.cross_allowed:
            return
        self.cross_allowed = allowed
        self._set_cross_property()
        self.update()

    def _set_cross_property(self):
        self.setProperty('cross', ('checked' if self.only_when_checked else 'always') if self.closable and self.cross_allowed else '')
        _repolish(self)

    def _shows_cross(self):
        return self.closable and self.cross_allowed and (not self.only_when_checked or self.isChecked())

    def _cross_room(self):
        """Where the cross is, in the row; an empty rectangle where there is none."""
        if not self._shows_cross():
            return QRect()
        if self.rail:                          # the icon bar: the row is the 40 x 40 icon
            return QRect(self.width() - 20, 0, 20, 20)
        width, edge = self.CLOSE_ROOM
        return QRect(self.width() - width - edge, (self.height() - width) // 2, width, width)

    # ---- the badge -------------------------------------------------------------------------------

    def set_badge(self, count):
        """How many the row is to count (``0``: nothing is shown)."""
        count = max(0, int(count))
        if count == self.badge:
            return
        self.badge = count
        self.setProperty('badge', count > 0)
        _repolish(self)
        self.update()

    def _badge_centre(self):
        """The middle of the badge: where the cross stands when the row has none (the room it keeps is the badge's);
        with a cross on the row, just before its room; on the icon bar a corner of the row -- the top right, or
        the top left while the cross's mark is in that one."""
        width, edge = self.CLOSE_ROOM
        if self.rail:
            return QPointF(11.0 if self._shows_cross() else self.width() - 11.0, 11.0)
        x = self.width() - edge - width / 2.0
        if self._shows_cross():
            x -= width + 4
        return QPointF(x, self.height() / 2.0)

    def _paint_badge(self, painter):
        if self.badge <= 0:
            return
        centre = self._badge_centre()
        font = QFont(self.font())
        font.setPixelSize(10)
        font.setWeight(QFont.Bold)
        text = str(self.badge) if self.badge < 10 else '9+'
        metrics = QFontMetrics(font)
        half = 9.0 if self.rail else max(10.0, metrics.horizontalAdvance(text) / 2.0 + 5.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(setup_theme.t('danger')))
        if self.rail:
            painter.drawEllipse(centre, 9.0, 9.0)
        else:
            painter.drawRoundedRect(QRectF(centre.x() - half, centre.y() - self.BADGE_H / 2.0, 2 * half, self.BADGE_H),
                                    self.BADGE_H / 2.0, self.BADGE_H / 2.0)
        painter.setFont(font)
        painter.setPen(QColor('#FFFFFF'))
        painter.drawText(QPointF(centre.x() - metrics.horizontalAdvance(text) / 2.0,
                                 centre.y() + (metrics.ascent() - metrics.descent()) / 2.0), text)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)               # one painter for the badge and the cross (a second on the widget
        painter.setRenderHint(QPainter.Antialiasing)   # while this one is open ends in a crash)
        if self.badge > 0:
            self._paint_badge(painter)
        if not self._shows_cross():
            return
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


class BattleTab(QAbstractButton):
    """A tab of the strip of the battles in the lobby's header (``LobbyWindow``): one for each window on the
    page of the battle, named as the lobby names it (``对战 1``, ``回放``).  Checkable: the tab of the window on show
    is marked, as a row of the navigation is.  ``waiting``: the window waits for the user while another
    one is on show -- a dot leads its name.  ``over``: its battle is over -- the name is muted.  The
    cross at its right end closes the window (``closeClicked``), as the cross of a row does.

    The strip is 28 high, and a tab fills it: in the lobby's header it takes no height from the page
    of the battle.  So the tab is drawn here, to the pixel, and the style sheet says nothing of it."""

    HEIGHT = 28                         # of the strip; a tab fills it
    PAD_X, GAP = 12, 8                  # before the dot (or the name), and between the name and the cross's room
    CLOSE_ROOM = (20, 4)                # the cross's room: its width, and the space between it and the tab's edge
    DOT = 6                             # the dot of a window that waits
    RADIUS = 6.0

    closeClicked = pyqtSignal()

    def __init__(self, text, parent=None, waits=True):
        """``waits``: the name is led by the room of the dot (a battle's; the replay's is not)."""
        super().__init__(parent)
        self.setObjectName('BattleTab')
        self._text, self._waits = text, bool(waits)
        self.waiting, self.over = False, False
        self._over_cross = self._press_cross = False
        self.setCheckable(True)
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setMouseTracking(True)         # the cross is lit while the pointer is on it
        self.setToolTip(text)

    def sizeHint(self):
        metrics = QFontMetrics(self._font())
        return QSize(self._text_x() + metrics.horizontalAdvance(self._text) + self.GAP + self.CLOSE_ROOM[0] + self.CLOSE_ROOM[1],
                     self.HEIGHT)

    def minimumSizeHint(self):
        return self.sizeHint()

    def _font(self):
        font = QFont(self.font())
        font.setPixelSize(12)
        return font

    def _text_x(self):
        return self.PAD_X + (self.DOT + self.GAP if self._waits else 0)

    def _cross_room(self):
        width, edge = self.CLOSE_ROOM
        return QRect(self.width() - width - edge, (self.height() - width) // 2, width, width)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on, under = self.isChecked(), self.underMouse()
        if on or under:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(setup_theme.t('selected') if on else setup_theme.t('hover')))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS, self.RADIUS)
        if self.waiting:                    # the window waits for the user, and it is not the one on show
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(setup_theme.t('danger')))
            painter.drawEllipse(QPointF(self.PAD_X + self.DOT / 2.0, self.height() / 2.0), self.DOT / 2.0, self.DOT / 2.0)
        font = self._font()
        metrics = QFontMetrics(font)
        if on:
            colour = '#FFFFFF'
        elif self.over:
            colour = setup_theme.t('muted')
        else:
            colour = setup_theme.t('text') if under else setup_theme.t('muted')
        painter.setFont(font)
        painter.setPen(QColor(colour))
        painter.drawText(QPointF(self._text_x(), (self.height() + metrics.ascent() - metrics.descent()) / 2.0), self._text)
        room = self._cross_room()
        centre = QRectF(room).center()
        if self._over_cross or self._press_cross:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 46 if self._press_cross else 28))
            painter.drawRoundedRect(QRectF(room).adjusted(0.5, 0.5, -0.5, -0.5), 5.0, 5.0)
        size = 10.0
        colour = '#FFFFFF' if on else (setup_theme.t('text') if under else setup_theme.t('muted'))
        painter.translate(centre - QPointF(size / 2.0, size / 2.0))
        setup_theme.draw_icon(painter, 'cross', colour, size)

    # the cross is pressed on its own: not a click on the tab (as on a row of the navigation)
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._cross_room().contains(event.pos()):
            self._press_cross = True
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
        over = self._cross_room().contains(event.pos())
        if over != self._over_cross:
            self._over_cross = over
            self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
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
        'warn': (setup_theme.t('warning'), _with_alpha(setup_theme.t('warning'), 0.14), _with_alpha(setup_theme.t('warning'), 0.55)),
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


class _Strip(QScrollArea):
    """The strip of the tabs of the battles, in the lobby's header (``LobbyWindow.battle_tabs``): 28 high and as
    long as its tabs, to its maximum width; more tabs than that scroll in it and nothing shows, as on the page
    (lobby.css .battle-tabs, its bar hidden).  The wheel scrolls it -- down is to the right, as in a browser.  It
    is not an item of the header's layout: ``LobbyWindow._place_strip`` says where it stands."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setFixedHeight(BattleTab.HEIGHT)
        self.setWidgetResizable(False)             # the row of the tabs keeps the width of its tabs
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)            # Tab goes on to the tabs, not to what scrolls them
        self.setStyleSheet('QScrollArea { background: transparent; border: none; }\n'
                           'QScrollArea > QWidget > QWidget { background: transparent; }')

    def wheelEvent(self, event):
        bar = self.horizontalScrollBar()
        step = event.angleDelta().y() or event.angleDelta().x()
        if bar.maximum() > bar.minimum() and step:
            bar.setValue(bar.value() - step)
            event.accept()
            return
        super().wheelEvent(event)


class _Row(QWidget):
    """The row of the tabs in the strip (``LobbyWindow.tab_row``): as long as its tabs ask, whenever its layout has
    run.  A tab asks by its size hint, and that is not the same the moment the tab is made and once the style
    sheet's font is the tab's -- so the row does not take the hint once: each time a tab's size changes its mind
    the layout asks to run again, and the row is sized to what its tabs ask then, and ``sized`` is called: the
    strip is made as long, to its room."""

    sized = None

    def event(self, event):
        got = super().event(event)                 # a layout request has run the layout by now
        if event.type() == QEvent.LayoutRequest:
            self.fit()
        return got

    def fit(self, notify=True):
        """As long as its tabs ask, and laid out again at that length; then ``sized`` is called, unless the caller
        goes on to do what it does (``LobbyWindow._place_strip``)."""
        self.layout().activate()
        hint = self.sizeHint()
        if self.size() != hint:
            self.resize(hint)
        if notify and self.sized is not None:
            self.sized()


class _Header(QFrame):
    """The lobby's header (``LobbyWindow._build_header``).  Its ``place`` is called with its width whenever its
    layout has run -- the name of the app may have changed its width, and the strip of the tabs stands 24 after it
    -- and whenever it is made another size."""

    place = None

    def event(self, event):
        got = super().event(event)                 # a layout request has run the layout by now
        if event.type() == QEvent.LayoutRequest and self.place is not None:
            self.place(self.width())
        return got

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.place is not None:
            self.place(self.width())

class _Holder(QWidget):
    """The page of one window on the page of the battle (``LobbyWindow._open_window``): the window in the middle of
    it at its own size -- Qt cannot scale a tree of widgets laid out by coordinates; where the page is smaller than
    what the window needs, the page scrolls.  (Until the redesign of 2026-12-12 the panel of the window's menu
    stood at its left here, with air on either side of the two, and a battle's page was 1252 wide.)"""

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.setObjectName('BattleHolder')
        self.window = window
        window.setParent(self)
        self.setMinimumSize(*WINDOW)
        self._stand()

    def _stand(self):
        """The window in the middle of the page."""
        self.window.move((self.width() - WINDOW[0]) // 2, (self.height() - WINDOW[1]) // 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._stand()


class _Page(QScrollArea):
    """The page of the battle (``LobbyWindow.battle_page``): a scroll area that the focus does not move to the right.

    Qt's scroll area, when the focus moves along the chain through it, makes the widget that got the focus visible
    with 50 px of margin round it (``QScrollArea::focusNextPrevChild``).  While the panel of the menu stood at the
    window's left (until the redesign of 2026-12-12) a battle's page was wider than what it showed, and the focus
    walks the slots when an action is sent (each is disabled while the one before it had the focus): it reached the
    last slot, at the window's right edge, and took the page to its right end -- the panel out of view, in every
    battle once its lead was chosen (found in a real battle, 2026-12-07).  Now the page is narrower than the window
    only where the lobby is smaller than the window.  Where the page
    was, it stays; to the left, and up and down, Qt's rule is kept (tests/test_ui_lobby.py BattlePageTests)."""

    def focusNextPrevChild(self, towards_next):
        bar, was = self.horizontalScrollBar(), self.horizontalScrollBar().value()
        moved = super().focusNextPrevChild(towards_next)
        bar.setValue(min(was, bar.value()))
        return moved


class _Open:
    """A window on the page of the battle and what the lobby keeps with it: ``window``, the ``holder`` that
    stands for it on the stack (the window in the middle of it), its ``tab`` and its ``number`` (``None`` for
    the replay).  ``waiting`` and ``over`` are what ``LobbyWindow._poll_windows`` last read of the window."""

    def __init__(self, window, holder, number):
        self.window, self.holder, self.number = window, holder, number
        self.tab = None
        self.waiting, self.over = False, False


class LobbyWindow(QMainWindow):
    """The lobby: a header, a sidebar (the quick area of a battle and the navigation), the
    pages of the main area and a status bar.

    ``settings`` keeps what is the lobby's own (whether the sidebar is folded); the set-up
    of the battle is kept by the dialog where it always was.  ``setup_settings`` is the
    dialog's, as ``TeamSelectionDialog`` takes it.

    ``mode`` is against the computer (``'pve'``) or online (``'pvp'``); ``launch_state`` says
    whether a window is being started (``'starting'``: Start does nothing), is on the page of the
    battle (``'in_battle'``: one at least; another may be started, in a tab of its own), could not
    be (``'failed'``: ``error`` says why) or none of these (``'idle'``).

    ``games`` are the games besides the battle that the lobby lists (``ui/games.py``): a row each where the
    game is checked out, and a page made the first time its row is clicked."""

    def __init__(self, settings=None, setup_settings=None, parent=None, games=GAMES):
        super().__init__(parent)
        self.games = tuple(games)            # in the order of their rows
        self._game_pages = {}                # a game's page -> ``(game, the scroll area it is on)``, from its first show
        self._game_on = {}                  # a game's page -> whether a game is on it (what the page said: Game.playing)
        self.setObjectName('LobbyRoot')
        self.setWindowTitle('Pokémon Battle Env')
        self.setWindowIcon(QIcon(client_ui.path + 'avatar.png'))
        self._settings = settings if settings is not None else QSettings('Pokemon_Battle_Env', 'lobby')
        self._setup_settings = setup_settings
        self.page, self.collapsed = 'home', False
        self.folded_for_battle = False      # the sidebar is folded because a battle's page is on show, not because the player folded it
        self.mode = 'pve'                   # 'pve' (against the computer) or 'pvp' (online); not remembered
        self.launch_state = 'idle'          # see ``LAUNCH_STATES``
        self.error = ''                     # why the last battle could not be started, '' when it could
        self._windows = []                 # ``_Open``: the windows on the page of the battle, in the order they were opened
        self._active = None                # the one on show
        self._next_number = 1              # the next battle opened is 对战 this (the replay has no number)
        self._chips = []
        self._closing = False              # the lobby itself is closing: its windows go with it
        self._watch = QTimer(self)         # looks at the windows four times a second (``_poll_windows``)
        self._watch.setInterval(250)
        self._watch.timeout.connect(self._poll_windows)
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
        header = _Header()
        header.setObjectName('LobbyHeader')
        header.setFixedHeight(HEADER_HEIGHT)
        box = QHBoxLayout(header)
        box.setContentsMargins(16, 0, 16, 0)
        box.setSpacing(12)
        mark = QLabel()
        mark.setFixedSize(32, 32)
        mark.setPixmap(QPixmap(client_ui.path + 'avatar.png').scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.brand = brand = QLabel('Pokémon Battle Env')
        brand.setObjectName('Brand')
        self.header_badge = badge = QLabel('GEN VII · USUM')
        badge.setObjectName('GenBadge')
        badge.setToolTip('引擎只有这一种世代和模式')
        box.addWidget(mark, 0, Qt.AlignVCenter)
        box.addWidget(brand, 0, Qt.AlignVCenter)
        box.addStretch()
        box.addWidget(badge, 0, Qt.AlignVCenter)
        # The strip of the tabs of the battles is in the header, on its line (the line under the header: the strip
        # is 28 and stands with its bottom edge on it), on show from the second window on.  It is not in the
        # layout: ``_place_strip`` says where it stands -- at the main area's left edge, or after the name of the
        # app where that is further to the left, and never past the header's badge.  (It was over the page of the
        # battle, which made the window's page 28 shorter.)
        self.battle_tabs = _Strip(header)
        self.battle_tabs.setObjectName('BattleTabs')
        self.tab_row = _Row()
        self.tab_row.setObjectName('BattleTabRow')
        self.tab_box = QHBoxLayout(self.tab_row)
        self.tab_box.setContentsMargins(0, 0, 0, 0)
        self.tab_box.setSpacing(4)                          # lobby.css .battle-tabs: 4 between the tabs
        self.tab_box.addStretch()
        self.battle_tabs.setWidget(self.tab_row)
        self.battle_tabs.setVisible(False)
        header.place = self._place_strip
        self.tab_row.sized = lambda: self._place_strip(fit=False)     # the row has just sized itself
        return header

    def _place_strip(self, width=None, fit=True):
        """Where the strip of the tabs stands in the header, as the page places it (app.js place_strip): on show from
        the second window on, on the header's line; it begins at the main area's left edge, or 24 after the name of the
        app where that is further to the left (the sidebar folded); it is as long as its tabs, to where it would end
        20 before the header's badge (120 at the least) -- more tabs than that scroll in it.  ``width``: the lobby's,
        as the header's is the same.  ``fit``: the row of the tabs is sized to its tabs first, unless it is this that
        asks (it has just sized itself)."""
        strip, row = self.battle_tabs, self.tab_row
        if fit:
            row.fit(notify=False)               # as long as its tabs ask (a scroll area keeps the width it was given)
        brand = self.brand.geometry()
        after_brand = brand.right() + 1 if brand.width() > 0 else 16 + 32 + 12 + self.brand.sizeHint().width()
        left = max(16 + (RAIL_WIDTH if self.collapsed else SIDEBAR_WIDTH) + 24, after_brand + 24)
        room = max(120, (width if width is not None else self.header.width()) - 16 - self.header_badge.sizeHint().width()
                   - left - 20)
        strip.setGeometry(left, HEADER_HEIGHT - 1 - strip.height(), min(row.width(), room), strip.height())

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
        # the other games (ui/games.py): a row each, after 对战中心, only where the game is checked out -- the status
        # bar says how to get one that is not.  A game's page is made when its row is first clicked.
        self.nav_games = []
        for game in self.games:
            if not game.checked_out():
                continue
            item = NavItem(game.page, game.name, icon=game.icon)
            item.clicked.connect(lambda checked=False, game=game: self.show_page(game.page))
            self.nav_games.append(item)
        self.nav_replay = NavItem(None, '回放', closable=True, only_when_checked=True)
        self.nav_replay.setToolTip('打开回放窗口')
        # the row of the page of the battles: on show while a battle is on it; its cross closes the window
        # on it while there is one (with more, each tab of the page has its own)
        self.nav_battle = NavItem('battle', PAGES['battle'][0], closable=True)
        self.nav_battle.setVisible(False)
        self.nav_battle.closeClicked.connect(self.close_battle)
        self.nav_replay.closeClicked.connect(self.close_battle)
        for item in (self.nav_home, self.nav_center):
            item.clicked.connect(lambda checked=False, page=item.page: self.show_page(page))
        self.nav_battle.clicked.connect(lambda checked=False: self.show_battles())
        self.nav_replay.clicked.connect(self.open_replay)
        for item in self.nav_rows():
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

        # the battle windows: a page too (docs/LOBBY.md, section 3).  Each window is 1130 × 744 and stands at
        # its own size -- Qt cannot scale a tree of widgets laid out by coordinates -- in the middle of
        # the page (_Holder); where the main area is smaller the page scrolls, as this one does.  Several can be on the page at once,
        # each in a tab of its own: the tabs are in the lobby's header (the strip there is on show while
        # there are two or more), and the stack under it holds the one on show.
        self.battle_page = _Page()
        self.battle_page.setObjectName('BattlePage')
        self.battle_page.setWidgetResizable(True)
        self.battle_page.setFrameShape(QFrame.NoFrame)
        self.battle_page.setFocusPolicy(Qt.NoFocus)
        self.battle_stack = QStackedWidget()       # one page per window; nothing in it until one is opened
        self.battle_page.setWidget(self.battle_stack)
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
        # a game whose repository is not checked out has no row (nothing is shown greyed out): its one sentence here.
        # Of the facts it is the one that yields where the bar is too narrow (the least window, and the assets missing
        # as well): it is elided then, whole in its tool tip.
        self.lbl_games = ElidedLabel(' '.join(game.missing for game in self.games if not game.checked_out()))
        self.lbl_games.setVisible(bool(self.lbl_games.text()))
        self.lbl_versions = QLabel('Python %s · Qt %s' % (platform.python_version(), qVersion()))
        for label in (self.lbl_assets, self.lbl_presets, self.lbl_games, self.lbl_versions):
            label.setObjectName('StatusFact')
        for widget in (self.lbl_asset_dot, self.lbl_assets, self.lbl_presets, self.lbl_games):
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

    def nav_rows(self):
        """Every row of the navigation, in its order: the lobby's, the games' (``self.nav_games``), and the
        battles' and the replay's last."""
        return (self.nav_home, self.nav_center) + tuple(self.nav_games) + (self.nav_replay, self.nav_battle)

    def game(self, page):
        """The game whose page is ``page`` (``None`` when it is not a game's)."""
        return next((one for one in self.games if one.page == page), None)

    def show_page(self, page):
        """Show the page ``page`` of the main area: ``'home'`` (the lobby), ``'center'`` (the battle
        centre), ``'battle'`` (the battle window, a battle or the replay: the row of the navigation
        that stands for it is the one marked), or a game's (``self.games``): its page is made the first
        time it is shown -- that is when the game is loaded."""
        if page not in self._page_index:
            game = self.game(page)
            if game is None or not game.checked_out():
                raise ValueError('no such page: %r' % (page,))
            opened = game.open(self.pages, lambda: self.show_page('home'))
            self.pages.addWidget(opened)
            self._page_index[page] = self.pages.count() - 1
            self._game_pages[page] = (game, opened)
            self._hear_playing(game, opened)
        was, self.page = self.page, page
        self._fold_for_battle(page, was)
        self.pages.setCurrentIndex(self._page_index[page])
        name, caption = self._words(page)
        self.lbl_page.setText(name)
        self.lbl_eyebrow.setText(caption)
        # the battle window (1130 × 744) has the whole page to itself: the page has no head -- and
        # a game's page has none while a game is on it (what the game's page said: ``_game_is_on``)
        self.head.setVisible(page != 'battle' and not self._game_on.get(page, False))
        on = self.battle_window
        for item in (self.nav_home, self.nav_center) + tuple(self.nav_games):
            item.setChecked(item.page == page)
        self.nav_battle.setChecked(page == 'battle' and on is not None and not on.replay_only)
        self.nav_replay.setChecked(page == 'battle' and on is not None and on.replay_only)
        self.nav_replay.update()             # its cross is on show only while its row is marked

    def _words(self, page):
        """``(name, caption)`` of the page's head: the battle's pages are ``PAGES``, a game's are its own."""
        game = self.game(page)
        return (game.name, game.caption) if game is not None else PAGES[page]

    def _hear_playing(self, game, opened):
        """Listen to a game's page for whether a game is on it, as the page is made (``Game.playing``: its signal, or
        ``None`` where the page says nothing)."""
        told = game.playing(opened) if game.playing is not None else None
        if told is not None:
            told.connect(functools.partial(self._game_is_on, game.page))

    def _game_is_on(self, page, on):
        """A game's page said whether a game is on it (``Game.playing``).  While one is, its page has no head, as the
        battle's page has none: the game has the whole height of the main area (2026-12-12, the user's sixth list,
        item 4).  What was said is kept: the page may be shown again while its game goes on elsewhere in the lobby."""
        self._game_on[page] = bool(on)
        if self.page == page:
            self.head.setVisible(not on)

    def _fold_for_battle(self, page, was):
        """The sidebar folds into its icon bar by itself while the page of a battle (a battle or the replay) is on
        show and unfolds when that page is left -- unless it was folded already, or the player folded or unfolded
        it themselves meanwhile (``set_collapsed`` forgets that the lobby folded it): the battle then has the
        main area to itself, and what it does not need -- the quick area, the whole of the navigation -- is out
        of its way (the design of 2026-12-12; the page's lobby.js ``fold_for_battle``).  Nothing is written to
        the settings."""
        if page == 'battle' and was != 'battle' and not self.collapsed:
            self._fold_sidebar(True)
            self.folded_for_battle = True
        elif page != 'battle' and was == 'battle' and self.folded_for_battle:
            self._fold_sidebar(False)
            self.folded_for_battle = False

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
        for item in self.nav_rows():
            item.set_rail(collapsed)
            self.nav_box.setAlignment(item, align)
        self.btn_collapse.set_rail(collapsed)
        box.setAlignment(self.btn_collapse, align)
        self._place_strip()                        # where the main area begins is another place now
        # The rows of the navigation are laid out at once, in the step of the fold: a row's words are back, or gone,
        # with its width (a press on a row the moment after is read where the row is now -- the room of its cross is
        # counted from the width it has).
        box.activate()

    def set_collapsed(self, collapsed=True):
        """Fold the sidebar into an icon bar 64 wide, or unfold it.  It is remembered: the
        settings are written here and only here, so a lobby that is opened and closed writes
        nothing."""
        self._fold_sidebar(collapsed)
        self.folded_for_battle = False                # the player's own fold or unfolding: no longer the lobby's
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
            match = d.match_tier()
            if match in TIER_RANK and d.tier() in TIER_RANK and TIER_RANK[match] > TIER_RANK[d.tier()]:
                self._chip('跨分级匹配 %s · 推荐 %s' % (TIER_LABELS[match], TIER_LABELS[d.tier()]),
                           tone='warn', actionable=True)
        elif level is not None and level != 'genius':
            self._chip('对手 %s（默认 Genius）' % AI_LEVEL_NAMES.get(level, level))
        self.btn_start.setText(START_TEXT[self.mode])
        # the quick area's Start is the battle centre's: off as well while its set-up is taken, and while a
        # window is being started.  Windows on the page of the battle do not keep another from being
        # started: it gets a tab of its own.
        self.btn_start.setEnabled(d.can_submit() and self.launch_state != 'starting')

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
        while a window is being started."""
        if self.launch_state == 'starting':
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
        """The window on show on the page of the battle (a battle's or the replay's), or ``None``."""
        return self._active.window if self._active is not None else None

    @property
    def windows(self):
        """The windows on the page of the battle, in the order they were opened."""
        return [opened.window for opened in self._windows]

    def show_battles(self):
        """The row of the battles in the navigation was pressed: the page of the battle is on show with a battle on it
        -- the window that was on show, or, while that was the replay, the last battle opened."""
        if self._active is not None and self._active.number is not None:
            self.show_page('battle')
        elif self._windows:
            self._show_window([opened for opened in self._windows if opened.number is not None][-1])

    def _entry_of(self, window):
        for opened in self._windows:
            if opened.window is window:
                return opened
        return None

    def open_local(self, setup):
        """Start a battle on this machine from ``setup`` (what the dialog hands out) in a window of its own on
        the page of the battle.  When the battle cannot be built the lobby stays as it was, the reason in the
        quick area."""
        client = Client(1)
        window = BattleWindow(client, 1, ask_setup=False, embedded=True)
        window.closing.connect(self._window_closing)
        try:
            client.start_local_battle(setup.team, setup.ai_level)
        except Exception as e:                # the set-up came out of the dialog: a defect, not something to correct
            window.close()                    # the lobby is as it was (the page was not shown yet)
            self._fail(e)
            return
        self.launch_state = 'in_battle'
        self._open_window(window)

    def open_online(self, setup):
        """Go online with the team of ``setup`` (what the dialog hands out), as the battle window's own Connect
        does: asked where to log in first.  The login cancelled, the lobby is as it was and a battle may be
        started again.  Otherwise the battle window is on the page of the battle, in a tab of its own, and
        connects with the team; why the server cannot be reached -- or turns this login away: an account is
        online once -- is said in that window's log, as it is there."""
        self._refresh_quick()
        team_tier = setup.team.effective_team_tier()
        login = LoginDialog(self, team_tier=team_tier, match_tier=setup.team.match_tier)
        if not login.exec_():
            self.launch_state = 'idle'
            self.setup.rearm()                # the set-up was not used
            self._refresh_quick()
            return
        username, password, host, port = login.get_user_info()
        chosen_match = login.match_tier()
        team = setup.team.with_match_tier(chosen_match) if chosen_match in TIERS else setup.team
        client = Client(0)
        window = BattleWindow(client, 0, online=True, embedded=True)
        window.closing.connect(self._window_closing)
        window.flush_ui()                 # the prompt says what the seat knows before the first message (issue 155)
        try:
            client.set_pending_team_choice(team)
            client.connect_to_server(host, int(port), username, password)   # the dialog checked the port
            # connectToHost is asynchronous: the window says so until it is connected or failed
            window.connect_button.setText('Connecting...')
            window.connect_button.setEnabled(False)
        except Exception as e:
            window.close()
            self._fail(e)
            return
        self.launch_state = 'in_battle'
        self._open_window(window)

    def open_replay(self, *args):
        """The row of the replay in the navigation was pressed: a file of a replay is asked for first (there is no
        Load in a window of the replay: ui/lobby.py and app.desktop.run_client_replay ask so), then it is on the page
        of the battle in a tab of its own -- in the window of the replay that is on that page already, which is
        the one on show, or in a new one.  No file chosen, or one that is no replay (said under 'Open replay'):
        the lobby is as it was."""
        file_name, snapshots = client_ui.ask_replay_file(self)
        if file_name is None:
            return
        for opened in self._windows:
            if opened.window.replay_only:
                self._show_window(opened)     # it is on the page already: shown, and the file takes the place of what it showed
                opened.window.open_replay(file_name, snapshots)
                return
        client = Client(0)
        window = BattleWindow(client, 0, online=False, replay_only=True, embedded=True)
        window.closing.connect(self._window_closing)
        self.launch_state = 'in_battle'
        self._open_window(window)
        window.open_replay(file_name, snapshots)

    def _open_window(self, window):
        """The window (a battle's or the replay's) gets a tab and a page of its own on the page of the battle and
        is the one on show.  The set-up it was handed is given back: the next Start hands out another."""
        holder = _Holder(window)                   # the window in the middle of the page
        self.battle_stack.addWidget(holder)
        number = None
        if not window.replay_only:
            number, self._next_number = self._next_number, self._next_number + 1
        opened = _Open(window, holder, number)
        opened.tab = BattleTab('回放' if number is None else '对战 %d' % number, self.tab_row,
                               waits=number is not None)
        opened.tab.clicked.connect(lambda checked=False, opened=opened: self._show_window(opened))
        opened.tab.closeClicked.connect(window.close)
        self.tab_box.insertWidget(self.tab_box.count() - 1, opened.tab)      # before the stretch
        self._place_strip()                                                    # the row is longer
        self._windows.append(opened)
        window.over.connect(lambda who: self._poll_windows())
        self._show_window(opened)
        self._watch.start()
        self.setup.rearm()                       # what this window was handed is handed out no more
        self._refresh_quick()
        self._windows_changed()

    def _show_window(self, opened):
        """``opened`` is the window on show on the page of the battle, and that page is the one on."""
        self._active = opened
        self.battle_stack.setCurrentWidget(opened.holder)
        self.show_page('battle')
        self._poll_windows()

    def _poll_windows(self):
        """What the tabs and the row of the battles say of their windows, read from the windows as they are:
        the tab of the window on show is marked; a dot leads the name of a window that waits for the user while
        another one is on show; the name of one whose battle is over is muted; the row counts the ones that
        wait.  ``_watch`` runs it while windows are on the page, and it runs whenever one comes, goes or is
        shown."""
        waiting = 0
        for opened in self._windows:
            window = opened.window
            opened.waiting = opened.number is not None and window.action_required in WAITING
            opened.over = bool(window._battle_over)
            tab = opened.tab
            tab.setChecked(opened is self._active)
            tab.waiting = opened.waiting and opened is not self._active
            tab.over = opened.over
            waiting += tab.waiting
            tab.update()
        self.nav_battle.set_badge(waiting)

    def _window_closing(self, window):
        """A window on the page of the battle is closing (the cross of its tab, or of the row; the lobby's own
        closing).  Its tab and its page go; the one before it is shown, else the one after.  With none left
        the lobby is on its own page again, and a battle may be started from it as before."""
        opened = self._entry_of(window)
        if opened is None:
            return
        at, was_active = self._windows.index(opened), opened is self._active
        self._windows.remove(opened)
        self.tab_box.removeWidget(opened.tab)
        opened.tab.setParent(None)
        opened.tab.deleteLater()
        self.battle_stack.removeWidget(opened.holder)
        opened.holder.deleteLater()              # with the window in it: deleted once this event is over
        if not self._windows:
            self._active = None
            self.launch_state = 'idle'
            self._watch.stop()
            # a window may have opened the set-up dialog for a rematch: what it kept there is kept where this
            # dialog reads
            self.setup.reload_settings()
            self._refresh_quick()
            if not self._closing:
                self.show_page('home')
                self.raise_()
                self.activateWindow()
        elif was_active:
            self._show_window(self._windows[max(0, at - 1)])
        self._windows_changed()

    def _windows_changed(self):
        """A window came or went: the strip is on show while there are two or more; the row of the battles while
        there is one, with its cross only while that one is what it closes."""
        battles = [opened for opened in self._windows if opened.number is not None]
        self.battle_tabs.setVisible(len(self._windows) >= 2)
        self._place_strip()                        # the row of the tabs is another length now
        self.nav_battle.setVisible(bool(battles))
        self.nav_battle.set_cross_allowed(len(battles) == 1)
        self._poll_windows()                        # the marks and the count are of the windows there are now
        if self._windows:                           # the rows are marked anew for the page on (the lobby may be closing)
            self.show_page(self.page)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_strip(event.size().width())    # the header's width is the window's: the strip's room is known now

    def close_battle(self):
        """The cross on a row of the navigation: the window that row stands for is closed, as a window of its own
        was by its close button -- a battle's (the one there is; with several, each tab has its own cross) or
        the replay's."""
        replay_only = self.sender() is self.nav_replay
        for opened in list(self._windows):
            if bool(opened.window.replay_only) == replay_only:
                opened.window.close()

    def closeEvent(self, event):
        """The lobby closes: the windows on the page of the battle go with it, and their battles with that (their
        threads would keep the process up)."""
        self._closing = True
        for window in self.windows:
            window.close()
        for game, opened in self._game_pages.values():      # what is on the games' pages goes with it too
            if game.close is not None:
                game.close(opened)
        self._closing = False
        super().closeEvent(event)
