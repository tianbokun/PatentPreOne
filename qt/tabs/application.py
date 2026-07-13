from __future__ import annotations

import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QLineEdit, QTableWidget, QTableWidgetItem,
    QGroupBox, QGridLayout, QHeaderView, QMessageBox,
)
from PyQt5.QtCore import Qt

from app.settings import DB_PATH, APPS_DIR, app_manager
from src.storage.user_manager import UserManager
from src.domain.patent_application import FILE_TYPE_DEFINITIONS
from qt.workers.base_worker import SyncWorker


class ApplicationTab(QWidget):
    """Tab 3: 申请管理 - create and manage patent applications."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.user_id = self._get_default_user_id()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setSpacing(12)
        self._content_layout.setContentsMargins(12, 12, 12, 12)

        self._build_create_section()
        self._build_list_section()
        self._content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _get_default_user_id(self) -> str:
        um = UserManager(DB_PATH)
        return um.get_or_create_default_user()["user_id"]

    # ── Create Section ──────────────────────────────────

    def _build_create_section(self):
        g = QGroupBox("创建新申请")
        layout = QVBoxLayout(g)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("专利名称:"))
        self.app_title = QLineEdit()
        self.app_title.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.app_title.setPlaceholderText("输入专利名称")
        row1.addWidget(self.app_title, 2)
        row1.addWidget(QLabel("申请人:"))
        self.app_applicant = QLineEdit()
        self.app_applicant.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.app_applicant.setPlaceholderText("输入申请人名称")
        row1.addWidget(self.app_applicant, 1)
        layout.addLayout(row1)

        layout.addWidget(QLabel("上传文件（至少上传一个）:"))

        self.file_slots = {}
        grid = QGridLayout()
        grid.setVerticalSpacing(6)
        for i, (type_key, display_name) in enumerate(FILE_TYPE_DEFINITIONS):
            label = QLabel(display_name)
            path_label = QLineEdit()
            path_label.setReadOnly(True)
            path_label.setPlaceholderText("未选择文件")
            btn = QPushButton("选择文件")
            slot = {
                "label": label,
                "path": path_label,
                "btn": btn,
                "type_key": type_key,
            }
            btn.clicked.connect(lambda _, k=type_key, p=path_label: self._select_file(k, p))
            grid.addWidget(label, i, 0)
            grid.addWidget(path_label, i, 1, 1, 2)
            grid.addWidget(btn, i, 3)
            self.file_slots[type_key] = slot

        layout.addLayout(grid)

        bar = QHBoxLayout()
        self.create_btn = QPushButton("📦 创建申请")
        self.create_msg = QLineEdit()
        self.create_msg.setReadOnly(True)
        bar.addWidget(self.create_btn)
        bar.addWidget(self.create_msg, 1)
        layout.addLayout(bar)

        self._content_layout.addWidget(g)
        self.create_btn.clicked.connect(self._create_application)

    def _select_file(self, type_key: str, path_widget: QLineEdit):
        from PyQt5.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, f"选择 {dict(FILE_TYPE_DEFINITIONS).get(type_key, type_key)}",
            "", "支持文件 (*.pdf *.doc *.docx *.txt *.xml);;所有文件 (*)"
        )
        if path:
            path_widget.setText(path)
            path_widget.setToolTip(path)

    def _create_application(self):
        title = self.app_title.text().strip()
        applicant = self.app_applicant.text().strip()
        if not title:
            QMessageBox.warning(self, "提示", "请输入专利名称")
            return

        files = {}
        for type_key, slot in self.file_slots.items():
            path = slot["path"].text().strip()
            if path and os.path.exists(path):
                files[type_key] = path

        if not files:
            QMessageBox.warning(self, "提示", "请至少上传一个文件")
            return

        self.create_btn.setEnabled(False)
        self.create_msg.setText("⏳ 创建中...")
        self._worker = SyncWorker(self._do_create, title, applicant, files)
        self._worker.result_ready.connect(self._on_create_done)
        self._worker.error_occurred.connect(lambda e: self.create_msg.setText(f"❌ {e}"))
        self._worker.finished.connect(lambda: self.create_btn.setEnabled(True))
        self._worker.start()

    def _do_create(self, title: str, applicant: str, files: dict) -> str:
        app_id = app_manager.create(
            user_id=self.user_id,
            applicant_name=applicant,
            patent_title=title,
            files=files,
        )
        return f"✅ 创建成功 (ID: {app_id[:8]}...)"

    def _on_create_done(self, msg: str):
        self.create_msg.setText(msg)
        self._refresh_table()
        # Clear form
        self.app_title.clear()
        self.app_applicant.clear()
        for slot in self.file_slots.values():
            slot["path"].clear()

    # ── List Section ────────────────────────────────────

    def _build_list_section(self):
        g = QGroupBox("我的申请列表")
        layout = QVBoxLayout(g)

        bar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.search_input.setPlaceholderText("搜索（专利名/申请人）")
        self.search_btn = QPushButton("🔍 搜索")
        self.refresh_btn = QPushButton("🔄 刷新")
        bar.addWidget(self.search_input, 1)
        bar.addWidget(self.search_btn)
        bar.addWidget(self.refresh_btn)
        layout.addLayout(bar)

        self.app_table = QTableWidget(0, 5)
        self.app_table.setHorizontalHeaderLabels(
            ["ID", "专利名称", "申请人", "已上传文件", "创建时间"]
        )
        self.app_table.horizontalHeader().setStretchLastSection(True)
        self.app_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.app_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.app_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.app_table.setAlternatingRowColors(True)
        layout.addWidget(self.app_table)

        bar2 = QHBoxLayout()
        bar2.addWidget(QLabel("输入 ID 删除:"))
        self.delete_input = QLineEdit()
        self.delete_input.setPlaceholderText("粘贴要删除的 ID")
        self.delete_btn = QPushButton("🗑️ 删除")
        bar2.addWidget(self.delete_input, 1)
        bar2.addWidget(self.delete_btn)
        self.list_msg = QLineEdit()
        self.list_msg.setReadOnly(True)
        bar2.addWidget(self.list_msg, 1)
        layout.addLayout(bar2)

        self._content_layout.addWidget(g)

        self.search_btn.clicked.connect(self._search)
        self.refresh_btn.clicked.connect(self._refresh_table)
        self.delete_btn.clicked.connect(self._delete_application)

    def _refresh_table(self):
        apps = app_manager.list_by_user(self.user_id)
        self._populate_table(apps)

    def _search(self):
        keyword = self.search_input.text().strip()
        if keyword:
            apps = app_manager.search(self.user_id, keyword)
        else:
            apps = app_manager.list_by_user(self.user_id)
        self._populate_table(apps)

    def _populate_table(self, apps: list[dict]):
        self.app_table.setRowCount(len(apps))
        for r, app in enumerate(apps):
            self.app_table.setItem(r, 0, QTableWidgetItem(app["app_id"]))
            self.app_table.setItem(r, 1, QTableWidgetItem(app.get("patent_title", "-")))
            self.app_table.setItem(r, 2, QTableWidgetItem(app.get("applicant_name", "-")))
            fs = app.get("file_set")
            file_summary = fs.display_summary() if fs else "-"
            self.app_table.setItem(r, 3, QTableWidgetItem(file_summary))
            self.app_table.setItem(r, 4, QTableWidgetItem(app.get("created_at", "")))

    def _delete_application(self):
        app_id = self.delete_input.text().strip()
        if not app_id:
            QMessageBox.warning(self, "提示", "请输入要删除的申请 ID")
            return
        reply = QMessageBox.question(
            self, "确认删除", f"确定要删除申请 {app_id} 吗？\n此操作不可撤销！",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            app_manager.delete(app_id)
            self.list_msg.setText("✅ 已删除")
            self._refresh_table()
            self.delete_input.clear()
        except Exception as e:
            self.list_msg.setText(f"❌ {e}")

    # ── Public ──────────────────────────────────────────

    def refresh_all(self):
        self._refresh_table()
