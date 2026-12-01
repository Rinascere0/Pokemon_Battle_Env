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

  function initTooltips(doc) {
    tip = doc.getElementById('tooltip');
    doc.addEventListener('mousemove', function (e) { mouse = [e.clientX, e.clientY]; });
    doc.addEventListener('mouseover', function (e) {
      var target = tooltipTarget(e.target);
      if (target === tipTarget) return;
      hideTip();
      tipTarget = target;
      if (target) tipTimer = setTimeout(showTip, WAKE_UP);
    });
    doc.addEventListener('mousedown', hideTip);
    doc.addEventListener('keydown', hideTip);
    doc.addEventListener('wheel', hideTip, true);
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

  PBE.util = {
    pyFloat: pyFloat, pyRound: pyRound, pyRoundStr: pyRoundStr, pyRoundInt: pyRoundInt,
    pyTitle: pyTitle, pyStr: pyStr, esc: esc,
    measure: measure, inkWidth: inkWidth, overhang: overhang, fontOf: fontOf, ptPx: ptPx, elide: elide,
    setTip: setTip, initTooltips: initTooltips,
  };
  PBE.Signal = Signal;
})(typeof window !== 'undefined' ? window : globalThis);
