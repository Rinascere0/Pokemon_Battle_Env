"""The engine's turn flow and its door: where a battle is in its turns, as data, and the one way
the engine tells what happened in it.

The rules are in this package too since stage 6a (``engine/pokemon.py``, ``engine/utils.py``,
``engine/env.py``; they were ``main/pokemon.py``, ``main/utils.py`` and ``main/env.py``);
``engine/turn.py`` is the one place that says in which order they run, and ``engine/events.py``
the one place through which they report (``emit``).
"""
