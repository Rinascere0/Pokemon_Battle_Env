"""Engine-exact turn simulation on cloned battle state.

The AI never mutates the live battle.  For every candidate (my action, foe
action) pair it clones the battle state, lets the *real* engine code
(``Utils.step_turn``) play the turn on the clones, and scores the result.
Randomness inside the engine is steered through a deterministic low-discrepancy
generator so that a handful of samples integrates over accuracy, damage rolls,
crits, speed ties ...  Everything the engine mutates is copied; static dex /
move data is shared because the engine treats it as read-only.
"""
import threading

from lib.const import ActionType
from main.pokemon import Pokemon
from main.utils import Utils
from engine.events import emit
from engine.mon import cure_status, finish_turn, switch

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
        return a + int(self.roll * (b - a + 1))

    def choice(self, seq):
        return seq[0]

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
        self.env = game.env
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

    def switch(self, env, pivot, foe=None, withdraw=False):
        if withdraw:
            emit(self.log, actor=self, event='withdraw', val=self.get_pivot().name)
        emit(self.log, actor=self, event='switch', val=self.pkms[pivot].name)
        if self.pivot == -1:
            switch(self.log, self.pkms[pivot], env, self.game.players, None, foe)
        else:
            switch(self.log, self.pkms[pivot], env, self.game.players, self.get_pivot(), foe)
        self.pivot = pivot


class SimGame:
    """Minimal Game stand-in: the engine only ever calls ``call_switch`` on it."""

    def __init__(self):
        self.log = NullLog()
        self.utils = Utils(self.log)
        self.env = None
        self.players = [None, None]
        self.pickers = [None, None]      # per pid: callable(player) -> replacement index

    def call_switch(self, player):
        if sum(player.alive) <= 1:
            return
        picker = self.pickers[player.pid]
        idx = picker(player) if picker is not None else None
        if idx is None:
            return
        self.utils.check_switch(self.env, [player, self.players[1 - player.pid]],
                                [{'type': ActionType.Switch, 'item': idx}, None], check=False)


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
    """

    def __init__(self):
        self.rng = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    # the engine asks its generator for random.<fn>(): forward to the current one
    def __getattr__(self, name):
        return getattr(self.rng, name)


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
    """Clone a live Player with its team for one simulation."""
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
    """Point ``trap_user`` of trapped mons at the simulated foe pivot."""
    for pl in players:
        foe_pivot = players[1 - pl.pid].get_pivot()
        for cp in pl.pkms:
            if cp.trap_user is not None:
                cp.trap_user = foe_pivot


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
# turn replay
# --------------------------------------------------------------------------

def play_turn(game, env, players, moves):
    """Replay one full turn of ``Game.mainloop`` on simulated state.

    ``players`` is [player0, player1] with pids 0 / 1 and ``moves`` their
    submitted actions.  Faint replacements are chosen through ``game.pickers``.
    Returns True when the battle is over.
    """
    utils = game.utils
    done, to_switch = utils.step_turn(game, env, players, moves)
    if done:
        return True
    env.step(players, game.log)
    guard = 0
    while to_switch and guard < 4:
        game.env = env
        round_players, acts = [], []
        for pl in to_switch:
            picker = game.pickers[pl.pid]
            idx = picker(pl) if picker else None
            if idx is None:
                idx = next((i for i, a in enumerate(pl.alive) if a), 0)
            round_players.append(pl)
            acts.append({'type': ActionType.Switch, 'item': idx})
        if len(to_switch) < 2:
            round_players.append(players[1 - to_switch[0].pid])
            acts.append(None)
        done, to_switch = utils.check_switch(env, round_players, acts)
        guard += 1
    if done:
        return True
    for pid, pl in enumerate(players):
        finish_turn(game.log, pl.get_pivot(), env, players, players[1 - pid].get_pivot())
    return False
