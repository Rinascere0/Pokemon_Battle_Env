# -*- coding: utf-8 -*-
"""The small drawn controls of the battle window (``main/client_ui.py``): the icon buttons under the
moves (``ui/fx_player.py`` fills them: Animation, Sound, Speed) and the drawer that holds the menu of
the battle (Forfeit, Rematch, Replay, Load, and online Connect) at the right edge of the window.

The drawer is a tab 18 × 88 on the window's right edge.  The pointer on it shows the menu: the panel
slides over the right part of the log.  The pointer leaving it takes the menu away again, unless the
tab was clicked: then it is pinned, the panel stays, and the window gives it room (the log and the
condition panel are that much narrower: ``docked`` says which it is).  A click on the tab again
unpins it.

The icons are drawn (``main/setup_theme.draw_icon``), not taken from a font; the page draws the same
figures (``web/setup.js``).
"""
from PyQt5.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QIcon, QPainter, QPen
from PyQt5.QtWidgets import QAbstractButton, QFrame, QToolButton, QVBoxLayout, QWidget

from main import setup_theme

LIGHT, DIM = '#F4F6FC', '#6B7186'       # an icon as it is, and as it is where it cannot be pressed
ACCENT = '#4a6cf0'                      # the ground of what is on (a ticked box)


ICON = 26                              # the side of an icon button; its icon is 2 less (the border)


def icon_button(name, kind, parent=None, tip=''):
    """A square button with one drawn icon: the Animation, Sound and Speed buttons of the battle
    window.  Checkable ones (the caller says so) show that they are on by their ground, as a ticked
    box does; an icon is greyed where its button cannot be pressed."""
    button = QToolButton(parent)
    button.setObjectName(name)
    button.setFixedSize(ICON, ICON)
    button.setIconSize(QSize(ICON - 2, ICON - 2))
    button.setToolTip(tip)
    set_icon(button, kind)
    return button


def set_icon(button, kind):
    """The icon of ``button`` (made by ``icon_button``) is ``kind`` from now on."""
    if getattr(button, '_icon_kind', None) == kind:
        return
    button._icon_kind = kind
    icon = QIcon()
    for mode, colour in ((QIcon.Normal, LIGHT), (QIcon.Active, LIGHT), (QIcon.Disabled, DIM)):
        icon.addPixmap(setup_theme.icon(kind, colour, ICON - 2), mode)
    button.setIcon(icon)


def icon_kind(button):
    """The icon ``button`` shows (the ``kind`` ``icon_button`` or ``set_icon`` gave it)."""
    return getattr(button, '_icon_kind', None)


class Handle(QAbstractButton):
    """The tab of the drawer: two chevrons that point to where the panel comes out, and under them,
    upright, the word MENU.  It is to be seen as a button at a glance: its ground is tinted with the
    accent colour, lighter while the pointer is on it (a grey tab with a grip on it was not found: the
    user looked for the menu and saw nothing to press).  Pinned, the chevrons point the other way and
    the tab is a mark of the accent colour."""

    LABEL = 'MENU'
    LABEL_PX, LABEL_SPACE = 9, 1.2     # the word: 9 px high, its letters 1.2 px apart
    TINT, TINT_EDGE = (74, 108, 240, 70), (122, 148, 255, 140)              # the accent colour, faint
    TINT_ON, TINT_EDGE_ON = (74, 108, 240, 150), (170, 188, 255, 200)       # the pointer on it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('DrawerHandle')
        self.pinned = False
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip('Battle menu')
        self.setFocusPolicy(Qt.TabFocus)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        under = self.underMouse() or self.isDown() or self.hasFocus()
        if self.pinned:
            ground, edge, colour = QColor(ACCENT), QColor(255, 255, 255, 48), '#FFFFFF'
        elif under:
            ground, edge, colour = QColor(*self.TINT_ON), QColor(*self.TINT_EDGE_ON), LIGHT
        else:
            ground, edge, colour = QColor(*self.TINT), QColor(*self.TINT_EDGE), LIGHT
        painter.setPen(QPen(edge, 1.0))
        painter.setBrush(ground)
        painter.drawRoundedRect(QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0), 7.0, 7.0)
        painter.save()
        painter.translate((self.width() - 12) // 2, 9)
        setup_theme.draw_icon(painter, 'chevrons_right' if self.pinned else 'chevrons', colour, 12.0)
        painter.restore()
        self._paint_label(painter, colour)

    def _paint_label(self, painter, colour):
        """``LABEL`` upright in the lower part of the tab, centred both ways: the tops of the letters
        to the window's right edge."""
        font = QFont(self.font())
        font.setPixelSize(self.LABEL_PX)
        font.setWeight(QFont.Bold)
        font.setLetterSpacing(QFont.AbsoluteSpacing, self.LABEL_SPACE)
        metrics = QFontMetricsF(font)
        advance = metrics.horizontalAdvance(self.LABEL)
        top = 9 + 12 + 6                                       # under the chevrons
        start = top + max(0.0, (self.height() - top - 8 - advance) / 2.0)
        painter.setFont(font)
        painter.setPen(QColor(colour))
        painter.save()
        painter.translate(self.width() / 2.0 - (metrics.ascent() - metrics.descent()) / 2.0, start)
        painter.rotate(90)
        painter.drawText(QPointF(0, 0), self.LABEL)
        painter.restore()


class Drawer(QWidget):
    """The menu of the battle at the right edge of the window (the module's docstring).  The buttons
    are added with ``add_button``, in the order they are shown."""

    HANDLE_W, HANDLE_H = 18, 88         # the tab
    PANEL_W = 156                       # the panel with the buttons, the tab not counted
    PAD = 12
    ROOM = PANEL_W + HANDLE_W           # what the pinned drawer takes of the column of the log
    LEAVE_MS = 240                      # how long the menu stays after the pointer left it

    docked = pyqtSignal(bool)           # pinned (True): the window gives the drawer room; unpinned: it takes it back

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName('BattleDrawer')
        self.handle = Handle(self)
        self.panel = QFrame(self)
        self.panel.setObjectName('DrawerPanel')
        self.box = QVBoxLayout(self.panel)
        self.box.setContentsMargins(self.PAD, self.PAD, self.PAD, self.PAD)
        self.box.setSpacing(8)
        self._buttons = []
        self._pinned = False
        self._shown = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.LEAVE_MS)
        self._timer.timeout.connect(self._left)
        self.handle.clicked.connect(self.toggle_pinned)
        self._lay(False)
        self.raise_()

    # ---- what it holds ------------------------------------------------------------------------------------

    def add_button(self, button):
        """A button of the menu, under the ones already in it.  Its width is the panel's inside, its
        height stays what the button was made with."""
        button.setParent(self.panel)
        button.setMinimumWidth(self.PANEL_W - 2 * self.PAD)
        button.setMaximumWidth(self.PANEL_W - 2 * self.PAD)
        self.box.addWidget(button)
        self._buttons.append(button)
        self._lay(self._shown)

    def buttons(self):
        return list(self._buttons)

    # ---- shown, pinned ------------------------------------------------------------------------------------

    @property
    def pinned(self):
        return self._pinned

    @property
    def shown(self):
        """The panel is on show (the pointer is on the drawer, or it is pinned)."""
        return self._shown

    def toggle_pinned(self):
        self.set_pinned(not self._pinned)

    def set_pinned(self, pinned):
        pinned = bool(pinned)
        if pinned == self._pinned:
            return
        self._pinned = pinned
        self.handle.pinned = pinned
        self.handle.setToolTip('Battle menu: pinned. Click to unpin.' if pinned else 'Battle menu')
        self._timer.stop()
        if pinned:
            self._show()
        self.docked.emit(pinned)
        self.handle.update()
        if not pinned:
            self._timer.start()             # it goes when the pointer leaves it

    def _show(self):
        if self._shown:
            return
        self._shown = True
        self._lay(True)
        self.raise_()
        self.update()

    def _hide(self):
        if not self._shown or self._pinned:
            return
        self._shown = False
        self._lay(False)
        self.update()

    def _left(self):
        """The pointer left the drawer a moment ago: the menu goes, unless it came back or the
        drawer is pinned."""
        if not self._pinned and not self.underMouse():
            self._hide()

    def enterEvent(self, event):
        self._timer.stop()
        self._show()

    def leaveEvent(self, event):
        self._timer.start()

    # ---- where it stands ----------------------------------------------------------------------------------

    def _lay(self, shown):
        """The drawer is the tab alone, or the panel with the tab at its right end, upright in the
        middle of the window's right edge.  (The whole of it is one widget: a child widget is not
        reached by the pointer outside its parent.)"""
        window = self.parentWidget()             # the battle window, a window of its own or a page of the lobby
        height = self.panel.sizeHint().height()
        middle = window.height() // 2
        if shown:
            height = max(self.HANDLE_H, height)
            self.setGeometry(window.width() - self.ROOM, middle - height // 2, self.ROOM, height)
            self.panel.setGeometry(0, (self.height() - height) // 2, self.PANEL_W, height)
        else:
            self.setGeometry(window.width() - self.HANDLE_W, middle - self.HANDLE_H // 2,
                             self.HANDLE_W, self.HANDLE_H)
            self.panel.setGeometry(0, 0, 0, 0)
        self.panel.setVisible(shown)
        self.handle.setGeometry(self.width() - self.HANDLE_W, middle - self.y() - self.HANDLE_H // 2,
                                self.HANDLE_W, self.HANDLE_H)

    def paintEvent(self, event):
        # Closed, the tab is all there is of the drawer, and it paints itself (Handle.paintEvent).
        # Open, the panel is a box with the tab at its right end.
        if not self._shown:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        painter.setBrush(QColor(22, 24, 34, 252))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), 9.0, 9.0)
