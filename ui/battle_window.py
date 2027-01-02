import sys
import os
import re
import secrets
import copy
import zipfile
from datetime import datetime

from PyQt5 import QtWidgets
from PyQt5.QtNetwork import QTcpSocket

from ui.dialogs import setup_theme, team_art
from ui.dialogs.login_diag import LoginDialog
from ui.dialogs.team_selection import TeamSelectionDialog
from session import replay
from ui import fx_plan
from ui.battle_widgets import (
    BUTTON, BattleMenu, FIELD, HP_INSET, HP_ROOM, LEFT, LOG, LOG_HEAD, MOVE, MOVES, MOVES_TITLE, SLOT, SLOTS, STATES,
    TEAM_TITLE, TITLE_H, TOOLBAR, Frame, MoveCard, TeamCard, WINDOW, set_icon)
from ui.fx_player import Player
from ui.format import LABELS, _C_PLAIN, _COND_EMPTY_HTML, _esc, _NNBSP, _tokens_html, _tokens_tip, hp_rgb
from ui.presenter import Presenter
from ui.styles import (
    _ui_font_family,
    _accent_font_pointsize,
    _QSS_HP_HIDDEN,
    _hp_track_style_active,
    _hp_pct_overlay_style,
    _field_caption_style_active,
    _field_caption_style_hidden,
    _main_window_stylesheet,
    _qss_turn_prompt,
    C_ACCENT,
    section_title)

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


valid_replay_snapshots = replay.valid_replay_snapshots    # what a replay is: session/replay.py (the page's server's rule too)


def ask_replay_file(parent=None):
    """Ask for a file of a replay and read it: ``(the file's name, its snapshots)``, or ``(None, None)`` where none
    was chosen or the file could not be read or is no replay -- then a message box under 'Open replay' says why
    (``session/replay.py`` says the reason: a file of the old format, one that is cut, one that is no replay).
    This is the way to a file: the lobby's row of the replay asks so (ui/lobby.py open_replay), and the window of
    the replay opened from the terminal (app.desktop.run_client_replay); the window's menu had a Load for that, and
    has none since 2026-12-07.  A file of the old format (.pkl, a pickle) is not opened by the program since stage 4,
    batch 4i: chosen under All files, the message says to convert it (tools/convert_replay.py)."""
    path, _ = QFileDialog.getOpenFileName(parent, 'Open battle replay', _replays_dir(),
                                          'Pokemon battle replay (*.pbr *.pbr.gz);;All files (*)')
    if not path:
        return None, None
    try:
        _, data = replay.read(path)
    except replay.ReplayError as e:
        QMessageBox.critical(parent, 'Open replay', 'Could not read file:\n%s' % (e,))
        return None, None
    return os.path.basename(path), data
#path = os.path.dirname(os.path.abspath(__file__)) + '/../resource/'
# Art assets (sprites, icons zip, backdrop) live in a pinned submodule at
# resource/assets; only the program icon avatar.png stays in this repository.
# The extracted icon cache lives at resource/icon (outside the submodule).
assets_root = path + 'assets/'
pkm_path = assets_root + 'pkm/'
icon_path = path + 'icon/'

# The battle backdrops of a new window come out of resource/assets/bg/ at random;
# secrets keeps the pick off the engine's random sequence.
_BACKDROP_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.gif')


_not_gif = set()              # sprite files that hold no GIF (an old checkout kept 404 pages), known


def _is_gif(file_name):
    """Whether ``file_name`` holds a GIF: the assets once kept 404 pages where Showdown had no
    art (pending issues 18 and 98), and a file that is no GIF counts as missing -- the species'
    sprite is shown instead of a blank."""
    if file_name in _not_gif:
        return False
    try:
        with open(file_name, 'rb') as f:
            head = f.read(6)
    except OSError:
        return False
    if head not in (b'GIF87a', b'GIF89a'):
        _not_gif.add(file_name)
        return False
    return True


def _mini_sprite(name, picture):
    """The sprite file a thumbnail row shows: the form's own, else its species' -- one hyphen
    segment less at a time down to the species (pending issue 142; Necrozma-Dawn-Wings:
    Necrozma-Dawn, then Necrozma).  The foe's entries carry no name (the view model has none):
    their picture already is the file's name, and it round-trips the same rule."""
    base = (name if name is not None else picture[:-4]).replace(' ', '-').lower()
    while not _is_gif(pkm_path + base + '.gif') and '-' in base:
        base = base.rsplit('-', 1)[0]
    return pkm_path + base + '.gif'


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
    QFont, QPixmap, QPainter, QColor, QTextCursor, QMovie, QIcon, QTextCharFormat,
    QFontMetrics, QTextDocument, QImage,
)
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QTextEdit,
    QLabel,
    QPushButton,
    QMessageBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QToolButton,
)
from PyQt5.QtCore import pyqtSignal, Qt, QVariantAnimation, QEasingCurve, QSize, QTimer, QEvent


# Lines from log.translate(event=='round') look like "\nRound 3" → split yields "Round 3"
_BATTLE_LOG_ROUND_LINE = re.compile(r"^(\s*)(Round \d+)(\s*)$", re.IGNORECASE)

_CAPTION_REST_X, _CAPTION_REST_W = 11, 132     # the part at the right: 4 px (the page's .cap-rest) after the name's room


def _make_field_caption(parent=None):
    """The name tag of a Pokémon on the field, 150 x 18: the Pokémon's name at the tag's left edge and, in a
    label of the tag's own, what follows it -- the gender sign and the level -- at the tag's right edge, as the
    page's tag is in two parts (web/client.css .field-caption: .cap-name, .cap-rest)."""
    label = QLabel(parent)
    label.setObjectName("FieldPkmCaption")
    label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    label.setFont(_accent_font_pointsize(9))
    rest = QLabel(label)
    rest.setObjectName("FieldPkmRest")
    rest.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    rest.setAttribute(Qt.WA_TransparentForMouseEvents)      # the tag's tooltip is asked of the tag
    rest.setGeometry(_CAPTION_REST_X, 3, _CAPTION_REST_W, 12)
    label._rest = rest
    return label


def _apply_field_caption_label(label, caption):
    """Name tag of the Pokémon on the field (no caption, or None, hides it).  The tag is
    a fixed 150px wide with two parts: the Pokémon's name at the left, elided where it does not fit
    beside the other part, and that part -- the gender sign and the level -- at the right, always whole.
    The tag's tooltip carries the whole text.  ``caption`` is what the view model says, in its two parts."""
    if not caption:
        label.setStyleSheet(_field_caption_style_hidden())
        label.setText("")
        label.setToolTip("")
        label._rest.setText("")
        label._rest.setVisible(False)
        return
    name, suffix = caption
    # The visible style also sets the font (heavier than the widget's own), so measure
    # with the style already in place.
    label.setStyleSheet(_field_caption_style_active())
    label.ensurePolished()
    label._rest.ensurePolished()
    fm = QFontMetrics(label.font())
    rest = suffix.strip()
    # the part at the right shows the gender and the level without the space the tooltip has before
    # them: the 4 px between the two parts are that space
    rest_w = QFontMetrics(label._rest.font()).boundingRect(rest).width() + 4
    room = label.width() - 16                       # the tag style's padding and border
    room_for_name = max(room - rest_w, 24)
    label.setText(fm.elidedText(name, Qt.ElideRight, room_for_name))
    label._rest.setText(rest)
    label._rest.setVisible(True)
    label.setToolTip(name + suffix)


def _faint_mark(image):
    """A mark of a power as its button shows it where the power cannot be used now: 30 % of its colour and
    45 % of its opacity, as the page has it (web/client.css `.power:disabled img`: `opacity: 0.45;
    filter: saturate(0.3)`); the button's grey ground shows through it."""
    out = QImage(image.width(), image.height(), QImage.Format_ARGB32)

    def unit(value):
        return max(0, min(255, int(round(value))))

    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            lum = 0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()
            out.setPixelColor(x, y, QColor(unit(lum + 0.3 * (c.red() - lum)), unit(lum + 0.3 * (c.green() - lum)),
                                           unit(lum + 0.3 * (c.blue() - lum)), unit(0.45 * c.alpha())))
    return out


_power_icons = {}        # (file, box, fitted) -> the icon of a power's picture that the assets hold: made once
# The box of a stone's picture on a power's switch: the switch's own, 18 x 18, the same on both and the same as
# the marks' (web/client.css .power img).  Until the redesign of 2026-12-12 the powers were two upright buttons
# 52 wide, and a stone had a box of 48 x 48 there (the marks 38 x 38 and 40 x 50).
_STONE_BOX = (18, 18)


def _power_icon(file, box, fitted):
    """The mark of a power, the icon of its button: the assets' picture (resource/assets/powers/) -- stretched
    to the page's box for the mark where it is the mark itself, as the page stretches it; fitted into
    ``box`` keeping its proportions where ``fitted`` (a stone's picture: the page's ``.stone img``,
    ``object-fit: contain``) -- and faint for a button that cannot be used now.  None where the assets
    have no such file: the button then says the power's name.  Made once per picture and box."""
    key = (file, box, bool(fitted))
    if key in _power_icons:
        return _power_icons[key]
    icon = None
    image = QImage(file) if os.path.isfile(file) else QImage()
    if not image.isNull():
        if (image.width(), image.height()) != tuple(box):
            image = image.scaled(*box, Qt.KeepAspectRatio if fitted else Qt.IgnoreAspectRatio,
                                 Qt.SmoothTransformation)
        icon = QIcon(QPixmap.fromImage(image))
        icon.addPixmap(QPixmap.fromImage(_faint_mark(image)), QIcon.Disabled)
        _power_icons[key] = icon
    return icon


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
    if hasattr(button, 'text_room'):            # a TeamCard paints itself: what it leaves for its text is its own
        room = button.text_room()
        shown = name
        if width(name) > room:
            shown = fm.elidedText(name, Qt.ElideRight, max(room, 1))
        button.setText(shown + '\n' + hp_line)
        return
    short = 'M'
    button.setText(short + '\n' + hp_line)
    rest = button.sizeHint().width() - max(width(short), width(hp_line))
    room = button.width() - rest
    shown = name
    if width(name) > room:
        shown = fm.elidedText(name, Qt.ElideRight, max(room, 1))
    button.setText(shown + '\n' + hp_line)


from data.keys import item_to_key
from data.teams import TIERS, TIER_LABELS
from engine.ids import ActionType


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


def _set_pivot_badges(label, tokens):
    """Status / stat stages / volatiles of the Pokémon on the field -- the tokens as the view model gives
    them -- or none."""
    _set_tokens_label(label, tokens or [], snug=True)

class Client_UI(QWidget):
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
        self.menu_shut()
        if reply != QMessageBox.Yes:
            return
        self.client.request_surrender()

    def on_rematch_clicked(self):
        self.menu_shut()
        if self.replay_only:
            return
        self.rematch_button.setEnabled(False)
        self.replay_button.setEnabled(False)
        kwargs = {'choose_opponent': not self.online}
        if self.online:
            kwargs['online'] = True
        team_dlg = TeamSelectionDialog(self, **kwargs)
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
        self._sync_menu()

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
        self._sync_menu()

    def _apply_replay_playback_lock(self):
        """During replay, force-disable all battle inputs (update() re-enables them by state)."""
        self.disable_buttons()
        self.surrender_button.setEnabled(False)
        self.rematch_button.setEnabled(False)
        self.replay_button.setEnabled(True)
        self.replay_button.setText('Stop')
        self._sync_menu()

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
        self._sync_menu()
        self._refresh_prompt()

    def _reset_battle_field_state(self):
        for move in self.moves:
            move.setText('')
            move.setEnabled(False)
            move.set_look('idle')
            move.set_info(None)

        for sw in self.pkm_switch:
            sw.setText('')
            sw.setEnabled(False)
            sw.setIcon(QIcon())
            sw.set_card(0, '145,153,161', False, False, '', '')   # no bar; the faint colour, as the page's cleared card says

        for mini in self.mypkm_mini:
            mini.setPixmap(QPixmap())

        for mini in self.foepkm_mini:
            mini.setPixmap(QPixmap())

        self._powers_off()
        self._power_stone(self.mega, None)      # nothing is on the field: the powers carry their own marks
        self._power_stone(self.z_move, None)

        self.round_label.setText('')
        self.round_label.setToolTip('')
        _set_pivot_badges(self.myPivotBadges, None)
        _set_pivot_badges(self.foePivotBadges, None)
        for row in (self.cond_field, self.cond_my, self.cond_foe):
            self._set_cond_row(row, [])
        self._sync_cond()
        self.prompt_label.setText('')
        self.prompt_label.setVisible(False)
        self.myPivot.setMovie(QMovie(''))
        self.foePivot.setMovie(QMovie(''))
        if self.fx is not None:
            self.fx.sprite('my', '')         # the stage shows neither (ui/fx_player.py)
            self.fx.sprite('foe', '')

        self.myPivotMaxHP.setText('')
        self.myPivotPct.setText('')
        _apply_field_caption_label(self.myPivotCaption, None)
        self.myPivot.setToolTip('')
        self.myPivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotPct.setStyleSheet("background-color: transparent; border: none;")

        self.foePivot.setToolTip('')
        self.foePivotMaxHP.setText('')
        self.foePivotPct.setText('')
        _apply_field_caption_label(self.foePivotCaption, None)
        self.foePivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotPct.setStyleSheet("background-color: transparent; border: none;")

        self._stop_hp_anim('my')
        self._stop_hp_anim('foe')
        self._my_ko_cleared = True
        self._foe_ko_cleared = True
        self._my_ko_pending = None
        self._foe_ko_pending = None
        self._my_hp_display_perc = 1.0
        self._foe_hp_display_perc = 1.0
        self._presenter.reset_field()        # nothing was on the field at the last message

    def on_replay_clicked(self):
        self.menu_shut()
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
        self._log_round = 0
        self._refresh_log_head()
        self._sync_menu()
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
        self._sync_menu()
        self._refresh_prompt()

    def toggle_connection(self):
        self.menu_shut()
        if self.replay_only:
            return
        if self.client.socket.state() != QTcpSocket.ConnectedState:
            # online the opponent is a person: there is no level to choose, and the player may pick
            # a matchmaking tier at or above the team's tier (pending issue 89)
            team_dlg = TeamSelectionDialog(self, online=True)
            setup = team_dlg.get_setup() if team_dlg.exec_() == QDialog.Accepted else None
            if setup is None or setup.team is None:
                return
            team_tier = setup.team.effective_team_tier()
            if team_tier is not None:
                dialog = LoginDialog(self, team_tier=team_tier, match_tier=setup.team.match_tier)
            else:
                dialog = LoginDialog(self)
            if not dialog.exec_():
                return
            username, password, host, port_str = dialog.get_user_info()
            port = int(port_str)                # the dialog checks the form before it closes
            chosen_match = dialog.match_tier() if hasattr(dialog, 'match_tier') else None
            team = setup.team.with_match_tier(chosen_match) if chosen_match in TIERS else setup.team
            self.client.set_pending_team_choice(team)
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

        self._powers_off()

    def lock_ui_game_over(self):
        """Disable all battle actions including Surrender (normal win, loss, or surrender)."""
        self.disable_buttons()
        self.surrender_button.setEnabled(False)
        self.rematch_button.setEnabled(not self.replay_only)
        self.replay_button.setEnabled(bool(self._replay_snapshots))
        self._sync_menu()

    def _save_replay_autosave(self):
        """The replay of the battle, saved as the page's does (``session/replay.py``): ``.pbr.gz`` under ``replays/``,
        with the seat's name in the header.  A state with a number that is not a number (a NaN) is not saved and
        nothing is left on disk -- the window says why."""
        if not self._replay_snapshots:
            return
        try:
            out_dir = _replays_dir()
            name = datetime.now().strftime('battle_%Y%m%d_%H%M%S_%f') + replay.SAVE_SUFFIX
            fp = os.path.join(out_dir, name)
            named = getattr(self.client, 'my_player_name', None)   # Client.my_player_name: the seat's name
            replay.write(fp, self._replay_snapshots, named() if callable(named) else None)
            self.update_status(f'Replay saved: {fp}')
        except Exception as e:
            QMessageBox.warning(self, 'Save replay', f'Could not save replay:\n{e}')

    def open_replay(self, file_name, snapshots):
        """A file of a replay opened from the lobby's row of the replay or from the terminal's menu 3
        (``ask_replay_file`` asks for the file and reads it).  It takes the place of what this window shows and plays from its start: a window of a
        replay is opened for it, or has one on already.  The menu has no Load (2026-12-07): the row is the
        way to a file, and a window of a replay has no menu."""
        self._cancel_replay()
        self._replay_snapshots = [copy.deepcopy(s) for s in snapshots]
        self._replay_auto_saved = True
        self._rebuild_battle_log_from_snapshots()
        self.lock_ui_game_over()
        self.update_status('Replay: ' + file_name)
        self._set_mode(self.labels.get('replay', ''))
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
        self._presenter.reset()           # another battle: nothing was seen of it yet
        self.action_required = None       # the next battle has not asked for anything yet
        self._reset_battle_field_state()
        self.surrender_button.setEnabled(not self.replay_only)
        self.rematch_button.setEnabled(False)
        self.replay_button.setEnabled(False)
        self._log_round = 0
        self._refresh_log_head()
        self._log_reading = False             # another battle: the log follows again, and its pill goes
        self._log_pill_away()
        self._sync_powers(False, None)
        self._sync_cond()
        self._sync_menu()
        self._refresh_prompt()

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
        c.window_gone()                    # nothing more is played to this window (Client.play: session/play.py)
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
        frame = getattr(self, '_frame', None)
        if frame is not None and frame.isVisible() and not frame.closing:
            frame.close()                  # a window of its own: its frame goes with it (ui/battle_widgets.py)
        super().closeEvent(event)

    # ---- the two powers of a move: Mega and Z-Move -------------------------------------------------------------

    def _power_mark(self, button, file, word, name, how, mark_size):
        """The mark of a power is its button: the picture the assets hold for it (resource/assets/powers/),
        nothing drawn here.  Where the assets have no such file, the button says the power's name in
        ``word``.  ``name`` and ``how`` are its tooltip's: the power's name, and what to do where it can be
        used now.  ``mark_size`` is the page's box for the mark; a stone's picture has a box of its
        own (``_STONE_BOX``, ``_power_stone``)."""
        button._power_name, button._power_how = name, how
        button._power_file, button._power_word = file, word
        button._power_mark_size = mark_size
        button._power_stone = None
        self._power_show(button, file, False)
        button.setToolTip(name)
        self._set_power(button, False, False)

    def _power_show(self, button, file, fitted):
        """The picture on a power button is the assets' powers/<file>: stretched to the box of the mark
        where it is the mark itself; fitted into ``_STONE_BOX`` keeping its proportions where ``fitted``
        (a stone's).  Where the assets have no such file, the button says the power's name (the page's
        .no-mark)."""
        box = _STONE_BOX if fitted else button._power_mark_size
        icon = _power_icon(assets_root + 'powers/' + file, box, fitted)
        button.setProperty('noMark', True if icon is None else None)
        button.setText(button._power_word if icon is None else '')
        button.style().unpolish(button)                 # the style sheet selects on the property
        button.style().polish(button)
        if icon is not None:
            button.setIcon(icon)
            button.setIconSize(QSize(*box))

    def _power_stone(self, button, item):
        """The stone the Pokémon on the field holds is the mark of the powers it can be given: where the
        assets hold a picture of it -- resource/assets/powers/<the mark's own name>/<the stone's name>.png,
        a Mega Stone on the Mega button (powers/mega/), a Z-Crystal on the Z-Move button (powers/z/) --
        it is on that button, fitted into ``_STONE_BOX``; where the one on the field holds no such stone,
        or the assets have no picture of it, the power's own mark is (and its name where the assets have
        neither).  ``item`` is what the state tells of the item of my Pokémon on the field
        (engine/observe.py): its name, or none.  Set again where the stone changed only."""
        key = item_to_key(item) if isinstance(item, str) else None
        if button._power_stone == key:
            return
        button._power_stone = key
        stone = '%s/%s.png' % (button._power_file[:-4], key) if key else None
        if stone and os.path.isfile(assets_root + 'powers/' + stone):
            self._power_show(button, stone, True)
        else:
            self._power_show(button, button._power_file, False)

    def _on_power_clicked(self, button, other):
        """One of the two powers of a move was pressed: it is pressed from now on and the other is not -- a
        move is given one power -- or given up again if it was pressed.  What cannot be used is disabled
        and takes no press.  With Z-Move only the moves that can be a Z move are left to click."""
        pressed = button.isChecked()                    # a click has already set it
        self._set_power(other, False, other.isEnabled())
        self._set_power(button, pressed, True)
        self.set_zable_move()

    def _set_power(self, button, pressed, enabled):
        """A power button says whether it is pressed with its gold ground (checked) and whether it can be
        used now with disabled (grey); neither, and it is blue.  It holds no word, so its tooltip says
        which power it is and whether it can be used now."""
        button.setChecked(bool(pressed))
        button.setEnabled(bool(enabled))
        button.setToolTip(button._power_name + (button._power_how if enabled else ': cannot be used now.'))

    def _powers_off(self):
        self._set_power(self.z_move, False, False)
        self._set_power(self.mega, False, False)

    def _sprite_file(self, name, back):
        """The sprite file of ``name`` under ``pkm_path``: a form without a sprite of its own
        (Gastrodon-East) gets that of its species -- one hyphen segment less at a time down to
        the species (pending issue 142; Necrozma-Dawn-Wings: Necrozma-Dawn, then Necrozma),
        as the setup dialog's preview resolves it (``team_art.sprite_path``)."""
        stem = name.replace(' ', '-').lower()
        while True:
            mv_name = stem + '.gif'
            file_name = pkm_path + ('back/' if back else '') + mv_name
            if _is_gif(file_name) or '-' not in stem:
                return mv_name, file_name
            stem = stem.rsplit('-', 1)[0]

    def change_movie(self, back, name):
        mv_name, file_name = self._sprite_file(name, back)
        movie = self.myPivot.movie() if back else self.foePivot.movie()
        if self.fx is not None:                # the stage shows it too (ui/fx_player.py)
            self.fx.sprite('my' if back else 'foe', '' if name == 'none' else mv_name)

        if file_name.split('/')[-1] != movie.fileName().split('/')[-1]:
            movie.setFileName(file_name)
            movie.stop()
            movie.start()

    def update_messages(self, message):
        """What the client makes of a frame of the server (``app/desktop.py``, ``net/protocol.py``): a message of the
        game -- a dict with ``state``, ``log`` and ``action_required``, as ``Game.send_log`` and ``Game.update`` make
        them for a window on this machine -- or a line for this window (a string).  (Until the online protocol's
        version 2 the socket's text was cut here and read back with ``eval``.)  This is where the client's play queue
        shows the seat a message (``Client.play``, session/play.py): one at a time, on the thread of the window."""
        self.add_log(message)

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
        self._presenter = Presenter(online=online)     # the view models of the messages (ui/presenter.py)

        self.action_required = False
        self.fx = None                # the battle animated (ui/fx_player.py): made by init_ui
        self._frame = None             # a window of its own is shown in one (ui/battle_widgets.py Frame)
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
        self._set_mode(self._tier_label(setup.team))
        self.client.start_local_battle(setup.team, setup.ai_level)

    def init_ui(self):
        _ensure_icon_dir()
        self.setObjectName("ClientRoot")
        self.setFixedSize(*WINDOW)             # 1130 x 744 (ui/battle_widgets.py): a toolbar over the board
        self.setWindowTitle('Pokémon Battle Env')
        self.setWindowIcon(QIcon(path + 'avatar.png'))
        self.setStyleSheet(_main_window_stylesheet())
        self.labels = dict(LABELS)             # the words of the window's chrome (ui/format.py), as the page has them

        # ---- the toolbar (ui/battle_widgets.py TOOLBAR): what the battle is, its round, what the window is asked
        # for, and at its right the buttons of the animations (ui/fx_player.py puts them there), the figure of the
        # menu of the battle and the menu under it.  Until the redesign of 2026-12-12 the round and the prompt stood
        # over the field and the menu was a panel beside the window.
        self.toolbar = QtWidgets.QFrame(self)
        self.toolbar.setObjectName('ToolBar')
        self.toolbar.setGeometry(*TOOLBAR)
        self.mode_label = QLabel(self.toolbar)
        self.mode_label.setObjectName('ModeLabel')
        self.mode_label.setGeometry(16, 0, 150, TOOLBAR[3])
        self.mode_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.round_label = QLabel(self.toolbar)
        self.round_label.setObjectName("RoundBadge")
        self.round_label.setGeometry(170, (TOOLBAR[3] - 26) // 2, 120, 26)
        self.round_label.setAlignment(Qt.AlignCenter)

        # what the player is (or the engine is) doing right now, in the middle of the toolbar
        self.prompt_label = QLabel(self.toolbar)
        self.prompt_label.setObjectName("TurnPrompt")
        self.prompt_label.setGeometry(300, (TOOLBAR[3] - 28) // 2, 440, 28)
        self.prompt_label.setAlignment(Qt.AlignCenter)
        self.prompt_label.setVisible(False)

        # The menu of the battle: Forfeit, Rematch, Replay (and Connect online) are the window's own buttons, in a
        # list under the "more" figure while the battle is on, opened and shut by it (menu_toggle); once the battle
        # is over they stand in the toolbar itself (_sync_menu; a window of a replay has its Replay/Stop there).  A
        # window of the replay has no other menu: the lobby's row of the replay asks for the file (open_replay).
        # (Until 2026-12-12 the menu was a panel outside the window's left edge, always on show.)
        self.menu_is_open = False              # the menu is open under its figure
        self._menu_inline = None               # whether its buttons stand in the toolbar: not said yet
        self.more_button = QToolButton(self.toolbar)
        self.more_button.setObjectName('MoreButton')
        self.more_button._icon_side, self.more_button._icon_kind = 20, None
        self.more_button.setFixedSize(BUTTON, BUTTON)
        set_icon(self.more_button, 'more')
        self.more_button.setIconSize(QSize(18, 18))
        self.more_button.setToolTip(self.labels['more'])
        self.more_button.clicked.connect(self.menu_toggle)
        self.more_button.move(TOOLBAR[2] - 14 - BUTTON, (TOOLBAR[3] - BUTTON) // 2)
        self.battle_menu = BattleMenu(self.toolbar)
        self.battle_menu.installEventFilter(self)

        self.connect_button = QPushButton('Connect')
        self.connect_button.setObjectName("ConnectBtn")
        self.connect_button.clicked.connect(self.toggle_connection)
        self.surrender_button = QPushButton('Forfeit')
        self.surrender_button.setObjectName("SurrenderBtn")
        self.surrender_button.clicked.connect(self.on_surrender_clicked)
        self.rematch_button = QPushButton('Rematch')
        self.rematch_button.setObjectName("RematchBtn")
        self.rematch_button.setEnabled(False)
        self.rematch_button.clicked.connect(self.on_rematch_clicked)
        self.replay_button = QPushButton('Replay')
        self.replay_button.setObjectName("ReplayBtn")
        self.replay_button.setEnabled(False)
        self.replay_button.clicked.connect(self.on_replay_clicked)
        for button in (self.connect_button, self.surrender_button, self.rematch_button, self.replay_button):
            self.battle_menu.take(button)      # in the menu, which is shut: none of them is on show
            button.hide()

        # pkm_infos
        self.my_pkm_infos = [None for _ in range(6)]
        self.foe_pkm_infos = [None for _ in range(6)]

        # Where everything of the field stands is where it always did (ui/fx_plan.py: ZONES, PLATES, ANCHORS, and
        # web/client.css #field), inside the field's box -- the client's canvas, with its 12 px above the backdrop.
        zones, plates = fx_plan.ZONES['off'], fx_plan.PLATES['off']
        self.field = QWidget(self)
        self.field.setObjectName('Field')
        self.field.setGeometry(*FIELD)
        field = self.field

        # field
        self.bg = QLabel(field)
        self.bg.setObjectName("FieldBackdrop")
        self.bg.setGeometry(fx_plan.FIELD_AT[0], fx_plan.FIELD_AT[1], 600, 370)
        backdrop = random_backdrop()
        if backdrop is not None:
            self.bg.setPixmap(QPixmap(backdrop))
        self.bg.setScaledContents(True)

        # the battle log, under its head, as wide as the window is beside the field's column and down to the team
        self.log_head = QLabel(self)
        self.log_head.setObjectName('LogHead')
        self.log_head.setGeometry(*LOG_HEAD)
        self.log_head.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._log_round = 0
        self._refresh_log_head()
        self.log = QTextEdit(self)
        self.log.setObjectName("BattleLog")
        self.log.setReadOnly(True)
        self.log.setGeometry(*LOG)
        self.log.setAcceptRichText(True)
        # The log follows the battle -- it goes to its end as lines come -- unless its reader scrolled up to read what is
        # there: then it stays where they put it, and a pill over its bottom edge says how many lines came since and goes to
        # the end when pressed (_log_follow; the design of 2026-12-12, its document 4.3).  The scroll bar says where the
        # reader is: its value changing is theirs or the log's going to its end; its range growing is the log's.
        self._log_new, self._log_reading, self._log_bar_at = 0, False, 0
        self.log_new = QPushButton(self)
        self.log_new.setObjectName('LogNew')
        self.log_new.setCursor(Qt.PointingHandCursor)
        self.log_new.clicked.connect(self._log_to_end)
        self.log_new.hide()
        self.log.verticalScrollBar().valueChanged.connect(self._log_moved)
        self.log.verticalScrollBar().rangeChanged.connect(self._log_range_changed)
        self._battlelog_round_lines = 0
        if not os.path.isdir(pkm_path):
            self.log.append(
                '[Status] Art assets not found (resource/assets). '
                'Run: git submodule update --init resource/assets'
            )

        # field and side conditions, as a strip of chips under the field: on show only where there are any
        # (battle.js _sync_cond on the page; until 2026-12-12 three rows on show all the time, under the log)
        self.cond_panel = QtWidgets.QFrame(self)
        self.cond_panel.setObjectName("CondPanel")
        self.cond_panel.setGeometry(*STATES)
        self._cond_box = QHBoxLayout(self.cond_panel)
        self._cond_box.setContentsMargins(10, 0, 10, 0)
        self._cond_box.setSpacing(18)
        self.cond_field = self._make_cond_row('FIELD')
        self.cond_my = self._make_cond_row('YOU')
        self.cond_foe = self._make_cond_row('FOE')

        self.myPivot = QLabel(field)
        self.myPivot.setGeometry(*zones['my'])
        self.myPivot.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)   # the feet on the box's line (issue 206)
        self.myPivot.setMovie(QMovie())

        self.myPivotCaption = _make_field_caption(field)
        self.myPivotCaption.setGeometry(*plates['my']['caption'], 150, 18)
        _apply_field_caption_label(self.myPivotCaption, None)

        # status / stat stages / volatiles of the Pokémon on the field: a pill one row
        # above its name, hidden while there is nothing to show.
        self.myPivotBadges = self._make_badge_row('my', plates)

        self.myPivotMaxHP = QLabel(field)
        self.myPivotMaxHP.setGeometry(*plates['my']['hp'], 150, 16)
        self.myPivotMaxHP.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.myPivotMaxHP.setStyleSheet(
            "background-color: transparent; border: none; border-radius: 5px;")

        self.myPivotHP = QLabel(field)
        self.myPivotHP.setGeometry(plates['my']['hp'][0] + HP_INSET, plates['my']['hp'][1] + HP_INSET, HP_ROOM, 12)

        self.myPivotPct = QLabel(field)
        self.myPivotPct.setGeometry(*plates['my']['hp'], 150, 16)
        self.myPivotPct.setFont(QFont(_ui_font_family(), 8, QFont.Black))
        self.myPivotPct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.myPivotPct.setStyleSheet(_hp_pct_overlay_style())
        self.myPivotPct.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.foePivot = QLabel(field)
        self.foePivot.setGeometry(*zones['foe'])
        self.foePivot.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)  # the feet on the box's line (issue 206)
        self.foePivot.setMovie(QMovie())

        self.foePivotCaption = _make_field_caption(field)
        self.foePivotCaption.setGeometry(*plates['foe']['caption'], 150, 18)
        _apply_field_caption_label(self.foePivotCaption, None)

        # the foe's row starts above the name; wider than the room to the three buttons of the
        # animations, it grows to the left instead (its anchor and limits: ui/fx_plan.py ANCHORS)
        self.foePivotBadges = self._make_badge_row('foe', plates)

        self.foePivotMaxHP = QLabel(field)
        self.foePivotMaxHP.setGeometry(*plates['foe']['hp'], 150, 16)
        self.foePivotMaxHP.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.foePivotMaxHP.setStyleSheet(
            "background-color: transparent; border: none; border-radius: 5px;")

        self.foePivotHP = QLabel(field)
        self.foePivotHP.setGeometry(plates['foe']['hp'][0] + HP_INSET, plates['foe']['hp'][1] + HP_INSET, HP_ROOM, 12)

        self.foePivotPct = QLabel(field)
        self.foePivotPct.setGeometry(*plates['foe']['hp'], 150, 16)
        self.foePivotPct.setFont(QFont(_ui_font_family(), 8, QFont.Black))
        self.foePivotPct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.foePivotPct.setStyleSheet(_hp_pct_overlay_style())
        self.foePivotPct.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.left_margin = QLabel(field)
        self.left_margin.setObjectName("SideVignette")
        self.left_margin.setGeometry(0, 12, 60, 370)

        self.right_margin = QLabel(field)
        self.right_margin.setObjectName("SideVignette")
        self.right_margin.setGeometry(540, 12, 60, 370)

        # The six thumbnails of a side stand up the middle of its strip of shade: the player's low (the last
        # 5 px over the field's bottom) and the foe's high (the first 5 px under the field's top).
        self.mypkm_mini = [QLabel(field) for _ in range(6)]
        for i, label in enumerate(self.mypkm_mini):
            label.setObjectName("PkmThumb")
            label.setGeometry(7, 82 + 50 * i, 45, 45)

        self.foepkm_mini = [QLabel(field) for _ in range(6)]
        for i, label in enumerate(self.foepkm_mini):
            label.setObjectName("PkmThumb")
            label.setGeometry(548, 17 + 50 * i, 45, 45)

        # the moves: two rows of two cards under the title of the section, as wide as the field's column.  Before
        # the title's word the section's figure: two swords crossed (the lobby's figure of a battle), 14 pixels
        # and no word -- as the team's is a Poké Ball; its tooltip names the row (the user's word of 2026-12-13)
        self.moves_label = QLabel(self)
        self.moves_label.setObjectName('MovesLabel')
        self.moves_label.setGeometry(MOVES_TITLE[0], MOVES_TITLE[1] + 1, 20, 20)
        self.moves_label.setPixmap(setup_theme.icon('battle', '#9BA9BD', 14))
        self.moves_label.setAlignment(Qt.AlignCenter)
        self.moves_label.setToolTip('Moves')
        self.moves_title = section_title(self.labels['moves'], self)
        self.moves_title.setGeometry(MOVES_TITLE[0] + 28, MOVES_TITLE[1], MOVES_TITLE[2] - 28, MOVES_TITLE[3])
        self.moves_title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.moves = [MoveCard(self) for _ in range(4)]
        for move, (x, y) in zip(self.moves, MOVES):
            move.setGeometry(x, y, *MOVE)

        # Mega and Z-Move are two small switches at the right of the moves' title (until the redesign of 2026-12-12
        # two upright buttons in a column at the left of the moves), on show only where the one on the field can
        # take the power (_sync_powers).  Each holds the mark of the power: the picture of the stone the Pokémon
        # on the field holds where the assets carry one (_power_stone), else the assets' powers/mega.png and
        # z.png; where the assets are not, the switch says the power's name.  One press chooses the power the
        # move clicked next is given (_on_power_clicked).  Grey where it cannot be used now, blue where it can,
        # gold while it is pressed.  The name and the state are in the tooltip (_set_power).
        self.powers_box = QWidget(self)
        self.powers_box.setGeometry(MOVES_TITLE[0], MOVES_TITLE[1] - 2, MOVES_TITLE[2], 26)
        self._powers_layout = QHBoxLayout(self.powers_box)
        self._powers_layout.setContentsMargins(0, 0, 0, 0)
        self._powers_layout.setSpacing(6)
        self._powers_layout.addStretch(1)             # the two together at the right of the title (the page's .ph-tools)
        self.mega = QPushButton(self.powers_box)
        self.mega.setObjectName('MegaBtn')
        self.mega.setCheckable(True)
        self.mega.setFixedHeight(26)
        self.mega.clicked.connect(lambda: self._on_power_clicked(self.mega, self.z_move))
        self._powers_layout.addWidget(self.mega)
        self.z_move = QPushButton(self.powers_box)
        self.z_move.setObjectName('ZMoveBtn')
        self.z_move.setCheckable(True)
        self.z_move.setFixedHeight(26)
        self.z_move.clicked.connect(lambda: self._on_power_clicked(self.z_move, self.mega))
        self._powers_layout.addWidget(self.z_move)
        self._power_mark(self.mega, 'mega.png', 'Mega', 'Mega Evolution',
                         ': press, then click the move that is to use it.', (18, 18))
        self._power_mark(self.z_move, 'z.png', 'Z-Move', 'Z-Move',
                         ': press, then click a move that can become a Z move.', (18, 18))
        self.powers_box.hide()
        self.moves_label.raise_()                    # the box of the powers lies over the title's whole row: the
                                                     # figure stands above it, that its tooltip is the one asked

        # the six to switch to: one row as wide as the window under the title of the team, whose figure is a
        # Poké Ball with no word (its tooltip names the row)
        self.switch_label = QLabel(self)
        self.switch_label.setObjectName('SwitchLabel')
        self.switch_label.setGeometry(LEFT, TEAM_TITLE[1] + 1, 20, 20)
        self.switch_label.setPixmap(setup_theme.icon('pokeball', '#9BA9BD', 14))
        self.switch_label.setAlignment(Qt.AlignCenter)
        self.switch_label.setToolTip('Switch')
        self.team_title = section_title(self.labels['team'], self)
        self.team_title.setGeometry(LEFT + 28, TEAM_TITLE[1], 400, TITLE_H)
        self.team_title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.pkm_switch = [TeamCard(self) for _ in range(6)]
        for pkm, (x, y) in zip(self.pkm_switch, SLOTS):
            pkm.setGeometry(x, y, SLOT[0], SLOT[1] + TeamCard.TOP)
            pkm.setIconSize(QSize(TeamCard.ICON, TeamCard.ICON))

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

        self.chg_pivot_signal.connect(lambda x, y: self.change_movie(x, y))

        self._hp_anim_my = None
        self._hp_anim_foe = None
        self._my_ko_cleared = True
        self._foe_ko_cleared = True
        self._my_ko_pending = None
        self._foe_ko_pending = None
        self._my_hp_display_perc = 1.0
        self._foe_hp_display_perc = 1.0

        self.disable_buttons()
        self._fx_laid = None           # where the labels of the field stand: as fx.on says, not laid out yet
        if self.replay_only:
            # A window of the replay is on show only: its file comes from the lobby's row of the replay.  Its menu
            # is its Replay/Stop and nothing else (the buttons cannot be used until a file is opened in it).
            self.setWindowTitle('Pokémon Battle Env — Replay')
            for button in (self.surrender_button, self.rematch_button, self.replay_button):
                button.setEnabled(False)              # until a file is opened in it (open_replay)
        self.fx = Player(self, assets_root)     # the icon buttons at the toolbar's right; on unless the settings switched it off
        self.fx.bind()
        self._sync_powers(False, None)
        self._sync_cond()
        self._sync_menu()
        if not self.embedded:
            self._frame = Frame(self)           # a window of its own (python -m app --menu)
            self._frame.show()

    def _make_badge_row(self, side, plates):
        """The row of tags (a status, stat stages, volatiles) of the Pokémon ``side`` ('my' or 'foe') on the
        field: one row above its name, hidden while there is nothing to show.  Where it starts and how far
        it may reach are ui/fx_plan.py's (ANCHORS); set again as often as the tags are."""
        row = QLabel(self.field)
        row.setObjectName("PkmBadges")
        row.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        row._anchor_x, row._max_w, row._right_limit = fx_plan.ANCHORS['off'][side]
        row.setGeometry(row._anchor_x, plates[side]['badges'][1], row._max_w, 18)
        row.setText('')
        row.setVisible(False)
        return row

    def _fx_layout(self):
        """Where the two Pokémon of the field, their names, badges and HP bars stand.  While the battle is animated
        (ui/fx_player.py) each sprite stands as big as its zone lets (up to 1.62 times its pixels), in a zone on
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
            for group in ('MaxHP', 'Pct'):
                getattr(self, side + 'Pivot' + group).move(*fx_plan.PLATES[mode][side]['hp'])
            x, y = fx_plan.PLATES[mode][side]['hp']        # the bar stands 2 within the track
            getattr(self, side + 'PivotHP').move(x + HP_INSET, y + HP_INSET)
            badges = getattr(self, side + 'PivotBadges')
            badges._anchor_x, badges._max_w, badges._right_limit = fx_plan.ANCHORS[mode][side]
        if self.fx is not None and self.fx.stage is not None:
            self.fx.stage.layout(fx_plan.ZONES[mode])
        for side in ('my', 'foe'):          # the bars are so many pixels of a track that has moved
            if self._presenter.on_field(side) is not None and getattr(self, '_hp_anim_%s' % side) is None:
                self._stop_hp_anim(side, (getattr(self, side + 'PivotMaxHP'), getattr(self, side + 'PivotHP'), side))

    def _make_cond_row(self, caption):
        """One group of the strip of the field's states: a caption and a value label, side by side in the panel
        with the other groups (until the redesign of 2026-12-12: a row of a panel of three rows, under the log,
        on show all the time).  The group is the label's ``_group``: on show only where the row has something."""
        group = QWidget(self.cond_panel)
        box = QHBoxLayout(group)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        cap = QLabel(caption, group)
        cap.setObjectName("CondCaption")
        val = QLabel(group)
        val.setObjectName("CondValue")
        val.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        val.setText(_COND_EMPTY_HTML)
        box.addWidget(cap)
        box.addWidget(val)
        self._cond_box.addWidget(group)
        val._group, val._empty = group, True
        group.hide()
        return val

    def _set_cond_row(self, row, tokens):
        """A row of the states strip: its tokens as coloured rich text, as wide as they are -- the strip's layout
        places it (they were elided to the width of a label that was fixed, and is not any more) -- and its hover
        text.  A row with nothing shows the empty mark and is not on show (``_sync_cond``)."""
        row._empty = not tokens
        row.setText(_tokens_html(tokens) if tokens else _COND_EMPTY_HTML)
        row.setToolTip(_tokens_tip(tokens) if tokens else '')

    def _sync_cond(self):
        """A row of the states strip that has nothing is not on show, and the strip neither where none has."""
        rows = (self.cond_field, self.cond_my, self.cond_foe)
        for row in rows:
            row._group.setVisible(not getattr(row, '_empty', True))
        self.cond_panel.setVisible(any(not getattr(row, '_empty', True) for row in rows))

    # ---- the chrome of the window (2026-12-12): what the battle is, the menu, the powers, the states ----

    def _tier_label(self, team):
        """What the toolbar says of a battle against the computer: the tier its teams were set up for, as the
        set-up dialog's list has it (``TIER_LABELS`` of data/teams.py), before it the window's own word for the
        generation (``LABELS``).  Nothing where the team names no tier."""
        name = getattr(team, 'tier', None)
        return (self.labels.get('tier_prefix', '') + TIER_LABELS[name]) if name in TIER_LABELS else ''

    def _set_mode(self, text):
        self.mode_label.setText(text or '')

    def _refresh_log_head(self):
        """The head of the battle log: its title, and the round the log is in (said as the lines of a round are
        added: ``_append_battle_log_line``)."""
        round_no = getattr(self, '_log_round', 0)
        self.log_head.setText(self.labels.get('log', '') + (
            ' <span style="color:%s">· Round %d</span>' % (C_ACCENT, round_no) if round_no else ''))

    def _menu_buttons(self):
        return (self.connect_button, self.surrender_button, self.rematch_button, self.replay_button)

    def _sync_menu(self):
        """Whether the menu of the battle is no menu: the battle is over and Rematch and Replay stand in the toolbar
        (and Connect, online); a window of a replay, and a window while it replays its battle, have Replay/Stop
        there.  Otherwise it is a list under the "more" figure, open while ``menu_is_open``.  Said again wherever
        the state of its buttons may have changed (the page's is battle.js _sync_menu)."""
        over = not self.replay_only and not self.surrender_button.isEnabled() and self.rematch_button.isEnabled()
        inline = over or self.replay_only or bool(self._replay_active)
        if inline != self._menu_inline:
            self.menu_shut()
            self._menu_inline = inline
            if inline:
                # at the right of the toolbar, before the three buttons of the animations
                x = self.fx.toggles_at(TOOLBAR[2])[0]          # where the first button of the animations stands
                for button in (self.replay_button, self.rematch_button, self.connect_button):
                    button.setParent(self.toolbar)
                    button.setFixedSize(110, 28)
                    x -= 110
                    button.move(x, (TOOLBAR[3] - 28) // 2)
                    x -= 8
            else:
                for button in self._menu_buttons():
                    self.battle_menu.take(button)
        if inline:
            self.battle_menu.hide()
            for button, on in ((self.connect_button, over and self.online), (self.surrender_button, False),
                               (self.rematch_button, over), (self.replay_button, True)):
                button.setVisible(on)
        else:
            # the list under the figure, while it is open: Connect only online (as the panel said it until 2026-12-12)
            for button, on in zip(self._menu_buttons(), (self.online, True, True, True)):
                button.setVisible(self.menu_is_open and on)
        self.more_button.setVisible(not inline)

    def menu_shut(self):
        """The menu under the figure is shut (a press of one of its buttons shuts it too)."""
        self.menu_is_open = False
        self.battle_menu.hide()
        if not self._menu_inline:
            for button in self._menu_buttons():
                button.hide()

    def menu_toggle(self):
        """The figure of the menu: the list opens under it, or shuts if it is open."""
        if self._menu_inline:
            return
        if self.menu_is_open:
            self.menu_shut()
            return
        self.menu_is_open = True
        self._sync_menu()
        self.battle_menu.open_under(self.more_button)

    def eventFilter(self, watched, event):
        """The menu is a popup: Qt shuts it when a press falls outside it or on Escape; the window is told here."""
        if watched is self.battle_menu and event.type() == QEvent.Hide:
            self.menu_is_open = False
            if not self._menu_inline:
                for button in self._menu_buttons():
                    button.hide()
        return False

    def _sync_powers(self, on_field, masks):
        """The two powers are on show only where the one on the field can take them (the view model's ``masks``:
        true while it holds the stone, whatever is asked), and grey while they cannot be used now
        (``_set_power``).  None is on show in a window of a replay."""
        mega = not self.replay_only and bool(on_field and masks and masks.get('mega'))
        z = not self.replay_only and bool(on_field and masks and any(masks.get('z') or []))
        self.mega.setVisible(mega)
        self.z_move.setVisible(z)
        self.powers_box.setVisible(mega or z)

    def _refresh_prompt(self):
        kind, text = self._presenter.prompt(
            self.action_required, replaying=self._replay_active, replay_done=self._replay_done,
            me=self.client.my_player_name(), round_no=self._last_round)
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
        """The colour of an HP bar by how full it is (``ui.format.hp_rgb``: the page's is ``web/format.js hpZoneRgb``)."""
        return hp_rgb(hp_perc)

    def _hp_apply_bar(self, side, max_HP_bar, HP_bar, hp_perc, r, g, b, update_pct_label=True):
        # the bar stands 2 within the track (HP_INSET) and is at most HP_ROOM wide of the track's 150: the rest is
        # the percentage's, which is beside the bar and not on it (the design of 2026-12-12)
        w = max(0.0, min(1.0, hp_perc)) * HP_ROOM
        HP_bar.setStyleSheet(
            f"background-color:rgba({r},{g},{b},220); border-radius: 3px;"
            "border: none;"
        )
        HP_bar.setGeometry(HP_bar.x(), HP_bar.y(), int(round(w)), 12)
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
        ko = getattr(anim, '_ko_clear', None)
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
        if ko is not None:
            # a faint tween cut short keeps the clear it owed (issue 153): at its end — the bar
            # visually empty — the clear happens at once; midway it stays owed and the next
            # look at a zero target pays it
            if getattr(self, disp_attr) <= 1e-6:
                ko()
            else:
                setattr(self, '_my_ko_pending' if side == 'my' else '_foe_ko_pending', ko)

    def _finish_my_ko_hp_anim(self):
        self._stop_hp_anim('my')
        self._my_ko_pending = None
        self._my_hp_display_perc = 0.0
        self.chg_pivot_signal.emit(True, 'none')
        self.myPivotMaxHP.setText('')
        self.myPivotPct.setText('')
        _apply_field_caption_label(self.myPivotCaption, None)
        _set_pivot_badges(self.myPivotBadges, None)
        self.myPivot.setToolTip('')
        self.myPivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.myPivotPct.setStyleSheet("background-color: transparent; border: none;")
        self._my_ko_cleared = True

    def _finish_foe_ko_hp_anim(self):
        self._stop_hp_anim('foe')
        self._foe_ko_pending = None
        self._foe_hp_display_perc = 0.0
        self.chg_pivot_signal.emit(False, 'none')
        self.foePivot.setToolTip('')
        self.foePivotMaxHP.setText('')
        self.foePivotPct.setText('')
        _apply_field_caption_label(self.foePivotCaption, None)
        _set_pivot_badges(self.foePivotBadges, None)
        self.foePivotHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
        self.foePivotPct.setStyleSheet("background-color: transparent; border: none;")
        self._foe_ko_cleared = True

    def _update_pivot_hp_bar(self, side, max_HP_bar, HP_bar, target_perc, identity_changed,
                              zero_finish_callback=None):
        disp_attr = '_my_hp_display_perc' if side == 'my' else '_foe_hp_display_perc'
        pend_attr = '_my_ko_pending' if side == 'my' else '_foe_ko_pending'
        target_perc = max(0.0, min(1.0, float(target_perc)))

        if identity_changed:
            self._stop_hp_anim(side)
            setattr(self, pend_attr, None)      # another Pokémon: the old clear is not owed any more
            setattr(self, disp_attr, target_perc)
            r, g, b = self._hp_zone_rgb(target_perc)
            self._hp_apply_bar(side, max_HP_bar, HP_bar, target_perc, r, g, b, update_pct_label=True)
            return

        self._stop_hp_anim(side, (max_HP_bar, HP_bar, side))
        start_perc = getattr(self, disp_attr)
        if abs(start_perc - target_perc) < 1e-6:
            if zero_finish_callback is not None and target_perc <= 1e-9:
                zero_finish_callback()
            elif target_perc <= 1e-9 and getattr(self, pend_attr) is not None:
                ko = getattr(self, pend_attr)   # an interrupted faint tween left it owed (issue 153)
                setattr(self, pend_attr, None)
                ko()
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
            setattr(self, pend_attr, None)
            setattr(self, disp_attr, target_perc)
            r, g, b = self._hp_zone_rgb(target_perc)
            self._hp_apply_bar(side, max_HP_bar, HP_bar, target_perc, r, g, b, update_pct_label=True)
            if zero_finish_callback is not None and target_perc <= 1e-9:
                zero_finish_callback()
            anim.deleteLater()

        anim.valueChanged.connect(on_value)
        anim.finished.connect(on_finished)
        if zero_finish_callback is not None and target_perc <= 1e-9:
            anim._ko_clear = zero_finish_callback   # the tween carries its clear (issue 153)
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

    def present(self, state, action_required=None):
        """The view model of a message of the seat (ui/presenter.py): what each control is to show from it.
        What was asked lasts until the window is told otherwise."""
        if action_required:
            self.action_required = action_required
        else:
            action_required = self.action_required
        return self._presenter.feed(
            state, action_required, replay_only=self.replay_only, replaying=self._replay_active,
            replay_done=self._replay_done, me=self.client.my_player_name())

    def update(self, state, action_required=None):
        self._last_state = state
        self.apply(self.present(state, action_required))

    def apply(self, view):
        """Set a view model onto the controls.  What is the window's own is done here and nothing else: what a
        message does not say is left as it was (the tooltip of a move button that shows no move), what has to be
        measured is measured (the name tag, the tokens, the two lines of a switch slot), the pictures are read,
        and each HP bar walks from where it stands to where the view model says -- a Pokémon that has just
        fainted keeps its place until its bar has run out (``fainted``, ``changed``)."""
        ro = self.replay_only

        Round = view['round']
        self._last_round = Round
        self.round_label.setText('Round ' + str(Round))

        # the same field-wide list the condition panel shows, for hovering the badge
        self.round_label.setToolTip(view['round_tip'])
        for row, tokens in zip((self.cond_field, self.cond_my, self.cond_foe), view['cond']):
            self._set_cond_row(row, tokens)

        # show pivots
        my = view['my']
        my_field_key = my['field']
        if my['changed']:
            self._my_ko_cleared = False
        my_faint_edge = my['fainted']
        anim_my_running = self._hp_anim_my is not None
        show_my_pivot = bool(
            my_field_key
            and (
                my['alive']
                or (not self._my_ko_cleared and (my_faint_edge or anim_my_running))
            )
        )

        if show_my_pivot:
            self.z_mask = view['masks']['z']
            self.move_mask = view['masks']['move']

            self.chg_pivot_signal.emit(True, my['sprite'])
            self.myPivot.setToolTip(my['tip'])
            _apply_field_caption_label(self.myPivotCaption, my['caption'])
            self.myPivotMaxHP.setStyleSheet(_hp_track_style_active())
            # a fainting Pokémon keeps its sprite until the HP bar runs out, but has nothing left to show
            _set_pivot_badges(self.myPivotBadges, my['badges'] if my['alive'] else None)

            if my['alive']:
                self._update_pivot_hp_bar(
                    'my', self.myPivotMaxHP, self.myPivotHP, my['hp'], my['changed']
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
            self._my_ko_pending = None          # the side is gone: nothing is owed any more
            self.z_mask = [False for _ in range(4)]
            self.chg_pivot_signal.emit(True, 'none')
            self.myPivotMaxHP.setText('')
            self.myPivotPct.setText('')
            _apply_field_caption_label(self.myPivotCaption, None)
            _set_pivot_badges(self.myPivotBadges, None)
            self.myPivot.setToolTip('')
            self.myPivotHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.myPivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.myPivotPct.setStyleSheet("background-color: transparent; border: none;")

        foe = view['foe']
        foe_field_key = foe['field']
        if foe['changed']:
            self._foe_ko_cleared = False
        foe_faint_edge = foe['fainted']
        anim_foe_running = self._hp_anim_foe is not None
        show_foe_pivot = bool(
            foe_field_key
            and (
                foe['alive']
                or (not self._foe_ko_cleared and (foe_faint_edge or anim_foe_running))
            )
        )

        if show_foe_pivot:
            self.chg_pivot_signal.emit(False, foe['sprite'])
            self.foePivot.setToolTip(foe['tip'])
            _apply_field_caption_label(self.foePivotCaption, foe['caption'])
            self.foePivotMaxHP.setStyleSheet(_hp_track_style_active())
            _set_pivot_badges(self.foePivotBadges, foe['badges'] if foe['alive'] else None)

            if foe['alive']:
                self._update_pivot_hp_bar(
                    'foe', self.foePivotMaxHP, self.foePivotHP, foe['hp'], foe['changed']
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
            self._foe_ko_pending = None         # the side is gone: nothing is owed any more
            self.chg_pivot_signal.emit(False, 'none')
            self.foePivot.setToolTip('')
            self.foePivotMaxHP.setText('')
            self.foePivotPct.setText('')
            _apply_field_caption_label(self.foePivotCaption, None)
            _set_pivot_badges(self.foePivotBadges, None)
            self.foePivotHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.foePivotMaxHP.setStyleSheet(_QSS_HP_HIDDEN)
            self.foePivotPct.setStyleSheet("background-color: transparent; border: none;")

        # a live message says how the battle stands; one that is replayed does not touch what the battle said
        if view['buttons'] is not None and not ro:
            flags = view['flags']
            self._battle_started = flags['started']
            self._battle_over = flags['over']
            self._last_loser = flags['loser']
            self._replay_done = False
            self._battle_aborted = flags['aborted']
        # the inputs stay locked once the battle is over, or was stopped before a result
        ended = view['ended']

        my_pivot_alive = my['alive']

        # show my moves
        for i, move in enumerate(view['moves']):
            self.setBold(self.moves[i], False)
            self.moves[i].setText(move['text'])
            self.moves[i].set_info(move['info'])          # the card's smaller line: the type and the category
            if move['tip'] is not None:
                self.moves[i].setToolTip(move['tip'])
            self.moves[i].set_look('typed' if move['colour'] else 'idle', move['colour'])
            if not ro:
                self._move_colors[i] = move['colour']
            if move['enabled'] is not None:
                self.moves[i].setEnabled(move['enabled'])

        # The powers can be used while a move is asked and the one on the field can take it.  (While the turn
        # is being played -- a state comes with every beat and nothing is asked -- they stay grey, as the moves
        # stay disabled; they used to come back enabled between the beats, which nobody saw in a tick box and
        # is plain in a button that turns blue.)
        self._set_power(self.mega, False, view['powers']['mega'])
        self._set_power(self.z_move, False, view['powers']['z'])
        # The stone the one on the field holds is the mark of the powers it can be given (_power_stone): a
        # Mega Stone that of Mega, a Z-Crystal that of Z-Move.
        self._power_stone(self.mega, view['my']['item'])
        self._power_stone(self.z_move, view['my']['item'])
        self._sync_powers(my['alive'] and my_field_key is not None, view['masks'])

        for pkm_switch, slot in zip(self.pkm_switch, view['switch']):
            pkm_switch.setEnabled(slot['enabled'])
            pkm_switch.setToolTip(slot['tip'])
            pkm_switch.set_card(slot['hp'], slot['colour'], slot['faint'], my['alive'] and slot['on_field'],
                                slot['status'], slot['lock'])
            icon = team_art.mini_icon(slot['name'])
            pkm_switch.setIcon(QIcon(icon) if icon is not None else QIcon())

        if my_pivot_alive and not ended:
            self.pkm_switch[my_field_key[0]].setEnabled(False)

        buttons = view['buttons']            # None while a replay is on: its lock stays as it is
        if buttons is not None:
            if ended:
                self.disable_buttons()
                self.rematch_button.setEnabled(buttons['rematch'])
                # Replay can be used where there is one to show
                self.replay_button.setEnabled(buttons['replay'] and bool(self._replay_snapshots))
            else:
                self.rematch_button.setEnabled(buttons['rematch'])
                self.replay_button.setEnabled(buttons['replay'])
            # Forfeit must stay available for the whole battle (incl. online rematch
            # where we never call flush_ui); it is not at the end of a battle.
            self.surrender_button.setEnabled(buttons['surrender'])

        # show my mini teams
        for i, one in enumerate(view['team']):
            self.setBold(self.pkm_switch[i], False)
            _set_switch_slot_text(self.pkm_switch[i], one['name'], one['hp_line'])
            pixmap = QPixmap(_mini_sprite(one['name'], one['picture']))
            if one['faint']:
                pixmap = self.get_faint_pkm_mini(pixmap)
            self.mypkm_mini[i].setPixmap(pixmap)
            self.mypkm_mini[i].setScaledContents(True)
            self.mypkm_mini[i].setToolTip(one['tip'])

        # show foe mini team
        for i, one in enumerate(view['foe_team']):
            pixmap = QPixmap(_mini_sprite(None, one['picture']))
            if one['faint']:
                pixmap = self.get_faint_pkm_mini(pixmap)
            self.foepkm_mini[i].setPixmap(pixmap)
            self.foepkm_mini[i].setScaledContents(True)
            self.foepkm_mini[i].setToolTip(one['tip'])

        if self._replay_active:
            self._apply_replay_playback_lock()
        self._sync_cond()
        self._fx_layout()
        self._refresh_prompt()
        self._sync_menu()

    # return the pixmap of faint pkm 
    def get_faint_pkm_mini(self, pixmap, opacity=75):
        pMap = pixmap
        temp = QPixmap(pMap.size())
        temp.fill(Qt.transparent)
        p = QPainter(temp)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawPixmap(0, 0, pMap)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        p.fillRect(temp.rect(), QColor(0, 0, 0, opacity))  # 根据QColor中第四个参数设置透明度，0～255
        p.end()
        pMap = temp  # 获得有透明度的图片
        return pMap

    def _append_battle_log_line(self, log):
        reading, blocks = self._log_reading, self.log.document().blockCount()
        self._log_bar_at = self.log.verticalScrollBar().value()
        m = _BATTLE_LOG_ROUND_LINE.match(log)
        if not m:
            self.log.append(log)
            self._log_follow(self.log.document().blockCount() - blocks, reading)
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
        self._log_round = n                 # the head of the log says the round the log is in
        self._refresh_log_head()
        self._log_follow(1, reading)              # a round's divider is one line, as the page's paragraph of it

    LOG_END_SLACK = 8                 # the log's frame under its last line: its padding (6) and its border

    def _log_at_end(self):
        """Whether the log is scrolled to its end: within its own frame under the last line of it (moving the cursor to
        the end brings that line's bottom into view, not the padding and the border under it)."""
        bar = self.log.verticalScrollBar()
        return bar.maximum() - bar.value() <= self.LOG_END_SLACK

    def _log_follow(self, added, reading):
        """``added`` lines came to the log: it goes to its end -- unless its reader is back in the history (``reading``:
        they scrolled up to read what is there): then it stays where they put it, and the pill over its bottom edge
        counts the lines they have not seen and goes to the end when pressed (the page's battle.js _log_follow).  Until
        the redesign of 2026-12-12 it went to its end after every message, and the history could not be read while the
        battle went on."""
        if not reading:
            self._log_to_end()
            return
        self._log_new += added
        self.log.verticalScrollBar().setValue(self._log_bar_at)       # what the insertion may have moved
        self.log_new.setText((self.labels.get('log_new') or '{n}').replace('{n}', str(self._log_new))
                             + ' · ' + self.labels.get('log_jump', ''))
        width = QFontMetrics(self.log_new.font()).horizontalAdvance(self.log_new.text()) + 28
        self.log_new.setFixedSize(width, 26)
        self.log_new.move(LOG[0] + (LOG[2] - width) // 2, LOG[1] + LOG[3] - 26 - 12)
        self.log_new.show()
        self.log_new.raise_()

    def _log_moved(self, _value=None):
        """The log's scroll bar moved (its value changed): the reader is back in the history, or at its end again -- then
        the log follows the battle from here and the pill goes."""
        self._log_reading = not self._log_at_end()
        if not self._log_reading:
            self._log_pill_away()

    def _log_range_changed(self, _low, _high):
        """The log grew or was cleared.  Cleared, the reader is at its end (there is nothing else): the log follows
        again.  Grown, where the reader is says the bar's value, which did not change."""
        if self._log_at_end():
            self._log_moved()

    def _log_pill_away(self):
        self._log_new = 0
        self.log_new.hide()

    def _log_to_end(self, *_):
        """The log to its end, which it follows from here (the pill was pressed, or a line came and nobody is back in
        the history)."""
        self._log_pill_away()
        self.log.moveCursor(QTextCursor.End)
        bar = self.log.verticalScrollBar()
        bar.setValue(bar.maximum())            # the end itself, the frame under the last line included (the page's does)
        self._log_reading = False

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
            reading, blocks = self._log_reading, self.log.document().blockCount()
            self._log_bar_at = self.log.verticalScrollBar().value()
            self.log.append(f'Server: {msg}')
            self._log_follow(self.log.document().blockCount() - blocks, reading)

    # the type of the action a clicked move is: Mega or Z-Move while that button is pressed, else a common move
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
                self.moves[item].set_look('chosen', rgb)
            else:
                self.setBold(self.moves[item], True)
        self.disable_buttons()
        self.action_required = None
        self._refresh_prompt()
        print('action',action_type,item)
        self.client.send_action(action_type, item)


def run():
    QApplication(sys.argv)


if __name__ == '__main__':
    run()
