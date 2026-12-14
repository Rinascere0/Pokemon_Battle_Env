"""Named status-move handlers registered on ``engine.hooks.MOVE_HOOKS`` (stage 5, batch 5f)."""

from engine.events import emit
from engine.hooks import move
from engine.rules.items import is_unremovable
from lib.const import logType


@move('bellydrum')
def belly_drum(log, user, env, players, damage, boost, **given):
    if user.HP > user.maxHP / 2:
        if user.stat_lv['atk'] == 6:
            emit(log, actor=user, event='belly_fail_atk', players=players)
        else:
            damage(log, user, env, players, 0, perc=1 / 2)
            boost(log, user, env, players, 'atk', 6)
    else:
        emit(log, actor=user, event='belly_fail_hp', players=players)
    return True


@move('topsyturvy')
def topsy_turvy(target, **given):
    for stat in target.stat_lv:
        target.stat_lv[stat] = -target.stat_lv[stat]
    return True


@move('psychup')
def psych_up(user, target, **given):
    user.stat_lv = target.stat_lv.copy()
    return True


@move('defog')
def defog(log, user, target, env, players, boost, **given):
    boost(log, target, env, players, 'evasion', -1)
    env.clear_field(players[user.pid], type='spike', log=log)
    env.clear_field(players[target.pid], type='spike', log=log)
    env.clear_field(players[target.pid], type='wall', log=log)
    return True


@move('trick')
def trick(log, user, target, env, players, lose_item, keeps_item=None, **given):
    if not user.base_item and not target.base_item:
        emit(log, event='fail')
        return True
    target_keeps = bool(keeps_item(target)) if keeps_item is not None else False
    if (target_keeps
            or is_unremovable(user.base_item, user.name)
            or is_unremovable(target.base_item, target.name)
            or is_unremovable(user.base_item, target.name)
            or is_unremovable(target.base_item, user.name)):
        if target_keeps:
            emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
        emit(log, event='fail')
        return True
    user_item, target_item = user.base_item, target.base_item
    emit(log, actor=user, event='trick', target=target, players=players)
    lose_item(log, user, env, players, target_item)
    lose_item(log, target, env, players, user_item)
    return True


@move('heartswap')
def heart_swap(log, user, target, players, **given):
    emit(log, actor=user, event='heartswap', target=target, players=players)
    user.stat_lv, target.stat_lv = target.stat_lv, user.stat_lv
    return True


@move('powerswap')
def power_swap(log, user, target, players, **given):
    emit(log, actor=user, event='powerswap', target=target, players=players)
    user.stat_lv['atk'], target.stat_lv['atk'] = target.stat_lv['atk'], user.stat_lv['atk']
    user.stat_lv['spa'], target.stat_lv['spa'] = target.stat_lv['spa'], user.stat_lv['spa']
    return True


@move('guardswap')
def guard_swap(log, user, target, players, **given):
    emit(log, actor=user, event='guardswap', target=target, players=players)
    user.stat_lv['def'], target.stat_lv['def'] = target.stat_lv['def'], user.stat_lv['def']
    user.stat_lv['spd'], target.stat_lv['spd'] = target.stat_lv['spd'], user.stat_lv['spd']
    return True


@move('speedswap')
def speed_swap(log, user, target, players, **given):
    emit(log, actor=user, event='speedswap', target=target, players=players)
    user.stats['spe'], target.stats['spe'] = target.stats['spe'], user.stats['spe']
    return True


@move('conversion')
def conversion(log, user, env, players, change_type, **given):
    change_type(log, user, env, players, attr=user.move_infos[0]['type'])
    return True


@move('conversion2')
def conversion_2(log, user, target, env, players, change_type, resist_type, **given):
    new_attr = resist_type(target.last_move, user.attr) if target.last_move else None
    if not new_attr:
        emit(log, event='fail')
    else:
        change_type(log, user, env, players, new_attr)
    return True


@move('painsplit')
def pain_split(log, user, target, players, **given):
    emit(log, actor=user, event='painsplit', target=target, players=players)
    # the average of the two HP, rounded down (the game's rule): a whole number, as every HP is
    avg_hp = (user.HP + target.HP) // 2
    user.HP = min(user.maxHP, avg_hp)
    target.HP = min(target.maxHP, avg_hp)
    return True


@move('haze')
def haze(log, user, target, **given):
    emit(log, event='haze')
    user.reset_stat_lv()
    target.reset_stat_lv()
    return True


@move('curse')
def curse(log, user, target, env, players, damage, boost, add_vstate, **given):
    if 'Ghost' in user.attr:
        if target.vstatus['curse']:
            emit(log, event='fail')
            return True
        damage(log, user, env, players, perc=1 / 2)
        add_vstate(log, target, env, players, 'curse')
    else:
        boost(log, user, env, players, 'atk', 1)
        boost(log, user, env, players, 'def', 1)
        boost(log, user, env, players, 'spe', -1)
    return True


@move('healbell')
def heal_bell(log, user, players, **given):
    emit(log, event='healbell')
    players[user.pid].cure_all()
    return True


@move('aromatherapy')
def aromatherapy(log, user, players, **given):
    emit(log, event='aromatherapy')
    players[user.pid].cure_all()
    return True


@move('moonlight')
@move('morningsun')
@move('synthesis')
def weather_heal(log, target, env, players, heal, **given):
    if env.weather in ('sunnyday', 'desolateland'):
        perc = 2 / 3
    elif env.weather in ('RainDance', 'primordialsea', 'Sandstorm', 'hail'):
        perc = 1 / 4
    else:
        perc = 1 / 2
    heal(log, target, env, players, perc=perc, move=True)
    return True


@move('shoreup')
def shore_up(log, target, env, players, heal, **given):
    perc = 2 / 3 if env.weather == 'Sandstorm' else 1 / 2
    heal(log, target, env, players, perc=perc, move=True)
    return True


@move('roost')
def roost(log, target, env, players, move, heal, add_vstate, **given):
    perc = move['heal'][0] / move['heal'][1]
    if perc and heal(log, target, env, players, perc=perc, move=True):
        add_vstate(log, target, env, players, 'roost')
    return True


@move('rest')
def rest(log, user, env, players, add_status, heal, **given):
    if user.HP == user.maxHP:
        emit(log, actor=user, event='0heal', players=players)
    elif user.status == 'slp':
        emit(log, event='fail')
    elif add_status(log, user, env, players, 'slp', fixed_turns=2, replace=True):
        heal(log, user, env, players, perc=1)
    return True


@move('strengthsap')
def strength_sap(log, user, target, env, players, heal, boost, **given):
    heal(log, user, env, players, target.Atk, drain=True)
    boost(log, target, env, players, 'atk', -1)
    return True


@move('soak')
def soak(log, target, env, players, change_type, **given):
    change_type(log, target, env, players, 'Water')
    return True


@move('forestscurse')
def forests_curse(log, target, env, players, change_type, **given):
    change_type(log, target, env, players, 'Grass', add=True)
    return True


@move('trickortreat')
def trick_or_treat(log, target, env, players, change_type, **given):
    change_type(log, target, env, players, 'Ghost', add=True)
    return True


@move('roar')
@move('whirlwind')
def force_switch_move(log, target, env, players, can_force_switch, **given):
    if can_force_switch(log, target, env, players):
        return ('switch', target.pid)
    return True


@move('skillswap')
def skill_swap(log, user, target, env, players, set_ability, **given):
    ability = set_ability(log, user, env, players, move='Skill Swap', sub=target.ability)
    if ability is not False:   # an ability that cannot be swapped: the move fails, and nobody changes
        set_ability(log, target, env, players, sub=ability)
    return True


@move('simplebeam')
def simple_beam(log, target, env, players, set_ability, **given):
    set_ability(log, target, env, players, move='Simple Beam', sub='Simple')
    return True


@move('worryseed')
def worry_seed(log, target, env, players, set_ability, **given):
    set_ability(log, target, env, players, move='Worry Seed', sub='Insomnia')
    return True


@move('gastroacid')
def gastro_acid(log, target, env, players, set_ability, **given):
    set_ability(log, target, env, players, move='Gastro Acid')
    return True


@move('meanlook')
@move('spiderweb')
@move('block')
def trap_target(log, target, env, players, add_vstate, **given):
    add_vstate(log, target, env, players, 'cantescape')
    return True


@move('partingshot')
def parting_shot(log, user, target, env, players, boost, **given):
    before_atk, before_spa = target.stat_lv['atk'], target.stat_lv['spa']
    before_item = target.item
    boost(log, target, env, players, 'atk', -1, src=user, bypass_sub=True, defer_herb=True)
    boost(log, target, env, players, 'spa', -1, src=user, bypass_sub=True)
    if (target.stat_lv['atk'] == before_atk and target.stat_lv['spa'] == before_spa
            and target.item == before_item):
        emit(log, event='fail')
        return True
    return ('pivot', user.pid)


@move('lockon')
@move('mindreader')
def lock_on(log, user, target, env, players, add_vstate, **given):
    if target.vstatus['lockon']:
        emit(log, event='fail')
        return True
    if not add_vstate(log, target, env, players, 'lockon', {'duration': 2}, user):
        emit(log, event='fail')
    return True
