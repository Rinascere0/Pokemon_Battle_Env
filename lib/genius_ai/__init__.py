"""Strategy AI that predicts its opponent ("reading"): used by ``main.player.GeniusPlayer``.

* :mod:`lib.genius_ai.belief` predicts the foe's reply from the simulated
  payoff matrix and learns what kind of opponent it faces.
* :mod:`lib.genius_ai.brain` builds on :class:`lib.smart_ai.brain.SmartAI`:
  one reply column per possible switch-in, a second look at the turns that
  matter (what is the position worth once both sides moved again?) and the
  belief-based choice between the naive play and the read.
* :mod:`lib.genius_ai.temperament` is the character of a player: what it
  believes at the start, how fast it learns, how readily it reads, how
  unpredictable it keeps.  ``GeniusAI(style=...)`` picks one of its presets
  (``balanced`` is the default), keyword arguments replace single traits.
"""
from lib.genius_ai.brain import GeniusAI

__all__ = ['GeniusAI']
