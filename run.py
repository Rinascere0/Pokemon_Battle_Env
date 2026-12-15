"""Where the game is started.

Without arguments the lobby opens (``ui/lobby.py``): a battle against the computer, and the
replay, are started from it.  ``--menu`` keeps the menu in the terminal, as before the lobby:
0 AI vs AI (on the terminal), 1 PVE, 2 PVP online, 3 Replay (playback only).

The entry itself lives in ``app/run.py`` (refactor stage 6d, 2026-12-15): this root script is
the thin launcher ``python run.py``.  Nothing else is re-exported here: what the entry looks
up (``run_client_lobby``, ``runners``) lives in ``app.run`` and is reached there.
"""
import sys

from app.run import main

if __name__ == '__main__':
    sys.exit(main())
