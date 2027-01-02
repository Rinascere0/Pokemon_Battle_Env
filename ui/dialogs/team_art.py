# -*- coding: utf-8 -*-
"""The art of the assets submodule as the setup dialog shows it: a Pokémon's front sprite
(the first frame of ``resource/assets/pkm/<name>.gif``) and its small icon (``icon.zip``, the
icons the battle window's switch slots use).  Nothing is written to disk: the icons are read
from the archive, not from the directory the battle window extracts them into."""
import os
import sys
import zipfile

from PyQt5.QtCore import QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap


from data.keys import icon_key



def _resource_dir():
    root = getattr(sys, '_MEIPASS', None)
    if root:
        return os.path.join(root, 'resource')
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'resource'))


ASSETS_DIR = os.path.join(_resource_dir(), 'assets')
SPRITE_DIR = os.path.join(ASSETS_DIR, 'pkm')
ICON_ZIP = os.path.join(ASSETS_DIR, 'icon.zip')

_sprites = None          # the file names under pkm/, listed once
_icon_zip = None         # the archive, opened once: None until the first icon is asked for
_cache = {}


def _sprite_file(name):
    """``name`` as the sprite files are called (``Landorus-Therian`` is ``landorus-therian.gif``)."""
    return str(name).replace(' ', '-').lower() + '.gif'


def _sprite_files():
    global _sprites
    if _sprites is None:
        try:
            _sprites = set(os.listdir(SPRITE_DIR))
        except OSError:                  # the submodule is not checked out
            _sprites = set()
    return _sprites


def sprite_path(name):
    """Where the sprite of ``name`` is, or ``None``; a form without a sprite of its own
    (Gastrodon-East) gets the one of its species -- one hyphen segment less at a time down
    to the species (Necrozma-Dawn-Wings: Necrozma-Dawn, then Necrozma)."""
    fname = _sprite_file(name)
    files = _sprite_files()
    stem = str(name)
    while fname not in files and '-' in stem:
        stem = stem.rsplit('-', 1)[0]
        fname = _sprite_file(stem)
    return os.path.join(SPRITE_DIR, fname) if fname in files else None


def sprite(name):
    """The front sprite of ``name``, a species or form as the engine names it, at its own
    size (the first frame of an animated sprite); ``None`` when the assets have none."""
    path = sprite_path(name)
    if path is None:
        return None
    pixmap = _cache.get(('sprite', path))
    if pixmap is None:
        pixmap = QPixmap(path)
        if pixmap.isNull():
            return None
        _cache[('sprite', path)] = pixmap
    return pixmap


def logical_size(pixmap):
    """A pixmap's size in pixels of the screen: one drawn at twice the size for crispness
    (``setup_theme.icon``) counts as its half."""
    ratio = pixmap.devicePixelRatioF() or 1.0
    return QSize(int(pixmap.width() / ratio), int(pixmap.height() / ratio))


def placeholder(size):
    """An empty ring the size of a sprite box, for a Pokémon the assets have no art for."""
    pixmap = _cache.get(('placeholder', size))
    if pixmap is None:
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.setDevicePixelRatio(2.0)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor('#5A6A85'), 1.4, Qt.DotLine))
        painter.drawEllipse(QRectF(6, 6, size - 12, size - 12))
        painter.end()
        _cache[('placeholder', size)] = pixmap
    return pixmap


def _icon_bytes(key):
    """The bytes of the icon ``key`` (``data.keys.icon_key`` of a name) in ``icon.zip``,
    or ``None``."""
    global _icon_zip
    try:
        if _icon_zip is None:
            _icon_zip = zipfile.ZipFile(ICON_ZIP) if os.path.isfile(ICON_ZIP) else False
        if not _icon_zip:
            return None
        return _icon_zip.read('icon/%s.png' % key)
    except (KeyError, OSError, zipfile.BadZipFile):
        return None


def mini_icon(name, mega=False):
    """The small icon of ``name`` as the assets have it (the mega icon with ``mega``), or
    ``None``.  Slightly larger than its own pixels it is not scaled smoothly: it is pixel art."""
    stem = str(name)
    key = icon_key(stem) + ('mega' if mega else '')
    pixmap = _cache.get(('icon', key))
    if pixmap is None:
        def _load(k):
            data = _icon_bytes(k)
            loaded = QPixmap()
            return loaded if data is not None and loaded.loadFromData(data) else None
        pixmap = _load(key)
        while pixmap is None and '-' in stem:
            # a form: its species' icon, one hyphen segment less at a time; an entry that is not
            # a picture (the assets once kept 404 pages in the zip) counts as missing too
            # (pending issues 98 and 100)
            stem = stem.rsplit('-', 1)[0]
            key = icon_key(stem) + ('mega' if mega else '')
            pixmap = _load(key)
        if pixmap is None:
            pixmap = False                              # remembered as missing
        _cache[('icon', key)] = pixmap
    return pixmap or None


def fitted(pixmap, width, height, smooth=True):
    """``pixmap`` scaled to fit a ``width`` × ``height`` box with its proportions kept, or
    ``None`` when there is no pixmap."""
    if pixmap is None:
        return None
    mode = Qt.SmoothTransformation if smooth else Qt.FastTransformation
    if pixmap.width() <= width and pixmap.height() <= height and not smooth:
        return pixmap                                    # shown at its own pixels
    return pixmap.scaled(width, height, Qt.KeepAspectRatio, mode)
