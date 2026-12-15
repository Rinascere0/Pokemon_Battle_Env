# -*- coding: utf-8 -*-
"""The drawn controls of the battle window (``ui/battle_window.py``) and where everything in it stands.

Since the redesign of 2026-12-12 (docs/plans/BATTLE_UI_DESIGN.md) the window (``WINDOW``, 1130 x 744) is a toolbar
over a board, as the page's window is:

  * the toolbar (``TOOLBAR``): at its left what the battle is (``#ModeLabel``: the tier) and the round
    (``#RoundBadge``), in the middle what the window is asked for (``#TurnPrompt``), at its right the three icon
    buttons of the animations (``ui/fx_player.py`` fills them: Animation, Sound, Speed), a figure of three dots
    (``#MoreButton``) with the menu of the battle behind it -- Connect (online), Forfeit, Rematch, Replay, in a list
    under the figure (``#BattleMenu``) -- and, once the battle is over, Rematch and Replay (and Connect) standing
    in the toolbar itself where the eye already is; a window of a replay, or one playing a replay, has its
    Replay/Stop there and nothing else of the menu (``Client_UI._sync_menu``).  Until the redesign the menu was a
    panel outside the window's left edge, always on show (``MenuPanel``: 2026-12-07), and before that a drawer.
  * the field (``FIELD``): the client's canvas, its widgets at the places they always had (the backdrop 12 under
    its top), in a box of its own under the toolbar.
  * under the field, in its column: the states of the field as chips (``#CondPanel``, on show only where there
    are any), the title of the moves with the two powers at its right where the one on the field can take them
    (``#MegaBtn``, ``#ZMoveBtn``: two small switches), the four move cards, two rows of two (``MoveCard``).
  * at the right: the battle log, under its head (``#LogHead``).
  * at the bottom, as wide as the window: the title of the team with a Poké Ball for its figure (``#SwitchLabel``)
    and the six team cards in a row (``TeamCard``).

The cards are painted here: a move's is a dark card with a strip of its type down its left edge, its name and
under that its type, its category and its PP; a team member's has its icon, its name and HP, its HP bar along the
bottom edge, its status condition as a tag set on the top right corner, and a lock where the one on the field
cannot be switched out.  What they say is the view model's (``ui/presenter.py``); the text of each button is what
it always was (the name and the second line), which the tool of the dumps reads.

The icons are drawn (``main/setup_theme.draw_icon``), not taken from a font; the page draws the same figures
(``web/setup.js``).
"""
from PyQt5.QtCore import QPoint, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QCursor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QFrame, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from ui.dialogs import setup_theme
from ui import format as ui_format
from ui import styles as ui_styles

LIGHT, DIM = '#F4F6FC', '#6B7186'       # an icon as it is, and as it is where it cannot be pressed
ACCENT = '#4a6cf0'                      # the ground of what is on (a ticked box)

ICON = 26                              # the side of an icon button; its icon is 2 less (the border)
BUTTON = 28                            # the side of a button of the toolbar

WINDOW = (1130, 744)                   # the battle window's own size (QWidget#ClientRoot: setFixedSize)
TOOLBAR = (0, 0, WINDOW[0], 40)        # the toolbar: the whole width of the window
# the field's box: the client's canvas -- its widgets keep their places, the backdrop 12 under the box's top --,
# 4 under the toolbar
FIELD = (0, TOOLBAR[3] - 8, 612, 382)
LEFT, COLUMN = 12, 600                 # where the field's column begins, and how wide it is
HP_INSET, HP_ROOM = 2, 96              # the HP bar stands 2 within its track and is at most 96 wide of the track's 150
STATES = (LEFT, FIELD[1] + FIELD[3] + 6, COLUMN, 28)            # the states of the field, under it
TITLE_H = 22                           # a section's title
MOVES_TITLE = (LEFT, STATES[1] + STATES[3] + 8, COLUMN, TITLE_H)
MOVE = (295, 76)                       # a move card
MOVES = [(LEFT, MOVES_TITLE[1] + TITLE_H + 6), (LEFT + MOVE[0] + 10, MOVES_TITLE[1] + TITLE_H + 6),
         (LEFT, MOVES_TITLE[1] + TITLE_H + 6 + MOVE[1] + 8), (LEFT + MOVE[0] + 10, MOVES_TITLE[1] + TITLE_H + 6 + MOVE[1] + 8)]
TEAM_TITLE = (LEFT, MOVES[2][1] + MOVE[1] + 8, WINDOW[0] - 2 * LEFT, TITLE_H)
SLOT = (176, 58)                       # a team card, as it is seen (TeamCard.TOP more is its tag's room)
SLOTS_Y = TEAM_TITLE[1] + TITLE_H + 4
SLOTS = [(LEFT + i * (SLOT[0] + 10), SLOTS_Y - 8) for i in range(6)]
LOG_HEAD = (612, FIELD[1] + 8, WINDOW[0] - 612 - LEFT, 28)
LOG = (612, LOG_HEAD[1] + LOG_HEAD[3], LOG_HEAD[2], TEAM_TITLE[1] - 6 - (LOG_HEAD[1] + LOG_HEAD[3]))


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


# ---- the cards ---------------------------------------------------------------------------------------------------


def _ink(rgb, alpha):
    """A colour of the page's tokens as Qt takes it: ``rgba(r, g, b, a)`` with ``a`` a share (0 to 1)."""
    return QColor(*[int(float(v)) for v in rgb.split(',')], int(round(255 * alpha)))


def _ground(painter, rect, radius, colour):
    painter.setBrush(QColor(colour))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(rect, radius, radius)


class _Card(QPushButton):
    """What the two cards have: their ground by how they stand, their edge, and their text in the window's font."""
    RADIUS = 10
    HOVER, PRESSED = '#2E3A4F', '#1F2836'

    def __init__(self, parent=None):
        super().__init__(parent)
        self._faint = False
        self._active = False

    def _stand(self):
        """``(ground, edge)`` of the card: as a card that can be clicked, under the pointer, pressed, or one that
        cannot be."""
        if self.isDown():
            return self.PRESSED, QColor(ui_styles.C_LINE)
        if self.underMouse() and self.isEnabled():
            return self.HOVER, QColor(120, 160, 255, 128)
        return ui_styles.C_CARD, QColor(ui_styles.C_LINE)

    def _card(self, painter, rect):
        """The card's ground and edge over ``rect`` (a QRectF); the one on the field has the accent's edge."""
        ground, edge = self._stand()
        if self._active:
            edge = QColor(ui_styles.C_ACCENT)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        if self._faint:
            painter.setOpacity(0.5)             # a Pokémon that fainted: its card is greyed (its icon too: QIcon's Disabled mode)
        _ground(painter, rect, self.RADIUS, ground)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(edge), 1))
        painter.drawRoundedRect(rect, self.RADIUS, self.RADIUS)
        if self._active:                        # the edge is a line within a line, and thick at the left
            inner = rect.adjusted(1.5, 1.5, -1.5, -1.5)
            painter.setPen(QPen(QColor(ui_styles.C_ACCENT), 1))
            painter.drawRoundedRect(inner, self.RADIUS - 1.5, self.RADIUS - 1.5)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(ui_styles.C_ACCENT))
            painter.drawRoundedRect(QRectF(rect.left() - 0.5, rect.top() + 8, 3, rect.height() - 16), 1.5, 1.5)
        painter.restore()

    def _font(self, points, weight=QFont.Normal):
        font = QFont(self.font())
        font.setPointSizeF(points)
        font.setWeight(QFont.Bold if self.font().bold() else weight)      # the button was set bold: its name is
        return font


class MoveCard(_Card):
    """A move's card.  The text of the button is what it always was (``'Earthquake\\n16/16'``); ``info`` is the
    move's type and category (the view model since 2026-12-12), drawn before the PP -- the type in the colour of
    ``ui.format.type_ink``, the category as the rest of the line; ``look`` is ``'idle'`` (no move, or one the
    window says nothing of), ``'typed'`` (a move, with a strip of its type's colour ``rgb`` down the left edge and
    a little of that colour in its ground, ``ui.format.TYPE_TINT``: the user's trial of 2026-12-12) or ``'chosen'``
    (the one the player just clicked, framed in its type's colour)."""
    STRIP = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._look, self._rgb, self._info = 'idle', None, None

    def set_look(self, look, rgb=None):
        """``'idle'``, ``'typed'`` (with the type's colour ``'r,g,b'``) or ``'chosen'``."""
        self._look, self._rgb = look, rgb
        self.update()

    def set_info(self, info):
        self._info = info or None
        self.update()

    def look(self):
        """What the tools read of a move button (``tools/ui_fixture.py``, ``tools/ui_dump.py``): ``'idle'``,
        ``'typed:r,g,b'`` or ``'chosen:r,g,b'``, as the style sheets of the buttons before the redesign said."""
        return self._look + (':' + self._rgb if self._rgb and self._look != 'idle' else '')

    def paintEvent(self, event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        look, rgb, enabled = self._look, self._rgb, self.isEnabled()
        if look == 'idle':
            ground, strip = ui_styles.C_PANEL, ui_styles.C_LINE
        elif look == 'chosen':
            ground, strip = '#2B374B', _ink(rgb, 1)
        elif not enabled:
            ground, strip = ui_styles.C_PANEL, _ink(rgb, 0.55)
        else:
            ground, _ = self._stand()
            strip = _ink(rgb, 1)
        rect = QRectF(0.5, 0.5, w - 1, h - 1)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        _ground(painter, rect, self.RADIUS, ground)
        path = QPainterPath()
        path.addRoundedRect(rect, self.RADIUS, self.RADIUS)
        painter.save()
        painter.setClipPath(path)
        painter.setPen(Qt.NoPen)
        if rgb:
            # the type's colour over the ground: the share of ui.format.TYPE_TINT, half of it where the card cannot
            # be clicked and more where it is the one chosen (the page's cards say so too, client.css .move)
            tint = ui_format.TYPE_TINT * (0.5 if not enabled and look != 'chosen' else 1.6 if look == 'chosen' else 1)
            painter.setBrush(_ink(rgb, tint))
            painter.drawRect(rect)
        painter.setBrush(QColor(strip))
        painter.drawRect(QRectF(0, 0, self.STRIP, h))
        painter.restore()
        if look == 'chosen':
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(_ink(rgb, 1), 2))
            painter.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), self.RADIUS - 1, self.RADIUS - 1)
        name, _, pp = self.text().partition('\n')
        big, small = self._font(11, QFont.DemiBold), self._font(9)
        kind, _, category = (self._info or '').partition(' · ')
        head = kind + ' · ' if kind else ''         # the type, named in its colour
        tail = ((category + ' · ') if category else '') + pp + (' PP' if pp and self._info else '')
        x = 15 if look == 'chosen' else self.STRIP + self.RADIUS - 2
        room = max(w - x - 12, 1)
        fm_big, fm_small = QFontMetrics(big), QFontMetrics(small)
        top = (h - (fm_big.height() + 3 + fm_small.height())) / 2
        dim = look == 'idle' or (not enabled and look != 'chosen')      # no move, or one that cannot be clicked now
        painter.setFont(big)
        painter.setPen(QColor(226, 232, 240, 77) if look == 'idle' else
                       QColor(226, 232, 240, 140) if dim else QColor(ui_styles.C_INK))
        painter.drawText(QRectF(x, top, room, fm_big.height()), Qt.AlignLeft | Qt.AlignVCenter,
                         fm_big.elidedText(name, Qt.ElideRight, room))
        # the second line in two pieces, cut as one line where the card is narrow: the type, then the rest
        line = QRectF(x, top + fm_big.height() + 3, room, fm_small.height())
        muted = QColor(155, 169, 189, int(0.7 * 255)) if dim else QColor(ui_styles.C_MUTED)
        shown = fm_small.elidedText(head, Qt.ElideRight, room) if head else ''
        used = fm_small.horizontalAdvance(shown)
        if shown:
            painter.setFont(small)
            painter.setPen(_ink(ui_format.type_ink(rgb), 0.7) if (dim and rgb) else
                           _ink(ui_format.type_ink(rgb), 1) if rgb else muted)
            painter.drawText(QRectF(line.left(), line.top(), max(used, 1), line.height()), Qt.AlignLeft | Qt.AlignVCenter, shown)
        if tail:
            painter.setFont(small)
            painter.setPen(muted)
            painter.drawText(QRectF(line.left() + used, line.top(), max(room - used, 1), line.height()),
                             Qt.AlignLeft | Qt.AlignVCenter,
                             fm_small.elidedText(tail, Qt.ElideRight, max(room - used, 1)))
        painter.end()


class TeamCard(_Card):
    """A member of the team.  The text of the button is what it always was (the name and the line of HP, elided
    where it does not fit: ``_set_switch_slot_text``).  ``set_card`` says how full its HP bar is and in what colour
    (the view model's ``hp`` and ``colour``: ``ui.format.hp_rgb``), whether it is the one on the field (the accent's
    edge), whether it fainted (greyed), its status condition (a tag on the top right corner) and -- for the one on
    the field, where it cannot be switched out while a move is asked for -- why (a lock whose hover text says it).
    The card is seen from ``TOP`` down: what is above is the room of its tag, which is set half over the edge."""
    TOP, RADIUS = 8, 10
    ICON, GAP = 30, 6
    PAD = (6, 6, 6, 10)                  # left, top (under TOP), right, bottom (over it: the HP bar)
    BAR = 3                              # the HP bar, along the bottom edge
    TAGS = {'brn': ('#ff8a5c', '#2a1200'), 'par': ('#ffe066', '#2a2000'), 'psn': ('#c88cff', '#1d0a33'),
            'tox': ('#9a5cff', '#f7f2ff'), 'slp': ('#aab2c8', '#141824'), 'frz': ('#8fe3ff', '#03222e')}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hp, self._rgb, self._status = 0.0, None, ''      # no colour until a state set one
        # the mark of one that cannot be switched out: a label of its own, for its hover text
        self.lock_mark = QLabel(self)
        self.lock_mark.setObjectName('LockMark')
        self.lock_mark.setPixmap(setup_theme.icon('lock', ui_styles.C_MUTED, 12))
        self.lock_mark.setFixedSize(14, 16)
        self.lock_mark.hide()

    def text_room(self):
        """How wide the text of the card may be: its width less the icon, the space after it and the edges."""
        return self.width() - (self.PAD[0] + self.ICON + self.GAP + self.PAD[2] + 2)

    def colour(self):
        """The colour of the card's HP bar (``'r,g,b'``; ``None`` until a state or the window's clearing set one):
        what the tools read of a switch slot."""
        return self._rgb

    def set_card(self, hp, rgb=None, faint=None, active=None, status=None, lock=None):
        """``hp``: how full the bar is (0 to 1).  The others are left as they are where ``None``."""
        self._hp = max(0.0, min(1.0, float(hp or 0.0)))
        if rgb is not None:
            self._rgb = rgb
        if faint is not None:
            self._faint = bool(faint)
        if active is not None:
            self._active = bool(active)
        if status is not None:
            self._status = status or ''
        if lock is not None:
            self.lock_mark.setVisible(bool(lock))
            self.lock_mark.setToolTip(lock or '')
            if lock:
                self.lock_mark.move(self.width() - self.PAD[2] - self.lock_mark.width(),
                                    self.height() - self.PAD[3] - self.BAR - self.lock_mark.height() + 2)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.lock_mark.move(self.width() - self.PAD[2] - self.lock_mark.width(),
                            self.height() - self.PAD[3] - self.BAR - self.lock_mark.height() + 2)

    def paintEvent(self, event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        card = QRectF(0.5, self.TOP + 0.5, w - 1, h - self.TOP - 1)
        self._card(painter, card)
        left, top, right, bottom = self.PAD
        # the icon, as the one on the field's and a living one's: as it is; a fainted one's greyed (QIcon's Disabled mode)
        side = self.ICON
        pixmap = self.icon().pixmap(QSize(side, side), QIcon.Disabled if self._faint else QIcon.Normal)
        room_h = card.height() - top - bottom - self.BAR - 2
        y_icon = card.top() + top + max(0.0, (room_h - side) / 2)
        if not pixmap.isNull():
            painter.drawPixmap(int(card.left() + left), int(y_icon), pixmap)
        # the two lines: the name and the HP
        font = self.font()
        fm = QFontMetrics(font)
        x = int(card.left() + left + side + self.GAP)
        text_w = self.text_room()
        lines = self.text().split('\n')
        lines = (lines + ['', ''])[:2]
        block = fm.height() * 2
        y = card.top() + top + max(0.0, (room_h - block) / 2)
        painter.setFont(font)
        painter.setPen(QColor(ui_styles.C_INK))
        for i, line in enumerate(lines):
            painter.drawText(QRectF(x, y + i * fm.height(), text_w, fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                             fm.elidedText(line, Qt.ElideRight, max(text_w, 1)))
        # the HP bar along the bottom edge
        track = QRectF(card.left() + 8, card.bottom() - self.BAR - 3, card.width() - 16, self.BAR)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 18))
        painter.drawRoundedRect(track, 1.5, 1.5)
        if self._hp > 0 and self._rgb:
            r, g, b = (int(float(v)) for v in self._rgb.split(','))
            painter.setBrush(QColor(r, g, b))
            painter.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * self._hp, track.height()), 1.5, 1.5)
        # the status condition: a tag set on the top right corner, half over the edge
        if self._status:
            back, fore = self.TAGS.get(self._status.lower(), ('#2E3A4F', ui_styles.C_INK))
            tag_font = QFont(self.font())
            tag_font.setPointSizeF(7.5)
            tag_font.setWeight(QFont.Bold)
            tag_fm = QFontMetrics(tag_font)
            tag = QRectF(w - 5 - tag_fm.horizontalAdvance(self._status) - 10, 0, tag_fm.horizontalAdvance(self._status) + 10, 15)
            painter.setBrush(QColor(ui_styles.C_BG))                       # set off from what is under it
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(tag.adjusted(-2, -2, 2, 2), 6, 6)
            painter.setBrush(QColor(back))
            painter.drawRoundedRect(tag, 4, 4)
            painter.setFont(tag_font)
            painter.setPen(QColor(fore))
            painter.drawText(tag, Qt.AlignCenter, self._status)
        painter.end()


class BattleMenu(QFrame):
    """The menu of the battle while the battle is on: the window's four buttons (their names here are their
    object names: ConnectBtn, SurrenderBtn, RematchBtn, ReplayBtn) in a list, opened under the figure of the
    toolbar by ``Client_UI.menu_toggle``.  It is a popup: a press outside it shuts it, and so does Escape; the
    window is told (its Hide event: ``Client_UI._menu_gone``), as it is told by a press of its own.
    Once the battle is over the buttons stand in the toolbar itself and this is not on show."""

    BUTTON = (150, 34)                  # a button of it

    def __init__(self, toolbar):
        super().__init__(toolbar, Qt.Popup)
        self.setObjectName('BattleMenu')
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(6, 6, 6, 6)
        self.box.setSpacing(4)

    def take(self, button):
        """A button of the menu, under the ones already in it."""
        button.setParent(self)
        button.setFixedSize(*self.BUTTON)
        self.box.addWidget(button)

    def open_under(self, figure):
        """On show under ``figure`` (the toolbar's), its right edge level with the figure's."""
        self.adjustSize()
        self.move(figure.mapToGlobal(QPoint(figure.width() - self.width(), figure.height() - 4)))
        self.show()


class Frame(QWidget):
    """The window of its own (``python run.py --menu``): the battle window in the middle.  It is what is shown and
    closed: closing it closes the window (which stops its battle), and the window's own close closes it.  (Until
    the redesign of 2026-12-12 the window stood in it with the panel of its menu at its left.)"""

    def __init__(self, window):
        super().__init__(None)
        self.setObjectName('BattleFrame')
        self.setStyleSheet('QWidget#BattleFrame { background-color: %s; }' % setup_theme.t('background'))
        self.window = window
        self.closing = False          # inside its own close event: the window's close does not close it again
        window.setParent(self)
        self.setFixedSize(*WINDOW)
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
        """The window in the middle of the frame."""
        self.window.move((self.width() - WINDOW[0]) // 2, (self.height() - WINDOW[1]) // 2)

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
