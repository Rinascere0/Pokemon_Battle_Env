"""A seat for the fixed scenarios of the equivalence tool that no player of the repository gives any more.

A seat of the tool (``tools/equivalence.py``) is written as ``ai.arena.load_player`` reads it: a name such as
``AlphaPlayer``, or ``module:Class``.  The class here is ``tests.equivalence_seats:NamesTheFaintedOne``.

A record must hold a game that stops as it ends, a game aborted by a seat among them.  No player of the
repository hands in an action the engine refuses any more: AlphaPlayer did until pending issue 83 was fixed
(it named the Pokemon that had fainted when nobody on its bench was a counter).  The scenario ``aborted`` of
``tests/equivalence_scenarios.json`` gives this seat to side 0.
"""
from lib.const import ActionType, SwitchType
from main.player import AlphaPlayer


class NamesTheFaintedOne(AlphaPlayer):
    """AlphaPlayer that, the first time it is asked for a replacement (a Pokemon of its side fainted), names
    the Pokemon on its field: the engine refuses it and the game ends as aborted by its side, in every driver,
    as it does when a real seat hands in what the engine does not take.  It plays the rest as AlphaPlayer does."""

    def __init__(self):
        AlphaPlayer.__init__(self)
        self.replacements = 0

    def gen_switch(self, switch_type):
        # the lead is asked for in the same way, with no Pokemon on the field yet
        if switch_type == SwitchType.End_turn and self.pivot >= 0:
            self.replacements += 1
            if self.replacements == 1:
                return {'type': ActionType.Switch, 'item': self.pivot}
        return AlphaPlayer.gen_switch(self, switch_type)
