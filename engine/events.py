"""The one door through which the engine tells what happened in a battle.

The engine does not write into the log of the driver itself.  It reports every event through
``emit``, which hands the event to the log the driver gave: the battle log, with its text and its
pushes to the seats; the training environment's ``EventLog``; nothing at all in a battle the
strategy AI simulates.

Two facts of the game ride on events.  They are the engine's and are made here: an ability that is
announced is revealed from then on (``Pokemon.ability_revealed``: what a seat is shown of its foe's
ability -- announced by an event of the ability kind, or by ``change_ability``, whose text names the
one the Pokemon has from now), and the first ``lose`` or ``surrender`` names the side that lost
(``Env.loser``, the name of the seat; the drivers and the records read it as ``log.loser``).  They used
to be made by the log while it made the text of the event (``BattleLog.translate``), so that a log
which made no text had to repeat them (``EventLog.add``) and a simulated battle had neither.

The loss names the loser before it is told.  The battle log sends the state of the game to the
seats with every event, and the state sent with the loss has to say who lost: the clients read
it to know that the game is over and who won.  So the loss is the last event a log takes, and a
log knows that by its own count (``loss_taken``): it takes nothing once it has taken a loss
(``add``), and so does the tap of the equivalence tool.

An event is data
----------------
What a log is given holds no object of the engine: a player is told of as an ``EventSeat`` (where
it sits, what it is called) and a Pokemon as an ``EventMon`` (its seat, its place in the team, its
name at that moment).  A Pokemon holds no seat itself (stage 2g), so the engine gives ``emit`` the
two seats of the battle (``players``) whenever it tells of a Pokemon: the seat is looked up there.
So an event holds no Pokemon and does not reach the battle through one (the
log itself does: it keeps the game it is the log of), and what reads an event reads of a Pokemon
what it was when the event was told, not what it has become since (a Mega Evolution, a bust
disguise: the engine renames).  The marks above are made on the engine's objects, before the event
is told.

A record is made once for every value.  It is immutable, so every event that tells of the same
player, or of the same Pokemon of the team under the same name, holds one record (``spoken_of``
keeps them in two bounded dicts of values; a Pokemon that is renamed is told of by another).

What is immutable is the record, not the log.  The battle log keeps dicts and the event log lists
of tuples, and nothing changes an event once it is told: the logs only append to the lists they
keep.  A copy of a battle relies on that (``engine.turn.TurnFlow.clone``): it shares the events
instead of copying them one by one, and takes the lists of the log as lists of its own to add to.

One log keeps nothing of what it is told: the one of a battle the strategy AI simulates
(``ai.smart_ai.sim.NullLog``).  It says so with ``keeps_events = False``, and is handed the
engine's objects as they are: a record made for it would be thrown away at once, and thousands
of turns are simulated a second.

What was announced is told once, here
------------------------------------
What a seat may be told of the other side is what the announcements, the visible effects and the
public history determine (``docs/plans/INFORMATION_CONTRACT.md``).  So the engine keeps, on a log
that keeps events, what it told: ``log.announced`` (``engine.project.Told``) is told of every event a
log takes, before the log is, as the records the log is given -- in which round, of which Pokemon, naming
what (the field tells the ledger too when it counts a round down, ``Env.step``: that is its clock).  The
projection a seat's observation is made through reads it (``engine.project``).  A log that keeps nothing
keeps none of it, and a log that took the loss is told nothing more: neither is its ledger.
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


# The records made so far, by value: (pid, name) for a seat; (pid, the player's name, pkm_id, name) for a
# Pokemon.  They hold values only, never an object of the engine, and every battle of the process shares them
# (the server plays several at once, in threads): where a Pokemon sat and what it was called is all a record
# says, and it is as true in one battle as in another.  Each dict is emptied when it is full.
_SEATS = {}
_RECORDS = {}
_LIMIT = 4096


def _seat(pid, name):
    """The record of the player at seat ``pid`` called ``name``, made once."""
    key = (pid, name)
    record = _SEATS.get(key)
    if record is None:
        if len(_SEATS) >= _LIMIT:
            _SEATS.clear()
        record = _SEATS[key] = EventSeat(pid, name)
    return record


def spoken_of(x, players=None):
    """``x`` (a player or a Pokemon of the engine) as an event tells of it: the record of that value, made
    once (events that tell of the same seat, place and name hold one and the same record).

    A player is told of by what it is (``pid``, ``name``).  A Pokemon holds no seat (stage 2g): it is
    told of by where it sits (``pid``, ``pkm_id``) and its name, and the name of its seat is its seat's,
    looked up in ``players`` (the two seats of the battle, by ``pid``: what ``emit`` is given with it).
    """
    if getattr(x, 'pkm_id', None) is None:                  # a player
        return _seat(x.pid, x.name)
    if players is None or not 0 <= x.pid < len(players) or players[x.pid] is None:
        raise ValueError('%r is told of as sitting in seat %r, which is not one of the seats it was given'
                         % (x.name, x.pid))
    player = players[x.pid]
    key = (player.pid, player.name, x.pkm_id, x.name)
    record = _RECORDS.get(key)
    if record is None:
        if len(_RECORDS) >= _LIMIT:
            _RECORDS.clear()
        record = _RECORDS[key] = EventMon(_seat(player.pid, player.name), x.pkm_id, x.name)
    return record


def emit(log, actor=None, event=None, target=None, val=0, type=logType.common, players=None):
    """Tell ``log`` what happened, in the form ``BattleLog.add`` takes it: ``actor`` is the Pokemon
    or the player the event is about, ``target`` the Pokemon it is done to, ``val`` what the event
    carries (the damage in percent, the name of a move), ``type`` the kind of event.  The Pokemon
    and the player are told of as data (``EventMon``, ``EventSeat``), except to a log that keeps
    nothing of what it is told (``keeps_events`` false): that one is handed the objects and must
    keep none of them.

    ``players`` are the two seats of the battle, by ``pid``.  A Pokemon is told of with the name of
    its seat and holds no seat itself (``spoken_of``), so whatever tells of a Pokemon gives them.

    A log that keeps what it is told keeps what was announced too (``announced``, an ``engine.project.Told``):
    it is told here of every event the log takes, as records, before the log is -- the state a seat is
    sent with an event is read through what was announced (``engine.project.project``).
    """
    if actor is not None and (type == ABILITY or event == 'change_ability' and val):
        actor.ability_revealed = True   # an announced ability is revealed: one an event of that kind names, or the
                                        # one a change of ability says the Pokemon has from now (not: suppressed)
    if event == 'lose' or event == 'surrender':
        if actor.env.loser is None:      # the first loss names the loser, before the log is told: a second one
            actor.env.loser = actor.name # changes nothing
    announced = getattr(log, 'announced', None)
    if announced is not None and getattr(log, 'loss_taken', False):
        announced = None                 # the log takes nothing once it took the loss: the ledger is told nothing
    if announced is not None or getattr(log, 'keeps_events', True):
        actor = None if actor is None else spoken_of(actor, players)
        target = None if target is None else spoken_of(target, players)
    if announced is not None:
        announced.note(actor, event, target, val, type)   # before the log: the state the log sends with the event reads it
    log.add(actor=actor, event=event, target=target, val=val, type=type)

