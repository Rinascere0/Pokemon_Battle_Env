"""Ability handlers for hit counts, contact, secondary effects, recoil and critical hits."""

from engine.events import emit
from engine.hooks import ability
from engine.rules.items import is_unremovable

from engine.ids import logType



@ability('hit_count', 'skilllink')
def skill_link():
    return 5


@ability('contact_before_item', 'mummy')
def mummy(log, user, target, env, players, **given):
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    user.current_ability = 'Mummy'
    user.ability = 'Mummy'


@ability('contact_before_item', 'ironbarbs')
@ability('contact_before_item', 'roughskin')
def prickly_contact(log, user, target, env, players, damage, **given):
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    damage(log, user, env, players, 0, perc=1 / 8)


@ability('contact_after_item', 'aftermath')
def aftermath(log, user, target, env, players, damage, **given):
    if not target.alive:
        emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
        damage(log, user, env, players, perc=1 / 4)


@ability('contact_after_item', 'gooey')
def gooey(log, user, target, env, players, boost, **given):
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    boost(log, user, env, players, 'spe', -1)


@ability('contact_after_item', 'cutecharm')
def cute_charm(log, user, target, env, players, toss, add_vstate, **given):
    if target.alive and toss(0, 1) < 0.3:
        emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
        add_vstate(log, user, env, players, 'attract', cond=None, user=target)


def _contact_status(status):
    def on_contact(log, user, target, env, players, toss, add_status, **given):
        if toss(0, 1) < 0.3:
            emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
            add_status(log, user, env, players, status, user)
    return on_contact


for _key, _status in (('poisonpoint', 'psn'), ('flamebody', 'brn'), ('static', 'par')):
    ability('contact_after_item', _key)(_contact_status(_status))


@ability('contact_after_item', 'effectspore')
def effect_spore(log, user, target, env, players, toss, add_status, **given):
    roll = toss(0, 1)
    if roll < 0.1:
        status = 'psn'
    elif roll < 0.2:
        status = 'par'
    elif roll < 0.3:
        status = 'slp'
    else:
        return
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    add_status(log, user, env, players, status, user)


@ability('contact_after_item', 'poisontouch')
def poison_touch(log, user, target, env, players, toss, add_status, **given):
    if toss(0, 1) < 0.3:
        # This ability is checked on the target but announced for the user.
        emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
        add_status(log, target, env, players, 'psn', user)


@ability('contact_after_item', 'pickpocket')
def pickpocket(log, user, target, env, players, lose_item, **given):
    if target.alive and not target.base_item and user.base_item and not is_unremovable(user.base_item, target.name):
        item = lose_item(log, user, env, players, source=target)
        if item:
            emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
            emit(log, actor=target, event='steal', target=user, val=item, players=players)
            lose_item(log, target, env, players, item)


@ability('item_after_hit', 'magician')
def magician(log, user, target, env, players, lose_item):
    if user.alive and not user.base_item and target.base_item and not is_unremovable(target.base_item, user.name):
        item = lose_item(log, target, env, players, source=user)
        if item:
            emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
            emit(log, actor=user, event='steal', target=target, val=item, players=players)
            lose_item(log, user, env, players, item)


@ability('after_hit_by_move', 'cursedbody')
def cursed_body(log, user, target, env, players, move, toss, add_vstate):
    if (user.alive and user is not target and not user.vstatus['disable']
            and 'is_z_move' not in move and move['name'] in user.moves
            and toss(0, 1) < 0.3):
        emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
        add_vstate(log, user, env, players, 'disable', user=target)


@ability('remove_secondary_effects', 'sheerforce')
@ability('block_critical_hit', 'shellarmor')
@ability('block_critical_hit', 'battlearmor')
def cancels_effect():
    return True


@ability('prevent_secondary_effect', 'shielddust')
def shield_dust(log, target, players):
    emit(log, actor=target, event=target.ability, type=logType.ability, players=players)
    return True


@ability('secondary_chance', 'serenegrace')
def serene_grace(chance):
    return min(1, 2 * chance)


@ability('after_secondary_effect', 'stench')
def stench(log, user, target, env, players, toss, add_vstate):
    if toss(0, 1) < 0.1:
        emit(log, actor=user, event=user.ability, target=target, players=players)
        add_vstate(log, target, env, players, 'flinch', user=user)


@ability('prevent_recoil', 'rockhead')
def rock_head(log, user, players):
    emit(log, actor=user, event=user.ability, type=logType.ability, players=players)
    return True
