"""The file of a replay: the message stream of a seat, one message a line, in JSON (stage 4 of the refactor, batch 4i).

Until the batch a replay was a pickle of the list of the window's snapshots, with no version in it (PENDING_ISSUES
74): the data structures change and an old file no longer opens the way it was saved; and a file from somebody else
runs what is in it when it is opened.  Now a file is text that can be read:

    line 1      the header, one JSON object: ``{"format": "pbe-replay", "version": 1, "seat": <the seat's name or
                null>, "program": <the version of the program that wrote it, or null>, "messages": <how many follow>}``
    line 2 ...  one message a line, as the seat was given it: ``{"state": ..., "log": ..., "action_required": ...}``
                and ``"beat"`` where the message has one (a replay saved while the window animated)

The whole file may be gzipped; which it is, is told by the two first bytes (``1f 8b``), never by its name.  The
programs save ``.pbr.gz`` (``SAVE_SUFFIX``: gzip cuts a replay by the order of magnitude, since a whole state comes
with every message); ``.pbr`` is the plain form, for reading one line by line.  A number that is not a number (NaN, an
infinity) has no place in JSON: a state that holds one is not saved, and ``ReplayError`` says so -- nothing is left
on disk that could not be read back.  Nothing here needs PyQt5.  ``tools/convert_replay.py`` turns a file of the old
format into one of this; it alone reads pickle.

    header, snapshots = read(path)             # ReplayError, with the reason in its text
    write(path, snapshots, seat='BJK')         # the path ends in .pbr or .pbr.gz; returns the header
"""
import gzip
import json
import os
import zlib

FORMAT = 'pbe-replay'
VERSION = 1
EXTENSIONS = ('.pbr', '.pbr.gz')
SAVE_SUFFIX = '.pbr.gz'                 # what the two clients save
KEYS = ('state', 'log', 'action_required', 'beat')      # what a message of a seat holds; in this order in a line
OLD_FORMAT = ('This file is a replay of the old format (a pickle, .pkl). Convert it first with '
              '"python tools/convert_replay.py <the file>"; the converted file opens.')
MAX_BYTES = 64 * 1024 * 1024            # a file (unfolded) is not read past this
MAX_NODES = 8000000                     # the values a replay may hold; a battle of 400 moves holds about a million


class ReplayError(Exception):
    """A replay could not be read or could not be saved; the reason is the text."""


def valid_replay_snapshots(data):
    """Whether ``data`` is a replay: a non-empty list of snapshots (messages), each a dict with a ``state``.  What both
    clients accept (``ui.battle_window.valid_replay_snapshots`` and ``main.web_server.valid_snapshots`` are this)."""
    if not isinstance(data, list) or not data:
        return False
    for snap in data:
        if not isinstance(snap, dict) or 'state' not in snap:
            return False
    return True


def program_version(root=None):
    """The commit the program runs from (12 signs), read from ``.git`` under ``root`` (the repository of this module
    unless given) by this module: no command is run, and a worktree has its own ``.git`` file.  ``None`` where it
    cannot be known -- a build that is not run from a repository."""
    if root is None:
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
    dot = os.path.join(root, '.git')
    try:
        if os.path.isfile(dot):
            with open(dot, encoding='utf-8') as handle:
                gitdir = handle.read().strip()[len('gitdir:'):].strip()
        else:
            gitdir = dot
        with open(os.path.join(gitdir, 'HEAD'), encoding='utf-8') as handle:
            head = handle.read().strip()
        if not head.startswith('ref: '):
            return head[:12] or None
        name = head[len('ref: '):]
        common = gitdir
        try:
            with open(os.path.join(gitdir, 'commondir'), encoding='utf-8') as handle:
                common = os.path.normpath(os.path.join(gitdir, handle.read().strip()))
        except OSError:
            pass
        for base in (gitdir, common):
            try:
                with open(os.path.join(base, name), encoding='utf-8') as handle:
                    return handle.read().strip()[:12] or None
            except OSError:
                continue
        for base in (gitdir, common):                # a ref that was not loosened yet: in packed-refs
            try:
                with open(os.path.join(base, 'packed-refs'), encoding='utf-8') as handle:
                    for line in handle:
                        sha, _, ref = line.strip().partition(' ')
                        if ref == name:
                            return sha[:12] or None
            except OSError:
                continue
    except (OSError, ValueError, IndexError):
        return None
    return None


def header_of(snapshots, seat=None, program=None):
    """The first line: ``program`` is the version of the program (``program_version()`` unless given -- the converter
    names the file it converted)."""
    return {'format': FORMAT, 'version': VERSION, 'seat': seat if isinstance(seat, str) and seat else None,
            'program': program_version() if program is None else program, 'messages': len(snapshots)}


def count_nodes(data, limit=None):
    """How many values ``data`` holds, a shared one counted as often as it is met; ``ValueError`` past ``limit``
    (``MAX_NODES`` unless given).  Written out, a value that is met twice is there twice: the bound is on what the
    file says.  ``main.web_server.count_nodes`` is this, with the limit of that module."""
    if limit is None:
        limit = MAX_NODES
    count = 0
    stack = [data]
    while stack:
        value = stack.pop()
        count += 1
        if count > limit:
            raise ValueError('the replay holds more than %d values' % limit)
        if type(value) is dict:
            stack.extend(value.keys())
            stack.extend(value.values())
        elif type(value) in (list, tuple):
            stack.extend(value)
    return count


def line_of(snap):
    """One message as it is written: what it holds of ``KEYS``, in that order, and nothing else (the
    converter of the old format keeps this of a snapshot of an old file)."""
    out = {}
    for key in KEYS:
        if key in snap:
            out[key] = snap[key]
    return out


def _not_a_number(name):
    raise ValueError('%s has no place in a replay' % name)


def dumps(snapshots, seat=None, program=None):
    """The replay as text (bytes, UTF-8), header first: ``header_of`` then one line a message."""
    if not valid_replay_snapshots(snapshots):
        raise ReplayError('a replay is a non-empty list of messages, each with a state')
    try:
        count_nodes(snapshots)
    except ValueError as e:
        raise ReplayError(str(e))
    try:
        lines = [json.dumps(header_of(snapshots, seat, program), ensure_ascii=False, allow_nan=False,
                            separators=(',', ':'))]
        lines += [json.dumps(line_of(snap), ensure_ascii=False, allow_nan=False, separators=(',', ':'), sort_keys=False)
                  for snap in snapshots]
    except ValueError as e:                        # NaN, an infinity
        raise ReplayError('the replay holds a number that is not a number (NaN or an infinity): it cannot be saved (%s)'
                          % (e,))
    except TypeError as e:                         # a value JSON has no place for (a set, bytes, an object)
        raise ReplayError('the replay holds a value that cannot be written as JSON (%s): it cannot be saved' % (e,))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def loads(data, limit=MAX_BYTES):
    """``(header, snapshots)`` of a replay given as its bytes (plain or gzipped).  ``ReplayError`` for what is no replay
    of this format, with the reason: the old format, no header, another format's name, a version this program does not
    read, a file cut short (a line that is not whole JSON, fewer messages than the header says), a line that is no
    message.  A gzipped file is not unfolded past ``limit`` bytes."""
    if not isinstance(data, (bytes, bytearray)):
        raise ReplayError('a replay is read from bytes')
    data = bytes(data)
    if is_gzipped(data):
        try:
            engine = zlib.decompressobj(zlib.MAX_WBITS | 16)
            plain = engine.decompress(data, limit + 1)
            if len(plain) > limit:
                raise ReplayError('the file holds more than %d bytes unfolded' % limit)
            if not engine.eof:
                raise ReplayError('the file is cut: its gzip data does not end')
        except ReplayError:
            raise
        except zlib.error as e:
            raise ReplayError('the file is gzipped and damaged: %s' % (e,))
        data = plain
    if len(data) > limit:
        raise ReplayError('the file holds more than %d bytes' % limit)
    if _is_pickled(data):                           # said apart from "no replay" by what the old files begin with
        raise ReplayError(OLD_FORMAT)
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        raise ReplayError('the file is not text in the UTF-8 encoding (%s)' % (e,))
    lines = [line for line in text.split('\n') if line.strip()]
    if not lines:
        raise ReplayError('the file is empty: it holds no replay')

    def read(line, what):
        try:
            return json.loads(line, parse_constant=_not_a_number)
        except ValueError as e:
            raise ReplayError('%s is not whole JSON (%s)' % (what, e))

    try:
        header = json.loads(lines[0], parse_constant=_not_a_number)
    except ValueError as e:                         # a binary file, a text of another kind, a header cut short
        raise ReplayError('this is no replay of this format: its first line is not whole JSON (%s)' % (e,))
    if not isinstance(header, dict) or 'format' not in header:
        raise ReplayError('the first line is not the header of a replay (no "format"): this is no replay of this '
                          'format')
    if header['format'] != FORMAT:
        raise ReplayError('the file is of the format %r, not %r' % (header.get('format'), FORMAT))
    if header.get('version') != VERSION:
        raise ReplayError('this program reads version %d of the replay format; the file has %r'
                          % (VERSION, header.get('version')))
    snapshots = []
    for number, line in enumerate(lines[1:], start=2):
        message = read(line, 'line %d' % number)
        if not isinstance(message, dict) or 'state' not in message:
            raise ReplayError('line %d is no message of a seat (it has no state)' % number)
        snapshots.append(message)
    if not snapshots:
        raise ReplayError('the replay holds no message')
    said = header.get('messages')
    if isinstance(said, int) and not isinstance(said, bool) and said != len(snapshots):
        raise ReplayError('the file holds %d messages; its header says %d' % (len(snapshots), said))
    return header, snapshots


def _is_pickled(data):
    """Whether the bytes begin as a pickle of a list does: protocol 2 or more (``80``), or the text protocols (a
    list begins ``(lp`` or ``]q``).  Only ``tools/convert_replay.py`` reads one."""
    return data[:1] == b'\x80' or data[:3] == b'(lp' or data[:2] == b']q'


def read(path, limit=MAX_BYTES):
    """``(header, snapshots)`` of the replay in the file at ``path`` (``ReplayError`` when it cannot be read)."""
    try:
        with open(path, 'rb') as handle:
            data = handle.read(limit + 1)
    except OSError as e:
        raise ReplayError('the file could not be read (%s)' % (e,))
    if len(data) > limit:
        raise ReplayError('the file holds more than %d bytes' % limit)
    return loads(data, limit)


def write(path, snapshots, seat=None, program=None, limit=MAX_BYTES):
    """Write the replay to ``path``: gzipped when the name ends in ``.gz``, plain otherwise (the name should end in one
    of ``EXTENSIONS``).  Written to ``<path>.tmp`` first and renamed when all of it is on disk: a replay that cannot be
    written leaves nothing behind.  ``ReplayError`` when the snapshots are no replay or hold what JSON cannot carry.
    Returns the header."""
    if not path.endswith(EXTENSIONS):
        raise ReplayError('a replay is saved as %s, not as %s' % (' or '.join(EXTENSIONS), os.path.basename(path)))
    data = dumps(snapshots, seat, program)
    if path.endswith('.gz'):                       # the same replay gives the same bytes: no time in the file
        data = gzip.compress(data, compresslevel=6, mtime=0)
    if len(data) > limit:
        raise ReplayError('the replay is bigger than %d bytes: it is not saved' % limit)
    temporary = path + '.tmp'
    try:
        with open(temporary, 'wb') as handle:
            handle.write(data)
        os.replace(temporary, path)
    except OSError as e:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise ReplayError('the file could not be written (%s)' % (e,))
    return header_of(snapshots, seat, program)


def is_gzipped(data):
    """Told by the two first bytes (``1f 8b``), never by the name of the file."""
    return bytes(data[:2]) == b'\x1f\x8b'
