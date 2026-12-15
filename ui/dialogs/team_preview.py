# -*- coding: utf-8 -*-
"""What a team text comes to, and how a team and one of its Pokémon are shown.

``check_team`` is the one place where the setup dialog parses a team and checks it.  It
builds what the engine would load (``data.teams.parse_team_sets``), runs the engine's own
data check (``legality_problems``) and places each problem where it belongs (which Pokémon,
which part of its set).  The dialog decides nothing about the rules itself.

``TeamPreview`` shows the six places of the team as cards, or as text; ``PokemonDetail`` is
the set of one Pokémon shown beside its card.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from PyQt5.QtCore import QByteArray, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFontMetricsF, QIcon, QMovie, QPainter
from PyQt5.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QSizePolicy, QStackedLayout, QStackedWidget, QVBoxLayout, QWidget)
from data.pokedex import pokedex

from data.stats import Nature
from engine.rules.items import MEGA_STONES as mega_stones


from data.teams import NEUTRAL_NATURES, legality_problems, parse_team_sets

from ui.dialogs import setup_theme, team_art
from ui.dialogs.setup_widgets import ElidedLabel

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


def check_team(text, revision=0) -> TeamCheck:
    """Parse and check a team text as the engine would load it.  Never raises: a check that
    cannot be made comes back as ``unchecked`` with its reason."""
    if text is None or not str(text).strip():
        return empty_check(revision)
    try:
        sets, error = parse_team_sets(text)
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


def type_tag(type_name):
    """A small label with a type's name on the engine's colour for the type."""
    label = QLabel(str(type_name))
    label.setObjectName('TypeTag')
    label.setProperty('type', str(type_name).lower())
    label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return label


def _replace_tags(layout, types):
    """Tags for ``types`` at the start of ``layout``, in place of the tags there; whatever
    else the layout holds (room set aside, a mark) stays where it is."""
    for index in reversed(range(layout.count())):
        item = layout.itemAt(index)
        if item.widget() is not None:
            layout.takeAt(index)
            item.widget().deleteLater()
    for type_name in reversed([name for name in types if name]):
        layout.insertWidget(0, type_tag(type_name))


class PokemonCard(QFrame):
    """One of the six places of the team preview.  Filled, it shows the sprite of what the
    engine loads (its name, item and types); empty, a placeholder.  ``state`` is ``empty``,
    ``ok``, ``error`` (something is wrong with this Pokémon) or ``active`` (its detail is
    shown)."""
    clicked = pyqtSignal(int)
    hovered = pyqtSignal(int, bool)

    SPRITE = 56

    def __init__(self, slot, parent=None):
        super().__init__(parent)
        self.slot = slot
        self._has_problems = False
        self.setObjectName('PkmCard')
        self.setAttribute(Qt.WA_Hover, True)
        self.setFocusPolicy(Qt.StrongFocus)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedLayout()
        outer.addLayout(self.stack)

        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(10, 6, 10, 6)
        box.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.lbl_sprite = QLabel()
        self.lbl_sprite.setObjectName('PkmSprite')
        self.lbl_sprite.setFixedSize(self.SPRITE, self.SPRITE)
        self.lbl_sprite.setAlignment(Qt.AlignCenter)
        text = QVBoxLayout()
        text.setSpacing(1)
        names = QHBoxLayout()
        names.setSpacing(4)
        self.lbl_name = ElidedLabel()
        self.lbl_name.setObjectName('PkmName')
        self.lbl_gender = QLabel()
        self.lbl_gender.setObjectName('PkmGender')
        names.addWidget(self.lbl_name, 1)
        names.addWidget(self.lbl_gender)
        self.lbl_item = ElidedLabel()
        self.lbl_item.setObjectName('PkmItem')
        text.addLayout(names)
        text.addWidget(self.lbl_item)
        text.addStretch()
        top.addWidget(self.lbl_sprite, 0, Qt.AlignVCenter)
        top.addLayout(text, 1)
        self.tags = QHBoxLayout()                   # one line: the two tags of even the widest pair fit the card
        self.tags.setSpacing(4)
        self.types = QHBoxLayout()                  # the tags, then room, then the mark that something is wrong here
        self.types.setSpacing(4)
        self.types.addLayout(self.tags)
        self.lbl_alert = QLabel()
        self.lbl_alert.setObjectName('PkmAlert')
        self.lbl_alert.setFixedSize(16, 16)
        self.lbl_alert.hide()
        self.types.addStretch()
        self.types.addWidget(self.lbl_alert)
        box.addLayout(top)
        box.addLayout(self.types)
        self.stack.addWidget(body)

        self.lbl_empty = QLabel('第 %d 只' % (slot + 1))
        self.lbl_empty.setObjectName('PkmEmpty')
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.stack.addWidget(self.lbl_empty)
        self.show_empty()

    @property
    def state(self):
        return self.property('state')

    def _set_state(self, state):
        if state != self.state:
            self.setProperty('state', state)
            self.style().unpolish(self)
            self.style().polish(self)

    def show_empty(self, problems=()):
        """The place is empty; ``problems`` says why, when a set was there and could not be read."""
        self._has_problems = bool(problems)
        self.stack.setCurrentIndex(1)
        self.lbl_empty.setText('第 %d 只 · 无法解析' % (self.slot + 1) if problems else '第 %d 只' % (self.slot + 1))
        self.setToolTip('\n'.join(problems))
        self._set_state('error' if problems else 'empty')

    def show_pokemon(self, pkm, problems=(), written=None, gender_mark=None):
        """Show ``pkm`` as the engine loads it.  ``written`` is the species as the text names it,
        when that is another form (``Mawile-Mega``); ``gender_mark`` the gender the text gives."""
        self._has_problems = bool(problems)
        self.stack.setCurrentIndex(0)
        pixmap = team_art.sprite(pkm.name)
        self.lbl_sprite.setPixmap(team_art.fitted(pixmap, self.SPRITE, self.SPRITE) if pixmap
                                  else team_art.placeholder(self.SPRITE))
        self.lbl_name.setText(pkm.name)
        self.lbl_gender.setText(gender_symbol(pkm, gender_mark))
        self.lbl_item.setText(pkm.item or '无道具')
        _replace_tags(self.tags, list(pkm.base_attr))
        self.lbl_alert.setVisible(bool(problems))
        self.lbl_alert.setPixmap(setup_theme.icon('warning', setup_theme.t('danger'), 14))
        self.lbl_alert.setToolTip('\n'.join(problems))
        tip = [pkm.name]
        if written and written != pkm.name:
            tip.append('文本中写作 %s，引擎按 %s 载入' % (written, pkm.name))
        tip.append('道具: ' + (pkm.item or '无'))
        tip.append('属性: ' + ' / '.join(pkm.base_attr))
        tip.append('特性: ' + (pkm.ability or '未指定'))
        tip.append('性格: ' + (pkm.nature or '未指定'))
        tip.append('招式: ' + ' / '.join(pkm.moves))
        self.setToolTip('\n'.join(tip))
        self._set_state('error' if problems else 'ok')

    def set_active(self, active):
        """``active`` while the detail of this Pokémon is shown."""
        self._set_state('active' if active else ('error' if self._has_problems else 'ok'))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.slot)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        self.hovered.emit(self.slot, True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered.emit(self.slot, False)
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit(self.slot)
            event.accept()
            return
        super().keyPressEvent(event)


class EvBars(QWidget):
    """A Pokémon's effort values, one bar per stat: as long as the value's share of 252.
    They are the effort values, not the stats that come of them (those are beside)."""
    MAX = 252

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('EvBars')
        self.values = {}
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_values(self, evs):
        self.values = dict(evs or {})
        self.updateGeometry()
        self.update()

    def _row_height(self):
        return QFontMetricsF(self.font()).height() + 2

    def sizeHint(self):
        return QSize(230, int(6 * self._row_height()))

    def minimumSizeHint(self):
        return QSize(150, int(6 * self._row_height()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        metrics = QFontMetricsF(self.font())
        label_width = max(metrics.horizontalAdvance(name) for _, name in STATS)
        track_x = label_width + 12
        track_width = max(self.width() - track_x - 40, 20)
        row = self._row_height()
        for i, (key, name) in enumerate(STATS):
            y = i * row
            painter.setPen(QColor(setup_theme.t('muted')))
            painter.drawText(QRectF(0.0, y, label_width, row), int(Qt.AlignLeft | Qt.AlignVCenter), name)
            track = QRectF(track_x, y + row / 2.0 - 3, track_width, 6)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor('#2E3849'))
            painter.drawRoundedRect(track, 3, 3)
            value = int(self.values.get(key) or 0)
            if value:
                length = max(6.0, track_width * min(value, self.MAX) / float(self.MAX))
                painter.setBrush(QColor('#6C9BF5' if value <= self.MAX else setup_theme.t('danger')))
                painter.drawRoundedRect(QRectF(track.x(), track.y(), length, 6), 3, 3)
            painter.setPen(QColor(setup_theme.t('text')))
            painter.drawText(QRectF(track.right() + 8, y, 32, row), int(Qt.AlignRight | Qt.AlignVCenter), str(value))


def _section(text):
    label = QLabel(text)
    label.setObjectName('DetailSection')
    return label


def _field(grid, row, column, span=1):
    """A caption and its value on ``row`` of the detail's grid, the caption at ``column`` and
    the value, ``span`` columns wide, after it."""
    caption = QLabel()
    caption.setObjectName('DetailKey')
    caption.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
    value = ElidedLabel()
    value.setObjectName('DetailValue')
    grid.addWidget(caption, row, column)
    grid.addWidget(value, row, column + 1, 1, span)
    return caption, value


def _key_value(key_text):
    row = QHBoxLayout()
    row.setSpacing(8)
    key = QLabel(key_text)
    key.setObjectName('DetailKey')
    value = QLabel()
    value.setObjectName('DetailValue')
    row.addWidget(key)
    row.addWidget(value, 1)
    return row, value


class PokemonDetail(QFrame):
    """The set of one Pokémon, shown over the dialog beside its card: what it holds and how it
    is built, its effort values as bars, the stats the engine computes from them, its
    individual values and its four moves.  Hovering a card shows it for a moment, clicking
    the card keeps it there (``pinned``)."""
    SPRITE = 80
    LEAST_WIDTH = 280  # narrower than this beside a card it is not worth showing: it goes above the cards

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('DetailPopover')
        self.setVisible(False)
        self._unlimited = self.maximumWidth()         # as a widget starts out: ``present`` narrows it from this
        self.pinned = False
        self.slot = None
        self._movie = None
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 12, 14)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        self.lbl_sprite = QLabel()
        self.lbl_sprite.setFixedSize(self.SPRITE, self.SPRITE)
        self.lbl_sprite.setAlignment(Qt.AlignCenter)
        facts = QVBoxLayout()
        facts.setSpacing(3)
        title = QHBoxLayout()
        title.setSpacing(6)
        self.lbl_name = QLabel()
        self.lbl_name.setObjectName('DetailName')
        self.lbl_gender = QLabel()
        self.lbl_gender.setObjectName('DetailMeta')
        self.btn_close = QPushButton()
        self.btn_close.setObjectName('IconButton')
        self.btn_close.setIcon(QIcon(setup_theme.icon('cross', setup_theme.t('muted'), 14)))
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setToolTip('关闭（Esc）')
        self.btn_close.setFixedWidth(26)
        title.addWidget(self.lbl_name)
        title.addWidget(self.lbl_gender)
        title.addStretch()
        title.addWidget(self.btn_close)
        self.types = QHBoxLayout()
        self.types.setSpacing(4)
        self.types.addStretch()
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(2)
        self.fields = {}
        for column, key in enumerate(('item', 'ability')):
            self.fields[key] = _field(self.grid, 0, column * 2)
        self.fields['nature'] = _field(self.grid, 1, 0, span=3)         # the nature and what it changes fill the row
        self.grid.setColumnStretch(1, 1)              # room to spare goes to the values, never between a caption and its value
        self.grid.setColumnStretch(3, 1)
        self.lbl_gender.setToolTip('等级是引擎按规则的默认：队伍文本里不写等级。')
        self.lbl_form = ElidedLabel()
        self.lbl_form.setObjectName('DetailMeta')
        self.mega = QHBoxLayout()
        self.mega.setSpacing(6)
        self.lbl_mega_sprite = QLabel()
        self.lbl_mega_sprite.setFixedSize(28, 28)
        self.lbl_mega_sprite.setAlignment(Qt.AlignCenter)
        self.lbl_mega = ElidedLabel()
        self.lbl_mega.setObjectName('DetailMeta')
        self.mega.addWidget(self.lbl_mega_sprite)
        self.mega.addWidget(self.lbl_mega, 1)
        facts.addLayout(title)
        facts.addLayout(self.types)
        facts.addLayout(self.grid)
        facts.addWidget(self.lbl_form)
        facts.addLayout(self.mega)
        head.addWidget(self.lbl_sprite, 0, Qt.AlignTop)
        head.addLayout(facts, 1)
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(4)
        left.addWidget(_section('努力值 EV（每项上限 252，合计 510）'))
        self.ev_bars = EvBars()
        left.addWidget(self.ev_bars)
        self.lbl_ev_total = ElidedLabel()
        self.lbl_ev_total.setObjectName('DetailMeta')
        left.addWidget(self.lbl_ev_total)
        right = QVBoxLayout()
        right.setSpacing(4)
        right.addWidget(_section('能力值（引擎由此算出）'))
        self.stat_labels = []
        for _, name in STATS:
            row, value = _key_value(name)
            self.stat_labels.append(value)
            right.addLayout(row)
        right.addWidget(_section('个体值 IV'))
        self.lbl_ivs = QLabel()
        self.lbl_ivs.setObjectName('DetailValue')
        self.lbl_ivs.setWordWrap(True)
        right.addWidget(self.lbl_ivs)
        body.addLayout(left, 5)
        body.addLayout(right, 4)
        root.addLayout(body)

        root.addWidget(_section('招式'))
        self.move_rows = []
        for _ in range(4):
            row = QHBoxLayout()
            row.setSpacing(8)
            holder = QWidget()
            holder.setFixedWidth(64)
            tags = QHBoxLayout(holder)
            tags.setContentsMargins(0, 0, 0, 0)
            name = ElidedLabel()
            name.setObjectName('MoveName')
            meta = ElidedLabel()
            meta.setObjectName('MoveMeta')
            row.addWidget(holder)
            row.addWidget(name)
            row.addWidget(meta, 1)
            root.addLayout(row)
            self.move_rows.append((tags, name, meta))
        self.lbl_issues = QLabel()
        self.lbl_issues.setWordWrap(True)
        self.lbl_issues.setStyleSheet('QLabel { color: %s; }' % setup_theme.t('danger'))
        root.addWidget(self.lbl_issues)
        self.btn_close.clicked.connect(self.dismiss)

    def show_pokemon(self, slot, pkm, problems=(), written=None, gender_mark=None):
        """Fill the detail for the Pokémon in ``slot`` (the other arguments as in
        ``PokemonCard.show_pokemon``)."""
        self.slot = slot
        self._set_sprite(pkm.name)
        self.lbl_name.setText(pkm.name)
        self.lbl_gender.setText('%s  Lv.%s' % (gender_symbol(pkm, gender_mark), pkm.lv))
        _replace_tags(self.types, list(pkm.base_attr))
        for key, caption, text in (('item', '道具', pkm.item or '无道具'), ('ability', '特性', pkm.ability or '未指定'),
                                   ('nature', '性格', nature_text(pkm))):
            self.fields[key][0].setText(caption)
            self.fields[key][1].setText(text)
        self.lbl_form.setText('文本中写作 %s，引擎按 %s 载入' % (written, pkm.name)
                              if written and written != pkm.name else '')
        form = mega_form(pkm)
        self.lbl_mega_sprite.setVisible(form is not None)
        self.lbl_mega.setVisible(form is not None)
        if form:
            pixmap = team_art.sprite(form)
            self.lbl_mega_sprite.setPixmap(team_art.fitted(pixmap, 28, 28) if pixmap else team_art.placeholder(28))
            self.lbl_mega.setText('带 %s 可 Mega 进化为 %s（%s）' % (pkm.item, form, stat_line(pokedex[dex_key(form)].get('baseStats'))))
        self.ev_bars.set_values(pkm.evs)
        total = int(sum(v or 0 for v in (pkm.evs or {}).values()))
        self.lbl_ev_total.setText('合计 %d / 510%s' % (total, '' if total <= 510 else '，超出上限'))
        for value, (key, _) in zip(self.stat_labels, STATS):
            value.setText(str(int(round((pkm.base_stats or {}).get(key) or 0))))
        ivs = pkm.ivs or {}
        if all(not ivs.get(key) for key, _ in STATS):
            self.lbl_ivs.setText('未填写：各项按 31')
        else:
            self.lbl_ivs.setText(' / '.join('%s %d' % (name, int(ivs.get(key) or 31)) for key, name in STATS)
                                 + '（未填写的按 31）')
        for (tags, name, meta), info in zip(self.move_rows, list(pkm.move_infos) + [None] * 4):
            _replace_tags(tags, [info.get('type')] if info else [])
            name.setText(info['name'] if info else '—')
            if info is None:
                meta.setText('')
                continue
            power = info.get('basePower') or 0
            accuracy = info.get('accuracy')
            meta.setText('%s · 威力 %s · 命中 %s' % (
                {'Physical': '物理', 'Special': '特殊'}.get(info.get('category'), '变化'),
                power if power else '—', accuracy if isinstance(accuracy, (int, float)) else '—'))
        self.lbl_issues.setText('\n'.join(problems) if problems else '')
        self.lbl_issues.setVisible(bool(problems))
        self.adjustSize()

    def _set_sprite(self, name):
        """The sprite of ``name``, animated, fitted to the label with its proportions kept."""
        if self._movie is not None:
            self._movie.stop()
            self._movie = None
        path = team_art.sprite_path(name)
        if path is None:
            self.lbl_sprite.setPixmap(team_art.placeholder(self.SPRITE))
            return
        fitted = team_art.fitted(team_art.sprite(name), self.SPRITE, self.SPRITE)
        movie = QMovie(path, QByteArray(), self)
        if fitted is not None:
            movie.setScaledSize(fitted.size())
        self._movie = movie
        self.lbl_sprite.setMovie(movie)

    def present(self, area, bounds, may_cover=False):
        """Show the detail beside the rectangle ``area`` (in the parent's coordinates),
        inside ``bounds``: to the right of the area, else to its left, else over what is
        above it; moved so that all of it stays inside ``bounds``.  Where the window is too
        small for that, it comes to lie over ``area``: then it is shown only when
        ``may_cover`` (asked for by a click; shown while the pointer is on the card it would
        hide that card and go again at once).  Returns whether it was shown."""
        self.setMaximumWidth(self._unlimited)             # as it would be with all the room there is
        wanted = self.sizeHint().width()
        x = area.right() + 1 + 8
        right_room = bounds.right() + 1 - x
        left_room = area.left() - 8 - bounds.left()
        width = min(wanted, max(right_room, left_room))
        if width < self.LEAST_WIDTH:                    # no room on either side: above the cards
            width = min(wanted, bounds.width())
        self.setMaximumWidth(width)                    # narrower only as far as that room goes: no line is cut needlessly
        self.resize(width, self.heightForWidth(width))  # the height of the lines that wrap at this width
        size = self.size()
        if size.width() > right_room:
            x = area.left() - 8 - size.width()
        y = area.top()
        if x < bounds.left():
            x = min(max(area.left(), bounds.left()), max(bounds.right() + 1 - size.width(), bounds.left()))
            y = area.top() - 8 - size.height()
        y = min(max(y, bounds.top()), max(bounds.bottom() + 1 - size.height(), bounds.top()))
        self.move(x, y)
        if not may_cover and self.geometry().intersects(area):
            return False
        self.raise_()
        self.show()
        if self._movie is not None:
            self._movie.start()
        return True

    def dismiss(self):
        """Hide the detail, pinned or not."""
        self.pinned = False
        self.hide()

    def hideEvent(self, event):
        if self._movie is not None:
            self._movie.stop()
        super().hideEvent(event)


class TeamPreview(QFrame):
    """The team chosen, as six cards or as text, with the status of its check under them, the
    problems placed, and the actions on the team."""
    cardClicked = pyqtSignal(int)
    cardHovered = pyqtSignal(int, bool)
    issueActivated = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('PreviewPanel')
        self._chips = []
        self._issues = []
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel('队伍预览')
        title.setObjectName('PageTitle')
        self.lbl_team = ElidedLabel(fill=True)
        self.lbl_team.setObjectName('TeamName')
        self.view_cards = QPushButton('卡片')
        self.view_cards.setObjectName('Segment')
        self.view_cards.setCheckable(True)
        self.view_cards.setChecked(True)
        self.view_text = QPushButton('文本')
        self.view_text.setObjectName('Segment')
        self.view_text.setCheckable(True)
        group = QButtonGroup(self)
        group.setExclusive(True)
        group.addButton(self.view_cards)
        group.addButton(self.view_text)
        head.addWidget(title)
        head.addWidget(self.lbl_team, 1)
        head.addWidget(self.view_cards)
        head.addWidget(self.view_text)
        root.addLayout(head)

        self.stack = QStackedWidget()
        cards = QWidget()
        grid = QGridLayout(cards)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self.cards = []
        for slot in range(6):
            card = PokemonCard(slot)
            card.clicked.connect(self.cardClicked)
            card.hovered.connect(self.cardHovered)
            grid.addWidget(card, slot // 3, slot % 3)
            self.cards.append(card)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        self.txt_preview = QPlainTextEdit()
        self.txt_preview.setObjectName('TeamText')
        self.txt_preview.setReadOnly(True)
        self.stack.addWidget(cards)
        self.stack.addWidget(self.txt_preview)
        self.view_cards.toggled.connect(lambda on: self.stack.setCurrentIndex(0 if on else 1))
        root.addWidget(self.stack)

        status = QHBoxLayout()
        status.setSpacing(6)
        self.lbl_status_icon = QLabel()
        self.lbl_status_icon.setFixedSize(16, 16)
        self.lbl_status = ElidedLabel()
        self.lbl_status.setObjectName('StatusText')
        self.lbl_status.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.lbl_note = ElidedLabel(fill=True)
        self.lbl_note.setObjectName('StatusNote')
        self.lbl_count = QLabel()
        self.lbl_count.setObjectName('StatusCount')
        status.addWidget(self.lbl_status_icon)
        status.addWidget(self.lbl_status)
        status.addWidget(self.lbl_note, 1)             # what was checked, or (``set_issues``) one chip per issue
        status.addWidget(self.lbl_count)
        root.addLayout(status)
        self.status_layout = status

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_copy = _button('复制文本', 'copy')
        self.btn_export = _button('导出…', 'export')
        self.btn_favourite = _button('收藏', 'star_outline')
        self.btn_recheck = _button('重新校验', 'refresh')
        self.lbl_message = ElidedLabel(fill=True)
        self.lbl_message.setObjectName('ActionMessage')
        for button in (self.btn_copy, self.btn_export, self.btn_favourite, self.btn_recheck):
            actions.addWidget(button)
        actions.addWidget(self.lbl_message, 1)
        root.addLayout(actions)

    # ---- what is shown ---------------------------------------------------------

    def show_check(self, check: TeamCheck, title='', heads=()):
        """Show a checked team: its six places (what was built, or where it stops), the text
        of it, and its issues."""
        self.lbl_team.setText(title)
        self.txt_preview.setPlainText(describe_check(check, [head[1] for head in heads]))
        for slot, card in enumerate(self.cards):
            pokemon, problem = check.sets[slot] if slot < len(check.sets) else (None, None)
            if pokemon is None:
                card.show_empty([str(problem)] if problem is not None else [])
            else:
                head = heads[slot] if slot < len(heads) else (None, None)
                card.show_pokemon(pokemon, check.problems_at(slot), head[0], head[1])
        self.set_issues(check.issues)

    def set_issues(self, issues):
        """One chip per issue in the status row, where the note is while all is well: each says
        where the issue is, and shows the Pokémon it is about when clicked."""
        self._issues = list(issues)
        for chip in self._chips:
            self.status_layout.removeWidget(chip)
            chip.deleteLater()
        self._chips = []
        at = self.status_layout.indexOf(self.lbl_note)
        for issue in issues:
            chip = QPushButton(issue.where)
            chip.setObjectName('IssueChip')
            chip.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            chip.setToolTip(issue.message)
            chip.clicked.connect(lambda _, it=issue: self.issueActivated.emit(it))
            self.status_layout.insertWidget(at, chip)
            self._chips.append(chip)
            at += 1
        more = QPushButton()
        more.setObjectName('IssueChip')
        more.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        more.clicked.connect(lambda: self.issueActivated.emit(self._issues[-1]))
        self.status_layout.insertWidget(at, more)
        self._chips.append(more)
        self.lbl_note.setVisible(not issues)
        self._fit_issues()

    def _fit_issues(self):
        """As many issue chips as the row has room for, then ``+n`` for the rest (their messages
        are in its tool tip)."""
        if not self._chips:
            return
        more = self._chips[-1]
        more.ensurePolished()
        spacing = self.status_layout.spacing()
        fixed = sum(widget.sizeHint().width() for widget in (self.lbl_status_icon, self.lbl_status, self.lbl_count))
        room, shown, used = self.contentsRect().width() - fixed - 3 * spacing, 0, 0
        for chip in self._chips[:-1]:
            chip.ensurePolished()
            width = chip.sizeHint().width() + spacing
            if used + width + more.sizeHint().width() + spacing > room:
                break
            used += width
            shown += 1
        rest = self._issues[shown:]
        for i, chip in enumerate(self._chips[:-1]):
            chip.setVisible(i < shown)
        more.setVisible(bool(rest))
        more.setText('+%d' % len(rest))
        more.setToolTip('\n'.join(issue.message for issue in rest))

    def set_status(self, state, text, note='', count=''):
        """The line under the cards: how the check went, in a word (``state`` is the check's
        status: valid, invalid, unchecked or empty), with what was checked and how many
        Pokémon were built."""
        if state != self.lbl_status.property('state'):
            self.lbl_status.setProperty('state', state)
            self.lbl_status.style().unpolish(self.lbl_status)
            self.lbl_status.style().polish(self.lbl_status)
        self.lbl_status.setText(text)
        kind, colour = {'valid': ('check', setup_theme.t('success')),
                        'invalid': ('cross', '#F0A3AA'),
                        'unchecked': ('warning', setup_theme.t('warning'))}.get(
            state, ('info', setup_theme.rgba(setup_theme.t('muted'), 0.8)))
        self.lbl_status_icon.setPixmap(setup_theme.icon(kind, colour, 14))
        self.lbl_note.setText(note)
        self.lbl_note.setToolTip(note)
        self.lbl_count.setText(count)

    def say(self, text, kind='info'):
        """A line about the last action on the team (copied, exported, failed), in the action bar."""
        self.lbl_message.setText(text)
        if kind != self.lbl_message.property('kind'):
            self.lbl_message.setProperty('kind', kind)
            self.lbl_message.style().unpolish(self.lbl_message)
            self.lbl_message.style().polish(self.lbl_message)

    def card(self, slot):
        return self.cards[slot] if 0 <= slot < 6 else None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_issues()


def _button(text, icon_kind):
    button = QPushButton(' ' + text)
    button.setObjectName('SecondaryButton')
    button.setIcon(QIcon(setup_theme.icon(icon_kind, setup_theme.t('muted'), 14)))
    button.setIconSize(QSize(14, 14))
    return button
