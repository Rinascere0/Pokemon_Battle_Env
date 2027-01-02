"""The turns of a battle, written once: an explicit state machine that stops at every request.

What asks for a decision
------------------------
Four kinds of points need one (``Request``): the leads (``LEAD``), the actions of a turn
(``TURN``), the Pokemon that comes in for one that fainted (``REPLACE``), and a switch the
engine forces inside a turn (``IN_TURN``: U-turn, Volt Switch, Baton Pass, Roar, Whirlwind,
Dragon Tail, Circle Throw, the Eject Button, the Red Card).  The engine used to ask for the
last kind by calling the game back (``game.call_switch``) from inside the move, with its own
stack half way through the turn.  It returns the request now (``Switch``): where the engine
goes on is kept as data with it, so a battle that stopped for such a switch is a battle at
rest, like one that waits for an action.  Nothing in here waits, sleeps or knows a thread.

Emergency Exit is of the last kind too, with a difference: its damage can land in the middle
of any effect, so the engine does not return a request from where it landed.  ``damage`` (engine/mon.py)
marks the Pokemon (``to_give_way``) and the flow asks for the switch where the engine is next
at rest: after the move (all its hits and what follows them), after the effects of the end
of the turn, after the switch that brought it in.  That is the rule as well: it used to give
way where the damage landed.

How it is driven
----------------
* The whole battle, a request at a time: ``begin()``, then ``submit(actions)`` for whatever
  ``pending`` is, until ``done`` (through ``engine.battle.Battle``, which ``ai.neural.env.BattleEnv``
  drives; and ``Session`` in ``session/session.py``, which asks the seats and hands their answers in).
* A battle taken over where it stands, for the length of a turn: ``resume()`` puts the flow at the
  request for the actions of the turn, then ``submit`` and ``served`` as above, until the flow
  stands at the next such request or the battle is over (the strategy AI's simulations,
  ``ai/smart_ai/sim.py``: the field and the seats are the ones the AI makes up, and what both seats
  answer is its own hypothesis, handed to the flow as it is).

An action comes in as a player hands it in; a Z move is converted here, once, however it comes
in (one converted already, as the strategy AI's simulations hand theirs in, is kept).

A copy
------
``clone()`` is allowed at any request.  The copy has the field, the two teams, the place in
the turn and a generator of its own; it shares nothing the engine writes to.  What it shares
besides the definitions of the data is the events the log keeps of the battle so far: an event is
data (``engine.events``), its record is immutable and no log changes an event once it is told, so
the copy takes the events as they are; the lists of the log (the turns that are over and the one
being played) are the copy's own, to add to, one pointer a turn and one an event of the turn
being played.  What the copy's seats are is what the engine touches of a player (``_Seat``):
nothing is asked of them, their answers come through ``submit`` as anybody's do.

The copy is made by the shape of the state (see ``OF_A_MON`` and what follows it): a Pokemon, a
seat and the field say what they hold, and each of their containers is copied by its own copy
without walking what is in it.  It used to be made by walking every value of the battle (344 of
them, about a microsecond each): a copy of a battle at rest cost about 300 microseconds and
costs about 70 now; stopped inside a turn, about 310 and 85 to 90.  (A Pokemon holds nothing of
the battle's own since stage 2g, so nothing on a Pokemon is replaced by the copy's own.)  The
copy is the one the walk made: tests/test_engine_turn.py makes both from one battle at many
stops and holds that they agree in every value, in what is one object in the copy and in what
is shared with the battle.

A world made of what a seat knows
---------------------------------
``side_of(player)`` and ``field_like(field)`` are for a seat that makes a world of its own out of what it is
entitled to and plays the engine on it (the strategy AI, ``ai/smart_ai``): the seat's own side as a copy of a battle
would hold it, with nothing of the battle in it; and a field that says what an observation says of the field.  A copy
of the battle is not what such a seat is to have -- it holds everything, what the seat is not entitled to too -- and
the seat is not to copy the battle's objects itself either, which is what the strategy AI used to do.

What is not here yet
--------------------
* The state is still kept by the engine's own objects (``Pokemon``, ``Player``, ``Env``).  A
  Pokemon reaches nothing of the battle (stage 2g: what happens to it is asked with the log, the
  field and the seats, ``engine/mon.py``), but a seat still holds the log, the field and the
  game, and a copy is a copy of that graph.  What is shared is the definitions of the data (the
  move tables and what the dex says of a species) and what the log keeps of the battle so far.
  Each Pokemon keeps fifteen containers of its own, and a copy that shares nothing the engine
  writes to copies each of them: that is most of what a copy costs now (about 47 of the 70
  microseconds; the generator is another 15).
  An order of magnitude less is not to be had by copying better: the state would have to be
  represented differently.
* What a seat may do is not asked here.  An answer is checked by ``engine/actions.py`` -- the seat's
  own checks, and ``engine.battle.Battle`` before it hands a batch to the flow; the seats of a
  ``Session`` check their own before they hand them in.  The flow itself takes what it is given.
* Between the rounds nothing happens but what the flow does: a game of several battles (a
  session's thread), a round limit and an end from outside are the drivers' to
  decide, each at its stop.
"""
import copy
import random
from types import BuiltinFunctionType, FunctionType


from engine.ids import ActionType, logType

from engine import queries
from engine.events import EventMon, EventSeat, emit
from engine.mon import mega_evolve
from engine.project import project

from engine.queries import gen_z_move
from engine.rules.items import MEGA_STONES as mega_stones

from engine.env import Env
from engine.pokemon import Pokemon
from ai.players import Player

LEAD, TURN, REPLACE, IN_TURN = 'lead', 'turn', 'switch', 'in_turn'
AFTER_EFFECT, AFTER_HIT = 'after the effect', 'after the hit'


class Request(object):
    """What the battle waits for.

    ``kind`` is ``LEAD`` (both seats send out their first Pokemon), ``TURN`` (both choose an
    action), ``REPLACE`` (the seats of ``seats`` send in a Pokemon for one that fainted) or
    ``IN_TURN`` (the one seat of ``seats`` sends in a Pokemon inside the turn).  ``id`` grows by
    one from request to request of the battle: an answer meant for an earlier request is not
    this one's.
    """
    __slots__ = ('kind', 'seats', 'id')

    def __init__(self, kind, seats, id):
        self.kind, self.seats, self.id = kind, tuple(seats), id

    def __repr__(self):
        return 'Request(%r, %r, %d)' % (self.kind, self.seats, self.id)


class _Frame(object):
    """Something that goes on once the switch made below it: ``go`` returns the next switch the
    engine needs, or None when this one is done."""
    __slots__ = ()


class AbilityBack(_Frame):
    """The move is over (a Mold Breaker user's damaging move switched the target's ability off):
    the target's ability is back in force.  What the ``finally`` of ``use_move`` did."""
    __slots__ = ('target', 'env')

    def __init__(self, target, env=None):
        self.target = target
        self.env = env

    def go(self, utils):
        self.target.ability = queries.ability_in_force(self.target, env=self.env)


class MoveFrame(_Frame):
    """A move that stopped for a switch: what is being resolved, which hit of how many, and
    whether the engine goes on after the effect (Roar: what follows the hit still has to run)
    or after the hit (U-turn, the Eject Button ...: the next hit, if any)."""
    __slots__ = ('point', 'user', 'target', 'move', 'env', 'players', 'last', 'i', 'count', 'self_destruct')

    def __init__(self, point, user, target, move, env, players, last, i, count, self_destruct):
        self.point, self.user, self.target, self.move = point, user, target, move
        self.env, self.players, self.last, self.i = env, players, last, i
        self.count, self.self_destruct = count, self_destruct

    def go(self, utils):
        if self.point == AFTER_EFFECT:
            again = utils.move_after_hit(self.user, self.target, self.move, self.env, self.players, self.last, self)
            if again is None:
                again = self.next_hits(utils)
        else:
            again = self.next_hits(utils)
        return again

    def next_hits(self, utils):
        return utils.move_hits(self.user, self.target, self.move, self.env, self.players, self.last,
                               self.i + 1, self.count, self.self_destruct)


class PursuitTail(_Frame):
    """U-turn and the like: the foe's Pursuit (a move of its own) stopped for a switch.  Once it
    is over the user gives way, as it would have right away -- unless the user has already left
    the field (its own Eject Button triggered on Pursuit's hit, pending issue 107: U-turn used to
    switch its side a second time)."""
    __slots__ = ('user', 'target', 'after', 'baton')

    def __init__(self, user, target, after, baton=False):
        self.user, self.target, self.after, self.baton = user, target, after, baton

    def go(self, utils):
        if self.user.alive:
            # The move is over and the user is replaced: what comes in (Intimidate, Trace) and
            # the player choosing it must meet the foe's real ability, not the one Mold Breaker ignored
            self.target.ability = queries.ability_in_force(self.target, env=self.after.env)
            if self.after.players[self.user.pid].get_pivot() is not self.user:
                return None                 # Eject Button already replaced the user on Pursuit's hit
            return (BatonPass if self.baton else UsersOwn)(self.user.pid, self.after)
        return None


class SwitchTail(_Frame):
    """A Pokemon gives way as its action and the foe answers with Pursuit, which stopped for a
    switch: the rest of ``Utils.switch`` follows (``Utils.switch_after_pursuit``)."""
    __slots__ = ('env', 'players', 'pkms', 'moves', 'first', 'foe')

    def __init__(self, env, players, pkms, moves, first, foe):
        self.env, self.players, self.pkms, self.moves = env, players, pkms, moves
        self.first, self.foe = first, foe

    def go(self, utils):
        return utils.switch_after_pursuit(self.env, self.players, self.pkms, self.moves, self.first, self.foe)


class Switch(object):
    """A switch the engine forces inside a turn, and where the engine goes on once it was made.

    ``seat`` is the seat that has to switch.  ``frames`` is what goes on after it, the outermost
    first: a move that stopped and what waited for that move.  ``go`` continues the engine with
    the switch made (or declined: nothing is switched and the engine goes on just the same) and
    returns the next switch it needs, if the place it stopped at asks for one right away.
    """
    __slots__ = ('seat', 'frames')

    def __init__(self, seat, *frames):
        self.seat, self.frames = seat, tuple(frames)

    def under(self, *outer):
        """The same switch, below what goes on once the place that asked is done (the outermost first)."""
        return type(self)(self.seat, *(tuple(outer) + self.frames))

    def go(self, utils):
        frames = self.frames
        try:
            while frames:
                again = frames[-1].go(utils)
                if again is not None:
                    return again.under(*frames[:-1])
                frames = frames[:-1]
        except BaseException:
            for frame in reversed(frames):        # what a ``finally`` did for every move that stopped
                if isinstance(frame, AbilityBack):
                    frame.go(utils)
            raise
        return None


class UsersOwn(Switch):
    """The switch a move makes its user make (U-turn, Volt Switch, Parting Shot, Baton Pass).  It is
    not made when another seat gives way to Emergency Exit over that move: by the rules the user stays
    then, and only what followed the switch goes on (``TurnFlow._exits_first``)."""


class BatonPass(UsersOwn):
    """Baton Pass: like ``UsersOwn``, and when the switch is made the outgoing Pokemon's stat stages
    and copyable volatile statuses are transferred to the replacement (``engine.mon.switch(..., boton=True)``)."""


class Then(_Frame):
    """A switch that was to be made before one of Emergency Exit came first: it is asked for once
    the switch above it was made."""
    __slots__ = ('switch',)

    def __init__(self, switch):
        self.switch = switch

    def go(self, utils):
        return self.switch


class _Seat(Player):
    """A seat of a copy: what the engine touches of a player, and nothing that decides."""

    def gen_action(self):
        raise RuntimeError('nobody is asked here: the answers of a copy come through submit()')

    def gen_switch(self, switch_type):
        raise RuntimeError('nobody is asked here: the answers of a copy come through submit()')


# What of a player the engine, the observation and this module read: a copy's seat has these and nothing else.
# tests/test_engine_turn.py fails when a player gets another attribute, so that it is decided there whether the
# engine reads it.
OF_A_PLAYER = ('name', 'pid', 'pkms', 'pivot', 'alive', 'mega', 'log', 'env', 'game')


class _Shell(object):
    """The game of a copy: what the engine, the log and what a seat is told of the battle (``engine.project``)
    touch of a ``Game``, tied to the copy's own objects.  Nothing is sent anywhere."""

    def __init__(self):
        self.players, self.env, self.log, self.utils = None, None, None, None
        self.Round, self.end, self.status, self.log_text = 0, False, 0, ''

    def send_log(self, text):
        self.log_text += text + '\n'

    def send_beat(self, beat):
        """A copy is shown to nobody: its log keeps no beats (``session/log.py``), so nothing comes here."""

    def get_state(self, pid):
        """What seat ``pid`` is told of the copy (``engine.project.project``): the dictionary ``Game.get_state``
        answers of a battle, the copy's log telling what was announced."""
        return project(self, pid)



_MISS = object()
# What a log keeps of the battle so far (BattleLog's names, then EventLog's): the turns that are over and the
# one being played.  No event in them changes once it is told (its record is immutable, and the logs only
# append), so a copy shares the events; the lists it takes as lists of its own, to add to.
KEPT_BY_A_LOG = ('total_logs', 'total_log_texts', 'log_text', 'log', 'turn', 'turns')
# What is copied as it is: the atoms, and the two records an event tells of a player and of a Pokemon
# (``engine.events``): immutable, and the same in the battle and in the copy.
_ATOMS = frozenset((str, bytes, int, float, bool, complex, type(None), EventMon, EventSeat))


def _copy_data(x, memo):
    """A deep copy of plain data, made whole: a dict, a list, a tuple or a set of it is built again
    from its items.  (``copy.deepcopy`` goes through its bookkeeping for every key and every number:
    with it a copy of the twelve Pokemon of a battle cost two milliseconds.)  An atom is kept as it
    is.  Anything else, and a container of another class than these four, is copied by
    ``copy.deepcopy`` with the same ``memo``.  So what the memo holds is shared, and what is one
    object in the battle is one object in the copy, exactly as in a deep copy.  A key of a dict is
    copied too when it is not a string: it may be a Pokemon, and the copy's dict is to be keyed by
    the copy's."""
    kind = type(x)
    if kind in _ATOMS:
        return x
    y = memo.get(id(x), _MISS)
    if y is not _MISS:
        return y
    if kind is dict:
        y = {}
        memo[id(x)] = y
        for key, value in x.items():
            y[key if type(key) is str else _copy_data(key, memo)] = (
                value if type(value) in _ATOMS else _copy_data(value, memo))
    elif kind is list:
        y = []
        memo[id(x)] = y
        for value in x:
            y.append(value if type(value) in _ATOMS else _copy_data(value, memo))
    elif kind is tuple:
        y = tuple(value if type(value) in _ATOMS else _copy_data(value, memo) for value in x)
        memo[id(x)] = y
    elif kind is set or kind is frozenset:
        y = kind(value if type(value) in _ATOMS else _copy_data(value, memo) for value in x)
        memo[id(x)] = y
    else:
        return copy.deepcopy(x, memo)
    return y


def _blank(original, cls, memo):
    """An empty copy of ``original``, of the class ``cls``: in the memo at once, so that what refers
    to it while it is filled in meets the copy and not a second copy of its own.  ``cls`` is a class
    of plain objects: all an instance has is its ``__dict__``, which the caller fills in."""
    y = object.__new__(cls)
    y.__dict__ = {}
    memo[id(original)] = y
    return y


def _copy_of(rng):
    """A generator that goes on where ``rng`` is: a copy of the battle's own, or (when the
    battle draws from the module's ``random``, as the arena's battles do) a generator of its own
    that starts from where the module's is."""
    if rng is random:
        mine = random.Random()
        mine.setstate(random.getstate())
        return mine
    if isinstance(rng, random.Random):
        mine = type(rng).__new__(type(rng))       # a subclass keeps its ways and what it holds
        random.Random.__setstate__(mine, random.Random.__getstate__(rng))
        for name, value in vars(rng).items():
            setattr(mine, name, copy.deepcopy(value))
        return mine
    return copy.deepcopy(rng)


# ---------------------------------------------------------------- the shape of the state
# What a battle is made of as the engine writes it (engine/pokemon.py, engine/mon.py, ai/players.py, engine/env.py).
# A copy is made by this (``TurnFlow.clone``).  For a Pokemon, a seat and the field it says, attribute by
# attribute, whether it is a value; a container of the part's own, copied by its own copy without walking what
# is in it; a container that may be one object on two parts, copied once; the data table's, shared with the
# battle as the move table's dicts are; or (a seat only) one of the battle's own objects, for which the copy's
# own stands in.  An
# attribute of a name that is not here is copied by the walk (``_copy_data``), as everything was before: what
# is put on a part beyond its shape is copied as it always was.  tests/test_engine_turn.py fails when the
# engine gives a part an attribute this does not name, and when it hands a container from one part to another
# under a name that is not copied once.
#
# What is in a container is what the engine puts there (numbers, names, the move table's dicts): a container
# of the battle's own is copied as its own ``copy``, which keeps what is in it as it is.  tests/test_engine_turn.py
# holds that at every stop it compares: nothing but values (and the move table's dicts in a team's moves) is in
# any of them; anything else would be one object on the copy and on the battle.

# A Pokemon: what it is, kept as it is (what ``__init__`` gives it, ``pkm_id`` and ``pid`` among it: where it
# sits, as values; and what a stat calculation leaves on it: the seven last).  A Pokemon holds nothing of the
# battle itself (stage 2g): no seat, no log, no field, so nothing on it is to stand in for another's.
MON_VALUE = ('name', 'base_name', 'gender', 'nature', 'lv', 'base_item', 'item', 'used_item', 'base_ability',
             'current_ability', 'ability', 'ability_revealed', 'base_weight', 'weight', 'can_evo', 'maxHP', 'HP',
             'status', 'status_turn', 'used_move', 'last_move', 'transform', 'trap_move', 'metronome',
             'protect_move', 'protect_turn', 'unburden', 'flash_fire', 'lock_move', 'lock_round', 'encore_move',
             'choice_move', 'disable_move', 'charge', 'charge_round', 'multi_count', 'off_field', 'alive', 'retalitate',
             'can_gen_action', 'can_gen_move', 'truant_loaf', 'can_switch', 'switch_on', 'just_switched', 'focus_punch',
             'perish_count', 'bide_damage', 'to_switch', 'to_give_way', 'activate',
             'turn', 'pkm_id', 'pid', 'Atk', 'Def', 'Satk', 'Sdef', 'Spe', 'Eva', 'Acc')
# Containers the engine writes to, each the Pokemon's own and nobody else's: copied.
MON_OWN = ('vstatus', 'base_stats', 'evs', 'ivs', 'move_mask', 'z_mask', 'round_dmg', 'future', 'stat_lv', 'attr')
# Containers that may be shared between a Pokemon and what it keeps of itself in ``base_info`` (Transform copies
# ``moves``, ``move_infos``, ``pp``, ``maxpp`` and ``attr`` into independent lists since R6-a #38, while keeping
# its original lists and ``stats`` in ``base_info``).  Copied once, through the memo.
MON_ONCE = ('moves', 'move_infos', 'pp', 'maxpp', 'stats')
# The dex's: shared with the battle, as the move table's dicts in ``move_infos`` are.
MON_TABLE = ('sp', 'base_attr')
# Kept as they are while they hold what the engine usually has them hold (a move of the Pokemon's own list;
# nothing), copied by the walk when they hold more: a move that is not one of its own (a Z move was made of
# it; Struggle), a Pokemon of the battle (what traps it).
MON_RARE = ('next_move', 'trap_user', 'attract_user')
# Copied by the walk when the Pokemon has it: it holds containers of the Pokemon's own, which are to meet
# their copies (they are in ``MON_ONCE``).
MON_WALKED = ('base_info',)
OF_A_MON = frozenset(MON_VALUE + MON_OWN + MON_ONCE + MON_TABLE + MON_RARE + MON_WALKED)

# A seat of a copy (``_Seat``) has what the engine reads of a player (``OF_A_PLAYER``) and nothing else, as
# before: ``name``, ``pid`` and ``pivot`` are values; ``alive`` and ``mega`` are lists of the seat's own; ``pkms``
# is its team, the copies; ``log``, ``env`` and ``game`` are the battle's own.  Every name of ``OF_A_PLAYER`` is
# one of these four (tests/test_engine_turn.py fails when one is not).
SEAT_VALUE = ('name', 'pid', 'pivot')
SEAT_OWN = ('alive', 'mega')
SEAT_TEAM = ('pkms',)
SEAT_BATTLE = ('log', 'env', 'game')

# The field (``Env``): ``_rng`` is the copy's generator; ``side_condition`` is two dicts of numbers and
# ``pseudo_weather`` one, copied; ``slot_condition`` is two small dicts, one of which holds a dict at times
# (walked); the rest are values.  ``_outlet`` is a function (kept) or something else (walked).
OF_THE_FIELD = frozenset(('_rng', '_outlet', 'side_condition', 'slot_condition', 'real_weather', 'weather',
                           'weather_turn', 'pseudo_weather', 'terrain', 'terrain_turn', 'air_lock',
                           'neutralizing_gas', 'last_move', 'marks', 'loser'))

# The flow: ``game``, ``env``, ``log``, ``utils`` and ``players`` are the copy's own; ``pending`` is the
# request, made again; ``_to_switch`` is the seats that have to send in a Pokemon, the copies; ``_turn`` and
# ``_switch`` say where the engine is in a turn (walked: they name the moves and the Pokemon); the rest are
# values.
OF_A_FLOW = frozenset(('game', 'env', 'utils', 'log', 'players', 'stop_between_rounds', 'pending', 'done', '_id',
                        '_switch', '_turn', '_at', '_marks', '_to_switch'))


def _mon_copy(pkm, memo, walked):
    """A copy of a Pokemon by what it holds (``OF_A_MON``), in the memo at once.  What is not carried as the
    shape says is left to the walk: ``(the copy, the attribute, what the battle has)`` goes into ``walked``
    and is copied once the whole battle is, so that whatever it refers to meets its copy."""
    mine = object.__new__(type(pkm))
    memo[id(pkm)] = mine
    state = dict(vars(pkm))
    for name in MON_ONCE:
        value = state[name]
        copy = memo.get(id(value))
        if copy is None:
            copy = memo[id(value)] = value.copy()
        state[name] = copy
    for name in MON_OWN:
        state[name] = state[name].copy()
    left = []
    mine.__dict__ = state
    if 'base_info' in state:
        left.append('base_info')
    if state['trap_user'] is not None:
        left.append('trap_user')
    if state['future']:
        left.append('future')                        # copied as far as an empty list goes: what it holds is walked
    move = state['next_move']
    if move is not None and not any(move is own for own in state['move_infos']):
        left.append('next_move')                     # not one of its own moves: a Z move was made of it
    if not OF_A_MON.issuperset(state):
        left.extend(name for name in state if name not in OF_A_MON)
    old = vars(pkm)
    for name in left:
        walked.append((mine, name, old[name]))
    return mine


def _copy_place(x, memo):
    """A copy of where the engine is in a turn: ``_turn`` (a list) or ``_switch`` (a ``Switch`` with its
    frames).  What ``_copy_data`` makes of it (the plain data whole, everything else by ``copy.deepcopy``
    with the memo), but a frame or a switch of this module is copied slot by slot instead of through the
    bookkeeping of ``copy.deepcopy``: it took half the copy of a battle stopped in a turn.  What a frame
    names (a Pokemon, the field, the seats, a move of the table) meets its copy in the memo, as it did."""
    kind = type(x)
    if kind in _ATOMS:
        return x
    y = memo.get(id(x), _MISS)
    if y is not _MISS:
        return y
    if isinstance(x, (_Frame, Switch)):
        y = object.__new__(kind)
        memo[id(x)] = y
        for name in kind.__slots__:
            setattr(y, name, _copy_place(getattr(x, name), memo))
    elif kind is list:
        y = []
        memo[id(x)] = y
        for value in x:
            y.append(_copy_place(value, memo))
    elif kind is tuple:                               # as copy.deepcopy makes one: the same tuple when nothing in it
        y = tuple(_copy_place(value, memo) for value in x)   # moved; else a new one, in the memo as any copy is (a
        for old, new in zip(x, y):                    # tuple the battle holds twice is one tuple in the copy too)
            if old is not new:
                memo[id(x)] = y
                return y
        return x
    elif kind is dict:
        y = {}
        memo[id(x)] = y
        for key, value in x.items():
            y[key if type(key) is str else _copy_place(key, memo)] = _copy_place(value, memo)
    else:
        return _copy_data(x, memo)
    return y


def _field_state(mine, env, rng, memo, walked):
    """What the copy ``mine`` of the field holds, with ``rng`` for its generator.  The copy itself is in
    the memo already (an empty copy), so that a Pokemon copied before it meets it."""
    state = dict(vars(env))
    state['_rng'] = rng                             # never the module's random either: the copy draws from its own
    state['side_condition'] = [side.copy() for side in env.side_condition]
    state['slot_condition'] = [_copy_data(slot, memo) for slot in env.slot_condition]
    state['pseudo_weather'] = env.pseudo_weather.copy()
    outlet = state['_outlet']
    if outlet is not None and type(outlet) not in (FunctionType, BuiltinFunctionType):
        walked.append((mine, '_outlet', outlet))
    if not OF_THE_FIELD.issuperset(state):
        old = vars(env)
        for name in old:
            if name not in OF_THE_FIELD:
                walked.append((mine, name, old[name]))
    return state


def _seat_copy(old, new, memo, walked):
    """What the copy ``new`` of the seat ``old`` holds (``OF_A_PLAYER``), attribute by attribute as the walk
    set them."""
    state = vars(old)
    for name in OF_A_PLAYER:
        if name not in state:
            continue
        value = state[name]
        if name in SEAT_VALUE:
            setattr(new, name, value)
        elif name in SEAT_OWN:
            setattr(new, name, value[:])
        elif name in SEAT_TEAM:
            setattr(new, name, [memo[id(pkm)] for pkm in value])
        else:                                        # SEAT_BATTLE, every name that is left
            copy = memo.get(id(value), _MISS) if value is not None else None
            if copy is _MISS:                        # not one of this battle's: the walk copies it
                setattr(new, name, value)
                walked.append((new, name, value))
            else:
                setattr(new, name, copy)


def _flow_copy(flow, game, env, log, utils, players, memo, walked):
    """A copy of the flow by what it holds (``OF_A_FLOW``).  An attribute beyond the shape keeps its place with
    what the battle has, until the walk replaces it."""
    state = dict(vars(flow))
    state.update(game=game, env=env, log=log, utils=utils)
    state['players'] = tuple(players)
    memo[id(flow.players)] = state['players']         # what else holds the seats (a frame of the turn) holds this tuple
    request = flow.pending
    if request is not None:                         # as the walk made it: of the flow's own class, its seats the same tuple
        state['pending'] = Request(request.kind, request.seats, request.id)
    state['_to_switch'] = [memo[id(seat)] for seat in flow._to_switch]
    for name in ('_turn', '_switch'):
        value = state[name]
        if value is not None:
            state[name] = _copy_place(value, memo)
    new = object.__new__(type(flow))
    new.__dict__ = state
    if not OF_A_FLOW.issuperset(vars(flow)):
        old = vars(flow)
        for name in old:
            if name not in OF_A_FLOW:
                walked.append((new, name, old[name]))
    return new


def _z_move_converted(action, item=None):
    """The action as the engine takes it: a Z move is converted here, wherever the action comes from.  A
    player hands one in as the move it is made from; one converted already (the strategy AI's simulations
    convert theirs themselves) is kept as it is, and so is the caller's dict (a copy comes back when a move
    is converted)."""
    if action['type'] == ActionType.Z_Move and not action['item'].get('is_z_move'):
        action = dict(action)
        action['item'] = gen_z_move(action['item'], item)
    return action


def _cut_data(x, memo):
    """What ``_copy_data`` makes of ``x``, but a Pokemon that has no copy in ``memo`` is nothing instead of a copy of
    its own (``side_of``: a Pokemon of another side -- the one that traps it, one put on it beyond the shape -- has no
    copy to stand in for it, and the battle's own is not to be handed over).  Everything else is as ``_copy_data``
    makes it, through the same memo: what is one object there is one object here."""
    kind = type(x)
    if kind in _ATOMS:
        return x
    y = memo.get(id(x), _MISS)
    if y is not _MISS:
        return y
    if isinstance(x, Pokemon):
        memo[id(x)] = None
        return None
    if kind is dict:
        y = {}
        memo[id(x)] = y
        for key, value in x.items():
            y[key if type(key) is str else _cut_data(key, memo)] = (
                value if type(value) in _ATOMS else _cut_data(value, memo))
    elif kind is list:
        y = []
        memo[id(x)] = y
        for value in x:
            y.append(value if type(value) in _ATOMS else _cut_data(value, memo))
    elif kind is tuple:
        y = tuple(value if type(value) in _ATOMS else _cut_data(value, memo) for value in x)
        memo[id(x)] = y
    elif kind is set or kind is frozenset:
        y = kind(value if type(value) in _ATOMS else _cut_data(value, memo) for value in x)
        memo[id(x)] = y
    else:
        return copy.deepcopy(x, memo)
    return y


def side_of(player):
    """A seat's own side as the engine copies one, without a battle around it (``clone`` copies a whole battle).

    What comes back is a seat of a copy's class (``_Seat``) holding what the engine touches of a seat and
    nothing that is the battle's: ``name``, ``pid`` and ``pivot`` as they are, ``alive`` and ``mega`` lists of its
    own, ``pkms`` its Pokemon copied by what they hold (``OF_A_MON``), and no log, no field and no game -- there is
    none to stand in for, and to ask for one is an error.  Nothing of the battle the seat sits in is in it.  What a
    Pokemon holds of another one is cut, as there is no copy of that other one to point at: the Pokemon that traps
    it (``trap_user``; ``trap_move`` and the count of the trap stay, and the end of a turn goes by ``trap_user``, so
    whoever makes a world of this side points it at that world's foe again: ``ai.smart_ai.sim.link_traps``) and the
    one that aims a two-turn move at it (in ``future``).  Whatever else is beyond the shape is copied by the walk,
    as in a copy of a battle, with the dex's and the move table's shared, and a Pokemon of another side in it cut
    as well.

    A seat knows its own side whole.  This is that knowledge in the state the engine plays on, made by the engine:
    for a seat that makes a world of its own out of what it is entitled to (the strategy AI), which used to copy
    the live seat's objects itself.
    """
    memo, walked = {}, []
    pkms = [_mon_copy(pkm, memo, walked) for pkm in player.pkms]
    if walked:
        for pkm in player.pkms:                       # the dex's and the move table's are shared
            for definition in (pkm.sp, pkm.base_attr) + tuple(pkm.move_infos):
                memo.setdefault(id(definition), definition)
    for mine, name, value in walked:
        if name in ('trap_user', 'attract_user'):
            setattr(mine, name, None)             # the one on the other side: no copy of it to point at
        else:
            mine.__dict__[name] = _cut_data(value, memo)
    new = object.__new__(_Seat)
    new.__dict__ = {'name': player.name, 'pid': player.pid, 'pivot': player.pivot,
                    'alive': player.alive[:], 'mega': player.mega[:], 'pkms': pkms}
    return new


def field_like(field, rng=None, outlet=None):
    """The field an observation tells of, as a field of the engine's (``engine.observe.field_of`` the other way round):
    for a seat that makes a world of its own out of what it sees, as ``side_of`` is of its own side.

    The weather, the terrain, the side and slot conditions and the pseudo-weathers with what is left of them, in
    containers of the field's own.  What no observation tells is at its value of nothing: no Air Lock, no mark, nobody
    lost, and no weather behind an Air Lock -- the weather is the one the observation names, and when it names none
    nothing is left of a weather either (under an Air Lock the observation names none and still counts the turns of
    the weather the battle keeps behind it: a world made of that observation has no weather, where the battle has one).
    ``rng`` and ``outlet`` are the field's, as of a fresh field; whoever makes a world of it gives it its own.
    """
    mine = Env(rng, outlet)
    name = field['weather']['name']
    mine.weather = mine.real_weather = name
    mine.weather_turn = field['weather']['remain'] if name is not None else 0
    mine.terrain = field['terrain']['name']
    mine.terrain_turn = field['terrain']['remain']
    for told, side in zip(field['sidecond'], mine.side_condition):
        side.update(told)
    for told, slot in zip(field['slotcond'], mine.slot_condition):
        slot.update(told)
        if slot['Wish'] is not None:
            slot['Wish'] = dict(slot['Wish'])              # the engine counts a Wish down where it stands
        if slot.get('future') is not None:
            slot['future'] = dict(slot['future'])
    mine.pseudo_weather.update(field['pseudo_weather'])
    return mine


class TurnFlow(object):
    """The turns of one battle.

    ``game`` is whose ``players`` the seats look each other up in; ``env`` the field; ``players`` the two seats, by
    ``pid`` -- what the rules are given, as a Pokemon holds no seat of its own (stage 2g); ``utils`` the engine's
    functions (the game's own unless said otherwise).  The order in which the answers of a turn came in is the turn's own
    (``_turn``): it decides which side is first, and is never mistaken for the order of the seats.

    ``pending`` is the request the battle waits for, None when it waits for nothing: the battle
    is over (``done``: a side lost), or, with ``stop_between_rounds``, a round just ended and the
    driver decides whether the battle goes on (``next_round`` then).  With the flag off (the
    default) the flow goes from one request to the next by itself.

    ``_at`` says where in the turn the engine is (None between two turns).  Every step of
    ``_play`` is returned from before the next one goes on: each such place is one where the
    engine is at rest, and ``_proceed`` looks there for a Pokemon that has to give way.
    """

    def __init__(self, game, env, players, utils=None):
        self.game, self.env = game, env
        self.utils = game.utils if utils is None else utils
        self.log = self.utils.log
        seats = [None, None]
        for player in players:
            seats[player.pid] = player
        if None in seats:
            raise ValueError('a battle has two seats, 0 and 1')
        self.players = tuple(seats)
        self.stop_between_rounds = False
        self.pending = None
        self.done = False
        self._id = 0
        self._switch = None         # the switch the engine stopped for, inside a turn
        self._turn = None           # the turn being played: [players, moves, pkms, first, last, megas]
        self._at = None             # where in that turn the engine is
        self._marks = None          # the field's count of Emergency Exit marks looked at last (None: not looked yet)
        self._to_switch = []        # the players that have to send in a Pokemon for one that fainted

    # ---------------------------------------------------------------- the whole battle
    @property
    def round(self):
        return self.game.Round

    def begin(self):
        """The battle waits for the leads.  The teams are on the seats, the log and the field are reset."""
        self._ask(LEAD, (0, 1))

    def resume(self):
        """The battle goes on where it stands, and waits for the actions of a turn.

        The teams, the field and the round are whatever the seats, the field and the game hold: a battle played so far,
        taken over by a driver that starts from that position (the strategy AI's simulations start from one).  Nothing is
        reset and nothing is told to the log; the engine is at rest between two turns.
        """
        self._ask(TURN, (0, 1))

    def submit(self, actions, request_id=None):
        """Hand in the answers to ``pending`` and play on to the next stop.

        ``actions`` maps every seat of the request to its action (an engine action, as a player
        hands in: a Z move is converted here, one converted already is kept), in the order the
        seats answered: a side that has to switch answers with ``{'type': ActionType.Switch,
        'item': place}``.  For an ``IN_TURN`` request the flow makes the switch itself.  Nothing
        changes when the answers are not those of the pending request (a seat missing, a seat
        that was not asked, or ``request_id`` given and not the request's): a ``ValueError`` says
        so before anything is touched.
        """
        request = self.pending
        if request_id is not None and (request is None or request_id != request.id):
            raise ValueError('request %r is not pending (pending: %r)' % (request_id, request))
        pairs = self._take(actions)
        self.pending = None
        if request.kind == LEAD:
            self.utils.match_up(self.env, [player for player, _ in pairs], [action for _, action in pairs])
            self.game.Round = 1
            self._at = 'led'
            self._proceed()
        elif request.kind == TURN:
            self._open_turn(pairs)
            self._proceed()
        elif request.kind == REPLACE:
            self._replace(pairs)
        else:
            player, action = pairs[0]
            self.utils.check_switch(self.env, [player, self.players[1 - player.pid]], [action, None],
                                    check=False, baton=isinstance(self._switch, BatonPass))
            self._proceed()

    def served(self):
        """The switch of the pending ``IN_TURN`` request was made by somebody else (or declined:
        nothing is switched): the engine goes on."""
        if self.pending is None or self.pending.kind != IN_TURN:
            raise RuntimeError('no switch is waited for')
        self.pending = None
        self._proceed()

    def next_round(self):
        """The round after the one that ended (the flow stopped between rounds): the engine logs
        the round and waits for both seats' actions."""
        if self.pending is not None or self.done or self._at is not None:
            raise RuntimeError('no round just ended')
        emit(self.log, event='round', val=self.game.Round)
        self._ask(TURN, (0, 1))


    # ---------------------------------------------------------------- a copy
    def clone(self):
        """A copy of the battle at its request (see the module)."""
        memo = {}
        rng = _copy_of(self.env.rng)
        memo[id(self.env.rng)] = rng
        env = _blank(self.env, type(self.env), memo)          # an object: the engine's own class
        game = _Shell()
        memo[id(self.game)] = game
        players = [_blank(player, _Seat, memo) for player in self.players]
        log = _blank(self.log, type(self.log), memo)          # the driver's own class of log
        walked = []                    # what is beyond the shape of a part: (the copy, the attribute, what the battle has)
        for player in self.players:
            for pkm in player.pkms:
                _mon_copy(pkm, memo, walked)
        env.__dict__ = _field_state(env, self.env, rng, memo, walked)
        for old, new in zip(self.players, players):
            _seat_copy(old, new, memo, walked)
        if walked or self._turn is not None or self._switch is not None:     # something is to be walked:
            for player in self.players:                                     # the dex's and the move table's are shared
                for pkm in player.pkms:
                    for definition in (pkm.sp, pkm.base_attr) + tuple(pkm.move_infos):
                        memo.setdefault(id(definition), definition)
        kept = vars(self.log)
        # one attribute at a time: a dict made here for them would be put into the memo, and its address is
        # free again at once (a copy.deepcopy of a later object was handed it for a state of its own)
        log.__dict__ = dict((name, _copy_data(value, memo)) for name, value in kept.items()
                            if name not in KEPT_BY_A_LOG)
        for name in KEPT_BY_A_LOG:                       # the events the log keeps do not change any more (events are
            if name in kept:                             # data): they are shared, in lists of the copy's own to add to
                setattr(log, name, list(kept[name]))
        for name, value in list(vars(log).items()):      # an ``add`` installed on the log itself (the equivalence
            if callable(value) and callable(getattr(type(log), name, None)):   # tool's tap) stays with the original
                delattr(log, name)
        utils = type(self.utils)(log)
        memo[id(self.utils)] = utils
        game.players, game.env, game.log, game.utils = players, env, log, utils
        game.Round = self.game.Round
        game.end = getattr(self.game, 'end', False)
        game.status = getattr(self.game, 'status', 0)
        game.log_text = getattr(self.game, 'log_text', '')
        new = _flow_copy(self, game, env, log, utils, players, memo, walked)
        for mine, name, value in walked:             # now that everything it may refer to has its copy
            mine.__dict__[name] = _copy_data(value, memo)
        return new

    # ---------------------------------------------------------------- inside
    def _ask(self, kind, seats):
        self._id += 1
        self.pending = Request(kind, seats, self._id)

    def _take(self, actions):
        """``[(player, action), ...]``: the answers to the pending request, in the order the seats gave them."""
        request = self.pending
        if request is None:
            raise RuntimeError('the battle waits for nothing')
        if sorted(actions) != sorted(request.seats):
            raise ValueError('request %d is the answer of seats %s, not of %s'
                             % (request.id, list(request.seats), list(actions)))
        out = []
        for pid, action in actions.items():
            if not action:
                raise ValueError('seat %d handed in nothing' % pid)
            action = dict(action)                           # the caller's action is not rewritten
            seat = self.players[pid]
            pivot = seat.get_pivot() if seat.pivot >= 0 else None
            out.append((seat, _z_move_converted(action, pivot.item if pivot else None)))
        return out

    def _open_turn(self, pairs):
        players, moves = [player for player, _ in pairs], [action for _, action in pairs]
        env = self.env
        pkms = [players[0].get_pivot(), players[1].get_pivot()]
        pkms[0].prep(env, pkms[1], moves[0])
        pkms[1].prep(env, pkms[0], moves[1])
        self.utils.open_turn(pkms, moves, self.players)
        self._turn = [players, moves, pkms, None, None, None]
        self._at = 'order'

    def _play(self):
        """The turn from where it is on (``self._at``), to the switch the engine needs (the turn
        stops there: ``self._at`` says where) or to its end (``done``, ``self._to_switch``).

        After a step that may have dealt damage (a move, the effects of the end of the turn)
        ``_exits_first`` looks for a Pokemon that has to give way: a switch to ask for is returned and
        the turn stops there (``self._at`` says where it goes on); otherwise the next step goes on in
        the same call.  The steps that deal no damage return only what the engine asks for.
        """
        utils, env, seats = self.utils, self.env, self.players     # the seats by pid: what the rules are given
        if self._at == 'led':                       # the leads are in: one that came in below half gives way first
            self._at = 'first turn'
            return None
        if self._at == 'first turn':
            self._at = None
            self.utils.finish_turn(self.env, list(self.players))
            self._round_is_over()
            return None
        if self._at == 'replaced':                  # what was sent in for one that fainted is on the field
            self._at = 'settled'
            return None
        if self._at == 'settled':
            self._at = None
            self._replacements()
            return None
        if self._at == 'over':                      # the end of the turn was judged (``faints``)
            self._at = None
            self.env.step(self.players, self.log)
            self._replacements()
            return None
        turn = self._turn
        players, moves, pkms = turn[0], turn[1], turn[2]
        first, last = turn[3], turn[4]
        if self._at == 'order':
            # check if mega: it takes the stone in hand.  The mega flag was settled when the team
            # was loaded and the stone may have been knocked off since; without one the order is
            # played as the plain move.  (Magic Room, Klutz and Embargo blank ``item`` for the
            # turn, so the stone is read off ``base_item``.)
            megas = [None, None]
            for i in (0, 1):
                if moves[i]['type'] == ActionType.Mega:
                    if pkms[i].base_item in mega_stones:
                        megas[i] = True
                    else:
                        moves[i]['type'] = ActionType.Common
            first = utils.check_prior(env, pkms)            # calc priority for switch and mega
            last, turn[3], turn[4], turn[5] = 1 - first, first, 1 - first, megas
            self._at = 'first switch'
        if self._at == 'first switch':                      # handle switch actions first
            self._at = 'second switch'
            if moves[first]['type'] == ActionType.Switch:
                return utils.switch(env, seats, pkms, moves, first)   # None too: what came in may give way
        if self._at == 'second switch':
            self._at = 'mega'
            if moves[last]['type'] == ActionType.Switch:
                return utils.switch(env, seats, pkms, moves, last)
        if self._at == 'mega':                              # then handle mega actions
            for i in (first, last):
                if turn[5][i]:
                    mega_evolve(self.log, pkms[i], env, seats)
                    players[i].use_mega()
                    utils.switch_on(seats, env)
            # calc prior again for moves, with new stats (after mega)
            pkms = [players[0].get_pivot(), players[1].get_pivot()]
            pkms[0].calc_stat(env, pkms[1])
            pkms[1].calc_stat(env, pkms[0])
            first = utils.check_prior(env, pkms, moves)
            last = 1 - first
            turn[2], turn[3], turn[4] = pkms, first, last
            self._at = 'first move'
        if self._at == 'first move':
            self._at = 'second move'
            if pkms[first].turn:
                # if opponent stepped turn, it actually moves last
                give = self._exits_first(utils.use_move(pkms[first], pkms[last], moves[first]['item'], env, seats,
                                                        not pkms[last].turn))
                if give is not None:
                    return give
        if self._at == 'second move':                       # always move last
            self._at = 'end of turn'
            if pkms[last].turn:
                give = self._exits_first(utils.use_move(pkms[last], players[first].get_pivot(), moves[last]['item'],
                                                        env, seats, True))
                if give is not None:
                    return give
        if self._at == 'end of turn':                       # what the end of the turn does to the pivots
            self._at = 'faints'
            utils.residuals(self.log, env, seats, players)  # one stream: each judgment at its own place, speed-ordered
            give = self._exits_first(None)                  # before the turn is judged, one that gives way does
            if give is not None:
                return give
        # end turn: who lost, and who has to send in another Pokemon
        self.done, self._to_switch = utils.check_switch(env, players)
        env.outlet('end turn')
        self._turn = None
        self._at = 'over'                                     # the end of the turn is judged: the round ends next
        return None

    def _exits_first(self, switch):
        """Emergency Exit: the Pokemon that damage took below half since the engine was last at rest give
        way now, seat 0 first, before ``switch`` (the next switch the engine needs, or None).  Returns what
        is asked for first: an exit, with what comes after it behind it.

        ``damage`` (engine/mon.py) only marks the Pokemon (damage lands in the middle of any effect); the
        marks are read here and gone.  One whose Pokemon fainted of that damage, or is the last one
        alive of its side, gives way nowhere: the ability does not activate then.  A seat that the
        engine is going to switch out anyway (the user of U-turn that took recoil, a Pokemon that
        Roar or the Eject Button sends out) makes one switch, not two: the item and the forced
        switch come before the ability, which says nothing then.  When another seat gives way over
        a U-turn, its user does not switch (``UsersOwn``): only what followed the switch goes on.

        The marks are counted on the field (``Env.marks``): the pivots are looked at only when the count
        moved since the last look, so that a turn without Emergency Exit pays one comparison a stop.
        """
        if self.env.marks == self._marks:                   # nothing was marked since the engine was last at rest
            return switch
        self._marks = self.env.marks
        due = []
        for player in self.players:
            pkm = player.get_pivot()
            if not pkm.to_give_way:
                continue
            pkm.to_give_way = False
            if pkm.alive and sum(player.alive) > 1:
                due.append(player)
        if not due:
            return switch
        frames = ()
        if isinstance(switch, UsersOwn) and any(player.pid != switch.seat for player in due):
            frames, switch = switch.frames, None
        seats = [player.pid for player in due if switch is None or switch.seat != player.pid]
        if not seats:
            return switch
        for player in due:
            if player.pid in seats:
                emit(self.log, actor=player.get_pivot(), event='Emergency Exit', type=logType.ability,
                     players=self.players)
        for seat in reversed(seats[1:]):
            switch = Switch(seat, *((Then(switch),) if switch is not None else ()) + frames)
            frames = ()
        return Switch(seats[0], *((Then(switch),) if switch is not None else ()) + frames)

    def _needs(self, switch):
        """Whether the engine waits for ``switch``: a side with one Pokemon left switches nobody."""
        return switch is not None and sum(self.players[switch.seat].alive) > 1

    def _proceed(self):
        """From where the turn stopped (``self._switch``, ``self._at``) to the next stop.

        The end of the turn is followed by what the drivers always did after it (``Env.step``,
        the replacements, ``finish_turn``).  Every place the engine is at rest is looked at for a
        Pokemon that has to give way (``_exits_first``): it goes before whatever the engine asks
        for next.
        """
        switch, self._switch = self._switch, None
        while True:
            if switch is not None:
                switch = self._exits_first(switch.go(self.utils))
            elif self._at is not None:
                switch = self._exits_first(self._play())
            else:
                return                          # the battle waits for a request that is not a turn's, or is over
            if self._needs(switch):
                self._switch = switch
                self._ask(IN_TURN, (switch.seat,))
                return

    def _replacements(self):
        if not self.done and self._to_switch:
            self._ask(REPLACE, tuple(player.pid for player in self._to_switch))
        else:
            self.utils.finish_turn(self.env, list(self.players))
            self.log.step_print()
            self.game.Round += 1
            self._round_is_over()

    def _replace(self, pairs):
        if len(pairs) < 2:
            pairs = pairs + [(self.players[1 - pairs[0][0].pid], None)]
        self.done, self._to_switch = self.utils.check_switch(
            self.env, [player for player, _ in pairs], [action for _, action in pairs])
        self._at = 'replaced'
        self._proceed()

    def _round_is_over(self):
        if self.done:
            self.pending = None
        elif not self.stop_between_rounds:
            emit(self.log, event='round', val=self.game.Round)
            self._ask(TURN, (0, 1))
