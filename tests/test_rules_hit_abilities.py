"""Hit and critical-hit ability behavior before registration."""

import gzip
import json
from pathlib import Path
import unittest

from data.moves import Moves
from main.utils import Utils
from tests.test_engine_turn import Steady, _freeze
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('hit_abilities.json.gz')
CASES = (
    ('skill-link', 'Skill Link', None, 'furyswipes', {'roll': 0.2}),
    ('normal-hit-count', None, None, 'furyswipes', {'roll': 0.2}),
    ('mummy', None, 'Mummy', 'tackle', {}),
    ('mummy-with-helmet', 'Rock Head', 'Mummy', 'doubleedge', {'item': 'Rocky Helmet'}),
    ('barbs-and-helmet', None, 'Iron Barbs', 'tackle', {'item': 'Rocky Helmet'}),
    ('rough-skin', None, 'Rough Skin', 'tackle', {}),
    ('aftermath-and-helmet', None, 'Aftermath', 'tackle', {'item': 'Rocky Helmet', 'hp': 1}),
    ('aftermath-alive', None, 'Aftermath', 'tackle', {}),
    ('gooey', None, 'Gooey', 'tackle', {}),
    ('cute-charm-hit', None, 'Cute Charm', 'tackle', {'roll': 0.2}),
    ('cute-charm-miss', None, 'Cute Charm', 'tackle', {'roll': 0.4}),
    ('poison-point', None, 'Poison Point', 'tackle', {'roll': 0.2}),
    ('flame-body', None, 'Flame Body', 'tackle', {'roll': 0.2}),
    ('static-contact', None, 'Static', 'tackle', {'roll': 0.2}),
    ('static-no-contact', None, 'Static', 'flamewheel', {'roll': 0.2, 'no_contact': True}),
    ('effect-spore-poison', None, 'Effect Spore', 'tackle', {'roll': 0.05}),
    ('effect-spore-paralysis', None, 'Effect Spore', 'tackle', {'roll': 0.15}),
    ('effect-spore-sleep', None, 'Effect Spore', 'tackle', {'roll': 0.25}),
    ('effect-spore-miss', None, 'Effect Spore', 'tackle', {'roll': 0.35}),
    ('poison-touch-on-target', None, 'Poison Touch', 'tackle', {'roll': 0.20}),
    ('poison-touch-on-user', 'Poison Touch', None, 'tackle', {'roll': 0.20}),
    ('magician', 'Magician', None, 'tackle', {'item': 'Sitrus Berry'}),
    ('pickpocket', 'Pickpocket', None, 'tackle', {'item': 'Sitrus Berry'}),
    ('magician-with-item', 'Magician', None, 'tackle', {'item': 'Sitrus Berry', 'user_item': 'Leftovers'}),
    ('sheer-force', 'Sheer Force', None, 'flamewheel', {'roll': 0.05}),
    ('shield-dust', None, 'Shield Dust', 'flamewheel', {'roll': 0.05}),
    ('serene-grace', 'Serene Grace', None, 'flamewheel', {'roll': 0.15}),
    ('without-serene-grace', None, None, 'flamewheel', {'roll': 0.15}),
    ('stench', 'Stench', None, 'flamewheel', {'roll': 0.05}),
    ('stench-with-flinch-effect', 'Stench', None, 'bite', {'roll': 0.05}),
    ('rock-head', 'Rock Head', None, 'doubleedge', {}),
    ('recoil', None, None, 'doubleedge', {}),
    ('shell-armor', None, 'Shell Armor', 'slash', {'roll': 0.05}),
    ('battle-armor', None, 'Battle Armor', 'slash', {'roll': 0.05}),
    ('ordinary-critical', None, None, 'slash', {'roll': 0.05}),
)


class RecordedRolls(Steady):
    def __init__(self, point):
        super().__init__(point)
        self.calls = []

    def uniform(self, a, b):
        result = super().uniform(a, b)
        self.calls.append(('uniform', a, b, result))
        return result

    def randint(self, a, b):
        value = super().randint(a, b)
        self.calls.append(('randint', a, b, value))
        return value

    def choice(self, seq):
        value = super().choice(seq)
        self.calls.append(('choice', len(seq), value))
        return value

    def choices(self, population, weights):
        result = super().choices(population, weights)
        self.calls.append(('choices', list(weights), population.index(result[0])))
        return result


def record(ability, foe_ability, move_key, setup):
    env, seats, user, target, log, outlet = _world()
    user.ability = user.current_ability = ability
    target.ability = target.current_ability = foe_ability
    user.item = user.base_item = setup.get('user_item')
    target.item = target.base_item = setup.get('item')
    target.HP = setup.get('hp', target.maxHP)
    env.rng = RecordedRolls(setup.get('roll', 0.9))
    move = Moves[move_key]
    if setup.get('no_contact'):
        move = dict(move, flags={key: value for key, value in move['flags'].items() if key != 'contact'})
    Utils(log).effect_move(user, target, move, env, seats, last=False)
    kept = [(mon.HP, mon.alive, mon.ability, mon.current_ability, mon.status, mon.stat_lv, mon.vstatus,
             mon.item, mon.base_item, mon.used_item) for mon in (user, target)]
    return json.loads(json.dumps(_freeze((kept, env.rng.calls, outlet, log.events))))


class HitAbilities(unittest.TestCase):
    def test_matches_the_engine_before_registration(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))
        self.assertEqual(set(reference), {name for name, _, _, _, _ in CASES})
        for name, ability, target_ability, move, setup in CASES:
            with self.subTest(scenario=name):
                self.assertEqual(record(ability, target_ability, move, setup), reference[name])
