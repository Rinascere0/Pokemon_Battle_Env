# -*- coding: utf-8 -*-
"""The battle animated in the desktop window, drawn with Qt (``ui/fx_paint.py``, ``ui/fx_store.py``,
``ui/fx_stage.py``, ``ui/fx_player.py``) and wired into the window and its client (``ui/battle_window.py``,
``app/desktop.py``).  Its plan and geometry are compared with the page's in ``tests/test_ui_fx_plan.py``.

Offscreen, as the tests of the desktop window are.  The stage is asked what it would draw at a moment (what
``frame`` lists), and a few frames are painted and looked at pixel by pixel; the player runs on a clock of the
test.  The stage and the player are tried on clips and sprites made for the purpose, so that they need no
assets; what reads the files of the assets (``resource/assets/fx``) is skipped where the assets carry none, as
is the one whole battle against the computer.  Pillow, when it is installed, is what the cells cut from a sheet
are compared with (it is the import tool's dependency, not the project's).

PyQt5 is needed; without it everything here is skipped.
"""
import contextlib
import copy
import io
import math
import os
import random
import shutil
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ui import beats  # noqa: E402

try:
    from PyQt5.QtCore import QPoint, QRect, QSettings, QSize, Qt, QThread, QTimer
    from PyQt5.QtGui import QColor, QImage, QPainter, QMovie, QPixmap
    from PyQt5.QtWidgets import QApplication, QLabel, QTextEdit, QWidget
    import app.desktop as client_module
    from net import protocol
    from ui import fx_paint, fx_plan as plan, fx_stage, fx_store
    from ui import fx_player
    from ui import battle_widgets
    from ui.battle_widgets import icon_kind
    from ui.fx_player import Player
except ImportError:
    raise unittest.SkipTest('PyQt5 is not installed')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, 'resource', 'assets')
HAS = os.path.isfile(os.path.join(ASSETS, 'fx', 'index.json'))
APP = None
_TMP = None
_XDG = None
_COUNTER = [0]


def setUpModule():
    global APP, _TMP, _XDG
    APP = QApplication.instance() or QApplication([])
    _TMP = tempfile.mkdtemp(prefix='pbe_fx_')
    os.makedirs(os.path.join(_TMP, 'replays'))
    os.makedirs(os.path.join(_TMP, 'no_assets', 'fx'))
    _XDG = os.environ.get('XDG_CONFIG_HOME')            # the window's animation buttons keep their settings out of the way
    os.environ['XDG_CONFIG_HOME'] = os.path.join(_TMP, 'config')


def tearDownModule():
    if _XDG is None:
        os.environ.pop('XDG_CONFIG_HOME', None)
    else:
        os.environ['XDG_CONFIG_HOME'] = _XDG
    shutil.rmtree(_TMP, ignore_errors=True)


# ---- what the tests are made of ------------------------------------------------------------------------

class _Clock(object):
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, ms):
        self.now += ms


class _Sound(object):
    available = True

    def __init__(self):
        self.on, self.played = True, []

    def play(self, file, volume=None, pitch=None):
        self.played.append((file, volume, pitch))


def _picture(w, h, pixels, colour=(0, 0, 0, 0)):
    """An ARGB32 picture of ``w x h``; ``pixels``: {(x, y): (r, g, b, a)} over ``colour``."""
    image = QImage(w, h, QImage.Format_ARGB32)
    image.fill(QColor(*colour))
    for (x, y), (r, g, b, a) in pixels.items():
        image.setPixelColor(x, y, QColor(r, g, b, a))
    return image


def _pixel(image, x, y):
    return image.pixelColor(x, y).getRgb()[:3]


def _painted(w, h, draw):
    image = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(40, 60, 80))
    painter = QPainter(image)
    draw(painter)
    painter.end()
    return image


def _sprite(file, w, h, colour, frames=1, delay=100):
    got = fx_store.Sprite()
    got.file, got.width, got.height = file, w, h
    got.frames = [fx_paint.Pic(_picture(w, h, {}, colour)) for _ in range(frames)]
    got.ends = [delay * (i + 1) for i in range(frames)]
    return got


def _cel(pattern=-1, x=128, y=224, zoom=100, angle=0, mirror=0, blend=0, visible=1, opacity=255, zoom_y=None,
         color=None, tone=None, priority=1, focus=2):
    """A cel of a clip as the files hold it: 27 numbers (``fx_plan``: X, Y, ZOOMX ... FOCUS)."""
    cel = [0] * 27
    cel[plan.X], cel[plan.Y], cel[plan.ZOOMX], cel[plan.ANGLE] = x, y, zoom, angle
    cel[plan.MIRROR], cel[plan.BLEND], cel[plan.VISIBLE], cel[plan.PATTERN], cel[plan.OPACITY] = mirror, blend, visible, pattern, opacity
    cel[plan.ZOOMY] = zoom if zoom_y is None else zoom_y
    if color:
        cel[plan.CR], cel[plan.CG], cel[plan.CB], cel[plan.CA] = color
    if tone:
        cel[plan.TR], cel[plan.TG], cel[plan.TB], cel[plan.TGRAY] = tone
    cel[plan.PRIORITY], cel[plan.FOCUS] = priority, focus
    return cel


def _clip(id_, frames, timings, cells, keep=None):
    """A clip as ``fx_store.Store.clip`` answers: its planes are worked out from its timings (pictures are Pics)."""
    got = fx_store.Clip()
    got.id, got.n, got.frames, got.cells, got.keep = id_, len(frames), frames, cells, keep
    got.actors = {-1: any(cel is not None and cel[plan.PATTERN] == -1 for frame in frames for cel in frame),
                  -2: any(cel is not None and cel[plan.PATTERN] == -2 for frame in frames for cel in frame)}
    laid = [([t[0], t[1], 'set', t[3] if t[3] else None, t[4], t[5], t[6], t[7]] if t[2] == 'set' else list(t))
            for t in timings if t[1] != 'se']
    got.planes = plan.plane_states(laid, got.n)
    got.cues = [(t[0], t[2], t[3], t[4]) for t in timings if t[1] == 'se']
    got.length = got.n * plan.FRAME
    return got


class _Store(object):
    """What the stage and the player ask of ``fx_store.Store``: answered from what the test put in."""

    def __init__(self, clips=None, sprites=None):
        self.index = {'clips': {}, 'moves': {}, 'commons': {}}
        self.clips, self.sprites, self.read = clips or {}, sprites or {}, []

    def has(self):
        return bool(self.clips)

    def path(self, *parts):
        return os.path.join(_TMP, *parts)

    def sound_file(self, file):
        return os.path.join(_TMP, file)

    def clip(self, id_):
        self.read.append(id_)
        return self.clips.get(id_)

    def sprite(self, file):
        return self.sprites.get(file)


class _Window(QWidget):
    """What ``ui/fx_player.py`` and ``app/desktop.py`` need of ``Client_UI``, and of its client."""

    def __init__(self, online=False):
        super().__init__()
        self.online, self.replay_only = online, False
        self._battle_started = self._battle_over = False
        self.watching, self.shown = [], 0
        self.client = SimpleNamespace(watch=self.watch, presented=self.presented)
        self.fx = None
        # the toolbar over the window and the box of the field (ui/battle_widgets.py, since the redesign of 2026-12-12):
        # the buttons of the animations stand in the one, the backdrop and the stage are the other's
        self.toolbar = QWidget(self)
        self.toolbar.resize(battle_widgets.TOOLBAR[2], battle_widgets.TOOLBAR[3])
        self.field = QWidget(self)
        self.bg = QLabel(self.field)
        self.bg.setGeometry(0, 0, 600, 370)
        self.myPivot, self.foePivot = QLabel(self), QLabel(self)
        self.myPivot.setMovie(QMovie(os.path.join(_TMP, 'back', 'none.gif')))
        self.foePivot.setMovie(QMovie(os.path.join(_TMP, 'none.gif')))
        self.log = QTextEdit(self)
        self.updates, self.lines, self.laid = [], [], []

    def onDisconnect(self):
        pass

    def watch(self, on):
        self.watching.append(bool(on))

    def presented(self):
        self.shown += 1

    def _append_battle_log_line(self, line):
        self.lines.append(line)

    def update(self, state, action_required=None):
        self.updates.append((copy.deepcopy(state), action_required))

    def _fx_layout(self):
        self.laid.append(self.fx.on)


def _player(window, clock, values=None, store=None, assets=None, settings=None):
    """The window's player, bound, on a clock of the test; its settings are a file of the test's (``settings``: the
    same ones for several windows)."""
    _COUNTER[0] += 1
    if settings is None:
        settings = QSettings(os.path.join(_TMP, 'animation_%d.ini' % _COUNTER[0]), QSettings.IniFormat)
    for key, value in (values or {}).items():
        settings.setValue(key, value)
    player = Player(window, assets or ASSETS, settings=settings, clock=clock, sound=_Sound(), store=store)
    player._arm = lambda: None                 # the cues are fired by the test, not by the window's timer
    window.fx = player
    player.bind()
    return player


def _stage(store, clock):
    window = QWidget()
    sound = _Sound()
    stage = fx_stage.Stage(window, store, sound, clock)
    backdrop = QPixmap(600, 370)
    backdrop.fill(QColor(30, 120, 60))
    stage.set_backdrop(backdrop)
    stage.holder = window                         # the stage is the window's child: the window is kept
    stage.layout(plan.ZONES['on'])
    stage.on = True
    return stage, sound


def _run(player, clock, until, step=10):
    """The window's timer, by hand: cues due up to ``until`` are fired, ten milliseconds at a time."""
    while clock.now < until:
        clock.advance(min(step, until - clock.now))
        player._tick()


def _whats(stage, now):
    return [item['what'] for item in stage.frame(now)[1]]


def _hp(window):
    return [(state['my_team']['pkms'][0]['hp_perc'], state['my_team']['pkms'][0]['alive']) for state, _ in window.updates]


def _beat():
    """A beat as a seat is sent it: a line, the other side's Earthquake that leaves mine at no HP, mine fainting."""
    return {'v': 1, 'kind': 'move', 'parts': [
        {'lines': [['log', 'Round 3']]},
        {'kind': 'move', 'clip': 'move:earthquake', 'user': ['foe', 0], 'target': ['my', 0], 'move': 'earthquake',
         'start': [['log', 'Theirs used Earthquake!']],
         'hit': [['log', '(Mine lost 50% of its health!)'], ['hp', 'my', 0, -50.0]], 'end': [['log', 'a line at the end']]},
        {'kind': 'faint', 'clip': 'fx:faint', 'user': ['my', 0], 'target': None, 'start': [['log', 'Mine fainted!']],
         'hit': [], 'end': []}]}


def _state(my_alive=False, my_hp=0.0, foe_hp=1.0, weather=None):
    return {'round': 3, 'env': {'weather': {'name': weather} if weather else None, 'terrain': None},
            'my_team': {'pivot': 0, 'pkms': [{'name': 'Mine', 'alive': my_alive, 'hp_perc': my_hp}]},
            'foe_team': {'pivot': 0, 'pkms': [{'name': 'Theirs', 'alive': True, 'hp_perc': foe_hp}]}}


def _full_state(my_alive=True, my_hp=1.0, foe_hp=1.0):
    """``_state`` as the engine gives a seat to the real window, which reads all of it (the shape is the one the
    tests of the window's status use)."""
    from tests.test_ui_status import _state
    state = _state()
    state['my_team']['pkms'][0].update(alive=my_alive, hp_perc=my_hp)
    state['foe_team']['pkms'][0].update(hp_perc=foe_hp)
    return state


def _field_store():
    """A store with what a battle needs: the two Pokémon's sprites, Earthquake's clip (three frames of it: the user
    and a picture on the target, the user toned, nothing) and a clip that stays on the field."""
    plane = fx_paint.Pic(_picture(64, 48, {}, (255, 240, 200, 255)))
    effect = fx_paint.Pic(_picture(20, 10, {(x, y): (250, 80, 20, 255) for x in range(20) for y in range(10)}))
    earthquake = _clip('move:earthquake', [[_cel(-1), _cel(0, 384, 96, 200, 30, 1, 1, 1, 128, priority=2, focus=1)],
                                           [_cel(0, 384, 96, 100, 0, 0, 1, 1, 255, priority=3, focus=1), _cel(-1, tone=(0, 0, 0, 128))],
                                           [None]],
                       [[0, 'bg', 'set', plane, 255, 0, 0, [0, 0, 0, 0]], [1, 'se', 'se/blow.wav', 80, 90],
                        [2, 'fg', 'set', None, 128, 0, 0, [255, 0, 0, 255]], [2, 'fg', 'move', 2, 0, None, None, None]],
                       {0: fx_store.Cell(effect, 5, 2)})
    rain = _clip('common:rain', [[_cel(1, 256, 100, 100, 0, 0, 1, 1, 200, priority=1, focus=4)]], [],
                 {1: fx_store.Cell(effect, 0, 0)}, keep={'loop': [0, 3], 'tint': [24, 48, 128, 0.25]})
    store = _Store({'move:earthquake': earthquake, 'common:rain': rain},
                   {'mine.gif': _sprite('mine.gif', 40, 30, (255, 40, 40, 255), frames=2, delay=100),
                    'back/mine.gif': _sprite('back/mine.gif', 40, 30, (255, 40, 40, 255)),
                    'theirs.gif': _sprite('theirs.gif', 50, 40, (40, 40, 255, 255), frames=3, delay=50)})
    store.index['clips'] = {'move:earthquake': {'n': 55, 'hit': 9}}
    return store


def _resting(stage, now, side=None):
    return [what for what in _whats(stage, now) if what[0] == 'resting' and (side is None or what[1] == side)]


# ---- pictures -------------------------------------------------------------------------------------------

class PictureTests(unittest.TestCase):
    def test_a_picture_as_a_tone_a_colour_or_a_flash_makes_it(self):
        """What the page's ``shade`` works out for a pixel (``fx_plan.shaded``) is what a picture becomes: exactly
        for a colour and for a flash, within two levels where it is faded to grey (the page's floats against whole
        numbers added).  The picture itself is not changed, and each tint is made once."""
        rng = random.Random(7)
        pic = fx_paint.Pic(_picture(23, 19, {(x, y): (rng.randrange(256), rng.randrange(256), rng.randrange(256), rng.choice((0, 1, 7, 40, 128, 200, 255)))
                                           for x in range(23) for y in range(19)}))
        before = pic.plain.copy()
        cases = [(None, None, (200, 100, 50)), (None, (0, 0, 0, 255), None), (None, (255, 255, 255, 90), None),
                 (None, (10, 240, 120, 128), None), ((0, 0, 0, 255), None, None), ((0, 0, 0, 128), None, None),
                 ((30, -20, 60, 0), None, None), ((200, 200, 200, 128), None, None), ((0, 48, 48, 0), (0, 0, 255, 31), None),
                 ((10, 0, -10, 100), (200, 30, 30, 120), None), (None, None, None)]
        for tint, paint, solid in cases:
            got = pic.shade(tint, paint, solid).plain
            worst = 0
            for x in range(23):
                for y in range(19):
                    c = pic.plain.pixelColor(x, y)
                    if c.alpha() == 0:
                        continue
                    g = got.pixelColor(x, y)
                    self.assertEqual(g.alpha(), c.alpha())
                    want = plan.shaded(c.red(), c.green(), c.blue(), tint, paint, solid)
                    worst = max(worst, max(abs(a - b) for a, b in zip((g.red(), g.green(), g.blue()), want)))
            self.assertLessEqual(worst, 2 if tint and tint[3] else 0, (tint, paint, solid))
        self.assertIs(pic.shade(None, None, (1, 2, 3)), pic.shade(None, None, (1, 2, 3)))
        self.assertEqual(len(pic.shades), len(cases) + 1)                     # each tint once
        # its picture as Qt draws it (premultiplied): the same colours (of a half-transparent pixel Qt keeps less)
        for x in range(23):
            for y in range(19):
                c = pic.plain.pixelColor(x, y)
                if c.alpha() == 255:
                    self.assertEqual(_pixel(pic.image, x, y), (c.red(), c.green(), c.blue()), (x, y))
        was, is_now = before.convertToFormat(QImage.Format_RGB32), pic.plain.convertToFormat(QImage.Format_RGB32)
        self.assertEqual(bytes(is_now.constBits().asarray(is_now.byteCount())), bytes(was.constBits().asarray(was.byteCount())))

    def test_its_pixels_are_put_out_nearest(self):
        pic = fx_paint.Pic(_picture(3, 2, {(0, 0): (255, 0, 0, 255), (2, 1): (0, 0, 255, 255)}, (0, 255, 0, 255)))
        self.assertIs(pic.put_out(2), pic.put_out(2))
        out = pic.put_out(2)
        self.assertEqual((out.width, out.height), (6, 4))
        self.assertEqual([_pixel(out.plain, x, y) for x, y in ((1, 1), (0, 0), (5, 3), (4, 2), (2, 1))],
                         [(255, 0, 0), (255, 0, 0), (0, 0, 255), (0, 0, 255), (0, 255, 0)])

    def test_how_a_picture_is_drawn(self):
        """Scaled nearest where the scale is a whole number, as sharp and even between them; turned counter-clockwise,
        mirrored, at an opacity, added to or taken from what is there; with its own top-left where it is told to."""
        cells = fx_paint.Pic(_picture(3, 2, {(x, y): (60 * x + 30, 50 * y + 40, 200, 255) for x in range(3) for y in range(2)}))
        image = _painted(20, 20, lambda p: fx_paint.draw(p, cells, 10, 10, 2, 2, 0, False, 1, 0, True))       # 6 x 4 at 2x
        self.assertEqual([_pixel(image, 10 - 3 + 2 * x + 1, 10 - 2 + 2 * y + 1) for x in range(3) for y in range(2)],
                         [(60 * x + 30, 50 * y + 40, 200) for x in range(3) for y in range(2)])
        self.assertEqual((_pixel(image, 10 - 4, 10), _pixel(image, 10 + 3, 10)), ((40, 60, 80), (40, 60, 80)))
        sharp = _painted(30, 20, lambda p: fx_paint.draw(p, cells, 15, 10, 1.8, 1.8, 0, False, 1, 0, True))    # 1.8x
        for x in range(3):                                                       # each pixel still its own colour at its centre
            for y in range(2):
                got = _pixel(sharp, int(15 - 2.7 + 1.8 * x + 0.9), int(10 - 1.8 + 1.8 * y + 0.9))
                self.assertTrue(max(abs(a - b) for a, b in zip(got, (60 * x + 30, 50 * y + 40, 200))) <= 40, (x, y, got))
        dot = fx_paint.Pic(_picture(4, 4, {(3, 2): (255, 0, 0, 255)}))                # one red pixel, right of the centre
        image = _painted(20, 20, lambda p: fx_paint.draw(p, dot, 10, 10, 1, 1, 0, False, 1, 0, True))
        self.assertEqual((_pixel(image, 11, 10), _pixel(image, 8, 10)), ((255, 0, 0), (40, 60, 80)))
        image = _painted(20, 20, lambda p: fx_paint.draw(p, dot, 10, 10, 1, 1, 0, True, 1, 0, True))
        self.assertEqual((_pixel(image, 8, 10), _pixel(image, 11, 10)), ((255, 0, 0), (40, 60, 80)))     # mirrored: the other way
        turned = _painted(20, 20, lambda p: fx_paint.draw(p, dot, 10, 10, 1, 1, 90, False, 1, 0, True))
        self.assertEqual(_pixel(turned, 11, 10), (40, 60, 80))
        self.assertTrue(max(abs(a - b) for a, b in zip(_pixel(turned, 10, 8), (255, 0, 0))) <= 3)      # counter-clockwise: above
        # mirrored and turned: mirrored first, as RGSS mirrors the bitmap and then turns the sprite -- the pixel to
        # the right of the centre is first put to the left, and a quarter turn counter-clockwise takes left to
        # below.  (It was turned first: above, as turned alone -- where a picture pointed to was wrong by the turn.)
        both = _painted(20, 20, lambda p: fx_paint.draw(p, dot, 10, 10, 1, 1, 90, True, 1, 0, True))
        self.assertTrue(max(abs(a - b) for a, b in zip(_pixel(both, 10, 11), (255, 0, 0))) <= 3)       # below
        self.assertEqual(_pixel(both, 9, 8), (40, 60, 80))
        square = fx_paint.Pic(_picture(4, 4, {}, (200, 40, 40, 255)))
        self.assertEqual(_pixel(_painted(20, 20, lambda p: fx_paint.draw(p, square, 10, 10, 1, 1, 0, False, 0.5, 0, False)), 10, 10), (120, 50, 60))
        self.assertEqual(_pixel(_painted(20, 20, lambda p: fx_paint.draw(p, square, 10, 10, 1, 1, 0, False, 1, 1, False)), 10, 10), (240, 100, 120))
        self.assertEqual(_pixel(_painted(20, 20, lambda p: fx_paint.draw(p, square, 10, 10, 1, 1, 0, False, 1, 2, False)), 10, 10), (160, 20, 40))
        at = _painted(20, 20, lambda p: fx_paint.draw(p, square, 10, 10, 1, 1, 0, False, 1, 0, False, -3, 2))
        self.assertEqual((_pixel(at, 8, 13), _pixel(at, 8, 10)), ((200, 40, 40), (40, 60, 80)))
        nothing = _painted(20, 20, lambda p: (fx_paint.draw(p, square, 10, 10, 1, 1, 0, False, 0, 0, False),
                                              fx_paint.draw(p, square, 10, 10, 0, 1, 0, False, 1, 0, False)))
        self.assertEqual(_pixel(nothing, 10, 10), (40, 60, 80))

    def test_the_cells_of_a_sheet_are_cut_to_what_they_draw(self):
        """A sheet's cells (192 x 192, five to a row): each the picture at its number cut to what is not transparent,
        and where the cut lies from the cell's corner; an empty cell is one transparent pixel."""
        pixels = {}
        for pattern, (x0, y0, x1, y1) in {0: (10, 20, 191, 150), 1: (0, 0, 5, 5), 6: (100, 100, 100, 100), 7: (191, 191, 191, 191)}.items():
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    pixels[((pattern % 5) * 192 + x, (pattern // 5) * 192 + y)] = (pattern, 9, 200, 255 if (x + y) % 3 else 7)
        sheet = _picture(960, 384, pixels)
        wanted = {0: (182, 131, 10, 20), 1: (6, 6, 0, 0), 6: (1, 1, 100, 100), 7: (1, 1, 191, 191), 12: (1, 1, 0, 0)}
        shape = lambda cells: {p: (c.picture.width, c.picture.height, c.left, c.top) for p, c in cells.items()}
        self.assertEqual(shape(fx_store.cut(sheet, [0, 1, 6, 7, 12])), wanted)
        self.assertEqual((_pixel(fx_store.cut(sheet, [0])[0].picture.plain, 0, 0), fx_store.cut(sheet, [12])[12].picture.plain.pixelColor(0, 0).alpha()),
                         ((0, 9, 200), 0))
        self.assertEqual(shape(fx_store.cut(sheet.convertToFormat(QImage.Format_RGBA8888), [0, 7])), {0: wanted[0], 7: wanted[7]})
        self.assertEqual(fx_store.cut(_picture(200, 200, {}), [5])[5].picture.width, 1)           # a cell beyond the sheet
        try:
            from PIL import Image
        except ImportError:
            return
        whole = Image.frombytes('RGBA', (sheet.width(), sheet.height()), bytes(sheet.constBits().asarray(sheet.byteCount())), 'raw', 'BGRA')
        for pattern in (0, 1, 6, 7):
            left, top = (pattern % 5) * 192, (pattern // 5) * 192
            box = whole.crop((left, top, left + 192, top + 192)).getbbox()
            mine = fx_store.cut(sheet, [pattern])[pattern]
            self.assertEqual((mine.left, mine.top, mine.picture.width, mine.picture.height), (box[0], box[1], box[2] - box[0], box[3] - box[1]), pattern)


# ---- the stage --------------------------------------------------------------------------------------------

class StageTests(unittest.TestCase):
    def setUp(self):
        self.clock = _Clock()
        self.store = _field_store()
        self.stage, self.sound = _stage(self.store, self.clock)
        self.drawn = []
        self.stage.drawn = lambda name, yes: self.drawn.append((name, yes))
        self.stage.sprite('my', 'back/mine.gif')
        self.stage.sprite('foe', 'theirs.gif')

    def test_at_rest_the_field_is_the_backdrop_and_the_two_pokemon(self):
        """What is drawn at rest: the backdrop, then the other side's Pokémon (under mine), each with its feet on the ground
        and as big as the zone lets (1.62, less where it does not fit), in the frames of their animation."""
        cam, items, front = self.stage.frame(self.clock())
        self.assertEqual((cam['x'], cam['y'], cam['z']), (0.0, 0.0, 1.0))
        self.assertEqual([item['what'] for item in items],
                         [('backdrop', 1.0), ('resting', 'foe', 0, 429, 212, 1.62, 1.0, 0.0, None),
                          ('resting', 'my', 0, 159, 329, 1.62, 1.0, 0.0, None)])
        self.assertEqual((front, self.drawn), ([], [('my', True), ('foe', True)]))
        self.clock.advance(60)
        self.assertEqual([what[2] for what in _resting(self.stage, self.clock())], [1, 0])      # their frames go on

    def test_a_big_pokemon_is_shown_as_big_as_its_zone_lets(self):
        self.store.sprites['big.gif'] = _sprite('big.gif', 172, 166, (1, 2, 3, 255))
        self.stage.sprite('my', 'big.gif')
        self.assertAlmostEqual(self.stage.sides['my'].scale, 0.9 * 232 / 172)       # its zone (232 x 234) has no room for its width
        self.stage.layout(plan.ZONES['off'])
        self.assertEqual((self.stage.sides['my'].place, round(self.stage.sides['my'].scale, 4)), ((225, 207), round(0.9 * 250 / 172, 4)))

    def test_one_that_comes_out_grows_from_small_with_a_flash(self):
        start = self.clock()
        self.stage.sprite('my', 'mine.gif')
        self.stage.play({'own': plan.SENDOUT, 'user': 'my', 'target': None, 'same': True, 'length': 600, 'color': None})
        at = lambda ms: _resting(self.stage, start + ms, 'my')[0]
        self.assertAlmostEqual(at(0)[5], 0.162)                           # a tenth of its size: 1.62 x 0.1
        self.assertEqual((at(0)[6], at(0)[7]), (0.0, 1.0))
        self.assertGreater(at(300)[5], 1.62)                     # grown past its size
        self.assertEqual((at(300)[6], at(300)[7]), (1.0, 0.0))
        self.assertAlmostEqual(at(50)[7], 0.8)
        self.assertEqual(at(600)[5:8], (1.62, 1.0, 0.0))         # over: as it rests, and there it stays
        self.assertEqual((self.stage.sides['my'].gone, self.stage.run), (False, None))

    def test_one_that_goes_back_or_faints_is_not_there_after_its_step(self):
        """The Pokémon that went back, or fainted, is not drawn as it rests once its step is over -- until the
        window sets another sprite on its side.  A step of another kind leaves it where it is."""
        start = self.clock()
        self.stage.play({'own': plan.WITHDRAW, 'user': 'my', 'target': None, 'same': True, 'length': 400, 'color': None})
        mid = _resting(self.stage, start + 200, 'my')[0]
        self.assertLess(mid[5], 1.62)                            # shrinking
        self.assertLess(mid[6], 1.0)                             # and going
        self.assertEqual(_resting(self.stage, start + 450, 'my'), [])
        self.stage.sprite('my', 'back/mine.gif')                 # the file the window shows already: nothing changes
        self.assertEqual(_resting(self.stage, start + 500, 'my'), [])
        self.stage.sprite('my', 'mine.gif')                      # another one: there again
        self.assertEqual(len(_resting(self.stage, start + 500, 'my')), 1)
        self.stage.play({'own': plan.FAINT, 'user': 'foe', 'target': None, 'same': True, 'length': 700, 'color': None})
        sinking = _resting(self.stage, start + 350, 'foe')[0]
        self.assertGreater(sinking[4], 212)                      # sinking
        self.assertLess(sinking[6], 1.0)                         # and fading
        self.assertEqual(_resting(self.stage, start + 1100, 'foe'), [])
        self.stage.sprite('foe', '')
        self.stage.sprite('foe', 'theirs.gif')
        self.assertEqual(len(_resting(self.stage, start + 1200, 'foe')), 1)
        self.stage.play({'own': plan.HIT, 'user': 'my', 'target': 'foe', 'same': False, 'length': 500, 'color': (9, 8, 7)})
        _resting(self.stage, start + 1800)
        self.assertEqual((self.stage.sides['my'].gone, self.stage.sides['foe'].gone), (False, False))

    def test_a_move_without_a_clip_is_a_lunge_and_an_impact(self):
        start = self.clock()
        self.stage.play({'own': plan.HIT, 'user': 'my', 'target': 'foe', 'same': False, 'length': 500, 'color': (9, 8, 7)})
        mine, theirs = (159, 329), (429, 212)                             # where the two stand: their feet lines
        lunging = _resting(self.stage, start + 200, 'my')[0]
        self.assertAlmostEqual(lunging[3], mine[0] + (theirs[0] - mine[0]) * 0.22)      # at the other one...
        self.assertAlmostEqual(lunging[4], mine[1] + (theirs[1] - mine[1]) * 0.22)
        struck = _resting(self.stage, start + 220, 'foe')[0]
        q = (0.22 - plan.HIT_AT) / 0.25
        self.assertEqual(struck[7], 1.0)                                 # a flash, twice; and a shake
        self.assertAlmostEqual(struck[3] - theirs[0], (1 - q) * 7 * math.sin(q * math.pi * 6))
        self.assertEqual(_resting(self.stage, start + 300, 'foe')[0][7], 0.0)
        self.assertEqual(_resting(self.stage, start + 330, 'foe')[0][7], 1.0)
        r = (0.22 - plan.HIT_AT) / (0.5 - 0.05 - plan.HIT_AT)
        self.assertEqual([what for what in _whats(self.stage, start + 220) if what[0] == 'burst'], [('burst', theirs[0], theirs[1], r, (9, 8, 7))])
        self.assertEqual([what for what in _whats(self.stage, start + 460) if what[0] == 'burst'], [])
        self.stage.frame(start + 520)                                    # over: back at its own place, as it rests
        self.assertEqual((_resting(self.stage, start + 520, 'my')[0][3:5], self.stage.run), (mine, None))

    def test_a_clip_is_played_frame_by_frame_with_its_sounds(self):
        start = self.clock()
        self.stage.play({'clip': self.store.clips['move:earthquake'], 'user': 'foe', 'target': 'my', 'same': False, 'length': 150})
        cam, items, front = self.stage.frame(start)
        self.assertEqual([what[:2] for what in (item['what'] for item in items)],
                         [('backdrop', 1.0), ('plane', 'plane bg'), ('pokemon', 'foe'), ('cel', 0), ('resting', 'my')])
        self.assertEqual([item['z'] for item in items], [-1000, 0, 45, 49, 50])       # the picture just under the Pokémon it lands on
        self.assertEqual(items[2]['what'][3:], (429.0, 212.0, 1.62, 1.62, 0, False, 1.0, None, None, None))
        self.assertEqual(items[3]['what'][2:10], (159.0, 329.0, 2.8, 2.8, 30, True, 128 / 255, 1))     # on the target, added, as it was drawn
        self.assertEqual((self.sound.played, front), ([], []))
        self.clock.advance(50)
        cam, items, front = self.stage.frame(self.clock())
        self.assertEqual(self.sound.played, [('se/blow.wav', 80, 90)])                # the sound of its second frame
        self.assertEqual([what[:2] for what in (item['what'] for item in items)],
                         [('backdrop', 1.0), ('plane', 'plane bg'), ('pokemon', 'foe'), ('resting', 'my'), ('cel', 0)])    # its back plane
        self.assertEqual([item['z'] for item in items], [-1000, 0, 45, 50, 51])       # stays; the picture now just over mine
        self.assertEqual(items[2]['what'][10:], ((0, 0, 0, 128), None, None))         # the user, toned; and once only (the clip's)
        self.assertEqual((items[4]['z'], items[4]['what'][6:10]), (51, (0, False, 1.0, 1)))   # as it was drawn: the line's mirror does not reach it
        self.assertEqual(front, [])
        self.clock.advance(50)
        cam, items, front = self.stage.frame(self.clock())
        self.assertEqual([what[:2] for what in (item['what'] for item in items)],
                         [('backdrop', 1.0), ('plane', 'plane bg'), ('resting', 'my')])
        self.assertEqual([draw is not None for draw in front], [True])                # its front plane: a colour fading out
        self.assertEqual((front[0] is None, self.stage.run is None), (False, False))
        self.stage.frame(start + 150)
        self.assertIsNone(self.stage.run)

    def test_a_clip_made_for_the_other_side_s_move_is_played_with_the_two_the_other_way_round(self):
        """The other side uses a move the catalog has an ``OppMove`` clip for.  That clip is made for the case -- its
        leaves start by its target's place and fly to its user's -- and Essentials plays it as it was made with the
        two Pokémon exchanged and nothing mirrored: its cel of the user is the player's Pokémon, its cel of the
        target the other side's.  (It was played as a ``Move`` clip is when the other side uses it: the player's
        Pokémon was its target, and everything was mirrored -- the leaves flew from the player to the other side.)
        The page does the same (``tests/test_web_client_js.py``)."""
        leaf = fx_paint.Pic(_picture(20, 10, {}))
        clip = _clip('oppmove:leafblade', [[_cel(-1, 128, 224, focus=2), _cel(-2, 384, 96, focus=1), _cel(36, 300, 150, focus=1)]],
                     [], {36: fx_store.Cell(leaf, 96, 96)})
        self.store.clips['oppmove:leafblade'] = clip
        self.stage.play({'clip': clip, 'user': 'foe', 'target': 'my', 'same': False, 'length': 50})
        mapping = self.stage.run['map']
        self.assertEqual((mapping.user, mapping.target, mapping.mirror), ('my', 'foe', False))
        played = [what for what in _whats(self.stage, self.clock()) if what[0] in ('pokemon', 'cel')]
        # (a Pokémon: the side, where; a picture: its number, where; and whether it is mirrored)
        self.assertEqual([(what[0], what[1], what[3:9] if what[0] == 'pokemon' else (what[2], what[3], what[7])) for what in played],
                         [('pokemon', 'foe', (429.0, 212.0, 1.62, 1.62, 0, False)),    # its target's cel: the other side's, its own place
                          ('pokemon', 'my', (159.0, 329.0, 1.62, 1.62, 0, False)),     # its user's cel: the player's, its own place
                          ('cel', 36, (330.5625, 264.03125, False))])   # the leaf, by the place of the Pokémon it was made for
        self.assertEqual([what for what in _whats(self.stage, self.clock()) if what[0] == 'resting'], [])
        # a Move clip the other side uses is as it was: mirrored, from the other side's Pokémon
        move = _clip('move:leafblade', clip.frames, [], {36: fx_store.Cell(leaf, 96, 96)})
        self.store.clips['move:leafblade'] = move
        self.stage.play({'clip': move, 'user': 'foe', 'target': 'my', 'same': False, 'length': 50})
        mapping = self.stage.run['map']
        self.assertEqual((mapping.user, mapping.target, mapping.mirror), ('foe', 'my', True))
        played = [what for what in _whats(self.stage, self.clock()) if what[0] in ('pokemon', 'cel')]
        self.assertEqual([(what[0], what[1], what[3:9] if what[0] == 'pokemon' else (what[2], what[3], what[7])) for what in played],
                         [('pokemon', 'foe', (429.0, 212.0, 1.62, 1.62, 0, False)), ('pokemon', 'my', (159.0, 329.0, 1.62, 1.62, 0, False)),
                          ('cel', 36, (60.5625, 381.03125, False))])   # by the player's place, as it was drawn: the line does not flip it

    def test_a_clip_played_on_one_pokemon_shows_it_once_as_its_last_cel_says(self):
        """A move the Pokémon makes on itself (Calm Mind, Slack Off) and a common animation are played on the one
        Pokémon: its two cels -- the user's and the target's -- are the one sprite's.  (Before, such a clip posed the
        other side's Pokémon too.)  As Essentials' player, which sets the one sprite cel by cel, the last of its cels
        in a frame says how it is shown and no second copy is drawn, and each cel keeps its distance from the slot it
        was made for.  The page does the same (``tests/test_web_client_js.py``)."""
        glow = fx_paint.Pic(_picture(20, 10, {}))
        clip = _clip('move:calmmind', [[_cel(-1, 128, 224, focus=2), _cel(-2, 400, 110, focus=1), _cel(36, 140, 200, focus=3)],
                                       [_cel(-1, 128, 224, zoom=150, focus=2), _cel(-2, 384, 96, focus=1, visible=0)],
                                       [_cel(-2, 384, 96, focus=3)],
                                       [_cel(36, 140, 200, focus=3)]], [], {36: fx_store.Cell(glow, 96, 96)})
        self.store.clips['move:calmmind'] = clip
        self.stage.play({'clip': clip, 'user': 'my', 'target': 'my', 'same': True, 'length': 200})

        def shown(offset):
            self.clock.now = 1000 + offset
            # the sides as they rest; a Pokémon: the side, where; a picture: its number, where; whether it is mirrored
            return ([(what[0], what[1]) for what in _whats(self.stage, self.clock()) if what[0] == 'resting']
                    + [(what[0], what[1], what[3:9] if what[0] == 'pokemon' else (what[2], what[3], what[7]))
                       for what in _whats(self.stage, self.clock()) if what[0] in ('pokemon', 'cel')])

        self.assertEqual(shown(10), [('resting', 'foe'), ('pokemon', 'my', (177.75, 342.4895833333333, 1.62, 1.62, 0, False)),  # once, as the last of its two cels says
                                     ('cel', 36, (173.0625, 305.875, False))])                                  # the glow by the user's slot, at the field's size
        self.assertEqual(shown(60), [('resting', 'foe')])                          # its last cel hides it: the one before is not drawn
        self.assertEqual(shown(110), [('resting', 'foe'), ('pokemon', 'my', (159, 329, 1.62, 1.62, 0, False))])   # by its own slot
        self.assertEqual(shown(160), [('resting', 'foe'), ('cel', 36, (173.0625, 305.875, False))])       # a frame without a cel of it
        self.assertEqual(shown(210), [('resting', 'foe'), ('resting', 'my')])      # the step over: both as they rest

    def test_a_move_that_lands_shakes_the_field_and_the_pokemon_struck_takes_the_move_s_colour(self):
        start = self.clock()
        self.stage.struck(0.4, 'foe', (200, 100, 50))
        cam = self.stage.camera(start)
        self.assertEqual((cam['x'], cam['y'], cam['z']), (0.0, 4.0, 1.0))              # a light blow: the field shakes
        self.assertEqual(_resting(self.stage, start, 'foe')[0][-1], (200, 100, 50))
        self.assertEqual(self.stage.struck_color('foe', start + 179), (200, 100, 50))
        self.assertEqual(self.stage.struck_color('foe', start + 180), None)           # for 0.18 s
        self.clock.advance(1000)
        self.stage.struck(1.0, 'foe', None)
        cam = self.stage.camera(self.clock() + 150)
        self.assertAlmostEqual(cam['z'], 1.06)                                        # a heavy one: the camera goes in toward it
        self.assertEqual((cam['cx'], cam['cy']), (429, 212))
        self.assertEqual(self.stage.camera(start + 1500), {'x': 0.0, 'y': 0.0, 'z': 1.0, 'cx': 300, 'cy': 185})
        self.assertEqual(self.stage.blows, [])
        self.clock.advance(1000)
        self.stage.calm = True                                                        # less motion asked for: nothing moves
        self.stage.struck(1.0, 'foe', None)
        self.assertEqual(self.stage.camera(self.clock() + 150)['z'], 1.0)
        self.stage.struck(0, 'foe', None)                                             # under a fifth of the HP: not a blow
        self.assertEqual(len(self.stage.blows), 1)

    def test_what_stays_on_the_field_while_a_weather_lasts(self):
        start = self.clock()
        self.stage.field('RainDance', None)
        self.assertEqual([layer['id'] for layer in self.stage.layers], ['common:rain'])
        cam, items, front = self.stage.frame(start)
        whats = [item['what'] for item in items]
        self.assertEqual([what for what in whats if what[0] == 'plane'], [])
        self.assertEqual([what for what in whats if what[0] == 'layer tint'], [('layer tint',)])    # the field is colder
        self.assertEqual([item['z'] for item in items], [-1000, 0, 45, 50, 80])        # the field, its tint, the Pokémon, the rain in front
        rain = [what for what in whats if what[0] == 'cel'][0]
        self.assertEqual((rain[2:6], round(rain[8], 6)), ((300.0, 100 * 370 / 384, 1.4, 1.4), 0.627451))    # on the whole field,
        self.assertEqual((rain[7], rain[9]), (False, 1))                                                   # weaker than a clip's, added
        self.assertEqual((self.stage.layers[0]['age'], self.stage.layers[0]['frame']), (0, 0))
        self.clock.advance(60)
        self.stage.frame(self.clock())
        self.assertEqual((self.stage.layers[0]['age'], self.stage.layers[0]['frame']), (1, 1))      # its frames go round
        self.stage.calm = True
        self.stage.frame(self.clock())
        self.assertEqual((self.stage.layers[0]['age'], self.stage.layers[0]['frame']), (0, 0))      # still, with less motion
        self.stage.calm = False
        self.stage.field('RainDance', 'grassyterrain')
        self.assertEqual([layer['id'] for layer in self.stage.layers], ['common:rain', 'common:grassyterrain'])
        self.stage.field(None, None)
        self.assertEqual([what for what in _whats(self.stage, self.clock()) if what[0] in ('plane', 'cel', 'layer tint')], [])

    def test_the_frames_as_they_are_painted(self):
        """Painted to be looked at: the backdrop in the rounded box of the field, a Pokémon in the colour a move
        left on it, a flash, one that is not there any more, and the field pushed in by a blow."""
        start = self.clock()
        image = self.stage.render(start)
        self.assertEqual(image.size(), QSize(600, 370))
        self.assertEqual((_pixel(image, 300, 300), _pixel(image, 0, 0), _pixel(image, 599, 369)), ((30, 120, 60), (0, 0, 0), (0, 0, 0)))
        self.assertEqual((_pixel(image, 429, 212), _pixel(image, 159, 329)), ((40, 40, 255), (255, 40, 40)))
        self.stage.struck(1.0, 'foe', (200, 100, 50))
        self.assertEqual(_pixel(self.stage.render(start + 5), 429, 189), (200, 100, 50))         # struck: in the move's colour
        image = self.stage.render(start + 150)
        self.assertEqual(_pixel(image, 429, 212), (200, 100, 50))
        self.assertEqual(_pixel(image, 159, 329), (255, 40, 40))                                 # the camera is about the other one
        self.stage.blows, self.stage.tints = [], {}
        self.stage.play({'own': plan.SENDOUT, 'user': 'my', 'target': None, 'same': True, 'length': 600, 'color': None})
        self.assertGreaterEqual(min(_pixel(self.stage.render(start + 5), 159, 329)), 245)         # the flash
        self.stage.stop()
        self.stage.play({'own': plan.FAINT, 'user': 'foe', 'target': None, 'same': True, 'length': 700, 'color': None})
        self.stage.render(start + 900)
        self.assertEqual(_pixel(self.stage.render(start + 900), 429, 212), (30, 120, 60))         # fainted: not there
        self.assertEqual(self.stage.failed, 0)

    def test_a_picture_that_is_no_gif_is_left_to_the_window(self):
        self.stage.sprite('foe', 'no-gif.gif')
        self.assertEqual((self.stage.sides['foe'].sprite, self.drawn[-1]), (None, ('foe', False)))
        self.assertEqual(len(_resting(self.stage, self.clock())), 1)

    def test_when_the_stage_looks_again(self):
        self.assertEqual(self.stage._delay(self.clock()), 50)             # nothing moves: when a sprite's next frame is due
        self.clock.advance(40)
        self.assertEqual(self.stage._delay(self.clock()), 16)             # at the least so soon
        self.stage.sides['foe'].sprite = self.stage.sides['my'].sprite = None
        self.assertIsNone(self.stage._delay(self.clock()))
        self.stage.play({'own': plan.HIT, 'user': 'my', 'target': 'foe', 'same': False, 'length': 500, 'color': None})
        self.assertAlmostEqual(self.stage._delay(self.clock()), 1000 / 60)
        self.stage.wake()
        self.assertTrue(self.stage._timer.isActive())
        self.stage.set_on(False)
        self.assertEqual((self.stage._timer.isActive(), self.stage.isHidden()), (False, True))


# ---- the player --------------------------------------------------------------------------------------------

@unittest.skipUnless(HAS, 'the assets carry no animations (resource/assets/fx)')
class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.clock = _Clock()
        self.window = _Window()
        self.store = _field_store()
        self.player = _player(self.window, self.clock, store=self.store)
        self.stage = self.player.stage

    def _take(self, beat=None, state=None):
        """The window takes a beat; ``_until(ms)`` then lets time run to ``ms`` after that moment."""
        self.taken = self.clock.now
        msg = {'state': state or _state(), 'log': 'the beat as text', 'action_required': None, 'beat': beat or _beat()}
        self.assertTrue(self.player.takes(msg))
        self.player._tick()                      # the window's timer would: the first cue is due at once
        return msg

    def _until(self, ms):
        _run(self.player, self.clock, self.taken + ms)

    def test_a_beat_is_shown_as_it_was_told_and_the_battle_is_told_when(self):
        """Its lines where in the beat they were told, the HP as it lands (a Pokémon that faints later in the beat is
        still up), the step played at its cue; when all was shown, once, the battle is told so."""
        self._take()
        self.assertEqual((self.window.lines, self.window.updates, self.stage.run), (['Round 3'], [], None))
        self._until(1200)
        self.assertEqual(self.window.lines, ['Round 3', 'Theirs used Earthquake!', '(Mine lost 50% of its health!)'])
        self.assertEqual(_hp(self.window), [(0.0, True)])
        self.assertEqual((self.stage.run['clip'].id, self.stage.run['user'], self.stage.run['target']), ('move:earthquake', 'foe', 'my'))
        self._until(4300)
        self.assertEqual(self.window.lines[-2:], ['a line at the end', 'Mine fainted!'])
        self.assertEqual((self.stage.run['own'], self.stage.run['user']), ('fx:faint', 'my'))
        self._until(4400)
        self.assertEqual(self.window.shown, 1)
        self.assertEqual((self.player.playing, self.stage.run, self.player._due), (None, None, []))
        self.assertEqual(set(self.store.read), {'move:earthquake'})      # read before the first cue, and once more as it starts

    def test_the_hp_a_beat_tells_of_later_is_not_shown_before_it_is_told(self):
        beat = {'v': 1, 'kind': 'move', 'parts': [
            {'kind': 'move', 'clip': None, 'user': ['my', 0], 'target': ['foe', 0], 'move': 'gigadrain',
             'start': [['log', 'Mine used Giga Drain!']], 'hit': [['log', '(Theirs lost 50% of its health!)'], ['hp', 'foe', 0, -50.0]],
             'end': [['log', 'Mine drained the other'], ['hp', 'my', 0, 25.0]]}]}
        self._take(beat, _state(True, 0.75, 0.5))
        self._until(199)
        self.assertEqual(_hp(self.window), [])
        self._until(200)
        self.assertEqual(_hp(self.window), [(0.5, True)])                 # as the move lands
        self._until(850)
        self.assertEqual(_hp(self.window), [(0.5, True), (0.75, True)])   # what it drains is not there before it is told

    def test_the_hp_a_beat_has_not_told_of_yet_is_put_back_as_a_share_of_the_state(self):
        """The state of the field at a point of a beat (``fx_plan.state_at``): the HP the beat tells of later is
        put back -- what an item tells of is in per cent and the state's ``hp_perc`` a share -- and a Pokémon that
        faints later in the beat is still up.  (The page had this of its own, ``_stateAt`` of ``web/fx.js``, checked
        in node on these numbers until batch 4h of the refactor: the per cent were once taken off as a share, and a
        Pokémon that was to drain a quarter of the other's HP, or to lose a tenth to recoil, was shown at no HP or
        at all of it from the hit to the end of the move.)"""
        state = {'my_team': {'pkms': [{'hp_perc': 0.75}, {'hp_perc': 0.4}]}, 'foe_team': {'pkms': [{'hp_perc': 1.0}]}}

        def mine(unapplied):
            return plan.state_at(state, unapplied, [])['my_team']['pkms']
        self.assertEqual([mine([['hp', 'my', 0, 25.0]])[0]['hp_perc'],          # a drain, told of after the hit
                          mine([['hp', 'my', 0, -10.0]])[0]['hp_perc'],         # a recoil
                          plan.state_at(state, [['hp', 'foe', 0, -100.0]], [])['foe_team']['pkms'][0]['hp_perc'],
                          mine([])[1]['hp_perc'], state['my_team']['pkms'][0]['hp_perc']],   # a loss: the HP it had before
                         [0.5, 0.85, 2.0, 0.4, 0.75])
        faint = {'my_team': {'pkms': [{'hp_perc': 0.0, 'alive': False}, {'hp_perc': 0.4, 'alive': False}]}}
        self.assertEqual(plan.state_at(faint, [], [['my', 0]]),
                         {'my_team': {'pkms': [{'hp_perc': 0.0, 'alive': True}, {'hp_perc': 0.4, 'alive': False}]}})
        # a place the team has not is left alone, and no state is an empty one
        self.assertEqual(plan.state_at(faint, [['hp', 'my', 5, -10.0], ['hp', 'foe', 0, -10.0]], [['foe', 3]]), faint)
        self.assertEqual((plan.state_at(None, [], []), plan.state_at({}, [['hp', 'my', 0, 5.0]], [])), ({}, {}))

    def test_the_states_a_window_is_set_to_along_a_beat_are_cue_states(self):
        """``fx_plan.cue_states`` says, cue by cue, the state a window is set to along a beat that it animates.  The
        page's server works its view models out of it (``app/web_server.py`` ``PageView``) and the desktop's player
        sets its window by it: over these beats every state the player hands its window is one of them, at the same
        cue -- a move that lands, a drain told of after its hit, a switch into the stones, a sendout that tells of
        HP at its start too, the end of a turn -- at Speed 1 and at Speed 4 (the cues are the beat's own).  Until
        2026-12-13 the player kept a rule of its own and set its window at none of the lines of no step (pending
        issue 152).

        A beat since 2026-12-13 says what the battle was at each of its cues (``'cues'``, ``ui/beats.py``): the
        state of its end with that put back.  So the HP before
        a blow is the HP before it, and a Pokémon that faints is still up until its fainting is over -- and gone at
        the first cue after; and a Mega Evolution has the form it had until its clip is over (``ui/beats.py`` since
        2026-12-23: until then it was on the field from its own line).  Before, a beat said nothing of it: everything but HP came with the state of the end,
        at whatever cue next set the window.  Cues that come to the same are one state (the player sets its window
        once); the state a beat is given with is not touched; a cue that leaves the window as it is has None."""
        drain = {'v': 1, 'kind': 'move', 'parts': [
            {'kind': 'move', 'clip': None, 'user': ['my', 0], 'target': ['foe', 0], 'move': 'gigadrain',
             'start': [['log', 'Mine used Giga Drain!']], 'hit': [['log', '(Theirs lost 50% of its health!)'], ['hp', 'foe', 0, -50.0]],
             'end': [['log', 'Mine drained the other'], ['hp', 'my', 0, 25.0]]}]}
        switch = {'v': 1, 'kind': 'sendout', 'parts': [
            {'kind': 'withdraw', 'clip': 'fx:withdraw', 'user': ['my', 0], 'target': None, 'start': [['log', 'Mine, come back!']],
             'hit': [], 'end': []},
            {'kind': 'sendout', 'clip': 'fx:sendout', 'user': ['my', 1], 'target': None, 'start': [['log', 'Go! Second!']],
             'hit': [], 'end': []},
            {'kind': 'other', 'clip': None, 'user': ['my', 1], 'target': None, 'move': None,
             'start': [['log', 'The pointed stones dug into Second!'], ['hp', 'my', 1, -25.0]], 'hit': [], 'end': []}]}
        poison = {'v': 1, 'kind': 'move', 'parts': [
            {'lines': [['log', 'Round 3']]},
            {'kind': 'move', 'clip': 'move:earthquake', 'user': ['foe', 0], 'target': ['my', 0], 'move': 'earthquake',
             'start': [['log', 'Theirs used Earthquake!']],
             'hit': [['log', '(Mine lost 50% of its health!)'], ['hp', 'my', 0, -50.0]], 'end': []},
            {'lines': [['log', 'Mine is hurt by poison!'], ['hp', 'my', 0, -12.5], ['log', 'Theirs is hurt by poison!'],
                       ['hp', 'foe', 0, -6.25]]}]}
        both = {'v': 1, 'kind': 'sendout', 'parts': [
            {'kind': 'sendout', 'clip': 'fx:sendout', 'user': ['my', 1], 'target': None,
             'start': [['log', 'Go! Second!'], ['hp', 'my', 1, -25.0]], 'hit': [], 'end': [['log', 'the stones']]}]}

        def state_of(my_hps, my_pivot=0, my_alive=None, foe_hps=(1.0,), my_name='Mine'):
            """A state as ``_state`` builds one, with as many Pokémon a side as given (their HP as shares)."""
            return {'round': 3, 'env': {'weather': None, 'terrain': None},
                    'my_team': {'pivot': my_pivot,
                                'pkms': [{'name': my_name if i == my_pivot else 'Mine %d' % i,
                                          'alive': (my_alive or [True] * len(my_hps))[i], 'hp_perc': hp}
                                         for i, hp in enumerate(my_hps)]},
                    'foe_team': {'pivot': 0, 'pkms': [{'name': 'Theirs %d' % i, 'alive': True, 'hp_perc': hp}
                                                      for i, hp in enumerate(foe_hps)]}}

        def field(state):
            """What a window reads of the two on the field, mine and theirs: the name, the HP and whether it is up."""
            def one(p):
                return (p['name'], p['hp_perc'], p['alive'])
            return one(state['my_team']['pkms'][state['my_team']['pivot']]), one(state['foe_team']['pkms'][0])

        def hp(state):
            return ([(p['hp_perc'], p['alive']) for p in state['my_team']['pkms']],
                    [(p['hp_perc'], p['alive']) for p in state['foe_team']['pkms']])

        def once(values):                  # set twice over to the same thing: said once
            return [v for k, v in enumerate(values) if k == 0 or v != values[k - 1]]

        def played(beat, state):
            """The states the player hands its window while it plays ``beat`` to its end, in their order, and what
            ``cue_states`` says of it: the state of each cue that has one, by the number of the cue."""
            self.window.updates = []
            self._take(beat, state)
            self._until(plan.plan(beat, self.store.index.get('clips'), 1)['length'] + 50)
            self.assertIsNone(self.player.playing)
            said = plan.cue_states(beat, state)
            self.assertEqual(len(said), len(plan.plan(beat, None, 1)['cues']))
            return [shown for shown, _ in self.window.updates], {k: at for k, at in enumerate(said) if at is not None}

        # what was other at a cue than at the end of the beat: a path into the state, and what it had there
        mine, theirs = ['my_team', 'pkms', 0], ['foe_team', 'pkms', 0]
        unhurt = [[mine + ['hp_perc'], 1.0]]              # mine, before the blow that knocks it out
        whole = [[theirs + ['hp_perc'], 1.0]]             # theirs, before the blow it takes
        before_all = [[mine + ['name'], 'Mine']] + whole  # and mine before it evolved
        evolved = {'v': 2, 'kind': 'move', 'parts': [
            {'lines': [['log', 'Round 3']]},
            {'kind': 'other', 'clip': 'common:megaevolution', 'user': ['my', 0], 'target': None,
             'start': [['log', 'Mine evolved into Mine-Mega!']], 'hit': [], 'end': []},
            {'kind': 'move', 'clip': None, 'user': ['my', 0], 'target': ['foe', 0], 'move': 'icebeam',
             'start': [['log', 'Mine-Mega used Ice Beam!']],
             'hit': [['log', "(Theirs lost 50% of its health!)"], ['hp', 'foe', 0, -50.0]], 'end': []}],
            # the blow is dealt before its line is told: the HP it takes is put back until the cue of that line; and
            # the Pokémon is its other form as the clip of its evolution is over (the cues of that clip: the form it had)
            'cues': [before_all, before_all, before_all, whole, whole, None, None]}
        knocked_out = dict(_beat(), v=2, parts=_beat()['parts'] + [{'lines': [['log', 'a line after the fainting']]}],
                           cues=[unhurt, unhurt, None, None, None, None, None, None])

        def each(readings):                # {the cue: what a window reads there}, a reading a cue
            return {k: [reading] for k, reading in enumerate(readings)}

        up, down = ('Mine', 1.0, True), ('Mine', 0.0, True)
        mega, theirs_up = ('Mine-Mega', 1.0, True), ('Theirs 0', 1.0, True)
        cases = [
            # (the beat, its state, what ``cue_states`` says a window is set to: the cue and what it reads there)
            # the drain: as the move lands theirs is at half; what mine drained is not mine before it is told of
            (drain, _state(True, 0.75, 0.5),
             {1: [(('Mine', 0.5, True), ('Theirs', 0.5, True))], 2: [(('Mine', 0.75, True), ('Theirs', 0.5, True))]}),
            (switch, state_of([1.0, 0.5], my_pivot=1),
             {3: [(('Mine', 0.75, True), ('Theirs 0', 1.0, True))], 6: [(('Mine', 0.5, True), ('Theirs 0', 1.0, True))]}),
            (both, state_of([1.0, 0.5], my_pivot=1), {0: [(('Mine', 0.5, True), ('Theirs 0', 1.0, True))]}),
            # the end of a turn: set at the hit and at each line that tells of HP, to the same state
            (poison, state_of([0.375], my_alive=[False], foe_hps=(0.9375,)),
             {2: [(('Mine', 0.375, False), ('Theirs 0', 0.9375, True))], 5: [(('Mine', 0.375, False), ('Theirs 0', 0.9375, True))],
              7: [(('Mine', 0.375, False), ('Theirs 0', 0.9375, True))]}),
        ]
        said, plain = {}, _beat()
        # a beat that knocks mine out: its bar runs out as the blow lands, it is up until its fainting is over (the
        # window is not told before the line after it) -- none of that was told of a beat before 2026-12-13, where
        # a Pokémon that fainted in a beat was kept up to the end of it
        for beat, state, expected in [(plain, _state(), {2: [(down, ('Theirs', 1.0, True))]}),
                                     (evolved, state_of([1.0], my_name='Mine-Mega', foe_hps=(0.5,)),
                                      each([(up, theirs_up), (up, theirs_up), (up, theirs_up), (mega, theirs_up),
                                            (mega, theirs_up), (mega, ('Theirs 0', 0.5, True)), (mega, ('Theirs 0', 0.5, True))])),
                                     (knocked_out, _state(),
                                      each([(up, ('Theirs', 1.0, True)), (up, ('Theirs', 1.0, True)),
                                            (down, ('Theirs', 1.0, True)), (down, ('Theirs', 1.0, True)),
                                            (down, ('Theirs', 1.0, True)), (down, ('Theirs', 1.0, True)),
                                            (down, ('Theirs', 1.0, True)), (('Mine', 0.0, False), ('Theirs', 1.0, True))]))] + cases:
            before = copy.deepcopy(state)
            told, ours = played(beat, state)
            self.assertEqual({k: [field(at)] for k, at in ours.items()}, expected)
            # what the player set its window to, in order, is what the cues have -- a beat recorded before has a
            # state of its own for each cue that sets the window, even where they come to the same
            self.assertEqual(once([field(at) for at in told]), once([field(at) for at in ours.values()]))
            # the player sets its window once a cue that has a state of its own; cues that come to the same share one
            self.assertEqual(len(told), len({id(at) for at in ours.values()}))
            self.assertEqual(state, before)                                   # the state given is not touched
            said[id(beat)] = {k: field(at) for k, at in ours.items()}
        self.assertEqual(plan.cue_states({'v': 1, 'kind': 'text', 'parts': []}, _state()), [])
        self.player.set_speed(4)                                               # the cues are the beat's own, not the speed's
        for beat, state in ((plain, _state()), (evolved, state_of([1.0], my_name='Mine-Mega', foe_hps=(0.5,))),
                            (knocked_out, _state())):
            told, ours = played(beat, state)
            self.assertEqual({k: field(at) for k, at in ours.items()}, said[id(beat)])
        self.assertEqual(_hp(self.window), [(1.0, True), (0.0, True), (0.0, False)])

    def test_a_mega_evolution_s_form_is_set_as_its_clip_is_over(self):
        """A Mega Evolution is on the field in its other form as the clip of its evolution is over: the window is
        set to it at the end cue of that step, which is the clip's end (43 frames: 2150 ms; the other steps end
        their cue 350 ms after the clip, for the HP bar: ``ui/fx_plan.plan``) -- and until then the form it had
        (``ui/beats.py``: the cues of that step but its last are as the event is told, which is before the engine
        changes the Pokémon).  Until 2026-12-23 the window was set to the other form as the clip began.  The page
        does the same (``tests/test_beats.py``, ``tests/test_ui_fx_plan.py``); the beat here is the director's own,
        as a seat is sent it."""
        from engine.events import EventMon, EventSeat
        from tests.test_beats import CLIPS, told
        mon = EventMon(EventSeat(0, 'Alice'), 0, 'Mine')
        theirs = EventMon(EventSeat(1, 'Bob'), 0, 'Theirs')
        before = (_state(True, 1.0), _state(True, 1.0))
        after = (_state(True, 1.0), _state(True, 1.0))
        for seat in after:
            seat['my_team']['pkms'][0]['name'] = 'Mine-Mega'
        names = [None]
        director = beats.Director(CLIPS, {0: 0, 1: 0}.get, latency=0, standing=lambda: names[0])
        names[0] = before
        self.assertIsNone(director.feed(*told('mega', mon, val='Mine-Mega', text='Mine mega evolved!')))
        names[0] = after
        self.assertIsNone(director.feed(*told('use', mon, val='Ice Beam')))
        beat = director.feed(*told('use', theirs, val='Earthquake'))      # the other side's move: the beat is done
        self.assertEqual(beat['kind'], 'move')
        self.assertEqual([[c[0]['my_team']['pkms'][0]['name'] for c in beat['cues'][:3]]], [['Mine', 'Mine', 'Mine-Mega']])
        self.store.index['clips']['common:megaevolution'] = {'n': 43, 'hit': 7}
        sent = beats.for_seat(beat, 0, CLIPS, {0: 0, 1: 0}.get, end=after[0])
        self.taken = self.clock.now
        self.assertTrue(self.player.takes({'state': after[0], 'log': 'the beat as text', 'action_required': None, 'beat': sent}))
        self.player._tick()

        def shown():
            return [state['my_team']['pkms'][0]['name'] for state, _ in self.window.updates]
        self.assertEqual(shown(), ['Mine'])                   # the clip begins: the form it had
        self._until(2149)
        self.assertEqual(shown(), ['Mine'])
        self.assertEqual(self.stage.run['own'], 'glow')        # its clip is not in the store: drawn as a glow, for the clip's time
        self._until(2150)
        self.assertEqual(shown(), ['Mine', 'Mine-Mega'])      # as the clip is over: the other form

    def test_the_lines_of_no_step_are_shown_three_at_the_most_one_a_latency(self):
        beat = {'v': 1, 'kind': 'text', 'parts': [{'lines': [['log', 'a'], ['log', 'b'], ['log', 'c'], ['log', 'd'], ['log', 'e']]},
                                                  {'kind': 'other', 'clip': None, 'user': ['foe', 0], 'target': None, 'start': [], 'hit': [], 'end': [['log', 'f']]}]}
        self._take(beat)
        self.assertEqual(self.window.lines, ['a'])
        self._until(700)
        self.assertEqual((self.window.lines, self.stage.run['own']), (['a', 'b', 'c', 'd', 'e'], 'glow'))   # three one a latency, the
        self._until(1200)                                                                        # rest with the last; then the glow
        self.assertEqual((self.window.lines[-1], self.stage.run), ('f', None))    # its line after the pause that follows
        self._until(1400)
        self.assertEqual(self.window.shown, 1)

    def test_the_speed_has_everything_come_sooner(self):
        self.player.set_speed(4)
        self.assertEqual((self.player.speed, self.stage.speed, icon_kind(self.player.speed_box), self.player.settings.value('speed', type=int)),
                         (4, 4, 'speed4', 4))
        self._take()
        self._until(1087)
        self.assertEqual(self.window.shown, 0)
        self._until(1088)
        self.assertEqual(self.window.shown, 1)

    def test_speed_is_one_button_that_goes_1_2_4_and_back(self):
        """The Speed control is one icon button -- a filled triangle, two, three (``speed1``, ``speed2``, ``speed4``)
        -- where it was a label and a drop-down list: a click plays at the next of the speeds and back at the
        first, and the tip says what it plays at and what a click gives."""
        box = self.player.speed_box
        tip = 'Speed %d×. Click for %d×. How fast the battle is played with its animations.'
        self.assertEqual((self.player.speed, icon_kind(box), box.isCheckable(), box.toolTip()), (1, 'speed1', False, tip % (1, 2)))
        for speed, after in ((2, 4), (4, 1), (1, 2)):
            box.click()
            self.assertEqual((self.player.speed, self.stage.speed, icon_kind(box), self.player.settings.value('speed', type=int)),
                             (speed, speed, 'speed%d' % speed, speed))
            self.assertEqual(box.toolTip(), tip % (speed, after))

    def test_animation_and_sound_are_two_switches_and_speed_is_greyed_while_nothing_is_animated(self):
        """Animation and Sound are two square icon buttons a click switches, where they were two ticked boxes.
        With the animations off there is nothing Speed could hasten: its button is greyed, and back with the
        animations."""
        player = self.player
        anim, sound, speed = player.anim_box, player.sound_box, player.speed_box
        self.assertEqual([button.objectName() for button in (anim, sound, speed)], ['FxAnimation', 'FxSound', 'FxSpeed'])
        self.assertEqual([(icon_kind(button), button.isCheckable(), button.width(), button.height()) for button in (anim, sound, speed)],
                         [('sparkle', True, player.TOGGLE, player.TOGGLE), ('sound', True, player.TOGGLE, player.TOGGLE),
                          ('speed1', False, player.TOGGLE, player.TOGGLE)])
        self.assertEqual((player.on, anim.isChecked(), sound.isChecked(), speed.isEnabled()), (True, True, True, True))
        anim.click()
        self.assertEqual((player.on, anim.isChecked(), sound.isChecked(), speed.isEnabled()), (False, False, False, False))
        self.assertFalse(player.takes({'state': _state(True), 'log': 'x', 'action_required': None, 'beat': _beat()}))
        anim.click()
        self.assertEqual((player.on, anim.isChecked(), sound.isChecked(), speed.isEnabled()), (True, True, True, True))
        sound.click()
        self.assertEqual((player.on, player.sound.on, sound.isChecked(), anim.isChecked()), (True, False, False, True))
        sound.click()
        self.assertEqual((player.sound.on, sound.isChecked()), (True, True))


    def test_the_three_buttons_stand_in_a_row_at_the_right_of_the_toolbar(self):
        """Since the redesign of 2026-12-12 the three buttons are three figures in the toolbar's row at its right: 28 square and
        3 apart (``Player.TOGGLE``, ``Player.toggles_at``; the page's .fx-toggles and .fx-button), the last 6 before the figure of
        the menu, a button's side in from the toolbar's right edge.  (Until then they were three small figures at the field's top
        right corner, over its picture: 22 square.)  Where they stand in the window is in tests/test_ui_client.py."""
        player = self.player
        self.assertEqual((player.TOGGLE, player.TOGGLE_Y, player.toggles_at(1130)), (28, 6, [992, 1023, 1054]))
        self.assertEqual(player.toggles_at(1130)[2] + player.TOGGLE + 6, 1130 - 14 - player.TOGGLE)   # 6 before the figure
        self.assertEqual([b - a for a, b in zip(player.toggles_at(1130), player.toggles_at(1130)[1:])], [31, 31])   # 28 and 3 apart
        self.assertEqual(player.toggles_at(900), [762, 793, 824])                 # from the toolbar's right edge, wherever that is
    def test_a_message_that_is_no_beat_ends_the_beat_being_played(self):
        self._take()
        self._until(1000)
        self.assertFalse(self.player.takes({'state': _state(True), 'log': '', 'action_required': 1}))
        self.assertEqual(self.window.lines, ['Round 3', 'Theirs used Earthquake!', '(Mine lost 50% of its health!)', 'a line at the end', 'Mine fainted!'])
        self.assertEqual((_hp(self.window)[-1], self.window.shown, self.player.playing, self.stage.run), ((0.0, False), 0, None, None))
        self._until(9000)
        self.assertEqual(self.window.shown, 0)                            # and the battle is not told of it

    def test_the_beat_of_a_replay_is_played_again_and_goes_on(self):
        calls = []
        self.taken = self.clock.now
        self.assertTrue(self.player.replay({'state': _state(), 'beat': _beat()}, lambda: calls.append('next')))
        self.player._tick()
        self.assertEqual(self.window.lines, ['Round 3'])
        self._until(4400)
        self.assertEqual((calls, self.window.shown), (['next'], 0))       # a replay tells the battle nothing
        self.assertFalse(self.player.replay({'state': _state()}, lambda: calls.append('plain')))    # saved without beats: as always
        self.assertEqual(calls, ['next'])
        self.assertTrue(self.player.replay({'state': _state(), 'beat': _beat()}, lambda: calls.append('again')))
        self.assertFalse(self.player.takes({'state': _state(True), 'log': '', 'action_required': None}))
        self.assertEqual(calls, ['next', 'again'])                         # a message of the battle came: gone on with
        self.assertTrue(self.player.replay({'state': _state(), 'beat': _beat()}, lambda: calls.append('stopped')))
        self.player.interrupt(True)                                        # the replay is stopped: not gone on with
        self.assertEqual(calls, ['next', 'again'])

    def test_a_move_that_lands_shakes_by_the_hp_it_took_and_colours_the_pokemon(self):
        beat = {'v': 1, 'kind': 'move', 'parts': [
            {'kind': 'move', 'clip': None, 'user': ['my', 0], 'target': ['foe', 0], 'move': 'earthquake',
             'start': [['log', 'Mine used Earthquake!']], 'hit': [['log', 'lost'], ['hp', 'foe', 0, -9.0], ['hp', 'foe', 0, -12.0]],
             'end': [['log', 'and again'], ['hp', 'foe', 0, -10.0]]}]}
        self._take(beat, _state(True, 1.0, 0.5))
        self.assertEqual(self.stage.blows, [])
        self._until(250)
        self.assertEqual([(round(blow['power'], 6), blow['x'], blow['y']) for blow in self.stage.blows], [(0.42, 429, 170)])   # the stage stands 12 under the top
        self.assertEqual(self.stage.tints['foe']['rgb'], (216, 120, 68))  # a Ground move
        self._until(700)
        self.assertEqual([state['foe_team']['pkms'][0]['hp_perc'] for state, _ in self.window.updates], [0.6])
        self._until(900)
        self.assertEqual([state['foe_team']['pkms'][0]['hp_perc'] for state, _ in self.window.updates], [0.6, 0.5])
        self.assertEqual(len(self.stage.blows), 1)                        # the HP told of at the end is no second blow

    def test_switched_off_nothing_is_taken_and_the_battle_is_told(self):
        self.window._battle_started = True
        self.player.anim_box.setChecked(False)
        self.assertEqual((self.player.on, self.window.watching, self.stage.isHidden(), self.window.laid), (False, [False], True, [True, False]))
        self.assertFalse(self.player.takes({'state': _state(True, weather='RainDance'), 'log': 'x', 'action_required': None, 'beat': _beat()}))
        self.assertEqual((self.window.lines, self.player.stage.layers), ([], []))
        self.player.anim_box.setChecked(True)
        self.assertEqual((self.player.on, self.window.watching, self.stage.isHidden(), self.window.laid), (True, [False, True], False, [True, False, True]))
        self.assertTrue(self.player.takes({'state': _state(True, weather='RainDance'), 'log': 'x', 'action_required': None, 'beat': _beat()}))
        self.player.anim_box.setChecked(False)                            # while a beat is being played
        self.assertEqual(self.window.lines, ['Round 3', 'Theirs used Earthquake!', '(Mine lost 50% of its health!)', 'a line at the end', 'Mine fainted!'])
        self.assertEqual(self.window.shown, 0)

    def test_the_buttons_follow_the_settings_and_say_what_cannot_be_done(self):
        clock = _Clock()
        player = _player(_Window(), clock, {'on': False, 'sound': False, 'speed': 2}, store=self.store)
        self.assertEqual((player.on, player.speed, icon_kind(player.speed_box), player.sound.on), (False, 2, 'speed2', False))
        self.assertEqual((player.anim_box.isChecked(), player.sound_box.isChecked(), player.sound_box.isEnabled(), player.speed_box.isEnabled()), (False, False, False, False))
        self.assertEqual(player.speed_box.toolTip(), 'Speed 2×. Click for 4×. How fast the battle is played with its animations.')
        player.anim_box.setChecked(True)
        self.assertEqual((player.on, player.sound_box.isChecked(), player.speed_box.isEnabled()), (True, False, True))
        player.sound_box.setChecked(True)
        self.assertEqual(player.sound.on, True)
        player.speed_box.click()
        self.assertEqual((player.speed, player.settings.value('speed', type=int), icon_kind(player.speed_box)), (4, 4, 'speed4'))
        self.assertEqual((player.settings.value('on', type=bool), player.settings.value('sound', type=bool)), (True, True))
        online = _player(_Window(online=True), clock, store=self.store)
        self.assertEqual((online.usable, online.on, online.anim_box.isEnabled(), online.anim_box.toolTip()),
                         (False, False, False, 'The animations are not played online: the game server sends the battle event by event.'))
        bare = _player(_Window(), clock, assets=os.path.join(_TMP, 'no_assets'))
        self.assertEqual((bare.usable, bare.on, bare.anim_box.isHidden(), bare.speed_box.isHidden(), bare.anim_box.toolTip()),
                         (False, False, True, True, 'The assets carry no animations (resource/assets/fx).'))

    def test_the_window_s_label_is_not_shown_while_the_stage_draws_its_pokemon(self):
        label = self.window.myPivot
        label.movie().setFileName(os.path.join(_TMP, 'back', 'mine.gif'))   # what the window's label shows
        self.assertFalse(label.isHidden())
        self.player.sprite('my', 'mine.gif')                               # the window names the file; the player knows it is the player's own
        self.assertEqual((self.stage.sides['my'].file, label.isHidden()), ('back/mine.gif', True))
        self.player.sprite('my', 'no-gif.gif')                            # a file that is no GIF: the window's own label
        self.assertEqual((self.stage.sides['my'].sprite, label.isHidden()), (None, False))
        self.player.sprite('my', 'mine.gif')
        self.assertTrue(label.isHidden())
        self.player.set(False)
        self.assertFalse(label.isHidden())
        self.player.set(True)                                              # the stage is told the sprite the window shows
        self.assertEqual((self.stage.sides['my'].file, label.isHidden()), ('back/mine.gif', True))

    def test_the_player_asks_the_client_whether_the_battle_is_animated(self):
        self.player.arm()
        self.assertEqual(self.window.watching, [True])                    # before a battle, as the page's player does
        self.player.arm()
        self.assertEqual(self.window.watching, [True])
        self.player.set(False)
        self.assertEqual(self.window.watching, [True])                    # no battle is on: the client is not asked

    def test_the_choice_is_kept_where_the_animations_cannot_run(self):
        """What the user chose is what the settings keep.  A window where the animations cannot run (online) has
        them off and the box greyed, and leaves the choice alone: it does not store "off" because it cannot play
        them.  Nothing is stored until the user changes something.  (An online window stored off, and the battles
        against the computer began without animations.)"""
        settings = QSettings(os.path.join(_TMP, 'choice.ini'), QSettings.IniFormat)
        stored = []
        put = settings.setValue
        settings.setValue = lambda key, value: (stored.append(key), put(key, value))
        opened = lambda online: _player(_Window(online=online), _Clock(), settings=settings, store=self.store)
        online = opened(True)
        self.assertEqual((online.on, online.wanted, online.anim_box.isEnabled(), online.anim_box.isChecked()), (False, True, False, False))
        online.anim_box.setChecked(True)                                  # checked all the same (it is greyed: not the user's doing)
        self.assertEqual(stored, [])                                      # a window's opening stores nothing
        local = opened(False)
        self.assertEqual((local.on, local.anim_box.isChecked()), (True, True))     # on, as nothing was switched off
        local.anim_box.setChecked(False)                                  # the user switches them off
        self.assertEqual((local.on, settings.value('on', type=bool)), (False, False))
        self.assertEqual(opened(False).on, False)                         # and they stay off where they could run
        self.assertEqual(opened(True).on, False)
        self.assertEqual(stored, ['on', 'sound', 'speed'])                  # once; the online window in between: nothing
        again = opened(False)
        again.anim_box.setChecked(True)
        self.assertEqual((again.on, settings.value('on', type=bool)), (True, True))
        self.assertEqual((opened(True).wanted, opened(False).on), (True, True))


# ---- the window and its client --------------------------------------------------------------------------------

@unittest.skipUnless(HAS, 'the assets carry no animations (resource/assets/fx)')
class WindowTests(unittest.TestCase):
    def setUp(self):
        from tests.test_ui_client import FakeClient
        self.client = FakeClient()
        # the window's player reads a file of the test's, not whatever the machine keeps: the setting is read where
        # Qt looks for it, which is fixed by then in a process where other tests used their settings before
        _COUNTER[0] += 1
        settings = QSettings(os.path.join(_TMP, 'window_%d.ini' % _COUNTER[0]), QSettings.IniFormat)
        patcher = patch.object(fx_player, 'QSettings', lambda *args: settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        with patch('ui.battle_window._ensure_icon_dir', lambda: None):
            self.ui = client_module.Client_UI(self.client, 0, online=False, ask_setup=False)
        self.clock = _Clock()
        self.ui.fx.clock = self.clock
        self.ui.fx.stage.clock = self.clock
        self.ui.fx._arm = lambda: None

    def tearDown(self):
        if getattr(self.ui, '_replay_timer', None) is not None:
            self.ui._replay_timer.stop()

    def test_with_the_animations_on_the_plates_stand_right_over_each_pokemon(self):
        """With the animations on the stage is where the backdrop is (``fx_plan.FIELD_AT``: 12 under the window's top, as the
        page's), each Pokémon in its zone (``fx_plan.ZONES['on']``) and its badges, name and HP bar right over what is drawn of it:
        where the style sheet puts them for a Pokémon 150 high until its sprite is read (``fx_plan.PLATES['on']``), then the HP bar
        ``PLATE_GAP`` over the first row its picture draws on and a row over that each.  The stage is over the backdrop and under all
        the rest.  Off, the plates stand beside the Pokémon, as the page's do."""
        ui = self.ui
        stage = ui.fx.stage
        self.assertTrue(ui.fx.on)
        self.assertEqual((stage.isVisible(), stage.geometry(), ui.myPivot.isVisible(), ui.foePivot.isVisible()),
                         (True, QRect(0, 12, 600, 370), True, True))
        self.assertEqual((stage.x(), stage.y()), plan.FIELD_AT)
        self.assertEqual((ui.myPivot.geometry(), ui.foePivot.geometry()), (QRect(43, 160, 232, 234), QRect(326, 69, 206, 226)))

        inset = battle_widgets.HP_INSET       # since the redesign of 2026-12-12 the HP bar stands 2 within its track (HP_INSET)

        def plates():
            """Where the three plates stand; the HP bar's place is its track's, as the plan says it (the bar itself is inset)."""
            return (ui.myPivotBadges.y(), ui.foePivotBadges.y(), ui.myPivotCaption.pos(), ui.foePivotCaption.pos(),
                    ui.myPivotHP.pos() - QPoint(inset, inset), ui.foePivotHP.pos() - QPoint(inset, inset), ui.foePivotPct.pos())

        self.assertEqual(plates(), (143, 37, QPoint(72, 165), QPoint(354, 59), QPoint(72, 187), QPoint(354, 81), QPoint(354, 81)))   # no sprite read yet
        self.assertEqual((ui.myPivotBadges._anchor_x, ui.foePivotBadges._anchor_x, ui.myPivotBadges._max_w, ui.foePivotBadges._max_w,
                          ui.foePivotBadges._right_limit), (72, 354, 150, 150, 458))
        # the stage: over the backdrop, under all the rest.  The field's widgets are in a box of their own since the redesign of
        # 2026-12-12 (ui.field), the stage with them; the box itself is under the toolbar and the log
        field = [child for child in ui.field.children() if isinstance(child, QWidget)]
        self.assertLess(field.index(ui.bg), field.index(stage))
        self.assertTrue(all(field.index(stage) < field.index(w) for w in (ui.foePivot, ui.myPivot, ui.left_margin, ui.foePivotCaption)))
        window = [child for child in ui.children() if isinstance(child, QWidget)]
        self.assertTrue(all(window.index(ui.field) < window.index(w) for w in (ui.log, ui.cond_panel, ui.moves_title)))
        ui.change_movie(True, 'Charizard')
        ui.change_movie(False, 'Pikachu')
        # each as big as its zone lets, its feet on the ground: the player's 12 right of the zone's own (159)
        self.assertEqual([(side.file, side.place, round(side.scale, 4)) for side in (stage.sides['my'], stage.sides['foe'])],
                         [('back/charizard.gif', (159, 240), round(0.9 * 232 / 172, 4)), ('pikachu.gif', (429, 183), 1.62)])
        self.assertEqual((ui.myPivot.isHidden(), ui.foePivot.isHidden()), (True, True))
        self.assertEqual(plates(), (81, 76, QPoint(72, 103), QPoint(354, 98), QPoint(72, 125), QPoint(354, 120), QPoint(354, 120)))
        for name, badges, caption, hp in (('my', ui.myPivotBadges, ui.myPivotCaption, ui.myPivotHP),
                                          ('foe', ui.foePivotBadges, ui.foePivotCaption, ui.foePivotHP)):
            ink_top = stage.y() + stage.sides[name].top                         # the first row the picture draws on, in the window
            gap = ink_top - (hp.y() - inset + plan.PLATE_BAR)                   # under the HP bar's track: the gap, and what rounding left
            self.assertTrue(plan.PLATE_GAP <= gap < plan.PLATE_GAP + 1, (name, ink_top))
            self.assertEqual((caption.y(), badges.y()), (hp.y() - inset - plan.PLATE_STEP, hp.y() - inset - 2 * plan.PLATE_STEP), name)
            self.assertGreaterEqual(badges.y(), plan.PLATE_TOP, name)
        ui.fx.anim_box.setChecked(False)
        self.assertEqual((stage.isVisible(), ui.myPivotCaption.pos(), ui.foePivotCaption.pos(), ui.myPivotHP.pos(), ui.foePivotHP.pos()),
                         (False, QPoint(72, 183), QPoint(350, 84), QPoint(72 + inset, 203 + inset), QPoint(350 + inset, 104 + inset)))
        self.assertEqual((ui.myPivot.geometry(), ui.foePivot.geometry(), ui.myPivotBadges._anchor_x, ui.foePivotBadges._anchor_x, ui.foePivotBadges._right_limit),
                         (QRect(100, 107, 250, 250), QRect(370, 0, 250, 250), 72, 350, 458))
        ui._battle_started = True
        ui.fx.anim_box.setChecked(True)
        self.assertEqual(self.client.watching, [True])                    # a battle on the go: the client is asked
        ui.fx.anim_box.setChecked(False)
        self.assertEqual(self.client.watching, [True, False])

    def test_the_window_shows_the_beat_through_the_player_and_keeps_it_for_the_replay(self):
        ui = self.ui
        ui.change_movie(True, 'Charizard')
        ui.change_movie(False, 'Pikachu')
        self.assertEqual((ui.myPivot.isHidden(), ui.foePivot.isHidden(), ui.fx.stage.sides['my'].file, ui.fx.stage.sides['foe'].file),
                         (True, True, 'back/charizard.gif', 'pikachu.gif'))
        taken = self.clock.now
        ui.add_log({'state': _full_state(False, 0.0), 'log': 'the beat as text', 'action_required': None, 'beat': _beat()})
        ui.fx._tick()
        self.assertEqual([snap.get('beat') for snap in ui._replay_snapshots], [_beat()])
        self.assertEqual(ui.log.toPlainText().strip().splitlines()[-1], 'Round 3')
        _run(ui.fx, self.clock, taken + 4400)
        self.assertEqual(self.client.shown, 1)
        self.assertEqual(ui.log.toPlainText().strip().splitlines()[-3:], ['(Mine lost 50% of its health!)', 'a line at the end', 'Mine fainted!'])
        self.assertEqual((ui.round_label.text(), ui.myPivotHP.width()), ('Round 3', 0))           # the HP as it is at the end
        ui.add_log({'state': _full_state(), 'log': 'after', 'action_required': None})         # no beat: as always
        self.assertEqual((ui.log.toPlainText().strip().splitlines()[-1], ui._replay_snapshots[1].get('beat')), ('after', None))
        taken = self.clock.now
        ui.on_replay_clicked()                                                    # the replay plays the beat again
        ui.fx._tick()
        self.assertTrue(ui._replay_active)
        self.assertEqual(ui.log.toPlainText().strip().splitlines()[-1], 'Round 3')
        _run(ui.fx, self.clock, taken + 4400)
        self.assertEqual((ui._replay_active, ui._replay_index, ui.log.toPlainText().strip().splitlines()[-1]),
                         (True, 1, 'Mine fainted!'))                               # the beat played again to its end; the window goes
        ui._replay_step()                                                         # on with the next snapshot when its time comes
        self.assertEqual((ui._replay_active, ui.replay_button.text(), ui.log.toPlainText().strip().splitlines()[-1]), (False, 'Replay', 'after'))
        ui.on_replay_clicked()
        ui.on_replay_clicked()                                                    # ... and Stop stops it
        self.assertEqual((ui._replay_active, ui.replay_button.text(), ui.fx.playing), (False, 'Replay', None))

    def test_the_client_tells_every_battle_as_the_window_s_box_says(self):
        window, clock = _Window(), _Clock()
        _player(window, clock, store=_field_store())
        calls = []

        class Game(object):
            def __init__(self, mode=None, ai_level=None):
                self.log = SimpleNamespace(latency=client_module.LATENCY)

            def set_client(self, client):
                pass

            def watch(self, clips):
                calls.append(clips)
        # a fake game: starting it is left to a stand-in (a session needs the game's seats, 4c of the refactor)
        with patch.object(client_module, 'Game', Game), \
                patch.object(client_module, 'play_local', lambda game, **given: None):
            client = client_module.Client(1)
            client.set_ui(window)
            client.start_local_battle()
            client.start_local_battle()
            self.assertEqual([call is not None for call in calls], [True, True])    # the box says on: every battle is told so
            self.assertTrue(calls[1]['clips'])
            window.fx.set(False)
            client.start_local_battle()
            self.assertEqual([call is not None for call in calls], [True, True, False])
            window.fx.set(True)
            client.start_local_battle()
            self.assertEqual([call is not None for call in calls], [True, True, False, True])
            client.watch(False)
            self.assertEqual(calls[-1:], [None])
            # ... and the client has no door to the game for a seat that says it showed a beat since batch 4j of
            # the refactor: ``Client.presented`` tells the client's own play queue (session/play.py)
            asked = len(calls)
            client.presented()
            self.assertEqual((len(calls), calls[-1:]), (asked, [None]))

    # The battle of the test below is one that can be played again.  Both teams are presets by their number
    # (ACCEPTANCE 5.7: a random preset makes a game nobody can replay), and the engine's and the computer's numbers
    # come from the module's ``random``, seeded before the battle starts.  A failure of the test says the seed, the
    # teams, what the window was doing, what it was told last and the lines it showed last.
    WHOLE_BATTLE = {'mine': 1, 'foe': 2, 'seed': 20261213, 'beats': 6, 'tick_ms': 40, 'tick_cap': 4000, 'stop_ms': 140000}

    def test_a_whole_battle_against_the_computer_is_shown_line_for_line(self):
        """A battle on this machine, as the lobby starts one, animated at 4x, answered by the first move or switch
        the window offers, given up by the window once six beats were shown and it is asked for something with all
        it was told shown: what the window shows is the battle's log line for line, the six beats were played to
        their ends (the window told the client of each), no frame failed, and the replay keeps the beats.  The
        window leaves its event loop only once the battle is over and its seat was shown all it was told."""

        from data.teams import read_team_by_id

        from ai.players import RandomPlayer, Signal
        from ui.dialogs.team_selection import TeamChoice
        setup = self.WHOLE_BATTLE
        client = client_module.Client(1)
        with patch('ui.battle_window._ensure_icon_dir', lambda: None), \
                patch('ui.battle_window._replays_dir', lambda: os.path.join(_TMP, 'replays')), \
                patch.object(RandomPlayer, 'random_preset_team',
                             lambda player: read_team_by_id(setup['foe'])):      # the computer's team, by number too
            ui = client_module.Client_UI(client, 1, online=False, ask_setup=False)
            ui.fx.set_speed(4)
            lines, shown, told = [], [], []
            tell, said, take = ui._append_battle_log_line, client.presented, ui.add_log
            ui._append_battle_log_line = lambda line: (lines.append(line), tell(line))
            client.presented = lambda: (shown.append(1), said())

            def taken(msg):
                """A message as the window takes it (for a failure to say what it was told last)."""
                if isinstance(msg, dict):
                    told.append('%s %r %s' % ('beat' if msg.get('beat') else 'told',
                                              (msg.get('log') or '').split('\n')[0][:50], msg.get('action_required')))
                else:
                    told.append('line %r' % (msg,))
                take(msg)
            ui.add_log = taken
            random.seed(setup['seed'])
            client.start_local_battle(TeamChoice(mode='preset', preset_id=setup['mine']), ai_level='random')
            game = client.game
            ticks, given_up, left = [0], [False], [None]

            def shown_all():
                """The seat was shown all it was told so far and the window plays nothing (session/play.py)."""
                return client.play.on_show is None and not client.play.waiting and ui.fx.playing is None

            def tick():
                ticks[0] += 1
                asked = ui.action_required in (Signal.Move, Signal.Switch, Signal.Switch_in_turn)
                if asked and len(shown) >= setup['beats'] and shown_all() and not given_up[0]:
                    given_up[0] = True             # asked, with all it was told shown: the end cuts no beat short
                    client.request_surrender()
                elif ui.action_required == Signal.Move:
                    for move in ui.moves:
                        if move.isEnabled():
                            move.click()
                            break
                elif ui.action_required in (Signal.Switch, Signal.Switch_in_turn):
                    for slot in ui.pkm_switch:
                        if slot.isEnabled():
                            slot.click()
                            break
                if ui._battle_over and shown_all():
                    left[0] = 'the battle is over and all it told the seat is shown'
                elif ticks[0] > setup['tick_cap']:
                    left[0] = 'the battle was not over and shown after %d ticks' % ticks[0]
                if left[0] is not None:
                    APP.quit()
            timer = QTimer()
            timer.timeout.connect(tick)
            timer.start(setup['tick_ms'])
            stopper = QTimer()                 # the way out if the battle never ends; stopped below, for left armed it
            stopper.setSingleShot(True)        # would quit the application in the middle of a later test (its event loop)
            stopper.timeout.connect(APP.quit)
            stopper.start(setup['stop_ms'])
            try:
                APP.exec_()
            finally:
                timer.stop()
                stopper.stop()
                client.presented, ui._append_battle_log_line, ui.add_log = said, tell, take
                game.shutdown_and_join()

        def about(text):
            """``text`` with what the window was doing: what a failed assertion says."""
            return ('%s (seed %d, presets %d and %d, %d ticks, given up %s, left because %s; asked %s, a beat playing %s, '
                    'on show %s, waiting %d, over %s; told last %s)' % (
                        text, setup['seed'], setup['mine'], setup['foe'], ticks[0], given_up[0],
                        left[0] or 'its stopper fired', ui.action_required, ui.fx.playing is not None,
                        client.play.on_show is not None, client.play.waiting, ui._battle_over, told[-6:]))
        self.assertTrue(given_up[0], about('the window never gave the battle up'))
        self.assertTrue(ui._battle_over, about('the battle was not over when the window left its event loop'))
        self.assertGreaterEqual(len(shown), setup['beats'], about('too few beats were played to their end'))
        self.assertEqual(ui.fx.stage.failed, 0, about('frames of the stage could not be drawn'))
        shown_lines = [line for line in '\n'.join(lines).split('\n') if line.strip()]
        kept = [line for line in game.log_text.split('\n') if line.strip()]
        self.assertGreaterEqual(len(shown_lines), 3, about('the window was not told the start of the game and the teams'))
        shown_of_battle, log_lines = shown_lines[3:], kept
        at = next((i for i, pair in enumerate(zip(shown_of_battle, log_lines)) if pair[0] != pair[1]),
                  min(len(shown_of_battle), len(log_lines)))
        self.assertEqual(shown_of_battle, log_lines, about(              # the battle's log, line for line
            'the window showed last %s; the log holds last %s; they part at line %d, where the window shows %r and the log '
            'says %r' % (shown_of_battle[-6:], log_lines[-6:], at, shown_of_battle[at:at + 1], log_lines[at:at + 1])))
        self.assertRegex(shown_lines[0], r'^The game between \S+ and \S+ started!$')   # and before it, the game's
        self.assertEqual([line.split("'s Pokémon: ")[0] for line in shown_lines[1:3]],     # start and the two teams,
                         [player.name for player in game.players])                        # which the game does not keep
        self.assertTrue(any(snap.get('beat') for snap in ui._replay_snapshots), about('the replay keeps no beat'))


def _line(text):
    """A message of the battle that asks for nothing: ``text`` with the full state."""
    return {'state': _full_state(), 'log': text, 'action_required': None}


class _Socket(object):
    """A socket that holds frames of a server for ``Client.read_data`` to read once (nothing else of a connection's)."""

    def __init__(self, *frames):
        self.data = b''.join(protocol.encode(frame) for frame in frames)

    def bytesAvailable(self):
        return len(self.data)

    def readAll(self):
        data, self.data = self.data, b''
        return SimpleNamespace(data=lambda: data)


def _events(seq, text):
    """The frame of a server for a line of the game."""
    return {'type': 'events', 'seq': seq, 'state': _full_state(), 'log': text}


class TheWindowIsPlayedItsBattle(unittest.TestCase):
    """A real ``Client`` of the desktop window with its play queue (``session/play.py``; stage 4, batch 4j of the
    refactor).  The engine of a battle on this machine no longer waits for a seat: it tells the seat each message on
    its own thread and goes on, and the client's queue shows the window what it was told on the window's thread, one
    by one at the seat's pace; a beat holds the next one until the window says it showed it; an ask reaches the
    session as the window is shown it.  The game is a stand-in (how long a beat takes, the seat's pace, a door to the
    session: what the client asks of the real one), and the window's own player is off: a beat is shown as its text,
    and the test says the window showed it (``Client.presented``), as the player does."""

    PACE = 1.0                # seconds a line stays before the next: long enough to see that nothing is shown early

    def setUp(self):
        _COUNTER[0] += 1
        settings = QSettings(os.path.join(_TMP, 'window_%d.ini' % _COUNTER[0]), QSettings.IniFormat)
        patcher = patch.object(fx_player, 'QSettings', lambda *args: settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.told, self.order, self.threads, self.at, self.watches = [], [], [], [], []
        self.ended, self.windows = [], []
        self.window()

    def tearDown(self):
        for ui in self.windows:
            ui.close()                      # Client_UI._shutdown_battle_environment: the client's queue is closed

    def window(self, beat=None):
        """A client and its window over a stand-in for the game (``beat``: seconds a beat takes to show): this
        client and window from now on.  What the seat was shown an ask is told to the session (``told``); what the
        window is shown, in order with it (``order``), on which thread (``threads``) and when (``at``); what the
        client asks the game (``watches``)."""
        with patch('ui.battle_window._ensure_icon_dir', lambda: None), \
                patch('ui.battle_window._replays_dir', lambda: os.path.join(_TMP, 'replays')):
            client = client_module.Client(1)
            ui = client_module.Client_UI(client, 1, online=False, ask_setup=False)
        self.windows.append(ui)
        self.client, self.ui = client, ui

        def ask_shown(seat):
            self.told.append(seat)
            self.order.append('told')
        client.set_game(SimpleNamespace(beat_seconds=lambda b: None if b is None else beat,
                                        watch=self.watches.append, session=SimpleNamespace(ask_shown=ask_shown),
                                        log=SimpleNamespace(latency=self.PACE),
                                        shutdown_and_join=lambda: self.ended.append(True),
                                        players=[SimpleNamespace(name='Satoshi'), SimpleNamespace(name='BJK')]))
        if ui.fx is not None:
            ui.fx.set(False)                # the window's own player off: a beat is a line the window shows itself
        show, add = client._play._show, ui.add_log

        def shown(held):
            self.threads.append(QThread.currentThread() == APP.thread())
            self.at.append(time.perf_counter())
            show(held)
        client._play._show = shown

        def added(message):
            self.order.append('window')
            add(message)
        ui.add_log = added
        return client, ui

    def lines(self):
        """The lines of the battle the window shows (not the status lines)."""
        text = self.ui.log.toPlainText()
        return [line for line in text.splitlines() if line.strip() and not line.startswith('[Status]')]

    def tell(self, *messages):
        """The battle tells the seat these messages on its own thread, as the session's does."""
        thread = threading.Thread(target=lambda: [self.client.recv_msg(message) for message in messages])
        thread.start()
        thread.join(10)
        self.assertFalse(thread.is_alive())

    def feed(self, *frames):
        """Frames of a server reach the client's socket at once, on the window's thread (``Client.read_data``)."""
        real, self.client.socket = self.client.socket, _Socket(*frames)
        try:
            with contextlib.redirect_stdout(io.StringIO()):        # ``read_data`` says what it does
                self.client.read_data()
        finally:
            self.client.socket = real

    def until(self, condition, timeout=10.0):
        """The window's events are turned until ``condition`` holds: False when it never does."""
        end = time.time() + timeout
        while time.time() < end and not condition():
            APP.processEvents()
            time.sleep(0.002)
        APP.processEvents()
        return condition()

    def test_what_the_battle_tells_on_its_own_thread_is_shown_on_the_window_s_one_by_one_at_the_seat_s_pace(self):
        client = self.client
        self.assertIs(client.play, client._play)
        self.tell(_line('the first line'), _line('the second line'))
        self.assertEqual((self.lines(), client.play.waiting), ([], 2))           # not shown where it is told
        APP.processEvents()
        self.assertEqual((self.lines(), client.play.waiting, self.threads), (['the first line'], 1, [True]))
        self.assertTrue(self.until(lambda: len(self.lines()) == 2))
        self.assertEqual((self.lines(), self.threads, client.play.waiting),
                         (['the first line', 'the second line'], [True, True], 0))
        self.assertGreaterEqual(self.at[1] - self.at[0], self.PACE)              # the next a pace later, by a timer of the window's
        self.assertEqual((self.told, self.watches), ([], []))                    # nothing asked, nothing asked of the game

    def test_the_window_is_shown_a_copy_of_what_the_seat_was_told(self):
        """The engine goes on as soon as it has told: the state a message carries holds lists of the engine's own."""
        message = _line('a line')
        self.tell(message)
        message['state']['round'] = 99
        message['log'] = 'changed after the telling'
        self.assertTrue(self.until(lambda: self.lines() == ['a line']))
        self.assertEqual((self.ui._last_state['round'], self.threads), (3, [True]))

    def test_a_beat_holds_the_next_until_the_window_says_it_showed_it(self):
        client, ui = self.window(beat=30.0)
        self.assertIs(ui, self.ui)
        self.tell(dict(_line('a beat as text'), beat=_beat()), _line('after the beat'))
        APP.processEvents()
        self.assertEqual((self.lines(), client.play.waiting), (['a beat as text'], 1))
        self.assertEqual(client.play.on_show[0]['beat'], _beat())                # the beat as the battle sent it
        self.assertFalse(self.until(lambda: len(self.lines()) == 2, timeout=0.3))     # 30 seconds to show: the next waits
        client.presented()                                                       # the window's player is done with it
        self.assertEqual((self.lines(), self.threads), (['a beat as text', 'after the beat'], [True, True]))   # at once

    def test_the_animations_go_off_while_a_beat_is_shown(self):
        client = self.window(beat=30.0)[0]
        client.watch(True)
        self.tell(dict(_line('a beat as text'), beat=_beat()))
        APP.processEvents()
        self.assertEqual(self.lines(), ['a beat as text'])
        self.tell(_line('after'))
        self.assertEqual((self.lines(), client.play.waiting), (['a beat as text'], 1))
        client.watch(False)                  # the window cut the beat short and will not say it showed it
        self.assertEqual((self.lines(), client._watching, self.watches[-1:]), (['a beat as text', 'after'], False, [None]))

    def test_when_the_line_went_what_came_over_it_is_shown_before_the_window_is_dealt_with(self):
        client = self.client

        def over_the_line():
            client._play.put('first', pace=0)
            client._play.put('second', pace=0)
        thread = threading.Thread(target=over_the_line)
        thread.start()
        thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertEqual((self.lines(), client.play.waiting), ([], 2))
        client.line_went()                   # then Client_UI.onDisconnect clears the window for the battle to come
        self.assertEqual((self.lines(), self.threads), (['Server: first', 'Server: second'], [True]))   # before it returns

    def test_frames_of_a_server_wait_their_turn_and_a_line_is_shown_once_what_came_before_it_was(self):
        """Online the server sends a step at once since batch 4j (it used to pace the lines): this window paces them."""
        from ai.players import Signal
        client, ui = self.client, self.ui
        self.feed(_events(1, 'the first game line'))
        self.assertEqual((self.lines(), client.play.waiting), (['the first game line'], 0))      # nothing before it: at once
        self.feed(_events(2, 'the second game line'), {'type': 'notice', 'text': 'a line of the server'})
        self.assertEqual((self.lines(), client.play.waiting), (['the first game line'], 2))      # the first is on show still
        self.assertTrue(self.until(lambda: len(self.lines()) == 3))
        self.assertEqual(self.lines(), ['the first game line', 'the second game line', 'Server: a line of the server'])
        self.feed({'type': 'notice', 'text': 'another'})
        self.assertEqual((self.lines()[-1], client.play.waiting, self.threads), ('Server: another', 0, [True] * 4))
        client.game = None                    # an ask of a server: there is no session behind this client to tell
        self.feed({'type': 'request', 'seq': 3, 'state': _full_state(), 'request': {'kind': 'move', 'id': 1}})
        self.assertEqual((ui.action_required, client.play.waiting, self.told), (Signal.Move, 0, []))

    def test_an_ask_is_told_to_the_session_as_the_window_is_shown_it_not_before(self):
        from ai.players import Signal
        client = self.client
        self.tell(_line('a line before the ask'), dict(_line(''), action_required=Signal.Switch))
        self.assertEqual((self.told, self.order, client.play.waiting), ([], [], 2))
        APP.processEvents()
        self.assertEqual((self.lines(), self.told, self.order), (['a line before the ask'], [], ['window']))
        self.assertTrue(self.until(lambda: len(self.told) == 1))
        APP.processEvents()
        self.assertEqual((self.told, self.order, self.ui.action_required), ([1], ['window', 'told', 'window'], Signal.Switch))
        self.assertEqual(self.lines(), ['a line before the ask'])                 # an ask brings no line

    def test_a_client_without_a_window_takes_an_ask_as_shown_as_it_comes(self):
        from ai.players import Signal
        bare = client_module.Client(0)      # the computer's seat of a battle on this machine
        bare.set_game(self.client.game)
        bare.recv_msg(dict(_line('a line nobody shows'), action_required=Signal.End))
        self.assertEqual((self.told, bare.ui, bare.play.waiting), ([0], None, 0))

    def test_the_window_gone_nothing_more_is_shown(self):
        client = self.client
        self.tell(_line('never shown'))
        self.ui.close()                     # Client_UI._shutdown_battle_environment
        APP.processEvents()
        self.assertEqual((self.lines(), client.play.closed), ([], True))
        self.assertFalse(client.play.put('never either', pace=0))
        self.tell(_line('not this either'))
        client.line_went()
        APP.processEvents()
        self.assertEqual((self.lines(), client.play.waiting), ([], 0))

    def test_a_rematch_shows_nothing_of_the_battle_before(self):
        """The battle before is stopped while it still holds two lines for the window: the same queue goes on
        emptied -- nothing of that battle is shown after the rematch."""
        client, made, ended, pace = self.client, [], self.ended, self.PACE
        self.tell(_line('held by the battle before'), _line('held behind it'))
        self.assertEqual((self.lines(), client.play.waiting), ([], 2))           # told, not shown yet

        class Game(object):
            def __init__(self, mode=None, ai_level=None):
                made.append(self)
                self.log = SimpleNamespace(latency=pace)
                self.play_mode = '1p'

            def set_client(self, client):
                pass

            def watch(self, clips):
                pass

            def shutdown_and_join(self):
                ended.append('the battle before')
        with patch.object(client_module, 'Game', Game), \
                patch.object(client_module, 'play_local', lambda game, **given: None):
            client.start_local_battle(rematch=True)
        self.assertEqual((len(made), client.game is made[0]), (1, True))
        self.assertEqual((ended, client.play is client._play), ([True], True))    # the battle before was stopped
        self.assertEqual(client.play.waiting, 0)                                 # what it held is gone before anything is shown
        APP.processEvents()
        self.assertEqual((self.lines(), client.play.waiting), ([], 0))


if __name__ == '__main__':
    unittest.main()
