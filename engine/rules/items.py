"""Declaration tables for held items (stage 5, batch 5e).

Pure data tables with no imports: the eight item classifications previously defined in ``lib/const.py``
(which re-exports them under their original names for backwards compatibility across AI, UI, tools and tests).
Existing quirks are preserved verbatim (e.g. Coba Berry mapped to ``'Fighting'`` in ``ATTR_BERRIES``).
"""

Z_CRYSTALS = {
    'Buginium Z': 'Bug', 'Darkinium Z': 'Dark', 'Dragonium Z': 'Dragon', 'Electrium Z': 'Electric',
    'Fairium Z': 'Fairy', 'Fightinium Z': 'Fighting', 'Firium Z': 'Fire', 'Flyinium Z': 'Flying',
    'Ghostium Z': 'Ghost', 'Grassium Z': 'Grass', 'Groundium Z': 'Ground', 'Icium Z': 'Ice',
    'Normalium Z': 'Normal', 'Poisonium Z': 'Poison', 'Psychium Z': 'Psychic', 'Rockium Z': 'Rock',
    'Steelium Z': 'Steel', 'Waterium Z': 'Water',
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

# Keep the existing Coba Berry -> 'Fighting' entry verbatim (structural batch 5e).
ATTR_BERRIES = {
    'Occa Berry': 'Fire',
    'Passho Berry': 'Water',
    'Wacan Berry': 'Electric',
    'Rindo Berry': 'Grass',
    'Yache Berry': 'Ice',
    'Chople Berry': 'Fighting',
    'Kebia Berry': 'Poison',
    'Shuca Berry': 'Ground',
    'Coba Berry': 'Fighting',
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


# Kept as a shared module-level string object so ``pkm.item is AIR_BALLOON`` reproduces the
# existing ``is 'Air Balloon'`` identity check verbatim across switch_in, damage, and imm_ground
# (pending issue 175).
AIR_BALLOON = 'Air Balloon'


def is_unremovable(name):
    """Whether ``lose_item`` refuses to remove ``name`` (Mega Stones and Z-Crystals)."""
    return name in MEGA_STONES or name in Z_CRYSTALS
