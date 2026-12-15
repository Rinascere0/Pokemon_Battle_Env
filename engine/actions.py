"""What a seat hands in, taken or refused: the rule of the seat's own checks, written once in the engine.

A seat answers a request of the battle (``engine/turn.py``) with ``{'type': ActionType, 'item': ...}``: for a
switch the place of the Pokemon in its team, for a move the move's slot.  ``Player.check_valid_action`` and
``Player.check_valid_switch`` (``main/player.py``) used to hold the rule themselves, each in its own ``try``.
They ask here now and keep what is theirs: where the message goes, and the same ``False``.  ``Battle``
(``engine/battle.py``) asks the same of a batch of answers before any of them is handed to the turns.

The rule is read off what the engine keeps on the Pokemon on the field and on the seat, as the checks always
read it: ``move_mask`` (decided at the end of a turn, ``engine/mon.py``'s ``finish_turn``), ``z_mask``, the
seat's ``mega``, ``can_switch``, ``alive`` and ``pivot``.  ``engine/legality.legal`` answers the same of them,
with the reason why, and the place of a Pokemon that may be sent in is asked of it (``may_send_in``).
``tests/test_engine_legal.py`` holds that the checks and ``legal()`` agree at every stop of a battle.

A move handed in by its slot is rewritten in the dict it came in, as it always was: the move itself, or
Struggle when no move of the Pokemon may be chosen.  A switch is never rewritten.

A refusal is ``Refused``: a ``ValueError`` (what caught the checks' errors still catches it) whose ``why`` is
the message the check always gave and whose ``said`` is what the check printed before it -- the count of the
side's living Pokemon when the place is that of a Pokemon that fainted -- and ``None`` otherwise.  Nothing
here prints, changes, draws or tells the log: where a message goes is the seat's.

Not here: the window's player (``main/ui_player.py``, ``UI_Player.check_valid_switch``) keeps its own wording
of the switch check and prints itself; it decides as this module does in every state in which a seat is asked,
and ``tests/test_engine_actions.py`` holds that.  An action that is not shaped like one at all (no ``type``, no
``item``, a slot that cannot be compared) raises as it always did: the checks never caught that, and neither
does this.
"""
from data.moves import Moves

from engine.ids import ActionType


from engine import legality


class Refused(ValueError):
    """What a seat handed in is not taken.  ``why`` is the message the seat's check always gave; ``said`` is
    what it printed before that message, ``None`` when it printed nothing."""

    def __init__(self, why, said=None):
        ValueError.__init__(self, why)
        self.why, self.said = why, said


def take_switch(player, action, as_an_action_of_a_turn=False):
    """Take the switch ``player`` hands in -- ``{'type': ActionType.Switch, 'item': place}`` -- or raise
    ``Refused``: the type of the action, the place (0 to 5), a place that may not be sent in now
    (``legality.may_send_in``), and, when the switch would be the seat's action of a turn
    (``as_an_action_of_a_turn``), whether the Pokemon on the field may be switched out at all.  Asked in the
    order the check always asked."""
    place = action['item']
    if action['type'] != ActionType.Switch:
        raise Refused('Invalid switch action type!')
    if not 0 <= place < 6:
        raise Refused('Invalid switch action index!')
    why = legality.may_send_in(player, place)
    if why is not None:
        if why == legality.FAINTED:
            raise Refused('Cannot switch to exhausted pokemon! (' + player.pkms[place].name + ')', sum(player.alive))
        raise Refused('Cannot switch to the pokemon on field!')
    if not player.get_pivot().can_switch and as_an_action_of_a_turn:
        raise Refused(player.get_pivot().name + ' cannot switch now！')


def take_move(player, action):
    """Take the move action ``player`` hands in -- ``{'type': ActionType, 'item': slot}``, the type saying
    whether it is the Mega move of the turn or the seat's Z move -- or raise ``Refused``: the slot (0 to 3),
    the Mega Evolution (still to come for the Pokemon on the field), the Z move (the seat's, and for that
    move), and whether the move may be chosen.  With no move to choose any slot is taken, as Struggle.
    ``action['item']`` is rewritten as the check always rewrote it, before the rest is asked: the move itself,
    or Struggle."""
    slot = action['item']
    pivot = player.get_pivot()
    if not 0 <= slot < 4:
        raise Refused('Invalid move id!')
    move = pivot.move_infos[slot]
    action['item'] = move
    if action['type'] == ActionType.Mega and not player.mega[player.pivot]:
        raise Refused(pivot.name + ' cannot mega now!')
    if action['type'] == ActionType.Z_Move and not pivot.z_mask[slot]:
        raise Refused(pivot.name + ' cannot use Z now!')
    if not pivot.move_mask[slot]:
        if any(pivot.move_mask):
            raise Refused(pivot.name + ' cannot use ' + move['name'] + ' now!')
        action['item'] = Moves['struggle']


def move_slot(player, item):
    """The slot (0 to 3) of the Pokemon on the field that a move handed in as itself names: the move (one of
    the Pokemon's own, the very dict of the table), the Z move it was converted to (known by its name), or
    Struggle.  ``None`` when it is none of them."""
    moves = player.get_pivot().move_infos
    for slot, move in enumerate(moves):
        if move is item:
            return slot
    name = item.get('origin_name') or item['name']
    for slot, move in enumerate(moves):
        if move['name'] == name:
            return slot
    if item is Moves['struggle']:
        return 0
    return None
