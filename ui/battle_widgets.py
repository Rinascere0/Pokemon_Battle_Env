# -*- coding: utf-8 -*-
"""The small drawn controls of the battle window (``main/client_ui.py``): the icon buttons at the field's top
right (``ui/fx_player.py`` fills them: Animation, Sound, Speed), the panel that holds the menu of the battle
(Forfeit, Rematch, Replay, and online Connect) beside the window, and the window of its own the two stand in.

The menu is a panel outside the window's left edge, flush with it, always on show (2026-12-07; before there was
a drawer at the right edge of the window, shown while the pointer was on its tab).  The window is fixed at
1130 x 720 and what stands outside it is not its own, so the panel is made where the two have room: the lobby
makes one for each battle's window on its page of the battle (``menu_panel``: ui/lobby.py), and a window of its
own (``python run.py --menu``) is shown in a ``Frame``.  A window of the replay has no menu: the lobby's row of the
replay asks for the file.  The panel is 110 wide, its buttons (84 x 28) in a column, its middle level with the
middle of the window's first row of the moves; ``AIR`` is left on either side of the panel and the window.

The icons are drawn (``main/setup_theme.draw_icon``), not taken from a font; the page draws the same figures
(``web/setup.js``).
"""
from PyQt5.QtCore import QSize
from PyQt5.QtGui import QCursor, QIcon
from PyQt5.QtWidgets import QApplication, QFrame, QToolButton, QVBoxLayout, QWidget

from main import setup_theme

LIGHT, DIM = '#F4F6FC', '#6B7186'       # an icon as it is, and as it is where it cannot be pressed
ACCENT = '#4a6cf0'                      # the ground of what is on (a ticked box)

ICON = 26                              # the side of an icon button; its icon is 2 less (the border)
WINDOW = (1130, 720)                   # the battle window's own size (QWidget#ClientRoot: setFixedSize)


def icon_button(name, kind, parent=None, tip='', side=ICON):
    """A square button with one drawn icon: the Animation, Sound and Speed buttons of the battle
    window (``side`` the side of the square; its icon is 2 less, the border).  Checkable ones (the caller
    says so) show that they are on by their ground, as a ticked box does; an icon is greyed where its
    button cannot be pressed."""
    button = QToolButton(parent)
    button.setObjectName(name)
    button._icon_side = side
    button.setFixedSize(side, side)
    button.setIconSize(QSize(side - 2, side - 2))
    button.setToolTip(tip)
    set_icon(button, kind)
    return button


def set_icon(button, kind):
    """The icon of ``button`` (made by ``icon_button``) is ``kind`` from now on."""
    if getattr(button, '_icon_kind', None) == kind:
        return
    button._icon_kind = kind
    side = getattr(button, '_icon_side', ICON)
    icon = QIcon()
    for mode, colour in ((QIcon.Normal, LIGHT), (QIcon.Active, LIGHT), (QIcon.Disabled, DIM)):
        icon.addPixmap(setup_theme.icon(kind, colour, side - 2), mode)
    button.setIcon(icon)


def icon_kind(button):
    """The icon ``button`` shows (the ``kind`` ``icon_button`` or ``set_icon`` gave it)."""
    return getattr(button, '_icon_kind', None)


def menu_stylesheet(font):
    """The panel of the menu and its four buttons, as the page has them (web/client.css .menu-panel and the
    buttons' rules).  The buttons are the window's own (their names here are their object names there:
    ConnectBtn, SurrenderBtn, RematchBtn, ReplayBtn); the style is set on the panel because it is not in
    the window, whose style sheet does not reach it."""
    return f"""
    QFrame#MenuPanel {{
        background-color: #1b1e2a;
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-right: none;
        border-top-left-radius: 12px;
        border-bottom-left-radius: 12px;
    }}
    QPushButton#ConnectBtn, QPushButton#SurrenderBtn, QPushButton#RematchBtn, QPushButton#ReplayBtn {{
        font-family: "{font}";
        font-size: 9pt;
        font-weight: 600;
        border-radius: 8px;
        padding: 0px 8px;
    }}
    QPushButton#ConnectBtn {{
        color: #f0f4ff;
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4a6cf0, stop:1 #3558d6);
        border: 1px solid rgba(255, 255, 255, 0.22);
    }}
    QPushButton#ConnectBtn:hover {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #5a7aff, stop:1 #4568e8);
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QPushButton#ConnectBtn:pressed {{
        background-color: #2f4cb8;
    }}
    QPushButton#SurrenderBtn {{
        color: #ffd0d0;
        background-color: rgba(180, 60, 70, 0.35);
        border: 1px solid rgba(255, 120, 130, 0.45);
    }}
    QPushButton#SurrenderBtn:hover:enabled {{
        background-color: rgba(200, 70, 82, 0.5);
        border: 1px solid rgba(255, 150, 160, 0.55);
    }}
    QPushButton#SurrenderBtn:pressed:enabled {{
        background-color: rgba(160, 50, 60, 0.55);
    }}
    QPushButton#SurrenderBtn:disabled {{
        color: rgba(255, 200, 200, 0.35);
        background-color: rgba(80, 45, 50, 0.35);
        border: 1px solid rgba(255, 100, 110, 0.15);
    }}
    QPushButton#RematchBtn {{
        color: #dff7ee;
        background-color: rgba(50, 140, 110, 0.4);
        border: 1px solid rgba(120, 220, 180, 0.45);
    }}
    QPushButton#RematchBtn:hover:enabled {{
        background-color: rgba(60, 160, 125, 0.52);
        border: 1px solid rgba(150, 235, 200, 0.55);
    }}
    QPushButton#RematchBtn:pressed:enabled {{
        background-color: rgba(40, 110, 88, 0.55);
    }}
    QPushButton#RematchBtn:disabled {{
        color: rgba(200, 230, 215, 0.3);
        background-color: rgba(45, 65, 58, 0.35);
        border: 1px solid rgba(100, 160, 130, 0.12);
    }}
    QPushButton#ReplayBtn {{
        color: #e8ecff;
        background-color: rgba(90, 110, 200, 0.38);
        border: 1px solid rgba(150, 170, 255, 0.42);
    }}
    QPushButton#ReplayBtn:hover:enabled {{
        background-color: rgba(105, 128, 220, 0.5);
        border: 1px solid rgba(170, 190, 255, 0.55);
    }}
    QPushButton#ReplayBtn:pressed:enabled {{
        background-color: rgba(70, 88, 170, 0.52);
    }}
    QPushButton#ReplayBtn:disabled {{
        color: rgba(210, 220, 245, 0.3);
        background-color: rgba(45, 52, 80, 0.35);
        border: 1px solid rgba(100, 120, 180, 0.15);
    }}
    QToolTip {{
        color: #1a1c26;
        background-color: #f2f4fa;
        border: 1px solid rgba(0, 0, 0, 0.12);
        border-radius: 6px;
        padding: 6px 8px;
        font-family: "{font}";
        font-size: 9pt;
    }}
"""


class MenuPanel(QFrame):
    """The menu of the battle beside its window: the window's four buttons in a column, as the page's panel is
    (web/client.css .menu-panel).  A window that is not online has three of them (Connect is not on show),
    and so is 116 high; online, 150.  It is put beside the window with ``stand``."""

    WIDTH, AIR = 110, 6                # the panel, and the air on either side of the panel and the window
    MIDDLE = 451                       # the panel's middle: the middle of the window's first row of the moves
    PAD_X, PAD_Y, GAP = 12, 9, 6       # its padding, and the space between its buttons (the 1px edge counts with them)
    BUTTON = (84, 28)                  # a button of it
    ROOM = WIDTH + 2 * AIR             # what the window and the panel take more than the window alone

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.setObjectName('MenuPanel')
        self.setStyleSheet(menu_stylesheet(window.font().family()))
        self._buttons = []
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(self.PAD_X, self.PAD_Y, self.PAD_X, self.PAD_Y)
        self.box.setSpacing(self.GAP)
        for button in (window.connect_button, window.surrender_button, window.rematch_button, window.replay_button):
            self.add_button(button)
        self.setFixedSize(self.WIDTH, self.sizeHint().height())

    def add_button(self, button):
        """A button of the menu, under the ones already in it: the panel's width less its padding, 28 high."""
        button.setParent(self)
        button.setFixedSize(*self.BUTTON)
        self.box.addWidget(button)
        self._buttons.append(button)

    def buttons(self):
        return list(self._buttons)

    def stand(self, x, y):
        """Beside a window that stands at (``x``, ``y``): flush with its left edge, its middle at ``MIDDLE``
        of the window's own pixels."""
        self.move(x - self.WIDTH, y + self.MIDDLE - self.height() // 2)


def menu_panel(window, parent=None):
    """The panel of the menu of ``window`` (a battle's), to stand at its left: the window's buttons go into it."""
    return MenuPanel(window, parent)


class Frame(QWidget):
    """The window of its own (``python run.py --menu``): the battle window in the middle, and, at the left of a
    battle's, the panel of its menu with ``AIR`` of air on either side of the two.  It is what is shown and
    closed: closing it closes the window (which stops its battle), and the window's own close closes it."""

    def __init__(self, window):
        super().__init__(None)
        self.setObjectName('BattleFrame')
        self.setStyleSheet('QWidget#BattleFrame { background-color: %s; }' % setup_theme.t('background'))
        self.window = window
        self.closing = False          # inside its own close event: the window's close does not close it again
        window.setParent(self)
        self.panel = None if window.replay_only else MenuPanel(window, self)
        self.setFixedSize(WINDOW[0] + (self.panel.ROOM if self.panel is not None else 0), WINDOW[1])
        self._stand()
        self.setWindowTitle(window.windowTitle())
        self.setWindowIcon(window.windowIcon())
        # In the middle of the screen the pointer is on.  A fixed corner, (300, 300), pushed the bottom of the
        # window off a screen 768 pixels high.
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is not None:
            self.move(screen.availableGeometry().center() - self.rect().center())
        window.show()

    def _stand(self):
        """The window in the middle of the frame (the window and the panel together, where there is one)."""
        x = (self.width() - WINDOW[0]) // 2 + (self.panel.WIDTH // 2 if self.panel is not None else 0)
        self.window.move(x, (self.height() - WINDOW[1]) // 2)
        if self.panel is not None:
            self.panel.stand(x, self.window.y())

    def closeEvent(self, event):
        """The frame is closed: its window is closed with it (which stops its battle).  The window's own close event
        closes the frame in its turn -- once: ``closing`` says this is that."""
        if self.closing:
            event.accept()
            return
        self.closing = True
        try:
            if self.window.isVisible():
                self.window.close()
        finally:
            self.closing = False
        event.accept()
