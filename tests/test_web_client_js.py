# -*- coding: utf-8 -*-
"""Tests of the page's pure scripts (``web/pbe.js``, ``web/format.js``) against the Python
they port, of the page's own consistency, and of what its client hands its window.

``format.js`` is what the formatting half of ``main/client_ui.py`` is for the desktop
window (``_pivot_tokens``, ``_field_tokens``, ``_side_tokens``, ``_turn_prompt``,
``pkm_to_tip``, ``move_to_tip``), and ``pbe.js`` holds what Python's ``round()``, ``repr()``
and ``str.title()`` do.  The scripts are run with node on the same inputs as Python and the
outputs have to be equal.  With PyQt5 the eliding of a name is compared with
``QFontMetrics.elidedText`` as well, and the point sizes with what Qt makes of them,
and the measurements of a text are checked on their own with a stand-in for the canvas.
``net.js`` (the client) is run with a WebSocket that is open at once, to see that a state,
a status line and a line of the server reach the window, and the team of the setup dialog
(``PBE.TeamChoice``) is written as ``main.team_selection.TeamChoice`` writes it.

The page's scripts are classic scripts on one global (ES2017, no modules, no build step):
they are concatenated for node.  The server side is ``tests/test_web_server.py``.

node has to be on the PATH for the script tests, and PyQt5 for the Qt ones; what is missing
is skipped.  ``node --check`` and the look at ``index.html`` need nothing.
"""
import json
import os
import random
import re
import shutil
import subprocess
import unittest

# the cases that compare with Qt make a QApplication offscreen, as the tests of the desktop
# window do
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
SCRIPTS = ('pbe.js', 'format.js', 'battle.js', 'dialogs.js', 'net.js', 'app.js')


def _node():
    return shutil.which('node')


def _read(name):
    with open(os.path.join(WEB, name), encoding='utf-8') as f:
        return f.read()


def _run(input, body, setup=''):
    """What `body` prints, run after pbe.js and format.js in node with INPUT and U, F bound."""
    program = _read('pbe.js') + '\n' + _read('format.js') + '\n'
    program += 'var PBE = globalThis.PBE, U = PBE.util, F = PBE.format;\n'
    program += setup + '\n'
    program += 'var INPUT = ' + json.dumps(input) + ';\n' + body + '\n'
    result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, encoding='utf-8')
    if result.returncode != 0:
        raise AssertionError('node failed:\n' + result.stderr[-2000:])
    return json.loads(result.stdout)


def _py_tokens(tokens):
    return [[text, tip, html] for text, tip, html in tokens]


class PageFilesTests(unittest.TestCase):
    """The page is whole: its scripts parse, and every element a script looks up is there."""

    def test_every_script_parses(self):
        if _node() is None:
            self.skipTest('node is not on the PATH')
        for name in SCRIPTS:
            result = subprocess.run([_node(), '--check', os.path.join(WEB, name)],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual(result.returncode, 0, '%s: %s' % (name, result.stderr.decode('utf-8', 'replace')))

    def test_the_page_loads_every_script_and_no_other(self):
        html = _read('index.html')
        loaded = re.findall(r'<script src="([^"]+)"', html)
        self.assertEqual(sorted(loaded), sorted(SCRIPTS))
        self.assertEqual(loaded[:2], ['pbe.js', 'format.js'])    # the others need PBE.util
        for name in loaded + ['client.css', 'dialogs.css']:
            self.assertTrue(os.path.isfile(os.path.join(WEB, name)), name)
        self.assertEqual(re.findall(r'<link[^>]+href="([^"]+)"', html).count('client.css'), 1)
        self.assertEqual(re.findall(r'<link[^>]+href="([^"]+)"', html).count('dialogs.css'), 1)

    def test_every_element_the_scripts_look_up_is_in_the_page(self):
        html = _read('index.html')
        ids = set(re.findall(r'\bid="([^"]+)"', html))
        self.assertEqual(len(ids), len(re.findall(r'\bid="([^"]+)"', html)), 'an id is used twice')
        for name in ('battle.js', 'dialogs.js', 'app.js', 'net.js'):
            for word in re.findall(r"byId\('([A-Za-z0-9_.-]+)'\)", _read(name)):
                self.assertIn(word, ids, '%s looks up #%s' % (name, word))
        # the window is built in the page, not by a script: the ids of the battle window
        for needed in ('window', 'stage', 'menu', 'log', 'log_view', 'myPivotHP', 'foePivotHP',
                       'move_0', 'move_3', 'pkm_switch_0', 'pkm_switch_5', 'mega', 'z_move',
                       'cond_field', 'cond_foe', 'prompt_label', 'round_label', 'tooltip',
                       'modal-root', 'replay_button', 'load_replay_button'):
            self.assertIn(needed, ids)
        # an element the scripts show and hide starts hidden where the client's starts hidden
        self.assertRegex(html, r'<div id="stage" class="hidden">')
        self.assertRegex(html, r'<div id="prompt_label" class="turn-prompt hidden">')

    def test_the_style_sheets_use_the_rounded_point_sizes(self):
        css = _read('client.css')
        self.assertIsNone(re.search(r'\dpt\b', css + _read('dialogs.css')),
                          'a size in points: the page sizes fonts as Qt does, in --pt-N')
        for pt in (7, 8, 9, 10, 11, 12, 13, 15, 16):
            self.assertIn('--pt-%d:' % pt, css)
        for used in set(re.findall(r'var\(--pt-(\d+)\)', css + _read('dialogs.css'))):
            self.assertIn('--pt-%s:' % used, css)


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class NumberTests(unittest.TestCase):
    """pbe.js writes numbers as Python writes them: the HP percentage, the stats in a tooltip."""

    def test_round_on_the_exact_value_of_the_double(self):
        values = [3.125, 2.675, 16.825, 0.125, 1.005, 2.5, 3.5, 4.5, -2.5, 0.5, 1.5, 33.335, 99.995,
                  0.045, 5 / 160 * 100, 1 / 3, 2 / 3, 100.0, 14.0, 66.665, 66.675, 1e-9, 123456.785,
                  0.1 + 0.2, 1e-13, 7.045, 8.005, 1.115, 1.125, 1.135, 1.145, 1.155, 1e16 + 2.0,
                  1e17 + 2.0, 2.0 ** 52 + 0.5, 4503599627370497.0 / 2, 0.0, -0.0, -1.005, -2.675]
        got = _run({'values': values},
                   "process.stdout.write(JSON.stringify(INPUT.values.map(function (v) {"
                   "return [U.pyRound(v, 2), U.pyRound(v, 0), U.pyRound(v, 5), U.pyRound(v, 1), U.pyRoundInt(v)];})));")
        for value, row in zip(values, got):
            self.assertEqual(row, [round(value, 2), round(value, 0), round(value, 5), round(value, 1),
                                   int(round(value))], repr(value))

    def test_the_rounded_percentage_as_a_string(self):
        cases = [(1.0, '100.0'), (0.14, '14.0'), (0.1682, '16.82'), (5 / 160, '3.12'), (0.00004, '0.0'),
                 (1 / 3, '33.33'), (2 / 3, '66.67'), (0.0, '0.0'), (0.995, '99.5'), (0.9999, '99.99')]
        got = _run({'cases': [c[0] for c in cases]},
                   "process.stdout.write(JSON.stringify(INPUT.cases.map(function (v) { return U.pyRoundStr(v * 100, 2); })));")
        self.assertEqual(got, [c[1] for c in cases])
        for value, text in cases:
            self.assertEqual(str(round(value * 100, 2)), text)

    def test_float_int_and_none_are_written_as_python_writes_them(self):
        values = [0.0, -0.0, 1.0, 100.0, 16.82, 0.1, 0.5, 3.125, 1e15, 1e16, 1234567890123456.0,
                  12345678901234567.0, 1e-4, 1e-5, 0.0001, 0.00012, 1e-7, 1.23e-10, 1e21, 5e-324,
                  0.1 + 0.2, 1 / 3, 238.0, 99.99, 0.001234, 70.7, float('inf'), float('-inf'), float('nan')]
        values += [rng.uniform(-1e6, 1e6) for rng in [random.Random(11)] for _ in range(300)]
        # JSON does not tell a float from an int, so each value travels as the text of its repr
        got = _run({'values': [repr(v) for v in values]},
                   "function number(v) { return v === 'inf' ? Infinity : v === '-inf' ? -Infinity : v === 'nan' ? NaN : Number(v); }"
                   "process.stdout.write(JSON.stringify(INPUT.values.map(function (v) { return U.pyFloat(number(v)); })));")
        self.assertEqual(got, [repr(v) for v in values])
        values = [238, 0, -5, 16.82, None, True, False, 'Kyurem', '', 1e-7]
        got = _run({'values': values},
                   "process.stdout.write(JSON.stringify(INPUT.values.map(function (v) { return U.pyStr(v); })));")
        self.assertEqual(got, [str(v) for v in values])
        # a whole number is written without ".0": the engine sends the stats of a Pokémon as ints
        got = _run({}, "process.stdout.write(JSON.stringify([U.pyStr(1), U.pyStr(340), U.pyStr(100.0)]));")
        self.assertEqual(got, ['1', '340', '100'])

    def test_title(self):
        words = ['jean-luc picard', "o'neill", '3a test', 'hello world', 'ELAN VITAL', 'foo_bar',
                 'mR. mime', 'a1 b2', 'x', 'futurecard', 'lucky chant', 'a-b-c', 'abc2def', '']
        got = _run({'words': words},
                   "process.stdout.write(JSON.stringify(INPUT.words.map(function (w) { return U.pyTitle(w); })));")
        self.assertEqual(got, [w.title() for w in words])

    def test_html_escape_leaves_quotes(self):
        text = 'a & b < c > d " e \' f'
        got = _run({'text': text}, "process.stdout.write(JSON.stringify(U.esc(INPUT.text)));")
        import html
        self.assertEqual(got, html.escape(text, quote=False))

    def test_point_sizes_are_whole_device_pixels_as_qt_rounds_them(self):
        """10pt is 13px on a 96-dpi screen, 14px on one of 100 dpi: QFontDatabasePrivate::load."""
        got = _run({'dpr': 1.0, 'points': [7, 7.5, 8, 8.5, 9, 9.5, 10, 11, 12, 13, 15, 16]},
                   "globalThis.devicePixelRatio = INPUT.dpr;"
                   "process.stdout.write(JSON.stringify(INPUT.points.map(function (pt) { return U.ptPx(pt); })));")
        self.assertEqual(got, [9, 10, 11, 11, 12, 13, 13, 15, 16, 17, 20, 21])
        got = _run({'dpr': 100 / 96, 'points': [7, 8, 9, 10, 11, 12, 13, 15, 16]},
                   "globalThis.devicePixelRatio = INPUT.dpr;"
                   "process.stdout.write(JSON.stringify(INPUT.points.map(function (pt) { return U.ptPx(pt) * INPUT.dpr; })));")
        self.assertEqual(got, [10, 11, 13, 14, 15, 17, 18, 21, 22])
        try:
            from PyQt5.QtGui import QFont, QFontInfo
            from PyQt5.QtWidgets import QApplication
        except ImportError:
            self.skipTest('PyQt5 is not installed')
        app = QApplication.instance() or QApplication([])
        dpi = app.primaryScreen().logicalDotsPerInch()
        points = [7, 7.5, 8, 8.5, 9, 9.5, 10, 11, 12, 13, 15, 16]
        got = _run({'dpr': dpi / 96, 'points': points},
                   "globalThis.devicePixelRatio = INPUT.dpr;"
                   "process.stdout.write(JSON.stringify(INPUT.points.map(function (pt) { return Math.round(U.ptPx(pt) * INPUT.dpr); })));")
        self.assertEqual(got, [QFontInfo(_qfont(pt)).pixelSize() for pt in points])


def _qfont(pt):
    from PyQt5.QtGui import QFont
    font = QFont()
    font.setPointSizeF(pt)
    return font


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class FormattingTests(unittest.TestCase):
    """format.js against the pure functions of main/client_ui.py on the same states."""

    @classmethod
    def setUpClass(cls):
        try:
            from tests.test_ui_status import _pkm, _state
        except ImportError:
            raise unittest.SkipTest('PyQt5 is not installed')
        from lib.const import WeatherNames, upper_stat
        cls.pkm, cls.state = staticmethod(_pkm), staticmethod(_state)
        # what /api/config hands the page (app.js); every run is a new node process
        cls.tables = 'F.configure(%s);' % json.dumps({'upperStat': dict(upper_stat),
                                                      'weatherNames': dict(WeatherNames)})

    def _run(self, input, body):
        return _run(input, body, self.tables)

    def _tokens(self, python_tokens, call):
        got = self._run({}, "process.stdout.write(JSON.stringify(%s));" % call)
        self.assertEqual(got, _py_tokens(python_tokens))

    # ---- the three rows of tokens ------------------------------------------------------

    def test_what_is_on_a_pokemon(self):
        from main.client_ui import _pivot_tokens
        cases = [
            {},
            {'status': 'brn'}, {'status': 'TOX'}, {'status': 'Par'}, {'status': 'frz'},
            {'status': 'sleep'}, {'status': ''}, {'status': None, 'status_turn': 3},
            {'stat_lv': {'atk': 2, 'def': -1, 'spa': 0, 'spd': 6, 'spe': -6, 'evasion': -1, 'accuracy': 1, 'ct': 2}},
            {'vstatus': {'confusion': 2, 'substitute': 1, 'taunt': 0, 'foo_bar': 1, 'Stockpile': 2,
                         'leechseed': 15.5, 'protect': True}},
            {'status': 'psn', 'stat_lv': {'atk': -2, 'spe': 1}, 'vstatus': {'taunt': 3, 'confusion': 1}},
            {'stat_lv': {'atk': '3', 'def': 2.7, 'spa': -2.7, 'spd': True, 'spe': 'x', 'ct': ' 4 '}},
            {'stat_lv': None, 'vstatus': None},
            {'vstatus': {'confusion': '2'}},
        ]
        pkms = [self.pkm('Pikachu', 1, **case) for case in cases]
        pkms.append(dict(pkms[0], name='<b> & co', status='<i>psn</i>'))
        got = self._run({'pkms': pkms}, "var three = function (t) { return [t.text, t.tip, t.html]; };"
                                 "process.stdout.write(JSON.stringify(INPUT.pkms.map(function (p) { return F.pivotTokens(p).map(three); })));")
        for pkm, row in zip(pkms, got):
            self.assertEqual(row, _py_tokens(_pivot_tokens(pkm)), pkm.get('name'))

    def test_what_is_on_the_field(self):
        from main.client_ui import _field_tokens
        envs = [
            {},
            {'weather': {'name': None, 'remain': 0}},
            {'weather': {'name': 'RainDance', 'remain': 5}},
            {'weather': {'name': 'sandstorm', 'remain': 0}},
            {'weather': {'name': 'grassyterrain', 'remain': '3'}, 'terrain': {'name': 'PsychicTerrain', 'remain': 2}},
            {'terrain': {'name': 'nosuchthing', 'remain': 4}},
            {'pseudo_weather': {'trickroom': 3, 'gravity': 0, 'magicroom': '2', 'someother': 1.5}},
            {'weather': {'name': 'hail', 'remain': 7}, 'terrain': {'name': 'mistyterrain', 'remain': 1},
             'pseudo_weather': {'fairylock': 2}},
            {'weather': None, 'terrain': None, 'pseudo_weather': None},
            {'weather': {'name': 'Hail'}},
        ]
        envs.append({'pseudo_weather': {'<script>': 1}})
        got = self._run({'envs': envs}, "var three = function (t) { return [t.text, t.tip, t.html]; };"
                                 "process.stdout.write(JSON.stringify(INPUT.envs.map(function (e) { return F.fieldTokens(e).map(three); })));")
        for env, row in zip(envs, got):
            self.assertEqual(row, _py_tokens(_field_tokens(env)), env)
        self.assertEqual(self._run({}, "process.stdout.write(JSON.stringify(F.fieldTokens(null)));"), [])

    def test_what_is_on_a_side(self):
        from main.client_ui import _side_tokens
        sides = [
            ({}, {}),
            ({'spikes': 2, 'stealthrock': 1, 'toxicspikes': 1, 'stickyweb': 0}, {}),
            ({'reflect': 5, 'lightscreen': 8, 'auroraveil': '3', 'safeguard': 2, 'mist': 1}, None),
            ({'tailwind': 3, 'luckychant': 4, 'quickguard': 1, 'wideguard': 1, 'matblock': 0, 'craftyshield': True}, {}),
            ({'futurecard': 1, 'spikes': 3, 'wish': 2}, {'wish': {'turn': 2}}),
            ({'unknownthing': 0, 'other': '5'}, {'wish': {'turn': 0}, 'otherslot': {'hp': 12}, 'lit': 'x'}),
            ({'spikes': 2.9}, {}),
        ]
        got = self._run({'sides': [[s, c] for s, c in sides]},
                   "var three = function (t) { return [t.text, t.tip, t.html]; };"
                   "process.stdout.write(JSON.stringify(INPUT.sides.map(function (p) { return F.sideTokens(p[0], p[1]).map(three); })));")
        for (sidecond, slotcond), row in zip(sides, got):
            self.assertEqual(row, _py_tokens(_side_tokens(sidecond, slotcond)), sidecond)

    def test_the_empty_marker_and_the_html_of_a_row(self):
        from main import client_ui
        from lib.const import WeatherNames
        self.assertEqual(self._run({}, "process.stdout.write(JSON.stringify(F.COND_EMPTY_HTML));"), client_ui._COND_EMPTY_HTML)
        env = {'weather': {'name': 'RainDance', 'remain': 4},
               'sidecond': [{'spikes': 2, 'reflect': 3}, {'stealthrock': 1}], 'slotcond': [{'wish': {'turn': 1}}, {}]}
        tokens = [client_ui._field_tokens(env),
                  client_ui._side_tokens(env['sidecond'][0], env['slotcond'][0]),
                  client_ui._pivot_tokens(self.pkm('Pikachu', 1, status='tox', stat_lv={'atk': 1}))]
        got = self._run({'tokens': [_py_tokens(t) for t in tokens]},
                   "process.stdout.write(JSON.stringify(INPUT.tokens.map(function (rows) {"
                   "var t = rows.map(function (r) { return {text: r[0], tip: r[1], html: r[2]}; });"
                   "return [F.tokensHtml(t), F.tokensTip(t)]; })));")
        for token, row in zip(tokens, got):
            self.assertEqual(row, [client_ui._tokens_html(token), client_ui._tokens_tip(token)])

    # ---- the prompt, the name tag, the tooltips -----------------------------------------

    def test_the_turn_prompt(self):
        from main.client_ui import _turn_prompt
        phases = ['move', 'switch', 'waiting', 'matchmaking', 'won', 'lost', 'over', 'ended', 'replay',
                  'replay_done', 'idle', 'nonsense', None]
        cases = [[p, o, r] for p in phases for o in (True, False) for r in (None, 0, 7)]
        got = self._run({'cases': cases},
                   "process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) {"
                   "var p = F.turnPrompt(c[0], c[1], c[2]); return [p.kind, p.text]; })));")
        for (phase, online, round_no), row in zip(cases, got):
            self.assertEqual(tuple(row), _turn_prompt(phase, online, round_no), (phase, online, round_no))

    def test_the_look_of_the_prompt(self):
        from main.client_ui import _PROMPT_LOOKS, _qss_turn_prompt
        got = self._run({'kinds': list(_PROMPT_LOOKS) + ['idle', 'nonsense']},
                   "process.stdout.write(JSON.stringify(INPUT.kinds.map(function (k) { return F.promptLook(k); })));")
        for kind, row in zip(list(_PROMPT_LOOKS) + ['idle', 'nonsense'], got):
            look = _PROMPT_LOOKS.get(kind, _PROMPT_LOOKS['waiting'])
            self.assertEqual(row, list(look), kind)

    def test_the_name_tag(self):
        from main.client_ui import _pivot_field_caption_parts
        pkms = [self.pkm('Pikachu', 1, gender=g, lv=lv) for g in ('M', 'F', None, '') for lv in (100, 50, 1, None, '')]
        pkms += [dict(self.pkm('Mr. Mime', 1), name=None), dict(self.pkm('X', 1), name=''), self.pkm('Nidoran-F', 1)]
        got = self._run({'pkms': pkms}, "process.stdout.write(JSON.stringify(INPUT.pkms.map(F.fieldCaptionParts)));")
        for pkm, row in zip(pkms, got):
            self.assertEqual(row, list(_pivot_field_caption_parts(pkm)))

    def test_the_hover_text_of_a_pokemon(self):
        from main.client_ui import Client_UI
        tip = Client_UI.pkm_to_tip
        own = [
            {},
            {'status': 'par', 'stat_lv': {'atk': 2, 'def': -1, 'accuracy': 1, 'evasion': -2, 'ct': 0}},
            {'vstatus': {'confusion': 1, 'substitute': 2, 'taunt': 0}, 'alive': False},
            {'ability': 'unrevealed', 'item': 'unrevealed', 'type': [None, 'Electric']},
            {'ability': None, 'item': 'Static <b>', 'type': []},
            {'moves': [{'name': 'unrevealed', 'pp': 0, 'maxpp': 0}, {'name': 'Thunderbolt', 'pp': 15, 'maxpp': 24}]},
            {'hp': 0, 'maxhp': 100, 'atk': 55.5, 'spe': 90.25},
        ]
        pkms = [self.pkm('Pikachu', 1, **case) for case in own]
        for pkm in pkms:                   # the engine sends whole stats as ints (Game.get_state)
            for key in ('atk', 'def', 'spa', 'spd', 'spe'):
                if float(pkm[key]).is_integer():
                    pkm[key] = int(pkm[key])
        foe = []
        for case in own:
            pkm = self.pkm('Raichu', 0, **case)
            del pkm['hp'], pkm['maxhp']
            pkm.update({'hp_perc': 14 / 100, 'ability': 'unrevealed', 'item': 'unrevealed',
                        'moves': [{'name': 'unrevealed', 'pp': 0, 'maxpp': 0}, {'name': 'Thunder Wave', 'pp': 56, 'maxpp': 64}]})
            foe.append(pkm)
        foe[1]['hp_perc'] = 1 / 3
        foe[2]['hp_perc'] = 5 / 160
        all_pkms = pkms + foe
        got = self._run({'pkms': all_pkms}, "process.stdout.write(JSON.stringify(INPUT.pkms.map(F.pkmToTip)));")
        for pkm, row in zip(all_pkms, got):
            self.assertEqual(row, tip(None, pkm), (pkm['name'], 'hp' in pkm))

    def test_the_hover_text_of_every_move(self):
        from main.web_server import WebServer
        rows = WebServer(game_host=None).moves()
        self.assertGreater(len(rows), 500)
        got = self._run({'rows': rows}, "var out = {}; Object.keys(INPUT.rows).forEach(function (k) { out[k] = F.moveToTip(INPUT.rows[k]); });"
                                  "process.stdout.write(JSON.stringify(out));")
        self.assertEqual(len(got), len(rows))
        for key, row in rows.items():
            s = 'Type: ' + str(row['type']) + '\n'
            s += 'Category: ' + str(row['category']) + '\n'
            if row['category'] != 'Status':
                s += 'BasePower: ' + str(row['basePower']) + '\n'
            s += 'Accuracy: ' + str(row['accuracy']) + '\n'
            if 'desc' in row:
                s += 'Desc: ' + row['desc']
            self.assertEqual(got[key], s, key)
        self.assertNotIn('desc', rows['hiddenpowerfire'])          # no description in data/moves.py
        self.assertEqual(rows['thunderbolt']['accuracy'], '100')

    # ---- small tables ----------------------------------------------------------------------

    def test_the_keys_of_moves_and_pokemon(self):
        from lib.functions import move_to_key, pkm_to_key
        words = ['Thunderbolt', 'Hidden Power Fire', 'U-turn', 'Dynamax Cannon', "King's Shield",
                 'Ultra Burst', '10,000,000 Volt Thunderbolt', 'Farfetch’d', 'Mr. Mime', 'Ho-Oh',
                 'Tapu Koko', ' Zygarde-10% ', 'Nidoran-F', 'a-b_c', '', 'Type: Null', '’’']
        got = self._run({'words': words},
                   "process.stdout.write(JSON.stringify(INPUT.words.map(function (w) { return [F.moveKey(w), F.pkmKey(w)]; })));")
        for word, row in zip(words, got):
            self.assertEqual(row, [move_to_key(word), pkm_to_key(word)], word)

    def test_the_colours(self):
        from main.client_ui import _move_btn_text_color, _qss_move_typed
        from lib.const import Color
        got = self._run({'colors': dict(Color)},
                   "process.stdout.write(JSON.stringify(INPUT.colors));")
        self.assertEqual(got, dict(Color))
        rows = list(Color.values()) + ['0,0,0', '255,255,255', '200,200,200', '154,154,154', '155,155,155',
                                       '156,156,156', '1,2,3', '300,0,0', '255,255,0', '0,255,0', '0,0,255', '100,100,100']
        got = self._run({'rows': rows}, "process.stdout.write(JSON.stringify(INPUT.rows.map(F.moveTextColor)));")
        for row, text in zip(rows, got):
            self.assertEqual(text, _move_btn_text_color(row), row)
            self.assertIn(text, _qss_move_typed(row))

    def test_hp_colours(self):
        cases = [1.0, 0.75, 0.5, 0.49999, 0.25, 0.2, 0.01, 0.0, -0.1]
        got = self._run({'cases': cases},
                   "process.stdout.write(JSON.stringify(INPUT.cases.map(function (p) { return [F.hpZoneRgb(p), F.slotHpRgb(p)]; })));")
        bars = [(0, 255, 50), (0, 255, 50), (0, 255, 50), (255, 255, 0), (255, 255, 0), (255, 0, 0), (255, 0, 0), (255, 0, 0), (255, 0, 0)]
        slots = ['83,121,28', '83,121,28', '164,161,31', '164,161,31', '255,0,0', '255,0,0', '255,0,0', '145,153,161', '145,153,161']
        self.assertEqual(got, [[list(a), b] for a, b in zip(bars, slots)])

    def test_the_round_line(self):
        from main.client_ui import _BATTLE_LOG_ROUND_LINE
        lines = ['Round 3', '\nRound 12', '  Round 3  ', 'round 3', 'Round 3 x', 'Round', 'Round 3\n', '', ' Round 3', 'Rounds 3']
        got = self._run({'lines': lines},
                   "process.stdout.write(JSON.stringify(INPUT.lines.map(function (l) { return F.BATTLE_LOG_ROUND_LINE.test(l); })));")
        self.assertEqual(got, [bool(_BATTLE_LOG_ROUND_LINE.match(line)) for line in lines])

    def test_whole_numbers(self):
        from main.client_ui import _to_int
        values = [True, False, 3, 2.7, -2.7, 0, 1.5, -0.5, '5', ' 7 ', '+3', '-4', 'abc', None, '', '3.0', '1e3', '  ', '0x10', [1]]
        got = self._run({'values': values}, "process.stdout.write(JSON.stringify(INPUT.values.map(F.toInt)));")
        for value, row in zip(values, got):
            self.assertEqual(row, _to_int(value), repr(value))


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class ElidingTests(unittest.TestCase):
    """A name that does not fit is cut where QFontMetrics.elidedText cuts it, given the same widths."""

    def test_elide_right_as_qt_does(self):
        try:
            from PyQt5.QtGui import QFont, QFontDatabase, QFontMetrics, QFontMetricsF
            from PyQt5.QtWidgets import QApplication
            from PyQt5.QtCore import Qt
        except ImportError:
            self.skipTest('PyQt5 is not installed')
        app = QApplication.instance() or QApplication([])
        font = None
        for family in ('DejaVu Sans Mono', 'Liberation Mono', 'Courier New'):
            if family in QFontDatabase().families():   # no kerning in a monospaced font: widths add up
                font = QFont(family)
                break
        font = font or QFont()
        font.setPointSizeF(10)
        fm, fmf = QFontMetrics(font), QFontMetricsF(font)
        cases = []
        for text in ('Tornadus-Therian', 'Kyurem-Black', 'Mr. Mime', 'A', '…', 'ab', 'Wi', 'Nidoran-F', 'Zygarde-Complete',
                     'Farfetch’d', 'Wishiwashi-School', 'iiiiiiiiiiii', 'WWWWWWWWWWWW', 'x' * 40, 'To Be Elided'):
            starts = [text[:k] for k in range(len(text) + 1)]
            widths = {s: fmf.horizontalAdvance(s) for s in starts + [s + '…' for s in starts]}
            cases.append({'text': text, 'widths': widths,
                          'expected': [fm.elidedText(text, Qt.ElideRight, room)
                                       for room in range(0, int(widths[text]) + 4)]})
        got = _run({'cases': cases},
                   "process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) {"
                   "var width = function (s) { return c.widths[s]; };"
                   "return c.expected.map(function (e, room) { return U.elide(c.text, room, width); }); })));")
        for case, row in zip(cases, got):
            self.assertEqual(row, case['expected'], case['text'])

    def test_what_a_text_covers_and_what_its_last_glyph_reaches_past_its_advance(self):
        # [advance, ink left of the pen, ink right of the pen] as canvas measureText() gives them
        # for Liberation Sans Bold 11px ('k', 't' and ' ' are what the last glyph measures alone;
        # W's ink reaches past its advance, t's does not)
        boxes = {' Lv.100': [39.8, -3.33, 40.13], 'W': [11.33, 0, 12], 'W.': [14.0, 0, 13.66],
                 'Atk': [17.725, 0, 18.607], 'At': [11.607, 0, 11.944], 'Atk ': [20.781, 0, 18.607],
                 'k': [6.118, 0, 7], 't': [3.663, 0, 4], ' ': [3.056, 0, 0]}
        canvas = """globalThis.document = {createElement: function () { return {getContext: function () {
  return {font: '', measureText: function (text) {
    var b = INPUT.boxes[text] || [0, 0, 0];
    if (INPUT.without_box) b = [b[0]];
    return {width: b[0], actualBoundingBoxLeft: b[1], actualBoundingBoxRight: b[2]};
  }};
}}; }};
"""
        body = ("[' Lv.100', 'W', 'W.', 'Atk', 'At', 'Atk ', 'k', ''].map(function (t) {"
                "return [U.inkWidth(t, 'font'), U.overhang(t, 'font')]; })")
        # boundingRect().width(): the ink from the first glyph, or from where the text starts
        # when that is a glyph that draws nothing; naturalTextWidth() adds the pixels the last
        # glyph's ink reaches past its advance
        self.assertEqual(_run({'boxes': boxes}, 'process.stdout.write(JSON.stringify(%s));' % body, canvas),
                         [[40, 0], [12, 1], [14, 0], [19, 1], [12, 0], [19, 0], [7, 1], [0, 0]])
        # a browser without the ink of a text: the advance, and nothing added
        self.assertEqual(_run({'boxes': boxes, 'without_box': True},
                              'process.stdout.write(JSON.stringify(%s));' % body, canvas),
                         [[40, 0], [11, 0], [14, 0], [18, 0], [12, 0], [21, 0], [6, 0], [0, 0]])


# the page's own server's address, and a WebSocket that is open at once and notes what is sent
_STUBS = r"""
var FRAMES = [], URLS = [];
PBE.config = {names: ['Satoshi', 'BJK']};
globalThis.location = {protocol: 'http:', host: '127.0.0.1:8080', pathname: '/'};
globalThis.WebSocket = function (url) {
  this.url = url;
  this.readyState = 1;
  URLS.push(url.slice(url.indexOf('/', 'ws://'.length)));     // the path, on the page's own host
};
globalThis.WebSocket.prototype.send = function (text) { FRAMES.push(text); };
"""

_WINDOW = r"""
var shown = {status: [], message: [], log: [], disconnects: 0, button: []};
var ui = {
  update_status: function (s) { shown.status.push(s); },
  update_messages: function (m) { shown.message.push(m); },
  add_log: function (msg) { shown.log.push(msg); },
  onDisconnect: function () { shown.disconnects++; },
  _on_socket_connected: function () { shown.button.push('Disconnect'); },
  _on_socket_error: function () { shown.button.push('Connect'); },
};
"""


class ClientWiringTests(unittest.TestCase):
    """What the page's client (``web/net.js``) hands its window: the states, the status lines
    and the lines of the server reach it, as ``Client_UI.__init__`` connects them in the
    desktop client (a line the server signals with '~' goes to ``update_messages``, a status
    to ``update_status``, a lost connection to ``onDisconnect``)."""

    def _run(self, body):
        program = _read('pbe.js') + '\n' + _read('net.js') + '\n' + _STUBS + _WINDOW + body + '\n'
        result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=60, encoding='utf-8')
        if result.returncode != 0:
            raise AssertionError('node failed:\n' + result.stderr[-2000:])
        return json.loads(result.stdout)

    def test_what_the_window_is_told(self):
        if _node() is None:
            self.skipTest('node is not on the PATH')
        got = self._run(r"""
var client = new PBE.Client(1);
client.set_ui(ui);
// a battle against the computer: what the server says of it, and its states
client._on_pve({kind: 'status', text: 'The battle was not started: one is already being played.'});
client._on_pve({kind: 'game', state: {round: 1}, log: 'a line', action_required: 1});
client._on_pve({kind: 'nope', text: 'nothing of the window'});
// online: connected, a line the operator sent, a rematch asked for, the line gone, one refused
client.team_wire_payload = 'PRESET|3';
client._on_online({kind: 'open'});                // "Connecting..." gave way to this
client._on_online({kind: 'text', text: 'Server goes down in a minute'});
client.request_rematch_online();
client._on_online({kind: 'closed'});
client._on_online({kind: 'error', text: 'Host not found'});
client.request_rematch_online();                // not connected: nothing is sent, nothing is said
// a battle against the computer, and a rematch of it
client.start_local_battle({to_json: function () { return {mode: 'random'}; }}, 'random', false);
client.start_local_battle(null, 'genius', true);
client.request_surrender();
process.stdout.write(JSON.stringify({shown: shown, frames: FRAMES, urls: URLS}));
""")
        shown = got['shown']
        self.assertEqual(shown['status'], [
            'The battle was not started: one is already being played.',
            'Connected to server!', 'Waiting for opponent…', 'Disconnected from server!',
            'Error: Host not found', 'New battle started.',
        ])
        self.assertEqual(shown['message'], ['~Server goes down in a minute'])
        self.assertEqual(shown['log'], [{'state': {'round': 1}, 'log': 'a line', 'action_required': 1}])
        self.assertEqual(shown['disconnects'], 1)                        # the window can connect again
        self.assertEqual(shown['button'], ['Disconnect', 'Connect'])    # the button follows the socket
        self.assertEqual([json.loads(text) for text in got['frames']], [
            {'kind': 'rematch', 'team': 'PRESET|3'},                     # Client.request_rematch_online
            {'kind': 'start', 'team': {'mode': 'random'}, 'ai_level': 'random', 'rematch': False},
            {'kind': 'start', 'team': None, 'ai_level': 'genius', 'rematch': True},
            {'kind': 'surrender'},                                        # of the local battle, not online
        ])
        self.assertEqual(got['urls'], ['/ws/online', '/ws/pve'])          # one socket for each

    def test_what_the_window_is_told_when_a_line_is_gone(self):
        if _node() is None:
            self.skipTest('node is not on the PATH')
        got = self._run(r"""
var client = new PBE.Client(0);
client.set_ui(ui);
client._open('online').onclose();                // the page's own server went before it answered
client.connect_to_server('127.0.0.1', 12345, 'alice', 'pw');
var line = client._sockets.online;
line.onopen();
client._on_online({kind: 'open'});
line.onclose();                                  // the page's server is lost: as good as the game server's end
client.connect_to_server('127.0.0.1', 12345, 'alice', 'pw');
client._sockets.online.onopen();
client._on_online({kind: 'error', text: 'Connection refused'});
process.stdout.write(JSON.stringify({shown: shown, frames: FRAMES}));
""")
        self.assertEqual(got['shown'], {'status': ['Connected to server!', 'Disconnected from server!',
                                                   'Error: Connection refused'],
                                        'message': [], 'log': [], 'disconnects': 1,
                                        'button': ['Disconnect', 'Connect']})
        self.assertEqual([json.loads(text) for text in got['frames']], [
            {'kind': 'login', 'username': 'alice', 'password': 'pw', 'team': 'RANDOM'}] * 2)

def _preset_text(tier):
    """The text of the first preset of ``tier`` the parser takes (a team a battle can load)."""
    import contextlib
    import io
    from lib.read_team import TeamParseError, list_preset_team_ids, parse_team_sheet, preset_team_path
    for tid in list_preset_team_ids(tier):
        with open(preset_team_path(tid), encoding='utf-8', errors='replace') as f:
            text = f.read()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                parse_team_sheet(text)
        except TeamParseError:
            continue
        return text
    raise AssertionError('no preset of the %s tier parses' % tier)


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class TeamChoiceTests(unittest.TestCase):
    """``PBE.TeamChoice`` next to ``main.team_selection.TeamChoice``: the team the setup dialog
    chose, as the game server reads it (``to_wire``: ``RANDOM|tier``, ``PRESET|id``,
    ``TEXT|tier|base64``) and as the page's server reads it (``to_json``)."""

    # the teams that are not loadable (a text that is not a team) are compared on the wire only
    CASES = [
        {'mode': 'random'},
        {'mode': 'random', 'tier': 'uu'},
        {'mode': 'preset', 'preset_id': 1, 'tier': 'ou'},             # a preset's tier is the preset's
        {'mode': 'preset', 'preset_id': 392, 'tier': None},
        {'mode': 'text', 'showdown_text': _preset_text('uu'), 'tier': 'uu'},
        {'mode': 'text', 'showdown_text': _preset_text('ubers')},
        {'mode': 'text', 'showdown_text': '皮卡丘 @ 气息腰带\n- 十万伏\n- "x"|y$z'},   # UTF-8, and what the wire form holds none of
    ]
    LOADABLE = 6                                               # the first so many are teams

    def _run(self, body):
        program = (_read('pbe.js') + '\n' + _read('net.js') + '\n' + _STUBS + '\nvar INPUT = '
                   + json.dumps(self.CASES) + ';\n' + body + '\n')
        result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=60, encoding='utf-8')
        if result.returncode != 0:
            raise AssertionError('node failed:\n' + result.stderr[-2000:])
        return json.loads(result.stdout)

    def test_the_team_on_the_wire_and_as_the_page_sends_it(self):
        import contextlib
        import io
        from main.team_selection import TeamChoice
        from main.web_server import team_choice
        got = self._run("""process.stdout.write(JSON.stringify(INPUT.map(function (fields) {
  var choice = new PBE.TeamChoice(fields);
  return [choice.to_wire(), choice.to_json()];
})));""")
        self.assertEqual(len(got), len(self.CASES))
        for fields, (wire, as_json) in zip(self.CASES, got):
            choice = TeamChoice(**fields)
            self.assertEqual(wire, choice.to_wire(), fields['mode'])
            self.assertEqual(as_json, dict(choice.__dict__), fields['mode'])
        # what the page sends over its WebSocket comes back as the same team on the server's side
        for fields, (_, as_json) in list(zip(self.CASES, got))[:self.LOADABLE]:
            with contextlib.redirect_stdout(io.StringIO()):         # the parser says what it builds
                self.assertEqual(team_choice(as_json), TeamChoice(**fields), fields['mode'])
        # a team that cannot be loaded is refused there, whoever writes it
        for fields, (_, as_json) in list(zip(self.CASES, got))[self.LOADABLE:]:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertIsNone(team_choice(as_json), fields)


if __name__ == '__main__':
    unittest.main()
