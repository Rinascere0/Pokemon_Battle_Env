"""The key helpers: how a move, a species, an item is spelled as a key (was engine/queries.py, stage 6b)."""
import re
import unicodedata


def move_to_key(move):
    return move.replace(' ', '').replace('-', '').replace('[', '').replace(']', '').replace('\'', '').lower()


def pkm_to_key(pkm):
    return pkm.replace(' ', '').replace('-', '').replace('’','').lower()


# the small icons are filed without the dots, apostrophes, colons and percent signs of the display
# names (mrmime.png, typenull.png, zygarde10.png), and Flabébé's é is spelled e (flabebe.png)
_ICON_SIGNS = re.compile(r"[.':%]+")
_ACCENT = str.maketrans({'é': 'e', 'É': 'E'})


def icon_key(pkm):
    """The key a small icon of ``pkm`` is filed under in ``icon.zip`` (pending issue 99):
    ``pkm_to_key`` of the name with the punctuation of the display names gone and the accented
    letters ASCII-folded.  Not the dex key: the legacy AI reads the dex through ``pkm_to_key``."""
    return _ICON_SIGNS.sub('', pkm_to_key(pkm).translate(_ACCENT))


# the key of a species in data/pokedex.py: ASCII-folded, lower-cased, letters and digits only
_DEX_KEY = re.compile(r'[^a-z0-9]+')
# data/pokedex.py spells pokestarufo2's display name 'Pokestar UFO-ex'
_DEX_ALIASES = {'pokestarufoex': 'pokestarufo2'}


# the name of a picture the clients keep of an item: its name in lower case, every run of other signs one underscore
_ITEM_KEY = re.compile(r'[^a-z0-9]+')


def dex_key(name):
    """The key of a species in ``data/pokedex.py`` (handles dots, apostrophes, colons, percents and accents)."""
    folded = unicodedata.normalize('NFKD', str(name)).encode('ascii', 'ignore').decode('ascii').lower()
    key = _DEX_KEY.sub('', folded)
    return _DEX_ALIASES.get(key, key)


def item_to_key(item):
    """The name under which the clients keep a picture of an item -- the stones a power of a move takes
    (resource/assets/powers/mega/ and powers/z/): the item's name in lower case, every run of other signs
    one underscore ('Charizardite X' -> 'charizardite_x').  The page's is web/format.js itemKey."""
    return _ITEM_KEY.sub('_', item.lower()).strip('_')


def None2Zero(x, target=0):
    return target if x is None else float(x)
