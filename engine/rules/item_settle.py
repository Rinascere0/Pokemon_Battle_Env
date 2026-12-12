"""Settle-side rules for held items (stage 5, batch 5e-1)."""

from engine.events import emit
from engine.hooks import item

# Kept as a module-level string object so ``pkm.item is AIR_BALLOON`` reproduces the
# existing ``is 'Air Balloon'`` identity check verbatim (pending issue 175).
AIR_BALLOON = 'Air Balloon'


@item('after_status', 'lumberry')
def lum_berry(log, pkm, env, players, use_item, cure_status):
    use_item(log, pkm, env, players)
    cure_status(log, pkm, env, players)


@item('after_volatile', 'mentalherb')
def mental_herb(log, pkm, env, players, vstatus, taken_off, use_item, cure_vstatus):
    if vstatus in taken_off():
        use_item(log, pkm, env, players)
        cure_vstatus(log, pkm, env, players, vstatus)


@item('heal', 'bigroot')
def big_root(val):
    return val * 1.3


@item('before_stat_drop', 'whiteherb')
def white_herb(log, pkm, env, players, use_item):
    use_item(log, pkm, env, players)
    emit(log, event='+whiteherb')
    return True


@item('after_damage', 'airballoon')
def air_balloon_pop(log, pkm, env, players, use_item):
    if pkm.item is AIR_BALLOON:
        use_item(log, pkm, env, players)
        emit(log, actor=pkm, event='-balloon', players=players)


@item('recovery_berry', 'sitrusberry')
def sitrus_berry(log, pkm, env, players, use_item, heal, berry_threshold):
    if pkm.HP <= 1 / 2 * pkm.maxHP:
        use_item(log, pkm, env, players)
        heal(log, pkm, env, players, perc=1 / 4)


def _pinch_hp_berry(log, pkm, env, players, use_item, heal, berry_threshold):
    if pkm.HP <= pkm.maxHP / 4 or (pkm.HP <= pkm.maxHP / 2 and berry_threshold()):
        use_item(log, pkm, env, players)
        heal(log, pkm, env, players, perc=1 / 3)


for _id in ('figyberry', 'wikiberry', 'magoberry', 'aguavberry', 'iapapaberry'):
    item('recovery_berry', _id)(_pinch_hp_berry)


def _stat_berry(stat):
    def eat_stat_berry(log, pkm, env, players, use_item, boost, berry_threshold):
        if pkm.HP <= pkm.maxHP / 4 or (pkm.HP <= pkm.maxHP / 2 and berry_threshold()):
            use_item(log, pkm, env, players)
            boost(log, pkm, env, players, stat, 1)
    return eat_stat_berry


for _id, _stat in (('liechiberry', 'atk'), ('ganlonberry', 'def'), ('salacberry', 'spe'),
                   ('petayaberry', 'spa'), ('apicotberry', 'spd')):
    item('stat_berry', _id)(_stat_berry(_stat))


@item('before_residual', 'leftovers')
def leftovers(log, pkm, env, players, heal):
    if pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event='leftovers', players=players)
        heal(log, pkm, env, players, 0, perc=1 / 16)


@item('after_terrain_end_of_turn', 'blacksludge')
def black_sludge(log, pkm, env, players, heal, damage):
    if 'Poison' in pkm.attr:
        emit(log, actor=pkm, event='+blacksludge', players=players)
        heal(log, pkm, env, players, 0, perc=1 / 16)
    else:
        emit(log, actor=pkm, event='-blacksludge', players=players)
        damage(log, pkm, env, players, 0, perc=1 / 8)


@item('end_of_turn', 'toxicorb')
def toxic_orb(log, pkm, env, players, add_status):
    if not pkm.status:
        emit(log, actor=pkm, event='toxicorb', players=players)
        add_status(log, pkm, env, players, 'tox')


@item('end_of_turn', 'flameorb')
def flame_orb(log, pkm, env, players, add_status):
    if not pkm.status:
        emit(log, actor=pkm, event='flameorb', players=players)
        add_status(log, pkm, env, players, 'brn')


@item('before_faint', 'focussash')
def focus_sash(log, pkm, env, players, use_item):
    if pkm.HP == pkm.maxHP:
        use_item(log, pkm, env, players)
        return True
    return False


@item('switch_in', 'airballoon')
def air_balloon_switch_in(log, user, players):
    if user.item is AIR_BALLOON:
        emit(log, actor=user, event='balloon', players=players)


@item('before_move', 'choiceband')
@item('before_move', 'choicescarf')
@item('before_move', 'choicespecs')
def choice_lock(user, move_name):
    if not user.choice_move:
        user.choice_move = move_name


@item('after_hit_switch', 'ejectbutton')
def eject_button(log, user, target, env, players, use_item, can_force_switch):
    use_item(log, target, env, players)
    return (target.pid,) if target.alive else ()


@item('after_hit_switch', 'redcard')
def red_card(log, user, target, env, players, use_item, can_force_switch):
    use_item(log, target, env, players)
    if can_force_switch(log, user, env, players) and user.alive:
        target.ability = target.current_ability
        return (user.pid,)
    return ()


@item('contact_item', 'rockyhelmet')
def rocky_helmet(log, user, target, env, players, damage):
    emit(log, actor=user, event='rockyhelmet', target=target, players=players)
    damage(log, user, env, players, 0, perc=1 / 6)


@item('after_move_damage', 'lifeorb')
def life_orb_recoil(log, user, env, players, damage):
    damage(log, user, env, players, perc=1 / 10)


@item('after_move_heal', 'shellbell')
def shell_bell(log, user, env, players, total_damage, heal):
    emit(log, actor=user, event='shellbell', players=players)
    heal(log, user, env, players, total_damage / 8)
