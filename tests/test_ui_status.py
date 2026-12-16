# -*- coding: utf-8 -*-
"""Tests for the battle-status UI (docs/plans/UI_UX_REVIEW.md, P1-7/8/9): the
condition panel, the badges above each Pokémon on the field, and the turn prompt.

The wording is computed by pure functions on the state dict, so most of it is
tested without widgets.  The rest drives Client_UI offscreen.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import ast
import inspect
import itertools
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QFontMetrics, QTextDocument
from PyQt5.QtWidgets import QApplication, QLabel, QWidget

from engine.project import LEFT

from engine.ids import ActionType
from net.ids import Signal

from ui import battle_window as client_ui
from ui import format as ui_format
from ui import styles as ui_styles
from ui.format import _field_tokens, _pivot_tokens, _side_tokens, _turn_prompt
from ui import fx_player
from tests.test_ui_client import FakeClient, _StubTeamDialog, _make_ui


def _plain(text, tip=None):
    return ui_format._plain_token(text, tip or (text + ' tip'), '#ffffff')


def _texts(tokens):
    return [t[0] for t in tokens]


_MOVES = ('Earthquake', 'Stone Edge', 'U-turn', 'Stealth Rock')


def _pkm(name, belong, **fields):
    """One Pokémon as Game.get_state describes it (the full, own-side shape)."""
    pkm = {
        'name': name, 'id': 0, 'lv': 100, 'type': ['Normal'], 'gender': None, 'nature': None,
        'item': None, 'ability': None, 'weight': 10.0, 'hp': 100, 'maxhp': 100, 'hp_perc': 1.0,
        'atk': 100.0, 'def': 100.0, 'spa': 100.0, 'spd': 100.0, 'spe': 100.0,
        'status': None, 'status_turn': 0,
        'stat_lv': {'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0, 'evasion': 0,
                    'accuracy': 0, 'ct': 0},
        'alive': True, 'belong': belong, 'is_pivot': False,
        'moves': [{'move_id': i, 'name': n, 'pp': 16, 'maxpp': 16}
                  for i, n in enumerate(_MOVES)],
        'vstatus': {'substitute': 0},
    }
    pkm.update(fields)
    return pkm


def _state(loser=None, my_pid=1):
    """A mid-battle state: the local player is seat `my_pid`, both sides on the field."""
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


class FieldTokensTests(unittest.TestCase):
    def test_weather_terrain_and_pseudo_weather_with_turns(self):
        env = {'weather': {'name': 'RainDance', 'remain': 3},
               'terrain': {'name': 'electricterrain', 'remain': 4},
               'pseudo_weather': {'trickroom': 2, 'gravity': 0}}
        tokens = _field_tokens(env)
        self.assertEqual(_texts(tokens), ['Rain 3', 'Electric Terrain 4', 'Trick Room 2'])
        self.assertEqual(tokens[2][1], 'Trick Room: 2 turns left')
        # pseudo-weather is named, not shown by its engine key
        self.assertIn('Trick Room', tokens[2][2])
        self.assertNotIn('trickroom', tokens[2][2])

    def test_calm_field_and_malformed_state(self):
        self.assertEqual(_field_tokens(None), [])
        self.assertEqual(_field_tokens({}), [])
        self.assertEqual(_field_tokens({'weather': None, 'terrain': {}, 'pseudo_weather': None}), [])
        # a weather with no turn count left shows its name alone
        self.assertEqual(_texts(_field_tokens({'weather': {'name': 'hail'}})), ['Hail'])


class SideTokensTests(unittest.TestCase):
    def test_hazards_layers_walls_then_slot(self):
        side = {'reflect': 4, 'spikes': 2, 'stealthrock': 1, 'toxicspikes': 1, 'tailwind': 1,
                'lightscreen': 0, 'somethingnew': 2}
        slot = {'Wish': {'turn': 1, 'val': 50}, 'healingwish': 0}
        tokens = _side_tokens(side, slot)
        self.assertEqual(_texts(tokens), [
            'Stealth Rock', 'Spikes ×2', 'Toxic Spikes', 'Reflect 4',
            'Tailwind 1', 'Somethingnew', 'Wish 1'])
        self.assertEqual(tokens[1][1], 'Spikes: 2 layers')
        self.assertEqual(tokens[3][1], 'Reflect: 4 turns left')

    def test_empty_and_missing(self):
        self.assertEqual(_side_tokens(None), [])
        self.assertEqual(_side_tokens({}), [])
        self.assertEqual(_side_tokens({}, {'Wish': None}), [])


class PivotTokensTests(unittest.TestCase):
    def test_status_stages_then_volatiles(self):
        pkm = {'status': 'BRN',
               'stat_lv': {'atk': 2, 'def': -1, 'spa': 0, 'spd': 0, 'spe': 1.0, 'evasion': 0,
                           'accuracy': -1, 'ct': 0},
               'vstatus': {'confusion': 2, 'leechseed': 1, 'substitute': 0, 'flinch': False,
                           'stockpile': 2, 'focusenergy': 1, 'weird_thing': 3}}
        self.assertEqual(_texts(_pivot_tokens(pkm)), [
            'BRN', 'Atk ↑2', 'Def ↓1', 'Spe ↑1', 'Acc ↓1',
            'Confused 2', 'Leech Seed', 'Stockpile', 'Focused', 'Weird Thing'])
        # a stat stage is a chip that names the stat and then the change with an arrow (since 2026-12-12 it was
        # '+2 Atk'); its line in the tooltip says it as it always did
        self.assertEqual([t[1] for t in _pivot_tokens(pkm)], [
            'Burned', 'Atk +2', 'Def -1', 'Spe +1', 'Acc -1',
            'Confused: 2 turns left', 'Leech Seed', 'Stockpile', 'Focused', 'Weird Thing'])
        # boosts read red, drops blue
        html = [t[2] for t in _pivot_tokens(pkm)]
        self.assertIn(ui_format._C_BOOST, html[1])
        self.assertIn(ui_format._C_DROP, html[2])

    def test_the_other_side_is_shown_a_count_only_where_it_is_told(self):
        """Under the information contract a seat is told a flag for what is drawn in the dark (a confusion, a trap) and
        the count only of what the public history counts: the icon stays, the count goes."""
        self.assertEqual(ui_format._VSTATUS_TOLD, tuple(sorted(LEFT)))
        self.assertEqual(ui_format._VSTATUS_TOLD, ('disable', 'embargo', 'encore', 'healblock',
                                                   'magnetrise', 'taunt', 'telekinesis', 'yawn'))
        pkm = {'vstatus': {'confusion': 1, 'partiallytrapped': 1, 'taunt': 2, 'disable': 1, 'telekinesis': 1}}
        self.assertEqual(_texts(_pivot_tokens(pkm, foe=True)),
                         ['Confused', 'Trapped', 'Taunt 2', 'Disable 1', 'Telekinesis 1'])
        self.assertEqual(_texts(_pivot_tokens(pkm)),                    # mine: every count, as before
                         ['Confused 1', 'Trapped 1', 'Taunt 2', 'Disable 1', 'Telekinesis 1'])
        self.assertEqual(_texts(_pivot_tokens({'vstatus': {'taunt': 3}}, foe=True)), ['Taunt 3'])   # a flag told as one
        self.assertEqual(_pivot_tokens({'vstatus': {'<b>boom': 1}}, foe=True)[0][2],
                         _pivot_tokens({'vstatus': {'<b>boom': 1}})[0][2])

    def test_unknown_status_and_nothing_on_it(self):
        self.assertEqual(_texts(_pivot_tokens({})), [])
        self.assertEqual(_texts(_pivot_tokens({'status': None, 'stat_lv': {'atk': 0},
                                                'vstatus': {}})), [])
        self.assertEqual(_texts(_pivot_tokens({'status': 'dizzy'})), ['DIZZY'])

    def test_markup_is_escaped(self):
        token = _pivot_tokens({'vstatus': {'<b>boom': 1}})[0]
        self.assertIn('&lt;B&gt;', token[2])
        self.assertNotIn('<B>', token[2])


class TurnPromptTests(unittest.TestCase):
    def test_wording_by_phase(self):
        self.assertEqual(_turn_prompt('move', False), ('action', 'Choose a move or switch'))
        self.assertEqual(_turn_prompt('switch', True), ('action', 'Choose a Pokémon to send out'))
        self.assertEqual(_turn_prompt('matchmaking', True), ('waiting', 'Waiting for a match…'))
        self.assertEqual(_turn_prompt('won', False), ('won', 'Victory!'))
        self.assertEqual(_turn_prompt('lost', False), ('lost', 'You lost the battle'))
        self.assertEqual(_turn_prompt('over', False), ('ended', 'Battle over'))
        self.assertEqual(_turn_prompt('ended', False), ('ended', 'Battle ended'))
        self.assertEqual(_turn_prompt('replay', False, 7), ('replay', 'Replay · Round 7'))
        self.assertEqual(_turn_prompt('replay_done', False), ('replay', 'Replay finished'))
        self.assertEqual(_turn_prompt('idle', False), ('idle', ''))

    def test_waiting_differs_online_and_offline(self):
        self.assertEqual(_turn_prompt('waiting', True), ('waiting', 'Waiting for the opponent…'))
        self.assertEqual(_turn_prompt('waiting', False), ('waiting', 'Resolving turn…'))


class TokenLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # A child widget, like the labels on the field.  A parentless QLabel would be
        # a top-level window, whose x()/y() include the window frame.
        self.host = QWidget()

    def _pill(self, anchor_x, max_w, right_limit):
        label = QLabel(self.host)
        label.setObjectName('PkmBadges')
        label.setGeometry(anchor_x, 18, max_w, 18)
        label._anchor_x, label._max_w, label._right_limit = anchor_x, max_w, right_limit
        return label

    def test_pill_hugs_its_text_and_hides_when_empty(self):
        label = self._pill(90, 250, None)
        client_ui._set_tokens_label(label, [], snug=True)
        self.assertTrue(label.isHidden())
        client_ui._set_tokens_label(label, [_plain('PAR', 'Paralyzed')], snug=True)
        self.assertFalse(label.isHidden())
        self.assertLess(label.width(), 80)        # shrunk to its one short token
        self.assertEqual(label.x(), 86)           # the row of tags begins at the anchor's edge
        self.assertEqual(label.toolTip(), 'Paralyzed')

    def test_each_tag_sits_on_its_own_ground_and_nothing_is_round_the_row(self):
        """A row of tags (the badges of a Pokémon on the field) is not one grey pill round its tokens: each
        is on a ground of its own -- a status condition in its colour, the rest on a dark tag -- and the label
        itself is bare.  What does not fit is elided on one dark pill, the one case with a ground round it."""
        burnt = ('BRN', 'Burned', '<span style="background-color:#ff8a5c; color:#2a1200; font-weight:700;">&nbsp;BRN&nbsp;</span>')
        boost = _plain('Atk ↑2', 'Atk +2')
        label = self._pill(90, 250, None)
        client_ui._set_tokens_label(label, [burnt, boost], snug=True)
        tag = '<span style="background-color:%s;">&nbsp;%s&nbsp;</span>'
        self.assertEqual(label.text(), burnt[2] + '&nbsp;&nbsp;' + tag % (ui_format._TAG_GROUND, boost[2]))
        self.assertEqual(label.toolTip(), 'Burned\nAtk +2')
        self.assertFalse(bool(label.property('wrapped')))                 # bare
        self.assertEqual((label.x(), label.width()), (86, 166))
        # the style sheet: the label's own ground and padding are for what was elided only
        qss = ui_styles._main_window_stylesheet()
        bare = re.search(r'QLabel#PkmBadges \{(.*?)\}', qss, re.S).group(1)
        self.assertRegex(bare, r'background-color: transparent;')
        self.assertRegex(bare, r'border: none;')
        self.assertRegex(bare, r'padding: 0px;')
        pill = re.search(r'QLabel#PkmBadges\[wrapped="true"\] \{(.*?)\}', qss, re.S).group(1)
        self.assertRegex(pill, r'background-color: rgba\(10, 12, 22, 0\.62\);')
        self.assertRegex(pill, r'padding: 0px 6px;')
        client_ui._set_tokens_label(label, [_plain('Toxic Spikes ×2') for _ in range(12)], snug=True)
        self.assertTrue(bool(label.property('wrapped')))                   # elided: the one dark pill
        self.assertEqual((label.x(), label.width()), (90, 240))
        self.assertIn('…', label.text())
        self.assertEqual(label.text().count('<span'), 1)                   # its text has no tag of its own
        self.assertNotIn('background-color', label.text())

    def test_wide_pill_never_passes_its_limit(self):
        label = self._pill(90, 250, None)
        many = [_plain('Toxic Spikes ×2') for _ in range(12)]
        client_ui._set_tokens_label(label, many, snug=True)
        self.assertLessEqual(label.width(), 250)
        self.assertEqual(label.x(), 90)
        # the line was elided, the tooltip keeps every token
        self.assertIn('…', label.text())
        self.assertEqual(label.toolTip().count('\n'), 11)

    def test_foe_pill_grows_left_instead_of_over_the_vignette(self):
        label = self._pill(350, 224, 518)
        client_ui._set_tokens_label(label, [_plain('PAR')], snug=True)
        self.assertEqual(label.x(), 346)         # short row of tags sits right above the name
        client_ui._set_tokens_label(label, [_plain('Spikes ×2') for _ in range(8)], snug=True)
        self.assertLess(label.x(), 350)          # no room in the 168px to the right
        self.assertLessEqual(label.x() + label.width(), 518)
        self.assertGreaterEqual(label.x(), 518 - 224)

    def test_row_falls_back_to_elided_text_when_too_long(self):
        label = QLabel(self.host)
        label.setGeometry(0, 0, 200, 22)
        client_ui._set_tokens_label(label, [_plain('Light Screen 8') for _ in range(10)])
        self.assertIn('…', label.text())
        self.assertNotIn('font-weight', label.text())
        self.assertEqual(label.toolTip().count('\n'), 9)

    def test_coloured_text_never_runs_past_its_label(self):
        # Tokens are drawn semi-bold, which is wider than the label's own font: the
        # check that decides between coloured text and the elided fallback has to
        # measure them the way they are drawn, for every length up to the cutoff.
        row = QLabel(self.host)
        row.setGeometry(0, 0, 432, 22)
        for n in range(1, 16):
            tokens = [_plain('Spikes ×2') for _ in range(n)]
            for label, snug in ((self._pill(90, 250, None), True), (row, False)):
                client_ui._set_tokens_label(label, tokens, snug=snug)
                if 'font-weight' not in label.text():
                    continue                        # already the elided fallback
                doc = QTextDocument()
                doc.setDefaultFont(label.font())
                doc.setHtml(label.text())
                self.assertLessEqual(
                    doc.idealWidth() + 12, label.width(),
                    '%d tokens, snug=%s: %r' % (n, snug, label.text()[:60]))


_ANIMATION_TMP = tempfile.TemporaryDirectory()        # the animation settings of the windows made with ``animated``
_ANIMATION_MADE = itertools.count()


def _offline_ui(animated=None):
    """A window against the computer, its set-up accepted at once.  ``animated``: whether its battle is animated, said by a
    settings file of the test's (``None``: whatever the machine's settings say).  With the animations on, the tags of the
    player's Pokémon stand right over it, as wide as its name tag (150), and what does not fit is elided on one pill; off, the
    row may be 250 wide (ui/fx_plan.py ANCHORS)."""
    with patch.object(client_ui, 'TeamSelectionDialog', _StubTeamDialog):
        if animated is None:
            return _make_ui(online=False)
        settings = QSettings(os.path.join(_ANIMATION_TMP.name, 'animation_%d.ini' % next(_ANIMATION_MADE)), QSettings.IniFormat)
        settings.setValue('on', animated)
        with patch.object(fx_player, 'QSettings', lambda *args: settings):
            return _make_ui(online=False)


class StatusWidgetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_update_shows_conditions_badges_and_prompt(self):
        ui = _offline_ui(animated=False)              # the tags have room for all three here (the animated window: the test after)
        st = _state()
        st['env']['weather'] = {'name': 'RainDance', 'remain': 3}
        st['env']['sidecond'][1] = {'stealthrock': 1, 'spikes': 2}   # my side (seat 1)
        st['env']['sidecond'][0] = {'reflect': 4}                    # the foe's side (seat 0)
        me = st['my_team']['pkms'][0]
        me['status'], me['stat_lv']['atk'], me['vstatus']['confusion'] = 'brn', 2, 2
        st['foe_team']['pkms'][0]['status'] = 'par'
        foe = st['foe_team']['pkms'][0]
        foe['vstatus'].update(confusion=1, taunt=2)          # told as the information contract tells: a flag, a count

        ui.update(st, Signal.Move)

        self.assertIn('Rain 3', ui.cond_field.text())
        self.assertIn('Stealth Rock', ui.cond_my.text())
        self.assertIn('Spikes ×2', ui.cond_my.text())
        self.assertNotIn('Reflect', ui.cond_my.text())
        self.assertIn('Reflect 4', ui.cond_foe.text())
        self.assertNotIn('Stealth Rock', ui.cond_foe.text())
        self.assertEqual(ui.cond_my.toolTip(), 'Stealth Rock\nSpikes: 2 layers')

        self.assertFalse(ui.myPivotBadges.isHidden())
        self.assertIn('BRN', ui.myPivotBadges.text())
        self.assertIn('Atk ↑2', ui.myPivotBadges.text())
        self.assertIn('Confused 2', ui.myPivotBadges.text())
        self.assertIn('PAR', ui.foePivotBadges.text())
        self.assertIn('Taunt 2', ui.foePivotBadges.text())
        self.assertIn('Confused', ui.foePivotBadges.text())           # the icon stays ...
        self.assertNotIn('Confused 1', ui.foePivotBadges.text())      # ... and the count it is not told goes
        self.assertIn('Confused', ui.foePivotBadges.toolTip().split('\n'))
        self.assertNotIn('Confused: 1 turns left', ui.foePivotBadges.toolTip().split('\n'))

        # the round badge's hover repeats the field row
        self.assertEqual(ui.round_label.toolTip(), 'Rain: 3 turns left')
        self.assertFalse(ui.prompt_label.isHidden())
        self.assertEqual(ui.prompt_label.text(), 'Choose a move or switch')

    def test_conditions_follow_the_local_seat(self):
        ui = _make_ui()
        st = _state(my_pid=0)                 # the local player sits at seat 0 this time
        st['env']['sidecond'][0] = {'spikes': 3}
        st['env']['sidecond'][1] = {'lightscreen': 5}
        ui.update(st, Signal.Move)
        self.assertIn('Spikes ×3', ui.cond_my.text())
        self.assertIn('Light Screen 5', ui.cond_foe.text())

    def test_old_state_without_conditions_shows_dashes(self):
        ui = _make_ui()
        st = _state()
        del st['env']['sidecond'], st['env']['slotcond'], st['env']['pseudo_weather']
        ui.update(st, Signal.Move)
        for row in (ui.cond_field, ui.cond_my, ui.cond_foe):
            self.assertEqual(row.text(), ui_format._COND_EMPTY_HTML)
            self.assertEqual(row.toolTip(), '')

    def test_switch_phase_prompt_and_waiting_after_the_choice(self):
        ui = _offline_ui()
        ui.update(_state(), Signal.Switch)
        self.assertEqual(ui.prompt_label.text(), 'Choose a Pokémon to send out')
        self.assertTrue(all(not m.isEnabled() for m in ui.moves))
        self.assertTrue(ui.pkm_switch[1].isEnabled())
        self.assertFalse(ui.pkm_switch[0].isEnabled())      # the one on the field

        ui.send_action(ActionType.Switch, 1)
        self.assertEqual(ui.prompt_label.text(), 'Resolving turn…')
        self.assertIsNone(ui.action_required)
        self.assertTrue(all(not b.isEnabled() for b in ui.moves + ui.pkm_switch))

    def test_online_waiting_wording(self):
        ui = _make_ui(online=True)
        ui.flush_ui()
        self.assertEqual(ui.prompt_label.text(), 'Waiting for a match…')
        ui.update(_state(), Signal.Move)
        ui.send_action(ActionType.Common, 0)
        self.assertEqual(ui.prompt_label.text(), 'Waiting for the opponent…')

    def test_result_prompt_names_the_side_that_lost(self):
        ui = _offline_ui()
        ui.update(_state(loser='Satoshi'), None)
        self.assertEqual(ui.prompt_label.text(), 'Victory!')
        # the End message that follows a finished battle changes nothing
        ui.update(_state(loser='Satoshi'), Signal.End)
        self.assertEqual(ui.prompt_label.text(), 'Victory!')
        self.assertFalse(ui._battle_aborted)
        self.assertFalse(ui.surrender_button.isEnabled())

        ui.flush_ui()
        ui.update(_state(loser='BJK'), None)
        self.assertEqual(ui.prompt_label.text(), 'You lost the battle')

        ui.flush_ui()
        ui.client.my_name = None              # cannot tell whose name that is
        ui.update(_state(loser='Satoshi'), None)
        self.assertEqual(ui.prompt_label.text(), 'Battle over')

    def test_end_without_a_result_locks_the_inputs(self):
        ui = _offline_ui()
        ui.update(_state(), Signal.Move)
        self.assertTrue(any(m.isEnabled() for m in ui.moves))
        ui.update(_state(), Signal.End)       # the battle was stopped, nobody lost
        self.assertEqual(ui.prompt_label.text(), 'Battle ended')
        self.assertTrue(ui._battle_aborted)
        self.assertFalse(ui._battle_over)
        self.assertTrue(all(not m.isEnabled() for m in ui.moves))
        self.assertTrue(all(not b.isEnabled() for b in ui.pkm_switch))
        self.assertFalse(ui.surrender_button.isEnabled())
        self.assertTrue(ui.rematch_button.isEnabled())

    def test_badges_follow_the_pokemon_on_the_field(self):
        ui = _make_ui()
        st = _state()
        st['my_team']['pkms'][0]['status'] = 'tox'
        ui.update(st, Signal.Move)
        self.assertIn('TOX', ui.myPivotBadges.text())
        st['my_team']['pivot'] = 1             # a switch: the newcomer has nothing on it
        ui.update(st, Signal.Move)
        self.assertTrue(ui.myPivotBadges.isHidden())
        st['foe_team']['pivot'] = -1           # fainted, replacement not chosen yet
        ui.update(st, Signal.Switch)
        self.assertTrue(ui.foePivotBadges.isHidden())

    def test_the_badges_are_tags_on_their_own_ground_with_nothing_round_the_row(self):
        """What is on each Pokémon on the field, as tags: the status condition on its own colour, the stat
        stage on a dark tag; no pill round the two (TokenLabelTests says the same of the label alone)."""
        ui = _offline_ui(animated=False)              # three tags: the row has room off (the animated window: the next test)
        st = _state()
        me = st['my_team']['pkms'][0]
        me['status'], me['stat_lv']['atk'], me['vstatus']['confusion'] = 'brn', 2, 2
        st['foe_team']['pkms'][0]['status'] = 'psn'
        ui.update(st, Signal.Move)
        self.assertEqual(ui.myPivotBadges.text(), ui_format._tokens_html(ui_format._pivot_tokens(me), tagged=True))
        self.assertEqual(ui.foePivotBadges.text(), ui_format._tokens_html(ui_format._pivot_tokens(st['foe_team']['pkms'][0]), tagged=True))
        self.assertTrue(ui.myPivotBadges.text().startswith(
            '<span style="background-color:#ff8a5c; color:#2a1200; font-weight:700;">&nbsp;BRN&nbsp;</span>'))
        self.assertIn('background-color:%s;">&nbsp;<span style="color:#ff9494; font-weight:600;">Atk ↑2</span>&nbsp;</span>'
                      % ui_format._TAG_GROUND, ui.myPivotBadges.text())
        self.assertEqual(ui.foePivotBadges.text(),
                         '<span style="background-color:#c88cff; color:#1d0a33; font-weight:700;">&nbsp;PSN&nbsp;</span>')
        self.assertEqual((bool(ui.myPivotBadges.property('wrapped')), bool(ui.foePivotBadges.property('wrapped'))), (False, False))

    def test_with_the_animations_on_a_long_row_of_the_player_s_tags_is_elided_on_one_pill(self):
        """While the battle is animated the tags of the player's Pokémon stand right over it, as wide as its name tag (150; the
        page's battle.js _anchors): what does not fit is elided on one dark pill, and the tooltip keeps all.  The other side's
        row ends 6 before the three buttons of the animations (458)."""
        ui = _offline_ui(animated=True)
        self.assertTrue(ui.fx.on)
        st = _state()
        me = st['my_team']['pkms'][0]
        me['status'], me['stat_lv']['atk'], me['stat_lv']['def'] = 'brn', 2, 1
        me['vstatus'].update(confusion=2, taunt=2)
        st['foe_team']['pkms'][0]['status'] = 'psn'
        ui.update(st, Signal.Move)
        row, other = ui.myPivotBadges, ui.foePivotBadges
        self.assertEqual((row._anchor_x, row._max_w, row._right_limit, other._anchor_x, other._max_w, other._right_limit),
                         (72, 150, 222, 354, 150, 458))
        self.assertEqual((bool(row.property('wrapped')), row.isHidden()), (True, False))   # six tags: no room for them as tags
        self.assertEqual(row.toolTip().split('\n'), ui_format._tokens_tip(ui_format._pivot_tokens(me)).split('\n'))
        self.assertLessEqual(row.geometry().right(), 222)
        self.assertGreaterEqual(row.x(), 72)
        self.assertEqual((bool(other.property('wrapped')), other.text()),
                         (False, '<span style="background-color:#c88cff; color:#1d0a33; font-weight:700;">&nbsp;PSN&nbsp;</span>'))
        self.assertLessEqual(other.geometry().right(), 458)

    def test_replay_prompt_then_back_to_the_live_state(self):
        ui = _make_ui()
        st = _state()
        ui._replay_snapshots = [{'state': st, 'log': '', 'action_required': None}] * 2
        ui._begin_replay()
        self.assertEqual(ui.prompt_label.text(), 'Replay · Round 3')
        ui._replay_user_stop()
        self.assertEqual(ui.prompt_label.text(), 'Replay finished')
        ui.update(st, Signal.Move)             # the next live update takes over again
        self.assertEqual(ui.prompt_label.text(), 'Choose a move or switch')

    def test_flush_clears_the_status_widgets(self):
        ui = _offline_ui()
        st = _state(loser='Satoshi')
        st['env']['weather'] = {'name': 'hail', 'remain': 5}
        st['my_team']['pkms'][0]['status'] = 'psn'
        ui.update(st, None)
        ui.flush_ui()
        self.assertTrue(ui.prompt_label.isHidden())
        self.assertEqual(ui.round_label.toolTip(), '')
        self.assertTrue(ui.myPivotBadges.isHidden())
        self.assertTrue(ui.foePivotBadges.isHidden())
        for row in (ui.cond_field, ui.cond_my, ui.cond_foe):
            self.assertEqual(row.text(), ui_format._COND_EMPTY_HTML)
            self.assertEqual(row.toolTip(), '')
        self.assertFalse(ui._battle_over)
        self.assertIsNone(ui.action_required)

    def test_prompt_wording_fits_its_label(self):
        ui = _make_ui(online=True)
        st = _state()

        def assert_fits():
            fm = QFontMetrics(ui.prompt_label.font())
            self.assertLessEqual(
                fm.boundingRect(ui.prompt_label.text()).width() + 22, ui.prompt_label.width(),
                ui.prompt_label.text())

        ui.update(st, Signal.Move)
        assert_fits()
        ui.update(st, Signal.Switch)
        assert_fits()
        ui.send_action(ActionType.Common, 0)
        assert_fits()
        ui.update(_state(loser='BJK'), None)
        assert_fits()
        ui.update(_state(loser='Satoshi'), None)
        assert_fits()
        ui.flush_ui()
        assert_fits()
        ui.update(st, Signal.End)
        assert_fits()


class MyPlayerNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_local_seat_name_and_online_username(self):
        from app.desktop import Client

        class Seat(object):
            def __init__(self, name):
                self.name = name

        class FakeGame(object):
            def __init__(self, names):
                self.players = [Seat(n) for n in names]

        local = Client(1)
        local.game = FakeGame(['Satoshi', 'BJK'])
        self.assertEqual(local.my_player_name(), 'BJK')

        online = Client(0)                     # online there is no local game
        online.username = 'alice'
        self.assertEqual(online.my_player_name(), 'alice')

        self.assertIsNone(Client(0).my_player_name())      # nothing known yet
        stray = Client(5)                                  # seat index out of range
        stray.game = FakeGame(['Satoshi', 'BJK'])
        self.assertIsNone(stray.my_player_name())


if __name__ == '__main__':
    unittest.main()


class WhereTheFormattingLivesTests(unittest.TestCase):
    """Since batch 4f-1 of the refactor (2026-12-09) what the window says is computed in ``ui/format.py``, which
    needs no Qt, and its styles are in ``ui/styles.py``; the window (``ui/battle_window.py``) imports both and keeps
    no copy of its own."""

    @staticmethod
    def _defined_at_top_level(module):
        names = set()
        for node in ast.parse(inspect.getsource(module)).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                names.update(target.id for target in node.targets if isinstance(target, ast.Name))
        return names

    def test_the_half_that_computes_words_imports_and_works_where_pyqt5_is_not_importable(self):
        """A process in which ``import PyQt5`` fails (the Python of a server, a machine without the Qt of the
        window): ``ui/format.py`` is imported and answers."""
        code = (
            "import sys\n"
            "for name in list(sys.modules):\n"
            "    assert not name.startswith('PyQt5')\n"
            "sys.modules['PyQt5'] = None                  # import PyQt5 raises ImportError from here on\n"
            "import ui.format as fmt\n"
            "tokens = fmt._pivot_tokens({'status': 'tox', 'stat_lv': {'atk': 2}})\n"
            "field = fmt._field_tokens({'weather': {'name': 'RainDance', 'remain': 3}})\n"
            "print(fmt._turn_prompt('move', False)[1], '|', tokens[0][0], tokens[1][0], '|', field[0][0])\n"
        )
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        done = subprocess.run([sys.executable, '-Wignore', '-c', code], cwd=root, capture_output=True, text=True, timeout=300)
        self.assertEqual((done.returncode, done.stdout.strip(), done.stderr.strip()),
                         (0, 'Choose a move or switch | TOX Atk ↑2 | Rain 3', ''))

    def test_the_window_defines_none_of_it_and_what_it_uses_is_the_one_copy(self):
        """Nothing of the two modules is defined a second time in the window, and a name of them the window has is
        the very function or table of the module (not a copy made when the file was split)."""
        window = self._defined_at_top_level(client_ui)
        for module in (ui_format, ui_styles):
            held = self._defined_at_top_level(module)
            self.assertTrue(held, module.__name__)
            self.assertEqual(sorted(held & window), [], 'defined in the window as well: ' + module.__name__)
            for name in sorted(held):
                if hasattr(client_ui, name):
                    self.assertIs(getattr(client_ui, name), getattr(module, name), name)
        self.assertFalse(hasattr(client_ui.Client_UI, 'pkm_to_tip'), 'the hover text is a function of ui/format.py now')

    def test_the_styles_take_their_two_helpers_from_the_formatting_and_make_no_copy(self):
        """``ui/styles.py`` builds on ``ui/format.py`` (the looks of the turn prompt): what it has of it is the
        module's own, and it defines none of it."""
        shared = self._defined_at_top_level(ui_format) & self._defined_at_top_level(ui_styles)
        self.assertEqual(sorted(shared), [])
        for name in ('_PROMPT_LOOKS',):
            self.assertIs(getattr(ui_styles, name), getattr(ui_format, name), name)
