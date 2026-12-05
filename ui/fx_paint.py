"""Pictures as the stage draws them (``ui/fx_stage.py``): the frames of a sprite and the cells of a clip, each
as the painter wants it; with the tone and the colour a cel gives it (RGSS), or in one colour (a flash); and
drawn scaled, turned, mirrored, at an opacity and in a blend as ``web/fx.js`` draws it on its canvas.

A picture is not looped over pixel by pixel in Python: its channels are taken apart as ``bytes`` (one a pixel),
each goes through a table of 256 answers (``bytes.translate``), and what the page's ``shade`` works out in floats
is within a level or two of what comes out here (``tests/test_ui_fx.py``).
"""
from PyQt5.QtCore import QPointF, QSize, Qt
from PyQt5.QtGui import QColor, QImage, QPainter

from ui import fx_plan as plan

ARGB32 = QImage.Format_ARGB32
PREMULTIPLIED = QImage.Format_ARGB32_Premultiplied
# the formats whose bytes in memory are (blue, green, red, alpha) or (red, green, blue, alpha) a pixel
WITH_ALPHA_AT = (QImage.Format_ARGB32, QImage.Format_ARGB32_Premultiplied, QImage.Format_RGBA8888,
                 QImage.Format_RGBA8888_Premultiplied)
SOURCE_OVER, PLUS, DIFFERENCE = (QPainter.CompositionMode_SourceOver, QPainter.CompositionMode_Plus,
                                 QPainter.CompositionMode_Difference)


def whole(v):
    """A channel as a whole number from 0 to 255, halves to the even one (as a canvas keeps them)."""
    return 0 if v < 0 else 255 if v > 255 else round(v)


def _table(fn):
    return bytes(fn(c) for c in range(256))


_LUMA = (_table(lambda c: int(c * 0.299 + 0.5)), _table(lambda c: int(c * 0.587 + 0.5)),
         _table(lambda c: int(c * 0.114 + 0.5)))
_tables = {}


def _memo(key, make):
    got = _tables.get(key)
    if got is None:
        got = _tables[key] = make()
    return got


def _planes(image):
    """The red, the green, the blue and the alpha of an ARGB32 picture, each the ``bytes`` of its pixels."""
    raw = bytes(image.constBits().asarray(image.sizeInBytes()))
    return raw[2::4], raw[1::4], raw[0::4], raw[3::4]


def _weave(w, h, r, g, b, a):
    """A picture (ARGB32, not premultiplied) of four channels that are the ``bytes`` of its pixels."""
    buf = bytearray(w * h * 4)
    buf[2::4], buf[1::4], buf[0::4], buf[3::4] = r, g, b, a
    return QImage(bytes(buf), w, h, ARGB32).copy()


class Pic(object):
    """A picture: ``image`` as the painter draws it (premultiplied), ``plain`` with its colours as they are read
    (a tone or a colour is worked out on those), its channels and its greyness taken apart once; its tints and
    its pixels put out (``put_out``), made once each."""

    def __init__(self, plain):
        self.plain = plain if plain.format() == ARGB32 else plain.convertToFormat(ARGB32)
        self.image = self.plain.convertToFormat(PREMULTIPLIED)
        self.width, self.height = self.plain.width(), self.plain.height()
        self._planes = self._luma = None
        self.shades = {}
        self.put_out_pics = {}

    def planes(self):
        if self._planes is None:
            self._planes = _planes(self.plain)
        return self._planes

    def luma(self):
        """How light each pixel is (0.299 r + 0.587 g + 0.114 b), the ``bytes`` of its pixels."""
        if self._luma is None:
            r, g, b, _ = self.planes()
            self._luma = _added(r.translate(_LUMA[0]), g.translate(_LUMA[1]), b.translate(_LUMA[2]))
        return self._luma

    def shade(self, tint=None, paint=None, solid=None):
        """This picture as ``tone`` and ``color`` (``fx_plan.shaded``) make it, or in ``solid`` (every opaque
        pixel in that colour)."""
        key = (tint, paint, solid)
        got = self.shades.get(key)
        if got is None:
            got = self.shades[key] = Pic(_shaded(self, tint, paint, solid))
        return got

    def put_out(self, by):
        """This picture with each of its pixels ``by`` times as wide and tall, nearest."""
        got = self.put_out_pics.get(by)
        if got is None:
            size = QSize(self.width * by, self.height * by)
            got = self.put_out_pics[by] = Pic(self.plain.scaled(size, Qt.IgnoreAspectRatio, Qt.FastTransformation))
        return got


def _added(*channels):
    """Pictures' worth of bytes (a byte a pixel) added pixel by pixel, where no sum is past 255."""
    total = 0
    for one in channels:
        total += int.from_bytes(one, 'big')
    return total.to_bytes(len(channels[0]), 'big')


def _shaded(pic, tint, paint, solid):
    w, h = pic.width, pic.height
    r, g, b, a = pic.planes()
    if solid:
        return _weave(w, h, bytes((solid[0],)) * (w * h), bytes((solid[1],)) * (w * h), bytes((solid[2],)) * (w * h), a)
    if tint and paint and paint[3] and tint[3]:
        return _shaded_each(pic, tint, paint)     # faded to grey and pulled to a colour: a handful of cels
    k = 1 - tint[3] / 255 if tint else 1.0        # how much of its own colour the tone leaves (its grey)
    alpha = paint[3] / 255 if paint and paint[3] else 0.0

    def moved(channel, offset):                   # the channel, faded to grey by the tone and moved by it
        return _table(lambda c: whole(k * c + offset))

    def pulled(channel, offset):                  # ..., and toward the colour (by no more than RGSS pulls)
        colour = paint[channel]
        return _table(lambda c: whole(_pulled(k * c + offset, colour, alpha)))

    tables = []
    for channel, offset in enumerate(tint[:3] if tint else (0, 0, 0)):
        if alpha:
            made = _memo(('pull', k, offset, paint[channel], paint[3]), lambda: pulled(channel, offset))
        else:
            made = _memo(('tone', k, offset), lambda: moved(channel, offset))
        tables.append(made)
    r, g, b = (one.translate(table) for one, table in zip((r, g, b), tables))
    if k >= 1:
        return _weave(w, h, r, g, b, a)
    grey = pic.luma().translate(_memo(('grey', k), lambda: _table(lambda c: int((1 - k) * c))))
    out = _weave(w, h, r, g, b, b'\xff' * (w * h))     # the channels alone; the grey is added as the painter adds
    painter = QPainter(out)
    painter.setCompositionMode(PLUS)
    painter.drawImage(0, 0, _weave(w, h, grey, grey, grey, b'\xff' * (w * h)))
    painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)      # and the picture's own alpha is kept
    painter.drawImage(0, 0, pic.plain)
    painter.end()
    return out


def _pulled(value, colour, alpha):
    return value + (plan.toward(value, colour) - value) * alpha


def _shaded_each(pic, tint, paint):
    """As ``_shaded``, pixel by pixel in floats (as the page does): for what the tables cannot do in one go."""
    w, h = pic.width, pic.height
    r, g, b, a = pic.planes()
    out = [plan.shaded(*pixel, tint, paint) for pixel in zip(r, g, b)]
    return _weave(w, h, *(bytes(pixel[i] for pixel in out) for i in range(3)), a)


def draw(painter, pic, x, y, zoom_x, zoom_y, angle, mirror, alpha, blend, sharp, off_x=None, off_y=None, device=1):
    """``pic`` drawn with the point ``off_x, off_y`` from its top-left (its centre by default) at (x, y): scaled,
    turned (degrees, counter-clockwise as RGSS turns a sprite), mirrored, at ``alpha`` and in ``blend`` (1: added
    to what is there, 2: taken from it).  ``sharp``: its pixels are kept square (``fx_plan.sampling``), a pixel
    of the screen being ``device`` of the painter's units.  A picture that is turned and mirrored is mirrored
    first, as RGSS mirrors a sprite's bitmap and then turns the sprite: what it shows points the other way
    round."""
    if zoom_x <= 0 or zoom_y <= 0 or alpha <= 0:
        return
    how = plan.sampling(zoom_x, zoom_y, angle, device, sharp)
    if how > 1:
        pic = pic.put_out(how)
        zoom_x, zoom_y = zoom_x / how, zoom_y / how
        if off_x is not None:
            off_x *= how
        if off_y is not None:
            off_y *= how
    painter.save()
    painter.setOpacity(min(1, alpha))
    painter.setCompositionMode(PLUS if blend == 1 else DIFFERENCE if blend == 2 else SOURCE_OVER)
    painter.translate(x, y)
    if angle % 360:
        painter.rotate(-angle)                     # the turn is outside the mirror and the zoom, as RGSS has it
    if mirror:
        painter.scale(-1, 1)
    painter.scale(zoom_x, zoom_y)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, how != 0)
    painter.drawImage(QPointF(off_x if off_x is not None else -pic.width / 2,
                              off_y if off_y is not None else -pic.height / 2), pic.image)
    painter.restore()


def solid_of(color, alpha=255):
    return QColor(color[0], color[1], color[2], alpha)
