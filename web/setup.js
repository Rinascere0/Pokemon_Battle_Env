/* The battle setup: a port of TeamSelectionDialog (ui/dialogs/team_selection.py) and of what it is
   built from: the preview and the check of a team (ui/dialogs/team_preview.py), the browser of the
   presets (ui/dialogs/team_browser.py), the look (ui/dialogs/setup_theme.py, "Midnight Arena"), the small
   widgets (ui/dialogs/setup_widgets.py) and the art (ui/dialogs/team_art.py).  The names are the same
   (choose, select_preset, fill_presets, show_check, set_status, ...), so the two can be read
   side by side.

   Two columns: the rules, the opponent and the source of the team on the left; on the right
   what the source needs over the preview of the team, with the result of its check under it.
   A battle starts only from the team checked last, and only when nothing is wrong with it.

   What touches no element (whether a preset matches a search, the order of the presets, the
   wording of the status line, the drawn icons) is a plain function here, so tests can run it
   under node.  The team itself is parsed and checked on the server (POST api/team/preview) by
   the function the desktop dialog calls, ui.dialogs.team_preview.check_team: the page decides
   nothing about the rules.  dialogs.js opens the dialog itself.

   As a page of the lobby (lobby.js) the set-up is built into a given element instead
   (team_setup({embedded: true, container})), as the desktop's is embedded in ui/lobby.py: it
   has no title bar and no Cancel, Start does not close anything but hands the set-up out, the
   opponent is on offer by the lobby's mode, and it says what changed.  What is handed back
   then is read by the lobby through the names the desktop's dialog has (state, show_opponent,
   rearm, reload_settings). */
(function (root) {
  'use strict';
  var PBE = root.PBE = root.PBE || {};
  var U = PBE.util;

  var MODES = ['file', 'paste', 'preset', 'random'];              // as the settings keep the last source
  var SOURCE_ORDER = ['preset', 'file', 'paste', 'random'];       // as the left column lists them
  var SOURCE_LABELS = {'preset': '预置队伍', 'file': '从文件导入', 'paste': '粘贴 Showdown 文本',
                       'random': '随机队伍'};
  var SORT_LABELS = [['default', '默认顺序'], ['favourites', '收藏优先'], ['recent', '最近使用']];
  // what the status line says while no team is chosen, per source
  var EMPTY_HINTS = {'preset': '还没有选择队伍', 'file': '还没有选择队伍文件', 'paste': '还没有粘贴队伍文本',
                     'random': '这个分级没有预置队伍，抽不出随机队伍'};
  // what the check looked at, once a team has passed it
  var CHECK_SCOPE = '已查：能否解析、EV/IV 上限、性格、特性；未查：分级禁用表（引擎没有）';
  var STATS = [['hp', 'HP'], ['atk', 'Atk'], ['def', 'Def'], ['spa', 'SpA'], ['spd', 'SpD'], ['spe', 'Spe']];
  var RECENT_KEPT = 20;
  var HOVER_DELAY = 450;                     // ms on a card before its set shows
  var LEAVE_DELAY = 260;                     // ms for the pointer to get from the card on to the set

  // ---- the look: ui/dialogs/setup_theme.py ------------------------------------------------------

  var TOKENS = {
    background: '#111722', surface: '#1B2230', card: '#252D3B', border: '#354052', accent: '#729FF2',
    text: '#E6EBF4', muted: '#96A2B5', hover: '#304057', success: '#64C69A', warning: '#E2BE68',
    danger: '#DC7079', special: '#AD91E9', primary: '#3558D6',
    primary_hover: '#4568E8', primary_pressed: '#2F4CB8',
    workspace: '#151F2E', selected: '#304467',       // the lobby's (ui/lobby.py, lobby.js)
  };
  var ON_TYPE_DARK = '#0E1118', ON_TYPE_LIGHT = '#F4F6FC';

  function token(name) {
    return TOKENS[name];
  }

  // WCAG contrast ratio of two colours, 1 (the same) to 21 (black on white).
  function contrast(first, second) {
    function luminance(hex) {
      var linear = [1, 3, 5].map(function (at) {
        var v = parseInt(hex.substr(at, 2), 16) / 255;
        return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
    }
    var one = luminance(first), other = luminance(second);
    return (Math.max(one, other) + 0.05) / (Math.min(one, other) + 0.05);
  }

  // The colour of a type from the engine's own table (engine/ids.py Color, "r, g, b").
  function typeColor(rgb) {
    return '#' + rgb.split(',').map(function (part) {
      return ('0' + parseInt(part, 10).toString(16).toUpperCase()).slice(-2);
    }).join('');
  }

  // Dark or light text, whichever reads better on the colour.
  function textOn(hex) {
    return contrast(ON_TYPE_DARK, hex) >= contrast(ON_TYPE_LIGHT, hex) ? ON_TYPE_DARK : ON_TYPE_LIGHT;
  }

  // ---- icons: ui/dialogs/setup_theme.py draw_icon ------------------------------------------------
  // The same figures, drawn in a square of 100: as inline SVG they need no font and no file.

  function stroked(color, body, width) {
    return '<g fill="none" stroke="' + color + '" stroke-width="' + (width || 10) +
      '" stroke-linecap="round" stroke-linejoin="round">' + body + '</g>';
  }
  function filled(color, body) {
    return '<g fill="' + color + '" stroke="none">' + body + '</g>';
  }

  var STAR_POINTS = (function () {
    var points = [];
    for (var i = 0; i < 10; i++) {
      var angle = (-90 + 36 * i) * Math.PI / 180, radius = i % 2 === 0 ? 0.46 : 0.2;
      points.push((50 + radius * 100 * Math.cos(angle)).toFixed(2) + ',' +
                  (52 + radius * 100 * Math.sin(angle)).toFixed(2));
    }
    return points.join(' ');
  })();

  var ICONS = {
    check: function (c) { return stroked(c, '<polyline points="20,54 43,77 82,28"/>'); },
    cross: function (c) { return stroked(c, '<path d="M28 28L72 72M72 28L28 72"/>'); },
    warning: function (c) {
      return stroked(c, '<polygon points="50,13 90,85 10,85"/><path d="M50 37L50 59"/>') +
        filled(c, '<circle cx="50" cy="72" r="5"/>');
    },
    info: function (c) {
      return stroked(c, '<circle cx="50" cy="50" r="36"/><path d="M50 46L50 69"/>') +
        filled(c, '<circle cx="50" cy="33" r="5"/>');
    },
    search: function (c) { return stroked(c, '<circle cx="38" cy="38" r="24"/><path d="M55 55L86 86"/>'); },
    star: function (c) { return filled(c, '<polygon points="' + STAR_POINTS + '"/>'); },
    star_outline: function (c) { return stroked(c, '<polygon points="' + STAR_POINTS + '"/>'); },
    refresh: function (c) {
      return stroked(c, '<path d="M79.4 33A34 34 0 1 0 76 71.9"/>', 11) +
        filled(c, '<polygon points="50,8 34,27 66,27"/>');
    },
    copy: function (c) {
      return stroked(c, '<rect x="36" y="36" width="50" height="50" rx="8"/>' +
        '<polyline points="14,62 14,22 14,14 64,14"/>');
    },
    export: function (c) {
      return stroked(c, '<polyline points="14,60 14,86 86,86 86,60"/><path d="M50 72L50 14"/>' +
        '<polyline points="32,32 50,14 68,32"/>');
    },
    dice: function (c) {
      return stroked(c, '<rect x="13" y="13" width="74" height="74" rx="18"/>') +
        filled(c, '<circle cx="33" cy="33" r="7"/><circle cx="50" cy="50" r="7"/><circle cx="67" cy="67" r="7"/>');
    },
    lock: function (c) {
      return stroked(c, '<rect x="20" y="46" width="60" height="42" rx="8"/><path d="M67 35A17 23 0 0 0 33 35"/>');
    },
    // The lobby's (lobby.js; ui/lobby.py), on the 18-unit grid of its design
    home: function (c) {
      return stroked(c, '<polyline points="16.7,47.8 50,18.9 83.3,47.8"/>' +
        '<polyline points="26.7,42.2 26.7,80 73.3,80 73.3,42.2"/>');
    },
    battle: function (c) {              // two swords crossed
      return stroked(c, '<path d="M20 20L70 70M60 80L80 60M80 20L30 70M20 60L40 80"/>');
    },
    replay: function (c) {              // a ring open on the right, with an arrow and a play mark
      return stroked(c, '<path d="M80.2 35.9A33.3 33.3 0 1 0 83.1 54.1"/>' +
        '<polyline points="82.8,17.8 82.8,37.8 62.8,37.8"/>') +
        filled(c, '<polygon points="42.2,35 62.8,50 42.2,65"/>');
    },
    bolt: function (c) {
      return stroked(c, '<polygon points="54.4,14.4 25.6,55.6 47.2,55.6 44.4,85.6 74.4,44.4 52.2,44.4"/>');
    },
    chevrons: function (c) {            // fold (to the left)
      return stroked(c, '<polyline points="57.8,26.7 34.4,50 57.8,73.3"/><polyline points="80,26.7 56.7,50 80,73.3"/>');
    },
    chevrons_right: function (c) {      // unfold
      return stroked(c, '<polyline points="42.2,26.7 65.6,50 42.2,73.3"/><polyline points="20,26.7 43.3,50 20,73.3"/>');
    },
    chevron_right: function (c) {
      return stroked(c, '<polyline points="38.9,25 63.9,50 38.9,75"/>');
    },
    chevron_left: function (c) {         // the way back, in the toolbar of a window on a phone (battle.js)
      return stroked(c, '<polyline points="61.1,25 36.1,50 61.1,75"/>');
    },
    more: function (c) {                 // the menu of a battle behind it, in the toolbar of its window: three dots
      return filled(c, '<circle cx="22" cy="50" r="7"/><circle cx="50" cy="50" r="7"/><circle cx="78" cy="50" r="7"/>');
    },
    expand: function (c) {              // the browser's fullscreen, to go in: four brackets opening to the corners
      return stroked(c, '<path d="M14 32L14 14L32 14M68 14L86 14L86 32M86 68L86 86L68 86M32 86L14 86L14 68"/>');
    },
    shrink: function (c) {              // the browser's fullscreen, to come out: the same four brackets pointing back in
      return stroked(c, '<path d="M32 14L32 32L14 32M68 14L68 32L86 32M68 86L68 68L86 68M32 86L32 68L14 68"/>');
    },
    cards: function (c) {               // the row of a game of the lobby (ui/games.py): two cards, the one in front with a diamond
      return stroked(c, '<polyline points="52.2,14.4 77.2,14.4 77.2,45.6"/>' +                  // of the one behind: its top and right edges
        '<rect x="22.8" y="28.9" width="43.9" height="56.7" rx="6.7"/>') +
        filled(c, '<polygon points="44.7,46.7 56.4,57.2 44.7,67.8 33.1,57.2"/>');
    },
    // The battle window's (battle.js, fx.js; ui/battle_widgets.py, ui/fx_player.py), back on the 100-unit grid
    speed1: function (c) { return filled(c, '<polygon points="34,26 74,50 34,74"/>'); },
    speed2: function (c) { return filled(c, '<polygon points="20,30 46,50 20,70"/><polygon points="54,30 80,50 54,70"/>'); },
    speed4: function (c) {
      return filled(c, '<polygon points="14,33 34,50 14,67"/><polygon points="41,33 61,50 41,67"/>' +
        '<polygon points="68,33 88,50 68,67"/>');
    },
    sparkle: function (c) {            // the animation: a four-pointed star and a small one
      return filled(c, '<polygon points="50,12 57.5,42.5 88,50 57.5,57.5 50,88 42.5,57.5 12,50 42.5,42.5"/>' +
        '<polygon points="76,14 79.5,23.5 89,27 79.5,30.5 76,40 72.5,30.5 63,27 72.5,23.5"/>');
    },
    sound: function (c) {              // a speaker and its two waves
      return filled(c, '<polygon points="16,38 32,38 52,20 52,80 32,62 16,62"/>') +
        stroked(c, '<path d="M62 38A12 12 0 0 1 62 62M70 28A22 22 0 0 1 70 72"/>', 9);
    },
    pokeball: function (c) {           // the label at the left of the slots: a Poké Ball -- its top half filled, the rim and
      return filled(c, '<path d="M19.5 50A30.5 30.5 0 0 1 80.5 50L63 50A13 13 0 0 0 37 50Z"/>') +   // the band round the button, the button
        stroked(c, '<circle cx="50" cy="50" r="35"/><path d="M20 50H32M68 50H80"/>', 9) +
        filled(c, '<circle cx="50" cy="50" r="7.5"/>');
    },
  };

  // An icon in `kind` (see ICONS) drawn in `color`, `size` × `size` CSS pixels.
  function icon(kind, color, size) {
    if (!ICONS[kind]) throw new Error('unknown icon: ' + kind);
    var s = size || 16;
    return '<svg width="' + s + '" height="' + s + '" viewBox="0 0 100 100" aria-hidden="true" focusable="false">' +
      ICONS[kind](color) + '</svg>';
  }

  // ---- the browser of the presets: ui/dialogs/team_browser.py -------------------------------------

  function tokensOf(text) {
    // PresetFilter.set_query: lower-cased, then split on the blanks, whatever they are
    var found = String(text || '').toLowerCase().match(/\S+/g);
    return found || [];
  }

  // PresetFilter.matches: whether a preset passes the search `tokens` (all of them) and the
  // `tag` filter.  A token is looked for in the name, the file name, the species and the tags,
  // without regard to case; a number (16, #016) is the preset's own number.
  function matches(preset, tokens, tag) {
    if (tag !== null && tag !== undefined && preset.tags.indexOf(tag) < 0) return false;
    for (var i = 0; i < tokens.length; i++) {
      var token = String(tokens[i]).toLowerCase(), digits = token.replace(/^#+/, '');
      if (/^\d+$/.test(digits)) {
        if (parseInt(digits, 10) !== preset.tid) return false;
        continue;
      }
      if (preset.label.toLowerCase().indexOf(token) >= 0 || preset.slug.toLowerCase().indexOf(token) >= 0 ||
          preset.species.some(function (one) { return one.toLowerCase().indexOf(token) >= 0; }) ||
          preset.tags.some(function (one) { return one.toLowerCase().indexOf(token) >= 0; })) continue;
      return false;
    }
    return true;
  }

  // PresetFilter.lessThan: the presets in the order chosen ('default' by number, 'favourites'
  // with the favourites first, 'recent' with the lately used first; by number among equals).
  function order(presets, by, favourites, recent) {
    var rank = {};
    recent.forEach(function (tid, at) { rank[tid] = at; });
    function key(preset) {
      if (by === 'favourites') return [favourites.indexOf(preset.tid) < 0 ? 1 : 0, preset.tid];
      if (by === 'recent') {
        return [Object.prototype.hasOwnProperty.call(rank, preset.tid) ? rank[preset.tid] : recent.length, preset.tid];
      }
      return [0, preset.tid];
    }
    return presets.slice().sort(function (a, b) {
      var x = key(a), y = key(b);
      return x[0] - y[0] || x[1] - y[1];
    });
  }

  // ---- the status line: TeamSelectionDialog._invalid_title and _show_status -----------------

  function invalidTitle(check) {
    var codes = check.issues.map(function (issue) { return issue.code; });
    var unreadable = codes.filter(function (code) { return code === 'parse'; }).length;
    if (codes.indexOf('read') >= 0) return '读取失败';
    if (codes.indexOf('count') >= 0) {
      return '队伍不完整 · 读到 ' + check.built + ' 只' + (unreadable ? '，其中 ' + unreadable + ' 只无法解析' : '');
    }
    if (unreadable === codes.length) return check.built === 0 ? '解析失败' : unreadable + ' 只无法解析';
    return '队伍不合法 · ' + check.issues.length + ' 处问题';
  }

  // What the status line says of a check: {state, text, note, count}.  `presetCount` is how
  // many presets the tier has and `tierLabel` its name (said of a random team).
  function statusOf(check, mode, emptyHint, tierLabel, presetCount) {
    var count = check.status === 'empty' ? '' : check.built + ' / 6';
    if (check.status === 'empty') return {state: 'empty', text: emptyHint, note: '', count: ''};
    if (check.status === 'unchecked') return {state: 'unchecked', text: '无法校验', note: check.reason, count: count};
    if (check.status === 'invalid') {
      return {state: 'invalid', text: invalidTitle(check), note: check.issues[0].message, count: count};
    }
    var note = CHECK_SCOPE;
    if (mode === 'random') note = '随机抽取自 ' + tierLabel + ' 的 ' + presetCount + ' 套预置队伍。' + CHECK_SCOPE;
    return {state: 'valid', text: '队伍完整 · 数据检查通过', note: note, count: count};
  }

  // ---- the art: ui/dialogs/team_art.py -------------------------------------------------------------
  // The server says where the art of a Pokémon is (the "sprite" of a place in a team, the
  // "icons" of a preset: WebServer.sprite_url and icon_url), as the desktop dialog finds it
  // under the assets, so the page asks for no file that is not there.

  // An <img> that shows the art at `url`; `fallback` is called at once when there is none
  // (team_art.placeholder: an empty ring).
  function setImage(img, url, fallback) {
    img.onload = img.onerror = null;
    if (!url) {
      img.removeAttribute('src');
      if (fallback) fallback();
      return;
    }
    img.onerror = function () { img.onerror = img.onload = null; if (fallback) fallback(); };
    img.onload = function () { img.onerror = img.onload = null; };
    img.setAttribute('src', url);
  }

  // ---- what depends on whether the opponent is on offer -------------------------------------
  // It is against the computer (the 1p mode; the lobby's 人机 PVE) and is not online, where the
  // server pairs the players and the opponent's team is not seen (TeamSelectionDialog:
  // _pasted_hint, _random_note, _start_text).

  function pastedHint(opponentShown) {
    return opponentShown ? '粘贴的文本会留到下一次打开。' : '联机时队伍会原样发给服务器。';
  }
  function randomNote(opponentShown) {
    return opponentShown ? '开局用的就是预览里的这一套；对手的队伍同样从这个分级里随机抽。'
                         : '同一台机器上的对局用的就是预览里的这一套；联机时服务器按这一局的分级另抽一套，不一定是这一套。';
  }
  // Start: `embedded` is the page of the lobby; a window's dialog says one thing for good
  function startText(opponentShown, chooseOpponent, embedded) {
    if (embedded) return opponentShown ? '开始对战  →' : '进入联机  →';
    return chooseOpponent ? '开始对战  →' : '确定';
  }
  function pad3(tid) {
    return ('00' + tid).slice(-3);
  }
  // TeamSelectionDialog.preset_label: the number of a preset and the name the browser shows
  // for it, as the lobby's menu of teams writes it
  function presetLabel(preset) {
    // A file name that gives no name shows as "Team #N" on a row of the browser (Preset.label);
    // the lobby's menu says the number alone then, as preset_label does
    var named = preset.label && preset.label !== 'Team #' + preset.tid;
    return '#' + pad3(preset.tid) + (named ? ' ' + preset.label : '');
  }

  // Online matchmaking tier hierarchy (data/teams.py TIER_ORDER / TIER_RANK, pending issue 89):
  // lower-tier teams may play up in a higher tier (with a lower-tier recommendation), never down.
  var TIER_ORDER = ['uu', 'ou', 'ubers'];
  var TIER_LABELS = {ou: 'OU', ubers: 'Ubers', uu: 'UU'};
  var TIER_RANK = {uu: 0, ou: 1, ubers: 2};
  function tierLabel(name, config) {
    var list = config && config.tiers;
    if (list) {
      for (var i = 0; i < list.length; i++) if (list[i].name === name) return list[i].label;
    }
    return TIER_LABELS[name] || String(name || '');
  }
  function tierRank(name, config) {
    var list = config && config.tiers;
    if (list) {
      for (var i = 0; i < list.length; i++) {
        if (list[i].name === name && typeof list[i].rank === 'number') return list[i].rank;
      }
    }
    return TIER_RANK[name];
  }
  function canPlayInTier(teamTier, matchTier, config) {
    var own = tierRank(teamTier, config), target = tierRank(matchTier, config);
    return own !== undefined && target !== undefined && own <= target;
  }
  function allowedMatchTiers(teamTier, config) {
    return TIER_ORDER.filter(function (name) { return canPlayInTier(teamTier, name, config); });
  }
  function tierMismatchNotice(teamTier, matchTier, config) {
    var own = tierRank(teamTier, config), target = tierRank(matchTier, config);
    if (own === undefined || target === undefined || target <= own) return '';
    return '当前队伍为 ' + tierLabel(teamTier, config) + ' 分级，跨分级进入 ' +
      tierLabel(matchTier, config) + '：推荐选择更低分级（' + tierLabel(teamTier, config) + '）。';
  }
  function matchTierOptions(teamTier, config) {
    return TIER_ORDER.map(function (name) {
      var allowed = canPlayInTier(teamTier, name, config);
      var label = tierLabel(name, config);
      return {name: name, label: label, allowed: allowed,
              text: allowed ? label : label + '（不可低于队伍分级）'};
    });
  }

  // the arrow a combo box has (ComboBox.paintEvent): the same one on the lobby's combos
  var ARROW = '<svg width="9" height="7" viewBox="0 0 9 7" aria-hidden="true" focusable="false">' +
    '<path d="M0.8 1.8L4.5 5.2L8.2 1.8" fill="none" stroke="currentColor" stroke-width="1.6" ' +
    'stroke-linecap="round" stroke-linejoin="round"/></svg>';

  PBE.setup = {
    TOKENS: TOKENS, MODES: MODES, SOURCE_ORDER: SOURCE_ORDER, SOURCE_LABELS: SOURCE_LABELS,
    SORT_LABELS: SORT_LABELS, EMPTY_HINTS: EMPTY_HINTS, CHECK_SCOPE: CHECK_SCOPE, STATS: STATS,
    TIER_ORDER: TIER_ORDER, TIER_LABELS: TIER_LABELS, TIER_RANK: TIER_RANK,
    tierLabel: tierLabel, tierRank: tierRank, canPlayInTier: canPlayInTier,
    allowedMatchTiers: allowedMatchTiers, tierMismatchNotice: tierMismatchNotice,
    matchTierOptions: matchTierOptions,
    token: token, contrast: contrast, typeColor: typeColor, textOn: textOn, icon: icon,
    tokensOf: tokensOf, matches: matches, order: order,
    invalidTitle: invalidTitle, statusOf: statusOf, setImage: setImage,
    pastedHint: pastedHint, randomNote: randomNote, startText: startText, presetLabel: presetLabel,
    comboArrow: function () { return ARROW; },
  };

  // ---- small things the dialog is built from ------------------------------------------------

  // QSettings('Pokemon_Battle_Env', 'battle setup'): the last choice, in the browser's own storage
  var SETTINGS = 'Pokemon_Battle_Env/battle setup/';

  function el(tag, className, parent) {
    var e = root.document.createElement(tag);
    if (className) e.className = className;
    if (parent) parent.appendChild(e);
    return e;
  }
  function line(tag, className, content, parent) {
    var e = el(tag, className, parent);
    e.textContent = content;
    return e;
  }
  // an icon in its own box, so that it lines up with the text beside it
  function art(parent, kind, color, size) {
    var box = el('span', 'su-art', parent);
    box.innerHTML = icon(kind, color, size);
    return box;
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
      // a browser that keeps no storage: the next dialog starts from the defaults
    }
  }
  // _read_ids: a list of whole numbers kept in the settings
  function idsOf(key) {
    var value = setting(key);
    return Array.isArray(value) ? value.filter(function (tid) { return typeof tid === 'number' && isFinite(tid); }) : [];
  }
  function numberOrNone(value) {
    // int(s.value('team/preset', '', type=str)): '' and what is not a number are no preset
    var text = value === '' || value === null || value === undefined ? '' : String(value).trim();
    return /^[+-]?\d+$/.test(text) ? parseInt(text, 10) : null;
  }

  function team_setup(options) {
    options = options || {};
    var embedded = !!options.embedded;          // a page of the lobby, not a dialog of its own
    var lobby_page = null, handle = null;      // built into a page: that page, and what the lobby is handed
    var config = PBE.config, tiers = config.tiers, levels = config.ai_levels;
    var S = PBE.setup, T = S.token;

    var build = function (body, dialog) {
      dialog.box.classList.add('setup');
      if (embedded) dialog.box.classList.add('setup-embedded');

      // ---- what is chosen (the fields of TeamSelectionDialog) ---------------------------
      // The opponent's level is on offer against the computer, and in a page by the lobby's mode
      var choose_opponent = !!options.choose_opponent || embedded;
      var online = !!options.online || embedded;     // whether online matchmaking tier can be offered
      var notify = options.changed || function () {}; // a page: the lobby draws its quick area again
      var opponent_shown = choose_opponent;          // show_opponent: online it is not on offer
      var current_match_tier = null;                 // remembered matchmaking tier while switching modes
      var locked_tier = options.tier || null;        // the tier of a game decided before the dialog opened
      var file_name = null, file_text = null;
      var random_id = null, random_tier = null;
      var favourites = [], recent = [];
      var tag = null, sort = 'default';
      var preset_ids = [];                           // the presets of the tier, in the order they are listed
      var shown = [];                                // the ids on the rows, in their order
      var selected = null;                           // the browser's current row
      var check = {status: 'empty', sets: [], issues: []};   // the check of the team shown
      var check_key = null, revision = 0;
      var setup = null;                              // what the dialog hands back, once it accepted
      var hover_slot = null, closed_slot = null, hover_timer = null, leave_timer = null;
      var allTags = config.preset_tags || [];
      var hoverCapable = !(root.matchMedia && root.matchMedia('(hover: none)').matches);
      var checked = {};                              // preset id → what the server said of it
      var shown_is_current = true;                   // whether what is shown is the team the source points at

      function tier_of(name) {
        for (var i = 0; i < tiers.length; i++) if (tiers[i].name === name) return tiers[i];
        return tiers[0];
      }
      var current_mode = 'preset';
      function mode() {
        return current_mode;
      }

      // ---- the layout: _build() -----------------------------------------------------------

      var root_box = el('div', 'setup-root', body);

      var header = el('div', 'setup-header', root_box);
      var titles = el('div', 'setup-titles', header);
      line('div', 'setup-title', choose_opponent ? '对战准备' : '选择队伍', titles);
      line('div', 'setup-subtitle', '一局只打一个分级：你和对手的队伍都从这里出', titles);
      line('div', 'gen-badge', 'GEN VII · USUM', header);
      if (embedded) header.classList.add('hidden');   // a page: its head is the lobby's

      var scroll = el('div', 'setup-scroll', root_box);
      var columns = el('div', 'setup-body', scroll);
      var side = el('div', 'side-panel', columns);
      var main = el('div', 'setup-main', columns);

      // a combo box: the select on the theme's colours, with the arrow the theme draws itself
      // (ComboBox.paintEvent: the platform's arrow is dark and cannot be seen on the dark ground)
      function combo(parent, name) {
        var box = el('span', 'su-combo', parent);
        var select = el('select', '', box);
        select.setAttribute('aria-label', name);
        var arrow = el('span', 'su-art', box);
        arrow.innerHTML = ARROW;
        return select;
      }
      function option(select, value, label) {
        var one = el('option', '', select);
        one.value = value;
        one.textContent = label;
        return one;
      }

      // -- the left column: the rules, the opponent, the source
      line('div', 'section-title', '对战规则', side);
      var form = el('div', 'rule-form', side);
      line('span', 'field-label', '世代', form);
      line('span', 'field-value', 'Gen 7 · USUM', form);
      line('span', 'field-label', '分级', form);
      var tier_select = combo(form, '分级');
      tiers.forEach(function (one) { option(tier_select, one.name, one.label); });
      tier_select.title = '这一局双方的队伍都来自这个分级：预置队伍只列它的，电脑对手和随机队伍也从里面抽。';
      line('span', 'field-label', '模式', form);
      line('span', 'field-value', '单打 6v6 · Lv.100', form);
      var match_label = line('span', 'field-label', '匹配分级', form);
      var match_tier_select = combo(form, '匹配分级');
      match_tier_select.title = '联机排队的分级：低分级队伍可跨级挑战更高分级（不推荐），高分级队伍不可进低分级。';
      var tier_note = line('div', 'field-note', '预置队伍、随机队伍和电脑对手的队伍都来自这个分级。', side);
      var match_warn = line('div', 'field-note warn hidden', '', side);

      var opponent = null, ai_note = null, ai_title = null;
      if (choose_opponent) {
        ai_title = line('div', 'section-title', 'AI 对手', side);
        opponent = combo(side, 'AI 对手');
        levels.forEach(function (level) {
          // the level's name on the list, and which of them is the default
          option(opponent, level, ((config.ai_names || {})[level] || level) + (level === 'genius' ? '（默认）' : ''));
        });
        opponent.title = '对接下来这一局的电脑对手生效。';
        ai_note = line('div', 'field-note', '', side);
      }

      line('div', 'section-title', '队伍来源', side);
      var sources = el('div', 'source-list', side);
      var source_buttons = {};
      S.SOURCE_ORDER.forEach(function (name) {
        var button = line('button', 'source-item', S.SOURCE_LABELS[name], sources);
        button.type = 'button';
        button.setAttribute('data-mode', name);
        button.setAttribute('aria-pressed', 'false');
        button.onclick = function () { choose(name); };
        source_buttons[name] = button;
      });

      // -- the right column: the page of the source, over the preview
      var pages = el('div', 'pages', main);
      var page = {};

      // the presets: search, sort, the tags, the list
      page.preset = el('div', 'page', pages);
      var browser_head = el('div', 'browser-head', page.preset);
      var search_box = el('span', 'search-box', browser_head);
      var search = el('input', '', search_box);
      search.type = 'text';
      search.placeholder = '搜索预置队伍：名称、编号、精灵或标签';
      search.setAttribute('aria-label', '搜索预置队伍');
      search.setAttribute('autocomplete', 'off');
      search.setAttribute('autocapitalize', 'off');
      search.setAttribute('spellcheck', 'false');
      art(search_box, 'search', T('muted'), 14);
      var search_clear = el('button', 'search-clear', search_box);
      search_clear.type = 'button';
      search_clear.title = '清空搜索';
      search_clear.setAttribute('aria-label', '清空搜索');
      search_clear.innerHTML = icon('cross', T('muted'), 14);
      var sort_select = combo(browser_head, '排序');
      S.SORT_LABELS.forEach(function (one) { option(sort_select, one[0], one[1]); });

      var tags_row = el('div', 'tags-row', page.preset);
      var chip_strip = el('div', 'chip-strip', tags_row);
      var chips = {};
      function chip(label, name) {
        var one = line('button', 'chip', label, chip_strip);
        one.type = 'button';
        one.setAttribute('aria-pressed', 'false');
        one.onclick = function () { set_tag_filter(name); };
        chips[name === null ? '' : name] = one;
        return one;
      }
      chip('全部', null);
      allTags.forEach(function (name) { chip(name, name); });
      var count = line('span', 'page-meta', '', tags_row);

      var list_stack = el('div', 'list-stack', page.preset);
      var browser = el('div', 'preset-list', list_stack);
      browser.setAttribute('role', 'listbox');
      browser.setAttribute('aria-label', '预置队伍');
      var empty = el('div', 'empty-state hidden', list_stack);
      var empty_label = line('div', 'empty-text', '没有匹配的队伍', empty);
      var clear_button = line('button', 'su-btn ghost', '清空搜索和筛选', empty);
      clear_button.type = 'button';

      // a file: dropped on the page or browsed for
      page.file = el('div', 'page', pages);
      var drop_zone = el('div', 'drop-zone', page.file);
      drop_zone.setAttribute('role', 'button');
      drop_zone.tabIndex = 0;
      art(drop_zone, 'copy', T('muted'), 30);
      line('div', 'drop-hint', '把 Showdown 导出的队伍文件拖到这里，或', drop_zone);
      var browse_row = el('div', 'drop-action', drop_zone);
      var browse = line('button', 'su-btn', '选择文件…', browse_row);
      browse.type = 'button';
      var file_label = line('div', 'file-path', '还没有选择文件。', page.file);
      var file_input = el('input', 'hidden', page.file);
      file_input.type = 'file';
      file_input.accept = '.txt,text/plain';

      // pasted text
      page.paste = el('div', 'page', pages);
      var paste = el('textarea', 'team-editor', page.paste);
      paste.placeholder = '把 Showdown 导出的队伍文本粘贴到这里（Ctrl+V，或用下面的按钮）';
      paste.spellcheck = false;
      var paste_row = el('div', 'editor-row', page.paste);
      var paste_note = line('span', 'hint', S.pastedHint(opponent_shown), paste_row);
      var paste_button = line('button', 'su-btn', '粘贴剪贴板', paste_row);
      paste_button.type = 'button';
      var clear_paste = line('button', 'su-btn', '清空', paste_row);
      clear_paste.type = 'button';

      // a random team, drawn in the dialog
      page.random = el('div', 'page', pages);
      var info_card = el('div', 'info-card', page.random);
      art(info_card, 'dice', T('special'), 34);
      var info_text = el('div', 'info-text-box', info_card);
      var random_label = line('div', 'info-text', '', info_text);
      var random_hint = line('div', 'hint', S.randomNote(opponent_shown), info_text);
      var reroll = line('button', 'su-btn reroll', ' 换一套', info_card);
      reroll.type = 'button';
      reroll.insertBefore(art(reroll, 'refresh', T('muted'), 14), reroll.firstChild);

      // -- the preview: TeamPreview.  Six cards or the text, the status line, the actions.
      var SPRITE = 56;
      var preview = el('div', 'preview-panel', main);
      var preview_head = el('div', 'preview-head', preview);
      line('span', 'page-title', '队伍预览', preview_head);
      var team_name = line('span', 'team-name', '', preview_head);
      var view_cards = line('button', 'segment', '卡片', preview_head);
      var view_text = line('button', 'segment', '文本', preview_head);
      var stack = el('div', 'preview-stack', preview);
      var cards_grid = el('div', 'cards', stack);
      var team_text = el('div', 'team-text', stack);        // read-only: the whole lines
      team_text.tabIndex = 0;

      // a small label with a type's name on the engine's colour for the type
      function type_tag(parent, name) {
        var one = line('span', 'type-tag', name, parent);
        var rgb = config.color[String(name).toLowerCase()];
        if (rgb !== undefined) {
          var hex = S.typeColor(rgb);
          one.style.setProperty('--tag', hex);
          one.style.setProperty('--on', S.textOn(hex));
        }
        return one;
      }
      // the tags of `types` in place of those in `holder`
      function replace_tags(holder, types) {
        while (holder.firstChild) holder.removeChild(holder.firstChild);
        (types || []).forEach(function (name) { if (name) type_tag(holder, name); });
      }

      // one of the six places of the team: PokemonCard
      function build_card(slot) {
        var card = el('div', 'pkm-card', cards_grid);
        card.tabIndex = 0;
        card.setAttribute('role', 'button');
        card.setAttribute('data-slot', slot);
        var body = el('div', 'pkm-body hidden', card);
        var top = el('div', 'pkm-top', body);
        var sprite_box = el('span', 'pkm-sprite', top);
        var canvas = el('canvas', '', sprite_box);        // the first frame of the sprite, as the client's cards show it
        canvas.width = canvas.height = SPRITE * 2;
        var facts = el('div', 'pkm-facts', top);
        var names = el('div', 'pkm-names', facts);
        var name = line('span', 'pkm-name', '', names);
        var gender = line('span', 'pkm-gender', '', names);
        var item = line('span', 'pkm-item', '', facts);
        var types = el('div', 'pkm-types', body);
        var type_tags = el('span', 'pkm-type-tags', types);
        var alert = el('span', 'pkm-alert su-art hidden', types);
        alert.innerHTML = icon('warning', T('danger'), 14);
        var vacant = line('div', 'pkm-empty', '第 ' + (slot + 1) + ' 只', card);
        var place = {card: card, body: body, canvas: canvas, name: name, gender: gender, item: item,
                     type_tags: type_tags, alert: alert, vacant: vacant};
        card.onclick = function () { on_card_clicked(slot); };
        if (hoverCapable) {
          card.onmouseenter = function () { on_card_hovered(slot, true); };
          card.onmouseleave = function () { on_card_hovered(slot, false); };
        }
        card.onkeydown = function (event) {              // the client's card answers Space and Return
          if (event.key === ' ' || event.key === 'Enter') { event.preventDefault(); on_card_clicked(slot); }
        };
        return place;
      }
      var cards = [], slot;
      for (slot = 0; slot < 6; slot++) cards.push(build_card(slot));

      var status_row = el('div', 'status-row', preview);
      var status_icon = el('span', 'su-art status-icon', status_row);
      var status_text = line('span', 'status-text', '', status_row);
      var issue_chips = el('span', 'issues', status_row);  // one chip per issue, where the note is while all is well
      var status_note = line('span', 'status-note', '', status_row);
      var status_count = line('span', 'status-count', '', status_row);

      function action_button(label, kind, parent) {
        var button = line('button', 'su-btn', ' ' + label, parent);
        button.type = 'button';
        button.insertBefore(art(button, kind, T('muted'), 14), button.firstChild);
        return button;
      }
      var actions = el('div', 'preview-actions', preview);
      var btn_copy = action_button('复制文本', 'copy', actions);
      var btn_export = action_button('导出…', 'export', actions);
      var btn_favourite = action_button('收藏', 'star_outline', actions);
      var btn_recheck = action_button('重新校验', 'refresh', actions);
      var message = line('span', 'action-message', '', actions);

      // -- the footer: the rules in short, and cancel / start
      var footer = el('div', 'setup-footer', root_box);
      line('span', 'summary-chip', '单打 6v6 · Lv.100', footer);
      var rule_tier = line('span', 'summary-chip', '', footer);
      var rule_ai = choose_opponent ? line('span', 'summary-chip', '', footer) : null;
      // on a phone the status line is away under the cards: the footer says how the check went
      var foot_status = line('span', 'foot-status', '', footer);
      el('span', 'foot-space', footer);
      var cancel = line('button', 'su-btn', '取消', footer);
      cancel.type = 'button';
      var start = line('button', 'su-btn primary',
                       S.startText(opponent_shown, !!options.choose_opponent, embedded), footer);
      start.type = 'button';
      if (embedded) cancel.classList.add('hidden');   // a page is not left by a button of its own

      // -- the set of one Pokémon, shown over the dialog beside its card: PokemonDetail
      var DETAIL_SPRITE = 80, LEAST_WIDTH = 280;        // narrower than this beside a card it is not worth showing
      var detail = el('div', 'detail-popover hidden', root_box);
      detail.setAttribute('role', 'dialog');
      detail.setAttribute('aria-label', '配置');
      var detail_head = el('div', 'detail-head', detail);
      var detail_img = el('img', 'detail-sprite', detail_head);
      detail_img.alt = '';
      var detail_facts = el('div', 'detail-facts', detail_head);
      var detail_title = el('div', 'detail-title', detail_facts);
      var detail_name = line('span', 'detail-name', '', detail_title);
      var detail_gender = line('span', 'detail-meta', '', detail_title);
      detail_gender.title = '等级是引擎按规则的默认：队伍文本里不写等级。';
      var detail_close = el('button', 'icon-button', detail_title);
      detail_close.type = 'button';
      detail_close.title = '关闭（Esc）';
      detail_close.setAttribute('aria-label', '关闭');
      detail_close.innerHTML = icon('cross', T('muted'), 14);
      var detail_types = el('div', 'detail-types', detail_facts);
      var detail_grid = el('div', 'detail-grid', detail_facts);
      // a caption and its value on the detail's grid; a wide one has the row to itself
      function detail_field(label, wide) {
        line('span', 'detail-key', label, detail_grid);
        return line('span', 'detail-value' + (wide ? ' wide' : ''), '', detail_grid);
      }
      var field_item = detail_field('道具', false);
      var field_ability = detail_field('特性', false);
      var field_nature = detail_field('性格', true);
      var detail_form = line('div', 'detail-meta form-note hidden', '', detail_facts);
      var mega = el('div', 'mega hidden', detail_facts);
      var mega_img = el('img', 'mega-sprite', mega);
      mega_img.alt = '';
      var mega_label = line('span', 'detail-meta', '', mega);

      var detail_body = el('div', 'detail-body', detail);
      var ev_box = el('div', 'detail-col ev', detail_body);   // 5 parts of the width, the stats 4
      line('div', 'detail-section', '努力值 EV（每项上限 252，合计 510）', ev_box);
      var ev_rows = {};
      S.STATS.forEach(function (stat) {                // EvBars: one bar per stat
        var row = el('div', 'ev-row', ev_box);
        line('span', 'ev-key', stat[1], row);
        var track = el('span', 'ev-track', row);
        var fill = el('span', 'ev-fill', track);
        var value = line('span', 'ev-value', '0', row);
        ev_rows[stat[0]] = {fill: fill, value: value};
      });
      var ev_total = line('div', 'detail-meta', '', ev_box);
      var stat_box = el('div', 'detail-col stats', detail_body);
      line('div', 'detail-section', '能力值（引擎由此算出）', stat_box);
      var stat_values = {};
      S.STATS.forEach(function (stat) {
        var row = el('div', 'stat-row', stat_box);
        line('span', 'detail-key', stat[1], row);
        stat_values[stat[0]] = line('span', 'detail-value', '', row);
      });
      line('div', 'detail-section', '个体值 IV', stat_box);
      var ivs_label = line('div', 'detail-value ivs', '', stat_box);
      line('div', 'detail-section moves', '招式', detail);
      var move_rows = [];
      for (slot = 0; slot < 4; slot++) {
        var row = el('div', 'move-row', detail);
        var tags = el('span', 'move-type', row);        // 64px: the tag, then room
        move_rows.push({tags: tags, name: line('span', 'move-name', '', row),
                        meta: line('span', 'move-meta', '', row)});
      }
      var detail_issues = line('div', 'detail-issues hidden', '', detail);
      detail_close.onclick = hide_detail;

      // ---- the list of presets ---------------------------------------------------------------

      var row_elements = [];

      function pad3(tid) {
        return ('00' + tid).slice(-3);
      }
      function rgba(hex, alpha) {
        return 'rgba(' + [1, 3, 5].map(function (at) { return parseInt(hex.substr(at, 2), 16); }).join(', ') + ',' + alpha + ')';
      }
      // what the browser has of a preset, from /api/presets (ui/dialogs/team_browser.py: Preset)
      function preset_of(tid) {
        var one = PBE.presets && PBE.presets[tid];
        return one ? {tid: tid, label: one.label, slug: one.slug || '', file: one.file, species: one.species || [],
                      icons: one.icons || [], tags: one.tags || [], named: one.named || []}
          : {tid: tid, label: 'Team #' + tid, slug: '', file: '', species: [], icons: [], tags: [], named: []};
      }
      function model() {                                 // PresetModel: the presets of the tier, in the order they are listed
        return preset_ids.map(preset_of);
      }
      function preset_title(tid) {
        var one = preset_of(tid);
        return '#' + pad3(tid) + (one.label ? ' · ' + one.label : '');
      }
      function preset_tip(one) {
        var lines = [one.label + '  ·  #' + pad3(one.tid)];
        if (one.file) lines.push('文件: ' + one.file);
        if (one.species.length) lines.push('精灵: ' + one.species.join(' · '));
        if (one.tags.length) {
          lines.push('标签: ' + one.tags.map(function (tag_name) {
            return tag_name + (one.named.indexOf(tag_name) >= 0 ? '' : '（由队伍内容推得）');
          }).join(', '));
        }
        return lines.join('\n');
      }

      // PresetDelegate: how one preset is drawn, its star a button of its own
      function build_row(one, fragment) {
        var row = el('div', 'preset-row', fragment);
        row.setAttribute('role', 'option');
        row.setAttribute('data-tid', one.tid);
        row.setAttribute('aria-selected', 'false');
        var favourite = favourites.indexOf(one.tid) >= 0;
        var star = el('button', 'star' + (favourite ? ' on' : ''), row);
        star.type = 'button';
        star.title = favourite ? '取消收藏' : '收藏';
        star.setAttribute('aria-label', star.title + ' ' + one.label);
        star.innerHTML = icon(favourite ? 'star' : 'star_outline', favourite ? T('warning') : rgba(T('muted'), 0.55), 16);
        star.onclick = function (event) {
          event.stopPropagation();
          toggle_favourite(one.tid);
        };
        var words = el('span', 'row-text', row);
        var title = el('span', 'row-title', words);
        line('span', 'row-number', '#' + pad3(one.tid), title);
        line('span', 'row-name', one.label, title);
        one.tags.slice(0, 2).forEach(function (name) {   // the first tags
          line('span', 'row-tag' + (one.named.indexOf(name) >= 0 ? '' : ' inferred'), name, title);
        });
        line('span', 'row-species', one.species.length ? one.species.join(' · ') : '（读不出队伍里的精灵）', words);
        var icons = el('span', 'row-icons', row);
        for (var i = 0; i < 6; i++) {
          var cell = el('span', 'row-icon', icons);
          if (i < one.species.length) {
            var img = el('img', '', cell);
            img.alt = '';
            S.setImage(img, one.icons[i], function () { cell.classList.add('missing'); });
          } else {
            cell.classList.add('missing');               // a dotted ring: no Pokémon was read here
          }
        }
        U.setTip(row, preset_tip(one));
        row.onclick = function () { select_row(one.tid); };
        return row;
      }

      function render_rows() {
        var fragment = root.document.createDocumentFragment();
        row_elements = shown.map(function (tid) { return build_row(preset_of(tid), fragment); });
        while (browser.firstChild) browser.removeChild(browser.firstChild);
        browser.appendChild(fragment);
        mark_current_row();
      }
      function mark_current_row() {
        row_elements.forEach(function (row) {
          var on = Number(row.getAttribute('data-tid')) === selected;
          row.classList.toggle('selected', on);
          row.setAttribute('aria-selected', on ? 'true' : 'false');
        });
      }
      // select_preset: make preset `tid` the current row (when the filter shows it)
      function select_preset(tid) {
        var row = tid === null ? -1 : shown.indexOf(tid);
        var before = selected;
        selected = row >= 0 ? tid : null;
        mark_current_row();
        if (row >= 0 && row_elements[row] && row_elements[row].scrollIntoView) {
          row_elements[row].scrollIntoView({block: 'nearest'});
        }
        if (before !== selected) refresh();
      }
      function select_row(tid) {
        select_preset(tid);
        refresh();
      }

      // PresetFilter: the search, the tag and the order over the presets of the tier.
      // `keep` is made the current row when the filter shows it (fill_presets); else the row
      // chosen so far stays current, and a row is current whenever there is one (_on_rows_changed).
      function apply_filter(keep) {
        var tokens = S.tokensOf(search.value);
        shown = S.order(model().filter(function (one) { return S.matches(one, tokens, tag); }),
                        sort, favourites, recent).map(function (one) { return one.tid; });
        if (keep === undefined) keep = selected;
        render_rows();
        if (shown.indexOf(keep) < 0) keep = shown.length ? shown[0] : null;
        selected = keep;
        mark_current_row();
        update_count();
        refresh();
        if (check.status === 'empty') show_status();     // why nothing is shown may have changed with the rows
      }

      function update_count() {
        var total = preset_ids.length, visible = shown.length;
        count.textContent = visible === total ? total + ' 套' : visible + ' / ' + total + ' 套';
        browser.classList.toggle('hidden', !visible);
        empty.classList.toggle('hidden', !!visible);
        empty_label.textContent = total ? '没有匹配的队伍' : '这个分级没有预置队伍';
      }

      // only the tags that a preset of the tier has are offered; a filter that no longer can
      // match anything is dropped
      function update_tag_chips() {
        var present = {};
        model().forEach(function (one) { one.tags.forEach(function (name) { present[name] = true; }); });
        allTags.forEach(function (name) { chips[name].classList.toggle('hidden', !present[name]); });
        if (tag !== null && !present[tag]) set_tag_filter(null);
      }

      // List the presets of the chosen tier (fill_presets).  The current one is `keep` when it
      // is one of them, else the one used lately among them, else the first.
      function fill_presets(keep) {
        preset_ids = tier_of(tier_select.value).presets.slice();
        var target = preset_ids.indexOf(keep) >= 0 ? keep : null;
        if (target === null) {
          for (var i = 0; i < recent.length; i++) {
            if (preset_ids.indexOf(recent[i]) >= 0) { target = recent[i]; break; }
          }
        }
        if (target === null) target = preset_ids.length ? preset_ids[0] : null;
        apply_filter(target);
        update_tag_chips();
        update_count();
      }

      function set_tag_filter(name) {
        tag = name;
        Object.keys(chips).forEach(function (key) {
          var on = (key === '' ? null : key) === name;
          chips[key].classList.toggle('on', on);
          chips[key].setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        apply_filter();
      }
      function clear_filter() {
        set_tag_filter(null);
        search.value = '';
        sync_search();
        apply_filter();
      }
      function sync_search() {
        search_clear.classList.toggle('hidden', !search.value);
      }

      function toggle_favourite(tid) {
        if (tid === undefined || tid === null) tid = shown_preset();
        if (tid === null) return;
        var at = favourites.indexOf(tid);
        if (at >= 0) favourites.splice(at, 1);
        else favourites.push(tid);
        remember('browser/favourites', favourites.slice().sort(function (a, b) { return a - b; }));
        synced = settings_signature();
        if (sort === 'favourites') apply_filter();       // the order follows the stars
        else render_rows();
        update_actions();
        notify();
      }

      // ---- the tier and the opponent ---------------------------------------------------------

      function match_tier_shown() {
        return online && !opponent_shown;
      }
      function match_tier() {
        return match_tier_shown() ? match_tier_select.value : null;
      }
      function update_match_warn() {
        var text = match_tier_shown()
          ? S.tierMismatchNotice(tier_select.value, match_tier_select.value, config)
          : '';
        match_warn.textContent = text;
        match_warn.classList.toggle('hidden', !text);
      }
      function sync_match_tiers() {
        var shown = match_tier_shown();
        match_label.classList.toggle('hidden', !shown);
        match_tier_select.parentNode.classList.toggle('hidden', !shown);
        var team_tier = tier_select.value;
        var wanted = (current_match_tier && S.canPlayInTier(team_tier, current_match_tier, config))
          ? current_match_tier : team_tier;
        while (match_tier_select.firstChild) match_tier_select.removeChild(match_tier_select.firstChild);
        S.matchTierOptions(team_tier, config).forEach(function (item) {
          var one = option(match_tier_select, item.name, item.text);
          one.disabled = !item.allowed;
        });
        match_tier_select.value = wanted;
        current_match_tier = wanted;
        update_match_warn();
        if (locked_tier === null) {
          tier_note.textContent = shown
            ? '联机按匹配分级配对：低分级队伍可越级挑战高分级，高分级不可降级。'
            : '预置队伍、随机队伍和电脑对手的队伍都来自这个分级。';
        }
      }
      function on_match_tier_change() {
        var team_tier = tier_select.value;
        var chosen = match_tier_select.value;
        current_match_tier = (chosen && chosen !== team_tier && S.canPlayInTier(team_tier, chosen, config))
          ? chosen : null;
        update_match_warn();
        update_summary();
        notify();
      }

      function on_tier_change() {
        var before = selected;
        current_match_tier = null;
        fill_presets(before);
        sync_match_tiers();
        update_summary();
        refresh();
        if (before !== null && preset_ids.indexOf(before) < 0) {
          var now = selected;
          say('分级改成了 ' + tier_of(tier_select.value).label + '：原先选的 #' + pad3(before) + ' 不在其中' +
              (now !== null ? '，已换选 #' + pad3(now) : '') + '。', 'warn');
        }
        notify();
      }
      function update_summary() {
        var info = tier_of(tier_select.value);
        var match_name = match_tier();
        rule_tier.textContent = (match_name && match_name !== info.name)
          ? '分级 ' + info.label + ' → 匹配 ' + S.tierLabel(match_name, config)
          : '分级 ' + info.label;
        random_label.textContent = preset_ids.length
          ? '从 ' + info.label + ' 的 ' + preset_ids.length + ' 套预置队伍里随机抽一套'
          : '这个分级没有预置队伍，抽不出随机队伍';
        if (rule_ai) rule_ai.textContent = '对手 ' + ((config.ai_names || {})[opponent.value] || opponent.value);
      }
      function update_ai_note() {
        if (ai_note) ai_note.textContent = (config.ai_notes || {})[opponent.value] || '';
      }
      function ai_level() {
        // ai_level(): what was chosen; null when no opponent is on offer
        return opponent && opponent_shown ? opponent.value : null;
      }
      // show_opponent: whether the 'AI 对手' part is on offer.  Against the computer it is;
      // online (the server pairs the players and the opponent's team is not seen) it is not.
      // A dialog in a window was built for one or the other; in a page the lobby's mode decides.
      function show_opponent(flag) {
        flag = !!flag;
        if (!opponent || flag === opponent_shown) return;
        opponent_shown = flag;
        [ai_title, opponent.parentNode, ai_note, rule_ai].forEach(function (one) {
          one.classList.toggle('hidden', !flag);
        });
        sync_match_tiers();
        update_summary();
        paste_note.textContent = S.pastedHint(flag);
        random_hint.textContent = S.randomNote(flag);
        start.textContent = S.startText(flag, !!options.choose_opponent, embedded);
        notify();
      }

      // ---- the source that is shown ----------------------------------------------------------

      function choose(name) {
        if (S.MODES.indexOf(name) < 0) throw new Error('no such source: ' + name);
        current_mode = name;
        S.SOURCE_ORDER.forEach(function (one) {
          var on = one === name;
          source_buttons[one].classList.toggle('on', on);
          source_buttons[one].setAttribute('aria-pressed', on ? 'true' : 'false');
          page[one].classList.toggle('on', on);
        });
        hide_detail();
        refresh();
        update_actions();
      }
      function shown_preset() {
        // the id of the preset the team shown is, when it is one (the browser's row, or the random draw)
        if (mode() === 'preset') return selected;
        if (mode() === 'random') return random_preset();
        return null;
      }
      function random_preset() {
        // the id of the random team: drawn once for the tier the dialog is on, again by
        // redraw_random and when the tier changes
        if (random_tier !== tier_select.value) { random_tier = tier_select.value; random_id = null; }
        if (random_id === null) {
          var ids = tier_of(tier_select.value).presets;
          random_id = ids.length ? ids[Math.floor(Math.random() * ids.length)] : null;
        }
        return random_id;
      }
      function redraw_random() {
        random_id = null;
        refresh(true);
      }
      function load_file(name, text) {
        file_name = name;
        file_text = text;
        file_label.textContent = name;
        refresh(true);
      }
      // ---- the team and its check -----------------------------------------------------------

      var team_title = '', checked_text = null;        // the team shown: its title and the text checked

      // TeamSelectionDialog._team_text: what the source points at.  A preset is read on the
      // server, so the source says which: the page asks for it.
      function source() {
        if (mode() === 'preset') return selected === null ? {kind: 'none'} : {kind: 'preset', id: selected};
        if (mode() === 'random') {
          var drawn = random_preset();
          return drawn === null ? {kind: 'none'} : {kind: 'preset', id: drawn};
        }
        if (mode() === 'file') return file_name ? {kind: 'text', text: file_text, title: file_name} : {kind: 'none'};
        return {kind: 'text', text: paste.value, title: '粘贴的队伍'};
      }

      function can_start() {
        // whether a battle may start from the team shown: it was checked and nothing is wrong with it
        return check.status === 'valid';
      }
      function can_submit() {
        // can_submit(): can_start(), and this dialog's one set-up was not handed out yet
        return setup === null && can_start();
      }

      // _refresh: check the team the source points at and show it: the one place the dialog
      // does.  The same team is not checked twice unless `force`.  Each check is numbered
      // (revision), so one that was made for another team is never taken for this one.
      function refresh(force) {
        var src = source();
        var key = JSON.stringify([mode(), src.kind, src.id !== undefined ? src.id : src.text]);
        if (!force && key === check_key) return;
        check_key = key;
        hide_detail();
        revision += 1;
        team_title = src.kind === 'none' ? '' : (src.title || preset_title(src.id));
        checked_text = null;
        if (src.kind === 'none') {
          apply_check({status: 'empty', sets: [], issues: []}, null, '');
        } else if (src.kind === 'text') {
          if (!src.text.trim()) apply_check({status: 'empty', sets: [], issues: []}, src.text, '');   // no text is no team
          else ask({mode: 'text', text: src.text});
        } else if (!force && checked[src.id]) {
          apply_check(checked[src.id].check, checked[src.id].text, checked[src.id].text_view);
        } else {
          ask({mode: 'preset', preset: src.id});
        }
      }

      // check_team, on the server.  Until it answers, what was shown stays on the cards (dimmed)
      // and nothing can be started: the team the source points at is not the one on screen.
      function ask(request) {
        var ticket = revision;
        checking();
        PBE.api.team_preview(request).then(function (result) {
          if (ticket !== revision) return;              // a newer team was asked for meanwhile
          if (!result.ok) {
            apply_check({status: 'unchecked', sets: [], issues: [], reason: '服务器没有回答: ' + result.error}, null, '');
            return;
          }
          var body = result.body;
          if (body.error) {                             // unreadable_check: a file that is gone or closed
            apply_check({status: 'invalid', built: 0, sets: [],
                         issues: [{code: 'read', slot: null, message: body.error, where: '整支队伍 · 读取'}]}, null, '');
            return;
          }
          if (request.mode === 'preset') checked[request.preset] = body;
          apply_check(body.check, body.text, body.text_view);
        });
      }

      function apply_check(data, text, view) {
        check = data;
        checked_text = text;
        preview.classList.remove('checking');
        show_check(view);
        show_status();
        fit_issues();                       // the status said since the chips were fitted: their room may have changed
        update_actions();
        say('');
        notify();
      }

      // TeamPreview.show_check: the six places (what was built, or where it stops) and the issues
      function show_check(view) {
        team_name.textContent = team_title;
        U.setTip(team_name, team_title);
        team_text.textContent = view;
        for (var slot = 0; slot < 6; slot++) {
          var place = slot < check.sets.length ? check.sets[slot] : null;
          if (place && place.pokemon) show_pokemon(slot, place.pokemon);
          else show_empty(slot, place && place.problem ? [place.problem] : []);
        }
        set_issues(check.issues);
      }

      function set_state(place, state) {
        place.card.setAttribute('data-state', state);   // empty, ok, error or active
      }
      function show_empty(slot, problems) {
        // the place is empty; `problems` says why, when a set was there and could not be read
        var place = cards[slot];
        place.problems = problems;
        place.empty = true;
        place.body.classList.add('hidden');
        place.vacant.classList.remove('hidden');
        place.vacant.textContent = '第 ' + (slot + 1) + ' 只' + (problems.length ? ' · 无法解析' : '');
        U.setTip(place.card, problems.join('\n'));
        set_state(place, problems.length ? 'error' : 'empty');
      }
      function show_pokemon(slot, pkm) {
        // `pkm` as the engine loads it (what the server read off the set)
        var place = cards[slot];
        place.problems = pkm.problems || [];
        place.empty = false;
        place.vacant.classList.add('hidden');
        place.body.classList.remove('hidden');
        draw_sprite(place.canvas, pkm.sprite);
        place.name.textContent = pkm.name;
        place.gender.textContent = pkm.gender;
        place.item.textContent = pkm.item || '无道具';
        replace_tags(place.type_tags, pkm.types);
        place.alert.classList.toggle('hidden', !place.problems.length);
        U.setTip(place.alert, place.problems.join('\n'));
        var tip = [pkm.name];
        if (pkm.written && pkm.written !== pkm.name) tip.push('文本中写作 ' + pkm.written + '，引擎按 ' + pkm.name + ' 载入');
        tip.push('道具: ' + (pkm.item || '无'));
        tip.push('属性: ' + pkm.types.join(' / '));
        tip.push('特性: ' + (pkm.ability || '未指定'));
        tip.push('性格: ' + (pkm.nature || '未指定'));
        tip.push('招式: ' + pkm.moves.map(function (one) { return one.name; }).join(' / '));
        U.setTip(place.card, tip.join('\n'));
        set_state(place, place.problems.length ? 'error' : 'ok');
      }
      // the sprite on a card: the first frame of the animated one, as the client's cards show it
      function draw_sprite(canvas, url) {
        canvas._art = url;
        canvas.parentNode.classList.remove('missing');
        U.drawFitted(canvas, null);
        U.firstFrame(url).then(function (frame) {
          if (canvas._art !== url) return;              // another Pokémon was shown meanwhile
          if (frame) U.drawFitted(canvas, frame);
          else canvas.parentNode.classList.add('missing');
        });
      }

      // TeamPreview.set_issues: one chip per issue in the status row, where the note is while
      // all is well; each says where the issue is, and shows the Pokémon it is about when clicked
      function set_issues(issues) {
        var kept = issues.slice();
        while (issue_chips.firstChild) issue_chips.removeChild(issue_chips.firstChild);
        var made = issues.map(function (issue) {
          var chip = line('button', 'issue-chip', issue.where, issue_chips);
          chip.type = 'button';
          U.setTip(chip, issue.message);
          chip.onclick = function () { locate(issue); };
          return chip;
        });
        var more = line('button', 'issue-chip hidden', '', issue_chips);   // +n for those that do not fit
        more.type = 'button';
        more.onclick = function () { if (kept.length) locate(kept[kept.length - 1]); };
        status_note.classList.toggle('hidden', !!issues.length);    // the note makes way for them
        last_chips = {made: made, more: more, issues: kept};
        fit_issues();
      }
      // _fit_issues: as many issue chips as the row has room for, then +n for the rest (their
      // messages are in its tool tip).  Done again when the row is not as wide as it was.
      function fit_issues() {
        if (!last_chips) return;
        var made = last_chips.made, more = last_chips.more, issues = last_chips.issues;
        if (!more.parentNode) return;
        var room = issue_chips.clientWidth, used = 0, visible = 0, i;
        if (!room) return;                     // not laid out (a page that is hidden now): as it was, and again when it is shown
        for (i = 0; i < made.length; i++) {
          made[i].classList.remove('hidden');
          more.classList.remove('hidden');
          more.textContent = '+' + (issues.length - i - 1);
          if (used + made[i].offsetWidth + more.offsetWidth + 12 > room) break;
          used += made[i].offsetWidth + 6;
          visible = i + 1;
        }
        for (i = visible; i < made.length; i++) made[i].classList.add('hidden');
        var rest = issues.slice(visible);
        more.textContent = '+' + rest.length;
        more.classList.toggle('hidden', !rest.length);
        U.setTip(more, rest.map(function (issue) { return issue.message; }).join('\n'));
      }

      function set_status(state, text, note, count) {
        // TeamPreview.set_status: how the check went, in a word, with what was checked and how
        // many Pokémon were built
        status_text.setAttribute('data-state', state);
        status_text.textContent = text;
        var look = {valid: ['check', T('success')], invalid: ['cross', '#F0A3AA'], unchecked: ['warning', T('warning')],
                    empty: ['info', rgba(T('muted'), 0.8)]}[state] || ['info', rgba(T('muted'), 0.8)];
        status_icon.innerHTML = icon(look[0], look[1], 14);
        status_note.textContent = note;
        U.setTip(status_note, note);
        status_count.textContent = count;
        foot_status.textContent = text;              // on a phone it may be cut short: the whole of it in its tool tip
        foot_status.setAttribute('data-state', state);
        U.setTip(foot_status, text);
      }
      function show_status() {
        if (check.status === 'loading') {               // the page's own: the check is the server's to make
          set_status('empty', '校验中…', '', '');
          return;
        }
        var hint = S.EMPTY_HINTS[mode()];
        if (mode() === 'preset' && !shown.length) hint = empty_label.textContent;   // a tier without presets, a filter that matches none
        var info = tier_of(tier_select.value);
        var said = S.statusOf(check, mode(), hint, info.label, preset_ids.length);
        set_status(said.state, said.text, said.note, said.count);
      }
      function say(text, kind) {
        // a line about the last action on the team (copied, exported, failed), in the action bar
        message.textContent = text;
        message.setAttribute('data-kind', kind || 'info');
      }

      function update_actions() {
        start.disabled = !can_submit();
        var has_team = check.status !== 'empty' && check.status !== 'loading';
        btn_copy.disabled = !has_team;
        btn_export.disabled = !has_team;
        var tid = shown_preset(), favourite = tid !== null && favourites.indexOf(tid) >= 0;
        btn_favourite.disabled = tid === null;
        btn_favourite.lastChild.nodeValue = favourite ? ' 已收藏' : ' 收藏';
        btn_favourite.firstChild.innerHTML = icon(favourite ? 'star' : 'star_outline',
                                                  favourite ? T('warning') : T('muted'), 14);
      }

      // ---- the actions on the team -----------------------------------------------------------

      function copy_text() {
        // the Showdown text of the team shown, on the clipboard
        if (checked_text === null) return;
        var board = root.navigator.clipboard;
        if (!board || !board.writeText) {
          say('这个浏览器不开放剪贴板写入：请切到“文本”视图，全选后复制。', 'warn');
          return;
        }
        board.writeText(checked_text).then(function () { say('已复制队伍的 Showdown 文本'); },
          function () { say('复制失败：请切到“文本”视图，全选后复制。', 'danger'); });
      }
      function export_name() {
        var name = mode();
        if ((name === 'preset' || name === 'random') && shown_preset() !== null) return preset_of(shown_preset()).file || 'team.txt';
        if (name === 'file' && file_name) return file_name;
        return 'team.txt';
      }
      function export_text() {
        // the browser saves it among its downloads: there is no save-as box to ask for a place
        if (checked_text === null) return;
        var name = export_name(), link;
        try {
          var url = root.URL.createObjectURL(new root.Blob([checked_text], {type: 'text/plain;charset=utf-8'}));
          link = el('a', 'hidden', root_box);
          link.href = url;
          link.download = name;
          link.click();
          root.setTimeout(function () { root.URL.revokeObjectURL(url); }, 1000);
          say('已导出 ' + name);
        } catch (e) {
          say('导出失败: ' + e, 'danger');
          return;
        }
        root_box.removeChild(link);
      }
      function browse_file() {
        file_input.click();
      }
      function read_file(file) {
        // the file's text is what the page keeps: a browser lets it read a file, not remember its path
        if (!file) return;
        var reader = new root.FileReader();
        reader.onload = function () { load_file(file.name, String(reader.result)); };
        reader.onerror = function () { say('读取失败: ' + file.name, 'danger'); };
        reader.readAsText(file);
      }
      function paste_clipboard() {
        var board = root.navigator.clipboard;
        if (!board || !board.readText) {
          paste_note.textContent = '这个浏览器不开放剪贴板读取：请直接 Ctrl+V 粘贴。';
          return;
        }
        board.readText().then(function (text) {
          if (text.trim()) paste.value = text;
        }, function () {
          paste_note.textContent = '这个浏览器不开放剪贴板读取：请直接 Ctrl+V 粘贴。';
        });
      }

      // ---- accepting -------------------------------------------------------------------------

      function on_ok() {
        // accept with the team checked last (nothing is read again), when a battle may start
        // from it.  Pressed again it does nothing: one dialog, one setup.  Whether a set-up
        // was handed out.
        if (setup !== null || !can_start()) return false;
        var name = mode(), game_tier = tier_of(tier_select.value).name, tid = shown_preset(), team;
        if (name === 'preset') team = new PBE.TeamChoice({mode: 'preset', preset_id: tid, tier: game_tier});
        else if (name === 'random') team = new PBE.TeamChoice({mode: 'random', preset_id: tid, tier: game_tier});   // drawn, and shown
        else team = new PBE.TeamChoice({mode: 'text', showdown_text: checked_text, tier: game_tier});
        var chosen_match = match_tier();
        if (chosen_match && chosen_match !== team.effective_team_tier()) {
          team = team.with_match_tier(chosen_match);
        }
        var level = ai_level();
        setup = {team: team, ai_level: level};
        remember_choice(name, team, level);
        update_actions();
        if (!embedded) {
          dialog.finish(setup);
          return true;
        }
        notify();                                     // the set-up is taken: Start is off until the lobby is back
        if (options.on_start) options.on_start(setup); // the page stays: the lobby starts the battle
        return true;
      }
      function rearm() {
        // rearm(): let the dialog hand out a set-up again (the battle is over and the lobby is back)
        setup = null;
        update_actions();
        notify();
      }
      // _remember: where the team came from (`name` is the dialog's: a file and pasted text are
      // both a 'text' team to the engine, but come back as what was used)
      function remember_choice(name, team, level) {
        remember('team/mode', name);
        remember('team/tier', team.tier || '');
        remember('team/preset', selected !== null ? selected : '');   // the browser's current row, kept for the next time
        remember('team/file', file_name ? {name: file_name, text: file_text} : '');
        remember('team/pasted', paste.value);
        if (level !== null) remember('opponent/level', level);
        if (name === 'preset' && team.preset_id !== null) {
          recent = [team.preset_id].concat(recent.filter(function (tid) { return tid !== team.preset_id; }));
          recent.length = Math.min(recent.length, RECENT_KEPT);
          remember('browser/recent', recent);
        }
        synced = settings_signature();
      }

      // ---- the last choice, read again (reload_settings) --------------------------------------

      // what the last choice is kept under: read again when any of it changed since this
      // dialog last read or wrote it (the dialog the battle window opens for a rematch keeps
      // its choice in the same place)
      var REMEMBERED = ['team/mode', 'team/tier', 'team/preset', 'team/file', 'team/pasted', 'opponent/level',
                        'browser/favourites', 'browser/recent', 'browser/sort'];
      var synced = null;                              // the settings as this dialog last read or wrote them
      function settings_signature() {
        return root.JSON.stringify(REMEMBERED.map(setting));
      }
      function reload_settings() {
        // reload_settings(): nothing is done while the settings are as they were; then the
        // choice is restored as when the dialog was built, the search and the tag cleared
        // (they could hide the team that was kept), the team drawn at random kept.  Whether
        // the dialog was made over.
        var signature = settings_signature();
        if (signature === synced) return false;
        synced = signature;
        hide_detail();
        clear_filter();
        current_match_tier = null;
        restore();
        refresh(true);
        update_actions();
        notify();
        return true;
      }

      // ---- the detail of one Pokémon ---------------------------------------------------------

      function fill_detail(slot, pkm) {
        detail.slot = slot;
        detail_img.parentNode.classList.remove('missing');
        S.setImage(detail_img, pkm.sprite, function () {
          detail_img.parentNode.classList.add('missing');
        });
        detail_name.textContent = pkm.name;
        detail_gender.textContent = pkm.gender + '  Lv.' + pkm.lv;
        replace_tags(detail_types, pkm.types);
        field_item.textContent = pkm.item || '无道具';
        field_ability.textContent = pkm.ability || '未指定';
        field_nature.textContent = pkm.nature_text;
        var form = pkm.written && pkm.written !== pkm.name;
        detail_form.textContent = form ? '文本中写作 ' + pkm.written + '，引擎按 ' + pkm.name + ' 载入' : '';
        detail_form.classList.toggle('hidden', !form);
        if (pkm.mega) {                                 // what it mega-evolves into from the stone it holds
          mega.classList.remove('hidden');
          mega_img.parentNode.classList.remove('missing');
          S.setImage(mega_img, pkm.mega.sprite, function () { mega_img.parentNode.classList.add('missing'); });
          mega_label.textContent = '带 ' + pkm.mega.item + ' 可 Mega 进化为 ' + pkm.mega.form + '（' + pkm.mega.stats + '）';
        } else {
          mega.classList.add('hidden');
        }
        var total = 0;
        S.STATS.forEach(function (stat) {               // EvBars: as long as the value's share of 252
          var value = pkm.evs[stat[0]] || 0, row = ev_rows[stat[0]];
          total += value;
          row.fill.style.width = value ? (Math.min(value, 252) / 252 * 100) + '%' : '';
          row.fill.classList.toggle('over', value > 252);
          row.value.textContent = value;
        });
        ev_total.textContent = '合计 ' + total + ' / 510' + (total > 510 ? '，超出上限' : '');
        S.STATS.forEach(function (stat) { stat_values[stat[0]].textContent = pkm.stats[stat[0]]; });
        var ivs = pkm.ivs || {}, written = false, parts = [];
        S.STATS.forEach(function (stat) {
          var value = ivs[stat[0]] || 31;               // what the set leaves out is 31
          if (value !== 31) written = true;
          parts.push(stat[1] + ' ' + value);
        });
        ivs_label.textContent = written ? parts.join(' / ') + '（未填写的按 31）' : '未填写：各项按 31';
        move_rows.forEach(function (row, at) {
          var info = pkm.moves[at];
          replace_tags(row.tags, info ? [info.type] : []);
          row.name.textContent = info ? info.name : '—';
          row.meta.textContent = info ? info.meta : '';
        });
        detail_issues.textContent = (pkm.problems || []).join('\n');
        detail_issues.classList.toggle('hidden', !(pkm.problems || []).length);
      }

      function detail_is_shown() {
        return !detail.classList.contains('hidden');
      }
      // PokemonDetail.present: show the set beside its card, to the right of it, else to its
      // left, else over what is above it; moved so that all of it stays between the header and
      // the footer.  One shown by a hover covers no card at all: over the row of them it goes
      // below the row and scrolls within what is left (pending issue 97).  Where the dialog is
      // too narrow for that (a phone), it lies over the cards as a sheet: then it is shown only
      // when asked for by a tap (`may_cover`).  Returns whether it was shown.
      function present_detail(card, may_cover) {
        var box = root_box.getBoundingClientRect();      // the set lies in the dialog's root: its coordinates
        var area = card.getBoundingClientRect();
        var narrow = dialog.box.clientWidth < 720;
        detail.classList.toggle('sheet', narrow);
        if (narrow) {
          detail.style.cssText = '';
          if (!may_cover) return false;
          detail.classList.remove('hidden');
          return true;
        }
        // laid out off the screen, where it is measured but not seen (sizeHint: every line as
        // long as it wants to be)
        detail.style.cssText = 'left:-9999px; top:0; width:auto; max-width:none;';
        detail.classList.add('measure');
        detail.classList.remove('hidden');
        var wanted = detail.offsetWidth;
        detail.classList.remove('measure');
        var right_room = box.right - area.right - 9;     // area.right() + 1 + 8 to the box's edge
        var left_room = area.left - box.left - 16;       // 8 on either side
        var width = Math.min(wanted, Math.max(right_room, left_room));
        if (width < LEAST_WIDTH) width = Math.min(wanted, box.width - 16);   // no room on either side: above the cards
        detail.style.width = width + 'px';
        var top = Math.max(header.getBoundingClientRect().bottom, box.top) + 9 - box.top;
        var bottom = footer.getBoundingClientRect().top - 8 - box.top;
        detail.style.maxHeight = Math.max(bottom - top, 60) + 'px';   // between the header and the footer; it scrolls inside
        var size_w = detail.offsetWidth, size_h = detail.offsetHeight;
        var x = area.right + 9 - box.left;
        if (size_w > right_room) x = area.left - 8 - size_w - box.left;
        var y = area.top - box.top;
        if (x < 8) {                                    // over what is above the cards
          x = Math.min(Math.max(area.left - box.left, 8), Math.max(box.width - 8 - size_w, 8));
          y = area.top - box.top - 8 - size_h;
        }
        if (!may_cover) {                               // a hover popover covers no card at all
          var grid = cards_grid.getBoundingClientRect();
          if (x + size_w > grid.left - box.left && x < grid.right - box.left &&
              y + size_h > grid.top - box.top && y < grid.bottom - box.top) {
            // it would lie over the row of cards: it goes below the row instead, and scrolls
            // within what is left (pending issue 97: covered cards were not to be clicked)
            var under = grid.bottom - box.top + 8;
            if (bottom - under >= 60) {
              detail.style.maxHeight = (bottom - under) + 'px';
              size_h = detail.offsetHeight;
              x = Math.min(Math.max(area.left - box.left, 8), Math.max(box.width - 8 - size_w, 8));
              y = under;
            }
          }
        }
        y = Math.min(Math.max(y, top), Math.max(bottom - size_h, top));
        detail.style.left = Math.round(x) + 'px';
        detail.style.top = Math.round(y) + 'px';
        if (!may_cover) {                               // shown while hovering: it must not hide the card
          var over = !(x + size_w <= area.left - box.left || x >= area.right - box.left ||
                       y + size_h <= area.top - box.top || y >= area.bottom - box.top);
          if (over) {
            detail.classList.add('hidden');
            return false;
          }
        }
        return true;
      }

      function show_detail(slot, pinned) {
        // the set of the Pokémon in `slot`: kept there by a click (`pinned`), or while the pointer
        // is on its card
        if (slot >= 6 || !check.sets[slot] || !check.sets[slot].pokemon) return false;
        detail.pinned = pinned;
        fill_detail(slot, check.sets[slot].pokemon);
        if (!present_detail(cards[slot].card, pinned)) {
          detail.pinned = false;
          return false;
        }
        cards.forEach(function (place, at) { set_state(place, at === slot ? 'active' : resting_state(place)); });
        if (pinned) {
          // a press anywhere else lets the set go (eventFilter)
          root.document.addEventListener('pointerdown', on_press_elsewhere, true);
        }
        return true;
      }
      function hide_detail() {
        root.document.removeEventListener('pointerdown', on_press_elsewhere, true);
        detail.pinned = false;
        detail.classList.add('hidden');
        cards.forEach(function (place) {
          if (place.problems) set_state(place, resting_state(place));
        });
      }
      // how a card looks while its set is not shown
      function resting_state(place) {
        if (place.problems.length) return 'error';
        return place.empty ? 'empty' : 'ok';
      }
      function on_press_elsewhere(event) {
        if (!detail.pinned) return;
        // the sheet of a phone is the element itself around its content: a press on its rim (the
        // shade under it) is a press anywhere else
        var rect = detail.getBoundingClientRect();
        var on_sheet = event.target === detail && event.clientX >= rect.left && event.clientX <= rect.right &&
          event.clientY >= rect.top && event.clientY <= rect.bottom;
        if (on_sheet || detail.contains(event.target)) return;
        // on its own card, that is the press of a click that means "close", not one that asks
        // for the set again (on_card_clicked)
        closed_slot = detail.slot !== null && cards[detail.slot].card.contains(event.target) ? detail.slot : null;
        hide_detail();
      }
      function on_hover_timeout() {
        if (hover_slot !== null && !detail.pinned) show_detail(hover_slot, false);
      }
      function hide_hovered_detail() {
        // the pointer left the card whose set is shown: the set goes, unless the pointer has
        // moved on to it
        if (detail_is_shown() && !detail.pinned && !detail.matches(':hover')) hide_detail();
      }
      function on_card_hovered(slot, entered) {
        if (entered) {
          root.clearTimeout(leave_timer);
          var was_other = detail_is_shown() && detail.slot !== slot;
          hover_slot = slot;
          if (detail.pinned) return;
          if (was_other) show_detail(slot, false);      // from one card to the next: that set at once
          else {
            root.clearTimeout(hover_timer);
            hover_timer = root.setTimeout(on_hover_timeout, HOVER_DELAY);
          }
        } else {
          if (hover_slot === slot) {
            hover_slot = null;
            root.clearTimeout(hover_timer);
          }
          if (detail.slot === slot && detail_is_shown() && !detail.pinned) {
            root.clearTimeout(leave_timer);
            leave_timer = root.setTimeout(hide_hovered_detail, LEAVE_DELAY);
          }
        }
      }
      function on_card_clicked(slot) {
        root.clearTimeout(hover_timer);
        root.clearTimeout(leave_timer);
        if (closed_slot === slot) {                     // the press of this click closed it
          closed_slot = null;
          return;
        }
        if (detail.pinned && detail.slot === slot && detail_is_shown()) {
          hide_detail();
          return;
        }
        show_detail(slot, true);
      }
      function locate(issue) {
        // an issue was clicked: show the Pokémon it is about, with what is wrong beside it
        if (issue.slot === null || issue.slot === undefined || issue.slot >= 6) return;
        var place = check.sets[issue.slot];
        if (!place || !place.pokemon) {                 // there is no set to show: the place itself, saying what is wrong
          cards[issue.slot].card.focus();
          U.showTipFor(cards[issue.slot].card);
          return;
        }
        show_detail(issue.slot, true);
      }
      // ---- what is wired to what (_connect) --------------------------------------------------

      var last_chips = null;                            // the issue chips as last laid out (fit again on resize)
      var paste_timer = null;

      // the team the source points at is being checked: until it comes back nothing starts
      function checking() {
        check = {status: 'loading', sets: check.sets, issues: []};
        preview.classList.add('checking');
        show_status();
        update_actions();
        notify();
      }

      function set_view(with_cards) {
        stack.classList.toggle('text', !with_cards);
        view_cards.classList.toggle('on', with_cards);
        view_text.classList.toggle('on', !with_cards);
      }
      function focus_list() {
        // Return in the search field: on to what was found
        if (!shown.length) return;
        if (selected === null) select_row(shown[0]);
        browser.focus();
      }

      tier_select.onchange = on_tier_change;
      match_tier_select.onchange = on_match_tier_change;
      if (opponent) opponent.onchange = function () { update_ai_note(); update_summary(); notify(); };
      search.oninput = function () {
        sync_search();
        apply_filter();
      };
      search.onkeydown = function (event) {
        if (event.key === 'Enter') {                    // Return goes on to what was found, not to Start
          event.preventDefault();
          focus_list();
        }
      };
      search_clear.onclick = function () {
        search.value = '';
        sync_search();
        apply_filter();
        search.focus();
      };
      sort_select.onchange = function () {
        sort = sort_select.value;
        apply_filter();
      };
      clear_button.onclick = clear_filter;
      browser.tabIndex = 0;
      browser.onkeydown = function (event) {            // the list: up and down move the current row
        var at = shown.indexOf(selected), to = at;
        if (event.key === 'ArrowDown') to = Math.min(at + 1, shown.length - 1);
        else if (event.key === 'ArrowUp') to = Math.max(at - 1, 0);
        else if (event.key === 'Home') to = 0;
        else if (event.key === 'End') to = shown.length - 1;
        else return;
        event.preventDefault();
        if (to < 0 || to === at) return;
        select_row(shown[to]);
        row_elements[to].scrollIntoView({block: 'nearest'});
      };

      browse.onclick = function (event) {
        event.stopPropagation();                        // the zone around the button asks for a file too
        browse_file();
      };
      drop_zone.onclick = function (event) {
        if (browse.contains(event.target)) return;
        browse_file();
      };
      drop_zone.onkeydown = function (event) {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          browse_file();
        }
      };
      function dropped_file(event) {
        var files = event.dataTransfer && event.dataTransfer.files;
        return files && files.length ? files[0] : null;  // the first file among those dragged
      }
      drop_zone.ondragenter = function (event) {
        if (!dropped_file(event)) return;
        event.preventDefault();
        drop_zone.classList.add('over');
      };
      drop_zone.ondragover = function (event) {
        if (dropped_file(event)) event.preventDefault();
      };
      drop_zone.ondragleave = function () { drop_zone.classList.remove('over'); };
      drop_zone.ondrop = function (event) {
        var file = dropped_file(event);
        drop_zone.classList.remove('over');
        if (!file) return;
        event.preventDefault();
        read_file(file);
      };
      file_input.onchange = function () {
        var file = file_input.files[0];
        file_input.value = '';                          // the same file can be chosen again
        read_file(file);
      };

      paste_button.onclick = paste_clipboard;
      clear_paste.onclick = function () {
        paste.value = '';
        refresh();
      };
      paste.oninput = function () {
        // the client checks the text as it changes; here every check asks the server, so a
        // pause in the typing is waited for.  What is on screen is another team from now on.
        if (mode() === 'paste' && paste.value !== checked_text) checking();
        root.clearTimeout(paste_timer);
        paste_timer = root.setTimeout(function () { paste_timer = null; refresh(); }, 250);
      };

      reroll.onclick = redraw_random;
      view_cards.onclick = function () { set_view(true); };
      view_text.onclick = function () { set_view(false); };
      btn_copy.onclick = copy_text;
      btn_export.onclick = export_text;
      btn_favourite.onclick = function () { toggle_favourite(); };
      btn_recheck.onclick = function () { refresh(true); };
      start.onclick = on_ok;
      cancel.onclick = function () { dialog.finish(null); };
      dialog.on_enter = null;                           // Return in the search goes to the list, not to Start
      dialog.on_escape = on_escape;
      if (embedded) {
        // A page has no dialog around it whose key handler Escape would reach: the page itself
        // takes it (the search clears before it closes anything, the set shown goes); it never
        // leaves the page.  Return is left alone: on a button it presses it, as Start's own.
        lobby_page.addEventListener('keydown', function (event) {
          if (event.key !== 'Escape' || event.ctrlKey || event.altKey || event.metaKey) return;
          event.preventDefault();
          event.stopPropagation();
          on_escape();
        }, true);
      }

      function on_escape() {
        if (root.document.activeElement === search && search.value) {   // the search clears before it closes anything
          search.value = '';
          sync_search();
          apply_filter();
          return;
        }
        if (detail_is_shown()) {
          hide_detail();
          return;
        }
        if (!embedded) dialog.finish(null);
      }

      function on_resize() {
        fit_issues();
        if (!detail_is_shown()) return;
        if (detail.pinned) show_detail(detail.slot, true);   // shown again where the dialog is now
        else hide_detail();
      }
      root.addEventListener('resize', on_resize);
      if (embedded && root.ResizeObserver) {
        // A page is made while it is hidden (the lobby opens on its other page), and has no
        // width then: what is fitted to the room it has (the issue chips) is fitted again
        // when it has some
        new root.ResizeObserver(on_resize).observe(root_box);
      }
      var finish = dialog.finish;                       // done(): stop the timers, let the set go
      dialog.finish = function (result) {
        root.clearTimeout(hover_timer);
        root.clearTimeout(leave_timer);
        root.clearTimeout(paste_timer);
        root.removeEventListener('resize', on_resize);
        hide_detail();
        finish(result);
      };

      // ---- the last choice (_restore) --------------------------------------------------------

      function tier_of_preset(tid) {
        for (var i = 0; i < tiers.length; i++) if (tiers[i].presets.indexOf(tid) >= 0) return tiers[i].name;
        return '';
      }
      restore();
      initial_focus();
      synced = settings_signature();

      // ---- what the lobby reads and drives (the page: TeamSelectionDialog embedded) -----------

      // state(): the set-up as the lobby's quick area shows it (plain data, as a test can
      // write it down): ui/lobby.py reads the same off the dialog there
      function state() {
        var names = {}, tiers_of = {};
        favourites.concat(recent, shown_preset() === null ? [] : [shown_preset()]).forEach(function (tid) {
          names[tid] = S.presetLabel(preset_of(tid));
          tiers_of[tid] = tier_of_preset(tid);
        });
        return {tier: tier_select.value, matchTier: match_tier(), source: mode(), shown: shown_preset(),
                favourites: favourites.slice(), recent: recent.slice(), pasted: paste.value, file: file_name,
                check: check.status, aiLevel: ai_level(), opponentShown: opponent_shown, canSubmit: can_submit(),
                labels: names, tiers: tiers_of};
      }
      function select_preset_from_lobby(tid) {
        // the lobby's menu of teams: the preset is the team shown (hidden by the search or by
        // a tag: shown again), as select_preset does when the filter shows it
        if (shown.indexOf(tid) < 0) clear_filter();
        choose('preset');
        select_preset(tid);
      }
      handle = {
        root: lobby_page,
        state: state,
        setTier: function (name) {                // the dialog's own choice: everything it does then is done
          if (tier_of(name).name !== tier_select.value) { tier_select.value = tier_of(name).name; on_tier_change(); }
        },
        setMatchTier: function (name) {
          var team_tier = tier_select.value;
          var target = S.canPlayInTier(team_tier, name, config) ? name : team_tier;
          if (match_tier_select.value !== target) {
            match_tier_select.value = target;
            on_match_tier_change();
          }
        },
        show_opponent: show_opponent,
        canSubmit: can_submit,
        submit: function () { return on_ok(); },  // submit(): false when a battle may not start from the team shown
        rearm: rearm,
        reload_settings: reload_settings,
        presetsShown: function () { return shown.slice(); },
        selectPreset: select_preset_from_lobby,
        clearFilter: clear_filter,
        choose: choose,
      };

      function restore() {
        // the tier comes first: the presets on offer depend on it.  Made to be made again
        // (reload_settings): what is not kept any more is taken off the dialog
        var names = tiers.map(function (one) { return one.name; });
        var wanted = numberOrNone(setting('team/preset'));
        var last_tier = setting('team/tier');
        if (names.indexOf(last_tier) < 0 && wanted !== null) last_tier = tier_of_preset(wanted);   // kept from before there were tiers: the last preset's
        tier_select.value = names.indexOf(last_tier) >= 0 ? last_tier : names[0];
        if (locked_tier !== null) {
          // the tier of this game was decided before the dialog opened: shown, and kept
          if (names.indexOf(locked_tier) >= 0) tier_select.value = locked_tier;
          tier_select.disabled = true;
          tier_select.parentNode.classList.add('locked');
          tier_note.textContent = '这一局的分级已经定下：双方的队伍都从这个分级里出。';
        }
        favourites = idsOf('browser/favourites');
        recent = idsOf('browser/recent');
        sort = setting('browser/sort');
        if (!S.SORT_LABELS.some(function (one) { return one[0] === sort; })) sort = 'default';
        sort_select.value = sort;
        fill_presets(wanted);
        sync_search();                                  // the clear button only while there is something to clear

        var last = setting('team/mode');
        if (S.MODES.indexOf(last) < 0) last = preset_ids.length ? 'preset' : 'random';
        var kept = setting('team/file');
        file_name = file_text = null;                   // the file as it was read last time: a browser keeps no path to read again
        file_label.textContent = '还没有选择文件。';
        if (kept && kept.name) {
          file_name = kept.name;
          file_text = kept.text;
          file_label.textContent = kept.name;
        }
        paste.value = typeof setting('team/pasted') === 'string' ? setting('team/pasted') : '';
        if (opponent) {
          var level = setting('opponent/level');
          opponent.value = levels.indexOf(level) >= 0 ? level : (levels.indexOf('genius') >= 0 ? 'genius' : levels[0]);
        }
        choose(last);
        sync_match_tiers();
        update_summary();
        update_ai_note();
      }

      function initial_focus() {
        // _initial_focus.  On a touch screen nothing is focused that would raise a keyboard.
        var target = null;
        if (mode() === 'preset') target = shown.length ? browser : (hoverCapable ? search : null);
        else if (mode() === 'paste') target = hoverCapable ? paste : null;
        else if (mode() === 'file') target = browse;
        else target = reroll;
        if (target && target.focus) target.focus({preventScroll: true});
      }
    };

    if (embedded) {
      lobby_page = options.container;
      build(lobby_page, {body: lobby_page, box: lobby_page, finish: function () {}});   // not a dialog: nothing to close
      return handle;
    }
    return PBE.dialogs.open(options.choose_opponent ? '对战设置' : '选择队伍', build);
  }

  PBE.setup.team_setup = team_setup;
// __MORE__
})(typeof window !== 'undefined' ? window : globalThis);
