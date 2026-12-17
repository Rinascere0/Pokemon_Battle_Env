"""The selective 2-ply search (``ai/neural/search2``): the search player (``ai/neural/search``, unmodified)
with one more turn of look-ahead on a budget.

Layer 1 is the 6b search verbatim: the policy's best ``candidates`` actions, the policy at the foe's seat as the
opponent model, ``samples`` simulated turns per (my action, the foe's reply), the value network on the leaves.
After the layer-1 table is read, the ``top2`` own actions its own scores rank highest are deepened: for each of
them and each sample, the continuation after the **modal** foe reply (the one the opponent model rates most
likely; every other reply keeps its 1-ply leaf) is looked at once more -- a small joint evaluation at that next
decision: the policy rates the own actions there (its best ``k2``) and, from the same world projected for the
foe's seat, the replies; every (own action, the foe's reply) pair is replayed with a fresh hidden draw, the new
leaves are read by the value network in one batch, and the branch's cell for the modal reply becomes ``max over
own actions of the expectation over the replies``.  The backup, the margin, the report -- everything else -- is
the parent's.  The second layer reads only what the seat may know at that simulated point (``project`` and a
copy of its memory fed the turn's public events); the two sides move simultaneously, as they do in the parent.

The seat is ``qsearch:<policy>[+<value>]`` (``ai/neural/record.build_seat`` reads it): an explicitly opted-in
high-strength preset.  The default seats of the line are unchanged: ``search:...`` (1-ply) is the default, the
deployment configurations ``k4s2_b2`` (balanced) and ``k2s2_b2`` (low latency) keep their meanings.  The knobs
(``candidates`` 4, ``samples`` 2, ``top2`` 2, ``k2`` 2, ``s2`` 1) are the ones the round measured.

Latency, measured (PLAN.md of the 2026-12-11 training line, section Q): clean-load single-process
single-thread wall clock per turn decision, the median and the 95th percentile over all decisions of 50 games
(25 swap pairs) -- ``k4s2_b2`` 43.1 ms med / 66.2 ms P95; the 1-ply arm with samples raised to 5, 84.3 / 146.8;
this preset 102.2 / 129.9.  On a frozen independent schedule (500 fresh swap pairs, five seeds), against the
deployment baseline this preset is worth +3.38 points on Smart (95% interval [+0.61, +6.12]) and +3.97 on
Genius ([+0.99, +7.07]) for that latency; whether it also beats an equal-latency 1-ply arm was not established
at the round's pre-set bar (dev +3.78 [+1.31, +6.21], confirm +2.23 [-0.80, +5.36]) and is recorded as such.
"""
import copy
import traceback
import numpy as np
import torch

from ai.neural import search as S
from ai.neural.encode import mask_from_state
from ai.neural.env import SWITCH
from ai.neural.search import SearchAI, SearchLog, SearchPlayer, _act_of, _sim_round
from ai.smart_ai import evaluate as ev
from ai.smart_ai.sim import (SeqRandom, by_pid, clone_env, clone_player, link_traps, replay_turn,
                             simulated_battle)
from engine.project import project

PREFIX = 'qsearch:'        # the seat prefix record.build_seat reads
TOP2 = 2                   # the own actions of the layer-1 ranking that are deepened
K2 = 2                     # the own actions the policy proposes at the second layer
S2 = 1                     # hidden draws per (own action, the foe's reply) at the second layer


class TwoPlySearchAI(SearchAI):
    """The 6b search with the selective second layer.  Counted besides the parent's: ``deepened`` (branch-sample
    continuations looked at once more), ``sims2`` (second-layer replays), ``deep2_errors`` (a second layer that
    could not be set up; the branch keeps its 1-ply value)."""

    def __init__(self, policy, encoder, value=None, candidates=S.CANDIDATES, samples=S.SAMPLES, seed=None,
                 top2=TOP2, k2=K2, s2=S2):
        SearchAI.__init__(self, policy, encoder, value, candidates, samples, seed)
        self.top2, self.k2, self.s2 = max(0, int(top2)), max(1, int(k2)), max(1, int(s2))
        self.deepened = self.sims2 = self.deep2_errors = 0

    # ---------------------------------------------------------------- the decision (layer 1 + deepen)
    def _search(self, side, obs, x, ids, mask, probs, order, mine, their, told, sb):
        self._guard(self._calibrate, side, obs)
        ctx = self._new_context(side, obs)
        told = copy.deepcopy(told) if told is not None else S.Told()
        log = SearchLog(told)
        ctx.game.log, ctx.game.utils = log, S.Utils(log)
        ctx.log, ctx.utils = ctx.game.log, ctx.game.utils
        ctx.game.env = ctx.env0
        acts = [_act_of(action, side, side.pkms[obs['my_team']['pivot']]) for action in order]
        replies = self._replies(ctx, their)
        nA, nB = len(acts), len(replies)
        root = self._root_value(ctx, x, ids, mask)
        samples = max(1, int(self.samples))
        cells = [[[root] * nB for _ in range(nA)] for _ in range(samples)]
        unread, worlds = [], {}
        j_star = self._modal(replies)
        for s in range(samples):
            base = (s + 0.5) / samples
            fast_map = {i: ((base + i * 0.381966) % 1.0) < f.p_fast
                        for i, f in enumerate(ctx.foe) if f.uncertain_speed}
            for i, act in enumerate(acts):
                for j, (kind, what, _, _) in enumerate(replies):
                    if kind == 'pass':
                        continue
                    got, world = self._replay_full(ctx, act, kind, what, base, fast_map, sb, log, told, mine,
                                                   root, keep=(j == j_star))
                    if isinstance(got, tuple):
                        unread.append((got, cells[s][i], j))
                        if world is not None:
                            worlds[(i, s)] = world          # every own action's modal-reply leaf, until the ranking is known
                    else:
                        cells[s][i][j] = got
        if unread:
            self._read(unread)
        self.looked += 1
        had2 = self.sims2                               # the second layer's replays of this decision alone
        deepened = self._deepen(ctx, sb, cells, worlds, order, replies, their, samples, root)
        value = [[sum(cells[s][i][j] for s in range(samples)) / samples for j in range(nB)] for i in range(nA)]
        mean = [sum(reply[2] * u for reply, u in zip(replies, row)) for row in value]
        best = max(range(nA), key=lambda i: (mean[i], -i))
        pick = best if mean[best] - mean[0] >= self.margin else 0
        if pick:
            self.overruled += 1
            self.overruled_mass += float(probs[order[0]])
        act = acts[pick]
        draws = [[sum(reply[2] * cells[s][i][j] for j, reply in enumerate(replies)) for i in range(nA)]
                 for s in range(samples)]
        self.last_report = {
            'value': round(mean[pick], 4), 'root': round(root, 4), 'samples': samples,
            'sims': samples * nA * nB + (self.sims2 - had2), 'sims2': self.sims2 - had2, 'deepened': deepened,
            'probs': [round(p, 3) for _, _, p, _ in replies],
            'options': sorted(((round(mean[i], 4), acts[i].label) for i in range(nA)), reverse=True),
            'mine': [round(float(probs[a]), 3) for a in order], 'order': list(order), 'pick': order[pick],
            'foe': [label for _, _, _, label in replies],
            'draws': draws,
            'kinds': ['switch' if a.type == S.ActionType.Switch else 'status' if a.move['category'] == 'Status' else 'attack'
                      for a in acts],
        }
        self._guard(self._remember, ctx, side, obs, obs['my_team']['pivot'], act, ctx.foe[ctx.foe_pivot])
        return order[pick]

    @staticmethod
    def _modal(replies):
        """The foe reply the opponent model rates most likely (``None`` when it has none at all)."""
        return max((j for j, reply in enumerate(replies) if reply[0] != 'pass'),
                   key=lambda j: replies[j][2], default=None)

    # ---------------------------------------------------------------- the parent's replay, keeping the world
    def _replay_full(self, ctx, act, kind, what, base, fast_map, sb, log, told, mine, fallback, keep=False):
        """One replayed layer-1 turn (the parent's ``_replay`` body): its value, or the features of its leaf for
        the value network to read.  When ``keep``, the world the replay left is returned with the features, for
        the second layer to look at."""
        log.announced, log.events = copy.deepcopy(told), []     # each turn is told of itself only
        env = clone_env(ctx.env0, ctx.sandbox)
        env._speeds_resolved = True
        game = ctx.game
        me = clone_player(ctx.side, env, log, game)
        foe = ctx.foe_player(env, log, fast_map, SeqRandom(base))
        link_traps([me, foe])
        battle = simulated_battle(game, env, by_pid(me, foe))
        theirs = {'type': S.ActionType.Switch, 'item': what} if kind == 'switch' \
            else {'type': S.ActionType.Common, 'item': what}
        pickers = {me.pid: lambda seat: self._pick_me(ctx, env, me, foe, sb),
                   foe.pid: lambda seat: self._pick_foe(ctx, env, me, foe, sb)}
        sb.rng = SeqRandom(base)
        ctx.game.Round = _sim_round(ctx)                # the replayed turn starts at the decision; its leaf is
        try:                                             # read one round on (see ``_sim_round``)
            over = replay_turn(battle, {me.pid: act.engine, foe.pid: theirs}, pickers)
        except Exception:
            self.engine_errors += 1
            return fallback, None
        if self.value is None:
            return ev.state_value(ctx, env, me, foe, over), None
        if over:
            return (-1.0 if me.lose() else 1.0), None
        game.env = env
        try:
            state = project(game, me.pid)
            memory = copy.deepcopy(mine)
            memory.feed(log.events)
            x, ids = self.encoder.encode(state, memory)
            mask_leaf = mask_from_state(state)
            world = None
            if keep:
                world = (x, ids, mask_leaf, env, me, foe, memory, list(log.events), copy.deepcopy(log.announced))
            return (x, ids, mask_leaf), world
        except Exception:
            self.leaf_errors += 1
            traceback.print_exc()
            return fallback, None

    # ---------------------------------------------------------------- the second layer
    def _deepen(self, ctx, sb, cells, worlds, order, replies, their, samples, root):
        """The modal-reply continuations of the ``top2`` best own actions of the layer-1 ranking, valued one turn
        deeper.  Returns the own actions deepened, as the layer-1 order's action ids."""
        j_star = self._modal(replies)
        if j_star is None or not worlds:
            return []
        nB = len(replies)
        value = [[sum(cells[s][i][j] for s in range(samples)) / samples for j in range(nB)] for i in range(len(order))]
        mean = [sum(reply[2] * u for reply, u in zip(replies, row)) for row in value]
        top = [i for i, _ in sorted(enumerate(mean), key=lambda t: (-t[1], t[0]))[:self.top2]]
        plans = []
        for i in top:
            for s in range(samples):
                world = worlds.get((i, s))
                cell = cells[s][i][j_star]
                if world is None or not isinstance(cell, float) or cell in (1.0, -1.0, root):
                    continue                       # the replay failed, the battle ended, or nothing was kept
                try:
                    plan = self._layer2_setup(ctx, world, their, root)
                except Exception:
                    self.deep2_errors += 1
                    traceback.print_exc()
                    continue
                if plan is not None:
                    plans.append((i, s, plan))
        if not plans:
            return []
        unread = []
        for _i, s, plan in plans:
            for a2, j2, base2 in self._layer2_jobs(plan, s):
                got = self._layer2_replay(ctx, plan, plan['acts2'][a2], plan['replies2'][j2], base2, sb, root)
                if isinstance(got, tuple):
                    unread.append((got, plan['rows'][a2], j2))
                else:
                    plan['rows'][a2][j2] = got
        if unread:
            self._read(unread)                     # the parent's batched read: (features, row, column)
        changed = []
        for i, s, plan in plans:
            branch = max(self._backed(plan['rows'][a2], plan['replies2']) for a2 in range(len(plan['acts2'])))
            cells[s][i][j_star] = branch
            changed.append(order[i])
        self.deepened += len(plans)
        return changed

    @staticmethod
    def _backed(row, replies):
        """The expectation of one second-layer own action over the replies (the leaf's own value when the foe
        has none at all)."""
        terms = [(j, reply) for j, reply in enumerate(replies) if reply[0] != 'pass']
        return sum(reply[2] * row[j] for j, reply in terms) if terms else row[0]

    def _layer2_setup(self, ctx, world, their, root):
        """What the second layer needs from one leaf world: the policy's own candidates on the leaf, and the
        foe's replies as the foe would see that world (its projection, its memory fed the turn's public events).
        ``None`` when the leaf offers nothing to choose."""
        x, ids, mask, env1, me1, foe1, mem1, events1, announced1 = world
        with torch.no_grad():
            logits = self.policy.forward(x[None], ids[None], mask[None])[0][0]
            probs = torch.softmax(logits, -1).cpu().numpy()
        legal = [int(a) for a in np.flatnonzero(mask)]
        order2 = sorted(legal, key=lambda a: (-probs[a], a))[:self.k2]
        if not order2:
            return None
        acts2 = [_act_of(action, me1, me1.pkms[me1.pivot]) for action in order2]
        their2 = copy.deepcopy(their)
        their2.feed(events1)
        saved = (ctx.game.env, ctx.game.log, ctx.game.utils)
        tmp = SearchLog(copy.deepcopy(announced1))
        ctx.game.env, ctx.game.log, ctx.game.utils = env1, tmp, S.Utils(tmp)
        try:
            ctx.game.Round = _sim_round(ctx, 1)         # the leaf world stands one replayed turn past the
            state_foe = project(ctx.game, 1 - me1.pid)   # decision (see ``_sim_round``)
        finally:
            ctx.game.env, ctx.game.log, ctx.game.utils = saved
        fmask = mask_from_state(state_foe)
        with torch.no_grad():
            fx, fids = self.encoder.encode(state_foe, their2)
            fp_probs = torch.softmax(self.policy.forward(fx[None], fids[None], fmask[None])[0][0], -1).cpu().numpy()
        replies2 = self._replies2(fp_probs, ctx, foe1)
        return dict(acts2=acts2, rows=[[root] * len(replies2) for _ in acts2], replies2=replies2,
                    env1=env1, me1=me1, foe1=foe1, mem1=mem1, events1=events1, announced1=announced1)

    def _layer2_jobs(self, plan, s):
        """The (own action, the foe's reply) pairs of one second layer, each with its fresh hidden draw."""
        for a2 in range(len(plan['acts2'])):
            for j2, (kind2, _, _, _) in enumerate(plan['replies2']):
                if kind2 == 'pass':
                    continue
                yield a2, j2, ((s + 0.5) + 0.5) % 1.0

    def _layer2_replay(self, ctx, plan, act2, reply2, base2, sb, fallback):
        """One replayed second-layer turn from the leaf world: its value, or the features of its new leaf for the
        value network (the parent's replay, begun from the world the first replay left)."""
        self.sims2 += 1
        kind2, what2 = reply2[0], reply2[1]
        log2 = SearchLog(copy.deepcopy(plan['announced1']))
        ctx.game.log, ctx.game.utils = log2, S.Utils(log2)
        env2 = clone_env(plan['env1'], sb)
        env2._speeds_resolved = True
        me2 = clone_player(plan['me1'], env2, log2, ctx.game)
        foe2 = clone_player(plan['foe1'], env2, log2, ctx.game)
        link_traps([me2, foe2])
        battle = simulated_battle(ctx.game, env2, by_pid(me2, foe2))
        theirs2 = {'type': S.ActionType.Switch, 'item': what2} if kind2 == 'switch' \
            else {'type': S.ActionType.Common, 'item': what2}
        pickers = {me2.pid: lambda seat: self._pick_me(ctx, env2, me2, foe2, sb),
                   foe2.pid: lambda seat: self._pick_foe(ctx, env2, me2, foe2, sb)}
        sb.rng = SeqRandom(base2)
        ctx.game.Round = _sim_round(ctx, 1)             # the replayed turn starts at the leaf; its leaf is read
        try:                                             # one round past that (see ``_sim_round``)
            over = replay_turn(battle, {me2.pid: act2.engine, foe2.pid: theirs2}, pickers)
        except Exception:
            self.engine_errors += 1
            return fallback
        if self.value is None:
            return ev.state_value(ctx, env2, me2, foe2, over)
        if over:
            return -1.0 if me2.lose() else 1.0
        ctx.game.env = env2
        try:
            state = project(ctx.game, me2.pid)
            memory = copy.deepcopy(plan['mem1'])
            memory.feed(log2.events)
            return self.encoder.encode(state, memory) + (mask_from_state(state),)
        except Exception:
            self.leaf_errors += 1
            traceback.print_exc()
            return fallback

    def _replies2(self, fp_probs, ctx, foe1):
        """The foe's replies at the second layer, the parent's ``_replies`` rule on the leaf world: the move and
        switch data of the estimate for the leaf's pivot, the probabilities the policy gave the foe's own view."""
        fp = ctx.foe[foe1.pivot]
        replies = []
        for i in fp.usable_move_ids():
            mass = float(sum(fp_probs[k] for k in (i, S.MEGA + i, S.Z_MOVE + i) if k < SWITCH))
            if mass >= S.LEAST_REPLY:
                replies.append(('move', fp.moves[i]['move'], mass, fp.moves[i]['move']['name']))
        bench = sorted((i for i, f in enumerate(ctx.foe) if f.alive and i != foe1.pivot),
                       key=lambda i: (-fp_probs[SWITCH + i], i))
        if not (fp.vstatus.get('partiallytrapped') or fp.vstatus.get('cantescape')) \
                and sum(fp_probs[SWITCH + i] for i in bench) >= S.LEAST_SWITCH:
            replies += [('switch', i, float(fp_probs[SWITCH + i]), 'switch %s' % ctx.foe[i].name)
                        for i in bench[:S.SWITCH_TARGETS] if fp_probs[SWITCH + i] >= S.LEAST_REPLY]
        total = sum(mass for _, _, mass, _ in replies)
        if not total:
            return [('pass', None, 1.0, 'pass')]
        return [(kind, what, mass / total, label) for kind, what, mass, label in replies]


class TwoPlySearchPlayer(SearchPlayer):
    """``SearchPlayer`` whose ``SearchAI`` is a :class:`TwoPlySearchAI` (``top2``/``k2``/``s2`` ride the payload;
    everything else is the parent's)."""

    def __init__(self, checkpoint=None, value=None, candidates=S.CANDIDATES, samples=S.SAMPLES, seed=None,
                 top2=TOP2, k2=K2, s2=S2, net=None):
        SearchPlayer.__init__(self, checkpoint=checkpoint, value=value, candidates=candidates, samples=samples,
                              seed=seed, net=net)
        self.search = TwoPlySearchAI(self.net, self.encoder, self.values, candidates, samples,
                                     seed if seed is not None else 0, top2=top2, k2=k2, s2=s2)
