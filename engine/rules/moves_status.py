"""Named status-move handlers registered on ``engine.hooks.MOVE_HOOKS`` (stage 5, batch 5f)."""

from engine.events import emit
from engine.hooks import move
from engine.rules.items import is_unremovable
from engine.rules.moves import (
    ASSIST_FAIL_MOVES, CAMOUFLAGE_TERRAIN_TYPES, COPYCAT_FAIL_MOVES,
    INSTRUCT_FAIL_MOVES, ME_FIRST_FAIL_MOVES, MIMIC_FAIL_MOVES,
    NATURE_POWER_TERRAIN_MOVES,
)

from engine.ids import logType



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
    boost(log, target, env, players, 'evasion', -1, src=user)
    env.clear_field(players[user.pid], type='spike', log=log)
    env.clear_field(players[target.pid], type='spike', log=log)
    env.clear_field(players[target.pid], type='wall', log=log)
    return True


@move('trick')
@move('switcheroo')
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
    elif add_status(log, user, env, players, 'slp', fixed_turns=2, replace=True, self_inflicted=True):
        heal(log, user, env, players, perc=1, blockable=True)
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
        return ('phaze', target.pid)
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


@move('perishsong')
def perish_song(log, user, target, env, players, sound_blocked=None, **given):
    affected = False
    for mon in (user, target):
        if not mon or not mon.alive:
            continue
        if sound_blocked is not None and sound_blocked(mon):
            emit(log, actor=mon, event=mon.ability, type=logType.ability, players=players)
            continue
        if mon.perish_count == 0:
            mon.perish_count = 4
            affected = True
    if affected:
        emit(log, event='perishsong')
    else:
        emit(log, event='fail')
    return True


@move('afteryou')
@move('quash')
def turn_order_singles(log, last=False, **given):
    if last:
        emit(log, event='fail')
    return True


@move('instruct')
def instruct(log, user, target, call_move=None, **given):
    name = target.last_move if target else None
    if (not target or not target.alive or not name or name in INSTRUCT_FAIL_MOVES
            or name not in target.moves or call_move is None):
        emit(log, event='fail')
        return True
    idx = target.moves.index(name)
    if target.pp[idx] <= 0:
        emit(log, event='fail')
        return True
    res = call_move(target, user, target.move_infos[idx], deduct_pp=True)
    return res if res is not None else True


@move('powersplit')
def power_split(log, user, target, players, **given):
    avg_atk = (user.stats['atk'] + target.stats['atk']) // 2
    avg_spa = (user.stats['spa'] + target.stats['spa']) // 2
    user.stats['atk'] = target.stats['atk'] = avg_atk
    user.stats['spa'] = target.stats['spa'] = avg_spa
    emit(log, actor=user, event='powersplit', target=target, players=players)
    return True


@move('guardsplit')
def guard_split(log, user, target, players, **given):
    avg_def = (user.stats['def'] + target.stats['def']) // 2
    avg_spd = (user.stats['spd'] + target.stats['spd']) // 2
    user.stats['def'] = target.stats['def'] = avg_def
    user.stats['spd'] = target.stats['spd'] = avg_spd
    emit(log, actor=user, event='guardsplit', target=target, players=players)
    return True


@move('psychoshift')
def psycho_shift(log, user, target, env, players, add_status, cure_status=None, **given):
    if not user.status or target.status:
        emit(log, event='fail')
        return True
    st = user.status
    if add_status(log, target, env, players, st, user):
        if cure_status is not None:
            cure_status(log, user, env, players, st)
    else:
        emit(log, event='fail')
    return True


@move('entrainment')
def entrainment(log, user, target, env, players, set_ability, **given):
    if (target.vstatus['substitute'] or target.current_ability == user.current_ability
            or set_ability(log, target, env, players, move='Entrainment', sub=user.current_ability) is False):
        emit(log, event='fail')
    return True


@move('bestow')
def bestow(log, user, target, env, players, lose_item, **given):
    if (not user.base_item or target.base_item
            or is_unremovable(user.base_item, user.name)
            or is_unremovable(user.base_item, target.name)):
        emit(log, event='fail')
        return True
    item = user.base_item
    emit(log, actor=user, event='bestow', target=target, val=item, players=players)
    lose_item(log, user, env, players, None)
    lose_item(log, target, env, players, item)
    return True


@move('venomdrench')
def venom_drench(log, user, target, env, players, boost, **given):
    if target.status not in ('psn', 'tox'):
        emit(log, event='fail')
        return True
    boost(log, target, env, players, 'atk', -1, src=user, defer_herb=True)
    boost(log, target, env, players, 'spa', -1, src=user, defer_herb=True)
    boost(log, target, env, players, 'spe', -1, src=user)
    return True


@move('refresh')
def refresh(log, user, env, players, cure_status=None, **given):
    if user.status in ('brn', 'par', 'psn', 'tox') and cure_status is not None:
        cure_status(log, user, env, players)
    else:
        emit(log, event='fail')
    return True


@move('acupressure')
def acupressure(log, user, env, players, boost, choice=None, **given):
    stats = [s for s in ('atk', 'def', 'spa', 'spd', 'spe', 'accuracy', 'evasion') if user.stat_lv[s] < 6]
    if not stats or choice is None:
        emit(log, event='fail')
        return True
    boost(log, user, env, players, choice(stats), 2)
    return True


@move('camouflage')
def camouflage(log, user, env, players, change_type, **given):
    new_type = CAMOUFLAGE_TERRAIN_TYPES.get(env.terrain, 'Normal')
    if user.attr == [new_type]:
        emit(log, event='fail')
    else:
        change_type(log, user, env, players, new_type)
    return True


@move('copycat')
def copycat(log, user, env, players, lookup_move=None, call_move=None, **given):
    name = env.last_move
    if not name or name in COPYCAT_FAIL_MOVES or lookup_move is None or call_move is None:
        emit(log, event='fail')
        return True
    mv = lookup_move(name)
    if mv is None:
        emit(log, event='fail')
        return True
    foe = players[1 - user.pid].get_pivot()
    res = call_move(user, foe, mv)
    return res if res is not None else True


@move('mefirst')
def me_first(log, user, target, last=False, call_move=None, **given):
    nxt = target.next_move if target else None
    if (last or not nxt or nxt['category'] == 'Status' or 'is_z_move' in nxt
            or nxt['name'] in ME_FIRST_FAIL_MOVES or call_move is None):
        emit(log, event='fail')
        return True
    res = call_move(user, target, nxt, power_mult=1.5)
    return res if res is not None else True


@move('mimic')
def mimic(log, user, target, players, lookup_move=None, **given):
    name = target.last_move if target else None
    if (not name or name in MIMIC_FAIL_MOVES or name in user.moves
            or 'Mimic' not in user.moves or lookup_move is None):
        emit(log, event='fail')
        return True
    mv = lookup_move(name)
    if mv is None:
        emit(log, event='fail')
        return True
    if not getattr(user, 'base_info', None):
        user.base_info = {
            'moves': user.moves,
            'move_infos': user.move_infos,
            'pp': user.pp,
            'maxpp': user.maxpp,
        }
        user.moves = list(user.moves)
        user.move_infos = list(user.move_infos)
        user.pp = list(user.pp)
        user.maxpp = list(user.maxpp)
    idx = user.moves.index('Mimic')
    user.moves[idx] = mv['name']
    user.move_infos[idx] = mv
    user.pp[idx] = 5
    user.maxpp[idx] = 5
    emit(log, actor=user, event='mimic', val=mv['name'], players=players)
    return True


@move('mirrormove')
def mirror_move(log, user, target, lookup_move=None, call_move=None, **given):
    name = target.last_move if target else None
    mv = lookup_move(name) if (name and lookup_move is not None) else None
    if mv is None or 'mirror' not in mv.get('flags', {}) or call_move is None:
        emit(log, event='fail')
        return True
    res = call_move(user, target, mv)
    return res if res is not None else True


@move('naturepower')
def nature_power(log, user, target, env, lookup_move=None, call_move=None, **given):
    name = NATURE_POWER_TERRAIN_MOVES.get(env.terrain, 'Tri Attack')
    mv = lookup_move(name) if lookup_move is not None else None
    if mv is None or call_move is None:
        emit(log, event='fail')
        return True
    res = call_move(user, target, mv)
    return res if res is not None else True


@move('assist')
def assist(log, user, players, choice=None, lookup_move=None, call_move=None, **given):
    pool = [
        m for ally in players[user.pid].pkms if ally is not user
        for m in ally.moves if m not in ASSIST_FAIL_MOVES
    ]
    if not pool or choice is None or lookup_move is None or call_move is None:
        emit(log, event='fail')
        return True
    mv = lookup_move(choice(pool))
    if mv is None:
        emit(log, event='fail')
        return True
    foe = players[1 - user.pid].get_pivot()
    res = call_move(user, foe, mv)
    return res if res is not None else True


@move('recycle')
def recycle(log, user, target, env, players, item_in_force=None, **given):
    if user.base_item is not None or not user.used_item:
        emit(log, event='fail')
        return True
    item = user.used_item
    user.base_item = item
    user.item = item_in_force(user, env, target) if item_in_force is not None else item
    user.used_item = None
    emit(log, actor=user, event='recycle', val=item, players=players)
    return True


@move('reflecttype')
def reflect_type(log, user, target, players, **given):
    if not target or not target.attr:
        emit(log, event='fail')
        return True
    user.attr = list(target.attr)
    emit(log, actor=user, event='reflecttype', target=target, players=players)
    return True


@move('spite')
def spite(log, user, target, players, **given):
    name = target.last_move if target else None
    if not name or name not in target.moves:
        emit(log, event='fail')
        return True
    idx = target.moves.index(name)
    if target.pp[idx] <= 0:
        emit(log, event='fail')
        return True
    cut = min(4, target.pp[idx])
    target.pp[idx] -= cut
    emit(log, actor=target, event='spite', val=cut, players=players)
    return True
