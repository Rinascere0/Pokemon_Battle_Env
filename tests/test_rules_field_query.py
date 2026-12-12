"""What the rules ask of the FIELD on the query side (stage 5 of the refactor, batch 5b, its second pull request).

Run from the repository root::

    python -m unittest tests.test_rules_field_query -v

The query side of the engine -- ``engine/queries.py`` and ``lib/functions.py`` -- reads the weather, the terrain,
the pseudo-weathers and the walls of a side at six places: ``item_in_force`` (Magic Room), ``stat_values`` (the
weather with seven abilities, as the engine spells them; Wonder Room), ``damage`` (the four terrains, the sun and
the rain, Mud Sport and Water Sport, Light Screen, Reflect and Aurora Veil), ``accuracy`` (Thunder, Hurricane,
Blizzard), ``order_of`` (Trick Room) and ``imm_ground`` (Gravity).  These are the characteristic tests the plan asks
for before those reads become handlers registered for the field state they read (docs/plans/STAGE5_RULES.md,
section 5b).

A SCENARIO is a battle at rest with a state set on its field and its two Pokemon prepared as said, and what the
engine answers to one question.  ``ANSWERS`` is what the engine answered to every scenario before any handler
existed: a Python literal written by ``tools/probe_field_query.py`` of the round between the two marks (copied by
the tool, never by hand); nothing else writes in that block.  What it says is what the engine does today, right or
wrong: ``'Snow Clock'`` is not a name of the data (Snow Cloak: pending issue 60), the Misty Terrain asks whether
the TARGET is on the ground and the other three the user, the sports halve and do not take a third, one holding an
Air Balloon stands on the ground as far as ``imm_ground`` says (pending issue 175).  ``imm_ground`` answers whatever
its last comparison yields -- ``True``, ``1``, or the rounds Gravity has left --: every caller asks only whether it
is truthy, so its scenarios record ``bool(...)``.

Twenty-four scenarios (their names end with "asked of a view of the field") ask the same questions of the old AI's
view of the field -- ``lib/views.py`` ``Field``, what Alpha and Beta hand to the queries, built as the observation
gives it: the registries have to read a view as they read an ``Env``.
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                               # noqa: E402
from engine import queries                                                # noqa: E402
from lib.const import ActionType                                          # noqa: E402
from lib.functions import imm_ground                                      # noqa: E402
from lib import views                                                      # noqa: E402
from tests.test_engine_mold_breaker import _battle, _block, _pivot, _team  # noqa: E402
from tests.test_smart_ai import quiet                                      # noqa: E402

MOVES = ['Splash', 'Tackle', 'Flail', 'Bubble']          # none of them touches the field
PLAIN = ('Magikarp', 'Leftovers', 'Swift Swim')          # a Pokemon that stands on the ground
FLYING = ('Gyarados', 'Leftovers', 'Intimidate')         # a Flying Pokemon
WEATHERS = {'sunnyday': 'the sun', 'RainDance': 'the rain', 'Sandstorm': 'a sandstorm', 'hail': 'hail'}
TERRAINS = {'psychicterrain': 'the Psychic Terrain', 'electricterrain': 'the Electric Terrain',
            'grassyterrain': 'the Grassy Terrain', 'mistyterrain': 'the Misty Terrain'}
# the types a terrain changes the damage of (the Grassy Terrain also halves Ground), and Normal, which none does
TOUCHED = {'psychicterrain': ('Psychic', 'Normal'), 'electricterrain': ('Electric', 'Normal'),
           'grassyterrain': ('Grass', 'Ground', 'Normal'), 'mistyterrain': ('Dragon', 'Normal')}
# a plain move of each type that matters here, by the key of the move table (the lower-case name without its spaces)
BY_TYPE = {'Psychic': 'confusion', 'Electric': 'shockwave', 'Grass': 'magicalleaf', 'Ground': 'mudshot',
           'Dragon': 'dragonbreath', 'Fire': 'ember', 'Water': 'bubble', 'Normal': 'tackle'}
WALLS = {'lightscreen': 'Light Screen', 'reflect': 'Reflect', 'auroraveil': 'Aurora Veil'}
# the abilities the stats ask about the weather (as the engine spells them), and one they do not
WEATHER_ABILITIES = ('Solar Power', 'Chlorophyll', 'Swift Swim', 'Sand Rush', 'Slush Rush', 'Snow Clock',
                     'Snow Cloak', 'Sand Veil', 'Intimidate')
# a Pokemon on the ground, four ways to be off it, and a Flying Pokemon on it and off it:
# (said of it, its body, what is done to it)
BODIES = (
    ('a grounded Pokemon', PLAIN, None),
    ('a Pokemon with Levitate', PLAIN, 'Levitate'),
    ('one holding an Air Balloon', PLAIN, 'Air Balloon'),
    ('one under Magnet Rise', PLAIN, 'Magnet Rise'),
    ('one under Telekinesis', PLAIN, 'Telekinesis'),
    ('a Flying Pokemon', FLYING, None),
    ('a Flying Pokemon that used Roost', FLYING, 'Roost'),
    ('a Flying Pokemon hit by Smack Down', FLYING, 'Smack Down'),
)
OFF_THE_GROUND = BODIES[1:5]                             # the ways that need no species: the terrain scenarios use these


def _world(user=PLAIN, target=PLAIN):
    """A battle at rest with the two leads given: its field, the Pokemon of seat 0 and that of seat 1."""
    with contextlib.redirect_stdout(io.StringIO()):
        g = _battle(_team(_block(user[0], user[1], user[2], MOVES)),
                    _team(_block(target[0], target[1], target[2], MOVES)))
    return g.env, _pivot(g, 0), _pivot(g, 1)


def _make(pkm, how):
    """Do to ``pkm`` what ``how`` says (one of the ways of ``BODIES``); ``None``: nothing."""
    if how in ('Levitate', 'Infiltrator'):
        pkm.ability = how
    elif how == 'Air Balloon':
        pkm.item = 'Air Balloon'
    elif how == 'Magnet Rise':
        pkm.vstatus['magnetrise'] = 1
    elif how == 'Telekinesis':
        pkm.vstatus['telekinesis'] = 1
    elif how == 'Roost':
        pkm.vstatus['roost'] = 1
    elif how == 'Smack Down':
        pkm.vstatus['smackdown'] = 1


def _weather(env, weather):
    """The weather in force, as three rounds of it are left (``None``: none)."""
    env.weather = env.real_weather = weather
    env.weather_turn = 3 if weather else 0


def _terrain(env, terrain):
    env.terrain = terrain
    env.terrain_turn = 3 if terrain else 0


def _pseudo(env, **on):
    """The pseudo-weathers set as three rounds of them are left."""
    for key, value in on.items():
        env.pseudo_weather[key] = value


def _walls(env, pid, **on):
    """The walls of the side ``pid`` set as three rounds of them are left."""
    for key, value in on.items():
        env.side_condition[pid][key] = value


def _action(key):
    """A move as a seat hands it in."""
    return {'type': ActionType.Common, 'item': Moves[key]}


def _under(weather):
    return 'no weather' if weather is None else WEATHERS[weather]


def _hit(move, field, target_body=PLAIN, prepare_target=None, prepare_user=None):
    """A scenario: PLAIN Pokemon, prepared as said, the field set by ``field(env, user, target)``; what ``damage``
    says of the move ``move`` (a key of the move table) used by the Pokemon of seat 0 on that of seat 1: ``other``,
    the product of every factor but STAB and the types."""
    def answer():
        env, user, target = _world(PLAIN, target_body)
        _make(user, prepare_user)
        _make(target, prepare_target)
        field(env, user, target)
        return queries.damage(user, target, Moves[move], env, False).other
    return answer


def _nothing(env, user, target):
    pass


def _scenarios():
    """``[(the name of a scenario, what the engine answers to it now)]``, by the place that asks; the name of each
    begins with that place and a colon."""
    out = []

    def add(name, answer):
        out.append((name, answer))

    # item_in_force: Magic Room
    for on in (0, 3):
        for ability in ('Swift Swim', 'Klutz'):
            def answer(on=on, ability=ability):
                env, pkm, _ = _world()
                pkm.ability = ability
                _pseudo(env, magicroom=on)
                return queries.item_in_force(pkm, env)
            add('item_in_force: a Pokemon with %s, Magic Room %s' % (ability, 'on' if on else 'off'), answer)

    # stat_values: the weather with the abilities; Wonder Room
    for ability in WEATHER_ABILITIES:
        for weather in (None,) + tuple(WEATHERS):
            def answer(ability=ability, weather=weather):
                env, pkm, _ = _world()
                _weather(env, weather)
                return queries.stat_values(pkm, env, ability, 'Leftovers')
            add('stat_values: a Pokemon with %s under %s' % (ability, _under(weather)), answer)
    for on in (0, 3):
        def answer(on=on):
            env, pkm, _ = _world()
            _pseudo(env, wonderroom=on)
            return queries.stat_values(pkm, env, 'Intimidate', 'Leftovers')
        add('stat_values: a Pokemon with Intimidate, Wonder Room %s' % ('on' if on else 'off'), answer)

    # damage: the terrains (who is on the ground: the user; the Misty Terrain asks of the target)
    for kind in ('Psychic', 'Electric', 'Grass', 'Ground', 'Dragon', 'Normal'):
        add('damage: a %s move, no terrain, no weather' % kind, _hit(BY_TYPE[kind], _nothing))
    for terrain, kinds in TOUCHED.items():
        reads_target = terrain == 'mistyterrain'

        def field(env, user, target, terrain=terrain):
            _terrain(env, terrain)
        for said, body, how in BODIES[:1] + OFF_THE_GROUND + BODIES[6:]:
            for kind in kinds:
                add('damage: a %s move under %s, %s is %s' % (
                    kind, TERRAINS[terrain], 'the target' if reads_target else 'the user', said),
                    _hit(BY_TYPE[kind], field, target_body=body if reads_target else PLAIN,
                         prepare_target=how if reads_target else None, prepare_user=None if reads_target else how))

    # damage: the weather
    for weather in (None,) + tuple(WEATHERS):
        def field(env, user, target, weather=weather):
            _weather(env, weather)
        for kind in ('Fire', 'Water'):
            add('damage: a %s move under %s' % (kind, _under(weather)), _hit(BY_TYPE[kind], field))

    # damage: Mud Sport and Water Sport
    for said, on in (('neither sport', {}), ('Mud Sport', {'mudsport': 3}), ('Water Sport', {'watersport': 3}),
                     ('both sports', {'mudsport': 3, 'watersport': 3})):
        def field(env, user, target, on=on):
            _pseudo(env, **on)
        for kind in ('Electric', 'Fire'):
            add('damage: a %s move with %s' % (kind, said), _hit(BY_TYPE[kind], field))

    # damage: the walls (Ember is Special, Tackle Physical)
    for kind in ('Fire', 'Normal'):
        add('damage: a %s move through no wall' % kind, _hit(BY_TYPE[kind], _nothing))
    for key, wall in WALLS.items():
        def on_target(env, user, target, key=key):
            _walls(env, target.pid, **{key: 3})

        def on_user(env, user, target, key=key):
            _walls(env, user.pid, **{key: 3})
        for kind in ('Fire', 'Normal'):
            add('damage: a %s move through %s on the target\'s side' % (kind, wall), _hit(BY_TYPE[kind], on_target))
            add('damage: a %s move through %s on the user\'s side' % (kind, wall), _hit(BY_TYPE[kind], on_user))
        add('damage: an Ember by a Pokemon with Infiltrator through %s on the target\'s side' % wall,
            _hit('ember', on_target, prepare_user='Infiltrator'))
        add('damage: the confusion self-hit through %s on its own side' % wall, _hit('ConfusionHit', on_user))
    add('damage: an Ember in the sun through Light Screen on the target\'s side',
        _hit('ember', lambda env, user, target: (_weather(env, 'sunnyday'), _walls(env, target.pid, lightscreen=3))))
    add('damage: a Tackle in the rain under the Grassy Terrain through Reflect on the target\'s side',
        _hit('tackle', lambda env, user, target: (_weather(env, 'RainDance'), _terrain(env, 'grassyterrain'),
                                                  _walls(env, target.pid, reflect=3))))

    # accuracy: Thunder, Hurricane and Blizzard under the weather (Ember: a move the weather does not touch)
    for key in ('thunder', 'hurricane', 'blizzard', 'ember'):
        for weather in (None,) + tuple(WEATHERS):
            def answer(key=key, weather=weather):
                env, user, target = _world()
                _weather(env, weather)
                return queries.accuracy(user, target, Moves[key], env, False)
            add('accuracy: %s under %s' % (Moves[key]['name'], _under(weather)), answer)

    # order_of: Trick Room
    speeds = (('the user quicker', (120, 60), None), ('the target quicker', (60, 120), None),
              ('as fast, the coin for the user', (100, 100), 0), ('as fast, the coin for the target', (100, 100), 1))
    for said, spe, coin in speeds:
        for said_moves, keys in (('both use Tackle', ('tackle', 'tackle')),
                                 ('the user Tackle, the target Quick Attack', ('tackle', 'quickattack')),
                                 ('the user Quick Attack, the target Tackle', ('quickattack', 'tackle'))):
            for on in (0, 3):
                def answer(spe=spe, coin=coin, keys=keys, on=on):
                    env, user, target = _world()
                    user.Spe, target.Spe = spe
                    _pseudo(env, trickroom=on)
                    return queries.order_of([user, target], env, [_action(keys[0]), _action(keys[1])], coin)
                add('order_of: Trick Room %s, %s, %s' % ('on' if on else 'off', said, said_moves), answer)

    # imm_ground: Gravity
    for on in (0, 3):
        for said, body, how in BODIES:
            def answer(on=on, body=body, how=how):
                env, pkm, _ = _world(body)
                _make(pkm, how)
                _pseudo(env, gravity=on)
                return bool(imm_ground(pkm, env))
            add('imm_ground: %s, Gravity %s' % (said, 'on' if on else 'off'), answer)

    # the same questions asked of the old AI's view of the field (lib/views.py ``Field``: what Alpha and Beta hand to
    # the queries, built as the observation gives it): the answers are those of the field itself.  The registries
    # read the view as they read an ``Env`` -- the first code of this pull request read the side conditions of the
    # view by a name it does not have, and the old AIs would have failed on every move they looked at.
    def seen(env):
        return views.Field({'weather': {'name': env.weather}, 'terrain': {'name': env.terrain},
                            'pseudo_weather': env.pseudo_weather, 'sidecond': env.side_condition,
                            'slotcond': env.slot_condition})

    def _hit_seen(move, field):
        """As ``_hit``, with the field given to ``damage`` being the view of the battle's field once ``field`` set it."""
        def answer():
            env, user, target = _world()
            field(env, user, target)
            return queries.damage(user, target, Moves[move], seen(env), False).other
        return answer

    SAID = ', asked of a view of the field'
    for on in (0, 3):
        def answer(on=on):
            env, pkm, _ = _world()
            _pseudo(env, magicroom=on)
            return queries.item_in_force(pkm, seen(env))
        add('item_in_force: a Pokemon with Swift Swim, Magic Room %s%s' % ('on' if on else 'off', SAID), answer)
    for weather, ability in (('sunnyday', 'Solar Power'), ('RainDance', 'Swift Swim'), ('Sandstorm', 'Sand Rush'),
                             ('hail', 'Slush Rush')):
        def answer(weather=weather, ability=ability):
            env, pkm, _ = _world()
            _weather(env, weather)
            return queries.stat_values(pkm, seen(env), ability, 'Leftovers')
        add('stat_values: a Pokemon with %s under %s%s' % (ability, WEATHERS[weather], SAID), answer)
    for on in (0, 3):
        def answer(on=on):
            env, pkm, _ = _world()
            _pseudo(env, wonderroom=on)
            return queries.stat_values(pkm, seen(env), 'Intimidate', 'Leftovers')
        add('stat_values: a Pokemon with Intimidate, Wonder Room %s%s' % ('on' if on else 'off', SAID), answer)
    for key, wall in WALLS.items():
        def on_target(env, user, target, key=key):
            _walls(env, target.pid, **{key: 3})
        for kind in ('Fire', 'Normal'):
            add('damage: a %s move through %s on the target\'s side%s' % (kind, wall, SAID),
                _hit_seen(BY_TYPE[kind], on_target))
    add('damage: an Ember in the sun through Light Screen on the target\'s side' + SAID,
        _hit_seen('ember', lambda env, user, target: (_weather(env, 'sunnyday'), _walls(env, target.pid, lightscreen=3))))
    add('damage: a Grass move under the Grassy Terrain' + SAID,
        _hit_seen('magicalleaf', lambda env, user, target: _terrain(env, 'grassyterrain')))
    add('damage: a Electric move with Mud Sport' + SAID,
        _hit_seen('shockwave', lambda env, user, target: _pseudo(env, mudsport=3)))
    for key, weather in (('thunder', 'sunnyday'), ('thunder', 'RainDance'), ('blizzard', 'hail')):
        def answer(key=key, weather=weather):
            env, user, target = _world()
            _weather(env, weather)
            return queries.accuracy(user, target, Moves[key], seen(env), False)
        add('accuracy: %s under %s%s' % (Moves[key]['name'], WEATHERS[weather], SAID), answer)
    for on in (0, 3):
        def answer(on=on):
            env, user, target = _world()
            user.Spe, target.Spe = 120, 60
            _pseudo(env, trickroom=on)
            return queries.order_of([user, target], seen(env), [_action('tackle'), _action('tackle')], None)
        add('order_of: Trick Room %s, the user quicker, both use Tackle%s' % ('on' if on else 'off', SAID), answer)
    for on in (0, 3):
        def answer(on=on):
            env, pkm, _ = _world()
            _pseudo(env, gravity=on)
            return bool(imm_ground(pkm, seen(env)))
        add('imm_ground: a grounded Pokemon, Gravity %s%s' % ('on' if on else 'off', SAID), answer)
    return out


SCENARIOS = _scenarios()
PLACES = ('item_in_force', 'stat_values', 'damage', 'accuracy', 'order_of', 'imm_ground')

# ---- printed by tools/probe_field_query.py: the tool's block, nothing else writes in it ----
ANSWERS = {
    'item_in_force: a Pokemon with Swift Swim, Magic Room off':
        'Leftovers',
    'item_in_force: a Pokemon with Klutz, Magic Room off':
        None,
    'item_in_force: a Pokemon with Swift Swim, Magic Room on':
        None,
    'item_in_force: a Pokemon with Klutz, Magic Room on':
        None,
    'stat_values: a Pokemon with Solar Power under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Solar Power under the sun':
        (61, 146, 118, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Solar Power under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Solar Power under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Solar Power under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Chlorophyll under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Chlorophyll under the sun':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Chlorophyll under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Chlorophyll under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Chlorophyll under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Swift Swim under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Swift Swim under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Swift Swim under the rain':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Swift Swim under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Swift Swim under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Rush under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Rush under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Rush under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Rush under a sandstorm':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Rush under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Slush Rush under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Slush Rush under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Slush Rush under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Slush Rush under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Slush Rush under hail':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Clock under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Clock under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Clock under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Clock under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Clock under hail':
        (61, 146, 59, 76, 196, 1.25, 1.0),
    'stat_values: a Pokemon with Snow Cloak under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Cloak under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Cloak under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Cloak under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Snow Cloak under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Veil under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Veil under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Veil under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Veil under a sandstorm':
        (61, 146, 59, 76, 196, 1.25, 1.0),
    'stat_values: a Pokemon with Sand Veil under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate under no weather':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate under the sun':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate under the rain':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate under a sandstorm':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate under hail':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate, Wonder Room off':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate, Wonder Room on':
        (61, 76, 59, 146, 196, 1.0, 1.0),
    'damage: a Psychic move, no terrain, no weather':
        1,
    'damage: a Electric move, no terrain, no weather':
        1,
    'damage: a Grass move, no terrain, no weather':
        1,
    'damage: a Ground move, no terrain, no weather':
        1,
    'damage: a Dragon move, no terrain, no weather':
        1,
    'damage: a Normal move, no terrain, no weather':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is a grounded Pokemon':
        1.3,
    'damage: a Normal move under the Psychic Terrain, the user is a grounded Pokemon':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Normal move under the Psychic Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is one holding an Air Balloon':
        1.3,
    'damage: a Normal move under the Psychic Terrain, the user is one holding an Air Balloon':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Normal move under the Psychic Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is one under Telekinesis':
        1,
    'damage: a Normal move under the Psychic Terrain, the user is one under Telekinesis':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is a Flying Pokemon that used Roost':
        1.3,
    'damage: a Normal move under the Psychic Terrain, the user is a Flying Pokemon that used Roost':
        1,
    'damage: a Psychic move under the Psychic Terrain, the user is a Flying Pokemon hit by Smack Down':
        1.3,
    'damage: a Normal move under the Psychic Terrain, the user is a Flying Pokemon hit by Smack Down':
        1,
    'damage: a Electric move under the Electric Terrain, the user is a grounded Pokemon':
        1.3,
    'damage: a Normal move under the Electric Terrain, the user is a grounded Pokemon':
        1,
    'damage: a Electric move under the Electric Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Normal move under the Electric Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Electric move under the Electric Terrain, the user is one holding an Air Balloon':
        1.3,
    'damage: a Normal move under the Electric Terrain, the user is one holding an Air Balloon':
        1,
    'damage: a Electric move under the Electric Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Normal move under the Electric Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Electric move under the Electric Terrain, the user is one under Telekinesis':
        1,
    'damage: a Normal move under the Electric Terrain, the user is one under Telekinesis':
        1,
    'damage: a Electric move under the Electric Terrain, the user is a Flying Pokemon that used Roost':
        1.3,
    'damage: a Normal move under the Electric Terrain, the user is a Flying Pokemon that used Roost':
        1,
    'damage: a Electric move under the Electric Terrain, the user is a Flying Pokemon hit by Smack Down':
        1.3,
    'damage: a Normal move under the Electric Terrain, the user is a Flying Pokemon hit by Smack Down':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is a grounded Pokemon':
        1.3,
    'damage: a Ground move under the Grassy Terrain, the user is a grounded Pokemon':
        0.5,
    'damage: a Normal move under the Grassy Terrain, the user is a grounded Pokemon':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Ground move under the Grassy Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Normal move under the Grassy Terrain, the user is a Pokemon with Levitate':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is one holding an Air Balloon':
        1.3,
    'damage: a Ground move under the Grassy Terrain, the user is one holding an Air Balloon':
        0.5,
    'damage: a Normal move under the Grassy Terrain, the user is one holding an Air Balloon':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Ground move under the Grassy Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Normal move under the Grassy Terrain, the user is one under Magnet Rise':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is one under Telekinesis':
        1,
    'damage: a Ground move under the Grassy Terrain, the user is one under Telekinesis':
        1,
    'damage: a Normal move under the Grassy Terrain, the user is one under Telekinesis':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is a Flying Pokemon that used Roost':
        1.3,
    'damage: a Ground move under the Grassy Terrain, the user is a Flying Pokemon that used Roost':
        0.5,
    'damage: a Normal move under the Grassy Terrain, the user is a Flying Pokemon that used Roost':
        1,
    'damage: a Grass move under the Grassy Terrain, the user is a Flying Pokemon hit by Smack Down':
        1.3,
    'damage: a Ground move under the Grassy Terrain, the user is a Flying Pokemon hit by Smack Down':
        0.5,
    'damage: a Normal move under the Grassy Terrain, the user is a Flying Pokemon hit by Smack Down':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is a grounded Pokemon':
        0.5,
    'damage: a Normal move under the Misty Terrain, the target is a grounded Pokemon':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is a Pokemon with Levitate':
        1,
    'damage: a Normal move under the Misty Terrain, the target is a Pokemon with Levitate':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is one holding an Air Balloon':
        0.5,
    'damage: a Normal move under the Misty Terrain, the target is one holding an Air Balloon':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is one under Magnet Rise':
        1,
    'damage: a Normal move under the Misty Terrain, the target is one under Magnet Rise':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is one under Telekinesis':
        1,
    'damage: a Normal move under the Misty Terrain, the target is one under Telekinesis':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is a Flying Pokemon that used Roost':
        0.5,
    'damage: a Normal move under the Misty Terrain, the target is a Flying Pokemon that used Roost':
        1,
    'damage: a Dragon move under the Misty Terrain, the target is a Flying Pokemon hit by Smack Down':
        0.5,
    'damage: a Normal move under the Misty Terrain, the target is a Flying Pokemon hit by Smack Down':
        1,
    'damage: a Fire move under no weather':
        1,
    'damage: a Water move under no weather':
        1,
    'damage: a Fire move under the sun':
        1.5,
    'damage: a Water move under the sun':
        1,
    'damage: a Fire move under the rain':
        1,
    'damage: a Water move under the rain':
        1.5,
    'damage: a Fire move under a sandstorm':
        1,
    'damage: a Water move under a sandstorm':
        1,
    'damage: a Fire move under hail':
        1,
    'damage: a Water move under hail':
        1,
    'damage: a Electric move with neither sport':
        1,
    'damage: a Fire move with neither sport':
        1,
    'damage: a Electric move with Mud Sport':
        0.5,
    'damage: a Fire move with Mud Sport':
        1,
    'damage: a Electric move with Water Sport':
        1,
    'damage: a Fire move with Water Sport':
        0.5,
    'damage: a Electric move with both sports':
        0.5,
    'damage: a Fire move with both sports':
        0.5,
    'damage: a Fire move through no wall':
        1,
    'damage: a Normal move through no wall':
        1,
    "damage: a Fire move through Light Screen on the target's side":
        0.5,
    "damage: a Fire move through Light Screen on the user's side":
        1,
    "damage: a Normal move through Light Screen on the target's side":
        1,
    "damage: a Normal move through Light Screen on the user's side":
        1,
    "damage: an Ember by a Pokemon with Infiltrator through Light Screen on the target's side":
        1,
    'damage: the confusion self-hit through Light Screen on its own side':
        1,
    "damage: a Fire move through Reflect on the target's side":
        1,
    "damage: a Fire move through Reflect on the user's side":
        1,
    "damage: a Normal move through Reflect on the target's side":
        0.5,
    "damage: a Normal move through Reflect on the user's side":
        1,
    "damage: an Ember by a Pokemon with Infiltrator through Reflect on the target's side":
        1,
    'damage: the confusion self-hit through Reflect on its own side':
        1,
    "damage: a Fire move through Aurora Veil on the target's side":
        0.5,
    "damage: a Fire move through Aurora Veil on the user's side":
        1,
    "damage: a Normal move through Aurora Veil on the target's side":
        0.5,
    "damage: a Normal move through Aurora Veil on the user's side":
        1,
    "damage: an Ember by a Pokemon with Infiltrator through Aurora Veil on the target's side":
        1,
    'damage: the confusion self-hit through Aurora Veil on its own side':
        1,
    "damage: an Ember in the sun through Light Screen on the target's side":
        0.75,
    "damage: a Tackle in the rain under the Grassy Terrain through Reflect on the target's side":
        0.5,
    'accuracy: Thunder under no weather':
        0.7,
    'accuracy: Thunder under the sun':
        0.5,
    'accuracy: Thunder under the rain':
        1.0,
    'accuracy: Thunder under a sandstorm':
        0.7,
    'accuracy: Thunder under hail':
        0.7,
    'accuracy: Hurricane under no weather':
        0.7,
    'accuracy: Hurricane under the sun':
        0.5,
    'accuracy: Hurricane under the rain':
        1.0,
    'accuracy: Hurricane under a sandstorm':
        0.7,
    'accuracy: Hurricane under hail':
        0.7,
    'accuracy: Blizzard under no weather':
        0.7,
    'accuracy: Blizzard under the sun':
        0.7,
    'accuracy: Blizzard under the rain':
        0.7,
    'accuracy: Blizzard under a sandstorm':
        0.7,
    'accuracy: Blizzard under hail':
        1.0,
    'accuracy: Ember under no weather':
        1.0,
    'accuracy: Ember under the sun':
        1.0,
    'accuracy: Ember under the rain':
        1.0,
    'accuracy: Ember under a sandstorm':
        1.0,
    'accuracy: Ember under hail':
        1.0,
    'order_of: Trick Room off, the user quicker, both use Tackle':
        0,
    'order_of: Trick Room on, the user quicker, both use Tackle':
        1,
    'order_of: Trick Room off, the user quicker, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room on, the user quicker, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room off, the user quicker, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room on, the user quicker, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room off, the target quicker, both use Tackle':
        1,
    'order_of: Trick Room on, the target quicker, both use Tackle':
        0,
    'order_of: Trick Room off, the target quicker, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room on, the target quicker, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room off, the target quicker, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room on, the target quicker, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room off, as fast, the coin for the user, both use Tackle':
        0,
    'order_of: Trick Room on, as fast, the coin for the user, both use Tackle':
        1,
    'order_of: Trick Room off, as fast, the coin for the user, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room on, as fast, the coin for the user, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room off, as fast, the coin for the user, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room on, as fast, the coin for the user, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room off, as fast, the coin for the target, both use Tackle':
        1,
    'order_of: Trick Room on, as fast, the coin for the target, both use Tackle':
        0,
    'order_of: Trick Room off, as fast, the coin for the target, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room on, as fast, the coin for the target, the user Tackle, the target Quick Attack':
        1,
    'order_of: Trick Room off, as fast, the coin for the target, the user Quick Attack, the target Tackle':
        0,
    'order_of: Trick Room on, as fast, the coin for the target, the user Quick Attack, the target Tackle':
        0,
    'imm_ground: a grounded Pokemon, Gravity off':
        False,
    'imm_ground: a Pokemon with Levitate, Gravity off':
        True,
    'imm_ground: one holding an Air Balloon, Gravity off':
        False,
    'imm_ground: one under Magnet Rise, Gravity off':
        True,
    'imm_ground: one under Telekinesis, Gravity off':
        True,
    'imm_ground: a Flying Pokemon, Gravity off':
        True,
    'imm_ground: a Flying Pokemon that used Roost, Gravity off':
        False,
    'imm_ground: a Flying Pokemon hit by Smack Down, Gravity off':
        False,
    'imm_ground: a grounded Pokemon, Gravity on':
        True,
    'imm_ground: a Pokemon with Levitate, Gravity on':
        True,
    'imm_ground: one holding an Air Balloon, Gravity on':
        True,
    'imm_ground: one under Magnet Rise, Gravity on':
        True,
    'imm_ground: one under Telekinesis, Gravity on':
        True,
    'imm_ground: a Flying Pokemon, Gravity on':
        True,
    'imm_ground: a Flying Pokemon that used Roost, Gravity on':
        True,
    'imm_ground: a Flying Pokemon hit by Smack Down, Gravity on':
        True,
    'item_in_force: a Pokemon with Swift Swim, Magic Room off, asked of a view of the field':
        'Leftovers',
    'item_in_force: a Pokemon with Swift Swim, Magic Room on, asked of a view of the field':
        None,
    'stat_values: a Pokemon with Solar Power under the sun, asked of a view of the field':
        (61, 146, 118, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Swift Swim under the rain, asked of a view of the field':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Sand Rush under a sandstorm, asked of a view of the field':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Slush Rush under hail, asked of a view of the field':
        (61, 146, 59, 76, 392, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate, Wonder Room off, asked of a view of the field':
        (61, 146, 59, 76, 196, 1.0, 1.0),
    'stat_values: a Pokemon with Intimidate, Wonder Room on, asked of a view of the field':
        (61, 76, 59, 146, 196, 1.0, 1.0),
    "damage: a Fire move through Light Screen on the target's side, asked of a view of the field":
        0.5,
    "damage: a Normal move through Light Screen on the target's side, asked of a view of the field":
        1,
    "damage: a Fire move through Reflect on the target's side, asked of a view of the field":
        1,
    "damage: a Normal move through Reflect on the target's side, asked of a view of the field":
        0.5,
    "damage: a Fire move through Aurora Veil on the target's side, asked of a view of the field":
        0.5,
    "damage: a Normal move through Aurora Veil on the target's side, asked of a view of the field":
        0.5,
    "damage: an Ember in the sun through Light Screen on the target's side, asked of a view of the field":
        0.75,
    'damage: a Grass move under the Grassy Terrain, asked of a view of the field':
        1.3,
    'damage: a Electric move with Mud Sport, asked of a view of the field':
        0.5,
    'accuracy: Thunder under the sun, asked of a view of the field':
        0.5,
    'accuracy: Thunder under the rain, asked of a view of the field':
        1.0,
    'accuracy: Blizzard under hail, asked of a view of the field':
        1.0,
    'order_of: Trick Room off, the user quicker, both use Tackle, asked of a view of the field':
        0,
    'order_of: Trick Room on, the user quicker, both use Tackle, asked of a view of the field':
        1,
    'imm_ground: a grounded Pokemon, Gravity off, asked of a view of the field':
        False,
    'imm_ground: a grounded Pokemon, Gravity on, asked of a view of the field':
        True,
}
# ---- the end of the block the tool prints ----

_MISSING = object()


def mismatches(place=None):
    """``(the name of a scenario, what the engine answers now, what it answered when ``ANSWERS`` was printed)`` for
    every scenario of ``place`` whose answer is not the recorded one (a missing recording counts): all of them, not
    the first."""
    for name, answer in SCENARIOS:
        if place is not None and not name.startswith(place + ':'):
            continue
        got = answer()
        if got != ANSWERS.get(name, _MISSING):
            yield name, got, ANSWERS.get(name)


class WhatTheFieldIsAsked(unittest.TestCase):
    """Every scenario's answer is the one recorded before the handlers existed."""

    @quiet
    def check(self, place):
        self.assertEqual(['%s: now %r, recorded %r' % wrong for wrong in mismatches(place)], [])

    def test_item_in_force(self):
        self.check('item_in_force')

    def test_stat_values(self):
        self.check('stat_values')

    def test_damage(self):
        self.check('damage')

    def test_accuracy(self):
        self.check('accuracy')

    def test_order_of(self):
        self.check('order_of')

    def test_imm_ground(self):
        self.check('imm_ground')

    def test_every_scenario_is_recorded_and_nothing_else(self):
        names = [name for name, _ in SCENARIOS]
        self.assertEqual(len(names), len(set(names)))                    # no name twice
        self.assertEqual(sorted(names), sorted(ANSWERS))                 # a recording for each scenario, and no other
        self.assertEqual(sorted({name.split(':')[0] for name in names}), sorted(PLACES))


if __name__ == '__main__':
    unittest.main()
