"""Characteristics of settle-side held items (stage 5, batch 5e-1), recorded before migration."""

import gzip
import json
from pathlib import Path
import unittest

from data.moves import Moves
from engine import mon
from main.utils import Utils
from tests.test_engine_turn import _freeze
from tests.test_rules_volatiles import _Rng, _world


FIXTURE = Path(__file__).with_name('settle_items.json.gz')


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
    elif 'hp_frac' in spec:
        pkm.HP = max(1, int(pkm.maxHP * spec['hp_frac']))
    if 'alive' in spec:
        pkm.alive = spec['alive']
    if 'endure' in spec:
        pkm.vstatus['endure'] = spec['endure']
    if 'choice_move' in spec:
        pkm.choice_move = spec['choice_move']
    if 'switch_on' in spec:
        pkm.switch_on = spec['switch_on']
    if 'activate' in spec:
        pkm.activate = spec['activate']


def _snap_mon(pkm):
    return {
        'hp': pkm.HP,
        'alive': pkm.alive,
        'item': pkm.item,
        'base_item': pkm.base_item,
        'used_item': pkm.used_item,
        'status': pkm.status,
        'ability': pkm.ability,
        'stat_lv': sorted(pkm.stat_lv.items()),
        'choice_move': pkm.choice_move,
        'vstatus_nonzero': sorted((k, v) for k, v in pkm.vstatus.items() if v),
        'to_give_way': pkm.to_give_way,
    }


def _run_case(kind, spec):
    env, seats, user, target, log, outlet = _world()
    env.rng = _Rng(spec.get('seed', 1))
    _setup_mon(user, spec.get('user', {}))
    _setup_mon(target, spec.get('target', {}))
    result = None

    if kind == 'add_status':
        result = mon.add_status(log, user, env, seats, spec['status'])
    elif kind == 'add_vstate':
        result = mon.add_vstate(log, user, env, seats, spec['vstatus'])
    elif kind == 'heal':
        result = mon.heal(log, user, env, seats, val=spec.get('val', 0), perc=spec.get('perc', 0))
    elif kind == 'boost':
        mon.boost(log, user, env, seats, spec['stat'], spec['delta'], src=target if spec.get('from_foe') else None)
    elif kind == 'damage':
        result = mon.damage(log, user, env, seats, val=spec.get('val', 0), perc=spec.get('perc', False),
                            user=target, category=spec.get('category'))
    elif kind == 'end_turn':
        mon.end_turn(log, user, env, seats, target)
    elif kind == 'to_faint':
        result = mon.to_faint(log, user, env, seats)
    elif kind == 'switch_on':
        Utils(log).switch_on(seats, env)
    elif kind == 'resolve_move':
        user.turn = True
        Utils(log).resolve_move(user, target, Moves[spec['move']], env, seats, last=False)
    elif kind == 'move_after_hit':
        sw = Utils(log).move_after_hit(user, target, Moves[spec['move']], env, seats, False, None)
        result = None if sw is None else (type(sw).__name__, sw.seat)
    elif kind == 'effect_move':
        Utils(log).effect_move(user, target, Moves[spec['move']], env, seats, last=False)
    else:
        raise ValueError('unknown kind %r' % (kind,))

    return json.loads(json.dumps({
        'result': _freeze(result),
        'user': _snap_mon(user),
        'target': _snap_mon(target),
        'events': _freeze(log.events),
        'draws': _freeze(env.rng.draws),
    }))


CASES = (
    # after_status: Lum Berry
    ('lum-berry-cures-status', 'add_status', {'user': {'item': 'Lum Berry'}, 'status': 'brn'}),
    ('no-lum-berry-keeps-status', 'add_status', {'user': {'item': 'Leftovers'}, 'status': 'brn'}),
    # after_volatile: Mental Herb
    ('mental-herb-cures-taunt', 'add_vstate', {'user': {'item': 'Mental Herb'}, 'vstatus': 'taunt'}),
    ('mental-herb-ignores-confusion', 'add_vstate', {'user': {'item': 'Mental Herb'}, 'vstatus': 'confusion'}),
    ('no-mental-herb-keeps-taunt', 'add_vstate', {'user': {'item': 'Leftovers'}, 'vstatus': 'taunt'}),
    # heal: Big Root
    ('big-root-boosts-heal', 'heal', {'user': {'item': 'Big Root', 'hp': 100}, 'val': 50}),
    ('normal-heal-no-big-root', 'heal', {'user': {'item': 'Leftovers', 'hp': 100}, 'val': 50}),
    # before_stat_drop: White Herb
    ('white-herb-blocks-drop', 'boost', {'user': {'item': 'White Herb'}, 'stat': 'atk', 'delta': -1}),
    ('white-herb-ignores-raise', 'boost', {'user': {'item': 'White Herb'}, 'stat': 'atk', 'delta': 1}),
    ('no-white-herb-takes-drop', 'boost', {'user': {'item': 'Leftovers'}, 'stat': 'atk', 'delta': -1}),
    # after_damage: Air Balloon (pending issue 175: normal string does not pop)
    ('air-balloon-damage-issue175', 'damage', {'user': {'item': 'Air Balloon'}, 'val': 20}),
    # recovery_berry: Sitrus Berry + 5 HP berries (normal & Gluttony)
    ('sitrus-triggers-at-half', 'damage', {'user': {'item': 'Sitrus Berry'}, 'val': 122}),
    ('sitrus-waits-above-half', 'damage', {'user': {'item': 'Sitrus Berry'}, 'val': 50}),
    ('figy-at-quarter', 'damage', {'user': {'item': 'Figy Berry'}, 'val': 190}),
    ('wiki-at-quarter', 'damage', {'user': {'item': 'Wiki Berry'}, 'val': 190}),
    ('mago-at-quarter', 'damage', {'user': {'item': 'Mago Berry'}, 'val': 190}),
    ('aguav-at-quarter', 'damage', {'user': {'item': 'Aguav Berry'}, 'val': 190}),
    ('iapapa-at-quarter', 'damage', {'user': {'item': 'Iapapa Berry'}, 'val': 190}),
    ('figy-gluttony-at-half', 'damage', {'user': {'item': 'Figy Berry', 'ability': 'Gluttony'}, 'val': 130}),
    ('figy-no-gluttony-at-half', 'damage', {'user': {'item': 'Figy Berry'}, 'val': 130}),
    # Emergency Exit order: recovery berry before Emergency Exit, stat berry after
    ('sitrus-saves-emergency-exit', 'damage', {'user': {'item': 'Sitrus Berry', 'ability': 'Emergency Exit'}, 'val': 125}),
    ('liechi-after-emergency-exit', 'damage', {'user': {'item': 'Liechi Berry', 'ability': 'Emergency Exit'}, 'val': 190}),
    # stat_berry: 5 stat berries (normal & Gluttony)
    ('liechi-at-quarter', 'damage', {'user': {'item': 'Liechi Berry'}, 'val': 190}),
    ('ganlon-at-quarter', 'damage', {'user': {'item': 'Ganlon Berry'}, 'val': 190}),
    ('salac-at-quarter', 'damage', {'user': {'item': 'Salac Berry'}, 'val': 190}),
    ('petaya-at-quarter', 'damage', {'user': {'item': 'Petaya Berry'}, 'val': 190}),
    ('apicot-at-quarter', 'damage', {'user': {'item': 'Apicot Berry'}, 'val': 190}),
    ('liechi-gluttony-at-half', 'damage', {'user': {'item': 'Liechi Berry', 'ability': 'Gluttony'}, 'val': 130}),
    ('liechi-no-gluttony-at-half', 'damage', {'user': {'item': 'Liechi Berry'}, 'val': 130}),
    # end_turn: Leftovers, Black Sludge, Toxic Orb, Flame Orb
    ('leftovers-heals-hurt', 'end_turn', {'user': {'item': 'Leftovers', 'hp': 150}}),
    ('leftovers-skips-full', 'end_turn', {'user': {'item': 'Leftovers'}}),
    ('black-sludge-poison', 'end_turn', {'user': {'item': 'Black Sludge', 'attr': ['Poison'], 'hp': 150}}),
    ('black-sludge-non-poison', 'end_turn', {'user': {'item': 'Black Sludge', 'attr': ['Water']}}),
    ('toxic-orb-healthy', 'end_turn', {'user': {'item': 'Toxic Orb'}}),
    ('toxic-orb-already-statused', 'end_turn', {'user': {'item': 'Toxic Orb', 'status': 'par'}}),
    ('flame-orb-healthy', 'end_turn', {'user': {'item': 'Flame Orb'}}),
    ('flame-orb-already-statused', 'end_turn', {'user': {'item': 'Flame Orb', 'status': 'par'}}),
    # before_faint: Focus Sash
    ('focus-sash-full-hp', 'to_faint', {'user': {'item': 'Focus Sash'}}),
    ('focus-sash-damaged-hp', 'to_faint', {'user': {'item': 'Focus Sash', 'hp': 100}}),
    ('focus-sash-damaged-with-endure', 'to_faint', {'user': {'item': 'Focus Sash', 'hp': 100, 'endure': 1}}),
    # switch_in: Air Balloon (pending issue 175: normal string does not announce)
    ('air-balloon-switch-in-issue175', 'switch_on', {'user': {'item': 'Air Balloon', 'switch_on': True, 'activate': False},
                                                     'target': {'switch_on': False, 'activate': False}}),
    # before_move: Choice Band / Choice Scarf / Choice Specs lock
    ('choice-band-locks', 'resolve_move', {'user': {'item': 'Choice Band'}, 'move': 'tackle'}),
    ('choice-scarf-locks', 'resolve_move', {'user': {'item': 'Choice Scarf'}, 'move': 'tackle'}),
    ('choice-specs-locks', 'resolve_move', {'user': {'item': 'Choice Specs'}, 'move': 'tackle'}),
    ('choice-band-keeps-existing-lock', 'resolve_move', {'user': {'item': 'Choice Band', 'choice_move': 'Splash'},
                                                         'move': 'tackle'}),
    ('non-choice-no-lock', 'resolve_move', {'user': {'item': 'Leftovers'}, 'move': 'tackle'}),
    # after_hit_switch: Eject Button, Red Card (including U-turn interaction when dead / blocked)
    ('eject-button-alive', 'move_after_hit', {'target': {'item': 'Eject Button'}, 'move': 'tackle'}),
    ('eject-button-fainted-skips-uturn', 'move_after_hit', {'target': {'item': 'Eject Button', 'alive': False},
                                                            'move': 'uturn'}),
    ('red-card-forces-switch', 'move_after_hit', {'target': {'item': 'Red Card'}, 'move': 'tackle'}),
    ('red-card-suction-cups-skips-uturn', 'move_after_hit', {'user': {'ability': 'Suction Cups'},
                                                             'target': {'item': 'Red Card'}, 'move': 'uturn'}),
    ('uturn-without-switch-item', 'move_after_hit', {'target': {'item': 'Leftovers'}, 'move': 'uturn'}),
    # contact_item: Rocky Helmet
    ('rocky-helmet-contact', 'effect_move', {'target': {'item': 'Rocky Helmet'}, 'move': 'tackle'}),
    ('rocky-helmet-non-contact', 'effect_move', {'target': {'item': 'Rocky Helmet'}, 'move': 'surf'}),
    # after_move_damage: Life Orb
    ('life-orb-recoil', 'effect_move', {'user': {'item': 'Life Orb'}, 'move': 'tackle'}),
    ('no-life-orb-no-recoil', 'effect_move', {'user': {'item': 'Leftovers'}, 'move': 'tackle'}),
    # after_move_heal: Shell Bell
    ('shell-bell-heals', 'effect_move', {'user': {'item': 'Shell Bell', 'hp': 150}, 'move': 'tackle'}),
    ('no-shell-bell-no-heal', 'effect_move', {'user': {'item': 'Leftovers', 'hp': 150}, 'move': 'tackle'}),
)


def record_all():
    return {name: _run_case(kind, spec) for name, kind, spec in CASES}


class SettleItemCharacteristics(unittest.TestCase):
    def test_matches_recorded_settle_item_behavior(self):
        with gzip.open(FIXTURE, 'rt', encoding='utf-8') as handle:
            expected = json.load(handle)
        self.assertEqual(set(expected), {name for name, _, _ in CASES})
        for name, kind, spec in CASES:
            with self.subTest(case=name):
                self.assertEqual(_run_case(kind, spec), expected[name])

    def test_air_balloon_identity_contract(self):
        """Air Balloon handlers trigger only on the interned module constant (pending issue 175)."""
        from engine.rules import item_settle
        env, seats, user, target, log, _ = _world()
        user.base_item = user.item = item_settle.AIR_BALLOON
        user.switch_on, user.activate = True, False
        target.switch_on, target.activate = False, False
        Utils(log).switch_on(seats, env)
        self.assertIn((0, 'balloon', 0, 0), log.events)
        mon.damage(log, user, env, seats, val=20, user=target)
        self.assertIsNone(user.item)
        self.assertIn((0, '-balloon', 0, 0), log.events)


if __name__ == '__main__':
    unittest.main()
