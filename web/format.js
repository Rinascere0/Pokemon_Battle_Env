/* How the battle window renders what it is given: the small helpers of style of web/battle.js.
   Nothing here touches the page, so tests can run it under node.

   Until batch 4h of the refactor (2026-12-10) this file also worked the wording out -- the tokens of the
   status rows and of a Pokémon's badges, the name tags, the hover texts and the turn prompt -- as a port
   of ui/format.py.  The window no longer works anything out from a state: the server sends the view model
   of each message with it (ui/presenter.py, the desktop window's own: app/web_server.py PageView), and
   what is left here is what turns a view model into HTML and looks -- ui/styles.py's part on the desktop.
   moveKey stays for web/fx.js, which reads the move table (PBE.moves) by it. */
(function (root) {
  'use strict';
  var PBE = root.PBE = root.PBE || {};

  var C = {
    PLAIN: '#d8dce8',                // a row of tokens elided to plain text (ui/format.py _C_PLAIN)
    EMPTY: 'rgba(160, 166, 190, 0.45)',
    // What a tag that brings no colour of its own is written on (a stat stage, a volatile status)
    TAG_GROUND: 'rgba(14, 17, 27, 0.78)',
  };
  var COND_EMPTY_HTML = '<span style="color:' + C.EMPTY + '">—</span>';

  // turn-prompt look by kind: [text, border, background] (ui/format.py _PROMPT_LOOKS)
  var PROMPT_LOOKS = {
    action: ['#eafff5', 'rgba(120, 220, 180, 0.60)', 'rgba(20, 70, 55, 0.55)'],
    waiting: ['rgba(236, 240, 255, 0.82)', 'rgba(255, 255, 255, 0.14)', 'rgba(0, 0, 0, 0.35)'],
    won: ['#dff7ee', 'rgba(120, 220, 180, 0.60)', 'rgba(30, 110, 80, 0.55)'],
    lost: ['#ffd6d6', 'rgba(255, 120, 130, 0.55)', 'rgba(120, 40, 50, 0.55)'],
    ended: ['rgba(236, 240, 255, 0.88)', 'rgba(255, 255, 255, 0.20)', 'rgba(0, 0, 0, 0.40)'],
    replay: ['#e8ecff', 'rgba(150, 170, 255, 0.50)', 'rgba(60, 70, 130, 0.50)'],
  };

  // The tokens as HTML.  `tagged`: each on a ground of its own, as the badges of a Pokémon on the
  // field are -- a status condition in its colour, anything else on a dark tag -- and nothing
  // around the row (it used to be one grey pill round all of them: ui/format.py _tokens_html).
  // `breaks`: a space that a line may break at between the tags, where the row wraps (a phone
  // held upright, client.css [data-layout="tall"] .pkm-badges) instead of being one line.
  function tokensHtml(tokens, tagged, breaks) {
    var out = [];
    for (var i = 0; i < tokens.length; i++) {
      var html = tokens[i].html;
      if (tagged && !/background-color/.test(html)) {
        html = '<span style="background-color:' + C.TAG_GROUND + ';">&nbsp;' + html + '&nbsp;</span>';
      }
      out.push(html);
    }
    return out.join(breaks ? ' ' : '&nbsp;&nbsp;');
  }

  function tokensTip(tokens) {
    var out = [];
    for (var i = 0; i < tokens.length; i++) out.push(tokens[i].tip);
    return out.join('\n');
  }

  function promptLook(kind) {
    return PROMPT_LOOKS[kind] || PROMPT_LOOKS.waiting;
  }

  // engine/queries.py move_to_key: the key of a move in the move table (data/moves.py, PBE.moves)
  function moveKey(move) {
    return String(move).replace(/ /g, '').replace(/-/g, '').replace(/\[/g, '').replace(/\]/g, '').replace(/'/g, '').toLowerCase();
  }

  // the colour of an HP bar by how full it is (the bar animates between two of them): ui/format.py hp_rgb, which the
  // desktop asks -- green over half, yellow down to a fifth, red below, grey at nought (the design of 2026-12-12)
  function hpZoneRgb(hpPerc) {
    if (hpPerc > 0.5) return [101, 196, 140];
    if (hpPerc > 0.2) return [223, 185, 87];
    if (hpPerc > 0) return [219, 113, 120];
    return [145, 153, 161];
  }

  // A move's card: how much of the move's type's colour its ground takes (TYPE_TINT; client.css .move.typed), and
  // the colour the type is named in where the card is wide enough for it -- ui/format.py TYPE_TINT and type_ink
  // (the user's trial of the window, 2026-12-12)
  var TYPE_TINT = 0.10;
  var TYPE_INK_LIGHT = 0.38;
  function typeInk(rgb) {
    return String(rgb).split(',').map(function (part) {
      var c = parseFloat(part);
      return String(Math.round(c + (255 - c) * TYPE_INK_LIGHT));
    }).join(',');
  }

  // Lines from log.translate(event=='round') look like "\nRound 3" (ui/battle_window.py _BATTLE_LOG_ROUND_LINE).
  var BATTLE_LOG_ROUND_LINE = /^(\s*)(Round \d+)(\s*)$/i;

  PBE.format = {
    C: C, COND_EMPTY_HTML: COND_EMPTY_HTML, BATTLE_LOG_ROUND_LINE: BATTLE_LOG_ROUND_LINE, PROMPT_LOOKS: PROMPT_LOOKS,
    tokensHtml: tokensHtml, tokensTip: tokensTip, promptLook: promptLook, moveKey: moveKey,
    hpZoneRgb: hpZoneRgb, TYPE_TINT: TYPE_TINT, typeInk: typeInk,
  };
  if (typeof module === 'object' && module.exports) module.exports = PBE.format;
})(typeof window !== 'undefined' ? window : globalThis);
