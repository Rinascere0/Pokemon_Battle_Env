"""The teacher asked again: how much its labels are worth.

``SmartAI`` scores the candidates of a turn by simulating it ``samples`` times over a quasi-random sequence
(``ai.smart_ai.sim.SeqRandom``: stratified over the samples, each draw advancing by the golden ratio), and
picks at random among the candidates within ``TIE_EPS`` of the best.  The same position, the same budget and
the same sequence give the same scores.  So asking the teacher again means asking with another sequence --
the rule's own sequence shifted by another random amount, which is an independent draw of the same rule --
or with a larger budget.  What the scores do then is the noise of a label: a network taught to come within
0.1 of the best candidate is taught a difference only as real as that.

``labelled_game`` plays one game of two strategy AIs at a fixed budget (no cap by the clock) and records it
as ``ai.neural.record.play_game`` does; at some of the turn decisions (``rate`` of them, drawn with ``draw``)
the teacher's answer is kept next to the answers of copies of the same teacher, taken before it answered
(each copy keeps the teacher's memory of the battle, so it is the same teacher in the same position):

* once with the sequence unshifted and the budget of the game: it must answer exactly the same -- a check
  that nothing else moves;
* ``repeats`` times with the sequence shifted at random, at the budget of the game;
* once for every budget in ``again``, with the sequence unshifted.

The copies are thrown away: the game is the teacher's own, and its memory is what one game makes of it.
"""
import contextlib
import copy
import os
import random
import time

from ai.neural.encode import MAPPING
from ai.neural.env import Aborted, IN_TURN, TURN, BattleEnv, action_id, builtin_action, builtin_in_turn
from ai.neural.record import KIND_CODE, action_of_label, build_seat, thought_of, trace_to_json


def options_of(report, player):
    """``[[action id, score], ...]`` of a report of a strategy AI, best first (as records keep them); ``None``
    without candidates.  Unlike ``ai.neural.record.scored_actions`` it tells the player nothing: the report
    of a copy is not the report of the player's next decision."""
    out = []
    for score, label in report['options']:
        aid = action_of_label(label, player, [a for a, _ in out])
        if aid is not None:
            out.append([aid, score])
    return out or None


def answer_of(report, player):
    """What a report of a strategy AI tells: the candidates with their scores, the value of the one it took,
    and its budget."""
    if not report:
        return {}
    out = dict((key, report.get(key)) for key in ('value', 'samples', 'sims', 'time'))
    out['options'] = options_of(report, player)
    return out


@contextlib.contextmanager
def shifted(by):
    """While it holds, every simulation of a strategy AI in this process draws from the rule's sequence
    shifted by ``by`` (0..1)."""
    import ai.smart_ai.brain as brain
    real = brain.SeqRandom

    class Shifted(real):
        def __init__(self, base):
            real.__init__(self, (base + by) % 1.0)

    brain.SeqRandom = Shifted
    try:
        yield
    finally:
        brain.SeqRandom = real


def answers_again(player, copies, samples, again, chooser):
    """``copies`` of the teacher of ``player``, taken before it answered, answer the position ``player`` faces.
    the first with the sequence unshifted and the budget of the game, then ``repeats - 1`` with the sequence
    shifted at random and that budget, then one for every budget in ``again`` (the sequence unshifted)."""
    from ai.smart_ai.sim import SIM_LOCK, Sandbox
    from engine.turn import side_of
    observation, answers = player.get_state(), []
    for k, clone in enumerate(copies):
        larger = len(copies) - len(again)            # the copies asked with another budget come last
        clone.samples = again[k - larger] if k >= larger else samples
        answer = {'samples': clone.samples, 'shift': 0.0 if k == 0 or k >= larger else chooser.random()}
        started = time.perf_counter()
        try:
            with shifted(answer['shift']):
                with SIM_LOCK, Sandbox() as sandbox:
                    clone.sandbox = sandbox
                    clone._choose(side_of(player), observation, sandbox)
            answer.update(answer_of(clone.last_report, player))
        except Exception as exc:                      # as ``decide_action`` does: the answer is a failure
            answer['error'] = type(exc).__name__
        answer['seconds'] = time.perf_counter() - started
        answers.append(answer)
    return answers


def labelled_game(job):
    """One game as ``ai.neural.record.play_game`` records it, with ``again``: for the turn decisions that were
    asked again, the teacher's answer and those of its copies.  ``job`` is an arena job followed by
    ``(samples, rate, repeats, again, draw)``: the simulation samples of the strategy AIs, the share of the
    turn decisions asked again, how many copies answer at the budget of the game (the first with the sequence
    unshifted: the check; the others shifted at random), the further budgets asked (a tuple), and the seed of
    the draws."""
    spec_a, spec_b, seed, team_a, team_b, _ = job[:6]
    samples, rate, repeats, again, draw = job[6:]
    random.seed(seed)                        # the built-in players draw from the module's generator
    seats = [build_seat(spec_a, seed, samples), build_seat(spec_b, seed + 1, samples)]
    for seat in seats:
        if getattr(seat, 'ai', None) is not None:
            seat.ai.time_budget = float('inf')        # the budget is the samples, never the clock
    env = BattleEnv(seats, 300).reset([team_a, team_b], seed)
    labels, think, calls, notes = [[], []], [0.0, 0.0], [0, 0], []
    chooser = random.Random(draw)

    def ask(pid, kind, forced=False):
        player = seats[pid]
        ai = getattr(player, 'ai', None)
        copies = []
        if kind == TURN and not forced and ai is not None and chooser.random() < rate:
            copies = [copy.deepcopy(ai) for _ in range(repeats + len(again))]
        started = time.perf_counter()
        try:
            action = builtin_in_turn(env, pid) if forced else builtin_action(env, player)
        finally:
            think[pid] += time.perf_counter() - started          # the teacher's own time: the asking again is left out
            calls[pid] += 1
        options, value = thought_of(player, kind)
        labels[pid].append([KIND_CODE[kind], action_id(action, player), options, value])
        if copies and options:
            notes.append(dict(pid=pid, index=len(labels[pid]) - 1, round=env.round, budget=samples,
                              main=answer_of(ai.last_report, player),
                              again=answers_again(player, copies, samples, again, chooser)))
        return action

    while not env.done:
        actions = {}
        try:
            for pid in env.to_act:
                actions[pid] = ask(pid, env.kind)
        except Aborted as exc:
            env.abort(exc.pid)
            break
        env.step(actions, in_turn=lambda e, pid: ask(pid, IN_TURN, forced=True))
    return {
        'sides': [spec_a, spec_b], 'seed': seed, 'teams': [team_a, team_b],
        'winner': env.winner, 'outcome': env.outcome, 'aborted_by': env.aborted_by,
        'error': env.error.strip().splitlines()[-1] if env.error else None,
        'illegal': env.illegal, 'rounds': env.round,
        'trace': trace_to_json(env.trace), 'labels': labels, 'think': think, 'calls': calls,
        'ai_errors': [getattr(getattr(player, 'ai', None), 'errors', 0) for player in seats],
        'samples': samples, 'mapping': MAPPING, 'again': notes,
    }


def labelled_quietly(job):
    """``labelled_game`` with what the engine prints thrown away."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return labelled_game(job)
