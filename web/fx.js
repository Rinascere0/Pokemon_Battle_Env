/* The battle animated (docs/plans/BATTLE_ANIMATION.md).  While "Animation" is on the window takes the
   events of a battle in beats (main/beats.py: a move with all it brought, a Pokémon coming out, the end of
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
   where the two Pokémon stand.

   Nothing here is needed for a battle: switched off, the window is as it was, event by event.

   - ``plan``: a beat as a line in time -- what is shown when (the times are main/beats.py's: what the
     battle waits for the page).
   - ``Store``: the catalog (fx/index.json) and the files of a clip, loaded once each.
   - ``Stage``: the canvas: the sprites as they rest, a clip as it plays.
   - ``Sound``: the clips' sounds (Web Audio).
   - ``Player``: what the window (battle.js) hands a beat to; it calls the window back to show a line, to
     update the field as HP changes, and tells the server that a beat was shown.
*/
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;
  var FPS = 20, FRAME = 1000 / FPS, CELL = 192;      // fx/index.json fps; a sheet's cells, five to a row
  var USER = [128, 224], TARGET = [384, 96];         // Battle::Scene::FOCUSUSER_X/Y, FOCUSTARGET_X/Y
  // main/beats.py: how the director times a beat, which is what the battle waits
  var LATENCY = 200, AFTER_CLIP = 350, MOST_LINES = 3;
  var OWN = {'fx:sendout': 0.6, 'fx:withdraw': 0.4, 'fx:faint': 0.7, 'fx:hit': 0.5, other: 0.25};   // OWN_SECONDS, in seconds
  var HIT_AT = 0.2;                 // fx:hit lands this many seconds after it starts
  // A Pokémon is shown SPRITE_SCALE times as big as its pixels, and where its zone has not the room for
  // that, as big as ZONE_SHARE of its zone lets it (the user found the Pokémon a little big at 2: 90 % of
  // that, 2026-12-04).
  var SPRITE_SCALE = 1.8, ZONE_SHARE = 0.9;
  var EFFECT_SCALE = 1.4;           // the pictures of a clip are this multiple of their pixels
  var CLIPS_KEPT = 48;              // the clips whose cut cells are kept in memory
  var SETTING = 'Pokemon_Battle_Env/animation';
  var WHITE = [255, 255, 255];
  // what the 27 numbers of a cel are (AnimFrame of Essentials)
  var X = 0, Y = 1, ZOOMX = 2, ANGLE = 3, MIRROR = 4, BLEND = 5, VISIBLE = 6, PATTERN = 7, OPACITY = 8;
  var ZOOMY = 11, CA = 15, TR = 16, TG = 17, TB = 18, TGRAY = 19, PRIORITY = 25, FOCUS = 26;
  // a cel's focus: 1 the target, 2 the user, 3 the two of them, 4 the screen
  var MY_Z = 50, FOE_Z = 45;        // the scene draws the player's Pokémon over the opponent's

  function byId(id) {
    return root.document.getElementById(id);
  }

  function clamp01(p) {
    return Math.max(0, Math.min(1, p));
  }

  function easeIn(p) { return p * p; }
  function easeOut(p) { return 1 - (1 - p) * (1 - p); }
  function easeInOut(p) { return p < 0.5 ? 2 * p * p : 1 - 2 * (1 - p) * (1 - p); }
  function overshoot(p) { var c = 1.70158; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); }

  // ---- a beat as a line in time --------------------------------------------------------------

  // how long a step takes in seconds: main/beats.py Director._clip_seconds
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
  // step that is played.  The times are the director's: the battle waits no longer than this.
  function plan(beat, clips) {
    var t = 0, cues = [], steps = [];
    (beat.parts || []).forEach(function (part, i) {
      if (part.lines) {
        var n = Math.min(part.lines.length, MOST_LINES), start = t;
        part.lines.forEach(function (item, k) {
          cues.push({t: start + LATENCY * Math.min(k, MOST_LINES - 1), phase: 'lines', part: i, items: [item]});
        });
        t += n * LATENCY;
        return;
      }
      var ms = seconds(part, clips) * 1000, hit = lands(part, clips);
      cues.push({t: t, phase: 'start', part: i, items: part.start || []});
      cues.push({t: t + hit, phase: 'hit', part: i, items: part.hit || []});
      cues.push({t: t + ms + AFTER_CLIP, phase: 'end', part: i, items: part.end || []});
      steps.push({t0: t, t1: t + ms, hit: t + hit, part: part});
      t += ms + AFTER_CLIP;
    });
    return {length: Math.max(t, LATENCY), cues: cues, steps: steps};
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

  // The animation's own 512 x 384 screen on the field.  ``user`` and ``target`` are where the two Pokémon
  // stand (their centres); ``screen(x, y)`` where a point of that screen lies (a cel focused on the screen
  // alone).  ``at(x, y, focus)`` is where a cel of the clip stands; ``mirror``: the user is to the right
  // of the target, so what goes from one to the other goes the other way (Essentials mirrors the cels of
  // such a clip).  With ``home`` one Pokémon is both the user and the target (a common animation): a cel
  // focused on it keeps its distance from the slot it was made for.
  function mapper(user, target, home, screen) {
    screen = screen || function (x, y) { return [x, y]; };
    if (home) {
      return {mirror: false, screen: screen, at: function (x, y, focus) {
        var from = focus === 2 ? USER : TARGET;        // what was made for "the two of them" lies on it too
        if (focus === 4) return screen(x, y);
        return [x + user[0] - from[0], y + user[1] - from[1]];
      }};
    }
    // one above the other rather than side by side (a phone): the line keeps some length, or the screen
    // of the clip would fold up
    var dx = target[0] - user[0], dy = target[1] - user[1];
    var sx = (Math.abs(dx) < 64 ? (dx < 0 ? -64 : 64) : dx) / (TARGET[0] - USER[0]);
    var sy = (Math.abs(dy) < 32 ? (dy < 0 ? -32 : 32) : dy) / (TARGET[1] - USER[1]);
    return {mirror: sx < 0, screen: screen, at: function (x, y, focus) {
      if (focus === 4) return screen(x, y);
      return [user[0] + (x - USER[0]) * sx, user[1] + (y - USER[1]) * sy];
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
                planes: planeStates(timings, clip.frames.length), cues: cues};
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
  // between whole numbers (1.8, as the Pokémon are shown), and no pixel a pixel wider than its neighbours.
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

  // ``picture`` with each of its pixels ``by`` times as wide and tall, nearest (a canvas used until the
  // next picture is put out: drawn from at once)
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
    return scratch;
  }

  // ``picture`` (a canvas) drawn with the point ``offX, offY`` from its top-left (its centre by default)
  // at (x, y): scaled, turned (degrees, counter-clockwise as RGSS turns a sprite), mirrored, at ``alpha``
  // and in ``blend`` (1: added to what is there, 2: taken from it).  ``sharp``: its pixels are kept square
  // (``sampling``).
  function drawPicture(ctx, picture, x, y, zoomX, zoomY, angle, mirror, alpha, blend, sharp, offX, offY) {
    if (zoomX <= 0 || zoomY <= 0 || alpha <= 0) return;
    var how = sampling(zoomX, zoomY, angle, pixelsOf(ctx), sharp);
    if (how > 1) {
      picture = spread(picture, how);
      zoomX /= how;
      zoomY /= how;
      if (offX !== undefined) offX *= how;
      if (offY !== undefined) offY *= how;
    }
    ctx.save();
    ctx.globalAlpha = Math.min(1, alpha);
    ctx.globalCompositeOperation = blend === 1 ? 'lighter' : blend === 2 ? 'difference' : 'source-over';
    ctx.translate(x, y);
    if (mirror) ctx.scale(-1, 1);
    ctx.scale(zoomX, zoomY);
    if (angle % 360) ctx.rotate(-angle * Math.PI / 180);
    ctx.imageSmoothingEnabled = how !== 0;
    ctx.drawImage(picture, offX === undefined ? -picture.width / 2 : offX,
                  offY === undefined ? -picture.height / 2 : offY);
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
    this.started = 0;              // when its animation was started
  }

  function Stage(holder, store, labels) {
    this.holder = holder;
    this.store = store;
    this.ctx = holder.getContext('2d');
    this.w = 0;
    this.h = 0;
    this.dpr = 1;
    this.on = false;
    this.run = null;               // the step being played
    this.handle = null;            // the frame asked of the browser
    this.sides = {my: new Side('my', MY_Z, labels.my), foe: new Side('foe', FOE_Z, labels.foe)};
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

  // Where the field is (the canvas fills the backdrop) and where each Pokémon may stand (its pivot's
  // box, client.css): looked at again whenever the window is laid out again.
  Stage.prototype.layout = function () {
    var holder = this.holder, rect = holder.getBoundingClientRect(), self = this;
    if (!rect.width || !holder.clientWidth) return;
    var ratio = rect.width / holder.clientWidth;        // the scale of the window on the screen
    this.w = holder.clientWidth;
    this.h = holder.clientHeight;
    var dpr = Math.min(2, root.devicePixelRatio || 1), want = Math.round(this.w * dpr), tall = Math.round(this.h * dpr);
    if (holder.width !== want || holder.height !== tall) {
      holder.width = want;
      holder.height = tall;
    }
    this.dpr = holder.width / this.w;
    ['my', 'foe'].forEach(function (name) {
      var box = byId(name + 'Pivot').getBoundingClientRect(), side = self.sides[name];
      side.zone = [(box.left - rect.left) / ratio, (box.top - rect.top) / ratio, box.width / ratio, box.height / ratio];
      side.place = [Math.round(side.zone[0] + side.zone[2] / 2), Math.round(side.zone[1] + side.zone[3] / 2)];
    });
    this.fit();
  };

  Stage.prototype.fit = function () {
    var self = this;
    ['my', 'foe'].forEach(function (name) {
      var side = self.sides[name];
      side.scale = side.sprite ? fit(side.zone[2], side.zone[3], side.sprite.width, side.sprite.height) : 1;
    });
  };

  // The sprite of one side as the window shows it (``file``: what ClientUI._set_movie set; '': none)
  Stage.prototype.sprite = function (name, file) {
    var one = this.sides[name], self = this;
    if (one.file === file) return;
    one.file = file;
    one.sprite = null;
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
    });
  };

  // A step is played from now.  ``run`` is what Player made of it: ``{clip}`` (what Store.clip answered)
  // or ``{own}`` (a step the page draws itself), the sides ``user`` and ``target``, ``same`` when one
  // Pokémon is both, ``length`` in milliseconds and ``color`` ([r, g, b]).
  Stage.prototype.play = function (run) {
    var self = this;
    run.t0 = root.performance.now();
    run.shown = -1;                  // the clip's frame whose sounds were played to
    if (run.clip) {
      run.map = mapper(this.place(run.user), this.place(run.target || run.user), run.same, function (x, y) {
        return [x * self.w / 512, y * self.h / 384];
      });
    }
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

  // One frame: the backdrop is behind the canvas; this draws a clip's back plane, the cels of its frame
  // and the Pokémon it does not draw, then its front plane.  What is drawn is ordered by ``z``.
  Stage.prototype.frame = function (now) {
    var ctx = this.ctx, items = [], run = this.run, self = this, seen = {}, planes = null, f, i, k;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, this.w, this.h);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    if (run && now - run.t0 >= run.length) run = this.run = null;      // over: the field as it rests
    if (run && run.clip) {
      f = Math.max(0, Math.min(run.clip.n - 1, Math.floor((now - run.t0) / FRAME)));   // a frame's time is before now
      if (f !== run.shown) {                     // the frames gone by since the one drawn: their sounds
        for (k = run.shown + 1; k <= f; k++) this.sounds(run.clip, k);
        run.shown = f;
      }
      planes = run.clip.planes[f];
      this.plane(ctx, planes.bg);
      for (i = 0; i < run.clip.frames[f].length; i++) this.cel(items, run.clip.frames[f][i], run, now, seen);
      // a Pokémon the clip draws, in a frame that does not draw it, is not there in that frame
      if (run.clip.actors['-1'] && !seen[-1] && this.sides[run.user]) seen[run.user] = true;
      if (run.clip.actors['-2'] && !seen[-2] && this.sides[run.target]) seen[run.target] = true;
    }
    ['foe', 'my'].forEach(function (name) {
      if (!seen[name]) self.resting(items, self.sides[name], run, now);
    });
    items.sort(function (a, b) { return a.z - b.z || a.n - b.n; });
    for (i = 0; i < items.length; i++) items[i].draw(ctx);
    if (planes) this.plane(ctx, planes.fg);
  };

  Stage.prototype.sounds = function (clip, frame) {
    var i;
    for (i = 0; i < clip.cues.length; i++) {
      if (clip.cues[i][0] === frame) this.store.audio.play(clip.cues[i][1], clip.cues[i][2], clip.cues[i][3]);
    }
  };

  function push(items, z, draw) {
    items.push({z: z, n: items.length, draw: draw});
  }

  // One cel of the frame: a Pokémon as the clip poses it, or a picture of the clip's sheet
  Stage.prototype.cel = function (items, cel, run, now, seen) {
    var pattern, sides = this.sides, side, pt, cell, index, tint, paint, picture, zoomX, zoomY;
    if (cel === null) return;                      // the table holds no cel there
    pattern = cel[PATTERN];
    seen[pattern] = true;
    if (cel[VISIBLE] !== 1) return;
    if (pattern < 0) {
      side = sides[pattern === -1 ? run.user : run.target];
      if (!side || !side.sprite) return;
      pt = run.map.at(cel[X], cel[Y], cel[FOCUS]);
      index = frameOf(side, now);
      tint = tone(cel);
      paint = color(cel);
      picture = tint || paint ? shadeOf(side.sprite, index, tint, paint) : pictureOf(side.sprite, index);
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
    push(items, layer(cel[PRIORITY], cel[FOCUS], sides[run.user], sides[run.target]), function (ctx) {
      drawPicture(ctx, picture, pt[0], pt[1], EFFECT_SCALE * cel[ZOOMX] / 100, EFFECT_SCALE * cel[ZOOMY] / 100,
                  cel[ANGLE], !!cel[MIRROR] !== run.map.mirror, cel[OPACITY] / 255, cel[BLEND], false,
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
  // itself shows it: coming out (growing from small, with a flash), going back (shrinking), fainting
  // (sinking and fading), a move without a clip (the user lunges, the target is struck) or a glow.
  Stage.prototype.resting = function (items, side, run, now) {
    var sprite = side.sprite, to, p, q, index, picture, over, dx, dy, sc, a, f, r, cx, cy, rgb;
    if (!sprite) return;
    var t = run && run.own ? (now - run.t0) / 1000 : 0;
    var mine = !!run && run.user === side.name, theirs = !!run && run.target === side.name;
    var x = side.place[0], y = side.place[1], scale = side.scale, alpha = 1, flash = 0, solid = WHITE;
    if (run && run.own) {
      if (run.own === 'fx:sendout' && mine) {
        p = clamp01(t / OWN['fx:sendout']);
        scale *= 0.1 + 0.9 * overshoot(p);
        alpha = Math.min(1, p * 4);
        flash = Math.max(0, 1 - t / 0.25);
      } else if (run.own === 'fx:withdraw' && mine) {
        p = clamp01(t / OWN['fx:withdraw']);
        scale *= 1 - 0.92 * easeIn(p);
        alpha = 1 - 0.7 * easeIn(p);
      } else if (run.own === 'fx:faint' && mine) {
        p = clamp01(t / OWN['fx:faint']);
        y += easeIn(p) * sprite.height * scale * 0.3;
        alpha = 1 - easeIn(p);
      } else if (run.own === 'fx:hit') {
        if (mine) {                                   // at the other one, and back
          to = this.sides[run.target];
          p = t < 0.15 ? easeInOut(t / 0.15) : t < 0.25 ? 1 : 1 - easeInOut(clamp01((t - 0.25) / 0.25));
          if (to) {
            x += (to.place[0] - side.place[0]) * 0.22 * p;
            y += (to.place[1] - side.place[1]) * 0.22 * p;
          }
        } else if (theirs && t >= HIT_AT) {           // struck: a flash, a shake
          q = clamp01((t - HIT_AT) / 0.25);
          flash = q < 0.2 || (q >= 0.4 && q < 0.6) ? 1 : 0;
          x += (1 - q) * 7 * Math.sin(q * Math.PI * 6);
        }
      } else if (mine) {                              // a status, the weather: a glow in the move's colour
        p = clamp01(t / (run.length / 1000));
        flash = Math.sin(Math.PI * p) * 0.5;
        solid = run.color || WHITE;
      }
    }
    index = frameOf(side, now);
    picture = pictureOf(sprite, index);
    over = flash > 0 ? solidOf(sprite, index, solid) : null;
    dx = x;
    dy = y;
    sc = scale;
    a = alpha;
    f = flash;
    push(items, side.z, function (ctx) {
      drawPicture(ctx, picture, dx, dy, sc, sc, 0, false, a, 0, true);
      if (over) drawPicture(ctx, over, dx, dy, sc, sc, 0, false, f, 0, true);
    });
    if (run && run.own === 'fx:hit' && theirs && t >= HIT_AT && t < OWN['fx:hit'] - 0.05) {
      cx = side.place[0];                              // the impact: a ring and streaks in the move's colour
      cy = side.place[1];
      rgb = run.color || WHITE;
      r = clamp01((t - HIT_AT) / (OWN['fx:hit'] - 0.05 - HIT_AT));
      push(items, 80, function (ctx) { burst(ctx, cx, cy, r, rgb); });
    }
  };

  function burst(ctx, x, y, q, rgb) {
    var a = 1 - q, radius = 12 + 74 * easeOut(q), i, ang, len;
    ctx.globalAlpha = a * 0.85;
    ctx.fillStyle = ctx.strokeStyle = 'rgb(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ')';
    ctx.lineWidth = 5 * (1 - q) + 1;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    ctx.stroke();
    for (i = 0; i < 10; i++) {
      ang = i / 10 * 2 * Math.PI + 0.3;
      len = (16 + 26 * ((i * 7) % 5) / 5) * (1 - 0.5 * q);
      ctx.beginPath();
      ctx.moveTo(x + Math.cos(ang) * radius, y + Math.sin(ang) * radius);
      ctx.lineTo(x + Math.cos(ang) * (radius + len), y + Math.sin(ang) * (radius + len));
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  // A plane over the whole field: a colour, or a picture tiled over it (the planes are made for the
  // animation's own screen, so they are scaled to cover the field) at an offset, with an opacity.
  Stage.prototype.plane = function (ctx, one) {
    var s, iw, ih, x0, y0, x, y;
    if (one.picture) {
      if (one.opacity <= 0) return;
      s = Math.max(this.w / one.picture.width, this.h / one.picture.height);
      iw = one.picture.width * s;
      ih = one.picture.height * s;
      x0 = ((-one.x * s) % iw + iw) % iw - iw;          // the picture's left edge is at -x (RGSS Plane#ox)
      y0 = ((-one.y * s) % ih + ih) % ih - ih;
      ctx.globalAlpha = Math.min(1, one.opacity / 255);
      for (x = x0; x < this.w; x += iw) {
        for (y = y0; y < this.h; y += ih) ctx.drawImage(one.picture, x, y, iw + 0.5, ih + 0.5);
      }
      if (one.colour[3]) {                             // the plane's colour: over all it drew
        ctx.fillStyle = 'rgba(' + one.colour[0] + ',' + one.colour[1] + ',' + one.colour[2] + ',' +
                        Math.min(1, one.colour[3] / 255) + ')';
        ctx.fillRect(0, 0, this.w, this.h);
      }
      ctx.globalAlpha = 1;
    } else if (one.colourOpacity > 0) {
      ctx.fillStyle = 'rgba(' + one.colour[0] + ',' + one.colour[1] + ',' + one.colour[2] + ',' +
                      Math.min(1, one.colourOpacity / 255) + ')';
      ctx.fillRect(0, 0, this.w, this.h);
    }
  };

  // ---- the window's player -------------------------------------------------------------------

  function Player(ui) {
    this.ui = ui;
    this.store = new Store('assets/fx/');
    this.store.audio = new Sound(this.store);
    this.on = false;               // the "Animation" box
    this.sound = true;             // the "Sound" box
    this.usable = false;           // the assets carry animations, and this is a battle against the computer
    this.armed = null;             // what the server was last told (watch)
    this.stage = null;             // made when the animations are first switched on
    this.playing = null;           // the beat being played
    this.token = null;             // which beat the store is being waited for
  }

  // The two boxes of the left column; the setting is kept from one visit to the next, and on unless it
  // was switched off.  A window without animations to play (the assets have none; online the server
  // sends no beats) shows the box greyed, with why.
  Player.prototype.bind = function () {
    var self = this, ui = this.ui, settings = {}, has = !!(PBE.config && PBE.config.fx);
    this.usable = has && !ui.online;
    this.animLabel = byId('fx_anim');
    this.animInput = this.animLabel.querySelector('input');
    this.soundLabel = byId('fx_sound');
    this.soundInput = this.soundLabel.querySelector('input');
    try { settings = root.JSON.parse(root.localStorage.getItem(SETTING) || '{}') || {}; } catch (e) { settings = {}; }
    this.sound = settings.sound !== false;
    byId('fx_toggles').classList.toggle('hidden', !has);
    this.animInput.onchange = function () { self.set(self.animInput.checked); };
    this.soundInput.onchange = function () { self.setSound(self.soundInput.checked); };
    U.setTip(this.animLabel, this.usable ? 'Play the battle as it happens: every move, a Pokémon coming out or fainting.' :
             ui.online ? 'The animations are not played online: the game server sends the battle event by event.' :
             'The assets carry no animations (resource/assets/fx).');
    U.setTip(this.soundLabel, 'The sounds that go with the animations.');
    root.document.addEventListener('click', function () { self.store.audio.unlock(); });
    root.document.addEventListener('keydown', function () { self.store.audio.unlock(); });
    this.set(settings.on !== false);
  };

  Player.prototype._save = function () {
    try {
      root.localStorage.setItem(SETTING, root.JSON.stringify({on: this.on, sound: this.sound}));
    } catch (e) { /* kept for this visit only */ }
  };

  Player.prototype._show = function () {
    this.ui._set_check(this.animLabel, this.animInput, this.on, this.usable);
    this.ui._set_check(this.soundLabel, this.soundInput, this.on && this.sound, this.usable && this.on);
  };

  // The animations on or off.  Off, the window is what it is without them: the page says the server to
  // send the events one by one again, and a beat being played is shown to its end at once.
  Player.prototype.set = function (on) {
    on = !!on && this.usable;
    if (on !== this.on) {
      this.interrupt();
      this.on = on;
      root.document.documentElement.setAttribute('data-fx', on ? 'on' : 'off');
      if (on) {
        if (!this.stage) {
          this.stage = new Stage(byId('fxBack'), this.store, {my: this.ui.myPivot, foe: this.ui.foePivot});
        }
        this.stage.on = true;
        this.store.ready();
        this.sprite('my', this.ui.myPivot._movie || '');
        this.sprite('foe', this.ui.foePivot._movie || '');
        this.layout();
        this.stage.wake();
      } else if (this.stage) {
        this.stage.on = false;
      }
      if (this.ui._battle_started && !this.ui._battle_over) this.arm();     // a battle on the server, now
      if (this.ui.relayout) this.ui.relayout();
    }
    this.store.audio.on = this.on && this.sound;
    this._save();
    this._show();
  };

  Player.prototype.setSound = function (on) {
    this.sound = !!on;
    this.store.audio.on = this.on && this.sound;
    this._save();
    this._show();
  };

  // the window was laid out again (another size, a phone turned): where the Pokémon stand
  Player.prototype.layout = function () {
    if (this.on && this.stage) this.stage.layout();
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
  // nothing of it itself -- the player shows its lines, updates the field as its HP changes, and tells
  // the server when it is done.  A message that is not a beat ends the beat being played first.
  Player.prototype.takes = function (msg) {
    var self = this;
    if (!this.on || !msg || !msg.beat) {
      this.interrupt();
      return false;
    }
    this._take(msg.beat, msg.state, function () { self.ui.client.presented(); });
    return true;
  };

  // One snapshot of a replay: true when its beat is played (``done`` is called then; a replay saved
  // without beats is shown as it always was).
  Player.prototype.replay = function (snap, done) {
    if (!this.on || !snap.beat) return false;
    this._take(snap.beat, snap.state, done);
    return true;
  };

  // The beat being played is over now: what it had not shown yet is shown at once (its lines; the field
  // is set to the state the battle had at its end), and the server is not told of it.
  Player.prototype.interrupt = function () {
    var playing = this.playing, i;
    if (!playing) return;
    this.playing = null;
    this.token = null;
    for (i = 0; i < playing.timers.length; i++) root.clearTimeout(playing.timers[i]);
    for (i = 0; i < playing.rest.length; i++) playing.rest[i].fn(true);
    if (this.stage) this.stage.stop();
    this.ui.update(playing.state, null);
  };

  Player.prototype._take = function (beat, state, done) {
    var self = this, ui = this.ui, token = {};
    this.interrupt();
    this.token = token;
    var playing = this.playing = {timers: [], rest: [], state: state};
    playing.rest.push({fn: function () {            // the catalog is not there yet: all it says, at once
      self._say(lines(beat));
    }});
    this.store.ready().then(function () {
      if (self.token !== token || self.playing !== playing) return;
      self.store.prefetch(state);
      self._plan(playing, beat, state, done);
    });
  };

  Player.prototype._say = function (texts) {
    var ui = this.ui, i;
    for (i = 0; i < texts.length; i++) ui._append_battle_log_line(texts[i]);
    if (texts.length) ui.log_scroll_end();
  };

  // The beat along its plan: a timer per cue (``skip`` when the beat is ended from outside: the lines
  // are shown, the field is not set to a state in between) and one for its end.
  Player.prototype._plan = function (playing, beat, state, done) {
    var self = this, ui = this.ui, plan = PBE.fx.plan(beat, this.store.index.clips), unapplied = [], faints = [];
    (beat.parts || []).forEach(function (part) {
      if (part.lines) return;
      ['start', 'hit', 'end'].forEach(function (when) {
        (part[when] || []).forEach(function (item) {
          if (item[0] !== 'log') unapplied.push(item);       // the HP not shown yet, in order
        });
      });
      if (part.kind === 'faint' && part.user) faints.push(part.user);
    });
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
    plan.cues.forEach(function (cue) {
      later(cue.t, function () { self._cue(playing, beat, cue, state, unapplied, faints, false); });
    });
    later(plan.length, function (skip) {
      if (skip) return;
      self.playing = null;
      if (self.stage) self.stage.stop();
      if (done) done();
    });
  };

  // One cue: its lines go into the log; the HP it tells of is taken off the field (the state of the
  // beat is that of its end: what was not shown yet is put back); a step starts.
  Player.prototype._cue = function (playing, beat, cue, state, unapplied, faints, skip) {
    var ui = this.ui, part = beat.parts[cue.part], texts = [], changed = false, i;
    cue.items.forEach(function (item) {
      if (item[0] === 'log') texts.push(item[1]);
      else {
        i = unapplied.indexOf(item);
        if (i >= 0) unapplied.splice(i, 1);
        changed = true;
      }
    });
    this._say(texts);
    if (skip) return;
    if (cue.phase === 'start') {
      if (part.kind === 'sendout') ui.update(this._stateAt(state, unapplied, faints), null);   // the one that came out
      this._step(playing, part);
    }
    if (changed) ui.update(this._stateAt(state, unapplied, faints), null);
  };

  // The state of the field as it is at a point of the beat: the HP the beat had not told of yet is put
  // back, and a Pokémon that faints later in the beat is still up (the window clears it at the end).
  Player.prototype._stateAt = function (state, unapplied, faints) {
    var copy = root.JSON.parse(root.JSON.stringify(state || {})), teams = {my: copy.my_team, foe: copy.foe_team}, i, team;
    for (i = 0; i < unapplied.length; i++) {
      team = teams[unapplied[i][1]];
      if (team && team.pkms && team.pkms[unapplied[i][2]]) {
        team.pkms[unapplied[i][2]].hp_perc = (team.pkms[unapplied[i][2]].hp_perc || 0) - unapplied[i][3];
      }
    }
    for (i = 0; i < faints.length; i++) {
      team = teams[faints[i][0]];
      if (team && team.pkms && team.pkms[faints[i][1]]) team.pkms[faints[i][1]].alive = true;
    }
    return copy;
  };

  // A step of the beat starts: its clip (loaded once; a move whose clip cannot be had is drawn as one
  // without) or what the page draws itself.  A step the battle tells of nobody (the weather) has no
  // Pokémon to be drawn on: its clip is played on the field as a whole, and nothing of it is drawn.
  Player.prototype._step = function (playing, part) {
    var self = this, store = this.store, id = part.clip;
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
      this.stage.play({own: own, user: user, target: target, same: target === null || target === user,
                       length: seconds(part, store.index.clips) * 1000, color: color});
      return;
    }
    store.clip(id).then(function (clip) {
      if (self.playing !== playing) return;                     // the beat was ended from outside
      if (!clip) {
        self._step(playing, {kind: part.kind, clip: null, user: part.user, target: part.target, move: part.move});
        return;
      }
      self.stage.play({clip: clip, user: user, target: target, same: target === null || target === user,
                       length: clip.n * FRAME});
    });
  };

  PBE.fx = {
    OWN: OWN, LATENCY: LATENCY, AFTER_CLIP: AFTER_CLIP, MOST_LINES: MOST_LINES, HIT_AT: HIT_AT,
    SPRITE_SCALE: SPRITE_SCALE, ZONE_SHARE: ZONE_SHARE, EFFECT_SCALE: EFFECT_SCALE,
    plan: plan, lines: lines, seconds: seconds, lands: lands, fit: fit, sampling: sampling, mapper: mapper,
    layer: layer,
    planeStates: planeStates, Store: Store, Stage: Stage, Player: Player
  };
})(typeof window !== 'undefined' ? window : globalThis);
