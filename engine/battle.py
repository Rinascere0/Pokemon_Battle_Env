"""One battle as one object, driven from outside.

The turns of a battle are ``engine/turn.py``'s ``TurnFlow``: a state machine that stops at every request.  A
``Battle`` is a battle driven through it, with nothing else of the engine in the driver's way:

* ``start()``: the battle waits for the leads.
* ``step(request_id, actions)``: the answers to the request ``request_id`` -- every seat of the request, an
  engine action each -- and the battle plays on to its next stop.  ``pending`` says what it waits for now;
  it is ``None`` when the battle is over (``done``, ``result``) and between two rounds when the driver asked
  to stop there (``stop_between_rounds``: the driver's own rules decide whether the battle goes on, then
  ``next_round()``).
* ``served(request_id)``: a switch the engine forces inside a turn, which the driver made itself or declined.
* Each of these three and ``next_round()`` answer a ``Transition``: what the engine told since the transition
  the battle answered before -- the events of the step -- and what the battle waits for now, or how it ended.
  The battle keeps that place in the log itself: a driver reads the events of a step off the answer, as the
  training environment does for its ``events`` (a log that keeps no events answers none).
* What a seat may hand in (``legal(seat)``), what it is told (``observe(seat)``), a copy at the request
  (``clone()``), and how the battle ended (``result``).

The answers of a batch are checked as a whole before anything is touched: that they are the answer of the
pending request, that every seat of the request answered, and what each seat's own check asks of an action
(``engine/actions.py``) -- a switch to a place that may be sent in, a move the Pokemon on the field may choose,
as the Mega move of the turn or as the seat's Z move when it may be that.  A batch that is not taken is refused
as a whole (``Refused``, a ``ValueError``): the battle is then exactly as it was.  A move handed in by its slot
is turned into the move there, or into Struggle; a move handed in as itself (a built-in player's answer) is
checked and left as it is.  The turns go by the answers unchecked, as they did: the checks are this object's.

What is not here yet: a state of the battle's own (the state is still the engine's objects; ``clone()`` copies
them by their shape, see ``engine/turn.py``), and events told for one seat, clipped, with numbers of their own
(the session: phase 4 of the refactor).  Between two rounds nothing happens but what the flow does: a game of
several battles, a round limit and an end from outside are the drivers' to decide.
"""
from typing import NamedTuple, Optional

from engine import actions
from engine.legality import legal
from engine.project import project
from engine.turn import BatonPass, IN_TURN, TURN, TurnFlow

from engine.ids import ActionType


Refused = actions.Refused


class Result(NamedTuple):
    """How a battle ended: ``loser`` the seat that lost, and ``rounds`` how many rounds the battle played (the
    last one up to where it ended)."""
    loser: Optional[int]
    rounds: int


class Transition(NamedTuple):
    """What one step of a battle brought.

    ``events``: what the engine told since the transition the battle answered before, as the log keeps it and
    in its order -- in a battle driven step by step, the events of this step; what the driver told on the
    battle's log in between (a switch the training environment makes itself) is among them.  A log that keeps
    no events (one that makes text of them, one that keeps nothing) answers none.
    ``request``: what the battle waits for now, ``None`` when the battle is over and when it stopped between
    two rounds for the driver to decide whether it goes on.
    ``result``: how the battle ended, once it is over; ``None`` before and between two rounds.
    """
    events: tuple
    request: Optional[object]           # engine.turn.Request
    result: Optional[Result]


def _position(log):
    """Where a log that can say what it kept since a place stands (``position`` and ``kept_since``, as the
    training environment's event log does); ``None`` for one that cannot, from which a battle reads no events."""
    if callable(getattr(log, 'kept_since', None)) and callable(getattr(log, 'position', None)):
        return log.position()
    return None


class Battle(object):
    """One battle around a ``TurnFlow``.

    ``game`` is whose ``players`` the seats look each other up in (a ``Game``, or the shell of a copy), ``env``
    the field, ``players`` the two seats by ``pid`` and ``utils`` the engine's functions (the game's own unless
    said otherwise): what the flow is given.  ``flow`` is the turns; what a driver needs of them is here.

    ``_told`` is the place in the log the battle answered its last transition up to (``None`` with a log it reads
    no events from): a battle made here or around a flow starts there, so the first step answers what it told.
    """

    def __init__(self, game, env, players, utils=None):
        self.flow = TurnFlow(game, env, players, utils)
        self._told = _position(self.log)

    @classmethod
    def around(cls, flow):
        """The battle of a flow that exists: that of a copy (``clone``)."""
        battle = object.__new__(cls)
        battle.flow = flow
        battle._told = _position(battle.log)
        return battle

    def __repr__(self):
        return 'Battle(round %d, %s)' % (self.round, 'over' if self.done else repr(self.pending))

    # ---------------------------------------------------------------- what it holds
    @property
    def game(self):
        return self.flow.game

    @property
    def env(self):
        return self.flow.env

    @property
    def players(self):
        return self.flow.players

    @property
    def log(self):
        return self.flow.log

    @property
    def utils(self):
        return self.flow.utils

    @property
    def round(self):
        """The round the battle is in (1 from the first): ``game.Round``, as the drivers always read it."""
        return self.flow.round

    @property
    def pending(self):
        """The request the battle waits for (``engine.turn.Request``), ``None`` when it waits for nothing."""
        return self.flow.pending

    @property
    def done(self):
        """Whether the battle is over: a side lost."""
        return self.flow.done

    @property
    def stop_between_rounds(self):
        """Whether the battle stops between two rounds for the driver to decide whether it goes on."""
        return self.flow.stop_between_rounds

    @stop_between_rounds.setter
    def stop_between_rounds(self, whether):
        self.flow.stop_between_rounds = whether

    @property
    def loser(self):
        """The seat that lost, ``None`` while nobody has: the log keeps the name of the side."""
        return next((pid for pid, player in enumerate(self.players) if self.log.loser == player.name), None)

    @property
    def result(self):
        """``Result`` once the battle is over (``done``), ``None`` before."""
        return None if not self.done else Result(self.loser, self.round)

    # ---------------------------------------------------------------- driving it
    def start(self):
        """The battle waits for the leads: the teams are on the seats, the log and the field are reset.
        Returns the transition of the step: the request for the leads is its ``request``."""
        return self._went(self.flow.begin)

    def step(self, request_id, actions):
        """Hand in the answers to the request ``request_id`` and play on to the next stop.

        ``actions`` maps every seat of the request to its answer, in the order the seats answered (the order is
        the turn's own): ``{'type': ActionType.Switch, 'item': place}``, or a move action with the move's slot
        (a Z move is the move it is made from, with its type; one converted already is kept).  For a switch the
        engine forces inside a turn the flow makes the switch itself.  The batch is checked first (see the
        module) and refused as a whole (``Refused``) before anything is touched.  Returns the transition of the
        step: its ``request`` is what the battle waits for now, ``None`` when it waits for nothing."""
        taken = self._checked(request_id, actions)
        return self._went(lambda: self.flow.submit(taken, request_id))

    def served(self, request_id):
        """The switch the request ``request_id`` waits for (inside a turn) was made by the driver itself, or is
        not made: nothing is switched, and the engine goes on.  Returns the transition of the step."""
        request = self._asked(request_id)
        if request.kind != IN_TURN:
            raise Refused('request %d waits for %s, not for a switch inside the turn' % (request.id, request.kind))
        return self._went(self.flow.served)

    def next_round(self):
        """The round after the one that ended (the battle stopped between the rounds): the engine logs the
        round and waits for both seats' actions.  Returns the transition of the step."""
        return self._went(self.flow.next_round)

    def told_so_far(self):
        """What the engine told since the transition the battle answered last, as the ``events`` of a transition
        hold it.  A step in which the engine raised answers nothing and leaves its place where the step began:
        what was told before the error is here, for a driver that ends the battle there (the training
        environment does, and reports it with the step).  In a battle that goes on there is nothing to read.
        Reading it marks it told."""
        return self._since(self._told).events

    # ---------------------------------------------------------------- what a seat is told
    def legal(self, seat):
        """What seat ``seat`` may hand in now (``engine.legality.legal``)."""
        return legal(self.players[seat], self.env, self.players)

    @property
    def baton_pass(self):
        """Whether the pending ``IN_TURN`` switch is a Baton Pass handoff."""
        return isinstance(self.flow._switch, BatonPass)

    def observe(self, seat):
        """What seat ``seat`` is told of the battle (``engine.project.project``, under the information
        contract): ``Game.get_state``."""
        return project(self.game, seat)

    def clone(self):
        """A copy of the battle at its request, a ``Battle`` of its own (``TurnFlow.clone``)."""
        return Battle.around(self.flow.clone())

    # ---------------------------------------------------------------- inside
    def _went(self, drive):
        """``drive`` the flow on and answer the transition of the step.  When the flow raises, nothing is
        answered and the place in the log stays where the step began (``told_so_far``)."""
        mark = self._told
        drive()
        return self._since(mark)

    def _since(self, mark):
        """The transition of what was told since ``mark`` (a place in the log, or ``None`` with a log the battle
        reads no events from); the battle's place is where the log stands now (the place the log says its events
        end at, the same as ``position`` answers then)."""
        if mark is None:
            self._told = None
            return Transition((), self.pending, self.result)
        events, self._told = self.log.kept_since(mark)
        return Transition(tuple(events), self.pending, self.result)

    def _asked(self, request_id):
        """The pending request, which must be the one ``request_id`` names."""
        request = self.pending
        if request is None or request_id != request.id:
            raise Refused('request %r is not pending (pending: %r)' % (request_id, request))
        return request

    def _checked(self, request_id, actions):
        """The answers to the pending request, checked as a whole: ``{pid: action}`` with a dict of this
        battle's own for each answer.  Raises ``Refused`` before anything is touched."""
        request = self._asked(request_id)
        if sorted(actions) != sorted(request.seats):
            raise Refused('request %d is the answer of seats %s, not of %s'
                         % (request.id, list(request.seats), list(actions)))
        taken = {}
        for pid, action in actions.items():
            if not action:
                raise Refused('seat %d handed in nothing' % pid)
            taken[pid] = self._checked_action(self.players[pid], request.kind, dict(action))
        return taken

    @staticmethod
    def _checked_action(player, kind, action):
        """``action`` (a dict of the caller's own to rewrite) as the seat's own check takes it for a request of
        ``kind`` (``engine/actions.py``); raises ``Refused``."""
        if action['type'] == ActionType.Switch:
            actions.take_switch(player, action, as_an_action_of_a_turn=(kind == TURN))
            return action
        if kind != TURN:
            raise Refused('seat %d: a switch is waited for' % player.pid)
        if hasattr(action['item'], 'get'):
            # a move handed in as itself: the rule is asked of its slot, and the move is left as it is
            slot = actions.move_slot(player, action['item'])
            if slot is None:
                raise Refused('Invalid move id!')
            actions.take_move(player, {'type': action['type'], 'item': slot})
        else:
            actions.take_move(player, action)
        return action
