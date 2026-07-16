import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QScrollArea,
    QTextEdit, QSizePolicy, QListWidget, QListWidgetItem,
)
from PyQt5.QtGui import QPixmap
from PyQt5.QtCore import Qt


class PreviewPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.header = QLabel("预览")
        self.header.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.header.setStyleSheet(
            "font-weight:bold;padding:8px 12px;background:#f0f0f0;border-bottom:1px solid #ddd;"
        )
        layout.addWidget(self.header)

        self.stack = QStackWidget()
        layout.addWidget(self.stack, 1)

        self.text_preview = QTextEdit()
        self.text_preview.setReadOnly(True)
        self.stack.addWidget(self.text_preview)

        self.pdf_scroll = QScrollArea()
        self.pdf_scroll.setWidgetResizable(True)
        self.pdf_content = QWidget()
        self.pdf_layout = QVBoxLayout(self.pdf_content)
        self.pdf_scroll.setWidget(self.pdf_content)
        self.stack.addWidget(self.pdf_scroll)

        self.empty_label = QLabel("选择一个文件进行预览")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet("color:#999;padding:40px;font-size:14px;")
        self.stack.addWidget(self.empty_label)

        self.file_list_widget = QListWidget()
        self.file_list_widget.setAlternatingRowColors(True)
        self.file_list_widget.itemDoubleClicked.connect(self._on_file_list_click)
        self.stack.addWidget(self.file_list_widget)

        self.stack.set_current(self.empty_label)
        self.setStyleSheet("background:white;border-left:1px solid #ddd;")

    def clear(self):
        self.stack.set_current(self.empty_label)
        self.header.setText("预览")

    def show_file_list(self, title: str, files: list):
        self.file_list_widget.clear()
        self.header.setText(title)
        for f in files:
            path = f.file_path if hasattr(f, 'file_path') else f.get("file_path", "")
            name = f.file_name if hasattr(f, 'file_name') else f.get("file_name", "")
            if not name:
                name = os.path.basename(path) if path else "?"
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            self.file_list_widget.addItem(item)
        self.stack.set_current(self.file_list_widget)

    def _on_file_list_click(self, item):
        path = item.data(Qt.UserRole) or ""
        if path and os.path.exists(path):
            self.preview(path)
        self.stack.set_current(self.empty_label)
        self.header.setText("预览")

    def preview(self, file_path: str):
        if not os.path.exists(file_path):
            self.text_preview.setPlainText(f"文件不存在: {file_path}")
            self.stack.set_current(self.text_preview)
            self.header.setText(f"预览: {os.path.basename(file_path)}")
            return
        ext = os.path.splitext(file_path)[1].lower()
        if ext in (".doc", ".docx"):
            self._preview_word(file_path)
        elif ext == ".pdf":
            self._preview_pdf(file_path)
        else:
            self.text_preview.setPlainText(f"不支持预览此文件类型: {ext}")
            self.stack.set_current(self.text_preview)
            self.header.setText(f"预览: {os.path.basename(file_path)}")

    def _preview_word(self, file_path: str):
        from src.case_manager.preview import preview_doc
        html = preview_doc(file_path)
        self.text_preview.setHtml(html)
        self.stack.set_current(self.text_preview)
        self.header.setText(f"预览: {os.path.basename(file_path)}")

    def _preview_pdf(self, file_path: str):
        import fitz
        doc = fitz.open(file_path)
        while self.pdf_layout.count():
            item = self.pdf_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for page_num in range(len(doc)):
            page = doc[page_num]
            mat = fitz.Matrix(1.5, 1.5)
            pix = page.get_pixmap(matrix=mat)
            img_data = pix.tobytes("png")
            qp = QPixmap()
            qp.loadFromData(img_data)
            label = QLabel()
            label.setPixmap(qp)
            label.setAlignment(Qt.AlignCenter)
            page_label = QLabel(f"第 {page_num + 1} 页")
            page_label.setAlignment(Qt.AlignCenter)
            page_label.setStyleSheet(
                "color:#666;font-size:12px;background:#f5f5f5;padding:2px;"
            )
            self.pdf_layout.addWidget(page_label)
            self.pdf_layout.addWidget(label)
        self.pdf_layout.addStretch()
        doc.close()
        self.stack.set_current(self.pdf_scroll)
        self.header.setText(f"预览: {os.path.basename(file_path)}")


class QStackWidget(QWidget):
    """Simple stack that shows only one child at a time."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._current = None

    def addWidget(self, widget):
        widget.setParent(self)
        self._layout.addWidget(widget)
        widget.hide()

    def set_current(self, widget):
        if self._current:
            self._current.hide()
        self._current = widget
        widget.show()
