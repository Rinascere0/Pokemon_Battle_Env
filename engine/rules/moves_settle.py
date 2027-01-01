"""Settle-side move handlers registered on multi-point move hooks (stage 5, batch 5g-1 + R1/41).

Covers all named settle-side move handlers across ``Utils.resolve_move``, ``Utils.move_hits``,
``Utils.move_after_hit``, ``Utils.effect_move``, and ``Utils.check_useful``.
"""
from engine.events import emit
from engine.hooks import ABILITY_HOOKS, ask, move
from engine.rules.items import NATURE_GIFT, is_unremovable


# ---- before_turn (Utils.open_turn, start of turn before moves)

@move('before_turn', 'focuspunch')
def focus_punch_prepare(log, user, players):
    user.focus_punch = True
    emit(log, actor=user, event='focuspunch', players=players)


# ---- move_type (Utils.resolve_move)

@move('move_type', 'weatherball')
def weather_ball(env, user, sk_type, power):
    if env.weather == 'hail':
        sk_type = 'Ice'
    elif env.weather in ('sunnyday', 'desolateland'):
        sk_type = 'Fire'
    elif env.weather in ('RainDance', 'primordialsea'):
        sk_type = 'Water'
    elif env.weather == 'Sandstorm':
        sk_type = 'Rock'
    if sk_type != 'Normal':
        power = 100
    return sk_type, power


@move('move_type', 'naturalgift')
def natural_gift_type(env, user, sk_type, power):
    if user.item in NATURE_GIFT:
        real_move = NATURE_GIFT[user.item]
        return real_move['attr'], real_move['pow']
    return sk_type, power


# ---- before_move_use (Utils.resolve_move, right after 'use' announcement)

@move('before_move_use', 'burnup')
def burn_up_check(log, user):
    if 'Fire' not in user.attr:
        emit(log, event='fail')
        return True
    return False


# ---- before_move_gate (Utils.resolve_move, after Quick Guard / Psychic Terrain)

@move('before_move_gate', 'naturalgift')
def natural_gift_gate(log, user, target, env, players, last, transpose, use_item):
    if user.item not in NATURE_GIFT:
        emit(log, event='fail')
        return True
    use_item(log, user, env, players)
    return False


@move('before_move_gate', 'sleeptalk')
def sleep_talk_gate(log, user, target, env, players, last, transpose, use_item):
    if user.status != 'slp':
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'snore')
def snore_gate(log, user, target, env, players, last, transpose, use_item):
    if user.status != 'slp':
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'focuspunch')
def focus_punch_gate(log, user, target, env, players, last, transpose, use_item):
    if not user.focus_punch:
        emit(log, actor=user, event='lost_focus', players=players)
        return True
    user.focus_punch = False
    return False


@move('before_move_gate', 'splash')
def splash_gate(log, user, target, env, players, last, transpose, use_item):
    emit(log, event='splash')
    return True


@move('before_move_gate', 'celebrate')
@move('before_move_gate', 'happyhour')
def no_effect_gate(log, user, target, env, players, last, transpose, use_item):
    return True


@move('before_move_gate', 'transform')
def transform_gate(log, user, target, env, players, last, transpose, use_item):
    transpose(log, user, env, players, target)
    return True


@move('before_move_gate', 'fakeout')
@move('before_move_gate', 'firstimpression')
@move('before_move_gate', 'matblock')
def first_turn_only_gate(log, user, target, env, players, last, transpose, use_item):
    if not user.switch_on:
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'electrify')
def electrify_gate(log, user, target, env, players, last, transpose, use_item):
    if last:
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'helpinghand')
def helping_hand_gate(log, user, target, env, players, last, transpose, use_item):
    # Doubles-only move (target: adjacentAlly): always fails in Singles
    emit(log, event='fail')
    return True


@move('before_move_gate', 'bide')
def bide_gate(log, user, target, env, players, last, transpose, use_item):
    if user.vstatus['bide'] == 0:
        user.vstatus['bide'] = 3
        user.bide_damage = 0
        user.set_lock('Bide')
        emit(log, actor=user, event='bide', players=players)
        return 'hold'
    if user.vstatus['bide'] > 1:
        emit(log, actor=user, event='+bide', players=players)
        return 'hold'
    user.vstatus['bide'] = 0
    user.set_lock()
    if user.bide_damage <= 0:
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'suckerpunch')
def sucker_punch_gate(log, user, target, env, players, last, transpose, use_item):
    if last or target.next_move and target.next_move['category'] == 'Status':
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'batonpass')
@move('before_move_gate', 'healingwish')
@move('before_move_gate', 'lunardance')
def need_bench_gate(log, user, target, env, players, last, transpose, use_item):
    if sum(players[user.pid].alive) <= 1:
        emit(log, event='fail')
        return True
    return False


@move('before_move_gate', 'destinybond')
def destiny_bond_gate(log, user, target, env, players, last, transpose, use_item):
    if user.vstatus['destinybond']:
        user.vstatus['destinybond'] = 0
        emit(log, event='fail')
        return True
    return False


# ---- before_hit_effect (Utils.move_hits, on Hit before effect_move)

@move('before_hit_effect', 'mindblown')
def mind_blown_recoil(log, user, env, players, damage):
    damage(log, user, env, players, perc=1 / 2)


# ---- on_miss (Utils.move_hits, when useful != Hit without break)

@move('on_miss', 'jumpkick')
@move('on_miss', 'highjumpkick')
def crash_on_miss(log, user, env, players, damage):
    if not ask(ABILITY_HOOKS, 'before_damage', user.ability, None):
        emit(log, actor=user, event='drop', players=players)
        damage(log, user, env, players, 0, 1 / 2)


@move('on_miss', 'bide')
def bide_clear_on_miss(log, user, env, players, damage):
    user.bide_damage = 0


# ---- break_protect (Utils.check_useful, inside protect check)

@move('break_protect', 'feint')
def feint_break_protect(log, user, target, players):
    emit(log, actor=user, event='feint', target=target, players=players)
    target.vstatus[target.protect_move] = 0
    return True


# ---- before_hits (Utils.effect_move, before damage loop)

@move('before_hits', 'rollout')
@move('before_hits', 'iceball')
def rollout_start_lock(log, user, target, env, players, move):
    user.set_lock(move['name'])


@move('before_hits', 'psychicfangs')
@move('before_hits', 'brickbreak')
def break_walls(log, user, target, env, players, move):
    target_sidecond = env.get_sidecond(target)
    for wall in ('lightscreen', 'reflect', 'auroraveil'):
        if target_sidecond[wall]:
            emit(log, actor=players[target.pid], event='--' + wall)
        target_sidecond[wall] = 0


# ---- hit_count (Utils.effect_move via engine/effects/attack.py)

@move('hit_count', 'watershuriken')
def water_shuriken_hits(user):
    if user.name == 'Greninja-Ash':
        return 3
    return None


# ---- hit_powers (Utils.effect_move)

@move('hit_powers', 'beatup')
def beat_up_hit_powers(user, players):
    return [5 + ally.sp['atk'] // 10 for ally in players[user.pid].pkms if ally.alive and not ally.status]


# ---- on_hit (Utils.effect_move, inside damage loop when dmg >= 0)

@move('on_hit', 'thousandwaves')
@move('on_hit', 'anchorshot')
@move('on_hit', 'spiritshackle')
def trap_on_hit(log, user, target, env, players, add_vstate, cure_status, lose_item):
    add_vstate(log, target, env, players, 'cantescape')


@move('on_hit', 'hiddenpowerfire')
@move('on_hit', 'scald')
@move('on_hit', 'steameruption')
def thaw_on_hit(log, user, target, env, players, add_vstate, cure_status, lose_item):
    cure_status(log, target, env, players, 'frz')


@move('on_hit', 'knockoff')
def knock_off_on_hit(log, user, target, env, players, add_vstate, cure_status, lose_item):
    if target and target.alive and target.base_item:
        item = lose_item(log, target, env, players, source=user)
        if item:
            emit(log, actor=user, event='knockoff', target=target, val=item, players=players)


@move('on_hit', 'thief')
@move('on_hit', 'covet')
def steal_on_hit(log, user, target, env, players, add_vstate, cure_status, lose_item):
    if user.alive and not user.base_item and target and target.base_item:
        if is_unremovable(target.base_item, user.name):
            return
        item = lose_item(log, target, env, players, source=user)
        if item:
            emit(log, actor=user, event='steal', target=target, val=item, players=players)
            lose_item(log, user, env, players, item)


# ---- secondary_effect (Utils.effect_move via engine/effects/attack.py)

@move('secondary_effect', 'triattack')
def tri_attack_secondary(log, user, sec_target, env, players, *, add_status, roll_int):
    status = roll_int(0, 2)
    if status == 0:
        add_status(log, sec_target, env, players, 'par', user)
    elif status == 1:
        add_status(log, sec_target, env, players, 'brn', user)
    else:
        add_status(log, sec_target, env, players, 'frz', user)


# ---- after_attack (Utils.effect_move, after Life Orb / Shell Bell)

@move('after_attack', 'outrage')
@move('after_attack', 'petaldance')
@move('after_attack', 'thrash')
def rampage_after_attack(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    user.set_lock(move['name'])
    if user.lock_round >= 2 and (user.lock_round >= 3 or toss(0, 1) < 0.5):
        add_vstate(log, user, env, players, 'confusion')
        user.set_lock()


@move('after_attack', 'uproar')
def uproar_after_attack(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    if not user.vstatus['uproar']:
        user.vstatus['uproar'] = 3
        for pkm in (user, target):
            if pkm.alive and pkm.status == 'slp':
                cure_status(log, pkm, env, players, 'slp')
                pkm.vstatus['nightmare'] = 0
    user.set_lock(move['name'])


@move('after_attack', 'rollout')
@move('after_attack', 'iceball')
def rollout_end_lock(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    if user.lock_round == 5:
        user.set_lock()


@move('after_attack', 'tripleaxel')
@move('after_attack', 'triplekick')
def triple_multi_count(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    user.multi_count += 1


@move('after_attack', 'rapidspin')
def rapid_spin_clear(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    env.clear_field(players[user.pid], type='spike', log=log)


@move('after_attack', 'genesissupernova')
def genesis_supernova_terrain(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    env.set_terrain('psychicterrain', user.item, log)


@move('after_attack', 'clangoroussoulblaze')
def clangorous_soulblaze_boost(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    if user.alive and boost is not None:
        for stat in ('atk', 'def', 'spa', 'spd', 'spe'):
            boost(log, user, env, players, stat, 1)


@move('after_attack', 'plasmafists')
def plasma_fists_ion_deluge(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    env.set_pseudo_weather('iondeluge', log)


@move('after_attack', 'bide')
def bide_clear_after_attack(log, user, target, env, players, move, *, add_vstate, cure_status, change_type, lose_item, toss, boost=None):
    user.bide_damage = 0


# ---- after_attack_item (Utils.effect_move, after Shell Bell)

@move('after_attack_item', 'burnup')
def burn_up_remove_type(log, user, target, env, players, change_type, lose_item):
    change_type(log, user, env, players, attr='Fire', add=-1)


@move('after_attack_item', 'incinerate')
def incinerate_burn_item(log, user, target, env, players, change_type, lose_item):
    if target.item and ('Berry' in target.item or 'Gem' in target.item):
        item = lose_item(log, target, env, players, source=user)
        if item:
            # what burned is told (pending issue 139): "burnitem" makes text and names the item
            emit(log, actor=target, event='burnitem', val=item, players=players)


# ---- after_hit_switch (Utils.move_after_hit)

@move('after_hit_switch', 'uturn')
@move('after_hit_switch', 'voltswitch')
def pivot_after_hit():
    return 'pivot'


@move('after_hit_switch', 'batonpass')
def baton_pass_after_hit():
    return 'baton'


@move('after_hit_switch', 'dragontail')
@move('after_hit_switch', 'circlethrow')
def phaze_after_hit():
    return 'phaze'
