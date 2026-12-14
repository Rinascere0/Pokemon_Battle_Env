"""Characteristic tests for move declaration tables, generic attack effects, and settle-side move rules (stage 5g-1).

Recorded on unmodified tree ``4237f26`` (PR #120 head) before extracting move tables,
``engine/effects/attack.py``, and ``engine/rules/moves_settle.py``.

Run from the repository root::

    python -m unittest tests.test_rules_settle_moves -v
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
from engine.turn import Switch, UsersOwn                                # noqa: E402
from lib.const import Status                                            # noqa: E402
from lib.read_team import parse_team_sheet                               # noqa: E402
from engine.env import Env                                                # noqa: E402
from main.player import RandomPlayer                                    # noqa: E402
from engine.utils import Utils                                            # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settle_moves.json.gz')


class _Log:
    keeps_events = True

    def __init__(self):
        self.events = []

    def add(self, actor=None, event=None, target=None, val=0, type=0):
        self.events.append({'actor': actor, 'event': event, 'target': target, 'val': val, 'type': type})


def _mon(species, ability='Pressure', item=None, moves=('Tackle', 'Protect', 'Recover', 'Splash'),
         nature='Serious', evs=None):
    lines = ['%s%s' % (species, (' @ ' + item) if item else '')]
    lines.append('Ability: %s' % ability)
    if evs:
        lines.append('EVs: %s' % evs)
    lines.append('%s Nature' % nature)
    for m in moves:
        lines.append('- %s' % m)
    return '\n'.join(lines)


def _setup(p0_specs, p1_specs, seed=7):
    env = Env(rng=random.Random(seed), outlet=lambda *a, **k: None)
    log = _Log()
    p0, p1 = RandomPlayer(), RandomPlayer()
    p0.pid, p0.name = 0, 'A'
    p1.pid, p1.name = 1, 'B'
    filler = _mon('Magikarp', 'Swift Swim', None, ('Splash', 'Tackle', 'Flail', 'Bounce'))
    s0 = list(p0_specs) + [filler] * (6 - len(p0_specs))
    s1 = list(p1_specs) + [filler] * (6 - len(p1_specs))
    p0.pkms = parse_team_sheet('\n\n'.join(s0), rng=random.Random(seed))
    p1.pkms = parse_team_sheet('\n\n'.join(s1), rng=random.Random(seed + 1))
    for p in (p0, p1):
        for i, m in enumerate(p.pkms):
            m.setup(i, p.pid)
        p.active = p.pkms[0]
        p.active.calc_stat(env)
    return env, log, [p0, p1], Utils(log)


def _snapshot(env, log, players, ret=None):
    def mon_state(m):
        return {
            'name': m.name,
            'HP': round(m.HP, 4),
            'alive': bool(m.alive),
            'attr': list(m.attr),
            'ability': m.ability,
            'item': m.item,
            'status': m.status,
            'stat_lv': dict(m.stat_lv),
            'vstatus': {k: v for k, v in m.vstatus.items() if v},
            'lock_move': m.lock_move,
            'lock_round': m.lock_round,
            'multi_count': m.multi_count,
            'charge': m.charge,
            'off_field': m.off_field,
        }

    ret_tag = None
    if isinstance(ret, UsersOwn):
        ret_tag = ['UsersOwn', ret.seat]
    elif isinstance(ret, Switch):
        ret_tag = ['Switch', ret.seat]
    elif ret is not None:
        ret_tag = [type(ret).__name__]

    events = [[e.get('event'),
               e['actor'].name if hasattr(e.get('actor'), 'name') else None,
               e['target'].name if hasattr(e.get('target'), 'name') else None,
               e.get('val')]
              for e in log.events]
    return {
        'ret': ret_tag,
        'u': mon_state(players[0].active),
        't': mon_state(players[1].active),
        'side0': {k: v for k, v in env.side_condition[0].items() if v},
        'side1': {k: v for k, v in env.side_condition[1].items() if v},
        'future': {str(k): v for k, v in env.future_move.items() if v} if hasattr(env, 'future_move') else {},
        'events': events,
    }


def _use(u_spec, t_spec, move_key, *, u_bench=None, t_bench=None, seed=7, last=False,
         weather=None, setup=None, move_patch=None):
    p0_specs = [u_spec] + (list(u_bench) if u_bench else [])
    p1_specs = [t_spec] + (list(t_bench) if t_bench else [])
    env, log, players, utils = _setup(p0_specs, p1_specs, seed=seed)
    u, t = players[0].active, players[1].active
    u.turn = True
    t.turn = True
    if weather:
        env.weather = env.real_weather = weather
    move = copy.deepcopy(Moves[move_key])
    if move_patch:
        move.update(move_patch)
    if setup:
        setup(env, u, t, players, move)
    ret = utils.use_move(u, t, move, env, players, last)
    return _snapshot(env, log, players, ret)


def build_cases():
    tank = _mon('Blissey', 'Natural Cure', 'Leftovers', ('Tackle', 'Soft-Boiled', 'Protect', 'Splash'))
    bench = _mon('Magikarp', 'Swift Swim', None, ('Splash', 'Tackle', 'Flail', 'Bounce'))
    char = _mon('Charizard', 'Blaze', None, ('Burn Up', 'Flamethrower', 'Tackle', 'Splash'))
    ghost = _mon('Gengar', 'Cursed Body', None, ('Shadow Ball', 'Tackle', 'Protect', 'Splash'))
    ash = _mon('Greninja-Ash', 'Battle Bond', None, ('Water Shuriken', 'Surf', 'Tackle', 'Splash'))
    scizor = _mon('Scizor', 'Technician', 'Leftovers', ('U-turn', 'Bullet Punch', 'Tackle', 'Splash'))
    ferro = _mon('Ferrothorn', 'Iron Barbs', 'Rocky Helmet', ('Tackle', 'Protect', 'Splash', 'Leech Seed'))
    blace = _mon('Blacephalon', 'Beast Boost', None, ('Mind Blown', 'Tackle', 'Protect', 'Splash'))

    cases = {}

    # 1. move_type: Weather Ball across all 4 weathers + clear
    for w in (None, 'hail', 'sunnyday', 'RainDance', 'Sandstorm'):
        cases['weatherball-%s' % (w or 'clear')] = _use(tank, tank, 'weatherball', weather=w, seed=11)

    # 2. before_move_use + after_attack: Burn Up (Fire user succeeds & loses Fire; non-Fire fails)
    cases['burnup-fire'] = _use(char, tank, 'burnup', seed=12)
    cases['burnup-nonfire'] = _use(tank, tank, 'burnup', seed=12)

    # 3. before_move_gate (9 moves)
    cases['naturalgift-no-berry'] = _use(tank, tank, 'naturalgift', seed=13)
    cases['naturalgift-with-berry'] = _use(
        _mon('Blissey', 'Natural Cure', 'Sitrus Berry', ('Natural Gift', 'Tackle', 'Protect', 'Splash')),
        tank, 'naturalgift', seed=13)
    cases['sleeptalk-awake'] = _use(tank, tank, 'sleeptalk', seed=14)
    cases['splash'] = _use(tank, tank, 'splash', seed=15)
    # Celebrate / Happy Hour: user.off_field='Dig' makes falling through to move_hits emit '0effect'
    cases['celebrate'] = _use(tank, tank, 'celebrate', seed=16, setup=lambda e, u, t, p, m: setattr(u, 'off_field', 'Dig'))
    cases['happyhour'] = _use(tank, tank, 'happyhour', seed=17, setup=lambda e, u, t, p, m: setattr(u, 'off_field', 'Dig'))
    cases['transform'] = _use(tank, char, 'transform', seed=18)
    cases['fakeout-first-turn'] = _use(tank, tank, 'fakeout', seed=19, setup=lambda e, u, t, p, m: setattr(u, 'switch_on', True))
    cases['fakeout-later'] = _use(tank, tank, 'fakeout', seed=19, setup=lambda e, u, t, p, m: setattr(u, 'switch_on', False))
    cases['firstimpression-first-turn'] = _use(
        tank, tank, 'firstimpression', seed=20, setup=lambda e, u, t, p, m: setattr(u, 'switch_on', True))
    cases['firstimpression-later'] = _use(
        tank, tank, 'firstimpression', seed=20, setup=lambda e, u, t, p, m: setattr(u, 'switch_on', False))
    cases['suckerpunch-ok'] = _use(
        tank, tank, 'suckerpunch', seed=21, last=False,
        setup=lambda e, u, t, p, m: setattr(t, 'next_move', Moves['tackle']))
    cases['suckerpunch-last'] = _use(tank, tank, 'suckerpunch', seed=21, last=True)
    cases['suckerpunch-status'] = _use(
        tank, tank, 'suckerpunch', seed=21, last=False,
        setup=lambda e, u, t, p, m: setattr(t, 'next_move', Moves['splash']))

    # 4. before_hit_effect: Mind Blown
    cases['mindblown-hit'] = _use(blace, tank, 'mindblown', seed=22)

    # 5. on_miss: Jump Kick, High Jump Kick (evasion +6 triggers Miss -> crash damage)
    cases['jumpkick-miss'] = _use(
        tank, tank, 'jumpkick', seed=23, setup=lambda e, u, t, p, m: t.stat_lv.__setitem__('evasion', 6))
    cases['highjumpkick-miss'] = _use(
        tank, tank, 'highjumpkick', seed=24, setup=lambda e, u, t, p, m: t.stat_lv.__setitem__('evasion', 6))

    # 6. break_protect: Feint (real flags + synthetic protect flag to exercise the branch)
    def _set_protect(e, u, t, p, m):
        t.protect_move = 'protect'
        t.vstatus['protect'] = 1

    cases['feint-real'] = _use(tank, tank, 'feint', seed=25, setup=_set_protect)
    cases['feint-protect-flag'] = _use(
        tank, tank, 'feint', seed=25, setup=_set_protect,
        move_patch={'flags': {'mirror': 1, 'protect': 1}})

    # 7. before_hits + after_attack: Rollout, Ice Ball (turn 1 sets lock; turn 5 clears lock), Brick Break, Psychic Fangs
    cases['rollout-turn1'] = _use(tank, tank, 'rollout', seed=26)
    cases['rollout-turn5'] = _use(
        tank, tank, 'rollout', seed=26,
        setup=lambda e, u, t, p, m: (setattr(u, 'lock_move', 'Rollout'), setattr(u, 'lock_round', 4)))
    cases['iceball-turn1'] = _use(tank, tank, 'iceball', seed=27)
    cases['iceball-turn5'] = _use(
        tank, tank, 'iceball', seed=27,
        setup=lambda e, u, t, p, m: (setattr(u, 'lock_move', 'Ice Ball'), setattr(u, 'lock_round', 4)))

    def _set_walls(e, u, t, p, m):
        e.side_condition[1]['lightscreen'] = 5
        e.side_condition[1]['reflect'] = 5
        e.side_condition[1]['auroraveil'] = 5

    cases['brickbreak-walls'] = _use(tank, tank, 'brickbreak', seed=28, setup=_set_walls)
    cases['psychicfangs-walls'] = _use(tank, tank, 'psychicfangs', seed=29, setup=_set_walls)

    # 8. hit_count: Water Shuriken (Ash-Greninja forced 3 hits; seed 2 would roll 5 without handler) + Bullet Seed
    cases['watershuriken-ash'] = _use(
        ash, tank, 'watershuriken', seed=30, setup=lambda e, u, t, p, m: setattr(u, 'name', 'Greninja-Ash'))
    cases['watershuriken-ash-s2'] = _use(
        ash, tank, 'watershuriken', seed=2, setup=lambda e, u, t, p, m: setattr(u, 'name', 'Greninja-Ash'))
    cases['bulletseed-multihit'] = _use(tank, tank, 'bulletseed', seed=31)

    # 9. on_hit (6 moves): trapping, thaw, Knock Off
    cases['thousandwaves'] = _use(tank, tank, 'thousandwaves', seed=32)
    cases['anchorshot'] = _use(tank, tank, 'anchorshot', seed=33)
    cases['spiritshackle'] = _use(tank, char, 'spiritshackle', seed=34)
    cases['scald-thaw'] = _use(tank, tank, 'scald', seed=35, setup=lambda e, u, t, p, m: setattr(t, 'status', 'frz'))
    cases['steameruption-thaw'] = _use(
        tank, tank, 'steameruption', seed=36, setup=lambda e, u, t, p, m: setattr(t, 'status', 'frz'))
    cases['knockoff'] = _use(tank, tank, 'knockoff', seed=37)

    # 10. secondary_effect: Tri Attack (seeds covering par/frz/brn) + generic secondaries (Fire Fang, Overheat)
    serene = _mon('Togekiss', 'Serene Grace', None, ('Tri Attack', 'Fire Fang', 'Overheat', 'Tackle'))
    for s in (2, 3, 22):
        cases['triattack-s%d' % s] = _use(serene, tank, 'triattack', seed=s)
    cases['firefang-secondaries'] = _use(serene, tank, 'firefang', seed=40)
    cases['overheat-self'] = _use(serene, tank, 'overheat', seed=41)

    # 11. after_attack (rampage, Uproar, Triple Axel/Kick, Rapid Spin, Incinerate)
    for key in ('outrage', 'petaldance', 'thrash'):
        cases['%s-t1' % key] = _use(tank, tank, key, seed=42)
        cases['%s-t3' % key] = _use(
            tank, tank, key, seed=42,
            setup=lambda e, u, t, p, m, k=Moves[key]['name']: (setattr(u, 'lock_move', k), setattr(u, 'lock_round', 2)))

    def _sleep_target(e, u, t, p, m):
        t.status = 'slp'
        t.vstatus['nightmare'] = 1

    cases['uproar-start'] = _use(tank, tank, 'uproar', seed=43, setup=_sleep_target)
    cases['tripleaxel'] = _use(tank, tank, 'tripleaxel', seed=44)
    cases['triplekick'] = _use(tank, tank, 'triplekick', seed=45)

    def _set_hazards(e, u, t, p, m):
        e.side_condition[0]['spikes'] = 2
        e.side_condition[0]['stealthrock'] = 1

    cases['rapidspin'] = _use(tank, tank, 'rapidspin', seed=46, setup=_set_hazards)
    cases['incinerate-berry'] = _use(
        tank, _mon('Blissey', 'Natural Cure', 'Sitrus Berry', ('Tackle', 'Protect', 'Recover', 'Splash')),
        'incinerate', seed=47)
    cases['incinerate-nonberry'] = _use(tank, tank, 'incinerate', seed=47)

    # 12. after_hit_switch (U-turn, U-turn vs Pursuit, Volt Switch, Dragon Tail, Circle Throw)
    cases['uturn'] = _use(scizor, tank, 'uturn', u_bench=[bench], t_bench=[bench], seed=48)
    cases['uturn-vs-pursuit'] = _use(
        scizor, tank, 'uturn', u_bench=[bench], t_bench=[bench], seed=48,
        setup=lambda e, u, t, p, m: setattr(t, 'next_move', Moves['pursuit']))
    cases['voltswitch'] = _use(scizor, tank, 'voltswitch', u_bench=[bench], t_bench=[bench], seed=49)
    cases['dragontail'] = _use(tank, tank, 'dragontail', u_bench=[bench], t_bench=[bench], seed=50)
    cases['circlethrow'] = _use(tank, tank, 'circlethrow', u_bench=[bench], t_bench=[bench], seed=51)

    # 13. Generic attack effects: drain, recoil, selfdestruct, isFutureMove, contact, charge + off_field
    cases['drain-gigadrain'] = _use(
        tank, tank, 'gigadrain', seed=52, setup=lambda e, u, t, p, m: setattr(u, 'HP', u.maxHP / 2))
    cases['recoil-flareblitz'] = _use(char, tank, 'flareblitz', seed=53)
    cases['selfdestruct-always'] = _use(tank, tank, 'explosion', seed=54)
    cases['future-futuresight'] = _use(tank, tank, 'futuresight', seed=55)
    cases['contact-barbs-helmet'] = _use(scizor, ferro, 'tackle', seed=56)
    cases['charge-solarbeam-clear'] = _use(tank, tank, 'solarbeam', seed=57)
    cases['charge-solarbeam-sun'] = _use(tank, tank, 'solarbeam', weather='sunnyday', seed=57)
    cases['charge-solarblade-sun'] = _use(tank, tank, 'solarblade', weather='sunnyday', seed=58)
    cases['offfield-fly-t1'] = _use(tank, tank, 'fly', seed=59)
    cases['offfield-dig-t1'] = _use(tank, tank, 'dig', seed=60)
    return cases


class SettleMovesMatchOldEngine(unittest.TestCase):
    """Every generic attack effect and all 42 settle-side move handlers match the pre-5g recording."""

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
