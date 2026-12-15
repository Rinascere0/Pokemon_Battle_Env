"""Ability effects around status, stats, healing, items and ability replacement."""

from engine.events import emit
from engine.hooks import ability

from engine.ids import logType



@ability('before_field_status', 'flowerveil')
def flower_veil_status(log, pkm, env, players):
    return _block_status(log, pkm, players, 'Grass' in pkm.attr)


@ability('before_field_status', 'leafguard')
def leaf_guard(log, pkm, env, players):
    return _block_status(log, pkm, players, env.weather in ('sunnyday', 'desolateland'))


@ability('before_status', 'insomnia')
@ability('before_status', 'vitalspirit')
@ability('before_status', 'sweetveil')
def block_sleep(log, pkm, players, status):
    return _block_status(log, pkm, players, status == 'slp')


@ability('before_status', 'waterbubble')
@ability('before_status', 'waterveil')
def block_burn(log, pkm, players, status):
    return _block_status(log, pkm, players, status == 'brn')


@ability('before_status', 'immunity')
def block_poison(log, pkm, players, status):
    return _block_status(log, pkm, players, status in ('psn', 'tox'))


@ability('after_status_type', 'magmaarmor')
def block_freeze(log, pkm, players, status):
    return _block_status(log, pkm, players, status == 'frz')


@ability('after_status_type', 'limber')
def block_paralysis(log, pkm, players, status):
    return _block_status(log, pkm, players, status == 'par')


def _block_status(log, pkm, players, blocked):
    if blocked:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
    return blocked


@ability('after_status', 'synchronize')
def synchronize(log, pkm, env, players, status, user, add_status):
    if user and user != pkm and status in ('brn', 'psn', 'tox', 'par'):
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        add_status(log, user, env, players, status)


@ability('before_volatile', 'oblivious')
def oblivious(log, pkm, players, key):
    return _block_status(log, pkm, players, key in ('attract', 'taunt'))


@ability('before_volatile_duration', 'owntempo')
def own_tempo(log, pkm, players, vstatus):
    return _block_status(log, pkm, players, vstatus == 'confusion')


@ability('heal', 'liquidooze')
def liquid_ooze(log, pkm, env, players, value, damage):
    emit(log, actor=pkm, event='ooze', type=logType.ability, players=players)
    damage(log, pkm, env, players, value)
    return True


@ability('boost', 'contrary')
def contrary(log, pkm, players, delta):
    emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
    return -delta


@ability('boost', 'simple')
def simple(log, pkm, players, delta):
    emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
    return 2 * delta


@ability('before_stat_drop', 'flowerveil')
def flower_veil_drop(pkm, stat, announce, **given):
    return _block_drop('Grass' in pkm.attr, stat, announce)


@ability('before_stat_drop', 'whitesmoke')
@ability('before_stat_drop', 'fullmetalbody')
@ability('before_stat_drop', 'clearbody')
def clear_body_drop(stat, source, announce, **given):
    return _block_drop(bool(source), stat, announce)


@ability('before_stat_drop', 'mirrorarmor')
def mirror_armor(log, pkm, env, players, stat, delta, source, boost, **given):
    if source:
        emit(log, actor=pkm, event='Mirror Armor', type=logType.ability, players=players)
        boost(log, source, env, players, stat, delta)
        return True
    return False


@ability('before_stat_drop', 'keeneye')
def keen_eye(stat, source, announce, **given):
    return _block_drop(stat == 'accuracy' and source, stat, announce)


@ability('before_stat_drop', 'hypercutter')
def hyper_cutter(stat, source, announce, **given):
    return _block_drop(stat == 'atk' and source, stat, announce)


@ability('before_stat_drop', 'bigpecks')
def big_pecks(stat, announce, **given):
    return _block_drop(stat == 'def', stat, announce)


def _block_drop(blocked, stat, announce):
    if blocked:
        announce(stat)
    return blocked


@ability('after_stat_drop', 'competitive')
def competitive(log, pkm, env, players, amount, boost):
    emit(log, actor=pkm, event='Competitive', type=logType.ability, players=players)
    boost(log, pkm, env, players, 'spa', 2 * amount)


@ability('after_stat_drop', 'defiant')
def defiant(log, pkm, env, players, amount, boost):
    emit(log, actor=pkm, event='Defiant', type=logType.ability, players=players)
    boost(log, pkm, env, players, 'atk', 2 * amount)


@ability('item_used_or_lost', 'unburden')
def unburden(pkm):
    pkm.unburden = True


@ability('ally_item_used', 'symbiosis')
def symbiosis(log, ally, holder, env, players, lose_item):
    if (holder.alive and holder is not ally and holder.pid == ally.pid
            and ally.alive and not ally.base_item and holder.base_item):
        item = lose_item(log, holder, env, players)
        if item:
            emit(log, actor=holder, event=holder.ability, type=logType.ability, players=players)
            emit(log, actor=holder, event='symbiosis', target=ally, val=item, players=players)
            lose_item(log, ally, env, players, item)


@ability('ability_replaced', 'airlock')
@ability('ability_replaced', 'cloudnine')
def weather_suppression(log, pkm, env, players, change):
    env.set_air_lock(change)


def _primal_weather_replaced(weather):
    def replaced(log, pkm, env, players, change):
        if change < 0:
            env.clear_primal_weather(weather, players, log, leaving=pkm)
        else:
            env.set_weather(weather, pkm.item, log)
    return replaced


for _key, _weather in (('desolateland', 'desolateland'), ('primordialsea', 'primordialsea'),
                       ('deltastream', 'deltastream')):
    ability('ability_replaced', _key)(_primal_weather_replaced(_weather))


@ability('ability_replaced', 'neutralizinggas')
def neutralizing_gas_replaced(log, pkm, env, players, change):
    env.set_neutralizing_gas(change, players, log, leaving=pkm if change < 0 else None)


_FIXED = frozenset(('stancechange', 'multitype', 'comatose', 'shieldsdown', 'disguise', 'schooling',
                    'rkssystem', 'battlebond', 'powerconstruct'))
_SEED = _FIXED | {'truant'}
_SWAP = _FIXED | {'zenmode', 'illusion'}
_RECEIVES_ENTRAINMENT = (_FIXED - {'powerconstruct'}) | {'truant', 'zenmode'}
_PASSES_ENTRAINMENT = frozenset(('illusion', 'powerofalchemy', 'zenmode', 'trace', 'flowergift', 'forecast',
                                'disguise', 'powerconstruct', 'receiver'))
# One set for the current ability and one for its replacement. Gastro Acid checks only the current one.
_REPLACEMENT = {
    'Simple Beam': (_SEED, _SEED),
    'Worry Seed': (_SEED, _SEED),
    'Skill Swap': (_SWAP, _SWAP),
    'Gastro Acid': (_FIXED, frozenset()),
    'Entrainment': (_RECEIVES_ENTRAINMENT, _PASSES_ENTRAINMENT),
}


def _replacement_rule(key):
    def is_protected(move, incoming):
        groups = _REPLACEMENT.get(move)
        return groups is not None and key in groups[incoming]
    return is_protected


for _key in sorted(_SEED | _SWAP | _PASSES_ENTRAINMENT):
    ability('before_ability_replaced', _key)(_replacement_rule(_key))
