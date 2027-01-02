"""The stage: the field of the desktop window as the window draws it while the battle is animated.

A widget over the backdrop (``Client_UI.bg``), under the labels of the field, that paints one frame: the
backdrop itself (moved by the camera), what stays on the field behind everything, a clip's back plane, the cels
of its frame and the two Pokémon, ordered by ``z``, then its front plane and what stays on the field in front.
It is what ``Stage`` is in ``web/fx.js``, drawn with Qt instead of a canvas (``ui/fx_paint.py``), from the same
plan and geometry (``ui/fx_plan.py``) and the same files (``ui/fx_store.py``).

The window's thread draws.  While something moves (a clip, a step the window draws itself, the camera after a
blow, what stays on the field) the stage paints as often as the screen shows; at rest it looks again when a
sprite's next frame is due, and otherwise sleeps.  ``ui/fx_player.py`` hands it what to play.
"""
import math
import traceback

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QWidget

from ui import fx_paint as paint
from ui import fx_plan as plan

MOVING = 1000 / 60                 # ms: a frame's time while something moves
LEAST, MOST = 16, 2000             # ms: how soon the stage looks again at rest, and how late
CORNER = 12                        # the radius of the field's corners (QLabel#FieldBackdrop), inside its border
HIT_SECONDS = plan.beats.OWN_SECONDS[plan.HIT]     # how long the window draws a move without a clip


def frame_of(side, now):
    """The frame of a sprite's animation at ``now``: its frames are shown for their delays, one after another."""
    ends = side.sprite.ends
    t = (now - side.started) % ends[-1]
    for i, end in enumerate(ends):
        if t < end:
            return i
    return len(ends) - 1


def _colour(rgb, alpha=1):
    """A colour of a plane as Qt takes it: whole levels (the clips' files and ``fx_plan.plane_states`` give floats)."""
    return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(round(min(1, alpha) * 255)))


class Side(object):
    def __init__(self, name, z):
        self.name = name
        self.z = z
        self.file = ''                # the sprite as the window names it (pkm/<file>.gif); '': none
        self.sprite = None            # its frames, once they are read
        self.zone = (0, 0, 0, 0)      # where it may stand: left, top, width, height (the field's own coordinates)
        self.place = (0, 0)           # its centre
        self.scale = 1
        self.top = None               # where what is drawn of it starts, once that is known (fx_plan.plate_tops)
        self.started = 0              # when its animation was started
        self.gone = False             # it went back, or fainted: not drawn as it rests until another is set


class Stage(QWidget):
    def __init__(self, window, store, sound, clock):
        super().__init__(window)
        self.window = window          # the battle window: its two labels show a file that is no GIF themselves
        self.store, self.sound, self.clock = store, sound, clock
        self.fitted = None            # told whenever a side is fitted again (the player puts the plates over it)
        self.w, self.h = plan.FIELD_W, plan.FIELD_H
        self.rest = None               # the window's own picture of the field, filling its box
        self.on = False
        self.run = None               # the step being played
        self.speed = 1
        self.calm = False             # less motion asked for: nothing shakes or lunges (the page follows the system's setting)
        self.sides = {'my': Side('my', plan.MY_Z), 'foe': Side('foe', plan.FOE_Z)}
        self.layers = []              # what stays on the field: the weather, the terrain
        self.kept = None              # the clips they come from, as they are now
        self.blows = []               # the blows the camera is still moved by (struck)
        self.tints = {}               # the Pokémon a move just landed on, and the move's colour
        self.tips = {}                # side: what to say of the Pokémon when the pointer is on it
        self.failed = 0               # frames that could not be drawn (said on the console; the window goes on)
        self.setObjectName('FxStage')
        self.setMouseTracking(True)
        self._clip = QPainterPath()
        self._clip.addRoundedRect(QRectF(1, 1, self.w - 2, self.h - 2), CORNER - 1, CORNER - 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self.repaint)

    # ---- where things stand ----------------------------------------------------------------------

    def set_backdrop(self, pixmap):
        image = pixmap.toImage() if pixmap is not None and not pixmap.isNull() else None
        if image is None:
            self.rest = None
        else:
            scaled = image.scaled(self.w, self.h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self.rest = paint.Pic(scaled)

    def layout(self, zones):
        """Where each Pokémon may stand (``fx_plan.ZONES``: its pivot's box, in the window's coordinates), said
        in the stage's own: the stage stands where the backdrop's box does (``fx_plan.FIELD_AT``).  The window
        is the desk's layout: the feet keep to the picture's ground (``feet_of``, pending issue 206), as the
        page's stage does on a desk."""
        self.at = (self.x(), self.y())
        for name, side in self.sides.items():
            side.zone = (zones[name][0] - self.at[0], zones[name][1] - self.at[1], zones[name][2], zones[name][3])
            side.feet = plan.feet_of(side.zone, 'desktop', name)
            side.place = plan.place_of(side.zone, None, 0, 1)     # the middle, as the page's stage says first
        self.fit()

    def fit(self):
        """How big each side's Pokémon is shown, and where what is drawn of it starts: the sprite's box about the
        place, less the rows it has over its top-most pixel; a file that is no GIF is the window's own picture of
        it (its label's movie), its size as it is, over the line its feet keep to."""
        for name, side in self.sides.items():
            side.scale = plan.fit(side.zone[2], side.zone[3], side.sprite.width, side.sprite.height) if side.sprite else 1
            side.top = None
            if side.sprite is not None:
                side.place = plan.place_of(side.zone, side.feet, side.sprite.height, side.scale)
                ink_top = getattr(side.sprite, 'top', None)       # not set: the picture is drawn from its first row on
                side.top = side.place[1] + ((ink_top or 0) - side.sprite.height / 2) * side.scale
            elif side.file:
                label = getattr(self.window, name + 'Pivot', None)
                movie = label.movie() if label is not None else None
                image = movie.currentImage() if movie is not None else None
                if image is not None and not image.isNull():
                    side.place = plan.place_of(side.zone, side.feet, image.height(), 1)
                    side.top = side.place[1] - image.height() / 2
        if self.fitted is not None:
            self.fitted()

    # The sprite of one side as the window shows it (``file``: what Client_UI.change_movie set; '': none).
    # Says through ``drawn(name, yes)`` whether it draws the Pokémon itself: a file that is no GIF is shown by
    # the window's own label, as it was without animations.
    def sprite(self, name, file):
        one = self.sides.get(name)
        if one is None or one.file == file:
            return
        one.file, one.sprite, one.gone = file, None, False
        one.started = self.clock()
        self.fit()
        if file:
            one.sprite = self.store.sprite(file)
            one.started = self.clock()
            self.fit()
        self.drawn(name, one.sprite is not None)
        self.wake()

    def drawn(self, name, yes):
        """The stage draws the Pokémon of side ``name`` itself from now (``yes``), or leaves it to the window's
        own label.  The player tells the window (it hides the label while the stage draws the Pokémon)."""

    def place(self, name):
        return self.sides[name].place if name in self.sides else (self.w / 2, self.h / 2)

    # How the animation's own screen lies on the field for a step whose clip's two cels stand for ``user`` and
    # ``target``; the mapping says which they are.
    def mapping(self, user, target, same):
        mapping = plan.mapper(self.place(user), self.place(target or user), same,
                              lambda x, y: (x * self.w / 512, y * self.h / 384))
        mapping.user, mapping.target = user, target or user
        return mapping

    # ---- what is played --------------------------------------------------------------------------

    def play(self, run):
        """A step is played from now.  ``run`` is what the player made of it: ``clip`` (what ``Store.clip``
        answered) or ``own`` (a step the window draws itself), the sides ``user`` and ``target``, ``same`` when
        one Pokémon is both, ``length`` in milliseconds and ``color`` ((r, g, b))."""
        run = dict(run)
        run['t0'] = self.clock()
        run['t'] = 0                  # the step's own time: ``speed`` times the time gone by
        run['speed'] = self.speed or 1
        run['shown'] = -1             # the clip's frame whose sounds were played to
        if run.get('clip'):
            user, target = plan.actors(run['clip'], run.get('user'), run.get('target'))     # as its two cels stand for them
            run['map'] = self.mapping(user, target, run.get('same'))
        self.run = run
        self.wake()

    def stop(self):
        """The step being played is over before its time (the window moved on): the field as it rests."""
        self.run = None

    def reset(self):
        """Another battle: nothing is played, nothing stays on the field."""
        self.run = None
        self.blows, self.tints = [], {}
        self.field(None, None)

    def set_on(self, on):
        self.on = bool(on)
        if self.on:
            self.show()
            self.wake()
        else:
            self._timer.stop()
            self.hide()

    # ---- the camera -------------------------------------------------------------------------------

    def camera(self, now):
        """``{'x', 'y', 'z', 'cx', 'cy'}``: the field is shown moved by (x, y), scaled by ``z`` about (cx, cy): what
        the blows not yet over add up to."""
        out = {'x': 0.0, 'y': 0.0, 'z': 1.0, 'cx': self.w / 2, 'cy': self.h / 2}
        for i in range(len(self.blows) - 1, -1, -1):
            age = (now - self.blows[i]['t0']) / 1000
            if age >= plan.BLOW_SECONDS:
                del self.blows[i]
                continue
            one = plan.blow(age, self.blows[i]['power'], self.calm)
            out['x'] += one['x']
            out['y'] += one['y']
            if one['z'] > 1:                          # the latest heavy blow: toward the Pokémon it struck
                out['z'], out['cx'], out['cy'] = one['z'], self.blows[i]['x'], self.blows[i]['y']
                break
        return out

    def struck(self, power, name, rgb):
        """A move landed on the Pokémon ``name``: by ``power`` (``fx_plan.power_of``) the field shakes, a heavy
        blow has the camera go in toward it, and it shows in the move's colour for STRUCK seconds."""
        side = self.sides.get(name)
        if side is None:
            return
        now = self.clock()
        if power > 0:
            self.blows.append({'t0': now, 'power': power, 'x': side.place[0], 'y': side.place[1]})
        if rgb:
            self.tints[name] = {'rgb': rgb, 'until': now + plan.STRUCK * 1000 / (self.speed or 1)}
        self.wake()

    def struck_color(self, name, now):
        """The colour the Pokémon ``name`` is shown in just now (struck), or None."""
        tint = self.tints.get(name)
        if tint is None:
            return None
        if now >= tint['until']:
            del self.tints[name]
            return None
        return tint['rgb']

    # ---- what stays on the field ----------------------------------------------------------------

    def field(self, weather, terrain):
        """What stays on the field while a weather or a terrain lasts: the engine's names for them as the state
        of the battle tells them (None: none).  The look of each is the clip it opens with (``fx_plan.FIELD``)."""
        ids = tuple(plan.FIELD[key] for key in (weather, terrain) if key and key in plan.FIELD)
        if ids == self.kept:
            return
        self.kept = ids
        now = self.clock()
        self.layers = [{'id': id_, 'clip': self.store.clip(id_), 't0': now, 'frame': 0, 'age': 0} for id_ in ids]
        self.wake()

    def _tick(self, layer, now):
        """The frame of its clip a layer shows now (the first of the ones gone over and over, and the next one
        each frame's time, unless less motion was asked for) and how many frames it has been on the field.  The
        clock may say a moment a little before the layer was made (the page's clock did): the layer is then no
        frames old, and shows its first."""
        keep = layer['clip'].keep if layer['clip'] else None
        layer['frame'] = keep['loop'][0] if keep and keep.get('loop') else 0
        layer['age'] = 0 if self.calm else max(0, int((now - layer['t0']) // plan.FRAME))
        if keep and keep.get('loop') and not self.calm:
            layer['frame'] = keep['loop'][0] + layer['age'] % (keep['loop'][1] - keep['loop'][0])

    def _layer_plane(self, add, layer, which, now):
        """A layer's plane (behind everything: 'bg'; in front: 'fg') as it is kept, weaker by ``planes``.
        ``add`` takes what is to be drawn, in front of what was added before it."""
        if not layer['clip'] or not layer['clip'].keep:
            return
        keep = layer['clip'].keep
        if keep.get('hold') is None and not keep.get('tint'):
            return
        if keep.get('hold') is not None:
            one = layer['clip'].planes[keep['hold']][which]
            moved = dict(one, x=one['x'] + layer['age'] * (keep.get('scroll') or 0))
            self.plane(add, 'layer ' + which, moved, keep.get('planes', 1))
        if which == 'bg' and keep.get('tint'):
            tint = keep['tint']
            colour = QColor(tint[0], tint[1], tint[2], int(round(tint[3] * 255)))

            def fill(painter, device):
                painter.save()
                painter.setOpacity(1)
                painter.fillRect(QRectF(0, 0, self.w, self.h), colour)
                painter.restore()
            add(fill, ('layer tint',))

    def _layer_cels(self, items, layer, now):
        """The cels of a layer's frame: what is not a Pokémon, weaker by LAYER."""
        if not layer['clip'] or not layer['clip'].keep or not layer['clip'].keep.get('loop'):
            return
        frame = layer['clip'].frames[min(layer['frame'], layer['clip'].n - 1)]
        run = {'clip': layer['clip'], 'map': self.mapping('my', 'foe', False), 'faint': plan.LAYER}     # as the page's: no
        for cel in frame:                                                                           # user and target
            self.cel(items, cel, run, now, {})

    # ---- one frame --------------------------------------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self.paint(painter, self.clock())
        except Exception:            # a frame that cannot be drawn does not take the window down with it: said,
            self._timer.stop()       # and the stage stops looking (the battle goes on: its cues are not the stage's)
            self.failed += 1
            traceback.print_exc()
        painter.end()
        self._look_again()

    def render(self, now):
        """The frame at ``now`` as a picture (as the window shows it, a pixel of the screen a pixel)."""
        image = QImage(self.w, self.h, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        self.paint(painter, now)
        painter.end()
        return image

    def paint(self, painter, now):
        """One frame at ``now`` (ms)."""
        cam, items, front = self.frame(now)
        z = cam['z']
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setClipPath(self._clip)
        painter.translate(cam['x'] + cam['cx'] * (1 - z), cam['y'] + cam['cy'] * (1 - z))
        painter.scale(z, z)
        device = z * self.devicePixelRatioF()
        for item in items:
            item['draw'](painter, device)
        for draw in front:
            draw(painter, device)
        painter.restore()

    def frame(self, now):
        """What is drawn at ``now``: the camera, the items to draw in the order of their ``z`` (each with what it
        is: ``what``), and what is drawn in front of them all."""
        cam = self.camera(now)
        items, seen, planes, front = [], {}, None, []
        n = [0]

        def add(z, draw, what):                      # what is drawn among the items, in the order of ``z``
            items.append({'z': z, 'n': n[0], 'draw': draw, 'what': what})
            n[0] += 1
        self._backdrop(add, cam)
        for layer in self.layers:
            self._tick(layer, now)
        for layer in self.layers:
            self._layer_plane(lambda draw, what: add(0, draw, what), layer, 'bg', now)
        run = self.run
        if run is not None:
            run['t'] = (now - run['t0']) * run['speed']
            if run['t'] >= run['length']:             # over: the field as it rests
                if plan.goes_away(run.get('own')) and run.get('user') in self.sides:
                    self.sides[run['user']].gone = True    # ... without the Pokémon that went back or fainted
                self.run = run = None
        if run is not None and run.get('clip'):
            clip = run['clip']
            f = max(0, min(clip.n - 1, int(run['t'] // plan.FRAME)))      # a frame's time is before now
            if f != run['shown']:                     # the frames gone by since the one drawn: their sounds
                for k in range(run['shown'] + 1, f + 1):
                    self.sounds(clip, k)
                run['shown'] = f
            planes = clip.planes[f]
            self.plane(lambda draw, what: add(0, draw, what), 'plane bg', planes['bg'])
            # one Pokémon is both: its cels are the one sprite's, and the last of them in a frame says how it
            # is shown there (as Essentials' player sets the one sprite cel by cel); the others are not drawn
            last = -1
            if run['map'].user == run['map'].target:
                last = max((i for i, cel in enumerate(clip.frames[f]) if cel is not None and cel[plan.PATTERN] < 0),
                           default=-1)
            for i, cel in enumerate(clip.frames[f]):
                if i != last and last >= 0 and cel is not None and cel[plan.PATTERN] < 0:
                    continue
                self.cel(items, cel, run, now, seen)
            # a Pokémon the clip draws is the clip's to draw, as it poses it; in a frame that does not draw it, it
            # is not there in that frame (never as it rests over what the clip poses: a jump, a dash, a Pokémon
            # the clip hides or fades)
            if clip.actors.get(-1) and run['map'].user in self.sides:
                seen[run['map'].user] = True
            if clip.actors.get(-2) and run['map'].target in self.sides:
                seen[run['map'].target] = True
        for layer in self.layers:
            self._layer_cels(items, layer, now)
        for name in ('foe', 'my'):
            if name not in seen:
                self.resting(items, self.sides[name], run, now)
        items.sort(key=lambda item: (item['z'], item['n']))
        if planes is not None:
            self.plane(lambda draw, what: front.append(draw), 'plane fg', planes['fg'])
        for layer in self.layers:
            self._layer_plane(lambda draw, what: front.append(draw), layer, 'fg', now)
        return cam, items, front

    def sounds(self, clip, frame):
        for cue in clip.cues:
            if cue[0] == frame:
                self.sound.play(cue[1], cue[2], cue[3])

    def _push(self, items, z, draw, what):
        items.append({'z': z, 'n': len(items), 'draw': draw, 'what': what})

    def _backdrop(self, add, cam):
        """The window's own picture of the field, as it fills its box, and a little larger while the camera is
        moved, that no edge of the field be left bare."""
        if self.rest is None:
            return
        s = 1 + 2 * max(abs(cam['x']), abs(cam['y'])) / max(1, min(self.w, self.h))
        pic = self.rest
        box = QRectF((self.w - self.w * s) / 2, (self.h - self.h * s) / 2, self.w * s, self.h * s)

        def draw(painter, device):
            painter.save()
            painter.setOpacity(1)
            painter.setCompositionMode(paint.SOURCE_OVER)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, s != 1)
            painter.drawImage(box, pic.image)
            painter.restore()
        add(-1000, draw, ('backdrop', s))

    def cel(self, items, cel, run, now, seen):
        """One cel of the frame: a Pokémon as the clip poses it (in the colour of the move that just landed on
        it, struck), or a picture of the clip's sheet.  ``run['faint']``: how strong a cel is that is not of the
        step itself (what stays on the field)."""
        if cel is None:
            return                                   # the table holds no cel there
        pattern = cel[plan.PATTERN]
        seen[pattern] = True
        if cel[plan.VISIBLE] != 1:
            return
        sides = self.sides
        if pattern < 0:
            side = sides.get(run['map'].user if pattern == -1 else run['map'].target)     # the Pokémon its cel stands for
            if side is None or side.sprite is None:
                return
            x, y = run['map'].at(cel[plan.X], cel[plan.Y], cel[plan.FOCUS], pattern)
            index = frame_of(side, now)
            struck = self.struck_color(side.name, now)
            tint, pulled = plan.tone(cel), plan.color(cel)
            frame = side.sprite.frames[index]
            if struck:
                picture = frame.shade(solid=struck)
            else:
                picture = frame.shade(tint, pulled) if tint or pulled else frame
            zoom_x, zoom_y = side.scale * cel[plan.ZOOMX] / 100, side.scale * cel[plan.ZOOMY] / 100
            angle, mirror, alpha = cel[plan.ANGLE], bool(cel[plan.MIRROR]), cel[plan.OPACITY] / 255
            what = ('pokemon', side.name, index, x, y, zoom_x, zoom_y, angle, mirror, alpha, tint, pulled, struck)

            def draw(painter, device):
                paint.draw(painter, picture, x, y, zoom_x, zoom_y, angle, mirror, alpha, 0, True, device=device)
            self._push(items, side.z, draw, what)
            return
        cell = run['clip'].cells.get(pattern)
        if cell is None:
            return
        x, y = run['map'].at(cel[plan.X], cel[plan.Y], cel[plan.FOCUS])
        tint, pulled = plan.tone(cel), plan.color(cel)
        picture = cell.picture.shade(tint, pulled) if tint or pulled else cell.picture
        z = plan.layer(cel[plan.PRIORITY], cel[plan.FOCUS], sides.get(run['map'].user), sides.get(run['map'].target))
        zoom_x, zoom_y = plan.effect_scale(self.w) * cel[plan.ZOOMX] / 100, plan.effect_scale(self.w) * cel[plan.ZOOMY] / 100
        angle = cel[plan.ANGLE]
        # only the pictures between the two Pokémon follow the line the other way (issue 128): one made
        # for a Pokémon's place was drawn to be seen as it is, whichever way the line runs
        mirror = bool(cel[plan.MIRROR]) != (run['map'].mirror and cel[plan.FOCUS] == 3)
        alpha = cel[plan.OPACITY] / 255 * (run.get('faint') or 1)
        blend = cel[plan.BLEND]
        off_x, off_y = cell.left - plan.CELL / 2, cell.top - plan.CELL / 2
        what = ('cel', pattern, x, y, zoom_x, zoom_y, angle, mirror, alpha, blend, tint, pulled)

        def draw(painter, device):
            paint.draw(painter, picture, x, y, zoom_x, zoom_y, angle, mirror, alpha, blend, False, off_x, off_y,
                       device=device)
        self._push(items, z, draw, what)

    def resting(self, items, side, run, now):
        """A Pokémon as it stands when no clip says otherwise -- as it rests, and as a step the window draws
        itself shows it (``fx_plan.pose``): coming out, going back, fainting, a move without a clip (the user
        lunges, the target is struck), or a glow.  Shown in the colour of the move that just landed on it."""
        sprite = side.sprite
        if not sprite or side.gone:
            return
        t = run['t'] / 1000 if run is not None and run.get('own') else 0
        calm = self.calm if run is not None and run.get('own') else False
        target = self.sides.get(run.get('target')) if run is not None else None
        to = target.place if target is not None else side.place
        shown = plan.pose(run if run is not None and run.get('own') else {}, side, t, calm, side.place, to)
        index = frame_of(side, now)
        rgb = self.struck_color(side.name, now)
        picture = sprite.frames[index].shade(solid=rgb) if rgb else sprite.frames[index]
        over = sprite.frames[index].shade(solid=shown['solid']) if shown['flash'] > 0 else None
        dx, dy, sc, a, f = side.place[0] + shown['dx'], side.place[1] + shown['dy'], side.scale * shown['scale'], shown['alpha'], shown['flash']
        what = ('resting', side.name, index, dx, dy, sc, a, f, rgb)
        hit = (run is not None and run.get('own') == plan.HIT and run.get('target') == side.name
               and run['t'] / 1000 >= plan.HIT_AT and run['t'] / 1000 < HIT_SECONDS - 0.05)

        def draw(painter, device):
            paint.draw(painter, picture, dx, dy, sc, sc, 0, False, a, 0, True, device=device)
            if over is not None:
                paint.draw(painter, over, dx, dy, sc, sc, 0, False, f, 0, True, device=device)
        self._push(items, side.z, draw, what)
        if hit:                                      # the impact: a ring and streaks in the move's colour
            cx, cy = side.place
            rgb = run.get('color') or plan.WHITE
            q = plan.clamp01((run['t'] / 1000 - plan.HIT_AT) / (HIT_SECONDS - 0.05 - plan.HIT_AT))
            self._push(items, 80, lambda painter, device: burst(painter, cx, cy, q, rgb, self.w / 600.0), ('burst', cx, cy, q, rgb))
        if run is not None and run.get('own'):
            pokeball = plan.ball(run, side, run['t'] / 1000, self.calm, self.w, self.h)
            if pokeball is not None:
                self._push(items, 80, lambda painter, device, b=pokeball: draw_ball(painter, b),
                           ('ball', side.name, pokeball['x'], pokeball['y']))

    def plane(self, add, label, one, factor=None):
        """A plane over the whole field: a colour, or a picture tiled over it (the planes are made for the
        animation's own screen, so they are scaled to cover the field) at an offset, with an opacity; ``factor``:
        how strong it is (what stays on the field is weaker).  ``add(draw, what)`` takes what is drawn."""
        factor = factor or 1
        picture = one['picture']
        colour = one['colour']
        if picture is not None:
            if one['opacity'] * factor <= 0:
                return
            s = max(self.w / picture.width, self.h / picture.height)
            iw, ih = picture.width * s, picture.height * s
            x0 = ((-one['x'] * s) % iw + iw) % iw - iw     # the picture's left edge is at -x (RGSS Plane#ox)
            y0 = ((-one['y'] * s) % ih + ih) % ih - ih
            opacity = min(1, one['opacity'] / 255 * factor)
            over = _colour(colour, min(1, colour[3] / 255 * factor)) if colour[3] else None
            image = picture.image

            def draw(painter, device):
                painter.save()
                painter.setOpacity(opacity)
                painter.setCompositionMode(paint.SOURCE_OVER)
                painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
                x = x0
                while x < self.w:
                    y = y0
                    while y < self.h:
                        painter.drawImage(QRectF(x, y, iw + 0.5, ih + 0.5), image)
                        y += ih
                    x += iw
                if over is not None:                  # the plane's colour: over all it drew
                    painter.fillRect(QRectF(0, 0, self.w, self.h), over)
                painter.restore()
            add(draw, ('plane', label, 'picture', one['x'], one['y'], opacity, colour[3] / 255 * factor))
        elif one['colourOpacity'] * factor > 0:
            opacity = min(1, one['colourOpacity'] / 255 * factor)
            fill = _colour(colour, opacity)

            def draw(painter, device):
                painter.save()
                painter.setOpacity(1)
                painter.fillRect(QRectF(0, 0, self.w, self.h), fill)
                painter.restore()
            add(draw, ('plane', label, 'colour', opacity))

    # ---- when the stage paints --------------------------------------------------------------------

    def wake(self):
        """Something moves, or may: look at the field again soon (nothing is done while the stage is off)."""
        if self.on and not self._timer.isActive():
            self._look_again()

    def _look_again(self):
        delay = self._delay(self.clock()) if self.on else None
        if delay is not None:
            self._timer.start(max(0, int(delay)))

    def _delay(self, now):
        """How long before the field can look different: as often as the screen shows while something moves; at
        rest, until a sprite's next frame is due."""
        if self.run is not None or self.blows or self.tints:
            return MOVING
        for layer in self.layers:
            keep = layer['clip'].keep if layer['clip'] else None
            if keep and keep.get('loop') and not self.calm:
                return MOVING
        best = None
        for side in self.sides.values():
            if side.sprite is None or side.gone:
                continue
            due = side.started + side.sprite.ends[frame_of(side, now)] - now
            best = due if best is None else min(best, due)
        return None if best is None else max(LEAST, min(MOST, best))

    # what to say of a Pokémon when the pointer is on it (the window's own label is not shown then)
    def mouseMoveEvent(self, event):
        text = ''
        if self.on:
            for name, side in self.sides.items():
                if side.sprite is not None and not side.gone:
                    half_w, half_h = side.sprite.width * side.scale / 2, side.sprite.height * side.scale / 2
                    if abs(event.x() - side.place[0]) <= half_w and abs(event.y() - side.place[1]) <= half_h:
                        tell = self.tips.get(name)
                        text = (tell() or '') if tell else ''
        if text != self.toolTip():
            self.setToolTip(text)


def burst(painter, x, y, q, rgb, k=1.0):
    """The impact of a move the window draws itself: a ring and ten streaks in the move's colour, going out and
    fading (``q`` from 0 to 1; ``k`` is the field's width against the desk's 600)."""
    a, radius = 1 - q, (12 + 74 * plan.ease_out(q)) * k
    painter.save()
    painter.setOpacity(a * 0.85)
    painter.setPen(QPen(QColor(rgb[0], rgb[1], rgb[2]), (5 * (1 - q) + 1) * k, Qt.SolidLine, Qt.FlatCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QPointF(x, y), radius, radius)
    for i in range(10):
        ang = i / 10 * 2 * math.pi + 0.3
        length = (16 + 26 * ((i * 7) % 5) / 5) * (1 - 0.5 * q) * k
        painter.drawLine(QPointF(x + math.cos(ang) * radius, y + math.sin(ang) * radius),
                         QPointF(x + math.cos(ang) * (radius + length), y + math.sin(ang) * (radius + length)))
    painter.restore()


def draw_ball(painter, b):
    """Draw a simple Poké Ball (with optional release burst or recall beam) for sendout/withdraw."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    k = b.get('k', 1.0)                            # the field's width against the desk's 600 (from plan.ball)
    beam = b.get('beam')
    if beam is not None:
        painter.setOpacity(beam['alpha'])
        painter.setPen(QPen(QColor(255, 80, 100), 6 * k, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(beam['x0'], beam['y0']), QPointF(beam['x1'], beam['y1']))
        painter.setPen(QPen(QColor(255, 220, 225), 2 * k, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(beam['x0'], beam['y0']), QPointF(beam['x1'], beam['y1']))
    release = b.get('burst')
    if release is not None:
        painter.setOpacity(release['alpha'])
        painter.setPen(QPen(QColor(255, 255, 255), 3 * k))
        painter.setBrush(QColor(255, 255, 255, 90))
        painter.drawEllipse(QPointF(b['x'], b['y']), release['r'], release['r'])
    if b['alpha'] > 0:
        r = b['r']
        painter.setOpacity(b['alpha'])
        painter.translate(b['x'], b['y'])
        painter.rotate(b['angle'])
        rect = QRectF(-r, -r, 2 * r, 2 * r)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(225, 45, 50))
        painter.drawPie(rect, 0, 180 * 16)
        painter.setBrush(QColor(248, 248, 248))
        painter.drawPie(rect, 180 * 16, 180 * 16)
        painter.setPen(QPen(QColor(34, 34, 34), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(rect)
        painter.drawLine(QPointF(-r, 0), QPointF(r, 0))
        painter.setBrush(QColor(248, 248, 248))
        painter.drawEllipse(QPointF(0, 0), r * 0.28, r * 0.28)
    painter.restore()

