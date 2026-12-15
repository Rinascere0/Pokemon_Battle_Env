"""The queries of the rules (``engine/queries.py``): what the rules ask of a battle is asked there, and
asking changes nothing (stage 2h of the architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_queries -v

What they hold:

* Asking changes nothing: each query is asked of a battle as it stands, with many a move, and the battle
  is the same after it: what the engine keeps, and where the generator is.
* What the queries say, in examples.
* Nothing in ``engine/queries.py`` can tell, draw or write: looked for in the source; and the rules that
  act hold no rule of their own any more.
"""
import ast
import copy
import io
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                                       # noqa: E402
from data.rules.gen7 import DAMAGE_ROLLS, GRASSY_TERRAIN_HALVED, TERRAIN_POWER     # noqa: E402
from engine import queries                                                         # noqa: E402
from engine.events import emit                                                     # noqa: E402
from engine.mon import add_status, boost, damage, heal, use_item                    # noqa: E402
from engine.turn import IN_TURN, LEAD, REPLACE, TURN                               # noqa: E402

from engine.ids import ActionType, Weather, logType
from engine.rules.items import ATTR_BERRIES as attr_berry, MEGA_STONES as mega_stones, MEMORIES as memories, TYPE_PLATES as plates
from engine.rules.moves import CRIT_MOVES as ct_move


from engine.queries import calc_acc_lv, calc_stat_lv, calc_type_buff, gen_z_move, get_attr_fac, get_ct, imm_ground

from engine.utils import Hit, Miss, NoEffect, NoLog, Onhold                           # noqa: E402
from tests.fixtures import quiet                                                   # noqa: E402
import tests.test_engine_turn as flow_tests                                        # noqa: E402

QUERIES = os.path.join(ROOT, 'engine', 'queries.py')
USER = flow_tests._sheet('Mamoswine', 'Leftovers', 'Thick Fat',
                         ['Earthquake', 'Ice Shard', 'Superpower', 'Stealth Rock'], evs='252 HP / 252 Atk')
FOE = flow_tests._sheet('Blissey', 'Leftovers', 'Natural Cure',
                        ['Shadow Ball', 'Soft-Boiled', 'Toxic', 'Protect'], nature='Bold')


def _key(name):
    """The key of a move in the table: its name in lower case, without spaces, hyphens or apostrophes."""
    return name.replace(' ', '').replace('-', '').replace("'", '').lower()


def _unique(moves):
    """``moves`` without a move twice (a move is the table's own dict; it is known by identity)."""
    out = []
    for move in moves:
        if all(move is not kept for kept in out):
            out.append(move)
    return out




# the moves the rules read by hand
NAMED = ['Counter', 'Mirror Coat', 'Night Shade', 'Sonic Boom', 'Endeavor', "Nature's Madness",
         'Guardian of Alola', 'Fissure', 'Knock Off', 'Stored Power', 'Avalanche', 'Revenge', 'Payback',
         'Pursuit', 'Return', 'Water Shuriken', 'Acrobatics', 'Low Kick', 'Grass Knot', 'Heavy Slam',
         'Heat Crash', 'Electro Ball', 'Gyro Ball', 'Rollout', 'Ice Ball', 'Triple Kick', 'Triple Axel',
         'Facade', 'Foul Play', 'Psyshock', 'Flying Press', 'Freeze-Dry', 'Thunder', 'Hurricane', 'Blizzard',
         'Thunder Wave', 'Slash', 'Stone Edge', 'Fire Punch', 'Sucker Punch', 'Quick Attack', 'Protect',
         'Dig', 'Fly', 'Bounce', 'Shadow Force', 'Phantom Force', 'Solar Beam', 'Feint', 'Earthquake',
         'Sleep Powder', 'Will-O-Wisp', 'Toxic', 'Flamethrower', 'Surf', 'Ice Beam', 'Superpower',
         'Shadow Ball', 'Moonblast', 'Close Combat', 'Tackle', 'Brave Bird', 'Thunderbolt', 'Crunch']
# and the first move of the table with every flag and field they read
FEATURED = (
    lambda m: m['flags'] and 'bullet' in m['flags'], lambda m: m['flags'] and 'sound' in m['flags'],
    lambda m: m['flags'] and 'pulse' in m['flags'], lambda m: m['flags'] and 'bite' in m['flags'],
    lambda m: m['flags'] and 'recoil' in m['flags'], lambda m: m['flags'] and 'heal' in m['flags'],
    lambda m: m['flags'] and 'charge' in m['flags'], lambda m: m['flags'] and 'contact' in m['flags'],
    lambda m: 'secondary' in m, lambda m: 'secondaries' in m, lambda m: 'multihit' in m,
    lambda m: 'multiaccuracy' in m, lambda m: m.get('damage') == 'level',
    lambda m: isinstance(m.get('damage'), int), lambda m: 'defensiveCategory' in m,
    lambda m: m.get('category') == 'Status' and m.get('status') == 'brn',
    lambda m: m.get('category') == 'Status' and m.get('status') == 'par',
    lambda m: m.get('category') == 'Status' and m.get('status') in ('psn', 'tox'),
    lambda m: m.get('category') == 'Status' and m.get('type') == 'Grass' and m.get('target') == 'normal',
    lambda m: m.get('accuracy') is True, lambda m: m.get('category') == 'Status' and m.get('accuracy') is True,
    lambda m: m['name'] not in NAMED and m.get('category') != 'Status' and m.get('basePower') == 0,
)
RULE_MOVES = tuple(_unique(
    [Moves[_key(name)] for name in NAMED] + [move for where in FEATURED for move in
                                             [m for m in Moves.values() if where(m)][:1]]))
ALL_MOVES = tuple(Moves.values())
DAMAGING = tuple(move for move in ALL_MOVES if move.get('category') != 'Status' and move.get('basePower'))
# the confusion self-hit has no flags and no accuracy: the rules give it to ``calc_dmg`` and to nothing else
NO_FLAGS = next(move for move in ALL_MOVES if move['flags'] is None)
assert NO_FLAGS['name'] == 'ConfusionHit'
Z_MOVES = (gen_z_move(Moves['tackle']), gen_z_move(Moves['flamethrower']), gen_z_move(Moves['protect']))
# for the order of a turn: a plain move, a move of priority, a status move, one that heals, one that flies


def _of_type(the_type):
    return [move for move in DAMAGING if move['type'] == the_type]


class _Side(object):
    """The pieces of one copy of a battle that the four rules are given, and where what they print is kept."""

    def __init__(self, flow):
        self.flow, self.utils, self.env, self.players = flow, flow.utils, flow.env, flow.players
        self.pkm = [player.get_pivot() for player in flow.players]
        self.team = [pkm for player in flow.players for pkm in player.pkms]
        self.out = io.StringIO()

    def run(self, rule):
        """What ``rule()`` answers and prints, or the error it raises.  (The same error on both sides is
        agreement: a rule's own error is not what this batch is about.)"""
        out = self.out
        out.seek(0)
        out.truncate()
        before = sys.stdout
        sys.stdout = out
        try:
            return out.getvalue(), rule(), None
        except Exception as error:                                          # noqa: BLE001
            return out.getvalue(), None, (type(error).__name__, str(error))
        finally:
            sys.stdout = before


class TwoCopies(object):
    """Two copies of one battle.  The way it was runs on one, the way it is on the other, a call at a time:
    the answer, the error and the text printed must be the same every time, and when all is asked,
    everything the engine keeps must be the same."""

    def __init__(self, test, flow, where):
        self.test, self.where, self.calls = test, where, 0
        self.a, self.b = _Side(flow.clone()), _Side(flow.clone())
        _plain(self.a.flow)
        _plain(self.b.flow)
        mine, its = flow_tests._picture(self.a.flow), flow_tests._picture(self.b.flow)
        if mine != its:
            test.fail('%s: the two copies differ before anything was asked: %s' % (
                where, flow_tests._apart(mine, its)))

    def ask(self, was, is_):
        self.calls += 1
        before, after = self.a.run(was), self.b.run(is_)
        if before != after:
            self.test.fail('%s, call %d: the way it was gave %r, the way it is gives %r' % (
                self.where, self.calls, before, after))

    def done(self):
        mine, its = flow_tests._picture(self.a.flow), flow_tests._picture(self.b.flow)
        if mine != its:
            self.test.fail('%s, after %d calls, the engine keeps different things: %s' % (
                self.where, self.calls, flow_tests._apart(mine, its)))
        return self.calls


def _choices(first, second):
    return [{'type': ActionType.Common, 'item': first}, {'type': ActionType.Common, 'item': second}]


def _arranged(spec):
    """A battle waiting for the moves of its first turn, arranged as ``spec`` says.  ``user`` and ``foe`` are
    what the two on the field are given, attribute by attribute (their ability ``current_ability``, their
    item ``item`` and ``base_item``, their types ``attr``, their status ...); ``stages`` and ``vstatus`` are
    added to their stages and to their volatile statuses; ``hp`` is the part of its HP they have left;
    ``spe`` their raw speed; ``field`` is the weather, the terrain, the pseudo-weathers turned on
    (``pseudo``) and the screens of the foe's side (``side``).  The stats of both are worked out."""
    sheets = spec.get('sheets') or (USER, FOE)
    flow = flow_tests._battle(sheets[0], sheets[1]).flow
    flow_tests._reach(flow, flow_tests.Plan({}), TURN)
    env = flow.env
    field = spec.get('field') or {}
    env.weather, env.terrain = field.get('weather'), field.get('terrain')
    env.neutralizing_gas = field.get('neutralizing_gas', 0)
    for name in field.get('pseudo') or ():
        env.pseudo_weather[name] = 1
    for name in field.get('side') or ():
        env.get_sidecond(flow.players[1].get_pivot())[name] = 3
    for seat in (0, 1):
        pkm, side = flow.players[seat].get_pivot(), spec.get('user' if seat == 0 else 'foe') or {}
        for name, kept in (('stages', 'stat_lv'), ('vstatus', 'vstatus')):
            getattr(pkm, kept).update(side.get(name) or {})
        for name, value in side.items():
            if name == 'spe':
                pkm.stats['spe'] = value
            elif name not in ('stages', 'vstatus', 'hp'):
                setattr(pkm, name, copy.deepcopy(value))
        if 'hp' in side:
            pkm.HP = max(1, int(pkm.maxHP * side['hp']))
    for seat in (0, 1):
        flow.players[seat].get_pivot().calc_stat(env, flow.players[1 - seat].get_pivot())
    return flow


def _plain(flow):
    """In a copy made for a comparison: Future Sight, as the engine keeps it, is written so that two copies
    can be told apart from each other or not.  What a Pokemon keeps of the move aimed at it is keyed by the
    builtin ``round`` and by the Pokemon that aims it (pending issue 24), and the picture of a battle keys
    a dict by the text of its keys: two copies would differ by an address and nothing else.  None of the
    four rules reads it."""
    for player in flow.players:
        for pkm in player.pkms:
            pkm.future = [dict((name, dict(('round', value) if key is round else ('user', value)
                                     for key, value in kept.items())) for name, kept in aimed.items())
                          for aimed in pkm.future]


def _pivots(flow):
    return [player.get_pivot() for player in flow.players]


def _sit(name, user=None, foe=None, field=None, types=(), moves='rule', last=False):
    return dict(name=name, user=user or {}, foe=foe or {}, field=field or {}, types=types, moves=moves, last=last)


def _with_item(item):
    return {'item': item, 'base_item': item}


TYPE_ITEMS = (
    ('Flame Plate', 'Fire'), ('Charcoal', 'Fire'), ('Meadow Plate', 'Grass'), ('Miracle Seed', 'Grass'),
    ('Rose Incense', 'Grass'), ('Splash Plate', 'Water'), ('Mystic Water', 'Water'), ('Sea Incense', 'Water'),
    ('Wave Incense', 'Water'), ('Earth Plate', 'Ground'), ('Soft Sand', 'Ground'), ('Insect Plate', 'Bug'),
    ('Silver Powder', 'Bug'), ('Icicle Plate', 'Ice'), ('Never-Melt Ice', 'Ice'), ('Iron Plate', 'Steel'),
    ('Metal Coat', 'Steel'), ('Fist Plate', 'Fighting'), ('Black Belt', 'Fighting'), ('Mind Plate', 'Psychic'),
    ('Twisted Spoon', 'Psychic'), ('Odd Incense', 'Psychic'), ('Sky Plate', 'Flying'), ('Sharp Beak', 'Flying'),
    ('Dread Plate', 'Dark'), ('Black Glasses', 'Dark'), ('Spooky Plate', 'Ghost'), ('Spell Tag', 'Ghost'),
    ('Stone Plate', 'Rock'), ('Hard Stone', 'Rock'), ('Rock Incense', 'Rock'), ('Zap Plate', 'Electric'),
    ('Magnet', 'Electric'), ('Toxic Plate', 'Poison'), ('Poison Barb', 'Poison'), ('Pixie Plate', 'Fairy'),
    ('Draco Plate', 'Dragon'), ('Dragon Fang', 'Dragon'), ('Silk Scarf', 'Normal'))
# a type that takes twice the damage from every type a berry weakens
WEAK_TO = {'Fire': 'Grass', 'Water': 'Fire', 'Electric': 'Water', 'Grass': 'Water', 'Ice': 'Grass',
           'Fighting': 'Normal', 'Flying': 'Grass', 'Poison': 'Grass', 'Ground': 'Fire', 'Bug': 'Grass', 'Rock': 'Fire',
           'Psychic': 'Psychic',
           'Ghost': 'Psychic', 'Dragon': 'Dragon', 'Dark': 'Psychic', 'Steel': 'Ice', 'Normal': 'Grass'}

SITUATIONS = (
    _sit('as they are'),
    _sit('under half', user={'hp': 0.5}),
    _sit('nearly gone', user={'hp': 0.2}, foe={'hp': 0.2}),
    # ---- the stats
    _sit('Defeatist, under half', user={'current_ability': 'Defeatist', 'hp': 0.5}),
    _sit('Defeatist, over half', user={'current_ability': 'Defeatist', 'hp': 1}),
    _sit('Huge Power', user={'current_ability': 'Huge Power'}),
    _sit('Pure Power', user={'current_ability': 'Pure Power'}),
    _sit('Guts, burned', user={'current_ability': 'Guts', 'status': 'brn'}),
    _sit('Marvel Scale, poisoned', user={'current_ability': 'Marvel Scale', 'status': 'psn'}),
    _sit('Quick Feet, paralysed', user={'current_ability': 'Quick Feet', 'status': 'par'}),
    _sit('Tangled Feet, confused', user={'current_ability': 'Tangled Feet', 'vstatus': {'confusion': 2}}),
    _sit('raised and lowered', user={'stages': {'atk': 2, 'def': -1, 'spa': 1, 'spd': -2, 'spe': 1, 'accuracy': 1,
                                                'evasion': -1, 'ct': 1}},
         foe={'stages': {'atk': 6, 'def': 6, 'spa': -3, 'spd': 0, 'spe': -1, 'accuracy': -2, 'evasion': 2}}),
    _sit('paralysed', user={'status': 'par'}),
    _sit('Choice Band', user=_with_item('Choice Band')),
    _sit('Choice Specs', user=_with_item('Choice Specs')),
    _sit('Choice Scarf', user=_with_item('Choice Scarf')),
    _sit('Assault Vest', user=_with_item('Assault Vest')),
    _sit('Eviolite, one that can evolve', user=dict(_with_item('Eviolite'), can_evo=True)),
    _sit('Eviolite, one that cannot', user=dict(_with_item('Eviolite'), can_evo=False)),
    _sit('Klutz', user=dict(_with_item('Choice Band'), current_ability='Klutz')),
    _sit('Embargo', user=dict(_with_item('Choice Band'), vstatus={'embargo': 1})),
    _sit('a berry under its own Unnerve', user=dict(_with_item('Sitrus Berry'), current_ability='Unnerve')),
    _sit("a berry under the foe's Unnerve", user=_with_item('Sitrus Berry'), foe={'current_ability': 'Unnerve'}),
    _sit('Heavy Metal', user={'current_ability': 'Heavy Metal'}),
    _sit('Light Metal', user={'current_ability': 'Light Metal'}),
    _sit('Unburdened', user={'unburden': True}),
    _sit('Magic Room', field={'pseudo': ['magicroom']}),
    _sit('Wonder Room', field={'pseudo': ['wonderroom']}),
    _sit('in the sun', field={'weather': 'sunnyday'}),
    _sit('in the rain', field={'weather': 'RainDance'}),
    _sit('in a sandstorm', field={'weather': 'Sandstorm'}),
    _sit('in hail', field={'weather': 'hail'}),
    _sit('Solar Power in the sun', user={'current_ability': 'Solar Power'}, field={'weather': 'sunnyday'}),
    _sit('Chlorophyll in the sun', user={'current_ability': 'Chlorophyll'}, field={'weather': 'sunnyday'}),
    _sit('Swift Swim in the rain', user={'current_ability': 'Swift Swim'}, field={'weather': 'RainDance'}),
    _sit('Sand Rush in a sandstorm', user={'current_ability': 'Sand Rush'}, field={'weather': 'Sandstorm'}),
    # the same three with the weather that is theirs not there (no test held that until the mutation checks)
    _sit('Chlorophyll with no sun', user={'current_ability': 'Chlorophyll'}),
    _sit('Swift Swim with no rain', user={'current_ability': 'Swift Swim'}),
    _sit('Sand Rush in the rain', user={'current_ability': 'Sand Rush'}, field={'weather': 'RainDance'}),
    _sit('Slush Rush in hail', user={'current_ability': 'Slush Rush'}, field={'weather': 'hail'}),
    _sit('Snow Cloak in hail', user={'current_ability': 'Snow Cloak'}, field={'weather': 'hail'}),
    _sit('Sand Veil in a sandstorm', user={'current_ability': 'Sand Veil'}, field={'weather': 'Sandstorm'}),
    # ---- what a move is made of
    _sit('Adaptability', user={'current_ability': 'Adaptability', 'attr': ['Ice']}, types=('Ice',)),
    _sit('burned', user={'status': 'brn'}),
    _sit('poisoned, with Facade', user={'status': 'psn'}, moves='named'),
    _sit('Sheer Force', user={'current_ability': 'Sheer Force'}),
    _sit('Flare Boost', user={'current_ability': 'Flare Boost', 'status': 'brn', 'attr': ['Fire']}, types=('Fire',)),
    _sit('Toxic Boost', user={'current_ability': 'Toxic Boost', 'poison': True, 'toxic': False, 'status': 'psn'}),
    _sit('Flash Fire lit', user={'current_ability': 'Flash Fire', 'flash_fire': True}, types=('Fire',)),
    _sit('Mega Launcher', user={'current_ability': 'Mega Launcher'}),
    _sit('Analytic', user={'current_ability': 'Analytic'}, last=True),
    _sit('Blaze', user={'current_ability': 'Blaze', 'hp': 0.3, 'attr': ['Fire']}, types=('Fire',)),
    _sit('Overgrow', user={'current_ability': 'Overgrow', 'hp': 0.3, 'attr': ['Grass']}, types=('Grass',)),
    _sit('Torrent', user={'current_ability': 'Torrent', 'hp': 0.3, 'attr': ['Water']}, types=('Water',)),
    _sit('Swarm', user={'current_ability': 'Swarm', 'hp': 0.3, 'attr': ['Bug']}, types=('Bug',)),
    _sit('Dark Aura', user={'current_ability': 'Dark Aura'}, types=('Dark',)),
    _sit('Fairy Aura on the foe', foe={'current_ability': 'Fairy Aura'}, types=('Fairy',)),
    _sit('Iron Fist', user={'current_ability': 'Iron Fist'}),
    _sit('Neuroforce', user={'current_ability': 'Neuroforce'}),
    _sit('Reckless', user={'current_ability': 'Reckless'}),
    _sit('Rivalry, the same gender', user={'current_ability': 'Rivalry', 'gender': 'F'}, foe={'gender': 'F'}),
    _sit('Rivalry, other genders', user={'current_ability': 'Rivalry', 'gender': 'M'}, foe={'gender': 'F'}),
    _sit('Sand Force in a sandstorm', user={'current_ability': 'Sand Force'}, field={'weather': 'Sandstorm'},
         types=('Rock', 'Steel', 'Ground')),
    _sit('Strong Jaw', user={'current_ability': 'Strong Jaw'}),
    _sit('Technician', user={'current_ability': 'Technician'}),
    _sit('Tinted Lens against Steel', user={'current_ability': 'Tinted Lens'}, foe={'attr': ['Steel']}),
    _sit('Tough Claws', user={'current_ability': 'Tough Claws'}),
    _sit('Water Bubble', user={'current_ability': 'Water Bubble'}, types=('Water',)),
    _sit('Muscle Band', user=_with_item('Muscle Band')),
    _sit('Wise Glasses', user=_with_item('Wise Glasses')),
    _sit('Expert Belt', user=_with_item('Expert Belt')),
    _sit('Life Orb', user=_with_item('Life Orb')),
    _sit('Normal Gem', user=dict(_with_item('Normal Gem'), attr=['Normal']), types=('Normal',)),
    _sit('the item Metronome, the third turn of it', user=dict(_with_item('Metronome'), metronome=3)),
    _sit('Scope Lens', user=_with_item('Scope Lens')),
    _sit('Razor Claw', user=_with_item('Razor Claw')),
    _sit('Super Luck', user={'current_ability': 'Super Luck'}),
    _sit('locked on to a critical hit', user={'vstatus': {'focusenergy': 2}}),
    _sit('Merciless against a poisoned foe', user={'current_ability': 'Merciless'}, foe={'status': 'tox'}),
    _sit('Sniper', user={'current_ability': 'Sniper'}),
    _sit('Stored Power, raised', user={'stages': {'atk': 2, 'spe': 1, 'def': -1}}),
    _sit('Avalanche, having taken a hit', user={'round_dmg': {'Physical': 30, 'Special': 0}}),
    _sit('Payback against one that moved', foe={'used_move': True}, last=True),
    _sit('Pursuit against one about to leave', foe={'to_switch': True}),
    _sit(" Greninja-Ash's Water Shuriken", user={'name': 'Greninja-Ash'}),
    _sit('Acrobatics, holding nothing', user={'item': None, 'base_item': None}),
    _sit('Rollout, the third turn', user={'lock_round': 3}),
    _sit('Triple Kick, the second hit', user={'multi_count': 1}),
    _sit('Counter, having taken a hit', user={'round_dmg': {'Physical': 30, 'Special': 0}}),
    _sit('Mirror Coat, having taken a hit', user={'round_dmg': {'Physical': 0, 'Special': 30}}),
    _sit('Endeavor with less than the foe', user={'hp': 0.5}),
    # ---- the weight and the speed of the two
    _sit('a foe of 5 kg', foe={'base_weight': 5}),
    _sit('a foe of 20 kg', foe={'base_weight': 20}),
    _sit('a foe of 30 kg', foe={'base_weight': 30}),
    _sit('a foe of 60 kg', foe={'base_weight': 60}),
    _sit('a foe of 150 kg', foe={'base_weight': 150}),
    _sit('a foe of 300 kg', foe={'base_weight': 300}),
    _sit('a foe of 150 kg, a user of 330', foe={'base_weight': 150}),
    _sit('a foe of 100 kg, a user of 330', foe={'base_weight': 100}),
    _sit('a foe of 90 kg, a user of 330', foe={'base_weight': 90}),
    _sit('a foe of 70 kg, a user of 330', foe={'base_weight': 70}),
    _sit('a foe of 50 kg, a user of 330', foe={'base_weight': 50}),
    _sit('half as fast as the foe', user={'spe': 100}, foe={'spe': 200}),
    _sit('faster than the foe by little', user={'spe': 100}, foe={'spe': 60}),
    _sit('two and a half times as fast', user={'spe': 100}, foe={'spe': 40}),
    _sit('three and a half times as fast', user={'spe': 100}, foe={'spe': 28}),
    _sit('five times as fast', user={'spe': 100}, foe={'spe': 20}),
    _sit('as fast', user={'spe': 100}, foe={'spe': 100}),
    _sit('as fast, in Trick Room', user={'spe': 100}, foe={'spe': 100}, field={'pseudo': ['trickroom']}),
    _sit('slower, in Trick Room', field={'pseudo': ['trickroom']}),
    # ---- Knock Off
    _sit('the foe holds a Mega Stone', foe=_with_item('Ampharosite')),
    _sit('the foe is an Arceus with a plate', foe=dict(_with_item('Flame Plate'), name='Arceus')),
    _sit('the foe is a Silvally with a memory', foe=dict(_with_item('Fire Memory'), name='Silvally')),
    _sit('the foe holds a Z crystal', foe=_with_item('Normalium Z')),
    _sit('the foe is behind a substitute', foe={'vstatus': {'substitute': 1}}),
    _sit('the foe holds nothing', foe={'item': None, 'base_item': None}),
    # ---- the field
    _sit('psychic terrain', field={'terrain': 'psychicterrain'}, types=('Psychic',)),
    _sit('electric terrain', field={'terrain': 'electricterrain'}, types=('Electric',)),
    _sit('grassy terrain', field={'terrain': 'grassyterrain'}, types=('Grass', 'Ground')),
    _sit('misty terrain', field={'terrain': 'mistyterrain'}, types=('Dragon',)),
    _sit('grassy terrain, the user flies', user={'attr': ['Flying', 'Grass']}, field={'terrain': 'grassyterrain'},
         types=('Grass', 'Ground')),
    _sit('misty terrain, the foe levitates', foe={'current_ability': 'Levitate'}, field={'terrain': 'mistyterrain'},
         types=('Dragon',)),
    _sit('Mud Sport', field={'pseudo': ['mudsport']}, types=('Electric',)),
    _sit('Water Sport', field={'pseudo': ['watersport']}, types=('Fire',)),
    _sit('Light Screen', field={'side': ['lightscreen']}, types=('Ice', 'Psychic')),
    _sit('Reflect', field={'side': ['reflect']}, types=('Ground', 'Fighting')),
    _sit('Aurora Veil', field={'side': ['auroraveil']}, types=('Ground', 'Ice')),
    _sit('behind a screen, an Infiltrator', user={'current_ability': 'Infiltrator'}, field={'side': ['auroraveil']},
         types=('Ground',)),
    _sit('gravity', field={'pseudo': ['gravity']}, foe={'attr': ['Flying']}, types=('Ground',)),
    # ---- the foe
    _sit('Fluffy', foe={'current_ability': 'Fluffy'}, types=('Fire',)),
    _sit('Thick Fat', foe={'current_ability': 'Thick Fat'}, types=('Ice', 'Fire')),
    _sit('Water Bubble on the foe', foe={'current_ability': 'Water Bubble'}, types=('Fire',)),
    _sit('Dry Skin on the foe', foe={'current_ability': 'Dry Skin'}, types=('Fire', 'Water')),
    _sit('Heatproof', foe={'current_ability': 'Heatproof'}, types=('Fire',)),
    _sit('Filter', foe={'current_ability': 'Filter'}),
    _sit('Prism Armor', foe={'current_ability': 'Prism Armor'}),
    _sit('Solid Rock', foe={'current_ability': 'Solid Rock'}),
    _sit('Multiscale', foe={'current_ability': 'Multiscale'}),
    _sit('Shadow Shield', foe={'current_ability': 'Shadow Shield'}),
    _sit('Sturdy against OHKO', foe={'current_ability': 'Sturdy'}, moves='named'),
    _sit('Multiscale, hurt', foe={'current_ability': 'Multiscale', 'hp': 0.5}),
    _sit('Shell Armor', foe={'current_ability': 'Shell Armor'}),
    _sit('Battle Armor', foe={'current_ability': 'Battle Armor'}),
    _sit('Wonder Skin', foe={'current_ability': 'Wonder Skin'}),
    _sit('Wide Lens', user=_with_item('Wide Lens')),
    _sit('Zoom Lens, moving second', user=_with_item('Zoom Lens'), last=True),
    _sit('Victory Star', user={'current_ability': 'Victory Star'}),
    _sit('Compound Eyes', user={'current_ability': 'Compound Eyes'}),
    _sit('Hustle', user={'current_ability': 'Hustle'}),
    # ---- what turns a move away
    _sit('the foe is off the field, digging', foe={'off_field': 'Dig'}),
    _sit('the foe is off the field, flying', foe={'off_field': 'Fly'}),
    _sit('the foe is off the field, bouncing', foe={'off_field': 'Bounce'}),
    _sit('the foe is off the field, vanished', foe={'off_field': 'Shadow Force'}),
    _sit('No Guard', user={'current_ability': 'No Guard'}),
    _sit('No Guard on the foe', foe={'current_ability': 'No Guard'}),
    _sit('locked on', foe={'vstatus': {'lockon': 2}}),
    _sit('locked on, the foe off the field', foe={'vstatus': {'lockon': 2}, 'off_field': 'Dig'}),
    _sit('a Grass type, powder', foe={'attr': ['Grass']}, types=('Grass',)),
    _sit('a Fire type, burned', foe={'attr': ['Fire']}),
    _sit('an Electric type, paralysed', foe={'attr': ['Electric']}),
    _sit('a Poison type, poisoned', foe={'attr': ['Poison']}),
    _sit('a Steel type, poisoned', foe={'attr': ['Steel']}),
    _sit('a Ghost, Thunder Wave as Normal', foe={'attr': ['Ghost']}),
    _sit('a Ground type, Thunder Wave', foe={'attr': ['Ground']}),
    _sit('Water Absorb', foe={'current_ability': 'Water Absorb'}, types=('Water',)),
    _sit('Storm Drain', foe={'current_ability': 'Storm Drain'}, types=('Water',)),
    _sit('Flash Fire on the foe', foe={'current_ability': 'Flash Fire'}, types=('Fire',)),
    _sit('Lightning Rod', foe={'current_ability': 'Lightning Rod'}, types=('Electric',)),
    _sit('Motor Drive', foe={'current_ability': 'Motor Drive'}, types=('Electric',)),
    _sit('Volt Absorb', foe={'current_ability': 'Volt Absorb'}, types=('Electric',)),
    _sit('Sap Sipper', foe={'current_ability': 'Sap Sipper'}, types=('Grass',)),
    _sit('Levitate', foe={'current_ability': 'Levitate'}, types=('Ground',)),
    _sit('a Flying type', foe={'attr': ['Flying']}, types=('Ground',)),
    _sit('a Flying type, knocked down', foe={'attr': ['Flying'], 'vstatus': {'smackdown': 1}}, types=('Ground',)),
    _sit('a Flying type, roosting', foe={'attr': ['Flying'], 'vstatus': {'roost': 1}}, types=('Ground',)),
    _sit('an Air Balloon', foe=_with_item('Air Balloon'), types=('Ground',)),
    _sit('magnetised', foe={'vstatus': {'magnetrise': 1}}, types=('Ground',)),
    _sit('telekinetic', foe={'vstatus': {'telekinesis': 1}}, types=('Ground',)),
    _sit('Bulletproof', foe={'current_ability': 'Bulletproof'}),
    _sit('Soundproof', foe={'current_ability': 'Soundproof'}),
    _sit('a Ghost type', foe={'attr': ['Ghost']}, types=('Normal',)),
    _sit('a Ghost type, Scrappy', user={'current_ability': 'Scrappy'}, foe={'attr': ['Ghost']}, types=('Normal',)),
    _sit('Wonder Guard', foe={'current_ability': 'Wonder Guard'}),
    _sit('Wonder Guard, super effective', foe={'current_ability': 'Wonder Guard'}, types=('Fighting',)),
    _sit('behind a protect', foe={'protect_move': 'Protect', 'vstatus': {'protect': 1}}, moves='protect'),
    _sit('behind King\'s Shield', foe={'protect_move': 'King\'s Shield', 'vstatus': {'kingsshield': 1}},
         moves='protect'),
    _sit('behind a protect, holding a Normal Gem',
         foe={'protect_move': 'Protect', 'vstatus': {'protect': 1}}, user=_with_item('Normal Gem'), moves='protect'),
    # ---- the priority
    _sit('Prankster', user={'current_ability': 'Prankster'}),
    _sit('Triage', user={'current_ability': 'Triage'}),
    _sit('Gale Wings, unhurt', user={'current_ability': 'Gale Wings', 'attr': ['Flying']}, types=('Flying',)),
    _sit('Gale Wings, hurt', user={'current_ability': 'Gale Wings', 'attr': ['Flying'], 'hp': 0.5},
         types=('Flying',)),
)
# an item of a type, with a move of that type
SITUATIONS += tuple(
    _sit('%s, a %s move' % (item, the_type), user=dict(_with_item(item), attr=[the_type]), types=(the_type,),
         moves='type') for item, the_type in TYPE_ITEMS)
# a berry that weakens a move it resists, and a super effective move of that type
SITUATIONS += tuple(
    _sit('the foe holds %s' % berry, user={'attr': [the_type]},
         foe=dict(_with_item(berry), attr=[WEAK_TO[the_type]]), types=(the_type,), moves='type')
    for berry, the_type in attr_berry.items())
SITUATIONS += (
    _sit('the foe holds Occa Berry, hit by Ice', user={'attr': ['Ice']}, foe=_with_item('Occa Berry'),
         types=('Ice',), moves='type'),
    # two rules read what no battle has, and so never run in one (pending issues 54 and 55): Sand Force
    # asks for the sandstorm as a number, and no move is flagged recoil.  A battle is made as they read it.
    _sit('a sandstorm as Sand Force reads it', user={'current_ability': 'Sand Force'},
         field={'weather': Weather.Sandstorm}, types=('Rock', 'Steel', 'Ground')),
    _sit('a move flagged recoil, as Reckless reads it', user={'current_ability': 'Reckless'}, moves='reckless'),
    # R4-b query branches (#126 primal weathers, #186 Neutralizing Gas, Aura Break, Telepathy, Surge Surfer, Corrosion)
    _sit('Neutralizing Gas', field={'neutralizing_gas': 1}, user={'current_ability': 'Huge Power'}),
    _sit('Desolate Land', field={'weather': 'desolateland'}, types=('Water', 'Fire')),
    _sit('Primordial Sea', field={'weather': 'primordialsea'}, types=('Fire', 'Water')),
    _sit('Delta Stream against Flying', field={'weather': 'deltastream'}, foe={'attr': ['Flying']},
         types=('Electric', 'Ice', 'Rock')),
    _sit('Aura Break against Dark Aura', user={'current_ability': 'Dark Aura'}, foe={'current_ability': 'Aura Break'},
         types=('Dark',)),
    _sit('Surge Surfer in Electric Terrain', user={'current_ability': 'Surge Surfer'},
         field={'terrain': 'electricterrain'}),
    _sit('Corrosion against Steel', user={'current_ability': 'Corrosion'}, foe={'attr': ['Steel']}),
    _sit('Telepathy against ally', foe={'current_ability': 'Telepathy', 'pid': 0}, types=('Ground',)),
    # R5 query branches (#84 Thick Club, Soul Dew, Bright Powder; #175 Air Balloon; #195 Knock Off)
    _sit('Thick Club on Marowak-Alola', user=dict(_with_item('Thick Club'), name='Marowak-Alola')),
    _sit('Soul Dew on Latias', user=dict(_with_item('Soul Dew'), name='Latias'), types=('Psychic', 'Dragon')),
    _sit('Bright Powder on foe', foe=_with_item('Bright Powder')),
    _sit('Air Balloon plain string', foe=_with_item('Air Balloon'), types=('Ground',)),
    _sit('Knock Off on Arceus-Fire Plate', foe=dict(_with_item('Flame Plate'), name='Arceus-Fire'), moves='named'),
    _sit('Knock Off on foreign Mega Stone', foe=dict(_with_item('Charizardite X'), name='Snorlax'), moves='named'),
    # R6-a query branches (#36 Struggle, #44 zero-BP moves, #45/#190 crits, #46 ignoreDefensive)
    _sit('Sacred Sword vs boosted Defense', foe={'stages': {'def': 2}}, types=('Fighting',)),
    _sit('Struggle vs Ghost', foe={'attr': ['Ghost']}, moves='r6a'),
    _sit('Crits with negative Atk and positive Def behind Reflect',
         user={'stages': {'atk': -2}}, foe={'stages': {'def': 2}}, field={'side': ('reflect',)}, moves='r6a'),
    # R6-b query branches (#42 Tailwind, #138 Charge / Laser Focus / Bide, #199 Lucky Chant, target=='all')
    _sit('Tailwind on user side', field={'side': ('tailwind',)}),
    _sit('Charge boosting Electric move', user={'vstatus': {'charge': 1}}, types=('Electric',)),
    _sit('Laser Focus guaranteed crit', user={'vstatus': {'laserfocus': 1}}, moves='r6b'),
    _sit('Lucky Chant blocking crits', field={'side': ('luckychant',)}, moves='r6b'),
    _sit('Perish Song and Bide', user={'bide_damage': 50}, moves='r6b'),
)
RECOILING = dict(Moves['bravebird'], flags=dict(Moves['bravebird']['flags'], recoil=1))
MOVES_OF = {'rule': RULE_MOVES + Z_MOVES, 'named': tuple(Moves[_key(name)] for name in NAMED),
            'reckless': (RECOILING,),
            'r6a': tuple(Moves[_key(name)] for name in ('Struggle', 'Sacred Sword', 'Super Fang', 'Flail',
                                                         'Wring Out', 'Punishment', 'Frustration', 'Beat Up',
                                                         'Tackle', 'Foul Play')),
            'r6b': tuple(Moves[_key(name)] for name in ('Perish Song', 'Bide', 'Slash', 'Thunderbolt', 'Tackle')),
            'protect': tuple(Moves[_key(name)] for name in ('Protect', 'Tackle', 'Feint', 'Close Combat', 'Surf'))
            + Z_MOVES, 'type': ()}
ASKED_BY_THE_RULES = ('ability_in_force', 'item_in_force', 'stat_values', 'weight_of', 'fixed_damage', 'power',
                      'crit_chance', 'attack_defense', 'damage', 'always_hits', 'turned_away', 'accuracy',
                      'quicker_of', 'priority', 'order_of')


def _moves_of(situation):
    """The moves a situation is asked with: those its kind names, and every damaging move of its types."""
    moves = list(MOVES_OF[situation['moves']])
    for the_type in situation['types']:
        moves += _of_type(the_type)
    return _unique(moves)


def _asked_everything(flow, moves):
    """Ask every query of ``flow`` as it stands, both ways round, with ``moves``.  A query may raise on a move
    of the table the rules never ask it with (a weight of zero ...): that is not what is looked for here."""
    env, players = flow.env, flow.players
    pkms = _pivots(flow)
    for player in players:
        for pkm in player.pkms:
            try:
                queries.stats(pkm, env, players[1 - pkm.pid].get_pivot())
            except Exception:                                               # noqa: BLE001
                pass
    for seat in (0, 1):
        user, target = pkms[seat], pkms[1 - seat]
        for move in moves:
            try:
                always = queries.always_hits(user, target)
                queries.turned_away(user, target, move, env, always)
                queries.accuracy(user, target, move, env, False)
                queries.damage(user, target, move, env, True)
            except Exception:                                               # noqa: BLE001
                pass
    for x in moves[:6]:
        for y in moves[:6]:
            queries.order_of(pkms, env, _choices(x, y))
    queries.order_of(pkms, env)


class AskingChangesNothing(unittest.TestCase):
    """The queries are asked of a battle as it stands and leave it as it was: nothing the engine keeps, and
    nothing drawn."""

    def _untouched(self, flow, moves, where):
        before = flow_tests._picture(flow)
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            _asked_everything(flow, moves)
        finally:
            sys.stdout = stdout
        self.assertEqual(out.getvalue(), '', where)
        after = flow_tests._picture(flow)
        if before != after:
            self.fail('%s: asking changed %s' % (where, flow_tests._apart(before, after)))

    @quiet
    def test_in_the_situations(self):
        for number, situation in enumerate(SITUATIONS):
            if number % 4:
                continue
            self._untouched(_arranged(situation), _moves_of(situation), situation['name'])

    @quiet
    def test_at_stops_of_battles_of_many_mechanics(self):
        stops, asked = 0, 0
        for sheet_a, sheet_b, moves, kind, steady in flow_tests.BATTERY:
            flow = flow_tests._battle(sheet_a, sheet_b).flow
            if steady:
                flow.env.rng = flow_tests.Steady()
            plan = flow_tests._Showy(moves, kind)
            where = '%s against %s' % (sheet_a.split('\n', 1)[0], sheet_b.split('\n', 1)[0])
            for _ in range(60):
                if flow.pending is None:
                    if flow.done:
                        break
                    flow.next_round()
                stops += 1
                pkms = _pivots(flow)
                if stops % 7 == 0 and all(pkms):
                    self._untouched(flow, pkms[0].move_infos + pkms[1].move_infos + list(RULE_MOVES[:20]), where)
                    asked += 1
                flow_tests._submit(flow, plan)
        self.assertGreaterEqual(asked, 40)


class WhatTheQueriesSay(unittest.TestCase):
    """In examples: what each query answers, and that the rule that acts does with it what it did."""

    @staticmethod
    def _battle(spec=None):
        flow = _arranged(spec or {})
        return flow, _pivots(flow)[0], _pivots(flow)[1]

    @quiet
    def test_the_stats_are_what_calc_stat_keeps(self):
        flow, me, foe = self._battle({'user': {'current_ability': 'Huge Power', 'stages': {'atk': 2}},
                                      'foe': {'current_ability': 'Marvel Scale', 'status': 'psn'}})
        asked = queries.stats(me, flow.env, foe)
        self.assertEqual((asked.ability, asked.item), ('Huge Power', 'Leftovers'))
        self.assertEqual(asked.atk, int(me.stats['atk'] * calc_stat_lv(2) * 2))
        me.calc_stat(flow.env, foe)
        self.assertEqual((asked.ability, asked.item, asked.atk, asked.def_, asked.satk, asked.sdef, asked.spe,
                          asked.eva, asked.acc, asked.weight),
                         (me.ability, me.item, me.Atk, me.Def, me.Satk, me.Sdef, me.Spe, me.Eva, me.Acc, me.weight))
        plain = queries.stats(foe, flow.env, me)
        self.assertEqual(plain.def_, int(foe.stats['def'] * 1.5))
        foe.calc_stat(flow.env, me)
        self.assertEqual((plain.ability, plain.def_, plain.weight), (foe.ability, foe.Def, foe.weight))

    def test_the_ability_and_the_item_in_force(self):
        flow, me, foe = self._battle({'user': dict(_with_item('Choice Band'), current_ability='Klutz')})
        self.assertEqual((queries.ability_in_force(me), queries.item_in_force(me, flow.env, foe)),
                         ('Klutz', None))
        me.current_ability = 'Multiscale'
        self.assertIsNone(queries.ability_in_force(me, moldbreak=True))
        self.assertEqual(queries.ability_in_force(me), 'Multiscale')

    def test_what_a_hit_is_made_of(self):
        flow, me, foe = self._battle()
        asked = queries.damage(me, foe, Moves['earthquake'], flow.env, False)
        self.assertIsNone(asked.fixed)
        self.assertEqual((asked.power, asked.attack, asked.defense, asked.stab, asked.type_buff, asked.other),
                         (100, me.Atk, foe.Def, 1.5, 1, 1))
        self.assertEqual((asked.crit_rate, asked.crit, asked.spends), (1 / 24, 1.5, ()))
        self.assertEqual(asked.roll(1, 0.85), int(asked.before * 1.5 * 0.85))
        self.assertLessEqual(asked.roll(1, 0.85), asked.roll(asked.crit, 1))

    def test_a_fixed_damage_has_no_roll(self):
        flow, me, foe = self._battle()
        env = flow.env
        for name, fixed in (('fissure', foe.HP), ('nightshade', me.lv), ('seismictoss', me.lv),
                            ('sonicboom', 20), ('dragonrage', 40), ('endeavor', foe.HP - me.HP),
                            ('guardianofalola', foe.HP * 3 // 4)):
            asked = queries.damage(me, foe, Moves[name], env, False)
            self.assertEqual((asked.fixed, asked.roll(1.5, 1), asked.roll(1, 0.85)), (fixed, fixed, fixed), name)

    def test_what_a_hit_would_use_up_is_named_and_left_alone(self):
        flow, me, foe = self._battle({'user': dict(_with_item('Normal Gem'), attr=['Normal']),
                                      'foe': _with_item('Chilan Berry')})
        asked = queries.damage(me, foe, Moves['tackle'], flow.env, False)
        self.assertEqual(asked.spends, ((me, 'Normal Gem'), (foe, 'Chilan Berry')))
        self.assertEqual(asked.other, 1.3 * 0.5)
        self.assertEqual((me.item, foe.item, me.used_item, foe.used_item), ('Normal Gem', 'Chilan Berry', None, None))
        flow.utils.calc_dmg(me, foe, Moves['tackle'], flow.env, flow.players, False)     # the rule that acts
        self.assertEqual((me.item, foe.item, me.used_item, foe.used_item), (None, None, 'Normal Gem', 'Chilan Berry'))

    def test_a_berry_weakens_the_move_it_resists_and_no_other(self):
        flow, me, foe = self._battle({'user': {'attr': ['Fire']}, 'foe': dict(_with_item('Occa Berry'), attr=['Grass'])})
        fire = queries.damage(me, foe, Moves['flamethrower'], flow.env, False)
        self.assertEqual((fire.type_buff, fire.other, fire.spends), (2, 0.5, ((foe, 'Occa Berry'),)))
        ice = queries.damage(me, foe, Moves['icebeam'], flow.env, False)
        self.assertEqual((ice.type_buff, ice.other, ice.spends), (2, 1, ()))
        flow, me, foe = self._battle({'user': {'attr': ['Fire']}, 'foe': _with_item('Occa Berry')})
        self.assertEqual(queries.damage(me, foe, Moves['flamethrower'], flow.env, False).spends, ())

    def test_the_chance_of_a_critical_hit(self):
        flow, me, foe = self._battle()
        self.assertEqual(queries.crit_chance(me, foe, Moves['tackle']), (1 / 24, 1.5))
        self.assertEqual(queries.crit_chance(me, foe, Moves['slash']), (1 / 8, 1.5))
        me.vstatus['focusenergy'] = 2
        self.assertEqual(queries.crit_chance(me, foe, Moves['slash']), (1, 1.5))
        me.ability, foe.status = 'Sniper', 'psn'
        self.assertEqual(queries.crit_chance(me, foe, Moves['slash']), (1, 9 / 4))
        me.ability = 'Merciless'
        self.assertEqual(queries.crit_chance(me, foe, Moves['tackle']), (1, 1.5))
        foe.status = None                                   # Merciless is for a poisoned target only
        self.assertEqual(queries.crit_chance(me, foe, Moves['tackle']), (0.5, 1.5))

    def test_why_a_move_cannot_reach(self):
        flow, me, foe = self._battle()
        env = flow.env
        self.assertIsNone(queries.turned_away(me, foe, Moves['surf'], env))
        flow, me, foe = self._battle({'foe': {'current_ability': 'Water Absorb'}})
        away = queries.turned_away(me, foe, Moves['surf'], env)
        self.assertEqual((away.why, away.ability, away.tells_first, away.does, away.stat),
                         ('ability', 'Water Absorb', True, 'heal', None))
        flow, me, foe = self._battle({'foe': {'current_ability': 'Dry Skin'}})
        away = queries.turned_away(me, foe, Moves['surf'], env)
        self.assertEqual((away.ability, away.tells_first, away.does), ('Dry Skin', False, 'heal'))
        flow, me, foe = self._battle({'foe': {'current_ability': 'Levitate'}})
        self.assertEqual(queries.turned_away(me, foe, Moves['earthquake'], env).why, 'ground')
        flow, me, foe = self._battle({'foe': {'attr': ['Ghost']}})
        self.assertEqual(queries.turned_away(me, foe, Moves['tackle'], env).why, 'type')
        flow, me, foe = self._battle({'user': {'current_ability': 'Scrappy'}, 'foe': {'attr': ['Ghost']}})
        self.assertIsNone(queries.turned_away(me, foe, Moves['tackle'], env))
        flow, me, foe = self._battle({'foe': {'off_field': 'Dig'}})
        self.assertEqual(queries.turned_away(me, foe, Moves['surf'], env).why, 'off field')
        self.assertIsNone(queries.turned_away(me, foe, Moves['earthquake'], env))

    @quiet
    def test_told_of_as_it_was(self):
        """The rule does what the reason says and tells of the ability as it did: Water Absorb is told of first,
        then heals; Dry Skin heals first, then is told of."""
        for ability, told_first in (('Water Absorb', True), ('Dry Skin', False)):
            flow, me, foe = self._battle({'foe': {'current_ability': ability}})
            foe.HP -= 60
            hp = foe.HP
            flow.log.reset()
            self.assertEqual(flow.utils.check_useful(flow.env, flow.players, me, foe, Moves['surf'], False), NoEffect)
            names = [event for _, event, _, _, _ in flow.log.turn]
            self.assertGreater(foe.HP, hp)
            self.assertEqual(names.index(ability) < names.index('heal'), told_first, names)

    @quiet
    def test_what_the_ability_does_and_how_much(self):
        """What the ability does about a move it turns away, and how much: one that heals restores a quarter of
        the maximum HP (Water Absorb, Dry Skin under Water, Volt Absorb); one that boosts raises that stage by
        one and no other (Storm Drain and Lightning Rod: Special Attack; Motor Drive: Speed; Sap Sipper:
        Attack); Flash Fire is lit.  Nothing else changes.  (No test held the amount until the mutation
        checks: one that made the heal a half of the maximum HP was noticed by the records only.)"""
        heals = ('Water Absorb', 'Dry Skin', 'Volt Absorb')
        for ability, move, stage in (('Water Absorb', 'surf', None), ('Dry Skin', 'surf', None),
                                     ('Volt Absorb', 'thunderbolt', None), ('Storm Drain', 'surf', 'spa'),
                                     ('Lightning Rod', 'thunderbolt', 'spa'), ('Motor Drive', 'thunderbolt', 'spe'),
                                     ('Sap Sipper', 'energyball', 'atk'), ('Flash Fire', 'flamethrower', None)):
            flow, me, foe = self._battle({'foe': {'current_ability': ability}})
            foe.HP -= foe.maxHP // 2
            hp, stages, lit = foe.HP, dict(foe.stat_lv), foe.flash_fire
            self.assertFalse(lit, ability)
            answer = flow.utils.check_useful(flow.env, flow.players, me, foe, Moves[move], False)
            self.assertEqual((answer, foe.flash_fire), (NoEffect, ability == 'Flash Fire'), ability)
            self.assertEqual(foe.HP - hp, int(foe.maxHP / 4) if ability in heals else 0, ability)
            self.assertEqual({name: foe.stat_lv[name] - stages[name] for name in stages},
                             {name: int(name == stage) for name in stages}, ability)

    @quiet
    def test_no_guard_cannot_miss_and_misses_all_the_same(self):
        """``always_hits`` says the move cannot miss, and ``check_useful`` now returns ``Hit`` (pending issues 30 & 40 fixed in R3)."""
        flow, me, foe = self._battle({'user': {'current_ability': 'No Guard'}})
        self.assertTrue(queries.always_hits(me, foe))
        self.assertTrue(queries.always_hits(foe, me))
        self.assertEqual(queries.accuracy(me, foe, Moves['dynamicpunch'], flow.env, False), 0.5)
        answer = flow.utils.check_useful(flow.env, flow.players, me, foe, Moves['dynamicpunch'], False)
        self.assertEqual(answer, Hit)

    def test_the_chance_to_hit(self):
        flow, me, foe = self._battle()
        self.assertIsNone(queries.accuracy(me, foe, Moves['aerialace'], flow.env, False))
        self.assertEqual(queries.accuracy(me, foe, Moves['thunder'], flow.env, False), 0.7)
        flow, me, foe = self._battle({'field': {'weather': 'sunnyday'}})
        self.assertEqual(queries.accuracy(me, foe, Moves['thunder'], flow.env, False), 0.5)
        flow, me, foe = self._battle({'field': {'weather': 'RainDance'}})
        self.assertEqual(queries.accuracy(me, foe, Moves['thunder'], flow.env, False), 1)
        flow, me, foe = self._battle({'user': {'current_ability': 'Compound Eyes'}})
        self.assertAlmostEqual(queries.accuracy(me, foe, Moves['thunder'], flow.env, False), 0.7 * 1.3)

    @quiet
    def test_who_goes_first(self):
        flow, me, foe = self._battle({'user': {'spe': 200}, 'foe': {'spe': 100}})
        env, pkms = flow.env, [me, foe]
        self.assertEqual(queries.quicker_of(me, foe), 0)
        self.assertEqual(queries.quicker_of(foe, me), 1)
        self.assertEqual(queries.order_of(pkms, env), 0)
        self.assertEqual(queries.order_of(pkms, env, _choices(Moves['tackle'], Moves['quickattack'])), 1)
        self.assertEqual(queries.order_of(pkms, env, _choices(Moves['tackle'], Moves['tackle'])), 0)
        switching = [{'type': ActionType.Switch, 'item': 1}, {'type': ActionType.Common, 'item': Moves['quickattack']}]
        self.assertEqual(queries.order_of(pkms, env, switching), 1)
        env.pseudo_weather['trickroom'] = 1
        self.assertEqual(queries.order_of(pkms, env), 1)
        self.assertEqual(queries.order_of(pkms, env, _choices(Moves['tackle'], Moves['quickattack'])), 1)
        env.pseudo_weather['trickroom'] = 0
        flow, me, foe = self._battle({'user': {'spe': 100}, 'foe': {'spe': 100}})
        pkms, env = [me, foe], flow.env
        self.assertIsNone(queries.quicker_of(me, foe))
        self.assertIsNone(queries.order_of(pkms, env))
        self.assertEqual(queries.order_of(pkms, env, _choices(Moves['quickattack'], Moves['tackle'])), 0)
        self.assertEqual(queries.order_of(pkms, env, _choices(Moves['tackle'], Moves['quickattack'])), 1)
        # the rule that acts draws the coin of every tie, as it always did (Quick Attack decides here, and
        # the coin is drawn all the same)
        state = env.rng.getstate()
        self.assertEqual(flow.utils.check_prior(env, pkms, _choices(Moves['quickattack'], Moves['tackle'])), 0)
        self.assertNotEqual(env.rng.getstate(), state)
        self.assertIn(flow.utils.check_prior(env, pkms), (0, 1))
        # and draws nothing when the speeds differ
        flow, me, foe = self._battle({'user': {'spe': 200}, 'foe': {'spe': 100}})
        env, pkms, state = flow.env, [me, foe], flow.env.rng.getstate()
        self.assertEqual(flow.utils.check_prior(env, pkms, _choices(Moves['tackle'], Moves['quickattack'])), 1)
        self.assertEqual(flow.utils.check_prior(env, pkms, switching), 1)          # a switch against Quick Attack
        self.assertEqual(flow.utils.check_prior(env, pkms), 0)
        self.assertEqual(env.rng.getstate(), state)

    def test_the_priority_of_a_move_as_its_user_makes_it(self):
        flow, me, foe = self._battle()
        self.assertEqual(queries.priority(me, Moves['protect']), 4)
        self.assertEqual(queries.priority(me, Moves['toxic']), 0)
        me.ability = 'Prankster'                             # the query reads the ability in force
        self.assertEqual(queries.priority(me, Moves['toxic']), 1)
        self.assertEqual(queries.priority(me, Moves['protect']), 5)
        me.ability = 'Triage'
        self.assertEqual(queries.priority(me, Moves['softboiled']), 3)
        me.ability, me.attr = 'Gale Wings', ['Flying']
        self.assertEqual(queries.priority(me, Moves['bravebird']), 1)
        me.HP -= 1
        self.assertEqual(queries.priority(me, Moves['bravebird']), 0)


class TheQueriesCannotTouchAnything(unittest.TestCase):
    """The shape of the code: the queries import nothing that can act, tell no log, draw nothing, write
    nothing; and the rules that act hold no rule of their own any more."""

    @staticmethod
    def _tree(path):
        return ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())

    def test_it_imports_the_tables_and_the_helpers_only(self):
        """``engine.ids``, the data tables (``data.moves``, ``data.stats``, ``data.derived``, ``data.rules.gen7``),
        the declaration tables of the rule layer (``engine.rules.moves``, ``engine.rules.items``) and
        ``engine.hooks`` (the registries of the rule layer, which answer what a state of the field does since
        batch 5b of stage 5), plus the stdlib ``copy``, at the top of the module and nowhere else: nothing of
        ``main``, nothing of the other engines (not ``engine.events``, which is the door to the log), nothing
        that draws."""
        tree = self._tree('engine/queries.py')
        modules = {'%s.%s' % (node.module, alias.name) if node.module == 'engine' else node.module
                   for node in tree.body if isinstance(node, ast.ImportFrom) for alias in node.names}
        modules |= {alias.name for node in tree.body if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(modules, {'copy', 'data.derived', 'data.moves', 'data.rules.gen7', 'data.stats',
                                   'engine.hooks', 'engine.ids', 'engine.rules.items', 'engine.rules.moves'})
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.assertIn(node, tree.body, node.lineno)

    def test_nothing_in_it_tells_draws_or_writes(self):
        """No ``emit``, no ``print``, no ``random``; no field's generator or outlet is looked at.  In the
        queries the rules ask nothing is written: no attribute, no slot; and they call their own functions,
        the five helpers of ``lib``, the two asks of the field's registry and the builtins only."""
        tree = self._tree('engine/queries.py')
        own = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        helpers = {'calc_type_buff', 'get_attr_fac', 'imm_ground', 'get_ct', 'calc_stat_lv', 'calc_acc_lv'}
        builtins_ = {'int', 'max', 'min', 'tuple', 'bool', 'enumerate', 'zip'}
        asked = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in ASKED_BY_THE_RULES]
        self.assertEqual(len(asked), len(ASKED_BY_THE_RULES))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, ('emit', 'print', 'random'), node.lineno)
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ('rng', 'outlet', 'default_rng', 'default_outlet', 'keeps_events'),
                                 node.lineno)
        for fn in asked:
            given = {arg.arg for arg in fn.args.args}
            for node in ast.walk(fn):
                if isinstance(node, (ast.Assign, ast.AugAssign)):
                    # what is written must be the query's own (a local): nothing of what it is given
                    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                        root = target
                        while isinstance(root, (ast.Attribute, ast.Subscript)):
                            root = root.value
                        if isinstance(root, ast.Attribute) or isinstance(root, ast.Name) and root.id in given:
                            self.fail('%s writes %s, line %d' % (fn.name, ast.unparse(target), node.lineno))
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        self.assertIn(node.func.id, own | classes | helpers | builtins_, (fn.name, node.lineno))
                        continue
                    self.assertIsInstance(node.func, ast.Attribute, (fn.name, node.lineno))
                    on = (ast.unparse(node.func.value), node.func.attr)
                    self.assertIn(on, (('spends', 'append'), ('math', 'pow'),
                                     ('pkm.stats', 'values'), ('pkm.stat_lv', 'values'),
                                     ('user.stat_lv', 'items'), ('hooks', 'ask_field'), ('hooks', 'ask_side'),
                                     ('hooks', 'ask')),
                                  (fn.name, node.lineno))

    def test_the_rules_that_act_hold_no_rule_of_their_own(self):
        """In ``engine/utils.py`` and ``engine/pokemon.py`` none of the abilities and items the queries read is
        compared any more; and the four rules ask the queries.  The abilities that answer to the weather are
        compared by the handlers of the field since batch 5b of stage 5, query-side abilities are registered
        on ``hooks.ABILITY_HOOKS`` since batch 5d-7, and query-side items on ``hooks.ITEM_HOOKS`` since batch 5e-2."""
        items = ('Assault Vest', 'Eviolite', 'Wide Lens', 'Zoom Lens', 'Scope Lens', 'Razor Claw',
                 'Muscle Band', 'Wise Glasses', 'Expert Belt', 'Normal Gem', 'Chilan Berry')
        abilities = ('Adaptability', 'Technician', 'Tinted Lens', 'Tough Claws', 'Sand Force', 'Strong Jaw',
                     'Huge Power', 'Marvel Scale', 'Prankster', 'Triage', 'Gale Wings', 'Compound Eyes',
                     'Victory Star', 'Wonder Skin', 'Hustle', 'Super Luck', 'Merciless', 'Sniper', 'Fluffy',
                     'Heatproof', 'Multiscale', 'Water Absorb', 'Volt Absorb', 'Sap Sipper', 'Bulletproof',
                     'Soundproof', 'Wonder Guard', 'Scrappy', 'Infiltrator', 'Defeatist', 'Heavy Metal',
                     'Light Metal', 'Klutz')
        registered_items = {name for point in queries.hooks.QUERY_POINTS
                            for name in queries.hooks.ITEM_HOOKS[point]}
        registered = {name for point in queries.hooks.QUERY_POINTS
                      for name in queries.hooks.ABILITY_HOOKS[point]}
        with_the_weather = ('Slush Rush', 'Snow Cloak', 'Sand Veil', 'Solar Power', 'Chlorophyll', 'Swift Swim',
                            'Sand Rush')
        handlers = {node.value for node in ast.walk(self._tree('engine/rules/field_query.py'))
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        for name in with_the_weather:
            self.assertIn(name, handlers, 'not compared by a handler of the field: %s' % name)
        for name in items:
            self.assertIn(name, registered_items, name)
        for name in abilities:
            self.assertIn(name, registered, name)
        for name in items + abilities + with_the_weather:
            for path in ('engine/utils.py', 'engine/pokemon.py'):
                text = open(os.path.join(ROOT, path), encoding='utf-8').read()
                self.assertNotIn("'%s'" % name, text, (name, path))
                self.assertNotIn('"%s"' % name, text, (name, path))
        for path, rule in (('engine/pokemon.py', 'calc_stat'), ('engine/utils.py', 'calc_dmg'),
                           ('engine/utils.py', 'check_useful'), ('engine/utils.py', 'check_prior')):
            found = [node for node in ast.walk(self._tree(path)) if isinstance(node, ast.FunctionDef)
                     and node.name == rule]
            self.assertEqual(len(found), 1, (path, rule))
            asks = {node.attr for node in ast.walk(found[0]) if isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name) and node.value.id == 'queries'}
            self.assertTrue(asks, (path, rule))


