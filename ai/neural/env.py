"""Synchronous battle environment for training and evaluating neural players.

``BattleEnv`` drives the real engine with the same calls as the session (``session/``),
but without threads and without the text log, and hands out what a learning
agent needs at every decision point: the public observation of
``Game.get_state``, the mask of the legal actions and, at the end, who won.
The arena plays on it too (``ai.arena.SyncGame``): with the text log, the teams
the seats deal themselves and the module's ``random``, which is what the arena
always had.

Action ids
----------
Eighteen discrete actions: 0-3 use move 0-3, 4-7 the same moves with a Mega
Evolution, 8-11 as a Z move, 12-17 switch to slot 0-5 of the team.  Every
decision point uses the same ids with another mask:

* the lead (both players at once): six switches;
* a turn (both players at once): the usable moves and the possible switches;
* the replacement after a faint (each player whose Pokemon fainted): switches.

A switch the engine forces *inside* a turn (U-turn, Volt Switch, Dragon Tail,
Eject Button, Emergency Exit ...) is different: the engine stops for it in the middle of the
turn (``engine.turn``: a request like the others, the engine's position kept as data), and in
the real game the player chooses after seeing what happened so far.  Such a switch is therefore
asked through a callback (``step(..., in_turn=...)``) that ``step`` answers the request with at
exactly that moment.

Events
------
After every ``step``, ``env.events`` holds the public events the engine logged
since the previous decision point (what ``BattleLog`` would print), each exactly
once, so that a player can remember what happened (``ai.neural.encode.Memory``).

Replaying
---------
A battle is reproduced exactly by its teams, its seed and its actions
(``replay``, ``replay_with``).  That holds whoever played it: the engine's
randomness is touched by nothing a player does, not even by the draws of a
built-in player asked for a switch inside a turn: its draws are its own (the module's
``random``).

Randomness and prints
---------------------
The engine draws from the generator of the battle's field (``Env.rng``) and
reports through its ``outlet``.  Every environment gives its battle a generator
of its own and silences it, and changes no module: nothing leaks into other users
of the engine in the same process, and two battles can run interleaved, or in two
threads, without touching each other.  An adapter that brings the shell and the
log of its battles itself, or puts the teams on the seats its own way, says so
(the arguments of the constructor and ``_deal``); ``ai.arena.SyncGame`` is the
one the arena plays on.  A game is reproduced exactly by its teams,
its seed and its actions (``trace`` / ``replay``).  The draws of a player (a
built-in AI asked for a switch inside a turn, ``in_turn``) are the player's own:
they come from the module's ``random`` and never from the battle's generator.

numpy
-----
Only the masks need it (``action_mask`` and what builds on them).  It is imported
when they are first asked for: a battle of built-in players, as the arena plays
it, costs no numpy.

Example
-------
    env = BattleEnv([EnvPlayer(), EnvPlayer()]).reset((3, 17), seed=1)
    while not env.done:
        actions = {pid: env.random_action(pid, rng) for pid in env.to_act}
        env.step(actions)
    env.winner, env.outcome          # 0 or 1, and 'decided' / 'timeout' / 'aborted' / 'crash'
"""
import itertools
import random
import traceback

import session.game as _game_mod
from engine.battle import Battle
from engine.project import Told
from engine.turn import IN_TURN, LEAD, REPLACE, TURN                # noqa: F401  (REPLACE: ai.neural hands it on)

from engine.ids import ActionType, SwitchType, logType

from session.game import Game
from ai.players import Player

N_ACTIONS = 18
MOVE, MEGA, Z_MOVE, SWITCH = 0, 4, 8, 12          # first id of each block
DECIDED, TIMEOUT, ABORTED, CRASH = 'decided', 'timeout', 'aborted', 'crash'

_MOVE_TYPES = (ActionType.Common, ActionType.Mega, ActionType.Z_Move)


class IllegalAction(Exception):
    """An action outside the mask (only raised when ``strict``; otherwise the first legal one is used)."""


class Aborted(Exception):
    """A built-in player handed in an action the engine refused.  The session stops there too."""

    def __init__(self, pid):
        Exception.__init__(self, 'player %d made an invalid move' % pid)
        self.pid = pid

    def __reduce__(self):
        return (type(self), (self.pid,))


def _noop(*args, **kwargs):
    return None


class EnvPlayer(Player):
    """A seat of ``BattleEnv`` for an outside agent: its actions are handed in through ``step``.

    Nothing here is ever asked directly; the env validates the actions it is given
    with the engine's own ``check_valid_action`` / ``check_valid_switch``.
    """

    def gen_action(self):
        raise RuntimeError('BattleEnv asks for actions through step()')

    def gen_switch(self, switch_type):
        raise RuntimeError('BattleEnv asks for switches through step() or the in_turn callback')


def since(log, position):
    """The events an ``EventLog`` got since ``position``, and the position they end at.

    ``position`` is ``(turns archived, index in the turn in progress)``.  A
    player that is asked for its decisions as the battle goes keeps such a
    position and so reads every public event exactly once.  ``BattleEnv.events``
    is not made so any more: the battle hands the environment what each of its
    steps told (``engine.battle.Battle``, through ``EventLog.position`` and
    ``EventLog.kept_since``).
    """
    archived, offset = position
    events = []
    if archived < len(log.turns):
        # a turn that was in progress got archived: its first ``offset`` events
        # were reported already, from where it lay while it was in progress
        events.extend(log.turns[archived][offset:])
        events.extend(event for turn in log.turns[archived + 1:] for event in turn)
        archived, offset = len(log.turns), 0
    events.extend(log.turn[offset:])
    return events, (archived, len(log.turn))


class EventLog:
    """What ``BattleLog`` is to the engine, without the text.

    The events are kept as ``(actor, event, target, val, type)`` tuples, one list per
    turn (``turn``: the turn being played, ``turns``: the turns before it); the loss is the
    last event kept, and nothing is kept once it was.  An event is not touched again once it
    is kept (a copy of the battle shares the events: ``engine.turn.TurnFlow.clone``).  The log
    changes nothing of the game:
    the two facts that used to be made in ``BattleLog.translate`` and were repeated here (an
    ability that is announced marks its Pokemon's ability as revealed; the first ``lose`` /
    ``surrender`` names the loser) are the engine's now (``engine/events.py``).  ``game`` is
    the shell the battle is played in: ``loser`` is read off its field.

    Like the battle log it keeps a ledger of what it was told (``announced``, an
    ``engine.project.Told``), made anew with the events: what a seat may be told of the other side
    is counted from it (``engine.project``).
    """
    latency = 0

    def __init__(self, game):
        self.game = game
        self.reset()

    @property
    def loser(self):
        """The name of the side that lost, ``None`` until one did (``Env.loser``)."""
        return self.game.env.loser

    def reset(self, players=()):
        self.turn = []           # events of the turn being played
        self.turns = []          # the lists of the turns before it
        self.loss_taken = False  # the loss is the last event kept: the loser is named on the field before it
                                  # arrives, so the log keeps the count itself
        self.announced = Told()      # what was told so far: nothing before the battle begins

    def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
        if self.loss_taken:
            return
        self.turn.append((actor, event, target, val, type))
        if event == 'lose' or event == 'surrender':
            self.loss_taken = True

    def position(self):
        """Where the log stands: ``(turns archived, events of the turn in progress)``, to hand to ``kept_since``
        afterwards.  A log that answers this and ``kept_since`` is one a ``Battle`` reads the events of its
        steps from (``engine/battle.py``); one that answers neither -- a log that makes text of the events, one
        that keeps nothing -- answers a battle no events."""
        return (len(self.turns), len(self.turn))

    def kept_since(self, position):
        """The events kept since ``position``, and the position they end at (``since``)."""
        return since(self, position)

    def step_print(self):
        self.turns.append(self.turn)
        self.turn = []


def action_id(action, player):
    """The 0..17 id of an engine action (as ``Player.gen_valid_action`` returns it)."""
    if action['type'] == ActionType.Switch:
        return SWITCH + action['item']
    pivot = player.get_pivot()
    move = action['item']
    slot = move if isinstance(move, int) else next(
        (i for i, m in enumerate(pivot.move_infos) if m is move), None)
    if slot is None:                               # a Z move, or Struggle: known by name only
        name = move.get('origin_name') or move['name']
        slot = next((i for i, m in enumerate(pivot.move_infos) if m['name'] == name), 0)
    return 4 * _MOVE_TYPES.index(action['type']) + slot


def engine_action(aid):
    """The engine action of an id, with the move still given by its number (the player validates it)."""
    if aid >= SWITCH:
        return {'type': ActionType.Switch, 'item': aid - SWITCH}
    return {'type': _MOVE_TYPES[aid // 4], 'item': aid % 4}


def _as_team(team, rng=None):
    """A team given as a preset id, a team sheet or a list of Pokemon.

    Built with ``rng``: the gender of a Pokemon the sheet does not give is drawn
    when it is built, and for this battle that is a draw of the battle.
    """
    if isinstance(team, int):

        from data.teams import read_team_by_id

        return read_team_by_id(team, rng=rng)
    if isinstance(team, str):

        from data.teams import parse_team_sheet

        return parse_team_sheet(team, rng=rng)
    return list(team)


def builtin_action(env, player):
    """What a built-in player (Random / Alpha / Smart / Genius) does at the current decision point.

    The player validates its own action; if the engine refuses it the game is
    aborted, exactly as the session stops.
    """
    if env.kind == TURN:
        action = player.gen_valid_action()
    else:
        action = player.gen_valid_switch(SwitchType.End_turn)
    if env.game.end or action is None:
        raise Aborted(player.pid)
    return action


def builtin_in_turn(env, pid):
    """``in_turn`` callback for a built-in player: its own choice of the replacement."""
    action = env.players[pid].gen_valid_switch(SwitchType.In_turn)
    if env.game.end or action is None:
        raise Aborted(pid)
    return action


class BattleEnv:
    """One battle, played synchronously.

    ``players`` are two ``Player`` objects: ``EnvPlayer`` for an agent acting from
    outside, or any built-in AI (then feed it with ``builtin_action`` /
    ``builtin_in_turn``).  After ``reset`` the env sits at the lead; every ``step``
    plays on to the next decision point or to the end, and leaves in ``events``
    what the engine logged on the way.  ``kind`` and ``to_act`` tell what is
    pending (empty once the battle is over); ``outcome``, ``winner`` and ``error``
    how it went.
    """

    def __init__(self, players, max_rounds=300, strict=False, game=None, log=None):
        """``game`` is the ``Game`` the battle is played in and ``log`` what the engine reports
        through.  An adapter that has its own brings them (``ai.arena.SyncGame`` does: the shell
        the arena always opened and the real ``BattleLog``); without them a battle gets the bare
        shell, which builds no player and draws nothing, and an ``EventLog``."""
        if len(players) != 2:
            raise ValueError('a battle has two players')
        if game is None:
            game = Game(game_id=0, mode='online')  # the bare shell: no players, no thread, no draw from random
        game.game_nums = 1
        game.env.outlet = _noop                    # the engine's reports go nowhere
        self.game = game
        self.log = EventLog(game) if log is None else log
        game.log = self.log
        game.utils.log = self.log

        self.players = tuple(players)
        game.players = list(self.players)
        for pid, player in enumerate(self.players):
            player.set_game(game, pid, game.env, self.log)
        self.max_rounds = max_rounds
        # strict: an action outside the mask and an engine exception are raised instead of handled
        self.strict = strict
        self.rng = random.Random(0)
        self._in_turn = None
        self._forced = None
        self.battle = None                         # engine.battle.Battle: the battle (made by reset)
        self.kind, self.to_act, self.done = None, (), True
        self.outcome = self.winner = self.error = self.aborted_by = None
        self.trace = []
        self.illegal = 0
        self.events = []                           # the events of the last step (what the battle answered: see ``step``)

    # ---------------------------------------------------------------- lifecycle
    def reset(self, teams, seed=0):
        """Start a battle between ``teams`` (preset ids, team sheets or lists of Pokemon).

        The teams are stored as they were given, because ``replay`` needs them
        untouched: teams given as Pokemon objects can not be replayed.  ``None``
        is for an adapter whose seats load their own teams (``_deal``).
        """
        game, log = self.game, self.log
        self.team_spec = None if teams is None else tuple(teams)
        self.seed = seed
        self.rng = random.Random(seed)
        self._in_turn = None
        self._forced = None
        self.error = self.aborted_by = None
        self.outcome = self.winner = None
        self.trace = []
        self.illegal = 0
        self.decisions = 0
        self.events = []
        # the battle draws from here on: the teams too, since a Pokemon's gender is drawn when it is built
        game.env.rng = self.rng
        self._deal(self.team_spec)
        game.log_text = ''                          # the text of this battle starts with its opening lines
        log.reset(game.players)
        game.env.reset()
        game.Round = 0
        game.end = False
        game.status = _game_mod.WAIT
        self.done = False
        # the battle from here (``engine.battle.Battle`` around the turns): it stops between two rounds for
        # this env's own rules (the round limit, a battle ended from outside), see ``_go_on``
        self.battle = Battle(game, game.env, self.players, utils=game.utils)
        self.battle.stop_between_rounds = True
        opened = self.battle.start()                  # it tells nothing (the flow only asks for the leads): the first step holds
        self.kind, self.to_act = opened.request.kind, opened.request.seats    # what was told after it, as the events always did
        return self

    @property
    def flow(self):
        """The turns of the battle (``engine.turn.TurnFlow``): what ``battle`` holds; ``None`` before ``reset``."""
        return None if self.battle is None else self.battle.flow

    # ---------------------------------------------------------------- what an adapter may bring itself
    def _deal(self, teams):
        """Put the teams on the seats: built here, with the generator of the battle."""
        if teams is None:
            raise ValueError('the teams of the battle: a preset id, a team sheet or a list of Pokemon for each seat')
        teams = tuple(_as_team(team, self.rng) for team in teams)
        for player, team in zip(self.players, teams):
            player.load_team(team)
            for pkm in player.pkms:
                pkm.calc_stat(self.game.env)

    def _goes_on(self):
        """Whether the battle goes on once a turn is over (it ended inside a turn: say no)."""
        return True

    def _go_on(self):
        """Let the flow run on from where it is until the battle waits for a decision or is over.

        A switch the engine forces inside a turn is answered on the spot (``_call_switch``: the
        ``in_turn`` callback), as ``step`` promises.  Between two rounds the battle stops, and the
        env's own rules say whether it goes on: the round limit, and whether it was ended
        from inside a turn (``_goes_on``).  Each lap the battle must have moved on from the one
        before (the request it waits for changed, or a round was counted): a flow where neither
        happens would keep this loop turning for ever, so the lap raises instead and ``step``
        reports a crash with where the battle stood (pending issue 113).
        """
        seen, rounds, first = None, self.battle.round, True
        while True:
            request = self.battle.pending
            here = None if request is None else (request.id, request.kind, tuple(request.seats))
            if not first and here == seen and self.battle.round == rounds:
                waiting = ('nothing (not done, not at the round limit)' if request is None else
                           '%s of seats %s (request %d)' % (request.kind, request.seats, request.id))
                raise RuntimeError('the battle stopped moving: the flow waits for %s, and neither '
                                   'the served switch nor the round counted' % waiting)
            seen, rounds, first = here, self.battle.round, False
            if request is not None and request.kind == IN_TURN:
                self._call_switch(self.players[request.seats[0]])
                self._took(self.battle.served(request.id))
            elif request is not None:
                self.kind, self.to_act = request.kind, request.seats
                return
            elif self.battle.done:
                self._finish(DECIDED)
                return
            elif self.game.Round > self.max_rounds:
                self._finish(TIMEOUT)
                return
            elif not self._goes_on():
                self._finish(DECIDED)
                return
            else:
                self._took(self.battle.next_round())

    def _finish(self, outcome):
        self.done = True
        self.outcome = outcome
        self.kind, self.to_act = None, ()            # nothing is pending any more
        self.winner = None
        if outcome == DECIDED:
            for pid, player in enumerate(self.players):
                if self.log.loser == player.name:
                    self.winner = 1 - pid

    def step(self, actions, in_turn=None):
        """Play on from the current decision point.

        ``actions`` maps every pid in ``to_act`` to an action id (0..17) or to an
        engine action a built-in player returned.  ``in_turn(env, pid)`` is called
        when the engine forces a switch inside a turn and returns the id of the
        switch (one of ``env.action_mask(pid)``, which answers for that switch
        while it is asked) or an engine action; without it the first living bench
        Pokemon comes in.

        Afterwards ``self.events`` holds every event logged since the previous
        decision point, each exactly once, as ``(actor, event, target, val, type)``:
        the battle hands them over step by step (``_took``); when a step of the
        battle raised in the engine it answers nothing, and what it told before
        the error is read for it (``Battle.told_so_far``).
        """
        if self.done:
            raise RuntimeError('the battle is over')
        self.events = []
        self._in_turn = in_turn
        try:
            try:
                prepared = {pid: self._prepare(pid, actions[pid]) for pid in self.to_act}
            except Aborted as exc:
                self.aborted_by = exc.pid
                self.events.extend(self.battle.told_so_far())      # nothing was driven: nothing to read, as a rule
                self._finish(ABORTED)
                return
            self.trace.append((self.kind, {pid: aid for pid, (_, aid) in prepared.items()}))
            self.decisions += len(prepared)
            try:
                request = self.battle.pending
                self._took(self.battle.step(request.id, {pid: act for pid, (act, _) in prepared.items()}))
                self._go_on()
            except Aborted as exc:
                self.aborted_by = exc.pid
                self.events.extend(self.battle.told_so_far())      # what the battle told before it stopped goes with the step
                self._finish(ABORTED)
            except Exception:
                if self.strict:
                    self.events.extend(self.battle.told_so_far())  # read before the error is raised
                    raise
                self.error = traceback.format_exc()
                self.events.extend(self.battle.told_so_far())      # what was told before the error goes with the step
                self._finish(CRASH)
        finally:
            self._in_turn = None

    def _took(self, transition):
        """Take what a step of the battle told into ``self.events``."""
        self.events.extend(transition.events)

    def _prepare(self, pid, action):
        """``(engine action, id)`` for what player ``pid`` does now."""
        player = self.players[pid]
        if not isinstance(action, int):
            # a built-in player's own action: it validated that itself
            if self.game.end or action is None:
                raise Aborted(pid)
            return action, action_id(action, player)
        import numpy as np
        mask = self.action_mask(pid)
        if not mask[action]:
            if self.strict:
                raise IllegalAction('player %d: action %d is not legal now' % (pid, action))
            self.illegal += 1
            action = int(np.flatnonzero(mask)[0])
        act = engine_action(action)
        if self.kind == TURN:
            ok = player.check_valid_action(act)
        else:
            ok = player.check_valid_switch(act, common_action=False)
        if not ok:
            raise IllegalAction('player %d: the mask allowed action %d, the engine does not' % (pid, action))
        return act, action

    def _call_switch(self, player):
        """``player`` sends in another Pokemon inside the turn, as the engine asks (U-turn, Roar, the
        Eject Button, Emergency Exit ...): a request the flow stops for, which ``_go_on`` answers
        through here.
        """
        if sum(player.alive) <= 1:
            return
        pid = player.pid
        self._forced = pid                      # action_mask(pid) answers for this switch while it is asked
        try:
            if self._in_turn is None:
                action = {'type': ActionType.Switch,
                          'item': next(i for i, alive in enumerate(player.alive) if alive and i != player.pivot)}
                aid = SWITCH + action['item']
            else:
                # the player's draws are its own (the module's random): nothing is swapped any more,
                # so there is no scope to step out of
                action = self._in_turn(self, pid)
                if isinstance(action, int):
                    import numpy as np
                    if not self.action_mask(pid)[action]:
                        if self.strict:
                            raise IllegalAction('player %d: action %d is not a legal switch now' % (pid, action))
                        self.illegal += 1
                        action = int(np.flatnonzero(self.action_mask(pid))[0])
                    aid = action
                    action = engine_action(action)
                else:
                    if self.game.end or action is None:
                        self._refused(pid)
                        return
                    aid = action_id(action, player)
        finally:
            self._forced = None
        self.trace.append((IN_TURN, pid, aid))
        self.game.utils.check_switch(self.game.env, [player, self.players[1 - pid]], [action, None],
                                     check=False, baton=self.battle.baton_pass)

    def _refused(self, pid):
        """A built-in player handed in nothing for a switch the engine forces inside a turn:
        the battle is aborted, as the session ends it."""
        raise Aborted(pid)

    # ---------------------------------------------------------------- what the agent sees
    @property
    def round(self):
        return self.game.Round

    def state(self, pid):
        """The public observation of player ``pid``: exactly ``Game.get_state``."""
        return self.game.get_state(pid)

    def action_mask(self, pid):
        """``bool[18]``: the action ids player ``pid`` may choose now.

        In a turn they are what the engine's ``check_valid_action``
        accepts, in a canonical form: with no usable move the engine takes any
        move id as Struggle, and only ``MOVE`` stands for it.  They are read off what the
        engine keeps on the seat's Pokemon, as ``engine/legality.legal`` reads it (which
        adds the reasons), and ``tests/test_engine_legal.py`` holds that the two agree.
        The method reads ``_forced``, ``kind``, ``players`` and nothing else of the env:
        ``tools/equivalence.py`` binds it on a view of a plain ``Game`` (the arena's, the
        threaded one's), which has no battle.

        Inside the ``in_turn`` callback of the player the engine asks that is the
        callback of the player the engine asks that is the forced switch (``in_turn_mask``); for the other player it is empty.
        """
        import numpy as np
        if self._forced is not None:
            return self.in_turn_mask(pid) if pid == self._forced else np.zeros(N_ACTIONS, dtype=bool)
        mask = np.zeros(N_ACTIONS, dtype=bool)
        player = self.players[pid]
        if self.kind == TURN:
            pivot = player.get_pivot()
            n = len(pivot.move_infos)
            usable = [i for i in range(n) if pivot.move_mask[i]]
            if not usable:
                mask[MOVE] = True                  # Struggle: and switching out is still allowed
            else:
                mega = bool(player.mega[player.pivot])
                for i in usable:
                    mask[MOVE + i] = True
                    if mega:
                        mask[MEGA + i] = True
                    if pivot.z_mask[i]:
                        mask[Z_MOVE + i] = True
            if pivot.can_switch:
                mask[SWITCH:] = self.switch_mask(pid)
        else:
            mask[SWITCH:] = self.switch_mask(pid)
        return mask

    def switch_mask(self, pid):
        """``bool[6]``: the team slots player ``pid`` may switch to now (the lead: all six)."""
        import numpy as np
        player = self.players[pid]
        return np.array([bool(alive) and (slot != player.pivot or self.kind == LEAD)
                         for slot, alive in enumerate(player.alive)], dtype=bool)

    def in_turn_mask(self, pid):
        """``bool[18]`` for a switch the engine forces inside a turn: the living bench slots only.

        This is what the ``in_turn`` callback of ``step`` chooses from; a trapped
        Pokemon can still be switched out this way, as it can in the real game.
        """
        import numpy as np
        player = self.players[pid]
        mask = np.zeros(N_ACTIONS, dtype=bool)
        mask[SWITCH:] = [bool(alive) and slot != player.pivot for slot, alive in enumerate(player.alive)]
        return mask

    def random_action(self, pid, rng):
        """A uniformly random legal action id for player ``pid``."""
        import numpy as np
        return int(rng.choice(np.flatnonzero(self.action_mask(pid))))

    def builtin_actions(self):
        """What every built-in player in ``to_act`` does now: the ``actions`` of the next ``step``.

        A built-in player that hands in an invalid action aborts the battle
        (``done`` is set and ``{}`` is returned), as the session stops.
        """
        actions = {}
        for pid in self.to_act:
            try:
                actions[pid] = builtin_action(self, self.players[pid])
            except Aborted as exc:
                self.abort(exc.pid)
                return {}
        return actions

    def abort(self, pid):
        """End the battle as aborted by player ``pid``: it handed in an action the engine rejects."""
        self.aborted_by = pid
        self._finish(ABORTED)

    def potential(self, pid):
        """How much of the team of player ``pid`` is left: the sum of its six HP fractions over 6."""
        player = self.players[pid]
        return sum(pkm.HP / float(pkm.maxHP) for pkm in player.pkms) / len(player.pkms)

    # ---------------------------------------------------------------- replay
    def replay(self, teams=None):
        """Play this battle again from the start on fresh seats and return the new ``BattleEnv``.

        Only a battle that ended ``decided`` or ``timeout`` can be replayed: one
        that was aborted or crashed has no complete record.  ``teams`` is needed
        when the teams were given as Pokemon objects.
        """
        if teams is None:
            if self.team_spec is None:
                raise ValueError('the seats dealt their own teams: pass teams to replay')
            if not all(isinstance(t, (int, str)) for t in self.team_spec):
                raise ValueError('teams given as Pokemon objects can not be replayed: pass fresh ones')
            teams = self.team_spec
        return replay(self.trace, teams, self.seed, self.max_rounds)


def replay_with(trace, teams, visit, seed=0, max_rounds=300):
    """Replay a recorded ``trace`` (see ``BattleEnv.trace``) from the start on fresh seats, strictly.

    ``visit(env, pid, in_turn, action)`` is called at every decision point, right
    before the recorded action (its id) is taken: once for every player to act,
    and inside the ``in_turn`` callback for a switch the engine forces.  Any
    deviation raises.
    """
    env = BattleEnv([EnvPlayer(), EnvPlayer()], max_rounds, strict=True).reset(teams, seed)
    entries = iter(trace)
    while not env.done:
        entry = next(entries, None)
        if entry is None:
            raise ValueError('the trace ends before the battle does')
        kind, acts = entry
        if kind != env.kind or set(acts) != set(env.to_act):
            raise ValueError('the trace has %r, the battle is at %r' % (entry[:2], (env.kind, env.to_act)))
        forced = []
        for entry in entries:
            if entry[0] != IN_TURN:
                entries = itertools.chain([entry], entries)
                break
            forced.append(entry[2])
        for pid in env.to_act:
            visit(env, pid, False, acts[pid])
        feed = iter(forced)

        def in_turn(e, pid):
            action = next(feed)
            visit(e, pid, True, action)
            return action

        env.step(acts, in_turn=in_turn if forced else None)
    if next(entries, None) is not None:
        raise ValueError('the trace goes on after the battle ended')
    return env


def replay(trace, teams, seed=0, max_rounds=300):
    """Play a recorded ``trace`` (see ``BattleEnv.trace``) from the start; any deviation raises."""
    return replay_with(trace, teams, lambda env, pid, in_turn, action: None, seed, max_rounds)


def scripted(trace):
    """A trace cut per player: ``actions[pid]`` their engine actions in order (moves by number),
    ``forced[pid]`` the switches the engine forced inside turns."""
    actions, forced = [[], []], [[], []]
    for entry in trace:
        if entry[0] == IN_TURN:
            forced[entry[1]].append(engine_action(entry[2]))
        else:
            for pid, aid in entry[1].items():
                actions[pid].append(engine_action(aid))
    return actions, forced
