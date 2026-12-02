"""The one door through which the engine tells what happened in a battle.

The engine does not write into the log of the driver itself.  It reports every event through
``emit``, which hands the event to the log the driver gave: the battle log, with its text and its
pushes to the seats; the training environment's ``EventLog``; nothing at all in a battle the
strategy AI simulates.

Two facts of the game ride on events.  They are the engine's and are made here: an ability that is
announced is revealed from then on (``Pokemon.ability_revealed``: what a seat is shown of its foe's
ability), and the first ``lose`` or ``surrender`` names the side that lost (``Env.loser``, the name
of the seat; the drivers and the records read it as ``log.loser``).  They used to be made by the
log while it made the text of the event (``BattleLog.translate``), so that a log which made no text
had to repeat them (``EventLog.add``) and a simulated battle had neither.

The loss names the loser before it is told.  The battle log sends the state of the game to the
seats with every event, and the state sent with the loss has to say who lost: the clients read
it to know that the game is over and who won.  So the loss is the last event a log takes, and a
log knows that by its own count (``loss_taken``): it takes nothing once it has taken a loss
(``add``), and so does the tap of the equivalence tool.

An event is data
----------------
What a log is given holds no object of the engine: a player is told of as an ``EventSeat`` (where
it sits, what it is called) and a Pokemon as an ``EventMon`` (its seat, its place in the team, its
name at that moment).  So nothing that keeps events (a log, what the equivalence tool recorded)
holds a Pokemon or can reach the battle through one, and it reads of a Pokemon what it was when
the event was told, not what it has become since (a Mega Evolution, a bust disguise: the engine
renames).  What a log keeps is immutable from then on, so a copy of a battle shares it
(``engine.turn.TurnFlow.clone``) instead of copying it event by event.  The marks above are made
on the engine's objects, before the event is told.

One log keeps nothing of what it is told: the one of a battle the strategy AI simulates
(``ai.smart_ai.sim.NullLog``).  It says so with ``keeps_events = False``, and is handed the
engine's objects as they are: a record made for it would be thrown away at once, and thousands
of turns are simulated a second.
"""
from typing import NamedTuple

from lib.const import logType

ABILITY = logType.ability


class EventSeat(NamedTuple):
    """A player as an event tells of it."""
    pid: int
    name: str


class EventMon(NamedTuple):
    """A Pokemon as an event tells of it: ``player`` is its seat, ``pkm_id`` its place in the team."""
    player: EventSeat
    pkm_id: int
    name: str


def spoken_of(x):
    """``x`` (a player or a Pokemon of the engine) as an event tells of it."""
    player = getattr(x, 'player', None)
    if player is None:
        return EventSeat(x.pid, x.name)
    return EventMon(EventSeat(player.pid, player.name), x.pkm_id, x.name)


def emit(log, actor=None, event=None, target=None, val=0, type=logType.common):
    """Tell ``log`` what happened, in the form ``BattleLog.add`` takes it: ``actor`` is the Pokemon
    or the player the event is about, ``target`` the Pokemon it is done to, ``val`` what the event
    carries (the damage in percent, the name of a move), ``type`` the kind of event.  The Pokemon
    and the player are told of as data (``EventMon``, ``EventSeat``), except to a log that keeps
    nothing of what it is told (``keeps_events`` false): that one is handed the objects and must
    keep none of them.
    """
    if type == ABILITY and actor is not None:
        actor.ability_revealed = True
    if event == 'lose' or event == 'surrender':
        if actor.env.loser is None:      # the first loss names the loser, before the log is told: a second one
            actor.env.loser = actor.name # changes nothing
    if getattr(log, 'keeps_events', True):
        actor = None if actor is None else spoken_of(actor)
        target = None if target is None else spoken_of(target)
    log.add(actor=actor, event=event, target=target, val=val, type=type)

