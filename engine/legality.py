"""What a seat may hand in, asked of the battle as it stands: which of its moves it may choose and why it may
not choose the others, whether it may switch out, which of its Pokemon may come in.

Every function here reads the battle and answers.  It changes nothing, draws no random number and tells no
log (stage 3a of the refactor), so a seat, a window or a decision may ask as often as it likes, of the battle
itself.

Two things are asked.  *The limits of a Pokemon* are what ``engine/mon.py``'s ``finish_turn`` decides at the
end of a turn, once the replacements are in, and the Pokemon keeps until the next turn ends: why each of its
moves may not be chosen (``move_limits``), whether it can act at all (``can_act``) and choose its move
(``can_choose``), and why it may not be switched out by its own side (``switch_limit``).  *What a seat may hand
in now* (``legal``) is read off what is kept, because what is kept is what the engine goes by: the seat's own
check (``Player.check_valid_action`` and ``check_valid_switch``, which ask ``engine/actions.py``) and the masks
of the training environment look at ``move_mask``, ``z_mask``, ``mega``, ``can_switch``, ``alive`` and ``pivot``
and at nothing else.  The limits are not asked of the rule again here; which place of a team may be sent in is
(``may_send_in``, asked by the checks too).  The two are the same whenever a seat is asked for its moves, with the
one exception the engine has always had: a lead comes in before any turn has ended, with ``can_switch`` set,
and is not held on the first turn (pending issue 109).  The reason of a limit is read off the Pokemon as it
stands.

Before the leads are chosen the parts about the Pokemon on the field are read off the last Pokemon of the team,
as ``Game.get_state`` reads them; the request is for a lead, and they mean nothing.

The volatile restrictions ask the query-side registry. The rest uses the small helpers of ``lib/``.
"""
from typing import NamedTuple, Optional, Tuple

from engine.hooks import ABILITY_HOOKS, ITEM_HOOKS, VOLATILE_HOOKS, ask, ask_field

from engine.ids import ActionType
from engine.queries import imm_ground


# why a move may not be chosen
LOCKED = 'locked'            # the Pokemon is locked into another move (Outrage, Petal Dance ...)
BY_AN_ITEM = 'item'          # its item keeps it from the move: a Choice item and it chose another, an Assault Vest and the move is a status move
ENCORED = 'encore'           # it is Encored into another move
CHARGING = 'charging'        # it is in the middle of a move that takes two turns (Dig, Fly ...)
DISABLED = 'disabled'        # the move is Disabled
TAUNTED = 'taunt'            # it is Taunted and the move does not attack
HEAL_BLOCKED = 'healblock'   # it is under Heal Block and the move heals HP
TORMENTED = 'torment'        # it is Tormented and used that move last
NO_PP = 'no pp'
NO_MOVE = 'no move'          # the Pokemon has no move in that slot
# why a Pokemon may not be switched out by its own side
TRAPPED = 'trapped'          # by a move (Fire Spin, Bind ...), until it leaves the field
RECHARGE = 'recharge'        # it has to recharge (Hyper Beam ...)
# why a Pokemon may not be sent in
FAINTED = 'fainted'
ON_THE_FIELD = 'on the field'

STATUS_LIMITS = VOLATILE_HOOKS['may_switch_or_act']


def move_limits(pkm):
    """Why each of the Pokemon's moves may not be chosen at its next turn, ``None`` where it may; one for each
    of its moves, in their order.  The rule asks in this order and stops at the first that holds: a move it is
    locked into, a move its item in force keeps it from (asked of the item: the move it chose with a Choice
    item, a status move with an Assault Vest), Encore, the move it is in the middle of, Disable, Taunt (a move
    that does not attack), and a move out of PP."""
    out = []
    for move_id, move in enumerate(pkm.moves):
        if pkm.lock_move and move != pkm.lock_move:
            why = LOCKED
        elif pkm.item and ask(ITEM_HOOKS, 'may_switch_or_act', pkm.item, pkm, move):
            why = BY_AN_ITEM
        elif STATUS_LIMITS['encore'](pkm, move):
            why = ENCORED
        elif pkm.charge and move != pkm.charge:
            why = CHARGING
        elif STATUS_LIMITS['disable'](pkm, move):
            why = DISABLED
        elif STATUS_LIMITS['taunt'](pkm, move_id):
            why = TAUNTED
        elif STATUS_LIMITS['healblock'](pkm, move_id):
            why = HEAL_BLOCKED
        elif STATUS_LIMITS['torment'](pkm, move):
            why = TORMENTED
        elif pkm.pp[move_id] <= 0:
            why = NO_PP
        else:
            why = None
        out.append(why)
    return out


def can_act(pkm):
    """Whether the Pokemon can act at all at its next turn: it does not have to recharge."""
    return not STATUS_LIMITS['mustrecharge'](pkm)


def can_choose(pkm):
    """Whether the Pokemon can choose a move at its next turn: it is not about to loaf around (Truant)."""
    return not ask(ABILITY_HOOKS, 'can_choose', pkm.ability, pkm)


def switch_limit(pkm, env, target):
    """Why the Pokemon may not be switched out by its own side at its next turn (``None``: it may).  The
    Pokemon across the field, ``target``, holds ``pkm`` with its trapping ability (Shadow Tag, Magnet Pull,
    Arena Trap), or ``pkm`` is trapped by a move -- unless ``pkm`` holds a Shed Shell; and a move it has to
    finish (locked into one, or recharging) keeps it whatever it holds."""
    if not (pkm.item and ask(ITEM_HOOKS, 'bypass_trap', pkm.item)):
        trapped = ask(ABILITY_HOOKS, 'trap_opponent', target.ability, pkm, env, imm_ground)
        if trapped is not None:
            return trapped
        if STATUS_LIMITS['partiallytrapped'](pkm) or STATUS_LIMITS['ingrain'](pkm):
            return TRAPPED
        if 'Ghost' not in pkm.attr and any(ask_field('may_switch_or_act', env, ('pseudo',))):
            return TRAPPED
    if pkm.lock_move or STATUS_LIMITS['mustrecharge'](pkm):
        return LOCKED if pkm.lock_move else RECHARGE
    return None


def may_send_in(player, place):
    """Why the Pokemon at ``place`` of the seat's team may not be sent in now (``None``: it may): it fainted,
    or it is the one on the field.  What the training environment's masks have always said (only the living
    bench slots); the seat's check and ``legal()`` say it too now (pending issue 111: the check used to take
    the place of the one on the field while it was its side's last living one, and any place once none were
    left -- a battle is over before either is asked, and a hand that slips in one of those now has its action
    refused, as for any other illegal one)."""
    if not player.alive[place]:
        return FAINTED
    if place == player.pivot:
        return ON_THE_FIELD
    return None


class Choice(NamedTuple):
    """Whether something may be chosen now, and why it may not (``None`` when it may)."""
    may: bool
    why: Optional[str]


class LegalActions(NamedTuple):
    """What ``legal`` answers for a seat.

    ``moves``: a ``Choice`` for each of the four move slots of the Pokemon on the field -- the move as it is; a
    slot the Pokemon has no move in may not be chosen.  ``mega``: the Mega Evolution of the Pokemon on the field
    is still to come.  ``z``: for each slot, whether the move can be the seat's Z move (it holds the Z crystal
    of the move's type, and the seat's Z move is still to come).  ``struggle``: no move may be chosen, so any
    move handed in is taken as Struggle.  ``switch``: whether the Pokemon on the field may be switched out as an
    action of a turn.  ``bench``: a ``Choice`` for each place in the team, whether that Pokemon may be sent in.

    The engine's checks combine them as they always did: a move handed in as the Mega move of the turn is taken
    when ``mega`` is set and the move may be chosen (or ``struggle``); as its Z move when ``z`` says so of that
    slot and the move may be chosen (or ``struggle``); a switch as an action of a turn when ``switch`` says so
    and ``bench`` says so of the place.  ``bench`` is what the seat's own check takes: a side whose last
    Pokemon is on the field, or that has none left, is taken to switch to a place that is on the field or
    fainted; the training environment's masks offer none of it.
    """
    moves: Tuple[Choice, ...]
    mega: bool
    z: Tuple[bool, ...]
    struggle: bool
    switch: Choice
    bench: Tuple[Choice, ...]


def legal(player, env, players):
    """What seat ``player`` may hand in now: ``LegalActions``, read off what the Pokemon on the field and the
    seat keep (see the module).  ``players`` is the pair of seats as the engine keeps it, seat 0 first; it is
    looked at only for the reason a switch is not allowed."""
    pkm = player.get_pivot()
    kept, why = pkm.move_mask, move_limits(pkm)
    moves = tuple(Choice(kept[slot], None if kept[slot] else why[slot]) if slot < len(why)
                  else Choice(False, NO_MOVE) for slot in range(4))
    bench = tuple(Choice(why is None, why) for why in (may_send_in(player, place) for place in range(len(player.alive))))
    if pkm.can_switch:
        switch = Choice(True, None)
    else:
        switch = Choice(False, switch_limit(pkm, env, players[1 - player.pid].get_pivot()))
    z = tuple(bool(in_hand) for in_hand in pkm.z_mask)
    return LegalActions(moves=moves, mega=bool(player.mega[player.pivot]), z=z,
                        struggle=not any(choice.may for choice in moves), switch=switch, bench=bench)


# --- the old AIs' fallback chooser (was engine/queries.py, stage 6b) ---


def allowed_move(moves, mask):
    """The first move ``mask`` still allows, as a plain move action; move 0 when it allows none.

    What the old AIs play when none of their candidates is worth choosing, e.g. a Garchomp locked
    into Outrage with a Fairy in front of it.  The move has to be one the mask allows, or the engine
    ends the game on an invalid action.  When nothing is allowed the engine turns move 0 into
    Struggle (``Player.check_valid_action``).
    """
    for move in moves:
        if mask[move['move_id']]:
            return {'type': ActionType.Common, 'item': move['move_id']}
    return {'type': ActionType.Common, 'item': 0}
