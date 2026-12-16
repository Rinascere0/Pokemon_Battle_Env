"""What the rules ask of the FIELD on the settle side (stage 5 of the refactor, batch 5b, its third pull request).

Run from the repository root::

    python -m unittest tests.test_rules_field_settle -v

The settle side of the engine -- ``engine/mon.py`` (``add_status``, ``end_turn``, ``switch``), ``engine/env.py``
(``Env.step``) and ``engine/utils.py`` (``switch_on``, ``resolve_move``) -- reads the weather, the terrain, the side
conditions and the slot conditions at six places: ``add_status`` (Misty Terrain, Electric Terrain, Leaf Guard in the
sun), ``end_turn`` (Grassy Terrain, the four weathers' end-of-turn block), ``switch`` (Healing Wish, Lunar Dance and
the Z-move ``heal`` slot conditions; Toxic Spikes, Spikes, Sticky Web and Stealth Rock), ``Env.step`` (Wish),
``switch_on`` (the four terrain seeds) and ``resolve_move`` (Crafty Shield, Psychic Terrain and Quick Guard).  These
are the characteristic tests the plan asks for before those reads become handlers registered for the field state they
read (docs/plans/STAGE5_RULES.md, section 5b).

A SCENARIO is a battle at rest with a state set on its field and its two Pokemon prepared as said, and what the
engine does on one settle call (return value where any, events told to the log, resulting state).  ``ANSWERS`` is
what the engine did for every scenario before any settle-side handler existed: a Python literal written by
``tools/probe_field_settle.py`` of the round between the two marks (copied by the tool, never by hand); nothing else
writes in that block.  What it says is what the engine does today, right or wrong: Electric Terrain stops sleep even
for a Pokemon off the ground (pending issue 177), Gravity makes ``imm_ground`` true for everyone (pending issue 176),
an Air Balloon stands on the ground as far as ``imm_ground`` says (pending issue 175), Crafty Shield checks
``target == 'common'`` (pending issue 191), and Psychic Terrain stops any non-zero priority move regardless of
groundedness.
"""
import contextlib
import io
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                               # noqa: E402
from engine import mon                                                     # noqa: E402
from engine.utils import Utils                                               # noqa: E402
from tests.fixtures import _battle, _block, _pivot, _team                  # noqa: E402
from tests.fixtures import quiet                                           # noqa: E402

MOVES = ['Splash', 'Tackle', 'Flail', 'Bubble']          # none of them touches the field
PLAIN = ('Magikarp', 'Leftovers', 'Swift Swim')          # a Water Pokemon that stands on the ground
FLYING = ('Gyarados', 'Leftovers', 'Intimidate')         # a Water/Flying Pokemon
HAZARDS = ('toxicspikes', 'spikes', 'stickyweb', 'stealthrock')
SLOTS = ('healingwish', 'lunardance', 'heal')
BODIES = (
    ('a grounded Pokemon', PLAIN, None),
    ('a Pokemon with Levitate', PLAIN, 'Levitate'),
    ('one holding an Air Balloon', ('Magikarp', 'Air Balloon', 'Swift Swim'), None),
    ('one under Magnet Rise', PLAIN, 'Magnet Rise'),
    ('one under Telekinesis', PLAIN, 'Telekinesis'),
    ('a Flying Pokemon', FLYING, None),
    ('a Flying Pokemon that used Roost', FLYING, 'Roost'),
    ('a Flying Pokemon hit by Smack Down', FLYING, 'Smack Down'),
)


class _Told(object):
    """A log that keeps what it is told: ``(seat, event, val, type)``."""
    keeps_events = True

    def __init__(self):
        self.events = []

    def add(self, actor=None, event=None, target=None, val=0, type=0):
        seat = None if actor is None else actor.pid if hasattr(actor, 'pid') else actor.player.pid
        self.events.append((seat, event, val, type))


def _world(user=PLAIN, target=PLAIN, bench=None):
    """A silent, deterministic battle at rest: ``(env, players, user, target, log)``."""
    with contextlib.redirect_stdout(io.StringIO()):
        blocks0 = [_block(user[0], user[1], user[2], MOVES)]
        if bench is not None:
            blocks0.append(_block(bench[0], bench[1], bench[2], MOVES))
        g = _battle(_team(*blocks0), _team(_block(target[0], target[1], target[2], MOVES)))
    g.env.rng = random.Random(1)
    g.env.outlet = lambda *args, **named: None
    return g.env, list(g.players), _pivot(g, 0), _pivot(g, 1), _Told()


def _make(pkm, how):
    """Apply ``how`` to ``pkm`` (a way of being off the ground, an ability, an item or types)."""
    if how is None:
        return
    if how in ('Levitate', 'Leaf Guard', 'Flower Veil', 'Solar Power', 'Dry Skin', 'Rain Dish', 'Ice Body',
               'Hydration', 'Overcoat', 'Magic Guard', 'Immunity', 'Electric Surge'):
        pkm.ability = pkm.current_ability = how
    elif how == 'Safety Goggles':
        pkm.item = pkm.base_item = 'Safety Goggles'
    elif how == 'Magnet Rise':
        pkm.vstatus['magnetrise'] = 1
    elif how == 'Telekinesis':
        pkm.vstatus['telekinesis'] = 1
    elif how == 'Roost':
        pkm.vstatus['roost'] = 1
    elif how == 'Smack Down':
        pkm.vstatus['smackdown'] = 1


def _weather(env, weather, air_lock=False):
    if weather is not None:
        env.weather = env.real_weather = weather
        env.weather_turn = 3
    if air_lock:
        env.set_air_lock(1)


def _terrain(env, terrain):
    if terrain is not None:
        env.terrain = terrain
        env.terrain_turn = 3


def _scenarios():
    """``[(name, answer_callable)]``: every scenario has a unique name starting with ``<place>: ``."""
    out, seen = [], set()

    def add(name, answer):
        assert name not in seen, 'duplicate scenario name: %s' % name
        seen.add(name)
        out.append((name, answer))

    # ---- 1. add_status (before_status: mistyterrain, electricterrain, sunnyday + Leaf Guard) ----
    def status_case(status, body=PLAIN, how=None, terrain=None, weather=None, air_lock=False,
                    gravity=0, attr=None):
        def answer():
            env, players, pkm, _, log = _world(body)
            _make(pkm, how)
            if attr is not None:
                pkm.attr = list(attr)
            _terrain(env, terrain)
            _weather(env, weather, air_lock=air_lock)
            if gravity:
                env.pseudo_weather['gravity'] = gravity
            got = mon.add_status(log, pkm, env, players, status)
            return (got, pkm.status, pkm.ability_revealed, tuple(log.events))
        return answer

    for status in ('brn', 'slp'):
        add('add_status: grounded Pokemon, no terrain, %s' % status, status_case(status))
    for said, body, how in BODIES:
        add('add_status: Misty Terrain, %s, brn' % said, status_case('brn', body, how, terrain='mistyterrain'))
    add('add_status: Misty Terrain, grounded Pokemon with Gravity, brn',
        status_case('brn', terrain='mistyterrain', gravity=3))
    for status in ('psn', 'slp'):
        add('add_status: Misty Terrain, grounded Pokemon, %s' % status, status_case(status, terrain='mistyterrain'))

    for status in ('slp', 'brn', 'par'):
        add('add_status: Electric Terrain, grounded Pokemon, %s' % status,
            status_case(status, terrain='electricterrain'))
    add('add_status: Electric Terrain, Flying Pokemon, slp', status_case('slp', FLYING, terrain='electricterrain'))
    add('add_status: Electric Terrain, Flying Pokemon, brn', status_case('brn', FLYING, terrain='electricterrain'))
    add('add_status: Electric Terrain, Levitate Pokemon, slp',
        status_case('slp', PLAIN, 'Levitate', terrain='electricterrain'))
    add('add_status: Electric Terrain, grounded Pokemon with Gravity, slp',
        status_case('slp', terrain='electricterrain', gravity=3))

    for status in ('brn', 'par', 'slp'):
        add('add_status: Leaf Guard in the sun, %s' % status, status_case(status, how='Leaf Guard', weather='sunnyday'))
    add('add_status: Leaf Guard in no weather, brn', status_case('brn', how='Leaf Guard'))
    add('add_status: Leaf Guard in the rain, brn', status_case('brn', how='Leaf Guard', weather='RainDance'))
    add('add_status: Leaf Guard in the sun under Air Lock, brn',
        status_case('brn', how='Leaf Guard', weather='sunnyday', air_lock=True))
    add('add_status: Swift Swim in the sun, brn', status_case('brn', weather='sunnyday'))
    # order among protections: terrain -> Flower Veil -> Leaf Guard -> type immunities
    add('add_status: order, Grass Flower Veil under Misty Terrain, brn',
        status_case('brn', how='Flower Veil', attr=['Grass'], terrain='mistyterrain'))
    add('add_status: order, Grass Flower Veil in the sun, brn',
        status_case('brn', how='Flower Veil', attr=['Grass'], weather='sunnyday'))
    add('add_status: order, grounded Leaf Guard in the sun under Misty Terrain, brn',
        status_case('brn', how='Leaf Guard', weather='sunnyday', terrain='mistyterrain'))
    add('add_status: order, Flying Leaf Guard in the sun under Misty Terrain, brn',
        status_case('brn', FLYING, how='Leaf Guard', weather='sunnyday', terrain='mistyterrain'))
    add('add_status: order, Leaf Guard in the sun under Electric Terrain, slp',
        status_case('slp', how='Leaf Guard', weather='sunnyday', terrain='electricterrain'))
    add('add_status: order, Leaf Guard in the sun under Electric Terrain, brn',
        status_case('brn', how='Leaf Guard', weather='sunnyday', terrain='electricterrain'))
    add('add_status: order, Fire Leaf Guard in the sun, brn',
        status_case('brn', how='Leaf Guard', attr=['Fire'], weather='sunnyday'))

    # ---- 2. end_turn (end_of_turn: grassyterrain, sunnyday, RainDance, hail, Sandstorm) ----
    def end_turn_case(body=PLAIN, how=None, terrain=None, weather=None, air_lock=False,
                      gravity=0, hp_cut=0, status=None, attr=None, alive=True, item='None'):
        def answer():
            mon_spec = (body[0], 'None' if item == 'None' else item, body[2])
            env, players, pkm, foe, log = _world(mon_spec)
            if item == 'None':
                pkm.item = pkm.base_item = None
            _make(pkm, how)
            if attr is not None:
                pkm.attr = list(attr)
            if hp_cut == 'one':
                pkm.HP = 1
            elif hp_cut:
                pkm.HP = max(1, pkm.maxHP - hp_cut)
            if status is not None:
                pkm.status = status
            if not alive:
                pkm.HP = 0
                pkm.alive = False
            _terrain(env, terrain)
            _weather(env, weather, air_lock=air_lock)
            if gravity:
                env.pseudo_weather['gravity'] = gravity
            mon.end_turn(log, pkm, env, players, foe)
            return (pkm.HP, pkm.alive, pkm.status, pkm.ability_revealed, tuple(log.events))
        return answer

    add('end_turn: Grassy Terrain, hurt grounded Pokemon', end_turn_case(terrain='grassyterrain', hp_cut=40))
    add('end_turn: Grassy Terrain, full-HP grounded Pokemon', end_turn_case(terrain='grassyterrain'))
    add('end_turn: Grassy Terrain, hurt Flying Pokemon', end_turn_case(FLYING, terrain='grassyterrain', hp_cut=40))
    add('end_turn: Grassy Terrain, hurt Levitate Pokemon',
        end_turn_case(how='Levitate', terrain='grassyterrain', hp_cut=40))
    add('end_turn: Grassy Terrain, hurt grounded Pokemon with Gravity',
        end_turn_case(terrain='grassyterrain', gravity=3, hp_cut=40))
    add('end_turn: Grassy Terrain, fainted Pokemon', end_turn_case(terrain='grassyterrain', alive=False))
    add('end_turn: no terrain, hurt grounded Pokemon', end_turn_case(hp_cut=40))

    add('end_turn: sun, Solar Power', end_turn_case(how='Solar Power', weather='sunnyday'))
    add('end_turn: sun, Solar Power at 1 HP', end_turn_case(how='Solar Power', weather='sunnyday', hp_cut='one'))
    add('end_turn: sun, Dry Skin', end_turn_case(how='Dry Skin', weather='sunnyday'))
    add('end_turn: sun, Swift Swim', end_turn_case(weather='sunnyday'))
    add('end_turn: sun, Solar Power under Air Lock',
        end_turn_case(how='Solar Power', weather='sunnyday', air_lock=True))
    add('end_turn: sun, Solar Power already fainted',
        end_turn_case(how='Solar Power', weather='sunnyday', alive=False))
    add('end_turn: sun, Solar Power fainting from burn before weather',
        end_turn_case(how='Solar Power', weather='sunnyday', status='brn', hp_cut='one'))

    add('end_turn: rain, hurt Dry Skin', end_turn_case(how='Dry Skin', weather='RainDance', hp_cut=40))
    add('end_turn: rain, full-HP Dry Skin', end_turn_case(how='Dry Skin', weather='RainDance'))
    add('end_turn: rain, hurt Rain Dish', end_turn_case(how='Rain Dish', weather='RainDance', hp_cut=40))
    add('end_turn: rain, full-HP Rain Dish', end_turn_case(how='Rain Dish', weather='RainDance'))
    add('end_turn: rain, Hydration with par', end_turn_case(how='Hydration', weather='RainDance', status='par'))
    add('end_turn: rain, Hydration with no status', end_turn_case(how='Hydration', weather='RainDance'))
    add('end_turn: rain, Swift Swim', end_turn_case(weather='RainDance'))
    add('end_turn: rain, Hydration under Air Lock',
        end_turn_case(how='Hydration', weather='RainDance', status='par', air_lock=True))

    add('end_turn: hail, hurt Ice Body on Ice type',
        end_turn_case(how='Ice Body', attr=['Ice'], weather='hail', hp_cut=40))
    add('end_turn: hail, hurt Ice Body on Water type',
        end_turn_case(how='Ice Body', weather='hail', hp_cut=40))
    add('end_turn: hail, plain Water type', end_turn_case(weather='hail'))
    add('end_turn: hail, Ice type', end_turn_case(attr=['Ice'], weather='hail'))
    add('end_turn: hail, Overcoat', end_turn_case(how='Overcoat', weather='hail'))
    add('end_turn: hail, Safety Goggles', end_turn_case(how='Safety Goggles', weather='hail'))
    add('end_turn: hail, Magic Guard', end_turn_case(how='Magic Guard', weather='hail'))
    add('end_turn: hail, plain under Air Lock', end_turn_case(weather='hail', air_lock=True))
    add('end_turn: hail, plain fainting from burn before weather',
        end_turn_case(weather='hail', status='brn', hp_cut='one'))

    add('end_turn: sandstorm, plain Water type', end_turn_case(weather='Sandstorm'))
    for immune_type in ('Ground', 'Rock', 'Steel'):
        add('end_turn: sandstorm, %s type' % immune_type, end_turn_case(attr=[immune_type], weather='Sandstorm'))
    add('end_turn: sandstorm, Overcoat', end_turn_case(how='Overcoat', weather='Sandstorm'))
    add('end_turn: sandstorm, Safety Goggles', end_turn_case(how='Safety Goggles', weather='Sandstorm'))
    add('end_turn: sandstorm, Magic Guard', end_turn_case(how='Magic Guard', weather='Sandstorm'))
    add('end_turn: sandstorm, plain under Air Lock', end_turn_case(weather='Sandstorm', air_lock=True))
    add('end_turn: sandstorm, plain fainting from burn before weather',
        end_turn_case(weather='Sandstorm', status='brn', hp_cut='one'))

    # ---- 3. switch_slot (switch_in slot conditions: healingwish, lunardance, heal) ----
    def slot_case(slots0=None, slots1=None, with_old=True, status='par', hp_cut=60):
        def answer():
            env, players, old, foe, log = _world(PLAIN, PLAIN, bench=PLAIN)
            incoming = players[0].pkms[1]
            incoming.HP = max(1, incoming.maxHP - hp_cut)
            incoming.status = status
            for key, val in (slots0 or {}).items():
                env.slot_condition[0][key] = val
            for key, val in (slots1 or {}).items():
                env.slot_condition[1][key] = val
            mon.switch(log, incoming, env, players, old_pivot=old if with_old else None, foe=foe)
            return (incoming.HP, incoming.status,
                    tuple((k, env.slot_condition[0][k]) for k in SLOTS),
                    tuple((k, env.slot_condition[1][k]) for k in SLOTS),
                    tuple(log.events))
        return answer

    add('switch_slot: no slot condition', slot_case())
    add('switch_slot: healingwish on own side', slot_case({'healingwish': 1}))
    add('switch_slot: lunardance on own side', slot_case({'lunardance': 1}, status='brn'))
    add('switch_slot: Z heal on own side', slot_case({'heal': True}, status='psn'))
    add('switch_slot: healingwish on lead send-out (no old_pivot)', slot_case({'healingwish': 1}, with_old=False))
    add('switch_slot: lunardance on lead send-out (no old_pivot)', slot_case({'lunardance': 1}, with_old=False))
    add('switch_slot: Z heal on lead send-out (no old_pivot)', slot_case({'heal': True}, with_old=False))
    add('switch_slot: healingwish on foe side only', slot_case(slots1={'healingwish': 1}))
    add('switch_slot: lunardance on foe side only', slot_case(slots1={'lunardance': 1}))
    add('switch_slot: Z heal on foe side only', slot_case(slots1={'heal': True}))
    # elif priority: only the first active one triggers and clears itself
    add('switch_slot: priority, healingwish and lunardance both on',
        slot_case({'healingwish': 1, 'lunardance': 1}))
    add('switch_slot: priority, lunardance and heal both on',
        slot_case({'lunardance': 1, 'heal': 1}))
    add('switch_slot: priority, healingwish and heal both on',
        slot_case({'healingwish': 1, 'heal': 1}))
    add('switch_slot: priority, all three on',
        slot_case({'healingwish': 1, 'lunardance': 1, 'heal': 1}))

    # ---- 4. switch_hazards (entry_hazards: toxicspikes, spikes, stickyweb, stealthrock) ----
    def hazard_case(side0=None, side1=None, body=PLAIN, how=None, attr=None, gravity=0,
                    terrain=None, hp_cut=0):
        def answer():
            env, players, old, foe, log = _world(PLAIN, PLAIN, bench=body)
            incoming = players[0].pkms[1]
            _make(incoming, how)
            if attr is not None:
                incoming.attr = list(attr)
            if hp_cut == 'one':
                incoming.HP = 1
            elif hp_cut:
                incoming.HP = max(1, incoming.maxHP - hp_cut)
            for key, val in (side0 or {}).items():
                env.side_condition[0][key] = val
            for key, val in (side1 or {}).items():
                env.side_condition[1][key] = val
            if gravity:
                env.pseudo_weather['gravity'] = gravity
            _terrain(env, terrain)
            mon.switch(log, incoming, env, players, old_pivot=old, foe=foe)
            return (incoming.HP, incoming.alive, incoming.status, incoming.stat_lv['spe'],
                    tuple((k, env.side_condition[0][k]) for k in HAZARDS),
                    tuple((k, env.side_condition[1][k]) for k in HAZARDS),
                    tuple(log.events))
        return answer

    add('switch_hazards: no hazards', hazard_case())
    add('switch_hazards: Toxic Spikes 1 layer, grounded plain', hazard_case({'toxicspikes': 1}))
    add('switch_hazards: Toxic Spikes 2 layers, grounded plain', hazard_case({'toxicspikes': 2}))
    add('switch_hazards: Toxic Spikes 1 layer, grounded Poison absorbs',
        hazard_case({'toxicspikes': 1}, attr=['Poison']))
    add('switch_hazards: Toxic Spikes 2 layers, grounded Poison absorbs',
        hazard_case({'toxicspikes': 2}, attr=['Poison']))
    add('switch_hazards: Toxic Spikes 1 layer, Flying Poison does not absorb',
        hazard_case({'toxicspikes': 1}, body=FLYING, attr=['Poison', 'Flying']))
    add('switch_hazards: Toxic Spikes 1 layer, grounded Steel immune',
        hazard_case({'toxicspikes': 1}, attr=['Steel']))
    add('switch_hazards: Toxic Spikes 1 layer, grounded Immunity ability',
        hazard_case({'toxicspikes': 1}, how='Immunity'))
    add('switch_hazards: Toxic Spikes 1 layer, Flying', hazard_case({'toxicspikes': 1}, body=FLYING))
    add('switch_hazards: Toxic Spikes 1 layer, Levitate', hazard_case({'toxicspikes': 1}, how='Levitate'))
    add('switch_hazards: Toxic Spikes 1 layer, Gravity', hazard_case({'toxicspikes': 1}, gravity=3))
    add('switch_hazards: Toxic Spikes 1 layer, Air Balloon',
        hazard_case({'toxicspikes': 1}, body=('Magikarp', 'Air Balloon', 'Swift Swim')))
    add('switch_hazards: Toxic Spikes 1 layer under Misty Terrain',
        hazard_case({'toxicspikes': 1}, terrain='mistyterrain'))
    add('switch_hazards: Toxic Spikes 1 layer on foe side only', hazard_case(side1={'toxicspikes': 1}))

    for layers in (1, 2, 3):
        add('switch_hazards: Spikes %d layers, grounded plain' % layers, hazard_case({'spikes': layers}))
    add('switch_hazards: Spikes 2 layers, Magic Guard', hazard_case({'spikes': 2}, how='Magic Guard'))
    add('switch_hazards: Spikes 2 layers, Flying', hazard_case({'spikes': 2}, body=FLYING))
    add('switch_hazards: Spikes 2 layers, Levitate', hazard_case({'spikes': 2}, how='Levitate'))
    add('switch_hazards: Spikes 2 layers, Gravity', hazard_case({'spikes': 2}, gravity=3))
    add('switch_hazards: Spikes 2 layers on foe side only', hazard_case(side1={'spikes': 2}))

    add('switch_hazards: Sticky Web, grounded plain', hazard_case({'stickyweb': 1}))
    add('switch_hazards: Sticky Web, Magic Guard', hazard_case({'stickyweb': 1}, how='Magic Guard'))
    add('switch_hazards: Sticky Web, Flying', hazard_case({'stickyweb': 1}, body=FLYING))
    add('switch_hazards: Sticky Web, Levitate', hazard_case({'stickyweb': 1}, how='Levitate'))
    add('switch_hazards: Sticky Web, Gravity', hazard_case({'stickyweb': 1}, gravity=3))
    add('switch_hazards: Sticky Web on foe side only', hazard_case(side1={'stickyweb': 1}))

    add('switch_hazards: Stealth Rock, grounded Water', hazard_case({'stealthrock': 1}))
    add('switch_hazards: Stealth Rock, Flying (2x weak)', hazard_case({'stealthrock': 1}, body=FLYING))
    add('switch_hazards: Stealth Rock, Steel/Ground (0.25x resist)',
        hazard_case({'stealthrock': 1}, attr=['Steel', 'Ground']))
    add('switch_hazards: Stealth Rock, Magic Guard', hazard_case({'stealthrock': 1}, how='Magic Guard'))
    add('switch_hazards: Stealth Rock, Gravity', hazard_case({'stealthrock': 1}, gravity=3))
    add('switch_hazards: Stealth Rock on foe side only', hazard_case(side1={'stealthrock': 1}))

    all_four = {'toxicspikes': 1, 'spikes': 2, 'stickyweb': 1, 'stealthrock': 1}
    add('switch_hazards: all four together, grounded plain', hazard_case(all_four))
    add('switch_hazards: all four together, grounded at 1 HP', hazard_case(all_four, hp_cut='one'))
    add('switch_hazards: all four together, grounded Poison', hazard_case(all_four, attr=['Poison']))
    add('switch_hazards: all four together, Flying', hazard_case(all_four, body=FLYING))

    # ---- 5. env_step (end_of_turn slot: Wish) ----
    def wish_case(wish0=None, wish1=None, hp_cut0=0, hp_cut1=0, switch_bench=False):
        def answer():
            env, players, p0, p1, log = _world(PLAIN, PLAIN, bench=FLYING if switch_bench else None)
            if switch_bench:
                players[0].pivot = 1
                p0 = players[0].get_pivot()
            if hp_cut0:
                p0.HP = max(1, p0.maxHP - hp_cut0)
            if hp_cut1:
                p1.HP = max(1, p1.maxHP - hp_cut1)
            if wish0 is not None:
                env.slot_condition[0]['Wish'] = dict(wish0)
            if wish1 is not None:
                env.slot_condition[1]['Wish'] = dict(wish1)
            env.step(players, log)
            return ((p0.HP, p1.HP),
                    (env.slot_condition[0]['Wish'], env.slot_condition[1]['Wish']),
                    tuple(log.events))
        return answer

    add('env_step: no Wish', wish_case())
    add('env_step: Wish turn 2 counts down to 1', wish_case(wish0={'turn': 2, 'val': 90.0}, hp_cut0=100))
    add('env_step: Wish turn 1 heals hurt pivot', wish_case(wish0={'turn': 1, 'val': 90.0}, hp_cut0=100))
    add('env_step: Wish turn 1 at full HP', wish_case(wish0={'turn': 1, 'val': 90.0}))
    add('env_step: Wish turn 1 heals switched-in bench pivot',
        wish_case(wish0={'turn': 1, 'val': 90.0}, hp_cut0=120, switch_bench=True))
    add('env_step: Wish turn 1 on side 1 only', wish_case(wish1={'turn': 1, 'val': 90.0}, hp_cut1=100))
    add('env_step: Wish turn 1 on both sides',
        wish_case(wish0={'turn': 1, 'val': 90.0}, wish1={'turn': 1, 'val': 60.0}, hp_cut0=100, hp_cut1=80))

    # ---- 6. switch_on (switch_in terrain: the four terrain seeds) ----
    def switch_on_case(item, terrain=None, how=None, switch_on=True, activate=False, reversed_players=False):
        def answer():
            env, players, pkm, _, log = _world(('Magikarp', item, 'Swift Swim'))
            _make(pkm, how)
            pkm.switch_on = switch_on
            pkm.activate = activate
            players[1].get_pivot().switch_on = False
            players[1].get_pivot().activate = False
            _terrain(env, terrain)
            order = [players[1], players[0]] if reversed_players else players
            Utils(log).switch_on(order, env)
            return (pkm.item, pkm.used_item, pkm.stat_lv['def'], pkm.stat_lv['spd'],
                    env.terrain, tuple(log.events))
        return answer

    SEEDS = (
        ('Electric Seed', 'electricterrain'),
        ('Grassy Seed', 'grassyterrain'),
        ('Psychic Seed', 'psychicterrain'),
        ('Misty Seed', 'mistyterrain'),
    )
    for seed, terrain in SEEDS:
        add('switch_on: %s on %s' % (seed, terrain), switch_on_case(seed, terrain=terrain))
        add('switch_on: Leftovers on %s' % terrain, switch_on_case('Leftovers', terrain=terrain))
    for (seed, _), (_, other) in zip(SEEDS, SEEDS[1:] + SEEDS[:1]):
        add('switch_on: %s on %s (mismatch)' % (seed, other), switch_on_case(seed, terrain=other))
    add('switch_on: Electric Seed on no terrain', switch_on_case('Electric Seed'))
    add('switch_on: Psychic Seed on no terrain', switch_on_case('Psychic Seed'))
    add('switch_on: Electric Seed with switch_on=False (activate only)',
        switch_on_case('Electric Seed', terrain='electricterrain', switch_on=False, activate=True))
    add('switch_on: Electric Surge holding Electric Seed',
        switch_on_case('Electric Seed', how='Electric Surge', switch_on=True, activate=True))
    add('switch_on: Electric Seed on electricterrain, reversed players order',
        switch_on_case('Electric Seed', terrain='electricterrain', reversed_players=True))

    # ---- 7. resolve_move (before_move: craftyshield; before_priority: psychicterrain, quickguard) ----
    def resolve_case(move_key, terrain=None, target_side=None, user_side=None, target_body=PLAIN,
                     move_override=None):
        def answer():
            env, players, user, target, log = _world(PLAIN, target_body)
            _terrain(env, terrain)
            for key, val in (target_side or {}).items():
                env.side_condition[target.pid][key] = val
            for key, val in (user_side or {}).items():
                env.side_condition[user.pid][key] = val
            move = dict(Moves[move_key])
            if move_override:
                move.update(move_override)
            user.turn = True
            Utils(log).resolve_move(user, target, move, env, players, False)
            return (target.HP, tuple(log.events))
        return answer

    add('resolve_move: Crafty Shield on target, common-target move',
        resolve_case('tackle', target_side={'craftyshield': 1}, move_override={'target': 'common'}))
    add('resolve_move: Crafty Shield on user only, common-target move',
        resolve_case('tackle', user_side={'craftyshield': 1}, move_override={'target': 'common'}))
    add('resolve_move: Crafty Shield off, common-target move',
        resolve_case('tackle', move_override={'target': 'common'}))
    add('resolve_move: Crafty Shield on target, normal-target move',
        resolve_case('tackle', target_side={'craftyshield': 1}))

    add('resolve_move: Psychic Terrain, Quick Attack on grounded target',
        resolve_case('quickattack', terrain='psychicterrain'))
    add('resolve_move: Psychic Terrain, Quick Attack on Flying target',
        resolve_case('quickattack', terrain='psychicterrain', target_body=FLYING))
    add('resolve_move: no terrain, Quick Attack on grounded target',
        resolve_case('quickattack'))
    add('resolve_move: Psychic Terrain, Tackle (priority 0)',
        resolve_case('tackle', terrain='psychicterrain'))
    add('resolve_move: Psychic Terrain, Protect (priority +4, target self)',
        resolve_case('protect', terrain='psychicterrain'))
    add('resolve_move: Psychic Terrain, Quick Guard (priority +3, target allySide)',
        resolve_case('quickguard', terrain='psychicterrain'))
    add('resolve_move: Psychic Terrain, Roar (priority -6, target normal)',
        resolve_case('roar', terrain='psychicterrain'))

    add('resolve_move: Quick Guard on target, Quick Attack',
        resolve_case('quickattack', target_side={'quickguard': 1}))
    add('resolve_move: Quick Guard on user only, Quick Attack',
        resolve_case('quickattack', user_side={'quickguard': 1}))
    add('resolve_move: Quick Guard on target, Tackle (priority 0)',
        resolve_case('tackle', target_side={'quickguard': 1}))
    add('resolve_move: Quick Guard on target, Protect (target self)',
        resolve_case('protect', target_side={'quickguard': 1}))
    add('resolve_move: Quick Guard on target, Roar (priority -6)',
        resolve_case('roar', target_side={'quickguard': 1}))

    # order & precedence
    add('resolve_move: order, Psychic Terrain and Quick Guard both on, Quick Attack',
        resolve_case('quickattack', terrain='psychicterrain', target_side={'quickguard': 1}))
    add('resolve_move: order, Crafty Shield, Psychic Terrain and Quick Guard all on, common priority move',
        resolve_case('quickattack', terrain='psychicterrain',
                     target_side={'craftyshield': 1, 'quickguard': 1}, move_override={'target': 'common'}))

    return out


SCENARIOS = _scenarios()
PLACES = ('add_status', 'end_turn', 'switch_slot', 'switch_hazards', 'env_step', 'switch_on', 'resolve_move')

# ---- printed by tools/probe_field_settle.py: the tool's block, nothing else writes in it ----
ANSWERS = {
    'add_status: grounded Pokemon, no terrain, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: grounded Pokemon, no terrain, slp':
        (True, 'slp', False, ((0, 'status', 'asleep', 0),)),
    'add_status: Misty Terrain, a grounded Pokemon, brn':
        (False, None, False, ((0, '+mistyterrain', 0, 0),)),
    'add_status: Misty Terrain, a Pokemon with Levitate, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Misty Terrain, one holding an Air Balloon, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Misty Terrain, one under Magnet Rise, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Misty Terrain, one under Telekinesis, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Misty Terrain, a Flying Pokemon, brn':
        (True, 'brn', True, ((0, 'status', 'burned', 0),)),
    'add_status: Misty Terrain, a Flying Pokemon that used Roost, brn':
        (False, None, True, ((0, '+mistyterrain', 0, 0),)),
    'add_status: Misty Terrain, a Flying Pokemon hit by Smack Down, brn':
        (False, None, True, ((0, '+mistyterrain', 0, 0),)),
    'add_status: Misty Terrain, grounded Pokemon with Gravity, brn':
        (False, None, False, ((0, '+mistyterrain', 0, 0),)),
    'add_status: Misty Terrain, grounded Pokemon, psn':
        (False, None, False, ((0, '+mistyterrain', 0, 0),)),
    'add_status: Misty Terrain, grounded Pokemon, slp':
        (False, None, False, ((0, '+mistyterrain', 0, 0),)),
    'add_status: Electric Terrain, grounded Pokemon, slp':
        (False, None, False, ((0, '+electricterrain', 0, 0),)),
    'add_status: Electric Terrain, grounded Pokemon, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Electric Terrain, grounded Pokemon, par':
        (True, 'par', False, ((0, 'status', 'paralysed', 0),)),
    'add_status: Electric Terrain, Flying Pokemon, slp':
        (True, 'slp', True, ((0, 'status', 'asleep', 0),)),
    'add_status: Electric Terrain, Flying Pokemon, brn':
        (True, 'brn', True, ((0, 'status', 'burned', 0),)),
    'add_status: Electric Terrain, Levitate Pokemon, slp':
        (True, 'slp', False, ((0, 'status', 'asleep', 0),)),
    'add_status: Electric Terrain, grounded Pokemon with Gravity, slp':
        (False, None, False, ((0, '+electricterrain', 0, 0),)),
    'add_status: Leaf Guard in the sun, brn':
        (False, None, True, ((0, 'Leaf Guard', 0, 2),)),
    'add_status: Leaf Guard in the sun, par':
        (False, None, True, ((0, 'Leaf Guard', 0, 2),)),
    'add_status: Leaf Guard in the sun, slp':
        (False, None, True, ((0, 'Leaf Guard', 0, 2),)),
    'add_status: Leaf Guard in no weather, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Leaf Guard in the rain, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Leaf Guard in the sun under Air Lock, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: Swift Swim in the sun, brn':
        (True, 'brn', False, ((0, 'status', 'burned', 0),)),
    'add_status: order, Grass Flower Veil under Misty Terrain, brn':
        (False, None, False, ((0, '+mistyterrain', 0, 0),)),
    'add_status: order, Grass Flower Veil in the sun, brn':
        (False, None, True, ((0, 'Flower Veil', 0, 2),)),
    'add_status: order, grounded Leaf Guard in the sun under Misty Terrain, brn':
        (False, None, False, ((0, '+mistyterrain', 0, 0),)),
    'add_status: order, Flying Leaf Guard in the sun under Misty Terrain, brn':
        (False, None, True, ((0, 'Leaf Guard', 0, 2),)),
    'add_status: order, Leaf Guard in the sun under Electric Terrain, slp':
        (False, None, False, ((0, '+electricterrain', 0, 0),)),
    'add_status: order, Leaf Guard in the sun under Electric Terrain, brn':
        (False, None, True, ((0, 'Leaf Guard', 0, 2),)),
    'add_status: order, Fire Leaf Guard in the sun, brn':
        (False, None, True, ((0, 'Leaf Guard', 0, 2),)),
    'end_turn: Grassy Terrain, hurt grounded Pokemon':
        (219, True, None, False, ((0, '+grassyterrain', 0, 0), (0, 'heal', 6.1, 0))),
    'end_turn: Grassy Terrain, full-HP grounded Pokemon':
        (244, True, None, False, ()),
    'end_turn: Grassy Terrain, hurt Flying Pokemon':
        (354, True, None, True, ()),
    'end_turn: Grassy Terrain, hurt Levitate Pokemon':
        (204, True, None, False, ()),
    'end_turn: Grassy Terrain, hurt grounded Pokemon with Gravity':
        (219, True, None, False, ((0, '+grassyterrain', 0, 0), (0, 'heal', 6.1, 0))),
    'end_turn: Grassy Terrain, fainted Pokemon':
        (0, False, None, False, ()),
    'end_turn: no terrain, hurt grounded Pokemon':
        (204, True, None, False, ()),
    'end_turn: sun, Solar Power':
        (214, True, None, False, ((0, 'solarpower', 0, 0), (0, 'lost', 12.3, 0))),
    'end_turn: sun, Solar Power at 1 HP':
        (0, False, None, False, ((0, 'solarpower', 0, 0), (0, 'lost', 0.4, 0), (0, 'faint', 0, 0))),
    'end_turn: sun, Dry Skin':
        (214, True, None, False, ((0, 'dryskin', 0, 0), (0, 'lost', 12.3, 0))),
    'end_turn: sun, Swift Swim':
        (244, True, None, False, ()),
    'end_turn: sun, Solar Power under Air Lock':
        (244, True, None, False, ()),
    'end_turn: sun, Solar Power already fainted':
        (0, False, None, False, ()),
    'end_turn: sun, Solar Power fainting from burn before weather':
        (0, False, 'brn', False, ((0, '+brn', 0, 0), (0, 'lost', 0.4, 0), (0, 'faint', 0, 0))),
    'end_turn: rain, hurt Dry Skin':
        (234, True, None, False, ((0, 'dryskin', 0, 0), (0, 'heal', 12.3, 0))),
    'end_turn: rain, full-HP Dry Skin':
        (244, True, None, False, ((0, 'dryskin', 0, 0),)),
    'end_turn: rain, hurt Rain Dish':
        (219, True, None, False, ((0, 'Rain Dish', 0, 0), (0, 'heal', 6.1, 0))),
    'end_turn: rain, full-HP Rain Dish':
        (244, True, None, False, ((0, 'Rain Dish', 0, 0),)),
    'end_turn: rain, Hydration with par':
        (244, True, None, True, ((0, 'Hydration', 0, 2), (0, '-status', 'par', 0))),
    'end_turn: rain, Hydration with no status':
        (244, True, None, False, ()),
    'end_turn: rain, Swift Swim':
        (244, True, None, False, ()),
    'end_turn: rain, Hydration under Air Lock':
        (244, True, 'par', False, ()),
    'end_turn: hail, hurt Ice Body on Ice type':
        (219, True, None, False, ((0, 'Ice Body', 0, 0), (0, 'heal', 6.1, 0))),
    'end_turn: hail, hurt Ice Body on Water type':
        (204, True, None, False, ((0, 'Ice Body', 0, 0), (0, 'heal', 6.1, 0), (0, '+hail', 0, 0), (0, 'lost', 6.1, 0))),
    'end_turn: hail, plain Water type':
        (229, True, None, False, ((0, '+hail', 0, 0), (0, 'lost', 6.1, 0))),
    'end_turn: hail, Ice type':
        (244, True, None, False, ()),
    'end_turn: hail, Overcoat':
        (244, True, None, False, ()),
    'end_turn: hail, Safety Goggles':
        (244, True, None, False, ()),
    'end_turn: hail, Magic Guard':
        (244, True, None, False, ((0, '+hail', 0, 0),)),
    'end_turn: hail, plain under Air Lock':
        (244, True, None, False, ()),
    'end_turn: hail, plain fainting from burn before weather':
        (0, False, 'brn', False, ((0, '+brn', 0, 0), (0, 'lost', 0.4, 0), (0, 'faint', 0, 0))),
    'end_turn: sandstorm, plain Water type':
        (229, True, None, False, ((0, '+Sandstorm', 0, 0), (0, 'lost', 6.1, 0))),
    'end_turn: sandstorm, Ground type':
        (244, True, None, False, ()),
    'end_turn: sandstorm, Rock type':
        (244, True, None, False, ()),
    'end_turn: sandstorm, Steel type':
        (244, True, None, False, ()),
    'end_turn: sandstorm, Overcoat':
        (244, True, None, False, ()),
    'end_turn: sandstorm, Safety Goggles':
        (244, True, None, False, ()),
    'end_turn: sandstorm, Magic Guard':
        (244, True, None, False, ((0, '+Sandstorm', 0, 0),)),
    'end_turn: sandstorm, plain under Air Lock':
        (244, True, None, False, ()),
    'end_turn: sandstorm, plain fainting from burn before weather':
        (0, False, 'brn', False, ((0, '+brn', 0, 0), (0, 'lost', 0.4, 0), (0, 'faint', 0, 0))),
    'switch_slot: no slot condition':
        (184, 'par', (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ()),
    'switch_slot: healingwish on own side':
        (244, None, (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, '+healingwish', 0, 0), (0, 'heal', 24.6, 0), (0, '-status', 'par', 0))),
    'switch_slot: lunardance on own side':
        (244, None, (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, '+lunardance', 0, 0), (0, 'heal', 24.6, 0), (0, '-status', 'brn', 0))),
    'switch_slot: Z heal on own side':
        (244, None, (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, 'heal', 24.6, 0), (0, '-status', 'psn', 0))),
    'switch_slot: healingwish on lead send-out (no old_pivot)':
        (184, 'par', (('healingwish', 1), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ()),
    'switch_slot: lunardance on lead send-out (no old_pivot)':
        (184, 'par', (('healingwish', 0), ('lunardance', 1), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ()),
    'switch_slot: Z heal on lead send-out (no old_pivot)':
        (184, 'par', (('healingwish', 0), ('lunardance', 0), ('heal', True)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ()),
    'switch_slot: healingwish on foe side only':
        (184, 'par', (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 1), ('lunardance', 0), ('heal', 0)), ()),
    'switch_slot: lunardance on foe side only':
        (184, 'par', (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 1), ('heal', 0)), ()),
    'switch_slot: Z heal on foe side only':
        (184, 'par', (('healingwish', 0), ('lunardance', 0), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', True)), ()),
    'switch_slot: priority, healingwish and lunardance both on':
        (244, None, (('healingwish', 0), ('lunardance', 1), ('heal', 0)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, '+healingwish', 0, 0), (0, 'heal', 24.6, 0), (0, '-status', 'par', 0))),
    'switch_slot: priority, lunardance and heal both on':
        (244, None, (('healingwish', 0), ('lunardance', 0), ('heal', 1)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, '+lunardance', 0, 0), (0, 'heal', 24.6, 0), (0, '-status', 'par', 0))),
    'switch_slot: priority, healingwish and heal both on':
        (244, None, (('healingwish', 0), ('lunardance', 0), ('heal', 1)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, '+healingwish', 0, 0), (0, 'heal', 24.6, 0), (0, '-status', 'par', 0))),
    'switch_slot: priority, all three on':
        (244, None, (('healingwish', 0), ('lunardance', 1), ('heal', 1)), (('healingwish', 0), ('lunardance', 0), ('heal', 0)), ((0, '+healingwish', 0, 0), (0, 'heal', 24.6, 0), (0, '-status', 'par', 0))),
    'switch_hazards: no hazards':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer, grounded plain':
        (244, True, 'psn', 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+toxicspikes', 0, 0), (0, 'status', 'poisoned', 0))),
    'switch_hazards: Toxic Spikes 2 layers, grounded plain':
        (244, True, 'tox', 0, (('toxicspikes', 2), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+toxicspikes', 0, 0), (0, 'status', 'badly poisoned', 0))),
    'switch_hazards: Toxic Spikes 1 layer, grounded Poison absorbs':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '-toxicspikes', 0, 0),)),
    'switch_hazards: Toxic Spikes 2 layers, grounded Poison absorbs':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '-toxicspikes', 0, 0),)),
    'switch_hazards: Toxic Spikes 1 layer, Flying Poison does not absorb':
        (394, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer, grounded Steel immune':
        (244, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer, grounded Immunity ability':
        (244, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer, Flying':
        (394, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer, Levitate':
        (244, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer, Gravity':
        (244, True, 'psn', 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+toxicspikes', 0, 0), (0, 'status', 'poisoned', 0))),
    'switch_hazards: Toxic Spikes 1 layer, Air Balloon':
        (244, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Toxic Spikes 1 layer under Misty Terrain':
        (244, True, None, 0, (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+toxicspikes', 0, 0), (0, '+mistyterrain', 0, 0))),
    'switch_hazards: Toxic Spikes 1 layer on foe side only':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 1), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Spikes 1 layers, grounded plain':
        (214, True, None, 0, (('toxicspikes', 0), ('spikes', 1), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+spikes', 0, 0), (0, 'lost', 12.3, 0))),
    'switch_hazards: Spikes 2 layers, grounded plain':
        (183, True, None, 0, (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+spikes', 0, 0), (0, 'lost', 25.0, 0))),
    'switch_hazards: Spikes 3 layers, grounded plain':
        (153, True, None, 0, (('toxicspikes', 0), ('spikes', 3), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+spikes', 0, 0), (0, 'lost', 37.3, 0))),
    'switch_hazards: Spikes 2 layers, Magic Guard':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Spikes 2 layers, Flying':
        (394, True, None, 0, (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Spikes 2 layers, Levitate':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Spikes 2 layers, Gravity':
        (183, True, None, 0, (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+spikes', 0, 0), (0, 'lost', 25.0, 0))),
    'switch_hazards: Spikes 2 layers on foe side only':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Sticky Web, grounded plain':
        (244, True, None, -1, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 1), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stickyweb', 0, 0), (0, '-1', 'Spe', 0))),
    'switch_hazards: Sticky Web, Magic Guard':
        (244, True, None, -1, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 1), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stickyweb', 0, 0), (0, '-1', 'Spe', 0))),
    'switch_hazards: Sticky Web, Flying':
        (394, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 1), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Sticky Web, Levitate':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 1), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Sticky Web, Gravity':
        (244, True, None, -1, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 1), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stickyweb', 0, 0), (0, '-1', 'Spe', 0))),
    'switch_hazards: Sticky Web on foe side only':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 1), ('stealthrock', 0)), ()),
    'switch_hazards: Stealth Rock, grounded Water':
        (214, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stealthrock', 0, 0), (0, 'lost', 12.3, 0))),
    'switch_hazards: Stealth Rock, Flying (2x weak)':
        (296, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stealthrock', 0, 0), (0, 'lost', 24.9, 0))),
    'switch_hazards: Stealth Rock, Steel/Ground (0.25x resist)':
        (237, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stealthrock', 0, 0), (0, 'lost', 2.9, 0))),
    'switch_hazards: Stealth Rock, Magic Guard':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ()),
    'switch_hazards: Stealth Rock, Gravity':
        (214, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stealthrock', 0, 0), (0, 'lost', 12.3, 0))),
    'switch_hazards: Stealth Rock on foe side only':
        (244, True, None, 0, (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 1)), ()),
    'switch_hazards: all four together, grounded plain':
        (153, True, 'psn', -1, (('toxicspikes', 1), ('spikes', 2), ('stickyweb', 1), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+toxicspikes', 0, 0), (0, 'status', 'poisoned', 0), (0, '+spikes', 0, 0), (0, 'lost', 25.0, 0), (0, '+stickyweb', 0, 0), (0, '-1', 'Spe', 0), (0, '+stealthrock', 0, 0), (0, 'lost', 12.3, 0))),
    'switch_hazards: all four together, grounded at 1 HP':
        (0, False, 'psn', 0, (('toxicspikes', 1), ('spikes', 2), ('stickyweb', 1), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+toxicspikes', 0, 0), (0, 'status', 'poisoned', 0), (0, '+spikes', 0, 0), (0, 'lost', 0.4, 0), (0, 'faint', 0, 0), (0, '+stickyweb', 0, 0), (0, '+stealthrock', 0, 0))),
    'switch_hazards: all four together, grounded Poison':
        (153, True, None, -1, (('toxicspikes', 0), ('spikes', 2), ('stickyweb', 1), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '-toxicspikes', 0, 0), (0, '+spikes', 0, 0), (0, 'lost', 25.0, 0), (0, '+stickyweb', 0, 0), (0, '-1', 'Spe', 0), (0, '+stealthrock', 0, 0), (0, 'lost', 12.3, 0))),
    'switch_hazards: all four together, Flying':
        (296, True, None, 0, (('toxicspikes', 1), ('spikes', 2), ('stickyweb', 1), ('stealthrock', 1)), (('toxicspikes', 0), ('spikes', 0), ('stickyweb', 0), ('stealthrock', 0)), ((0, '+stealthrock', 0, 0), (0, 'lost', 24.9, 0))),
    'env_step: no Wish':
        ((244, 244), (None, None), ()),
    'env_step: Wish turn 2 counts down to 1':
        ((144, 244), ({'turn': 1, 'val': 90.0}, None), ()),
    'env_step: Wish turn 1 heals hurt pivot':
        ((234, 244), (None, None), ((0, '+wish', 0, 0), (0, 'heal', 36.9, 0))),
    'env_step: Wish turn 1 at full HP':
        ((244, 244), (None, None), ((0, '+wish', 0, 0),)),
    'env_step: Wish turn 1 heals switched-in bench pivot':
        ((364, 244), (None, None), ((0, '+wish', 0, 0), (0, 'heal', 22.8, 0))),
    'env_step: Wish turn 1 on side 1 only':
        ((244, 234), (None, None), ((1, '+wish', 0, 0), (1, 'heal', 36.9, 0))),
    'env_step: Wish turn 1 on both sides':
        ((234, 224), (None, None), ((0, '+wish', 0, 0), (0, 'heal', 36.9, 0), (1, '+wish', 0, 0), (1, 'heal', 24.6, 0))),
    'switch_on: Electric Seed on electricterrain':
        (None, 'Electric Seed', 1, 0, 'electricterrain', ((0, 'use item', 0, 0), (0, 'use_item', 'Electric Seed', 0), (0, '+1', 'Def', 0))),
    'switch_on: Leftovers on electricterrain':
        ('Leftovers', None, 0, 0, 'electricterrain', ()),
    'switch_on: Grassy Seed on grassyterrain':
        (None, 'Grassy Seed', 1, 0, 'grassyterrain', ((0, 'use item', 0, 0), (0, 'use_item', 'Grassy Seed', 0), (0, '+1', 'Def', 0))),
    'switch_on: Leftovers on grassyterrain':
        ('Leftovers', None, 0, 0, 'grassyterrain', ()),
    'switch_on: Psychic Seed on psychicterrain':
        (None, 'Psychic Seed', 0, 1, 'psychicterrain', ((0, 'use item', 0, 0), (0, 'use_item', 'Psychic Seed', 0), (0, '+1', 'Sp. Def', 0))),
    'switch_on: Leftovers on psychicterrain':
        ('Leftovers', None, 0, 0, 'psychicterrain', ()),
    'switch_on: Misty Seed on mistyterrain':
        (None, 'Misty Seed', 0, 1, 'mistyterrain', ((0, 'use item', 0, 0), (0, 'use_item', 'Misty Seed', 0), (0, '+1', 'Sp. Def', 0))),
    'switch_on: Leftovers on mistyterrain':
        ('Leftovers', None, 0, 0, 'mistyterrain', ()),
    'switch_on: Electric Seed on grassyterrain (mismatch)':
        ('Electric Seed', None, 0, 0, 'grassyterrain', ()),
    'switch_on: Grassy Seed on psychicterrain (mismatch)':
        ('Grassy Seed', None, 0, 0, 'psychicterrain', ()),
    'switch_on: Psychic Seed on mistyterrain (mismatch)':
        ('Psychic Seed', None, 0, 0, 'mistyterrain', ()),
    'switch_on: Misty Seed on electricterrain (mismatch)':
        ('Misty Seed', None, 0, 0, 'electricterrain', ()),
    'switch_on: Electric Seed on no terrain':
        ('Electric Seed', None, 0, 0, None, ()),
    'switch_on: Psychic Seed on no terrain':
        ('Psychic Seed', None, 0, 0, None, ()),
    'switch_on: Electric Seed with switch_on=False (activate only)':
        ('Electric Seed', None, 0, 0, 'electricterrain', ()),
    'switch_on: Electric Surge holding Electric Seed':
        (None, 'Electric Seed', 1, 0, 'electricterrain', ((0, 'Electric Surge', 0, 2), (None, 'electricterrain', 0, 0), (0, 'use item', 0, 0), (0, 'use_item', 'Electric Seed', 0), (0, '+1', 'Def', 0))),
    'switch_on: Electric Seed on electricterrain, reversed players order':
        (None, 'Electric Seed', 1, 0, 'electricterrain', ((0, 'use item', 0, 0), (0, 'use_item', 'Electric Seed', 0), (0, '+1', 'Def', 0))),
    'resolve_move: Crafty Shield on target, common-target move':
        (231, ((0, 'use', 'Tackle', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Crafty Shield on user only, common-target move':
        (231, ((0, 'use', 'Tackle', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Crafty Shield off, common-target move':
        (231, ((0, 'use', 'Tackle', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Crafty Shield on target, normal-target move':
        (231, ((0, 'use', 'Tackle', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Psychic Terrain, Quick Attack on grounded target':
        (244, ((0, 'use', 'Quick Attack', 0), (1, '+psychicterrain', 0, 0))),
    'resolve_move: Psychic Terrain, Quick Attack on Flying target':
        (387, ((0, 'use', 'Quick Attack', 0), (1, 'lost', 1.8, 0))),
    'resolve_move: no terrain, Quick Attack on grounded target':
        (231, ((0, 'use', 'Quick Attack', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Psychic Terrain, Tackle (priority 0)':
        (231, ((0, 'use', 'Tackle', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Psychic Terrain, Protect (priority +4, target self)':
        (244, ((0, 'use', 'Protect', 0), (0, 'protect', '', 0))),
    'resolve_move: Psychic Terrain, Quick Guard (priority +3, target allySide)':
        (244, ((0, 'use', 'Quick Guard', 0), (0, 'quickguard', 0, 0))),
    'resolve_move: Psychic Terrain, Roar (priority -6, target normal)':
        (244, ((0, 'use', 'Roar', 0), (1, 'switch', 'Magikarp', 0))),
    'resolve_move: Quick Guard on target, Quick Attack':
        (244, ((0, 'use', 'Quick Attack', 0), (1, '+quickguard', 0, 0))),
    'resolve_move: Quick Guard on user only, Quick Attack':
        (231, ((0, 'use', 'Quick Attack', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Quick Guard on target, Tackle (priority 0)':
        (231, ((0, 'use', 'Tackle', 0), (1, 'lost', 5.3, 0))),
    'resolve_move: Quick Guard on target, Protect (target self)':
        (244, ((0, 'use', 'Protect', 0), (0, 'protect', '', 0))),
    'resolve_move: Quick Guard on target, Roar (priority -6)':
        (244, ((0, 'use', 'Roar', 0), (1, 'switch', 'Magikarp', 0))),
    'resolve_move: order, Psychic Terrain and Quick Guard both on, Quick Attack':
        (244, ((0, 'use', 'Quick Attack', 0), (1, '+psychicterrain', 0, 0))),
    'resolve_move: order, Crafty Shield, Psychic Terrain and Quick Guard all on, common priority move':
        (244, ((0, 'use', 'Quick Attack', 0), (1, '+psychicterrain', 0, 0))),
}
# ---- the end of the block the tool prints ----

_MISSING = object()


def mismatches(place=None):
    """``(name, now, recorded)`` for every scenario of ``place`` whose answer is not the recorded one."""
    for name, answer in SCENARIOS:
        if place is not None and not name.startswith(place + ':'):
            continue
        got = answer()
        if got != ANSWERS.get(name, _MISSING):
            yield name, got, ANSWERS.get(name)


class WhatTheFieldSettles(unittest.TestCase):
    """Every scenario's outcome is the one recorded before the settle-side handlers existed."""

    @quiet
    def check(self, place):
        self.assertEqual(['%s: now %r, recorded %r' % wrong for wrong in mismatches(place)], [])

    def test_add_status(self):
        self.check('add_status')

    def test_end_turn(self):
        self.check('end_turn')

    def test_switch_slot(self):
        self.check('switch_slot')

    def test_switch_hazards(self):
        self.check('switch_hazards')

    def test_env_step(self):
        self.check('env_step')

    def test_switch_on(self):
        self.check('switch_on')

    def test_resolve_move(self):
        self.check('resolve_move')

    def test_every_scenario_is_recorded_under_one_of_the_places(self):
        names = [name for name, _ in SCENARIOS]
        self.assertEqual(set(names), set(ANSWERS))
        self.assertEqual({name.partition(':')[0] for name in names}, set(PLACES))


if __name__ == '__main__':
    unittest.main()
