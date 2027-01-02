"""The data tables as the engine of the seventh generation sees them (stage 5 of the refactor, docs/plans/STAGE5_RULES.md,
section 3.5).

The move table (``data.moves.Moves``), the pokedex (``data.pokedex.pokedex``) and the two tables of names made for
the rule layer (``data.abilities.ABILITIES``, ``data.items.ITEMS``) come from one source: the data of Pokémon
Showdown.  The engine compares names, never ids (``Freeze-Dry`` keeps its hyphen), so every id is given here with its
name and a name can be found back from its id.

What the engine does with every FIELD of the move table and of the pokedex is written down here, one line for each
(``MOVE_FIELDS``, ``DEX_FIELDS``): ``read`` by the rule code (``engine/``, ``engine/utils.py``, ``engine/env.py``,
``engine/pokemon.py``, ``engine/queries.py``, ``engine/ids.py``; ``read by the team reader`` for what only
``data/teams.py`` looks at when a team sheet is loaded), ``unwired`` (no code of the program reads it: the rule
it would carry is not there), ``text`` (shown to a person, or no bearing on a battle), ``later`` (another
generation's mechanics) and ``number`` (the generation a row belongs to is told by it).  ``tests/test_rules_registry.py``
holds this account against the keys of the tables: a field of the data that has no line here, or a line for a field
the data does not have, fails it.  Changing a ``read`` line is a structural batch's record of what it moved;
changing an ``unwired`` one to ``read`` is a rule fix, with its declared differences.
"""
from data.abilities import ABILITIES
from data.items import ITEMS
from data.moves import Moves

GENERATION = 7
LAST_MOVE_NUMBER = 742              # the moves of the seventh generation end here; the rows after are another generation's
KINDS = ('ability', 'item', 'move')

# ---- the fields of the move table
MOVE_FIELDS = {
    # read by the rule code
    'name': ('read', 'what the engine compares a move by, everywhere'),
    'category': ('read', 'Status or an attack: engine/queries.py, engine/legality.py, engine/utils.py'),
    'type': ('read', 'the matchups of a move: engine/queries.py, engine/queries.py'),
    'basePower': ('read', 'engine/queries.py power'),
    'accuracy': ('read', 'engine/queries.py accuracy'),
    'pp': ('read', 'engine/pokemon.py, engine/mon.py, engine/legality.py'),
    'priority': ('read', 'engine/queries.py priority'),
    'target': ('read', 'engine/utils.py: who a move is aimed at'),
    'flags': ('read', 'contact, protect, bullet, sound, punch...: engine/queries.py, engine/queries.py, engine/utils.py'),
    'defensiveCategory': ('read', 'engine/queries.py damage'),
    'ohko': ('read', 'engine/queries.py, engine/utils.py: a one-hit knockout move'),
    'damage': ('read', 'fixed damage: engine/queries.py fixed_damage'),
    'boosts': ('read', 'engine/effects/status.py apply_status_fields: the stat changes of a status move'),
    'status': ('read', 'the status a move gives: engine/effects/status.py, engine/utils.py, engine/mon.py'),
    'volatileStatus': ('read', 'engine/effects/status.py apply_status_fields'),
    'secondary': ('read', 'engine/effects/attack.py, engine/queries.py: what an attack does on top of the damage'),
    'secondaries': ('read', 'engine/effects/attack.py, engine/queries.py'),
    'self': ('read', 'engine/effects/attack.py: what a move does to its own user'),
    'heal': ('read', 'engine/effects/status.py, engine/rules/moves_status.py, engine/utils.py, engine/mon.py, engine/queries.py'),
    'drain': ('read', 'engine/effects/attack.py: the fraction of the damage given back'),
    'recoil': ('read', 'engine/effects/attack.py, engine/queries.py'),
    'multihit': ('read', 'engine/effects/attack.py, engine/utils.py move_hits'),
    'multiaccuracy': ('read', 'engine/effects/attack.py, engine/utils.py move_hits'),
    'selfdestruct': ('read', 'engine/effects/attack.py, engine/utils.py resolve_move'),
    'isFutureMove': ('read', 'engine/utils.py: Future Sight and Doom Desire'),
    'condition': ('read', 'the field state a move sets, with how long it lasts: engine/effects/status.py, engine/utils.py, engine/project.py'),
    'weather': ('read', 'engine/effects/status.py, engine/utils.py, engine/turn.py, engine/project.py, engine/observe.py'),
    'terrain': ('read', 'engine/effects/status.py, engine/utils.py, engine/turn.py, engine/project.py, engine/observe.py'),
    'pseudoWeather': ('read', 'engine/effects/status.py apply_status_fields'),
    'sideCondition': ('read', 'engine/effects/status.py apply_status_fields'),
    'slotCondition': ('read', 'engine/effects/status.py apply_status_fields'),
    'zMove': ('read', 'engine/effects/status.py, engine/utils.py: the Z move a move becomes'),
    # no code reads it: the rule it would carry is not in the engine (each is a rule fix)
    'selfSwitch': ('unwired', 'the user leaves after the move: Baton Pass, Parting Shot, U-turn, Volt Switch (handled by registered move hooks)'),
    'forceSwitch': ('unwired', 'the target is sent out: Roar, Whirlwind... (they work by name)'),
    'ignoreDefensive': ('read', 'engine/queries.py: ignore target defensive stat stages (Sacred Sword, Chip Away, Darkest Lariat)'),
    'ignoreEvasion': ('unwired', "a move whose accuracy pays no attention to the target's evasion"),
    'ignoreImmunity': ('unwired', 'a move that reaches a type it normally could not'),
    'ignoreAbility': ('unwired', "a move whose effect pays no attention to the target's ability (Sunsteel Strike, Moongeist Beam)"),
    'critRatio': ('unwired', 'how often a move strikes a critical hit'),
    'willCrit': ('unwired', 'always strikes a critical hit (Storm Throw, Wicked Blow, Surging Strikes)'),
    'stallingMove': ('unwired', 'Protect and its like'),
    'breaksProtect': ('unwired', 'goes through Protect and its like'),
    'thawsTarget': ('unwired', "thaws a frozen target (the engine does it by the move's type and by name)"),
    'sleepUsable': ('read', 'engine/rules/status_settle.py: moves usable while asleep (Snore, Sleep Talk)'),
    'noPPBoosts': ('unwired', 'PP Up and PP Max do not raise its PP'),
    'pressureTarget': ('unwired', 'what Pressure costs it when it is aimed at several'),
    'selfBoost': ('unwired', 'its change of stats is the move itself, not an effect that Shield Dust can stop'),
    'stealsBoosts': ('unwired', "takes the target's raised stats (Spectral Thief)"),
    'noSketch': ('unwired', 'cannot be copied by Sketch'),
    'noMetronome': ('unwired', 'cannot be called by Metronome'),
    'nonGhostTarget': ('unwired', 'its text speaks of a Ghost, but needs no Ghost as the target'),
    'hasCrashDamage': ('read', 'engine/rules/ability_query.py reckless: Jump Kick and High Jump Kick'),
    'mindBlownRecoil': ('unwired', 'pending entry 178'),
    'struggleRecoil': ('read', 'engine/effects/attack.py, engine/queries.py, engine/utils.py: Struggle quarter-max-HP direct recoil and typeless attack'),
    'onDamagePriority': ('unwired', 'a hook of the simulator the data was taken from, not a number a rule can read'),
    'onTryHit': ('unwired', 'a hook of the simulator the data was taken from, not a number a rule can read'),
    'smartTarget': ('unwired', 'in a battle of two against two: aimed at one of a pair'),
    'tracksTarget': ('unwired', 'follows a target that leaves the field and comes back'),
    'useSourceDefensiveAsOffensive': ('unwired', "its damage is worked out with the user's Defense (Body Press)"),
    'useTargetOffensive': ('unwired', "its damage is worked out with the target's Attack (Foul Play)"),
    # text, or what says which generation a row belongs to
    'desc': ('text', 'the description, shown by the page'),
    'shortDesc': ('text', 'the short description'),
    'contestType': ('text', 'the contest it belongs to (Cool, Beautiful...): no bearing on a battle'),
    'num': ('number', 'the move\'s number; the rows after %d are not of the seventh generation' % LAST_MOVE_NUMBER),
    'isNonstandard': ('number', 'Past: not in the ninth generation (still of the seventh); CAP, Future...: never'),
    'isZ': ('later', 'a Z move\'s own row'),
    'isMax': ('later', 'a Dynamax move\'s own row'),
    'maxMove': ('later', 'the Dynamax move a move becomes'),
    'realMove': ('later', 'the move a Z or Max move is made of'),
}

# ---- the fields of the pokedex
DEX_FIELDS = {
    'name': ('read', 'the species, with its form: what the engine compares a Pokemon by'),
    'types': ('read', 'engine/queries.py, engine/mon.py, engine/project.py, engine/pokemon.py'),
    'baseStats': ('read', 'engine/pokemon.py, engine/mon.py'),
    'abilities': ('read', 'the abilities a species can have: engine/mon.py (a form\'s own), the team reader\'s check'),
    'weightkg': ('read', 'engine/mon.py, engine/project.py, engine/pokemon.py'),
    'gender': ('read', 'engine/pokemon.py, engine/mon.py, engine/turn.py, engine/project.py, engine/observe.py'),
    'evos': ('read', 'engine/pokemon.py: whether a Pokemon can evolve (the engine makes no Pokemon evolve)'),
    'baseSpecies': ('read by the team reader', 'data/teams.py: where a form comes from'),
    'changesFrom': ('read by the team reader', 'data/teams.py'),
    'otherFormes': ('read by the team reader', 'data/teams.py'),
    # no code reads it
    'baseForme': ('unwired', 'the form that a form is a form of (the team reader follows baseSpecies and changesFrom)'),
    'forme': ('unwired', "the form's own name, after the species'"),
    'formeOrder': ('unwired', 'the order the forms of a species are listed in'),
    'cosmeticFormes': ('read by the team reader', 'forms that look different and play the same (mapped to base species by data/teams.py)'),
    'requiredAbility': ('unwired', 'what a form needs to be sent out as it'),
    'requiredItem': ('unwired', 'a form that is sent out only while it holds it'),
    'requiredItems': ('unwired', 'a form that is sent out only while it holds one of them'),
    'requiredMove': ('unwired', 'a form that is sent out only while it has that move'),
    'evoType': ('unwired', 'evolution is not in the engine'),
    'evoLevel': ('unwired', 'evolution is not in the engine'),
    'evoItem': ('unwired', 'evolution is not in the engine'),
    'evoMove': ('unwired', 'evolution is not in the engine'),
    'evoCondition': ('unwired', 'evolution is not in the engine'),
    'prevo': ('unwired', 'what a species evolves from: evolution is not in the engine'),
    'battleOnly': ('unwired', 'a form that is on the field only while it battles'),
    # text, or another generation's mechanics
    'color': ('text', 'the colour of a Pokemon in the list of a team'),
    'tier': ('text', 'the tier Showdown ranks a species in; not the tiers of the preset teams'),
    'tags': ('text', 'legendary, mythical...: shown by the team browser'),
    'eggGroups': ('text', 'for breeding: no bearing on a battle'),
    'genderRatio': ('text', 'how often a species is female: no bearing on a battle (the engine reads the gender a Pokemon has)'),
    'heightm': ('text', 'the height in metres: no bearing on a battle (the weight is read)'),
    'maxHP': ('text', 'one row has it (Shedinja); the engine computes every other\'s'),
    'num': ('number', 'the species\'s number of the National Dex; the rows after 809 are another generation\'s'),
    'gen': ('number', 'the generation a species belongs to, where it is not the first'),
    'isNonstandard': ('number', 'Past: not in the ninth generation; CAP, Future...: never'),
    'canGigantamax': ('later', 'Dynamax and Gigantamax are of the eighth generation'),
    'cannotDynamax': ('later', 'Dynamax and Gigantamax are of the eighth generation'),
    'canHatch': ('later', 'eggs are not in the engine'),
}


# ---- ids and names
def rows(kind):
    """``{id: row}`` of one of the tables of names (an ability's or an item's), or of the move table."""
    return {'ability': ABILITIES, 'item': ITEMS, 'move': Moves}[kind]


def name_of(kind, one):
    """The name the data gives an id; ``KeyError`` when there is no such id."""
    return rows(kind)[one][0] if kind in ('ability', 'item') else rows(kind)[one]['name']


def id_of(kind, name):
    """The id of a name of the game; ``None`` when the data has no such name."""
    return _by_name(kind).get(name)


_NAMES = {}


def _by_name(kind):
    if kind not in _NAMES:
        _NAMES[kind] = {name_of(kind, one): one for one in rows(kind)}
    return _NAMES[kind]


def of_the_generation(kind, one):
    """Whether a row is of the seventh generation: a move by its number, an ability and an item by the generation
    that introduced them; what is CAP or from another generation is not."""
    row = rows(kind)[one]
    if kind == 'move':
        number = row.get('num')
        return isinstance(number, int) and number <= LAST_MOVE_NUMBER and row.get('isNonstandard') not in ('CAP', 'Future', 'Custom')
    return row[2] is not None and row[2] <= GENERATION and row[3] not in ('CAP', 'Future', 'Custom')


def species_key(species):
    """The key of the pokedex for the name of a species as a team sheet writes it (lower case, without what is not a
    letter or a digit)."""
    return ''.join(c for c in species.lower() if c.isalnum())
