"""Characteristics of abilities during end_turn and switch out, recorded before migration."""

import gzip
import json
from pathlib import Path
import unittest

from engine import mon
from tests.test_engine_turn import _freeze
from tests.fixtures import PLAIN, _Rng, _world


FIXTURE = Path(__file__).with_name('end_turn_abilities.json.gz')
CASES = (
    ('poison-heal-tox', 'Poison Heal', {'status': 'tox', 'hp': 60}),
    ('poison-heal-psn', 'Poison Heal', {'status': 'psn', 'hp': 60}),
    ('poison-heal-full', 'Poison Heal', {'status': 'psn'}),
    ('poison-heal-burn', 'Poison Heal', {'status': 'brn', 'hp': 60}),
    ('shed-skin-cures', 'Shed Skin', {'status': 'brn', 'seed': 1}),
    ('shed-skin-misses', 'Shed Skin', {'status': 'brn', 'seed': 2}),
    ('shed-skin-healthy', 'Shed Skin', {'seed': 1}),
    ('solar-sun', 'Solar Power', {'weather': 'sunnyday'}),
    ('solar-faints', 'Solar Power', {'weather': 'sunnyday', 'hp': 1}),
    ('solar-suppressed', 'Solar Power', {'weather': 'sunnyday', 'air_lock': True}),
    ('solar-wrong-weather', 'Solar Power', {'weather': 'RainDance'}),
    ('dry-sun', 'Dry Skin', {'weather': 'sunnyday'}),
    ('dry-rain', 'Dry Skin', {'weather': 'RainDance', 'hp': 60}),
    ('dry-rain-healthy', 'Dry Skin', {'weather': 'RainDance'}),
    ('dish-rain', 'Rain Dish', {'weather': 'RainDance', 'hp': 60}),
    ('dish-sun', 'Rain Dish', {'weather': 'sunnyday', 'hp': 60}),
    ('ice-body', 'Ice Body', {'weather': 'hail', 'hp': 60}),
    ('ice-body-healthy', 'Ice Body', {'weather': 'hail'}),
    ('hydration-rain', 'Hydration', {'weather': 'RainDance', 'status': 'tox'}),
    ('hydration-healthy', 'Hydration', {'weather': 'RainDance'}),
    ('hydration-suppressed', 'Hydration', {'weather': 'RainDance', 'status': 'par', 'air_lock': True}),
    ('overcoat-hail', 'Overcoat', {'weather': 'hail'}),
    ('overcoat-sand', 'Overcoat', {'weather': 'Sandstorm'}),
    ('overcoat-sun', 'Overcoat', {'weather': 'sunnyday'}),
    ('speed-boost', 'Speed Boost', {}),
    ('speed-boost-capped', 'Speed Boost', {'stat': ('spe', 6)}),
    ('speed-boost-faints', 'Speed Boost', {'status': 'brn', 'hp': 1}),
    ('moody-as-implemented', 'Moody', {'seed': 2}),
    ('moody-if-sampler-accepts-one-argument', 'Moody', {'seed': 2, 'two_sample': True}),
    ('moody-faints', 'Moody', {'status': 'brn', 'hp': 1}),
    ('harvest-sun', 'Harvest', {'weather': 'sunnyday', 'berry': 'Sitrus Berry'}),
    ('harvest-random-yes', 'Harvest', {'seed': 1, 'berry': 'Sitrus Berry'}),
    ('harvest-random-no', 'Harvest', {'seed': 5, 'berry': 'Sitrus Berry'}),
    ('harvest-suppressed', 'Harvest', {'weather': 'sunnyday', 'air_lock': True, 'seed': 5, 'berry': 'Sitrus Berry'}),
    ('harvest-gem', 'Harvest', {'weather': 'sunnyday', 'berry': 'Normal Gem'}),
    ('natural-cure', 'Natural Cure', {'switch': True, 'status': 'tox'}),
    ('natural-cure-healthy', 'Natural Cure', {'switch': True}),
    ('regenerator', 'Regenerator', {'switch': True, 'hp': 60}),
    ('regenerator-healthy', 'Regenerator', {'switch': True}),
    ('air-lock-out', 'Air Lock', {'switch': True, 'weather': 'sunnyday', 'air_lock': True}),
    ('cloud-nine-out', 'Cloud Nine', {'switch': True, 'weather': 'RainDance', 'air_lock': True}),
    ('cloud-nine-remaining', 'Cloud Nine', {'switch': True, 'weather': 'RainDance', 'air_lock': True, 'second': True}),
)


class TwoSampleRng(_Rng):
    # issue 19 fixed (2026-12-13): the engine itself now draws two distinct stats (sample(values, 2)),
    # so this shim no longer has to stand in for a sampler that takes one argument
    sample = _Rng.sample


def record(ability, setup):
    # The held item is cleared on the Pokemon as it was (``item`` and ``base_item``: the stats asked at the
    # head of the end of the turn bring ``base_item`` back into ``item``, so both go).
    env, seats, pkm, foe, log, outlet = _world()
    pkm.ability = pkm.current_ability = ability
    pkm.item = None
    pkm.base_item = None
    pkm.status = setup.get('status')
    pkm.status_turn = 3
    pkm.HP = setup.get('hp', pkm.maxHP)
    if setup.get('weather'):
        env.real_weather = env.weather = setup['weather']
        env.weather_turn = 3
    if setup.get('air_lock'):
        env.set_air_lock(2 if setup.get('second') else 1)
    if setup.get('berry'):
        pkm.used_item = setup['berry']   # issue 23 fixed: the used item's NAME (the old stub had
        pkm.use_item = setup['berry']    # to fake a ``use_item`` method the handler wrongly read)
    if setup.get('stat'):
        stat, stage = setup['stat']
        pkm.stat_lv[stat] = stage
    env.rng = (TwoSampleRng if setup.get('two_sample') else _Rng)(setup.get('seed', 1))
    error = None
    if setup.get('switch'):
        incoming = next(mon_ for mon_ in seats[0].pkms if mon_ is not pkm)
        mon.switch(log, incoming, env, seats, old_pivot=pkm, foe=foe)
    else:
        mon.end_turn_one(log, pkm, env, seats, foe)   # one pivot through the official places (R8)
    return json.loads(json.dumps(_freeze((
        pkm.HP, pkm.status, pkm.status_turn, pkm.alive, pkm.ability, pkm.item, pkm.used_item, getattr(pkm, 'use_item', None),
        pkm.stat_lv, env.weather, env.real_weather, env.air_lock, env.rng.draws, outlet, log.events, error,
    ))))


class TurnEndAndSwitchOut(unittest.TestCase):
    def test_matches_the_engine_before_registration(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))
        self.assertEqual(set(reference), {name for name, _, _ in CASES})
        for name, ability, setup in CASES:
            with self.subTest(scenario=name):
                self.assertEqual(record(ability, setup), reference[name])
