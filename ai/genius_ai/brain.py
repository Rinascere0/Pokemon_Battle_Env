"""Decision procedure of the genius AI.

:class:`GeniusAI` is the smart AI (``ai.smart_ai``) with a theory of mind.
Every turn it

1. lists its own actions and the foe's replies: every move the foe could use
   plus one reply per mon it could switch to,
2. replays every pair on the engine (the "first look") and values the result,
3. predicts the foe's reply from that payoff matrix for four kinds of
   opponent, weighted by what the foe has shown so far (``belief``),
4. takes a "second look" at the pairs that matter: it replays one more turn
   from their outcome, because who holds the initiative next turn is worth
   more than the static picture of the position shows, and
5. picks the action with the best expected value against the predicted
   replies, with a share for the worst reply.  Plays that are equally good are
   mixed, so an opponent that expects the read can not count on it.

What is believed at the start, how fast that is learned, how much more a read
has to be worth than the plain play and how wide the mixing is, is the player's
temperament (:mod:`ai.genius_ai.temperament`): one set per player, fixed for
the game.  ``GeniusAI()`` has the balanced one.
"""
import math
import time


from engine.ids import ActionType

from engine.legality import switch_limit


from data.keys import pkm_to_key

from ai.genius_ai import belief as bl
from ai.genius_ai import temperament as tm
from ai.smart_ai import evaluate as ev
from ai.smart_ai import knowledge as kn
from ai.smart_ai.brain import (NOOP_PENALTY, SCREEN_SAMPLES, SUCKER_BASE, SUCKER_STEP, SUCKER_MAX,
                                TIE_EPS, SmartAI, _Act, _CONDITIONAL, _is_setup)
from ai.smart_ai.sim import SeqRandom, by_pid, clone_env, clone_player, link_traps, replay_turn, simulated_battle

# ---- tunables (what does not depend on the player's character; the rest is in temperament.py) --
SCREEN_KEEP = 5            # how many of my actions are refined with the remaining samples (a row that
                           # is dropped here keeps only a few noisy samples: drop as few as possible)
SWITCH_TARGETS = 3         # foe bench mons considered as switch-ins (one reply column each)
SWITCH_MARGIN = 0.35       # ... while they are nearly as good for the foe as the best one
COVERAGE_USE = 0.20        # a move that can not touch the active is kept while it hits a bench mon this hard
DEEP_SAMPLES = 2           # replays per pair in the second look
DEEP_ROWS, DEEP_COLS = 5, 4   # how many of my actions / the foe's likely replies get the second look
DEEP_MARGIN = 0.75         # an action this close to the best is still in the race after the first look
MAX_CORRECTION = 1.5       # the second look may move a value this far, no further
LEAF_KEEP = 4              # actions per side in the replayed second turn
LEAF_ATTACKS = 3           # ... of which attacking moves
FIRST_SHARE = 0.6          # share of the time budget the first look may take
_STRUGGLE = 'Struggle'
SWITCH_NOOP_PENALTY = 0.04   # a switch after which nothing changed (both sides pivoted): a mild cost,
                             # so that two players that keep switching past each other do not do it for ever


class GeniusAI(SmartAI):
    """Brain of :class:`ai.players.GeniusPlayer`.

    ``style`` names a character of :mod:`ai.genius_ai.temperament` (``None``
    is the balanced one) and the keyword arguments replace single traits of it.
    ``deep`` switches the second look off (None: as the character says).
    """

    def __init__(self, samples=None, seed=None, deep=None, style=None, **character):
        SmartAI.__init__(self, samples, seed)
        self.t = tm.of(style, **character)       # my character (see temperament.py)
        self.deep = self.t.deep if deep is None else deep
        self.deep_samples = DEEP_SAMPLES
        self.types = list(self.t.prior)  # belief in each kind of opponent (see belief.TYPES)
        self.belief = None              # what I predicted the foe would do this turn
        self.vis_names = {}             # my moves: how sure the foe may be that I have them
        self.debug = {}                 # set by a caller to collect the internals of the last decision

    def on_team_loaded(self, player):
        SmartAI.on_team_loaded(self, player)
        self.types = list(self.t.prior)
        self.belief = None
        self.vis_names = {}

    # ---------------------------------------------------------------- what the foe is like
    def _calibrate(self, side, obs):
        SmartAI._calibrate(self, side, obs)
        self._learn_type(obs)

    def _learn_type(self, obs):
        """Last turn's prediction against what the foe did: evidence for the kinds that saw it coming.

        Nothing is learned when the foe had no choice or could not act (a forced
        move, a sleeping mon ...).  A mon that went down on the field did not
        switch out, whatever move it picked: that much is learned.
        """
        prev, bel = self.memory.snapshot, self.belief
        if not prev or not bel or bel['round'] != obs['round'] - 1 or bel['forced']:
            return
        foe = obs['foe_team']
        if prev['foe_pivot'] >= len(foe['pkms']):
            return
        old = foe['pkms'][prev['foe_pivot']]
        if foe['pivot'] != prev['foe_pivot'] and old.get('alive'):
            col = bel['cols'].get(('switch', foe['pivot']))
        elif not old.get('alive'):
            self.types = bl.stayed(self.types, bel['dist'],
                                   [j for (kind, _), j in bel['cols'].items() if kind == 'switch'], self.t)
            return
        else:
            used = self._foe_used_move(prev, old)
            if used is None:
                return                          # asleep, paralysed, flinched: its choice stayed hidden
            col = bel['cols'].get(('move', used))
        self.types = bl.explained(self.types, bel['dist'], col, self.t)

    def _visibility(self, side, pid, acts):
        """How sure the foe may be of each of my actions: a shown move is known, an unshown one guessed."""
        mon = side.pkms[pid]
        prior = kn.usage_prior(pkm_to_key(mon.name))
        shares = (prior or {}).get('moves') or {}
        vis = []
        for act in acts:
            v = 1.0
            if act.move is not None and act.mid >= 0 and not (mon.pp[act.mid] < mon.maxpp[act.mid]):
                share = shares.get(act.move['name'])
                if share is None:
                    # nothing typical about it: only its type betrays it
                    stab = prior is None and act.move['category'] != 'Status' and act.move['type'] in mon.attr
                    v = 0.5 if stab else bl.UNSEEN_MOVE
                else:
                    v = min(1.0, 0.25 + share)
            vis.append(v)
            if act.move is not None:
                self.vis_names[act.move['name']] = v
        return vis

    # ---------------------------------------------------------------- candidate actions
    def _my_actions(self, ctx, side, obs, usable):
        """Smart AI's list, plus attacks that can not touch the active but hit what the foe may bring in."""
        acts = SmartAI._my_actions(self, ctx, side, obs, usable)
        pivot = side.pkms[obs['my_team']['pivot']]
        shown = {a.mid for a in acts}
        me_scratch = ctx.me0.get_pivot()
        for mid in usable:
            if mid in shown:
                continue
            mv = pivot.move_infos[mid]
            if mv['category'] == 'Status' or 'selfdestruct' in mv:
                continue
            best = 0.0
            for i, other in enumerate(ctx.foe0.pkms):
                if other.alive and i != ctx.foe_pivot:
                    self.evaluator.stamp += 1
                    best = max(best, self.evaluator.damage(ctx, ctx.env0, me_scratch, other, mv)
                               / float(other.maxHP))
            if best >= COVERAGE_USE:
                acts.append(_Act(ActionType.Common, mid, mv, 0.0, -1, mv['name'], 1))
        return acts

    def _foe_actions(self, ctx, fp):
        """The foe's replies: its usable moves (Struggle once it is out of PP), then one per switch-in."""
        foe_acts = [('move', m['move'], 1.0 if m['known'] else m['weight'])
                    for m in (fp.moves[i] for i in fp.usable_move_ids())]
        if not foe_acts and all(m['pp'] <= 0 for m in fp.moves):
            # with no PP left the engine makes it Struggle: model that, or every one of my
            # actions would be valued the same and it would drift through the late game
            struggle = kn.move_info(_STRUGGLE)
            if struggle is not None:
                foe_acts.append(('move', struggle, 1.0))
        if not (fp.vstatus.get('partiallytrapped') or fp.vstatus.get('cantescape')):
            mine = ctx.me0.get_pivot()
            scored = sorted(((self._entry_score(ctx, ctx.env0, by_pid(ctx.me0, ctx.foe0), mon, mine), i)
                             for i, mon in enumerate(ctx.foe0.pkms)
                             if mon.alive and i != ctx.foe_pivot), reverse=True)
            for k, (v, i) in enumerate(scored[:SWITCH_TARGETS]):
                if k == 0 or v >= scored[0][0] - SWITCH_MARGIN:
                    foe_acts.append(('switch', i, 1.0))
        return foe_acts or [('pass', None, 1.0)]

    @staticmethod
    def _theirs(fa):
        if fa[0] == 'switch':
            return {'type': ActionType.Switch, 'item': fa[1]}
        return {'type': ActionType.Common, 'item': fa[1]}

    @staticmethod
    def _label(fa):
        if fa[0] == 'switch':
            return 'switch %d' % fa[1]
        return fa[1]['name'] if fa[1] is not None else 'pass'

    def _alpha(self):
        """How much of the score goes to the foe's worst reply (for me).

        The smart AI always keeps a quarter for it.  Here the uncertainty about
        the opponent is in the belief itself, so the margin shrinks as the
        evidence settles what kind of opponent it is: a read is only made on
        solid ground, and then it is really made.  How wide the margin is at
        most and at least is the player's character.
        """
        least, most = self.t.alpha
        return least + (most - least) * (1.0 - max(self.types))

    @staticmethod
    def _builds(ctx, base):
        """Speed build of every foe mon whose build is unknown, for one sample."""
        return {i: ((base + i * 0.381966) % 1.0) < f.p_fast
                for i, f in enumerate(ctx.foe) if f.uncertain_speed}

    # ---------------------------------------------------------------- main decision
    def _choose(self, side, obs, sb):
        self._guard(self._calibrate, side, obs)
        ctx = self._new_context(side, obs)
        team = obs['my_team']
        pivot = side.pkms[team['pivot']]
        usable = [i for i in range(len(pivot.move_infos)) if team['masks']['move'][i]]
        if not usable:
            return {'type': ActionType.Common, 'item': 0}

        acts = self._my_actions(ctx, side, obs, usable)
        fp = ctx.foe[ctx.foe_pivot]
        foe_acts = self._foe_actions(ctx, fp)
        if self.debug:
            self.debug.clear()
            self.debug.update(acts=[a.label for a in acts], foe=[self._label(fa) for fa in foe_acts])
        setup = [j for j, fa in enumerate(foe_acts) if fa[0] == 'move' and _is_setup(fa[1])]
        vis = self._visibility(side, team['pivot'], acts)
        static_value = ev.state_value(ctx, ctx.env0, ctx.me0, ctx.foe0, False)
        start = time.time()

        U, noops, counts, done, _ = self._first_look(ctx, acts, foe_acts, static_value, sb, vis, setup)
        scores, straight, dist, r = self._evaluate(U, acts, noops, counts, foe_acts, vis, setup)

        if self.deep and len(foe_acts) > 1:
            order = sorted(range(len(acts)), key=lambda i: -scores[i])
            deep_rows = [i for i in order[:DEEP_ROWS] if scores[i] >= scores[order[0]] - DEEP_MARGIN]
            deep_cols = self._deep_cols(dist, r)
            if deep_rows and deep_cols:
                corr = self._second_look(ctx, acts, foe_acts, deep_rows, deep_cols, static_value, sb,
                                         start + self.time_budget)
                if self.debug:
                    self.debug.update(corr=corr, rows=deep_rows, cols=deep_cols, first=U)
                U = self._corrected(U, corr, deep_rows)
                scores, straight, dist, r = self._evaluate(U, acts, noops, counts, foe_acts, vis, setup)
        # a read has to be worth more than the straight play by the margin of my character
        scores, reads = self._hurdled(scores, straight)

        if self.debug:
            self.debug.update(final=U, r=r, noops=noops, counts=counts, alpha=self._alpha(),
                              straight=straight)
        # best value; exact ties go to the attack, then the status move, then the switch
        best = max(scores)
        pool = [i for i, sc in enumerate(scores) if sc >= best - TIE_EPS]
        if len(pool) > 1:
            pool = [i for i in pool if acts[i].rank == min(acts[k].rank for k in pool)]
        pick = pool[0] if len(pool) == 1 else self.rng.choice(pool)
        # plays that are as good are mixed, so that a reader can not count on mine: the
        # more the foe looks like one, the wider
        margin, sharpness, widening = self.t.mix
        margin += widening * max(0.0, (self.types[-1] - tm.MIX_FROM) / (1.0 - tm.MIX_FROM))
        wide = [i for i, sc in enumerate(scores) if sc >= best - margin]
        if len(wide) > 1:
            low = min(acts[i].rank for i in wide)
            weights = [math.exp((scores[i] - best) / sharpness) * 0.5 ** (acts[i].rank - low) for i in wide]
            pick = self.rng.choices(wide, weights)[0]

        act = acts[pick]
        self.belief = {
            'round': ctx.round, 'forced': len(foe_acts) < 2,
            'cols': {(fa[0], fa[1]['name'] if fa[0] == 'move' else fa[1]): j
                     for j, fa in enumerate(foe_acts) if fa[0] != 'pass'},
            'dist': dist,
        }
        self.last_report = {
            'value': round(scores[pick], 3), 'samples': done, 'sims': done * len(acts) * len(foe_acts),
            'time': round(time.time() - start, 3), 'probs': [round(p, 2) for p in r],
            'options': sorted(((round(scores[i], 3), acts[i].label) for i in range(len(acts))), reverse=True),
            'foe': sorted(((round(p, 2), self._label(fa)) for p, fa in zip(r, foe_acts)), reverse=True),
            'types': [round(x, 2) for x in self.types],
            'style': self.t.name,
            'read': reads[pick],          # the play made is not one the foe's staying in would justify
        }
        result = self._public_action(act)
        self._guard(self._remember, ctx, side, obs, team['pivot'], act, fp)
        return result

    def _first_look(self, ctx, acts, foe_acts, static_value, sb, vis, setup):
        """Replay every (my action, foe reply) pair; after a few samples only the best actions are refined."""
        nA, nB = len(acts), len(foe_acts)
        total = [[0.0] * nB for _ in range(nA)]
        noops = [[0.0] * nB for _ in range(nA)]
        counts = [0] * nA
        start = time.time()
        samples = self.samples
        screen = min(samples, SCREEN_SAMPLES)
        rows = list(range(nA))
        budget = self.time_budget * (FIRST_SHARE if self.deep else 1.0)
        done = 0
        for s in range(samples):
            base = (s + 0.5) / samples
            fast_map = self._builds(ctx, base)
            for i in rows:
                row, nop = total[i], noops[i]
                for j, fa in enumerate(foe_acts):
                    if fa[0] == 'pass':
                        row[j] += static_value
                        continue
                    val, _, _, noop = self._simulate(ctx, acts[i], fa[0], fa[1], fa[1], base, fast_map, sb,
                                                     static_value)
                    row[j] += val
                    nop[j] += noop
                counts[i] += 1
            done = s + 1
            if s + 1 == screen and s + 1 < samples:
                U = self._average(total, counts, nB)
                first = self._evaluate(U, acts, noops, counts, foe_acts, vis, setup)[0]
                rows = sorted(sorted(range(nA), key=lambda i: -first[i])[:SCREEN_KEEP])
            elapsed = time.time() - start
            if s + 1 == screen and elapsed / (s + 1) * samples > budget:
                samples = max(screen, int(budget / max(elapsed / (s + 1), 1e-6)))
            if s + 1 >= samples:
                break
        return self._average(total, counts, nB), noops, counts, done, time.time() - start

    def _evaluate(self, U, acts, noops, counts, foe_acts, vis, setup):
        """How good my actions are: (scores, straight scores, prediction per kind, mixture).

        The scores are taken against the predicted replies ``r``; the straight
        scores against a wild foe, one that stays in and attacks.
        """
        dist = bl.predicted(U, [fa[2] for fa in foe_acts], [fa[0] == 'switch' for fa in foe_acts], vis, setup)
        r = bl.mixture(self.types, dist)
        straight = self._rank(U, acts, noops, counts, foe_acts, dist[bl.WILD])
        return self._rank(U, acts, noops, counts, foe_acts, r), straight, dist, r

    def _hurdled(self, scores, straight):
        """The scores with the price of a read, and which plays are reads.

        The straight plays are those as good as the best one against a foe that
        stays in (ties included: a second attack as good as the first is no
        read); every other play is a read.  A read has to beat the straight play
        by ``read_hurdle``: with a positive hurdle only one that is worth clearly
        more is made, with a negative one every read is paid a bonus.
        Returns ``(scores, flags)``.
        """
        top = max(straight) - TIE_EPS
        flags = [st < top for st in straight]
        hurdle = self.t.read_hurdle
        if not hurdle:
            return scores, flags
        return [sc - (hurdle if is_read else 0.0) for sc, is_read in zip(scores, flags)], flags

    def _rank(self, U, acts, noops, counts, foe_acts, r):
        moves = [j for j, fa in enumerate(foe_acts) if fa[0] == 'move']
        sw_cols = [j for j, fa in enumerate(foe_acts) if fa[0] == 'switch']
        # a conditional move misses whenever the foe does not attack: shift the attacking
        # replies towards the outcome of the foe not attacking, more after every failure seen
        dodged = min(SUCKER_MAX, SUCKER_BASE + SUCKER_STEP * self.memory.foe_cautious)
        attacks = [fa[0] == 'move' and fa[1]['category'] != 'Status' for fa in foe_acts]
        scores = []
        for i, act in enumerate(acts):
            row = U[i]
            p_sw = sum(r[j] for j in sw_cols)
            if p_sw > 0.0 and act.move is not None and act.move['name'] in _CONDITIONAL:
                miss = sum(r[j] * row[j] for j in sw_cols) / p_sw
                row = [(1.0 - dodged) * u + dodged * miss if attacks[j] else u for j, u in enumerate(row)]
            sc = bl.value(row, r, moves, self._alpha())
            if counts[i]:
                wasted = sum(p * n for p, n in zip(r, noops[i])) / counts[i]
                sc -= (NOOP_PENALTY if act.type != ActionType.Switch else SWITCH_NOOP_PENALTY) * wasted
            scores.append(sc - act.cost)
        return scores

    # ---------------------------------------------------------------- second look
    def _deep_cols(self, dist, r):
        """The foe replies worth a second look: the likely ones for each kind and for the mixture."""
        out = []
        for d in [dist[h] for h in bl.TYPES] + [r]:
            for j in sorted(range(len(d)), key=lambda k: -d[k])[:2]:
                if j not in out and len(out) < DEEP_COLS:
                    out.append(j)
        return out

    def _second_look(self, ctx, acts, foe_acts, rows, cols, static_value, sb, deadline):
        """Replay one more turn from the outcome of the pairs that matter.

        The first look values the position after the turn statically.  A turn
        that ends with me facing a mon I beat is worth more than that picture
        shows, and one that leaves me pinned is worth less: so from the outcome
        of each pair both sides move once more (as I expect them to) and the
        value of *that* position is taken instead.  Returns ``{(i, j): [sum, n]}``
        of value differences.
        """
        corr = {}
        K = self.deep_samples
        for k in range(K):
            base = (k + 0.5) / K
            fast_map = self._builds(ctx, base)
            for i in rows:
                for j in cols:
                    if time.time() > deadline:
                        return corr           # whatever was measured so far still counts
                    battle = self._root(ctx, fast_map, base)
                    val1, over, battle = self._play(
                        ctx, battle, acts[i].engine, self._theirs(foe_acts[j]), base, sb,
                        static_value, copy=False)
                    if over:
                        continue
                    val2 = self._lookahead(ctx, battle, base, sb, val1, (i, j, k))
                    if val2 is None:
                        continue
                    c = corr.setdefault((i, j), [0.0, 0])
                    c[0] += max(-MAX_CORRECTION, min(MAX_CORRECTION, val2 - val1))
                    c[1] += 1
        return corr

    @staticmethod
    def _corrected(U, corr, rows):
        """First-look values plus what the second look found.

        A pair nobody looked at twice gets the average correction of its action,
        an action that had none at all the average of all of them.
        """
        cells = dict((k, v[0] / v[1]) for k, v in corr.items() if v[1])
        if not cells:
            return U
        all_mean = sum(cells.values()) / len(cells)
        row_mean = {}
        for i in rows:
            vals = [d for (r, _), d in cells.items() if r == i]
            if vals:
                row_mean[i] = sum(vals) / len(vals)
        return [[u + cells.get((i, j), row_mean.get(i, all_mean)) for j, u in enumerate(row)]
                for i, row in enumerate(U)]

    def _root(self, ctx, fast_map, base=0.5):
        """A fresh copy of the current battle to replay a turn on: a simulated battle waiting for the turn's actions.
        From ``base`` a sleeper of hypothesis draws its sleep (``Context.foe_player``), as in the first look."""
        env = clone_env(ctx.env0, ctx.sandbox)
        me = clone_player(ctx.side, env, ctx.log, ctx.game)      # a copy of copies: nothing of the live battle
        foe = ctx.foe_player(env, ctx.log, fast_map, SeqRandom(base))
        link_traps([me, foe])
        return simulated_battle(ctx.game, env, by_pid(me, foe))

    def _play(self, ctx, battle, mine, theirs, base, sb, fallback, copy=True):
        """Replay one turn: ``(value, over, battle)``, the battle waiting for the actions of the turn after it (the battle
        is None when the engine failed).  With ``copy`` the turn is played on a copy of its own of the battle -- the field
        and the two seats copied as every simulated battle is made, a flow taken over where the copy stands -- and every
        pair of the second look is played on such a copy of the position the turn before ended in.  (Not on a copy the
        engine makes, ``TurnFlow.clone``: of a simulated battle that cost three and a half times as much when it was
        measured, and a decision of the second look makes some three hundred of them.  What the evaluator writes on the
        field and on the Pokemon is outside the engine's shape, and the engine's copy walks it attribute by attribute.)"""
        try:
            if copy:
                env = clone_env(battle.env, ctx.sandbox)
                seats = [clone_player(battle.players[pid], env, ctx.log, ctx.game) for pid in (0, 1)]
                link_traps(seats)
                battle = simulated_battle(ctx.game, env, seats)
            env = battle.env
            env._speeds_resolved = True      # this copy has one concrete build of every foe
            me, foe = battle.players[ctx.pid], battle.players[1 - ctx.pid]
            link_traps([me, foe])
            pickers = {me.pid: lambda seat: self._pick_me(ctx, env, me, foe, sb),
                       foe.pid: lambda seat: self._pick_foe(ctx, env, me, foe, sb)}
            sb.rng = SeqRandom(base)
            over = replay_turn(battle, {me.pid: mine, foe.pid: theirs}, pickers)
            return ev.state_value(ctx, env, me, foe, over), over, battle
        except Exception:
            # an engine bug must not cost the decision: the first look still stands, and the
            # break is reported (pending issue 69: silence read as the AI playing badly)
            self.engine_errors += 1
            self._report_engine_error()
            return fallback - NOOP_PENALTY, True, None

    def _lookahead(self, ctx, battle, base, sb, fallback, cell=None):
        """What the position is worth once both sides moved again, each as I expect them to."""
        env = battle.env
        me, foe = battle.players[ctx.pid], battle.players[1 - ctx.pid]
        mine = self._leaf_actions(ctx, env, by_pid(me, foe), me, foe.get_pivot(), False)
        theirs = self._leaf_actions(ctx, env, by_pid(me, foe), foe, me.get_pivot(), True)
        if not mine or not theirs:
            return None
        U = [[0.0] * len(theirs) for _ in mine]
        for i, (mact, _, _) in enumerate(mine):
            for j, (fact, _, _) in enumerate(theirs):
                U[i][j] = self._play(ctx, battle, mact, fact,
                                     (base + 0.29 * i + 0.47 * j) % 1.0, sb, fallback)[0]
        sw = [act['type'] == ActionType.Switch for act, _, _ in theirs]
        dist = bl.predicted(U, [w for _, _, w in theirs], sw,
                            [1.0 if mv is None else self.vis_names.get(mv['name'], 1.0) for _, mv, _ in mine])
        r = bl.mixture(self.types, dist)
        moves = [j for j, (act, _, _) in enumerate(theirs) if act['type'] != ActionType.Switch]
        alpha = self._alpha()
        value = max(bl.value(row, r, moves, alpha) for row in U)
        if self.debug:
            leaves = self.debug.setdefault('leaves', [])
            if len(leaves) < 40:
                leaves.append({'cell': cell, 'static': fallback, 'value': value, 'U': U, 'r': r,
                               'me': me.get_pivot().name, 'hp_me': me.get_pivot().HP,
                               'foe': foe.get_pivot().name, 'hp_foe': foe.get_pivot().HP,
                               'mine': [mv['name'] if mv else 'switch' for _, mv, _ in mine],
                               'theirs': [mv['name'] if mv else 'switch' for _, mv, _ in theirs]})
        return value

    def _leaf_actions(self, ctx, env, seats, pl, target, foe_side):
        """The few actions of one side that matter in the turn after: best attacks, best switch, a setup move.

        Returns ``[(engine action, move or None, prior weight)]``.
        """
        p = pl.get_pivot()
        mask = p.move_mask
        weights = {}
        if foe_side and 0 <= p.pkm_id < len(ctx.foe):
            weights = dict((m['move']['name'], 1.0 if m['known'] else m['weight'])
                           for m in ctx.foe[p.pkm_id].moves)
        attacks, status = [], []
        for mid, mv in enumerate(p.move_infos):
            if (mid < len(mask) and not mask[mid]) or (mid < len(p.pp) and p.pp[mid] <= 0):
                continue
            if mv['category'] != 'Status':
                self.evaluator.stamp += 1
                d = self.evaluator.damage(ctx, env, p, target, mv)
                if d > 1:
                    hp = target.HP
                    pko = 1.0 if d * 0.85 >= hp else ((d - hp) / (0.15 * d) if d >= hp else 0.0)
                    attacks.append((self.evaluator.hit_prob(env, p, target, mv)
                                    * (min(d * 0.925, hp) + 0.6 * hp * pko), mid, mv))
            elif _is_setup(mv) or ('heal' in mv and p.HP < 0.5 * p.maxHP):
                status.append((mid, mv))
        attacks.sort(key=lambda t: -t[0])
        out = [(mid, mv) for _, mid, mv in attacks[:LEAF_ATTACKS]]
        best, best_v = None, -9e9
        if sum(pl.alive) > 1 and switch_limit(p, env, target) is None:
            # a seat trapped by Magnet Pull and friends can not submit a switch; the estimate
            # does not list one either (pending issue 122: it used to switch the trapped away)
            for i, mon in enumerate(pl.pkms):
                if pl.alive[i] and i != pl.pivot:
                    v = self._entry_score(ctx, env, seats, mon, target)
                    if v > best_v:
                        best, best_v = i, v
        if best is not None:
            out.append((('switch', best), None))
        if len(out) < LEAF_KEEP and status:
            out.append(status[0])
        if not attacks and all(p.pp[mid] <= 0 for mid in range(len(p.move_infos)) if mid < len(p.pp)):
            struggle = kn.move_info(_STRUGGLE)
            if struggle is not None:
                out.insert(0, (None, struggle))      # out of PP: all it can do
        acts = []
        for key, mv in out[:LEAF_KEEP]:
            if isinstance(key, tuple):
                acts.append(({'type': ActionType.Switch, 'item': key[1]}, None, 1.0))
            else:
                acts.append(({'type': ActionType.Common, 'item': mv}, mv, weights.get(mv['name'], 1.0)))
        return acts
