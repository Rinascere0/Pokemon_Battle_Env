"""Smart battle AI for Pokemon_Battle_Env.

The AI plays through the normal ``Player`` interface (``main.player.SmartPlayer``)
and only uses the public observation of ``Game.get_state`` plus what it remembers
from earlier turns.

Modules
-------
``brain``      decision procedure (candidate actions -> simulated turns -> choice)
``sim``        engine-exact turn replay on cloned state with controlled randomness
``evaluate``   heuristic value of a battle state
``model``      observation -> internal battle model (foe estimates)
``knowledge``  static metagame priors for unrevealed information
"""
