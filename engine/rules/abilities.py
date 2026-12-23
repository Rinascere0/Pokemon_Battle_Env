"""Ability handlers for the end of the turn and for switching out."""

from engine.events import emit
from engine.hooks import ability

from engine.ids import logType



@ability('before_residual', 'poisonheal')
def poison_heal(log, pkm, env, players, heal, **given):
    if pkm.status in ('tox', 'psn') and pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        heal(log, pkm, env, players, perc=1 / 8)


@ability('poison_damage', 'poisonheal')
@ability('poison_damage', 'magicguard')
def skip_poison_damage():
    return True


@ability('end_of_turn', 'shedskin')
def shed_skin(log, pkm, env, players, cure_status, toss, **given):
    if toss(0, 1) < 1 / 3:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        cure_status(log, pkm, env, players)


@ability('weather_at_end_of_turn', 'solarpower')
def solar_power(log, pkm, env, players, damage, **given):
    if env.weather in ('sunnyday', 'desolateland') and pkm.alive:
        emit(log, actor=pkm, event='solarpower', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)


@ability('weather_at_end_of_turn', 'dryskin')
def dry_skin(log, pkm, env, players, damage, heal, **given):
    if env.weather in ('sunnyday', 'desolateland') and pkm.alive:
        emit(log, actor=pkm, event='dryskin', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)
    elif env.weather in ('RainDance', 'primordialsea') and pkm.alive:
        emit(log, actor=pkm, event='dryskin', players=players)
        heal(log, pkm, env, players, 0, 1 / 8)


@ability('weather_at_end_of_turn', 'raindish')
def rain_dish(log, pkm, env, players, heal, **given):
    if env.weather in ('RainDance', 'primordialsea') and pkm.alive:
        emit(log, actor=pkm, event='Rain Dish', players=players)
        heal(log, pkm, env, players, 0, 1 / 16)


@ability('weather_at_end_of_turn', 'hydration')
def hydration(log, pkm, env, players, cure_status, **given):
    if env.weather in ('RainDance', 'primordialsea') and pkm.alive and pkm.status:
        emit(log, actor=pkm, event='Hydration', type=logType.ability, players=players)
        cure_status(log, pkm, env, players)


@ability('weather_at_end_of_turn', 'icebody')
def ice_body(log, pkm, env, players, heal, **given):
    if env.weather == 'hail' and pkm.alive:
        emit(log, actor=pkm, event='Ice Body', players=players)
        heal(log, pkm, env, players, 0, 1 / 16)


@ability('weather_at_end_of_turn', 'overcoat')
def overcoat(log, pkm, env, players, **given):
    return env.weather in ('hail', 'Sandstorm')


@ability('weather_at_end_of_turn', 'sandforce')
def sand_force_immunity(log, pkm, env, players, **given):
    return env.weather == 'Sandstorm'


@ability('boost_at_end_of_turn', 'speedboost')
def speed_boost(log, pkm, env, players, boost, **given):
    # issue 174 fixed: no src (it passed this ability's name, and a substitute then "blocked"
    # it, announcing the string as a seat and raising); a substitute keeps off what someone
    # ELSE caused, and ``boost`` already takes a src of None as self-caused
    boost(log, pkm, env, players, 'spe', 1)


@ability('boost_at_end_of_turn', 'moody')
def moody(log, pkm, env, players, boost, sample, **given):
    inc, dec = sample(['atk', 'def', 'spa', 'spd', 'spe'])
    emit(log, actor=pkm, event='moody', type=logType.ability, players=players)
    boost(log, pkm, env, players, inc, 2)
    boost(log, pkm, env, players, dec, -1)


@ability('end_of_turn', 'harvest')
def harvest(log, pkm, env, players, lose_item, draw, **given):
    # issue 23 fixed: the used item's name is ``used_item`` (it tested a method and raised)
    if pkm.used_item and 'Berry' in pkm.used_item and (env.weather in ('sunnyday', 'desolateland') or draw(0, 1) == 0):
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        lose_item(log, pkm, env, players, pkm.used_item)
        pkm.used_item = None


@ability('end_of_turn', 'baddreams')
def bad_dreams(log, pkm, env, players, target, damage, **given):
    if target and target.alive and target.status == 'slp':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        emit(log, actor=target, event='+baddreams', players=players)
        damage(log, target, env, players, perc=1 / 8)


@ability('before_switch_out', 'airlock')
@ability('before_switch_out', 'cloudnine')
def lift_weather_suppression(log, pkm, env, players):
    env.set_air_lock(-1)


def _clear_primal_weather(weather):
    def clear(log, pkm, env, players):
        env.clear_primal_weather(weather, players, log, leaving=pkm)
    return clear


for _key, _weather in (('desolateland', 'desolateland'), ('primordialsea', 'primordialsea'),
                       ('deltastream', 'deltastream')):
    ability('before_switch_out', _key)(_clear_primal_weather(_weather))


@ability('before_switch_out', 'neutralizinggas')
def lift_neutralizing_gas(log, pkm, env, players):
    env.set_neutralizing_gas(-1, players, log, leaving=pkm)


@ability('switch_out', 'naturalcure')
def natural_cure(log, pkm, env, players, cure_status, **given):
    if pkm.status:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        cure_status(log, pkm, env, players)


@ability('switch_out', 'regenerator')
def regenerator(log, pkm, env, players, heal, **given):
    if pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        heal(log, pkm, env, players, perc=1 / 3)


@ability('before_damage', 'magicguard')
def magic_guard(user):
    return not user


@ability('damage', 'heatproof')
def heatproof(value):
    return value * 0.5


@ability('bypass_substitute', 'infiltrator')
@ability('berry_threshold', 'gluttony')
def grants_exception():
    return True


@ability('block_hit', 'disguise')
def disguise(log, pkm, players):
    if pkm.name != 'Mimikyu':
        return False
    emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
    emit(log, actor=pkm, event='+disguise', players=players)
    pkm.name = 'Mimikyu-Busted'
    return True


@ability('after_dealing_damage', 'battlebond')
def battle_bond(log, user, env, players, bond_evolve, **given):
    bond_evolve(log, user, env, players)


@ability('after_dealing_damage', 'moxie')
def moxie(log, user, env, players, boost, **given):
    emit(log, actor=user, event='Moxie', type=logType.ability, players=players)
    boost(log, user, env, players, 'atk', 1)


@ability('after_dealing_damage', 'beastboost')
def beast_boost(log, user, env, players, boost, **given):
    max_stat, max_value = 'atk', 0
    for stat, value in user.base_stats.items():
        if stat != 'hp' and value > max_value:
            max_stat, max_value = stat, value
    emit(log, actor=user, event='Beast Boost', type=logType.ability, players=players)
    boost(log, user, env, players, max_stat, 1)


@ability('after_opponent_faints', 'soulheart')
def soul_heart(log, pkm, env, players, boost):
    emit(log, actor=pkm, event='Soul Heart', type=logType.ability, players=players)
    boost(log, pkm, env, players, 'spa', 1)


@ability('after_damage', 'illusion')
def break_illusion(log, pkm, env, players, user=None, **given):
    # issue 26 fixed: only direct damage from a move breaks the illusion (poison, weather,
    # recoil and Rocky Helmet damage come with no attacker: they keep the disguise)
    if user is None:
        return
    emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
    pkm.name = pkm.base_name
    emit(log, actor=pkm, event='+illusion', players=players)


@ability('after_damage', 'colorchange')
def color_change(log, pkm, env, players, user, attr, change_type, **given):
    if user and attr and attr != 'NoAttr' and attr not in pkm.attr:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        change_type(log, pkm, env, players, attr)


@ability('after_damage', 'weakarmor')
def weak_armor(log, pkm, env, players, category, boost, **given):
    if category == 'Physical':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        boost(log, pkm, env, players, 'def', -1)
        boost(log, pkm, env, players, 'spe', 2)


@ability('after_damage', 'justified')
def justified(log, pkm, env, players, user, attr, category, boost, **given):
    if user and attr == 'Dark' and category in ('Physical', 'Special'):
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        boost(log, pkm, env, players, 'atk', 1)


@ability('before_faint', 'sturdy')
def sturdy(log, pkm, players, user=None):
    if user and user is not pkm and pkm.HP == pkm.maxHP:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        emit(log, actor=pkm, event='sturdy', players=players)
        return True
    return False


@ability('after_recovery_berries', 'emergencyexit')
def emergency_exit(pkm, env, value, suppress_exit=False):
    if not suppress_exit and pkm.HP < pkm.maxHP / 2 <= pkm.HP + value:
        # TurnFlow acts on the marker after the move.
        pkm.to_give_way = True
        env.marks += 1


@ability('before_forced_switch', 'suctioncups')
def suction_cups(log, pkm, players):
    emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
    emit(log, actor=pkm, event='-forceswitch', players=players)
    return True
