/* The arena themes: two modern looks of the battle window over the window as it is (2026-12-20; web/arena.css is
   their looks).  Obsidian and Ember are the two; with neither on, the page is as it was.

   The window is battle.js's still -- its controls, what they say and what they do are the view model's the server
   sends -- and a theme is a look laid over a window and taken off it: the same controls, the same element, the same
   battle.  Nothing of the battle is read, kept or sent here.

   Three parts, that the two themes share the first two and differ in the third:

   * what is told (``names``, ``shown``, ``told``): who the two sides are, and which of the other side's Pokémon
     are on the field and which have fainted -- all of it read off the view model the window was just set to;
   * where things stand (``fit``, ``dock``; the grid of web/arena.css): the field's room is as wide as the arena
     of the theme, the other side's team is a panel at the head of the battle log, and this side's team stands under
     the moves where the field's column is wide enough for its six cards (else the row it has without a theme);
   * how they look: web/arena.css, by ``data-arena-theme`` on the window's own element.

   The selector is in the lobby's header (index.html #lb_arena; lobby.js hands it over: ``wire``) on every page of
   the lobby, and what it says is kept by the browser (``restore``: app.js, before the lobby and the first window
   are made).  A phone's page of a battle has no header (lobby.css), so there each window's toolbar has a button
   of its own (``toolbar``: made as the window is built, on show by web/arena.css on the two phone layouts alone)
   that opens the same choice (``menu``).  Chosen, every window on the page is laid out again at once, in the battle
   it is in.

   What stays on the field of a terrain is softer under a theme (``soft``, ``ground``: web/fx.js asks of each frame). */

(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;
  var doc = root.document;
  var OFF = 'classic';
  var ORDER = ['classic', 'obsidian', 'ember'];   // the three looks, as the selector lists them
  var CLASS = 'arena';                            // on a window's own element while a theme is on
  var ATTR = 'data-arena-theme';                  // which theme is on: a window's own element, and html
  var SETTING = 'Pokemon_Battle_Env/lobby/skin'; // beside the lobby's own settings (lobby.js: QSettings('Pokemon_Battle_Env', 'lobby'))
  var CLIENT = 'assets/bg.png';                  // the client's picture of the field (index.html)
  // The two themes.  ``picture`` is what fills the backdrop of the field (null: the client's own picture, which
  // changes from one opening of the page to the next), and ``focus`` where it is looked at where it does not fit
  // (web/arena.css --arena-focus: the middle of the arena puts its two floor rings under the two Pokémon as the
  // shifts of the style sheet place them).
  var THEMES = {
    obsidian: {picture: 'skins/obsidian_arena.webp', focus: [0.5, 0.5]},
    ember: {picture: 'skins/ember_arena.webp', focus: [0.5, 0.5]},
  };
  var WORDS = {opponent: 'Opponent Team', you: 'You', foe: 'Opponent'};
  // the selector's words: the lobby's are Chinese, as the lobby's are; a window's toolbar is the battle window's (English)
  var SAY = {
    zh: {style: '\u7ade\u6280\u573a\u98ce\u683c', classic: '\u539f\u7248', obsidian: '\u9ed1\u66dc', ember: '\u4f59\u70ec'},
    en: {style: 'Arena style', classic: 'Classic', obsidian: 'Obsidian', ember: 'Ember'},
  };
  // what each says of itself where it stands in the lobby's header (the battle window's words are English; the
  // lobby's are Chinese): the lobby's style sheet tells the looks of the three apart
  var TOLD = {
    classic: '\u5bf9\u6218\u7a97\u53e3\uff1a\u539f\u6765\u7684\u754c\u9762\u3002\u5bf9\u5c40\u8fdb\u884c\u4e2d\u4e5f\u53ef\u4ee5\u6362\u3002',
    obsidian: '\u9ed1\u66dc\u7ade\u6280\u573a\uff1a\u51b7\u8272\u3001\u7cbe\u786e\u7684\u5bf9\u6218\u7a97\u53e3\u3002\u5bf9\u5c40\u8fdb\u884c\u4e2d\u4e5f\u53ef\u4ee5\u6362\u3002',
    ember: '\u4f59\u70ec\u7ade\u6280\u573a\uff1a\u6696\u8272\u7684\u8d5b\u573a\u3002\u5bf9\u5c40\u8fdb\u884c\u4e2d\u4e5f\u53ef\u4ee5\u6362\u3002',
  };
  var TIP = 'The look of the battle window. Classic is the window as it was; Obsidian and Ember are the two arena ' +
            'themes. A battle goes on while it is changed.';
  var TERRAIN = {                               // the colour of each terrain's ripples on the ground (web/arena.css says the same of its tag)
    obsidian: {psychicterrain: [185, 122, 240], electricterrain: [227, 196, 106], grassyterrain: [111, 191, 115], mistyterrain: [169, 190, 220]},
    ember: {psychicterrain: [214, 93, 147], electricterrain: [224, 199, 131], grassyterrain: [134, 184, 119], mistyterrain: [194, 195, 214]},
  };
  var RIPPLE = 2600;                            // milliseconds a ring of the ground takes to spread out and fade
  // the line the battle opens with names the two seats: "The game between Satoshi and BJK started!"
  var OPENING = /^The game between (.+?) and (.+?) started!/m;
  // On a desk the window's toolbar is the page's top bar: the lobby's header stands in the toolbar (web/arena.css
  // styles the two round each other); on a phone's page of a battle the header is not on show (lobby.css) and the
  // window keeps its own
  var DESK = '(min-width: 960px) and (min-height: 560px)';
  var CLIENT_ROOM = 54;                           // what the client's own bar leaves its percentage of a 150 track (battle.js)
  var current = null;                           // which theme is on (``name``)
  var opened = null;                            // the menu of the selector that is open, if one is

  function remembered() {
    try {
      var text = root.localStorage.getItem(SETTING);
      return text === null ? '' : root.JSON.parse(text);
    } catch (e) {
      return '';
    }
  }

  function keep(name) {
    try {
      root.localStorage.setItem(SETTING, root.JSON.stringify(name));
    } catch (e) {
      // a browser that keeps no storage: the theme is on for this visit only
    }
  }

  // which theme is on: what ``html`` says, where that is one of the two, else the client's own look
  function name() {
    if (current === null) {
      current = doc.documentElement.getAttribute(ATTR);
      current = ORDER.indexOf(current) > 0 ? current : OFF;
    }
    return current;
  }

  // The part of a picture ``nw x nh`` that fills a box ``bw x bh`` as ``object-fit: cover`` does, never stretched: the
  // box's own shape cut out of the picture, as large as can be.  ``focus`` is ``object-position`` in fractions of the
  // way across and down (0.5: the middle): where there is more of the picture than the box takes, that is how much is
  // cut off the left and the top.  ``[sx, sy, sw, sh]``, in the picture's own pixels.
  function cover(nw, nh, bw, bh, focus) {
    var k = Math.max(bw / nw, bh / nh), sw = bw / k, sh = bh / k;
    return [(nw - sw) * focus[0], (nh - sh) * focus[1], sw, sh];
  }

  // Who the two sides are, for the chips of the toolbar: ``{me, foe, named}``.  Against the computer the seats have
  // the names the repository gives them (/api/config ``names``: the page sits at ``uid``); online this side is the
  // login's name and the other side's is read where the battle's opening line names both (``line``: the log of the
  // message; else what the log shows).  A name that is not known is the side's word, and ``named`` says of the other
  // side whether its name is.
  function names(ui, line) {
    var seats = (PBE.config && PBE.config.names) || [], me = '', foe = '', found;
    if (ui.online) me = (ui.client && ui.client.username) || '';
    else { me = seats[ui.uid] || ''; foe = seats[ui.uid === 0 ? 1 : 0] || ''; }
    if (me && !foe) {
      found = OPENING.exec(line || '') || (ui.log_text ? OPENING.exec(ui.log_text()) : null);
      if (found) foe = me === found[1] ? found[2] : found[1];
    }
    return {me: me || WORDS.you, foe: foe || WORDS.foe, named: !!foe};
  }

  // what the selector says: each of its buttons pressed where it is the theme on, and the toolbar's button named
  function sync() {
    var now = name(), list = doc.querySelectorAll('.lb-arena-one, .ar-one, .ar-skin'), i, one, mine;
    for (i = 0; i < list.length; i++) {
      one = list[i];
      mine = one.getAttribute('data-arena') === now;
      if (one.classList.contains('ar-skin')) {               // the window's toolbar: told the theme, for its figure and its name
        one.setAttribute('data-arena', now);
        one.setAttribute('aria-label', SAY.en.style + ': ' + SAY.en[now]);
      }
      else one.setAttribute('aria-pressed', mine ? 'true' : 'false');
    }
  }

  function make(tag, className, parent) {
    var e = doc.createElement(tag);
    if (className) e.className = className;
    if (parent) parent.appendChild(e);
    return e;
  }

  // ---- a window under a theme ---------------------------------------------------------------------

  function on(ui, want) {
    var look = THEMES[want], box = foe_box(ui), cards = box.querySelector('.ar-cards');
    var bar = ui.byId('battle_bar'), i, thumb, img;
    ui.root.setAttribute(ATTR, want);
    ui.root.classList.add(CLASS);
    // the other side's team: its six thumbnails in their panel (where the panel stands from screen to screen:
    // ``foe_place``)
    for (i = 0; i < ui.foepkm_mini.length; i++) {
      thumb = ui.foepkm_mini[i];
      if (thumb.parentNode !== cards) cards.appendChild(thumb);
    }
    // who is who, in the toolbar: this side's name, "vs", the other side's, then the round (the design reads so)
    if (!ui._arena_chips) {
      ui._arena_chips = [make('span', 'ar-side', null), make('span', 'ar-vs', null), make('span', 'ar-side', null)];
      ui._arena_chips[0].setAttribute('data-side', 'you');
      ui._arena_chips[2].setAttribute('data-side', 'foe');
      ui._arena_chips[1].textContent = 'vs';
      bar.insertBefore(ui._arena_chips[0], ui.round_label);
      bar.insertBefore(ui._arena_chips[1], ui.round_label);
      bar.insertBefore(ui._arena_chips[2], ui.round_label);
    }
    // the picture for the backdrop, and where it is to be looked at (the canvas of the animations reads it off the
    // picture: web/fx.js _backdrop)
    img = ui.byId('bg').querySelector('img');
    img._focus = look.focus;
    if (img.getAttribute('src') !== (look.picture || CLIENT)) img.setAttribute('src', look.picture || CLIENT);
    // what the window was last set to is said again for the theme: the marks of the other side's team, and the
    // field as it is asked of the canvas (the room's wash of a terrain that lasts is the page's now)
    if (ui._arena_view) shown(ui, ui._arena_view);
    if (ui.fx && ui.fx.on && ui.fx.last) ui.fx._field(ui.fx.last);
    menu_nav(ui, want === 'ember' && desk());
    told(ui, '');
  }

  // The panel of the other side's team -- its head and the six thumbnails' row -- made as a theme is laid on
  // (once for an element of a page; ``off`` and ``sweep`` take it out)
  function foe_box(ui) {
    var box = ui.root.querySelector('#ar_foe');
    if (box) return box;
    box = make('div', 'ar-foe');
    box.id = 'ar_foe';
    box.innerHTML = '<div class="ar-head"><span class="ar-title"></span><span class="ar-who"></span></div>' +
                    '<div class="ar-cards"></div>';
    box.querySelector('.ar-title').textContent = WORDS.opponent;
    box.addEventListener('click', function (event) {   // the roster sits inside the log strip; a tap on it must
      event.stopPropagation();                         // not open the log (only the strip's text does, 2026-12-21)
    });
    foe_place(ui, box);
    return box;
  }

  // Where the panel of the other side's team stands (``box``: the panel, or the window's own if it is not given):
  // on a desk at the head of the battle log (the first thing in #log, over its own head); on a phone under the
  // head of the last lines of the log (#live_log -- the whole log is a sheet there, shut until it is opened), over
  // the lines themselves.  Asked as a theme is laid on and at every layout (``dock``): the panel follows the
  // screen.  The thumbnails stay in it: where the panel goes, they go
  function foe_place(ui, box) {
    var whole = ui.byId('log'), live = ui.byId('live_log'), at, before;
    box = box || ui.root.querySelector('#ar_foe');
    if (!box) return;
    if (desk() || !live) { at = whole; before = null; }
    else { at = live; before = live.querySelector('.ll-lines'); }
    if (!at) return;
    if (box.parentNode !== at) at.insertBefore(box, before && before.parentNode === at ? before : at.firstChild);
  }

  // the thumbnails of the other side's team back at the foot of the field, where index.html has them: after
  // #mypkm_mini_5, in order
  function home(ui, after) {
    var i;
    if (after && ui.foepkm_mini[0].parentNode !== after.parentNode) {
      for (i = 0; i < ui.foepkm_mini.length; i++) {
        after.parentNode.insertBefore(ui.foepkm_mini[i], after.nextSibling);
        after = ui.foepkm_mini[i];
      }
    }
  }

  // what ``shown`` wrote on the thumbnails of the other side's team is taken off them
  function unmark(ui) {
    var i;
    for (i = 0; i < ui.foepkm_mini.length; i++) {
      ui.foepkm_mini[i].removeAttribute('data-faint');
      ui.foepkm_mini[i].removeAttribute('data-on-field');
    }
  }

  function off(ui) {
    var i, box = ui.root.querySelector('#ar_foe'), img, chip;
    ui.root.classList.remove(CLASS);
    ui.root.removeAttribute(ATTR);
    banner_place(ui);
    menu_nav(ui, false);
    unmark(ui);
    ui.root.removeAttribute('data-arena-terrain');
    home(ui, ui.byId('mypkm_mini_5'));
    if (box && box.parentNode) box.parentNode.removeChild(box);
    if (ui._arena_chips) {
      for (i = 0; i < ui._arena_chips.length; i++) {
        chip = ui._arena_chips[i];
        if (chip.parentNode) chip.parentNode.removeChild(chip);
      }
      ui._arena_chips = null;
    }
    img = ui.byId('bg').querySelector('img');
    img._focus = null;
    if (img.getAttribute('src') !== CLIENT) img.setAttribute('src', CLIENT);
  }

  // The page's own element of a window is used again by the window opened after that one was closed (app.js room:
  // the element is not made anew, and a window's close leaves it as it is).  What a theme put into it for the
  // window before -- its button of the toolbar, the chips, the panel with the other side's thumbnails in it, the
  // picture and the class -- is taken out before anything is laid on for this one: asked once a window, as it is built
  function sweep(ui) {
    var left = ui.root.querySelectorAll('.ar-skin, .ar-side, .ar-vs, .ar-banner-row, #ar_foe'), i, stood, thumb, img;
    stood = ui.root.querySelector('.lb-header');               // the element of a window closed in: its toolbar
    if (stood && stood._ar_owner) home_header(stood);          // may still have the lobby's header in it
    banner_place(ui);
    menu_nav(ui, false);
    home(ui, ui.byId('mypkm_mini_5'));
    for (i = 0; i < left.length; i++) if (left[i].parentNode) left[i].parentNode.removeChild(left[i]);
    ui.root.classList.remove(CLASS);
    ui.root.removeAttribute(ATTR);
    unmark(ui);
    ui.root.removeAttribute('data-arena-terrain');
    img = ui.byId('bg').querySelector('img');
    img._focus = null;
    if (img.getAttribute('src') !== CLIENT) img.setAttribute('src', CLIENT);
  }


  // The window as the selector says.  What was measured for the window's old look is measured again for its new one
  // (battle.js relayout: the elided names, the plates, the HP bars, the scale of the field and where the animations
  // stand); a window that is not on show has no shape to measure and is laid out again when it is shown (app.js).
  function fit(ui) {
    var was, want = name();
    if (!ui._arena_tool) sweep(ui);            // a window just built: its element may be the one a window closed in
    was = ui.root.getAttribute(ATTR) || OFF;
    toolbar(ui);
    if (want !== was) {
      if (was !== OFF) off(ui);
      if (want !== OFF) on(ui, want);
    }
    dock(ui);
    if (want !== was && ui.relayout && ui.root.clientWidth) ui.relayout();
  }

  // ---- the page's top bar and Ember's banner ------------------------------------------------------

  // The window's toolbar on a desk is the page's top bar: the lobby's header is moved INTO the toolbar, and the
  // two are styled as the one strip of the design (web/arena.css section 3: the header is ``display: contents``
  // there, its children flex items of the strip, laid out by ``order``).  The toolbar itself never leaves the
  // window's own element, so every id of the window keeps resolving where battle.js looks for its widgets
  // (``ClientUI.byId``: in the window's own element) -- the first design moved the toolbar into the header
  // instead, and the window lost its tools while it was still being built (web/fx.js ``bind`` asked
  // ``ui.byId('fx_toggles')`` and read null).  The header's own place in the lobby is kept on it (``_ar_home``)
  // and it goes back there when the theme leaves or the page stops being a desk's.  Only the window that is on
  // show has it; a window shown takes it from the one that hid (battle.js ``relayout`` asks ``dock`` of every
  // window that comes on show or changes size).  The lobby is a grid whose first row is the header's (lobby.css:
  // ``64px minmax(0, 1fr) 36px``, placed by the children's order); with the header in a window the rows are two
  // (the lobby itself carries ``ar-docked`` then, web/arena.css)
  function dock(ui) {
    var bar = ui.byId('battle_bar'), header = doc.querySelector('.lb-header'), lobby = doc.getElementById('lobby');
    if (!bar || !header) return;
    var mine = header.parentNode === bar;
    var want = name() !== OFF && desk() && !ui.root.classList.contains('hidden');
    if (want && !mine) {
      if (header._ar_owner) home_header(header);          // the window that hid: its toolbar gives the header back
      if (!header._ar_home || !header._ar_home.parent.isConnected) {
        header._ar_home = {parent: header.parentNode, next: header.nextSibling};
      }
      bar.insertBefore(header, bar.firstChild);
      header._ar_owner = ui;
      ui.root.classList.add('ar-docked');
      if (lobby) lobby.classList.add('ar-docked');
      relayout(ui);
    } else if (!want && mine) {
      home_header(header);
    }
    plates(ui);
    foe_place(ui);
    banner_place(ui);
    // Ember's navigation stands in the menu on a desk alone (``menu_nav``); it follows the screen as the banner does
    if (ui.root.classList.contains(CLASS)) menu_nav(ui, ui.root.getAttribute(ATTR) === 'ember' && desk());
  }

  // The header back where index.html has it; the window that had it is laid out again, and the lobby has its
  // three rows back.  Nothing is done where the lobby the header came from is no longer on the page (a window
  // closed as the lobby went with it)
  function home_header(header) {
    var home = header && header._ar_home, ui = header && header._ar_owner, lobby = doc.getElementById('lobby');
    if (!home || !home.parent || !home.parent.isConnected) return;
    home.parent.insertBefore(header, home.next && home.next.parentNode === home.parent ? home.next : null);
    header._ar_owner = null;
    if (lobby) lobby.classList.remove('ar-docked');
    if (ui && ui.root) {
      ui.root.classList.remove('ar-docked');
      relayout(ui);
    }
  }

  // a docked bar changes the window's grid: what was measured is measured again, when the window has a shape to
  // measure (a hidden one is laid out again when it is shown, app.js)
  function relayout(ui) {
    if (ui.relayout && ui.root.clientWidth) ui.relayout();
  }

  // Ember's banner (a desk's): this side's name, the round and the other side's stand in a line over the field, and
  // what is asked for at its right end.  They go back into the toolbar when the theme leaves or on a phone
  function banner_place(ui) {
    var bar = ui.byId('battle_bar');
    if (!bar || !ui._arena_chips) return;
    var want = ui.root.getAttribute(ATTR) === 'ember' && ui.field_box && desk();
    var row = ui.root.querySelector('.ar-banner-row');
    if (want && !row) {
      row = make('div', 'ar-banner-row');
      row.appendChild(make('div', 'ar-banner'));
      ui.field_box.insertBefore(row, ui.field_box.firstChild);
    } else if (!want && row) {
      if (row.parentNode) row.parentNode.removeChild(row);
      row = null;
    }
    if (row) {
      var banner = row.firstChild;
      banner.insertBefore(ui._arena_chips[0], null);            // this side's name
      banner.insertBefore(ui.round_label, null);                // the round, between the two
      banner.insertBefore(ui._arena_chips[2], null);            // the other side's
      row.insertBefore(ui.prompt_label, null);                  // what is asked, at the banner's right
    } else {
      var vs = ui._arena_chips[1], tools = bar.querySelector('.bb-tools');
      bar.insertBefore(ui._arena_chips[0], vs);                 // the names round "vs", the round, what is
      bar.insertBefore(ui._arena_chips[2], vs.nextSibling);     // asked, then the tools: the order of on().
      bar.insertBefore(ui.round_label, tools);                  // The pieces may be inside a banner row taken
      bar.insertBefore(ui.prompt_label, tools);                 // down this moment -- still movable; the
    }                                                           // window's own references find them wherever
  }

  // Ember's desk has no icon rail (web/arena.css hides the lobby's): the lobby's navigation stands in the battle's
  // own menu, above its actions, and is taken out again with the theme.  A desk's alone: a phone has the lobby's
  // tabs at the foot of the screen all through a battle, and once the battle is over its menu is a row of the
  // toolbar (client.css) -- on its side three more actions there stood over the tools
  function menu_nav(ui, want) {
    var menu = ui.byId('battle_menu'), i, one;
    if (!menu) return;
    var stood = menu.querySelectorAll('.ar-nav, .ar-nav-line');
    if (!want) {
      for (i = 0; i < stood.length; i++) if (stood[i].parentNode) stood[i].parentNode.removeChild(stood[i]);
      return;
    }
    if (stood.length) return;
    var line = make('div', 'ar-nav-line'), nav = [['lb_home', 'Lobby'], ['lb_center', 'Battle centre'], ['lb_replay', 'Replays']];
    menu.insertBefore(line, menu.firstChild);
    for (i = nav.length - 1; i >= 0; i--) {
      one = make('button', 'action ar-nav');
      one.type = 'button';
      one.textContent = nav[i][1];
      one.onclick = (function (id) { return function () { var b = doc.getElementById(id); if (b && !b.disabled) b.click(); }; })(nav[i][0]);
      menu.insertBefore(one, menu.firstChild);
    }
  }

  // the page stops being a desk's, or comes back: every window's toolbar docks or goes home
  function listen_desk() {
    if (!root.matchMedia) return;
    var mq = root.matchMedia(DESK), on_change = function () {
      each_window(function (ui) { if (ui.root.classList.contains(CLASS)) dock(ui); });
    };
    if (mq.addEventListener) mq.addEventListener('change', on_change);
    else if (mq.addListener) mq.addListener(on_change);
  }

  // whether the page is a desk's (the client's own line: app.js ``fit``, ``DESKTOP_LEAST``) -- the themes' own
  // measures, the top bar and the roster at the head of the log are a desk's; a phone keeps the client's layout
  function desk() {
    return !!root.matchMedia && root.matchMedia(DESK).matches;
  }

  function each_window(fn) {
    if (PBE.app && PBE.app.windows) PBE.app.windows.forEach(function (one) { if (one.ui) fn(one.ui); });
  }

  // The percentage of an HP row reads at the right end of its track (the design's plates; the client's own box is
  // 150 wide from the track's left, and its right-aligned text would stand on the bar).  The track is as wide as
  // the theme's plate: said on the label at every message and layout, on a desk -- a phone's rows are the client's
  // own, where its label already reads past the bar.  And the bar leaves its number the room the number takes
  // (``barRoom``, said on the track as data-hp-room: a theme's number is larger than the client's, and its full bar
  // stood under the number until 2026-12-23).  And the states of the field: the design shows the strip only
  // where something is on it -- said on the strip as ``ar-cond-empty``, that web/arena.css takes it off while
  // nothing is (the client's own ``empty`` says the same of each row)
  function plates(ui) {
    var sides = [[ui.myPivotMaxHP, ui.myPivotPct, ui.myPivotHP], [ui.foePivotMaxHP, ui.foePivotPct, ui.foePivotHP]];
    var i, track, pct, w, made, was, moved = false;
    var laid = desk();                       // a desk's plates are the theme's; a phone's are the client's own, as they stand
    for (i = 0; i < sides.length; i++) {
      track = sides[i][0];
      pct = sides[i][1];
      if (!track || !pct) continue;
      if (laid) {
        w = track.offsetWidth + 'px';
        if (track.offsetWidth && pct.style.width !== w) pct.style.width = w;
      } else if (pct.style.width) pct.style.width = '';
      // and how much of its track the bar leaves its percentage (``barRoom``): said on the track where it is more
      // than the client's own, taken off where it is not (another theme, a phone's other layout, no theme)
      made = barRoom(track, sides[i][2], pct);
      was = track.getAttribute('data-hp-room');
      if (made > CLIENT_ROOM) {
        if (was !== String(made)) { track.setAttribute('data-hp-room', String(made)); moved = true; }
      } else if (was) {
        track.removeAttribute('data-hp-room');
        moved = true;
      }
    }
    if (moved && ui._hp_relaid) ui._hp_relaid();   // the bars are so many pixels of their tracks again
    var panel = ui.byId('cond_panel');
    if (panel) {
      // read off the client's own marks, never off what is laid out: a strip taken off lays out nothing of its own,
      // and a mark read from that would keep it off for good once it was (the terrain of a phone's landscape was)
      var empty = true, groups = panel.querySelectorAll('.cond-value'), g;
      for (i = 0; i < groups.length; i++) {
        g = groups[i];
        if (!g.parentNode.classList.contains('empty') && g.textContent.trim()) empty = false;
      }
      panel.classList.toggle('ar-cond-empty', empty);
    }
  }

  // How much of its track the bar of a plate leaves at its right end for the percentage -- the plate's own pixels as
  // the page lays them out, for battle.js _hp_apply_bar to take of the track's width: the bar's left edge, the
  // label's padding, the number as the theme sets its type (``WIDEST``: 100.0 %, the widest it is) and the client's
  // own 2 between the bar and its number.  The client's plate leaves 54 of that and the number stands clear of the
  // bar; a theme's number is larger, and its full bar stood under the number (the user's word of 2026-12-22) --
  // upright, Obsidian's bar began 4 further in than the client's for its rod.  Where the bar is not on show there
  // is nothing to measure of it: asked again as the next state sets one.  Nothing is asked under no theme, nor
  // where the page cannot be measured
  var WIDEST = '100.0%';
  var BREATH = 2;
  function barRoom(track, bar, pct) {
    var left, right;
    if (name() === OFF || !root.getComputedStyle || !bar || !bar.offsetParent || !track.offsetWidth) return 0;
    left = bar.offsetLeft - track.offsetLeft;
    right = (pct.offsetLeft - track.offsetLeft) + pct.offsetWidth - (parseFloat(root.getComputedStyle(pct).paddingRight) || 0);
    return left - right + track.offsetWidth + U.inkWidth(WIDEST, U.fontOf(pct)) + BREATH;
  }

  // The window was told of a message: the chips say who the sides are where they did not yet
  function told(ui, line) {
    if (!ui.root || !ui._arena_chips || !ui.root.classList.contains(CLASS)) return;
    dock(ui);
    plates(ui);
    var who = names(ui, line), box = ui.root.querySelector('#ar_foe');
    if (ui._arena_chips[0].textContent !== who.me) ui._arena_chips[0].textContent = who.me;
    if (ui._arena_chips[2].textContent !== who.foe) ui._arena_chips[2].textContent = who.foe;
    if (box) {
      var named = box.querySelector('.ar-who'), text = who.named ? '\u00b7 ' + who.foe : '';
      if (named.textContent !== text) named.textContent = text;
      U.setTip(box, WORDS.opponent + (who.named ? ': ' + who.foe : '') +
                '. What the battle has told of their Pok\u00e9mon is in each one\u2019s tooltip.');
    }
  }

  // The window was set to a state (battle.js apply, at the end): the panel of the other side's team says of each
  // thumbnail, as the view model tells of that Pokémon, whether it has fainted and whether it is on the field
  // (web/arena.css draws the mark and the edge).  Nothing is worked out here that the battle has not told.  The
  // state is kept, that a theme laid on again before the next one says the same
  function shown(ui, view) {
    var team = (view && view.foe_team) || [], field = view && view.foe ? view.foe.field : null;
    var i, thumb;
    if (!ui.root || !ui.root.classList.contains(CLASS)) return;
    ui._arena_view = view || null;
    plates(ui);
    for (i = 0; i < ui.foepkm_mini.length; i++) {
      thumb = ui.foepkm_mini[i];
      thumb.setAttribute('data-faint', i < team.length && team[i].faint ? '1' : '0');
      thumb.setAttribute('data-on-field', field && field[0] === i ? '1' : '0');
    }
  }

  // ---- what stays on the field (web/fx.js) ---------------------------------------------------------

  // Whether the canvas draws a layer of the field (web/fx.js: the plane it keeps and the frames of it): of a
  // terrain, under a theme, on a desk, it draws nothing (-1) -- the frames of the clip cross the sprites and their
  // plates -- and the wash of its colour is laid over the room instead: the canvas's own where the canvas is the
  // room (``wash``), the page's veil where it is not (web/arena.css .field-room::after); ``ground`` draws the rings.
  // A weather's layer is the canvas's as it is (0), as is everything where no theme is on and all that is on a
  // phone (the canvas is the whole room there, upright and on its side: the client's own terrain is right as it is).
  function soft(layer) {
    return desk() && name() !== OFF && terrain(layer) ? -1 : 0;
  }

  // The field of the stage in ``holder`` (the canvas) is the field's whole room, and not the backdrop with its
  // bleed: a desk's, under a theme.  The room is wider than the field there (the theme's scene stands on both sides
  // of it: web/arena.css --arena-ratio), and what the canvas keeps on the field -- the scene, a weather -- covers
  // the room as the scene of the page does.  Else null: the client's own canvas, and a phone's under a theme too (its
  // room is the field's own box, to the pixel).  Asked of the canvas as it is laid out (web/fx.js Stage.layout)
  function room(holder) {
    var win = holder && holder.closest ? holder.closest('.client-root, #window') : null;
    if (!win || name() === OFF || !desk()) return null;
    return win.querySelector('.field-room') || null;
  }

  // The field of the stage in ``holder`` (the canvas) has the terrain ``terrain`` (the engine's name for it; null:
  // none): said on the window's own element, that the room is washed with its colour while a theme is on a desk
  // (``soft``).  And what the style sheet then says of the room's veil -- its colour and its strength, --arena-wash
  // and --arena-veil on the window -- is read off it for the canvas, which lays the wash itself where it is the room
  // (``wash``): once for a terrain under a theme, as either changes.  Asked of every state the window is set to
  // (Player._field), and as a theme is laid on (``on``)
  function field(holder, terrain) {
    var win = holder && holder.closest ? holder.closest('.client-root, #window') : null, on, cs, found;
    if (!win) return;
    on = !!terrain && name() !== OFF && desk();
    if (on) win.setAttribute('data-arena-terrain', terrain);
    else win.removeAttribute('data-arena-terrain');
    if (!on) win._arena_wash = win._arena_wash_of = null;
    else if (win._arena_wash_of !== name() + ' ' + terrain) {
      cs = root.getComputedStyle ? root.getComputedStyle(win) : null;
      found = cs && /^rgb\((\d+),\s*(\d+),\s*(\d+)\)$/.exec(String(cs.getPropertyValue('--arena-wash')).trim());
      win._arena_wash = found ? {rgb: [Number(found[1]), Number(found[2]), Number(found[3])],
                                 a: parseFloat(cs.getPropertyValue('--arena-veil')) || 0} : null;
      win._arena_wash_of = name() + ' ' + terrain;
    }
  }

  // The wash of a terrain that lasts, laid by the canvas where the canvas is the field's whole room (``room``: the
  // animations on, a theme, a desk) -- in the colour and at the strength the style sheet gives the room's veil
  // (``field`` reads them), fading in and out as the veil does (web/arena.css: 600 ms).  Wherever the canvas is not
  // the room the veil is the page's own and nothing is drawn.  Asked of each frame after the scene and before what
  // stays on the field (web/fx.js frame).  Until 2026-12-23 the veil stood under the canvas, which painted the
  // middle of the room: the room was tinted at its edges alone, as a weather covered its middle alone
  var FADE = 600;
  function wash(ctx, stage, now) {
    var win = stage.holder && stage.holder.closest ? stage.holder.closest('.client-root, #window') : null, one, want, to, k, a, v;
    if (!win || !stage.room || !stage.view) return;
    one = stage._veil || (stage._veil = {rgb: null, a: 0, from: 0, to: 0, t0: 0});   // the wash as this canvas has it
    want = name() !== OFF && desk() ? win._arena_wash : null;
    to = want ? want.a : 0;
    if (one.to !== to || (want && String(one.rgb) !== String(want.rgb))) {
      one.from = one.a;                             // a terrain came, went or changed: from where the wash stands
      one.t0 = now;
      one.to = to;
      if (want) one.rgb = want.rgb;                 // (going, it fades out in the colour it had)
    }
    k = Math.min(1, (now - one.t0) / FADE);
    a = one.from + (one.to - one.from) * k * k * (3 - 2 * k);
    one.a = a;
    if (a > 0.001 && one.rgb) {
      ctx.fillStyle = 'rgb(' + one.rgb.join(',') + ')';
      ctx.globalAlpha = Math.min(1, a);
      v = stage.view;
      ctx.fillRect(v[0], v[1], v[2] - v[0], v[3] - v[1]);
      ctx.globalAlpha = 1;
    }
  }

  // whether a layer of the field is a terrain's (its clip's id ends so), and not a weather's
  function terrain(layer) {
    return !!layer.id && /terrain$/.test(layer.id);
  }

  // The ground under the two Pokémon while a terrain lasts: a ring spreading out from each one's feet and fading,
  // in the terrain's colour, over and over -- for the frames of the clip, which are not drawn under a theme (they
  // cross the sprites and their plates).  Asked of each frame after what stays behind everything, before the
  // Pokémon: drawn in the canvas's own pixels.  Where the one watching asked for less motion the ring is still.
  function ground(ctx, stage, now) {
    var theme = name(), size, i, layer, rgb, side, one, rings, k, age;
    if (theme === OFF || !desk()) return;
    size = stage.w / 598;
    for (i = 0; i < stage.layers.length; i++) {
      layer = stage.layers[i];
      if (!terrain(layer) || !layer.clip || !layer.clip.keep) continue;
      rgb = TERRAIN[theme][layer.id.split(':').pop()] || TERRAIN[theme].psychicterrain;
      for (side in stage.sides) {
        one = stage.sides[side];
        rings = stage.calm ? [0.5] : [0, 0.5];
        for (k = 0; k < rings.length; k++) {
          age = (now / RIPPLE + rings[k] + (side === 'foe' ? 0.25 : 0)) % 1;
          ring(ctx, one.place[0], one.sprite ? one.top + one.sprite.height * one.scale : one.place[1] + one.zone[3] / 3,
               (22 + 56 * age) * size, (stage.calm ? 0.3 : 0.42 * (1 - age)), rgb, size);
        }
      }
    }
  }

  function ring(ctx, x, y, rx, alpha, rgb, size) {
    ctx.beginPath();
    ctx.ellipse(x, y, rx, rx * 0.34, 0, 0, Math.PI * 2);
    ctx.strokeStyle = 'rgba(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ',' + alpha.toFixed(3) + ')';
    ctx.lineWidth = Math.max(1.2, 1.6 * size);
    ctx.stroke();
  }

  // ---- the selector --------------------------------------------------------------------------------

  // Which theme, for the page: ``html`` says which, the browser keeps it (unless ``remember`` is false), every
  // window on the page is laid out again in it, and the selector says so.
  function set(want, remember) {
    want = ORDER.indexOf(want) > 0 ? want : OFF;
    current = want;
    if (want === OFF) doc.documentElement.removeAttribute(ATTR);
    else doc.documentElement.setAttribute(ATTR, want);
    if (remember !== false) keep(want);
    if (PBE.app && PBE.app.windows) {
      PBE.app.windows.forEach(function (one) { if (one.ui) fit(one.ui); });
    }
    sync();
  }

  // what the browser kept: a theme where it was one, else nothing is written (the client's own look is no setting)
  function restore() {
    var kept = remembered();
    if (ORDER.indexOf(kept) > 0 && name() !== kept) set(kept, false);
  }

  // The menu is closed: taken off the page, and -- ``focus`` -- the button that opened it has the keyboard's focus
  // back.  It is forgotten first: the focus going back to the button is the menu's own focus leaving it, which asks
  // to close it again (``focusout`` below) -- asked of a menu already closed, that asks nothing
  function shut(focus) {
    var was = opened;
    if (!was) return;
    opened = null;
    doc.body.removeChild(was.box);
    doc.removeEventListener('pointerdown', away, true);
    doc.removeEventListener('keydown', key, true);
    root.removeEventListener('resize', was.resized);
    if (focus && was.anchor && was.anchor.focus) was.anchor.focus();
  }

  function away(e) {
    if (opened && !opened.box.contains(e.target)) shut(false);
  }

  function key(e) {
    var list, i, at;
    if (e.key === 'Escape') { shut(true); return; }
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && opened) {
      list = opened.box.querySelectorAll('.ar-one');
      for (i = 0; i < list.length; i++) if (list[i] === doc.activeElement) at = i;
      list[(at + list.length + (e.key === 'ArrowDown' ? 1 : -1)) % list.length].focus();
      e.preventDefault();
    }
  }

  // The choice of the three looks, a menu by the button ``anchor`` that opened it (``lang``: the words it is read
  // in -- the lobby's header on a phone, or a window's toolbar).  One press chooses; a press elsewhere, Escape, the
  // window changing its size or the focus leaving the menu closes it.
  function menu(anchor, lang) {
    var box, rect, i, one;
    shut(false);
    box = make('div', 'ar-pop');
    box.setAttribute('role', 'menu');
    box.setAttribute('aria-label', SAY[lang].style);
    for (i = 0; i < ORDER.length; i++) {
      one = make('button', 'ar-one', box);
      one.type = 'button';
      one.setAttribute('role', 'menuitemradio');
      one.setAttribute('data-arena', ORDER[i]);
      one.textContent = SAY[lang][ORDER[i]];
      one.onclick = function (want) { return function () { set(want); shut(true); }; }(ORDER[i]);
    }
    doc.body.appendChild(box);
    rect = anchor.getBoundingClientRect();
    box.style.left = Math.max(8, Math.min(rect.right - box.offsetWidth, root.innerWidth - box.offsetWidth - 8)) + 'px';
    box.style.top = (rect.bottom + 6 + box.offsetHeight > root.innerHeight ? rect.top - box.offsetHeight - 6 : rect.bottom + 6) + 'px';
    opened = {box: box, anchor: anchor, resized: function () { shut(false); }};
    doc.addEventListener('pointerdown', away, true);
    doc.addEventListener('keydown', key, true);
    root.addEventListener('resize', opened.resized);
    box.addEventListener('focusout', function (e) { if (!box.contains(e.relatedTarget)) shut(false); });
    sync();
    box.querySelector('[data-arena="' + name() + '"]').focus();
  }

  // The selector of the lobby's header is pressed into service (lobby.js open): its three buttons choose, its
  // fourth (a phone's) opens the menu.  Until then they are disabled, as the lobby's controls are before the lobby is
  // opened.
  function wire(box) {
    var i, list;
    if (!box) return;
    list = box.querySelectorAll('button');
    for (i = 0; i < list.length; i++) {
      if (list[i].classList.contains('lb-arena-menu')) {
        list[i].innerHTML = '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.25" ' +
                            'fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 1.75a6.25 6.25 0 0 1 0 12.5z" fill="currentColor"/></svg>';
        list[i].setAttribute('aria-label', SAY.zh.style);
        U.setTip(list[i], SAY.zh.style);
        list[i].onclick = function () { opened ? shut(true) : menu(this, 'zh'); };
      } else {
        list[i].onclick = function (want) { return function () { set(want); }; }(list[i].getAttribute('data-arena'));
        U.setTip(list[i], TOLD[list[i].getAttribute('data-arena')] || SAY.zh.style);
      }
      list[i].disabled = false;
    }
    sync();
  }

  // The button of a window's toolbar, for a phone's page of a battle, where the lobby's header is not on show (as
  // the browser's fullscreen has a button of the window's there, web/fx.js).  It is made whatever the selector says,
  // that a theme can be chosen; whether it is on show is web/arena.css's (the two phone layouts alone).  A window
  // has one: made as the window is built (``fit``).  ``sync`` says of it too
  function toolbar(ui) {
    var bar = ui.byId('battle_bar'), tools = bar && bar.querySelector('.bb-tools'), button;
    if (!tools || ui._arena_tool) return;
    button = make('button', 'fx-button ar-skin');
    button.type = 'button';
    button.setAttribute('aria-haspopup', 'menu');
    button.setAttribute('data-arena', name());
    button.innerHTML = '<span class="ar-dot"></span>';
    button.onclick = function () { opened ? shut(true) : menu(button, 'en'); };
    U.setTip(button, TIP);
    tools.insertBefore(button, tools.querySelector('.fx-toggles'));
    ui._arena_tool = button;
    sync();
  }

  listen_desk();

  PBE.arena = {
    OFF: OFF, ORDER: ORDER, CLASS: CLASS, ATTR: ATTR, SETTING: SETTING, THEMES: THEMES, CLIENT: CLIENT,
    WORDS: WORDS, SAY: SAY,
    cover: cover, names: names, name: name, remembered: remembered, restore: restore, set: set,
    fit: fit, dock: dock, told: told, shown: shown, wire: wire, field: field, soft: soft, ground: ground, terrain: terrain,
    room: room, wash: wash,
  };
})(typeof window !== 'undefined' ? window : globalThis);
