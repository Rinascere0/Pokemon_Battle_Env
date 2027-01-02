/* The battle animated (docs/plans/BATTLE_ANIMATION.md).  While "Animation" is on the window takes the
   events of a battle in beats (ui/beats.py: a move with all it brought, a Pokémon coming out, the end of
   a turn) and plays each as one thing: the lines of the log where in the beat they were told, the HP bars
   as the damage lands, and on a canvas over the field what is seen -- the two Pokémon (the frames of their
   sprites, web/gif.js), the pictures of a clip from the assets (resource/assets/fx, written by
   tools/anim_import.py from The Gen 9 Move Animation Project) and the sounds with them.  What the assets
   have no clip for the page draws itself: a move as a lunge and an impact, a Pokémon coming out, going
   back and fainting.

   The clips are made for Pokémon Essentials, and are played as its player plays them
   (BattleAnimationPlayer.rb): a clip is frames of cels, 27 numbers each -- where a cel stands on a 512 x 384
   screen, how it is turned, scaled, shown and tinted -- with the two Pokémon as the first two cels.  The
   screen of a clip is mapped onto the field by ``mapper``: the user's and the target's places there are
   where the two Pokémon stand -- the other way round for an ``OppMove`` clip, which is made for the other
   side's using the move.

   Nothing here is needed for a battle: switched off, the window is as it was, event by event.

   - ``plan``: a beat as a line in time -- what is shown when (the times are ui/beats.py's: what the
     page's play queue on the server waits for the page).
   - ``Store``: the catalog (fx/index.json) and the files of a clip, loaded once each.
   - ``Stage``: the canvas: the sprites as they rest, a clip as it plays.
   - ``Sound``: the clips' sounds (Web Audio).
   - ``Player``: what the window (battle.js) hands a beat to; it calls the window back to show a line, to
     set the field as HP changes (``ClientUI.apply`` with the view model the server worked out for that point
     of the beat), and tells the server that a beat was shown.  While the battle is animated it also places
     the plates of the two Pokémon on the field (their name, badges and HP bar -- the window's own elements)
     right over each of them.
*/
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;
  var FPS = 20, FRAME = 1000 / FPS, CELL = 192;      // fx/index.json fps; a sheet's cells, five to a row
  var USER = [128, 224], TARGET = [384, 96];         // Battle::Scene::FOCUSUSER_X/Y, FOCUSTARGET_X/Y
  // ui/beats.py: how the director times a beat, which is what the page's play queue waits
  var LATENCY = 200, AFTER_CLIP = 350, MOST_LINES = 3;
  var OWN = {'fx:sendout': 0.6, 'fx:withdraw': 0.4, 'fx:faint': 0.7, 'fx:hit': 0.5, other: 0.25};   // OWN_SECONDS, in seconds
  var HIT_AT = 0.2;                 // fx:hit lands this many seconds after it starts
  // A Pokémon is shown SPRITE_SCALE times as big as its pixels, and where its zone has not the room for
  // that, as big as ZONE_SHARE of its zone lets it (the user found the Pokémon a little big at 2: 90 % of
  // that, 2026-12-04; and at 1.8 still: 90 % of that, 2026-12-06).
  var SPRITE_SCALE = 1.62, ZONE_SHARE = 0.9;

  // Where a Pokémon's feet stand while the stage draws it: the zone's bottom edge less an inset (the plan's
  // FEET_INSETS; ui/fx_plan.py).  On its side a phone's zones are the field's own boxes, and the insets put
  // the feet on the picture's ground (342 and 232 of the field's 370); held upright they are the grid's rows,
  // and the feet keep to the line the static pictures stand on (client.css [data-layout="tall"] .pivot).  A
  // desk draws with the same line (pending issue 206): the insets put the feet on the picture's ground there
  // too, and the desk's static pictures stand on it as well (client.css .pivot, #myPivot, #foePivot) -- a
  // theme's scene and its shifts are retuned with it.
  var FEET_INSETS = {'wide': {'my': 52, 'foe': 63}, 'tall': {'my': 4, 'foe': 6},
                     'desktop': {'my': 41, 'foe': 51}};

  // Where the feet of a side stand on a layout: the zone's bottom edge less the layout's inset (ui/fx_plan.py
  // feet_of); None where the page draws with no line (a layout the table has not).
  function feetOf(zone, layout, name) {
    var inset = FEET_INSETS[layout];
    return inset ? zone[1] + zone[3] - inset[name] : null;
  }

  // Where the drawn centre of a sprite of ``h`` pixels shown ``s`` times stands (ui/fx_plan.py place_of):
  // over the ground ``feet`` where the side has one -- its feet reach it --, else the middle of the zone.
  function placeOf(zone, feet, h, s) {
    var y = feet == null ? zone[1] + zone[3] / 2 : feet - h * s / 2;
    return [Math.round(zone[0] + zone[2] / 2), Math.round(y)];
  }
  // What stands over a Pokémon on the field -- its badges, its name, its HP bar (client.css) -- is put
  // right over what is drawn of it: the HP bar (PLATE_BAR high) PLATE_GAP over its top, the name and the
  // badges a row over the HP bar each (PLATE_STEP), all three going down together where the badges would
  // stand over the top of the field (their top never under PLATE_TOP; the name tag so never under 43 of
  // the window, as when it had to keep clear of the three buttons of the animations at the top right of the
  // field, 17 to 39 -- they stand in the toolbar since 2026-12-12; the picture keeps its limits).
  // The numbers are the style's.
  var PLATE_GAP = 10, PLATE_BAR = 16, PLATE_STEP = 22, PLATE_TOP = 7;
  var EFFECT_SCALE = 1.4;           // the pictures of a clip are this multiple of their pixels
  var CLIPS_KEPT = 48;              // the clips whose cut cells are kept in memory
  var SETTING = 'Pokemon_Battle_Env/animation';
  var WHITE = [255, 255, 255];
  // The camera is the canvas's own: the canvas is BLEED pixels larger than the backdrop on every side (it draws
  // the backdrop itself) and shows the field shaken by a blow or pushed in toward the Pokémon a heavy one struck.
  var BLEED = 12;
  var MEGA_CLIP = 'common:megaevolution';   // the clip a Mega Evolution opens with (ui/beats.py OTHERS)
  var BLOW_SECONDS = 0.35;          // how long the camera moves after a blow
  var PUSH = 0.06;                  // how far in it goes toward the Pokémon a heavy blow struck
  var STRUCK = 0.18;                // seconds the Pokémon a move landed on shows in the move's colour
  var LAYER = 0.8;                  // how strong what stays on the field is drawn, next to the clip it comes from
  var SPEEDS = [1, 2, 4];           // how fast the battle can be played (the "Speed" menu)
  // The weather and the terrain of the engine (ui/beats.py FIELD): the clip each opens with, whose look stays
  // on the field while it lasts (fx/index.json says how: ``keep``)
  var FIELD = {'sunnyday': 'common:sun', 'RainDance': 'common:rain', 'Sandstorm': 'common:sandstorm', 'hail': 'common:hail',
               'desolateland': 'common:sun', 'primordialsea': 'common:rain',
               'grassyterrain': 'common:grassyterrain', 'electricterrain': 'common:electricterrain',
               'mistyterrain': 'common:mistyterrain', 'psychicterrain': 'common:psychicterrain'};
  // what the 27 numbers of a cel are (AnimFrame of Essentials)
  var X = 0, Y = 1, ZOOMX = 2, ANGLE = 3, MIRROR = 4, BLEND = 5, VISIBLE = 6, PATTERN = 7, OPACITY = 8;
  var ZOOMY = 11, CA = 15, TR = 16, TG = 17, TB = 18, TGRAY = 19, PRIORITY = 25, FOCUS = 26;
  // a cel's focus: 1 the target, 2 the user, 3 the two of them, 4 the screen
  var MY_Z = 50, FOE_Z = 45;        // the scene draws the player's Pokémon over the opponent's

  function clamp01(p) {
    return Math.max(0, Math.min(1, p));
  }

  function easeIn(p) { return p * p; }
  function easeOut(p) { return 1 - (1 - p) * (1 - p); }
  function easeInOut(p) { return p < 0.5 ? 2 * p * p : 1 - 2 * (1 - p) * (1 - p); }
  function overshoot(p) { var c = 1.70158; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); }

  // ---- a beat as a line in time --------------------------------------------------------------

  // how long a step takes in seconds: ui/beats.py Director._clip_seconds
  function seconds(part, clips) {
    var clip = part.clip;
    if (clip && clips && clips[clip]) return clips[clip].n / FPS;
    clip = part.kind === 'move' ? 'fx:hit' : (clip && OWN[clip] ? clip : 'other');
    return OWN[clip];
  }

  // how many milliseconds into a step the move lands (the frame fx/index.json says)
  function lands(part, clips) {
    var info = part.clip && clips ? clips[part.clip] : null, ms = seconds(part, clips) * 1000;
    if (!info && (part.clip === 'fx:hit' || part.kind === 'move')) return HIT_AT * 1000;
    if (!info) return ms / 2;
    return (info.hit === null || info.hit === undefined ? info.n / 2 : info.hit) * FRAME;
  }

  // ``{length, cues, steps}``: how long the beat takes in milliseconds, and for each part of it a cue
  // ``{t, phase, part, items}`` -- when its lines are shown (phase 'start', 'hit', 'end' or 'lines'; a
  // lines part shows up to MOST_LINES of them, one a latency) -- and ``{t0, t1, hit, part}`` for each
  // step that is played.  The times are the director's: the page's play queue waits no longer than this.  At a
  // ``speed`` of 2 or 4 (the "Speed" menu) everything comes sooner by it: the server is told a beat was
  // shown that much sooner, and sends the next message.
  function plan(beat, clips, speed) {
    var t = 0, cues = [], steps = [], latency = LATENCY / (speed || 1), after = AFTER_CLIP / (speed || 1);
    (beat.parts || []).forEach(function (part, i) {
      if (part.lines) {
        var n = Math.min(part.lines.length, MOST_LINES), start = t;
        part.lines.forEach(function (item, k) {
          cues.push({t: start + latency * Math.min(k, MOST_LINES - 1), phase: 'lines', part: i, items: [item]});
        });
        t += n * latency;
        return;
      }
      var ms = seconds(part, clips) * 1000 / (speed || 1), hit = lands(part, clips) / (speed || 1);
      // a Mega Evolution's step ends its cue as its clip is over, not after the pause the other steps keep for the
      // HP bar (there is none to walk there): the Pokemon is shown in its other form as the animation is done
      var end = part.clip === MEGA_CLIP ? t + ms : t + ms + after;
      cues.push({t: t, phase: 'start', part: i, items: part.start || []});
      cues.push({t: t + hit, phase: 'hit', part: i, items: part.hit || []});
      cues.push({t: end, phase: 'end', part: i, items: part.end || []});
      steps.push({t0: t, t1: t + ms, hit: t + hit, part: part});
      t += ms + after;
    });
    return {length: Math.max(t, latency), cues: cues, steps: steps};
  }

  // ---- the camera and the blows -----------------------------------------------------------------

  // How far in the camera goes after a heavy blow, ``age`` seconds after it landed: in over a twelfth of a
  // second, held to a fifth, back by BLOW_SECONDS.
  function zoomIn(age) {
    return age < 1 / 12 ? easeOut(age * 12) : age < 0.2 ? 1 : 1 - easeInOut(clamp01((age - 0.2) / (BLOW_SECONDS - 0.2)));
  }

  // What a blow does to the camera ``age`` seconds after it landed: the field is shaken (``x``, ``y``: by
  // half pixels), less as it goes; a heavy one (``power`` 1) has the camera go in (``z``) toward the Pokémon
  // struck.  ``power`` is 0 (nothing, or less than a fifth of the HP lost) to 1 (half of it or more).
  // Nothing at all when the one watching asked for less motion (``calm``).
  function blow(age, power, calm) {
    var fade, amp;
    if (calm || !(power > 0) || age < 0 || age >= BLOW_SECONDS) return {x: 0, y: 0, z: 1};
    fade = 1 - age / BLOW_SECONDS;
    amp = (2 + 5 * power) * fade;
    return {x: Math.round(amp * Math.sin(age * 95) * 2) / 2,
            y: Math.round(amp * Math.cos(age * 78) * 2) / 2,
            z: power < 1 ? 1 : 1 + PUSH * zoomIn(age)};
  }

  // How much of a blow a move is by the HP it took (percent): 0 under a fifth of the Pokémon's HP, then up to
  // 1 at half of it or more.
  function powerOf(lost) {
    return lost < 20 ? 0 : Math.min(1, lost / 50);
  }

  // ---- how a Pokémon is shown while the page draws a step itself ------------------------------------------------

  // ``{dx, dy, scale, alpha, flash, solid}``: where the Pokémon stands from its own place, how big and how
  // opaque it is, and how it flashes (its opaque pixels in ``solid``), ``t`` seconds into a step the page
  // draws itself (``run.own``); ``from`` and ``to`` are its own place and the other one's.  With ``calm``
  // (the one watching asked for less motion) nothing moves: it fades in and out, and is struck without a shake.
  function pose(run, side, t, calm, from, to) {
    var out = {dx: 0, dy: 0, scale: 1, alpha: 1, flash: 0, solid: run.color || WHITE}, p, q;
    var mine = run.user === side.name, theirs = run.target === side.name;
    if (run.own === 'fx:sendout' && mine) {                 // coming out: growing from small, with a flash
      p = clamp01(t / OWN['fx:sendout']);
      if (calm) out.alpha = p;
      else {
        out.scale = 0.1 + 0.9 * overshoot(p);
        out.alpha = Math.min(1, p * 4);
      }
      out.flash = Math.max(0, 1 - t / 0.25);
    } else if (run.own === 'fx:withdraw' && mine) {         // going back: shrinking
      p = clamp01(t / OWN['fx:withdraw']);
      out.scale = calm ? 1 : 1 - 0.92 * easeIn(p);
      out.alpha = 1 - (calm ? p : 0.7 * easeIn(p));
    } else if (run.own === 'fx:faint' && mine) {            // fainting: sinking and fading
      p = clamp01(t / OWN['fx:faint']);
      out.dy = calm ? 0 : easeIn(p) * side.sprite.height * side.scale * 0.3;
      out.alpha = 1 - easeIn(p);
    } else if (run.own === 'fx:hit') {
      if (mine && !calm) {                                  // at the other one, and back
        p = t < 0.15 ? easeInOut(t / 0.15) : t < 0.25 ? 1 : 1 - easeInOut(clamp01((t - 0.25) / 0.25));
        out.dx = (to[0] - from[0]) * 0.22 * p;
        out.dy = (to[1] - from[1]) * 0.22 * p;
      } else if (theirs && t >= HIT_AT) {                   // struck: a flash, a shake
        q = clamp01((t - HIT_AT) / 0.25);
        out.flash = q < 0.2 || (q >= 0.4 && q < 0.6) ? 1 : 0;
        if (!calm) out.dx = (1 - q) * 7 * Math.sin(q * Math.PI * 6);
      }
    } else if (mine) {                                      // a status, the weather: a glow in the move's colour
      p = clamp01(t / (run.length / 1000));
      out.flash = Math.sin(Math.PI * p) * 0.5;
    }
    return out;
  }

  // the EFFECT_SCALE of a stage whose drawing space is ``w`` wide: a fixed multiple drew a phone's tall field
  // at desk size (the user's word 2026-12-21), so the multiple follows the field (600 is the desk's)
  function effectScale(w) { return EFFECT_SCALE * w / 600; }

  // Poké Ball animation state for ``fx:sendout`` and ``fx:withdraw`` steps (null otherwise or when ``calm``).
  function ball(run, side, t, calm, w, h) {
    if (calm || !run || run.user !== side.name) return null;
    var own = run.own, tx, ty, fromLeft, edgeX, p, q, x, y, bx, by, k;
    if (own !== 'fx:sendout' && own !== 'fx:withdraw') return null;
    k = w / 600;                                   // the ball's own sizes follow the field like the clips do
    tx = side.place[0];
    ty = side.place[1];
    fromLeft = side.name === 'my';
    edgeX = fromLeft ? -16 * k : w + 16 * k;
    if (own === 'fx:sendout') {
      p = clamp01(t / OWN['fx:sendout']);
      if (p >= 0.8) return null;
      if (p < 0.35) {
        q = p / 0.35;
        x = edgeX + (tx - edgeX) * q;
        y = (ty - 40 * k) + 40 * k * q - 4 * 52 * k * q * (1 - q);
        return {x: x, y: y, r: 12 * k, angle: q * 540 * (fromLeft ? 1 : -1), alpha: 1, burst: null, beam: null, k: k};
      }
      q = (p - 0.35) / 0.45;
      return {x: tx, y: ty, r: 12 * k * (1 + 0.3 * q), angle: 0, alpha: Math.max(0, 1 - q * 1.4),
              burst: {r: 10 * k + 44 * k * easeOut(q), alpha: (1 - q) * 0.85}, beam: null, k: k};
    }
    p = clamp01(t / OWN['fx:withdraw']);
    bx = fromLeft ? tx - 68 * k : tx + 68 * k;
    by = ty - 36 * k;
    if (p < 0.6) {
      q = p / 0.6;
      return {x: bx, y: by, r: 12 * k, angle: 0, alpha: Math.min(1, q * 3), burst: null,
              beam: {x0: bx, y0: by, x1: tx, y1: ty, alpha: (1 - 0.3 * q) * 0.75}, k: k};
    }
    q = (p - 0.6) / 0.4;
    x = bx + (edgeX - bx) * q;
    y = by - 12 * k * q;
    return {x: x, y: y, r: 12 * k, angle: q * 240 * (fromLeft ? -1 : 1), alpha: Math.max(0, 1 - q),
            burst: null, beam: null, k: k};
  }

  // the lines of a beat in the order they were told (what the log shows without animations)
  function lines(beat) {
    var out = [];
    (beat.parts || []).forEach(function (part) {
      var items = part.lines ? part.lines : (part.start || []).concat(part.hit || [], part.end || []);
      items.forEach(function (item) {
        if (item[0] === 'log') out.push(item[1]);
      });
    });
    return out;
  }

  // ---- where things stand --------------------------------------------------------------------

  // how big a picture of ``w x h`` pixels is shown to fit a zone: as SPRITE_SCALE, less where it does not
  // fit in the part of the zone a Pokémon takes up at most (ZONE_SHARE)
  function fit(zoneW, zoneH, w, h) {
    return Math.min(SPRITE_SCALE, ZONE_SHARE * zoneW / Math.max(w, 1), ZONE_SHARE * zoneH / Math.max(h, 1));
  }

  // Where the plates of a Pokémon stand whose top-most drawn pixel is ``top`` pixels under the field's top:
  // the tops of its badges, its name and its HP bar, in the field's own coordinates (the backdrop's box).
  function plateTops(top) {
    var hp = top - PLATE_GAP - PLATE_BAR, shift = Math.max(0, PLATE_TOP - (hp - 2 * PLATE_STEP));
    return [hp - 2 * PLATE_STEP + shift, hp - PLATE_STEP + shift, hp + shift];
  }

  // the first row any frame of a sprite (w x h, RGBA) draws on: many have empty rows over the Pokémon
  // (a bird in flight: 60 of its 190), and what stands over a Pokémon is placed from what is drawn
  function inkTop(w, h, frames) {
    var top = h, f, x, y, data;
    for (f = 0; f < frames.length && top > 0; f++) {
      data = frames[f];
      for (y = 0; y < top; y++) {
        for (x = 3; x < w * 4; x += 4) {
          if (data[y * w * 4 + x]) { top = y; break; }
        }
      }
    }
    return top;
  }

  // The animation's own 512 x 384 screen on the field.  ``user`` and ``target`` are where the two Pokémon
  // stand (their centres); ``screen(x, y)`` where a point of that screen lies (a cel focused on the screen
  // alone).  ``at(x, y, focus)`` is where a cel of the clip stands; ``mirror``: the user is to the right
  // of the target, so the pictures between the two go the other way (Essentials mirrors those of such a
  // clip).  With ``home`` one Pokémon is both the user and the target (a common animation, a move made on
  // the user itself) every cel keeps its distance from the slot it was made for: a Pokémon's cel from
  // its own slot (``pattern`` -1 the user's, -2 the target's), a picture focused on the target from the
  // target's and any other from the user's (what was made for "the two of them" lies by the user too: a glow
  // drawn on it is shown there, not a screen away).  The distance is the clip's own, shown at the field's
  // size (``screen`` says the ratio, pending issue 129: the offsets used to keep the clip's pixels whatever
  // the field's size, and scattered past the Pokémon on a phone).  Without ``home`` the clip's line is laid
  // from the user's slot to the target's, reversed when the target stands to the user's left (``mirror``).
  // The two Pokémon the clip poses ride the line; a picture focused on one Pokémon alone (focus 1 and 2)
  // keeps its distance from that Pokémon's own place at the field's size, never flipped -- Essentials lays
  // those out by the slot they were made for, and a flame drawn under the target stays under it however the
  // line runs (pending issue 128: fitting the line to a reversed pair of places turned those offsets upside
  // down); the pictures between the two (focus 3) ride the line, as before.
  function mapper(user, target, home, screen) {
    screen = screen || function (x, y) { return [x, y]; };
    var zero = screen(0, 0);
    function spread(x, y) {                    // the clip offset (x, y) at the field's size
      return [screen(x, y)[0] - zero[0], screen(x, y)[1] - zero[1]];
    }
    if (home) {
      return {mirror: false, screen: screen, at: function (x, y, focus, pattern) {
        if (focus === 4) return screen(x, y);
        var from = pattern < 0 ? (pattern === -1 ? USER : TARGET) : (focus === 1 ? TARGET : USER);
        var off = spread(x - from[0], y - from[1]);
        return [user[0] + off[0], user[1] + off[1]];
      }};
    }
    // one above the other rather than side by side (a phone): the line keeps some length, or the screen
    // of the clip would fold up.  Where an axis is clamped, the line no longer ends at the target's own
    // place; there the target's cel takes its stand on the target instead (as with ``home``), so a move's
    // animation stays on the Pokémon it is made on.
    var dx = target[0] - user[0], dy = target[1] - user[1];
    var xc = Math.abs(dx) < 64, yc = Math.abs(dy) < 32;
    var sx = (xc ? (dx < 0 ? -64 : 64) : dx) / (TARGET[0] - USER[0]);
    var sy = (yc ? (dy < 0 ? -32 : 32) : dy) / (TARGET[1] - USER[1]);
    return {mirror: sx < 0, screen: screen, at: function (x, y, focus, pattern) {
      if (focus === 4) return screen(x, y);
      if (pattern == null && (focus === 1 || focus === 2)) {   // a picture made for one Pokémon's place: by
        var slot = focus === 1 ? TARGET : USER;                // that place, at the field's size, whichever
        var place = focus === 1 ? target : user;               // way the line runs
        var off = spread(x - slot[0], y - slot[1]);
        return [place[0] + off[0], place[1] + off[1]];
      }
      var px = user[0] + (x - USER[0]) * sx, py = user[1] + (y - USER[1]) * sy;
      if (pattern === -2) {
        if (xc) px = target[0] + spread(x - TARGET[0], 0)[0];
        if (yc) py = target[1] + spread(0, y - TARGET[1])[1];
      }
      return [px, py];
    }};
  }

  // over what a cel that is not a Pokémon is drawn (pbSpriteSetAnimFrame): behind everything (10), in
  // front of everything (80), just behind or just in front of the Pokémon it is focused on.  ``user`` and
  // ``target`` are the two sides (their ``z``).
  function layer(priority, focus, user, target) {
    var on = focus === 1 ? target : focus === 2 ? user : null;
    if (priority === 0) return 10;
    if (priority === 2) return on ? on.z - 1 : 20;
    if (priority === 3) return on ? on.z + 1 : 80;
    return 80;
  }

  // The state of the two planes of a clip (a colour or a picture over the whole field, behind everything
  // and in front of it), frame by frame, as PBAnimation#playTiming leaves them: a timing sets one at its
  // frame, and one that moves it goes from where it was then to where it says over its duration.
  function planeStates(timings, frames) {
    var states = [], f, i, t, duration, from, fraction, one, k;
    var blank = function () {
      return {picture: null, x: 0, y: 0, opacity: 0, colour: [0, 0, 0, 0], colourOpacity: 0, moves: null};
    };
    var state = {bg: blank(), fg: blank()};
    for (f = 0; f < frames; f++) {
      for (i = 0; i < timings.length; i++) {             // the moves that are on the go
        t = timings[i];
        duration = t[2] === 'move' ? (t[3] || 0) : 0;
        if (duration <= 0 || t[0] > f || t[0] + duration < f) continue;      // its last frame included
        one = state[t[1]];
        from = one.moves ? one.moves[i] : null;
        if (!from) continue;
        fraction = (f - t[0]) / duration;
        if (one.picture === null) {
          if (t[4] !== null && t[4] !== undefined) one.colourOpacity = from.opacity + (t[4] - from.opacity) * fraction;
        } else {
          if (t[5] !== null && t[5] !== undefined) one.x = from.x - ((t[5] - from.x) * fraction);
          if (t[6] !== null && t[6] !== undefined) one.y = from.y - ((t[6] - from.y) * fraction);
          if (t[4] !== null && t[4] !== undefined) one.opacity = from.opacity + (t[4] - from.opacity) * fraction;
        }
        if (t[7]) {
          for (k = 0; k < 4; k++) one.colour[k] = from.colour[k] + (t[7][k] - from.colour[k]) * fraction;
        }
      }
      for (i = 0; i < timings.length; i++) {             // what this frame starts
        t = timings[i];
        if (t[0] !== f) continue;
        one = state[t[1]];
        if (t[2] === 'set') {
          if (t[3]) {
            one.picture = t[3];
            one.x = -(t[5] || 0);
            one.y = -(t[6] || 0);
            one.opacity = t[4] || 0;
            one.colour = t[7].slice();
            one.colourOpacity = 0;
          } else {
            one.picture = null;
            one.opacity = 0;
            one.colour = t[7].slice();
            one.colourOpacity = t[4] || 0;
          }
        } else if (t[2] === 'move' && (t[3] || 0) > 0) {
          one.moves = one.moves || {};
          one.moves[i] = {x: one.x, y: one.y, opacity: one.picture === null ? one.colourOpacity : one.opacity,
                          colour: one.colour.slice()};
        }
      }
      states.push({bg: copyPlane(state.bg), fg: copyPlane(state.fg)});
    }
    return states;
  }

  function copyPlane(one) {
    return {picture: one.picture, x: one.x, y: one.y, opacity: one.opacity,
            colour: one.colour.slice(), colourOpacity: one.colourOpacity};
  }

  // ---- the catalog and its files -------------------------------------------------------------

  function Store(base) {
    this.base = base;
    this.index = {clips: {}, moves: {}, commons: {}};
    this.loading = null;
    this.files = {};                // fetched bytes, once
    this.pictures = {};             // sheets and planes as images, once
    this.clips = {};                // what a clip needs to play, once; the oldest let go of over CLIPS_KEPT
    this.kept = [];
    this.sprites = {};              // the frames of the sprites (PBE.gif.decode)
    this.decoded = {};              // the sounds, as Web Audio has them
    this.audio = null;              // the Sound that plays them
  }

  Store.prototype.ready = function () {
    var self = this;
    if (!this.loading) {
      this.loading = root.fetch(this.base + 'index.json').then(function (r) { return r.json(); }).then(
        function (index) { if (index && index.clips) self.index = index; return self; },
        function () { return self; });
    }
    return this.loading;
  };

  Store.prototype.bytes = function (path) {
    if (!this.files[path]) {
      this.files[path] = root.fetch(this.base + path).then(function (r) {
        if (!r.ok) throw new Error('the server answered ' + r.status);
        return r.arrayBuffer();
      });
      this.files[path].catch(function () {});
    }
    return this.files[path];
  };

  Store.prototype.picture = function (path) {
    if (!this.pictures[path]) {
      this.pictures[path] = this.bytes(path).then(function (buffer) {
        return root.createImageBitmap ? root.createImageBitmap(new root.Blob([buffer])) : loadPicture(buffer);
      });
      this.pictures[path].catch(function () {});
    }
    return this.pictures[path];
  };

  function loadPicture(buffer) {
    return new root.Promise(function (resolve, reject) {
      var url = root.URL.createObjectURL(new root.Blob([buffer])), img = new root.Image();
      img.onload = function () { root.URL.revokeObjectURL(url); resolve(img); };
      img.onerror = function () { root.URL.revokeObjectURL(url); reject(new Error('not a picture')); };
      img.src = url;
    });
  }

  // what was loaded before there was sound (a browser lets it be made once the page was touched): again
  Store.prototype.forget = function () {
    this.clips = {};
    this.kept = [];
    this.decoded = {};
  };

  function canvas(w, h) {
    var c = root.document.createElement('canvas');
    c.width = Math.max(1, Math.round(w));
    c.height = Math.max(1, Math.round(h));
    return c;
  }

  // The cells of a sheet with the numbers in ``patterns``: each the 192 x 192 picture at its number, cut
  // to what it draws (``{picture, left, top}``: where the cut lies from the cell's top-left corner).
  function cut(image, patterns) {
    var whole = canvas(image.width, image.height), ctx = whole.getContext('2d'), out = {};
    var w = whole.width, h = whole.height, data, p, left, top, right, bottom, x0, y0, x1, y1, x, y, cutW, cutH, part, i, row, c;
    ctx.drawImage(image, 0, 0);
    data = ctx.getImageData(0, 0, w, h).data;
    for (p = 0; p < patterns.length; p++) {
      left = (patterns[p] % 5) * CELL;
      top = Math.floor(patterns[p] / 5) * CELL;
      right = Math.min(left + CELL, w);
      bottom = Math.min(top + CELL, h);
      x0 = right;
      y0 = bottom;
      x1 = left - 1;
      y1 = top - 1;
      for (y = top; y < bottom; y++) {
        for (x = left; x < right; x++) {
          if (!data[(y * w + x) * 4 + 3]) continue;
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
      if (x1 < x0) { x0 = left; y0 = top; x1 = left; y1 = top; }       // an empty cell
      cutW = x1 - x0 + 1;
      cutH = y1 - y0 + 1;
      part = new root.ImageData(cutW, cutH);
      for (row = 0; row < cutH; row++) {
        for (i = 0; i < cutW * 4; i++) part.data[row * cutW * 4 + i] = data[((y0 + row) * w + x0) * 4 + i];
      }
      c = canvas(cutW, cutH);
      c.getContext('2d').putImageData(part, 0, 0);
      out[patterns[p]] = {picture: c, left: x0 - left, top: y0 - top, shades: {}};
    }
    return out;
  }

  // What is needed to play a clip: its frames, the cells its frames draw, the state of its planes frame
  // by frame and its sounds decoded.  Null when a file of it cannot be had.
  Store.prototype.clip = function (id) {
    var self = this;
    if (this.clips[id]) {
      this.kept.splice(this.kept.indexOf(id), 1);
      this.kept.push(id);
      return this.clips[id];
    }
    var loading = root.fetch(this.base + 'clips/' + id.replace(':', '-') + '.json').then(function (r) {
      if (!r.ok) throw new Error('the server answered ' + r.status);
      return r.json();
    }).then(function (clip) {
      var patterns = {}, planes = [], pictures = {}, sounds = [], actors = {'-1': false, '-2': false};
      clip.frames.forEach(function (frame) {
        frame.forEach(function (cel) {
          if (cel === null) return;
          if (cel[PATTERN] >= 0) patterns[cel[PATTERN]] = true;
          else actors[cel[PATTERN]] = true;
        });
      });
      clip.timing.forEach(function (t) {
        if (t[1] === 'se') sounds.push(self.sound(t[2]));
        else if (t[2] === 'set' && t[3] && !(t[3] in pictures)) {
          pictures[t[3]] = null;
          planes.push(self.picture(t[3]).then((function (file) {
            return function (image) { pictures[file] = image; };
          }(t[3])), function () {}));
        }
      });
      var sheet = clip.sheet ? self.picture(clip.sheet).then(function (image) {
        return cut(image, Object.keys(patterns));
      }) : root.Promise.resolve({});
      return root.Promise.all([sheet, root.Promise.all(sounds), root.Promise.all(planes)]).then(function (got) {
        var timings = clip.timing.map(function (t) {
          if (t[1] === 'se') return t;
          if (t[2] === 'set') return [t[0], t[1], 'set', t[3] ? pictures[t[3]] : null, t[4], t[5], t[6], t[7]];
          return t;
        });
        var cues = [], k = 0;
        timings.forEach(function (t) {
          if (t[1] === 'se') cues.push([t[0], got[1][k++], t[3], t[4]]);    // frame, sound, volume, pitch
        });
        return {id: id, n: clip.frames.length, frames: clip.frames, cells: got[0], actors: actors,
                planes: planeStates(timings, clip.frames.length), cues: cues,
                keep: (self.index.clips[id] || {}).keep || null};      // how it stays on the field (index.json)
      });
    });
    this.clips[id] = loading.catch(function () { delete self.clips[id]; return null; });
    this.kept.push(id);
    while (this.kept.length > CLIPS_KEPT) delete this.clips[this.kept.shift()];
    return this.clips[id];
  };

  // The frames of a sprite (assets/pkm/<file>: the window's name for it, pkm/back/ included for the
  // player's own), as PBE.gif.decode gives them with the time each ends at.  Rejected when the file is
  // no GIF (a few of the assets' back sprites are not).
  Store.prototype.sprite = function (file) {
    if (!this.sprites[file]) {
      this.sprites[file] = root.fetch('assets/pkm/' + encodeURIComponent(file)).then(function (r) {
        if (!r.ok) throw new Error('the server answered ' + r.status);
        return r.arrayBuffer();
      }).then(function (buffer) {
        var gif = PBE.gif.decode(new Uint8Array(buffer));
        var sprite = {width: gif.width, height: gif.height, ends: [], frames: [], pictures: [], shades: {}};
        var total = 0;
        gif.frames.forEach(function (frame) {
          total += frame.delay || 40;
          sprite.ends.push(total);
          sprite.frames.push(frame.data);
        });
        sprite.top = inkTop(gif.width, gif.height, sprite.frames);     // what is drawn of it starts here
        return sprite;
      });
      this.sprites[file].catch(function () {});
    }
    return this.sprites[file];
  };

  // a sound of the assets as Web Audio has it (null when it cannot be had, or made, yet)
  Store.prototype.sound = function (file) {
    var self = this, audio = this.audio;
    if (!(file in this.decoded)) {
      this.decoded[file] = audio && audio.ctx ? this.bytes(file).then(function (buffer) {
        return audio.decode(buffer);
      }).catch(function () { return null; }) : root.Promise.resolve(null);
    }
    return this.decoded[file];
  };

  // the clips a battle is likely to play next: the moves of the two Pokémon on the field, and the
  // common ones the events play
  Store.prototype.prefetch = function (state) {
    var self = this, moves = this.index.moves || {}, commons = this.index.commons || {}, ids = [];
    ['my_team', 'foe_team'].forEach(function (name) {
      var team = state && state[name], pivot = team && team.pkms ? team.pkms[team.pivot] : null;
      (pivot && pivot.moves || []).forEach(function (move) {
        var key = move && PBE.format ? PBE.format.moveKey(move.name) : null, entry = key ? moves[key] : null;
        if (entry) ids.push(entry.move, entry.opp);
      });
    });
    ['statup', 'statdown', 'healthup', 'healthdown', 'burn', 'poison', 'toxic', 'sleep', 'paralysis',
     'frozen', 'confusion'].forEach(function (name) {
      if (commons[name]) ids.push(commons[name]);
    });
    ['weather', 'terrain'].forEach(function (name) {           // and what stays on the field
      var key = state && state.env && state.env[name] && FIELD[state.env[name].name];
      if (key) ids.push(key);
    });
    ids.forEach(function (id) { if (id) self.clip(id); });
  };

  // ---- the sounds ----------------------------------------------------------------------------

  function Sound(store) {
    this.store = store;
    this.ctx = null;
    this.on = true;                 // the "Sound" box
  }

  // A context is made once the page has been touched: before that a browser keeps it silent.
  Sound.prototype.unlock = function () {
    var fresh = !this.ctx;
    if (!this.ctx && root.AudioContext) {
      try { this.ctx = new root.AudioContext(); } catch (e) { this.ctx = null; }
    }
    if (!this.ctx) return;
    if (this.ctx.state === 'suspended' && this.ctx.resume) this.ctx.resume().catch(function () {});
    if (fresh && this.ctx.state === 'running') this.store.forget();      // what was loaded without sound: again
  };
  Sound.prototype.decode = function (buffer) {
    return this.ctx.decodeAudioData(buffer);       // a promise
  };
  Sound.prototype.play = function (data, volume, pitch) {
    if (!this.on || !this.ctx || !data || this.ctx.state !== 'running') return;
    var src = this.ctx.createBufferSource(), gain = this.ctx.createGain();
    src.buffer = data;
    src.playbackRate.value = (pitch === undefined || pitch === null ? 100 : pitch) / 100;
    gain.gain.value = (volume === undefined || volume === null ? 100 : volume) / 100 * 0.6;
    src.connect(gain);
    gain.connect(this.ctx.destination);
    src.start();
  };

  // ---- pictures: the frames of a sprite and the cells of a clip, as they are tinted -----------------

  // RGSS turns a sprite's pixels by its tone (``[r, g, b, gray]``: the colour channels are moved by the
  // first three and the picture fades to grey by the fourth) and pulls them toward its colour
  // (``[r, g, b, alpha]``: a channel moves toward the colour's, by no more than half the way there).
  // With ``solid`` every opaque pixel takes that colour (a flash).
  function shade(source, tone, color, solid) {
    var c = canvas(source.width, source.height), ctx = c.getContext('2d'), d, i, r, g, b, luma, k, a, v;
    ctx.drawImage(source, 0, 0);
    d = ctx.getImageData(0, 0, c.width, c.height);
    for (i = 0; i < d.data.length; i += 4) {
      if (!d.data[i + 3]) continue;
      if (solid) {
        d.data[i] = solid[0];
        d.data[i + 1] = solid[1];
        d.data[i + 2] = solid[2];
        continue;
      }
      r = d.data[i];
      g = d.data[i + 1];
      b = d.data[i + 2];
      if (tone) {
        luma = 0.299 * r + 0.587 * g + 0.114 * b;
        k = 1 - tone[3] / 255;
        r = (r - luma) * k + luma + tone[0];
        g = (g - luma) * k + luma + tone[1];
        b = (b - luma) * k + luma + tone[2];
      }
      if (color && color[3]) {
        a = color[3] / 255;
        v = toward(r, color[0]);
        r += (v - r) * a;
        v = toward(g, color[1]);
        g += (v - g) * a;
        v = toward(b, color[2]);
        b += (v - b) * a;
      }
      d.data[i] = r < 0 ? 0 : r > 255 ? 255 : r;
      d.data[i + 1] = g < 0 ? 0 : g > 255 ? 255 : g;
      d.data[i + 2] = b < 0 ? 0 : b > 255 ? 255 : b;
    }
    ctx.putImageData(d, 0, 0);
    return c;
  }

  // where a channel of ``c`` lies after it moved toward ``v`` (RGSS: by no more than half the way)
  function toward(c, v) {
    var d = Math.min(Math.abs(c - v), 127.5);
    return c > v ? v + d : v - d;
  }

  // the frame ``i`` of a sprite as a canvas (made once), in the colour of every opaque pixel (a flash),
  // or as the tone and the colour of a cel make it
  function pictureOf(sprite, i) {
    if (!sprite.pictures[i]) {
      var c = canvas(sprite.width, sprite.height);
      c.getContext('2d').putImageData(new root.ImageData(sprite.frames[i], sprite.width, sprite.height), 0, 0);
      sprite.pictures[i] = c;
    }
    return sprite.pictures[i];
  }

  function solidOf(sprite, i, rgb) {
    var key = 's' + rgb.join(',');
    if (!sprite.shades[key]) sprite.shades[key] = [];
    if (!sprite.shades[key][i]) sprite.shades[key][i] = shade(pictureOf(sprite, i), null, null, rgb);
    return sprite.shades[key][i];
  }

  function shadeOf(sprite, i, tone, color) {
    var key = tone ? tone.join(',') : '-';
    key += color ? '/' + color.join(',') : '/';
    if (!sprite.shades[key]) sprite.shades[key] = [];
    if (!sprite.shades[key][i]) sprite.shades[key][i] = shade(pictureOf(sprite, i), tone, color, null);
    return sprite.shades[key][i];
  }

  // the tone and the colour a cel gives its picture (null when it gives none)
  function tone(cel) {
    return cel[TGRAY] || cel[TR] || cel[TG] || cel[TB] ? [cel[TR], cel[TG], cel[TB], cel[TGRAY]] : null;
  }

  function color(cel) {
    return cel[CA] ? [cel[12], cel[13], cel[14], cel[CA]] : null;
  }

  function cellPicture(cell, tint, paint) {
    if (!tint && !paint) return cell.picture;
    var key = (tint ? tint.join(',') : '-') + '/' + (paint ? paint.join(',') : '-');
    if (!cell.shades[key]) cell.shades[key] = shade(cell.picture, tint, paint, null);
    return cell.shades[key];
  }

  // How a picture is scaled onto the screen, a pixel of which is ``device`` of the canvas's units: ``0``
  // nearest (a whole number of pixels each); ``1`` smoothly as it is; or its pixels put out so many times
  // each (``2`` or more) and then smoothly by less than that -- as sharp as nearest where the scale lies
  // between whole numbers (1.62, as the Pokémon are shown), and no pixel a pixel wider than its neighbours.
  // A picture that is not ``sharp`` (the pictures of a clip), one turned, one not as wide as tall, or one
  // made smaller than its pixels is scaled smoothly as it is.
  function sampling(zoomX, zoomY, angle, device, sharp) {
    var shown = zoomX * (device || 1);
    if (!sharp || zoomX !== zoomY || shown < 1 || angle % 360) return 1;
    return Math.abs(shown - Math.round(shown)) < 0.02 ? 0 : Math.max(2, Math.ceil(shown));
  }

  // the device pixels in a unit of the canvas's units where it is now
  function pixelsOf(ctx) {
    var m = ctx.getTransform ? ctx.getTransform() : null;
    return m && m.d ? Math.abs(m.d) : 1;
  }

  var scratch = null;               // the picture put out (``spread``), one for all

  // ``picture`` with each of its pixels ``by`` times as wide and tall, nearest, at the top-left of the
  // scratch canvas: ``{canvas, width, height}``.  The canvas is one for all and never grows smaller, so
  // only its part ``width x height`` is the picture -- what a picture put out before it left beside it
  // is not (drawPicture draws that part alone).  A canvas used until the next picture is put out: drawn
  // from at once.
  function spread(picture, by) {
    var w = picture.width * by, h = picture.height * by, ctx;
    if (!scratch) scratch = canvas(1, 1);
    if (scratch.width < w) scratch.width = w;
    if (scratch.height < h) scratch.height = h;
    ctx = scratch.getContext('2d');
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(picture, 0, 0, w, h);
    return {canvas: scratch, width: w, height: h};
  }

  // ``picture`` (a canvas) drawn with the point ``offX, offY`` from its top-left (its centre by default)
  // at (x, y): scaled, turned (degrees, counter-clockwise as RGSS turns a sprite), mirrored, at ``alpha``
  // and in ``blend`` (1: added to what is there, 2: taken from it).  ``sharp``: its pixels are kept square
  // (``sampling``).  A picture that is turned and mirrored is mirrored first, as RGSS mirrors a sprite's
  // bitmap and then turns the sprite: what it shows points the other way round.
  function drawPicture(ctx, picture, x, y, zoomX, zoomY, angle, mirror, alpha, blend, sharp, offX, offY) {
    var how = sampling(zoomX, zoomY, angle, pixelsOf(ctx), sharp), put = null;
    if (zoomX <= 0 || zoomY <= 0 || alpha <= 0) return;
    if (how > 1) {
      put = spread(picture, how);
      picture = put.canvas;
      zoomX /= how;
      zoomY /= how;
      if (offX !== undefined) offX *= how;
      if (offY !== undefined) offY *= how;
    }
    ctx.save();
    ctx.globalAlpha = Math.min(1, alpha);
    ctx.globalCompositeOperation = blend === 1 ? 'lighter' : blend === 2 ? 'difference' : 'source-over';
    ctx.translate(x, y);
    if (angle % 360) ctx.rotate(-angle * Math.PI / 180);
    if (mirror) ctx.scale(-1, 1);
    ctx.scale(zoomX, zoomY);
    ctx.imageSmoothingEnabled = how !== 0;
    if (put) {                                        // only what was put out, not the rest of the canvas
      ctx.drawImage(picture, 0, 0, put.width, put.height,
                    offX === undefined ? -put.width / 2 : offX, offY === undefined ? -put.height / 2 : offY,
                    put.width, put.height);
    } else {
      ctx.drawImage(picture, offX === undefined ? -picture.width / 2 : offX,
                    offY === undefined ? -picture.height / 2 : offY);
    }
    ctx.restore();
  }

  // ---- the stage: the canvas over the field ---------------------------------------------------

  function Side(name, z, label) {
    this.name = name;
    this.z = z;
    this.label = label;
    this.file = '';                // the sprite as the window names it (pkm/<name>.gif); '': none
    this.sprite = null;            // its frames, once they are read
    this.zone = [0, 0, 0, 0];      // where it may stand: left, top, width, height
    this.place = [0, 0];           // its centre
    this.scale = 1;
    this.top = null;               // the top of what is drawn of it (the field's coordinates; null: nothing yet)
    this.picture = label.querySelector('img');    // the page's own picture of it, shown where its file is no GIF
    this.started = 0;              // when its animation was started
    this.gone = false;             // it went back, or fainted: not drawn as it rests until another sprite is set
  }

  function Stage(holder, store, labels) {
    this.holder = holder;
    this.store = store;
    this.ctx = holder.getContext('2d');
    this.w = 0;
    this.h = 0;
    this.dpr = 1;
    this.origin = [0, 0];          // where the backdrop's box lies from the canvas's top-left corner
    this.view = null;              // the canvas's box in the backdrop's own coordinates [left, top, right, bottom] while it
                                   // is the field's room (``room``); else null: the backdrop's box is what is drawn over
    this.size = [0, 0];            // the canvas's own box, in the field's pixels (Stage.layout)
    this.room = false;             // the canvas is the field's whole room (a theme's arena, on a desk: ``cover``)
    this.offset = [0, 0];          // and from the window's top-left corner (the plates are told from it)
    this.plate_frame = labels.plate_frame || null;  // the field (ClientUI.byId('field')): what its plates are placed in
    this.told = null;              // what is told whenever a side is fitted again (Player: where the plates stand)
    this.on = false;
    this.run = null;               // the step being played
    this.handle = null;            // the frame asked of the browser
    this.sides = {my: new Side('my', MY_Z, labels.my), foe: new Side('foe', FOE_Z, labels.foe)};
    this.backdrop = holder.parentNode ? holder.parentNode.querySelector('img') : null;   // the page's own picture of the field
    this.layers = [];              // what stays on the field: the weather, the terrain (field)
    this.kept = '';                // the clips they come from, as they are now
    this.blows = [];               // the blows the camera is still moved by (struck)
    this.tints = {};               // the Pokémon a move just landed on, and the move's colour
    this.calm = false;             // the one watching asked for less motion (Player)
  }

  Stage.prototype.wake = function () {
    var self = this;
    if (this.handle !== null || !this.on) return;
    this.handle = root.requestAnimationFrame(function frame(now) {
      self.handle = null;
      if (!self.on) return;
      self.handle = root.requestAnimationFrame(frame);       // asked first: one bad frame ends none
      self.frame(now);
    });
  };

  // Where the field is (the canvas covers the backdrop and a little beyond, client.css) and where each Pokémon
  // may stand (its pivot's box, client.css): looked at again whenever the window is laid out again.  The
  // places are told from the backdrop's box, as the page's own picture of the field fills it.  The pivots
  // are the window's own (``labels``: the window looks them up in its element, ClientUI.byId -- several
  // windows may be on the page, each with an element of the same ids).
  Stage.prototype.layout = function () {
    var holder = this.holder, rect = holder.getBoundingClientRect(), self = this, box, ratio, dpr, want, tall, win, after;
    if (!rect.width || !holder.clientWidth) return;
    ratio = rect.width / holder.clientWidth;            // the scale of the window on the screen
    after = this.cover(PBE.arena && PBE.arena.room ? PBE.arena.room(holder) : null, ratio);   // the field's room, where it is one
    if (after) rect = after;
    this.size = [rect.width / ratio, rect.height / ratio];      // the canvas's own box, in the field's pixels
    box = this.backdrop ? this.backdrop.getBoundingClientRect() : rect;
    if (!box.width || !box.height) box = rect;
    this.w = box.width / ratio;
    this.h = box.height / ratio;
    this.origin = [(box.left - rect.left) / ratio, (box.top - rect.top) / ratio];
    if (this.plate_frame) {
      // The backdrop's top left from where the field's plates are placed (the field: the canvas scaled with them,
      // 2026-12-12 -- it was the window's own element when the window itself was the canvas), in the field's own pixels.
      win = this.plate_frame.getBoundingClientRect();
      this.offset = [(box.left - win.left) / ratio, (box.top - win.top) / ratio];
    }
    // what of the canvas is drawn over: its own box where it is the room (the backdrop's box with what stands beside
    // it), the backdrop's box where it is the backdrop and its bleed (the bleed is clipped: client.css #bg)
    this.view = this.room ? [-this.origin[0], -this.origin[1], this.size[0] - this.origin[0], this.size[1] - this.origin[1]] : null;
    dpr = Math.min(2, root.devicePixelRatio || 1);
    want = Math.round(holder.clientWidth * dpr);
    tall = Math.round(holder.clientHeight * dpr);
    if (holder.width !== want || holder.height !== tall) {
      holder.width = want;
      holder.height = tall;
    }
    this.dpr = holder.width / holder.clientWidth;
    ['my', 'foe'].forEach(function (name) {
      var at = self.sides[name].label.getBoundingClientRect(), side = self.sides[name];
      side.zone = [(at.left - box.left) / ratio, (at.top - box.top) / ratio, at.width / ratio, at.height / ratio];
      side.place = placeOf(side.zone, null, 0, 1);
      side.feet = feetOf(side.zone, document.documentElement.getAttribute('data-layout'), name);
    });
    this.fit();
  };

  // The canvas as large as ``room`` -- the field's room, where web/arena.js says the canvas is to be the whole of
  // it -- or as the style sheet has it where there is none; said on its own style, in the field's own pixels (it
  // lies in #bg, scaled with the field: ``ratio`` is the scale of the field on the screen).  The canvas's box on the
  // screen once the page has laid it out again, or null where nothing was said.  Under a theme, on a desk, the room
  // is wider than the field (the scene stands on both sides of it) and the canvas is the room, not the backdrop with
  // its bleed: the scene, a weather and the wash of a terrain are drawn over all of it -- until 2026-12-23 only the
  // middle of the room was the canvas's, and a weather covered that middle alone (the user's word of 2026-12-22).
  // #bg does not clip it there and the room's own overflow does (web/arena.css)
  Stage.prototype.cover = function (room, ratio) {
    var holder = this.holder, box, bg, at, line, edge, x, y, wide, tall;
    if (room) {
      box = room.getBoundingClientRect();               // what the room shows of itself: within its border
      line = root.getComputedStyle ? root.getComputedStyle(room) : null;
      edge = function (side) { return parseFloat(line && line['border' + side + 'Width']) || 0; };
      x = box.left + edge('Left');
      y = box.top + edge('Top');
      wide = box.width - edge('Left') - edge('Right');
      tall = box.height - edge('Top') - edge('Bottom');
      bg = holder.offsetParent;
      if (bg && wide > 0 && tall > 0) {
        at = bg.getBoundingClientRect();
        holder.style.left = ((x - at.left - bg.clientLeft) / ratio) + 'px';
        holder.style.top = ((y - at.top - bg.clientTop) / ratio) + 'px';
        holder.style.width = (wide / ratio) + 'px';
        holder.style.height = (tall / ratio) + 'px';
        this.room = true;
        return holder.getBoundingClientRect();
      }
    } else if (this.room) {
      holder.style.left = holder.style.top = holder.style.width = holder.style.height = '';
      this.room = false;
      return holder.getBoundingClientRect();
    }
    return null;
  };

  // How big each side's Pokémon is shown, and where what is drawn of it starts: the sprite's box about the
  // place (Stage.layout), less the rows it has over its top-most pixel; a Pokémon whose file is no GIF is
  // the page's own picture of it, its size as it is, over the middle of the zone.  Where the side has a
  // ground (side.feet) the drawn centre stands so that the feet reach it -- they stood at the zone's middle
  // with it, and the small ones hung in the air.
  Stage.prototype.fit = function () {
    var self = this;
    ['my', 'foe'].forEach(function (name) {
      var side = self.sides[name], sprite = side.sprite, picture = side.picture;
      side.top = null;
      if (sprite) {
        side.scale = fit(side.zone[2], side.zone[3], sprite.width, sprite.height);
        side.place = placeOf(side.zone, side.feet, sprite.height, side.scale);
        side.top = side.place[1] + ((sprite.top || 0) - sprite.height / 2) * side.scale;
      } else {
        side.scale = 1;
        if (picture && picture.naturalHeight && side.label.classList.contains('plain')) {
          side.place = placeOf(side.zone, side.feet, picture.naturalHeight, 1);
          side.top = side.place[1] - picture.naturalHeight / 2;
        }
      }
    });
    if (this.told) this.told();
  };

  // The sprite of one side as the window shows it (``file``: what ClientUI._set_movie set; '': none)
  Stage.prototype.sprite = function (name, file) {
    var one = this.sides[name], self = this;
    if (one.file === file) return;
    one.file = file;
    one.sprite = null;
    one.gone = false;                 // another Pokémon: drawn again (it may have gone back or fainted before)
    one.started = root.performance.now();
    one.label.classList.remove('plain');
    this.fit();
    if (!file) return;
    this.store.sprite(file).then(function (sprite) {
      if (one.file !== file) return;
      one.sprite = sprite;
      one.started = root.performance.now();
      self.fit();
    }, function () {
      if (one.file !== file) return;
      one.label.classList.add('plain');                 // no GIF: the <img> shows what it can, as it did
      self.fit();
    });
  };

  // The sides whose Pokémon the two cels of a clip stand for: its cel of the user and its cel of the
  // target.  They are the step's user and target -- but not for an ``OppMove`` clip: that is made for the
  // other side's using the move, and is played as it was made, the two the other way round (as Essentials
  // plays it): what it draws at its user's place lands on the Pokémon the move is used on, and what it
  // draws at its target's place is the Pokémon using it.
  function actors(run) {
    var other = !!run.clip && String(run.clip.id || '').indexOf('oppmove:') === 0;
    return other ? [run.target || run.user, run.user] : [run.user, run.target || run.user];
  }

  // A step is played from now.  ``run`` is what Player made of it: ``{clip}`` (what Store.clip answered)
  // or ``{own}`` (a step the page draws itself), the sides ``user`` and ``target``, ``same`` when one
  // Pokémon is both, ``length`` in milliseconds and ``color`` ([r, g, b]).
  // How the animation's own screen lies on the field for a step whose clip's two cels stand for
  // ``user`` and ``target``; the map says which they are (``user`` and ``target``).
  Stage.prototype.mapping = function (user, target, same) {
    var self = this, map = mapper(this.place(user), this.place(target || user), same, function (x, y) {
      return [x * self.w / 512, y * self.h / 384];
    });
    map.user = user;
    map.target = target || user;
    return map;
  };

  Stage.prototype.play = function (run) {
    if (this.run && this.run.then) this.run.then();    // a step whose time was longer than its clip's (``then``): not kept waiting past the next one
    run.t0 = root.performance.now();
    run.t = 0;                      // the step's own time: ``speed`` times the time gone by
    run.speed = this.speed || 1;
    run.shown = -1;                 // the clip's frame whose sounds were played to
    if (run.clip) run.map = this.mapping.apply(this, actors(run).concat([run.same]));   // as its two cels stand for them
    this.run = run;
    this.wake();
  };

  // The step being played is over before its time (the window moved on): the field as it rests
  Stage.prototype.stop = function () {
    this.run = null;
  };

  Stage.prototype.place = function (name) {
    return this.sides[name] ? this.sides[name].place : [this.w / 2, this.h / 2];
  };

  // The camera now: ``{x, y, z, cx, cy}`` -- the field is shown moved by (x, y), scaled by ``z`` about (cx, cy).
  // It is what the blows not yet over add up to (``struck``).
  Stage.prototype.camera = function (now) {
    var out = {x: 0, y: 0, z: 1, cx: this.w / 2, cy: this.h / 2}, i, one, age;
    for (i = this.blows.length - 1; i >= 0; i--) {
      age = (now - this.blows[i].t0) / 1000;
      if (age >= BLOW_SECONDS) {
        this.blows.splice(i, 1);
        continue;
      }
      one = blow(age, this.blows[i].power, this.calm);
      out.x += one.x;
      out.y += one.y;
      if (one.z > 1) {                          // the latest heavy blow: toward the Pokémon it struck
        out.z = one.z;
        out.cx = this.blows[i].x;
        out.cy = this.blows[i].y;
        break;
      }
    }
    return out;
  };

  // A move landed on the Pokémon ``name``: by ``power`` (``powerOf``) the field shakes, a heavy blow has the
  // camera go in toward it, and it shows in the move's colour (``rgb``) for STRUCK seconds.
  Stage.prototype.struck = function (power, name, rgb) {
    var side = this.sides[name], now = root.performance.now();
    if (!side) return;
    if (power > 0) this.blows.push({t0: now, power: power, x: side.place[0], y: side.place[1]});
    if (rgb) this.tints[name] = {rgb: rgb, until: now + STRUCK * 1000 / (this.speed || 1)};
    this.wake();
  };

  // the colour the Pokémon ``name`` is shown in just now (struck), or null
  Stage.prototype.struckColor = function (name, now) {
    var tint = this.tints[name];
    if (!tint) return null;
    if (now >= tint.until) {
      delete this.tints[name];
      return null;
    }
    return tint.rgb;
  };

  // What stays on the field while a weather or a terrain lasts: ``weather`` and ``terrain`` are the engine's
  // names for them as the state of the battle tells them (null: none).  The look of each is the clip it opens
  // with (FIELD): frames of it over and over, and the planes of one frame kept, as fx/index.json says
  // (``keep``); nothing of it sounds.  Asked for whenever the window is set to a state (Player._field).
  Stage.prototype.field = function (weather, terrain) {
    var self = this, ids = [];
    if (weather && FIELD[weather]) ids.push(FIELD[weather]);
    if (terrain && FIELD[terrain]) ids.push(FIELD[terrain]);
    if (PBE.arena) PBE.arena.field(this.holder, terrain);   // under a theme the page washes the field's room with a terrain's colour (web/arena.js)
    if (ids.join(' ') === this.kept) return;
    this.kept = ids.join(' ');
    this.layers = ids.map(function (id) {
      var layer = {id: id, clip: null, t0: root.performance.now(), frame: 0, age: 0};
      self.store.clip(id).then(function (clip) {         // the clip as it is when it has come
        if (self.layers.indexOf(layer) >= 0) {
          layer.clip = clip;
          self.wake();
        }
      });
      return layer;
    });
    this.wake();
  };

  // the frame of its clip a layer shows now (the first of the ones gone over and over, and the next one each
  // frame's time, unless the one watching asked for less motion) and how many frames it has been on the field.
  // The time the browser gives a frame may be a little before the moment the layer was made (the time of
  // the first frame that is drawn after it): the layer is then no frames old, and shows its first.
  Stage.prototype._tick = function (layer, now) {
    var keep = layer.clip ? layer.clip.keep : null;
    layer.frame = keep && keep.loop ? keep.loop[0] : 0;
    layer.age = this.calm ? 0 : Math.max(0, Math.floor((now - layer.t0) / FRAME));
    if (keep && keep.loop && !this.calm) {
      layer.frame = keep.loop[0] + layer.age % (keep.loop[1] - keep.loop[0]);
    }
  };

  // A layer's planes (behind everything: ``bg``; in front: ``fg``) as they are kept, weaker by ``planes`` -- and of
  // a terrain, under a theme, none (web/arena.js: the page draws the terrain over the whole room, the canvas being
  // only its middle)
  Stage.prototype._layerPlane = function (ctx, layer, which) {
    var keep, one, soft;
    if (!layer.clip || !layer.clip.keep) return;
    keep = layer.clip.keep;
    if (keep.hold === undefined && !keep.tint) return;
    soft = PBE.arena && PBE.arena.soft(layer);          // under a theme a terrain is not the canvas's to draw (web/arena.js)
    if (soft < 0) return;
    if (keep.hold !== undefined) {
      one = layer.clip.planes[keep.hold][which];
      this.plane(ctx, {picture: one.picture, x: one.x + layer.age * (keep.scroll || 0), y: one.y, opacity: one.opacity,
                       colour: one.colour, colourOpacity: one.colourOpacity}, keep.planes || 1);
    }
    if (which === 'bg' && keep.tint) {
      ctx.fillStyle = 'rgba(' + keep.tint.join(',') + ')';
      this.fill(ctx);
    }
  };

  // a colour over all that is drawn over (``view``): a plane's colour, the tint of the rain
  Stage.prototype.fill = function (ctx) {
    var view = this.view || [0, 0, this.w, this.h];
    ctx.fillRect(view[0], view[1], view[2] - view[0], view[3] - view[1]);
  };

  // the cels of a layer's frame: what is not a Pokémon, weaker by LAYER
  Stage.prototype._layerCels = function (items, layer, now) {
    var frame, run, i;
    if (!layer.clip || !layer.clip.keep || !layer.clip.keep.loop) return;
    if (PBE.arena && PBE.arena.soft(layer) < 0) return;   // a terrain's frames are not drawn under a theme: rings on the ground are (web/arena.js)
    frame = layer.clip.frames[Math.min(layer.frame, layer.clip.n - 1)];
    run = {clip: layer.clip, map: this.mapping('my', 'foe', false), faint: LAYER};   // as a move of mine on the other one lies
    for (i = 0; i < frame.length; i++) this.cel(items, frame[i], run, now, {});
    // Where the canvas is wider than the field (a theme's room on a desk: ``cover``) the frames go on over what
    // stands beside the field: the same cels once more, the field's width out on either side (``view`` says how
    // far; they are drawn only where there is more of the canvas than the bleed the client's canvas always had)
    if (!this.view || this.view[0] >= -BLEED) return;
    for (i = 0; i < frame.length; i++) {
      this.cel(items, frame[i], {clip: run.clip, faint: LAYER, map: this._shifted(run.map, -this.w)}, now, {});
      this.cel(items, frame[i], {clip: run.clip, faint: LAYER, map: this._shifted(run.map, this.w)}, now, {});
    }
  };

  // a clip's map (``mapping``) with what it places moved ``dx`` along
  Stage.prototype._shifted = function (map, dx) {
    return {at: function (x, y, focus, pattern) { var pt = map.at(x, y, focus, pattern); return [pt[0] + dx, pt[1]]; },
            user: map.user, target: map.target, mirror: map.mirror};
  };

  // the page's own picture of the field, as its <img> showed it: filling the backdrop's box, and a little
  // larger while the camera is moved, that no edge of the canvas be left bare.  Where the picture is not the box's
  // own shape (a theme's arena: web/arena.js says so on the picture with ``_focus``), the <img> shows a window of
  // it (object-fit: cover) and the same window is drawn here -- the cut PBE.arena.cover works out
  Stage.prototype._backdrop = function (ctx, cam) {
    var s = 1 + 2 * Math.max(Math.abs(cam.x), Math.abs(cam.y)) / Math.max(1, Math.min(this.w, this.h)), view, k, cx, cy;
    if (!this.backdrop || !this.backdrop.complete || !this.backdrop.naturalWidth) return;
    if (this.room) {
      // the canvas is the field's room: the whole picture, at the scale it has over the field (as high as the
      // backdrop, centred on it -- what the room's own background shows beside the field, web/arena.css), and
      // larger only by as much as the camera's move, that no edge of the room be left bare while it is shaken
      view = this.view;
      k = this.h / this.backdrop.naturalHeight;
      cx = (view[0] + view[2]) / 2;
      cy = (view[1] + view[3]) / 2;
      s = Math.max((view[2] - view[0] + 2 * Math.abs(cam.x)) / (this.backdrop.naturalWidth * k),
                   (view[3] - view[1] + 2 * Math.abs(cam.y)) / this.h);
      ctx.drawImage(this.backdrop, cx + ((this.w - this.backdrop.naturalWidth * k) / 2 - cx) * s, cy * (1 - s),
                    this.backdrop.naturalWidth * k * s, this.h * s);
      return;
    }
    var cut = this.backdrop._focus && PBE.arena
      ? PBE.arena.cover(this.backdrop.naturalWidth, this.backdrop.naturalHeight, this.w, this.h, this.backdrop._focus) : null;
    if (cut) ctx.drawImage(this.backdrop, cut[0], cut[1], cut[2], cut[3], (this.w - this.w * s) / 2, (this.h - this.h * s) / 2, this.w * s, this.h * s);
    else ctx.drawImage(this.backdrop, (this.w - this.w * s) / 2, (this.h - this.h * s) / 2, this.w * s, this.h * s);
  };

  // One frame: the camera set (the field shaken or pushed in by a blow), the backdrop, what stays on the field
  // behind everything, a clip's back plane, the cels of its frame and the Pokémon the clip does not draw itself
  // (and what stays on the field among them), then its front plane and what stays on the field in front of all.
  // What is drawn is ordered by ``z``.
  Stage.prototype.frame = function (now) {
    var ctx = this.ctx, items = [], run = this.run, self = this, seen = {}, planes = null, f, i, k, last, cam, z;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.holder.width, this.holder.height);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    cam = this.camera(now);
    z = cam.z;
    ctx.setTransform(this.dpr * z, 0, 0, this.dpr * z,
                     this.dpr * (this.origin[0] + cam.x + cam.cx * (1 - z)),
                     this.dpr * (this.origin[1] + cam.y + cam.cy * (1 - z)));
    this._backdrop(ctx, cam);
    if (PBE.arena) PBE.arena.wash(ctx, this, now);     // what a theme lays over the scene where a terrain lasts (web/arena.js)
    for (i = 0; i < this.layers.length; i++) this._tick(this.layers[i], now);
    for (i = 0; i < this.layers.length; i++) this._layerPlane(ctx, this.layers[i], 'bg');
    if (PBE.arena) PBE.arena.ground(ctx, this, now);    // what a theme draws on the ground where a terrain lasts (web/arena.js)
    if (run) {
      run.t = (now - run.t0) * run.speed;
      if (run.t >= run.length) {
        this.over(run);                       // the Pokémon that went back or fainted is not there any more
        if (run.then) run.then();             // what waited for the step to be over (a Mega Evolution's form: Player._asOver)
        run = this.run = null;                // over: the field as it rests
      }
    }
    if (run && run.clip) {
      f = Math.max(0, Math.min(run.clip.n - 1, Math.floor(run.t / FRAME)));   // a frame's time is before now
      if (f !== run.shown) {                     // the frames gone by since the one drawn: their sounds
        for (k = run.shown + 1; k <= f; k++) this.sounds(run.clip, k);
        run.shown = f;
      }
      planes = run.clip.planes[f];
      this.plane(ctx, planes.bg);
      // one Pokémon is both: its cels are the one sprite's, and the last of them in a frame says how it is
      // shown there (as Essentials' player sets the one sprite cel by cel); the others are not drawn
      last = -1;
      if (run.map.user === run.map.target) {
        for (i = 0; i < run.clip.frames[f].length; i++) {
          if (run.clip.frames[f][i] !== null && run.clip.frames[f][i][PATTERN] < 0) last = i;
        }
      }
      for (i = 0; i < run.clip.frames[f].length; i++) {
        if (i !== last && last >= 0 && run.clip.frames[f][i] !== null && run.clip.frames[f][i][PATTERN] < 0) continue;
        this.cel(items, run.clip.frames[f][i], run, now, seen);
      }
      // a Pokémon the clip draws is the clip's to draw, as it poses it; in a frame that does not draw it, it is
      // not there in that frame (it was drawn as it rests too, over what the clip posed: a jump, a dash, a
      // Pokémon the clip hides or fades, was hidden by its own resting picture)
      if (run.clip.actors['-1'] && this.sides[run.map.user]) seen[run.map.user] = true;
      if (run.clip.actors['-2'] && this.sides[run.map.target]) seen[run.map.target] = true;
    }
    for (i = 0; i < this.layers.length; i++) this._layerCels(items, this.layers[i], now);
    ['foe', 'my'].forEach(function (name) {
      if (!seen[name]) self.resting(items, self.sides[name], run, now);
    });
    items.sort(function (a, b) { return a.z - b.z || a.n - b.n; });
    for (i = 0; i < items.length; i++) items[i].draw(ctx);
    if (planes) this.plane(ctx, planes.fg);
    for (i = 0; i < this.layers.length; i++) this._layerPlane(ctx, this.layers[i], 'fg');
  };

  Stage.prototype.sounds = function (clip, frame) {
    var i;
    for (i = 0; i < clip.cues.length; i++) {
      if (clip.cues[i][0] === frame) this.store.audio.play(clip.cues[i][1], clip.cues[i][2], clip.cues[i][3]);
    }
  };

  // a step after which the Pokémon it is played on is not there any more: it went back, it fainted
  var GOES_AWAY = {'fx:withdraw': true, 'fx:faint': true};

  function goesAway(own) { return !!GOES_AWAY[own]; }

  // A step the page draws itself is over (played to its end): the window sets the field again before long (the
  // next state), and until then the field is as it rests -- without the Pokémon that went back or fainted in
  // it.  (It was drawn as it rests again for the pause that follows a step, and until a state said otherwise.)
  Stage.prototype.over = function (run) {
    var side = run.own && this.sides[run.user];
    if (side && goesAway(run.own)) side.gone = true;
  };

  function push(items, z, draw) {
    items.push({z: z, n: items.length, draw: draw});
  }

  // One cel of the frame: a Pokémon as the clip poses it (in the colour of the move that just landed on it,
  // struck), or a picture of the clip's sheet.  ``run.faint``: how strong a cel is that is not of the step
  // itself (what stays on the field).
  Stage.prototype.cel = function (items, cel, run, now, seen) {
    var pattern, sides = this.sides, side, pt, cell, index, tint, paint, picture, zoomX, zoomY;
    if (cel === null) return;                      // the table holds no cel there
    pattern = cel[PATTERN];
    seen[pattern] = true;
    if (cel[VISIBLE] !== 1) return;
    if (pattern < 0) {
      side = sides[pattern === -1 ? run.map.user : run.map.target];     // the Pokémon its cel stands for
      if (!side || !side.sprite) return;
      pt = run.map.at(cel[X], cel[Y], cel[FOCUS], pattern);
      index = frameOf(side, now);
      paint = this.struckColor(side.name, now);
      if (paint) picture = solidOf(side.sprite, index, paint);
      else {
        tint = tone(cel);
        paint = color(cel);
        picture = tint || paint ? shadeOf(side.sprite, index, tint, paint) : pictureOf(side.sprite, index);
      }
      zoomX = side.scale * cel[ZOOMX] / 100;
      zoomY = side.scale * cel[ZOOMY] / 100;
      push(items, side.z, function (ctx) {
        drawPicture(ctx, picture, pt[0], pt[1], zoomX, zoomY, cel[ANGLE], !!cel[MIRROR], cel[OPACITY] / 255, 0, true);
      });
      return;
    }
    cell = run.clip.cells[pattern];
    if (!cell) return;
    pt = run.map.at(cel[X], cel[Y], cel[FOCUS]);
    picture = cellPicture(cell, tone(cel), color(cel));
    zoomX = effectScale(this.w) * cel[ZOOMX] / 100;
    zoomY = effectScale(this.w) * cel[ZOOMY] / 100;
    push(items, layer(cel[PRIORITY], cel[FOCUS], sides[run.map.user], sides[run.map.target]), function (ctx) {
      // only the pictures between the two Pokémon follow the line the other way (issue 128): one made
      // for a Pokémon's place was drawn to be seen as it is, whichever way the line runs
      drawPicture(ctx, picture, pt[0], pt[1], zoomX, zoomY, cel[ANGLE],
                  !!cel[MIRROR] !== (run.map.mirror && cel[FOCUS] === 3), cel[OPACITY] / 255 * (run.faint || 1), cel[BLEND], false,
                  cell.left - CELL / 2, cell.top - CELL / 2);
    });
  };

  // the frame of a sprite's animation at ``now``: its frames are shown for their delays, one after another
  function frameOf(side, now) {
    var ends = side.sprite.ends, total = ends[ends.length - 1], t, i;
    t = ((now - side.started) % total + total) % total;
    for (i = 0; i < ends.length; i++) {
      if (t < ends[i]) return i;
    }
    return ends.length - 1;
  }

  // A Pokémon as it stands when no clip says otherwise -- as it rests, and as a step the page draws
  // itself shows it (``pose``): coming out, going back, fainting, a move without a clip (the user lunges,
  // the target is struck), or a glow.  Shown in the colour of the move that just landed on it (struck).
  Stage.prototype.resting = function (items, side, run, now) {
    var sprite = side.sprite, shown, index, picture, over, dx, dy, sc, a, f, cx, cy, rgb, r, k;
    if (!sprite || side.gone) return;
    shown = run && run.own ? pose(run, side, run.t / 1000, this.calm, side.place,
                                  run.target && this.sides[run.target] ? this.sides[run.target].place : side.place)
                           : pose({}, side, 0, false, side.place, side.place);
    index = frameOf(side, now);
    rgb = this.struckColor(side.name, now);
    picture = rgb ? solidOf(sprite, index, rgb) : pictureOf(sprite, index);
    over = shown.flash > 0 ? solidOf(sprite, index, shown.solid) : null;
    dx = side.place[0] + shown.dx;
    dy = side.place[1] + shown.dy;
    sc = side.scale * shown.scale;
    a = shown.alpha;
    f = shown.flash;
    push(items, side.z, function (ctx) {
      drawPicture(ctx, picture, dx, dy, sc, sc, 0, false, a, 0, true);
      if (over) drawPicture(ctx, over, dx, dy, sc, sc, 0, false, f, 0, true);
    });
    if (run && run.own === 'fx:hit' && run.target === side.name && run.t / 1000 >= HIT_AT &&
        run.t / 1000 < OWN['fx:hit'] - 0.05) {
      cx = side.place[0];                          // the impact: a ring and streaks in the move's colour
      cy = side.place[1];
      rgb = run.color || WHITE;
      r = clamp01((run.t / 1000 - HIT_AT) / (OWN['fx:hit'] - 0.05 - HIT_AT));
      k = this.w / 600;
      push(items, 80, function (ctx) { burst(ctx, cx, cy, r, rgb, k); });
    }
    if (run && run.own) {
      var pokeball = ball(run, side, run.t / 1000, this.calm, this.w, this.h);
      if (pokeball) push(items, 80, function (ctx) { drawBall(ctx, pokeball); });
    }
  };

  function drawBall(ctx, b) {
    var k = b.k || 1;                              // the field's width against the desk's 600 (from ball)
    ctx.save();
    if (b.beam) {
      ctx.globalAlpha = b.beam.alpha;
      ctx.lineCap = 'round';
      ctx.strokeStyle = 'rgb(255,80,100)';
      ctx.lineWidth = 6 * k;
      ctx.beginPath();
      ctx.moveTo(b.beam.x0, b.beam.y0);
      ctx.lineTo(b.beam.x1, b.beam.y1);
      ctx.stroke();
      ctx.strokeStyle = 'rgb(255,220,225)';
      ctx.lineWidth = 2 * k;
      ctx.beginPath();
      ctx.moveTo(b.beam.x0, b.beam.y0);
      ctx.lineTo(b.beam.x1, b.beam.y1);
      ctx.stroke();
    }
    if (b.burst) {
      ctx.globalAlpha = b.burst.alpha;
      ctx.strokeStyle = 'rgb(255,255,255)';
      ctx.fillStyle = 'rgba(255,255,255,0.35)';
      ctx.lineWidth = 3 * k;
      ctx.beginPath();
      ctx.arc(b.x, b.y, b.burst.r, 0, 2 * Math.PI);
      ctx.fill();
      ctx.stroke();
    }
    if (b.alpha > 0) {
      var r = b.r;
      ctx.globalAlpha = b.alpha;
      ctx.translate(b.x, b.y);
      ctx.rotate(b.angle * Math.PI / 180);
      ctx.fillStyle = 'rgb(225,45,50)';
      ctx.beginPath();
      ctx.arc(0, 0, r, Math.PI, 2 * Math.PI);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = 'rgb(248,248,248)';
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, Math.PI);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = 'rgb(34,34,34)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, 2 * Math.PI);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-r, 0);
      ctx.lineTo(r, 0);
      ctx.stroke();
      ctx.fillStyle = 'rgb(248,248,248)';
      ctx.beginPath();
      ctx.arc(0, 0, r * 0.28, 0, 2 * Math.PI);
      ctx.fill();
      ctx.stroke();
    }
    ctx.restore();
  }

  function burst(ctx, x, y, q, rgb, k) {           // ``k``: the field's width against the desk's 600
    var a = 1 - q, radius = (12 + 74 * easeOut(q)) * k, i, ang, len;
    ctx.globalAlpha = a * 0.85;
    ctx.fillStyle = ctx.strokeStyle = 'rgb(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ')';
    ctx.lineWidth = (5 * (1 - q) + 1) * k;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    ctx.stroke();
    for (i = 0; i < 10; i++) {
      ang = i / 10 * 2 * Math.PI + 0.3;
      len = (16 + 26 * ((i * 7) % 5) / 5) * (1 - 0.5 * q) * k;
      ctx.beginPath();
      ctx.moveTo(x + Math.cos(ang) * radius, y + Math.sin(ang) * radius);
      ctx.lineTo(x + Math.cos(ang) * (radius + len), y + Math.sin(ang) * (radius + len));
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  // A plane over the whole field: a colour, or a picture tiled over it (the planes are made for the
  // animation's own screen, so they are scaled to cover the field) at an offset, with an opacity.  Over the
  // canvas's own box where it is the field's room (``view``: a weather covers the room as the scene does).
  Stage.prototype.plane = function (ctx, one, factor) {
    var s, iw, ih, x0, y0, x, y, view = this.view || [0, 0, this.w, this.h];
    factor = factor || 1;                          // how strong it is (what stays on the field is weaker)
    if (one.picture) {
      if (one.opacity * factor <= 0) return;
      s = Math.max(this.w / one.picture.width, this.h / one.picture.height);
      iw = one.picture.width * s;
      ih = one.picture.height * s;
      x0 = ((-one.x * s) % iw + iw) % iw - iw;          // the picture's left edge is at -x (RGSS Plane#ox)
      y0 = ((-one.y * s) % ih + ih) % ih - ih;
      ctx.globalAlpha = Math.min(1, one.opacity / 255 * factor);
      for (x = x0; x < view[2]; x += iw) {
        for (y = y0; y < view[3]; y += ih) ctx.drawImage(one.picture, x, y, iw + 0.5, ih + 0.5);
      }
      if (one.colour[3]) {                             // the plane's colour: over all it drew
        ctx.fillStyle = 'rgba(' + one.colour[0] + ',' + one.colour[1] + ',' + one.colour[2] + ',' +
                        Math.min(1, one.colour[3] / 255 * factor) + ')';
        this.fill(ctx);
      }
      ctx.globalAlpha = 1;
    } else if (one.colourOpacity * factor > 0) {
      ctx.fillStyle = 'rgba(' + one.colour[0] + ',' + one.colour[1] + ',' + one.colour[2] + ',' +
                      Math.min(1, one.colourOpacity / 255 * factor) + ')';
      this.fill(ctx);
    }
  };

  // ---- the window's player -------------------------------------------------------------------

  function Player(ui) {
    this.ui = ui;
    this.store = new Store('assets/fx/');
    this.store.audio = new Sound(this.store);
    this.on = false;               // the animations as this window plays them: what is wanted and can be run here
    this.wanted = true;            // the "Animation" box: whether the user wants them (what the settings keep)
    this.sound = true;             // the "Sound" box
    this.usable = false;           // the assets carry animations, and this is a battle against the computer
    this.armed = null;             // what the server was last told (watch)
    this.stage = null;             // made when the animations are first switched on
    this.playing = null;           // the beat being played
    this.token = null;             // which beat the store is being waited for
    this.speed = 1;                // how fast the battle is played (the "Speed" button: 1, 2 or 4)
    this.calm = false;             // the one watching asked for less motion (the system's setting)
    this.query = null;             // what tells of that setting
    this.last = null;              // the last state of a battle the window was set to (the weather, the terrain)
  }

  // Four buttons, four small figures in a row at the right of the window's toolbar (until the redesign of
  // 2026-12-12 at the top right of the field) -- Animate and Sound, a
  // click switching each, Speed, a click taking the next of 1, 2 and 4 times (one, two or three
  // triangles; ui/fx_player.py), and the browser's fullscreen (web/pbe.js; a web-only one: the desktop
  // window has the system's own) -- and the settings are kept from one visit to the next, on unless they were switched
  // off.  A window without animations to play (the assets have none; online the server sends no beats) shows
  // the buttons greyed, with why, and leaves the choice as it is: nothing is written until the user changes
  // something.  The system's "reduce motion" is kept to: nothing then shakes, pushes in or lunges, and what
  // stays on the field does not move.
  Player.prototype.bind = function () {
    var self = this, ui = this.ui, settings = {}, has = !!(PBE.config && PBE.config.fx);
    this.usable = has && !ui.online;
    this.animLabel = ui.byId('fx_anim');          // the window's own buttons (several windows may be on the page)
    this.soundLabel = ui.byId('fx_sound');
    this.speedBox = ui.byId('fx_speed');
    try { settings = root.JSON.parse(root.localStorage.getItem(SETTING) || '{}') || {}; } catch (e) { settings = {}; }
    this.sound = settings.sound !== false;
    this.speed = SPEEDS.indexOf(Number(settings.speed)) >= 0 ? Number(settings.speed) : 1;
    ui.byId('fx_toggles').classList.toggle('hidden', !has);
    this._icon(this.animLabel, 'sparkle');
    this._icon(this.soundLabel, 'sound');
    this.animLabel.onclick = function () { self.set(!self.animLabel.classList.contains('on')); };
    this.soundLabel.onclick = function () { self.setSound(!self.soundLabel.classList.contains('on')); };
    this.speedBox.onclick = function () { self.setSpeed(self.nextSpeed()); };
    // the browser's fullscreen (web/pbe.js): the state is the page's, not this window's, and the
    // figure is painted by the one module for every button with data-fs on it.  Where the browser
    // has no fullscreen (an iPhone's Safari) the button stays hidden.
    this.full = ui.byId('fx_full');
    if (PBE.fullscreen.available()) {
      this.full.classList.remove('hidden');
      this.full.setAttribute('data-fs', 14);
      U.setTip(this.full, 'Fullscreen');
      this.full.onclick = function () { PBE.fullscreen.toggle(); };
      PBE.fullscreen.init();
    }
    U.setTip(this.animLabel, this.usable ? 'Play the battle as it happens: every move, a Pokémon coming out or fainting.' :
             ui.online ? 'The animations are not played online: the game server sends the battle event by event.' :
             'The assets carry no animations (resource/assets/fx).');
    U.setTip(this.soundLabel, 'The sounds that go with the animations.');
    this.query = root.matchMedia ? root.matchMedia('(prefers-reduced-motion: reduce)') : null;
    this.calm = !!(this.query && this.query.matches);
    this._calm = function (asked) { self.setCalm(asked.matches); };    // what this one has on the page: taken off in unbind
    this._listen = [function () { self.store.audio.unlock(); }, function () { self.store.audio.unlock(); }];
    if (this.query && this.query.addEventListener) this.query.addEventListener('change', this._calm);
    root.document.addEventListener('click', this._listen[0]);
    root.document.addEventListener('keydown', this._listen[1]);
    this.wanted = settings.on !== false;          // as they were left: nothing is written again until the user
    this._apply();                                // changes something
  };

  // The window is closed (ClientUI.close): the beat being played is over now, its canvas draws no more, and
  // what this player had on the page -- two listeners that unlock the sound, the one on the system's
  // setting -- goes with it (a page may open window after window: each is a player of its own).
  Player.prototype.unbind = function () {
    this.interrupt(true);
    if (this.stage) this.stage.on = false;
    if (this._listen) {
      root.document.removeEventListener('click', this._listen[0]);
      root.document.removeEventListener('keydown', this._listen[1]);
      this._listen = null;
    }
    if (this.query && this.query.removeEventListener && this._calm) {
      this.query.removeEventListener('change', this._calm);
      this._calm = null;
    }
  };

  Player.prototype._save = function () {
    try {
      root.localStorage.setItem(SETTING, root.JSON.stringify({on: this.wanted, sound: this.sound, speed: this.speed}));
    } catch (e) { /* kept for this visit only */ }
  };

  // the figure of one of the three buttons (setup.js draws it).  The button has no word: its name is its
  // label, and what it does is in its tooltip (bind, _show)
  var BUTTON_NAMES = {sparkle: 'Animate', sound: 'Sound', speed1: 'Speed 1×', speed2: 'Speed 2×', speed4: 'Speed 4×'};
  Player.prototype._icon = function (button, kind) {
    if (button._kind === kind) return;
    button._kind = kind;
    button.innerHTML = PBE.setup.icon(kind, 'currentColor', 14);
    button.setAttribute('aria-label', BUTTON_NAMES[kind]);
  };

  // a button shows whether it is on by .on, and whether it can be pressed by .off (client.css)
  Player.prototype._show_button = function (button, on, enabled) {
    button.classList.toggle('on', !!on);
    button.classList.toggle('off', !enabled);
    button.disabled = !enabled;
  };

  Player.prototype._show = function () {
    var live = this.usable && this.on;
    this._show_button(this.animLabel, this.on, this.usable);
    this._show_button(this.soundLabel, this.on && this.sound, live);
    this._icon(this.speedBox, 'speed' + this.speed);
    this._show_button(this.speedBox, false, live);
    U.setTip(this.speedBox, 'Speed ' + this.speed + '×. Click for ' + this.nextSpeed() +
             '×. How fast the battle is played with its animations.');
  };

  // What a click on the Speed button plays the battle at.
  Player.prototype.nextSpeed = function () {
    return SPEEDS[(SPEEDS.indexOf(this.speed) + 1) % SPEEDS.length];
  };

  // The Animation button: whether the user wants the battle animated.  What is wanted is kept apart from what is
  // done with it here -- a page where the animations cannot run (online; the assets have none) shows the button
  // greyed and leaves the choice as it is for a page where they can.  (The choice used to be stored as off by
  // such a page, and the battles against the computer began without animations.)
  Player.prototype.set = function (on) {
    on = !!on;
    if (on === this.wanted) return;
    this.wanted = on;
    this._apply();
    this._save();
  };

  // The animations as what is wanted and what this page can play allow.  Off, the page is what it is without
  // them: the page says the server to send the events one by one again, and a beat being played is shown to
  // its end at once.
  Player.prototype._apply = function () {
    var self = this, on = this.wanted && this.usable;
    if (on !== this.on) {
      this.interrupt();
      this.on = on;
      this.ui.root.setAttribute('data-fx', on ? 'on' : 'off');    // on the window's own element (client.css): each window as it plays
      if (on) {
        if (!this.stage) {
          this.stage = new Stage(this.ui.byId('fxBack'), this.store, {my: this.ui.myPivot, foe: this.ui.foePivot, plate_frame: this.ui.byId('field')});
          this.stage.told = function () { self._plates(); };        // the plates follow wherever a side is fitted again
        }
        this.stage.on = true;
        this.stage.speed = this.speed;
        this.stage.calm = this.calm;
        this.store.ready();
        this.sprite('my', this.ui.myPivot._movie || '');
        this.sprite('foe', this.ui.foePivot._movie || '');
        this.layout();
        if (this.last) this._field(this.last);      // a battle on the go: the weather and the terrain it has
        this.stage.wake();
      } else if (this.stage) {
        this.stage.on = false;
      }
      this._plates();                               // over the Pokémon, or back where client.css has them
      if (this.ui._battle_started && !this.ui._battle_over) this.arm();     // a battle on the server, now
      if (this.ui.relayout) this.ui.relayout();
    }
    this.store.audio.on = this.on && this.sound;
    this._show();
  };

  Player.prototype.setSound = function (on) {
    this.sound = !!on;
    this.store.audio.on = this.on && this.sound;
    this._save();
    this._show();
  };

  // How fast the battle is played (1, 2 or 4): the beat being played goes on as it began, the next ones faster.
  Player.prototype.setSpeed = function (speed) {
    this.speed = SPEEDS.indexOf(Number(speed)) >= 0 ? Number(speed) : 1;
    if (this.stage) this.stage.speed = this.speed;
    this._save();
    this._show();
  };

  // the system's "reduce motion" was switched
  Player.prototype.setCalm = function (calm) {
    this.calm = !!calm;
    if (this.stage) this.stage.calm = this.calm;
  };

  // The window was set to a state of the battle (``state``): what stays on the field is the weather and the
  // terrain it tells of (the state of a beat is that of its end, so they change as the beat is shown).
  Player.prototype._field = function (state) {
    var env = state && state.env;
    this.last = state || null;
    if (this.on && this.stage) {
      this.stage.field(env && env.weather ? env.weather.name : null, env && env.terrain ? env.terrain.name : null);
    }
  };

  // the window was laid out again (another size, a phone turned): where the Pokémon stand, and so their plates
  Player.prototype.layout = function () {
    if (this.on && this.stage) this.stage.layout();
    this._plates();
  };

  // Where the plates of the two Pokémon on the field stand: right over each of them while the battle is
  // animated (plateTops of the top Stage.fit found; the tops in the window's own pixels, the field's turned
  // by where the backdrop stands in the window), and what a side has was kept where its sprite is not read
  // yet.  Otherwise -- the animations off, a phone (the plates are blocks of their own there), a side that
  // shows nothing -- nothing is written of it, so client.css places it.
  Player.prototype._plates = function () {
    var ui = this.ui, stage = this.stage, live = this.on && !!stage && !!stage.sides && !ui.compact;
    ['my', 'foe'].forEach(function (name) {
      var plates = [ui.byId(name + 'PivotBadges'), ui.byId(name + 'PivotCaption'), ui.byId(name + 'PivotMaxHP'),
                    ui.byId(name + 'PivotHP'), ui.byId(name + 'PivotPct')];
      var top = live ? stage.sides[name].top : null;
      var tops = top === null || top === undefined ? null : plateTops(top);
      plates.forEach(function (plate, i) {
        if (plate && plate.style) plate.style.top = tops === null ? '' : Math.round(stage.offset[1] + tops[Math.min(i, 2)]) + 'px';
      });
    });
  };

  // the window shows another sprite on a side (ClientUI._set_movie): the player's own are pkm/back/
  Player.prototype.sprite = function (side, file) {
    if (this.stage) this.stage.sprite(side, file ? (side === 'my' ? 'back/' : '') + file : '');
  };

  // Says the server, before a battle starts, whether the page animates (it holds for the battles that
  // follow); the window calls this before it starts one.
  Player.prototype.arm = function () {
    if (this.ui.replay_only || this.armed === this.on) return;
    this.armed = this.on;
    this.ui.client.watch(this.on);
  };

  // A message of the battle (ClientUI.add_log).  True when it is a beat to animate: the window shows
  // nothing of it itself -- the player shows its lines, sets the window to what the battle was at each cue of
  // the beat (to the view models the server sends with it: ``cues``), and tells the server when it is done.  A
  // message that is not a beat ends the beat being played first.
  Player.prototype.takes = function (msg) {
    var self = this;
    if (!this.on || !msg || !msg.beat) {
      this.interrupt();
      if (msg && msg.state && this.on) this._field(msg.state);     // a question, or animations off: the weather as it is
      return false;
    }
    this._take(msg.beat, msg.state, function () { self.ui.client.presented(); }, false,
               msg.view, msg.prompts, msg.cues, msg.fields);
    return true;
  };

  // One snapshot of a replay: true when its beat is played (``done`` is called then); a replay saved
  // without beats is shown as it always was, its weather and terrain on the field as they come.
  // ``shown`` is what the server worked out for the replay (views, prompts and cues, an entry a snapshot;
  // ClientUI._replay_step) and ``at`` the snapshot's place in it.
  Player.prototype.replay = function (snap, done, shown, at) {
    if (!this.on || !snap.beat) {
      this._field(snap.state);
      return false;
    }
    this._take(snap.beat, snap.state, done, true, shown.views[at], shown.prompts[at], shown.cues[at],
               shown.fields ? shown.fields[at] : null);
    return true;
  };

  // The beat being played is over now: what it had not shown yet is shown at once (its lines; the window
  // is set to the view model of the state the battle had at its end), and the server is not told of it.  The
  // beat of a replay is gone on with (the window shows the next snapshot), so that nothing leaves a replay
  // standing still: a message of the battle that comes while it is shown, the Animation button switched
  // off.  Not so with ``stay``: the replay is being stopped, or another beat takes the place of this one.
  Player.prototype.interrupt = function (stay) {
    var playing = this.playing, i;
    if (!playing) return;
    this.playing = null;
    this.token = null;
    for (i = 0; i < playing.timers.length; i++) root.clearTimeout(playing.timers[i]);
    for (i = 0; i < playing.rest.length; i++) playing.rest[i].fn(true);
    if (this.stage) this.stage.stop();
    if (playing.view) this._window(playing, playing.view, null);
    else this._field(playing.state);                // a state the server could not work a view model out of
    if (playing.replay && !stay) playing.done();
  };

  // ``beat`` is played; the window is set along it and at its end to ``view`` (``ClientUI.apply``), with the
  // wording of the prompt ``prompts``, and at each cue to ``cues`` -- the view models of the battle as it was
  // there, one entry for each cue of the plan (``PBE.fx.plan``), worked out by the server (ui/fx_plan.py
  // cue_states); null where the cue leaves the window as it is (a beat recorded before 2026-12-13 says nothing
  // of the battle at its cues, and is set where it tells of HP only; a cue that comes to what the cue before
  // did).  ``fields``: a cue's entry is the weather and the terrain there, where they are another than at the
  // beat's end; the stage is told of it as the window is set.
  Player.prototype._take = function (beat, state, done, replay, view, prompts, cues, fields) {
    var self = this, token = {};
    this.interrupt(true);
    this.token = token;
    var playing = this.playing = {timers: [], rest: [], state: state, view: view, prompts: prompts, cues: cues || null,
                                  fields: fields || null};
    if (replay) {
      playing.replay = true;
      playing.done = done;         // what shows the next snapshot of the replay (ClientUI._replay_step)
    }
    playing.rest.push({fn: function () {            // the catalog is not there yet: all it says, at once
      self._say(lines(beat));
    }});
    this.store.ready().then(function () {
      if (self.token !== token || self.playing !== playing) return;
      self.store.prefetch(state);
      self._warm(cues);
      self._plan(playing, beat, state, done);
    });
  };

  // The sprites the beat will set its Pokemon to (``cues``: the view models of its cues) are read before any is
  // shown: a Mega Evolution's Pokemon is set to its other form as the clip of the evolution is over (ui/beats.py),
  // and the sprite of that form, asked for then, would come a few frames late -- the Pokemon gone for them.  Asked
  // for once, as the beat is taken: the store keeps what it read (``sprite``).  The file is what the window asks
  // (ClientUI._sprite_file)
  Player.prototype._warm = function (cues) {
    var k, view, side, file;
    if (!cues || !this.store.sprite) return;
    for (k = 0; k < cues.length; k++) {
      view = cues[k];
      for (side in {my: 1, foe: 1}) {
        file = view && view[side] && view[side].sprite ? this.ui._sprite_file(String(view[side].sprite)) : '';
        if (file) this.store.sprite(file);
      }
    }
  };

  // The window is set to the state of the beat as it is at a point of it (ClientUI.apply; the view model is
  // the server's, worked out for that point) and the stage is told the weather as it is then (``field``:
  // [weather, terrain] as the engine names them, where that is another than at the beat's end; null: as at
  // the end).
  Player.prototype._window = function (playing, view, field) {
    this.ui.apply(view, playing.prompts);
    this._field(field ? {env: {weather: {name: field[0]}, terrain: {name: field[1]}}} : playing.state);
  };

  Player.prototype._say = function (texts) {
    var ui = this.ui, i;
    for (i = 0; i < texts.length; i++) ui._append_battle_log_line(texts[i]);   // the log follows each line, or waits for its reader
  };

  // The beat along its plan: a timer per cue (``skip`` when the beat is ended from outside: the lines are
  // shown, the window is not set to a state in between) and one for its end.
  Player.prototype._plan = function (playing, beat, state, done) {
    var self = this, plan = PBE.fx.plan(beat, this.store.index.clips, this.speed);
    playing.rest = [];
    var later = function (t, fn) {
      var cue = {fn: fn};
      cue.handle = root.setTimeout(function () {
        var at = playing.rest.indexOf(cue);
        if (at >= 0) playing.rest.splice(at, 1);
        fn();
      }, t);
      playing.timers.push(cue.handle);
      playing.rest.push(cue);
    };
    plan.cues.forEach(function (cue, at) {
      later(cue.t, function () { self._cue(playing, beat, cue, at, state, false); });
    });
    later(plan.length, function (skip) {
      if (skip) return;
      self.playing = null;
      if (self.stage) self.stage.stop();
      if (done) done();
    });
  };

  // One cue (``at``: its place in the plan's cues): its lines go into the log, the window is set to the state of
  // the battle as it was there -- with the view model the server worked out for that cue, which comes with the
  // beat at the same place (app/web_server.py PageView; ui/fx_plan.py cue_states says what the battle was
  // there) where the cue has one -- and a step starts.  The desktop's player (ui/fx_player.py) does the same.
  Player.prototype._cue = function (playing, beat, cue, at, state, skip) {
    var part = beat.parts[cue.part], texts = [];
    cue.items.forEach(function (item) {
      if (item[0] === 'log') texts.push(item[1]);
    });
    this._say(texts);
    if (skip) return;
    var view = playing.cues ? playing.cues[at] : null;
    var field = playing.fields ? playing.fields[at] : null;
    if (view && cue.phase === 'end' && part.clip === MEGA_CLIP && this._asOver(playing, part, view, field)) return;
    if (view) this._window(playing, view, field);
    if (cue.phase === 'start') this._step(playing, part);       // a sendout too: the one that came out is set first
    if (cue.phase === 'hit' && part.kind === 'move') this._struck(cue, part);
  };

  // The end cue of a Mega Evolution's step: the window is set to the other form as the stage has the clip of the
  // step over (``run.then``, asked by Stage as the clip's last frame is gone; Stage.play and stop drop it with the
  // step), and not as the cue comes on the plan's clock -- the clip began after its own cue: the lines and the
  // state before it were set first, and its frames may have been read first, so it ends after the cue does (measured
  // on 2026-12-23: 46 to 238 ms after, the form was shown that much before the clip's last frames).  A clip still
  // being read as the cue comes is told so as it is on the stage (``_play``).  Said true where the window is to wait;
  // where the step is nobody's to draw (no animations on, nothing of it on the stage and nothing being read) the
  // window is set as the cue comes, as for any other step
  Player.prototype._asOver = function (playing, part, view, field) {
    var run = this.stage ? this.stage.run : null, self = this;
    var held = function () { if (self.playing === playing) self._window(playing, view, field); };
    if (!this.stage) return false;
    if (run && run.step === part) run.then = held;
    else if (playing.loading === part) playing.held = {step: part, fn: held};
    else return false;
    return true;
  };

  // A step's ``run`` is played by the stage, as the step of ``playing``'s part ``run.step`` (a Mega Evolution's end
  // cue looks for it: ``_asOver``); the end cue of that step that came while its clip was read waits on it there
  Player.prototype._play = function (playing, run) {
    this.stage.play(run);
    if (playing.held && playing.held.step === run.step) {
      run.then = playing.held.fn;
      playing.held = null;
    }
  };

  Player.prototype._struck = function (cue, part) {
    var lost = 0, name = null, rgb = null, info, i;
    if (!this.stage) return;
    for (i = 0; i < cue.items.length; i++) {
      if (cue.items[i][0] === 'hp' && cue.items[i][3] < 0) {
        lost += -cue.items[i][3];
        name = cue.items[i][1];
      }
    }
    if (!name || powerOf(lost) <= 0) return;
    info = PBE.moves ? PBE.moves[part.move] : null;
    rgb = info && PBE.config.color ? PBE.config.color[String(info.type).toLowerCase()] : null;
    this.stage.struck(powerOf(lost), name, rgb ? rgb.split(',').map(Number) : null);
  };

  // A step of the beat starts: its clip (loaded once; a move whose clip cannot be had is drawn as one
  // without) or what the page draws itself.  A step the battle tells of nobody (the weather) has no
  // Pokémon to be drawn on: its clip is played on the field as a whole, and nothing of it is drawn.
  Player.prototype._step = function (playing, part, step) {
    var self = this, store = this.store, id = part.clip;
    step = step || part;                                       // the step drawn in place of ``step`` (a clip that cannot be had) is its own
    var user = part.user ? part.user[0] : null, target = part.target && part.target[0] !== undefined ? part.target[0] : null;
    var own = null, color = null, info, rgb;
    if (!this.stage) return;
    if (typeof id === 'string' && id.indexOf('fx:') === 0) {
      if (!user) return;
      own = id;
    } else if (!id || !store.index.clips[id]) {
      if (!user) return;                                        // what the page draws itself is drawn on a Pokémon
      if (part.kind === 'move') {
        info = PBE.moves ? PBE.moves[part.move] : null;         // a damaging move: a lunge and an impact in its type's colour
        rgb = info && PBE.config.color ? PBE.config.color[String(info.type).toLowerCase()] : null;
        color = rgb ? rgb.split(',').map(Number) : null;
        own = info && info.category === 'Status' ? 'glow' : 'fx:hit';
      } else {
        own = 'glow';                                           // a step with no clip in the assets
      }
    }
    if (own) {
      this._play(playing, {own: own, user: user, target: target, same: target === null || target === user,
                           length: seconds(part, store.index.clips) * 1000, color: color, step: step});
      return;
    }
    playing.loading = step;                                    // the clip is being read: a Mega Evolution's end cue waits for it (``_asOver``)
    store.clip(id).then(function (clip) {
      if (self.playing !== playing) return;                     // the beat was ended from outside
      playing.loading = null;
      if (!clip) {
        self._step(playing, {kind: part.kind, clip: null, user: part.user, target: part.target, move: part.move}, step);
        return;
      }
      self._play(playing, {clip: clip, user: user, target: target, same: target === null || target === user,
                           length: clip.n * FRAME, step: step});
    });
  };

  PBE.fx = {
    OWN: OWN, LATENCY: LATENCY, AFTER_CLIP: AFTER_CLIP, MOST_LINES: MOST_LINES, HIT_AT: HIT_AT,
    SPRITE_SCALE: SPRITE_SCALE, ZONE_SHARE: ZONE_SHARE, EFFECT_SCALE: EFFECT_SCALE, SPEEDS: SPEEDS,
    PLATE_GAP: PLATE_GAP, PLATE_BAR: PLATE_BAR, PLATE_STEP: PLATE_STEP, PLATE_TOP: PLATE_TOP,
    FIELD: FIELD, BLEED: BLEED, BLOW_SECONDS: BLOW_SECONDS, STRUCK: STRUCK, MEGA_CLIP: MEGA_CLIP,
    plan: plan, lines: lines, seconds: seconds, lands: lands, fit: fit, plateTops: plateTops, inkTop: inkTop,
    feetOf: feetOf, placeOf: placeOf, effectScale: effectScale,
    sampling: sampling, mapper: mapper,
    layer: layer, blow: blow, powerOf: powerOf, pose: pose, ball: ball, goesAway: goesAway, actors: actors,
    planeStates: planeStates, Store: Store, Stage: Stage, Player: Player
  };
})(typeof window !== 'undefined' ? window : globalThis);
