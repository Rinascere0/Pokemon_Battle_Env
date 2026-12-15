# -*- coding: utf-8 -*-
"""The games the lobby lists besides the battle: each is a row of the navigation and a page of the main area.

A game is a ``Game``: what to call its row and its page, whether it is here at all, and how its page is made and
closed.  The battle itself is not one -- it is built into this repository -- so nothing of the battle changes for
them; the lobby only has to know that a row may be a game's (``LobbyWindow.games``, docs/LOBBY.md section 3).

PokeShark is its own repository, mounted as a submodule at ``games/pokeshark``.  Three rules keep it that way:

* **This repository imports the game, never the other way round.**  The game does not know it is in the lobby.
  What it needs from here goes in as arguments: where it keeps what it writes between runs (``saves/pokeshark`` of
  this repository, which git ignores), and ``embedded=True``: it styles itself, leaves the application alone, and
  leaves the title of its page to the head of the page -- which the lobby takes away while a game is on, the page
  then taking the whole height of the main area (``Game.playing``; 2026-12-12).  The art of its theme -- its
  pictures and its font -- is
  the game's own, in its repository; the lobby's server gives it to the game's page in a browser by asking the
  game which files it has (``pokeshark_art``).
* **It is imported when its row is clicked, not before**, and by name: the submodule's root has ``tests`` and
  ``tools`` directories named as this repository's, so it is never put on ``sys.path``.
* **Its tests are its own**, in its own repository, and run in their own process from its directory::

      python -m unittest discover -s games/pokeshark/tests -t games/pokeshark

Where the submodule is not checked out -- or is checked out at a version that has no desktop page yet -- the lobby
has no row for it and the status bar says how to get it.

The lobby's page in a browser (``web/lobby.js``) lists the same games from what ``main/web_server.py`` tells it of
them (``Game.web``: whether the game's page for a browser is here).  The server needs no Qt, and this module needs
none either to be read: Qt is imported where a desktop page is made, not above (as ``main/client.py`` imports
``ui.lobby`` where the lobby is opened).
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys
import threading

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


class Game(object):
    """A game of the lobby that is not the battle.

    ``page`` is the page of the main area it is on (``LobbyWindow.show_page``); ``name`` is its row and the title
    of its page, ``caption`` the small caption after it; ``icon`` is what ``setup_theme.draw_icon`` draws on the row
    and on the icon bar.  ``checked_out()`` says whether the game is here at all: when it is not, the lobby makes
    no row and shows ``missing`` in the status bar instead.  ``open(parent, leave)`` makes its page -- a scroll
    area with the game in it, as the battle window is on its page -- and is given in ``leave`` what to call when
    the player says they are done with the game (its own "back to the lobby" button).  ``close(page)`` ends what is
    on the page when the lobby closes.  ``web()`` says whether the game's page for a browser is here (``None``: the
    game has none); the lobby's page in a browser is told of it by ``main/web_server.py``.  ``playing(opened)`` is
    what the page made says of a game being on it: a Qt signal that carries a bool, or ``None`` where nothing says
    (the game's page has no such signal at the version checked out).  While a game is on, the lobby's page has no
    head, as the battle's page has none (``LobbyWindow.show_page``; 2026-12-12, the user's sixth list, item 4).
    """

    def __init__(self, page, name, caption, icon, checked_out, open, missing='', close=None, web=None, playing=None):
        self.page, self.name, self.caption, self.icon = page, name, caption, icon
        self.checked_out, self.open, self.missing, self.close = checked_out, open, missing, close
        self.web, self.playing = web, playing


# ---- PokeShark -------------------------------------------------------------------------------

#: The submodule: the game's repository, with its package ``pokeshark`` at its root
POKESHARK_ROOT = os.path.join(ROOT, 'games', 'pokeshark')
#: What the game writes between runs: the records of the games that ended, under one directory of this repository
#: (of its root, so that ``main/web_server.py`` keeps them under the root it was given: a test's stay out of here)
POKESHARK_RECORDS = os.path.join('saves', 'pokeshark')
POKESHARK_DATA = os.path.join(ROOT, POKESHARK_RECORDS)
#: The page of the game in a browser: its files in the game's repository, ``main/web_server.py`` gives them under
#: ``/shark/`` and the lobby's page loads them when the game's row is first clicked (``web/lobby.js``)
POKESHARK_WEB = os.path.join(POKESHARK_ROOT, 'pokeshark', 'web')
POKESHARK_PAGE_FILES = ('shark.js', 'shark.css')
#: Under ``/shark/``: the art of the game's theme (its pictures and its font), asked for by the addresses its model
#: carries (``art/card/tao.png``); which files there are is the game's own to say (``pokeshark_art``)
POKESHARK_ART = 'art/'

_package = None                                  # the game's package once it is loaded
_loading = threading.Lock()                      # the server's threads may ask for it at the same time


def _pokeshark_checked_out() -> bool:
    """Whether the game's page is here: the submodule is checked out, and at a version that has the desktop page."""
    return os.path.isfile(os.path.join(POKESHARK_ROOT, 'pokeshark', 'ui', 'page.py'))


def _pokeshark_web_here() -> bool:
    """Whether the game's page for a browser is here: the submodule is checked out, and at a version that has it."""
    return (os.path.isfile(os.path.join(POKESHARK_ROOT, 'pokeshark', 'server.py'))
            and all(os.path.isfile(os.path.join(POKESHARK_WEB, name)) for name in POKESHARK_PAGE_FILES))


def _load_pokeshark():
    """The game's package ``pokeshark``, or ``None`` when the submodule is not checked out.  It is loaded by name from
    the submodule and once per process (``sys.modules['pokeshark']``): the game imports itself absolutely.  The
    desktop asks from one thread; the server's threads may ask at once, so loading is under a lock."""
    global _package
    with _loading:
        if _package is not None:
            return _package
        if not _pokeshark_checked_out():
            return None
        folder = os.path.join(POKESHARK_ROOT, 'pokeshark')
        spec = importlib.util.spec_from_file_location('pokeshark', os.path.join(folder, '__init__.py'),
                                                      submodule_search_locations=[folder])
        package = importlib.util.module_from_spec(spec)
        sys.modules['pokeshark'] = package
        try:
            spec.loader.exec_module(package)
        except BaseException:
            del sys.modules['pokeshark']              # a half-loaded package must not be answered the next time
            raise
        _package = package
        return package


def pokeshark_page():
    """The game's ``server`` module -- what handles the messages of its page in a browser (``SharkLink``) -- or
    ``None`` where the game's page for a browser is not here.  The package is loaded as the desktop page loads it."""
    if not _pokeshark_web_here() or _load_pokeshark() is None:
        return None
    return importlib.import_module('pokeshark.server')


def pokeshark_art(address):
    """A file of the theme's art of PokeShark that ``address`` names -- ``(path, kind)`` -- or ``None`` where the
    game's page for a browser is not here, is at a version without art, or its theme has no such file.  The game
    looks the address up among its own (``pokeshark.server.art_file``): a page cannot name any file but a picture
    or a font the theme has."""
    module = pokeshark_page()
    if module is None or not hasattr(module, 'art_file'):
        return None
    return module.art_file(address)


def sprite_dir():
    """Where this repository keeps the sprites of the Pokemon (``resource/assets/pkm``) -- for the page of PokeShark, whose
    heroes named after Pokemon have no portrait in the theme of that game and take the sprite of their namesake (2026-12-11,
    on the user's word: the pictures stay in the assets of this repository and never go into the game's).  None where the
    assets are not checked out: the page then draws those heroes without a portrait."""
    from ui.dialogs import team_art
    return team_art.SPRITE_DIR if os.path.isdir(team_art.SPRITE_DIR) else None


def _open_pokeshark(parent, leave):
    """The game's page: its page control in a scroll area, as the battle window is on its page (the game takes its
    own least size, 900 × 560, and the page scrolls where the main area is smaller).  The game is loaded here, the
    first time only, and its "返回大厅" calls ``leave``."""
    from PyQt5.QtCore import Qt                     # here and not above: the server reads this module without Qt
    from PyQt5.QtWidgets import QFrame, QScrollArea
    if _load_pokeshark() is None:
        raise RuntimeError('PokeShark is not checked out: git submodule update --init games/pokeshark')
    # The package's own name is now in ``sys.modules``, so the game's modules are imported by their absolute names
    shark = importlib.import_module('pokeshark.ui.page').SharkPage(parent, data_dir=POKESHARK_DATA, embedded=True,
                                                                sprites=sprite_dir())
    shark.leave.connect(leave)
    page = QScrollArea(parent)
    page.setObjectName('GamePage')
    page.setWidgetResizable(True)
    page.setFrameShape(QFrame.NoFrame)
    page.setFocusPolicy(Qt.NoFocus)               # Tab goes on to the game's controls, not to what scrolls them
    page.setWidget(shark)
    page.shark = shark                            # what ``_close_pokeshark`` ends
    return page


def _pokeshark_playing(page):
    """What the game's page says of a game being on it (``Game.playing``): the signal ``playing`` of the game's page
    -- it is given as the game is, and a page of a version without it says nothing (``None``)."""
    return getattr(page.shark, 'playing', None)


def _close_pokeshark(page) -> None:
    """The lobby closes: the game stops what answered by itself.  A game in progress is not kept, as the game's
    own window does not keep it; nothing is asked."""
    page.shark.shutdown()


POKESHARK = Game('pokeshark', 'PokeShark', 'CARD GAME', 'cards', _pokeshark_checked_out, _open_pokeshark,
                 '缺少 PokeShark（games/pokeshark）：git submodule update --init games/pokeshark', _close_pokeshark,
                 web=_pokeshark_web_here, playing=_pokeshark_playing)

#: The games the lobby lists, in the order of their rows (after 对战中心)
GAMES = (POKESHARK,)
