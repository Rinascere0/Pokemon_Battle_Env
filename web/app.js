/* Starting the page: the mode menu of run.py, then one battle window for the mode chosen,
   as run_client_1p, run_client_online and run_client_replay open one in main/client.py. */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;
  var doc = root.document;
  var app = PBE.app = {ui: null, client: null};

  function byId(id) {
    return doc.getElementById(id);
  }

  // The window is a fixed 1130x720, as the client's is, in the middle of the screen.  A screen
  // too small for it by a little (a small laptop, a tablet on its side) gets it scaled down to
  // fit.  A screen with much less room (a phone) gets another layout of the same widgets
  // (client.css, "A phone"): stacked when the screen is taller than it is wide, in two blocks
  // when it is wider.  fit() says which is on in <html data-layout>, so the style sheet and
  // the window (what it sizes to the room it has, ClientUI.relayout) cannot disagree.
  var DESKTOP_LEAST = [960, 560];           // the least screen that gets the desk's window

  function fit() {
    var wide = root.innerWidth, tall = root.innerHeight, html = doc.documentElement;
    var layout = wide >= DESKTOP_LEAST[0] && tall >= DESKTOP_LEAST[1] ? 'desktop' : wide >= 560 ? 'wide' : 'tall';
    if (html.getAttribute('data-layout') !== layout) {
      html.setAttribute('data-layout', layout);
      if (app.ui && app.ui.relayout) app.ui.relayout();
    }
    if (layout !== 'desktop') {                 // not scaled: laid out to the screen instead
      byId('window').style.transform = '';
      return;
    }
    var scale = Math.min(1, (wide - 16) / 1130, (tall - 16) / 720);
    byId('window').style.transform = scale < 1 ? 'scale(' + scale + ')' : '';
  }
  app.fit = fit;
  // whether the window is laid out for a phone (sized to the room it has), as fit() last said
  app.compact = function () {
    return doc.documentElement.getAttribute('data-layout') !== 'desktop';
  };

  function show_menu() {
    byId('stage').classList.add('hidden');
    byId('menu').classList.remove('hidden');
    doc.title = 'Pokémon Battle Env';
    app.ui = null;
    app.client = null;
  }

  function start(mode) {
    var client = new PBE.Client(mode === '1' ? 1 : 0);
    app.client = client;
    if (mode === '1') {
      // The window asks for the setup first (team, opponent) and then starts the battle
      // with what was chosen; the game does not exist until then.
      var ui = new PBE.ClientUI(client, 1, false, false);
      app.ui = ui;
      ui.ask_battle_setup().then(function (setup) {
        if (setup === null) {                 // the setup was cancelled and the window closed
          ui.close();
          show_menu();
          return;
        }
        ui.apply_setup(setup);
      });
    } else if (mode === '2') {
      app.ui = new PBE.ClientUI(client, 0, true, false);
    } else {
      app.ui = new PBE.ClientUI(client, 0, false, true);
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

  function menu_ready() {
    U.initTooltips(doc);
    root.addEventListener('resize', fit);
    // closing the tab is closing the window: the battle on the server is stopped with it
    root.addEventListener('beforeunload', function () {
      if (app.client) app.client.shutdown();
    });
    byId('menu').addEventListener('click', function (event) {
      var picked = event.target.closest ? event.target.closest('.mode') : null;
      if (picked && !picked.disabled) start(picked.getAttribute('data-mode'));
    });
    doc.addEventListener('keydown', function (event) {
      var typed = event.key;
      if (byId('menu').classList.contains('hidden') || '123'.indexOf(typed) < 0 ||
          event.ctrlKey || event.altKey || event.metaKey) {
        return;
      }
      start(typed);
    });
    if (PBE.config.game === null) {
      var online = byId('menu').querySelector('[data-mode="2"]');
      online.disabled = true;
      online.title = 'Online play is not running on this server.';
    }
    show_menu();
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
    menu_ready();
  }, function (error) {
    byId('menu').classList.remove('hidden');
    byId('menu-key').textContent = '';
    var prompt = byId('menu-key').parentNode;
    prompt.textContent = 'The server did not answer (' + error + '). Reload the page.';
  });
})(typeof window !== 'undefined' ? window : globalThis);
