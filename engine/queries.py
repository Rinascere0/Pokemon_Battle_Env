"""What the rules ask of a battle: the stats a Pokemon has, what a move would do, whether it can reach its
target, who goes first.

Every function here reads the battle and answers.  It changes nothing, draws no random number and tells no
log (stage 2h of the refactor), so a decision may ask as often as it likes, of the battle itself.  What is
asked is the battle as it stands: the ability and the item that a Pokemon's rules consult are the ones its
last ``calc_stat`` left in force (``ability_in_force`` and ``item_in_force`` say which they are).

The rules that act keep what they do to the battle to themselves.  ``main.utils.Utils.calc_dmg`` asks
``damage`` and then tells the log, draws the critical hit and the roll, and spends what the hit spends;
``Utils.check_useful`` asks ``always_hits``, ``turned_away`` and ``accuracy`` and does what the target's
ability does about a move it turns away; ``Utils.check_prior`` asks ``quicker_of`` and ``order_of`` and
draws the coin of every tie, as it always did;
``main.pokemon.Pokemon.calc_stat`` asks the stats and keeps them.  Before this batch each of those held
the whole of its rule.  ``tests/test_engine_queries.py`` keeps the way each was written, and makes sure
that the way it was and the way it is give the same answer, on two copies of one battle.

Nothing here imports ``main``, and nothing here tells or draws: the module has the tables and the small
helpers of ``lib/``, and asks ``engine.hooks`` for what a state of the field does (stage 5, batch 5b: the rules
that read the weather, the terrain, a pseudo-weather or a wall are handlers of the rule layer).
"""
import math

from lib.const import ActionType, attr_berry, ct_move, mega_stones, memories, plates, Weather
from lib.functions import calc_stat_lv, calc_type_buff, get_attr_fac, get_ct, imm_ground
from engine import hooks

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

# the abilities that turn a move of a type away, by the type of the move, in the order the rules ask
TURNED_AWAY_BY = {
    'Water': ('Water Absorb', 'Dry Skin', 'Storm Drain'),
    'Fire': ('Flash Fire',),
    'Electric': ('Lightning Rod', 'Motor Drive', 'Volt Absorb'),
    'Grass': ('Sap Sipper',),
}
# what each of those abilities does about it, and whether it is told before it does it
WHAT_IT_DOES = {
    'Water Absorb': ('heal', None, True),
    'Dry Skin': ('heal', None, False),
    'Storm Drain': ('boost', 'spa', True),
    'Flash Fire': ('flash_fire', None, True),
    'Lightning Rod': ('boost', 'spa', True),
    'Motor Drive': ('boost', 'spe', True),
    'Volt Absorb': ('heal', None, True),
    'Sap Sipper': ('boost', 'atk', True),
    'Bulletproof': (None, None, True),
    'Soundproof': (None, None, True),
    'Wonder Guard': (None, None, True),
}


# the stats of a Pokemon


def ability_in_force(pkm, moldbreak=False):
    """The ability the rules consult for ``pkm``: its current one, or none while the damaging move of a
    Mold Breaker user is resolved (``moldbreak``) and the ability is one Mold Breaker sees through."""
    if moldbreak and pkm.current_ability in MOLD_BREAKER_SEES_THROUGH:
        return None
    return pkm.current_ability


def item_in_force(pkm, env, target=None):
    """The item the rules consult for ``pkm``: none under Magic Room, with Klutz or Embargo, and a berry
    under Unnerve (its own, or its foe ``target``'s).  Whether it holds a berry is read off the item that
    was in force until now, as the rule always did (pending issue 108: so it is in force every other
    time the stats are worked out)."""
    if hooks.ask_field('item_in_force', env, ('pseudo',)) or pkm.ability == 'Klutz' or \
            pkm.vstatus['embargo'] or pkm.item and \
            'Berry' in pkm.item and (pkm.ability == 'Unnerve' or target and target.ability == 'Unnerve'):
        return None
    return pkm.base_item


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
    Eva = calc_stat_lv(Eva_lv) if Eva_lv else 1.0
    Acc = calc_stat_lv(Acc_lv) if Acc_lv else 1.0

    # ability
    if ability:
        if ability == 'Defeatist' and pkm.HP / pkm.maxHP <= 1 / 2:
            Atk *= 0.5
            Satk *= 0.5
        if ability in ('Huge Power', 'Pure Power'):
            Atk *= 2
        if ability == 'Guts' and pkm.status:
            Atk *= 1.5
        if ability == 'Marvel Scale' and pkm.status:
            Def *= 1.5
        if ability == 'Quick Feet' and pkm.status:
            Spe *= 1.5
        if ability == 'Tangled Feet' and pkm.vstatus['confusion']:
            Eva *= 2
    # the weather: what it does to a Pokemon's stats is asked of the rule layer
    values = [Atk, Def, Satk, Sdef, Spe, Eva, Acc]
    hooks.ask_field('stats', env, ('weather',), ability, values)      # what the point gives, positionally: asked most
    Atk, Def, Satk, Sdef, Spe, Eva, Acc = values
    if pkm.unburden:
        Spe *= 2

    # item
    if item:
        if item == 'Choice Band':
            Atk *= 1.5
        if item == 'Choice Specs':
            Satk *= 1.5
        if item == 'Choice Scarf':
            Spe *= 1.5
        if item == 'Assault Vest':
            Sdef *= 1.5
        if item == 'Eviolite' and pkm.can_evo:
            Def *= 1.5
            Sdef *= 1.5

    # status
    if pkm.status == 'par' and ability != 'Quick Feet':
        Spe *= 0.5

    # Wonder Room is asked where its rule was written, after the status: one ask for it and the weather would
    # move its swap before the multipliers of the items
    values = [Atk, Def, Satk, Sdef, Spe, Eva, Acc]
    hooks.ask_field('stats', env, ('pseudo',), ability, values)
    Atk, Def, Satk, Sdef, Spe, Eva, Acc = values

    return int(Atk), int(Def), int(Satk), int(Sdef), int(Spe), Eva, Acc


def weight_of(pkm, ability):
    """What ``pkm`` weighs in this battle: twice with Heavy Metal, half with Light Metal."""
    weight = pkm.base_weight
    if ability == 'Heavy Metal':
        weight *= 2
    if ability == 'Light Metal':
        weight /= 2
    return weight


def stats(pkm, env, target=None, raw=False, moldbreak=False):
    """All ``calc_stat`` works out for ``pkm``, as values and without keeping them: the ability and the item
    in force, the seven stats and the weight."""
    ability = ability_in_force(pkm, moldbreak)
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
                 'crit', 'spends')

    def __init__(self, fixed=None, power=0, attack=0, defense=0, before=0.0, stab=1.0, type_buff=1.0,
                 other=1.0, crit_rate=0.0, crit=1.5, spends=()):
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

    def roll(self, crit, rnd):
        """The damage of one hit: with the critical multiplier ``crit`` (1, or ``self.crit``) and the roll
        ``rnd`` of 0.85 to 1."""
        if self.fixed is not None:
            return self.fixed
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
    sk_name = move['name']
    if sk_name == 'Counter':
        return user.round_dmg['Physical'] * 2
    if sk_name == 'Mirror Coat':
        return user.round_dmg['Special'] * 2
    if 'damage' in move:
        if move['damage'] == 'level':
            return user.lv
        return int(move['damage'])
    if sk_name == 'Endeavor':
        return target.HP - user.HP
    if sk_name == 'Nature\'s Madness':
        return max(target.HP // 2, 1)
    if sk_name == 'Guardian of Alola':
        return max(target.HP * 3 // 4, 1)
    if 'ohko' in move:
        return target.HP
    return None


def power(user, target, move, last):
    """The power ``move`` is used with: its own, and what the move makes of the battle (what the user
    holds, what it took this turn, whether the target is about to leave or is off the field, how much the
    two of them weigh and how fast they are)."""
    sk_name = move['name']
    power = move['basePower']
    if sk_name == 'Knock Off':
        if target.item and target.item not in mega_stones and not (
                target.name == 'Arceus' and target.item in plates) and not (
                target.name == 'Silvally' and target.item in memories) and 'ium Z' not in target.item and not \
                target.vstatus['substitute']:
            power *= 1.5
    if sk_name == 'Stored Power':
        for key, raised in user.stat_lv.items():
            if raised > 0:
                power += raised * 20
    if sk_name == 'Avalanche' and (user.round_dmg['Physical'] or user.round_dmg['Special']):
        power *= 2
    if sk_name in ['Revenge', 'Payback'] and last and target.used_move:
        power *= 2
    if sk_name == 'Earthquake' and target.off_field == 'Dig':
        power *= 2
    if sk_name == 'Pursuit' and target.to_switch:
        power *= 2
    if sk_name == 'Return':
        power = 102
    if sk_name == 'Water Shuriken' and user.name == 'Greninja-Ash':
        power = 20
    if sk_name == 'Acrobatics' and user.item is None:
        power *= 2
    if sk_name in ['Low Kick', 'Grass Knot']:
        if target.weight < 10:
            power = 20
        elif 10 <= target.weight < 25:
            power = 40
        elif 25 <= target.weight < 50:
            power = 60
        elif 50 <= target.weight < 100:
            power = 80
        elif 100 <= target.weight < 200:
            power = 100
        else:
            power = 120
    if sk_name in ['Heavy Slam', 'Heat Crash']:
        ratio = user.weight / target.weight
        if ratio < 2:
            power = 40
        elif ratio < 3:
            power = 60
        elif ratio < 4:
            power = 80
        elif ratio < 5:
            power = 100
        else:
            power = 120
    if sk_name == 'Electro Ball':
        ratio = user.Spe / target.Spe
        if ratio < 1:
            power = 40
        elif ratio < 2:
            power = 60
        elif ratio < 3:
            power = 80
        elif ratio < 4:
            power = 120
        else:
            power = 150
    if sk_name == 'Gyro Ball':
        power = min(150, int(25 * target.Spe / user.Spe))
    return power


def crit_chance(user, target, move):
    """The chance that ``move`` hits home (``user``'s stages of a critical hit, the move, its item and its
    ability; always with Merciless against a poisoned target) and the multiplier of a critical hit."""
    ct_lv = 0
    if move['name'] in ct_move:
        ct_lv += 1
    if user.vstatus['focusenergy'] != 0:
        ct_lv += 2
    if user.item in ['Scope Lens', 'Razor Claw']:
        ct_lv += 1
    if user.ability == 'Super Luck':
        ct_lv += 1
    ct_lv += user.stat_lv['ct']
    ct_rate = get_ct(ct_lv)
    if user.ability == 'Merciless' and target.status in ['psn', 'tox']:
        ct_rate = 1
    if user.ability == 'Sniper':
        return ct_rate, 9 / 4
    return ct_rate, 1.5


def attack_defense(user, target, move):
    """What the damage of ``move`` is computed from: the attack of ``user`` and the defense of ``target``,
    physical or special; Psycho Burn and Secret Sword defend physically (``defensiveCategory``); Foul Play
    attacks with the target's attack."""
    ctg = move['category']
    if ctg == 'Physical':
        Atk = user.Atk
        Def = target.Def
    else:
        Atk = user.Satk
        Def = target.Sdef
    if 'defensiveCategory' in move:
        if move['defensiveCategory'] == 'Physical':
            Def = target.Def
    if move['name'] == 'Foul Play':
        Atk = target.Atk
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

    type_buff = calc_type_buff(move, target)

    ct_rate, ct = crit_chance(user, target, move)

    Atk, Def = attack_defense(user, target, move)
    lv = user.lv
    dmg = (2 * lv + 10) / 250 * Atk / Def * power_of_move + 2

    # the move's type is the user's
    stab_buff = 1
    if sk_type in user.attr:
        if user.ability == 'Adaptability':
            stab_buff = 2
        else:
            stab_buff = 1.5

    other_buff = 1

    if sk_name in ['Rollout', 'Ice Ball']:
        other_buff *= math.pow(2, user.lock_round - 1)

    if sk_name in ['Triple Kick', 'Triple Axel']:
        other_buff *= math.pow(2, user.multi_count)

    # status
    if user.status is 'brn' and user.ability != 'Guts' and sk_name != 'Facade' and ctg == 'Physical':
        other_buff *= 0.5
    if sk_name == 'Facade' and (user.status is not None):
        other_buff *= 2

    # ability
    if user.ability == 'Sheer Force':
        effects = None
        if 'secondary' in move:
            effects = move['secondary']
        elif 'secondaries' in move:
            effects = move['secondaries']
        if effects:
            other_buff *= 1.3
    if user.ability == 'Flare Boost' and user.status is 'brn' and ctg == 'Special':
        other_buff *= 1.5
    if user.ability == 'Toxic Boost' and (user.poison or user.toxic) and ctg == 'Physical':
        other_buff *= 1.5
    if user.ability == 'Flash Fire' and user.flash_fire and sk_type == 'Fire':
        other_buff *= 1.5
    if user.ability == 'Mega Launcher':
        if 'pulse' in flag:
            other_buff *= 1.5
    if user.ability == 'Analytic' and last:
        other_buff *= 1.3
    if user.ability == 'Blaze' and user.HP <= user.maxHP / 3 and sk_type == 'Fire':
        other_buff *= 1.5
    if user.ability == 'Overgrow' and user.HP <= user.maxHP / 3 and sk_type == 'Grass':
        other_buff *= 1.5
    if user.ability == 'Torrent' and user.HP <= user.maxHP / 3 and sk_type == 'Water':
        other_buff *= 1.5
    if user.ability == 'Swarm' and user.HP <= user.maxHP / 3 and sk_type == 'Bug':
        other_buff *= 1.5
    if 'Dark Aura' in [user.ability, target.ability] and sk_type == 'Dark':
        other_buff *= 1.3
    if 'Fairy Aura' in [user.ability, target.ability] and sk_type == 'Fairy':
        other_buff *= 1.3
    if user.ability == 'Iron Fist' and 'Punch' in sk_name and sk_name != 'Sucker Punch':
        other_buff *= 1.2
    if user.ability == 'Neuroforce' and type_buff > 1:
        other_buff *= 1.25
    if user.ability == 'Reckless' and 'recoil' in flag:
        other_buff *= 1.2
    if user.ability == 'Rivalry' and user.gender in ['M', 'F'] and target.gender in ['M', 'F']:
        if user.gender == target.gender:
            other_buff *= 1.25
        else:
            other_buff *= 0.75
    if user.ability == 'Sand Force' and env.weather == Weather.Sandstorm:
        if sk_type in ['Rock', 'Steel', 'Ground']:
            other_buff *= 1.3
    if user.ability == 'Strong Jaw' and 'bite' in flag:
        other_buff *= 1.5
    if user.ability == 'Technician' and power_of_move <= 60:
        other_buff *= 1.5
    if user.ability == 'Tinted Lens' and type_buff < 1:
        other_buff *= 2
    if user.ability == 'Tough Claws' and 'contact' in flag:
        other_buff *= 1.3
    if user.ability == 'Water Bubble' and sk_type == 'Water':
        other_buff *= 2

    # item
    if ctg == 'Physical' and item_of_user == 'Muscle Band':
        other_buff *= 1.1
    if ctg == 'Special' and item_of_user == 'Wise Glasses':
        other_buff *= 1.1
    if item_of_user == 'Expert Belt' and type_buff > 1:
        other_buff *= 1.2
    if item_of_user == 'Life Orb':
        other_buff *= 1.3
    if item_of_user == 'Normal Gem' and sk_type == 'Normal':
        spends.append((user, item_of_user))       # the hit uses the gem up; the rules after this see none
        item_of_user = None
        other_buff *= 1.3
    if item_of_user == 'Metronome':
        other_buff *= 1 + 0.1 * user.metronome
    if sk_type == 'Fire' and item_of_user in ['Flame Plate', 'Charcoal']:
        other_buff *= 1.2
    if sk_type == 'Grass' and item_of_user in ['Meadow Plate', 'Miracle Seed', 'Rose Incense']:
        other_buff *= 1.2
    if sk_type == 'Water' and item_of_user in ['Splash Plate', 'Mystic Water', 'Sea Incense', 'Wave Incense']:
        other_buff *= 1.2
    if sk_type == 'Ground' and item_of_user in ['Earth Plate', 'Soft Sand']:
        other_buff *= 1.2
    if sk_type == 'Bug' and item_of_user in ['Insect Plate', 'Silver Powder']:
        other_buff *= 1.2
    if sk_type == 'Ice' and item_of_user in ['Icicle Plate', 'Never-Melt Ice']:
        other_buff *= 1.2
    if sk_type == 'Steel' and item_of_user in ['Iron Plate', 'Metal Coat']:
        other_buff *= 1.2
    if sk_type == 'Fighting' and item_of_user in ['Fist Plate', 'Black Belt']:
        other_buff *= 1.2
    if sk_type == 'Psychic' and item_of_user in ['Mind Plate', 'Twisted Spoon', 'Odd Incense']:
        other_buff *= 1.2
    if sk_type == 'Flying' and item_of_user in ['Sky Plate', 'Sharp Beak']:
        other_buff *= 1.2
    if sk_type == 'Dark' and item_of_user in ['Dread Plate', 'Black Glasses']:
        other_buff *= 1.2
    if sk_type == 'Ghost' and item_of_user in ['Spooky Plate', 'Spell Tag']:
        other_buff *= 1.2
    if sk_type == 'Rock' and item_of_user in ['Stone Plate', 'Hard Stone', 'Rock Incense']:
        other_buff *= 1.2
    if sk_type == 'Electric' and item_of_user in ['Zap Plate', 'Magnet']:
        other_buff *= 1.2
    if sk_type == 'Poison' and item_of_user in ['Toxic Plate', 'Poison Barb']:
        other_buff *= 1.2
    if sk_type == 'Fairy' and item_of_user == 'Pixie Plate':
        other_buff *= 1.2
    if sk_type == 'Dragon' and item_of_user in ['Draco Plate', 'Dragon Fang']:
        other_buff *= 1.2
    if sk_type == 'Normal' and item_of_user == 'Silk Scarf':
        other_buff *= 1.2

    # the target's berry
    if item_of_target in attr_berry and sk_type == attr_berry[item_of_target] and type_buff > 1:
        spends.append((target, item_of_target))
        item_of_target = None
        other_buff *= 0.5
    if item_of_target == 'Chilan Berry' and sk_type == 'Normal':
        spends.append((target, item_of_target))
        item_of_target = None
        other_buff *= 0.5

    # the field: asked of the rule layer in the order the rules were written in -- the terrain, the weather, the
    # pseudo-weathers; whether the user and the target are on the ground is worked out only when a terrain asks
    def grounded(pkm):
        return not imm_ground(pkm, env)

    for factor in hooks.ask_field('power_and_damage', env, move_type=sk_type, category=ctg, user=user,
                                  target=target, grounded=grounded):
        other_buff *= factor

    # the target
    if target.ability == 'Fluffy':
        if sk_type == 'Fire':
            other_buff *= 2
        if 'contact' in flag:
            other_buff *= 0.5
    if target.ability == 'Thick Fat':
        if sk_type in ['Ice', 'Fire']:
            other_buff *= 0.5
    if target.ability == 'Water Bubble' and sk_type == 'Fire':
        other_buff *= 0.5
    if target.ability == 'Dry Skin':
        if sk_type == 'Fire':
            other_buff *= 1.25
    if target.ability == 'Heatproof':
        if sk_type == 'Fire':
            other_buff *= 0.5
    if target.ability in ['Prism Armor', 'Filter', 'Solid Rock'] and type_buff > 1:
        other_buff *= 0.75
    if target.ability in ['Shadow Shield', 'Multiscale'] and target.maxHP == target.HP:
        other_buff *= 0.5

    # the walls of the side that is hit: asked of the rule layer (a move that passes them asks nothing)
    if user.ability != 'Infiltrator' and sk_name != 'ConfusionHit':
        for factor in hooks.ask_side('power_and_damage', env, target, move_type=sk_type, category=ctg,
                                     user=user, target=target, grounded=grounded):
            other_buff *= factor

    if target.vstatus['protect'] and 'is_z_move' in move:
        other_buff *= 0.25

    return Damage(power=power_of_move, attack=Atk, defense=Def, before=dmg, stab=stab_buff, type_buff=type_buff,
                  other=other_buff, crit_rate=ct_rate, crit=ct, spends=tuple(spends))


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
    return 'No Guard' in [user.ability, target.ability] or bool(target.vstatus['lockon'])


def turned_away(user, target, move, env, always_hit=False):
    """Why ``move`` of ``user`` cannot reach ``target`` as things are: a ``TurnedAway``, or None when
    nothing turns it away (whether it then hits is ``accuracy``).  ``always_hit``: ``always_hits`` says so;
    then the target is reached even off the field.  The reasons come in the order the rules ask."""
    sk_type = move['type']
    sk_name = move['name']
    sk_ctg = move['category']
    sk_flag = move['flags']

    if target.off_field and not always_hit:
        reaches_off_field = (target.off_field == 'Dig' and sk_name == 'Earthquake' or
                             target.off_field in ['Bounce', 'Fly'] and sk_name == 'Thunder')
        if not reaches_off_field:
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
                return TurnedAway('status')
        if sk_name == 'Thunder Wave':
            if sk_type == 'Normal' and 'Ghost' in target.attr or sk_type == 'Electric' and 'Ground' in target.attr:
                return TurnedAway('status')

    for ability in TURNED_AWAY_BY.get(sk_type, ()):
        if target.ability == ability:
            does, stat, tells_first = WHAT_IT_DOES[ability]
            return TurnedAway('ability', ability, tells_first, does, stat)

    if sk_type == 'Ground' and sk_ctg != 'Status':
        if imm_ground(target, env):
            return TurnedAway('ground')

    if target.ability == 'Bulletproof' and 'bullet' in sk_flag:
        return TurnedAway('ability', 'Bulletproof')
    if target.ability == 'Soundproof' and 'sound' in sk_flag:
        return TurnedAway('ability', 'Soundproof')

    if sk_ctg != 'Status':
        type_buff = 1
        for attr in target.attr:
            if sk_type == 'Ground' and attr == 'Flying' and not imm_ground(target, env):
                continue
            type_buff *= get_attr_fac(sk_type, attr)
        if type_buff == 0:
            if not (user.ability == 'Scrappy' and sk_type == 'Normal' and 'Ghost' in target.attr):
                return TurnedAway('type')
        if target.ability == 'Wonder Guard' and type_buff <= 1:
            return TurnedAway('ability', 'Wonder Guard')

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

    if user.item == 'Wide Lens':
        acc_buff *= 1.1
    if user.item == 'Zoom Lens' and last:
        acc_buff *= 1.2
    if user.ability == 'Victory Star':
        acc_buff *= 1.1
    if user.ability == 'Compound Eyes':
        acc_buff *= 1.3
    if target.ability == 'Wonder Skin' and move['category'] == 'Status':
        acc_buff *= 0.5
    if user.ability == 'Hustle' and move['category'] == 'Physical':
        acc_buff *= 0.8

    if acc is True:
        return None
    return acc * user.Acc / target.Eva * acc_buff / 100


# who goes first


def quicker_of(first, second):
    """Which of the two is faster, 0 or 1; None when they are as fast (a coin decides, and the rules
    draw it)."""
    if first.Spe > second.Spe:
        return 0
    if first.Spe < second.Spe:
        return 1
    return None


def priority(pkm, move):
    """The priority of ``move`` as ``pkm`` uses it: the move's own, and what its ability makes of it
    (Prankster, Triage, Gale Wings)."""
    prior = move['priority']
    if pkm.ability == 'Prankster' and move['category'] == 'Status':
        prior += 1
    if pkm.ability == 'Triage' and 'heal' in move['flags']:
        prior += 3
    if pkm.ability == 'Gale Wings' and move['type'] == 'Flying' and pkm.HP == pkm.maxHP:
        prior += 1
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
