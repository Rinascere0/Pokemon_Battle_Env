/* The battle window: a port of Client_UI in ui/battle_window.py.  The names are the same
   (flush_ui, _replay_step, myPivotHP, ...) so that the two can be read side by side.
   What each control shows of a message is not worked out here: since batch 4h of the refactor
   (2026-12-10) the server sends the view model of the window with each message (ui/presenter.py,
   the desktop window's own: app/web_server.py PageView) and the wording of the turn prompt, and
   apply() only sets them onto the controls.  What is the page's own is what the desktop window's
   apply leaves to its controls: the HP bars' state machine (what was on the field when it was last
   set, a bar walking from where it stands), what has to be measured, and the layout for a phone.
   The small rendering helpers are in format.js, the line to the engine in net.js (the "client", as
   in the desktop client), the dialogs in dialogs.js.

   The window is a page of the lobby (index.html: #stage is the third page of .lb-pages; lobby.js
   show_page('battle'), and the lobby folds its sidebar by itself so that the window has the main area
   to itself).  It fills its page in one of three layouts -- a desk's, a phone held upright, a phone on
   its side -- that app.js fit() chooses by the screen and client.css lays out (the redesign of
   2026-12-12; until then fit() scaled a window of 1130 x 720 down where the page was smaller).  Several
   may be on at once, each in a tab of its own over that page (app.js): the first is built in the
   page's own #window, the next in a copy of it with the same ids -- so a window looks its elements
   up in its own element alone (``byId``), and client.css places a copy's widgets as the page's.  The
   menu of the battle is in the window, in its toolbar: a list under the "more" figure while the battle
   is on, and Rematch and Replay standing in the toolbar itself once it is over (init_ui, _sync_menu). */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util, F = PBE.format;
  var SIGNAL = {Wait: 0, Move: 1, Switch: 2, End: 3, Switch_in_turn: 4};   // net.ids.Signal
  var ACTION = {Common: 0, Mega: 1, Z_Move: 2, Switch: 3, Pass: 4};       // engine.ids.ActionType
  var LOG_DRAG = 72;                 // how far (px) the whole log must be drawn along the way out to be shut (_log_gesture)
  PBE.const = {Signal: SIGNAL, ActionType: ACTION};

  function byId(id) {
    return root.document.getElementById(id);
  }

  function clamp01(x) {
    return Math.max(0, Math.min(1, x));
  }

  // The tokens of a view model (ui/presenter.py: [text, tip, html] a token, as JSON carries a
  // tuple) as _set_tokens_label and format.js read them.  ``shown`` is the text of the HTML itself,
  // which for a status badge has a no-break space on either side; the pill is sized on it.
  function tokensOf(tokens) {
    return tokens.map(function (t) {
      return {text: t[0], tip: t[1], html: t[2], shown: /&nbsp;/.test(t[2]) ? ' ' + t[0] + ' ' : t[0]};
    });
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
    this.compact = false;                           // laid out with the field's widgets as blocks (a phone held upright)
    this._live = [];                                // the last lines the seat was told, for a phone (log_append)
    this._live_next = false;                        // a round divider came and its first line has not
    this._live_round = 0;                           // the round the log is in
    this._field_s = null;                           // the scale of the field as last fitted (_fit_field)
    this.menu_is_open = false;                      // the menu of the battle is open under its figure (menu_toggle)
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
    this._replay_done = false;        // a replay just ended; live state resumes on its next update
    this._replay_shown = null;        // what the server worked out for the snapshots of the replay on: views, prompts, cues
    this._replay_asked = null;        // a request for those is on: it is dropped when the window is cleared for another battle
    this._prompts = null;             // the prompts of the moments between messages, those of the message shown last
    this._prompt = {kind: 'idle', text: ''};   // the turn prompt on show

    this.action_required = false;     // what it was asked last, until it answers (waits; the tool of the dumps reads it)
    this.client = client;
    this.fx = PBE.config.fx && PBE.fx ? new PBE.fx.Player(this) : null;   // the animations (web/fx.js)
    this.init_ui();
    if (PBE.arena) PBE.arena.fit(this);            // the theme of the window, where one is on (web/arena.js)
    // A window just opened has no message yet: it says what a cleared one says (``flush_ui``; the wording comes with
    // /api/config) -- online, that it waits for a match.  The page always said so: until batch 4h of the refactor it
    // worked its prompt out itself at every layout (``relayout`` called ``_refresh_prompt()``), and that is how the
    // first one came up; with the wording coming from the server it must be asked for here.  (The desktop window
    // says nothing until its first message: the difference the dump tool registers as ``initial:/prompt``.)
    this._refresh_prompt(this._cleared_prompt());
    this.client.set_ui(this);
    if (this.fx) this.fx.bind();
  }

  ClientUI.prototype.on_surrender_clicked = function () {
    var self = this;
    if (this.replay_only) return;
    this.menu_shut();
    PBE.dialogs.question('Surrender', 'Are you sure you want to surrender? The battle will end ' +
                         'immediately and the log will record your surrender.').then(function (yes) {
      if (yes) self.client.request_surrender();
    });
  };

  ClientUI.prototype.on_rematch_clicked = function () {
    var self = this;
    if (this.replay_only) return;
    this.menu_shut();
    this.rematch_button.disabled = true;
    this.replay_button.disabled = true;
    if (this.fx) this.fx.arm();                     // the next battle: animated or not, as the box says
    PBE.dialogs.team_setup({choose_opponent: !this.online, online: !!this.online}).then(function (setup) {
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
    this._sync_menu();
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
    this._sync_menu();
  };

  ClientUI.prototype._apply_replay_playback_lock = function () {
    // During replay, force-disable all battle inputs (update() re-enables them by state).
    this.disable_buttons();
    this.surrender_button.disabled = true;
    this.rematch_button.disabled = true;
    this.replay_button.disabled = false;
    this.replay_button.textContent = 'Stop';
    this._sync_menu();
  };

  ClientUI.prototype._replay_user_stop = function () {
    this._stop_replay_timer();
    if (this.fx) this.fx.interrupt(true);          // stopped: not gone on with
    this._replay_active = false;
    this.replay_button.textContent = 'Replay';
    this._rebuild_battle_log_from_snapshots();
    this._replay_done = true;
    this.lock_ui_game_over();
    this._refresh_prompt(this._prompts.replay_done);
    this._sync_menu();
  };

  ClientUI.prototype._reset_battle_field_state = function () {
    var i;
    for (i = 0; i < this.moves.length; i++) {
      this._set_move_text(this.moves[i], '', null);
      this.moves[i].disabled = true;
      this._style_move(this.moves[i], 'idle', null);
    }
    for (i = 0; i < this.pkm_switch.length; i++) {
      this.pkm_switch[i].disabled = true;
      this.pkm_switch[i].classList.remove('bold');
      this.pkm_switch[i].classList.remove('active');
      this.pkm_switch[i].classList.remove('faint');
      this.slot_text[i].textContent = '';
      this._slot_lines[i] = null;
      this.slot_icon[i].removeAttribute('src');
      this._style_slot(this.pkm_switch[i], '145,153,161');
      this._slot_card(i, null);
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
    this._my_ko_pending = null;
    this._foe_ko_pending = null;
    this._last_my_hp_field_key = null;
    this._last_foe_hp_field_key = null;
    this._my_hp_display_perc = 1.0;
    this._foe_hp_display_perc = 1.0;
  };

  ClientUI.prototype.on_replay_clicked = function () {
    this.menu_shut();
    if (this._replay_active) {
      this._replay_user_stop();
      return;
    }
    if (!this._replay_snapshots.length) return;
    this._begin_replay();
  };

  // The replay of the window's own battle.  What its window shows of each snapshot is worked out with the replay's
  // flags -- the inputs stay locked, the prompt is the replay's -- so the view models the page was given with the
  // messages are not the ones to show again: the server works them out for the snapshots (PBE.api.replay_views,
  // app/web_server.py views_of_replay) and the replay begins when they come.  Until then Replay is disabled; a
  // window cleared for another battle meanwhile drops what comes (flush_ui), and so does one that is closed.  What
  // was worked out for snapshots that did not change since is kept: a replay shown again begins at once.
  ClientUI.prototype._begin_replay = function () {
    var self = this, snapshots = this._replay_snapshots, kept = this._replay_shown, token = {};
    this._cancel_replay();
    if (!snapshots.length) return;
    if (kept && kept.of === snapshots && kept.count === snapshots.length) {
      this._start_replay();
      return;
    }
    this._replay_asked = token;
    this.replay_button.disabled = true;
    PBE.api.replay_views(snapshots, this.online, this.replay_only).then(function (result) {
      if (self._replay_asked !== token) return;
      self._replay_asked = null;
      if (!result.ok) {
        self.lock_ui_game_over();                  // the battle is over: its buttons as they were
        PBE.dialogs.warning('Replay', 'Could not play the replay:\n' + result.error);
        return;
      }
      self._replay_shown = {of: snapshots, count: snapshots.length, views: result.views,
                            prompts: result.prompts, cues: result.cues, fields: result.fields};
      self._start_replay();
    });
  };

  ClientUI.prototype._start_replay = function () {
    this._cancel_replay();
    this._replay_active = true;
    this._replay_done = false;
    // the prompt of a replay that is stopped before its first snapshot is shown (the wording of its end)
    this._prompts = this._replay_shown.prompts[0];
    this.replay_button.textContent = 'Stop';
    this.replay_button.disabled = false;
    this.rematch_button.disabled = true;
    this._reset_battle_field_state();
    this._replay_index = 0;
    this.log_clear();
    this._sync_menu();
    this._replay_step();
  };

  ClientUI.prototype._rebuild_battle_log_from_snapshots = function () {
    this.log_clear();
    for (var i = 0; i < this._replay_snapshots.length; i++) {
      var line = this._replay_snapshots[i].log;
      if (line) this._append_battle_log_line(line);
    }
  };

  ClientUI.prototype._replay_step = function () {
    var self = this, shown = this._replay_shown;
    if (this._replay_index >= this._replay_snapshots.length) {
      this._replay_finish();
      return;
    }
    var at = this._replay_index, snap = this._replay_snapshots[at];
    this._replay_index += 1;
    // a beat of a replay saved with animations is played as it was (web/fx.js); then on to the next
    if (this.fx && this.fx.replay(snap, function () { self._replay_after(); }, shown, at)) return;
    if (snap.log) this._append_battle_log_line(snap.log);
    this._keep_ask(snap.action_required);
    this.apply(shown.views[at], shown.prompts[at]);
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
    this._refresh_prompt(this._prompts.replay_done);
    this._sync_menu();
  };

  ClientUI.prototype.toggle_connection = function () {
    var self = this;
    if (this.replay_only) return;
    this.menu_shut();
    if (this.client.socket.state() !== 'Connected') {
      // online the opponent is a person: there is no level to choose, and the player may pick
      // a matchmaking tier at or above the team's tier (pending issue 89)
      PBE.dialogs.team_setup({choose_opponent: false, online: true}).then(function (setup) {
        if (setup === null || setup.team === null) return;
        var own_tier = typeof setup.team.effective_team_tier === 'function'
          ? setup.team.effective_team_tier() : setup.team.tier;
        var login_opts = {
          team_tier: own_tier,
          match_tier: setup.team.match_tier || null,
        };
        return PBE.dialogs.login(login_opts).then(function (info) {
          if (info === null) return;
          var team = (info.match_tier && info.match_tier !== own_tier &&
                      typeof setup.team.with_match_tier === 'function')
            ? setup.team.with_match_tier(info.match_tier) : setup.team;
          self.go_online(team, info);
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
    this._sync_menu();
  };

  ClientUI.prototype._save_replay_autosave = function () {
    var self = this;
    if (!this._replay_snapshots.length) return;
    // the seat's name goes into the header of the file (Client.my_player_name, as the desktop window's)
    var named = this.client && this.client.my_player_name ? this.client.my_player_name() : null;
    PBE.api.save_replay(this._replay_snapshots, named).then(function (result) {
      if (result.ok) self.update_status('Replay saved: ' + result.path);
      else PBE.dialogs.warning('Save replay', 'Could not save replay:\n' + result.error);
    });
  };

  // A file of a replay opened from the lobby's row of the replay (app.js start: the file is read there, by the
  // server, which works out with it what the window shows of each snapshot: ``shown`` is its views, prompts and
  // cues).  It takes the place of what this window shows and plays from its start: a window of a replay is opened
  // for it, or has one on already.  The menu has no Load (2026-12-07): the row is the way to a file, and a window of
  // a replay has no menu.
  ClientUI.prototype.open_replay = function (file_name, snapshots, shown) {
    this._cancel_replay();
    this._replay_snapshots = root.JSON.parse(root.JSON.stringify(snapshots));
    this._replay_auto_saved = true;
    this._replay_shown = {of: this._replay_snapshots, count: this._replay_snapshots.length, views: shown.views,
                          prompts: shown.prompts, cues: shown.cues, fields: shown.fields};
    this._rebuild_battle_log_from_snapshots();
    this.lock_ui_game_over();
    this.update_status('Replay: ' + file_name);
    this._set_mode((this.labels || {}).replay || '');
    this._sync_menu();
    this._start_replay();
  };

  ClientUI.prototype.flush_ui = function () {
    this._cancel_replay();
    this._replay_snapshots = [];
    this._replay_auto_saved = false;
    this._replay_shown = null;          // another battle: the snapshots they were worked out for are gone
    this._replay_asked = null;          // and what the server is working out for them is not wanted when it comes
    this._battle_started = false;
    this._battle_over = false;
    this._battle_aborted = false;
    this._replay_done = false;
    this._prompts = null;
    this.action_required = null;       // the next battle has not asked for anything yet
    this._reset_battle_field_state();
    this.surrender_button.disabled = this.replay_only;
    this.rematch_button.disabled = true;
    this.replay_button.disabled = true;
    this._sync_menu();
    this._refresh_prompt(this._cleared_prompt());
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
    if (root.document.removeEventListener) {
      root.document.removeEventListener('click', this._menu_outside);
      root.document.removeEventListener('keydown', this._on_key);
    }
    if (this._field_watch) this._field_watch.disconnect();
    this.log_open(false);
    this._replay_asked = null;                    // what the server is working out for a replay is not wanted either
    this._shutdown_battle_environment();
  };

  // the sprite of one side of the field: pkm/<name>.gif, the player's own from pkm/back/
  ClientUI.prototype.change_movie = function (back, name) {
    this._set_movie(back ? this.myPivot : this.foePivot, back ? this.myPivotImg : this.foePivotImg,
                    this._sprite_file(name));
  };

  // the file the page asks the server for as the sprite of a Pokemon (pkm/<name>.gif): spaces to dashes, small
  // letters.  The animations read the sprite of a form a beat will show before it is shown (web/fx.js _warm)
  ClientUI.prototype._sprite_file = function (name) {
    return name.replace(/ /g, '-').toLowerCase() + '.gif';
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
    var self = this, i, open, shut, name, sub, pp;
    this.root = this.el || byId('window');
    root.document.title = 'Pokémon Battle Env';   // a window being built is the one on show (app.js show_window sets it again)
    // the lobby shows the window's page when it is told that the window is up (app.js: lobby.gone())

    // the toolbar (client.css .battle-bar): the words of its chrome are the window's (ui/format.py LABELS), the
    // way back to the lobby's page is a phone's, and the menu of the battle is behind the "more" figure
    this.labels = (PBE.config && PBE.config.labels) || {};
    this._write_labels();
    this.mode_label = this.byId('battle_mode');
    this.back_button = this.byId('battle_back');
    this.back_button.innerHTML = PBE.setup.icon('chevron_left', 'currentColor', 18);
    this.back_button.setAttribute('aria-label', this.labels.back || '');
    this.back_button.classList.remove('hidden');       // whether it is on show is the layout's to say (client.css)
    this.back_button.onclick = function () {
      if (PBE.app && PBE.app.lobby && PBE.app.lobby.home) PBE.app.lobby.home();
    };
    this.battle_more = this.byId('battle_more');
    this.battle_more.innerHTML = PBE.setup.icon('more', 'currentColor', 18);
    this.battle_more.setAttribute('aria-label', this.labels.more || '');
    this.battle_more.onclick = function () { self.menu_toggle(); };
    this._menu_outside = function (event) {           // a press anywhere else shuts the menu, and the log's shade the log
      var target = event.target, inside, on_more;
      if (self._log_swallow) {                        // the click of the finger that let go of the log (_log_gesture)
        self._log_swallow = false;
        return;
      }
      if (self.root.classList.contains('log-open') && target === self.root) self.log_open(false);
      if (!self.menu_is_open) return;
      inside = self.battle_menu.contains ? self.battle_menu.contains(target) : true;
      on_more = target === self.battle_more || (self.battle_more.contains && self.battle_more.contains(target));
      if (!inside && !on_more) self.menu_shut();
    };
    this._on_key = function (event) {
      if (event.key !== 'Escape' && event.keyCode !== 27) return;
      if (self.menu_is_open) self.menu_shut();
      else if (self.root.classList.contains('log-open')) self.log_open(false);
    };
    if (root.document.addEventListener) {
      root.document.addEventListener('click', this._menu_outside);
      root.document.addEventListener('keydown', this._on_key);
    }

    // the menu of the battle: Connect, Forfeit, Rematch and Replay, behind the "more" figure while the battle is
    // on, in the toolbar once it is over (_sync_menu; client.css .menu-pop).  A window of a replay has none but
    // its Replay/Stop (the lobby's row of the replay asks for the file: app.js start, open_replay here)
    this.connect_button = this.byId('connect_button');
    this.connect_button.onclick = function () { self.toggle_connection(); };
    this.connect_button.classList.toggle('hidden', !this.online);   // setVisible(self.online)

    this.surrender_button = this.byId('surrender_button');
    this.surrender_button.onclick = function () { self.on_surrender_clicked(); };
    this.rematch_button = this.byId('rematch_button');
    this.rematch_button.onclick = function () { self.on_rematch_clicked(); };
    this.replay_button = this.byId('replay_button');
    this.replay_button.onclick = function () { self.on_replay_clicked(); };
    this.battle_menu = this.byId('battle_menu');

    this.log = this.byId('log_view');            // the paragraphs; #log is the frame around it
    // The log follows the battle -- it goes to its end as lines come -- unless its reader scrolled back into the
    // history to read it: then it stays where they put it, and the pill at the foot of the log says how many lines
    // came since and goes to the latest when pressed (_log_follow; client.css .log-new).
    this.log_new = this.byId('log_new');
    this._log_new = 0;
    this._log_reading = false;
    this.log_clear();
    this.log_new.onclick = function () { self._log_to_end(); };
    this.log.addEventListener('scroll', function () { self._log_moved(); });

    // the last lines of the log and the way to the whole of it (a phone: client.css .live-log), the log's own cross
    this.live_lines = this.root.querySelector('.ll-lines');
    this.live_round = this.root.querySelector('.ll-round');
    this.log_round = this.root.querySelector('.log-round');
    open = this.byId('live_open');
    open.onclick = function () { self.log_open(true); };
    // The log's own way out: a button that says so -- the window's word for closing (ui/format.py LABELS, written
    // into .log-shut-word by _write_labels) and the figure -- as large as a finger (client.css .log-close on a
    // phone).  The figure alone was not found on a phone (the user's trial of 2026-12-12).
    shut = this.byId('log_close');
    shut.insertAdjacentHTML('afterbegin', PBE.setup.icon('cross', 'currentColor', 14));
    shut.setAttribute('aria-label', this.labels.close || '');
    shut.onclick = function () { self.log_open(false); };
    this.byId('live_log').onclick = function () { self.log_open(true); };
    this._log_gesture();

    this.cond_panel = this.byId('cond_panel');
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
    // starts above the name; if wider than the room to the right of it, grows left instead, as in the
    // client, where it never comes nearer than 6px to the three buttons of the animations and never covers
    // the round badge (_anchors; in the page those stand in the toolbar, and the room is the client's)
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
      // a move card's two lines, and the line break between them that the text of the button keeps (_set_move_text);
      // the second line's own text (the PP) is in .m-pp, that the type and the category the style sheet puts
      // before it (client.css .m-sub) are ordered round it without being in the text of the button
      this.moves[i].textContent = '';
      if (root.document.createElement && this.moves[i].appendChild) {
        name = root.document.createElement('span');
        name.className = 'm-name';
        sub = root.document.createElement('span');
        sub.className = 'm-sub';
        pp = root.document.createElement('span');
        pp.className = 'm-pp';
        sub.appendChild(pp);
        this.moves[i].appendChild(name);
        this.moves[i]._move_parts = [name, sub, root.document.createTextNode(''), pp];   // the line break comes with a second line
        this.moves[i].appendChild(this.moves[i]._move_parts[2]);
        this.moves[i].appendChild(sub);
      }
      this.moves[i].onclick = this._move_click(i);
      this._style_move(this.moves[i], 'idle', null);
    }

    // Mega and Z-Move are two small switches at the right of the moves' title (client.css .power; in the
    // client's window they are two upright buttons in a column beside the moves): one press chooses the
    // power the move clicked next is given.  Each holds the mark of its power: the picture of the stone the
    // Pokémon on the field holds where the assets carry one (_power_stone), else the assets' powers/mega.png
    // and z.png with the power's name beside it; where the assets are not, the switch says its name only.
    // On show only where the one on the field can take the power (_sync_powers).  The name and the state are
    // in the tooltip (_set_power).
    this.mega = this.byId('mega');
    this.z_move = this.byId('z_move');
    this._power_mark(this.mega, 'mega.png', 'Mega', 'Mega Evolution',
                     ': press, then click the move that is to use it.', 'Mega');
    this._power_mark(this.z_move, 'z.png', 'Z-Move', 'Z-Move',
                     ': press, then click a move that can become a Z move.', 'Z');
    this.mega.onclick = function () { self._press_power(self.mega, self.z_move); };
    this.z_move.onclick = function () { self._press_power(self.z_move, self.mega); };
    this.powers_box = this.byId('powers_box');
    this._sync_powers(null, null);

    this.pkm_switch = [];
    this.slot_icon = [];
    this.slot_text = [];
    this.slot_bar = [];
    this.slot_tag = [];
    this.slot_lock = [];
    for (i = 0; i < 6; i++) {
      var button = this.byId('pkm_switch_' + i);
      this.pkm_switch.push(button);
      this.slot_icon.push(button.querySelector('img'));
      this.slot_text.push(button.querySelector('.txt'));
      this.slot_bar.push(button.querySelector('.bar i'));       // the card's HP bar (.bar), its tag of status (.tag)
      this.slot_tag.push(button.querySelector('.tag'));          // and the mark of one that cannot be switched out
      this.slot_lock.push(button.querySelector('.lock'));       // (.lock): _slot_card
      button.onclick = this._switch_click(i);
    }
    // the figure before the team's title: a Poké Ball (setup.js icon `pokeball`) and no box of its own --
    // the title's word is the window's (data-label, _write_labels); its tooltip names the row
    this.switch_label = this.byId('switch_label');
    this.switch_label.innerHTML = PBE.setup.icon('pokeball', 'currentColor', 14);
    U.setTip(this.switch_label, 'Switch');
    // the moves' title has a figure before its word too: two swords crossed, the lobby's figure of a battle (the
    // user's word of 2026-12-13) -- as the team's, nothing to press, and its tooltip names the row
    this.moves_label = this.byId('moves_label');
    this.moves_label.innerHTML = PBE.setup.icon('battle', 'currentColor', 14);
    U.setTip(this.moves_label, 'Moves');

    this._hp_anim_my = null;
    this._hp_anim_foe = null;
    this._prev_my_field_key = null;
    this._prev_my_field_alive = false;
    this._prev_foe_field_key = null;
    this._prev_foe_field_alive = false;
    this._my_ko_cleared = true;
    this._foe_ko_cleared = true;
    this._my_ko_pending = null;
    this._foe_ko_pending = null;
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
    this._sync_cond();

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
    // the field's canvas is measured by the room it is given: a ResizeObserver of the room and of the box it
    // stands in fits it again.  Both, because once the field is fitted the style sheet pins the room's size to
    // the field's (client.css #window.fitted .field-room): the room then no longer changes when the window
    // does, and the observer of the room alone never spoke again -- a resized browser left the picture at its
    // first size (the user's word of 2026-12-12, late).  The box is the grid's cell: it moves with the window
    // in every layout that fits the field (a phone held upright does not fit it, and there _fit_field leaves).
    this.field_box = this.byId('field_box');
    this.field_room = this.byId('field_room');
    this._field_watch = root.ResizeObserver ? new root.ResizeObserver(function () { self._fit_field(); }) : null;
    this._field_s = null;
    this._set_layout();
    this._sync_menu();
    // The strip of the field's states is watched too: on a desk it stands under the field and takes of its
    // height (--states-take-room), and when it is shown, hidden or grown to another line the box's own size does
    // not change -- the field was not fitted again, its room kept the height of a moment before, and the strip
    // stood over the moves' title (the user's word of 2026-12-13: a state set in fullscreen).
    if (this._field_watch) {
      this._field_watch.observe(this.field_room);
      this._field_watch.observe(this.field_box);
      if (this.cond_panel) this._field_watch.observe(this.cond_panel);
    }
  };

  // Which layout the screen has (app.js fit: <html data-layout>) and what follows for the window: laid out for a
  // phone held upright, the field's widgets are blocks of their own and are not scaled (compact); elsewhere the
  // field is the client's canvas.  fit() says so when the screen turns (relayout).
  ClientUI.prototype._set_layout = function () {
    this.layout = (PBE.app && PBE.app.layout) ? PBE.app.layout() : 'desktop';
    this.compact = this.layout === 'tall';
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
    this._set_mode(this._tier_label(setup.team));
    if (this.fx) this.fx.arm();                     // says first whether the page animates (web/fx.js)
    this.client.start_local_battle(setup.team, setup.ai_level);
  };

  // ---- the chrome round the field: the toolbar, the menu, the last lines of the log (2026-12-12) ----------

  // What the toolbar says of the battle's mode: the tier the teams were set up for, as the lobby's list has it
  // (TeamChoice.tier is the tier's name; /api/config tiers its label), or a word of the window's own (online, a
  // replay) -- the words are the window's (ui/format.py LABELS).
  ClientUI.prototype._tier_label = function (team) {
    var tiers = (PBE.config && PBE.config.tiers) || [], name = team ? team.tier : null, i;
    for (i = 0; i < tiers.length; i++) {
      if (tiers[i].name === name) return (this.labels.tier_prefix || '') + tiers[i].label;
    }
    return '';
  };

  ClientUI.prototype._set_mode = function (text) {
    this.mode_label.textContent = text || '';
  };

  // The words of the window's chrome (ui/format.py LABELS, with the page's tables): what an element with
  // data-label says.  Written once, when the window is built.
  ClientUI.prototype._write_labels = function () {
    if (!this.root.querySelectorAll) return;
    this.root.querySelectorAll('[data-label]').forEach(function (one) {
      one.textContent = this.labels[one.getAttribute('data-label')] || '';
    }, this);
  };

  // Whether the menu of the battle is no menu: the battle is over and Rematch and Replay stand in the toolbar
  // (client.css #window.over); a window of a replay, and a window while it replays its battle, have Replay/Stop
  // there.  Otherwise it is a list under the "more" figure, open while menu_is_open.  Said again wherever the
  // state of its buttons may have changed.
  ClientUI.prototype._sync_menu = function () {
    var over = !this.replay_only && this.surrender_button.disabled && !this.rematch_button.disabled;
    var inline = over || this.replay_only || !!this._replay_active;
    this.root.classList.toggle('over', over);
    this.root.classList.toggle('replay-only', this.replay_only);
    this.root.classList.toggle('replaying', !!this._replay_active);
    if (inline) {
      this.battle_menu.classList.remove('hidden');   // it stands in the toolbar, open or not
      this.menu_shut();
    } else if (!this.menu_is_open) {
      this.battle_menu.classList.add('hidden');
    }
  };

  ClientUI.prototype.menu_shut = function () {
    var inline = this.root.classList.contains('over') || this.replay_only || !!this._replay_active;
    this.menu_is_open = false;
    this.battle_more.setAttribute('aria-expanded', 'false');
    if (!inline) this.battle_menu.classList.add('hidden');
  };

  ClientUI.prototype.menu_toggle = function () {
    if (this.menu_is_open) {
      this.menu_shut();
      return;
    }
    this.menu_is_open = true;
    this.battle_menu.classList.remove('hidden');
    this.battle_more.setAttribute('aria-expanded', 'true');
  };

  // The two powers are on show only where the one on the field can take them (view.masks.mega, view.masks.z:
  // true while it holds the stone, whatever is asked), and grey while they cannot be used now (_set_power).
  ClientUI.prototype._sync_powers = function (on_field, masks) {
    var mega = !this.replay_only && !!(on_field && masks && masks.mega);
    var z = !this.replay_only && !!(on_field && masks && masks.z && masks.z.some(Boolean));
    this.mega.classList.toggle('hidden', !mega);
    this.z_move.classList.toggle('hidden', !z);
    this.powers_box.classList.toggle('hidden', !(mega || z));
  };

  // The states of the field: a row that has nothing is not on show, and the strip neither where none has
  // (client.css .empty).  _set_tokens_label says of each row whether it is empty.
  ClientUI.prototype._sync_cond = function () {
    var rows = [this.cond_field, this.cond_my, this.cond_foe], any = false, i, empty;
    for (i = 0; i < rows.length; i++) {
      empty = rows[i]._empty !== false;            // nothing said of the row yet: as empty
      any = any || !empty;
      if (rows[i].parentNode.classList) rows[i].parentNode.classList.toggle('empty', empty);
    }
    this.cond_panel.classList.toggle('empty', !any);
  };

  // The two lines of a move card: its name and what follows it (the PP), each its own element (.m-name, .m-sub
  // with the PP in .m-pp), the line break between them kept -- the text of the button is what the view model says,
  // as the client's is.  ``info`` is the move's type and category (the view model since 2026-12-12:
  // ``'Ground · Physical'``): it is kept as data of the second line and put before the PP by the style sheet
  // (client.css .m-sub -- the type named in the colour of ui/format.py type_ink and the category after it, on a
  // card wide enough for both; the category only, data-short, on one that is not), so that the text of the button
  // is not changed by it (the user's trial of 2026-12-12: the type's name in its colour).
  ClientUI.prototype._set_move_text = function (button, text, info) {
    var parts = button._move_parts, cut, sub, pair;
    if (!parts) {
      button.textContent = text;
      return;
    }
    cut = text.indexOf('\n');
    parts[0].textContent = cut < 0 ? text : text.slice(0, cut);
    parts[3].textContent = cut < 0 ? '' : text.slice(cut + 1);
    parts[2].nodeValue = cut < 0 ? '' : '\n';       // a card of one line (a blank one) has no line break, as the client's button
    sub = parts[1];
    if (info) {
      pair = info.split(' \u00b7 ');
      sub.setAttribute('data-info', info);
      sub.setAttribute('data-short', pair[pair.length - 1]);
      sub.setAttribute('data-type', pair[0]);
      sub.setAttribute('data-cat', pair.length > 1 ? pair[1] : '');
    } else if (sub.removeAttribute) {
      sub.removeAttribute('data-info');
      sub.removeAttribute('data-short');
      sub.removeAttribute('data-type');
      sub.removeAttribute('data-cat');
    }
  };

  // What a team card shows beside its text (2026-12-12): its HP bar as wide as the HP is full, in the colour the
  // view model gives the slot (``hp``; ``colour``), its status condition as a tag (``status``: BRN, PAR ...; the
  // style sheet colours each), and on the one on the field, where it cannot be switched out while a move is asked
  // for, the mark of a lock whose hover text says why (``lock``).  ``slot`` null: the card is cleared.
  ClientUI.prototype._slot_card = function (i, slot) {
    var bar = this.slot_bar[i], tag = this.slot_tag[i], lock = this.slot_lock[i], hp, word;
    if (!bar) return;
    if (!slot) {
      slot = {hp: 0, status: '', lock: ''};
    }
    hp = Math.max(0, Math.min(1, +slot.hp || 0));
    bar.style.width = (Math.round(hp * 1000) / 10) + '%';
    word = slot.status || '';
    tag.textContent = word;
    tag.classList.toggle('hidden', !word);
    if (word) tag.setAttribute('data-status', word.toLowerCase()); else tag.removeAttribute('data-status');
    this.pkm_switch[i].classList.toggle('tagged', !!word);     // said for the style sheet and the probes
    lock.classList.toggle('hidden', !slot.lock);
    U.setTip(lock, slot.lock || '');
  };

  // The field is one canvas where its widgets keep the client's places (client.css #field): scaled to the room
  // it has, as large as fits and never cropped -- the height of the field's box (less the states of the field
  // where they stand under it) and the width its column may take say how (a desk's and a phone on its side; it
  // grows with the screen as far as that width and height let it, no cap of its own any more: the user's word of
  // 2026-12-12 evening was that a big screen's picture stayed small while the window grew), 1 where the widgets
  // are blocks of their own (a phone held upright).  Once the field is fitted, its room is as large as the field
  // is and no larger
  // (client.css #window.fitted .field-room), so that the dark of the room is never seen beside or under the
  // picture (the user's trial of 2026-12-12: two black bands beside the field on a wide screen), and its column is
  // as wide as the field: --fw (px) and the class "fitted" on the window say both to the style sheet.  The room is
  // not asked how large it may be -- a room as large as its field could never grow again: the height is the box's,
  // the width the window's, less what the style sheet says the other column keeps (--log-min) and at most its
  // share of it (--field-share).  The scale is the box's --s; where it changed, the animations are told where
  // things stand again (web/fx.js layout).
  ClientUI.prototype._fit_field = function () {
    var room = this.field_room, box = this.field_box, cs, whole, w, h, s, i, one, sides;
    if (!room || !box || !room.clientWidth || !box.clientWidth) return;
    if (this.compact) {
      s = 1;
      this.root.classList.remove('fitted');
    } else {
      cs = root.getComputedStyle(box);
      var rs = root.getComputedStyle(this.root);      // the window's padding and columns' gap: they are the grid's,
                                                      // and the box (a flex column of its own) says none of them --
                                                      // whole was read off the box and ran 34px too wide, past the
                                                      // log's least (found at 1024 x 768, 2026-12-13)
      whole = this.root.clientWidth - (parseFloat(rs.paddingLeft) || 0) - (parseFloat(rs.paddingRight) || 0)
              - (parseFloat(rs.columnGap) || 0);
      w = Math.max(Math.min(whole * (parseFloat(cs.getPropertyValue('--field-share')) || 0.76),
                            whole - (parseFloat(cs.getPropertyValue('--log-min')) || 0)), 1);
      h = box.clientHeight;
      if (this.cond_panel && cs.getPropertyValue('--states-take-room') === 'yes') {
        h -= this.cond_panel.offsetHeight + (parseFloat(cs.rowGap) || 0);
      }
      // Whatever else stands over the room in the box takes of the height as much -- its own height, its margins
      // and the gap of a row: a theme's banner (Ember's is the first thing in the box, web/arena.js banner_place:
      // 50 and 10 of margins).  The client's own box has the room first, and nothing is taken there.  (The
      // banner's 68 were not taken until 2026-12-23: the room stood under the "Moves" title on a desk.)
      for (i = 0; i < box.children.length && box.children[i] !== room; i++) {
        one = box.children[i];
        if (one === this.cond_panel) continue;
        sides = root.getComputedStyle(one);
        h -= one.offsetHeight + (parseFloat(cs.rowGap) || 0) + (parseFloat(sides.marginTop) || 0) + (parseFloat(sides.marginBottom) || 0);
      }
      s = h > 0 ? Math.min(w / 600, h / 370) : 1;
      s = Math.floor(s * 1000) / 1000;
      this.root.style.setProperty('--fw', (Math.floor(600 * s * 10) / 10) + 'px');
      this.root.classList.add('fitted');
    }
    if (s === this._field_s) return;
    this._field_s = s;
    box.style.setProperty('--s', String(s));
    if (this.fx) this.fx.layout();
  };

  // The whole log, open on a phone, is shut by a drag too: its head drawn down where the log is a sheet over the
  // foot of the page (a phone held upright), drawn to the left where it is a panel over the field (on its side) --
  // the way a sheet is shut that has no edge in sight (the user's trial of 2026-12-12: no way out was found).  The
  // log follows the finger from its head (the grip on it, client.css .log-grip); let go LOG_DRAG px along the way
  // out or further, and it is shut; nearer, and it comes back.  A press that does not drag is a press as before.
  ClientUI.prototype._log_gesture = function () {
    var self = this, log = this.byId('log'), head = log && log.querySelector('.log-head'), drag = null;
    if (!head || !head.addEventListener) return;

    function along(event) {          // how far along the way out the finger is (px; 0 before it sets out)
      var far = drag.axis === 'y' ? event.clientY - drag.from : drag.from - event.clientX;
      return Math.max(0, far);
    }
    function letGo(event) {
      var shutIt;
      if (!drag || event.pointerId !== drag.id) return;
      shutIt = !!drag.held && drag.far >= LOG_DRAG;
      drag = null;
      log.style.transition = '';
      log.style.transform = '';
      if (shutIt) {
        self._log_swallow = true;    // the click of this finger lands on what is under the log: not a press on the shade
        self.log_open(false);
      }
    }
    head.addEventListener('pointerdown', function (event) {
      if (!self.root.classList.contains('log-open') || event.button > 0
          || (event.target.closest && event.target.closest('button'))) return;
      drag = {id: event.pointerId, axis: self.compact ? 'y' : 'x', from: self.compact ? event.clientY : event.clientX,
              far: 0, held: false};
    });
    head.addEventListener('pointermove', function (event) {
      if (!drag || event.pointerId !== drag.id) return;
      if (!drag.held) {
        if (along(event) < 6) return;               // not a drag yet
        drag.held = true;
        log.style.transition = 'none';
        if (head.setPointerCapture) head.setPointerCapture(drag.id);
      }
      drag.far = along(event);
      log.style.transform = drag.axis === 'y' ? 'translateY(' + drag.far + 'px)' : 'translateX(' + (-drag.far) + 'px)';
    });
    head.addEventListener('pointerup', letGo);
    head.addEventListener('pointercancel', letGo);
  };

  // The whole log is a sheet over a phone's page (client.css #window.log-open): open (the last lines of it, or
  // the log's own button), or shut (its button, a drag of its head, a press outside it, Escape).  On a desk the
  // log is a column and nothing opens.
  ClientUI.prototype.log_open = function (on) {
    on = !!on;
    this.root.classList.toggle('log-open', on);
    if (on) this.log_scroll_end();
  };

  // The turn prompt of a window that was cleared and has no message yet (flush_ui): by the mode of the window,
  // as the server words it (/api/config cleared_prompt: ui/presenter.py).  The wording of every other moment
  // comes with the messages -- the prompt of a message in its view model, and in ``prompts`` those of the moments
  // between two messages (after an answer, a replay, the end of a replay).
  ClientUI.prototype._cleared_prompt = function () {
    return (PBE.config.cleared_prompt || {})[this.online ? 'online' : 'offline'] || {kind: 'idle', text: ''};
  };

  // ``prompt`` is ``{kind, text}``: the kind says how it looks (F.promptLook), the page sees that the wording
  // fits the room it has.
  ClientUI.prototype._refresh_prompt = function (prompt) {
    this._prompt = prompt;
    this.prompt_label.textContent = prompt.text;
    this.prompt_label.classList.toggle('hidden', !prompt.text);
    // Fonts differ between machines (the Windows one is narrow, a fallback may not be):
    // step the size down until the wording fits, rather than clipping it.
    var look = F.promptLook(prompt.kind);
    this.prompt_label.style.color = look[0];
    this.prompt_label.style.borderColor = look[1];
    this.prompt_label.style.backgroundColor = look[2];
    // The client's label is 270 wide, and its font steps down from ten points until the wording fits.  Here the
    // label is as wide as the toolbar's middle (client.css .turn-prompt), measured while it is shown: the wording
    // fits that room, and no larger than the client's -- a phone held upright starts at nine points.
    var shown = !this.prompt_label.classList.contains('hidden');
    var pt = this.compact ? 9 : 10;
    var room = shown ? Math.min(this.prompt_label.offsetWidth || 270, 270) : 270;
    while (true) {
      this.prompt_label.style.fontSize = U.ptPx(pt) + 'px';
      // six points is the floor (pending issue 146: seven still overflowed at 320 CSS px); below it
      // the style sheet's ellipsis takes over instead of the window scrolling sideways
      if (U.measure(prompt.text, U.fontOf(this.prompt_label)) + 22 <= room || pt <= 6) break;
      pt -= 0.5;
    }
    this._prompt_pt = pt;
  };

  // fit() laid the window out another way, or the screen turned: what was written for the room
  // it had is written again for the room it has.  The states are not looked at again for it.
  ClientUI.prototype.relayout = function () {
    var i;
    if (PBE.arena) PBE.arena.dock(this);           // a desk's top bar follows the window on show (web/arena.js)
    this._set_layout();
    for (i = 0; i < this.pkm_switch.length; i++) {
      if (this._slot_lines[i]) this._set_switch_slot_text(this.pkm_switch[i], this._slot_lines[i][0], this._slot_lines[i][1]);
    }
    this._apply_field_caption_label(this.myPivotCaption, this._caption_of.my);
    this._apply_field_caption_label(this.foePivotCaption, this._caption_of.foe);
    this._anchors();
    this._set_pivot_badges(this.myPivotBadges, this._badge_of.my);
    this._set_pivot_badges(this.foePivotBadges, this._badge_of.foe);
    this._refresh_prompt(this._prompt);
    if (this.fx) this.fx.layout();                  // where the animations stand (web/fx.js)
    this._hp_relaid();                              // the bars are so many pixels of a track whose width may have changed
    this._fit_field();
  };

  // The bars are so many pixels of their tracks (``_hp_apply_bar``): where a Pokémon is on the field and its bar is
  // not walking, the bar is set again from the percentage shown -- the track was made another width by a layout, or
  // the page said anew how much room the number beside the bar takes (web/arena.js plates)
  ClientUI.prototype._hp_relaid = function () {
    var self = this;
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
  // instead, so that it never passes 458: until the redesign of 2026-12-12 the client's window had the three
  // buttons of the animations at 464, at the top right of the field, and its round badge ending at 272.  Both
  // stand in the toolbar since; the limits are kept: the field is the client's picture, unaltered.
  // Beside the Pokémon such a row is at most 182 wide.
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
    // the track is the client's 150, as the page's is; laid out for a phone it is as wide as its column.  The bar
    // fills it less a frame of 2 on either side and the room of the percentage at its right (50: the number is
    // outside the bar, since 2026-12-12), so 96 of the client's.  A theme's plate is wider and its number larger:
    // where the page says of a track how much room its number takes (data-hp-room, web/arena.js plates), the bar
    // leaves that (2026-12-23: the full bar of the themes stood under the number)
    var room = parseFloat(track.getAttribute && track.getAttribute('data-hp-room')) || 54;
    var w = clamp01(hp_perc) * Math.max(0, track.offsetWidth - room);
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
  // gets a label "finish" before the next one.  A faint tween cut short keeps the clear it
  // owed (pending issue 153): cut at its end -- the bar visually empty -- the clear happens
  // at once; cut midway it stays owed (_my_ko_pending) and the next look at a zero target
  // pays it.
  ClientUI.prototype._stop_hp_anim = function (side, flush) {
    var disp_attr = side === 'my' ? '_my_hp_display_perc' : '_foe_hp_display_perc';
    var anim_attr = side === 'my' ? '_hp_anim_my' : '_hp_anim_foe';
    var pend_attr = side === 'my' ? '_my_ko_pending' : '_foe_ko_pending';
    var anim = this[anim_attr];
    var ko = anim !== null ? anim._ko_clear : null;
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
    if (ko) {
      if (this[disp_attr] <= 1e-6) ko();
      else this[pend_attr] = ko;
    }
  };

  ClientUI.prototype._finish_my_ko_hp_anim = function () {
    this._stop_hp_anim('my');
    this._my_ko_pending = null;
    this._my_hp_display_perc = 0.0;
    this.change_movie(true, 'none');
    this._clear_side('my');
    this._my_ko_cleared = true;
  };

  ClientUI.prototype._finish_foe_ko_hp_anim = function () {
    this._stop_hp_anim('foe');
    this._foe_ko_pending = null;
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
    var pend_attr = side === 'my' ? '_my_ko_pending' : '_foe_ko_pending';
    var parts = this._hp_side(side);
    target_perc = clamp01(target_perc);

    if (identity_changed) {
      this._stop_hp_anim(side);
      this[pend_attr] = null;          // another Pokémon: the old clear is not owed any more
      this[disp_attr] = target_perc;
      this._hp_apply_bar(side, parts.track, parts.bar, target_perc, this._hp_zone_rgb(target_perc), true);
      return;
    }

    this._stop_hp_anim(side, true);
    var start_perc = this[disp_attr];
    if (Math.abs(start_perc - target_perc) < 1e-6) {
      if (zero_finish_callback && target_perc <= 1e-9) zero_finish_callback();
      else if (target_perc <= 1e-9 && this[pend_attr]) {   // an interrupted faint tween left it owed
        var owed = this[pend_attr];
        this[pend_attr] = null;
        owed();
      }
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
      self[pend_attr] = null;
      self[disp_attr] = target_perc;
      self._hp_apply_bar(side, parts.track, parts.bar, target_perc, self._hp_zone_rgb(target_perc), true);
      if (zero_finish_callback && target_perc <= 1e-9) zero_finish_callback();
    });
    if (zero_finish_callback && target_perc <= 1e-9) {
      anim._ko_clear = zero_finish_callback;   // the tween carries its clear (issue 153)
    }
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

  // ---- what the server sends: apply() --------------------------------------------------

  // What the window was asked lasts until it is told otherwise (Client_UI.present): a message says it only when
  // it asks.  Kept for waits() and by the tool of the dumps; what is lit is the view model's.
  ClientUI.prototype._keep_ask = function (action_required) {
    if (action_required) this.action_required = action_required;
  };

  ClientUI.prototype.apply = function (view, prompts) {
    // Set a view model onto the controls: a port of Client_UI.apply (ui/battle_window.py).  What is the page's own is
    // done here and nothing else.  Of the two edges of a Pokémon on the field -- it just came out, it just fainted --
    // the page is the one to know: they are what was on the field when the window was last set, and a beat cut short
    // sets it at once to the state at the beat's end, which the server cannot know (the desktop's presenter is fed
    // exactly what its window is shown).
    var self = this, i, ro = this.replay_only;
    if (prompts) this._prompts = prompts;

    this.round_label.textContent = 'Round ' + view.round;

    // the same field-wide list the condition panel shows, for hovering the badge
    U.setTip(this.round_label, view.round_tip);
    var rows = [this.cond_field, this.cond_my, this.cond_foe];
    for (i = 0; i < rows.length; i++) this._set_tokens_label(rows[i], tokensOf(view.cond[i]), F.COND_EMPTY_HTML, false);
    this._sync_cond();

    // show pivots
    var my = view.my, my_field_key = my.field, my_alive = !!my.alive;
    // (a list indexed with -1, before the first switch-in, is its last item in Python)
    var my_changed = !this._same_key(my_field_key, this._prev_my_field_key);
    if (my_changed) this._my_ko_cleared = false;
    var my_faint_edge = !!(my_field_key && !my_alive && this._prev_my_field_alive &&
                           this._same_key(this._prev_my_field_key, my_field_key));
    var anim_my_running = this._hp_anim_my !== null;
    var show_my_pivot = !!(my_field_key &&
      (my_alive || (!this._my_ko_cleared && (my_faint_edge || anim_my_running))));
    var my_hp_identity_changed = !this._same_key(my_field_key, this._last_my_hp_field_key);

    if (show_my_pivot) {
      this.z_mask = view.masks.z;
      this.move_mask = view.masks.move;

      this.change_movie(true, my.sprite);

      U.setTip(this.myPivot, my.tip);
      this._apply_field_caption_label(this.myPivotCaption, my.caption);
      this._set_track(this.myPivotMaxHP, true);
      // a fainting Pokémon keeps its sprite until the HP bar runs out, but has nothing left to show
      this._set_pivot_badges(this.myPivotBadges, my_alive ? my.badges : null);

      if (my_alive) {
        this._update_pivot_hp_bar('my', my.hp, my_hp_identity_changed);
      } else if (my_faint_edge) {
        if (this._my_hp_display_perc <= 1e-6) {
          this._finish_my_ko_hp_anim();
        } else {
          this._update_pivot_hp_bar('my', 0.0, false, this._finish_my_ko_hp_anim.bind(this));
        }
      }
    } else {
      this._stop_hp_anim('my');
      this._my_ko_pending = null;        // the side is gone: nothing is owed any more
      this.z_mask = [false, false, false, false];
      this.change_movie(true, 'none');
      this._clear_side('my');
    }

    this._last_my_hp_field_key = my_field_key;
    this._prev_my_field_key = my_field_key;
    this._prev_my_field_alive = my_alive;

    var foe = view.foe, foe_field_key = foe.field, foe_alive = !!foe.alive;
    var foe_changed = !this._same_key(foe_field_key, this._prev_foe_field_key);
    if (foe_changed) this._foe_ko_cleared = false;
    var foe_faint_edge = !!(foe_field_key && !foe_alive && this._prev_foe_field_alive &&
                            this._same_key(this._prev_foe_field_key, foe_field_key));
    var anim_foe_running = this._hp_anim_foe !== null;
    var show_foe_pivot = !!(foe_field_key &&
      (foe_alive || (!this._foe_ko_cleared && (foe_faint_edge || anim_foe_running))));
    var foe_hp_identity_changed = !this._same_key(foe_field_key, this._last_foe_hp_field_key);

    if (show_foe_pivot) {
      this.change_movie(false, foe.sprite);
      U.setTip(this.foePivot, foe.tip);
      this._apply_field_caption_label(this.foePivotCaption, foe.caption);
      this._set_track(this.foePivotMaxHP, true);
      this._set_pivot_badges(this.foePivotBadges, foe_alive ? foe.badges : null);

      if (foe_alive) {
        this._update_pivot_hp_bar('foe', foe.hp, foe_hp_identity_changed);
      } else if (foe_faint_edge) {
        if (this._foe_hp_display_perc <= 1e-6) {
          this._finish_foe_ko_hp_anim();
        } else {
          this._update_pivot_hp_bar('foe', 0.0, false, this._finish_foe_ko_hp_anim.bind(this));
        }
      }
    } else {
      this._stop_hp_anim('foe');
      this._foe_ko_pending = null;       // the side is gone: nothing is owed any more
      this.change_movie(false, 'none');
      this._clear_side('foe');
    }

    this._last_foe_hp_field_key = foe_field_key;
    this._prev_foe_field_key = foe_field_key;
    this._prev_foe_field_alive = foe_alive;

    // a live message says how the battle stands; one that is replayed does not touch what the battle said
    if (view.buttons !== null && !ro) {
      var flags = view.flags;
      this._battle_started = flags.started;
      this._battle_over = flags.over;
      this._replay_done = false;
      this._battle_aborted = flags.aborted;
    }
    // inputs stay locked once the battle is over, or was stopped before a result
    var ended = view.ended;

    // show my moves
    for (i = 0; i < this.moves.length && i < view.moves.length; i++) {
      var move = view.moves[i], button = this.moves[i];
      button.classList.remove('bold');            // setBold(moves[i], False)
      this._set_move_text(button, move.text, move.info);
      if (move.tip !== null) U.setTip(button, move.tip);   // null: the tooltip stays as it is
      this._style_move(button, move.colour ? 'typed' : 'idle', move.colour);
      if (!ro) this._move_colors[i] = move.colour;
      if (move.enabled !== null) button.disabled = !move.enabled;   // nothing asked: the button stays as it is
    }

    // The powers can be used while a move is asked and the one on the field can take it.  (While the
    // turn is being played -- a state comes with every beat and nothing is asked -- they stay grey, as the
    // moves stay disabled; they used to come back enabled between the beats, which nobody saw in a
    // tick box and is plain in a button that turns blue.)
    this._set_power(this.mega, false, view.powers.mega);
    this._set_power(this.z_move, false, view.powers.z);
    // the stone the one on the field holds is the mark of the powers it can be given (_power_stone)
    this._power_stone(this.mega, my_field_key ? view.powers.stone : null);
    this._power_stone(this.z_move, my_field_key ? view.powers.stone : null);
    this._sync_powers(my_field_key, view.masks);

    for (i = 0; i < this.pkm_switch.length && i < view.switch.length; i++) {
      var slot = view.switch[i], slot_button = this.pkm_switch[i];
      slot_button.disabled = !slot.enabled;
      U.setTip(slot_button, slot.tip);
      this._style_slot(slot_button, slot.colour);
      this._slot_card(i, slot);
      // the server leaves the picture empty when the assets have no icon for the name (a form
      // gets its species' icon there, an entry that is not a picture none: pending issue 100)
      var icon = slot.picture ? 'assets/icon/' + slot.picture : '';
      if (icon) {
        if (this.slot_icon[i].getAttribute('src') !== icon) this.slot_icon[i].setAttribute('src', icon);
      } else if (this.slot_icon[i].hasAttribute('src')) this.slot_icon[i].removeAttribute('src');
    }

    for (i = 0; i < this.pkm_switch.length; i++) this.pkm_switch[i].classList.remove('active');
    // the one on the field is marked for what it is (.active), and cannot be switched to while it is alive
    if (my_alive && my_field_key) this.pkm_switch[my_field_key[0]].classList.add('active');
    if (my_alive && !ended) this.pkm_switch[my_field_key[0]].disabled = true;

    var buttons = view.buttons;            // null while a replay is on: its lock stays as it is
    if (buttons !== null) {
      if (ended) {
        this.disable_buttons();
        this.rematch_button.disabled = !buttons.rematch;
        // Replay can be used where there is one to show
        this.replay_button.disabled = !(buttons.replay && this._replay_snapshots.length > 0);
      } else {
        this.rematch_button.disabled = !buttons.rematch;
        this.replay_button.disabled = !buttons.replay;
      }
      // Forfeit must stay available for the whole battle (incl. online rematch
      // where we never call flush_ui); lock_ui_game_over() disables it at end.
      this.surrender_button.disabled = !buttons.surrender;
    }

    // show my mini teams
    for (i = 0; i < this.mypkm_mini.length && i < view.team.length; i++) {
      var mine = view.team[i];
      this.pkm_switch[i].classList.remove('bold');
      this.pkm_switch[i].classList.toggle('faint', !!mine.faint);    // greyed: one that fainted (.faint)
      this._slot_lines[i] = [mine.name, mine.hp_line];
      this._set_switch_slot_text(this.pkm_switch[i], mine.name, mine.hp_line);
      // the picture of the view model is the file the client loads: the name with '-' for spaces, lower case
      drawThumb(this.mypkm_mini[i].firstElementChild, 'assets/pkm/' + root.encodeURIComponent(mine.picture), mine.faint);
      U.setTip(this.mypkm_mini[i], mine.tip);
    }

    // show foe mini team
    for (i = 0; i < this.foepkm_mini.length && i < view.foe_team.length; i++) {
      var theirs = view.foe_team[i];
      drawThumb(this.foepkm_mini[i].firstElementChild, 'assets/pkm/' + root.encodeURIComponent(theirs.picture), theirs.faint);
      U.setTip(this.foepkm_mini[i], theirs.tip);
    }
    if (PBE.arena) PBE.arena.shown(this, view);    // the other side's team as a theme shows it (web/arena.js): fainted, on the field

    if (this._replay_active) this._apply_replay_playback_lock();
    this._refresh_prompt(view.prompt);
    this._sync_menu();
  };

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
    if (root.getComputedStyle) {
      // The slot is as wide as its card, with the icon its card gives it (2026-12-12: in every layout): the same
      // parts, read off the slot as it is styled (an icon not yet loaded is taken for the most it can be).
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
    label._empty = !tokens.length;                // read by _sync_cond (a row with nothing is not on show)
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
    // Laid out for a phone held upright the row is a block of the name's column, as wide as that column: there
    // the tags wrap to another line where they do not fit (the user's word of 2026-12-21: tags, never the
    // elided pill of a phone) and the style sheet places the row (no left, no width of its own here)
    var column = snug && this.compact;
    if (column) {
      max_w = label.parentNode.clientWidth;
      anchor = 0;
      right_limit = null;
    }
    var avail = snug ? max_w - 20 : 0;
    // a tag is its text with a no-break space on either side (a status badge's HTML has them), two between tags
    var wide = snug ? tokens.map(function (one) { return /&nbsp;/.test(one.html) ? one.shown : '\u00a0' + one.shown + '\u00a0'; }) : [];
    var tagged = snug && (column || U.inkWidth(wide.join('\u00a0\u00a0'), font) + 12 <= avail);   // QFontMetrics::boundingRect().width()
    var text;
    if (tagged) {
      text = F.tokensHtml(tokens, true, column);
    } else if (snug) {
      text = '<span style="color:' + F.C.PLAIN + '">' + U.esc(U.elide(plain, avail, width)) + '</span>';
    } else {
      // A row of the states strip (2026-12-12) is as wide as its tokens, and the style sheet clips it where the
      // strip is narrow (client.css .cond-value).  It was a label of a fixed width, and what did not fit in it
      // was elided here, to its own width -- which is nought while it is empty.
      text = F.tokensHtml(tokens);
    }
    label.innerHTML = text;
    if (!snug) {
      U.setTip(label, F.tokensTip(tokens));
      return;
    }
    if (column) {                          // the column places the row; nothing is left of a desk's pill here
      label.classList.remove('wrapped');
      label.style.left = '';
      label.style.width = '';
      label.classList.remove('hidden');
    } else {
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

  // Status / stat stages / volatiles of the Pokémon on the field as tags, or none: the tokens of the
  // view model (ui/presenter.py ``badges``; the other side's are worked out as the other side's).
  ClientUI.prototype._set_pivot_badges = function (label, tokens) {
    this._badge_of[label === this.myPivotBadges ? 'my' : 'foe'] = tokens || null;
    this._set_tokens_label(label, tokens ? tokensOf(tokens) : [], '', true);
  };

  // What the name tag of a Pokémon on the field shows (none, or '', hides it).  The tag is a fixed
  // 150px wide in two parts: the name at its left edge (.cap-name; a name that does not fit is elided)
  // and the gender and level at its right edge (.cap-rest; they always stay).  The tag's tooltip carries
  // the whole text.  ``caption`` is the view model's: the name, then what follows it (the gender sign
  // and the level), as two pieces (ui/presenter.py ``caption``).  The two parts are the elements':
  // only what they show is written.
  ClientUI.prototype._apply_field_caption_label = function (label, caption) {
    this._caption_of[label === this.myPivotCaption ? 'my' : 'foe'] = caption || null;
    var name_box = label.querySelector('.cap-name'), rest_box = label.querySelector('.cap-rest');
    if (!caption) {
      label.classList.add('off');
      name_box.textContent = '';
      rest_box.textContent = '';
      U.setTip(label, '');
      return;
    }
    var name = caption[0], suffix = caption[1];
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
    this._set_move_text(button, text);
    if (tip !== null) U.setTip(button, tip);
    this._style_move(button, look, rgb);
    if (disabled !== null) button.disabled = disabled;
  };

  ClientUI.prototype._style_move = function (button, look, rgb) {
    button.classList.remove('idle', 'typed', 'chosen', 'bold');
    button.classList.add(look);
    if (rgb) {
      button.style.setProperty('--rgb', rgb);
      button.style.setProperty('--rgb-ink', F.typeInk(rgb));     // the type named in it (client.css .m-sub)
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
  ClientUI.prototype._power_mark = function (button, file, word, name, how, chip) {
    button._power_name = name;
    button._power_how = how;
    button._power_file = file;
    button._power_word = word;
    button._power_chip = chip || '';              // what the switch says beside its mark (.pw-word)
    button._power_stone = null;
    button.setAttribute('aria-label', name);
    U.setTip(button, name);
    this._power_picture(button, file, false);
  };

  // The picture on a power button is the assets' powers/<file>: stretched into the box of the mark (client.css
  // #mega img, #z_move img) where it is the mark itself; fitted into a square box as wide as the button's inside,
  // keeping its proportions, where it is a stone's (the button has .stone then: `#mega.stone img,
  // #z_move.stone img { width: 48px; height: 48px; object-fit: contain; }`; ui/battle_window.py _STONE_BOX is the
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
      var word_box;
      button.textContent = '';
      img = root.document.createElement('img');
      img.alt = '';
      button.appendChild(img);
      word_box = root.document.createElement('span');   // the power's name beside its mark: a switch says what it is
      word_box.className = 'pw-word';
      word_box.textContent = button._power_chip || '';
      button.appendChild(word_box);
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
  // server says of them (power_stones of /api/config, as the desktop asks of the files: ui/battle_window.py
  // _power_stone) -- it is on that button, in the stone's box; where the one on the field holds no such stone,
  // or the assets carry no picture of it, the power's own mark is.  ``key`` is the stone's name as the clients
  // name an item (engine/queries.py item_to_key): the view model's ``powers.stone`` for the one on the field
  // (ui/presenter.py), none where nothing is on the field or it holds no such stone.  Set again where the
  // stone changed only.
  ClientUI.prototype._power_stone = function (button, key) {
    key = typeof key === 'string' ? key : '';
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
    // what it is asked for nothing: waiting for the other seat (the prompts of the message shown last; before the
    // first message, the wording of a cleared window)
    this._refresh_prompt(this._prompts ? this._prompts.sent : this._cleared_prompt());
    this.client.send_action(action_type, item);
  };

  // ---- the battle log: a QTextEdit whose blocks are the paragraphs ---------------------

  ClientUI.prototype.log_clear = function () {
    this.log.textContent = '';                    // QTextEdit.clear(): one empty block
    this._live = [];
    this._live_next = false;                      // no round is waiting to begin
    this._live_round = 0;
    this._live_show();
    this._log_reading = false;                    // nothing in it: its end is where the reader is
    this._log_pill_away();
  };

  // What the log was told last, for a phone (client.css .live-log): the lines of the round the battle is in --
  // not a round's divider nor what the window says of itself ([Status]) -- as many as the box has room for (it
  // keeps at most thirty and is scrolled to them), and the round the log is in.  The round before is gone when
  // the next one says its first line -- not at the divider, or the strip would be blank exactly while the
  // player is choosing (the user's word of 2026-12-21: the strip shows the round only; the whole of it is a
  // press away, client.css .ll-more / battle.js log_open).
  ClientUI.prototype._live_add = function (line) {
    if (!line || /^\[Status\]|^Server:/.test(line)) return;
    if (this._live_next) { this._live = []; this._live_next = false; }
    this._live.push(line);
    if (this._live.length > 30) this._live.shift();
    this._live_show();
  };

  ClientUI.prototype._live_show = function () {
    var self = this;
    if (this.live_round) this.live_round.textContent = this._live_round ? '· Round ' + this._live_round : '';
    if (this.log_round) this.log_round.textContent = this._live_round ? '· Round ' + this._live_round : '';
    if (!this.live_lines || !root.document.createElement) return;
    while (this.live_lines.firstChild) this.live_lines.removeChild(this.live_lines.firstChild);
    this._live.slice(-30).forEach(function (line) {
      var p = root.document.createElement('p');
      p.textContent = line;
      self.live_lines.appendChild(p);
    });
    this.live_lines.scrollTop = this.live_lines.scrollHeight;      // the last lines are at the end of it
  };

  ClientUI.prototype.log_text = function () {
    var lines = [], children = this.log.children, i;
    for (i = 0; i < children.length; i++) lines.push(children[i].textContent);
    return lines.join('\n');
  };

  ClientUI.prototype.log_scroll_end = function () {       // moveCursor(QTextCursor.End)
    this.log.scrollTop = this.log.scrollHeight;
  };

  // The log follows the battle -- it goes to its end as lines come -- unless its reader scrolled back into the
  // history to read it: then it stays where they put it, and the pill at the foot of the log counts the lines they
  // have not seen and goes to the latest when pressed (client.css .log-new; the desktop window's does the same:
  // Client_UI._log_follow).  Until the redesign of 2026-12-12 it went to its end after every message, and the history
  // could not be read while the battle went on.  ``_log_reading`` says where the reader is; the log's scroll event
  // says it again whenever the log is scrolled (_log_moved) -- by the reader, or to its end, which is following again.
  ClientUI.prototype._log_follow = function (added, reading) {
    if (!reading) {
      this.log_scroll_end();
      return;
    }
    var labels = this.labels || {};
    this._log_new += added;
    this.log_new.textContent = (labels.log_new || '{n}').replace('{n}', this._log_new) + ' · ' + (labels.log_jump || '');
    this.log_new.classList.remove('hidden');
  };
  ClientUI.prototype._log_moved = function () {
    this._log_reading = this.log.scrollHeight - this.log.scrollTop - this.log.clientHeight > 1;
    if (!this._log_reading) this._log_pill_away();
  };
  ClientUI.prototype._log_pill_away = function () {
    this._log_new = 0;
    this.log_new.classList.add('hidden');
  };
  ClientUI.prototype._log_to_end = function () {           // the pill was pressed: the log to its end, following from here
    this._log_pill_away();
    this._log_reading = false;
    this.log_scroll_end();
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
    var reading = this._log_reading, before = this.log.childNodes.length;
    var block = this._new_paragraph('');
    var lines = String(text).split('\n');
    block.textContent = lines[0];
    for (var i = 1; i < lines.length; i++) this._new_paragraph(lines[i]);
    for (i = 0; i < lines.length; i++) this._live_add(lines[i]);
    this._log_follow(this.log.childNodes.length - before, reading);
  };

  ClientUI.prototype._append_battle_log_line = function (log) {
    var m = F.BATTLE_LOG_ROUND_LINE.exec(log);
    if (!m) {
      this.log_append(log);
      return;
    }
    var reading = this._log_reading, before = this.log.childNodes.length;
    var n = parseInt(m[2].split(/\s+/)[1], 10);
    this._live_round = n;
    this._live_next = true;              // the next line of the battle begins the new round's strip (see _live_add)
    this._live_show();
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
    this._log_follow(this.log.childNodes.length - before, reading);
  };

  // add log to gui textbox
  ClientUI.prototype.add_log = function (msg) {
    var state, log, action_required;
    if (typeof msg !== 'object' || msg === null) {
      this.log_append('Server: ' + msg);            // differs msg and log (it follows, or waits, by itself)
      return;
    }
    state = msg.state;
    log = msg.log;
    action_required = msg.action_required;
    if (PBE.arena) PBE.arena.told(this, log);      // the theme's chips say who the two sides are (web/arena.js)
    // the beat, with a replay saved while the battle was animated, lets the page play it again so
    if (msg.beat) this._replay_snapshots.push(root.JSON.parse(root.JSON.stringify(
      {state: state, action_required: action_required, log: log, beat: msg.beat})));
    else this._replay_snapshots.push(root.JSON.parse(root.JSON.stringify(
      {state: state, action_required: action_required, log: log})));
    if (this.fx && this.fx.takes(msg)) return;      // played as one thing (web/fx.js): it shows the lines
    this._append_battle_log_line(log);
    this._keep_ask(action_required);
    this.apply(msg.view, msg.prompts);
    if (!this.replay_only && state.loser !== null && state.loser !== undefined &&
        !this._replay_auto_saved && this._replay_snapshots.length) {
      this._replay_auto_saved = true;               // asked for once: the answer comes later
      this._save_replay_autosave();
    }
  };

  PBE.ClientUI = ClientUI;
})(typeof window !== 'undefined' ? window : globalThis);
