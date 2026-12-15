"""A network at a seat with the strategy AI looking over its shoulder: what the aggregated states of
the learner need (training plan 7.4).

A network is taught on the states the *teacher* walks into.  Once it plays, it walks into states of
its own -- after its own mistakes -- and nobody has told it what the teacher thinks of those.
``ShadowedPlayer`` is a ``NetPlayer`` that never asks the strategy AI what to do: the network decides
every turn.  A ``SmartAI`` sits at the same seat and watches: it sees what the seat sees, keeps its
memory of the battle as it would if it were playing (after every turn it is told the move the network
made), and at every decision of the network it is asked -- a copy of it, so that nothing of the game
moves -- what it would have done there.  Its candidates with their scores, the value of its pick and
its pick are noted: a label of a state the network walked into.  Nothing in the game is any different
for them: with and without the teacher at the seat it is the same game, and asked over a recorded game
of the teacher, in which the network takes the teacher's own actions, it answers as the teacher did
(``tests/test_rl_shadow.py``).

    from ai.neural.shadow import shadowed_quietly
    record = shadowed_quietly(('shadow:<checkpoint>', 'SmartPlayer', seed, team_a, team_b, 8))

    record['labels'][pid]   what the network did (no options: it is not a strategy AI)
    record['shadow'][pid]   samples, errors, seconds and ``notes``: one [options, value, pick] for every
                            decision of that seat, in the order of its labels

``options`` is ``[[action id, score], ...]``, best first, on the turns the teacher scored, or None (a lead,
a replacement and a forced switch are only picked); ``pick`` is the action the teacher would have taken,
as an action id, or None when its query failed.  The scores are in "fraction of a Pokemon", as everywhere
(``ai.neural.record``).

A seat is written ``shadow:<checkpoint>`` where ``ai.neural.record`` reads ``net:<checkpoint>``.
"""
import contextlib
import copy
import random
import time


from engine.ids import ActionType, SwitchType

from ai.neural.encode import Memory
from ai.neural.env import SWITCH, action_id, engine_action
from ai.neural.player import NetPlayer
from ai.neural.record import action_of_label, play_game
from ai.smart_ai.brain import SmartAI, _Act
from ai.smart_ai.sim import SIM_LOCK, Sandbox
from engine.turn import side_of
from main.player import Player

PREFIX = 'shadow:'
_WATCH = None           # while shadowed_game runs: the ShadowedPlayers it made; nothing is kept otherwise


@contextlib.contextmanager
def untouched():
    """While it holds, the module's generator is put back as it was found: making a teacher and asking
    one move nothing of the game.  The engine's generator is the battle's own, and every strategy AI has
    one of its own; this is for whatever else may draw."""
    state = random.getstate()
    try:
        yield
    finally:
        random.setstate(state)


def _act_of(action, pivot):
    """The network's action as the strategy AI's own candidate.  What the teacher keeps of a turn it
    played (``SmartAI._remember``) reads of its candidate the move and whether it was a switch; the
    move is the one of the pivot, as ``SmartAI._my_actions`` names it."""
    if action >= SWITCH:
        return _Act(ActionType.Switch, -1, None, 0.0, action - SWITCH, '', 2)
    kind, slot = divmod(action, 4)
    move = pivot.move_infos[slot]
    return _Act((ActionType.Common, ActionType.Mega, ActionType.Z_Move)[kind], slot, move, 0.0, -1, move['name'],
                0 if move['category'] != 'Status' else 1, z_item=pivot.item)


def _options_of(report, player):
    """``[(action id, score)]`` of a report, best first (as records keep them).  Unlike
    ``ai.neural.record.scored_actions`` it tells the player nothing: the report is a copy's."""
    out = []
    for score, label in report['options']:
        aid = action_of_label(label, player, [a for a, _ in out])
        if aid is not None:
            out.append((aid, score))
    return out or None


class ShadowedPlayer(NetPlayer):
    """A ``NetPlayer`` with the strategy AI at its seat, watching.

    ``samples`` is the teacher's budget of simulations a decision, with no cap by the clock.  ``seed``
    is the seat's.  With ``policy`` (a callable giving the action id of every decision) no network is
    needed: a test replays the actions of a recorded game.
    """

    def __init__(self, checkpoint=None, seed=None, samples=None, policy=None):
        if policy is None:
            NetPlayer.__init__(self, checkpoint=checkpoint, seed=seed)
        else:
            Player.__init__(self)
            self.net, self.encoder, self.temperature, self.rng = None, None, 0.0, random.Random(seed)
            self.think, self.calls, self.memory, self.seen = 0.0, 0, Memory(0), (0, 0)
        with untouched():
            self.teacher = SmartAI(samples=samples, seed=seed)
        self.teacher.time_budget = float('inf')
        self.policy, self.notes, self.seconds = policy, [], 0.0
        if _WATCH is not None:
            _WATCH.append(self)

    @classmethod
    def load(cls, checkpoint, seed=None, samples=None):
        return cls(checkpoint=checkpoint, seed=seed, samples=samples)

    def load_team(self, team):
        NetPlayer.load_team(self, team)
        with untouched():
            self.teacher.on_team_loaded(self)
        self.notes = []

    def asked(self, obs, action, switch=False):
        """What the teacher would do here -- and the teacher goes on from this decision.

        Everything happens to a copy of the teacher, made before the decision as a strategy AI's own memory stands
        before a decision: the copy takes note of the turn that went by (``_calibrate``, ``_calibrate_speed``),
        scores the candidates, picks, and keeps what it would need next turn (``_remember``).  Then, on the turn
        decisions, it is told that it played ``action`` -- the network's -- and keeps that instead (``_remember``
        again, in the same sandbox).  The copy is kept as the teacher: its memory is the player's, move for move.
        Nothing of the game is touched: the copy works on copies (``side_of``, the sandbox).
        ``chose`` is False when there was nothing to choose (Struggle) or the query failed; a failed query is
        counted, as a strategy AI's own failure is, and has ``pick`` None.
        """
        self.seconds -= time.perf_counter()
        side, clone, report, result = side_of(self), None, None, None
        try:
            clone = copy.deepcopy(self.teacher)
            clone.last_report = None                   # a report left by an earlier decision is not this one's
            with SIM_LOCK, Sandbox() as sandbox:
                clone.sandbox = sandbox
                if switch:
                    result = clone._choose_switch(side, obs, sandbox)
                else:
                    result = clone._choose(side, obs, sandbox)
                report = clone.last_report
                if report is not None:
                    pid = obs['my_team']['pivot']
                    ctx = clone._new_context(side, obs)
                    clone._guard(clone._remember, ctx, side, obs, pid, _act_of(action, side.pkms[pid]),
                                ctx.foe[ctx.foe_pivot])
        except Exception as exc:                      # as ``decide_action`` does: the answer is a failure
            error = type(exc).__name__
        else:
            error = None
        finally:
            self.seconds += time.perf_counter()
        if clone is not None:
            self.teacher = clone
        if error is not None:
            self.teacher.errors += 1
        options = _options_of(report, self) if report else None
        return dict(options=[[aid, score] for aid, score in options] if options else None,
                    value=float(report['value']) if options else None, chose=report is not None, error=error,
                    pick=None if result is None else action_id(result, self))

    def gen_action(self):
        action = self.policy() if self.policy else self.decide()
        with untouched():
            answer = self.asked(self.get_state(), action)
        self.notes.append([answer['options'], answer['value'], answer['pick']])
        return engine_action(action)

    def gen_switch(self, switch_type):
        """The lead, the one after a faint, or one the engine forces inside a turn: the teacher rates no
        candidates there, it only picks."""
        action = self.policy() if self.policy else self.decide(in_turn=switch_type == SwitchType.In_turn)
        with untouched():
            answer = self.asked(self.get_state(), action, switch=True)
        self.notes.append([None, None, answer['pick']])
        return {'type': ActionType.Switch, 'item': action - SWITCH}


def shadowed_game(job):
    """``ai.neural.record.play_game`` with a seat ``shadow:<checkpoint>``: the record, with ``shadow`` -- what
    the teacher at every shadowed seat thought of the network's decisions.  One game at a time in a process."""
    global _WATCH
    if not any(isinstance(spec, str) and spec.startswith(PREFIX) for spec in job[:2]):
        raise ValueError('no seat of the game is %s<checkpoint>' % PREFIX)
    if _WATCH is not None:
        raise RuntimeError('a shadowed game is being played in this process already')
    _WATCH = []
    try:
        record = play_game(job)
        shadow = {}
        for player in _WATCH:
            labels = record['labels'][player.pid]
            if len(player.notes) != len(labels):
                raise RuntimeError('%d notes of the teacher for %d decisions of seat %d' % (len(player.notes), len(labels), player.pid))
            shadow[player.pid] = dict(samples=player.teacher.samples, errors=player.teacher.errors, seconds=round(player.seconds, 3),
                                      notes=player.notes)
    finally:
        _WATCH = None                         # what was made for this game is not kept beyond it
    if not shadow:
        raise RuntimeError('no ShadowedPlayer was made: play_game builds the seats with ai.neural.record.build_seat')
    record['shadow'] = shadow
    return record


def shadowed_quietly(job):
    """``shadowed_game`` with what the engine prints thrown away."""
    import os
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return shadowed_game(job)


def notes_of(record, pid=None):
    """``[(kind, action, options, value, pick)]`` of a shadowed seat: every decision of the network with what the
    teacher thought of it.  ``kind`` is 0 lead, 1 turn, 2 replacement, 3 forced switch; ``action`` is the network's.
    ``pid`` names the seat when both are shadowed."""
    shadow = record['shadow']
    if pid is None:
        if len(shadow) != 1:
            raise ValueError('two seats are shadowed: name one')
        pid = int(list(shadow)[0])
    notes = shadow[pid] if pid in shadow else shadow[str(pid)]
    return [(label[0], label[1], options, value, pick)
            for label, (options, value, pick) in zip(record['labels'][pid], notes['notes'])]
