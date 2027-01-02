"""The online protocol of the battle server, version 2: the frames, how they are read and written, checked and
limited (``docs/ONLINE_PROTOCOL.md``).  The only place that knows what is on the wire between a client and
``net/server.py``: the desktop client (``app/desktop.py``), the gateway of the page (``app/web_server.py``),
the server itself and ``tools/wire.py`` all come through here.

What a frame is: UTF-8 JSON on one line, ended by a newline; an object whose ``type`` says which of the protocol's it
is.  Nothing is ever evaluated: what comes in is parsed by ``json`` or dropped (former PENDING_ISSUES 72).

Three things are here besides the codecs:

* ``Outgoing``: what the server sends one seat, numbered from 1 and kept, so that a client that comes back is given
  what it missed (``since``);
* ``Messages``: what a client does with the frames -- the messages the window was always given, one by one, the
  same for the desktop window, the page's gateway and the tool that records the wire;
* ``frame_of``: the frame the server makes of a message of the game.

Nothing here imports Qt, the server, the window or the engine's objects: ``net.ids.Signal`` and plain data.
"""

import collections
import json


from net.ids import Signal


VERSION = 2
MAX_CLIENT_FRAME = 64 * 1024               # bytes of one frame a client sends, the end of the line not counted
MAX_SERVER_FRAME = 1024 * 1024             # bytes of one frame a client takes from the server
KEPT_FRAMES, KEPT_BYTES = 1024, 8 * 1024 * 1024    # what the server keeps of what it sent a seat
LOGIN_WAIT = 30.0                          # seconds a connection has to send its login frame

KINDS = ('lead', 'move', 'switch')         # what a seat is asked for: its first Pokemon; a move or a switch for the
SIGNAL_OF = {'lead': Signal.Switch, 'move': Signal.Move, 'switch': Signal.Switch_in_turn}   # turn; a switch forced inside it
KIND_OF = dict((signal, kind) for kind, signal in SIGNAL_OF.items())
END = Signal.End
OUTCOMES = ('decided', 'surrender', 'aborted', 'crash', 'cancelled')
REASONS = ('version', 'login', 'name', 'password', 'tier')
CLIENT_FRAMES = ('login', 'answer', 'surrender', 'rematch')
SERVER_FRAMES = ('refused', 'hello', 'events', 'request', 'resume', 'end', 'notice')
NEW_LINE = b'\n'
OLD_LOGIN = b'$'                           # how the protocol before this one began its login line


class BadFrame(Exception):
    """A line that is not a frame of the protocol; ``args[0]`` says in a word what it is not."""

    def __init__(self, what):
        Exception.__init__(self, what)


class TooLong(Exception):
    """The unfinished end of what came over a connection is longer than a frame may be."""


# ---------------------------------------------------------------- codecs
def _no_constant(name):
    raise ValueError('a number JSON does not have: %s' % name)


def dumps(value):
    """The text of a frame: JSON on one line.  ``ValueError`` for a NaN or an infinity -- it is an error the moment it
    is written, nothing goes on the wire (docs/plans/STAGE4_SESSION.md, section 7); ``TypeError`` for what JSON
    cannot hold."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def encode(frame):
    """``frame`` as it goes on the wire: its JSON and the end of the line."""
    return dumps(frame).encode('utf-8') + NEW_LINE


def decode(line):
    """The frame in ``line`` (bytes or text, without the end of the line).  ``BadFrame`` for what is not one: not UTF-8,
    not JSON of one line, not an object, a ``type`` that is none of the protocol's, a NaN or an infinity."""
    if isinstance(line, bytes):
        try:
            line = line.decode('utf-8')
        except UnicodeDecodeError:
            raise BadFrame('utf-8')
    try:
        frame = json.loads(line, parse_constant=_no_constant)
    except ValueError:
        raise BadFrame('json')
    if not isinstance(frame, dict):
        raise BadFrame('object')
    if frame.get('type') not in CLIENT_FRAMES + SERVER_FRAMES:
        raise BadFrame('type')
    return frame


class Lines(object):
    """Splits what comes over a connection into the lines frames are, keeping the unfinished end until the rest of it
    comes.  ``limit``: how long that end may be -- a frame longer than any of the protocol's is not waited for to the
    end (``TooLong``)."""

    def __init__(self, limit):
        self.limit, self.buf = limit, b''

    def feed(self, data):
        """The whole lines ``data`` completes (without their ends, as bytes, a ``\\r`` before the end left out):
        ``TooLong`` when more than ``limit`` bytes are held unfinished."""
        self.buf += data
        out = []
        while True:
            end = self.buf.find(NEW_LINE)
            if end < 0:
                break
            line, self.buf = self.buf[:end], self.buf[end + 1:]
            out.append(line[:-1] if line.endswith(b'\r') else line)
        if len(self.buf) > self.limit:
            self.buf = b''
            raise TooLong()
        return out

    def starts_with_old_login(self):
        """Whether what came begins like the login line of the protocol before this one (which has no end of line)."""
        return self.buf.startswith(OLD_LOGIN)


# ---------------------------------------------------------------- the frames a client sends
def _whole(value):
    """``value`` when it is a whole number (a ``bool`` is none here), else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def login(version, user, password, team, game=None, seq=None):
    """The frame a client logs in with: the version it speaks, its name, its password and its team in the wire form.
    One that comes back to its battle names the battle (``game``) and the number of the last frame it dealt with
    (``seq``): it is given what came after that, not all that was kept."""
    frame = {'type': 'login', 'version': version, 'user': user, 'password': password, 'team': team}
    if game is not None:
        frame['game'], frame['seq'] = game, seq
    return frame


def read_login(frame):
    """``(version, user, password, team, game, seq)`` of a ``login`` frame; ``BadFrame('login')`` for what is not one.
    The version is given as it is: whether it is one the server speaks is the server's to say."""
    if not isinstance(frame, dict) or frame.get('type') != 'login':
        raise BadFrame('login')
    version = _whole(frame.get('version'))
    user, password, team = frame.get('user'), frame.get('password'), frame.get('team')
    if (version is None or not isinstance(user, str) or not 1 <= len(user) <= 256
            or not isinstance(password, str) or len(password) > 1024 or not isinstance(team, str)):
        raise BadFrame('login')
    game, seq = frame.get('game', None), frame.get('seq', None)
    if game is None and 'seq' not in frame:
        return version, user, password, team, None, None
    if _whole(game) is None or _whole(seq) is None or game < 0 or seq < 0:
        raise BadFrame('login')
    return version, user, password, team, game, seq


def read_answer(frame):
    """``(game, request, action)`` of an ``answer`` frame that is well formed -- the battle it is for, the number of
    the request it answers, and an action of two whole numbers where a move's go --; None for any other."""
    if not isinstance(frame, dict) or frame.get('type') != 'answer':
        return None
    game, request, action = _whole(frame.get('game')), _whole(frame.get('request')), frame.get('action')
    if game is None or request is None or not isinstance(action, dict) or set(action) != {'type', 'item'}:
        return None
    kind, item = _whole(action['type']), _whole(action['item'])
    if kind is None or item is None or not (0 <= kind <= 4 and 0 <= item <= 5):
        return None
    return game, request, {'type': kind, 'item': item}


def read_surrender(frame):
    """The battle a ``surrender`` frame is for, None for any other frame or one without a battle."""
    if not isinstance(frame, dict) or frame.get('type') != 'surrender':
        return None
    game = _whole(frame.get('game'))
    return game if game is not None and game >= 0 else None


def read_rematch(frame):
    """``(game, team)`` of a ``rematch`` frame (``team`` None when it names none: the random team), None for any other
    frame."""
    if not isinstance(frame, dict) or frame.get('type') != 'rematch':
        return None
    game, team = _whole(frame.get('game')), frame.get('team', None)
    if game is None or game < 0 or (team is not None and not isinstance(team, str)):
        return None
    return game, team


# ---------------------------------------------------------------- the frames the server sends
def refused(reason, user=None, detail=None):
    """The frame that turns a client away, and the sentence the server said before this protocol (``text``): the
    reasons are those of the server's refusals before, one word each (plus ``tier`` for disallowed tier matchups)."""
    if reason == 'tier' and detail:
        text = str(detail)
    else:
        text = {'version': 'This server speaks the online protocol version %d: update your client' % VERSION,
                'login': 'Invalid login frame',
                'name': 'User: %s is already online!' % user,
                'password': 'Wrong Password for user: %s!' % user,
                'tier': detail or 'Team tier is not allowed in the requested matchmaking tier'}[reason]
    return {'type': 'refused', 'reason': reason, 'text': text}


def old_client_line(reason, user=None):
    """What a client of the protocol before this one is turned away with: the line that protocol began with a ``~``,
    which its window shows as it is (it cannot read a frame)."""
    return ('~' + refused(reason, user)['text']).encode('utf-8')


def hello(game, seat):
    return {'type': 'hello', 'game': game, 'seat': seat}


def notice(text):
    return {'type': 'notice', 'text': text}


def legal_json(legal):
    """What a seat may hand in now (``engine.legality.legal``) as the data of a frame."""
    return {'moves': [{'may': choice.may, 'why': choice.why} for choice in legal.moves],
            'mega': bool(legal.mega), 'z': [bool(on) for on in legal.z], 'struggle': bool(legal.struggle),
            'switch': {'may': legal.switch.may, 'why': legal.switch.why},
            'bench': [{'may': choice.may, 'why': choice.why} for choice in legal.bench]}


def outcome_json(outcome):
    """How a game ended (``session.session.Outcome``) as the data of a frame: ``winner`` and ``loser`` are the seats,
    None where there is none; ``by`` the seat that gave up or could not answer.  Data of that form already is given as it
    is."""
    if isinstance(outcome, dict):
        return dict(outcome)
    return {'kind': outcome.kind, 'winner': outcome.winner, 'loser': outcome.loser, 'by': outcome.by}


def end(outcome=None, state=None):
    """The frame that says the battle is over: with the state of that moment when it can be written, with how it
    ended when that is known already."""
    frame = {'type': 'end'}
    if state is not None:
        frame['state'] = state
    frame['outcome'] = None if outcome is None else outcome_json(outcome)
    return frame


def resume(game, seat, seq, ask, answered, state):
    """The frame a client that comes back is given after what it missed: its battle and seat, the number of the last
    frame of its stream (``seq``: the frame itself is numbered by none), the request open now with what it may hand in
    (``None`` when it is asked for nothing), whether it answered that request itself, and the state as it stands."""
    return {'type': 'resume', 'game': game, 'seat': seat, 'seq': seq, 'request': ask, 'answered': bool(answered),
            'state': state}


def waited_for(resume_frame):
    """The request a client that comes back is still waited for, read off the ``resume`` that ends what it is given
    again: the number of its open ask when it did not answer it, None otherwise.  It is the one ``request`` frame that
    is given again to the client (``Outgoing.since``)."""
    ask = resume_frame['request']
    return ask['id'] if ask is not None and not resume_frame['answered'] else None


def frame_of(message, request=None, legal=None, outcome=None):
    """The frame the server sends for a message the game gives a seat (``Game.send_log``, ``send_beat``, ``update``):
    ``events`` for a line of the log with the state as it is then, ``request`` when the seat is asked (``request`` is
    the number of the ask, ``legal`` what the seat may hand in), ``end`` for the signal that the battle is over (with
    the state of that moment, and ``outcome`` when the session wound the game up already)."""
    required, state = message.get('action_required'), message.get('state')
    if required in KIND_OF:
        return {'type': 'request', 'request': {'id': request, 'kind': KIND_OF[required]}, 'legal': legal, 'state': state}
    if required == END:
        return end(outcome, state)
    frame = {'type': 'events', 'log': message.get('log'), 'state': state}
    if message.get('beat') is not None:
        frame['beat'] = message['beat']
    return frame


# ---------------------------------------------------------------- the server's side of a seat
class Outgoing(object):
    """What the server sends one seat: every frame numbered (``seq``, from 1) and kept, oldest first, up to ``keep``
    frames and ``size`` bytes -- what a client that comes back is given again (``since``).  ``add`` is called by whoever
    sends: the thread of the battle for what the game tells the seat.  A frame that cannot be written (a state with a
    NaN) is not numbered and not kept, and the error is the caller's to deal with."""

    def __init__(self, keep=KEPT_FRAMES, size=KEPT_BYTES):
        self.keep, self.size_limit = keep, size
        self.seq = 0                       # the number of the last frame added
        self.kept = collections.deque()    # ``(number, bytes)`` of the frames still kept, oldest first
        self._requests = {}                # the number of each ``request`` frame kept -> the number of its request
        self.size = 0
        self.ask = None                    # ``{'id', 'kind', 'legal'}`` of the request last sent to the seat, None before any
        self.outcome = None                # the outcome the last ``end`` frame named
        self._with_state = None            # the last frame that had a state, as it was written

    def add(self, frame):
        """Number ``frame``, write it and keep it: the bytes to put on the wire."""
        frame = dict(frame)
        frame['seq'] = self.seq + 1
        cell = encode(frame)               # ValueError, TypeError: nothing of it is kept
        self.seq += 1
        if frame['type'] == 'request':
            self.ask = dict(frame['request'], legal=frame.get('legal'))
            self._requests[frame['seq']] = frame['request']['id']
        elif frame['type'] == 'end':
            self.outcome = frame.get('outcome')
        if 'state' in frame:
            self._with_state = cell
        self.kept.append((frame['seq'], cell))
        self.size += len(cell)
        while len(self.kept) > self.keep or self.size > self.size_limit:
            number, gone = self.kept.popleft()   # not ``cell``: the frame added is what is given back
            self.size -= len(gone)
            self._requests.pop(number, None)
        return cell

    def since(self, seq, ask=None):
        """The kept frames after number ``seq``: ``[(number, bytes)]``, oldest first; every one kept when ``seq`` is
        None.  A ``request`` frame is among them only when ``ask`` is the number of its request (``waited_for``): the
        ask the client that comes back is still waited for, which it is given again with the rest.  No other request
        is given again, whatever ``seq`` says: a window keeps what it was asked last until a message says otherwise,
        and the ``resume`` that ends what a client is given again says nothing about an ask it answered -- a page that
        was reloaded after it answered was asked again, and a click on a lit button went nowhere."""
        kept = self.kept if seq is None else [cell for cell in self.kept if cell[0] > seq]
        return [cell for cell in kept if cell[0] not in self._requests or self._requests[cell[0]] == ask]

    def last(self):
        """The last frame kept, as it was before it was written; None when nothing is."""
        if not self.kept:
            return None
        return json.loads(self.kept[-1][1].decode('utf-8'))

    def last_state(self):
        """The state of the last frame that had one, as it was written (plain data: nothing of it is the battle's
        own); None when no frame had one."""
        return None if self._with_state is None else json.loads(self._with_state.decode('utf-8'))['state']


# ---------------------------------------------------------------- the client's side
class Messages(object):
    """What a client does with the frames of the server: the messages the window was always given, one frame at a time
    (``take``) -- a dict is a message of the game (``state``, ``log``, ``action_required``: what ``Client_UI.add_log``
    and the page's ``battle.js`` read), a string a line for the window ("Server: ..."), None nothing.

    ``end`` ends the messages of a battle: the first of a battle is the signal the window always got (its state is
    the one in the frame, or the last the client had when the frame has none -- a state that could not be written);
    a second one only tells how the battle ended (``outcome``).  ``resume`` comes to a client that comes back, after
    what it missed: it is asked again only for a request whose frame it was not given (the window lost it with the
    line: ``forget``), and it is told to wait when it answered the request that is open (former PENDING_ISSUES 95).

    ``resume`` ends what a client that comes back is given, after what it missed.  What the server before this one did
    for such a client was to send its seat's last message again: here the client gets what it missed, and the
    ``resume`` gives it once more only what the window lost with the line (``forget``) and what it missed did not bring
    back -- the state it was shown last, the end of the battle, or the ask it is still waited for.

    ``seq`` is the number of the last frame dealt with: it goes into the ``login`` of a client that comes back.
    """

    def __init__(self):
        self.seq = 0                   # the last frame dealt with
        self.game = self.seat = None   # the battle and the seat, as ``hello`` or ``resume`` named them
        self.asked = None              # the number of the request whose frame was handed on last
        self.state = None              # the last state handed on
        self.over = False              # an ``end`` of the battle came
        self.outcome = None            # how the battle ended, once the server said so

    def login(self, user, password, team):
        """The frame this client logs in with: naming the battle and the frame it stopped at when it was in one."""
        if self.game is None:
            return login(VERSION, user, password, team)
        return login(VERSION, user, password, team, self.game, self.seq)

    def forget(self):
        """The window lost what it was shown (the line went): an ask it was shown is shown no more."""
        self.asked = self.state = None

    def take(self, frame):
        """The message ``frame`` stands for; None when it stands for none or is not a frame as it should be (nothing
        of the client's changes then)."""
        if not isinstance(frame, dict):
            return None
        kind = frame.get('type')
        if kind in ('refused', 'notice'):
            text = frame.get('text')
            return text if isinstance(text, str) else None
        if kind == 'hello':
            game, seat = frame.get('game'), frame.get('seat')
            if _whole(game) is None or _whole(seat) is None:
                return None
            # a battle of its own: its frames are numbered from 1, nothing is asked and it is not over
            # (a rematch: the battle before ended, and its end was handed on)
            self.game, self.seat, self.seq = game, seat, 0
            self.asked = self.state = self.outcome = None
            self.over = False
            return None
        if kind == 'resume':
            return self._resume(frame)
        seq = frame.get('seq')
        if kind not in ('events', 'request', 'end') or _whole(seq) is None:
            return None
        state = frame.get('state')
        if kind == 'events':
            if not isinstance(state, dict):
                return None
            self.seq, self.state = seq, state
            message = {'state': state, 'log': frame.get('log'), 'action_required': None}
            if frame.get('beat') is not None:
                message['beat'] = frame['beat']
            return message
        if kind == 'end':
            self.seq = seq
            if not self.over:
                self.over, self.outcome = True, frame.get('outcome')
                if isinstance(state, dict):
                    self.state = state
                if not isinstance(self.state, dict):
                    return None          # nothing to show the end of: no state ever came
                return {'state': self.state, 'log': '', 'action_required': END}
            self.outcome = frame.get('outcome')
            return None
        request = frame.get('request')
        if (not isinstance(state, dict) or not isinstance(request, dict) or request.get('kind') not in KINDS
                or _whole(request.get('id')) is None):
            return None
        self.seq, self.state, self.asked = seq, state, request['id']
        return {'state': state, 'log': '', 'action_required': SIGNAL_OF[request['kind']]}

    def _resume(self, frame):
        game, seat, seq = frame.get('game'), frame.get('seat'), frame.get('seq')
        ask, answered = frame.get('request'), frame.get('answered') is True
        if (_whole(game) is None or _whole(seat) is None or _whole(seq) is None
                or (ask is not None and (not isinstance(ask, dict) or ask.get('kind') not in KINDS
                                         or _whole(ask.get('id')) is None))):
            return None
        shown = self.state                 # what the window was shown last: None when it forgot it (``forget``)
        state = frame.get('state')
        state = state if isinstance(state, dict) else shown
        if ask is not None and state is None:
            return None                  # asked, and no state to ask with: not as it should be
        self.game, self.seat, self.seq = game, seat, max(self.seq, seq)
        if ask is None:
            # asked for nothing: the state again only when the window lost it and nothing it was given since brought
            # one back -- with the end of the battle when that came while it was away (as the last message of its
            # seat, which said so, was sent again before)
            if shown is not None or state is None:
                return None
            self.state = state
            return {'state': state, 'log': '', 'action_required': END if self.over else None}
        if answered:
            # former PENDING_ISSUES 95: it answered the request that is open and the battle waits for the other seat: it is
            # not asked again, whatever ask it was given in what it missed -- told to wait
            self.state, self.asked = state, None
            return {'state': state, 'log': '', 'action_required': None}
        if ask['id'] == self.asked:
            return None                  # it was given the ask in what it missed: nothing to add
        self.state, self.asked = state, ask['id']
        return {'state': state, 'log': '', 'action_required': SIGNAL_OF[ask['kind']]}


class Reader(object):
    """The frames that come over a connection, as they come: what is not a frame of the protocol is left out, as the
    gateway of the page always left out what it could not read.  ``TooLong`` when the unfinished end outgrows a frame."""

    def __init__(self, limit=MAX_SERVER_FRAME):
        self.lines = Lines(limit)

    def feed(self, data):
        frames = []
        for line in self.lines.feed(data):
            try:
                frames.append(decode(line))
            except BadFrame:
                pass                      # not a frame of the protocol: left out, as it comes
        return frames

    def left(self):
        """The end that is not a whole line yet."""
        return self.lines.buf


__all__ = ['VERSION', 'MAX_CLIENT_FRAME', 'MAX_SERVER_FRAME', 'KEPT_FRAMES', 'KEPT_BYTES', 'LOGIN_WAIT', 'KINDS',
           'SIGNAL_OF', 'KIND_OF', 'END', 'OUTCOMES', 'REASONS', 'CLIENT_FRAMES', 'SERVER_FRAMES', 'BadFrame',
           'TooLong', 'dumps', 'encode', 'decode', 'Lines', 'login', 'read_login', 'read_answer', 'read_surrender',
           'read_rematch', 'refused', 'old_client_line', 'hello', 'notice', 'legal_json', 'outcome_json', 'end',
           'resume', 'waited_for', 'frame_of', 'Outgoing', 'Messages', 'Reader']
