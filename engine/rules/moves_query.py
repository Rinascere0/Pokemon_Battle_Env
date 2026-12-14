"""Pure query-side move handlers registered on multi-point move hooks (stage 5, batch 5g-2, closes 5g).

Read-only rules asked by ``engine/queries.py`` (``fixed_damage``, ``power``,
``attack_defense``, ``damage``, ``turned_away``) and ``lib/functions.py``
(``calc_type_buff``).  Never emits, draws randomness, or mutates battle state;
every Pokemon attribute read here is guarded by ``tests/test_views.py`` against
``lib.views.Seen.__slots__``.
"""
import math

from engine.hooks import move
from engine.rules.items import MEGA_STONES, MEMORIES, TYPE_PLATES


# ---- fixed_damage (engine/queries.py fixed_damage)

@move('fixed_damage', 'counter')
def counter_damage(user, target):
    return user.round_dmg['Physical'] * 2


@move('fixed_damage', 'mirrorcoat')
def mirror_coat_damage(user, target):
    return user.round_dmg['Special'] * 2


@move('fixed_damage', 'endeavor')
def endeavor_damage(user, target):
    return target.HP - user.HP


@move('fixed_damage', 'naturesmadness')
def natures_madness_damage(user, target):
    return max(target.HP // 2, 1)


@move('fixed_damage', 'guardianofalola')
def guardian_of_alola_damage(user, target):
    return max(target.HP * 3 // 4, 1)


# ---- power (engine/queries.py power)

@move('power', 'knockoff')
def knock_off_power(user, target, base, last):
    if (target.item and target.item not in MEGA_STONES
            and not (target.name == 'Arceus' and target.item in TYPE_PLATES)
            and not (target.name == 'Silvally' and target.item in MEMORIES)
            and 'ium Z' not in target.item
            and not target.vstatus['substitute']):
        return base * 1.5
    return base


@move('power', 'storedpower')
def stored_power_power(user, target, base, last):
    power = base
    for raised in user.stat_lv.values():
        if raised > 0:
            power += raised * 20
    return power


@move('power', 'avalanche')
def avalanche_power(user, target, base, last):
    return base * 2 if (user.round_dmg['Physical'] or user.round_dmg['Special']) else base


@move('power', 'revenge')
@move('power', 'payback')
def revenge_payback_power(user, target, base, last):
    return base * 2 if (last and target.used_move) else base


@move('power', 'earthquake')
def earthquake_dig_power(user, target, base, last):
    return base * 2 if target.off_field == 'Dig' else base


@move('power', 'pursuit')
def pursuit_switch_power(user, target, base, last):
    return base * 2 if target.to_switch else base


@move('power', 'return')
def return_power(user, target, base, last):
    return 102


@move('power', 'watershuriken')
def water_shuriken_power(user, target, base, last):
    return 20 if user.name == 'Greninja-Ash' else base


@move('power', 'acrobatics')
def acrobatics_power(user, target, base, last):
    return base * 2 if user.item is None else base


@move('power', 'lowkick')
@move('power', 'grassknot')
def target_weight_power(user, target, base, last):
    w = target.weight
    if w < 10:
        return 20
    if w < 25:
        return 40
    if w < 50:
        return 60
    if w < 100:
        return 80
    if w < 200:
        return 100
    return 120


@move('power', 'heavyslam')
@move('power', 'heatcrash')
def weight_ratio_power(user, target, base, last):
    # pending issue 3 fixed (R0 half): *-Gmax forms carry weight 0 in the dex (the data itself is
    # the R7 fix); an unknown weight weighs as much as the user's, the lowest power tier
    ratio = user.weight / target.weight if target.weight > 0 else 1.0
    if ratio < 2:
        return 40
    if ratio < 3:
        return 60
    if ratio < 4:
        return 80
    if ratio < 5:
        return 100
    return 120


@move('power', 'electroball')
def electro_ball_power(user, target, base, last):
    ratio = user.Spe / target.Spe
    if ratio < 1:
        return 40
    if ratio < 2:
        return 60
    if ratio < 3:
        return 80
    if ratio < 4:
        return 120
    return 150


@move('power', 'gyroball')
def gyro_ball_power(user, target, base, last):
    return min(150, int(25 * target.Spe / user.Spe))


# ---- attack_defense (engine/queries.py attack_defense)

@move('attack_defense', 'foulplay')
def foul_play_attack(user, target, atk, defense):
    return target.Atk, defense


# ---- damage_modifier and ignore_burn_damage_penalty (engine/queries.py damage)

@move('damage_modifier', 'rollout')
@move('damage_modifier', 'iceball')
def rollout_damage_modifier(other_buff, user):
    return other_buff * math.pow(2, user.lock_round - 1)


@move('damage_modifier', 'triplekick')
@move('damage_modifier', 'tripleaxel')
def triple_hit_damage_modifier(other_buff, user):
    return other_buff * math.pow(2, user.multi_count)


@move('damage_modifier', 'facade')
def facade_damage_modifier(other_buff, user):
    return other_buff * 2 if user.status is not None else other_buff


@move('ignore_burn_damage_penalty', 'facade')
def facade_ignores_burn():
    return True


# ---- reaches_off_field and turned_away_status (engine/queries.py turned_away)

@move('reaches_off_field', 'earthquake')
def earthquake_reaches_dig(target):
    return target.off_field == 'Dig'


@move('reaches_off_field', 'thunder')
def thunder_reaches_sky(target):
    return target.off_field in ('Bounce', 'Fly')


@move('turned_away_status', 'thunderwave')
def thunder_wave_immunity(sk_type, target):
    return sk_type == 'Normal' and 'Ghost' in target.attr or sk_type == 'Electric' and 'Ground' in target.attr


# ---- type_effectiveness (lib/functions.py calc_type_buff)

@move('type_effectiveness', 'flyingpress')
def flying_press_type_buff(type_buff, target, get_attr_fac):
    for attr in target.attr:
        type_buff *= get_attr_fac('Flying', attr)
    return type_buff


@move('type_effectiveness', 'freezedry')
def freeze_dry_type_buff(type_buff, target, get_attr_fac):
    if 'Water' in target.attr:
        type_buff *= 4
    return type_buff


# ---- targets_self (Utils.resolve_move)

@move('targets_self', 'curse')
def curse_targets_self(user):
    return 'Ghost' not in user.attr
