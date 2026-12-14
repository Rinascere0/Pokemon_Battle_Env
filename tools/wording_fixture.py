#!/usr/bin/env python3
"""The fixture of the wording of the battle window: what ``ui/format.py`` and the key functions of ``lib/functions.py``
answer for the cases the page's port of them was checked with.

Until batch 4h of the refactor (2026-12-10) the page worked its wording out itself, with a port of ``ui/format.py``
in ``web/format.js``, and ``FormattingTests`` of ``tests/test_web_client_js.py`` ran both on the cases held here --
by hand (what is on a Pokémon, on the field and on a side; the prompt by every phase; the name tag; the hover texts;
the keys; whole numbers), among them malformed states and the other side's counts under the information contract.
Since the batch the server works the page's view models out with the presenter and these functions, the port is
gone, and what the functions answered for the cases is kept as a fixture: ``tests/wording_cases.json.gz``, which
``WordingCases`` of ``tests/test_ui_presenter.py`` compares them with again.

    python tools/wording_fixture.py make            # writes the fixture from what the tree answers now, and says how much

The fixture committed by batch 4h was made on 2026-12-11.  ``answers`` takes the builder of a Pokémon because the
tests have one of their own (``_pkm`` of tests/test_ui_presenter.py, the shape of ``Game.get_state``): the fixture
made with ``pkm`` here is compared in the tests with what the same cases give with theirs.

It was made again on 2026-12-12, for the redesign of the battle window (docs/plans/BATTLE_UI_DESIGN.md): a stat
stage is a chip that names the stat and then the change with an arrow (``Atk ↑2``, where it was ``+2 Atk``;
``ui.format._pivot_tokens``).  Compared leaf by leaf with the one of batch 4h, 52 leaves differ, the text and the
HTML of the stat tokens in the two families of what is on a Pokémon, and the date of making; nothing else.

One family is not wording: ``state_at``, the field as it is at a point of a beat (``ui/fx_plan.state_at``).  The page
had a function of its own for it (``_stateAt`` of ``web/fx.js``) and ``tests/test_ui_fx_plan.py`` ran both on cases
made by chance; since the batch the page's is gone and what ``state_at`` answers for the cases of a fixed seed is
kept here -- the answers are the page's: put against its function of ``master`` ``8505f45`` on 2026-12-11, 201 of
201 the same -- for that test to compare with.
"""
import gzip
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FIXTURE = os.path.join(ROOT, 'tests', 'wording_cases.json.gz')

# whose counts the other side is told (engine.project.LEFT, the keys of ui.format._VSTATUS_TOLD)
TOLD = ('confusion', 'partiallytrapped', 'attract', 'telekinesis', 'taunt', 'encore', 'disable', 'healblock',
        'embargo', 'magnetrise', 'yawn', 'nightmare', 'uproar')
CASES_ON_A_POKEMON = [
    {},
    {'status': 'brn'}, {'status': 'TOX'}, {'status': 'Par'}, {'status': 'frz'},
    {'status': 'sleep'}, {'status': ''}, {'status': None, 'status_turn': 3},
    {'stat_lv': {'atk': 2, 'def': -1, 'spa': 0, 'spd': 6, 'spe': -6, 'evasion': -1, 'accuracy': 1, 'ct': 2}},
    {'vstatus': {'confusion': 2, 'substitute': 1, 'taunt': 0, 'foo_bar': 1, 'Stockpile': 2,
                 'leechseed': 15.5, 'protect': True}},
    {'status': 'psn', 'stat_lv': {'atk': -2, 'spe': 1}, 'vstatus': {'taunt': 3, 'confusion': 1}},
    {'stat_lv': {'atk': '3', 'def': 2.7, 'spa': -2.7, 'spd': True, 'spe': 'x', 'ct': ' 4 '}},
    {'stat_lv': None, 'vstatus': None},
    {'vstatus': {'confusion': '2'}},
]
CASES_ENVS = [
    {},
    {'weather': {'name': None, 'remain': 0}},
    {'weather': {'name': 'RainDance', 'remain': 5}},
    {'weather': {'name': 'sandstorm', 'remain': 0}},
    {'weather': {'name': 'grassyterrain', 'remain': '3'}, 'terrain': {'name': 'PsychicTerrain', 'remain': 2}},
    {'terrain': {'name': 'nosuchthing', 'remain': 4}},
    {'pseudo_weather': {'trickroom': 3, 'gravity': 0, 'magicroom': '2', 'someother': 1.5}},
    {'weather': {'name': 'hail', 'remain': 7}, 'terrain': {'name': 'mistyterrain', 'remain': 1},
     'pseudo_weather': {'fairylock': 2}},
    {'weather': None, 'terrain': None, 'pseudo_weather': None},
    {'weather': {'name': 'Hail'}},
    {'pseudo_weather': {'<script>': 1}},
]
CASES_SIDES = [
    ({}, {}),
    ({'spikes': 2, 'stealthrock': 1, 'toxicspikes': 1, 'stickyweb': 0}, {}),
    ({'reflect': 5, 'lightscreen': 8, 'auroraveil': '3', 'safeguard': 2, 'mist': 1}, None),
    ({'tailwind': 3, 'luckychant': 4, 'quickguard': 1, 'wideguard': 1, 'matblock': 0, 'craftyshield': True}, {}),
    ({'futurecard': 1, 'spikes': 3, 'wish': 2}, {'wish': {'turn': 2}}),
    ({'unknownthing': 0, 'other': '5'}, {'wish': {'turn': 0}, 'otherslot': {'hp': 12}, 'lit': 'x'}),
    ({'spikes': 2.9}, {}),
]
CASES_HOVERED = [
    {},
    {'status': 'par', 'stat_lv': {'atk': 2, 'def': -1, 'accuracy': 1, 'evasion': -2, 'ct': 0}},
    {'vstatus': {'confusion': 1, 'substitute': 2, 'taunt': 0}, 'alive': False},
    {'ability': 'unrevealed', 'item': 'unrevealed', 'type': [None, 'Electric']},
    {'ability': None, 'item': 'Static <b>', 'type': []},
    {'ability': 'Lightning Rod', 'item': 'Light Ball'},      # told of both: each line ends where the next begins
    {'moves': [{'name': 'unrevealed', 'pp': 0, 'maxpp': 0}, {'name': 'Thunderbolt', 'pp': 15, 'maxpp': 24}]},
    {'hp': 0, 'maxhp': 100, 'atk': 55.5, 'spe': 90.25},
]
PHASES = ['move', 'switch', 'waiting', 'matchmaking', 'won', 'lost', 'over', 'ended', 'replay', 'replay_done',
          'idle', 'nonsense', None]
WORDS = ['Thunderbolt', 'Hidden Power Fire', 'U-turn', 'Dynamax Cannon', "King's Shield", 'Ultra Burst',
         '10,000,000 Volt Thunderbolt', 'Farfetch’d', 'Mr. Mime', 'Ho-Oh', 'Tapu Koko', ' Zygarde-10% ',
         'Nidoran-F', 'a-b_c', '', 'Type: Null', '’’']
ITEMS = ['Mewnium Z', 'Lunalium Z', 'Leftovers', 'Choice Band', ' x ', '', '--', '_a_b_', 'Ábc Z', 'a-b_c',
         '10,000,000 Volt Thunderbolt', 'Charizardite X', 'Mewtwonite Y', 'Electrium Z']
VALUES = [True, False, 3, 2.7, -2.7, 0, 1.5, -0.5, '5', ' 7 ', '+3', '-4', 'abc', None, '', '3.0', '1e3', '  ',
          '0x10', [1]]
MOVES = ('thunderbolt', 'hiddenpowerfire', 'protect')     # with a description; without one; one that cannot miss
STATE_AT_SEED = 20261211
FAMILIES = ('on_a_pokemon', 'on_a_pokemon_of_the_other_side', 'on_the_field', 'on_a_side', 'the_prompt',
            'the_name_tag', 'the_hover_text', 'the_hover_text_of_the_other_side', 'the_hover_text_of_a_move',
            'the_keys', 'whole_numbers', 'state_at')


def pkm(name, belong, **fields):
    """One Pokémon as ``Game.get_state`` describes it (the full, own-side shape; as the tests build one)."""
    one = {
        'name': name, 'id': 0, 'lv': 100, 'type': ['Normal'], 'gender': None, 'nature': None,
        'item': None, 'ability': None, 'weight': 10.0, 'hp': 100, 'maxhp': 100, 'hp_perc': 1.0,
        'atk': 100.0, 'def': 100.0, 'spa': 100.0, 'spd': 100.0, 'spe': 100.0,
        'status': None, 'status_turn': 0,
        'stat_lv': {'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0, 'evasion': 0, 'accuracy': 0, 'ct': 0},
        'alive': True, 'belong': belong, 'is_pivot': False,
        'moves': [{'move_id': i, 'name': n, 'pp': 16, 'maxpp': 16}
                  for i, n in enumerate(('Earthquake', 'Stone Edge', 'U-turn', 'Stealth Rock'))],
        'vstatus': {'substitute': 0},
    }
    one.update(fields)
    return one


def on_a_pokemon(make):
    """The cases of what is on a Pokémon: (as the seat's own, as the other side is told of it)."""
    pkms = [make('Pikachu', 1, **case) for case in CASES_ON_A_POKEMON]
    pkms.append(dict(pkms[0], name='<b> & co', status='<i>psn</i>'))
    told = [dict(one, vstatus=dict(one.get('vstatus') or {}, **{name: 1 for name in TOLD})) for one in pkms]
    return pkms, told


def hovered(make):
    """The cases of the hover text: (the seat's own Pokémon, the other side's: no exact HP, a percentage)."""
    own = [make('Pikachu', 1, **case) for case in CASES_HOVERED]
    for one in own:                     # the engine sends whole stats as ints (Game.get_state)
        for key in ('atk', 'def', 'spa', 'spd', 'spe'):
            if float(one[key]).is_integer():
                one[key] = int(one[key])
    foe = []
    for case in CASES_HOVERED:
        one = make('Raichu', 0, **case)
        del one['hp'], one['maxhp']
        one.update({'hp_perc': 14 / 100, 'ability': 'unrevealed', 'item': 'unrevealed',
                    'moves': [{'name': 'unrevealed', 'pp': 0, 'maxpp': 0},
                              {'name': 'Thunder Wave', 'pp': 56, 'maxpp': 64}]})
        foe.append(one)
    foe[1]['hp_perc'], foe[2]['hp_perc'] = 1 / 3, 5 / 160
    return own, foe


def named_tags(make):
    pkms = [make('Pikachu', 1, gender=g, lv=lv) for g in ('M', 'F', None, '') for lv in (100, 50, 1, None, '')]
    pkms += [dict(make('Mr. Mime', 1), name=None), dict(make('X', 1), name=''), make('Nidoran-F', 1)]
    return pkms


def state_at_cases(seed=STATE_AT_SEED):
    """The cases of the field as it is at a point of a beat: ``[state, the HP items not shown yet, the Pokémon that
    faint later]``, 200 made by chance of a fixed seed and one with no state (as the test had them)."""
    rng = random.Random(seed)

    def state():
        def team():
            return {'pivot': rng.randrange(3), 'pkms': [{'name': 'x', 'alive': rng.random() < 0.8,
                                                        'hp_perc': round(rng.random(), 3)} for _ in range(3)]}
        return {'round': rng.randrange(50), 'my_team': team(), 'foe_team': team(), 'env': {'weather': None}}

    cases = []
    for _ in range(200):
        unapplied = [['hp', rng.choice(['my', 'foe']), rng.randrange(6), round(rng.uniform(-100, 30), 2)]
                     for _ in range(rng.randrange(0, 5))]
        faints = [[rng.choice(['my', 'foe']), rng.randrange(6)] for _ in range(rng.randrange(0, 3))]
        cases.append([state(), unapplied, faints])
    cases.append([None, [['hp', 'my', 0, -10.5]], [['foe', 1]]])
    return cases


def answers(make):
    """``{family: [[case, what the tree answers], ...]}`` over every family, a Pokémon built with ``make``."""
    from data.moves import Moves
    from lib.functions import item_to_key, move_to_key, pkm_to_key
    from ui import format as ui_format
    from ui import fx_plan

    mine, theirs = on_a_pokemon(make)
    own, foe = hovered(make)
    keys = item_to_key, move_to_key, pkm_to_key
    return {
        'on_a_pokemon': [[one, ui_format._pivot_tokens(one)] for one in mine],
        'on_a_pokemon_of_the_other_side': [[one, ui_format._pivot_tokens(one, foe=True)] for one in theirs],
        'on_the_field': [[env, ui_format._field_tokens(env)] for env in CASES_ENVS + [None]],
        'on_a_side': [[list(pair), ui_format._side_tokens(*pair)] for pair in CASES_SIDES],
        'the_prompt': [[[phase, online, round_no], ui_format._turn_prompt(phase, online, round_no)]
                       for phase in PHASES for online in (True, False) for round_no in (None, 0, 7)],
        'the_name_tag': [[one, ui_format._pivot_field_caption_parts(one)] for one in named_tags(make)],
        'the_hover_text': [[one, ui_format.pkm_to_tip(one)] for one in own],
        'the_hover_text_of_the_other_side': [[one, ui_format.pkm_to_tip(one)] for one in foe],
        'the_hover_text_of_a_move': [[key, ui_format.move_to_tip(Moves[key])] for key in MOVES],
        # the case of a key is (which function, the word): 0 item_to_key, 1 move_to_key, 2 pkm_to_key
        'the_keys': [[[kind, word], keys[kind](word)] for kind in range(3)
                     for word in (ITEMS if kind == 0 else WORDS)],
        'whole_numbers': [[value, ui_format._to_int(value)] for value in VALUES],
        'state_at': [[case, fx_plan.state_at(*case)] for case in state_at_cases()],
    }


def plain(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def make(path=FIXTURE):
    """Write the fixture from what the tree answers now; the counts it holds are returned."""
    said = plain(answers(pkm))
    kept = {'made': time.strftime('%Y-%m-%d %H:%M:%S'), 'families': said}
    with gzip.open(path, 'wt', encoding='utf-8') as handle:
        json.dump(kept, handle, ensure_ascii=False, sort_keys=True)
    return {name: len(rows) for name, rows in said.items()}


def read(path=FIXTURE):
    """The families of the fixture: ``{family: [[case, answer], ...]}``."""
    with gzip.open(path, 'rt', encoding='utf-8') as handle:
        return json.load(handle)['families']


def main(argv=None):
    if argv != ['make']:
        print(__doc__.strip().split('\n\n')[-1].strip())
        return 2
    counts = make()
    print('wrote %s: %s' % (FIXTURE, ', '.join('%s %d' % (name, counts[name]) for name in FAMILIES)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
