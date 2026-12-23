"""What the rules ask of a battle: the stats a Pokemon has, what a move would do, whether it can reach its
target, who goes first.

Every function here reads the battle and answers.  It changes nothing, draws no random number and tells no
log (stage 2h of the refactor), so a decision may ask as often as it likes, of the battle itself.  What is
asked is the battle as it stands: the ability and the item that a Pokemon's rules consult are the ones its
last ``calc_stat`` left in force (``ability_in_force`` and ``item_in_force`` say which they are).

The rules that act keep what they do to the battle to themselves.  ``engine.utils.Utils.calc_dmg`` asks
``damage`` and then tells the log, draws the critical hit and the roll, and spends what the hit spends;
``Utils.check_useful`` asks ``always_hits``, ``turned_away`` and ``accuracy`` and does what the target's
ability does about a move it turns away; ``Utils.check_prior`` asks ``quicker_of`` and ``order_of`` and
draws the coin of every tie, as it always did;
``engine.pokemon.Pokemon.calc_stat`` asks the stats and keeps them.  Before this batch each of those held
the whole of its rule.  ``tests/test_engine_queries.py`` keeps the way each was written, and makes sure
that the way it was and the way it is give the same answer, on two copies of one battle.

Nothing here imports ``main``, and nothing here tells or draws: the module holds the shared helpers, reads
the data tables and the declaration tables of the rule layer, and asks ``engine.hooks`` for what a state of
the field does (stage 5, batch 5b: the rules
that read the weather, the terrain, a pseudo-weather or a wall are handlers of the rule layer).
"""

import copy

from data.derived import Z_MOVES
from data.moves import Moves
from data.rules.gen7 import ACC_STAGE_MULT, CRIT_RATE, STAGE_MULT
from data.stats import Nature
from engine import hooks
from engine.ids import ActionType
from engine.rules.items import EXCLUSIVE_Z_CRYSTALS as exclusive_z_crystals
from engine.rules.moves import CRIT_MOVES as ct_move
from engine.rules.moves import Z_POWER_OVERRIDES

# the abilities a Mold Breaker user's damaging move does not ask of its target
MOLD_BREAKER_SEES_THROUGH = {
    'Battle Armor', 'Clear Body', 'Damp', 'Dry Skin', 'Filter', 'Flash Fire', 'Flower Gift', 'Heatproof',
    'Hyper Cutter', 'Immunity', 'Inner Focus', 'Insomnia', 'Keen Eye', 'Leaf Guard', 'Levitate',
    'Lightning Rod', 'Limber', 'Magma Armor', 'Marvel Scale', 'Motor Drive', 'Oblivious', 'Own Tempo',
    'Sand Veil', 'Shell Armor', 'Shield Dust', 'Simple', 'Snow Cloak', 'Solid Rock', 'Soundproof',
    'Sticky Hold', 'Storm Drain', 'Sturdy', 'Suction Cups', 'Tangled Feet', 'Thick Fat', 'Unaware',
    'Vital Spirit', 'Volt Absorb', 'Water Absorb', 'Water Veil', 'White Smoke', 'Wonder Guard',
    'Big Pecks', 'Contrary', 'Friend Guard', 'Heavy Metal', 'Light Metal', 'Magic Bounce', 'Multiscale',
    'Sap Sipper', 'Telepathy', 'Wonder Skin', 'Aroma Veil', 'Bulletproof', 'Flower Veil', 'Fur Coat',
    'Overcoat', 'Sweet Veil', 'Dazzling', 'Disguise', 'Fluffy', 'Queenly Majesty', 'Water Bubble',
    'Mirror Armor', 'Punk Rock', 'Ice Scales', 'Ice Face', 'Pastel Veil'}

# abilities that Neutralizing Gas cannot suppress (pending issue 186)
CANT_SUPPRESS_ABILITIES = frozenset((
    'Neutralizing Gas', 'Multitype', 'Stance Change', 'Schooling', 'Comatose',
    'Shields Down', 'Disguise', 'RKS System', 'Battle Bond', 'Power Construct', 'Ice Face',
))

ABILITIES = hooks.ABILITY_HOOKS
ITEMS = hooks.ITEM_HOOKS
MOVES = hooks.MOVE_POINT_HOOKS


# the stats of a Pokemon


def ability_in_force(pkm, moldbreak=False, env=None):
    """The ability the rules consult for ``pkm``: its current one, none under Neutralizing Gas (unless
    unsuppressable), or none while the damaging move of a Mold Breaker user is resolved (``moldbreak``)
    and the ability is one Mold Breaker sees through."""
    if env is not None and env.neutralizing_gas > 0 and pkm.current_ability not in CANT_SUPPRESS_ABILITIES:
        return None
    if moldbreak and pkm.current_ability in MOLD_BREAKER_SEES_THROUGH:
        return None
    return pkm.current_ability


def item_in_force(pkm, env, target=None):
    """The item the rules consult for ``pkm``: none under Magic Room, with Klutz or Embargo, and a berry
    under Unnerve (its own, or its foe ``target``'s)."""
    if (hooks.ask_field('item_in_force', env, ('pseudo',))
            or (pkm.ability and hooks.ask(ABILITIES, 'block_held_item', pkm.ability))
            or pkm.vstatus['embargo']):
        return None
    if pkm.base_item and 'Berry' in pkm.base_item and (
            (pkm.ability and hooks.ask(ABILITIES, 'block_berry_use', pkm.ability))
            or (target and target.ability and hooks.ask(ABILITIES, 'block_berry_use', target.ability))):
        return None
    return pkm.base_item


def keeps_item(pkm):
    """Whether ``pkm``'s ability keeps its held item from being removed (Sticky Hold)."""
    return bool(pkm.ability and hooks.ask(ABILITIES, 'keep_item', pkm.ability))


class Stats:
    """What ``stats`` answers: the ability and the item in force, attack, defense, special attack, special
    defense, speed, evasion, accuracy, and the weight."""
    __slots__ = ('ability', 'item', 'atk', 'def_', 'satk', 'sdef', 'spe', 'eva', 'acc', 'weight')

    def __init__(self, ability, item, atk, def_, satk, sdef, spe, eva, acc, weight):
        self.ability = ability
        self.item = item
        self.atk = atk
        self.def_ = def_
        self.satk = satk
        self.sdef = sdef
        self.spe = spe
        self.eva = eva
        self.acc = acc
        self.weight = weight

    def __repr__(self):
        return 'Stats(%r, %r, atk=%r, def=%r, satk=%r, sdef=%r, spe=%r, eva=%r, acc=%r, weight=%r)' % (
            self.ability, self.item, self.atk, self.def_, self.satk, self.sdef, self.spe, self.eva,
            self.acc, self.weight)


def stat_values(pkm, env, ability, item, raw=False):
    """The seven battle stats of ``pkm``: attack, defense, special attack, special defense, speed, evasion
    and accuracy, with their stages, its ``ability``, its ``item``, its status and the field.  ``raw`` is
    for the move of an Unaware Pokemon: the four battle stats come without their boosts (speed, accuracy
    and evasion keep theirs: Unaware does not ignore those)."""
    _, Atk, Def, Satk, Sdef, Spe = pkm.stats.values()
    Atk_lv, Def_lv, Satk_lv, Sdef_lv, Spe_lv, Eva_lv, Acc_lv, _ = pkm.stat_lv.values()

    if not raw:
        if Atk_lv:
            Atk *= calc_stat_lv(Atk_lv)
        if Def_lv:
            Def *= calc_stat_lv(Def_lv)
        if Satk_lv:
            Satk *= calc_stat_lv(Satk_lv)
        if Sdef_lv:
            Sdef *= calc_stat_lv(Sdef_lv)
    if Spe_lv:
        Spe *= calc_stat_lv(Spe_lv)
    Eva = calc_acc_lv(Eva_lv) if Eva_lv else 1.0
    Acc = calc_acc_lv(Acc_lv) if Acc_lv else 1.0

    # ability, weather, item, status and pseudo-weather (Wonder Room): all operate on one ``values`` list
    values = [Atk, Def, Satk, Sdef, Spe, Eva, Acc]
    if ability:
        hooks.ask(ABILITIES, 'stats', ability, pkm, values)
    hooks.ask_field('stats', env, ('weather', 'terrain'), ability, values)
    if pkm.unburden:
        values[4] *= 2

    # item
    if item:
        hooks.ask(ITEMS, 'stats', item, pkm, values)

    # status
    if pkm.status == 'par' and not (ability and hooks.ask(ABILITIES, 'paralysis_speed', ability)):
        values[4] *= 0.5

    # Wonder Room is asked where its rule was written, after the status: one ask for it and the weather would
    # move its swap before the multipliers of the items
    hooks.ask_field('stats', env, ('pseudo',), ability, values)
    hooks.ask_side('stats', env, pkm, ability, values)

    return int(values[0]), int(values[1]), int(values[2]), int(values[3]), int(values[4]), values[5], values[6]


def weight_of(pkm, ability):
    """What ``pkm`` weighs in this battle: twice with Heavy Metal, half with Light Metal."""
    weight = pkm.base_weight
    if ability:
        modified = hooks.ask(ABILITIES, 'weight', ability, weight)
        if modified is not None:
            return modified
    return weight


def stats(pkm, env, target=None, raw=False, moldbreak=False):
    """All ``calc_stat`` works out for ``pkm``, as values and without keeping them: the ability and the item
    in force, the seven stats and the weight."""
    ability = ability_in_force(pkm, moldbreak, env)
    item = item_in_force(pkm, env, target)
    Atk, Def, Satk, Sdef, Spe, Eva, Acc = stat_values(pkm, env, ability, item, raw)
    return Stats(ability, item, Atk, Def, Satk, Sdef, Spe, Eva, Acc, weight_of(pkm, ability))


# what a move would do


class Damage:
    """What ``damage`` answers.  ``fixed``: the damage of a move whose damage does not depend on a roll
    (Counter, Night Shade, Endeavor, the one-hit KOs ...), or None.  Otherwise: the ``power`` the move is
    used with, the ``attack`` and the ``defense`` it is computed from, ``before``: the formula without its
    multipliers, the multipliers ``stab``, ``type_buff`` and ``other`` (everything else: abilities, items,
    the field, the screens), the chance of a critical hit ``crit_rate`` and its multiplier ``crit``; and
    ``spends``: the items the hit would use up, as ``(the Pokemon, the item)``, in the order the hit uses
    them (a gem, a berry that weakens the hit).  ``roll`` gives the damage of one hit."""
    __slots__ = ('fixed', 'power', 'attack', 'defense', 'before', 'stab', 'type_buff', 'other', 'crit_rate',
                 'crit', 'spends', 'crit_before', 'crit_other')

    def __init__(self, fixed=None, power=0, attack=0, defense=0, before=0.0, stab=1.0, type_buff=1.0,
                 other=1.0, crit_rate=0.0, crit=1.5, spends=(), crit_before=None, crit_other=None):
        self.fixed = fixed
        self.power = power
        self.attack = attack
        self.defense = defense
        self.before = before
        self.stab = stab
        self.type_buff = type_buff
        self.other = other
        self.crit_rate = crit_rate
        self.crit = crit
        self.spends = spends
        self.crit_before = crit_before
        self.crit_other = crit_other

    def roll(self, crit, rnd):
        """The damage of one hit: with the critical multiplier ``crit`` (1, or ``self.crit``) and the roll
        ``rnd`` of 0.85 to 1.  Critical hits ignore negative attacker stages, positive defender stages,
        and Reflect / Light Screen / Aurora Veil."""
        if self.fixed is not None:
            return self.fixed
        if crit > 1:
            before = self.before if self.crit_before is None else self.crit_before
            other = self.other if self.crit_other is None else self.crit_other
            return int(before * self.stab * self.type_buff * crit * other * rnd)
        return int(self.before * self.stab * self.type_buff * crit * self.other * rnd)

    def __repr__(self):
        if self.fixed is not None:
            return 'Damage(fixed=%r)' % self.fixed
        return ('Damage(power=%r, attack=%r, defense=%r, before=%r, stab=%r, type_buff=%r, other=%r, '
                'crit_rate=%r, crit=%r, spends=%r)') % (
            self.power, self.attack, self.defense, self.before, self.stab, self.type_buff, self.other,
            self.crit_rate, self.crit, self.spends)


def fixed_damage(user, target, move):
    """The damage of a move whose damage is a value rather than a roll: Counter and Mirror Coat (twice
    what was taken this turn), the moves whose data gives it (``damage``), Endeavor, Nature's Madness,
    Guardian of Alola and the one-hit KOs.  None for any other move."""
    fixed = hooks.ask(MOVES, 'fixed_damage', move['name'], user, target)
    if fixed is not None:
        return fixed
    if 'damage' in move:
        if move['damage'] == 'level':
            return user.lv
        return int(move['damage'])
    if 'ohko' in move:
        return target.HP
    return None


def power(user, target, move, last):
    """The power ``move`` is used with: its own, and what the move makes of the battle (what the user
    holds, what it took this turn, whether the target is about to leave or is off the field, how much the
    two of them weigh and how fast they are)."""
    base = move['basePower']
    adjusted = hooks.ask(MOVES, 'power', move['name'], user, target, base, last)
    base = base if adjusted is None else adjusted
    if user.vstatus['charge']:
        base = hooks.ask(hooks.VOLATILE_HOOKS, 'power', 'charge', user, move['type'], base)
    return base


def crit_chance(user, target, move, env=None):
    """The chance that ``move`` hits home (``user``'s stages of a critical hit, the move, its item and its
    ability; always with Merciless against a poisoned target; zero under Lucky Chant) and the multiplier of
    a critical hit."""
    if env is not None and bool(hooks.ask_side('block_critical_hit', env, target)):
        return 0, 1
    ct_lv = 0
    if move['name'] in ct_move:
        ct_lv += 1
    if user.vstatus['focusenergy'] != 0:
        ct_lv += 2
    if user.vstatus['laserfocus']:
        ct_lv += hooks.ask(hooks.VOLATILE_HOOKS, 'critical_stage', 'laserfocus', user) or 0
    if user.item:
        ct_lv += hooks.ask(ITEMS, 'critical_stage', user.item) or 0
    if user.ability:
        ct_lv += hooks.ask(ABILITIES, 'critical_stage', user.ability) or 0
    ct_lv += user.stat_lv['ct']
    ct_rate = get_ct(ct_lv)
    if user.ability:
        correction = hooks.ask(ABILITIES, 'critical_hit', user.ability, target, ct_rate, 1.5)
        if correction is not None:
            return correction
    return ct_rate, 1.5


def attack_defense(user, target, move, crit=False):
    """What the damage of ``move`` is computed from: the attack of ``user`` and the defense of ``target``,
    physical or special; Psycho Burn and Secret Sword defend physically (``defensiveCategory``); Foul Play
    attacks with the target's attack; ``ignoreDefensive`` moves (Sacred Sword, Chip Away, Darkest Lariat)
    ignore the target's defensive stat stages; critical hits ignore negative attacker stages and positive
    defender stages."""
    ctg = move['category']
    atk_key = 'atk' if ctg == 'Physical' else 'spa'
    def_key = 'def' if (ctg == 'Physical' or ('defensiveCategory' in move and move['defensiveCategory'] == 'Physical')) else 'spd'
    Atk = user.Atk if atk_key == 'atk' else user.Satk
    Def = target.Def if def_key == 'def' else target.Sdef
    atk_holder = user
    swapped = hooks.ask(MOVES, 'attack_defense', move['name'], user, target, Atk, Def)
    if swapped is not None:
        Atk, Def = swapped
        atk_holder = target
        atk_key = 'atk'
    user_unaware = bool(user.ability and hooks.ask(ABILITIES, 'ignore_stat_stages', user.ability))
    target_unaware = bool(target.ability and hooks.ask(ABILITIES, 'ignore_stat_stages', target.ability))
    ignore_def = 'ignoreDefensive' in move and move['ignoreDefensive']
    if ignore_def and not user_unaware:
        def_lv = target.stat_lv[def_key]
        if def_lv:
            Def = max(1, int(Def / calc_stat_lv(def_lv)))
    if crit:
        atk_unaware = user_unaware if atk_holder is target else target_unaware
        atk_lv = atk_holder.stat_lv[atk_key]
        if atk_lv < 0 and not atk_unaware:
            Atk = max(1, int(Atk / calc_stat_lv(atk_lv)))
        if not ignore_def and not user_unaware:
            def_lv = target.stat_lv[def_key]
            if def_lv > 0:
                Def = max(1, int(Def / calc_stat_lv(def_lv)))
    return Atk, Def


def damage(user, target, move, env, last):
    """What one hit of ``move`` would do to ``target`` if ``user`` used it now: a ``Damage``.  ``last``:
    the user moves second in the turn (Analytic, Zoom Lens ... are for that).  Nothing is told, drawn or
    used up here; the items the hit would use up are named, for the rule that acts to use up."""
    fixed = fixed_damage(user, target, move)
    if fixed is not None:
        return Damage(fixed=fixed)
    sk_type = move['type']
    sk_name = move['name']
    ctg = move['category']
    flag = move['flags'] or {}        # ConfusionHit, the confusion self-hit, has no flags
    power_of_move = power(user, target, move, last)
    item_of_user = user.item
    item_of_target = target.item
    spends = []

    type_buff = calc_type_buff(move, target, env)

    ct_rate, ct = crit_chance(user, target, move, env)

    Atk, Def = attack_defense(user, target, move)
    crit_atk, crit_def = attack_defense(user, target, move, crit=True)
    lv = user.lv
    dmg = (2 * lv + 10) / 250 * Atk / Def * power_of_move + 2
    crit_before = ((2 * lv + 10) / 250 * crit_atk / crit_def * power_of_move + 2
                   if (crit_atk, crit_def) != (Atk, Def) else dmg)

    # the move's type is the user's (Struggle is typeless: no STAB)
    stab_buff = 1
    if sk_type in user.attr and not ('struggleRecoil' in move and move['struggleRecoil']):
        stab_buff = hooks.ask(ABILITIES, 'stab', user.ability) or 1.5 if user.ability else 1.5

    other_buff = 1

    mod = hooks.ask(MOVES, 'damage_modifier', sk_name, other_buff, user)
    if mod is not None:
        other_buff = mod

    # status
    if (user.status is 'brn' and ctg == 'Physical'
            and not hooks.ask(MOVES, 'ignore_burn_damage_penalty', sk_name)
            and not (user.ability and hooks.ask(ABILITIES, 'ignore_burn_damage_penalty', user.ability))):
        other_buff *= 0.5

    # ability
    if user.ability:
        buff = hooks.ask(ABILITIES, 'offensive_damage_early', user.ability, other_buff,
                         user, move, sk_type, ctg, flag, last)
        if buff is not None:
            other_buff = buff
    if (user.ability and hooks.ask(ABILITIES, 'damage_aura', user.ability, sk_type)) or (
            target.ability and hooks.ask(ABILITIES, 'damage_aura', target.ability, sk_type)):
        reversed_aura = ((user.ability and hooks.ask(ABILITIES, 'reverse_aura', user.ability))
                         or (target.ability and hooks.ask(ABILITIES, 'reverse_aura', target.ability)))
        other_buff *= 0.75 if reversed_aura else 1.3
    if user.ability:
        buff = hooks.ask(ABILITIES, 'offensive_damage_late', user.ability, other_buff,
                         user, target, move, env, sk_type, flag, type_buff, power_of_move)
        if buff is not None:
            other_buff = buff

    # item
    if item_of_user:
        hit = hooks.ask(ITEMS, 'offensive_damage_item', item_of_user, other_buff, user, sk_type, ctg, type_buff)
        if hit is not None:
            other_buff, spent = hit
            if spent:
                spends.append((user, item_of_user))

    # the target's berry
    if item_of_target:
        hit = hooks.ask(ITEMS, 'defensive_damage_item', item_of_target, other_buff, sk_type, type_buff)
        if hit is not None:
            other_buff, spent = hit
            if spent:
                spends.append((target, item_of_target))

    # the field: asked of the rule layer in the order the rules were written in -- the terrain, the weather, the
    # pseudo-weathers; whether the user and the target are on the ground is worked out only when a terrain asks
    def grounded(pkm):
        return not imm_ground(pkm, env)

    for factor in hooks.ask_field('power_and_damage', env, move_type=sk_type, move_name=sk_name, category=ctg,
                                  user=user, target=target, grounded=grounded):
        other_buff *= factor

    # the target
    if target.ability:
        buff = hooks.ask(ABILITIES, 'defensive_damage', target.ability, other_buff,
                         target, sk_type, flag, type_buff)
        if buff is not None:
            other_buff = buff

    # the walls of the side that is hit: asked of the rule layer (a move that passes them asks nothing;
    # critical hits ignore Reflect / Light Screen / Aurora Veil)
    crit_other = other_buff
    if sk_name != 'ConfusionHit' and not (user.ability and hooks.ask(ABILITIES, 'bypass_substitute', user.ability)):
        screens = hooks.ask_side('power_and_damage', env, target, move_type=sk_type, category=ctg,
                                 user=user, target=target, grounded=grounded)
        if screens:
            other_buff *= screens[0]

    if target.vstatus['protect'] and 'is_z_move' in move:
        other_buff *= 0.25
        crit_other *= 0.25

    return Damage(power=power_of_move, attack=Atk, defense=Def, before=dmg, stab=stab_buff, type_buff=type_buff,
                  other=other_buff, crit_rate=ct_rate, crit=ct, spends=tuple(spends),
                  crit_before=crit_before, crit_other=crit_other)


# whether a move can reach its target


class TurnedAway:
    """Why a move cannot reach its target (``why``: ``'off field'``, ``'status'``, ``'ability'``,
    ``'ground'`` or ``'type'``); the ability of the target that turns it away when one does (``ability``),
    whether that ability is told of before what it does (``tells_first``), and what it does (``does``:
    None, ``'heal'`` -- a quarter of its HP --, ``'boost'`` -- one stage of ``stat`` --, or
    ``'flash_fire'``)."""
    __slots__ = ('why', 'ability', 'tells_first', 'does', 'stat')

    def __init__(self, why, ability=None, tells_first=True, does=None, stat=None):
        self.why = why
        self.ability = ability
        self.tells_first = tells_first
        self.does = does
        self.stat = stat

    def __repr__(self):
        return 'TurnedAway(%r, ability=%r, tells_first=%r, does=%r, stat=%r)' % (
            self.why, self.ability, self.tells_first, self.does, self.stat)


def always_hits(user, target):
    """Whether a move of ``user`` cannot miss ``target``: one of them has No Guard, or the target is
    locked on to.  (It does not reach behind a protect, and the way it is played today it misses all the
    same: pending issue 40.)"""
    return bool((user.ability and hooks.ask(ABILITIES, 'always_hits', user.ability))
                or (target.ability and hooks.ask(ABILITIES, 'always_hits', target.ability))
                or target.vstatus['lockon'])


def turned_away(user, target, move, env, always_hit=False):
    """Why ``move`` of ``user`` cannot reach ``target`` as things are: a ``TurnedAway``, or None when
    nothing turns it away (whether it then hits is ``accuracy``).  ``always_hit``: ``always_hits`` says so;
    then the target is reached even off the field.  The reasons come in the order the rules ask."""
    if 'target' in move and move['target'] == 'all':
        return None
    sk_type = move['type']
    sk_name = move['name']
    sk_ctg = move['category']
    sk_flag = move['flags']

    if target.off_field and not always_hit:
        if not hooks.ask(MOVES, 'reaches_off_field', sk_name, target):
            return TurnedAway('off field')

    if sk_ctg == 'Status':
        if move['target'] == 'normal' and 'Grass' in target.attr and sk_type == 'Grass':
            return TurnedAway('status')
        if 'status' in move:
            status = move['status']
            if status == 'brn' and 'Fire' in target.attr:
                return TurnedAway('status')
            if status == 'par' and 'Electric' in target.attr:
                return TurnedAway('status')
            if status in ['psn', 'tox'] and ('Poison' in target.attr or 'Steel' in target.attr):
                if not (user is not target and user.ability
                        and hooks.ask(ABILITIES, 'bypass_status_immunity', user.ability, status)):
                    return TurnedAway('status')
        if hooks.ask(MOVES, 'turned_away_status', sk_name, sk_type, target):
            return TurnedAway('status')

    weather_block = hooks.ask_field('turned_away', env, ('weather',), move_type=sk_type, category=sk_ctg)
    if weather_block:
        return TurnedAway('weather', does=weather_block[0])

    if target.ability:
        absorption = hooks.ask(ABILITIES, 'absorb_move', target.ability, sk_type)
        if absorption is not None:
            does, stat, tells_first = absorption
            return TurnedAway('ability', target.ability, tells_first, does, stat)
        if hooks.ask(ABILITIES, 'turned_away', target.ability, user, target, sk_ctg):
            return TurnedAway('ability', target.ability)

    if sk_type == 'Ground' and sk_ctg != 'Status':
        if imm_ground(target, env):
            return TurnedAway('ground')

    if target.ability and hooks.ask(ABILITIES, 'block_by_move_flag', target.ability, sk_flag):
        return TurnedAway('ability', target.ability)

    if 'ohko' in move and target.ability and hooks.ask(ABILITIES, 'block_ohko', target.ability):
        return TurnedAway('ability', target.ability)

    if sk_ctg != 'Status' and not hooks.ask(MOVES, 'bypass_type_immunity', sk_name):
        type_buff = 1
        for attr in target.attr:
            if sk_type == 'Ground' and attr == 'Flying' and not imm_ground(target, env):
                continue
            fac = get_attr_fac(sk_type, attr)
            if hooks.ask_field('type_effectiveness', env, ('weather',), def_type=attr, fac=fac):
                fac = 1
            type_buff *= fac
        if type_buff == 0:
            if not (user.ability and hooks.ask(ABILITIES, 'bypass_type_immunity', user.ability, sk_type, target)):
                return TurnedAway('type')
        if target.ability and hooks.ask(ABILITIES, 'block_by_effectiveness', target.ability, type_buff):
            return TurnedAway('ability', target.ability)

    return None


def accuracy(user, target, move, env, last):
    """The chance that ``move`` of ``user`` has to hit ``target`` once it is not turned away: 0 to 1, or
    None when the move cannot miss.  With the weather (Thunder, Hurricane, Blizzard), the user's item and
    ability and the target's ability.  ``last``: the user moves second in the turn (Zoom Lens)."""
    acc = move['accuracy']
    acc_buff = 1

    # the weather (Thunder, Hurricane, Blizzard): asked of the rule layer
    for told in hooks.ask_field('accuracy', env, ('weather',), move_name=move['name']):
        acc = told

    if user.item:
        buff = hooks.ask(ITEMS, 'accuracy', user.item, acc_buff, last)
        if buff is not None:
            acc_buff = buff
    if target.item:
        buff = hooks.ask(ITEMS, 'accuracy_target', target.item, acc_buff)
        if buff is not None:
            acc_buff = buff
    if user.ability:
        buff = hooks.ask(ABILITIES, 'accuracy', user.ability, acc_buff, move)
        if buff is not None:
            acc_buff = buff
    if target.ability:
        buff = hooks.ask(ABILITIES, 'accuracy_target', target.ability, acc_buff, move)
        if buff is not None:
            acc_buff = buff
    if user.ability:
        buff = hooks.ask(ABILITIES, 'accuracy_late', user.ability, acc_buff, move)
        if buff is not None:
            acc_buff = buff

    if acc is True:
        return None
    return acc * user.Acc / target.Eva * acc_buff / 100


# who goes first


def quicker_of(first, second):
    """Which of the two is faster, 0 or 1; None when they are as fast (a coin decides, and the rules
    draw it).  Whoever compares the two asks ``calc_stat`` first: the Speed read here is the one it kept
    (a view of a Pokemon carries its own mirror of it; a fresh pivot of a simulated world has not been
    asked yet, and its comparer calc_stat's it before asking -- ``engine/mon.py``'s ``end_turn_prep``)."""
    if first.Spe > second.Spe:
        return 0
    if first.Spe < second.Spe:
        return 1
    return None


def priority(pkm, move):
    """The priority of ``move`` as ``pkm`` uses it: the move's own, and what its ability makes of it
    (Prankster, Triage, Gale Wings)."""
    prior = move['priority']
    if pkm.ability:
        prior += hooks.ask(ABILITIES, 'priority', pkm.ability, pkm, move) or 0
    return prior


def order_of(pkms, env, moves=(None, None), coin=None):
    """Which of the two Pokemon goes first in the turn, 0 or 1: by speed (Trick Room reverses it) and by
    the priority of their moves (``moves``: what they chose, as they handed it in; a switch adds none).
    As fast, a coin gives one of them the edge of the speed: ``coin`` says which (0 or 1), once the rules
    drew it.  Without ``coin`` the answer is None when the coin makes the difference, and who goes first
    whoever it favours otherwise."""
    quicker = quicker_of(pkms[0], pkms[1])
    if quicker is None and coin is None:
        either = (order_of(pkms, env, moves, 0), order_of(pkms, env, moves, 1))
        return either[0] if either[0] == either[1] else None
    prior = [0, 0]
    prior[quicker if quicker is not None else coin] += 0.1
    if hooks.ask_field('priority', env, ('pseudo',)):          # Trick Room: a handler answers that it is on
        prior = [-p for p in prior]
    for pkm_id, (pkm, move_set) in enumerate(zip(pkms, moves or (None, None))):
        if move_set is not None and move_set['type'] != ActionType.Switch:
            prior[pkm_id] += priority(pkm, move_set['item'])
    return int(prior[0] < prior[1])

# --- the shared query helpers (was lib/functions.py's type tables and stat helpers, stage 6b) ---


Attr_Mat = [[1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, ],
                     [1, 0.5, 2, 0.5, 1, 1, 1, 1, 1, 1, 2, 1, 1, 1, 2, 1, 0.5, 1, 1, ],
                     [1, 0.5, 0.5, 2, 1, 2, 1, 2, 1, 2, 0.5, 1, 1, 1, 1, 1, 0.5, 1, 1, ],
                     [1, 2, 0.5, 0.5, 1, 1, 0.5, 0.5, 1, 0.5, 2, 1, 1, 1, 2, 0.5, 0.5, 1, 1, ],
                     [1, 2, 1, 0.5, 0.5, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 2, 0.5, 1, 1, ],
                     [1, 0.5, 0.5, 2, 1, 0.5, 1, 1, 1, 0.5, 1, 1, 1, 1, 2, 2, 2, 1, 1, ],
                     [1, 1, 1, 2, 1, 1, 0.5, 1, 1, 0, 0.5, 0.5, 1, 1, 0.5, 1, 1, 2, 1, ],
                     [1, 1, 0.5, 2, 1, 1, 0.5, 1, 0.5, 0.5, 1, 0.5, 2, 2, 1, 0.5, 1, 0.5, 1, ],
                     [1, 1, 1, 1, 1, 2, 0.5, 0.5, 1, 2, 2, 0, 0.5, 2, 1, 0.5, 1, 0.5, 2, ],
                     [1, 0.5, 0.5, 1, 0.5, 2, 1, 1, 1, 0.5, 2, 1, 1, 1, 1, 1, 1, 2, 1, ],
                     [1, 1, 2, 1, 1, 2, 1, 2, 0.5, 0.5, 1, 1, 1, 1, 0.5, 2, 1, 1, 1, ],
                     [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 0.5, 1, 1, 1, 1, 0, ],
                     [1, 1, 1, 1, 1, 1, 2, 1, 2, 0.5, 1, 1, 0.5, 0, 1, 1, 1, 1, 1, ],
                     [1, 1, 1, 1, 1, 1, 1, 1, 0.5, 1, 1, 2, 2, 0.5, 1, 1, 1, 0.5, 1, ],
                     [1, 1, 2, 0.5, 2, 1, 2, 0.5, 1, 2, 2, 1, 1, 1, 1, 0, 1, 1, 1, ],
                     [1, 1, 1, 2, 0.5, 1, 1, 2, 2, 0.5, 0.5, 1, 1, 1, 1, 1, 1, 1, 1, ],
                     [1, 1, 1, 1, 1, 1, 1, 1, 1, 0.5, 1, 1, 1, 1, 1, 1, 2, 0, 1, ],
                     [1, 1, 0.5, 1, 1, 1, 0.5, 1, 2, 0.5, 1, 1, 1, 2, 1, 1, 2, 1, 1, ],
                     [1, 1, 1, 1, 1, 1, 1, 1, 1, 0.5, 0.5, 0, 1, 1, 1, 1, 1, 1, 1, ]]


Attr_dict = {'NoAttr': 0,
             "Water": 1, "Fire": 2, "Grass": 3, "Electric": 4, "Ice": 5, "Poison": 6, "Bug": 7, "Fighting": 8,
             "Steel": 9, "Rock": 10, "Ghost": 11, "Psychic": 12, "Dark": 13, "Ground": 14, "Flying": 15, "Dragon": 16,
             "Fairy": 17, "Normal": 18}


def calc_type_buff(move, target, env=None):
    sk_name, sk_type = move['name'], move['type']
    type_buff = 1
    for attr in target.attr:
        if target.vstatus['roost'] and attr == 'Flying':
            continue
        if sk_type == 'Ground' and attr == 'Flying' and env is not None and not imm_ground(target, env):
            continue
        fac = get_attr_fac(sk_type, attr)
        if env is not None and hooks.ask_field('type_effectiveness', env, ('weather',), def_type=attr, fac=fac):
            fac = 1
        type_buff *= fac

    adjusted = hooks.ask(hooks.MOVE_POINT_HOOKS, 'type_effectiveness', sk_name, type_buff, target, get_attr_fac)
    return type_buff if adjusted is None else adjusted


def get_attr_fac(atk_type, def_type):
    return Attr_Mat[Attr_dict[atk_type]][Attr_dict[def_type]]


def imm_poison(pkm):
    return 'Steel' in pkm.attr or 'Poison' in pkm.attr or bool(hooks.ask(hooks.ABILITY_HOOKS, 'poison_immunity', pkm.ability))


def imm_ground(pkm, env):
    """Whether ``pkm`` is off the ground as far as the rules ask: grounded by Ingrain or Gravity (asked
    of the rule layer); otherwise off the ground via Flying (unless Smack Down or Roost), Levitate, an
    Air Balloon, Magnet Rise, or Telekinesis.  Every caller asks only whether it is true."""
    if pkm.vstatus.get('ingrain') or hooks.ask_field('grounded', env, ('pseudo',)):
        return False
    return (not pkm.vstatus['smackdown'] and 'Flying' in pkm.attr and not pkm.vstatus['roost']
            or bool(hooks.ask(hooks.ABILITY_HOOKS, 'grounded', pkm.ability))
            or bool(pkm.item and hooks.ask(hooks.ITEM_HOOKS, 'grounded', pkm.item, pkm))
            or pkm.vstatus['magnetrise'] or pkm.vstatus['telekinesis'])


def get_ct(lv):
    return CRIT_RATE[min(max(lv, 0), len(CRIT_RATE) - 1)]


def calc_stat_lv(lv):
    return STAGE_MULT(lv)


def calc_acc_lv(lv):
    return ACC_STAGE_MULT(lv)


def gen_z_move(move, item=None):
    if item in exclusive_z_crystals:
        z_key = exclusive_z_crystals[item][2]
        z_move = copy.deepcopy(Moves[z_key])
        z_move['origin_name'] = move['name']
        z_move['accuracy'] = True
        z_move['is_z_move'] = True
        return z_move
    sk_ctg = move['category']
    if sk_ctg == 'Status':
        z_move = copy.deepcopy(move)
        z_move['is_z_move'] = True
    else:
        sk_type = move['type']
        sk_name = Z_MOVES[sk_type]
        power = move['basePower']
        if power <= 55:
            power = 100
        elif power <= 65:
            power = 120
        elif power <= 75:
            power = 140
        elif power <= 85:
            power = 160
        elif power <= 95:
            power = 175
        elif power == 100:
            power = 180
        elif power == 110:
            power = 185
        elif power <= 125:
            power = 190
        elif power == 130:
            power = 195
        else:
            power = 200

        override = Z_POWER_OVERRIDES.get(move['name'])
        if override is not None:
            power = override
        elif 'ohko' in move:
            power = 180

        z_move = {'name': sk_name, 'origin_name': move['name'], 'basePower': power, 'type': sk_type, 'accuracy': True,
                  'category': sk_ctg, 'priority': 0,
                  'flags': {}, 'target': 'common', 'is_z_move': True}
    return z_move

def gen_def_type(attr, exclude=(), *, rng):
    candidates = [t for t, mult in zip(Attr_dict, Attr_Mat[Attr_dict[attr]])
                  if t != 'NoAttr' and mult < 1 and t not in exclude]
    if not candidates:
        return None
    return rng.choice(candidates)
