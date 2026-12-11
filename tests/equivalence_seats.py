"""Seats for the fixed scenarios of the equivalence tool: a game that stops as none of the players of the repository
makes it stop, and the old AIs as they were when the scenarios were chosen.

A seat of the tool (``tools/equivalence.py``) is written as ``ai.arena.load_player`` reads it: a name such as
``AlphaPlayer``, or ``module:Class``.  The classes here are ``tests.equivalence_seats:NamesTheFaintedOne``,
``tests.equivalence_seats:AlphaAsItWas`` and ``tests.equivalence_seats:BetaAsItWas``.

A record must hold a game that stops as it ends, a game aborted by a seat among them.  No player of the
repository hands in an action the engine refuses any more: AlphaPlayer did until pending issue 83 was fixed
(it named the Pokemon that had fainted when nobody on its bench was a counter).  The scenario ``aborted`` of
``tests/equivalence_scenarios.json`` gives ``NamesTheFaintedOne`` to side 0.

``Scripted`` (``tests.equivalence_seats:Scripted``) is the seat of the rule corpus of stage 5
(``tests/equivalence_rules.json.gz``): it plays what the script of its side says.  A step is a move's name, ``Z <move>``,
``Mega <move>`` or ``switch <place>``; a step that cannot be taken now stays in the script and the seat plays its
fallback, so a game never stops because of the seat.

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

from engine import actions
from lib.const import ActionType, SwitchType
from main.player import AlphaPlayer, BetaPlayer, RandomPlayer
from tests import old_ai_scoring as old

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib')


def _as_it_was(name, scoring):
    """A copy of ``lib/<name>.py`` with globals of its own, in which the functions named in ``scoring`` are the old
    scoring: the policy of today run on the scoring of the way it was.  Nothing is shared with the module the other
    players use, so two such seats may decide at the same time, each on the thread of its own session."""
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


SCRIPTED = 'tests.equivalence_seats:Scripted'


class Scripted(RandomPlayer):
    """A seat that plays what a script says: the rule corpus of stage 5 (``tests/equivalence_rules.json.gz``) gives
    each side a list of steps, taken in order at every ask for an action.

    A step is a move's name (used as it is), ``Z <move>`` or ``Mega <move>``, or ``switch <place>``.  A step that
    cannot be taken now (the move is not among the Pokemon's, it cannot be chosen now, the place is not one to
    switch to) is left in the script for a later ask and the seat plays its fallback: the first move it may
    choose (Struggle when there is none), and for a lead or a replacement the first living Pokemon on its bench.
    So a game never stops because of the seat, and what it shows is fixed by the script and the seed.
    ``tools/equivalence.py`` hands a job's script to the seat with ``take_script``.
    """

    def __init__(self):
        RandomPlayer.__init__(self)
        self.steps, self.at = [], 0

    def take_script(self, steps):
        self.steps, self.at = list(steps or []), 0

    def _taken(self, action, as_an_action_of_a_turn=False):
        """Whether the engine takes ``action`` now (asked as the seat's own checks ask, nothing said)."""
        try:
            if action['type'] == ActionType.Switch:
                actions.take_switch(self, dict(action), as_an_action_of_a_turn=as_an_action_of_a_turn)
            else:
                actions.take_move(self, dict(action))
        except actions.Refused:
            return False
        return True

    def _of_step(self, step):
        """The actions a step may be handed in as, best first; none when the step names a move the Pokemon lacks."""
        if step.startswith('switch '):
            return [{'type': ActionType.Switch, 'item': int(step[len('switch '):])}]
        kind = ActionType.Common
        for prefix, other in (('Z ', ActionType.Z_Move), ('Mega ', ActionType.Mega)):
            if step.startswith(prefix):
                kind, step = other, step[len(prefix):]
        names = [move['name'] for move in self.get_pivot().move_infos]
        return [{'type': kind, 'item': names.index(step)}] if step in names else []

    def gen_action(self):
        if self.at < len(self.steps):
            for action in self._of_step(self.steps[self.at]):
                if self._taken(action, as_an_action_of_a_turn=True):
                    self.at += 1
                    return action
        for slot in range(4):
            action = {'type': ActionType.Common, 'item': slot}
            if self._taken(action):
                return action
        return {'type': ActionType.Common, 'item': 0}

    def gen_switch(self, switch_type):
        if self.at < len(self.steps) and self.steps[self.at].startswith('switch '):
            for action in self._of_step(self.steps[self.at]):
                if self._taken(action):
                    self.at += 1
                    return action
        for place in range(6):
            action = {'type': ActionType.Switch, 'item': place}
            if self._taken(action):
                return action
        return {'type': ActionType.Switch, 'item': self.pivot}
