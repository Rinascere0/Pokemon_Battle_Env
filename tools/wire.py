#!/usr/bin/env python
"""What the servers put on the wire: the samples of ``tools/equivalence.py ui``, played through the real servers.

    python tools/wire.py online  <out.jsonl.gz> [--only name,name] [--timeout 300] [--log FILE]
    python tools/wire.py pve     <out.jsonl.gz> [--animate] [--only name,name] [--timeout 300] [--log FILE]
    python tools/wire.py verify  <record.jsonl.gz> [--timeout 300] [--log FILE]
    python tools/wire.py compare <a.jsonl.gz> <b.jsonl.gz | a record of ui>

The ``ui`` record is made by the game on this machine without a server (the session's since batch 4c of the
refactor): every message it would send is kept, by seat
(``_MessageSink``), and a client that comes back is cut out of its stream by hand.  Here the same samples -- the
same teams, seeds and actions -- go the whole way:

``online``   the game server of ``main/server.py`` and two clients on TCP sockets that say what the script has
             them say.  Redis is the stand-in of ``tools/standins.py`` and the Qt event loop is turned by hand
             (``processEvents``), as in ``tests/test_web_server.py``'s ``GameServerTests``.  The seats are the
             server's own (``myPlayer``): a client is asked through the socket and answers through it; the battle
             is played by a session since batch 4d of the refactor.  The clients speak the online protocol, version 2
             (``net/protocol.py``), as ``main.client.Client`` does.  A sample with a client that comes back loses
             its line for real and logs in again: it is given what it missed since the frame it dealt with last,
             then told where its seat stands (``resume``); a rematch is asked for with a ``rematch`` frame, a
             forfeit with a ``surrender`` one.
``pve``      the web server's ``/ws/pve`` with a WebSocket client where the page is.  The computer's seat is one
             that plays the actions of the record (``build_ai`` is replaced for the recording); the page answers
             as the script has it.  ``--animate``: the page asked to animate the battle, so it is sent beats.

What is kept is a seat's stream as the ``ui`` record keeps it (``Stream``): every message it is sent with its
state, every answer it writes, and the rest of what it does.  Two records of the same tree compared line by
line must be the same (``compare``); ``verify`` plays a record again and compares.  ``compare`` also takes the
record of ``ui`` next to one of these: what the server sends a seat is what the game sends it without a server,
or the first difference is named.  The order in which the two seats' answers reach the game decides the turn
(the game takes them as they come in), so a client waits until the other seat has handed in what the record has
before its own answer (``wait``): the order is the record's, not the threads'.

A record made through the protocol before the second version is verified with the difference batch 4g of the
refactor declared for a sample of a client that comes back after it answered (``docs/plans/STAGE4_SESSION.md``, 4g;
``_declared_of_4g``): after its login it is given what the seat is sent when the sample is played without anyone
going away -- what it missed while it was away (the server before gave the last message of its seat again), or,
when the game had waited for the other seat, a word to wait in place of the ask it answered.  Nothing else may
differ.  How many bytes the server wrote each seat is kept with a sample of the game server
since the second version (``bytes``), and ``verify`` and ``record`` tell it next to what the protocol before wrote
for the same messages.

The record is never overwritten.  Exit code 0 when all is the same, 1 when something differs, 2 for a record
that cannot be made or read.
"""
import argparse
import base64
import collections
import contextlib
import gzip
import hashlib
import json
import os
import random
import shutil
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.equivalence as E     # noqa: E402
from net import protocol           # noqa: E402

FORMAT = E.FORMAT + '-wire'
KINDS = ('online', 'pve')
ASKS, END = (1, 2, 4), 3           # action_required: asked for a move or a switch (Signal.Move, Switch, Switch_in_turn); the battle is over
KIND_OF = {1: ('turn',), 2: ('lead', 'switch'), 4: ('in_turn',)}     # what the script calls each kind of ask
NAMES = ('Satoshi', 'BJK')         # lib.const.names: the seats are called so in the records of the tool
PASSWORD = 'pw'                    # the stand-in for Redis takes any password a new name comes with; it is not written down
AWAY_AT = 3                       # a sample with a client that comes back: after its third ask (as ``_again`` cuts it)
WIRE_ONLY = ('login', 'start', 'watch', 'status')       # what a client does at a server, and no seat of a local game does
WHERE = {'online': 'the game server', 'pve': '/ws/pve'}
_COMPUTER, _APP, _QT_SAID, _SERVERS = None, None, collections.Counter(), []


# ---------------------------------------------------------------- the record
class Stream(object):
    """What one client is sent and does, in order -- kept as the ``ui`` record keeps a seat's stream.

    ``['msg', {'log', 'action_required', 'state'}]`` for every message it is sent: the state in full the first
    time, afterwards as what changed since the message before (``encode_obs``), and ``beat`` when the message
    carries one.  ``['sent', {'type', 'item'}]`` for an answer it writes; ``['forfeit']``, ``['rematch']``,
    ``['offline']``; and what a client does at a server besides: ``['login', {'user', 'team'}]``,
    ``['start', {...}]``, ``['watch', {'on'}]``, ``['status', {'text'}]``.
    """

    def __init__(self):
        self.events, self.last = [], None

    def msg(self, msg):
        tree = E.freeze(msg['state'])[0]        # a copy: the state itself changes as the game goes on
        entry = {'log': msg.get('log'), 'action_required': msg.get('action_required'),
                 'state': E.encode_obs(self.last, tree)}
        if msg.get('beat') is not None:
            entry['beat'] = E.freeze(msg['beat'])[0]
        self.last = tree
        self.events.append(['msg', entry])

    def note(self, what, payload=True):
        self.events.append([what] if payload is True else [what, payload])


def _digest(path):
    with open(path, 'rb') as handle:
        return hashlib.sha1(handle.read()).hexdigest()


def _json_line(line, path, number):
    try:
        return json.loads(line)
    except ValueError as exc:
        raise E.RecordError('%s line %d is not whole JSON (%s): the file is cut short or is no record'
                            % (path, number, exc))


def _opener(path):
    """How a record is opened: gzipped when its name says so, plain JSON lines otherwise (as ``write_record`` writes)."""
    return gzip.open if path.endswith('.gz') else open


def read_wire(path):
    """``(manifest, samples)`` of a record of this tool; ``samples`` is a list of ``(index, {'streams'})``."""
    try:
        with _opener(path)(path, 'rt', encoding='utf-8') as handle:
            lines = handle.read().splitlines()
    except (OSError, EOFError, ValueError) as exc:
        raise E.RecordError('cannot read %s: %s' % (path, exc))
    if not lines:
        raise E.RecordError('%s is empty: a record holds a manifest and at least one sample' % path)
    head = _json_line(lines[0], path, 1)
    if not isinstance(head, dict) or head.get('format') != FORMAT:
        raise E.RecordError('%s is not a record of this tool (first line: %s)' % (path, E._short(head)))
    if head.get('version') != E.VERSION:
        raise E.RecordError('%s is a record of version %s, this tool reads version %d'
                            % (path, head.get('version'), E.VERSION))
    if head.get('kind') not in KINDS:
        raise E.RecordError('%s: the manifest does not say whether the game server or /ws/pve made it' % path)
    for key in ('jobs', 'samples'):
        if not isinstance(head.get(key), list):
            raise E.RecordError('%s: the manifest has no %s' % (path, key))
    samples = []
    for number, line in enumerate(lines[1:], 2):
        data = _json_line(line, path, number)
        record = data.get('record') if isinstance(data, dict) else None
        streams = record.get('streams') if isinstance(record, dict) else None
        if (not isinstance(data, dict) or type(data.get('game')) is not int or not isinstance(streams, list)
                or len(streams) != 2 or not 0 <= data['game'] < len(head['samples'])
                or any(not isinstance(stream, list) or any(
                    not isinstance(event, list) or not event or event[0] not in E.UI_EVENTS + WIRE_ONLY
                    for event in stream) for stream in streams)):
            raise E.RecordError('%s line %d is not a sample with the streams of two seats' % (path, number))
        samples.append((data['game'], record))
    if not samples:
        raise E.RecordError('%s holds no sample: an empty record verifies nothing' % path)
    return head, samples


def _first_line(path):
    try:
        with _opener(path)(path, 'rt', encoding='utf-8') as handle:
            return handle.readline()
    except (OSError, EOFError) as exc:
        raise E.RecordError('cannot read %s: %s' % (path, exc))


def _is_ui(path):
    """Whether ``path`` is a record of ``tools/equivalence.py ui`` (its first line says so)."""
    first = _json_line(_first_line(path), path, 1)
    return isinstance(first, dict) and first.get('format') == E.UI_FORMAT


# ---------------------------------------------------------------- the scripts
def _plans(sample, jobs):
    """For every game of ``sample``: ``(job, script, wait)`` -- what each seat is asked in order and where the
    other seat's asks fall before its own, from the game ``BattleEnv`` plays, as ``play_ui_sample`` makes it."""
    plans = []
    for game in sample['games']:
        job = jobs[game['job']]
        with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
            recorded = E.record_game('env', job)
            if recorded['final'].get('outcome') != 'decided':
                raise E.RecordError('the scenario %s ends as %s: a sample is made of a battle that is decided'
                                    % (game.get('scenario'), recorded['final'].get('outcome')))
            script, wait = E._script_of(recorded)
            if game.get('give_up') is not None:
                E._give_up(script, recorded, game['give_up'])
        plans.append((job, script, wait))
    return plans


def _wire(job, pid):
    """The team of seat ``pid`` as a client hands it to the server (``TeamChoice.to_wire``)."""
    tid, tier = job['presets'][pid], job['tiers'][pid]
    if tid is not None:
        return 'PRESET|%d' % tid
    text = base64.b64encode(job['teams'][pid].encode('utf-8')).decode('ascii')
    return 'TEXT|' + (tier + '|' if tier else '') + text


def _team(job, pid):
    """The team of seat ``pid`` as the page sends it for a battle against the computer (``team_choice``)."""
    tid, tier = job['presets'][pid], job['tiers'][pid]
    if tid is not None:
        return {'mode': 'preset', 'preset_id': tid}
    team = {'mode': 'text', 'showdown_text': job['teams'][pid]}
    if tier:
        team['tier'] = tier
    return team


def _sent(aid):
    """``{'type', 'item'}`` of action ``aid`` (as ``ai.neural.env`` numbers them): what a client writes."""
    from ai.neural.env import engine_action
    action = engine_action(aid)
    return {'type': int(action['type']), 'item': int(action['item'])}


def _count_sessioned(arrived):
    """What the seats hand in is counted, by seat, as the session takes it (``Mailbox.answer`` for a person's seat,
    ``Computer.answer`` for a computer's) -- what a client's waiting for the other seat is measured with (``_open``).
    A battle the page plays against the computer is on a session since batch 4c of the refactor (``session/match.py``
    through ``LocalBattle``), and one the game server plays since batch 4d (``main/server.py``): the list is kept for
    every game of the recording, and zeroed in place."""
    from session.agents import Computer
    from session.human import Mailbox
    take, decide = Mailbox.answer, Computer.answer

    def answer(self, seat, request_id, action):      # a person's seat: what its client handed in was taken
        taken = take(self, seat, request_id, action)
        if taken:
            arrived[seat] += 1               # a switch inside the turn counts too: the record counts every ask
        return taken

    def decided(self, request):                     # a computer's seat: it answered where it was asked
        action = decide(self, request)
        if action is not None:
            arrived[self.player.pid] += 1
        return action
    return [patch.object(Mailbox, 'answer', answer), patch.object(Computer, 'answer', decided)]


def _open(own, arrived, pid, index):
    """Whether the client of seat ``pid`` may answer its ask ``index`` of its script: ``own`` is that seat's part
    of ``wait`` (how many of the other seat's asks the record has before each of its own), and the other seat has
    handed in that many."""
    return arrived[1 - pid] >= own[index]


class _Stalled(Exception):
    """A seat was asked for something its script does not have, or the engine did not take its action."""


def _computer_class():
    """``_Computer``, made once the engine is imported."""
    global _COMPUTER
    if _COMPUTER is None:
        from lib.const import SwitchType
        from lib.read_team import parse_team_sheet
        from main.player import Player

        class _Computer(Player):
            """The computer's seat of a battle against the page, playing the actions of a record.

            ``script`` is ``[(kind, action id), ...]`` in the order the record has the seat's asks.  It waits
            until the page has handed in what the record has before its own ask (``wait``, ``arrived``), as
            ``_ScriptedPlayer`` does, so that the game is the one recorded.  ``stream`` is the seat's: what it
            hands in is written down there, as the record of ``ui`` writes a client's answer down.
            """

            def __init__(self, script, wait, text, seed, arrived, stream):
                Player.__init__(self)
                self.script, self.wait, self.text, self.seed = list(script), list(wait), text, seed
                self.arrived, self.stream = arrived, stream
                self.asks, self.fault = 0, None

            def team_tiers(self):
                return None, 'ou'                  # the tier is named: the game does not draw it

            def set_team(self):
                random.seed(self.seed)             # where BattleEnv seeds the generator the engine draws from
                self.load_team(parse_team_sheet(self.text))
                for pkm in self.pkms:
                    pkm.calc_stat(self.env)

            def gen_valid_action(self):         # the session asks through these: checked here, once
                return self._answer('turn')

            def gen_valid_switch(self, switch_type):
                if switch_type == SwitchType.In_turn:
                    return self._answer('in_turn')
                return self._answer('lead' if self.game.Round == 0 else 'switch')

            def gen_action(self):              # abstract in Player
                return self.gen_valid_action()

            def gen_switch(self, switch_type):
                return self.gen_valid_switch(switch_type)

            def _answer(self, kind):
                """The action of the record for this ask, checked as the game checks what a seat hands in.  A
                fault is kept (``fault``) and the game ended: the player's thread used to die on it (until batch 4e
                of the refactor), and the page would wait for ever."""
                try:
                    return self._take(kind)
                except Exception as exc:
                    self.fault = exc if isinstance(exc, _Stalled) else '%s: %s' % (type(exc).__name__, exc)
                    self.game.force_end()
                    return None

            def _take(self, kind):
                deadline = time.time() + 60
                while self.arrived[1] < self.wait[self.asks]:
                    if self.game.end:
                        return None             # the battle is over meanwhile (the other side gave up)
                    if time.time() > deadline:
                        raise _Stalled('asked for a %s before the page handed in what the record has before it' % kind)
                    time.sleep(0.001)
                if self.asks >= len(self.script):
                    raise _Stalled('asked for a %s, and the script of the seat is at its end' % kind)
                want, aid = self.script[self.asks]
                if want != kind:
                    raise _Stalled('asked for a %s, the script of the seat has a %s here' % (kind, want))
                self.asks += 1
                if aid == E.SURRENDER:
                    raise _Stalled('asked for a %s, and the script has the computer give up here: a computer of a battle '
                                 'against the page cannot (the page does, Person.give_up)' % kind)
                if aid is None:
                    raise _Stalled('the script has the seat hand nothing in: no battle against the page')
                action = _engine_action(aid)
                self.stream.note('sent', _sent(aid))     # by its number: the check rewrites the item into the move
                ok = self.check_valid_action(action) if kind == 'turn' else self.check_valid_switch(action)
                if not ok:
                    raise _Stalled('the engine does not take action %d here' % aid)
                return action

        def _engine_action(aid):
            from ai.neural.env import engine_action
            return engine_action(aid)

        _COMPUTER = _Computer
    return _COMPUTER


# ---------------------------------------------------------------- online: the game server
class _Seat(object):
    """One seat's client at the game server, and where it is in the script of its game.  It speaks the online
    protocol, version 2 (``net/protocol.py``), as ``main.client.Client`` does: what the server sends is made
    messages of by ``protocol.Messages`` -- the code the window's client makes them with."""

    def __init__(self, pid, script, wait):
        self.pid, self.script, self.wait = pid, script, wait
        self.sock, self.reader = None, None
        self.protocol = protocol.Messages()
        self.next, self.asked, self.required = 0, 0, None     # the entry its next answer comes from; how often asked
        self.pending, self.ended, self.away, self.went = False, False, False, False
        self.stage, self.expect_again = None, False           # 'closing': its line is gone, it is not back yet
        self.held = False          # the other client went away while this one was asked: its answer waits for its return
        self.back = False          # it came back since this was last asked
        self.bytes, self.missed = 0, 0     # what the server wrote it; the frames it was given again on its return

    def connect(self, port, name, wire, stream):
        """Log in as ``Client.on_connected`` does: the login frame with the name, the password and the team -- and,
        for a client that comes back, its battle and the last frame it dealt with."""
        sock = socket.create_connection(('127.0.0.1', port), timeout=20)
        sock.sendall(protocol.encode(self.protocol.login(name, PASSWORD, wire)))
        sock.setblocking(False)                # from here on it is looked at now and then (``take``)
        self.sock, self.reader = sock, protocol.Reader()
        stream.note('login', {'user': name, 'team': wire})

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock, self.reader = None, None

    def go(self, stream):
        """Its line is lost: the socket is closed without a word, and the window forgot what it was shown
        (``Client.line_went``).  What it is given when it comes back is what it missed since the frame it dealt
        with last, and then where its seat stands (``resume``)."""
        self.close()
        self.away, self.went, self.stage, self.expect_again = True, True, 'closing', True
        self.pending = False
        self.protocol.forget()
        stream.note('offline')

    def take(self, stream):
        """Read what the server wrote since; every message goes into ``stream``.  Whether anything came."""
        if self.sock is None:
            return False
        try:
            data = self.sock.recv(1 << 16)
        except (BlockingIOError, InterruptedError):
            return False
        except OSError:
            data = b''
        if not data:                           # the server closed the line
            self.close()
            return False
        self.bytes += len(data)
        came = False
        for frame in self.reader.feed(data):
            kind = frame.get('type')
            if self.expect_again and kind in ('events', 'request', 'end'):
                self.missed += 1               # one of the frames it is given again
            message = self.protocol.take(frame)
            if isinstance(message, str):       # turned away, or a line for every window: no battle here
                raise E.RecordError('the server turned %s away: %s' % (NAMES[self.pid], message))
            if kind == 'resume' and self.expect_again:
                self.expect_again, self.away, self.stage, self.back = False, False, None, True
            if message is not None:
                stream.msg(message)
                self._told(message, kind)
                came = True
        return came

    def _told(self, message, kind):
        """What a message means for where the client is.  An ask is answered when the client's turn in the script
        comes: one that came in a ``request`` frame is a new ask (counted so); the ask it went away on, unanswered,
        is open as it was and the ``resume`` gives it that ask again -- not a new ask, as the ``ui`` record counts
        it (``equivalence._again``); told to wait by the ``resume`` (it had answered, the game waits for the other
        seat), nothing is asked of it.  The end of the battle."""
        required = message.get('action_required')
        if required in ASKS:
            self.asked, self.pending, self.required = self.asked + (kind == 'request'), True, required
        elif required == END:
            self.ended, self.pending = True, False

    def back_from_away(self):
        """Whether it came back since this was last asked."""
        back, self.back = self.back, False
        return back

    def answer(self, action, stream):
        """Hand ``action`` in as the answer to the request it was asked by last, as ``Client.send_action`` writes it."""
        self.sock.sendall(protocol.encode({'type': 'answer', 'game': self.protocol.game,
                                           'request': self.protocol.asked, 'action': action}))
        stream.note('sent', action)

    def surrender(self, stream):
        """Give the battle up, as ``Client.request_surrender`` writes it."""
        self.sock.sendall(protocol.encode({'type': 'surrender', 'game': self.protocol.game}))
        stream.note('forfeit')

    def rematch(self, wire, stream):
        """Ask for the next battle with the team ``wire``, as ``Client.request_rematch_online`` writes it."""
        self.sock.sendall(protocol.encode({'type': 'rematch', 'game': self.protocol.game, 'team': wire}))
        stream.note('rematch')

    def where(self):
        if self.away:
            return 'seat %d (%s) is away' % (self.pid, NAMES[self.pid])
        return 'seat %d (%s) %s' % (self.pid, NAMES[self.pid], ', '.join(filter(None, [
            'asked %d times' % self.asked, '%d of %d answers given' % (self.next, len(self.script)),
            'an ask is open' if self.pending else '', 'held for the other client' if self.held else '',
            'told that the battle is over' if self.ended else ''])))



def _online_factory(real_game, current):
    """What ``main/server.py`` makes its games with, for a recording: the game as it is, its lines not paced, and the
    engine's generator seeded where the record seeds it (in the first seat's ``set_team``, before the teams are read).
    What the seats hand in is counted as the session takes it (``_count_sessioned``): the game server plays its
    battles on a session since batch 4d of the refactor."""
    def make_game(game_id, mode='test', ai_level=None):
        game = real_game(game_id, mode, ai_level)
        game.log.set_latency(0)

        add = game.add_player

        def add_player(player=None, name=None):
            uid = add(player, name)
            if uid == 0:
                set_team = game.get_player(uid).set_team

                def seeded():
                    random.seed(current['seed'])
                    set_team()
                game.get_player(uid).set_team = seeded
            return uid

        game.add_player = add_player
        current['games'].append(game)
        return game
    return make_game


def _app():
    """The one QApplication of this process: the game server is a QTcpServer."""
    global _APP
    if _APP is None:
        from PyQt5.QtWidgets import QApplication
        _APP = QApplication.instance() or QApplication([])
    return _APP


def _pump():
    _app().processEvents()


def _settle(condition, limit, what):
    """Turn the event loop until ``condition`` holds; ``RecordError`` when it does not within ``limit`` seconds."""
    end = time.time() + limit
    while True:
        _pump()
        if condition():
            return
        if time.time() >= end:
            raise E.RecordError('%s (within %.0f s)' % (what, limit))
        time.sleep(0.002)


def _threads_settle(before, pump=None, limit=3.0):
    """Wait for the threads a sample started to end (``before``: the threads there were before it): the seats'
    threads and the server's per-client threads, those that keep a process running -- the daemon threads are left
    alone (the listener of the Redis stand-in among them: closing its socket does not wake it).  Most end within a
    tenth of a second of the battle; one that waits for a client to come back looks once a second.  What they
    print stays with the sample -- nothing of it comes after the tool's own lines -- and no thread of a sample
    outlives it.  ``pump`` turns the Qt event loop meanwhile (the game server)."""
    end = time.time() + limit
    while True:
        if pump is not None:
            pump()
        if not [thread for thread in threading.enumerate()
                if thread not in before and thread.is_alive() and not thread.daemon]:
            return
        if time.time() >= end:
            return
        time.sleep(0.01)


def _online(sample, plans, limit, stall, facts=None):
    """The sample through the game server: ``[stream of seat 0, stream of seat 1]``.  ``facts`` (a dictionary) is
    told how many bytes the server wrote each seat and how many frames each client that came back was given again."""
    from PyQt5.QtCore import qInstallMessageHandler
    from PyQt5.QtNetwork import QHostAddress
    import main.server as server_mod
    from tools.standins import _FakeRedis

    DISCONNECT = server_mod.DISCONNECT

    def noted(mode, context, message):        # what Qt says while the server runs is counted, and told at the end
        if not message.startswith('QStandardPaths:'):     # where the runtime directory is: no word about the server
            _QT_SAID[message] += 1

    before = set(threading.enumerate())      # the threads the sample starts are told by not being among these
    qInstallMessageHandler(noted)
    _app()                                   # before the server: a QTcpServer is told of a connection by the event loop
    redis = _FakeRedis()
    server = server_mod.Server()
    _SERVERS.append(server)                   # kept to the end of the process: a QTcpServer is not deleted under its sockets
    server.connect_redis('127.0.0.1', redis.port)
    if not server.listen(QHostAddress.Any, 0):
        raise E.RecordError('the game server did not listen on the loopback interface')
    port = server.serverPort()
    real_game, current = server_mod.Game, {'games': [], 'arrived': [0, 0]}
    again = sample.get('again')
    streams = [Stream(), Stream()]
    seats = [_Seat(0, plans[0][1][0], plans[0][2][0]), _Seat(1, plans[0][1][1], plans[0][2][1])]
    state = {'number': 0, 'forfeited': False}

    def place(pid):
        return server.game_players.get(NAMES[pid], {})

    def back_now(seat):
        """When the client that went away comes back.  It had not answered: the game waits for it -- at once.
        It had answered: when the game waits for it again or the battle is over -- the last frame the server kept
        of what its seat was sent (its ``wire``) is an ask or the end, and one the client did not deal with before
        its line went.  (It is given what it missed then; until the online protocol's second version it was given
        the last message only.)  While the other seat's answer of that pause is still out (``held``) the game
        waits for it, and the client is told to wait."""
        if again['after'] == 'asked':
            return True
        other = seats[1 - seat.pid]
        if other.held and other.pending:
            return True
        wire = place(seat.pid).get('wire')
        last = None if wire is None else wire.last()
        return last is not None and last['seq'] > seat.protocol.seq and last['type'] in ('request', 'end')

    def go_away(seat):
        seat.go(streams[seat.pid])

    def at_away(seat):
        """Whether ``seat`` is the client that loses its line and is at the ask it does so at (not gone yet)."""
        return again is not None and again['seat'] == seat.pid and not seat.went and seat.asked == AWAY_AT

    def read():
        """What the server wrote since, both lines.  Read until a pass brings nothing more: the asks of one pause
        are written one after the other, and a client acts on what whole pauses say (``hold``)."""
        came = False
        for _ in range(200):
            got = False
            for seat in seats:                 # first what the server wrote: a client answers what it was sent
                try:
                    got = seat.take(streams[seat.pid]) or got
                except OSError:
                    pass                       # its line went meanwhile: seen as that below
                if seat.back_from_away():      # back: the other client's answer of that pause is let go
                    seats[1 - seat.pid].held = False
            if not got:
                return came
            came = True
            _pump()
        return came

    def hold():
        """The client that is about to answer and lose its line (``again``, after ``'answered'``) is at that ask.
        The other client's answer of the same pause comes after it in the record, so the game would go on as soon
        as the first client answered -- and what that client is given when it comes back would be one line of the
        log by one moment and another by the next.  So that answer waits until the client is back (``held``): the
        game waits for it, and the client is told to wait (it was given the ask it answered again until the online
        protocol's second version)."""
        if again is not None and again['after'] == 'answered' and at_away(seats[again['seat']]):
            seat, other = seats[again['seat']], seats[1 - again['seat']]
            other.held = other.pending and other.next >= seat.wait[AWAY_AT - 1]

    def act(seat):
        """One thing the client of ``seat`` does now, if any.  Every client writes when it is told to and
        nothing else does (the referee is this thread): nothing depends on which thread wakes first."""
        if seat.stage == 'closing':            # back once the server has seen the line go: else the name is "online"
            if (NAMES[seat.pid] not in server.online_users and place(seat.pid).get('status') == DISCONNECT
                    and back_now(seat)):
                seat.stage = None
                seat.connect(port, NAMES[seat.pid], _wire(plans[state['number']][0], seat.pid), streams[seat.pid])
            return
        if seat.away:
            return
        mine = at_away(seat)
        if seat.pending and mine and again['after'] == 'asked':
            go_away(seat)                      # asked, and its line goes before it answers
            return
        if not seat.pending or seat.held:
            return                             # nothing to answer; or held for the client that is about to go away
        if seat.next >= len(seat.script):
            raise E.RecordError('%s is asked once more, and its script is at its end' % NAMES[seat.pid])
        want, aid = seat.script[seat.next]
        if want not in KIND_OF.get(seat.required, ()):
            raise E.RecordError('%s is asked for a %s, the script of its seat has a %s here'
                                % (NAMES[seat.pid], seat.required, want))
        if not _open(seat.wait, current['arrived'], seat.pid, seat.next):
            return                             # the other seat's earlier answers are not handed in yet
        if aid is None:
            raise E.RecordError('the script has %s hand nothing in: not a battle between two clients' % NAMES[seat.pid])
        if aid == E.SURRENDER:
            seat.surrender(streams[seat.pid])
            state['forfeited'] = True
        else:
            seat.answer(_sent(aid), streams[seat.pid])
        seat.next, seat.pending = seat.next + 1, False
        if mine and again['after'] == 'answered':
            go_away(seat)                      # answered, and its line goes at once

    def rematch():
        """Both ask for the next game: seat 0 first, so that it is seat 0 of that game too."""
        old = place(0).get('game_id')
        current['seed'] = plans[state['number'] + 1][0]['seed']
        current['arrived'][:] = [0, 0]       # in place: the count of the session keeps the list
        for pid in (0, 1):
            seat = seats[pid]
            seat.rematch(_wire(plans[state['number'] + 1][0], pid), streams[pid])
            _settle(lambda: place(pid).get('game_id') not in (None, old), 30,
                    'the server did not seat %s in the next game' % NAMES[pid])
        state['number'] += 1
        for pid in (0, 1):
            seat = seats[pid]
            seat.script, seat.wait = plans[state['number']][1][pid], plans[state['number']][2][pid]
            seat.next, seat.asked, seat.pending, seat.ended = 0, 0, False, False

    def mark():                               # what changes when the sample goes on
        return (state['number'], sum(seat.next for seat in seats), sum(len(stream.events) for stream in streams))

    started = last = time.time()
    last_mark = mark()
    count = _count_sessioned(current['arrived'])
    try:
        with patch.object(server_mod, 'Game', _online_factory(real_game, current)), count[0], count[1]:
            current['arrived'][:] = [0, 0]
            current['seed'] = plans[0][0]['seed']
            for pid in (0, 1):                 # seat 0 logs in first: it is Satoshi in this game, as in the record
                seats[pid].connect(port, NAMES[pid], _wire(plans[0][0], pid), streams[pid])
                _settle(lambda: place(pid).get('uid') == pid, 30, '%s was not given a seat' % NAMES[pid])
            while True:
                _pump()
                read()
                hold()
                for seat in seats:
                    if seat.sock is None and not seat.away:
                        raise E.RecordError('the server closed the line of %s' % NAMES[seat.pid])
                    act(seat)
                if all(seat.ended and not seat.away for seat in seats):
                    for pid in (0, 1):         # a battle that ended by itself took every answer the record has
                        if not state['forfeited'] and seats[pid].next != len(seats[pid].script):
                            raise E.RecordError('%s gave %d of the %d answers the record has, and nobody gave up'
                                                % (NAMES[pid], seats[pid].next, len(seats[pid].script)))
                    if state['number'] == len(plans) - 1:
                        break
                    rematch()
                    last_mark, last = mark(), time.time()
                now, this = time.time(), mark()
                if this != last_mark:
                    last_mark, last = this, now
                left = '; '.join(seat.where() for seat in seats)
                if now > started + limit:
                    raise E.RecordError('the sample did not end within %.0f s (%s; the server has %d games)'
                                        % (limit, left, len(server.games)))
                if now - last > stall:
                    raise E.RecordError('nothing came for %.0f s (%s; the server has %d games)'
                                        % (stall, left, len(server.games)))
                time.sleep(0.002)
    finally:
        threads = [(game, getattr(game, 'thread', None)) for game in current['games']]
        for game, thread in threads:           # a battle that is over ends by itself and counts itself in the
            if thread is not None:             # server's book: it must not be cut off by the server being stopped
                thread.join(3)                 # (the thread of its session; one that never had both clients has none)
        for game, thread in threads:           # one that is not over (the sample was given up) is ended as a
            if thread is not None and thread.is_alive():      # stopped server ends it, and waited for for the same reason
                game.force_end(False)
                game.session.cancel()
                thread.join(3)
        for seat in seats:
            seat.close()
        for _ in range(300):                   # the server is told of every line that went
            _pump()
            if not server.online_users:
                break
            time.sleep(0.01)
        server.close()
        server.flush_server()                  # what stopping the server does
        redis.stop()
        _threads_settle(before, _pump)
        qInstallMessageHandler(None)
    if facts is not None:
        facts['bytes'], facts['missed'] = [seat.bytes for seat in seats], [seat.missed for seat in seats]
    return [stream.events for stream in streams]


# ---------------------------------------------------------------- pve: the page's channel
def _pve_factory(real_game, current, animate):
    """What ``main/web_server.py`` makes its battles with, for a recording; with ``animate`` the battle is not
    kept waiting for a beat to be shown (``BattleLog._wait``: timing alone, no message depends on it)."""
    def make_game(*args, **kwargs):
        current['arrived'][:] = [0, 0]        # in place: the computer's seat and the count of the session keep it
        game = real_game(*args, **kwargs)
        game.log.set_latency(0)
        if animate:
            game.log._wait = lambda beats, seconds: None
        current['game'] = game
        current['games'].append(game)
        return game
    return make_game


class _Ear(object):
    """The computer seat's client (``_Sink`` of ``main/web_server.py``): the engine sends it every message too,
    and here they are kept."""

    def __init__(self, stream):
        self.stream = stream

    def set_game(self, game):
        pass

    def recv_msg(self, msg):
        self.stream.msg(msg)


def _pve(sample, plans, animate, limit, stall):
    """The sample through ``/ws/pve``: ``[stream of the computer's seat, stream of the page]``."""
    import main.game as game_mod
    import main.web_server as web_server
    from tools.standins import WsClient

    current = {'games': [], 'arrived': [0, 0]}    # what the seats handed in, by seat: kept for every game
    computer, page_stream = Stream(), Stream()
    before = set(threading.enumerate())      # the threads the sample starts are told by not being among these
    web = web_server.WebServer('127.0.0.1', 0, game_host=None)
    web.start()
    real_game, real_build = web_server.Game, game_mod.build_ai
    seat_class = _computer_class()

    def build(level=None):                     # the computer of the next game: the seat that plays the record
        script, wait, text, seed = current['computer']
        return seat_class(script, wait, text, seed, current['arrived'], computer)

    patchers = [patch.object(web_server, 'Game', _pve_factory(real_game, current, animate)),
                patch.object(game_mod, 'build_ai', build),
                patch.object(web_server, '_Sink', lambda: _Ear(computer))] + _count_sessioned(current['arrived'])
    page = None
    try:
        for patcher in patchers:
            patcher.start()
        page = WsClient(web.port, '/ws/pve')
        if animate:
            page.send({'kind': 'watch', 'on': True})
            page_stream.note('watch', {'on': True})
        started = last = time.time()
        last_mark = None
        for number, (job, script, wait) in enumerate(plans):
            current['computer'] = (script[0], wait[0], job['teams'][0], job['seed'])
            start = {'kind': 'start', 'team': _team(job, 1), 'ai_level': 'random', 'rematch': number > 0}
            page.send(start)
            if number:                         # the next game on the same seat, as a client online asks for it
                page_stream.note('rematch')
            page_stream.note('start', dict((key, start[key]) for key in ('team', 'ai_level', 'rematch')))
            seat = {'next': 0, 'asked': 0, 'pending': False, 'required': None, 'ended': False, 'forfeited': False}

            def mark():                        # what changes when the sample goes on
                return (number, seat['next'], len(page_stream.events), len(computer.events))

            def where():
                return ('game %d: the page was asked %d times, gave %d of %d answers; the computer was asked %d times'
                        % (number + 1, seat['asked'], seat['next'], len(script[1]), current['games'][-1].players[0].asks))

            while not seat['ended']:
                message = page.recv(0.01)
                if message is None:
                    pass
                elif message.get('kind') == 'game':
                    page_stream.msg(message)
                    if message.get('beat') is not None:
                        page.send({'kind': 'presented'})      # the page has shown the beat (at once here)
                    if message.get('action_required') in ASKS:
                        seat['asked'], seat['pending'] = seat['asked'] + 1, True
                        seat['required'] = message.get('action_required')
                    elif message.get('action_required') == END:
                        seat['ended'] = True
                elif message.get('kind') == 'status':
                    raise E.RecordError('the page was told: %s' % message.get('text'))
                else:
                    page_stream.note(str(message.get('kind')), dict((key, value) for key, value in message.items()
                                                                     if key != 'kind'))
                fault = getattr(current['games'][-1].players[0], 'fault', None) if current['games'] else None
                if fault is not None:
                    raise E.RecordError('the computer did not play on: %s' % fault)
                if seat['pending'] and _open(wait[1], current['arrived'], 1, seat['next']):
                    if seat['next'] >= len(script[1]):
                        raise E.RecordError('the page is asked once more, and its script is at its end')
                    want, aid = script[1][seat['next']]
                    if want not in KIND_OF.get(seat['required'], ()):
                        raise E.RecordError('the page is asked for a %s, the script has a %s here'
                                            % (seat['required'], want))
                    if aid is None:
                        raise E.RecordError('the script has the page hand nothing in: not a battle it plays')
                    if aid == E.SURRENDER:
                        page.send({'kind': 'surrender'})
                        page_stream.note('forfeit')
                        seat['forfeited'] = True
                    else:
                        action = _sent(aid)
                        page.send(dict({'kind': 'action'}, **action))
                        page_stream.note('sent', action)
                    seat['next'], seat['pending'] = seat['next'] + 1, False
                now, this = time.time(), mark()
                if this != last_mark:
                    last_mark, last = this, now
                if now > started + limit:
                    raise E.RecordError('the sample did not end within %.0f s (%s)' % (limit, where()))
                if last_mark is not None and now - last > stall:
                    raise E.RecordError('nothing came for %.0f s (%s)' % (stall, where()))
            if not seat['forfeited'] and seat['next'] != len(script[1]):
                raise E.RecordError('the page gave %d of the %d answers the record has, and nobody gave up'
                                    % (seat['next'], len(script[1])))
        page.close()
    finally:
        web.stop()                             # closes what the page holds: its battle is stopped
        _threads_settle(before)
        for patcher in patchers:
            patcher.stop()
    return [computer.events, page_stream.events]


# ---------------------------------------------------------------- the commands
def record(kind, samples, jobs, animate=False, names=(), limit=300.0, stall=60.0, told=None):
    """``[(index, {'streams'})]``: every sample asked for by ``names`` (all when empty), played through the
    server of ``kind``.  ``told`` gets a line per sample."""
    results = []
    for index, sample in enumerate(samples):
        if names and sample['name'] not in names:
            continue
        if kind == 'pve' and sample.get('again') is not None:
            if names:
                raise E.RecordError('%s is a sample of a client that comes back: /ws/pve has no such thing, the '
                                    'battle ends when the page goes' % sample['name'])
            continue
        plans = _plans(sample, jobs)
        started = time.time()
        facts, made = {}, {}
        made['streams'] = _online(sample, plans, limit, stall, facts) if kind == 'online' \
            else _pve(sample, plans, animate, limit, stall)
        if kind == 'online':
            made['bytes'] = facts['bytes']     # what the server wrote each seat, as it was read
        results.append((index, made))
        if told is not None:
            told.append('  %-20s %d game(s), %s messages, %s events, %.0fs%s' % (
                sample['name'], len(plans),
                ' and '.join(str(sum(1 for event in stream if event[0] == 'msg')) for stream in made['streams']),
                ' and '.join(str(len(stream)) for stream in made['streams']), time.time() - started,
                _bytes_tell(facts)))
    return results


def _quietly(work, log):
    """``work`` in an empty directory, with everything the engine and the servers print kept out of the output
    (``--log``: into that file)."""
    here = os.getcwd()
    scratch = tempfile.mkdtemp(prefix='pbe_wire_')      # whatever the servers write goes here, not into the tree
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    os.environ['XDG_RUNTIME_DIR'] = os.path.join(scratch, 'runtime')   # offscreen Qt looks for one and says so
    os.makedirs(os.environ['XDG_RUNTIME_DIR'], exist_ok=True)
    try:
        os.chdir(scratch)
        with open(log, 'a', encoding='utf-8') if log else open(os.devnull, 'w') as sink, \
                contextlib.redirect_stdout(sink):
            return work()
    finally:
        if runtime is None:
            os.environ.pop('XDG_RUNTIME_DIR', None)
        else:
            os.environ['XDG_RUNTIME_DIR'] = runtime
        os.chdir(here)
        shutil.rmtree(scratch, ignore_errors=True)


def _as_json(value):
    """``freeze``'s data with every tuple as the list JSON makes of it: a page is sent JSON, a client on a socket
    the text of the dictionary itself, where the tuples stay."""
    if isinstance(value, dict):
        if set(value) == {'$tuple'}:
            return [_as_json(item) for item in value['$tuple']]
        return dict((key, _as_json(item)) for key, item in value.items())
    if isinstance(value, list):
        return [_as_json(item) for item in value]
    return value


def _full(streams, as_page=False):
    """The streams with every state in full (``full_stream``); ``as_page``: as a wire record is held against one
    of ``ui`` -- without what only a client at a server does, and every tuple as the list JSON makes of it."""
    out = []
    for stream in streams:
        events = E.full_stream(stream)
        if as_page:
            events = [_as_json(event) for event in events if event[0] not in WIRE_ONLY]
        out.append(events)
    return out


def _bytes_tell(made):
    """What a sample's record says of the bytes the server wrote each seat, for the end of a line of report ('' when
    it says nothing: not the game server's)."""
    if 'bytes' not in made:
        return ''
    return '; %s bytes' % ' and '.join('{:,}'.format(n) for n in made['bytes'])


def _brief(value):
    """A value for one line of report: a string in quotes."""
    if isinstance(value, str):
        text = json.dumps(value, ensure_ascii=False)
        return text if len(text) <= 160 else text[:157] + '...'
    return E._short(value)


def _difference(a, b, as_page=False):
    """The line that says where the streams of two records of one sample differ, None when they are the same."""
    found = E.first_difference(_full(a, as_page), _full(b, as_page))
    if found is None:
        return None
    return '[messages] %s: %s against %s' % (E.path_text(found[0])[1:], _brief(found[1]), _brief(found[2]))


def _told_of(event):
    """A message event in a few words."""
    if event[0] != 'msg':
        return event[0]
    return 'a message (action_required %s)' % _brief(event[1].get('action_required'))


def _given_again(again, wire, ui, anew=False):
    """The note on a seat that comes back: what the ``ui`` record ends the stream of that seat with (the message
    it is given again, as that record models it) against what the server gave, and how much more the wire
    record holds of it.  ``wire`` is that record's stream with every state in full, its logins included; ``ui``
    the other record's.

    What the server gave is what came after the client logged in again, behind the line that went (``offline``).
    ``anew``: the record was made through the online protocol's second version; the model of the ``ui`` record is
    the server before it, which gave the seat's last message again -- the ask the client left in both samples.  So
    through the second version a client that had not answered is given its ask first, as before, and one that had
    answered is told to wait and is not given that ask again (former PENDING_ISSUES 95); through the protocol before what
    came was that message again or another one."""
    gone = [i for i, event in enumerate(wire) if event[0] == 'offline']
    after = wire[gone[-1] + 1:] if gone else []
    after = after[1:] if after and after[0][0] == 'login' else after
    first = next((i for i, event in enumerate(after) if event == ui[-1]), None)
    if after and first == 0:
        what = 'the same message again'
    elif anew and after and first is None and again['after'] == 'answered':
        what = '%s -- told to wait, not the ask it had answered again --' % _told_of(after[0])
    elif anew and after and first is None:
        what = '%s, and never the message the ui record has' % _told_of(after[0])
    elif anew and first is not None:
        what = '%s, then %d message(s) the ui record does not hold, then the message it has (%s)' % (
            _told_of(after[0]), first, _told_of(ui[-1]))
    elif again['after'] == 'answered':
        what = ('another one, %s: it had answered and the game played on, and this is the ask the game waits in '
                'now' % (_told_of(after[0]) if after else 'nothing'))
    else:
        what = _told_of(after[0]) if after else 'nothing'
    held = sum(1 for event in wire if event[0] not in WIRE_ONLY)      # what the ui record could hold of it
    return 'seat %d: the ui record ends with what the client is given again; the server gave %s, and then %d more' % (
        again['seat'], what, max(0, held - len(ui)))


def _against_ui(want, got, again, seats=(0, 1), anew=False):
    """``(bad, notes)``: where the streams of a wire record's sample are not those of the ``ui`` record's, and
    what is to be known about a seat that comes back.

    The ``ui`` record ends the stream of a seat that comes back with the message it is given again
    (``equivalence._again``) and plays the battle no further for it; the wire record plays on.  So that stream
    is compared as far as the ``ui`` record holds it, the message given again left out and told instead
    (``_given_again``): by the ``ui`` record it is the ask the client left, while the server gives -- since the
    online protocol's second version (batch 4g) -- what the client missed and then where its seat stands, and
    before it the last message of the seat: the same ask when the game waited for the client, another one when
    it had answered and the game played on.

    ``seats``: the streams to compare.  A record of ``pve`` holds the computer's seat too, but only the page's
    is next to the ``ui`` record's: the game tells a window's seat every time it is asked (``UI_Player.signal``)
    and a computer's seat never (the lines of the log only), while the ``ui`` record's seats are told as a
    window's are."""
    a, b = _full(want['streams'], True), _full(got['streams'], True)
    raw = _full(want['streams'])              # with the logins: where a client that comes back is given what it missed
    bad, notes = [], []
    for pid in (0, 1):
        if pid not in seats:
            asks = sum(1 for event in b[pid] if event[0] == 'msg' and event[1].get('action_required') in ASKS)
            notes.append('seat %d (the computer\'s) is not compared: the game sends it the lines of the log and '
                         'none of the %d asks the ui record\'s seat is sent' % (pid, asks))
            continue
        comes_back = again is not None and again['seat'] == pid
        held = max(0, len(b[pid]) - 1) if comes_back else len(b[pid])     # as far as the ui record holds it
        found = E.first_difference(a[pid][:held], b[pid][:held])
        if found is not None:
            bad.append('seat %d [messages] %s: the wire has %s, the ui record %s' % (
                pid, E.path_text(found[0])[1:], _brief(found[1]), _brief(found[2])))
        if comes_back and held != len(b[pid]):
            notes.append(_given_again(again, raw[pid], b[pid], anew))
    return bad, notes


def cmd_record(args):
    kind = args.command
    samples, jobs = E._ui_spec(E._in_root(E.UI_FILE), E._in_root(E.SCENARIO_FILE))
    if os.path.exists(args.out):
        raise E.RecordError('%s exists: a record is never overwritten, give the new one another name' % args.out)
    wanted = [name.strip() for name in args.only.split(',') if name.strip()]
    unknown = [name for name in wanted if name not in [sample['name'] for sample in samples]]
    if unknown:
        raise E.RecordError('no sample is called %s (the samples: %s)' % (
            ', '.join(unknown), ', '.join(sample['name'] for sample in samples)))
    animate = kind == 'pve' and bool(getattr(args, 'animate', False))
    started, told = time.time(), []
    head = E.manifest(kind, 'engine', jobs, {'samples': samples, 'file': E.UI_FILE, 'scenarios': E.SCENARIO_FILE})
    head.update(format=FORMAT, kind=kind, animate=animate, samples=samples,     # what every line holds, by number
                tool_wire=_digest(os.path.abspath(__file__)), protocol=protocol.VERSION)
    records = _quietly(lambda: record(kind, samples, jobs, animate, wanted, args.timeout, args.stall, told), args.log)
    if not records:
        raise E.RecordError('nothing was recorded')
    E.write_record(args.out, head, records)
    print('Recorded %d samples through %s to %s in %.0fs: %.1f MB' % (
        len(records), WHERE[kind] + (', animated' if animate else ''), args.out, time.time() - started,
        os.path.getsize(args.out) / 1e6))
    for line in told:
        print(line)
    for index, made in records:
        print('  %-20s%s' % (samples[index]['name'], _bytes_tell(made)))
    print('  commit %s, worktree %s, Python %s (%s)' % (
        head['commit'][:7] or '?', head['worktree'][:7], head['python'], head['implementation']))
    if _QT_SAID:
        print('  Qt said %d message(s) while the server ran; the first: %s' % (
            sum(_QT_SAID.values()), next(iter(_QT_SAID))[:200]), file=sys.stderr)
    return 0


def _bytes_before(streams):
    """How many bytes the protocol before the second version wrote each seat for the messages of ``streams``: every
    message as the text of its dictionary and ``^``, as that server wrote it.  (A state has no tuples -- measured
    before batch 4g --, so the record holds it as it was; the length of the text does not depend on the order of
    the keys.)"""
    return [sum(len(str(event[1]).encode('utf-8')) + 1 for event in events if event[0] == 'msg')
            for events in _full(streams)]


def _bytes_told(made, streams):
    """The end of a sample's line in a report: what the server wrote each seat (when the record keeps it), and what
    the protocol before wrote for the same messages."""
    before = ' and '.join('{:,}'.format(n) for n in _bytes_before(streams))
    if 'bytes' not in made:
        return ';  the protocol before wrote %s bytes' % before
    return ';  the server wrote %s bytes (the protocol before: %s)' % (
        ' and '.join('{:,}'.format(n) for n in made['bytes']), before)


def _login_at(events):
    """Where the last login of a full stream stands: the index of the event after it (None: there is no login)."""
    logins = [i for i, event in enumerate(events) if event[0] == 'login']
    return logins[-1] + 1 if logins else None


def _declared_of_4g(sample, jobs, want, got, args):
    """``(bad, notes)`` for a sample of a client that comes back after it answered, in a record of the protocol before
    the second version played through the second.  The differences batch 4g declared for it are looked for, and
    nothing else may be there (``docs/plans/STAGE4_SESSION.md``, 4g).

    ``rest`` is what the seat is sent when the sample is played without anyone going away, from the place the line
    went.  What came while the client was away decides the shape:
    - the game played on: the server before gave the seat's last message again (its next ask, or the end) and what
      came before it was lost; now the client is given all of ``rest`` -- the messages it missed are the declared
      difference -- and the old record must hold ``rest`` from that ask or end on;
    - the game waited for the other seat: the old record holds the ask the client had answered again; now the client
      is told to wait with the state of that ask, not asked again (former PENDING_ISSUES 95), and then gets ``rest``.
    Either way the other seat is the same, this one the same up to its login again, and the play without a return
    the same as the old record up to the place the line went.
    """
    seat, name = sample['again']['seat'], sample['name']
    other = _difference([want['streams'][1 - seat]], [got['streams'][1 - seat]])
    if other is not None:
        return ['seat %d %s' % (1 - seat, other)], []
    old, new = _full(want['streams'])[seat], _full(got['streams'])[seat]
    at = _login_at(old)
    gone = max((i for i, event in enumerate(old) if event[0] == 'offline'), default=-1)
    if (at is None or gone < 0 or at != gone + 2 or at >= len(old) or at >= len(new) or old[:at] != new[:at]):
        return ['seat %d: not the difference batch 4g declared: the streams are not the same up to the login again'
                % seat], []
    plain = _quietly(lambda: record('online', [dict(sample, again=None)], jobs, False, [name], args.timeout,
                                    args.stall), args.log)
    plain_seat = _full(plain[0][1]['streams'])[seat]
    if plain_seat[:gone] != old[:gone]:
        return ['seat %d: not the difference batch 4g declared: up to the place its line went it is not what the '
                'seat is sent when nobody goes away' % seat], []
    rest = plain_seat[gone:]
    where = next((i for i, event in enumerate(rest) if event[0] == 'msg'
                  and event[1].get('action_required') in ASKS + (END,)), None)
    if where is not None and new[at:] == rest and old[at:] == rest[where:]:
        return [], ['%s seat %d: the difference batch 4g declared -- after its login the client is given the %d '
                    'message(s) it missed before the ask the protocol before gave again, and from there it is what '
                    'the seat is sent when nobody goes away' % (name, seat, where)]
    asks = [event for event in old[:gone] if event[0] == 'msg' and event[1].get('action_required') in ASKS]
    told = new[at]
    if (asks and told[0] == 'msg' and told[1].get('action_required') not in ASKS + (END,)
            and told[1]['state'] == asks[-1][1]['state'] and new[at + 1:] == rest and old[at:] == [asks[-1]] + rest):
        return [], ['%s seat %d: the difference batch 4g declared -- after its login the client is told to wait, not '
                    'given the ask it answered again, and from there it is what the seat is sent when nobody goes '
                    'away' % (name, seat)]
    return ['seat %d: not the difference batch 4g declared: from its login again on it is neither what a client that '
            'missed messages is given nor what one that is told to wait is given, or the old record is not what the '
            'protocol before made of the same play' % seat], []


def cmd_verify(args):
    started = time.time()
    head, recorded = read_wire(args.infile)
    samples, jobs, kind, animate = head['samples'], head['jobs'], head['kind'], bool(head.get('animate'))
    version = head.get('protocol', 1)          # a record that does not say was made through the protocol before
    names = [samples[index]['name'] for index, _ in recorded]
    told, sizes = [], []
    played = dict(_quietly(lambda: record(kind, samples, jobs, animate, names, args.timeout, args.stall, told),
                           args.log))
    same, declared, said, notes = 0, 0, [], []
    for index, want in recorded:
        if index not in played:
            raise E.RecordError('%s: sample %d was not played again' % (args.infile, index))
        got, name = played[index], samples[index]['name']
        again = samples[index].get('again')
        line = _difference(want['streams'], got['streams'])
        if line is None:
            same += 1
        elif (version != protocol.VERSION and kind == 'online' and again is not None
              and again['after'] == 'answered'):
            bad, told_ = _declared_of_4g(samples[index], jobs, want, got, args)
            notes.extend(told_)
            if bad:
                said.extend(bad)
            else:
                declared += 1
        else:
            said.append('%s %s' % (name, line))
        if 'bytes' in got and 'bytes' in want and want['bytes'] != got['bytes']:
            said.append('%s: the server wrote %s bytes, the record has %s' % (
                name, ' and '.join(str(n) for n in got['bytes']), ' and '.join(str(n) for n in want['bytes'])))
        sizes.append('  %-20s%s' % (name, _bytes_told(got, want['streams'])))
    print('%s: %d samples, %d same%s, %d differ  (%s, %s, protocol %s, %.0fs)' % (
        os.path.basename(args.infile), len(recorded), same,
        ', %d the same but for the difference batch 4g declared' % declared if declared else '', len(said),
        WHERE[kind] + (', animated' if animate else ''), head['commit'][:7] or 'no commit', version,
        time.time() - started))
    for line in told:
        print(line)
    for line in sizes:
        print(line)
    for line in notes:
        print('  ' + line)
    for line in said[:args.show]:
        print('  ' + line)
    return 1 if said else 0



def cmd_compare(args):
    head_a, a = read_wire(args.a)
    ui = _is_ui(args.b)
    head_b, b = E.read_record(args.b) if ui else read_wire(args.b)
    if not ui and head_b['kind'] != head_a['kind']:
        raise E.RecordError('%s was made through %s and %s through %s: they are not next to each other'
                            % (args.a, WHERE[head_a['kind']], args.b, WHERE[head_b['kind']]))
    same, bad, notes = 0, [], []
    for index, want in a:
        name = head_a['samples'][index]['name']
        if ui:
            got = next((record for i, record in b if head_b['samples'][i]['name'] == name), None)
        else:
            got = dict(b).get(index)
            if got is not None and head_b['samples'][index]['name'] != name:
                got = None
        if got is None:
            bad.append('%s: not in the other record' % name)
        elif ui:
            lines, told = _against_ui(want, got, head_a['samples'][index].get('again'),
                                      (1,) if head_a['kind'] == 'pve' else (0, 1), head_a.get('protocol', 1) != 1)
            bad.extend('%s %s' % (name, line) for line in lines)
            notes.extend('%s %s' % (name, line) for line in told)
            if not lines:
                same += 1
        else:
            line = _difference(want['streams'], got['streams'])
            if line is None:
                same += 1
            else:
                bad.append('%s %s' % (name, line))
    print('%s against %s: %d samples, %d same, %d differ' % (
        os.path.basename(args.a), os.path.basename(args.b), len(a), same, len(a) - same))
    for line in notes:
        print('  ' + line)
    for line in bad[:args.show]:
        print('  ' + line)
    return 1 if len(a) - same else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command')
    for kind in KINDS:
        one = commands.add_parser(kind, help='record the samples through %s' % WHERE[kind])
        one.add_argument('out', help='the record to write (JSON lines; .gz to gzip); never overwritten')
        one.add_argument('--only', default='', help='these samples only, by name, comma separated')
        if kind == 'pve':
            one.add_argument('--animate', action='store_true',
                             help='the page asked to animate the battle: it is sent beats (needs the assets of the tree)')
        one.add_argument('--timeout', type=float, default=300.0, help='seconds a sample may take (default 300)')
        one.add_argument('--stall', type=float, default=60.0,
                         help='seconds without anything new before a sample is given up (default 60)')
        one.add_argument('--log', default='', help='where what the engine and the servers print goes (default: nowhere)')
    check = commands.add_parser('verify', help='play a record again through its server and compare')
    check.add_argument('infile', help='a record of this tool')
    check.add_argument('--timeout', type=float, default=300.0)
    check.add_argument('--stall', type=float, default=60.0)
    check.add_argument('--show', type=int, default=20, help='how many differences to list')
    check.add_argument('--log', default='')
    both = commands.add_parser('compare', help='two records side by side: two of this tool, or one and a record of ui')
    both.add_argument('a')
    both.add_argument('b')
    both.add_argument('--show', type=int, default=20)
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    try:
        if args.command == 'verify':
            return cmd_verify(args)
        if args.command == 'compare':
            return cmd_compare(args)
        return cmd_record(args)
    except E.RecordError as exc:
        print('STOP: %s' % exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
