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
        # what stands by the target from the first frame on is the wind-up (the orbs Absorb gathers), not the
        # blow: a picture that was not there is; without one, the first sound after the first third, else the
        # middle -- never the first frame
        orbs = [_user(), _cel(), _effect_at(384, 96)]
        burst = [_user(), _cel(), _effect_at(384, 96), _cel(pattern=5, x=380, y=96)]
        self.assertEqual(anim_import.hit_frame([orbs, orbs, burst], []), 2)
        self.assertEqual(anim_import.hit_frame([orbs] * 20, [[0, 'se', 'x'], [11, 'se', 'y']]), 11)
        self.assertEqual(anim_import.hit_frame([orbs] * 9, [[0, 'se', 'x']]), 4)          # a sound of the first frame says nothing
        self.assertEqual(anim_import.hit_frame([orbs, orbs, orbs, REST[0], REST[0]], []), 2)      # nothing tells: the middle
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

    def test_the_names_of_files(self):
        self.assertEqual(anim_import.clip_file('move:earthquake'), 'clips/move-earthquake.json')
        self.assertEqual(anim_import.slug('Gen 8 Fleur Cannon!'), 'gen-8-fleur-cannon')
        self.assertEqual(anim_import.slug('--'), 'x')

    def test_everything_is_taken_unless_some_are_named(self):
        """Without ``moves`` and ``common`` every record that names a move of the engine and every common
        one is taken; a record that names a move the engine has not, a heading or no animation at all is not
        (and is not "left out": that is for what cannot be played)."""
        records = [{'name': 'Move:Thunderbolt', 'graphic': 'bolt', 'array': [REST[0]], 'timing': []},
                   {'name': 'Move:No Such Move', 'graphic': 'x', 'array': [REST[0]], 'timing': []},
                   {'name': 'OppMove:Tackle', 'graphic': 'tackle', 'array': [REST[0]], 'timing': []},
                   {'name': 'Common:Sleep', 'graphic': 'sleep', 'array': [REST[0]], 'timing': []},
                   {'name': 'Common:ZPower', 'graphic': 'z', 'array': [REST[0]], 'timing': []},
                   {'name': '~ Gen 1 Moves ~', 'array': []}]
        with tempfile.TemporaryDirectory() as tmp:
            index, left_out = anim_import.import_table(records, tmp, tmp, files=_Files())
            self.assertEqual(sorted(os.listdir(tmp)),
                             ['COVERAGE.md', 'CREDITS.md', 'clips', 'index.json', 'planes', 'se', 'sheets'])
            with open(os.path.join(tmp, 'COVERAGE.md')) as f:
                report = f.read()
        self.assertEqual(sorted(index['clips']),
                         ['common:sleep', 'common:zpower', 'move:thunderbolt', 'oppmove:tackle'])
        self.assertEqual(index['moves'], {'tackle': {'opp': 'oppmove:tackle'}, 'thunderbolt': {'move': 'move:thunderbolt'}})
        self.assertEqual(index['commons'], {'sleep': 'common:sleep', 'zpower': 'common:zpower'})
        self.assertEqual(left_out, [])
        self.assertTrue(report.startswith('# Coverage: the moves of Pokemon_Battle_Env'), report[:80])
        self.assertNotIn('Left out', report)                 # nothing could not be played: not said
        self.assertIn('| `common:sleep` | 1 |', report)      # every clip says how long it is and what plays it

    def test_what_stays_on_the_field_while_a_weather_or_a_terrain_lasts(self):
        """The clip a weather or a terrain opens with says in the catalog how it stays on the field (KEEP);
        each weather and each terrain the engine has opens with one of them."""
        from main import beats
        self.assertEqual(sorted(anim_import.KEEP), sorted(set(beats.FIELD.values())))
        for clip, keep in anim_import.KEEP.items():
            self.assertTrue(clip.startswith('common:'), clip)
            if 'loop' in keep:
                self.assertLess(keep['loop'][0], keep['loop'][1], clip)
        records = [{'name': 'Common:Rain', 'graphic': 'weather', 'array': [REST[0]] * 30, 'timing': []},
                   {'name': 'Common:Stat Up', 'graphic': 'stat', 'array': [REST[0]], 'timing': []}]
        with tempfile.TemporaryDirectory() as tmp:
            index, _ = anim_import.import_table(records, tmp, tmp, files=_Files())
        self.assertEqual(index['clips']['common:rain']['keep'], {'loop': [0, 30], 'tint': [24, 48, 128, 0.14]})
        self.assertNotIn('keep', index['clips']['common:statup'])
        # in words, for the report
        self.assertEqual(anim_import.kept({'loop': [0, 30], 'tint': [24, 48, 128, 0.14]}),
                         'frames 0 to 30 over and over; a tint')
        self.assertEqual(anim_import.kept({'hold': 10, 'scroll': 25}),
                         'the planes of frame 10 kept; the plane blown 25 pixels a frame')
        self.assertEqual(anim_import.kept({'hold': 8, 'planes': 0.35}), 'the planes of frame 8 kept at 35 %')

    def test_the_assets_say_how_the_weather_and_the_terrain_stay_on_the_field(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resource', 'assets', 'fx',
                            'index.json')
        if not os.path.isfile(path):
            raise unittest.SkipTest('the assets carry no animations (resource/assets/fx)')
        with open(path) as f:
            clips = json.load(f)['clips']
        for clip, keep in anim_import.KEEP.items():
            self.assertIn(clip, clips, clip)
            self.assertEqual(clips[clip]['keep'], keep)
            if 'loop' in keep:
                self.assertTrue(0 <= keep['loop'][0] < keep['loop'][1] <= clips[clip]['n'], clip)
            if 'hold' in keep:
                self.assertTrue(0 <= keep['hold'] < clips[clip]['n'], clip)

    def test_the_report_of_the_coverage(self):
        index = {'clips': {'move:tackle': {'n': 3, 'hit': 1}, 'oppmove:tackle': {'n': 3, 'hit': 1},
                           'common:rain': {'n': 30, 'hit': 3, 'keep': {'loop': [0, 30]}},
                           'common:useitem': {'n': 12, 'hit': 2}},
                'moves': {'tackle': {'move': 'move:tackle', 'opp': 'oppmove:tackle'}, 'surf': {'move': None}},
                'commons': {'rain': 'common:rain', 'useitem': 'common:useitem'}}
        moves = {'tackle': {'name': 'Tackle'}, 'surf': {'name': 'Surf'}, 'struggle': {'name': 'Struggle'}}
        text = anim_import.coverage_text(
            index, moves, {'Tackle': 'tackle', 'Surf': 'surf', 'Hidden Power Fire': 'hiddenpowerfire'}, teams=2,
            played={'common:rain': ['RainDance'], 'common:useitem': ['knockoff', 'trick']},
            left_out=[('Common:Sleep', 'no frames')])
        lines = text.split('\n')
        self.assertEqual(lines[0], '# Coverage: the moves of Pokemon_Battle_Env and the clips in `fx/`')
        self.assertEqual(lines[4], '**Clips.** 4: 2 moves (1 of them also with the animation made for the other side)'
                                    ' and 2 common ones.')
        self.assertTrue(lines[6].startswith('**The moves of the engine.** It has 3; 2 of them (66.7 %) have a clip here;'
                                            ' the page shows the other 1'), lines[6])
        self.assertEqual(lines[8], '`struggle` (Struggle).')             # the one without, by key
        self.assertTrue(lines[10].startswith('**The preset teams.** The 2 teams of `team/` carry 3 ways of writing a'
                                             ' move (a Hidden Power by its type is one each); 2 of them (66.7 %) have a'
                                             ' clip here.'), lines[10])
        self.assertEqual(lines[11], 'Without one: Hidden Power Fire (`hiddenpowerfire`).')
        self.assertEqual(lines[15:19], [
            '| clip | frames | lands on | played by | stays on the field |', '|---|---|---|---|---|',
            '| `common:rain` | 30 | 3 | `RainDance` | frames 0 to 30 over and over |',
            '| `common:useitem` | 12 | 2 | `knockoff`, `trick` | -- |'])
        self.assertEqual(lines[19:], ['', '**Left out** (records that cannot be played):', '- Common:Sleep: no frames', ''])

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
            self.assertEqual(sorted(os.listdir(tmp)),
                             ['COVERAGE.md', 'CREDITS.md', 'clips', 'index.json', 'planes', 'se', 'sheets'])
            with open(os.path.join(tmp, 'COVERAGE.md')) as f:
                report = f.read()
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
        # the report is of the engine's own move table: a move not taken has no clip there, and what could
        # not be played is said with why
        from data.moves import Moves
        self.assertIn('It has %d; 2 of them' % len(Moves), report)
        self.assertIn('`earthquake` (Earthquake)', report)
        self.assertIn('`surf` (Surf)', report)
        self.assertNotIn('`tackle` (Tackle)', report)
        self.assertTrue(report.endswith('- Common:Sleep: its sheet \'gone\' is not there\n'
                                      '- Move:Earthquake: its sheet \'gone\' is not there\n'), report[-200:])


if __name__ == '__main__':
    unittest.main()
