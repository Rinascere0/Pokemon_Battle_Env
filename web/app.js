/* Starting the page: the lobby (lobby.js), and from it one battle window for what was started
   there, as run_client_lobby, run_client_online and run_client_replay open one in main/client.py.
   The window is a page of the lobby (the third page of its main area): the lobby stays while a
   battle is on, and the cross of the window's row in the navigation closes it. */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;
  var doc = root.document;
  var app = PBE.app = {ui: null, client: null, lobby: null};

  function byId(id) {
    return doc.getElementById(id);
  }

  // The window is a fixed 1130x720, as the client's is, in the middle of its page in the lobby.  A
  // screen too small for it by a little (a small laptop, a tablet on its side) gets it scaled down
  // to fit the page, which is the screen less the lobby's header, status bar and sidebar.  A screen
  // with much less room (a phone) gets another layout of the same widgets (client.css, "A phone"):
  // stacked when the screen is taller than it is wide, in two blocks when it is wider.  fit() says
  // which is on in <html data-layout>, so the style sheet and the window (what it sizes to the room
  // it has, ClientUI.relayout) cannot disagree.
  var DESKTOP_LEAST = [960, 560];           // the least screen that gets the desk's window

  function fit() {
    var wide = root.innerWidth, tall = root.innerHeight, html = doc.documentElement;
    var layout = wide >= DESKTOP_LEAST[0] && tall >= DESKTOP_LEAST[1] ? 'desktop' : wide >= 560 ? 'wide' : 'tall';
    if (html.getAttribute('data-layout') !== layout) {
      html.setAttribute('data-layout', layout);
      if (app.ui && app.ui.relayout) app.ui.relayout();
      if (app.lobby) app.lobby.layout(layout !== 'desktop');
    }
    var win = byId('window'), page = byId('stage');
    if (layout !== 'desktop' || !page.clientWidth) {   // not scaled: laid out to the screen instead; or its page is not on show
      win.style.transform = '';
      return;
    }
    // the room the page of the lobby has for the window (it is on show: it has a width)
    var scale = Math.min(1, page.clientWidth / 1130, page.clientHeight / 720);
    win.style.transform = scale < 1 ? 'scale(' + scale + ')' : '';
  }
  app.fit = fit;
  // whether the window is laid out for a phone (sized to the room it has), as fit() last said
  app.compact = function () {
    return doc.documentElement.getAttribute('data-layout') !== 'desktop';
  };

  function show_lobby() {
    // the lobby, with no window on its page any more
    app.ui = null;
    app.client = null;
    app.lobby.show();
  }

  function leave_battle() {
    // the cross of the window's row in the navigation: the battle window is closed, as the desktop
    // client's is (the battle on the server is stopped with it, the line to the game server closed),
    // and the lobby is on its own page again
    if (!app.ui) return;
    app.ui._cancel_replay();
    app.ui.close();
    app.lobby.back();                         // the set-up may be started from again
    show_lobby();
  }
  app.leave_battle = leave_battle;

  function battle_finished() {
    // the window on the battle page is over (ClientUI.is_finished): the lobby may start another over it
    return !!(app.ui && app.ui.is_finished && app.ui.is_finished());
  }
  app.battle_finished = battle_finished;

  function battle_over_told() {
    app.lobby.over();
  }

  // The page of the window is shown, or the room it has changed (the window turned, the sidebar
  // folded): the window is scaled to that room again, and what was written for the room it had is
  // written again.
  function page_resized() {
    fit();
    if (app.ui && app.ui.relayout) app.ui.relayout();
  }

  function start(mode, setup) {
    // What the lobby starts (lobby.js): '1' a battle against the computer from the lobby's
    // set-up (the team, the opponent's level); '2' online with its team, asked first where to
    // log in; '3' the replay window.  Each ends by telling the lobby: gone (the window is up),
    // back (none was opened) or failed (the battle could not be started).
    function open_window(info) {
      if (battle_finished()) {                // the window of a battle that is over makes way for this one
        app.ui.close();
        app.ui = null;
        app.client = null;
      }
      var client = new PBE.Client(mode === '1' ? 1 : 0);
      app.client = client;
      try {
        if (mode === '1') {
          // The team and the opponent come from the lobby: the game does not exist until now.
          app.ui = new PBE.ClientUI(client, 1, false, false);
          app.ui.apply_setup(setup);
        } else if (mode === '2') {
          app.ui = new PBE.ClientUI(client, 0, true, false);
          app.ui.go_online(setup.team, info);   // online the opponent is a person: there is no level to choose
        } else {
          app.ui = new PBE.ClientUI(client, 0, false, true);
        }
      } catch (error) {
        if (app.ui) app.ui.close();
        app.ui = null;
        app.client = null;
        app.lobby.failed(error);
        return;
      }
      app.ui.on_over = battle_over_told;         // the battle is over: the lobby lets its set-up be handed out again
      app.lobby.gone(mode === '3' ? 'replay' : 'battle');   // shows the window's page, and tells page_resized
    }
    if (mode === '2') {
      PBE.dialogs.login().then(function (login) {
        if (login === null) {                 // the login was cancelled: the lobby is as it was
          app.lobby.back();
          return;
        }
        open_window(login);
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
    // closing the tab is closing the window: the battle on the server is stopped with it
    root.addEventListener('beforeunload', function () {
      if (app.client) app.client.shutdown();
    });
    app.lobby = PBE.lobby.open({config: PBE.config, start: start, leave: leave_battle,
                                finished: battle_finished, resized: page_resized});
    fit();                                     // says which layout the screen gets, and tells the lobby
    show_lobby();
  }

  // The tables the page starts from: what it takes from this repository (the tiers and the
  // levels of the setup dialog, the colours and names of the wording), the move table of the
  // tooltips, and the presets for the browser of the setup dialog.
  root.Promise.all([PBE.api.config(), PBE.api.moves(), PBE.api.presets()]).then(function (loaded) {
    PBE.config = loaded[0];
    PBE.moves = loaded[1];
    PBE.presets = loaded[2];
    // what the client reads from lib/const.py: the names of the stats and of the weathers
    PBE.format.configure({upperStat: PBE.config.upper_stat, weatherNames: PBE.config.weather_names});
    install_font_sizes();
    page_ready();
  }, function (error) {
    // the lobby stays as the page has it, with nothing to start from: the status bar says why
    PBE.lobby.load_failed(error);
  });
})(typeof window !== 'undefined' ? window : globalThis);
