import copy
import random
import re
import unicodedata

from lib.const import *

from data.moves import Moves
from data.rules.gen7 import ACC_STAGE_MULT, CRIT_RATE, STAGE_MULT
from engine import hooks
from engine.rules.moves import Z_POWER_OVERRIDES


def gen_z_move(move, item=None):
    if item in exclusive_z_crystals:
        z_key = exclusive_z_crystals[item][2]
        z_move = copy.deepcopy(Moves[z_key])
        z_move['origin_name'] = move['name']
        z_move['accuracy'] = True
        z_move['is_z_move'] = True
        return z_move
    sk_ctg = move['category']
    if sk_ctg == 'Status':
        z_move = copy.deepcopy(move)
        z_move['is_z_move'] = True
    else:
        sk_type = move['type']
        sk_name = Z_MOVES[sk_type]
        power = move['basePower']
        if power <= 55:
            power = 100
        elif power <= 65:
            power = 120
        elif power <= 75:
            power = 140
        elif power <= 85:
            power = 160
        elif power <= 95:
            power = 175
        elif power == 100:
            power = 180
        elif power == 110:
            power = 185
        elif power <= 125:
            power = 190
        elif power == 130:
            power = 195
        else:
            power = 200

        override = Z_POWER_OVERRIDES.get(move['name'])
        if override is not None:
            power = override
        elif 'ohko' in move:
            power = 180

        z_move = {'name': sk_name, 'origin_name': move['name'], 'basePower': power, 'type': sk_type, 'accuracy': True,
                  'category': sk_ctg, 'priority': 0,
                  'flags': {}, 'target': 'common', 'is_z_move': True}
    return z_move


# type related

def calc_type_buff(move, target, env=None):
    sk_name, sk_type = move['name'], move['type']
    type_buff = 1
    for attr in target.attr:
        if target.vstatus['roost'] and attr == 'Flying':
            continue
        if sk_type == 'Ground' and attr == 'Flying' and env is not None and not imm_ground(target, env):
            continue
        fac = get_attr_fac(sk_type, attr)
        if env is not None and hooks.ask_field('type_effectiveness', env, ('weather',), def_type=attr, fac=fac):
            fac = 1
        type_buff *= fac

    adjusted = hooks.ask(hooks.MOVE_POINT_HOOKS, 'type_effectiveness', sk_name, type_buff, target, get_attr_fac)
    return type_buff if adjusted is None else adjusted


def get_attr_fac(atk_type, def_type):
    return Attr_Mat[Attr_dict[atk_type]][Attr_dict[def_type]]


def imm_poison(pkm):
    return 'Steel' in pkm.attr or 'Poison' in pkm.attr or bool(hooks.ask(hooks.ABILITY_HOOKS, 'poison_immunity', pkm.ability))


def imm_ground(pkm, env):
    """Whether ``pkm`` is off the ground as far as the rules ask: grounded by Ingrain or Gravity (asked
    of the rule layer); otherwise off the ground via Flying (unless Smack Down or Roost), Levitate, an
    Air Balloon, Magnet Rise, or Telekinesis.  Every caller asks only whether it is true."""
    if pkm.vstatus.get('ingrain') or hooks.ask_field('grounded', env, ('pseudo',)):
        return False
    return (not pkm.vstatus['smackdown'] and 'Flying' in pkm.attr and not pkm.vstatus['roost']
            or bool(hooks.ask(hooks.ABILITY_HOOKS, 'grounded', pkm.ability))
            or bool(pkm.item and hooks.ask(hooks.ITEM_HOOKS, 'grounded', pkm.item, pkm))
            or pkm.vstatus['magnetrise'] or pkm.vstatus['telekinesis'])


# stat related

def gen_stats(sp, evs, ivs, lv, nature):
    stats = {}
    stats['hp'] = int((sp['hp'] * 2 + ivs['hp'] + evs['hp'] / 4) * lv / 100 + 10 + lv)
    for ID in ['atk', 'def', 'spa', 'spd', 'spe']:
        stats[ID] = int((sp[ID] * 2 + ivs[ID] + evs[ID] / 4) * lv / 100 + 5)
    if nature in Nature:
        buf, deb = Nature[nature]
        buf = buf.lower()
        deb = deb.lower()
        stats[buf] = int(stats[buf] * 1.1)
        stats[deb] = int(stats[deb] * 0.9)
    return stats


def get_ct(lv):
    return CRIT_RATE[min(max(lv, 0), len(CRIT_RATE) - 1)]


def calc_stat_lv(lv):
    return STAGE_MULT(lv)


def calc_acc_lv(lv):
    return ACC_STAGE_MULT(lv)


# key related

def move_to_key(move):
    return move.replace(' ', '').replace('-', '').replace('[', '').replace(']', '').replace('\'', '').lower()


def pkm_to_key(pkm):
    return pkm.replace(' ', '').replace('-', '').replace('’','').lower()


# the key of a species in data/pokedex.py: ASCII-folded, lower-cased, letters and digits only
_DEX_KEY = re.compile(r'[^a-z0-9]+')
# data/pokedex.py spells pokestarufo2's display name 'Pokestar UFO-ex'
_DEX_ALIASES = {'pokestarufoex': 'pokestarufo2'}


def dex_key(name):
    """The key of a species in ``data/pokedex.py`` (handles dots, apostrophes, colons, percents and accents)."""
    folded = unicodedata.normalize('NFKD', str(name)).encode('ascii', 'ignore').decode('ascii').lower()
    key = _DEX_KEY.sub('', folded)
    return _DEX_ALIASES.get(key, key)


# the name of a picture the clients keep of an item: its name in lower case, every run of other signs one underscore
_ITEM_KEY = re.compile(r'[^a-z0-9]+')


def item_to_key(item):
    """The name under which the clients keep a picture of an item -- the stones a power of a move takes
    (resource/assets/powers/mega/ and powers/z/): the item's name in lower case, every run of other signs
    one underscore ('Charizardite X' -> 'charizardite_x').  The page's is web/format.js itemKey."""
    return _ITEM_KEY.sub('_', item.lower()).strip('_')


def None2Zero(x, target=0):
    return target if x is None else float(x)


def allowed_move(moves, mask):
    """The first move ``mask`` still allows, as a plain move action; move 0 when it allows none.

    What the old AIs play when none of their candidates is worth choosing, e.g. a Garchomp locked
    into Outrage with a Fairy in front of it.  The move has to be one the mask allows, or the engine
    ends the game on an invalid action.  When nothing is allowed the engine turns move 0 into
    Struggle (``Player.check_valid_action``).
    """
    for move in moves:
        if mask[move['move_id']]:
            return {'type': ActionType.Common, 'item': move['move_id']}
    return {'type': ActionType.Common, 'item': 0}


def gen_def_type(attr, exclude=(), rng=None):
    candidates = [t for t, mult in zip(Attr_dict, Attr_Mat[Attr_dict[attr]])
                  if t != 'NoAttr' and mult < 1 and t not in exclude]
    if not candidates:
        return None
    return (rng or random).choice(candidates)


def gen_atk_type(attr):
    return
