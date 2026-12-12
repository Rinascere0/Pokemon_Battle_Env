"""Ability handlers for the end of the turn and for switching out."""

from engine.events import emit
from engine.hooks import ability
from lib.const import logType


@ability('before_residual', 'poisonheal')
def poison_heal(log, pkm, env, players, heal, **given):
    if pkm.status in ('tox', 'psn') and pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        heal(log, pkm, env, players, perc=1 / 8)


@ability('poison_damage', 'poisonheal')
def skip_poison_damage():
    return True


@ability('before_residual', 'shedskin')
def shed_skin(log, pkm, env, players, cure_status, toss, **given):
    if toss(0, 1) < 1 / 3:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        cure_status(log, pkm, env, players)


@ability('weather_at_end_of_turn', 'solarpower')
def solar_power(log, pkm, env, players, damage, **given):
    if env.weather == 'sunnyday' and pkm.alive:
        emit(log, actor=pkm, event='solarpower', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)


@ability('weather_at_end_of_turn', 'dryskin')
def dry_skin(log, pkm, env, players, damage, heal, **given):
    if env.weather == 'sunnyday' and pkm.alive:
        emit(log, actor=pkm, event='dryskin', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)
    elif env.weather == 'RainDance' and pkm.alive:
        emit(log, actor=pkm, event='dryskin', players=players)
        heal(log, pkm, env, players, 0, 1 / 8)


@ability('weather_at_end_of_turn', 'raindish')
def rain_dish(log, pkm, env, players, heal, **given):
    if env.weather == 'RainDance' and pkm.alive:
        emit(log, actor=pkm, event='Rain Dish', players=players)
        heal(log, pkm, env, players, 0, 1 / 16)


@ability('weather_at_end_of_turn', 'hydration')
def hydration(log, pkm, env, players, cure_status, **given):
    if env.weather == 'RainDance' and pkm.alive and pkm.status:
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


@ability('boost_at_end_of_turn', 'speedboost')
def speed_boost(log, pkm, env, players, boost, **given):
    boost(log, pkm, env, players, 'spe', 1, 'Speed Boost')


@ability('boost_at_end_of_turn', 'moody')
def moody(log, pkm, env, players, boost, sample, **given):
    inc, dec = sample(['atk', 'def', 'spa', 'spd', 'spe'])
    emit(log, actor=pkm, event='moody', type=logType.ability, players=players)
    boost(log, pkm, env, players, inc, 2)
    boost(log, pkm, env, players, dec, -1)


@ability('end_of_turn', 'harvest')
def harvest(log, pkm, env, players, lose_item, draw):
    if pkm.used_item and 'Berry' in pkm.use_item and (env.weather == 'sunnyday' or draw(0, 1) == 0):
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        lose_item(log, pkm, env, players, pkm.used_item)
        pkm.used_item = None


@ability('before_switch_out', 'airlock')
@ability('before_switch_out', 'cloudnine')
def lift_weather_suppression(set_air_lock):
    set_air_lock(-1)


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
