import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy,
)
from PyQt5.QtCore import Qt, pyqtSignal

from qt.file_dialogs import get_open_file_names
from qt.widgets.file_row import build_file_filter


class MultiFileRow(QWidget):
    files_changed = pyqtSignal(str)
    list_requested = pyqtSignal(str)

    def __init__(self, file_type: str, label: str, extensions: str = "",
                 parent=None):
        super().__init__(parent)
        self.file_type = file_type
        self.extensions = extensions
        self._paths: list[str] = []
        self._file_ids: dict[str, str] = {}
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)

        header = QHBoxLayout()
        self.label = QLabel(label)
        self.label.setMinimumWidth(150)
        self.label.setStyleSheet("font-weight:bold;")
        header.addWidget(self.label)
        header.addStretch()
        self.add_btn = QPushButton("选择文件（可多选）")
        self.add_btn.clicked.connect(self._select_files)
        header.addWidget(self.add_btn)
        self.list_btn = QPushButton("查看列表")
        self.list_btn.clicked.connect(self._request_list)
        header.addWidget(self.list_btn)
        self.file_count_label = QLabel("0 个文件")
        self.file_count_label.setStyleSheet("color:#999;")
        self.file_count_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        header.addWidget(self.file_count_label)
        layout.addLayout(header)

    def set_files(self, files: list):
        self._paths = []
        self._file_ids = {}
        for cf in files:
            path = cf.file_path if hasattr(cf, 'file_path') else cf.get("file_path", "")
            fid = cf.id if hasattr(cf, 'id') else cf.get("id", "")
            if path:
                self._paths.append(path)
                if fid:
                    self._file_ids[path] = fid
        self._update_count()

    def _select_files(self):
        fallback = "文档/PDF (*.doc *.docx *.pdf);;所有文件 (*)"
        filter_str = build_file_filter(self.extensions, fallback)
        paths = get_open_file_names(
            self, f"选择 {self.label.text()}", "", filter_str,
        )
        if not paths:
            return
        for path in paths:
            if path not in self._file_ids:
                self._paths.append(path)
        self._update_count()
        self.files_changed.emit(self.file_type)

    def _request_list(self):
        self.list_requested.emit(self.file_type)

    def get_selected_paths(self) -> list[str]:
        return list(self._paths)

    def get_file_ids(self) -> list[str]:
        return list(self._file_ids.values())

    def _update_count(self):
        cnt = len(self._paths)
        self.file_count_label.setText(f"{cnt} 个文件")
