# -*- coding: utf-8 -*-
"""The games the lobby lists besides the battle: each is a row of the navigation and a page of the main area.

A game is a ``Game``: what to call its row and its page, whether it is here at all, and how its page is made and
closed.  The battle itself is not one -- it is built into this repository -- so nothing of the battle changes for
them; the lobby only has to know that a row may be a game's (``LobbyWindow.games``, docs/LOBBY.md section 3).

PokeNexus (超融合战棋) is its own repository, mounted as a submodule at ``games/pokenexus``.  Three rules keep it
that way:

* **This repository imports the game, never the other way round.**  The game does not know it is in the lobby.
  What it needs from here goes in as arguments: where the assets repository is (the one the battle window reads
  its sprites from -- the game keeps no Pokémon pictures of its own), where it keeps its saves and replays
  (``saves/pokenexus`` of this repository, which git ignores), and ``embedded=True``: it styles its own window and
  leaves the application alone.
* **It is imported when its row is clicked, not before**, and by name: the submodule's root has ``tests`` and
  ``tools`` directories named as this repository's, so it is never put on ``sys.path``.
* **Its tests are its own**, in its own repository, and run in their own process from its directory::

      python -m unittest discover -s games/pokenexus/tests -t games/pokenexus

Where the submodule is not checked out the lobby has no row for it and the status bar says how to get it.
"""
import importlib
import importlib.util
import os
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QScrollArea

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


class Game(object):
    """A game of the lobby that is not the battle.

    ``page`` is the page of the main area it is on (``LobbyWindow.show_page``); ``name`` is its row and the title
    of its page, ``caption`` the small caption after it; ``icon`` is what ``setup_theme.draw_icon`` draws on the row
    and on the icon bar.  ``checked_out()`` says whether the game is here at all: when it is not, the lobby makes
    no row and shows ``missing`` in the status bar instead.  ``open(parent, leave)`` makes its page -- a scroll
    area with the game in it, as the battle window is on its page -- and is given in ``leave`` what to call when
    the player says he is done with the game (its own "back to the lobby" button).  ``close(page)`` ends what is
    on the page when the lobby closes.
    """

    def __init__(self, page, name, caption, icon, checked_out, open, missing='', close=None):
        self.page, self.name, self.caption, self.icon = page, name, caption, icon
        self.checked_out, self.open, self.missing, self.close = checked_out, open, missing, close


# ---- PokeNexus ------------------------------------------------------------------------------

#: The submodule: the game's repository, with its package ``nexus`` at its root
POKENEXUS_ROOT = os.path.join(ROOT, 'games', 'pokenexus')
#: What the game writes between runs: saves, replays and its settings, under one directory of this repository
POKENEXUS_DATA = os.path.join(ROOT, 'saves', 'pokenexus')

_package = None                                  # the game's package once it is loaded


def _pokenexus_checked_out() -> bool:
    return os.path.isfile(os.path.join(POKENEXUS_ROOT, 'nexus', '__init__.py'))


def _load_pokenexus():
    """The game's package ``nexus``, or ``None`` when the submodule is not checked out.  It is loaded by name from
    the submodule and once per process (``sys.modules['nexus']``): the game imports itself absolutely."""
    global _package
    if _package is not None:
        return _package
    if not _pokenexus_checked_out():
        return None
    folder = os.path.join(POKENEXUS_ROOT, 'nexus')
    spec = importlib.util.spec_from_file_location('nexus', os.path.join(folder, '__init__.py'),
                                                  submodule_search_locations=[folder])
    package = importlib.util.module_from_spec(spec)
    sys.modules['nexus'] = package
    try:
        spec.loader.exec_module(package)
    except BaseException:
        del sys.modules['nexus']                  # a half-loaded package must not be answered the next time
        raise
    _package = package
    return package


def _open_pokenexus(parent, leave) -> QScrollArea:
    """The game's page: its window in a scroll area, as the battle window is on its page (the game takes its own
    least size, 1130 × 700, and the page scrolls where the main area is smaller).  The game is loaded here, the
    first time only, and its "返回大厅" calls ``leave``."""
    if _load_pokenexus() is None:
        raise RuntimeError('PokeNexus is not checked out: git submodule update --init games/pokenexus')
    from main import team_art
    # The package's own name is now in ``sys.modules``, so the game's modules are imported by their absolute
    # names, as they import one another (the package does not import its subpackages itself)
    main_window = importlib.import_module('nexus.presentation.main_window')
    registry = importlib.import_module('nexus.core.data.registry')
    window = main_window.MainWindow(registry.DataRegistry.load(), data_root=POKENEXUS_DATA, embedded=True,
                                    assets=team_art.ASSETS_DIR)
    window.leave.connect(leave)
    page = QScrollArea(parent)
    page.setObjectName('GamePage')
    page.setWidgetResizable(True)
    page.setFrameShape(QFrame.NoFrame)
    page.setFocusPolicy(Qt.NoFocus)               # Tab goes on to the game's controls, not to what scrolls them
    page.setWidget(window)
    page.game_window = window                     # what ``_close_pokenexus`` ends
    return page


def _close_pokenexus(page) -> None:
    """The lobby closes: the game's own shutdown -- a game in progress is saved first, nothing is asked."""
    page.game_window.shutdown()


POKENEXUS = Game('nexus', '超融合战棋', 'POKÉNEXUS', 'board', _pokenexus_checked_out, _open_pokenexus,
                 '缺少超融合战棋（games/pokenexus）：git submodule update --init games/pokenexus', _close_pokenexus)

#: The games the lobby lists, in the order of their rows (after 对战中心)
GAMES = (POKENEXUS,)
