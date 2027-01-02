import random
import re
import unicodedata
from engine.pokemon import Pokemon
import pickle
import os
import sys

from data.pokedex import pokedex

from data.stats import Nature


from data.keys import dex_key


#path = os.path.abspath(__file__)
path = getattr(sys, '_MEIPASS',  os.path.dirname(os.path.abspath(__file__)))
if 'MEI' not in path:
    path += '/..'


class TeamParseError(Exception):
    """Showdown team sheet could not be parsed."""
    pass


_TEAM_SHEET_REGEX = None

# preset files are ``NNN_slug.txt`` (or legacy bare ``NNN``); the number is the id
_TEAM_FILE_REGEX = re.compile(r'^(?:([0-9]+)(?:_.*)?\.txt|([0-9]+))$')

# metadata lines a Showdown export may carry that the engine has no use for
_TEAM_META_FIELDS = ('Ability', 'EVs', 'IVs', 'Shiny')
_TEAM_META_LINE = re.compile(r'^([A-Za-z][A-Za-z ]*?):')
# ``Nickname (Species) (M) @ Item`` or ``Nickname (Species)``; a lone ``(M)``/``(F)`` is a gender mark
_TEAM_NICKNAME_LINE = re.compile(r'^(.+?) \(([^()]+)\)((?: \([MF]\))?)?(?: @ (.+))?$')
# ``Species (M) @ Item`` -> species part + trailing gender/item suffix
_TEAM_SPECIES_TAIL = re.compile(r'^(.+?)((?: \([MF]\))?(?: @ .+)?)$')

# Showdown also exports default cosmetic / default-battle form suffixes that are omitted from
# ``cosmeticFormes`` / ``otherFormes`` because the base entry in data/pokedex.py IS that form
# (pending issue 87).  Non-default / battle-distinct forms (Floette-Eternal, Minior-Meteor,
# Aegislash-Blade, Gastrodon-East, ...) already have their own pokedex entries and are never
# remapped because ``dex_key(species) in pokedex`` is checked first.
_DEFAULT_FORM_ALIASES = {
    # cosmetic defaults of species that carry cosmeticFormes (plus Mothim)
    'vivillonmeadow': 'Vivillon',
    'unowna': 'Unown',
    'deerlingspring': 'Deerling',
    'sawsbuckspring': 'Sawsbuck',
    'shelloswest': 'Shellos',
    'gastrodonwest': 'Gastrodon',
    'flabebered': 'Flabébé',
    'floettered': 'Floette',
    'florgesred': 'Florges',
    'furfrounatural': 'Furfrou',
    'burmyplant': 'Burmy',
    'mothimplant': 'Mothim',
    'mothimsandy': 'Mothim',
    'mothimtrash': 'Mothim',
    'miniorred': 'Minior',
    'alcremievanillacream': 'Alcremie',
    # default battle-form names Showdown writes on export
    'aegislashshield': 'Aegislash',
    'basculinredstriped': 'Basculin',
    'cherrimovercast': 'Cherrim',
    'darmanitanstandard': 'Darmanitan',
    'darmanitangalarstandard': 'Darmanitan-Galar',
    'giratinaaltered': 'Giratina',
    'gourgeistaverage': 'Gourgeist',
    'hoopaconfined': 'Hoopa',
    'indeedeem': 'Indeedee',
    'keldeoordinary': 'Keldeo',
    'landorusincarnate': 'Landorus',
    'lycanrocmidday': 'Lycanroc',
    'meloettaaria': 'Meloetta',
    'mimikyudisguised': 'Mimikyu',
    'morpekofullbelly': 'Morpeko',
    'oricoriobaile': 'Oricorio',
    'pumpkabooaverage': 'Pumpkaboo',
    'shayminland': 'Shaymin',
    'thundurusincarnate': 'Thundurus',
    'tornadusincarnate': 'Tornadus',
    'toxtricityamped': 'Toxtricity',
    'urshifusinglestrike': 'Urshifu',
    'wishiwashisolo': 'Wishiwashi',
    'xerneasactive': 'Xerneas',
    'zygarde50': 'Zygarde',
}
_COSMETIC_FORM_MAP = None


def _cosmetic_form_map():
    """``dex_key(form) -> canonical species name`` for every entry listed in ``pokedex[*]['cosmeticFormes']``
    plus Showdown's default form suffixes (pending issue 87)."""
    global _COSMETIC_FORM_MAP
    if _COSMETIC_FORM_MAP is None:
        mapping = dict(_DEFAULT_FORM_ALIASES)
        for base_key, entry in pokedex.items():
            for forme in entry.get('cosmeticFormes') or ():
                fk = dex_key(forme)
                if fk not in pokedex:
                    mapping[fk] = unicodedata.normalize('NFC', entry['name'])
        _COSMETIC_FORM_MAP = mapping
    return _COSMETIC_FORM_MAP


def _canonical_species(name):
    """Resolve a cosmetic or Showdown default form name to its canonical pokedex species name;
    real distinct forms already in ``pokedex`` and unknown names are returned unchanged."""
    key = dex_key(name)
    if key in pokedex:
        return name
    mapped = _cosmetic_form_map().get(key)
    if mapped is not None:
        return mapped
    if key.startswith('minior') and key.endswith('meteor') and 'miniormeteor' in pokedex:
        return 'Minior-Meteor'
    return name


def _team_regex():
    global _TEAM_SHEET_REGEX
    if _TEAM_SHEET_REGEX is None:
        info = r'^(?P<Name>[a-zA-Z0-9 \-\.\'’:%À-ɏ̀-ͯ]+?)(?: \((?P<Gender>[MF])\))?(?: @ (?P<Item>[a-zA-Z ]+))?'
        ability = r'\n(Ability:\s(?P<Ability>[a-zA-Z0-9 \-]+))'
        shiny = r'(\nShiny:\s(?P<Shiny>[a-zA-Z]+))?'
        evs = r'(\nEVs:\s((?P<hp>[0-9]+)\sHP)?(\s\/\s)?((?P<atk>[0-9]+)\sAtk)?(\s\/\s)?((?P<def>[0-9]+)\sDef)?(\s\/\s)?((?P<spa>[0-9]+)\sSpA)?(\s\/\s)?((?P<spd>[0-9]+)\sSpD)?(\s\/\s)?((?P<spe>[0-9]+)\sSpe)?)?'
        ivs = r'(\nIVs:\s((?P<ihp>[0-9]+)\sHP)?(\s\/\s)?((?P<iatk>[0-9]+)\sAtk)?(\s\/\s)?((?P<idef>[0-9]+)\sDef)?(\s\/\s)?((?P<ispa>[0-9]+)\sSpA)?(\s\/\s)?((?P<ispd>[0-9]+)\sSpD)?(\s\/\s)?((?P<ispe>[0-9]+)\sSpe)?)?'
        nature = r'(\n(?P<Nature>[a-zA-Z]+)\sNature)?'
        # exports differ in where the nature line goes: before the IVs (pokepast.es) or after
        # them (data.pkmn.cc), so both places are tried
        nature_after_ivs = r'(\n(?P<Nature2>[a-zA-Z]+)\sNature)?'
        move1 = r'(\n\-\s(?P<Move1>[a-zA-Z0-9 \-\[\]\']+))'
        move2 = r'(\n\-\s(?P<Move2>[a-zA-Z0-9 \-\[\]\']+))?'
        move3 = r'(\n\-\s(?P<Move3>[a-zA-Z0-9 \-\[\]\']+))?'
        move4 = r'(\n\-\s(?P<Move4>[a-zA-Z0-9 \-\[\]\']+))?'
        _TEAM_SHEET_REGEX = info + ability + shiny + evs + nature + ivs + nature_after_ivs + move1 + move2 + move3 + move4
    return _TEAM_SHEET_REGEX


def normalize_team_text(text):
    """Bring a Showdown team sheet into the shape the sheet regex expects.

    Starts from what `_tidy_team_text` gives (one line ending, no blanks at
    the end of a line or around the team) and then:

    - drops metadata lines the engine has no use for (``Happiness:``,
      ``Pokeball:``, ``OT:`` ...), keeping Ability/EVs/IVs/Shiny;
    - strips team nicknames (``Battlerock (Kommo-o) (M) @ Leftovers`` becomes
      ``Kommo-o (M) @ Leftovers``): the engine keys everything off species
      names.
    """
    lines = []
    first_of_set = True
    for line in _tidy_team_text(text).split('\n'):
        if not line:                      # a blank line: what separates two sets
            lines.append('')
            first_of_set = True
            continue
        if first_of_set:
            m = _TEAM_NICKNAME_LINE.match(line)
            if m and m.group(2) not in ('M', 'F'):
                line = m.group(2) + (m.group(3) or '') + (' @ ' + m.group(4) if m.group(4) else '')
            sm = _TEAM_SPECIES_TAIL.match(line)
            if sm:
                canon = _canonical_species(sm.group(1).strip())
                if canon != sm.group(1).strip():
                    line = canon + sm.group(2)
        else:
            m = _TEAM_META_LINE.match(line)
            if m and m.group(1) not in _TEAM_META_FIELDS:
                continue
        lines.append(line)
        first_of_set = False
    return '\n'.join(lines)


def _species_abilities(key):
    """Every ability the species ``key``, its base species or one of its formes can carry.

    Showdown exports a pre-transform ability on forme entries (Drought on
    Groudon-Primal, the mega ability on megas), so the pool has to cover the
    whole forme family around ``key``.  None if the species is unknown.
    """
    names = set()
    seen = set()
    frontier = [key]
    while frontier:
        k = frontier.pop()
        if k in seen or k not in pokedex:
            continue
        seen.add(k)
        dex = pokedex[k]
        names.update(str(v) for v in (dex.get('abilities') or {}).values())
        for ref in ('otherFormes', 'baseSpecies', 'changesFrom'):
            refs = dex.get(ref) or []
            if isinstance(refs, str):          # baseSpecies/changesFrom are single names
                refs = [refs]
            for name in refs:
                if isinstance(name, str):
                    frontier.append(dex_key(name))
    return names or None


# the neutral natures: legal in Showdown, `gen_stats` just applies no boost
NEUTRAL_NATURES = ('Hardy', 'Docile', 'Serious', 'Bashful', 'Quirky')


def legality_problems(pkms):
    """The data-level legality problems of a parsed team, placed: one ``(slot, field,
    message)`` per problem, ``slot`` being the index of the Pokémon in the team and ``field``
    the part of its set the problem is about (``'nature'``, ``'ability'``, ``'evs'`` or
    ``'ivs'``).  What is checked is what ``legality_errors`` says; the messages are theirs."""
    problems = []
    for slot, p in enumerate(pkms):
        key = dex_key(p.name)
        abilities = _species_abilities(key)
        if p.nature is not None and p.nature not in Nature and p.nature not in NEUTRAL_NATURES:
            problems.append((slot, 'nature', '%s: nature %s is not a real nature' % (p.name, p.nature)))
        if p.ability and abilities and p.ability not in abilities:
            problems.append((slot, 'ability', '%s: ability %s is not one of the species abilities' % (p.name, p.ability)))
        ev_total = sum(v or 0 for v in (p.evs or {}).values())
        if ev_total > 510:
            problems.append((slot, 'evs', '%s: %d total EVs' % (p.name, ev_total)))
        if any((v or 0) > 252 for v in (p.evs or {}).values()):
            problems.append((slot, 'evs', '%s: more than 252 EVs in one stat' % p.name))
        if any((v or 0) > 31 for v in (p.ivs or {}).values()):
            problems.append((slot, 'ivs', '%s: more than 31 IVs in one stat' % p.name))
    return problems


def legality_errors(pkms):
    """Data-level legality problems of a parsed team, as human-readable strings.

    What the engine data can answer: EV and IV budgets, natures (unset or one
    of the neutral six is legal and gets no boost; anything else unknown is a
    typo), and abilities the species, its base species or one of its formes
    can carry. Repeated species are allowed: the engine accepts them and the
    test suites build cloned-mon teams on purpose. Tier bans are out of
    scope: the engine has no ban list.
    """
    return [message for _, _, message in legality_problems(pkms)]


def validate_team_legality(pkms):
    """True if the team may battle: `legality_errors` finds no problem."""
    return not legality_errors(pkms)


# The tiers of the presets.  Every preset belongs to exactly one, by the collection it comes
# from, and a game is between two teams of one tier: a random team is drawn from a tier, never
# from all the presets.  001-051 and 152 are the teams the project began with (OU teams; 051 and
# 152 carry a species that is Uber in the final gen 7 lists), 052-151 are the gen7ou collection,
# 153-391 gen7ubers and 392-501 gen7uu.  A new collection gets a row here.  A file added to
# team/ outside these ranges belongs to no tier: it loads by its number, but is on the list of
# no tier and meets no other team in a random pair.
TIERS = ('ou', 'ubers', 'uu')
TIER_LABELS = {'ou': 'OU', 'ubers': 'Ubers', 'uu': 'UU'}
# Power order from lowest to highest: a team may play in its own tier or any higher tier
# (e.g. a UU team may enter OU or Ubers), never in a lower tier (e.g. OU cannot enter UU).
TIER_ORDER = ('uu', 'ou', 'ubers')
TIER_RANK = {tier: rank for rank, tier in enumerate(TIER_ORDER)}
PRESET_TIERS = {'ou': (1, 152), 'ubers': (153, 391), 'uu': (392, 501)}    # first and last id, both included


def allowed_match_tiers(team_tier):
    """Matchmaking tiers a team of ``team_tier`` is allowed to enter, in ascending rank order
    (``TIER_ORDER``: UU -> OU -> Ubers).  A team may play in its own tier or any higher tier
    (UU -> UU/OU/Ubers, OU -> OU/Ubers, Ubers -> Ubers).  Untiered (``None``) allows all named tiers."""
    if team_tier not in TIER_RANK:
        return tuple(TIER_ORDER)
    rank = TIER_RANK[team_tier]
    return tuple(tier for tier in TIER_ORDER if TIER_RANK[tier] >= rank)


def can_play_in_tier(team_tier, match_tier):
    """Whether a team of ``team_tier`` may enter a matchmaking queue of ``match_tier``.
    Lower-tier teams may play up (e.g. UU in OU/Ubers, OU in Ubers), higher-tier teams may
    never play down (e.g. OU in UU, Ubers in OU/UU).  Legacy untiered teams (``None``) only
    enter untiered queues unless paired with an explicit named tier."""
    if match_tier is None:
        return team_tier is None
    if team_tier is None:
        return match_tier in TIER_RANK
    if team_tier not in TIER_RANK or match_tier not in TIER_RANK:
        return False
    return TIER_RANK[team_tier] <= TIER_RANK[match_tier]


def tier_mismatch_notice(team_tier, match_tier):
    """English recommendation notice when a team enters a higher matchmaking tier than its own,
    else ``''`` (pending issue 89)."""
    if team_tier in TIER_RANK and match_tier in TIER_RANK and TIER_RANK[match_tier] > TIER_RANK[team_tier]:
        return ('Your %s team is playing up in %s; %s tier is recommended for a fairer match.'
                % (TIER_LABELS[team_tier], TIER_LABELS[match_tier], TIER_LABELS[team_tier]))
    return ''


def preset_tier(tid):
    """The tier preset ``tid`` belongs to, ``None`` when no tier has it."""
    tid = int(tid)
    for tier, (first, last) in PRESET_TIERS.items():
        if first <= tid <= last:
            return tier
    return None


def list_preset_team_ids(tier=None):
    """Preset ids: numeric prefixes of the team files under team/ (``NNN_slug.txt``), those
    of ``tier`` when one is given."""
    if tier is not None and tier not in TIERS:
        raise TeamParseError('没有 %s 这个分级' % tier)
    team_dir = os.path.join(path, 'team')
    if not os.path.isdir(team_dir):
        return []
    ids = set()
    for name in os.listdir(team_dir):
        m = _TEAM_FILE_REGEX.match(name)
        if m:
            tid = int(m.group(1) or m.group(2))
            if tier is None or preset_tier(tid) == tier:
                ids.add(tid)
    return sorted(ids)


def pool_of_one_tier(rng, ids):
    """``ids`` when they are presets of one tier, else the presets among them of a tier ``rng`` draws.

    Two teams drawn from what this returns are of one tier.  A pool of one tier costs no random
    number, so the games drawn from it come out as they did before there were tiers.  Presets of
    no tier are left out when there are others: no team is of their tier.  They pair among
    themselves when that is all there is.
    """
    by_tier = {}
    for tid in ids:
        by_tier.setdefault(preset_tier(tid), []).append(tid)
    if len(by_tier) <= 1:
        return ids
    return by_tier[rng.choice([tier for tier in TIERS if tier in by_tier])]


def preset_team_path(tid):
    """Resolve a preset id to its file under team/ (``NNN_slug.txt`` or bare ``NNN``)."""
    tid = int(tid)
    team_dir = os.path.join(path, 'team')
    matches = []
    for name in os.listdir(team_dir):
        m = _TEAM_FILE_REGEX.match(name)
        if m and int(m.group(1) or m.group(2)) == tid:
            matches.append(name)
    if not matches:
        raise TeamParseError(f'预置队伍文件不存在: {tid}')
    # one id, one file; a bare-number leftover next to NNN_slug.txt loses
    matches.sort(key=lambda name: ('_' not in name, name))
    return os.path.join(team_dir, matches[0])


def _tidy_team_text(text):
    """Team text as the parser wants it: one line ending, no blanks at the end of a
    line or around the team.  Blank lines, one or more, are what separates two sets."""
    text = str(text).replace('\r\n', '\n').replace('\r', '\n')
    return '\n'.join(line.rstrip() for line in text.split('\n')).strip()


def parse_team_sheet(text, rng=None):
    """
    Parse Showdown-style team text into a list of Pokemon.
    Raises TeamParseError on failure. Rule legality (EV budgets, natures,
    abilities) is a separate layer: `validate_team_legality` / `legality_errors`.

    The gender of a Pokemon the sheet does not give is drawn when it is built:
    from `rng` when the caller hands one in (a battle that owns its generator),
    else from the module's `random`.
    """
    if not text or not str(text).strip():
        raise TeamParseError('队伍文本为空')
    text = normalize_team_text(text)
    pkms = []
    for pm in re.split(r'\n\s*\n', text):       # the sets: one or more blank lines apart
        if not pm.strip():
            continue
        pkms.append(_parse_set(pm, rng))         # the first set that cannot be read ends the parse
    if len(pkms) != 6:
        raise TeamParseError(f'需要恰好 6 只宝可梦，当前为 {len(pkms)} 只')
    return pkms


def _parse_set(block, rng=None):
    """The ``Pokemon`` the engine builds from one set (a block) of a normalized team sheet.
    Raises ``TeamParseError`` at what keeps the set from being read."""
    m = re.search(_team_regex(), block)
    if not m:
        raise TeamParseError(f'无法解析队伍片段:\n{block[:200]}…' if len(block) > 200 else f'无法解析队伍片段:\n{block}')
    # The regex stops a move name at a "/", so "Toxic/Haze" reads as Toxic and every move
    # line after it is lost.
    undecided = [line[2:].strip() for line in block.split('\n') if line.startswith('- ') and '/' in line]
    if undecided:
        raise TeamParseError(f'招式还没有定下来: "{undecided[0]}" 是两个选项，每行只能写一个招式')
    res = m.groupdict()
    if res.get('Nature') is None:                # the nature line may come after the IVs
        res['Nature'] = res.get('Nature2')
    res.pop('Nature2', None)
    # The engine plays four move slots and nothing else.  Count what was read, not what is
    # written: a set whose lines are in an order the regex does not know loses them all.
    read = sum(1 for i in range(4) if res.get('Move%d' % (i + 1)))
    if read < 4:
        raise TeamParseError(f'{res.get("Name")} 没有读到 4 个招式（读到 {read} 个）: 引擎按 4 个招式槽运作，每只宝可梦都要写满')
    written = sum(1 for line in block.split('\n') if line.startswith('- '))
    if written > 4:
        raise TeamParseError(f'{res.get("Name")} 写了 {written} 个招式: 引擎按 4 个招式槽运作，多余的招式读不进来')
    if res.get('Lv') is None:
        res['Lv'] = 100
    try:
        return Pokemon(res, rng=rng)
    except Exception as e:
        raise TeamParseError(f'构建宝可梦失败: {e}') from e


def parse_team_sets(text):
    """A team sheet set by set, for showing where it goes wrong.

    Returns ``(sets, error)`` and raises nothing.  ``sets`` holds one ``(pokemon, problem)``
    pair per set of the sheet, in its order: the ``Pokemon`` the engine builds from the set
    and ``None``, or ``None`` and the ``TeamParseError`` the set raises.  ``error`` is the
    ``TeamParseError`` raised for the sheet as a whole (no text, or not six sets), or
    ``None``.  Every set is read, also the ones after the first that fails: what a battle
    may load is still ``parse_team_sheet``'s to say.
    """
    if not text or not str(text).strip():
        return [], TeamParseError('队伍文本为空')
    sets = []
    for block in re.split(r'\n\s*\n', normalize_team_text(text)):
        if not block.strip():
            continue
        try:
            sets.append((_parse_set(block), None))
        except TeamParseError as e:
            sets.append((None, e))
    error = None
    if len(sets) != 6:
        error = TeamParseError(f'需要恰好 6 只宝可梦，当前为 {len(sets)} 只')
    return sets, error


def read_team_by_id(tid, rng=None):
    """Load preset team file team/<id> or team/<id>_<slug>.txt (no random choice of the team)."""
    team_file = preset_team_path(tid)
    with open(team_file, 'r', encoding='utf-8', errors='replace') as f:
        s = f.read()
    return parse_team_sheet(s, rng=rng)
def read_set():
    with open(path+'/team/ou.txt', 'r') as f:
        s = f.read()
    info = r'^(?P<Name>[a-zA-Z0-9 \-\.\'’:%À-ɏ̀-ͯ]+?)(?: \((?P<Gender>[MF])\))?(?: @ (?P<Item>[a-zA-Z ]+))?'
    ability = r'\n(Ability:\s(?P<Ability>[a-zA-Z0-9 \-]+))'
    shiny = r'(\nShiny:\s(?P<Shiny>[a-zA-Z]+))?'
    evs = r'(\nEVs:\s((?P<hp>[0-9]+)\sHP)?(\s\/\s)?((?P<atk>[0-9]+)\sAtk)?(\s\/\s)?((?P<def>[0-9]+)\sDef)?(\s\/\s)?((?P<spa>[0-9]+)\sSpA)?(\s\/\s)?((?P<spd>[0-9]+)\sSpD)?(\s\/\s)?((?P<spe>[0-9]+)\sSpe)?)?'
    ivs = r'(\nIVs:\s((?P<ihp>[0-9]+)\sHP)?(\s\/\s)?((?P<iatk>[0-9]+)\sAtk)?(\s\/\s)?((?P<idef>[0-9]+)\sDef)?(\s\/\s)?((?P<ispa>[0-9]+)\sSpA)?(\s\/\s)?((?P<ispd>[0-9]+)\sSpD)?(\s\/\s)?((?P<ispe>[0-9]+)\sSpe)?)?'
    nature = r'(\n(?P<Nature>[a-zA-Z]+)\sNature)?'
    move1 = r'(\n\-\s(?P<Move1>[a-zA-Z0-9 \-\[\]]+))'
    move2 = r'(\n\-\s(?P<Move2>[a-zA-Z0-9 \-\[\]]+))?'
    move3 = r'(\n\-\s(?P<Move3>[a-zA-Z0-9 \-\[\]]+))?'
    move4 = r'(\n\-\s(?P<Move4>[a-zA-Z0-9 \-\[\]]+))?'
    total = info + ability + shiny + evs + ivs + nature + move1 + move2 + move3 + move4
    pms = s.split('\n\n')

    pkm_sets = {}
    pkm_dicts = {}
    for pm in pms[:-1]:
        res = re.search(total, pm).groupdict()
        if 'Lv' not in res:
            res['Lv'] = 100
        pkm = Pokemon(res)
        name = pkm.name
        if name in pkm_sets:
            pkm_sets[name].append(pkm)
            pkm_dicts[name].append(res)
        else:
            pkm_sets[name] = [pkm]
            pkm_dicts[name] = [res]

    with open(path+'/team/ou.pkl', 'wb') as f:
        pickle.dump(pkm_sets, f)

    with open(path+'/team/ou.py', 'w') as f:
        f.write('ou_sets=' + str(pkm_dicts))


def read_team(tid=0, tier=None):
    """Load preset team by id; tid==0 picks a random preset from team/, of ``tier`` when one
    is given and of any tier otherwise.  ``tier`` decides the random draw only: a preset given
    by its number is loaded whatever its tier."""
    ids = list_preset_team_ids(tier)
    if not ids:
        if tier is not None:
            raise TeamParseError('%s 分级下没有数字命名的预置队伍文件' % TIER_LABELS[tier])
        raise TeamParseError('team 目录下没有数字命名的预置队伍文件')
    if tid == 0:
        tid = random.choice(ids)
    else:
        tid = int(tid)
    print(path)
    print(tid)
    team_file = preset_team_path(tid)
    with open(team_file, 'r', encoding='utf-8', errors='replace') as f:
        s = f.read()
    return parse_team_sheet(s)


if __name__ == '__main__':
    for i in range(28, 35):
        print(i)
        read_team(i)
