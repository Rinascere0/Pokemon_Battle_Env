"""Characteristics of query-side held items (stage 5, batch 5e-2), recorded before migration."""

import gzip
import json
from pathlib import Path
import unittest

from data.moves import Moves
from engine import legality, queries
from lib.functions import imm_ground
from tests.test_rules_volatiles import _world


FIXTURE = Path(__file__).with_name('query_items.json.gz')


def _setup_mon(pkm, spec):
    if 'ability' in spec:
        pkm.ability = pkm.current_ability = spec['ability']
    if 'item' in spec:
        pkm.base_item = pkm.item = spec['item']
    if 'attr' in spec:
        pkm.attr = list(spec['attr'])
    if 'can_evo' in spec:
        pkm.can_evo = spec['can_evo']
    if 'metronome' in spec:
        pkm.metronome = spec['metronome']
    if 'choice_move' in spec:
        pkm.choice_move = spec['choice_move']
    if 'moves' in spec:
        pkm.moves = list(spec['moves'])
        pkm.pp = [10] * len(pkm.moves)


def _run_case(kind, spec):
    env, seats, user, target, log, _ = _world()
    _setup_mon(user, spec.get('user', {}))
    _setup_mon(target, spec.get('target', {}))

    if kind == 'move_limits':
        return {'limits': legality.move_limits(user)}
    if kind == 'switch_limit':
        return {'limit': legality.switch_limit(user, env, target)}
    if kind == 'imm_ground':
        return {'grounded': not bool(imm_ground(user, env))}
    if kind == 'stat_values':
        return {'stats': list(queries.stat_values(user, env, user.ability, user.item))}
    if kind == 'crit_chance':
        rate, mult = queries.crit_chance(user, target, Moves[spec['move']])
        return {'rate': rate, 'mult': mult}
    if kind == 'damage':
        dmg = queries.damage(user, target, Moves[spec['move']], env, spec.get('last', False))
        return {
            'type_buff': dmg.type_buff,
            'other': round(dmg.other, 10),
            'spends': [(p.pid, it) for p, it in dmg.spends],
        }
    if kind == 'accuracy':
        acc = queries.accuracy(user, target, Moves[spec['move']], env, spec.get('last', False))
        return {'accuracy': None if acc is None else round(acc, 10)}
    raise ValueError('unknown kind %r' % (kind,))


# One move of each of the 18 types (used to test all 39 type-boosting items & all 17 resist berries).
TYPE_BOOST_CASES = (
    ('flame-plate', 'Flame Plate', 'flamethrower'),
    ('charcoal', 'Charcoal', 'flamethrower'),
    ('meadow-plate', 'Meadow Plate', 'energyball'),
    ('miracle-seed', 'Miracle Seed', 'energyball'),
    ('rose-incense', 'Rose Incense', 'energyball'),
    ('splash-plate', 'Splash Plate', 'surf'),
    ('mystic-water', 'Mystic Water', 'surf'),
    ('sea-incense', 'Sea Incense', 'surf'),
    ('wave-incense', 'Wave Incense', 'surf'),
    ('earth-plate', 'Earth Plate', 'earthquake'),
    ('soft-sand', 'Soft Sand', 'earthquake'),
    ('insect-plate', 'Insect Plate', 'bugbuzz'),
    ('silver-powder', 'Silver Powder', 'bugbuzz'),
    ('icicle-plate', 'Icicle Plate', 'icebeam'),
    ('never-melt-ice', 'Never-Melt Ice', 'icebeam'),
    ('iron-plate', 'Iron Plate', 'flashcannon'),
    ('metal-coat', 'Metal Coat', 'flashcannon'),
    ('fist-plate', 'Fist Plate', 'aurasphere'),
    ('black-belt', 'Black Belt', 'aurasphere'),
    ('mind-plate', 'Mind Plate', 'psychic'),
    ('twisted-spoon', 'Twisted Spoon', 'psychic'),
    ('odd-incense', 'Odd Incense', 'psychic'),
    ('sky-plate', 'Sky Plate', 'airslash'),
    ('sharp-beak', 'Sharp Beak', 'airslash'),
    ('dread-plate', 'Dread Plate', 'darkpulse'),
    ('black-glasses', 'Black Glasses', 'darkpulse'),
    ('spooky-plate', 'Spooky Plate', 'shadowball'),
    ('spell-tag', 'Spell Tag', 'shadowball'),
    ('stone-plate', 'Stone Plate', 'powergem'),
    ('hard-stone', 'Hard Stone', 'powergem'),
    ('rock-incense', 'Rock Incense', 'powergem'),
    ('zap-plate', 'Zap Plate', 'thunderbolt'),
    ('magnet', 'Magnet', 'thunderbolt'),
    ('toxic-plate', 'Toxic Plate', 'sludgebomb'),
    ('poison-barb', 'Poison Barb', 'sludgebomb'),
    ('pixie-plate', 'Pixie Plate', 'moonblast'),
    ('draco-plate', 'Draco Plate', 'dragonpulse'),
    ('dragon-fang', 'Dragon Fang', 'dragonpulse'),
    ('silk-scarf', 'Silk Scarf', 'tackle'),
)

# All 17 ATTR_BERRIES: target type chosen so the move is super-effective (or Normal for Chilan Berry).
# Coba Berry is mapped to Fighting in ATTR_BERRIES (legacy behavior preserved in batch 5e).
RESIST_BERRY_CASES = (
    ('occa-berry', 'Occa Berry', 'flamethrower', ['Grass']),
    ('passho-berry', 'Passho Berry', 'surf', ['Fire']),
    ('wacan-berry', 'Wacan Berry', 'thunderbolt', ['Water']),
    ('rindo-berry', 'Rindo Berry', 'energyball', ['Water']),
    ('yache-berry', 'Yache Berry', 'icebeam', ['Grass']),
    ('chople-berry', 'Chople Berry', 'aurasphere', ['Normal']),
    ('kebia-berry', 'Kebia Berry', 'sludgebomb', ['Grass']),
    ('shuca-berry', 'Shuca Berry', 'earthquake', ['Fire']),
    ('coba-berry-legacy-fighting', 'Coba Berry', 'aurasphere', ['Normal']),
    ('payapa-berry', 'Payapa Berry', 'psychic', ['Poison']),
    ('tanga-berry', 'Tanga Berry', 'bugbuzz', ['Grass']),
    ('charti-berry', 'Charti Berry', 'powergem', ['Fire']),
    ('kasib-berry', 'Kasib Berry', 'shadowball', ['Psychic']),
    ('haban-berry', 'Haban Berry', 'dragonpulse', ['Dragon']),
    ('colbur-berry', 'Colbur Berry', 'darkpulse', ['Psychic']),
    ('babiri-berry', 'Babiri Berry', 'flashcannon', ['Ice']),
    ('chilan-berry', 'Chilan Berry', 'tackle', ['Normal']),
)

CASES = (
    # legality: Choice items & Shed Shell
    ('choice-band-limits', 'move_limits', {'user': {'item': 'Choice Band', 'choice_move': 'Tackle',
                                                    'moves': ['Tackle', 'Splash']}}),
    ('choice-specs-limits', 'move_limits', {'user': {'item': 'Choice Specs', 'choice_move': 'Tackle',
                                                     'moves': ['Tackle', 'Splash']}}),
    ('choice-scarf-limits', 'move_limits', {'user': {'item': 'Choice Scarf', 'choice_move': 'Tackle',
                                                     'moves': ['Tackle', 'Splash']}}),
    ('non-choice-no-limit', 'move_limits', {'user': {'item': 'Leftovers', 'choice_move': 'Tackle',
                                                     'moves': ['Tackle', 'Splash']}}),
    ('shed-shell-escapes-arena-trap', 'switch_limit', {'user': {'item': 'Shed Shell'},
                                                       'target': {'ability': 'Arena Trap', 'attr': ['Ground']}}),
    ('no-shed-shell-trapped', 'switch_limit', {'user': {'item': 'Leftovers'},
                                               'target': {'ability': 'Arena Trap', 'attr': ['Ground']}}),
    # grounded: Air Balloon (pending issue 175: normal string stays grounded)
    ('air-balloon-grounded-issue175', 'imm_ground', {'user': {'item': 'Air Balloon', 'attr': ['Water']}}),
    # stats: Choice Band, Choice Specs, Choice Scarf, Assault Vest, Eviolite
    ('stat-choice-band', 'stat_values', {'user': {'item': 'Choice Band'}}),
    ('stat-choice-specs', 'stat_values', {'user': {'item': 'Choice Specs'}}),
    ('stat-choice-scarf', 'stat_values', {'user': {'item': 'Choice Scarf'}}),
    ('stat-assault-vest', 'stat_values', {'user': {'item': 'Assault Vest'}}),
    ('stat-eviolite-can-evo', 'stat_values', {'user': {'item': 'Eviolite', 'can_evo': True}}),
    ('stat-eviolite-final', 'stat_values', {'user': {'item': 'Eviolite', 'can_evo': False}}),
    # crit_chance: Scope Lens, Razor Claw
    ('scope-lens-crit', 'crit_chance', {'user': {'item': 'Scope Lens'}, 'move': 'tackle'}),
    ('razor-claw-crit', 'crit_chance', {'user': {'item': 'Razor Claw'}, 'move': 'tackle'}),
    ('normal-item-crit', 'crit_chance', {'user': {'item': 'Leftovers'}, 'move': 'tackle'}),
    # offensive_damage_item: 6 general items
    ('muscle-band-physical', 'damage', {'user': {'item': 'Muscle Band'}, 'move': 'tackle'}),
    ('muscle-band-special', 'damage', {'user': {'item': 'Muscle Band'}, 'move': 'surf'}),
    ('wise-glasses-special', 'damage', {'user': {'item': 'Wise Glasses'}, 'move': 'surf'}),
    ('wise-glasses-physical', 'damage', {'user': {'item': 'Wise Glasses'}, 'move': 'tackle'}),
    ('expert-belt-se', 'damage', {'user': {'item': 'Expert Belt'}, 'target': {'attr': ['Water']}, 'move': 'thunderbolt'}),
    ('expert-belt-neutral', 'damage', {'user': {'item': 'Expert Belt'}, 'target': {'attr': ['Normal']},
                                       'move': 'thunderbolt'}),
    ('life-orb-damage', 'damage', {'user': {'item': 'Life Orb'}, 'move': 'tackle'}),
    ('normal-gem-normal', 'damage', {'user': {'item': 'Normal Gem'}, 'move': 'tackle'}),
    ('normal-gem-non-normal', 'damage', {'user': {'item': 'Normal Gem'}, 'move': 'surf'}),
    ('metronome-count-3', 'damage', {'user': {'item': 'Metronome', 'metronome': 3}, 'move': 'tackle'}),
    # resist berry non-trigger boundary
    ('occa-berry-neutral', 'damage', {'target': {'item': 'Occa Berry', 'attr': ['Normal']}, 'move': 'flamethrower'}),
    ('chilan-berry-non-normal', 'damage', {'target': {'item': 'Chilan Berry', 'attr': ['Normal']}, 'move': 'surf'}),
    # accuracy: Wide Lens, Zoom Lens
    ('wide-lens', 'accuracy', {'user': {'item': 'Wide Lens'}, 'move': 'hydropump'}),
    ('zoom-lens-last', 'accuracy', {'user': {'item': 'Zoom Lens'}, 'move': 'hydropump', 'last': True}),
    ('zoom-lens-first', 'accuracy', {'user': {'item': 'Zoom Lens'}, 'move': 'hydropump', 'last': False}),
) + tuple(
    (slug, 'damage', {'user': {'item': item_name}, 'move': move_key})
    for slug, item_name, move_key in TYPE_BOOST_CASES
) + tuple(
    (slug, 'damage', {'target': {'item': item_name, 'attr': target_attr}, 'move': move_key})
    for slug, item_name, move_key, target_attr in RESIST_BERRY_CASES
)


def record_all():
    return {name: json.loads(json.dumps(_run_case(kind, spec))) for name, kind, spec in CASES}


class QueryItemCharacteristics(unittest.TestCase):
    def test_matches_recorded_query_item_behavior(self):
        with gzip.open(FIXTURE, 'rt', encoding='utf-8') as handle:
            expected = json.load(handle)
        self.assertEqual(set(expected), {name for name, _, _ in CASES})
        for name, kind, spec in CASES:
            with self.subTest(case=name):
                self.assertEqual(json.loads(json.dumps(_run_case(kind, spec))), expected[name])

    def test_air_balloon_grounded_identity_contract(self):
        """Air Balloon groundedness triggers only on the shared interned constant (pending issue 175)."""
        from engine.rules import items
        env, _, user, _, _, _ = _world()
        user.attr = ['Water']
        user.base_item = user.item = items.AIR_BALLOON
        self.assertTrue(imm_ground(user, env))


if __name__ == '__main__':
    unittest.main()
