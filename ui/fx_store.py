"""The catalog of the animations and the files of the assets, read once each (the page's ``Store`` in
``web/fx.js``).

``root`` is the folder of the assets (``resource/assets/``).  ``fx/index.json`` says which clip a move has and
how many frames it has (``tools/anim_import.py``); ``fx/clips/<id>.json`` holds the frames of a clip (its cels,
27 numbers each) and its timings; ``fx/sheets/`` and ``fx/planes/`` the pictures; ``fx/se/`` the sounds; ``pkm/``
the sprites (GIF).  Everything is read when it is first wanted, on the thread of the window: a clip takes a few
milliseconds, a sheet some more (the player reads the clips of a beat before its first cue, so that nothing is
loaded while one is on).  The clips last wanted are kept, up to ``fx_plan.CLIPS_KEPT``.
"""
import json
import os

from PyQt5.QtCore import QRect
from PyQt5.QtGui import QImage, QMovie

from main import beats
from ui import fx_plan as plan
from ui.fx_paint import ARGB32, Pic, WITH_ALPHA_AT

SHEETS_KEPT, PLANES_KEPT, SPRITES_KEPT = 16, 32, 64


class Cell(object):
    """A cell of a sheet: the picture cut to what it draws, and where the cut lies from the cell's top-left."""
    __slots__ = ('picture', 'left', 'top')

    def __init__(self, picture, left, top):
        self.picture, self.left, self.top = picture, left, top


class Clip(object):
    """What is needed to play a clip: its ``frames`` (a list of cels each, None where the table holds none), the
    ``cells`` its frames draw by their number, which Pokémon it draws itself (``actors``: -1 the user's, -2 the
    target's), the state of its two ``planes`` frame by frame, the sounds with the frame each is played at
    (``cues``: (frame, file, volume, pitch)), how long it is in milliseconds and how it stays on the field
    (``keep``, from the catalog; None when it does not)."""
    __slots__ = ('id', 'n', 'frames', 'cells', 'actors', 'planes', 'cues', 'keep', 'length')


def _alpha(pic):
    """The pixels of ``pic`` as the page's decoder gives a frame: RGBA, a row after the other (alpha fourth)."""
    image = pic.image
    if image.format() != ARGB32 or image.bytesPerLine() != image.width() * 4:
        image = image.convertToFormat(ARGB32)
    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    return bytes(bits.asarray())


class Sprite(object):
    """The frames of a sprite (assets/pkm/<file>), with the time each ends at from the first."""
    __slots__ = ('file', 'width', 'height', 'ends', 'frames', 'top')      # ``top``: where what is drawn of it starts


def cut(image, patterns):
    """The cells of a sheet with the numbers in ``patterns``: each the 192 x 192 picture at its number, cut to
    what it draws (``Cell.picture``, and ``left``/``top``: where the cut lies from the cell's top-left corner)."""
    if image.format() not in WITH_ALPHA_AT:
        image = image.convertToFormat(ARGB32)
    raw = bytes(image.constBits().asarray(image.sizeInBytes()))
    w, h, stride = image.width(), image.height(), image.bytesPerLine()
    cells = {}
    for pattern in patterns:
        left, top = (pattern % 5) * plan.CELL, (pattern // 5) * plan.CELL
        right, bottom = min(left + plan.CELL, w), min(top + plan.CELL, h)
        x0, y0, x1, y1 = right, bottom, left - 1, top - 1
        for y in range(top, bottom):
            at = y * stride
            alpha = raw[at + left * 4 + 3:at + right * 4: 4]
            if not any(alpha):
                continue
            first, last = left + len(alpha) - len(alpha.lstrip(b'\0')), left + len(alpha.rstrip(b'\0')) - 1
            if first < x0:
                x0 = first
            if last > x1:
                x1 = last
            if y < y0:
                y0 = y
            y1 = y
        if x1 < x0 or x0 >= w or y0 >= h:           # an empty cell (or one beyond the sheet): one transparent pixel
            empty = QImage(1, 1, ARGB32)
            empty.fill(0)
            cells[pattern] = Cell(Pic(empty), 0, 0)
            continue
        cells[pattern] = Cell(Pic(image.copy(QRect(x0, y0, x1 - x0 + 1, y1 - y0 + 1))), x0 - left, y0 - top)
    return cells


class Store(object):
    def __init__(self, root):
        self.root = root
        self.index = beats.catalog(self.path('fx', 'index.json'))
        self.clips = {}                # id: Clip, or None when a file of it cannot be had
        self.kept = []                 # the clips last wanted, the oldest first
        self.sprites = {}              # file: Sprite, or None when the file is no GIF
        self.sprite_kept = []
        self._pictures = {}            # path under fx/: QImage (a sheet) or Pic (a plane), or None
        self._picture_kept = {'sheets': [], 'planes': []}

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def has(self):
        """The assets carry animations."""
        return bool(self.index.get('clips'))

    # ---- pictures and sounds ---------------------------------------------------------------------

    def picture(self, path):
        """A picture under ``fx/`` (``sheets/…``, ``planes/…``) as it is read, None when there is none."""
        kind = 'sheets' if path.startswith('sheets/') else 'planes'
        if path not in self._pictures:
            image = QImage(self.path('fx', path))
            self._pictures[path] = None if image.isNull() else (image if kind == 'sheets' else Pic(image))
            kept = self._picture_kept[kind]
            kept.append(path)
            while len(kept) > (SHEETS_KEPT if kind == 'sheets' else PLANES_KEPT):
                self._pictures.pop(kept.pop(0), None)
        return self._pictures[path]

    def sound_file(self, file):
        """Where a sound of the catalog is (``se/…`` under ``fx/``); None when there is none."""
        path = self.path('fx', file)
        return path if os.path.isfile(path) else None

    # ---- clips -------------------------------------------------------------------------------------

    def clip(self, id_):
        """What is needed to play the clip ``id_`` (``move:…``, ``oppmove:…``, ``common:…``), None when a file
        of it cannot be had."""
        if id_ not in self.clips:
            self.clips[id_] = self._read_clip(id_)
            if self.clips[id_] is None:
                return None                             # not kept: it may be had next time
            self.kept.append(id_)
            while len(self.kept) > plan.CLIPS_KEPT:
                self.clips.pop(self.kept.pop(0), None)
        else:
            self.kept.remove(id_)
            self.kept.append(id_)
        return self.clips[id_]

    def _read_clip(self, id_):
        entry = self.index.get('clips', {}).get(id_) or {}
        try:
            with open(self.path('fx', entry.get('file') or 'clips/' + id_.replace(':', '-') + '.json'),
                      encoding='utf-8') as f:
                clip = json.load(f)
        except (OSError, ValueError):
            return None
        frames = clip.get('frames') or []
        patterns, actors = set(), {-1: False, -2: False}
        for frame in frames:
            for cel in frame:
                if cel is None:
                    continue
                if cel[plan.PATTERN] >= 0:
                    patterns.add(cel[plan.PATTERN])
                else:
                    actors[cel[plan.PATTERN]] = True
        pictures, timings, cues = {}, [], []
        for t in clip.get('timing') or []:
            if t[1] == 'se':
                cues.append((t[0], t[2], t[3], t[4]))    # frame, sound, volume, pitch
                continue
            if t[2] == 'set':
                if t[3] and t[3] not in pictures:
                    pictures[t[3]] = self.picture(t[3])
                timings.append([t[0], t[1], 'set', pictures.get(t[3]) if t[3] else None, t[4], t[5], t[6], t[7]])
            else:
                timings.append(t)
        sheet = self.picture(clip['sheet']) if clip.get('sheet') else None
        got = Clip()
        got.id, got.n, got.frames = id_, len(frames), frames
        got.cells = cut(sheet, sorted(patterns)) if sheet is not None else {}
        got.actors, got.planes, got.cues = actors, plan.plane_states(timings, len(frames)), cues
        got.keep, got.length = entry.get('keep') or None, len(frames) * plan.FRAME
        return got

    # ---- the sprites -------------------------------------------------------------------------------

    def sprite(self, file):
        """The frames of the sprite ``file`` (under ``pkm/``; '': none), None when it is no GIF."""
        if file not in self.sprites:
            self.sprites[file] = self._read_sprite(file)
            self.sprite_kept.append(file)
            while len(self.sprite_kept) > SPRITES_KEPT:
                self.sprites.pop(self.sprite_kept.pop(0), None)
        return self.sprites[file]

    def _read_sprite(self, file):
        path = self.path('pkm', file)
        if not os.path.isfile(path):
            return None
        try:
            movie = QMovie(path)
            count = movie.frameCount()
            if not movie.isValid() or count < 1:
                return None
            frames, ends, total = [], [], 0
            for i in range(count):
                movie.jumpToFrame(i)
                total += movie.nextFrameDelay() or 40
                ends.append(total)
                frames.append(Pic(movie.currentImage()))
        except Exception:
            return None
        got = Sprite()
        got.file, got.width, got.height, got.ends, got.frames = file, frames[0].width, frames[0].height, ends, frames
        got.top = plan.ink_top(got.width, got.height, [_alpha(image) for image in frames])
        return got
