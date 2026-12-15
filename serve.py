"""Where the server is started.

``python serve.py`` serves the web client: the lobby, battles against the computer and replays,
in a browser.  With ``--online`` the game server runs in the same process, so that the pages and
the desktop clients (``python run.py``) meet in online play; it needs Redis.  The ports and the
other options are those of ``app/web_server.py`` (``python serve.py --help``).

The entry itself lives in ``app/serve.py`` (refactor stage 6d, 2026-12-15): this root script is
the thin launcher ``python serve.py``.
"""
import sys

from app.web_server import main

if __name__ == '__main__':
    sys.exit(main())
