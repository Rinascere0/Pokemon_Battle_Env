# -*- coding: utf-8 -*-
"""Preset team catalog, tags and search matching -- no Qt dependency.

Split out of ``ui/dialogs/team_browser.py`` so ``app/web_server.py`` can serve ``/api/config``
and ``/api/presets`` without importing PyQt5 (pending issue 165).  ``ui/dialogs/team_browser.py``
re-exports every public name here for the desktop widgets and existing tests.
"""
import os
import re

from data import teams as read_team
from engine.rules.items import MEGA_STONES as mega_stones, Z_CRYSTALS as z_crystals

TAGS = ('HO', 'Balance', 'Bulky Offense', 'Stall', 'Rain', 'Sun', 'Sand', 'Snow',
        'Trick Room', 'Screens', 'Mega', 'Z')
_NAME_WORDS = {'ho': 'HO', 'balance': 'Balance', 'bo': 'Bulky Offense', 'stall': 'Stall',
               'rain': 'Rain', 'sun': 'Sun', 'sand': 'Sand', 'snow': 'Snow', 'screens': 'Screens',
               'trickroom': 'Trick Room'}
# file names whose words are run together (the later collections are named after the thread
# they came from): only these long, unambiguous words are looked for in them
_RUN_TOGETHER_WORDS = {'bulkyoffense': 'Bulky Offense', 'balance': 'Balance', 'stall': 'Stall',
                       'screens': 'Screens', 'trickroom': 'Trick Room'}
_ABILITY_TAGS = {'Drizzle': 'Rain', 'Primordial Sea': 'Rain', 'Drought': 'Sun', 'Desolate Ember': 'Sun',
                 'Sand Stream': 'Sand', 'Snow Warning': 'Snow'}
_MOVE_TAGS = {'Rain Dance': 'Rain', 'Sunny Day': 'Sun', 'Sandstorm': 'Sand', 'Hail': 'Snow',
              'Trick Room': 'Trick Room', 'Reflect': 'Screens', 'Light Screen': 'Screens',
              'Aurora Veil': 'Screens'}
# words of a file name that are written in capitals
_ACRONYMS = {'ho', 'bo', 'sd', 'dd', 'cm', 'np', 'z'}


def loaded_species(species):
    """The species as the engine names it once loaded: ``Pokemon`` drops ``-Mega`` and ``-Ash``,
    a mega set is its species holding its stone."""
    return species.split('-Mega')[0].split('-Ash')[0]


def display_name(slug):
    """``'Mawile Magearna HO'`` from ``mawile_magearna_ho``; ``None`` for a slug whose words
    are run together (``usmubersmetagamediscussionp6``): there is no name to make of it."""
    if '_' not in slug:
        return None
    words = [word for word in slug.split('_') if word]
    return ' '.join(word.upper() if word in _ACRONYMS else word[:1].upper() + word[1:] for word in words) or None


def named_tags(slug):
    """The tags the words of a preset's file name say it has."""
    if '_' in slug:
        return set(_NAME_WORDS[word] for word in slug.split('_') if word in _NAME_WORDS)
    lowered = slug.lower()
    return set(tag for word, tag in _RUN_TOGETHER_WORDS.items() if word in lowered)


def inferred_tags(sets):
    """The tags that follow from what the team holds: ``sets`` as ``scan_team`` reads them."""
    tags = set()
    for species, item, ability, moves in sets:
        if item in mega_stones:
            tags.add('Mega')
        if item and (item in z_crystals or item.endswith(' Z')):
            tags.add('Z')
        if ability in _ABILITY_TAGS:
            tags.add(_ABILITY_TAGS[ability])
        for move in moves:
            if move in _MOVE_TAGS:
                tags.add(_MOVE_TAGS[move])
    return tags


def _head(line):
    """``(species, item)`` as written on the first line of a set: ``Nickname (Species) (M) @ Item``
    or ``Species (F) @ Item``.  The species is the one the team is built from, as the team
    reader takes it (``normalize_team_text``)."""
    match = read_team._TEAM_NICKNAME_LINE.match(line)
    if match and match.group(2) not in ('M', 'F'):
        return match.group(2), match.group(4)
    species, _, item = line.partition(' @ ')
    return re.sub(r'\s*\([MF]\)\s*$', '', species), (item or None)


def scan_team(text):
    """One ``(species, item, ability, moves)`` per set of a team sheet, read off its lines:
    its first line, its ``Ability:`` line and its ``- `` lines.  ``species`` and ``item`` are
    as written; ``ability`` may be ``None``; ``moves`` is a list of names."""
    sets = []
    text = str(text).replace('\r\n', '\n').replace('\r', '\n')
    for block in re.split(r'\n\s*\n', text):
        lines = [line.strip() for line in block.split('\n') if line.strip()]
        if not lines:
            continue
        species, item = _head(lines[0])
        ability, moves = None, []
        for line in lines[1:]:
            if line.startswith('- '):
                moves.append(line[2:].strip())
            elif line.startswith('Ability:'):
                ability = line[len('Ability:'):].strip()
        sets.append((species, item, ability, moves))
    return sets


class Preset(object):
    """What the browser shows of one preset, all of it from its file name and its text."""
    __slots__ = ('tid', 'tier', 'file', 'slug', 'name', 'species', 'tags', 'named')

    def __init__(self, tid, file_name, text):
        self.tid = int(tid)
        self.tier = read_team.preset_tier(tid)
        self.file = file_name
        stem = file_name[:-4] if file_name.endswith('.txt') else file_name
        self.slug = stem.partition('_')[2]
        self.name = display_name(self.slug)
        sets = scan_team(text)
        self.species = [loaded_species(species) for species, _, _, _ in sets]
        self.named = named_tags(self.slug)
        found = self.named | inferred_tags(sets)
        self.tags = [tag for tag in TAGS if tag in found]

    @property
    def label(self):
        """The preset's name, or ``Team #163`` when its file name does not give one."""
        return self.name or 'Team #%d' % self.tid

    @property
    def species_line(self):
        return ' · '.join(self.species)

    def tooltip(self):
        lines = ['%s  ·  #%03d' % (self.label, self.tid)]
        lines.append('文件: ' + self.file)
        if self.species:
            lines.append('精灵: ' + self.species_line)
        if self.tags:
            lines.append('标签: ' + ', '.join(
                tag if tag in self.named else tag + '（由队伍内容推得）' for tag in self.tags))
        return '\n'.join(lines)


def preset_files(team_dir=None):
    """``{id: file name}`` of the preset files under team/, choosing between a bare-number
    leftover and ``NNN_slug.txt`` as ``read_team.preset_team_path`` does."""
    team_dir = read_team.path + '/team' if team_dir is None else team_dir
    if not os.path.isdir(team_dir):
        return {}
    found = {}
    for name in os.listdir(team_dir):
        match = read_team._TEAM_FILE_REGEX.match(name)
        if match:
            found.setdefault(int(match.group(1) or match.group(2)), []).append(name)
    return {tid: sorted(names, key=lambda name: ('_' not in name, name))[0] for tid, names in found.items()}


_index = {}                     # (file name, modification time, size) -> Preset


def load_presets(ids):
    """The presets ``ids`` in that order, read from team/; an id without a file is left out.
    Read once for as long as its file stays as it is."""
    files = preset_files()
    presets = []
    for tid in ids:
        try:
            file_name = files.get(int(tid))
        except (TypeError, ValueError):          # not a preset's number: nothing to read
            continue
        if file_name is None:
            continue
        path = os.path.join(read_team.path, 'team', file_name)
        try:
            stat = os.stat(path)
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            continue
        key = (file_name, stat.st_mtime_ns, stat.st_size)
        preset = _index.get(key)
        if preset is None:
            try:
                preset = Preset(tid, file_name, text)
            except Exception:                 # a file the browser cannot make sense of: still listed
                preset = Preset.__new__(Preset)
                preset.tid, preset.tier, preset.file, preset.slug = int(tid), read_team.preset_tier(tid), file_name, ''
                preset.name, preset.species, preset.tags, preset.named = None, [], [], set()
            _index[key] = preset
        presets.append(preset)
    return presets


def forget_presets():
    """Drop what was read, so the next ``load_presets`` reads the files again."""
    _index.clear()


def matches(preset, tokens, tag=None):
    """Whether a preset passes the search ``tokens`` (all of them) and the ``tag`` filter.
    A token is looked for in the name, the file name, the species and the tags, without regard
    to case; a number (``16``, ``#016``) is the preset's own number."""
    if tag is not None and tag not in preset.tags:
        return False
    for token in tokens:
        token = str(token).lower()
        digits = token.lstrip('#')
        if digits.isdigit():
            if int(digits) != preset.tid:
                return False
            continue
        if (token in preset.label.lower() or token in preset.slug.lower()
                or any(token in species.lower() for species in preset.species)
                or any(token in preset_tag.lower() for preset_tag in preset.tags)):
            continue
        return False
    return True
