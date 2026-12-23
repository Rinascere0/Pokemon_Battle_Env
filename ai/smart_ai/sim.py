"""Engine-exact turn simulation on a world the AI makes of what it is entitled to.

The AI never mutates the live battle, and its world holds nothing of it.  The field is the one the observation tells
of (``engine.turn.field_like``), the AI's own side is copied as the engine copies one, with nothing of the battle in
it (``engine.turn.side_of``), and the foe's team is rebuilt from what the AI believes of it.  For every candidate (my
action, foe action) pair it makes a hypothetical battle of copies of these -- the field (a copy that draws from the
sandbox), the two seats -- and lets the *real* engine play the turn of it: the engine's own turn flow
(``engine/turn.py``), driven a request at a time as ``engine.battle.Battle`` drives one, with both seats' answers made
up here.  Randomness inside the engine is steered through a deterministic low-discrepancy
generator so that a handful of samples integrates over accuracy, damage rolls,
crits, speed ties ...  Everything the engine mutates is copied; static dex /
move data is shared because the engine treats it as read-only.
"""
import threading


from engine.ids import ActionType

from engine.pokemon import Pokemon
from engine.utils import Utils
from engine.events import emit
from engine.mon import cure_status, switch
from engine.turn import REPLACE, TURN, TurnFlow

# # One thread simulates at a time (mirror matches: both players live in one process).  The engine's
# modules are no longer swapped for a simulation: a simulated battle is a copy of the field whose
# generator is the sandbox (``clone_env``).  The lock stays until nothing else of the simulation
# layer needs it.
SIM_LOCK = threading.RLock()

_PHI = 0.6180339887498949


class SeqRandom:
    """Deterministic quasi-random replacement for the ``random`` module.

    ``base`` is stratified over the samples of one decision; successive draws
    advance by the golden ratio (Kronecker sequence): every draw index is uniform
    across samples while draws inside one sample look independent.
    """

    __slots__ = ('base', 'n')

    def __init__(self, base):
        self.base = base
        self.n = 0

    def _u(self):
        self.n += 1
        return (self.base + self.n * _PHI) % 1.0

    def random(self):
        return self._u()

    def uniform(self, a, b):
        return a + (b - a) * self._u()

    def randint(self, a, b):
        return a + int(self._u() * (b - a + 1))

    def choice(self, seq):
        return seq[int(self._u() * len(seq))]

    def choices(self, population, weights=None, cum_weights=None, k=1):
        total = float(sum(weights))
        out = []
        for _ in range(k):
            x = self._u() * total
            acc = 0.0
            for item, w in zip(population, weights):
                acc += w
                if x < acc:
                    out.append(item)
                    break
            else:
                out.append(population[-1])
        return out

    def sample(self, population, k):
        pool = list(population)
        return [pool.pop(int(self._u() * len(pool))) for _ in range(k)]


class FixedRandom:
    """No randomness: never crits, damage roll pinned (``roll`` in 0.85 .. 1.0)."""

    __slots__ = ('roll',)

    def __init__(self, roll=0.925):
        self.roll = roll

    def uniform(self, a, b):
        return a + (b - a) * self.roll

    def random(self):
        return self.roll

    def randint(self, a, b):
        return min(b, a + int(self.roll * (b - a + 1)))

    def choice(self, seq):
        return seq[min(len(seq) - 1, int(self.roll * len(seq)))]

    def choices(self, population, weights=None, cum_weights=None, k=1):
        return [population[-1]] * k

    def sample(self, population, k):
        return list(population)[:k]


class NullLog:
    """BattleLog stand-in used inside simulations (records nothing).

    It keeps nothing of what it is told and says so (``keeps_events``): the engine hands it its
    objects as they are, and no record is made to be thrown away (``engine.events.emit``).
    Nothing here may keep them.
    """

    latency = 0
    loser = None
    keeps_events = False

    def add(self, *args, **kwargs):
        pass

    def step_print(self):
        pass


def _noop_print(*args, **kwargs):
    return None


class SimPlayer:
    """Stand-in for a Player carrying just what the engine touches (no thread, no game loop)."""

    def __init__(self, pid, game):
        self.game = game
        self.pid = pid
        self.name = 'sim%d' % pid
        self.log = game.log
        self.env = None             # the field of the simulation, set by whoever makes the seat
        self.pkms = []
        self.pivot = -1
        self.alive = [1, 1, 1, 1, 1, 1]
        self.mega = [0] * 6
        game.players[pid] = self

    def get_pivot(self):
        return self.pkms[self.pivot]

    def get_last_alive(self):
        for pkm in reversed(self.pkms):
            if pkm.alive:
                return pkm

    def get_opponent_pivot(self):
        return self.game.players[1 - self.pid].get_pivot()

    def lose(self):
        return not any(self.alive)

    def faint(self, pkm_id):
        self.alive[pkm_id] = False

    def use_mega(self):
        self.mega = [0] * 6

    def use_z(self):
        for pkm in self.pkms:
            pkm.z_mask = [False] * 4

    def cure_all(self):
        for pkm in self.pkms:
            if pkm.alive:
                cure_status(self.log, pkm, self.env, self.game.players)

    def switch(self, env, pivot, foe=None, withdraw=False, baton=False):
        if withdraw:
            emit(self.log, actor=self, event='withdraw', val=self.get_pivot().name)
        emit(self.log, actor=self, event='switch', val=self.pkms[pivot].name)
        if self.pivot == -1:
            switch(self.log, self.pkms[pivot], env, self.game.players, None, foe, boton=baton)
        else:
            switch(self.log, self.pkms[pivot], env, self.game.players, self.get_pivot(), foe, boton=baton)
        self.pivot = pivot


class SimGame:
    """What the engine, the log and the seats of a hypothetical battle touch of a game: the log, the engine's functions (the
    turn flow is given them), the seats by ``pid``, and the round the battle is in (``engine.turn.TurnFlow`` counts it)."""

    def __init__(self):
        self.log = NullLog()
        self.utils = Utils(self.log)
        self.players = [None, None]
        self.Round = 0


# --------------------------------------------------------------------------
# engine sandbox (the generator and the silence of simulated battles)
# --------------------------------------------------------------------------


class Sandbox:
    """The randomness of the battles the AI simulates.

    ``self.rng`` is whatever generator the engine should draw from next (swap
    it freely between simulations).  A simulated battle is a copy of the field
    with this object as its generator (``clone_env``), so whatever the engine
    draws in it comes from ``self.rng`` of that moment, while the live battle
    keeps its own generator.  Nothing in the engine's modules is touched.

    The engine can copy a simulated battle itself when a copy of one is wanted
    (``TurnFlow.clone``: the generator of the field is copied with it), so the
    sandbox is a thing ``copy.deepcopy`` can make: asked for what it has not
    got, it says so (a copy of it is made empty and filled in afterwards).
    """

    def __init__(self):
        self.rng = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    # the engine asks its generator for random.<fn>(): forward to the current one
    def __getattr__(self, name):
        rng = self.__dict__.get('rng')
        if rng is None:
            raise AttributeError(name)             # no generator to draw from: nothing by this name
        return getattr(rng, name)


# --------------------------------------------------------------------------
# cloning
# --------------------------------------------------------------------------

def by_pid(me, foe):
    """The two seats of a battle as the engine has them, by ``pid``: a Pokemon says its seat by that number
    (it holds no seat itself), so whoever needs the seat of a Pokemon is given the seats this way."""
    return [me, foe] if me.pid == 0 else [foe, me]


def light_copy(d):
    """Copy of a Pokemon attribute dict with fresh containers for all the engine mutates.

    The other attributes (scalars, static dex / move data) are shared: the
    engine never writes to them in place.
    """
    n = dict(d)
    n['pp'] = list(d['pp'])
    n['maxpp'] = list(d['maxpp'])
    n['moves'] = list(d['moves'])
    n['attr'] = list(d['attr'])
    n['base_attr'] = list(d['base_attr'])
    n['move_mask'] = list(d['move_mask'])
    n['z_mask'] = list(d['z_mask'])
    n['stats'] = dict(d['stats'])
    n['stat_lv'] = dict(d['stat_lv'])
    n['vstatus'] = dict(d['vstatus'])
    n['round_dmg'] = dict(d['round_dmg'])
    n['evs'] = dict(d['evs'])
    n['ivs'] = dict(d['ivs'])
    n['base_stats'] = dict(d['base_stats'])
    if 'future' in d:
        n['future'] = list(d['future'])
    return n


def fresh_template(pkm):
    """Attribute template taken from a freshly built Pokemon (call at team load).  A Pokemon holds
    nothing of the battle itself (no seat, no log, no field), so all it has is the template."""
    return dict(pkm.__dict__)


def spawn(base, player):
    """New Pokemon from a prepared attribute dict (used for reconstructed foes), sitting in ``player``'s seat."""
    mon = object.__new__(Pokemon)
    d = light_copy(base)
    d['pid'] = player.pid
    mon.__dict__ = d
    return mon


def clone_team(src, owner):
    """Copy ``src``'s team for the simulated seat ``owner``."""
    clones = []
    for old in src.pkms:
        new = object.__new__(Pokemon)
        d = light_copy(old.__dict__)
        d['pid'] = owner.pid
        new.__dict__ = d
        clones.append(new)
    return clones


def clone_player(player, env, log, game):
    """A seat for one simulation: ``player``'s side as light copies of its Pokemon, with the simulated ``env`` and ``log``.

    ``player`` is the side the engine copied for the AI (``engine.turn.side_of``: no battle of its own) or the seat of an
    earlier simulation (the second look of the reading AI copies a battle it played): anything that holds ``name``,
    ``pid``, ``pivot``, ``alive``, ``mega`` and ``pkms``."""
    new = SimPlayer(player.pid, game)
    new.name = player.name
    new.pivot = player.pivot
    new.alive = list(player.alive)
    new.mega = list(player.mega)
    new.log = log
    new.env = env
    new.pkms = clone_team(player, new)
    return new


def link_traps(players):
    """Point ``trap_user`` of the trapped mons of a simulated battle at its foe pivot.

    The engine ends a trap at the end of a turn in which the Pokemon it names is not the one on the field on the
    other side (``end_turn_trapped``, engine/mon.py -- a place of the stream ``Utils.residuals`` runs,
    engine/utils.py), so a world of the AI has to name its own: the side the engine copied
    for the AI keeps the move that holds a mon and not the Pokemon (``engine.turn.side_of``), and a mon trapped in an
    earlier simulation keeps that simulation's Pokemon.  ``trap_move`` tells both: it is set with ``trap_user`` and
    cleared with it, or alone when the trap has run out, when nothing reads ``trap_user`` any more."""
    for pl in players:
        foe_pivot = players[1 - pl.pid].get_pivot()
        for cp in pl.pkms:
            if cp.trap_move is not None:
                cp.trap_user = foe_pivot
            if cp.vstatus['attract']:
                cp.attract_user = foe_pivot


def clone_env(env, rng=None):
    """Fast copy of the (small) field state: ``copy.deepcopy`` is ten times slower here.

    The copy draws from ``rng`` (the sandbox of a decision) and reports nowhere.
    It never inherits the generator of the battle it was copied from: a battle
    that owns one (``BattleEnv``) keeps it to itself, and a copy of a simulated
    field is given the sandbox again.
    """
    new = object.__new__(type(env))
    nd = {}
    for k, v in env.__dict__.items():
        t = type(v)
        if t is dict:
            nd[k] = dict(v)
        elif t is list:
            nd[k] = [_copy_slot(item) for item in v]
        else:
            nd[k] = v
    nd['_rng'] = rng
    nd['_outlet'] = _noop_print
    new.__dict__ = nd
    return new


def _copy_slot(item):
    """``Env.slot_condition`` entries hold a nested ``Wish`` dict."""
    if type(item) is not dict:
        return item
    cp = dict(item)
    for k, v in item.items():
        if type(v) is dict:
            cp[k] = dict(v)
    return cp


# --------------------------------------------------------------------------
# a turn replayed on the engine's own flow
# --------------------------------------------------------------------------

def simulated_battle(game, env, players):
    """A hypothetical battle at rest, waiting for the actions of a turn.

    ``game`` holds the log and the engine's functions (``SimGame``), the seats and the round; ``env`` and ``players`` are
    the field and the two seats, by ``pid``, that the AI made for this simulation.  The battle is the engine's own turn flow
    (``engine.turn.TurnFlow``), taken over where it stands (``resume``): from here it does what it does in a battle driven
    through ``engine.battle.Battle`` -- the turn, what the engine forces inside it, the end of the turn, the replacements,
    and it stands at the request for the next turn's actions or is over.  Nothing is checked here: what the seats answer is
    the AI's hypothesis of what the two sides do, not a seat's own answer, and the flow takes it as it is.
    """
    battle = TurnFlow(game, env, players)
    battle.resume()
    return battle


def replay_turn(battle, actions, pickers):
    """Play the turn the battle waits for, through to where the battle waits for the next one.

    ``actions`` is ``{pid: action}`` for both seats, as a player hands an action in (a Z move is converted by the flow);
    they are handed to the flow seat 0 first: the order of the seats is the turn's own (what the end of the turn does to
    the first seat is done first), as it always was in a simulation.  What the engine asks after that is answered here: a
    switch it forces inside the turn (U-turn, Roar, the Eject Button, Emergency Exit) is made by ``pickers[pid]``, or
    declined when the seat has no picker or it names nobody; the Pokemon that comes in for one that fainted is the
    picker's, or the first one living.  ``pickers`` maps a ``pid`` to a ``callable(seat)`` that answers the place in the
    team.  Returns whether the battle is over: otherwise the battle stands at the request for the actions of the next
    turn, with the end of the turn done as every battle's is.
    """
    battle.submit(dict(sorted(actions.items())), battle.pending.id)
    while True:
        request = battle.pending
        if request is None or request.kind == TURN:
            return battle.done
        answers = {}
        for pid in request.seats:
            seat, picker = battle.players[pid], pickers.get(pid)
            place = picker(seat) if picker is not None else None
            if place is None and request.kind == REPLACE:
                place = next((i for i, living in enumerate(seat.alive) if living), 0)
            if place is not None:
                answers[pid] = {'type': ActionType.Switch, 'item': place}
        if answers:
            battle.submit(answers, request.id)
        else:
            battle.served()
