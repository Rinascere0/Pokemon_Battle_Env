# -*- coding: utf-8 -*-
"""The login dialog of the online mode.  It checks what was typed before it closes:
an empty user name, or a port that is not a whole number from 1 to 65535, is pointed
out in the dialog itself, which stays open with everything as it was typed."""
import sys
from PyQt5.QtWidgets import (QApplication, QMainWindow, QPushButton, QDialog,
                             QLabel, QLineEdit, QVBoxLayout, QHBoxLayout,
                             QMessageBox, QWidget)
from PyQt5.QtCore import Qt

class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("用户登录")
        self.setMinimumWidth(300)

        # 创建用户名和密码输入框
        self.username_label = QLabel("用户名:")
        self.username_edit = QLineEdit()

        self.password_label = QLabel("密码:")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)  # 密码以圆点显示

        self.host_label = QLabel("服务器 IP:")
        self.host_edit = QLineEdit()
        self.host_edit.setText("127.0.0.1")

        self.port_label = QLabel("端口:")
        self.port_edit = QLineEdit()
        self.port_edit.setText("12345")

        # 表单哪里填得不对；可以接受时是空的、不显示
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #d32f2f;")    # 在浅色和深色的系统配色下都读得清
        self.error_label.setVisible(False)

        # 创建按钮
        self.ok_button = QPushButton("确定")
        self.cancel_button = QPushButton("取消")

        # 设置布局
        main_layout = QVBoxLayout()

        # 添加用户名和密码输入框
        user_layout = QHBoxLayout()
        user_layout.addWidget(self.username_label)
        user_layout.addWidget(self.username_edit)
        main_layout.addLayout(user_layout)

        pwd_layout = QHBoxLayout()
        pwd_layout.addWidget(self.password_label)
        pwd_layout.addWidget(self.password_edit)
        main_layout.addLayout(pwd_layout)

        host_layout = QHBoxLayout()
        host_layout.addWidget(self.host_label)
        host_layout.addWidget(self.host_edit)
        main_layout.addLayout(host_layout)

        port_layout = QHBoxLayout()
        port_layout.addWidget(self.port_label)
        port_layout.addWidget(self.port_edit)
        main_layout.addLayout(port_layout)

        main_layout.addWidget(self.error_label)

        # 添加按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        button_layout.addWidget(self.ok_button)
        button_layout.addWidget(self.cancel_button)
        main_layout.addLayout(button_layout)

        self.setLayout(main_layout)

        # 连接信号和槽：确定先校验，通过才关闭
        self.ok_button.clicked.connect(self._accept_if_valid)
        self.cancel_button.clicked.connect(self.reject)

    def problem(self):
        """表单哪里还不能接受；可以接受时返回空串。端口留空按默认的 12345 算。"""
        if not self.username_edit.text().strip():
            return "用户名不能为空!"
        try:
            port = int(self.port_edit.text().strip() or "12345")
        except ValueError:
            return "端口必须是有效的整数!"
        if not 1 <= port <= 65535:
            return "端口必须在 1～65535 之间!"
        return ""

    def _accept_if_valid(self):
        text = self.problem()
        if not text:
            self.accept()
            return
        self.error_label.setText(text)
        self.error_label.setVisible(True)
        field = self.username_edit if text.startswith("用户名") else self.port_edit
        field.setFocus()
        field.selectAll()

    def get_user_info(self):
        """用户名、密码、服务器地址与端口（端口为字符串）。

        对话框是按“确定”关掉的时，这些值已经通过 ``problem`` 的检查。"""
        host = self.host_edit.text().strip() or "127.0.0.1"
        port = self.port_edit.text().strip() or "12345"
        return self.username_edit.text().strip(), self.password_edit.text(), host, port
