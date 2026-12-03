# -*- coding: utf-8 -*-
"""Tests of the importer of the battle animations (``tools/anim_import.py``) and of the reader it reads the
animation tables with (``tools/anim_rxdata.py``).

The project the clips come from is not in the repository, so no clip is imported here.  The reader is given
a table written for it in Ruby's Marshal format; the importer runs on small tables with a stand-in for the
pictures and the sounds of the project.
"""
import json
import os
import tempfile
import unittest

from tools import anim_import, anim_rxdata


# ---- Marshal, as the tests write it -----------------------------------------------------------

def _long(n):
    """Marshal's packed integer, as one byte (``-122..122``)."""
    return bytes([n + 5 if n >= 0 else 256 + n - 5])


def _sym(name):
    name = name.encode()
    return b':' + _long(len(name)) + name


def _str(text):
    text = text.encode()
    return b'"' + _long(len(text)) + text


def _int(n):
    return b'i' + _long(n)


def _list(items):
    return b'[' + _long(len(items)) + b''.join(items)


def _with_ivars(payload, ivars):
    return b'I' + payload + _long(len(ivars)) + b''.join(k + v for k, v in ivars)


def _record(name, frames):
    """One animation as Essentials dumps it: a subclass of Array (its frames) with its instance variables."""
    array = _list([_list([_list([_int(v) for v in cel]) for cel in frame]) for frame in frames])
    ivars = [(_sym('name'), _str(name)), (_sym('array'), array), (_sym('timing'), _list([])),
             (_sym('graphic'), _str('sheet')), (_sym('hue'), _int(0))]
    return _with_ivars(b'C' + _sym('PBAnimation') + array, ivars)


def _table(*records):
    """A whole table: an Array subclass that keeps the records in ``@array``."""
    return b'\x04\x08' + _with_ivars(b'C' + _sym('Animations') + _list([]),
                                     [(_sym('array'), _list(list(records)))])


class _Files(object):
    """What the importer asks of the pictures and the sounds of a project: named, not written.  ``gone`` is a
    picture the project does not carry, ``missing`` a sound."""

    def __init__(self, log=None):
        self.log = log or (lambda text: None)
        self.written = set()
        self.sheets = []

    def sheet(self, graphic, rows, hue):
        self.sheets.append((graphic, rows, hue))
        return None if graphic == 'gone' else 'sheets/%s.png' % graphic

    def plane(self, graphic):
        return 'planes/%s.png' % graphic

    def sound(self, name):
        return None if name == 'missing' else 'se/%s.wav' % name


class ReaderTests(unittest.TestCase):

    def test_a_table_is_read_to_its_last_byte(self):
        one, two = [[0, 1, 100], [4, 5, 100]], [[7, 8, 9]]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'PkmnAnimations.rxdata')
            with open(path, 'wb') as f:
                f.write(_table(_record('Move:One', [one, two]), _record('Common:Two', [one])))
            records = anim_rxdata.load(path)
            table = anim_import.load_table(path)
            index, left_out = anim_import.import_table(table, tmp, tmp, common=('two',), files=_Files())
        self.assertEqual([r.cls for r in records], ['PBAnimation', 'PBAnimation'])
        self.assertEqual([type(r).__name__ for r in records], ['RUserClass'] * 2)
        self.assertEqual([r['name'] for r in table], ['Move:One', 'Common:Two'])
        self.assertEqual(table[0]['array'], [[[0, 1, 100], [4, 5, 100]], [[7, 8, 9]]])
        self.assertEqual((table[0]['graphic'], table[0]['hue'], table[1]['timing']), ('sheet', 0, []))
        # and the importer makes what it can of it: three numbers are no cel, so there are no frames
        self.assertEqual((index['clips'], left_out), ({}, [('Common:Two', 'no frames')]))

    def test_what_is_not_a_whole_dump_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'x.rxdata')
            with open(path, 'wb') as f:
                f.write(b'\x03\x04nope')
            with self.assertRaises(ValueError):
                anim_rxdata.load(path)
            with open(path, 'wb') as f:
                f.write(_table(_record('Common:Two', [[[1]]]))[:-3])          # cut short: not read to its end
            with self.assertRaises(ValueError):
                anim_rxdata.load(path)


# ---- the importer -------------------------------------------------------------------------------

def _cel(pattern=-2, x=384, y=96, **more):
    """A cel as the table holds it: what ``more`` names (``opacity``, ``visible``, ...) is set, the rest as
    a cel that says nothing of it means."""
    cel = list(anim_import.DEFAULTS)
    cel[anim_import.X], cel[anim_import.Y], cel[anim_import.PATTERN] = x, y, pattern
    for name, value in more.items():
        cel[getattr(anim_import, name.upper())] = value
    return cel


def _user(**more):
    more.setdefault('x', 128)
    more.setdefault('y', 224)
    return _cel(pattern=-1, **more)


def _effect_at(x, y, **more):
    return _cel(pattern=3, x=x, y=y, **more)


def _timing(frame, kind, **more):
    out = {'frame': frame, 'timingType': kind}
    out.update(more)
    return out


REST = [[_user(), _cel()], [_user(), _cel()]]


class ImporterTests(unittest.TestCase):

    def test_the_ids_of_clips(self):
        self.assertEqual(anim_import.clip_id('Move:Earthquake'), 'move:earthquake')
        self.assertEqual(anim_import.clip_id('Move:U-turn'), 'move:uturn')
        self.assertEqual(anim_import.clip_id('Move:10,000,000 Volt Thunderbolt'), 'move:10000000voltthunderbolt')
        self.assertEqual(anim_import.clip_id('OppMove:Ice Beam'), 'oppmove:icebeam')
        self.assertEqual(anim_import.clip_id('Common:Stat Up'), 'common:statup')
        self.assertEqual(anim_import.clip_id('Common:HealthUp'), 'common:healthup')
        self.assertIsNone(anim_import.clip_id('Move:No Such Move'))
        self.assertIsNone(anim_import.clip_id('OppMove:No Such Move'))
        for name in ('Status Anims', '', 'Move', 'Common', 'Move:'):
            self.assertIsNone(anim_import.clip_id(name), name)

    def test_what_a_record_holds_as_frames_and_timings(self):
        record = {'array': [
            [_user(), _cel(opacity=128)],
            [_user(x=200), None, [None] * 27],     # a cel the table does not hold, and one that says nothing
            [None, [1, 2, 3]],                      # not a cel: left out
            [], [],                                # empty frames at the end: dropped
        ], 'timing': [
            _timing(3, 0, name='hit2', volume=80, pitch=None),
            _timing(0, 0, name=''),                 # the user's cry
            _timing(1, 1, name='bg', opacity=None, bgX=None, bgY=None, colorRed=None),
            _timing(2, 2, duration=5, opacity=100, bgX=500, bgY=None, colorRed=0, colorGreen=0, colorBlue=0,
                    colorAlpha=0),
            _timing(0, 4, duration=0, opacity=None, bgX=None, bgY=None, colorRed=255, colorGreen=None,
                    colorBlue=None, colorAlpha=None),
        ]}
        user = [128, 224, 100, 0, 0, 0, 1, -1, 255, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 4]
        frames, dropped = anim_import.frames_of(record)
        self.assertEqual(frames, [
            [user, _cel(opacity=128)],
            [[200, 224, 100, 0, 0, 0, 1, -1, 255, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 4], None,
             list(anim_import.DEFAULTS)],
        ])
        self.assertEqual(dropped, 1)
        # by frame, a sound before what the frame sets; a colour that is nothing is not one
        self.assertEqual(anim_import.timings_of(record), [
            [0, 'se', '', 100, 100],
            [0, 'fg', 'move', 0, None, None, None, [255, 0, 0, 0]],
            [1, 'bg', 'set', 'bg', 255, 0, 0, [0, 0, 0, 0]],
            [2, 'bg', 'move', 5, 100, 500, None, None],
            [3, 'se', 'hit2', 80, 100],
        ])

    def test_where_a_move_lands(self):
        struck = [_user(), _cel(x=400)]
        # the one the move lands on is not as it rested: that frame
        self.assertEqual(anim_import.hit_frame([REST[0]] * 4 + [struck] * 2, []), 4)
        # it does not move: the first frame an effect stands where it stands
        frames = [REST[0], [_user(), _cel(), _effect_at(280, 96)], REST[0], [_user(), _cel(), _effect_at(380, 90)]]
        self.assertEqual(anim_import.hit_frame(frames, []), 3)
        # an effect that is not shown, or far from it, is none
        frames = [[_user(), _cel(), _effect_at(380, 90, visible=0)], [_user(), _cel(), _effect_at(100, 100)],
                  [_user(), _cel(), _effect_at(384 + 60, 96 - 60)]]
        self.assertEqual(anim_import.hit_frame(frames, []), 2)
        # it changes only at the very end (it is put back): an effect before that says where the move lands
        frames = [REST[0], REST[0], REST[0], [_user(), _cel(), _effect_at(384, 96)]] + [REST[0]] * 20 + [[_user(), _cel(opacity=200)]]
        self.assertEqual(anim_import.hit_frame(frames, []), 3)
        # else the other one, back where it rested after winding up
        self.assertEqual(anim_import.hit_frame([REST[0], [_user(y=230), _cel()], REST[0], REST[0]], []), 2)
        self.assertEqual(anim_import.hit_frame([REST[0]] * 4 + [[_user(y=230), _cel()]] * 3, []), 6)   # never back: the last
        # else the first sound after the first third, else the middle
        self.assertEqual(anim_import.hit_frame([REST[0]] * 10, [[1, 'se', 'x'], [8, 'se', 'y']]), 8)
        self.assertEqual(anim_import.hit_frame([REST[0]] * 10, [[1, 'se', 'x']]), 1)
        self.assertEqual(anim_import.hit_frame([REST[0]] * 10, []), 5)
        self.assertEqual(anim_import.hit_frame([], []), None)
        # the animation of the other side: the one the move lands on is in the user's slot
        frames = [REST[0], REST[0], [_user(x=140), _cel()], REST[0]]
        self.assertEqual(anim_import.hit_frame(frames, [], swapped=True), 2)
        self.assertEqual(anim_import.hit_frame(frames, []), 3)

    def test_the_moves_the_preset_teams_carry_most(self):
        table = [{'name': 'Move:Ice Beam'}, {'name': 'Move:Tackle'}, {'name': 'Move:Earthquake'},
                 {'name': 'OppMove:Ice Beam'}, {'name': 'Common:Sleep'}]
        use = {'icebeam': 9, 'tackle': 3, 'earthquake': 1, 'surf': 9}
        self.assertEqual(anim_import.most_used_moves(table, 2, use=use), ['icebeam', 'tackle'])
        self.assertEqual(anim_import.most_used_moves(table, 10, use=use), ['icebeam', 'tackle', 'earthquake'])
        self.assertEqual(anim_import.most_used_moves(table, 10, use={'icebeam': 3, 'tackle': 3, 'earthquake': 3}),
                         ['earthquake', 'icebeam', 'tackle'])                 # a tie goes by key
        self.assertEqual(anim_import.most_used_moves(table, 10, use={}), [])
        self.assertEqual(anim_import.clip_file('move:earthquake'), 'clips/move-earthquake.json')
        self.assertEqual(anim_import.slug('Gen 8 Fleur Cannon!'), 'gen-8-fleur-cannon')
        self.assertEqual(anim_import.slug('--'), 'x')

    def test_a_table_is_imported(self):
        moving = [REST[0], [_user(x=200), _cel(), _effect_at(384, 96)], REST[0]]
        records = [
            {'name': 'Move:Thunderbolt', 'graphic': 'bolt', 'array': [REST[0]] * 3, 'timing': []},
            {'name': 'Move:Tackle', 'graphic': 'tackle', 'array': moving,
             'timing': [_timing(1, 0, name='hit'),
                        _timing(0, 1, name='bg', opacity=100, bgX=5, bgY=0, colorRed=0, colorGreen=0,
                                colorBlue=0, colorAlpha=0)]},
            {'name': 'OppMove:Tackle', 'graphic': 'tackle', 'hue': 30, 'array': [REST[0]],
             'timing': [_timing(0, 0, name='missing')]},
            {'name': 'Common:Sleep', 'graphic': 'gone', 'array': [[_user(), _cel(), _effect_at(384, 96)]], 'timing': []},
            {'name': 'Move:Earthquake', 'graphic': 'gone', 'array': [[_user(), _cel(), _effect_at(384, 96)]], 'timing': []},
            {'name': 'Move:Surf', 'graphic': 'surf', 'array': [REST[0]], 'timing': []},
            {'name': 'Status Anims', 'array': []},
        ]
        files = _Files()
        with tempfile.TemporaryDirectory() as tmp:
            index, left_out = anim_import.import_table(records, tmp, tmp, moves=['tackle', 'earthquake', 'thunderbolt'],
                                                       common=('sleep',), files=files)
            self.assertEqual(sorted(os.listdir(tmp)), ['CREDITS.md', 'clips', 'index.json', 'planes', 'se', 'sheets'])
            with open(os.path.join(tmp, 'index.json')) as f:
                self.assertEqual(json.load(f), index)
            with open(os.path.join(tmp, index['clips']['move:tackle']['file'])) as f:
                clip = json.load(f)
            with open(os.path.join(tmp, 'clips', 'oppmove-tackle.json')) as f:
                other = json.load(f)
            with open(os.path.join(tmp, 'CREDITS.md')) as f:
                credits = f.read()
        self.assertEqual(sorted(index['clips']), ['move:tackle', 'move:thunderbolt', 'oppmove:tackle'])
        self.assertEqual(index['clips']['move:tackle'],
                         {'n': 3, 'hit': 1, 'sheet': 'sheets/tackle.png', 'file': 'clips/move-tackle.json'})
        # read off the clip it would be the middle frame: HIT_OVERRIDES says where Thunderbolt lands
        self.assertEqual(index['clips']['move:thunderbolt']['hit'], anim_import.HIT_OVERRIDES['move:thunderbolt'])
        self.assertEqual((index['v'], index['fps'], index['source']), (1, 20, anim_import.SOURCE_URL))
        self.assertEqual(index['moves'], {'tackle': {'move': 'move:tackle', 'opp': 'oppmove:tackle'},
                                          'thunderbolt': {'move': 'move:thunderbolt'}})      # no OppMove of it
        self.assertEqual(index['commons'], {})
        self.assertEqual((clip['id'], clip['sheet'], clip['frames'], clip['timing']), (
            'move:tackle', 'sheets/tackle.png', moving,
            [[0, 'bg', 'set', 'planes/bg.png', 100, 5, 0, [0, 0, 0, 0]], [1, 'se', 'se/hit.wav', 100, 100]]))
        # a sound the project does not carry is not played
        self.assertEqual((other['timing'], other['frames']), ([], [REST[0]]))
        self.assertEqual(left_out, [('Common:Sleep', "its sheet 'gone' is not there"),
                                    ('Move:Earthquake', "its sheet 'gone' is not there")])
        # the cels of the two Pokémon draw no cell of the sheet: only a clip with effects needs one, cut
        # to the rows its cells lie in
        self.assertEqual(files.sheets, [('gone', 1, 0), ('gone', 1, 0), ('tackle', 1, 0)])
        self.assertEqual(files.written, {'clips/move-tackle.json', 'clips/move-thunderbolt.json',
                                         'clips/oppmove-tackle.json'})
        self.assertIn('The Gen 9 Move Animation Project', credits)
        self.assertIn(anim_import.SOURCE_URL, credits)


if __name__ == '__main__':
    unittest.main()
