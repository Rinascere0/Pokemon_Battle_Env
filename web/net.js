/* The line to the engine: what app/desktop.py's Client is for the desktop window.  The
   window calls the same methods (start_local_battle, connect_to_server, send_action, ...);
   behind them a WebSocket carries JSON to app/web_server.py, which runs the engine for
   the page: /ws/pve for a battle against the computer, /ws/online for the game server. */
(function (root) {
  'use strict';
  var PBE = root.PBE, Signal = PBE.Signal;
  var UNCONNECTED = 'Unconnected', CONNECTING = 'Connecting', CONNECTED = 'Connected';

  // ui/dialogs/team_selection.py: TeamChoice
  var FALLBACK_TIERS = [
    {name: 'ou', label: 'OU', rank: 1, presets: []},
    {name: 'ubers', label: 'Ubers', rank: 2, presets: []},
    {name: 'uu', label: 'UU', rank: 0, presets: []},
  ];
  var FALLBACK_RANK = {uu: 0, ou: 1, ubers: 2};

  function tierList() {
    return (PBE.config && PBE.config.tiers && PBE.config.tiers.length) ? PBE.config.tiers : FALLBACK_TIERS;
  }

  function presetTierOf(tid) {
    if (tid === null || tid === undefined) return null;
    var list = tierList();
    for (var i = 0; i < list.length; i++) {
      if (list[i].presets && list[i].presets.indexOf(tid) >= 0) return list[i].name;
    }
    return null;
  }

  function rankOf(tier) {
    var list = tierList();
    for (var i = 0; i < list.length; i++) {
      if (list[i].name === tier && typeof list[i].rank === 'number') return list[i].rank;
    }
    return FALLBACK_RANK[tier];
  }

  function TeamChoice(fields) {
    this.mode = fields.mode;
    this.preset_id = fields.preset_id === undefined ? null : fields.preset_id;
    this.showdown_text = fields.showdown_text === undefined ? null : fields.showdown_text;
    // one of the tiers (data.teams.TIERS): the game is played in it, whoever picks a team at random
    this.tier = fields.tier === undefined ? null : fields.tier;
    // optional online matchmaking tier when different from the team's own tier (pending issue 89)
    this.match_tier = fields.match_tier === undefined ? null : fields.match_tier;
  }
  TeamChoice.prototype.effective_team_tier = function () {
    if (this.mode === 'preset' && this.preset_id !== null && this.preset_id !== undefined) {
      return presetTierOf(this.preset_id);
    }
    return rankOf(this.tier) !== undefined ? this.tier : null;
  };
  TeamChoice.prototype.effective_match_tier = function () {
    if (rankOf(this.match_tier) !== undefined) return this.match_tier;
    return this.effective_team_tier();
  };
  function canPlayInMatchTier(own, target) {
    var rOwn = rankOf(own), rTarget = rankOf(target);
    return rTarget !== undefined && (rOwn === undefined || rOwn <= rTarget);
  }

  TeamChoice.prototype.with_match_tier = function (matchTier) {
    var own = this.effective_team_tier();
    var normalized = (matchTier && matchTier !== own && canPlayInMatchTier(own, matchTier)) ? matchTier : null;
    return new TeamChoice({
      mode: this.mode,
      preset_id: this.preset_id,
      showdown_text: this.showdown_text,
      tier: this.tier,
      match_tier: normalized,
    });
  };
  // The team as a client hands it to the server: RANDOM|tier, PRESET|id (its tier is the
  // preset's) or TEXT|tier|base64.  Without a tier: RANDOM or TEXT|base64.
  // When playing up in a higher matchmaking tier, a trailing |match_tier is appended.
  TeamChoice.prototype.to_wire = function () {
    var own = this.effective_team_tier();
    var matchTier = (this.match_tier && this.match_tier !== own && canPlayInMatchTier(own, this.match_tier))
      ? this.match_tier : null;
    var extra = matchTier ? '|' + matchTier : '';
    if (this.mode === 'random') {
      var base = own ? 'RANDOM|' + own : 'RANDOM';
      if (extra) return (own ? base : 'RANDOM|') + extra;
      return base;
    }
    if (this.mode === 'preset') return 'PRESET|' + this.preset_id + extra;
    if (this.mode === 'text') return 'TEXT|' + (own ? own + '|' : '') + base64(this.showdown_text) + extra;
    return 'RANDOM';
  };
  TeamChoice.prototype.to_json = function () {
    return {mode: this.mode, preset_id: this.preset_id, showdown_text: this.showdown_text,
            tier: this.tier, match_tier: this.match_tier};
  };

  function base64(text) {
    var bytes = new root.TextEncoder().encode(text), binary = '';
    for (var i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
    return root.btoa(binary);
  }

  // ---- the HTTP endpoints: what the dialogs ask the server for ---------------------------

  function wsUrl(path) {
    var here = root.location, dir = here.pathname.slice(0, here.pathname.lastIndexOf('/') + 1);
    return (here.protocol === 'https:' ? 'wss://' : 'ws://') + here.host + dir + path.slice(1);
  }

  // never rejects: {ok: true, body} or {ok: false, error}.  api.pending counts the requests
  // in flight.
  function request(url, options) {
    PBE.api.pending++;
    var status = 0;
    return root.fetch(url, options).then(function (response) {
      status = response.status;
      return response.text();
    }).then(function (text) {
      PBE.api.pending--;
      var body = null;
      try { body = text ? root.JSON.parse(text) : null; } catch (e) { body = null; }
      if (status >= 200 && status < 300 && body !== null) return {ok: true, body: body};
      return {ok: false, status: status,
              error: (body && body.error) || ('the server answered ' + status)};
    }, function (e) {
      PBE.api.pending--;
      return {ok: false, status: status, error: String(e)};
    });
  }

  function post(url, body) {
    return request(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
                         body: root.JSON.stringify(body)});
  }

  PBE.api = {
    pending: 0,                             // requests in flight
    // the two tables the page starts from; they reject when the server cannot be reached
    config: function () {
      return root.fetch('api/config', {cache: 'no-cache'}).then(function (r) { return r.json(); });
    },
    moves: function () {
      return root.fetch('api/moves', {cache: 'no-cache'}).then(function (r) { return r.json(); });
    },
    // the preset teams as the browser of the setup dialog lists them (ui/dialogs/team_browser.py):
    // by preset id, each its name, its six species and its tags
    presets: function () {
      return root.fetch('api/presets', {cache: 'no-cache'}).then(function (r) { return r.json(); });
    },
    // what the preview of a team shows, checked as the desktop dialog checks it:
    // {ok, body: {text, check, text_view}} or {ok, body: {error}} (a preset that cannot be read)
    team_preview: function (body) { return post('api/team/preview', body); },
    // a replay written to replays/ as the desktop client writes it (session/replay.py: .pbr.gz): {ok, path}, or
    // {ok: false, error} with the reason (a state that holds a NaN is not saved)
    save_replay: function (snapshots, seat) {
      return post('api/replay/save', {snapshots: snapshots, seat: seat || null}).then(function (r) {
        return r.ok ? {ok: true, path: r.body.path}
                    : {ok: false, error: r.error.replace(/^Could not save replay:\n/, '')};
      });
    },
    // a file of a replay (.pbr or .pbr.gz: session/replay.py) opened as JSON for the page to play, with what its
    // window shows of each snapshot (the server works it out: views, prompts and cues -- the page shows replays
    // only in a window opened from the lobby's row).  One of the old format (.pkl), a damaged one, one that is
    // no replay: {ok: false, error} with the reason
    open_replay: function (file) {
      return request('api/replay/open', {method: 'POST', body: file}).then(function (r) {
        if (r.ok) return {ok: true, snapshots: r.body.snapshots, views: r.body.views,
                          prompts: r.body.prompts, cues: r.body.cues, fields: r.body.fields};
        return {ok: false, error: r.error.replace(/^Could not read file:\n/, '')};
      });
    },
    // What the page's window is set to when it replays snapshots of its own battle (the Replay button): the
    // server works it out for the snapshots sent (app/web_server.py views_of_replay) and keeps nothing.
    // {ok, views, prompts, cues, fields} or {ok, error}  ``fields`` (also of open_replay): the weather and the
    // terrain at each cue of a beat, where they are another than at the beat's end; absent where none is.
    replay_views: function (snapshots, online, replay_only) {
      return post('api/replay/views', {snapshots: snapshots, online: !!online, replay_only: !!replay_only}).then(
        function (r) {
          return r.ok ? {ok: true, views: r.body.views, prompts: r.body.prompts, cues: r.body.cues,
                         fields: r.body.fields}
                      : {ok: false, error: r.error};
        });
    },
  };

  // ---- the socket of the online mode: what QTcpSocket is for the client ------------------

  function Socket(client) {
    this.client = client;
    this.connected = new Signal();
    this.disconnected = new Signal();
    this.errorOccurred = new Signal();
    this._state = UNCONNECTED;
  }
  Socket.prototype.state = function () {
    return this._state;
  };

  // ---- the client -------------------------------------------------------------------------

  function Client(uid) {
    var self = this;
    this.uid = uid;
    this.ui = null;
    this.game = null;                   // offline: the local battle; online: nothing
    this.team_wire_payload = 'RANDOM';
    this.username = undefined;          // online: the login name, the seat's name
    this.socket = new Socket(this);
    this.signals = {new_message: new Signal(), status_updated: new Signal()};
    this.socket.connected.connect(function () { self.signals.status_updated.emit('Connected to server!'); });
    this.socket.disconnected.connect(function () { self.signals.status_updated.emit('Disconnected from server!'); });
    this.socket.errorOccurred.connect(function (text) { self.signals.status_updated.emit('Error: ' + text); });
    this._sockets = {online: null, pve: null};
    this._waiting = {online: [], pve: []};   // messages for a socket that is still opening
    this._online_seen = false;               // the page's server answered on /ws/online
  }

  Client.prototype.set_ui = function (ui) {
    this.ui = ui;
    this.socket.disconnected.connect(function () { ui.onDisconnect(); });
    // what Client_UI.__init__ connects: a line of the server that is not a state, a status
    // line, and the socket's coming up or failing (the Connect button follows them)
    this.signals.new_message.connect(function (message) { ui.update_messages(message); });
    this.signals.status_updated.connect(function (status) { ui.update_status(status); });
    this.socket.connected.connect(function () { ui._on_socket_connected(); });
    this.socket.errorOccurred.connect(function () { ui._on_socket_error(); });
  };

  Client.prototype.my_player_name = function () {
    // The local player's name as the engine reports it in state['loser']: the seat's name
    // in a local game, the login username online (the server names the seat after it).
    var game = this.game;
    if (game !== null && 0 <= this.uid && this.uid < game.players.length) return game.players[this.uid].name;
    return this.username;
  };

  // ---- the two WebSocket channels ---------------------------------------------------------

  Client.prototype._open = function (channel) {
    var self = this, ws = this._sockets[channel];
    if (ws && ws.readyState <= 1) return ws;
    ws = new root.WebSocket(wsUrl(channel === 'online' ? '/ws/online' : '/ws/pve'));
    this._sockets[channel] = ws;
    ws.onopen = function () {
      var waiting = self._waiting[channel];
      self._waiting[channel] = [];
      if (channel === 'online') self._online_seen = true;
      for (var i = 0; i < waiting.length; i++) ws.send(waiting[i]);
    };
    ws.onmessage = function (event) {
      var message;
      try { message = root.JSON.parse(event.data); } catch (e) { return; }
      if (message && typeof message === 'object') self['_on_' + channel](message);
    };
    ws.onclose = function () {
      if (self._sockets[channel] === ws) self._sockets[channel] = null;
      self._waiting[channel] = [];
      self['_lost_' + channel]();
    };
    return ws;
  };

  Client.prototype._send = function (channel, message) {
    var ws = this._open(channel), text = root.JSON.stringify(message);
    if (ws.readyState === 1) ws.send(text);
    else this._waiting[channel].push(text);
  };

  // ---- what the two channels hand the window ---------------------------------------------

  // A state the page's server sends on /ws/pve and /ws/online, as the window takes it (ClientUI.add_log): what
  // the game said of it -- the state, its line of the log, what the seat is asked for, and the beat for a page
  // that animates the battle (the window keeps this part as the snapshot of its replay) -- and, since batch 4h of
  // the refactor, what the window shows of it, worked out by the server (app/web_server.py PageView): ``view``
  // (the view model, ui/presenter.py), ``prompts`` (the wording of the turn prompt between two messages) and with
  // a beat ``cues`` (the view models of the states the window is set to along it; a beat since 2026-12-13 says
  // what the battle was at each cue) and ``fields`` (the weather and the terrain at a cue, where they are another
  // than at the beat's end).
  function gameMessage(message) {
    var msg = {state: message.state, log: message.log, action_required: message.action_required};
    ['beat', 'view', 'prompts', 'cues', 'fields'].forEach(function (key) {
      if (message[key] !== undefined) msg[key] = message[key];
    });
    return msg;
  }

  // ---- /ws/online ---------------------------------------------------------------------------

  Client.prototype.connect_to_server = function (host, port, username, password) {
    this.username = username;
    this.password = password;
    this.socket._state = CONNECTING;
    this._send('online', {kind: 'login', username: username, password: password,
                          team: this.team_wire_payload});
  };

  Client.prototype.disconnect_from_server = function () {
    var ws = this._sockets.online;
    if (ws && ws.readyState === 1) ws.send(root.JSON.stringify({kind: 'disconnect'}));
    this._online_down();
  };

  Client.prototype._online_down = function () {
    if (this.socket._state !== UNCONNECTED) {
      this.socket._state = UNCONNECTED;
      this.socket.disconnected.emit();
    }
  };

  Client.prototype._on_online = function (message) {
    var kind = message.kind;
    if (kind === 'open') {
      this.socket._state = CONNECTED;
      this.socket.connected.emit();
    } else if (kind === 'error') {
      this.socket._state = UNCONNECTED;
      this.socket.errorOccurred.emit(message.text || 'Connection refused');
    } else if (kind === 'closed') {
      this._online_down();
    } else if (kind === 'text') {
      // a line of the server that is not a game state; the window shows it as "Server: ..."
      this.signals.new_message.emit('~' + message.text);
    } else if (kind === 'game') {
      this.recv_msg(gameMessage(message));
    }
  };

  Client.prototype._lost_online = function () {
    // The line to the game server runs through the page's own server: when that goes, it
    // is the same to the window as a socket that was closed; when it was never there,
    // it is a connection that failed.
    if (this._online_seen) {
      this._online_seen = false;
      this._online_down();
    } else if (this.socket._state === CONNECTING) {
      this.socket._state = UNCONNECTED;
      this.socket.errorOccurred.emit('Connection refused');
    }
  };

  // ---- /ws/pve ------------------------------------------------------------------------------

  Client.prototype._on_pve = function (message) {
    if (message.kind === 'game') {
      this.recv_msg(gameMessage(message));
    } else if (message.kind === 'status') {
      this.signals.status_updated.emit(message.text);
    }
  };

  Client.prototype._lost_pve = function () {
    // The server stops the battle of a page that goes away, and tells it End first
    // (Client_UI._shutdown_battle_environment works the same way from the other end).
  };

  // ---- what the window calls ---------------------------------------------------------------

  Client.prototype.set_pending_team_choice = function (choice) {
    this.team_wire_payload = choice ? choice.to_wire() : 'RANDOM';
  };

  Client.prototype.apply_team_choice_to_player = function (choice) {
  };

  Client.prototype.start_local_battle = function (team_choice, ai_level, rematch) {
    // Start a battle against the computer (the '1p' mode).  team_choice is what the local
    // player uses (None keeps whatever the seat was given), ai_level how strong the
    // opponent is (None: the default of session.game.AI_LEVEL).  With rematch the battle
    // that was, if any, is stopped first.
    if (this.socket.state() === CONNECTED) return;
    if (rematch) {
      var old = this.game;
      if (old === null) return;
      if (old.play_mode !== '1p') {
        this.signals.status_updated.emit('Rematch is only available in 1P vs AI.');
        return;
      }
    }
    var seat_names = PBE.config.names;
    this.game = {play_mode: '1p', players: [{name: seat_names[0]}, {name: seat_names[1]}]};
    this._send('pve', {kind: 'start', team: team_choice ? team_choice.to_json() : null,
                       ai_level: ai_level === undefined ? null : ai_level, rematch: !!rematch});
    if (rematch) this.signals.status_updated.emit('New battle started.');
  };

  Client.prototype.request_rematch_online = function () {
    if (this.socket.state() !== CONNECTED) return;
    this._send('online', {kind: 'rematch', team: this.team_wire_payload});
    this.signals.status_updated.emit('Waiting for opponent…');
  };

  // Whether the page animates the battle against the computer (web/fx.js): from now on the server
  // sends what the battle told in beats (ui/beats.py), each with its state and the lines of its own.
  Client.prototype.watch = function (on) {
    this._send('pve', {kind: 'watch', on: !!on});
  };

  // The page has shown the beat it was last sent: the battle goes on.
  Client.prototype.presented = function () {
    this._send('pve', {kind: 'presented'});
  };

  Client.prototype.request_surrender = function () {
    if (this.game) this._send('pve', {kind: 'surrender'});
    else if (this.socket.state() === CONNECTED) this._send('online', {kind: 'surrender'});
  };

  // receive message from server, flush ui state or add log(or both)
  Client.prototype.recv_msg = function (msg) {
    if (this.ui) this.ui.add_log(msg);
  };

  // send action to server, activated by ui signal
  Client.prototype.send_action = function (action_type, item) {
    var action = {kind: 'action', type: action_type, item: item};
    if (this.game) this._send('pve', action);
    else this._send('online', action);
  };

  // Client_UI._shutdown_battle_environment: the window closes
  Client.prototype.shutdown = function () {
    if (this.socket.state() === CONNECTED) this.disconnect_from_server();
    this.game = null;                       // closing the socket stops the battle on the server
    ['online', 'pve'].forEach(function (channel) {
      var ws = this._sockets[channel];
      if (ws) ws.close();
      this._sockets[channel] = null;
    }, this);
  };

  PBE.TeamChoice = TeamChoice;
  PBE.Client = Client;
})(typeof window !== 'undefined' ? window : globalThis);
