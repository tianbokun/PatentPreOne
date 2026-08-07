from __future__ import annotations

import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, QTextBrowser, QLabel,
)

from qt.file_dialogs import _call_portal, get_open_file_name
from PyQt5.QtWidgets import QFileDialog

_FILTER = "文档文件 (*.doc *.docx *.txt *.pdf *.wps);;所有文件 (*)"


class DiagDialog(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("文件对话框诊断")
        self.resize(520, 420)
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(
            "依次点击每个按钮，观察弹出的对话框：\n"
            "① 底部过滤器默认选中哪一项？\n"
            "② 文件列表是否显示 .doc/.docx/.wps 文件？\n"
            "③ 点击后下方会打印所选路径。"
        ))

        for label, handler in (
            ("① Portal 无过滤器（修复后方案）", self._portal_no_filter),
            ("② 当前代码路径（get_open_file_name）", self._current_path),
            ("③ QFileDialog ukui 原生（旧行为/兜底）", self._qfiledialog),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(handler)
            layout.addWidget(btn)

        self._log = QTextBrowser()
        self._log.setMinimumHeight(180)
        layout.addWidget(self._log)

    def _log_msg(self, msg):
        self._log.append(msg)

    def _portal_no_filter(self):
        self._log_msg("① 调用 _call_portal(\"open\", ..., options=None) ...")
        res = _call_portal("open", None, "诊断-无过滤")
        self._log_msg(f"① 结果: {res}")

    def _current_path(self):
        self._log_msg("② 调用 get_open_file_name(filter_str=_FILTER) ...")
        res = get_open_file_name(self, "诊断-当前路径", filter_str=_FILTER)
        self._log_msg(f"② 结果: {res}")

    def _qfiledialog(self):
        self._log_msg("③ 调用 QFileDialog.getOpenFileName(filter_str=_FILTER) ...")
        fp, _ = QFileDialog.getOpenFileName(
            self, "诊断-QFileDialog", "", _FILTER,
        )
        self._log_msg(f"③ 结果: {fp}")


if __name__ == "__main__":
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    w = DiagDialog()
    w.show()
    sys.exit(app.exec_())