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

Not here yet: an event still carries the engine's objects (a Pokemon, a player), so a copy of a
battle still copies what its log holds.
"""
from lib.const import logType

ABILITY = logType.ability


def emit(log, actor=None, event=None, target=None, val=0, type=logType.common):
    """Tell ``log`` what happened, in the form ``BattleLog.add`` takes it: ``actor`` is the Pokemon
    or the player the event is about, ``target`` the Pokemon it is done to, ``val`` what the event
    carries (the damage in percent, the name of a move, a Pokemon), ``type`` the kind of event.
    """
    if type == ABILITY and actor is not None:
        actor.ability_revealed = True
    if event == 'lose' or event == 'surrender':
        if actor.env.loser is None:      # the first loss names the loser, before the log is told: a second one
            actor.env.loser = actor.name # changes nothing
    log.add(actor=actor, event=event, target=target, val=val, type=type)
