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
   * the battle windows (battle.js), as they are, on the third page of the main area (#stage) while
     a battle or a replay is on: the lobby stays -- its sidebar, its other pages -- and several may
     be on at once, each in a tab of its own over that page (app.js).  The battles on the page keep
     none from being started: each Start opens another.  The row of the navigation that stands for
     the battles (我的对战) shows that page again from any other; its cross is on show only while
     one battle is on the page, and closes it (``leave``, app.js) -- with several, each tab has a
     cross of its own.  The replay has its row, with its cross while the replay is on show.  A
     window is shown by ``gone`` (it was just opened) or ``shown`` (its tab, or the row of the
     battles), and goes by ``closed``;
   * the entries of the client (net.js): start_local_battle (against the computer),
     connect_to_server (online, once the login was given) and the replay window.  They are
     reached through ``start(mode, setup)`` of app.js, which ends by ``gone``, ``back`` or
     ``failed`` of what open() hands back;
   * the games the lobby lists besides the battle (ui/games.py: PokeShark), each with a row of
     the navigation of its own after the battle centre and a page of the main area of its own.
     What they are -- the page, the words of its row, its icon, whether its page for a browser
     is on this server -- the server says (/api/config's ``games``; ``games()`` below).  A
     game's page is made the first time its row is pressed, which is when the game is loaded:
     its own files from /shark/ (app/web_server.py gives them from the game's repository),
     and its own script mounts the game on that page and talks to /shark/ws itself -- the
     lobby hands it ``leave`` (what the game's own button back to the lobby calls) and
     styles nothing of it.  A game in progress stays on its page while the player is
     elsewhere, as on the desktop.

   What touches no element (the rows of the quick area's menu of teams, its chips, whether
   Start is on, the facts of the status bar, the games and the head of a page) is a plain
   function of the set-up as plain data (``view``), so tests can run it under node on the same
   inputs as the desktop's. */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util, S = PBE.setup;
  var doc = root.document;

  // ---- ui/lobby.py's constants and wording -------------------------------------------------

  var PAGES = {'home': ['大厅', 'LOBBY'], 'center': ['对战中心', 'BATTLE CENTER'], 'battle': ['我的对战', 'BATTLES']};   // page: [name, small caption]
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
  // where the server keeps the page of PokeShark and plays its game (app/web_server.py: SHARK_FILES, SHARK_WS)
  var SHARK_FILES = '/shark/', SHARK_WS = '/shark/ws';
  var GAME_LOADING = '正在载入…';                // a game's page while its files are on their way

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
      if (d.matchTier && d.matchTier !== d.tier && S.canPlayInTier(d.tier, d.matchTier, config)) {
        out.push({text: '跨分级匹配 ' + tierLabel(config, d.matchTier) + ' · 推荐 ' + tierLabel(config, d.tier),
                  tone: 'warn', actionable: true});
      }
    } else if (d.aiLevel && d.aiLevel !== 'genius') {
      out.push({text: '对手 ' + aiName(config, d.aiLevel) + '（默认 Genius）', tone: 'plain', actionable: false});
    }
    return out;
  }

  // The quick area as it shows the set-up ``d`` (team_setup's state(): the tier, the source,
  // the team shown, the favourites, ...).  ``lobby`` is {mode, error, mayStart}: ``mayStart`` is
  // whether a battle is not being started at the moment (the battles on the page keep none from
  // being started: each is in a tab of its own, app.js).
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

  // The games the lobby lists besides the battle (ui/lobby.py: a row in the navigation after the battle centre
  // and a page in the main area; what they are is ui/games.py's, and the server tells the page in /api/config's
  // ``games``).  A game whose page for a browser is on this server has its row: ``page`` is the page of the
  // main area its row shows, ``name`` its row and the title of its page, ``caption`` the small line of the
  // page's head, ``icon`` what setup.js draws on the row.  Where a game is not (its submodule not checked out,
  // or checked out at a version without a page for a browser) it has no row, and ``missing`` is the sentence
  // that says how to get it -- the status bar's, as the desktop's (ui/lobby.py: the sentences joined by a blank).
  function games(config) {
    var rows = [], missing = [];
    ((config && config.games) || []).forEach(function (game) {
      if (game.here) rows.push({page: game.page, name: game.name, caption: game.caption, icon: game.icon});
      else missing.push(game.missing);
    });
    return {rows: rows, missing: missing.join(' ')};
  }
  // _words: the head of a page of the main area, [name, small caption] -- the lobby's own pages (PAGES) as
  // the desktop words them, a game's its own name and caption; null where there is no such page
  function pageHead(config, page) {
    if (PAGES[page]) return PAGES[page];
    var game = games(config).rows.filter(function (one) { return one.page === page; })[0];
    return game ? [game.name, game.caption] : null;
  }
  // what a game's page says when its files could not be had (the page's own: the server's address that failed)
  function gameNotLoaded(name, address) {
    return name + '的页面没有载入（' + address + '）。再按一次它的那一行；还是不行，请刷新页面。';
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
    SHARK_FILES: SHARK_FILES, SHARK_WS: SHARK_WS, GAME_LOADING: GAME_LOADING,
    games: games, pageHead: pageHead, gameNotLoaded: gameNotLoaded,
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
  // the cross at the right end of a row of the navigation: it closes what the row stands for -- the one
  // battle on the page, or the replay (app.js)
  function close_mark() {
    return '<span class="lb-close" role="button" aria-label="关闭">' + icon('cross', 12) + '</span>';
  }

  // The file of a game's page (``kind`` is 'script' or 'stylesheet'), loaded when it is first wanted -- a game's
  // row pressed -- so that where the game is not, the page asks for nothing that is not there.  The Promise is
  // kept once the file is loaded, and broken with its address where it could not be had.
  function load_file(url, kind) {
    return new Promise(function (resolve, reject) {
      var node = doc.createElement(kind === 'script' ? 'script' : 'link');
      node.onload = function () { resolve(); };
      node.onerror = function () { reject(new Error(url)); };
      if (kind === 'script') node.src = url;
      else { node.rel = kind; node.href = url; }
      doc.head.appendChild(node);
    });
  }

  // open({config, start, leave, show, resized}): draw the lobby in #lobby around the set-up
  // built into its battle centre.  ``start(mode, setup)`` opens what the lobby starts: '1' a battle
  // against the computer from ``setup``, '2' online with its team, '3' the replay window (``setup``
  // null) -- each in a tab of its own on the page of the battle (app.js), whatever is on that page
  // already.  ``leave(kind)`` closes what the cross of a row in the navigation stands for: a battle
  // ('battle'), or the replay ('replay').  ``show(kind)`` is the row of a kind pressed while another
  // window was on show: a window of that kind is on show again.  ``resized()`` is told when the page
  // of the window is shown or the room it has changed (app.js scales the windows to that room).
  // ``start`` ends by what is handed back:
  //   gone(kind)          a window is up, the one on show on the lobby's page: 'battle' or 'replay'
  //   shown(kind)         a window already on the page is the one on show (its tab, or the row of the battles)
  //   closed(kind, left)  a window is closed; ``left`` are still on the page -- none: the lobby is on its own page again
  //   back()              no window was opened (the login cancelled): a battle may be started again
  //   failed(error)       the battle could not be started: the lobby is back, the reason is in the quick area
  // and ``waiting(n)`` is told how many battles wait for the user while another window is on show: the
  // row of the battles counts them (app.js reads the windows).
  var L = PBE.lobby;

  function open(options) {
    var config = options.config || {};
    var host = byId('lobby');
    var tier_select = byId('lb_tier'), team = byId('lb_team'), chip_box = byId('lb_chips');
    var start = byId('lb_start'), rail = byId('lb_rail'), collapse = byId('lb_collapse');
    var pve = byId('lb_pve'), pvp = byId('lb_pvp');
    var nav = {'home': byId('lb_home'), 'center': byId('lb_center'), 'replay': byId('lb_replay'), 'battle': byId('lb_battle')};
    var pages = {'home': byId('lb_page_home'), 'center': byId('lb_page_center'), 'battle': byId('stage')};
    var title = byId('lb_title'), eyebrow = byId('lb_eyebrow');
    var online = !!config.game;                     // /api/config: the server it comes from has a game server
    // launch_state: 'idle' | 'starting' | 'in_battle' | 'failed'; `kind`: what the battle page holds
    // while a window is on ('battle' or 'replay'), null when none is; `count`: the windows on the
    // page of the battle of each kind (several battles may be on, and the replay among them);
    // `waiting`: the battles that wait for the user while another window is on show (app.js says)
    var the = {page: 'home', collapsed: false, mode: 'pve', launch: 'idle', error: '', kind: null,
               count: {battle: 0, replay: 0}, waiting: 0,
               folded_for_battle: false};   // the sidebar is folded because a battle is on show, not because the player folded it
    var badge = null;                       // the count of the row of the battles (made below)
    var setup = null;
    var listed = L.games(config);           // the games with their page on this server (rows), and what is missing
    var game_state = {};                    // a game's page: 0 nothing asked for yet, 1 its files on their way, 2 the game is on it
    var game_on = {};                       // a game's page: whether a game is being played on it (the game said so: open_game)

    (config.tiers || []).forEach(function (one) { option(tier_select, one.name, 'Gen 7 ' + one.label); });
    U.setTip(tier_select, L.TIER_TIP);
    doc.querySelectorAll('.lb-combo').forEach(function (box) {      // the arrow the theme draws itself
      el('span', 'lb-icon', box).innerHTML = S.comboArrow();
    });
    // "更多对战设置 ›" on the desktop: the chevron is drawn here, as the other icons are
    byId('lb_more').innerHTML = '更多对战设置' + icon('chevron_right', 14);
    nav.home.innerHTML = icon('home') + '<span class="lb-text">大厅</span>';
    nav.center.innerHTML = icon('battle') + '<span class="lb-text">对战中心</span>';
    nav.replay.innerHTML = icon('replay') + '<span class="lb-text">回放</span>' + close_mark();
    // the row of the battles: on show while a battle is on the page (rows()), with the cross that closes
    // the one battle there is, and a badge that counts the ones waiting for the user while another
    // window is on show (waiting())
    nav.battle.innerHTML = icon('battle') + '<span class="lb-text">我的对战</span>' + close_mark();
    badge = el('span', 'lb-count hidden', nav.battle);
    nav.battle.querySelector('.lb-close').onclick = function (event) { event.stopPropagation(); leave('battle'); };
    nav.replay.querySelector('.lb-close').onclick = function (event) { event.stopPropagation(); leave('replay'); };
    U.setTip(nav.battle.querySelector('.lb-close'), '结束这一局，回到大厅');
    U.setTip(nav.replay.querySelector('.lb-close'), '关掉回放');
    // the games: a row after the battle centre and a page before the battle window's, made here from what the
    // server says of them (ui/lobby.py makes them from ui/games.py).  A game is loaded and mounted -- on an
    // element of its own in its page -- when its row is first pressed (open_game); what its row is called is
    // the server's word, put in as text
    listed.rows.forEach(function (game) {
      var row = el('button', 'lb-nav-item'), page = el('section', 'lb-game hidden');
      row.id = 'lb_' + game.page;
      row.type = 'button';
      row.setAttribute('aria-pressed', 'false');
      row.innerHTML = icon(game.icon);
      el('span', 'lb-text', row).textContent = game.name;
      nav.replay.parentNode.insertBefore(row, nav.replay);
      page.id = 'lb_page_' + game.page;
      page.setAttribute('aria-label', game.name);
      pages.battle.parentNode.insertBefore(page, pages.battle);
      nav[game.page] = row;
      pages[game.page] = page;
      row.onclick = function () { open_game(game, page); };
    });
    rail.innerHTML = icon('bolt');
    U.setTip(rail, '快捷对战：展开侧栏');
    // the browser's fullscreen (web/pbe.js): a button at the right end of the header.  On the page of a
    // battle on a phone the header is not on show (lobby.css): there the window's own fx_full stands in.
    // Where the browser has no fullscreen (an iPhone's Safari) the button stays hidden.
    var fs = byId('lb_fullscreen');
    if (PBE.fullscreen.available()) {
      fs.classList.remove('hidden');
      fs.setAttribute('data-fs', 16);
      U.setTip(fs, '全屏显示');
      fs.onclick = function () { PBE.fullscreen.toggle(); };
      PBE.fullscreen.init();                       // once: repaint every data-fs button on a change
    }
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
    // a game the lobby lists whose page is not on this server: the status bar says how to get it (as the desktop's)
    byId('lb_games').textContent = listed.missing;
    byId('lb_games').classList.toggle('hidden', !listed.missing);
    U.setTip(byId('lb_games'), listed.missing);

    // ---- pages and the sidebar ------------------------------------------------------------

    function show_page(page) {
      // show_page: 'home' (the lobby), 'center' (the battle centre), 'battle' (the battle window, a battle or the
      // replay: the row of the navigation that stands for it is the one marked), or a game's (its row's)
      var head = L.pageHead(config, page);
      if (!head) throw new Error('no such page: ' + page);
      var was = the.page;
      the.page = page;
      Object.keys(pages).forEach(function (name) { pages[name].classList.toggle('hidden', name !== page); });
      title.textContent = head[0];
      eyebrow.textContent = head[1];
      pressed(nav.home, page === 'home');
      pressed(nav.center, page === 'center');
      pressed(nav.battle, page === 'battle' && the.kind === 'battle');
      pressed(nav.replay, page === 'battle' && the.kind === 'replay');
      listed.rows.forEach(function (game) { pressed(nav[game.page], page === game.page); });
      host.setAttribute('data-page', page);
      host.setAttribute('data-game', L.PAGES[page] ? 'false' : 'true');   // a game's page: lobby.css gives it the room on a phone
      fold_for_battle(page, was);
      // ... and while a game is on it, the page has no head, as the battle's page has none (lobby.css; 2026-12-12, the user's
      // sixth list): the lobby marks it by the page it shows, so that the head is back on the lobby's own pages
      host.setAttribute('data-playing', game_on[page] ? 'true' : 'false');
      if (page === 'battle' && options.resized) options.resized();     // the window is laid out to the room its page has
    }

    // A battle on show, and the sidebar folds into its icon bar: the window has the room, and the quick area,
    // the set-up and the teams cost none while a battle is (2026-12-12).  On a desk only.  It is the lobby's doing,
    // not the player's: nothing is remembered for it, and it comes back unfolded when the page of the battle is
    // left -- unless the player folded it before (it was folded already), or unfolds it meanwhile: then it stays
    // as the player left it (set_collapsed) until the page of the battle is left and shown again.
    function fold_for_battle(page, was) {
      var desk = !(root.PBE.app && root.PBE.app.compact && root.PBE.app.compact());
      if (page === 'battle') {
        if (desk && was !== 'battle' && !the.collapsed) {
          the.folded_for_battle = true;
          fold_sidebar(true);
        }
      } else if (was === 'battle' && the.folded_for_battle) {
        the.folded_for_battle = false;
        fold_sidebar(false);
      }
    }

    function open_game(game, page) {
      // a game's row was pressed: its page is shown -- made the first time, which is when the game is loaded.
      // Its own files are had from where the server keeps them, and its own script mounts the game on the page
      // and plays it (/shark/ws): the lobby gives it ``leave`` -- what the game's own button back to
      // the lobby calls -- and ``art``, where the pictures and the font of the game's theme are kept.  From then on
      // the game stays on its page, in progress or not, while the player is elsewhere; a press of its row only shows
      // the page again.  ``playing``: the game says whether a game is on -- its page then has no head (show_page).
      show_page(game.page);
      if (game_state[game.page]) return;         // on its way, or on the page already
      game_state[game.page] = 1;
      el('p', 'lb-game-note', page).textContent = L.GAME_LOADING;
      Promise.all([load_file(L.SHARK_FILES + 'shark.js', 'script'),
                   load_file(L.SHARK_FILES + 'shark.css', 'stylesheet')]).then(function () {
        game_state[game.page] = 2;
        page.textContent = '';                   // the note goes: the game builds its own page in the element
        // The game is mounted on an element of its own inside the page: its own sheet makes that as high as the
        // page and never shorter than its least height, and the page -- the scroll area -- scrolls under it.
        // sprites: where this server keeps the sprites of the Pokemon (/assets/pkm/, app/web_server.py) -- the heroes of
        // PokeShark's wild kingdom are named after them and its theme has no portrait of them; the pictures stay in the
        // assets of this repository (2026-12-11)
        root.PokeShark.mount(el('div', 'lb-game-room', page), {ws: L.SHARK_WS, embedded: true, art: L.SHARK_FILES + 'art/',
                                                              sprites: '/assets/pkm/',
                                                              leave: function () { show_page('home'); },
                                                              playing: function (on) {
                                                                game_on[game.page] = !!on;
                                                                if (the.page === game.page) host.setAttribute('data-playing', on ? 'true' : 'false');
                                                              }});
      }, function (error) {
        game_state[game.page] = 0;               // a next press of the row asks for the files again
        page.textContent = '';                   // (the note again, saying what went wrong)
        el('p', 'lb-game-note', page).textContent = L.gameNotLoaded(game.name, error.message);
      });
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
      the.folded_for_battle = false;                  // the player's own fold or unfolding: no longer the lobby's
      fold_sidebar(flag);
      remember('sidebar', the.collapsed);
      if (the.page === 'battle' && options.resized) options.resized();   // the page of the window is wider or narrower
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

    function launch_is_on() {
      return the.count.battle + the.count.replay > 0;     // a window is on the page of the battle
    }

    // the cross of a row of the navigation: what the row stands for is closed (app.js), and the lobby
    // is told of it (closed)
    function leave(kind) {
      if (options.leave) options.leave(kind);
    }

    // the rows of the navigation as the windows on the page of the battle have them (ui/lobby.py
    // _windows_changed): the row of the battles is on show while a battle is on the page, with its
    // cross only while that one battle is what it closes -- with several, each tab of the page has
    // a cross of its own
    function rows() {
      nav.battle.classList.toggle('hidden', the.count.battle === 0);
      nav.battle.disabled = the.count.battle === 0;
      nav.battle.setAttribute('data-cross', the.count.battle === 1 ? 'true' : 'false');
    }

    function draw() {
      // _refresh_quick: the set-up changed, or the quick area is to be drawn: it shows the dialog as it is
      if (!setup) return;                       // the dialog says it changed while it is still being built: drawn once it is
      var v = L.view(setup.state(), {mode: the.mode, error: the.error, config: config,
                                     mayStart: the.launch !== 'starting'});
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
      // a battle from what the dialog holds, online or against the computer -- in a tab of its own on
      // the page of the battle, whatever is on that page already (app.js).  One at a time as to the
      // starting: a start that is on its way keeps another from being set going.
      if (the.launch === 'starting') {
        setup.rearm();
        return;
      }
      the.error = '';
      the.launch = 'starting';
      draw();                                       // the set-up is taken: Start is off until the lobby is back
      options.start(the.mode === 'pvp' ? '2' : '1', held);
    }

    function open_replay() {
      // open_replay: a file of a replay is asked for first (PBE.dialogs.open_file; the window's menu had a
      // Load for that, and has none since 2026-12-07), then the replay window on the battle page, in a tab
      // of its own, plays it; the row of the replay stands for it.  Asked for while the replay is on that
      // page already, the file chosen takes the place of the one on show there.  No file chosen: nothing
      // changes.  What becomes of the file is app.js's (start: it is read there; one that is no replay
      // opens nothing).
      if (the.launch === 'starting') return;
      PBE.dialogs.open_file().then(function (file) {
        if (!file || the.launch === 'starting') return;
        the.error = '';
        the.launch = 'starting';
        draw();
        options.start('3', file);
      });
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
    nav.battle.onclick = function () { if (options.show) options.show('battle'); };   // the battles again, from whichever page one is

    fold_sidebar(setting('sidebar') === true);          // as it was left: read, not written
    show_page('home');
    draw();
    // the page has these disabled until now (index.html): nothing of the lobby is to be pressed
    // before what handles it is there
    pve.disabled = false;
    [tier_select, team, byId('lb_more'), nav.home, nav.center, nav.replay, collapse].forEach(function (one) {
      one.disabled = false;
    });
    // the selector of the battle window's theme (web/arena.js): pressed, it chooses the look and says which is on
    if (PBE.arena) PBE.arena.wire(byId('lb_arena'));

    return {
      // the battle centre's set-up, as the page's tests may drive it
      setup: function () { return setup; },
      home: function () {
        // the way back of a window's toolbar (a phone, where the navigation is not on show while a battle is):
        // the lobby's own page, as a row of the navigation shows it.  The windows on the page of the battle stay.
        show_page('home');
      },
      gone: function (kind) {
        // a window is up on the lobby's page, the one on show (app.js): a battle is on, or the replay is
        // shown.  What this window was handed is handed out no more: the set-up may be started from
        // again, and the next Start opens another window.
        kind = kind === 'replay' ? 'replay' : 'battle';
        the.launch = 'in_battle';
        the.kind = kind;
        the.count[kind] += 1;
        setup.rearm();
        rows();
        draw();
        show_page('battle');
      },
      shown: function (kind) {
        // a window already on the page is the one on show (app.js: its tab, or the row of the battles)
        the.kind = kind === 'replay' ? 'replay' : 'battle';
        show_page('battle');
      },
      closed: function (kind, left) {
        // a window is closed (app.js); ``left`` are still on the page of the battle.  None left: the
        // lobby is on its own page again, and a battle may be started from it as before (what a
        // battle window may have kept in the set-up dialog for a rematch is kept where this one reads
        // it).  The set-up is as it was.
        kind = kind === 'replay' ? 'replay' : 'battle';
        the.count[kind] = Math.max(0, the.count[kind] - 1);
        if (!left) {
          the.launch = 'idle';
          the.error = '';
          the.kind = null;
          setup.rearm();
          setup.reload_settings();
          rows();
          draw();
          show_page('home');
          doc.title = 'Pokémon Battle Env';
        } else {
          rows();
        }
      },
      waiting: function (count) {
        // how many battles wait for the user while another window is on show (app.js reads the windows):
        // the row of the battles counts them, in a badge in the room of its cross
        count = Number(count) || 0;
        if (count === the.waiting) return;
        the.waiting = count;
        badge.textContent = count > 9 ? '9+' : String(count);
        badge.classList.toggle('hidden', count <= 0);
        nav.battle.setAttribute('data-badge', count > 0 ? 'true' : 'false');
      },
      back: function () {
        // no window was opened (app.js: the login was cancelled).  The set-up is as it was, and a
        // battle may be started from it again; the windows on the page of the battle, if any, stay.
        the.launch = launch_is_on() ? 'in_battle' : 'idle';
        the.error = '';
        setup.rearm();
        draw();
      },
      failed: function (error) {
        // a battle could not be started: the lobby stays as it was, the set-up may be started
        // from again, and the reason is in the quick area
        the.launch = launch_is_on() ? 'in_battle' : 'failed';
        the.error = L.failText(error && error.name, error && error.message);
        setup.rearm();
        draw();
      },
      layout: function (compact) {
        // fit() laid the page out another way: on a phone the quick area is above, not on the left
        byId('lb_home_hint').textContent = compact ? L.HOME_HINT_PHONE : L.HOME_HINT;
        if (options.resized) options.resized();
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
