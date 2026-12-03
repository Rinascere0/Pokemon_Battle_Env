"""Seats for the fixed scenarios of the equivalence tool: a game that stops as none of the players of the repository
makes it stop, and the old AIs as they were when the scenarios were chosen.

A seat of the tool (``tools/equivalence.py``) is written as ``ai.arena.load_player`` reads it: a name such as
``AlphaPlayer``, or ``module:Class``.  The classes here are ``tests.equivalence_seats:NamesTheFaintedOne``,
``tests.equivalence_seats:AlphaAsItWas`` and ``tests.equivalence_seats:BetaAsItWas``.

A record must hold a game that stops as it ends, a game aborted by a seat among them.  No player of the
repository hands in an action the engine refuses any more: AlphaPlayer did until pending issue 83 was fixed
(it named the Pokemon that had fainted when nobody on its bench was a counter).  The scenario ``aborted`` of
``tests/equivalence_scenarios.json`` gives ``NamesTheFaintedOne`` to side 0.

The scenarios were chosen (2026-12-01) as games the old AIs played that day, by their presets, their seed and what
they show (both sides replacing, a replacement that faints on the entry hazards, Struggle, ...).  Since the main
batch of stage 3 of the architecture refactor AlphaPlayer and BetaPlayer rate a move through the engine's queries,
decide differently in about a tenth of the decision points, and those games took other paths that show other things.
So the scenarios give their Alpha and Beta seats ``AlphaAsItWas`` and ``BetaAsItWas``: the AIs of today run on the
scoring they had (``tests/old_ai_scoring.py``), and the games are the ones the scenarios were chosen for.
``tests/test_beats.py`` gives its whole games the same Alpha seat, for the same reason.
"""
import importlib.util
import os

from lib.const import ActionType, SwitchType
from main.player import AlphaPlayer, BetaPlayer
from tests import old_ai_scoring as old

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib')


def _as_it_was(name, scoring):
    """A copy of ``lib/<name>.py`` with globals of its own, in which the functions named in ``scoring`` are the old
    scoring: the policy of today run on the scoring of the way it was.  Nothing is shared with the module the other
    players use, so two such seats may decide at the same time, each in its thread of the threaded game."""
    spec = importlib.util.spec_from_file_location('tests._%s_as_it_was' % name, os.path.join(LIB, name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for function, was in scoring.items():
        setattr(module, function, was)
    return module


ALPHA = _as_it_was('tool', {'calc_dmg': old.calc_dmg, 'check_useful': old.check_useful})
BETA = _as_it_was('tool2', {'calc_stats': old.beta_calc_stats, 'calc_dmg': old.beta_calc_dmg,
                            'check_useful': old.check_useful})


class AlphaAsItWas(AlphaPlayer):
    """AlphaPlayer with the scoring it had before the main batch of stage 3."""

    def gen_action(self):
        return ALPHA.gen_action(self.game.get_state(self.pid))

    def gen_switch(self, switch_type):
        return ALPHA.gen_switch(self.game.get_state(self.pid), switch_type)


class BetaAsItWas(BetaPlayer):
    """BetaPlayer with the scoring it had before the main batch of stage 3."""

    def gen_action(self):
        return BETA.gen_action(self.game.get_state(self.pid))

    def gen_switch(self, switch_type):
        return BETA.gen_switch(self.game.get_state(self.pid), switch_type)


class NamesTheFaintedOne(AlphaAsItWas):
    """An Alpha seat that, the first time it is asked for a replacement (a Pokemon of its side fainted), names
    the Pokemon on its field: the engine refuses it and the game ends as aborted by its side, in every driver,
    as it does when a real seat hands in what the engine does not take.  It plays the rest as AlphaPlayer does."""

    def __init__(self):
        AlphaAsItWas.__init__(self)
        self.replacements = 0

    def gen_switch(self, switch_type):
        # the lead is asked for in the same way, with no Pokemon on the field yet
        if switch_type == SwitchType.End_turn and self.pivot >= 0:
            self.replacements += 1
            if self.replacements == 1:
                return {'type': ActionType.Switch, 'item': self.pivot}
        return AlphaAsItWas.gen_switch(self, switch_type)
