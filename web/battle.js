/* The battle window: a port of Client_UI in main/client_ui.py.  The names are the same
   (flush_ui, _replay_step, myPivotHP, ...) so that the two can be read side by side.
   The wording is in format.js, the line to the engine in net.js (the "client", as in the
   desktop client), the dialogs in dialogs.js.

   The window is a page of the lobby (index.html: #stage is the third page of .lb-pages; lobby.js
   show_page('battle'), app.js fit() scales it where the page is smaller than 1130 x 720).  Several
   may be on at once, each in a tab of its own over that page (app.js): the first is built in the
   page's own #window, the next in a copy of it with the same ids -- so a window looks its elements
   up in its own element alone (``byId``), and client.css places a copy's widgets as the page's.  The
   menu of the battle is a panel outside the window's left edge, always on show on a desk (init_ui). */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util, F = PBE.format;
  var SIGNAL = {Wait: 0, Move: 1, Switch: 2, End: 3, Switch_in_turn: 4};   // lib.const.Signal
  var ACTION = {Common: 0, Mega: 1, Z_Move: 2, Switch: 3, Pass: 4};       // lib.const.ActionType
  PBE.const = {Signal: SIGNAL, ActionType: ACTION};

  function byId(id) {
    return root.document.getElementById(id);
  }

  function clamp01(x) {
    return Math.max(0, Math.min(1, x));
  }

  // Python's list[i]: a negative index counts from the end
  function py_at(list, i) {
    return list[i < 0 ? list.length + i : i];
  }

  // the figure under a move's name: pp/maxpp; where the state holds none, what the client prints
  function pp_of(move, move_info, key) {
    if (move[key] === undefined) return move_info ? U.pyStr(null) : '';
    return U.pyStr(move[key]);
  }

  // QVariantAnimation(350 ms, OutCubic) of one HP bar
  function HpAnimation(start, target, apply, finished) {
    this.value = start;
    this.stopped = false;
    var self = this, begun = null;
    function step(now) {
      if (self.stopped) return;
      if (begun === null) begun = now;
      var t = Math.min(1, (now - begun) / 350);
      self.value = start + (target - start) * (1 - Math.pow(1 - t, 3));
      apply(self.value);
      if (t < 1) {
        self.handle = root.requestAnimationFrame(step);
      } else {
        self.stopped = true;
        finished();
      }
    }
    if (root.document.hidden) {             // no frame is drawn in a hidden tab: land at once
      this.value = target;
      this.stopped = true;
      apply(target);
      this.handle = root.setTimeout(finished, 0);   // later: the caller notes the animation first
      this.landed = true;
      return;
    }
    this.handle = root.requestAnimationFrame(step);
  }
  HpAnimation.prototype.stop = function () {
    this.stopped = true;
    if (this.handle !== undefined) {
      if (this.landed) root.clearTimeout(this.handle);
      else root.cancelAnimationFrame(this.handle);
      this.handle = undefined;
    }
  };

  // ---- the thumbnails: the first frame of a sprite (U.firstFrame), stretched to 45x45 as Qt
  // stretches it ----

  function drawThumb(canvas, url, faint) {
    var key = url + (faint ? '#faint' : '');
    if (canvas._drawn === key) return;       // the client decodes again on every update: same picture
    canvas._drawn = key;
    var ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    U.firstFrame(url).then(function (bitmap) {
      if (canvas._drawn !== key || !bitmap) return;
      ctx.globalAlpha = faint ? 75 / 255 : 1;   // get_faint_pkm_mini(opacity=75)
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      ctx.globalAlpha = 1;
    });
  }

  // ---- the window -----------------------------------------------------------------------

  // ``el``: the element the window is built in -- the page's own #window, or a copy of it app.js made for a
  // window opened while another is on (null: the page's own)
  function ClientUI(client, uid, online, replay_only, el) {
    this.uid = uid === undefined ? 1 : uid;
    this.online = !!online;
    this.replay_only = !!replay_only;
    this.el = el || null;

    this.z_mask = [false, false, false, false];
    this.move_mask = [false, false, false, false];
    this._move_colors = [null, null, null, null];   // type colour of each move button as last shown
    this.compact = false;                           // laid out for a phone, not as the client's fixed window
    this._slot_lines = [];                          // what each switch slot was last given, to size again
    this._badge_of = {my: null, foe: null};         // the Pokémon whose badges are shown (to place them again)
    this._caption_of = {my: null, foe: null};       // and whose name tags

    this._replay_snapshots = [];
    this._replay_auto_saved = false;
    this._replay_active = false;
    this._replay_index = 0;
    this._replay_timer = null;
    this._battle_started = false;
    this._battle_over = false;
    this._battle_aborted = false;     // the engine signalled End without a loser
    this._last_loser = null;
    this._last_round = null;
    this._replay_done = false;        // a replay just ended; live state resumes on its next update

    this.action_required = false;
    this.client = client;
    this.moves_table = PBE.moves;     // data/moves.py, by key (see format.moveKey)
    this.fx = PBE.config.fx && PBE.fx ? new PBE.fx.Player(this) : null;   // the animations (web/fx.js)
    this.init_ui();
    this.client.set_ui(this);
    if (this.fx) this.fx.bind();
  }

  ClientUI.prototype.on_surrender_clicked = function () {
    var self = this;
    if (this.replay_only) return;
    PBE.dialogs.question('Surrender', 'Are you sure you want to surrender? The battle will end ' +
                         'immediately and the log will record your surrender.').then(function (yes) {
      if (yes) self.client.request_surrender();
    });
  };

  ClientUI.prototype.on_rematch_clicked = function () {
    var self = this;
    if (this.replay_only) return;
    this.rematch_button.disabled = true;
    this.replay_button.disabled = true;
    if (this.fx) this.fx.arm();                     // the next battle: animated or not, as the box says
    PBE.dialogs.team_setup({choose_opponent: !this.online}).then(function (setup) {
      if (setup === null || setup.team === null) {
        self._after_setup_dialog();
        return;
      }
      // Clear the finished battle before the new one starts, otherwise the old
      // log/snapshots linger and the next replay concatenates two battles.
      self.log_clear();
      self.flush_ui();
      if (self.online) {
        self.client.set_pending_team_choice(setup.team);
        self.client.request_rematch_online();
      } else {
        self.client.start_local_battle(setup.team, setup.ai_level, true);
      }
    });
  };

  ClientUI.prototype._after_setup_dialog = function () {
    // Put back what Rematch disabled while the setup dialog was open.
    this.rematch_button.disabled = false;
    this.replay_button.disabled = this._replay_snapshots.length === 0;
  };

  ClientUI.prototype._stop_replay_timer = function () {
    if (this._replay_timer !== null) {
      root.clearTimeout(this._replay_timer);
      this._replay_timer = null;
    }
  };

  ClientUI.prototype._cancel_replay = function () {
    this._stop_replay_timer();
    if (this.fx) this.fx.interrupt(true);          // the beat of the replay is not gone on with (web/fx.js)
    this._replay_active = false;
    this.replay_button.textContent = 'Replay';
  };

  ClientUI.prototype._apply_replay_playback_lock = function () {
    // During replay, force-disable all battle inputs (update() re-enables them by state).
    this.disable_buttons();
    this.surrender_button.disabled = true;
    this.rematch_button.disabled = true;
    this.replay_button.disabled = false;
    this.replay_button.textContent = 'Stop';
  };

  ClientUI.prototype._replay_user_stop = function () {
    this._stop_replay_timer();
    if (this.fx) this.fx.interrupt(true);          // stopped: not gone on with
    this._replay_active = false;
    this.replay_button.textContent = 'Replay';
    this._rebuild_battle_log_from_snapshots();
    this._replay_done = true;
    this.lock_ui_game_over();
    this._refresh_prompt();
  };

  ClientUI.prototype._reset_battle_field_state = function () {
    var i;
    for (i = 0; i < this.moves.length; i++) {
      this.moves[i].textContent = '';
      this.moves[i].disabled = true;
      this._style_move(this.moves[i], 'idle', null);
    }
    for (i = 0; i < this.pkm_switch.length; i++) {
      this.pkm_switch[i].disabled = true;
      this.pkm_switch[i].classList.remove('bold');
      this.slot_text[i].textContent = '';
      this._slot_lines[i] = null;
      this.slot_icon[i].removeAttribute('src');
      this._style_slot(this.pkm_switch[i], '145,153,161');
    }
    for (i = 0; i < this.mypkm_mini.length; i++) this.clear_thumb(this.mypkm_mini[i]);
    for (i = 0; i < this.foepkm_mini.length; i++) this.clear_thumb(this.foepkm_mini[i]);

    this._set_power(this.z_move, false, false);
    this._set_power(this.mega, false, false);
    this._power_stone(this.mega, null);       // nothing is on the field: the powers carry their own marks
    this._power_stone(this.z_move, null);

    this.round_label.textContent = '';
    U.setTip(this.round_label, '');
    this._set_pivot_badges(this.myPivotBadges, null);
    this._set_pivot_badges(this.foePivotBadges, null);
    this._set_tokens_label(this.cond_field, [], F.COND_EMPTY_HTML, false);
    this._set_tokens_label(this.cond_my, [], F.COND_EMPTY_HTML, false);
    this._set_tokens_label(this.cond_foe, [], F.COND_EMPTY_HTML, false);
    this.prompt_label.textContent = '';
    this.prompt_label.classList.add('hidden');
    this._set_movie(this.myPivot, this.myPivotImg, '');
    this._set_movie(this.foePivot, this.foePivotImg, '');

    this._clear_side('my');
    this._clear_side('foe');

    this._stop_hp_anim('my');
    this._stop_hp_anim('foe');
    this._prev_my_field_key = null;
    this._prev_my_field_alive = false;
    this._prev_foe_field_key = null;
    this._prev_foe_field_alive = false;
    this._my_ko_cleared = true;
    this._foe_ko_cleared = true;
    this._last_my_hp_field_key = null;
    this._last_foe_hp_field_key = null;
    this._my_hp_display_perc = 1.0;
    this._foe_hp_display_perc = 1.0;
  };

  ClientUI.prototype.on_replay_clicked = function () {
    if (this._replay_active) {
      this._replay_user_stop();
      return;
    }
    if (!this._replay_snapshots.length) return;
    this._begin_replay();
  };

  ClientUI.prototype._begin_replay = function () {
    this._cancel_replay();
    if (!this._replay_snapshots.length) return;
    this._replay_active = true;
    this._replay_done = false;
    this.replay_button.textContent = 'Stop';
    this.replay_button.disabled = false;
    this.rematch_button.disabled = true;
    this._reset_battle_field_state();
    this._replay_index = 0;
    this.log_clear();
    this._replay_step();
  };

  ClientUI.prototype._rebuild_battle_log_from_snapshots = function () {
    this.log_clear();
    for (var i = 0; i < this._replay_snapshots.length; i++) {
      var line = this._replay_snapshots[i].log;
      if (line) this._append_battle_log_line(line);
    }
    this.log_scroll_end();
  };

  ClientUI.prototype._replay_step = function () {
    var self = this;
    if (this._replay_index >= this._replay_snapshots.length) {
      this._replay_finish();
      return;
    }
    var snap = this._replay_snapshots[this._replay_index];
    this._replay_index += 1;
    // a beat of a replay saved with animations is played as it was (web/fx.js); then on to the next
    if (this.fx && this.fx.replay(snap, function () { self._replay_after(); })) return;
    if (snap.log) {
      this._append_battle_log_line(snap.log);
      this.log_scroll_end();
    }
    this.update(snap.state, snap.action_required);
    this._replay_after();
  };

  ClientUI.prototype._replay_after = function () {
    var self = this;
    if (this._replay_index < this._replay_snapshots.length) {
      this._replay_timer = root.setTimeout(function () {
        self._replay_timer = null;
        self._replay_step();
      }, 450);
    } else {
      this._replay_finish();
    }
  };

  ClientUI.prototype._replay_finish = function () {
    this._replay_active = false;
    this._stop_replay_timer();
    this.replay_button.textContent = 'Replay';
    this._replay_done = true;
    this.lock_ui_game_over();
    this._refresh_prompt();
  };

  ClientUI.prototype.toggle_connection = function () {
    var self = this;
    if (this.replay_only) return;
    if (this.client.socket.state() !== 'Connected') {
      PBE.dialogs.login().then(function (info) {
        if (info === null) return;
        // online the opponent is a person: there is no level to choose
        return PBE.dialogs.team_setup({choose_opponent: false}).then(function (setup) {
          if (setup === null || setup.team === null) return;
          self.go_online(setup.team, info);
        });
      });
    } else {
      this.client.disconnect_from_server();
      this.connect_button.textContent = 'Connect';
    }
  };

  ClientUI.prototype.go_online = function (team, info) {
    // Connect to the game server with a team set up elsewhere (the window's Connect asks for
    // it; the lobby, app.js, brings its own) and a login of {host, port, username, password}.
    this.client.set_pending_team_choice(team);
    this.client.connect_to_server(info.host, info.port, info.username, info.password);
    // the connection is asynchronous: show a pending state until it opens or fails
    this.connect_button.textContent = 'Connecting...';
    this.connect_button.disabled = true;
  };

  ClientUI.prototype._on_socket_connected = function () {
    this.connect_button.disabled = false;
    this.connect_button.textContent = 'Disconnect';
  };

  ClientUI.prototype._on_socket_error = function () {
    this.connect_button.disabled = false;
    this.connect_button.textContent = 'Connect';
  };

  ClientUI.prototype.disable_buttons = function () {
    var i;
    for (i = 0; i < this.moves.length; i++) this.moves[i].disabled = true;
    for (i = 0; i < this.pkm_switch.length; i++) this.pkm_switch[i].disabled = true;
    this._set_power(this.z_move, false, false);
    this._set_power(this.mega, false, false);
  };

  ClientUI.prototype.lock_ui_game_over = function () {
    // Disable all battle actions including Surrender (normal win, loss, or surrender).
    this.disable_buttons();
    this.surrender_button.disabled = true;
    this.rematch_button.disabled = this.replay_only;
    this.replay_button.disabled = this._replay_snapshots.length === 0;
  };

  ClientUI.prototype._save_replay_autosave = function () {
    var self = this;
    if (!this._replay_snapshots.length) return;
    PBE.api.save_replay(this._replay_snapshots).then(function (result) {
      if (result.ok) self.update_status('Replay saved: ' + result.path);
      else PBE.dialogs.warning('Save replay', 'Could not save replay:\n' + result.error);
    });
  };

  // A file of a replay opened from the lobby's row of the replay (app.js start: the file is read there, by
  // the server).  It takes the place of what this window shows and plays from its start: a window of a
  // replay is opened for it, or has one on already.  The menu has no Load (2026-12-07): the row is the way
  // to a file, and a window of a replay has no menu.
  ClientUI.prototype.open_replay = function (file_name, snapshots) {
    this._cancel_replay();
    this._replay_snapshots = root.JSON.parse(root.JSON.stringify(snapshots));
    this._replay_auto_saved = true;
    this._rebuild_battle_log_from_snapshots();
    this.lock_ui_game_over();
    this.update_status('Replay: ' + file_name);
    this._begin_replay();
  };

  ClientUI.prototype.flush_ui = function () {
    this._cancel_replay();
    this._replay_snapshots = [];
    this._replay_auto_saved = false;
    this._battle_started = false;
    this._battle_over = false;
    this._battle_aborted = false;
    this._last_loser = null;
    this._replay_done = false;
    this.action_required = null;       // the next battle has not asked for anything yet
    this._reset_battle_field_state();
    this.surrender_button.disabled = this.replay_only;
    this.rematch_button.disabled = true;
    this.replay_button.disabled = true;
    this._refresh_prompt();
  };

  ClientUI.prototype.onDisconnect = function () {
    this.flush_ui();
    this.connect_button.disabled = false;
    this.connect_button.textContent = 'Connect';
  };

  ClientUI.prototype._shutdown_battle_environment = function () {
    if (this._shutdown_battle_environment_done) return;
    this._shutdown_battle_environment_done = true;
    var c = this.client;
    if (c === null || c === undefined) return;
    try {
      c.shutdown();                 // disconnect, and stop the local battle
    } catch (e) { /* nothing of this may keep the window from closing */ }
  };

  ClientUI.prototype.close = function () {
    if (this.fx) this.fx.unbind();                // the animations stop with the window (web/fx.js)
    this._shutdown_battle_environment();
  };

  // the sprite of one side of the field: pkm/<name>.gif, the player's own from pkm/back/
  ClientUI.prototype.change_movie = function (back, name) {
    var file_name = name.replace(/ /g, '-').toLowerCase() + '.gif';
    this._set_movie(back ? this.myPivot : this.foePivot, back ? this.myPivotImg : this.foePivotImg,
                    file_name);
  };

  ClientUI.prototype._set_movie = function (label, img, file_name) {
    if (label._movie === file_name) return;    // the same file: the movie goes on playing
    label._movie = file_name;
    if (!file_name) img.removeAttribute('src');
    else img.setAttribute('src', 'assets/pkm/' + (img === this.myPivotImg ? 'back/' : '') +
                          root.encodeURIComponent(file_name));
    if (this.fx) this.fx.sprite(img === this.myPivotImg ? 'my' : 'foe', file_name);   // the canvas shows it too
  };

  ClientUI.prototype.update_messages = function (message) {
    if (typeof message === 'string') {
      // a line the server signals with '~' is not a game state: it goes into the log as it is
      if (message.charAt(0) === '~') this.add_log(message.slice(1));
      return;
    }
    this.add_log(message);
  };

  ClientUI.prototype.update_status = function (status) {
    this.log_append('[Status] ' + status);
  };

  // ---- building the window: init_ui() ---------------------------------------------------

  ClientUI.prototype.init_ui = function () {
    var self = this, i;
    this.root = this.el || byId('window');
    root.document.title = 'Pokémon Battle Env';   // a window being built is the one on show (app.js show_window sets it again)
    // the lobby shows the window's page when it is told that the window is up (app.js: lobby.gone())

    // the menu of the battle: a panel outside the window's left edge, always on show on a desk (client.css
    // .menu-panel); on a phone its buttons are a row of their own.  There is nothing to open or close: the
    // buttons are reached by the pointer and by the keyboard as they are
    this.connect_button = this.byId('connect_button');
    this.connect_button.onclick = function () { self.toggle_connection(); };
    this.connect_button.classList.toggle('hidden', !this.online);   // setVisible(self.online)

    this.surrender_button = this.byId('surrender_button');
    this.surrender_button.onclick = function () { self.on_surrender_clicked(); };
    this.rematch_button = this.byId('rematch_button');
    this.rematch_button.onclick = function () { self.on_rematch_clicked(); };
    this.replay_button = this.byId('replay_button');
    this.replay_button.onclick = function () { self.on_replay_clicked(); };
    // the menu is a battle's: Forfeit, Rematch, Replay (Connect online).  A window of a replay has none
    // (the lobby's row of the replay asks for the file: app.js start, open_replay here)
    this.battle_menu = this.byId('battle_menu');
    this.battle_menu.classList.toggle('hidden', this.replay_only);

    this.log = this.byId('log_view');            // the paragraphs; #log is the frame around it
    this.log_clear();

    this.cond_field = this.byId('cond_field');
    this.cond_my = this.byId('cond_my');
    this.cond_foe = this.byId('cond_foe');

    this.myPivot = this.byId('myPivot');
    this.myPivotImg = this.myPivot.querySelector('img');
    this.myPivotCaption = this.byId('myPivotCaption');
    this.myPivotBadges = this.byId('myPivotBadges');
    this.myPivotMaxHP = this.byId('myPivotMaxHP');
    this.myPivotHP = this.byId('myPivotHP');
    this.myPivotPct = this.byId('myPivotPct');
    this.myPivotBadges._anchor_x = 72;
    this.myPivotBadges._max_w = 250;
    this.myPivotBadges._right_limit = null;

    this.foePivot = this.byId('foePivot');
    this.foePivotImg = this.foePivot.querySelector('img');
    this.foePivotCaption = this.byId('foePivotCaption');
    this.foePivotBadges = this.byId('foePivotBadges');
    this.foePivotMaxHP = this.byId('foePivotMaxHP');
    this.foePivotHP = this.byId('foePivotHP');
    this.foePivotPct = this.byId('foePivotPct');
    // starts above the name; if wider than the room to the right of it, grows left instead, so that it
    // never comes nearer than 6px to the three buttons of the animations, and never covers the round
    // badge (_anchors)
    this.foePivotBadges._anchor_x = 350;
    this.foePivotBadges._max_w = 182;
    this.foePivotBadges._right_limit = 458;

    this.round_label = this.byId('round_label');
    this.prompt_label = this.byId('prompt_label');

    this.mypkm_mini = [];
    this.foepkm_mini = [];
    for (i = 0; i < 6; i++) {
      this.mypkm_mini.push(this.byId('mypkm_mini_' + i));
      this.foepkm_mini.push(this.byId('foepkm_mini_' + i));
    }

    this.moves = [this.byId('move_0'), this.byId('move_1'), this.byId('move_2'), this.byId('move_3')];
    for (i = 0; i < 4; i++) {
      this.moves[i].onclick = this._move_click(i);
      this._style_move(this.moves[i], 'idle', null);
    }

    // Mega and Z-Move are two upright buttons in a column beside the moves: one press chooses the power
    // the move clicked next is given.  Each holds the mark of its power and no word: the picture of the
    // stone the Pokémon on the field holds where the assets carry one (_power_stone), else the assets'
    // powers/mega.png and z.png; where the assets are not, the button says its name.  The name is the
    // button's label, the name and the state its tooltip (_set_power).
    this.mega = this.byId('mega');
    this.z_move = this.byId('z_move');
    this._power_mark(this.mega, 'mega.png', 'Mega', 'Mega Evolution',
                     ': press, then click the move that is to use it.');
    this._power_mark(this.z_move, 'z.png', 'Z-Move', 'Z-Move',
                     ': press, then click a move that can become a Z move.');
    this.mega.onclick = function () { self._press_power(self.mega, self.z_move); };
    this.z_move.onclick = function () { self._press_power(self.z_move, self.mega); };

    this.pkm_switch = [];
    this.slot_icon = [];
    this.slot_text = [];
    for (i = 0; i < 6; i++) {
      var button = this.byId('pkm_switch_' + i);
      this.pkm_switch.push(button);
      this.slot_icon.push(button.querySelector('img'));
      this.slot_text.push(button.querySelector('.txt'));
      button.onclick = this._switch_click(i);
    }
    // the label at the left of the slots, in the column of the powers: a Poké Ball (setup.js icon `pokeball`)
    // and no word -- it says what the row is; its tooltip names it
    this.switch_label = this.byId('switch_label');
    this.switch_label.innerHTML = PBE.setup.icon('pokeball', 'currentColor', 32);
    U.setTip(this.switch_label, 'Switch');

    this._hp_anim_my = null;
    this._hp_anim_foe = null;
    this._prev_my_field_key = null;
    this._prev_my_field_alive = false;
    this._prev_foe_field_key = null;
    this._prev_foe_field_alive = false;
    this._my_ko_cleared = true;
    this._foe_ko_cleared = true;
    this._last_my_hp_field_key = null;
    this._last_foe_hp_field_key = null;
    this._my_hp_display_perc = 1.0;
    this._foe_hp_display_perc = 1.0;
    this._set_pivot_badges(this.myPivotBadges, null);
    this._set_pivot_badges(this.foePivotBadges, null);
    this._apply_field_caption_label(this.myPivotCaption, null);
    this._apply_field_caption_label(this.foePivotCaption, null);
    this._set_tokens_label(this.cond_field, [], F.COND_EMPTY_HTML, false);
    this._set_tokens_label(this.cond_my, [], F.COND_EMPTY_HTML, false);
    this._set_tokens_label(this.cond_foe, [], F.COND_EMPTY_HTML, false);

    this.disable_buttons();
    if (this.replay_only) {
      root.document.title = 'Pokémon Battle Env — Replay';
      this.surrender_button.disabled = true;
      this.rematch_button.disabled = true;
      this.replay_button.disabled = true;         // until a file is opened in it (open_replay)
    }
    if (!PBE.config.assets) {
      this.log_append('[Status] Art assets not found (resource/assets). ' +
                      'Run: git submodule update --init resource/assets');
    }
    this.compact = !!(PBE.app && PBE.app.compact && PBE.app.compact());
  };

  // An element of this window by its id (init_ui; the player of the animations for its three buttons and
  // its canvas): looked up in the window's own element.  The page's #window holds the first window's, a
  // copy of it (app.js: a window opened while another is on) the next one's -- the same ids in each.
  ClientUI.prototype.byId = function (id) {
    return this.root.querySelector('[id="' + id + '"]');
  };

  // whether the window waits for the user -- a move or a switch is asked for: while another window is on
  // show, the tab of this one leads its name with a dot (app.js; ui/lobby.py WAITING)
  ClientUI.prototype.waits = function () {
    var asked = this.action_required;
    return !this.replay_only && (asked === SIGNAL.Move || asked === SIGNAL.Switch || asked === SIGNAL.Switch_in_turn);
  };

  ClientUI.prototype._move_click = function (item) {
    var self = this;
    return function () { self.send_action(self.gen_action_type(), item); };
  };

  ClientUI.prototype._switch_click = function (item) {
    var self = this;
    return function () { self.send_action(ACTION.Switch, item); };
  };

  ClientUI.prototype.apply_setup = function (setup) {
    // Start the local battle that was set up: the player's team and the opponent's level.
    if (this.fx) this.fx.arm();                     // says first whether the page animates (web/fx.js)
    this.client.start_local_battle(setup.team, setup.ai_level);
  };

  ClientUI.prototype._update_conditions = function (state) {
    state = state || {};
    var env = state.env || {};
    var pkms = (state.my_team || {}).pkms || [];
    var my_pid = pkms.length ? pkms[0].belong : 0;
    var sides = env.sidecond || [];
    var slots = env.slotcond || [];
    if (!(typeof my_pid === 'number' && my_pid >= 0 && my_pid < sides.length)) {
      my_pid = 0;
    }
    var foe_pid = 1 - my_pid;
    this._set_tokens_label(this.cond_field, F.fieldTokens(env), F.COND_EMPTY_HTML, false);
    this._set_tokens_label(this.cond_my,
      F.sideTokens(my_pid < sides.length ? sides[my_pid] : {}, my_pid < slots.length ? slots[my_pid] : null),
      F.COND_EMPTY_HTML, false);
    this._set_tokens_label(this.cond_foe,
      F.sideTokens(foe_pid < sides.length ? sides[foe_pid] : {}, foe_pid < slots.length ? slots[foe_pid] : null),
      F.COND_EMPTY_HTML, false);
  };

  ClientUI.prototype._prompt_phase = function () {
    // Which turn-prompt wording fits the UI right now.
    if (this._replay_active) return 'replay';
    if (this._replay_done) return 'replay_done';
    if (this._battle_over) {
      var loser = this._last_loser, mine = this.client.my_player_name();
      if (loser === null || loser === undefined || !mine) return 'over';
      return loser === mine ? 'lost' : 'won';
    }
    if (this._battle_aborted) return 'ended';
    if (this.action_required === SIGNAL.Move) return 'move';
    if (this.action_required === SIGNAL.Switch || this.action_required === SIGNAL.Switch_in_turn) return 'switch';
    if (this._battle_started) return 'waiting';
    return this.online ? 'matchmaking' : 'idle';
  };

  ClientUI.prototype._refresh_prompt = function () {
    var p = F.turnPrompt(this._prompt_phase(), this.online, this._last_round);
    this.prompt_label.textContent = p.text;
    this.prompt_label.classList.toggle('hidden', !p.text);
    // Fonts differ between machines (the Windows one is narrow, a fallback may not be):
    // step the size down until the wording fits, rather than clipping it.
    var look = F.promptLook(p.kind);
    this.prompt_label.style.color = look[0];
    this.prompt_label.style.borderColor = look[1];
    this.prompt_label.style.backgroundColor = look[2];
    // The label is 270 wide.  Laid out for a phone it is as wide as its row and starts at nine
    // points: that row it measures itself (while it is shown; hidden it has no width).
    var pt = this.compact ? 9 : 10;
    var room = this.compact && !this.prompt_label.classList.contains('hidden') ? this.prompt_label.offsetWidth : 270;
    while (true) {
      this.prompt_label.style.fontSize = U.ptPx(pt) + 'px';
      if (U.measure(p.text, U.fontOf(this.prompt_label)) + 22 <= room || pt <= 7) break;
      pt -= 0.5;
    }
    this._prompt_pt = pt;
  };

  // fit() laid the window out another way, or the screen turned: what was written for the room
  // it had is written again for the room it has.  The states are not looked at again for it.
  ClientUI.prototype.relayout = function () {
    var self = this, i;
    this.compact = !!(PBE.app && PBE.app.compact && PBE.app.compact());
    for (i = 0; i < this.pkm_switch.length; i++) {
      if (this._slot_lines[i]) this._set_switch_slot_text(this.pkm_switch[i], this._slot_lines[i][0], this._slot_lines[i][1]);
    }
    this._apply_field_caption_label(this.myPivotCaption, this._caption_of.my);
    this._apply_field_caption_label(this.foePivotCaption, this._caption_of.foe);
    this._anchors();
    this._set_pivot_badges(this.myPivotBadges, this._badge_of.my);
    this._set_pivot_badges(this.foePivotBadges, this._badge_of.foe);
    this._refresh_prompt();
    if (this.fx) this.fx.layout();                  // where the animations stand (web/fx.js)
    // the bars are so many pixels of a track whose width may have changed
    ['my', 'foe'].forEach(function (side) {
      var shown = side === 'my' ? self._prev_my_field_key : self._prev_foe_field_key;
      var running = side === 'my' ? self._hp_anim_my : self._hp_anim_foe;
      if (shown !== null && running === null) self._stop_hp_anim(side, true);
    });
  };

  // Where the badges of a Pokémon on the field start and how wide they may grow: at the name's edge.
  // The player's start where all its plates do, at the round badge's left edge (72) in both layouts, and
  // a long row grows to the right of that (250 beside the Pokémon where the animations are off, 150 over
  // it while they are on: web/fx.js Player._plates).  The foe's start at its name tag's edge (354 over
  // the Pokémon, 350 beside it), and a row wider than the room there is to the right of it grows left
  // instead, so that it never passes 458: the three buttons of the animations stand at 464, at the
  // top right of the field (client.css).  Beside the Pokémon such a row is at most 182 wide (the room
  // between the round badge, which ends at 272, and those buttons): it never covers the round badge.
  ClientUI.prototype._anchors = function () {
    var fx = !!(this.fx && this.fx.on);
    this.myPivotBadges._anchor_x = 72;
    this.myPivotBadges._max_w = fx ? 150 : 250;
    this.myPivotBadges._right_limit = fx ? 222 : null;
    this.foePivotBadges._anchor_x = fx ? 354 : 350;
    this.foePivotBadges._max_w = fx ? 150 : 182;
    this.foePivotBadges._right_limit = 458;
  };

  // ---- the HP bars ----------------------------------------------------------------------

  ClientUI.prototype._hp_zone_rgb = F.hpZoneRgb;

  ClientUI.prototype._hp_apply_bar = function (side, track, bar, hp_perc, rgb, update_pct_label) {
    bar.classList.remove('hidden');
    // the track is 150 wide, as the client's is; laid out for a phone it is as wide as its column
    var w = clamp01(hp_perc) * track.offsetWidth;
    bar.style.backgroundColor = 'rgba(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ',220)';
    bar.style.width = U.pyRoundInt(w) + 'px';
    if (!update_pct_label) return;
    var pct = side === 'my' ? this.myPivotPct : this.foePivotPct;
    if (hp_perc > 0) {
      pct.textContent = U.pyRoundStr(hp_perc * 100, 2) + '%';
    } else {
      pct.textContent = '';
    }
  };

  ClientUI.prototype._hp_side = function (side) {
    return side === 'my'
      ? {track: this.myPivotMaxHP, bar: this.myPivotHP}
      : {track: this.foePivotMaxHP, bar: this.foePivotHP};
  };

  // Stops a running HP animation.  With flush=true the display percentage is synced from
  // the animation's current frame and the % label updated, so each interrupted tween still
  // gets a label "finish" before the next one.
  ClientUI.prototype._stop_hp_anim = function (side, flush) {
    var disp_attr = side === 'my' ? '_my_hp_display_perc' : '_foe_hp_display_perc';
    var anim_attr = side === 'my' ? '_hp_anim_my' : '_hp_anim_foe';
    var anim = this[anim_attr];
    if (anim !== null) {
      if (!anim.stopped) this[disp_attr] = clamp01(anim.value);
      anim.stop();
      this[anim_attr] = null;
    }
    if (flush) {
      var p = clamp01(this[disp_attr]);
      var parts = this._hp_side(side);
      this._hp_apply_bar(side, parts.track, parts.bar, p, this._hp_zone_rgb(p), true);
    }
  };

  ClientUI.prototype._finish_my_ko_hp_anim = function () {
    this._stop_hp_anim('my');
    this._my_hp_display_perc = 0.0;
    this.change_movie(true, 'none');
    this._clear_side('my');
    this._my_ko_cleared = true;
  };

  ClientUI.prototype._finish_foe_ko_hp_anim = function () {
    this._stop_hp_anim('foe');
    this._foe_hp_display_perc = 0.0;
    this.change_movie(false, 'none');
    this._clear_side('foe');
    this._foe_ko_cleared = true;
  };

  // what is shown where no Pokémon stands: no name, no badges, no bar, no percentage
  ClientUI.prototype._clear_side = function (side) {
    var my = side === 'my';
    this._set_pivot_badges(my ? this.myPivotBadges : this.foePivotBadges, null);
    this._apply_field_caption_label(my ? this.myPivotCaption : this.foePivotCaption, null);
    U.setTip(my ? this.myPivot : this.foePivot, '');
    var parts = this._hp_side(side);
    this._set_track(parts.track, false);
    parts.bar.classList.add('hidden');
    (my ? this.myPivotPct : this.foePivotPct).textContent = '';
  };

  ClientUI.prototype._set_track = function (track, on) {
    track.classList.toggle('on', on);
  };

  ClientUI.prototype._update_pivot_hp_bar = function (side, target_perc, identity_changed,
                                                      zero_finish_callback) {
    var self = this;
    var disp_attr = side === 'my' ? '_my_hp_display_perc' : '_foe_hp_display_perc';
    var anim_attr = side === 'my' ? '_hp_anim_my' : '_hp_anim_foe';
    var parts = this._hp_side(side);
    target_perc = clamp01(target_perc);

    if (identity_changed) {
      this._stop_hp_anim(side);
      this[disp_attr] = target_perc;
      this._hp_apply_bar(side, parts.track, parts.bar, target_perc, this._hp_zone_rgb(target_perc), true);
      return;
    }

    this._stop_hp_anim(side, true);
    var start_perc = this[disp_attr];
    if (Math.abs(start_perc - target_perc) < 1e-6) {
      if (zero_finish_callback && target_perc <= 1e-9) zero_finish_callback();
      return;
    }

    var r0 = this._hp_zone_rgb(start_perc), r1 = this._hp_zone_rgb(target_perc);
    var span = target_perc - start_perc;
    if (Math.abs(span) < 1e-9) {           // the same percentage, another zone colour
      this[disp_attr] = target_perc;
      this._hp_apply_bar(side, parts.track, parts.bar, target_perc, r1, true);
      if (zero_finish_callback && target_perc <= 1e-9) zero_finish_callback();
      return;
    }

    var anim = new HpAnimation(start_perc, target_perc, function (v) {
      var t = clamp01((v - start_perc) / span);
      var rgb = [U.pyRoundInt(r0[0] + (r1[0] - r0[0]) * t),
                 U.pyRoundInt(r0[1] + (r1[1] - r0[1]) * t),
                 U.pyRoundInt(r0[2] + (r1[2] - r0[2]) * t)];
      self._hp_apply_bar(side, parts.track, parts.bar, v, rgb, false);
      self[disp_attr] = v;
    }, function () {
      self[anim_attr] = null;
      self[disp_attr] = target_perc;
      self._hp_apply_bar(side, parts.track, parts.bar, target_perc, self._hp_zone_rgb(target_perc), true);
      if (zero_finish_callback && target_perc <= 1e-9) zero_finish_callback();
    });
    this[anim_attr] = anim;
  };

  ClientUI.prototype.set_zable_move = function () {
    var i;
    if (this.replay_only) return;
    if (this.z_move.classList.contains('on')) {
      for (i = 0; i < this.moves.length; i++) this.moves[i].disabled = !(this.z_mask[i] && this.move_mask[i]);
    } else {
      for (i = 0; i < this.moves.length; i++) this.moves[i].disabled = !this.move_mask[i];
    }
  };

  // ---- what the engine sends: update() ---------------------------------------------------

  ClientUI.prototype.update = function (state, action_required) {
    var i;
    if (action_required) this.action_required = action_required;
    else action_required = this.action_required;

    var ro = this.replay_only;

    var Round = state.round;
    this._last_round = Round;
    this.round_label.textContent = 'Round ' + Round;

    // the same field-wide list the condition panel shows, for hovering the badge
    U.setTip(this.round_label, F.tokensTip(F.fieldTokens(state.env)));
    this._update_conditions(state);

    var my_team = state.my_team, my_pkms = my_team.pkms;
    var foe_team = state.foe_team, foe_pkms = foe_team.pkms;
    var masks = my_team.masks;
    var switch_mask = masks.switch, move_mask = masks.move, mega_mask = masks.mega, z_mask = masks.z;

    // show pivots (a list indexed with -1, before the first switch-in, is its last item in Python)
    var pivot = py_at(my_pkms, my_team.pivot);
    var my_idx = my_team.pivot;
    var my_field_key = my_idx !== -1 ? [my_idx, pivot.name] : null;
    var my_alive_ok = !!(my_field_key && pivot.alive);
    if (!this._same_key(my_field_key, this._prev_my_field_key)) this._my_ko_cleared = false;
    var my_faint_edge = !!(my_field_key && !my_alive_ok && this._prev_my_field_alive &&
                           this._same_key(this._prev_my_field_key, my_field_key));
    var anim_my_running = this._hp_anim_my !== null;
    var show_my_pivot = !!(my_field_key &&
      (my_alive_ok || (!this._my_ko_cleared && (my_faint_edge || anim_my_running))));
    var my_hp_identity_changed = !this._same_key(my_field_key, this._last_my_hp_field_key);

    if (show_my_pivot) {
      if (my_alive_ok) {
        this.z_mask = z_mask;
        this.move_mask = move_mask;
      } else {
        this.z_mask = [false, false, false, false];
        this.move_mask = [false, false, false, false];
      }

      if (pivot.vstatus.substitute) this.change_movie(true, 'substitute');
      else this.change_movie(true, pivot.name);

      U.setTip(this.myPivot, this.pkm_to_tip(pivot));
      this._apply_field_caption_label(this.myPivotCaption, pivot);
      this._set_track(this.myPivotMaxHP, true);
      // a fainting Pokémon keeps its sprite until the HP bar runs out, but has nothing left to show
      this._set_pivot_badges(this.myPivotBadges, my_alive_ok ? pivot : null);

      if (my_alive_ok) {
        this._update_pivot_hp_bar('my', pivot.hp_perc, my_hp_identity_changed);
      } else if (my_faint_edge) {
        if (this._my_hp_display_perc <= 1e-6) {
          this._finish_my_ko_hp_anim();
        } else {
          this._update_pivot_hp_bar('my', 0.0, false, this._finish_my_ko_hp_anim.bind(this));
        }
      }
    } else {
      this._stop_hp_anim('my');
      this.z_mask = [false, false, false, false];
      this.change_movie(true, 'none');
      this._clear_side('my');
    }

    this._last_my_hp_field_key = my_field_key;
    this._prev_my_field_key = my_field_key;
    this._prev_my_field_alive = my_alive_ok;

    var foe_pivot = py_at(foe_pkms, foe_team.pivot);
    var foe_idx = foe_team.pivot;
    var foe_field_key = foe_idx !== -1 ? [foe_idx, foe_pivot.name] : null;
    var foe_alive_ok = !!(foe_field_key && foe_pivot.alive);
    if (!this._same_key(foe_field_key, this._prev_foe_field_key)) this._foe_ko_cleared = false;
    var foe_faint_edge = !!(foe_field_key && !foe_alive_ok && this._prev_foe_field_alive &&
                            this._same_key(this._prev_foe_field_key, foe_field_key));
    var anim_foe_running = this._hp_anim_foe !== null;
    var show_foe_pivot = !!(foe_field_key &&
      (foe_alive_ok || (!this._foe_ko_cleared && (foe_faint_edge || anim_foe_running))));
    var foe_hp_identity_changed = !this._same_key(foe_field_key, this._last_foe_hp_field_key);

    if (show_foe_pivot) {
      if (foe_pivot.vstatus.substitute) this.change_movie(false, 'substitute');
      else this.change_movie(false, foe_pivot.name);
      U.setTip(this.foePivot, this.pkm_to_tip(foe_pivot));
      this._apply_field_caption_label(this.foePivotCaption, foe_pivot);
      this._set_track(this.foePivotMaxHP, true);
      this._set_pivot_badges(this.foePivotBadges, foe_alive_ok ? foe_pivot : null);

      if (foe_alive_ok) {
        this._update_pivot_hp_bar('foe', foe_pivot.hp_perc, foe_hp_identity_changed);
      } else if (foe_faint_edge) {
        if (this._foe_hp_display_perc <= 1e-6) {
          this._finish_foe_ko_hp_anim();
        } else {
          this._update_pivot_hp_bar('foe', 0.0, false, this._finish_foe_ko_hp_anim.bind(this));
        }
      }
    } else {
      this._stop_hp_anim('foe');
      this.change_movie(false, 'none');
      this._clear_side('foe');
    }

    this._last_foe_hp_field_key = foe_field_key;
    this._prev_foe_field_key = foe_field_key;
    this._prev_foe_field_alive = foe_alive_ok;

    var game_over = state.loser !== null && state.loser !== undefined;

    if (!ro && !this._replay_active) {
      this._battle_started = true;
      this._battle_over = game_over;
      this._last_loser = state.loser === undefined ? null : state.loser;
      this._replay_done = false;
      // End without a loser: the battle was stopped, not finished.  Nothing will
      // ask for an action again, so the inputs must not come back on that message.
      this._battle_aborted = !game_over && action_required === SIGNAL.End;
    }

    // inputs stay locked once the battle is over, or was stopped before a result
    var ended = game_over || (this._battle_aborted && !ro && !this._replay_active);
    var my_pivot_alive = my_alive_ok;
    var foe_pivot_alive = foe_alive_ok;

    // show my moves
    var switching = action_required === SIGNAL.Switch || action_required === SIGNAL.Switch_in_turn;
    // Whether something is asked for now: false (the window's first value) and null (after an answer) both say no.
    // A window that comes to a battle in its middle (a page reloaded after it answered) was asked for nothing
    // yet; by "not null" its buttons were lit by the masks, as if it were asked (PR #92).
    var asked = !!action_required;
    for (i = 0; i < pivot.moves.length; i++) {
      var move = pivot.moves[i], button = this.moves[i], name = move.name;
      var text = '', tip = '', disabled = true, look = 'idle', rgb = null, move_info = null;
      button.classList.remove('bold');            // setBold(moves[i], False)
      if (ro) {                               // a replay_only window: on show, nothing to click
        if (!name || name === 'unrevealed') {
          text = '';
        } else {
          // A move that is not in data/moves.py makes the client's refresh fail with KeyError:
          // the replay_only window shows it without its type, and so does this one.
          move_info = this.moves_table[F.moveKey(name)];
          text = name + '\n' + pp_of(move, move_info, 'pp') + '/' + pp_of(move, move_info, 'maxpp');
          if (move_info) {
            tip = F.moveToTip(move_info);
            rgb = this._type_color(move_info);
            look = 'typed';
          }
        }
      } else if (ended || switching || !foe_pivot_alive) {
        this._move_colors[i] = null;
        tip = null;                         // the client leaves the tooltip as it is here
      } else {
        move_info = this.moves_table[F.moveKey(name)];
        text = name + '\n' + pp_of(move, move_info, 'pp') + '/' + pp_of(move, move_info, 'maxpp');
        if (move_info) {
          tip = F.moveToTip(move_info);
          rgb = this._type_color(move_info);
          look = 'typed';
        }
        this._move_colors[i] = rgb;
        disabled = asked ? !move_mask[i] : null;   // nothing asked yet: the button stays as it is
      }
      this._set_move(button, text, tip, disabled, look, rgb);
    }
    for (i = pivot.moves.length; i < this.moves.length; i++) {
      this.moves[i].classList.remove('bold');
      this._move_colors[i] = null;
      this._set_move(this.moves[i], '', '', true, 'idle', null);
    }

    // The powers can be used while a move is asked and the one on the field can take it.  (While the
    // turn is being played -- a state comes with every beat and nothing is asked -- they stay grey, as
    // the moves stay disabled; they used to come back enabled between the beats, which nobody saw in a
    // tick box and is plain in a button that turns blue.)
    var powers_asked = !ro && !ended && asked && my_pivot_alive;
    this._set_power(this.mega, false, powers_asked && !!mega_mask);
    this._set_power(this.z_move, false, powers_asked && z_mask.some(Boolean));
    // the stone the one on the field holds is the mark of the powers it can be given (_power_stone)
    this._power_stone(this.mega, my_field_key ? pivot.item : null);
    this._power_stone(this.z_move, my_field_key ? pivot.item : null);

    for (var k = 0; k < this.pkm_switch.length; k++) {
      var pkm = my_pkms[k], slot = this.pkm_switch[k];
      slot.disabled = !( !ro && !ended && asked &&
        (switch_mask || action_required === SIGNAL.Switch || action_required === SIGNAL.Switch_in_turn) &&
        pkm.alive);
      U.setTip(slot, this.pkm_to_tip(pkm));
      var hp_perc = ('hp' in pkm) ? pkm.hp / pkm.maxhp : pkm.hp_perc;
      this._style_slot(slot, F.slotHpRgb(hp_perc));
      var icon = 'assets/icon/' + F.pkmKey(pkm.name) + '.png';
      if (this.slot_icon[k].getAttribute('src') !== icon) this.slot_icon[k].setAttribute('src', icon);
    }


    if (my_pivot_alive && !ended) this.pkm_switch[my_team.pivot].disabled = true;

    if (ended) {
      if (!this._replay_active) this.lock_ui_game_over();
    } else if (!this._replay_active) {
      this.rematch_button.disabled = true;
      this.replay_button.disabled = true;
      // Forfeit must stay available for the whole battle (incl. online rematch
      // where we never call flush_ui); lock_ui_game_over() disables it at end.
      if (!ro) this.surrender_button.disabled = false;
    }

    // show my mini teams
    for (i = 0; i < my_pkms.length; i++) {
      var mine = my_pkms[i], hp_line = U.pyStr(mine.hp) + '/' + U.pyStr(mine.maxhp);
      this.pkm_switch[i].classList.remove('bold');
      this._slot_lines[i] = [mine.name, hp_line];
      this._set_switch_slot_text(this.pkm_switch[i], mine.name, hp_line);
      drawThumb(this.mypkm_mini[i].firstElementChild, spriteUrl(mine.name), !mine.alive);
      U.setTip(this.mypkm_mini[i], this.pkm_to_tip(mine));
    }

    // show foe mini team
    for (i = 0; i < foe_pkms.length; i++) {
      var theirs = foe_pkms[i];
      drawThumb(this.foepkm_mini[i].firstElementChild, spriteUrl(theirs.name), !theirs.alive);
      U.setTip(this.foepkm_mini[i], this.pkm_to_tip(theirs));
    }

    if (this._replay_active) this._apply_replay_playback_lock();
    this._refresh_prompt();
  };

  function spriteUrl(name) {
    // what the client loads: the name with '-' for spaces, lower case
    return 'assets/pkm/' + root.encodeURIComponent(String(name).replace(/ /g, '-').toLowerCase() + '.gif');
  }

  // generate pkm info to display as tip
  ClientUI.prototype.pkm_to_tip = F.pkmToTip;

  // the thumbnails (pkm/<name>.gif, the first frame; dimmed when the Pokémon has fainted)
  ClientUI.prototype.clear_thumb = function (holder) {
    var canvas = holder.firstElementChild;
    canvas._drawn = null;
    canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height);
  };

  // The two lines of a switch slot: the Pokémon's name and its HP.  The slot is a fixed
  // width with an icon on its left; a name that does not fit is elided.  The slot's
  // tooltip, set by the caller, has the whole name.
  ClientUI.prototype._set_switch_slot_text = function (button, name, hp_line) {
    var index = this.pkm_switch.indexOf(button);
    var txt = this.slot_text[index];
    var font = U.fontOf(txt);
    var advance = function (text) { return U.measure(text, font); };
    var lineWidth = function (text) { return Math.round(advance(text)); };   // QFontMetrics::size()
    var ink = function (text) { return U.inkWidth(text, font); };            // boundingRect().width()
    // What the slot spends on everything but its widest line of text.  The client measures
    // it with a short name (its size hint is capped for long texts): the padding and the
    // border (26), the 38px icon and the 4px after it, less what the bearings spare.
    var slot_width = 157, chrome = 26, icon_room = 38, icon_after = 4;
    if (this.compact) {
      // Laid out for a phone the slot is as wide as its column, with a smaller icon: the same
      // parts, read off the slot as it is styled (an icon not yet loaded is taken for the most
      // it can be).
      var style = root.getComputedStyle(button), icon = this.slot_icon[index];
      var limit = parseFloat(root.getComputedStyle(icon).maxWidth) || 38;
      slot_width = button.offsetWidth;
      chrome = ['paddingLeft', 'paddingRight', 'borderLeftWidth', 'borderRightWidth']
        .reduce(function (sum, part) { return sum + (parseFloat(style[part]) || 0); }, 0);
      icon_room = Math.min(limit, icon.naturalWidth || limit);
      icon_after = parseFloat(root.getComputedStyle(icon.parentNode).marginRight) || 0;
    }
    var rest = chrome + icon_room + icon_after +
      Math.max(lineWidth('M'), lineWidth(hp_line)) - Math.max(ink('M'), ink(hp_line));
    var room = slot_width - rest;
    var shown = name;
    if (ink(name) > room) shown = U.elide(name, Math.max(room, 1), advance);
    txt.textContent = shown + '\n' + hp_line;
  };

  // Show tokens as coloured rich text on a single-line label.  When they do not fit,
  // fall back to elided plain text; the tooltip keeps everything either way.
  //
  // With `snug` the label is a row of tags (the badges of a Pokémon on the field): hidden while
  // empty, otherwise shrunk to its text, each token on a ground of its own (F.tokensHtml with
  // `tagged`).  It stays on `_anchor_x`, and only grows to the left (never past `_right_limit`)
  // when it is wider than the room to the right of that anchor.  What does not fit as tags is
  // elided on one dark pill instead (.wrapped).
  ClientUI.prototype._set_tokens_label = function (label, tokens, empty_html, snug) {
    if (!tokens.length) {
      label.innerHTML = empty_html;
      U.setTip(label, '');
      if (snug) {
        label.classList.add('hidden');
        label.classList.remove('wrapped');
      }
      return;
    }
    var plain = [], i;
    for (i = 0; i < tokens.length; i++) plain.push(tokens[i].text);
    plain = plain.join('   ');
    var font = U.fontOf(label);
    var width = function (text) { return U.measure(text, font); };
    // where the pill may be: at its anchor, as wide as _max_w, never past _right_limit.  Laid
    // out for a phone it sits in the column of the name, as wide as that column is.
    var max_w = label._max_w, anchor = label._anchor_x, right_limit = label._right_limit;
    if (snug && this.compact) {
      max_w = label.parentNode.clientWidth;
      anchor = 0;
      right_limit = null;
    }
    var avail = snug ? max_w - 20 : label.clientWidth - 6;
    // a tag is its text with a no-break space on either side (a status badge's HTML has them), two between tags
    var wide = snug ? tokens.map(function (one) { return /&nbsp;/.test(one.html) ? one.shown : '\u00a0' + one.shown + '\u00a0'; }) : [];
    var tagged = snug && U.inkWidth(wide.join('\u00a0\u00a0'), font) + 12 <= avail;   // QFontMetrics::boundingRect().width()
    var text;
    if (tagged) {
      text = F.tokensHtml(tokens, true);
    } else if (snug || U.inkWidth(plain, font) + 12 > avail) {
      text = '<span style="color:' + F.C.PLAIN + '">' + U.esc(U.elide(plain, avail, width)) + '</span>';
    } else {
      text = F.tokensHtml(tokens);
    }
    label.innerHTML = text;
    if (snug) {
      label.classList.toggle('wrapped', !tagged);
      var w = Math.min(max_w, this._pill_width(tokens, font, tagged));
      var x = anchor;
      // a row of tags starts at the anchor's edge (a document has a margin of 4 that the pill of
      // elided text is drawn on, and keeps)
      if (tagged) x -= 4;
      if (right_limit !== null) x = Math.min(x, right_limit - w);
      label.style.left = x + 'px';
      label.style.width = w + 'px';
      label.classList.remove('hidden');
    }
    U.setTip(label, F.tokensTip(tokens));
  };

  // The pill's width: int(QTextDocument::idealWidth()) + 20, the document showing the
  // tokens each in its own weight with two no-break spaces between them (a document has a
  // margin of 4px on either side).  The line ends with the last token's last glyph, whose
  // ink may reach past its advance.  A tag (a status badge; `tagged`: any token) is its text
  // with a no-break space on either side.
  ClientUI.prototype._pill_width = function (tokens, font, tagged) {
    var size_and_family = font.replace(/^\S+ \S+ /, '');
    var space = 2 * U.measure('\u00a0', font);
    var total = 8, shown = '', drawn_in = font;
    for (var i = 0; i < tokens.length; i++) {
      var weight = /font-weight:700/.test(tokens[i].html) ? '700' : '600';
      drawn_in = 'normal ' + weight + ' ' + size_and_family;
      shown = tokens[i].shown;
      if (tagged && !/&nbsp;/.test(tokens[i].html)) {
        shown = '\u00a0' + shown + '\u00a0';             // measured with its tag's padding, as Qt's document lays it out
      }
      total += U.measure(shown, drawn_in);
      if (i) total += space;
    }
    total += U.overhang(shown, drawn_in);
    return Math.trunc(total) + 20;
  };

  // Status / stat stages / volatiles of the Pokémon on the field, or none.
  ClientUI.prototype._set_pivot_badges = function (label, pkm) {
    this._badge_of[label === this.myPivotBadges ? 'my' : 'foe'] = pkm || null;
    this._set_tokens_label(label, pkm ? F.pivotTokens(pkm, label === this.foePivotBadges) : [], '', true);
  };

  // What the name tag of a Pokémon on the field shows (no Pokémon, or '', hides it).  The tag is a fixed
  // 150px wide in two parts: the name at its left edge (.cap-name; a name that does not fit is elided)
  // and the gender and level at its right edge (.cap-rest; they always stay).  The tag's tooltip carries
  // the whole text.  The two parts are the elements': only what they show is written.
  ClientUI.prototype._apply_field_caption_label = function (label, pkm) {
    this._caption_of[label === this.myPivotCaption ? 'my' : 'foe'] = pkm || null;
    var name_box = label.querySelector('.cap-name'), rest_box = label.querySelector('.cap-rest');
    if (!pkm) {
      label.classList.add('off');
      name_box.textContent = '';
      rest_box.textContent = '';
      U.setTip(label, '');
      return;
    }
    var parts = F.fieldCaptionParts(pkm), name = parts[0], suffix = parts[1];
    // The visible style also sets the font (heavier than the widget's own), so measure
    // with the style already in place.
    label.classList.remove('off');
    var font = U.fontOf(label);
    var width = function (text) { return U.measure(text, font); };
    var room = label.offsetWidth - 16;             // the tag style's padding and border
    // the part at the right shows the gender and the level without the space the tooltip has between
    // them and the name: the 4px before it (.cap-rest's padding) are that space
    var rest = suffix.replace(/^ /, '');
    var room_for_name = Math.max(room - U.inkWidth(rest, font) - 4, 24);
    name_box.textContent = U.elide(name, room_for_name, width);
    rest_box.textContent = rest;
    U.setTip(label, name + suffix);
  };

  ClientUI.prototype._same_key = function (a, b) {
    return a === b || (!!a && !!b && a[0] === b[0] && a[1] === b[1]);
  };

  // text, hover text and look of a move button; `disabled` null leaves the button as it
  // is, and so does a `tip` of null
  ClientUI.prototype._set_move = function (button, text, tip, disabled, look, rgb) {
    button.textContent = text;
    if (tip !== null) U.setTip(button, tip);
    this._style_move(button, look, rgb);
    if (disabled !== null) button.disabled = disabled;
  };

  ClientUI.prototype._style_move = function (button, look, rgb) {
    button.classList.remove('idle', 'typed', 'chosen', 'bold');
    button.classList.add(look);
    if (rgb) {
      button.style.setProperty('--rgb', rgb);
      button.style.setProperty('--fg', F.moveTextColor(rgb));
    }
  };

  // the type colour of a move as the client's table has it (Color[attr_key])
  ClientUI.prototype._type_color = function (move_info) {
    var color = PBE.config.color[String(move_info.type).toLowerCase()];
    return color === undefined ? null : color;
  };

  // One of the two powers of a move (Mega, Z-Move) was pressed: it is pressed from now on and the other
  // is not -- a move is given one power -- or given up again if it was pressed.  What cannot be used is
  // disabled and takes no press.  With Z-Move only the moves that can be a Z move are left to click.
  ClientUI.prototype._press_power = function (button, other) {
    if (button.disabled) return;
    var pressed = !button.classList.contains('on');
    this._set_power(other, false, !other.disabled);
    this._set_power(button, pressed, true);
    this.set_zable_move();
  };

  // A power button says whether it is pressed with .on (gold) and whether it can be used now with
  // disabled (grey); neither, and it is blue (client.css).  It holds no word, so its tooltip says which
  // power it is and whether it can be used now.
  ClientUI.prototype._set_power = function (button, pressed, enabled) {
    button.classList.toggle('on', !!pressed);
    button.setAttribute('aria-pressed', pressed ? 'true' : 'false');
    button.disabled = !enabled;
    U.setTip(button, button._power_name + (enabled ? button._power_how : ': cannot be used now.'));
  };

  // The mark of a power is its button: the picture the assets hold for it (resource/assets/powers/mega.png,
  // z.png: the marks given for them, nothing drawn here).  Where the assets have no such file, the button
  // says its name in `word`.  The name is the button's label.  The stone the one on the field holds takes
  // the mark's place (_power_stone): its picture is looked for under powers/, in a folder of the mark's own
  // name (powers/mega/, powers/z/).
  ClientUI.prototype._power_mark = function (button, file, word, name, how) {
    button._power_name = name;
    button._power_how = how;
    button._power_file = file;
    button._power_word = word;
    button._power_stone = null;
    button.setAttribute('aria-label', name);
    U.setTip(button, name);
    this._power_picture(button, file, false);
  };

  // The picture on a power button is the assets' powers/<file>: stretched into the box of the mark (client.css
  // #mega img, #z_move img) where it is the mark itself; fitted into a square box as wide as the button's inside,
  // keeping its proportions, where it is a stone's (the button has .stone then: `#mega.stone img,
  // #z_move.stone img { width: 48px; height: 48px; object-fit: contain; }`; main/client_ui.py _STONE_BOX is the
  // desktop's).  It is asked for by the <img> the button holds, which shows what it has until the new picture is
  // there, and is not asked for again where it is the same.  Where the assets have no such file, the button says
  // the power's name (`word`, .no-mark); a stone's picture that does not come gives way to the power's own mark.
  ClientUI.prototype._power_picture = function (button, file, stone) {
    var self = this, src = 'assets/powers/' + file;
    button._power_src = src;
    button.classList.remove('no-mark');
    button.classList.toggle('stone', !!stone);
    var img = button.querySelector('img');
    if (!img) {
      button.textContent = '';
      img = root.document.createElement('img');
      img.alt = '';
      button.appendChild(img);
    }
    img.onerror = function () {
      if (button._power_src !== src) return;      // the picture of a state that is gone
      if (stone) {
        self._power_picture(button, button._power_file, false);
        return;
      }
      button.textContent = button._power_word;
      button.classList.add('no-mark');
    };
    if (img.getAttribute('src') !== src) img.setAttribute('src', src);
  };

  // The stone the Pokémon on the field holds is the mark of the powers it can be given: where the assets carry
  // a picture of it -- resource/assets/powers/<the mark's own name>/<the stone's name>.png, a Mega Stone on the
  // Mega button (powers/mega/), a Z-Crystal on the Z-Move button (powers/z/); which there are is what the
  // server says of them (power_stones of /api/config, as the desktop asks of the files: main/client_ui.py
  // _power_stone) -- it is on that button, in the stone's box; where the one on the field holds no such stone,
  // or the assets carry no picture of it, the power's own mark is.  `item` is what the state tells of the item
  // of my Pokémon on the field (engine/observe.py): its name, or none.  Set again where the stone changed only.
  ClientUI.prototype._power_stone = function (button, item) {
    var key = typeof item === 'string' ? F.itemKey(item) : '';
    if (button._power_stone === key) return;
    button._power_stone = key;
    var kind = button._power_file.slice(0, -4);
    var stone = !!key && ((PBE.config.power_stones || {})[kind] || []).indexOf(key) >= 0;
    this._power_picture(button, stone ? kind + '/' + key + '.png' : button._power_file, stone);
  };

  ClientUI.prototype._style_slot = function (button, rgb_csv) {
    button.style.color = 'rgb(' + rgb_csv + ')';
  };

  // the type of the action a clicked move is: Mega or Z-Move while that button is pressed, else a common move
  ClientUI.prototype.gen_action_type = function () {
    if (this.mega.classList.contains('on')) return ACTION.Mega;
    if (this.z_move.classList.contains('on')) return ACTION.Z_Move;
    return ACTION.Common;
  };

  // send action to Client
  ClientUI.prototype.send_action = function (action_type, item) {
    if (this.replay_only) return;
    if (action_type === ACTION.Switch) {
      this.pkm_switch[item].classList.add('bold');
    } else if (action_type === ACTION.Common || action_type === ACTION.Z_Move ||
               action_type === ACTION.Mega) {
      // The typed move buttons are bold to begin with, so bold cannot show which
      // one was taken: frame it in its type's colour instead.  Mega is a move too.
      var rgb = 0 <= item && item < this._move_colors.length ? this._move_colors[item] : null;
      if (rgb) this._style_move(this.moves[item], 'chosen', rgb);
      else this.moves[item].classList.add('bold');
    }
    this.disable_buttons();
    this.action_required = null;
    this._refresh_prompt();
    this.client.send_action(action_type, item);
  };

  // ---- the battle log: a QTextEdit whose blocks are the paragraphs ---------------------

  ClientUI.prototype.log_clear = function () {
    this.log.textContent = '';                    // QTextEdit.clear(): one empty block
  };

  ClientUI.prototype.log_text = function () {
    var lines = [], children = this.log.children, i;
    for (i = 0; i < children.length; i++) lines.push(children[i].textContent);
    return lines.join('\n');
  };

  ClientUI.prototype.log_scroll_end = function () {       // moveCursor(QTextCursor.End)
    this.log.scrollTop = this.log.scrollHeight;
  };

  ClientUI.prototype._new_paragraph = function (text) {
    var p = root.document.createElement('p');
    p.textContent = text;
    this.log.appendChild(p);
    return p;
  };

  ClientUI.prototype.log_append = function (text) {
    // QTextEdit::append(): the document's first block takes the text; every later call
    // adds a block first, even when the text is empty (the client shows that as a blank
    // line), and a '\n' in the text starts a further block.  The view follows only when
    // it was scrolled to the end.
    var at_end = this.log.scrollHeight - this.log.scrollTop - this.log.clientHeight <= 1;
    var block = this._new_paragraph('');
    var lines = String(text).split('\n');
    block.textContent = lines[0];
    for (var i = 1; i < lines.length; i++) this._new_paragraph(lines[i]);
    if (at_end) this.log_scroll_end();
  };

  ClientUI.prototype._append_battle_log_line = function (log) {
    var m = F.BATTLE_LOG_ROUND_LINE.exec(log);
    if (!m) {
      this.log_append(log);
      return;
    }
    var n = parseInt(m[2].split(/\s+/)[1], 10);
    // as QTextCursor::insertText would: the new lines end the paragraphs before them
    if (log.charAt(0) === '\n') this._new_paragraph('');
    var p = this._new_paragraph('');
    var divider = root.document.createElement('span');
    divider.className = 'divider';
    divider.textContent = new Array(57).join('─') + '\n';
    var bold = root.document.createElement('span');
    bold.className = 'bold';
    bold.textContent = 'Round ' + n;
    p.appendChild(divider);
    p.appendChild(bold);
  };

  // add log to gui textbox
  ClientUI.prototype.add_log = function (msg) {
    var state, log, action_required;
    if (typeof msg !== 'object' || msg === null) {
      this.log_append('Server: ' + msg);            // differs msg and log
      this.log_scroll_end();
      return;
    }
    state = msg.state;
    log = msg.log;
    action_required = msg.action_required;
    // the beat, with a replay saved while the battle was animated, lets the page play it again so
    if (msg.beat) this._replay_snapshots.push(root.JSON.parse(root.JSON.stringify(
      {state: state, action_required: action_required, log: log, beat: msg.beat})));
    else this._replay_snapshots.push(root.JSON.parse(root.JSON.stringify(
      {state: state, action_required: action_required, log: log})));
    if (this.fx && this.fx.takes(msg)) return;      // played as one thing (web/fx.js): it shows the lines
    this._append_battle_log_line(log);

    this.log_scroll_end();
    this.update(state, action_required);
    if (!this.replay_only && state.loser !== null && state.loser !== undefined &&
        !this._replay_auto_saved && this._replay_snapshots.length) {
      this._replay_auto_saved = true;               // asked for once: the answer comes later
      this._save_replay_autosave();
    }
  };

  PBE.ClientUI = ClientUI;
})(typeof window !== 'undefined' ? window : globalThis);
