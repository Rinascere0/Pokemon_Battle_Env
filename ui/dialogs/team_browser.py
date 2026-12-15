# -*- coding: utf-8 -*-
"""The browser of the preset teams.

What it shows of a preset is read from the preset's file name and from the lines of its
text, without building the team: a name, the six species and a few tags.  Building the six
``Pokemon`` (what the preview does for the one team chosen) prints and draws random numbers,
so the browser does not do it for a hundred teams at a time.

The rows are a ``QListView`` on ``PresetModel`` through ``PresetFilter``: the search, the
tag and the order all apply in the filter, so the rows hold no state of their own and a
preset's id is the same whatever the order.
"""
import os
import re

from PyQt5.QtCore import (QAbstractListModel, QEvent, QModelIndex, QPointF, QRect, QRectF, QSize, QSortFilterProxyModel,
                          Qt, pyqtSignal)
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PyQt5.QtWidgets import QStyle, QStyledItemDelegate

from data import teams as read_team

from engine.rules.items import MEGA_STONES as mega_stones, Z_CRYSTALS as z_crystals

from ui.dialogs import setup_theme, team_art

PRESET_ROLE = Qt.UserRole + 1        # the Preset
FAVOURITE_ROLE = Qt.UserRole + 2     # whether the preset is marked as a favourite

# The tags a preset can have, in the order they are offered.  A tag is "named" when a word of
# the preset's file name says it, and "inferred" when it follows from what the team holds
# (an ability, a move or an item): the row draws the second kind with a dotted outline, so
# nobody takes a guess for a label the team came with.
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


class PresetModel(QAbstractListModel):
    """The presets of one tier, in the order they are listed; which of them are favourites
    and which were used lately, for the filter to order by."""

    def __init__(self, presets=(), parent=None):
        super().__init__(parent)
        self.presets = list(presets)
        self.favourites = set()
        self.recent = []                       # most lately used first

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.presets)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.presets):
            return None
        preset = self.presets[index.row()]
        if role == PRESET_ROLE:
            return preset
        if role == FAVOURITE_ROLE:
            return preset.tid in self.favourites
        if role == Qt.DisplayRole:
            return preset.label
        if role == Qt.ToolTipRole:
            return preset.tooltip()
        return None

    def set_presets(self, presets):
        self.beginResetModel()
        self.presets = list(presets)
        self.endResetModel()

    def _all_changed(self):
        if self.presets:
            last = self.index(len(self.presets) - 1, 0)
            self.dataChanged.emit(self.index(0, 0), last)

    def set_favourites(self, ids):
        self.favourites = set(ids)
        self._all_changed()

    def set_recent(self, ids):
        self.recent = list(ids)
        self._all_changed()


class PresetFilter(QSortFilterProxyModel):
    """Search, tag and order over ``PresetModel``."""

    ORDERS = ('default', 'favourites', 'recent')

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tokens, self._tag, self._order = [], None, 'default'
        self.setDynamicSortFilter(True)
        self.sort(0)

    @property
    def source(self):
        return self.sourceModel()

    def set_query(self, text):
        self._tokens = str(text or '').lower().split()
        self.invalidateFilter()

    def set_tag(self, tag):
        if tag != self._tag:
            self._tag = tag
            self.invalidateFilter()

    def set_order(self, order):
        if order not in self.ORDERS:
            raise ValueError('unknown order: %r' % (order,))
        if order != self._order:
            self._order = order
            self.source._all_changed()          # a new ordering needs the rows sorted again

    def filterAcceptsRow(self, source_row, source_parent):
        return matches(self.source.presets[source_row], self._tokens, self._tag)

    def lessThan(self, left, right):
        model = self.source
        first, second = left.data(PRESET_ROLE), right.data(PRESET_ROLE)
        if self._order == 'favourites':
            key = lambda preset: ((preset.tid not in model.favourites), preset.tid)
        elif self._order == 'recent':
            rank = {tid: i for i, tid in enumerate(model.recent)}
            key = lambda preset: (rank.get(preset.tid, len(rank)), preset.tid)
        else:
            key = lambda preset: preset.tid
        return key(first) < key(second)

    def preset_at(self, index):
        """The preset on ``index`` (of this model), or ``None``."""
        return index.data(PRESET_ROLE) if index.isValid() else None

    def ids(self):
        """The ids in the order the rows are shown."""
        return [self.index(row, 0).data(PRESET_ROLE).tid for row in range(self.rowCount())]


class PresetDelegate(QStyledItemDelegate):
    """How one preset is drawn: its star, its number and name with up to two of its tags, its
    six species (as names under the title and as icons on the right).  The star is a button:
    clicking it marks the preset as a favourite or unmarks it (``favouriteToggled``)."""

    favouriteToggled = pyqtSignal(int)

    ICON_BOX = 30

    def sizeHint(self, option, index):
        fonts = _Fonts(option.font)
        return QSize(0, int(12 + fonts.name_height + fonts.species_height))

    def paint(self, painter, option, index):
        preset = index.data(PRESET_ROLE)
        if not isinstance(preset, Preset):
            return super().paint(painter, option, index)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        box = self._box(option.rect)
        selected = bool(option.state & QStyle.State_Selected)
        if selected or option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(setup_theme.rgba(setup_theme.t('accent'), 0.20 if selected else 0.12)))
            painter.drawRoundedRect(box, 8, 8)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(setup_theme.t('accent')))
            painter.drawRoundedRect(QRectF(box.left() + 1, box.top() + 9, 3, box.height() - 18), 1.5, 1.5)

        favourite = bool(index.data(FAVOURITE_ROLE))
        colour = setup_theme.t('warning') if favourite else setup_theme.rgba(setup_theme.t('muted'), 0.55)
        painter.drawPixmap(self._star(option.rect).topLeft(), setup_theme.icon('star' if favourite else 'star_outline', colour, 16))

        fonts = _Fonts(option.font)
        left = box.left() + 38
        icons_left = box.right() + 1 - 12 - 6 * self.ICON_BOX - 5 * 2
        right = icons_left - 12
        top = box.top() + 6
        painter.setFont(fonts.name)
        painter.setPen(QColor(setup_theme.t('muted')))
        number = '#%03d' % preset.tid
        painter.drawText(QRectF(left, top, 60, fonts.name_height), int(Qt.AlignLeft | Qt.AlignVCenter), number)
        x = left + fonts.name_metrics.horizontalAdvance(number) + 8

        shown = []                                   # the first tags, while they stay under half the text
        spent = 0
        for tag in preset.tags[:2]:
            width = fonts.tag_metrics.horizontalAdvance(tag) + 15
            if spent + width + 6 > (right - left) * 0.45:
                break
            shown.append((tag, width))
            spent += width + 6
        name = preset.label
        if fonts.name_metrics.horizontalAdvance(name) > right - x - spent:
            name = fonts.name_metrics.elidedText(name, Qt.ElideRight, max(right - x - spent, 24))
        painter.setPen(QColor(setup_theme.t('text')))
        painter.drawText(QRectF(x, top, right - x, fonts.name_height), int(Qt.AlignLeft | Qt.AlignVCenter), name)
        x += fonts.name_metrics.horizontalAdvance(name) + 8
        for tag, width in shown:
            self._tag(painter, QRectF(x, top + (fonts.name_height - 17) / 2.0, width, 17), tag,
                      tag in preset.named, fonts)
            x += width + 6

        painter.setFont(fonts.species)
        painter.setPen(QColor(setup_theme.t('muted')))
        species = preset.species_line or '（读不出队伍里的精灵）'
        species = fonts.species_metrics.elidedText(species, Qt.ElideRight, right - left)
        painter.drawText(QRectF(left, top + fonts.name_height + 2, right - left, fonts.species_height),
                         int(Qt.AlignLeft | Qt.AlignVCenter), species)

        for i in range(6):
            cell = QRectF(icons_left + i * (self.ICON_BOX + 2), box.top() + (box.height() - self.ICON_BOX) / 2.0,
                          self.ICON_BOX, self.ICON_BOX)
            pixmap = team_art.mini_icon(preset.species[i]) if i < len(preset.species) else None
            if pixmap is not None:
                pixmap = team_art.fitted(pixmap, 26, 26, smooth=False)
                size = team_art.logical_size(pixmap)
                painter.drawPixmap(QPointF(cell.center().x() - size.width() / 2, cell.center().y() - size.height() / 2), pixmap)
            else:
                painter.setPen(QPen(QColor(setup_theme.rgba(setup_theme.t('border'), 0.9)), 1, Qt.DotLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(cell.adjusted(4, 4, -4, -4))
        painter.restore()

    def _tag(self, painter, rect, tag, named, fonts):
        painter.setFont(fonts.tag)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(setup_theme.t('muted') if named else setup_theme.t('accent')), 1,
                            Qt.SolidLine if named else Qt.DotLine))
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)
        painter.setPen(QColor(setup_theme.t('text') if named else setup_theme.t('accent')))
        painter.drawText(rect.adjusted(7, 0, -7, 0), int(Qt.AlignCenter), tag)

    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton \
                and self._star(option.rect).contains(event.pos()):
            preset = index.data(PRESET_ROLE)
            if isinstance(preset, Preset):
                self.favouriteToggled.emit(preset.tid)
                return True
        return super().editorEvent(event, model, option, index)

    @staticmethod
    def _box(rect):
        return QRectF(rect.adjusted(4, 3, -4, -3))

    @staticmethod
    def _star(rect):
        return QRect(rect.left() + 10, rect.center().y() - 8, 16, 16)


class _Fonts(object):
    """The fonts one row is drawn with, and what they measure."""

    def __init__(self, base):
        self.name = QFont(base)
        self.name.setWeight(QFont.DemiBold)
        self.species = QFont(base)
        self.species.setPointSizeF(max(base.pointSizeF() - 1.0, 7.0))
        self.tag = QFont(base)
        self.tag.setPointSizeF(max(base.pointSizeF() - 2.0, 6.0))
        self.name_metrics = QFontMetricsF(self.name)
        self.species_metrics = QFontMetricsF(self.species)
        self.tag_metrics = QFontMetricsF(self.tag)
        self.name_height = self.name_metrics.height()
        self.species_height = self.species_metrics.height()
