"""Before-action ability effects recorded on the engine before they were registered."""

import gzip
import hashlib
import json
from pathlib import Path
import unittest

from data.moves import Moves
from main.utils import Utils
from tests.test_engine_turn import _freeze
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('before_move_abilities.json.gz')
CASES = (
    ('mold-breaker', 'Mold Breaker', 'Levitate', 'earthquake', {}),
    ('teravolt', 'Teravolt', 'Levitate', 'earthquake', {}),
    ('turboblaze', 'Turboblaze', 'Levitate', 'earthquake', {}),
    ('levitate-normal', None, 'Levitate', 'earthquake', {}),
    ('unaware-attacker', 'Unaware', None, 'tackle', {'target_stage': ('def', 4)}),
    ('unaware-defender', None, 'Unaware', 'tackle', {'user_stage': ('atk', 4)}),
    ('inner-focus', 'Inner Focus', None, 'tackle', {'flinch': True}),
    ('steadfast', 'Steadfast', None, 'tackle', {'flinch': True}),
    ('ordinary-flinch', None, None, 'tackle', {'flinch': True}),
    ('pressure', None, 'Pressure', 'tackle', {}),
    ('pressure-user-only', 'Pressure', None, 'tackle', {}),
    ('aerilate', 'Aerilate', None, 'tackle', {}),
    ('galvanize', 'Galvanize', None, 'tackle', {}),
    ('refrigerate', 'Refrigerate', None, 'tackle', {}),
    ('pixilate', 'Pixilate', None, 'tackle', {}),
    ('type-conversion-ignores-non-normal', 'Galvanize', None, 'flamewheel', {}),
    ('normalize-original-error', 'Normalize', None, 'flamewheel', {}),
    ('liquid-voice', 'Liquid Voice', None, 'hypervoice', {}),
    ('liquid-voice-ignores-other-moves', 'Liquid Voice', None, 'tackle', {}),
    ('damp-user', 'Damp', None, 'explosion', {}),
    ('damp-target', None, 'Damp', 'explosion', {}),
    ('damp-both', 'Damp', 'Damp', 'explosion', {}),
    ('damp-suppressed', 'Mold Breaker', 'Damp', 'explosion', {}),
    ('stance-blade', 'Stance Change', None, 'tackle', {'species': 'Aegislash'}),
    ('stance-shield', 'Stance Change', None, 'kingsshield', {'species': 'Aegislash-Blade'}),
    ('protean', 'Protean', None, 'flamewheel', {}),
    ('protean-status', 'Protean', None, 'spore', {}),
    ('magic-bounce', None, 'Magic Bounce', 'spore', {}),
    ('magic-coat-with-magic-bounce', None, 'Magic Bounce', 'spore', {'coat': True}),
    ('magic-bounce-ignores-unreflectable', None, 'Magic Bounce', 'tackle', {}),
    ('z-move-skips-type-conversion', 'Galvanize', None, 'breakneckblitz', {'z': True}),
)


def record(ability, target_ability, move_key, setup):
    env, seats, user, target, log, outlet = _world()
    user.ability = user.current_ability = ability
    target.ability = target.current_ability = target_ability
    if setup.get('species'):
        user.name = setup['species']
    if setup.get('flinch'):
        user.vstatus['flinch'] = 1
    if setup.get('coat'):
        target.vstatus['magiccoat'] = 1
    for mon, key in ((user, 'user_stage'), (target, 'target_stage')):
        if setup.get(key):
            stat, value = setup[key]
            mon.stat_lv[stat] = value
    user.turn = target.turn = True
    move = dict(Moves[move_key])
    if setup.get('z'):
        move.update(is_z_move=True, basePower=120, category='Physical')
    error = None
    # issue 22 fixed (2026-12-13): Normalize used to raise here (it multiplied the type string
    # by 1.2); the engine runs the move now, so nothing is caught and ``error`` stays None
    Utils(log).use_move(user, target, move, env, seats, last=False)
    kept = [(mon.name, mon.HP, mon.alive, mon.ability, mon.attr, mon.status, mon.stat_lv, mon.pp,
             mon.used_move, mon.last_move, mon.turn) for mon in (user, target)]
    random_state = hashlib.sha256(repr(env.rng.getstate()).encode()).hexdigest()
    return json.loads(json.dumps(_freeze((kept, outlet, log.events, env.rng.draws, random_state, error))))


class BeforeMoveAbilities(unittest.TestCase):
    def test_matches_the_engine_before_registration(self):
        reference = json.loads(gzip.decompress(FIXTURE.read_bytes()))
        self.assertEqual(set(reference), {name for name, _, _, _, _ in CASES})
        for name, ability, target_ability, move, setup in CASES:
            with self.subTest(scenario=name):
                self.assertEqual(record(ability, target_ability, move, setup), reference[name])
