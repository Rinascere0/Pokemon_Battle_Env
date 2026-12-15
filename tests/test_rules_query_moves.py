"""Characteristic tests for all 33 query-side move rules (stage 5, batch 5g-2, closes 5g).

Recorded on unmodified tree ``db7a62b`` (PR #121 head) before extracting
``engine/rules/moves_query.py``.

Run from the repository root::

    python -m unittest tests.test_rules_query_moves -v
"""
import copy
import gzip
import json
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                            # noqa: E402
from engine import queries                                              # noqa: E402
from lib.functions import calc_type_buff                                # noqa: E402
from lib.read_team import parse_team_sheet                              # noqa: E402
from engine.env import Env                                                # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'query_moves.json.gz')


def _mon(species, ability='Pressure', item=None, moves=('Tackle', 'Protect', 'Recover', 'Splash')):
    lines = ['%s%s' % (species, (' @ ' + item) if item else ''),
             'Ability: %s' % ability, 'Serious Nature']
    for m in moves:
        lines.append('- %s' % m)
    return '\n'.join(lines)


def _pair(u_spec, t_spec, *, u_setup=None, t_setup=None):
    env = Env(rng=random.Random(7), outlet=lambda *a, **k: None)
    filler = _mon('Magikarp', 'Swift Swim')
    u = parse_team_sheet('\n\n'.join([u_spec] + [filler] * 5), rng=random.Random(7))[0]
    t = parse_team_sheet('\n\n'.join([t_spec] + [filler] * 5), rng=random.Random(8))[0]
    u.setup(0, 0)
    t.setup(0, 1)
    u.calc_stat(env)
    t.calc_stat(env)
    if u_setup:
        u_setup(u)
    if t_setup:
        t_setup(t)
    return env, u, t


def _dmg_snap(env, u, t, move_key, *, last=False, move_patch=None):
    mv = copy.deepcopy(Moves[move_key])
    if move_patch:
        mv.update(move_patch)
    d = queries.damage(u, t, mv, env, last)
    if d.fixed is not None:
        return {'fixed': d.fixed}
    return {
        'power': d.power,
        'attack': round(d.attack, 6),
        'defense': round(d.defense, 6),
        'before': round(d.before, 6),
        'stab': round(d.stab, 6),
        'type_buff': round(d.type_buff, 6),
        'other': round(d.other, 6),
    }


def _away_snap(env, u, t, move_key, *, move_patch=None):
    mv = copy.deepcopy(Moves[move_key])
    if move_patch:
        mv.update(move_patch)
    ta = queries.turned_away(u, t, mv, env, always_hit=False)
    return None if ta is None else [ta.why, ta.ability, ta.does, ta.stat]


def build_cases():
    tank = _mon('Blissey', 'Natural Cure', 'Leftovers')
    bare = _mon('Blissey', 'Natural Cure', None)
    ground = _mon('Garchomp', 'Rough Skin', None)
    ghost = _mon('Gengar', 'Cursed Body', None)
    water = _mon('Vaporeon', 'Water Absorb', None)
    steel = _mon('Ferrothorn', 'Iron Barbs', None)

    cases = {}

    # 1. fixed_damage (5 handlers)
    env, u, t = _pair(tank, tank, u_setup=lambda m: m.round_dmg.__setitem__('Physical', 45))
    cases['fixed-counter'] = _dmg_snap(env, u, t, 'counter')

    env, u, t = _pair(tank, tank, u_setup=lambda m: m.round_dmg.__setitem__('Special', 60))
    cases['fixed-mirrorcoat'] = _dmg_snap(env, u, t, 'mirrorcoat')

    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'HP', 100), t_setup=lambda m: setattr(m, 'HP', 400))
    cases['fixed-endeavor'] = _dmg_snap(env, u, t, 'endeavor')

    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'HP', 301))
    cases['fixed-naturesmadness'] = _dmg_snap(env, u, t, 'naturesmadness')
    cases['fixed-guardianofalola'] = _dmg_snap(env, u, t, 'guardianofalola')

    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'HP', 1))
    cases['fixed-naturesmadness-1hp'] = _dmg_snap(env, u, t, 'naturesmadness')
    cases['fixed-guardianofalola-1hp'] = _dmg_snap(env, u, t, 'guardianofalola')

    # 2. power (16 handlers)
    # Knock Off: removable vs mega stone, Arceus plate, Silvally memory, Z-crystal, substitute, no item
    env, u, t = _pair(tank, tank)
    cases['power-knockoff-removable'] = _dmg_snap(env, u, t, 'knockoff')
    env, u, t = _pair(tank, bare)
    cases['power-knockoff-noitem'] = _dmg_snap(env, u, t, 'knockoff')
    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'item', 'Charizardite X'))
    cases['power-knockoff-megastone'] = _dmg_snap(env, u, t, 'knockoff')
    env, u, t = _pair(tank, tank, t_setup=lambda m: (setattr(m, 'name', 'Arceus'), setattr(m, 'item', 'Flame Plate')))
    cases['power-knockoff-arceus-plate'] = _dmg_snap(env, u, t, 'knockoff')
    env, u, t = _pair(tank, tank, t_setup=lambda m: (setattr(m, 'name', 'Silvally'), setattr(m, 'item', 'Fire Memory')))
    cases['power-knockoff-silvally-memory'] = _dmg_snap(env, u, t, 'knockoff')
    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'item', 'Firium Z'))
    cases['power-knockoff-zcrystal'] = _dmg_snap(env, u, t, 'knockoff')
    env, u, t = _pair(tank, tank, t_setup=lambda m: m.vstatus.__setitem__('substitute', 50))
    cases['power-knockoff-sub'] = _dmg_snap(env, u, t, 'knockoff')

    # Stored Power
    env, u, t = _pair(tank, tank, u_setup=lambda m: (m.stat_lv.__setitem__('spa', 3), m.stat_lv.__setitem__('def', -2)))
    cases['power-storedpower'] = _dmg_snap(env, u, t, 'storedpower')

    # Avalanche
    env, u, t = _pair(tank, tank, u_setup=lambda m: m.round_dmg.__setitem__('Physical', 20))
    cases['power-avalanche-hit'] = _dmg_snap(env, u, t, 'avalanche')
    env, u, t = _pair(tank, tank)
    cases['power-avalanche-none'] = _dmg_snap(env, u, t, 'avalanche')

    # Revenge, Payback
    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'used_move', True))
    cases['power-revenge-last'] = _dmg_snap(env, u, t, 'revenge', last=True)
    cases['power-payback-last'] = _dmg_snap(env, u, t, 'payback', last=True)
    cases['power-revenge-first'] = _dmg_snap(env, u, t, 'revenge', last=False)

    # Earthquake vs Dig
    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'off_field', 'Dig'))
    cases['power-earthquake-dig'] = _dmg_snap(env, u, t, 'earthquake')

    # Pursuit vs switching target
    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'to_switch', True))
    cases['power-pursuit-switch'] = _dmg_snap(env, u, t, 'pursuit')

    # Return
    env, u, t = _pair(tank, tank)
    cases['power-return'] = _dmg_snap(env, u, t, 'return')

    # Water Shuriken (Greninja-Ash)
    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'name', 'Greninja-Ash'))
    cases['power-watershuriken-ash'] = _dmg_snap(env, u, t, 'watershuriken')
    env, u, t = _pair(tank, tank)
    cases['power-watershuriken-normal'] = _dmg_snap(env, u, t, 'watershuriken')

    # Acrobatics
    env, u, t = _pair(bare, tank)
    cases['power-acrobatics-bare'] = _dmg_snap(env, u, t, 'acrobatics')
    env, u, t = _pair(tank, tank)
    cases['power-acrobatics-item'] = _dmg_snap(env, u, t, 'acrobatics')

    # Low Kick, Grass Knot (all 6 weight brackets)
    for w in (5, 15, 30, 75, 150, 250):
        env, u, t = _pair(tank, tank, t_setup=lambda m, w=w: setattr(m, 'weight', w))
        cases['power-lowkick-%d' % w] = _dmg_snap(env, u, t, 'lowkick')
        cases['power-grassknot-%d' % w] = _dmg_snap(env, u, t, 'grassknot')

    # Heavy Slam, Heat Crash (all 5 ratio brackets)
    for uw in (15, 25, 35, 45, 60):
        env, u, t = _pair(tank, tank,
                          u_setup=lambda m, uw=uw: setattr(m, 'weight', uw),
                          t_setup=lambda m: setattr(m, 'weight', 10))
        cases['power-heavyslam-%d' % uw] = _dmg_snap(env, u, t, 'heavyslam')
        cases['power-heatcrash-%d' % uw] = _dmg_snap(env, u, t, 'heatcrash')

    # Electro Ball (all 5 speed ratio brackets)
    for us in (50, 150, 250, 350, 450):
        env, u, t = _pair(tank, tank,
                          u_setup=lambda m, us=us: setattr(m, 'Spe', us),
                          t_setup=lambda m: setattr(m, 'Spe', 100))
        cases['power-electroball-%d' % us] = _dmg_snap(env, u, t, 'electroball')

    # Gyro Ball
    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'Spe', 50), t_setup=lambda m: setattr(m, 'Spe', 200))
    cases['power-gyroball'] = _dmg_snap(env, u, t, 'gyroball')

    # 3. attack_defense (1 handler): Foul Play
    env, u, t = _pair(tank, ground)
    cases['atkdef-foulplay'] = _dmg_snap(env, u, t, 'foulplay')

    # 4. damage_modifier (5 handlers) + ignore_burn_damage_penalty (1 handler)
    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'lock_round', 3))
    cases['mod-rollout'] = _dmg_snap(env, u, t, 'rollout')
    cases['mod-iceball'] = _dmg_snap(env, u, t, 'iceball')

    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'multi_count', 2))
    cases['mod-triplekick'] = _dmg_snap(env, u, t, 'triplekick')
    cases['mod-tripleaxel'] = _dmg_snap(env, u, t, 'tripleaxel')

    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'status', 'brn'))
    cases['mod-facade-brn'] = _dmg_snap(env, u, t, 'facade')
    cases['mod-tackle-brn'] = _dmg_snap(env, u, t, 'tackle')
    env, u, t = _pair(tank, tank, u_setup=lambda m: setattr(m, 'status', 'psn'))
    cases['mod-facade-psn'] = _dmg_snap(env, u, t, 'facade')

    # 5. reaches_off_field (2 handlers)
    env, u, t = _pair(tank, tank, t_setup=lambda m: setattr(m, 'off_field', 'Dig'))
    cases['offfield-earthquake-dig'] = _away_snap(env, u, t, 'earthquake')
    cases['offfield-tackle-dig'] = _away_snap(env, u, t, 'tackle')

    for state in ('Bounce', 'Fly'):
        env, u, t = _pair(tank, tank, t_setup=lambda m, st=state: setattr(m, 'off_field', st))
        cases['offfield-thunder-%s' % state] = _away_snap(env, u, t, 'thunder')

    # 6. turned_away_status (1 handler): Thunder Wave (Electric vs Ground, Normal-converted vs Ghost)
    env, u, t = _pair(tank, ground)
    cases['status-twave-ground'] = _away_snap(env, u, t, 'thunderwave')
    env, u, t = _pair(tank, ghost)
    cases['status-twave-normal-ghost'] = _away_snap(env, u, t, 'thunderwave', move_patch={'type': 'Normal'})
    env, u, t = _pair(tank, tank)
    cases['status-twave-ok'] = _away_snap(env, u, t, 'thunderwave')

    # 7. type_effectiveness (2 handlers): Flying Press, Freeze-Dry
    grass = _mon('Tangrowth', 'Regenerator', None)
    env, u, t = _pair(tank, steel)
    cases['type-flyingpress-steel'] = calc_type_buff(Moves['flyingpress'], t)
    env, u, t = _pair(tank, grass)
    cases['type-flyingpress-grass'] = calc_type_buff(Moves['flyingpress'], t)
    env, u, t = _pair(tank, water)
    cases['type-freezedry-water'] = calc_type_buff(Moves['freezedry'], t)
    env, u, t = _pair(tank, ground)
    cases['type-freezedry-ground'] = calc_type_buff(Moves['freezedry'], t)
    return cases


class QueryMovesMatchOldEngine(unittest.TestCase):
    """All 33 query-side move handlers match the pre-5g-2 recording."""

    def test_all_recorded_scenarios_match(self):
        with gzip.open(FIXTURE, 'rt', encoding='utf-8') as handle:
            expected = json.load(handle)
        got = build_cases()
        self.assertEqual(set(got), set(expected))
        diffs = [name for name in sorted(expected) if got[name] != expected[name]]
        if diffs:
            first = diffs[0]
            self.assertEqual(got[first], expected[first],
                             '%d scenario(s) differed (first: %s)' % (len(diffs), first))


if __name__ == '__main__':
    if '--record' in sys.argv:
        data = build_cases()
        with gzip.open(FIXTURE, 'wt', encoding='utf-8') as handle:
            json.dump(data, handle, sort_keys=True)
        print('Recorded %d scenarios to %s' % (len(data), FIXTURE))
    else:
        unittest.main()
