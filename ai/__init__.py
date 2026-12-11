"""The computer opponents of Pokemon_Battle_Env that decide by calculation, and what goes with them.

``smart_ai``    the strategy AI behind ``SmartPlayer``: replays every candidate turn on a copy
``genius_ai``   the reading AI behind ``GeniusPlayer``: the strategy AI plus a model of the foe
``neural``      the player that learns: training environment, observation encoder, network
``arena``      headless benchmark, one player against another (``python ai/arena.py``)
``league``     the characters of the reading AI and other players against each other
``gallery``    the archived networks of the submodule ``models/`` (Rinascere0/PBE_models) by name

Importing ``ai`` imports none of them: ``main`` and ``lib`` import parts of it while they load.
``README.md`` says what goes where, ``docs/ai/`` how each of them works and how to use it.
"""
