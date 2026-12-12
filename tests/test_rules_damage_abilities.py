"""Damage and forced switching as recorded before the ability migration."""

import gzip
import json
from pathlib import Path
import unittest

from engine import mon
from tests.test_engine_turn import _freeze
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('damage_abilities.json.gz')
CASES = (
    ('magic-guard-indirect', 'Magic Guard', None, {}),
    ('magic-guard-hit', 'Magic Guard', None, {'user': True}),
    ('magic-guard-hazards', 'Magic Guard', None, {'hazards': True}),
    ('heatproof-fire', 'Heatproof', None, {'attr': 'Fire'}),
    ('heatproof-direct-fire', 'Heatproof', None, {'attr': 'Fire', 'user': True}),
    ('heatproof-other', 'Heatproof', None, {'attr': 'Water'}),
    ('infiltrator', None, 'Infiltrator', {'user': True, 'substitute': 20}),
    ('ordinary-substitute', None, None, {'user': True, 'substitute': 20}),
    ('disguise-busts', 'Disguise', None, {'user': True, 'target_name': 'Mimikyu'}),
    ('disguise-after-substitute', 'Disguise', None, {'user': True, 'target_name': 'Mimikyu', 'substitute': 20}),
    ('disguise-already-busted', 'Disguise', None, {'user': True, 'target_name': 'Mimikyu-Busted'}),
    ('bond-faint', None, 'Battle Bond', {'user': True, 'foe_name': 'Greninja', 'hp': 1}),
    ('bond-no-evolution', None, 'Battle Bond', {'user': True, 'hp': 1}),
    ('moxie-faint', None, 'Moxie', {'user': True, 'hp': 1}),
    ('moxie-after-destiny-bond', None, 'Moxie', {'user': True, 'hp': 1, 'destiny': True}),
    ('beast-faint', None, 'Beast Boost', {'user': True, 'hp': 1}),
    ('soul-heart-direct', None, 'Soul-Heart', {'user': True, 'hp': 1}),
    ('soul-heart-indirect', None, 'Soul-Heart', {'hp': 1}),
    ('soul-heart-after-destiny-bond', None, 'Soul-Heart', {'user': True, 'hp': 1, 'destiny': True}),
    ('illusion-balloon', 'Illusion', None, {'target_name': 'Crobat', 'item': 'Air Balloon'}),
    ('illusion-faint', 'Illusion', None, {'target_name': 'Crobat', 'hp': 1}),
    ('color-change', 'Color Change', None, {'user': True, 'attr': 'Fire'}),
    ('color-change-indirect', 'Color Change', None, {'attr': 'Fire'}),
    ('weak-armor-physical', 'Weak Armor', None, {'user': True, 'category': 'Physical'}),
    ('weak-armor-special', 'Weak Armor', None, {'user': True, 'category': 'Special'}),
    ('gluttony-heal-at-half', 'Gluttony', None, {'fraction': 0.55, 'item': 'Figy Berry'}),
    ('gluttony-stat-at-half', 'Gluttony', None, {'fraction': 0.55, 'item': 'Liechi Berry'}),
    ('without-gluttony-at-half', None, None, {'fraction': 0.55, 'item': 'Figy Berry'}),
    ('emergency-exit', 'Emergency Exit', None, {'fraction': 0.55}),
    ('emergency-exit-berry-prevents', 'Emergency Exit', None, {'fraction': 0.55, 'item': 'Sitrus Berry'}),
    ('emergency-exit-stat-berry-follows', 'Emergency Exit', None, {'fraction': 0.35, 'item': 'Liechi Berry'}),
    ('suction-cups', 'Suction Cups', None, {'force': True}),
    ('suction-cups-fainted', 'Suction Cups', None, {'force': True, 'fainted': True}),
    ('ordinary-force-switch', None, None, {'force': True}),
    ('ordinary-force-switch-fainted', None, None, {'force': True, 'fainted': True}),
)


def record(target_ability, foe_ability, setup):
    env, seats, pkm, foe, log, outlet = _world()
    pkm.ability = pkm.current_ability = target_ability
    foe.ability = foe.current_ability = foe_ability
    pkm.item = setup.get('item')
    pkm.HP = setup.get('hp', int(pkm.maxHP * setup.get('fraction', 1)))
    pkm.alive = not setup.get('fainted')
    pkm.vstatus['substitute'] = setup.get('substitute', 0)
    pkm.vstatus['destinybond'] = int(setup.get('destiny', False))
    pkm.name = setup.get('target_name', pkm.name)
    foe.name = setup.get('foe_name', foe.name)
    if setup.get('force'):
        returned = mon.can_force_switch(log, pkm, env, seats)
    elif setup.get('hazards'):
        env.get_sidecond(pkm)['stealthrock'] = 1
        returned = mon.switch(log, pkm, env, seats, foe=foe)
    else:
        returned = mon.damage(log, pkm, env, seats, val=30, attr=setup.get('attr'),
                              user=foe if setup.get('user') else None, category=setup.get('category'))
    kept = [(one.HP, one.alive, one.name, one.attr, one.stat_lv, one.item, one.used_item, one.to_give_way,
             one.ability_revealed, one.vstatus['substitute'], one.round_dmg) for one in (pkm, foe)]
    return json.loads(json.dumps(_freeze((returned, kept, env.marks, env.rng.draws, outlet, log.events))))


class DamageAbilities(unittest.TestCase):
    def test_matches_the_engine_before_registration(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))
        self.assertEqual(set(reference), {name for name, _, _, _ in CASES})
        for name, target_ability, foe_ability, setup in CASES:
            with self.subTest(scenario=name):
                self.assertEqual(record(target_ability, foe_ability, setup), reference[name])
