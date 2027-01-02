# -*- coding: utf-8 -*-
"""Team sheet checking and formatting helpers -- no Qt dependency.

Split out of ``ui/dialogs/team_preview.py`` so ``app/web_server.py`` can validate and preview
teams without importing PyQt5 (pending issue 165).  ``ui/dialogs/team_preview.py`` re-exports
every public name here for the desktop setup dialog and existing tests.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from data.pokedex import pokedex
from data.stats import Nature
from engine.rules.items import MEGA_STONES as mega_stones
from data.teams import NEUTRAL_NATURES, legality_problems, parse_team_sets

STATUS_EMPTY, STATUS_INVALID, STATUS_UNCHECKED, STATUS_VALID = 'empty', 'invalid', 'unchecked', 'valid'

STATS = (('hp', 'HP'), ('atk', 'Atk'), ('def', 'Def'), ('spa', 'SpA'), ('spd', 'SpD'), ('spe', 'Spe'))

# the problems of a team as a whole (not of one Pokémon in it)
_WHOLE_TEAM_CODES = ('parse', 'count', 'read', 'check')
# what an issue is about, as the dialog names it
FIELD_NAMES = {'nature': '性格', 'ability': '特性', 'evs': '努力值', 'ivs': '个体值', 'parse': '无法解析',
               'read': '读取', 'count': '数量', 'check': '校验'}


@dataclass
class TeamIssue:
    """One thing wrong with a team.  ``code`` is the part of a set it is about (``nature``,
    ``ability``, ``evs``, ``ivs``), ``parse`` for a set that cannot be read, ``count`` for a
    team that is not six sets, ``read`` for a file that cannot be read, ``check`` for a check
    that failed.  ``slot`` is the Pokémon's place in the team (0 to 5), ``None`` for a set
    that is not read far enough to have one or for the team as a whole."""
    code: str
    slot: Optional[int]
    message: str

    @property
    def where(self) -> str:
        """Where it is, shortly: ``第 2 只 · 努力值``."""
        what = FIELD_NAMES.get(self.code, self.code)
        if self.slot is None:
            return '整支队伍 · ' + what
        return '第 %d 只 · %s' % (self.slot + 1, what)


@dataclass
class TeamCheck:
    """A team text checked: what the engine builds from it, set by set (six ``(pokemon,
    problem)`` pairs, a missing set being ``(None, None)``), what is wrong with it (``issues``,
    empty when all is well) and so its ``status``: ``empty`` (no text), ``invalid``,
    ``unchecked`` (the check itself failed: ``reason`` says why) or ``valid``.  ``revision``
    tells checks apart: the dialog keeps only the one it made last."""
    text: Optional[str] = None
    sets: list = field(default_factory=list)
    issues: List[TeamIssue] = field(default_factory=list)
    status: str = STATUS_EMPTY
    reason: str = ''
    revision: int = 0

    @property
    def built(self) -> int:
        """How many Pokémon the engine builds from the text."""
        return sum(1 for pokemon, _ in self.sets if pokemon is not None)

    @property
    def pokemon(self) -> list:
        return [pokemon for pokemon, _ in self.sets if pokemon is not None]

    def problems_at(self, slot: int) -> List[str]:
        """The messages of the issues about the Pokémon in ``slot``."""
        return [issue.message for issue in self.issues if issue.slot == slot]


def empty_check(revision=0) -> TeamCheck:
    return TeamCheck(revision=revision, status=STATUS_EMPTY)


def unreadable_check(message: str, revision=0) -> TeamCheck:
    """The check of a team whose text could not be read (a file that is gone or closed)."""
    return TeamCheck(status=STATUS_INVALID, revision=revision, issues=[TeamIssue('read', None, message)])


def check_team(text, revision=0, parser=None) -> TeamCheck:
    """Parse and check a team text as the engine would load it.  Never raises: a check that
    cannot be made comes back as ``unchecked`` with its reason."""
    if text is None or not str(text).strip():
        return empty_check(revision)
    try:
        sets, error = (parser or parse_team_sets)(text)
    except Exception as e:                              # not a TeamParseError: the reader itself failed
        return TeamCheck(text=text, revision=revision, status=STATUS_UNCHECKED,
                         reason='解析队伍时出错: %s' % e)
    check = TeamCheck(text=text, revision=revision)
    for pokemon, problem in sets:
        if problem is not None:
            check.issues.append(TeamIssue('parse', len(check.sets), str(problem)))
        check.sets.append((pokemon, problem))
    if error is not None:                               # not six sets: nothing more to say until it is
        check.issues.append(TeamIssue('count', None, str(error)))
    elif check.built:
        try:
            for slot, code, message in legality_problems(check.pokemon):
                check.issues.append(TeamIssue(code, slot, message))
        except Exception as e:
            return TeamCheck(text=text, revision=revision, status=STATUS_UNCHECKED,
                             reason='合法性检查时出错: %s' % e)
    check.issues.sort(key=lambda issue: (issue.slot is None, issue.slot or 0))
    check.sets += [(None, None)] * (6 - len(check.sets))
    check.status = STATUS_INVALID if check.issues else STATUS_VALID
    return check


def sheet_heads(text):
    """``(species, gender mark)`` as written on the first line of each set of a team sheet,
    in the order of ``parse_team_sets``.  The mark is ``'M'``, ``'F'`` or ``None``: what the
    engine keeps is not always it (a set of a species with two genders and no mark gets one at
    random), so the text is read again for it."""
    from ui.dialogs.team_browser import _head
    heads = []
    text = str(text).replace('\r\n', '\n').replace('\r', '\n')
    for block in re.split(r'\n\s*\n', text):
        lines = [line.strip() for line in block.split('\n') if line.strip()]
        if not lines:
            continue
        mark = re.search(r'\(([MF])\)\s*(?:@|$)', lines[0])
        heads.append((_head(lines[0])[0], mark.group(1) if mark else None))
    return heads


def _spread(values, default):
    """'4 HP / 252 Atk' from a parsed Pokémon's effort or individual values, '' where they are all default."""
    parts = []
    for key, name in STATS:
        value = (values or {}).get(key)
        if value and value != default:
            parts.append('%d %s' % (int(value), name))
    return ' / '.join(parts)


def describe_team(pkms, marks=None, first=1):
    """The preview of a parsed team: for each Pokémon what the engine loads from the
    text (item, ability, nature, spreads and moves), as plain lines, numbered from
    ``first``.  The gender shown is the one the engine drew for the set, unless ``marks``
    says what each set was written with (``sheet_heads``): then only what the set says is
    shown, as a set that names no gender gets one at random."""
    lines = []
    for i, pkm in enumerate(pkms):
        head = '%d. %s' % (first + i, pkm.name)
        if marks is None:
            head += {'M': ' ♂', 'F': ' ♀'}.get(pkm.gender, '')
        else:
            symbol = gender_symbol(pkm, marks[i] if i < len(marks) else None)
            head += ' ' + symbol if symbol else ''
        if pkm.item:
            head += ' @ %s' % pkm.item
        lines.append(head)
        facts = []
        if pkm.ability:
            facts.append('特性 %s' % pkm.ability)
        if pkm.nature:
            facts.append('%s 性格' % pkm.nature)
        evs = _spread(getattr(pkm, 'evs', None), 0)
        if evs:
            facts.append('努力值 ' + evs)
        ivs = _spread(getattr(pkm, 'ivs', None), 31)
        if ivs:
            facts.append('个体值 ' + ivs)
        if facts:
            lines.append('    ' + ' · '.join(facts))
        lines.append('    ' + ' / '.join(pkm.moves))
    return lines


def describe_check(check: TeamCheck, marks=()) -> str:
    """A checked team as text: how the check went, then each Pokémon as ``describe_team`` has
    it, with what is wrong with it under its name.  ``marks`` are the genders the sets were
    written with (``sheet_heads``), as far as they were read."""
    if check.status == STATUS_EMPTY:
        return ''
    if check.status == STATUS_UNCHECKED:
        return '无法校验: %s' % check.reason
    lines = []
    if any(issue.code in _WHOLE_TEAM_CODES for issue in check.issues):
        lines.append('队伍无法载入（读到 %d 只）:' % check.built)
    else:
        lines.append('解析成功（%d 只）%s:' % (check.built, '，已通过合法性检查' if check.status == STATUS_VALID
                                                 else '，但有不合规则之处'))
    lines += ['    ' + issue.message for issue in check.issues if issue.slot is None]
    for i, (pkm, problem) in enumerate(check.sets):
        if pkm is None:
            if problem is not None:
                lines.append('%d. 无法解析: %s' % (i + 1, str(problem).replace('\n', ' ')))
            continue
        lines += describe_team([pkm], [marks[i]] if i < len(marks) else None, first=i + 1)
        lines += ['    合法性警告: ' + message for message in check.problems_at(i)]
    return '\n'.join(lines)


def dex_key(name):
    return str(name).replace(' ', '').replace('-', '').lower()


def gender_symbol(pkm, mark=None):
    """♂ or ♀ when the set says which, or the species has one gender only; '' otherwise
    (a genderless species, or one the set does not say: the engine then draws one)."""
    if mark in ('M', 'F'):
        return '♂' if mark == 'M' else '♀'
    only = pokedex.get(dex_key(pkm.name), {}).get('gender')
    if only == 'M':
        return '♂'
    if only == 'F':
        return '♀'
    return ''


def nature_text(pkm):
    """``Jolly（+Spe / −SpA）``, or what stands in for a nature the set does not name."""
    name = pkm.nature
    if not name:
        return '未指定（不作修正）'
    if name in Nature:
        plus, minus = Nature[name]
        return '%s（+%s/−%s）' % (name, plus, minus)
    return name if name in NEUTRAL_NATURES else '%s（不是已知的性格）' % name


def mega_form(pkm):
    """The form ``pkm`` mega-evolves into from the stone it holds, as the dex names it
    (``Mawile-Mega``), or ``None``: it holds no mega stone of its own species."""
    species = mega_stones.get(pkm.item)
    if species != pkm.name:
        return None
    suffix = '-X' if pkm.item.endswith(' X') else '-Y' if pkm.item.endswith(' Y') else ''
    form = pkm.name + '-Mega' + suffix
    return form if dex_key(form) in pokedex else None


def stat_line(base_stats):
    return ' / '.join('%s %d' % (name, int(round((base_stats or {}).get(key) or 0))) for key, name in STATS)
