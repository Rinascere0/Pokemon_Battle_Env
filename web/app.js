/* Starting the page: the lobby (lobby.js), and from it the battle windows for what is started
   there, as run_client_lobby, run_client_online and run_client_replay open one in main/client.py.
   The windows are pages of the lobby (the third page of its main area): the lobby stays while
   battles are on, and several may be on at once, each in a tab of its own in the strip of the tabs
   (#battle_tabs, on show from the second on: on a desk it stands in the header, on a phone over the
   page), as on the desktop (ui/lobby.py).  The first
   window is built in the page's own #window; one opened while another is on, in a copy of it that
   has the same ids (battle.js: a window looks its elements up in its own element), and only the
   window on show is on show.  A window is closed by a cross: the one at the right end of its tab,
   or the one on its row in the navigation (lobby.js says which row has one). */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;
  var doc = root.document;
  // windows: the windows on the page of the battle, in the order they were opened -- {ui, client,
  // el, tab, number}: the window and its line to the game, its element, its tab, and a battle's
  // number (null for the replay).  ui and client: those of the window on show.
  var app = PBE.app = {ui: null, client: null, lobby: null, windows: []};

  function byId(id) {
    return doc.getElementById(id);
  }
  function el(tag, className, parent) {
    var e = doc.createElement(tag);
    if (className) e.className = className;
    if (parent) parent.appendChild(e);
    return e;
  }

  // The window is a fixed 1130x720, as the client's is, with the menu beside it (MENU_ROOM), the two
  // in the middle of their page in the lobby.  A screen too small for them by a little (a small
  // laptop, a tablet on its side) gets the window scaled down to fit the page, which is the screen
  // less the lobby's header, status bar and sidebar (on a phone the strip of the tabs too: on a desk
  // it is in the header and costs the page nothing); the menu beside it is scaled with it, as part
  // of the window's element.  A screen with much less room (a phone) gets another
  // layout of the same widgets (client.css, "A phone"): stacked when the screen is taller than it
  // is wide, in two blocks when it is wider.  fit() says which is on in <html data-layout>, so the
  // style sheet and the windows (what each sizes to the room it has, ClientUI.relayout) cannot
  // disagree.
  var DESKTOP_LEAST = [960, 560];           // the least screen that gets the desk's window
  // The menu of the battle stands beside the window on a desk, outside its left edge and always on show
  // (client.css .menu-panel): MENU_WIDTH wide.  The room of the two in the page is the window's and
  // MENU_ROOM more -- the panel and MENU_AIR on either side of the two --, in the window's own pixels.
  var MENU_WIDTH = 110, MENU_AIR = 6, MENU_ROOM = MENU_WIDTH + 2 * MENU_AIR;
  app.menuRoom = function () { return MENU_ROOM; };

  function fit() {
    var wide = root.innerWidth, tall = root.innerHeight, html = doc.documentElement;
    var layout = wide >= DESKTOP_LEAST[0] && tall >= DESKTOP_LEAST[1] ? 'desktop' : wide >= 560 ? 'wide' : 'tall';
    if (html.getAttribute('data-layout') !== layout) {
      html.setAttribute('data-layout', layout);
      app.windows.forEach(function (one) { if (one.ui.relayout) one.ui.relayout(); });   // each window sizes to the room it has
      if (app.lobby) app.lobby.layout(layout !== 'desktop');
    }
    var host = byId('battle_host'), scale = 1, transform = '';
    if (layout === 'desktop' && host.clientWidth) {   // scaled to the room of its page; not: laid out to the screen instead, or that page is not on show
      // a window of a replay has no menu (battle.js init_ui): the room is kept while a battle is on, so
      // that the windows on show do not change size as one passes from one to the other, and not while
      // only the replay is
      var room = app.windows.some(function (one) { return one.number !== null; }) ? MENU_ROOM : 0;
      scale = Math.min(1, host.clientWidth / (1130 + room), host.clientHeight / 720);
      // moved right by half the panel's width, the window and the panel are in the middle of the page
      // (the page centres the window alone), with MENU_AIR on either side where the page is full
      transform = room ? 'translateX(' + (scale * MENU_WIDTH / 2) + 'px)' : '';
      if (scale < 1) transform += ' scale(' + scale + ')';
    }
    app.windows.forEach(function (one) { one.el.style.transform = transform; });
    place_strip();
  }
  app.fit = fit;

  // The strip of the tabs on a desk is in the header, on its line (lobby.css; the user's word of
  // 2026-12-07: above the line that divides the main area, so that the window is not made smaller for
  // it).  Where it begins: at the main area's left edge, or after the name of the app where that is
  // further to the left (the sidebar folded).  Where it must end: before the header's badge.  More
  // tabs than that scroll in it.  On a phone the strip is over the window and the style sheet places it.
  function place_strip() {
    var strip = byId('battle_tabs');
    if (app.compact()) {
      strip.style.left = strip.style.maxWidth = '';
      return;
    }
    var box = function (e) { return e.getBoundingClientRect(); };
    var here = box(byId('lobby')), main = box(doc.querySelector('.lb-main'));
    var brand = box(doc.querySelector('.lb-brand')), badge = box(doc.querySelector('.lb-badge'));
    var left = Math.max(main.left, brand.right + 24) - here.left;
    strip.style.left = (left - 4) + 'px';                    // 4: the strip's own padding, that the first tab begins there
    strip.style.maxWidth = Math.max(120, badge.left - here.left - left - 20) + 'px';
  }
  // whether the window is laid out for a phone (sized to the room it has), as fit() last said
  app.compact = function () {
    return doc.documentElement.getAttribute('data-layout') !== 'desktop';
  };

  // The page of the window is shown, or the room it has changed (the window turned, the sidebar
  // folded, another window came on show): the windows are scaled to that room again, and what was
  // written for the room it had is written again in the one on show.
  function page_resized() {
    fit();
    if (app.ui && app.ui.relayout) app.ui.relayout();
  }

  // ---- the windows on the page of the battle ------------------------------------------------
  // Each window has a tab in the strip of the tabs (#battle_tabs; on a desk it stands in the header,
  // on a phone over the page of the battle), on show from the second on:
  // the tab of the window on show is marked as a row of the navigation is (.on); one of a window
  // that waits for the user while another is on show leads its name with a dot (.waiting); one
  // whose battle is over has its name muted (.over); the cross at its right end closes the window
  // (ui/lobby.py BattleTab).

  var template = null;          // the window as the page holds it (#window), before any window is built in it
  var next_number = 1;          // the battles are named by it: 对战 1, 对战 2, ... (the replay has no number)
  var active = null;            // what is on show (an entry of app.windows)
  var watch = null;             // reads the windows for their tabs four times a second while there are any
  var TITLE = 'Pokémon Battle Env', TITLE_REPLAY = 'Pokémon Battle Env — Replay';

  function room() {
    // the element a new window is built in, put in the page: the page's own #window while no window on
    // the page has it, else a copy of it as the page held it (hidden until it is the one on show)
    var own = byId('window');
    if (app.windows.some(function (one) { return one.el === own; })) {
      var copy = template.cloneNode(true);
      copy.classList.add('hidden');
      byId('battle_host').appendChild(copy);
      return copy;
    }
    return own;
  }

  function tab_of(opened) {
    var name = opened.number === null ? '回放' : '对战 ' + opened.number, cross;
    var tab = el('button', 'battle-tab');
    tab.type = 'button';
    tab.setAttribute('role', 'tab');
    tab.title = name;                                   // as the tool tip of the desktop's tab
    if (opened.number !== null) tab.appendChild(el('span', 'battle-dot'));
    el('span', 'battle-name', tab).textContent = name;
    cross = el('span', 'lb-close', tab);                // as the cross of a row of the navigation (lobby.js close_mark)
    cross.setAttribute('role', 'button');
    cross.setAttribute('aria-label', '关闭');
    cross.innerHTML = '<span class="lb-icon">' + PBE.setup.icon('cross', 'currentColor', 10) + '</span>';
    cross.onclick = function (event) { event.stopPropagation(); close_window(opened); };   // the cross, not the tab
    tab.onclick = function () { show_window(opened); };
    return tab;
  }

  function strip_shown(on) {
    // the strip of the tabs is on show from the second window on.  The room of the windows is told of it
    // (data-stripped): on a phone the strip brings the screen's safe area at the top with it, and the window
    // under it brings its own margins without that one (lobby.css, the rules for a phone)
    byId('battle_tabs').classList.toggle('hidden', !on);
    byId('battle_host').setAttribute('data-stripped', on ? 'true' : 'false');
  }

  function start_watch() {
    if (watch === null) watch = root.setInterval(marks, 250);
  }

  function stop_watch() {
    if (watch !== null) root.clearInterval(watch);
    watch = null;
    app.lobby.waiting(0);
  }

  function marks() {
    // what the tabs say of their windows, read from the windows as they are (ui/lobby.py _poll_windows):
    // the tab of the window on show is marked; a dot leads the name of a window that waits for the user
    // while another one is on show; the name of one whose battle is over is muted; the row of the battles
    // counts the ones that wait.  ``watch`` runs it while windows are on the page, and it runs whenever
    // one comes, goes or is shown.
    var waiting = 0;
    app.windows.forEach(function (one) {
      var on = one === active, waits = one.number !== null && one.ui.waits();
      one.tab.classList.toggle('on', on);
      one.tab.classList.toggle('waiting', waits && !on);
      one.tab.classList.toggle('over', !!one.ui._battle_over);
      one.tab.setAttribute('aria-selected', on ? 'true' : 'false');
      if (waits && !on) waiting += 1;
    });
    app.lobby.waiting(waiting);
  }

  function show_window(opened) {
    // ``opened`` is the window on show on the page of the battle: the others are not on show, the tab
    // of this one is the one marked, and the lobby shows that page with the row of the window marked
    // (which scales the window to the room of the page, and lays it out again for that room).  It may
    // be the one on show already -- its tab or its row pressed from another page of the lobby: then
    // that is all that is done.
    var replay = opened.number === null;
    if (opened !== active) {
      active = opened;
      app.ui = opened.ui;
      app.client = opened.client;
      app.windows.forEach(function (one) { one.el.classList.toggle('hidden', one !== opened); });
      doc.title = replay ? TITLE_REPLAY : TITLE;
    }
    app.lobby.shown(replay ? 'replay' : 'battle');
    marks();
  }
  app.show_window = show_window;

  function close_window(opened) {
    // The window is closed, as the desktop's is by the cross of its tab or of its row (the battle on
    // the server is stopped with it, the line to the game server closed).  Its tab goes; the one
    // before it is shown, else the one after.  With none left the lobby is on its own page again,
    // and a battle may be started from it as before.
    var at = app.windows.indexOf(opened), was = opened === active;
    var kind = opened.number === null ? 'replay' : 'battle';
    if (at < 0) return;
    opened.ui._cancel_replay();
    opened.ui.close();
    app.windows.splice(at, 1);
    byId('battle_tabs').removeChild(opened.tab);
    if (opened.el === byId('window')) opened.el.classList.add('hidden');   // the page's own stays: the next window's
    else byId('battle_host').removeChild(opened.el);                      // a copy goes with its window
    strip_shown(app.windows.length >= 2);
    if (!app.windows.length) {
      active = null;
      app.ui = null;
      app.client = null;
      stop_watch();
    } else if (was) {
      show_window(app.windows[Math.max(0, at - 1)]);
    }
    app.lobby.closed(kind, app.windows.length);
    // the room of the windows may have changed with the one that is gone (a battle was: the menu's room
    // is not kept for a replay alone); show_window has scaled them already where another is put on show
    if (app.windows.length) fit();
  }
  app.close_window = close_window;

  function leave_battle(kind) {
    // the cross on a row of the navigation (lobby.js): what the row stands for is closed, as the cross of a
    // tab closes its window -- the one battle on the page (with several, each tab has its own cross and
    // the row has none), or the replay
    app.windows.slice().forEach(function (one) {
      if ((one.number === null) === (kind === 'replay')) close_window(one);
    });
  }
  app.leave_battle = leave_battle;

  function show_again(kind) {
    // a row of the navigation was pressed while another window was on show (lobby.js): the window that row
    // stands for is on show again -- the replay, or a battle (ui/lobby.py show_battles: the one that was on
    // show, else the last battle opened -- the replay was the one on show)
    var opened = null, i;
    if (kind === 'replay') {
      for (i = 0; i < app.windows.length && opened === null; i++) {
        if (app.windows[i].number === null) opened = app.windows[i];
      }
    } else {
      opened = active && active.number !== null ? active : null;
      for (i = app.windows.length - 1; i >= 0 && opened === null; i--) {
        if (app.windows[i].number !== null) opened = app.windows[i];
      }
    }
    if (opened !== null) show_window(opened);
  }

  function start(mode, setup) {
    // What the lobby starts (lobby.js): '1' a battle against the computer from the lobby's
    // set-up (the team, the opponent's level); '2' online with its team, asked first where to
    // log in; '3' the replay window, for the file the lobby's row of the replay had chosen (setup is
    // that File).  Each is a window of its own on the page of the battle, in a tab of its own: the
    // battles on that page keep none from being opened.  Each ends by telling the lobby: gone (the
    // window is up), back (none was opened) or failed (the battle could not be started).
    function open_window(info, replay_file) {
      var replay = mode === '3', client = new PBE.Client(mode === '1' ? 1 : 0), ui = null;
      var own = byId('window'), room_el = room();
      try {
        ui = new PBE.ClientUI(client, mode === '1' ? 1 : 0, mode === '2', replay, room_el);
        if (mode === '1') {
          // The team and the opponent come from the lobby: the game does not exist until now.
          ui.apply_setup(setup);
        } else if (mode === '2') {
          ui.go_online(setup.team, info);   // online the opponent is a person: there is no level to choose
        } else if (replay_file) {
          // what the server worked out for the file: the snapshots, and what the window shows of each (views,
          // prompts, cues) -- a replay is shown in a window of replays only
          ui.open_replay(replay_file.name, replay_file.snapshots, replay_file);
        }
      } catch (error) {
        if (ui) ui.close();
        if (room_el !== own) byId('battle_host').removeChild(room_el);
        app.lobby.failed(error);
        return;
      }
      var opened = {ui: ui, client: client, el: ui.root, tab: null, number: replay ? null : next_number};
      if (!replay) next_number += 1;
      opened.tab = tab_of(opened);
      byId('battle_tabs').appendChild(opened.tab);
      app.windows.push(opened);
      strip_shown(app.windows.length >= 2);
      show_window(opened);                 // the one on show
      start_watch();
      app.lobby.gone(replay ? 'replay' : 'battle');   // shows the window's page, and tells page_resized
    }
    if (mode === '2') {
      PBE.dialogs.login().then(function (login) {
        if (login === null) {                 // the login was cancelled: the lobby is as it was
          app.lobby.back();
          return;
        }
        open_window(login);
      });
    } else if (mode === '3') {
      // The file is read before a window is made (by the server: PBE.api.open_replay): one that is no
      // replay opens nothing -- the replay that is on, if one is, goes on as it was -- and says why.  A
      // window of the replay on already: the file takes the place of what it shows, and it is the one on
      // show; no window is added.
      PBE.api.open_replay(setup).then(function (result) {
        if (!result.ok) {
          PBE.dialogs.critical('Open replay', result.problem === 'invalid'
            ? 'Invalid replay file (expected a non-empty list of snapshot dicts with a "state" key).'
            : 'Could not read file:\n' + result.error);
          app.lobby.back();
          return;
        }
        var on = app.windows.filter(function (one) { return one.number === null; })[0];
        if (on) {
          show_window(on);                     // the one on show again, its row marked
          on.ui.open_replay(setup.name, result.snapshots, result);
          app.lobby.back();                     // the set-up may be started from again, as after any window
          return;
        }
        open_window(null, {name: setup.name, snapshots: result.snapshots, views: result.views,
                           prompts: result.prompts, cues: result.cues});
      });
    } else {
      open_window(null);
    }
  }

  // The point sizes of the style sheet, as Qt sizes them on this screen (pbe.js ptPx): the
  // table there is for a 96-dpi one, which is every screen's in CSS pixels unless it is scaled.
  function install_font_sizes() {
    var style = doc.documentElement.style;
    [7, 8, 9, 10, 11, 12, 13, 15, 16].forEach(function (pt) {
      style.setProperty('--pt-' + pt, U.ptPx(pt) + 'px');
    });
  }

  function page_ready() {
    U.initTooltips(doc);
    root.addEventListener('resize', fit);
    // closing the tab is closing every window on the page: each battle on the server is stopped with it
    root.addEventListener('beforeunload', function () {
      app.windows.forEach(function (one) { one.ui.close(); });
    });
    template = byId('window').cloneNode(true);   // as the page holds it: what a second window is built in
    app.lobby = PBE.lobby.open({config: PBE.config, start: start, leave: leave_battle,
                                show: show_again, resized: page_resized});
    fit();                                     // says which layout the screen gets, and tells the lobby
  }

  // The tables the page starts from: what it takes from this repository (the tiers and the
  // levels of the setup dialog, the colours and names of the wording, the turn prompt of a cleared
  // window), the move table the animations read, and the presets for the browser of the setup dialog.
  // What the battle window shows of each message comes from the server with the message (battle.js).
  root.Promise.all([PBE.api.config(), PBE.api.moves(), PBE.api.presets()]).then(function (loaded) {
    PBE.config = loaded[0];
    PBE.moves = loaded[1];
    PBE.presets = loaded[2];
    install_font_sizes();
    page_ready();
  }, function (error) {
    // the lobby stays as the page has it, with nothing to start from: the status bar says why
    PBE.lobby.load_failed(error);
  });
})(typeof window !== 'undefined' ? window : globalThis);
