"""Decision procedure of the smart AI.

Every turn the AI

1. enumerates its own candidate actions (each usable move, its Mega / Z variant
   when legal, each possible switch),
2. enumerates what the foe's active Pokemon could do (revealed moves, weighted
   guesses for hidden ones, switching out),
3. replays every combination on a world of its own with the real engine (a
   handful of quasi-random samples integrates accuracy, crits, speed ties
   and the foe's unknown speed / switch-in), and
4. scores the resulting states and picks the action with the best expected
   value against a foe that answers sensibly (plus a safety margin against
   the worst reply).

The world of step 3 is made of what the seat is entitled to, and of nothing of the live battle: the field is the one
the observation tells of (``engine.turn.field_like``), the AI's own side is copied as the engine copies one
(``engine.turn.side_of``: the one place the live seat is asked of anything), the foe's team is the AI's estimate of it
and its hypotheses, and the engine draws from the sandbox of the decision.  The same goes for what the AI learns of the
foe between its decisions: it reads its own side there in the engine's copy and the field in the observation.

Turns that accomplish nothing (healing at full HP, a status move on an already
statused target ...) are penalised, which is what keeps the AI from the
"random useful-looking status move" behaviour of the older AIs.
"""
import math
import random
import sys
import time
import traceback
import types


from engine.ids import ActionType
from engine.rules.moves import PROTECT_MOVES as protect_moves


from data.keys import pkm_to_key
from engine.legality import switch_limit
from engine.queries import gen_z_move, get_attr_fac, imm_ground

from engine.turn import field_like, side_of
from ai.smart_ai import evaluate as ev
from ai.smart_ai import knowledge as kn
from ai.smart_ai.model import Context, Memory
from ai.smart_ai.sim import (SIM_LOCK, Sandbox, SeqRandom, _noop_print, by_pid, clone_env, clone_player,
                              fresh_template, link_traps, replay_turn, simulated_battle)

# ---- tunables --------------------------------------------------------------
DEFAULT_SAMPLES = 8        # simulated samples per (my action x foe action)
SCREEN_SAMPLES = 4         # samples after which only the best actions are refined
SCREEN_KEEP = 3            # how many of my actions are refined with the remaining samples
TIME_BUDGET = 3.0          # soft cap in seconds for the simulations of one turn
BETA = 6.0                 # how rational the foe is assumed to be (softmax over its replies)
ALPHA = 0.25               # weight of the worst-case reply in the final score
P_FOE_SWITCH = 0.2         # assumed chance the foe switches its active out
P_FOE_SWITCH_DOOMED = 0.33 # ... when its active is about to be KO'd
P_FOE_SWITCH_STREAK = 0.25 # ... more after every further switch the foe made in a row
P_FOE_SWITCH_MAX = 0.75
Z_COST_PER_FOE = 0.05      # a Z move is a one-shot resource: keep it while the foe is numerous
NOOP_PENALTY = 0.12        # cost of a turn in which nothing happened at all
PROTECT_PENALTY = 0.05     # protect only stalls: make it prove it is worth a turn
PROTECT_REPEAT_PENALTY = 0.12  # Protect right after Protect only works one time in three
TIE_EPS = 0.004            # actions this close to the best are picked at random
# measured damage this far from the assumed set proves the foe runs another build
MATCH_LO, MATCH_HI = 0.62, 1.55
_SPEED_WEATHER = ('RainDance', 'sunnyday', 'Sandstorm', 'hail', 'desolateland', 'primordialsea')   # Swift Swim and friends
# Intimidate of a mon that comes in scales the physical hit it gives / takes that turn
_INTIMIDATED, _UNMOVED, _PROVOKED = 2.0 / 3.0, 1.0, 1.5
_DEFY_INTIMIDATE = ('Contrary', 'Clear Body', 'White Smoke', 'Hyper Cutter', 'Inner Focus', 'Own Tempo')
_RISE_FROM_INTIMIDATE = ('Defiant', 'Competitive')
# Sucker Punch only works against an attacking foe; assume the foe plays around
# it, more so after every time it was seen failing
_CONDITIONAL = ('Sucker Punch',)
SUCKER_BASE, SUCKER_STEP, SUCKER_MAX = 0.1, 0.2, 0.5
SETUP_FLOOR = 0.12          # least likely share of the foe's boosting moves

_PROTECT = set(protect_moves) | {'Spiky Shield', "King's Shield", 'Baneful Bunker'}
_LOCK_MOVES = ('Outrage', 'Petal Dance', 'Thrash', 'Rollout', 'Ice Ball', 'Uproar')
_WEATHER_ABILITIES = ('Drizzle', 'Drought', 'Sand Stream', 'Snow Warning', 'Desolate Land', 'Primordial Sea',
                      'Delta Stream', 'Grassy Surge', 'Misty Surge', 'Electric Surge', 'Psychic Surge')
_HAZARDS = ('Stealth Rock', 'Spikes', 'Toxic Spikes', 'Sticky Web')
# two-turn moves of this engine (``charge`` flag) that also make the user unreachable
_OFF_FIELD = ('Fly', 'Dig', 'Bounce', 'Dive', 'Shadow Force', 'Phantom Force')
_SUN_CHARGE = ('Solar Beam', 'Solar Blade')
_REACHES_HIDDEN = (('Thunder', 'Fly'), ('Thunder', 'Bounce'), ('Earthquake', 'Dig'))
_SELF_SIDE = ('self', 'allySide')
_KEY_VSTATUS = ('confusion', 'leechseed', 'taunt', 'disable', 'encore', 'curse', 'substitute',
                'attract', 'nightmare', 'partiallytrapped', 'yawn', 'cantescape')

# moves whose damage the AI can not attribute to the foe's stats -> no calibration
_UNCLEAN = ('Counter', 'Mirror Coat', 'Endeavor', 'Nature\'s Madness', 'Super Fang', 'Guillotine',
            'Horn Drill', 'Fissure', 'Sheer Cold', 'Electro Ball', 'Gyro Ball', 'Acrobatics',
            'Knock Off', 'Stored Power', 'Return', 'Frustration', 'Weather Ball', 'Facade',
            'Payback', 'Assurance', 'Avalanche', 'Revenge', 'Punishment', 'Grass Knot', 'Low Kick',
            'Heavy Slam', 'Heat Crash', 'Crush Grip', 'Wring Out', 'Flail', 'Reversal', 'Trump Card',
            'Hidden Power', 'Pursuit', 'Rollout', 'Ice Ball', 'Spite', 'Psycho Boost', 'Foul Play',
            'Body Press', 'Steel Beam', 'Mind Blown', 'Explosion', 'Self-Destruct', 'Final Gambit')


class _Act:
    """One candidate of mine: a move (plain / Mega / Z) or a switch."""

    __slots__ = ('type', 'mid', 'move', 'engine', 'cost', 'idx', 'label', 'rank')

    def __init__(self, type_, mid=-1, move=None, cost=0.0, idx=-1, label='', rank=0, z_item=None):
        self.type = type_
        self.mid = mid
        self.move = move
        self.cost = cost
        self.idx = idx
        self.label = label
        self.rank = rank          # tie-break preference: 0 attack, 1 status move, 2 switch
        # what the engine receives (Game.send turns Z moves into their Z form)
        self.engine = ({'type': type_, 'item': idx} if type_ == ActionType.Switch else
                       {'type': type_, 'item': gen_z_move(move, z_item) if type_ == ActionType.Z_Move else move})


def _is_clean(mv):
    """Damaging move whose damage depends only on stats / types / power."""
    if mv['category'] == 'Status' or mv['name'] in _UNCLEAN:
        return False
    if mv['basePower'] < 40 or 'damage' in mv or 'multihit' in mv or 'ohko' in mv:
        return False
    return 'charge' not in (mv.get('flags') or {})


def _is_setup(mv):
    """A move the foe could set up with: raises its own attack or speed."""
    boosts = mv.get('boosts')
    if not boosts or mv.get('target', 'self') != 'self':
        return False
    return sum(v for k, v in boosts.items() if v > 0 and k in ('atk', 'spa', 'spe')) > 0


def _entry_factor(entering, facing, physical):
    """How Intimidate of the switching-in mon scales a physical hit of that same turn."""
    if not physical or entering.current_ability != 'Intimidate':
        return 1.0
    if facing.current_ability in _DEFY_INTIMIDATE:
        return _UNMOVED
    return _PROVOKED if facing.current_ability in _RISE_FROM_INTIMIDATE else _INTIMIDATED


def _seen(info, pid):
    """Mon-like stand-in for a foe known only from the observation (for entry hazard costs)."""
    ability = info.get('ability')
    return types.SimpleNamespace(attr=list(info.get('type') or []),
                                 ability=None if ability == 'unrevealed' else ability, item=None,
                                 pid=pid,
                                 # every volatile status imm_ground reads: a Flying type over Spikes got to the last one
                                 vstatus={'smackdown': 0, 'magnetrise': 0, 'telekinesis': 0, 'roost': 0})


# "my mon just switched in": what its HP does at the end of the turn by itself
_AS_IF_SWITCH = types.SimpleNamespace(type=ActionType.Switch, move=None)


def _turn_signature(me, foe, env):
    """What a turn can change; if it is identical afterwards the turn achieved nothing."""
    p, f = me.get_pivot(), foe.get_pivot()
    s0, s1 = env.side_condition
    return (sum(m.HP for m in me.pkms), sum(m.HP for m in foe.pkms), p.status, f.status,
            tuple(p.stat_lv.values()), tuple(f.stat_lv.values()),
            tuple(bool(p.vstatus[k]) for k in _KEY_VSTATUS),
            tuple(bool(f.vstatus[k]) for k in _KEY_VSTATUS),
            sum(s0.values()), sum(s1.values()), env.weather, env.terrain)


class SmartAI:
    """Brain of :class:`ai.players.SmartPlayer` (usable with any Player subclass)."""

    def __init__(self, samples=None, seed=None):
        self.samples = samples or DEFAULT_SAMPLES
        self.time_budget = TIME_BUDGET
        # a private generator unless told the seed: drawing one from the module's random
        # moved the whole seeded stream by building a player (pending issue 75)
        self.rng = random.Random(seed)
        self.memory = Memory()
        self.evaluator = ev.Evaluator()
        self.template = None
        self.sandbox = None
        self.last_report = None
        self.errors = 0            # decisions that fell back to the simple heuristic
        self.engine_errors = 0     # engine exceptions inside simulations

    # ---------------------------------------------------------------- lifecycle
    def on_team_loaded(self, player):
        """Call right after the player loaded a fresh team (start of a battle)."""
        self.template = None
        self.memory.reset()
        self.last_report = None
        if getattr(player, 'pkms', None):
            self.template = fresh_template(side_of(player).pkms[0])     # of a copy: its containers are the copy's own

    # ---------------------------------------------------------------- API
    def decide_action(self, player, obs):
        """``player`` is the seat that is to act; of it the AI asks one thing, its own side as the engine copies it
        (``side_of``), and decides out of that and of ``obs``."""
        try:
            with SIM_LOCK, Sandbox() as sb:
                self.sandbox = sb
                return self._choose(side_of(player), obs, sb)
        except Exception:
            self.errors += 1
            traceback.print_exc()
            return self._fallback_action(obs)

    def decide_switch(self, player, obs, switch_type):
        try:
            with SIM_LOCK, Sandbox() as sb:
                self.sandbox = sb
                return self._choose_switch(side_of(player), obs, sb)
        except Exception:
            self.errors += 1
            traceback.print_exc()
            return self._fallback_switch(obs)

    @staticmethod
    def _guard(fn, *args):
        """Bookkeeping must never cost the decision."""
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()

    def _new_context(self, side, obs):
        """The world of a decision, made of the seat's side (as the engine copied it) and of the observation: the
        field is the one the observation tells of, drawing from the sandbox and reporting nowhere."""
        field = field_like(obs['env'], self.sandbox, _noop_print)
        ctx = Context(self, side, field, obs)
        self.evaluator.reset(ctx.utils)
        return ctx

    # ---------------------------------------------------------------- static evaluation helpers
    def _ids_for(self, mon, seats):
        """The moves to value ``mon`` with: as of one on the field when its seat (``seats``, by ``pid``) has
        it out, as of one on the bench otherwise."""
        return ev.usable_ids(mon) if seats[mon.pid].pivot == mon.pkm_id else ev.bench_ids(mon)

    def _entry_score(self, ctx, env, seats, mon, target):
        """Static value of facing ``target`` with ``mon`` (after entry hazards); ``seats`` are the two seats
        of the battle the two sit in, by ``pid``."""
        if not target.alive or not mon.alive:
            return 0.0
        self.evaluator.stamp += 1
        mon.calc_stat(env, target)
        target.calc_stat(env, mon)
        t_w = None
        if target.pid != ctx.pid and target.pkm_id < len(ctx.foe_weights):
            t_w = ctx.foe_weights[target.pkm_id]
        return self.evaluator.exchange(ctx, env, mon, target, self._ids_for(mon, seats), None,
                                       self._ids_for(target, seats), t_w) - ev.entry_cost(env, mon)

    def _pick_me(self, ctx, env, me, foe, sb):
        """Replacement I bring in after a faint / pivot move inside a simulation."""
        target = foe.get_pivot()
        best, best_v = None, -9e9
        for i, mon in enumerate(me.pkms):
            if me.alive[i] and i != me.pivot:
                v = self._entry_score(ctx, env, by_pid(me, foe), mon, target)
                if v > best_v:
                    best, best_v = i, v
        if best is None:
            best = next((i for i, a in enumerate(me.alive) if a), 0)
        return best

    def _pick_foe(self, ctx, env, me, foe, sb):
        """Replacement the foe is assumed to bring in (best counter, sometimes second best)."""
        target = me.get_pivot()
        scored = []
        for i, mon in enumerate(foe.pkms):
            if foe.alive[i] and i != foe.pivot:
                scored.append((self._entry_score(ctx, env, by_pid(me, foe), mon, target), i))
        if not scored:
            return next((i for i, a in enumerate(foe.alive) if a), 0)
        scored.sort(reverse=True)
        return scored[0][1] if len(scored) == 1 or sb.rng.random() < 0.7 else scored[1][1]

    def _naive_index(self, ctx, acts):
        """Index of my best plain attack (what a simple foe expects me to do)."""
        a = ctx.me0.get_pivot()
        b = ctx.foe0.get_pivot()
        best, best_v = 0, -1.0
        if b.alive:
            self.evaluator.stamp += 1
            for i, act in enumerate(acts):
                if act.type == ActionType.Common and act.move is not None and act.move['category'] != 'Status':
                    d = self.evaluator.damage(ctx, ctx.env0, a, b, act.move)
                    v = d if d < b.HP else b.HP * 3
                    if v > best_v:
                        best, best_v = i, v
        return best

    def _foe_switch_candidates(self, ctx, fp):
        """Foe bench mons ranked by how well they face my active (best two).

        None at all when the foe's active may not switch out at its next turn: a seat could not
        submit that, so the estimate does not list it (``engine.legality.switch_limit``; pending
        issue 122: a mon Magnet Pull held used to be switched away in every evaluation)."""
        if switch_limit(ctx.foe0.pkms[ctx.foe_pivot], ctx.env0, ctx.me0.get_pivot()) is not None:
            return []
        mine = ctx.me0.get_pivot()
        scored = []
        for i, mon in enumerate(ctx.foe0.pkms):
            if mon.alive and i != ctx.foe_pivot:
                scored.append((self._entry_score(ctx, ctx.env0, by_pid(ctx.me0, ctx.foe0), mon, mine), i))
        if not scored:
            return []
        scored.sort(reverse=True)
        return scored[:2]

    # ---------------------------------------------------------------- candidate generation
    def _pointless_status(self, mv, user, fp, env, my_pid):
        """True for a status move that provably achieves nothing right now in this engine."""
        name = mv['name']
        flags = mv.get('flags') or {}
        if ('heal' in mv or 'heal' in flags or name == 'Rest') and user.HP >= user.maxHP:
            return True
        if mv.get('boosts') and mv.get('target', 'self') == 'self':
            if all(user.stat_lv[s] >= 6 for s, lv in mv['boosts'].items() if lv > 0):
                return True
        if mv.get('status') and mv.get('target') not in _SELF_SIDE and fp.status:
            return True
        vs = mv.get('volatileStatus')
        if vs and vs not in _PROTECT and mv.get('target') not in _SELF_SIDE and fp.vstatus.get(vs):
            return True
        side = env.side_condition[my_pid if mv.get('target') in _SELF_SIDE else 1 - my_pid]
        cond = mv.get('sideCondition')
        if cond:
            if cond == 'spikes' and side['spikes'] >= 3:
                return True
            if cond == 'toxicspikes' and side['toxicspikes'] >= 2:
                return True
            if cond not in ('spikes', 'toxicspikes') and side.get(cond, 0) > 0:
                return True
        if mv.get('weather') and env.weather == mv['weather'] and env.weather_turn > 0:
            return True
        if mv.get('terrain') and env.terrain == mv['terrain'] and env.terrain_turn > 0:
            return True
        pw = mv.get('pseudoWeather')
        if pw and env.pseudo_weather.get(pw, 0) > 0 and 'room' not in pw:
            return True
        return False

    def _sub_will_fail(self, mv, me, foe, fp, ctx):
        """Substitute is bound to fail: mine is still up and nothing breaks it before I act."""
        if mv['name'] != 'Substitute' or not me.vstatus.get('substitute') \
                or ctx.env0.pseudo_weather['trickroom']:
            return False
        if any(fp.moves[i]['move'].get('priority', 0) > 0
               and fp.moves[i]['move']['category'] != 'Status' for i in fp.usable_move_ids()):
            return False                       # a quicker hit may take the old one down first
        self.evaluator.stamp += 1
        theirs = self.evaluator.speed_of(foe, ctx.env0, me) * (
            fp.stats_fast['spe'] / float(fp.stats['spe']) if fp.stats['spe'] else 1.0)
        return self.evaluator.speed_of(me, ctx.env0, foe) > theirs

    def _my_actions(self, ctx, side, obs, usable):
        """Candidate actions, cheapest guarantees first: never a provably useless move."""
        team = obs['my_team']
        masks = team['masks']
        pid = team['pivot']
        pivot = side.pkms[pid]
        fp = ctx.foe[ctx.foe_pivot]
        n_foe_alive = sum(1 for f in ctx.foe if f.alive)
        me_scratch, foe_scratch = ctx.me0.get_pivot(), ctx.foe0.get_pivot()
        acts = []
        for mid in usable:
            mv = pivot.move_infos[mid]
            attack = mv['category'] != 'Status'
            if attack:
                self.evaluator.stamp += 1
                dmg = self.evaluator.damage(ctx, ctx.env0, me_scratch, foe_scratch, mv)
                if dmg <= 1 and 'selfdestruct' not in mv:
                    continue                       # immune / no damage on the active
                pointless = False
            else:
                dmg = 0.0
                pointless = self._pointless_status(mv, pivot, fp, ctx.env0, ctx.pid) \
                    or self._sub_will_fail(mv, me_scratch, foe_scratch, fp, ctx)
            rank = 0 if attack else 1
            cost = PROTECT_PENALTY if mv['name'] in _PROTECT else 0.0
            if mv['name'] in _PROTECT and pivot.protect_turn > 0:
                cost += PROTECT_REPEAT_PENALTY
            if not pointless:
                acts.append(_Act(ActionType.Common, mid, mv, cost, -1, mv['name'], rank))
                if masks['mega']:
                    acts.append(_Act(ActionType.Mega, mid, mv, cost, -1, 'Mega ' + mv['name'], rank))
            if masks['z'][mid]:
                # a Z status move may still help through its Z effect; a Z attack
                # is pointless when the plain one already KOs without missing
                useful = (mv.get('zMove') is not None) if pointless else True
                if attack:
                    acc = mv.get('accuracy')
                    useful = not (acc in (True, None, 100) and dmg * 0.85 >= foe_scratch.HP)
                if useful:
                    acts.append(_Act(ActionType.Z_Move, mid, mv, Z_COST_PER_FOE * n_foe_alive, -1,
                                     'Z ' + mv['name'], rank, z_item=pivot.item))
        if masks['switch']:
            for idx in range(6):
                if side.alive[idx] and idx != pid:
                    acts.append(_Act(ActionType.Switch, -1, None, 0.0, idx,
                                     'switch ' + side.pkms[idx].name, 2))
        if not acts:                               # everything is useless: still has to act
            acts = [_Act(ActionType.Common, mid, pivot.move_infos[mid], 0.0, -1,
                         pivot.move_infos[mid]['name'], 1) for mid in usable]
        return acts

    # ---------------------------------------------------------------- simulation
    def _simulate(self, ctx, act, foe_kind, foe_move, sw_idx, base, fast_map, sb, fallback):
        env = clone_env(ctx.env0, ctx.sandbox)
        env._speeds_resolved = True      # this copy has one concrete build of every foe
        game = ctx.game
        me = clone_player(ctx.side, env, ctx.log, game)      # a copy of copies: nothing of the live battle
        foe = ctx.foe_player(env, ctx.log, fast_map, SeqRandom(base))   # a sleeper of hypothesis draws its sleep here
        link_traps([me, foe])
        mine = act.engine
        theirs = ({'type': ActionType.Switch, 'item': sw_idx} if foe_kind == 'switch'
                  else {'type': ActionType.Common, 'item': foe_move})
        battle = simulated_battle(game, env, by_pid(me, foe))
        p0, f0 = me.get_pivot(), foe.get_pivot()
        hp_me0 = p0.HP / float(p0.maxHP)
        hp_foe0 = f0.HP / float(f0.maxHP)
        before = _turn_signature(me, foe, env)
        # nothing reaches a mon behind Fly / Dig: such a turn is wasted whatever the foe does
        wasted = bool(f0.alive and f0.off_field and act.move is not None
                      and act.move.get('target') not in _SELF_SIDE
                      and (act.move['name'], f0.off_field) not in _REACHES_HIDDEN)
        pickers = {me.pid: lambda seat: self._pick_me(ctx, env, me, foe, sb),
                   foe.pid: lambda seat: self._pick_foe(ctx, env, me, foe, sb)}
        sb.rng = SeqRandom(base)
        try:
            over = replay_turn(battle, {me.pid: mine, foe.pid: theirs}, pickers)
            val = ev.state_value(ctx, env, me, foe, over)
        except Exception:
            # an engine bug must not cost the decision: fall back to the static picture, and say so
            # (pending issue 69: a whole game of silent fallback scores read as the AI playing badly)
            self.engine_errors += 1
            self._report_engine_error()
            val, over = fallback - NOOP_PENALTY, True
        dealt = hp_foe0 - f0.HP / float(f0.maxHP) if f0.alive else hp_foe0
        taken = hp_me0 - p0.HP / float(p0.maxHP) if p0.alive else hp_me0
        return val, dealt, taken, val < 25.0 and (wasted or _turn_signature(me, foe, env) == before)

    @staticmethod
    def _foe_replies(fp):
        """The moves the foe's active can open with: its usable ones -- Struggle once every move is out
        of PP, as the engine makes it (pending issue 70: an empty hand used to read as a pass, and every
        action of mine was valued the same)."""
        acts = [('move', m['move'], 1.0 if m['known'] else m['weight'])
                for m in (fp.moves[i] for i in fp.usable_move_ids())]
        if not acts and all(m['pp'] <= 0 for m in fp.moves):
            struggle = kn.move_info('Struggle')
            if struggle is not None:
                acts.append(('move', struggle, 1.0))
        return acts

    def _report_engine_error(self):
        """The engine broke inside a simulation: the first one is printed in full, then every 50th,
        so a game of fallback scores is visible in the output without flooding it."""
        if self.engine_errors == 1 or self.engine_errors % 50 == 0:
            print(f'[{type(self).__name__}] engine exception inside a simulation '
                  f'(#{self.engine_errors}):', file=sys.stderr)
            traceback.print_exc(file=sys.stderr)

    # ---------------------------------------------------------------- main decision
    def _choose(self, side, obs, sb):
        self._guard(self._calibrate, side, obs)
        ctx = self._new_context(side, obs)
        team = obs['my_team']
        pid = team['pivot']
        pivot = side.pkms[pid]
        usable = [i for i in range(len(pivot.move_infos)) if team['masks']['move'][i]]
        if not usable:
            return {'type': ActionType.Common, 'item': 0}

        acts = self._my_actions(ctx, side, obs, usable)
        fp = ctx.foe[ctx.foe_pivot]
        foe_acts = self._foe_replies(fp)
        foe_sw = self._foe_switch_candidates(ctx, fp)
        if foe_sw:
            foe_acts.append(('switch', None, 1.0))
        if not foe_acts:
            foe_acts = [('pass', None, 1.0)]
        static_value = ev.state_value(ctx, ctx.env0, ctx.me0, ctx.foe0, False)

        nA, nB = len(acts), len(foe_acts)
        total = [[0.0] * nB for _ in range(nA)]
        noops = [[0.0] * nB for _ in range(nA)]
        counts = [0] * nA
        start = time.time()
        samples = self.samples
        screen = min(samples, SCREEN_SAMPLES)
        rows = range(nA)
        done = 0
        for s in range(samples):
            base = (s + 0.5) / samples
            fast_map = {}
            for i, f in enumerate(ctx.foe):
                if f.uncertain_speed:
                    fast_map[i] = ((base + i * 0.381966) % 1.0) < f.p_fast
            sw_idx = None
            if foe_sw:
                sw_idx = foe_sw[0][1] if len(foe_sw) == 1 or ((base + 0.17) % 1.0) < 0.75 \
                    else foe_sw[1][1]
            for i in rows:
                row, nop = total[i], noops[i]
                for j, (kind, fmove, _) in enumerate(foe_acts):
                    if kind == 'pass':
                        row[j] += static_value
                        continue
                    val, _, _, noop = self._simulate(ctx, acts[i], kind, fmove, sw_idx, base,
                                                     fast_map, sb, static_value)
                    row[j] += val
                    nop[j] += noop
                counts[i] += 1
            done = s + 1
            if s + 1 == screen and s + 1 < samples:
                # keep refining only the actions that still look competitive
                U = self._average(total, counts, nB)
                scores = self._scores(U, acts, foe_acts, ctx, nA, nB)[0]
                rows = sorted(sorted(range(nA), key=lambda i: -scores[i])[:SCREEN_KEEP])
            elapsed = time.time() - start
            if s + 1 == screen and elapsed / (s + 1) * samples > self.time_budget:
                samples = max(screen, int(self.time_budget / max(elapsed / (s + 1), 1e-6)))
            if s + 1 >= samples:
                break
        U = self._average(total, counts, nB)
        scores, probs = self._scores(U, acts, foe_acts, ctx, nA, nB)

        # wasted turns are the classic "dumb" tell: never pick one when anything works
        for i, act in enumerate(acts):
            if act.type == ActionType.Switch:
                continue
            wasted = sum(p * n for p, n in zip(probs, noops[i])) / counts[i]
            scores[i] -= NOOP_PENALTY * wasted
        best = max(scores)
        near = [i for i, sc in enumerate(scores) if sc >= best - TIE_EPS]
        top = min(acts[i].rank for i in near)
        near = [i for i in near if acts[i].rank == top]
        pick = near[0] if len(near) == 1 else self.rng.choice(near)

        act = acts[pick]
        self.last_report = {
            'value': round(scores[pick], 3), 'samples': done, 'sims': done * nA * nB
            if done <= screen else screen * nA * nB + (done - screen) * len(rows) * nB,
            'time': round(time.time() - start, 3), 'probs': [round(p, 2) for p in probs],
            'options': sorted(((round(scores[i], 3), acts[i].label) for i in range(nA)), reverse=True),
        }
        result = self._public_action(act)
        self._guard(self._remember, ctx, side, obs, pid, act, fp)
        return result

    @staticmethod
    def _average(total, counts, nB):
        return [[v / n for v in row] for row, n in zip(total, counts)]

    def _scores(self, U, acts, foe_acts, ctx, nA, nB):
        """Expected value of every action against the foe's likely replies."""
        i0 = self._naive_index(ctx, acts)
        move_cols = [j for j, fa in enumerate(foe_acts) if fa[0] == 'move']
        sw_col = next((j for j, fa in enumerate(foe_acts) if fa[0] == 'switch'), None)
        probs = [0.0] * nB
        if move_cols:
            # a sensible foe favours the reply that hurt me most when I simply attack
            w = [foe_acts[j][2] * math.exp(max(-30.0, min(30.0, BETA * -U[i0][j]))) for j in move_cols]
            tot = sum(w)
            best_reply = max(-U[i0][j] for j in move_cols)
            p_sw = 0.0
            if sw_col is not None:
                p_sw = P_FOE_SWITCH
                if best_reply < -0.4:
                    p_sw = P_FOE_SWITCH_DOOMED   # its active is doomed: switching out is attractive
                elif best_reply > 0.5:
                    p_sw = 0.12                 # it has a great answer to me: it will stay
                if self.memory.foe_sw_streak > 1:
                    # a foe that keeps pivoting will keep pivoting: without this two
                    # such players switch past each other for ever
                    p_sw = min(P_FOE_SWITCH_MAX, p_sw + P_FOE_SWITCH_STREAK * (self.memory.foe_sw_streak - 1))
            for k, j in enumerate(move_cols):
                probs[j] = w[k] / tot * (1.0 - p_sw)
            if sw_col is not None:
                probs[sw_col] = p_sw
            # the payoff of a boosting move lies in the turns after, which one
            # replayed turn does not show: keep a floor under its likelihood
            setup = [j for j in move_cols if _is_setup(foe_acts[j][1])]
            if setup:
                mass = sum(probs[j] for j in setup)
                floor = SETUP_FLOOR * (1.0 - p_sw)
                if mass < floor:
                    need = floor - mass
                    share = [probs[j] / mass if mass else foe_acts[j][2] for j in setup]
                    rest = [j for j in move_cols if j not in setup]
                    rest_mass = sum(probs[j] for j in rest)
                    for j in rest:
                        probs[j] -= need * probs[j] / rest_mass if rest_mass else 0.0
                    unit = need / sum(share)
                    for j, s in zip(setup, share):
                        probs[j] += unit * s
        elif sw_col is not None:
            probs[sw_col] = 1.0
        else:
            probs = [1.0 / nB] * nB
        scores = []
        # a conditional move misses whenever the foe does not attack: shift the
        # attacking replies towards the outcome of the foe not attacking
        dodged = min(SUCKER_MAX, SUCKER_BASE + SUCKER_STEP * self.memory.foe_cautious)
        attacks = [fa[0] == 'move' and fa[1]['category'] != 'Status' for fa in foe_acts]
        for i in range(nA):
            row = U[i]
            if sw_col is not None and acts[i].move is not None and acts[i].move['name'] in _CONDITIONAL:
                row = [(1.0 - dodged) * u + dodged * row[sw_col] if attacks[j] else u
                       for j, u in enumerate(row)]
            exp = sum(p * u for p, u in zip(probs, row))
            worst = min((row[j] for j in move_cols), default=exp)
            scores.append((1.0 - ALPHA) * exp + ALPHA * worst - acts[i].cost)
        return scores, probs

    @staticmethod
    def _public_action(act):
        if act.type == ActionType.Switch:
            return {'type': ActionType.Switch, 'item': act.idx}
        return {'type': act.type, 'item': act.mid}

    # ---------------------------------------------------------------- forced switches / lead
    def _choose_switch(self, side, obs, sb):
        self._guard(self._calibrate_speed, obs)
        pid = obs['my_team']['pivot']
        alive = [i for i in range(6) if side.alive[i] and (i != pid or sum(side.alive) == 1)]
        if not alive:
            alive = [i for i in range(6) if side.alive[i]] or [0]
        if len(alive) == 1:
            return {'type': ActionType.Switch, 'item': alive[0]}
        ctx = self._new_context(side, obs)
        foe_active = ctx.foe0.get_pivot() if ctx.foe_pivot >= 0 else None
        best, best_v = alive[0], -9e9
        for i in alive:
            mon = ctx.me0.pkms[i]
            if pid < 0 or foe_active is None or not foe_active.alive:
                v = self._lead_score(ctx, mon)
            else:
                seats = by_pid(ctx.me0, ctx.foe0)
                v = self._entry_score(ctx, ctx.env0, seats, mon, foe_active)
                v += 0.5 * self._switch_bonus(ctx, ctx.env0, seats, mon, foe_active)
            v += self.rng.uniform(0.0, 0.01)
            if v > best_v:
                best, best_v = i, v
        return {'type': ActionType.Switch, 'item': best}

    def _switch_bonus(self, ctx, env, seats, mon, target):
        """Extra credit for a switch-in that threatens the foe's active right away."""
        a = self.evaluator.best_attack(ctx, env, mon, target, self._ids_for(mon, seats))
        return 0.0 if a is None else a.p * a.pko

    def _lead_score(self, ctx, mon):
        """Value of sending ``mon`` out first (team preview: nothing is revealed yet)."""
        env = ctx.env0
        total = weight = 0.0
        for i, f in enumerate(ctx.foe0.pkms):      # weigh the foe's *likely* leads
            if f.alive:
                est = ctx.foe[i]
                w = 1.0
                if est.base.get('spe', 80) >= 95:
                    w += 1.0
                if est.ability in _WEATHER_ABILITIES:
                    w += 0.6
                w += 0.6 * max([m['weight'] for m in est.moves
                                if m['move']['name'] in ('U-turn', 'Volt Switch', 'Fake Out')
                                + _HAZARDS] or [0.0])
                total += w * self._entry_score(ctx, env, by_pid(ctx.me0, ctx.foe0), mon, f)
                weight += w
        v = total / weight if weight else 0.0
        mv_names = [m['name'] for m in mon.move_infos]
        if 'Fake Out' in mv_names:
            v += 0.12
        if 'U-turn' in mv_names or 'Volt Switch' in mv_names:
            v += 0.05
        if 'Stealth Rock' in mv_names:
            v += 0.10
        if any(m.get('priority', 0) > 0 and m['category'] != 'Status' for m in mon.move_infos):
            v += 0.03
        if mon.base_ability in _WEATHER_ABILITIES:
            v += 0.05
        if mon.base_ability == 'Intimidate':
            v += 0.04
        return v

    # ---------------------------------------------------------------- memory / calibration
    def _remember(self, ctx, side, obs, my_pid, act, fp):
        """Snapshot what is needed next turn to learn the foe's real stats."""
        foe_info = obs['foe_team']['pkms'][ctx.foe_pivot]
        my_info = obs['my_team']['pkms'][my_pid]
        a, b = ctx.me0.get_pivot(), ctx.foe0.get_pivot()
        pred_dealt = None
        pred_taken = {}
        kind = 'switch'
        clean = False
        my_spe, foe_boost, foe_scale, foe_can_act = 0, 1.0, 1.0, False
        taken_in, dealt_in, residual_in = {}, {}, {}
        if act.type != ActionType.Switch:
            kind = 'attack' if act.move['category'] != 'Status' else 'status'
            clean = _is_clean(act.move)
        if b.alive:
            self.evaluator.stamp += 1
            if clean:
                pred_dealt = self.evaluator.damage(ctx, ctx.env0, a, b, act.move) * 0.925 / b.maxHP
                # ... and on the mon the foe may bring in instead
                for i, other in enumerate(ctx.foe0.pkms):
                    if other.alive and i != ctx.foe_pivot:
                        dealt_in[i] = self.evaluator.damage(ctx, ctx.env0, a, other, act.move) \
                            * 0.925 / other.maxHP * _entry_factor(other, a, act.move['category'] == 'Physical')
                        residual_in[i] = self._entry_residual(ctx.foe[i], ctx)
            for mid in fp.usable_move_ids():
                mv = fp.moves[mid]['move']
                if _is_clean(mv):
                    pred_taken[mv['name']] = self.evaluator.damage(ctx, ctx.env0, b, a, mv) * 0.925 / a.maxHP
                    # ... and on the mon I may bring in instead
                    for i, other in enumerate(ctx.me0.pkms):
                        if other.alive and i != my_pid:
                            taken_in.setdefault(i, {})[mv['name']] = \
                                self.evaluator.damage(ctx, ctx.env0, b, other, mv) * 0.925 / other.maxHP \
                                * _entry_factor(other, b, mv['category'] == 'Physical')
            my_spe = self.evaluator.speed_of(a, ctx.env0, b)
            foe_spe = self.evaluator.speed_of(b, ctx.env0, a)   # nothing may have worked its stats out yet
            # what may still double the foe's speed without my knowing (Scarf, weather abilities)
            foe_boost = 1.5 if fp.item != 'Choice Scarf' else 1.0
            if not fp.ability_known and ctx.env0.weather in _SPEED_WEATHER:
                foe_boost *= 2.0
            foe_scale = fp.stats['spe'] / float(foe_spe) if foe_spe else 1.0   # raw speed per point of it
            foe_can_act = ev.act_prob(b) == 1.0 and not (b.vstatus['confusion'] or b.vstatus['attract'])
        self.memory.snapshot = {
            'round': ctx.round,
            'my_pivot': my_pid,
            'foe_pivot': ctx.foe_pivot,
            'foe_hp': foe_info.get('hp_perc'),
            'my_hp': my_info.get('hp_perc'),
            'kind': kind,
            'clean': clean,
            'cat': act.move['category'] if act.move else None,
            'pred_dealt': pred_dealt,
            'pred_taken': pred_taken,
            'dealt_in': dealt_in,
            'foe_residual_in': residual_in,
            'taken_in': taken_in,
            'bench_hp': {i: info['hp_perc'] for i, info in enumerate(obs['my_team']['pkms'])
                         if info.get('alive') and i != my_pid},
            'foe_pp': [(i, s.get('name'), s.get('pp')) for i, s in enumerate(foe_info.get('moves') or [])],
            'foe_residual': self._foe_residual(fp, ctx),
            'my_residual': self._my_residual(side, my_pid, ctx, act),
            'foe_item': fp.item,
            'my_contact': bool(act.move and 'contact' in (act.move.get('flags') or {})),
            'my_pressure': a.current_ability == 'Pressure',
            # who moved first is learned next turn (``_learn_speed``)
            'my_move': act.move['name'] if act.move else None,
            'my_spe': my_spe,
            'order_ok': bool(b.alive) and self._order_clean(ctx, a, b, act),
            'foe_boost': foe_boost,
            'foe_scale': foe_scale,
            'foe_can_act': foe_can_act,
        }

    @staticmethod
    def _order_clean(ctx, a, b, act):
        """Whether this turn is a plain speed race of two sure hits (so its outcome can be learned)."""
        env = ctx.env0
        mv = act.move
        if act.type != ActionType.Common or mv is None or not _is_clean(mv) \
                or mv.get('accuracy') not in (True, None, 100) or mv.get('priority', 0) != 0:
            return False
        if env.pseudo_weather['trickroom'] or any(env.side_condition[p]['tailwind'] for p in (0, 1)):
            return False
        if any(mon.stat_lv.get(s) for mon in (a, b) for s in ('spe', 'accuracy', 'evasion')):
            return False
        if ev.act_prob(a) != 1.0 or any(a.vstatus[k] for k in ('substitute', 'confusion', 'attract')):
            return False                     # I may have been unable to attack for other reasons
        return True

    def _foe_residual(self, fp, ctx):
        """HP fraction the foe's active was about to lose anyway (negative: gain); None if unclear."""
        r = 0.0
        st = fp.status
        if st == 'tox':
            r += fp.status_turn / 16.0
        elif st == 'psn':
            r += 0.125
        elif st == 'brn':
            r += 0.0625
        if fp.vstatus.get('leechseed'):
            r += 0.125
        if fp.vstatus.get('nightmare'):
            r += 0.25
        weather = ctx.env0.weather
        if weather in ('Sandstorm', 'hail'):
            immune_types = ('Ground', 'Rock', 'Steel') if weather == 'Sandstorm' else ('Ice',)
            if not any(t in immune_types for t in fp.types):
                if not (fp.ability_known and fp.ability in ('Overcoat', 'Sand Rush', 'Sand Veil',
                                                             'Ice Body', 'Snow Cloak')):
                    return None
        if fp.item == 'Leftovers' and fp.hp_frac < 1:
            r -= 0.0625
        elif fp.item == 'Black Sludge':
            r += -0.0625 if 'Poison' in fp.types else 0.125
        elif fp.item in ('Toxic Orb', 'Flame Orb') and not fp.status:
            return None
        if fp.vstatus.get('substitute'):
            return None
        return r

    def _my_residual(self, side, my_pid, ctx, act):
        """HP fraction my active was about to lose anyway (negative: gain); None if unclear."""
        mon = side.pkms[my_pid]
        ability = mon.current_ability
        r = 0.0
        st = mon.status
        if st == 'tox':
            r += mon.status_turn / 16.0
        elif st == 'psn':
            r += 0.125
        elif st == 'brn':
            r += 0.0625
        if mon.vstatus.get('leechseed'):
            r += 0.125
        if mon.vstatus.get('nightmare'):
            r += 0.25
        weather = ctx.env0.weather
        if weather in ('Sandstorm', 'hail'):
            immune_types = ('Ground', 'Rock', 'Steel') if weather == 'Sandstorm' else ('Ice',)
            if not any(t in immune_types for t in mon.attr) and ability not in (
                    'Overcoat', 'Sand Rush', 'Sand Veil', 'Ice Body', 'Snow Cloak'):
                r += 0.0625
        if ability in ('Poison Heal', 'Rain Dish', 'Ice Body', 'Hydration', 'Shed Skin', 'Harvest',
                       'Dry Skin', 'Solar Power'):
            return None                      # its HP moves on its own in ways I do not model
        if ctx.env0.terrain == 'grassyterrain' and not imm_ground(mon, ctx.env0):
            r -= 0.0625                      # what stands on the grass recovers
        if act.type != ActionType.Switch:
            if act.move['category'] != 'Status':
                if 'drain' in act.move or mon.base_item == 'Shell Bell':
                    return None
                if mon.base_item == 'Life Orb' and ability != 'Magic Guard':
                    r += 0.10
                if 'recoil' in act.move:
                    r += act.move['recoil'][0] / float(act.move['recoil'][1])
            elif 'heal' in act.move or 'heal' in (act.move.get('flags') or {}) \
                    or act.move['name'] in ('Rest', 'Pain Split', 'Wish', 'Lunar Dance', 'Healing Wish'):
                return None
        if mon.HP < mon.maxHP and (mon.base_item == 'Leftovers'
                                   or (mon.base_item == 'Black Sludge' and 'Poison' in mon.attr)):
            r -= 0.0625
        if mon.base_item in ('Sitrus Berry', 'Figy Berry', 'Wiki Berry', 'Mago Berry', 'Aguav Berry',
                             'Iapapa Berry', 'Leftovers', 'Black Sludge') and mon.HP < 0.6 * mon.maxHP:
            return None                      # a berry may fire
        if mon.vstatus.get('substitute'):
            return None
        return r

    def _calibrate(self, side, obs):
        """Compare last turn's predictions with what really happened, and track the foe's last move.

        Of the live seat this reads nothing but its side as the engine copied it (``side``), and the field is the one
        the observation tells of."""
        prev = self.memory.snapshot
        if not prev or prev['round'] != obs['round'] - 1:
            return
        self._track_foe_switch(prev, obs)
        if prev['my_move'] in _CONDITIONAL and self._whiffed(obs, prev):
            self.memory.foe_cautious += 1
        foe_now, fidx = self._measured_foe(obs, prev)
        if foe_now is None:
            self._learn_bulk_on_entry(side, obs, prev)    # my hit met the mon it switched to
            return
        used = self._foe_used_move(prev, foe_now)
        if foe_now.get('alive'):
            self._track_move(used, fidx, obs['env']['weather']['name'])
            self._learn_bulk(prev, foe_now, fidx)
            self._learn_offense(prev, obs, side, foe_now, fidx, used)
            self._flag_mismatch(fidx, foe_now.get('name'))
        self._learn_speed(prev, obs, foe_now, fidx, used)

    def _calibrate_speed(self, obs):
        """A replacement is chosen once the turn is over: who moved first is already settled."""
        prev = self.memory.snapshot
        if not prev or prev['round'] not in (obs['round'], obs['round'] - 1):
            return
        foe_now, fidx = self._measured_foe(obs, prev)
        if foe_now is not None:
            self._learn_speed(prev, obs, foe_now, fidx, self._foe_used_move(prev, foe_now))

    def _track_foe_switch(self, prev, obs):
        """Count the foe's switches in a row: a player that keeps pivoting tends to keep pivoting."""
        foe = obs['foe_team']
        switched = foe['pivot'] != prev['foe_pivot'] and foe['pkms'][prev['foe_pivot']].get('alive')
        self.memory.foe_sw_streak = self.memory.foe_sw_streak + 1 if switched else 0

    @staticmethod
    def _whiffed(obs, prev):
        """True when my sure hit of last turn dealt nothing (the foe switched or did not attack)."""
        foe = obs['foe_team']
        old = foe['pkms'][prev['foe_pivot']]
        if not old.get('alive'):
            return False                      # my hit finished it
        if foe['pivot'] != prev['foe_pivot']:
            return True                       # it switched out
        return prev['foe_hp'] - old['hp_perc'] <= (prev['foe_residual'] or 0.0) + 0.02

    @staticmethod
    def _measured_foe(obs, prev):
        """The foe's active of last turn, if it is still on the field and can be measured."""
        foe_pkms = obs['foe_team']['pkms']
        fidx = prev['foe_pivot']
        if obs['foe_team']['pivot'] != fidx or fidx >= len(foe_pkms):
            return None, fidx              # the foe switched: its active was not measured
        return foe_pkms[fidx], fidx

    @staticmethod
    def _foe_used_move(prev, foe_now):
        """The move the foe's active used last turn: the only slot whose PP dropped or just appeared."""
        used = []
        pressure = 2 if prev['my_pressure'] else 1
        for i, name, pp in prev['foe_pp']:
            if i >= len(foe_now['moves']):
                continue
            slot = foe_now['moves'][i]
            if not slot or slot.get('name') in (None, 'unrevealed'):
                continue
            if name == 'unrevealed':
                used.append(slot['name'])
            elif slot['name'] == name and pp is not None and 0 < pp - slot.get('pp', pp) <= pressure:
                used.append(name)
        return used[0] if len(used) == 1 else None

    def _track_move(self, used, fidx, weather):
        """Replay the engine's turn bookkeeping for the foe's active.

        Its ``charge`` and ``off_field`` flags are hidden, but the engine's rules
        are known (calibrated after Stage 5 R6-a #10/#11): a charge move spends its
        first turn charging (and semi-invulnerable for Fly/Dig/Bounce/Dive/Shadow
        Force/Phantom Force), resets ``charge_round`` to 0, and strikes and clears
        both ``charge`` and ``off_field`` on the second turn.
        """
        mem = self.memory
        if used is None:
            mem.last_move[fidx] = None
            mem.protect[fidx] = 0
            mem.lock[fidx] = None
        else:
            mv = kn.move_info(used)
            mem.last_move[fidx] = used
            mem.protect[fidx] = 1 if used in _PROTECT else 0
            if mv and 'charge' in (mv.get('flags') or {}):
                if mem.charge.get(fidx):            # second turn: the attack lands
                    mem.charge[fidx] = None
                    mem.charge_round[fidx] = 0
                    mem.off_field[fidx] = None
                elif not (used in _SUN_CHARGE and weather in ('sunnyday', 'desolateland')):
                    mem.charge[fidx] = used         # first turn: charging / semi-invulnerable
                    mem.charge_round[fidx] = 0
                    if used in _OFF_FIELD:
                        mem.off_field[fidx] = used
            else:
                mem.charge[fidx] = None
                mem.charge_round[fidx] = 0
                mem.off_field[fidx] = None
            if used in _LOCK_MOVES:
                count = mem.lock[fidx][1] if mem.lock.get(fidx) and mem.lock[fidx][0] == used else 0
                mem.lock[fidx] = (used, min(3, count + 1))
            else:
                mem.lock[fidx] = None
        rounds = mem.charge_round.get(fidx, 0)
        if mem.charge.get(fidx):                    # end of turn: the counter may run out
            rounds += 1
            if rounds >= 2:
                mem.charge[fidx] = None
                mem.off_field[fidx] = None
                rounds = 0
        mem.charge_round[fidx] = rounds

    @staticmethod
    def _update(table, idx, pos, ratio, lo, hi):
        cur = table.get(idx)
        if cur is None:
            cur = table[idx] = [1.0, 1.0, 0.0, 0.0]   # k_physical, k_special, n_physical, n_special
        n = cur[2 + pos]
        if lo <= ratio <= hi and n < 4:
            cur[pos] = (cur[pos] * n + ratio) / (n + 1)
            cur[2 + pos] = n + 1

    def _learn_bulk(self, prev, foe_now, fidx):
        """How much damage my hits really do to this foe (bulkier / frailer than assumed?)."""
        if prev['kind'] != 'attack' or not prev['clean'] or prev['pred_dealt'] is None:
            return
        residual = prev['foe_residual']
        if residual is None:
            return
        pred = prev['pred_dealt']
        if pred < 0.04:
            return
        observed = prev['foe_hp'] - foe_now['hp_perc'] - residual
        if observed <= 0.3 * pred:          # missed / protected / sub: no information
            return
        self._update(self.memory.bulk, fidx, 0 if prev['cat'] == 'Physical' else 1,
                     observed / pred, 0.4, 1.7)

    def _learn_offense(self, prev, obs, side, foe_now, fidx, used):
        """How hard this foe really hits (unknown EVs / choice items / life orb ...).

        Measured on my active of last turn, or on the mon I brought in instead:
        a switch-in eating the hit is the most common way to see a foe's damage.
        """
        if used is None:
            return
        pivot = obs['my_team']['pivot']
        my_now = obs['my_team']['pkms'][pivot]
        if not my_now.get('alive'):
            return
        if pivot == prev['my_pivot']:
            pred, before, residual = prev['pred_taken'].get(used), prev['my_hp'], prev['my_residual']
        else:
            field = field_like(obs['env'])
            pred = (prev['taken_in'].get(pivot) or {}).get(used)
            before = prev['bench_hp'].get(pivot)
            residual = self._my_residual(side, pivot, types.SimpleNamespace(env0=field), _AS_IF_SWITCH)
            if residual is not None:        # entry hazards are HP it lost without being hit
                residual += ev.hazard_hp(field, side.pkms[pivot])
        if pred is None or pred < 0.04 or before is None or residual is None:
            return                          # my own HP moved for other reasons this turn
        residual = float(residual)
        if pivot == prev['my_pivot'] and prev['my_contact']:
            # contact punishment is not the foe's attack stat
            if foe_now.get('ability') in ('Iron Barbs', 'Rough Skin'):
                residual += 0.125
            elif prev['foe_item'] == 'Rocky Helmet':
                residual += 1 / 6.0
        observed = before - my_now['hp_perc'] - residual
        if observed <= 0.3 * pred:
            return
        mv = kn.move_info(used)
        if mv is None:
            return
        self._update(self.memory.offense, fidx, 0 if mv['category'] == 'Physical' else 1,
                     observed / pred, 0.45, 2.2)

    def _learn_bulk_on_entry(self, side, obs, prev):
        """My hit of last turn met the mon the foe switched to: that one's bulk is what it showed."""
        if prev['kind'] != 'attack' or not prev['clean'] or not prev['dealt_in']:
            return
        foe = obs['foe_team']
        nidx = foe['pivot']
        pred = prev['dealt_in'].get(nidx)
        info = foe['pkms'][nidx]
        if pred is None or pred < 0.2 or not info.get('alive'):
            return                          # too small to tell from Leftovers and the like
        # entry hazards and whatever its end of turn does to it (leftovers, weather ...)
        # are HP it lost or regained without my hit
        observed = 1.0 - info['hp_perc'] - ev.hazard_hp(field_like(obs['env']), _seen(info, 1 - side.pid)) \
            - (prev.get('foe_residual_in', {}).get(nidx) or 0.0)
        if observed <= 0.3 * pred:
            return                          # it fainted and was replaced, or my hit did not land
        self._update(self.memory.bulk, nidx, 0 if prev['cat'] == 'Physical' else 1,
                     observed / pred, 0.4, 1.7)
        self._flag_mismatch(nidx, info.get('name'))

    def _entry_residual(self, fp, ctx):
        """HP fraction a foe mon loses (negative: gains) at the end of a turn it switches in."""
        env = ctx.env0
        r = 0.0
        st = fp.status
        if st == 'tox':
            r += max(1, fp.status_turn) / 16.0
        elif st == 'psn':
            r += 0.125
        elif st == 'brn':
            r += 0.0625
        weather = env.weather
        if weather in ('Sandstorm', 'hail'):
            immune_types = ('Ground', 'Rock', 'Steel') if weather == 'Sandstorm' else ('Ice',)
            safe = ('Overcoat', 'Sand Rush', 'Sand Veil') if weather == 'Sandstorm' else ('Overcoat', 'Ice Body', 'Snow Cloak')
            if not any(t in immune_types for t in fp.types) and fp.ability not in safe:
                r += 0.0625
        floating = 'Flying' in fp.types or fp.ability == 'Levitate' or fp.item == 'Air Balloon'
        if not floating:
            if env.terrain == 'grassyterrain':
                r -= 0.0625
            spikes = env.side_condition[1 - ctx.pid]['toxicspikes']
            if spikes and 'Poison' not in fp.types and 'Steel' not in fp.types and fp.ability != 'Immunity':
                r += 0.0625 if spikes > 1 else 0.125
        if fp.item == 'Leftovers':
            r -= 0.0625
        elif fp.item == 'Black Sludge':
            r += -0.0625 if 'Poison' in fp.types else 0.125
        return r

    def _flag_mismatch(self, fidx, name):
        """Measured damage contradicts the assumed set: its speed is unknown too."""
        mem = self.memory
        off = mem.offense.get(fidx) or (1.0, 1.0, 0.0, 0.0)
        bulk = mem.bulk.get(fidx) or (1.0, 1.0, 0.0, 0.0)
        prior = kn.usage_prior(pkm_to_key(name)) if name else None
        if prior and prior.get('item') == 'Choice Scarf' and (
                (off[2] and off[0] > 1.2) or (off[3] and off[1] > 1.2)):
            mem.no_scarf[fidx] = True        # a Scarf holder does not hit harder than its stats
        for k, n in ((off[0], off[2]), (off[1], off[3]), (bulk[0], bulk[2]), (bulk[1], bulk[3])):
            if n and not MATCH_LO <= k <= MATCH_HI:
                mem.set_mismatch[fidx] = mem.set_mismatch.get(fidx, 0) + 1
                return

    def _learn_speed(self, prev, obs, foe_now, fidx, used):
        """The foe's speed is never shown: infer it from who moved first.

        When both sides went for a sure, non-priority hit the turn is a clean
        race.  Fainting (or flinching) before mine landed means the foe was
        faster; landing mine while its hit never came, or while its hit could
        not have left me standing to answer, means I was.
        """
        if not prev['order_ok'] or used is None or prev['foe_residual'] is None:
            return
        mv = kn.move_info(used)
        if mv is None or not _is_clean(mv) or mv.get('priority', 0) != 0 \
                or mv.get('accuracy') not in (True, None, 100):
            return
        hit = prev['pred_taken'].get(used)
        if hit is None or hit < 0.04:
            return
        dealt = prev['foe_hp'] - foe_now['hp_perc'] - prev['foe_residual']
        mem = self.memory
        if not foe_now.get('alive'):
            return                          # something else than my hit may have finished it
        if dealt <= 0.3 * prev['pred_dealt']:
            # sure hit not landed although I could attack: the foe went first
            bound = int(math.ceil((prev['my_spe'] + 1.0) * prev['foe_scale'] / prev['foe_boost']))
            if bound > mem.spe_lo.get(fidx, 0):
                mem.spe_lo[fidx] = bound
            return
        if dealt < 0.7 * prev['pred_dealt'] or not prev['foe_can_act'] or prev['my_residual'] is None:
            return
        mine = obs['my_team']['pkms'][prev['my_pivot']]
        taken = prev['my_hp'] - mine['hp_perc'] - prev['my_residual']
        if mine.get('alive'):
            if taken > 0.3 * hit:
                return                      # it hit me: both moved, nothing to learn
        elif taken < min(0.5 * hit, prev['my_hp'] - 0.01) or hit * (0.85 / 0.925) < prev['my_hp']:
            return                          # I may have answered before some other damage got me
        bound = int(math.floor(prev['my_spe'] * prev['foe_scale'] / prev['foe_boost']))
        if bound < mem.spe_hi.get(fidx, 1 << 30):
            mem.spe_hi[fidx] = bound

    # ---------------------------------------------------------------- fallbacks (never crash)
    @staticmethod
    def _fallback_action(obs):
        """The strongest attack the active can use, on the types the foe shows: out of the observation alone, so that it
        is there whatever went wrong above (and asks the live seat for nothing)."""
        try:
            team = obs['my_team']
            pivot = team['pkms'][team['pivot']]
            foe_types = obs['foe_team']['pkms'][obs['foe_team']['pivot']].get('type') or []
            masks = team['masks']['move']
        except Exception:
            return {'type': ActionType.Common, 'item': 0}
        best, best_v = 0, -1.0
        for i, slot in enumerate(pivot.get('moves') or []):
            mv = kn.move_info(slot.get('name'))
            if mv is None or i >= len(masks) or not masks[i]:
                continue
            if mv['category'] == 'Status':
                continue
            eff = 1.0
            for t in foe_types:
                eff *= get_attr_fac(mv['type'], t)
            acc = mv.get('accuracy')
            acc = 1.0 if acc in (True, None) else acc / 100.0
            v = (mv['basePower'] or 0) * eff * acc * (1.5 if mv['type'] in pivot['type'] else 1.0)
            if v > best_v:
                best, best_v = i, v
        return {'type': ActionType.Common, 'item': best}

    @staticmethod
    def _fallback_switch(obs):
        """The first of the bench that is alive: out of the observation alone."""
        team = obs['my_team']
        pivot = team['pivot']
        for i in range(6):
            if team['pkms'][i].get('alive') and i != pivot:
                return {'type': ActionType.Switch, 'item': i}
        return {'type': ActionType.Switch, 'item': pivot if pivot >= 0 else 0}
