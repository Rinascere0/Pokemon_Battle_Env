"""AlphaPlayer's AI.  Its choices are its own (``find_best_action``, ``find_best_switch``); what it asks about
the battle -- the stats of a Pokemon of the other side, what a move would do, whether a move can reach its
target -- it asks the engine (``engine/queries.py``), over views built from the observation (``engine/views.py``).
Until stage 3 of the architecture refactor it kept a copy of the damage formula here; ``tests/old_ai_scoring.py``
keeps it as it was, and ``tests/test_old_ai_queries.py`` holds the two against each other.

Alpha and Beta share ``rate_move`` for move selection (pending issues 116, 117):
when on-hit damage creates a qualitative change (at least half of the target's HP --
2HKO or OHKO), the move is rated by raw damage; otherwise by expected damage
(``dmg * acc`` via ``queries.accuracy``).  OHKO moves are suppressed when another
usable non-OHKO move already gives a sure plan (100%-accurate >= 50% / KO, or a
reliable KO at >= 80% accuracy), and otherwise rated by their expected value.
Asking uses nothing up, changes nothing and draws nothing.
"""
import random

from data.moves import Moves
from data.pokedex import pokedex
from engine import queries
from engine import views

from data.keys import dex_key, move_to_key, pkm_to_key
from engine.legality import allowed_move

from data.keys import dex_key, move_to_key
from data.stats import Nature, gen_stats
from engine.ids import ActionType, Status, SwitchType
from engine.legality import allowed_move


def gen_setting_from_import(user):
    ivs = {
        'hp': 31, 'atk': 31, 'def': 31, 'spa': 31, 'spd': 31, 'spe': 31
    }
    evs = {
        'hp': 0, 'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0
    }
    sp = pokedex[dex_key(user['name'])]['baseStats']

    return sp, ivs, evs


def find_status_move(user, target, env, mask):
    total_moves = []
    for move_info in user['moves']:
        if mask[move_info['move_id']]:
            move_name = move_to_key(move_info['name'])
            move = Moves[move_name]
            if move['category'] == 'Status' and check_useful(user, target, move, env):
                total_moves.append(move_info)

    return total_moves


def check_utvs(user, target, env, mask):
    for move_info in user['moves']:
        if mask[move_info['move_id']] and move_info['name'] in ['U-Turn', 'Volt Switch']:
            name = move_to_key(move_info['name'])
            if check_useful(user, target, Moves[name], env):
                return move_info


QUALITATIVE_FRAC = 0.5      # >= half HP (2HKO / OHKO): raw damage matters, not accuracy
RELIABLE_KO_ACC = 0.8       # a reliable non-OHKO KO suppresses gambling on a 30% OHKO


def _views_for_rating(user, target, env):
    """Views of ``user`` and ``target`` with Acc/Eva/HP populated (Alpha leaves foe ``raw`` unset
    until asked)."""
    raw = (lambda: gen_stats(target)) if ('raw' not in target and 'maxhp' not in target) else None
    return views.ask(user, target, env, raw)


def _estimated_hp(target, foe_view=None):
    """Estimated current HP of ``target`` for qualitative-threshold and OHKO checks."""
    hp = target.get('hp')
    if hp is not None and hp > 0:
        return float(hp)
    if foe_view is not None and foe_view.HP > 0:
        return float(foe_view.HP)
    hp_perc = target.get('hp_perc')
    if hp_perc is not None and hp_perc > 0:
        if target.get('maxhp'):
            return float(target['maxhp']) * float(hp_perc)
        if target.get('raw'):
            return float(target['raw']['hp']) * float(hp_perc)
        return float(gen_stats(target)['hp']) * float(hp_perc)
    if foe_view is not None and foe_view.maxHP > 0:
        return 1.0              # alive with hp_perc rounded to 0.0 (e.g. 1/304): at least 1 HP
    return 0.0


def hit_chance(user, target, move, env):
    """Chance in [0, 1] that ``move`` hits ``target`` once not turned away (1.0 when it cannot miss)."""
    if move.get('accuracy') is None:
        return 1.0
    mine, foe, field = _views_for_rating(user, target, env)
    acc = queries.accuracy(mine, foe, move, field, False)
    if acc is None:
        return 1.0
    return max(0.0, min(1.0, float(acc)))


def rate_move(user, target, move, env, dmg, other_moves=()):
    """Rate one usable move of ``user`` against ``target`` (pending issues 116, 117).

    - Regular damaging moves: raw damage when on-hit damage crosses a qualitative threshold
      (``>= 50%`` of target's current HP -- 2HKO or OHKO); expected damage (``dmg * acc``)
      otherwise.
    - OHKO moves: suppressed (rated ``0.0``) when another usable non-OHKO move already gives
      a sure plan (100%-accurate ``>= 50%`` / KO, or reliable KO at ``>= 80%`` accuracy), and
      otherwise rated by expected value (``acc * target_hp``).
    """
    if dmg <= 0:
        return 0.0
    acc = hit_chance(user, target, move, env)
    if acc <= 0:
        return 0.0
    _, foe, _ = _views_for_rating(user, target, env)
    target_hp = _estimated_hp(target, foe)
    if 'ohko' in move:
        for other_move, other_dmg, other_acc in other_moves:
            if 'ohko' in other_move or other_dmg <= 0 or other_acc <= 0:
                continue
            if target_hp > 0:
                if other_acc >= 1.0 and other_dmg >= QUALITATIVE_FRAC * target_hp:
                    return 0.0              # a sure-hit KO or sure-hit 2HKO exists
                if other_acc >= RELIABLE_KO_ACC and other_dmg >= target_hp:
                    return 0.0              # a reliable KO exists: no need to gamble on 30% OHKO
            elif other_acc >= 1.0:
                return 0.0
        return (acc * target_hp) if target_hp > 0 else (acc * dmg)
    if target_hp > 0 and dmg >= QUALITATIVE_FRAC * target_hp:
        return float(dmg)                   # qualitative change (>= 50% or KO): raw damage only
    return float(dmg) * acc                 # no qualitative change: expected damage


def find_best_move(user, target, env, mask=None):
    best_move = None
    max_dmg = -1
    if mask is None:
        mask = [1 for _ in range(4)]
    usable = []
    for move_info in user['moves']:
        if mask[move_info['move_id']]:
            move_name = move_to_key(move_info['name'])
            move = Moves[move_name]
            if check_useful(user, target, move, env):
                dmg = calc_dmg(user, target, move, env)
                usable.append((move_info, move, dmg))
    scored = [(move_info, move, dmg, hit_chance(user, target, move, env)) for move_info, move, dmg in usable]
    for idx, (move_info, move, dmg, _acc) in enumerate(scored):
        others = [(m, d, a) for j, (_, m, d, a) in enumerate(scored) if j != idx]
        rated = rate_move(user, target, move, env, dmg, other_moves=others)
        if rated > max_dmg:
            best_move = move_info
            max_dmg = rated
    return best_move, max_dmg


def find_best_foe(user, team, env):
    foe = None
    min_dmg = 10000
    for pkm in team:
        _, dmg = find_best_move(user, pkm, env)
        if dmg < min_dmg:
            foe = pkm
            min_dmg = dmg
    return foe, min_dmg


def find_best_counter(team, target, env, except_pivot=True):
    max_dmg = 0
    best_pkm = None
    #  print('myalive:')
    for pkm in team:
        if except_pivot and pkm['is_pivot']:
            #         print('mypivot', pkm)
            continue
        if pkm['alive']:
            #        print(pkm)
            _, dmg = find_best_move(pkm, target, env)
            if dmg > max_dmg:
                best_pkm = pkm
                max_dmg = dmg
    # print(best_pkm)
    return best_pkm


def find_best_action(team, foe_team, pivot_id, foe_pivot_id, masks, env):
    pivot = team[pivot_id]
    foe_pivot = foe_team[foe_pivot_id]
    # greedy
    greedy_move, greedy_dmg = find_best_move(pivot, foe_pivot, env, masks['move'])
    greedy_switch = find_best_counter(team, foe_pivot, env)
    # predict
    best_foe, _ = find_best_foe(pivot, foe_team, env)
    predict_move, predict_dmg = find_best_move(pivot, best_foe, env, masks['move'])
    predict_switch = find_best_counter(team, best_foe, env)
    # random
    random_moves = find_status_move(pivot, foe_pivot, env, masks['move'])
    utvs = check_utvs(pivot, foe_pivot, env, masks['move'])

    def print_move():
        print(pivot['name'], foe_pivot['name'])
        print('movemask', masks['move'])
        print('greedy', greedy_move['name'], greedy_dmg)
        if greedy_switch:
            print('greedy switch', greedy_switch['name'], greedy_dmg)
        print('best foe', best_foe['name'])
        print('pred move', predict_move['name'], predict_dmg)
        if predict_switch:
            print('pred switch', predict_switch['name'])

    action_space = [greedy_move, greedy_switch, predict_move, predict_switch, random_moves, utvs]

    greedy_move_prob = 0.45 * (greedy_move is not None)
    if greedy_dmg < 100:
        greedy_move_prob /= 3
    greedy_switch_prob = 0.15 * (greedy_switch is not None and greedy_switch['id'] != pivot_id) * masks['switch']
    predict_move_prob = 0.15 * (predict_move is not None)
    if predict_dmg < 100:
        predict_move_prob /= 5
    predict_switch_prob = 0.1 * (predict_switch is not None and predict_switch['id'] != pivot_id) * masks['switch']
    random_moves_prob = 0.1 * (len(random_moves) > 0)
    utvs_prob = 0.15 * (utvs is not None)

    if utvs_prob:
        if greedy_switch_prob:
            utvs_prob += greedy_switch_prob / 2
            greedy_switch_prob /= 2
        if predict_switch_prob:
            utvs_prob += predict_switch_prob / 2
            predict_switch_prob /= 2
    prob = [greedy_move_prob, greedy_switch_prob, predict_move_prob, predict_switch_prob, random_moves_prob, utvs_prob]
    if sum(prob) == 0:
        # nothing is worth choosing (e.g. locked into a move that cannot touch the foe): the first
        # move the mask still allows
        return allowed_move(pivot['moves'], masks['move'])
    prob = [p/sum(prob) for p in prob]

    action = random.choices(action_space, prob)[0]
    if type(action) is list:
        action = random.choice(random_moves)
    if 'lv' in action:
        action = {'type': ActionType.Switch, 'item': action['id']}
    else:
        action_type = ActionType.Common
        move_id = action['move_id']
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
    if foe_pivot['alive']:
        best_switch = find_best_counter(team, foe_pivot, env, except_pivot=True)
    else:
        best_switch = None
    best_foe, _ = find_best_foe(pivot, foe_team, env)
    if best_foe:
        predict_switch = find_best_counter(team, best_foe, env, except_pivot=True)
    else:
        predict_switch = None

    switch_space = [best_switch, predict_switch]

    # predict work
    if switch_type == SwitchType.Common:
        p = [0.7, 0.3]
    # no need to predict
    elif best_switch:
        p = [1, 0]
    elif predict_switch:
        p = [0, 1]
    else:
        p = [0, 0]

    # a candidate that is not there is not chosen (a common switch drew it with its share, and failed)
    p = [share if pkm is not None else 0 for share, pkm in zip(p, switch_space)]
    if not any(p):
        # nobody on the bench is a counter: the first Pokemon that can come in.  It was place 0 whatever its
        # state, and a game was aborted when that one had fainted (pending issue 83).  With nobody to send in
        # the Pokemon on the field is named, as RandomPlayer does: the engine refuses it.
        bench = [pkm for pkm in team if pkm['alive'] and not pkm['is_pivot']]
        return {'type': ActionType.Switch, 'item': bench[0]['id'] if bench else pivot_id}

    switch = random.choices(switch_space, p)[0]
    return {'type': ActionType.Switch, 'item': switch['id']}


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


def gen_stats(user):
    lv = user['lv']
    sp, ivs, evs = gen_setting_from_import(user)
    stats = {'hp': int((sp['hp'] * 2 + ivs['hp'] + evs['hp'] / 4) * lv / 100 + 10 + lv)}
    for ID in ['atk', 'def', 'spa', 'spd', 'spe']:
        stats[ID] = int((sp[ID.lower()] * 2 + ivs[ID] + evs[ID] / 4) * lv / 100 + 5)
    boost = Nature.get(user.get('nature'))
    if boost is not None:
        buf, deb = boost
        buf = buf.lower()
        deb = deb.lower()
        stats[buf] = int(stats[buf] * 1.1)
        stats[deb] = int(stats[deb] * 0.9)
    return stats


def calc_dmg(user, target, move, env):
    """What ``move`` of ``user`` would do to ``target``, as Alpha rates it: the engine's answer
    (``queries.damage``) without the critical hit and the roll; a move of fixed damage by that damage.  A Pokemon
    of the other side is rated with Alpha's estimate of its stats (``gen_stats``)."""
    mine, foe, field = views.ask(user, target, env, lambda: gen_stats(target))     # the estimate, worked out once a pair
    asked = queries.damage(mine, foe, move, field, False)
    if asked.fixed is not None:
        return asked.fixed
    return asked.before * asked.stab * asked.type_buff * asked.other


def check_useful(user, target, move, env):
    """Whether ``move`` of ``user`` can reach ``target`` as things are (``queries.turned_away``): why it cannot is
    the engine's to act on; Alpha only asks whether it can."""
    mine, foe, field = views.ask(user, target, env)
    return queries.turned_away(mine, foe, move, field) is None


if __name__ == '__main__':
   print(gen_action(obs))

