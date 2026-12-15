"""``Game.get_state`` to the feature vectors the neural players are trained on.

The encoder reads nothing but the public observation, plus what a ``Memory``
made of earlier observations and public events.  Nothing hidden about the foe
goes in: its unrevealed moves, its item, its stats.  So a network trained on
these features can be used by an ordinary ``Player`` in the real game, where
``get_state`` is all there is.

The observation is made under the information contract (``engine/project.py``): of the other side it tells
only what the announcements, the visible effects and the public history leave.  ``MAPPING`` and ``MEAN`` say what
the encoder makes of the counts it is no longer told (the end of this text).

``Encoder.encode(state, memory)`` returns two vectors:

* ``x``   ``float32[dim]``: plain features, fixed layout (see ``Encoder.LAYOUT``);
* ``ids`` ``int64[n_ids]``: numbers of species, moves, items and abilities, meant
  for embedding tables (0 = not known).

A battle is a list for each side: six Pokemon in team order, mine first.  Every
Pokemon carries the same block of features (what is not known of a foe is zero),
its four move slots, and how its moves fare against the Pokemon the other side
has on the field.  Then come the field and the memory.

Static knowledge (base stats, move data) is looked up in tables built once from
``data/``.  The numbers of the species, moves, items and abilities are not made
here: they are written down in ``ai/neural/ids.py``, once and for every network,
because a network learns one embedding per number.  The encoder assembles plain
Python lists so that one observation is a few hundred list operations.

The mapping (``MAPPING``)
-------------------------
A seat is no longer told how long a foe sleeps, the count of its confusion or of the trap it is in, the blood
left in its substitute, or its item before an announcement names it.  A network learns one meaning per input:
fed a zero for a sleeping foe's turns or a quarter for a confusion of three, it would read them as "about to
wake" and "one round of confusion left".  So the count that is not told is filled with the mean that feature
had in three records of the engine's baseline (``engine/random``, ``engine/alpha`` and ``engine/beta``, made
before the projection; 926,154 decision points of 4,200 games) while the status was on -- of the truth, of
every Pokemon of the other side (the table is in ``docs/INFORMATION_CONTRACT.md``):

    sleep (a foe asleep, its turns not told)                               0.2535   29,612 points
    confusion                                                              0.4889    7,549
    partially trapped                                                      0.7734    8,242
    substitute (its blood over a quarter of the estimated HP)              0.8314   12,519
    curse, magnet rise, smack down                                         1.0
    every other volatile status                                            0.25     (a count of 1: what the flag says)

A status the records never showed is fed as the flag says.  What is counted in the open keeps its formula:
taunt, encore, disable, embargo and heal block (``engine.project.LEFT``) as the observation tells the count.
The item of a foe has three states in the observation -- ``'unrevealed'``, a name, gone (``None``) -- and what
the announcements named of it is kept by the ``Memory`` (``engine.project.Told``: the engine's own ledger of
what was told, told of the same events).  The seat's own side is told whole and encoded as it always was.

``MAPPING`` is the version of these rules: a checkpoint keeps it in its meta, and so does the first line of a
record of ``tools/equivalence.py``.  Networks trained before it (no version in their meta) were trained on
counts as the truth made them.
"""
import math

import numpy as np

from data.moves import Moves
from data.pokedex import pokedex
import engine.ids as const
from engine.queries import Attr_dict, Attr_Mat

from engine.queries import calc_stat_lv

from engine.project import LEFT, Told
from ai.neural.env import MEGA, MOVE, N_ACTIONS, SWITCH, Z_MOVE

TYPES = sorted(name for name in Attr_dict if name != 'NoAttr')
TYPE_INDEX = dict((name, i) for i, name in enumerate(TYPES))
STATUSES = (None, 'brn', 'slp', 'tox', 'psn', 'par', 'frz')
STAGES = ('atk', 'def', 'spa', 'spd', 'spe', 'evasion', 'accuracy', 'ct')
STAGE_INDEX = dict((name, i) for i, name in enumerate(STAGES))
VSTATUS = ('substitute', 'confusion', 'taunt', 'protect', 'encore', 'disable', 'torment', 'leechseed', 'attract',
           'nightmare', 'curse', 'ingrain', 'aquaring', 'yawn', 'focusenergy', 'flinch', 'charge', 'lockon',
           'embargo', 'healblock', 'magnetrise', 'telekinesis', 'smackdown', 'partiallytrapped', 'cantescape',
           'roost', 'destinybond', 'mustrecharge')
VSTATUS_INDEX = dict((name, i) for i, name in enumerate(VSTATUS))
PROTECTS = ('protect', 'spikyshield', 'kingsshield', 'banefulbunker', 'endure')
SIDE_CONDITIONS = ('spikes', 'stealthrock', 'toxicspikes', 'stickyweb', 'reflect', 'lightscreen', 'auroraveil',
                   'safeguard', 'mist', 'tailwind', 'luckychant', 'wideguard', 'quickguard', 'matblock',
                   'craftyshield')
PSEUDO_WEATHER = ('trickroom', 'magicroom', 'wonderroom', 'gravity', 'fairylock', 'mudsport', 'watersport',
                  'iondeluge')
WEATHERS = (None, 'RainDance', 'sunnyday', 'hail', 'Sandstorm')
TERRAINS = (None, 'psychicterrain', 'electricterrain', 'mistyterrain', 'grassyterrain')
# What the encoder makes of what a seat is no longer told of the other side (the module's text): the version, and
# the mean of every feature over the baseline records while the status was on.  A volatile status that is not in
# ``COUNTED`` is fed ``MEAN[name]``, or ``A_FLAG`` when the records never showed it.
MAPPING = 1
COUNTED = frozenset(LEFT)
MEAN = {'sleep': 0.2535, 'confusion': 0.4889, 'partiallytrapped': 0.7734, 'substitute': 0.8314,
        'curse': 1.0, 'smackdown': 1.0}
A_FLAG = 0.25

# the type multiplier of a damaging move, and log2 of it over 3
EFFECT = {0.0: -1.0, 0.25: -2.0 / 3, 0.5: -1.0 / 3, 1.0: 0.0, 2.0: 1.0 / 3, 4.0: 2.0 / 3}
NONE, PLAIN, MEGA_EVOLUTION, Z_USED, SWITCHED = range(5)      # what a side did in a turn

MOVE_FEATS = 9            # revealed, pp, physical, special, power, accuracy, priority, stab, type effect
MEM_FEATS = 24            # length of ``Memory.features``
MON_FEATS = 6 + 2 + len(TYPES) + 3 + 1 + 6 + 2 + 1 + 1 + len(STATUSES) + 1 + len(STAGES) + len(VSTATUS) \
    + 4 + 4 + 4 + 4 * MOVE_FEATS + 2
SUMMARY_FEATS = 24
FIELD_FEATS = 2 * (len(WEATHERS) + 1) + len(PSEUDO_WEATHER) + 2 * len(SIDE_CONDITIONS) + 1

_STAT_KEYS = ('atk', 'def', 'spa', 'spd', 'spe')
_STAT_MULTIPLIER = dict((lv, calc_stat_lv(lv)) for lv in range(-6, 7))


def _event(e):
    """``(actor, event, target, val)`` of an event, as ``BattleEnv`` or ``BattleLog`` keeps it."""
    if isinstance(e, dict):
        return e['actor'], e['event'], e['target'], e['val']
    return e[0], e[1], e[2], e[3]


def _side(actor):
    """The pid of the Pokemon or Player an event is about, or None."""
    if actor is None:
        return None
    owner = getattr(actor, 'player', None)
    return owner.pid if owner is not None else getattr(actor, 'pid', None)


class _Names(dict):
    """A name -> id table that also answers to a name with whitespace around it.

    Team sheets keep trailing blanks in move names (``'Substitute '`` in some
    presets); a name the table does not have gives 0.
    """

    def __missing__(self, name):
        hit = self.get(name.strip()) if isinstance(name, str) else None
        if hit is not None:
            self[name] = hit
        return hit or 0


def _first_of_the_data(entries, name_of):
    """``{name: entry}`` of what ``entries`` (the pokedex, the moves) holds: each name with the
    first entry that has it in the order of the data, blanks around a name not counted."""
    first = {}
    for key in sorted(entries):
        name = name_of(entries[key])
        if name and name not in first:
            first[name] = entries[key]
    return first


class Tables:
    """Ids and plain facts of every species, move, item and ability that has a number.

    The numbers are those of ``ai.neural.ids``: written down there once and only appended to, so
    that they mean the same to every network.  What the data knows and has no number yet is the
    unknown (0) here until ``python -m ai.neural.ids --write`` gives it one.
    """

    def __init__(self):
        # The numbers are imported here, not at the top of the module: the package's __init__
        # imports this module, and ``python -m ai.neural.ids`` would then load the lists twice.
        from ai.neural import ids
        pokemon = _first_of_the_data(pokedex, lambda dex: dex.get('name'))
        self.species = {}                       # name -> id (1..)
        self.base = [(0.0,) * 8]                # id -> six base stats (scaled), least and most HP at level 100
        for name in ids.SPECIES:
            self.species[name] = len(self.base)
            dex = pokemon.get(name)
            if dex is None:                     # the data no longer has it; the number stays
                self.base.append((0.0,) * 8)
                continue
            b = dex['baseStats']
            self.base.append((b['hp'] / 255.0, b['atk'] / 160.0, b['def'] / 160.0, b['spa'] / 160.0,
                              b['spd'] / 160.0, b['spe'] / 160.0, (2 * b['hp'] + 141) / 400.0,
                              (2 * b['hp'] + 204) / 400.0))
        moves = _first_of_the_data(Moves, lambda mv: (mv.get('name') or '').strip())
        self.moves = _Names()                   # name -> id (1..)
        self.move = [(None, (0.0, 0.0, 0.0, 1.0, 0.0), -1)]
        # id -> (name, (is physical, is special, power / 200, accuracy, priority / 3), type index)
        for name in ids.MOVES:
            mv = moves.get(name)
            self.moves[name] = len(self.move)
            if mv is None:                      # the data no longer has it; the number stays, as a move unknown
                self.move.append((name, (0.0, 0.0, 0.0, 1.0, 0.0), -1))
                continue
            acc = mv.get('accuracy')
            acc = acc / 100.0 if isinstance(acc, int) and not isinstance(acc, bool) else 1.0
            self.move.append((name, (float(mv['category'] == 'Physical'), float(mv['category'] == 'Special'),
                                     (mv.get('basePower') or 0) / 200.0, acc if acc < 1.0 else 1.0,
                                     (mv.get('priority') or 0) / 3.0),
                              TYPE_INDEX.get(mv.get('type'), -1)))
        self.move_effect = {}                   # (move id, defender types) -> (multiplier, log2 code)
        self.type_row = dict((name, Attr_Mat[Attr_dict[name]]) for name in TYPES)
        self.abilities = _Names()
        for i, name in enumerate(ids.ABILITIES):
            self.abilities[name.strip()] = i + 1
        self.items = _Names()
        for i, name in enumerate(ids.ITEMS):
            self.items[name.strip()] = i + 1

    def effect(self, move_id, defender):
        """``(type multiplier, log2 code)`` of move ``move_id`` against Pokemon of the types ``defender``."""
        hit = self.move_effect.get((move_id, defender))
        if hit is None:
            static, typ = self.move[move_id][1:]
            mult = 1.0
            if typ >= 0 and (static[0] or static[1]):         # a damaging move of a known type
                row = self.type_row[TYPES[typ]]
                attr = Attr_dict
                for name in defender:
                    column = attr.get(name)
                    if column is not None:
                        mult *= row[column]
            hit = self.move_effect[(move_id, defender)] = (mult, EFFECT.get(mult, 0.0))
        return hit


TABLES = None


def tables():
    """The static tables, built on first use."""
    global TABLES
    if TABLES is None:
        TABLES = Tables()
    return TABLES


def mask_from_state(state, in_turn=False):
    """``bool[18]``: the actions the player of ``state`` may take now, from the observation alone.

    It is what ``BattleEnv.action_mask`` gives for the same moment (the tests
    check that), so a ``Player`` in the real game can mask with it.
    """
    mask = np.zeros(N_ACTIONS, dtype=bool)
    pkms = state['my_team']['pkms']
    pivot = state['my_team']['pivot']
    if in_turn or not 0 <= pivot < len(pkms) or not pkms[pivot]['alive']:
        # the lead (no pivot yet), a replacement after a faint, or a switch forced inside a turn:
        # the living Pokemon that are not the one on the field
        for slot, info in enumerate(pkms):
            mask[SWITCH + slot] = bool(info['alive']) and slot != pivot
        return mask
    masks = state['my_team']['masks']
    n = min(len(pkms[pivot]['moves']), len(masks['move']), len(masks['z']))
    usable = [i for i in range(n) if masks['move'][i]]
    if not usable:
        mask[MOVE] = True                          # Struggle: and switching out is still allowed
    for i in usable:
        mask[MOVE + i] = True
        if masks['mega']:
            mask[MEGA + i] = True
        if masks['z'][i]:
            mask[Z_MOVE + i] = True
    if masks['switch']:
        for slot, info in enumerate(pkms):
            mask[SWITCH + slot] = bool(info['alive']) and slot != pivot
    return mask


class Memory:
    """What one player remembers of a battle beyond the current observation.

    Fed with the public events of the battle (``feed``), it tells at every
    decision what the observation alone does not: how long the Pokemon on the
    field have been there and how often the foe's was brought in, who was faster
    last turn, how much either active lost last turn, what both sides did last
    turn, whether either side spent its Z move or its Mega Evolution, and what
    the announcements named of the foe's items (``foe_item``).
    """

    def __init__(self, pid):
        self.pid = pid
        self.reset()

    def reset(self):
        self.told = Told()                          # what the announcements named of the items (the engine's ledger)
        self.turn = []                              # moves used since the last 'round' event: (mine, move name)
        self.rounds = 0                             # 'round' events seen
        self.pending = False                        # a turn ended since the features were last read
        self.came_in = False                        # the foe changed its active in the turn that just ended
        self.my_turns = [0] * 6                     # turns ended with this Pokemon of mine on the field
        self.foe_turns = [0] * 6
        self.foe_entries = [0] * 6                  # times the foe's Pokemon was brought in after the lead
        self.foe_switches = 0                       # turns in a row in which the foe changed its active
        self.foe_protects = 0                       # turns in a row in which the foe's active protected
        self.foe_z = False
        self.foe_mega = False
        self.my_z = False                           # the Z move and the Mega Evolution are one per battle
        self.my_mega = False
        self.faster = None                          # did I move first in the last turn that tells?
        self.lost = [0.0, 0.0]                      # HP either active lost in the last turn (fractions)
        self.last = [NONE, NONE]                    # what either side did in the last turn
        self.last_move = [0, 0]                     # move ids of the last moves either side used
        self.seen_hp = [None] * 12                  # HP fractions after the last decision: mine, then the foe's
        self.seen_pivots = (-1, -1)
        self.flags = [[False, False, False, False], [False, False, False, False]]   # switched / mega / Z / protected

    @property
    def foe_item(self):
        """foe slot -> ``[item id, known, gone]``: what the announcements named of the items of the foe's Pokemon.
        The rules are the engine's (``engine.project.Told``), the ones the projection reads: an event that makes
        no text tells nothing (Frisk's ``identify``, Incinerate's ``burn_item``, a berry eaten)."""
        items = tables().items
        foe = 1 - self.pid
        return dict((slot, [items[name], 1.0, 0.0 if held else 1.0])
                    for (seat, slot), (held, name) in self.told.items.items() if seat == foe and name)

    # ---------------------------------------------------------------- events
    def feed(self, events):
        """Take note of public events; they may come whole turns at a time or piece by piece."""
        me = self.pid
        for e in events:
            actor, event, target, val = _event(e)
            self.told.note(actor, event, target, val,
                           e['logType'] if isinstance(e, dict) and 'logType' in e else const.logType.common)
            if event == 'round':
                self.rounds += 1
                if self.rounds > 1:                 # the events before the first round are the leads
                    self._close_turn()
                else:
                    self.flags = [[False] * 4, [False] * 4]
                self.turn = []
                continue
            side = _side(actor)
            if side is None:
                continue
            index = 0 if side == me else 1
            flags = self.flags[index]
            if event == 'use':
                self.turn.append((index, val))
            elif event == 'switch':
                flags[0] = True
            elif event == 'mega':
                flags[1] = True
            elif event == 'zmove':
                flags[2] = True
            elif event in PROTECTS:
                flags[3] = True

    def _close_turn(self):
        mine_flags, foe_flags = self.flags
        for index, flags in enumerate(self.flags):
            if flags[0]:
                kind = SWITCHED
            elif flags[2]:
                kind = Z_USED
            elif flags[1]:
                kind = MEGA_EVOLUTION
            else:
                kind = PLAIN if any(i == index for i, _ in self.turn) else NONE
            self.last[index] = kind
        self.foe_z = self.foe_z or foe_flags[2]
        self.foe_mega = self.foe_mega or foe_flags[1]
        self.my_z = self.my_z or mine_flags[2]
        self.my_mega = self.my_mega or mine_flags[1]
        moves_of, move = tables().moves, tables().move
        # who was faster: who used the first move, when both used one of the same priority
        first = [None, None]
        for index, name in self.turn:
            mid = moves_of[name]
            if mid:
                self.last_move[index] = mid
                if first[index] is None:
                    first[index] = move[mid][1][4]
        self.faster = (self.turn[0][0] == 0) if first[0] is not None and first[0] == first[1] else None
        self.foe_switches = self.foe_switches + 1 if foe_flags[0] else 0
        self.foe_protects = self.foe_protects + 1 if foe_flags[3] else 0
        self.came_in = foe_flags[0]
        self.flags = [[False, False, False, False], [False, False, False, False]]
        self.pending = True

    # ---------------------------------------------------------------- features
    def features(self, state):
        """``MEM_FEATS`` numbers: what this player remembers at the decision ``state`` is for.

        Called once per decision; a second call for the same decision gives the same.
        """
        mine, foe = state['my_team'], state['foe_team']
        my_pivot, foe_pivot = mine['pivot'], foe['pivot']
        hp = [pkm['hp_perc'] for pkm in mine['pkms']] + [pkm['hp_perc'] for pkm in foe['pkms']]
        lost = self.lost                       # of the last ended turn, unless one ended since the last decision
        if self.pending:
            if my_pivot >= 0:
                self.my_turns[my_pivot] += 1
            if foe_pivot >= 0:
                self.foe_turns[foe_pivot] += 1
                if self.came_in:
                    self.foe_entries[foe_pivot] += 1
            # what an active lost in the turn is known only if it was already there at the last decision
            lost = [0.0, 0.0]
            if my_pivot >= 0 and self.seen_pivots[0] == my_pivot and self.seen_hp[my_pivot] is not None:
                lost[0] = max(0.0, self.seen_hp[my_pivot] - hp[my_pivot])
            if foe_pivot >= 0 and not self.came_in and self.seen_pivots[1] == foe_pivot \
                    and self.seen_hp[6 + foe_pivot] is not None:
                lost[1] = max(0.0, self.seen_hp[6 + foe_pivot] - hp[6 + foe_pivot])
        self.lost = lost
        self.seen_hp = hp
        self.seen_pivots = (my_pivot, foe_pivot)
        self.pending = False
        faster = self.faster
        my_turns = self.my_turns[my_pivot] if my_pivot >= 0 else 0
        foe_turns = self.foe_turns[foe_pivot] if foe_pivot >= 0 else 0
        out = [
            my_turns * 0.1 if my_turns < 20 else 2.0,
            foe_turns * 0.1 if foe_turns < 20 else 2.0,
            self.foe_switches / 3.0 if self.foe_switches < 6 else 2.0,
            self.foe_protects / 3.0 if self.foe_protects < 6 else 2.0,
            1.0 if faster is True else 0.0, 1.0 if faster is False else 0.0,
            lost[0], lost[1],
        ]
        for kind in (NONE, PLAIN, MEGA_EVOLUTION, Z_USED, SWITCHED):
            out += [1.0 if self.last[0] == kind else 0.0, 1.0 if self.last[1] == kind else 0.0]
        out += [1.0 if self.foe_z else 0.0, 1.0 if self.foe_mega else 0.0,
                1.0 if self.my_z else 0.0, 1.0 if self.my_mega else 0.0,
                sum(1 for pkm in mine['pkms'] if not pkm['alive']) / 5.0,
                sum(1 for pkm in foe['pkms'] if not pkm['alive']) / 5.0]
        return out


class Encoder:
    """``Game.get_state`` to ``(x, ids)``.  One instance serves any number of players."""

    LAYOUT = (
        'for each side (mine first): six Pokemon in team order, each %d numbers:' % MON_FEATS,
        '  6 base stats | 2 max HP (least and most; mine: the true one twice) | %d types' % len(TYPES),
        '  | ability known | item known | item gone | HP fraction',
        '  | 5 stats without their stages (mine only) | stats known | gender M, F | weight | level',
        '  | 7 status | status turns | 8 stat stages | %d volatile statuses' % len(VSTATUS),
        '  | alive | on the field | can switch | can Mega Evolve (pivot only)',
        '  | 4 usable | 4 can Z (pivot only)',
        '  | 4 move slots x %d: revealed, pp, physical, special, power, accuracy, priority, stab, ' % MOVE_FEATS,
        '    type effect against the opposing active',
        '  | turns on the field | times brought in (the foe only)',
        'then %d: how hard each Pokemon can hit the opposing active, and how hard that active hits it' % SUMMARY_FEATS,
        'then %d: weather, terrain, pseudo weather, both sides\' conditions, round' % FIELD_FEATS,
        'then %d: what the player remembers' % MEM_FEATS,
        'ids: per Pokemon its species, ability, item and 4 moves; then the last moves of both actives',
    )
    DIM = 12 * MON_FEATS + SUMMARY_FEATS + FIELD_FEATS + MEM_FEATS
    N_IDS = 12 * 7 + 2

    def __init__(self):
        self.t = tables()
        self.dim = self.DIM
        self.n_ids = self.N_IDS

    def encode(self, state, memory=None):
        """``(x, ids)`` of the observation ``state``; ``memory`` adds what was remembered."""
        t = self.t
        base, move, species, abilities, items, moves_of = (t.base, t.move, t.species, t.abilities, t.items, t.moves)
        effect, log2 = t.effect, math.log2
        type_index = TYPE_INDEX
        out, ids = [], []
        mine, foe = state['my_team'], state['foe_team']
        my_pivot, foe_pivot = mine['pivot'], foe['pivot']
        masks = mine['masks']
        masks_move, masks_z = masks['move'], masks['z']
        n_masks = min(len(masks_move), len(masks_z))
        foe_active = foe['pkms'][foe_pivot] if foe_pivot >= 0 else None
        my_active = mine['pkms'][my_pivot] if my_pivot >= 0 else None
        foe_types = tuple(foe_active['type'] or ()) if foe_active else ()
        my_types = tuple(my_active['type'] or ()) if my_active else ()
        foe_item = memory.foe_item if memory is not None else {}
        remembered = memory.features(state) if memory is not None else None    # counts the turn that ended
        if memory is None:
            my_turns = foe_turns = foe_entries = (0,) * 6
        else:
            my_turns, foe_turns, foe_entries = memory.my_turns, memory.foe_turns, memory.foe_entries

        def threat(attacker_types, attacker_moves, defender_types):
            """Power x stab x type effect of the best damaging move of ``attacker_moves`` (0..3)."""
            best = 0.0
            for info_move in attacker_moves:
                name = info_move.get('name')
                if name is None or name == 'unrevealed':      # an unrevealed move of the foe
                    continue
                mid = moves_of[name]
                if mid:
                    static, typ = move[mid][1:]
                    if static[0] or static[1]:
                        stab = 1.5 if typ >= 0 and TYPES[typ] in attacker_types else 1.0
                        best = max(best, static[2] * stab * effect(mid, defender_types)[0])
            return best

        for is_me, team, pivot, opp_types in ((True, mine, my_pivot, foe_types), (False, foe, foe_pivot, my_types)):
            for slot, info in enumerate(team['pkms']):
                on_field = slot == pivot
                sid = species.get(info.get('name'), 0)
                ids.append(sid)
                row = base[sid]
                out += row[:6]
                if is_me:
                    top = (info.get('maxhp') or 0) * 0.0025
                    out += (top, top)
                else:
                    out += row[6:]
                types = info.get('type') or []
                type_set = set(type_index[name] for name in types if name in type_index)
                one_hot = [0.0] * 18
                for i in type_set:
                    one_hot[i] = 1.0
                out += one_hot
                ability = info.get('ability')
                ids.append(abilities[ability] if ability and ability != 'unrevealed' else 0)
                item = info.get('item')
                if is_me:
                    ids.append(items[item] if item else 0)
                    out += (1.0, 1.0, 1.0 if item is None else 0.0)      # ability known, item known, item gone
                else:
                    # three states in the observation ('unrevealed', a name, gone), united with what was announced
                    seen = foe_item.get(slot, (0, 0.0, 0.0))
                    if item == 'unrevealed' or 'item' not in info:       # nothing is told: what was announced is
                        known, gone, item_id = seen[1], seen[2], seen[0]
                    elif item is None:                                    # gone: which one, if that was told
                        known, gone, item_id = seen[1], 1.0, seen[0]
                    else:                                                 # named, and held
                        known, gone, item_id = 1.0, 0.0, items[item]
                    ids.append(item_id)
                    out += (1.0 if ability and ability != 'unrevealed' else 0.0, known, gone)
                hp = info.get('hp_perc') or 0.0
                out.append(hp if 0.0 <= hp <= 1.0 else (0.0 if hp < 0.0 else 1.0))
                stage = info.get('stat_lv') or {}
                if is_me:
                    get = stage.get
                    for key in _STAT_KEYS:
                        raw = (info.get(key) or 0) / _STAT_MULTIPLIER.get(get(key) or 0, 1.0)
                        out.append(log2(raw) * 0.1 if raw > 0.5 else 0.0)
                    out.append(1.0)
                else:
                    out += (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)                    # the foe's stats are not known
                gender = info.get('gender')
                out += (1.0 if gender == 'M' else 0.0, 1.0 if gender == 'F' else 0.0,
                        log2(1.0 + (info.get('weight') or 0.0)) * 0.1, (info.get('lv') or 100) * 0.01)
                status = [0.0] * len(STATUSES)
                status[STATUSES.index(info['status']) if info.get('status') in STATUSES else 0] = 1.0
                out += status
                turns = info.get('status_turn') or 0
                if is_me or turns or info.get('status') != 'slp':
                    out.append(turns * 0.25 if 0 <= turns <= 4 else (1.0 if turns > 4 else 0.0))
                else:
                    out.append(MEAN['sleep'])        # a sleeping foe: how long it sleeps is not told
                stage_block = [0.0] * len(STAGES)
                for key, value in stage.items():
                    if value:
                        i = STAGE_INDEX.get(key)
                        if i is not None:
                            stage_block[i] = value / 6.0 if -6 <= value <= 6 else (1.0 if value > 0 else -1.0)
                out += stage_block
                vs_block = [0.0] * len(VSTATUS)
                quarter = (info.get('maxhp') or 1) * 0.25 if is_me else (row[6] + row[7]) * 50.0
                for key, value in (info.get('vstatus') or {}).items():
                    if value:
                        i = VSTATUS_INDEX.get(key)
                        if i is not None:
                            if not is_me and key not in COUNTED:     # a flag is told: the mean of the count
                                vs_block[i] = MEAN.get(key, A_FLAG)
                            else:
                                vs_block[i] = value / quarter if key == 'substitute' else \
                                    (value if value < 4.0 else 4.0) * 0.25
                out += vs_block
                out += (1.0 if info.get('alive') else 0.0, 1.0 if on_field else 0.0)
                if is_me:
                    out += (1.0 if on_field and masks['switch'] else 0.0,
                            1.0 if on_field and masks['mega'] else 0.0)
                else:
                    out += (0.0, 0.0)
                slots = info.get('moves') or []
                n_slots = len(slots)
                if is_me:
                    # usable: by the engine's mask for the Pokemon on the field, by its pp for the others
                    out += [1.0 if (masks_move[i] if on_field and i < n_masks else
                                    i < n_slots and (slots[i].get('pp') or 0) > 0) else 0.0 for i in range(4)]
                    out += [1.0 if on_field and i < n_masks and masks_z[i] else 0.0 for i in range(4)]
                else:
                    out += (0.0,) * 8
                for i in range(4):
                    info_move = slots[i] if i < n_slots else None
                    if info_move is None:
                        mid = 0
                    else:
                        name = info_move.get('name')
                        mid = moves_of[name] if name != 'unrevealed' else 0
                    ids.append(mid)
                    if mid:
                        pp = (info_move.get('pp') or 0) / float(info_move.get('maxpp') or 1)
                        out.append(1.0)
                        out.append(pp if pp < 1.0 else 1.0)
                        out += move[mid][1]
                        out.append(1.0 if move[mid][2] in type_set else 0.0)
                        out.append(effect(mid, opp_types)[1])
                    else:
                        out += (0.0,) * MOVE_FEATS
                if is_me:
                    turns = my_turns[slot]
                    out += (turns * 0.1 if turns < 20 else 2.0, 0.0)
                else:
                    turns, entries = foe_turns[slot], foe_entries[slot]
                    out += (turns * 0.1 if turns < 20 else 2.0, entries / 3.0 if entries < 6 else 2.0)

        # how hard each Pokemon hits the other side's active, and how hard that active hits it
        foe_active_moves = foe_active['moves'] if foe_active else ()
        my_active_moves = my_active['moves'] if my_active else ()
        for team, active_types, active_moves in ((mine, foe_types, foe_active_moves),
                                                 (foe, my_types, my_active_moves)):
            for info in team['pkms']:
                best = threat(info.get('type') or (), info.get('moves') or (), active_types)
                out.append(best / 1.5 if best < 1.5 else 1.0)
            for info in team['pkms']:
                best = threat(active_types, active_moves, tuple(info.get('type') or ()))
                out.append(best / 1.5 if best < 1.5 else 1.0)

        env = state['env']
        weather, terrain = env['weather'], env['terrain']
        name = weather['name']
        if name == 'desolateland':
            name = 'sunnyday'
        elif name == 'primordialsea':
            name = 'RainDance'
        out += [1.0 if name == k else 0.0 for k in WEATHERS]
        remain = weather['remain'] or 0
        out.append(remain * 0.125 if 0 <= remain <= 8 else (1.0 if remain > 8 else 0.0))
        name = terrain['name']
        out += [1.0 if name == k else 0.0 for k in TERRAINS]
        remain = terrain['remain'] or 0
        out.append(remain * 0.125 if 0 <= remain <= 8 else (1.0 if remain > 8 else 0.0))
        pseudo = env['pseudo_weather']
        out += [(value * 0.2 if value < 5 else 1.0) if value else 0.0 for value in (pseudo.get(k) for k in PSEUDO_WEATHER)]
        pid = mine['pkms'][0]['belong']
        for side in (pid, 1 - pid):
            conditions = env['sidecond'][side]
            out += [(value * 0.125 if value < 8 else 1.0) if value else 0.0
                    for value in (conditions.get(k) for k in SIDE_CONDITIONS)]
        out.append(min(state['round'], 200) * 0.005)

        out += remembered if remembered is not None else [0.0] * MEM_FEATS
        ids += memory.last_move if memory is not None else [0, 0]
        return (np.fromiter(out, dtype=np.float32, count=len(out)),
                np.fromiter(ids, dtype=np.int64, count=len(ids)))

    def encode_all(self, state, memory=None):
        """``(x, ids, mask)``: the features and the action mask of the same observation."""
        return self.encode(state, memory) + (mask_from_state(state),)
