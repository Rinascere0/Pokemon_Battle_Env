# -*- coding: utf-8 -*-
"""The login dialog of the online mode checks the form before it closes (UI review
item 14).  It used to close first, and the window then warned about an empty user
name or a bad port, so everything had to be typed again.

Run with a Qt-capable interpreter and QT_QPA_PLATFORM=offscreen (set here).
"""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtWidgets import QApplication, QDialog

from ui.dialogs.login_diag import LoginDialog


class LoginDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def dialog(self, username='ash', port='12345'):
        dialog = LoginDialog()
        dialog.username_edit.setText(username)
        dialog.port_edit.setText(port)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_a_filled_form_is_accepted(self):
        dialog = self.dialog(port='65000')
        dialog.ok_button.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        self.assertEqual(dialog.get_user_info(), ('ash', '', '127.0.0.1', '65000'))

    def test_an_empty_user_name_keeps_the_dialog_open(self):
        dialog = self.dialog(username='   ')
        dialog.ok_button.click()
        self.assertNotEqual(dialog.result(), QDialog.Accepted)
        self.assertEqual(dialog.error_label.text(), '用户名不能为空!')
        self.assertTrue(dialog.error_label.isVisibleTo(dialog))
        # the same click accepts once the name is there
        dialog.username_edit.setText('ash')
        dialog.ok_button.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)

    def test_a_port_that_is_not_a_number_from_1_to_65535_keeps_the_dialog_open(self):
        cases = (('abc', '端口必须是有效的整数!'), ('12.5', '端口必须是有效的整数!'),
                 ('-1', '端口必须在 1～65535 之间!'), ('0', '端口必须在 1～65535 之间!'),
                 ('70000', '端口必须在 1～65535 之间!'))
        for port, message in cases:
            dialog = self.dialog(port=port)
            dialog.ok_button.click()
            self.assertNotEqual(dialog.result(), QDialog.Accepted, port)
            self.assertEqual(dialog.error_label.text(), message, port)
            self.assertEqual(dialog.port_edit.text(), port)        # what was typed is still there

    def test_the_room_around_the_numbers_is_ignored(self):
        dialog = self.dialog(username='  ash  ', port=' 65000 ')
        dialog.ok_button.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        self.assertEqual(dialog.get_user_info(), ('ash', '', '127.0.0.1', '65000'))

    def test_an_empty_port_and_host_are_the_defaults(self):
        dialog = self.dialog()
        dialog.port_edit.setText('')
        dialog.host_edit.setText('')
        dialog.ok_button.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        self.assertEqual(dialog.get_user_info(), ('ash', '', '127.0.0.1', '12345'))

    def test_nothing_is_complained_about_while_the_form_is_clean(self):
        dialog = self.dialog()
        self.assertEqual(dialog.problem(), '')
        self.assertEqual(dialog.error_label.text(), '')
        self.assertFalse(dialog.error_label.isVisibleTo(dialog))

    def test_matchmaking_tier_selector_allows_play_up_and_blocks_play_down(self):
        # Without team_tier: tier controls stay hidden and match_tier() is None.
        plain = self.dialog()
        self.assertIsNone(plain.lbl_team_tier)
        self.assertIsNone(plain.combo_match_tier)
        self.assertIsNone(plain.match_tier())

        def item_at(combo, tier):
            idx = combo.findData(tier)
            self.assertGreaterEqual(idx, 0, tier)
            return idx, combo.model().item(idx)

        # UU team: defaults to UU, no warning; selecting OU shows lower-tier recommendation notice.
        uu = LoginDialog(team_tier='uu')
        self.addCleanup(uu.deleteLater)
        self.assertFalse(uu.lbl_team_tier.isHidden())
        self.assertEqual(uu.lbl_team_tier.text(), 'UU')
        self.assertEqual(uu.match_tier(), 'uu')
        self.assertTrue(uu.lbl_tier_warn.isHidden())
        self.assertTrue(item_at(uu.combo_match_tier, 'uu')[1].isEnabled())
        ou_idx, ou_item = item_at(uu.combo_match_tier, 'ou')
        self.assertTrue(ou_item.isEnabled())
        self.assertTrue(item_at(uu.combo_match_tier, 'ubers')[1].isEnabled())
        uu.combo_match_tier.setCurrentIndex(ou_idx)
        self.assertEqual(uu.match_tier(), 'ou')
        self.assertFalse(uu.lbl_tier_warn.isHidden())
        self.assertIn('推荐选择更低分级（UU）', uu.lbl_tier_warn.text())

        # OU team: UU is visibly disabled, OU & Ubers enabled.
        ou = LoginDialog(team_tier='ou')
        self.addCleanup(ou.deleteLater)
        self.assertEqual(ou.match_tier(), 'ou')
        uu_idx, uu_item = item_at(ou.combo_match_tier, 'uu')
        self.assertIn('不可低于队伍分级', ou.combo_match_tier.itemText(uu_idx))
        self.assertFalse(uu_item.isEnabled())
        self.assertTrue(item_at(ou.combo_match_tier, 'ou')[1].isEnabled())
        self.assertTrue(item_at(ou.combo_match_tier, 'ubers')[1].isEnabled())
        # Passing a lower initial match_tier clamps back to team's own tier.
        ou_clamped = LoginDialog(team_tier='ou', match_tier='uu')
        self.addCleanup(ou_clamped.deleteLater)
        self.assertEqual(ou_clamped.match_tier(), 'ou')

        # Ubers team: UU and OU disabled, only Ubers enabled.
        ubers = LoginDialog(team_tier='ubers')
        self.addCleanup(ubers.deleteLater)
        self.assertFalse(item_at(ubers.combo_match_tier, 'uu')[1].isEnabled())
        self.assertFalse(item_at(ubers.combo_match_tier, 'ou')[1].isEnabled())
        self.assertTrue(item_at(ubers.combo_match_tier, 'ubers')[1].isEnabled())
        self.assertEqual(ubers.match_tier(), 'ubers')


if __name__ == '__main__':
    unittest.main()
