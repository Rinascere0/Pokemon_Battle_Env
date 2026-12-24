"""What happens to one Pokemon: damage, healing, statuses, stat stages, items, forms, coming in and going
out, the end of a turn.

These were methods of ``engine.pokemon.Pokemon``, and reached the log, the field and its seat through
``self.log``, ``self.env`` and ``self.player``.  They are functions now, and a Pokemon holds none of that
(stage 2g of the refactor).  Every one starts the same way: ``(log, pkm, env, players)`` -- the log, the
Pokemon, the field and the two seats --, then what the rule took before.  A Pokemon knows where it sits as
two values, ``pid`` (its seat) and ``pkm_id`` (its place in the team); its seat is looked up among ``players``
by ``pid``, so ``players`` is the pair of seats as the engine keeps it, seat 0 first (never the order in
which the answers of a turn came in).  The rule object (``engine.utils.Utils``) calls these, and so do the
seats, the step of the field and the simulations of the strategy AI, each with the log, the field and the
seats of the battle it plays.

A Pokemon is told of in an event by where it sits, and the name of its seat is the seat's: whatever tells
of a Pokemon gives ``emit`` the seats too (``engine.events``).
"""
import copy

from data.pokedex import pokedex
from engine import hooks, legality, queries
from engine.events import emit
from engine.rules import items, moves as moves_table, statuses, volatiles

from engine.ids import full_stat, full_status, logType
from engine.rules.moves import PROTECT_MOVES as protect_moves


from data.keys import dex_key
from data.stats import gen_stats
from engine.queries import get_attr_fac, imm_ground, imm_poison



def set_ability(log, pkm, env, players, move=None, sub=None, entering=False):
    if (hooks.ask(hooks.ABILITY_HOOKS, 'before_ability_replaced', pkm.ability, move, False)
            or hooks.ask(hooks.ABILITY_HOOKS, 'before_ability_replaced', sub, move, True)):
        return False

    temp = pkm.current_ability
    was_active = pkm.ability == temp
    pkm.current_ability = sub
    pkm.ability = queries.ability_in_force(pkm, env=env)
    pkm.truant_loaf = False
    # TODO: Moldbreak?
    if not entering:
        changed = hooks.ABILITY_HOOKS['ability_replaced']
        if was_active and temp in changed:
            changed[temp](log, pkm, env, players, -1)
        if pkm.ability == sub and sub in changed:
            changed[sub](log, pkm, env, players, 1)
    emit(log, actor=pkm, event='change_ability', val=sub, players=players)
    return temp


# for aegislash
def stance_change(log, pkm, env, players):
    if pkm.name == 'Aegislash':
        target = 'Aegislash-Blade'
    else:
        target = 'Aegislash'
    emit(log, actor=pkm, event='Stance Change', type=logType.ability, players=players)
    emit(log, actor=pkm, event='self_transform', val=target, players=players)
    pkm.name = target
    pkm_info = pokedex[target.replace('-', '').lower()]
    pkm.sp = pkm_info['baseStats']
    pkm.base_attr = pkm_info['types']
    pkm.attr = list(pkm.base_attr)
    pkm.base_weight = pkm_info['weightkg']

    # state
    pkm.base_stats = gen_stats(pkm.sp, pkm.evs, pkm.ivs, pkm.lv, pkm.nature)
    pkm.stats = pkm.base_stats.copy()


# for ditto
def transpose(log, pkm, env, players, target, entering=False):
    pkm.transform = True
    emit(log, actor=pkm, event='transform', target=target, players=players)
    pkm.base_info = {
        'stats': pkm.stats,
        'gender': pkm.gender,
        'lv': pkm.lv,
        'nature': pkm.nature,
        'weight': pkm.base_weight,
        'moves': pkm.moves,
        'move_infos': pkm.move_infos,
        'pp': pkm.pp,
        'maxpp': pkm.maxpp,
    }

    pkm.name = target.name
    pkm.gender = target.gender
    pkm.stats = target.stats.copy()
    pkm.stat_lv = target.stat_lv.copy()
    pkm.attr = list(target.attr)
    set_ability(log, pkm, env, players, move=None, sub=target.current_ability, entering=entering)
    pkm.lv = target.lv
    pkm.nature = target.nature
    pkm.base_weight = target.base_weight
    pkm.moves = list(target.moves)
    pkm.move_infos = list(target.move_infos)
    pkm.pp = [5] * len(target.moves)
    pkm.maxpp = [5] * len(target.moves)


def bond_evolve(log, pkm, env, players):
    if pkm.name == 'Greninja':
        emit(log, actor=pkm, event='Battle Bond', type=logType.ability, players=players)
        emit(log, actor=pkm, event='self_transform', val='Greninja-Ash', players=players)
        pkm.name = 'Greninja-Ash'
        pkm.base_name = pkm.name
        pkm_info = pokedex['greninjaash']
        pkm.sp = pkm_info['baseStats']
        pkm.base_attr = pkm_info['types']
        pkm.attr = list(pkm.base_attr)
        pkm.base_weight = pkm_info['weightkg']

        # state
        pkm.base_stats = gen_stats(pkm.sp, pkm.evs, pkm.ivs, pkm.lv, pkm.nature)
        pkm.stats = pkm.base_stats.copy()


def mega_evolve(log, pkm, env, players):
    mega_name = pkm.name + '-Mega'
    stone = pkm.base_item or pkm.item or ''     # item is blanked by Magic Room, Klutz and Embargo
    if stone.endswith('X'):
        mega_name = mega_name + '-X'
    elif stone.endswith('Y'):
        mega_name = mega_name + '-Y'
    emit(log, actor=pkm, event='mega', val=mega_name, players=players)
    pkm.name = mega_name
    pkm.base_name = mega_name
    pkm_info = pokedex[dex_key(pkm.name)]
    old_ability = pkm.current_ability
    was_active = pkm.ability == old_ability
    new_ability = pkm_info['abilities']['0']
    changed = hooks.ABILITY_HOOKS['ability_replaced']
    if was_active and old_ability in changed:
        changed[old_ability](log, pkm, env, players, -1)
    pkm.base_ability = new_ability
    pkm.current_ability = new_ability
    pkm.ability = queries.ability_in_force(pkm, env=env)
    pkm.truant_loaf = False

    pkm.sp = pkm_info['baseStats']
    pkm.base_attr = pkm_info['types']
    pkm.attr = list(pkm.base_attr)
    pkm.base_weight = pkm_info['weightkg']

    # stat
    pkm.base_stats = gen_stats(pkm.sp, pkm.evs, pkm.ivs, pkm.lv, pkm.nature)
    pkm.stats = pkm.base_stats.copy()
    pkm.activate = True


def use_item(log, pkm, env, players, add_log=True, allies=()):
    if add_log:
        emit(log, actor=pkm, event='use_item', val=pkm.item, players=players)
    pkm.used_item = pkm.item
    pkm.base_item = None
    pkm.item = None
    hooks.ask(hooks.ABILITY_HOOKS, 'item_used_or_lost', pkm.ability, pkm)
    for holder in allies:
        if holder is not pkm and holder.alive and holder.ability:
            hooks.ask(hooks.ABILITY_HOOKS, 'ally_item_used', holder.ability,
                      log, pkm, holder, env, players, lose_item)


def lose_item(log, pkm, env, players, sub=None, source=None):
    if pkm.base_item and items.is_unremovable(pkm.base_item, pkm.name):
        return False
    if sub and items.is_unremovable(sub, pkm.name):
        return False
    if source is not None and source is not pkm and pkm.base_item and queries.keeps_item(pkm):
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        return False

    temp = pkm.base_item
    pkm.choice_move = None
    if sub:
        pkm.base_item = sub
        pkm.item = sub
        emit(log, actor=pkm, event='obtain', val=sub, players=players)
    else:
        pkm.base_item = None
        pkm.item = None
        hooks.ask(hooks.ABILITY_HOOKS, 'item_used_or_lost', pkm.ability, pkm)
    return temp


def add_future(log, pkm, env, players, user, sk_name):
    slot = env.get_slotcond(pkm)
    if slot['future'] is not None:
        return False
    slot['future'] = {'turn': 3, 'move': sk_name, 'user_pid': user.pid, 'user_id': user.pkm_id}
    emit(log, actor=user, event='predict', players=players)
    return True


def faint(log, pkm, env, players):
    if pkm.alive:
        before_switch = hooks.ABILITY_HOOKS['before_switch_out'].get(pkm.ability)
        if before_switch is not None:
            before_switch(log, pkm, env, players)
    pkm.can_switch = True
    pkm.can_gen_move = True
    pkm.truant_loaf = False
    players[pkm.pid].faint(pkm.pkm_id)
    pkm.alive = False
    pkm.turn = False
    # Clear active volatile statuses and per-stay bindings on faint (pending issue 137)
    for vs, val in pkm.vstatus.items():
        if val:
            pkm.vstatus[vs] = 0
    pkm.encore_move = None
    pkm.attract_user = None
    pkm.trap_move = None
    pkm.trap_user = None
    pkm.lock_move = None
    pkm.lock_round = 0
    pkm.disable_move = None
    pkm.charge = None
    pkm.charge_round = 0
    pkm.off_field = None
    pkm.focus_punch = False
    pkm.perish_count = 0
    pkm.bide_damage = 0
    opp_player = players[1 - pkm.pid]
    if opp_player.pivot >= 0:
        opp = opp_player.get_pivot()
        if opp.attract_user is pkm:
            opp.vstatus['attract'] = 0
            opp.attract_user = None
    emit(log, actor=pkm, event='faint', players=players)


def sacrifice(log, pkm, env, players):
    """Unconditional self-KO (Healing Wish, Lunar Dance): ignores Magic Guard, Focus Sash and Endure."""
    if not pkm.alive:
        return
    emit(log, actor=pkm, event='lost', val=round(pkm.HP / pkm.maxHP * 100, 1), players=players)
    pkm.HP = 0
    faint(log, pkm, env, players)
    foe_pivot = players[1 - pkm.pid].get_pivot()
    if foe_pivot and foe_pivot.alive:
        hooks.ask(hooks.ABILITY_HOOKS, 'after_opponent_faints', foe_pivot.ability,
                  log, foe_pivot, env, players, boost)


def cure_status(log, pkm, env, players, status=None):
    if pkm.status and (not status or pkm.status == status):
        emit(log, actor=pkm, event='-status', val=pkm.status, players=players)
        pkm.status = None


def cure_vstatus(log, pkm, env, players, vs):
    emit(log, actor=pkm, event='-vstatus', val=vs, players=players)
    pkm.vstatus[vs] = 0
    if vs == 'encore':
        pkm.encore_move = None
    elif vs == 'attract':
        pkm.attract_user = None


def _sleep_blocked(log, pkm, env, players, bypass_sub=False):
    if pkm.status:
        return True
    if hooks.ask_field('before_status', env, ('terrain',), log=log, pkm=pkm, players=players,
                       status='slp', imm_ground=imm_ground):
        return True
    if hooks.ask_side('before_status', env, pkm, log=log, pkm=pkm, players=players, bypass_sub=bypass_sub):
        return True
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_field_status', pkm.ability, log, pkm, env, players):
        return True
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_status', pkm.ability, log, pkm, players, 'slp'):
        return True
    if hooks.ask(hooks.VOLATILE_HOOKS, 'before_status', 'uproar', log, pkm, players):
        return True
    return False


# TODO: Differ between return True and Nolog
def add_status(log, pkm, env, players, status, user=None, fixed_turns=None, replace=False, self_inflicted=False):
    if not pkm.alive:
        return False
    if hooks.ask(hooks.VOLATILE_HOOKS, 'before_status', 'substitute', pkm, user):
        return False
    if hooks.ask_field('before_status', env, ('terrain',), log=log, pkm=pkm, players=players,
                       status=status, imm_ground=imm_ground):
        return False
    bypass_sub = bool(user and user is not pkm and hooks.ask(hooks.ABILITY_HOOKS, 'bypass_substitute', user.ability))
    if not self_inflicted and hooks.ask_side('before_status', env, pkm, log=log, pkm=pkm, players=players,
                                             bypass_sub=bypass_sub):
        return False
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_field_status', pkm.ability, log, pkm, env, players):
        return False
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_status', pkm.ability, log, pkm, players, status):
        return False
    if status == 'slp' and hooks.ask(hooks.VOLATILE_HOOKS, 'before_status', 'uproar', log, pkm, players):
        return False
    # the types a status cannot touch (the Fire type is not burned, Poison and Steel are not poisoned): the
    # status's row in engine/rules/statuses.py
    kept_off = statuses.STATUSES[status].immune_types if status in statuses.STATUSES else ()
    if set(kept_off).intersection(pkm.attr):
        if not (user and user is not pkm and user.ability
                and hooks.ask(hooks.ABILITY_HOOKS, 'bypass_status_immunity', user.ability, status)):
            return False
    if hooks.ask(hooks.ABILITY_HOOKS, 'after_status_type', pkm.ability, log, pkm, players, status):
        return False

    if not pkm.status or replace:
        pkm.status = status
        emit(log, actor=pkm, event='status', val=full_status[pkm.status], players=players)
        # 1 to 3 drawn for sleep (fixed 2 for Rest), 1 for the rest: the status's row in
        # engine/rules/statuses.py declares the range; the draw is made here, the layer does not draw
        if fixed_turns is not None:
            pkm.status_turn = fixed_turns
        else:
            drawn = statuses.STATUSES[status].drawn_from() if status in statuses.STATUSES else None
            pkm.status_turn = env.rng.randint(*drawn) if drawn else 1

        hooks.ask(hooks.ABILITY_HOOKS, 'after_status', pkm.ability, log, pkm, env, players, status, user, add_status)
    else:
        emit(log, actor=pkm, event='++status', val=full_status[pkm.status], players=players)
        return True

    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'after_status', pkm.item, log, pkm, env, players, use_item, cure_status)

    return True


def add_vstate(log, pkm, env, players, vstatus, cond=None, user=None):
    # fail if already dead
    if not pkm.alive:
        return False

    # volatile statuses the move data names, handled here and nowhere else
    if vstatus == 'sparklingaria':        # Sparkling Aria: cures the burn, nothing stays
        cure_status(log, pkm, env, players, 'brn')
        return True
    if vstatus == 'uproar':               # the uproar itself is kept by the lock code of effect_move
        return True
    if vstatus == 'rage':                 # stays until the pkm switches out (see damage)
        pkm.vstatus['rage'] = 10000
        return True

    # fail if already had same v-status
    if pkm.vstatus[vstatus] != 0:
        emit(log, actor=pkm, event='++' + vstatus, players=players)
        # here True means no log
        return True

    # what a substitute on the Pokemon keeps off: engine/rules/volatiles.py
    if hooks.ask(hooks.VOLATILE_HOOKS, 'before_volatile_guard', 'substitute', pkm, vstatus,
                 volatiles.kept_off_by_a_substitute):
        return False

    bypass_sub = bool(user and user is not pkm and hooks.ask(hooks.ABILITY_HOOKS, 'bypass_substitute', user.ability))
    if vstatus in ('confusion', 'yawn') and user is not None and user is not pkm:
        if hooks.ask_side('before_status', env, pkm, log=log, pkm=pkm, players=players, bypass_sub=bypass_sub):
            return False

    if hooks.ask(hooks.ABILITY_HOOKS, 'before_volatile', pkm.ability, log, pkm, players, vstatus):
        return False

    # the turn of v-status, default 1
    turn = 1
    # v-status detail for log
    val = ''

    # the turn is given in cond
    if cond and 'duration' in cond:
        turn = cond['duration']

    # Abilities keep their place relative to the status's own application rule.
    row = volatiles.VOLATILES[vstatus]
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_volatile_duration', pkm.ability, log, pkm, players, vstatus):
        return False
    if row.turns == volatiles.UNTIL_SWITCH and not row.needs:  # Smack Down, Foresight, Curse
        turn = volatiles.UNTIL_SWITCH
    handler = hooks.VOLATILE_HOOKS['before_volatile'].get(vstatus)
    if handler is not None:
        outcome = handler(log=log, pkm=pkm, env=env, players=players, user=user, row=row, turn=turn,
                          draw=env.rng.randint, toss=env.rng.uniform, tell=env.outlet, damage=damage,
                          sleep_blocked=lambda: _sleep_blocked(log, pkm, env, players, bypass_sub=bypass_sub))
        if isinstance(outcome, bool):
            return outcome
        turn, val = outcome

    emit(log, actor=pkm, event=vstatus, val=val, players=players)
    pkm.vstatus[vstatus] = turn

    env.outlet(vstatus, pkm.vstatus[vstatus])

    # remove bad v-status
    # what Mental Herb takes off: engine/rules/volatiles.py
    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'after_volatile', pkm.item, log, pkm, env, players, vstatus,
                  volatiles.taken_off_by_mental_herb, use_item, cure_vstatus)

    return True


# heal the pkm
'''
Inputs: 
    val: the value of heal
    perc: the percentage of heal
    target: the source of the heal, deal with Liquid Ooze
'''

def heal(log, pkm, env, players, val=0, perc=0, target=None, move=False, drain=False, blockable=False):
    if pkm.alive and pkm.vstatus['healblock'] and hooks.ask(
            hooks.VOLATILE_HOOKS, 'before_heal', 'healblock', log, pkm, players,
            move=move, drain=drain, blockable=blockable):
        return False

    def handle_heal(val, perc, target):
        if not pkm.alive:
            return True
        if perc:  # 百分比治疗
            val = pkm.maxHP * perc
        if pkm.item:
            scaled = hooks.ask(hooks.ITEM_HOOKS, 'heal', pkm.item, val, drain)
            if scaled is not None:
                val = scaled
        val = max(int(val), 1)
        if not (target and hooks.ask(hooks.ABILITY_HOOKS, 'heal', target.ability,
                                     log, pkm, env, players, val, damage)):
            val = min(val, pkm.maxHP - pkm.HP)
            if val == 0:
                return False
            pkm.HP += val
            emit(log, actor=pkm, event='heal', val=round(100 * val / pkm.maxHP, 1), players=players)
        return True

    if not handle_heal(val, perc, target) and move:
        emit(log, actor=pkm, event='0heal', players=players)
        return False
    return True


# pkm boost stats
'''
Inputs: 
    stat: the stat to boost
    lv: the lv of boost, range(-6,6)
    src: the pkm  the boost
'''

def boost(log, pkm, env, players, stat, lv, src=None, z_move=False, val=None, bypass_sub=False, defer_herb=False):
    if not pkm.alive:
        return

    if pkm.vstatus['substitute'] and src is not None and not bypass_sub:
        emit(log, actor=pkm, event='+substitute_block', target=src, val=stat, players=players)
        return

    def ability_log(stat):
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        emit(log, actor=pkm, event='-0', val=full_stat[stat], players=players)

    def lv_log(stat, lv):
        if 3 < lv < 6:
            lv = 3
        elif lv >= 6 and lv != 7:
            lv = 6
        elif -6 <= lv < -3:
            lv = -3
        lv = '+' + str(lv) if lv > 0 else str(lv)
        emit(log, actor=pkm, event=lv, val=full_stat[stat], players=players)

    def handle_boost(stat, lv, src=src, val=None):
        delta = hooks.ask(hooks.ABILITY_HOOKS, 'boost', pkm.ability, log, pkm, players, lv)
        if delta is not None:
            lv = delta
        if lv > 0:
            if pkm.stat_lv[stat] == 6:
                lv_log(stat, 7)
            else:
                pkm.stat_lv[stat] = min(pkm.stat_lv[stat] + lv, 6)
                lv_log(stat, lv)
        else:
            bypass_sub = bool(src and src is not pkm and hooks.ask(hooks.ABILITY_HOOKS, 'bypass_substitute', src.ability))
            if hooks.ask_side('before_stat_drop', env, pkm, log=log, pkm=pkm, players=players,
                              source=src, bypass_sub=bypass_sub):
                return

            if hooks.ask(hooks.ABILITY_HOOKS, 'before_stat_drop', pkm.ability, log=log, pkm=pkm, env=env,
                         players=players, stat=stat, delta=lv, source=src, boost=boost, announce=ability_log):
                return

            if pkm.stat_lv[stat] == -6:
                lv_log(stat, -7)
            else:
                pkm.stat_lv[stat] = max(pkm.stat_lv[stat] + lv, -6)
                lv_log(stat, lv)
                val = min(-lv, 6 + pkm.stat_lv[stat])
                if src is not None:
                    hooks.ask(hooks.ABILITY_HOOKS, 'after_stat_drop', pkm.ability, log, pkm, env, players, val, boost)

    handle_boost(stat, lv, src)
    if not defer_herb and pkm.alive and pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'after_stat_drop', pkm.item, log, pkm, env, players, use_item)


def damage(log, pkm, env, players, val=0, perc=False, const=0, attr=None, user=None, category=None, suppress_exit=False,
           effectiveness=1, direct=False):
    if not pkm.alive:
        return False
    if not direct and hooks.ask(hooks.ABILITY_HOOKS, 'before_damage', pkm.ability, user):
        return False
    if val < 0:
        return False
    if perc:
        val = int(pkm.maxHP * perc)

    if const:
        val = const

    val = max(val, 1)

    # judge where have substitute before this damage
    # stealth rock
    if not user:
        if attr == 'Rock':
            for my_attr in pkm.attr:
                val *= get_attr_fac(attr, my_attr)
        # brn
        if attr == 'Fire':
            modified = hooks.ask(hooks.ABILITY_HOOKS, 'damage', pkm.ability, val)
            if modified is not None:
                val = modified

    val = int(val)
    foe_pivot = players[1 - pkm.pid].get_pivot()
    # substitute block damage
    if (user and pkm.vstatus['substitute'] > 0
            and not hooks.ask(hooks.ABILITY_HOOKS, 'bypass_substitute', user.ability)):
        dealt = min(pkm.vstatus['substitute'], val)
        pkm.vstatus['substitute'] = max(0, pkm.vstatus['substitute'] - val)
        emit(log, actor=pkm, event='+substitute', players=players)
        if pkm.vstatus['substitute'] == 0:
            emit(log, actor=pkm, event='-substitute', players=players)
        return -max(1, int(dealt))
    elif user and hooks.ask(hooks.ABILITY_HOOKS, 'block_hit', pkm.ability, log, pkm, players):
        return False
    elif pkm.HP <= val:
        if user and pkm.focus_punch:
            pkm.focus_punch = False
        emit(log, actor=pkm, event='lost', val=round(pkm.HP / pkm.maxHP * 100, 1), players=players)
        val = pkm.HP
        if to_faint(log, pkm, env, players, user=user):
            had_destiny_bond = bool(pkm.vstatus['destinybond'])
            pkm.HP=0
            faint(log, pkm, env, players)
            if user and user is not pkm and user.alive:
                if had_destiny_bond:
                    emit(log, actor=pkm, event='destinybond', target=user, players=players)
                    faint(log, user, env, players)
                if user.alive:
                    hooks.ask(hooks.ABILITY_HOOKS, 'after_dealing_damage', user.ability,
                              log, user, env, players, bond_evolve=bond_evolve, boost=boost)
            if foe_pivot.alive:
                hooks.ask(hooks.ABILITY_HOOKS, 'after_opponent_faints', foe_pivot.ability,
                          log, foe_pivot, env, players, boost)
            # return actual HP dealt even on faint so drain and recoil account for KO hits (#180)
            return val
        else:
            pkm.HP = 1
            val -= 1
    else:
        if user and pkm.focus_punch:
            pkm.focus_punch = False
        pkm.HP = pkm.HP - val
        emit(log, actor=pkm, event='lost', val=round(val / pkm.maxHP * 100, 1), players=players)

    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'after_damage', pkm.item, log, pkm, env, players, use_item,
                  user=user, effectiveness=effectiveness, boost=boost)

    hooks.ask(hooks.ABILITY_HOOKS, 'after_damage', pkm.ability, log, pkm, env, players,
              user=user, attr=attr, category=category, change_type=change_type, boost=boost)

    # eat HP restore berry
    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'recovery_berry', pkm.item, log, pkm, env, players, use_item, heal,
                  lambda: hooks.ask(hooks.ABILITY_HOOKS, 'berry_threshold', pkm.ability))

    # Emergency Exit judges HP berry first: the berries above are eaten before this is looked at
    hooks.ask(hooks.ABILITY_HOOKS, 'after_recovery_berries', pkm.ability, pkm, env, val, suppress_exit)

    # eat ability boost berry
    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'stat_berry', pkm.item, log, pkm, env, players, use_item, boost,
                  lambda: hooks.ask(hooks.ABILITY_HOOKS, 'berry_threshold', pkm.ability))

    # Rage: every hit of the foe's move raises the Attack, until this pkm switches out
    if user and user is not pkm and pkm.vstatus['rage']:
        boost(log, pkm, env, players, 'atk', 1)

    if category:
        pkm.round_dmg[category] += val
    if user and user is not pkm and pkm.vstatus['bide'] > 0:
        pkm.bide_damage += val

    return val


def end_turn_prep(log, pkm, env, players):
    """The silent head of the end of a turn: the flags of the turn that was go back, and the Pokemon's stats
    are asked once (a pivot that came in the middle of the turn -- a forced switch, a replacement in one of
    the strategy AI's worlds -- has not been asked yet, and the stream's first judgment, the speed order,
    compares Speeds).  Nothing is told and nothing is drawn here, so where it runs in the stream does not
    matter (``Utils.residuals`` runs it first, in speed order with the rest)."""
    if not pkm.alive:
        return
    pkm.calc_stat(env, players[1 - pkm.pid].get_pivot())
    if pkm.activate:
        pkm.activate = False
    if pkm.just_switched:
        pkm.just_switched = False
    else:
        pkm.switch_on = False
    pkm.focus_punch = False
    # TODO: Other forms of protect
    if pkm.last_move not in protect_moves:
        pkm.protect_turn = 0
    pkm.protect_move = None
    pkm.used_move = False
    pkm.retalitate = False
    pkm.can_switch = True


def end_turn_weather(log, pkm, env, players, damage, heal, cure_status):
    """Order 1, the weather: what a weather ability does (Solar Power's toll in the sun, Dry Skin, Rain
    Dish, Ice Body, Hydration, and Overcoat or Sand Force keeping its bearer safe), then the field's own
    buffet.  The first judgment of the end of the turn (Showdown's Residual stream puts the weather
    first, the user's word 2026-12-22 asked for it), over the field in speed order."""
    if env.weather:
        weather_ability = hooks.ABILITY_HOOKS['weather_at_end_of_turn'].get(pkm.ability)
        protected = weather_ability(log, pkm, env, players, damage=damage, heal=heal,
                                    cure_status=cure_status) if weather_ability is not None else False
        hooks.ask_field('end_of_turn', env, ('weather',), log=log, pkm=pkm, players=players,
                        damage=damage, weather_protected=protected)


def end_turn_terrain(log, pkm, env, players, heal):
    """Order 5, the terrain: Grassy Terrain's mending (with the heals of the items, Showdown's
    onResidualOrder 5; it used to run ahead of the weather)."""
    hooks.ask_field('end_of_turn', env, ('terrain',), log=log, pkm=pkm, players=players,
                    imm_ground=imm_ground, heal=heal)


def end_turn_regen(log, pkm, env, players, heal, damage):
    """Order 5, the heals: Poison Heal (Showdown's SubOrder 3, ahead of the items), then Leftovers and
    Black Sludge (SubOrder 4).  These were the first things of the end of the turn; the user's word
    2026-12-22 put the weather, the delayed strike and the Wish ahead of them."""
    before_residual = hooks.ABILITY_HOOKS['before_residual'].get(pkm.ability)
    if before_residual is not None:
        before_residual(log, pkm, env, players, heal=heal)
    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'before_residual', pkm.item, log, pkm, env, players, heal)
    if pkm.item:
        hooks.ask(hooks.ITEM_HOOKS, 'after_terrain_end_of_turn', pkm.item, log, pkm, env, players, heal, damage)


def end_turn_aqua_ring(log, pkm, env, players, heal):
    """Order 6, the Aqua Ring (it used to run after Ingrain; Showdown has 6 ahead of 7)."""
    if pkm.vstatus['aquaring'] and pkm.alive:
        hooks.ask(hooks.VOLATILE_HOOKS, 'end_of_turn', 'aquaring', log, pkm, env, players, heal)


def end_turn_ingrain(log, pkm, env, players, heal):
    """Order 7, Ingrain."""
    if pkm.vstatus['ingrain'] and pkm.alive:
        hooks.ask(hooks.VOLATILE_HOOKS, 'end_of_turn', 'ingrain', log, pkm, env, players, heal)


def end_turn_leech_seed(log, pkm, env, players, target, damage, heal):
    """Order 8, the Leech Seed: an eighth to the seeded, drained to the seeder (a Magic Guard keeps the
    damage off, and with it the seeder's meal: Showdown's ``if (damage)``)."""
    if pkm.vstatus['leechseed'] and pkm.alive and target.alive:
        if not hooks.ask(hooks.ABILITY_HOOKS, 'before_damage', pkm.ability, None):
            emit(log, actor=pkm, event='+leechseed', players=players)
            dmg = damage(log, pkm, env, players, val=0, perc=1 / 8)
            if dmg > 0:
                heal(log, target, env, players, dmg, drain=True)


def end_turn_status_damage(log, pkm, env, players, damage):
    """Orders 9 and 10: the toxic and the poison tick, then the burn.  Toxic's own counter rises even
    under a Magic Guard; the ask keeps both the damage and the line that used to be told for a damage
    the funnel keeps off."""
    if pkm.status == 'tox' and pkm.alive:
        pkm.status_turn += 1
        if not hooks.ask(hooks.ABILITY_HOOKS, 'poison_damage', pkm.ability):
            emit(log, actor=pkm, event='+psn', players=players)
            damage(log, pkm, env, players, val=0, perc=(pkm.status_turn - 1) / 16)

    if pkm.status == 'psn' and pkm.alive:
        if not hooks.ask(hooks.ABILITY_HOOKS, 'poison_damage', pkm.ability):
            emit(log, actor=pkm, event='+psn', players=players)
            damage(log, pkm, env, players, val=0, perc=1 / 8)

    if pkm.status == 'brn' and pkm.alive and not hooks.ask(hooks.ABILITY_HOOKS, 'before_damage', pkm.ability, None):
        emit(log, actor=pkm, event='+brn', players=players)
        damage(log, pkm, env, players, val=0, perc=1 / 16, attr='Fire')


def end_turn_nightmare(log, pkm, env, players, damage):
    """Order 11, the nightmare."""
    if pkm.vstatus['nightmare']:
        hooks.ask(hooks.VOLATILE_HOOKS, 'end_of_turn', 'nightmare', log, pkm, env, players, damage)


def end_turn_curse(log, pkm, env, players, damage):
    """Order 12, the Curse."""
    if pkm.vstatus['curse'] and pkm.alive:
        hooks.ask(hooks.VOLATILE_HOOKS, 'end_of_turn', 'curse', log, pkm, env, players, damage)


def end_turn_trapped(log, pkm, env, players, target, damage):
    """Order 13, the binding (Wrap, Bind, Fire Spin and theirs)."""
    if pkm.vstatus['partiallytrapped'] and pkm.alive:
        hooks.ask(hooks.VOLATILE_HOOKS, 'end_of_turn', 'partiallytrapped', log, pkm, env, players, target, damage)


def end_turn_countdown(log, pkm, env, players, add_status):
    """Orders 15 to 25, the count-downs: the counted volatiles (a Taunt running out, an Encore, a
    Magnet Rise...), a Yawn that runs out putting its bearer to sleep, a Perish Song that runs out
    taking it, the Uproar winding down, and a two-turn charge finishing its wait (silent).  These ran
    at the very tail of the end of the turn; the orbs (order 28) now run behind them."""
    if pkm.charge and pkm.alive:
        pkm.charge_round += 1
        if pkm.charge_round == 2:
            pkm.charge = None
            pkm.charge_round = 0
            pkm.off_field = None

    if pkm.alive:
        # Encore ends early if the locked move ran out of PP
        if pkm.vstatus['encore'] > 0 and (
                pkm.encore_move not in pkm.moves
                or pkm.pp[pkm.moves.index(pkm.encore_move)] <= 0):
            pkm.vstatus['encore'] = 1

        # what is counted down at the end of a round and what is told when it ends: engine/rules/volatiles.py
        for vs in volatiles.COUNTED:
            if pkm.vstatus[vs] > 0:
                pkm.vstatus[vs] -= 1
                if pkm.vstatus[vs] == 0:
                    ended = volatiles.VOLATILES[vs]
                    if ended.end_told:
                        emit(log, actor=pkm, event=ended.end_told, players=players)

                    if ended.untraps:
                        pkm.trap_move = None
                    if vs == 'encore':
                        pkm.encore_move = None
                    elif vs == 'yawn':
                        hooks.ask(hooks.VOLATILE_HOOKS, 'end_of_turn', 'yawn', log, pkm, env, players, add_status)

        if pkm.vstatus['uproar']:
            # an uproar lasts three turns, the one it started in included
            pkm.vstatus['uproar'] -= 1
            if not pkm.vstatus['uproar']:
                pkm.set_lock()

        if pkm.perish_count > 0 and pkm.alive:
            pkm.perish_count -= 1
            emit(log, actor=pkm, event='perish_count', val=pkm.perish_count, players=players)
            if pkm.perish_count == 0:
                pkm.HP = 0
                faint(log, pkm, env, players)


def end_turn_orbs(log, pkm, env, players, add_status):
    """Order 28: the Toxic Orb and the Flame Orb close in (they used to run ahead of the count-downs)."""
    if pkm.item and pkm.alive:
        hooks.ask(hooks.ITEM_HOOKS, 'end_of_turn', pkm.item, log, pkm, env, players, add_status)


def end_turn_abilities(log, pkm, env, players, target, damage, lose_item, cure_status):
    """The free end of the turn -- no Showdown order, so the stream sorts them last: Speed Boost and
    Moody (``boost_at_end_of_turn``), then the ``end_of_turn`` abilities: Harvest, Bad Dreams, Shed
    Skin (moved here from the head of the turn: officially it cures after the damage, not before)."""
    if pkm.alive:
        boost_at_end = hooks.ABILITY_HOOKS['boost_at_end_of_turn'].get(pkm.ability)
        if boost_at_end is not None:
            boost_at_end(log, pkm, env, players, boost=boost, sample=lambda values: env.rng.sample(values, 2))

    if pkm.alive:
        at_end = hooks.ABILITY_HOOKS['end_of_turn'].get(pkm.ability)
        if at_end is not None:
            at_end(log, pkm, env, players, lose_item=lose_item, draw=lambda a, b: env.rng.randint(a, b),
                   target=target, damage=damage, cure_status=cure_status,
                   toss=lambda a, b: env.rng.uniform(a, b))

    pkm.round_dmg = {'Physical': 0, 'Special': 0}


def end_turn_one(log, pkm, env, players, target, damage=damage, heal=heal, cure_status=cure_status,
                 lose_item=lose_item, add_status=add_status):
    """One pivot's whole end of the turn, its judgments at the official places -- the pieces in the order
    ``Utils.residuals`` runs them (it interleaves the two pivots per place; this runs one through all the
    places, which is the same thing when only one pivot stands in the stream, as the scripted worlds of
    the tests have it).  ``target`` is the foe's pivot.  A pivot that faints partway through stands down
    from the places behind it."""
    if not pkm.alive:
        return
    end_turn_prep(log, pkm, env, players)
    if pkm.alive:
        end_turn_weather(log, pkm, env, players, damage, heal, cure_status)
    if pkm.alive:
        end_turn_terrain(log, pkm, env, players, heal)
        end_turn_regen(log, pkm, env, players, heal, damage)
        end_turn_aqua_ring(log, pkm, env, players, heal)
        end_turn_ingrain(log, pkm, env, players, heal)
        end_turn_leech_seed(log, pkm, env, players, target, damage, heal)
        end_turn_status_damage(log, pkm, env, players, damage)
        end_turn_nightmare(log, pkm, env, players, damage)
        end_turn_curse(log, pkm, env, players, damage)
        end_turn_trapped(log, pkm, env, players, target, damage)
        end_turn_countdown(log, pkm, env, players, add_status)
        end_turn_orbs(log, pkm, env, players, add_status)
        end_turn_abilities(log, pkm, env, players, target, damage, lose_item, cure_status)


def finish_turn(log, pkm, env, players, target):
    """What the Pokemon may do at its next turn, decided now that the turn is over: which of its moves it may
    choose, whether it can act at all and choose one, and whether its side may switch it out.  The rule is
    asked of ``engine/legality.py`` (``move_limits``, ``can_act``, ``can_choose``, ``switch_limit``), which
    answers without touching anything; keeping the answer is all that happens here.  Roost is over, then the
    stats are worked out once more, and the rule is asked after that."""
    for ended in volatiles.ENDED_AT_FINISH:      # Roost is over
        pkm.vstatus[ended] = False
    # The stats first, then the rule (rule fix R10, pending issue 210).  Asking them keeps the item in force on
    # the Pokemon, and the limits follow it: a Choice item's lock, an Assault Vest's limit, a Shed Shell's
    # escape.  A Magic Room is counted down after the end-of-turn stream (``Env.step``) and an Embargo inside
    # it, so the item the head of the stream left on the Pokemon is not the one of the request that follows.
    pkm.calc_stat(env)

    limits = legality.move_limits(pkm)
    pkm.move_mask = mask = [True] * 4
    for move_id, why in enumerate(limits):
        mask[move_id] = why is None
    pkm.can_gen_action = legality.can_act(pkm)
    pkm.can_gen_move = legality.can_choose(pkm)
    pkm.can_switch = legality.switch_limit(pkm, env, target) is None


def reset(log, pkm, env, players):
    if pkm.alive:
        pkm.reset_stat_lv()
        for vstatus in pkm.vstatus:
            pkm.vstatus[vstatus] = 0

        # a list of its own: ``base_attr`` is the dex's, and a move that adds or removes a type
        # (Trick-or-Treat, Burn Up) edits ``attr`` in place
        pkm.attr = list(pkm.base_attr)

        # the counter of a status is put back when the Pokemon leaves: the status's row in
        # engine/rules/statuses.py (Toxic)
        if pkm.status in statuses.STATUSES and statuses.STATUSES[pkm.status].back_on_switch:
            pkm.status_turn = 1
        pkm.protect_move = 0
        pkm.protect_turn = 0
        pkm.last_move = None
        pkm.next_move = None
        pkm.metronome = 0
        pkm.unburden = False
        pkm.flash_fire = False

        pkm.lock_move = None
        pkm.lock_round = 0
        pkm.encore_move = None
        pkm.attract_user = None
        pkm.trap_move = None
        pkm.trap_user = None

        pkm.choice_move = None
        pkm.disable_move = None

        pkm.charge = None
        pkm.charge_round = 0

        pkm.multi_count = 0

        pkm.future = []

        pkm.off_field = None
        pkm.focus_punch = False
        pkm.perish_count = 0
        pkm.bide_damage = 0
        pkm.round_dmg = {'Physical': 0, 'Special': 0}

        pkm.can_gen_action = True
        pkm.can_gen_move = True
        pkm.truant_loaf = False
        pkm.switch_on = False
        pkm.just_switched = False
        pkm.can_switch = True
        pkm.to_switch = False
        pkm.to_give_way = False
        pkm.activate = True
        pkm.turn = False
        pkm.used_move = False
        pkm.retalitate = False

        hooks.ask(hooks.ABILITY_HOOKS, 'switch_out', pkm.ability, log=log, pkm=pkm, env=env, players=players,
                  cure_status=cure_status, heal=heal)

        pkm.current_ability = pkm.base_ability
        pkm.ability = pkm.base_ability


def switch(log, pkm, env, players, old_pivot=None, foe=None, boton=False):
    if old_pivot:
        if boton:
            pkm.stat_lv = old_pivot.stat_lv.copy()
            for key in volatiles.BATON_PASS:
                pkm.vstatus[key] = old_pivot.vstatus[key]
            pkm.perish_count = old_pivot.perish_count
        if old_pivot.alive:
            before_switch = hooks.ABILITY_HOOKS['before_switch_out'].get(old_pivot.ability)
            if before_switch is not None:
                before_switch(log, old_pivot, env, players)
        reset(log, old_pivot, env, players)
        opp_player = players[1 - pkm.pid]
        if opp_player.pivot >= 0:
            opp = opp_player.get_pivot()
            if opp.attract_user is old_pivot:
                opp.vstatus['attract'] = 0
                opp.attract_user = None
            if not boton:
                opp.vstatus['lockon'] = 0
        if old_pivot.transform:
            old_pivot.transform = False

            base_info = old_pivot.base_info
            old_pivot.name = old_pivot.base_name
            old_pivot.stats = base_info['stats']
            old_pivot.gender = base_info['gender']
            old_pivot.nature = base_info['nature']
            old_pivot.lv = base_info['lv']
            old_pivot.base_weight = base_info['weight']
            old_pivot.moves = base_info['moves']
            old_pivot.move_infos = base_info['move_infos']
            old_pivot.pp = base_info['pp']
            old_pivot.maxpp = base_info['maxpp']
        elif getattr(old_pivot, 'base_info', None):
            base_info = old_pivot.base_info
            old_pivot.moves = base_info['moves']
            old_pivot.move_infos = base_info['move_infos']
            old_pivot.pp = base_info['pp']
            old_pivot.maxpp = base_info['maxpp']
            del old_pivot.base_info

        hooks.ask_slot('switch_in', env, pkm, first=True, log=log, pkm=pkm, players=players,
                       heal=heal, cure_status=cure_status)

        if not old_pivot.alive:
            pkm.retalitate = True

    if env.neutralizing_gas <= 0:
        hooks.ask(hooks.ABILITY_HOOKS, 'before_entry_hazards', pkm.ability, pkm, players)
    pkm.can_switch = True
    pkm.to_switch = False
    pkm.to_give_way = False         # what comes in owes no switch: one that was marked and left another way

    pkm.switch_on = True
    pkm.just_switched = True
    pkm.activate = True
    pkm.turn = False
    pkm.last_move = None

    pkm.stats = pkm.base_stats.copy()

    hooks.ask_side('entry_hazards', env, pkm, log=log, pkm=pkm, players=players,
                   grounded=not imm_ground(pkm, env), imm_poison=imm_poison,
                   add_status=add_status, damage=damage, boost=boost)


def to_faint(log, pkm, env, players, user=None):
    env.outlet(pkm.HP,pkm.maxHP,pkm.item)
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_faint', pkm.ability, log, pkm, players, user):
        return False
    if pkm.item and hooks.ask(hooks.ITEM_HOOKS, 'before_faint', pkm.item, log, pkm, env, players, use_item):
        return False
    if pkm.vstatus['endure']:
        emit(log, actor=pkm, event='endure', players=players)
        return False
    return True


def change_type(log, pkm, env, players, attr, add=False):
    if add == True:
        emit(log, actor=pkm, event='add_type', val=attr, players=players)
        pkm.attr.append(attr)
    elif add == -1:
        emit(log, actor=pkm, event='remove_type', val=attr, players=players)
        pkm.attr.remove(attr)
    else:
        emit(log, actor=pkm, event='change_type', val=attr, players=players)
        pkm.attr = [attr]


# for sleep talk
# TODO: Cat hand
def get_random_move(log, pkm, env, players, neq=None):
    eligible = [
        info for name, info in zip(pkm.moves, pkm.move_infos)
        if name != neq
        and name not in moves_table.SLEEP_TALK_UNUSABLE
        and 'charge' not in info.get('flags', {})
    ]
    if not eligible:
        return None
    return env.rng.choice(eligible)


# if pkm can be forced to switch, e.g. red card
def can_force_switch(log, pkm, env, players):
    if hooks.ask(hooks.ABILITY_HOOKS, 'before_forced_switch', pkm.ability, log, pkm, players):
        return False
    if pkm.vstatus['ingrain'] and hooks.ask(hooks.VOLATILE_HOOKS, 'before_forced_switch', 'ingrain', log, pkm, players):
        return False
    return bool(pkm.alive)
