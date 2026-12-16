"""Generic declarative effects for status moves (stage 5, batch 5f).

Applies the data fields of status moves (``zMove``, ``boosts``, ``status``, ``volatileStatus``,
``weather``, ``pseudoWeather``, ``terrain``, ``sideCondition``, ``slotCondition``, and ``heal``)
in the exact order and with the exact log events of ``engine/utils.py``.
"""

from engine.events import emit


def apply_z_status(log, user, env, players, move, boost, heal, add_vstate):
    """Apply the bonus effect of a Z-status move (``move['zMove']``) before the move itself."""
    z_info = move.get('zMove')
    if not z_info:
        return
    if 'effect' in z_info:
        effect = z_info['effect']
        if effect == 'crit2':
            boost(log, user, env, players, 'ct', 2, z_move=True)
        elif effect == 'clearnegativeboost':
            user.reset_stat_lv(nega=True)
        elif effect == 'heal':
            heal(log, user, env, players, perc=100, blockable=True)
        elif effect == 'healreplacement':
            env.get_slotcond(user)['heal'] = True     # read when the next Pokemon comes in
        elif effect == 'redirect':
            add_vstate(log, user, env, players, 'followme')
        elif effect == 'curse':
            if 'Ghost' in user.attr:
                heal(log, user, env, players, perc=100, blockable=True)
            else:
                boost(log, user, env, players, 'atk', 1)
    elif 'boost' in z_info:
        for stat, lv in z_info['boost'].items():
            boost(log, user, env, players, stat, lv, z_move=True)


def apply_status_fields(log, user, target, env, players, move, boost, add_status, add_vstate):
    """Apply the eight declarative fields of a status move in exact source order."""
    cond = move['condition'] if 'condition' in move else None

    if 'boosts' in move:
        boosts = list(move['boosts'].items())
        for idx, (stat, val) in enumerate(boosts):
            defer = idx < len(boosts) - 1
            if move['target'] == 'self':
                boost(log, user, env, players, stat, val, defer_herb=defer)
            else:
                boost(log, target, env, players, stat, val, src=user, defer_herb=defer)

    if 'status' in move:
        if not add_status(log, target, env, players, move['status'], user, self_inflicted=(user is target)):
            emit(log, event='fail')

    if 'volatileStatus' in move and move['name'] != 'Curse':
        if not add_vstate(log, target, env, players, move['volatileStatus'], cond, user):
            emit(log, event='fail')

    if 'weather' in move:
        env.set_weather(move['weather'], user.item, log)

    if 'pseudoWeather' in move:
        env.set_pseudo_weather(move['pseudoWeather'], log)

    if 'terrain' in move:
        env.set_terrain(move['terrain'], user.item, log)

    if 'sideCondition' in move:
        if not env.add_sidecond(move['sideCondition'], target, cond, log, players):
            emit(log, event='fail')

    if 'slotCondition' in move:
        if not env.add_slotcond(move['slotCondition'], user):
            emit(log, event='fail')


def apply_generic_heal(log, target, env, players, move, heal):
    """Apply a declarative ``move['heal']`` fraction (Recover, Soft-Boiled, Slack Off, ...)."""
    perc = move['heal'][0] / move['heal'][1]
    if perc:
        return heal(log, target, env, players, perc=perc, move=True)
    return False
