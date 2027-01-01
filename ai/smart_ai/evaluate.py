"""Heuristic value of a battle state, seen from the AI's point of view.

Units are "fractions of a Pokemon": a team starts at 6.0.  The value combines

* remaining HP of both teams (with status / volatile penalties),
* the field (entry hazards, screens), and
* a positional term: the damage exchange expected next turn between the mons
  on the field, plus how much either side could improve by switching.

Damage numbers come from the engine's own ``engine.queries.damage`` run on scratch
clones, with the roll pinned at the top and no critical hit, so static estimates
agree with simulations; the query spends nothing (pending issue 68: the settling
``Utils.calc_dmg`` used to consume the clones' gems and berries, and later
evaluations of the same decision read mons whose items were already gone).
A per-decision memo (keyed by a signature of everything the query reads)
keeps the thousands of evaluations cheap.
"""
import weakref

from data.rules.gen7 import CONFUSION_SELF_HIT

from engine.queries import damage as ask_damage, get_attr_fac, imm_ground

from ai.smart_ai.sim import FixedRandom, by_pid

WIN = 30.0

# tunables (ai/arena.py measures their effect)
W_EXCHANGE = 0.35        # weight of the expected next-turn damage exchange
W_SWITCH = 0.20          # weight of "how much could a switch improve this"
HAZARD_DISCOUNT = 0.50   # expected future entries per living team member
SCREEN_VALUE = 0.02      # per remaining turn of reflect / light screen / aurora veil

_NO_ATTACK = ('Counter', 'Mirror Coat', 'ConfusionHit', 'Struggle')
_WALLS = ('reflect', 'lightscreen', 'auroraveil')


class Attack:
    __slots__ = ('p', 'pko', 'd_avg', 'priority')

    def __init__(self, p, pko, d_avg, priority):
        self.p = p              # effective chance the move lands (accuracy x weight x can act)
        self.pko = pko          # chance of a KO if it lands
        self.d_avg = d_avg      # average damage in HP points (capped at target HP)
        self.priority = priority


class Evaluator:
    """State evaluation with per-decision memoisation of damage / exchange values."""

    def __init__(self):
        self.utils = None
        self.stamp = 0
        self.fixed = FixedRandom(1.0)
        self.dmg_cache = {}
        self.ex_cache = {}
        self.sig_ids = {}
        self.env_ids = {}
        self.move_ids = {}
        # the memo marks used to live on the engine's objects (``_fresh`` / ``_sig`` / ``_eid``),
        # which made ``TurnFlow.clone()`` copy them one by one (pending issue 123); they are pure
        # caches, so a weak-keyed table by the object is the same memo without the weight
        self.mon_memo = weakref.WeakKeyDictionary()
        self.env_memo = weakref.WeakKeyDictionary()

    def reset(self, utils):
        self.utils = utils
        self.dmg_cache.clear()
        self.ex_cache.clear()
        self.sig_ids.clear()
        self.env_ids.clear()
        self.move_ids.clear()
        self.mon_memo.clear()
        self.env_memo.clear()

    # ---------------------------------------------------------------- memo keys
    @staticmethod
    def _intern(table, sig):
        i = table.get(sig)
        if i is None:
            i = table[sig] = len(table)
        return i

    def refresh(self, mon, env):
        """Make sure the stat / ability / item fields derived by ``calc_stat`` are current."""
        memo = self.mon_memo.get(mon)
        if memo is None or memo[0] != self.stamp:
            mon.calc_stat(env, None)
            self.mon_memo[mon] = [self.stamp, None]

    def _sid(self, mon, env, other):
        """Small id for the mon's damage-relevant state (covers every input of ``calc_dmg``)."""
        memo = self.mon_memo.get(mon)
        k = memo[1] if memo else None
        if k is not None and k[0] == self.stamp:
            return k[1]
        self.refresh(mon, env)
        memo = self.mon_memo[mon]
        sl, vs, rd = mon.stat_lv, mon.vstatus, mon.round_dmg
        sid = self._intern(self.sig_ids, (
            mon.name, mon.lv, mon.HP, mon.maxHP, mon.Atk, mon.Satk, mon.Def, mon.Sdef, mon.Spe,
            mon.Acc, mon.Eva, mon.ability, mon.item, mon.status, mon.gender, mon.weight,
            tuple(mon.attr), sl['atk'], sl['spa'], sl['ct'], vs['substitute'], vs['focusenergy'],
            vs['protect'], mon.used_move, mon.to_switch, mon.off_field, mon.metronome,
            mon.multi_count, mon.lock_round, rd['Physical'], rd['Special'], mon.flash_fire,
            mon.charge, mon.switch_on))
        memo[1] = (self.stamp, sid)
        return sid

    def _eid(self, env):
        """Small id for the field state that modifies damage."""
        k = self.env_memo.get(env)
        if k is not None and k[0] == self.stamp:
            return k[1]
        s0, s1 = env.side_condition
        pw = env.pseudo_weather
        eid = self._intern(self.env_ids, (
            env.weather, env.terrain, pw['mudsport'], pw['watersport'], pw['trickroom'],
            s0['reflect'], s0['lightscreen'], s0['auroraveil'],
            s1['reflect'], s1['lightscreen'], s1['auroraveil']))
        k = (self.stamp, eid)
        self.env_memo[env] = k
        return k[1]

    def _mid(self, move):
        mid = self.move_ids.get(id(move))
        if mid is None:
            mid = self.move_ids[id(move)] = len(self.move_ids)
        return mid

    # ---------------------------------------------------------------- statics
    def damage(self, ctx, env, user, target, move):
        """Damage of ``move`` before roll / crit (HP points); 0 if it can not hurt.  The roll is pinned
        at the top and no critical hit is drawn -- the numbers the pinned ``calc_dmg`` used to give.
        Nothing is spent: what the hit would use up stays on the mon (pending issue 68)."""
        key = (self._sid(user, env, target), self._sid(target, env, user), self._eid(env),
               self._mid(move))
        d = self.dmg_cache.get(key)
        if d is None:
            asked = ask_damage(user, target, move, env, False)
            d = max(0, asked.fixed if asked.fixed is not None else asked.roll(1, 1.0))
            self.dmg_cache[key] = d
        return d

    def speed_of(self, mon, env, other):
        """Effective speed (stages, item, status ...) of ``mon`` facing ``other``."""
        self._sid(mon, env, other)
        return mon.Spe

    def hit_prob(self, env, user, target, move):
        """Accuracy of ``move`` (caller has just refreshed both mons' stats)."""
        acc = move.get('accuracy')
        p = 1.0 if (acc is True or acc is None) else acc / 100.0
        if p >= 1.0 or 'No Guard' in (user.ability, target.ability) or target.vstatus.get('lockon'):
            return 1.0
        name = move['name']
        if name in ('Thunder', 'Hurricane'):
            if env.weather in ('sunnyday', 'desolateland'):
                p = 0.5
            elif env.weather in ('RainDance', 'primordialsea'):
                return 1.0
        elif name == 'Blizzard' and env.weather == 'hail':
            return 1.0
        if user.item == 'Wide Lens':
            p *= 1.1
        if user.ability == 'Victory Star':
            p *= 1.1
        elif user.ability == 'Compound Eyes':
            p *= 1.3
        elif user.ability == 'Hustle' and move['category'] == 'Physical':
            p *= 0.8
        if target.ability == 'Wonder Skin' and move['category'] == 'Status':
            p *= 0.5
        return min(1.0, p * user.Acc / target.Eva)

    def best_attack(self, ctx, env, user, target, ids, weights=None):
        """Most valuable damaging move of ``user`` against ``target`` (or None)."""
        if not user.alive or not target.alive or target.HP <= 0:
            return None
        self._sid(user, env, target)
        self._sid(target, env, user)
        hp = target.HP
        can_act = act_prob(user)
        best, best_score = None, 0.0
        for mid in ids:
            if mid >= len(user.move_infos):
                continue
            mv = user.move_infos[mid]
            name = mv['name']
            if mv['category'] == 'Status' or name in _NO_ATTACK or 'selfdestruct' in mv or 'ohko' in mv:
                continue
            if name in ('Fake Out', 'First Impression') and not user.switch_on:
                continue
            if target.off_field and not (name, target.off_field) in (
                    ('Thunder', 'Fly'), ('Thunder', 'Bounce'), ('Earthquake', 'Dig')):
                continue                       # unreachable behind Fly / Dig until it comes back
            d_hi = self.damage(ctx, env, user, target, mv)
            if d_hi <= 1:
                continue
            eff = 1.0
            flags = mv.get('flags') or {}
            if 'charge' in flags and not user.charge:
                eff = 1.0 if (name in ('Solar Beam', 'Solar Blade') and env.weather in ('sunnyday', 'desolateland')) else 0.5
            if 'multihit' in mv:
                hits = mv['multihit']
                eff *= 3.0 if isinstance(hits, list) else max(1, hits)
            elif (user.ability == 'Parental Bond' and 'is_z_move' not in mv
                  and 'charge' not in flags and 'isFutureMove' not in mv):
                eff *= 1.25
            p = self.hit_prob(env, user, target, mv) * eff
            if name == 'Sucker Punch':
                p *= 0.65
            if weights is not None and mid < len(weights):
                p *= weights[mid]
            p *= can_act
            d_lo = d_hi * 0.85
            if d_lo >= hp:
                pko = 1.0
            elif d_hi >= hp:
                pko = (d_hi - hp) / (0.15 * d_hi)
            else:
                pko = 0.0
            d_avg = min(d_hi * 0.925, hp)
            score = p * (d_avg + 0.6 * hp * pko)
            if score > best_score:
                best, best_score = Attack(p, pko, d_avg, mv.get('priority', 0)), score
        return best

    def exchange(self, ctx, env, att, dfn, att_ids, att_w, dfn_ids, dfn_w):
        """Expected net HP fraction ``att`` gains if both sides attack next turn."""
        if not att.alive or not dfn.alive:
            return 0.0
        key = (tuple(att_ids), tuple(dfn_ids), self._eid(env), self._sid(att, env, dfn),
               self._sid(dfn, env, att), id(att_w), id(dfn_w))
        val = self.ex_cache.get(key)
        if val is not None:
            return val
        a = self.best_attack(ctx, env, att, dfn, att_ids, att_w)
        b = self.best_attack(ctx, env, dfn, att, dfn_ids, dfn_w)
        loss_dfn = loss_att = ko_a = 0.0
        first = 0.0
        if a is not None:
            loss_dfn = a.p * min(a.d_avg, dfn.HP) / dfn.maxHP
            ko_a = a.p * a.pko
        if b is not None:
            loss_att = b.p * min(b.d_avg, att.HP) / att.maxHP
            if a is not None:
                first = order_prob(env, att, a.priority, dfn, b.priority)
                loss_att *= 1.0 - first * ko_a
        val = loss_dfn - loss_att
        self.ex_cache[key] = val
        return val


# --------------------------------------------------------------------------
# module level helpers
# --------------------------------------------------------------------------

def _first(env, sa, pa, sb, pb):
    if pa != pb:
        first = 1.0 if pa > pb else 0.0
    elif sa > sb:
        first = 1.0
    elif sa < sb:
        first = 0.0
    else:
        first = 0.5
    if env.pseudo_weather['trickroom'] > 0:
        first = 1.0 - first
    return first


def order_prob(env, a, pa, b, pb):
    """Probability ``a`` acts before ``b`` given the moves' priorities and speeds."""
    first = _first(env, a.Spe, pa, b.Spe, pb)
    if pa == pb and not env.__dict__.get('_speeds_resolved'):
        # static picture of a foe whose speed build is unknown: average over both builds
        ua, ub = a.__dict__.get('_speeds'), b.__dict__.get('_speeds')
        if ua or ub:
            builds = []
            for mon, u in ((a, ua), (b, ub)):
                builds.append((u[2], (u[0], u[1])) if u else (0.0, (mon.Spe, mon.Spe)))
            (paf, sa), (pbf, sb) = builds
            first = sum(pa_ * pb_ * _first(env, sa[fa], pa, sb[fb], pb)
                        for fa, pa_ in ((0, paf), (1, 1.0 - paf))
                        for fb, pb_ in ((0, pbf), (1, 1.0 - pbf)))
    return first


def _asleep(mon):
    """Of a sleeping Pokemon whose rounds left are not told: ``(the chance it wakes and acts this round, the rounds
    it still sleeps)`` as the AI hypothesised (``FoeMon._build``); ``None`` when its count is known."""
    return mon.__dict__.get('_asleep')


def act_prob(mon):
    """Probability the mon manages to act next turn."""
    if mon.vstatus['mustrecharge'] or (mon.ability == 'Truant' and mon.truant_loaf):
        return 0.0
    p = 1.0
    st = mon.status
    if st == 'slp':
        p = _asleep(mon)[0] if _asleep(mon) else (0.0 if mon.status_turn > 0 else 1.0)
    elif st == 'frz':
        p = 0.2
    elif st == 'par' and mon.ability != 'Quick Feet':
        p = 0.75
    if mon.vstatus['confusion'] and mon.ability != 'Own Tempo':
        p *= 1 - CONFUSION_SELF_HIT
    if mon.vstatus['attract']:
        p *= 0.5
    return p


def _is_physical(mon):
    return any(m['category'] == 'Physical' and m.get('basePower', 0) > 0 for m in mon.move_infos)


def status_penalty(mon, hp=None):
    st = mon.status
    if not st:
        return 0.0
    hp = mon.HP / float(mon.maxHP) if hp is None else hp
    scale = min(1.0, 0.25 + hp)      # a nearly dead mon loses little to status
    ab = mon.ability
    if st == 'brn':
        if ab == 'Guts':
            return 0.04 * scale
        return (0.10 + (0.10 if _is_physical(mon) else 0.0)) * scale
    if st == 'tox':
        return 0.0 if ab == 'Poison Heal' else (0.12 if ab == 'Magic Guard' else 0.32) * scale
    if st == 'psn':
        return 0.0 if ab == 'Poison Heal' else (0.10 if ab == 'Magic Guard' else 0.22) * scale
    if st == 'par':
        return 0.0 if ab in ('Limber', 'Quick Feet') else 0.14 * scale
    if st == 'slp':
        return 0.12 * min(_asleep(mon)[1] if _asleep(mon) else mon.status_turn, 3) * scale
    if st == 'frz':
        return 0.18 * scale
    return 0.0


def mon_value(mon):
    hp = mon.HP / float(mon.maxHP)
    v = hp - status_penalty(mon, hp)
    vs = mon.vstatus
    scale = min(1.0, 0.25 + hp)
    if vs['leechseed']:
        v -= 0.10 * scale
    if vs['confusion']:
        v -= 0.05 * scale
    if vs['curse']:
        v -= 0.25 * scale
    if vs['taunt']:
        v -= 0.03 * sum(1 for m in mon.move_infos if m['category'] == 'Status')
    if vs['encore'] or vs['disable']:
        v -= 0.03
    if vs['substitute']:
        v += min(0.15, 0.5 * vs['substitute'] / float(mon.maxHP))
    pp = mon.pp
    if pp and any(pp) and not all(pp):
        v -= 0.01 * sum(1 for x in pp if not x)
    return v


def hazard_hp(env, mon):
    """HP fraction ``mon`` pays for the entry hazards on its side (Stealth Rock, Spikes)."""
    side = env.side_condition[mon.pid]
    cost = 0.0
    if side['stealthrock']:
        eff = 1.0
        for t in mon.attr:
            eff *= get_attr_fac('Rock', t)
        cost += eff / 8.0
    if side['spikes'] and not imm_ground(mon, env):
        cost += side['spikes'] / 8.0
    return cost


def entry_cost(env, mon):
    """HP fraction (plus status cost) the mon pays when it switches in."""
    if not mon.alive or mon.ability == 'Magic Guard':
        return 0.0
    side = env.side_condition[mon.pid]
    cost = hazard_hp(env, mon)
    if (side['toxicspikes'] or side['stickyweb']) and not imm_ground(mon, env):
        if side['toxicspikes'] and 'Poison' not in mon.attr and 'Steel' not in mon.attr \
                and mon.ability != 'Immunity':
            cost += 0.32 if side['toxicspikes'] > 1 else 0.22
        if side['stickyweb']:
            cost += 0.03
    return cost


def field_value(ev, env, me, foe):
    """Hazards on both sides (what they will cost the living team members) and screens."""
    v = 0.0
    for team, pid, sign in ((me.pkms, me.pid, -1.0), (foe.pkms, foe.pid, 1.0)):
        side = env.side_condition[pid]
        if side['stealthrock'] or side['spikes'] or side['toxicspikes'] or side['stickyweb']:
            cost = 0.0
            for mon in team:
                if mon.alive:
                    ev.refresh(mon, env)
                    cost += entry_cost(env, mon)
            v -= sign * HAZARD_DISCOUNT * cost
        turns = 0
        for wall in _WALLS:
            if side[wall] > 0:
                turns += min(5, side[wall])
        v += sign * min(0.2, SCREEN_VALUE * turns)
    return v


def usable_ids(mon):
    """Moves the active mon may use next turn (engine mask: choice lock, taunt, pp ...)."""
    mask = mon.move_mask
    return [i for i in range(len(mon.move_infos)) if i >= len(mask) or mask[i]]


def bench_ids(mon):
    return [i for i, pp in enumerate(mon.pp) if i >= len(mon.move_infos) or pp > 0]


def positional(ctx, env, me, foe, ev):
    """Expected damage exchange on the field, and either side's best switch improvement."""
    a = me.get_pivot()
    b = foe.get_pivot()
    if not a.alive or not b.alive:
        return 0.0
    a_ids = usable_ids(a)
    b_ids = usable_ids(b)
    ex = ev.exchange(ctx, env, a, b, a_ids, None, b_ids, ctx.foe_weights[b.pkm_id])
    gain = 0.0
    for mon in me.pkms:
        if mon.alive and mon is not a:
            g = ev.exchange(ctx, env, mon, b, bench_ids(mon), None, b_ids,
                            ctx.foe_weights[b.pkm_id]) - entry_cost(env, mon) - ex
            if g > gain:
                gain = g
    for f in foe.pkms:
        if f.alive and f is not b:
            g = ev.exchange(ctx, env, f, a, bench_ids(f), ctx.foe_weights[f.pkm_id], a_ids, None) \
                + entry_cost(env, f) + ex
            if g > gain:
                gain = g
    return W_EXCHANGE * ex + W_SWITCH * gain


def state_value(ctx, env, me, foe, over):
    """Value of a (simulated) battle state in units of "fraction of a Pokemon"."""
    if over:
        if me.lose():
            return -WIN + 0.01 * sum(m.HP / float(m.maxHP) for m in me.pkms if m.alive)
        return WIN - 0.01 * sum(m.HP / float(m.maxHP) for m in foe.pkms if m.alive)
    ev = ctx.evaluator
    ev.stamp += 1        # new state: the previous evaluation's signatures are void
    v = positional(ctx, env, me, foe, ev) + field_value(ev, env, me, foe)
    for mon in me.pkms:
        if mon.alive:
            v += mon_value(mon)
    for mon in foe.pkms:
        if mon.alive:
            v -= mon_value(mon)
    return v
