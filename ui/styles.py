# -*- coding: utf-8 -*-
"""The styles of the battle window (``main/client_ui.py``): the style sheets of its controls, each made by a function
so that a colour or the font of the machine can go into it.  Strings, except where a font is asked of Qt
(``_ui_font_family``, ``_accent_font_pointsize``): this module imports PyQt5.  What the window says is
``ui/format.py``; two of its helpers are used here (the text colour that reads on a type colour, the looks of the
turn prompt).  The page has the same rules in ``web/client.css``.  Until batch 4f-1 of the refactor (2026-12-09) all
of this stood in ``main/client_ui.py``.
"""
from PyQt5.QtGui import QFont

from ui.format import _move_btn_text_color, _PROMPT_LOOKS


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


def _qss_move_idle():
    ff = _ui_font_family()
    return (
        "QPushButton {"
        f"font-family: 'Cascadia Mono', 'JetBrains Mono', Consolas, monospace;"
        f"font-size: 12pt;"
        "background-color: rgba(52, 56, 72, 0.92);"
        "color: rgba(230, 233, 245, 0.28);"
        "border: 1px solid rgba(255, 255, 255, 0.09);"
        "border-radius: 14px;"
        "padding: 12px 16px;"
        "}"
        "QPushButton:disabled {"
        "background-color: rgba(44, 47, 60, 0.85);"
        "color: rgba(230, 233, 245, 0.22);"
        "border: 1px solid rgba(255, 255, 255, 0.06);"
        "}"
    )


def _qss_move_typed(rgb_csv, alpha=195):
    fg = _move_btn_text_color(rgb_csv)
    return (
        "QPushButton {"
        f"font-family: 'Cascadia Mono', 'JetBrains Mono', Consolas, monospace;"
        f"font-size: 12pt;"
        f"font-weight: 600;"
        f"background-color: rgba({rgb_csv}, {alpha});"
        f"color: {fg};"
        "border: 1px solid rgba(0, 0, 0, 0.22);"
        "border-radius: 14px;"
        "padding: 12px 16px;"
        "}"
        "QPushButton:hover:enabled {"
        "border: 1px solid rgba(255, 255, 255, 0.42);"
        "}"
        "QPushButton:disabled {"
        "background-color: rgba(44, 47, 60, 0.88);"
        "color: rgba(230, 233, 245, 0.3);"
        "border: 1px solid rgba(255, 255, 255, 0.06);"
        "}"
    )


def _qss_move_chosen(rgb_csv):
    """A move button the player has just picked, while the engine has not answered.
    The button is disabled by then and the typed look is already bold, so bold cannot
    mark it: keep the full colour of its type and frame it instead of dimming it."""
    look = (
        f"background-color: rgba({rgb_csv}, 195);"
        f"color: {_move_btn_text_color(rgb_csv)};"
        "border: 2px solid rgba(255, 255, 255, 0.92);"
    )
    return (
        "QPushButton {"
        f"font-family: 'Cascadia Mono', 'JetBrains Mono', Consolas, monospace;"
        f"font-size: 12pt;"
        f"font-weight: 600;"
        f"{look}"
        "border-radius: 14px;"
        "padding: 12px 16px;"
        "}"
        "QPushButton:disabled {"
        f"{look}"
        "}"
    )


def _qss_switch_slot(hp_rgb_csv):
    return (
        "QPushButton {"
        f"font-family: 'Cascadia Mono', 'JetBrains Mono', Consolas, monospace;"
        f"font-size: 10pt;"
        "background-color: rgba(40, 43, 56, 0.96);"
        f"color: rgb({hp_rgb_csv});"
        "border: 1px solid rgba(255, 255, 255, 0.11);"
        "border-radius: 10px;"
        "padding: 7px 10px 7px 14px;"
        "text-align: left;"
        "}"
        "QPushButton:hover:enabled {"
        "background-color: rgba(52, 56, 72, 0.98);"
        "border: 1px solid rgba(120, 160, 255, 0.35);"
        "}"
        "QPushButton:disabled {"
        "background-color: rgba(34, 36, 46, 0.92);"
        "color: rgba(180, 186, 202, 0.45);"
        "border: 1px solid rgba(255, 255, 255, 0.05);"
        "}"
    )


# HP bar and track while there is no Pokémon to show.  Qt takes an alpha channel
# only in rgba(): rgb(0,0,0,0) still parses, but it warns on every update.
_QSS_HP_HIDDEN = "background-color:rgba(0,0,0,0)"


def _hp_track_style_active():
    return (
        "QLabel {"
        "background-color: rgba(252, 252, 255, 0.94);"
        "border: 1px solid rgba(20, 24, 40, 0.22);"
        "border-radius: 5px;"
        "}"
    )


def _hp_pct_overlay_style():
    return (
        "QLabel {"
        "background-color: transparent;"
        "color: #0d101a;"
        "font-weight: 800;"
        "border: none;"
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
    ff = _ui_font_family()
    return f"""
    QWidget#ClientRoot {{
        background-color: #1f2230;
    }}
    QTextEdit#BattleLog {{
        background-color: #161822;
        color: #d8dce8;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 10px;
        padding: 10px;
        font-family: "Cascadia Mono", "JetBrains Mono", Consolas, monospace;
        font-size: 10pt;
        selection-background-color: #3d4f7a;
    }}
    QLabel#FieldBackdrop {{
        border-radius: 12px;
        border: 1px solid rgba(255, 255, 255, 0.1);
    }}
    QLabel#RoundBadge {{
        color: #f2f5ff;
        font-family: {_accent_font_stack_qss()};
        font-size: 16pt;
        font-weight: 600;
        font-style: italic;
        letter-spacing: 0.03em;
        background-color: rgba(0, 0, 0, 0.35);
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 10px;
        padding: 8px 14px;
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
        border-radius: 10px;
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
        background-color: rgba(34, 36, 46, 0.8);
        border: 1px solid rgba(255, 255, 255, 0.08);
    }}
    QPushButton#MegaBtn[noMark="true"], QPushButton#ZMoveBtn[noMark="true"] {{
        color: #E6EBF4;
        font-family: "{ff}";
        font-size: 12px;
        font-weight: 600;
        padding: 0px 3px;
    }}
    QPushButton#MegaBtn[noMark="true"]:disabled, QPushButton#ZMoveBtn[noMark="true"]:disabled {{
        color: rgba(230, 235, 244, 0.45);
    }}
    QFrame#CondPanel {{
        background-color: #161822;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 10px;
    }}
    QLabel#CondCaption {{
        color: rgba(160, 166, 190, 0.85);
        font-family: "{ff}";
        font-size: 8pt;
        font-weight: 700;
    }}
    QLabel#CondValue {{
        color: #d8dce8;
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
    QToolButton#FxAnimation, QToolButton#FxSound, QToolButton#FxSpeed {{
        background-color: rgba(16, 18, 28, 0.6);
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 6px;
    }}
    QToolButton#FxAnimation:hover:enabled, QToolButton#FxSound:hover:enabled, QToolButton#FxSpeed:hover:enabled {{
        background-color: rgba(40, 44, 60, 0.9);
        border: 1px solid rgba(120, 160, 255, 0.55);
    }}
    QToolButton#FxAnimation:pressed:enabled, QToolButton#FxSound:pressed:enabled, QToolButton#FxSpeed:pressed:enabled {{
        background-color: rgba(24, 26, 36, 0.95);
    }}
    QToolButton#FxAnimation:checked, QToolButton#FxSound:checked {{
        background-color: #4a6cf0;
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QToolButton#FxAnimation:disabled, QToolButton#FxSound:disabled, QToolButton#FxSpeed:disabled {{
        background-color: rgba(16, 18, 28, 0.55);
        border: 1px solid rgba(255, 255, 255, 0.08);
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
