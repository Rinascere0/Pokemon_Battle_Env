#!/usr/bin/env python
"""What each client's battle window shows over a seat's recorded stream, control by control.

The streams are those of ``tools/equivalence.py ui --corpus``: per sample and seat a file of one JSON object a
line -- ``{"msg": {state, log, action_required}}`` what the game sent the seat, ``{"sent": {"type", "item"}}`` what
the client answered, ``{"forfeit": true}``, ``{"rematch": true}`` and ``{"offline": true}`` (the line was lost; the
message after it is what the server sends again on the client's return).  Every event is given to the real window
of one client and, once the window has settled, each control is written as one line.  The same stream given before
and after a change is compared line by line, and so are the two clients (``compare``): what a user sees is the
same when the dumps are.

    python tools/ui_dump.py qt      <stream.jsonl.gz> <out.jsonl> --mode online|offline --name <player> [--shots DIR]
                                    [--speed 1|2|4]
    python tools/ui_dump.py web     <stream.jsonl.gz> <out.jsonl> --mode online|offline --name <player> [--shots DIR]
                                    [--speed 1|2|4]
    python tools/ui_dump.py compare <a.jsonl | a directory> <b.jsonl | a directory>
                                    [--skip /path,phase:/path,...] [--no-beats] [--examples N] [--verbose]
    python tools/ui_dump.py run     <corpus directory> <out directory> [--port N] [--only qt|web] [--no-shots]
                                    [--no-compare] [--skip ...] [--no-beats] [--examples N] [--speed 1|2|4]
                                    [--fontconfig fonts.conf]

``qt`` is the window of its own of the desktop client (``Client_UI`` in its frame, ui/battle_widgets.py; the menu
of the battle stands in its toolbar since 2026-12-12) on an offscreen Qt.  ``web`` is the page in a headless Chromium, served by the web server of
this tree at ``POKE_WEB`` (``run`` starts one on a free port).  A window is opened over a client that stands in for
``app.desktop.Client`` (``PBE.Client`` on the page) and does nothing: what the window is told comes from the stream,
the way the real client tells it -- a message as the text the server writes to the socket, through the client's
signal; an answer the way the buttons give it (the Mega or the Z box is ticked first, then ``send_action``); the
Forfeit and the Rematch button through their slots with the question and the set-up dialog answered at once; a line
that is lost through what the client's socket tells its window.  Since batch 4h of the refactor (2026-12-10) the
page works nothing out from a state: its server sends the view model of the window with each message.  So a message
of the stream is given, before it is fed to the page, what the server's channel gives it (``app/web_server.py``
``PageView``: ``view``, ``prompts`` and the ``cues`` of a beat), by the same code; and the channel's memory of what
the page was asked is kept for it too (``answered`` at an answer, ``reset`` at another battle and at a line lost).

A line of a dump says which event it is of the stream (``i``) and of what kind (``phase``): ``initial`` (a window
opened online, before the first message), ``msg``, ``beat`` (a message that a window animating the battle plays: the
corpora made with ``tools/equivalence.py ui --animate``), ``sent``, ``forfeit``, ``rematch``, ``offline``.

What a dump holds (``dump`` of a line): the four move buttons and the six switch slots (text, enabled, tooltip, look);
the two powers Mega and Z-Move (ticked, enabled, tooltip, the picture on the button); the four buttons of the menu;
the three icons of the animations; the round, the prompt, the two Pokémon on the field (picture, name tag, badges,
HP bar), the three rows of conditions, the log, the replay and the flags of the battle.  A control that is hidden
has no position and no width (``null``): where it stands is compared only while it is on show.  ``compare`` counts
``null`` and ``NaN`` against any number as a difference.  What differs between the two clients by design or by
the machine (``--skip``) is left out: a path everywhere, or ``phase:/path`` in the records of that phase only.
``--speed`` is how fast a window that animates the battle plays a beat; the baselines are taken at 1.
"""
import argparse
import glob
import gzip
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOOK = os.path.join(HERE, 'ui_dump_hook.js')
ASKS = (1, 2, 4)                          # what action_required is when the seat is asked for a move or a switch
NAMES = {0: 'Satoshi', 1: 'BJK'}          # a seat's name, as the samples of the tool give them
TOLERENCE = 0.011                         # numbers nearer than this are one number (a width or a size read twice)

# Runs before any script of the page (an init script of the browser): takes hold of the ``start`` the app hands the
# lobby (web/app.js: PBE.lobby.open({... start: start ...})), by which the hook opens a window the way the lobby does.
INIT = r"""
(function () {
  'use strict';
  var pbe = null;
  // the lobby's open, wrapped when it is read: web/lobby.js fills its lobby object after it is assigned (L.open = open)
  function wrap(fn) {
    if (typeof fn !== 'function' || fn.__uiDump) return fn;
    var wrapped = function (options) {
      if (options && typeof options.start === 'function') window.__UI_DUMP_START = options.start;
      return fn.apply(this, arguments);
    };
    wrapped.__uiDump = true;
    return wrapped;
  }
  function take(lobby) {
    if (!lobby || lobby.__uiDump) return;
    lobby.__uiDump = true;
    var open = lobby.open;
    Object.defineProperty(lobby, 'open', {
      configurable: true, enumerable: true,
      get: function () { return wrap(open); },
      set: function (given) { open = given; }
    });
  }
  function watch(value) {
    var lobby = value.lobby;
    Object.defineProperty(value, 'lobby', {
      configurable: true, enumerable: true,
      get: function () { return lobby; },
      set: function (given) { lobby = given; take(given); }
    });
    take(lobby);
  }
  Object.defineProperty(window, 'PBE', {
    configurable: true, enumerable: true,
    get: function () { return pbe; },
    set: function (value) {
      pbe = value;
      if (value && typeof value === 'object' && !value.__uiDumpPbe) { value.__uiDumpPbe = true; watch(value); }
    }
  });
})();
"""


def _opener(path):
    return gzip.open if path.endswith('.gz') else open


def read_stream(path):
    """The events of a seat's stream, as the tool wrote them."""
    with _opener(path)(path, 'rt', encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def runs_for(corpus):
    """(stream, mode, name, run) of every run over a corpus: each stream online; the stream of seat 1 also against
    the computer, except the two samples of a line that is lost, which has no meaning off the network."""
    runs = []
    for path in sorted(glob.glob(os.path.join(corpus, '*.jsonl')) + glob.glob(os.path.join(corpus, '*.jsonl.gz'))):
        stem = os.path.basename(path).split('.jsonl')[0]          # <sample>.seat<N>
        sample, seat = stem.split('.seat')[0], int(stem.split('.seat')[1])
        offline = seat == 1 and not sample.startswith('reconnect_')
        for mode in (['online', 'offline'] if offline else ['online']):
            runs.append((path, mode, NAMES[seat], '%s.%s' % (stem, mode)))
    return runs


# ---- comparing ------------------------------------------------------------------------------------------------


def _nan(value):
    return isinstance(value, float) and math.isnan(value)


def differs(a, b):
    """Whether two values are not the same thing shown.  Two numbers within TOLERENCE are one number; ``null`` (a
    control that is hidden, and so stands nowhere) and a value that is no number (``NaN``) differ from everything
    but each other."""
    if a is None or b is None or _nan(a) or _nan(b):
        return (a is None) != (b is None) or (_nan(a)) != (_nan(b))
    a_bool, b_bool = isinstance(a, bool), isinstance(b, bool)
    if a_bool or b_bool:                    # a ticked box is not the number 1 it equals in Python
        return a_bool != b_bool or a != b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) > TOLERENCE
    return a != b


_MISSING = object()                    # a key one dump has and the other has not


def diff(a, b, path='', out=None):
    """Every leaf where two dumps are not the same thing shown: (path, a's value, b's value).  A key that
    one dump has and the other has not is one, whatever its value."""
    out = [] if out is None else out
    if a is _MISSING or b is _MISSING:
        out.append((path, None if a is _MISSING else a, None if b is _MISSING else b))
    elif isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b), key=str):
            diff(a.get(key, _MISSING), b.get(key, _MISSING), path + '/' + str(key), out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append((path + '/len', len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, '%s/%d' % (path, i), out)
    elif differs(a, b):
        out.append((path, a, b))
    return out


def load_dumps(path):
    """The dumps of a file: {(i, phase): dump} and their order."""
    rows, order = {}, []
    with _opener(path)(path, 'rt', encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            key = (row['i'], row['phase'])
            if key in rows:
                raise ValueError('%s: the event %r is dumped twice' % (path, key))
            rows[key] = row['dump']
            order.append(key)
    return rows, order


def short(path, a, b):
    """The two values around their first difference (long texts are cut to it)."""
    if not (isinstance(a, str) and isinstance(b, str)):
        return '%s %r | %r' % (path, a, b)
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    head = a[max(0, i - 24):i]
    return '%s …%s[%s | %s]…' % (path, head, a[i:i + 70].replace('\n', '⏎'), b[i:i + 70].replace('\n', '⏎'))


def under(path, prefixes):
    return any(path == p or path.startswith(p + '/') for p in prefixes)


def _skips(skip):
    """``(everywhere, {phase: paths})``: what is left out of a comparison.  ``/path`` is left out in the records of
    every phase, ``phase:/path`` in those of that phase only (``initial:/prompt``: what a window opened online shows
    as its prompt before its first message)."""
    everywhere, phases = [], {}
    for entry in skip:
        phase, colon, path = entry.partition(':')
        if colon and path.startswith('/'):
            phases.setdefault(phase, []).append(path)
        else:
            everywhere.append(entry)
    return everywhere, phases


def compare_files(path_a, path_b, skip=(), examples=2, no_beats=False):
    """Compare two dump files.  Returns (lines of the report, number of records compared, number differing
    somewhere outside ``skip``, {path: count}, a reason when the files cannot be compared or None).

    ``skip``: the fields left out (``_skips``).  ``no_beats``: the records of a beat are left out (said how many).
    With the animations on the page is brought up to date by the closing lines of a beat (the HP an end of turn
    takes, the status they leave) and the desktop is not until the message after it (PENDING_ISSUES.md): between
    two asks the two are not next to each other there, where the battle waits they are."""
    everywhere, phases = _skips(skip)
    rows_a, order_a = load_dumps(path_a)
    rows_b, order_b = load_dumps(path_b)
    lines = []
    if order_a != order_b:
        only_a = [k for k in order_a if k not in rows_b][:8]
        only_b = [k for k in order_b if k not in rows_a][:8]
        lines.append('the events are not the same: %d and %d; only in the first: %s; only in the second: %s' % (
            len(order_a), len(order_b), only_a, only_b))
    if no_beats:
        beats = sum(1 for key in order_a if key[1] == 'beat')
        order_a = [key for key in order_a if key[1] != 'beat']
        order_b = [key for key in order_b if key[1] != 'beat']
        if beats:
            lines.append('records of a beat left out: %d' % beats)
    by_path = {}
    for key in order_a:
        if key not in rows_b:
            continue
        left_out = phases.get(key[1], ())
        for path, x, y in diff(rows_a[key], rows_b[key]):
            if not (under(path, everywhere) or under(path, left_out)):
                by_path.setdefault(path, []).append((key, x, y))
    bad_records = len({k for rows in by_path.values() for k, _, _ in rows})
    lines.append('records compared: %d, differing: %d' % (len(set(order_a) & set(order_b)), bad_records))
    for path, rows in by_path.items():
        lines.append('%s  (%d)' % (path, len(rows)))
        for key, x, y in rows[:examples]:
            lines.append('    %s %s  %s' % (key[0], key[1], short(path, x, y)))
    lines.append('by field: %s' % {p: len(rows) for p, rows in by_path.items()})
    return lines, len(set(order_a) & set(order_b)), bad_records, {p: len(rows) for p, rows in by_path.items()}, (
        None if order_a == order_b else 'the events are not the same')


def _files(where):
    if os.path.isdir(where):
        return {os.path.basename(p): p for p in glob.glob(os.path.join(where, '*.jsonl'))}
    return {os.path.basename(where): where}


def cmd_compare(args):
    a, b = _files(args.a), _files(args.b)
    if not a or not b:
        print('no dump file under %s or %s' % (args.a, args.b))
        return 2
    skip = [p for p in (args.skip or '').split(',') if p]
    out, files_differing, bad, total, fields = [], 0, 0, 0, {}
    cannot, left_out = [], 0
    no_beats = bool(getattr(args, 'no_beats', False))
    for name in sorted(set(a) & set(b)):
        lines, records, bad_records, by_field, reason = compare_files(a[name], b[name], skip, args.examples, no_beats)
        total += records
        bad += bad_records
        left_out += sum(int(line.split(':')[-1]) for line in lines if line.startswith('records of a beat left out'))
        for path, count in by_field.items():
            fields[path] = fields.get(path, 0) + count
        if bad_records:
            files_differing += 1
        if reason:
            cannot.append((name, reason))
        out.append('== %s' % name)
        out += lines
    only = [n for n in sorted(set(a) ^ set(b))]
    head = ['files: %d compared, %d differ somewhere outside the skipped paths%s' % (
        len(set(a) & set(b)), files_differing, '' if not only else '; only on one side: %s' % only[:8])]
    if no_beats and left_out:
        head.append('records of a beat left out: %d' % left_out)
    if len(a) == 1 and len(b) == 1:
        out = [line for line in out if not line.startswith('== ')]
    print('\n'.join(head + (out if args.verbose or len(set(a) & set(b)) == 1 else [])))
    print('records compared: %d, differing: %d' % (total, bad))
    print('by field: %s' % dict(sorted(fields.items(), key=lambda item: -item[1])))
    for name, reason in cannot:
        print('NOT COMPARED %s: %s' % (name, reason))
    return 2 if cannot or only else (1 if bad else 0)


# ---- the desktop window ---------------------------------------------------------------------------------------


def cmd_qt(args, scratch):
    import contextlib
    import io
    import re
    from unittest.mock import patch

    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ.setdefault('QT_FONT_DPI', '96')
    os.environ.setdefault('XDG_CONFIG_HOME', os.path.join(scratch, 'config'))    # the defaults; nothing of the user's is read or written
    os.environ.setdefault('XDG_RUNTIME_DIR', os.path.join(scratch, 'runtime'))
    os.chdir(scratch)                                     # the window writes log.txt and its replays where it runs
    sys.path.insert(0, ROOT)

    from PyQt5.QtCore import QObject, pyqtSignal
    from PyQt5.QtGui import QTextDocument, QFont
    from PyQt5.QtNetwork import QTcpSocket
    from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox
    app = QApplication([])
    app.setFont(QFont('Liberation Sans', 9))             # stands in for Segoe UI
    for win, sub in (('Cascadia Mono', 'Liberation Mono'), ('JetBrains Mono', 'Liberation Mono'),
                     ('Consolas', 'Liberation Mono'), ('Segoe UI', 'Liberation Sans'),
                     ('Bahnschrift', 'Liberation Sans'), ('Trebuchet MS', 'Liberation Sans'),
                     ('Candara', 'Liberation Sans')):
        QFont.insertSubstitution(win, sub)


    from engine.ids import ActionType

    from ui import battle_window as client_ui
    from ui.battle_window import Client_UI
    from ui import styles as ui_styles
    from ui.dialogs.team_selection import BattleSetup, TeamChoice
    def replays_dir():                       # what the window saves goes with the run, not into the tree
        path = os.path.join(scratch, 'replays')
        os.makedirs(path, exist_ok=True)
        return path
    client_ui._replays_dir = replays_dir

    # A message box would wait for a click that never comes: it is written to the run's log instead, and the
    # run says so at its end (exit 3) -- what the window wanted to say is not lost, and nothing hangs.
    dialogs = []

    def said(kind):
        def show(parent, title, text, *rest, **keywords):
            dialogs.append([kind, title, str(text)])
            print('MESSAGE BOX %s %s: %s' % (kind, title, text), file=sys.stderr)
            return QMessageBox.Ok
        return staticmethod(show)
    for kind in ('warning', 'critical', 'information'):
        setattr(QMessageBox, kind, said(kind))
    class Signals(QObject):
        new_message = pyqtSignal(object)      # the message itself, as ClientSignals of app/desktop.py
        status_updated = pyqtSignal(str)

    class Client(object):
        """Stands in for app.desktop.Client: no game and no network; what the window writes to it is kept."""

        def __init__(self, name):
            self.signals = Signals()
            self.socket = QTcpSocket()
            self.my_name = name
            self.sent = []

        def set_ui(self, ui):
            self.ui = ui

        def my_player_name(self):
            return self.my_name

        def watch(self, on):
            pass

        def presented(self):
            pass

        def window_gone(self):
            pass

        def set_pending_team_choice(self, choice):
            pass

        def apply_team_choice_to_player(self, choice):
            pass

        def request_rematch_online(self):
            pass

        def connect_to_server(self, *args):
            pass

        def disconnect_from_server(self):
            pass

        def start_local_battle(self, *args, **kwargs):
            pass

        def request_surrender(self):
            pass

        def send_action(self, action_type, item):
            self.sent.append([action_type, item])

    class TeamDialog(object):
        """Stands in for the set-up dialog the Rematch button opens: accepted at once with a random team."""

        def __init__(self, parent=None, **kwargs):
            pass

        def exec_(self):
            return QDialog.Accepted

        def get_setup(self):
            return BattleSetup(team=TeamChoice(mode='random'), ai_level=None)

    def plain(text):
        """A rich text as its plain words: on one line, no-break spaces as common ones, and one space between
        two words however much room the tags leave there (the page leaves more between two tags than the
        desktop: where they stand is compared by the numbers, not by the text)."""
        doc = QTextDocument()
        doc.setHtml(text)
        return ' '.join(doc.toPlainText().split())

    def rgb_in(text):
        m = re.search(r'rgba?\(([^)]*)\)', text)
        return ','.join(x.strip() for x in m.group(1).split(',')[:3]) if m else None

    def bg_of(css):
        m = re.search(r'background-color:\s*rgba?\(([^)]*)\)', css)
        return ','.join(x.strip() for x in m.group(1).split(',')[:3]) if m else None

    def move_look(btn):
        if hasattr(btn, 'look'):               # a move card (ui/battle_widgets.py MoveCard): idle, typed:r,g,b, chosen:r,g,b
            return btn.look()
        css = btn.styleSheet()
        if 'border: 2px' in css:
            return 'chosen:' + bg_of(css)
        if 'font-weight: 600' in css:
            return 'typed:' + bg_of(css)
        return 'idle'

    def slot_look(btn):
        if hasattr(btn, 'colour'):             # a team card (ui/battle_widgets.py TeamCard): the colour of its HP bar
            return btn.colour()
        css = btn.styleSheet()
        m = re.search(r'QPushButton \{[^}]*?(?<![\w-])color:\s*(rgba?\([^)]*\))', css)
        return rgb_in(m.group(1)) if m else None

    def power(button):
        """A power's button: ticked, enabled, its tooltip and the picture on it -- the stone the Pokémon on the
        field holds where the assets carry one (powers/<power>/<stone>.png), else the power's own mark, else its
        name where the assets have neither."""
        key = button._power_stone
        stone = '%s/%s.png' % (button._power_file[:-4], key) if key else None
        assets = os.path.join(client_ui.assets_root, 'powers')
        word = button.property('noMark')
        return {'checked': button.isChecked(), 'enabled': button.isEnabled(), 'tip': button.toolTip(),
                'pic': 'word:' + button.text() if word else (stone if stone and os.path.isfile(os.path.join(assets, stone))
                                                             else button._power_file),
                'loaded': None if word else not button.icon().isNull()}

    def dump(ui):
        d = {}
        d['moves'] = [{'text': m.text(), 'enabled': m.isEnabled(), 'tip': m.toolTip(), 'look': move_look(m)}
                      for m in ui.moves]
        d['switch'] = [{'text': p.text(), 'enabled': p.isEnabled(), 'tip': p.toolTip(), 'color': slot_look(p),
                        'bold': p.font().bold()} for p in ui.pkm_switch]
        d['mega'] = power(ui.mega)
        d['z'] = power(ui.z_move)
        d['buttons'] = {name: [b.text(), b.isEnabled(), not b.isHidden()]
                        for name, b in (('connect', ui.connect_button), ('surrender', ui.surrender_button),
                                        ('rematch', ui.rematch_button), ('replay', ui.replay_button))}
        fx = ui.fx
        if fx is not None and fx.anim_box is not None:
            d['icons'] = {'animate': [fx.anim_box.isChecked(), fx.anim_box.isEnabled(), not fx.anim_box.isHidden()],
                          'sound': [fx.sound_box.isChecked(), fx.sound_box.isEnabled(), not fx.sound_box.isHidden()],
                          'speed': [fx.speed, fx.speed_box.isEnabled(), not fx.speed_box.isHidden(), fx.speed_box.toolTip()],
                          'toggles': not fx.anim_box.isHidden()}
        else:
            d['icons'] = None
        d['round'] = [ui.round_label.text(), ui.round_label.toolTip()]
        pl = ui.prompt_label
        d['prompt'] = [pl.text(), not pl.isHidden(), pl.font().pointSizeF()]
        for side, pivot, cap, badges, track, bar, pct in (
                ('my', ui.myPivot, ui.myPivotCaption, ui.myPivotBadges, ui.myPivotMaxHP, ui.myPivotHP, ui.myPivotPct),
                ('foe', ui.foePivot, ui.foePivotCaption, ui.foePivotBadges, ui.foePivotMaxHP, ui.foePivotHP,
                 ui.foePivotPct)):
            movie = pivot.movie()
            shown = not badges.isHidden()
            active = track.styleSheet() == ui_styles._hp_track_style_active()
            d[side] = {
                'movie': os.path.basename(movie.fileName()), 'running': movie.isValid() and movie.frameCount() > 0,
                'tip': pivot.toolTip(),
                # the name tag is in two parts: the name at its left, the gender and the level at its right
                'caption': [plain(cap.text()), plain(cap._rest.text()), cap.toolTip()],
                # where the row of badges stands and how wide it is: only while it is on show
                'badges': [shown, plain(badges.text()), badges.toolTip(), badges.x() if shown else None,
                           badges.width() if shown else None],
                'track': active,
                'hp_w': bar.width(),
                'hp_rgb': rgb_in(bar.styleSheet()) if active else None,
                'pct': pct.text(),
            }
        d['cond'] = [[plain(row.text()), row.toolTip()] for row in (ui.cond_field, ui.cond_my, ui.cond_foe)]
        text = re.sub(r'\[Status\] Replay saved: .*', '[Status] Replay saved: <path>', ui.log.toPlainText())
        d['log'] = text
        d['snapshots'] = len(ui._replay_snapshots)
        d['replay_index'] = ui._replay_index
        d['replay_active'] = ui._replay_active
        d['flags'] = [ui._battle_started, ui._battle_over, ui._battle_aborted, ui._replay_active, ui._replay_done,
                      ui.action_required]
        return d

    def settle(ui, limit=10.0):
        """Until the window has shown all it was given: no HP bar is moving and no beat is being played."""
        end = time.time() + limit
        while time.time() < end:
            app.processEvents()
            playing = None if ui.fx is None else getattr(ui.fx, 'playing', None)
            if ui._hp_anim_my is None and ui._hp_anim_foe is None and playing is None:
                for _ in range(5):                        # once more for what was queued (a picture, a running GIF)
                    app.processEvents()
                return True
            time.sleep(0.01)
        return False

    events = read_stream(args.stream)
    client = Client(args.name)
    with contextlib.redirect_stdout(io.StringIO()):
        ui = Client_UI(client, 1 if args.mode == 'offline' else 0, online=(args.mode == 'online'), ask_setup=False)
        client.socket.disconnected.connect(ui.onDisconnect)       # as Client.set_ui wires it
        if args.speed and ui.fx is not None:
            ui.fx.set_speed(args.speed)
        settled = settle(ui)

    out_f = open(args.out, 'w', encoding='utf-8')

    def emit(i, phase):
        out_f.write(json.dumps({'i': i, 'phase': phase, 'dump': dump(ui)}, ensure_ascii=False) + '\n')
        out_f.flush()

    def shot(name):
        if args.shots:
            os.makedirs(args.shots, exist_ok=True)
            (ui._frame if getattr(ui, '_frame', None) is not None else ui).grab().save(os.path.join(args.shots, name + '.png'))

    def status(text):
        client.signals.status_updated.emit(text)

    def answer(action):
        """What the buttons do with a click: the Mega or Z box stands as the player left it."""
        if action['type'] == ActionType.Mega:
            ui.mega.setChecked(True)
        elif action['type'] == ActionType.Z_Move:
            ui.z_move.setChecked(True)
            ui.set_zable_move()
        ui.send_action(action['type'], action['item'])

    asks = [i for i, event in enumerate(events) if 'msg' in event and event['msg']['action_required'] in ASKS]
    shot_at = set(asks[:1] + asks[-1:] + [i for i, event in enumerate(events)
                                          if any(k in event for k in ('forfeit', 'rematch', 'offline'))])
    shot_at.add(len(events) - 1)
    stem = os.path.basename(args.stream).split('.jsonl')[0]
    away = False
    with contextlib.redirect_stdout(io.StringIO()):
        if not settled:
            settle(ui)
        if args.mode == 'online':
            emit(-1, 'initial')
        for i, event in enumerate(events):
            if 'msg' in event:
                if away:
                    status('Connected to server!')               # the socket is back: the client has logged in again
                    away = False
                client.signals.new_message.emit(event['msg'])       # the message itself: frames are the server's business (net/protocol.py)
                phase = 'beat' if event['msg'].get('beat') else 'msg'   # a beat: what a window animating the battle plays
            elif 'sent' in event:
                answer(event['sent'])                             # the window writes it: that is what goes into .sent
                phase = 'sent'
            elif 'forfeit' in event:
                with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                    ui.on_surrender_clicked()                     # the player says yes to the question
                phase = 'forfeit'
            elif 'rematch' in event:
                with patch.object(client_ui, 'TeamSelectionDialog', TeamDialog):
                    ui.on_rematch_clicked()                       # a random team, accepted at once
                phase = 'rematch'
            elif 'offline' in event:
                if args.mode != 'online':
                    continue
                status('Disconnected from server!')               # what the client's socket tells its window
                client.socket.disconnected.emit()
                away = True
                phase = 'offline'
            else:
                raise SystemExit('unknown event %r' % list(event))
            if not settle(ui):
                print('the window did not settle after event %d (%s)' % (i, phase), file=sys.stderr)
            emit(i, phase)
            if i in shot_at:
                shot('%s_%s_%04d_%s' % (stem, args.mode, i, phase))
    out_f.close()
    json.dump(client.sent, open(args.out + '.sent', 'w'))
    print('done %d events; mode %s' % (len(events), args.mode))
    if dialogs:
        print('the window wanted %d message box(es), which a player would have had to click away' % len(dialogs),
              file=sys.stderr)
        return 3
    return 0


# ---- the page --------------------------------------------------------------------------------------------------


def cmd_web(args):
    from playwright.sync_api import sync_playwright

    sys.path.insert(0, ROOT)
    from app.web_server import PageView
    view = PageView(args.mode == 'online', args.name)   # what the page's server works out for its window: as the channel
    base = args.base or os.environ.get('POKE_WEB')
    if not base:
        print('web: give --base http://127.0.0.1:<port>/ or set POKE_WEB (run starts a server)', file=sys.stderr)
        return 2
    if not base.endswith('/'):
        base += '/'
    events = read_stream(args.stream)
    hook = open(HOOK, encoding='utf-8').read()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    stem = os.path.basename(args.stream).split('.jsonl')[0]
    logs = []
    unsettled = []

    def until(page, what, limit=20.0):
        """The page's CSP refuses what Playwright's wait_for_function injects: ask the page ourselves."""
        deadline = time.time() + limit
        while not page.evaluate(what):
            if time.time() > deadline:
                raise RuntimeError('the page did not come to %s' % what)
            page.wait_for_timeout(10)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': args.width, 'height': args.height})
        page.on('console', lambda m: logs.append('[%s] %s' % (m.type, m.text)))
        page.on('pageerror', lambda e: logs.append('[pageerror] %s' % e))
        page.on('response', lambda r: logs.append('[http %d] %s' % (r.status, r.url)) if r.status >= 400 else None)
        page.add_init_script(script=INIT)
        # the page's CSP refuses inline scripts (as it should): the hook is served as a file of its own
        page.route(base + '__ui_dump_hook.js',
                   lambda route: route.fulfill(status=200, content_type='application/javascript', body=hook))
        page.goto(base)
        until(page, '!!(window.PBE && PBE.config && PBE.moves && PBE.app && PBE.app.lobby)')
        page.add_script_tag(url=base + '__ui_dump_hook.js')
        until(page, 'typeof window.__UI_DUMP_START === "function"')
        page.evaluate('(function () { return __H.open(%s, %s); })' % (json.dumps(args.mode), json.dumps(args.name)))
        until(page, '!!(PBE.app.ui)')
        if args.speed:
            page.evaluate('__H.speed(%d)' % args.speed)

        out_f = open(args.out, 'w', encoding='utf-8')

        def settle():
            until(page, '__H.idle()')

        def emit(i, phase):
            page.wait_for_timeout(15)
            dump = page.evaluate('__H.dump()')
            out_f.write(json.dumps({'i': i, 'phase': phase, 'dump': dump}, ensure_ascii=False) + '\n')
            out_f.flush()

        def shot(label):
            if args.shots:
                os.makedirs(args.shots, exist_ok=True)
                page.wait_for_timeout(150)
                page.locator('#' + page.evaluate('PBE.app.ui.root.id')).screenshot(
                    path=os.path.join(args.shots, '%s_%s_%s.png' % (stem, args.mode, label)))

        asks = [i for i, event in enumerate(events) if 'msg' in event and event['msg']['action_required'] in ASKS]
        shot_at = set(asks[:1] + asks[-1:] + [i for i, event in enumerate(events)
                                              if any(k in event for k in ('forfeit', 'rematch', 'offline'))])
        shot_at.add(len(events) - 1)
        settle()
        if args.mode == 'online':
            emit(-1, 'initial')
        away = False
        for i, event in enumerate(events):
            if 'msg' in event:
                if away:
                    page.evaluate('__H.status(%s)' % json.dumps('Connected to server!'))   # logged in again
                    away = False
                page.evaluate('__H.feed(%s)' % json.dumps(view.message(event['msg'])))
                phase = 'beat' if event['msg'].get('beat') else 'msg'
            elif 'sent' in event:
                view.answered()                    # the page's action reaches the server's channel
                page.evaluate('__H.sent(%d, %d)' % (event['sent']['type'], event['sent']['item']))
                phase = 'sent'
            elif 'forfeit' in event:
                page.evaluate('__H.forfeit()')
                phase = 'forfeit'
            elif 'rematch' in event:
                view.reset()                       # another battle: the page's start, the hello of the game server
                page.evaluate('__H.rematch()')
                phase = 'rematch'
            elif 'offline' in event:
                if args.mode != 'online':
                    continue
                view.reset()                       # the page comes back as a link of its own, asked for nothing
                page.evaluate('__H.offline()')
                away = True
                phase = 'offline'
            else:
                raise SystemExit('unknown event %r' % list(event))
            try:
                settle()
            except RuntimeError:
                unsettled.append((i, phase))
            emit(i, phase)
            if i in shot_at:
                shot('%04d_%s' % (i, phase))
        out_f.close()
        json.dump(page.evaluate('__H.actions()'), open(args.out + '.sent', 'w'))
        browser.close()
    for line in logs:
        print(line[:400])
    if unsettled:
        print('the page did not settle after events %s' % unsettled[:8], file=sys.stderr)
    print('done %d events; mode %s' % (len(events), args.mode))
    return 0


# ---- every run over a corpus -----------------------------------------------------------------------------------


def check_sent(stream, sent_path):
    """``None`` when the window wrote what the stream has its seat write, in order; else a line saying how not."""
    want = [[event['sent']['type'], event['sent']['item']] for event in read_stream(stream) if 'sent' in event]
    try:
        with open(sent_path, encoding='utf-8') as handle:
            got = json.load(handle)
    except (OSError, ValueError):
        got = None
    return None if got == want else 'the window wrote %r; the stream has %r' % (got, want)


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def cmd_run(args):
    import shutil
    import tempfile

    out = os.path.abspath(args.out)
    runs = runs_for(os.path.abspath(args.corpus))
    if not runs:
        print('no stream under %s' % args.corpus, file=sys.stderr)
        return 2
    for part in ('log', 'shots'):
        os.makedirs(os.path.join(out, part), exist_ok=True)
    env = dict(os.environ)
    if args.fontconfig:
        env['FONTCONFIG_FILE'] = os.path.abspath(args.fontconfig)
    me = os.path.abspath(__file__)
    runs_txt = open(os.path.join(out, 'RUNS.txt'), 'w', encoding='utf-8')
    results = {'qt': [], 'web': []}

    def go(side, stream, run, mode, name, extra_env):
        target = os.path.join(out, side, run + '.jsonl')
        os.makedirs(os.path.dirname(target), exist_ok=True)
        cmd = [sys.executable, '-W', 'ignore', me, side, stream, target, '--mode', mode, '--name', name]
        if side == 'web':
            cmd += ['--width', str(args.width), '--height', str(args.height)]
        if args.speed:
            cmd += ['--speed', str(args.speed)]
        if not args.no_shots:
            cmd += ['--shots', os.path.join(out, 'shots', side)]
        began = time.time()
        with open(os.path.join(out, 'log', '%s_%s.log' % (side, run)), 'w', encoding='utf-8') as log:
            try:
                code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=args.timeout,
                                      env=dict(env, **extra_env)).returncode
            except subprocess.TimeoutExpired:
                code = 'timeout'
        line = '%s %s exit %s %ds' % (side, run, code, int(time.time() - began))
        print(line, file=runs_txt, flush=True)
        results[side].append(code)

    if args.only in (None, 'qt'):
        for stream, mode, name, run in runs:
            go('qt', stream, run, mode, name, {})
    server = None
    if args.only in (None, 'web'):
        port = args.port or _free_port()
        base = 'http://127.0.0.1:%d/' % port
        server_log = open(os.path.join(out, 'log', 'web_server.log'), 'w', encoding='utf-8')
        replays = os.path.join(ROOT, 'replays')       # where the server saves the replays the page asks it to save
        had_replays = os.path.isdir(replays)
        # the server of the web client of this tree, without the game server (online play is ``--online``)
        server = subprocess.Popen([sys.executable, '-W', 'ignore', '-m', 'app.serve', '--web-host',
                                   '127.0.0.1', '--web-port', str(port)], cwd=ROOT, stdout=server_log,
                                  stderr=subprocess.STDOUT)
        try:
            import urllib.request
            up = False
            for _ in range(300):
                try:
                    urllib.request.urlopen(base, timeout=2).read(200)
                    up = True
                    break
                except Exception:
                    if server.poll() is not None:
                        break
                    time.sleep(0.2)
            if not up:
                print('the web server did not come up on %s (its log: %s)' % (base, server_log.name), file=sys.stderr)
                return 2
            for stream, mode, name, run in runs:
                go('web', stream, run, mode, name, {'POKE_WEB': base})
        finally:
            if server is not None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
            server_log.close()
            if not had_replays:                       # the tree is left as the run found it
                shutil.rmtree(replays, ignore_errors=True)
    runs_txt.close()
    for side in ('qt', 'web'):
        if results[side]:
            print('%s: %d of %d runs exit 0' % (side, results[side].count(0), len(results[side])))
    # what each window wrote to its game or its server is what the stream has its seat write
    wrote = []
    for side in ('qt', 'web'):
        for stream, mode, name, run in runs:
            if results[side]:
                fault = check_sent(stream, os.path.join(out, side, run + '.jsonl.sent'))
                wrote.append((side, run, fault))
    with open(os.path.join(out, 'SENT.txt'), 'w', encoding='utf-8') as handle:
        for side, run, fault in wrote:
            handle.write('%s %s %s\n' % (side, run, 'the same as the stream' if fault is None else fault))
    if wrote:
        print('what the windows wrote: the same as the stream in %d of %d runs' % (
            sum(1 for _, _, fault in wrote if fault is None), len(wrote)))
    if not args.no_compare and results['qt'] and results['web']:
        code = cmd_compare(argparse.Namespace(a=os.path.join(out, 'qt'), b=os.path.join(out, 'web'), skip=args.skip,
                                              examples=args.examples, verbose=False, no_beats=args.no_beats))
        print('the comparison of the two clients: exit %s (0: alike except where skipped)' % code)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command')
    for side in ('qt', 'web'):
        p = sub.add_parser(side, help='one window of the %s over one stream' % ('desktop client' if side == 'qt' else 'page'))
        p.add_argument('stream')
        p.add_argument('out')
        p.add_argument('--mode', choices=('online', 'offline'), required=True)
        p.add_argument('--name', required=True, help="the player's name (the seat's)")
        p.add_argument('--speed', type=int, choices=(1, 2, 4),
                   help='how fast a window that animates the battle plays a beat (the Speed button)')
        p.add_argument('--shots', help='where the screenshots go (none without it)')
        if side == 'web':
            p.add_argument('--base', help='where the page is served (POKE_WEB)')
            p.add_argument('--width', type=int, default=1400)
            p.add_argument('--height', type=int, default=800)
        p.set_defaults(func=cmd_qt if side == 'qt' else cmd_web)
    p = sub.add_parser('compare', help='two dumps, or two directories of dumps')
    p.add_argument('a')
    p.add_argument('b')
    p.add_argument('--skip', default='', help='paths not compared, by their prefix, comma-separated')
    p.add_argument('--examples', type=int, default=2)
    p.add_argument('--verbose', action='store_true', help='the report of every file, not only the totals')
    p.add_argument('--no-beats', action='store_true',
                   help='leave the records of a beat out (the two clients are not next to each other between two '
                        'asks with the animations on: PENDING_ISSUES.md)')
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser('run', help='every run of a corpus, on both clients, and their comparison')
    p.add_argument('corpus')
    p.add_argument('out')
    p.add_argument('--port', type=int)
    p.add_argument('--only', choices=('qt', 'web'))
    p.add_argument('--no-shots', action='store_true')
    p.add_argument('--no-compare', action='store_true')
    p.add_argument('--skip', default='')
    p.add_argument('--no-beats', action='store_true', help='for the comparison of the two clients (see compare)')
    p.add_argument('--examples', type=int, default=2)
    p.add_argument('--timeout', type=int, default=600, help='seconds one run may take')
    p.add_argument('--fontconfig', help='a fonts.conf of one\'s own (the browser tools\' one has the CJK font)')
    p.add_argument('--speed', type=int, choices=(1, 2, 4), help='for both clients (see qt and web)')
    p.add_argument('--width', type=int, default=1400)
    p.add_argument('--height', type=int, default=800)
    p.set_defaults(func=cmd_run)
    args = parser.parse_args(argv)
    if args.command == 'qt':
        import tempfile
        scratch = tempfile.mkdtemp(prefix='pbe_ui_dump_')
        import shutil
        try:
            return cmd_qt(args, scratch)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
