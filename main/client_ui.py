import sys
import os
import re
import secrets
import copy
import html
import pickle
import zipfile
from datetime import datetime

from PyQt5 import QtWidgets
from PyQt5.QtNetwork import QTcpSocket

from lib.functions import move_to_key, pkm_to_key
from main.login_diag import LoginDialog
from main.team_selection import TeamSelectionDialog
from ui import fx_plan
from ui.battle_widgets import Drawer
from ui.fx_player import Player

path = getattr(sys, '_MEIPASS',  os.path.dirname(os.path.abspath(__file__)))
if 'MEI' not in path:
    path+='/..'
path+= '/resource/'


def _writable_project_root():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def _replays_dir():
    d = os.path.join(_writable_project_root(), 'replays')
    os.makedirs(d, exist_ok=True)
    return d
#path = os.path.dirname(os.path.abspath(__file__)) + '/../resource/'
print('path',path)
# Art assets (sprites, icons zip, backdrop) live in a pinned submodule at
# resource/assets; only the program icon avatar.png stays in this repository.
# The extracted icon cache lives at resource/icon (outside the submodule).
assets_root = path + 'assets/'
pkm_path = assets_root + 'pkm/'
icon_path = path + 'icon/'

# The battle backdrops of a new window come out of resource/assets/bg/ at random;
# secrets keeps the pick off the engine's random sequence.
_BACKDROP_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.gif')


def random_backdrop():
    """The backdrop image of a new battle window: one of the battle BGs in
    resource/assets/bg/ picked at random, or the single bg.png of the older
    assets when the folder has none.  None when the assets have neither (the
    field then shows no picture, as before when bg.png was missing)."""
    folder = assets_root + 'bg/'
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(_BACKDROP_EXTS)]
    except OSError:
        names = []
    if names:
        return folder + secrets.choice(names)
    single = assets_root + 'bg.png'
    return single if os.path.isfile(single) else None


def _ensure_icon_dir():
    """Extract the bundled assets icon.zip into resource/icon on first launch.

    The icons ship in the assets submodule (resource/assets/icon.zip); extracting
    them into resource/icon keeps the submodule clean and the project runnable.
    """
    if os.path.isdir(icon_path):
        return
    zip_path = assets_root + 'icon.zip'
    if not os.path.isfile(zip_path):
        return
    try:
        root = os.path.normpath(path)
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                name = info.filename
                if name.endswith('/') or '..' in name.split('/'):
                    continue
                target = os.path.normpath(os.path.join(root, name))
                if not target.startswith(root + os.sep):
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, 'wb') as dst:
                    dst.write(src.read())
    except Exception:
        pass

from PyQt5.QtGui import (
    QFont, QPixmap, QPainter, QColor, QTextCursor, QCursor, QMovie, QIcon, QTextCharFormat,
    QFontMetrics, QTextDocument,
)
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QTextEdit,
    QLabel,
    QPushButton,
    QCheckBox,
    QComboBox,
    QMessageBox,
    QDialog,
    QFileDialog,
)
from PyQt5.QtCore import pyqtSignal, QRect, Qt, QVariantAnimation, QEasingCurve, QSize, QTimer


# Lines from log.translate(event=='round') look like "\nRound 3" → split yields "Round 3"
_BATTLE_LOG_ROUND_LINE = re.compile(r"^(\s*)(Round \d+)(\s*)$", re.IGNORECASE)

_BATTLE_LOG_HR_HTML = (
    '<hr style="border:none;border-top:1px solid rgba(255,255,255,0.14);'
    'margin:10px 0 12px 0;height:0;"/>'
)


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


def _switch_title_font():
    """The title over the switch slots: the interface's own font, bold, a little spaced.  (It was
    the accent font of the round badge, which stood out from the rest of the window.  The spacing is
    set on the font: a style sheet cannot set it.)"""
    font = QFont(_ui_font_family(), 10, QFont.Bold)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 1.4)       # about 0.11 em of 13 px
    return font


def _pivot_gender_symbol(gender):
    if gender == "M":
        return "\u2642"
    if gender == "F":
        return "\u2640"
    return ""


def _pivot_field_caption_parts(pkm):
    """What the name tag of a Pokémon on the field shows: its name, then the text
    that follows it (gender sign and level), as two separate pieces."""
    name = pkm.get("name") or ""
    sym = _pivot_gender_symbol(pkm.get("gender"))
    lv = pkm.get("lv")
    suffix = ""
    if sym:
        suffix += " " + sym
    if lv is not None and lv != "":
        suffix += f" Lv.{lv}"
    return name, suffix


def _move_btn_text_color(rgb_csv):
    r, g, b = (int(x.strip()) for x in rgb_csv.split(","))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#0e1118" if lum > 155 else "#f4f6fc"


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


def _apply_field_caption_label(label, pkm):
    """Name tag of the Pokémon on the field (no Pokémon, or '', hides it).  The tag is
    a fixed 150px wide: a name that does not fit is elided, while its gender and level
    always stay, and the tag's tooltip carries the whole text."""
    if not pkm:
        label.setStyleSheet(_field_caption_style_hidden())
        label.setText("")
        label.setToolTip("")
        return
    name, suffix = _pivot_field_caption_parts(pkm)
    # The visible style also sets the font (heavier than the widget's own), so measure
    # with the style already in place.
    label.setStyleSheet(_field_caption_style_active())
    label.ensurePolished()
    fm = QFontMetrics(label.font())
    room = label.width() - 16                       # the tag style's padding and border
    room_for_name = max(room - fm.boundingRect(suffix).width(), 24)
    label.setText(fm.elidedText(name, Qt.ElideRight, room_for_name) + suffix)
    label.setToolTip(name + suffix)


def _set_switch_slot_text(button, name, hp_line):
    """The two lines of a switch slot: the Pokémon's name and its HP.  The slot is a
    fixed width with an icon on its left; a name that does not fit is elided (it used
    to be cut after ten letters).  The slot's tooltip, set by the caller, has the
    whole name."""
    fm = QFontMetrics(button.font())

    def width(text):
        return fm.boundingRect(text).width()

    # What the slot spends on everything but its widest line of text: the icon, the
    # space after it, the padding and the border.  It is measured with a short name,
    # because the button's own size hint is capped for long texts.
    short = 'M'
    button.setText(short + '\n' + hp_line)
    rest = button.sizeHint().width() - max(width(short), width(hp_line))
    room = button.width() - rest
    shown = name
    if width(name) > room:
        shown = fm.elidedText(name, Qt.ElideRight, max(room, 1))
    button.setText(shown + '\n' + hp_line)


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
    QLabel#SwitchTitle {{
        color: rgba(176, 182, 204, 0.95);
    }}
    QLabel#PkmThumb {{
        background-color: rgba(0, 0, 0, 0.25);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 8px;
    }}
    QPushButton#ConnectBtn {{
        font-family: "{ff}";
        font-size: 10pt;
        font-weight: 600;
        color: #f0f4ff;
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
            stop:0 #4a6cf0, stop:1 #3558d6);
        border: 1px solid rgba(255, 255, 255, 0.22);
        border-radius: 9px;
        padding: 6px 14px;
    }}
    QPushButton#ConnectBtn:hover {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
            stop:0 #5a7aff, stop:1 #4568e8);
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QPushButton#ConnectBtn:pressed {{
        background: #2f4cb8;
    }}
    QPushButton#SurrenderBtn {{
        font-family: "{ff}";
        font-size: 10pt;
        font-weight: 600;
        color: #ffd0d0;
        background-color: rgba(180, 60, 70, 0.35);
        border: 1px solid rgba(255, 120, 130, 0.45);
        border-radius: 9px;
        padding: 6px 14px;
    }}
    QPushButton#SurrenderBtn:hover {{
        background-color: rgba(200, 70, 82, 0.5);
        border: 1px solid rgba(255, 150, 160, 0.55);
    }}
    QPushButton#SurrenderBtn:pressed {{
        background-color: rgba(160, 50, 60, 0.55);
    }}
    QPushButton#SurrenderBtn:disabled {{
        color: rgba(255, 200, 200, 0.35);
        background-color: rgba(80, 45, 50, 0.35);
        border: 1px solid rgba(255, 100, 110, 0.15);
    }}
    QPushButton#RematchBtn {{
        font-family: "{ff}";
        font-size: 10pt;
        font-weight: 600;
        color: #dff7ee;
        background-color: rgba(50, 140, 110, 0.4);
        border: 1px solid rgba(120, 220, 180, 0.45);
        border-radius: 9px;
        padding: 6px 14px;
    }}
    QPushButton#RematchBtn:hover:enabled {{
        background-color: rgba(60, 160, 125, 0.52);
        border: 1px solid rgba(150, 235, 200, 0.55);
    }}
    QPushButton#RematchBtn:pressed {{
        background-color: rgba(40, 110, 88, 0.55);
    }}
    QPushButton#RematchBtn:disabled {{
        color: rgba(200, 230, 215, 0.3);
        background-color: rgba(45, 65, 58, 0.35);
        border: 1px solid rgba(100, 160, 130, 0.12);
    }}
    QPushButton#ReplayBtn {{
        font-family: "{ff}";
        font-size: 10pt;
        font-weight: 600;
        color: #e8ecff;
        background-color: rgba(90, 110, 200, 0.38);
        border: 1px solid rgba(150, 170, 255, 0.42);
        border-radius: 9px;
        padding: 6px 14px;
    }}
    QPushButton#ReplayBtn:hover:enabled {{
        background-color: rgba(105, 128, 220, 0.5);
        border: 1px solid rgba(170, 190, 255, 0.55);
    }}
    QPushButton#ReplayBtn:pressed {{
        background-color: rgba(70, 88, 170, 0.52);
    }}
    QPushButton#ReplayBtn:disabled {{
        color: rgba(210, 220, 245, 0.3);
        background-color: rgba(45, 52, 80, 0.35);
        border: 1px solid rgba(100, 120, 180, 0.15);
    }}
    QPushButton#LoadReplayBtn {{
        font-family: "{ff}";
        font-size: 10pt;
        font-weight: 600;
        color: #fff4e8;
        background-color: rgba(200, 130, 55, 0.38);
        border: 1px solid rgba(255, 190, 110, 0.45);
        border-radius: 9px;
        padding: 6px 14px;
    }}
    QPushButton#LoadReplayBtn:hover:enabled {{
        background-color: rgba(220, 150, 70, 0.5);
        border: 1px solid rgba(255, 210, 140, 0.55);
    }}
    QPushButton#LoadReplayBtn:pressed {{
        background-color: rgba(170, 100, 45, 0.52);
    }}
    QPushButton#LoadReplayBtn:disabled {{
        color: rgba(245, 225, 200, 0.3);
        background-color: rgba(70, 55, 40, 0.35);
        border: 1px solid rgba(160, 120, 70, 0.15);
    }}
    QCheckBox {{
        font-family: "{ff}";
        font-size: 10pt;
        color: rgba(230, 233, 245, 0.9);
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border-radius: 5px;
        border: 1px solid rgba(255, 255, 255, 0.22);
        background-color: rgba(40, 43, 56, 0.95);
    }}
    QCheckBox::indicator:checked {{
        background-color: #4a6cf0;
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QCheckBox::indicator:hover {{
        border: 1px solid rgba(120, 160, 255, 0.55);
    }}
    QCheckBox::indicator:disabled {{
        background-color: rgba(34, 36, 46, 0.8);
        border: 1px solid rgba(255, 255, 255, 0.08);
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
        background-color: rgba(40, 43, 56, 0.92);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 7px;
    }}
    QToolButton#FxAnimation:hover:enabled, QToolButton#FxSound:hover:enabled, QToolButton#FxSpeed:hover:enabled {{
        background-color: rgba(52, 56, 72, 0.98);
        border: 1px solid rgba(120, 160, 255, 0.55);
    }}
    QToolButton#FxAnimation:pressed:enabled, QToolButton#FxSound:pressed:enabled, QToolButton#FxSpeed:pressed:enabled {{
        background-color: rgba(34, 36, 46, 0.95);
    }}
    QToolButton#FxAnimation:checked, QToolButton#FxSound:checked {{
        background-color: #4a6cf0;
        border: 1px solid rgba(255, 255, 255, 0.35);
    }}
    QToolButton#FxAnimation:disabled, QToolButton#FxSound:disabled, QToolButton#FxSpeed:disabled {{
        background-color: rgba(34, 36, 46, 0.8);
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

from data.moves import Moves
from engine.project import LEFT
from lib.const import *


# ---------------------------------------------------------------------------
# Battle-status formatting.  Pure functions on the state dict: the condition
# panel, the pivot badges and the turn prompt all read from here, so the
# wording can be unit-tested without a QApplication.
# ---------------------------------------------------------------------------

_C_HAZARD = '#ff9d7a'
_C_SCREEN = '#8fd0ff'
_C_FIELD = '#ffe08a'
_C_BOOST = '#ff9494'
_C_DROP = '#8fb8ff'
_C_VOLATILE = '#ffcf7a'
_C_PLAIN = '#d8dce8'
_C_EMPTY = 'rgba(160, 166, 190, 0.45)'
_COND_EMPTY_HTML = '<span style="color:%s">—</span>' % _C_EMPTY

# status condition -> (token, full name, background, foreground)
_STATUS_BADGES = {
    'brn': ('BRN', 'Burned', '#ff8a5c', '#2a1200'),
    'par': ('PAR', 'Paralyzed', '#ffe066', '#2a2000'),
    'psn': ('PSN', 'Poisoned', '#c88cff', '#1d0a33'),
    'tox': ('TOX', 'Badly poisoned', '#9a5cff', '#f7f2ff'),
    'slp': ('SLP', 'Asleep', '#aab2c8', '#141824'),
    'frz': ('FRZ', 'Frozen', '#8fe3ff', '#03222e'),
}

# volatile statuses worth a token.  A key the engine sets but this table does
# not know still shows up, prettified, so nothing active is hidden.
_VSTATUS_NAMES = {
    'confusion': 'Confused', 'taunt': 'Taunt', 'encore': 'Encore', 'disable': 'Disable',
    'attract': 'Infatuated', 'partiallytrapped': 'Trapped', 'uproar': 'Uproar',
    'nightmare': 'Nightmare', 'leechseed': 'Leech Seed', 'substitute': 'Substitute',
    'mustrecharge': 'Recharging', 'destinybond': 'Destiny Bond', 'focusenergy': 'Focused',
    'lockon': 'Lock-On', 'rage': 'Rage', 'curse': 'Cursed', 'ingrain': 'Ingrain',
    'aquaring': 'Aqua Ring', 'charge': 'Charged', 'stockpile': 'Stockpile',
    'magnetrise': 'Levitating', 'telekinesis': 'Telekinesis', 'healblock': 'Heal Block',
    'embargo': 'Embargo', 'torment': 'Torment', 'protect': 'Protected', 'endure': 'Enduring',
    'flinch': 'Flinched', 'roost': 'Roosted', 'magiccoat': 'Magic Coat',
}
# volatiles whose value is a number of turns (the others count layers or hold HP).  On my side every one the
# engine counts; on the other side only those whose count the public history gives (``engine.project.LEFT``):
# of the rest a seat is told a flag under the information contract, and a flag is no count.
_VSTATUS_TURNS = ('confusion', 'taunt', 'encore', 'disable', 'attract', 'partiallytrapped',
                  'uproar', 'nightmare', 'healblock', 'embargo', 'telekinesis')
_VSTATUS_TOLD = tuple(sorted(LEFT))

_WEATHER_NAMES = {'sunnyday': 'Sun', 'RainDance': 'Rain', 'Sandstorm': 'Sandstorm', 'hail': 'Hail'}
_PSEUDO_NAMES = {
    'trickroom': 'Trick Room', 'magicroom': 'Magic Room', 'wonderroom': 'Wonder Room',
    'fairylock': 'Fairy Lock', 'gravity': 'Gravity', 'iondeluge': 'Ion Deluge',
    'mudsport': 'Mud Sport', 'watersport': 'Water Sport',
}

# side condition -> (name, kind).  The kind tells what the number in the state
# means: layers of a hazard, turns left on a wall, or just "set" for a hazard
# that stays until cleared.
_SIDE_NAMES = {
    'stealthrock': ('Stealth Rock', 'hazard'),
    'spikes': ('Spikes', 'layers'),
    'toxicspikes': ('Toxic Spikes', 'layers'),
    'stickyweb': ('Sticky Web', 'hazard'),
    'reflect': ('Reflect', 'turns'),
    'lightscreen': ('Light Screen', 'turns'),
    'auroraveil': ('Aurora Veil', 'turns'),
    'safeguard': ('Safeguard', 'turns'),
    'mist': ('Mist', 'turns'),
    'tailwind': ('Tailwind', 'turns'),
    'luckychant': ('Lucky Chant', 'turns'),
    'quickguard': ('Quick Guard', 'turns'),
    'wideguard': ('Wide Guard', 'turns'),
    'matblock': ('Mat Block', 'turns'),
    'craftyshield': ('Crafty Shield', 'turns'),
}

# turn-prompt look by phase kind: (text, border, background)
_PROMPT_LOOKS = {
    'action': ('#eafff5', 'rgba(120, 220, 180, 0.60)', 'rgba(20, 70, 55, 0.55)'),
    'waiting': ('rgba(236, 240, 255, 0.82)', 'rgba(255, 255, 255, 0.14)', 'rgba(0, 0, 0, 0.35)'),
    'won': ('#dff7ee', 'rgba(120, 220, 180, 0.60)', 'rgba(30, 110, 80, 0.55)'),
    'lost': ('#ffd6d6', 'rgba(255, 120, 130, 0.55)', 'rgba(120, 40, 50, 0.55)'),
    'ended': ('rgba(236, 240, 255, 0.88)', 'rgba(255, 255, 255, 0.20)', 'rgba(0, 0, 0, 0.40)'),
    'replay': ('#e8ecff', 'rgba(150, 170, 255, 0.50)', 'rgba(60, 70, 130, 0.50)'),
}


def _esc(text):
    return html.escape(str(text), quote=False)


def _to_int(val):
    if type(val) is bool:
        return 0
    try:
        return int(val)
    except (TypeError, ValueError):
        return 0


def _plain_token(text, tip, color):
    """One coloured item of a status row; `tip` is its line in the tooltip."""
    return (str(text), str(tip),
            '<span style="color:%s; font-weight:600;">%s</span>' % (color, _esc(text)))


def _timed_token(name, turns, color):
    """'Rain 3' when a turn count is known, the bare name otherwise."""
    if turns > 0:
        return _plain_token('%s %d' % (name, turns), '%s: %d turns left' % (name, turns), color)
    return _plain_token(name, name, color)


# What a tag that brings no colour of its own is written on (a stat stage, a volatile status)
_TAG_GROUND = 'rgba(14, 17, 27, 0.78)'
_NNBSP = '\u00a0'


def _tokens_html(tokens, tagged=False):
    """The tokens as rich text.  ``tagged``: each on a ground of its own, as the badges of a Pokémon
    on the field are -- a status condition in its colour, anything else on a dark tag -- and nothing
    around the row (it used to be one grey pill round all of them)."""
    if not tagged:
        return '&nbsp;&nbsp;'.join(t[2] for t in tokens)
    out = []
    for token in tokens:
        body = token[2]
        if 'background-color' not in body:
            body = '<span style="background-color:%s;">&nbsp;%s&nbsp;</span>' % (_TAG_GROUND, body)
        out.append(body)
    return '&nbsp;&nbsp;'.join(out)


def _tokens_tip(tokens):
    return '\n'.join(t[1] for t in tokens)


def _pivot_tokens(pkm, foe=False):
    """What is on one Pokémon right now: status condition, stat stages, volatiles.  ``foe``: a Pokémon of the other
    side, whose counts are shown where alone they are told."""
    tokens = []
    status = pkm.get('status')
    if status:
        badge = _STATUS_BADGES.get(str(status).lower())
        if badge:
            token, full, bg, fg = badge
            tokens.append((token, full, (
                '<span style="background-color:%s; color:%s; font-weight:700;">&nbsp;%s&nbsp;</span>'
                % (bg, fg, token))))
        else:
            tokens.append(_plain_token(str(status).upper(), 'Status: ' + str(status), _C_VOLATILE))
    stat_lv = pkm.get('stat_lv') or {}
    for key in stat_lv:                        # engine order, the same as the tooltip
        lv = _to_int(stat_lv.get(key))
        if not lv:
            continue
        name = upper_stat.get(key, str(key).title())
        tokens.append(_plain_token('%+d %s' % (lv, name), '%s %+d' % (name, lv),
                                   _C_BOOST if lv > 0 else _C_DROP))
    vstatus = pkm.get('vstatus') or {}
    for key, val in vstatus.items():
        if not val:
            continue
        name = _VSTATUS_NAMES.get(key, str(key).replace('_', ' ').title())
        if key in (_VSTATUS_TOLD if foe else _VSTATUS_TURNS) and type(val) is int:
            tokens.append(_timed_token(name, val, _C_VOLATILE))
        else:
            tokens.append(_plain_token(name, name, _C_VOLATILE))
    return tokens


def _field_tokens(env):
    """Field-wide conditions: weather, terrain, pseudo-weather."""
    env = env or {}
    tokens = []
    weather = env.get('weather') or {}
    key = weather.get('name')
    if key:
        name = _WEATHER_NAMES.get(key, WeatherNames.get(key, str(key)))
        tokens.append(_timed_token(name, _to_int(weather.get('remain')), _C_FIELD))
    terrain = env.get('terrain') or {}
    key = terrain.get('name')
    if key:
        name = WeatherNames.get(key, str(key).title())
        tokens.append(_timed_token(name, _to_int(terrain.get('remain')), _C_FIELD))
    for key, val in (env.get('pseudo_weather') or {}).items():
        if val:
            name = _PSEUDO_NAMES.get(key, WeatherNames.get(key, str(key).title()))
            tokens.append(_timed_token(name, _to_int(val), _C_FIELD))
    return tokens


def _side_tokens(sidecond, slotcond=None):
    """One side's conditions: hazards first, then walls, then its slot (Wish)."""
    tokens = []
    sidecond = sidecond or {}
    for key in _SIDE_NAMES:
        val = sidecond.get(key, 0)
        if not val:
            continue
        name, kind = _SIDE_NAMES[key]
        if kind == 'layers':
            n = _to_int(val)
            tokens.append(_plain_token(
                name if n <= 1 else '%s ×%d' % (name, n),
                '%s: %d layer%s' % (name, n, '' if n == 1 else 's'), _C_HAZARD))
        elif kind == 'turns':
            tokens.append(_timed_token(name, _to_int(val), _C_SCREEN))
        else:
            tokens.append(_plain_token(name, name, _C_HAZARD))
    for key, val in sidecond.items():          # engine keys the table does not know
        if val and key not in _SIDE_NAMES:
            tokens.append(_plain_token(str(key).title(), str(key), _C_SCREEN))
    for key, val in (slotcond or {}).items():
        if not val:
            continue
        turns = _to_int(val.get('turn')) if isinstance(val, dict) else 0
        tokens.append(_timed_token(str(key).title(), turns, _C_FIELD))
    return tokens


def _turn_prompt(phase, online, round_no=None):
    """(kind, text) of the turn prompt for a UI phase; ('idle', '') hides it."""
    if phase == 'waiting':
        return 'waiting', 'Waiting for the opponent…' if online else 'Resolving turn…'
    return {
        'move': ('action', 'Choose a move or switch'),
        'switch': ('action', 'Choose a Pokémon to send out'),
        'matchmaking': ('waiting', 'Waiting for a match…'),
        'won': ('won', 'Victory!'),
        'lost': ('lost', 'You lost the battle'),
        'over': ('ended', 'Battle over'),
        'ended': ('ended', 'Battle ended'),
        'replay': ('replay', 'Replay · Round %s' % round_no),
        'replay_done': ('replay', 'Replay finished'),
    }.get(phase, ('idle', ''))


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


def _set_tokens_label(label, tokens, empty_html='', snug=False):
    """Show tokens as coloured rich text on a single-line label.  When they do not
    fit, fall back to elided plain text; the tooltip keeps everything either way.

    With `snug` the label is a row of tags (the badges of a Pokémon on the field): hidden while
    empty, otherwise shrunk to its text, each token on a ground of its own.  It stays on
    `_anchor_x`, and only grows to the left (never past `_right_limit`) when it is wider than the
    room to the right of that anchor.  What does not fit is elided on one dark pill instead."""
    if not tokens:
        label.setText(empty_html)
        label.setToolTip('')
        if snug:
            label.setVisible(False)
        return
    plain = '   '.join(t[0] for t in tokens)
    label.ensurePolished()
    fm = QFontMetrics(label.font())
    avail = label._max_w - 20 if snug else label.width() - 6
    if snug:
        # a tag is its text with a no-break space on either side; two between tags
        wide = _NNBSP + (_NNBSP * 4).join(t[0] for t in tokens) + _NNBSP
        tagged = fm.boundingRect(wide).width() + 12 <= avail
    else:
        tagged = False
    if tagged:
        text = _tokens_html(tokens, tagged=True)
    elif snug or fm.boundingRect(plain).width() + 12 > avail:
        text = '<span style="color:%s">%s</span>' % (
            _C_PLAIN, _esc(fm.elidedText(plain, Qt.ElideRight, avail)))
    else:
        text = _tokens_html(tokens)
    wrapped = snug and not tagged
    label.setText(text)
    if snug:
        if bool(label.property('wrapped')) != wrapped:
            label.setProperty('wrapped', wrapped)
            label.style().unpolish(label)             # the style sheet selects on the property
            label.style().polish(label)
        doc = QTextDocument()
        doc.setDefaultFont(label.font())
        doc.setHtml(text)
        _, y, _, h = label.geometry().getRect()
        w = min(label._max_w, int(doc.idealWidth()) + 20)
        # a row of tags starts at the anchor's edge (the document has a margin of 4 that the pill
        # of elided text is drawn on, and keeps)
        x = label._anchor_x if wrapped else label._anchor_x - 4
        if label._right_limit is not None:
            x = min(x, label._right_limit - w)
        label.setGeometry(x, y, w, h)
        label.setVisible(True)
    label.setToolTip(_tokens_tip(tokens))


def _set_pivot_badges(label, pkm, foe=False):
    """Status / stat stages / volatiles of the Pokémon on the field, or none; ``foe``: the other side's."""
    _set_tokens_label(label, _pivot_tokens(pkm, foe) if pkm else [], snug=True)

class Client_UI(QWidget):
    add_signal = pyqtSignal(dict)
    chg_pivot_signal = pyqtSignal(bool, str)

    def on_surrender_clicked(self):
        if self.replay_only:
            return
        reply = QMessageBox.question(
            self,
            'Surrender',
            'Are you sure you want to surrender? The battle will end immediately and the log will record your surrender.',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self.client.request_surrender()

    def on_rematch_clicked(self):
        if self.replay_only:
            return
        self.rematch_button.setEnabled(False)
        self.replay_button.setEnabled(False)
        self.load_replay_button.setEnabled(False)
        team_dlg = TeamSelectionDialog(self, choose_opponent=not self.online)
        setup = team_dlg.get_setup() if team_dlg.exec_() == QDialog.Accepted else None
        if setup is None or setup.team is None:
            self._after_setup_dialog()
            return
        # Clear the finished battle before the new one starts, otherwise the old
        # log/snapshots linger and the next replay concatenates two battles.
        self.log.clear()
        self.flush_ui()
        if self.online:
            self.client.set_pending_team_choice(setup.team)
            self.client.request_rematch_online()
        else:
            self.client.start_local_battle(setup.team, setup.ai_level, rematch=True)

    def _after_setup_dialog(self):
        """Put back what Rematch disabled while the setup dialog was open."""
        self.rematch_button.setEnabled(True)
        self.replay_button.setEnabled(bool(self._replay_snapshots))
        self.load_replay_button.setEnabled(True)

    def _cancel_replay(self):
        if getattr(self, '_replay_timer', None) is not None:
            self._replay_timer.stop()
            self._replay_timer.deleteLater()
            self._replay_timer = None
        if self.fx is not None:
            self.fx.interrupt(True)          # the beat of the replay is not gone on with (ui/fx_player.py)
        self._replay_active = False
        rb = getattr(self, 'replay_button', None)
        if rb is not None:
            rb.setText('Replay')

    def _apply_replay_playback_lock(self):
        """During replay, force-disable all battle inputs (update() re-enables them by state)."""
        self.disable_buttons()
        self.surrender_button.setEnabled(False)
        self.rematch_button.setEnabled(False)
        self.replay_button.setEnabled(True)
        self.load_replay_button.setEnabled(True)
        self.replay_button.setText('Stop')

    def _replay_user_stop(self):
        if getattr(self, '_replay_timer', None) is not None:
            self._replay_timer.stop()
            self._replay_timer.deleteLater()
            self._replay_timer = None
        if self.fx is not None:
            self.fx.interrupt(True)          # stopped: not gone on with
        self._replay_active = False
        self.replay_button.setText('Replay')
        self._rebuild_battle_log_from_snapshots()
        self._replay_done = True
        self.lock_ui_game_over()
        self._refresh_prompt()

    def _reset_battle_field_state(self):
        for move in self.moves:
            move.setText('')
            move.setEnabled(False)
            move.setStyleSheet(_qss_move_idle())

        for sw in self.pkm_switch:
            sw.setText('')
            sw.setEnabled(False)
            sw.setIcon(QIcon())
            sw.setStyleSheet(_qss_switch_slot("145,153,161"))

        for mini in self.mypkm_mini:
            mini.setPixmap(QPixmap())

        for mini in self.foepkm_mini:
            mini.setPixmap(QPixmap())

        self.z_move.setEnabled(False)
        self.mega.setEnabled(False)

        self.round_label.setText('')
        self.round_label.setToolTip('')
        _set_pivot_badges(self.myPivotBadges, None)
        _set_pivot_badges(self.foePivotBadges, None)
        for row in (self.cond_field, self.cond_my, self.cond_foe):
            row.setText(_COND_EMPTY_HTML)
            row.setToolTip('')
        self.prompt_label.setText('')
        self.prompt_label.setVisible(False)
        self.myPivot.setMovie(QMovie(''))
        self.foePivot.setMovie(QMovie(''))
        if self.fx is not None:
            self.fx.sprite('my', '')         # the stage shows neither (ui/fx_player.py)
            self.fx.sprite('foe', '')

        self.myPivotMaxHP.setText('')
        self.myPivotPct.setText('')
        _apply_field_caption_label(self.myPivotCaption, "")
        self.myPivot.setToolTip('')
        self.myPivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotPct.setStyleSheet("background-color: transparent; border: none;")

        self.foePivot.setToolTip('')
        self.foePivotMaxHP.setText('')
        self.foePivotPct.setText('')
        _apply_field_caption_label(self.foePivotCaption, "")
        self.foePivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotPct.setStyleSheet("background-color: transparent; border: none;")

        self._stop_hp_anim('my')
        self._stop_hp_anim('foe')
        self._prev_my_field_key = None
        self._prev_my_field_alive = False
        self._prev_foe_field_key = None
        self._prev_foe_field_alive = False
        self._my_ko_cleared = True
        self._foe_ko_cleared = True
        self._last_my_hp_field_key = None
        self._last_foe_hp_field_key = None
        self._my_hp_display_perc = 1.0
        self._foe_hp_display_perc = 1.0

    def on_replay_clicked(self):
        if self._replay_active:
            self._replay_user_stop()
            return
        if not self._replay_snapshots:
            return
        self._begin_replay()

    def _begin_replay(self):
        self._cancel_replay()
        if not self._replay_snapshots:
            return
        self._replay_active = True
        self._replay_done = False
        self.replay_button.setText('Stop')
        self.replay_button.setEnabled(True)
        self.rematch_button.setEnabled(False)
        self._reset_battle_field_state()
        self._replay_index = 0
        self.log.clear()
        self._battlelog_round_lines = 0
        self._replay_step()

    def _rebuild_battle_log_from_snapshots(self):
        self.log.clear()
        self._battlelog_round_lines = 0
        for snap in self._replay_snapshots:
            line = snap.get('log')
            if line:
                self._append_battle_log_line(line)
        self.log.moveCursor(QTextCursor.End)

    def _replay_step(self):
        if self._replay_index >= len(self._replay_snapshots):
            self._replay_finish()
            return
        snap = self._replay_snapshots[self._replay_index]
        self._replay_index += 1
        # a beat of a replay saved with animations is played as it was (ui/fx_player.py); then on to the next
        if self.fx is not None and self.fx.replay(snap, self._replay_after):
            return
        line = snap.get('log')
        if line:
            self._append_battle_log_line(line)
            self.log.moveCursor(QTextCursor.End)
        self.update(snap['state'], snap.get('action_required'))
        self._replay_after()

    def _replay_after(self):
        if self._replay_index < len(self._replay_snapshots):
            self._replay_timer = QTimer(self)
            self._replay_timer.setSingleShot(True)
            self._replay_timer.timeout.connect(self._replay_step)
            self._replay_timer.start(450)
        else:
            self._replay_finish()

    def _replay_finish(self):
        self._replay_active = False
        if getattr(self, '_replay_timer', None) is not None:
            self._replay_timer.stop()
            self._replay_timer.deleteLater()
            self._replay_timer = None
        self.replay_button.setText('Replay')
        self._replay_done = True
        self.lock_ui_game_over()
        self._refresh_prompt()

    def toggle_connection(self):
        if self.replay_only:
            return
        if self.client.socket.state() != QTcpSocket.ConnectedState:
            dialog = LoginDialog(self)
            if not dialog.exec_():
                return
            username, password, host, port_str = dialog.get_user_info()
            port = int(port_str)                # the dialog checks the form before it closes
            # online the opponent is a person: there is no level to choose
            team_dlg = TeamSelectionDialog(self)
            setup = team_dlg.get_setup() if team_dlg.exec_() == QDialog.Accepted else None
            if setup is None or setup.team is None:
                return
            self.client.set_pending_team_choice(setup.team)
            self.client.connect_to_server(host, port, username, password)
            # connectToHost is async: show a pending state until connected/error fires.
            self.connect_button.setText("Connecting...")
            self.connect_button.setEnabled(False)
        else:
            self.client.disconnect_from_server()
            self.connect_button.setText("Connect")

    def _on_socket_connected(self):
        self.connect_button.setEnabled(True)
        self.connect_button.setText("Disconnect")

    def _on_socket_error(self, *args):
        self.connect_button.setEnabled(True)
        self.connect_button.setText("Connect")


    def disable_buttons(self):
        for move in self.moves:
            move.setEnabled(False)

        for sw in self.pkm_switch:
            sw.setEnabled(False)

        self.z_move.setEnabled(False)
        self.mega.setEnabled(False)

    def lock_ui_game_over(self):
        """Disable all battle actions including Surrender (normal win, loss, or surrender)."""
        self.disable_buttons()
        self.surrender_button.setEnabled(False)
        self.rematch_button.setEnabled(not self.replay_only)
        self.replay_button.setEnabled(bool(self._replay_snapshots))
        self.load_replay_button.setEnabled(True)

    def _save_replay_autosave(self):
        if not self._replay_snapshots:
            return
        try:
            out_dir = _replays_dir()
            name = datetime.now().strftime('battle_%Y%m%d_%H%M%S_%f') + '.pkl'
            fp = os.path.join(out_dir, name)
            with open(fp, 'wb') as f:
                pickle.dump(self._replay_snapshots, f, protocol=4)
            self.update_status(f'Replay saved: {fp}')
        except Exception as e:
            QMessageBox.warning(self, 'Save replay', f'Could not save replay:\n{e}')

    def _validate_replay_snapshots(self, data):
        if not isinstance(data, list) or not data:
            return False
        for snap in data:
            if not isinstance(snap, dict) or 'state' not in snap:
                return False
        return True

    def on_load_replay_clicked(self):
        if not self._load_replay_allowed():
            QMessageBox.warning(
                self, 'Load replay',
                'Cannot load a replay while a battle is in progress.',
            )
            return
        start_dir = _replays_dir()
        path, _ = QFileDialog.getOpenFileName(
            self,
            'Load battle replay',
            start_dir,
            'Pokemon battle replay (*.pkl);;All files (*)',
        )
        if not path:
            return
        try:
            with open(path, 'rb') as f:
                data = pickle.load(f)
        except Exception as e:
            QMessageBox.critical(self, 'Load replay', f'Could not read file:\n{e}')
            return
        if not self._validate_replay_snapshots(data):
            QMessageBox.critical(
                self,
                'Load replay',
                'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).',
            )
            return
        self._cancel_replay()
        self._replay_snapshots = [copy.deepcopy(s) for s in data]
        self._replay_auto_saved = True
        self._rebuild_battle_log_from_snapshots()
        self.lock_ui_game_over()
        self.update_status(f'Loaded replay: {path}')
        self._begin_replay()

    def flush_ui(self):
        self._cancel_replay()
        if self.fx is not None:
            self.fx.reset()                   # another battle: nothing is played, nothing stays on the field
        self._replay_snapshots.clear()
        self._replay_auto_saved = False
        self._battle_started = False
        self._battle_over = False
        self._battle_aborted = False
        self._last_loser = None
        self._replay_done = False
        self.action_required = None       # the next battle has not asked for anything yet
        self._reset_battle_field_state()
        self.surrender_button.setEnabled(not self.replay_only)
        self.rematch_button.setEnabled(False)
        self.replay_button.setEnabled(False)
        self.load_replay_button.setEnabled(self._load_replay_allowed())
        self._refresh_prompt()

    def _load_replay_allowed(self):
        """Load is only safe when no live battle is running: replay_only, game over,
        or not yet started and not connected to a live online session."""
        if self.replay_only:
            return True
        if self._battle_over:
            return True
        if self._battle_started:
            return False
        return self.client.socket.state() != QTcpSocket.ConnectedState

    def onDisconnect(self):
        self.flush_ui()
        self.connect_button.setEnabled(True)
        self.connect_button.setText("Connect")

    def onConnect(self):
        self.flush_ui()

    def _shutdown_battle_environment(self):
        if getattr(self, '_shutdown_battle_environment_done', False):
            return
        self._shutdown_battle_environment_done = True
        c = self.client
        if c is None:
            return
        try:
            if c.socket.state() == QTcpSocket.ConnectedState:
                c.disconnect_from_server()
            g = c.game
            if g is not None:
                g.shutdown_and_join()
        except Exception:
            pass

    def closeEvent(self, event):
        self._shutdown_battle_environment()
        super().closeEvent(event)

    def change_movie(self, back, name):
        mv_name = name.replace(' ', '-').lower() + '.gif'
        if back:
            movie = self.myPivot.movie()
            file_name = pkm_path + 'back/' + mv_name
        else:
            movie = self.foePivot.movie()
            file_name = pkm_path + mv_name
        if self.fx is not None:                # the stage shows it too (ui/fx_player.py)
            self.fx.sprite('my' if back else 'foe', '' if name == 'none' else mv_name)

        if file_name.split('/')[-1] != movie.fileName().split('/')[-1]:
            movie.setFileName(file_name)
            movie.stop()
            movie.start()

    def update_messages(self, message):
        if message[0] == '~':
            self.add_log(message[1:])
        else:
            # game message
            msg_grp = message.split('^')
            print('groups',len(msg_grp))
            if len(msg_grp) == 1:
                self.msg_buf += msg_grp[0]
            else:
                msg = self.msg_buf + msg_grp[0]
                self.add_log(eval(msg))
                for msg in msg_grp[1:-1]:
                    self.add_log(eval(msg))
                self.msg_buf = msg_grp[-1]
                # TO DELETE
                #  self.msg_buf += msg['val']
                #  if msg['end'] == 0:
                #       return
                #   msg= self.msg_buf
                #  self.msg_buf = ''

    def update_status(self, status):
        """更新状态显示"""
        self.log.append(f"[Status] {status}")

    def setBold(self,button,en):
        font = button.font()
        font.setBold(en)
        button.setFont(font)

    def __init__(self, client, uid=1, online=False, replay_only=False, ask_setup=True, embedded=False):
        """``ask_setup``: a local battle asks for its setup (team, opponent) as soon
        as the window is up, and starts from it.  False for a seat whose team is
        given some other way.

        ``embedded``: the battle is a page of the lobby (ui/lobby.py), not a window of its own: it
        is not shown here and not put in the middle of the screen; the lobby shows its page."""
        super(Client_UI, self).__init__()
        self.uid = uid
        self.online = online
        self.replay_only = replay_only
        self.embedded = embedded
        self._last_state = None           # the last state the window was set to (to set the panel of conditions again)

        self.z_mask = [False for _ in range(4)]
        self.move_mask = [False for _ in range(4)]
        self._move_colors = [None for _ in range(4)]   # type colour of each move button as last shown

        self.msg_buf = ''

        self._replay_snapshots = []
        self._replay_auto_saved = False
        self._replay_active = False
        self._replay_index = 0
        self._replay_timer = None
        self._battle_started = False
        self._battle_over = False
        self._battle_aborted = False     # the engine signalled End without a loser
        self._last_loser = None
        self._last_round = None
        self._replay_done = False        # a replay just ended; live state resumes on its next update

        self.action_required = False
        self.fx = None                # the battle animated (ui/fx_player.py): made by init_ui
        self.client = client
        self.client.set_ui(self)
        self.client.signals.new_message.connect(self.update_messages)
        self.client.signals.status_updated.connect(self.update_status)
        self.client.socket.connected.connect(self._on_socket_connected)
        self.client.socket.errorOccurred.connect(self._on_socket_error)

        self.init_ui()

        if ask_setup and not self.online and not self.replay_only:
            setup = self.ask_battle_setup()
            if setup is None:
                self.close()                # nothing was started, so there is nothing to stay for
            else:
                self.apply_setup(setup)

    def ask_battle_setup(self, choose_opponent=True, tier=None):
        """The setup dialog before a battle: the team, and with ``choose_opponent``
        (against the computer) how strong the opponent is.  ``tier`` is the tier of a game
        that is decided already (local two-player: the second player's).  Returns ``None``
        when the dialog was cancelled or gave no team."""
        team_dlg = TeamSelectionDialog(self, choose_opponent=choose_opponent, tier=tier)
        setup = team_dlg.get_setup() if team_dlg.exec_() == QDialog.Accepted else None
        return setup if setup is not None and setup.team is not None else None

    def apply_setup(self, setup):
        """Start the local battle that was set up: the player's team and the opponent's level."""
        if self.fx is not None:
            self.fx.arm()              # says first whether the window animates (ui/fx_player.py)
        self.client.start_local_battle(setup.team, setup.ai_level)

    def init_ui(self):
        _ensure_icon_dir()
        self.setObjectName("ClientRoot")
        self.setFixedSize(1130, 720)
        if not self.embedded:
            # In the middle of the screen the pointer is on. A fixed corner, (300, 300),
            # pushed the bottom of the window off a screen 768 pixels high.
            screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            if screen is not None:
                self.move(screen.availableGeometry().center() - self.rect().center())
        self.setWindowTitle('Pokémon Battle Env')
        self.setWindowIcon(QIcon(path+'avatar.png'))
        self.setStyleSheet(_main_window_stylesheet())

        # the menu of the battle: in the drawer at the window's right edge (ui/battle_widgets.py),
        # shown when the pointer is on its tab and pinned by a click on it
        self.connect_button = QPushButton(self)
        self.connect_button.setObjectName("ConnectBtn")
        self.connect_button.setText('Connect')
        self.connect_button.clicked.connect(self.toggle_connection)
        self.connect_button.setVisible(self.online)

        self.surrender_button = QPushButton(self)
        self.surrender_button.setObjectName("SurrenderBtn")
        self.surrender_button.setText('Forfeit')
        self.surrender_button.setFixedHeight(34)
        self.surrender_button.clicked.connect(self.on_surrender_clicked)

        self.rematch_button = QPushButton(self)
        self.rematch_button.setObjectName("RematchBtn")
        self.rematch_button.setText('Rematch')
        self.rematch_button.setFixedHeight(34)
        self.rematch_button.setEnabled(False)
        self.rematch_button.clicked.connect(self.on_rematch_clicked)

        self.replay_button = QPushButton(self)
        self.replay_button.setObjectName("ReplayBtn")
        self.replay_button.setText('Replay')
        self.replay_button.setFixedHeight(34)
        self.replay_button.setEnabled(False)
        self.replay_button.clicked.connect(self.on_replay_clicked)

        self.load_replay_button = QPushButton(self)
        self.load_replay_button.setObjectName('LoadReplayBtn')
        self.load_replay_button.setText('Load')
        self.load_replay_button.setFixedHeight(34)
        self.load_replay_button.setEnabled(True)
        self.load_replay_button.clicked.connect(self.on_load_replay_clicked)

        # pkm_infos
        self.my_pkm_infos = [None for _ in range(6)]
        self.foe_pkm_infos = [None for _ in range(6)]

        # field
        self.bg = QLabel(self)
        self.bg.setObjectName("FieldBackdrop")
        self.bg.setGeometry(0, 0, 600, 370)
        backdrop = random_backdrop()
        if backdrop is not None:
            self.bg.setPixmap(QPixmap(backdrop))
        self.bg.setScaledContents(True)

        self.log = QTextEdit(self)
        self.log.setObjectName("BattleLog")
        self.log.setReadOnly(True)
        self.log.setGeometry(612, 12, 506, 524)
        self.log.setFont(QFont("Cascadia Mono", 10))
        if not self.log.font().exactMatch():
            self.log.setFont(QFont("Consolas", 10))
        self.log.setAcceptRichText(True)
        self._battlelog_round_lines = 0
        if not os.path.isdir(pkm_path):
            self.log.append(
                '[Status] Art assets not found (resource/assets). '
                'Run: git submodule update --init resource/assets'
            )

        # field and side conditions, on screen all the time instead of behind a hover
        self.cond_panel = QtWidgets.QFrame(self)
        self.cond_panel.setObjectName("CondPanel")
        self.cond_panel.setGeometry(612, 544, 506, 78)
        self.cond_field = self._make_cond_row('FIELD', 3)
        self.cond_my = self._make_cond_row('YOU', 27)
        self.cond_foe = self._make_cond_row('FOE', 51)

        self.myPivot = QLabel(self)
        self.myPivot.setGeometry(100, 130, 250, 250)
        self.myPivot.setMovie(QMovie())

        self.myPivotCaption = QLabel(self)
        self.myPivotCaption.setObjectName("FieldPkmCaption")
        self.myPivotCaption.setGeometry(90, 160, 150, 18)
        self.myPivotCaption.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.myPivotCaption.setFont(_accent_font_pointsize(9))
        _apply_field_caption_label(self.myPivotCaption, "")

        # status / stat stages / volatiles of the Pokémon on the field: a pill one row
        # above its name, hidden while there is nothing to show.  Sprites sit at the
        # left of their label and never reach this high (the tallest back sprite
        # starts at y=158, the tallest front one at y=38).
        self.myPivotBadges = QLabel(self)
        self.myPivotBadges.setObjectName("PkmBadges")
        self.myPivotBadges.setGeometry(90, 138, 250, 18)
        self.myPivotBadges.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.myPivotBadges._anchor_x, self.myPivotBadges._max_w, self.myPivotBadges._right_limit = 90, 250, None
        self.myPivotBadges.setText('')
        self.myPivotBadges.setVisible(False)

        self.myPivotMaxHP = QLabel(self)
        self.myPivotMaxHP.setGeometry(90, 180, 150, 16)
        self.myPivotMaxHP.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.myPivotMaxHP.setStyleSheet(
            "background-color: transparent; border: none; border-radius: 5px;")

        self.myPivotHP = QLabel(self)
        self.myPivotHP.setGeometry(90, 180, 150, 15)

        self.myPivotPct = QLabel(self)
        self.myPivotPct.setGeometry(90, 180, 150, 16)
        self.myPivotPct.setFont(QFont(_ui_font_family(), 8, QFont.Black))
        self.myPivotPct.setAlignment(Qt.AlignCenter)
        self.myPivotPct.setStyleSheet(_hp_pct_overlay_style())
        self.myPivotPct.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.foePivot = QLabel(self)
        self.foePivot.setGeometry(370, 10, 250, 250)
        self.foePivot.setMovie(QMovie())

        self.foePivotCaption = QLabel(self)
        self.foePivotCaption.setObjectName("FieldPkmCaption")
        self.foePivotCaption.setGeometry(350, 40, 150, 18)
        self.foePivotCaption.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.foePivotCaption.setFont(_accent_font_pointsize(9))
        _apply_field_caption_label(self.foePivotCaption, "")

        self.foePivotBadges = QLabel(self)
        self.foePivotBadges.setObjectName("PkmBadges")
        self.foePivotBadges.setGeometry(350, 18, 224, 18)
        self.foePivotBadges.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        # starts above the name; if wider than the 168px to the vignette, grows left instead
        self.foePivotBadges._anchor_x, self.foePivotBadges._max_w, self.foePivotBadges._right_limit = 350, 224, 518
        self.foePivotBadges.setText('')
        self.foePivotBadges.setVisible(False)

        self.foePivotMaxHP = QLabel(self)
        self.foePivotMaxHP.setGeometry(350, 60, 150, 16)
        self.foePivotMaxHP.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.foePivotMaxHP.setStyleSheet(
            "background-color: transparent; border: none; border-radius: 5px;")

        self.foePivotHP = QLabel(self)
        self.foePivotHP.setGeometry(350, 60, 150, 15)

        self.foePivotPct = QLabel(self)
        self.foePivotPct.setGeometry(350, 60, 150, 16)
        self.foePivotPct.setFont(QFont(_ui_font_family(), 8, QFont.Black))
        self.foePivotPct.setAlignment(Qt.AlignCenter)
        self.foePivotPct.setStyleSheet(_hp_pct_overlay_style())
        self.foePivotPct.setAttribute(Qt.WA_TransparentForMouseEvents)

        # round info
        self.round_label = QLabel(self)
        self.round_label.setObjectName("RoundBadge")
        self.round_label.setGeometry(72, 12, 200, 48)
        self.round_label.setAlignment(Qt.AlignCenter)

        # what the player is (or the engine is) doing right now, under the round badge
        self.prompt_label = QLabel(self)
        self.prompt_label.setObjectName("TurnPrompt")
        self.prompt_label.setGeometry(72, 62, 270, 26)
        self.prompt_label.setAlignment(Qt.AlignCenter)
        self.prompt_label.setVisible(False)

        self.left_margin = QLabel(self)
        self.left_margin.setObjectName("SideVignette")
        self.left_margin.setGeometry(0, 0, 60, 370)

        self.right_margin = QLabel(self)
        self.right_margin.setObjectName("SideVignette")
        self.right_margin.setGeometry(520, 0, 60, 370)

        self.mypkm_mini = [QLabel(self) for _ in range(6)]
        for i, label in enumerate(self.mypkm_mini):
            label.setObjectName("PkmThumb")
            label.setGeometry(10, 60 + 50 * i, 45, 45)

        self.foepkm_mini = [QLabel(self) for _ in range(6)]
        for i, label in enumerate(self.foepkm_mini):
            label.setObjectName("PkmThumb")
            label.setGeometry(530, 50 * i, 45, 45)

        # move button
        self.moves = [QPushButton(self) for _ in range(4)]
        for move in self.moves:
            move.setStyleSheet(_qss_move_idle())

        _move_x0 = 10
        # The moves fill the lower left of the window under the field (the column of buttons that
        # stood at its left is in the drawer now); under them, on one row, Mega and Z-Move and, at
        # the row's right end, the three icon buttons of the animations (ui/fx_player.py).
        _move_w, _move_h, _move_gap = 289, 98, 10
        self.moves[0].setGeometry(_move_x0, 382, _move_w, _move_h)
        self.moves[1].setGeometry(_move_x0 + _move_w + 12, 382, _move_w, _move_h)
        self.moves[2].setGeometry(_move_x0, 382 + _move_h + _move_gap, _move_w, _move_h)
        self.moves[3].setGeometry(_move_x0 + _move_w + 12, 382 + _move_h + _move_gap, _move_w, _move_h)

        self.mega = QCheckBox('Mega', self)
        self.mega.move(16, 598)

        self.z_move = QCheckBox('Z-Move', self)
        self.z_move.move(126, 598)
        self.z_move.clicked.connect(self.set_zable_move)

        self.label = QLabel('SWITCH', self)
        self.label.setObjectName("SwitchTitle")
        self.label.setFont(_switch_title_font())
        self.label.setGeometry(18, 636, 96, 44)

        self.pkm_switch = [QPushButton(self) for _ in range(6)]
        for i, pkm in enumerate(self.pkm_switch):
            pkm.setGeometry(108 + 168 * i, 632, 156, 62)
            pkm.setIconSize(QSize(38, 38))

        # connect
        self.moves[0].clicked.connect(lambda: self.send_action(self.gen_action_type(), 0))
        self.moves[1].clicked.connect(lambda: self.send_action(self.gen_action_type(), 1))
        self.moves[2].clicked.connect(lambda: self.send_action(self.gen_action_type(), 2))
        self.moves[3].clicked.connect(lambda: self.send_action(self.gen_action_type(), 3))

        self.pkm_switch[0].clicked.connect(lambda: self.send_action(ActionType.Switch, 0))
        self.pkm_switch[1].clicked.connect(lambda: self.send_action(ActionType.Switch, 1))
        self.pkm_switch[2].clicked.connect(lambda: self.send_action(ActionType.Switch, 2))
        self.pkm_switch[3].clicked.connect(lambda: self.send_action(ActionType.Switch, 3))
        self.pkm_switch[4].clicked.connect(lambda: self.send_action(ActionType.Switch, 4))
        self.pkm_switch[5].clicked.connect(lambda: self.send_action(ActionType.Switch, 5))

        self.add_signal.connect(lambda x: self.add_log(x))
        self.chg_pivot_signal.connect(lambda x, y: self.change_movie(x, y))

        self._hp_anim_my = None
        self._hp_anim_foe = None
        self._prev_my_field_key = None
        self._prev_my_field_alive = False
        self._prev_foe_field_key = None
        self._prev_foe_field_alive = False
        self._my_ko_cleared = True
        self._foe_ko_cleared = True
        self._last_my_hp_field_key = None
        self._last_foe_hp_field_key = None
        self._my_hp_display_perc = 1.0
        self._foe_hp_display_perc = 1.0

        self.disable_buttons()
        self._fx_laid = None           # where the labels of the field stand: as fx.on says, not laid out yet
        if self.replay_only:
            self.setWindowTitle('Pokémon Battle Env — Replay')
            self.surrender_button.setEnabled(False)
            self.rematch_button.setEnabled(False)
            self.replay_button.setEnabled(False)
            self.load_replay_button.setEnabled(True)
            self.log.append('[Status] Replay mode: use Load to open a .pkl file.')
        self.fx = Player(self, assets_root)     # the icon buttons under the moves; on unless the settings switched it off
        self.fx.bind()
        self.drawer = Drawer(self)              # the menu of the battle at the right edge (ui/battle_widgets.py)
        for button in (self.connect_button, self.surrender_button, self.rematch_button, self.replay_button,
                       self.load_replay_button):
            self.drawer.add_button(button)
        self.drawer.docked.connect(self._set_docked)
        if not self.embedded:
            self.show()

    def _fx_layout(self):
        """Where the two Pokémon of the field, their names, badges and HP bars stand.  While the battle is animated
        (ui/fx_player.py) each sprite stands as big as its zone lets (up to 1.8 times its pixels), in a zone on
        the other side of the field from its own name and HP bar -- as on the page (web/client.css,
        [data-fx="on"]).  Laid out
        when it changes; the badges start from their anchors as often as they are set."""
        on = bool(self.fx is not None and self.fx.on)
        if self._fx_laid == on:
            return
        self._fx_laid = on
        mode = 'on' if on else 'off'
        for side in ('my', 'foe'):
            pivot = self.myPivot if side == 'my' else self.foePivot
            pivot.setGeometry(*fx_plan.ZONES[mode][side])
            for group in ('Badges', 'Caption'):
                getattr(self, side + 'Pivot' + group).move(*fx_plan.PLATES[mode][side][group.lower()])
            for group in ('MaxHP', 'HP', 'Pct'):
                getattr(self, side + 'Pivot' + group).move(*fx_plan.PLATES[mode][side]['hp'])
            badges = getattr(self, side + 'PivotBadges')
            badges._anchor_x, badges._max_w, badges._right_limit = fx_plan.ANCHORS[mode][side]
        if self.fx is not None and self.fx.stage is not None:
            self.fx.stage.layout(fx_plan.ZONES[mode])
        for side in ('my', 'foe'):          # the bars are so many pixels of a track that has moved
            if getattr(self, '_prev_%s_field_key' % side) is not None and getattr(self, '_hp_anim_%s' % side) is None:
                self._stop_hp_anim(side, (getattr(self, side + 'PivotMaxHP'), getattr(self, side + 'PivotHP'), side))

    LOG_COLUMN = (612, 506)             # where the log and the condition panel stand: (x, width)

    def _set_docked(self, docked):
        """The drawer of the battle menu is pinned (``docked``): it takes the right ``Drawer.ROOM``
        pixels of the window, and the log and the condition panel above and below each other are
        that much narrower.  Unpinned, the drawer only lies over them while it is shown."""
        x, width = self.LOG_COLUMN
        width -= Drawer.ROOM if docked else 0
        self.log.setGeometry(x, 12, width, 524)
        self.cond_panel.setGeometry(x, 544, width, 78)
        for row, y in zip((self.cond_field, self.cond_my, self.cond_foe), (3, 27, 51)):
            row.setGeometry(62, y, width - 62 - 12, 22)
        if self._last_state is not None:
            self._update_conditions(self._last_state)

    def _make_cond_row(self, caption, y):
        """One row of the condition panel: a caption and a value label inside the panel."""
        cap = QLabel(self.cond_panel)
        cap.setObjectName("CondCaption")
        cap.setGeometry(12, y, 46, 22)
        cap.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        cap.setText(caption)
        val = QLabel(self.cond_panel)
        val.setObjectName("CondValue")
        val.setGeometry(62, y, 432, 22)
        val.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        val.setText(_COND_EMPTY_HTML)
        return val

    def _update_conditions(self, state):
        """Condition panel: field-wide effects, then each side's own."""
        env = (state or {}).get('env') or {}
        pkms = ((state or {}).get('my_team') or {}).get('pkms') or []
        my_pid = pkms[0].get('belong') if pkms else 0
        sides = env.get('sidecond') or []
        slots = env.get('slotcond') or []
        if not (type(my_pid) is int and 0 <= my_pid < len(sides)):
            my_pid = 0
        foe_pid = 1 - my_pid
        _set_tokens_label(self.cond_field, _field_tokens(env), _COND_EMPTY_HTML)
        _set_tokens_label(
            self.cond_my,
            _side_tokens(sides[my_pid] if my_pid < len(sides) else {},
                         slots[my_pid] if my_pid < len(slots) else None),
            _COND_EMPTY_HTML)
        _set_tokens_label(
            self.cond_foe,
            _side_tokens(sides[foe_pid] if foe_pid < len(sides) else {},
                         slots[foe_pid] if foe_pid < len(slots) else None),
            _COND_EMPTY_HTML)

    def _prompt_phase(self):
        """Which turn-prompt wording fits the UI right now."""
        if self._replay_active:
            return 'replay'
        if self._replay_done:
            return 'replay_done'
        if self._battle_over:
            loser, mine = self._last_loser, self.client.my_player_name()
            if loser is None or not mine:
                return 'over'
            return 'lost' if loser == mine else 'won'
        if self._battle_aborted:
            return 'ended'
        if self.action_required == Signal.Move:
            return 'move'
        if self.action_required in (Signal.Switch, Signal.Switch_in_turn):
            return 'switch'
        if self._battle_started:
            return 'waiting'
        return 'matchmaking' if self.online else 'idle'

    def _refresh_prompt(self):
        kind, text = _turn_prompt(self._prompt_phase(), self.online, self._last_round)
        self.prompt_label.setText(text)
        self.prompt_label.setVisible(bool(text))
        # Fonts differ between machines (the Windows one is narrow, a fallback may
        # not be): step the size down until the wording fits, rather than clipping it.
        pt = 10
        while True:
            self.prompt_label.setStyleSheet(_qss_turn_prompt(kind, pt))
            self.prompt_label.ensurePolished()
            need = QFontMetrics(self.prompt_label.font()).boundingRect(text).width() + 22
            if need <= self.prompt_label.width() or pt <= 7:
                break
            pt -= 0.5

    def _hp_zone_rgb(self, hp_perc):
        if hp_perc >= 0.5:
            return 0, 255, 50
        if hp_perc >= 0.25:
            return 255, 255, 0
        return 255, 0, 0

    def _hp_apply_bar(self, side, max_HP_bar, HP_bar, hp_perc, r, g, b, update_pct_label=True):
        w = max(0.0, min(1.0, hp_perc)) * 150
        HP_bar.setStyleSheet(
            f"background-color:rgba({r},{g},{b},220); border-radius: 4px;"
            "border: 1px solid rgba(0,0,0,0.12);"
        )
        HP_bar.setGeometry(HP_bar.x(), HP_bar.y(), int(round(w)), 15)
        if not update_pct_label:
            return
        pct = self.myPivotPct if side == "my" else self.foePivotPct
        if hp_perc > 0:
            pct.setText(str(round(hp_perc * 100, 2)) + "%")
            pct.setStyleSheet(_hp_pct_overlay_style())
            pct.raise_()
        else:
            pct.setText("")

    def _stop_hp_anim(self, side, flush_label_pair=None):
        """Stops running HP animation. If flush_label_pair (max_bar, hp_bar) is given,
        syncs display perc from the animation's current frame and updates the % label —
        so each interrupted tween still gets a label 'finish' before the next one."""
        disp_attr = '_my_hp_display_perc' if side == 'my' else '_foe_hp_display_perc'
        anim_attr = '_hp_anim_my' if side == 'my' else '_hp_anim_foe'
        anim = getattr(self, anim_attr)
        if anim is not None:
            cv = anim.currentValue()
            if cv is not None:
                try:
                    setattr(self, disp_attr, max(0.0, min(1.0, float(cv))))
                except (TypeError, ValueError):
                    pass
            anim.stop()
            anim.deleteLater()
            setattr(self, anim_attr, None)
        if flush_label_pair is not None:
            max_hp_bar, hp_bar, side = flush_label_pair
            p = max(0.0, min(1.0, float(getattr(self, disp_attr))))
            r, g, b = self._hp_zone_rgb(p)
            self._hp_apply_bar(side, max_hp_bar, hp_bar, p, r, g, b, update_pct_label=True)

    def _finish_my_ko_hp_anim(self):
        self._stop_hp_anim('my')
        self._my_hp_display_perc = 0.0
        self.chg_pivot_signal.emit(True, 'none')
        self.myPivotMaxHP.setText('')
        self.myPivotPct.setText('')
        _apply_field_caption_label(self.myPivotCaption, "")
        _set_pivot_badges(self.myPivotBadges, None)
        self.myPivot.setToolTip('')
        self.myPivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotPct.setStyleSheet("background-color: transparent; border: none;")
        self._my_ko_cleared = True

    def _finish_foe_ko_hp_anim(self):
        self._stop_hp_anim('foe')
        self._foe_hp_display_perc = 0.0
        self.chg_pivot_signal.emit(False, 'none')
        self.foePivot.setToolTip('')
        self.foePivotMaxHP.setText('')
        self.foePivotPct.setText('')
        _apply_field_caption_label(self.foePivotCaption, "")
        _set_pivot_badges(self.foePivotBadges, None)
        self.foePivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotPct.setStyleSheet("background-color: transparent; border: none;")
        self._foe_ko_cleared = True

    def _update_pivot_hp_bar(self, side, max_HP_bar, HP_bar, target_perc, identity_changed,
                              zero_finish_callback=None):
        disp_attr = '_my_hp_display_perc' if side == 'my' else '_foe_hp_display_perc'
        target_perc = max(0.0, min(1.0, float(target_perc)))

        if identity_changed:
            self._stop_hp_anim(side)
            setattr(self, disp_attr, target_perc)
            r, g, b = self._hp_zone_rgb(target_perc)
            self._hp_apply_bar(side, max_HP_bar, HP_bar, target_perc, r, g, b, update_pct_label=True)
            return

        self._stop_hp_anim(side, (max_HP_bar, HP_bar, side))
        start_perc = getattr(self, disp_attr)
        if abs(start_perc - target_perc) < 1e-6:
            if zero_finish_callback is not None and target_perc <= 1e-9:
                zero_finish_callback()
            return

        r0, g0, b0 = self._hp_zone_rgb(start_perc)
        r1, g1, b1 = self._hp_zone_rgb(target_perc)
        span = target_perc - start_perc
        if abs(span) < 1e-9:
            setattr(self, disp_attr, target_perc)
            self._hp_apply_bar(side, max_HP_bar, HP_bar, target_perc, r1, g1, b1, update_pct_label=True)
            if zero_finish_callback is not None and target_perc <= 1e-9:
                zero_finish_callback()
            return

        anim_attr = '_hp_anim_my' if side == 'my' else '_hp_anim_foe'
        anim = QVariantAnimation(self)
        anim.setDuration(350)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(start_perc)
        anim.setEndValue(target_perc)

        def on_value(v):
            p = float(v)
            t = (p - start_perc) / span
            t = max(0.0, min(1.0, t))
            r = int(round(r0 + (r1 - r0) * t))
            g = int(round(g0 + (g1 - g0) * t))
            b = int(round(b0 + (b1 - b0) * t))
            self._hp_apply_bar(side, max_HP_bar, HP_bar, p, r, g, b, update_pct_label=False)
            setattr(self, disp_attr, p)

        def on_finished():
            setattr(self, anim_attr, None)
            setattr(self, disp_attr, target_perc)
            r, g, b = self._hp_zone_rgb(target_perc)
            self._hp_apply_bar(side, max_HP_bar, HP_bar, target_perc, r, g, b, update_pct_label=True)
            if zero_finish_callback is not None and target_perc <= 1e-9:
                zero_finish_callback()
            anim.deleteLater()

        anim.valueChanged.connect(on_value)
        anim.finished.connect(on_finished)
        anim.start()
        setattr(self, anim_attr, anim)

    def set_zable_move(self):
        if self.replay_only:
            return
        if self.z_move.isChecked():
            for i, move in enumerate(self.moves):
                move.setEnabled(self.z_mask[i] & self.move_mask[i])
        else:
            for i, move in enumerate(self.moves):
                move.setEnabled(self.move_mask[i])

    def update(self, state, action_required=None):
        if action_required:
            self.action_required = action_required
        else:
            action_required = self.action_required

        ro = self.replay_only

        self._last_state = state
        Round = state['round']
        self._last_round = Round
        self.round_label.setText('Round ' + str(Round))

        # the same field-wide list the condition panel shows, for hovering the badge
        self.round_label.setToolTip(_tokens_tip(_field_tokens(state['env'])))
        self._update_conditions(state)

        my_team = state['my_team']
        my_pkms = my_team['pkms']

        foe_team = state['foe_team']
        foe_pkms = foe_team['pkms']

        masks = my_team['masks']
        switch_mask = masks['switch']
        move_mask = masks['move']
        mega_mask = masks['mega']
        z_mask = masks['z']

        def move_to_tip(move):
            s = ''
            s += 'Type: ' + move['type'] + '\n'
            s += 'Category: ' + move['category'] + '\n'
            if move['category'] != 'Status':
                s += 'BasePower: ' + str(move['basePower']) + '\n'
            s += 'Accuracy: ' + str(move['accuracy']) + '\n'
            if 'desc' in move:
                s += 'Desc: ' + move['desc']
            return s

        # show pivots
        pivot = my_pkms[my_team['pivot']]
        my_idx = my_team['pivot']
        my_field_key = (my_idx, pivot['name']) if my_idx != -1 else None
        my_alive_ok = bool(my_field_key and pivot['alive'])
        if my_field_key != self._prev_my_field_key:
            self._my_ko_cleared = False
        my_faint_edge = (
            my_field_key
            and not my_alive_ok
            and self._prev_my_field_alive
            and self._prev_my_field_key == my_field_key
        )
        anim_my_running = self._hp_anim_my is not None
        show_my_pivot = bool(
            my_field_key
            and (
                my_alive_ok
                or (not self._my_ko_cleared and (my_faint_edge or anim_my_running))
            )
        )
        my_hp_identity_changed = my_field_key != self._last_my_hp_field_key

        if show_my_pivot:
            if my_alive_ok:
                self.z_mask = z_mask
                self.move_mask = move_mask
            else:
                self.z_mask = [False for _ in range(4)]
                self.move_mask = [False for _ in range(4)]

            if pivot['vstatus']['substitute']:
                self.chg_pivot_signal.emit(True, 'substitute')
            else:
                self.chg_pivot_signal.emit(True, pivot['name'])

            self.myPivot.setToolTip(self.pkm_to_tip(pivot))
            _apply_field_caption_label(self.myPivotCaption, pivot)
            self.myPivotMaxHP.setStyleSheet(_hp_track_style_active())
            # a fainting Pokémon keeps its sprite until the HP bar runs out, but has nothing left to show
            _set_pivot_badges(self.myPivotBadges, pivot if my_alive_ok else None)

            if my_alive_ok:
                self._update_pivot_hp_bar(
                    'my', self.myPivotMaxHP, self.myPivotHP, pivot['hp_perc'], my_hp_identity_changed
                )
            elif my_faint_edge:
                if self._my_hp_display_perc <= 1e-6:
                    self._finish_my_ko_hp_anim()
                else:
                    self._update_pivot_hp_bar(
                        'my', self.myPivotMaxHP, self.myPivotHP, 0.0, False,
                        zero_finish_callback=self._finish_my_ko_hp_anim,
                    )
        else:
            self._stop_hp_anim('my')
            self.z_mask = [False for _ in range(4)]
            self.chg_pivot_signal.emit(True, 'none')
            self.myPivotMaxHP.setText('')
            self.myPivotPct.setText('')
            _apply_field_caption_label(self.myPivotCaption, "")
            _set_pivot_badges(self.myPivotBadges, None)
            self.myPivot.setToolTip('')
            self.myPivotHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.myPivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.myPivotPct.setStyleSheet("background-color: transparent; border: none;")

        self._last_my_hp_field_key = my_field_key
        self._prev_my_field_key = my_field_key
        self._prev_my_field_alive = my_alive_ok

        foe_pivot = foe_pkms[foe_team['pivot']]
        foe_idx = foe_team['pivot']
        foe_field_key = (foe_idx, foe_pivot['name']) if foe_idx != -1 else None
        foe_alive_ok = bool(foe_field_key and foe_pivot['alive'])
        if foe_field_key != self._prev_foe_field_key:
            self._foe_ko_cleared = False
        foe_faint_edge = (
            foe_field_key
            and not foe_alive_ok
            and self._prev_foe_field_alive
            and self._prev_foe_field_key == foe_field_key
        )
        anim_foe_running = self._hp_anim_foe is not None
        show_foe_pivot = bool(
            foe_field_key
            and (
                foe_alive_ok
                or (not self._foe_ko_cleared and (foe_faint_edge or anim_foe_running))
            )
        )
        foe_hp_identity_changed = foe_field_key != self._last_foe_hp_field_key

        if show_foe_pivot:
            if foe_pivot['vstatus']['substitute']:
                self.chg_pivot_signal.emit(False, 'substitute')
            else:
                self.chg_pivot_signal.emit(False, foe_pivot['name'])
            self.foePivot.setToolTip(self.pkm_to_tip(foe_pivot))
            _apply_field_caption_label(self.foePivotCaption, foe_pivot)
            self.foePivotMaxHP.setStyleSheet(_hp_track_style_active())
            _set_pivot_badges(self.foePivotBadges, foe_pivot if foe_alive_ok else None, foe=True)

            if foe_alive_ok:
                self._update_pivot_hp_bar(
                    'foe', self.foePivotMaxHP, self.foePivotHP, foe_pivot['hp_perc'], foe_hp_identity_changed
                )
            elif foe_faint_edge:
                if self._foe_hp_display_perc <= 1e-6:
                    self._finish_foe_ko_hp_anim()
                else:
                    self._update_pivot_hp_bar(
                        'foe', self.foePivotMaxHP, self.foePivotHP, 0.0, False,
                        zero_finish_callback=self._finish_foe_ko_hp_anim,
                    )
        else:
            self._stop_hp_anim('foe')
            self.chg_pivot_signal.emit(False, 'none')
            self.foePivot.setToolTip('')
            self.foePivotMaxHP.setText('')
            self.foePivotPct.setText('')
            _apply_field_caption_label(self.foePivotCaption, "")
            _set_pivot_badges(self.foePivotBadges, None)
            self.foePivotHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.foePivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.foePivotPct.setStyleSheet("background-color: transparent; border: none;")

        self._last_foe_hp_field_key = foe_field_key
        self._prev_foe_field_key = foe_field_key
        self._prev_foe_field_alive = foe_alive_ok

        game_over = state.get('loser') is not None

        if not ro and not self._replay_active:
            self._battle_started = True
            self._battle_over = game_over
            self._last_loser = state.get('loser')
            self._replay_done = False
            # End without a loser: the battle was stopped, not finished.  Nothing will
            # ask for an action again, so the inputs must not come back on that message.
            self._battle_aborted = not game_over and action_required == Signal.End

        # inputs stay locked once the battle is over, or was stopped before a result
        ended = game_over or (self._battle_aborted and not ro and not self._replay_active)

        my_pivot_alive = my_alive_ok
        foe_pivot_alive = foe_alive_ok

        # show my moves
        for i, move in enumerate(pivot['moves']):
            self.setBold(self.moves[i], False)
            if ro:
                name = move.get('name') or ''
                if not name or name == 'unrevealed':
                    self.moves[i].setText('')
                    self.moves[i].setToolTip('')
                    self.moves[i].setEnabled(False)
                    self.moves[i].setStyleSheet(_qss_move_idle())
                    continue
                try:
                    move_info = Moves[move_to_key(name)]
                except KeyError:
                    self.moves[i].setText(
                        name + '\n' + str(move.get('pp', '')) + '/' + str(move.get('maxpp', ''))
                    )
                    self.moves[i].setToolTip('')
                    self.moves[i].setStyleSheet(_qss_move_idle())
                    self.moves[i].setEnabled(False)
                    continue
                attr_key = move_info['type'].lower()
                self.moves[i].setText(name + '\n' + str(move['pp']) + '/' + str(move['maxpp']))
                self.moves[i].setToolTip(move_to_tip(move_info))
                self.moves[i].setStyleSheet(_qss_move_typed(Color[attr_key]))
                self.moves[i].setEnabled(False)
                continue
            if ended or action_required in [Signal.Switch, Signal.Switch_in_turn] or not foe_pivot_alive:
                self.moves[i].setText('')
                self.moves[i].setEnabled(False)
                self.moves[i].setStyleSheet(_qss_move_idle())
                self._move_colors[i] = None
            else:
                move_info = Moves[move_to_key(move['name'])]
                attr_key = move_info['type'].lower()
                self.moves[i].setText(move['name'] + '\n' + str(move['pp']) + '/' + str(move['maxpp']))
                self.moves[i].setToolTip(move_to_tip(move_info))
                self.moves[i].setStyleSheet(_qss_move_typed(Color[attr_key]))
                self._move_colors[i] = Color[attr_key]
                if action_required is not None:
                    self.moves[i].setEnabled(move_mask[i])

        for j in range(len(pivot['moves']), len(self.moves)):
            self.setBold(self.moves[j], False)
            self.moves[j].setText('')
            self.moves[j].setToolTip('')
            self.moves[j].setEnabled(False)
            self.moves[j].setStyleSheet(_qss_move_idle())
            self._move_colors[j] = None

        self.z_move.setChecked(False)
        self.z_move.setEnabled(not ro and not ended and any(z_mask) and my_pivot_alive)

        self.mega.setChecked(False)
        self.mega.setEnabled(not ro and not ended and mega_mask and my_pivot_alive)

        for pkm_switch, pkm in zip(self.pkm_switch, my_pkms):
            pkm_switch.setEnabled(
                not ro and not ended and (action_required is not None and (
                        switch_mask or action_required in [Signal.Switch, Signal.Switch_in_turn]) and pkm['alive']))
            pkm_switch.setToolTip(self.pkm_to_tip(pkm))
            hp_perc = pkm['hp'] / pkm['maxhp'] if 'hp' in pkm else pkm['hp_perc']

            if hp_perc > 0.5:
                hp_color = '83,121,28'  # green
            elif hp_perc > 0.25:
                hp_color = '164,161,31'  # yellow
            elif hp_perc > 0:
                hp_color = '255,0,0'
            else:
                hp_color = '145,153,161'
            pkm_switch.setStyleSheet(_qss_switch_slot(hp_color))
            pkm_switch.setIcon(QIcon(icon_path + pkm_to_key(pkm['name']) + '.png'))

        if my_pivot_alive and not ended:
            self.pkm_switch[my_team['pivot']].setEnabled(False)

        if ended:
            if not self._replay_active:
                self.lock_ui_game_over()
        else:
            if not self._replay_active:
                self.rematch_button.setEnabled(False)
                self.replay_button.setEnabled(False)
                self.load_replay_button.setEnabled(self._load_replay_allowed())
                # Forfeit must stay available for the whole battle (incl. online rematch
                # where we never call flush_ui); lock_ui_game_over() disables it at end.
                if not ro:
                    self.surrender_button.setEnabled(True)

        # show my mini teams
        for i, pkm in enumerate(my_pkms):
            name = pkm['name']
            self.setBold(self.pkm_switch[i], False)
            _set_switch_slot_text(self.pkm_switch[i], name, str(pkm['hp']) + '/' + str(pkm['maxhp']))
            pixmap = QPixmap(pkm_path + name.replace(' ', '-').lower() + '.gif')
            if not pkm['alive']:
                pixmap = self.get_faint_pkm_mini(pixmap)
            self.mypkm_mini[i].setPixmap(pixmap)
            self.mypkm_mini[i].setScaledContents(True)
            self.mypkm_mini[i].setToolTip(self.pkm_to_tip(pkm))

        # show foe mini team
        for i, pkm in enumerate(foe_pkms):
            name = pkm['name']
            pixmap = QPixmap(pkm_path + name.replace(' ', '-').lower() + '.gif')
            if not pkm['alive']:
                pixmap = self.get_faint_pkm_mini(pixmap)
            self.foepkm_mini[i].setPixmap(pixmap)
            self.foepkm_mini[i].setScaledContents(True)
            self.foepkm_mini[i].setToolTip(self.pkm_to_tip(pkm))

        if self._replay_active:
            self._apply_replay_playback_lock()
        self._fx_layout()
        self._refresh_prompt()

    # generate pkm info to display as tip
    def pkm_to_tip(self, pkm):
        tip = ""
        tip += pkm['name'] + '\n'
        stat_lv = pkm['stat_lv']

        def lv_to_str(lv):
            if lv > 0:
                return '(+' + str(lv) + ')'
            elif lv < 0:
                return '(' + str(lv) + ')'
            else:
                return ""

        def gen_lv_str(key):
            if stat_lv[key]:
                return upper_stat[key] + ': ' + lv_to_str(stat_lv[key]) + '\n'
            else:
                return ""

        def gen_stat_str(key):
            if key in ['accuracy', 'evasion', 'ct']:
                return gen_lv_str(key)
            else:
                return upper_stat[key] + ': ' + str(pkm[key]) + lv_to_str(stat_lv[key]) + '\n'

        def gen_type_str():
            s = "Type:"
            for type in pkm['type']:
                if type:
                    s += ' ' + type + ','
                else:
                    s += ' ' + 'None' + ','
            return s[:-1] + "\n"

        def gen_move_str():
            s = ""
            for move in pkm['moves']:
                name = move['name']
                if name == 'unrevealed':
                    continue
                s += '- ' + name + ' ' + str(move['pp']) + '/' + str(move['maxpp']) + '\n'

            return s

        def gen_ability_str():
            if pkm['ability'] == 'unrevealed':
                return ""
            elif pkm['ability']:
                return 'Ability: ' + pkm['ability'] + '\n'
            else:
                return 'Ability: None\n'

        def gen_item_str():
            if pkm['item'] == 'unrevealed':
                return ""
            elif pkm['item']:
                return 'Item: ' + pkm['item'] + '\n'
            else:
                return 'Item: None\n'

        # my_pkm
        if 'hp' in pkm:
            if not pkm['alive']:
                tip += '(faint)\n'
            tip += gen_type_str()
            tip += gen_ability_str()
            tip += gen_item_str()
            tip += 'HP: ' + str(pkm['hp']) + '/' + str(pkm['maxhp']) + '\n'

            for key in pkm['stat_lv']:
                tip += gen_stat_str(key)
            tip += gen_move_str()
            if pkm['status']:
                tip += 'Status: ' + pkm['status'] + '\n'

            vstatus = [key for key, turn in pkm['vstatus'].items() if turn]
            if vstatus:
                tip += 'VStatus: ' + ', '.join(vstatus) + '\n'


        else:
            if not pkm['alive']:
                tip += '(faint)\n'
            tip += gen_type_str()
            tip += gen_ability_str()
            tip += gen_item_str()
            tip += 'HP: ' + str(round(pkm['hp_perc'] * 100, 2)) + '%\n'
            for key in stat_lv:
                tip += gen_lv_str(key)
            tip += gen_move_str()
            if pkm['status']:
                tip += 'Status: ' + pkm['status'] + '\n'
            vstatus = [key for key, turn in pkm['vstatus'].items() if turn]
            if vstatus:
                tip += 'VStatus: ' + ', '.join(vstatus) + '\n'

        return tip[:-1]

    # return the pixmap of faint pkm 
    def get_faint_pkm_mini(self, pixmap, opacity=75):
        pMap = pixmap
        temp = QPixmap(pMap.size())
        temp.fill(Qt.transparent)
        p = QPainter(temp)
        p.setCompositionMode(QPainter.CompositionMode_Source);
        p.drawPixmap(0, 0, pMap)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        p.fillRect(temp.rect(), QColor(0, 0, 0, opacity))  # 根据QColor中第四个参数设置透明度，0～255
        p.end()
        pMap = temp  # 获得有透明度的图片
        return pMap

    # called by Log class, send log to gui display
    def send_log(self, msg):
        self.add_signal.emit(msg)

    def _append_battle_log_line(self, log):
        m = _BATTLE_LOG_ROUND_LINE.match(log)
        if not m:
            self.log.append(log)
            return
        n = int(m.group(2).split()[1])
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.End)
        plain_fmt = QTextCharFormat()
        divider_fmt = QTextCharFormat()
        divider_fmt.setForeground(QColor(80, 84, 102))
        bold_fmt = QTextCharFormat()
        bold_fmt.setFontWeight(QFont.Bold)
        if log.startswith('\n'):
            cursor.insertText('\n', plain_fmt)
        cursor.insertText('\n', plain_fmt)
        cursor.insertText('\u2500' * 56 + '\n', divider_fmt)
        cursor.insertText(f'Round {n}', bold_fmt)
        self.log.setTextCursor(cursor)

    # add log to gui textbox
    def add_log(self, msg):
        # differs msg and log
        if type(msg) is dict:
            with open('log.txt','a') as f:
                f.write(msg['log']+'\n')
            state, log, action_required = msg['state'],msg['log'], msg['action_required']
            # the beat, with a replay saved while the battle was animated, lets the window play it again so
            snapshot = {'state': state, 'action_required': action_required, 'log': log}
            if msg.get('beat'):
                snapshot['beat'] = msg['beat']
            self._replay_snapshots.append(copy.deepcopy(snapshot))
            if self.fx is not None and self.fx.takes(msg):      # played as one thing (ui/fx_player.py): it shows the lines
                return
            self._append_battle_log_line(log)

            self.log.moveCursor(QTextCursor.End)
            self.update(state,action_required)
            if (
                not self.replay_only
                and state.get('loser') is not None
                and not self._replay_auto_saved
                and self._replay_snapshots
            ):
                self._save_replay_autosave()
                self._replay_auto_saved = True
        else:
            self.log.append(f'Server: {msg}')
            self.log.moveCursor(QTextCursor.End)

    # generate action_type by mega and z check_box
    def gen_action_type(self):
        if self.mega.isChecked():
            return ActionType.Mega
        elif self.z_move.isChecked():
            return ActionType.Z_Move
        else:
            return ActionType.Common

    # send action to Client
    def send_action(self, action_type, item):
        if self.replay_only:
            return
        if action_type==ActionType.Switch:
            self.setBold(self.pkm_switch[item],True)
        elif action_type in (ActionType.Common, ActionType.Z_Move, ActionType.Mega):
            # The typed move buttons are bold to begin with, so bold cannot show which
            # one was taken: frame it in its type's colour instead.  Mega is a move too.
            rgb = self._move_colors[item] if 0 <= item < len(self._move_colors) else None
            if rgb:
                self.moves[item].setStyleSheet(_qss_move_chosen(rgb))
            else:
                self.setBold(self.moves[item], True)
        self.disable_buttons()
        self.action_required = None
        self._refresh_prompt()
        print('action',action_type,item)
        self.client.send_action(action_type, item)


def run():
    app = QApplication(sys.argv)


if __name__ == '__main__':
    run()
