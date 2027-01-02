"""BetaPlayer's AI.  Its choices are its own (``find_best_action``, ``find_best_switch`` and what they ask), and so
is what it believes of the other side: a set from the usage statistics (``get_moveset``) and the stats worked out
from it (``calc_stats``, ``gen_stats``).  What it asks about the battle -- what a move would do, whether a move can
reach its target -- it asks the engine (``engine/queries.py``), over views built from the observation
(``engine/views.py``).  Until stage 3 of the architecture refactor it kept a copy of the damage formula here;
``tests/old_ai_scoring.py`` keeps it as it was, and ``tests/test_old_ai_queries.py`` holds the two against each
other.

What Beta rates a move by is its policy and did not change: the formula without the critical hit and the roll, no
account of the chance to hit.  Asking uses nothing up, changes nothing and draws nothing.
"""
import random

from data.moves import Moves
from data.pokedex import pokedex
from data.moveset import Moveset
from engine import queries
from engine import views

from data.keys import dex_key, move_to_key, pkm_to_key
from engine.legality import allowed_move

from ai.legacy.tool import _estimated_hp, _views_for_rating, hit_chance, rate_move
from ai.smart_ai.knowledge import dex_ability, generic_stab, guess_spread
from data.stats import Nature
from engine.ids import ActionType, Status, SwitchType
from engine.rules.items import MEGA_STONES as mega_stones


def find_status_move(user, target, env, mask):
    total_moves = []
    for move_info in user['moves']:
        if mask[move_info['move_id']]:
            move_name = move_to_key(move_info['name'])
            move = Moves[move_name]
            if move['category'] == 'Status' and check_useful(user, target, move, env):
                total_moves.append(move_info)

    return total_moves, 0.2


def check_utvs(user, target, env, mask):
    for move_info in user['moves']:
        if mask[move_info['move_id']] and move_info['name'] in ['U-Turn', 'Volt Switch']:
            name = move_to_key(move_info['name'])
            if check_useful(user, target, Moves[name], env):
                return move_info, 0.2

    return None, 0


def find_best_move(user, target, env, mask=None):
    if target is None or not target.get('name'):
        return None, 0
    _, max_threat = find_threaten_move(user, target, env, mask)
    if not max_threat['move']:
        return None, 0
    _, foe_max_threat = find_threaten_move(target, user, env)
    if foe_max_threat['dmg'] > 0 and foe_max_threat['dmg'] >= max_threat['dmg'] and target['spe'] > user['spe']:
        return None, 0
    return max_threat['move'], 4 * pow(max_threat['dmg'], 3)


def find_best_counter(team, target, env, except_pivot=True):
    max_weight = 0
    best_pkm = None
    if target is None or not target.get('name'):
        return None, 0
    for pkm in team:
        if except_pivot and pkm['is_pivot'] or not pkm['alive']:
            continue
        foe_threaten_moves, max_foe_threat = find_threaten_move(target, pkm, env)
        threat = max_foe_threat['dmg']
        weight = 1 - 1 / threat if threat > 0 else 0.0    # (threat 0 used to divide by zero)
        if weight >= max_weight:
            max_weight = weight
            best_pkm = pkm

    if best_pkm is None or max_weight < 0.2:
        return None, 0                                    # no placeholder with a tiny weight (pending 76:
    return best_pkm, max_weight                           # it used to win the draw and crash the move)


def find_best_check(team, target, env, except_pivot=True):
    max_weight = 0
    best_pkm = None
    print('target:',target)
    if target is None or not target.get('name'):
        return None, 0
    for pkm in team:
        weight = 1
        if except_pivot and pkm['is_pivot'] or not pkm['alive']:
            continue
        foe_threaten_moves, max_foe_threat = find_threaten_move(target, pkm, env)
        if foe_threaten_moves:
            weight *= 0.2
            if target['spe'] > pkm['spe']:
                weight = 0
        my_threaten_moves, max_my_threat = find_threaten_move(pkm, target, env)
        if not my_threaten_moves:
            weight *= 0.2
        if weight >= max_weight:
            max_weight = weight
            best_pkm = pkm

    if best_pkm is None or max_weight < 0.2:
        return None, 0
    return best_pkm, max_weight


def find_threaten_move(user, target, env, mask=None):
    threaten_moves = {}
    max_threat = {'move': None, 'dmg': 0.0}    # shaped even when nothing threatens: the readers
    if not target.get('alive', True):          # index 'dmg' either way, and a fainted target is
        return threaten_moves, max_threat      # no matchup at all (pending 76: it divided by hp 0)
    usable = []
    for move_name in user['moves']:
        if mask is not None:
            move_id = move_name['move_id']
            if not mask[move_id]:
                continue
        if type(user['moves']) is dict:
            name = move_name
        else:
            name = move_name['name']
        move_key = move_to_key(name)
        move = Moves.get(move_key)
        if move is None:
            continue                       # a statistics placeholder (Ditto's set says 'Nothing')
        if check_useful(user, target, move, env):
            dmg = calc_dmg(user, target, move, env)
            usable.append((move_key, move, dmg))
    scored = [(move_key, move, dmg, hit_chance(user, target, move, env)) for move_key, move, dmg in usable]
    _, foe_view, _ = _views_for_rating(user, target, env)
    hp = _estimated_hp(target, foe_view) or 1.0   # alive: hp_perc rounds 1/304 to 0.0, so at least 1
    for idx, (move_key, move, dmg, _acc) in enumerate(scored):
        others = [(m, d, a) for j, (_, m, d, a) in enumerate(scored) if j != idx]
        rated = rate_move(user, target, move, env, dmg, other_moves=others)
        perc = rated / hp
        if perc >= 1 / 2:
            threaten_moves[move_key] = perc
        if max_threat['dmg'] < perc:
            max_threat['move'] = move
            max_threat['dmg'] = perc

    return threaten_moves, max_threat


def find_move_id(pkm, move):
    for move_info in pkm['moves']:
        if move['name'] == move_info['name']:
            return move_info['move_id']


def get_moveset(name):
    full_name = name
    for mega in mega_stones.values():
        if mega.lower() == name:
            full_name += 'mega'
            if name == 'charizard':
                full_name += 'y'
                break
    if full_name in Moveset:
        return Moveset[full_name]
    if name in Moveset:
        return Moveset[name]
    return generic_moveset(name)


def generic_moveset(name):
    """The set Beta believes for a species the usage statistics do not have (355 of the 500 preset
    teams have one, pending issue 76: the lookup used to raise KeyError and the lead was never
    chosen).  The strategy AI prior's rules of thumb (``ai/smart_ai/knowledge.py``): a typical
    competitive spread, a stock STAB of each type, the most plausible ability."""
    dex = pokedex[dex_key(name)]
    physical = dex['baseStats']['atk'] >= dex['baseStats']['spa']
    evs, nature = guess_spread(dex['baseStats'])
    moves = dict((move['name'], 0.5) for move in generic_stab(dex['types'], physical))
    return {'name': name, 'ability': dex_ability(dex) or '', 'item': 'Leftovers',
            'nature': nature, 'spread': evs, 'moves': moves}


def find_best_action(team, foe_team, pivot_id, foe_pivot_id, masks, env):
    pivot = team[pivot_id]
    foe_pivot = foe_team[foe_pivot_id]
    for pkm in foe_team:
        name = pkm_to_key(pkm['name'])
        calc_stats(pkm, get_moveset(name), env)

    # greedy move, means deal max damage to target
    greedy_move, greedy_move_prob = find_best_move(pivot, foe_pivot, env, masks['move'])

    # greedy counter, means can endure the hit of threat move, and deal max damage to target
    greedy_counter, greedy_counter_prob = find_best_counter(team, foe_pivot, env)

    # greedy counter, means can deal max damage to target
    greedy_check, greedy_check_prob = find_best_check(team, foe_pivot, env)

    # predict foe counter
    predict_foe_counter, predict_foe_counter_prob = find_best_counter(foe_team, pivot, env)

    # predict foe check
    predict_foe_check, predict_foe_check_prob = find_best_check(foe_team, pivot, env)

    # predict move for foe counter
    predict_counter_move, predict_counter_move_prob = find_best_move(pivot, predict_foe_counter, env, masks['move'])

    # predict counter switch for best foe counter
    predict_counter_switch, predict_counter_switch_prob = find_best_counter(team, predict_foe_counter, env)

    # predict check switch for best foe check
    predict_check_switch, predict_check_switch_prob = find_best_check(team, predict_foe_counter, env)

    # predict move for foe check
    predict_check_move, predict_check_move_prob = find_best_move(pivot, predict_foe_check, env, masks['move'])

    # random
    random_moves, random_moves_prob = find_status_move(pivot, foe_pivot, env, masks['move'])
    utvs, utvs_prob = check_utvs(pivot, foe_pivot, env, masks['move'])

    try:
        print(pivot['name'], foe_pivot['name'])
        print('greedy move', greedy_move['name'], greedy_move_prob)
        print('greedy check', greedy_check['name'], greedy_check_prob)
        print('greedy counter', greedy_counter['name'], greedy_counter_prob)

        print('predict counter foe', predict_foe_counter['name'], predict_foe_counter_prob)
        print('predict counter move', predict_counter_move['name'], predict_counter_move_prob)
        print('predict counter switch', predict_counter_switch['name'], predict_counter_switch_prob)
        print('predict check switch', predict_check_switch['name'], predict_check_switch_prob)

        print('predict check foe', predict_foe_check['name'], predict_foe_check_prob)
        print('predict check move', predict_check_move['name'], predict_check_move_prob)
    except TypeError as e:
        pass

    if not random_moves:
        random_moves_prob = 0
    if utvs_prob:
        utvs_prob += predict_check_switch_prob / 2
        predict_check_switch_prob /= 2

        utvs_prob += predict_counter_switch_prob / 2
        predict_counter_switch_prob /= 2

        utvs_prob += greedy_counter_prob / 2
        greedy_counter_prob /= 2

        utvs_prob += greedy_check_prob / 2
        greedy_check_prob /= 2

    if not masks['switch']:
        predict_check_switch_prob = 0
        predict_counter_switch_prob = 0
        greedy_counter_prob = 0
        greedy_check_prob = 0

    action_space = [greedy_move, greedy_counter, greedy_check, predict_counter_move, predict_check_move,
                    predict_counter_switch, predict_check_switch, random_moves, utvs]

    probs = [greedy_move_prob, greedy_counter_prob, greedy_check_prob, predict_counter_move_prob,
             predict_check_move_prob, predict_counter_switch_prob, predict_check_switch_prob, random_moves_prob,
             utvs_prob]

    sum_p = sum(probs)
    if sum_p == 0:
        # nothing is worth choosing (e.g. locked into a move that cannot touch the foe): the first
        # move the mask still allows
        return allowed_move(pivot['moves'], masks['move'])
    probs = [p/sum_p for p in probs]

    action = random.choices(action_space, probs)[0]
    print('action', action)
    if type(action) is list:
        action = random.choice(random_moves)
    if 'lv' in action:
        action = {'type': ActionType.Switch, 'item': action['id']}
    else:
        action_type = ActionType.Common
        move_id = find_move_id(pivot, action)
        if move_id is None:
            # the drawn move is not one this seat knows (an assumed set diverging from the observation):
            # take the first move the mask still allows instead of handing None to the mask (pending 76)
            return allowed_move(pivot['moves'], masks['move'])
        if masks['mega']:
            action_type = ActionType.Mega
        else:
            if masks['z'][move_id]:
                action_type = ActionType.Z_Move
        action = {'type': action_type, 'item': move_id}

    return action


def find_best_switch(team, foe_team, pivot_id, foe_pivot_id, env, switch_type):
    pivot = team[pivot_id]
    foe_pivot = foe_team[foe_pivot_id]
    for pkm in foe_team:
        name = pkm_to_key(pkm['name'])
        calc_stats(pkm, get_moveset(name), env)

    # greedy counter, means can endure the hit of threat move, and deal max damage to target
    greedy_counter, greedy_counter_prob = find_best_counter(team, foe_pivot, env)

    # greedy counter, means can deal max damage to target
    greedy_check, greedy_check_prob = find_best_check(team, foe_pivot, env)
    print('greedy check',greedy_check)
    # predict foe counter
    predict_foe_counter, predict_foe_counter_prob = find_best_counter(foe_team, pivot, env)

    # predict counter switch for best foe counter
    predict_counter_switch, predict_counter_switch_prob = find_best_counter(team, predict_foe_counter, env)

    # predict check switch for best foe check
    predict_check_switch, predict_check_switch_prob = find_best_check(team, predict_foe_counter, env)

    # predict work
    if switch_type == SwitchType.Common:
        greedy_counter_prob *= 2
    # no need to predict
    elif foe_pivot['alive']:
        predict_check_switch_prob = 0
        predict_counter_switch_prob = 0
        greedy_check_prob *= 2

    action_space = [greedy_counter, greedy_check, predict_counter_switch, predict_check_switch]
    probs = [greedy_counter_prob, greedy_check_prob, predict_counter_switch_prob, predict_check_switch_prob]

    print('action space',action_space)
    print(probs)
    if not any(probs):
        # nothing is worth choosing: send in the first one that can come in, as the engine takes it
        # (pending 76: this read the placeholder's ['id'] or handed one in)
        for mon in team:
            if mon['alive'] and not mon['is_pivot']:
                return {'type': ActionType.Switch, 'item': mon['id']}
        return {'type': ActionType.Switch, 'item': pivot['id']}
    probs = [p/sum(probs) for p in probs]

    action = random.choices(action_space, probs)[0]

    return {'type': ActionType.Switch, 'item': action['id']}


def gen_action(obs):
    team = obs['my_team']
    foe_team = obs['foe_team']
    env = obs['env']
    with views.OfThisDecision():          # the Pokemon of this observation are asked of once, however many moves
        return find_best_action(team['pkms'], foe_team['pkms'], team['pivot'], foe_team['pivot'], team['masks'], env)


def gen_switch(obs, switch_type):
    team = obs['my_team']
    foe_team = obs['foe_team']
    env = obs['env']
    with views.OfThisDecision():
        return find_best_switch(team['pkms'], foe_team['pkms'], team['pivot'], foe_team['pivot'], env, switch_type)


def calc_stats(user, moveset, env):
    """Give ``user``, a Pokemon of the other side, what Beta believes of it, written into its dictionary (the policy
    reads it there): the set ``moveset`` the usage statistics give its species; its battle stats worked out from it
    by ``gen_stats`` and the engine (``queries.stat_values``: with its stages, its status and the field), and its HP
    as the estimated maximum times the fraction that is seen; and under ``'raw'`` the six raw stats, which is how a
    view of it knows them (``engine/views.py``)."""
    user.update(moveset)
    believed = views.believed(user, gen_stats(user, moveset), views.Field(env))
    user['raw'] = believed.stats
    user.update({'maxhp': believed.maxHP, 'atk': believed.Atk, 'def': believed.Def, 'spa': believed.Satk,
                 'spd': believed.Sdef, 'spe': believed.Spe, 'eva': believed.Eva, 'acc': believed.Acc,
                 'hp': believed.HP})


def gen_stats(user, moveset):
    lv = user['lv']
    ivs = {'hp': 31, 'atk': 31, 'def': 31, 'spa': 31, 'spd': 31, 'spe': 31}
    print
    evs = moveset['spread']
    nature = moveset['nature']
    sp = pokedex[dex_key(user['name'])]['baseStats']
    stats = {'hp': int((sp['hp'] * 2 + ivs['hp'] + evs['hp'] / 4) * lv / 100 + 10 + lv)}
    for ID in ['atk', 'def', 'spa', 'spd', 'spe']:
        stats[ID] = int((sp[ID.lower()] * 2 + ivs[ID] + evs[ID] / 4) * lv / 100 + 5)
    boost = Nature.get(nature)                     # Hardy and its kin raise and lower nothing
    if boost is not None:                          # (pending 76: the table only has the 20 that do)
        buf, deb = boost
        buf = buf.lower()
        deb = deb.lower()
        stats[buf] = int(stats[buf] * 1.1)
        stats[deb] = int(stats[deb] * 0.9)
    return stats


def calc_dmg(user, target, move, env):
    """What ``move`` of ``user`` would do to ``target``, as Beta rates it: the engine's answer (``queries.damage``)
    without the critical hit and the roll; a move of fixed damage by that damage.  Either may be one of the seat's
    own Pokemon or one of the other side with what ``calc_stats`` gave it."""
    mine, foe, field = views.ask(user, target, env)
    asked = queries.damage(mine, foe, move, field, False)
    if asked.fixed is not None:
        return asked.fixed
    return asked.before * asked.stab * asked.type_buff * asked.other


def check_useful(user, target, move, env):
    """Whether ``move`` of ``user`` can reach ``target`` as things are (``queries.turned_away``): why it cannot is
    the engine's to act on; Beta only asks whether it can."""
    mine, foe, field = views.ask(user, target, env)
    return queries.turned_away(mine, foe, move, field) is None


if __name__ == '__main__':
    my_team = obs['my_team']
    my_pkms = my_team['pkms']
    foe_team = obs['foe_team']
    foe_pkms = foe_team['pkms']
    env = obs['env']
    for pkm in foe_pkms:
        name = pkm_to_key(pkm['name'])
        calc_stats(pkm, Moveset[name], env)
    # print(foe_pkms)

    #  for user in my_pkms:
    #    for target in foe_pkms:
    #    find_threaten_move(user, target, env)
    print(find_best_action(my_pkms, foe_pkms, my_team['pivot'], foe_team['pivot'], my_team['masks'], env))
