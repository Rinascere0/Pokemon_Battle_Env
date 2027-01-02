# -*- coding: utf-8 -*-
"""Tests for what the setup dialog is built from (the redesign of the dialog): the theme,
the small widgets, the art read off the assets, and the browser of the preset teams (what
it reads off a preset's file, and how its rows are searched, filtered and ordered).

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import contextlib
import io
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QEvent, QSize, Qt
from PyQt5.QtGui import QFont, QKeyEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


from ui.display import Color


from data.teams import list_preset_team_ids, parse_team_sheet, preset_team_path, preset_tier

from ui.dialogs import setup_theme, team_art
from ui.dialogs.setup_widgets import ElidedLabel, SearchBox
from ui.dialogs.team_browser import (FAVOURITE_ROLE, PRESET_ROLE, TAGS, Preset, PresetFilter, PresetModel, display_name,
                               forget_presets, inferred_tags, load_presets, matches, named_tags, scan_team)

HAS_ASSETS = os.path.isdir(team_art.SPRITE_DIR) and os.path.isfile(team_art.ICON_ZIP)


def quiet(fn):
    """The engine prints whatever it builds; keep that out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def preset_text(tid):
    with open(preset_team_path(tid), 'r', encoding='utf-8', errors='replace') as f:   # team/NNN_slug.txt
        return f.read()


def contrast(first, second):
    return setup_theme.contrast(first, second)


# a team whose every tag is inferred from what it holds: none of them is named by a file
RAIN_TEAM = '\n\n'.join([
    'Politoed @ Damp Rock\nAbility: Drizzle\nEVs: 252 HP / 252 Def / 4 SpD\nCalm Nature\n- Scald\n- Toxic\n- Protect\n- Rest',
    'Mawile-Mega @ Mawilite\nAbility: Intimidate\nEVs: 92 HP / 252 Atk / 164 Spe\nJolly Nature\n- Sucker Punch\n- Knock Off',
    'Magearna @ Fairium Z\nAbility: Soul-Heart\nEVs: 252 SpA / 4 SpD / 252 Spe\nTimid Nature\n- Trick Room\n- Fleur Cannon',
    'Klefki @ Light Clay\nAbility: Prankster\nEVs: 248 HP / 8 Def / 252 SpD\nCalm Nature\n- Reflect\n- Light Screen\n- Spikes',
])


class ThemeTests(unittest.TestCase):
    def test_the_colours_of_text_can_be_read_on_every_surface_they_stand_on(self):
        for role in ('text', 'muted', 'success', 'warning', 'special'):
            for surface in ('background', 'surface', 'card'):
                self.assertGreaterEqual(contrast(setup_theme.t(role), setup_theme.t(surface)), 4.5, (role, surface))
        self.assertGreaterEqual(contrast(setup_theme.t('text'), setup_theme.t('hover')), 4.5)   # hovered rows and buttons
        for light, surface in (('#F0A3AA', 'card'), ('#FFD9DC', 'surface'), ('#E4EEFF', 'card')):   # the red of errors
            self.assertGreaterEqual(contrast(light, setup_theme.t(surface)), 4.5, light)

    def test_white_on_the_start_button_can_be_read(self):
        for state in ('primary', 'primary_hover', 'primary_pressed'):
            self.assertGreaterEqual(contrast('#FFFFFF', setup_theme.t(state)), 4.5, state)

    def test_a_type_tag_takes_its_colour_from_the_engine_and_the_text_that_reads_on_it(self):
        sheet = setup_theme.stylesheet()
        self.assertEqual(len(Color), 19)
        for name, rgb in Color.items():
            colour = setup_theme.type_color(name)
            self.assertEqual(colour, '#%02X%02X%02X' % tuple(int(part) for part in rgb.split(',')))
            self.assertIn(setup_theme.text_on(colour), ('#0E1118', '#F4F6FC'))
            self.assertGreaterEqual(contrast(setup_theme.text_on(colour), colour), 3.0, name)
            self.assertIn('QLabel#TypeTag[type="%s"] { background-color: %s; color: %s; }'
                          % (name, colour, setup_theme.text_on(colour)), sheet)
        self.assertEqual(setup_theme.type_color('water'), setup_theme.type_color('Water'))

    def test_the_style_sheet_is_made_of_the_tokens(self):
        sheet = setup_theme.stylesheet()
        for token in ('background', 'surface', 'card', 'border', 'accent', 'text', 'muted', 'hover', 'success',
                      'warning', 'danger', 'special', 'primary'):
            self.assertIn(setup_theme.t(token), sheet, token)
        self.assertIn(setup_theme.rgba(setup_theme.t('accent'), 0.18), sheet)
        self.assertEqual(setup_theme.rgba('#304057', 0.5), 'rgba(48, 64, 87, 0.5)')

    def test_icons_are_drawn_for_every_kind_the_dialog_uses(self):
        kinds = ('check', 'cross', 'warning', 'info', 'search', 'star', 'star_outline', 'refresh', 'copy', 'export',
                 'dice', 'lock', 'more')                 # more: the figure of the battle window's menu (2026-12-12)
        for kind in kinds:
            pixmap = setup_theme.icon(kind, '#FFFFFF', 16)
            self.assertFalse(pixmap.isNull(), kind)
            self.assertEqual(team_art.logical_size(pixmap), QSize(16, 16), kind)
            self.assertTrue(any(pixmap.toImage().pixel(x, y) >> 24 for y in range(0, 32, 2) for x in range(0, 32, 2)),
                            kind)                                # something is drawn
        with self.assertRaises(ValueError):
            setup_theme.icon('no such icon', '#FFFFFF')


class ElidedLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_it_is_whole_at_the_width_it_asks_for_and_cut_when_narrower(self):
        text = 'Landorus-Therian @ Focus Sash'
        label = ElidedLabel(text)
        self.assertEqual(label.text(), text)
        self.assertEqual(label.toolTip(), text)
        self.assertEqual(label.elided(label.sizeHint().width()), text)
        self.assertEqual(label.elided(10_000), text)
        cut = label.elided(70)
        self.assertTrue(cut.endswith('…') and len(cut) < len(text), cut)
        self.assertEqual(label.elided(0), '')
        self.assertTrue(label.text())                          # cut only in what is shown

    def test_what_it_shows_never_draws_wider_than_it_is(self):
        """Also in a weight the font does not have, where a glyph reaches past its advance."""
        text = 'Landorus-Therian @ Focus Sash 努力值'
        for weight in (QFont.Normal, QFont.DemiBold, QFont.Bold):
            label = label_in_weight(text, weight)
            whole = label.sizeHint().width()
            self.assertEqual(label.elided(whole), text, weight)
            self.assertEqual(label.elided(whole - 1).endswith('…'), True, weight)   # one pixel short: cut
            for width in range(24, whole, 3):
                shown = label.elided(width)
                self.assertTrue(shown, (weight, width))
                self.assertLessEqual(ElidedLabel._drawn_width(label.font(), shown), width, (weight, width, shown))

    def test_a_filling_label_asks_for_no_width_and_keeps_its_whole_text_for_the_tool_tip(self):
        text = 'Hawlucha Psychic Seed HO · #001'
        label = ElidedLabel(text, fill=True)
        self.assertEqual(label.sizeHint().width(), 0)
        self.assertEqual((label.text(), label.toolTip()), (text, text))
        self.assertEqual(label.minimumSizeHint().width(), 0)
        label.setText(None)
        self.assertEqual(label.text(), '')
        label.setText('again')
        self.assertEqual(label.text(), 'again')


def label_in_weight(text, weight):
    """An ``ElidedLabel`` in a weight of the font (one the font may not have, and draw as a
    synthesised bold)."""
    label = ElidedLabel(text)
    font = QFont(label.font())
    font.setWeight(weight)
    label.setFont(font)
    return label


class SearchBoxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_return_moves_on_instead_of_pressing_the_dialogs_button(self):
        box = SearchBox()
        box.setText('mawile')
        pressed = []
        box.returnPressed.connect(lambda: pressed.append(box.text()))
        QTest.keyClick(box, Qt.Key_Return)
        QTest.keyClick(box, Qt.Key_Enter)
        self.assertEqual(pressed, ['mawile', 'mawile'])
        self.assertEqual(box.text(), 'mawile')

    def test_escape_clears_the_text_before_it_goes_on(self):
        box = SearchBox()
        box.setText('mawile')
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        QApplication.sendEvent(box, event)
        self.assertTrue(event.isAccepted())
        self.assertEqual(box.text(), '')
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        QApplication.sendEvent(box, event)
        self.assertFalse(event.isAccepted())                   # nothing to clear: the dialog hears it


@unittest.skipUnless(HAS_ASSETS, 'the assets submodule is not checked out')
class ArtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_a_species_has_its_sprite_and_a_form_without_one_has_its_species(self):
        self.assertTrue(team_art.sprite_path('Landorus-Therian').endswith(os.path.join('pkm', 'landorus-therian.gif')))
        self.assertTrue(team_art.sprite_path('Gastrodon-East').endswith(os.path.join('pkm', 'gastrodon.gif')))
        # two segments less (Pichu-Spiky: nothing; Pichu: there): the walk keeps going (18)
        self.assertTrue(team_art.sprite_path('Pichu-Spiky-eared').endswith(os.path.join('pkm', 'pichu.gif')))
        self.assertIsNone(team_art.sprite_path('Not a Pokemon'))

    def test_a_sprite_is_read_once_at_its_own_size(self):
        pixmap = team_art.sprite('Landorus-Therian')
        self.assertFalse(pixmap.isNull())
        self.assertIs(team_art.sprite('Landorus-Therian'), pixmap)
        self.assertIsNone(team_art.sprite('Not a Pokemon'))

    def test_fitting_keeps_the_proportions(self):
        pixmap = team_art.sprite('Landorus-Therian')
        size = team_art.logical_size(pixmap)
        fitted = team_art.fitted(pixmap, 56, 56)
        self.assertLessEqual(max(fitted.width(), fitted.height()), 56)
        self.assertAlmostEqual(fitted.width() / fitted.height(), size.width() / size.height(), delta=0.02)
        self.assertIsNone(team_art.fitted(None, 56, 56))

    def test_the_small_icons_are_read_from_the_archive_and_a_form_gets_its_species(self):
        for name in ('Landorus-Therian', 'Gastrodon-East', 'Mawile-Mega', 'Tapu Lele'):
            icon = team_art.mini_icon(name)
            self.assertIsNotNone(icon, name)
            self.assertLessEqual(max(icon.width(), icon.height()), 48, name)
        self.assertIsNone(team_art.mini_icon('Not a Pokemon'))
        self.assertIs(team_art.mini_icon('Tapu Lele'), team_art.mini_icon('Tapu Lele'))   # read once
        gastrodon = team_art.mini_icon('Gastrodon')
        east = team_art.mini_icon('Gastrodon-East')     # a form without an icon of its own gets its species'
        self.assertIsNotNone(east)
        self.assertTrue(east.toImage().pixelColor(1, 1) == gastrodon.toImage().pixelColor(1, 1))
        # a form the zip has no icon of anywhere: none (98); and Pichu-Spiky-eared walks back to
        # Pichu's -- its own entry, where the zip has one, is that same picture
        self.assertIsNone(team_art.mini_icon('MissingNo.'))
        pichu = team_art.mini_icon('Pichu')
        spiky = team_art.mini_icon('Pichu-Spiky-eared')
        self.assertIsNotNone(spiky)
        self.assertTrue(spiky.toImage().pixelColor(1, 1) == pichu.toImage().pixelColor(1, 1))

    def test_a_placeholder_is_transparent_but_not_blank(self):
        placeholder = team_art.placeholder(56)
        self.assertEqual(team_art.logical_size(placeholder), QSize(56, 56))
        image = placeholder.toImage()
        self.assertTrue(any(image.pixel(x, y) >> 24 for y in range(0, image.height(), 4)
                            for x in range(0, image.width(), 4)))


class PresetFactsTests(unittest.TestCase):
    """What the browser reads off a preset without building the team."""

    def test_the_name_comes_from_the_words_of_the_file_name(self):
        self.assertEqual(display_name('mawile_magearna_ho'), 'Mawile Magearna HO')
        self.assertEqual(display_name('bulky_offense_bo'), 'Bulky Offense BO')
        self.assertEqual(display_name('pdtmaggronbulkyoffense'), None)      # run together: no name to make of it
        self.assertEqual(display_name('usmubersmetagamediscussionp6'), None)
        self.assertIsNone(display_name(''))

    def test_a_tag_named_by_the_file_and_one_inferred_from_the_team_are_kept_apart(self):
        self.assertEqual(named_tags('mawile_magearna_ho'), {'HO'})
        self.assertEqual(named_tags('002_medicham_thundurus_balance'), {'Balance'})
        self.assertEqual(named_tags('zekromstall'), {'Stall'})              # run together: only the long words
        self.assertEqual(named_tags('hoohbodoubleground'), set())
        self.assertEqual(named_tags('christohoripkingler12345'), set())
        self.assertEqual(inferred_tags(scan_team(RAIN_TEAM)), {'Rain', 'Mega', 'Z', 'Trick Room', 'Screens'})
        self.assertEqual(inferred_tags([]), set())
        self.assertEqual(set(TAGS), {'HO', 'Balance', 'Bulky Offense', 'Stall', 'Rain', 'Sun', 'Sand', 'Snow',
                                     'Trick Room', 'Screens', 'Mega', 'Z'})

    def test_what_is_read_off_a_team_sheet(self):
        sheet = ('Nickname (Landorus-Therian) (M) @ Choice Scarf\nAbility: Intimidate\nEVs: 4 HP\n- Earthquake\n- U-turn\n'
                 '\n\nMawile (F) @ Mawilite\nAbility: Intimidate\n- Sucker Punch\n\n\nGreninja @ Life Orb\n- Hydro Pump\n'
                 '\n\nNo Item Here\nAbility: Levitate\n- Thunderbolt')
        sets = scan_team(sheet)
        self.assertEqual(sets, [('Landorus-Therian', 'Choice Scarf', 'Intimidate', ['Earthquake', 'U-turn']),
                                ('Mawile', 'Mawilite', 'Intimidate', ['Sucker Punch']),
                                ('Greninja', 'Life Orb', None, ['Hydro Pump']),
                                ('No Item Here', None, 'Levitate', ['Thunderbolt'])])
        self.assertEqual(scan_team(sheet.replace('\n', '\r\n')), sets)     # either line ending
        self.assertEqual(scan_team('  \r\n\r\n '), [])
        self.assertEqual(scan_team(''), [])

    def test_a_preset_shows_its_name_or_its_number_with_its_tags_and_its_species(self):
        third = Preset(3, '003_mawile_magearna_ho.txt', preset_text(3))
        self.assertEqual((third.tid, third.tier, third.label, third.name), (3, 'ou', 'Mawile Magearna HO', 'Mawile Magearna HO'))
        self.assertEqual(third.named, {'HO'})
        self.assertEqual(third.tags, ['HO', 'Trick Room', 'Mega', 'Z'])   # in the order they are offered
        self.assertEqual(len(third.species), 6)
        self.assertIn('Mawile', third.species)
        self.assertNotIn('Mawile-Mega', third.species)                     # as the engine loads it
        self.assertIn('HO', third.tooltip())
        self.assertIn('Trick Room（由队伍内容推得）', third.tooltip())     # a guess is marked as one

        unnamed = Preset(153, '153_hoohbodoubleground.txt', preset_text(153))
        self.assertEqual((unnamed.name, unnamed.label, unnamed.tier), (None, 'Team #153', 'ubers'))

        last = Preset(501, '501_usumuugeneraldiscussion3641851page10.txt', preset_text(501))
        self.assertEqual((last.tier, last.label), ('uu', 'Team #501'))

    @quiet
    def test_what_the_browser_reads_matches_what_the_engine_loads(self):
        for tid in (3, 153, 392, 501):
            names = [pokemon.name for pokemon in parse_team_sheet(preset_text(tid))]
            self.assertEqual(Preset(tid, 'x.txt', preset_text(tid)).species, names, tid)

    def test_what_a_search_finds(self):
        third = Preset(3, '003_mawile_magearna_ho.txt', preset_text(3))
        self.assertTrue(matches(third, [], None))
        self.assertTrue(matches(third, ['mawile'], None))                  # a species, either case
        self.assertTrue(matches(third, ['MAWILE', 'Greninja'], None))      # every word
        self.assertTrue(matches(third, ['magearna'], None))                # a name
        self.assertFalse(matches(third, ['mawile', 'stall'], None))
        self.assertTrue(matches(third, ['#003'], None))                    # its own number
        self.assertTrue(matches(third, ['3'], None))
        self.assertFalse(matches(third, ['30'], None))
        self.assertTrue(matches(third, [], 'Trick Room'))                  # the tag filter
        self.assertFalse(matches(third, [], 'Stall'))
        self.assertTrue(matches(third, ['ho'], None))                      # a tag is searched too

    @quiet
    def test_every_preset_is_loaded_once_under_its_tier(self):
        ids = list_preset_team_ids()
        presets = load_presets(ids)
        self.assertEqual([preset.tid for preset in presets], ids)
        self.assertEqual(len(presets), 500)
        for preset in presets:
            self.assertEqual((preset.tier, len(preset.species)), (preset_tier(preset.tid), 6), preset.tid)
        self.assertEqual(load_presets([999999, 3, 'nope']), [presets[2]])
        self.assertIs(load_presets([3])[0], presets[2])                    # read once for as long as the file is
        forget_presets()
        self.assertIsNot(load_presets([3])[0], presets[2])


class PresetListModelTests(unittest.TestCase):
    """The rows: the model holds the presets, the filter searches, narrows and orders them,
    and a preset's id is the same in every order."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.model = PresetModel(load_presets(list_preset_team_ids('ou')))
        self.filter = PresetFilter()
        self.filter.setSourceModel(self.model)

    def ids(self):
        return self.filter.ids()

    def test_the_rows_are_the_presets_of_the_tier_in_their_order(self):
        self.assertEqual(self.ids(), list_preset_team_ids('ou'))
        self.assertEqual(self.filter.rowCount(), 152)
        index = self.filter.index(2, 0)
        self.assertIs(index.data(PRESET_ROLE), self.model.presets[2])
        self.assertEqual(index.data(Qt.DisplayRole), 'Mawile Magearna HO')
        self.assertIn('#003', index.data(Qt.ToolTipRole))
        self.assertFalse(index.data(FAVOURITE_ROLE))
        self.assertIsNone(self.filter.index(2, 0, self.filter.index(0, 0)).data(PRESET_ROLE))   # no rows under a row

    def test_search_and_tag_narrow_and_the_team_found_is_unchanged(self):
        self.filter.set_query('mawile')
        self.assertEqual(self.ids(), [preset.tid for preset in self.model.presets
                                      if matches(preset, ['mawile'], None)])
        self.assertIn(3, self.ids())
        self.filter.set_tag('HO')
        self.assertEqual(self.ids(), [preset.tid for preset in self.model.presets
                                      if matches(preset, ['mawile'], 'HO')])
        self.assertIn(3, self.ids())
        self.filter.set_query('   ')
        self.filter.set_tag(None)
        self.assertEqual(self.ids(), list_preset_team_ids('ou'))

    def test_the_orders_and_that_an_id_is_the_same_in_every_one(self):
        self.model.set_favourites({40, 20})
        self.model.set_recent([5, 20])
        ou = list_preset_team_ids('ou')
        self.filter.set_order('favourites')
        self.assertEqual(self.ids()[:2], [20, 40])
        self.assertEqual(self.ids()[2:], [tid for tid in ou if tid not in (20, 40)])
        self.filter.set_order('recent')                              # lately used first, the rest as they come
        self.assertEqual(self.ids()[:2], [5, 20])
        self.assertEqual(self.ids()[2:], [tid for tid in ou if tid not in (5, 20)])
        self.filter.set_order('default')
        self.assertEqual(self.ids(), list_preset_team_ids('ou'))
        self.assertEqual(self.filter.preset_at(self.filter.index(19, 0)).tid, 20)
        self.assertIsNone(self.filter.preset_at(self.filter.index(999, 0)))
        with self.assertRaises(ValueError):
            self.filter.set_order('rating')
        self.assertTrue(self.filter.index(19, 0).data(FAVOURITE_ROLE))
        self.assertFalse(self.filter.index(18, 0).data(FAVOURITE_ROLE))


if __name__ == '__main__':
    unittest.main()
