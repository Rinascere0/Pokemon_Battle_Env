# -*- coding: utf-8 -*-
"""Tests of the file of a replay (``session/replay.py``; stage 4 of the refactor, batch 4i) and of the script that
turns a file of the old format into one of it (``tools/convert_replay.py``).

Three files are the fixtures, all of one battle against the computer played in the desktop window on ``91c07fd``,
the tree before the batch:

* ``tests/replay_old_format.pkl.gz``: its autosave as the window wrote one until the batch (a pickle; 165 messages,
  119 of them with a beat).
* ``tests/replay_new_format.pbr.gz``: that file converted by the script.
* ``tests/replay_views_91c07fd.json.gz``: what that tree's ``main.web_server.views_of_replay`` worked out that a
  window shows of each snapshot of the old file (``views``, ``prompts``, ``cues``), what its window was read to show
  snapshot by snapshot while the replay was played (``window``), and a digest of the snapshots as it read them
  (``digest``).

The same replay, before and after its conversion, must give the same view model at every frame and the same window
(``TheOldReplayConverted``, ``TheWindow``): the format changed, not what is shown.  The tests do not unpickle the old
file themselves: ``convert_replay.read_old`` is its reader, as it is for the user.

Run from the repository root::

    python -m unittest tests.test_replay -v

Nothing here needs PyQt5 but ``TheWindow`` (offscreen, set up there).
"""
import contextlib
import copy
import gzip
import hashlib
import io
import json
import os
import pickle
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from session import replay  # noqa: E402
import tools.ui_fixture as F  # noqa: E402
from tests.test_ui_presenter import bars_as_designed, hp_rgb  # noqa: E402   # the HP colours the redesign declares

OLD = os.path.join(ROOT, 'tests', 'replay_old_format.pkl.gz')
NEW = os.path.join(ROOT, 'tests', 'replay_new_format.pbr.gz')
VIEWS = os.path.join(ROOT, 'tests', 'replay_views_91c07fd.json.gz')
SNAP = [{'state': {'round': 1}, 'action_required': 2, 'log': ''},
        {'state': {'round': 2}, 'action_required': None, 'log': 'Round 1', 'beat': {'v': 1, 'kind': 'other'}},
        {'state': {'round': 3}, 'extra': 'not written', 'log': None}]
KEPT = [{'state': {'round': 1}, 'log': '', 'action_required': 2},
        {'state': {'round': 2}, 'log': 'Round 1', 'action_required': None, 'beat': {'v': 1, 'kind': 'other'}},
        {'state': {'round': 3}, 'log': None}]
HEADER = {'format': 'pbe-replay', 'version': 1, 'seat': 'BJK', 'program': 'a program', 'messages': 3}
LINES = ['{"format":"pbe-replay","version":1,"seat":"BJK","program":"a program","messages":3}',
         '{"state":{"round":1},"log":"","action_required":2}',
         '{"state":{"round":2},"log":"Round 1","action_required":null,"beat":{"v":1,"kind":"other"}}',
         '{"state":{"round":3},"log":null}']
NOT_WHOLE = ('this is no replay of this format: its first line is not whole JSON '
             '(Expecting value: line 1 column 1 (char 0))')
NOT_A_NUMBER = 'the replay holds a number that is not a number (NaN or an infinity): it cannot be saved '


def _oracle():
    with gzip.open(VIEWS, 'rt', encoding='utf-8') as handle:
        return json.load(handle)


def _digest(snapshots):
    return hashlib.sha256(json.dumps(snapshots, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


# What the redesign of the battle window (2026-12-12, docs/plans/BATTLE_UI_DESIGN.md) changed in a view model, and so in
# what the window reads of it -- the differences that round declares, and the only ones the oracle may differ in by:
#   * a stat chip says 'Atk ↓1' where it said '-1 Atk' (its hover text as it was);
#   * a move says its type and its category (``info``);
#   * a team slot says how full its HP is (``hp``), whether it is the one on the field, its status condition and, where it
#     cannot be switched out, why (``on_field``, ``status``, ``lock``); ``masks.mega`` says whether the one on the field can
#     Mega Evolve;
#   * the colour of an HP bar -- a team slot's and the one on the field -- is ``ui.format.hp_rgb`` (quieter colours, and
#     the lines where they change where the games have them: half and a fifth).
# The oracle was recorded before, on ``91c07fd``: the tests take the first three off what they compare, and check the
# colours apart -- what a bar is coloured now is worked out from the HP the oracle has.
_CHIP = re.compile(r'^([A-Za-z]+) ([↑↓])(\d+)$')          # a stat chip since the redesign: 'Atk ↓1'


def _without_the_redesign(shown):
    """A view model (or a list of them, as the cues of a frame are) without what the redesign added or reworded, its
    colours of HP bars taken off: comparable with the oracle's, treated the same."""
    if shown is None:                         # a frame with no cue
        return None
    if isinstance(shown, list):
        return [_without_the_redesign(one) for one in shown]
    out = copy.deepcopy(shown)
    for side in ('my', 'foe'):
        for token in out[side].get('badges', []):
            chip = _CHIP.match(token[0])
            if chip:
                name, sign, times = chip.groups()
                was = ('+' if sign == '↑' else '-') + times + ' ' + name
                token[0], token[2] = was, token[2].replace(token[0], was)
    for move in out.get('moves', []):
        move.pop('info', None)
    for slot in out.get('switch', []):
        for key in ('colour', 'on_field', 'hp', 'status', 'lock'):
            slot.pop(key, None)
    out.get('masks', {}).pop('mega', None)
    return out


def _written(snapshots, seat=None, program='a program'):
    return replay.dumps(snapshots, seat, program)


def _colour_of_hp(hp_line):
    """The colour of an HP bar as it is now, from a line of HP ('279/297'): what the oracle has of a team slot."""
    hp, _, most = hp_line.partition('/')
    return '%d,%d,%d' % hp_rgb(int(hp) / int(most))


class TheFile(unittest.TestCase):
    """The lines as they are written, and what comes back."""

    def test_the_lines_as_they_are_written(self):
        data = _written(SNAP, 'BJK')
        self.assertIsInstance(data, bytes)
        self.assertEqual(data.decode('utf-8').split('\n'), LINES + [''])      # the header, one message a line
        self.assertEqual([json.loads(line) for line in LINES[1:]], KEPT)

    def test_what_comes_back(self):
        header, snapshots = replay.loads(_written(SNAP, 'BJK'))
        self.assertEqual((header, snapshots), (HEADER, KEPT))
        self.assertEqual([list(snapshot) for snapshot in snapshots],
                         [['state', 'log', 'action_required'], ['state', 'log', 'action_required', 'beat'],
                          ['state', 'log']])

    def test_the_header_says_the_seat_and_the_program(self):
        def said(*given):
            return json.loads(replay.dumps(SNAP, *given).split(b'\n')[0])

        self.assertEqual((said('BJK', 'a program')['seat'], said('Satoshi', None)['seat']), ('BJK', 'Satoshi'))
        self.assertEqual([said(seat, 'a program')['seat'] for seat in ('', None, 7, ['x'], True)], [None] * 5)
        self.assertEqual(replay.header_of(SNAP, 'x', 'y'), dict(HEADER, seat='x', program='y'))
        self.assertEqual((replay.FORMAT, replay.VERSION, replay.EXTENSIONS, replay.SAVE_SUFFIX, replay.KEYS),
                         ('pbe-replay', 1, ('.pbr', '.pbr.gz'), '.pbr.gz', ('state', 'log', 'action_required', 'beat')))

    def test_what_is_not_ascii_is_written_as_itself(self):
        text = replay.dumps([{'state': {'name': 'Farfetch’d'}, 'log': '小智 — Won'}], '小智', None).decode('utf-8')
        self.assertEqual(text, '{"format":"pbe-replay","version":1,"seat":"小智","program":"%s","messages":1}\n'
                               '{"state":{"name":"Farfetch’d"},"log":"小智 — Won"}\n' % replay.program_version())
        self.assertNotIn('\\u', text)

    def test_gzip_is_told_by_the_bytes_not_by_the_name(self):
        data, packed = _written(SNAP, 'BJK'), gzip.compress(_written(SNAP, 'BJK'))
        self.assertEqual((replay.is_gzipped(packed), replay.is_gzipped(data), packed[:2]), (True, False, b'\x1f\x8b'))
        self.assertEqual(replay.loads(packed), (HEADER, KEPT))
        self.assertEqual(replay.loads(bytearray(packed)), (HEADER, KEPT))
        self.assertEqual(replay.loads(packed + b'what follows the gzip data is not looked at'), (HEADER, KEPT))

    def test_what_a_file_may_come_with(self):
        data = _written(SNAP, 'BJK')
        for name, variant, header in (
                ('a byte-order mark, as some editors write', b'\xef\xbb\xbf' + data, HEADER),
                ('the line ends of Windows', data.replace(b'\n', b'\r\n'), HEADER),
                ('blank lines around and between', b'\n\n' + data.replace(b'\n', b'\n\n') + b'  \n', HEADER),
                ('a count in the header that is no number', data.replace(b'"messages":3', b'"messages":"three"'),
                 dict(HEADER, messages='three')),
                ('more in the header than is read', data.replace(b'"messages":3', b'"more":{"x":1},"messages":3'),
                 dict(HEADER, more={'x': 1}))):
            with self.subTest(name):
                self.assertEqual(replay.loads(variant), (header, KEPT))


class TheProgramVersion(unittest.TestCase):
    """The header's ``program``: the commit read from ``.git`` by the module itself, for a repository of its own and for
    a worktree; ``None`` where it cannot be known."""

    SHA = '0123456789abcdef0123456789abcdef01234567'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='test-replay-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _repository(self, name, head, **files):
        root = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(root, '.git'))
        self._write(os.path.join(root, '.git', 'HEAD'), head)
        for path, text in files.items():
            self._write(os.path.join(root, '.git', path), text)
        return root

    @staticmethod
    def _write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(text)

    def test_where_it_cannot_be_known(self):
        for root in (self._repository('noref', 'ref: refs/heads/x\n'), os.path.join(self.tmp, 'no-git'),
                     os.path.join(self.tmp, 'no-such-root')):
            with self.subTest(root):
                self.assertIsNone(replay.program_version(root))
        self._write(os.path.join(self.tmp, 'file', '.git'), 'not a gitdir line\n')
        self.assertIsNone(replay.program_version(os.path.join(self.tmp, 'file')))

    def test_a_repository_of_its_own(self):
        self.assertEqual(replay.program_version(self._repository('detached', self.SHA + '\n')), self.SHA[:12])
        self.assertEqual(replay.program_version(self._repository('loosened', 'ref: refs/heads/x\n',
                                                                 **{'refs/heads/x': self.SHA + '\n'})), self.SHA[:12])
        refs = '# pack-refs with: peeled fully-peeled sorted\n%s refs/heads/x\n' % self.SHA
        packed = self._repository('packed', 'ref: refs/heads/x\n', **{'packed-refs': refs})
        self.assertEqual(replay.program_version(packed), self.SHA[:12])

    def test_a_worktree(self):
        """A worktree has a ``.git`` file that says where its git directory is; a branch of its own is there, one of the
        main repository by the ``commondir``."""
        main = self._repository('main', 'ref: refs/heads/master\n', **{'refs/heads/master': self.SHA + '\n'})
        own = os.path.join(main, '.git', 'worktrees', 'wt')
        self._write(os.path.join(own, 'HEAD'), 'ref: refs/heads/feature\n')
        self._write(os.path.join(own, 'commondir'), '../..\n')
        self._write(os.path.join(own, 'refs/heads/feature'), self.SHA[::2] + self.SHA[1::2] + '\n')
        self._write(os.path.join(self.tmp, 'wt', '.git'), 'gitdir: %s\n' % own)
        self.assertEqual(replay.program_version(os.path.join(self.tmp, 'wt')), (self.SHA[::2] + self.SHA[1::2])[:12])
        self._write(os.path.join(own, 'HEAD'), 'ref: refs/heads/master\n')
        self.assertEqual(replay.program_version(os.path.join(self.tmp, 'wt')), self.SHA[:12])

    def test_this_tree(self):
        """Of the tree the tests run in: the commit of its ``HEAD`` (12 signs), ``None`` where it is no repository."""
        version = replay.program_version()
        self.assertTrue(version is None or re.fullmatch(r'[0-9a-f]{12}', version), version)
        self.assertEqual(replay.program_version(ROOT), version)
        self.assertEqual(replay.header_of(SNAP)['program'], version)                # what a file says unless given


class WhatIsRefused(unittest.TestCase):
    """What cannot be read, and the reason said with it: nothing is raised but ``ReplayError``."""

    def setUp(self):
        self.data = _written(SNAP, 'BJK')
        head, one = self.data.split(b'\n')[:2]
        self.head, self.one = head, one
        header = json.dumps(dict(HEADER, messages=3), separators=(',', ':')).encode('utf-8') + b'\n' + one
        no_header = 'the first line is not the header of a replay (no "format"): this is no replay of this format'
        version = 'this program reads version 1 of the replay format; the file has %s'
        other = "the file is of the format %s, not 'pbe-replay'"
        no_message = 'line 2 is no message of a seat (it has no state)'
        cut = 'the file is cut: its gzip data does not end'
        self.refused = [
            ('empty', b'', 'the file is empty: it holds no replay'),
            ('blank lines only', b'\n  \n', 'the file is empty: it holds no replay'),
            ('a gzip of nothing', gzip.compress(b''), 'the file is empty: it holds no replay'),
            ('no text of any replay', b'(((', NOT_WHOLE),
            ('a number', b'7', no_header),
            ('a JSON list', b'[{"state": 1}]', no_header),
            ('no format', b'{"version": 1}', no_header),
            ('another format', b'{"format": "other", "version": 1}', other % "'other'"),
            ('a format that is no string', b'{"format": 1, "version": 1}', other % '1'),
            ('no version', b'{"format": "pbe-replay"}', version % 'None'),
            ('version 2', b'{"format": "pbe-replay", "version": 2}', version % '2'),
            ('a version that is a string', b'{"format": "pbe-replay", "version": "1"}', version % "'1'"),
            ('the header alone', head, 'the replay holds no message'),
            ('a line that is a list', head + b'\n[1, 2]', no_message),
            ('a line that is a number', head + b'\n7', no_message),
            ('a line with no state', head + b'\n{"log": ""}', no_message),
            ('the header counts 3, the file holds 1', header, 'the file holds 1 messages; its header says 3'),
            ('the header counts 1, the file holds 3', self.data.replace(b'"messages":3', b'"messages":1'),
             'the file holds 3 messages; its header says 1'),
            ('NaN in a line', head + b'\n{"state": {"hp": NaN}}',
             'line 2 is not whole JSON (NaN has no place in a replay)'),
            ('an infinity in a line', head + b'\n{"state": {"hp": Infinity}}',
             'line 2 is not whole JSON (Infinity has no place in a replay)'),
            ('a gzip that is damaged', gzip.compress(self.data)[:20] + b'\x00' * 30, cut),
            ('a gzip that is cut', gzip.compress(self.data)[:60], cut),
            ('a pickle that asks for a function', pickle.dumps(os.system), replay.OLD_FORMAT),
            ('a persistent id, written out', b"S'x'\nP0\n.", NOT_WHOLE),
            ('a str, not bytes', 'text', 'a replay is read from bytes'),
            ('None', None, 'a replay is read from bytes'),
        ]
        self.prefixes = [
            ('a line cut', self.data[:len(self.data) - 12], 'line 4 is not whole JSON ('),
            ('a line cut in its middle', head + b'\n{"state": {"rou', 'line 2 is not whole JSON (Unterminated string'),
            ('not UTF-8', b'\xff\xfe\x00A',
             "the file is not text in the UTF-8 encoding ('utf-8' codec can't decode byte 0xff"),
        ]

    def test_what_is_no_replay_of_this_format_and_why(self):
        for name, data, reason in self.refused:
            with self.subTest(name):
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.loads(data)
                self.assertEqual(str(caught.exception), reason)
        for name, data, reason in self.prefixes:
            with self.subTest(name):
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.loads(data)
                self.assertTrue(str(caught.exception).startswith(reason), str(caught.exception))

    def test_the_old_format_is_known_in_every_protocol_it_was_written_in(self):
        """A pickle is told from "no replay" by the bytes the old files begin with, and its message says what to do."""
        for protocol in range(0, pickle.HIGHEST_PROTOCOL + 1):
            for value in (SNAP, [{'state': {}}]):
                with self.subTest(protocol=protocol, messages=len(value)):
                    with self.assertRaises(replay.ReplayError) as caught:
                        replay.loads(pickle.dumps(value, protocol=protocol))
                    self.assertEqual(str(caught.exception), replay.OLD_FORMAT)
        with self.assertRaises(replay.ReplayError) as caught:
            replay.loads(gzip.compress(pickle.dumps(SNAP, protocol=4)))             # an old file, gzipped for keeping
        self.assertEqual(str(caught.exception), replay.OLD_FORMAT)
        self.assertIn('tools/convert_replay.py', replay.OLD_FORMAT)

    def test_nothing_is_read_past_the_limit(self):
        self.assertEqual(replay.loads(self.data, limit=len(self.data)), (HEADER, KEPT))
        for limit in (len(self.data) - 1, 10):
            with self.assertRaises(replay.ReplayError) as caught:
                replay.loads(self.data, limit=limit)
            self.assertEqual(str(caught.exception), 'the file holds more than %d bytes' % limit)
        with self.assertRaises(replay.ReplayError) as caught:
            replay.loads(gzip.compress(b' ' * 1000000), limit=1000)
        self.assertEqual(str(caught.exception), 'the file holds more than 1000 bytes unfolded')


class WhatIsNotSaved(unittest.TestCase):
    """What cannot be written, and the reason said with it: nothing is left on disk."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='test-replay-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_a_number_that_is_no_number(self):
        for name, value in (('nan', float('nan')), ('inf', float('inf')), ('-inf', -float('inf'))):
            with self.subTest(name):
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.dumps([{'state': {'hp': value}}])
                self.assertEqual(str(caught.exception), NOT_A_NUMBER
                                 + '(Out of range float values are not JSON compliant: %s)' % name)

    def test_a_value_json_has_no_place_for(self):
        for name, value, said in (('a set', {1, 2}, 'set'), ('bytes', b'bytes', 'bytes'),
                                  ('an object', object(), 'object')):
            with self.subTest(name):
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.dumps([{'state': {'x': value}}])
                self.assertEqual(str(caught.exception), 'the replay holds a value that cannot be written as JSON '
                                 '(Object of type %s is not JSON serializable): it cannot be saved' % said)
        self.assertEqual(replay.loads(_written([{'state': {'x': (1, 2)}}])),
                         (dict(HEADER, seat=None, messages=1), [{'state': {'x': [1, 2]}}]))     # a tuple: a list in the file

    def test_what_is_no_replay(self):
        for bad in (None, [], {}, 'x', [{'log': ''}], [{'state': 1}, {'nope': 2}], [1]):
            with self.subTest(bad):
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.dumps(bad)
                self.assertEqual(str(caught.exception), 'a replay is a non-empty list of messages, each with a state')

    def test_nothing_is_left_behind(self):
        def write(name, *more):
            return replay.write(os.path.join(self.tmp, name), *more)

        for name, snapshots in (('nan.pbr.gz', SNAP + [{'state': {'hp': float('nan')}}]),
                                ('set.pbr', [{'state': {'x': {1}}}])):
            with self.assertRaises(replay.ReplayError):
                write(name, snapshots)
        with self.assertRaises(replay.ReplayError) as caught:
            write('big.pbr', SNAP, None, None, 20)                                  # bigger than the limit
        self.assertEqual(str(caught.exception), 'the replay is bigger than 20 bytes: it is not saved')
        with patch.object(replay.os, 'replace', side_effect=OSError(28, 'No space left on device')):
            with self.assertRaises(replay.ReplayError) as caught:
                write('nospace.pbr.gz', SNAP)                                       # the renaming fails
        self.assertEqual(str(caught.exception), 'the file could not be written ([Errno 28] No space left on device)')
        with self.assertRaises(replay.ReplayError) as caught:
            write(os.path.join('nowhere', 'x.pbr'), SNAP)                           # no such directory
        self.assertTrue(str(caught.exception).startswith('the file could not be written ([Errno 2] No such file or '
                                                          'directory:'), str(caught.exception))
        self.assertEqual(os.listdir(self.tmp), [])          # neither the files nor the .tmp of any of them

    def test_the_name_says_what_it_is(self):
        for name in ('x.txt', 'x.pkl', 'x.gz', 'x'):
            with self.subTest(name):
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.write(os.path.join(self.tmp, name), SNAP)
                self.assertEqual(str(caught.exception), 'a replay is saved as .pbr or .pbr.gz, not as %s' % name)
        self.assertEqual(os.listdir(self.tmp), [])


class Writing(unittest.TestCase):
    """A file written and read again."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='test-replay-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_plain_and_gzipped(self):
        plain, packed = (os.path.join(self.tmp, name) for name in ('x.pbr', 'x.pbr.gz'))
        self.assertEqual((replay.write(plain, SNAP, 'BJK', 'a program'),
                          replay.write(packed, SNAP, 'BJK', 'a program')), (HEADER, HEADER))
        text, data = (open(path, 'rb').read() for path in (plain, packed))
        self.assertEqual((text, data[:2], gzip.decompress(data)), (_written(SNAP, 'BJK'), b'\x1f\x8b', text))
        for path in (plain, packed):
            self.assertEqual(replay.read(path), (HEADER, KEPT))

    def test_the_same_replay_is_the_same_file(self):
        first, second = (os.path.join(self.tmp, name) for name in ('a.pbr.gz', 'b.pbr.gz'))
        replay.write(first, SNAP, 'BJK', 'a program')
        replay.write(second, SNAP, 'BJK', 'a program')
        self.assertEqual(open(first, 'rb').read(), open(second, 'rb').read())      # no time in the file

    def test_a_file_is_written_over(self):
        path = os.path.join(self.tmp, 'x.pbr.gz')
        replay.write(path, SNAP, 'BJK', 'a program')
        replay.write(path, SNAP[:1], 'BJK', 'a program')
        self.assertEqual((replay.read(path)[1], os.listdir(self.tmp)), (KEPT[:1], ['x.pbr.gz']))

    def test_gzip_is_told_by_the_bytes_however_the_file_is_named(self):
        path = os.path.join(self.tmp, 'x.pbr')                                      # named plain, gzipped within
        with open(path, 'wb') as handle:
            handle.write(gzip.compress(_written(SNAP, 'BJK')))
        self.assertEqual(replay.read(path), (HEADER, KEPT))

    def test_what_cannot_be_read_from_a_file(self):
        with self.assertRaises(replay.ReplayError) as caught:
            replay.read(os.path.join(self.tmp, 'missing.pbr'))
        self.assertTrue(str(caught.exception).startswith('the file could not be read ([Errno 2] No such file or '
                                                          'directory:'), str(caught.exception))
        with self.assertRaises(replay.ReplayError) as caught:
            replay.read(self.tmp)
        self.assertTrue(str(caught.exception).startswith('the file could not be read ([Errno 21] Is a directory:'),
                      str(caught.exception))
        path = os.path.join(self.tmp, 'x.pbr')
        replay.write(path, SNAP, 'BJK', 'a program')
        with self.assertRaises(replay.ReplayError) as caught:
            replay.read(path, 10)
        self.assertEqual(str(caught.exception), 'the file holds more than 10 bytes')

    def test_a_file_is_not_read_past_the_limit(self):
        """``read`` asks the file for the limit and one byte more, never for the whole of it: a file past the limit is
        refused after that much was read (the sizes asked of the file were printed before this was written)."""
        path = os.path.join(self.tmp, 'x.pbr')
        replay.write(path, [{'state': {'x': 'y' * 2000}, 'log': ''}], 'BJK', 'a program')
        real, asked = open, []

        class Handle(object):
            def __init__(self, handle):
                self.handle = handle

            def read(self, size=-1):
                asked.append(size)
                return self.handle.read(size)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return self.handle.__exit__(*exc)

        with patch('builtins.open', lambda *args, **more: Handle(real(*args, **more))):
            self.assertEqual(replay.read(path, replay.MAX_BYTES)[0], dict(HEADER, messages=1))
            for limit in (1000, 10):                               # past the limit: refused after the limit and one byte
                with self.assertRaises(replay.ReplayError) as caught:
                    replay.read(path, limit)
                self.assertEqual(str(caught.exception), 'the file holds more than %d bytes' % limit)
        self.assertEqual(asked, [67108865, 1001, 11])


class WhatCountsAsAReplay(unittest.TestCase):
    """What both clients accept as a replay, and the bound on what a page sends or opens."""

    def test_what_is_a_replay(self):
        self.assertEqual([replay.valid_replay_snapshots(data) for data in (
            None, [], {}, 'x', [1], [{'log': ''}], [{'state': 1}, {'nope': 2}], [{'state': 1}],
            [{'state': {}, 'log': ''}])],
                         [False, False, False, False, False, False, False, True, True])

    def test_values_are_counted_as_often_as_met(self):
        self.assertEqual([replay.count_nodes([{'a': 1}, 'xy']), replay.count_nodes([{'state': 1}]),
                          replay.count_nodes([{'state': list(range(50))}])], [5, 4, 54])
        shared = [1, 2]
        self.assertEqual(replay.count_nodes([shared, shared]), 7)                   # written out, it is there twice
        with self.assertRaises(ValueError) as caught:
            replay.count_nodes([[1, 2]] * 3, limit=6)
        self.assertEqual(str(caught.exception), 'the replay holds more than 6 values')
        cyclic = []
        cyclic.append(cyclic)
        with self.assertRaises(ValueError) as caught:
            replay.count_nodes(cyclic, limit=10)
        self.assertEqual(str(caught.exception), 'the replay holds more than 10 values')


class TheOldReplayConverted(unittest.TestCase):
    """The fixture of the old format, converted: the same data, and the same view model at every frame."""

    @classmethod
    def setUpClass(cls):
        from tools import convert_replay
        cls.old = convert_replay.read_old(OLD)
        cls.header, cls.new = replay.read(NEW)
        cls.oracle = _oracle()

    def test_the_fixtures_are_what_they_say(self):
        self.assertEqual([os.path.getsize(path) for path in (OLD, NEW, VIEWS)], [19326, 43454, 39813])
        self.assertEqual((replay.is_gzipped(open(NEW, 'rb').read()), self.header), (
            True, {'format': 'pbe-replay', 'version': 1, 'seat': None,
                   'program': 'converted from replay_old_format.pkl.gz', 'messages': 165}))
        self.assertEqual((len(self.old), sum(1 for snap in self.old if snap.get('beat'))), (165, 119))
        self.assertEqual(sorted({tuple(snapshot) for snapshot in self.old}), [
            ('state', 'log', 'action_required'),
            ('state', 'log', 'action_required', 'beat')])                  # only what a message of a seat holds
        self.assertTrue(all(list(snapshot) == [key for key in replay.KEYS if key in snapshot] for snapshot in self.old))
        self.assertEqual([len(self.oracle[key]) for key in ('views', 'prompts', 'cues', 'window')],
                         [165, 165, 165, 165])

    def test_the_script_reads_what_the_old_program_read(self):
        self.assertEqual(_digest(self.old), self.oracle['digest'])
        self.assertEqual(self.oracle['digest'], '7ce94c7013234230687512d2eb97129493fa5903765ddc5f55ebbf3186742a4c')

    def test_the_converted_file_holds_what_the_old_one_held(self):
        self.assertEqual(self.new, self.old)

    def test_converting_it_again_gives_the_file_that_is_kept(self):
        """The bytes of the new format do not change: the same old file gives the same file."""
        from tools import convert_replay
        target = os.path.join(tempfile.mkdtemp(prefix='test-replay-'), 'again.pbr.gz')
        self.addCleanup(shutil.rmtree, os.path.dirname(target), True)
        header, count = convert_replay.convert(OLD, target)
        self.assertEqual((count, header), (165, self.header))
        self.assertEqual(open(target, 'rb').read(), open(NEW, 'rb').read())

    def test_the_same_view_model_at_every_frame(self):
        """What a window of the replay shows of each snapshot -- as the page is given it by ``/api/replay/open``
        (``main.web_server.views_of_replay``) -- is what the tree before the batch worked out of the old file, for
        all 165 snapshots: the view model, the prompts between two messages and the cues of each beat.  Compared as
        it goes on the wire, where a tuple in a view model and its list in the file are the same."""
        from app import web_server
        shown = json.loads(json.dumps(web_server.views_of_replay(self.new, False, True)))
        for key in ('views', 'cues'):          # apart from what the redesign of the window changed (_without_the_redesign)
            self.assertEqual([n for n, (a, b) in enumerate(zip(shown[key], self.oracle[key]))
                              if _without_the_redesign(a) != _without_the_redesign(b)], [], key)
        self.assertEqual(shown['prompts'], self.oracle['prompts'])
        # ... and the colours of the HP bars as the redesign has them, from the HP the oracle has
        self.assertEqual([n for n, (a, b) in enumerate(zip(shown['views'], self.oracle['views']))
                          if [slot['colour'] for slot in a['switch']] != [_colour_of_hp(slot['hp_line']) for slot in b['switch']]], [])
        # what the redesign added is said where there is something to say
        self.assertTrue(all('info' in move for view in shown['views'] for move in view['moves']))
        self.assertEqual([view['switch'][0]['on_field'] for view in shown['views']][::40], [False, True, False, False, False])
        self.assertEqual(sorted({slot['status'] for view in shown['views'] for slot in view['switch']}), ['', 'PSN'])
        self.assertEqual([view['round'] for view in shown['views']][::40], [0, 8, 18, 27, 37])
        self.assertEqual(sum(1 for cues in shown['cues'] if cues), 119)


class TheConverter(unittest.TestCase):
    """``tools/convert_replay.py``: it alone reads pickle; of a file it keeps what a message of a seat holds."""

    @classmethod
    def setUpClass(cls):
        from tools import convert_replay
        cls.C = convert_replay

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='test-replay-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old = self._file('battle_old.pkl', gzip.decompress(open(OLD, 'rb').read()))     # as the user has it

    def _file(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, 'wb') as handle:
            handle.write(data)
        return path

    def _refused(self, what, *args, **more):
        with self.assertRaises(replay.ReplayError) as caught:
            what(*args, **more)
        return str(caught.exception)

    def test_an_old_file_is_converted(self):
        target = os.path.join(self.tmp, 'a.pbr.gz')
        header, count = self.C.convert(self.old, target, 'BJK')
        self.assertEqual((count, header), (165, {'format': 'pbe-replay', 'version': 1, 'seat': 'BJK',
                                                 'program': 'converted from battle_old.pkl', 'messages': 165}))
        self.assertEqual(replay.read(target), (header, self.C.read_old(self.old)))
        plain = os.path.join(self.tmp, 'b.pbr')                     # plain when named so
        header, count = self.C.convert(self.old, plain)
        self.assertEqual((count, header['seat'], os.path.getsize(plain)), (165, None, 2824300))
        kept = self._file('kept.pkl.gz', open(OLD, 'rb').read())    # an old file gzipped for keeping: read too
        header, count = self.C.convert(kept, os.path.join(self.tmp, 'c.pbr.gz'))
        self.assertEqual((count, header['program']), (165, 'converted from kept.pkl.gz'))
        self.assertEqual(replay.read(os.path.join(self.tmp, 'c.pbr.gz'))[1], self.C.read_old(self.old))

    def test_the_new_file_is_beside_the_old_one_unless_named(self):
        header, count = self.C.convert(self.old)
        self.assertEqual((count, sorted(os.listdir(self.tmp))), (165, ['battle_old.pbr.gz', 'battle_old.pkl']))
        beside = os.path.join(self.tmp, 'battle_old.pbr.gz')
        self.assertEqual((header['seat'], header['program'], os.path.getsize(beside)),
                         (None, 'converted from battle_old.pkl', 43450))

    def test_no_file_is_lost(self):
        self.assertEqual(self._refused(self.C.convert, self.old, self.old),
                         'the new file would be the old one: give another name')
        target = os.path.join(self.tmp, 'a.pbr.gz')
        self.C.convert(self.old, target, 'BJK')
        before = open(target, 'rb').read()
        self.assertEqual(self._refused(self.C.convert, self.old, target),
                         '%s is there already (a file is never overwritten without --force)' % target)
        self.assertEqual(open(target, 'rb').read(), before)                                 # as it was
        self.assertEqual(self.C.convert(self.old, target, 'Satoshi', force=True)[0]['seat'], 'Satoshi')
        self.assertNotEqual(open(target, 'rb').read(), before)                              # written over on --force
        self.assertEqual(self._refused(self.C.convert, self.old, os.path.join(self.tmp, 'x.txt')),
                         'a replay is saved as .pbr or .pbr.gz, not as x.txt')
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'x.txt')))

    def test_a_file_that_cannot_be_read(self):
        self.assertTrue(self._refused(self.C.convert, os.path.join(self.tmp, 'missing.pkl'),
                                      os.path.join(self.tmp, 'd.pbr.gz')).startswith(
            'the old file could not be read (FileNotFoundError:'))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'd.pbr.gz')))
        no_replay = 'the old file is no replay (expected a non-empty list of snapshot dicts with a "state" key)'
        truncated = 'the old file could not be read (UnpicklingError: pickle data was truncated)'
        invalid = "the old file could not be read (UnpicklingError: invalid load key, 'n'.)"
        for name, data, reason in (('a number', pickle.dumps(7), no_replay),
                                   ('a dict, not a list', pickle.dumps({'state': 1}), no_replay),
                                   ('no state', pickle.dumps([{'log': ''}]), no_replay),
                                   ('nothing', pickle.dumps([]), no_replay),
                                   ('damaged', pickle.dumps([{'state': {}}])[:8], truncated),
                                   ('text', b'not a pickle', invalid),
                                   ('cut', open(self.old, 'rb').read()[:400], truncated)):
            with self.subTest(name):
                self.assertEqual(self._refused(self.C.read_old, self._file(name + '.pkl', data)), reason)

    def test_nothing_in_a_pickle_is_run(self):
        """A pickle runs what is in it when it is read.  The script reads with an unpickler that refuses every class
        and every persistent id: a file that asks for one is no replay, and nothing of it happens."""
        marker = os.path.join(self.tmp, 'MARKER')
        asks = 'the file asks for the class %s: a replay holds plain data only'
        written_out = "cos\nsystem\n(S'%s'\ntR."
        for name, data, said in (
                ('a function', pickle.dumps(os.system), asks % 'posix.system'),
                ('eval', pickle.dumps(eval), asks % 'builtins.eval'),
                ('the same, written out', (written_out % 'echo hi').encode('utf-8'), asks % 'os.system'),
                ('a command that would leave a mark', (written_out % ('touch ' + marker)).encode('utf-8'),
                 asks % 'os.system'),
                ('a persistent id', b"S'x'\nP0\n.", 'the file holds a persistent id: a replay holds plain data only'),
                ('a date', pickle.dumps(__import__('datetime').date(2026, 12, 11)), asks % 'datetime.date')):
            with self.subTest(name):
                self.assertEqual(self._refused(self.C.read_old, self._file('hostile.pkl', data)),
                                 'the old file could not be read (UnpicklingError: %s)' % said)
        self.assertFalse(os.path.exists(marker))

    def test_of_a_hand_made_pickle_only_the_fields_it_knows(self):
        hand = [{'state': {'round': 1}, 'log': 'x', 'action_required': None, 'beat': None,
                 'extra': 'not kept', 'window': [1, 2]},
                {'extra': 1, 'beat': {'v': 1}, 'state': {'round': 2}, 'action_required': 0, 'log': 'y'}]
        kept = [{'state': {'round': 1}, 'log': 'x', 'action_required': None, 'beat': None},
                {'state': {'round': 2}, 'log': 'y', 'action_required': 0, 'beat': {'v': 1}}]
        for protocol in range(0, pickle.HIGHEST_PROTOCOL + 1):
            with self.subTest(protocol):
                got = self.C.read_old(self._file('hand.pkl', pickle.dumps(hand, protocol=protocol)))
                self.assertEqual((got, [list(snapshot) for snapshot in got]),
                                 (kept, [['state', 'log', 'action_required', 'beat']] * 2))     # in this order

    def test_what_the_old_file_holds_too_much_of_or_cannot_carry(self):
        few = self._file('few.pkl', pickle.dumps([{'state': {'x': list(range(10))}}]))
        self.assertEqual(self.C.read_old(few, 100), [{'state': {'x': list(range(10))}}])
        self.assertEqual(self._refused(self.C.read_old, few, 5), 'the replay holds more than 5 values')
        nan = self._file('nan.pkl', pickle.dumps([{'state': {'hp': float('nan')}}]))
        self.assertEqual(self._refused(self.C.convert, nan, os.path.join(self.tmp, 'nan.pbr.gz')),
                         NOT_A_NUMBER + '(Out of range float values are not JSON compliant: nan)')
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'nan.pbr.gz')))
        self.C.convert(self._file('tuple.pkl', pickle.dumps([{'state': {'x': (1, 2)}, 'log': 't'}])),
                       os.path.join(self.tmp, 'tuple.pbr.gz'))
        self.assertEqual(replay.read(os.path.join(self.tmp, 'tuple.pbr.gz'))[1], [{'state': {'x': [1, 2]}, 'log': 't'}])

    def test_the_command(self):
        def run(*argv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = self.C.main(list(argv))
            return code, out.getvalue().splitlines(), err.getvalue().strip()

        target = os.path.join(self.tmp, 'e.pbr.gz')
        code, out, err = run(self.old, target, '--seat', 'BJK')
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out, ['%s: 1002177 bytes (a pickle) -> %s: 43452 bytes, 165 messages' % (self.old, target),
                               '  format: pbe-replay', '  version: 1', '  seat: BJK',
                               '  program: converted from battle_old.pkl', '  messages: 165'])
        code, out, err = run(self.old)                                     # beside the old one, no seat
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out[3:], ['  seat: None', '  program: converted from battle_old.pkl', '  messages: 165'])
        self.assertEqual(os.path.getsize(os.path.join(self.tmp, 'battle_old.pbr.gz')), 43450)
        code, out, err = run(self.old, target)                                              # there already
        self.assertEqual((code, out, err), (1, [], 'not converted: %s is there already (a file is never overwritten '
                                                  'without --force)' % target))
        code, out, err = run(self.old, target, '--force')
        self.assertEqual((code, err, out[0].endswith('43450 bytes, 165 messages')), (0, '', True))
        code, out, err = run(os.path.join(self.tmp, 'missing.pkl'))
        self.assertEqual((code, out), (1, []))
        self.assertTrue(err.startswith('not converted: the old file could not be read (FileNotFoundError:'), err)
        code, out, err = run(self.old, os.path.join(self.tmp, 'f.txt'))
        self.assertEqual((code, out, err), (1, [], 'not converted: a replay is saved as .pbr or .pbr.gz, not as f.txt'))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                self.C.main([])
        self.assertEqual(caught.exception.code, 2)                          # argparse says the usage, and why


class TheStatesOfBattles(unittest.TestCase):
    """What a window keeps of a battle is the same after the file: over seeded battles played to their end, every
    state the two seats are shown -- written as the message it comes with and read back -- is what it was.  (The file
    is JSON: a state holds nothing it cannot carry as itself -- of 2,564 states over 12 battles on 2026-12-11, every
    key of every dict was a string, and no value was a tuple, a set or a class.)"""

    def test_the_states_of_seeded_battles_are_the_same_after_the_file(self):
        import random
        from ai.arena import SyncGame, load_player, usable_team_ids
        self.addCleanup(random.setstate, random.getstate())          # the arena's draws come from this module's random
        ids, shown, differ, played, met = usable_team_ids(), 0, [], [], set()

        def kinds(value, of_key=False):
            """The Python types met in a state: of its keys and of its values."""
            met.add(('key:' if of_key else 'value:') + type(value).__name__)
            if isinstance(value, dict):
                for key, item in value.items():
                    kinds(key, True)
                    kinds(item)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    kinds(item)

        for seed in range(1, 13):
            random.seed(seed)
            game = SyncGame([load_player('RandomPlayer', seed + n, ids[seed + 7 * n]) for n in (0, 1)])
            ask = game._ask

            def asked(player, question, game=game, ask=ask):         # at every decision: the state each seat is shown
                nonlocal shown
                for pid in (0, 1):
                    state = game.g.get_state(pid)
                    _, back = replay.loads(replay.dumps([{'state': state, 'log': '', 'action_required': None}]))
                    differ.extend([(seed, pid)] * (back[0]['state'] != state))
                    kinds(state)
                    shown += 1
                return ask(player, question)

            game._ask = asked
            with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), \
                    contextlib.redirect_stderr(io.StringIO()):
                played.append(game.run())
        # 2428: the twelve seeded battles play end to end the same after the file; the count of
        # compared states moved with the players' seeds when building one stopped drawing the
        # module's random (pending issue 75) -- the replay is what the pin guards, not the count
        self.assertEqual((played, differ, shown), (['ok'] * 12, [], 2428))
        self.assertEqual(met, {'key:str', 'value:int', 'value:str', 'value:dict', 'value:bool', 'value:list',
                               'value:NoneType', 'value:float'})


class NoTimer(object):
    """What ``client_ui.QTimer`` is while a test steps a replay by hand: the timer between two snapshots never fires."""

    def __init__(self, *args):
        self.timeout = self                 # ``timer.timeout.connect``: what the window does with it

    def setSingleShot(self, on):
        pass

    def connect(self, slot):
        pass

    def start(self, msecs):
        pass

    def stop(self):
        pass

    def deleteLater(self):
        pass


class TheWindow(unittest.TestCase):
    """The window of a replay on the desktop (``Client_UI``, ``ui/battle_window.py``) opens the converted file and plays
    it from its first snapshot: what it shows after each of the 165 snapshots -- read off its controls as the fixtures
    of the presenter are read (``tools/ui_fixture.py``), the HP bars once they stopped, and the calls its HP bars got
    for that snapshot -- is what the tree before the batch was read to show of the old file (``window`` in
    ``replay_views_91c07fd.json.gz``).  The Animation box is switched off: a beat is then not played by
    ``ui/fx_player.py``, which shows it in its own time, and every reading is settled -- the tree before the batch was
    read with no player to show one (the same off)."""

    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.mkdtemp(prefix='test-replay-window-')
        before = {name: os.environ.get(name) for name in F.ENVIRONMENT}      # put back when the class is over
        cls.addClassCleanup(cls.put_back, before)
        cls.app = F.environment(cls.scratch, fonts=False)
        for one in (F.quick_bars(), F.no_message_boxes(), F.replays_in(cls.scratch)):
            one.start()
            cls.addClassCleanup(one.stop)
        cls.addClassCleanup(shutil.rmtree, cls.scratch, True)

    @staticmethod
    def put_back(before):
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_the_window_shows_the_converted_replay_as_it_showed_the_old_file(self):
        from ui import battle_window as client_ui
        _, snapshots = replay.read(NEW)
        was = _oracle()['window']
        readings = []
        with patch.object(client_ui, 'QTimer', NoTimer), contextlib.redirect_stdout(io.StringIO()):
            ui, client = F.window(self.scratch, replay_only=True)
            if ui.fx.anim_box is not None:
                ui.fx.anim_box.setChecked(False)                 # the user's switch: animations off
            self.addCleanup(ui._cancel_replay)
            self.assertFalse(ui.fx.on)
            calls = F.record_hp_calls(ui)
            seen = 0
            ui.open_replay('replay_new_format.pbr.gz', snapshots)
            while True:
                self.assertTrue(F.settle(self.app, ui), len(readings))
                readings.append(dict(F.read_window(ui), bars=F.read_bars(ui), hp_calls=calls[seen:]))
                seen = len(calls)
                if ui._replay_index >= len(ui._replay_snapshots):
                    break
                ui._replay_step()
        self.assertEqual((len(readings), ui._replay_done, ui._replay_active), (165, True, False))
        # the colours of the HP bars are as the redesign has them: from the HP the oracle's reading has
        for before in was:
            before['bars'] = bars_as_designed(before['bars'])
            for slot in before['switch']:
                slot[2] = _colour_of_hp(slot[3])           # the reading's slot: its line of HP is its fourth
        self.assertEqual([n for n, (mine, before) in enumerate(zip(readings, was)) if mine != before], [])
        # the first snapshot (nothing on the field yet), the foe's send-out, the first round with both on the field,
        # the last one: the round, the prompt, what the window asked of its HP bars and where they stopped
        self.assertEqual([(readings[n]['round'], readings[n]['prompt'], readings[n]['hp_calls'], readings[n]['bars'])
                          for n in (0, 4, 5, 164)], [
            (['Round 0', ''], ['Replay · Round 0', True], [], {'foe': [False, '', None], 'my': [False, '', None]}),
            (['Round 0', ''], ['Replay · Round 0', True], [['foe', 1.0, True, False]],
             {'foe': [True, '100.0%', '101,196,140'], 'my': [False, '', None]}),
            (['Round 1', ''], ['Replay · Round 1', True], [['my', 1.0, True, False], ['foe', 1.0, False, False]],
             {'foe': [True, '100.0%', '101,196,140'], 'my': [True, '100.0%', '101,196,140']}),
            (['Round 38', ''], ['Replay finished', True], [['my', 0.4903047091412742, False, False]],
             {'foe': [False, '', None], 'my': [True, '49.03%', '223,185,87']})])


if __name__ == '__main__':
    unittest.main()
