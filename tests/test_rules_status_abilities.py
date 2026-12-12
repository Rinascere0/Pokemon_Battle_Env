"""Characterize ability effects around status, stat changes, healing and replacement."""

import gzip
import json
from pathlib import Path
import unittest

from data import dex
from engine import mon
from tests.test_engine_turn import _freeze
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('status_abilities.json.gz')
CASES = (
    ('flower-veil-status', 'Flower Veil', 'status', {'key': 'slp', 'attr': 'Grass'}),
    ('flower-veil-terrain-first', 'Flower Veil', 'status', {'key': 'slp', 'attr': 'Grass', 'terrain': 'electricterrain'}),
    ('sun-blocks-status', 'Leaf Guard', 'status', {'key': 'psn', 'weather': 'sunnyday'}),
    ('rain-does-not-block', 'Leaf Guard', 'status', {'key': 'psn', 'weather': 'RainDance'}),
    ('insomnia-before-uproar', 'Insomnia', 'status', {'key': 'slp', 'uproar': True}),
    ('vital-spirit', 'Vital Spirit', 'status', {'key': 'slp'}),
    ('sweet-veil', 'Sweet Veil', 'status', {'key': 'slp'}),
    ('water-bubble-before-fire-type', 'Water Bubble', 'status', {'key': 'brn', 'attr': 'Fire'}),
    ('water-veil', 'Water Veil', 'status', {'key': 'brn'}),
    ('immunity-before-poison-type', 'Immunity', 'status', {'key': 'tox', 'attr': 'Poison'}),
    ('magma-armor', 'Magma Armor', 'status', {'key': 'frz'}),
    ('limber', 'Limber', 'status', {'key': 'par'}),
    ('synchronize-before-lum', 'Synchronize', 'status', {'key': 'brn', 'src': True, 'item': 'Lum Berry'}),
    ('synchronize-self', 'Synchronize', 'status', {'key': 'brn', 'self': True}),
    ('synchronize-already-statused', 'Synchronize', 'status', {'key': 'brn', 'src': True, 'existing': 'psn'}),
    ('substitute-before-ability', 'Magma Armor', 'status', {'key': 'frz', 'src': True, 'substitute': True}),
    ('oblivious-taunt', 'Oblivious', 'volatile', {'key': 'taunt'}),
    ('oblivious-attract', 'Oblivious', 'volatile', {'key': 'attract'}),
    ('own-tempo', 'Own Tempo', 'volatile', {'key': 'confusion'}),
    ('ooze', None, 'heal', {'foe': 'Liquid Ooze', 'src': True, 'amount': 30}),
    ('ooze-recovery-at-full', None, 'heal', {'foe': 'Liquid Ooze', 'src': True, 'amount': 30, 'full': True}),
    ('plain-recovery', None, 'heal', {'amount': 30}),
    ('contrary', 'Contrary', 'boost', {'amount': -2}),
    ('contrary-then-white-herb', 'Contrary', 'boost', {'amount': 2, 'item': 'White Herb'}),
    ('simple', 'Simple', 'boost', {'amount': 2}),
    ('simple-down', 'Simple', 'boost', {'amount': -2}),
    ('flower-veil-drop', 'Flower Veil', 'boost', {'amount': -1, 'attr': 'Grass'}),
    ('white-smoke', 'White Smoke', 'boost', {'amount': -1, 'src': True}),
    ('full-metal-body', 'Full Metal Body', 'boost', {'amount': -1, 'src': True}),
    ('clear-body', 'Clear Body', 'boost', {'amount': -1, 'src': True}),
    ('clear-body-own-drop', 'Clear Body', 'boost', {'amount': -1}),
    ('white-herb-before-clear-body', 'Clear Body', 'boost', {'amount': -1, 'src': True, 'item': 'White Herb'}),
    ('mirror-armor', 'Mirror Armor', 'boost', {'amount': -1, 'src': True}),
    ('keen-eye', 'Keen Eye', 'boost', {'amount': -1, 'src': True, 'stat': 'accuracy'}),
    ('hyper-cutter', 'Hyper Cutter', 'boost', {'amount': -1, 'src': True}),
    ('big-pecks-attack', 'Big Pecks', 'boost', {'amount': -1}),
    ('big-pecks-defense', 'Big Pecks', 'boost', {'amount': -1, 'stat': 'def'}),
    ('competitive', 'Competitive', 'boost', {'amount': -2, 'src': True}),
    ('defiant', 'Defiant', 'boost', {'amount': -2, 'src': True}),
    ('defiant-own-drop', 'Defiant', 'boost', {'amount': -2}),
    ('defiant-capped-drop', 'Defiant', 'boost', {'amount': -1, 'src': True, 'stage': -6}),
    ('using-item', 'Unburden', 'item', {'key': 'Sitrus Berry'}),
    ('losing-item', 'Unburden', 'lose', {'key': 'Sitrus Berry'}),
    ('replacing-item', 'Unburden', 'lose', {'key': 'Sitrus Berry', 'new': 'Life Orb'}),
    ('protected-item', 'Unburden', 'lose', {'key': 'Charizardite X'}),
    ('remove-air-lock', 'Air Lock', 'ability', {'new': None, 'air_lock': 1}),
    ('remove-cloud-nine', 'Cloud Nine', 'ability', {'new': None, 'air_lock': 1}),
    ('gain-air-lock', 'Pressure', 'ability', {'new': 'Air Lock'}),
    ('gain-cloud-nine', 'Pressure', 'ability', {'new': 'Cloud Nine'}),
    ('replace-air-lock-with-cloud-nine', 'Air Lock', 'ability', {'new': 'Cloud Nine', 'air_lock': 1}),
)


def record(ability, operation, setup):
    env, seats, pkm, foe, log, outlet = _world()
    pkm.current_ability = pkm.ability = ability
    foe.ability = setup.get('foe')
    pkm.base_item = pkm.item = setup.get('item')
    pkm.status = setup.get('existing')
    pkm.HP = pkm.maxHP if setup.get('full') else pkm.maxHP - 50
    src = pkm if setup.get('self') else foe if setup.get('src') else None
    if setup.get('attr'):
        pkm.attr = [setup['attr']]
    if setup.get('terrain'):
        env.terrain = setup['terrain']
    if setup.get('weather'):
        env.real_weather = env.weather = setup['weather']
    if setup.get('air_lock'):
        env.real_weather = 'sunnyday'
        env.set_air_lock(setup['air_lock'])
    if setup.get('substitute'):
        pkm.vstatus['substitute'] = 20
    if setup.get('uproar'):
        foe.vstatus['uproar'] = 1

    if operation == 'status':
        result = mon.add_status(log, pkm, env, seats, setup['key'], src)
    elif operation == 'volatile':
        result = mon.add_vstate(log, pkm, env, seats, setup['key'], user=foe)
    elif operation == 'heal':
        result = mon.heal(log, pkm, env, seats, val=setup['amount'], target=src, move=True)
    elif operation == 'boost':
        stat = setup.get('stat', 'atk')
        pkm.stat_lv[stat] = setup.get('stage', 0)
        result = mon.boost(log, pkm, env, seats, stat, setup['amount'], src=src)
    elif operation == 'ability':
        result = mon.set_ability(log, pkm, env, seats, move=setup.get('move'), sub=setup['new'])
    else:
        pkm.item = pkm.base_item = setup['key']
        result = (mon.use_item(log, pkm, env, seats) if operation == 'item'
                  else mon.lose_item(log, pkm, env, seats, sub=setup.get('new')))
    kept = [(one.ability, one.current_ability, one.status, one.status_turn, one.HP, one.stat_lv,
             one.vstatus, one.item, one.base_item, one.used_item, one.unburden) for one in (pkm, foe)]
    return json.loads(json.dumps(_freeze((result, kept, env.air_lock, env.weather, env.rng.draws, outlet, log.events))))


def replacement_cases():
    names = tuple(dex.name_of('ability', key) for key in dex.rows('ability'))
    for move in ('Simple Beam', 'Worry Seed', 'Skill Swap', 'Gastro Acid', 'Entrainment'):
        for name in names:
            for old, new in ((name, 'Pressure'), ('Pressure', name)):
                yield f'{move}: {old} to {new}', old, 'ability', {'move': move, 'new': new}


class StatusAbilities(unittest.TestCase):
    def test_matches_the_engine_before_registration(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))
        for name, ability, operation, setup in CASES:
            with self.subTest(scenario=name):
                self.assertEqual(record(ability, operation, setup), reference['effects'][name])

    def test_every_replacement_policy_matches_the_old_engine(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))['blocked']
        found = {name for name, ability, operation, setup in replacement_cases()
                 if record(ability, operation, setup)[0] is False}
        self.assertEqual(found, set(reference))
