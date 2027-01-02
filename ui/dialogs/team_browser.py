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



from ui.dialogs import setup_theme, team_art

PRESET_ROLE = Qt.UserRole + 1        # the Preset
FAVOURITE_ROLE = Qt.UserRole + 2     # whether the preset is marked as a favourite

# The tags a preset can have, in the order they are offered.  A tag is "named" when a word of
# the preset's file name says it, and "inferred" when it follows from what the team holds
# (an ability, a move or an item): the row draws the second kind with a dotted outline, so
# nobody takes a guess for a label the team came with.
from ui.preset_catalog import (                              # noqa: E402
    TAGS, Preset, _ABILITY_TAGS, _ACRONYMS, _MOVE_TAGS, _NAME_WORDS,
    _RUN_TOGETHER_WORDS, _head, _index, display_name, forget_presets, inferred_tags,
    load_presets, loaded_species, matches, named_tags, preset_files, scan_team,
)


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
