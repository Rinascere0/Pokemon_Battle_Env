# -*- coding: utf-8 -*-
"""The names in the six switch slots under the battle screen (UI review item 13,
second half).  They used to be cut after ten letters ("Landorus-T"); now a name that
does not fit its slot is elided and the slot's tooltip has it whole.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtGui import QFontMetrics
from PyQt5.QtWidgets import QApplication


from net.ids import Signal

from ui import battle_window as client_ui
from ui.battle_window import _set_switch_slot_text
from tests import test_ui_client as base
from tests import test_ui_status as status

NAMES = ['Landorus-Therian', 'Mew', 'Necrozma-Dusk-Mane', 'Crabominable', 'Fletchinder', 'Tapu Fini']


def make_window():
    with patch.object(client_ui, '_ensure_icon_dir', lambda: None):
        return base.Client_UI(base.FakeClient(), 1, online=True)


def widest_line(widget):
    fm = QFontMetrics(widget.font())
    return max(fm.boundingRect(line).width() for line in widget.text().split('\n'))


class SwitchSlotNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_a_long_name_is_elided_to_its_slot_and_whole_in_the_tip(self):
        ui = make_window()
        state = status._state()
        for i, name in enumerate(NAMES):
            state['my_team']['pkms'][i]['name'] = name
        ui.update(state, Signal.Move)
        for i, name in enumerate(NAMES):
            slot = ui.pkm_switch[i]
            shown = slot.text().split('\n')[0]
            self.assertLessEqual(widest_line(slot), slot.width(), name)     # nothing runs out of the slot
            if shown != name:
                self.assertTrue(shown.endswith('…'), (name, shown))         # elided, not cut
                self.assertTrue(name.startswith(shown[:-1]), (name, shown))  # ... keeping the start
            self.assertTrue(slot.toolTip().startswith(name + '\n'), name)

    def test_a_name_that_fits_is_shown_whole(self):
        ui = make_window()
        state = status._state()
        for pkm in state['my_team']['pkms']:
            pkm['name'] = 'Mew'
        ui.update(state, Signal.Move)
        self.assertEqual([slot.text().split('\n')[0] for slot in ui.pkm_switch], ['Mew'] * 6)

    def test_the_hp_line_stays_as_it_was(self):
        ui = make_window()
        state = status._state()
        state['my_team']['pkms'][0]['name'] = 'Landorus-Therian'
        state['my_team']['pkms'][0]['hp'] = 343
        state['my_team']['pkms'][0]['maxhp'] = 350
        ui.update(state, Signal.Move)
        self.assertEqual(ui.pkm_switch[0].text().split('\n')[1], '343/350')


class SwitchSlotTextHelperTests(unittest.TestCase):
    """The helper alone, on names of every length."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_the_text_never_gets_wider_than_the_slot(self):
        slot = make_window().pkm_switch[0]
        self.assertEqual(slot.width(), 176)              # a team card since the redesign of 2026-12-12 (ui/battle_widgets.py SLOT)
        for length in range(1, 61):
            name = 'X' * length
            _set_switch_slot_text(slot, name, '343/343')
            shown, hp = slot.text().split('\n')
            self.assertLessEqual(widest_line(slot), slot.width(), length)
            self.assertEqual(hp, '343/343')
            if shown != name:
                self.assertTrue(shown.endswith('…'), (length, shown))
                self.assertTrue(name.startswith(shown[:-1]), (length, shown))

    def test_a_name_is_cut_no_earlier_than_it_has_to_be(self):
        """With one letter more before the ellipsis, the line would not fit the card's room for its text (the card
        is 176 wide and spends the rest on its icon, the edges and the air: ``TeamCard.text_room``)."""
        slot = make_window().pkm_switch[0]
        fm = QFontMetrics(slot.font())
        for name in ('Landorus-Therian', 'Necrozma-Dusk-Mane', 'X' * 40):
            _set_switch_slot_text(slot, name, '343/343')
            shown = slot.text().split('\n')[0]
            if shown == name:
                continue
            kept = shown[:-1]
            longer = kept + name[len(kept)] + '…'
            self.assertGreater(fm.boundingRect(longer).width(), slot.text_room(), name)


if __name__ == '__main__':
    unittest.main()
