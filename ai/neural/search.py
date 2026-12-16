"""``SearchPlayer``: a ``NetPlayer`` that looks one turn ahead before it moves (training plan 7.5).

A network decides in a few milliseconds and plays level with the strategy AI.  The strategy AI
decides in many more because it replays the turn in a world it makes of what the seat may know,
and values what it sees by hand.  This player has both: the network proposes and judges, the
strategy AI's machinery supplies the world and replays the turn on the real engine.

At every turn decision

1. the policy rates the seat's legal actions in its own observation (``ai.neural.encode``):
   its best ``candidates`` are the ones looked at;
2. the policy sits at the foe's seat -- the same world read from there (``engine.project.project``
   for that seat, the same public events in its memory) -- and says how likely each reply of the
   foe is: a move its active could use, or a switch to the places it rates highest;
3. every (my action, the foe's reply) is replayed in that world, ``samples`` times, by the strategy
   AI's own simulation (``ai.smart_ai.sim``): the field as the observation tells of it, the seat's
   own side as the engine copied it, the foe's team as the strategy AI estimates it.  Nothing of
   the live battle is in it;
4. a replay that ended the battle is worth +1 or -1.  Otherwise the leaf is read as the seat would
   read it at its next decision -- the observation of that world once the turn is over, in the round
   the turn leaves the battle in (the simulated world is one ``SimGame`` shared by the whole search,
   and its own round counts the search's replays, so every projection sets it to what the seat would
   see there first: ``_sim_round``), projected through a copy of the public ledger told of the turn's
   events, with a copy of the seat's memory of the encoder fed the turn's events -- and the value
   head of a network says what it is worth;
5. the action with the best mean value is taken, unless it beats the policy's own first choice by
   less than ``MARGIN``: the policy is right in five decisions out of six and is overruled on
   evidence only.

Leads, replacements and the switches the engine forces inside a turn are the network's own, as
they are for every ``NetPlayer``; with no move to choose (Struggle) nothing is looked at.  The
samples are a fixed number, never cut by the clock, so a game comes out the same in every run.
When the search fails, for whatever reason, the policy's own action is taken and the failure is
counted (``search.errors``).

``value=None`` is the control of an experiment: the same search with the strategy AI's own
valuation at the leaf (``ai.smart_ai.evaluate.state_value``, in its units) and ``HAND_MARGIN``
for the margin.

A seat is written ``search:<policy>[+<value>]``, where ``ai.neural.record`` reads
``net:<checkpoint>``: each is a path or the name of an archived network (``ai/gallery.py``), and
``hand`` in the place of the value network is the control.  Without a value network the variable
``POKE_RL_VALUE`` is read.  So::

    python ai/neural/collect.py --seats search:newx16_s0+hand,SmartPlayer --games 100
    python ai/arena.py --a ai.neural.search:SearchPlayer --b SmartPlayer --games 10
"""
import copy
import os
import time
import traceback

import numpy as np
import torch


from engine.ids import ActionType, logType

from ai import gallery
from ai.neural.encode import Memory, mask_from_state
from ai.neural.env import MEGA, SWITCH, Z_MOVE, engine_action
from ai.neural.model import Net
from ai.neural.player import NetPlayer
from ai.smart_ai import evaluate as ev
from ai.smart_ai.brain import SmartAI, _Act
from ai.smart_ai.sim import (SIM_LOCK, Sandbox, SeqRandom, by_pid, clone_env, clone_player, link_traps,
                             replay_turn, simulated_battle)
from engine.project import Told, project
from engine.turn import side_of
from engine.utils import Utils

PREFIX = 'search:'
HAND = 'hand'              # ... in the place of the value network: the strategy AI's own valuation
CANDIDATES = 4             # how many of the policy's own actions are looked at
SAMPLES = 2                # simulated turns per (my action, the foe's reply)
MARGIN = 0.02              # the best has to beat the policy's first choice by this much: two points of win chance
HAND_MARGIN = 0.1          # ... for the control, in "fraction of a Pokemon" (a decided game is 30; the strategy AI
                           # charges itself 0.12 for a wasted turn)
LEAST_REPLY = 0.02         # a reply of the foe less likely than this is not replayed; the others share one out
LEAST_SWITCH = 0.05        # ... and the foe switches in nobody at all unless its switches add up to this
SWITCH_TARGETS = 2         # ... then the places it rates highest, one reply each
_KINDS = (ActionType.Common, ActionType.Mega, ActionType.Z_Move)


class SearchLog:
    """What a simulated turn reports to when a network has to read where the turn ended.

    It keeps what it is told, so that the events of the turn can feed the memory of the encoder: as every
    log is that does not say ``keeps_events`` (``engine.events.emit`` looks the attribute up with a default of
    true), the engine hands it records, never its objects.  And it holds the ledger of what was announced
    (``announced``, an ``engine.project.Told``), a copy of the live battle's, so that the leaf is projected
    by the public history the seat's own observations are projected by -- told, besides, of the turn's own
    announcements by ``emit`` and counted down a round by ``Env.step``, as every ledger is.  Nothing of the
    live battle is in it.
    """

    latency = 0
    loser = None

    def __init__(self, told):
        self.announced = told
        self.events = []

    def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
        self.events.append((actor, event, target, val, type))

    def step_print(self):
        pass


def _act_of(action, side, pivot):
    """An action id as one of the strategy AI's own candidates (``SmartAI._Act``): what its simulation is given and
    what its memory keeps of a turn (``_remember``) read of it."""
    if action >= SWITCH:
        return _Act(ActionType.Switch, -1, None, 0.0, action - SWITCH, 'switch %s' % side.pkms[action - SWITCH].name, 2)
    kind, slot = divmod(action, 4)
    move = pivot.move_infos[slot]
    return _Act(_KINDS[kind], slot, move, 0.0, -1, ('', 'Mega ', 'Z ')[kind] + move['name'],
                0 if move['category'] != 'Status' else 1)


def _sim_round(ctx, past=0):
    """The round a simulated world of the decision stands in, ``past`` replayed turns after it.

    The whole search shares one ``SimGame`` (``Context.game``), and the engine's turn flow counts its round
    up at the end of every replayed turn (``TurnFlow._replacements``) -- so what ``game.Round`` holds at a
    projection is however many replays ran before it, not the battle's round.  The leaf is the seat's read of
    the world at its next decision, and the foe's reply is its read of the decision itself: every projection
    the search makes sets the shared game's round to what the seat would see there first.
    """
    return (ctx.round or 0) + past


class SearchAI(SmartAI):
    """The search of a :class:`SearchPlayer`: the strategy AI's world and memory of the foe around two networks.

    ``policy`` rates the actions, mine and the foe's; ``value`` values the leaf (``None``: the strategy AI's own
    valuation, the control).  ``encoder`` is the policy's.  What is counted: ``decisions`` (turn decisions),
    ``looked`` (searched), ``overruled`` (the search did not take the policy's first choice), ``overruled_mass``
    (the policy's probability of its first choice, summed over the decisions overruled), ``errors`` (the search
    failed and the policy's action was taken), ``engine_errors`` (a replayed turn raised), ``leaf_errors`` (a leaf
    could not be read), ``seconds``.  ``last_report`` tells the last decision searched.
    """

    def __init__(self, policy, encoder, value=None, candidates=CANDIDATES, samples=SAMPLES, seed=None):
        SmartAI.__init__(self, samples, seed if seed is not None else 0)    # the rng is never drawn from here
        self.policy, self.value, self.encoder = policy, value, encoder
        self.candidates = max(1, int(candidates))
        self.margin = MARGIN if value is not None else HAND_MARGIN
        self.decisions = self.looked = self.overruled = self.leaf_errors = 0
        self.overruled_mass = self.seconds = 0.0

    # ---------------------------------------------------------------- the decision
    def decide(self, player, state, x, ids, mask, mine, their, told):
        """The action id to take now (why, in ``last_report``).

        ``state`` is the seat's observation (the player's ``get_state``), ``x`` and ``ids`` its features with the
        player's memory, ``mask`` its legal actions; ``mine`` is that memory, ``their`` the memory of the same public
        events read from the foe's seat, ``told`` the ledger of what was announced in the live battle (a copy of it
        is made).  Of the live seat this asks nothing but its own side (``side_of``, in the search).
        """
        began = time.perf_counter()
        self.last_report = None
        with torch.no_grad():
            logits = self.policy.forward(x[None], ids[None], mask[None])[0][0]
            probs = torch.softmax(logits, -1).cpu().numpy()
        policy = sorted((int(a) for a in np.flatnonzero(mask)), key=lambda a: (-probs[a], a))
        self.decisions += 1
        if len(policy) < 2 or self.candidates < 2 or not any(state['my_team']['masks']['move']):
            return policy[0]                          # one thing to do, or no move to choose (Struggle)
        try:
            with SIM_LOCK, Sandbox() as sb:
                self.sandbox = sb
                action = self._search(side_of(player), state, x, ids, mask, probs, policy[:self.candidates], mine,
                                      their, told, sb)
        except Exception:
            self.errors += 1
            traceback.print_exc()
            action = policy[0]
        finally:
            self.seconds += time.perf_counter() - began
        return action

    def _search(self, side, obs, x, ids, mask, probs, order, mine, their, told, sb):
        self._guard(self._calibrate, side, obs)
        ctx = self._new_context(side, obs)
        told = copy.deepcopy(told) if told is not None else Told()
        log = SearchLog(told)
        ctx.game.log, ctx.game.utils = log, Utils(log)      # the simulated turns report here (the strategy AI's
        ctx.log, ctx.utils = ctx.game.log, ctx.game.utils   # report nowhere); the evaluator keeps its own silent one
        ctx.game.env = ctx.env0
        acts = [_act_of(action, side, side.pkms[obs['my_team']['pivot']]) for action in order]
        replies = self._replies(ctx, their)
        nA, nB = len(acts), len(replies)
        root = self._root_value(ctx, x, ids, mask)
        samples = max(1, int(self.samples))
        cells = [[[root] * nB for _ in range(nA)] for _ in range(samples)]
        unread = []                                        # the leaves the value network reads in one batch
        for s in range(samples):
            base = (s + 0.5) / samples
            fast_map = {i: ((base + i * 0.381966) % 1.0) < f.p_fast
                        for i, f in enumerate(ctx.foe) if f.uncertain_speed}
            for i, act in enumerate(acts):
                for j, (kind, what, _, _) in enumerate(replies):
                    if kind == 'pass':
                        continue
                    got = self._replay(ctx, act, kind, what, base, fast_map, sb, log, told, mine, root)
                    if isinstance(got, tuple):
                        unread.append((got, cells[s][i], j))
                    else:
                        cells[s][i][j] = got
        if unread:
            self._read(unread)
        self.looked += 1
        value = [[sum(cells[s][i][j] for s in range(samples)) / samples for j in range(nB)] for i in range(nA)]
        mean = [sum(reply[2] * u for reply, u in zip(replies, row)) for row in value]
        best = max(range(nA), key=lambda i: (mean[i], -i))
        pick = best if mean[best] - mean[0] >= self.margin else 0
        if pick:
            self.overruled += 1
            self.overruled_mass += float(probs[order[0]])
        act = acts[pick]
        draws = [[sum(reply[2] * cells[s][i][j] for j, reply in enumerate(replies)) for i in range(nA)]
                 for s in range(samples)]            # what each candidate was worth in each sample
        self.last_report = {
            'value': round(mean[pick], 4), 'root': round(root, 4), 'samples': samples, 'sims': samples * nA * nB,
            'probs': [round(p, 3) for _, _, p, _ in replies],
            'options': sorted(((round(mean[i], 4), acts[i].label) for i in range(nA)), reverse=True),
            'mine': [round(float(probs[a]), 3) for a in order], 'order': list(order), 'pick': order[pick],
            'foe': [label for _, _, _, label in replies], 'draws': draws,
            'kinds': ['switch' if a.type == ActionType.Switch else 'status' if a.move['category'] == 'Status' else 'attack'
                      for a in acts],
        }
        self._guard(self._remember, ctx, side, obs, obs['my_team']['pivot'], act, ctx.foe[ctx.foe_pivot])
        return order[pick]

    def _replies(self, ctx, their):
        """The foe's replies: ``[(kind, what, probability, label)]`` -- ``'move'`` with the move, ``'switch'`` with the
        place in the team, ``'pass'`` when it has none -- by the policy at the foe's seat, in the world as the foe
        would see it.  A Mega or a Z use of a move counts for the move.  The probabilities of those kept share one out."""
        ctx.game.Round = _sim_round(ctx)                # the foe decides in this round (see ``_sim_round``)
        state = project(ctx.game, 1 - ctx.pid)
        mask = mask_from_state(state)
        with torch.no_grad():
            fx, fids = self.encoder.encode(state, their)
            p = torch.softmax(self.policy.forward(fx[None], fids[None], mask[None])[0][0], -1).cpu().numpy()
        fp = ctx.foe[ctx.foe_pivot]
        replies = []
        for i in fp.usable_move_ids():
            mass = float(sum(p[k] for k in (i, MEGA + i, Z_MOVE + i) if k < SWITCH))
            if mass >= LEAST_REPLY:
                replies.append(('move', fp.moves[i]['move'], mass, fp.moves[i]['move']['name']))
        bench = sorted((i for i, f in enumerate(ctx.foe) if f.alive and i != ctx.foe_pivot),
                       key=lambda i: (-p[SWITCH + i], i))
        if not (fp.vstatus.get('partiallytrapped') or fp.vstatus.get('cantescape')) \
                and sum(p[SWITCH + i] for i in bench) >= LEAST_SWITCH:
            replies += [('switch', i, float(p[SWITCH + i]), 'switch %s' % ctx.foe[i].name)
                        for i in bench[:SWITCH_TARGETS] if p[SWITCH + i] >= LEAST_REPLY]
        total = sum(mass for _, _, mass, _ in replies)
        if not total:
            return [('pass', None, 1.0, 'pass')]
        return [(kind, what, mass / total, label) for kind, what, mass, label in replies]

    def _root_value(self, ctx, x, ids, mask):
        """What the battle is worth here, as the leaf is valued: for a turn that could not be replayed or read."""
        if self.value is None:
            return ev.state_value(ctx, ctx.env0, ctx.me0, ctx.foe0, False)
        with torch.no_grad():
            return float(self.value.forward(x[None], ids[None], mask[None])[1][0])

    def _replay(self, ctx, act, kind, what, base, fast_map, sb, log, told, mine, fallback):
        """One replayed turn in the world: its value (the control, or a battle that ended), or the features of its
        leaf for the value network to read (``_read``); ``fallback`` (the value of the root) when the turn could not
        be replayed or its leaf could not be read.

        The world and the turn are the strategy AI's own (``SmartAI._simulate``, up to where it values the result):
        a copy of the field that draws from the sandbox, a copy of the seat's side, the foe's team as estimated,
        the engine's turn flow, the replacements picked as the strategy AI picks them.
        """
        log.announced, log.events = copy.deepcopy(told), []     # each turn is told of itself only
        env = clone_env(ctx.env0, ctx.sandbox)
        env._speeds_resolved = True
        game = ctx.game
        me = clone_player(ctx.side, env, log, game)
        foe = ctx.foe_player(env, log, fast_map, SeqRandom(base))
        link_traps([me, foe])
        battle = simulated_battle(game, env, by_pid(me, foe))
        theirs = {'type': ActionType.Switch, 'item': what} if kind == 'switch' else {'type': ActionType.Common, 'item': what}
        pickers = {me.pid: lambda seat: self._pick_me(ctx, env, me, foe, sb),
                   foe.pid: lambda seat: self._pick_foe(ctx, env, me, foe, sb)}
        sb.rng = SeqRandom(base)
        ctx.game.Round = _sim_round(ctx)                # the replayed turn starts at the decision; its leaf is
        try:                                             # read one round on (see ``_sim_round``)
            over = replay_turn(battle, {me.pid: act.engine, foe.pid: theirs}, pickers)
        except Exception:
            self.engine_errors += 1
            return fallback
        if self.value is None:
            return ev.state_value(ctx, env, me, foe, over)
        if over:
            return -1.0 if me.lose() else 1.0
        game.env = env
        try:
            state = project(game, me.pid)
            memory = copy.deepcopy(mine)
            memory.feed(log.events)
            return self.encoder.encode(state, memory) + (mask_from_state(state),)
        except Exception:
            self.leaf_errors += 1
            traceback.print_exc()
            return fallback

    def _read(self, unread):
        """The value network on the leaves that were read, in one batch."""
        x = np.stack([got[0] for got, _, _ in unread])
        ids = np.stack([got[1] for got, _, _ in unread])
        mask = np.stack([got[2] for got, _, _ in unread])
        with torch.no_grad():
            values = self.value.forward(x, ids, mask)[1].cpu().numpy()
        for value, (_, row, j) in zip(values, unread):
            row[j] = float(value)


class SearchPlayer(NetPlayer):
    """A ``NetPlayer`` that looks one turn ahead (``SearchAI``).

    ``checkpoint`` is the policy (a path, or the name of an archived network), ``value`` the network whose value head
    values the leaf -- a path or a name too, ``'hand'`` for the control with the strategy AI's own valuation, and
    ``None`` for the variable ``POKE_RL_VALUE``.  ``candidates`` and ``samples`` are the search's; with one candidate
    nothing is looked at and it is the ``NetPlayer``.  The temperature is not used: the policy's best action is its
    first choice.  Besides ``think`` and ``calls``, ``search`` counts what the search did.
    """

    VALUE_VARIABLE = 'POKE_RL_VALUE'      # the value network when none is given

    def __init__(self, checkpoint=None, value=None, candidates=CANDIDATES, samples=SAMPLES, seed=None, net=None):
        NetPlayer.__init__(self, checkpoint=checkpoint, seed=seed, net=net)
        value = value or os.environ.get(self.VALUE_VARIABLE)
        if value == HAND:
            self.values, self.value_checkpoint = None, HAND
        else:
            if not value:
                raise RuntimeError('SearchPlayer needs a value network: give one, name the control %r, or set %s'
                                   % (HAND, self.VALUE_VARIABLE))
            self.value_checkpoint = gallery.checkpoint_of(value)
            self.values, _ = Net.load(self.value_checkpoint)
        self.search = SearchAI(self.net, self.encoder, self.values, candidates, samples, seed if seed is not None else 0)
        self.their = Memory(1 - self.pid)      # the same public events, read from the foe's seat

    @classmethod
    def load(cls, spec, seed=None):
        """``search:<policy>[+<value>]``."""
        policy, plus, value = spec.partition('+')
        return cls(checkpoint=policy or None, value=value if plus else None, seed=seed)

    def forget(self):
        NetPlayer.forget(self)
        self.their = Memory(1 - self.pid)

    def _keep(self, events):
        NetPlayer._keep(self, events)
        self.their.feed(events)

    def load_team(self, team):
        NetPlayer.load_team(self, team)
        self.search.on_team_loaded(self)      # the strategy AI's template and memory start afresh

    def gen_action(self):
        started = time.perf_counter()
        try:
            self._catch_up()
            state = self.get_state()
            x, ids = self.encoder.encode(state, self.memory)
            action = self.search.decide(self, state, x, ids, mask_from_state(state), self.memory, self.their,
                                        getattr(self.log, 'announced', None))
        finally:
            self.think += time.perf_counter() - started
            self.calls += 1
        return engine_action(action)
