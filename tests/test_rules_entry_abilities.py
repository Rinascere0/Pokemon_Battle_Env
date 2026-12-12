"""Entry ability events and state in seat order, as recorded before registration."""

import gzip
import json
from pathlib import Path
import unittest

from data.moves import Moves
from engine import mon
from main.utils import Utils
from tests.test_engine_turn import _freeze
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('entry_abilities.json.gz')
ENTRIES = (
    'Drizzle', 'Drought', 'Snow Warning', 'Sand Stream', 'Electric Surge', 'Grassy Surge', 'Misty Surge',
    'Psychic Surge', 'Cloud Nine', 'Air Lock', 'Fairy Aura', 'Dark Aura', 'Pressure', 'Mold Breaker', 'Unnerve',
    'Anticipation', 'Frisk', 'Intimidate', 'Imposter', 'Trace', 'Download',
)
CASES = tuple((name.lower().replace(' ', '-'), name, 'Pressure', {}) for name in ENTRIES) + (
    ('anticipation-danger', 'Anticipation', 'Pressure', {'foe_move': 'thunderbolt'}),
    ('frisk-item', 'Frisk', 'Pressure', {'foe_item': 'Life Orb'}),
    ('intimidate-orb', 'Intimidate', 'Pressure', {'foe_item': 'Adrenaline Orb'}),
    ('trace-dormant-current', 'Trace', 'Drizzle', {'suppressed': True}),
    ('trace-then-pressure', 'Trace', 'Pressure', {}),
    ('trace-does-not-restart', 'Trace', 'Imposter', {'foe_inactive': True}),
    ('imposter-then-trace', 'Imposter', 'Trace', {'foe_inactive': True}),
    ('imposter-then-drought', 'Imposter', 'Drought', {}),
    ('rain-then-sun', 'Drizzle', 'Drought', {}),
    ('sun-then-rain', 'Drizzle', 'Drought', {'reverse': True}),
    ('two-terrain-seeds', 'Misty Surge', 'Electric Surge', {'item': 'Misty Seed', 'foe_item': 'Electric Seed'}),
    ('terrain-seeds-reversed', 'Misty Surge', 'Electric Surge', {
        'item': 'Misty Seed', 'foe_item': 'Electric Seed', 'reverse': True,
    }),
    ('ability-then-balloon', 'Intimidate', 'Pressure', {'item': 'Air Balloon'}),
    ('only-switch-prompt', 'Drizzle', 'Pressure', {'item': 'Air Balloon', 'inactive': True}),
    ('activate-is-distinct-from-switch-on', 'Drizzle', 'Pressure', {'item': 'Air Balloon', 'no_switch_on': True}),
    ('download-physical', 'Download', 'Intimidate', {'cache': (20, 40)}),
    ('download-special', 'Download', 'Intimidate', {'cache': (40, 20)}),
    ('download-after-intimidate', 'Download', 'Intimidate', {'cache': (40, 20), 'reverse': True}),
    ('illusion-without-hazards', 'Illusion', 'Pressure', {'illusion_switch': True}),
    ('illusion-before-hazards', 'Illusion', 'Pressure', {'illusion_switch': True, 'hazards': True}),
)


def record(ability, foe_ability, setup):
    env, seats, user, foe, log, outlet = _world()
    env.rng._random.seed(2)
    user.ability = user.current_ability = ability
    foe.current_ability = foe_ability
    foe.ability = None if setup.get('suppressed') else foe_ability
    user.item = user.base_item = setup.get('item')
    foe.item = foe.base_item = setup.get('foe_item')
    user.activate = not setup.get('inactive')
    foe.activate = not setup.get('foe_inactive')
    user.switch_on = not setup.get('no_switch_on')
    foe.switch_on = True
    if setup.get('foe_move'):
        foe.move_infos = [Moves[setup['foe_move']]]
    if setup.get('cache'):
        foe.Def, foe.SpD = setup['cache']
    error = None
    try:
        if setup.get('illusion_switch'):
            seats[0].get_last_alive().name = 'Crobat'
            if setup.get('hazards'):
                env.get_sidecond(user)['stealthrock'] = 1
            mon.switch(log, user, env, seats, foe=foe)
        else:
            order = seats[::-1] if setup.get('reverse') else seats
            Utils(log).switch_on(order, env)
    except AttributeError as exc:
        if ability != 'Download' or setup.get('cache'):
            raise
        error = str(exc)
    kept = [(mon_.name, mon_.HP, mon_.ability, mon_.current_ability, mon_.item, mon_.stat_lv,
             mon_.switch_on, mon_.activate, mon_.transform) for mon_ in (user, foe)]
    return json.loads(json.dumps(_freeze((kept, env.weather, env.real_weather, env.air_lock, env.terrain,
                                         env.rng.draws, outlet, log.events, error))))


class EntryAbilities(unittest.TestCase):
    def test_matches_the_engine_before_registration(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))
        self.assertEqual(set(reference), {name for name, _, _, _ in CASES})
        for name, ability, foe, setup in CASES:
            with self.subTest(scenario=name):
                self.assertEqual(record(ability, foe, setup), reference[name])
