"""Ability rules that only read battle state and return values for the engine."""

from engine.hooks import ability


@ability('block_held_item', 'klutz')
@ability('block_berry_use', 'unnerve')
@ability('keep_item', 'stickyhold')
@ability('paralysis_speed', 'quickfeet')
@ability('grounded', 'levitate')
@ability('poison_immunity', 'immunity')
@ability('always_hits', 'noguard')
@ability('block_ohko', 'sturdy')
@ability('ignore_burn_damage_penalty', 'guts')
@ability('reverse_aura', 'aurabreak')
@ability('suppress_abilities', 'neutralizinggas')
def applies():
    return True


@ability('sleep_countdown', 'earlybird')
def early_bird():
    return 2


@ability('turned_away', 'telepathy')
def telepathy(user, target, category):
    return user is not target and user.pid == target.pid and category != 'Status'


@ability('bypass_status_immunity', 'corrosion')
def corrosion(status):
    return status in ('psn', 'tox')


_NO_PARENTAL_BOND = ('Counter', 'Mirror Coat', 'Bide', 'Fling', 'Natural Gift')


@ability('extra_hit', 'parentalbond')
def parental_bond(move):
    if (move['category'] == 'Status' or 'multihit' in move or 'is_z_move' in move
            or 'ohko' in move or 'selfdestruct' in move or 'isFutureMove' in move
            or 'charge' in (move.get('flags') or {}) or move['name'] in _NO_PARENTAL_BOND):
        return None
    return 0.25


@ability('can_choose', 'truant')
def loafs(pkm):
    return bool(pkm.truant_loaf)


@ability('trap_opponent', 'shadowtag')
def shadow_tag(pkm, env, off_ground):
    return 'Shadow Tag' if 'Ghost' not in pkm.attr and pkm.ability != 'Shadow Tag' else None


@ability('trap_opponent', 'magnetpull')
def magnet_pull(pkm, env, off_ground):
    return 'Magnet Pull' if 'Steel' in pkm.attr and 'Ghost' not in pkm.attr else None


@ability('trap_opponent', 'arenatrap')
def arena_trap(pkm, env, off_ground):
    return 'Arena Trap' if not off_ground(pkm, env) and 'Ghost' not in pkm.attr else None


@ability('stats', 'defeatist')
def defeatist(pkm, values):
    if pkm.HP / pkm.maxHP <= 1 / 2:
        values[0] *= 0.5
        values[2] *= 0.5


@ability('stats', 'hugepower')
@ability('stats', 'purepower')
def double_attack(pkm, values):
    values[0] *= 2


@ability('stats', 'hustle')
def hustle_attack(pkm, values):
    values[0] *= 1.5


def _boost_stat_if_status(index):
    def boost_stat_if_status(pkm, values):
        if pkm.status:
            values[index] *= 1.5
    return boost_stat_if_status


for _id, _index in (('guts', 0), ('marvelscale', 1), ('quickfeet', 4)):
    ability('stats', _id)(_boost_stat_if_status(_index))


@ability('stats', 'tangledfeet')
def tangled_feet(pkm, values):
    if pkm.vstatus['confusion']:
        values[5] *= 2


@ability('weight', 'heavymetal')
def heavy_metal(weight):
    return weight * 2


@ability('weight', 'lightmetal')
def light_metal(weight):
    return weight / 2


@ability('critical_stage', 'superluck')
def super_luck():
    return 1


@ability('critical_hit', 'merciless')
def merciless(target, rate, multiplier):
    return (1 if target.status in ('psn', 'tox') else rate), multiplier


@ability('critical_hit', 'sniper')
def sniper(target, rate, multiplier):
    return rate, 9 / 4


@ability('stab', 'adaptability')
def adaptability():
    return 2


@ability('offensive_damage_early', 'sheerforce')
def sheer_force(buff, user, move, move_type, category, flags, last):
    effects = move.get('secondary') if 'secondary' in move else move.get('secondaries')
    return buff * 1.3 if effects else buff


@ability('offensive_damage_early', 'flareboost')
def flare_boost(buff, user, move, move_type, category, flags, last):
    return buff * 1.5 if user.status == 'brn' and category == 'Special' else buff


@ability('offensive_damage_early', 'toxicboost')
def toxic_boost(buff, user, move, move_type, category, flags, last):
    # issue 21 fixed: the status codes are 'psn' and 'tox' (it read attributes that do not exist)
    return buff * 1.5 if user.status in ('psn', 'tox') and category == 'Physical' else buff


@ability('offensive_damage_early', 'flashfire')
def flash_fire(buff, user, move, move_type, category, flags, last):
    return buff * 1.5 if user.flash_fire and move_type == 'Fire' else buff


@ability('offensive_damage_early', 'megalauncher')
def mega_launcher(buff, user, move, move_type, category, flags, last):
    return buff * 1.5 if 'pulse' in flags else buff


@ability('offensive_damage_early', 'analytic')
def analytic(buff, user, move, move_type, category, flags, last):
    return buff * 1.3 if last else buff


def _boost_in_a_pinch(element):
    def boost_in_a_pinch(buff, user, move, move_type, category, flags, last):
        return buff * 1.5 if user.HP <= user.maxHP / 3 and move_type == element else buff
    return boost_in_a_pinch


for _id, _element in (('blaze', 'Fire'), ('overgrow', 'Grass'), ('torrent', 'Water'), ('swarm', 'Bug')):
    ability('offensive_damage_early', _id)(_boost_in_a_pinch(_element))


@ability('damage_aura', 'darkaura')
def dark_aura(move_type):
    return move_type == 'Dark'


@ability('damage_aura', 'fairyaura')
def fairy_aura(move_type):
    return move_type == 'Fairy'


@ability('offensive_damage_late', 'ironfist')
def iron_fist(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.2 if 'Punch' in move['name'] and move['name'] != 'Sucker Punch' else buff


@ability('offensive_damage_late', 'neuroforce')
def neuroforce(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.25 if effectiveness > 1 else buff


@ability('offensive_damage_late', 'reckless')
def reckless(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.2 if ('recoil' in move or move.get('hasCrashDamage')) else buff


@ability('offensive_damage_late', 'rivalry')
def rivalry(buff, user, target, move, env, move_type, flags, effectiveness, power):
    if user.gender in ('M', 'F') and target.gender in ('M', 'F'):
        return buff * (1.25 if user.gender == target.gender else 0.75)
    return buff


@ability('offensive_damage_late', 'sandforce')
def sand_force(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.3 if env.weather == 'Sandstorm' and move_type in ('Rock', 'Steel', 'Ground') else buff


@ability('offensive_damage_late', 'strongjaw')
def strong_jaw(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.5 if 'bite' in flags else buff


@ability('offensive_damage_late', 'technician')
def technician(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.5 if power <= 60 else buff


@ability('offensive_damage_late', 'tintedlens')
def tinted_lens(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 2 if effectiveness < 1 else buff


@ability('offensive_damage_late', 'toughclaws')
def tough_claws(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 1.3 if 'contact' in flags else buff


@ability('offensive_damage_late', 'waterbubble')
def water_bubble_attack(buff, user, target, move, env, move_type, flags, effectiveness, power):
    return buff * 2 if move_type == 'Water' else buff


@ability('defensive_damage', 'fluffy')
def fluffy(buff, target, move_type, flags, effectiveness):
    if move_type == 'Fire':
        buff *= 2
    if 'contact' in flags:
        buff *= 0.5
    return buff


@ability('defensive_damage', 'thickfat')
def thick_fat(buff, target, move_type, flags, effectiveness):
    return buff * 0.5 if move_type in ('Ice', 'Fire') else buff


@ability('defensive_damage', 'waterbubble')
@ability('defensive_damage', 'heatproof')
def halve_fire(buff, target, move_type, flags, effectiveness):
    return buff * 0.5 if move_type == 'Fire' else buff


@ability('defensive_damage', 'dryskin')
def dry_skin(buff, target, move_type, flags, effectiveness):
    return buff * 1.25 if move_type == 'Fire' else buff


@ability('defensive_damage', 'prismarmor')
@ability('defensive_damage', 'filter')
@ability('defensive_damage', 'solidrock')
def reduce_super_effective(buff, target, move_type, flags, effectiveness):
    return buff * 0.75 if effectiveness > 1 else buff


@ability('defensive_damage', 'shadowshield')
@ability('defensive_damage', 'multiscale')
def shield_at_full_health(buff, target, move_type, flags, effectiveness):
    return buff * 0.5 if target.maxHP == target.HP else buff


def _absorb(element, effect, stat=None, tells_first=True):
    def absorb(move_type):
        return (effect, stat, tells_first) if move_type == element else None
    return absorb


for _id, _kind, _effect, _stat, _tell in (
        ('waterabsorb', 'Water', 'heal', None, True),
        ('dryskin', 'Water', 'heal', None, False),
        ('stormdrain', 'Water', 'boost', 'spa', True),
        ('flashfire', 'Fire', 'flash_fire', None, True),
        ('lightningrod', 'Electric', 'boost', 'spa', True),
        ('motordrive', 'Electric', 'boost', 'spe', True),
        ('voltabsorb', 'Electric', 'heal', None, True),
        ('sapsipper', 'Grass', 'boost', 'atk', True)):
    ability('absorb_move', _id)(_absorb(_kind, _effect, _stat, _tell))


@ability('block_by_move_flag', 'bulletproof')
def bulletproof(flags):
    return 'bullet' in flags


@ability('block_by_move_flag', 'soundproof')
def soundproof(flags):
    return 'sound' in flags


@ability('bypass_type_immunity', 'scrappy')
def scrappy(move_type, target):
    return move_type == 'Normal' and 'Ghost' in target.attr


@ability('block_by_effectiveness', 'wonderguard')
def wonder_guard(effectiveness):
    return effectiveness <= 1


@ability('accuracy', 'victorystar')
def victory_star(buff, move):
    return buff * 1.1


@ability('accuracy', 'compoundeyes')
def compound_eyes(buff, move):
    return buff * 1.3


@ability('accuracy_target', 'wonderskin')
def wonder_skin(buff, move):
    return buff * 0.5 if move['category'] == 'Status' else buff


@ability('accuracy_late', 'hustle')
def hustle(buff, move):
    return buff * 0.8 if move['category'] == 'Physical' else buff


@ability('priority', 'prankster')
def prankster(pkm, move):
    return 1 if move['category'] == 'Status' else 0


@ability('priority', 'triage')
def triage(pkm, move):
    return 3 if 'heal' in move['flags'] else 0


@ability('priority', 'galewings')
def gale_wings(pkm, move):
    return 1 if move['type'] == 'Flying' and pkm.HP == pkm.maxHP else 0
