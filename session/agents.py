"""The seat of a computer: its answer is made where it is asked.

A computer's seat keeps its ``Player`` (``main/player.py``, an AI of ``ai/``): how it decides is its own.  What the
thread of the player did (``Player.mainloop``: woken by a signal, ask for an action, hand it in) is the session's now
(``session/session.py``), and this adapter is what it calls: asked for a request, the seat answers as its thread used to (the threads went with batch 4e of the refactor),
with the check of its own that ends the game when its answer is not taken.
"""
from engine.turn import IN_TURN, TURN

from engine.ids import SwitchType



class Computer(object):
    """A computer's seat among a session's ``agents``, around ``player`` -- the object that sits in ``game.players``.

    ``answer(request)`` is called on the session's thread, once for a request of the seat.  It is what the player's own thread did
    for the same signal until batch 4e of the refactor deleted the threads: the leads and the replacements (``Signal.Switch``) are answered by
    ``gen_valid_switch(SwitchType.End_turn)``, the actions of a turn (``Signal.Move``) by ``gen_valid_action``, a switch
    inside the turn (``Signal.Switch_in_turn``) by ``gen_valid_switch(SwitchType.In_turn)``.  A computer cannot be
    interrupted while it decides: a cancel asked for meanwhile takes effect once the answer is there.
    """

    def __init__(self, player):
        self.player = player

    def answer(self, request):
        """What the seat hands in for ``request``, taken by the seat's own check as ``gen_valid_action`` and
        ``gen_valid_switch`` take it.  None when the seat cannot hand it in: the game was ended by the player itself, as
        it always was (``force_end``); the session winds it up as aborted."""
        if request.kind == TURN:
            return self.player.gen_valid_action()
        if request.kind == IN_TURN:
            return self.player.gen_valid_switch(SwitchType.In_turn)
        return self.player.gen_valid_switch(SwitchType.End_turn)

    def __repr__(self):
        return 'Computer(%r)' % (self.player,)
