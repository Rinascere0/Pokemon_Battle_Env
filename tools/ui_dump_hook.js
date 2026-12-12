/* The hook of tools/ui_dump.py for the page (web/): a window of the battle is opened over a client that stands in
   for PBE.Client and does nothing, and what it is told comes from a recorded stream (tools/equivalence.py ui
   --corpus).  The page itself never loads this file; the tool serves it at __ui_dump_hook.js because the page's
   Content Security Policy refuses inline scripts.

   The window is opened by the lobby's own start (web/app.js open_window), so that it stands on the page of the
   battle as a user's does: in a tab of its own, the one on show.  The start is taken hold of by the script the
   tool runs before the page's own (INIT below, given to the browser as an init script): it wraps PBE.lobby.open
   and keeps the ``start`` the app hands the lobby in window.__UI_DUMP_START.  Of the start only the opening of
   the window is wanted here: the client it makes is the stand-in, and what the window would ask of the client
   when it is opened (apply_setup, go_online) does nothing until the tool feeds the stream. */
(function () {
  'use strict';
  var PBE = window.PBE, U = PBE.util;
  var ACTION = PBE.const.ActionType;
  var H = window.__H = {};

  function FakeClient(myName) {
    this.ui = null;
    this.game = null;
    this.my_name = myName;
    this.sent = [];
    this._state = 'Unconnected';
    this.socket = {state: function () { return this._state; },
                   connected: {connect: function () {}}, errorOccurred: {connect: function () {}},
                   disconnected: {connect: function () {}}};
    this.signals = {new_message: new PBE.Signal(), status_updated: new PBE.Signal()};
  }
  // the wiring of net.js (Client.prototype.set_ui): what the window is told through the client's signals
  FakeClient.prototype.set_ui = PBE.Client.prototype.set_ui;
  FakeClient.prototype.my_player_name = function () { return this.my_name; };
  FakeClient.prototype.set_pending_team_choice = function () {};
  FakeClient.prototype.apply_team_choice_to_player = function () {};
  FakeClient.prototype.request_rematch_online = function () {};
  FakeClient.prototype.connect_to_server = function () {};
  FakeClient.prototype.disconnect_from_server = function () {};
  FakeClient.prototype.start_local_battle = function () {};
  FakeClient.prototype.request_surrender = function () {};
  // whether the seat watches the beats, and that a beat was shown (the battle animated): nothing is sent
  FakeClient.prototype.watch = function () {};
  FakeClient.prototype.presented = function () {};
  FakeClient.prototype.send_action = function (t, i) { this.sent.push([t, i]); };

  H.open = function (mode, myName) {
    var fake = new FakeClient(myName), RealClient = PBE.Client, proto = PBE.ClientUI.prototype;
    var dialogs = PBE.dialogs;
    var saved = {apply_setup: proto.apply_setup, go_online: proto.go_online, login: dialogs.login};
    function restore() {
      PBE.Client = RealClient;
      proto.apply_setup = saved.apply_setup;
      proto.go_online = saved.go_online;
      dialogs.login = saved.login;
    }
    if (typeof window.__UI_DUMP_START !== 'function') {
      throw new Error('the start of the lobby was not taken hold of: the init script did not run');
    }
    // the window is opened as the lobby opens it; what it asks of the client does nothing, and online the
    // login is answered at once (the answer comes in a promise: the stand-ins stay until it has)
    PBE.Client = function () { return fake; };
    proto.apply_setup = function () {};
    proto.go_online = function () {};
    dialogs.login = function () {
      return Promise.resolve({username: myName, password: 'ui-dump', host: '127.0.0.1', port: 1});
    };
    if (mode === 'online') {
      window.__UI_DUMP_START('2', {team: null});
      return new Promise(function (resolve) {
        window.setTimeout(function () { restore(); resolve(true); }, 0);
      });
    }
    window.__UI_DUMP_START('1', {team: null, ai_level: null});
    restore();
    return true;
  };

  // how fast a beat is played (the Speed button), for a dump that is to be made in less time
  H.speed = function (speed) {
    if (PBE.app.ui.fx) PBE.app.ui.fx.setSpeed(speed);
    return true;
  };

  // whether the window has shown all it was given: no HP bar is still moving, no beat is being played, no
  // replay is being saved, no picture is still to come
  H.idle = function () {
    var ui = PBE.app.ui;
    if (!ui) return true;
    if (ui._hp_anim_my !== null || ui._hp_anim_foe !== null) return false;
    if (ui.fx && ui.fx.playing !== null) return false;
    if (PBE.api.pending > 0) return false;
    var imgs = ui.root.querySelectorAll('img'), i, img;
    for (i = 0; i < imgs.length; i++) {
      img = imgs[i];
      if (img.getAttribute('src') && !img.complete) return false;
    }
    return true;
  };

  // a message of the game, through the client's signal, as net.js hands it to the window
  H.feed = function (msg) { PBE.app.client.signals.new_message.emit(msg); };
  H.status = function (text) { PBE.app.client.signals.status_updated.emit(text); };

  // what the buttons do with a click: the Mega or the Z button is pressed first (the other is not), as a
  // player presses it and then clicks a move; what cannot be pressed takes no press (_press_power)
  H.sent = function (type, item) {
    var ui = PBE.app.ui;
    if (type === ACTION.Mega && !ui.mega.classList.contains('on')) {
      ui._press_power(ui.mega, ui.z_move);
    } else if (type === ACTION.Z_Move && !ui.z_move.classList.contains('on')) {
      ui._press_power(ui.z_move, ui.mega);
    }
    ui.send_action(type, item);
    return true;
  };
  // the Forfeit button: the player says yes to the question
  H.forfeit = function () {
    var ui = PBE.app.ui, dialogs = PBE.dialogs, saved = dialogs.question;
    dialogs.question = function () { return Promise.resolve(true); };
    ui.on_surrender_clicked();
    dialogs.question = saved;
    return true;
  };
  // the Rematch button: a random team, accepted at once
  H.rematch = function () {
    var ui = PBE.app.ui, dialogs = PBE.dialogs, saved = dialogs.team_setup;
    dialogs.team_setup = function () {
      return Promise.resolve({team: {to_wire: function () { return 'RANDOM'; }, to_json: function () { return null; }},
                              ai_level: null});
    };
    ui.on_rematch_clicked();
    dialogs.team_setup = saved;
    return true;
  };
  // the line is lost: what the client's socket tells its window (net.js), then the window's own slot
  H.offline = function () {
    H.status('Disconnected from server!');
    PBE.app.ui.onDisconnect();
    return true;
  };
  H.actions = function () { return PBE.app.client.sent.slice(); };

  function rgbOf(color) {
    var m = color.match(/[\d.]+/g);
    return m ? m.slice(0, 3).join(',') : null;
  }
  // words as the desktop's dump gives the same rich text: on one line, no-break spaces as common ones, and
  // one space between two words however much room the tags leave there
  function words(text) {
    return text.split(/\s+/).filter(function (word) { return word; }).join(' ');
  }
  // where a control stands, when it is on show; null when it is hidden (its inline style may be empty then)
  function place(style, what) {
    return style[what] ? parseInt(style[what], 10) : null;
  }

  H.dump = function () {
    var ui = PBE.app.ui, fx = ui.fx, toggles = ui.byId('fx_toggles');
    function tip(e) { return e.getAttribute('data-tip') || ''; }
    function css(e) { return getComputedStyle(e); }
    function shown(e) { return !e.classList.contains('hidden'); }
    // on show in the window: the element is drawn -- neither it nor what it is in (the menu of the battle, a list
    // under its figure since 2026-12-12: shut, none of its buttons is on show) is hidden, and no rule of the
    // layout's hides it.  The desktop's dump reads ``not.isHidden()`` of buttons the window shows and hides by hand
    function drawn(e) { return e.getClientRects().length > 0; }
    var d = {};
    d.moves = ui.moves.map(function (m) {
      var look = m.classList.contains('chosen') ? 'chosen' : m.classList.contains('typed') ? 'typed' : 'idle';
      // the colour of the style sheet, as the desktop's dump reads it (a disabled button paints another one)
      var rgb = look === 'idle' ? '' : m.style.getPropertyValue('--rgb');
      return {text: m.textContent, enabled: !m.disabled, tip: tip(m), look: look + (rgb ? ':' + rgb : '')};
    });
    d.switch = ui.pkm_switch.map(function (s, i) {
      return {text: ui.slot_text[i].textContent, enabled: !s.disabled, tip: tip(s),
              color: rgbOf(s.style.color), bold: s.classList.contains('bold')};
    });
    function power(button) {
      var word = button.classList.contains('no-mark'), img = button.querySelector('img');
      return {checked: button.classList.contains('on'), enabled: !button.disabled, tip: tip(button),
              pic: word ? 'word:' + button.textContent : button._power_src.replace('assets/powers/', ''),
              loaded: word ? null : !!(img && img.complete && img.naturalWidth > 0)};
    }
    d.mega = power(ui.mega);
    d.z = power(ui.z_move);
    d.buttons = {};
    [['connect', ui.connect_button], ['surrender', ui.surrender_button], ['rematch', ui.rematch_button],
     ['replay', ui.replay_button]].forEach(function (pair) {
      d.buttons[pair[0]] = [pair[1].textContent, !pair[1].disabled, drawn(pair[1])];
    });
    if (fx) {
      d.icons = {animate: [fx.animLabel.classList.contains('on'), !fx.animLabel.disabled, shown(fx.animLabel)],
                 sound: [fx.soundLabel.classList.contains('on'), !fx.soundLabel.disabled, shown(fx.soundLabel)],
                 speed: [fx.speed, !fx.speedBox.disabled, shown(fx.speedBox), tip(fx.speedBox)]};
      d.icons.toggles = toggles ? shown(toggles) : false;
    } else {
      d.icons = null;
    }
    d.round = [ui.round_label.textContent, tip(ui.round_label)];
    var pl = ui.prompt_label;
    d.prompt = [words(pl.textContent), shown(pl), ui._prompt_pt];
    function side(pivot, img, cap, badges, track, bar, pct) {
      var src = img.getAttribute('src') || '', on = track.classList.contains('on'), visible = shown(badges);
      return {
        movie: src ? decodeURIComponent(src.split('/').pop()) : '',
        running: !!(src && img.complete && img.naturalWidth > 0),
        tip: tip(pivot),
        // the name tag is in two parts: the name at its left (.cap-name), the gender and the level at its right
        caption: [words((cap.querySelector('.cap-name') || cap).textContent),
                  words((cap.querySelector('.cap-rest') || {textContent: ''}).textContent), tip(cap)],
        // where the row of badges stands and how wide it is: only while it is on show
        badges: [visible, words(badges.textContent), tip(badges),
                 visible ? place(badges.style, 'left') : null, visible ? place(badges.style, 'width') : null],
        track: on,
        // the bar's width in the window's own pixels (not the page's, which may scale the window)
        hp_w: on ? bar.offsetWidth : (bar.style.width ? parseInt(bar.style.width, 10) : 150),
        hp_rgb: on ? rgbOf(css(bar).backgroundColor) : null,
        pct: pct.textContent,
      };
    }
    d.my = side(ui.myPivot, ui.myPivotImg, ui.myPivotCaption, ui.myPivotBadges, ui.myPivotMaxHP, ui.myPivotHP, ui.myPivotPct);
    d.foe = side(ui.foePivot, ui.foePivotImg, ui.foePivotCaption, ui.foePivotBadges, ui.foePivotMaxHP, ui.foePivotHP, ui.foePivotPct);
    d.cond = [ui.cond_field, ui.cond_my, ui.cond_foe].map(function (r) {
      return [words(r.textContent), tip(r)];
    });
    d.log = ui.log_text().replace(/\[Status\] Replay saved: .*/g, '[Status] Replay saved: <path>');
    d.snapshots = ui._replay_snapshots.length;
    d.replay_index = ui._replay_index;
    d.replay_active = ui._replay_active;
    d.flags = [ui._battle_started, ui._battle_over, ui._battle_aborted, ui._replay_active, ui._replay_done,
               ui.action_required === undefined ? null : ui.action_required];
    return d;
  };
})();
