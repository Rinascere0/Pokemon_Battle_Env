#!/usr/bin/env python3
"""The rule corpus of stage 5 of the refactor (docs/plans/STAGE5_RULES.md, section 5a): one game, played from a script,
for every move, ability and item the 500 preset teams carry, in which that name's rule runs.

The scenarios are written by this tool (``--out``) and recorded with the equivalence tool (``record --scenarios``);
the record is kept outside the repository.  A scenario holds its two team sheets (``teams``), for both sides the seat
that plays a script (``tests.equivalence_seats.Scripted``), the two scripts, ``rounds`` (the game is given this many
rounds: a scripted game need not be played to its end) and ``shows``: the name the game is there for.  After any
structural batch of stage 5 every game must play out as recorded.

How the game of a name is made.  A STAGE is the other side (a species, an item, an ability, its moves and what it
plays) and, when it is not what it has in the presets, what the name's own lead holds and plays:

* a MOVE: a Pokemon that has the move among four uses it turn after turn, against a wall the move's type reaches.
* an ABILITY or an ITEM: its holder is the Pokemon of the presets that has it (species, item, ability and moves as
  in that preset team), six of them on the side.  The common stages: the holder plays each of its moves; it is hit by
  weak moves of every type that reaches it, physical and special (a Normal move does not reach a Ghost: the type is
  chosen by the type chart); by moves whose secondary effects are sure to land; it is brought to its last HP and
  attacks from there; it is knocked out; it switches out and back; it uses a Z move and a Mega move; the other side
  gives it a status (paralysed, burnt, poisoned, asleep), lowers its stats, tries to take its item, to replace its
  ability, and hits it with a Mold Breaker's move.

``RECIPES`` gives the names whose rule needs a particular occasion (a weather, a Ghost to hit, a move of a kind...)
the stage that has it.  What a stage shows is not assumed: ``tools/rule_coverage.py`` replays the games and says of
every site of the inventory whether the code compared one of its names; ``--prune`` keeps the stages that reach a
site and ``--expected`` writes what every game came to.

    python tools/rule_corpus.py <tree> --out <wide.json.gz>                 every stage of every name
    python tools/rule_corpus.py <tree> --only ability:Speed Boost --stages use,hit
    python tools/rule_corpus.py <tree> --names | --check
    python tools/rule_corpus.py <tree> --prune <coverage.json> --from <wide.json.gz> --sites <sites.json> --out <corpus.json.gz>
    python tools/rule_corpus.py <tree> --expected <record.jsonl.gz> --out <expected.json.gz>
"""
import argparse
import collections
import gzip
import hashlib
import json
import os
import re
import sys

SCRIPTED = 'tests.equivalence_seats:Scripted'
PHYSICAL, SPECIAL = 'Physical', 'Special'
TYPES = ['Normal', 'Fire', 'Water', 'Electric', 'Grass', 'Ice', 'Fighting', 'Poison', 'Ground', 'Flying', 'Psychic',
         'Bug', 'Rock', 'Ghost', 'Dragon', 'Dark', 'Steel', 'Fairy']
PASS = ['Splash', 'Celebrate', 'Hold Hands', 'Swallow']             # a side that is only a stage: four moves that do nothing
# the walls: a lot of HP, an ability that does nothing in a single battle; a move of every type reaches one of them
WALLS = [('Blissey', None, 'Healer'), ('Wobbuffet', None, 'Telepathy'), ('Goodra', None, 'Hydration')]
WALL = WALLS[0]
BULKY = {'evs': '252 HP / 252 Def', 'nature': 'Bold'}                # a wall takes physical hits too
FRAIL = ('Magikarp', None, 'Swift Swim')                           # falls at once
STRONG = ('Slaking', None, 'Immunity')                             # hits hard
STRONG_EVS = '252 Atk / 252 Spe'
FAST = ('Electrode', None, 'Soundproof')                           # moves before nearly everybody
TRAPPER = ('Dugtrio', None, 'Arena Trap')                          # holds the other side on the field
GHOST = ('Gengar', None, 'Cursed Body')                            # a Normal or Fighting move is turned away from it
BREAKER = ('Kyurem-Black', None, 'Teravolt')                       # its moves ask no ability of their target
TERRAIN = {'electric': 'Electric Terrain', 'grassy': 'Grassy Terrain', 'misty': 'Misty Terrain', 'psychic': 'Psychic Terrain'}
# the weakest simple attacking move of every type: seventh generation, sure to hit, nothing but damage (or near enough)
WEAK = {
    ('Normal', PHYSICAL): 'Tackle', ('Normal', SPECIAL): 'Swift',
    ('Fire', PHYSICAL): 'Fire Fang', ('Fire', SPECIAL): 'Ember',
    ('Water', PHYSICAL): 'Waterfall', ('Water', SPECIAL): 'Water Gun',
    ('Electric', PHYSICAL): 'Thunder Punch', ('Electric', SPECIAL): 'Thunder Shock',
    ('Grass', PHYSICAL): 'Vine Whip', ('Grass', SPECIAL): 'Leafage',
    ('Ice', PHYSICAL): 'Ice Punch', ('Ice', SPECIAL): 'Powder Snow',
    ('Fighting', PHYSICAL): 'Karate Chop', ('Fighting', SPECIAL): 'Vacuum Wave',
    ('Poison', PHYSICAL): 'Poison Jab', ('Poison', SPECIAL): 'Acid',
    ('Ground', PHYSICAL): 'Drill Run', ('Ground', SPECIAL): 'Earth Power',
    ('Flying', PHYSICAL): 'Peck', ('Flying', SPECIAL): 'Gust',
    ('Psychic', PHYSICAL): 'Psycho Cut', ('Psychic', SPECIAL): 'Confusion',
    ('Bug', PHYSICAL): 'Fell Stinger', ('Bug', SPECIAL): 'Struggle Bug',
    ('Rock', PHYSICAL): 'Accelerock', ('Rock', SPECIAL): 'Power Gem',
    ('Ghost', PHYSICAL): 'Shadow Punch', ('Ghost', SPECIAL): 'Shadow Ball',
    ('Dragon', PHYSICAL): 'Dragon Claw', ('Dragon', SPECIAL): 'Twister',
    ('Dark', PHYSICAL): 'Feint Attack', ('Dark', SPECIAL): 'Dark Pulse',
    ('Steel', PHYSICAL): 'Bullet Punch', ('Steel', SPECIAL): 'Flash Cannon',
    ('Fairy', PHYSICAL): 'Play Rough', ('Fairy', SPECIAL): 'Fairy Wind',
}
# a strong physical move of every type: what knocks a Pokemon out
STRONG_MOVE = {
    'Normal': 'Double-Edge', 'Fire': 'Flare Blitz', 'Water': 'Liquidation', 'Electric': 'Wild Charge', 'Grass': 'Wood Hammer',
    'Ice': 'Icicle Crash', 'Fighting': 'Close Combat', 'Poison': 'Gunk Shot', 'Ground': 'Earthquake', 'Flying': 'Brave Bird',
    'Psychic': 'Zen Headbutt', 'Bug': 'Megahorn', 'Rock': 'Stone Edge', 'Ghost': 'Shadow Claw', 'Dragon': 'Dragon Claw',
    'Dark': 'Crunch', 'Steel': 'Iron Head', 'Fairy': 'Play Rough',
}
# attacking moves whose secondary effect lands every time, by the type of the move
EFFECT_MOVES = [('Electric', 'Nuzzle'), ('Ice', 'Icy Wind'), ('Ground', 'Mud-Slap'), ('Rock', 'Rock Tomb'),
                ('Normal', 'Body Slam'), ('Dark', 'Crunch')]
GIVEN = [('thunderwave', 'Thunder Wave'), ('burn', 'Will-O-Wisp'), ('toxic', 'Toxic'), ('sleep', 'Spore')]
TAKES_ITEM = ['Knock Off', 'Trick', 'Covet', 'Switcheroo']
REPLACES_ABILITY = [['Entrainment', 'Skill Swap', 'Worry Seed', 'Gastro Acid'], ['Simple Beam', 'Role Play']]
BOOSTED = {                                                       # the items that make a move of a type stronger
    'Normal': ['Silk Scarf'], 'Fire': ['Flame Plate', 'Charcoal'], 'Water': ['Splash Plate', 'Mystic Water', 'Sea Incense', 'Wave Incense'],
    'Electric': ['Zap Plate', 'Magnet'], 'Grass': ['Meadow Plate', 'Miracle Seed', 'Rose Incense'], 'Ice': ['Icicle Plate', 'Never-Melt Ice'],
    'Fighting': ['Fist Plate', 'Black Belt'], 'Poison': ['Toxic Plate', 'Poison Barb'], 'Ground': ['Earth Plate', 'Soft Sand'],
    'Flying': ['Sky Plate', 'Sharp Beak'], 'Psychic': ['Mind Plate', 'Twisted Spoon', 'Odd Incense'], 'Bug': ['Insect Plate', 'Silver Powder'],
    'Rock': ['Stone Plate', 'Hard Stone', 'Rock Incense'], 'Ghost': ['Spooky Plate', 'Spell Tag'], 'Dragon': ['Draco Plate', 'Dragon Fang'],
    'Dark': ['Dread Plate', 'Black Glasses'], 'Steel': ['Iron Plate', 'Metal Coat'], 'Fairy': ['Pixie Plate'],
}
CATEGORIES, TYPES_OF = {}, {}                                      # {move: its category}, {move: its type}
RECIPES = {}
# the seed of a game that needs a throw to land: {(class, name, stage): seed}.  A game is still fixed by its teams,
# its scripts and this seed; nothing else of it depends on luck
SEEDS = {                                              # looked for on 2026-12-11, one seed at a time, up to 200
    ('move', 'Flare Blitz', 'frozen'): 6, ('move', 'Sacred Fire', 'frozen'): 8, ('move', 'Steam Eruption', 'frozen'): 5,
}


def key(name):
    """The id of a name in the data tables: lower case, without what is not a letter or a digit."""
    return re.sub(r'[^a-z0-9]', '', str(name).lower())


def block(species, item, ability, moves, evs='252 HP', nature='Adamant'):
    """One Pokemon in the engine's team sheet format."""
    return '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (species, item, ability, evs, nature, '\n'.join('- ' + m for m in moves))


def team(first, rest=None):
    """A team: the one Pokemon, then five that fall at once (six of it when ``rest`` says so)."""
    return '\n\n'.join([first] * 6 if rest == 'same' else [first] + [block(*FRAIL, PASS)] * 5)


def what_the_presets_carry():
    """{class: {name: the Pokemon of the presets that has it}} as ``(species, item, ability, moves)``; for a move the
    first Pokemon of the presets that has it among its moves (one whose Imposter would change it on entry is passed)."""

    from data.teams import list_preset_team_ids, parse_team_sheet, preset_team_path

    carry = {'ability': {}, 'item': {}, 'move': {}}
    for tid in list_preset_team_ids():
        with open(preset_team_path(tid), encoding='utf-8') as handle:
            for pkm in parse_team_sheet(handle.read()):
                here = (pkm.name, pkm.base_item, pkm.base_ability, list(pkm.moves))
                carry['ability'].setdefault(pkm.base_ability, here)
                carry['item'].setdefault(pkm.base_item, here)
                for move in pkm.moves:
                    if pkm.base_ability != 'Imposter':           # Ditto turns into its foe on entry: its moves are not its
                        carry['move'].setdefault(move, here)
    return carry


def read_the_moves():
    from data.moves import Moves
    for row in Moves.values():
        if isinstance(row, dict) and isinstance(row.get('name'), str):
            CATEGORIES[row['name']] = row.get('category')
            TYPES_OF[row['name']] = row.get('type')


# ---- what reaches a Pokemon
def types_of(species):
    from data.pokedex import pokedex
    return list(pokedex.get(key(species), {}).get('types', []))


def lands(move_type, own_types):
    """The multiplier of a move of ``move_type`` on a Pokemon of ``own_types`` (0: it does not affect it)."""

    from engine.queries import Attr_Mat, Attr_dict

    out = 1
    for own in own_types:
        if own in Attr_dict and move_type in Attr_dict:
            out *= Attr_Mat[Attr_dict[move_type]][Attr_dict[own]]
    return out


def on_the_holder(species):
    """``{type: how its moves land on a Pokemon of this species}``."""
    return {t: lands(t, types_of(species)) for t in TYPES}


def wall_for(move_types):
    """The wall that takes least from moves of these types: never one a move of theirs does not reach, when another does."""
    best, score = WALL, None
    for wall in WALLS:
        own = types_of(wall[0])
        worst = max([lands(t, own) for t in move_types if t in TYPES] or [1])
        if score is None or 0 < worst < score or score == 0 < worst:
            best, score = wall, worst
    return best


def first_attack(moves):
    """The first move of the four that does damage, the first move when none does."""
    return next((m for m in moves if CATEGORIES.get(m) in (PHYSICAL, SPECIAL)), moves[0])


def z_move_of(item, moves):
    """The first of the moves the item turns into a Z move (the engine's own table); the first move when it does none."""

    from engine.rules.items import Z_CRYSTALS as z_crystals

    kind = z_crystals.get(item)
    return next((m for m in moves if TYPES_OF.get(m) == kind), moves[0])


# ---- stages
def stage(name, foe=None, foe_moves=None, foe_steps=None, moves=None, steps=None, item=None, quiet=False, ability=None):
    """One stage: the other side (species, item, ability) and what it plays; ``moves``, ``steps``, ``item`` and
    ``ability`` say what the name's own lead holds and plays when it is not what it has in the presets; ``quiet``: the
    lead passes for six turns and then attacks (it is there to be acted upon)."""
    return {'stage': name, 'foe': foe, 'foe_moves': foe_moves or PASS, 'foe_steps': foe_steps or PASS * 2,
            'moves': moves, 'steps': steps, 'item': item, 'quiet': quiet, 'ability': ability}


def hitting(types, category=PHYSICAL, times=3):
    """Moves and steps for a side that hits with the weak move of each of the types, three times each."""
    used = [WEAK[(t, category)] for t in types]
    return used + [m for m in PASS if m not in used][:4 - len(used)], [m for m in used for _ in range(times)]


def setting(move, times=1, turns=4):
    """Moves and steps for a side that uses ``move`` ``times`` times, then passes for ``turns`` turns."""
    return [move] + PASS[:3], [move] * times + [PASS[0]] * turns


def cycling(moves, times=2):
    """Moves and steps for a side that uses each of the moves in turn (four at most: a Pokemon has four slots),
    ``times`` rounds of them."""
    used = list(moves)[:4]
    return used + PASS[:4 - len(used)], [m for _ in range(times) for m in used]


def quiet_lead(holder):
    """``(moves, steps)`` of a lead that passes for six turns and then attacks four times."""
    attack = first_attack(holder[3])
    return {'moves': [attack] + PASS[:3], 'steps': PASS[:3] * 2 + [attack] * 4}


def hits_with(hits, label, foe=None, **more):
    """A stage where the other side hits with each of ``hits`` in turn, twice; the lead is there to be hit."""
    moves, steps = cycling(hits)
    return dict(stage(label, foe=foe, foe_moves=moves, foe_steps=steps, **more), quiet=True)


# ---- stages of the recipes: what is done to the name's own side, or what its lead is given
def hit_by(*types, category=PHYSICAL, foe=None):
    moves, steps = hitting(types, category)
    return dict(stage('hit-' + '-'.join(key(t) for t in types) + ('-special' if category == SPECIAL else ''),
                      foe=foe, foe_moves=moves, foe_steps=steps), quiet=True)


def hit_hard_by(*types, category=PHYSICAL):
    moves, steps = hitting(types, category, times=2)
    return dict(stage('hard-' + '-'.join(key(t) for t in types) + ('-special' if category == SPECIAL else ''),
                      foe=STRONG, foe_moves=moves, foe_steps=steps), quiet=True)


def under(field, foe=None, **more):
    return dict(stage('in-' + key(field), foe=foe, foe_moves=setting(field)[0], foe_steps=setting(field)[1], **more), quiet=True)


def given(move, foe=None, times=2):
    return dict(stage('given-' + key(move), foe=foe, foe_moves=setting(move, times)[0], foe_steps=setting(move, times)[1]), quiet=True)


def lowered(foe=None):
    return dict(stage('lowered', foe=foe, foe_moves=['Leer', 'Growl', 'Screech', PASS[0]],
                      foe_steps=['Leer', 'Growl', 'Screech'] * 2), quiet=True)


def foe_uses(move, foe=None, quiet=True, **more):
    return dict(stage('foe-uses-' + key(move), foe=foe, foe_moves=setting(move)[0], foe_steps=setting(move)[1], **more), quiet=quiet)


def into_hazards(move, foe=None):
    """The other side sets a hazard, then the lead goes out and comes back into it."""
    return stage('into-' + key(move), foe=foe, foe_moves=setting(move)[0], foe_steps=[move] + [PASS[0]] * 8,
                 moves=PASS, steps=['Splash', 'switch 1', 'Splash', 'switch 0'] + PASS[:3] * 2)


def holder_holds(item, base='low'):
    """The ``low`` stage with the lead holding ``item`` (a berry to eat, to lose...)."""
    return stage('holds-' + key(item) + '-' + base, foe=STRONG, foe_moves=setting('False Swipe', 6)[0],
                 foe_steps=['False Swipe'] * 6 + [PASS[0]] * 3, item=item)


def holder_attacks_with(label, *moves, **more):
    """The lead attacks with each of ``moves`` twice, then with the first of them: for a rule that wants a move of a
    kind the presets do not give its holder (a punch, a move with recoil, one of a type)."""
    used = list(moves)[:4]
    return stage(label, moves=used + PASS[:4 - len(used)], steps=[m for m in used for _ in range(2)] + [used[0]] * 4, **more)


# a lead that is the user of a MOVE: extra stages by what the move needs
def user_asleep(name):
    """The user is put to sleep by the other side's Spore (sure to hit) and goes on choosing its move."""
    return stage('asleep', foe_moves=setting('Spore', 2)[0], foe_steps=['Spore'] + [PASS[0]] * 3 + ['Spore'] + [PASS[0]] * 8,
                 moves=[name] + PASS[:3], steps=[name] * 12)


def user_under(name, field):
    return stage('under-' + key(field), foe_moves=setting(field)[0], foe_steps=setting(field)[1], moves=[name] + PASS[:3], steps=[name] * 6)


def user_first(name, first, label):
    return stage(label, moves=[name, first, PASS[0], PASS[1]], steps=[first, name, name, name, first, name, name])


def fill_recipes():
    """The stages of every name whose rule needs a particular occasion."""
    add = lambda kind, name, *made: RECIPES.setdefault((kind, name), []).extend(made)   # noqa: E731
    for ability in ('Chlorophyll', 'Flower Veil', 'Solar Power', 'Harvest', 'Dry Skin', 'Leaf Guard', 'Flower Gift'):
        add('ability', ability, under('Sunny Day'))
    for ability in ('Swift Swim', 'Rain Dish', 'Hydration', 'Dry Skin', 'Forecast'):
        add('ability', ability, under('Rain Dance'))
    for ability in ('Sand Veil', 'Sand Rush', 'Sand Force', 'Overcoat', 'Sand Stream', 'Magic Guard', 'Sand Spit'):
        add('ability', ability, under('Sandstorm'))
    for ability in ('Ice Body', 'Snow Cloak', 'Snow Warning', 'Slush Rush', 'Ice Face', 'Magic Guard', 'Overcoat', 'Ice Scales'):
        add('ability', ability, under('Hail'))
    add('ability', 'Surge Surfer', under('Electric Terrain'))
    for ability in ('Electric Surge', 'Psychic Surge', 'Grassy Surge', 'Misty Surge', 'Telepathy', 'Queenly Majesty'):
        add('ability', ability, under('Electric Terrain'), under('Grassy Terrain'))
    for ability in ('Insomnia', 'Vital Spirit', 'Early Bird', 'Comatose', 'Natural Cure', 'Regenerator', 'Hydration'):
        add('ability', ability, stage('asleep-switch', foe_moves=setting('Spore', 3)[0],
                                      foe_steps=['Spore'] + [PASS[0]] * 3 + ['Spore'] + [PASS[0]] * 6,
                                      steps=['Splash', 'Splash', 'Splash', 'switch 1', 'switch 0'] + PASS[:3] * 2, moves=PASS))
    for ability in ('Inner Focus', 'Steadfast', 'Scrappy', 'Dauntless Shield'):
        add('ability', ability, dict(stage('flinched', foe=FAST, foe_moves=setting('Fake Out')[0], foe_steps=setting('Fake Out')[1]), quiet=True))
    add('ability', 'Soundproof', foe_uses('Hyper Voice'), foe_uses('Boomburst'))
    add('ability', 'Damp', foe_uses('Explosion'))
    for ability in ('Analytic', 'Slow Start', 'Truant', 'Stall'):
        add('ability', ability, dict(stage('after', foe=FAST), quiet=True))
    add('ability', 'Unburden', holder_holds('Sitrus Berry'), stage('loses-item', foe_moves=cycling(TAKES_ITEM)[0], foe_steps=cycling(TAKES_ITEM)[1]))
    for ability in ('Limber', 'Magic Bounce', 'Leaf Guard', 'Flower Veil', 'Shield Dust', 'Synchronize', 'Guts', 'Marvel Scale',
                    'Flare Boost', 'Toxic Boost', 'Own Tempo', 'Oblivious', 'Inner Focus', 'Aroma Veil', 'Pastel Veil',
                    'Quick Feet'):
        add('ability', ability, given('Confuse Ray'))
    add('ability', 'Unnerve', holder_holds('Sitrus Berry'))        # with a berry of its own: the holder does not eat it
    add('ability', 'Unnerve', dict(stage('unnerve-target', foe=('Blissey', 'Sitrus Berry', 'Healer'),
                                         foe_moves=hitting(['Normal'])[0], foe_steps=hitting(['Normal'])[1]), quiet=True))
    add('ability', 'Sticky Hold', stage('loses-item', foe_moves=cycling(TAKES_ITEM)[0], foe_steps=cycling(TAKES_ITEM)[1]))
    add('ability', 'Gluttony', holder_holds('Sitrus Berry'))
    for ability in ('Magician', 'Pickpocket'):
        add('ability', ability, stage('foe-item', foe=('Blissey', 'Leftovers', 'Healer')))
    add('ability', 'Shed Skin', given('Toxic'))
    add('ability', 'Arena Trap', stage('trapped', foe=TRAPPER, steps=['Splash', 'switch 1', 'Splash', 'switch 0'] + PASS[:3] * 2, moves=PASS))
    for ability in ('Infiltrator', 'Screen Cleaner'):
        add('ability', ability, foe_uses('Light Screen'))
    for ability in ('Unaware', 'Neutralizing Gas'):
        add('ability', ability, foe_uses('Swords Dance', quiet=False))
    add('ability', 'Liquid Ooze', foe_uses('Giga Drain'))
    add('ability', 'Magic Guard', stage('hazards', foe=STRONG, foe_moves=setting('Stealth Rock')[0], foe_steps=setting('Stealth Rock')[1],
                                        steps=['Splash', 'switch 1', 'Splash', 'switch 0'] + PASS[:3], moves=PASS),
        into_hazards('Spikes', foe=STRONG), into_hazards('Toxic Spikes', foe=STRONG))
    add('ability', 'Poison Heal', given('Poison Powder'))        # plainly poisoned, not badly
    add('ability', 'Immunity', into_hazards('Toxic Spikes'))
    # Damp is asked of both sides of an explosion (the user's at engine/utils.py:444, the target's at 448): the holder itself
    # uses Explosion, so both places are reached whichever side is asked first
    add('ability', 'Damp', holder_attacks_with('uses-explosion', 'Explosion'))
    # what the code asks only in a particular company
    add('ability', 'Scrappy', stage('ghost-foe', foe=GHOST))                       # a Normal move of the holder is turned away
    add('ability', 'Rock Head', holder_attacks_with('recoil', 'Brave Bird', 'Head Smash'))
    add('ability', 'Reckless', holder_attacks_with('recoil', 'Brave Bird', 'Head Smash'))
    # the other side attacks, so that Sucker Punch is not left with nothing to preempt
    add('ability', 'Iron Fist', stage('punch', foe=STRONG, foe_moves=hitting(['Normal'], times=12)[0],
                                      foe_steps=hitting(['Normal'], times=12)[1],
                                      moves=['Sucker Punch', 'Ice Punch', 'Thunder Punch', PASS[0]],
                                      steps=['Sucker Punch'] * 2 + ['Ice Punch'] * 2 + ['Thunder Punch'] * 2 + ['Ice Punch'] * 4))
    add('ability', 'Bulletproof', foe_uses('Aura Sphere'), foe_uses('Shadow Ball'))
    for ability, own in {'Overgrow': 'Vine Whip', 'Torrent': 'Waterfall', 'Blaze': 'Fire Fang', 'Swarm': 'Fell Stinger',
                         'Sand Force': 'Bullet Punch'}.items():
        add('ability', ability, dict(stage('low-attack', foe=STRONG, foe_moves=setting('False Swipe', 6)[0],
                                           foe_steps=['False Swipe'] * 6 + [PASS[0]] * 3),
                                     **{'moves': [own, PASS[0], PASS[1], PASS[2]], 'steps': PASS[:3] * 2 + [own] * 4}))
    # items
    for item in ('Sitrus Berry', 'Figy Berry', 'Wiki Berry', 'Iapapa Berry', 'Mago Berry', 'Aguav Berry',
                 'Liechi Berry', 'Ganlon Berry', 'Salac Berry', 'Petaya Berry', 'Apicot Berry', 'Custap Berry', 'Lum Berry'):
        add('item', item, holder_holds(item), stage('low-item', foe=STRONG, foe_moves=setting('False Swipe', 6)[0],
                                                    foe_steps=['False Swipe'] * 6 + [PASS[0]] * 3, item=item,
                                                    moves=[first_attack_of(item)] + PASS[:3], steps=PASS[:3] * 2 + [first_attack_of(item)] * 4))
    add('item', 'Mental Herb', given('Taunt'), given('Encore'), given('Disable'))
    add('item', 'Shed Shell', stage('trapped', foe=TRAPPER), stage('trapped', foe=TRAPPER, steps=['Splash', 'switch 1'] + PASS[:3], moves=PASS))
    for item in ('Electric Seed', 'Psychic Seed', 'Grassy Seed', 'Misty Seed'):
        add('item', item, dict(stage('seed', foe_moves=setting(TERRAIN[key(item).split('seed')[0].strip('-')])[0],
                                     foe_steps=setting(TERRAIN[key(item).split('seed')[0].strip('-')])[1]),
                               steps=['Splash', 'switch 1', 'Splash', 'switch 0'] + PASS[:3]))
    add('item', 'Rocky Helmet', hit_by('Normal'))
    for item in ('Eject Button', 'Red Card', 'Air Balloon', 'Weakness Policy', 'Cell Battery', 'Snowball', 'Absorb Bulb',
                 'Luminous Moss', 'Sticky Barb', 'Life Orb', 'Shell Bell'):
        add('item', item, hit_by('Normal'), hit_by('Electric', category=SPECIAL))
    # the items that make a move stronger: their holder attacks with such a move
    for kind, items in BOOSTED.items():
        for item in items:
            add('item', item, holder_attacks_with('attacks-' + key(kind), WEAK[(kind, PHYSICAL)], WEAK[(kind, SPECIAL)]))
    add('item', 'Normal Gem', holder_attacks_with('attacks-normal', 'Tackle'))

    from engine.rules.items import NATURE_GIFT as nature_gift

    for item in nature_gift:                                  # every berry: Natural Gift is the move it is eaten by
        add('item', item, holder_attacks_with('natural-gift', 'Natural Gift'))
    # moves
    for move in ('Sleep Talk', 'Snore'):
        add('move', move, user_asleep(move))
    for move in ('Solar Beam', 'Synthesis', 'Moonlight', 'Morning Sun', 'Growth', 'Weather Ball', 'Solar Blade'):
        add('move', move, user_under(move, 'Sunny Day'))
    for move in ('Thunder', 'Hurricane', 'Weather Ball', 'Rain Dance'):
        add('move', move, user_under(move, 'Rain Dance'))
    add('move', 'Blizzard', user_under('Blizzard', 'Hail'))
    add('move', 'Shore Up', user_under('Shore Up', 'Sandstorm'))
    for move in ('Psych Up', 'Heart Swap', 'Clear Smog', 'Punishment', 'Spectral Thief', 'Stored Power', 'Power Trip'):
        add('move', move, stage('foe-boosts', foe_moves=setting('Swords Dance')[0], foe_steps=setting('Swords Dance')[1],
                                moves=[move] + PASS[:3], steps=[move] * 4))
    for move in ('Hex', 'Venoshock', 'Smellingsalt', 'Wake-Up Slap', 'Retaliate', 'Knock Off', 'Psycho Shift', 'Synchronoise'):
        add('move', move, user_first(move, 'Toxic', 'foe-poisoned'))
    for move in ('Facade', 'Psycho Shift', 'Rest', 'Smellingsalt'):
        add('move', move, stage('statused', foe_moves=setting('Toxic', 2)[0], foe_steps=setting('Toxic', 2)[1],
                                moves=[move] + PASS[:3], steps=[move] * 6))
    add('move', 'Facade', stage('burned', foe_moves=setting('Will-O-Wisp', 2)[0], foe_steps=setting('Will-O-Wisp', 2)[1],
                                moves=['Facade'] + PASS[:3], steps=['Facade'] * 6))
    for move in ('Trick', 'Switcheroo', 'Knock Off', 'Thief', 'Covet', 'Incinerate', 'Bug Bite', 'Pluck', 'Fling', 'Bestow',
                 'Recycle', 'Natural Gift'):
        add('move', move, stage('items', foe=('Blissey', 'Leftovers', 'Healer'), moves=[move] + PASS[:3], steps=[move] * 4,
                                item='Oran Berry'))
    for move in ('Counter', 'Mirror Coat', 'Focus Punch', 'Sucker Punch', 'Avalanche', 'Revenge', 'Payback', 'Metal Burst',
                 'Endure', 'Detect', 'Protect', 'Spiky Shield', 'Baneful Bunker', 'King\'s Shield', 'Obstruct', 'Magic Coat',
                 'Me First', 'Copycat', 'Mirror Move'):
        add('move', move, stage('hit-first', foe=FAST, foe_moves=setting(WEAK[('Normal', PHYSICAL)])[0],
                                foe_steps=setting(WEAK[('Normal', PHYSICAL)])[1], moves=[move] + PASS[:3], steps=[move] * 4))
    for move in ('Counter', 'Focus Punch', 'Endure'):
        add('move', move, stage('hit-first-special', foe=FAST, foe_moves=setting(WEAK[('Normal', SPECIAL)])[0],
                                foe_steps=setting(WEAK[('Normal', SPECIAL)])[1], moves=[move] + PASS[:3], steps=[move] * 4))
    for move in ('Protect', 'Detect', 'Spiky Shield', 'Baneful Bunker', 'King\'s Shield', 'Obstruct', 'Endure'):
        add('move', move, stage('foe-switches', foe_moves=PASS, foe_steps=['Splash', 'switch 1'] + PASS[:3], moves=[move] + PASS[:3],
                                steps=[move] * 3))
    for move in ('Rapid Spin', 'Defog', 'Magic Bounce', 'Tidy Up'):
        add('move', move, stage('foe-hazards', foe_moves=setting('Stealth Rock')[0], foe_steps=setting('Stealth Rock')[1],
                                moves=[move] + PASS[:3], steps=[move] * 3))
    # the user of Pursuit is hit first by a quicker side while it is about to pursue
    # Pursuit: the other side goes out while it is used; it hits first while the user is about to pursue; the user
    # is hit by U-turn while it is about to pursue
    add('move', 'Pursuit', stage('foe-switches', foe_moves=PASS, foe_steps=['Splash', 'switch 1'] + PASS[:3],
                                 moves=['Pursuit'] + PASS[:3], steps=['Pursuit'] * 3),
        stage('hit-while-pursuing', foe=FAST, foe_moves=setting('Quick Attack')[0], foe_steps=setting('Quick Attack')[1],
              moves=['Pursuit'] + PASS[:3], steps=['Pursuit'] * 5),
        stage('foe-u-turn', foe=FAST, foe_moves=setting('U-turn')[0], foe_steps=['U-turn'] * 6,
              moves=['Pursuit'] + PASS[:3], steps=['Pursuit'] * 6))
    add('move', 'Dig', stage('foe-digs', foe_moves=setting('Dig')[0], foe_steps=['Dig'] * 6,
                             moves=['Dig', 'Earthquake', PASS[0], PASS[1]], steps=['Dig', 'Dig', 'Earthquake'] * 2))
    for move in ('Magic Coat', 'Magic Bounce'):
        add('move', move, stage('foe-status', foe_moves=setting('Thunder Wave', 3)[0], foe_steps=setting('Thunder Wave', 3)[1],
                                moves=[move] + PASS[:3], steps=[move] * 3))
    add('move', 'Earthquake', foe_uses('Dig'))
    for move in ('Thunder', 'Hurricane'):
        add('move', move, foe_uses('Fly'))
    add('move', 'Dig', foe_uses('Earthquake'))
    for move in ('Judgment', 'Multi-Attack', 'Techno Blast'):
        add('move', move, stage('arceus-target', foe=('Arceus', 'Draco Plate', 'Multitype'), moves=[move] + PASS[:3], steps=[move] * 4))
    add('move', 'Hex', stage('z-move', item='Ghostium Z', moves=['Hex'] + PASS[:3], steps=['Z Hex'] * 3))
    add('move', 'Psychic', user_under('Psychic', 'Psychic Terrain'))
    # the fire moves thaw a frozen user: nothing freezes for sure in the seventh generation, so the user takes many
    # weak Powder Snows of the wall (ten per cent each) and the seed is the one under which it froze in time (SEEDS);
    # a user of the Ice type can never be frozen
    for move in ('Flare Blitz', 'Fusion Flare', 'Scald', 'Steam Eruption', 'Sacred Fire'):
        add('move', move, stage('frozen', foe_moves=setting('Powder Snow')[0], foe_steps=['Powder Snow'] * 16,
                                moves=[move] + PASS[:3], steps=[move] * 16))
    # Greninja-Ash's Water Shuriken hits three times: knock out a Pokemon first (Battle Bond)
    # (Leftovers for this game: the Choice Specs of the preset would lock Greninja into Hydro Pump)
    add('move', 'Water Shuriken', stage('ash-greninja', foe=FRAIL, item='Leftovers', moves=['Water Shuriken', 'Hydro Pump', PASS[0], PASS[1]],
                                        steps=['Hydro Pump'] + ['Water Shuriken'] * 2 + ['Hydro Pump'] + ['Water Shuriken'] * 4))
    add('move', 'V-create', stage('z-move', item='Firium Z', moves=['V-create'] + PASS[:3], steps=['Z V-create'] * 3))
    for move in ('U-turn', 'Volt Switch', 'Baton Pass', 'Parting Shot'):
        add('move', move, stage('foe-pursuits', foe=FAST, foe_moves=setting('Pursuit')[0], foe_steps=setting('Pursuit')[1],
                                moves=[move] + PASS[:3], steps=[move] * 3 + ['switch 1', 'switch 0']))


def first_attack_of(item):
    """A weak attacking move for a lead that holds ``item``: of the type the item is about, Normal otherwise."""
    for kind, items in BOOSTED.items():
        if item in items:
            return WEAK[(kind, PHYSICAL)]
    return WEAK[('Normal', PHYSICAL)]


def common_stages(holder):
    """The stages every ability and item is played in."""
    species, item, ability, moves = holder
    landing = on_the_holder(species)
    neutral = [t for t in TYPES if landing[t] == 1]
    lands_all = [t for t in TYPES if landing[t] >= 1]
    quiet = quiet_lead(holder)
    wall = wall_for([TYPES_OF.get(m) for m in moves if CATEGORIES.get(m) in (PHYSICAL, SPECIAL)])
    out = [stage('use', foe=wall)]
    for category, label in ((PHYSICAL, 'hit'), (SPECIAL, 'hit-special')):
        groups = [neutral[:1]] + [lands_all[at:at + 4] for at in range(0, len(lands_all), 4)]     # four moves a Pokemon has
        out += [dict(stage(label if n == 0 else '%s-types-%d' % (label, n), foe_moves=hitting(group, category)[0],
                           foe_steps=hitting(group, category)[1]), **quiet) for n, group in enumerate(groups) if group]
    effects = [move for kind, move in EFFECT_MOVES if landing[kind] >= 1][:4]
    if effects:
        out.append(hits_with(effects, 'hit-effect', **quiet))
    if landing['Normal'] > 0:                       # brought to its last HP by False Swipe, then attacking from there
        attack = first_attack(moves)
        out.append(stage('low', foe=STRONG, foe_moves=setting('False Swipe', 6)[0],
                         foe_steps=['False Swipe'] * 6 + [PASS[0]] * 3, moves=[attack] + PASS[:3],
                         steps=PASS[:3] * 2 + [attack] * 4))
    best = max(TYPES, key=lambda t: (landing[t], -TYPES.index(t)))
    out.append(dict(stage('hard-at-once', foe=STRONG, foe_moves=setting(STRONG_MOVE[best], 3)[0],
                          foe_steps=[STRONG_MOVE[best]] * 3), **quiet))
    attack = first_attack(moves)
    own = [m for m in moves for _ in range(2)] + [attack] * 4     # each of its moves twice, then attacking
    out.append(stage('switch', foe=wall, steps=[moves[0], 'switch 1', moves[1], 'switch 0'] + own[:6] + [attack] * 2))
    out.append(stage('z', foe=wall, steps=['Z ' + z_move_of(item, moves)] * 3 + own[:4] + [attack] * 2))
    out.append(stage('mega', foe=wall, steps=['Mega ' + moves[0]] * 3 + own[:4] + [attack] * 2))
    for label, move in GIVEN:
        out.append(given(move))
    out.append(lowered())
    out.append(hits_with(TAKES_ITEM, 'takes-item', **quiet))
    out += [hits_with(group, 'replaces-ability' if n == 0 else 'replaces-ability-%d' % (n + 1), **quiet)
            for n, group in enumerate(REPLACES_ABILITY)]
    if neutral:
        out.append(dict(stage('mold-breaker', foe=BREAKER, foe_moves=hitting([neutral[0]])[0],
                              foe_steps=hitting([neutral[0]])[1]), **quiet))
    return out


def stages_for(kind, name, holder):
    """The stages a name is played in: the common ones, then those of its recipe."""
    species, item, ability, moves = holder
    if kind == 'move':
        wall = wall_for([TYPES_OF.get(name)])
        me = {'moves': [name] + PASS[:3], 'steps': [name] * 6}
        out = [dict(stage('use', foe=wall), **me)]
        landing = on_the_holder(species)
        neutral = next((t for t in TYPES if landing[t] == 1), None)
        if neutral:
            out.append(dict(stage('attacked', foe_moves=hitting([neutral])[0], foe_steps=hitting([neutral])[1]), **me))
        # a move that fails while its user is whole (a healing move, Rest): the user is hurt first
        if landing['Normal'] > 0:
            out.append(stage('after-hits', foe=STRONG, foe_moves=setting('False Swipe', 3)[0],
                             foe_steps=['False Swipe'] * 3 + [PASS[0]] * 5, moves=[name] + PASS[:3],
                             steps=PASS[:3] + [name] * 5))
        else:
            out.append(stage('after-hits', foe=STRONG, foe_moves=setting('Feint Attack')[0],
                             foe_steps=['Feint Attack'] + [PASS[0]] * 7, moves=[name] + PASS[:3],
                             steps=[PASS[0]] + [name] * 7))
        return out + list(RECIPES.get((kind, name), ()))
    return common_stages(holder) + list(RECIPES.get((kind, name), ()))


def scenarios(only=None, wanted_stages=None):
    """``{name of a scenario: its job}`` for every name the presets carry."""
    carry = what_the_presets_carry()
    out = {}
    for kind in ('move', 'ability', 'item'):
        for name, holder in sorted(carry[kind].items(), key=lambda kv: str(kv[0])):
            if only and '%s:%s' % (kind, name) not in only:
                continue
            species, item, ability, moves = holder
            for one in stages_for(kind, name, holder):
                if wanted_stages and one['stage'] not in wanted_stages:
                    continue
                made = dict(one)
                if made.pop('quiet') and not made['moves']:
                    made.update(quiet_lead(holder))
                # the other side is a wall the lead's moves in this stage reach (a Ghost move does not reach Blissey)
                lead_moves = made['moves'] or moves
                foe_species, foe_item, foe_ability = made['foe'] or wall_for(
                    [TYPES_OF.get(m) for m in lead_moves if CATEGORIES.get(m) in (PHYSICAL, SPECIAL)])
                lead = block(species, item if made['item'] is None else made['item'], ability, lead_moves)
                foe = block(foe_species, foe_item, foe_ability, list(made['foe_moves']),
                            **(dict(BULKY) if (foe_species, foe_item, foe_ability) in WALLS
                               else {'evs': STRONG_EVS} if (foe_species, foe_item, foe_ability) == STRONG else {}))
                scripts = [list(made['steps'] or moves * 2), list(made['foe_steps'])]
                out['%s-%s-%s' % (kind, key(name), made['stage'])] = {
                    'teams': [team(lead), team(foe, 'same' if (foe_species, foe_item, foe_ability) in WALLS else None)],
                    'seats': [SCRIPTED, SCRIPTED], 'seed': SEEDS.get((kind, name, made['stage']), 1), 'scripts': scripts,
                    'rounds': max(len(s) for s in scripts) + 2,
                    'shows': ['%s:%s' % (kind, name)]}
    return out


def write_json(path, data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')
    with open(path, 'wb') as handle:
        handle.write(gzip.compress(raw, 9) if path.endswith('.gz') else raw)
    return len(raw)


def read_gz_json(path):
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as handle:
        return json.load(handle)


TELLS = ("The rule corpus of stage 5: one scripted game for every move, ability and item of the preset teams in which "
         "that name's rule runs (shows names it). Made by tools/rule_corpus.py.")


# ---- pruning: the stages that reach a site, and what every game came to
def prune(wide, coverage, sites):
    """Of ``wide`` (every stage of every name) the scenarios worth keeping, by what the games reached
    (``coverage``: the JSON of ``tools/rule_coverage.py``).  First, for every name the games made for it that reach one
    of ITS sites the games kept before did not, in the order they were made (the common stages come first); then, in
    the same order, a game that reaches a site of the rule code -- of its own name, of another, or of a class the presets
    do not name (a type, a weather, a volatile status...) -- which no game kept reaches.  Returns ``(names kept in that
    order, {name: [its sites no game made for it reaches]})``."""
    sites_of = collections.defaultdict(set)
    for i, site in enumerate(sites):
        if site['kind'] != 'table' and site['scope'] == 'rule':     # the rule code's sites; a definition compares nothing
            for name in site['names']:
                sites_of[(site['class'], name)].add(i)
    reached = {game[2]: set(game[6]) for game in coverage['games']}
    shown_of = {name: job['shows'][0].partition(':')[::2] for name, job in wide['scenarios'].items()}
    kept, got, covered = [], collections.defaultdict(set), set()
    for name, (kind, shown) in shown_of.items():
        new = reached.get(name, set()) & sites_of.get((kind, shown), set()) - got[(kind, shown)]
        if new:
            kept.append(name)
            got[(kind, shown)] |= new
            covered |= reached[name]
    every_site = set(i for i, site in enumerate(sites) if site['kind'] != 'table' and site['scope'] == 'rule')
    for name, _ in shown_of.items():
        if name not in kept and reached.get(name, set()) & every_site - covered:
            kept.append(name)
            covered |= reached[name]
    left = {shown: sorted(sites_of[kind, shown] - got[kind, shown]) for kind, shown in set(shown_of.values())
            if sites_of[kind, shown] - got[kind, shown]}
    return kept, left


def digest_of(points):
    """One digest over what the engine was held to at every decision point of a game."""
    return hashlib.sha256('\n'.join(point['digest'] for point in points).encode('ascii')).hexdigest()


def came_to(record):
    """What a game came to: how it ended, how many decision points it had, one digest over them all (each point's
    digest is of what both sides saw, the mask, the events and the action), and the lines of the battle in the order
    they were logged.  ``tests/test_rules_corpus.py`` holds every game of the corpus to it."""
    def texts(events):
        return [event.get('text', '') if isinstance(event, dict) else str(event) for event in events or []]

    points = record.get('points') or []
    final = dict(record.get('final') or {})
    return {'outcome': final.get('outcome'), 'winner': final.get('winner'), 'rounds': final.get('rounds'),
            'points': len(points), 'digest': digest_of(points),
            'events': [text for point in points for text in texts(point.get('events'))] + texts(final.get('events'))}


def expected_of(head, games):
    """``{"<what the game shows> (<its scenario>)": what it came to}`` for every game of a record of the corpus."""
    names = (head.get('config') or {}).get('scenarios') or []
    return {'%s (%s)' % (head['jobs'][index]['shows'][0], names[index] if names else index): came_to(record)
            for index, record in games}


def main(argv=None):
    parser = argparse.ArgumentParser(description='The rule corpus of stage 5.')
    parser.add_argument('tree')
    parser.add_argument('--out', help='write to this file (.gz to gzip)')
    parser.add_argument('--only', default='', help='only these names (ability:Speed Boost,move:Tackle,...)')
    parser.add_argument('--stages', default='', help='only these stages (use,hit,...)')
    parser.add_argument('--names', action='store_true', help='print what the presets carry and stop')
    parser.add_argument('--check', action='store_true', help='check the staged moves and species against the data')
    parser.add_argument('--prune', help='with --from and --sites: keep only the stages that reach a site')
    parser.add_argument('--from', dest='whole', help='the file of every stage (the --out of a run without --prune)')
    parser.add_argument('--sites', help='the inventory (tools/rule_names.py --json)')
    parser.add_argument('--expected', help='a record of the corpus (tools/equivalence.py record --scenarios): with --out, '
                        'write what every game of it came to')
    args = parser.parse_args(argv)
    os.chdir(args.tree)
    sys.path.insert(0, os.getcwd())
    read_the_moves()
    if args.names:
        carry = what_the_presets_carry()
        for kind in ('move', 'ability', 'item'):
            print('%s (%d): %s' % (kind, len(carry[kind]), ', '.join(sorted(str(n) for n in carry[kind]))))
        return 0
    if args.check:

        from data.teams import parse_team_sheet

        staged = PASS + list(WEAK.values()) + list(STRONG_MOVE.values()) + [m for _, m in EFFECT_MOVES] + [m for _, m in GIVEN]
        staged += TAKES_ITEM + sum(REPLACES_ABILITY, []) + ['False Swipe', 'Leer', 'Growl', 'Screech', 'Rest', 'Confuse Ray', 'Taunt',
                                                   'Encore', 'Disable', 'Giga Drain', 'Explosion', 'Hyper Voice', 'Fake Out',
                                                   'Light Screen', 'Swords Dance', 'Stealth Rock', 'Quick Attack', 'Pursuit', 'Fly',
                                                   'Aura Sphere', 'Boomburst', 'Role Play', 'Poison Powder', 'Toxic Spikes',
                                                   'Spikes', 'U-turn', 'Feint Attack', 'Ice Beam', 'Powder Snow', 'Natural Gift', 'Explosion']
        print('moves the data does not have: %s' % ([m for m in staged if m not in CATEGORIES] or 'none'))
        for species, item, ability in WALLS + [FRAIL, STRONG, FAST, TRAPPER, GHOST, BREAKER]:
            here = parse_team_sheet(team(block(species, item, ability, PASS, **BULKY), 'same'))
            print('%-13s %-12s %-12s -> loaded %d, types %s' % (species, item, ability, len(here), here[0].attr))
        return 0
    if args.prune:
        wide, coverage, sites = read_gz_json(args.whole), read_gz_json(args.prune), read_gz_json(args.sites)['sites']
        kept, left = prune(wide, coverage, sites)
        if args.out:
            size = write_json(args.out, dict(wide, scenarios={name: wide['scenarios'][name] for name in kept},
                                             tells=wide['tells'] + ' Pruned by tools/rule_corpus.py --prune to the stages that '
                                             'reach a site of the rule code.'))
            print('%d of %d scenarios kept, written to %s (%d bytes)' % (len(kept), len(wide['scenarios']), args.out, size))
        by_class = collections.Counter(wide['scenarios'][name]['shows'][0].split(':')[0] for name in kept)
        print('kept: %s' % ', '.join('%s %d' % kv for kv in sorted(by_class.items())))
        print('%d names with a site no kept game reaches (%d sites)' % (
            len(left), sum(len(v) for v in left.values())))
        return 0
    if args.expected:
        import tools.equivalence as E
        head, games = E.read_record(args.expected)
        size = write_json(args.out, {'format': 'pbe-equivalence-rules-expected', 'made': 'tools/rule_corpus.py',
                                     'tells': 'What every game of the rule corpus came to when it was recorded. After a '
                                              'structural batch of stage 5 every game must come to the same (tests/'
                                              'test_rules_corpus.py). A game is named by what it shows; when two games '
                                              'show one name both are there, keyed by what it shows and its scenario name.',
                                     'games': expected_of(head, games)})
        print('%d games written to %s (%d bytes)' % (len(games), args.out, size))
        return 0
    fill_recipes()
    only = {part for part in args.only.split(',') if part} or None
    made = scenarios(only, {part for part in args.stages.split(',') if part} or None)
    if args.out:
        size = write_json(args.out, {'format': 'pbe-equivalence-scenarios', 'made': 'tools/rule_corpus.py', 'tells': TELLS,
                                     'scenarios': made})
        print('%d scenarios written to %s (%d bytes)' % (len(made), args.out, size))
    by_class = collections.Counter(s['shows'][0].split(':')[0] for s in made.values())
    print('%d scenarios: %s' % (len(made), ', '.join('%s %d' % kv for kv in sorted(by_class.items()))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
