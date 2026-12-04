"""Internal battle model built from the public observation.

The world of a decision (``Context``) is made of what the seat is entitled to and of nothing of the live battle: the
observation (``engine.observe.observe``), the field as it tells of it (``engine.turn.field_like``) and the seat's own
side as the engine copied it (``engine.turn.side_of``).  Everything about the foe is an *estimate*: revealed state from
the observation, completed with metagame priors and with damage measured so far (see ``Memory``) for what is still
hidden.
"""
from lib.functions import gen_stats, pkm_to_key
from ai.smart_ai import knowledge as kn
from ai.smart_ai.sim import SimGame, SimPlayer, clone_player, spawn

MAX_IVS = {'hp': 31, 'atk': 31, 'def': 31, 'spa': 31, 'spd': 31, 'spe': 31}


def guess_evs():
    return {'hp': 0, 'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0}


def _with_spe(stats, spe):
    """Same stats with another speed (keeping the key order the engine unpacks)."""
    new = dict(stats)
    new['spe'] = int(spe)
    return new


class FoeMon:
    """Estimate of one opposing Pokemon.

    ``moves`` is a list of ``{move, known, weight, pp, maxpp}``: revealed moves
    have ``known=True`` / ``weight=1``, unrevealed slots are filled with guesses.
    ``spawn`` rebuilds it as an engine Pokemon for one simulation.
    """
    __slots__ = ('idx', 'name', 'key', 'types', 'gender', 'level', 'weight', 'base', 'can_evo',
                 'evs', 'nature', 'hp_frac', 'status', 'status_turn', 'stat_lv', 'vstatus',
                 'ability', 'ability_known', 'item', 'moves', 'alive', 'last_move', 'protect_turn',
                 'charge', 'charge_round', 'off_field', 'lock', 'physical', 'stats', 'stats_fast',
                 'stats_slow', 'p_fast', 'bulk', 'offense', 'activate', 'fresh', 'uncertain_speed',
                 'bases')

    def __init__(self, info, idx, memory):
        self.idx = idx
        self.bases = None
        self.name = info.get('name') or 'Unknown'
        self.key = pkm_to_key(self.name)
        dex = kn.species_info(self.name) or {}
        self.base = dex.get('baseStats') or {s: 80 for s in MAX_IVS}
        self.types = list(info.get('type') or dex.get('types') or ['Normal'])
        self.gender = info.get('gender')
        self.level = info.get('lv') or 100
        self.weight = info.get('weight', 50.0)
        self.can_evo = 'evos' in dex

        prior = kn.usage_prior(self.key)
        if prior:
            evs = dict(guess_evs())
            evs.update({k: v for k, v in prior['evs'].items() if v is not None})
            self.nature = prior['nature']
        else:
            evs, self.nature = kn.guess_spread(self.base)
        self.evs = evs
        self.stats = gen_stats(self.base, evs, MAX_IVS, self.level, self.nature)
        self._model_speed(idx, memory, prior is not None)

        # revealed ability beats the prior; the prior beats the dex
        ability = info.get('ability')
        self.ability_known = bool(ability) and ability != 'unrevealed'
        if self.ability_known:
            self.ability = ability
        else:
            self.ability = (prior or {}).get('ability') or kn.dex_ability(dex)
        self.item = (prior or {}).get('item') if prior else None
        if self.item == 'Choice Scarf' and memory.no_scarf.get(idx):
            self.item = None                  # measured damage says it holds something else

        self.hp_frac = max(0.0, min(1.0, info.get('hp_perc') or 0.0))
        self.status = info.get('status')
        self.status_turn = info.get('status_turn') or 0
        self.stat_lv = dict(info.get('stat_lv') or {})
        self.vstatus = dict(info.get('vstatus') or {})
        self.alive = bool(info.get('alive'))

        self.physical = self.base.get('atk', 80) >= self.base.get('spa', 80)
        self.moves = build_moves(info.get('moves') or [], prior, self.types, self.physical)

        self.last_move = memory.last_move.get(idx)
        self.protect_turn = memory.protect.get(idx, 0)
        self.charge = memory.charge.get(idx)
        self.charge_round = memory.charge_round.get(idx, 0)
        self.off_field = memory.off_field.get(idx)
        self.lock = memory.lock.get(idx)
        self.bulk = memory.bulk.get(idx)
        self.offense = memory.offense.get(idx)

        # engine "just switched in" flags: decide whether entry abilities may
        # fire again and whether Fake Out still works for this foe
        seen = memory.pivot_seen if memory.pivot_id == idx else 0
        if seen >= 3 or (seen == 2 and not memory.pivot_is_lead):
            self.activate = self.fresh = False
        else:
            self.fresh = True
            self.activate = seen <= 1 and (seen == 0 or memory.pivot_is_lead)

    def _model_speed(self, idx, memory, has_prior):
        """Pick the speed builds the simulations draw from.

        With a known standard spread and nothing contradicting it, speed is taken
        for certain.  Otherwise (no data, damage that proves the foe runs another
        set, an observed turn order ...) it is a range between two builds and
        every second simulated turn uses the fast one.
        """
        fast_evs, slow_evs = dict(self.evs), dict(self.evs)
        fast_evs['spe'], slow_evs['spe'] = 252, 0
        fast = gen_stats(self.base, fast_evs, MAX_IVS, self.level, 'Timid')
        slow = gen_stats(self.base, slow_evs, MAX_IVS, self.level, None)
        top, bottom, centre = fast['spe'], slow['spe'], self.stats['spe']
        lo, hi = memory.spe_lo.get(idx), memory.spe_hi.get(idx)
        if has_prior and lo is None and hi is None \
                and not memory.set_mismatch.get(idx) and not memory.no_scarf.get(idx):
            self.stats_fast = self.stats_slow = self.stats
            self.p_fast = 1.0
            self.uncertain_speed = False
            return
        if has_prior:                      # the prior stays inside the range
            bottom, top = min(bottom, centre), max(top, centre)
            fast = slow = self.stats
        lower, upper = bottom, top
        if lo is not None:                 # faster than every plain build: Scarf / doubled
            lower = max(lower, lo)
            upper = max(upper, min(lo * 1.5, top * 2))
        if hi is not None:
            upper = min(upper, hi)
            lower = min(lower, upper)
        if upper - lower <= 6:             # the evidence pins the speed down
            self.stats = self.stats_fast = self.stats_slow = _with_spe(self.stats, (lower + upper) // 2)
            self.p_fast = 1.0
            self.uncertain_speed = False
            return
        self.stats_slow = _with_spe(slow, lower)
        self.stats_fast = _with_spe(fast, upper)
        if has_prior:                      # trust the prior, the closer it lies to a build
            t = min(1.0, max(0.0, float(centre - lower) / (upper - lower)))
            self.p_fast = 0.25 + 0.5 * t
        else:
            self.p_fast = 0.75 if self.base.get('spe', 80) >= 90 else 0.35
        self.uncertain_speed = True

    def usable_move_ids(self):
        """Moves the foe's active could choose this turn."""
        if self.lock:
            return [i for i, m in enumerate(self.moves) if m['move']['name'] == self.lock[0]]
        if self.charge:
            return [i for i, m in enumerate(self.moves) if m['move']['name'] == self.charge]
        taunted = self.vstatus.get('taunt', 0) > 0
        return [i for i, m in enumerate(self.moves)
                if m['pp'] > 0 and not (taunted and m['move']['category'] == 'Status')]

    def prepare(self, template):
        """Pre-build the attribute dicts of every speed variant (once per decision)."""
        variants = (None, True, False) if self.uncertain_speed else (None,)
        self.bases = {fast: self._build(template, fast) for fast in variants}

    def _build(self, template, fast):
        stats = self.stats
        if fast is not None and self.uncertain_speed:
            stats = self.stats_fast if fast else self.stats_slow
        if self.offense or self.bulk:
            stats = dict(stats)
            if self.offense:
                # damage measured so far says the foe hits harder / softer than assumed
                stats['atk'] *= self.offense[0]
                stats['spa'] *= self.offense[1]
            if self.bulk:
                # ... and that it is bulkier / frailer than assumed
                stats['def'] /= self.bulk[0]
                stats['spd'] /= self.bulk[1]
        d = dict(template)
        d['name'] = d['base_name'] = self.name
        d['gender'] = self.gender
        d['lv'] = self.level
        d['evs'] = self.evs
        d['ivs'] = MAX_IVS
        d['nature'] = self.nature
        d['moves'] = [m['move']['name'] for m in self.moves]
        d['move_infos'] = [m['move'] for m in self.moves]
        d['pp'] = [m['pp'] for m in self.moves]
        d['maxpp'] = [m['maxpp'] for m in self.moves]
        d['base_item'] = d['item'] = self.item
        d['used_item'] = None
        d['base_ability'] = d['current_ability'] = d['ability'] = self.ability
        d['ability_revealed'] = self.ability_known
        d['sp'] = self.base
        d['base_attr'] = d['attr'] = list(self.types)
        d['base_weight'] = d['weight'] = self.weight
        d['can_evo'] = self.can_evo
        d['base_stats'] = stats
        d['stats'] = dict(stats)
        d['maxHP'] = int(stats['hp'])
        d['HP'] = max(1, int(round(self.hp_frac * d['maxHP']))) if self.alive else 0
        d['stat_lv'] = dict(self.stat_lv)
        d['status'] = self.status
        d['status_turn'] = self.status_turn
        d['vstatus'] = dict(template['vstatus'], **self.vstatus)
        d['move_mask'] = [True] * len(self.moves)
        d['z_mask'] = [False] * len(self.moves)
        d['alive'] = self.alive
        d['pkm_id'] = self.idx
        d['last_move'] = self.last_move
        d['protect_turn'] = self.protect_turn
        d['activate'] = self.activate
        d['switch_on'] = self.fresh
        d['charge'] = self.charge
        d['charge_round'] = self.charge_round
        d['off_field'] = self.off_field
        d['lock_move'], d['lock_round'] = self.lock if self.lock else (None, 0)
        # while the speed build is undecided, the static evaluation averages over both
        d['_speeds'] = ((self.stats_fast['spe'], self.stats_slow['spe'], self.p_fast)
                        if self.uncertain_speed else None)
        return d

    def spawn(self, player, fast=None):
        """Reconstruct the Pokemon as an engine object for one simulation, in the seat ``player``."""
        return spawn(self.bases[fast if fast is not None and self.uncertain_speed else None], player)


def build_moves(slots, prior, types, physical):
    """Revealed moves + prior based guesses filling the unrevealed slots."""
    moves = []
    for slot in slots:
        name = slot.get('name') if slot else None
        mv = kn.move_info(name)
        if mv is not None:
            moves.append({'move': mv, 'known': True, 'weight': 1.0,
                          'pp': slot.get('pp', mv.get('pp', 10)),
                          'maxpp': slot.get('maxpp', mv.get('pp', 10))})
    missing = max(0, len(slots) - len(moves))
    if missing:
        guesses = []
        if prior:
            for name, share in sorted(prior['moves'].items(), key=lambda kv: -kv[1]):
                mv = kn.move_info(name)
                if mv is None or share < 0.12 or name == 'Hidden Power':
                    continue
                if any(m['move'] is mv for m in moves):
                    continue
                guesses.append((mv, min(1.0, 0.3 + share)))
        if not any(m['move']['category'] != 'Status' for m in moves):
            # never assume a foe is harmless: make sure one attack is modelled
            stabs = kn.generic_stab(types, physical)
            if stabs and all(stabs[0] is not g[0] for g in guesses):
                guesses.insert(0, (stabs[0], 0.5))
        if len(guesses) < missing:
            for mv in kn.generic_stab(types, physical):
                if not any(m['move'] is mv for m in moves) and all(mv is not g[0] for g in guesses):
                    guesses.append((mv, 0.5))
        moves.extend({'move': mv, 'known': False, 'weight': w, 'pp': mv.get('pp', 10),
                      'maxpp': mv.get('pp', 10)} for mv, w in guesses[:missing])
    return moves


class Memory:
    """What the AI remembers between turns about the foe (revealed or measured)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.round = None
        self.snapshot = None
        self.last_move = {}
        self.protect = {}
        self.charge = {}        # foe idx -> move it is charging (its next move is forced)
        self.charge_round = {}  # foe idx -> turns of the current charge (engine counter)
        self.off_field = {}     # foe idx -> Fly / Dig / Bounce it is still unreachable behind
        self.lock = {}
        self.bulk = {}
        self.offense = {}
        self.spe_lo = {}        # foe idx -> its speed is at least this (it outsped my mon)
        self.spe_hi = {}        # foe idx -> its speed is below this (my mon outsped it)
        self.set_mismatch = {}  # foe idx -> measured damage contradicts the assumed set
        self.no_scarf = {}      # foe idx -> it was assumed to hold a Choice Scarf but hits harder
        self.foe_cautious = 0   # times my Sucker Punch found a non-attacking foe
        self.foe_sw_streak = 0  # turns in a row the foe switched its active out
        self.pivot_id = None
        self.pivot_seen = 0
        self.pivot_is_lead = False

    def track_pivot(self, idx, round_no):
        """Count consecutive turns the same foe mon stayed on the field."""
        if round_no == self.round:
            return
        self.round = round_no
        if idx != self.pivot_id:
            self.pivot_id = idx
            self.pivot_seen = 1
            self.pivot_is_lead = round_no in (0, 1)
            for table in (self.last_move, self.protect, self.charge, self.charge_round, self.off_field):
                table.pop(idx, None)        # switching in clears them in the engine
            self.lock.pop(idx, None)
        else:
            self.pivot_seen += 1


class Context:
    """Everything one decision needs: observation, estimates, scratch engine state.

    Made of ``side`` (the seat's own side as the engine copied it: ``engine.turn.side_of``), ``field`` (the field as
    the observation tells of it, given the sandbox as its generator: ``engine.turn.field_like``) and ``obs``.  It
    holds no player, no field and no log of the live battle: ``side`` is the seat's side in copies, ``env0`` a field
    of its own that draws from the sandbox, ``me0`` and ``foe0`` the two seats of a world the AI makes up.
    """

    def __init__(self, ai, side, field, obs):
        self.ai = ai
        self.side = side
        self.pid = side.pid
        self.obs = obs
        self.memory = ai.memory
        self.template = ai.template
        self.sandbox = ai.sandbox
        self.evaluator = ai.evaluator
        self.round = obs.get('round')
        self.memory.track_pivot(obs['foe_team']['pivot'], self.round)
        self.env0 = field
        self.game = SimGame()
        self.log = self.game.log
        self.utils = self.game.utils
        self.foe = [FoeMon(info, i, self.memory) for i, info in enumerate(obs['foe_team']['pkms'])]
        self.foe_pivot = obs['foe_team']['pivot']
        self.foe_weights = [[m['weight'] for m in f.moves] for f in self.foe]
        for f in self.foe:
            f.prepare(self.template)
        self.me0 = clone_player(side, self.env0, self.log, self.game)
        self.foe0 = self.foe_player(self.env0, self.log, {})

    def foe_player(self, env, log, fast_map):
        """Simulated foe team; ``fast_map`` picks the speed build of uncertain mons."""
        pl = SimPlayer(1 - self.pid, self.game)
        pl.name = 'foe'
        pl.env = env
        pl.log = log
        pl.pivot = self.foe_pivot
        pl.alive = [f.alive for f in self.foe]
        pl.pkms = [f.spawn(pl, fast_map.get(i)) for i, f in enumerate(self.foe)]
        return pl
