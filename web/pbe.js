/* PBE is the web client's one global.  This file holds what the others share: numbers and
   text as Python prints them, text measurement (what QFontMetrics does for the client),
   signals (pyqtSignal) and the tooltips (QToolTip). */
(function (root) {
  'use strict';
  var PBE = root.PBE = root.PBE || {};

  // ---- as Python writes them -----------------------------------------------------------

  // repr(float): the shortest digits that lead back to the number, always with a decimal
  // point; an exponent (two digits at least, with its sign) from 1e16 and below 1e-4
  function pyFloat(x) {
    if (x !== x) return 'nan';
    if (x === Infinity) return 'inf';
    if (x === -Infinity) return '-inf';
    var sign = x < 0 || Object.is(x, -0) ? '-' : '';
    var parts = Math.abs(x).toExponential().split('e');   // the shortest digits, d.ddd e±XX
    var digits = parts[0].replace('.', '');
    var exp = parseInt(parts[1], 10);                     // the power of ten of the first digit
    if (digits === '0') return sign + '0.0';
    if (exp < -4 || exp >= 16) {
      return sign + digits.charAt(0) + (digits.length > 1 ? '.' + digits.slice(1) : '') + 'e' +
        (exp < 0 ? '-' : '+') + (Math.abs(exp) < 10 ? '0' : '') + Math.abs(exp);
    }
    if (exp >= digits.length - 1) return sign + digits + new Array(exp - digits.length + 2).join('0') + '.0';
    if (exp >= 0) return sign + digits.slice(0, exp + 1) + '.' + digits.slice(exp + 1);
    return sign + '0.' + new Array(-exp).join('0') + digits;
  }

  // round(x, digits): on the exact value of the double, a tie going to even.  A percentage
  // can be such a tie (5 of 160 HP is exactly 3.125): String.toFixed rounds it up instead.
  function pyRound(x, digits) {
    if (typeof x !== 'number' || !isFinite(x)) return x;
    var text = Math.abs(x).toPrecision(20);
    if (/e/i.test(text)) return Number(x.toFixed(digits));
    var dot = text.indexOf('.');
    var whole = dot < 0 ? text : text.slice(0, dot);
    var frac = dot < 0 ? '' : text.slice(dot + 1);
    var kept = frac.slice(0, digits), rest = frac.slice(digits);
    while (kept.length < digits) kept += '0';      // a long integer part leaves no room for more
    var up = false;
    if (rest.length) {
      var first = +rest.charAt(0);
      if (first > 5) {
        up = true;
      } else if (first === 5) {
        if (/[1-9]/.test(rest.slice(1))) {
          up = true;
        } else {
          var last = +(whole + kept).slice(-1) || 0;
          up = last % 2 === 1;
        }
      }
    }
    var n = Number(whole + kept) + (up ? 1 : 0);
    return (x < 0 ? -1 : 1) * (n / Math.pow(10, digits));
  }

  // str(round(x, digits)), e.g. "100.0", "16.82"
  function pyRoundStr(x, digits) {
    return pyFloat(pyRound(x, digits));
  }

  // round(x) to a whole number, a tie going to even (int(round(...)) in the client)
  function pyRoundInt(x) {
    var floor = Math.floor(x), part = x - floor;
    if (part < 0.5) return floor;
    if (part > 0.5) return floor + 1;
    return floor % 2 === 0 ? floor : floor + 1;
  }

  // str.title(): a letter after anything that is not one starts a word
  function pyTitle(s) {
    var out = '', inWord = false;
    for (var i = 0; i < s.length; i++) {
      var c = s.charAt(i), letter = /[A-Za-z]/.test(c);
      out += letter ? (inWord ? c.toLowerCase() : c.toUpperCase()) : c;
      inWord = letter;
    }
    return out;
  }

  function pyStr(value) {
    if (value === null || value === undefined) return 'None';
    if (value === true) return 'True';
    if (value === false) return 'False';
    if (typeof value === 'number') return Number.isInteger(value) ? String(value) : pyFloat(value);
    return String(value);
  }

  // html.escape(text, quote=False)
  function esc(text) {
    return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  // ---- text measurement: QFontMetrics ---------------------------------------------------

  var context = null;

  function context2d() {
    if (context === null) {
      var canvas = root.document ? root.document.createElement('canvas') : null;
      context = canvas && canvas.getContext ? (canvas.getContext('2d') || false) : false;
    }
    return context;
  }

  function measure(text, font) {
    var c = context2d();
    if (!c) return 0;
    c.font = font;
    return c.measureText(text).width;
  }

  // QFontMetrics::boundingRect(text).width(), a whole number of pixels: what the glyphs
  // cover from the first to the last, which is the advance less their outer bearings.  A
  // glyph that draws nothing has a point where the pen is for its box, so a text that
  // starts with one (the space the name tag's suffix starts with) is counted from there.
  function inkWidth(text, font) {
    var c = context2d();
    if (!c) return 0;
    c.font = font;
    var m = c.measureText(text);
    if (m.actualBoundingBoxLeft === undefined) return Math.round(m.width);
    var left = /^\s/.test(text) ? 0 : m.actualBoundingBoxLeft;
    return Math.round(left + m.actualBoundingBoxRight);
  }

  // What QTextLine::naturalTextWidth() counts besides the advances of a line: whole pixels
  // for the ink of its last glyph that reaches past that glyph's advance (0 when it does
  // not, as for a glyph that draws nothing).
  function overhang(text, font) {
    if (!text.length) return 0;
    var c = context2d();
    if (!c) return 0;
    c.font = font;
    var whole = c.measureText(text), last = c.measureText(text.charAt(text.length - 1));
    if (whole.actualBoundingBoxRight === undefined) return 0;
    var ink = whole.actualBoundingBoxRight - whole.width + last.width;   // from the last glyph's pen
    return Math.max(0, Math.round(ink) - Math.round(last.width));
  }

  // the font an element is drawn in, as canvas measureText() takes it
  function fontOf(el) {
    var s = root.getComputedStyle(el);
    return s.fontStyle + ' ' + s.fontWeight + ' ' + s.fontSize + ' ' + s.fontFamily;
  }

  // A font of `pt` points, in CSS px.  Qt rounds the pixel size of a font given in points to
  // a whole device pixel (QFontDatabasePrivate::load): 10pt is 13px on a 96-dpi screen, where
  // the browser's 10pt is 13.33px.
  function ptPx(pt) {
    var dpr = root.devicePixelRatio || 1;
    var device = Math.floor(pt * 96 * dpr / 72 * 100 + 0.5) / 100;
    return Math.round(device) / dpr;
  }

  // QFontMetrics::elidedText(text, Qt::ElideRight, room).  The whole text fits when it is
  // no wider than the room; a start of it followed by the ellipsis, measured as one line,
  // fits when it is narrower (125px fits a room of 125, an elided 125px needs 126); one
  // character is never cut, and nothing is shown when there is not even room for the
  // ellipsis.
  function elide(text, room, width) {
    if (text.length <= 1 || width(text) <= room) return text;
    var mark = '…';
    var lo = 0, hi = text.length;
    while (lo < hi) {
      var mid = (lo + hi + 1) >> 1;
      if (width(text.slice(0, mid) + mark) < room) lo = mid;
      else hi = mid - 1;
    }
    return lo > 0 ? text.slice(0, lo) + mark : (width(mark) < room ? mark : '');
  }

  // ---- sprites ----------------------------------------------------------------------------

  // The first frame of an animated sprite (pkm/<name>.gif), as the client's thumbnails and the
  // cards of the setup dialog show it: one ImageBitmap an element can draw without decoding
  // the file again.  Null when there is no such file.
  var firstFrames = {};

  function firstFrame(url) {
    if (!url) return root.Promise.resolve(null);     // the assets have none (the server says so)
    if (!firstFrames[url]) {
      firstFrames[url] = new root.Promise(function (resolve) {
        var img = new Image();
        img.onload = function () {
          if (root.createImageBitmap) {
            root.createImageBitmap(img).then(function (bitmap) { resolve(bitmap); },
                                            function () { resolve(img); });
          } else {
            resolve(img);
          }
        };
        img.onerror = function () { resolve(null); };
        img.src = url;
      });
    }
    return firstFrames[url];
  }

  // `source` (what firstFrame resolves to) drawn over the whole canvas, its proportions kept:
  // as a QPixmap scaled to fit a box is (ui/dialogs/team_art.py: fitted).
  function drawFitted(canvas, source) {
    var ctx = canvas.getContext('2d');
    var w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (!source) return;
    var ratio = Math.min(w / source.width, h / source.height);
    var dw = source.width * ratio, dh = source.height * ratio;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(source, (w - dw) / 2, (h - dh) / 2, dw, dh);
  }

  // ---- pyqtSignal ------------------------------------------------------------------------

  function Signal() {
    this.handlers = [];
  }
  Signal.prototype.connect = function (fn) {
    this.handlers.push(fn);
  };
  Signal.prototype.emit = function () {
    var args = Array.prototype.slice.call(arguments);
    for (var i = 0; i < this.handlers.length; i++) this.handlers[i].apply(null, args);
  };

  // ---- QToolTip: one element follows the pointer over whatever has a data-tip ----------

  var tip = null, tipTarget = null, tipTimer = null, tipGone = null, mouse = [0, 0];
  var WAKE_UP = 500, STAYS = 10000;             // what Windows takes for both

  function tooltipTarget(node) {
    for (var n = node; n && n.nodeType === 1; n = n.parentNode) {
      if (n.hasAttribute('data-tip')) return n.getAttribute('data-tip') ? n : null;
    }
    return null;
  }

  function hideTip() {
    if (tipTimer) { clearTimeout(tipTimer); tipTimer = null; }
    if (tipGone) { clearTimeout(tipGone); tipGone = null; }
    if (tip) tip.classList.remove('show');
  }

  function showTip() {
    var text = tipTarget.getAttribute('data-tip');
    if (!text) return;
    tip.textContent = text;
    tip.classList.add('show');
    var w = tip.offsetWidth, h = tip.offsetHeight;
    var left = Math.max(4, Math.min(mouse[0] + 2, root.innerWidth - w - 4));
    var top = mouse[1] + 21;
    if (top + h > root.innerHeight - 4) top = Math.max(4, mouse[1] - h - 5);
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
    tipGone = setTimeout(hideTip, STAYS);
  }

  // The tooltip of `el` shown at once, over the element (under it when there is no room above),
  // until anything else is touched: for what has no pointer to hover with (a touch screen), and
  // for what a page asks for itself.
  function showTipFor(el) {
    var text = el && el.getAttribute('data-tip');
    if (!text || !tip) return;
    if (tipTimer) { clearTimeout(tipTimer); tipTimer = null; }
    tipTarget = el;
    tip.textContent = text;
    tip.classList.add('show');
    var w = tip.offsetWidth, h = tip.offsetHeight, rect = el.getBoundingClientRect();
    var left = Math.max(4, Math.min(rect.left + rect.width / 2 - w / 2, root.innerWidth - w - 4));
    var top = rect.top - h - 5;
    if (top < 4) top = Math.max(4, Math.min(rect.bottom + 5, root.innerHeight - h - 4));
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
    if (tipGone) clearTimeout(tipGone);
    tipGone = setTimeout(hideTip, STAYS);
    // the setup dialog styles its own tooltips (dark): showTipFor's el is the target.  The
    // class setup is the theme's scope: the dialog's box, or the lobby's page it is built into
    tip.classList.toggle('dark', !!el.closest('.setup'));
  }

  // ---- touch: a finger has no pointer to hover ----------------------------------------------
  // On a touch screen what a tooltip said on hover is read like this: a tap on something that
  // is not a control shows its tooltip at once; a press held on anything (a move button too: a
  // tap on it is its click, the move would be made before its description could be read) shows
  // it, and the click of that press is not made.

  var HOLD = 400, DRIFT = 10;                   // ms of a press that shows; px a finger may move
  var INTERACTIVE = 'button, a, input, select, textarea, label, [role="button"], [role="option"]';
  var touch = {timer: null, x: 0, y: 0, held: false, scrolled: false, recent: false};
  var tapped = null;                            // while the mouse events a tap brings with it are made

  function cancelTouch() {
    if (touch.timer) { clearTimeout(touch.timer); touch.timer = null; }
    touch.held = false;
  }
  function untap() {
    if (tapped) { clearTimeout(tapped); tapped = null; }
  }

  function initTouch(doc) {
    var recent = null;
    doc.addEventListener('touchstart', function (event) {
      cancelTouch();
      hideTip();                                              // a finger comes down: what was shown goes
      touch.scrolled = false;
      touch.recent = true;                      // what follows (a context menu) came from a finger
      if (recent) clearTimeout(recent);
      recent = setTimeout(function () { touch.recent = false; }, 1000);
      if (event.touches.length !== 1) return;
      var at = event.touches[0], target = tooltipTarget(event.target);
      touch.x = at.clientX;
      touch.y = at.clientY;
      if (!target) return;
      touch.timer = setTimeout(function () {
        touch.timer = null;
        touch.held = true;
        showTipFor(target);
      }, HOLD);
    }, {passive: true});
    doc.addEventListener('touchmove', function (event) {
      if (touch.scrolled || !event.touches.length) return;
      var at = event.touches[0];
      if (Math.abs(at.clientX - touch.x) + Math.abs(at.clientY - touch.y) < DRIFT) return;
      touch.scrolled = true;                    // a scroll, not a press: nothing shows
      cancelTouch();
      hideTip();
    }, {passive: true});
    // not passive: the click of a press that showed a tooltip is taken back here
    doc.addEventListener('touchend', function (event) {
      var held = touch.held;
      cancelTouch();
      if (held) {
        event.preventDefault();                 // no click after a press that showed a tooltip
        return;
      }
      if (!touch.scrolled) {                    // the mouse events of this tap follow: over with its click
        untap();
        tapped = setTimeout(untap, 700);
      }
    }, {passive: false});
    doc.addEventListener('touchcancel', cancelTouch);
    // the menu a browser opens on a long press (over a sprite, a link) would cover the tooltip
    doc.addEventListener('contextmenu', function (event) {
      if (touch.recent && tooltipTarget(event.target)) event.preventDefault();
    });
  }

  function initTooltips(doc) {
    tip = doc.getElementById('tooltip');
    doc.addEventListener('mousemove', function (e) { mouse = [e.clientX, e.clientY]; });
    doc.addEventListener('mouseover', function (e) {
      var target = tooltipTarget(e.target);
      if (tapped) {                             // a tap: what is not a control shows its tooltip at once
        hideTip();
        if (target && !target.closest(INTERACTIVE)) showTipFor(target);
        return;
      }
      if (target === tipTarget) return;
      hideTip();
      tipTarget = target;
      if (target) tipTimer = setTimeout(showTip, WAKE_UP);
    });
    doc.addEventListener('mousedown', function () {
      if (tapped) return;                       // the press of a tap: its tooltip stays
      hideTip();
    });
    doc.addEventListener('click', untap, true); // the last of a tap's mouse events
    doc.addEventListener('keydown', hideTip);
    doc.addEventListener('wheel', hideTip, true);
    initTouch(doc);
  }

  // what a widget's setToolTip(text) does: '' takes the tooltip off
  function setTip(el, text) {
    if (text) el.setAttribute('data-tip', text);
    else {
      el.removeAttribute('data-tip');
      if (el === tipTarget) {          // the pointer is still over it: nothing is left to show
        tipTarget = null;
        hideTip();
      }
    }
  }

  // ---- the browser's own fullscreen (Element.requestFullscreen).  The state is the page's, not
  //      a widget's: a click on any button wired to it asks in or out, and every button in the
  //      page with ``data-fs`` on it (its value the size of its figure) is repainted -- Esc and
  //      the browser's own menu change the state too, and the buttons have to follow.  Where the
  //      buttons stand is where they are wired (lobby.js in the header, fx.js in the window); a
  //      browser without the API (an iPhone's Safari) takes none of them: available() is false
  //      and the wiring leaves its button hidden.  Nothing here touches the document before
  //      init(): the scripts are read in a browserless page too (tests/test_web_client_js.py).
  PBE.fullscreen = (function () {
    var listening = false;                          // init() ran: the listeners of the change are on
    function element() {
      var doc = root.document;
      return doc ? (doc.fullscreenElement || doc.webkitFullscreenElement || null) : null;
    }
    function available() {
      var top = root.document && root.document.documentElement;
      return !!(top && (top.requestFullscreen || top.webkitRequestFullscreen));
    }
    function on() { return !!element(); }
    function paint() {
      if (!PBE.setup || !root.document) return;     // no figures before the icons have come (setup.js)
      var full = on(), buttons = root.document.querySelectorAll('[data-fs]');
      for (var i = 0; i < buttons.length; i++) {
        var button = buttons[i], kind = full ? 'shrink' : 'expand';
        button.setAttribute('aria-pressed', full ? 'true' : 'false');
        button.setAttribute('aria-label', full ? 'Exit fullscreen' : 'Enter fullscreen');
        if (button._kind === kind) continue;        // painted already: the same figure would be set again
        button._kind = kind;
        button.innerHTML = PBE.setup.icon(kind, 'currentColor',
          parseInt(button.getAttribute('data-fs'), 10) || 14);
      }
    }
    function toggle() {
      var doc = root.document, top = doc && doc.documentElement;
      if (!top) return;
      try {
        if (element()) {
          var out = doc.exitFullscreen || doc.webkitExitFullscreen;
          if (out) { var left = out.call(doc); if (left && left.catch) left.catch(function () {}); }
        } else {
          var into = top.requestFullscreen || top.webkitRequestFullscreen;
          if (into) { var asked = into.call(top); if (asked && asked.catch) asked.catch(function () {}); }
        }
      } catch (e) {
        // a browser that refuses (no user gesture behind the call): nothing happens
      }
    }
    function init() {                               // the listeners once; every call repaints (a button
      if (listening || !root.document) {            // wired after the first has painted would stay empty)
        paint();
        return;
      }
      listening = true;
      var changed = function () { paint(); };
      root.document.addEventListener('fullscreenchange', changed);
      root.document.addEventListener('webkitfullscreenchange', changed);
      paint();
    }
    return { available: available, on: on, toggle: toggle, paint: paint, init: init };
  })();

  PBE.util = {
    pyFloat: pyFloat, pyRound: pyRound, pyRoundStr: pyRoundStr, pyRoundInt: pyRoundInt,
    pyTitle: pyTitle, pyStr: pyStr, esc: esc,
    measure: measure, inkWidth: inkWidth, overhang: overhang, fontOf: fontOf, ptPx: ptPx, elide: elide,
    setTip: setTip, initTooltips: initTooltips, showTipFor: showTipFor,
    firstFrame: firstFrame, drawFitted: drawFitted,
  };
  PBE.Signal = Signal;
})(typeof window !== 'undefined' ? window : globalThis);
