"""Tests of the dump of the two clients' battle windows (``tools/ui_dump.py``).

Run from the repository root::

    python -m unittest tests.test_ui_dump -v

The comparison of two dumps is pure Python and is tested here without a window.  The dump of the
desktop window is made once over a small hand-made stream, in a process of its own (it needs PyQt5
and the assets of the tree).  The dump of the page is made in the same way only where a page is served
(``POKE_WEB``, as ``tools/ui_dump.py run`` serves one) and a browser can be started: elsewhere that
test is skipped, and says why.
"""
import copy
import gzip
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.ui_dump as D                                         # noqa: E402

TOOL = os.path.join(ROOT, 'tools', 'ui_dump.py')
KEYS = ['moves', 'switch', 'mega', 'z', 'buttons', 'icons', 'round', 'prompt', 'my', 'foe', 'cond', 'log',
        'snapshots', 'replay_index', 'replay_active', 'flags']


def _dump(text='Surf'):
    """A dump of the shape the tool writes, small: one move button, one side of the field."""
    return {'moves': [{'text': text, 'enabled': True, 'tip': '', 'look': 'idle'}], 'switch': [],
            'mega': {'checked': False, 'enabled': False, 'tip': 'Mega Evolution: cannot be used now.', 'pic': 'mega.png',
                     'loaded': True},
            'buttons': {'surrender': ['Forfeit', True, True]},
            'icons': None,
            'round': ['Round 1', ''], 'prompt': ['Choose a move', True, 10.0],
            'my': {'badges': [False, '', '', None, None], 'track': True, 'hp_w': 150, 'hp_rgb': '83,121,28'},
            'cond': [['—', '']] * 3, 'log': 'Round 1\n', 'snapshots': 1, 'replay_index': 0, 'replay_active': False,
            'flags': [True, False, False, False, False, 1]}


def _line(i, phase, dump):
    return json.dumps({'i': i, 'phase': phase, 'dump': dump}, ensure_ascii=False) + '\n'


def _write(path, rows):
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'wt', encoding='utf-8') as handle:
        handle.writelines(rows)


class DiffTests(unittest.TestCase):
    """One dump against another: what is found, and by what path."""

    def test_the_same_dump_differs_nowhere(self):
        self.assertEqual(D.diff(_dump(), copy.deepcopy(_dump())), [])

    def test_a_changed_text_is_found_by_its_path(self):
        other = _dump('Water Shuriken')
        other['my']['hp_w'] = 120
        self.assertEqual(D.diff(_dump(), other), [('/moves/0/text', 'Surf', 'Water Shuriken'), ('/my/hp_w', 150, 120)])

    def test_null_against_a_number_is_a_difference_and_null_against_null_is_none(self):
        # a hidden control stands nowhere: that is not a width
        self.assertTrue(D.differs(None, 66))
        self.assertTrue(D.differs(66, None))
        self.assertFalse(D.differs(None, None))
        self.assertEqual(D.diff({'a': None}, {'a': 66.0}), [('/a', None, 66.0)])

    def test_a_nan_is_a_difference_against_anything_but_another_nan(self):
        nan = float('nan')
        self.assertTrue(D.differs(nan, 66.0))
        self.assertTrue(D.differs(nan, None))
        self.assertFalse(D.differs(nan, nan))
        self.assertEqual(D.diff({'a': nan}, {'a': 66.0}), [('/a', nan, 66.0)])

    def test_two_numbers_within_tolerance_are_one_number(self):
        self.assertFalse(D.differs(66, 66.005))
        self.assertFalse(D.differs(150, 150.0))
        self.assertTrue(D.differs(66, 66.02))
        self.assertTrue(D.differs(66, 67))

    def test_a_ticked_box_is_not_the_number_it_equals_in_python(self):
        self.assertTrue(D.differs(True, 1))
        self.assertTrue(D.differs(0, False))
        self.assertFalse(D.differs(True, True))
        self.assertFalse(D.differs(0, 0))

    def test_lists_that_differ_in_length_say_so(self):
        self.assertEqual(D.diff({'a': [1, 2]}, {'a': [1, 2, 3]}), [('/a/len', 2, 3)])
        self.assertEqual(D.diff({'a': [1, 2, 3]}, {'a': [1, 2]}), [('/a/len', 3, 2)])

    def test_a_key_only_on_one_dump_is_found_whatever_its_value(self):
        self.assertEqual(D.diff({'a': 1}, {'a': 1, 'b': None}), [('/b', None, None)])
        self.assertEqual(D.diff({'a': 1, 'icons': None}, {'a': 1}), [('/icons', None, None)])

    def test_hidden_and_shown_badges_are_not_the_same_thing(self):
        hidden = {'badges': [False, '', '', None, None]}
        shown = {'badges': [True, 'BRN', '', 90, 250]}
        self.assertEqual([path for path, _, _ in D.diff(hidden, shown)],
                         ['/badges/0', '/badges/1', '/badges/3', '/badges/4'])


class CompareFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = os.path.join(self.tmp.name, 'a.jsonl')
        self.b = os.path.join(self.tmp.name, 'b.jsonl')
        self.rows = [_line(-1, 'initial', _dump()), _line(0, 'msg', _dump()), _line(1, 'sent', _dump())]

    def test_two_files_are_compared_record_by_record(self):
        _write(self.a, self.rows)
        other = [_line(-1, 'initial', _dump()), _line(0, 'msg', _dump('Watr')), _line(1, 'sent', _dump())]
        _write(self.b, other)
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b)
        self.assertEqual((records, bad, reason), (3, 1, None))
        self.assertEqual(by_field, {'/moves/0/text': 1})
        self.assertTrue(any(line.startswith('/moves/0/text  (1)') for line in lines), lines)
        self.assertTrue(any('Watr' in line for line in lines), lines)       # the example says what differs

    def test_files_whose_events_are_not_the_same_are_not_compared(self):
        _write(self.a, self.rows)
        _write(self.b, self.rows[:2])
        _, records, _, _, reason = D.compare_files(self.a, self.b)
        self.assertEqual(records, 2)
        self.assertTrue(reason and 'not the same' in reason)

    def test_skipped_paths_are_left_out(self):
        _write(self.a, self.rows)
        other = [_line(-1, 'initial', _dump()), _line(0, 'msg', _dump()), _line(1, 'sent', _dump())]
        other[2] = _line(1, 'sent', dict(_dump(), my={'hp_w': 0}))
        _write(self.b, other)
        _, _, bad, _, _ = D.compare_files(self.a, self.b)
        self.assertEqual(bad, 1)
        _, _, bad, by_field, _ = D.compare_files(self.a, self.b, skip=['/my'])
        self.assertEqual((bad, by_field), (0, {}))

    def test_the_records_of_a_beat_can_be_left_out(self):
        """With the animations on the page is brought up to date by the closing lines of a beat and the desktop
        is not until the message after it (PENDING_ISSUES.md): between two asks the two are not next to each
        other; the records of a beat are left out on request, and said how many."""
        rows = [_line(-1, 'initial', _dump()), _line(0, 'msg', _dump()), _line(1, 'beat', _dump()),
                _line(2, 'beat', _dump('Watr'))]
        _write(self.a, rows)
        _write(self.b, [_line(-1, 'initial', _dump()), _line(0, 'msg', _dump()), _line(1, 'beat', _dump('No')),
                        _line(2, 'beat', _dump())])
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b)
        self.assertEqual((records, bad, reason), (4, 2, None))
        self.assertFalse(any('left out' in line for line in lines))
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b, no_beats=True)
        self.assertEqual((records, bad, by_field, reason), (2, 0, {}, None))
        self.assertIn('records of a beat left out: 2', lines)
        da, db = os.path.join(self.tmp.name, 'da'), os.path.join(self.tmp.name, 'db')     # the command compares by name
        os.makedirs(da)
        os.makedirs(db)
        _write(os.path.join(da, 'one.jsonl'), rows)
        _write(os.path.join(db, 'one.jsonl'), [_line(-1, 'initial', _dump()), _line(0, 'msg', _dump()),
                                              _line(1, 'beat', _dump()), _line(2, 'beat', _dump())])
        out = io.StringIO()
        with redirect_stdout(out):
            code = D.main(['compare', da, db, '--no-beats'])
        self.assertEqual((code, 'records compared: 2, differing: 0' in out.getvalue(),
                          'records of a beat left out: 2' in out.getvalue()), (0, True, True), out.getvalue())
        with redirect_stdout(io.StringIO()) as out:
            code = D.main(['compare', da, db])
        self.assertEqual((code, 'records compared: 4, differing: 1' in out.getvalue(),
                          'left out' in out.getvalue()), (1, True, False), out.getvalue())   # without it they differ

    def test_a_path_can_be_left_out_in_the_records_of_one_phase_only(self):
        """``phase:/path``: a field is left out where it is known to differ and compared everywhere else -- the
        prompt of a window opened online differs between the clients before the first message, and must not after."""
        waiting = ['', False, 9.0]
        _write(self.a, [_line(-1, 'initial', dict(_dump(), prompt=waiting)), _line(0, 'msg', _dump())])
        _write(self.b, [_line(-1, 'initial', dict(_dump(), prompt=['Waiting for a match…', True, 10])),
                        _line(0, 'msg', _dump())])
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b)
        self.assertEqual((records, bad, by_field, reason),
                         (2, 1, {'/prompt/0': 1, '/prompt/1': 1, '/prompt/2': 1}, None))
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b, skip=('initial:/prompt',))
        self.assertEqual((records, bad, by_field, reason), (2, 0, {}, None))
        _write(self.b, [_line(-1, 'initial', dict(_dump(), prompt=['Waiting for a match…', True, 10])),
                        _line(0, 'msg', dict(_dump(), prompt=['Choose a Pokémon', True, 10.0]))])   # a real one
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b, skip=('initial:/prompt',))
        self.assertEqual((records, bad, by_field), (2, 1, {'/prompt/0': 1}))       # still found: another phase
        lines, records, bad, by_field, reason = D.compare_files(self.a, self.b, skip=('/prompt',))
        self.assertEqual((records, bad, by_field), (2, 0, {}))                      # without a phase: everywhere
        da, db = os.path.join(self.tmp.name, 'da'), os.path.join(self.tmp.name, 'db')
        os.makedirs(da)
        os.makedirs(db)
        _write(os.path.join(da, 'one.jsonl'), [_line(-1, 'initial', dict(_dump(), prompt=waiting))])
        _write(os.path.join(db, 'one.jsonl'), [_line(-1, 'initial', dict(_dump(), prompt=['Waiting', True, 10]))])
        out = io.StringIO()
        with redirect_stdout(out):
            code = D.main(['compare', da, db, '--skip', 'initial:/prompt'])
        self.assertEqual((code, 'records compared: 1, differing: 0' in out.getvalue()), (0, True), out.getvalue())

    def test_a_dump_written_twice_for_one_event_is_refused(self):
        _write(self.a, [_line(0, 'msg', _dump()), _line(0, 'msg', _dump())])
        with self.assertRaises(ValueError):
            D.load_dumps(self.a)

    def test_the_exit_code_and_the_report_of_the_command(self):
        da, db = os.path.join(self.tmp.name, 'da'), os.path.join(self.tmp.name, 'db')
        os.makedirs(da)
        os.makedirs(db)
        _write(os.path.join(da, 'one.seat1.online.jsonl'), self.rows)
        _write(os.path.join(db, 'one.seat1.online.jsonl'), self.rows)
        out = io.StringIO()
        with redirect_stdout(out):
            code = D.main(['compare', da, db])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn('records compared: 3, differing: 0', out.getvalue())
        _write(os.path.join(db, 'one.seat1.online.jsonl'), [_line(-1, 'initial', _dump('No'))] + self.rows[1:])
        out = io.StringIO()
        with redirect_stdout(out):
            code = D.main(['compare', da, db, '--examples', '1'])
        self.assertEqual(code, 1)
        self.assertIn("{'/moves/0/text': 1}", out.getvalue())
        _write(os.path.join(db, 'two.seat1.online.jsonl'), self.rows)
        out = io.StringIO()
        with redirect_stdout(out):
            code = D.main(['compare', da, db])
        self.assertEqual(code, 2)                     # a file on one side only
        self.assertIn('only on one side', out.getvalue())


class RunsTests(unittest.TestCase):
    def test_every_stream_online_and_seat_one_against_the_computer_except_the_lost_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('a.seat0', 'a.seat1', 'reconnect_asked.seat0', 'reconnect_asked.seat1'):
                _write(os.path.join(tmp, name + '.jsonl.gz'), [])
            self.assertEqual([(os.path.basename(p).split('.jsonl')[0], mode, who, run)
                              for p, mode, who, run in D.runs_for(tmp)],
                             [('a.seat0', 'online', 'Satoshi', 'a.seat0.online'),
                              ('a.seat1', 'online', 'BJK', 'a.seat1.online'),
                              ('a.seat1', 'offline', 'BJK', 'a.seat1.offline'),
                              ('reconnect_asked.seat0', 'online', 'Satoshi', 'reconnect_asked.seat0.online'),
                              ('reconnect_asked.seat1', 'online', 'BJK', 'reconnect_asked.seat1.online')])

    def test_a_stream_is_read_gzipped_or_not(self):
        events = [{'msg': {'state': {}, 'log': '', 'action_required': None}}, {'sent': {'type': 0, 'item': 1}},
                  {'offline': True}]
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('s.jsonl.gz', 's.jsonl'):
                path = os.path.join(tmp, name)
                _write(path, [json.dumps(e) + '\n' for e in events] + ['\n'])
                self.assertEqual(D.read_stream(path), events)


def _pyqt5():
    return importlib.util.find_spec('PyQt5') is not None


def _small_stream(tmp):
    """A stream of four events over a mid-battle state, as the tests of the window build one."""
    from tests.test_ui_status import _state
    state = _state()
    events = [{'msg': {'state': state, 'log': 'Round 1', 'action_required': None}},
              {'msg': {'state': state, 'log': '', 'action_required': 1}},
              {'sent': {'type': 0, 'item': 0}},
              {'msg': {'state': _state(loser='Raichu'), 'log': 'Raichu lost!', 'action_required': None}}]
    path = os.path.join(tmp, 'small.seat1.jsonl')
    _write(path, [json.dumps(e, ensure_ascii=False) + '\n' for e in events])
    return path


def _check_dump(test, path, side):
    with open(path, encoding='utf-8') as handle:
        rows = [json.loads(line) for line in handle]
    test.assertEqual([(row['i'], row['phase']) for row in rows],
                     [(0, 'msg'), (1, 'msg'), (2, 'sent'), (3, 'msg')])
    first = rows[0]['dump']
    test.assertEqual(list(first), KEYS)
    for row in rows:
        dump = row['dump']
        test.assertEqual([len(dump[k]) for k in ('moves', 'switch', 'cond')], [4, 6, 3], row['i'])
        test.assertEqual(sorted(dump['buttons']), ['connect', 'rematch', 'replay', 'surrender'])
        test.assertEqual(sorted(dump['mega']), ['checked', 'enabled', 'loaded', 'pic', 'tip'])
        for side_name in ('my', 'foe'):
            test.assertEqual(sorted(dump[side_name]),
                             ['badges', 'caption', 'hp_rgb', 'hp_w', 'movie', 'pct', 'running', 'tip', 'track'])
            test.assertEqual(len(dump[side_name]['badges']), 5)
            test.assertEqual(len(dump[side_name]['caption']), 3)
        test.assertEqual(len(dump['flags']), 6)
    test.assertEqual(rows[1]['dump']['flags'][-1], 1)            # the message asks the seat for a move
    test.assertIn('Round 1', first['log'])
    with open(path + '.sent', encoding='utf-8') as handle:
        test.assertEqual(json.load(handle), [[0, 0]])


def _never_asked_stream(tmp):
    """One message that asks for nothing, over a mid-battle state: one of those a client is given that comes back
    after it answered -- to a window that was asked for nothing in its life (PR #92)."""
    from tests.test_ui_status import _state
    events = [{'msg': {'state': _state(), 'log': 'Round 3', 'action_required': None}}]
    path = os.path.join(tmp, 'never.seat1.jsonl')
    _write(path, [json.dumps(e, ensure_ascii=False) + '\n' for e in events])
    return path


def _check_never_asked(test, path, first_prompt):
    """A window that was never asked shows the message and has nothing to click, although the masks allow the moves
    and the switches: it waits for the opponent (until PR #92 the inputs were lit).  ``first_prompt`` is what the
    window says as its prompt before its first message."""
    with open(path, encoding='utf-8') as handle:
        rows = [json.loads(line) for line in handle]
    test.assertEqual([(row['i'], row['phase']) for row in rows], [(-1, 'initial'), (0, 'msg')])
    test.assertEqual(rows[0]['dump']['prompt'][0], first_prompt)
    dump = rows[-1]['dump']
    test.assertEqual(dump['prompt'][0], 'Waiting for the opponent…')
    test.assertEqual([(move['text'], move['enabled']) for move in dump['moves']],
                     [('Earthquake\n16/16', False), ('Stone Edge\n16/16', False), ('U-turn\n16/16', False),
                      ('Stealth Rock\n16/16', False)])
    test.assertEqual((dump['mega']['enabled'], dump['z']['enabled']), (False, False))
    test.assertEqual([(slot['enabled'], slot['text']) for slot in dump['switch']],
                     [(False, 'Pikachu\n100/100')] * 6)               # the team is shown all the same


class DesktopDumpTests(unittest.TestCase):
    """The window of its own of the desktop client over the small stream, in a process of its own."""

    @unittest.skipUnless(_pyqt5(), 'needs PyQt5')
    def test_the_window_dumps_what_it_shows_over_a_small_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'qt.jsonl')
            run = subprocess.run([sys.executable, '-W', 'ignore', TOOL, 'qt', _small_stream(tmp), out, '--mode', 'offline',
                                  '--name', 'BJK'], cwd=ROOT, capture_output=True, text=True, timeout=240)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])
            self.assertNotIn('MESSAGE BOX', run.stderr)
            _check_dump(self, out, 'qt')

    @unittest.skipUnless(_pyqt5(), 'needs PyQt5')
    def test_a_window_that_was_never_asked_has_nothing_to_click(self):
        """A desktop client restarted into its battle is asked for nothing (PR #92): its window has nothing to click."""
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'never-qt.jsonl')
            run = subprocess.run([sys.executable, '-W', 'ignore', TOOL, 'qt', _never_asked_stream(tmp), out, '--mode',
                                  'online', '--name', 'BJK'], cwd=ROOT, capture_output=True, text=True, timeout=240)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])
            self.assertNotIn('MESSAGE BOX', run.stderr)
            _check_never_asked(self, out, '')              # the desktop window says nothing until its first message


class PageDumpTests(unittest.TestCase):
    """The page's window over the same stream, where a page is served and a browser can start."""

    @unittest.skipUnless(os.environ.get('POKE_WEB'), 'needs a served page: set POKE_WEB to the address of a running server')
    @unittest.skipUnless(importlib.util.find_spec('playwright'), 'needs playwright')
    def test_the_page_dumps_the_same_keys_over_the_small_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'web.jsonl')
            run = subprocess.run([sys.executable, '-W', 'ignore', TOOL, 'web', _small_stream(tmp), out, '--mode', 'offline',
                                  '--name', 'BJK'], cwd=ROOT, capture_output=True, text=True, timeout=240)
            self.assertEqual(run.returncode, 0, (run.stdout[-1500:] + run.stderr[-2000:]))
            self.assertNotIn('[pageerror]', run.stdout)
            _check_dump(self, out, 'web')

    @unittest.skipUnless(os.environ.get('POKE_WEB'), 'needs a served page: set POKE_WEB to the address of a running server')
    @unittest.skipUnless(importlib.util.find_spec('playwright'), 'needs playwright')
    def test_a_page_that_was_never_asked_has_nothing_to_click(self):
        """A page reloaded after it answered is asked for nothing (PR #92): as the desktop window's, in the browser."""
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'never-web.jsonl')
            run = subprocess.run([sys.executable, '-W', 'ignore', TOOL, 'web', _never_asked_stream(tmp), out, '--mode',
                                  'online', '--name', 'BJK'], cwd=ROOT, capture_output=True, text=True, timeout=240)
            self.assertEqual(run.returncode, 0, (run.stdout[-1500:] + run.stderr[-2000:]))
            self.assertNotIn('[pageerror]', run.stdout)
            # a page opened online says at once that it waits for a match (the wording comes with /api/config; until
            # batch 4h the page worked its prompt out itself at every layout): as it did before that batch.  Between
            # that batch and its gate the first prompt was not said, and the ``initial`` records of the page's dumps
            # differed from the baseline's (18 of them).  The desktop window says nothing there: the difference the
            # dump tool registers as ``initial:/prompt``
            _check_never_asked(self, out, 'Waiting for a match…')

    @unittest.skipUnless(os.environ.get('POKE_WEB'), 'needs a served page: set POKE_WEB to the address of a running server')
    @unittest.skipUnless(importlib.util.find_spec('playwright'), 'needs playwright')
    def test_what_a_page_is_asked_after_it_answers_and_when_another_battle_begins(self):
        """The page is fed what a channel of the server gives it (the tool keeps a ``PageView``, as ``LocalBattle``
        and ``OnlineLink`` do; batch 4h of the refactor).  Asked for its lead, the page answers: the message after it
        asks for nothing, and nothing is lit until a message asks again (PR #92).  The battle ends, a rematch is asked
        for and begins: nothing of the battle before is remembered and nothing is asked.  Online, the page's line is
        lost after it answered, and it comes back to a message that asks for nothing.  (What the page shows after
        each event was printed before it was written here.)"""
        from tests.test_ui_status import _state

        def page(name, mode, events):
            with tempfile.TemporaryDirectory() as tmp:
                stream, out = os.path.join(tmp, name + '.seat1.jsonl'), os.path.join(tmp, 'web.jsonl')
                _write(stream, [json.dumps(e, ensure_ascii=False) + '\n' for e in events])
                run = subprocess.run([sys.executable, '-W', 'ignore', TOOL, 'web', stream, out, '--mode', mode,
                                      '--name', 'BJK'], cwd=ROOT, capture_output=True, text=True, timeout=240)
                self.assertEqual(run.returncode, 0, (run.stdout[-1500:] + run.stderr[-2000:]))
                self.assertNotIn('[pageerror]', run.stdout)
                with open(out, encoding='utf-8') as handle:
                    rows = [json.loads(line) for line in handle]
                with open(out + '.sent', encoding='utf-8') as handle:
                    sent = json.load(handle)
            return rows, sent

        def shown(rows):               # of each event: the prompt, whether the moves and the switches are lit
            return [(row['i'], row['phase'], row['dump']['prompt'][0], [move['enabled'] for move in row['dump']['moves']],
                     [slot['enabled'] for slot in row['dump']['switch']]) for row in rows]

        def enabled(row):              # what the four buttons of the menu allow
            return {name: state[1] for name, state in row['dump']['buttons'].items()}

        asked, no, off = [False, True, True, True, True, True], [False] * 4, [False] * 6
        rows, sent = page('answered', 'offline', [
            {'msg': {'state': _state(), 'log': 'Round 3', 'action_required': 2}},                       # asked for its lead
            {'sent': {'type': 3, 'item': 1}},                                                         # it sends out its second
            {'msg': {'state': dict(_state(), round=4), 'log': 'Round 4', 'action_required': None}},    # asked for nothing
            {'msg': {'state': _state(loser='Raichu'), 'log': 'Raichu lost!', 'action_required': 3}},    # the battle is over
            {'rematch': True},
            {'msg': {'state': _state(), 'log': 'New battle started.', 'action_required': None}},       # another battle
            {'msg': {'state': _state(), 'log': '', 'action_required': 2}},                            # asked for its lead
        ])
        self.assertEqual(sent, [[3, 1]])
        self.assertEqual(shown(rows), [
            (0, 'msg', 'Choose a Pokémon to send out', no, asked), (1, 'sent', 'Resolving turn…', no, off),
            (2, 'msg', 'Resolving turn…', no, off), (3, 'msg', 'Victory!', no, off), (4, 'rematch', '', no, off),
            (5, 'msg', 'Resolving turn…', no, off), (6, 'msg', 'Choose a Pokémon to send out', no, asked)])
        # (begun, over): the other battle is not the one that ended
        self.assertEqual([row['dump']['flags'][:2] for row in rows], [
            [True, False], [True, False], [True, False], [True, True], [False, False], [True, False], [True, False]])
        self.assertEqual((enabled(rows[3]), enabled(rows[5])), (
            {'connect': True, 'surrender': False, 'rematch': True, 'replay': True},
            {'connect': True, 'surrender': True, 'rematch': False, 'replay': False}))
        rows, sent = page('came_back', 'online', [
            {'msg': {'state': _state(), 'log': 'Round 3', 'action_required': 2}},
            {'sent': {'type': 3, 'item': 1}},
            {'offline': True},                                                                           # the line is lost
            {'msg': {'state': dict(_state(), round=4), 'log': 'Round 4', 'action_required': None}},    # it comes back
        ])
        self.assertEqual(sent, [[3, 1]])
        # the window opened online says first that it waits for a match (the test of the page that was never asked
        # looks at the same line of its own stream)
        self.assertEqual(shown(rows), [
            (-1, 'initial', 'Waiting for a match…', no, off), (0, 'msg', 'Choose a Pokémon to send out', no, asked),
            (1, 'sent', 'Waiting for the opponent…', no, off), (2, 'offline', 'Waiting for a match…', no, off),
            (3, 'msg', 'Waiting for the opponent…', no, off)])
        self.assertEqual([row['dump']['flags'][:2] for row in rows],
                         [[False, False], [True, False], [True, False], [False, False], [True, False]])


if __name__ == '__main__':
    unittest.main()
