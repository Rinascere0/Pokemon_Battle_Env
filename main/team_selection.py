# -*- coding: utf-8 -*-
"""队伍载入方式选择（文件 / 预置+预览 / 随机）。"""
import base64
import os
from dataclasses import dataclass

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QRadioButton,
    QButtonGroup, QComboBox, QTextEdit, QFileDialog, QMessageBox, QWidget,
    QGroupBox,
)

from lib.read_team import (
    TeamParseError,
    list_preset_team_ids,
    parse_team_sheet,
    validate_team_legality,
)


@dataclass
class TeamChoice:
    mode: str  # 'random' | 'preset' | 'text'
    preset_id: int = None
    showdown_text: str = None

    def to_wire(self) -> str:
        if self.mode == 'random':
            return 'RANDOM'
        if self.mode == 'preset':
            return f'PRESET|{self.preset_id}'
        if self.mode == 'text':
            raw = self.showdown_text.encode('utf-8')
            return 'TEXT|' + base64.b64encode(raw).decode('ascii')
        return 'RANDOM'


def apply_team_wire_to_my_player(player, wire: str):
    """Parse server/client wire string and set myPlayer team load fields + _team_configured."""
    wire = (wire or '').strip()
    if not wire or wire.upper() == 'RANDOM':
        player._team_load_mode = 'random'
        player._team_preset_id = None
        player._team_showdown_text = None
    elif wire.upper().startswith('PRESET|'):
        player._team_load_mode = 'preset'
        player._team_preset_id = int(wire.split('|', 1)[1])
        player._team_showdown_text = None
    elif wire.upper().startswith('TEXT|'):
        player._team_load_mode = 'text'
        b64 = wire.split('|', 1)[1]
        player._team_showdown_text = base64.b64decode(b64).decode('utf-8')
        player._team_preset_id = None
    else:
        player._team_load_mode = 'random'
        player._team_preset_id = None
        player._team_showdown_text = None
    player._team_configured = True


def team_base_dir():
    p = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(p, '..', 'team'))


class TeamSelectionDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('选择队伍')
        self.setMinimumSize(520, 420)
        self._preset_ids = list_preset_team_ids()
        self._file_path = None

        layout = QVBoxLayout(self)

        self.rb_file = QRadioButton('从文件导入队伍（Showdown 格式）')
        self.rb_preset = QRadioButton('选择预置队伍（可预览）')
        self.rb_random = QRadioButton('随机预置队伍')
        self._group = QButtonGroup(self)
        self._group.addButton(self.rb_file, 0)
        self._group.addButton(self.rb_preset, 1)
        self._group.addButton(self.rb_random, 2)
        if self._preset_ids:
            self.rb_preset.setChecked(True)
        else:
            self.rb_random.setChecked(True)

        layout.addWidget(self.rb_file)
        file_row = QHBoxLayout()
        self.btn_browse = QPushButton('浏览…')
        self.lbl_file = QLabel('未选择文件')
        self.lbl_file.setWordWrap(True)
        file_row.addWidget(self.btn_browse)
        file_row.addWidget(self.lbl_file, 1)
        layout.addLayout(file_row)

        layout.addWidget(self.rb_preset)
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel('预置编号:'))
        self.combo_preset = QComboBox()
        for tid in self._preset_ids:
            self.combo_preset.addItem(f'#{tid}', tid)
        if not self._preset_ids:
            self.combo_preset.addItem('(无预置文件)', None)
            self.combo_preset.setEnabled(False)
        preset_row.addWidget(self.combo_preset, 1)
        layout.addLayout(preset_row)

        preview_box = QGroupBox('队伍预览（解析校验）')
        pv_layout = QVBoxLayout(preview_box)
        self.txt_preview = QTextEdit()
        self.txt_preview.setReadOnly(True)
        self.txt_preview.setMinimumHeight(180)
        pv_layout.addWidget(self.txt_preview)
        layout.addWidget(preview_box)

        layout.addWidget(self.rb_random)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        ok_btn = QPushButton('确定')
        cancel_btn = QPushButton('取消')
        btn_row.addWidget(ok_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

        self.btn_browse.clicked.connect(self._browse_file)
        self.combo_preset.currentIndexChanged.connect(self._update_preset_preview)
        self.rb_file.toggled.connect(self._on_mode_change)
        self.rb_preset.toggled.connect(self._on_mode_change)
        self.rb_random.toggled.connect(self._on_mode_change)
        ok_btn.clicked.connect(self._on_ok)
        cancel_btn.clicked.connect(self.reject)

        self._on_mode_change()
        if self._preset_ids:
            self._update_preset_preview()

    def _on_mode_change(self):
        file_on = self.rb_file.isChecked()
        preset_on = self.rb_preset.isChecked()
        self.btn_browse.setEnabled(file_on)
        self.lbl_file.setEnabled(file_on)
        self.combo_preset.setEnabled(preset_on and bool(self._preset_ids))
        self.txt_preview.setEnabled(preset_on or file_on)
        if self.rb_random.isChecked():
            self.txt_preview.clear()
            self.txt_preview.setPlaceholderText('随机模式无预览')
        elif file_on and self._file_path:
            self._load_file_preview(self._file_path)
        elif preset_on:
            self._update_preset_preview()

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '选择队伍文件', team_base_dir(), 'Text (*.txt);;All (*.*)'
        )
        if not path:
            return
        self._file_path = path
        self.lbl_file.setText(path)
        self._load_file_preview(path)

    def _load_file_preview(self, path):
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError as e:
            self.txt_preview.setPlainText(f'读取失败: {e}')
            return
        self._show_parse_preview(text)

    def _update_preset_preview(self):
        if not self.rb_preset.isChecked():
            return
        tid = self.combo_preset.currentData()
        if tid is None:
            self.txt_preview.clear()
            return
        fp = os.path.join(team_base_dir(), str(tid))
        try:
            with open(fp, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError as e:
            self.txt_preview.setPlainText(f'读取失败: {e}')
            return
        self._show_parse_preview(text)

    def _show_parse_preview(self, text):
        try:
            pkms = parse_team_sheet(text)
            lines = [f'{i + 1}. {p.name}' for i, p in enumerate(pkms)]
            self.txt_preview.setPlainText('解析成功（6 只）:\n' + '\n'.join(lines))
        except TeamParseError as e:
            self.txt_preview.setPlainText(f'解析失败:\n{e}')

    def _on_ok(self):
        if self.rb_random.isChecked():
            self._result = TeamChoice(mode='random')
            self.accept()
            return

        if self.rb_preset.isChecked():
            tid = self.combo_preset.currentData()
            if tid is None:
                QMessageBox.warning(self, '队伍', '没有可用预置队伍')
                return
            fp = os.path.join(team_base_dir(), str(tid))
            try:
                with open(fp, 'r', encoding='utf-8', errors='replace') as f:
                    text = f.read()
                pkms = parse_team_sheet(text)
                if not validate_team_legality(pkms):
                    QMessageBox.warning(self, '队伍', '队伍未通过合法性检查')
                    return
            except TeamParseError as e:
                QMessageBox.warning(self, '队伍', str(e))
                return
            except OSError as e:
                QMessageBox.warning(self, '队伍', f'读取失败: {e}')
                return
            self._result = TeamChoice(mode='preset', preset_id=int(tid))
            self.accept()
            return

        if self.rb_file.isChecked():
            if not self._file_path:
                QMessageBox.warning(self, '队伍', '请先选择文件')
                return
            try:
                with open(self._file_path, 'r', encoding='utf-8', errors='replace') as f:
                    text = f.read()
                pkms = parse_team_sheet(text)
                if not validate_team_legality(pkms):
                    QMessageBox.warning(self, '队伍', '队伍未通过合法性检查')
                    return
            except TeamParseError as e:
                QMessageBox.warning(self, '队伍', str(e))
                return
            except OSError as e:
                QMessageBox.warning(self, '队伍', f'读取失败: {e}')
                return
            self._result = TeamChoice(mode='text', showdown_text=text)
            self.accept()
            return

    def get_choice(self) -> TeamChoice:
        return getattr(self, '_result', None)
