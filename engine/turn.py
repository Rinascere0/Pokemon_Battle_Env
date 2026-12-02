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
of any effect, so the engine does not return a request from where it landed.  ``Pokemon.damage``
marks the Pokemon (``to_give_way``) and the flow asks for the switch where the engine is next
at rest: after the move (all its hits and what follows them), after the effects of the end
of the turn, after the switch that brought it in.  That is the rule as well: it used to give
way where the damage landed.

How it is driven
----------------
* The whole battle, a request at a time: ``begin()``, then ``submit(actions)`` for whatever
  ``pending`` is, until ``done`` (``ai.neural.env.BattleEnv``; and ``Game.mainloop``, which asks
  its players from their threads and hands their answers in: ``Game._play`` in ``main/game.py``).
* One turn played through, for a driver that answers the switches inside it itself:
  ``play(actions, serve)`` (``Utils.step_turn``: the strategy AI's simulations and the tests of
  the engine).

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

What is not here yet
--------------------
* The state is still kept by the engine's own objects (``Pokemon``, ``Player``, ``Env``) that
  hold each other; a copy is a copy of that graph.  What is shared is the definitions of
  the data (the move tables and what the dex says of a species) and what the log keeps of the
  battle so far.
* What a seat may do is not asked here: the drivers validate the actions (as they did).
* Between the rounds nothing happens but what the flow does: a game of several battles (the
  thread of ``Game.mainloop``), a round limit and an end from outside are the drivers' to
  decide, each at its stop.
"""
import copy
import random

from lib.const import ActionType, logType
from engine.events import EventMon, EventSeat, emit
from lib.functions import gen_z_move, mega_stones
from main.player import Player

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
    __slots__ = ('target',)

    def __init__(self, target):
        self.target = target

    def go(self, utils):
        self.target.ability = self.target.current_ability


class MoveFrame(_Frame):
    """A move that stopped for a switch: what is being resolved, which hit of how many, and
    whether the engine goes on after the effect (Roar: what follows the hit still has to run)
    or after the hit (U-turn, the Eject Button ...: the next hit, if any)."""
    __slots__ = ('point', 'user', 'target', 'move', 'game', 'env', 'last', 'i', 'count', 'self_destruct')

    def __init__(self, point, user, target, move, game, env, last, i, count, self_destruct):
        self.point, self.user, self.target, self.move = point, user, target, move
        self.game, self.env, self.last, self.i = game, env, last, i
        self.count, self.self_destruct = count, self_destruct

    def go(self, utils):
        if self.point == AFTER_EFFECT:
            again = utils.move_after_hit(self.user, self.target, self.move, self.game, self.env, self.last, self)
            if again is None:
                again = self.next_hits(utils)
        else:
            again = self.next_hits(utils)
        return again

    def next_hits(self, utils):
        return utils.move_hits(self.user, self.target, self.move, self.env, self.game, self.last,
                               self.i + 1, self.count, self.self_destruct)


class PursuitTail(_Frame):
    """U-turn and the like: the foe's Pursuit (a move of its own) stopped for a switch.  Once it
    is over the user gives way, as it would have right away."""
    __slots__ = ('user', 'target', 'after')

    def __init__(self, user, target, after):
        self.user, self.target, self.after = user, target, after

    def go(self, utils):
        if self.user.alive:
            # The move is over and the user is replaced: what comes in (Intimidate, Trace) and
            # the player choosing it must meet the foe's real ability, not the one Mold Breaker ignored
            self.target.ability = self.target.current_ability
            return UsersOwn(self.user.player.pid, self.after)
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
    """The switch a move makes its user make (U-turn, Volt Switch).  It is not made when another
    seat gives way to Emergency Exit over that move: by the rules the user stays then, and only
    what followed the switch goes on (``TurnFlow._exits_first``)."""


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
    """The game of a copy: what the engine, the log and ``Game.get_state`` touch of a ``Game``,
    tied to the copy's own objects.  Nothing is sent anywhere."""

    def __init__(self):
        self.players, self.env, self.log, self.utils = None, None, None, None
        self.Round, self.end, self.status, self.log_text = 0, False, 0, ''

    def send_log(self, text):
        self.log_text += text + '\n'

    def get_state(self, pid):
        from main.game import Game as _Game
        return _Game.get_state(self, pid)

    def call_switch(self, player):
        """A switch inside the turn, served on the spot as ``Utils.step_turn`` does when a turn of the
        copy is played through: the first living Pokemon of the bench comes in, as a ``BattleEnv``
        without a callback plays it.  A side with one Pokemon left switches nobody."""
        if sum(player.alive) <= 1:
            return
        action = {'type': ActionType.Switch,
                  'item': next(i for i, alive in enumerate(player.alive) if alive and i != player.pivot)}
        self.utils.check_switch(self.env, [player, self.players[1 - player.pid]], [action, None], check=False)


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


def _z_move_converted(action):
    """The action as the engine takes it: a Z move is converted here, wherever the action comes from.  A
    player hands one in as the move it is made from; one converted already (the strategy AI's simulations
    convert theirs themselves) is kept as it is, and so is the caller's dict (a copy comes back when a move
    is converted)."""
    if action['type'] == ActionType.Z_Move and not action['item'].get('is_z_move'):
        action = dict(action)
        action['item'] = gen_z_move(action['item'])
    return action


class TurnFlow(object):
    """The turns of one battle.

    ``game`` is whose ``players`` the seats look each other up in (and what ``Utils.step_turn``
    asks for a switch when it plays a turn of this flow through: ``call_switch``); ``env`` the
    field; ``players`` the two seats; ``utils`` the engine's functions (the game's own unless
    said otherwise).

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
        self._whole = True          # the battle is driven as a whole (False while ``play`` plays one turn)

    # ---------------------------------------------------------------- the whole battle
    @property
    def round(self):
        return self.game.Round

    def begin(self):
        """The battle waits for the leads.  The teams are on the seats, the log and the field are reset."""
        self._ask(LEAD, (0, 1))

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
            self.utils.check_switch(self.env, [player, self.players[1 - player.pid]], [action, None], check=False)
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

    # ---------------------------------------------------------------- one turn, played through
    def play(self, actions, serve):
        """One turn, played through.

        ``actions`` is ``[(player, action), ...]``, each as a player hands it in (a Z move is
        converted here, as in ``submit``); ``serve(player)`` is called for every switch the engine
        forces inside the turn and makes it or not, as ``Game.call_switch`` does (a driver that
        waits answers it on the spot).  Returns ``(done, to_switch)``: whether a side lost, and
        the players that have to send in another Pokemon.
        """
        self._whole = False
        self.pending, self.done, self._switch, self._to_switch = None, False, None, []
        self._open_turn([(player, _z_move_converted(action)) for player, action in actions])
        self._proceed()
        while self.pending is not None and self.pending.kind == IN_TURN:
            serve(self.players[self._switch.seat])
            self.served()
        self.pending = None               # a replacement that is needed now is the caller's to ask for
        return self.done, self._to_switch

    # ---------------------------------------------------------------- a copy
    def clone(self):
        """A copy of the battle at its request (see the module)."""
        memo = {}
        rng = _copy_of(self.env.rng)
        memo[id(self.env.rng)] = rng
        mons = []
        for player in self.players:
            for pkm in player.pkms:
                for definition in [pkm.sp, pkm.base_attr] + list(pkm.move_infos):
                    memo.setdefault(id(definition), definition)      # the dex's and the move table's: shared
                mons.append((pkm, _blank(pkm, type(pkm), memo)))
        env = copy.deepcopy(self.env, memo)          # an object: the engine's own class
        env.rng = rng                         # never the module's random either: the copy draws from its own
        memo[id(self.env)] = env
        game = _Shell()
        memo[id(self.game)] = game
        players = [_blank(player, _Seat, memo) for player in self.players]
        log = _blank(self.log, type(self.log), memo)      # the driver's own class of log
        for pkm, mine in mons:
            mine.__dict__ = _copy_data(vars(pkm), memo)
        for old, new in zip(self.players, players):
            state = vars(old)
            for name in OF_A_PLAYER:
                if name in state:
                    setattr(new, name, _copy_data(state[name], memo))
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
        new = object.__new__(type(self))
        new.__dict__ = _copy_data(self.__dict__, memo)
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
            out.append((self.players[pid], _z_move_converted(action)))
        return out

    def _open_turn(self, pairs):
        players, moves = [player for player, _ in pairs], [action for _, action in pairs]
        env = self.env
        pkms = [players[0].get_pivot(), players[1].get_pivot()]
        pkms[0].prep(env, pkms[1], moves[0])
        pkms[1].prep(env, pkms[0], moves[1])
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
        utils, game, env = self.utils, self.game, self.env
        if self._at == 'led':                       # the leads are in: one that came in below half gives way first
            self._at = 'first turn'
            return None
        if self._at == 'first turn':
            self._at = None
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
                return utils.switch(game, env, players, pkms, moves, first)   # None too: what came in may give way
        if self._at == 'second switch':
            self._at = 'mega'
            if moves[last]['type'] == ActionType.Switch:
                return utils.switch(game, env, players, pkms, moves, last)
        if self._at == 'mega':                              # then handle mega actions
            for i in (first, last):
                if turn[5][i]:
                    pkms[i].mega_evolve()
                    players[i].use_mega()
                    utils.switch_on(players, env)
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
                give = self._exits_first(utils.use_move(pkms[first], pkms[last], moves[first]['item'], env, game,
                                                        not pkms[last].turn))
                if give is not None:
                    return give
        if self._at == 'second move':                       # always move last
            self._at = 'end of turn'
            if pkms[last].turn:
                give = self._exits_first(utils.use_move(pkms[last], players[first].get_pivot(), moves[last]['item'],
                                                        env, game, True))
                if give is not None:
                    return give
        if self._at == 'end of turn':                       # what the end of the turn does to the pivots
            self._at = 'faints'
            for pid, player in enumerate(players):
                player.get_pivot().end_turn(env, players[1 - pid].get_pivot())
            give = self._exits_first(None)                  # before the turn is judged, one that gives way does
            if give is not None:
                return give
        # end turn: who lost, and who has to send in another Pokemon
        self.done, self._to_switch = utils.check_switch(env, players)
        env.outlet('end turn')
        self._turn = None
        self._at = 'over' if self._whole else None           # played through, the end of the turn is the stop
        return None

    def _exits_first(self, switch):
        """Emergency Exit: the Pokemon that damage took below half since the engine was last at rest give
        way now, seat 0 first, before ``switch`` (the next switch the engine needs, or None).  Returns what
        is asked for first: an exit, with what comes after it behind it.

        ``Pokemon.damage`` only marks the Pokemon (damage lands in the middle of any effect); the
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
                emit(self.log, actor=player.get_pivot(), event='Emergency Exit', type=logType.ability)
        for seat in reversed(seats[1:]):
            switch = Switch(seat, *((Then(switch),) if switch is not None else ()) + frames)
            frames = ()
        return Switch(seats[0], *((Then(switch),) if switch is not None else ()) + frames)

    def _needs(self, switch):
        """Whether the engine waits for ``switch``: a side with one Pokemon left switches nobody."""
        return switch is not None and sum(self.players[switch.seat].alive) > 1

    def _proceed(self):
        """From where the turn stopped (``self._switch``, ``self._at``) to the next stop.

        Driven as a whole, the end of the turn is followed by what the drivers always did after
        it (``Env.step``, the replacements, ``finish_turn``); in ``play`` the end of the turn is
        the stop (the driver that waits does the rest itself).  Every place the engine is at rest
        is looked at for a Pokemon that has to give way (``_exits_first``): it goes before
        whatever the engine asks for next.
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
