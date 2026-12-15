#!/usr/bin/env python3
"""The fixtures of the presenter: what the battle window showed, message by message, over samples of the corpus of
stage 4 -- and the reading of a window that ``tests/test_ui_presenter.py`` compares a view model with.

``read_window(ui)`` reads off the controls of a ``Client_UI`` what a message made them show (texts, tooltips, whether
they can be clicked, their colours, the flags of the battle, the prompt); ``read_bars(ui)`` reads the two HP bars once
they have stopped moving.  ``shown(view, ...)`` and ``bars(view)`` say the same of a view model (``ui/presenter.py``)
without a window, for whatever a message alone settles.

    python tools/ui_fixture.py make <directory of the corpus> <directory to write to> <log file> [<sample> ...] [--check]

``make`` feeds the stream of seat 1 of every sample against the computer to a window in a process of its own
(offscreen Qt, the assets of the tree, animations off), as ``tools/ui_dump.py`` does, and writes one
``presenter_<sample>.json.gz`` per sample: every event of the stream and, after every message, what the window
showed (``shown``) and where its HP bars stopped (``bars``).  With ``--check`` the presenter of the tree is fed the
same messages and ``shown(view)`` is compared with the window's reading, message by message; a sample is written
only where nothing differs, and the log says how many messages and fields were compared.

The fixtures that batch 4f-2 committed were made on ``670a752`` (2026-12-09), the tree before the window had a
presenter: they say what the window showed on its own.
"""
import contextlib
import gzip
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ui.format import hp_rgb                  # noqa: E402


SAMPLES = ('hazard_faint', 'mega_z', 'opening_moves_switch', 'in_turn_switch', 'rematch')
SEAT, NAME = 1, 'BJK'                 # the stream of seat 1 against the computer (the name the samples give it)
NOT_SETTLED = '__not settled by the message__'      # in what ``shown`` says: the window's own memory or timing says it


# ---- reading a window ------------------------------------------------------------------------------------------


def _background(css):
    m = re.search(r'background-color:\s*rgba?\(([^)]*)\)', css)
    return ','.join(x.strip() for x in m.group(1).split(',')[:3]) if m else None


def _look(button):
    """A move button's look as the dump reads it: idle, typed in its type's colour, or chosen.  A move card
    (ui/battle_widgets.py MoveCard, since 2026-12-12) says it; before, the button's style sheet did."""
    if hasattr(button, 'look'):
        return button.look()
    css = button.styleSheet()
    if 'border: 2px' in css:
        return 'chosen:' + _background(css)
    if 'font-weight: 600' in css:
        return 'typed:' + _background(css)
    return 'idle'


def _slot_colour(button):
    if hasattr(button, 'colour'):          # a team card (ui/battle_widgets.py TeamCard): the colour of its HP bar
        return button.colour()
    m = re.search(r'QPushButton \{[^}]*?(?<![\w-])color:\s*(rgba?\([^)]*\))', button.styleSheet())
    if not m:
        return None
    return ','.join(x.strip() for x in re.search(r'rgba?\(([^)]*)\)', m.group(1)).group(1).split(',')[:3])


def read_window(ui):
    """What the window shows, read off its controls as they are (call it right after a message was set, or after
    its HP bars stopped).  ``on_field`` holds, for each side, its sprite, the tooltips of the Pokémon, of its name
    tag and of its badges, and whether the track of its HP bar is on show; ``snapshots`` is how many states of a
    replay the window keeps (the Replay button can be used where there is one)."""
    from ui import styles as ui_styles

    def side(pivot, cap, badges, track):
        movie = pivot.movie()
        return [os.path.basename(movie.fileName() if movie is not None else ''), pivot.toolTip(), cap.toolTip(),
                badges.toolTip(), track.styleSheet() == ui_styles._hp_track_style_active()]

    return {
        'round': [ui.round_label.text(), ui.round_label.toolTip()],
        'cond': [row.toolTip() for row in (ui.cond_field, ui.cond_my, ui.cond_foe)],
        'moves': [[b.text(), b.toolTip(), b.isEnabled(), _look(b)] for b in ui.moves],
        'masks': [list(ui.move_mask), list(ui.z_mask)],
        'powers': [ui.mega.isEnabled(), ui.z_move.isEnabled(), ui.mega.toolTip(), ui.z_move.toolTip()],
        'stones': [ui.mega._power_stone, ui.z_move._power_stone],
        'switch': [[b.isEnabled(), b.toolTip(), _slot_colour(b), b.text().split('\n')[-1]] for b in ui.pkm_switch],
        'mini_tips': [[m.toolTip() for m in ui.mypkm_mini], [m.toolTip() for m in ui.foepkm_mini]],
        'on_field': {
            'my': side(ui.myPivot, ui.myPivotCaption, ui.myPivotBadges, ui.myPivotMaxHP),
            'foe': side(ui.foePivot, ui.foePivotCaption, ui.foePivotBadges, ui.foePivotMaxHP),
        },
        'flags': [ui._battle_started, ui._battle_over, ui._battle_aborted, ui._last_loser],
        'prompt': [ui.prompt_label.text(), not ui.prompt_label.isHidden()],
        'buttons': [ui.rematch_button.isEnabled(), ui.replay_button.isEnabled(), ui.surrender_button.isEnabled()],
        'snapshots': len(ui._replay_snapshots),
        'action_required': ui.action_required,
    }


def read_bars(ui):
    """The two HP bars: whether the track is on show, the percentage written on it, the colour of the bar."""
    from ui import styles as ui_styles

    out = {}
    for name, track, hp, pct in (('my', ui.myPivotMaxHP, ui.myPivotHP, ui.myPivotPct),
                                 ('foe', ui.foePivotMaxHP, ui.foePivotHP, ui.foePivotPct)):
        active = track.styleSheet() == ui_styles._hp_track_style_active()
        out[name] = [active, pct.text(), _background(hp.styleSheet()) if active else None]
    return out


def record_hp_calls(ui):
    """Wrap the window's setter of an HP bar: every call it gets is kept as ``(side, the HP it is set to, whether
    the Pokémon is another than at the last state, whether it ends by clearing the field)`` -- what the window
    asked of its animation while a message was set.  The list is returned; ``calls since`` reads the tail of it."""
    calls = []
    original = ui._update_pivot_hp_bar

    def wrapped(side, max_HP_bar, HP_bar, hp_perc, identity_changed, zero_finish_callback=None):
        calls.append([side, hp_perc, identity_changed, zero_finish_callback is not None])
        return original(side, max_HP_bar, HP_bar, hp_perc, identity_changed, zero_finish_callback)

    ui._update_pivot_hp_bar = wrapped
    return calls


def power_words(ui):
    """What the tooltips of the two powers are made of: each power's name and what it says of how to use it."""
    return [ui.mega._power_name, ui.mega._power_how, ui.z_move._power_name, ui.z_move._power_how]


# ---- what a view model says -------------------------------------------------------------------------------------


def _tokens_tip(tokens):
    return '\n'.join(t[1] for t in tokens)


def zone(hp_perc):
    """The colour of an HP bar by where its value stands (``ui.format.hp_rgb``: the window's ``_hp_zone_rgb`` asks it)."""
    return '%d,%d,%d' % hp_rgb(hp_perc)


def kept(ui):
    """What the window keeps and a message may leave as it was: the tooltip and the state of each move button (a
    message that asks nothing leaves them; so does clearing the window for another battle), and the mask of the
    moves (the window keeps the one of the last message that had a Pokémon alive on the field)."""
    return {'tip': [b.toolTip() for b in ui.moves], 'enabled': [b.isEnabled() for b in ui.moves],
            'move_mask': list(ui.move_mask)}


def fresh_memory():
    """What a window keeps from the messages before, where a message does not say, as a window just made has it:
    every move button cleared and not to be clicked (``kept`` reads it off a window)."""
    return {'tip': [''] * 4, 'enabled': [False] * 4, 'move_mask': [False] * 4}


def shown(view, action_required, memory, words):
    """What a window shows for ``view``, in the shape of ``read_window`` -- whatever the message alone settles;
    where the window's own memory or its animation says it, there is ``NOT_SETTLED``.  ``memory`` (``fresh_memory``)
    is brought up to date here (``kept`` reads it off a window after anything but a message happened to it);
    ``words`` is ``power_words`` of a window."""
    alive = view['my']['alive']
    moves = []
    for i, move in enumerate(view['moves']):
        if move['tip'] is not None:
            memory['tip'][i] = move['tip']
        if move['enabled'] is not None:
            memory['enabled'][i] = move['enabled']
        moves.append([move['text'], memory['tip'][i], memory['enabled'][i],
                      'idle' if move['colour'] is None else 'typed:' + move['colour']])
    if alive:
        memory['move_mask'] = list(view['masks']['move'])
    mega, z = view['powers']['mega'], view['powers']['z']
    stone = view['powers']['stone']
    on_field = {}
    for name in ('my', 'foe'):
        one = view[name]
        if one['field'] and one['alive']:
            name_, suffix = one['caption']
            on_field[name] = [one['sprite'].replace(' ', '-').lower() + '.gif', one['tip'], name_ + suffix,
                              _tokens_tip(one['badges']) if one['badges'] else '', True]
        else:
            on_field[name] = NOT_SETTLED        # shown until its HP bar runs out, or cleared at once: the window's
    text = view['prompt']['text']
    buttons, flags = view['buttons'], view['flags']
    return {
        'round': ['Round ' + str(view['round']), view['round_tip']],
        'cond': [_tokens_tip(tokens) if tokens else '' for tokens in view['cond']],
        'moves': moves,
        'masks': [memory['move_mask'] if alive else NOT_SETTLED, list(view['masks']['z'])],
        'powers': [mega, z,
                   words[0] + (words[1] if mega else ': cannot be used now.'),
                   words[2] + (words[3] if z else ': cannot be used now.')],
        'stones': [stone, stone],
        'switch': [[s['enabled'], s['tip'], s['colour'], s['hp_line']] for s in view['switch']],
        'mini_tips': [[p['tip'] for p in view['team']], [p['tip'] for p in view['foe_team']]],
        'on_field': on_field,
        'flags': [flags['started'], flags['over'], flags['aborted'], flags['loser']],
        'prompt': [text, bool(text)],
        'buttons': (NOT_SETTLED if buttons is None else
                    ([buttons['rematch'], NOT_SETTLED, buttons['surrender']] if view['ended'] else
                     [buttons['rematch'], buttons['replay'], buttons['surrender']])),
        'action_required': action_required,
    }


def bars(view):
    """Where the two HP bars stop for ``view``: the window shows the one of a Pokémon on the field while it is
    alive, at the HP the state tells of; nothing else stays on show."""
    out = {}
    for name in ('my', 'foe'):
        one = view[name]
        if one['field'] and one['alive']:
            hp = max(0.0, min(1.0, float(one['hp'])))
            out[name] = [True, str(round(hp * 100, 2)) + '%' if hp > 0 else '', zone(hp)]
        else:
            out[name] = [False, '', None]
    return out


def differences(said, read, path=''):
    """Where what ``shown`` (or ``bars``) says is not what the window was read to show; ``NOT_SETTLED`` is no
    difference.  A list of ``(where, said, read)``."""
    if said == NOT_SETTLED:
        return []
    if isinstance(said, dict) and isinstance(read, dict):
        return [gap for key in said if key in read
                for gap in differences(said[key], read[key], '%s.%s' % (path, key) if path else key)]
    if isinstance(said, list) and isinstance(read, list) and len(said) == len(read):
        return [gap for i, (a, b) in enumerate(zip(said, read))
                for gap in differences(a, b, '%s[%d]' % (path, i))]
    return [] if said == read else [(path, said, read)]


def hp_call_gaps(view, calls):
    """Where the calls the window got for its HP bars while a message was set do not agree with the view model of
    that message: a Pokémon alive on the field is set once to the HP the state tells of (the call says whether it
    is another Pokémon than at the last state), and a call that ends by clearing the field is for a Pokémon that
    has just fainted.  A list of ``(where, said, read)``."""
    gaps = []
    for side in ('my', 'foe'):
        one, mine = view[side], [c for c in calls if c[0] == side]
        if one['alive'] and mine != [[side, one['hp'], one['changed'], False]]:
            gaps.append(('.%s' % side, [[side, one['hp'], one['changed'], False]], mine))
        for call in mine:
            if call[2] != one['changed'] or call[3] != bool(one['fainted']):
                gaps.append(('.%s' % side, 'for a Pokémon that is alive on the field, or one that has just fainted', call))
    return gaps


def fields(said):
    """How many fields ``shown`` (or ``bars``) says something of."""
    if said == NOT_SETTLED:
        return 0
    if isinstance(said, dict):
        return sum(fields(v) for v in said.values())
    if isinstance(said, list):
        return sum(fields(v) for v in said)
    return 1


# ---- a window over a stream -------------------------------------------------------------------------------------


def settle(app, ui, limit=10.0):
    """Until the window has shown all it was given: no HP bar is moving and no beat is being played."""
    end = time.time() + limit
    while time.time() < end:
        app.processEvents()
        playing = None if ui.fx is None else getattr(ui.fx, 'playing', None)
        if ui._hp_anim_my is None and ui._hp_anim_foe is None and playing is None:
            for _ in range(5):
                app.processEvents()
            return True
        time.sleep(0.005)
    return False


def quick_bars():
    """A patch that makes the walk of an HP bar one millisecond long: where it stops is the same, and a test does
    not wait a third of a second for every change."""
    from PyQt5.QtCore import QVariantAnimation

    class Quick(QVariantAnimation):
        def setDuration(self, msecs):
            super().setDuration(1)

    from ui import battle_window as client_ui
    return patch.object(client_ui, 'QVariantAnimation', Quick)


def replays_in(scratch):
    """A patch under which the replays the window saves go under ``scratch``, not into the tree."""
    from ui import battle_window as client_ui

    def replays_dir():
        path = os.path.join(scratch, 'replays')
        os.makedirs(path, exist_ok=True)
        return path

    return patch.object(client_ui, '_replays_dir', replays_dir)


def window(scratch, replay_only=False):
    """A window of a local battle as ``tools/ui_dump.py`` makes one, and the client that stands in for
    ``main.client.Client`` (no game and no network; what the window writes to it is kept).  Nothing of the user's
    is read or written: the icons are not unpacked, the settings are those ``environment`` made, and the replays go
    where ``replays_in`` says (a patch the caller keeps on)."""
    from PyQt5.QtCore import QObject, pyqtSignal
    from PyQt5.QtNetwork import QTcpSocket
    from ui import battle_window as client_ui
    from ui.battle_window import Client_UI

    class Signals(QObject):
        new_message = pyqtSignal(object)      # the message itself, as ClientSignals of main/client.py
        status_updated = pyqtSignal(str)

    class Client(object):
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

    client = Client(NAME)
    with contextlib.redirect_stdout(io.StringIO()), patch.object(client_ui, '_ensure_icon_dir', lambda: None):
        ui = Client_UI(client, SEAT, online=False, replay_only=replay_only, ask_setup=False)
        client.socket.disconnected.connect(ui.onDisconnect)       # as Client.set_ui wires it
    return ui, client


def feed(ui, event):
    """One event of a stream into the window, as the dump tool feeds it; says what kind it was."""

    from engine.ids import ActionType

    from ui import battle_window as client_ui

    if 'msg' in event:
        ui.client.signals.new_message.emit(event['msg'])       # the message itself: frames are the server's business (net/protocol.py)
        return 'msg'
    if 'sent' in event:
        action = event['sent']                    # what the buttons do with a click: the Mega or Z box stands as it was
        if action['type'] == ActionType.Mega:
            ui.mega.setChecked(True)
        elif action['type'] == ActionType.Z_Move:
            ui.z_move.setChecked(True)
            ui.set_zable_move()
        ui.send_action(action['type'], action['item'])
        return 'sent'

    if 'rematch' in event:
        with patch.object(client_ui, 'TeamSelectionDialog', team_dialog()):
            ui.on_rematch_clicked()                # a random team, accepted at once
        return 'rematch'
    if 'forfeit' in event:
        from PyQt5.QtWidgets import QMessageBox
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            ui.on_surrender_clicked()              # the player says yes to the question
        return 'forfeit'
    if 'offline' in event:
        return 'skipped'                           # the line was lost: only a window on a server is told of it
    raise SystemExit('unknown event %r' % list(event))


def team_dialog():
    """A stand-in for the set-up dialog the Rematch button opens: accepted at once with a random team."""
    from PyQt5.QtWidgets import QDialog
    from ui.dialogs.team_selection import BattleSetup, TeamChoice

    class TeamDialog(object):
        def __init__(self, parent=None, **kwargs):
            pass

        def exec_(self):
            return QDialog.Accepted

        def get_setup(self):
            return BattleSetup(team=TeamChoice(mode='random'), ai_level=None)

    return TeamDialog


def no_message_boxes():
    """A patch under which no message box waits for a click that never comes: what the window wanted to say is
    answered ``Ok`` at once (a question is answered where it is asked)."""
    from PyQt5.QtWidgets import QMessageBox

    def said(kind):
        def show(parent, title, text, *rest, **keywords):
            return QMessageBox.Ok
        return staticmethod(show)

    return patch.multiple(QMessageBox, **dict((kind, said(kind)) for kind in ('warning', 'critical', 'information')))


# what environment() may set (tests/test_ui_presenter.py puts these back when its window class is over)
ENVIRONMENT = ('QT_QPA_PLATFORM', 'XDG_CONFIG_HOME', 'XDG_RUNTIME_DIR', 'QT_FONT_DPI')


def environment(scratch, fonts=True):
    """Offscreen Qt, nothing of the user's read: the application is made here (or the one of the process is
    taken).  ``fonts``: the fonts and the DPI (96) the dump was taken at, for a process of the tool's own -- not
    for a process other tests run in, whose application font and DPI are not to be changed under them: the tests
    that pin widths were printed at the DPI this host's offscreen screen reports with ``QT_FONT_DPI`` unset (100),
    and an application made at 96 there makes them fail."""
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ.setdefault('XDG_CONFIG_HOME', os.path.join(scratch, 'config'))
    os.environ.setdefault('XDG_RUNTIME_DIR', os.path.join(scratch, 'runtime'))
    sys.path.insert(0, ROOT)
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QApplication
    if fonts:
        os.environ.setdefault('QT_FONT_DPI', '96')
    app = QApplication.instance() or QApplication([])
    if fonts:
        app.setFont(QFont('Liberation Sans', 9))     # stands in for Segoe UI
        for win, other in (('Cascadia Mono', 'Liberation Mono'), ('JetBrains Mono', 'Liberation Mono'),
                           ('Consolas', 'Liberation Mono'), ('Segoe UI', 'Liberation Sans'),
                           ('Bahnschrift', 'Liberation Sans'), ('Trebuchet MS', 'Liberation Sans'),
                           ('Candara', 'Liberation Sans')):
            QFont.insertSubstitution(win, other)
    return app


# ---- making the fixtures ----------------------------------------------------------------------------------------


def make(where, out, log_path, samples, check, write=True):
    from tools.ui_dump import read_stream
    scratch = tempfile.mkdtemp(prefix='ui-fixture-')
    os.chdir(scratch)                            # the window writes log.txt where it runs
    app = environment(scratch)
    presenter = None
    if check:
        from ui.presenter import Presenter
        presenter = Presenter()
    tree = subprocess.run(['git', '-C', ROOT, 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    wrote, agreed = [], []
    with open(log_path, 'w', encoding='utf-8') as log, quick_bars(), no_message_boxes(), replays_in(scratch):
        print('[%s] corpus %s; tree %s; %s' % (time.strftime('%F %T'), where, tree[:7],
                                              'the presenter of the tree against the window' if check else 'no check'),
              file=log)
        for sample in samples:
            events = read_stream(os.path.join(where, '%s.seat%d.jsonl.gz' % (sample, SEAT)))
            ui, client = window(scratch)
            calls = record_hp_calls(ui)
            if not settle(app, ui):
                raise SystemExit('the window did not settle after it was made (%s)' % sample)
            words = power_words(ui)
            memory = kept(ui)
            if presenter is not None:
                presenter.reset()
            rows = [{'sample': sample, 'seat': SEAT, 'name': NAME, 'mode': 'offline', 'events': len(events),
                     'power_words': words, 'kept': {k: list(v) for k, v in memory.items()}, 'tree': tree,
                     'corpus': os.path.basename(where)}]      # the kept state is copied: the check changes its own
            gaps, messages, compared = [], 0, 0
            for i, event in enumerate(events):
                before = len(calls)
                with contextlib.redirect_stdout(io.StringIO()):
                    kind = feed(ui, event)        # the window prints what it is given (its old debug lines)
                if kind == 'skipped':
                    continue
                if kind != 'msg':
                    memory = kept(ui)             # a click, or another battle: what the window kept changed
                    rows.append({'i': i, 'event': event, 'kept': {k: list(v) for k, v in memory.items()}})
                    if kind == 'rematch' and presenter is not None:
                        presenter.reset()         # another battle: the window clears itself (flush_ui)
                    continue
                reading = read_window(ui)
                reading['hp_calls'] = calls[before:]
                if not settle(app, ui):
                    raise SystemExit('the window did not settle after event %d of %s' % (i, sample))
                stopped = read_bars(ui)
                rows.append({'i': i, 'msg': event['msg'], 'shown': reading, 'bars': stopped})
                if presenter is not None:
                    view = presenter.feed(event['msg']['state'], reading['action_required'], me=NAME)
                    mine, where_hp = shown(view, reading['action_required'], memory, words), bars(view)
                    gaps += differences(mine, reading) + differences(where_hp, stopped, 'bars')
                    gaps += [('hp_calls' + where_, said, read) for where_, said, read in hp_call_gaps(view, reading['hp_calls'])]
                    compared += fields(mine) + fields(where_hp) + 4 * len(reading['hp_calls'])
                messages += 1
            alike = not gaps
            agreed.append(alike)
            if alike and write:
                target = os.path.join(out, 'presenter_%s.json.gz' % sample)
                with gzip.GzipFile(target, 'wb', mtime=0) as handle:
                    for row in rows:
                        handle.write((json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8'))
                wrote.append(sample)
            print('%-24s %4d events, %3d messages%s; %s' % (
                sample, len(events), messages, ', %d fields compared' % compared if check else '',
                'the view model and the window say the same' if alike else '%d difference(s)' % len(gaps)), file=log)
            for where_, said, read in gaps[:12]:
                print('    %s: view %r | window %r' % (where_, str(said)[:110], str(read)[:110]), file=log)
            if gaps:
                print('    (%d differences in all)' % len(gaps), file=log)
            ui.close()
            app.processEvents()
    print('written: %s (%d bytes)' % (', '.join('presenter_%s.json.gz' % s for s in wrote) or 'nothing',
                                      sum(os.path.getsize(os.path.join(out, 'presenter_%s.json.gz' % s)) for s in wrote)))
    print(open(log_path, encoding='utf-8').read())
    return 0 if (not check or all(agreed)) else 1


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='the fixtures of the presenter (tests/test_ui_presenter.py)')
    part = parser.add_subparsers(dest='what', required=True)
    make_ = part.add_parser('make', help='feed the samples to a window and write what it showed')
    make_.add_argument('corpus')
    make_.add_argument('out')
    make_.add_argument('log')
    make_.add_argument('samples', nargs='*', default=list(SAMPLES))
    make_.add_argument('--check', action='store_true', help='compare the presenter of the tree with the window')
    make_.add_argument('--no-write', action='store_true', help='compare only: no fixture is written')
    args = parser.parse_args(argv)
    return make(args.corpus, args.out, args.log, args.samples, args.check, not args.no_write)


if __name__ == '__main__':
    sys.exit(main())
