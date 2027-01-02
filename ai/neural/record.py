"""Battles played for the record: what the neural players are trained and judged on.

A game is recorded as its trace (every action, in order) with the seed and the
teams.  The engine is deterministic, so the battle is replayed exactly whenever
needed (``ai.neural.env.replay_with``) and the features are made fresh when they
are trained on: a change to the encoder does not make old games useless.

With the action of a player goes what it thought of its choices, when it is a
strategy AI that tells: ``SmartAI`` and ``GeniusAI`` score every candidate of a
turn decision (``ai.last_report['options']``) and that is kept in ``options``.
For a lead, a replacement and a forced switch they only act; those decisions
have nothing but the action.

A record is plain data (JSON-safe), so it can be saved line by line and passed
between processes:

    sides      the specs of the two players, as ``ai.arena.load_player`` reads them
    seed       the seed of the engine's randomness
    teams      the two teams: preset ids or team sheets
    winner     0, 1, or None (a crash, an abort, a timeout)
    outcome    'decided' | 'timeout' | 'crash' | 'aborted' | 'setup-error'
    error      the last line of the traceback of an engine crash
    illegal    actions outside the mask the environment had to replace: 0 unless
               its mask and the engine's disagree, which would be a bug here
    trace      the actions, as ``trace_to_json`` writes them
    labels     for each side, one ``[kind, action, options, value]`` per decision,
               in order.  ``kind`` is 0 lead, 1 turn, 2 replacement, 3 forced switch.
               ``options`` is ``[[action id, score], ...]``, best first, or None;
               ``value`` is what the AI expected from the action it took.
    think      seconds of thinking per side;  calls: decisions per side
    ai_errors  decisions of a strategy AI that fell back to its simple heuristic
    mapping    the version of the encoder's mapping (``ai.neural.encode.MAPPING``) when the game was played:
               what a neural seat read of the observation.  A record older than the mapping has none (0).

The features are made when the game is trained on, by the encoder of that moment, whatever ``mapping``
says: a corpus is never stale because the mapping changed.  ``mapping`` tells how the seats that played
read the observation, and the checkpoint keeps the mapping it was trained under (``train.py``).

The scores are in "fraction of a Pokemon": what the AI expects to be ahead by
after the turn, positive or negative (``ai/smart_ai/evaluate.state_value``).
"""
import array
import json
import random
import time

from ai.neural.encode import MAPPING
from ai.neural.env import (IN_TURN, LEAD, REPLACE, TURN, Aborted, BattleEnv, action_id, builtin_action,
                        builtin_in_turn, replay_with)

KIND_CODE = {LEAD: 0, TURN: 1, REPLACE: 2, IN_TURN: 3}
CODE_KIND = dict((code, kind) for kind, code in KIND_CODE.items())
SWITCH = 12


# ---------------------------------------------------------------- the players
def build_seat(spec, seed, samples=None):
    """A ``Player`` for a spec: what ``ai.arena.load_player`` reads, ``net:<checkpoint>`` for a neural player
    (``ai.neural.player.NetPlayer``), ``shadow:<checkpoint>`` for a neural player with the strategy AI
    watching it (``ai.neural.shadow``), or ``search:<policy>[+<value>]`` for a neural player that looks one
    turn ahead (``ai.neural.search``), or ``qsearch:<policy>[+<value>]`` for the same search with the
    selective second layer (``ai.neural.search2``, the explicitly opted-in high-strength preset)."""
    if spec.startswith('qsearch:'):
        from ai.neural.search2 import TwoPlySearchPlayer
        return TwoPlySearchPlayer.load(spec[len('qsearch:'):], seed)
    if spec.startswith('search:'):
        from ai.neural.search import SearchPlayer
        return SearchPlayer.load(spec[len('search:'):], seed)
    if spec.startswith('net:'):
        from ai.neural.player import NetPlayer
        return NetPlayer.load(spec[len('net:'):], seed)
    if spec.startswith('shadow:'):
        from ai.neural.shadow import ShadowedPlayer
        return ShadowedPlayer.load(spec[len('shadow:'):], seed, samples)
    from ai.arena import load_player
    return load_player(spec, seed, samples=samples)


# ---------------------------------------------------------------- what the players thought
def action_of_label(label, player, taken=()):
    """The 0..17 id that the label of a strategy AI's option names, or None.

    The labels are the name of a move, ``'Mega '`` or ``'Z '`` before one, or
    ``'switch <Pokemon>'``.  Two Pokemon of one team may share a name: the
    options are taken best first, and the switches the AI lists by team slot,
    so a second ``'switch X'`` is the next one of that name (``taken``: the
    ones already given out).
    """
    names = [move['name'] for move in player.get_pivot().move_infos]
    if label in names:                                   # among them moves called 'Mega Punch' ...
        return names.index(label)
    for prefix, base in (('Mega ', 4), ('Z ', 8)):
        if label.startswith(prefix) and label[len(prefix):] in names:
            return base + names.index(label[len(prefix):])
    if label.startswith('switch '):
        target = label[len('switch '):]
        for slot, pkm in enumerate(player.pkms):
            if slot != player.pivot and player.alive[slot] and pkm.name == target and SWITCH + slot not in taken:
                return SWITCH + slot
    return None


def scored_actions(report, player):
    """``[(action id, score)]`` of the turn decision a strategy AI just made, best first; or None.

    The AI leaves the report of an earlier decision in place when it had
    nothing to choose (Struggle) or fell back to its heuristic.  Such an old
    one is told by its id: ``player.rl_report_id`` is the id of the report
    taken at the decision before.
    """
    if report is None or id(report) == getattr(player, 'rl_report_id', None):
        return None
    player.rl_report_id = id(report)
    out = []
    for score, label in report['options']:
        aid = action_of_label(label, player, [a for a, _ in out])
        if aid is not None:
            out.append((aid, score))
    return out or None


def thought_of(player, kind):
    """``(options, value)`` for the record of the decision ``kind`` the player just made.

    A strategy AI rates the candidates of a turn decision and estimates what
    the one it took leads to; anything else, or a decision it did not really
    make (Struggle, its heuristic after an error), gives ``(None, None)``.
    """
    if kind != TURN or getattr(player, 'ai', None) is None:
        return None, None
    try:
        report = player.ai.last_report
        options = scored_actions(report, player)
        value = float(report['value']) if options else None
    except Exception:                       # a report of another shape: the action is still worth keeping
        return None, None
    return ([[aid, score] for aid, score in options] if options else None), value


# ---------------------------------------------------------------- the trace as data
def trace_to_json(trace):
    """A ``BattleEnv.trace`` as lists: ``[kind, action of player 0, action of player 1]`` with -1
    for a player not acting, and ``[3, pid, action]`` for a switch forced inside a turn."""
    out = []
    for entry in trace:
        if entry[0] == IN_TURN:
            out.append([KIND_CODE[IN_TURN], entry[1], entry[2]])
        else:
            acts = entry[1]
            out.append([KIND_CODE[entry[0]], acts.get(0, -1), acts.get(1, -1)])
    return out


def trace_from_json(data):
    """``trace_to_json`` back to what ``BattleEnv.replay`` and ``replay_with`` read."""
    out = []
    for code, a, b in data:
        if code == KIND_CODE[IN_TURN]:
            out.append((IN_TURN, a, b))
        else:
            acts = dict((pid, aid) for pid, aid in ((0, a), (1, b)) if aid >= 0)
            out.append((CODE_KIND[code], acts))
    return out


def replay_labels(record, visit):
    """Replay a recorded game, handing ``visit(env, pid, kind, label)`` every decision with its label.

    ``label`` is the record's ``[kind, action, options]`` of that decision; the
    visit happens right before the action is taken, so ``env.state(pid)`` is
    what the player saw.  A label that does not fit the trace, or one left
    over, raises ``ValueError``.  Returns the replayed ``BattleEnv``.
    """
    left = [iter(record['labels'][pid]) for pid in (0, 1)]

    def see(env, pid, in_turn, action):
        kind = IN_TURN if in_turn else env.kind
        label = next(left[pid], None)
        if label is None or label[0] != KIND_CODE[kind] or label[1] != action:
            raise ValueError('the labels of player %d do not fit the trace of the game' % pid)
        visit(env, pid, kind, label)

    env = replay_with(trace_from_json(record['trace']), record['teams'], see, record['seed'])
    if next(left[0], None) is not None or next(left[1], None) is not None:
        raise ValueError('the labels of the game go on after its trace ended')
    return env


# ---------------------------------------------------------------- one game
def _setup_error(job, exc):
    spec_a, spec_b, seed, team_a, team_b, _ = job
    return {'sides': [spec_a, spec_b], 'seed': seed, 'teams': [team_a, team_b], 'winner': None,
            'outcome': 'setup-error', 'error': '%s: %s' % (type(exc).__name__, exc), 'illegal': 0,
            'aborted_by': None, 'trace': [], 'labels': [[], []], 'think': [0.0, 0.0], 'calls': [0, 0],
            'ai_errors': [0, 0], 'rounds': 0}


def load_records(*paths):
    """The records saved in the files (JSON lines, as ``ai.neural.collect --save`` writes them), each file's
    by the number its games were saved with (0, 1, 2, ...), whatever order the games finished in.

    A line cut short is left out.  A record of an older form (a label of three
    fields) is brought up to date: its expected value is "not given".

    While a file is read nothing is kept for a line but its record: the number of
    the line is kept as a C integer.  A Python object held for every line -- that
    number as an int, a tuple of it and the record -- leaves a free slot a line
    among the records once it is let go of, and a small object made while the
    records are held (a training makes one a game when it opens a replay store)
    takes one of those slots and keeps the allocator from giving back the
    megabyte it lies in: with the 204,700 games of a big file, 19.7 GB of them
    then stayed after they were let go of; with no slot left, 0.57 GB (2026-12-10).
    """
    records = []
    for path in paths:
        saved, numbers = [], array.array('q')
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                try:
                    number, record = json.loads(line)
                except ValueError:
                    continue
                for side in record.get('labels', []):
                    for label in side:
                        if len(label) == 3:
                            label.append(None)
                saved.append(record)
                numbers.append(number)
        records += [saved[i] for i in sorted(range(len(saved)), key=numbers.__getitem__)]
    return records


def play_game(job, strict=False, max_rounds=300):
    """One battle through ``BattleEnv``: a record as the module tells.

    ``job`` is an arena job, ``(spec_a, spec_b, seed, team_a, team_b, samples)``.
    An engine exception ends the game as ``outcome = 'crash'`` with the last
    line of its traceback in ``error`` (with ``strict`` it is raised instead).
    """
    spec_a, spec_b, seed, team_a, team_b, samples = job
    if not all(isinstance(team, (int, str)) for team in (team_a, team_b)):
        raise ValueError('teams of a recorded game are preset ids or team sheets')
    random.seed(seed)                        # the built-in players draw from the module's generator
    try:
        seats = [build_seat(spec_a, seed, samples), build_seat(spec_b, seed + 1, samples)]
    except Exception as exc:                 # an unparsable preset team, an unknown spec ...
        return _setup_error(job, exc)
    env = BattleEnv(seats, max_rounds, strict=strict).reset([team_a, team_b], seed)
    labels, think, calls = [[], []], [0.0, 0.0], [0, 0]

    def ask(pid, kind, forced=False):
        """What player ``pid`` does now; the time it took and what it thought are noted."""
        player = seats[pid]
        start = time.perf_counter()
        try:
            action = builtin_in_turn(env, pid) if forced else builtin_action(env, player)
        finally:
            think[pid] += time.perf_counter() - start
            calls[pid] += 1
        options, value = thought_of(player, kind)
        aid = action_id(action, player) if action is not None else -1
        return action, [KIND_CODE[kind], aid, options, value]

    while not env.done:
        actions, turn_labels, in_turn_labels = {}, {}, []
        trace_start = len(env.trace)
        try:
            for pid in env.to_act:
                action, label = ask(pid, env.kind)
                actions[pid] = action
                turn_labels[pid] = label
        except Aborted as exc:               # it handed in an action the engine rejects
            env.abort(exc.pid)
            break

        def on_in_turn(e, pid):
            action, label = ask(pid, IN_TURN, forced=True)
            in_turn_labels.append((pid, label))
            return action

        env.step(actions, in_turn=on_in_turn)
        # Commit only the labels whose actions actually entered env.trace (pending issue 80:
        # an aborted game's rejected or unexecuted decision never reaches trace, so appending
        # before step made labels_line_up report false mismatches on aborted records).
        in_turn_iter = iter(in_turn_labels)
        for entry in env.trace[trace_start:]:
            if entry[0] == IN_TURN:
                t_pid = entry[1]
                for l_pid, label in in_turn_iter:
                    if l_pid == t_pid:
                        labels[l_pid].append(label)
                        break
            else:
                acts = entry[1]
                for pid in (0, 1):
                    if acts.get(pid, -1) >= 0 and pid in turn_labels:
                        labels[pid].append(turn_labels[pid])
    return {
        'sides': [spec_a, spec_b], 'seed': seed, 'teams': [team_a, team_b],
        'winner': env.winner, 'outcome': env.outcome, 'aborted_by': env.aborted_by,
        'error': env.error.strip().splitlines()[-1] if env.error else None,
        'illegal': env.illegal, 'rounds': env.round,
        'trace': trace_to_json(env.trace), 'labels': labels,
        'think': think, 'calls': calls,
        'ai_errors': [getattr(getattr(player, 'ai', None), 'errors', 0) for player in seats],
        'mapping': MAPPING,
    }


def play_quietly(job, **kwargs):
    """``play_game`` with what the engine prints thrown away."""
    import contextlib
    import os
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return play_game(job, **kwargs)
