# -*- coding: utf-8 -*-
"""Tests of the presenter of the battle window (``ui/presenter.py``; batch 4f-2 of the refactor of stage 4).

The fixtures (``tests/presenter_<sample>.json.gz``, made by ``tools/ui_fixture.py`` on the tree before the window
had a presenter) hold, message by message over samples of the corpus of stage 4, what the window showed.  The
presenter is fed the same messages and its view models are compared with them field by field, without a window
(``TheFixtures``); a window is then set the same messages and read the same way, and must show exactly what the
fixtures say, HP bars included (``TheWindow``).  The rest is by hand: what a message alone cannot settle is kept
between messages, the two ways of a replay, and the one difference the batch declares.

Run from the repository root::

    python -m unittest tests.test_ui_presenter -v

``TheFixtures`` and ``ByHand`` need no PyQt5; ``TheWindow`` does (offscreen, set up there).
"""
import ast
import contextlib
import copy
import gzip
import inspect
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                 # noqa: E402
from lib.const import Signal, Color          # noqa: E402
from ui import format as ui_format           # noqa: E402
from ui import presenter                     # noqa: E402
from ui.presenter import Presenter           # noqa: E402
import tools.ui_fixture as F                 # noqa: E402

MOVES = ('Earthquake', 'Stone Edge', 'U-turn', 'Stealth Rock')


def _pkm(name, belong, **fields):
    """One Pokémon as ``Game.get_state`` describes it (the shape of the ones of tests/test_ui_status.py)."""
    pkm = {
        'name': name, 'id': 0, 'lv': 100, 'type': ['Normal'], 'gender': None, 'nature': None,
        'item': None, 'ability': None, 'weight': 10.0, 'hp': 100, 'maxhp': 100, 'hp_perc': 1.0,
        'atk': 100.0, 'def': 100.0, 'spa': 100.0, 'spd': 100.0, 'spe': 100.0,
        'status': None, 'status_turn': 0,
        'stat_lv': {'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0, 'evasion': 0, 'accuracy': 0, 'ct': 0},
        'alive': True, 'belong': belong, 'is_pivot': False,
        'moves': [{'move_id': i, 'name': n, 'pp': 16, 'maxpp': 16} for i, n in enumerate(MOVES)],
        'vstatus': {'substitute': 0},
    }
    pkm.update(fields)
    return pkm


def _state(loser=None, my_pid=1):
    """A mid-battle state: the local player is seat ``my_pid``, both sides on the field."""
    return {
        'round': 3,
        'my_team': {
            'pkms': [_pkm('Pikachu', my_pid) for _ in range(6)],
            'pivot': 0,
            'masks': {'switch': True, 'move': [True] * 4, 'mega': False, 'z': [False] * 4},
        },
        'foe_team': {'pkms': [_pkm('Raichu', 1 - my_pid) for _ in range(6)], 'pivot': 0},
        'env': {
            'weather': {'name': None, 'remain': 0},
            'terrain': {'name': None, 'remain': 0},
            'pseudo_weather': {},
            'sidecond': [{}, {}],
            'slotcond': [{}, {}],
        },
        'loser': loser,
    }


def fixture(sample):
    """(the header row, the rows of the stream) of one fixture."""
    with gzip.open(os.path.join(ROOT, 'tests', 'presenter_%s.json.gz' % sample), 'rt', encoding='utf-8') as handle:
        rows = [json.loads(line) for line in handle]
    return rows[0], rows[1:]


# The difference PR #92 declares in what a window shows, and where the fixtures hold it: (rows, readings).  The
# window before the presenter counted its first value (``False``: asked for nothing in its life) as "asked", so the
# six team slots were lit from a battle's first message on, before the game asked for the lead; a click then went
# nowhere (nothing was asked).  A window that comes to a battle in its middle -- a page reloaded after it answered --
# had its moves, powers and slots lit the same way.  Now nothing is lit until the seat is asked.
DECLARED_ROWS, DECLARED_READINGS = 15, 90         # the first three messages of each of the five samples: measured


def not_lit_before_the_lead_asked(shown):
    """``(where, said, read)`` of the declared difference at a message where the old window had ``action_required``
    ``False``: each team slot the fixture has lit (``read`` True) is not lit now (``said`` False); nothing elsewhere."""
    if shown['action_required'] is not False:
        return []
    return [('switch[%d][0]' % k, False, True) for k in range(len(shown['switch'])) if shown['switch'][k][0] is True]


def as_declared(shown):
    """The fixture's reading with the declared difference applied (what the window shows now for that message)."""
    expected = copy.deepcopy(shown)
    if shown['action_required'] is False:
        for slot in expected['switch']:
            slot[0] = False
    return expected


class TheFixtures(unittest.TestCase):
    """Message by message over the samples, the view model says what the window showed before it had a presenter --
    but for the difference PR #92 declares, and only where that is."""

    def test_every_message_of_the_samples_gives_what_the_window_showed(self):
        messages, rows_declared, readings = 0, 0, 0
        for sample in F.SAMPLES:
            head, rows = fixture(sample)
            self.assertEqual((head['name'], head['mode'], head['seat']), (F.NAME, 'offline', F.SEAT), sample)
            presenter, memory = Presenter(), copy.deepcopy(head['kept'])
            for row in rows:
                where = (sample, row['i'])
                if 'msg' not in row:
                    memory = copy.deepcopy(row['kept'])        # a click, or another battle
                    if 'rematch' in row['event']:
                        presenter.reset()
                    continue
                shown = row['shown']
                view = presenter.feed(row['msg']['state'], shown['action_required'], me=head['name'])
                json.dumps(view)                               # it can be written as JSON
                said = F.shown(view, shown['action_required'], memory, head['power_words'])
                declared = not_lit_before_the_lead_asked(shown)
                self.assertEqual(F.differences(said, shown), declared, where)   # the declared readings, and no other
                rows_declared, readings = rows_declared + bool(declared), readings + len(declared)
                self.assertEqual(F.bars(view), row['bars'], where)
                self.assertEqual(F.hp_call_gaps(view, shown['hp_calls']), [], where)
                messages += 1
        self.assertGreater(messages, 900)                     # five samples, 184 to 368 messages each
        # the allowance is what was measured and no more: the first three messages of the five samples, six slots each
        self.assertEqual((rows_declared, readings), (DECLARED_ROWS, DECLARED_READINGS))


class ByHand(unittest.TestCase):
    """What a view model says, on states made here: no window, no PyQt5."""

    def test_the_view_model_of_one_message(self):
        state = _state()
        state['env']['weather'] = {'name': 'hail', 'remain': 5}
        me = state['my_team']['pkms'][0]
        me['item'], me['status'] = 'Charizardite X', 'brn'
        state['my_team']['masks'].update(mega=True, z=[False, True, False, False])
        state['my_team']['masks']['move'][3] = False
        view = Presenter().feed(state, Signal.Move, me='BJK')
        self.assertEqual(view['round'], 3)
        self.assertEqual(view['round_tip'], 'Hail: 5 turns left')
        self.assertEqual([t[0] for t in view['cond'][0]], ['Hail 5'])
        self.assertEqual(view['cond'][1:], [[], []])
        self.assertEqual(view['my'], {
            'field': (0, 'Pikachu'), 'alive': True, 'fainted': False, 'changed': True, 'hp': 1.0,
            'sprite': 'Pikachu', 'tip': ui_format.pkm_to_tip(me), 'caption': ('Pikachu', ' Lv.100'),
            'badges': ui_format._pivot_tokens(me), 'item': 'Charizardite X'})
        self.assertEqual(view['foe']['field'], (0, 'Raichu'))
        self.assertEqual(view['foe']['badges'], ui_format._pivot_tokens(state['foe_team']['pkms'][0], foe=True))
        self.assertIsNone(view['foe'].get('item'))
        self.assertEqual(view['moves'], [
            {'text': 'Earthquake\n16/16', 'tip': ui_format.move_to_tip(Moves['earthquake']),
             'colour': Color['ground'], 'enabled': True},
            {'text': 'Stone Edge\n16/16', 'tip': ui_format.move_to_tip(Moves['stoneedge']),
             'colour': Color['rock'], 'enabled': True},
            {'text': 'U-turn\n16/16', 'tip': ui_format.move_to_tip(Moves['uturn']), 'colour': Color['bug'], 'enabled': True},
            {'text': 'Stealth Rock\n16/16', 'tip': ui_format.move_to_tip(Moves['stealthrock']),
             'colour': Color['rock'], 'enabled': False},
        ])
        self.assertEqual(view['masks'], {'move': [True, True, True, False], 'z': [False, True, False, False]})
        self.assertEqual(view['powers'], {'mega': True, 'z': True, 'stone': 'charizardite_x'})
        self.assertEqual([s['enabled'] for s in view['switch']], [False, True, True, True, True, True])
        self.assertEqual(view['switch'][1], {'enabled': True, 'tip': ui_format.pkm_to_tip(state['my_team']['pkms'][1]),
                                              'colour': '83,121,28', 'picture': 'pikachu.png', 'name': 'Pikachu',
                                              'hp_line': '100/100', 'faint': False})
        self.assertEqual(view['team'][0], {'picture': 'pikachu.gif', 'faint': False, 'tip': ui_format.pkm_to_tip(me),
                                           'name': 'Pikachu', 'hp_line': '100/100'})
        self.assertEqual(view['foe_team'][0]['picture'], 'raichu.gif')
        self.assertEqual((view['ended'], view['flags'], view['buttons']), (
            False, {'started': True, 'over': False, 'loser': None, 'aborted': False},
            {'surrender': True, 'rematch': False, 'replay': False}))
        self.assertEqual(view['prompt'], {'kind': 'action', 'text': 'Choose a move or switch'})

    def test_a_fainted_pokemon_and_one_that_is_hurt_say_it_in_the_switch_slots_and_the_thumbnails(self):
        state = _state()
        team = state['my_team']['pkms']
        team[1].update(hp=150, maxhp=300)              # 'hp' is there: the share is worked out
        team[2].update(hp=60, maxhp=300)
        team[3]['alive'] = False
        view = Presenter().feed(state, Signal.Switch)
        self.assertEqual([(s['colour'], s['hp_line'], s['faint']) for s in view['switch']], [
            ('83,121,28', '100/100', False), ('164,161,31', '150/300', False), ('255,0,0', '60/300', False),
            ('83,121,28', '100/100', True), ('83,121,28', '100/100', False), ('83,121,28', '100/100', False)])
        self.assertEqual([p['faint'] for p in view['team']], [False, False, False, True, False, False])
        # asked for a switch: every one that is alive can be sent out, but not the one that is on the field
        self.assertEqual([s['enabled'] for s in view['switch']], [False, True, True, False, True, True])

    def test_nothing_asked_leaves_the_move_buttons_as_they_were(self):
        view = Presenter().feed(_state(), None)
        self.assertEqual([m['enabled'] for m in view['moves']], [None] * 4)
        self.assertEqual([m['text'] for m in view['moves']][0], 'Earthquake\n16/16')
        # the other side has fainted: the buttons are blank and cannot be clicked, and keep the tooltip they had
        state = _state()
        state['foe_team']['pkms'][0]['alive'] = False
        self.assertEqual(Presenter().feed(state, Signal.Move)['moves'],
                         [{'text': '', 'tip': None, 'colour': None, 'enabled': False}] * 4)
        # so they are while a switch is asked for
        self.assertEqual(Presenter().feed(_state(), Signal.Switch)['moves'],
                         [{'text': '', 'tip': None, 'colour': None, 'enabled': False}] * 4)

    def test_a_window_that_was_never_asked_has_nothing_to_click(self):
        """``False`` is what a window starts with and ``None`` what it has after an answer: both say that nothing is
        asked.  A window that comes to a battle in its middle (a client that was restarted, a page that was reloaded
        after it answered) was asked for nothing yet although its Pokemon are on the field: the masks would allow the
        moves, the powers and the switches -- by "not None" they were lit, as if the seat were asked (PR #92)."""
        state = _state()
        state['my_team']['pkms'][0]['item'] = 'Charizardite X'
        state['my_team']['masks'].update(mega=True, z=[True, False, False, False])      # a power could be used
        for never in (False, None):
            view = Presenter(online=True).feed(state, never)
            self.assertEqual([m['enabled'] for m in view['moves']], [None] * 4, never)      # the buttons stay as they were
            self.assertEqual([m['text'] for m in view['moves']][0], 'Earthquake\n16/16', never)
            self.assertEqual((view['powers']['mega'], view['powers']['z']), (False, False), never)
            self.assertEqual([s['enabled'] for s in view['switch']], [False] * 6, never)
            self.assertEqual((view['prompt'], view['ended']), (
                {'kind': 'waiting', 'text': 'Waiting for the opponent…'}, False), never)
        # asked, the masks say what can be clicked
        asked = Presenter().feed(state, Signal.Move)
        self.assertEqual(([m['enabled'] for m in asked['moves']], asked['powers']['mega'], asked['powers']['z']),
                         ([True] * 4, True, True))

    def test_what_is_on_the_field_is_remembered_from_one_message_to_the_next(self):
        p, state = Presenter(), _state()
        first = p.feed(state)
        self.assertEqual((first['my']['changed'], first['my']['fainted'], first['foe']['changed']), (True, False, True))
        state['my_team']['pkms'][0]['alive'] = False
        view = p.feed(state)
        self.assertEqual((view['my']['fainted'], view['my']['changed'], view['my']['alive'], view['foe']['fainted']),
                         (True, False, False, False))
        self.assertFalse(p.feed(state)['my']['fainted'])          # it fainted at the message before
        state['my_team']['pivot'] = 1
        view = p.feed(state)
        self.assertEqual((view['my']['field'], view['my']['changed'], view['my']['fainted']),
                         ((1, 'Pikachu'), True, False))
        p.reset_field()
        self.assertTrue(p.feed(state)['my']['changed'])
        state['my_team']['pivot'] = -1                           # the one to send out is still to be chosen
        view = p.feed(state)['my']
        self.assertEqual((view['field'], view['changed'], view['fainted']), (None, True, False))
        state['my_team']['pivot'] = 0                            # the one that fainted before is named again
        view = p.feed(state)['my']
        self.assertEqual((view['field'], view['alive'], view['changed'], view['fainted']),
                         ((0, 'Pikachu'), False, True, False))

    def test_the_flags_of_the_battle_are_kept_as_the_window_kept_them(self):
        p = Presenter()
        self.assertEqual(p.feed(_state())['flags'], {'started': True, 'over': False, 'loser': None, 'aborted': False})
        ended = p.feed(_state(loser='Raichu'), Signal.End)
        self.assertEqual((ended['ended'], ended['flags'], ended['buttons']), (
            True, {'started': True, 'over': True, 'loser': 'Raichu', 'aborted': False},
            {'surrender': False, 'rematch': True, 'replay': True}))
        p.reset()
        stopped = p.feed(_state(), Signal.End)                   # End without a loser: the battle was stopped
        self.assertEqual((stopped['ended'], stopped['flags']), (
            True, {'started': True, 'over': False, 'loser': None, 'aborted': True}))
        asked = p.feed(_state(), Signal.Move)                    # a question that follows it: not ended
        self.assertEqual((asked['ended'], asked['flags']['aborted'], asked['buttons']['surrender']), (False, False, True))
        # a message of a replay does not touch what the battle said, and says nothing of the buttons
        replayed = p.feed(_state(loser='BJK'), None, replaying=True)
        self.assertEqual((replayed['flags'], replayed['buttons'], replayed['ended'], replayed['prompt']['kind']),
                         (asked['flags'], None, True, 'replay'))
        only = p.feed(_state(loser='BJK'), Signal.End, replay_only=True)
        self.assertEqual((only['flags'], only['ended'], only['buttons']), (asked['flags'], True, {
            'surrender': False, 'rematch': False, 'replay': True}))

    def test_the_prompt_follows_the_replay_the_result_and_what_is_asked(self):
        p = Presenter()
        self.assertEqual(p.prompt(None), ('idle', ''))
        self.assertEqual(p.feed(_state(), None)['prompt'], {'kind': 'waiting', 'text': 'Resolving turn…'})
        self.assertEqual(p.feed(_state(), Signal.Move)['prompt']['text'], 'Choose a move or switch')
        self.assertEqual(p.feed(_state(), Signal.Switch)['prompt']['text'], 'Choose a Pokémon to send out')
        self.assertEqual(p.feed(_state(), Signal.Switch_in_turn)['prompt']['text'], 'Choose a Pokémon to send out')
        self.assertEqual(p.prompt(None), ('waiting', 'Resolving turn…'))        # the answer was sent
        self.assertEqual(p.feed(_state(loser='Raichu'), Signal.End, me='BJK')['prompt'],
                         {'kind': 'won', 'text': 'Victory!'})
        self.assertEqual(p.prompt(None, replaying=True, round_no=3), ('replay', 'Replay · Round 3'))
        self.assertEqual(p.prompt(None, replay_done=True), ('replay', 'Replay finished'))
        self.assertEqual(p.prompt(None, me=None), ('ended', 'Battle over'))     # whose loss it is, is not known
        self.assertEqual(Presenter().feed(_state(loser='BJK'), None, me='BJK')['prompt'],
                         {'kind': 'lost', 'text': 'You lost the battle'})
        self.assertEqual(Presenter().feed(_state(), Signal.End)['prompt'], {'kind': 'ended', 'text': 'Battle ended'})
        self.assertEqual(Presenter(online=True).prompt(None), ('waiting', 'Waiting for a match…'))
        self.assertEqual(Presenter(online=True).feed(_state(), None)['prompt']['text'], 'Waiting for the opponent…')

    def test_the_presenter_imports_no_pyqt_and_works_where_it_is_not_importable(self):
        for module in (presenter, ui_format):
            tree = ast.parse(inspect.getsource(module))
            imported = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
            imported += [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
            self.assertEqual([name for name in imported if name.split('.')[0] in (
                'PyQt5', 'PyQt6', 'PySide', 'PySide2', 'PySide6')], [], module.__name__)
        # and nothing it imports does either: in a process where PyQt5 cannot be imported, it answers the same
        code = (
            "import json, sys\n"
            "assert not any(name.startswith('PyQt5') for name in sys.modules)\n"
            "sys.modules['PyQt5'] = None                  # import PyQt5 raises ImportError from here on\n"
            "import ui.presenter\n"
            "view = ui.presenter.Presenter().feed(json.loads(sys.stdin.read()), 1, me='BJK')\n"
            "sys.stdout.write(json.dumps(view))\n")
        state = _state(loser='BJK')
        done = subprocess.run([sys.executable, '-Wignore', '-c', code], input=json.dumps(state), capture_output=True,
                              text=True, cwd=ROOT, timeout=300)
        self.assertEqual((done.returncode, done.stderr.strip()), (0, ''), done.stderr[-400:])
        here = Presenter().feed(state, Signal.Move, me='BJK')
        self.assertEqual(json.loads(done.stdout), json.loads(json.dumps(here)))


class TheWindow(unittest.TestCase):
    """A window set the messages of the fixtures shows what they say -- read as they were read, HP bars and the
    calls that move them included -- but for the difference PR #92 declares (``as_declared``), and only where that is."""

    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.mkdtemp(prefix='test-ui-presenter-')
        # what environment() sets is put back once the class is over: the other modules of the process find the
        # process as it was (the DPI is read when the application is made, and is not set here at all)
        before = {name: os.environ.get(name) for name in F.ENVIRONMENT}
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

    def quietly(self, what, *args):
        """What the window prints while it is fed is its old debug output: not for the test's log."""
        with contextlib.redirect_stdout(io.StringIO()):
            return what(*args)

    def test_the_window_shows_what_the_fixtures_say(self):
        rows_declared, readings = 0, 0
        for sample in F.SAMPLES:
            head, rows = fixture(sample)
            ui, client = F.window(self.scratch)
            calls = F.record_hp_calls(ui)
            self.assertTrue(F.settle(self.app, ui), sample)
            try:
                for row in rows:
                    where = (sample, row['i'])
                    before = len(calls)
                    self.quietly(F.feed, ui, {'msg': row['msg']} if 'msg' in row else row['event'])
                    if 'msg' not in row:
                        continue
                    reading = dict(F.read_window(ui), hp_calls=calls[before:])
                    self.assertEqual(reading, as_declared(row['shown']), where)
                    rows_declared, readings = (rows_declared + bool(not_lit_before_the_lead_asked(row['shown'])),
                                               readings + len(not_lit_before_the_lead_asked(row['shown'])))
                    self.assertTrue(F.settle(self.app, ui), where)
                    self.assertEqual(F.read_bars(ui), row['bars'], where)
            finally:
                ui.close()
                self.app.processEvents()
        # the allowance is what was measured and no more (as in TheFixtures)
        self.assertEqual((rows_declared, readings), (DECLARED_ROWS, DECLARED_READINGS))

    def test_a_message_that_cannot_be_computed_changes_nothing(self):
        """The one difference batch 4f-2 declares: a move the table of moves does not have makes the window of
        before stop half-way, with the first half set; the window now fails before it touches anything."""
        ui, client = F.window(self.scratch)
        try:
            self.quietly(ui.update, _state(), Signal.Move)
            before = F.read_window(ui)
            broken = _state()
            broken['round'] = 9
            broken['my_team']['pkms'][0]['moves'][0]['name'] = 'No Such Move'
            with self.assertRaises(KeyError):
                self.quietly(ui.update, broken, Signal.Move)
            self.assertEqual(F.read_window(ui), before)
            self.quietly(ui.update, _state(), Signal.Switch)       # and the next message is set as ever
            self.assertEqual(F.read_window(ui)['prompt'][0], 'Choose a Pokémon to send out')
        finally:
            ui.close()

    def test_a_window_that_shows_replays_only_shows_what_the_view_model_says_of_a_move_it_is_not_told_of(self):
        state = _state()
        state['my_team']['pkms'][0]['moves'] = [
            {'name': 'unrevealed', 'pp': 0, 'maxpp': 0}, {'name': 'No Such Move', 'pp': 3, 'maxpp': 8},
            {'name': 'Thunderbolt', 'pp': 15, 'maxpp': 24}, {'name': 'Earthquake', 'pp': 16, 'maxpp': 32}]
        view = Presenter().feed(state, None, replay_only=True)
        self.assertEqual([m['text'] for m in view['moves']], ['', 'No Such Move\n3/8', 'Thunderbolt\n15/24',
                                                               'Earthquake\n16/32'])
        self.assertEqual([m['enabled'] for m in view['moves']], [False] * 4)
        self.assertFalse(view['flags']['started'])
        ui, client = F.window(self.scratch, replay_only=True)
        try:
            self.quietly(ui.update, state, None)
            self.assertEqual([[b.text(), b.toolTip(), b.isEnabled(), F._look(b)] for b in ui.moves], [
                [m['text'], m['tip'], m['enabled'], 'idle' if m['colour'] is None else 'typed:' + m['colour']]
                for m in view['moves']])
            self.assertEqual((ui._battle_started, ui._battle_over, ui.surrender_button.isEnabled()), (False, False, False))
        finally:
            ui.close()
