"""Entry ability handlers, registered in the engine's original activation order."""

from engine.events import emit
from engine.hooks import ability

from engine.ids import logType



@ability('switch_in', 'imposter')
def imposter(log, user, target, env, players, transpose, **given):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
    transpose(log, user, env, players, target, entering=True)


@ability('switch_in', 'trace')
def trace(log, user, target, env, players, set_ability, **given):
    emit(log, actor=user, event='Trace', type=logType.ability, players=players)
    emit(log, actor=user, event='+trace', val=target.current_ability, players=players)
    set_ability(log, user, env, players, sub=target.current_ability, entering=True)


@ability('switch_in', 'anticipation')
def anticipation(log, user, target, players, calc_type_buff, **given):
    for move in target.move_infos:
        if calc_type_buff(move, user) > 1 or 'ohko' in move:
            emit(log, actor=user, event='anticipate', type=logType.ability, players=players)
            break


@ability('switch_in', 'frisk')
def frisk(log, user, target, players, **given):
    if target.item:
        emit(log, actor=user, event='Frisk', type=logType.ability, players=players)
        # what it saw is told (pending issue 139): "+frisk" makes text and names the item
        emit(log, actor=user, event='+frisk', target=target, val=target.item, players=players)


@ability('switch_in', 'moldbreaker')
def announce_mold_breaker(log, user, players, **given):
    emit(log, actor=user, event='Mold Breaker', type=logType.ability, players=players)
    emit(log, actor=user, event='+moldbreaker', players=players)


@ability('switch_in', 'pressure')
def announce_pressure(log, user, players, **given):
    emit(log, actor=user, event='Pressure', type=logType.ability, players=players)
    emit(log, actor=user, event='+pressure', players=players)


@ability('switch_in', 'unnerve')
def announce_unnerve(log, user, players, **given):
    emit(log, actor=user, event='Unnerve', type=logType.ability, players=players)
    emit(log, actor=user, event='+unnerve', players=players)


def _set_weather(weather):
    def set_weather(log, user, env, players, **given):
        emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
        env.set_weather(weather=weather, item=user.item, log=log)
    return set_weather


def _set_terrain(terrain):
    def set_terrain(log, user, env, players, **given):
        emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
        env.set_terrain(terrain=terrain, item=user.item, log=log)
    return set_terrain


for _key, _weather in (
        ('drizzle', 'RainDance'), ('drought', 'sunnyday'), ('snowwarning', 'hail'), ('sandstream', 'Sandstorm'),
        ('desolateland', 'desolateland'), ('primordialsea', 'primordialsea'), ('deltastream', 'deltastream')):
    ability('switch_in', _key)(_set_weather(_weather))
for _key, _terrain in (
        ('electricsurge', 'electricterrain'), ('grassysurge', 'grassyterrain'),
        ('mistysurge', 'mistyterrain'), ('psychicsurge', 'psychicterrain')):
    ability('switch_in', _key)(_set_terrain(_terrain))


@ability('switch_in', 'download')
def download(log, user, target, env, players, boost, **given):
    emit(log, actor=user, event='download', type=logType.ability, players=players)
    # Keep reading the foe's cached attributes (issue 20 fixed: the special one is Sdef).
    boost(log, user, env, players, 'spa' if target.Def > target.Sdef else 'atk', 1)


@ability('switch_in', 'intimidate')
def intimidate(log, user, target, env, players, boost, use_item, **given):
    emit(log, actor=user, event='intimidate', type=logType.ability, players=players)
    boost(log, target, env, players, 'atk', -1, src=user)
    if target.item == 'Adrenaline Orb':
        use_item(log, target, env, players)
        boost(log, target, env, players, 'spe', 1)


@ability('switch_in', 'cloudnine')
@ability('switch_in', 'airlock')
def suppress_weather(log, user, env, players, **given):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
    env.set_air_lock(1)


@ability('switch_in', 'fairyaura')
@ability('switch_in', 'darkaura')
@ability('switch_in', 'aurabreak')
def announce_aura(log, user, players, **given):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)


@ability('switch_in', 'neutralizinggas')
def neutralizing_gas(log, user, env, players, **given):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
    env.set_neutralizing_gas(1, players, log)


@ability('before_entry_hazards', 'illusion')
def start_illusion(pkm, players):
    pkm.name = players[pkm.pid].get_last_alive().name
