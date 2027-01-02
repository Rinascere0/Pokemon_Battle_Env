# -*- coding: utf-8 -*-
"""Tests of the page's pure scripts (``web/pbe.js``, ``web/format.js``, ``web/setup.js``,
``web/lobby.js``) against the Python they port, of the page's own consistency, and of what its
client hands its window.

``pbe.js`` holds what Python's ``round()``, ``repr()`` and ``str.title()`` do, and ``format.js``
what turns a view model into HTML and looks (``ui/format.py``, ``ui/styles.py``); the scripts are
run with node on the same inputs as Python and the outputs have to be equal.  Until batch 4h of the
refactor (2026-12-10) ``format.js`` was a port of the wording of ``ui/format.py`` as well, and
``FormattingTests`` ran both on the same cases; since the batch the page's window is set from the
view models the server works out for each message (``ui/presenter.py``, ``app/web_server.py``
``PageView``), and those cases are kept against Python alone (``tests/test_ui_presenter.py``,
``WordingCases``).  With PyQt5 the eliding of a name is compared with ``QFontMetrics.elidedText``
as well, and the point sizes with what Qt makes of them, and the measurements of a text are checked
on their own with a stand-in for the canvas.
``net.js`` (the client) is run with a WebSocket that is open at once, to see that a state,
a status line and a line of the server reach the window, and the team of the setup dialog
(``PBE.TeamChoice``) is written as ``ui.dialogs.team_selection.TeamChoice`` writes it.
Since stage 4, batch 4i of the refactor (2026-12-11) a replay is the file of ``session/replay.py``: ``ReplayFileTests``
runs the two endpoints' functions (``net.js``), the window's saving of a replay with the seat's name (``battle.js``)
and the picker of a file (``dialogs.js``) over elements with a memory.
``gif.js`` and ``fx.js`` (the battle animated) are run on the frames of the sprites and on beats as
``ui/beats.py`` times them.

The page's scripts are classic scripts on one global (ES2017, no modules, no build step):
they are concatenated for node.  The server side is ``tests/test_web_server.py``.

node has to be on the PATH for the script tests, and PyQt5 for the Qt ones; what is missing
is skipped.  ``node --check`` and the look at ``index.html`` need nothing.
"""
import base64
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

# the cases that compare with Qt make a QApplication offscreen, as the tests of the desktop
# window do
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
SCRIPTS = ('pbe.js', 'format.js', 'gif.js', 'fx.js', 'battle.js', 'dialogs.js', 'net.js', 'setup.js', 'lobby.js', 'arena.js', 'app.js')
STYLES = ('client.css', 'dialogs.css', 'setup.css', 'lobby.css', 'arena.css')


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
        self.assertLess(loaded.index('pbe.js'), loaded.index('setup.js'))   # setup.js takes PBE.util as it loads
        self.assertLess(loaded.index('setup.js'), loaded.index('app.js'))  # app.js opens the dialog through it
        self.assertLess(loaded.index('setup.js'), loaded.index('lobby.js'))  # lobby.js builds the set-up into its page
        self.assertLess(loaded.index('lobby.js'), loaded.index('app.js'))    # app.js opens the lobby
        self.assertLess(loaded.index('lobby.js'), loaded.index('arena.js'))      # the themes' selector is wired as the lobby opens
        self.assertLess(loaded.index('arena.js'), loaded.index('app.js'))        # app.js asks it what the browser kept
        for name in loaded + list(STYLES):
            self.assertTrue(os.path.isfile(os.path.join(WEB, name)), name)
        linked = re.findall(r'<link[^>]+href="([^"]+)"', html)
        self.assertEqual(sorted(name for name in linked if name.endswith('.css')), sorted(STYLES))   # each once, none other

    def test_every_element_the_scripts_look_up_is_in_the_page(self):
        html = _read('index.html')
        ids = set(re.findall(r'\bid="([^"]+)"', html))
        self.assertEqual(len(ids), len(re.findall(r'\bid="([^"]+)"', html)), 'an id is used twice')
        for name in ('battle.js', 'dialogs.js', 'setup.js', 'lobby.js', 'app.js', 'net.js', 'fx.js', 'arena.js'):
            for word in re.findall(r"byId\('([A-Za-z0-9_.-]+)'\)", _read(name)):
                self.assertIn(word, ids, '%s looks up #%s' % (name, word))
        # the window and the lobby are built in the page, not by a script: the ids of the battle
        # window (its toolbar -- the way back, the mode, the "more" figure of its menu and the four icon
        # buttons of the animations --, the room of the field, the states of the field, the switches of the
        # powers, the label of the slots, the last lines of the log and the log's cross), and of the lobby
        # (ui/lobby.py's widgets, ``lb_`` for its own; the row of the battle page among them)
        for needed in ('window', 'battle_host', 'battle_tabs', 'stage', 'lobby', 'log', 'log_view', 'myPivotHP', 'foePivotHP', 'fxBack',
                       'battle_bar', 'battle_back', 'battle_more', 'battle_mode', 'main_col', 'field_box', 'field_room',
                       'controls', 'team',
                       'move_0', 'move_3', 'pkm_switch_0', 'pkm_switch_5', 'mega', 'z_move', 'powers_box', 'switch_label',
                       'cond_panel', 'cond_field', 'cond_my', 'cond_foe', 'prompt_label', 'round_label', 'tooltip',
                       'live_log', 'live_open', 'log_close',
                       'modal-root', 'replay_button',
                       'battle_menu', 'fx_toggles',
                       'lb_rail', 'lb_pve', 'lb_pvp', 'lb_tier', 'lb_team', 'lb_chips', 'lb_start', 'lb_more',
                       'lb_home', 'lb_center', 'lb_replay', 'lb_battle', 'lb_collapse', 'lb_title', 'lb_eyebrow',
                       'lb_page_home', 'lb_page_center', 'lb_home_hint', 'lb_asset_dot', 'lb_assets',
                       'lb_presets', 'lb_games', 'lb_online_off', 'lb_arena'):
            self.assertIn(needed, ids)
        # a game the lobby lists besides the battle has no element in the page: lobby.js makes its row and its
        # page from what the server says of it (the test after the next one)
        for made in ('lb_pokeshark', 'lb_page_pokeshark'):
            self.assertNotIn(made, ids)
        for gone in ('drawer', 'drawer_handle', 'load_replay_button', 'switch_label_old', 'actions'):   # no tab that calls the menu up, no Load, no region of the buttons of the field: they are the toolbar's
            self.assertNotIn(gone, ids)
        # the lobby is what the page opens on; the window, a page of it, once a window is up
        self.assertRegex(html, r'<div id="lobby" class="lobby">')
        self.assertNotRegex(html, r'id="lobby"[^>]*hidden')
        # one id for each script to find its own: the lobby's battle centre is where setup.js builds the set-up
        self.assertRegex(_read('lobby.js'), r"container: pages\.center")
        # an element the scripts show and hide starts hidden where the client's starts hidden
        self.assertRegex(html, r'<div id="stage" class="hidden">')
        self.assertRegex(html, r'<div id="prompt_label" class="turn-prompt hidden">')
        # the way back to the lobby's page starts hidden too (battle.js shows it when the window is built;
        # whether it is on show is the layout's to say, client.css), and so does the menu of the battle
        self.assertRegex(html, r'<button id="battle_back" class="bb-btn hidden" type="button"></button>')
        self.assertRegex(html, r'<div id="battle_menu" class="menu-pop hidden">')

    def test_the_battle_window_is_the_third_page_of_the_lobby(self):
        """The battle window (``#stage``) is a page of the lobby's main area, after the lobby's two pages, and
        the navigation has a row for the battles (lobby.js shows it while a battle is on): the lobby stays
        while battles are on, and the page has no button 返回大厅 any more.  Several windows may be on at
        once, each in a tab of its own in the strip of the tabs (``#battle_tabs``, on show from the second on;
        on a desk it is in the lobby's header, standing on its line; what the next window is built in, and
        what a tab does, is BattleTabsTests): Start is kept only
        while a start is on its way, and the row of the battles -- 我的对战 -- has its cross only while one
        battle is on the page (with several, each tab has a cross of its own).  What is done with elements is
        looked at in a browser (docs/WEB_CLIENT.md, section 6)."""
        html, page, css, app = _read('index.html'), _read('lobby.js'), _read('lobby.css'), _read('app.js')
        self.assertNotIn('lobby_button', html)
        # the lobby's own: a game of the lobby may have a button of that name on its page, but it is the game's,
        # drawn by the game's own script (lobby.js hands it ``leave``: test_the_games_of_the_lobby_...)
        self.assertNotIn('返回大厅', html + page + app)
        home, centre = html.index('<section id="lb_page_home"'), html.index('<section id="lb_page_center"')
        stage = html.index('<div id="stage" class="hidden">')
        self.assertLess(home, centre)
        self.assertLess(centre, stage)
        self.assertLess(stage, html.index('</main>'))                   # inside the lobby's main area
        # the strip of the tabs, then the room of the windows (#battle_host), which holds the page's own window
        strip, host, own = (html.index('<div id="battle_tabs" class="battle-tabs hidden" role="tablist"></div>'),
                            html.index('<div id="battle_host">'), html.index('<div id="window" class="client-root">'))
        self.assertEqual([stage, strip, host, own], sorted([stage, strip, host, own]))
        self.assertLess(own, html.index('</main>'))
        self.assertRegex(html, r'<button id="lb_battle" class="lb-nav-item hidden" type="button" aria-pressed="false" disabled>我的对战</button>')
        self.assertIn("'battle': ['我的对战', 'BATTLES']", page)       # a page of the lobby, with its name
        self.assertIn("pressed(nav.battle, page === 'battle' && the.kind === 'battle');", page)
        self.assertIn("nav.battle.classList.toggle('hidden', the.count.battle === 0);", page)   # on show while a battle is on the page
        self.assertIn("nav.battle.setAttribute('data-cross', the.count.battle === 1 ? 'true' : 'false');", page)
        self.assertIn("mayStart: the.launch !== 'starting'", page)    # the battles on the page keep none from starting
        self.assertNotIn('finished', page)                            # no window is started over: each is a tab of its own
        self.assertIn('#lobby[data-page="battle"] .lb-head { display: none; }', css)
        self.assertIn('#lb_battle[data-cross="true"] .lb-close, #lb_replay[aria-pressed="true"] .lb-close { display: flex; }', css)
        self.assertIn('leave: leave_battle,', app)                     # the cross closes what its row stands for
        self.assertIn('show: show_again,', app)                       # a row shows the window it stands for again
        self.assertNotIn('battle_finished', app)
        # the room of the windows fills the page, and the window in it is laid out for the screen it has -- one
        # of three layouts (a desk's, a phone held upright, a phone on its side: the two tests below): it is no
        # longer scaled as one picture and moved right by half a panel's width (until 2026-12-12 the menu of the
        # battle was a panel beside the window; it is in the window's toolbar now)
        client = _read('client.css')
        host = re.search(r'\n#battle_host \{(.*?)\}', client, re.S).group(1)
        self.assertRegex(host, r'display: flex;\s*flex-direction: column;')      # a column: the strip's room (if any) over the window's
        for gone in ('MENU_WIDTH', 'MENU_ROOM', '.style.transform', 'menuRoom'):
            self.assertNotIn(gone, app, gone)
        # on a desk the strip is in the lobby's header, standing on its line (35 from the top in a header of 64 with its line of 1
        # inside that): where it begins and where it must end place_strip says -- the main area's left edge, or after the name of the
        # app where that is further to the left, and 20 before the header's badge
        self.assertIn('@media (min-width: 960px) and (min-height: 560px) {\n  #lobby .battle-tabs:not(.hidden) { position: absolute; top: 35px; }\n}', css)
        self.assertIn('function place_strip() {', app)
        self.assertIn('var left = Math.max(main.left, brand.right + 24) - here.left;', app)
        self.assertIn("strip.style.left = (left - 4) + 'px';", app)                      # the strip's own padding of 4: the first tab begins there
        self.assertIn("strip.style.maxWidth = Math.max(120, badge.left - here.left - left - 20) + 'px';", app)
        # on a phone the strip brings the screen's top safe area with it where it is on show, and the window its margins without
        # that one: the room of the windows is told that the strip is there (safe-area values are nought in headless Chromium:
        # the rest is looked at there)
        self.assertIn("byId('battle_host').setAttribute('data-stripped', on ? 'true' : 'false');", app)
        self.assertIn('#lobby .battle-tabs:not(.hidden) {\n    height: calc(28px + env(safe-area-inset-top, 0px));', css)
        self.assertIn('#lobby #battle_host[data-stripped="true"] #window { padding-top: 6px; }', css)

    def test_the_menu_of_the_battle_is_behind_a_figure_in_the_toolbar_and_the_settings_are_icon_buttons(self):
        """The chrome of the battle is one toolbar over the window (``#battle_bar``, 2026-12-12: what in the
        client's window stands over the field and beside it): the way back to the lobby's page (a phone's),
        the mode and the round (``#round_label``: its hover text is the field's states), what the window is
        asked for (``#prompt_label``), and at its right Animation, Sound, Speed and the browser's fullscreen
        as four icon buttons (``#fx_toggles``; the fourth is the page's own, hidden until web/fx.js finds the
        Fullscreen API -- PR #103) and the menu of the battle behind a "more" figure (``#battle_menu``:
        Connect, Forfeit, Rematch, Replay -- and no Load: the lobby's row of the replay asks for the file, and
        a window of the replay has no menu); once the battle is over, Rematch and Replay stand in the toolbar
        itself.  Mega and Z-Move are two small switches at the right of the moves' title (``#powers_box``), on
        show only where the one on the field can take them; the figure of the team's title is a Poké Ball with
        no box of its own; the tags of a Pokémon have no pill round them.  What the buttons do is fx.js and
        battle.js -- in node (AnimationTests) and in a browser."""
        html, css, battle, setup = _read('index.html'), _read('client.css'), _read('battle.js'), _read('setup.js')
        bar = html[html.index('<div id="battle_bar" class="battle-bar">'):html.index('<div id="main_col"')]
        self.assertRegex(bar, r'<button id="battle_back" class="bb-btn hidden" type="button"></button>\s*'
                              r'<span id="battle_mode" class="bb-mode"></span>\s*'
                              r'<div id="round_label" class="round-badge"></div>\s*'
                              r'<div id="prompt_label" class="turn-prompt hidden"></div>\s*'
                              r'<div class="bb-tools">\s*'
                              r'<div id="fx_toggles" class="fx-toggles">\s*<button id="fx_anim" class="fx-button" type="button"></button>\s*'
                              r'<button id="fx_sound" class="fx-button" type="button"></button>\s*'
                              r'<button id="fx_speed" class="fx-button" type="button"></button>\s*'
                              r'<button id="fx_full" class="fx-button hidden" type="button"></button>\s*</div>\s*'
                              r'<button id="battle_more" class="bb-btn bb-more" type="button" aria-haspopup="true" aria-expanded="false">'
                              r'</button>\s*</div>\s*'
                              r'<div id="battle_menu" class="menu-pop hidden">\s*<button id="connect_button" class="action hidden">Connect</button>\s*'
                              r'<button id="surrender_button" class="action">Forfeit</button>\s*'
                              r'<button id="rematch_button" class="action" disabled>Rematch</button>\s*'
                              r'<button id="replay_button" class="action" disabled>Replay</button>\s*</div>\s*</div>')
        # the fullscreen button is the page's own (web/pbe.js PBE.fullscreen): fx.js shows it where the browser has the API
        self.assertIn("if (PBE.fullscreen.available()) {\n      this.full.classList.remove('hidden');", _read('fx.js'))
        # no drawer and no tab that showed it, no Load, no title over the slots -- in the page, in its style, in the window's script
        for gone in ('id="drawer', 'load_replay_button', 'switch-title'):
            self.assertNotIn(gone, html, gone)
        for gone in ('.drawer', '.menu-pinned', '.menu-panel', '.switch-title', '#load_replay_button'):
            self.assertNotIn(gone, css, gone)
        self.assertNotIn('on_load_replay_clicked', battle)
        # the menu is opened and shut by the figure (Escape and a press outside shut it too); the window of the
        # replay has no menu, and a battle that is over has Rematch and Replay in the toolbar: said on the
        # window's own element (client.css #window.over, #window.replay-only, #window.replaying)
        self.assertIn("this.battle_more.onclick = function () { self.menu_toggle(); };", battle)
        self.assertIn("this.root.classList.toggle('replay-only', this.replay_only);", battle)
        self.assertIn("this.root.classList.toggle('over', over);", battle)
        self.assertNotIn("this.battle_menu.classList.toggle('hidden', this.replay_only);", battle)
        # the two powers are on show only where the one on the field can take them; the marks are the assets'
        # pictures with the power's name beside them, the label's figure is drawn
        self.assertRegex(html, r'<span id="powers_box" class="ph-tools">\s*'
                               r'<button id="mega" class="power" type="button" aria-pressed="false"></button>\s*'
                               r'<button id="z_move" class="power" type="button" aria-pressed="false"></button>\s*</span>')
        self.assertIn("this._sync_powers(null, null);", battle)                    # none on show until a view says so
        self.assertIn("this.mega.classList.toggle('hidden', !mega);", battle)
        self.assertIn("this._sync_powers(my_field_key, view.masks);", battle)
        self.assertIn('<span id="switch_label" class="slot-label" aria-hidden="true"></span><span class="ph-title" data-label="team"></span>',
                      html)
        self.assertIn("this._power_mark(this.mega, 'mega.png', 'Mega', 'Mega Evolution',", battle)
        self.assertIn("this._power_mark(this.z_move, 'z.png', 'Z-Move', 'Z-Move',", battle)
        self.assertIn("this.switch_label.innerHTML = PBE.setup.icon('pokeball', 'currentColor', 14);", battle)
        # the moves' title has a figure before its word too: two swords crossed (the user's word of 2026-12-13:
        # as the team's); nothing to press, its tooltip names the row
        self.assertIn('<span id="moves_label" class="slot-label" aria-hidden="true"></span><span class="ph-title" data-label="moves"></span>',
                      html)
        self.assertEqual(html.count('id="moves_label"'), 1)
        self.assertIn("this.moves_label.innerHTML = PBE.setup.icon('battle', 'currentColor', 14);", battle)
        self.assertIn("U.setTip(this.moves_label, 'Moves');", battle)
        self.assertIn('battle: function (c) {', setup)
        self.assertIn("this.battle_more.innerHTML = PBE.setup.icon('more', 'currentColor', 18);", battle)
        self.assertIn('pokeball: function (c) {', setup)
        for rule in ('.menu-pop {', '  position: absolute; right: 0; top: calc(100% - 4px); z-index: 30;',
                     '.fx-toggles { position: static; display: flex; gap: 3px; }',
                     '.power {', '.power .pw-word {',
                     '.power img { display: block; flex: none; width: 18px; height: 18px; object-fit: contain; }',
                     '.power.on { background-color: #e2b53b;', '.power:disabled { background-color: rgba(37, 47, 64, 0.9);',
                     '.power:disabled img { opacity: 0.45; filter: saturate(0.3); }',
                     '.slot-label {', '  position: static; flex: none;',
                     '.fx-button.on { background-color: #4a6cf0;',
                     '#window.over #surrender_button, #window.over #battle_more,',
                     '#window.replay-only #surrender_button, #window.replay-only #rematch_button, #window.replay-only #battle_more,',
                     '[data-fx="on"] #myPivot { left: 43px; top: 160px; width: 232px; height: 234px; }',
                     '.field-backdrop { left: 0; top: 12px; width: 600px; height: 370px;',
                     '.pkm-badges.wrapped { background-color: rgba(10, 12, 22, 0.62); padding: 0 6px; }'):
            self.assertIn(rule, css, rule)
        bare = re.search(r'\.pkm-badges \{(.*?)\}', css, re.S).group(1)
        self.assertRegex(bare, r'background-color: transparent;')
        self.assertRegex(bare, r'padding: 0;')

    def test_the_window_is_laid_out_for_the_screen_in_one_of_three_ways(self):
        """app.js ``fit()`` says which of three layouts is on in ``<html data-layout``: a desk's (a screen
        with room for the client's window beside the lobby's sidebar: at least 960 x 560), and for a smaller
        screen, by its shape, a phone's held upright ("tall") or on its side ("wide").  client.css lays each
        one out from that attribute, and every window on the page is laid out again when it changes (the screen
        turned): the page is never scaled as one picture (until 2026-12-12 it was, with the menu panel beside
        it).  What each looks like is looked at in a browser (docs/WEB_CLIENT.md, section 4)."""
        html, app, css = _read('index.html'), _read('app.js'), _read('client.css')
        self.assertNotIn('data-layout', re.search(r'<html[^>]*>', html).group())   # the attribute is written by fit(), not in the page
        self.assertIn('var DESKTOP_LEAST = [960, 560];', app)
        self.assertIn("var layout = wide >= DESKTOP_LEAST[0] && tall >= DESKTOP_LEAST[1] ? 'desktop' : wide > tall ? 'wide' : 'tall';",
                      app)
        self.assertIn("app.layout = function () { return doc.documentElement.getAttribute('data-layout'); };", app)
        self.assertIn("app.windows.forEach(function (one) { if (one.ui.relayout) one.ui.relayout(); });", app)
        self.assertIn("if (app.lobby) app.lobby.layout(layout !== 'desktop');", app)     # the lobby is told what the windows were
        self.assertIn("return doc.documentElement.getAttribute('data-layout') !== 'desktop';", app)    # app.compact()
        # a phone's layouts are laid out by rules that name the attribute (a desk's is mostly what the rules
        # without it say, and what is a desk's alone names it too)
        for rule in ('[data-layout="tall"] #window {', '[data-layout="wide"] #window {', '[data-layout="desktop"] .move { grid-column: span 3; }'):
            self.assertIn(rule, css, rule)
        self.assertGreaterEqual(css.count('[data-layout="tall"]'), 60)
        self.assertGreaterEqual(css.count('[data-layout="wide"]'), 30)
        # the field is the client's canvas, scaled as one picture where the widgets keep the client's places
        # (battle.js _fit_field writes --s: the width the field's column may take --field-share and the height left
        # over the toolbar, the moves and the team say how; no cap of its own -- it grows with the screen as far as
        # that width and height let it, the user's word of 2026-12-12 evening that a big screen's picture was left
        # small).  Then it writes --fw, the width of the
        # field, and sets .fitted: the field's column is as wide as the field and its room as large as the field, so
        # that the dark of the room is not seen beside or under the picture (the user's trial of 2026-12-12 saw it in
        # two bands on a wide screen); the width that is left goes to the log, 560 at the most, and where more than
        # that is left the window stands in the middle of its page.  The states of the field stand under the room on a
        # desk and take of its height (--states-take-room); on a phone they lie over the field.  A phone's field is
        # not scaled: nothing is fitted there
        field = re.search(r'\n#field \{(.*?)\}', css, re.S).group(1)
        self.assertRegex(field, r'display: block;')
        self.assertRegex(field, r'width: 600px; height: 382px;')
        self.assertRegex(field, r'transform: scale\(var\(--s, 1\)\);')
        self.assertRegex(field, r'left: calc\(\(100% - 600px \* var\(--s, 1\)\) / 2\);')
        battle = _read('battle.js')
        fit = re.search(r'ClientUI\.prototype\._fit_field = function \(\) \{(.*?)\n  \};', battle, re.S).group(1)
        for wire in ('s = h > 0 ? Math.min(w / 600, h / 370) : 1;',
                     "box.style.setProperty('--s', String(s));",
                     'cs = root.getComputedStyle(box);',
                     'var rs = root.getComputedStyle(this.root);',
                     "whole = this.root.clientWidth - (parseFloat(rs.paddingLeft) || 0) - (parseFloat(rs.paddingRight) || 0)\n"
                     "              - (parseFloat(rs.columnGap) || 0);",
                     "w = Math.max(Math.min(whole * (parseFloat(cs.getPropertyValue('--field-share')) || 0.76),\n"
                     "                            whole - (parseFloat(cs.getPropertyValue('--log-min')) || 0)), 1);",
                     'h = box.clientHeight;',
                     "if (this.cond_panel && cs.getPropertyValue('--states-take-room') === 'yes') {",
                     'h -= this.cond_panel.offsetHeight + (parseFloat(cs.rowGap) || 0);',
                     "this.root.style.setProperty('--fw', (Math.floor(600 * s * 10) / 10) + 'px');",
                     "this.root.classList.add('fitted');",
                     "this.root.classList.remove('fitted');"):
            self.assertIn(wire, fit, wire)
        self.assertRegex(fit, r"if \(this\.compact\) \{\n      s = 1;\n      this\.root\.classList\.remove\('fitted'\);\n    \} else \{")
        for rule in ('--field-share: 0.76; --log-min: 314px;',      # the log's 300 and the columns' 14 of gap: the field never pushes it under
                     '[data-layout="desktop"] #window.fitted { --states-take-room: yes; grid-template-columns: max(var(--fw), 460px) minmax(300px, 680px); justify-content: center; }',
                     '[data-layout="desktop"] #window.fitted { grid-template-columns: max(var(--fw), 57%) minmax(300px, 680px); }',   # the short desk's one-row moves keep the share floor
                     '[data-layout="desktop"] #window.fitted .field-room, [data-layout="wide"] #window.fitted .field-room {\n'
                     '  flex: none; align-self: center;\n'
                     '  width: calc(600px * var(--s, 1)); height: calc(370px * var(--s, 1));\n'
                     '}',
                     '[data-layout="wide"] #window.fitted { grid-template-columns: minmax(var(--fw), 1fr) minmax(0, 1fr); }'):
            self.assertIn(rule, css, rule)
        self.assertIn('this.compact = this.layout === \'tall\';', battle)
        self.assertIn("this._field_watch = root.ResizeObserver ? new root.ResizeObserver(function () { self._fit_field(); }) : null;", battle)
        # the observer watches the room AND the box: once fitted, the room's size is pinned to the field's and it
        # no longer moves with the window -- the box (the grid's cell) is what says the window has changed (a
        # resized browser had left the picture at its first size)
        for wire in ('if (this._field_watch) {\n'
                     '      this._field_watch.observe(this.field_room);\n'
                     '      this._field_watch.observe(this.field_box);\n'
                     '      if (this.cond_panel) this._field_watch.observe(this.cond_panel);\n'
                     '    }'):
            self.assertIn(wire, battle, wire)      # ...and the strip of the field's states: shown, hidden or grown, the field is fitted again (it stood over the moves' title)

    def test_the_move_cards_the_team_cards_and_the_hp_plates(self):
        """The visual part of the redesign (2026-12-12; docs/plans/BATTLE_UI_DESIGN.md), read from the files -- what
        it looks like is looked at in a browser.  A move card: its type and category before its PP, from ``info`` of
        the view model (``ui/presenter.py``), kept as data of the card's second line -- the text of the button stays
        what the view model says, as the client's does (the tool of the dumps reads it).  A team card: the HP bar, the
        tag of the status condition and the mark of one that cannot be switched out (``_slot_card``), each its own
        element round the button's text.  The HP plate on the field: a dark track, the bar within it less the room of
        the percentage, which stands beside the bar."""
        html, css, battle = _read('index.html'), _read('client.css'), _read('battle.js')
        # a move card's two lines and what is kept of the view model on the second
        self.assertIn("this._set_move_text(button, move.text, move.info);", battle)
        self.assertIn("sub.setAttribute('data-info', info);", battle)
        self.assertIn("sub.setAttribute('data-short', pair[pair.length - 1]);", battle)
        for wire in ("pair = info.split(' \\u00b7 ');", "sub.setAttribute('data-type', pair[0]);",
                     "sub.setAttribute('data-cat', pair.length > 1 ? pair[1] : '');", "sub.removeAttribute('data-info');",
                     "sub.removeAttribute('data-type');", "sub.removeAttribute('data-cat');"):
            self.assertIn(wire, battle, wire)
        # the second line is a row: the type and the category that the style sheet puts before the PP (the text of the
        # button, in .m-pp) from data-type and data-cat, placed by order; after it the word PP
        for rule in (".m-sub[data-type]::before { content: attr(data-type) ' · '; order: 1; color: rgb(var(--rgb-ink)); font-weight: 600; }",
                     ".m-sub[data-cat]::after { content: attr(data-cat) ' · '; order: 2; }",
                     ".m-pp { order: 3; }\n.m-pp::after { content: ' PP'; }",
                     '.m-sub::before, .m-sub::after, .m-pp { flex: none; }',
                     # a desk whose column is narrow (1024 wide and the like): the category and the PP, without the type
                     # (the strip and the ground of the card are its colour) and without the word PP
                     '@container (max-width: 640px) {',
                     '[data-layout="desktop"] .m-sub[data-type]::before { content: none; }\n'
                     '  [data-layout="desktop"] .m-sub[data-cat]::after { content: attr(data-short) \' · \'; }\n'
                     '  [data-layout="desktop"] .m-pp::after { content: none; }',
                     # a phone's card, two to a row: the category and the PP (the type is the colour of the card)
                     '[data-layout="tall"] .m-sub[data-type]::before { content: none; }',
                     '[data-layout="wide"] .m-sub[data-type]::before { content: none; }',
                     # a small phone on its side (640 x 360 and the like): the PP alone
                     '[data-layout="wide"] .m-sub[data-type]::before, [data-layout="wide"] .m-sub[data-cat]::after, [data-layout="wide"] .m-pp::after { content: none; }',
                     '[data-layout="desktop"] .move { grid-column: span 3; }'):      # four in a row on a desk that is not high, a desk's only (one with room keeps two of two: the user's word of 2026-12-13)
            self.assertIn(rule, css, rule)
        # a team card: the icon and its text, then the bar, the tag and the lock
        for i in range(6):
            self.assertRegex(html, r'<button id="pkm_switch_%d" class="slot"><span class="icon"><img alt=""></span><span class="txt"></span>'
                                  r'<span class="bar"><i></i></span><span class="tag"></span><span class="lock"></span></button>' % i)
        for wire in ("this.slot_bar.push(button.querySelector('.bar i'));", "this.slot_tag.push(button.querySelector('.tag'));",
                     "this.slot_lock.push(button.querySelector('.lock'));", "this._slot_card(i, slot);", "this._slot_card(i, null);"):
            self.assertIn(wire, battle, wire)
        card = re.search(r'ClientUI\.prototype\._slot_card = function \(i, slot\) \{(.*?)\n  \};', battle, re.S).group(1)
        self.assertIn("bar.style.width = (Math.round(hp * 1000) / 10) + '%';", card)
        self.assertIn("if (word) tag.setAttribute('data-status', word.toLowerCase()); else tag.removeAttribute('data-status');", card)
        self.assertIn("lock.classList.toggle('hidden', !slot.lock);", card)
        self.assertIn("U.setTip(lock, slot.lock || '');", card)
        for rule in ('.slot .bar i { display: block; width: 0; height: 100%; border-radius: 2px; background-color: currentColor; }',
                     '.slot .tag[data-status="brn"] { background-color: #ff8a5c; color: #2a1200; }',
                     '.slot .tag[data-status="tox"] { background-color: #9a5cff; color: #f7f2ff; }',
                     '.slot.active { border-color: var(--c-accent); box-shadow: inset 0 0 0 1px var(--c-accent); }',
                     '.slot.faint { opacity: 0.5; filter: saturate(0.2); }',
                     '.hp-track.on { background-color: rgba(10, 12, 22, 0.58); border: 1px solid rgba(255, 255, 255, 0.12); }',
                     '.hp-bar { margin: 2px 0 0 2px; height: 12px; border-radius: 3px; }',
                     '.cond-panel.empty { display: none; }', '.cond-group.empty { display: none; }',
                     '.cond-value span { font-weight: 600; }'):
            self.assertIn(rule, css, rule)
        # the percentage stands beside the bar: the bar fills the track less a frame of 2 on either side and its 50
        # (54 from the track's width), or what the page says of the track where a theme's number takes more
        # (data-hp-room: ``ArenaThemeTests.test_the_bar_leaves_its_number_the_room_the_number_takes``)
        self.assertIn("var room = parseFloat(track.getAttribute && track.getAttribute('data-hp-room')) || 54;\n"
                      "    var w = clamp01(hp_perc) * Math.max(0, track.offsetWidth - room);", battle)
        pct = re.search(r'\n\.hp-pct \{(.*?)\}', css, re.S).group(1)
        self.assertRegex(pct, r'width: 150px; height: 16px;')
        self.assertRegex(pct, r'text-align: right;')
        # a row of the states strip is as wide as its tokens (it was elided to the width of a label that is empty)
        tokens = re.search(r'ClientUI\.prototype\._set_tokens_label = function \(label, tokens, empty_html, snug\) \{(.*?)\n  \};', battle, re.S).group(1)
        self.assertIn("text = F.tokensHtml(tokens);\n    }", tokens)
        self.assertNotIn('label.clientWidth - 6', tokens)

    def test_a_move_card_takes_a_little_of_its_type_s_colour_and_names_its_type_in_it(self):
        """The user's trial of the window (2026-12-12): four cards on one ground could not be told apart.  A card's
        ground takes a share of its type's colour -- ``ui/format.py`` ``TYPE_TINT``, as the client's MoveCard paints
        it: half of it where the card cannot be clicked, 1.6 of it where it is the one chosen -- and where the card is
        wide enough its type is named in that colour taken towards white (``type_ink``).  The page's sum of the
        second is web/format.js ``typeInk``: the same as the window's for every value a channel takes (an exact half
        is rounded up on both)."""

        from ui.display import Color

        from ui.format import TYPE_TINT, type_ink
        css, battle = _read('client.css'), _read('battle.js')
        plain, disabled, chosen = (re.search(r'\n\.move\.typed \{(.*?)\}', css, re.S).group(1),
                                   re.search(r'\n\.move\.typed:disabled \{(.*?)\}', css, re.S).group(1),
                                   re.search(r'\n\.move\.chosen \{(.*?)\}', css, re.S).group(1))
        for body, times in ((plain, 1), (disabled, 0.5), (chosen, 1.6)):
            self.assertIn('background-image: linear-gradient(rgba(var(--rgb), %.2f), rgba(var(--rgb), %.2f));' % ((TYPE_TINT * times,) * 2), body)
        self.assertIn("button.style.setProperty('--rgb-ink', F.typeInk(rgb));", battle)
        self.assertIn('.m-sub[data-type]::before { content: attr(data-type) \' · \'; order: 1; color: rgb(var(--rgb-ink)); font-weight: 600; }', css)
        self.assertIn('.move.typed:disabled .m-sub::before { color: rgba(var(--rgb-ink), 0.6); }', css)
        if _node() is None:
            self.skipTest('node is not on the PATH')
        cases = list(dict(Color).values())                             # the engine's type colours
        cases += ['%d,0,0' % v for v in range(256)] + ['0,%d,0' % v for v in range(256)] + ['0,0,%d' % v for v in range(256)]
        cases += ['80,180,30', '230,130,25', '255,255,255', '0,0,0', '254,156,84']
        got = _run({'cases': cases}, "process.stdout.write(JSON.stringify([INPUT.cases.map(F.typeInk), F.TYPE_TINT]));")
        self.assertEqual(got[1], TYPE_TINT)
        self.assertEqual(got[0], [type_ink(case) for case in cases])
        self.assertEqual(type_ink('80,0,0'), '147,97,97')              # 80 taken 38 % of the way to 255 is 146.5

    def test_a_move_card_s_text_is_the_view_model_s_and_the_rest_is_kept_beside_it(self):
        """A move card is four pieces -- its name, the second line (``.m-sub``), the line break between them and the
        PP (``.m-pp``, within the second line) -- that the text of the button is what the view model says
        (``'Flamethrower\\n16/16'``), as the client's is: the type and the category that the style sheet puts before the
        PP come from ``data-type`` and ``data-cat`` and are in no text.  ``_set_move_text`` and the making of the
        pieces are cut out of ``web/battle.js`` and run on a make-believe page."""
        battle = _read('battle.js')
        self.assertIn("pp.className = 'm-pp';", battle)
        self.assertIn("sub.appendChild(pp);", battle)
        made = re.search(r"this\.moves\[i\]\._move_parts = \[name, sub, root\.document\.createTextNode\(''\), pp\];", battle)
        self.assertIsNotNone(made)
        self.assertRegex(battle, r"this\.moves\[i\]\._move_parts = \[name, sub, root\.document\.createTextNode\(''\), pp\];[^\n]*\n"
                                 r"        this\.moves\[i\]\.appendChild\(this\.moves\[i\]\._move_parts\[2\]\);\n"
                                 r"        this\.moves\[i\]\.appendChild\(sub\);")
        if _node() is None:
            self.skipTest('node is not on the PATH')
        cut = re.search(r'  ClientUI\.prototype\._set_move_text = function \([^)]*\) \{.*?\n  \};', battle, re.S).group(0)
        got = _run({}, r"""
var ClientUI = function () {};
function element() { var attrs = {}; return {textContent: '', attrs: attrs, children: [],
  setAttribute: function (k, v) { attrs[k] = String(v); }, getAttribute: function (k) { return attrs[k] === undefined ? null : attrs[k]; },
  removeAttribute: function (k) { delete attrs[k]; }}; }
""" + cut + r"""
var ui = new ClientUI(), out = [];
function make() { var name = element(), sub = element(), br = {nodeValue: 'old'}, pp = element();
  sub.children.push(pp); return {_move_parts: [name, sub, br, pp], textContent: 'set at once'}; }
function text(b) { return b._move_parts[0].textContent + b._move_parts[2].nodeValue + b._move_parts[3].textContent; }
function kept(b) { var copy = {}, k; for (k in b._move_parts[1].attrs) copy[k] = b._move_parts[1].attrs[k]; return copy; }   // as they are now
var b = make(); ui._set_move_text(b, 'Flamethrower\n16/16', 'Fire · Special · 16/16');
out.push([text(b), b._move_parts[0].textContent, b._move_parts[3].textContent, kept(b)]);
ui._set_move_text(b, 'Fire Blast\n3/5', 'Fire · Special · 3/5'); out.push([text(b), b._move_parts[3].textContent]);
ui._set_move_text(b, 'Struggle\n--', 'Normal · Physical · --'); out.push([text(b), kept(b)]);
ui._set_move_text(b, 'Hex\n16/16', 'Ghost'); out.push([text(b), kept(b)]);                 // no category said
ui._set_move_text(b, 'Thunderbolt\n24/24', null); out.push([text(b), kept(b)]);            // a window told nothing of it
ui._set_move_text(b, '', null); out.push([text(b), b._move_parts[2].nodeValue, kept(b)]);  // a blank card
ui._set_move_text(b, 'Earthquake\n16/16', 'Ground · Physical · 16/16'); out.push([text(b)]);
var bare = {textContent: 'as it was', setAttribute: function () {}};
ui._set_move_text(bare, 'U-turn\n32/32', 'Bug · Physical');
out.push([bare.textContent]);                                                            // a button without its pieces: its text as it is
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, [
            ['Flamethrower\n16/16', 'Flamethrower', '16/16', {'data-info': 'Fire · Special · 16/16', 'data-short': '16/16', 'data-type': 'Fire', 'data-cat': 'Special'}],
            ['Fire Blast\n3/5', '3/5'],
            ['Struggle\n--', {'data-info': 'Normal · Physical · --', 'data-short': '--', 'data-type': 'Normal', 'data-cat': 'Physical'}],
            ['Hex\n16/16', {'data-info': 'Ghost', 'data-short': 'Ghost', 'data-type': 'Ghost', 'data-cat': ''}],
            ['Thunderbolt\n24/24', {}],
            ['', '', {}],
            ['Earthquake\n16/16'],
            ['U-turn\n32/32'],
        ])

    def test_the_games_of_the_lobby_are_a_row_and_a_page_made_from_what_the_server_says(self):
        """A game the lobby lists besides the battle (ui/games.py: PokeShark) has a row of the navigation after
        对战中心 and a page of the main area before the battle window's, as on the desktop (ui/lobby.py
        ``show_page``) -- both made by lobby.js from what the server says of it (/api/config's ``games``), so the
        page has neither in it.  Nothing of the game is loaded with the lobby: its own files are asked for under
        /shark/ -- the addresses are the server's (app/web_server.py), and the page says the same two -- when its
        row is first pressed, and its own script mounts the game on its page and styles it.  Where a game is not
        checked out there is no row, and the status bar says how to get it.  What is done with elements (the
        loading, the mounting, the scroll area) is looked at in a browser (docs/WEB_CLIENT.md, section 6)."""
        html, page, css = _read('index.html'), _read('lobby.js'), _read('lobby.css')
        with open(os.path.join(ROOT, 'app', 'web_server.py'), encoding='utf-8') as f:
            server = f.read()
        for made in ('lb_pokeshark', 'lb_page_pokeshark', 'shark.js', 'shark.css'):
            self.assertNotIn(made, html, made)            # the row and the page are made; the game is not loaded with the lobby
        self.assertNotRegex(html, r'<(script|link)[^>]+(?:src|href)="/shark/')
        self.assertIn('<span id="lb_games" class="lb-fact hidden"></span>', html)      # the sentence about a missing game
        # where the server keeps the page of the game and where that page plays: said in app/web_server.py ...
        self.assertEqual(sorted(re.findall(r"^(SHARK_FILES|SHARK_WS) = '([^']+)'", server, re.M)),
                         [('SHARK_FILES', '/shark/'), ('SHARK_WS', '/shark/ws')])
        self.assertIn("var SHARK_FILES = '/shark/', SHARK_WS = '/shark/ws';", page)   # ... and the same here
        self.assertIn("Promise.all([load_file(L.SHARK_FILES + 'shark.js', 'script'),", page)
        self.assertIn("load_file(L.SHARK_FILES + 'shark.css', 'stylesheet')]).then(function () {", page)
        self.assertIn("if (game_state[game.page]) return;", page)          # once: a later press only shows the page again
        # the game's own script mounts it on an element of its own in the page (its own sheet gives that its
        # height: the page is the scroll area), and is told the way back
        self.assertIn("root.PokeShark.mount(el('div', 'lb-game-room', page), {ws: L.SHARK_WS, embedded: true,", page)
        self.assertIn("leave: function () { show_page('home'); },", page)
        # the game says whether a game is on (``playing``, as its script is mounted), and while one is its page has no head,
        # as the battle's page has none: the lobby marks the page it shows (data-playing), on none of its own (2026-12-12)
        self.assertIn("playing: function (on) {", page)
        self.assertIn("game_on[game.page] = !!on;", page)
        self.assertIn("if (the.page === game.page) host.setAttribute('data-playing', on ? 'true' : 'false');", page)
        self.assertIn("host.setAttribute('data-playing', game_on[page] ? 'true' : 'false');", page)
        self.assertIn('#lobby[data-playing="true"] .lb-head { display: none; }', css)
        self.assertIn("byId('lb_games').textContent = listed.missing;", page)
        self.assertIn("byId('lb_games').classList.toggle('hidden', !listed.missing);", page)
        # the row after the battle centre and before 回放, the page before the battle window's; the server's word
        # for the game is written as text, never as markup
        self.assertIn("nav.replay.parentNode.insertBefore(row, nav.replay);", page)
        self.assertIn("pages.battle.parentNode.insertBefore(page, pages.battle);", page)
        self.assertIn("row.id = 'lb_' + game.page;", page)
        self.assertIn("page.id = 'lb_page_' + game.page;", page)
        self.assertIn("el('span', 'lb-text', row).textContent = game.name;", page)
        # the head of a page and the row that is marked: the lobby's own pages as before, a game's from what the
        # server says (``pageHead``: LobbyTests)
        self.assertIn("var head = L.pageHead(config, page);", page)
        self.assertIn("if (!head) throw new Error('no such page: ' + page);", page)
        self.assertIn("title.textContent = head[0];", page)
        self.assertIn("listed.rows.forEach(function (game) { pressed(nav[game.page], page === game.page); });", page)
        # the game styles itself: its page in the lobby is a scroll area, what the page says of a button is taken
        # back inside it, and the lobby's focus ring does not reach into it
        self.assertIn('.lb-game { flex: 1 1 auto; min-height: 0; overflow: auto; -webkit-user-select: auto; user-select: auto; }',
                      css)
        self.assertIn(':where(.lb-game) button, :where(.lb-game) input, :where(.lb-game) textarea, '
                      ':where(.lb-game) select { all: revert; }', css)
        self.assertIn('#lobby :focus-visible:where(:not(.lb-game *)) { outline: 2px solid var(--accent); outline-offset: 1px; }',
                      css)
        self.assertNotIn('#lobby :focus-visible {', css)
        self.assertLess(_read('client.css').find('\nbutton {'), css.find(':where(.lb-game) button'))   # after that reset, in the page's order
        self.assertLess(_read('index.html').find('href="client.css"'), _read('index.html').find('href="lobby.css"'))
        # on a phone a game's page has the room the battle window has there: no header, no status bar, no quick card;
        # the lobby marks the page it shows (data-game), so no rule names a game.  The navigation's row is 50 high
        # (until 2026-12-12 it was 56: the battle window's toolbar and cards wanted the room)
        phone = re.search(r'@media \(max-width: 959px\), \(max-height: 559px\) \{(.*?)\n\}', css, re.S).group(1)
        for rule in ('#lobby[data-game="true"] { grid-template-rows: minmax(0, 1fr) calc(50px + env(safe-area-inset-bottom, 0px)); }',
                     '#lobby[data-game="true"] .lb-header, #lobby[data-game="true"] .lb-status { display: none; }',
                     '#lobby[data-game="true"] .lb-body { overflow: hidden; padding-bottom: 0; }',
                     '#lobby[data-game="true"] .lb-quick { display: none; }',
                     '#lobby[data-game="true"] .lb-main { display: flex; flex-direction: column; flex: 1 1 auto; min-height: 0; '
                     'width: 100%; max-width: none; }',
                     '#lobby[data-game="true"] .lb-pages { flex: 1 1 auto; min-height: 0; }',
                     '#lobby[data-game="true"][data-playing="true"] { grid-template-rows: minmax(0, 1fr); }',
                     '#lobby[data-game="true"][data-playing="true"] .lb-nav { display: none; }',
                     '#lobby[data-game="true"][data-playing="true"] .lb-body { padding: 0; }',
                     '#lobby[data-game="true"][data-playing="true"] .lb-game { overflow: hidden; }'):
            self.assertIn(rule, phone, rule)
        self.assertIn("host.setAttribute('data-game', L.PAGES[page] ? 'false' : 'true');", page)
        self.assertNotIn('data-page="pokeshark"', css)           # the style names no game: the games are the server's

    def test_nothing_of_the_lobby_can_be_pressed_before_it_is_opened(self):
        """The lobby is on the page from the start, but what handles it is made once the three tables
        have come from the server (app.js): until lobby.js opens the lobby its controls are disabled
        and the status bar says that it is loading, so that a press is not lost without a word (the
        menu had that, pending issue 114).  ``open()`` is what enables them."""
        html = _read('index.html')
        lobby = html[html.index('<div id="lobby"'):html.index('<div id="modal-root"')]
        # the battle window is the third page of the lobby's main area: its buttons are the window's, not the lobby's
        lobby = lobby[:lobby.index('<div id="stage"')] + lobby[lobby.index('</main>'):]
        controls = re.findall(r'<(?:button|select)[^>]*>', lobby)
        self.assertGreaterEqual(len(controls), 11)
        for tag in controls:
            self.assertRegex(tag, r'\bdisabled\b|class="[^"]*\bhidden\b', tag)      # disabled, or not on show
        self.assertIn('<span id="lb_asset_dot" class="lb-dot hidden"></span><span id="lb_assets" class="lb-fact">正在载入…</span>', lobby)
        opened = _read('lobby.js')
        self.assertIn('pve.disabled = false;', opened)
        self.assertRegex(opened, r"\[tier_select, team, byId\('lb_more'\), nav\.home, nav\.center, nav\.replay, collapse\]"
                                 r"\.forEach\(function \(one\) \{\s*one\.disabled = false;")

    def test_the_bolt_of_the_icon_bar_is_on_show_only_when_the_sidebar_is_folded(self):
        """The desktop's folded sidebar has the bolt at the top of its icon bar, and pressing it unfolds the
        sidebar (its RailButton; ``tests/test_ui_lobby.py``).  The page's has it too: the bolt starts hidden in the
        page and ``fold_sidebar`` shows it (until 2026-12-04 nothing did, and the bar had no bolt), and on a phone,
        where the fold is nothing, the rule that hides both buttons carries the id, so that it is above the rules
        of the fold.  Read from the files: the element part of the page is looked at in a browser
        (docs/WEB_CLIENT.md, section 6)."""
        html, page, css = _read('index.html'), _read('lobby.js'), _read('lobby.css')
        self.assertRegex(html, r'<button id="lb_rail" class="lb-rail hidden"')
        fold = re.search(r'function fold_sidebar\(flag\) \{.*?\n    \}', page, re.S).group()
        self.assertIn("rail.classList.toggle('hidden', !the.collapsed);", fold)
        self.assertEqual(page.count('rail.classList.toggle('), 1)
        self.assertIn('.lobby[data-collapsed="true"] .lb-rail { display: grid; }', css)
        least = re.search(r'var DESKTOP_LEAST = \[(\d+), (\d+)\]', _read('app.js'))
        phone = css.index('@media (max-width: %dpx), (max-height: %dpx)' % (int(least.group(1)) - 1, int(least.group(2)) - 1))
        self.assertLess(phone, css.index('#lobby .lb-rail, #lobby .lb-collapse { display: none; }'))

    def test_the_style_sheets_use_the_rounded_point_sizes(self):
        css = _read('client.css')
        others = ''.join(_read(name) for name in STYLES[1:])
        self.assertIsNone(re.search(r'\dpt\b', css + others),
                          'a size in points: the page sizes fonts as Qt does, in --pt-N')
        for pt in (7, 8, 9, 10, 11, 12, 13, 15, 16):
            self.assertIn('--pt-%d:' % pt, css)
        for used in set(re.findall(r'var\(--pt-(\d+)\)', css + others)):
            self.assertIn('--pt-%s:' % used, css)

    def test_the_window_is_grouped_as_the_phone_layout_needs_it(self):
        """The widgets lie in four regions -- the field, the moves (``#controls``, with the two switches of the
        powers), the team (``#team``), the log (``#side``) -- and, per Pokémon, one group with its HP bar
        (index.html).  On a desk, and on a phone on
        its side, the regions are no box of their own: the window's grid places what they hold, and the field is
        the client's canvas, its widgets at the client's places (``position: absolute``).  On a phone held
        upright each is laid out as a block, the field's widgets included."""
        css = _read('client.css')
        self.assertIn('.column, .region, .pkm-info, .hp-group { display: contents; }', css)
        self.assertIn('#field > *, .pkm-info > *, .hp-group > * { position: absolute; box-sizing: border-box; }', css)
        # held upright: the field's widgets are blocks of their own, in the field's grid; the moves and the team, a grid of their own
        self.assertIn('[data-layout="tall"] #field {', css)
        self.assertIn('  position: relative; left: auto; top: auto; transform: none;', css)
        self.assertIn('[data-layout="tall"] #field > *, [data-layout="tall"] #window .pkm-info > *, '
                      '[data-layout="tall"] #window .hp-group > * {', css)
        self.assertIn('  position: relative; left: auto; top: auto; width: auto; height: auto; pointer-events: auto;', css)
        self.assertIn('[data-layout="tall"] #window .pkm-info, [data-layout="tall"] #window .hp-group {', css)
        for layout in ('tall', 'wide'):
            self.assertRegex(css, r'\[data-layout="%s"\] #controls \{' % layout)
            self.assertRegex(css, r'\[data-layout="%s"\] #team \{' % layout)
            self.assertRegex(css, r'\[data-layout="%s"\] #log \{' % layout)       # the whole log: a sheet over the page
        # on its side: the field is still the client's canvas; the states of the field lie over its top left
        self.assertIn('[data-layout="wide"] .cond-panel {', css)
        html = _read('index.html')
        window = html[html.index('<div id="window" class="client-root">'):html.index('</main>')]
        self.assertEqual(re.findall(r'<div id="([a-z_]+)" class="region">', window), ['field', 'controls', 'team', 'side'])
        self.assertIn('<div id="main_col" class="column">', window)
        # the HP bar of a Pokémon, its name and its badges are in one group, which is in the field
        for side in ('my', 'foe'):
            info = re.search(r'<div id="%sInfo" class="pkm-info[^"]*">(.*?)\n[ \t]*</div>' % side, html, re.S)
            self.assertIsNotNone(info, side)
            self.assertIn('<div id="%sPivotBadges"' % side, info.group(1))
            self.assertIn('<div id="%sHP" class="hp-group">' % side, info.group(1))
            hp = re.search(r'<div id="%sHP" class="hp-group">(.*?)</div>\s*</div>' % side, html, re.S)
            self.assertIsNotNone(hp, side)
            for part in ('%sPivotMaxHP', '%sPivotHP', '%sPivotPct'):
                self.assertIn('<div id="%s"' % (part % side), hp.group(1))

    def test_on_a_desk_the_team_is_a_row_as_wide_as_the_window_and_on_a_phone_it_is_with_the_moves(self):
        """The team is a region of its own (``#team``: its title and the six cards), apart from the moves
        (``#controls``: their title, the two switches of the powers and the four cards).  On a desk it is a row as
        wide as the window under the field's column and the log -- the client's window has it so, and the design's
        PC picture: six cards across the bottom, each as wide as the client's cards (176) or wider, where six in
        the field's column were 128 wide at 1400 and names were elided further than the client's (the dumps of
        stage E: ``/switch/N/text``, 4,062 records of 4,633).  On a phone on its side the field is at the left over the
        team (three cards over three) and the log's last lines at the right over the moves (the user's trial of
        2026-12-12); held upright, the team comes after the moves in the one column, and the log's last lines take
        what is left of the screen under it (``test_the_whole_log_has_its_way_out_on_a_phone``).  Upright, the toolbar is
        never squeezed by a window taller than the screen (it shrank to its least height, 36, and its second line
        stood over the field: 360 x 600), and under 350 wide the mode is not said (the buttons stood 10 over the edge
        of a 320)."""
        css, html = _read('client.css'), _read('index.html')
        window = html[html.index('<div id="window" class="client-root">'):html.index('</main>')]
        moves = window[window.index('<div id="controls" class="region">'):window.index('<div id="team" class="region">')]
        team = window[window.index('<div id="team" class="region">'):window.index('<div id="side"')]
        self.assertEqual(re.findall(r'<button id="(\w+)"', moves), ['mega', 'z_move', 'move_0', 'move_1', 'move_2', 'move_3'])
        self.assertEqual(re.findall(r'<button id="(\w+)"', team), ['pkm_switch_%d' % i for i in range(6)])
        self.assertIn('<span id="switch_label" class="slot-label" aria-hidden="true"></span>', team)   # the figure of the row's title
        self.assertEqual(html.count('id="switch_label"'), 1)
        # a desk: the moves in the field's column, the team over both columns, the log over the field and the moves
        self.assertIn('#controls { grid-column: 1; grid-row: 3; min-width: 0; }\n'
                      '#team { grid-column: 1 / 3; grid-row: 4; min-width: 0; }\n'
                      '#log { grid-column: 2; grid-row: 2 / 4; min-height: 0; }', css)
        self.assertIn('#controls, #team {\n  display: grid;\n  grid-template-columns: repeat(12, minmax(0, 1fr));', css)
        # a phone on its side (the user's trial of 2026-12-12: the log to read at the top right, the moves for the
        # thumb at the bottom right, the team at the bottom left): the field over the team -- three cards over three,
        # with no title over them -- in the first column, the log's last lines over the moves in the second.  The
        # cards are as high as the style sheet says and no higher (a card squeezed to half its height cut its second
        # line off: 800 x 360), so that the rows are known without measuring
        self.assertIn('[data-layout="wide"] #field_box { grid-column: 1; grid-row: 2 / 4; }\n'
                      '[data-layout="wide"] #live_log { grid-column: 2; grid-row: 2; display: flex; }\n'
                      '[data-layout="wide"] #controls { grid-column: 2; grid-row: 3 / 5; align-self: end; gap: 4px 8px; }\n'
                      '[data-layout="wide"] #team { grid-column: 1; grid-row: 4; gap: 4px; }', css)
        self.assertIn('[data-layout="wide"] #window .move { grid-column: span 6; height: 50px; min-height: 0;', css)
        self.assertIn('[data-layout="wide"] #window .slot { grid-column: span 4; height: 40px; min-height: 0;', css)
        self.assertIn('[data-layout="wide"] #team .panel-head { display: none; }', css)
        # a desk's team row has no title row and no left icon strip either (the user's word of 2026-12-13: its 30 of
        # height are the field's, and flush left alignment locks the team cards with the field and moves above)
        self.assertIn('[data-layout="desktop"] #team .panel-head { display: none; }', css)
        self.assertNotIn('[data-layout="desktop"] #team { position: relative; padding-left: 22px; }', css)
        # the two columns are half each, fitted or not (the user's trial of 2026-12-12 evening: the field was a
        # fifth narrower than the log once fitted, and too small with it); and a taller viewport is the log's,
        # not the field's (fullscreen on a phone held upright)
        self.assertIn('--field-share: 0.5; --log-min: 0px;', css)
        self.assertIn('grid-template-columns: minmax(0, 50fr) minmax(0, 50fr);', css)
        self.assertNotIn('grid-template-rows: repeat(6, minmax(42px, auto));', css)
        self.assertNotIn('[data-layout="tall"] #window .pivot img { max-height: 150px; }', css)   # the rule that made a taller viewport the field's, not the log's
        for gone in ('[data-layout="wide"] #controls, [data-layout="wide"] #team {\n  grid-column: 2; align-self: stretch;',
                     '[data-layout="wide"] #controls { grid-row: 2; }\n[data-layout="wide"] #team { grid-row: 3; }'):
            self.assertNotIn(gone, css)                    # it was: the moves beside the upper half of the field, the team beside its lower half
        # a phone held upright: after the moves, in the one column; the cards three of two (it was the query of the
        # column's width that made them so while they were in #controls)
        self.assertIn('[data-layout="tall"] #controls { order: 4; flex: none; }\n'
                      '[data-layout="tall"] #team { order: 5; flex: none; }', css)
        self.assertIn('[data-layout="tall"] #window .slot { grid-column: span 4;', css)
        tall_bar = re.search(r'\[data-layout="tall"\] \.battle-bar \{[^}]*\}', css).group()
        self.assertIn('flex: none;', tall_bar)
        self.assertIn('@media (max-width: 350px) {\n  [data-layout="tall"] .bb-mode { display: none; }\n}', css)

    def test_the_whole_log_has_its_way_out_on_a_phone(self):
        """On a phone the whole log is a sheet (held upright: over the page from its bottom edge; on its side: a panel
        from the left) opened from the last lines of the log.  The user's trial of 2026-12-12 could not find the way
        out of it: its only ways were the figure of a cross, 14 px and grey, and a press on the shade.  Now the head
        of the log says what it does -- a button with the window's word for closing (``ui/format.py`` ``LABELS``) and
        the figure, as large as a finger -- and there is a grip on the head: the head is what a finger draws along
        the way out to shut the log (battle.js ``_log_gesture``: ``LOG_DRAG`` px at the least, else it springs back;
        the click of that finger is not taken for a press on the shade).  What it looks like is looked at in a
        browser (the round's probe drew the log in headless Chromium at 360 x 800 and at 800 x 360)."""
        from ui.format import LABELS
        html, css, battle = _read('index.html'), _read('client.css'), _read('battle.js')
        self.assertRegex(html, r'<div class="log-head"><span class="log-grip" aria-hidden="true"></span>'
                               r'<span class="ph-title" data-label="log"></span><span class="log-round"></span>'
                               r'<button id="log_close" class="bb-btn log-close" type="button" aria-label="Close">'
                               r'<span class="log-shut-word" data-label="close"></span></button></div>\s*'
                               r'<div id="log_view" class="log-view" aria-label="Battle log"></div>')
        self.assertEqual(LABELS['close'], 'Close')
        for wire in ("open = this.byId('live_open');", "open.onclick = function () { self.log_open(true); };",
                     "shut = this.byId('log_close');",
                     "shut.insertAdjacentHTML('afterbegin', PBE.setup.icon('cross', 'currentColor', 14));",
                     "shut.setAttribute('aria-label', this.labels.close || '');",
                     "shut.onclick = function () { self.log_open(false); };",
                     "this.byId('live_log').onclick = function () { self.log_open(true); };",
                     "this._log_gesture();",
                     'var LOG_DRAG = 72;',
                     "if (self.root.classList.contains('log-open') && target === self.root) self.log_open(false);"):
            self.assertIn(wire, battle, wire)
        # the finger that let go of the log: its click lands on what is under the log, and is nobody's press
        outside = re.search(r'this\._menu_outside = function \(event\) \{(.*?)\n    \};', battle, re.S).group(1)
        self.assertIn("var target = event.target, inside, on_more;\n"
                      "      if (self._log_swallow) {                        // the click of the finger that let go of the log (_log_gesture)\n"
                      "        self._log_swallow = false;\n"
                      "        return;\n"
                      "      }", outside)
        gesture = re.search(r'  ClientUI\.prototype\._log_gesture = function \(\) \{.*?\n  \};', battle, re.S).group(0)
        for wire in ("var self = this, log = this.byId('log'), head = log && log.querySelector('.log-head'), drag = null;",
                     "var far = drag.axis === 'y' ? event.clientY - drag.from : drag.from - event.clientX;",
                     "shutIt = !!drag.held && drag.far >= LOG_DRAG;",
                     "log.style.transition = '';\n      log.style.transform = '';",
                     "self._log_swallow = true;",
                     "if (!self.root.classList.contains('log-open') || event.button > 0",
                     "|| (event.target.closest && event.target.closest('button'))) return;",
                     "axis: self.compact ? 'y' : 'x', from: self.compact ? event.clientY : event.clientX,",
                     "if (along(event) < 6) return;",
                     "if (head.setPointerCapture) head.setPointerCapture(drag.id);",
                     "log.style.transform = drag.axis === 'y' ? 'translateY(' + drag.far + 'px)' : 'translateX(' + (-drag.far) + 'px)';",
                     "head.addEventListener('pointerup', letGo);",
                     "head.addEventListener('pointercancel', letGo);"):
            self.assertIn(wire, gesture, wire)
        self.assertLess(gesture.index("head.addEventListener('pointermove'"), gesture.index("head.addEventListener('pointerup', letGo);"))
        for rule in ('.log-close { display: none; margin-left: auto; }',              # a desk's log is always there
                     '.log-grip { display: none; }',
                     '[data-layout="tall"] .log-close, [data-layout="wide"] .log-close {\n'
                     '  display: inline-flex; align-items: center; gap: 5px;\n'
                     '  width: auto; height: 44px; padding: 0 10px 0 8px; margin: 0 -4px 0 auto;\n'
                     '  color: var(--c-accent);',
                     '[data-layout="tall"] .log-head, [data-layout="wide"] .log-head { height: 44px; padding-top: 6px; touch-action: none; }',
                     '[data-layout="tall"] .log-grip { left: 50%; top: 5px; width: 36px; height: 4px; margin-left: -18px; }',
                     '[data-layout="wide"] .log-grip { left: 5px; top: 50%; width: 4px; height: 36px; margin-top: -18px; }',
                     '[data-layout="tall"] #window.log-open #log { transform: none; }',
                     '[data-layout="wide"] #window.log-open #log { transform: none; }'):
            self.assertIn(rule, css, rule)

    def test_the_states_of_the_field_say_whose_they_are_and_never_stand_over_the_moves(self):
        """The strip of the field's states (``#cond_panel``: FIELD, YOU, FOE -- ``ui/presenter.py`` ``cond``).  The
        user's third list of 2026-12-13: (1) on a PC in fullscreen a state set during the battle made the strip
        stand over the moves' title: the field is fitted again whenever the strip is shown, hidden or grown (the
        observer of the field watches it too -- its own box does not change when it is); (2) on a phone the states
        were one line that said neither whose they were nor what had been scrolled away: every group carries a
        small coloured tag on a phone (FIELD grey, YOU blue, FOE red), held upright in the strip under the picture,
        on its side as up to three lines drawn over the field's free top-left corner, FIELD over FOE over YOU as
        the sides stand on the field -- and no longer hidden on the smallest landscape screens.  What it looks like
        is looked at in a browser (the round's probe: ten sizes with all three rows filled, nothing else covered)."""
        html, css, battle = _read('index.html'), _read('client.css'), _read('battle.js')
        for side, name in (('field', 'cond_field'), ('you', 'cond_my'), ('foe', 'cond_foe')):
            self.assertRegex(html, r'<span class="cond-group" data-side="%s"><span class="cond-caption">[A-Z]+</span>'
                                   r'<div id="%s" class="cond-value"></div></span>' % (side, name))
        self.assertEqual(html.count('data-side='), 3)
        # the page writes the rows where they are whatever the layout: a group is shown and hidden as a whole
        for wire in ("this.cond_field = this.byId('cond_field');", "this.cond_my = this.byId('cond_my');",
                     "this.cond_foe = this.byId('cond_foe');",
                     "if (rows[i].parentNode.classList) rows[i].parentNode.classList.toggle('empty', empty);",
                     "this.cond_panel.classList.toggle('empty', !any);"):
            self.assertIn(wire, battle, wire)
        # the tags are a phone's: a desk's strip keeps the plain words
        for rule in ('[data-layout="tall"] .cond-caption, [data-layout="wide"] .cond-caption {',
                     '[data-layout="tall"] .cond-group[data-side="field"] > .cond-caption, [data-layout="wide"] .cond-group[data-side="field"] > .cond-caption { color: var(--c-muted);',
                     '[data-layout="tall"] .cond-group[data-side="you"] > .cond-caption, [data-layout="wide"] .cond-group[data-side="you"] > .cond-caption { color: #97AFFF;',
                     '[data-layout="tall"] .cond-group[data-side="foe"] > .cond-caption, [data-layout="wide"] .cond-group[data-side="foe"] > .cond-caption { color: #F4A6AD;',
                     '[data-layout="tall"] .cond-group[data-side="foe"] { order: 1; }',
                     '[data-layout="tall"] .cond-group[data-side="you"] { order: 2; }',
                     # on its side: a column of lines in the corner past this side's thumbnails (64 of the canvas),
                     # as far as the other side's name tag (350 less the padding)
                     '[data-layout="wide"] .cond-panel {\n'
                     '  position: absolute; z-index: 4;\n'
                     '  left: calc((100% - 600px * var(--s, 1)) / 2 + 64px * var(--s, 1));\n',
                     '  width: calc(278px * var(--s, 1));\n'
                     '  flex-direction: column; align-items: stretch; flex-wrap: nowrap;',
                     '[data-layout="wide"] .cond-group[data-side="foe"] { order: 1; }\n'
                     '[data-layout="wide"] .cond-group[data-side="you"] { order: 2; }',
                     '[data-layout="wide"] .cond-value { overflow-x: auto; overflow-y: hidden; scrollbar-width: none;'):
            self.assertIn(rule, css, rule)
        for gone in ('[data-layout="tall"] .cond-caption { display: none; }',       # the tokens did not say whose they were
                     '[data-layout="wide"] .cond-caption { display: none; }',
                     '[data-layout="wide"] .cond-panel { display: none !important; }'):   # the smallest landscape screens show them now
            self.assertNotIn(gone, css, gone)

    def test_the_log_s_last_lines_on_a_phone_take_what_is_left_and_end_at_the_latest(self):
        """The last lines of the log on a phone (``#live_log``: the way to the whole of it, and as many lines as it
        has room for).  The user's trial of 2026-12-12 saw the screen dark under them on a phone held upright: since
        then they take all that is left under the team, and the lines scroll within what the box has.  Thirty lines
        are kept and shown, the latest at the end (battle.js ``_live_add``, ``_live_show``, cut out and run on a
        make-believe page); what does not fit is scrolled to, not cut off."""
        css, battle = _read('client.css'), _read('battle.js')
        self.assertIn('.live-log { display: none; }', css)                              # a desk's: the whole log is there
        self.assertIn('[data-layout="tall"] #live_log { order: 3; display: flex; flex: 1 1 auto; min-height: 66px; }', css)
        self.assertIn('[data-layout="wide"] #live_log { grid-column: 2; grid-row: 2; display: flex; }', css)
        live = re.search(r'\n\.live-log \{\n(.*?)\}', css, re.S).group(1)            # the block of a phone's; a desk's is the one line above
        self.assertRegex(live, r'flex: none;\n  flex-direction: column; gap: 2px;\n  min-height: 0;')
        for rule in ('.ll-head { flex: none;', '.ll-lines { display: flex; flex-direction: column; min-height: 0; overflow-y: auto;'):
            self.assertIn(rule, css, rule)
        # a line keeps its height (they are items of that flex column, and with overflow on them their automatic
        # minimum is 0: once there were more lines than room they were squeezed to slivers, a dot matrix -- the
        # user's trial of 2026-12-12 evening); the box scrolls past them instead
        self.assertIn('.ll-lines p {\n  flex: none;', css)
        if _node() is None:
            self.skipTest('node is not on the PATH')
        cut = ''
        for name in ('_live_add', '_live_show'):
            found = re.search(r'  ClientUI\.prototype\.%s = function \([^)]*\) \{.*?\n  \};' % name, battle, re.S)
            self.assertIsNotNone(found, name)
            cut += found.group(0) + '\n'
        got = _run({}, r"""
var ClientUI = function () {};
function element() { return {children: [], textContent: '',
  appendChild: function (c) { this.children.push(c); },
  get firstChild() { return this.children[0] || null; },
  removeChild: function (c) { this.children.splice(this.children.indexOf(c), 1); }}; }
var root = {document: {createElement: function () { return element(); }}};
var ui = new ClientUI();
ui.live_lines = element(); ui.live_lines.scrollTop = 0;
Object.defineProperty(ui.live_lines, 'scrollHeight', {get: function () { return this.children.length * 20; }});
ui.live_round = element(); ui.log_round = element(); ui._live = []; ui._live_round = 0;
""" + cut + r"""
var out = [];
function state() { var c = ui.live_lines.children;
  return [ui._live.length, c.length, ui.live_lines.scrollTop, c.length ? c[0].textContent : '', c.length ? c[c.length - 1].textContent : '']; }
out.push(state());
ui._live_add('[Status] not a line of the battle'); ui._live_add('Server: nor this'); ui._live_add(''); out.push(state());
ui._live_add('line 1'); ui._live_add('line 2'); ui._live_add('line 3'); out.push(state());
for (var i = 4; i <= 45; i++) ui._live_add('line ' + i);
out.push(state());
ui._live_round = 7; ui._live_add('line 46');
out.push(state().concat([ui.live_round.textContent, ui.log_round.textContent]));
ui._live_round = 0; ui._live_add('line 47');
out.push(state().concat([ui.live_round.textContent, ui.log_round.textContent]));
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, [
            [0, 0, 0, '', ''],
            [0, 0, 0, '', ''],                                     # what is not a line of the battle is kept out
            [3, 3, 60, 'line 1', 'line 3'],
            [30, 30, 600, 'line 16', 'line 45'],                   # thirty are kept and shown, the latest at the end
            [30, 30, 600, 'line 17', 'line 46', '· Round 7', '· Round 7'],
            [30, 30, 600, 'line 18', 'line 47', '', ''],
        ])

    def test_the_strip_of_a_phone_shows_the_round_it_is_in(self):
        """A phone's strip of the last lines shows the round the battle is in, and that round alone (the user's
        word of 2026-12-21: the whole of the log is a press away, so the strip need not keep the rounds before).
        The round before is gone when the next one says its first line -- not at the divider, or the strip would
        be blank exactly while the player is choosing (battle.js ``_append_battle_log_line``, cut out and run on
        a make-believe page with ``_live_add``, ``_live_show`` and ``_new_paragraph``; the round line is
        format.js's own).  What is not a line of the battle is still kept out."""
        battle = _read('battle.js')
        cut = ''
        for name in ('_live_add', '_live_show', '_new_paragraph', '_append_battle_log_line'):
            found = re.search(r'  ClientUI\.prototype\.%s = function \([^)]*\) \{.*?\n  \};' % name, battle, re.S)
            self.assertIsNotNone(found, name)
            cut += found.group(0) + '\n'
        got = _run({}, r"""
var ClientUI = function () {};
function element() { return {children: [], textContent: '', scrollTop: 0,
  appendChild: function (c) { this.children.push(c); },
  get firstChild() { return this.children[0] || null; },
  removeChild: function (c) { this.children.splice(this.children.indexOf(c), 1); }}; }
var root = {document: {createElement: function () { return element(); }}};
var ui = new ClientUI();
ui.log = element(); ui.log.childNodes = ui.log.children; ui.log.scrollHeight = 0;
ui.live_lines = element(); ui.live_lines.scrollTop = 0;
Object.defineProperty(ui.live_lines, 'scrollHeight', {get: function () { return ui.live_lines.children.length * 20; }});
ui.live_round = element(); ui.log_round = element(); ui._live = []; ui._live_round = 0; ui._live_next = false;
ui._log_reading = false; ui._log_follow = function () {};
""" + cut + r"""
var out = [];
ui._live_add('sent out X'); ui._live_add('sent out Y');
out.push(ui._live.slice());
ui._append_battle_log_line('\nRound 1');
out.push([ui._live.slice(), ui._live_round, ui.live_round.textContent]);
ui._live_add('r1 a'); ui._live_add('r1 b');
out.push(ui._live.slice());
ui._append_battle_log_line('Round 2');
out.push([ui._live.slice(), ui._live_round, ui.live_round.textContent]);   // choosing yet: the strip stays
ui._live_add('r2 a'); ui._live_add('[Status] not a line'); ui._live_add('Server: nor this');
out.push([ui._live.slice(), ui._live_round]);
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, [
            ['sent out X', 'sent out Y'],
            [['sent out X', 'sent out Y'], 1, '· Round 1'],        # the divider says the round, clears nothing
            ['r1 a', 'r1 b'],                                      # its first line begins the round's strip
            [['r1 a', 'r1 b'], 2, '· Round 2'],                    # choosing yet: the round before stays
            [['r2 a'], 2],
        ])

    def test_the_badges_of_a_phone_wrap_and_never_elide(self):
        """On a phone held upright the row of tags above a name is a block of the name's column, and its tags
        wrap to another line where the column is not wide enough (the user's word of 2026-12-21: tags, never
        the one elided pill) -- the style sheet places the row there, so the label is left with no left and no
        width of its own, whatever a desk's row may have left behind (the page laid out again).  A desk keeps
        its one line, elided on the dark pill where the row is wider than the room it has (battle.js
        ``_set_tokens_label`` and ``_pill_width``, cut out and run under the true U and F; the same way as the
        strip's test).  On its side the row is the canvas's (web/fx.js), and is not changed here."""
        battle = _read('battle.js')
        cut = ''
        for name in ('_set_tokens_label', '_pill_width'):
            found = re.search(r'  ClientUI\.prototype\.%s = function \([^)]*\) \{.*?\n  \};' % name, battle, re.S)
            self.assertIsNotNone(found, name)
            cut += found.group(0) + '\n'
        got = _run({}, r"""
globalThis.getComputedStyle = function () { return {fontStyle: 'normal', fontWeight: '600', fontSize: '11px', fontFamily: 'X'}; };
var ClientUI = function () {};
function label(width) {
  var l = {style: {}, classes: [], html: '', hidden: false, _empty: false, _tip: '',
    parentNode: {clientWidth: width}, _max_w: 250, _anchor_x: 72, _right_limit: null,
    setAttribute: function (k, v) { if (k === 'data-tip') l._tip = v; }, getAttribute: function () { return null; },
    removeAttribute: function (k) { if (k === 'data-tip') l._tip = ''; }};
  l.classList = {
    add: function (c) { if (l.classes.indexOf(c) < 0) l.classes.push(c); },
    remove: function (c) { l.classes = l.classes.filter(function (x) { return x !== c; }); },
    toggle: function (c, on) { if (on === undefined) on = !l.classList.contains(c); l.classList[on ? 'add' : 'remove'](c); return on; },
    contains: function (c) { return l.classes.indexOf(c) >= 0; }};
  return l;
}
var labels = [];
function make(width) { var l = label(width); Object.defineProperty(l, 'innerHTML', {set: function (v) { l.html = v; }, get: function () { return l.html; }});
  Object.defineProperty(l, 'className', {get: function () { return l.classes.join(' '); }});
  labels.push(l); return l; }
var ui = new ClientUI();
var tag = function (text) { return {text: text, shown: text, tip: 'the tip of ' + text,
  html: '<span style="color:#ff9494; font-weight:600;">' + text + '</span>'};};
var two = [tag('Atk ↑2')], six = ['Atk ↑2', 'Def ↓1', 'Spe ↓1', 'SpA ↑1', 'SpD ↓2', 'SpE ↓1'].map(tag);
""" + cut + r"""
var out = [];
function state(l) { return [l.html, l.classes.slice(), l.style.left, l.style.width, l.classes.indexOf('hidden') >= 0]; }
ui.compact = true;                               // a phone held upright
ui._set_tokens_label(make(132), six, '', true);
out.push([labels[0].parentNode.clientWidth, state(labels[0]), F.tokensHtml(six, true, true)]);
ui._set_tokens_label(labels[0], two, '', true);   // one that fits as well: the column keeps the row
out.push([labels[0].style.left, labels[0].style.width, labels[0].html === F.tokensHtml(two, true, true)]);
ui.compact = false;                              // a desk
var ink = U.inkWidth;                            // node has no canvas to measure with: it says so (0), and the
                                                 // overflow is forced here by a width no room holds
ui._set_tokens_label(labels[0], two, '', true);  // a short row takes its tags at its anchor
out.push([state(labels[0]).slice(1), labels[0].html === F.tokensHtml(two, true)]);
U.inkWidth = function () { return 400; };        // a row wider than the room: the elided pill
ui._set_tokens_label(labels[0], six, '', true);
out.push([labels[0].classes.indexOf('wrapped') >= 0, labels[0].html.indexOf('background-color') < 0,
          labels[0].html.indexOf(F.C.PLAIN) >= 0 && labels[0].html.indexOf('Atk ↑2') >= 0]);
U.inkWidth = ink;
ui._set_tokens_label(labels[0], [], '<span class="none"></span>', true);
out.push([labels[0].classes.slice(), labels[0].html]);
ui._set_tokens_label(labels[0], two, '', false);  // a row of the states strip: the tokens as they are
out.push([labels[0].html, F.tokensHtml(two)]);
process.stdout.write(JSON.stringify(out));
""")
        six_html = got[0][2]
        self.assertEqual(got[0][1][1:], [[], '', '', False])   # no wrapped, no left, no width, on show
        self.assertEqual(got[0][1][0], six_html)               # the tags are on it, breaks between them
        self.assertIn('> ', six_html)                          # a join a line may break at
        self.assertNotIn('&nbsp;&nbsp;</span>', six_html)
        self.assertEqual(got[1], ['', '', True])
        desk = got[2]
        self.assertEqual(desk[0][0], [])                       # no wrapped
        self.assertRegex(desk[0][1], r'^-?\d+px$')             # at its anchor, as wide as its tags
        self.assertRegex(desk[0][2], r'^\d+px$')
        self.assertIs(desk[0][3], False)
        self.assertEqual(desk[1], True)
        self.assertEqual(got[3], [True, True, True])           # the desk's pill: plain text (elided on a page,
                                                               # which can measure; the harness cannot)
        self.assertEqual(got[4], [['hidden'], '<span class="none"></span>'])
        self.assertEqual(got[5][0], got[5][1])                 # the states strip: the tokens as they are


# a page of elements with a memory, for the arena themes (web/arena.js): what they ask of a window's elements.
# ``el()`` is an element -- its children and its parent, its attributes, its classes, the properties set on its
# style, what is made in it by ``innerHTML``, and what listens in it --; an element is asked for by its id in the
# subtree it is asked of, by a class in it, by its tag or by an attribute of a given value (``[data-arena="ember"]``),
# and where there is none the answer is none (as in a page)
_ARENA_PAGE = r"""
var ALL = [];
function el(tag) {
  var e = {tag: tag, children: [], parentNode: null, attrs: {}, textContent: '', id: '', classes: [], html: '',
           style: {props: {}, setProperty: function (k, v) { this.props[k] = v; }, removeProperty: function (k) { delete this.props[k]; }}};
  e.classList = {add: function (c) { if (e.classes.indexOf(c) < 0) e.classes.push(c); },
                 remove: function (c) { e.classes = e.classes.filter(function (x) { return x !== c; }); },
                 contains: function (c) { return e.classes.indexOf(c) >= 0; },
                 toggle: function (c, force) {
                   var on = force === undefined ? !e.classList.contains(c) : !!force;
                   if (on) e.classList.add(c); else e.classList.remove(c);
                   return on;
                 }};
  Object.defineProperty(e, 'className', {get: function () { return e.classes.join(' '); },
                                          set: function (v) { e.classes = v ? v.split(/\s+/).filter(Boolean) : []; }});
  Object.defineProperty(e, 'firstChild', {get: function () { return e.children[0] || null; }});
  Object.defineProperty(e, 'nextSibling', {get: function () {
    var at = e.parentNode ? e.parentNode.children.indexOf(e) : -1;
    return at < 0 ? null : e.parentNode.children[at + 1] || null;
  }});
  Object.defineProperty(e, 'innerHTML', {set: function (html) {
    var stack = [e], re = /<(\/?)(\w+)([^>]*)>/g, m, one, found;
    e.html = html;
    e.children = [];
    while ((m = re.exec(html))) {
      if (m[1]) { if (stack.length > 1) stack.pop(); continue; }
      one = el(m[2]);
      if ((found = /class="([^"]*)"/.exec(m[3]))) one.classes.push.apply(one.classes, found[1].split(/\s+/));
      if ((found = /id="([^"]*)"/.exec(m[3]))) one.id = found[1];
      stack[stack.length - 1].appendChild(one);
      if (!/\/\s*>$/.test(m[0]) && !/^(img|br|input)$/.test(m[2])) stack.push(one);
    }
  }});
  e.setAttribute = function (k, v) { e.attrs[k] = String(v); };
  Object.defineProperty(e, 'isConnected', {get: function () { return attached(e); }});   // attached(), said below
  e.offsetWidth = 0;                              // what layout would say (set by a test where it matters)
  e.offsetParent = null;                          // nothing is laid out here: as a page says of an element in nothing on show
  e.removeAttribute = function (k) { delete e.attrs[k]; };
  e.getAttribute = function (k) { return k in e.attrs ? e.attrs[k] : null; };
  e.take = function (c, ref) {                    // the child ``c`` in ``e``: before ``ref`` where there is one, else last
    var at;
    if (c.parentNode) c.parentNode.children.splice(c.parentNode.children.indexOf(c), 1);
    c.parentNode = e;
    at = ref ? e.children.indexOf(ref) : -1;
    e.children.splice(at < 0 ? e.children.length : at, 0, c);
    return c;
  };
  e.appendChild = function (c) { return e.take(c, null); };
  e.insertBefore = function (c, ref) { return ref === c ? c : e.take(c, ref); };   // a node before itself: nothing (as in a page)
  // a node that is not a child is not removed, as in a page (the page is told of an error); and the element that has
  // the focus, in a node going off the page, loses it first -- its ``focusout`` is heard, by it and by its ancestors
  // up to the node, before the node goes
  e.removeChild = function (c) {
    var at, held = PAGE.focused;
    PAGE.focused = null;
    for (var f = held; f; f = f.parentNode) {
      if (f === c) { held.fire('focusout', {relatedTarget: null}); break; }
    }
    at = e.children.indexOf(c);
    if (at < 0) throw new Error('NotFoundError: The node to be removed is not a child of this node');
    e.children.splice(at, 1);
    c.parentNode = null;
    return c;
  };
  e.querySelector = function (selector) { return find(e, selector); };
  e.querySelectorAll = function (selector) {         // the elements under ``e`` that any of the comma-separated selectors names
    var wanted = selector.split(',').map(function (one) { return one.trim(); }), found = [];
    (function walk(one) {
      one.children.forEach(function (kid) {
        if (wanted.some(function (sel) { return named_(kid, sel); })) found.push(kid);
        walk(kid);
      });
    })(e);
    return found;
  };
  e.contains = function (other) { for (; other; other = other.parentNode) if (other === e) return true; return false; };
  e.heard = {};                                  // what listens in e, by event
  e.addEventListener = function (type, fn) { (e.heard[type] = e.heard[type] || []).push(fn); };
  e.removeEventListener = function (type, fn) { e.heard[type] = (e.heard[type] || []).filter(function (one) { return one !== fn; }); };
  e.fire = function (type, event) {             // as a page does: the listeners of the element and of its ancestors, in order
    var ev = event || {};                       // (a click also runs ``onclick`` where it is set, as a real click
    ev.stopPropagation = ev.stopPropagation || function () { ev.stopped = true; };   // bubbles; a stopPropagation ends the walk up)
    (function up(one) {
      (one.heard[type] || []).slice().forEach(function (fn) { fn(ev); });
      if (ev.stopped) return;
      if (type === 'click' && typeof one.onclick === 'function') one.onclick(ev);
      if (one.parentNode) up(one.parentNode);
    })(e);
  };
  e.focus = function () { PAGE.focused = e; };
  ALL.push(e);
  return e;
}
function hears(target) {                         // the page and its window hear events too (a press, a key, a resize)
  target.heard = {};
  target.addEventListener = function (type, fn) { (target.heard[type] = target.heard[type] || []).push(fn); };
  target.removeEventListener = function (type, fn) { target.heard[type] = (target.heard[type] || []).filter(function (one) { return one !== fn; }); };
}
function under(e, test) {
  var i, hit;
  for (i = 0; i < e.children.length; i++) {
    if (test(e.children[i])) return e.children[i];
    if ((hit = under(e.children[i], test))) return hit;
  }
  return null;
}
function find(e, selector) { return under(e, function (one) { return named_(one, selector); }); }
var PAGE = {ids: {}, store: {}, laid: 0, ui: null, desk: false, focused: null};
PAGE.document = {createElement: function (tag) { return el(tag); }, documentElement: el('html'),
                 getElementById: function (id) { return PAGE.ids[id] || null; },
                 querySelector: function (selector) { return PAGE.document.querySelectorAll(selector)[0] || null; },
                 querySelectorAll: function (selector) {
                   var wanted = selector.split(',').map(function (one) { return one.trim(); });
                   return ALL.filter(function (e) {
                     return attached(e) && wanted.some(function (one) { return named_(e, one); });
                   });
                 }};
PAGE.document.body = el('body');
PAGE.document.body.inPage = true;
hears(PAGE.document);
hears(globalThis);
globalThis.document = PAGE.document;
globalThis.localStorage = {getItem: function (k) { return k in PAGE.store ? PAGE.store[k] : null; },
                           setItem: function (k, v) { PAGE.store[k] = String(v); }};
globalThis.matchMedia = function () { return {matches: PAGE.desk, addEventListener: function () {}, addListener: function () {}}; };
globalThis.innerWidth = 1672; globalThis.innerHeight = 941;
function own(id, tag, parent) { var e = el(tag); e.id = id; e.inPage = true; PAGE.ids[id] = e; if (parent) parent.appendChild(e); return e; }
function attached(e) { for (; e; e = e.parentNode) if (e.inPage) return true; return false; }   // in the page: under what the page holds
function named_(e, one) {
  var m;
  return one[0] === '#' ? e.id === one.slice(1)
       : one[0] === '.' ? e.classes.indexOf(one.slice(1)) >= 0
       : one[0] === '[' ? !!(m = /^\[\s*([\w-]+)(?:\s*=\s*"([^"]*)")?\s*\]$/.exec(one)) && (m[2] !== undefined ? e.attrs[m[1]] === m[2] : m[1] in e.attrs)
       : e.tag === one;
}
// a window as the page has it (index.html) before a theme is laid on: the field with the twelve thumbnails in it,
// the battle log with its own head, the toolbar with the round, the prompt and the tools; and, in the lobby's
// header, the selector (as index.html has it: three buttons, Classic pressed, and the menu's button, all disabled).
// It has no last lines of the log (``live_log``, a phone's): where they are, the panel of the other side's team
// stands among them on a phone (``test_the_panel_of_the_other_side_s_team_follows_the_screen`` makes them); where
// there are none it stands at the head of the whole log, as on a desk.  The page is a phone's unless a test says
// otherwise (``PAGE.desk``)
function windowPage() {
  var root = own('window', 'div'), field = own('field_box', 'div', root), log = own('log', 'div', root), bar = own('battle_bar', 'div', root);
  var bg = own('bg', 'div', root), tools = el('div'), toggles = el('div'), img = el('img'), i, box, one;
  var names = ['classic', 'obsidian', 'ember'];
  root.clientWidth = 1000;
  for (i = 0; i < 6; i++) own('mypkm_mini_' + i, 'canvas', field);
  PAGE.ui = {root: root, uid: 1, online: false, client: null, foepkm_mini: [], round_label: PAGE.ids.round_label,
             prompt_label: PAGE.ids.prompt_label, field_box: PAGE.ids.field_box,
             byId: function (id) { return PAGE.ids[id]; }, relayout: function () { PAGE.laid += 1; }};
  for (i = 0; i < 6; i++) PAGE.ui.foepkm_mini.push(own('foepkm_mini_' + i, 'canvas', field));
  PAGE.ui.round_label = own('round_label', 'div');
  PAGE.ui.prompt_label = own('prompt_label', 'div');
  log.appendChild(el('div'));                                        // the log's own head
  bar.appendChild(PAGE.ui.round_label);
  bar.appendChild(PAGE.ui.prompt_label);
  tools.classes.push('bb-tools');
  toggles.classes.push('fx-toggles');
  tools.appendChild(toggles);
  bar.appendChild(tools);
  bar.appendChild(own('battle_menu', 'div'));
  img.setAttribute('src', 'assets/bg.png');
  bg.appendChild(img);
  box = own('lb_arena', 'div');
  for (i = 0; i < names.length; i++) {
    one = el('button');
    one.classes.push('lb-arena-one');
    one.setAttribute('data-arena', names[i]);
    one.setAttribute('aria-pressed', i === 0 ? 'true' : 'false');
    one.disabled = true;
    box.appendChild(one);
  }
  one = el('button');
  one.classes.push('lb-arena-menu');
  one.disabled = true;
  box.appendChild(one);
  // the lobby: its body and its header (the header is what the dock moves into the toolbar of the window on show)
  var lobby = own('lobby', 'div'), body = own('lb_body', 'div', lobby), header = own('lb_header', 'header', lobby);
  header.classes.push('lb-header');
  body.appendChild(el('div'));
  header.appendChild(el('img'));
  header.appendChild(box);
  PBE.config = {names: ['Satoshi', 'BJK']};
  PBE.app = {windows: [{ui: PAGE.ui}]};
}
windowPage();
// the next window in the same element (app.js room: the page's own #window is not made anew): a window of its own,
// with nothing of its own in the element yet
function windowAgain() {
  var ui = {root: PAGE.ids.window, uid: 1, online: false, client: null, round_label: PAGE.ids.round_label,
            prompt_label: PAGE.ids.prompt_label, field_box: PAGE.ids.field_box,
            foepkm_mini: [0, 1, 2, 3, 4, 5].map(function (i) { return PAGE.ids['foepkm_mini_' + i]; }),
            byId: function (id) { return PAGE.ids[id]; }, relayout: function () { PAGE.laid += 1; }};
  PBE.app = {windows: [{ui: ui}]};
  return ui;
}
function named(e) { return e.id || '.' + e.classes.join('.') || e.tag; }
function withSide(e) { return named(e) + (e.attrs['data-side'] ? '[' + e.attrs['data-side'] + ']' : ''); }
function look() {
  var root = PAGE.ids.window, bar = PAGE.ids.battle_bar, img = PAGE.ids.bg.children[0], box = root.querySelector('#ar_foe');
  return {theme: PAGE.document.documentElement.attrs['data-arena-theme'] || null, cls: root.classes.slice(),
          attr: root.attrs['data-arena-theme'] || null,
          src: img.getAttribute('src'), focus: img._focus || null, field: PAGE.ids.mypkm_mini_5.parentNode.children.map(named),
          box: box ? [PAGE.ids.log.children.indexOf(box), box.children.map(named)] : null,
          bar: bar.children.map(withSide), tools: bar.querySelector('.bb-tools').children.map(named),
          switches: PAGE.document.querySelectorAll('.lb-arena-one, .ar-skin').map(function (e) {
            return named(e) + (e.classes.indexOf('ar-skin') >= 0 ? ':' + e.attrs['data-arena'] : '=' + e.attrs['aria-pressed']) +
                   (e.attrs['data-tip'] ? '+tip' : '');
          }), laid: PAGE.laid};
}
function chips() {
  var box = PAGE.ids.window.querySelector('#ar_foe');
  return {sides: PAGE.document.querySelectorAll('.ar-side').filter(function (e) { return e.parentNode !== null; })
                      .map(function (e) { return e.attrs['data-side'] + ':' + e.textContent; }),
          panel: box ? [box.querySelector('.ar-title').textContent, box.querySelector('.ar-who').textContent, box.attrs['data-tip'] || ''] : null};
}
function marks() { return PAGE.ui.foepkm_mini.map(function (e) { return (e.attrs['data-faint'] || '-') + (e.attrs['data-on-field'] || '-'); }); }
// what a state says of the other side: its six, two fainted, the third on the field
var VIEW = {foe_team: [{faint: false}, {faint: true}, {faint: false}, {faint: true}, {faint: false}, {faint: false}],
            foe: {field: [2, 'Victini']}};
"""

_ARENA_FLOW = r"""
var ui = PAGE.ui, A = PBE.arena, out = {}, tool;
out.before = [A.name(), A.remembered()];
A.fit(ui);                                     // the window is built: with no theme on it is as it was, and its toolbar has the selector's button
tool = PAGE.ids.battle_bar.querySelector('.ar-skin');
out.built = look();
PAGE.store[A.SETTING] = JSON.stringify('obsidian');
A.restore();                                   // what the browser kept is what is on
out.on = look();
A.told(ui, '');
out.told = chips();
A.shown(ui, VIEW);
out.shown = marks();
A.set('ember');                                // the other theme: the client's own picture, and what was told of the other side still said
out.ember = [A.name(), A.remembered()].concat(look());
out.emberShown = marks();
A.set('classic');                              // the window as it was, and the choice kept
out.after = [A.name(), A.remembered()].concat(look());
out.afterChips = chips();
out.afterShown = marks();
A.set('obsidian', false);
out.kept = A.remembered();
A.wire(PAGE.document.getElementById('lb_arena'));
out.wired = PAGE.ids.lb_arena.children.map(function (e) { return [e.disabled, e.attrs['data-tip'] || '', e.onclick === undefined]; });
PAGE.ids.lb_arena.children[2].onclick();       // the header's Ember is pressed
out.pressed = [A.name(), A.remembered()].concat(look());
// the window opened after one that was closed with a theme on, in the same element: the theme is taken off before it
// is built, then the one chosen laid on it, and a fourth is opened after that
PAGE.ui = windowAgain();
A.set('classic');
out.reusedOff = look();
A.set('ember');
out.reusedOn = look();
PAGE.ui = windowAgain();
A.fit(PAGE.ui);
out.reusedAgain = look();
"""


def _run_arena(body):
    """What `body` prints, run in node after pbe.js over a page of elements with a memory (``_ARENA_PAGE``) with the
    themes' module loaded after it: ``PBE.arena`` is there to be asked."""
    if _node() is None:
        raise unittest.SkipTest('node is not on the PATH')
    program = _read('pbe.js') + '\n' + _ARENA_PAGE + '\n' + _read('arena.js') + '\n' + body + '\n'
    result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=120, encoding='utf-8')
    if result.returncode != 0:
        raise AssertionError('node failed:\n' + result.stderr[-2000:])
    return json.loads(result.stdout)


TOLD_PANEL = 'Opponent Team: Satoshi. What the battle has told of their Pok\u00e9mon is in each one\u2019s tooltip.'
TIP = ('The look of the battle window. Classic is the window as it was; Obsidian and Ember are the two arena themes. '
       'A battle goes on while it is changed.')
TOLD = {
    'classic': '\u5bf9\u6218\u7a97\u53e3\uff1a\u539f\u6765\u7684\u754c\u9762\u3002\u5bf9\u5c40\u8fdb\u884c\u4e2d\u4e5f\u53ef\u4ee5\u6362\u3002',
    'obsidian': '\u9ed1\u66dc\u7ade\u6280\u573a\uff1a\u51b7\u8272\u3001\u7cbe\u786e\u7684\u5bf9\u6218\u7a97\u53e3\u3002\u5bf9\u5c40\u8fdb\u884c\u4e2d\u4e5f\u53ef\u4ee5\u6362\u3002',
    'ember': '\u4f59\u70ec\u7ade\u6280\u573a\uff1a\u6696\u8272\u7684\u8d5b\u573a\u3002\u5bf9\u5c40\u8fdb\u884c\u4e2d\u4e5f\u53ef\u4ee5\u6362\u3002',
}
STYLE = '\u7ade\u6280\u573a\u98ce\u683c'


def _arena_rules(text):
    """The rules of the themes' style sheet as ``(section, media, selectors, body)``: ``section`` is the number of
    the section a rule stands in (read off its title ``/* ---- N.``; 0 before the first), ``media`` the condition of
    the block of ``@media`` / ``@container`` / ``@supports`` it is in ('' at the top level)."""
    marks = [(m.start(), int(m.group(1))) for m in re.finditer(r'/\* ---- (\d+)\.', text)]
    css = re.sub(r'/\*.*?\*/', lambda m: ' ' * len(m.group(0)), text, flags=re.S)      # the comments out, the offsets kept
    rules = []

    def parse(start, media):
        i = start
        while i < len(css):
            brace = css.find('{', i)
            if brace < 0:
                return len(css)
            prelude, end = css[i:brace].strip(), css.find('}', brace)
            if end < 0:
                return len(css)
            if prelude.startswith(('@media', '@container', '@supports')):
                i = parse(brace + 1, prelude)
            else:
                if not prelude.startswith('@'):
                    rules.append((max([n for pos, n in marks if pos < brace] or [0]), media, prelude, css[brace + 1:end]))
                i = end + 1
            if media:                                # the block's own end: a brace that shuts it before any that opens another
                close, nxt = css.find('}', i), css.find('{', i)
                if nxt < 0 or close < nxt:
                    return close + 1
        return i

    parse(0, '')
    return rules


class ArenaThemeTests(unittest.TestCase):
    """The arena themes, two modern looks of the battle window over the window as it is (``web/arena.js``,
    ``web/arena.css``: Obsidian and Ember, beside the window as it always was): laid on and taken off by a selector of
    three, remembered by the browser; nothing of the battle is touched, nothing is worked out that the battle has not
    told, and nothing of them reaches a page without them.  How they look is looked at in a browser
    (docs/WEB_CLIENT.md, section 4); these are what can be read and run here."""

    def test_the_selector_is_in_the_header_and_cannot_be_pressed_before_the_lobby_is_opened(self):
        """The selector stands in the lobby's header (on every page of the lobby; a phone's page of a battle has no
        header, and a window's toolbar has a button of its own there): three buttons -- Classic, Obsidian, Ember --
        in a group, and a fourth that opens them as a menu on a phone's header; all off and disabled until lobby.js
        opens the lobby, as the lobby's controls are.  The style sheet comes after the client's and the lobby's (its
        rules outrank theirs by the window's id, not by order, but a page is read in order), and the script after
        lobby.js and before app.js, which asks it what the browser kept."""
        html, lobby = _read('index.html'), _read('lobby.js')
        for at, name in enumerate(('classic', 'obsidian', 'ember')):
            self.assertRegex(html, r'<button class="lb-arena-one" type="button" data-arena="%s" aria-pressed="%s" disabled>' % (
                name, 'true' if at == 0 else 'false'))
        self.assertRegex(html, r'<button class="lb-arena-menu" type="button" aria-haspopup="menu" disabled></button>')
        self.assertRegex(html, r'<div id="lb_arena" class="lb-arena" role="group" aria-label="[^"]+">')
        self.assertLess(html.index('id="lb_arena"'), html.index('</header>'))
        self.assertIn("if (PBE.arena) PBE.arena.wire(byId('lb_arena'));", lobby)
        self.assertEqual(_read('lobby.css').count('lb-arena'), 0)          # its looks are the themes' own file's
        self.assertEqual(_read('client.css').count('arena'), 0)

    def test_the_window_asks_whether_there_is_a_theme_before_it_uses_one(self):
        """Four scripts have a hook of the themes in them -- thirteen: the window as it is built, as each message comes
        and as each state is set on it, at every layout (the page's top bar follows the window on show), the page as
        it starts, the lobby as it opens, and the canvas seven times (the field as it is told, the plane a layer
        keeps, the frames of a layer, the backdrop, the ground, the room it is to cover where a theme is on a desk,
        the wash of a terrain it lays there).  The node harnesses of the other tests load their
        own sets of scripts and never the themes': every hook asks whether there is one."""
        hooks, last = 0, ''
        for name in ('battle.js', 'app.js', 'lobby.js', 'fx.js'):
            for line in _read(name).splitlines():
                if 'PBE.arena' not in line or line.lstrip().startswith('//'):
                    continue
                if line.lstrip().startswith('? PBE.arena.cover('):
                    self.assertIn('&& PBE.arena', last)          # the canvas's hook, on two lines: the question is on the first
                else:
                    self.assertRegex(line, r'if \(PBE\.arena|&& PBE\.arena', (name, line))
                    hooks += 1
                last = line
        self.assertEqual(hooks, 13)
        self.assertEqual(set(re.findall(r'PBE\.app\.(\w+)', _read('arena.js'))), {'windows'})   # of the page it handles its windows alone
        for name in ('client.css', 'lobby.css', 'index.html', 'battle.js', 'app.js', 'lobby.js', 'fx.js'):
            self.assertNotIn('data-arena-team', _read(name), name)      # where this side's team stands is the themes' to say
            self.assertNotIn('data-faint', _read(name), name)

    def test_every_rule_of_the_themes_names_them(self):
        """Nothing of the themes reaches a page without them: every rule of arena.css is under a window with a theme
        on (``#window.arena``), the lobby's page of a battle under a theme
        (``[data-arena-theme] #lobby[data-page="battle"]``: the lobby's own pages and a game keep their look), or
        the selector (``.lb-arena`` in the lobby's header, ``.ar-skin`` in a window's toolbar and ``.ar-pop``, the
        menu it opens -- they are on show whatever the selector says, that a theme can be chosen)."""
        css = re.sub(r'/\*.*?\*/', '', _read('arena.css'), flags=re.S)
        scopes = ('#window.arena', '[data-arena-theme', '.lb-arena', '.ar-skin', '.ar-pop', '.ar-one', '.ar-dot')
        selectors = [part.strip() for block in re.findall(r'([^{}]+)\{[^{}]*\}', css) for part in block.split(',')]
        self.assertGreater(len(selectors), 150)
        for selector in selectors:
            self.assertRegex(selector, r'^(?!\s*@)', selector)
            self.assertTrue(any(scope in selector for scope in scopes), selector)
        # the lobby's other pages and a game are never named; the window's own style sheet is not read for them
        self.assertNotIn('[data-page="home"]', css)
        self.assertNotIn('[data-page="center"]', css)
        self.assertNotIn('[data-game', css)

    def test_the_pictures_of_the_arenas_are_files_of_the_page_and_the_only_ones_the_themes_name(self):
        """The pictures of the field under the themes are files of the page (``web/skins/``, served as WebP by the
        server's table of kinds, ``tests/test_web_server.py``): Obsidian's arena and Ember's.  The page itself loads
        none of the themes' files but their script and their style sheet."""
        for name in ('obsidian_arena.webp', 'ember_arena.webp'):
            with open(os.path.join(WEB, 'skins', name), 'rb') as f:
                arena = f.read()
            self.assertEqual((arena[:4], arena[8:12]), (b'RIFF', b'WEBP'), name)
            self.assertGreater(len(arena), 100000, name)
        themes = _read('arena.js')
        self.assertIn("obsidian: {picture: 'skins/obsidian_arena.webp', focus: [0.5, 0.5]},", themes)
        self.assertIn("ember: {picture: 'skins/ember_arena.webp', focus: [0.5, 0.5]},", themes)
        self.assertIn("var CLIENT = 'assets/bg.png';", themes)
        self.assertIn('<img src="assets/bg.png" alt="">', _read('index.html'))
        self.assertNotIn('obsidian_arena', _read('index.html') + _read('client.css') + _read('lobby.css') + _read('battle.js'))
        self.assertNotIn('ember_arena', _read('index.html') + _read('client.css') + _read('lobby.css') + _read('battle.js'))
        self.assertEqual(sorted(os.listdir(os.path.join(WEB, 'skins'))), ['ember_arena.webp', 'obsidian_arena.webp'])

    def test_cover_cuts_the_picture_as_object_fit_does(self):
        """``cover`` is the one mapping of the arena onto the field: the box's own shape cut out of the picture, as
        large as can be, never stretched (what ``object-fit: cover`` does with the ``<img>``), and ``focus`` -- the
        fractions of ``object-position`` -- says how much of what does not fit is cut off the left and the top.  The
        canvas of the animations cuts the same window (``fx.js`` ``_backdrop``), so the picture the page shows and
        the one the canvas draws are one picture; the room shows the whole arena about that window (arena.css).  The
        floor rings of each arena (its own picture; the rings measured once with a grid) land where the canvas
        stands, that the shifts of arena.css put the two Pokémon on them."""
        got = _run_arena(r"""
var A = PBE.arena, out = {};
function lands(name, x, y) {
  var picture = A.THEMES[name].picture === 'skins/obsidian_arena.webp' ? [1728, 910] : [1886, 834];
  var k = 368 / picture[1], cut = A.cover(picture[0], picture[1], 598, 368, A.THEMES[name].focus);
  return [(x - cut[0]) * k, y * k];
}
out.obsidian = {focus: A.THEMES.obsidian.focus, near: lands('obsidian', 450, 731), far: lands('obsidian', 1194, 640)};
out.ember = {focus: A.THEMES.ember.focus, near: lands('ember', 710, 688), far: lands('ember', 1116, 627)};
out.square = A.cover(1886, 834, 400, 400, [0.5, 0.5]);
out.tall = A.cover(1886, 834, 300, 400, [0, 1]);
out.band = A.cover(1886, 834, 1886, 100, [0.2, 0.25]);
out.wide = A.cover(1886, 834, 900, 300, [1, 0.5]);
process.stdout.write(JSON.stringify(out));
""")
        obsidian, ember = got['obsidian'], got['ember']
        self.assertEqual(obsidian['focus'], [0.5, 0.5])
        self.assertEqual(ember['focus'], [0.5, 0.5])
        for where, wanted in ((obsidian['near'], (131.6, 295.6)), (obsidian['far'], (432.5, 258.8)),
                              (ember['near'], (196.2, 303.6)), (ember['far'], (375.3, 276.7))):
            self.assertAlmostEqual(wanted[0], where[0], places=1)
            self.assertAlmostEqual(wanted[1], where[1], places=1)
        for where, wanted in (('square', [526.0, 0, 834, 834]),      # a square: the height's scale, the middle of the width
                              ('tall', [0, 0, 625.5, 834]),           # taller still, looked at from its left edge
                              ('band', [0, 183.5, 1886, 100])):       # flatter than the picture: its whole width, a band of its height a quarter down
            for got_one, wanted_one in zip(got[where], wanted):
                self.assertAlmostEqual(got_one, wanted_one, places=1, msg=where)
            self.assertEqual(len(got[where]), 4, where)
        wide = 300 / (900 / 1886)                               # wider than the picture's own shape: its whole width, the height's middle
        self.assertAlmostEqual(got['wide'][2], 1886, places=6)
        self.assertAlmostEqual(got['wide'][3], wide, places=6)
        self.assertAlmostEqual(got['wide'][1], (834 - wide) / 2, places=6)
        self.assertAlmostEqual(got['wide'][0], 0, places=6)

    def test_the_themes_are_laid_on_and_taken_off_and_the_selector_says_which(self):
        """Over a window of a page with a memory: with no theme on the window is as the page has it, and its toolbar
        has the selector's button already (it is what chooses one).  What the browser kept is restored; Obsidian on,
        the six thumbnails of the other side stand in a panel at the head of the log (the page here has no last lines
        of it: where a phone has them, the panel stands among those -- a test of its own), two chips say who the sides are
        round the round, the arena is the backdrop; Ember keeps the client's own picture with no place of its own
        looked at; a press on Classic takes it all back as it was -- the thumbnails in their places and order, the
        page's own picture -- and the choice is kept (and not where it is not to be).  Each change lays the window out
        again.  The page's own element of a window is used again by the next (app.js ``room``; a window's close
        leaves it as it is): what a theme put into it for the window before is taken out as the next is built, so
        nothing doubles and the thumbnails are where the next window's code looks for them."""
        got = _run_arena(_ARENA_FLOW + "process.stdout.write(JSON.stringify(out));")
        mine = ['mypkm_mini_%d' % i for i in range(6)]
        foes = ['foepkm_mini_%d' % i for i in range(6)]
        bar = ['.ar-side[you]', '.ar-vs', '.ar-side[foe]', 'round_label', 'prompt_label', '.bb-tools']
        tools = ['.fx-button.ar-skin', '.fx-toggles']
        names = ['classic', 'obsidian', 'ember']

        def switches(on, tips=False):
            said = ['.lb-arena-one=' + ('true' if one == on else 'false') + ('+tip' if tips else '') for one in names]
            return said + ['.fx-button.ar-skin:' + on + '+tip']
        off = {'theme': None, 'cls': [], 'attr': None, 'src': 'assets/bg.png', 'focus': None, 'field': mine + foes, 'box': None,
               'bar': ['round_label', 'prompt_label', '.bb-tools', 'battle_menu'], 'tools': tools, 'switches': switches('classic')}
        laid = dict(field=mine, box=[0, ['.ar-head', '.ar-cards']],
                    bar=['.ar-side[you]', '.ar-vs', '.ar-side[foe]', 'round_label', 'prompt_label', '.bb-tools', 'battle_menu'])
        obsidian = dict(off, theme='obsidian', cls=['arena'], attr='obsidian', src='skins/obsidian_arena.webp',
                        focus=[0.5, 0.5], switches=switches('obsidian'), **laid)
        ember = dict(off, theme='ember', cls=['arena'], attr='ember', src='skins/ember_arena.webp',
                     focus=[0.5, 0.5], switches=switches('ember'), **laid)
        told = ['00', '10', '01', '10', '00', '00']          # fainted and on the field, of each of the six: told of each
        self.assertEqual(got['before'], ['classic', ''])
        self.assertEqual(got['built'], dict(off, laid=0))
        self.assertEqual(got['on'], dict(obsidian, laid=1))
        self.assertEqual(got['told'], {'sides': ['you:BJK', 'foe:Satoshi'], 'panel': ['Opponent Team', '\u00b7 Satoshi', TOLD_PANEL]})
        self.assertEqual(got['shown'], told)
        self.assertEqual(got['ember'], ['ember', 'ember'] + [dict(ember, laid=2)])     # laid out again, and kept
        self.assertEqual(got['emberShown'], told)
        self.assertEqual(got['after'], ['classic', 'classic'] + [dict(off, laid=3)])
        self.assertEqual(got['afterChips'], {'sides': [], 'panel': None})
        self.assertEqual(got['afterShown'], ['--'] * 6)       # the marks are the theme's: gone with it
        self.assertEqual(got['kept'], 'classic')
        self.assertEqual(got['wired'], [[False, TOLD[one], False] for one in names] + [[False, STYLE, False]])
        self.assertEqual(got['pressed'], ['ember', 'ember'] + [dict(ember, laid=5, switches=switches('ember', tips=True))])
        # the element a closed window left has all the theme put into it (out.pressed): the next window, whatever the
        # selector says meanwhile, gets the window as the page has it, and then its own theme -- nothing doubles
        off_told = dict(off, switches=switches('classic', tips=True))
        ember_told = dict(ember, switches=switches('ember', tips=True))
        self.assertEqual(got['reusedOff'], dict(off_told, laid=5))        # not laid out again: the theme is not changed for it
        self.assertEqual(got['reusedOn'], dict(ember_told, laid=6))
        self.assertEqual(got['reusedAgain'], dict(ember_told, laid=7))

    def test_the_marks_on_the_other_side_s_team_are_what_the_view_model_says(self):
        """The marks on the other side's thumbnails are what the view model says of each one, nothing more: which
        fainted and which is on the field.  (Where the teams stand -- this side's under the moves, the other's over
        the log -- is the style sheet's since the design of 2026-12-21: the row of team is the client's own.)"""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = windowAgain();
A.set('ember');
A.fit(ui);
A.shown(ui, {foe_team: [{faint: true}, {faint: false}], foe: {field: [1, 'Serperior']}});
out.some = marks();                               // of two told: the first fainted, the second on the field, the rest neither
A.shown(ui, null);
out.nothing = marks();                            // nothing told: nothing fainted, nothing on the field
A.set('classic');
out.off = marks();
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got['some'], ['10', '01', '00', '00', '00', '00'])
        self.assertEqual(got['nothing'], ['00'] * 6)
        self.assertEqual(got['off'], ['--'] * 6)

    def test_the_picture_of_the_other_side_s_pokemon_is_square_on_a_desk(self):
        """Each of the other side's six Pokémon is a canvas of 43 x 43 drawn into the card over it (``index.html``,
        ``battle.js`` ``drawThumb``).  A phone's cards are square; a desk's card is a sixth of the panel wide and 64
        high, and the canvas's box is the card less 10 -- so the picture was stretched to the box's shape, long on a
        wide desk and flat on a narrow one (83 x 52 at 1672, 29 x 52 at 1024: the user's word of 2026-12-22).  On a
        desk the picture is drawn square in its box, as large as it can be, in the middle; a phone's is as it was."""
        html, css = _read('index.html'), _read('arena.css')
        for i in range(6):
            self.assertRegex(html, r'<div id="foepkm_mini_%d" class="pkm-thumb"><canvas width="43" height="43"></canvas></div>' % i)
        self.assertIn('[data-layout="desktop"] #window.arena .ar-foe .pkm-thumb { height: 64px; }', css)
        self.assertIn('#window.arena .ar-foe .pkm-thumb canvas { left: 50%; top: 50%; width: calc(100% - 10px); height: calc(100% - 10px); transform: translate(-50%, -50%); }', css)
        # the one rule that says how the picture lies in that box is a desk's
        self.assertEqual([rule for rule in _arena_rules(css) if 'object-fit' in rule[3]],
                         [(9, '', '[data-layout="desktop"] #window.arena .ar-foe .pkm-thumb canvas', ' object-fit: contain; ')])
        for square in ('[data-layout="tall"] #window.arena .ar-foe .pkm-thumb { width: 36px; height: 36px; justify-self: center; }',
                       '[data-layout="wide"] #window.arena .ar-foe .pkm-thumb { width: 28px; height: 28px; }'):
            self.assertIn(square, css)

    def test_the_bar_leaves_its_number_the_room_the_number_takes(self):
        """The bar of an HP plate fills its track less the room of its percentage: 54 of the client's 150 -- a frame of
        2 on either side, the number beside the bar and the client's 2 between them.  A theme's plate is wider (212,
        236 on a desk) and its number larger (15 and 17 px, bold), and with the same 54 the full bar stood under the
        number -- 20 to 36 px of it on a desk, 2 on a phone held upright under Obsidian, whose bar begins 4 further
        in for its rod (the user's word of 2026-12-22).  Under a theme the page measures each plate -- where its bar
        begins, the label's padding, the widest number ("100.0%") in the label's own type and the same 2 between --
        and says the room on the track (``data-hp-room``) where it is more than the client's 54; ``battle.js``
        ``_hp_apply_bar`` takes it of the track's width
        (``PowerMarkTests.test_the_bar_takes_of_its_track_the_room_the_page_says_of_it``).  Where 54 leaves the
        client's 2 -- every plate of the client's own, a phone on its side, Ember upright -- nothing is said and the
        bar is as it was; nothing is asked with no theme on, nor where the bar is not on show (asked again as the next
        state sets one).  The bars on show are set again when the room changes."""
        got = _run_arena(r"""
var A = PBE.arena, U = PBE.util, out = {}, ui = PAGE.ui, relaid = 0, ink = 63, fonts = [];
function element(left, width) { var e = el('div'); e.offsetLeft = left; e.offsetWidth = width; e.cs = {}; return e; }
// a side's plate as a page lays it out: the track and the label ``width`` wide at ``left``, the bar ``bar`` in from
// the track's edge (null: not on show), the label's padding ``pad``, on a desk's page where ``desk`` is
function plate(left, width, bar, pad, desk) {
  var track = element(left, width), pct = element(left, width), bar_ = bar === null ? null : element(left + bar, 0);
  PAGE.desk = desk;
  if (bar_) bar_.offsetParent = PAGE.ids.field_box;     // on show: placed in the field
  pct.cs.paddingRight = pad + 'px';
  ui.myPivotMaxHP = track; ui.myPivotPct = pct; ui.myPivotHP = bar_;
  ui._hp_relaid = function () { relaid++; };
  return {track: track, pct: pct};
}
globalThis.getComputedStyle = function (e) { return e.cs; };
U.inkWidth = function (text, font) { fonts.push([text, font]); return ink; };
U.fontOf = function (e) { return 'normal 700 15px X'; };
function says(one) { return [one.track.attrs['data-hp-room'] || null, relaid]; }
ui.root.classList.add('arena');                    // a theme is on the window (A.set says which; fit would lay it on)
PAGE.desk = true;
A.set('obsidian');
var t = plate(100, 212, 2, 10, true);              // Obsidian's plate on a desk: the bar 2 in, the number 63 wide
A.shown(ui, null);
out.obsidian = says(t).concat([t.pct.style.width || null]);
A.shown(ui, null);
out.again = says(t);
ink = 40;                                          // a number that leaves the client's 2 (2 + 10 + 40 + 2 = 54): nothing is said
A.shown(ui, null);
out.enough = says(t);
A.set('ember');
ink = 71;
var e = plate(100, 236, 2, 10, true);              // Ember's plate on a desk
A.shown(ui, null);
out.ember = says(e);
A.set('classic');                                  // no theme: the client's own bar, as it was
A.shown(ui, null);
out.client = says(e);
A.set('obsidian');
ink = 46;
var p = plate(40, 150, 6, 4, false);               // a phone held upright: the bar 6 in for the rod, 11 px type
A.shown(ui, null);
out.upright = says(p).concat([p.pct.style.width || null]);
var q = plate(40, 150, 2, 4, false);               // the same phone on its side or under Ember: the bar 2 in, as the client's
A.shown(ui, null);
out.asTheClient = says(q);
var h = plate(100, 212, null, 10, true);           // nothing of this side on the field: its bar is not on show
A.shown(ui, null);
out.hidden = says(h);
delete globalThis.getComputedStyle;                // a page that cannot be measured
A.shown(ui, null);
out.unmeasured = says(h);
out.fonts = fonts.slice(0, 2);
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, {
            'obsidian': ['77', 1, '212px'],       # 2 + 10 + 63 + 2: the bar's edge, the label's padding, the number, the client's 2
            'again': ['77', 1],                   # said once: nothing moved, no bar is set again
            'enough': [None, 2],                  # 54 leaves the 2: the client's own room -- taken off, the bars set again
            'ember': ['85', 3],                   # 2 + 10 + 71 + 2
            'client': [None, 4],
            # (each A.set lays the theme on again, and its dock measures the plate it finds: the fifth setting again is
            # Ember's desk plate, measured under Obsidian; the sixth is the upright one's own)
            'upright': ['58', 6, None],           # 6 + 4 + 46 + 2; a phone's label is the client's own width (none said)
            'asTheClient': [None, 6],             # 2 + 4 + 46 + 2 = 54: as the client's own plate -- nothing said, nothing moved
            'hidden': [None, 6],                  # nothing measured of a bar that is not on show: nothing said, nothing moved
            'unmeasured': [None, 6],
            'fonts': [['100.0%', 'normal 700 15px X'], ['100.0%', 'normal 700 15px X']],
        })

    def test_the_chips_say_who_the_sides_are(self):
        """Against the computer the seats have the names the repository gives them (``/api/config`` ``names``; the
        page sits at its ``uid``); online this side is the login's name and the other side's is read where the
        battle's opening line names both -- the message's log, or what the window shows.  A name that is not known is
        the side's word, and ``named`` says of the other side whether its name is."""
        css = _read('arena.css')
        side = re.search(r'#window\.arena \.ar-side \{([^}]*)\}', css).group(1)
        self.assertIn('flex: 0 1 auto; min-width: 0;', side)               # a login's name has no limit of length
        self.assertIn('display: block; overflow: hidden; text-overflow: ellipsis;', side)
        got = _run_arena(r"""
var A = PBE.arena, out = {}, online = function (name) { return {uid: 0, online: true, client: {username: name}}; };
out.pve = [A.names({uid: 1, online: false}, ''), A.names({uid: 0, online: false}, '')];
out.online = [A.names(online('Ann'), 'The game between Bob and Ann started!\nAnn sent out Pikachu!'),
              A.names(online('Ann'), 'The game between Ann and Bob started!'),
              A.names(online('Ann'), ''),
              A.names({uid: 0, online: true, client: {username: 'Ann'}, log_text: function () { return 'x\nThe game between Bob and Ann started!'; }}, '')];
PBE.config.names = [];
out.unknown = [A.names({uid: 3, online: false}, ''), A.names({uid: 1, online: false}, '')];
PBE.config = null;
out.nothing = A.names({uid: 1, online: false}, '');
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got['pve'], [{'me': 'BJK', 'foe': 'Satoshi', 'named': True}, {'me': 'Satoshi', 'foe': 'BJK', 'named': True}])
        self.assertEqual(got['online'], [{'me': 'Ann', 'foe': 'Bob', 'named': True}, {'me': 'Ann', 'foe': 'Bob', 'named': True},
                                         {'me': 'Ann', 'foe': 'Opponent', 'named': False},   # the line is not at hand
                                         {'me': 'Ann', 'foe': 'Bob', 'named': True}])        # read off what the window shows
        self.assertEqual(got['unknown'], [{'me': 'You', 'foe': 'Opponent', 'named': False}] * 2)
        self.assertEqual(got['nothing'], {'me': 'You', 'foe': 'Opponent', 'named': False})

    def test_a_terrain_is_the_page_s_on_a_desk_and_the_canvas_s_own_on_a_phone_and_without_a_theme(self):
        """What stays on the field: under a theme, on a desk, the canvas draws nothing of a terrain (``soft`` says -1
        of its layer, to web/fx.js) -- the page washes the whole room with its colour and draws rings on the ground
        (``ground``: two from each Pokémon's feet, spreading and fading, one that stands still where less motion is
        asked for) -- and a weather is the canvas's as it is; with no theme on everything is the client's own, and
        on a phone too under a theme (the canvas is the whole room there, and the client's own terrain is right as
        it is).  The window's own element is told the terrain (``field``) only while a theme is on a desk."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, calls = [], stage = {w: 598, h: 368, calm: false,
    layers: [{id: 'common:psychicterrain', clip: {keep: {}}}, {id: 'common:hail', clip: {keep: {}}}],
    sides: {my: {place: [146, 288], zone: [0, 0, 90, 170], sprite: null, top: null, scale: 1},
           foe: {place: [462, 220], zone: [0, 0, 90, 170], sprite: null, top: null, scale: 1}}},
  ctx = {lineWidth: 0, beginPath: function () {}, stroke: function () {},
         ellipse: function (x, y, rx, ry) { calls.push([x, +y.toFixed(3), +rx.toFixed(3), +ry.toFixed(3)]); },
         set strokeStyle(v) { calls.push(v); }};
function draw() { calls = []; A.ground(ctx, stage, 0); return calls; }
out.nothing = [A.soft({id: 'common:grassyterrain'}), A.terrain({id: 'common:psychicterrain'}), A.terrain({id: 'common:hail'}), A.terrain({}), draw()];
var holder = {closest: function () { return PAGE.ids.window; }};
PAGE.desk = true;                               // a desk's page
A.set('obsidian');
out.own = [A.soft({id: 'common:grassyterrain'}), A.soft({id: 'common:hail'}), A.soft({})];
out.obsidian = draw();
stage.calm = true;
out.still = draw();
stage.calm = false;
A.set('ember');
out.ember = draw();
A.field(holder, 'psychicterrain');
out.told = PAGE.ids.window.attrs['data-arena-terrain'];
A.field(holder, null);
out.untold = PAGE.ids.window.attrs['data-arena-terrain'] || null;
A.set('classic');
A.field(holder, 'psychicterrain');
out.noTheme = PAGE.ids.window.attrs['data-arena-terrain'] || null;
// under a theme on a phone too: the canvas draws the terrain itself, the page washes nothing and draws no rings
A.set('ember');
PAGE.desk = false;
out.phone = [A.soft({id: 'common:grassyterrain'}), draw()];
A.field(holder, 'psychicterrain');
out.phoneTold = PAGE.ids.window.attrs['data-arena-terrain'] || null;
PAGE.desk = true;                               // and told again as a desk's
A.field(holder, 'psychicterrain');
out.deskTold = PAGE.ids.window.attrs['data-arena-terrain'] || null;
A.set('classic');
out.client = [A.soft({id: 'common:grassyterrain'}), draw()];
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got['nothing'], [0, True, False, False, []])
        self.assertEqual(got['own'], [-1, 0, 0])
        mine, foe = round(288 + 170 / 3, 3), round(220 + 170 / 3, 3)
        def rings(colour):
            return [[146, mine, 22, 7.48], 'rgba(' + colour + '0.420)', [146, mine, 50, 17], 'rgba(' + colour + '0.210)',
                    [462, foe, 36, 12.24], 'rgba(' + colour + '0.315)', [462, foe, 64, 21.76], 'rgba(' + colour + '0.105)']
        self.assertEqual(got['obsidian'], rings('185,122,240,'))
        self.assertEqual(got['ember'], rings('214,93,147,'))             # the same rings, in Ember's colour
        self.assertEqual(got['still'], [[146, mine, 50, 17], 'rgba(185,122,240,0.300)', [462, foe, 64, 21.76], 'rgba(185,122,240,0.300)'])
        self.assertEqual((got['told'], got['untold'], got['noTheme']), ('psychicterrain', None, None))
        self.assertEqual(got['client'], [0, []])
        self.assertEqual(got['phone'], [0, []])
        self.assertEqual((got['phoneTold'], got['deskTold']), (None, 'psychicterrain'))
        css = _read('arena.css')
        for where in ('#window.arena[data-arena-theme="obsidian"][data-arena-terrain="psychicterrain"] { --arena-wash: rgb(185, 122, 240); }',
                      '#window.arena[data-arena-theme="ember"][data-arena-terrain="psychicterrain"] { --arena-wash: rgb(214, 93, 147); }',
                      # how strong the wash is: said once, for the page's veil and for the canvas's own wash (since 2026-12-23
                      # the canvas is the whole room where a theme is on a desk: the test after the one of the roster's picture)
                      '[data-layout="desktop"] #window.arena[data-arena-terrain] { --arena-veil: 0.12; }',
                      '[data-layout="desktop"] #window.arena .field-room::after { z-index: 0; }',
                      '[data-layout="desktop"] #window.arena #field { z-index: 1; }'):
            self.assertIn(where, css)
        self.assertIn('psychicterrain: [185, 122, 240]', _read('arena.js'))          # the rings and the wash are one colour
        self.assertIn('ember: {psychicterrain: [214, 93, 147]', _read('arena.js'))

    def test_the_canvas_is_the_whole_room_under_a_theme_on_a_desk_and_lays_the_wash_of_a_terrain(self):
        """Under a theme, on a desk, the room of the field is wider than the field (the theme's scene stands on both
        sides of it: the room is --arena-ratio times the field's width), and until 2026-12-23 the canvas of the
        animations was the field and its bleed, clipped by #bg: a weather -- the sandstorm's haze, the rain's drops --
        covered the middle of the room alone, and a bare rectangle was seen where it stopped (the user's word of
        2026-12-22).  The canvas is the room there: ``room`` says which element (web/fx.js ``Stage.cover`` sizes the
        canvas by it, ``view`` what of it is drawn over: ``AnimationTests``), and #bg does not clip it (web/arena.css;
        the room's own overflow does).  With the canvas painting the whole room the page's veil of a terrain would not
        be seen (it stands under the field), so the canvas lays the wash itself there (``wash``): the colour and the
        strength the style sheet gives the veil (--arena-wash, --arena-veil on the window: ``field`` reads them once for
        a terrain under a theme), fading in and out over the veil's 600 ms.  (Before, the room was tinted at its edges
        alone: the veil showed beside the canvas and not under it.)  Elsewhere -- the client's own, a phone's under a
        theme -- the canvas is as it was and the veil is the page's own."""
        css, client = _read('arena.css'), _read('client.css')
        self.assertIn('[data-layout="desktop"] #window.arena[data-fx="on"] #bg { overflow: visible; }', css)
        self.assertIn('[data-fx="on"] #bg { overflow: hidden; }', client)          # the client's own canvas is clipped as it was

        def rule(selector, holds):
            found = [one for one in _arena_rules(css) if one[2] == selector and holds in one[3]]
            self.assertEqual(len(found), 1, selector)
            return found[0]
        veil = rule('[data-layout="desktop"] #window.arena .field-room::after', 'opacity: var(--arena-veil, 0);')
        self.assertEqual(veil[0], 5)                                                # the field's section
        self.assertIn('opacity: var(--arena-veil, 0);', veil[3])
        self.assertIn('transition: opacity 600ms ease;', veil[3])
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = PAGE.ui, room = el('div'), reads = 0, fills = [];
var holder = {closest: function () { return PAGE.ids.window; }};
room.classes.push('field-room');
PAGE.ids.field_box.appendChild(room);
out.noTheme = A.room(holder);
PAGE.desk = true;
A.set('obsidian');
out.desk = [A.room(holder) === room, A.room({})];
A.set('ember');
out.deskEmber = A.room(holder) === room;
PAGE.desk = false;
out.phone = A.room(holder);
PAGE.desk = true;
A.set('classic');
out.off = A.room(holder);
// what the style sheet says of the veil, read off the window for the canvas: once for a terrain under a theme
var win = PAGE.ids.window;
globalThis.getComputedStyle = function (e) { reads++; return {getPropertyValue: function (k) { return e.veilk[k]; }}; };
win.veilk = {'--arena-wash': ' rgb(185, 122, 240)', '--arena-veil': ' 0.12'};
A.set('obsidian');
A.field(holder, 'psychicterrain');
out.read = [JSON.stringify(win._arena_wash), reads];
A.field(holder, 'psychicterrain');
out.readAgain = reads;
A.field(holder, 'grassyterrain');
out.otherTerrain = [JSON.stringify(win._arena_wash), reads];
win.veilk = {'--arena-wash': ' rgba(0, 0, 0, 0)', '--arena-veil': ' 0.12'};
A.field(holder, 'electricterrain');
out.transparent = win._arena_wash;
A.set('ember');                                   // another theme: the same terrain is another colour, read again
win.veilk = {'--arena-wash': ' rgb(224, 199, 131)', '--arena-veil': ' 0.12'};
A.field(holder, 'electricterrain');
out.ember = [JSON.stringify(win._arena_wash), reads];
A.field(holder, null);
out.gone = [win._arena_wash, win._arena_wash_of];
delete globalThis.getComputedStyle;               // a page that cannot be asked: no wash is the canvas's
A.field(holder, 'psychicterrain');
out.unmeasured = win._arena_wash;
// the wash itself: the canvas's where the canvas is the room, fading in and out over 600 ms
var ctx = {fillStyle: '', globalAlpha: 1,
           fillRect: function (x, y, w, h) { fills.push([this.fillStyle, Math.round(this.globalAlpha * 1000) / 1000, x, y, w, h]); }};
var stage = {holder: holder, room: true, view: [-52, -1, 650, 369]};
globalThis.getComputedStyle = function (e) { return {getPropertyValue: function (k) { return e.veilk[k]; }}; };
win.veilk = {'--arena-wash': ' rgb(185, 122, 240)', '--arena-veil': ' 0.12'};
A.set('obsidian');
A.field(holder, 'psychicterrain');
A.wash(ctx, stage, 1000); out.start = fills.slice(); fills.length = 0;    // it begins here: nothing is laid yet
A.wash(ctx, stage, 1300); out.half = fills.slice(); fills.length = 0;     // half way: 0.06
A.wash(ctx, stage, 1600); out.full = fills.slice(); fills.length = 0;     // the veil's strength: 0.12
A.field(holder, null);                                                    // the terrain is gone: it fades out
A.wash(ctx, stage, 1700); A.wash(ctx, stage, 2000); out.fading = fills.slice(); fills.length = 0;
A.wash(ctx, stage, 2300); out.out = fills.slice();
stage.room = false;                                                       // the canvas is not the room: the veil is the page's
A.field(holder, 'psychicterrain'); fills.length = 0;
A.wash(ctx, stage, 3000); A.wash(ctx, stage, 3600); out.notTheRoom = fills.slice();
stage.room = true; PAGE.desk = false;                                     // a phone's page: no theme lays a wash
fills.length = 0;
A.wash(ctx, stage, 3700); A.wash(ctx, stage, 4400); out.phoneWash = fills.slice();
process.stdout.write(JSON.stringify(out));
""")
        purple = ['rgb(185,122,240)', 0.12, -52, -1, 702, 370]
        self.assertEqual(got, {
            'noTheme': None, 'desk': [True, None], 'deskEmber': True, 'phone': None, 'off': None,
            'read': ['{"rgb":[185,122,240],"a":0.12}', 1],
            'readAgain': 1,                          # the same terrain under the same theme: not asked again
            'otherTerrain': ['{"rgb":[185,122,240],"a":0.12}', 2],
            'transparent': None,                     # the style sheet says no colour of this terrain: no wash
            'ember': ['{"rgb":[224,199,131],"a":0.12}', 4],
            'gone': [None, None], 'unmeasured': None,
            'start': [],                             # 0 of it: nothing is laid
            'half': [['rgb(185,122,240)', 0.06, -52, -1, 702, 370]],
            'full': [purple],
            'fading': [purple, ['rgb(185,122,240)', 0.06, -52, -1, 702, 370]],
            'out': [],
            'notTheRoom': [], 'phoneWash': [],
        })
        # the frame asks the wash of the theme after the scene and before what stays on the field
        frame = re.search(r'Stage\.prototype\.frame = function \(now\) \{(.*?)\n  \};', _read('fx.js'), re.S).group(1)
        self.assertRegex(frame, r"this\._backdrop\(ctx, cam\);\n    if \(PBE\.arena\) PBE\.arena\.wash\(ctx, this, now\);[^\n]*\n"
                                 r"    for \(i = 0; i < this\.layers\.length; i\+\+\) this\._tick\(this\.layers\[i\], now\);")

    def test_the_top_bar_the_banner_the_menu_and_the_labels_of_the_plates(self):
        """On a desk (what ``matchMedia`` says) the toolbar of the window on show is the page's top bar: the lobby's
        header is moved into the toolbar -- the toolbar never leaves the window's own element, so the window's
        ``byId`` keeps finding its widgets (the first design moved the toolbar into the header, and the window lost
        its tools while it was still being built) -- and the lobby carries ``ar-docked``, its grid one row fewer.
        Ember lays the names and the round over the field as its banner and stands its navigation in the battle's
        own menu; the pieces go home when the theme leaves or the page stops being a desk's.  And the percentage of
        an HP row reads at the right end of its track: the label is as wide as the track is (a desk's: on a phone the
        rows are the client's own, where the label already reads past the bar)."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = PAGE.ui, header = PAGE.ids.lb_header, lobby = PAGE.ids.lobby;
function barLook() {
  return {headerInBar: header.parentNode === PAGE.ids.battle_bar, bar: PAGE.ids.battle_bar.children.map(named),
          winCls: PAGE.ids.window.classes.indexOf('ar-docked') >= 0, lobbyCls: lobby.classes.indexOf('ar-docked') >= 0,
          menu: PAGE.ids.battle_menu.children.map(named),
          fieldKids: PAGE.ids.field_box.children.map(named),
          banner: (function (row) { return row && row.firstChild ? row.children.map(named).concat(row.firstChild.children.map(named)) : null; })(PAGE.ids.field_box.children[0])};
}
A.wire(PAGE.ids.lb_arena);
A.set('obsidian');
out.still = barLook();                          // a phone's page: nothing moves
PAGE.desk = true;
A.fit(ui);
out.docked = barLook();
A.told(ui, '');                                 // the chips say who the sides are, in the bar
out.chips = PAGE.document.querySelectorAll('.ar-side').map(function (e) { return e.textContent; });
A.set('ember');
out.ember = barLook();
out.emberNames = [PAGE.ui._arena_chips[0].textContent, PAGE.ui.round_label.textContent, PAGE.ui._arena_chips[2].textContent];
// the label of a plate reads at the track's right end: the track 212 wide says so on the label
PAGE.ids.myPivotMaxHP = el('div');
PAGE.ids.myPivotPct = el('div');
PAGE.ids.myPivotMaxHP.offsetWidth = 212;
ui.myPivotMaxHP = PAGE.ids.myPivotMaxHP;
ui.myPivotPct = PAGE.ids.myPivotPct;
A.shown(ui, VIEW);
out.label = PAGE.ids.myPivotPct.style.width;
PAGE.desk = false;                              // a phone's page: its rows are the client's own -- a width said on a desk is taken back
A.shown(ui, VIEW);
out.labelPhone = PAGE.ids.myPivotPct.style.width || '';
PAGE.desk = true;
A.set('classic');
out.home = barLook();
out.homeChips = PAGE.document.querySelectorAll('.ar-side').filter(function (e) { return e.parentNode !== null; }).length;
process.stdout.write(JSON.stringify(out));
""")
        mine6 = ['mypkm_mini_%d' % i for i in range(6)]
        chipsBar = ['.ar-side', '.ar-vs', '.ar-side', 'round_label', 'prompt_label', '.bb-tools', 'battle_menu']
        bareBar = ['round_label', 'prompt_label', '.bb-tools', 'battle_menu']
        self.assertEqual(got['still'], {'headerInBar': False, 'bar': chipsBar, 'winCls': False, 'lobbyCls': False,
                                        'menu': [], 'fieldKids': mine6, 'banner': None})
        self.assertEqual(got['docked'], {'headerInBar': True, 'bar': ['lb_header'] + chipsBar, 'winCls': True, 'lobbyCls': True,
                                         'menu': [], 'fieldKids': mine6, 'banner': None})
        self.assertEqual(got['chips'], ['BJK', 'Satoshi'])
        self.assertEqual(got['ember']['bar'], ['lb_header', '.ar-vs', '.bb-tools', 'battle_menu'])
        self.assertEqual(got['ember']['menu'], ['.action.ar-nav', '.action.ar-nav', '.action.ar-nav', '.ar-nav-line'])
        self.assertEqual(got['ember']['fieldKids'][0], '.ar-banner-row')
        self.assertEqual(got['ember']['banner'], ['.ar-banner', 'prompt_label', '.ar-side', 'round_label', '.ar-side'])
        self.assertEqual(got['label'], '212px')
        self.assertEqual(got['labelPhone'], '')
        self.assertEqual(got['home'], {'headerInBar': False, 'bar': bareBar,
                                       'winCls': False, 'lobbyCls': False, 'menu': [], 'fieldKids': mine6 + ['foepkm_mini_%d' % i for i in range(6)], 'banner': None})
        self.assertEqual(got['homeChips'], 0)

    def test_the_field_is_fitted_under_embers_banner_and_the_banner_s_names_are_centred(self):
        """Ember's banner stands over the room in the field's box (50 with its 10 of margins, and the gap of a row), and
        the field is fitted under it: ``battle.js`` ``_fit_field`` takes of the box's height whatever rows stand before
        the room -- the client's own box has the room first, and nothing is taken there -- and under Ember on a desk
        the strip of the states takes none (it stands over the room: ``--states-take-room`` is ``no`` there; the
        client's own rule says ``yes`` and stays).  Until 2026-12-23 the banner was not taken and the strip was: the
        room's bottom stood under the "Moves" title, 3 px on a desk of 1672 x 941 (18 at the first delivery:
        ``docs/PENDING_ISSUES.md`` had it as 205).  And the two names of the banner read in the middle of their own
        halves: the banner is three columns with the outer two as wide, and each name is centred in its column (the
        user's word of 2026-12-22: left-aligned, they were)."""
        got = _run({}, _FIT_BODY, _read('battle.js') + _FIT_PAGE)
        fitted = ['fitted']
        self.assertEqual(got, {
            'client': ['0.967', fitted],               # (400 - 34 - 8) / 370: as it was
            'stripFirst': ['0.967', fitted],           # once, wherever the strip stands
            'bare': ['0.967', fitted],                 # nothing over the room: nothing taken
            'ember': ['0.897', fitted],                # (400 - 50 - 2 - 8 - 8) / 370: the banner and its gap
            'both': ['0.783', fitted],                 # (400 - 68 - 42) / 370
            'stripBetween': ['0.783', fitted],         # the strip takes its room once, wherever it stands
            'emberWide': ['1.413', fitted],            # 848 / 600: the width's
        })
        css = _read('arena.css')

        def body_of(selector):
            found = [rule[3] for rule in _arena_rules(css) if rule[2] == selector]
            self.assertEqual(len(found), 1, selector)
            return found[0]
        self.assertIn('--states-take-room: no;', body_of('[data-layout="desktop"][data-arena-theme="ember"] #window.arena.fitted'))
        # the strip it speaks of does stand over the room there (absolute, under the banner's row)
        strip = body_of('#window.arena[data-arena-theme="ember"] .cond-panel')
        self.assertRegex(strip, r'position: absolute;')
        self.assertIn('top: 68px;', strip)              # the banner's 60 and the gap of 8
        self.assertIn('text-align: center;', body_of('[data-arena-theme="ember"] #window.arena .ar-banner .ar-side'))
        self.assertRegex(body_of('[data-arena-theme="ember"] #window.arena .ar-banner'), r'grid-template-columns: 1fr auto 1fr;')
        self.assertIn('[data-layout="desktop"] #window.fitted { --states-take-room: yes; grid-template-columns: max(var(--fw), 460px) minmax(300px, 680px); justify-content: center; }',
                      _read('client.css'))

    def test_the_selector_is_one_button_on_a_phone_and_the_header_gives_way_under_380(self):
        """A phone's page of a battle has no lobby header (lobby.css), so a window's toolbar has a button of the
        selector there, on show on the two phone layouts alone and under every look (without it a battle under the
        classic look could not be changed from a phone); on a desk the header's is at hand (and on a phone's header,
        which has room for one button, it opens the three as a menu).  Narrower than 380 the header has no room for
        it beside the rest (measured at 360: 369 wanted of 348) and it is not on show -- but on a page with a theme
        on, where the engine's badge stands back for it (as it does for a battle on a desk): nothing else of the
        header gives way.

        Held upright the button stands in the first line of the toolbar after the way back, over the room the round
        badge leaves (its column is as wide as the badge), and takes none of the width of the tools': on the
        narrowest phones the client's four buttons and the menu's figure fill what is left of the line once the mode
        is said (measured at 360: 165 of 186), and beside them the button pushed the menu's figure 7 px out of the
        window.  The toolbar keeps the client's own badge and buttons there: the badge with the design's own figure
        was 129 wide for 82, and pushed the tools 47 px out of the window."""
        css, arena = _read('arena.css'), _read('arena.js')
        self.assertIn('.ar-skin { display: none; }', css)
        self.assertIn('[data-layout="tall"] .ar-skin, [data-layout="wide"] .ar-skin { display: inline-flex; }', css)   # whatever the look
        self.assertIn('[data-layout="tall"] .ar-skin {\n  position: absolute; left: 38px; top: 4px;\n  width: 26px; height: 26px; padding: 0;\n}', css)
        self.assertIn('@media (max-width: 959px), (max-height: 559px) {\n  .lb-arena { width: 36px; height: 36px; padding: 0;', css)
        self.assertIn('  .lb-arena-one { display: none; }\n  .lb-arena-menu { display: inline-flex; }\n}', css)
        self.assertIn('@media (max-width: 379px) {\n  .lb-arena { display: none; }\n  [data-arena-theme] .lb-arena { display: inline-flex; }\n'
                      '  [data-arena-theme] #lobby .lb-badge { display: none; }\n}', css)
        self.assertIn("make('button', 'fx-button ar-skin')", arena)      # a button of the toolbar's toggles
        self.assertIn("if (PBE.arena) PBE.arena.wire(byId('lb_arena'));", _read('lobby.js'))
        lobby = _read('lobby.css')
        self.assertEqual(lobby.count('@media (max-width: 379px)'), 0)   # the lobby's own style sheet is not touched
        self.assertIn('#lobby[data-page="battle"] .lb-header, #lobby[data-page="battle"] .lb-status { display: none; }', lobby)
        self.assertEqual(css.count('.fx-toggles {'), 0)                       # the toggles' one rule shares the tools'
        self.assertIn('[data-layout="desktop"] #window.arena .fx-toggles, [data-layout="desktop"] #window.arena .bb-tools { gap: 6px; }', css)
        # the menu's words: the lobby's for the lobby, the battle window's for the window
        self.assertIn("zh: {style:", arena)
        self.assertIn("en: {style: 'Arena style', classic: 'Classic', obsidian: 'Obsidian', ember: 'Ember'}", arena)
        at = TIP.index('themes. A battle')                               # the tooltip, in two lines of the source
        self.assertIn(TIP[:at] + "' +\n            '" + TIP[at:], arena)


    def test_the_panel_of_the_other_side_s_team_follows_the_screen(self):
        """Where the panel of the other side's team stands is the screen's: on a desk at the head of the whole log,
        over its own head; on a phone -- the whole log is a sheet there, shut -- under the head of the last lines of
        the log, over the lines themselves.  It is put there as the theme is laid on (2026-12-21: on a phone it was
        made and never put anywhere, and the other side's six were not on the page at all), and it follows as the
        page changes from the one to the other (battle.js ``relayout`` asks ``dock``), the six thumbnails in it
        wherever it goes.  The theme off, it is gone."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = windowAgain(), root = PAGE.ids.window, log = PAGE.ids.log;
// the last lines of the log, as index.html has them on a phone: a head and the lines
var live = own('live_log', 'div', root), head = el('div'), lines = el('div');
head.classes.push('ll-head');
lines.classes.push('ll-lines');
live.appendChild(head);
live.appendChild(lines);
function place() {
  var box = root.querySelector('#ar_foe');
  return box ? [box.parentNode.id, box.parentNode.children.indexOf(box), box.parentNode.children.map(named),
               box.querySelector('.ar-cards').children.map(named)] : null;
}
PAGE.desk = false;                               // a phone's page
A.set('obsidian');
out.phone = place();
PAGE.desk = true;                                // the page is laid out as a desk's: the panel goes over the whole log
A.dock(ui);
out.desk = place();
PAGE.desk = false;
A.dock(ui);
out.back = place();
A.set('classic');
out.off = place();
PAGE.desk = true;                                // the other theme, laid on a desk's page this time: there from the first
A.set('ember');
out.deskFirst = place();
A.set('classic');
process.stdout.write(JSON.stringify(out));
""")
        foes = ['foepkm_mini_%d' % i for i in range(6)]
        on_phone = ['live_log', 1, ['.ll-head', 'ar_foe', '.ll-lines'], foes]
        on_desk = ['log', 0, ['ar_foe', '.'], foes]                 # the log's own head under it, a plain div
        self.assertEqual(got, {'phone': on_phone, 'desk': on_desk, 'back': on_phone, 'off': None, 'deskFirst': on_desk})

    def test_a_tap_on_the_other_side_s_roster_does_not_open_the_log(self):
        """On a phone the panel of the other side's team stands inside the last lines of the log, whose whole
        area opened the log sheet when tapped -- a tap on one of the six thumbnails opened it too (the user's
        word 2026-12-21).  Only the strip's own text opens the log: the panel keeps the tap to itself
        (web/arena.js ``foe_box`` stops it from bubbling), and it keeps it on a desk's page too, where it
        stands over the whole log.  What the strip itself is tapped, the log opens as before."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = windowAgain(), root = PAGE.ids.window;
var live = own('live_log', 'div', root), head = el('div'), lines = el('div');
head.classes.push('ll-head');
lines.classes.push('ll-lines');
live.appendChild(head);
live.appendChild(lines);
var opened = 0;
live.onclick = function () { opened += 1; };     // as battle.js wires the strip of a phone
function tap(e) { var was = opened; e.fire('click', {target: e}); return opened - was; }
PAGE.desk = false;                               // a phone's page: the panel stands in the strip
A.set('obsidian');
var box = root.querySelector('#ar_foe');
out.tapThumb = tap(box.querySelector('.ar-cards').children[0]);
out.tapHead = tap(box.querySelector('.ar-head'));
out.tapCards = tap(box.querySelector('.ar-cards'));
out.tapLines = tap(lines);
out.tapStripHead = tap(head);
out.tapStrip = tap(live);
PAGE.desk = true;
A.dock(ui);                                      // a desk's page: the panel stands over the whole log
out.tapPanelOnDesk = tap(box);
out.tapLogOnDesk = tap(PAGE.ids.log);
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, {'tapThumb': 0, 'tapHead': 0, 'tapCards': 0, 'tapLines': 1, 'tapStripHead': 1,
                               'tapStrip': 1, 'tapPanelOnDesk': 0, 'tapLogOnDesk': 0})

    def test_the_states_of_the_field_are_marked_empty_from_the_client_s_own_marks(self):
        """The strip of the field's states is taken off while nothing is on it (``ar-cond-empty``, web/arena.css):
        the mark is read off the client's own -- a row it has not marked empty and that says something is on -- and
        never off what is laid out.  A strip taken off lays out nothing of its own: read off layout, the mark kept
        the strip off for good once it was set (2026-12-21: on a phone held on its side a terrain never showed)."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = PAGE.ui, panel = own('cond_panel', 'div', PAGE.ids.window), rows = [], group, names;
names = ['cond_field', 'cond_my', 'cond_foe'];
for (var i = 0; i < 3; i++) {                     // as index.html has it: three rows, each its caption and its value
  group = el('span');
  group.classes.push('cond-group');
  group.classList.add('empty');
  panel.appendChild(group);
  rows.push([group, own(names[i], 'div', group)]);
  rows[i][1].classes.push('cond-value');
}
function marked() { A.shown(ui, VIEW); return panel.classList.contains('ar-cond-empty'); }   // nothing here has a place: no row is laid out
A.set('obsidian');
out.allEmpty = marked();
rows[2][0].classList.remove('empty');            // the client's mark is off a row that says nothing but space
rows[2][1].textContent = '   ';
out.nothingSaid = marked();
rows[2][1].textContent = 'Electric Terrain 4';   // the row the client left unmarked says something now
out.something = marked();
rows[2][1].textContent = '';                     // the terrain is gone: the client marks the row empty again
rows[2][0].classList.add('empty');
out.again = marked();
A.set('classic');
out.off = panel.classList.contains('ar-cond-empty');
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, {'allEmpty': True, 'nothingSaid': True, 'something': False, 'again': True, 'off': True})

    def test_the_menu_of_the_selector_closes_once(self):
        """The menu the toolbar's button opens on a phone closes as a look is chosen, and gives the keyboard's focus
        back to the button.  The menu's own focus leaving it asks to close it again -- a page takes the focus from
        the element of a node as the node goes off the page -- and a second closing of a menu already closed does
        nothing: the first took the node off the page a second time, and the page was told of an error each time a
        look was chosen from a phone's toolbar (2026-12-21).  What it heard -- a press elsewhere, a key, the window
        changing its size -- it stops hearing as it closes (the resize was heard for good before).  The look chosen
        is on, and the button says which."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = windowAgain(), button, menu;
A.fit(ui);                                       // the window is built: its toolbar has the selector's button, whatever the look
button = PAGE.ids.battle_bar.querySelector('.ar-skin');
button.getBoundingClientRect = function () { return {left: 40, top: 8, right: 66, bottom: 34}; };
function listening() {                      // what the page and its window hear: a press, a key, a resize
  return [PAGE.document.heard.pointerdown.length, PAGE.document.heard.keydown.length, globalThis.heard.resize.length];
}
function page() { return PAGE.document.body.children.map(named); }
button.onclick();                                // a phone: the menu opens by the button, and its first item has the focus
out.opened = [page(), listening(), PAGE.focused.attrs['data-arena']];
menu = PAGE.document.body.children[0];
out.words = menu.children.map(function (one) { return one.textContent; });
out.item = menu.children[1].getAttribute('role');
menu.children[1].onclick();                      // Obsidian is chosen: the menu goes, and the focus is back on the button
out.chosen = [page(), listening(), PAGE.focused === button, A.name(), button.attrs['data-arena'], button.attrs['aria-label']];
button.onclick();
out.openedAgain = [page(), listening(), PAGE.focused.attrs['data-arena']];
PAGE.document.heard.keydown[0]({key: 'Escape'}); // Escape closes it the same way
out.escaped = [page(), listening(), PAGE.focused === button];
button.onclick();
PAGE.document.heard.pointerdown[0]({target: PAGE.ids.window});   // a press elsewhere: closed, and the button is not given the focus
out.away = [page(), listening(), PAGE.focused === button];
process.stdout.write(JSON.stringify(out));
""")
        three = ['.ar-pop']
        self.assertEqual(got['opened'], [three, [1, 1, 1], 'classic'])       # the look that is on has the focus, in the menu's words
        self.assertEqual(got['words'], ['Classic', 'Obsidian', 'Ember'])
        self.assertEqual(got['item'], 'menuitemradio')
        self.assertEqual(got['chosen'], [[], [0, 0, 0], True, 'obsidian', 'obsidian', 'Arena style: Obsidian'])
        self.assertEqual(got['openedAgain'], [three, [1, 1, 1], 'obsidian'])
        self.assertEqual(got['escaped'], [[], [0, 0, 0], True])
        self.assertEqual(got['away'], [[], [0, 0, 0], False])

    def test_ember_s_navigation_is_the_battle_menu_s_on_a_desk_alone(self):
        """Ember has no icon rail on a desk: the lobby's navigation stands in the battle's own menu.  A desk's alone:
        a phone has the lobby's tabs at the foot of the screen all through a battle, and once the battle is over its
        menu is a row of the toolbar -- on its side the three more actions there stood over the tools (seen
        2026-12-21 at 800 x 360).  The navigation follows the screen as the banner does."""
        got = _run_arena(r"""
var A = PBE.arena, out = {}, ui = windowAgain(), menu = PAGE.ids.battle_menu;
function nav() { return menu.children.map(named); }
PAGE.desk = false;                               // a phone's page from the start
A.set('ember');
out.phone = nav();
PAGE.desk = true;
A.dock(ui);
out.desk = nav();
PAGE.desk = false;
A.dock(ui);
out.phoneAgain = nav();
PAGE.desk = true;
A.dock(ui);
out.deskAgain = nav();
A.set('classic');
A.dock(ui);
out.off = nav();
process.stdout.write(JSON.stringify(out));
""")
        desk = ['.action.ar-nav', '.action.ar-nav', '.action.ar-nav', '.ar-nav-line']
        self.assertEqual(got, {'phone': [], 'desk': desk, 'phoneAgain': [], 'deskAgain': desk, 'off': []})

    def test_the_measures_of_a_desk_stay_on_a_desk_and_a_phone_keeps_the_client_s(self):
        """Held upright and on its side the window is the client's own layout, to the pixel: a theme lays its
        colours, its type and its small shape on it.  So every measure the style sheet gives one of the window's
        parts -- the cards, the plates, the toolbar, the log -- stands under ``[data-layout="desktop"]`` or the
        desk's media query, and from the phone section on a measure stands under a phone's layout or that query.
        (2026-12-21: the themes' cards, buttons and plates stood on a phone as on a desk -- a team card 76 high
        for the client's 46, the menu's figure pushed out of the window, the plates under a shift of the canvas --
        and two of the phone section's rules reached the desk, and made Ember's name plates 14 for their 18.)
        What the theme makes itself -- the roster's thumbnails, a pseudo-element it fills in, the scrollbar's parts,
        a docked bar -- is its own on every screen.  How it looks is looked at in a browser (docs/WEB_CLIENT.md,
        section 4)."""
        css = _read('arena.css')
        parts = ('.move', '.m-name', '.m-sub', '.m-pp', '.slot', '.field-caption', '.hp-track', '.hp-bar', '.hp-pct', '.power',
                 '.panel-head', '.ph-title', '.log-view', '.log-head', '.log-round', '.ll-', '.live-log', '.fx-button', '.bb-btn',
                 '.bb-mode', '.battle-bar', '#battle_bar', '.battle-log', '.cond-', '.field-room', '.field-box', '.pkm-thumb',
                 '.pkm-badges', '.round-badge', '.turn-prompt', '.menu-pop', '.action', '.slot-label', '.log-grip')
        measure = re.compile(r'(?:^|;)\s*(?:width|height|min-height|min-width|max-width|padding|margin|gap|row-gap|column-gap|font-size'
                             r'|line-height|top|left|right|bottom|inset|translate|flex-basis|grid-template-columns|grid-template-rows)'
                             r'(?:-(?:top|right|bottom|left|inline|block|start|end))?\s*:')
        rules = _arena_rules(css)
        self.assertGreater(len(rules), 300)
        stray = []
        for section, media, selectors, body in rules:
            if not measure.search(';' + body):
                continue
            for selector in selectors.split(','):
                selector = selector.strip()
                if not any(part in selector for part in parts) or '.ar-foe' in selector:
                    continue                                    # not a part of the window; the roster's own thumbnails
                if ('::' in selector and re.search(r'content:\s*(?!none)', body)) or '::-webkit-scrollbar' in selector:
                    continue                                    # what the theme makes itself
                desk = 'min-width: 960px' in media or '[data-layout="desktop"]' in selector or '.ar-docked' in selector
                phone = 'min-width: 960px' in media or '[data-layout="tall"]' in selector or '[data-layout="wide"]' in selector
                if section < 11 and not desk:
                    stray.append(("a desk's measure off a desk", selector))
                elif section >= 11 and not phone:
                    stray.append(('a measure of the phone section off a phone', selector))
        self.assertEqual(stray, [])
        # and what the phone section says of the client's own layout: the field's two edge columns close (the twelve
        # thumbnails are not on a theme's field), the room is the client's box with a ring outside it for an edge,
        # and the last lines of the log keep room for the panel over them
        for rule in ('[data-layout="tall"] #window.arena #field { grid-template-columns: 0 150px minmax(0, 1fr) 0; }',
                     '[data-layout="tall"] #window.arena #live_log { min-height: 130px; }'):
            self.assertIn(rule, css)
        room = re.search(r'\[data-layout="wide"\] #window\.arena \.field-room, \[data-layout="tall"\] #window\.arena \.field-room \{([^}]*)\}', css)
        self.assertIn('border: 0; box-shadow: 0 0 0 1px var(--arena-edge);', room.group(1))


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
            from PyQt5.QtGui import QFontInfo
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
    """What is left of format.js against the Python it ports: how a row of tokens is written as HTML
    (``ui/format.py`` ``_tokens_html``, ``_tokens_tip``), the look of the turn prompt, the colour of an
    HP bar, the key of a move.  Until batch 4h of the refactor (2026-12-10) format.js was a port of
    ``ui/format.py``'s wording as well -- what is on a Pokémon, on the field and on a side, the name
    tag, the hover texts, the turn prompt -- and this class ran both on the same cases; since the
    batch the page's window is set from view models the server works out for each message
    (``app/web_server.py`` ``PageView``), and those cases are kept against Python alone
    (``tests/test_ui_presenter.py`` ``WordingCases``)."""

    @classmethod
    def setUpClass(cls):
        try:
            from tests.test_ui_status import _pkm
        except ImportError:
            raise unittest.SkipTest('PyQt5 is not installed')
        cls.pkm = staticmethod(_pkm)

    def _run(self, input, body):
        return _run(input, body)

    # ---- a row of tokens ----------------------------------------------------------------------

    def test_the_tags_of_a_pokemon_are_each_on_their_own_ground_as_in_the_window(self):
        """A row of tags, as the badges of a Pokémon on the field are (``tagged``): each on a ground of its own
        -- a status condition in its colour, the rest on a dark tag -- and nothing round the row.  The same
        on the page as in the window (``ui/format.py``: ``_tokens_html``)."""
        from ui.format import _TAG_GROUND, _pivot_tokens, _tokens_html
        cases = [{}, {'status': 'brn'}, {'status': 'psn', 'stat_lv': {'atk': -2, 'spe': 1}, 'vstatus': {'taunt': 3}},
                 {'stat_lv': {'atk': 2}, 'vstatus': {'confusion': 2}}]
        pkms = [self.pkm('Pikachu', 1, **case) for case in cases]
        tokens = [_pivot_tokens(pkm) for pkm in pkms]           # what the server sends: a token is [text, tip, html]
        got = self._run({'tokens': [_py_tokens(t) for t in tokens]}, "process.stdout.write(JSON.stringify(INPUT.tokens.map(function (row) {"
                                 " var t = row.map(function (r) { return {text: r[0], tip: r[1], html: r[2]}; });"     # battle.js tokensOf
                                 " return [F.tokensHtml(t), F.tokensHtml(t, true)]; })));")
        for pkm, token, (plain, tagged) in zip(pkms, tokens, got):
            self.assertEqual((plain, tagged), (_tokens_html(token), _tokens_html(token, tagged=True)), pkm.get('status'))
        self.assertEqual(got[1][1], '<span style="background-color:#ff8a5c; color:#2a1200; font-weight:700;">&nbsp;BRN&nbsp;</span>')
        self.assertIn('<span style="background-color:%s;">&nbsp;<span style="color:#ff9494; font-weight:600;">Atk ↑2</span>&nbsp;</span>' % _TAG_GROUND,
                      got[3][1])
        self.assertEqual(got[0], ['', ''])

    def test_the_empty_marker_and_the_html_of_a_row(self):
        from ui import format as ui_format
        self.assertEqual(self._run({}, "process.stdout.write(JSON.stringify(F.COND_EMPTY_HTML));"), ui_format._COND_EMPTY_HTML)
        env = {'weather': {'name': 'RainDance', 'remain': 4},
               'sidecond': [{'spikes': 2, 'reflect': 3}, {'stealthrock': 1}], 'slotcond': [{'wish': {'turn': 1}}, {}]}
        tokens = [ui_format._field_tokens(env),
                  ui_format._side_tokens(env['sidecond'][0], env['slotcond'][0]),
                  ui_format._pivot_tokens(self.pkm('Pikachu', 1, status='tox', stat_lv={'atk': 1}))]
        got = self._run({'tokens': [_py_tokens(t) for t in tokens]},
                   "process.stdout.write(JSON.stringify(INPUT.tokens.map(function (rows) {"
                   "var t = rows.map(function (r) { return {text: r[0], tip: r[1], html: r[2]}; });"
                   "return [F.tokensHtml(t), F.tokensTip(t)]; })));")
        for token, row in zip(tokens, got):
            self.assertEqual(row, [ui_format._tokens_html(token), ui_format._tokens_tip(token)])

    # ---- the look of the prompt, small tables ------------------------------------------------

    def test_the_look_of_the_prompt(self):
        from ui.format import _PROMPT_LOOKS
        got = self._run({'kinds': list(_PROMPT_LOOKS) + ['idle', 'nonsense']},
                   "process.stdout.write(JSON.stringify(INPUT.kinds.map(function (k) { return F.promptLook(k); })));")
        for kind, row in zip(list(_PROMPT_LOOKS) + ['idle', 'nonsense'], got):
            look = _PROMPT_LOOKS.get(kind, _PROMPT_LOOKS['waiting'])
            self.assertEqual(row, list(look), kind)

    def test_the_key_of_a_move(self):
        """``moveKey`` is ``engine/queries.py`` ``move_to_key``: ``web/fx.js`` reads the move table by it."""

        from data.keys import move_to_key

        words = ['Thunderbolt', 'Hidden Power Fire', 'U-turn', 'Dynamax Cannon', "King's Shield",
                 'Ultra Burst', '10,000,000 Volt Thunderbolt', 'Farfetch’d', 'Mr. Mime', 'Ho-Oh',
                 'Tapu Koko', ' Zygarde-10% ', 'Nidoran-F', 'a-b_c', '', 'Type: Null', '’’']
        got = self._run({'words': words}, "process.stdout.write(JSON.stringify(INPUT.words.map(F.moveKey)));")
        for word, key in zip(words, got):
            self.assertEqual(key, move_to_key(word), word)
        self.assertEqual([got[words.index(word)] for word in ('Hidden Power Fire', 'U-turn', 'Mr. Mime', 'Type: Null')],
                         ['hiddenpowerfire', 'uturn', 'mr.mime', 'type:null'])

    def test_the_colours(self):
        """The type colours are the engine's table (``engine/ids.py`` ``Color``), on the page too: a move card's
        strip is its type's.  (Until the redesign of 2026-12-12 a move button was ground of that colour with a text
        colour chosen to read on it -- ``moveTextColor`` here, ``_move_btn_text_color`` in ui/format.py -- and this
        test compared the two; the cards write light on dark, and neither function is.)"""

        from ui.display import Color

        got = self._run({'colors': dict(Color)},
                   "process.stdout.write(JSON.stringify(INPUT.colors));")
        self.assertEqual(got, dict(Color))

    def test_hp_colours(self):
        """The colour of an HP bar by how full it is, as ``ui.format.hp_rgb`` has it on the desktop (the design of
        2026-12-12: green over half, yellow down to a fifth, red below, grey at nought; a bar animates between two
        of them).  The colour of a switch slot's HP bar is said by the view model (``tests/test_ui_presenter.py``)."""
        from ui.format import hp_rgb
        cases = [1.0, 0.75, 0.5, 0.49999, 0.25, 0.2, 0.19999, 0.01, 0.0, -0.1]
        got = self._run({'cases': cases},
                   "process.stdout.write(JSON.stringify(INPUT.cases.map(F.hpZoneRgb)));")
        self.assertEqual(got, [list(hp_rgb(case)) for case in cases])
        self.assertEqual(got[:6], [[101, 196, 140], [101, 196, 140], [223, 185, 87], [223, 185, 87], [223, 185, 87],
                                   [219, 113, 120]])

    def test_the_round_line(self):
        from ui.battle_window import _BATTLE_LOG_ROUND_LINE
        lines = ['Round 3', '\nRound 12', '  Round 3  ', 'round 3', 'Round 3 x', 'Round', 'Round 3\n', '', ' Round 3', 'Rounds 3']
        got = self._run({'lines': lines},
                   "process.stdout.write(JSON.stringify(INPUT.lines.map(function (l) { return F.BATTLE_LOG_ROUND_LINE.test(l); })));")
        self.assertEqual(got, [bool(_BATTLE_LOG_ROUND_LINE.match(line)) for line in lines])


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
        # kept to the end of the case: an application nobody holds is collected, and the fonts are asked of it
        _ = QApplication.instance() or QApplication([])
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


# battle.js's powers over elements of the page with a memory: ``el()`` is an element -- its children, its
# classes, its attributes, its text -- and the <img> a power button holds is its first child; ``ASKED`` is
# every picture the elements asked the server for
_POWER_PAGE = r"""
var ASKED = [];
function el(tag) {
  var e = {tag: tag || 'button', children: [], _classes: [], _attrs: {}, _text: '', alt: ''};
  e.classList = {
    add: function (c) { if (e._classes.indexOf(c) < 0) e._classes.push(c); },
    remove: function (c) { var i = e._classes.indexOf(c); if (i >= 0) e._classes.splice(i, 1); },
    toggle: function (c, on) { if (on === undefined) on = e._classes.indexOf(c) < 0; e.classList[on ? 'add' : 'remove'](c); return on; },
    contains: function (c) { return e._classes.indexOf(c) >= 0; }};
  Object.defineProperty(e, 'textContent', {
    get: function () { return e._text; },
    set: function (text) { e._text = text; e.children = []; }});
  e.setAttribute = function (name, value) { e._attrs[name] = String(value); if (name === 'src') ASKED.push(String(value)); };
  e.getAttribute = function (name) { return name in e._attrs ? e._attrs[name] : null; };
  e.removeAttribute = function (name) { delete e._attrs[name]; };
  e.appendChild = function (c) { e._text = ''; e.children.push(c); return c; };
  e.querySelector = function () { return e.children.length ? e.children[0] : null; };
  return e;
}
globalThis.document = {createElement: el};
"""

_POWER_BODY = r"""
var UI = PBE.ClientUI.prototype, out = {};
var ui = Object.create(UI);                       // a window without its widgets
function power(file, word, name) { var b = el(); UI._power_mark.call(ui, b, file, word, name, ': how'); return b; }
// what a button shows: the picture it asked the server for (none: it holds no <img>), the classes of the button,
// its word, its label and its tip
function look(b) {
  var img = b.querySelector('img');
  return [img ? img.getAttribute('src') : null, b._classes.slice(), b.textContent, b._attrs['aria-label'], b._attrs['data-tip']];
}
function state(key) {                               // the next state: the one on the field holds the stone of this key
  ASKED.length = 0;
  UI._power_stone.call(ui, mega, key); UI._power_stone.call(ui, z, key);
  return [look(mega), look(z), ASKED.slice()];
}
var mega = power('mega.png', 'Mega', 'Mega Evolution'), z = power('z.png', 'Z-Move', 'Z-Move');
out.start = [look(mega), look(z)];
out.states = INPUT.keys.map(state);
out.stoneAgain = state('abomasite');
ASKED.length = 0;
mega.querySelector('img').onerror();                // the picture of the stone does not come: the power's own mark
out.afterStoneError = [look(mega), ASKED.slice()];
out.stoneOnceMore = state(null) && state('abomasite');
var late = mega.querySelector('img').onerror;      // the error of a picture whose state is gone
out.inBetween = state(null);
ASKED.length = 0;
late();
out.afterLate = [look(mega), ASKED.slice()];
ASKED.length = 0;
z.querySelector('img').onerror();                  // the assets have no powers/z.png either: the button says its name
out.noMark = [look(z), ASKED.slice()];
out.stoneAfterNoMark = state('electrium_z');
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class PowerMarkTests(unittest.TestCase):
    """The marks of Mega and Z-Move on the page (``web/battle.js``: ``_power_mark``, ``_power_picture``,
    ``_power_stone``) over elements with a memory: the picture of the stone the Pokémon on the field holds where the
    assets carry one (what ``/api/config`` says: ``power_stones``), else the power's own mark, else its name.  The
    stone comes as its key (``engine/queries.py`` ``item_to_key``): since batch 4h of the refactor it is what the
    view model says (``ui/presenter.py`` ``powers.stone``), not a name the page turns into a key.  What a browser
    draws is looked at there (docs/WEB_CLIENT.md, section 6)."""

    def test_what_the_powers_show_of_the_stone_the_one_on_the_field_holds(self):
        art = 'assets/powers/'
        mega_mark = [art + 'mega.png', [], '', 'Mega Evolution', 'Mega Evolution']
        z_mark = [art + 'z.png', [], '', 'Z-Move', 'Z-Move']

        def stone(kind, key):
            return [art + kind + '/' + key + '.png', ['stone'], '', kind == 'mega' and 'Mega Evolution' or 'Z-Move',
                    kind == 'mega' and 'Mega Evolution' or 'Z-Move']

        got = _run({'keys': ['abomasite', 'abomasite', 'electrium_z', 'mewnium_z', None, 'leftovers']},
                   _POWER_BODY, _read('battle.js') + _POWER_PAGE + """
PBE.config = {power_stones: {mega: ['abomasite', 'electrium_z'], z: ['electrium_z', 'mewnium_z']}};   // /api/config
""")
        self.assertEqual(got['start'], [mega_mark, z_mark])
        self.assertEqual(got['states'], [
            # a Mega Stone is on the Mega button only; the Z-Move button is left as it is
            [stone('mega', 'abomasite'), z_mark, [art + 'mega/abomasite.png']],
            [stone('mega', 'abomasite'), z_mark, []],                           # the same stone: nothing is set again
            [stone('mega', 'electrium_z'), stone('z', 'electrium_z'), [art + 'mega/electrium_z.png', art + 'z/electrium_z.png']],
            [mega_mark, stone('z', 'mewnium_z'), [art + 'mega.png', art + 'z/mewnium_z.png']],   # by each button's own list
            [mega_mark, z_mark, [art + 'z.png']],                                 # nothing held (the key is null): the Mega button has its mark
            [mega_mark, z_mark, []],                                           # another item: the marks, nothing asked
        ])
        self.assertEqual(got['stoneAgain'], [stone('mega', 'abomasite'), z_mark, [art + 'mega/abomasite.png']])
        self.assertEqual(got['afterStoneError'], [mega_mark, [art + 'mega.png']])
        self.assertEqual(got['stoneOnceMore'], [stone('mega', 'abomasite'), z_mark, [art + 'mega/abomasite.png']])
        self.assertEqual(got['inBetween'], [mega_mark, z_mark, [art + 'mega.png']])
        self.assertEqual(got['afterLate'], [mega_mark, []])                    # an error of a state that is gone
        self.assertEqual(got['noMark'], [[None, ['no-mark'], 'Z-Move', 'Z-Move', 'Z-Move'], []])
        self.assertEqual(got['stoneAfterNoMark'],
                         [stone('mega', 'electrium_z'), stone('z', 'electrium_z'), [art + 'mega/electrium_z.png', art + 'z/electrium_z.png']])

    def test_the_bar_takes_of_its_track_the_room_the_page_says_of_it(self):
        """The bar of an HP plate is so many pixels of its track: the track's width less 54 -- a frame of 2 on either
        side and the 50 of the percentage beside the bar -- as the client's is, where the track says nothing of its
        number's room (``data-hp-room``: web/arena.js ``plates`` says it of a theme's plates, whose number is larger;
        ``ArenaThemeTests``), and less that room where it does.  A bar that is on show and not walking is set again
        as the window is laid out again (``relayout``) or as the page says the room anew (``_hp_relaid``): until
        2026-12-23 the room was 54 whatever the plate, and the themes' full bar stood under its number."""
        got = _run({}, _BAR_BODY, _read('battle.js') + _BAR_PAGE)
        self.assertEqual(got, {
            'client': ['96px', '48px', '24px', '96px', '0px'],       # the client's own: 150 less 54, the percentage clamped
            'unsaid': ['96px', '96px', '96px', '158px'],              # nothing said, "0", a word, a track that cannot be asked: 54
            'said': ['131px', '33px', '147px', '0px', '89px'],        # 212 - 81, a quarter of it, 236 - 89, never below 0, 150 - 61
            'relaid': [[['my', True]], [], []],     # a Pokémon on the field and its bar at rest: set again from what is shown
        })
        relayout = re.search(r'ClientUI\.prototype\.relayout = function \(\) \{(.*?)\n  \};', _read('battle.js'), re.S).group(1)
        self.assertIn("this._hp_relaid();", relayout)                # a track made another width by a layout
        self.assertNotIn('_stop_hp_anim', relayout)

    def test_a_faint_bar_cut_short_keeps_the_clear_it_owed(self):
        """A faint HP tween cut short by the next cue used to leave the side stuck at the flushed
        ``0.0%``: the tween died without its finish, and the clear never came (pending issue 153).
        Now the tween carries its clear (``_ko_clear``): cut at its end -- the bar visually empty --
        the clear happens at once; cut midway it stays owed (``_my_ko_pending``) and the next look
        at a zero target pays it.  The desktop window's copy of the same logic has its own tests
        (tests/test_ui_client.py, KoBarOwedClearTests)."""
        got = _run({}, _KO_BODY, _read('battle.js') + _KO_PAGE)
        self.assertEqual(got, {
            # cut at the tween's end (1e-8): the flush writes its "0.0%" and the clear it owed runs after
            'atEnd': {'done': 1, 'pending': False, 'disp': 1e-8, 'label': ''},
            'midway': {'done': 0, 'pending': True, 'disp': 0.3, 'label': 'kept'},   # no flush: the label is not touched
            'plainCut': {'done': 0, 'pending': False, 'disp': 0.3, 'label': 'kept'},  # no clear to carry
            'paid': {'done': 1, 'pending': False},     # the owed clear is paid by the next look at a zero target
        })

    def test_where_the_server_says_nothing_of_stones_no_stone_is_shown(self):
        """A page served by a server that tells nothing of stones (no ``power_stones`` in the config) shows the marks,
        whatever is held."""
        got = _run({'keys': ['abomasite', 'electrium_z']}, _POWER_BODY, _read('battle.js') + _POWER_PAGE +
                   'PBE.config = {};\n')
        marks = [['assets/powers/mega.png', [], '', 'Mega Evolution', 'Mega Evolution'],
                 ['assets/powers/z.png', [], '', 'Z-Move', 'Z-Move'], []]
        self.assertEqual(got['states'], [marks, marks])


# the field's box as a page lays it out, for battle.js _fit_field to measure: ``el()`` is an element with its
# children, its sizes and the computed style a test gives it (``cs``; its margins are 0 where it says none of them)
_FIT_PAGE = r"""
var UI = PBE.ClientUI.prototype;
globalThis.getComputedStyle = function (e) { return e.cs || {marginTop: '0px', marginBottom: '0px'}; };
function el(tag, height) {
  var e = {tag: tag, children: [], parentNode: null, clientWidth: 0, clientHeight: 0, offsetHeight: height || 0,
           cls: [], cs: null, style: {props: {}, setProperty: function (k, v) { this.props[k] = v; }}};
  e.classList = {add: function (c) { if (e.cls.indexOf(c) < 0) e.cls.push(c); },
                 remove: function (c) { e.cls = e.cls.filter(function (x) { return x !== c; }); }};
  e.take = function (c) {
    if (c.parentNode) c.parentNode.children.splice(c.parentNode.children.indexOf(c), 1);
    c.parentNode = e;
    e.children.push(c);
    return c;
  };
  return e;
}
// a window whose field is fitted in a box 700 x ``height``: the box holds ``rows`` in this order (room: the room of
// the field; cond: the strip of the states, 34 high; banner: a row 50 high with 10 of margins, as Ember's is), and
// the strip takes room where ``take`` is yes.  What was written: the scale of the field and the window's classes
function fit(rows, take, height) {
  var ui = Object.create(UI), root = el('div'), box = el('div'), room = el('div'), cond = el('div', 34), banner = el('div', 50);
  root.clientWidth = 1200; root.cs = {paddingLeft: '14px', paddingRight: '14px', columnGap: '12px'};
  box.clientWidth = 700; box.clientHeight = height;
  box.cs = {getPropertyValue: function (k) { return {'--field-share': '1', '--log-min': '312px', '--states-take-room': take}[k] || ''; },
            rowGap: '8px'};
  banner.cs = {marginTop: '2px', marginBottom: '8px'};
  room.clientWidth = 700;
  rows.forEach(function (name) { box.take(name === 'room' ? room : name === 'cond' ? cond : banner); });
  ui.root = root; ui.field_box = box; ui.field_room = room; ui.cond_panel = cond; ui.compact = false; ui.fx = null;
  UI._fit_field.call(ui);
  return [box.style.props['--s'], root.cls.slice()];
}
"""

_FIT_BODY = r"""
process.stdout.write(JSON.stringify({
  client: fit(['room', 'cond'], 'yes', 400),          // the client's own box: the room, the strip under it
  stripFirst: fit(['cond', 'room'], 'yes', 400),      // the strip counted once, wherever it stands
  bare: fit(['room'], 'yes', 400),
  ember: fit(['banner', 'room'], 'no', 400),          // Ember's box: the banner over the room, the strip over the room
  both: fit(['banner', 'room', 'cond'], 'yes', 400),
  stripBetween: fit(['banner', 'cond', 'room'], 'yes', 400),   // the strip between the two: its room is its own, once
  emberWide: fit(['banner', 'room'], 'no', 900)       // the width says how large the field is: the banner changes nothing
}));
"""


# the HP plate of a window without its widgets, for battle.js _hp_apply_bar and _hp_relaid: ``width()`` is the width
# written to the bar, for a track ``size`` wide that says ``room`` of the room of its number where it says any
_BAR_PAGE = r"""
var UI = PBE.ClientUI.prototype;
function width(room, hp, size, asks) {
  var track = {offsetWidth: size || 150, style: {}}, bar = {cls: [], style: {}}, ui = Object.create(UI);
  if (asks !== false) track.getAttribute = function (k) { return k === 'data-hp-room' ? room : null; };
  bar.classList = {remove: function (c) { bar.cls.push(c); }};
  ui.myPivotPct = {textContent: ''};
  UI._hp_apply_bar.call(ui, 'my', track, bar, hp, [0, 0, 0], false);
  return bar.style.width;
}
// what a window does as its bars are laid again: of the bars it stops (with the display percentage flushed), where
// ``shown`` says whether a Pokémon of this side is on the field and ``walking`` whether its bar is walking
function relaid(shown, walking) {
  var ui = Object.create(UI), stops = [];
  ui._prev_my_field_key = shown; ui._prev_foe_field_key = null;
  ui._hp_anim_my = walking ? {} : null; ui._hp_anim_foe = null;
  ui._stop_hp_anim = function (side, flush) { stops.push([side, flush]); };
  UI._hp_relaid.call(ui);
  return stops;
}
"""

_BAR_BODY = r"""
process.stdout.write(JSON.stringify({
  client: [width(null, 1), width(null, 0.5), width(null, 0.25), width(null, 1.3), width(null, 0)],
  unsaid: [width('', 1), width('0', 1), width('wide', 1), width('81', 1, 212, false)],
  said: [width('81', 1, 212), width('81', 0.25, 212), width('89', 1, 236), width('120', 1, 100), width('61', 1, 150)],
  relaid: [relaid('Tyranitar|100', false), relaid(null, false), relaid('Tyranitar|100', true)]
}));
"""

# the HP bar of a faint cut short (pending issue 153): of the tween's ``value`` and whether it
# carries a clear (``owes``), what a cut with ``flush`` does -- the finish run, whether the clear
# stays owed, the display percentage and the label (the stubbed finish clears it, as the real one
# does, so ``atEnd`` says the label went from the flushed "0.0%" to nothing)
_KO_PAGE = r"""
var UI = PBE.ClientUI.prototype;
function cut(value, owes, flush) {
  var ui = Object.create(UI), done = 0;
  ui._my_hp_display_perc = 1.0; ui._foe_hp_display_perc = 1.0;
  ui._my_ko_pending = null; ui._foe_ko_pending = null;
  ui.myPivotPct = {textContent: 'kept'}; ui.foePivotPct = {textContent: 'kept'};
  ui.myPivotMaxHP = {offsetWidth: 150, style: {}};
  ui.myPivotHP = {classList: {remove: function () {}}, style: {}};
  ui._finish_my_ko_hp_anim = function () { done++; ui.myPivotPct.textContent = ''; };
  ui._hp_anim_my = {value: value, stopped: false, stop: function () { this.stopped = true; }};
  if (owes) ui._hp_anim_my._ko_clear = function () { ui._finish_my_ko_hp_anim(); };
  UI._stop_hp_anim.call(ui, 'my', flush);
  return {done: done, pending: ui._my_ko_pending !== null, disp: ui._my_hp_display_perc,
          label: ui.myPivotPct.textContent};
}
// what is owed is paid by the next look at a zero target (``_update_pivot_hp_bar``'s early return)
function pay(disp) {
  var ui = Object.create(UI), done = 0;
  ui._my_hp_display_perc = disp; ui._foe_hp_display_perc = 1.0;
  ui._my_ko_pending = function () { done++; }; ui._foe_ko_pending = null;
  ui.myPivotPct = {textContent: 'kept'};
  ui.myPivotMaxHP = {offsetWidth: 150, style: {}};
  ui.myPivotHP = {classList: {remove: function () {}}, style: {}};
  ui._stop_hp_anim = function () {};
  UI._update_pivot_hp_bar.call(ui, 'my', 0.0, false);
  return {done: done, pending: ui._my_ko_pending !== null};
}
"""

_KO_BODY = r"""
process.stdout.write(JSON.stringify({
  atEnd: cut(1e-8, true, true),
  midway: cut(0.3, true, false),
  plainCut: cut(0.3, false, false),
  paid: pay(1e-8)
}));
"""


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

# what the server sends a page since batch 4h of the refactor (app/web_server.py PageView) over the two channels
_VIEW_BODY = r"""
var client = new PBE.Client(1);
client.set_ui(ui);
var prompts = {sent: {kind: 'waiting', text: 'Resolving turn…'}, replay: {kind: 'replay', text: 'Replay · Round 1'},
               replay_done: {kind: 'replay', text: 'Replay finished'}};
client._on_pve({kind: 'game', state: {round: 1}, log: 'a beat', action_required: null,
                beat: {v: 1, kind: 'move', parts: []},
                view: {round: 1, prompt: {kind: 'waiting', text: 'Resolving turn…'}}, prompts: prompts,
                cues: [null, {round: 1, my: {hp: 0.5}}, null]});
client._on_pve({kind: 'game', state: {round: 1}, log: '', action_required: 1,
                view: {round: 1, prompt: {kind: 'action', text: 'Choose a move or switch'}}, prompts: prompts});
client.team_wire_payload = 'PRESET|3';
client._on_online({kind: 'open'});
client._on_online({kind: 'game', state: {round: 2}, log: 'x', action_required: 0,
                   view: {round: 2}, prompts: {sent: 1}});
process.stdout.write(JSON.stringify({log: shown.log, frames: FRAMES}));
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

    def test_the_page_says_whether_it_animates_and_gets_beats(self):
        """A page that animates (``web/fx.js``) tells the server so and says of a beat once it is shown
        (``app/web_server.py``: ``watch``, ``presented``); what the server sends for a beat reaches the
        window with the beat, and what it sends for an event as before."""
        if _node() is None:
            self.skipTest('node is not on the PATH')
        got = self._run(r"""
var client = new PBE.Client(1);
client.set_ui(ui);
client.watch(true);
client._on_pve({kind: 'game', state: {round: 1}, log: 'Garchomp used Earthquake!\nFoe lost half',
                action_required: null, beat: {v: 1, kind: 'move', parts: [{kind: 'move'}]}});
client.presented();
client._on_pve({kind: 'game', state: {round: 1}, log: '', action_required: 1});
client.watch(false);
process.stdout.write(JSON.stringify({shown: shown, frames: FRAMES}));
""")
        self.assertEqual(got['shown']['log'], [
            {'state': {'round': 1}, 'log': 'Garchomp used Earthquake!\nFoe lost half', 'action_required': None,
             'beat': {'v': 1, 'kind': 'move', 'parts': [{'kind': 'move'}]}},
            {'state': {'round': 1}, 'log': '', 'action_required': 1},           # no beat: as before
        ])
        self.assertEqual([json.loads(text) for text in got['frames']], [
            {'kind': 'watch', 'on': True}, {'kind': 'presented'}, {'kind': 'watch', 'on': False}])

    def test_what_the_server_worked_out_for_the_window_comes_with_the_message(self):
        """Since batch 4h of the refactor the server sends with each message what the window shows of it
        (``app/web_server.py`` ``PageView``): ``view``, the view model; ``prompts``, the wording of the turn prompt
        for the moments at which no message comes; with a beat ``cues``, the view models of the points of the beat
        at which the window is set.  The client hands all of it to the window (``ClientUI.add_log``), of a battle
        against the computer as of one online, and nothing else of what the server sent."""
        if _node() is None:
            self.skipTest('node is not on the PATH')
        got = self._run(_VIEW_BODY)
        self.assertEqual(got['log'], [
            {'state': {'round': 1}, 'log': 'a beat', 'action_required': None, 'beat': {'v': 1, 'kind': 'move', 'parts': []},
             'view': {'round': 1, 'prompt': {'kind': 'waiting', 'text': 'Resolving turn…'}},
             'prompts': {'sent': {'kind': 'waiting', 'text': 'Resolving turn…'}, 'replay': {'kind': 'replay', 'text': 'Replay · Round 1'},
                         'replay_done': {'kind': 'replay', 'text': 'Replay finished'}},
             'cues': [None, {'round': 1, 'my': {'hp': 0.5}}, None]},
            {'state': {'round': 1}, 'log': '', 'action_required': 1,
             'view': {'round': 1, 'prompt': {'kind': 'action', 'text': 'Choose a move or switch'}},
             'prompts': {'sent': {'kind': 'waiting', 'text': 'Resolving turn…'}, 'replay': {'kind': 'replay', 'text': 'Replay · Round 1'},
                         'replay_done': {'kind': 'replay', 'text': 'Replay finished'}}},                # no beat: no cues
            # online: no beat, and the message as the gateway sends it (its ``kind`` is not the window's)
            {'state': {'round': 2}, 'log': 'x', 'action_required': 0, 'view': {'round': 2}, 'prompts': {'sent': 1}},
        ])
        self.assertEqual(got['frames'], [])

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

    from data.teams import TeamParseError, list_preset_team_ids, parse_team_sheet, preset_team_path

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


# the picker of a file (web/dialogs.js open_file) over elements with a memory: ``node()`` is an element -- its children,
# its classes, its attributes, what it is told --, ``element(id)`` the page's element of that id, ``page`` what keys it.
# What the browser draws is looked at by hand (docs/WEB_CLIENT.md, section 6).
_PICKER_PAGE = r"""var page = {ids: {}, serial: 0, focused: null, key: null}, out = [], p6 = null, sixth = null;
function node(tag) {
  var e = {tag: tag, children: [], parentNode: null, textContent: '', type: '', accept: '', files: [], style: {},
           _classes: [], _attrs: {}, on: {},
           classList: {add: function (c) { if (e._classes.indexOf(c) < 0) e._classes.push(c); },
                      remove: function (c) { var i = e._classes.indexOf(c); if (i >= 0) e._classes.splice(i, 1); }},
           setAttribute: function (name, value) { e._attrs[name] = String(value); },
           appendChild: function (c) { c.parentNode = e; e.children.push(c); return c; },
           removeChild: function (c) { e.children.splice(e.children.indexOf(c), 1); c.parentNode = null; return c; },
           addEventListener: function (kind, one) { e.on[kind] = one; },
           removeEventListener: function (kind) { delete e.on[kind]; },
           contains: function (c) { return c === e || e.children.some(function (x) { return x.contains(c); }); },
           focus: function () { page.focused = e; },
           scrollIntoView: function () {}};
  Object.defineProperty(e, 'className', {get: function () { return e._classes.join(' '); },
                                      set: function (value) { e._classes = value ? value.split(/\s+/) : []; }});
  return e;
}
function element(id) { return page.ids[id] || (page.ids[id] = node('div')); }
globalThis.document = {getElementById: element, createElement: function (tag) { return node(tag); }, title: '',
                       activeElement: null, addEventListener: function (kind, one) { page.key = one; },
                       removeEventListener: function () { page.key = null; }};
function picker() {                    // the dialog on top: its line, its input, its buttons
  var host = element('modal-root'), wrap = host.children[host.children.length - 1], all = [];
  (function walk(e) { all.push(e); e.children.forEach(walk); })(wrap);
  function by(tag, text) {
    return all.filter(function (e) { return e.tag === tag && (text === undefined || e.textContent === text); })[0];
  }
  return {wrap: wrap, line: all.filter(function (e) { return e._classes.indexOf('q-row') >= 0; })[0], input: by('input'),
          buttons: all.filter(function (e) { return e.tag === 'button'; }).map(function (b) { return [b.textContent, b.type, b.className]; }),
          open: by('button', 'Open'), cancel: by('button', 'Cancel'), cross: by('button', '✕')};
}
function pressed(button) { button.onclick(); }
function shape(e) { return [e._classes.slice(), e.children[0]._classes.slice(), e.children[0].children[0].children[0].textContent]; }
"""


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class ReplayFileTests(unittest.TestCase):
    """The replay on the page since stage 4, batch 4i of the refactor: the file is the one of ``session/replay.py``
    (JSON lines, ``.pbr.gz``).  The two endpoints are asked as the server takes them and what it refuses comes back
    with its reason (``web/net.js``, over a stand-in for ``fetch``); the window saves a replay with the seat's name
    (``web/battle.js``); the picker of a file names the new format and still lets a file of the old one be chosen
    (``web/dialogs.js``) -- the page then says to convert it (``BattleTabsTests``)."""

    def _run(self, scripts, body):
        program = ''.join(_read(name) + '\n' for name in scripts) + body + '\n'
        result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=60, encoding='utf-8')
        if result.returncode != 0:
            raise AssertionError('node failed:\n' + result.stderr[-2000:])
        return json.loads(result.stdout)

    def test_what_the_page_asks_of_the_two_endpoints_and_what_it_is_told(self):
        """``PBE.api.save_replay`` posts the snapshots with the seat's name and gives ``{ok, path}``; a refusal comes
        without the server's title line (the page adds its own).  ``PBE.api.open_replay`` sends the file and gives what
        the window shows with the snapshots; what cannot be read is ``{ok: false, error}`` with the reason -- a file of
        the old format among them --, and a request refused before it is read is said as the server says it."""
        got = self._run(('pbe.js', 'net.js'), _STUBS + r"""var CALLS = [], ANSWER = {status: 200, text: '{"path": "/tmp/replays/battle_1.pbr.gz"}'}, out = [];
globalThis.fetch = function (url, options) {
  CALLS.push([url, options.method, options.headers ? options.headers['Content-Type'] : null,
              typeof options.body === 'string' ? options.body : 'a file']);
  return Promise.resolve({status: ANSWER.status, text: function () { return Promise.resolve(ANSWER.text); }});
};
var snapshots = [{state: {round: 1}, log: '', action_required: null}];
PBE.api.save_replay(snapshots, 'BJK').then(function (r) {
  out.push(['saved with a seat', r]);
  return PBE.api.save_replay(snapshots);
}).then(function (r) {
  out.push(['saved, no seat', r]);
  ANSWER = {status: 400, text: JSON.stringify({error: 'Could not save replay:\nthe replay holds a number that is not a number'})};
  return PBE.api.save_replay(snapshots, 'BJK');
}).then(function (r) {
  out.push(['not saved', r]);
  ANSWER = {status: 200, text: JSON.stringify({snapshots: snapshots, views: [{round: 1}], prompts: [{sent: null}], cues: [null]})};
  return PBE.api.open_replay({name: 'a.pbr.gz'});
}).then(function (r) {
  out.push(['opened', r]);
  ANSWER = {status: 400, text: JSON.stringify({error: 'Could not read file:\nThis file is a replay of the old format (a pickle, .pkl). Convert it first.'})};
  return PBE.api.open_replay({name: 'old.pkl'});
}).then(function (r) {
  out.push(['the old format', r]);
  ANSWER = {status: 413, text: JSON.stringify({error: 'the request holds more than 67108864 bytes'})};
  return PBE.api.open_replay({name: 'big.pbr'});
}).then(function (r) {
  out.push(['too big', r]);
  globalThis.fetch = function () { return Promise.reject(new Error('server gone')); };
  return PBE.api.save_replay(snapshots);
}).then(function (r) {
  out.push(['no server', r, PBE.api.pending, CALLS]);
  process.stdout.write(JSON.stringify(out));
});
""")
        self.assertEqual(got, [
            ['saved with a seat', {'ok': True, 'path': '/tmp/replays/battle_1.pbr.gz'}],
            ['saved, no seat', {'ok': True, 'path': '/tmp/replays/battle_1.pbr.gz'}],
            ['not saved', {'ok': False, 'error': 'the replay holds a number that is not a number'}],
            ['opened', {'ok': True, 'snapshots': [{'state': {'round': 1}, 'log': '', 'action_required': None}],
                        'views': [{'round': 1}], 'prompts': [{'sent': None}], 'cues': [None]}],
            ['the old format', {'ok': False, 'error': 'This file is a replay of the old format (a pickle, .pkl). '
                                                     'Convert it first.'}],
            ['too big', {'ok': False, 'error': 'the request holds more than 67108864 bytes'}],
            ['no server', {'ok': False, 'error': 'Error: server gone'}, 0, [
                # what went over: the body as JSON, with the seat's name -- or null
                ['api/replay/save', 'POST', 'application/json',
                 '{"snapshots":[{"state":{"round":1},"log":"","action_required":null}],"seat":"BJK"}'],
                ['api/replay/save', 'POST', 'application/json',
                 '{"snapshots":[{"state":{"round":1},"log":"","action_required":null}],"seat":null}'],
                ['api/replay/save', 'POST', 'application/json',
                 '{"snapshots":[{"state":{"round":1},"log":"","action_required":null}],"seat":"BJK"}'],
                ['api/replay/open', 'POST', None, 'a file'],          # the file itself, as the browser sends it
                ['api/replay/open', 'POST', None, 'a file'], ['api/replay/open', 'POST', None, 'a file']]]])

    def test_the_window_saves_the_replay_with_the_seat_s_name(self):
        """``ClientUI._save_replay_autosave``: the snapshots with the seat's name (``Client.my_player_name``, as the
        desktop window's); a client that says no name saves without one; nothing kept, nothing asked; what the server
        refused is said under 'Save replay'."""
        got = self._run(('pbe.js', 'format.js', 'battle.js'), 'var out = [];\n' + r"""var ui = Object.create(PBE.ClientUI.prototype);
ui._replay_snapshots = [{state: {round: 1}, log: '', action_required: null}];
ui.client = {my_player_name: function () { return 'BJK'; }};
ui.status = [];
ui.update_status = function (text) { ui.status.push(text); };
PBE.dialogs = {warning: function (title, text) { out.push(['warning', title, text]); }};
PBE.api = {save_replay: function (snapshots, seat) { out.push(['asked', snapshots, seat]); return Promise.resolve({ok: true, path: '/tmp/x.pbr.gz'}); }};
ui._save_replay_autosave();
var bare = Object.create(PBE.ClientUI.prototype);       // a client that says no name (none is known yet)
bare._replay_snapshots = [{state: {round: 2}, log: '', action_required: null}];
bare.client = {};
bare.update_status = function () {};
bare._save_replay_autosave();
var none = Object.create(PBE.ClientUI.prototype);       // nothing kept: nothing is asked
none._replay_snapshots = [];
none.client = {my_player_name: function () { return 'BJK'; }};
none.update_status = function () { out.push(['saved though nothing is kept']); };
none._save_replay_autosave();
PBE.api.save_replay = function () { return Promise.resolve({ok: false, error: 'the replay holds a number that is not a number'}); };
ui._save_replay_autosave();
setTimeout(function () { out.push(['status', ui.status]); process.stdout.write(JSON.stringify(out)); }, 0);
""")
        self.assertEqual(got, [
            ['asked', [{'state': {'round': 1}, 'log': '', 'action_required': None}], 'BJK'],
            ['asked', [{'state': {'round': 2}, 'log': '', 'action_required': None}], None],
            ['warning', 'Save replay', 'Could not save replay:\nthe replay holds a number that is not a number'],
            ['status', ['Replay saved: /tmp/x.pbr.gz']]])

    def test_the_picker_of_a_file_names_the_new_format_and_lets_an_old_one_be_chosen(self):
        """``PBE.dialogs.open_file``: 'Pokemon battle replay (*.pbr, *.pbr.gz)' over an input that takes ``.pbr``,
        ``.pbr.gz`` and ``.pkl`` -- a file of the old format can be chosen, and the page then says to convert it.
        Open with no file chosen keeps the picker open; Open gives the file chosen; Cancel, Escape and the cross give
        null; with two open, Escape closes the one on top."""
        got = self._run(('pbe.js', 'format.js', 'dialogs.js'), _PICKER_PAGE + r"""var first = PBE.dialogs.open_file(), shown = picker();
out.push(['the picker', shown.line.textContent, shown.input.type, shown.input.accept, shown.buttons,
          element('modal-root')._classes.slice(), typeof page.key]);
out.push(['the dialog', shape(shown.wrap)]);
pressed(shown.open);                                  // no file chosen: the picker stays open
out.push(['Open with no file chosen', element('modal-root').children.length]);
shown.input.files = [{name: 'battle.pbr.gz'}];
pressed(shown.open);
first.then(function (file) {
  out.push(['chosen', file, element('modal-root').children.length, element('modal-root')._classes.slice(), page.key]);
  var second = PBE.dialogs.open_file(), p2 = picker();
  p2.input.files = [{name: 'old.pkl'}];                 // a file of the old format can be chosen
  pressed(p2.open);
  return second;
}).then(function (file) {
  out.push(['chosen, a file of the old format', file]);
  var third = PBE.dialogs.open_file();
  pressed(picker().cancel);
  return third;
}).then(function (file) {
  out.push(['cancelled', file]);
  var fourth = PBE.dialogs.open_file();
  page.key({key: 'Escape', preventDefault: function () {}});
  return fourth;
}).then(function (file) {
  out.push(['escaped', file]);
  var fifth = PBE.dialogs.open_file();
  pressed(picker().cross);
  return fifth;
}).then(function (file) {
  out.push(['crossed', file, element('modal-root').children.length]);
  sixth = PBE.dialogs.open_file();
  p6 = picker();
  var seventh = PBE.dialogs.open_file();
  var top = seventh.then(function (f) { out.push(['the one on top', f]); return f; });
  page.key({key: 'Escape', preventDefault: function () {}});           // the one on top closes
  return top;
}).then(function () {
  out.push(['the one below stays open', element('modal-root').children.length, element('modal-root')._classes.slice()]);
  pressed(p6.cancel);
  return sixth;
}).then(function (f) {
  out.push(['closed by Cancel', f, element('modal-root').children.length, element('modal-root')._classes.slice(), page.key]);
}).then(function () { process.stdout.write(JSON.stringify(out)); });
""")
        self.assertEqual(got, [
            ['the picker', 'Pokemon battle replay (*.pbr, *.pbr.gz)', 'file', '.pbr,.pbr.gz,.pkl',
             [['\u2715', 'button', 'close'], ['Open', 'button', 'q-button default'], ['Cancel', 'button', 'q-button']],
             [], 'function'],                # the page's room for dialogs: on show; a key is listened for
            ['the dialog', [['dialog-wrap'], ['dialog'], 'Open battle replay']],
            ['Open with no file chosen', 1],                         # the picker is still there: it ended with nothing
            ['chosen', {'name': 'battle.pbr.gz'}, 0, ['hidden'], None],      # the room is hidden again, nothing listened
            ['chosen, a file of the old format', {'name': 'old.pkl'}],
            ['cancelled', None],
            ['escaped', None],
            ['crossed', None, 0],
            ['the one on top', None],
            ['the one below stays open', 1, []],
            ['closed by Cancel', None, 0, ['hidden'], None]])


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class TeamChoiceTests(unittest.TestCase):
    """``PBE.TeamChoice`` next to ``ui.dialogs.team_selection.TeamChoice``: the team the setup dialog
    chose, as the game server reads it (``to_wire``: ``RANDOM|tier``, ``PRESET|id``,
    ``TEXT|tier|base64``) and as the page's server reads it (``to_json``)."""

    # the teams that are not loadable (a text that is not a team) are compared on the wire only
    CASES = [
        {'mode': 'random'},
        {'mode': 'random', 'tier': 'uu'},
        {'mode': 'random', 'preset_id': 13, 'tier': 'ou'},            # the team the dialog drew and showed (#25)
        {'mode': 'preset', 'preset_id': 1, 'tier': 'ou'},             # a preset's tier is the preset's
        {'mode': 'preset', 'preset_id': 392, 'tier': None},
        {'mode': 'text', 'showdown_text': _preset_text('uu'), 'tier': 'uu'},
        {'mode': 'text', 'showdown_text': _preset_text('ubers')},
        {'mode': 'text', 'showdown_text': '皮卡丘 @ 气息腰带\n- 十万伏\n- "x"|y$z'},   # UTF-8, and what the wire form holds none of
    ]
    LOADABLE = 7                                               # the first so many are teams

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
        from ui.dialogs.team_selection import TeamChoice
        from app.web_server import team_choice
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


def _run_setup(input, body):
    """What `body` prints, run after pbe.js and setup.js in node with INPUT and S (PBE.setup)
    bound."""
    program = _read('pbe.js') + '\n' + _read('setup.js') + '\nvar S = globalThis.PBE.setup;\n'
    program += 'var INPUT = ' + json.dumps(input) + ';\n' + body + '\n'
    result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, encoding='utf-8')
    if result.returncode != 0:
        raise AssertionError('node failed:\n' + result.stderr[-2000:])
    return json.loads(result.stdout)


# teams for check_team: one that passes, one the rules refuse, one with a set that cannot be read
_ONE_SET = ('Landorus-Therian @ Choice Scarf\nAbility: Intimidate\nEVs: 4 HP / 252 Atk / 252 Spe\nJolly Nature\n'
            '- Earthquake\n- Stealth Rock\n- U-turn\n- Stone Edge')
_SETS = [
    _ONE_SET,
    'Mawile-Mega @ Mawilite\nAbility: Intimidate\nEVs: 92 HP / 252 Atk / 164 Spe\nJolly Nature\n'
    '- Sucker Punch\n- Knock Off\n- Iron Head\n- Swords Dance',
    'Greninja @ Life Orb\nAbility: Protean\nEVs: 4 HP / 252 SpA / 252 Spe\nTimid Nature\n'
    '- Hydro Pump\n- Ice Beam\n- Hidden Power [Fire]\n- Spikes',
    'Magearna @ Fairium Z\nAbility: Soul-Heart\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Trick Room\n- Fleur Cannon\n- Thunderbolt\n- Focus Blast',
    'Kartana @ Choice Scarf\nAbility: Beast Boost\nEVs: 4 HP / 252 Atk / 252 Spe\nJolly Nature\n'
    '- Leaf Blade\n- Sacred Sword\n- Smart Strike\n- Knock Off',
    'Tapu Lele @ Twisted Spoon\nAbility: Psychic Surge\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n'
    '- Calm Mind\n- Psyshock\n- Moonblast\n- Hidden Power [Fire]',
]
REFUSED = re.sub(r'EVs: [^\n]+', 'EVs: 252 HP / 252 Atk / 252 Spe', '\n\n'.join(_SETS))   # over the budget, six times
UNREADABLE = '\n\n'.join(_SETS[:2] + ['Greninja @ Life Orb\nAbility: Protean\n- Hydro Pump\n- Ice Beam'] + _SETS[3:])


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class SetupDialogTests(unittest.TestCase):
    """What ``web/setup.js`` works out without an element (``PBE.setup``), next to the Python it
    ports: the search and the order of the presets (``ui.dialogs.team_browser.PresetFilter``), the
    wording of the status line (``TeamSelectionDialog._show_status``, ``_invalid_title``) over
    teams checked by ``ui.dialogs.team_preview.check_team`` as the page gets them
    (``app.web_server.check_json``), and the colours of the theme (``ui/dialogs/setup_theme.py``).
    What the dialog does with elements is looked at in a browser, not here."""

    @classmethod
    def setUpClass(cls):
        try:
            from PyQt5.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest('PyQt5 is not installed')
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _said(check, mode, rows, empty_text):
        """What the desktop dialog says of ``check`` in the source ``mode``: (state, text, note, count)."""
        from types import SimpleNamespace
        import ui.dialogs.team_selection as selection
        said = []
        stub = SimpleNamespace(_check=check, _mode=lambda: mode, _preset_ids=[0] * 152, _tier=lambda: 'ou',
                               filter=SimpleNamespace(rowCount=lambda: rows),
                               lbl_empty=SimpleNamespace(text=lambda: empty_text),
                               preview=SimpleNamespace(set_status=lambda *args, **kwargs: said.append((args, kwargs))))
        stub._invalid_title = lambda: selection.TeamSelectionDialog._invalid_title(stub)
        selection.TeamSelectionDialog._show_status(stub)
        args, kwargs = said[0]
        return [args[0], args[1], kwargs.get('note', ''), kwargs.get('count', '')]

    def test_the_wording_is_the_dialog_s_own(self):
        import ui.dialogs.setup_theme as theme
        import ui.dialogs.team_selection as selection
        got = _run_setup(None, """process.stdout.write(JSON.stringify({
          tokens: S.TOKENS, sources: S.SOURCE_LABELS, sorts: S.SORT_LABELS, hints: S.EMPTY_HINTS,
          scope: S.CHECK_SCOPE, modes: S.MODES, order: S.SOURCE_ORDER}));""")
        self.assertEqual(got['tokens'], dict(theme.TOKENS))
        dialog = selection.TeamSelectionDialog
        self.assertEqual(got['sources'], dialog.SOURCE_LABELS)
        self.assertEqual([list(one) for one in got['sorts']], [list(one) for one in dialog.SORT_LABELS])
        self.assertEqual([one[0] for one in got['sorts']], list(selection.PresetFilter.ORDERS))
        self.assertEqual(got['hints'], dict(selection.EMPTY_HINTS))
        self.assertEqual(got['scope'], selection.CHECK_SCOPE)
        self.assertEqual(got['order'], ['preset', 'file', 'paste', 'random'])      # as the left column lists them
        self.assertEqual(got['modes'], ['file', 'paste', 'preset', 'random'])      # as the settings keep the last one

    def test_a_preset_is_found_and_ordered_as_the_browser_finds_and_orders_it(self):
        import ui.dialogs.team_browser as browser

        from data.teams import list_preset_team_ids

        presets = browser.load_presets(list_preset_team_ids('ou'))
        rows = [{'tid': p.tid, 'label': p.label, 'slug': p.slug, 'file': p.file, 'species': list(p.species),
                 'tags': list(p.tags), 'named': sorted(p.named)} for p in presets]
        self.assertGreater(len(rows), 20)
        queries = ['', ' ', 'ho', 'HO', 'Mega', 'ho mega', 'mega ho', '#13', '13', '#013', '###5', '#', 'garchomp',
                   'GARCHOMP balance', 'landorus', 'landorus-therian', 'trick', 'rain', 'nothing', 'team', '0', '999',
                   'mega z', 'slowbro', 'koko', 'sd', 'balance ho']
        tags = [None, 'HO', 'Mega', 'Rain', 'Z']
        favourites, recent = [13, 2, 392], [5, 99, 13]
        got = _run_setup({'presets': rows, 'queries': queries, 'tags': tags, 'favourites': favourites,
                          'recent': recent, 'orders': list(browser.PresetFilter.ORDERS)}, """
var out = [];
INPUT.queries.forEach(function (query) { INPUT.tags.forEach(function (tag) {
  var kept = INPUT.presets.filter(function (one) { return S.matches(one, S.tokensOf(query), tag); });
  out.push([query, tag].concat(INPUT.orders.map(function (by) {
    return S.order(kept, by, INPUT.favourites, INPUT.recent).map(function (one) { return one.tid; });
  })));
}); });
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(len(got), len(queries) * len(tags))
        # the desktop's own browser: the presets under its model and its filter
        model = browser.PresetModel(presets)
        model.set_favourites(favourites)
        model.set_recent(recent)
        view = browser.PresetFilter()
        view.setSourceModel(model)
        for query, tag, *found in got:
            view.set_tag(tag)
            view.set_query(query)
            ids = []
            for order in view.ORDERS:
                view.set_order(order)
                ids.append(view.ids())
            self.assertEqual(found, ids, (query, tag))

    def test_the_status_line_says_what_the_dialog_says(self):
        import contextlib
        import io
        from types import SimpleNamespace
        import ui.dialogs.team_selection as selection
        import ui.dialogs.team_preview as preview
        from app.web_server import check_json
        teams = {'passed': '\n\n'.join(_SETS), 'refused': REFUSED, 'unreadable': UNREADABLE,
                 'short': UNREADABLE.rsplit('\n\n', 1)[0],                   # five sets, one of them with two moves
                 'nothing': 'this is not a team', 'blank': '  \n '}
        with contextlib.redirect_stdout(io.StringIO()):            # the parser says what it builds
            checks = {name: preview.check_team(text) for name, text in teams.items()}
        checks['file gone'] = preview.unreadable_check('读取失败: 没有这个文件')     # a preset that cannot be read
        with patch('ui.dialogs.team_preview.parse_team_sets', side_effect=RuntimeError('reader down')):
            checks['reader down'] = preview.check_team(teams['passed'])          # a check that could not be made
        self.assertEqual({name: check.status for name, check in checks.items()},
                         {'passed': 'valid', 'refused': 'invalid', 'unreadable': 'invalid', 'short': 'invalid',
                          'nothing': 'invalid', 'blank': 'empty', 'file gone': 'invalid', 'reader down': 'unchecked'})
        self.assertEqual([(check.built, [issue.code for issue in check.issues]) for check in checks.values()][
            list(checks).index('unreadable'):list(checks).index('short') + 1],
            [(5, ['parse']), (4, ['parse', 'count'])])      # six places are accounted for in the first; five in the second
        self.assertEqual([issue.code for issue in checks['file gone'].issues], ['read'])
        # as the page gets each of them of the server
        sent = {name: check_json(check, lambda name: None) for name, check in checks.items()}
        # what the desktop makes of a preset that cannot be read (unreadable_check): the page
        # makes the same itself of the server's {"error"} (setup.js ask), with no reason
        with contextlib.redirect_stdout(io.StringIO()):
            not_read = check_json(preview.unreadable_check('没有可用的预置队伍'), lambda name: None)
        self.assertEqual(not_read, {'status': 'invalid', 'built': 0, 'reason': '', 'sets': [],
                                    'issues': [{'code': 'read', 'slot': None, 'message': '没有可用的预置队伍',
                                                'where': '整支队伍 · 读取'}]})
        cases = [[name, mode, rows, text] for name in sent for mode in selection.TeamSelectionDialog.SOURCE_LABELS
                 for rows, text in ((3, ''), (0, '没有匹配的队伍'))]
        got = _run_setup({'checks': sent, 'cases': cases}, """
var said = INPUT.cases.map(function (one) {
  var hint = S.EMPTY_HINTS[one[1]];
  if (one[1] === 'preset' && !one[2]) hint = one[3];        // a filter that matches none, a tier without presets
  var out = S.statusOf(INPUT.checks[one[0]], one[1], hint, 'OU', 152);
  return [out.state, out.text, out.note, out.count];
});
var titles = Object.keys(INPUT.checks).map(function (name) { return [name, S.invalidTitle(INPUT.checks[name])]; });
process.stdout.write(JSON.stringify({said: said, titles: titles}));""")
        self.assertEqual([list(one) for one in got['titles']],
                         [[name, selection.TeamSelectionDialog._invalid_title(SimpleNamespace(_check=checks[name]))]
                          for name in checks])
        words = {}
        for case, said in zip(cases, got['said']):
            name, mode, rows, text = case
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(said, self._said(checks[name], mode, rows, text), case)
            words[tuple(case[:3])] = said
        # in a word
        self.assertEqual(words[('passed', 'preset', 3)], ['valid', '队伍完整 · 数据检查通过', selection.CHECK_SCOPE, '6 / 6'])
        self.assertEqual(words[('refused', 'preset', 3)][1], '队伍不合法 · 6 处问题')
        self.assertEqual(words[('unreadable', 'preset', 3)][:2], ['invalid', '1 只无法解析'])
        self.assertTrue(words[('unreadable', 'preset', 3)][2].startswith('Greninja 没有读到 4 个招式（读到 2 个）'))
        self.assertEqual(words[('unreadable', 'preset', 3)][3], '5 / 6')
        self.assertEqual(words[('short', 'preset', 3)][1], '队伍不完整 · 读到 4 只，其中 1 只无法解析')
        self.assertEqual(words[('nothing', 'preset', 3)][1], '队伍不完整 · 读到 0 只，其中 1 只无法解析')
        self.assertEqual(words[('file gone', 'preset', 3)], ['invalid', '读取失败', '读取失败: 没有这个文件', '0 / 6'])
        self.assertTrue(checks['reader down'].reason.endswith('reader down'))
        self.assertEqual(words[('reader down', 'preset', 3)],
                         ['unchecked', '无法校验', checks['reader down'].reason, '%d / 6' % checks['reader down'].built])
        # nothing chosen: the hint of the source, and of a filter that matches none
        for mode, hint in selection.EMPTY_HINTS.items():
            self.assertEqual(words[('blank', mode, 3)], ['empty', hint, '', ''])
        self.assertEqual(words[('blank', 'preset', 0)], ['empty', '没有匹配的队伍', '', ''])
        self.assertEqual(words[('passed', 'preset', 0)][0], 'valid')     # shown is shown, whatever the rows
        # of a random team the note says where it was drawn from
        self.assertEqual(words[('passed', 'random', 3)][2], '随机抽取自 OU 的 152 套预置队伍。' + selection.CHECK_SCOPE)
        # the first issue is the note while something is wrong
        self.assertEqual(words[('refused', 'paste', 3)][2], checks['refused'].issues[0].message)

    def test_the_colours_are_the_theme_s(self):
        import ui.dialogs.setup_theme as theme

        from ui.display import Color

        names = sorted(Color)
        hexes = sorted(set(theme.type_color(name) for name in names) | set(theme.TOKENS.values()))
        got = _run_setup({'rgb': [Color[name] for name in names], 'hexes': hexes}, """
var out = {type: INPUT.rgb.map(function (rgb) { return S.typeColor(rgb); }),
           on: INPUT.hexes.map(function (hex) { return S.textOn(hex); }), pairs: []};
INPUT.hexes.forEach(function (a) { INPUT.hexes.forEach(function (b) {
  out.pairs.push([a, b, S.contrast(a, b), S.contrast(b, a)]);
}); });
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got['type'], [theme.type_color(name) for name in names])
        self.assertEqual(got['on'], [theme.text_on(hex_color) for hex_color in hexes])
        self.assertEqual(len(got['pairs']), len(hexes) * len(hexes))
        for a, b, there, back in got['pairs']:
            self.assertAlmostEqual(there, theme.contrast(a, b), places=9)
            self.assertEqual(there, back)                          # the same both ways

    def test_the_icons_and_the_art(self):
        import re
        import ui.dialogs.setup_theme as theme
        kinds = ['check', 'cross', 'warning', 'info', 'search', 'star', 'star_outline', 'refresh', 'copy',
                 'export', 'dice', 'lock',                          # setup_theme.draw_icon's kinds
                 'home', 'battle', 'replay', 'bolt', 'chevrons', 'chevrons_right', 'chevron_right',   # the lobby's
                 'cards',                                           # the row of a game of the lobby (ui/games.py)
                 'pokeball']                                                      # the battle window's (the label of the slots)
        got = _run_setup({'kinds': kinds, 'tokens': theme.TOKENS}, """
var out = {icons: [], unknown: null};
INPUT.kinds.forEach(function (kind) { Object.keys(INPUT.tokens).forEach(function (name) {
  out.icons.push([kind, name, S.icon(kind, INPUT.tokens[name], 14)]);
}); });
out.sizes = ['16', '20'].map(function (size) {
  return (S.icon('check', '#FFFFFF', +size).match(/^<svg width="(\\d+)" height="(\\d+)"/) || []).slice(1);
});
try { S.icon('nope', '#FFFFFF'); } catch (e) { out.unknown = String(e.message || e); }
// an <img> that is given where the art is, or nothing (the assets have none)
var img = {attrs: {}, setAttribute: function (key, value) { this.attrs[key] = value; },
           removeAttribute: function (key) { delete this.attrs[key]; }};
var called = [];
S.setImage(img, 'assets/pkm/mew.gif', function () { called.push('none'); });
out.loaded = [img.attrs.src, typeof img.onload, typeof img.onerror];
S.setImage(img, null, function () { called.push('none'); });
out.none = [img.attrs.src === undefined, called.slice()];
S.setImage(img, 'assets/icon/mew.png', function () { called.push('gone'); });
img.onerror();                     // the file is not there after all: said once, and the handlers are let go
out.failed = [called.slice(1), img.onerror === null && img.onload === null];
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got['sizes'], [['16', '16'], ['20', '20']])
        self.assertIn('unknown icon', got['unknown'])
        self.assertEqual(len(got['icons']), len(kinds) * len(theme.TOKENS))
        for kind, name, svg in got['icons']:
            colour = theme.TOKENS[name]
            self.assertTrue(svg.startswith('<svg width="14" height="14" viewBox="0 0 100 100"'), (kind, svg[:60]))
            self.assertTrue(svg.endswith('</svg>'), kind)
            self.assertEqual(set(re.findall(r'#[0-9A-Fa-f]{6}', svg)), {colour}, kind)   # drawn in the colour asked for
        self.assertEqual(got['loaded'], ['assets/pkm/mew.gif', 'function', 'function'])
        self.assertEqual(got['none'], [True, ['none']])
        self.assertEqual(got['failed'], [['gone'], True])


# a page for the canvas of the animations (web/fx.js Stage), as a desk lays it out under a theme: the field 2 times as
# large on the screen (``SCALE``); the room 702 x 370 in the field's own pixels, what it shows of itself within its
# border; the backdrop's picture (1728 x 910: Obsidian's arena) 598 x 368, 52 and 1 in from the canvas's corner once
# the canvas is the room.  The canvas's own box follows what was said on its style (``cover``), else the style
# sheet's: the backdrop and 12 beyond it.  ``ctx()`` notes what is drawn in it
_ROOM_PAGE = r"""
function box(left, top, width, height) { return {left: left, top: top, width: width, height: height, right: left + width, bottom: top + height}; }
var SCALE = 2, asked = true;
var img = {complete: true, naturalWidth: 1728, naturalHeight: 910, getBoundingClientRect: function () { return box(102, 202, 1196, 736); }};
var bg = {clientLeft: 2, clientTop: 2, getBoundingClientRect: function () { return box(100, 200, 1200, 740); }, querySelector: function () { return img; }};
var room = {getBoundingClientRect: function () { return box(-4, 198, 1408, 744); }};
var holder = {style: {}, parentNode: bg, offsetParent: bg, getContext: function () { return {}; }, width: 600, height: 370};
holder.getBoundingClientRect = function () {
  var s = holder.style;
  if (!s.width) return box(76, 176, 624 * SCALE, 394 * SCALE);
  return box(102 + SCALE * parseFloat(s.left), 202 + SCALE * parseFloat(s.top), SCALE * parseFloat(s.width), SCALE * parseFloat(s.height));
};
Object.defineProperty(holder, 'clientWidth', {get: function () { return holder.style.width ? parseFloat(holder.style.width) : 624; }});
Object.defineProperty(holder, 'clientHeight', {get: function () { return holder.style.height ? parseFloat(holder.style.height) : 394; }});
globalThis.getComputedStyle = function () { return {borderLeftWidth: '2px', borderTopWidth: '2px', borderRightWidth: '2px', borderBottomWidth: '2px'}; };
globalThis.document = {documentElement: {getAttribute: function () { return 'desktop'; }}};
function label() { return {getBoundingClientRect: function () { return box(0, 0, 0, 0); }, classList: {contains: function () { return false; }},
                           querySelector: function () { return null; }}; }
function stage() { return new FX.Stage(holder, {}, {my: label(), foe: label(), plate_frame: {getBoundingClientRect: function () { return box(0, 0, 1400, 764); }}}); }
function ctx() {
  return {drawn: [], fills: [], fillStyle: '', globalAlpha: 1,
          drawImage: function (picture, x, y, w, h) { this.drawn.push([picture === img ? 'scene' : 'pic', Math.round(x * 100) / 100, Math.round(y * 100) / 100, Math.round(w * 100) / 100, Math.round(h * 100) / 100]); },
          fillRect: function (x, y, w, h) { this.fills.push([this.globalAlpha, x, y, w, h]); }};
}
PBE.arena = {room: function () { return asked ? room : null; }, wash: function () {}, soft: function () { return 0; }, ground: function () {}};
"""

_ROOM_BODY = r"""
var out = {}, st, c;
function said() { return Object.assign({}, holder.style); }   // what the canvas's style says now
// the client's own canvas: the backdrop and its bleed, as the style sheet has it, clipped by #bg; the backdrop's box
// is what is drawn over
asked = false;
st = stage(); st.layout();
out.client = [st.room, st.view, said(), st.w, st.h, st.origin, [holder.width, holder.height]];
c = ctx(); st.fill(c); st.plane(c, {picture: null, x: 0, y: 0, opacity: 255, colour: [1, 2, 3], colourOpacity: 128});
st._backdrop(c, {x: 0, y: 0});
out.clientDraw = [c.fills.slice(), c.drawn.slice()];
c = ctx();
st.plane(c, {picture: {width: 100, height: 50}, x: 0, y: 0, opacity: 255, colour: [0, 0, 0, 0], colourOpacity: 0});
out.clientTiles = c.drawn.slice();
// under a theme, on a desk: the canvas is the room
asked = true;
st.layout();
out.room = [st.room, st.view, said(), st.w, st.h, st.origin, st.size, [holder.width, holder.height]];
c = ctx(); st.fill(c); st.plane(c, {picture: null, x: 0, y: 0, opacity: 255, colour: [1, 2, 3], colourOpacity: 128});
out.roomFills = c.fills.slice();
c = ctx();
st.plane(c, {picture: {width: 100, height: 50}, x: 0, y: 0, opacity: 255, colour: [0, 0, 0, 0], colourOpacity: 0});
out.roomTiles = c.drawn.slice();
c = ctx(); st._backdrop(c, {x: 0, y: 0}); out.scene = c.drawn.slice();
c = ctx(); st._backdrop(c, {x: 4, y: -6}); out.shaken = c.drawn.slice();
// the frames of what stays on the field go on over what stands beside the field
st.cel = function (items, cel, run) { items.push([cel[0], run.map.at(0, 0, 4, 0)[0]]); };
var layer = {id: 'common:rain', clip: {n: 1, frames: [[[7], [8]]], keep: {loop: [0, 1]}}, t0: 0, frame: 0, age: 0};
st._tick(layer, 10);
var items = []; st._layerCels(items, layer, 10); out.rain = items.slice();
st.view = [-12, -1, 650, 369]; items = []; st._layerCels(items, layer, 10); out.atTheBleed = items.slice();
st.view = [-13, -1, 650, 369]; items = []; st._layerCels(items, layer, 10); out.pastTheBleed = items.slice();
// the theme off, or the page a phone's: the canvas is the style sheet's again
asked = false;
st.layout();
out.cleared = [st.room, st.view, said(), st.origin, [holder.width, holder.height]];
// a room that lays out nothing yet: nothing is said, and the canvas is not the room's
st = stage();
var none = st.cover({getBoundingClientRect: function () { return box(0, 0, 0, 0); }}, 2);
out.nothing = [none, st.room, said()];
out.unasked = [st.cover(null, 2), said()];
process.stdout.write(JSON.stringify(out));
"""


def _near(got, want, places=2):
    """two structures equal, numbers to ``places`` (floating sums in different orders)"""
    if isinstance(want, (list, tuple)):
        assert isinstance(got, list) and len(got) == len(want), (got, want)
        return all(_near(g, w, places) for g, w in zip(got, want))
    if isinstance(want, dict):
        assert isinstance(got, dict) and got.keys() == want.keys(), (got, want)
        return all(_near(got[k], want[k], places) for k in want)
    if isinstance(want, (int, float)) and not isinstance(want, bool):
        return abs(got - want) <= 0.5 * 10 ** -places + 1e-9
    return got == want


def _run_fx(input, body, setup=''):
    """What `body` prints, run after pbe.js, format.js, gif.js and fx.js in node with INPUT, FX (PBE.fx) and
    GIF (PBE.gif) bound; ``setup`` is run before INPUT (a page for the stage: ``_ROOM_PAGE``)."""
    program = ''.join(_read(name) + '\n' for name in ('pbe.js', 'format.js', 'gif.js', 'fx.js'))
    program += 'var FX = globalThis.PBE.fx, GIF = globalThis.PBE.gif;\n' + setup + '\nvar INPUT = ' + json.dumps(input) + ';\n'
    result = subprocess.run([_node(), '-'], input=program + body + '\n', stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, encoding='utf-8')
    if result.returncode != 0:
        raise AssertionError('node failed:\n' + result.stderr[-2000:])
    return json.loads(result.stdout)


# app.js over a page of elements with a memory (what a browser gives is looked at there, docs/WEB_CLIENT.md,
# section 6): ``node()`` is an element -- its children, its classes, its attributes, a number of its own --,
# ``element(id)`` the page's element of that id, ``page`` what was made and told.  The lobby (what open()
# hands back), the client, the tables and the login dialog are stand-ins that record what app.js does with
# them; the window is ClientUI's own (its ``waits`` and ``close``), built without its widgets.
_TABS_PAGE = r"""
var page = {ids: {}, serial: 0, told: [], on: {}, interval: null, cleared: [], made: [], login: undefined, throwing: false,
            files: [], said: [], replay: undefined};      // the files of a replay handed to start; what was said of one; what the server answers
function box(left, top, width, height) { return {left: left, top: top, right: left + width, bottom: top + height, width: width, height: height}; }
function node(id, tag) {
  var e = {id: id || '', tag: tag || 'div', n: ++page.serial, children: [], parentNode: null, title: '', type: '', textContent: '',
           innerHTML: '', onclick: null, clientWidth: 1136, clientHeight: 744, _box: null,
           style: {setProperty: function () {}}, _attrs: {}, _classes: []};
  e.getBoundingClientRect = function () { return e._box || box(0, 0, e.clientWidth, e.clientHeight); };   // where it is on a desk's page, once said
  e.classList = {
    add: function (c) { if (e._classes.indexOf(c) < 0) e._classes.push(c); },
    remove: function (c) { var i = e._classes.indexOf(c); if (i >= 0) e._classes.splice(i, 1); },
    toggle: function (c, on) { if (on === undefined) on = e._classes.indexOf(c) < 0; e.classList[on ? 'add' : 'remove'](c); return on; },
    contains: function (c) { return e._classes.indexOf(c) >= 0; }};
  e.setAttribute = function (name, value) { e._attrs[name] = String(value); };
  e.getAttribute = function (name) { return name in e._attrs ? e._attrs[name] : null; };
  e.appendChild = function (c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = e; e.children.push(c); return c; };
  e.removeChild = function (c) { var i = e.children.indexOf(c); if (i < 0) throw new Error('not its child'); e.children.splice(i, 1); c.parentNode = null; return c; };
  e.cloneNode = function () { var c = node(e.id, e.tag); c._classes = e._classes.slice(); return c; };
  return e;
}
function element(id) { return page.ids[id] || (page.ids[id] = node(id)); }
element('battle_host').appendChild(element('window'));       // as index.html has them: the page's own window in the room of the windows
element('battle_tabs')._classes.push('hidden');              // and the strip of the tabs, hidden until there are two
// the lobby's parts app.js place_strip measures, as a desk's page of 1440 x 900 has them: the lobby itself, the main area (the body's
// margin of 16, the sidebar of 248 and the gap of 24 from its left edge; under the header of 64), the name of the app, the header's badge
var PARTS = {'#lobby': box(0, 0, 1440, 900), '.lb-main': box(288, 64, 1136, 772), '.lb-brand': box(60, 20, 185, 24), '.lb-badge': box(1286, 22, 138, 20)};
globalThis.document = {getElementById: element, createElement: function (tag) { return node('', tag); }, title: '',
                       documentElement: node('html'), addEventListener: function () {},
                       querySelector: function (selector) { var e = element(selector); e._box = PARTS[selector] || e._box; return e; }};
globalThis.addEventListener = function (kind, one) { page.on[kind] = one; };
globalThis.innerWidth = 1440; globalThis.innerHeight = 900;
globalThis.setInterval = function (one, ms) { page.interval = [one, ms]; return 7; };
globalThis.clearInterval = function (handle) { page.cleared.push(handle); page.interval = null; };
PBE.api = {config: function () { return Promise.resolve({fx: false}); }, moves: function () { return Promise.resolve({}); },
           presets: function () { return Promise.resolve({}); },
           // the server reads the file of a replay the lobby's row chose (POST /api/replay/open): a replay by default, what page.replay says otherwise;
           // since batch 4h of the refactor it says with the snapshots what the window shows of each (views, prompts, cues)
           open_replay: function (file) { page.files.push(file); return Promise.resolve(page.replay || {ok: true, snapshots: [{state: {round: 1}}],
               views: [{round: 1, prompt: {kind: 'replay', text: 'Replay · Round 1'}}],
               prompts: [{sent: {kind: 'idle', text: ''}, replay: {kind: 'replay', text: 'Replay · Round 1'}, replay_done: {kind: 'replay', text: 'Replay finished'}}],
               cues: [null]}); }};
PBE.dialogs = {login: function () { return Promise.resolve(page.login); },
               critical: function (title, text) { page.said.push([title, text]); return Promise.resolve(true); }};
var lobby = {told: [], options: null};
['gone', 'shown', 'closed', 'back', 'failed', 'waiting'].forEach(function (name) {
  lobby[name] = function () { lobby.told.push([name].concat(Array.prototype.slice.call(arguments))); };
});
lobby.layout = function (compact) { lobby.told.push(['layout', compact]); };
PBE.lobby = {open: function (options) { lobby.options = options; return lobby; }, load_failed: function (error) { page.failed = error; }};
function told() {                      // what the lobby was told since last asked (an error: its message)
  var t = lobby.told;
  lobby.told = [];
  return t.map(function (one) { return one.map(function (x) { return x instanceof Error ? 'Error: ' + x.message : x; }); });
}
PBE.Client = function (uid) { this.uid = uid; this.shut = 0; };
PBE.Client.prototype.shutdown = function () { this.shut += 1; };
PBE.Client.prototype.set_ui = function (ui) { this.ui = ui; };
var real = PBE.ClientUI;
PBE.ClientUI = function (client, uid, online, replay_only, el) {   // the window as a record of what it was given and asked
  var ui = Object.create(real.prototype);
  if (page.throwing) { page.throwing = false; throw new Error('no window'); }
  ui.client = client; ui.uid = uid; ui.online = online; ui.replay_only = replay_only; ui.el = el || null;
  ui.root = ui.el || element('window');
  ui.action_required = null; ui._battle_over = false; ui._menu_timer = null; ui.fx = null;
  ui.closed = 0; ui.cancelled = 0; ui.relaid = 0; ui.set_up = null; ui.online_with = null;
  ui._shutdown_battle_environment = function () { ui.closed += 1; client.shutdown(); };
  ui._cancel_replay = function () { ui.cancelled += 1; };
  ui.relayout = function () { ui.relaid += 1; };
  ui.apply_setup = function (setup) { ui.set_up = setup; };
  ui.go_online = function (team, info) { ui.online_with = [team, info]; };
  ui.open_replay = function (name, snapshots, shown) { ui.opened_with = [name, snapshots, shown]; };   // a file of a replay opened in it, with what the server worked out for it
  client.set_ui(ui);                                // as the window's own constructor does
  page.made.push(ui);
  return ui;
};
"""

_BODY = r"""
var out = [], app = PBE.app, own = element('window'), host = element('battle_host'), strip = element('battle_tabs');
var SIG = PBE.const.Signal, TEAM = {team: 'TEXT|ou|eA==', ai_level: 'genius'};
function windows() {                 // of each window: its number; its element (the page's own, or a copy by its number) and whether it is on show;
  return app.windows.map(function (w) {   // its tab's classes; which tab is selected; what the tab holds (its children, and the name it says); whether its window is closed; whether it is the one on show
    return [w.number, w.el === own ? 'own' : 'copy#' + w.el.n, w.el._classes.join(' ') || '-', w.tab._classes.join(' ') || '-',
            w.tab._attrs['aria-selected'], w.tab.children.map(function (c) { return c.className; }).join(' ') + ':' + w.tab.children[1].textContent + ':' + w.tab.title,
            w.ui.closed, w.ui === app.ui, w.tab.parentNode === strip]; });
}
function at() { return app.windows.map(function (w) { return w.ui; }).indexOf(app.ui); }
function start(mode, setup) { lobby.options.start(mode, setup === undefined ? TEAM : setup); }
function shut() { return page.made.map(function (ui) { return ui.closed; }); }
var strip_states = [];                // of the strip (its classes) and of the room of the windows (told whether the strip is there)
function strip_state() { strip_states.push([strip._classes.join(' '), host._attrs['data-stripped']]); }
function placed() { return [strip.style.left, strip.style.maxWidth]; }    // where the strip stands on a desk (app.js place_strip)
setTimeout(function () {
  strip_state();
  out.push(['ready', app.windows.length, Object.keys(lobby.options).sort(), host.children.length, host.children[0] === own, strip._classes.join(' '),
            typeof page.on.beforeunload, page.interval, document.documentElement._attrs['data-layout'], app.ui, app.client]);
  start('1');
  lobby.options.resized();                    // as the lobby tells when the page of the window is shown (show_page): fit()
  out.push(['one', windows(), host.children.map(function (c) { return c.n; }), strip._classes.join(' '), strip.children.length, told(),
            page.made[0].root === own, page.made[0].uid, page.made[0].set_up === TEAM, page.made[0].online, page.made[0].replay_only,
            page.made[0].client.uid, page.made[0].client.ui === page.made[0], page.made[0].el === null, own.style.transform]);
  app.windows[0].ui.action_required = SIG.Switch;    // it waits for its lead: the watch reads the windows (four times a second)
  out.push(['the watch', page.interval[1], page.interval[0]()]);
  start('1');
  lobby.options.resized();
  strip_state();
  out.push(['two', windows(), host.children.map(function (c) { return c.n; }), strip._classes.join(' '), told(),
            page.made[1].root === own, page.made[1].el === page.made[1].root, page.made[1].uid, page.made[1].set_up === TEAM,
            placed(), own.style.transform]);                     // the strip on a desk: placed; a battle on: room for the panel
  lobby.options.show('battle');                      // the row of the battles while that battle is the one on show (on another page of the lobby)
  out.push(['row', windows().map(function (w) { return w[7]; }), told()]);   // which of them is on show
  app.windows[0].tab.onclick();                      // the tab of the first one
  app.windows[1].ui.action_required = SIG.Move;
  page.interval[0]();
  out.push(['tab', windows(), told(), document.title]);
  var cross = app.windows[0].tab.children[2], event = {stopped: 0, stopPropagation: function () { this.stopped += 1; }};
  out.push(['the tab holds', app.windows[0].tab.type, app.windows[0].tab.tag, app.windows[0].tab._attrs.role, cross._attrs.role, cross._attrs['aria-label'],
            cross.innerHTML.indexOf('<svg') > 0, typeof cross.onclick]);
  // the replay: the lobby's row of it asked for a file first (lobby.js open_replay, PBE.dialogs.open_file) and hands it to start; the
  // server reads the file (PBE.api.open_replay) before a window is made
  start('3', {name: 'a_replay.pbr.gz'});
  out.push(['the file is read first', app.windows.length, page.made.length, host.children.length, told(), page.files.slice()]);
  setTimeout(after_the_file, 0);
}, 20);
function after_the_file() {
  var replay = page.made[2];
  out.push(['replay', windows(), host.children.map(function (c) { return c.n; }), told(), document.title, replay.replay_only, replay.uid,
            app.windows[2].tab.children.length, replay.opened_with]);
  lobby.options.show('battle');                      // from the replay: the last battle opened
  out.push(['row again', at(), told(), document.title]);
  lobby.options.show('replay');                      // asked for again while it is on the page: shown, not opened again
  out.push(['replay again', at(), app.windows[2].el._classes.join(' '), app.windows.length, page.made.length, told()]);
  page.replay = {ok: true, snapshots: [{state: {round: 2}}],
                 views: [{round: 2, prompt: {kind: 'replay', text: 'Replay · Round 2'}}],
                 prompts: [{sent: {kind: 'idle', text: ''}, replay: {kind: 'replay', text: 'Replay · Round 2'}, replay_done: {kind: 'replay', text: 'Replay finished'}}],
                 cues: [null]};
  start('3', {name: 'another.pbr.gz'});              // a file chosen while the replay is on the page: it takes the place of what the window showed
  setTimeout(after_another_file, 0);
}
function after_another_file() {
  out.push(['another file', app.windows.length, page.made.length, at(), page.made[2].opened_with, told(), page.files.slice(-1)]);
  page.replay = {ok: false, error: 'This file is a replay of the old format (a pickle, .pkl). Convert it first with '
                 + '"python tools/convert_replay.py <the file>"; the converted file opens.'};
  start('3', {name: 'old.pkl'});                     // a file of the old format: nothing is opened, the lobby is told back, and it is said
  setTimeout(after_no_replay, 0);
}
function after_no_replay() {
  out.push(['old format', app.windows.length, page.made.length, at(), told(), page.said]);
  page.replay = undefined;
  var event = {stopped: 0, stopPropagation: function () { this.stopped += 1; }};
  app.windows[2].tab.children[1].onclick(event);     // the cross of the replay's tab (its last child: no dot before the name): the window is closed, the tab is not pressed
  out.push(['replay closed', windows(), host.children.map(function (c) { return c.n; }), strip.children.length, shut(), event.stopped, told()]);
  app.close_window(app.windows[1]);                  // the one on show: the one before it is shown
  out.push(['shown closed', windows(), strip._classes.join(' '), told()]);
  app.close_window(app.windows[0]);                  // the last one: the page's own element stays for the next window, hidden
  out.push(['last closed', windows(), host.children.map(function (c) { return c.n; }), own._classes.join(' '), strip._classes.join(' '), strip.children.length,
            page.interval, page.cleared.slice(), shut(), app.ui, app.client, told()]);
  start('1');
  app.windows[0].ui._battle_over = true;             // its battle is over: the tab says so (muted), and it does not wait
  start('1');
  page.interval[0]();
  out.push(['over', windows().map(function (w) { return [w[0], w[3], w[6]]; }), told()]);
  var mine = app.windows[0], other = app.windows[1];
  mine.el.clientWidth = 900; mine.el.clientHeight = 500; host.clientWidth = 900; host.clientHeight = 500;
  page.on.resize();
  out.push(['scaled', mine.el.style.transform, other.el.style.transform, [mine.ui.relaid, other.ui.relaid]]);
  globalThis.innerWidth = 390; globalThis.innerHeight = 844;    // a phone: not scaled, and each window is laid out again for it
  page.on.resize();
  out.push(['phone', mine.el.style.transform, other.el.style.transform, [mine.ui.relaid, other.ui.relaid], document.documentElement._attrs['data-layout'], told(),
            placed()]);
  globalThis.innerWidth = 1440; globalThis.innerHeight = 900;
  page.on.resize();
  out.push(['desk again', mine.el.style.transform, [mine.ui.relaid, other.ui.relaid], told(), placed()]);
  strip_state();
  page.on.beforeunload();                            // the tab is closed: every window on the page is closed with it
  out.push(['unload', shut()]);
  lobby.options.leave('replay');                     // no replay on the page: nothing
  out.push(['nothing to leave', app.windows.length, shut(), told()]);
  lobby.options.leave('battle');                     // the cross of the row of the battles: every battle on the page (with one, that is the one)
  out.push(['row cross', app.windows.length, page.interval, page.cleared.slice(), told(), host.children.length]);
  start('1');                                        // a window after all that: the page's own element again, and the next number
  out.push(['after', windows(), host.children.map(function (c) { return c.n; }), page.interval !== null, told()]);
  page.login = null;                                 // the login cancelled: no window, the lobby is told (back)
  start('2');
  setTimeout(function () {
    out.push(['login cancelled', app.windows.length, page.made.length, told()]);
    page.throwing = true;                            // the window cannot be built: the copy made for it goes, and the lobby is told why
    start('1');
    out.push(['no window', app.windows.length, page.made.length, host.children.map(function (c) { return c.n; }), host.children[0].parentNode === host, told()]);
    app.close_window(app.windows[0]);
    page.throwing = true;                            // with the page's own element free, no copy is made
    start('1');
    out.push(['no window, own', app.windows.length, host.children.length, told()]);
    strip_state();
    out.push(['the strip', strip_states]);
    process.stdout.write(JSON.stringify(out));
  }, 20);
}
"""


def _run_app():
    """What ``_BODY`` prints, run with pbe.js, format.js, battle.js and setup.js, the page of ``_TABS_PAGE`` and app.js
    in node: app.js starts over that page, and the body opens windows on it."""
    program = ''.join(_read(name) + '\n' for name in ('pbe.js', 'format.js', 'battle.js', 'setup.js'))
    program += 'var real = PBE.ClientUI;\n' + _TABS_PAGE + '\n' + _read('app.js') + '\n' + _BODY
    result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, encoding='utf-8')
    if result.returncode != 0:
        raise AssertionError('node failed:\n' + result.stderr[-2000:])
    return json.loads(result.stdout)


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class BattleTabsTests(unittest.TestCase):
    """Several windows on the page of the battle at once, each in a tab of its own (app.js; ``ui/lobby.py`` and
    ``tests/test_ui_lobby.py`` BattleTabsTests on the desktop): app.js is run over a page of elements with a
    memory (``_TABS_PAGE``), with stand-ins for the lobby, the client and the tables, and the body (``_BODY``)
    does what the lobby's Start, the replay's row, the tabs, their crosses and the rows' crosses do, and what
    a resize and the closing of the tab do.  What the browser draws is looked at there (docs/WEB_CLIENT.md,
    section 6)."""

    def test_windows_come_and_go_each_in_a_tab_of_its_own(self):
        got = _run_app()
        self.assertEqual(len(got), 28)
        # the page is ready: the lobby is given what it may call; nothing is open; the window of the page is in the room of the windows
        self.assertEqual(got[0], ['ready', 0, ['config', 'leave', 'resized', 'show', 'start'], 1, True, 'hidden', 'function', None, 'desktop', None, None])   # the strip starts hidden (index.html)
        own, copy1, copy2 = got[1][2][0], got[3][1][1][1], got[8][1][2][1]     # the elements, by the numbers the page gave them
        # the lobby has told that the page of the window is shown (as show_page does): the window is laid out for the
        # screen it has and is not scaled -- until 2026-12-12 it was scaled to the page less the panel's room and moved
        # right by half the panel (the menu of the battle stood in it); nothing is written on the element's style
        fitted = None

        # what the server worked out for the snapshots of a file: a view model, the prompts and the cues of each
        # snapshot -- one snapshot, without a beat
        def opened(round_no):
            text = 'Replay · Round %d' % round_no
            return {'views': [{'round': round_no, 'prompt': {'kind': 'replay', 'text': text}}],
                    'prompts': [{'sent': {'kind': 'idle', 'text': ''}, 'replay': {'kind': 'replay', 'text': text},
                                 'replay_done': {'kind': 'replay', 'text': 'Replay finished'}}], 'cues': [None]}
        # one battle: built in the page's own element, with the lobby's set-up; its tab is named by its number, with the room of a dot
        # before the name and a cross after it; the strip is not on show (from the second window on)
        self.assertEqual(got[1][1], [[1, 'own', '-', 'on', 'true', 'battle-dot battle-name lb-close:对战 1:对战 1', 0, True, True]])
        self.assertEqual(got[1][2:5], [[own], 'hidden', 1])
        self.assertEqual(got[1][5], [['layout', False], ['shown', 'battle'], ['waiting', 0], ['gone', 'battle']])
        self.assertEqual(got[1][6:], [True, 1, True, False, False, 1, True, False, fitted])
        self.assertEqual(got[2], ['the watch', 250, None])            # the windows are read for their tabs four times a second
        # a second battle: in a copy of the page's element, with the set-up as the first had it; the first one, which waits
        # for its lead and is not on show, has the dot; the strip is on show; the row of the battles counts the one that waits
        self.assertEqual(got[3][1], [[1, 'own', 'hidden', 'waiting', 'false', 'battle-dot battle-name lb-close:对战 1:对战 1', 0, False, True],
                                     [2, copy1, '-', 'on', 'true', 'battle-dot battle-name lb-close:对战 2:对战 2', 0, True, True]])
        self.assertEqual(got[3][2:5], [[own, int(copy1[5:])], '', [['waiting', 0], ['shown', 'battle'], ['waiting', 1], ['gone', 'battle']]])
        # the strip is placed in the header (284 from the lobby's left edge, 978 wide at most on a desk's page of 1440 x 900); the panel's
        # room is kept while a battle is on
        self.assertEqual(got[3][5:], [False, True, 1, True, ['284px', '978px'], fitted])
        # the row of the battles while its battle is the one on show (the lobby was on another page): that page again, nothing else
        self.assertEqual(got[4], ['row', [False, True], [['shown', 'battle'], ['waiting', 1]]])
        # the tab of the first one: it is on show, and now the other one waits (a move is asked for in it)
        self.assertEqual([w[:4] for w in got[5][1]], [[1, 'own', '-', 'on'], [2, copy1, 'hidden', 'waiting']])
        self.assertEqual(got[5][2:], [[['shown', 'battle'], ['waiting', 0], ['waiting', 1]], 'Pokémon Battle Env'])
        # what a tab is: a button of role tab, holding the cross as a row of the navigation does
        self.assertEqual(got[6], ['the tab holds', 'button', 'button', 'tab', 'button', '关闭', True, 'function'])
        # the replay: the file the row chose is read by the server first -- no window until it is read
        self.assertEqual(got[7], ['the file is read first', 2, 2, 2, [], [{'name': 'a_replay.pbr.gz'}]])
        # … then one more tab, without the room of a dot, and the window plays the file from what the server worked out for it
        # (open_replay is given it with the snapshots); the two battles wait while it is on show; the title of the page says so
        self.assertEqual([w[:5] for w in got[8][1]], [[1, 'own', 'hidden', 'waiting', 'false'],
                                                     [2, copy1, 'hidden', 'waiting', 'false'],
                                                     [None, copy2, '-', 'on', 'true']])
        self.assertEqual(got[8][1][2][5], 'battle-name lb-close::回放')
        self.assertEqual(got[8][2:], [[own, int(copy1[5:]), int(copy2[5:])], [['shown', 'replay'], ['waiting', 2], ['gone', 'replay']],
                                      'Pokémon Battle Env — Replay', True, 0, 2,
                                      ['a_replay.pbr.gz', [{'state': {'round': 1}}],
                                       dict(opened(1), name='a_replay.pbr.gz', snapshots=[{'state': {'round': 1}}])]])
        # the row of the battles, then the replay's: what each stands for is on show again (the last battle opened), none is opened again
        self.assertEqual(got[9], ['row again', 1, [['shown', 'battle'], ['waiting', 1]], 'Pokémon Battle Env'])
        self.assertEqual(got[10], ['replay again', 2, '', 3, 3, [['shown', 'replay'], ['waiting', 2]]])     # the replay's element has no class: it is on show
        # a file chosen while the replay is on the page: the server reads it, the window of the replay is the one on show and plays the
        # file in the place of what it showed, and the lobby is told back; no window is added
        self.assertEqual(got[11], ['another file', 3, 3, 2,
                                  ['another.pbr.gz', [{'state': {'round': 2}}], dict(opened(2), ok=True, snapshots=[{'state': {'round': 2}}])],
                                  [['shown', 'replay'], ['waiting', 2], ['back']], [{'name': 'another.pbr.gz'}]])
        # a file of the old format (a pickle, not opened since batch 4i of the refactor): nothing is opened, the replay that
        # was on goes on as it was, the page says what the server said of it (to convert it), and the lobby is told back
        self.assertEqual(got[12], ['old format', 3, 3, 2, [['back']],
                                  [['Open replay', 'Could not read file:\nThis file is a replay of the old format (a pickle, .pkl). '
                                    'Convert it first with "python tools/convert_replay.py <the file>"; the converted file opens.']]])
        # the cross of a tab: its window is closed -- the replay in it cancelled first, its line shut -- and the tab is not pressed;
        # the copy of the element goes with it, the page's own stays for the next window.  The replay was the one on show: the battle
        # before it is on show now, and the other battle waits
        self.assertEqual(got[13][1][0][:4], [1, 'own', 'hidden', 'waiting'])
        self.assertEqual(got[13][1][1][:4], [2, copy1, '-', 'on'])
        self.assertEqual(got[13][2:], [[own, int(copy1[5:])], 2, [0, 0, 1], 1, [['shown', 'battle'], ['waiting', 1], ['closed', 'replay', 2]]])
        # the one on show is closed: the one before it is shown; with one window left the strip is not on show
        self.assertEqual(got[14][1][0][:4], [1, 'own', '-', 'on'])
        self.assertEqual(got[14][2:], ['hidden', [['shown', 'battle'], ['waiting', 0], ['closed', 'battle', 1]]])
        # the last one: the lobby is on its own page again (told so), the count is nought, the watch stops, the page's own element waits hidden
        self.assertEqual(got[15], ['last closed', [], [own], 'hidden', 'hidden', 0, None, [7], [1, 1, 1], None, None,
                                  [['waiting', 0], ['closed', 'battle', 0]]])
        # a battle that is over: its tab says so (muted) and it is not one that waits
        self.assertEqual(got[16], ['over', [[3, 'over', 0], [4, 'on', 0]],
                                  [['shown', 'battle'], ['waiting', 0], ['gone', 'battle'], ['shown', 'battle'], ['waiting', 0], ['gone', 'battle'],
                                   ['waiting', 0]]])
        # the window is not scaled to the room of its page (it is laid out for the screen it has: fit()); on a phone each
        # is laid out again for it -- "tall" for 390 x 844 -- and laid out again on a desk, and the lobby is told each time
        self.assertEqual(got[17], ['scaled', None, None, [0, 0]])
        self.assertEqual(got[18], ['phone', None, None, [1, 1], 'tall', [['layout', True]], ['', '']])
        self.assertEqual(got[19], ['desk again', None, [2, 2], [['layout', False]], ['284px', '978px']])
        # the tab of the browser is closed: every window on the page is closed with it (its battle stopped)
        self.assertEqual(got[20], ['unload', [1, 1, 1, 1, 1]])
        # the cross of a row: nothing of that kind on the page, nothing happens; with battles on it, each is closed
        self.assertEqual(got[21], ['nothing to leave', 2, [1, 1, 1, 1, 1], []])
        self.assertEqual(got[22], ['row cross', 0, None, [7, 7], [['closed', 'battle', 1], ['waiting', 0], ['closed', 'battle', 0]], 1])
        # a battle after all that: the page's own element again, the next number, the watch again
        self.assertEqual(got[23][1][0][:5], [5, 'own', '-', 'on', 'true'])
        self.assertEqual(got[23][2:], [[own], True, [['shown', 'battle'], ['waiting', 0], ['gone', 'battle']]])
        # the login cancelled: no window is made, and the lobby is told (back)
        self.assertEqual(got[24], ['login cancelled', 1, 6, [['back']]])
        # a window that cannot be built: the copy made for it goes, and the lobby is told why; with the page's own element free, no copy is made
        self.assertEqual(got[25], ['no window', 1, 6, [own], True, [['failed', 'Error: no window']]])
        self.assertEqual(got[26], ['no window, own', 0, 1, [['waiting', 0], ['closed', 'battle', 0], ['failed', 'Error: no window']]])
        # the strip of the tabs and what the room of the windows is told: nothing on show to begin with, the strip from the second
        # window on, gone with the last one -- on a phone the window brings the top safe area itself then (lobby.css)
        self.assertEqual(got[27], ['the strip', [['hidden', None], ['', 'true'], ['', 'true'], ['hidden', 'false']]])



def _run_lobby(input, body):
    """What `body` prints, run after pbe.js, setup.js and lobby.js in node with INPUT, S
    (PBE.setup) and L (PBE.lobby) bound."""
    program = (_read('pbe.js') + '\n' + _read('setup.js') + '\n' + _read('lobby.js')
               + '\nvar S = globalThis.PBE.setup, L = globalThis.PBE.lobby;\n')
    program += 'var INPUT = ' + json.dumps(input) + ';\n' + body + '\n'
    result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, encoding='utf-8')
    if result.returncode != 0:
        raise AssertionError('node failed:\n' + result.stderr[-2000:])
    return json.loads(result.stdout)


# What four sprites decode to (the files are the assets' own; the frames as Pillow reads them, with the
# colour of transparent pixels set to zero): [width, height, frames, the first delay, the CRC of the first,
# the middle and the last frame, and a pixel of the first frame at its centre]
SPRITES = {
    'abomasnow.gif': [128, 87, 59, 30, '309de766', 'a309c561', '69c7aa01', [251, 253, 254, 255]],
    'mr.-mime.gif': [75, 76, 75, 30, 'd45aab11', '1cd4290b', 'd9f606f7', [215, 204, 207, 255]],
    # the back sprites of an older style: each picture over a colour table of its own, on interlaced lines
    'back/krabby.gif': [58, 52, 40, 30, '52e0bfd0', '63b42b7a', '5742e22b', [40, 40, 40, 255]],
    'back/zubat.gif': [108, 88, 40, 30, 'f9b4762e', '298c0701', 'e919533f', [59, 114, 142, 255]],
}
_CRC = """function crc32(u8) { var c, crc = 0xFFFFFFFF; for (var i = 0; i < u8.length; i++) {
  c = (crc ^ u8[i]) & 0xFF; for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; crc = (crc >>> 8) ^ c; }
return ('00000000' + ((crc ^ 0xFFFFFFFF) >>> 0).toString(16)).slice(-8); }"""
_DECODED = """function decoded(b64) {
  var text = atob(b64), bytes = new Uint8Array(text.length), i, gif, out, d, at;
  for (i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
  gif = GIF.decode(bytes);
  out = {size: [gif.width, gif.height, gif.loops, gif.frames.length, gif.frames[0].delay], crc: [], pixel: null};
  for (i = 0; i < gif.frames.length; i++) {
    d = gif.frames[i].data;
    for (var p = 0; p < d.length; p += 4) if (d[p + 3] === 0) d[p] = d[p + 1] = d[p + 2] = 0;
    if (i === 0 || i === Math.floor(gif.frames.length / 2) || i === gif.frames.length - 1) out.crc.push(crc32(d));
  }
  at = (Math.floor(gif.height / 2) * gif.width + Math.floor(gif.width / 2)) * 4;
  out.pixel = Array.prototype.slice.call(gif.frames[0].data, at, at + 4);
  return out;
}"""


# The three buttons of the animations as elements with a memory, for the player's binding in node (what a
# browser gives is looked at there, docs/WEB_CLIENT.md, section 6): ``opened(online, values)`` is a page
# whose player is bound, with ``values`` what the settings kept before; ``shown(player)`` is what the three
# buttons -- Animation, Sound, Speed -- show: their classes, and whether they can be pressed.
_BUTTON_PAGE = r"""
var stored = null, writes = [], elements = {};
globalThis.localStorage = {getItem: function () { return stored; }, setItem: function (key, value) { stored = value; writes.push(value); }};
function element(id) {
  var classes = [];
  return {id: id, disabled: false, innerHTML: '', _classes: classes, _tip: '',
          classList: {add: function (c) { if (classes.indexOf(c) < 0) classes.push(c); },
                      remove: function (c) { var i = classes.indexOf(c); if (i >= 0) classes.splice(i, 1); },
                      toggle: function (c, on) { if (on === undefined) on = classes.indexOf(c) < 0; this[on ? 'add' : 'remove'](c); return on; },
                      contains: function (c) { return classes.indexOf(c) >= 0; }},
          setAttribute: function (name, value) { if (name === 'data-tip') this._tip = value; if (name === 'data-fx') this._fx = value; },
          removeAttribute: function (name) { if (name === 'data-tip') this._tip = ''; }};
}
var listeners = [];                      // what the players put on the page ([kind, listener])
globalThis.document = {getElementById: function (id) { return elements[id] || (elements[id] = element(id)); },
                       addEventListener: function (kind, one) { listeners.push([kind, one]); },
                       removeEventListener: function (kind, one) {
                         var at = -1;
                         listeners.forEach(function (kept, i) { if (at < 0 && kept[0] === kind && kept[1] === one) at = i; });
                         if (at >= 0) listeners.splice(at, 1);
                       },
                       documentElement: {setAttribute: function () {}}};
PBE.setup = {icon: function (kind) { return '<i data-icon="' + kind + '"></i>'; }};   // setup.js draws the figure
PBE.config = {fx: true};
function opened(online, values) {            // a page opened: its player is bound (ClientUI.init calls fx.bind)
  if (values) stored = JSON.stringify(values);
  var player = Object.create(FX.Player.prototype);
  player.ui = {online: online, myPivot: {}, foePivot: {},
               root: elements.window || (elements.window = element('window')),   // the window: its three buttons and its canvas are its own
               byId: function (id) { return document.getElementById(id); }};
  player.store = {ready: function () { return Promise.resolve(); }, audio: {}};
  player.interrupt = function () {}; player.sprite = function () {}; player.layout = function () {};
  player.stage = {on: false, wake: function () {}};
  player.bind();
  return player;
}
function shown(player) {
  return [player.animLabel, player.soundLabel, player.speedBox].map(function (b) { return [b._classes.join(' '), b.disabled]; });
}
function pressed(button) { button.onclick(); }
"""


# What the player (``web/fx.js``) is handed and what it does with it, over a player without a stage: the view
# model, the prompts and the cues of a snapshot of a replay come from what the server worked out for the replay
# (``ClientUI._replay_step``) and those of a message from the message itself (``ClientUI.add_log``).
_PLAYER_BODY = r"""
PBE.moves = {earthquake: {type: 'Ground', category: 'Physical'}, growl: {type: 'Normal', category: 'Status'}};
PBE.config = {color: {ground: '224,192,104', normal: '168,168,120'}};
var calls = [], player = Object.create(FX.Player.prototype), done = function () {};
player.on = true;
player._take = function (beat, state, then, replay, view, prompts, cues) {
  calls.push(['take', beat, typeof then, replay, view, prompts, cues]);
};
player.stage = {struck: function (power, name, rgb) { calls.push(['struck', power, name, rgb]); }, field: function () {}};
var beat = {parts: []}, state = {round: 1, env: {weather: {name: 'hail'}}};
var shown = {views: [{round: 1, prompt: 'replaying'}], prompts: [{sent: 'a', replay: 'b', replay_done: 'c'}], cues: [[null, {round: 1}]]};
var out = [player.replay({state: state, log: 'x'}, done, shown, 0), calls.length, player.last === state,
           player.replay({state: state, beat: beat}, done, shown, 0), JSON.stringify(calls)];
calls.length = 0;
player.on = false;
out.push(player.replay({state: state, beat: beat}, done, shown, 0), calls.length);
calls.length = 0;
player.on = true;
out.push(player.takes({beat: beat, state: state, view: 'the view', prompts: 'the prompts', cues: ['a cue']}), JSON.stringify(calls));
calls.length = 0;
var cue = function (items) { return {items: items}; }, hp = function (seat, place, by) { return ['hp', seat, place, by]; };
player._struck(cue([hp('my', 2, -37.5), ['log', 'lost']]), {kind: 'move', move: 'earthquake'});
player._struck(cue([hp('foe', 0, -10), hp('foe', 0, -10)]), {kind: 'move', move: 'earthquake'});   // a fifth together: one blow
player._struck(cue([hp('foe', 0, -9.9)]), {kind: 'move', move: 'earthquake'});
player._struck(cue([['log', 'avoid']]), {kind: 'move', move: 'earthquake'});
player._struck(cue([hp('my', 2, -50)]), {kind: 'move', move: 'growl'});
out.push(JSON.stringify(calls));
process.stdout.write(JSON.stringify(out));
"""

# A replay over three snapshots whose first carries a beat, the window's own replay written as the page has it
# (ClientUI._replay_step, ClientUI._replay_after; the pause is shortened), and what cuts a beat short.  The window
# is a record of what it is set to (``apply``); ``shown`` is what the server worked out for the replay: the view
# model and the prompts of each snapshot, and for the one with a step the view model of the point at which the
# window is set (``cues``, an entry a cue of the plan: the first cue is the start of the sendout).
_CUT_BODY = r"""
var player = Object.create(FX.Player.prototype), out = [];
player.on = true; player.token = null; player.playing = null; player.speed = 1; player.calm = true;
player.store = {ready: function () { return Promise.resolve(); }, index: {clips: {}}, prefetch: function () {},
                audio: {play: function () {}}};
player.stage = {stop: function () { out.push('stop'); }, play: function (run) { out.push('play ' + run.own); },
                struck: function () {}, field: function () {}};
var said = [], window = player.ui = {
  apply: function (view, prompts) { out.push('apply ' + view.round + ' ' + view.prompt.kind + ' ' + (prompts ? prompts.replay : '-')); },
  _append_battle_log_line: function (text) { said.push(text); }, log_scroll_end: function () {},
  client: {presented: function () { out.push('presented'); }}};
var sent = {kind: 'sendout', clip: 'fx:sendout', user: ['foe', 1], target: null, start: [['log', 'Foe sent out Garchomp!']],
            hit: [], end: []};
var snaps = [{state: {round: 0}, log: 'Foe sent out Garchomp!', action_required: null,
              beat: {v: 1, kind: 'sendout', parts: [sent]}},
             {state: {round: 0}, log: 'Go! Charizard!', action_required: null,
              beat: {v: 1, kind: 'sendout', parts: [{lines: [['log', 'Go! Charizard!']]}]}},
             {state: {round: 1}, log: '', action_required: 1}];
var atStart = {round: 0, prompt: {kind: 'replay', text: 'the one that came out'}};
var shown = {views: [{round: 0, prompt: {kind: 'replay', text: 'the beat is over'}},
                     {round: 0, prompt: {kind: 'replay', text: 'a line'}},
                     {round: 1, prompt: {kind: 'action', text: 'Choose a move or switch'}}],
             prompts: [{sent: 's0', replay: 'r0', replay_done: 'd'}, {sent: 's1', replay: 'r1', replay_done: 'd'},
                       {sent: 's2', replay: 'r2', replay_done: 'd'}],
             cues: [[atStart, null, null], [null], null]};
var shownCount = 0, at = 0, waiting = null;
function step() {
  shownCount++;
  if (at >= snaps.length) { out.push('finished'); return; }
  var snap = snaps[at], place = at; at++;
  if (player.replay(snap, after, shown, place)) return;
  window.apply(shown.views[place], shown.prompts[place]);
  after();
}
function after() {
  if (at < snaps.length) waiting = setTimeout(function () { waiting = null; step(); }, 60);
  else out.push('finished');
}
function replay(soon, then) {            // from the first snapshot; ``soon`` happens 20 ms into the first beat
  out.length = 0; said.length = 0; shownCount = 0; at = 0; player.on = true;
  step();
  setTimeout(soon, 20);
  setTimeout(function () { clearTimeout(waiting); then(); }, 700);
}
var end = {state: {round: 9, loser: 'BJK'}, log: '', action_required: 3,
           view: {round: 9, prompt: {kind: 'lost', text: 'You lost the battle'}},
           prompts: {sent: 'sent', replay: 'replay', replay_done: 'replay done'}}, got = {};
replay(function () {                     // the battle's End comes while the first beat is on (ClientUI.add_log)
  if (!player.takes(end)) window.apply(end.view, end.prompts);
}, function () {
  got.cut = out.slice(); got.cutSaid = said.slice(); got.cutShown = shownCount;
  replay(function () {                   // the Animation box is switched off (Player.set)
    player.on = false; player.interrupt();
  }, function () {
    got.off = out.slice(); got.offShown = shownCount;
    replay(function () {                 // the replay is stopped (ClientUI._replay_user_stop)
      clearTimeout(waiting); player.interrupt(true);
    }, function () {
      got.stopped = out.slice(); got.stoppedShown = shownCount;
      process.stdout.write(JSON.stringify(got));
    });
  });
});
"""


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class AnimationTests(unittest.TestCase):
    """The battle animated (``web/fx.js``, ``web/gif.js``) next to what it is drawn for: the frames of the
    sprites as the files hold them; a beat timed as ``ui/beats.py`` times it (which is what the battle
    waits); the screen of a clip mapped onto the field as Essentials' player places it."""

    @classmethod
    def setUpClass(cls):
        cls.dir = os.path.join(ROOT, 'resource', 'assets', 'pkm')
        if not os.path.isdir(cls.dir):
            raise unittest.SkipTest('resource/assets is not checked out')

    def _files(self, names):
        out = {}
        for name in names:
            with open(os.path.join(self.dir, name), 'rb') as f:
                out[name] = base64.b64encode(f.read()).decode()
        return out

    def test_the_frames_of_the_sprites_are_what_the_files_hold(self):
        got = _run_fx({'files': self._files(SPRITES)}, _CRC + _DECODED + """
var out = {};
Object.keys(INPUT.files).forEach(function (name) { out[name] = decoded(INPUT.files[name]); });
try { GIF.decode(new Uint8Array([0x47, 0x49, 0x46])); } catch (e) { out.error = String(e.message); }
try { GIF.decode(new Uint8Array([0x47, 0x49, 0x46, 0x38, 0x39, 0x61, 1, 0, 1, 0, 0, 0, 0, 0])); } catch (e) { out.empty = String(e.message); }
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got.pop('error'), 'not a GIF')             # what the assets' bad back sprites are
        self.assertEqual(got.pop('empty'), 'a GIF without a picture')
        for name, (w, h, n, delay, first, middle, last, pixel) in SPRITES.items():
            self.assertEqual(got[name], {'size': [w, h, 0, n, delay], 'crc': [first, middle, last], 'pixel': pixel}, name)

    def test_a_beat_is_timed_as_the_director_times_it(self):
        from ui import beats
        clips = {'clips': {'move:earthquake': {'n': 55, 'hit': 9}, 'move:icebeam': {'n': 28, 'hit': 5}, 'oppmove:icebeam': {'n': 28, 'hit': 5},
                           'common:statup': {'n': 20, 'hit': 4}, 'move:thunderbolt': {'n': 27, 'hit': 2}},
                 'moves': {'earthquake': {'move': 'move:earthquake'}, 'icebeam': {'move': 'move:icebeam', 'opp': 'oppmove:icebeam'},
                           'thunderbolt': {'move': 'move:thunderbolt'}}}
        def item(text):
            return ['log', text]

        def step(kind, clip, user, target=None, move=None, start=(), hit=(), end=()):
            out = {'kind': kind, 'clip': clip, 'user': user, 'target': target, 'start': list(start),
                   'hit': list(hit), 'end': list(end)}
            if move:
                out['move'] = move
            return out
        # (the parts of a beat as a seat is sent it, what opened it)
        cases = [
            ([step('move', 'move:earthquake', ['my', 0], ['foe', 1], 'earthquake', [item('used')],
                   [item('lost'), ['hp', 'foe', 1, -50.0]], [item('flinched')])], 'move'),
            ([step('move', 'oppmove:icebeam', ['foe', 2], ['my', 0], 'icebeam', [item('used')], [item('lost')]),
              step('faint', 'fx:faint', ['my', 0], None, None, [item('fainted')])], 'move'),
            ([step('move', None, ['my', 0], ['foe', 1], 'growl', [item('used')])], 'move'),
            ([step('withdraw', 'fx:withdraw', ['my', 1], None, None, [item('back')]),
              step('sendout', 'fx:sendout', ['my', None], None, None, [item('out')]),
              step('other', 'common:statup', ['my', 1], None, None, end=[item('rose')]),
              step('other', 'common:nonexistent', ['foe', 1], None, None, [item('x')])], 'sendout'),
            ([{'lines': [item('Round 3')]}], 'text'),
            ([{'lines': [item('a'), item('b'), item('c'), item('d'), item('e')]}], 'text'),
            ([], 'text'),
        ]
        director = beats.Director(clips, lambda seat: 0)
        got = _run_fx({'cases': [c[0] for c in cases], 'clips': clips}, """
var out = INPUT.cases.map(function (parts) {
  var p = FX.plan({parts: parts}, INPUT.clips.clips);
  return [p.length, p.cues.map(function (c) { return [c.t, c.phase, c.items.length]; }), FX.lines({parts: parts})];
});
out.push([FX.lands({kind: 'move', clip: 'move:thunderbolt'}, INPUT.clips.clips),
          FX.lands({kind: 'move', clip: null}, INPUT.clips.clips), FX.lands({kind: 'other', clip: null}, INPUT.clips.clips)]);
process.stdout.write(JSON.stringify(out));""")
        for (parts, kind), row in zip(cases, got[:len(cases)]):
            # the director holds a move without its clip (the catalog says which when a seat is sent the beat)
            held = [dict(part, clip=None) if part.get('kind') == 'move' else part for part in parts]
            self.assertAlmostEqual(row[0] / 1000.0, director.seconds({'kind': kind, 'parts': held}), places=6, msg=kind)
            told = [it[1] for part in parts
                    for it in (part.get('lines') or part.get('start', []) + part.get('hit', []) + part.get('end', []))
                    if it[0] == 'log']
            self.assertEqual(row[2], told)
        self.assertEqual(got[0][1], [[0, 'start', 1], [450, 'hit', 2], [3100, 'end', 1]])    # lands on frame 9
        self.assertEqual(got[3][1][:4], [[0, 'start', 1], [200, 'hit', 0], [750, 'end', 0], [750, 'start', 1]])   # back (0.4 s), then out
        self.assertEqual(got[3][1][6], [1700, 'start', 0])                                     # after the 0.6 s and the pause
        self.assertEqual(got[5][1], [[0, 'lines', 1], [200, 'lines', 1], [400, 'lines', 1], [400, 'lines', 1],
                                     [400, 'lines', 1]])                                          # three at the most, one a latency
        self.assertEqual(got[6][0], 200)                                                        # nothing told: a latency
        self.assertEqual(got[len(cases)], [100, 200, 125])     # frame 2; a move with no clip lands at 0.2 s; the middle

    def test_a_beat_is_played_faster_by_the_speed(self):
        """The "Speed" menu (1, 2, 4): every time of the plan comes sooner by it -- the lines, the landing, the end
        of a step and of the beat alike; at 1 it is the director's."""
        parts = [{'lines': [['log', 'Round 3'], ['log', 'a'], ['log', 'b']]},
                 {'kind': 'move', 'clip': 'move:earthquake', 'user': ['foe', 1], 'target': ['my', 0], 'move': 'earthquake',
                  'start': [['log', 'used']], 'hit': [['hp', 'my', 0, -30.0]], 'end': []},
                 {'kind': 'other', 'clip': None, 'user': ['my', 0], 'target': None, 'start': [], 'hit': [], 'end': [['log', 'x']]}]
        clips = {'move:earthquake': {'n': 55, 'hit': 9}}
        got = _run_fx({'parts': parts, 'clips': clips}, """
var out = [1, 2, 4].map(function (speed) {
  var p = FX.plan({parts: INPUT.parts}, INPUT.clips, speed);
  return [p.length, p.cues.map(function (c) { return [c.t, c.phase]; }), p.steps.map(function (s) { return [s.t0, s.t1, s.hit]; })];
});
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got[0], [600 + 55 * 50 + 350 + 250 + 350,
                                  [[0, 'lines'], [200, 'lines'], [400, 'lines'], [600, 'start'], [600 + 450, 'hit'],
                                   [600 + 2750 + 350, 'end'], [3700, 'start'], [3700 + 125, 'hit'], [4300, 'end']],
                                  [[600, 3350, 1050], [3700, 3950, 3825]]])
        for speed, row in zip((1, 2, 4), got):
            self.assertAlmostEqual(row[0], got[0][0] / speed, msg=speed)
            self.assertEqual(row[1], [[t / speed, phase] for t, phase in got[0][1]])
            self.assertEqual(row[2], [[a / speed, b / speed, c / speed] for a, b, c in got[0][2]])

    def test_what_a_blow_does_to_the_camera(self):
        """A move that takes a fifth of the Pokémon's HP shakes the field; half of it or more has the camera go in
        toward it and come back; under that, or with less motion asked for, nothing moves.  The shake dies out."""
        got = _run_fx({}, """
function out(p, calm) {
  return [0, 0.05, 0.1, 0.2, 0.3, FX.BLOW_SECONDS, FX.BLOW_SECONDS / 2].map(function (age) {
    var b = FX.blow(age, p, calm);
    return [b.x, b.y, Math.round(b.z * 1e6) / 1e6];
  });
}
process.stdout.write(JSON.stringify({none: out(0, false), light: out(0.4, false), heavy: out(1, false),
                                     calm: out(1, true), before: FX.blow(-1, 1, false), after: FX.blow(FX.BLOW_SECONDS + 1, 1, false),
                                     powers: [0, 19.9, 20, 30, 50, 80].map(FX.powerOf)}));""")
        self.assertEqual(got['powers'], [0, 0, 0.4, 0.6, 1, 1])
        self.assertEqual(got['none'], [[0, 0, 1]] * 7)                        # under a fifth: nothing
        self.assertEqual(got['calm'], [[0, 0, 1]] * 7)                        # less motion asked for: nothing
        self.assertEqual((got['before'], got['after']), ({'x': 0, 'y': 0, 'z': 1}, {'x': 0, 'y': 0, 'z': 1}))
        ages = [0, 0.05, 0.1, 0.2, 0.3, 0.35, 0.175]
        for name, power in (('light', 0.4), ('heavy', 1)):
            rows = got[name]
            reach = 2 + 5 * power
            self.assertEqual(rows[0], [0, reach, 1], name)                    # at the very moment: as far as it goes
            for age, (x, y, _) in zip(ages, rows):                            # and no further than the shake has died out
                self.assertLessEqual(abs(x) + abs(y), reach * (1 - age / 0.35) * 2 + 0.5 + 1e-9, (name, age))
            self.assertGreaterEqual(max(abs(x) + abs(y) for x, y, _ in rows[:3]), reach - 0.5, name)
        self.assertEqual([row[2] for row in got['light']], [1] * 7)           # a light blow: the field shakes only

        def push(age):                                                         # how far in: in, held, back
            if age < 1 / 12:
                return 1 - (1 - age * 12) ** 2
            if age < 0.2:
                return 1.0
            u = (age - 0.2) / (0.35 - 0.2)
            return 1 - (2 * u * u if u < 0.5 else 1 - 2 * (1 - u) ** 2)
        self.assertEqual([row[2] for row in got['heavy']], [round(1 + 0.06 * push(age), 6) for age in ages])

    def test_how_a_pokemon_is_shown_while_the_page_draws_a_step(self):
        """What the page draws itself (no clip of the assets): the user of a move lunges at the other one, the
        one struck flashes twice and shakes, in the move's colour; a Pokémon coming out grows from small, one
        going back shrinks, one fainting sinks.  With less motion asked for (the system's setting) nothing moves:
        they fade, and the one struck flashes where it stands."""
        got = _run_fx({}, """
var mine = {name: 'my', sprite: {height: 90}, scale: 1.8}, foe = {name: 'foe', sprite: {height: 90}, scale: 1.8};
var from = [210, 265], to = [420, 140];
function round(p) { return [p.dx, p.dy, p.scale, p.alpha, p.flash, p.solid].map(function (v) { return typeof v === 'number' ? Math.round(v * 1e6) / 1e6 : v; }); }
function hit(t, calm, name) {          // how the Pokémon on side ``name`` is shown while my move lands on foe
  return round(FX.pose({own: 'fx:hit', user: 'my', target: 'foe', color: [200, 100, 50], length: 500},
                       name === 'my' ? mine : foe, t, calm, name === 'my' ? from : to, name === 'my' ? to : from));
}
var out = {lunge: [hit(0.05, false, 'my'), hit(0.2, false, 'my'), hit(0.5, false, 'my'), hit(0.2, true, 'my')],
           struck: [hit(0.1, false, 'foe'), hit(0.22, false, 'foe'), hit(0.31, false, 'foe'), hit(0.36, false, 'foe'), hit(0.22, true, 'foe')]};
var send = {own: 'fx:sendout', user: 'my', target: null, length: 600};
out.sendout = [round(FX.pose(send, mine, 0.3, false, from, to)), round(FX.pose(send, mine, 0.3, true, from, to)),
               round(FX.pose(send, foe, 0.3, false, to, from))];
out.back = [round(FX.pose({own: 'fx:withdraw', user: 'my', target: null}, mine, 0.2, false, from, to)),
            round(FX.pose({own: 'fx:withdraw', user: 'my', target: null}, mine, 0.2, true, from, to))];
out.faint = [round(FX.pose({own: 'fx:faint', user: 'my', target: null}, mine, 0.35, false, from, to)),
             round(FX.pose({own: 'fx:faint', user: 'my', target: null}, mine, 0.35, true, from, to))];
out.glow = round(FX.pose({own: 'glow', user: 'foe', target: null, color: [1, 2, 3], length: 250}, foe, 0.125, false, to, from));
out.rest = round(FX.pose({}, mine, 0, false, from, to));
process.stdout.write(JSON.stringify(out));""")
        rest = [0, 0, 1, 1, 0, [255, 255, 255]]
        colour = [200, 100, 50]
        ease = 2 * (0.05 / 0.15) ** 2
        self.assertEqual(got['lunge'][0], [round(210 * 0.22 * ease, 6), round(-125 * 0.22 * ease, 6), 1, 1, 0, colour])
        self.assertEqual(got['lunge'][1], [round(210 * 0.22, 6), round(-125 * 0.22, 6), 1, 1, 0, colour])   # as far as it goes
        self.assertEqual(got['lunge'][2], rest[:4] + [0, colour])                                          # and back
        self.assertEqual(got['lunge'][3], rest[:4] + [0, colour])                                          # less motion: no lunge
        self.assertEqual([row[4] for row in got['struck'][:4]], [0, 1, 1, 0])            # not yet, twice, then still
        self.assertGreater(got['struck'][1][0], 5)                                       # shaken, less and less
        self.assertGreater(got['struck'][1][0], abs(got['struck'][2][0]))
        self.assertEqual(got['struck'][4][:2] + [got['struck'][4][4]], [0, 0, 1])        # less motion: the flash without the shake
        c = 1.70158
        over = 1 + (c + 1) * (0.5 - 1) ** 3 + c * (0.5 - 1) ** 2
        self.assertEqual(got['sendout'], [[0, 0, round(0.1 + 0.9 * over, 6), 1, 0, [255, 255, 255]],    # grown past its size
                                         [0, 0, 1, 0.5, 0, [255, 255, 255]],                              # less motion: a fade
                                         rest])                                                           # the other one: as it rests
        self.assertEqual(got['back'], [[0, 0, round(1 - 0.92 * 0.25, 6), round(1 - 0.7 * 0.25, 6), 0, [255, 255, 255]],
                                      [0, 0, 1, 0.5, 0, [255, 255, 255]]])
        self.assertEqual(got['faint'], [[0, round(0.25 * 90 * 1.8 * 0.3, 6), 1, 0.75, 0, [255, 255, 255]],
                                       [0, 0, 1, 0.75, 0, [255, 255, 255]]])
        self.assertEqual(got['glow'], [0, 0, 1, 1, 0.5, [1, 2, 3]])
        self.assertEqual(got['rest'], rest)

    def test_the_weather_and_the_terrain_as_the_director_names_them(self):
        """What stays on the field is taken from the clip the weather or the terrain opens with: the page and the
        director (ui/beats.py) name the same ones, and the catalog says of each how it stays."""
        import os
        from ui import beats
        got = _run_fx({}, "process.stdout.write(JSON.stringify(FX.FIELD));")
        self.assertEqual(got, beats.FIELD)
        path = os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')
        if not os.path.isfile(path):
            raise unittest.SkipTest('the assets carry no animations (resource/assets/fx)')
        with open(path) as f:
            clips = json.load(f)['clips']
        for clip in got.values():
            self.assertIn('keep', clips[clip], clip)

    def test_what_the_player_does_with_a_replay_and_with_a_move_that_lands(self):
        """A snapshot of a replay that carries a beat is handed to the player with what the server worked out for
        it (it is played again, and its window set from that); one without is not, with the animations on or off,
        and only sets the field.  A message of the battle that is a beat is handed with the same three things of its
        message.  A move that lands shakes by the HP it took (nothing under a fifth), and the Pokémon struck takes
        the move's colour."""
        got = _run_fx({}, _PLAYER_BODY)
        self.assertEqual(got[:4], [False, 0, True, True])
        shown = {'views': [{'round': 1, 'prompt': 'replaying'}],
                 'prompts': [{'sent': 'a', 'replay': 'b', 'replay_done': 'c'}], 'cues': [[None, {'round': 1}]]}
        self.assertEqual(json.loads(got[4]), [['take', {'parts': []}, 'function', True, shown['views'][0],
                                                shown['prompts'][0], shown['cues'][0]]])
        self.assertEqual(got[5:7], [False, 0])                                    # animations off: never
        self.assertEqual(len(got), 10)
        self.assertTrue(got[7])                                                   # a message of the battle: handed on
        self.assertEqual(json.loads(got[8]), [['take', {'parts': []}, 'function', False, 'the view', 'the prompts', ['a cue']]])
        self.assertEqual(json.loads(got[9]), [['struck', 0.75, 'my', [224, 192, 104]], ['struck', 0.4, 'foe', [224, 192, 104]],
                                              ['struck', 1, 'my', [168, 168, 120]]])

    def test_the_page_reads_the_sprites_a_beat_will_show_before_it_shows_them(self):
        """The sprites a beat sets its Pokémon to are read as the beat is taken, not as a cue shows them: a Mega
        Evolution's Pokémon is set to its other form as the clip of the evolution is over (``ui/beats.py``; until
        2026-12-23 it was set as the clip began), and read then the sprite came a few frames late -- the Pokémon was
        gone for them.  The file asked for is the window's own name of a sprite (``_sprite_file``, which
        ``change_movie`` asks too).  Without cue views nothing is read; a store that cannot read sprites is not
        asked."""
        got = _run_fx({}, r"""
var player = Object.create(FX.Player.prototype), asked = [], files = [];
player.store = {sprite: function (file) { asked.push(file); return 'kept'; }};
player.ui = {_sprite_file: function (name) { files.push(name); return name.toLowerCase() + '.gif'; }};
var cues = [null, {my: {sprite: 'Mawile'}, foe: {sprite: 'Landorus-Therian'}}, {my: {sprite: 'Mawile-Mega'}, foe: {sprite: 'Landorus-Therian'}}];
player._warm(cues);
var out = [asked.slice(), files.slice()];
player._warm(cues);                                   // another beat with the same views: the store answers what it kept
out.push(asked.slice(4));
player._warm(null); player._warm(undefined);
out.push(asked.length === 8);
player.store = {};                                    // a store that cannot read sprites
player._warm(cues);
out.push(asked.length === 8);
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, [
            ['mawile.gif', 'landorus-therian.gif', 'mawile-mega.gif', 'landorus-therian.gif'],
            ['Mawile', 'Landorus-Therian', 'Mawile-Mega', 'Landorus-Therian'],
            ['mawile.gif', 'landorus-therian.gif', 'mawile-mega.gif', 'landorus-therian.gif'],
            True, True])
        take = re.search(r'Player\.prototype\._take = function \(.*?\n  \};', _read('fx.js'), re.S).group(0)
        self.assertRegex(take, r"self\.store\.prefetch\(state\);\n      self\._warm\(cues\);\n      self\._plan\(playing, beat, state, done\);")
        # the window names a sprite's file once
        named = _run({}, r"""
var UI = PBE.ClientUI.prototype, out = [], set = [], ui = Object.create(UI);
ui._set_movie = function (label, img, file) { set.push(file); };
ui.change_movie(true, 'Mawile Mega X'); ui.change_movie(false, 'Landorus-Therian'); ui.change_movie(false, 'none');
out.push([UI._sprite_file.call(ui, 'Tapu Lele'), set.slice()]);
process.stdout.write(JSON.stringify(out));
""", _read('battle.js'))
        self.assertEqual(named, [['tapu-lele.gif', ['mawile-mega-x.gif', 'landorus-therian.gif', 'none.gif']]])

    def test_a_mega_evolution_s_form_is_set_as_its_clip_is_over_on_the_stage(self):
        """The end cue of a Mega Evolution's step sets the window to the other form as the stage has the clip of
        the step over, not as the cue comes on the plan's clock: on the page a clip begins after its own cue (the
        lines and the state before it are set first, and its frames may be read first), so the clip ends after its
        cue -- on 2026-12-23 the form was set 46 to 240 ms before the clip's last frames.  The stage asks what
        waits as the clip is over (``run.then``); a step that takes the clip's place, or the end of the beat,
        does not keep it waiting.  With no animations the window is set as the cue comes, as for any other step;
        so it is where the step is on nobody's stage and nothing of it is being read."""
        got = _run_fx({}, r"""
(async function () {
  var player = Object.create(FX.Player.prototype), out = [], set = [];
  var part = {kind: 'transform', clip: FX.MEGA_CLIP, user: [0, 1], target: [0, 1]};
  var other = {kind: 'sendout', clip: 'common:sendout', user: [0, 2], target: [0, 2]};
  var beat = {kind: 'move', parts: [part], cues: []};
  var playing = {cues: [{sprite: 'before'}, {sprite: 'before'}, {sprite: 'after'}], fields: [], rest: [], timers: []};
  var end = {phase: 'end', part: 0, items: []}, start = {phase: 'start', part: 0, items: []};
  player._say = function () {};
  player._field = function () {};
  player._step = function () {};                               // the cues alone here: the steps are played further down
  player.ui = {apply: function (view) { set.push(view && view.sprite); }};
  player.playing = playing;
  // no animations: as the cue comes
  player.stage = null;
  player._cue(playing, beat, end, 2, null, false);
  out.push(set.slice());
  // the clip of the step is on the stage: the window waits for it, and is set as the stage says the clip is over
  set = [];
  player.stage = {run: {step: part}};
  player._cue(playing, beat, end, 2, null, false);
  out.push([set.slice(), typeof player.stage.run.then]);
  player.stage.run.then();
  out.push(set.slice());
  // the beat was ended from outside before the clip was over: what waited sets nothing
  set = [];
  player._cue(playing, beat, end, 2, null, false);
  var waiting = player.stage.run.then;
  player.playing = {};
  waiting();
  out.push(set.slice());
  player.playing = playing;
  // another step's clip on the stage, and nothing of this step being read: as the cue comes
  set = [];
  player.stage = {run: {step: other}};
  player._cue(playing, beat, end, 2, null, false);
  player.stage = {run: null};
  player._cue(playing, beat, end, 2, null, false);
  out.push([set.slice(), player.stage.run === null]);
  // the start cue and the hit cue of the step are not held
  set = [];
  player.stage = {run: {step: part}};
  player._cue(playing, beat, start, 0, null, false);
  player._cue(playing, beat, {phase: 'hit', part: 0, items: []}, 1, null, false);
  out.push(set.slice());
  // a step's run says which step it is; the end cue that came while the clip was read waits on it once it is on the stage
  set = [];
  delete player._step;
  player.stage = {run: null, play: function (run) { this.run = run; }};
  var reads = 0;
  player.store = {index: {clips: {'common:megaevolution': {}, 'common:sendout': {}}},
                  clip: function (id) { reads++; return new Promise(function (done) { setTimeout(function () { done({id: id, n: 43}); }, 5); }); }};
  player._step(playing, part);
  player._cue(playing, beat, end, 2, null, false);
  out.push([set.slice(), playing.loading === part, player.stage.run === null]);
  await new Promise(function (done) { setTimeout(done, 20); });
  out.push([player.stage.run.step === part, playing.loading === null, playing.held === null, typeof player.stage.run.then]);
  player.stage.run.then();
  out.push(set.slice());
  set = [];
  player._step(playing, other);                                 // another step: no end cue waits for it
  await new Promise(function (done) { setTimeout(done, 20); });
  out.push([player.stage.run.step === other, player.stage.run.then === undefined, reads]);
  process.stdout.write(JSON.stringify(out));
})();
""")
        self.assertEqual(got, [
            ['after'],
            [[], 'function'],
            ['after'],
            [],
            [['after', 'after'], True],
            ['before', 'before'],
            [[], True, True],
            [True, True, True, 'function'],
            ['after'],
            [True, True, 2]])
        # the stage asks what waits as the clip is over, before it draws the field as it rests; a step played over
        # one that is not over does not keep it waiting; the end of the beat does not ask
        source = _read('fx.js')
        frame = re.search(r'Stage\.prototype\.frame = function \(now\) \{.*?\n  \};', source, re.S).group(0)
        self.assertRegex(frame, r"this\.over\(run\);.*?\n\s+if \(run\.then\) run\.then\(\);.*?\n\s+run = this\.run = null;")
        play = re.search(r'Stage\.prototype\.play = function \(run\) \{.*?\n  \};', source, re.S).group(0)
        self.assertRegex(play, r"if \(this\.run && this\.run\.then\) this\.run\.then\(\);")
        stop = re.search(r'Stage\.prototype\.stop = function \(\) \{.*?\n  \};', source, re.S).group(0)
        self.assertNotRegex(stop, r'then')
        stage = _run_fx({}, r"""
var stage = Object.create(FX.Stage.prototype), asked = [];
stage.run = {then: function () { asked.push('asked'); }};
stage.wake = function () {};
stage.play({});
process.stdout.write(JSON.stringify([asked, stage.run.then === undefined]));
""")
        self.assertEqual(stage, [['asked'], True])

    def test_a_pokemon_that_went_back_or_fainted_is_not_drawn_again_until_another_is_set(self):
        """The step of a Pokémon going back or of one fainting, played to its end: the Pokémon is not drawn as it
        rests again in the pause that follows, nor until the window sets another sprite on its side.  (It was
        drawn again: for the 0.35 s after a step, and until a state said otherwise.)  A step of any other kind
        leaves the Pokémon where it is."""
        got = _run_fx({}, """
globalThis.document = {createElement: function () {
  return {width: 0, height: 0, getContext: function () { return {putImageData: function () {}}; }};
}};
globalThis.ImageData = function (data) { this.data = data; };
globalThis.performance = {now: function () { return 1000; }};
var frames = {width: 96, height: 96, ends: [100], frames: [new Uint8ClampedArray(96 * 96 * 4)], pictures: [], shades: {}};
var stage = Object.create(FX.Stage.prototype);
stage.tints = {}; stage.calm = false; stage.speed = 1;
stage.sides = {my: {name: 'my', z: 50, sprite: frames, place: [210, 265], scale: 1.8, started: 0, file: 'a.gif', gone: false,
                    zone: [62, 148, 296, 234], label: {classList: {remove: function () {}, add: function () {}}}},
            foe: {name: 'foe', z: 45, sprite: null, place: [421, 144], scale: 1, started: 0, file: '', gone: false,
                  zone: [318, 0, 206, 288], label: {classList: {remove: function () {}, add: function () {}}}}};
stage.store = {sprite: function () { return Promise.resolve(frames); }};
function drawn() { var items = []; stage.resting(items, stage.sides.my, null, 1000); return items.length; }
function step() { out.push(drawn()); return Promise.resolve(); }
var out = [];
step()                                             // 1: as it rests
  .then(function () {                              // the Pokémon went back, and the step is over
    stage.over({own: 'fx:withdraw', user: 'my'});
    out.push(drawn());                             // 0: not there any more
    stage.sprite('my', 'b.gif');
    out.push(drawn());                             // 0: another is set, not read yet
  })
  .then(function () {
    out.push(drawn());                             // 1: another Pokémon
    stage.over({own: 'fx:faint', user: 'my'});
    out.push(drawn());                             // 0
    stage.sprite('my', 'b.gif');                   // the same file as the window shows: still gone
    out.push(drawn());                             // 0
    stage.sprite('my', 'c.gif');
  })
  .then(function () {
    out.push(drawn());                             // 1
    stage.over({own: 'fx:hit', user: 'my'});
    out.push(drawn());                             // 1: a step of another kind leaves it
    out.push(['fx:withdraw', 'fx:faint', 'fx:sendout', 'fx:hit', 'glow', undefined].map(function (own) { return FX.goesAway(own); }));
    process.stdout.write(JSON.stringify(out));
  });""")
        self.assertEqual(got, [1, 0, 0, 1, 0, 0, 1, 1, [True, True, False, False, False, False]])


    def test_a_pokemon_a_clip_poses_is_drawn_as_the_clip_poses_it_and_not_as_it_rests(self):
        """A clip that draws a Pokémon (its cels of a battler) has that Pokémon to draw for the whole step: as the
        frame poses it -- moved, turned, faded -- and in a frame that does not show it, not at all.  The other
        Pokémon, which the clip does not draw, is shown as it rests.  (The Pokémon was drawn twice in every frame
        that had its cel: as the clip posed it, and as it rests over it -- so a jump, a dash, a Pokémon the clip
        hides or fades, was hidden by its own resting picture.)"""
        got = _run_fx({}, """
globalThis.document = {createElement: function () {
  return {width: 0, height: 0, getContext: function () { return {putImageData: function () {}}; }};
}};
var drawn = [], ctx = {save: function () {}, restore: function () {}, translate: function () {}, scale: function () {}, rotate: function () {},
  setTransform: function () {}, clearRect: function () {}, drawImage: function (picture) { drawn.push(picture.kind); }};
var picture = function (kind) { return {kind: kind, width: 96, height: 96}; };
var sprite = function (kind) { return {width: 96, height: 96, ends: [100], pictures: [picture(kind)], shades: {}}; };
var stage = Object.create(FX.Stage.prototype);
stage.ctx = ctx; stage.holder = {width: 600, height: 370}; stage.dpr = 1; stage.origin = [0, 0]; stage.backdrop = null;
stage.layers = []; stage.blows = []; stage.tints = {}; stage.w = 600; stage.h = 370;
stage.sides = {my: {name: 'my', z: 50, sprite: sprite('my'), place: [210, 265], scale: 1, started: 0, gone: false},
               foe: {name: 'foe', z: 45, sprite: sprite('foe'), place: [421, 144], scale: 1, started: 0, gone: false}};
var cel = function (pattern, y, visible, opacity) {
  var c = [], i;
  for (i = 0; i < 27; i++) c.push(0);
  c[0] = 128; c[1] = y; c[2] = c[11] = 100; c[6] = visible; c[7] = pattern; c[8] = opacity === undefined ? 255 : opacity;
  c[25] = 1; c[26] = 2;
  return c;
};
var out = [];
function play(clip, user, target) {          // a step from ``user`` on ``target``, a frame at a time: what is drawn
  for (var f = 0; f < clip.n; f++) clip.planes.push({bg: {picture: null}, fg: {picture: null}});
  stage.run = {clip: clip, user: user, target: target, t0: 0, speed: 1, shown: -1, length: clip.n * 50,
               map: stage.mapping(user, target, false)};
  for (f = 0; f < clip.n; f++) { drawn.length = 0; stage.frame(f * 50 + 10); out.push(drawn.slice().sort()); }
  stage.run = null;
}
var lunge = {n: 5, actors: {'-1': true, '-2': false}, planes: [], cues: [],
             cells: {0: {picture: picture('spark'), left: 96, top: 96, shades: {}}},
             frames: [[cel(-1, 224, 1), cel(0, 96, 1)],     // theirs as it stands, and a spark on mine
                      [cel(-1, 200, 1)],                    // theirs, jumped
                      [cel(-1, 224, 1, 128)],               // theirs, half faded
                      [cel(-1, 224, 0)],                    // theirs, hidden by the clip
                      []]};                                // no cel of theirs in this frame
play(lunge, 'foe', 'my');                    // theirs moves; mine is not in the clip
var struck = {n: 1, actors: {'-1': false, '-2': true}, planes: [], cues: [], cells: {},
              frames: [[cel(-2, 96, 1, 128)]]};            // mine, half faded
play(struck, 'foe', 'my');                   // theirs is not in the clip
drawn.length = 0; stage.frame(1000); out.push(drawn.slice().sort());     // no step: both as they rest
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got, [['foe', 'my', 'spark'], ['foe', 'my'], ['foe', 'my'], ['my'], ['my'], ['foe', 'my'], ['foe', 'my']])

    def test_the_choice_is_kept_where_the_animations_cannot_run(self):
        """What the user chose is what the settings keep.  A page where the animations cannot run (online) has them
        off and the button greyed, and leaves the choice alone: it does not store "off" because it cannot play them.
        Nothing is stored until the user changes something.  (An online page stored off, and the battles against
        the computer began without animations.)  The buttons are elements with a memory here (``_BUTTON_PAGE``):
        Animation, Sound and Speed, shown by their classes and whether they can be pressed."""
        got = _run_fx({}, _BUTTON_PAGE + """
var out = [], page;
page = opened(true);                        // online: nothing can be played, the buttons are greyed
out.push([page.on, page.wanted, shown(page), writes.slice()]);
pressed(page.animLabel);                    // pressed all the same (it is greyed: not the user's doing)
out.push([page.on, page.wanted, writes.slice()]);
page = opened(false);                       // a battle against the computer: on, as nothing was switched off
out.push([page.on, shown(page)]);
pressed(page.animLabel);                    // the user switches them off
out.push([page.on, shown(page), JSON.parse(stored).on, writes.length]);
out.push([opened(false).on, opened(true).on, writes.length]);   // they stay off where they could run; the
page = opened(false);                                                 // online page in between stored nothing
pressed(page.animLabel);                    // and on again
out.push([page.on, JSON.parse(stored).on]);
out.push([opened(true).wanted, opened(false).on, writes.length]);
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got, [
            [False, True, [['off', True], ['off', True], ['off', True]], []],    # online: off, greyed, nothing stored
            [False, True, []],                                                # pressed there: nothing changes, nothing is stored
            [True, [['on', False], ['on', False], ['', False]]],
            [False, [['', False], ['off', True], ['off', True]], False, 1],     # off: Sound and Speed greyed with it
            [False, False, 1],
            [True, True],
            [True, True, 2]])

    def test_the_three_icon_buttons_and_the_speed(self):
        """Animation, Sound and Speed are three icon buttons (``sparkle``, ``sound``, and a filled triangle, two,
        three for 1×, 2× and 4×): a click switches the two, and takes the speed to the next of them and back.
        They are where two ticked boxes and a drop-down list were."""
        got = _run_fx({}, _BUTTON_PAGE + """
var out = [], page = opened(false), tip = 'Speed %d×. Click for %d×. How fast the battle is played with its animations.';
out.push([[page.animLabel.id, page.soundLabel.id, page.speedBox.id], shown(page), page.ui.root._fx,
          [page.animLabel._kind, page.soundLabel._kind, page.speedBox._kind],
          [page.animLabel._tip, page.soundLabel._tip, page.speedBox._tip], elements.fx_toggles._classes.join(' ')]);
[[2, 4], [4, 1], [1, 2]].forEach(function (pair) {     // a click: the next of the speeds, and back at the first
  pressed(page.speedBox);
  out.push([page.speed, page.speedBox._kind, page.speedBox._tip, JSON.parse(stored).speed]);
});
pressed(page.soundLabel); out.push([page.sound, shown(page)[1]]);
pressed(page.soundLabel); out.push([page.sound, shown(page)[1]]);
pressed(page.animLabel); out.push([page.on, shown(page)]);          // off: nothing Speed could hasten
pressed(page.animLabel); out.push([page.on, shown(page)]);
page = opened(false, {on: false, sound: false, speed: 2});          // as the settings left them
out.push([page.on, page.sound, page.speed, shown(page), page.speedBox._kind, page.speedBox._tip]);
out.push(opened(false, {speed: 3}).speed);                          // not one of the speeds: the first
page = opened(true, {on: false});                                   // online, switched off before
out.push([page.on, page.wanted, shown(page), page.animLabel._tip]);
PBE.config = {fx: false};                                           // the assets carry no animations
page = opened(false);
out.push([page.usable, page.on, shown(page), page.animLabel._tip, elements.fx_toggles._classes.join(' ')]);
process.stdout.write(JSON.stringify(out));""")
        greyed, play = [['off', True]] * 3, 'How fast the battle is played with its animations.'
        tip = lambda speed, nxt: 'Speed %d×. Click for %d×. %s' % (speed, nxt, play)
        self.assertEqual(got, [
            [['fx_anim', 'fx_sound', 'fx_speed'], [['on', False], ['on', False], ['', False]], 'on', ['sparkle', 'sound', 'speed1'],
             ['Play the battle as it happens: every move, a Pokémon coming out or fainting.', 'The sounds that go with the animations.',
              tip(1, 2)], ''],
            [2, 'speed2', tip(2, 4), 2],
            [4, 'speed4', tip(4, 1), 4],
            [1, 'speed1', tip(1, 2), 1],
            [False, ['', False]],
            [True, ['on', False]],
            [False, [['', False], ['off', True], ['off', True]]],
            [True, [['on', False], ['on', False], ['', False]]],
            [False, False, 2, [['', False], ['off', True], ['off', True]], 'speed2', tip(2, 4)],
            1,
            [False, False, greyed, 'The animations are not played online: the game server sends the battle event by event.'],
            [False, False, greyed, 'The assets carry no animations (resource/assets/fx).', 'hidden']])

    def test_a_closed_window_s_animations_stop_and_what_it_had_on_the_page_goes_with_it(self):
        """A window closed (``ClientUI.close``): its canvas draws no more -- the stage is off -- and the two
        listeners its player put on the page, which unlock the sound, are taken off it: a page may open window
        after window (the tabs of the page of the battle), and what a closed one left would stay for good.
        Which flag says the animations are on: on the window's own element (``data-fx``), not on the page, so
        that each window is as it plays (``test_the_three_icon_buttons_and_the_speed`` reads it)."""
        got = _run_fx({}, _BUTTON_PAGE + """
var out = [], page = opened(false), stage = page.stage;
out.push([listeners.length, stage.on]);
page.unbind();
out.push([listeners.length, stage.on, page._listen, page._calm]);
page.unbind();                                   // again: nothing is left to do, and nothing breaks
out.push([listeners.length]);
page = opened(false);                            // a window after it: its own two, and its animations on
out.push([listeners.length, page.on, page.stage === stage]);
process.stdout.write(JSON.stringify(out));""")
        self.assertEqual(got, [[2, True], [0, False, None, None], [0], [2, True, False]])

    def test_a_replay_goes_on_though_its_beat_is_cut_short_unless_it_is_stopped(self):
        """The beat of a replay that is cut short is gone on with, so that a replay never stands still: the
        battle's End, which the server sends after the last beat, may come while the page already shows the
        replay (the window offers Replay as soon as a side has lost); so may the Animation box being switched
        off.  The beat ends at once -- the window is set to the view model of the state at its end -- and the
        next snapshot is shown.  A replay that is stopped (or begun again) is not gone on with."""
        got = _run_fx({}, _CUT_BODY)
        opened = ['apply 0 replay r0', 'play fx:sendout', 'stop', 'apply 0 replay r0']     # the first beat, cut short
        self.assertEqual(got['cut'], opened + ['apply 9 lost replay', 'stop', 'apply 1 action r2', 'finished'])
        self.assertEqual((got['cutSaid'], got['cutShown']), (['Foe sent out Garchomp!', 'Go! Charizard!'], 3))
        self.assertEqual(got['off'], opened + ['apply 0 replay r1', 'apply 1 action r2', 'finished'])   # the rest without animations
        self.assertEqual(got['offShown'], 3)
        self.assertEqual((got['stopped'], got['stoppedShown']), (opened, 1))

    def test_the_frames_of_what_stays_on_the_field(self):
        """A weather or a terrain that stays on the field (Stage.field) shows the frames the catalog says to go
        over and over, from the first of them, as time goes by; asked for less motion it stands on that first
        frame.  The time the browser gives a frame may be before the moment the layer was made: the rain's
        loop starts at its first frame, and there is no frame before it (the page used to throw).  The planes
        it keeps are drawn weaker, and blown sideways, as the catalog says; the rain tints the field."""
        got = _run_fx({}, r"""
var stage = Object.create(FX.Stage.prototype), out = [], drawn = [];
stage.calm = false; stage.w = 600; stage.h = 370;
stage.sides = {my: {place: [128, 224]}, foe: {place: [384, 96]}};
stage.plane = function (ctx, one, factor) { out.push(['plane', one.picture, one.x, one.y, one.opacity, factor]); };
stage.cel = function (items, cel, run, now, seen) { drawn.push(cel[0]); };
var frames = [], i;
for (i = 0; i < 40; i++) frames.push([[i]]);                    // one cel a frame, telling its frame
var layer = function (keep, t0) { return {clip: {n: 40, frames: frames, keep: keep}, t0: t0, frame: 0, age: 0}; };
var rain = layer({loop: [0, 30], tint: [24, 48, 128, 0.14]}, 5000), hail = layer({loop: [4, 27], hold: 10, planes: 0.35}, 5000);
var sun = layer({hold: 8, planes: 0.35}, 5000), sand = layer({hold: 10, scroll: 25}, 5000), got = [];
stage._tick(rain, 4993);                                   // the frame's time is 7 ms before the layer's own
got.push([rain.age, rain.frame]);
drawn.length = 0; stage._layerCels([], rain, 4993); got.push(drawn.slice());
stage._tick(rain, 5000 + 7 * 50); got.push([rain.age, rain.frame]);
stage._tick(rain, 5000 + 3000); got.push(rain.frame);              // 60 frames gone by
stage._tick(hail, 5000 + 7 * 50); got.push(hail.frame);
stage._tick(sun, 5000 + 7 * 50); got.push([sun.age, sun.frame]);
stage.calm = true; stage._tick(rain, 9000); got.push([rain.age, rain.frame]);
stage.calm = false;
var ctx = {fillStyle: '', fillRect: function (x, y, w, h) { out.push(['tint', this.fillStyle, x, y, w, h]); }};
sand.clip.planes = []; sand.clip.planes[10] = {
  bg: {picture: 'sand', x: 3, y: 0, opacity: 200, colour: [0, 0, 0, 0], colourOpacity: 0},
  fg: {picture: 'sand-front', x: 0, y: 0, opacity: 255, colour: [0, 0, 0, 0], colourOpacity: 0}};
sun.clip.planes = []; sun.clip.planes[8] = {
  bg: {picture: 'sun', x: 0, y: 0, opacity: 255, colour: [0, 0, 0, 0], colourOpacity: 0},
  fg: {picture: null, x: 0, y: 0, opacity: 0, colour: [0, 0, 0, 0], colourOpacity: 0}};
sand.age = 7;
stage._layerPlane(ctx, sand, 'bg'); stage._layerPlane(ctx, sand, 'fg');
stage._layerPlane(ctx, rain, 'bg'); stage._layerPlane(ctx, sun, 'bg'); stage._layerPlane(ctx, sun, 'fg');
process.stdout.write(JSON.stringify(got.concat(out)));""")
        self.assertEqual(got[:7], [[0, 0], [0], [7, 7], 0, 11, [7, 0], [0, 0]])
        self.assertEqual(got[7:], [
            ['plane', 'sand', 178, 0, 200, 1],                     # blown 25 units a frame, as strong as it is kept
            ['plane', 'sand-front', 175, 0, 255, 1],
            ['tint', 'rgba(24,48,128,0.14)', 0, 0, 600, 370],
            ['plane', 'sun', 0, 0, 255, 0.35],                     # the sun's light, at a third
            ['plane', None, 0, 0, 0, 0.35]])                       # nothing in front (Plane draws nothing of it)

    def test_the_canvas_is_the_field_s_room_where_a_theme_is_on_a_desk(self):
        """Under a theme, on a desk, the room of the field is wider than the field, and the canvas of the animations
        was the field and its bleed, clipped by #bg: a weather covered the middle of the room alone (the user's word
        of 2026-12-22: ``ArenaThemeTests.test_the_canvas_is_the_whole_room_under_a_theme_on_a_desk_and_lays_the_wash_of_a_terrain``
        says which element and what the style sheet does).  ``Stage.cover`` says the canvas's box on its own style --
        what the room shows of itself, within its border, in the field's own pixels -- as the canvas is laid out, and
        takes it off where the canvas is no longer the room's (the theme off, the page a phone's); ``view`` is what
        of the canvas is drawn over, and planes (a weather's, a clip's), the tint of the rain and the frames of a
        weather's clip (once more on either side, a field's width out) cover it; the scene is the whole picture of
        the arena at the scale it has over the field, larger only by as much as the camera moves.  Where the canvas
        is the client's own nothing changes: the backdrop's box is what is drawn over, as before."""
        got = _run_fx({}, _ROOM_BODY, _ROOM_PAGE)
        own = ['-52px', '-1px', '702px', '370px']
        self.assertEqual(got['client'], [False, None, {}, 598, 368, [13, 13], [624, 394]])   # 13: the bleed and #bg's border
        self.assertEqual(got['clientDraw'], [[[1, 0, 0, 598, 368], [1, 0, 0, 598, 368]], [['scene', 0, 0, 598, 368]]])
        self.assertEqual(got['clientTiles'], [['pic', x, y, 736.5, 368.5] for x in (-736, 0) for y in (-368, 0)])
        said = dict(zip(('left', 'top', 'width', 'height'), own))
        self.assertTrue(_near(got['room'], [True, [-52, -1, 650, 369], said, 598, 368, [52, 1], [702, 370], [702, 370]]), got['room'])
        self.assertEqual(got['roomFills'], [[1, -52, -1, 702, 370]] * 2)        # the whole canvas, not the backdrop's box
        self.assertEqual(got['roomTiles'], [['pic', x, y, 736.5, 368.5] for x in (-736, 0) for y in (-368, 0, 368)])
        # the scene: as high as the backdrop and centred on it (the picture's own scale, as the room's background has
        # it: 1728 x 910 over 598 x 368), and covering the canvas
        k, picture = 368 / 910, 1728 * 368 / 910
        for name, shake in (('scene', (0, 0)), ('shaken', (4, -6))):
            left, top, width, height = got[name][0][1:]
            z = max((702 + 2 * abs(shake[0])) / picture, (370 + 2 * abs(shake[1])) / 368)
            self.assertEqual(got[name][0][0], 'scene')
            self.assertTrue(_near([left, top, width, height],
                                  [299 + ((598 - picture) / 2 - 299) * z, 184 * (1 - z), picture * z, 368 * z]), got[name])
            self.assertLessEqual(left, -52 - abs(shake[0]) + 1e-6)
            self.assertLessEqual(top, -1 - abs(shake[1]) + 1e-6)
            self.assertGreaterEqual(left + width, 650 + abs(shake[0]) - 1e-6)
            self.assertGreaterEqual(top + height, 369 + abs(shake[1]) - 1e-6)
        self.assertAlmostEqual(picture, 598 * 1.16866, delta=0.5)                # what web/arena.css says of it (--arena-ratio)
        self.assertLess(max(1, 370 / 368) - 1, 0.006)                            # at rest the picture is the backdrop's own scale, within half a percent
        # the frames of the rain: over the field, and once more on either side of it
        self.assertEqual(got['rain'], [[7, 0], [8, 0], [7, -598], [7, 598], [8, -598], [8, 598]])
        self.assertEqual(got['atTheBleed'], [[7, 0], [8, 0]])                    # no more of the canvas than the client's own: none
        self.assertEqual(got['pastTheBleed'], [[7, 0], [8, 0], [7, -598], [7, 598], [8, -598], [8, 598]])
        self.assertEqual(got['cleared'], [False, None, dict.fromkeys(('left', 'top', 'width', 'height'), ''), [13, 13], [624, 394]])
        self.assertEqual(got['nothing'], [None, False, dict.fromkeys(('left', 'top', 'width', 'height'), '')])
        self.assertEqual(got['unasked'], [None, dict.fromkeys(('left', 'top', 'width', 'height'), '')])
        # what the page says of the canvas: #bg does not clip it where it is the room (web/arena.css)
        self.assertIn('[data-layout="desktop"] #window.arena[data-fx="on"] #bg { overflow: visible; }', _read('arena.css'))

    def test_the_screen_of_a_clip_on_the_field(self):
        got = _run_fx({}, """
var out = [];
function round(p) { return p.map(function (v) { return Math.round(v * 1e6) / 1e6; }); }
var m = FX.mapper([210, 265], [421, 144]);
out.push([m.mirror, m.at(128, 224, 2), m.at(384, 96, 1), round(m.at(128, 96, 2)), round(m.at(384, 224, 1)), round(m.at(256, 160, 3))]);
var r = FX.mapper([421, 144], [210, 265]);
out.push([r.mirror, r.at(128, 224, 2), r.at(384, 96, 1), round(r.at(228, 224, 2))]);
var p = FX.mapper([200, 200], [200, 200], true);
out.push([p.mirror, p.at(128, 224, 2), p.at(384, 96, 1), p.at(384, 146, 3), p.at(0, 0, 4), p.at(138, 217, 3),
           p.at(384, 96, 3, -2), p.at(128, 96, 3, -1)]);
var stacked = FX.mapper([200, 200], [200, 100]);
out.push([stacked.mirror, stacked.at(128, 224, 2), stacked.at(384, 96, 1)]);
var s = FX.mapper([210, 265], [421, 144], false, function (x, y) { return [x * 1.25, y]; });
out.push([s.at(512, 384, 4), s.at(0, 0, 4)]);
var one = FX.mapper([300, 250], [300, 100], true);
out.push([one.mirror, one.at(384, 96, 1), one.at(384, 146, 3), one.at(128, 224, 2)]);
out.push([FX.fit(296, 234, 97, 94), FX.fit(206, 288, 145, 127), FX.fit(314, 104, 97, 94), FX.fit(296, 234, 0, 0)]);
var my = {z: 50}, foe = {z: 45}, foc = [1, 2, 3, 4];
out.push([[0, 1, 2, 3, 4].map(function (f) { return FX.layer(0, f, my, foe); }),
          foc.map(function (f) { return FX.layer(1, f, my, foe); }),
          foc.map(function (f) { return FX.layer(2, f, my, foe); }),
          foc.map(function (f) { return FX.layer(3, f, my, foe); }),
          FX.layer(7, 1, undefined, undefined)]);
out.push([FX.actors({clip: {id: 'oppmove:leafblade'}, user: 'foe', target: 'my'}),
          FX.actors({clip: {id: 'move:leafblade'}, user: 'foe', target: 'my'}),
          FX.actors({clip: {id: 'common:statup'}, user: 'my', target: null}),
          FX.actors({clip: {id: 'oppmove:slackoff'}, user: 'foe', target: 'foe'})]);
process.stdout.write(JSON.stringify(out));""")
        # the user's and the target's own places; a picture focused on one of them keeps its distance from
        # that one's place (its own slot's offsets, at the screen's ratio -- the identity here)
        self.assertEqual(got[0], [False, [210, 265], [421, 144], [210, 137], [421, 272], [315.5, 204.5]])
        # the other way round: the line runs backwards and the pictures between the two are mirrored, but a
        # picture focused on one Pokémon stays by that Pokémon, as it was drawn (pending issue 128)
        self.assertEqual(got[1], [True, [421, 144], [210, 265], [521, 144]])
        # one Pokémon is both: a Pokémon's cel keeps its distance from its own slot (whatever it was made for), a
        # picture focused on the target from the target's slot, any other from the user's (a glow drawn on the user
        # for "the two of them" lies on it, not a screen away)
        self.assertEqual(got[2], [False, [200, 200], [200, 200], [456, 122], [0, 0], [210, 193], [200, 200], [200, 72]])
        # one above the other (a phone): a picture focused on a Pokémon stands by that Pokémon
        self.assertEqual(got[3], [False, [200, 200], [200, 100]])
        self.assertEqual(got[4], [[640, 384], [0, 0]])                     # focused on the screen alone
        self.assertEqual(got[5], [False, [300, 250], [556, 172], [300, 250]])
        self.assertEqual(got[6], [1.62, 0.9 * 206 / 145, 0.9 * 104 / 94, 1.62])  # 1.62 times, or as the zone has room
        # whose Pokémon a clip's two cels stand for: the step's user and target, the other way round for an
        # OppMove clip (made for the other side's using the move)
        self.assertEqual(got[8], [['my', 'foe'], ['foe', 'my'], ['my', 'my'], ['foe', 'foe']])
        # behind everything; in front of everything; just behind the Pokémon it is focused on (the target's
        # z less one, the user's, or between the two); just in front of it
        self.assertEqual(got[7], [[10, 10, 10, 10, 10], [80, 80, 80, 80], [44, 49, 20, 20],
                                  [46, 51, 80, 80], 80])

    def test_a_picture_put_out_is_drawn_alone(self):
        """Two Pokémon shown between whole numbers of pixels (each pixel put out twice and then shrunk a little)
        are each drawn from the pixels put out for them alone.  (The Pokémon put out shared one canvas, and only
        what was put out last was cleared before it was put there: a Pokémon put out after a bigger one carried
        the rest of that one's pixels beside its own.  So the other side's Pokémon stood at this side's place
        too from the moment it came out, and after a clip that showed a Pokémon many times its size a giant
        copy of it stayed on the field.)"""
        got = _run_fx({}, """
function noop() {}
function context() {                        // a canvas's context as the page uses it to put a picture out
  return {globalAlpha: 1, globalCompositeOperation: 'source-over', imageSmoothingEnabled: true,
          setTransform: noop, save: noop, restore: noop, translate: noop, scale: noop, rotate: noop,
          getTransform: function () { return {d: 1}; }, clearRect: noop};
}
function canvas() {                         // keeps, pixel by pixel, which picture was last drawn on it
  var size = [0, 0], c = {pixels: {}}, ctx = context();
  ['width', 'height'].forEach(function (name, i) {      // made another size: empty, as a browser's canvas is
    Object.defineProperty(c, name, {get: function () { return size[i]; }, set: function (v) { size[i] = v; c.pixels = {}; }});
  });
  ctx.clearRect = function (x, y, w, h) {
    Object.keys(c.pixels).forEach(function (k) {
      var p = k.split(',');
      if (+p[0] >= x && +p[0] < x + w && +p[1] >= y && +p[1] < y + h) delete c.pixels[k];
    });
  };
  ctx.drawImage = function (pic, x, y, w, h) {      // a picture put out on it, nearest
    for (var py = 0; py < h; py++) {
      for (var px = 0; px < w; px++) {
        var tag = pic.pixels[Math.floor(px * pic.width / w) + ',' + Math.floor(py * pic.height / h)];
        if (tag) c.pixels[(x + px) + ',' + (y + py)] = tag;
      }
    }
  };
  ctx.putImageData = function (img, x, y) {
    for (var i = 3; i < img.data.length; i += 4) {
      if (img.data[i]) c.pixels[((i - 3) / 4 % img.width) + ',' + Math.floor((i - 3) / 4 / img.width)] = img.data.tag;
    }
  };
  c.getContext = function () { return ctx; };
  return c;
}
globalThis.document = {createElement: function () { return canvas(); }};
globalThis.ImageData = function (data, w, h) { this.data = data; this.width = w; this.height = h; };
function sprite(tag, w, h) {
  var data = new Uint8ClampedArray(w * h * 4), i;
  for (i = 3; i < data.length; i += 4) data[i] = 255;      // every pixel opaque
  data.tag = tag;
  return {width: w, height: h, ends: [100], frames: [data], pictures: [], shades: {}};
}
var stage = Object.create(FX.Stage.prototype), drawn = [];
stage.holder = {width: 600, height: 370}; stage.dpr = 1; stage.origin = [0, 0]; stage.backdrop = null;
stage.layers = []; stage.blows = []; stage.tints = {}; stage.w = 600; stage.h = 370; stage.speed = 1;
stage.on = false; stage.handle = null;
stage.sides = {foe: {name: 'foe', z: 45, sprite: sprite('foe', 8, 5), place: [421, 144], scale: 1.8, started: 0, gone: false},
               my: {name: 'my', z: 50, sprite: sprite('my', 4, 3), place: [210, 265], scale: 1.8, started: 0, gone: false}};
stage.ctx = context();
stage.ctx.drawImage = function (pic, sx, sy, sw, sh) {     // what the stage is asked to draw, and of what
  if (arguments.length === 3) { sx = 0; sy = 0; sw = pic.width; sh = pic.height; }
  var tags = {};
  Object.keys(pic.pixels).forEach(function (k) {
    var p = k.split(',');
    if (+p[0] >= sx && +p[0] < sx + sw && +p[1] >= sy && +p[1] < sy + sh) tags[pic.pixels[k]] = true;
  });
  drawn.push([Object.keys(tags).sort(), sx, sy, sw, sh]);
};
stage.frame = function (now) {                            // the stage's own frame, and what it asked to draw
  drawn = [];
  FX.Stage.prototype.frame.call(this, now);
  return drawn;
};
var frames = [stage.frame(1000)];                         // both as they rest
stage.sides.foe.sprite = sprite('foe', 12, 3);            // the other side's is now wider and flatter
frames.push(stage.frame(1050));
stage.sides.my.sprite = sprite('my', 20, 2);              // and mine wider than any before it
frames.push(stage.frame(1100));
process.stdout.write(JSON.stringify(frames));""")
        self.assertEqual(got, [                        # a frame: the other side's Pokémon, then the player's
            [[['foe'], 0, 0, 16, 10], [['my'], 0, 0, 8, 6]],           # each from its own pixels, put out twice
            [[['foe'], 0, 0, 24, 6], [['my'], 0, 0, 8, 6]],           # beside what was put out before it: nothing
            [[['foe'], 0, 0, 24, 6], [['my'], 0, 0, 40, 4]]])

    def test_a_clip_made_for_the_other_side_s_move_is_played_with_the_two_the_other_way_round(self):
        """The other side uses Leaf Blade.  The clip the catalog has for that is ``oppmove:leafblade``, made for
        the case: its leaves start by its target's place and fly to its user's, and Essentials plays it as it was
        made with the two Pokémon exchanged and nothing mirrored.  So its cel of the user is the player's
        Pokémon and its cel of the target the other side's.  (It was played as a ``Move`` clip is when the other
        side uses it -- its user's place was the other side's Pokémon, everything mirrored -- and the leaves flew
        from the player's Pokémon to the other side's.)  A ``Move`` clip the other side uses is played as
        before: mirrored, from the other side's Pokémon."""
        got = _run_fx({}, """
function noop() {}
function context(out) {                    // keeps where the painter is: where and how a picture is drawn
  var m = [1, 0, 0, 1, 0, 0], stack = [];
  function mul(b) {
    var a = m;
    m = [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
         a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]];
  }
  return {globalAlpha: 1, globalCompositeOperation: 'source-over', imageSmoothingEnabled: true,
          setTransform: function (a, b, c, d, e, f) { m = [a, b, c, d, e, f]; },
          save: function () { stack.push(m); }, restore: function () { m = stack.pop(); },
          translate: function (x, y) { mul([1, 0, 0, 1, x, y]); },
          scale: function (x, y) { mul([x, 0, 0, y, 0, 0]); },
          rotate: function (a) { mul([Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0]); },
          getTransform: function () { return {d: m[3]}; }, clearRect: noop,
          drawImage: function (pic) {                         // what, where it is centred, and mirrored
            out.push([pic.kind, Math.round(m[4] * 100) / 100, Math.round(m[5] * 100) / 100, m[0] < 0]);
          }};
}
globalThis.document = {createElement: function () {
  return {width: 0, height: 0, getContext: function () { return {putImageData: noop}; }};
}};
globalThis.ImageData = function (data) { this.data = data; };
globalThis.performance = {now: function () { return 1000; }};
var picture = function (kind) { return {kind: kind, width: 96, height: 96}; };
var sprite = function (kind) { return {width: 96, height: 96, ends: [100], pictures: [picture(kind)], shades: {}}; };
var stage = Object.create(FX.Stage.prototype), out = [];
stage.ctx = context(out); stage.holder = {width: 600, height: 370}; stage.dpr = 1; stage.origin = [0, 0]; stage.backdrop = null;
stage.layers = []; stage.blows = []; stage.tints = {}; stage.calm = false; stage.speed = 1; stage.w = 512; stage.h = 384;
stage.sides = {my: {name: 'my', z: 50, sprite: sprite('mine'), place: [128, 224], scale: 1, started: 0, gone: false},
               foe: {name: 'foe', z: 45, sprite: sprite('theirs'), place: [384, 96], scale: 1, started: 0, gone: false}};
var cel = function (pattern, x, y, focus) {
  var c = [], i;
  for (i = 0; i < 27; i++) c.push(0);
  c[0] = x; c[1] = y; c[2] = c[11] = 100; c[6] = 1; c[7] = pattern; c[8] = 255; c[25] = 1; c[26] = focus;
  return c;
};
var frames = [[cel(-1, 128, 224, 2), cel(-2, 384, 96, 1), cel(36, 300, 150, 1)]];   // the user's, the target's, a leaf between
var clip = function (id) {
  return {id: id, n: 1, actors: {'-1': true, '-2': true}, cues: [],
          cells: {36: {picture: picture('leaf'), left: 96, top: 96, shades: {}}},
          planes: [{bg: {picture: null, colour: [0, 0, 0, 0], colourOpacity: 0}, fg: {picture: null, colour: [0, 0, 0, 0], colourOpacity: 0}}],
          frames: frames};
};
function play(id, user, target) {
  out.length = 0;
  stage.play({clip: clip(id), user: user, target: target, same: user === target, length: 50});
  stage.frame(1010);
  var got = out.slice();                                  // in the order drawn (by z)
  out.length = 0;
  stage.frame(1060);                                      // the step is over: both as they rest
  return got.concat([out.map(function (r) { return r[0]; })]);
}
process.stdout.write(JSON.stringify([play('oppmove:leafblade', 'foe', 'my'), play('move:leafblade', 'foe', 'my'),
                                     play('move:leafblade', 'my', 'foe')]));""")
        # the field is here the clip's own screen (the two places are its two slots): what is drawn, where it is
        # centred and whether it is mirrored -- the other side's Pokémon, the player's, the leaf
        as_made = [['theirs', 384, 96, False], ['mine', 128, 224, False], ['leaf', 300, 150, False], ['theirs', 'mine']]
        self.assertEqual(got[0], as_made)                  # the other side uses it: the OppMove clip, as it was made
        # the Move clip the other way round: the leaf keeps its distance from the player's Pokémon, as it was
        # drawn -- the line runs backwards, and it is a picture between the two no more (pending issue 128)
        self.assertEqual(got[1], [['theirs', 384, 96, False], ['mine', 128, 224, False], ['leaf', 44, 278, False], ['theirs', 'mine']])
        self.assertEqual(got[2], as_made)                  # the player uses it: the Move clip

    def test_a_clip_played_on_one_pokemon_shows_it_once_as_its_last_cel_says(self):
        """A move the Pokémon makes on itself (Calm Mind, Slack Off) and a common animation are played on that one
        Pokémon: its two cels -- the user's and the target's -- are the one sprite's.  (Before, such a clip posed the
        other side's Pokémon too: a Slack Off made the other side yawn.)  As in Essentials' player, which sets the one
        sprite cel by cel, the last of its cels in a frame says how it is shown and no second copy is drawn (Calm
        Mind's frames hold the Pokémon twice more), and each cel keeps its distance from the slot it was made for: a
        glow made for "the two of them" lies by the Pokémon, not a screen away.  The desktop window does the same
        (``tests/test_ui_fx.py``)."""
        got = _run_fx({}, """
function noop() {}
function context(out) {                    // keeps where the painter is: where and how a picture is drawn
  var m = [1, 0, 0, 1, 0, 0], stack = [];
  function mul(b) {
    var a = m;
    m = [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
         a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]];
  }
  return {globalAlpha: 1, globalCompositeOperation: 'source-over', imageSmoothingEnabled: true,
          setTransform: function (a, b, c, d, e, f) { m = [a, b, c, d, e, f]; },
          save: function () { stack.push(m); }, restore: function () { m = stack.pop(); },
          translate: function (x, y) { mul([1, 0, 0, 1, x, y]); },
          scale: function (x, y) { mul([x, 0, 0, y, 0, 0]); },
          rotate: function (a) { mul([Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0]); },
          getTransform: function () { return {d: m[3]}; }, clearRect: noop,
          drawImage: function (pic) {
            out.push([pic.kind, Math.round(m[4] * 100) / 100, Math.round(m[5] * 100) / 100, m[0] < 0]);
          }};
}
globalThis.document = {createElement: function () {
  var made = 0;
  return {width: 0, height: 0, getContext: function () {
    return {putImageData: noop, clearRect: noop, drawImage: noop};
  }};
}};
globalThis.ImageData = function (data) { this.data = data; };
globalThis.performance = {now: function () { return 1000; }};
var picture = function (kind) { return {kind: kind, width: 96, height: 96}; };
var sprite = function (kind) { return {width: 96, height: 96, ends: [100], pictures: [picture(kind)], shades: {}}; };
var stage = Object.create(FX.Stage.prototype), out = [];
stage.ctx = context(out); stage.holder = {width: 600, height: 370}; stage.dpr = 1; stage.origin = [0, 0]; stage.backdrop = null;
stage.layers = []; stage.blows = []; stage.tints = {}; stage.calm = false; stage.speed = 1; stage.w = 512; stage.h = 384;
stage.sides = {my: {name: 'my', z: 50, sprite: sprite('mine'), place: [128, 224], scale: 1, started: 0, gone: false},
               foe: {name: 'foe', z: 45, sprite: sprite('theirs'), place: [384, 96], scale: 1, started: 0, gone: false}};
var cel = function (pattern, x, y, focus) {
  var c = [], i;
  for (i = 0; i < 27; i++) c.push(0);
  c[0] = x; c[1] = y; c[2] = c[11] = 100; c[6] = 1; c[7] = pattern; c[8] = 255; c[25] = 1; c[26] = focus;
  return c;
};
var hidden = cel(-2, 384, 96, 1); hidden[6] = 0;
var big = cel(-1, 128, 224, 2); big[2] = big[11] = 150;
var frames = [[cel(-1, 128, 224, 2), cel(-2, 400, 110, 1), cel(36, 140, 200, 3)],   // both cels of it, a glow
              [big, hidden],                                       // ... the last of them hides it
              [cel(-2, 384, 96, 3)],                               // one cel, made for "the two of them"
              [cel(36, 140, 200, 3)]];                              // no cel of it at all
var clip = {id: 'move:calmmind', n: 4, actors: {'-1': true, '-2': true}, cues: [],
            cells: {36: {picture: picture('glow'), left: 96, top: 96, shades: {}}},
            planes: [], frames: frames};
for (var f = 0; f < 4; f++) clip.planes.push({bg: {picture: null, colour: [0, 0, 0, 0], colourOpacity: 0},
                                              fg: {picture: null, colour: [0, 0, 0, 0], colourOpacity: 0}});
out.length = 0;
stage.play({clip: clip, user: 'my', target: 'my', same: true, length: 200});
var got = [];
for (var k = 0; k < 4; k++) { out.length = 0; stage.frame(1000 + k * 50 + 10); got.push(out.slice()); }
out.length = 0; stage.frame(1210); got.push(out.map(function (r) { return r[0]; }));
process.stdout.write(JSON.stringify(got));""")
        # the other side as it rests, then the player's Pokémon once -- as the last of its two cels says (the
        # target's: its distance from the target's slot kept) -- and the glow by the user's slot
        self.assertEqual(got[0], [['theirs', 384, 96, False], ['mine', 144, 238, False], ['glow', 140, 200, False]])
        self.assertEqual(got[1], [['theirs', 384, 96, False]])                    # its last cel hides it: the one before is not drawn
        self.assertEqual(got[2], [['theirs', 384, 96, False], ['mine', 128, 224, False]])      # by its own slot, whatever it was made for
        self.assertEqual(got[3], [['theirs', 384, 96, False], ['glow', 140, 200, False]])      # a frame without a cel of it: not there
        self.assertEqual(got[4], ['theirs', 'mine'])                              # the step over: both as they rest

    def test_a_picture_that_is_mirrored_and_turned_is_mirrored_first(self):
        """A cel that is mirrored and turned (as many of a clip's pictures are) is mirrored first and then turned, as
        RGSS mirrors a sprite's bitmap and then turns the sprite.  (It was turned first and then mirrored: what the
        picture showed pointing up and to the right pointed up and to the left, where a quarter turn to the other
        way round has it point down.)  Said of where the picture's own right-hand side is shown pointing."""
        got = _run_fx({}, """
function noop() {}
var m = [1, 0, 0, 1, 0, 0], stack = [], out = [];
function mul(b) {
  var a = m;
  m = [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
       a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]];
}
var ctx = {globalAlpha: 1, globalCompositeOperation: 'source-over', imageSmoothingEnabled: true,
           save: function () { stack.push(m); }, restore: function () { m = stack.pop(); },
           translate: function (x, y) { mul([1, 0, 0, 1, x, y]); }, scale: function (x, y) { mul([x, 0, 0, y, 0, 0]); },
           rotate: function (a) { mul([Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0]); },
           getTransform: function () { return {d: m[3]}; },
           drawImage: function () {                    // where the picture's own right (x = 1, y = 0) is shown pointing
             out.push([Math.round(m[0] / 1.4 * 100) / 100, Math.round(m[1] / 1.4 * 100) / 100]);
           }};
globalThis.document = {createElement: function () {
  return {width: 0, height: 0, getContext: function () { return {putImageData: noop}; }};
}};
var stage = Object.create(FX.Stage.prototype);
stage.w = 600; stage.h = 370;                  // a desk's stage: the pictures of a clip draw at EFFECT_SCALE (effectScale(600))
stage.sides = {my: {place: [128, 224]}, foe: {place: [384, 96]}};
var cel = function (angle, mirror) {
  var c = [], i;
  for (i = 0; i < 27; i++) c.push(0);
  c[0] = 256; c[1] = 160; c[2] = c[11] = 100; c[3] = angle; c[4] = mirror; c[6] = 1; c[7] = 0; c[8] = 255; c[25] = 1; c[26] = 4;
  return c;
};
var run = {clip: {id: 'move:x', cells: {0: {picture: {width: 96, height: 96}, left: 96, top: 96, shades: {}}}},
           map: stage.mapping('my', 'foe', false)};
[[0, 1], [90, 0], [-90, 0], [90, 1], [45, 1], [-30, 1]].forEach(function (c) {    // [turned by, mirrored]
  var items = [];
  stage.cel(items, cel(c[0], c[1]), run, 1000, {});
  items[0].draw(ctx);
});
process.stdout.write(JSON.stringify(out));""")
        c45, c30 = round(pow(2, 0.5) / 2, 2), round(pow(3, 0.5) / 2, 2)
        # right is (1, 0) and up (0, -1): a turn is counter-clockwise on the screen.  Mirrored alone: pointing
        # left.  Turned alone: up, and down the other way.  Mirrored and turned: left turned -- down by a quarter
        # (it was up: the turn was taken first), down and to the left by an eighth, up and to the left by 30 degrees
        self.assertEqual(got, [[-1, 0], [0, -1], [0, 1], [0, 1], [-c45, c45], [-c30, -0.5]])

    def test_the_pokemon_are_nine_tenths_of_what_they_were_and_stay_sharp(self):
        # the user found the Pokémon a little big at twice their pixels (2026-12-04): every one is shown at
        # 90 % of what it was -- those at the limit (1.62 for 2 since 2026-12-07) and those their zone had no
        # room for (nine tenths of the zone); on a desk's zones and on a phone's.  The window's plan says the
        # same two numbers (ui/fx_plan.py), as tests/test_ui_fx_plan.py checks in both directions
        zones = [[296, 234, 97, 94], [206, 288, 115, 99], [296, 234, 172, 166], [314, 104, 97, 94],
                 [162, 84, 172, 166], [154, 184, 115, 99], [206, 288, 0, 0]]
        got = _run_fx({'zones': zones}, """
var out = [FX.SPRITE_SCALE, FX.ZONE_SHARE];
INPUT.zones.forEach(function (z) { out.push(FX.fit(z[0], z[1], z[2], z[3])); });
process.stdout.write(JSON.stringify(out));""")
        from ui import fx_plan
        self.assertEqual(got[:2], [1.62, 0.9])
        self.assertEqual(got[:2], [fx_plan.SPRITE_SCALE, fx_plan.ZONE_SHARE])
        for now, (w, h, sw, sh) in zip(got[2:], zones):
            was = min(2, w / max(sw, 1), h / max(sh, 1))
            self.assertAlmostEqual(now, min(1.62, 0.9 * was), places=9)

    def test_how_a_picture_is_scaled_between_whole_numbers(self):
        # zoomX, zoomY, angle, the device pixels of a canvas unit, sharp -> 0 nearest, 1 smoothly as it is,
        # or the pixels put out so many times each and then scaled smoothly by less
        cases = [[[1.8, 1.8, 0, 1, True], 2], [[1.8, 1.8, 0, 2, True], 4], [[1.8, 1.8, 0, 1.5, True], 3],
                 [[1.8, 1.8, -360, 1, True], 2], [[2, 2, 0, 1, True], 0], [[2, 2, 0, 1.5, True], 0],
                 [[2, 2, 0, 1.25, True], 3], [[1.41, 1.41, 0, 1, True], 2], [[2.03, 2.03, 0, 1, True], 3],
                 [[1.97, 1.97, 0, 1, True], 2], [[1, 1, 0, 1, True], 0], [[0.9, 0.9, 0, 2, True], 2],
                 [[0.5, 0.5, 0, 1, True], 1], [[1.8, 1.8, 30, 1, True], 1], [[2, 2, 0, 1, False], 1],
                 [[1.8, 1.6, 0, 1, True], 1]]
        got = _run_fx({'cases': [c for c, _ in cases]}, """
process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) { return FX.sampling(c[0], c[1], c[2], c[3], c[4]); })));""")
        self.assertEqual(got, [want for _, want in cases])

    def test_the_planes_of_a_clip_follow_its_timings(self):
        timings = [[0, 'bg', 'set', 'IMG', 0, 0, 0, [0, 0, 0, 0]], [0, 'bg', 'move', 5, 255, None, None, None],
                   [0, 'fg', 'set', None, 128, 0, 0, [255, 255, 255, 255]], [0, 'fg', 'move', 4, 0, None, None, None],
                   [2, 'bg', 'move', 2, None, 500, None, [60, 0, 0, 30]]]
        got = _run_fx({'timings': timings}, """
var st = FX.planeStates(INPUT.timings, 9).map(function (s) {
  return [s.bg.picture, s.bg.opacity, s.bg.x, s.bg.colour.join('.'), s.fg.colourOpacity];
});
process.stdout.write(JSON.stringify(st));""")
        self.assertEqual(got, [
            ['IMG', 0, 0, '0.0.0.0', 128],           # set at its frame: a move starts from what was set
            ['IMG', 51, 0, '0.0.0.0', 96],
            ['IMG', 102, 0, '0.0.0.0', 64],
            ['IMG', 153, -250, '30.0.0.15', 32],     # the second move of the plane began at frame 2
            ['IMG', 204, -500, '60.0.0.30', 0],      # its last frame
            ['IMG', 255, -500, '60.0.0.30', 0],      # the first one's
            ['IMG', 255, -500, '60.0.0.30', 0],
            ['IMG', 255, -500, '60.0.0.30', 0],
            ['IMG', 255, -500, '60.0.0.30', 0],
        ])

    def test_a_step_told_of_nobody_is_played_on_the_whole_field(self):
        """What the player asks of the stage as a step starts.  The weather that sets in is told of nobody
        (``user`` None): its clip is played on the field as a whole.  What the page draws itself (a
        Pokémon coming out, one fainting, a glow) is drawn on a Pokémon, so of such a step told of nobody
        it asks nothing; its lines are shown as ever (``_cue``)."""
        got = _run_fx({'clips': {'common:rain': {'n': 30, 'hit': 3}}}, """
var calls = [], clips = INPUT.clips, playing = {};
function fake() {
  return {playing: playing,
          store: {index: {clips: clips}, clip: function (id) {
            calls.push(['load', id]);
            return Promise.resolve({id: id, n: clips[id].n});
          }},
          stage: {play: function (run) {
            calls.push(['play', run.user, run.target, run.same, run.length, run.own || run.clip.id, run.color || null]);
          }},
          _play: FX.Player.prototype._play};
}
function step(kind, clip, user) {
  FX.Player.prototype._step.call(fake(), playing, {kind: kind, clip: clip, user: user, target: null, move: null});
}
step('other', 'common:rain', null);              // the weather: no side
step('other', 'common:nothing', null);           // no clip in the catalog, nobody to draw a glow on
step('faint', 'fx:faint', null);                 // nobody faints here: nothing is drawn
step('other', 'common:rain', ['my', 1]);
step('other', 'common:nothing', ['foe', 0]);
setTimeout(function () { process.stdout.write(JSON.stringify(calls)); }, 0);   // once the clips are loaded
""")
        self.assertEqual(got, [
            ['load', 'common:rain'], ['load', 'common:rain'],
            ['play', 'foe', None, True, 250, 'glow', None],              # drawn at once: nothing to load
            ['play', None, None, True, 1500, 'common:rain', None],       # thirty frames, the whole field
            ['play', 'my', None, True, 1500, 'common:rain', None]])


def _row_key(key):
    """A row of the quick area's menu of teams as the page keys it: a group's name is null,
    a preset is 'preset:<id>', the rest is what it is."""
    if key is None:
        return None
    kind, tid = key
    return kind if tid is None else '%s:%d' % (kind, tid)


class LobbyTests(unittest.TestCase):
    """``web/lobby.js`` next to ``ui/lobby.py``: the quick area shows the set-up the same on the
    same inputs, control for control.  The inputs are made on the desktop's dialog (the tier,
    the team, a pasted text, the opponent, the search), what its quick area shows is read off
    its widgets, and the page's ``view()`` is run on the dialog as plain data (what ``state()``
    hands the page): for each of them the rows of the menu of teams, which row is on, the menu's
    tool tip, the chips (wording, tone, whether one takes to the battle centre), and whether
    Start is on and what it says; in both modes, in each state of a launch, with and without a
    failed one.  What the page does with elements is looked at in a browser, not here
    (docs/WEB_CLIENT.md, section 6)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        if importlib.util.find_spec('PyQt5') is None:       # the lobby's cases read the desktop's widgets
            raise unittest.SkipTest('PyQt5 is not installed')

    def setUp(self):
        import contextlib
        import io
        import shutil
        import tempfile
        from PyQt5.QtCore import QSettings
        from PyQt5.QtWidgets import QApplication
        import ui.battle_window as client_ui
        import ui.dialogs.team_selection as team_selection

        from data.teams import TIERS, TIER_LABELS, list_preset_team_ids, preset_tier

        from ui.dialogs.team_selection import AI_LEVEL_NAMES
        from tests.test_ui_setup import BROKEN_TEXT, SAMPLE_TEXT     # a team the check takes, and one it refuses
        from ui.lobby import LobbyWindow
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        here = os.getcwd()
        os.chdir(tmp)                                   # a battle writes its log where it runs
        self.addCleanup(os.chdir, here)
        self.texts = {'sample': SAMPLE_TEXT, 'broken': BROKEN_TEXT}
        self.files = {}
        for name, text in self.texts.items():
            self.files[name] = os.path.join(tmp, name + '.txt')
            with open(self.files[name], 'w', encoding='utf-8') as f:
                f.write(text)
        for target, name, instead in ((team_selection, 'screen_room', lambda: (1920, 1080)),
                                      (client_ui, '_ensure_icon_dir', lambda: None)):   # not into the repository
            patcher = patch.object(target, name, instead)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.settings = QSettings(os.path.join(tmp, 'lobby.ini'), QSettings.IniFormat)
        setup_settings = QSettings(os.path.join(tmp, 'setup.ini'), QSettings.IniFormat)
        with contextlib.redirect_stdout(io.StringIO()):
            self.lobby = LobbyWindow(settings=self.settings, setup_settings=setup_settings)
        self.addCleanup(self.lobby.close)
        self.lobby.show()
        self.app.processEvents()
        # what the page takes from /api/config: the tiers with their presets, the levels' names
        self.config = {'tiers': [{'name': name, 'label': TIER_LABELS[name], 'presets': list_preset_team_ids(name)}
                                 for name in TIERS],
                       'ai_names': dict(AI_LEVEL_NAMES), 'game': None, 'assets': True}
        self.ids, self.tier_of = list_preset_team_ids, preset_tier

    def do(self, what, arg):
        """One step on the desktop's dialog, as it is done there (the names are the dialog's)."""
        d = self.lobby.setup
        tier = d.tier()
        if what == 'tier':
            d.combo_tier.setCurrentIndex(d.combo_tier.findData(arg))
        elif what == 'preset':                          # a preset of the tier on: -1 its last, 0 its first
            d.choose('preset')
            d.select_preset(self.ids(tier)[arg])
        elif what == 'favourite':                        # a preset of the tier on (0 its first, -1 its last), or of OU
            d.toggle_favourite(self.ids(arg[1] or tier)[arg[0]])
        elif what == 'recent':                          # a preset a battle was started from: kept as used lately
            d.choose('preset')
            d.select_preset(self.ids(tier)[arg])
            with patch.object(self.lobby, 'open_local'), patch.object(self.lobby, 'open_online'):
                d.submit()                               # the lobby starts no battle here
            d.rearm()
        elif what == 'choose':
            d.choose(arg)
        elif what == 'paste':                           # 'sample' a team the check takes, 'broken' one it refuses, or the text
            d.choose('paste')
            d.txt_paste.setPlainText(self.texts.get(arg, arg))
        elif what == 'file':
            d.choose('file')
            d.load_file(self.files[arg])
        elif what == 'opponent':
            d.combo_opponent.setCurrentIndex(d.combo_opponent.findData(arg))
        elif what == 'search':
            d.search.setText(arg)
        elif what == 'redraw':
            d.redraw_random()
        else:
            raise AssertionError(what)

    # what is done to the set-up, one step after the other: (what, argument)
    STEPS = [
        ('tier', 'ubers'), ('tier', 'uu'), ('tier', 'ou'),
        ('preset', -1), ('preset', 0),                                  # the last and the first of the tier on
        ('favourite', (0, None)), ('favourite', (-1, None)), ('favourite', (5, 'ou')),   # of the tier on, and one of another
        ('recent', 7), ('recent', 0), ('recent', 9),                   # used lately (kept by a start)
        ('choose', 'random'), ('redraw', None), ('choose', 'preset'),
        ('choose', 'paste'), ('paste', 'sample'), ('paste', 'broken'), ('paste', '   \n\t '), ('paste', ''),
        ('choose', 'file'), ('file', 'sample'), ('file', 'broken'),
        ('opponent', 'smart'), ('opponent', 'random'),
        ('search', 'Mawile'), ('search', 'nothing of the kind'),
        ('choose', 'preset'),                                         # nothing on the rows: no team
        ('search', ''),
        ('choose', 'random'), ('tier', 'uu'), ('tier', 'ou'), ('choose', 'preset'), ('preset', 3),
        ('tier', 'ubers'), ('favourite', (0, None)), ('preset', 0),    # a preset whose file name gives no name
    ]
    LAUNCHES = ('idle', 'starting', 'in_battle', 'failed')
    FAILED = "开局失败（OSError: no route to host）"

    def dialog_state(self):
        """The desktop's dialog as the page's quick area is given it (``state()`` of what
        ``team_setup()`` hands back for a page): plain data."""
        d = self.lobby.setup
        ids = sorted(set(d.favourite_ids()) | set(d.recent_ids())
                     | ({d.shown_preset()} if d.shown_preset() is not None else set()))
        return {'tier': d.tier(), 'source': d.source(), 'shown': d.shown_preset(),
                'favourites': d.favourite_ids(), 'recent': d.recent_ids(),
                'pasted': d.pasted_text(), 'file': d.file_path, 'check': d.check.status,
                'aiLevel': d.ai_level(), 'opponentShown': d._opponent_shown, 'canSubmit': d.can_submit(),
                'labels': dict((tid, d.preset_label(tid)) for tid in ids),
                'tiers': dict((tid, self.tier_of(tid)) for tid in ids)}

    def desktop(self, mode, launch):
        """What the desktop's quick area shows with the lobby in ``mode`` and its launch in
        ``launch``: the menu of teams, the chips, Start."""
        lobby = self.lobby
        lobby.set_mode(mode)
        lobby.launch_state, lobby.error = launch, self.FAILED if launch == 'failed' else ''
        lobby._refresh_quick()
        chips = [[chip._text, chip.tone, chip.actionable] for chip in lobby._chips]
        return {'tier': lobby.quick_tier.currentData(),
                'rows': [[_row_key(key), label] for key, label in lobby._team_menu()],
                'on': _row_key(lobby._team_on()),
                'tip': lobby.quick_team.toolTip()}, chips, [lobby.btn_start.text(), lobby.btn_start.isEnabled()]

    @unittest.skipIf(_node() is None, 'node is not on the PATH')
    def test_the_quick_area_shows_the_set_up_as_the_desktop_does(self):
        cases, expected, met = [], [], set()
        for steps in [[]] + [[step] for step in self.STEPS]:
            for step in steps:
                self.do(*step)
            d = self.lobby.setup
            met.add((d.source(), d.check.status, d.tier()))
            for mode in ('pve', 'pvp'):
                for launch in self.LAUNCHES:
                    shown, chips, start = self.desktop(mode, launch)   # the lobby put in the mode first
                    state = self.dialog_state()
                    cases.append({'d': state, 'mode': mode, 'launch': launch, 'mayStart': launch != 'starting',
                                  'error': self.FAILED if launch == 'failed' else ''})
                    expected.append((shown, chips, start, state['canSubmit']))
        got = _run_lobby({'cases': cases, 'config': self.config}, """
process.stdout.write(JSON.stringify(INPUT.cases.map(function (one) {
  var v = L.view(one.d, {mode: one.mode, mayStart: one.mayStart, error: one.error, config: INPUT.config});
  return {tier: v.tier, rows: v.rows, on: v.on, tip: v.tip,
          chips: v.chips.map(function (chip) { return [chip.text, chip.tone, chip.actionable]; }),
          start: [v.startText, v.start]};
})));""")
        self.assertEqual(len(got), len(cases))
        for at, (there, (shown, chips, start, _)) in enumerate(zip(got, expected)):
            case = cases[at]
            where = '%s, %s, launch %s: %s' % (case['mode'], case['d']['source'], case['launch'],
                                               [label for _, label in shown['rows']])
            for name in ('tier', 'rows', 'on', 'tip'):
                self.assertEqual(there[name], shown[name], '%s, %s' % (name, where))
            self.assertEqual(there['chips'], chips, where)
            # Start: what the desktop's says, and on when the team may be started from and no battle is
            # being started (the battles on the page keep none from being started: each is in a tab of its own)
            self.assertEqual(there['start'], start, where)
            self.assertEqual(start[1], case['d']['canSubmit'] and case['launch'] != 'starting', where)
        # the steps went where they were meant to: every source, every verdict of the check, every tier
        for wanted in [('preset', 'valid', 'ou'), ('preset', 'valid', 'ubers'), ('preset', 'valid', 'uu'), ('preset', 'empty', 'ou'),
                       ('paste', 'valid', 'ou'), ('paste', 'invalid', 'ou'), ('paste', 'empty', 'ou'),
                       ('file', 'valid', 'ou'), ('file', 'invalid', 'ou'), ('random', 'valid', 'ou'), ('random', 'valid', 'uu')]:
            self.assertIn(wanted, met)

    def test_the_wording_is_the_desktop_s(self):
        from PyQt5.QtWidgets import QLabel
        import ui.lobby as lobby_mod
        lobby, d = self.lobby, self.lobby.setup
        d.choose('paste')
        d.txt_paste.setPlainText(self.texts['broken'])
        not_passed = lobby._chips[0]._text
        d.txt_paste.setPlainText('')
        no_team = lobby._chips[0]._text
        d.txt_paste.setPlainText(self.texts['sample'])
        lobby.set_mode('pvp')
        paired = lobby._chips[-1]._text
        got = _run_lobby(None, """process.stdout.write(JSON.stringify({pages: L.PAGES, modes: L.MODES, start: L.START_TEXT,
          tips: L.MODE_TIPS, online_off: L.ONLINE_OFF, tier_tip: L.TIER_TIP, no_team: L.NO_TEAM, not_passed: L.NOT_PASSED,
          paired: L.PAIRED, home: L.HOME_HINT, home_phone: L.HOME_HINT_PHONE}));""")
        self.assertEqual(got['pages'], dict((page, list(words)) for page, words in lobby_mod.PAGES.items()))
        self.assertEqual([got['modes']['pve'], got['modes']['pvp']], [lobby.btn_pve.text(), lobby.btn_pvp.text()])
        self.assertEqual(got['start'], dict(lobby_mod.START_TEXT))
        self.assertEqual([got['tips']['pve'], got['tips']['pvp']], [lobby.btn_pve.toolTip(), lobby.btn_pvp.toolTip()])
        self.assertEqual(got['tier_tip'], lobby.quick_tier.toolTip())
        self.assertEqual([got['not_passed'], got['no_team'], got['paired']], [not_passed, no_team, paired])
        hint = lobby.home_page.findChild(QLabel, 'HomeHint')
        self.assertEqual(got['home'], hint.text())
        # on a phone the quick area is above the main area, not on its left: the page says so there
        self.assertEqual(got['home_phone'], hint.text().replace('左侧', '上面'))
        self.assertEqual(got['online_off'], '此服务器未开启联机')   # the page's own: its server runs no game server

    def test_the_games_are_listed_as_the_desktop_lists_them(self):
        """The games the lobby lists besides the battle (ui/games.py) as /api/config tells them to the page
        (``app/web_server.py`` ``games()``): where a game's page for a browser is on the server it has a row --
        the desktop's words for it (ui/lobby.py ``nav_games``) -- and where it is not there is no row and the
        sentence of the status bar says how to get it (``lbl_games``, the sentences joined by a blank).  The head
        of a game's page is its name and its caption (``LobbyWindow._words``); the lobby's own pages keep theirs.
        The icon of the row is the desktop's figure (``setup_theme.draw_icon`` 'cards': the 18-unit grid of the
        lobby's design, drawn in a square of 100) for the colour and the size asked for."""
        import ui.games as games
        shark = {'page': 'pokeshark', 'name': 'PokeShark', 'caption': 'CARD GAME', 'icon': 'cards', 'here': True,
                 'missing': '缺少 PokeShark（games/pokeshark）：git submodule update --init games/pokeshark'}
        chess = {'page': 'chess', 'name': 'Chess', 'caption': 'BOARD GAME', 'icon': 'cards', 'here': True,
                 'missing': '缺少 Chess'}
        got = _run_lobby({'shark': shark, 'chess': chess}, """var gone = Object.assign({}, INPUT.shark, {here: false});
process.stdout.write(JSON.stringify({
  here: L.games({games: [INPUT.shark]}), gone: L.games({games: [gone]}), none: L.games({}), nothing: L.games(undefined),
  both: L.games({games: [gone, INPUT.chess]}),
  heads: ['home', 'center', 'battle', 'pokeshark', 'nope'].map(function (page) { return L.pageHead({games: [INPUT.shark]}, page); }),
  head_of_no_page: L.pageHead(undefined, 'home'),
  cards: [S.icon('cards', '#FFFFFF', 18), S.icon('cards', '#123456', 10), S.icon('home', '#FFFFFF', 18)],
  files: [L.SHARK_FILES, L.SHARK_WS, L.GAME_LOADING], not_loaded: L.gameNotLoaded('PokeShark', '/shark/shark.js')}));""")
        self.assertEqual(got['here'], {'rows': [dict((key, shark[key]) for key in ('page', 'name', 'caption', 'icon'))],
                                       'missing': ''})
        self.assertEqual(got['gone'], {'rows': [], 'missing': shark['missing']})
        self.assertEqual((got['none'], got['nothing']), ({'rows': [], 'missing': ''}, {'rows': [], 'missing': ''}))
        self.assertEqual(got['both'], {'rows': [dict((key, chess[key]) for key in ('page', 'name', 'caption', 'icon'))],
                                       'missing': shark['missing']})        # one sentence a game that is not here
        for page, words in zip(('home', 'center', 'battle', 'pokeshark'), got['heads']):
            self.assertEqual(words, list(self.lobby._words(page)), page)   # the head of the page, as the desktop words it
        self.assertEqual(got['heads'][3], ['PokeShark', 'CARD GAME'])
        self.assertIsNone(got['heads'][4])                                 # no such page: show_page throws
        self.assertEqual(got['head_of_no_page'], list(self.lobby._words('home')))
        # the desktop's rows: one for each game that is checked out, in the order of ui/games.py
        checked = [game for game in self.lobby.games if game.checked_out()]
        self.assertEqual([(item.text(), game.icon) for item, game in zip(self.lobby.nav_games, checked)],
                         [(row['name'], row['icon']) for row in got['here']['rows']] if checked else [])
        with patch.object(games, 'POKESHARK_ROOT', os.path.join(os.getcwd(), 'nowhere')):
            self.assertEqual(' '.join(game.missing for game in games.GAMES if not game.checked_out()), got['gone']['missing'])
        figure = ('<svg width="%d" height="%d" viewBox="0 0 100 100" aria-hidden="true" focusable="false">'
                  '<g fill="none" stroke="%s" stroke-width="10" stroke-linecap="round" stroke-linejoin="round">'
                  '<polyline points="52.2,14.4 77.2,14.4 77.2,45.6"/>'
                  '<rect x="22.8" y="28.9" width="43.9" height="56.7" rx="6.7"/></g>'
                  '<g fill="%s" stroke="none"><polygon points="44.7,46.7 56.4,57.2 44.7,67.8 33.1,57.2"/></g></svg>')
        self.assertEqual(got['cards'][:2], [figure % (18, 18, '#FFFFFF', '#FFFFFF'), figure % (10, 10, '#123456', '#123456')])
        self.assertNotEqual(got['cards'][0], got['cards'][2])               # not another lobby icon
        self.assertEqual(got['files'], ['/shark/', '/shark/ws', '正在载入…'])
        self.assertEqual(got['not_loaded'], 'PokeShark的页面没有载入（/shark/shark.js）。再按一次它的那一行；还是不行，请刷新页面。')

    def test_the_status_bar_s_facts_and_why_a_start_failed(self):
        import ui.dialogs.team_art as team_art
        import ui.lobby as lobby_mod
        from app.desktop import Client
        with patch.object(team_art, 'SPRITE_DIR', os.path.join(os.getcwd(), 'no', 'such', 'dir')):
            missing = lobby_mod.asset_fact()
        got = _run_lobby({'config': self.config}, """process.stdout.write(JSON.stringify({
  fine: L.assetFact(true), missing: L.assetFact(false), presets: L.presetFact(INPUT.config),
  none: L.presetFact({tiers: [{'name': 'ou', 'label': 'OU', 'presets': []}]}),
  failed: L.failText('OSError', 'no route to host')}));""")
        self.assertEqual([got['fine']['text'], got['fine']['fine']], list(lobby_mod.asset_fact()))
        self.assertEqual([got['missing']['text'], got['missing']['fine']], list(missing))
        self.assertEqual(got['presets'], lobby_mod.preset_fact())
        self.assertEqual(got['none'], '读不到预置队伍')
        lobby = self.lobby
        lobby.set_mode('pvp')
        seen = self.login('alice')                      # the login is given; the connecting then fails
        with patch.object(Client, 'connect_to_server', side_effect=OSError('no route to host')):
            lobby._start()
        from ui.dialogs.login_diag import LoginDialog
        self.assertTrue(
            seen and isinstance(seen[0], LoginDialog),
            'LoginDialog did not open (seen=%r, launch_state=%r, start_enabled=%r, chips=%r)' % (
                seen, lobby.launch_state, lobby.btn_start.isEnabled(), [c._text for c in lobby._chips]))
        self.assertEqual(got['failed'], lobby._chips[0]._text)

    def login(self, name):
        """The login dialog the lobby is about to open is closed, a moment on, as somebody who
        typed a name would close it.  Records the modal widget instead of asserting inside the
        Qt timer slot (pending issue 172)."""
        from PyQt5.QtCore import QTimer
        from PyQt5.QtWidgets import QApplication
        from ui.dialogs.login_diag import LoginDialog

        seen = []

        def typed_in():
            dialog = QApplication.activeModalWidget()
            seen.append(dialog)
            if isinstance(dialog, LoginDialog):
                dialog.username_edit.setText(name)
                dialog.accept()

        QTimer.singleShot(0, typed_in)
        return seen

    def test_the_fold_of_the_sidebar_is_kept_under_the_same_key(self):
        got = _run_lobby(None, """var kept = {};
globalThis.localStorage = {getItem: function (key) { return key in kept ? kept[key] : null; },
                           setItem: function (key, value) { kept[key] = value; }};
L.remember('sidebar', true);
var read_true = L.setting('sidebar');
L.remember('sidebar', false);
process.stdout.write(JSON.stringify([kept, read_true, L.setting('sidebar')]));""")
        # QSettings('Pokemon_Battle_Env', 'lobby'), the key sidebar/collapsed: here as JSON
        self.assertEqual(list(got[0]), ['Pokemon_Battle_Env/lobby/sidebar'])
        self.assertEqual(json.loads(got[0]['Pokemon_Battle_Env/lobby/sidebar']), False)
        self.assertEqual((got[1], got[2]), (True, False))
        self.lobby.set_collapsed(True)
        self.assertEqual(self.settings.value('sidebar/collapsed', None, type=bool), True)

    def test_the_storage_is_written_only_when_the_sidebar_is_folded_or_unfolded(self):
        """As on the desktop (``tests/test_ui_lobby.py``): opening the lobby reads what was
        remembered and writes nothing; a press goes through ``set_collapsed``, which remembers.
        ``open()`` handles elements, which have no test under node (docs/WEB_CLIENT.md, section 6),
        so this reads the file; the page itself is looked at in a browser."""
        page = _read('lobby.js')
        set_collapsed = re.search(r'function set_collapsed\(flag\) \{.*?\n    \}', page, re.S).group()
        self.assertIn("remember('sidebar', the.collapsed);", set_collapsed)      # a press is remembered
        self.assertEqual(page.count("remember('sidebar'"), 1)                    # and there is no other place
        self.assertIn("fold_sidebar(setting('sidebar') === true);", page)        # the opening reads; it does not write
        self.assertNotIn("set_collapsed(setting(", page)

    def test_the_setup_s_texts_that_follow_whether_the_opponent_is_on_offer(self):
        import contextlib
        import io
        import ui.dialogs.team_selection as selection
        with contextlib.redirect_stdout(io.StringIO()):
            page = selection.TeamSelectionDialog(embedded=True, settings=self.settings)
            window = selection.TeamSelectionDialog(choose_opponent=True, settings=self.settings)
            plain = selection.TeamSelectionDialog(settings=self.settings)
        for dialog in (page, window, plain):
            self.addCleanup(dialog.done, 0)
        got = _run_lobby(None, """process.stdout.write(JSON.stringify([true, false].map(function (shown) {
  return [S.pastedHint(shown), S.randomNote(shown), S.startText(shown, true, true), S.startText(shown, false, true),
          S.startText(shown, true, false), S.startText(shown, false, false)]; })));""")
        for there, shown in zip(got, (True, False)):
            page.show_opponent(shown)                                # a page: by the lobby's mode
            self.assertEqual(there[:4], [page._pasted_hint(), page._random_note(), page._start_text(), page._start_text()])
            self.assertEqual(there[4:], [window.btn_start.text(), plain.btn_start.text()])   # a window: one thing for good
        self.assertEqual([there[2] for there in got], ['开始对战  →', '进入联机  →'])
        # preset_label: a preset whose file name gives no name is its number alone (the browser's row says Team #N)
        labels = _run_lobby(None, "process.stdout.write(JSON.stringify([S.presetLabel({tid: 3, label: 'Mawile Magearna HO'}),"
                          "S.presetLabel({tid: 153, label: 'Team #153'})]));")
        self.assertEqual(labels, [page.preset_label(3), page.preset_label(153)])
        self.assertEqual(labels, ['#003 Mawile Magearna HO', '#153'])
        self.assertEqual([there[4:] for there in got], [['开始对战  →', '确定']] * 2)

    def test_online_matchmaking_tier_helpers_and_lobby_warn_chip_match_desktop(self):
        """Pending issue 89: JS tier hierarchy, notices, wire format and lobby playing-up warn chip
        match Python (data/teams.py, ui/setup_choices.py, ui/lobby.py)."""
        import base64
        from data.teams import (TIERS, TIER_LABELS, TIER_ORDER, TIER_RANK,
                                allowed_match_tiers, can_play_in_tier, tier_mismatch_notice)
        from ui.setup_choices import TeamChoice, tier_mismatch_notice_zh

        pairs = [[own, target] for own in TIER_ORDER for target in TIER_ORDER]
        program = (
            _read('pbe.js') + '\nvar INPUT = ' + json.dumps({'pairs': pairs, 'config': self.config}) + ';\n'
            + 'globalThis.PBE.config = INPUT.config;\n'
            + _read('net.js') + '\n' + _read('setup.js') + '\n' + _read('lobby.js')
            + '\nvar P = globalThis.PBE, S = globalThis.PBE.setup, L = globalThis.PBE.lobby;\n'
            + """
var out = INPUT.pairs.map(function (pair) {
  var own = pair[0], target = pair[1];
  return {
    allowed: S.canPlayInTier(own, target, INPUT.config),
    notice_zh: S.tierMismatchNotice(own, target, INPUT.config),
    options: S.matchTierOptions(own, INPUT.config),
  };
});
var wires = [
  new P.TeamChoice({mode: 'random', tier: 'uu'}).to_wire(),
  new P.TeamChoice({mode: 'random', tier: 'uu', match_tier: 'ou'}).to_wire(),
  new P.TeamChoice({mode: 'random', match_tier: 'ou'}).to_wire(),
  new P.TeamChoice({mode: 'preset', preset_id: 3}).to_wire(),
  new P.TeamChoice({mode: 'preset', preset_id: 3, match_tier: 'uu'}).to_wire(),
  new P.TeamChoice({mode: 'preset', preset_id: 392, match_tier: 'ou'}).to_wire(),
  new P.TeamChoice({mode: 'text', showdown_text: 'a team', tier: 'uu', match_tier: 'ubers'}).to_wire(),
  new P.TeamChoice({mode: 'text', showdown_text: 'a team', match_tier: 'ou'}).to_wire(),
];
var lobby_warn = L.view({
  tier: 'uu', matchTier: 'ou', source: 'preset', shown: 392, favourites: [], recent: [],
  pasted: '', file: null, check: 'valid', aiLevel: null, opponentShown: false, canSubmit: true,
  labels: {392: '#392 Sample'}, tiers: {392: 'uu'},
}, {mode: 'pvp', mayStart: true, error: '', config: INPUT.config}).chips;
process.stdout.write(JSON.stringify({
  order: S.TIER_ORDER, rank: S.TIER_RANK, pairs: out, wires: wires, lobby_warn: lobby_warn,
}));
"""
        )
        result = subprocess.run([_node(), '-'], input=program, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=120, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        got = json.loads(result.stdout)
        self.assertEqual(got['order'], list(TIER_ORDER))
        self.assertEqual(got['rank'], dict(TIER_RANK))
        for (own, target), row in zip(pairs, got['pairs']):
            self.assertEqual(row['allowed'], can_play_in_tier(own, target), (own, target))
            self.assertEqual(row['notice_zh'], tier_mismatch_notice_zh(own, target), (own, target))
            self.assertEqual([o['name'] for o in row['options'] if o['allowed']],
                             list(allowed_match_tiers(own)), (own, target))
            for opt in row['options']:
                if not opt['allowed']:
                    self.assertIn('不可低于队伍分级', opt['text'])
        expected_wires = [
            TeamChoice(mode='random', tier='uu').to_wire(),
            TeamChoice(mode='random', tier='uu', match_tier='ou').to_wire(),
            TeamChoice(mode='random', match_tier='ou').to_wire(),
            TeamChoice(mode='preset', preset_id=3).to_wire(),
            TeamChoice(mode='preset', preset_id=3, match_tier='uu').to_wire(),
            TeamChoice(mode='preset', preset_id=392, match_tier='ou').to_wire(),
            TeamChoice(mode='text', showdown_text='a team', tier='uu', match_tier='ubers').to_wire(),
            TeamChoice(mode='text', showdown_text='a team', match_tier='ou').to_wire(),
        ]
        self.assertEqual(got['wires'], expected_wires)
        self.assertEqual([(c['text'], c['tone'], c['actionable']) for c in got['lobby_warn']], [
            ('登录后由服务器配对', 'plain', False),
            ('跨分级匹配 OU · 推荐 UU', 'warn', True),
        ])

    def test_the_page_changes_its_layout_where_the_battle_window_does(self):
        """The lobby takes a phone's layout under 960 × 560, where the battle window does (app.js
        ``DESKTOP_LEAST``): the two are read from the files, so they cannot disagree unseen."""
        app = _read('app.js')
        least = re.search(r'var DESKTOP_LEAST = \[(\d+), (\d+)\]', app)
        self.assertIsNotNone(least)
        css = _read('lobby.css')
        self.assertIn('@media (max-width: %dpx), (max-height: %dpx)' % (int(least.group(1)) - 1, int(least.group(2)) - 1), css)
        # and it keeps to the theme: every colour it names is one of the theme's tokens, or one
        # that the desktop's lobby (its style sheet, its chips) or the page's dialog already names
        import ui.dialogs.setup_theme as theme
        named = set(hex_color.upper() for hex_color in theme.TOKENS.values())
        with open(os.path.join(ROOT, 'ui', 'lobby.py'), encoding='utf-8') as f:
            desktop_lobby = f.read()
        for text in (theme.lobby_stylesheet(), desktop_lobby, _read('setup.css')):
            named |= set(hex_color.upper() for hex_color in re.findall(r'#[0-9A-Fa-f]{6}\b', text))
        self.assertEqual(set(hex_color.upper() for hex_color in re.findall(r'#[0-9A-Fa-f]{6}\b', css)) - named, set())

    def test_the_short_wide_layout_finds_the_quick_area_s_children_where_it_expects_them(self):
        """On a screen short and wide the quick area is a grid that places the two picks by their
        place among their siblings (lobby.css, ``.lb-quick > :nth-child(3)`` and ``(4)``): the page
        keeps the children in the order that was written for, and a pick is a rule and its box."""
        from html.parser import HTMLParser

        class Quick(HTMLParser):
            def __init__(self):
                super().__init__()
                self.depth, self.order, self.picks, self.last = 0, [], [], []

            def handle_starttag(self, tag, attrs):
                classes = (dict(attrs).get('class') or '').split()
                if not self.depth:
                    if 'lb-quick' in classes:
                        self.depth = 1
                    return
                self.depth += 1
                if self.depth == 2:
                    self.last = classes
                    self.order.append(classes[0])
                elif self.depth == 3 and 'lb-pick' in self.last:
                    self.picks.append(classes[0])

            def handle_endtag(self, tag):
                if self.depth:
                    self.depth -= 1

        quick = Quick()
        quick.feed(_read('index.html'))
        self.assertEqual(quick.order, ['lb-quick-title', 'lb-mode', 'lb-pick', 'lb-pick', 'lb-chips', 'lb-primary', 'lb-more'])
        self.assertEqual(quick.picks, ['lb-label', 'lb-combo', 'lb-label', 'lb-combo'])
        rule = re.search(r'@media \(max-height: 559px\) and \(min-width: 600px\) \{(.*?)\n\}', _read('lobby.css'), re.S)
        self.assertIsNotNone(rule)
        self.assertEqual(re.findall(r'#lobby \.lb-quick > :nth-child\(\d\) \{ grid-area: \d / \d; \}', rule.group(1)),
                         ['#lobby .lb-quick > :nth-child(3) { grid-area: 3 / 1; }', '#lobby .lb-quick > :nth-child(4) { grid-area: 3 / 2; }'])



class LogReaderTests(unittest.TestCase):
    """The log waits for its reader (the design of 2026-12-12, its document 4.3; the desktop window's ``Client_UI._log_follow``):
    lines come, the log goes to its end -- unless its reader scrolled back into the history to read it: then it stays where
    they put it, and the pill at the foot of the log says how many lines came since and goes to the latest when pressed.  The
    functions are cut out of ``web/battle.js`` and run on a log that stands still (400 pixels of lines in a view 100 high);
    what it looks like is looked at in a browser."""

    FUNCTIONS = ('log_scroll_end', '_log_follow', '_log_moved', '_log_pill_away', '_log_to_end', '_new_paragraph', 'log_append')

    @unittest.skipIf(_node() is None, 'node is not on the PATH')
    def test_the_log_follows_the_battle_unless_its_reader_is_back_in_the_history(self):
        battle = _read('battle.js')
        cut = ''
        for name in self.FUNCTIONS:
            found = re.search(r'  ClientUI\.prototype\.%s = function \([^)]*\) \{.*?\n  \};' % name, battle, re.S)
            self.assertIsNotNone(found, name)
            cut += found.group(0) + '\n'
        got = _run({}, r"""
var ClientUI = function () {}, hidden = true, texts = [];
var root = {document: {createElement: function () { return {}; }}};
var log = {childNodes: [], scrollTop: 0, scrollHeight: 500, clientHeight: 100,
           appendChild: function (p) { this.childNodes.push(p); }};
var pill = {textContent: '', classList: {add: function () { hidden = true; }, remove: function () { hidden = false; }}};
var ui = new ClientUI();
ui.log = log; ui.log_new = pill; ui._live_add = function () {};
ui._log_new = 0; ui._log_reading = false;
ui.labels = {log_new: '{n} unread', log_jump: 'Jump to latest'};
""" + cut + r"""
function state() { return [log.scrollTop, hidden ? '' : pill.textContent]; }
var out = [state()];
ui.log_append('the first line'); out.push(state());                 // at its end: it follows
ui.log_append('a second'); out.push(state());
log.scrollTop = 0; ui._log_moved(); out.push(state());               // the reader goes back into the history
ui.log_append('one'); out.push(state());
ui.log_append('two\nthree'); out.push(state());                      // one call, three paragraphs... two lines
ui._log_follow(1, ui._log_reading); out.push(state());               // a round's divider: one line
log.scrollTop = log.scrollHeight; ui._log_moved(); out.push(state());   // back at its end by hand: following again
log.scrollTop = 0; ui._log_moved(); ui.log_append('four'); out.push(state());
ui._log_to_end(); out.push(state());                                // the pill was pressed
out.push([ui._log_reading, ui._log_new, ui.labels.log_new, ui.labels.log_jump]);
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(got, [
            [0, ''], [500, ''], [500, ''],            # it follows
            [0, ''],                                  # the reader is back in the history
            [0, '1 unread · Jump to latest'],
            [0, '3 unread · Jump to latest'],               # two lines came in one call
            [0, '4 unread · Jump to latest'],
            [500, ''],                                 # at its end again
            [0, '1 unread · Jump to latest'],
            [500, ''],
            [False, 0, '{n} unread', 'Jump to latest'],
        ])

    def test_the_log_s_pill_is_in_the_page_and_what_the_window_no_longer_does(self):
        html, css, battle, fx = _read('index.html'), _read('client.css'), _read('battle.js'), _read('fx.js')
        self.assertRegex(html, r'<div id="log_view" class="log-view" aria-label="Battle log"></div>\s*'
                                r'<button id="log_new" class="log-new hidden" type="button"></button>')
        for wire in ("this.log_new = this.byId('log_new');",
                     "this.log_new.onclick = function () { self._log_to_end(); };",
                     "this.log.addEventListener('scroll', function () { self._log_moved(); });",
                     "this._log_follow(this.log.childNodes.length - before, reading);",
                     "this._log_reading = false;                    // nothing in it: its end is where the reader is"):
            self.assertIn(wire, battle, wire)
        # no window's code scrolls the log to its end after a line any more: each line follows, or waits, by itself
        for name in ('add_log', '_rebuild_battle_log_from_snapshots', '_replay_step', 'log_append'):
            body = re.search(r'  ClientUI\.prototype\.%s = function \([^)]*\) \{.*?\n  \};' % name, battle, re.S)
            self.assertIsNotNone(body, name)
            self.assertNotIn('log_scroll_end();', body.group(0).replace('this._log_follow(', '('), name)
        self.assertNotIn('ui.log_scroll_end();', fx)
        for rule in ('[data-layout="desktop"] .battle-log { position: relative; }',
                     '[data-layout="tall"] .log-new, [data-layout="wide"] .log-new { display: none; }'):
            self.assertIn(rule, css, rule)


if __name__ == '__main__':
    unittest.main()
