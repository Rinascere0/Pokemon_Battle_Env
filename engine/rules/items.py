"""Declaration tables for held items (stage 5, batch 5e).

Pure data tables with no imports: the eight item classifications previously defined in ``engine/ids.py``
(which re-exports them under their original names for backwards compatibility across AI, UI, tools and tests).
"""

Z_CRYSTALS = {
    'Buginium Z': 'Bug', 'Darkinium Z': 'Dark', 'Dragonium Z': 'Dragon', 'Electrium Z': 'Electric',
    'Fairium Z': 'Fairy', 'Fightinium Z': 'Fighting', 'Firium Z': 'Fire', 'Flyinium Z': 'Flying',
    'Ghostium Z': 'Ghost', 'Grassium Z': 'Grass', 'Groundium Z': 'Ground', 'Icium Z': 'Ice',
    'Normalium Z': 'Normal', 'Poisonium Z': 'Poison', 'Psychium Z': 'Psychic', 'Rockium Z': 'Rock',
    'Steelium Z': 'Steel', 'Waterium Z': 'Water',
}

# All 17 Gen 7 species-exclusive Z-Crystals (pending issue 82):
# crystal name -> (allowed species tuple, signature base move name, Z-move key in data/moves.py).
# Ultra Burst is not yet implemented, so Necrozma-Dusk-Mane and Necrozma-Dawn-Wings are allowed to
# fire Light That Burns the Sky from Photon Geyser when holding Ultranecrozium Z.
EXCLUSIVE_Z_CRYSTALS = {
    'Pikanium Z': (('Pikachu',), 'Volt Tackle', 'catastropika'),
    'Pikashunium Z': (('Pikachu-Original', 'Pikachu-Hoenn', 'Pikachu-Sinnoh', 'Pikachu-Unova',
                       'Pikachu-Kalos', 'Pikachu-Alola', 'Pikachu-Partner'), 'Thunderbolt', '10000000voltthunderbolt'),
    'Eevium Z': (('Eevee',), 'Last Resort', 'extremeevoboost'),
    'Snorlium Z': (('Snorlax',), 'Giga Impact', 'pulverizingpancake'),
    'Mewnium Z': (('Mew',), 'Psychic', 'genesissupernova'),
    'Decidium Z': (('Decidueye',), 'Spirit Shackle', 'sinisterarrowraid'),
    'Incinium Z': (('Incineroar',), 'Darkest Lariat', 'maliciousmoonsault'),
    'Primarium Z': (('Primarina',), 'Sparkling Aria', 'oceanicoperetta'),
    'Lycanium Z': (('Lycanroc', 'Lycanroc-Midnight', 'Lycanroc-Dusk'), 'Stone Edge', 'splinteredstormshards'),
    'Kommonium Z': (('Kommo-o', 'Kommo-o-Totem'), 'Clanging Scales', 'clangoroussoulblaze'),
    'Mimikium Z': (('Mimikyu', 'Mimikyu-Busted', 'Mimikyu-Totem', 'Mimikyu-Busted-Totem'),
                   'Play Rough', 'letssnuggleforever'),
    'Tapunium Z': (('Tapu Koko', 'Tapu Lele', 'Tapu Bulu', 'Tapu Fini'), "Nature's Madness", 'guardianofalola'),
    'Marshadium Z': (('Marshadow',), 'Spectral Thief', 'soulstealing7starstrike'),
    'Solganium Z': (('Solgaleo', 'Necrozma-Dusk-Mane'), 'Sunsteel Strike', 'searingsunrazesmash'),
    'Lunalium Z': (('Lunala', 'Necrozma-Dawn-Wings'), 'Moongeist Beam', 'menacingmoonrazemaelstrom'),
    'Aloraichium Z': (('Raichu-Alola',), 'Thunderbolt', 'stokedsparksurfer'),
    'Ultranecrozium Z': (('Necrozma-Ultra', 'Necrozma-Dusk-Mane', 'Necrozma-Dawn-Wings'),
                         'Photon Geyser', 'lightthatburnsthesky'),
}

DRIVES = frozenset(('Burn Drive', 'Chill Drive', 'Douse Drive', 'Shock Drive'))

SPECIES_ORBS = {
    'Blue Orb': ('Kyogre', 'Kyogre-Primal'),
    'Red Orb': ('Groudon', 'Groudon-Primal'),
    'Griseous Orb': ('Giratina', 'Giratina-Origin'),
}

MEGA_STONES = {
    'Abomasite': 'Abomasnow', 'Absolite': 'Absol', 'Aerodactylite': 'Aerodactyl', 'Aggronite': 'Aggron',
    'Alakazite': 'Alakazam', 'Altarianite': 'Altaria', 'Ampharosite': 'Ampharos', 'Audinite': 'Audino',
    'Banettite': 'Banette', 'Beedrillite': 'Beedrill', 'Blastoisinite': 'Blastoise',
    'Blazikenite': 'Blaziken', 'Cameruptite': 'Camerupt', 'Charizardite X': 'Charizard',
    'Charizardite Y': 'Charizard', 'Diancite': 'Diancie',
    'Galladite': 'Gallade', 'Garchompite': 'Garchomp', 'Gardevoirite': 'Gardevoir', 'Gengarite': 'Gengar',
    'Glalitite': 'Glalie', 'Gyaradosite': 'Gyarados', 'Heracronite': 'Heracross',
    'Houndoominite': 'Houndoom', 'Kangaskhanite': 'Kangaskhan', 'Latiasite': 'Latias', 'Latiosite': 'Latios',
    'Lopunnite': 'Lopunny', 'Lucarionite': 'Lucario', 'Manectite': 'Manectric', 'Mawilite': 'Mawile',
    'Medichamite': 'Medicham', 'Metagrossite': 'Metagross', 'Mewtwonite X': 'Mewtwo',
    'Mewtwonite Y': 'Mewtwo', 'Pidgeotite': 'Pidgeot', 'Pinsirite': 'Pinsir', 'Sablenite': 'Sableye',
    'Salamencite': 'Salamence', 'Sceptilite': 'Sceptile',
    'Scizorite': 'Scizor', 'Sharpedonite': 'Sharpedo', 'Slowbronite': 'Slowbro', 'Steelixite': 'Steelix',
    'Swampertite': 'Swampert', 'Tyranitarite': 'Tyranitar', 'Venusaurite': 'Venusaur',
}

MEMORIES = {
    'Bug Memory': 'Bug', 'Dark Memory': 'Dark', 'Dragon Memory': 'Dragon', 'Electric Memory': 'Electric',
    'Fairy Memory': 'Fairy', 'Fighting Memory': 'Fighting', 'Fire Memory': 'Fire', 'Flying Memory': 'Flying',
    'Ghost Memory': 'Ghost', 'Grass Memory': 'Grass', 'Ground Memory': 'Ground', 'Ice Memory': 'Ice',
    'Poison Memory': 'Poison', 'Psychic Memory': 'Psychic', 'Rock Memory': 'Rock', 'Steel Memory': 'Steel',
    'Water Memory': 'Water',
}

TYPE_PLATES = {
    'Pixie Plate': 'Fairy', 'Draco Plate': 'Dragon', 'Dread Plate': 'Dark', 'Earth Plate': 'Ground',
    'Fist Plate': 'Fighting', 'Flame Plate': 'Fire', 'Icicle Plate': 'Ice', 'Insect Plate': 'Bug',
    'Iron Plate': 'Steel', 'Meadow Plate': 'Grass', 'Mind Plate': 'Psychic', 'Sky Plate': 'Flying',
    'Splash Plate': 'Water', 'Spooky Plate': 'Ghost', 'Stone Plate': 'Rock', 'Toxic Plate': 'Poison',
    'Zap Plate': 'Electric',
}

HP_BERRIES = {
    'Figy Berry',
    'Wiki Berry',
    'Mago Berry',
    'Aguav Berry',
    'Iapapa Berry',
}

STAT_BERRIES = {
    'Liechi Berry': 'atk',
    'Ganlon Berry': 'def',
    'Salac Berry': 'spe',
    'Petaya Berry': 'spa',
    'Apicot Berry': 'spd',
}

ATTR_BERRIES = {
    'Occa Berry': 'Fire',
    'Passho Berry': 'Water',
    'Wacan Berry': 'Electric',
    'Rindo Berry': 'Grass',
    'Yache Berry': 'Ice',
    'Chople Berry': 'Fighting',
    'Kebia Berry': 'Poison',
    'Shuca Berry': 'Ground',
    'Coba Berry': 'Flying',
    'Payapa Berry': 'Psychic',
    'Tanga Berry': 'Bug',
    'Charti Berry': 'Rock',
    'Kasib Berry': 'Ghost',
    'Haban Berry': 'Dragon',
    'Colbur Berry': 'Dark',
    'Babiri Berry': 'Steel',
    'Chilan Berry': 'Normal',
}

NATURE_GIFT = {
    'Cheri Berry': {'attr': 'Fire', 'pow': 80}, 'Chesto Berry': {'attr': 'Water', 'pow': 80},
    'Pecha Berry': {'attr': 'Electric', 'pow': 80}, 'Rawst Berry': {'attr': 'Grass', 'pow': 80},
    'Aspear Berry': {'attr': 'Ice', 'pow': 80}, 'Leppa Berry': {'attr': 'Fighting', 'pow': 80},
    'Oran Berry': {'attr': 'Poison', 'pow': 80}, 'Persim Berry': {'attr': 'Ground', 'pow': 80},
    'Lum Berry': {'attr': 'Flying', 'pow': 80}, 'Sitrus Berry': {'attr': 'Psychic', 'pow': 80},
    'Figy Berry': {'attr': 'Bug', 'pow': 80}, 'Wiki Berry': {'attr': 'Rock', 'pow': 80},
    'Mago Berry': {'attr': 'Ghost', 'pow': 80}, 'Aguav Berry': {'attr': 'Dragon', 'pow': 80},
    'Iapapa Berry': {'attr': 'Dark', 'pow': 80}, 'Razz Berry': {'attr': 'Steel', 'pow': 80},
    'Bluk Berry': {'attr': 'Fire', 'pow': 90}, 'Nanab Berry': {'attr': 'Water', 'pow': 90},
    'Wepear Berry': {'attr': 'Electric', 'pow': 90}, 'Pinap Berry': {'attr': 'Grass', 'pow': 90},
    'Pomeg Berry': {'attr': 'Ice', 'pow': 90}, 'Kelpsy Berry': {'attr': 'Fighting', 'pow': 90},
    'Qualot Berry': {'attr': 'Poison', 'pow': 90}, 'Hondew Berry': {'attr': 'Ground', 'pow': 90},
    'Grepa Berry': {'attr': 'Flying', 'pow': 90}, 'Tamato Berry': {'attr': 'Psychic', 'pow': 90},
    'Cornn Berry': {'attr': 'Bug', 'pow': 90}, 'Magost Berry': {'attr': 'Rock', 'pow': 90},
    'Rabuta Berry': {'attr': 'Ghost', 'pow': 90}, 'Nomel Berry': {'attr': 'Dragon', 'pow': 90},
    'Spelon Berry': {'attr': 'Dark', 'pow': 90}, 'Pamtre Berry': {'attr': 'Steel', 'pow': 90},
    'Watmel Berry': {'attr': 'Fire', 'pow': 100}, 'Durin Berry': {'attr': 'Water', 'pow': 100},
    'Belue Berry': {'attr': 'Electric', 'pow': 100}, 'Occa Berry': {'attr': 'Fire', 'pow': 80},
    'Passho Berry': {'attr': 'Water', 'pow': 80}, 'Wacan Berry': {'attr': 'Electric', 'pow': 80},
    'Rindo Berry': {'attr': 'Grass', 'pow': 80}, 'Yache Berry': {'attr': 'Ice', 'pow': 80},
    'Chople Berry': {'attr': 'Fighting', 'pow': 80}, 'Kebia Berry': {'attr': 'Poison', 'pow': 80},
    'Shuca Berry': {'attr': 'Ground', 'pow': 80}, 'Coba Berry': {'attr': 'Flying', 'pow': 80},
    'Payapa Berry': {'attr': 'Psychic', 'pow': 80}, 'Tanga Berry': {'attr': 'Bug', 'pow': 80},
    'Charti Berry': {'attr': 'Rock', 'pow': 80}, 'Kasib Berry': {'attr': 'Ghost', 'pow': 80},
    'Haban Berry': {'attr': 'Dragon', 'pow': 80}, 'Colbur Berry': {'attr': 'Dark', 'pow': 80},
    'Babiri Berry': {'attr': 'Steel', 'pow': 80}, 'Chilan Berry': {'attr': 'Normal', 'pow': 80},
    'Liechi Berry': {'attr': 'Grass', 'pow': 100}, 'Ganlon Berry': {'attr': 'Ice', 'pow': 100},
    'Salac Berry': {'attr': 'Fighting', 'pow': 100}, 'Petaya Berry': {'attr': 'Poison', 'pow': 100},
    'Apicot Berry': {'attr': 'Ground', 'pow': 100}, 'Lansat Berry': {'attr': 'Flying', 'pow': 100},
    'Starf Berry': {'attr': 'Psychic', 'pow': 100}, 'Enigma Berry': {'attr': 'Bug', 'pow': 100},
    'Micle Berry': {'attr': 'Rock', 'pow': 100}, 'Custap Berry': {'attr': 'Ghost', 'pow': 100},
    'Jaboca Berry': {'attr': 'Dragon', 'pow': 100}, 'Rowap Berry': {'attr': 'Dark', 'pow': 100},
    'Roseli Berry': {'attr': 'Fairy', 'pow': 80}, 'Kee Berry': {'attr': 'Fairy', 'pow': 100},
    'Maranga Berry': {'attr': 'Dark', 'pow': 100},
}


def z_move_compatible(name, species, move):
    """Whether ``move`` can be upgraded to a Z-Move by ``species`` holding ``name`` (pending issue 82)."""
    if name in Z_CRYSTALS:
        return move['type'] == Z_CRYSTALS[name]
    if name in EXCLUSIVE_Z_CRYSTALS:
        users, base_move, _ = EXCLUSIVE_Z_CRYSTALS[name]
        return species in users and move['name'] == base_move
    return False


def _species_key(name):
    return name.lower().replace('-', '').replace(' ', '')


_SPECIES_ORB_KEYS = {
    orb: frozenset(_species_key(sp) for sp in holders)
    for orb, holders in SPECIES_ORBS.items()
}


def is_unremovable(name, holder=None):
    """Whether ``name`` cannot be removed from ``holder`` (or from anyone when ``holder`` is None).

    Protects type and species-exclusive Z-Crystals, matching Mega Stones, Arceus Plates,
    Silvally Memories, Genesect Drives, and Primal/Griseous Orbs (pending issues 82 & 195).
    Accepts both display names (``Garchomp-Mega``) and normalized dex keys (``garchompmega``).
    """
    if not name:
        return False
    if name in Z_CRYSTALS or name in EXCLUSIVE_Z_CRYSTALS:
        return True
    key = None if holder is None else _species_key(holder)
    if name in MEGA_STONES:
        if key is None:
            return True
        base = _species_key(MEGA_STONES[name])
        return key == base or key.startswith(base + 'mega')
    if name in TYPE_PLATES:
        return key is None or key.startswith('arceus')
    if name in MEMORIES:
        return key is None or key.startswith('silvally')
    if name in DRIVES:
        return key is None or key.startswith('genesect')
    if name in _SPECIES_ORB_KEYS:
        return key is None or key in _SPECIES_ORB_KEYS[name]
    return False
