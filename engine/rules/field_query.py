"""The handlers of the field states on the QUERY side (stage 5 of the refactor, batch 5b: docs/plans/STAGE5_RULES.md,
section 5b).

Where ``engine/queries.py`` and ``engine/queries.py`` compared the weather, the terrain, a pseudo-weather or a wall
by name, they ask the registry of the field now (``engine.hooks``: ``ask_field``, ``ask_side``).  A handler is one
function for one state of the field at one hook point.  It gets only what is at hand at its point -- the field and
what the point gives --, answers what the code did at that place before (line for line: ``tests/test_rules_field_query.py``
holds the answers), and imports nothing of the engine: it changes nothing, draws nothing, tells no log.

What a handler answers at each point:

=====================  ===================================================  =========================================
hook point             given besides ``env``                                the answer of a handler
=====================  ===================================================  =========================================
``stats``              ``ability``, ``values`` (the seven stats, in place)  nothing: it changes ``values``
``power_and_damage``   ``move_type``, ``move_name``, ``category``,         a factor, or nothing (``None``)
                       ``user``, ``target``, ``grounded`` (``grounded(pkm)``)
``accuracy``           ``move_name``                                        the accuracy (0 to 100), or nothing
``priority``           --                                                   truthy: the order of the turn is reversed
``grounded``           --                                                   truthy: every Pokemon is off the ground
``item_in_force``      --                                                   truthy: no item is in force
=====================  ===================================================  =========================================

At ``stats`` the point gives ``ability`` and ``values`` positionally, in that order (it is the question the engine
asks most: a keyword argument would cost a third more), so a handler there takes both.  A handler at another point
may take what it needs by name and leave the rest to ``**given``.

A handler asks ``grounded(pkm)`` only when it needs it: whether a Pokemon is on the ground is not worked out for a
move that no terrain touches (``damage`` is asked for every hit).

Not here, on purpose (the plan's section 10): the rules that ANSWER to a state of the field but are another rule's
own stay with that rule until the batch that moves it -- Harvest's sun (the abilities), Weather Ball's type and
Solar Beam's charge (the moves), Sand Force's comparison with ``Weather.Sandstorm``.
"""
from data.rules.gen7 import GRASSY_TERRAIN_HALVED, TERRAIN_POWER
from engine.hooks import field

ATK, DEF, SATK, SDEF, SPE, EVA, ACC = range(7)        # the order of ``values`` at ``stats``


# ---- the stats (engine/queries.py stat_values): the weather and the abilities that answer to it


@field('stats', 'desolateland')
@field('stats', 'sunnyday')
def the_sun_in_the_stats(env, ability, values, **given):
    if ability == 'Solar Power':
        values[SATK] *= 2
    if ability == 'Chlorophyll':
        values[SPE] *= 2


@field('stats', 'primordialsea')
@field('stats', 'RainDance')
def the_rain_in_the_stats(env, ability, values, **given):
    if ability == 'Swift Swim':
        values[SPE] *= 2


@field('stats', 'electricterrain')
def the_electric_terrain_in_the_stats(env, ability, values, **given):
    if ability == 'Surge Surfer':
        values[SPE] *= 2


@field('stats', 'Sandstorm')
def a_sandstorm_in_the_stats(env, ability, values, **given):
    if ability == 'Sand Rush':
        values[SPE] *= 2
    if ability == 'Sand Veil':
        values[EVA] *= 1.25


@field('stats', 'hail')
def hail_in_the_stats(env, ability, values, **given):
    if ability == 'Slush Rush':
        values[SPE] *= 2
    if ability == 'Snow Cloak':
        values[EVA] *= 1.25


@field('stats', 'wonderroom')
def a_wonder_room_in_the_stats(env, ability, values, **given):
    """The point gives ``ability`` and ``values`` positionally, in that order: take both."""
    values[DEF], values[SDEF] = values[SDEF], values[DEF]


@field('stats', 'tailwind')
def tailwind_in_the_stats(env, ability, values, **given):
    values[SPE] *= 2


# ---- the damage of a move (engine/queries.py damage): the factor of the field


@field('power_and_damage', 'psychicterrain')
def the_psychic_terrain_in_the_damage(env, move_type, user, grounded, **given):
    if move_type == 'Psychic' and grounded(user):
        return TERRAIN_POWER


@field('power_and_damage', 'electricterrain')
def the_electric_terrain_in_the_damage(env, move_type, user, grounded, **given):
    if move_type == 'Electric' and grounded(user):
        return TERRAIN_POWER


@field('power_and_damage', 'grassyterrain')
def the_grassy_terrain_in_the_damage(env, move_type, user, target, grounded, move_name='', **given):
    if move_name in GRASSY_TERRAIN_HALVED and grounded(target):
        return 0.5
    if move_type == 'Grass' and grounded(user):
        return TERRAIN_POWER


@field('power_and_damage', 'mistyterrain')
def the_misty_terrain_in_the_damage(env, move_type, target, grounded, **given):
    if move_type == 'Dragon' and grounded(target):
        return 0.5


@field('power_and_damage', 'desolateland')
@field('power_and_damage', 'sunnyday')
def the_sun_in_the_damage(env, move_type, **given):
    if move_type == 'Fire':
        return 1.5


@field('power_and_damage', 'primordialsea')
@field('power_and_damage', 'RainDance')
def the_rain_in_the_damage(env, move_type, **given):
    if move_type == 'Water':
        return 1.5


@field('power_and_damage', 'mudsport')
def mud_sport_in_the_damage(env, move_type, **given):
    if move_type == 'Electric':
        return 0.5


@field('power_and_damage', 'watersport')
def water_sport_in_the_damage(env, move_type, **given):
    if move_type == 'Fire':
        return 0.5


# the walls of the side that is hit (the engine asks only for a move that does not pass them: Infiltrator, the
# confusion self-hit)


@field('power_and_damage', 'lightscreen')
def a_light_screen_in_the_damage(env, category, **given):
    if category == 'Special':
        return 0.5


@field('power_and_damage', 'reflect')
def a_reflect_in_the_damage(env, category, **given):
    if category == 'Physical':
        return 0.5


@field('power_and_damage', 'auroraveil')
def an_aurora_veil_in_the_damage(env, **given):
    return 0.5


# ---- whether a move hits (engine/queries.py accuracy): Thunder, Hurricane and Blizzard answer to the weather


@field('accuracy', 'desolateland')
@field('accuracy', 'sunnyday')
def the_sun_in_the_accuracy(env, move_name, **given):
    if move_name in ('Thunder', 'Hurricane'):
        return 50


@field('accuracy', 'primordialsea')
@field('accuracy', 'RainDance')
def the_rain_in_the_accuracy(env, move_name, **given):
    if move_name in ('Thunder', 'Hurricane'):
        return 100


@field('accuracy', 'hail')
def hail_in_the_accuracy(env, move_name, **given):
    if move_name == 'Blizzard':
        return 100


# ---- whether primal weather blocks a damaging move or neutralizes Flying weaknesses (pending issue 126)


@field('turned_away', 'desolateland')
def desolate_land_blocks_water(env, move_type, category, **given):
    if category != 'Status' and move_type == 'Water':
        return 'evaporate'


@field('turned_away', 'primordialsea')
def primordial_sea_blocks_fire(env, move_type, category, **given):
    if category != 'Status' and move_type == 'Fire':
        return 'fizzle'


@field('type_effectiveness', 'deltastream')
def delta_stream_in_effectiveness(env, def_type, fac, **given):
    if def_type == 'Flying' and fac > 1:
        return True


# ---- who goes first (engine/queries.py order_of)


@field('priority', 'trickroom')
def a_trick_room_in_the_order(env, **given):
    return True


# ---- what keeps a Pokemon off the ground (engine/queries.py imm_ground)


@field('grounded', 'gravity')
def gravity_on_the_ground(env, **given):
    return True


# ---- whether an item is in force (engine/queries.py item_in_force)


@field('item_in_force', 'magicroom')
def a_magic_room_in_the_items(env, **given):
    return True


# ---- switching trap (engine/legality.py switch_limit: Fairy Lock)


@field('may_switch_or_act', 'fairylock')
def fairy_lock_in_the_traps(env, **given):
    return True


# ---- move type override (engine/utils.py _execute_move: Ion Deluge)


@field('move_type', 'iondeluge')
def ion_deluge_move_type(env, sk_type, power, **given):
    if sk_type == 'Normal':
        return 'Electric', power


# ---- critical hit suppression (engine/queries.py crit_chance: Lucky Chant)


@field('block_critical_hit', 'luckychant')
def lucky_chant_blocks_crit(env, **given):
    return True
