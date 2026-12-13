"""What major and volatile statuses do at settlement, in the order their callers ask."""

import math

from data.rules.gen7 import CONFUSION_SELF_HIT
from engine.events import emit
from engine.hooks import status, volatile
from lib.const import logType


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
    if pkm.gender and user.gender and pkm.gender != user.gender:
        return row.turns, ''
    return False


@volatile('before_volatile', 'nightmare')
def apply_nightmare(pkm, row, **_):
    if pkm.status == 'slp':  # pending issue 1 fixed: the status code compared by name
        return row.turns, ''
    return False


@volatile('end_of_turn', 'nightmare')
def nightmare_at_end_of_turn(log, pkm, env, players, damage):
    # pending issue 1 fixed: a quarter of max HP while the bearer sleeps; awake, it ends
    if pkm.status == 'slp' and pkm.alive:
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
    pkm.lock_move = pkm.last_move
    return row.turns, ''


@volatile('before_move', 'flinch')
def flinch_stops_move(log, user, players):
    emit(log, actor=user, event='+flinch', players=players)


# resolve_move historically checks object identity for these keys. Keep that behavior for callers
# that supply an equal string from outside the engine.
SLEEP, FREEZE, PARALYSIS = 'slp', 'frz', 'par'


@status('before_move', 'slp')
def before_sleep_move(log, user, move, env, players, choose_move, toss):
    if user.status is not SLEEP:
        return
    if user.status_turn > 0:
        emit(log, actor=user, event='+slp', players=players)
        user.status_turn -= 1
        if move['name'] == 'Sleep Talk':
            emit(log, actor=user, event='use', val='Sleep Talk', players=players)
            return choose_move(log, user, env, players, neq='Sleep Talk')
        return False
    emit(log, actor=user, event='-slp', players=players)
    user.status = None
    user.vstatus['nightmare'] = 0


@status('before_move', 'frz')
def before_frozen_move(log, user, move, env, players, choose_move, toss):
    if user.status is not FREEZE:
        return
    if move['name'] in ('Fusion Flare', 'Flare Blitz', 'Flame Wheel', 'Scald', 'Steam Eruption', 'Burn Up', 'Sacred Fire'):
        emit(log, actor=user, event='-frz', players=players)
    if toss(0, 1) <= 0.2:
        emit(log, actor=user, event='-frz', players=players)
        user.status = None
    else:
        emit(log, actor=user, event='+frz', players=players)
        return False


@status('before_move', 'par')
def before_paralyzed_move(log, user, move, env, players, choose_move, toss):
    if user.status is PARALYSIS and toss(0, 1) <= 0.25:
        emit(log, actor=user, event='+par', players=players)
        return False


@volatile('before_move', 'confusion')
def confusion_stops_move(log, user, target, env, players, toss, self_hit):
    if toss(0, 1) <= CONFUSION_SELF_HIT:
        emit(log, actor=user, event='+confusion', players=players)
        self_hit(user, target, env, players)
        return True
    return False


@volatile('before_move', 'taunt')
def taunt_stops_move(log, user, move, z_move, players):
    if move['category'] == 'Status' and not z_move:
        emit(log, actor=user, event='+taunt', val=move['name'], players=players)
        return True
    return False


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
        emit(log, actor=pkm, event='+partiallytrapped', val=pkm.trap_move, players=players)
        damage(log, pkm, env, players, perc=1 / 8)
