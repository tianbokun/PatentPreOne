import os

from PyQt5.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtCore import QUrl

from qt.file_dialogs import get_open_file_name


def build_file_filter(extensions: str, fallback: str) -> str:
    """由模板扩展名字符串（如 ".doc,.docx,.wps,.pdf"）生成文件对话框过滤器。"""
    if not extensions:
        return fallback
    patterns = []
    for part in extensions.replace("；", ",").split(","):
        ext = part.strip().lstrip(".")
        if ext:
            patterns.append(f"*.{ext}")
    if not patterns:
        return fallback
    return f"文档文件 ({' '.join(patterns)});;所有文件 (*)"


class FileRow(QWidget):
    file_selected = pyqtSignal(str, str)
    file_removed = pyqtSignal(str)
    preview_requested = pyqtSignal(str)

    _EXT_FILTERS = {
        "applicant_pdf": "PDF 文件 (*.pdf)",
        "applicant_word": "可编辑文档 (*.doc *.docx *.wps *.txt *.pdf)",
        "first_response": "可编辑文档 (*.doc *.docx *.wps *.txt *.pdf)",
        "rebuttal_pdf": "PDF 文件 (*.pdf)",
        "second_response": "可编辑文档 (*.doc *.docx *.wps *.txt *.pdf)",
        "revised_application_pdf": "可编辑文档 (*.doc *.docx *.wps *.txt *.pdf)",
        "search_report": "可编辑文档 (*.doc *.docx *.wps *.txt *.pdf)",
        "comparison_files": "文档/PDF (*.doc *.docx *.pdf)",
    }

    def __init__(self, file_type: str, label: str, required: bool = False,
                 extensions: str = "", parent=None):
        super().__init__(parent)
        self.file_type = file_type
        self.extensions = extensions
        self.file_path = ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)

        req_mark = " *" if required else ""
        self.label = QLabel(label + req_mark)
        self.label.setMinimumWidth(150)
        style = "font-weight:bold;"
        if required:
            style += "color:#c00;"
        self.label.setStyleSheet(style)
        layout.addWidget(self.label)

        self.path_label = QLabel("（未选择）")
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.path_label.setStyleSheet("color:#999;")
        self.path_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout.addWidget(self.path_label, 1)

        self.select_btn = QPushButton("选择文件")
        self.select_btn.clicked.connect(self._select_file)
        layout.addWidget(self.select_btn)

        self.open_btn = QPushButton("打开")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_file)
        layout.addWidget(self.open_btn)

        self.preview_btn = QPushButton("预览")
        self.preview_btn.setEnabled(False)
        self.preview_btn.clicked.connect(self._preview_file)
        layout.addWidget(self.preview_btn)

        self.clear_btn = QPushButton("✕")
        self.clear_btn.setFixedWidth(30)
        self.clear_btn.setEnabled(False)
        self.clear_btn.clicked.connect(self._clear_file)
        layout.addWidget(self.clear_btn)

    def _select_file(self):
        filter_str = self._EXT_FILTERS.get(
            self.file_type,
            build_file_filter(self.extensions, "所有文件 (*)"))
        path = get_open_file_name(
            self, f"选择 {self.label.text()}", "", filter_str
        )
        if not path:
            return
        self.set_path(path)
        self.file_selected.emit(self.file_type, path)

    def set_path(self, path: str):
        self.file_path = path
        if path:
            self.path_label.setText(os.path.basename(path))
            self.path_label.setToolTip(path)
            self.path_label.setStyleSheet("")
            self.open_btn.setEnabled(True)
            self.preview_btn.setEnabled(True)
            self.clear_btn.setEnabled(True)
        else:
            self.file_path = ""
            self.path_label.setText("（未选择）")
            self.path_label.setToolTip("")
            self.path_label.setStyleSheet("color:#999;")
            self.open_btn.setEnabled(False)
            self.preview_btn.setEnabled(False)
            self.clear_btn.setEnabled(False)

    def _open_file(self):
        if self.file_path and os.path.exists(self.file_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.file_path))

    def _preview_file(self):
        if self.file_path and os.path.exists(self.file_path):
            self.preview_requested.emit(self.file_path)

    def _clear_file(self):
        self.set_path("")
        self.file_removed.emit(self.file_type)
