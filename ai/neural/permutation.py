"""The same position under other names: a battle relabelled, for the permutation diagnostic.

What a player sees (``Game.get_state``) names every Pokemon by its place in its team and every move by its
place in its set, and the action ids follow those names (``ai.neural.env``: 0-3 the moves of the active,
4-7 and 8-11 the same as a Mega Evolution and as a Z move, 12-17 the places of the team).  The places of the
bench and the order of a set of moves change nothing in play.  Two observations that differ only there are
therefore one position, and a policy that learned the position and not the names rates a renamed action as
it rated the old one.

``Relabel`` is such a renaming.  Two roads give an observation under it:

* the long way: ``relabel_state`` and ``relabel_memory`` rename the observation and the memory of
  ``ai.neural.encode`` as the game itself would have put them, and the encoder runs on them
  (``relabelled``);
* the short way: ``relabel_x``, ``relabel_ids`` and ``relabel_mask`` rename what the encoder made, by moving
  its coordinates.

The two agree exactly (``tests/test_rl_permutation.py``): that is the check that the renaming of the state
and of the action ids is right, the first thing a structured policy has to pass before it is trained on
serious data.  ``restore`` brings a policy computed under a renaming back to the old names.  An action id
that names no slot keeps its name: the 0 of a Pokemon out of moves, which is Struggle (``struggling``).

Nothing here reads or changes the battle: a state and a memory given here are left as they were.
"""
import copy

import numpy as np

from ai.neural import encode
from ai.neural.env import MEGA, MOVE, N_ACTIONS, SWITCH, Z_MOVE

PLACES, SLOTS = 6, 4

# where the move slots sit in a Pokemon's block of ``x``, counted as ``Encoder.LAYOUT`` tells it
MON = encode.MON_FEATS
OFF_USABLE = 6 + 2 + len(encode.TYPES) + 3 + 1 + 6 + 2 + 1 + 1 + len(encode.STATUSES) + 1 + len(encode.STAGES) \
    + len(encode.VSTATUS) + 4
OFF_CANZ = OFF_USABLE + 4
OFF_MOVES = OFF_CANZ + 4
assert OFF_MOVES + 4 * encode.MOVE_FEATS + 2 == MON


def _undo(to):
    """``to[old] = new`` the other way round: ``out[new] = old``."""
    out = [0] * len(to)
    for old, new in enumerate(to):
        out[new] = old
    return tuple(out)


def _place(items, to):
    """``items`` renamed: ``out[to[old]] = items[old]``."""
    out = [None] * len(items)
    for old, value in enumerate(items):
        out[to[old]] = value
    return out


class Relabel:
    """A renaming: ``mine[old place] = new place`` for the Pokemon of the player's team, ``foe`` the same for
    the other team, ``my_moves[place][old slot] = new slot`` for the move slots of each of the player's
    Pokemon and ``foe_moves`` for the other side's.  What is not renamed keeps its name."""

    def __init__(self, mine=None, foe=None, my_moves=None, foe_moves=None):
        self.mine = tuple(range(PLACES)) if mine is None else tuple(mine)
        self.foe = tuple(range(PLACES)) if foe is None else tuple(foe)
        self.my_moves = tuple(tuple(range(SLOTS)) if move is None else tuple(move) for move in
                              (my_moves or [None] * PLACES))
        self.foe_moves = tuple(tuple(range(SLOTS)) if move is None else tuple(move) for move in
                               (foe_moves or [None] * PLACES))
        for name, what, size in (('mine', self.mine, PLACES), ('foe', self.foe, PLACES)):
            if sorted(what) != list(range(size)):
                raise ValueError('%s is not a renaming of %d places: %r' % (name, size, what))
        for name, sets in (('my_moves', self.my_moves), ('foe_moves', self.foe_moves)):
            if len(sets) != PLACES or any(sorted(move) != list(range(SLOTS)) for move in sets):
                raise ValueError('%s is not a renaming of %d sets of %d slots' % (name, PLACES, SLOTS))

    @classmethod
    def draw(cls, rng, bench=(), foe_bench=(), moves=(), foe_moves=()):
        """A renaming drawn at random (``rng``: a ``random.Random``) of the places ``bench`` of the player's
        team, the places ``foe_bench`` of the other team, and the move slots of the Pokemon at the places
        ``moves`` and ``foe_moves``.  ``bench_of`` tells which places are names only."""
        mine, foe = list(range(PLACES)), list(range(PLACES))
        for to, places in ((mine, bench), (foe, foe_bench)):
            old, new = sorted(places), sorted(places)
            rng.shuffle(new)
            for place, target in zip(old, new):
                to[place] = target
        my_sets, foe_sets = [list(range(SLOTS)) for _ in range(PLACES)], [list(range(SLOTS)) for _ in range(PLACES)]
        for sets, places in ((my_sets, moves), (foe_sets, foe_moves)):
            for place in sorted(set(places)):
                rng.shuffle(sets[place])
        return cls(mine, foe, my_sets, foe_sets)

    def __eq__(self, other):
        return isinstance(other, Relabel) and (self.mine, self.foe, self.my_moves, self.foe_moves) == (
            other.mine, other.foe, other.my_moves, other.foe_moves)

    def __repr__(self):
        return 'Relabel(mine=%r, foe=%r, my_moves=%r, foe_moves=%r)' % (
            self.mine, self.foe, self.my_moves, self.foe_moves)

    @property
    def identity(self):
        """Whether nothing is renamed."""
        return self == Relabel()

    def inverse(self):
        """The renaming that undoes this one (the move slots follow their Pokemon)."""
        return Relabel(_undo(self.mine), _undo(self.foe),
                       _place([_undo(move) for move in self.my_moves], self.mine),
                       _place([_undo(move) for move in self.foe_moves], self.foe))

    def action_ids(self, pivot=-1, struggle=False):
        """``sigma[a]``: the id the action ``a`` is called under the renaming.  ``pivot`` is the place of the
        player's active Pokemon, whose move slots the move actions name (-1 when there is none: a lead, a
        replacement, a switch forced inside a turn).  ``struggle``: the active has no move left, so its action
        0 is Struggle and names no slot (``struggling``): the ids of the moves keep them then."""
        sigma = np.arange(N_ACTIONS)
        for old, new in enumerate(self.mine):
            sigma[SWITCH + old] = SWITCH + new
        move = tuple(range(SLOTS)) if pivot < 0 or struggle else self.my_moves[pivot]
        for old, new in enumerate(move):
            sigma[MOVE + old], sigma[MEGA + old], sigma[Z_MOVE + old] = MOVE + new, MEGA + new, Z_MOVE + new
        return sigma

    def where_from(self, pivot=-1, struggle=False):
        """``inv[j]``: the id that is called ``j`` after the renaming.  ``new[..., j] = old[..., inv[j]]``."""
        return np.argsort(self.action_ids(pivot, struggle))

    def index(self):
        """``i[k]``: the coordinate of ``x`` that is the ``k``-th one under the renaming (``new = old[..., i]``)."""
        index = np.arange(encode.Encoder.DIM)
        for side, to, sets in ((0, self.mine, self.my_moves), (1, self.foe, self.foe_moves)):
            base = side * PLACES * MON
            for old in range(PLACES):
                block = np.arange(MON)
                for start, width in ((OFF_USABLE, 1), (OFF_CANZ, 1), (OFF_MOVES, encode.MOVE_FEATS)):
                    for slot in range(SLOTS):
                        a, b = start + width * sets[old][slot], start + width * (sets[old][slot] + 1)
                        block[a:b] = np.arange(start + width * slot, start + width * (slot + 1))
                target = base + to[old] * MON
                index[target:target + MON] = np.arange(base + old * MON, base + (old + 1) * MON)[block]
        at = 2 * PLACES * MON       # how hard each Pokemon hits the other side's active, and how hard it is hit
        for half, to in enumerate((self.mine, self.foe)):
            for part in (0, 1):
                start = at + (2 * half + part) * PLACES
                for old in range(PLACES):
                    index[start + to[old]] = start + old
        return index

    def id_index(self):
        """The same for ``ids``: the species, the ability, the item and the four moves of every Pokemon."""
        per = 7
        index = np.arange(encode.Encoder.N_IDS)
        for side, to, sets in ((0, self.mine, self.my_moves), (1, self.foe, self.foe_moves)):
            for old in range(PLACES):
                for k in range(3):
                    index[per * (side * PLACES + to[old]) + k] = per * (side * PLACES + old) + k
                for slot in range(SLOTS):
                    index[per * (side * PLACES + to[old]) + 3 + sets[old][slot]] = \
                        per * (side * PLACES + old) + 3 + slot
        return index


def bench_of(team):
    """The places of a team that are names only now: every place but the one on the field, when a Pokemon of
    the team is on the field; all of them at the lead, after a faint and in a switch forced inside a turn
    (the one leaving is not staying)."""
    pkms, pivot = team['pkms'], team['pivot']
    if 0 <= pivot < len(pkms) and pkms[pivot].get('alive'):
        return tuple(place for place in range(len(pkms)) if place != pivot)
    return tuple(range(len(pkms)))


def struggling(state):
    """Whether the player's active has no move left to use: its action 0 is Struggle then (``BattleEnv.action_mask``),
    whatever the slots of its set are called."""
    team = state['my_team']
    return team['pivot'] >= 0 and not any(team.get('masks', {}).get('move') or ())


def relabel_state(state, relabel):
    """The observation under a renaming: a new dictionary (the field and the round are shared, nothing is changed)."""
    mine, foe = state['my_team'], state['foe_team']
    return dict(state, my_team=_team(mine, relabel.mine, relabel.my_moves),
                foe_team=_team(foe, relabel.foe, relabel.foe_moves))


def _team(team, to, sets):
    old = team['pkms']
    new = [None] * len(old)
    for place, info in enumerate(old):
        info = dict(info)
        info['id'] = to[place]
        slots = info.get('moves') or ()
        if len(slots) != SLOTS:                      # the engine gives every Pokemon four move slots (``lib.read_team``)
            raise ValueError('a Pokemon with %d move slots: the engine gives four' % len(slots))
        info['moves'] = _place([dict(entry) for entry in slots], sets[place])
        new[to[place]] = info
    pivot = team['pivot']
    out = {'pkms': new, 'pivot': to[pivot] if pivot >= 0 else -1}
    if 'masks' in team:
        masks = team['masks']
        move = sets[pivot] if pivot >= 0 else tuple(range(SLOTS))      # the names of the active's move slots
        if len(masks['move']) != SLOTS or len(masks['z']) != SLOTS:
            raise ValueError('masks of %d and %d move slots: the engine gives four' % (len(masks['move']), len(masks['z'])))
        out['masks'] = {'switch': masks['switch'], 'mega': masks['mega'],
                        'move': _place([bool(entry) for entry in masks['move']], move),
                        'z': _place([bool(entry) for entry in masks['z']], move)}
    return out


def relabel_memory(memory, relabel):
    """A copy of the ``Memory`` of ``ai.neural.encode`` under a renaming: what it keeps by place is renamed,
    the rest is as it was.  The memory given is left as it was."""
    out = copy.deepcopy(memory)
    out.my_turns = _place(memory.my_turns, relabel.mine)
    out.foe_turns, out.foe_entries = _place(memory.foe_turns, relabel.foe), _place(memory.foe_entries, relabel.foe)
    mine, foe = memory.seen_hp[:PLACES], memory.seen_hp[PLACES:]
    out.seen_hp = _place(mine, relabel.mine) + _place(foe, relabel.foe)
    first, second = memory.seen_pivots
    out.seen_pivots = (relabel.mine[first] if first >= 0 else -1, relabel.foe[second] if second >= 0 else -1)
    told, me, renamed = memory.told, memory.pid, encode.Told()
    renamed.rounds, renamed.told_of, renamed.weather, renamed.terrain = told.rounds, told.told_of, told.weather, told.terrain
    renamed.sides = dict(told.sides)

    def key(of):
        seat, place, rest = of[0], of[1], of[2:]
        return (seat, (relabel.mine if seat == me else relabel.foe)[place]) + tuple(rest)

    renamed.counts = dict((key(of), value) for of, value in told.counts.items())
    renamed.flinched = dict((key(of), value) for of, value in told.flinched.items())
    renamed.items = dict((key(of), value) for of, value in told.items.items())
    out.told = renamed
    return out


def relabelled(state, memory, relabel, encoder=None, in_turn=False):
    """``(x, ids, mask)`` of the observation ``state`` and the ``memory`` under a renaming, the long way."""
    encoder = encoder or encode.Encoder()
    renamed = relabel_state(state, relabel)
    x, ids = encoder.encode(renamed, None if memory is None else relabel_memory(memory, relabel))
    return x, ids, encode.mask_from_state(renamed, in_turn)


def relabel_x(x, relabel):
    """The features ``x`` (``[..., dim]``) under a renaming, the short way."""
    return np.asarray(x)[..., relabel.index()]


def relabel_ids(ids, relabel):
    """The ids (``[..., n_ids]``) under a renaming, the short way."""
    return np.asarray(ids)[..., relabel.id_index()]


def relabel_mask(mask, relabel, pivot=-1, struggle=False):
    """The action mask (``[..., 18]``) under a renaming: the action ``a`` is legal after it as its new id
    (``relabel.action_ids(pivot, struggle)``)."""
    return np.asarray(mask)[..., relabel.where_from(pivot, struggle)]


def restore(values, relabel, pivot=-1, struggle=False):
    """``values`` over the action ids under a renaming (logits, probabilities, scores: ``[..., 18]``), under
    the old names again."""
    return np.asarray(values)[..., relabel.action_ids(pivot, struggle)]
