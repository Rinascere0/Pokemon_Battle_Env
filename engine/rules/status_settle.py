"""What major and volatile statuses do at settlement, in the order their callers ask."""

import math

from data.rules.gen7 import CONFUSION_SELF_HIT
from engine.events import emit
from engine.hooks import ABILITY_HOOKS, ask, status, volatile
from engine.rules.moves import ENCORE_FAIL_MOVES

from engine.ids import logType



@volatile('before_status', 'substitute')
def substitute_blocks_status(pkm, user):
    return pkm.vstatus['substitute'] and user


@volatile('before_status', 'uproar')
def uproar_blocks_sleep(log, pkm, players):
    foe = players[1 - pkm.pid].get_pivot()
    if any(mon and mon.vstatus['uproar'] for mon in (pkm, foe)):
        emit(log, actor=pkm, event='+uproar', players=players)
        return True
    return False


@volatile('before_volatile_guard', 'substitute')
def substitute_blocks_volatile(pkm, key, kept_off):
    return pkm.vstatus['substitute'] and key in kept_off()


@volatile('before_volatile', 'confusion')
def apply_confusion(row, draw, **_):
    return draw(*row.drawn_from()), ''


@volatile('before_volatile', 'attract')
def apply_attract(pkm, user, row, **_):
    if user and user.alive and pkm.gender in ('M', 'F') and user.gender in ('M', 'F') and pkm.gender != user.gender:
        pkm.attract_user = user
        return row.turns, ''
    return False


@volatile('before_volatile', 'taunt')
def apply_taunt(pkm, turn, **_):
    # Gen 7: 3 turns if target will still move this turn (or switched in); 4 if target already acted this turn
    return turn + (1 if not pkm.turn and pkm.next_move is not None else 0), ''


@volatile('before_volatile', 'yawn')
def apply_yawn(turn, sleep_blocked=None, **_):
    if sleep_blocked is not None and sleep_blocked():
        return False
    return turn, ''


@volatile('end_of_turn', 'yawn')
def yawn_at_end_of_turn(log, pkm, env, players, add_status):
    if pkm.alive and not pkm.status:
        add_status(log, pkm, env, players, 'slp')


@volatile('before_volatile', 'nightmare')
def apply_nightmare(pkm, row, **_):
    if pkm.status == 'slp':  # pending issue 1 fixed: the status code compared by name
        return row.turns, ''
    return False


@volatile('end_of_turn', 'nightmare')
def nightmare_at_end_of_turn(log, pkm, env, players, damage):
    # pending issue 1 fixed: a quarter of max HP while the bearer sleeps; awake, it ends.  A Magic Guard
    # keeps the toll off (the funnel already did); the line is kept off with it (the user's word 2026-12-22)
    if pkm.status == 'slp' and pkm.alive:
        if not ask(ABILITY_HOOKS, 'before_damage', pkm.ability, None):
            emit(log, actor=pkm, event='+nightmare', players=players)
            damage(log, pkm, env, players, perc=1 / 4)
        return
    pkm.vstatus['nightmare'] = 0


@volatile('before_volatile', 'banefulbunker')
@volatile('before_volatile', 'kingsshield')
@volatile('before_volatile', 'protect')
@volatile('before_volatile', 'spikyshield')
@volatile('before_volatile', 'endure')
def apply_protection(pkm, row, toss, tell, turn, **_):
    if toss(0, 1) >= math.pow(1 / 3, pkm.protect_turn):
        pkm.protect_turn = 0
        tell('fail')
        return False
    pkm.protect_turn += 1
    if row.key != 'endure':
        pkm.protect_move = row.key
    return turn, ''


@volatile('before_volatile', 'partiallytrapped')
def apply_binding(pkm, user, row, draw, **_):
    turn = draw(*row.drawn_from())
    trap_move = user.next_move['name']
    pkm.trap_move = trap_move
    pkm.trap_user = user
    return turn, trap_move


@volatile('before_volatile', 'substitute')
def apply_substitute(log, pkm, env, players, damage, **_):
    if pkm.HP > pkm.maxHP / 4:
        damage(log, pkm, env, players, perc=1 / 4)
        return pkm.maxHP / 4, ''
    emit(log, actor=pkm, event='--substitute', players=players)
    return True


@volatile('before_volatile', 'disable')
def apply_disable(pkm, row, **_):
    pkm.disable_move = pkm.last_move
    return row.turns, ''


@volatile('before_volatile', 'encore')
def apply_encore(pkm, row, **_):
    if not pkm.last_move or pkm.last_move in ENCORE_FAIL_MOVES or pkm.last_move not in pkm.moves:
        return False
    if pkm.pp[pkm.moves.index(pkm.last_move)] <= 0:
        return False
    pkm.encore_move = pkm.last_move
    return row.turns + (0 if pkm.turn else 1), ''


@volatile('before_move', 'mustrecharge')
def recharge_stops_move(log, user, players):
    emit(log, actor=user, event='+mustrecharge', players=players)
    user.vstatus['mustrecharge'] = 0
    return True


@volatile('before_move', 'encore')
def encore_overrides_move(user, move):
    target_name = user.encore_move
    if not target_name:
        return None
    if target_name not in user.moves or user.pp[user.moves.index(target_name)] <= 0:
        user.vstatus['encore'] = 0
        user.encore_move = None
        return None
    if move['name'] != target_name and move.get('origin_name') != target_name:
        return user.move_infos[user.moves.index(target_name)]
    return None


@volatile('before_move', 'flinch')
def flinch_stops_move(log, user, players):
    emit(log, actor=user, event='+flinch', players=players)


# resolve_move historically checks object identity for these keys. Keep that behavior for callers
# that supply an equal string from outside the engine.
SLEEP, FREEZE, PARALYSIS = 'slp', 'frz', 'par'


@status('before_move', 'slp')
def before_sleep_move(log, user, move, env, players, choose_move, toss, sleep_step=1):
    if user.status is not SLEEP:
        return
    if sleep_step > 1:
        user.status_turn = max(0, user.status_turn - (sleep_step - 1))
    if user.status_turn > 0:
        emit(log, actor=user, event='+slp', players=players)
        user.status_turn -= 1
        if move.get('sleepUsable'):
            if move['name'] == 'Sleep Talk':
                emit(log, actor=user, event='use', val='Sleep Talk', players=players)
                called = choose_move(log, user, env, players, neq='Sleep Talk')
                return 'fail' if called is None else called
            return None
        return False
    emit(log, actor=user, event='-slp', players=players)
    user.status = None
    user.vstatus['nightmare'] = 0


@status('before_move', 'frz')
def before_frozen_move(log, user, move, env, players, choose_move, toss, sleep_step=1):
    if user.status is not FREEZE:
        return
    if move['name'] in ('Fusion Flare', 'Flare Blitz', 'Flame Wheel', 'Scald', 'Steam Eruption', 'Burn Up', 'Sacred Fire'):
        emit(log, actor=user, event='-frz', players=players)
        user.status = None
        return
    if toss(0, 1) <= 0.2:
        emit(log, actor=user, event='-frz', players=players)
        user.status = None
    else:
        emit(log, actor=user, event='+frz', players=players)
        return False


@status('before_move', 'par')
def before_paralyzed_move(log, user, move, env, players, choose_move, toss, sleep_step=1):
    if user.status is PARALYSIS and toss(0, 1) <= 0.25:
        emit(log, actor=user, event='+par', players=players)
        return False


@volatile('before_move', 'confusion')
def confusion_stops_move(log, user, target, env, players, toss, self_hit):
    user.vstatus['confusion'] -= 1
    if user.vstatus['confusion'] <= 0:
        user.vstatus['confusion'] = 0
        emit(log, actor=user, event='-confusion', players=players)
        return False
    if toss(0, 1) <= CONFUSION_SELF_HIT:
        emit(log, actor=user, event='+confusion', players=players)
        self_hit(user, target, env, players)
        return True
    return False


@volatile('before_move', 'attract')
def attract_stops_move(log, user, target, players, toss):
    if user.attract_user is not None and (not user.attract_user.alive or user.attract_user is not target):
        user.vstatus['attract'] = 0
        user.attract_user = None
        return False
    if toss(0, 1) < 0.5:
        emit(log, actor=user, event='+attract', players=players)
        return True
    return False


@volatile('before_move', 'taunt')
def taunt_stops_move(log, user, move, z_move, players):
    if move['category'] == 'Status' and not z_move:
        emit(log, actor=user, event='+taunt', val=move['name'], players=players)
        return True
    return False


@volatile('before_move', 'healblock')
def heal_block_stops_move(log, user, move, players):
    if 'heal' in move['flags']:
        emit(log, actor=user, event='+healblock', val=move['name'], players=players)
        return True
    return False


@volatile('before_heal', 'healblock')
def heal_block_prevents_heal(log, pkm, players, move=False, drain=False, blockable=False):
    if move or drain or blockable:
        emit(log, actor=pkm, event='+healblock_heal', players=players)
        return True
    return False


@volatile('before_move', 'powder')
def powder_blocks_fire(log, user, move, env, players, damage):
    if move['type'] == 'Fire':
        emit(log, actor=user, event='+powder', players=players)
        damage(log, user, env, players, perc=1 / 4)
        return True
    return False


@volatile('before_move', 'snatch')
def snatch_steals_move(log, user, target, move, players):
    if 'snatch' in move['flags']:
        target.vstatus['snatch'] = 0
        emit(log, actor=target, event='+snatch', target=user, players=players)
        return True
    return False


@volatile('before_forced_switch', 'ingrain')
def ingrain_blocks_phaze(log, pkm, players):
    emit(log, actor=pkm, event='+ingrain_anchor', players=players)
    return True


@volatile('protect_contact', 'banefulbunker')
def bunker_contact(log, user, env, players, add_status, damage, boost):
    add_status(log, user, env, players, 'psn', user)


@volatile('protect_contact', 'spikyshield')
def spikes_contact(log, user, env, players, add_status, damage, boost):
    damage(log, user, env, players, perc=1 / 8)


@volatile('protect_contact', 'kingsshield')
def shield_contact(log, user, env, players, add_status, damage, boost):
    boost(log, user, env, players, 'atk', -1)


@volatile('end_of_turn', 'partiallytrapped')
def binding_at_end_of_turn(log, pkm, env, players, target, damage):
    if not target.alive or target is not pkm.trap_user:
        pkm.trap_move = None
        pkm.trap_user = None
        pkm.vstatus['partiallytrapped'] = 0
    else:
        if not ask(ABILITY_HOOKS, 'before_damage', pkm.ability, None):
            emit(log, actor=pkm, event='+partiallytrapped', val=pkm.trap_move, players=players)
            damage(log, pkm, env, players, perc=1 / 8)


@volatile('end_of_turn', 'curse')
def curse_at_end_of_turn(log, pkm, env, players, damage):
    if pkm.alive and not ask(ABILITY_HOOKS, 'before_damage', pkm.ability, None):
        emit(log, actor=pkm, event='+curse', players=players)
        damage(log, pkm, env, players, perc=1 / 4)


@volatile('end_of_turn', 'ingrain')
def ingrain_at_end_of_turn(log, pkm, env, players, heal):
    if pkm.alive and pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event='+ingrain', players=players)
        heal(log, pkm, env, players, perc=1 / 16, drain=True)


@volatile('end_of_turn', 'aquaring')
def aqua_ring_at_end_of_turn(log, pkm, env, players, heal):
    if pkm.alive and pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event='+aquaring', players=players)
        heal(log, pkm, env, players, perc=1 / 16, drain=True)
