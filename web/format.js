/* The wording of the battle window, as pure functions of what the engine sends: a port of
   ui/format.py (the formatting half of main/client_ui.py until batch 4f-1 of the refactor),
   function for function, with the same output.
   Nothing here touches the page, so tests can run it under node.
   configure() hands in the tables of lib/const.py (the server sends them in /api/config). */
(function (root) {
  'use strict';
  var PBE = root.PBE = root.PBE || {};
  var U = PBE.util;

  var C = {
    HAZARD: '#ff9d7a',
    SCREEN: '#8fd0ff',
    FIELD: '#ffe08a',
    BOOST: '#ff9494',
    DROP: '#8fb8ff',
    VOLATILE: '#ffcf7a',
    PLAIN: '#d8dce8',
    EMPTY: 'rgba(160, 166, 190, 0.45)',
    // What a tag that brings no colour of its own is written on (a stat stage, a volatile status)
    TAG_GROUND: 'rgba(14, 17, 27, 0.78)',
  };
  var COND_EMPTY_HTML = '<span style="color:' + C.EMPTY + '">—</span>';

  // status condition -> [token, full name, background, foreground]
  var STATUS_BADGES = {
    brn: ['BRN', 'Burned', '#ff8a5c', '#2a1200'],
    par: ['PAR', 'Paralyzed', '#ffe066', '#2a2000'],
    psn: ['PSN', 'Poisoned', '#c88cff', '#1d0a33'],
    tox: ['TOX', 'Badly poisoned', '#9a5cff', '#f7f2ff'],
    slp: ['SLP', 'Asleep', '#aab2c8', '#141824'],
    frz: ['FRZ', 'Frozen', '#8fe3ff', '#03222e'],
  };
  // Volatile statuses worth a token.  A key the engine sets but this table does not know
  // still shows up, prettified, so nothing active is hidden.
  var VSTATUS_NAMES = {
    confusion: 'Confused', taunt: 'Taunt', encore: 'Encore', disable: 'Disable',
    attract: 'Infatuated', partiallytrapped: 'Trapped', uproar: 'Uproar',
    nightmare: 'Nightmare', leechseed: 'Leech Seed', substitute: 'Substitute',
    mustrecharge: 'Recharging', destinybond: 'Destiny Bond', focusenergy: 'Focused',
    lockon: 'Lock-On', rage: 'Rage', curse: 'Cursed', ingrain: 'Ingrain',
    aquaring: 'Aqua Ring', charge: 'Charged', stockpile: 'Stockpile',
    magnetrise: 'Levitating', telekinesis: 'Telekinesis', healblock: 'Heal Block',
    embargo: 'Embargo', torment: 'Torment', protect: 'Protected', endure: 'Enduring',
    flinch: 'Flinched', roost: 'Roosted', magiccoat: 'Magic Coat',
  };
  // volatiles whose value is a number of turns (the others count layers or hold HP).  On my side every one the
  // engine counts; on the other side only those whose count the public history gives (VSTATUS_TOLD, the keys of
  // engine.project.LEFT): of the rest a seat is told a flag under the information contract, and a flag is no count.
  var VSTATUS_TURNS = {
    confusion: true, taunt: true, encore: true, disable: true, attract: true,
    partiallytrapped: true, uproar: true, nightmare: true, healblock: true, embargo: true,
    telekinesis: true,
  };
  var VSTATUS_TOLD = {taunt: true, encore: true, disable: true, healblock: true, embargo: true};
  var WEATHER_NAMES = {sunnyday: 'Sun', RainDance: 'Rain', Sandstorm: 'Sandstorm', hail: 'Hail'};
  var PSEUDO_NAMES = {
    trickroom: 'Trick Room', magicroom: 'Magic Room', wonderroom: 'Wonder Room',
    fairylock: 'Fairy Lock', gravity: 'Gravity', iondeluge: 'Ion Deluge',
    mudsport: 'Mud Sport', watersport: 'Water Sport',
  };
  // side condition -> [name, kind].  The kind tells what the number in the state means:
  // layers of a hazard, turns left on a wall, or just "set" for a hazard that stays until
  // cleared.
  var SIDE_NAMES = {
    stealthrock: ['Stealth Rock', 'hazard'],
    spikes: ['Spikes', 'layers'],
    toxicspikes: ['Toxic Spikes', 'layers'],
    stickyweb: ['Sticky Web', 'hazard'],
    reflect: ['Reflect', 'turns'],
    lightscreen: ['Light Screen', 'turns'],
    auroraveil: ['Aurora Veil', 'turns'],
    safeguard: ['Safeguard', 'turns'],
    mist: ['Mist', 'turns'],
    tailwind: ['Tailwind', 'turns'],
    luckychant: ['Lucky Chant', 'turns'],
    quickguard: ['Quick Guard', 'turns'],
    wideguard: ['Wide Guard', 'turns'],
    matblock: ['Mat Block', 'turns'],
    craftyshield: ['Crafty Shield', 'turns'],
  };
  // turn-prompt look by phase kind: [text, border, background]
  var PROMPT_LOOKS = {
    action: ['#eafff5', 'rgba(120, 220, 180, 0.60)', 'rgba(20, 70, 55, 0.55)'],
    waiting: ['rgba(236, 240, 255, 0.82)', 'rgba(255, 255, 255, 0.14)', 'rgba(0, 0, 0, 0.35)'],
    won: ['#dff7ee', 'rgba(120, 220, 180, 0.60)', 'rgba(30, 110, 80, 0.55)'],
    lost: ['#ffd6d6', 'rgba(255, 120, 130, 0.55)', 'rgba(120, 40, 50, 0.55)'],
    ended: ['rgba(236, 240, 255, 0.88)', 'rgba(255, 255, 255, 0.20)', 'rgba(0, 0, 0, 0.40)'],
    replay: ['#e8ecff', 'rgba(150, 170, 255, 0.50)', 'rgba(60, 70, 130, 0.50)'],
  };

  // lib/const.py: upper_stat and WeatherNames
  var upperStat = {}, weatherNames = {};

  function configure(tables) {
    upperStat = tables.upperStat || {};
    weatherNames = tables.weatherNames || {};
  }

  function has(object, key) {
    return Object.prototype.hasOwnProperty.call(object, key);
  }

  function toInt(val) {
    if (typeof val === 'boolean') return 0;
    if (typeof val === 'number') return isFinite(val) ? Math.trunc(val) : 0;
    if (typeof val === 'string' && /^[+-]?\d+$/.test(val.trim())) return parseInt(val, 10);
    return 0;
  }

  // One coloured item of a status row: what is shown, its line in the tooltip, and the HTML.
  // `shown` is the text of the HTML itself, which for a status badge has a no-break space on
  // either side; the pill is sized on it.
  function plainToken(text, tip, color) {
    text = U.pyStr(text);
    return {text: text, shown: text, tip: U.pyStr(tip),
            html: '<span style="color:' + color + '; font-weight:600;">' + U.esc(text) + '</span>'};
  }

  // "'Rain 3'" when a turn count is known, the bare name otherwise.
  function timedToken(name, turns, color) {
    if (turns > 0) return plainToken(name + ' ' + turns, name + ': ' + turns + ' turns left', color);
    return plainToken(name, name, color);
  }

  // The tokens as HTML.  `tagged`: each on a ground of its own, as the badges of a Pokémon on the
  // field are -- a status condition in its colour, anything else on a dark tag -- and nothing
  // around the row (it used to be one grey pill round all of them: _tokens_html(tagged=True)).
  function tokensHtml(tokens, tagged) {
    var out = [];
    for (var i = 0; i < tokens.length; i++) {
      var html = tokens[i].html;
      if (tagged && !/background-color/.test(html)) {
        html = '<span style="background-color:' + C.TAG_GROUND + ';">&nbsp;' + html + '&nbsp;</span>';
      }
      out.push(html);
    }
    return out.join('&nbsp;&nbsp;');
  }

  function tokensTip(tokens) {
    var out = [];
    for (var i = 0; i < tokens.length; i++) out.push(tokens[i].tip);
    return out.join('\n');
  }

  // What is on one Pokémon right now: status condition, stat stages, volatiles.  `foe`: a Pokémon of the other
  // side, whose counts are shown where alone they are told.
  function pivotTokens(pkm, foe) {
    var tokens = [], key, val;
    pkm = pkm || {};
    var status = pkm.status;
    if (status) {
      var badge = has(STATUS_BADGES, String(status).toLowerCase()) ? STATUS_BADGES[String(status).toLowerCase()] : null;
      if (badge) {
        tokens.push({text: badge[0], shown: '\u00a0' + badge[0] + '\u00a0', tip: badge[1], html:
          '<span style="background-color:' + badge[2] + '; color:' + badge[3] + '; font-weight:700;">&nbsp;' + badge[0] + '&nbsp;</span>'});
      } else {
        tokens.push(plainToken(String(status).toUpperCase(), 'Status: ' + U.pyStr(status), C.VOLATILE));
      }
    }
    var statLv = pkm.stat_lv || {};
    for (key in statLv) {                      // engine order, the same as the tooltip
      if (!has(statLv, key)) continue;
      var lv = toInt(statLv[key]);
      if (!lv) continue;
      var statName = has(upperStat, key) ? upperStat[key] : U.pyTitle(String(key));
      tokens.push(plainToken((lv > 0 ? '+' : '') + lv + ' ' + statName, statName + ' ' + (lv > 0 ? '+' : '') + lv,
                             lv > 0 ? C.BOOST : C.DROP));
    }
    var vstatus = pkm.vstatus || {};
    for (key in vstatus) {
      if (!has(vstatus, key)) continue;
      val = vstatus[key];
      if (!val) continue;
      var name = has(VSTATUS_NAMES, key) ? VSTATUS_NAMES[key] : U.pyTitle(String(key).replace(/_/g, ' '));
      // the turn count is shown only for a whole number (type(val) is int in Python)
      if ((foe ? VSTATUS_TOLD : VSTATUS_TURNS)[key] && typeof val === 'number' && isFinite(val) && Math.floor(val) === val) {
        tokens.push(timedToken(name, val, C.VOLATILE));
      } else {
        tokens.push(plainToken(name, name, C.VOLATILE));
      }
    }
    return tokens;
  }

  // Field-wide conditions: weather, terrain, pseudo-weather.
  function fieldTokens(env) {
    env = env || {};
    var tokens = [], key, val;
    var weather = env.weather || {};
    key = weather.name;
    if (key) {
      var weatherName = has(WEATHER_NAMES, key) ? WEATHER_NAMES[key]
        : (has(weatherNames, key) ? weatherNames[key] : U.pyStr(key));
      tokens.push(timedToken(weatherName, toInt(weather.remain), C.FIELD));
    }
    var terrain = env.terrain || {};
    key = terrain.name;
    if (key) {
      tokens.push(timedToken(has(weatherNames, key) ? weatherNames[key] : U.pyTitle(String(key)),
                             toInt(terrain.remain), C.FIELD));
    }
    var pseudo = env.pseudo_weather || {};
    for (key in pseudo) {
      if (!has(pseudo, key)) continue;
      val = pseudo[key];
      if (!val) continue;
      var pseudoName = has(PSEUDO_NAMES, key) ? PSEUDO_NAMES[key]
        : (has(weatherNames, key) ? weatherNames[key] : U.pyTitle(String(key)));
      tokens.push(timedToken(pseudoName, toInt(val), C.FIELD));
    }
    return tokens;
  }

  // One side's conditions: hazards first, then walls, then its slot (Wish).
  function sideTokens(sidecond, slotcond) {
    var tokens = [], key, val, i;
    sidecond = sidecond || {};
    for (key in SIDE_NAMES) {
      if (!has(SIDE_NAMES, key)) continue;
      val = sidecond[key];
      if (!val || !has(sidecond, key)) continue;
      var row = SIDE_NAMES[key], name = row[0], kind = row[1];
      if (kind === 'layers') {
        var n = toInt(val);
        tokens.push(plainToken(n <= 1 ? name : name + ' ×' + n,
                               name + ': ' + n + ' layer' + (n === 1 ? '' : 's'), C.HAZARD));
      } else if (kind === 'turns') {
        tokens.push(timedToken(name, toInt(val), C.SCREEN));
      } else {
        tokens.push(plainToken(name, name, C.HAZARD));
      }
    }
    var unknown = Object.keys(sidecond);
    for (i = 0; i < unknown.length; i++) {     // engine keys the table does not know
      key = unknown[i];
      if (sidecond[key] && !has(SIDE_NAMES, key)) {
        tokens.push(plainToken(U.pyTitle(String(key)), U.pyStr(key), C.SCREEN));
      }
    }
    slotcond = slotcond || {};
    for (key in slotcond) {
      if (!has(slotcond, key)) continue;
      val = slotcond[key];
      if (!val) continue;
      var turns = (typeof val === 'object' && val !== null) ? toInt(val.turn) : 0;
      tokens.push(timedToken(U.pyTitle(String(key)), turns, C.FIELD));
    }
    return tokens;
  }

  // [kind, text] of the turn prompt for a UI phase; ['idle', ''] hides it.
  function turnPrompt(phase, online, roundNo) {
    if (phase === 'waiting') {
      return {kind: 'waiting', text: online ? 'Waiting for the opponent…' : 'Resolving turn…'};
    }
    var table = {
      move: ['action', 'Choose a move or switch'],
      switch: ['action', 'Choose a Pokémon to send out'],
      matchmaking: ['waiting', 'Waiting for a match…'],
      won: ['won', 'Victory!'],
      lost: ['lost', 'You lost the battle'],
      over: ['ended', 'Battle over'],
      ended: ['ended', 'Battle ended'],
      replay: ['replay', 'Replay · Round ' + (roundNo === null || roundNo === undefined ? 'None' : U.pyStr(roundNo))],
      replay_done: ['replay', 'Replay finished'],
    };
    if (has(table, phase)) return {kind: table[phase][0], text: table[phase][1]};
    return {kind: 'idle', text: ''};
  }

  function promptLook(kind) {
    return PROMPT_LOOKS[kind] || PROMPT_LOOKS.waiting;
  }

  // The name tag of a Pokémon on the field: its name, then what follows it (gender sign
  // and level), as two pieces.
  function fieldCaptionParts(pkm) {
    var name = pkm.name || '', suffix = '';
    var sym = pkm.gender === 'M' ? '♂' : pkm.gender === 'F' ? '♀' : '';
    if (sym) suffix += ' ' + sym;
    var lv = pkm.lv;
    if (lv !== null && lv !== undefined && lv !== '') suffix += ' Lv.' + U.pyStr(lv);
    return [name, suffix];
  }

  // What the hover text of a Pokémon says (ui/format.py pkm_to_tip).
  function pkmToTip(pkm) {
    var tip = U.pyStr(pkm.name) + '\n';
    var statLv = pkm.stat_lv || {};
    var keys = Object.keys(statLv), i, key;

    function lvToStr(lv) {
      if (lv > 0) return '(+' + U.pyStr(lv) + ')';
      if (lv < 0) return '(' + U.pyStr(lv) + ')';
      return '';
    }
    function lvLine(key) {
      return has(upperStat, key) ? upperStat[key] : U.pyStr(key);
    }
    function genLvStr(key) {
      var lv = statLv[key];
      return lv ? lvLine(key) + ': ' + lvToStr(lv) + '\n' : '';
    }
    function genStatStr(key) {
      if (key === 'accuracy' || key === 'evasion' || key === 'ct') return genLvStr(key);
      return lvLine(key) + ': ' + U.pyStr(pkm[key]) + lvToStr(statLv[key]) + '\n';
    }
    function genTypeStr() {
      var s = 'Type:', types = pkm.type || [];
      for (i = 0; i < types.length; i++) s += types[i] ? ' ' + types[i] + ',' : ' None' + ',';
      return s.slice(0, -1) + '\n';
    }
    function genMoveStr() {
      var s = '', moves = pkm.moves || [];
      for (i = 0; i < moves.length; i++) {
        var move = moves[i];
        if (move.name === 'unrevealed') continue;
        s += '- ' + U.pyStr(move.name) + ' ' + U.pyStr(move.pp) + '/' + U.pyStr(move.maxpp) + '\n';
      }
      return s;
    }
    function genAbilityStr() {
      if (pkm.ability === 'unrevealed') return '';
      if (pkm.ability) return 'Ability: ' + U.pyStr(pkm.ability) + '\n';
      return 'Ability: None\n';
    }
    function genItemStr() {
      if (pkm.item === 'unrevealed') return '';
      if (pkm.item) return 'Item: ' + U.pyStr(pkm.item) + '\n';
      return 'Item: None\n';
    }

    // own side: exact HP and every stat; the other side: a percentage and only the stages
    var own = has(pkm, 'hp');
    if (!pkm.alive) tip += '(faint)\n';
    tip += genTypeStr() + genAbilityStr() + genItemStr();
    if (own) {
      tip += 'HP: ' + U.pyStr(pkm.hp) + '/' + U.pyStr(pkm.maxhp) + '\n';
      for (i = 0; i < keys.length; i++) tip += genStatStr(keys[i]);
    } else {
      tip += 'HP: ' + U.pyRoundStr(pkm.hp_perc * 100, 2) + '%\n';
      for (i = 0; i < keys.length; i++) tip += genLvStr(keys[i]);
    }
    tip += genMoveStr();
    if (pkm.status) tip += 'Status: ' + U.pyStr(pkm.status) + '\n';
    var volatiles = [];
    var vstatus = pkm.vstatus || {};
    for (key in vstatus) if (has(vstatus, key) && vstatus[key]) volatiles.push(key);
    if (volatiles.length) tip += 'VStatus: ' + volatiles.join(', ') + '\n';
    return tip.slice(0, -1);
  }

  // The hover text of a move button (the window's: ui/presenter.py, ui/format.py move_to_tip).
  function moveToTip(move) {
    var s = 'Type: ' + U.pyStr(move.type) + '\n';
    s += 'Category: ' + U.pyStr(move.category) + '\n';
    if (move.category !== 'Status') s += 'BasePower: ' + U.pyStr(move.basePower) + '\n';
    s += 'Accuracy: ' + U.pyStr(move.accuracy) + '\n';
    if (move.desc !== undefined && move.desc !== null) s += 'Desc: ' + move.desc;
    return s;
  }

  // lib/functions.py
  function moveKey(move) {
    return String(move).replace(/ /g, '').replace(/-/g, '').replace(/\[/g, '').replace(/\]/g, '').replace(/'/g, '').toLowerCase();
  }
  function pkmKey(pkm) {
    return String(pkm).replace(/ /g, '').replace(/-/g, '').replace(/’/g, '').toLowerCase();
  }
  function itemKey(item) {                      // lib/functions.py item_to_key: the name of a stone's picture
    return String(item).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  }

  function hpZoneRgb(hpPerc) {                 // the HP bar: green, yellow, red
    if (hpPerc >= 0.5) return [0, 255, 50];
    if (hpPerc >= 0.25) return [255, 255, 0];
    return [255, 0, 0];
  }

  function slotHpRgb(hpPerc) {                 // the text of a switch slot
    if (hpPerc > 0.5) return '83,121,28';      // green
    if (hpPerc > 0.25) return '164,161,31';    // yellow
    if (hpPerc > 0) return '255,0,0';
    return '145,153,161';
  }

  // the text colour that reads on a type colour (_move_btn_text_color)
  function moveTextColor(rgbCsv) {
    var rgb = rgbCsv.split(',');
    var lum = 0.2126 * (+rgb[0]) + 0.7152 * (+rgb[1]) + 0.0722 * (+rgb[2]);
    return lum > 155 ? '#0e1118' : '#f4f6fc';
  }

  // Lines from log.translate(event=='round') look like "\nRound 3".
  var BATTLE_LOG_ROUND_LINE = /^(\s*)(Round \d+)(\s*)$/i;

  PBE.format = {
    C: C, COND_EMPTY_HTML: COND_EMPTY_HTML, BATTLE_LOG_ROUND_LINE: BATTLE_LOG_ROUND_LINE,
    STATUS_BADGES: STATUS_BADGES, VSTATUS_NAMES: VSTATUS_NAMES, VSTATUS_TOLD: VSTATUS_TOLD, PROMPT_LOOKS: PROMPT_LOOKS,
    configure: configure, toInt: toInt, plainToken: plainToken, timedToken: timedToken,
    tokensHtml: tokensHtml, tokensTip: tokensTip,
    pivotTokens: pivotTokens, fieldTokens: fieldTokens, sideTokens: sideTokens,
    turnPrompt: turnPrompt, promptLook: promptLook, fieldCaptionParts: fieldCaptionParts,
    pkmToTip: pkmToTip, moveToTip: moveToTip, moveKey: moveKey, pkmKey: pkmKey, itemKey: itemKey,
    hpZoneRgb: hpZoneRgb, slotHpRgb: slotHpRgb, moveTextColor: moveTextColor,
  };
  if (typeof module === 'object' && module.exports) module.exports = PBE.format;
})(typeof window !== 'undefined' ? window : globalThis);
