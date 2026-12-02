"""The engine's turn flow and its door: where a battle is in its turns, as data, and the one way
the engine tells what happened in it.

The rules are still where they were (``main/pokemon.py``, ``main/utils.py``, ``main/env.py``);
``engine/turn.py`` is the one place that says in which order they run, and ``engine/events.py``
the one place through which they report (``emit``).
"""
