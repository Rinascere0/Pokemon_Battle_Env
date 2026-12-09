"""Tests of ``tools/wire.py``: what the servers put on the wire.

Run from the repository root::

    python -m unittest tests.test_wire -v

What a record holds, how it is read and how two are compared needs nothing but the engine.  The samples played
through the game server and through ``/ws/pve`` need what ``tests/test_web_server.py`` needs (PyQt5, redis,
werkzeug) and are skipped without it.  They play short samples made here -- one game of the scenario
``voluntary_switch`` in which a seat gives up after a few rounds -- so that each takes seconds; the samples of
``tests/equivalence_ui_samples.json`` themselves are recorded by hand (``docs/plans/EQUIVALENCE_TOOL.md``).
"""
import contextlib
import copy
import gzip
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.equivalence as E                                  # noqa: E402
import tools.wire as W                                         # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MOVE, END, ASKS = 1, 3, (1, 2, 4)                               # action_required: asked for a move; the battle is over
NEEDS_SERVERS = 'PyQt5, redis and werkzeug are needed for the servers (as for tests/test_web_server.py)'
ASSETS = os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')


def has(*modules):
    try:
        for module in modules:
            __import__(module)
    except ImportError:
        return False
    return True


def quiet(fn, *args, **kwargs):
    """The engine prints a lot; keep it out of the test output."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return fn(*args, **kwargs)


def spec():
    """``(samples, jobs)`` of ``tests/equivalence_ui_samples.json``."""
    return E._ui_spec(os.path.join(HERE, 'equivalence_ui_samples.json'), os.path.join(HERE, 'equivalence_scenarios.json'))


def short(give_up, again=None):
    """``(sample, plans)``: one game of the scenario ``voluntary_switch``, in which side ``give_up[0]`` gives up
    at its first move of round ``give_up[1]``; with ``again`` the client of that seat loses its line at its
    third ask.  ``plans`` is what ``tools/wire.py`` makes of a sample (``_plans``)."""
    samples, jobs = spec()
    job = jobs[[sample for sample in samples if sample['name'] == 'opening_moves_switch'][0]['games'][0]['job']]
    sample = {'name': 'short', 'shows': [], 'games': [{'job': 0, 'scenario': 'voluntary_switch', 'give_up': give_up}],
              'again': again}
    return sample, quiet(W._plans, sample, [job])


def messages(stream):
    """The message events of a stream, every state in full."""
    return [event[1] for event in E.full_stream(stream) if event[0] == 'msg']


def run_tool(*argv):
    """``(exit code, what it printed)`` of the tool's command line, run in this process."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = W.main(list(argv))
    return code, out.getvalue()


class StreamTests(unittest.TestCase):

    def test_a_stream_keeps_what_a_seat_is_sent_as_the_ui_record_does(self):
        stream = W.Stream()
        state = {'round': 0, 'my_team': {'name': 'BJK'}, 'masks': ([1, 0],)}
        stream.msg({'state': dict(state), 'log': 'The game between Satoshi and BJK started!', 'action_required': None})
        stream.msg({'state': dict(state, round=1), 'log': '', 'action_required': MOVE})
        stream.msg({'state': dict(state, round=1), 'log': '', 'action_required': MOVE})
        stream.msg({'state': dict(state, round=2), 'log': 'a beat', 'action_required': None, 'beat': {'id': 3}})
        # the first state in full (a tuple as ``freeze`` keeps it), then what changed, then "the same"
        self.assertEqual([event[1]['state'] for event in stream.events],
                         [E.freeze(state)[0], {'$delta': [[['round'], 1]]}, E.SAME, {'$delta': [[['round'], 2]]}])
        self.assertEqual(E.freeze(state)[0]['masks'], {'$tuple': [[1, 0]]})
        full = messages(stream.events)
        self.assertEqual([(msg['action_required'], msg['state']['round']) for msg in full],
                         [(None, 0), (MOVE, 1), (MOVE, 1), (None, 2)])
        self.assertEqual([sorted(msg) for msg in full], [['action_required', 'log', 'state']] * 3 + [['action_required',
                                                                                                     'beat', 'log', 'state']])
        self.assertEqual(full[0]['state']['masks'], {'$tuple': [[1, 0]]})    # a tuple on a socket stays one (``freeze``)
        self.assertEqual(json.loads(json.dumps(stream.events)), stream.events)      # what a record holds is JSON

    def test_what_else_a_client_does(self):
        stream = W.Stream()
        stream.note('login', {'user': 'BJK', 'team': 'PRESET|8'})
        stream.note('sent', {'type': 3, 'item': 5})
        for what in ('forfeit', 'rematch', 'offline'):
            stream.note(what)
        self.assertEqual(stream.events, [['login', {'user': 'BJK', 'team': 'PRESET|8'}],
                                         ['sent', {'type': 3, 'item': 5}], ['forfeit'], ['rematch'], ['offline']])
        self.assertEqual([event for event in stream.events if event[0] not in E.UI_EVENTS + W.WIRE_ONLY], [])


class RecordTests(unittest.TestCase):
    """A record of this tool: written, read, compared."""

    ONE, TWO = {'name': 'one', 'again': None}, {'name': 'two', 'again': None}

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='pbe-wire-')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def path(self, name):
        return os.path.join(self.folder, name)

    @staticmethod
    def stream(text, comes_back=False):
        """A seat's stream of the shape the tool writes: a line of the log, the end; with ``comes_back`` an ask,
        the line lost, and the ask given again before the end."""
        stream = W.Stream()
        stream.msg({'state': {'round': 0}, 'log': text, 'action_required': None})
        if comes_back:
            stream.msg({'state': {'round': 0}, 'log': '', 'action_required': MOVE})
            stream.note('offline')
            stream.msg({'state': {'round': 0}, 'log': '', 'action_required': MOVE})
        stream.msg({'state': {'round': 1}, 'log': '', 'action_required': END})
        return stream.events

    def write(self, name, kind='online', samples=None, lines=None, **head):
        """A record of two samples made of the streams given: ``[(index, [stream of seat 0, stream of seat 1])]``."""
        samples = [self.ONE, self.TWO] if samples is None else samples
        lines = [(0, [self.stream('one')] * 2), (1, [self.stream('two')] * 2)] if lines is None else lines
        manifest = dict({'format': W.FORMAT, 'version': E.VERSION, 'kind': kind, 'animate': False, 'jobs': [],
                         'samples': samples, 'commit': '0' * 40}, **head)
        path = self.path(name)
        E.write_record(path, manifest, [(index, {'streams': streams}) for index, streams in lines])
        return path

    def write_ui(self, name, samples, lines):
        """A record of ``tools/equivalence.py ui`` of the same two samples (what its reader asks of a line)."""
        records = [(index, {'games': [{'points': [], 'final': {'outcome': 'decided'}}], 'streams': streams})
                   for index, streams in lines]
        path = self.path(name)
        E.write_record(path, {'format': E.UI_FORMAT, 'version': E.VERSION, 'driver': 'threaded', 'jobs': [],
                              'samples': samples}, records)
        return path

    def test_a_record_round_trips(self):
        path = self.write('a.jsonl.gz', kind='pve', animate=True)
        head, samples = W.read_wire(path)
        self.assertEqual((W.FORMAT, head['kind'], head['animate'], head['commit'][:7]),
                         ('pbe-equivalence-wire', 'pve', True, '0000000'))
        self.assertEqual([sample['name'] for sample in head['samples']], ['one', 'two'])
        self.assertEqual([(index, [len(record['streams'][0]), len(record['streams'][1])]) for index, record in samples],
                         [(0, [2, 2]), (1, [2, 2])])
        self.assertEqual(samples[0][1]['streams'][0], self.stream('one'))
        with gzip.open(path, 'rt', encoding='utf-8') as handle:
            rows = [json.loads(line) for line in handle]
        self.assertEqual([sorted(row) for row in rows], [sorted(head), ['game', 'record'], ['game', 'record']])
        self.assertEqual(rows[0]['samples'], [self.ONE, self.TWO])
        self.assertEqual(W.read_wire(self.write('plain.jsonl')), (dict(head, kind='online', animate=False), samples))

    def test_what_is_refused(self):
        good = self.write('good.jsonl.gz')
        with gzip.open(good, 'rt', encoding='utf-8') as handle:
            lines = handle.read().splitlines()
        head, line = json.loads(lines[0]), json.loads(lines[1])

        def refused(name, text, piece):
            path = self.path(name)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(text)
            with self.assertRaises(E.RecordError) as caught:
                W.read_wire(path)
            self.assertIn(piece, str(caught.exception), name)
            code, said = run_tool('verify', path)               # and the command says so
            self.assertEqual((code, 'STOP:' in said), (2, True), said)

        refused('empty.jsonl', '', 'is empty')                      # plain JSON lines are read too (not only .gz)
        refused('other.jsonl', json.dumps(dict(head, format=E.FORMAT)) + '\n' + lines[1] + '\n', 'not a record of this tool')
        refused('ui.jsonl', json.dumps(dict(head, format=E.UI_FORMAT)) + '\n' + lines[1] + '\n', 'not a record of this tool')
        refused('version.jsonl', json.dumps(dict(head, version=99)) + '\n' + lines[1] + '\n', 'version 99')
        refused('kind.jsonl', json.dumps({k: v for k, v in head.items() if k != 'kind'}) + '\n' + lines[1] + '\n',
                'does not say whether')
        refused('samples.jsonl', json.dumps(dict(head, samples={})) + '\n' + lines[1] + '\n', 'no samples')
        refused('cut.jsonl', '\n'.join(lines)[:-12], 'cut short')
        no_streams = dict(line['record'])
        del no_streams['streams']
        refused('streams.jsonl', lines[0] + '\n' + json.dumps({'game': 0, 'record': no_streams}) + '\n', 'not a sample')
        one = dict(line['record'], streams=line['record']['streams'][:1])
        refused('one.jsonl', lines[0] + '\n' + json.dumps({'game': 0, 'record': one}) + '\n', 'not a sample')
        odd = copy.deepcopy(line['record'])
        odd['streams'][0].append(['ateam'])
        refused('odd.jsonl', lines[0] + '\n' + json.dumps({'game': 0, 'record': odd}) + '\n', 'not a sample')
        refused('nogame.jsonl', lines[0] + '\n', 'no sample')
        refused('beyond.jsonl', lines[0] + '\n' + json.dumps({'game': 5, 'record': line['record']}) + '\n', 'not a sample')
        refused('not-gzip.gz', lines[0] + '\n', 'cannot read')     # a name that says gzipped and is not
        self.assertEqual(run_tool('compare', self.path('missing.jsonl.gz'), good)[0], 2)
        self.assertEqual(run_tool('compare', good, self.path('missing.jsonl.gz'))[0], 2)
        self.assertEqual(run_tool('compare', good, self.path('nowhere'))[0], 2)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(W.main([]), 2)                               # no command: the help
        self.assertTrue(os.path.exists(good))

    def test_two_records_side_by_side(self):
        same = self.write('same-a.jsonl.gz')
        code, said = run_tool('compare', same, self.write('same-b.jsonl.gz'))
        self.assertEqual((code, said.splitlines()), (0, ['same-a.jsonl.gz against same-b.jsonl.gz: 2 samples, 2 same, 0 differ']))
        changed = copy.deepcopy(self.stream('one'))
        changed[0][1]['log'] += '?'
        other = self.write('changed.jsonl.gz', lines=[(0, [changed, self.stream('one')]), (1, [self.stream('two')] * 2)])
        code, said = run_tool('compare', same, other)
        self.assertEqual((code, said.splitlines()), (1, [
            'same-a.jsonl.gz against changed.jsonl.gz: 2 samples, 1 same, 1 differ',
            '  one [messages] [0][0][1].log: "one" against "one?"']))          # the place of the difference
        self.assertIn('[0][0][1].log: "one?" against "one"', run_tool('compare', other, same)[1])
        shorter = self.write('shorter.jsonl.gz', lines=[(0, [self.stream('one')[:-1]] * 2), (1, [self.stream('two')] * 2)])
        code, said = run_tool('compare', same, shorter)
        self.assertEqual((code, said.splitlines()[0]), (1, 'same-a.jsonl.gz against shorter.jsonl.gz: 2 samples, 1 same, 1 differ'))
        self.assertRegex(said, r'  one \[messages\] \[0\]\[1\]: \["msg",.*\] against <missing>')   # its end is not there
        # only the samples of the other record count; one that is not there is said so
        second = self.write('second.jsonl.gz', lines=[(1, [self.stream('two')] * 2)])
        code, said = run_tool('compare', same, second)
        self.assertEqual((code, 'one: not in the other record' in said, '2 samples, 1 same, 1 differ' in said),
                         (1, True, True), said)
        # the same number, another name: not the same sample
        renamed = self.write('renamed.jsonl.gz', samples=[{'name': 'uno', 'again': None}, self.TWO])
        self.assertEqual(run_tool('compare', same, renamed)[0], 1)
        code, said = run_tool('compare', same, self.write('pve.jsonl.gz', kind='pve'))     # not next to each other
        self.assertEqual((code, 'was made through the game server and' in said,
                          'through /ws/pve: they are not next to each other' in said), (2, True, True), said)

    def test_against_the_record_of_ui(self):
        """Held against the ``ui`` record: a stream that record ends with the message a client is given again is
        compared as far as it holds it, and that message is told instead."""
        asked = self.stream('one', comes_back=True)                # [line, ask, offline, the ask again, the end]
        plain = self.stream('one')
        again = [{'name': 'one', 'again': {'seat': 0, 'after': 'asked'}}, self.TWO]
        wire = self.write('wire.jsonl.gz', samples=again, lines=[(0, [asked, plain]), (1, [plain] * 2)])
        ui = self.write_ui('ui.jsonl.gz', again, [(0, [asked[:4], plain]), (1, [plain] * 2)])
        code, said = run_tool('compare', wire, ui)
        self.assertEqual((code, said.splitlines()), (0, [
            'wire.jsonl.gz against ui.jsonl.gz: 2 samples, 2 same, 0 differ',
            '  one seat 0: the ui record ends with what the client is given again; the server gave the same message again, '
            'and then 1 more']), said)
        # what only a client at a server does is not held against the ui record
        with_login = copy.deepcopy(asked)
        with_login.insert(0, ['login', {'user': 'Satoshi', 'team': 'PRESET|148'}])
        wire = self.write('logins.jsonl.gz', samples=again, lines=[(0, [with_login, plain]), (1, [plain] * 2)])
        self.assertEqual(run_tool('compare', wire, ui)[0], 0)
        # the ui record's model of a client that had answered: the wire holds another message at that place, told
        answered = [asked[0], asked[1], ['sent', {'type': 0, 'item': 0}], asked[2],
                    ['msg', {'log': 'the turn went on', 'action_required': None, 'state': {'round': 1}}], asked[4]]
        again[0]['again'] = {'seat': 0, 'after': 'answered'}
        model = [asked[0], asked[1], ['sent', {'type': 0, 'item': 0}], asked[2], asked[3]]
        wire = self.write('answered.jsonl.gz', samples=again, lines=[(0, [answered, plain]), (1, [plain] * 2)])
        ui = self.write_ui('ui-answered.jsonl.gz', again, [(0, [model, plain]), (1, [plain] * 2)])
        code, said = run_tool('compare', wire, ui)
        self.assertEqual((code, said.splitlines()[1]), (0, '  one seat 0: the ui record ends with what the client is given '
            'again; the server gave another one, a message (action_required null): it had answered and the game played '
            'on, and this is the ask the game waits in now, and then 1 more'), said)
        other_answer = copy.deepcopy(answered)
        other_answer[2] = ['sent', {'type': 3, 'item': 0}]
        wire = self.write('answered-otherwise.jsonl.gz', samples=again, lines=[(0, [other_answer, plain]), (1, [plain] * 2)])
        code, said = run_tool('compare', wire, ui)
        self.assertEqual(code, 1)
        self.assertIn('  one seat 0 [messages] [2][1].type: the wire has 3, the ui record 0', said)     # the leaf
        self.assertIn('2 samples, 1 same, 1 differ', said)
        # a record of pve: only the page's stream is next to the ui record's; the computer's seat is told no asks
        pve = self.write('pve-wire.jsonl.gz', kind='pve', samples=again, lines=[(0, [plain] * 2), (1, [plain] * 2)])
        code, said = run_tool('compare', pve, ui)
        self.assertEqual((code, 'pve-wire.jsonl.gz against ui-answered.jsonl.gz: 2 samples, 2 same, 0 differ' in said),
                         (0, True), said)
        self.assertIn("  one seat 0 (the computer's) is not compared: the game sends it the lines of the log and none of "
                      "the 2 asks the ui record's seat is sent", said)
        self.assertIn("  two seat 0 (the computer's) is not compared: the game sends it the lines of the log and none of "
                      "the 0 asks the ui record's seat is sent", said)


class ScriptTests(unittest.TestCase):
    """What the clients play: from the record of the game ``BattleEnv`` plays."""

    def test_the_plans_of_a_sample(self):
        sample, plans = short([1, 3])
        self.assertEqual(len(plans), 1)
        job, script, wait = plans[0]
        self.assertEqual((job['presets'], job['seed']), ([148, 8], 1))
        for pid in (0, 1):
            self.assertEqual([kind for kind, _ in script[pid]][:4], ['lead', 'turn', 'turn', 'turn'], pid)
            self.assertTrue(all(kind in ('lead', 'turn', 'switch', 'in_turn') for kind, _ in script[pid]), pid)
            self.assertEqual(len(wait[pid]), len(script[pid]))
        gives = [i for i, (_, aid) in enumerate(script[1]) if aid == E.SURRENDER]
        self.assertEqual((len(gives), gives[0], script[1][gives[0]]), (1, 3, ('turn', E.SURRENDER)))   # round 3
        self.assertTrue(all(isinstance(aid, int) for pid in (0, 1) for i, (_, aid) in enumerate(script[pid])
                            if not (pid == 1 and i == gives[0])))
        for give_up in ([1, 99], [2, 3]):
            with self.assertRaises(E.RecordError) as caught:
                short(give_up)
            self.assertIn('cannot give up there', str(caught.exception))
        with self.assertRaises(E.RecordError) as caught:
            E._give_up([[], []], {'points': [{'pid': 1, 'kind': 'turn', 'round': 4}]}, [1, 5])
        self.assertIn('side 1 is not asked for a move in round 5', str(caught.exception))

    def test_the_team_as_a_client_and_as_the_page_hand_it_over(self):
        job = {'presets': [148, None], 'tiers': ['ou', None], 'teams': ['a sheet', 'another one']}
        self.assertEqual(W._wire(job, 0), 'PRESET|148')
        self.assertEqual(W._wire(job, 1), 'TEXT|' + W.base64.b64encode(b'another one').decode('ascii'))
        self.assertEqual(W._wire(dict(job, tiers=['ou', 'uu']), 1), 'TEXT|uu|' + W._wire(job, 1)[5:])
        self.assertEqual(W._team(job, 0), {'mode': 'preset', 'preset_id': 148})
        self.assertEqual(W._team(job, 1), {'mode': 'text', 'showdown_text': 'another one'})
        self.assertEqual(W._team(dict(job, tiers=['ou', 'ubers']), 1),
                         {'mode': 'text', 'showdown_text': 'another one', 'tier': 'ubers'})
        self.assertEqual([W._sent(aid) for aid in (0, 3, 4, 11, 12, 17)],
                         [{'type': 0, 'item': 0}, {'type': 0, 'item': 3}, {'type': 1, 'item': 0}, {'type': 2, 'item': 3},
                          {'type': 3, 'item': 0}, {'type': 3, 'item': 5}])

    def test_a_client_waits_for_the_other_seat(self):
        wait = [[0, 1, 2], [1, 2, 3]]            # how many of the other seat's asks the record has before each of its own
        arrived = [0, 0]
        self.assertTrue(W._open(wait[0], arrived, 0, 0))        # seat 0's first answer comes first
        self.assertFalse(W._open(wait[1], arrived, 1, 0))       # seat 1 waits for it
        arrived[0] = 1
        self.assertTrue(W._open(wait[1], arrived, 1, 0))
        self.assertFalse(W._open(wait[1], arrived, 1, 1))
        arrived[0], arrived[1] = 2, 1
        self.assertTrue(W._open(wait[1], arrived, 1, 1))
        self.assertTrue(W._open(wait[0], arrived, 0, 1))
        self.assertFalse(W._open(wait[0], arrived, 0, 2))
        arrived[1] = 2
        self.assertTrue(W._open(wait[0], arrived, 0, 2))
        self.assertFalse(W._open(wait[1], arrived, 1, 2))

    def test_what_a_session_takes_is_counted(self):
        """``_count_sessioned``: what the seats hand in, by seat, as the session takes it -- what a client's waiting
        for the other seat is measured with.  A second answer, one for another request and nothing handed in are
        not counted."""
        from session.agents import Computer
        from session.human import Mailbox
        answers = [{'type': 0, 'item': 0}]                 # what the computer's seat answers with; nothing once empty
        asked = SimpleNamespace(id=3, seats=(0, 1))
        arrived = [0, 0]
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(Computer, 'answer', lambda seat, request: answers[0] if answers else None))
            for counter in W._count_sessioned(arrived):
                stack.enter_context(counter)
            mailbox = Mailbox()
            mailbox.asking(asked)
            self.assertFalse(mailbox.answer(1, 2, {'type': 0, 'item': 0}))      # for another request
            self.assertTrue(mailbox.answer(1, 3, {'type': 0, 'item': 1}))
            self.assertFalse(mailbox.answer(1, 3, {'type': 0, 'item': 2}))      # a second answer
            self.assertEqual(arrived, [0, 1])
            Computer.answer(SimpleNamespace(player=SimpleNamespace(pid=0)), asked)
            self.assertEqual(arrived, [1, 1])
            answers.pop()
            Computer.answer(SimpleNamespace(player=SimpleNamespace(pid=0)), asked)   # its own check ended the game
            self.assertEqual(arrived, [1, 1])
        self.assertTrue(Mailbox.answer(mailbox, 0, 3, {'type': 0, 'item': 2}))   # off again: the mailbox's own
        self.assertEqual(arrived, [1, 1])

    def test_a_tuple_is_a_list_as_a_page_gets_it(self):
        frozen = E.freeze({'a': (1, 2), 'b': [(3,)], 'c': (1,), 'd': 4})[0]
        self.assertEqual(frozen, {'a': {'$tuple': [1, 2]}, 'b': [{'$tuple': [3]}], 'c': {'$tuple': [1]}, 'd': 4})
        self.assertEqual(W._as_json(frozen), {'a': [1, 2], 'b': [[3]], 'c': [1], 'd': 4})
        self.assertEqual(W._as_json([{'$tuple': [{'$tuple': [1]}]}, None, 'x']), [[[1]], None, 'x'])

    def test_the_report_of_a_value(self):
        self.assertEqual(W._brief('a "line" of the log'), '"a \\"line\\" of the log"')
        self.assertEqual(W._brief({'type': 0, 'item': 1}), '{"item":1,"type":0}')
        self.assertEqual(W._brief(None), 'null')
        self.assertEqual(W._brief('x' * 200), '"' + 'x' * 156 + '...')


@unittest.skipUnless(has('PyQt5', 'redis', 'werkzeug'), NEEDS_SERVERS)
class ServersTests(unittest.TestCase):
    """Short samples through the real game server and through ``/ws/pve``, with the stand-ins of
    ``tools/standins.py`` behind them."""

    LIMIT, STALL = 90.0, 20.0

    @classmethod
    def setUpClass(cls):
        cls.here = os.getcwd()
        cls.tmp = tempfile.mkdtemp(prefix='pbe-wire-play-')

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls.here)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        os.chdir(ServersTests.tmp)          # whatever the servers write goes there

    def tearDown(self):
        os.chdir(ServersTests.here)

    def online(self, give_up, again=None):
        sample, plans = short(give_up, again)
        return quiet(W._online, sample, plans, self.LIMIT, self.STALL)

    def pve(self, give_up, animate=False):
        sample, plans = short(give_up)
        return quiet(W._pve, sample, plans, animate, self.LIMIT, self.STALL)

    def test_through_the_game_server_twice_the_same(self):
        first = self.online([1, 1])
        second = self.online([1, 1])
        self.assertIsNone(W._difference(first, second))
        seat0, seat1 = first
        for pid, stream in enumerate(first):
            self.assertEqual([event[0] for event in stream][:6], ['login', 'msg', 'msg', 'msg', 'msg', 'sent'], pid)
            self.assertEqual(stream[0][1], {'user': W.NAMES[pid], 'team': 'PRESET|' + ('148', '8')[pid]})
            self.assertEqual(messages(stream)[0]['log'], 'The game between Satoshi and BJK started!')
            self.assertEqual(messages(stream)[-1]['action_required'], END)
            self.assertEqual(messages(stream)[-1]['state']['loser'], 'BJK')
        i = seat1.index(['forfeit'])
        self.assertEqual(seat1[i - 1][1]['action_required'], MOVE)          # asked for a move, and it gives up
        after = messages(seat1)[sum(1 for event in seat1[:i] if event[0] == 'msg'):]     # what came after it
        self.assertEqual([msg['log'] for msg in after], ['BJK surrendered!', ''])
        self.assertEqual([msg['action_required'] for msg in after], [None, END])
        self.assertEqual([event[1] for event in seat0 if event[0] == 'sent'],
                         [{'type': 3, 'item': 0}, {'type': 1, 'item': 1}])   # its lead, then its Mega move of round 1
        self.assertNotIn(['forfeit'], seat0)

    def test_a_client_that_comes_back_before_it_answered(self):
        seat0, seat1 = self.online([1, 4], {'seat': 1, 'after': 'asked'})
        i = seat1.index(['offline'])
        self.assertEqual((seat1[i - 1][0], seat1[i - 1][1]['action_required']), ('msg', MOVE))   # its third ask
        self.assertEqual(sum(1 for event in seat1[:i] if event[0] == 'sent'), 2)                  # the two before: answered
        self.assertEqual([event[0] for event in seat1[i:i + 3]], ['offline', 'login', 'msg'])
        self.assertEqual(seat1[i + 1][1], seat1[0][1])                       # it logs in again as it did
        self.assertEqual(seat1[i + 2][1]['state'], E.SAME)                   # and is given the ask again
        self.assertEqual((seat1[i + 2][1]['action_required'], seat1[i + 3][0]), (MOVE, 'sent'))   # answered once
        self.assertEqual([event for event in seat1 if event[0] == 'login'],
                         [['login', {'user': 'BJK', 'team': 'PRESET|8'}]] * 2)
        self.assertNotIn(['offline'], seat0)                                 # the other line stayed
        self.assertEqual(messages(seat1)[-1]['action_required'], END)
        self.assertIn(['forfeit'], seat1)

    def test_a_client_that_had_answered_and_the_other_seat_had_not(self):
        """The seat that loses its line had answered; the other seat's answer of that pause comes after it in the
        record, so the game waits for that seat: the client that comes back is given the ask it answered again,
        and answers nothing twice."""
        seat0, seat1 = self.online([1, 3], {'seat': 0, 'after': 'answered'})
        i = seat0.index(['offline'])
        self.assertEqual([event[0] for event in seat0[i - 2:i + 3]], ['msg', 'sent', 'offline', 'login', 'msg'])
        self.assertEqual(seat0[i - 2][1]['action_required'], MOVE)           # its third ask, round 2
        full = messages(seat0)
        n = sum(1 for event in seat0[:i] if event[0] == 'msg')
        self.assertEqual((full[n - 1]['action_required'], full[n]), (MOVE, full[n - 1]))   # the same ask, again
        self.assertEqual([msg['action_required'] for msg in full[n + 1:] if msg['action_required'] in ASKS], [MOVE])
        sent = [event[1] for event in seat0 if event[0] == 'sent']
        self.assertEqual((len(sent), sent[0]), (4, {'type': 3, 'item': 0}))  # the lead, rounds 1 to 3: once each
        self.assertEqual((full[-1]['action_required'], full[-1]['state']['loser']), (END, 'BJK'))
        self.assertNotIn(['offline'], seat1)

    def test_the_record_and_its_verification_through_the_game_server(self):
        out = os.path.join(ServersTests.tmp, 'online.jsonl.gz')
        code, said = run_tool('online', out, '--only', 'surrender', '--stall', '20')
        self.assertEqual(code, 0, said)
        self.assertIn('Recorded 1 samples through the game server to', said)
        head, samples = W.read_wire(out)
        self.assertEqual((head['kind'], head['animate'], len(samples)), ('online', False, 1))
        self.assertEqual((head['samples'][samples[0][0]]['name'], len(head['samples'])), ('surrender', 9))
        self.assertTrue(all(key in head for key in ('commit', 'jobs', 'tool_wire', 'python')))
        self.assertEqual(run_tool('online', out, '--only', 'surrender')[0], 2)       # never overwritten
        code, said = run_tool('online', os.path.join(ServersTests.tmp, 'none.jsonl.gz'), '--only', 'nobody')
        self.assertEqual((code, 'no sample is called nobody' in said), (2, True), said)
        self.assertFalse(os.path.exists(os.path.join(ServersTests.tmp, 'none.jsonl.gz')))
        code, said = run_tool('verify', out, '--stall', '20')
        self.assertEqual(code, 0, said)
        lines = said.splitlines()
        self.assertRegex(lines[0], r'^online\.jsonl\.gz: 1 samples, 1 same, 0 differ  \(the game server, '
                                                r'[0-9a-f]{7}, \d+s\)$')     # the tool's own line comes first
        streams = samples[0][1]['streams']
        told = '  surrender'.ljust(22) + ' 1 game(s), %d and %d messages, %d and %d events, ' % (
            sum(1 for event in streams[0] if event[0] == 'msg'), sum(1 for event in streams[1] if event[0] == 'msg'),
            len(streams[0]), len(streams[1]))
        self.assertTrue(any(line.startswith(told) for line in lines), said)   # said of the sample: what was recorded
        # nothing the engine, the server or their threads print is among the tool's lines
        self.assertFalse([line for line in lines if any(word in line for word in ('new move from', 'wait reconnect',
                                                                                  'Traceback'))], said)
        # a record with one message changed: told by its place, and the run fails
        with gzip.open(out, 'rt', encoding='utf-8') as handle:
            lines = handle.read().splitlines()
        changed = json.loads(lines[1])
        said_event = next(event for event in changed['record']['streams'][0] if event[0] == 'msg' and event[1]['log'])
        said_event[1]['log'] += '?'
        bad = os.path.join(ServersTests.tmp, 'online-changed.jsonl.gz')
        with gzip.open(bad, 'wt', encoding='utf-8') as handle:
            handle.write(lines[0] + '\n' + json.dumps(changed) + '\n')
        code, said = run_tool('verify', bad, '--stall', '20')
        self.assertEqual(code, 1)
        self.assertIn('online-changed.jsonl.gz: 1 samples, 0 same, 1 differ', said)
        self.assertIn('surrender [messages] [0][%d][1].log: ' % changed['record']['streams'][0].index(said_event), said)

    def test_the_page_against_the_computer_twice_the_same(self):
        first = self.pve([1, 1])
        second = self.pve([1, 1])
        self.assertIsNone(W._difference(first, second))
        computer, page = first
        self.assertEqual(page[0], ['start', {'team': {'mode': 'preset', 'preset_id': 8}, 'ai_level': 'random',
                                                'rematch': False}])
        self.assertEqual(messages(page)[0]['log'], 'The game between Satoshi and BJK started!')
        i = page.index(['forfeit'])
        self.assertEqual((page[i - 1][1]['action_required'], page[i + 1][1]['log']), (MOVE, 'BJK surrendered!'))
        self.assertEqual([event[1] for event in page if event[0] == 'sent'], [{'type': 3, 'item': 5}])   # its lead
        self.assertEqual(messages(page)[-1]['action_required'], END)
        # the game tells the computer's seat the lines of the log and none of the asks: the page's are the ui record's
        self.assertTrue(all(msg['action_required'] is None for msg in messages(computer)))
        self.assertEqual([msg['log'] for msg in messages(computer)],
                         [msg['log'] for msg in messages(page) if msg['action_required'] is None])
        self.assertEqual([event[1] for event in computer if event[0] == 'sent'][0], {'type': 3, 'item': 0})
        self.assertNotIn(['forfeit'], computer)
        samples, jobs = spec()
        with self.assertRaises(E.RecordError) as caught:                 # a page that comes back is no battle of /ws/pve
            W.record('pve', samples, jobs, False, ['reconnect_asked'], 30, 10)
        self.assertIn('/ws/pve has no such thing', str(caught.exception))

    @unittest.skipUnless(os.path.exists(ASSETS), 'the assets hold no animations (resource/assets is not checked out)')
    def test_the_page_that_animates_the_battle_is_sent_beats(self):
        computer, page = self.pve([1, 2], animate=True)
        self.assertEqual(page[0], ['watch', {'on': True}])
        self.assertEqual(page[1][0], 'start')
        beats = [msg for msg in messages(page) if 'beat' in msg]
        self.assertTrue(beats, 'the page was sent no beat')
        self.assertTrue(all(isinstance(msg['beat'], dict) and msg['beat'] for msg in beats))
        self.assertTrue(all(msg['action_required'] is None for msg in beats))     # a seat is asked outside the beats
        self.assertEqual([msg['log'] for msg in messages(computer) if 'beat' in msg], [msg['log'] for msg in beats])
        self.assertEqual(messages(page)[-1]['action_required'], END)
        self.assertIsNone(W._difference([computer, page], self.pve([1, 2], animate=True)))

    def test_what_the_servers_send_is_what_the_game_sends_without_a_server(self):
        """Held against what the threaded game sent without a server before batch 4e of the refactor deleted it (its
        record, ``tests/equivalence_threaded_game.json.gz``; what the ``ui`` record was made of): with the teams of the
        record, its seed and its order of answers, a seat is sent the same through the game server and the page through
        ``/ws/pve``.  Two rounds are played before side 1 gives up, so the damage rolls come out of the generator the
        tool seeds."""
        sample, plans = short([1, 3])
        played = E.threaded_record()['wire_short']
        wire = quiet(W._online, sample, plans, self.LIMIT, self.STALL)
        self.assertEqual([event[0] for event in wire[1] if event[0] != 'msg'],
                         ['login', 'sent', 'sent', 'sent', 'forfeit'])      # its lead, then a move of rounds 1 and 2
        self.assertEqual(W._against_ui({'streams': wire}, {'streams': played['streams']}, None), ([], []))
        page = quiet(W._pve, sample, plans, False, self.LIMIT, self.STALL)
        self.assertEqual([event[0] for event in page[1] if event[0] != 'msg'],
                         ['start', 'sent', 'sent', 'sent', 'forfeit'])
        bad, notes = W._against_ui({'streams': page}, {'streams': played['streams']}, None, seats=(1,))
        self.assertEqual(bad, [])                   # the page's stream; the computer's seat is told no asks
        self.assertEqual(notes, ["seat 0 (the computer's) is not compared: the game sends it the lines of the log "
                                 "and none of the 4 asks the ui record's seat is sent"])


if __name__ == '__main__':
    unittest.main()
