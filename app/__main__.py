"""``python -m app``: the client entry — the same ``main`` as ``app/run.py`` and the root launcher
``run.py`` (the lobby without arguments, ``--menu`` for the terminal menu, ``--help`` for the usage).
The console entry ``pbe`` points here too."""
import sys

from app.run import main

if __name__ == '__main__':
    sys.exit(main())
