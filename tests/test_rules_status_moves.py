"""Characteristics of status moves (stage 5, batch 5f), recorded before migration."""

import gzip
import json
from pathlib import Path
import unittest

from data.moves import Moves
from main.utils import Utils
from tests.test_engine_turn import _freeze
from tests.test_rules_volatiles import _Rng, _world


FIXTURE = Path(__file__).with_name('status_moves.json.gz')


def _setup_mon(pkm, spec):
    if 'ability' in spec:
        pkm.ability = pkm.current_ability = spec['ability']
    if 'item' in spec:
        pkm.base_item = pkm.item = spec['item']
    if 'attr' in spec:
        pkm.attr = list(spec['attr'])
    if 'status' in spec:
        pkm.status = spec['status']
    if 'hp' in spec:
        pkm.HP = spec['hp']
    if 'stat_lv' in spec:
        for k, v in spec['stat_lv'].items():
            pkm.stat_lv[k] = v
    if 'vstatus' in spec:
        for k, v in spec['vstatus'].items():
            pkm.vstatus[k] = v
    if 'spe' in spec:
        pkm.stats['spe'] = spec['spe']
    if 'atk' in spec:
        pkm.Atk = spec['atk']


def _snap_mon(pkm):
    return {
        'hp': pkm.HP,
        'alive': pkm.alive,
        'attr': list(pkm.attr),
        'ability': pkm.ability,
        'current_ability': pkm.current_ability,
        'item': pkm.item,
        'base_item': pkm.base_item,
        'status': pkm.status,
        'spe_stat': pkm.stats['spe'],
        'stat_lv': sorted(pkm.stat_lv.items()),
        'vstatus_nonzero': sorted((k, v) for k, v in pkm.vstatus.items() if v),
    }


def _run_case(kind, spec):
    env, seats, user, target, log, _ = _world()
    env.rng = _Rng(spec.get('seed', 1))
    _setup_mon(user, spec.get('user', {}))
    _setup_mon(target, spec.get('target', {}))
    if 'team0_status' in spec:
        for m in seats[0].pkms:
            m.status = spec['team0_status']
    if 'weather' in spec:
        env.real_weather = env.weather = spec['weather']
        env.weather_turn = 5
    if 'side_cond' in spec:
        for side, cond in spec['side_cond']:
            env.side_condition[side][cond] = 1
    if 'slot_cond' in spec:
        for side, cond, val in spec['slot_cond']:
            env.slot_condition[side][cond] = val

    move = dict(Moves[spec['move']])
    if spec.get('z_move'):
        move['is_z_move'] = True
    result = None

    if kind == 'resolve':
        user.turn = True
        sw = Utils(log).resolve_move(user, target, move, env, seats, last=False)
        result = None if sw is None else (type(sw).__name__, sw.seat)
    elif kind == 'effect':
        eff_target = user if move['target'] in ('self', 'allySide') else target
        sw = Utils(log).effect_move(user, eff_target, move, env, seats, last=False)
        result = None if sw is None else (type(sw).__name__, sw.seat)
    else:
        raise ValueError('unknown kind %r' % (kind,))

    return json.loads(json.dumps({
        'result': _freeze(result),
        'user': _snap_mon(user),
        'target': _snap_mon(target),
        'team0_statuses': [m.status for m in seats[0].pkms],
        'weather': env.weather,
        'terrain': env.terrain,
        'pseudo': sorted((k, v) for k, v in env.pseudo_weather.items() if v),
        'side0': sorted((k, v) for k, v in env.side_condition[0].items() if v),
        'side1': sorted((k, v) for k, v in env.side_condition[1].items() if v),
        'slot0': sorted((k, _freeze(v)) for k, v in env.slot_condition[0].items() if v),
        'events': _freeze(log.events),
    }))


CASES = (
    # Generic Z-status effects (resolve_move)
    ('z-effect-crit2', 'resolve', {'move': 'tailwind', 'z_move': True}),
    ('z-effect-clearnegativeboost', 'resolve', {'user': {'stat_lv': {'atk': -2, 'def': 1}},
                                                'move': 'agility', 'z_move': True}),
    ('z-effect-heal', 'resolve', {'user': {'hp': 50}, 'move': 'aromatherapy', 'z_move': True}),
    ('z-effect-healreplacement', 'resolve', {'move': 'partingshot', 'z_move': True}),
    ('z-effect-redirect', 'resolve', {'move': 'destinybond', 'z_move': True}),
    ('z-effect-curse-ghost', 'resolve', {'user': {'attr': ['Ghost'], 'hp': 50}, 'move': 'curse', 'z_move': True}),
    ('z-effect-curse-normal', 'resolve', {'user': {'attr': ['Normal']}, 'move': 'curse', 'z_move': True}),
    ('z-effect-boost', 'resolve', {'move': 'splash', 'z_move': True}),
    # Generic status-move fields (effect_move)
    ('field-boosts-self', 'effect', {'move': 'swordsdance'}),
    ('field-boosts-target', 'effect', {'move': 'growl'}),
    ('field-status-ok', 'effect', {'move': 'willowisp'}),
    ('field-status-fail-fire', 'effect', {'target': {'attr': ['Fire']}, 'move': 'willowisp'}),
    ('field-volatile-ok', 'effect', {'move': 'taunt'}),
    ('field-volatile-fail-dup', 'effect', {'target': {'vstatus': {'taunt': 2}}, 'move': 'taunt'}),
    ('field-weather', 'effect', {'move': 'raindance'}),
    ('field-pseudo-weather', 'effect', {'move': 'trickroom'}),
    ('field-terrain', 'effect', {'move': 'electricterrain'}),
    ('field-side-condition-ok', 'effect', {'move': 'stealthrock'}),
    ('field-side-condition-fail-dup', 'effect', {'side_cond': [(1, 'stealthrock')], 'move': 'stealthrock'}),
    ('field-slot-condition-ok', 'effect', {'move': 'wish'}),
    ('field-slot-condition-fail-dup', 'effect', {'slot_cond': [(0, 'wish', {'turn': 2, 'val': 100})], 'move': 'wish'}),
    ('field-generic-heal-hurt', 'effect', {'user': {'hp': 100}, 'move': 'recover'}),
    ('field-generic-heal-full', 'effect', {'move': 'recover'}),
    # Named status moves (33 moves in effect_move)
    ('belly-drum-ok', 'effect', {'move': 'bellydrum'}),
    ('belly-drum-max-atk', 'effect', {'user': {'stat_lv': {'atk': 6}}, 'move': 'bellydrum'}),
    ('belly-drum-low-hp', 'effect', {'user': {'hp': 100}, 'move': 'bellydrum'}),
    ('topsy-turvy', 'effect', {'target': {'stat_lv': {'atk': 2, 'def': -1}}, 'move': 'topsyturvy'}),
    ('psych-up', 'effect', {'target': {'stat_lv': {'atk': 3, 'spe': -2}}, 'move': 'psychup'}),
    ('defog', 'effect', {'side_cond': [(0, 'stealthrock'), (1, 'spikes'), (1, 'reflect')], 'move': 'defog'}),
    ('trick-swap', 'effect', {'user': {'item': 'Choice Scarf'}, 'target': {'item': 'Leftovers'}, 'move': 'trick'}),
    ('trick-unremovable', 'effect', {'user': {'item': 'Abomasite'}, 'target': {'item': 'Leftovers'}, 'move': 'trick'}),
    ('heart-swap', 'effect', {'user': {'stat_lv': {'atk': 2}}, 'target': {'stat_lv': {'spa': 3}}, 'move': 'heartswap'}),
    ('power-swap', 'effect', {'user': {'stat_lv': {'atk': 2, 'def': 1}},
                              'target': {'stat_lv': {'atk': -1, 'spa': 3, 'def': -2}}, 'move': 'powerswap'}),
    ('guard-swap', 'effect', {'user': {'stat_lv': {'def': 2, 'atk': 1}},
                              'target': {'stat_lv': {'def': -1, 'spd': 3, 'atk': -2}}, 'move': 'guardswap'}),
    ('speed-swap', 'effect', {'user': {'spe': 120}, 'target': {'spe': 250}, 'move': 'speedswap'}),
    ('conversion', 'effect', {'move': 'conversion'}),
    ('pain-split', 'effect', {'user': {'hp': 40}, 'target': {'hp': 200}, 'move': 'painsplit'}),
    ('haze', 'effect', {'user': {'stat_lv': {'atk': 2}}, 'target': {'stat_lv': {'def': -2}}, 'move': 'haze'}),
    ('curse-ghost', 'effect', {'user': {'attr': ['Ghost']}, 'move': 'curse'}),
    ('curse-non-ghost', 'effect', {'user': {'attr': ['Water']}, 'move': 'curse'}),
    ('heal-bell', 'effect', {'team0_status': 'par', 'move': 'healbell'}),
    ('aromatherapy', 'effect', {'team0_status': 'brn', 'move': 'aromatherapy'}),
    ('moonlight-sun', 'effect', {'user': {'hp': 50}, 'weather': 'sunnyday', 'move': 'moonlight'}),
    ('moonlight-rain', 'effect', {'user': {'hp': 50}, 'weather': 'RainDance', 'move': 'moonlight'}),
    ('moonlight-clear', 'effect', {'user': {'hp': 50}, 'move': 'moonlight'}),
    ('synthesis-sun', 'effect', {'user': {'hp': 50}, 'weather': 'sunnyday', 'move': 'synthesis'}),
    ('synthesis-clear', 'effect', {'user': {'hp': 50}, 'move': 'synthesis'}),
    ('shore-up-sand', 'effect', {'user': {'hp': 50}, 'weather': 'Sandstorm', 'move': 'shoreup'}),
    ('shore-up-clear', 'effect', {'user': {'hp': 50}, 'move': 'shoreup'}),
    ('roost-hurt', 'effect', {'user': {'hp': 100}, 'move': 'roost'}),
    ('roost-full', 'effect', {'move': 'roost'}),
    ('rest-hurt', 'effect', {'user': {'hp': 100}, 'move': 'rest'}),
    ('rest-full', 'effect', {'move': 'rest'}),
    ('strength-sap', 'effect', {'user': {'hp': 100}, 'target': {'atk': 120}, 'move': 'strengthsap'}),
    ('soak', 'effect', {'target': {'attr': ['Fire']}, 'move': 'soak'}),
    ('forests-curse', 'effect', {'target': {'attr': ['Fire']}, 'move': 'forestscurse'}),
    ('trick-or-treat', 'effect', {'target': {'attr': ['Fire']}, 'move': 'trickortreat'}),
    ('roar-ok', 'effect', {'move': 'roar'}),
    ('roar-suction-cups', 'effect', {'target': {'ability': 'Suction Cups'}, 'move': 'roar'}),
    ('whirlwind-ok', 'effect', {'move': 'whirlwind'}),
    ('skill-swap-ok', 'effect', {'user': {'ability': 'Intimidate'}, 'target': {'ability': 'Pressure'},
                                 'move': 'skillswap'}),
    ('skill-swap-blocked', 'effect', {'user': {'ability': 'Multitype'}, 'target': {'ability': 'Pressure'},
                                      'move': 'skillswap'}),
    ('simple-beam', 'effect', {'target': {'ability': 'Pressure'}, 'move': 'simplebeam'}),
    ('worry-seed', 'effect', {'target': {'ability': 'Pressure'}, 'move': 'worryseed'}),
    ('gastro-acid', 'effect', {'target': {'ability': 'Pressure'}, 'move': 'gastroacid'}),
    ('mean-look', 'effect', {'move': 'meanlook'}),
    ('spider-web', 'effect', {'move': 'spiderweb'}),
    ('block', 'effect', {'move': 'block'}),
)


def record_all():
    return {name: _run_case(kind, spec) for name, kind, spec in CASES}


class StatusMoveCharacteristics(unittest.TestCase):
    def test_matches_recorded_status_move_behavior(self):
        with gzip.open(FIXTURE, 'rt', encoding='utf-8') as handle:
            expected = json.load(handle)
        self.assertEqual(set(expected), {name for name, _, _ in CASES})
        for name, kind, spec in CASES:
            with self.subTest(case=name):
                self.assertEqual(_run_case(kind, spec), expected[name])


if __name__ == '__main__':
    unittest.main()
