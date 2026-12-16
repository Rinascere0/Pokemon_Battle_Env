"""Ability effects before a move resolves."""

from engine.events import emit
from engine.hooks import ability

from engine.ids import logType



@ability('ignore_target_ability', 'moldbreaker')
@ability('ignore_target_ability', 'teravolt')
@ability('ignore_target_ability', 'turboblaze')
@ability('ignore_stat_stages', 'unaware')
def ignores_opposition():
    return True


@ability('before_move', 'truant')
def truant_before_move(log, user, players):
    if user.truant_loaf:
        user.truant_loaf = False
        emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
        emit(log, actor=user, event='+truant', players=players)
        return True
    user.truant_loaf = True
    return False


@ability('prevent_flinch', 'innerfocus')
def inner_focus(log, user, players):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
    return True


@ability('after_flinch', 'steadfast')
def steadfast(log, user, env, players, boost):
    emit(log, actor=user, event='Steadfast', type=logType.ability, players=players)
    boost(log, user, env, players, 'spe', 1)


@ability('pp_cost', 'pressure')
def pressure_cost():
    return 2


def _convert_normal(converted):
    def convert(move_type, power, move):
        if move_type == 'Normal':
            return converted, power * 1.2
        return move_type, power
    return convert


for _key, _type in (('aerilate', 'Flying'), ('galvanize', 'Electric'), ('refrigerate', 'Ice'), ('pixilate', 'Fairy')):
    ability('move_type', _key)(_convert_normal(_type))


@ability('move_type', 'normalize')
def normalize(move_type, power, move):
    # issue 22 fixed: every move becomes Normal at one and a fifth power
    # (it multiplied the type string by 1.2 and raised)
    return 'Normal', power * 1.2


@ability('move_type', 'liquidvoice')
def liquid_voice(move_type, power, move):
    return ('Water' if 'sound' in move['flags'] else move_type), power


@ability('block_self_destruct', 'damp')
def damp(log, user, players):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
    emit(log, event='fail')
    return True


@ability('prepare_move', 'stancechange')
def stance_change(log, user, env, players, move, change_form, **given):
    if ((move['name'] == "King's Shield" and user.name == 'Aegislash-Blade')
            or (move['category'] != 'Status' and user.name == 'Aegislash')):
        change_form(log, user, env, players)


@ability('prepare_move', 'protean')
def protean(log, user, env, players, move, change_type, **given):
    emit(log, actor=user, event='Protean', type=logType.ability, players=players)
    change_type(log, user, env, players, move['type'])


@ability('reflect_move', 'magicbounce')
def magic_bounce(log, target, players):
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    return True


@ability('before_priority', 'queenlymajesty')
def queenly_majesty(log, target, players):
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    emit(log, event='fail')
    return True
