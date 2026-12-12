# -*- coding: utf-8 -*-
"""The look of the battle setup dialog: its colours, fonts, drawn icons and style sheet.

The theme is "Midnight Arena": dark blue-grey surfaces, the type colours only on tags
and accents.  The tokens are kept apart from the widgets (``TOKENS``), so the battle
window can share them later; nothing here touches that window's own style sheet.
"""
import math

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from lib.const import Color as TYPE_RGB       # 'r, g, b' per type: what the battle window colours its move buttons with

TOKENS = {
    'background': '#111722',    # the window
    'surface': '#1B2230',       # panels
    'card': '#252D3B',          # cards and controls
    'border': '#354052',
    'accent': '#729FF2',        # selection, focus
    'text': '#E6EBF4',
    'muted': '#96A2B5',         # secondary text
    'hover': '#304057',
    'success': '#64C69A',
    'warning': '#E2BE68',
    'danger': '#DC7079',
    'special': '#AD91E9',
    # The lobby's two (ui/lobby.py): the ground of its empty page and the row of its
    # navigation that is on.  Near ``hover``, but each keeps to its own.
    'workspace': '#151F2E',
    'selected': '#304467',
    # Not in the design's table.  White text on the accent blue does not reach a
    # contrast of 4.5 (2.6), so the primary button is this deeper blue: 6.0, and 4.8
    # and 7.4 for its hover and press colours.
    'primary': '#3558D6',
    'primary_hover': '#4568E8',
    'primary_pressed': '#2F4CB8',
}

# text colours of the design that are not tokens: what goes on a primary button, and the
# two a type tag chooses between
_ON_PRIMARY = '#FFFFFF'
_ON_TYPE_DARK = '#0E1118'
_ON_TYPE_LIGHT = '#F4F6FC'

UI_FONT_STACK = ('"Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", '
                 '"Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "WenQuanYi Micro Hei", sans-serif')
MONO_FONT_STACK = '"Cascadia Mono", "JetBrains Mono", Consolas, "Cascadia Mono", Menlo, "DejaVu Sans Mono", monospace'
SCROLL_BAR_WIDTH = 10                  # px, of the scroll bars of both style sheets (``width`` and ``height`` of their rules)


def t(name):
    """A token's colour."""
    return TOKENS[name]


def rgba(hex_color, alpha):
    """``hex_color`` with an alpha from 0 to 1, as a style sheet colour."""
    return 'rgba(%d, %d, %d, %s)' % (
        int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16), round(alpha, 3))


def _luminance(hex_color):
    values = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in values]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first, second):
    """WCAG contrast ratio of two colours, 1 (the same) to 21 (black on white)."""
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def type_color(type_name):
    """The colour of a type, from the engine's own table (``lib.const.Color``)."""
    rgb = TYPE_RGB[str(type_name).lower()]
    return '#%02X%02X%02X' % tuple(int(part) for part in rgb.split(','))


def text_on(hex_color):
    """Dark or light text, whichever reads better on ``hex_color``."""
    if contrast(_ON_TYPE_DARK, hex_color) >= contrast(_ON_TYPE_LIGHT, hex_color):
        return _ON_TYPE_DARK
    return _ON_TYPE_LIGHT


# ---- icons -------------------------------------------------------------------
# Drawn rather than taken from a font, so they look the same on every desktop.

_ICON_CACHE = {}


def icon(kind, color, size=16):
    """A ``size`` × ``size`` icon in ``kind`` (see ``draw_icon``) drawn in ``color``."""
    key = (kind, color, size)
    pixmap = _ICON_CACHE.get(key)
    if pixmap is None:
        pixmap = QPixmap(size * 2, size * 2)            # drawn at twice the size: crisp when scaled down
        pixmap.fill(Qt.transparent)
        pixmap.setDevicePixelRatio(2.0)
        painter = QPainter(pixmap)
        try:
            draw_icon(painter, kind, color, float(size))
        finally:
            painter.end()
        _ICON_CACHE[key] = pixmap
    return pixmap


def draw_icon(painter, kind, color, size):
    """Draw the icon ``kind`` in ``color`` into the square ``size`` × ``size`` at the painter's
    origin.  Kinds: check, cross, warning, info, search, star, star_outline, refresh, copy,
    export, dice, lock; the lobby's (ui/lobby.py): home, battle, replay, bolt, chevrons,
    chevrons_right, chevron_right, cards (the row of a game, ui/games.py);
    the battle window's (ui/battle_widgets.py, ui/fx_player.py): pokeball, speed1, speed2, speed4, sparkle,
    sound, more."""
    s = float(size)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setBrush(Qt.NoBrush)
    pen = QPen(QColor(color), s * 0.1)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)

    def point(x, y):
        return QPointF(x * s, y * s)

    if kind == 'check':
        painter.drawPolyline(QPolygonF([point(0.2, 0.54), point(0.43, 0.77), point(0.82, 0.28)]))
    elif kind == 'cross':
        painter.drawLine(point(0.28, 0.28), point(0.72, 0.72))
        painter.drawLine(point(0.72, 0.28), point(0.28, 0.72))
    elif kind == 'warning':
        painter.drawPolygon(QPolygonF([point(0.5, 0.13), point(0.9, 0.85), point(0.1, 0.85)]))
        painter.drawLine(point(0.5, 0.37), point(0.5, 0.59))
        painter.drawPoint(point(0.5, 0.72))
    elif kind == 'info':
        painter.drawEllipse(QRectF(point(0.14, 0.14), point(0.86, 0.86)))
        painter.drawPoint(point(0.5, 0.33))
        painter.drawLine(point(0.5, 0.46), point(0.5, 0.69))
    elif kind == 'search':
        painter.drawEllipse(QRectF(point(0.14, 0.14), point(0.62, 0.62)))
        painter.drawLine(point(0.55, 0.55), point(0.86, 0.86))
    elif kind in ('star', 'star_outline'):
        points = []
        for i in range(10):
            angle = math.radians(-90 + 36 * i)
            radius = 0.46 if i % 2 == 0 else 0.2
            points.append(point(0.5 + radius * math.cos(angle), 0.52 + radius * math.sin(angle)))
        if kind == 'star':
            painter.setBrush(QColor(color))
            pen.setWidthF(0)
            painter.setPen(pen)
        painter.drawPolygon(QPolygonF(points))
    elif kind == 'refresh':
        pen.setWidthF(s * 0.11)
        painter.setPen(pen)
        painter.drawArc(QRectF(point(0.16, 0.16), point(0.84, 0.84)), 30 * 16, 290 * 16)
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        tip = point(0.5, 0.08)
        painter.drawPolygon(QPolygonF([tip, point(0.34, 0.27), point(0.66, 0.27)]))
    elif kind == 'copy':
        painter.drawRoundedRect(QRectF(point(0.36, 0.36), point(0.86, 0.86)), s * 0.08, s * 0.08)
        painter.drawPolyline(QPolygonF([point(0.14, 0.62), point(0.14, 0.22), point(0.14, 0.14),
                                        point(0.64, 0.14)]))
    elif kind == 'export':
        painter.drawPolyline(QPolygonF([point(0.14, 0.6), point(0.14, 0.86), point(0.86, 0.86),
                                        point(0.86, 0.6)]))
        painter.drawLine(point(0.5, 0.72), point(0.5, 0.14))
        painter.drawPolyline(QPolygonF([point(0.32, 0.32), point(0.5, 0.14), point(0.68, 0.32)]))
    elif kind == 'dice':
        painter.drawRoundedRect(QRectF(point(0.13, 0.13), point(0.87, 0.87)), s * 0.18, s * 0.18)
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        for x, y in ((0.33, 0.33), (0.5, 0.5), (0.67, 0.67)):
            painter.drawEllipse(QRectF(point(x - 0.07, y - 0.07), point(x + 0.07, y + 0.07)))
    elif kind == 'lock':
        painter.drawRoundedRect(QRectF(point(0.2, 0.46), point(0.8, 0.88)), s * 0.08, s * 0.08)
        painter.drawArc(QRectF(point(0.33, 0.12), point(0.67, 0.58)), 0, 180 * 16)
    elif kind == 'more':                            # three dots in a row: the menu of the battle is behind it
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        for x in (0.2, 0.5, 0.8):
            painter.drawEllipse(QRectF(point(x - 0.1, 0.4), point(x + 0.1, 0.6)))
    # The lobby's icons are drawn on the 18-unit grid of its design (docs/LOBBY.md, section 4).
    elif kind == 'home':
        painter.drawPolyline(QPolygonF([point(3 / 18, 8.6 / 18), point(9 / 18, 3.4 / 18), point(15 / 18, 8.6 / 18)]))
        painter.drawPolyline(QPolygonF([point(4.8 / 18, 7.6 / 18), point(4.8 / 18, 14.4 / 18),
                                        point(13.2 / 18, 14.4 / 18), point(13.2 / 18, 7.6 / 18)]))
    elif kind == 'battle':                            # two swords crossed
        painter.drawLine(point(3.6 / 18, 3.6 / 18), point(12.6 / 18, 12.6 / 18))
        painter.drawLine(point(10.8 / 18, 14.4 / 18), point(14.4 / 18, 10.8 / 18))
        painter.drawLine(point(14.4 / 18, 3.6 / 18), point(5.4 / 18, 12.6 / 18))
        painter.drawLine(point(3.6 / 18, 10.8 / 18), point(7.2 / 18, 14.4 / 18))
    elif kind == 'replay':                            # a ring open on the right, with an arrow and a play mark
        painter.drawArc(QRectF(point(3 / 18, 3 / 18), point(15 / 18, 15 / 18)), 25 * 16, 328 * 16)
        painter.drawPolyline(QPolygonF([point(14.9 / 18, 3.2 / 18), point(14.9 / 18, 6.8 / 18),
                                        point(11.3 / 18, 6.8 / 18)]))
        pen.setWidthF(0)
        painter.setPen(pen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygonF([point(7.6 / 18, 6.3 / 18), point(11.3 / 18, 9 / 18), point(7.6 / 18, 11.7 / 18)]))
        painter.setBrush(Qt.NoBrush)
    elif kind == 'bolt':
        painter.drawPolygon(QPolygonF([point(9.8 / 18, 2.6 / 18), point(4.6 / 18, 10 / 18), point(8.5 / 18, 10 / 18),
                                       point(8 / 18, 15.4 / 18), point(13.4 / 18, 8 / 18), point(9.4 / 18, 8 / 18)]))
    elif kind in ('chevrons', 'chevrons_right'):       # fold (to the left) and unfold
        pairs = ((10.4, 6.2, 10.4), (14.4, 10.2, 14.4)) if kind == 'chevrons' else ((7.6, 11.8, 7.6), (3.6, 7.8, 3.6))
        for x1, x2, x3 in pairs:
            painter.drawPolyline(QPolygonF([point(x1 / 18, 4.8 / 18), point(x2 / 18, 9 / 18), point(x3 / 18, 13.2 / 18)]))
    elif kind == 'chevron_right':
        painter.drawPolyline(QPolygonF([point(7 / 18, 4.5 / 18), point(11.5 / 18, 9 / 18), point(7 / 18, 13.5 / 18)]))
    elif kind == 'cards':                            # two cards: the one in front carries a diamond; of the one behind
        painter.drawPolyline(QPolygonF([point(9.4 / 18, 2.6 / 18), point(13.9 / 18, 2.6 / 18),   # its top and right edges show
                                        point(13.9 / 18, 8.2 / 18)]))
        painter.drawRoundedRect(QRectF(point(4.1 / 18, 5.2 / 18), point(12.0 / 18, 15.4 / 18)), s * 1.2 / 18, s * 1.2 / 18)
        painter.setBrush(QColor(color))
        pen.setWidthF(0)
        painter.setPen(pen)
        painter.drawPolygon(QPolygonF([point(8.05 / 18, 8.4 / 18), point(10.15 / 18, 10.3 / 18), point(8.05 / 18, 12.2 / 18),
                                       point(5.95 / 18, 10.3 / 18)]))
        painter.setBrush(Qt.NoBrush)
    # The battle window's (ui/battle_widgets.py, ui/fx_player.py), back on the 100-unit grid
    elif kind == 'pokeball':                           # the label at the left of the slots: a Poké Ball (its top half,
        half = QPainterPath()                          # the rim and the band, the button), as web/setup.js draws it
        outer, inner = QRectF(point(0.195, 0.195), point(0.805, 0.805)), QRectF(point(0.37, 0.37), point(0.63, 0.63))
        half.arcMoveTo(outer, 180)
        half.arcTo(outer, 180, -180)                   # over the top, from the left of the equator to its right
        half.lineTo(point(0.63, 0.5))
        half.arcTo(inner, 0, 180)                      # and back under it
        half.closeSubpath()
        painter.setBrush(QColor(color))
        pen.setWidthF(0)
        painter.setPen(pen)
        painter.drawPath(half)
        painter.setBrush(Qt.NoBrush)
        pen.setWidthF(s * 0.09)
        pen.setCapStyle(Qt.FlatCap)                    # the band's lines end where the page's end (SVG's butt cap)
        painter.setPen(pen)
        painter.drawEllipse(QRectF(point(0.15, 0.15), point(0.85, 0.85)))
        painter.drawLine(point(0.2, 0.5), point(0.32, 0.5))
        painter.drawLine(point(0.68, 0.5), point(0.8, 0.5))
        painter.setBrush(QColor(color))
        pen.setWidthF(0)
        painter.setPen(pen)
        painter.drawEllipse(QRectF(point(0.425, 0.425), point(0.575, 0.575)))
        painter.setBrush(Qt.NoBrush)
    elif kind in ('speed1', 'speed2', 'speed4'):      # play, fast-forward, faster: one to three triangles
        width = {'speed1': 40.0, 'speed2': 26.0, 'speed4': 20.0}[kind]
        lefts = {'speed1': (34.0,), 'speed2': (20.0, 54.0), 'speed4': (14.0, 41.0, 68.0)}[kind]
        painter.setBrush(QColor(color))
        pen.setWidthF(0)
        painter.setPen(pen)
        for left in lefts:
            top = 26.0 if kind == 'speed1' else (30.0 if kind == 'speed2' else 33.0)
            painter.drawPolygon(QPolygonF([point(left / 100, top / 100), point((left + width) / 100, 0.5),
                                           point(left / 100, (100 - top) / 100)]))
        painter.setBrush(Qt.NoBrush)
    elif kind == 'sparkle':                           # the animation: a four-pointed star and a small one
        painter.setBrush(QColor(color))
        pen.setWidthF(0)
        painter.setPen(pen)
        painter.drawPolygon(QPolygonF([point(x / 100, y / 100) for x, y in (
            (50, 12), (57.5, 42.5), (88, 50), (57.5, 57.5), (50, 88), (42.5, 57.5), (12, 50), (42.5, 42.5))]))
        painter.drawPolygon(QPolygonF([point(x / 100, y / 100) for x, y in (
            (76, 14), (79.5, 23.5), (89, 27), (79.5, 30.5), (76, 40), (72.5, 30.5), (63, 27), (72.5, 23.5))]))
        painter.setBrush(Qt.NoBrush)
    elif kind == 'sound':                             # a speaker and its two waves
        painter.setBrush(QColor(color))
        pen.setWidthF(0)
        painter.setPen(pen)
        painter.drawPolygon(QPolygonF([point(x / 100, y / 100) for x, y in (
            (16, 38), (32, 38), (52, 20), (52, 80), (32, 62), (16, 62))]))
        painter.setBrush(Qt.NoBrush)
        pen.setWidthF(s * 0.09)
        painter.setPen(pen)
        painter.drawArc(QRectF(point(0.5, 0.38), point(0.74, 0.62)), 90 * 16, -180 * 16)
        painter.drawArc(QRectF(point(0.48, 0.28), point(0.92, 0.72)), 90 * 16, -180 * 16)
    else:
        raise ValueError('unknown icon: %r' % (kind,))


# ---- the style sheet ---------------------------------------------------------

def _type_tag_rules():
    """One rule per type: a tag of that type in the engine's colour for it, with the text
    colour that reads better on it."""
    return '\n'.join(
        '    QLabel#TypeTag[type="%s"] { background-color: %s; color: %s; }' % (name, type_color(name), text_on(type_color(name)))
        for name in TYPE_RGB)


def stylesheet(embedded=False):
    """The style sheet of the setup dialog.  Set it on the dialog: it reaches every child.
    ``embedded``: the dialog is a page of the lobby (ui/lobby.py), drawn as a framed page
    instead of a window."""
    bg, surface, card, border = t('background'), t('surface'), t('card'), t('border')
    accent, text, muted, hover = t('accent'), t('text'), t('muted'), t('hover')
    frame = 'border: 1px solid %s; border-radius: 8px;' % border if embedded else ''
    return f"""
    QDialog#SetupRoot {{
        background-color: {bg};
        color: {text};
        {frame}
        font-family: {UI_FONT_STACK};
        font-size: 10pt;
    }}
    QLabel {{ background: transparent; }}

    /* header and footer */
    QFrame#SetupHeader {{ background: transparent; border: none; }}
    QLabel#SetupTitle {{ color: {text}; font-size: 15pt; font-weight: 600; }}
    QLabel#SetupSubtitle {{ color: {muted}; font-size: 9pt; }}
    QLabel#GenBadge {{
        color: {t('special')};
        background-color: {rgba(t('special'), 0.12)};
        border: 1px solid {rgba(t('special'), 0.4)};
        border-radius: 11px;
        padding: 3px 12px;
        font-size: 8pt;
        font-weight: 600;
    }}
    QFrame#SetupFooter {{ background: transparent; border: none; border-top: 1px solid {border}; }}
    QLabel#SummaryChip {{
        color: {muted};
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 11px;
        padding: 3px 10px;
        font-size: 9pt;
    }}

    /* the body */
    QScrollArea#SetupBody, QScrollArea#ChipStrip {{ background: transparent; border: none; }}
    QScrollArea#SetupBody > QWidget > QWidget, QScrollArea#ChipStrip > QWidget > QWidget {{ background: transparent; }}
    QWidget#SetupBodyContent {{ background: transparent; }}
    QFrame#SidePanel {{ background-color: {surface}; border: 1px solid {border}; border-radius: 12px; }}
    QLabel#SectionTitle {{ color: {text}; font-size: 10pt; font-weight: 600; }}
    QLabel#FieldLabel {{ color: {muted}; }}
    QLabel#FieldValue {{ color: {text}; }}
    QLabel#FieldNote {{ color: {muted}; font-size: 8pt; }}
    QLabel#PageTitle {{ color: {text}; font-size: 10pt; font-weight: 600; }}
    QLabel#PageMeta {{ color: {muted}; font-size: 9pt; }}
    QLabel#Hint {{ color: {muted}; font-size: 9pt; }}

    /* buttons */
    QPushButton {{
        font-family: {UI_FONT_STACK};
        font-size: 10pt;
        border-radius: 7px;
        padding: 5px 14px;
        min-height: 20px;
    }}
    QPushButton:focus {{ border-color: {accent}; }}
    QPushButton#PrimaryButton {{
        color: {_ON_PRIMARY};
        background-color: {t('primary')};
        border: 1px solid {rgba('#FFFFFF', 0.22)};
        font-weight: 600;
        padding: 7px 22px;
    }}
    QPushButton#PrimaryButton:hover:enabled {{ background-color: {t('primary_hover')}; border-color: {rgba('#FFFFFF', 0.38)}; }}
    QPushButton#PrimaryButton:pressed {{ background-color: {t('primary_pressed')}; }}
    QPushButton#PrimaryButton:disabled {{
        color: {rgba(text, 0.4)};
        background-color: #2A3347;
        border: 1px solid {border};
    }}
    QPushButton#SecondaryButton {{ color: {text}; background-color: {card}; border: 1px solid {border}; }}
    QPushButton#SecondaryButton:hover:enabled {{ background-color: {hover}; border-color: #4A5A74; }}
    QPushButton#SecondaryButton:pressed {{ background-color: #1E2532; }}
    QPushButton#SecondaryButton:disabled {{ color: {rgba(muted, 0.45)}; background-color: transparent; border: 1px solid {border}; }}
    QPushButton#GhostButton {{ color: {accent}; background-color: transparent; border: 1px solid transparent; padding: 3px 8px; }}
    QPushButton#GhostButton:hover:enabled {{ color: {text}; background-color: {hover}; }}
    QPushButton#Chip {{
        color: {muted};
        background-color: transparent;
        border: 1px solid {border};
        border-radius: 11px;
        padding: 2px 10px;
        font-size: 8pt;
    }}
    QPushButton#Chip:hover {{ color: {text}; border-color: #4A5A74; }}
    QPushButton#Chip:checked {{ color: #E4EEFF; background-color: {rgba(accent, 0.18)}; border: 1px solid {accent}; }}
    QPushButton#SourceItem {{ color: {text}; background-color: transparent; border: 1px solid transparent; text-align: left; padding: 8px 10px 8px 14px; }}
    QPushButton#SourceItem:hover {{ background-color: {hover}; }}
    QPushButton#SourceItem:checked {{
        color: #FFFFFF;
        background-color: {rgba(accent, 0.16)};
        border: 1px solid {rgba(accent, 0.45)};
        font-weight: 600;
    }}
    QPushButton#Segment {{ color: {muted}; background-color: transparent; border: 1px solid transparent; border-radius: 6px; padding: 2px 10px; font-size: 8pt; }}
    QPushButton#Segment:hover {{ color: {text}; }}
    QPushButton#Segment:checked {{ color: {text}; background-color: {card}; border: 1px solid {border}; }}
    QPushButton#IssueChip {{
        color: #FFD9DC;
        background-color: {rgba(t('danger'), 0.13)};
        border: 1px solid {rgba(t('danger'), 0.55)};
        border-radius: 11px;
        padding: 2px 9px;
        font-size: 8pt;
    }}
    QPushButton#IssueChip:hover {{ background-color: {rgba(t('danger'), 0.3)}; border-color: {t('danger')}; }}
    QPushButton#IssueChip:focus {{ border-color: #FFB1B7; }}

    /* inputs */
    QLineEdit, QPlainTextEdit {{
        color: {text};
        background-color: {bg};
        border: 1px solid {border};
        border-radius: 8px;
        selection-background-color: #3D5A99;
    }}
    QLineEdit {{ padding: 4px 10px; }}
    QPlainTextEdit {{ padding: 8px; font-family: {MONO_FONT_STACK}; font-size: 9pt; }}
    QLineEdit:hover, QPlainTextEdit:hover {{ border-color: #42526A; }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
    QComboBox {{
        color: {text};
        background-color: {card};
        border: 1px solid {border};
        border-radius: 7px;
        padding: 4px 26px 4px 10px;
        min-height: 20px;
    }}
    QComboBox:hover {{ background-color: #2A3444; border-color: #4A5A74; }}
    QComboBox:focus {{ border-color: {accent}; }}
    QComboBox:disabled {{ color: {rgba(muted, 0.6)}; background-color: {surface}; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ width: 0; height: 0; }}
    QComboBox QAbstractItemView {{
        color: {text};
        background-color: {surface};
        border: 1px solid #465571;
        border-radius: 6px;
        selection-background-color: {hover};
        selection-color: {text};
        outline: 0;
        padding: 4px;
    }}
    QListView#PresetList {{ background-color: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: #3B475C; border-radius: 3px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: #4C5C76; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: #3B475C; border-radius: 3px; min-width: 28px; }}
    QScrollBar::handle:horizontal:hover {{ background: #4C5C76; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{
        color: {text};
        background-color: #0D121B;
        border: 1px solid #465571;
        border-radius: 6px;
        padding: 6px 8px;
    }}

    /* the preset browser */
    QLabel#EmptyState {{ color: {muted}; font-size: 10pt; }}

    /* file, paste and random */
    QFrame#DropZone {{ background-color: {surface}; border: 2px dashed {border}; border-radius: 12px; }}
    QFrame#DropZone:hover {{ background-color: #1F2838; border-color: #4A5A74; }}
    QFrame#DropZone[drag="over"] {{ background-color: {rgba(accent, 0.12)}; border-color: {accent}; }}
    QLabel#DropHint {{ color: {text}; font-size: 10pt; }}
    QLabel#FilePath {{ color: {muted}; font-size: 9pt; }}
    QFrame#InfoCard {{ background-color: {surface}; border: 1px solid {border}; border-radius: 12px; }}
    QLabel#InfoText {{ color: {text}; font-size: 10pt; }}

    /* the preview */
    QFrame#PreviewPanel {{ background-color: {surface}; border: 1px solid {border}; border-radius: 12px; }}
    QLabel#TeamName {{ color: {muted}; font-size: 9pt; }}
    QFrame#PkmCard {{ background-color: {card}; border: 1px solid {border}; border-radius: 10px; }}
    QFrame#PkmCard:hover {{ border-color: #53627C; }}
    QFrame#PkmCard:focus {{ border-color: {accent}; }}
    QFrame#PkmCard[state="active"] {{ background-color: #2B3652; border: 1px solid {accent}; }}
    QFrame#PkmCard[state="error"] {{ border: 1px solid {t('danger')}; }}
    QFrame#PkmCard[state="empty"] {{ background-color: transparent; border: 1px dashed {border}; }}
    QLabel#PkmName {{ color: {text}; font-size: 10pt; font-weight: 600; }}
    QLabel#PkmItem {{ color: {muted}; font-size: 9pt; }}
    QLabel#PkmGender {{ color: {muted}; font-size: 9pt; }}
    QLabel#PkmEmpty {{ color: {rgba(muted, 0.55)}; font-size: 9pt; }}
    QLabel#TypeTag {{ border-radius: 4px; padding: 1px 6px; font-size: 8pt; font-weight: 600; }}
{_type_tag_rules()}
    QLabel#StatusText {{ font-weight: 600; }}
    QLabel#StatusText[state="valid"] {{ color: {t('success')}; }}
    QLabel#StatusText[state="invalid"] {{ color: #F0A3AA; }}
    QLabel#StatusText[state="empty"] {{ color: {muted}; }}
    QLabel#StatusText[state="unchecked"] {{ color: {t('warning')}; }}
    QLabel#StatusNote, QLabel#StatusCount {{ color: {muted}; font-size: 8pt; }}
    QLabel#ActionMessage {{ font-size: 9pt; }}
    QLabel#ActionMessage[kind="info"] {{ color: {t('success')}; }}
    QLabel#ActionMessage[kind="warn"] {{ color: {t('warning')}; }}
    QLabel#ActionMessage[kind="danger"] {{ color: #F0A3AA; }}

    /* the detail of one Pokémon */
    QFrame#DetailPopover {{ background-color: {surface}; border: 1px solid #4A5A74; border-radius: 12px; }}
    QLabel#DetailName {{ color: {text}; font-size: 12pt; font-weight: 600; }}
    QLabel#DetailMeta {{ color: {muted}; font-size: 9pt; }}
    QLabel#DetailKey {{ color: {muted}; font-size: 9pt; }}
    QLabel#DetailValue {{ color: {text}; font-size: 9pt; }}
    QLabel#DetailSection {{ color: {muted}; font-size: 8pt; font-weight: 600; }}
    QLabel#MoveName {{ color: {text}; font-size: 9pt; font-weight: 600; }}
    QLabel#MoveMeta {{ color: {muted}; font-size: 8pt; }}
    QWidget#EvBars {{ font-size: 9pt; }}
    QPushButton#IconButton {{ background-color: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px; min-height: 0; }}
    QPushButton#IconButton:hover {{ background-color: {hover}; }}
    """


def lobby_stylesheet():
    """The style sheet of the lobby (``ui/lobby.py``).  Set it on the lobby window.

    Each rule of one of the lobby's widgets names the lobby's root, so it reaches nothing
    inside it in its own right: the setup dialog embedded in the lobby brings
    ``stylesheet()`` of its own, which is closer to its widgets and wins wherever both say
    something.  The scroll bars and the tool tip keep the dialog's rules, being the same.

    Fonts: a rule that sets any font property (a size, a weight) gives its widget a font of
    its own, which takes neither the family nor the size of the root unless told (as the
    dialog's style sheet tells its own widgets).  So the lobby's widgets are told once, by
    the first rule below: it names their containers, that the rules after it outrank it."""
    bg, surface, card = t('background'), t('surface'), t('card')
    border, accent, text, muted, hover = t('border'), t('accent'), t('text'), t('muted'), t('hover')
    root = 'QMainWindow#LobbyRoot'
    return f"""
    {root} {{
        background-color: {bg};
        color: {text};
        font-family: {UI_FONT_STACK};
        font-size: 14px;
    }}
    QLabel {{ background: transparent; }}
    QFrame#LobbyHeader QLabel, QFrame#LobbySidebar QLabel, QFrame#LobbySidebar QPushButton, QFrame#LobbySidebar QComboBox,
    QFrame#QuickCard, QFrame#QuickCard QLabel, QFrame#QuickCard QPushButton, QFrame#QuickCard QComboBox, QFrame#PageHead QLabel,
    QFrame#Workspace QLabel, QFrame#LobbyStatus QLabel {{
        font-family: {UI_FONT_STACK};
        font-size: 14px;
    }}

    /* header and status bar */
    {root} QFrame#LobbyHeader {{ background: transparent; border: none; border-bottom: 1px solid {border}; }}
    {root} QLabel#Brand {{ color: {text}; font-size: 17px; font-weight: 700; }}
    {root} QLabel#GenBadge {{
        color: {t('special')};
        background-color: {rgba(t('special'), 0.12)};
        border: 1px solid {rgba(t('special'), 0.4)};
        border-radius: 11px;
        padding: 3px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    {root} QFrame#LobbyStatus {{ background: transparent; border: none; border-top: 1px solid {border}; }}
    {root} QLabel#StatusFact {{ color: {muted}; font-size: 12px; }}

    /* the sidebar */
    {root} QFrame#LobbySidebar {{ background-color: {surface}; border: none; border-radius: 10px; }}
    {root} QFrame#QuickCard {{ background-color: {card}; border: none; border-radius: 10px; }}
    {root} QLabel#QuickTitle {{ color: {text}; font-size: 14px; font-weight: 600; }}
    {root} QFrame#ModeBar {{ background-color: {bg}; border: none; border-radius: 9px; }}
    {root} QPushButton#ModeSegment {{
        color: {text};
        background-color: transparent;
        border: none;
        border-radius: 6px;
        padding: 0;
        min-height: 34px;
        font-size: 13px;
    }}
    {root} QPushButton#ModeSegment:hover:enabled {{ background-color: {hover}; }}
    {root} QPushButton#ModeSegment:checked {{ color: {_ON_PRIMARY}; background-color: {t('primary')}; font-weight: 600; }}
    {root} QPushButton#ModeSegment:disabled {{ color: {rgba(muted, 0.55)}; }}
    {root} QLabel#QuickLabel {{ color: {muted}; font-size: 12px; }}
    {root} QComboBox#QuickCombo {{
        color: {text};
        background-color: {bg};
        border: 1px solid {border};
        border-radius: 7px;
        padding: 0 30px 0 10px;
        min-height: 36px;
        font-size: 13px;
    }}
    {root} QComboBox#QuickCombo:hover {{ border-color: #42526A; }}
    {root} QComboBox#QuickCombo:focus {{ border-color: {accent}; }}
    {root} QComboBox#QuickCombo::drop-down {{ border: none; width: 24px; }}
    {root} QComboBox#QuickCombo::down-arrow {{ width: 0; height: 0; }}
    /* the list of a combo box is a window of its own: it takes none of the lobby's font unless told */
    {root} QComboBox#QuickCombo QAbstractItemView {{
        color: {text};
        background-color: {surface};
        border: 1px solid #465571;
        border-radius: 6px;
        selection-background-color: {hover};
        selection-color: {text};
        outline: 0;
        padding: 4px;
        font-family: {UI_FONT_STACK};
        font-size: 13px;
    }}
    {root} QPushButton#LobbyPrimary {{
        color: {_ON_PRIMARY};
        background-color: {t('primary')};
        border: 1px solid {rgba('#FFFFFF', 0.22)};
        border-radius: 7px;
        font-weight: 600;
        padding: 0 16px;
        min-height: 38px;
    }}
    {root} QPushButton#LobbyPrimary:hover:enabled {{ background-color: {t('primary_hover')}; border-color: {rgba('#FFFFFF', 0.38)}; }}
    {root} QPushButton#LobbyPrimary:pressed:enabled {{ background-color: {t('primary_pressed')}; }}
    {root} QPushButton#LobbyPrimary:disabled {{
        color: {rgba(text, 0.4)};
        background-color: #2A3347;
        border: 1px solid {border};
    }}
    {root} QPushButton#LobbyPrimary:focus {{ border-color: {accent}; }}
    {root} QPushButton#MoreLink {{ color: {accent}; background-color: transparent; border: none; padding: 0 2px; font-size: 13px; }}
    {root} QPushButton#MoreLink:hover {{ color: {text}; }}
    {root} QPushButton#RailButton {{
        color: {text};
        background-color: {card};
        border: none;
        border-radius: 8px;
        padding: 0;
    }}
    {root} QPushButton#RailButton:hover {{ background-color: {hover}; }}
    {root} QPushButton#NavButton {{
        color: {text};
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 0 12px 0 42px;
        min-height: 38px;
        text-align: left;
    }}
    {root} QPushButton#NavButton[rail="true"] {{ padding: 0; }}
    /* a row with a badge keeps its words off it too (NavItem.set_badge): on the icon bar the rule above
       comes first, and there the badge is a disc in the row's corner */
    {root} QPushButton#NavButton[badge="true"] {{ padding-right: 34px; }}
    {root} QPushButton#NavButton:hover {{ background-color: {hover}; }}
    {root} QPushButton#NavButton:checked {{ color: #FFFFFF; background-color: {t('selected')}; font-weight: 600; }}
    {root} QPushButton#NavButton:focus {{ border-color: {accent}; }}
    /* a row that can be closed keeps its words off the cross at its right end (NavItem.CLOSE_ROOM):
       the battle's always, the replay's while its page is the one on */
    {root} QPushButton#NavButton[cross="always"],
    {root} QPushButton#NavButton[cross="checked"]:checked {{ padding-right: 42px; }}
    {root} QPushButton#NavButton[cross="always"][rail="true"],
    {root} QPushButton#NavButton[cross="checked"]:checked[rail="true"] {{ padding: 0; }}
    /* with a badge before the cross's room as well (the one battle, waiting, while the replay is on show) */
    {root} QPushButton#NavButton[cross="always"][badge="true"],
    {root} QPushButton#NavButton[cross="checked"]:checked[badge="true"] {{ padding-right: 64px; }}
    {root} QPushButton#CollapseButton {{
        color: {muted};
        background-color: transparent;
        border: none;
        padding: 0 8px 0 26px;
        text-align: left;
        font-size: 12px;
    }}
    {root} QPushButton#CollapseButton[rail="true"] {{ padding: 0; }}
    {root} QPushButton#CollapseButton:hover {{ color: {text}; }}

    /* the main area */
    {root} QFrame#PageHead {{ background: transparent; border: none; }}
    {root} QLabel#PageTitle {{ color: {text}; font-size: 24px; font-weight: 600; }}
    {root} QLabel#PageEyebrow {{ color: {muted}; font-size: 11px; }}
    {root} QFrame#Workspace {{ background-color: {t('workspace')}; border: 1px solid {border}; border-radius: 8px; }}
    {root} QLabel#HomeTitle {{ color: {muted}; font-size: 24px; font-weight: 600; }}
    {root} QLabel#HomeHint {{ color: {muted}; font-size: 14px; }}
    {root} QScrollArea#CenterPage {{ background: transparent; border: none; }}
    {root} QScrollArea#CenterPage > QWidget > QWidget {{ background: transparent; }}
    {root} QScrollArea#BattlePage {{ background: transparent; border: none; }}
    {root} QScrollArea#BattlePage > QWidget > QWidget {{ background: transparent; }}
    {root} QScrollArea#GamePage {{ background: transparent; border: none; }}
    {root} QScrollArea#GamePage > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: {SCROLL_BAR_WIDTH}px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: #3B475C; border-radius: 3px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: #4C5C76; }}
    QScrollBar:horizontal {{ background: transparent; height: {SCROLL_BAR_WIDTH}px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: #3B475C; border-radius: 3px; min-width: 28px; }}
    QScrollBar::handle:horizontal:hover {{ background: #4C5C76; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{
        color: {text};
        background-color: #0D121B;
        border: 1px solid #465571;
        border-radius: 6px;
        padding: 6px 8px;
    }}
    """

