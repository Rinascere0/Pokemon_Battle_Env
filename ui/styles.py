# -*- coding: utf-8 -*-
"""The styles of the battle window (``ui/battle_window.py``): the style sheets of its controls, each made by a function
so that a colour or the font of the machine can go into it.  Strings, except where a font is asked of Qt
(``_ui_font_family``, ``_accent_font_pointsize``): this module imports PyQt5.  What the window says is
``ui/format.py``; one of its helpers is used here (the looks of the turn prompt).  The page has the same rules in
``web/client.css``.  Until batch 4f-1 of the refactor (2026-12-09) all of this stood in ``ui/battle_window.py``.
The move cards and the team cards paint themselves (``ui/battle_widgets.py``) and set no style sheet.
"""
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QLabel

from ui.format import _PROMPT_LOOKS

# The tokens of the window (the design of 2026-12-12): the lobby's theme again, that the two read as one.  The
# page has the same in ``web/client.css`` (``:root``).
C_BG, C_PANEL, C_CARD, C_LINE = '#121722', '#1B2331', '#252F40', '#354155'      # the window, a panel, what is pressed, an edge
C_ACCENT, C_INK, C_MUTED, C_LOG = '#5276E8', '#E2E8F0', '#9BA9BD', '#8D9BB0'    # the accent, the text, the second text, the log


def section_title(text, parent=None):
    """The title of a section of the window (the moves', the team's, the log's): the word is the window's
    (``ui.format.LABELS``), as the page's is."""
    label = QLabel(text, parent)
    label.setObjectName('SectionTitle')
    return label



def _ui_font_family():
    f = QFont()
    fam = f.family()
    if fam and fam.lower() not in ('ms shell dlg 2', 'fixedsys'):
        return fam
    return "Segoe UI"


def _accent_font_stack_qss():
    """Display font for round badge / switch title — slightly more character than default UI."""
    return '"Bahnschrift", "Trebuchet MS", "Candara", "Segoe UI", sans-serif'


def _accent_font_pointsize(pt):
    f = QFont("Bahnschrift", pt)
    if not f.exactMatch():
        f = QFont("Trebuchet MS", pt)
    if not f.exactMatch():
        f = QFont("Segoe UI", pt)
    return f


# HP bar and track while there is no Pokémon to show.  Qt takes an alpha channel
# only in rgba(): rgb(0,0,0,0) still parses, but it warns on every update.
_QSS_HP_HIDDEN = "background-color:rgba(0,0,0,0)"


def _hp_track_style_active():
    """The track of an HP bar while there is a Pokémon to show: a dark tag like the name above it (it was white;
    the design of 2026-12-12), the bar in it less the room of the percentage at its right."""
    return (
        "QLabel {"
        "background-color: rgba(10, 12, 22, 0.58);"
        "border: 1px solid rgba(255, 255, 255, 0.12);"
        "border-radius: 5px;"
        "}"
    )


def _hp_pct_overlay_style():
    """The percentage, beside the bar (it was written on the bar, dark on its white)."""
    return (
        "QLabel {"
        "background-color: transparent;"
        "color: #f4f6ff;"
        "font-weight: 800;"
        "border: none;"
        "padding-right: 4px;"
        "}"
    )


def _field_caption_style_active():
    return (
        "QLabel#FieldPkmCaption {"
        "color: #f4f6ff;"
        f"font-family: {_accent_font_stack_qss()};"
        "font-size: 9pt;"
        "font-weight: 600;"
        "background-color: rgba(10, 12, 22, 0.58);"
        "border: 1px solid rgba(255, 255, 255, 0.12);"
        "border-radius: 5px;"
        "padding: 2px 6px;"
        "}"
        # the part at the tag's right edge, its gender sign and level (a label of the tag's own: the style
        # sheet of the tag reaches it)
        "QLabel#FieldPkmRest {"
        "color: #f4f6ff;"
        f"font-family: {_accent_font_stack_qss()};"
        "font-size: 9pt;"
        "font-weight: 600;"
        "background: transparent;"
        "border: none;"
        "padding: 0px;"
        "}"
    )


def _field_caption_style_hidden():
    return (
        "QLabel#FieldPkmCaption {"
        "background: transparent;"
        "border: none;"
        "color: transparent;"
        "padding: 0px;"
        "}"
    )


def _main_window_stylesheet():
    """The style sheet of the window (``QWidget#ClientRoot``): what is not a card paints by these rules."""
    ff = _ui_font_family()
    return f"""
    QWidget#ClientRoot {{
        background-color: {C_BG};
    }}
    QFrame#ToolBar {{
        background-color: transparent;
        border: none;
    }}
    QLabel#ModeLabel {{
        color: {C_MUTED};
        font-family: "{ff}";
        font-size: 9pt;
    }}
    QLabel#RoundBadge {{
        color: {C_INK};
        font-family: {_accent_font_stack_qss()};
        font-size: 10pt;
        font-weight: 600;
        background-color: {C_CARD};
        border: 1px solid {C_LINE};
        border-radius: 8px;
        padding: 0px 10px;
    }}
    QLabel#SectionTitle {{
        color: {C_INK};
        font-family: "{ff}";
        font-size: 9pt;
        font-weight: 600;
        background-color: transparent;
    }}
    QLabel#LogHead {{
        color: {C_INK};
        font-family: "{ff}";
        font-size: 9pt;
        font-weight: 600;
        background-color: transparent;
        border-bottom: 1px solid {C_LINE};
        padding-left: 4px;
    }}
    QLabel#LockMark {{
        background-color: transparent;
    }}
    QPushButton#LogNew {{
        color: {C_INK};
        background-color: {C_ACCENT};
        border: 1px solid rgba(255, 255, 255, 0.25);
        border-radius: 13px;
        padding: 0px 0px;
        font-family: "{ff}";
        font-size: 9pt;
        font-weight: 600;
    }}
    QPushButton#LogNew:hover {{
        background-color: #5a7aff;
    }}
    QTextEdit#BattleLog {{
        background-color: {C_PANEL};
        color: {C_LOG};
        border: 1px solid {C_LINE};
        border-top: none;
        border-top-left-radius: 0px;
        border-top-right-radius: 0px;
        border-bottom-left-radius: 10px;
        border-bottom-right-radius: 10px;
        padding: 6px 10px;
        font-family: "{ff}";
        font-size: 9pt;
        selection-background-color: #3d4f7a;
    }}
    QLabel#FieldBackdrop {{
        border-radius: 12px;
        border: 1px solid rgba(255, 255, 255, 0.1);
    }}
    QLabel#SideVignette {{
        background-color: rgba(0, 0, 0, 0.42);
        border: none;
    }}
    QLabel#PkmThumb {{
        background-color: rgba(0, 0, 0, 0.25);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 8px;
    }}
    QPushButton#MegaBtn, QPushButton#ZMoveBtn {{
        background-color: #4a6cf0;
        border: 1px solid rgba(255, 255, 255, 0.22);
        border-radius: 13px;
        padding: 0px 9px 0px 5px;
    }}
    QPushButton#MegaBtn:hover:enabled, QPushButton#ZMoveBtn:hover:enabled {{
        background-color: #5a7aff;
        border: 1px solid rgba(255, 255, 255, 0.4);
    }}
    QPushButton#MegaBtn:pressed:enabled, QPushButton#ZMoveBtn:pressed:enabled {{
        background-color: #3558d6;
    }}
    QPushButton#MegaBtn:checked, QPushButton#ZMoveBtn:checked {{
        background-color: #e2b53b;
        border: 1px solid rgba(255, 238, 190, 0.9);
    }}
    QPushButton#MegaBtn:checked:hover:enabled, QPushButton#ZMoveBtn:checked:hover:enabled {{
        background-color: #ecc257;
    }}
    QPushButton#MegaBtn:disabled, QPushButton#ZMoveBtn:disabled {{
        background-color: rgba(37, 47, 64, 0.9);
        border: 1px solid {C_LINE};
    }}
    QPushButton#MegaBtn[noMark="true"], QPushButton#ZMoveBtn[noMark="true"] {{
        color: #E6EBF4;
        font-family: "{ff}";
        font-size: 8pt;
        font-weight: 600;
        padding: 0px 8px;
    }}
    QPushButton#MegaBtn[noMark="true"]:disabled, QPushButton#ZMoveBtn[noMark="true"]:disabled {{
        color: rgba(230, 235, 244, 0.45);
    }}
    QFrame#CondPanel {{
        background-color: {C_PANEL};
        border: none;
        border-radius: 8px;
    }}
    QLabel#CondCaption {{
        color: {C_MUTED};
        font-family: "{ff}";
        font-size: 8pt;
        font-weight: 700;
    }}
    QLabel#CondValue {{
        color: {C_INK};
        font-family: "{ff}";
        font-size: 9pt;
    }}
    QLabel#PkmBadges {{
        color: #e6e9f2;
        font-family: "{ff}";
        font-size: 8pt;
        background-color: transparent;
        border: none;
        border-radius: 8px;
        padding: 0px;
    }}
    QLabel#PkmBadges[wrapped="true"] {{
        background-color: rgba(10, 12, 22, 0.62);
        padding: 0px 6px;
    }}
    QToolButton#FxAnimation, QToolButton#FxSound, QToolButton#FxSpeed, QToolButton#MoreButton {{
        background-color: {C_CARD};
        border: 1px solid {C_LINE};
        border-radius: 7px;
    }}
    QToolButton#MoreButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
    }}
    QToolButton#FxAnimation:hover:enabled, QToolButton#FxSound:hover:enabled, QToolButton#FxSpeed:hover:enabled {{
        background-color: #2E3A4F;
        border: 1px solid rgba(120, 160, 255, 0.55);
    }}
    QToolButton#MoreButton:hover {{
        background-color: {C_CARD};
        border: 1px solid transparent;
    }}
    QToolButton#FxAnimation:pressed:enabled, QToolButton#FxSound:pressed:enabled, QToolButton#FxSpeed:pressed:enabled {{
        background-color: #1D2534;
    }}
    QToolButton#FxAnimation:checked, QToolButton#FxSound:checked {{
        background-color: #4a6cf0;
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QToolButton#FxAnimation:disabled, QToolButton#FxSound:disabled, QToolButton#FxSpeed:disabled {{
        background-color: {C_PANEL};
        border: 1px solid {C_LINE};
    }}
    QFrame#BattleMenu {{
        background-color: {C_PANEL};
        border: 1px solid {C_LINE};
        border-radius: 10px;
    }}
    QPushButton#ConnectBtn, QPushButton#SurrenderBtn, QPushButton#RematchBtn, QPushButton#ReplayBtn {{
        font-family: "{ff}";
        font-size: 9pt;
        font-weight: 600;
        text-align: left;
        padding: 0px 12px;
        border-radius: 7px;
    }}
    QPushButton#ConnectBtn {{
        color: #f0f4ff;
        background-color: rgba(74, 108, 240, 0.85);
        border: 1px solid rgba(255, 255, 255, 0.22);
    }}
    QPushButton#ConnectBtn:hover {{
        background-color: rgba(90, 122, 255, 0.95);
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QPushButton#ConnectBtn:pressed {{
        background-color: #2f4cb8;
    }}
    QPushButton#ConnectBtn:disabled {{
        color: rgba(240, 244, 255, 0.6);
        background-color: rgba(74, 108, 240, 0.35);
    }}
    QPushButton#SurrenderBtn {{
        color: #F0A3AA;
        background-color: rgba(220, 112, 121, 0.12);
        border: 1px solid transparent;
    }}
    QPushButton#SurrenderBtn:hover:enabled {{
        background-color: rgba(220, 112, 121, 0.26);
        border: 1px solid rgba(220, 112, 121, 0.55);
    }}
    QPushButton#SurrenderBtn:pressed:enabled {{
        background-color: rgba(200, 90, 100, 0.4);
    }}
    QPushButton#SurrenderBtn:disabled {{
        color: rgba(240, 163, 170, 0.4);
        background-color: transparent;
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
        border: 1px solid transparent;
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
        border: 1px solid transparent;
    }}
    QToolTip {{
        color: #1a1c26;
        background-color: #f2f4fa;
        border: 1px solid rgba(0, 0, 0, 0.12);
        border-radius: 6px;
        padding: 6px 8px;
        font-family: "{ff}";
        font-size: 9pt;
    }}
    """


def _qss_turn_prompt(kind, pt=10):
    color, border, bg = _PROMPT_LOOKS.get(kind, _PROMPT_LOOKS['waiting'])
    return (
        "QLabel#TurnPrompt {"
        f"color: {color};"
        f"background-color: {bg};"
        f"border: 1px solid {border};"
        "border-radius: 9px;"
        "padding: 0px 10px;"
        f"font-family: '{_ui_font_family()}';"
        f"font-size: {pt}pt;"
        "font-weight: 600;"
        "}"
    )
