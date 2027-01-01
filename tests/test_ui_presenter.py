# -*- coding: utf-8 -*-
"""Tests of the presenter of the battle window (``ui/presenter.py``; batch 4f-2 of the refactor of stage 4).

The fixtures (``tests/presenter_<sample>.json.gz``, made by ``tools/ui_fixture.py`` on the tree before the window
had a presenter) hold, message by message over samples of the corpus of stage 4, what the window showed.  The
presenter is fed the same messages and its view models are compared with them field by field, without a window
(``TheFixtures``); a window is then set the same messages and read the same way, and must show exactly what the
fixtures say, HP bars included (``TheWindow``).  The rest is by hand: what a message alone cannot settle is kept
between messages, the two ways of a replay, and the one difference the batch declares.

Since batch 4h of the refactor (2026-12-10) the page is told what to show by its server with the same presenter
(``app/web_server.py`` ``PageView``), and the wording of the turn prompt for the moments at which no message comes
comes with each message (``Presenter.prompts``); the page had a port of ``ui/format.py`` until then, and the cases
that port was checked with are kept against Python alone (``WordingCases``, ``tests/wording_cases.json.gz``).

Run from the repository root::

    python -m unittest tests.test_ui_presenter -v

``TheFixtures``, ``ByHand`` and ``WordingCases`` need no PyQt5; ``TheWindow`` does (offscreen, set up there).
"""
import ast
import contextlib
import copy
import gzip
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                  # noqa: E402
from engine.project import LEFT               # noqa: E402

from net.ids import Signal
from ui.display import Color

from ui import format as ui_format            # noqa: E402
from ui import presenter                      # noqa: E402
from ui.format import hp_rgb                   # noqa: E402
from ui.presenter import Presenter            # noqa: E402
import tools.ui_fixture as F                  # noqa: E402
import tools.wording_fixture as W             # noqa: E402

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
DECLARED_OVER_ROWS, DECLARED_OVER_READINGS = 6, 6    # the message where each battle of the samples decided: measured


def not_lit_before_the_lead_asked(shown):
    """``(where, said, read)`` of the declared difference at a message where the old window had ``action_required``
    ``False``: each team slot the fixture has lit (``read`` True) is not lit now (``said`` False); nothing elsewhere."""
    if shown['action_required'] is not False:
        return []
    return [('switch[%d][0]' % k, False, True) for k in range(len(shown['switch'])) if shown['switch'][k][0] is True]


def the_buttons_wait_for_the_end(shown):
    """``(where, said, read)`` of the difference pending issue 118 declares at a message where the fixture says the
    battle over (``flags``) but its ``action_required`` is not the End -- the last lines were still on show, and
    clicking Replay there cut the beat short: the fixture has Rematch lit, the window now keeps its lock until the
    End comes.  Surrender stays off on both sides, and the fixture leaves Replay to the window, as the reading
    does now (``NOT_SETTLED``)."""
    if shown['buttons'] is F.NOT_SETTLED or not shown['flags'][1] or shown['action_required'] == Signal.End:
        return []
    return [('buttons[0]', False, True)] if shown['buttons'][0] is True else []


def as_declared(shown):
    """The fixture's reading with the declared differences applied (what the window shows now for that message)."""
    expected = copy.deepcopy(shown)
    if shown['action_required'] is False:
        for slot in expected['switch']:
            slot[0] = False
    if the_buttons_wait_for_the_end(shown):
        expected['buttons'] = [False, False, False]
    for slot in expected['switch']:
        slot[2] = slot_colour_as_designed(slot)
    return expected


# The differences the redesign of the battle window declares (2026-12-12, docs/plans/BATTLE_UI_DESIGN.md): the
# colour of an HP bar -- the bar in a team slot and the one on the field -- is ``ui.format.hp_rgb`` (quieter colours,
# and the lines where they change where the games have them: half and a fifth).  The fixtures were made before, and
# have the old colours in them: the colour the window shows now is worked out from the HP the same reading has (the
# slot's line of HP, the bar's percentage), so that nothing else in them is touched.
def slot_colour_as_designed(slot):
    """What the HP bar of a team slot is coloured now, from the line of HP the fixture has (``slot[3]``)."""
    hp, _, most = slot[3].partition('/')
    return '%d,%d,%d' % hp_rgb(int(hp) / int(most))


def bars_as_designed(bars):
    """The two HP bars as the fixture has them, their colours as they are now (from the percentage it has)."""
    out = copy.deepcopy(bars)
    for bar in out.values():
        if bar[0]:
            bar[2] = '%d,%d,%d' % hp_rgb(float(bar[1][:-1]) / 100 if bar[1] else 0)
    return out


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
                declared = not_lit_before_the_lead_asked(shown) + the_buttons_wait_for_the_end(shown)
                # ... with the colours of the slots' HP bars as the fixture has them (they are looked at apart, below)
                before = copy.deepcopy(said)
                for slot, had in zip(before['switch'], shown['switch']):
                    slot[2] = had[2]
                self.assertEqual(F.differences(before, shown), declared, where)   # the declared readings, and no other
                self.assertEqual([slot[2] for slot in said['switch']], [slot_colour_as_designed(s) for s in shown['switch']], where)
                rows_declared, readings = rows_declared + bool(declared), readings + len(declared)
                self.assertEqual(F.bars(view), bars_as_designed(row['bars']), where)   # the colours as the design has them
                self.assertEqual(F.hp_call_gaps(view, shown['hp_calls']), [], where)
                messages += 1
        self.assertGreater(messages, 900)                     # five samples, 184 to 368 messages each
        # the allowance is what was measured and no more: the first three messages of the five samples, six slots
        # each (PR #92), and the message where each battle of the samples decided (pending issue 118)
        self.assertEqual((rows_declared, readings),
                         (DECLARED_ROWS + DECLARED_OVER_ROWS, DECLARED_READINGS + DECLARED_OVER_READINGS))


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
             'colour': Color['ground'], 'enabled': True, 'info': 'Ground · Physical'},
            {'text': 'Stone Edge\n16/16', 'tip': ui_format.move_to_tip(Moves['stoneedge']),
             'colour': Color['rock'], 'enabled': True, 'info': 'Rock · Physical'},
            {'text': 'U-turn\n16/16', 'tip': ui_format.move_to_tip(Moves['uturn']), 'colour': Color['bug'], 'enabled': True,
             'info': 'Bug · Physical'},
            {'text': 'Stealth Rock\n16/16', 'tip': ui_format.move_to_tip(Moves['stealthrock']),
             'colour': Color['rock'], 'enabled': False, 'info': 'Rock · Status'},
        ])
        # masks.mega (2026-12-12): whether the one on the field can take a Mega Evolution -- said whatever is asked,
        # as masks.z is: the window shows the way to a power only where the power can be had.  ``powers`` is still
        # what is asked for: nothing, while nothing is
        self.assertEqual(view['masks'], {'move': [True, True, True, False], 'z': [False, True, False, False], 'mega': True})
        self.assertEqual(view['powers'], {'mega': True, 'z': True, 'stone': 'charizardite_x'})
        quiet = Presenter().feed(state, None, me='BJK')
        self.assertEqual((quiet['masks'], quiet['powers']), (
            {'move': [True, True, True, False], 'z': [False, True, False, False], 'mega': True},
            {'mega': False, 'z': False, 'stone': 'charizardite_x'}))
        self.assertEqual([s['enabled'] for s in view['switch']], [False, True, True, True, True, True])
        self.assertEqual(view['switch'][1], {'enabled': True, 'tip': ui_format.pkm_to_tip(state['my_team']['pkms'][1]),
                                              'colour': '101,196,140', 'picture': 'pikachu.png', 'name': 'Pikachu',
                                              'hp_line': '100/100', 'faint': False,
                                              'on_field': False, 'hp': 1.0, 'status': '', 'lock': ''})
        # the one on the field (burned, the switch open): said to be, with its status as a tag, and no lock on it
        self.assertEqual({k: view['switch'][0][k] for k in ('enabled', 'on_field', 'hp', 'status', 'lock', 'colour')},
                         {'enabled': False, 'on_field': True, 'hp': 1.0, 'status': 'BRN', 'lock': '', 'colour': '101,196,140'})
        # the card's smaller line (2026-12-12): the move's type and category
        self.assertEqual([m['info'] for m in view['moves']],
                         ['Ground · Physical', 'Rock · Physical', 'Bug · Physical', 'Rock · Status'])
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
        self.assertEqual([(s['colour'], s['hp_line'], s['faint'], s['on_field'], s['status']) for s in view['switch']], [
            ('101,196,140', '100/100', False, True, ''), ('223,185,87', '150/300', False, False, ''),
            ('219,113,120', '60/300', False, False, ''), ('101,196,140', '100/100', True, False, ''),
            ('101,196,140', '100/100', False, False, ''), ('101,196,140', '100/100', False, False, '')])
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
                         [{'text': '', 'tip': None, 'colour': None, 'enabled': False, 'info': None}] * 4)
        # so they are while a switch is asked for
        self.assertEqual(Presenter().feed(_state(), Signal.Switch)['moves'],
                         [{'text': '', 'tip': None, 'colour': None, 'enabled': False, 'info': None}] * 4)

    def test_with_no_move_to_choose_the_one_button_is_struggle(self):
        """A move is asked for and none of the Pokemon's moves may be chosen -- none has PP, or the one it is locked
        into by a Choice item has none or is Disabled and the others are locked: the seat may hand in Struggle and
        nothing else (the engine takes any slot as Struggle, ``engine/actions.py``), so the window offers that and
        nothing else.  Until 2026-12-13 the four buttons were grey and a person could not move at all."""
        state = _state()
        state['my_team']['masks'].update(move=[False] * 4, mega=True, z=[True, False, False, False])
        view = Presenter().feed(state, Signal.Move)
        info = Moves['struggle']
        struggle = {'text': 'Struggle\n-/-', 'tip': ui_format.move_to_tip(info), 'colour': None, 'enabled': True,
                    'info': 'Normal · Physical'}
        self.assertEqual(view['moves'][0], struggle)
        self.assertEqual(presenter.struggle_button(), struggle)
        self.assertIn('1/4 of its maximum HP', view['moves'][0]['tip'])
        cleared = {'text': '', 'tip': '', 'colour': None, 'enabled': False, 'info': None}
        self.assertEqual(view['moves'], [struggle] + [cleared] * 3)
        # the Pokemon may still Mega Evolve as it struggles; a Z move is made of one of its own moves, not of Struggle
        self.assertEqual((view['powers']['mega'], view['powers']['z']), (True, False))
        # the masks are the engine's, as they were, and a switch is still the seat's to make
        self.assertEqual(view['masks']['move'], [False] * 4)
        self.assertEqual([s['enabled'] for s in view['switch']], [False, True, True, True, True, True])
        # one move that may be chosen is enough: the buttons are the Pokemon's moves, and its Z move can be had
        state = _state()
        state['my_team']['masks'].update(move=[False, True, False, False], z=[False, True, False, False])
        view = Presenter().feed(state, Signal.Move)
        self.assertEqual([(m['text'].split('\n')[0], m['enabled']) for m in view['moves']],
                         [('Earthquake', False), ('Stone Edge', True), ('U-turn', False), ('Stealth Rock', False)])
        self.assertEqual((view['powers']['mega'], view['powers']['z']), (False, True))
        # while nothing is asked the buttons are the moves, as they were
        state = _state()
        state['my_team']['masks']['move'] = [False] * 4
        self.assertEqual([m['enabled'] for m in Presenter().feed(state, None)['moves']], [None] * 4)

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
        p.reset()
        # a battle that has decided but has not said it is done yet: the last lines are on show, the
        # window reads as over, and Rematch and Replay wait for the End (pending issue 118)
        decided = p.feed(_state(loser='Raichu'), None)
        self.assertEqual((decided['ended'], decided['flags']['over'], decided['buttons']), (
            True, True, {'surrender': False, 'rematch': False, 'replay': False}))
        done = p.feed(_state(loser='Raichu'), Signal.End)
        self.assertEqual((done['ended'], done['buttons']), (
            True, {'surrender': False, 'rematch': True, 'replay': True}))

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

    def test_the_prompts_of_the_moments_between_messages(self):
        """``prompts`` is what the page is given with each message, for the moments at which no message comes (the
        desktop window asks its presenter then; batch 4h of the refactor): after the seat answered, while a message of
        this round is replayed, when the replay ended.  Each as a view model's ``prompt`` is."""
        p = Presenter()
        self.assertEqual(p.prompts(), {
            'sent': {'kind': 'idle', 'text': ''},                   # nothing was ever said: a cleared window
            'replay': {'kind': 'replay', 'text': 'Replay · Round None'},
            'replay_done': {'kind': 'replay', 'text': 'Replay finished'}})
        p.feed(_state(), Signal.Move, me='BJK')
        self.assertEqual(p.prompts(Signal.Move, me='BJK', round_no=3), {
            'sent': {'kind': 'waiting', 'text': 'Resolving turn…'},  # the answer was sent: it waits for the turn
            'replay': {'kind': 'replay', 'text': 'Replay · Round 3'},
            'replay_done': {'kind': 'replay', 'text': 'Replay finished'}})
        # the battle is over: "sent" says how it ended, as the window would once more; a replay says its round
        self.assertEqual(p.feed(_state(loser='Raichu'), Signal.End, me='BJK')['prompt'],
                         {'kind': 'won', 'text': 'Victory!'})
        self.assertEqual(p.prompts(Signal.End, me='BJK', round_no=10), {
            'sent': {'kind': 'won', 'text': 'Victory!'},
            'replay': {'kind': 'replay', 'text': 'Replay · Round 10'},
            'replay_done': {'kind': 'replay', 'text': 'Replay finished'}})
        self.assertEqual(p.prompts(Signal.End, me=None, round_no=10)['sent'],
                         {'kind': 'ended', 'text': 'Battle over'})    # whose loss it is, is not known
        online = Presenter(online=True)
        self.assertEqual(online.prompts()['sent'], {'kind': 'waiting', 'text': 'Waiting for a match…'})
        self.assertEqual(online.feed(_state(), None)['prompt'], online.prompts(None)['sent'])
        self.assertEqual(online.prompts(None)['sent'], {'kind': 'waiting', 'text': 'Waiting for the opponent…'})
        # said with the flags of the message they are the prompts of, and nothing is kept: the same questions
        # answered before the message give what the window was shown before it
        self.assertEqual(online.feed(_state(loser='BJK'), None, me='BJK')['prompt'],
                         {'kind': 'lost', 'text': 'You lost the battle'})
        self.assertEqual(online.prompts(None, me='BJK')['sent'], {'kind': 'lost', 'text': 'You lost the battle'})

    def test_the_colour_of_a_slot_at_the_edges_of_its_zones(self):
        """The colour of a switch slot's HP bar by how much HP its Pokémon has left: green over half, yellow down to
        a fifth, red below, grey at none (``ui.format.hp_rgb``: the lines of the design of 2026-12-12, where the games
        have them; until then the slot's text was green over half, yellow over a quarter, red over none)."""
        state = _state()
        for pkm, hp in zip(state['my_team']['pkms'], (75000, 50000, 49999, 25000, 20000, 0)):
            pkm.update(hp=hp, maxhp=100000)
        self.assertEqual([(slot['colour'], slot['hp_line'], slot['hp']) for slot in Presenter().feed(state)['switch']], [
            ('101,196,140', '75000/100000', 0.75), ('223,185,87', '50000/100000', 0.5), ('223,185,87', '49999/100000', 0.49999),
            ('223,185,87', '25000/100000', 0.25), ('219,113,120', '20000/100000', 0.2), ('145,153,161', '0/100000', 0.0)])

    def test_the_one_on_the_field_says_why_it_cannot_be_switched_out(self):
        """While a move is asked for and the one on the field cannot be switched out, its card carries the reason as
        far as the seat is told it (``switch[i]['lock']``): named where its own volatiles say it.  Nothing is said
        where it can be switched out, where nothing is asked, where nobody else is alive, or once the battle is over."""
        state = _state()
        me = state['my_team']['pkms'][0]
        state['my_team']['masks']['switch'] = False
        me['vstatus']['partiallytrapped'] = 1
        view = Presenter().feed(state, Signal.Move)
        self.assertEqual([s['lock'] for s in view['switch']],
                         ['It is trapped: it cannot switch out this turn', '', '', '', '', ''])
        del me['vstatus']['partiallytrapped']
        me['vstatus']['mustrecharge'] = 1
        self.assertEqual(Presenter().feed(state, Signal.Move)['switch'][0]['lock'],
                         'It must recharge: it cannot switch out this turn')
        del me['vstatus']['mustrecharge']
        view = Presenter().feed(state, Signal.Move)                # held by an ability, by a Choice item ...: not told
        self.assertEqual((view['switch'][0]['lock'], [s['enabled'] for s in view['switch']]),
                         ('It cannot switch out this turn', [False] * 6))
        self.assertEqual(Presenter().feed(state, None)['switch'][0]['lock'], '')            # nothing is asked
        self.assertEqual(Presenter().feed(state, Signal.Switch)['switch'][0]['lock'], '')   # a switch is asked for
        state['my_team']['masks']['switch'] = True
        self.assertEqual(Presenter().feed(state, Signal.Move)['switch'][0]['lock'], '')     # it can be switched out
        state['my_team']['masks']['switch'] = False
        for other in state['my_team']['pkms'][1:]:
            other['alive'] = False
        self.assertEqual(Presenter().feed(state, Signal.Move)['switch'][0]['lock'], '')     # nobody to send in
        state = _state(loser='Satoshi')
        state['my_team']['masks']['switch'] = False
        self.assertEqual(Presenter().feed(state, Signal.End)['switch'][0]['lock'], '')      # the battle is over
        self.assertEqual(Presenter().feed(state, None)['switch'][0]['lock'], '')            # decided, not done yet

    def test_the_other_side_s_badges_are_the_other_side_s_and_the_pictures_are_named_by_the_keys(self):
        """The row under the other side's badges counts only what the public history gives (the information
        contract), the one under the seat's own counts everything; the icon of a slot, the thumbnail and the mark of
        a power are named by ``pkm_to_key`` and ``item_to_key`` (``pivotTokens``, ``pkmKey`` and ``itemKey`` of the
        page's ``web/format.js`` until batch 4h)."""
        state = _state()
        state['my_team']['pkms'][0].update(item='Charizardite X', status='brn',
                                           vstatus={'substitute': 0, 'taunt': 2, 'confusion': 1})
        state['my_team']['pkms'][0]['stat_lv']['atk'] = 2
        state['foe_team']['pkms'][0].update(status='tox',
                                            vstatus={'substitute': 0, 'taunt': 3, 'confusion': 2, 'protect': True})
        state['foe_team']['pkms'][0]['stat_lv']['spe'] = -1
        state['foe_team']['pkms'][1].update(name='Mr. Mime', item='Electrium Z')
        view = Presenter().feed(state, Signal.Move, me='BJK')
        burnt = ('BRN', 'Burned', '<span style="background-color:#ff8a5c; color:#2a1200; font-weight:700;">&nbsp;BRN&nbsp;</span>')
        boost = ('Atk ↑2', 'Atk +2', '<span style="color:#ff9494; font-weight:600;">Atk ↑2</span>')
        self.assertEqual(view['my']['badges'], [burnt, boost,
                                                ('Taunt 2', 'Taunt: 2 turns left', '<span style="color:#ffcf7a; font-weight:600;">Taunt 2</span>'),
                                                ('Confused 1', 'Confused: 1 turns left', '<span style="color:#ffcf7a; font-weight:600;">Confused 1</span>')])
        poisoned = ('TOX', 'Badly poisoned', '<span style="background-color:#9a5cff; color:#f7f2ff; font-weight:700;">&nbsp;TOX&nbsp;</span>')
        drop = ('Spe ↓1', 'Spe -1', '<span style="color:#8fb8ff; font-weight:600;">Spe ↓1</span>')
        self.assertEqual(view['foe']['badges'], [poisoned, drop,
                                                 ('Taunt 3', 'Taunt: 3 turns left', '<span style="color:#ffcf7a; font-weight:600;">Taunt 3</span>'),
                                                 ('Confused', 'Confused', '<span style="color:#ffcf7a; font-weight:600;">Confused</span>'),
                                                 ('Protected', 'Protected', '<span style="color:#ffcf7a; font-weight:600;">Protected</span>')])
        self.assertEqual((view['powers']['stone'], view['switch'][1]['picture'], view['team'][0]['picture'],
                          view['foe_team'][1]['picture']), ('charizardite_x', 'pikachu.png', 'pikachu.gif', 'mr.-mime.gif'))
        state['my_team']['pkms'][0]['item'] = 'Leftovers'
        self.assertEqual(Presenter().feed(state, Signal.Move)['powers']['stone'], 'leftovers')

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


class WordingCases(unittest.TestCase):
    """The wording of ``ui/format.py`` and of the key functions of ``engine/queries.py`` on the cases the page's own
    port of them was checked with (``FormattingTests`` of ``tests/test_web_client_js.py``, until batch 4h of the
    refactor): malformed states, what the other side is told under the information contract, markup, every phase of
    the prompt.  The port is gone -- the server works the page's view models out with these functions -- and what
    the functions answered for the cases on 2026-12-11 is kept in ``tests/wording_cases.json.gz``
    (``tools/wording_fixture.py``).  The answers written out below were printed.  No window, no PyQt5.  The fixture
    holds one family that is not wording, the field as it is at a point of a beat (``ui/fx_plan.state_at``); it is
    compared where it is used, in ``tests/test_ui_fx_plan.py``, and here only as every other family."""

    COUNTS = {'on_a_pokemon': 15, 'on_a_pokemon_of_the_other_side': 15, 'on_the_field': 12, 'on_a_side': 7,
              'the_prompt': 78, 'the_name_tag': 23, 'the_hover_text': 8, 'the_hover_text_of_the_other_side': 8,
              'the_hover_text_of_a_move': 3, 'the_keys': 48, 'whole_numbers': 20, 'state_at': 201}
    VOLATILE = ('Confused', 'Taunt', 'Encore', 'Disable', 'Infatuated', 'Trapped', 'Uproar', 'Nightmare',
                'Heal Block', 'Embargo', 'Levitating', 'Telekinesis', 'Drowsy')  # ui.format._VSTATUS_TURNS, by name
    TOLD = ('Taunt', 'Encore', 'Disable', 'Heal Block', 'Embargo', 'Levitating', 'Telekinesis', 'Drowsy')  # engine.project.LEFT

    def setUp(self):
        self.kept = W.read()

    def test_the_fixture_holds_the_cases_it_was_made_of(self):
        self.assertEqual(sorted(self.kept), sorted(W.FAMILIES))           # the file keeps its families by name
        self.assertEqual({family: len(rows) for family, rows in self.kept.items()}, self.COUNTS)

    def test_what_the_functions_answer_now_is_what_the_fixture_keeps(self):
        """Every case of every family, a Pokémon built as the tests build one (``_pkm``): the case is the same and so
        is what is answered for it."""
        now = W.plain(W.answers(_pkm))
        for family in W.FAMILIES:
            self.assertEqual(len(now[family]), len(self.kept[family]), family)
            for i, row in enumerate(self.kept[family]):
                self.assertEqual(now[family][i], row, (family, i))

    def test_what_is_on_a_pokemon(self):
        """(text, line of the tooltip, rich text) for what is on a Pokémon: the status condition in its colour, the
        stages, then the volatiles -- with the turns left where the value is a whole number, without it where it is
        not (a flag, a count that is not whole); a status or a volatile the window does not know is shown
        prettified, and markup is escaped."""
        mine, theirs = self.kept['on_a_pokemon'], self.kept['on_a_pokemon_of_the_other_side']
        self.assertEqual([mine[i][1] for i in (0, 6, 12)], [[], [], []])       # nothing; an empty status; None
        self.assertEqual(mine[1][1], [
            ['BRN', 'Burned', '<span style="background-color:#ff8a5c; color:#2a1200; font-weight:700;">'
                              '&nbsp;BRN&nbsp;</span>']])
        # a stat stage names its stat and then the change with an arrow (2026-12-12: it was '+3 Atk')
        self.assertEqual([token[0] for token in mine[11][1]], ['Atk ↑3', 'Def ↑2', 'SpA ↓2', 'Crit ↑4'])
        self.assertEqual([token[0] for token in mine[9][1]],
                         ['Confused 2', 'Substitute', 'Foo Bar', 'Stockpile', 'Leech Seed', 'Protected'])
        self.assertEqual(mine[14][1], [['<I>PSN</I>', 'Status: <i>psn</i>',
                                        '<span style="color:#ffcf7a; font-weight:600;">&lt;I&gt;PSN&lt;/I&gt;</span>']])
        # the other side: told of a count of 1 for every volatile the public history counts, and of five more
        self.assertEqual([token[0] for token in theirs[0][1]], [
            'Confused', 'Trapped', 'Infatuated', 'Telekinesis 1', 'Taunt 1', 'Encore 1', 'Disable 1', 'Heal Block 1',
            'Embargo 1', 'Levitating 1', 'Drowsy 1', 'Nightmare', 'Uproar'])
        self.assertEqual([token[0] for token in theirs[9][1]][:8],
                         ['Confused', 'Substitute', 'Taunt 1', 'Foo Bar', 'Stockpile', 'Leech Seed', 'Protected', 'Trapped'])

        def counted(rows):               # the names that are followed by a number, over a family's answers
            return {text.rsplit(' ', 1)[0] for _, answer in rows for text, _, _ in answer
                    if text.rsplit(' ', 1)[-1].isdigit()}
        # where a number comes from: on my side every volatile the engine counts the turns of (ui.format._VSTATUS_TURNS,
        # whose names are VOLATILE; the cases set a count on Confused and Taunt only, and '2' is not a number), on the
        # other side only those whose count the public history gives (engine.project.LEFT, the keys of _VSTATUS_TOLD)
        self.assertEqual([token[0] for token in mine[13][1]], ['Confused'])
        self.assertEqual(counted(mine), {'Confused', 'Taunt'})
        self.assertEqual(counted(theirs), set(self.TOLD))
        self.assertEqual({ui_format._VSTATUS_NAMES[key] for key in ui_format._VSTATUS_TURNS}, set(self.VOLATILE))
        self.assertEqual(ui_format._VSTATUS_TOLD, tuple(sorted(LEFT)))
        self.assertEqual({ui_format._VSTATUS_NAMES[key] for key in LEFT}, set(self.TOLD))
        self.assertLessEqual(set(LEFT), set(W.TOLD))

    def test_what_is_on_the_field_and_on_a_side(self):
        field, sides = self.kept['on_the_field'], self.kept['on_a_side']
        self.assertEqual([field[i][1] for i in (0, 11)], [[], []])             # an empty environment, and None
        self.assertEqual(field[2][1], [['Rain 5', 'Rain: 5 turns left',
                                        '<span style="color:#ffe08a; font-weight:600;">Rain 5</span>']])
        self.assertEqual([token[0] for token in field[4][1]], ['Grassy Terrain 3', 'Psychicterrain 2'])
        self.assertEqual([token[0] for token in field[6][1]], ['Trick Room 3', 'Magic Room 2', 'Someother 1'])
        self.assertEqual(field[10][1], [['<Script> 1', '<Script>: 1 turns left',
                                         '<span style="color:#ffe08a; font-weight:600;">&lt;Script&gt; 1</span>']])
        self.assertEqual([token[0] for token in sides[1][1]], ['Stealth Rock', 'Spikes ×2', 'Toxic Spikes'])
        self.assertEqual([token[0] for token in sides[2][1]],
                         ['Reflect 5', 'Light Screen 8', 'Aurora Veil 3', 'Safeguard 2', 'Mist 1'])
        self.assertEqual([token[0] for token in sides[3][1]],
                         ['Tailwind 3', 'Lucky Chant 4', 'Quick Guard 1', 'Wide Guard 1', 'Crafty Shield'])
        self.assertEqual([token[0] for token in sides[4][1]], ['Spikes ×3', 'Futurecard', 'Wish', 'Wish 2'])
        self.assertEqual([token[0] for token in sides[5][1]], ['Other', 'Wish', 'Otherslot', 'Lit'])
        self.assertEqual([token[0] for token in sides[6][1]], ['Spikes ×2'])

    def test_the_turn_prompt(self):
        said = {tuple(case): answer for case, answer in self.kept['the_prompt']}
        self.assertEqual([said[phase, False, None] for phase in W.PHASES], [
            ['action', 'Choose a move or switch'], ['action', 'Choose a Pokémon to send out'],
            ['waiting', 'Resolving turn…'], ['waiting', 'Waiting for a match…'], ['won', 'Victory!'],
            ['lost', 'You lost the battle'], ['ended', 'Battle over'], ['ended', 'Battle ended'],
            ['replay', 'Replay · Round None'], ['replay', 'Replay finished'], ['idle', ''], ['idle', ''], ['idle', '']])
        self.assertEqual(said['waiting', True, None], ['waiting', 'Waiting for the opponent…'])
        self.assertEqual([said['replay', False, round_no] for round_no in (None, 0, 7)], [
            ['replay', 'Replay · Round None'], ['replay', 'Replay · Round 0'], ['replay', 'Replay · Round 7']])
        # between a window online and one against the computer only "waiting" differs, whatever the round; and no
        # phase but the replay reads the round
        self.assertEqual([phase for phase in W.PHASES for round_no in (None, 0, 7)
                          if said[phase, True, round_no] != said[phase, False, round_no]], ['waiting'] * 3)
        self.assertEqual([phase for phase in W.PHASES if phase != 'replay' for round_no in (0, 7)
                          if said[phase, False, round_no] != said[phase, False, None]], [])

    def test_the_name_tag(self):
        tags = self.kept['the_name_tag']
        self.assertEqual([(tags[i][0]['gender'], tags[i][0]['lv']) for i in (0, 5, 10, 15)],
                         [('M', 100), ('F', 100), (None, 100), ('', 100)])
        self.assertEqual([tags[i][1] for i in (0, 1, 3, 5, 8, 13, 20, 21, 22)], [
            ['Pikachu', ' ♂ Lv.100'], ['Pikachu', ' ♂ Lv.50'], ['Pikachu', ' ♂'], ['Pikachu', ' ♀ Lv.100'],
            ['Pikachu', ' ♀'], ['Pikachu', ''], ['', ' Lv.100'], ['', ' Lv.100'], ['Nidoran-F', ' Lv.100']])

    def test_the_hover_text_of_a_pokemon(self):
        """The seat's own Pokémon: the exact HP and every stat.  The other side's: a percentage and only the stages.
        What is not told of (an unrevealed move, ability or item) has no line; each line ends where the next begins."""
        own, foe = self.kept['the_hover_text'], self.kept['the_hover_text_of_the_other_side']
        self.assertEqual(own[0][1], (
            'Pikachu\nType: Normal\nAbility: None\nItem: None\nHP: 100/100\nAtk: 100\nDef: 100\nSpA: 100\nSpD: 100\n'
            'Spe: 100\n- Earthquake 16/16\n- Stone Edge 16/16\n- U-turn 16/16\n- Stealth Rock 16/16'))
        self.assertEqual(own[1][1], (
            'Pikachu\nType: Normal\nAbility: None\nItem: None\nHP: 100/100\nAtk: 100(+2)\nDef: 100(-1)\n'
            'Acc: (+1)\nEva: (-2)\n- Earthquake 16/16\n- Stone Edge 16/16\n- U-turn 16/16\n- Stealth Rock 16/16\n'
            'Status: par'))
        self.assertEqual(own[2][1].split('\n')[:4], ['Pikachu', '(faint)', 'Type: Normal', 'Ability: None'])
        self.assertEqual(own[2][1].split('\n')[-1], 'VStatus: confusion, substitute')
        self.assertEqual(own[3][1].split('\n')[:4], ['Pikachu', 'Type: None, Electric', 'HP: 100/100', 'Atk: 100'])
        self.assertEqual(own[4][1].split('\n')[:4], ['Pikachu', 'Type', 'Ability: None', 'Item: Static <b>'])
        self.assertEqual(own[6][1].split('\n')[-1], '- Thunderbolt 15/24')
        self.assertEqual([foe[i][1] for i in (0, 1, 2)], [
            'Raichu\nType: Normal\nHP: 14.0%\n- Thunder Wave 56/64',
            'Raichu\nType: Normal\nHP: 33.33%\nAtk: (+2)\nDef: (-1)\nAcc: (+1)\nEva: (-2)\n- Thunder Wave 56/64\n'
            'Status: par',
            'Raichu\n(faint)\nType: Normal\nHP: 3.12%\n- Thunder Wave 56/64\nVStatus: confusion, substitute'])
        for case, text in foe:
            hp = [line for line in text.split('\n') if line.startswith('HP:')]
            self.assertEqual((len(hp), hp[0][-1]), (1, '%'), case['hp_perc'])
            self.assertEqual([line for line in text.split('\n') if re.match(r'(Atk|Def|SpA|SpD|Spe): \d', line)], [])

    def test_the_hover_text_of_a_move(self):
        """The presenter asks it for the buttons of a window: three moves of ``data/moves.py`` -- one with a
        description, one without, one that cannot miss."""
        tips = self.kept['the_hover_text_of_a_move']
        self.assertEqual([case for case, _ in tips], ['thunderbolt', 'hiddenpowerfire', 'protect'])
        self.assertEqual(tips[0][1], 'Type: Electric\nCategory: Special\nBasePower: 90\nAccuracy: 100\n'
                                     'Desc: Has a 10% chance to paralyze the target.')
        self.assertEqual(tips[1][1], 'Type: Fire\nCategory: Special\nBasePower: 60\nAccuracy: 100\n')
        self.assertTrue(tips[2][1].startswith('Type: Normal\nCategory: Status\nAccuracy: True\nDesc: '), tips[2][1][:60])

    def test_the_keys_of_moves_pokemon_and_items(self):
        """``item_to_key`` (the picture of the stone on a power button), ``move_to_key`` and ``pkm_to_key`` (the file
        of a slot's icon and of a thumbnail): lower case, folded, letters and digits kept."""
        keys = {(kind, word): answer for (kind, word), answer in self.kept['the_keys']}
        self.assertEqual([kind for kind, _ in keys], [0] * len(W.ITEMS) + [1] * len(W.WORDS) + [2] * len(W.WORDS))
        self.assertEqual([keys[0, word] for word in (
            'Mewnium Z', 'Choice Band', ' x ', '--', 'Ábc Z', 'a-b_c', '10,000,000 Volt Thunderbolt',
            'Charizardite X', 'Mewtwonite Y', 'Electrium Z')], [
            'mewnium_z', 'choice_band', 'x', '', 'bc_z', 'a_b_c', '10_000_000_volt_thunderbolt',
            'charizardite_x', 'mewtwonite_y', 'electrium_z'])
        self.assertEqual([keys[1, word] for word in ("King's Shield", 'Mr. Mime', ' Zygarde-10% ', '', 'Type: Null')],
                         ['kingsshield', 'mr.mime', 'zygarde10%', '', 'type:null'])
        self.assertEqual([keys[2, word] for word in ("King's Shield", 'Farfetch’d', '’’', 'Mr. Mime')],
                         ["king'sshield", 'farfetchd', '', 'mr.mime'])

    def test_whole_numbers(self):
        """``_to_int``: what is not a whole number is 0 -- a bool as well as a decimal written in a string or a list."""
        self.assertEqual([case for case, _ in self.kept['whole_numbers']], W.VALUES)
        self.assertEqual([answer for _, answer in self.kept['whole_numbers']],
                         [0, 0, 3, 2, -2, 0, 1, 0, 5, 7, 3, -4, 0, 0, 0, 0, 0, 0, 0, 0])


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
                    rows_declared, readings = (
                        rows_declared + bool(not_lit_before_the_lead_asked(row['shown'])
                                             + the_buttons_wait_for_the_end(row['shown'])),
                        readings + len(not_lit_before_the_lead_asked(row['shown'])
                                       + the_buttons_wait_for_the_end(row['shown'])))
                    self.assertTrue(F.settle(self.app, ui), where)
                    self.assertEqual(F.read_bars(ui), bars_as_designed(row['bars']), where)   # the colours as the design has them
            finally:
                ui.close()
                self.app.processEvents()
        # the allowance is what was measured and no more (as in TheFixtures)
        self.assertEqual((rows_declared, readings),
                         (DECLARED_ROWS + DECLARED_OVER_ROWS, DECLARED_READINGS + DECLARED_OVER_READINGS))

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
