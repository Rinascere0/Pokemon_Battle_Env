/* The lobby: a port of ui/lobby.py, the window the desktop client opens with
   (docs/LOBBY.md).  The names are the same (show_page, set_collapsed, set_mode,
   open_replay, launch_state, _team_menu, _refresh_quick), so that the two can be read side by
   side.

   It is a thin layer over three things that exist and are not rewritten here:

   * the set-up of a battle: the dialog of setup.js built into the page 对战中心 (the battle
     centre) by team_setup({embedded: true}).  It holds the one copy of the configuration and
     runs the check of the team on the server.  The quick area of the sidebar is only a view on
     it: what is chosen there is written into the dialog, and it is drawn again whenever the
     dialog says it changed;
   * the battle window (battle.js), as it is: the lobby is hidden while a battle is on and is
     back when its button 返回大厅 is pressed;
   * the entries of the client (net.js): start_local_battle (against the computer),
     connect_to_server (online, once the login was given) and the replay window.  They are
     reached through ``start(mode, setup)`` of app.js, which ends by ``gone``, ``back`` or
     ``failed`` of what open() hands back.

   What touches no element (the rows of the quick area's menu of teams, its chips, whether
   Start is on, the facts of the status bar) is a plain function of the set-up as plain data
   (``view``), so tests can run it under node on the same inputs as the desktop's. */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util, S = PBE.setup;
  var doc = root.document;

  // ---- ui/lobby.py's constants and wording -------------------------------------------------

  var PAGES = {'home': ['大厅', 'LOBBY'], 'center': ['对战中心', 'BATTLE CENTER']};   // page: [name, small caption]
  var MODES = {'pve': '人机 PVE', 'pvp': '联机 PVP'};                // against the computer, online
  var START_TEXT = {'pve': '开始对战', 'pvp': '进入联机'};             // the Start of the quick area
  var MODE_TIPS = {
    pve: '对手是电脑：强度在对战中心里选',
    pvp: '登录以后由服务器配对：对手的队伍看不到，也没有对手强度',
  };
  var ONLINE_OFF = '此服务器未开启联机';     // the page's own: the server it comes from runs no game server
  var TIER_TIP = '单打 6v6 · Lv.100：一局双方的队伍都来自这个分级';
  var NO_TEAM = '还没有可上场的队伍 · 到对战中心选一套';
  var NOT_PASSED = '队伍未通过检查 · 查看问题';
  var PAIRED = '登录后由服务器配对';
  var HOME_HINT = '一局对战从左侧的「快捷对战」开始；要挑队伍、换对手，进「对战中心」。';
  var HOME_HINT_PHONE = '一局对战从上面的「快捷对战」开始；要挑队伍、换对手，进「对战中心」。';   // there the quick area is on top
  var SETTINGS = 'Pokemon_Battle_Env/lobby/';   // QSettings('Pokemon_Battle_Env', 'lobby'): the browser's own storage

  // ---- what is worked out without an element ------------------------------------------------

  function tierLabel(config, tier) {
    var tiers = (config && config.tiers) || [];
    for (var i = 0; i < tiers.length; i++) if (tiers[i].name === tier) return tiers[i].label;
    return '';
  }
  function baseName(path) {
    return String(path).split(/[\\/]/).pop();          // os.path.basename
  }
  function aiName(config, level) {
    return (config && config.ai_names || {})[level] || level;
  }

  // _team_on: the key of the row of the menu that is the team the dialog shows.  A row's key:
  // null for the name of a group, else 'preset:<id>', 'none', 'random', 'paste', 'file' or 'more'.
  function teamOn(d) {
    if (d.source === 'preset') return d.shown === null ? 'none' : 'preset:' + d.shown;
    return d.source;
  }

  // _team_menu: the rows of the menu, in its order: the team on (when it is in none of the
  // groups), the favourites, the ones used lately, the team pasted or imported, a random team,
  // and "more".  Only the presets of the tier on are listed.
  function teamMenu(d, config) {
    var tier = d.tier, label = d.labels || {}, tier_of = d.tiers || {};
    var favourites = d.favourites.filter(function (tid) { return tier_of[tid] === tier; });
    var recent = d.recent.filter(function (tid) { return tier_of[tid] === tier && favourites.indexOf(tid) < 0; });
    var rows = [];
    if (d.source === 'preset' && d.shown === null) {
      rows.push(['none', '没有匹配的队伍']);
    } else if (d.source === 'preset' && favourites.indexOf(d.shown) < 0 && recent.indexOf(d.shown) < 0) {
      rows.push([null, '当前'], ['preset:' + d.shown, label[d.shown]]);
    }
    if (favourites.length) {
      rows.push([null, '收藏']);
      favourites.forEach(function (tid) { rows.push(['preset:' + tid, '★ ' + label[tid]]); });
    }
    if (recent.length) {
      rows.push([null, '最近使用']);
      recent.forEach(function (tid) { rows.push(['preset:' + tid, label[tid]]); });
    }
    var others = [];
    if (d.pasted.trim()) others.push(['paste', '粘贴的队伍']);
    if (d.file) others.push(['file', '导入：' + baseName(d.file)]);
    if (others.length) rows.push.apply(rows, [[null, '其他来源']].concat(others));
    rows.push(['random', '随机队伍（' + tierLabel(config, tier) + '）']);
    rows.push(['more', '更多队伍…']);
    return rows;
  }

  // _refresh_quick, the chips: what is not the default about the set-up (the opponent's level,
  // the team drawn), what keeps a battle from starting, and why the last one could not be
  function chips(d, mode, error, config) {
    var out = [];
    if (error) out.push({text: error, tone: 'bad', actionable: false});
    if (d.check !== 'valid') {
      out.push({text: d.check === 'empty' ? NO_TEAM : NOT_PASSED, tone: 'bad', actionable: true});
    } else if (d.source === 'random' && d.shown !== null) {
      out.push({text: '抽到 ' + d.labels[d.shown], tone: 'plain', actionable: false});
    }
    if (mode === 'pvp') {
      out.push({text: PAIRED, tone: 'plain', actionable: false});
    } else if (d.aiLevel && d.aiLevel !== 'genius') {
      out.push({text: '对手 ' + aiName(config, d.aiLevel) + '（默认 Genius）', tone: 'plain', actionable: false});
    }
    return out;
  }

  // The quick area as it shows the set-up ``d`` (team_setup's state(): the tier, the source,
  // the team shown, the favourites, ...).  ``lobby`` is {mode, error, mayStart}: ``mayStart`` is
  // whether a battle is not being started and none is on (launch_state idle or failed).
  function view(d, lobby) {
    var config = lobby.config || {};
    var rows = teamMenu(d, config);
    return {
      tier: d.tier,
      rows: rows,
      on: teamOn(d),
      tip: d.source === 'random' && d.shown !== null ? '抽到 ' + d.labels[d.shown] : '',
      chips: chips(d, lobby.mode, lobby.error, config),
      start: !!d.canSubmit && !!lobby.mayStart,
      startText: START_TEXT[lobby.mode],
    };
  }

  // asset_fact: whether the art assets are where the window looks for them
  function assetFact(assets) {
    return assets ? {text: '素材已就绪', fine: true}
                  : {text: '缺少素材（resource/assets）：git submodule update --init resource/assets', fine: false};
  }
  // preset_fact: how many preset teams there are in each tier; never "0 teams", which would be a count
  function presetFact(config) {
    var tiers = (config && config.tiers) || [];
    var counts = tiers.map(function (one) { return (one.presets || []).length; });
    if (!counts.some(Boolean)) return '读不到预置队伍';
    var total = counts.reduce(function (sum, count) { return sum + count; }, 0);
    return '预置队伍 ' + total + '：' + tiers.map(function (one, at) { return one.label + ' ' + counts[at]; }).join(' · ');
  }
  // why a battle could not be started, as the desktop writes it (Exception's type and text)
  function failText(name, message) {
    return '开局失败（' + name + ': ' + message + '）';
  }

  function setting(key) {
    try {
      var text = root.localStorage.getItem(SETTINGS + key);
      return text === null ? '' : root.JSON.parse(text);
    } catch (e) {
      return '';
    }
  }
  function remember(key, value) {
    try {
      root.localStorage.setItem(SETTINGS + key, root.JSON.stringify(value));
    } catch (e) {
      // a browser that keeps no storage: the next time starts unfolded
    }
  }

  PBE.lobby = {
    PAGES: PAGES, MODES: MODES, START_TEXT: START_TEXT, MODE_TIPS: MODE_TIPS, ONLINE_OFF: ONLINE_OFF, TIER_TIP: TIER_TIP,
    NO_TEAM: NO_TEAM, NOT_PASSED: NOT_PASSED, PAIRED: PAIRED, HOME_HINT: HOME_HINT, HOME_HINT_PHONE: HOME_HINT_PHONE,
    teamOn: teamOn, teamMenu: teamMenu, chips: chips, view: view,
    assetFact: assetFact, presetFact: presetFact, failText: failText,
  };
  PBE.lobby.setting = setting;
  PBE.lobby.remember = remember;

  // ---- the lobby of the page ---------------------------------------------------------------

  function byId(id) {
    return doc.getElementById(id);
  }
  function el(tag, className, parent) {
    var e = doc.createElement(tag);
    if (className) e.className = className;
    if (parent) parent.appendChild(e);
    return e;
  }
  function icon(kind, size) {
    return '<span class="lb-icon">' + S.icon(kind, 'currentColor', size) + '</span>';
  }
  function option(select, value, label) {
    var one = el('option', '', select);
    one.value = value;
    one.textContent = label;
  }
  function pressed(button, on) {
    button.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  // open({config, start}): draw the lobby in #lobby around the set-up built into its battle
  // centre.  ``start(mode, setup)`` opens what the lobby starts: '1' a battle against the
  // computer from ``setup``, '2' online with its team, '3' the replay window (``setup`` null).
  // It ends by one of what is handed back:
  //   gone()            the window is up: the lobby is out of sight until 返回大厅
  //   back()            no window was opened (the login cancelled), or the window was closed: the lobby is back
  //   failed(error)     the battle could not be started: the lobby is back, the reason in the quick area
  var L = PBE.lobby;

  function open(options) {
    var config = options.config || {};
    var host = byId('lobby'), stage = byId('stage');
    var tier_select = byId('lb_tier'), team = byId('lb_team'), chip_box = byId('lb_chips');
    var start = byId('lb_start'), rail = byId('lb_rail'), collapse = byId('lb_collapse');
    var pve = byId('lb_pve'), pvp = byId('lb_pvp');
    var nav = {'home': byId('lb_home'), 'center': byId('lb_center'), 'replay': byId('lb_replay')};
    var pages = {'home': byId('lb_page_home'), 'center': byId('lb_page_center')};
    var title = byId('lb_title'), eyebrow = byId('lb_eyebrow');
    var online = !!config.game;                     // /api/config: the server it comes from has a game server
    // launch_state: 'idle' | 'starting' | 'in_battle' | 'failed'
    var the = {page: 'home', collapsed: false, mode: 'pve', launch: 'idle', error: ''};
    var setup = null;

    (config.tiers || []).forEach(function (one) { option(tier_select, one.name, 'Gen 7 ' + one.label); });
    U.setTip(tier_select, L.TIER_TIP);
    doc.querySelectorAll('.lb-combo').forEach(function (box) {      // the arrow the theme draws itself
      el('span', 'lb-icon', box).innerHTML = S.comboArrow();
    });
    // "更多对战设置 ›" on the desktop: the chevron is drawn here, as the other icons are
    byId('lb_more').innerHTML = '更多对战设置' + icon('chevron_right', 14);
    nav.home.innerHTML = icon('home') + '<span class="lb-text">大厅</span>';
    nav.center.innerHTML = icon('battle') + '<span class="lb-text">对战中心</span>';
    nav.replay.innerHTML = icon('replay') + '<span class="lb-text">回放</span>';
    rail.innerHTML = icon('bolt');
    U.setTip(rail, '快捷对战：展开侧栏');
    U.setTip(pve, L.MODE_TIPS.pve);
    U.setTip(pvp, online ? L.MODE_TIPS.pvp : L.ONLINE_OFF);
    pvp.disabled = !online;

    // the status bar: what is a fact on this server
    var asset = L.assetFact(config.assets);
    byId('lb_assets').textContent = asset.text;                // '正在载入…' until now
    byId('lb_asset_dot').classList.remove('hidden');
    U.setTip(byId('lb_assets'), asset.text);
    byId('lb_asset_dot').setAttribute('data-bad', asset.fine ? 'false' : 'true');
    byId('lb_presets').textContent = L.presetFact(config);
    byId('lb_online_off').classList.toggle('hidden', online);

    // ---- pages and the sidebar ------------------------------------------------------------

    function show_page(page) {
      // show_page: 'home' (the lobby) or 'center' (the battle centre)
      if (!L.PAGES[page]) throw new Error('no such page: ' + page);
      the.page = page;
      Object.keys(pages).forEach(function (name) { pages[name].classList.toggle('hidden', name !== page); });
      title.textContent = L.PAGES[page][0];
      eyebrow.textContent = L.PAGES[page][1];
      pressed(nav.home, page === 'home');
      pressed(nav.center, page === 'center');
      host.setAttribute('data-page', page);
    }

    function fold_sidebar(flag) {
      // _fold_sidebar: fold the sidebar into an icon bar 64 wide, or unfold it, and nothing else.  On the bar the
      // quick area is one icon, the bolt, that unfolds it (the desktop's RailButton): on show only when folded
      the.collapsed = !!flag;
      host.setAttribute('data-collapsed', the.collapsed ? 'true' : 'false');
      rail.classList.toggle('hidden', !the.collapsed);
      var words = the.collapsed ? '展开侧栏' : '折叠侧栏';
      collapse.innerHTML = icon(the.collapsed ? 'chevrons_right' : 'chevrons', 14) + '<span class="lb-text">' + words + '</span>';
      collapse.title = words;
    }

    function set_collapsed(flag) {
      // set_collapsed: fold the sidebar into an icon bar 64 wide, or unfold it.  It is remembered:
      // the storage is written here and only here, so a page that is opened and closed writes nothing.
      fold_sidebar(flag);
      remember('sidebar', the.collapsed);
    }

    function set_mode(mode) {
      // set_mode: against the computer ('pve') or online ('pvp').  The dialog follows.
      if (!L.MODES[mode]) throw new Error('no such mode: ' + mode);
      the.mode = mode;
      pressed(pve, mode === 'pve');
      pressed(pvp, mode === 'pvp');
      setup.show_opponent(mode === 'pve');
      draw();
    }

    // ---- the quick area: what the dialog holds, seen from the sidebar -----------------------

    function fill_menu(rows) {
      // a group's name is an optgroup: said, and not a choice
      while (team.firstChild) team.removeChild(team.firstChild);
      var group = null;
      rows.forEach(function (row) {
        if (row[0] === null) {
          group = el('optgroup', '', team);
          group.label = row[1];
        } else {
          option(group || team, row[0], row[1]);
        }
      });
    }

    function draw() {
      // _refresh_quick: the set-up changed, or the quick area is to be drawn: it shows the dialog as it is
      if (!setup) return;                       // the dialog says it changed while it is still being built: drawn once it is
      var v = L.view(setup.state(), {mode: the.mode, error: the.error, config: config,
                                     mayStart: the.launch === 'idle' || the.launch === 'failed'});
      if (tier_select.value !== v.tier) tier_select.value = v.tier;     // shown only: the dialog is not told again
      fill_menu(v.rows);
      team.value = v.on;                                                // not among the rows: nothing is shown, as a combo box shows nothing
      U.setTip(team, v.tip);
      while (chip_box.firstChild) chip_box.removeChild(chip_box.firstChild);
      v.chips.forEach(function (one) {
        var chip = el(one.actionable ? 'button' : 'span', 'lb-chip', chip_box);   // actionable: to the battle centre
        chip.setAttribute('data-tone', one.tone);
        chip.textContent = one.text;
        U.setTip(chip, one.text);
        if (one.actionable) {
          chip.type = 'button';
          chip.onclick = function () { show_page('center'); };
        }
      });
      start.textContent = v.startText;
      start.disabled = !v.start;                    // off as well while the set-up is taken
    }

    function team_chosen() {
      // _on_team_activated: the row of the menu that was chosen, written into the dialog
      var key = team.value, at = key.indexOf(':');
      if (key === 'more') show_page('center');
      else if (key.slice(0, at) === 'preset') setup.selectPreset(Number(key.slice(at + 1)));
      else if (key === 'random' || key === 'paste' || key === 'file') setup.choose(key);
      draw();                                       // a choice that changed nothing is taken off the menu again
    }

    // ---- starting ---------------------------------------------------------------------------

    function go(held) {
      // Start was pressed (in the battle centre; the quick area's comes here through submit):
      // a battle from what the dialog holds, online or against the computer.  One at a time.
      if (the.launch === 'starting' || the.launch === 'in_battle') {
        setup.rearm();
        return;
      }
      the.error = '';
      the.launch = 'starting';
      draw();                                       // the set-up is taken: Start is off until the lobby is back
      options.start(the.mode === 'pvp' ? '2' : '1', held);
    }

    function open_replay() {
      // open_replay: the replay window; the lobby is back when 返回大厅 is pressed
      if (the.launch === 'starting' || the.launch === 'in_battle') return;
      the.error = '';
      the.launch = 'starting';
      draw();
      options.start('3', null);
    }

    function setup_changed() {
      // _setup_changed: why a battle could not be started was said of the set-up as it was;
      // it goes with the next change
      if (the.launch === 'failed') { the.launch = 'idle'; the.error = ''; }
      draw();
    }

    setup = S.team_setup({embedded: true, container: pages.center, changed: setup_changed, on_start: go});

    tier_select.onchange = function () { setup.setTier(tier_select.value); draw(); };   // _on_tier_activated
    team.onchange = team_chosen;
    start.onclick = function () { setup.submit(); };
    byId('lb_more').onclick = function () { show_page('center'); };
    rail.onclick = function () { set_collapsed(false); };                 // it unfolds: it does not start a battle
    collapse.onclick = function () { set_collapsed(!the.collapsed); };
    pve.onclick = function () { set_mode('pve'); };
    pvp.onclick = function () { set_mode('pvp'); };
    nav.home.onclick = function () { show_page('home'); };
    nav.center.onclick = function () { show_page('center'); };
    nav.replay.onclick = open_replay;

    fold_sidebar(setting('sidebar') === true);          // as it was left: read, not written
    show_page('home');
    draw();
    // the page has these disabled until now (index.html): nothing of the lobby is to be pressed
    // before what handles it is there
    pve.disabled = false;
    [tier_select, team, byId('lb_more'), nav.home, nav.center, nav.replay, collapse].forEach(function (one) {
      one.disabled = false;
    });

    return {
      // the battle centre's set-up, as the page's tests may drive it
      setup: function () { return setup; },
      // where the quick area may be reached again
      show: function () {
        stage.classList.add('hidden');
        host.classList.remove('hidden');
        doc.title = 'Pokémon Battle Env';
      },
      gone: function () {
        // the window is up (app.js hides the lobby with it): a battle is on
        the.launch = 'in_battle';
        draw();
      },
      back: function () {
        // _battle_closed: no window was opened, or the one that was is closed.  The set-up is as
        // it was, and a battle may be started from it again.  The battle window may have opened
        // the set-up dialog for a rematch: what it kept there is kept where this one reads it.
        the.launch = 'idle';
        the.error = '';
        setup.rearm();
        setup.reload_settings();
        draw();
      },
      failed: function (error) {
        // a battle could not be started: the lobby stays as it was, the set-up may be started
        // from again, and the reason is in the quick area
        the.launch = 'failed';
        the.error = L.failText(error && error.name, error && error.message);
        setup.rearm();
        draw();
      },
      layout: function (compact) {
        // fit() laid the page out another way: on a phone the quick area is above, not on the left
        byId('lb_home_hint').textContent = compact ? L.HOME_HINT_PHONE : L.HOME_HINT;
      },
    };
  }

  // The page's own: the tables could not be taken from the server, so there is no set-up to
  // start from and no lobby to open.  The lobby stays as the page has it, disabled as it started
  // (nothing is there to handle a press), and the status bar says why (app.js).
  function load_failed(error) {
    var text = '服务器没有应答（' + error + '）。请刷新页面。';
    var fact = byId('lb_assets');
    fact.textContent = text;
    fact.setAttribute('data-bad', 'true');
    U.setTip(fact, text);
    byId('lb_asset_dot').classList.remove('hidden');
    byId('lb_asset_dot').setAttribute('data-bad', 'true');
    ['lb_start', 'lb_more', 'lb_tier', 'lb_team', 'lb_pve', 'lb_pvp', 'lb_center'].forEach(function (id) {
      byId(id).disabled = true;
    });
  }

  PBE.lobby.open = open;
  PBE.lobby.load_failed = load_failed;
})(typeof window !== 'undefined' ? window : globalThis);
