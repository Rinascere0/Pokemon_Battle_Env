"""What happens to one Pokemon: damage, healing, statuses, stat stages, items, forms, coming in and going
out, the end of a turn.

These were methods of ``main.pokemon.Pokemon``, and reached the log, the field and its seat through
``self.log``, ``self.env`` and ``self.player``.  They are functions now, and a Pokemon holds none of that
(stage 2g of the refactor).  Every one starts the same way: ``(log, pkm, env, players)`` -- the log, the
Pokemon, the field and the two seats --, then what the rule took before.  A Pokemon knows where it sits as
two values, ``pid`` (its seat) and ``pkm_id`` (its place in the team); its seat is looked up among ``players``
by ``pid``, so ``players`` is the pair of seats as the engine keeps it, seat 0 first (never the order in
which the answers of a turn came in).  The rule object (``main.utils.Utils``) calls these, and so do the
seats, the step of the field and the simulations of the strategy AI, each with the log, the field and the
seats of the battle it plays.

A Pokemon is told of in an event by where it sits, and the name of its seat is the seat's: whatever tells
of a Pokemon gives ``emit`` the seats too (``engine.events``).
"""
import copy
import math

from data.pokedex import pokedex
from engine.events import emit
from lib.const import (full_stat, full_status, hp_berry, logType, mega_stones, protect_moves, stat_berry,
                       vstatus_turn, z_crystals)
from lib.functions import gen_stats, get_attr_fac, imm_ground, imm_poison


def set_ability(log, pkm, env, players, move=None, sub=None):
    if move in ['Simple Beam', 'Worry Seed']:
        if {pkm.ability, sub}.intersection(
                {'Truant', 'Stance Change', 'Multitype', 'Comatose', 'Shields Down', 'Disguise',
                 'Schooling', 'RKS System', 'Battle Bond', 'Power Construct'}):
            return False
    if move == 'Skill Swap':
        if {pkm.ability, sub}.intersection(
                {'Zen Mode', 'Illusion', 'Stance Change', 'Multitype', 'Comatose', 'Shields Down',
                 'Disguise', 'Schooling', 'RKS System', 'Battle Bond', 'Power Construct'}):
            return False
    if move == 'Gastro Acid':
        if pkm.ability in ['Stance Change', 'Multitype', 'Comatose', 'Shields Down', 'Disguise', 'Schooling',
                            'RKS System', 'Battle Bond', 'Power Construct']:
            return False
    if move == 'Entrainment':
        if sub in ['Illusion', 'Power of Alchemy', 'Zen Mode', 'Trace', 'Flower Gift', 'Forecast', 'Disguise',
                   'Power Construct', 'Receiver'] or pkm.ability in ['Truant', 'Stance Change', 'Comatose',
                                                                      'Multitype', 'Zen Mode', 'Shields Down',
                                                                      'Disguise',
                                                                      'Schooling', 'RKS System', 'Battle Bond']:
            return False

    temp = pkm.current_ability
    pkm.current_ability = sub
    pkm.ability = sub
    # TODO: Moldbreak?
    # air lock
    if temp in ('Air Lock', 'Cloud Nine'):
        env.set_air_lock(-1)
    if sub in ('Air Lock', 'Cloud Nine'):
        env.set_air_lock(1)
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
    pkm.attr = copy.deepcopy(pkm.base_attr)
    pkm.base_weight = pkm_info['weightkg']

    # state
    pkm.base_stats = gen_stats(pkm.sp, pkm.evs, pkm.ivs, pkm.lv, pkm.nature)
    pkm.stats = copy.deepcopy(pkm.base_stats)


# for ditto
def transpose(log, pkm, env, players, target):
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
    pkm.stats = copy.deepcopy(target.stats)
    pkm.stat_lv = copy.deepcopy(target.stat_lv)
    pkm.attr = target.attr
    set_ability(log, pkm, env, players, move=None, sub=target.current_ability)
    pkm.lv = target.lv
    pkm.nature = target.nature
    pkm.base_weight = target.base_weight
    pkm.moves = target.moves
    pkm.move_infos = target.move_infos
    pkm.pp = target.pp
    pkm.maxpp = target.maxpp


def bond_evolve(log, pkm, env, players):
    if pkm.name == 'Greninja':
        emit(log, actor=pkm, event='Battle Bond', type=logType.ability, players=players)
        emit(log, actor=pkm, event='self_transform', val='Greninja-Ash', players=players)
        pkm.name = 'Greninja-Ash'
        pkm.base_name = pkm.name
        pkm_info = pokedex['greninjaash']
        pkm.sp = pkm_info['baseStats']
        pkm.base_attr = pkm_info['types']
        pkm.attr = copy.deepcopy(pkm.base_attr)
        pkm.base_weight = pkm_info['weightkg']

        # state
        pkm.base_stats = gen_stats(pkm.sp, pkm.evs, pkm.ivs, pkm.lv, pkm.nature)
        pkm.stats = copy.deepcopy(pkm.base_stats)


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
    pkm_info = pokedex[pkm.name.replace(' ', '').replace('-', '').lower()]
    pkm.ability = pkm_info['abilities']['0']
    pkm.base_ability = pkm_info['abilities']['0']
    pkm.current_ability = pkm_info['abilities']['0']

    pkm.sp = pkm_info['baseStats']
    pkm.base_attr = pkm_info['types']
    pkm.attr = copy.deepcopy(pkm.base_attr)
    pkm.base_weight = pkm_info['weightkg']

    # stat
    pkm.base_stats = gen_stats(pkm.sp, pkm.evs, pkm.ivs, pkm.lv, pkm.nature)
    pkm.stats = copy.deepcopy(pkm.base_stats)
    pkm.activate = True


def use_item(log, pkm, env, players, add_log=True):
    if add_log:
        emit(log, actor=pkm, event='use_item', val=pkm.item, players=players)
    pkm.used_item = pkm.item
    pkm.base_item = None
    pkm.item = None
    if pkm.ability == 'Unburden':
        pkm.unburden = True


def lose_item(log, pkm, env, players, sub=None):
    if pkm.item in mega_stones or pkm.item in z_crystals:
        return False

    temp = pkm.base_item
    if sub:
        pkm.base_item = sub
        pkm.item = sub
        emit(log, actor=pkm, event='obtain', val=sub, players=players)
    else:
        pkm.base_item = None
        pkm.item = None
        if pkm.ability == 'Unburden':
            pkm.unburden = True
    return temp


def add_future(log, pkm, env, players, user, sk_name):
    if sk_name not in pkm.future:
        pkm.future.append({sk_name: {round: 2, user: user}})

    emit(log, actor=pkm, event='pred', players=players)


def faint(log, pkm, env, players):
    pkm.can_switch = True
    players[pkm.pid].faint(pkm.pkm_id)
    pkm.alive = False
    pkm.turn = False
    emit(log, actor=pkm, event='faint', players=players)


def uproar_on_field(log, pkm, env, players):
    """A Pokemon on the field is making an uproar: nobody can fall asleep while it lasts."""
    foe = players[1 - pkm.pid].get_pivot()
    return any(pkm and pkm.vstatus['uproar'] for pkm in (pkm, foe))


def cure_status(log, pkm, env, players, status=None):
    if pkm.status and (not status or pkm.status == status):
        emit(log, actor=pkm, event='-status', val=pkm.status, players=players)
        pkm.status = None


def cure_vstatus(log, pkm, env, players, vs):
    emit(log, actor=pkm, event='-vstatus', val=vs, players=players)
    pkm.vstatus[vs] = 0


# TODO: Differ between return True and Nolog
def add_status(log, pkm, env, players, status, user=None):
    if not pkm.alive:
        return False
    if pkm.vstatus['substitute'] and user:
        return False
    if not imm_ground(
            pkm, env) and env.terrain == 'mistyterrain' or env.terrain == 'electricterrain' and status == 'slp':
        emit(log, actor=pkm, event='+' + env.terrain, players=players)
        return False
    if pkm.ability == 'Flower Veil' and 'Grass' in pkm.attr:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        return False
    if pkm.ability == 'Leaf Guard' and env.weather == 'sunnyday':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        return False
    if status == 'slp' and pkm.ability in ['Insomnia', 'Vital Spirit', 'Sweet Veil']:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        return False
    if status == 'slp' and uproar_on_field(log, pkm, env, players):
        emit(log, actor=pkm, event='+uproar', players=players)
        return False
    if status == 'brn':
        if pkm.ability in ['Water Bubble', 'Water Veil']:
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            return False
        if 'Fire' in pkm.attr:
            return False
    if status in ['psn', 'tox']:
        if pkm.ability == 'Immunity':
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            return False
        if {'Poison', 'Steel'}.intersection(pkm.attr):
            return False
    if status == 'frz' and pkm.ability == 'Magma Armor':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        return False
    if status == 'par' and pkm.ability == 'Limber':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        return False

    if not pkm.status:
        pkm.status = status
        emit(log, actor=pkm, event='status', val=full_status[pkm.status], players=players)
        if status == 'slp':
            pkm.status_turn = env.rng.randint(1, 3)
        else:
            pkm.status_turn = 1

        if user and user != pkm and pkm.ability == 'Synchronize' and status in ['brn', 'psn', 'tox', 'par']:
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            add_status(log, user, env, players, status)
    else:
        emit(log, actor=pkm, event='++status', val=full_status[pkm.status], players=players)
        return True

    if pkm.item == 'Lum Berry':
        use_item(log, pkm, env, players)
        cure_status(log, pkm, env, players)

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

    if pkm.vstatus['substitute'] and vstatus in ['confusion', 'flinch', 'leechseed', 'drowsy', 'nightmare',
                                                  'lockon', 'healblock', 'embargo',
                                                  'telekinesis', 'cantescape']:
        return False

    # oblivous immues attract and taunt
    if pkm.ability == 'Oblivious' and vstatus in ['attract', 'taunt']:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)

    # the turn of v-status, default 1
    turn = 1
    # v-status detail for log
    val = ''

    # the turn is given in cond
    if cond and 'duration' in cond:
        turn = cond['duration']

    if vstatus == 'confusion':
        if pkm.ability == 'Own Tempo':
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            return False
        turn = env.rng.randint(1, 4)
    elif vstatus in ['smackdown', 'foresight', 'curse']:
        turn = 10000
    elif vstatus == 'attract':
        if pkm.gender and user.gender and pkm.gender != user.gender:
            turn = 10000
        else:
            return False
    elif vstatus == 'nightmare':
        if pkm.status['slp'] > 0:
            turn = 10000
        else:
            return False
    elif vstatus in ['protect', 'spikeshield', 'kingsshield', 'banefulbunker', 'endure']:
        # TODO: Quick Guard etc. are also influenced by chance, but don't count up
        if env.rng.uniform(0, 1) >= math.pow(1 / 3, pkm.protect_turn):
            pkm.protect_turn = 0
            env.outlet('fail')
            return False
        else:
            pkm.protect_turn += 1
            if vstatus != 'endure':
                pkm.protect_move = vstatus

    elif vstatus == 'partiallytrapped':
        turn = env.rng.randint(4, 5)
        trap_move = user.next_move['name']
        pkm.trap_move = trap_move
        pkm.trap_user = user
        val = trap_move

    elif vstatus == 'substitute':
        if pkm.HP > pkm.maxHP / 4:
            damage(log, pkm, env, players, perc=1 / 4)
            turn = pkm.maxHP / 4
        else:
            emit(log, actor=pkm, event='--substitute', players=players)
            return True
    elif vstatus == 'disable':
        pkm.disable_move = pkm.last_move
        turn = 5
    elif vstatus == 'encore':
        pkm.lock_move = pkm.last_move
        turn = 3

    emit(log, actor=pkm, event=vstatus, val=val, players=players)
    pkm.vstatus[vstatus] = turn

    env.outlet(vstatus, pkm.vstatus[vstatus])

    # remove bad v-status
    if pkm.item == 'Mental Herb' and vstatus in ['attract', 'disable', 'encore', 'healblock', 'taunt', 'torment']:
        use_item(log, pkm, env, players)
        cure_vstatus(log, pkm, env, players, vstatus)

    return True


# heal the pkm
'''
Inputs: 
    val: the value of heal
    perc: the percentage of heal
    target: the source of the heal, deal with Liquid Ooze
'''

def heal(log, pkm, env, players, val=0, perc=0, target=None, move=False):
    def handle_heal(val, perc, target):
        if not pkm.alive:
            return True
        if perc:  # 百分比治疗
            val = pkm.maxHP * perc
        if pkm.item == 'Big Root':
            val = val * 1.3
        val = max(int(val), 1)
        if target and target.ability == 'Liquid Ooze':
            emit(log, actor=pkm, event='ooze', type=logType.ability, players=players)
            damage(log, pkm, env, players, val)
        else:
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

def boost(log, pkm, env, players, stat, lv, src=None, z_move=False, val=None):
    if not pkm.alive:
        return

    if pkm.vstatus['substitute'] and src is not None:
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
        if pkm.ability == 'Contrary':
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            lv = -lv

        if pkm.ability == 'Simple':
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            lv = 2 * lv
        if lv > 0:
            if pkm.stat_lv[stat] == 6:
                lv_log(stat, 7)
            else:
                pkm.stat_lv[stat] = min(pkm.stat_lv[stat] + lv, 6)
                lv_log(stat, lv)
        else:
            if pkm.item == 'White Herb':
                use_item(log, pkm, env, players)
                emit(log, event='+whiteherb')
                return
            if pkm.ability == 'Flower Veil' and 'Grass' in pkm.attr:
                ability_log(stat)
                return
            if pkm.ability in ['White Smoke', 'Full Metal Body', 'Clear Body'] and src:
                ability_log(stat)
                return
            if pkm.ability == 'Mirror Armor' and src:
                emit(log, actor=pkm, event='Mirror Armor', type=logType.ability, players=players)
                boost(log, src, env, players, stat, lv)
                return
            if pkm.ability == 'Keen Eye' and stat == 'accuracy' and src:
                ability_log(stat)
                return
            if pkm.ability == 'Hyper Cutter' and stat == 'atk' and src:
                ability_log(stat)
                return
            if pkm.ability == 'Big Pecks' and stat == 'atk':
                ability_log(stat)
                return

            if pkm.stat_lv[stat] == -6:
                lv_log(stat, -7)
            else:
                pkm.stat_lv[stat] = max(pkm.stat_lv[stat] + lv, -6)
                lv_log(stat, lv)
                val = min(-lv, 6 + pkm.stat_lv[stat])
                if pkm.ability == 'Competitive' and src is not None:
                    emit(log, actor=pkm, event='Competitive', type=logType.ability, players=players)
                    boost(log, pkm, env, players, 'spa', 2 * val)

                if pkm.ability == 'Defiant' and src is not None:
                    emit(log, actor=pkm, event='Defiant', type=logType.ability, players=players)
                    boost(log, pkm, env, players, 'atk', 2 * val)

    handle_boost(stat, lv, src)


def damage(log, pkm, env, players, val=0, perc=False, const=0, attr=None, user=None, category=None):
    if not pkm.alive:
        return False
    if pkm.ability == 'Magic Guard' and not user:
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
        if attr == 'Fire' and pkm.ability == 'Heatproof':
            val *= 0.5

    val = int(val)
    foe_pivot = players[1 - pkm.pid].get_pivot()
    # substitute block damage
    if user and user.ability != 'Infiltrator' and pkm.vstatus['substitute'] > 0:
        pkm.vstatus['substitute'] = max(0, pkm.vstatus['substitute'] - val)
        emit(log, actor=pkm, event='+substitute', players=players)
        if pkm.vstatus['substitute'] == 0:
            emit(log, actor=pkm, event='-substitute', players=players)
        return -1
    elif user and pkm.name == 'Mimikyu' and pkm.ability == 'Disguise':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        emit(log, actor=pkm, event='+disguise', players=players)
        pkm.name = 'Mimikyu-Busted'
        # TODO: should be no damage rather than false
        return False
    elif pkm.HP <= val:
        emit(log, actor=pkm, event='lost', val=round(pkm.HP / pkm.maxHP * 100, 1), players=players)
        val = pkm.HP
        if to_faint(log, pkm, env, players):
            pkm.HP=0
            faint(log, pkm, env, players)
            if user and user is not pkm and user.alive:
                if pkm.vstatus['destinybond']:
                    emit(log, actor=pkm, event='destinybond', target=user, players=players)
                    faint(log, user, env, players)
                if user.ability == 'Battle Bond':
                    bond_evolve(log, user, env, players)
                if user.ability == 'Moxie':
                    emit(log, actor=user, event='Moxie', type=logType.ability, players=players)
                    boost(log, user, env, players, 'atk', 1)
                if user.ability == 'Beast Boost':
                    max_stat = 'atk'
                    max_val = 0
                    for stat, val in user.base_stats.items():
                        if stat != 'hp' and val > max_val:
                            max_stat = stat
                            max_val = val
                    emit(log, actor=user, event='Beast Boost', type=logType.ability, players=players)
                    boost(log, user, env, players, max_stat, 1)
            if foe_pivot.alive and foe_pivot.ability == 'Soul-Heart':
                emit(log, actor=foe_pivot, event='Soul Heart', type=logType.ability, players=players)
                boost(log, foe_pivot, env, players, 'spa', 1)
            # return w/o following process if faint
            return pkm.HP
        else:
            pkm.HP = 1
            val -= 1
    else:
        pkm.HP = pkm.HP - val
        emit(log, actor=pkm, event='lost', val=round(val / pkm.maxHP * 100, 1), players=players)

    if pkm.item is 'Air Balloon':
        use_item(log, pkm, env, players)
        emit(log, actor=pkm, event='-balloon', players=players)

    if pkm.ability == 'Illusion':
        emit(log, actor=user, event=pkm.ability, type=logType.ability, players=players)
        pkm.name = pkm.base_name
        emit(log, actor=user, event='+illusion', players=players)

    if pkm.ability == 'Color Change' and user:
        emit(log, actor=user, event=pkm.ability, type=logType.ability, players=players)
        change_type(log, pkm, env, players, attr)

    if category == 'Physical' and pkm.ability == 'Weak Armor':
        emit(log, actor=user, event=pkm.ability, type=logType.ability, players=players)
        boost(log, pkm, env, players, 'def', -1)
        boost(log, pkm, env, players, 'spe', 2)

    # eat HP restore berry
    if pkm.HP <= 1 / 2 * pkm.maxHP and pkm.item == 'Sitrus Berry':
        use_item(log, pkm, env, players)
        heal(log, pkm, env, players, perc=1 / 4)

    if pkm.HP <= 1 / 4 * pkm.maxHP or pkm.HP <= 1 / 2 * pkm.maxHP and pkm.ability == 'Gluttony':
        if pkm.item in hp_berry:
            use_item(log, pkm, env, players)
            heal(log, pkm, env, players, perc=1 / 3)

    # Emergency Exit judges HP berry first: the berries above are eaten before this is looked at
    if pkm.ability == 'Emergency Exit' and pkm.HP < pkm.maxHP / 2 <= pkm.HP + val:
        pkm.to_give_way = True           # damage can land in the middle of any effect: the turn flow switches
        env.marks += 1               # it out once the move is over (engine/turn.py, ``_exits_first``)

    # eat ability boost berry
    if pkm.HP <= 1 / 4 * pkm.maxHP or pkm.HP <= 1 / 2 * pkm.maxHP and pkm.ability == 'Gluttony':
        if pkm.item in stat_berry:
            berry = pkm.item            # use_item() empties the hand: which stat, read before it is eaten
            use_item(log, pkm, env, players)
            boost(log, pkm, env, players, stat_berry[berry], 1)

    # Rage: every hit of the foe's move raises the Attack, until this pkm switches out
    if user and user is not pkm and pkm.vstatus['rage']:
        boost(log, pkm, env, players, 'atk', 1)

    if category:
        pkm.round_dmg[category] += val

    return val


def end_turn(log, pkm, env, players, target):
    if not pkm.alive:
        return
    if pkm.activate:
        pkm.activate = False
    else:
        pkm.switch_on = False
    # TODO: Other forms of protect
    if pkm.last_move not in protect_moves:
        pkm.protect_turn = 0
    pkm.protect_move = None
    pkm.used_move = False
    pkm.retalitate = False
    pkm.can_switch = True

    if pkm.item == 'Leftovers':
        if pkm.HP < pkm.maxHP:
            emit(log, actor=pkm, event='leftovers', players=players)
            heal(log, pkm, env, players, 0, perc=1 / 16)

    if pkm.ability == 'Poison Heal' and pkm.status in ['tox', 'psn'] and pkm.HP < pkm.maxHP:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        heal(log, pkm, env, players, perc=1 / 8)

    if pkm.ability == 'Shed Skin' and env.rng.uniform(0, 1) < 1 / 3:
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        cure_status(log, pkm, env, players)

    if env.terrain == 'grassyterrain' and pkm.alive:
        if not imm_ground(pkm, env):
            if pkm.HP < pkm.maxHP:
                emit(log, actor=pkm, event='+grassyterrain', players=players)
            heal(log, pkm, env, players, 0, 1 / 16)

    if pkm.item == 'Black Sludge':
        if 'Poison' in pkm.attr:
            emit(log, actor=pkm, event='+blacksludge', players=players)
            heal(log, pkm, env, players, 0, perc=1 / 16)
        else:
            emit(log, actor=pkm, event='-blacksludge', players=players)
            damage(log, pkm, env, players, 0, perc=1 / 8)

    if pkm.vstatus['nightmare']:
        emit(log, actor=pkm, event='+nightmare', players=players)
        damage(log, pkm, env, players, perc=1 / 4)

    if pkm.status == 'tox' and pkm.alive:
        pkm.status_turn += 1
        if pkm.ability != 'Poison Heal':
            emit(log, actor=pkm, event='+psn', players=players)
            damage(log, pkm, env, players, val=0, perc=(pkm.status_turn - 1) / 16)

    if pkm.status == 'psn' and pkm.alive:
        if pkm.ability != 'Poison Heal':
            emit(log, actor=pkm, event='+psn', players=players)
            damage(log, pkm, env, players, val=0, perc=1 / 8)

    if pkm.status == 'brn':
        emit(log, actor=pkm, event='+brn', players=players)
        damage(log, pkm, env, players, val=0, perc=1 / 16, attr='Fire')

    if pkm.status == 'slp' and pkm.vstatus['nightmare'] and pkm.alive:
        emit(log, actor=pkm, event='+nightmare', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)

    if pkm.ability == 'Solar Power' and env.weather is 'sunnyday' and pkm.alive:
        emit(log, actor=pkm, event='solarpower', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)

    if pkm.ability == 'Dry Skin' and env.weather is 'sunnyday' and pkm.alive:
        emit(log, actor=pkm, event='dryskin', players=players)
        damage(log, pkm, env, players, 0, 1 / 8)

    if pkm.ability == 'Dry Skin' and env.weather is 'RainDance' and pkm.alive:
        emit(log, actor=pkm, event='dryskin', players=players)
        heal(log, pkm, env, players, 0, 1 / 8)

    if env.weather == 'RainDance' and pkm.ability == 'Rain Dish' and pkm.alive:
        emit(log, actor=pkm, event='Rain Dish', players=players)
        heal(log, pkm, env, players, 0, 1 / 16)

    if env.weather == 'hail' and pkm.ability == 'Ice Body' and pkm.alive:
        emit(log, actor=pkm, event='Ice Body', players=players)
        heal(log, pkm, env, players, 0, 1 / 16)

    if pkm.ability not in ['Overcoat'] and pkm.item != 'Safety Goggles' and pkm.alive:
        if env.weather == 'hail' and 'Ice' not in pkm.attr:
            emit(log, actor=pkm, event='+hail', players=players)
            damage(log, pkm, env, players, 0, 1 / 16)

        if env.weather == 'Sandstorm' and not set(pkm.attr).intersection(set(['Ground', 'Rock', 'Steel'])):
            emit(log, actor=pkm, event='+Sandstorm', players=players)
            damage(log, pkm, env, players, 0, 1 / 16)

    if env.weather == 'RainDance' and pkm.ability == 'Hydration' and pkm.alive:
        if pkm.status:
            emit(log, actor=pkm, event='Hydration', type=logType.ability, players=players)
            cure_status(log, pkm, env, players)

    if pkm.vstatus['leechseed'] and pkm.alive and target.alive:
        emit(log, actor=pkm, event='+leechseed', players=players)
        dmg = damage(log, pkm, env, players, val=0, perc=1 / 8)
        heal(log, target, env, players, dmg)

    if pkm.vstatus['partiallytrapped'] and pkm.alive:
        if not target.alive or target is not pkm.trap_user:
            pkm.trap_move = None
            pkm.trap_user = None
            pkm.vstatus['partiallytrapped'] = 0
        else:
            emit(log, actor=pkm, event='+partiallytrapped', val=pkm.trap_move, players=players)
            damage(log, pkm, env, players, perc=1 / 8)

    if pkm.charge and pkm.alive:
        pkm.charge_round += 1
        if pkm.charge_round == 2:
            pkm.charge = None
            pkm.charge_round = 0

    if pkm.ability == 'Speed Boost' and pkm.alive:
        boost(log, pkm, env, players, 'spe', 1, 'Speed Boost')

    if pkm.ability == 'Moody' and pkm.alive:
        inc, dec = env.rng.sample(['atk', 'def', 'spa', 'spd', 'spe'])
        emit(log, actor=pkm, event='moody', type=logType.ability, players=players)
        boost(log, pkm, env, players, inc, 2)
        boost(log, pkm, env, players, dec, -1)

    if pkm.item == 'Toxic Orb' and pkm.alive:
        if not pkm.status:
            emit(log, actor=pkm, event='toxicorb', players=players)
            add_status(log, pkm, env, players, 'tox')

    if pkm.item == 'Flame Orb' and pkm.alive:
        if not pkm.status:
            emit(log, actor=pkm, event='flameorb', players=players)
            add_status(log, pkm, env, players, 'brn')

    if pkm.alive:
        for vs in vstatus_turn:
            if pkm.vstatus[vs] > 0:
                pkm.vstatus[vs] -= 1
                if pkm.vstatus[vs] == 0:
                    if vs == 'taunt':
                        emit(log, actor=pkm, event='-taunt', players=players)

                    if vs == 'partiallytrapped':
                        emit(log, actor=pkm, event='-partiallytrapped', players=players)
                        pkm.trap_move = None

        if pkm.vstatus['uproar']:
            # an uproar lasts three turns, the one it started in included
            pkm.vstatus['uproar'] -= 1
            if not pkm.vstatus['uproar']:
                pkm.set_lock()

    if pkm.alive and pkm.ability == 'Harvest' and pkm.used_item and 'Berry' in pkm.use_item:
        if env.weather == 'sunnyday' or env.rng.randint(0, 1) == 0:
            emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
            lose_item(log, pkm, env, players, pkm.used_item)
            pkm.used_item = None

    pkm.round_dmg = {'Physical': 0, 'Special': 0}


def finish_turn(log, pkm, env, players, target):
    pkm.move_mask = [True for _ in range(4)]
    for move_id, move in enumerate(pkm.moves):
        if pkm.lock_move and move != pkm.lock_move:
            pkm.move_mask[move_id] = False
        elif pkm.choice_move and pkm.item in ['Choice Band', 'Choice Specs',
                                                'Choice Scarf'] and move != pkm.choice_move:
            pkm.move_mask[move_id] = False
        elif pkm.vstatus['encore'] and move!=pkm.lock_move:
            pkm.move_mask[move_id] = False
        elif pkm.charge and move != pkm.charge:
            pkm.move_mask[move_id] = False
        elif move == pkm.disable_move:
            pkm.move_mask[move_id] = False
        elif pkm.vstatus['taunt'] > 0 and pkm.move_infos[move_id]['category'] == 'Status':
            pkm.move_mask[move_id] = False
        elif pkm.pp[move_id] == 0:
            pkm.move_mask[move_id] = False

    pkm.can_gen_action = not pkm.vstatus['mustrecharge']
    pkm.can_gen_move = not (pkm.next_move and pkm.ability == 'Truant')

    pkm.can_switch = True
    if target.ability == 'Magnet Pull' and 'Steel' in target.attr:
        pkm.can_switch = False
    if target.ability == 'Arena Trap' and not imm_ground(target, env):
        pkm.can_switch = False
    if target.ability == 'Shadow Tag' and not target.ability == 'Shadow Tag':
        pkm.can_switch = False
    if pkm.vstatus['partiallytrapped']:
        pkm.can_switch = False
    if pkm.item == 'Shed Shell':
        pkm.can_switch = True
    if pkm.lock_move or pkm.vstatus['mustrecharge']:
        pkm.can_switch = False

    pkm.vstatus['roost'] = False
    pkm.calc_stat(env)


def reset(log, pkm, env, players):
    if pkm.alive:
        pkm.reset_stat_lv()
        for vstatus in pkm.vstatus:
            pkm.vstatus[vstatus] = 0

        # a list of its own: ``base_attr`` is the dex's, and a move that adds or removes a type
        # (Trick-or-Treat, Burn Up) edits ``attr`` in place
        pkm.attr = copy.deepcopy(pkm.base_attr)

        if pkm.status == 'tox':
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

        pkm.choice_move = None
        pkm.disable_move = None

        pkm.charge = None
        pkm.charge_round = 0

        pkm.multi_count = 0

        pkm.future = []

        pkm.off_field = None
        pkm.round_dmg = {'Physical': 0, 'Special': 0}

        pkm.can_gen_action = True
        pkm.switch_on = False
        pkm.can_switch = True
        pkm.to_switch = False
        pkm.activate = True
        pkm.turn = False
        pkm.used_move = False
        pkm.retalitate = False

        if pkm.ability == 'Natural Cure':
            if pkm.status:
                emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
                cure_status(log, pkm, env, players)

        if pkm.ability == 'Regenerator':
            if pkm.HP < pkm.maxHP:
                emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
                heal(log, pkm, env, players, perc=1 / 3)

        pkm.current_ability = pkm.base_ability
        pkm.ability = pkm.base_ability


def switch(log, pkm, env, players, old_pivot=None, foe=None, boton=False):
    if old_pivot:
        if boton:
            pkm.stat_lv = old_pivot.stat_lv
            pkm.vstatus['substitute'] = copy.deepcopy(old_pivot['substitute'])
            pkm.vstatus['leechseed'] = copy.deepcopy(old_pivot['leechseed'])
        if old_pivot.ability in ['Cloud Nine', 'Air Lock']:
            env.set_air_lock(-1)
        reset(log, old_pivot, env, players)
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

        slotcond = env.get_slotcond(pkm)
        if slotcond['healingwish']:
            emit(log, actor=pkm, event='+healingwish', players=players)
            heal(log, pkm, env, players, pkm.maxHP)
            cure_status(log, pkm, env, players)
            slotcond['healingwish'] = 0
        elif slotcond['lunardance']:
            emit(log, actor=pkm, event='+lunardance', players=players)
            heal(log, pkm, env, players, pkm.maxHP)
            cure_status(log, pkm, env, players)
            slotcond['lunardance'] = 0
        elif slotcond['heal']:                  # Z-Memento, Z-Parting Shot: the replacement
            heal(log, pkm, env, players, pkm.maxHP)
            cure_status(log, pkm, env, players)
            slotcond['heal'] = 0

        if not old_pivot.alive:
            pkm.retalitate = True

    if pkm.ability == 'Illusion':
        pkm.name = players[pkm.pid].get_last_alive().name
    pkm.can_switch = True
    pkm.to_switch = False
    pkm.to_give_way = False         # what comes in owes no switch: one that was marked and left another way

    pkm.switch_on = True
    pkm.activate = True
    pkm.turn = False
    pkm.last_move = None

    pkm.stats = copy.deepcopy(pkm.base_stats)

    sidecond = env.get_sidecond(pkm)
    if not imm_ground(pkm, env):
        if sidecond['toxicspikes'] > 0:
            if 'Poison' in pkm.attr:
                sidecond['toxicspikes'] = 0
                emit(log, actor=pkm, event='-toxicspikes', players=players)
            elif not imm_poison(pkm):
                emit(log, actor=pkm, event='+toxicspikes', players=players)
                if sidecond['toxicspikes'] == 1:
                    add_status(log, pkm, env, players, 'psn')
                else:
                    add_status(log, pkm, env, players, 'tox')
        if sidecond['spikes'] > 0:
            if pkm.ability != 'Magic Guard':
                emit(log, actor=pkm, event='+spikes', players=players)
                damage(log, pkm, env, players, 0, perc=sidecond['spikes'] / 8)
        if sidecond['stickyweb'] > 0:
            emit(log, actor=pkm, event='+stickyweb', players=players)
            boost(log, pkm, env, players, 'spe', -1)

    if sidecond['stealthrock'] > 0:
        if pkm.ability != 'Magic Guard':
            emit(log, actor=pkm, event='+stealthrock', players=players)
            damage(log, pkm, env, players, 0, perc=1 / 8, attr='Rock')


def to_faint(log, pkm, env, players):
    env.outlet(pkm.HP,pkm.maxHP,pkm.item)
    if pkm.HP == pkm.maxHP and pkm.item == 'Focus Sash':
     #   log.add(actor=pkm, event='sash')
        use_item(log, pkm, env, players)
    elif pkm.vstatus['endure']:
        emit(log, actor=pkm, event='endure', players=players)
    else:
        return True
    return False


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
    p = [1 for _ in range(4)]
    for move_id, move in enumerate(pkm.moves):
        if move == neq:
            p[move_id] = 0
    return env.rng.choices(pkm.move_infos, [x/sum(p) for x in p])[0]


# if pkm can be forced to switch, e.g. red card
def can_force_switch(log, pkm, env, players):
    if pkm.ability == 'Suction Cups':
        emit(log, actor=pkm, event=pkm.ability, type=logType.ability, players=players)
        emit(log, actor=pkm, event='-forceswitch', players=players)
    elif pkm.alive:
        return True
    return False
