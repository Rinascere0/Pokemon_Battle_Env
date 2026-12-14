"""Characteristics of query-side abilities (stage 5, batch 5d-7), recorded before migration."""

import gzip
import json
from pathlib import Path
import unittest

from data.moves import Moves
from engine import legality, queries
from lib.const import Weather
from lib.functions import imm_ground, imm_poison
from main.utils import Utils
from tests.test_rules_volatiles import _Rng, _world


FIXTURE = Path(__file__).with_name('query_abilities.json.gz')


def _move(key):
    if key == '_recoil_flag':
        return dict(Moves['bravebird'], flags=dict(Moves['bravebird']['flags'], recoil=1))
    return Moves[key]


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
    if 'gender' in spec:
        pkm.gender = spec['gender']
    if 'confusion' in spec:
        pkm.vstatus['confusion'] = spec['confusion']
    if 'flash_fire' in spec:
        pkm.flash_fire = spec['flash_fire']
    if 'next_move' in spec:
        pkm.next_move = spec['next_move']
    if 'truant_loaf' in spec:
        pkm.truant_loaf = spec['truant_loaf']
    if 'atk_lv' in spec:
        pkm.stat_lv['atk'] = spec['atk_lv']
    if 'spe' in spec:
        pkm.stats['spe'] = spec['spe']
    if 'poison' in spec:
        pkm.poison = spec['poison']
    if 'toxic' in spec:
        pkm.toxic = spec['toxic']


def _run_case(kind, spec):
    env, seats, user, target, log, _ = _world()
    _setup_mon(user, spec.get('user', {}))
    _setup_mon(target, spec.get('target', {}))
    if 'weather' in spec:
        env.weather = spec['weather']
    if 'side_cond' in spec:
        side, cond = spec['side_cond']
        env.side_condition[side][cond] = 5

    if kind == 'item_in_force':
        return {'item': queries.item_in_force(user, env, target)}
    if kind == 'can_lose_item':
        return {'can_lose': bool(user.can_lose_item())}
    if kind == 'imm_ground':
        return {'grounded': not bool(imm_ground(user, env))}
    if kind == 'imm_poison':
        return {'immune': bool(imm_poison(user))}
    if kind == 'always_hits':
        return {'always_hits': bool(queries.always_hits(user, target))}
    if kind == 'can_choose':
        return {'can_choose': bool(legality.can_choose(user))}
    if kind == 'switch_limit':
        return {'limit': legality.switch_limit(user, env, target)}
    if kind == 'stat_values':
        vals = queries.stat_values(user, env, user.ability, user.item)
        return {'stats': list(vals)}
    if kind == 'weight':
        return {'weight': queries.weight_of(user, user.ability)}
    if kind == 'crit_chance':
        rate, mult = queries.crit_chance(user, target, _move(spec['move']))
        return {'rate': rate, 'mult': mult}
    if kind == 'damage':
        dmg = queries.damage(user, target, _move(spec['move']), env, spec.get('last', False))
        return {
            'stab': dmg.stab,
            'type_buff': dmg.type_buff,
            'other': round(dmg.other, 10),
            'crit_rate': dmg.crit_rate,
            'crit': dmg.crit,
        }
    if kind == 'turned_away':
        res = queries.turned_away(user, target, _move(spec['move']), env, spec.get('always_hit', False))
        if res is None:
            return {'turned_away': None}
        return {
            'why': res.why,
            'ability': res.ability,
            'tells_first': res.tells_first,
            'does': res.does,
            'stat': res.stat,
        }
    if kind == 'accuracy':
        acc = queries.accuracy(user, target, _move(spec['move']), env, spec.get('last', False))
        return {'accuracy': None if acc is None else round(acc, 10)}
    if kind == 'priority':
        return {'priority': queries.priority(user, _move(spec['move']))}
    if kind == 'resolve_unaware':
        env.rng = _Rng(1)
        user.turn = True
        utils = Utils(log)
        before_hp = target.HP
        utils.resolve_move(user, target, _move(spec['move']), env, seats, last=False)
        return {'user_atk': user.Atk, 'damage_taken': before_hp - target.HP}
    raise ValueError('unknown kind %r' % (kind,))


CASES = (
    # item_in_force: Klutz & Unnerve
    ('klutz-blocks-item', 'item_in_force', {'user': {'ability': 'Klutz', 'item': 'Leftovers'}}),
    ('normal-keeps-item', 'item_in_force', {'user': {'ability': 'Swift Swim', 'item': 'Leftovers'}}),
    ('unnerve-self-berry', 'item_in_force', {'user': {'ability': 'Unnerve', 'item': 'Sitrus Berry'}}),
    ('unnerve-foe-berry', 'item_in_force', {'user': {'ability': 'Swift Swim', 'item': 'Sitrus Berry'},
                                            'target': {'ability': 'Unnerve'}}),
    ('unnerve-foe-non-berry', 'item_in_force', {'user': {'ability': 'Swift Swim', 'item': 'Leftovers'},
                                                'target': {'ability': 'Unnerve'}}),
    # keep_item: Sticky Hold
    ('sticky-hold-keeps', 'can_lose_item', {'user': {'ability': 'Sticky Hold', 'item': 'Leftovers'}}),
    ('normal-can-lose', 'can_lose_item', {'user': {'ability': 'Swift Swim', 'item': 'Leftovers'}}),
    # grounded & poison_immunity: Levitate & Immunity
    ('levitate-off-ground', 'imm_ground', {'user': {'ability': 'Levitate', 'attr': ['Water']}}),
    ('normal-on-ground', 'imm_ground', {'user': {'ability': 'Swift Swim', 'attr': ['Water']}}),
    ('immunity-blocks-poison', 'imm_poison', {'user': {'ability': 'Immunity', 'attr': ['Normal']}}),
    ('normal-takes-poison', 'imm_poison', {'user': {'ability': 'Swift Swim', 'attr': ['Normal']}}),
    # always_hits: No Guard
    ('no-guard-user', 'always_hits', {'user': {'ability': 'No Guard'}, 'target': {'ability': 'Swift Swim'}}),
    ('no-guard-target', 'always_hits', {'user': {'ability': 'Swift Swim'}, 'target': {'ability': 'No Guard'}}),
    ('no-guard-neither', 'always_hits', {'user': {'ability': 'Swift Swim'}, 'target': {'ability': 'Swift Swim'}}),
    # legality: Truant, Magnet Pull, Arena Trap
    ('truant-loafs', 'can_choose', {'user': {'ability': 'Truant', 'truant_loaf': True}}),
    ('truant-ready', 'can_choose', {'user': {'ability': 'Truant', 'truant_loaf': False}}),
    ('magnet-pull-traps-steel', 'switch_limit', {'user': {'item': None, 'attr': ['Steel']},
                                                 'target': {'ability': 'Magnet Pull', 'attr': ['Rock']}}),
    ('magnet-pull-non-steel', 'switch_limit', {'user': {'item': None, 'attr': ['Water']},
                                               'target': {'ability': 'Magnet Pull', 'attr': ['Steel']}}),
    ('arena-trap-grounded', 'switch_limit', {'user': {'item': None, 'attr': ['Ground']},
                                             'target': {'ability': 'Arena Trap', 'attr': ['Flying']}}),
    ('arena-trap-flying', 'switch_limit', {'user': {'item': None, 'attr': ['Flying']},
                                           'target': {'ability': 'Arena Trap', 'attr': ['Ground']}}),
    # stats & paralysis_speed
    ('defeatist-low-hp', 'stat_values', {'user': {'ability': 'Defeatist', 'hp_frac': 0.5}}),
    ('defeatist-high-hp', 'stat_values', {'user': {'ability': 'Defeatist', 'hp_frac': 0.9}}),
    ('huge-power', 'stat_values', {'user': {'ability': 'Huge Power'}}),
    ('pure-power', 'stat_values', {'user': {'ability': 'Pure Power'}}),
    ('guts-burned-stat', 'stat_values', {'user': {'ability': 'Guts', 'status': 'brn'}}),
    ('guts-healthy-stat', 'stat_values', {'user': {'ability': 'Guts'}}),
    ('marvel-scale-status', 'stat_values', {'user': {'ability': 'Marvel Scale', 'status': 'brn'}}),
    ('marvel-scale-healthy', 'stat_values', {'user': {'ability': 'Marvel Scale'}}),
    ('quick-feet-burned', 'stat_values', {'user': {'ability': 'Quick Feet', 'status': 'brn'}}),
    ('quick-feet-paralyzed', 'stat_values', {'user': {'ability': 'Quick Feet', 'status': 'par'}}),
    ('normal-paralyzed', 'stat_values', {'user': {'ability': 'Swift Swim', 'status': 'par'}}),
    ('tangled-feet-confused', 'stat_values', {'user': {'ability': 'Tangled Feet', 'confusion': 2}}),
    ('tangled-feet-clear', 'stat_values', {'user': {'ability': 'Tangled Feet', 'confusion': 0}}),
    # weight
    ('heavy-metal', 'weight', {'user': {'ability': 'Heavy Metal'}}),
    ('light-metal', 'weight', {'user': {'ability': 'Light Metal'}}),
    ('normal-weight', 'weight', {'user': {'ability': 'Swift Swim'}}),
    # crit_chance: Super Luck, Merciless, Sniper
    ('super-luck', 'crit_chance', {'user': {'ability': 'Super Luck'}, 'move': 'tackle'}),
    ('merciless-psn', 'crit_chance', {'user': {'ability': 'Merciless'}, 'target': {'status': 'psn'}, 'move': 'tackle'}),
    ('merciless-tox', 'crit_chance', {'user': {'ability': 'Merciless'}, 'target': {'status': 'tox'}, 'move': 'tackle'}),
    ('merciless-healthy', 'crit_chance', {'user': {'ability': 'Merciless'}, 'move': 'tackle'}),
    ('sniper', 'crit_chance', {'user': {'ability': 'Sniper'}, 'move': 'tackle'}),
    # damage: STAB, ignore_burn_damage_penalty, offensive_damage_early
    ('adaptability-stab', 'damage', {'user': {'ability': 'Adaptability', 'attr': ['Water']}, 'move': 'surf'}),
    ('adaptability-non-stab', 'damage', {'user': {'ability': 'Adaptability', 'attr': ['Water']}, 'move': 'tackle'}),
    ('guts-ignores-burn', 'damage', {'user': {'ability': 'Guts', 'status': 'brn'}, 'move': 'tackle'}),
    ('normal-burned-penalty', 'damage', {'user': {'ability': 'Swift Swim', 'status': 'brn'}, 'move': 'tackle'}),
    ('sheer-force-secondary', 'damage', {'user': {'ability': 'Sheer Force'}, 'move': 'scald'}),
    ('sheer-force-secondaries', 'damage', {'user': {'ability': 'Sheer Force'}, 'move': 'triattack'}),
    ('sheer-force-none', 'damage', {'user': {'ability': 'Sheer Force'}, 'move': 'tackle'}),
    ('flare-boost-special', 'damage', {'user': {'ability': 'Flare Boost', 'status': 'brn'}, 'move': 'scald'}),
    ('flare-boost-physical', 'damage', {'user': {'ability': 'Flare Boost', 'status': 'brn'}, 'move': 'tackle'}),
    ('toxic-boost-psn', 'damage', {'user': {'ability': 'Toxic Boost', 'status': 'psn'}, 'move': 'tackle'}),
    ('toxic-boost-tox', 'damage', {'user': {'ability': 'Toxic Boost', 'status': 'tox'}, 'move': 'tackle'}),
    ('toxic-boost-special', 'damage', {'user': {'ability': 'Toxic Boost', 'status': 'psn'}, 'move': 'scald'}),
    ('flash-fire-boosted', 'damage', {'user': {'ability': 'Flash Fire', 'flash_fire': True}, 'move': 'flamethrower'}),
    ('flash-fire-unboosted', 'damage', {'user': {'ability': 'Flash Fire', 'flash_fire': False}, 'move': 'flamethrower'}),
    ('mega-launcher-pulse', 'damage', {'user': {'ability': 'Mega Launcher'}, 'move': 'waterpulse'}),
    ('mega-launcher-other', 'damage', {'user': {'ability': 'Mega Launcher'}, 'move': 'surf'}),
    ('analytic-last', 'damage', {'user': {'ability': 'Analytic'}, 'move': 'tackle', 'last': True}),
    ('analytic-first', 'damage', {'user': {'ability': 'Analytic'}, 'move': 'tackle', 'last': False}),
    ('blaze-pinch', 'damage', {'user': {'ability': 'Blaze', 'hp': 1}, 'move': 'flamethrower'}),
    ('blaze-full', 'damage', {'user': {'ability': 'Blaze'}, 'move': 'flamethrower'}),
    ('overgrow-pinch', 'damage', {'user': {'ability': 'Overgrow', 'hp': 1}, 'move': 'energyball'}),
    ('torrent-pinch', 'damage', {'user': {'ability': 'Torrent', 'hp': 1}, 'move': 'surf'}),
    ('swarm-pinch', 'damage', {'user': {'ability': 'Swarm', 'hp': 1}, 'move': 'bugbuzz'}),
    # damage_aura
    ('dark-aura-user', 'damage', {'user': {'ability': 'Dark Aura'}, 'move': 'darkpulse'}),
    ('dark-aura-target', 'damage', {'target': {'ability': 'Dark Aura'}, 'move': 'darkpulse'}),
    ('dark-aura-both', 'damage', {'user': {'ability': 'Dark Aura'}, 'target': {'ability': 'Dark Aura'},
                                  'move': 'darkpulse'}),
    ('fairy-aura-user', 'damage', {'user': {'ability': 'Fairy Aura'}, 'move': 'moonblast'}),
    ('fairy-aura-target', 'damage', {'target': {'ability': 'Fairy Aura'}, 'move': 'moonblast'}),
    # offensive_damage_late
    ('iron-fist-punch', 'damage', {'user': {'ability': 'Iron Fist'}, 'move': 'firepunch'}),
    ('iron-fist-sucker-punch', 'damage', {'user': {'ability': 'Iron Fist'}, 'move': 'suckerpunch'}),
    ('neuroforce-se', 'damage', {'user': {'ability': 'Neuroforce'}, 'target': {'attr': ['Water']},
                                 'move': 'thunderbolt'}),
    ('neuroforce-neutral', 'damage', {'user': {'ability': 'Neuroforce'}, 'target': {'attr': ['Normal']},
                                      'move': 'thunderbolt'}),
    ('reckless-recoil-flag', 'damage', {'user': {'ability': 'Reckless'}, 'move': '_recoil_flag'}),
    ('reckless-double-edge-no-flag', 'damage', {'user': {'ability': 'Reckless'}, 'move': 'doubleedge'}),
    ('reckless-non-recoil', 'damage', {'user': {'ability': 'Reckless'}, 'move': 'tackle'}),
    ('rivalry-same', 'damage', {'user': {'ability': 'Rivalry', 'gender': 'M'}, 'target': {'gender': 'M'},
                                'move': 'tackle'}),
    ('rivalry-diff', 'damage', {'user': {'ability': 'Rivalry', 'gender': 'M'}, 'target': {'gender': 'F'},
                                'move': 'tackle'}),
    ('rivalry-genderless', 'damage', {'user': {'ability': 'Rivalry', 'gender': ''}, 'target': {'gender': 'M'},
                                      'move': 'tackle'}),
    ('sand-force-enum', 'damage', {'user': {'ability': 'Sand Force'}, 'weather': Weather.Sandstorm,
                                   'move': 'earthquake'}),
    ('sand-force-string-issue54', 'damage', {'user': {'ability': 'Sand Force'}, 'weather': 'Sandstorm',
                                             'move': 'earthquake'}),
    ('strong-jaw-bite', 'damage', {'user': {'ability': 'Strong Jaw'}, 'move': 'crunch'}),
    ('strong-jaw-other', 'damage', {'user': {'ability': 'Strong Jaw'}, 'move': 'tackle'}),
    ('technician-low', 'damage', {'user': {'ability': 'Technician'}, 'move': 'tackle'}),
    ('technician-high', 'damage', {'user': {'ability': 'Technician'}, 'move': 'surf'}),
    ('tinted-lens-resisted', 'damage', {'user': {'ability': 'Tinted Lens'}, 'target': {'attr': ['Water']},
                                        'move': 'surf'}),
    ('tinted-lens-neutral', 'damage', {'user': {'ability': 'Tinted Lens'}, 'target': {'attr': ['Normal']},
                                       'move': 'surf'}),
    ('tough-claws-contact', 'damage', {'user': {'ability': 'Tough Claws'}, 'move': 'tackle'}),
    ('tough-claws-non-contact', 'damage', {'user': {'ability': 'Tough Claws'}, 'move': 'surf'}),
    ('water-bubble-offense', 'damage', {'user': {'ability': 'Water Bubble'}, 'move': 'surf'}),
    # defensive_damage & bypass_substitute (Infiltrator on screens)
    ('fluffy-fire-contact', 'damage', {'target': {'ability': 'Fluffy'}, 'move': 'firepunch'}),
    ('fluffy-fire-non-contact', 'damage', {'target': {'ability': 'Fluffy'}, 'move': 'flamethrower'}),
    ('fluffy-contact', 'damage', {'target': {'ability': 'Fluffy'}, 'move': 'tackle'}),
    ('thick-fat-fire', 'damage', {'target': {'ability': 'Thick Fat'}, 'move': 'flamethrower'}),
    ('thick-fat-ice', 'damage', {'target': {'ability': 'Thick Fat'}, 'move': 'icebeam'}),
    ('water-bubble-defense', 'damage', {'target': {'ability': 'Water Bubble'}, 'move': 'flamethrower'}),
    ('heatproof-fire', 'damage', {'target': {'ability': 'Heatproof'}, 'move': 'flamethrower'}),
    ('dry-skin-fire', 'damage', {'target': {'ability': 'Dry Skin'}, 'move': 'flamethrower'}),
    ('prism-armor-se', 'damage', {'target': {'ability': 'Prism Armor', 'attr': ['Water']}, 'move': 'thunderbolt'}),
    ('filter-se', 'damage', {'target': {'ability': 'Filter', 'attr': ['Water']}, 'move': 'thunderbolt'}),
    ('solid-rock-se', 'damage', {'target': {'ability': 'Solid Rock', 'attr': ['Water']}, 'move': 'thunderbolt'}),
    ('shadow-shield-full', 'damage', {'target': {'ability': 'Shadow Shield'}, 'move': 'tackle'}),
    ('shadow-shield-hurt', 'damage', {'target': {'ability': 'Shadow Shield', 'hp': 1}, 'move': 'tackle'}),
    ('multiscale-full', 'damage', {'target': {'ability': 'Multiscale'}, 'move': 'tackle'}),
    ('multiscale-hurt', 'damage', {'target': {'ability': 'Multiscale', 'hp': 1}, 'move': 'tackle'}),
    ('infiltrator-lightscreen', 'damage', {'user': {'ability': 'Infiltrator'}, 'side_cond': (1, 'lightscreen'),
                                           'move': 'surf'}),
    ('normal-lightscreen', 'damage', {'user': {'ability': 'Swift Swim'}, 'side_cond': (1, 'lightscreen'),
                                      'move': 'surf'}),
    # turned_away: absorb_move, block_by_move_flag, bypass_type_immunity, block_by_effectiveness
    ('water-absorb', 'turned_away', {'target': {'ability': 'Water Absorb'}, 'move': 'surf'}),
    ('dry-skin-water', 'turned_away', {'target': {'ability': 'Dry Skin'}, 'move': 'surf'}),
    ('storm-drain', 'turned_away', {'target': {'ability': 'Storm Drain'}, 'move': 'surf'}),
    ('flash-fire-absorb', 'turned_away', {'target': {'ability': 'Flash Fire'}, 'move': 'flamethrower'}),
    ('lightning-rod', 'turned_away', {'target': {'ability': 'Lightning Rod'}, 'move': 'thunderbolt'}),
    ('motor-drive', 'turned_away', {'target': {'ability': 'Motor Drive'}, 'move': 'thunderbolt'}),
    ('volt-absorb', 'turned_away', {'target': {'ability': 'Volt Absorb'}, 'move': 'thunderbolt'}),
    ('sap-sipper', 'turned_away', {'target': {'ability': 'Sap Sipper'}, 'move': 'energyball'}),
    ('bulletproof', 'turned_away', {'target': {'ability': 'Bulletproof'}, 'move': 'shadowball'}),
    ('soundproof', 'turned_away', {'target': {'ability': 'Soundproof'}, 'move': 'hypervoice'}),
    ('scrappy-hits-ghost', 'turned_away', {'user': {'ability': 'Scrappy'}, 'target': {'attr': ['Ghost']},
                                           'move': 'tackle'}),
    ('normal-blocked-by-ghost', 'turned_away', {'user': {'ability': 'Swift Swim'}, 'target': {'attr': ['Ghost']},
                                                'move': 'tackle'}),
    ('wonder-guard-blocks', 'turned_away', {'target': {'ability': 'Wonder Guard', 'attr': ['Water']}, 'move': 'tackle'}),
    ('wonder-guard-allows-se', 'turned_away', {'target': {'ability': 'Wonder Guard', 'attr': ['Water']},
                                               'move': 'thunderbolt'}),
    # accuracy: Victory Star, Compound Eyes, Wonder Skin, Hustle
    ('victory-star', 'accuracy', {'user': {'ability': 'Victory Star'}, 'move': 'hydropump'}),
    ('compound-eyes', 'accuracy', {'user': {'ability': 'Compound Eyes'}, 'move': 'hydropump'}),
    ('wonder-skin-status', 'accuracy', {'target': {'ability': 'Wonder Skin'}, 'move': 'toxic'}),
    ('wonder-skin-attack', 'accuracy', {'target': {'ability': 'Wonder Skin'}, 'move': 'hydropump'}),
    ('hustle-physical', 'accuracy', {'user': {'ability': 'Hustle'}, 'move': 'rockslide'}),
    ('hustle-special', 'accuracy', {'user': {'ability': 'Hustle'}, 'move': 'hydropump'}),
    # priority: Prankster, Triage, Gale Wings
    ('prankster-status', 'priority', {'user': {'ability': 'Prankster'}, 'move': 'toxic'}),
    ('prankster-attack', 'priority', {'user': {'ability': 'Prankster'}, 'move': 'tackle'}),
    ('triage-heal', 'priority', {'user': {'ability': 'Triage'}, 'move': 'recover'}),
    ('triage-other', 'priority', {'user': {'ability': 'Triage'}, 'move': 'tackle'}),
    ('gale-wings-full', 'priority', {'user': {'ability': 'Gale Wings'}, 'move': 'bravebird'}),
    ('gale-wings-hurt', 'priority', {'user': {'ability': 'Gale Wings', 'hp': 1}, 'move': 'bravebird'}),
    # resolve_move line 406: Unaware on defender
    ('resolve-target-unaware', 'resolve_unaware', {'user': {'ability': 'Swift Swim', 'atk_lv': 4},
                                                   'target': {'ability': 'Unaware'}, 'move': 'tackle'}),
    ('resolve-target-normal', 'resolve_unaware', {'user': {'ability': 'Swift Swim', 'atk_lv': 4},
                                                  'target': {'ability': 'Swift Swim'}, 'move': 'tackle'}),
)


def record_all():
    return {name: _run_case(kind, spec) for name, kind, spec in CASES}


class QueryAbilityCharacteristics(unittest.TestCase):
    def test_matches_recorded_query_behavior(self):
        with gzip.open(FIXTURE, 'rt', encoding='utf-8') as handle:
            expected = json.load(handle)
        self.assertEqual(set(expected), {name for name, _, _ in CASES})
        for name, kind, spec in CASES:
            with self.subTest(case=name):
                self.assertEqual(_run_case(kind, spec), expected[name])


if __name__ == '__main__':
    unittest.main()
