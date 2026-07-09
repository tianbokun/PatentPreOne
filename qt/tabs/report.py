from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QLineEdit, QTextEdit, QGroupBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox,
    QSplitter,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from app.settings import DB_PATH, storage
from app.application.report_service import load_history, view_task, delete_task
from src.storage.user_manager import UserManager


class ReportTab(QWidget):
    """Tab 5: 审查报告 - view, delete, and retry examination tasks."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.user_id = self._get_default_user_id()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setSpacing(12)
        cl.setContentsMargins(12, 12, 12, 12)

        self._build_history_section(cl)
        self._build_view_section(cl)
        cl.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _get_default_user_id(self) -> str:
        um = UserManager(DB_PATH)
        return um.get_or_create_default_user()["user_id"]

    # ── History Section ──────────────────────────────────

    def _build_history_section(self, cl):
        g = QGroupBox("历史审查记录")
        layout = QVBoxLayout(g)

        bar = QHBoxLayout()
        self.refresh_btn = QPushButton("🔄 刷新列表")
        self.delete_input = QLineEdit()
        self.delete_input.setPlaceholderText("输入任务 ID 删除")
        self.delete_btn = QPushButton("🗑️ 删除")
        bar.addWidget(self.refresh_btn)
        bar.addStretch()
        bar.addWidget(QLabel("删除:"))
        bar.addWidget(self.delete_input, 1)
        bar.addWidget(self.delete_btn)
        layout.addLayout(bar)

        self.history_table = QTableWidget(0, 9)
        self.history_table.setHorizontalHeaderLabels(
            ["任务ID", "专利名称", "模型", "创建时间", "完成时间", "状态", "结果摘要", "操作", "对比文件"]
        )
        self.history_table.horizontalHeader().setStretchLastSection(True)
        self.history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.history_table.setAlternatingRowColors(True)
        layout.addWidget(self.history_table)

        self.history_msg = QLineEdit()
        self.history_msg.setReadOnly(True)
        layout.addWidget(self.history_msg)

        cl.addWidget(g)

        self.refresh_btn.clicked.connect(self._refresh)
        self.delete_btn.clicked.connect(self._delete)

    def _refresh(self):
        rows = load_history(self.user_id)
        self.history_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self.history_table.setItem(r, c, QTableWidgetItem(str(val)))
        self.history_table.setColumnHidden(7, True)
        self.history_msg.clear()

    def _delete(self):
        task_id = self.delete_input.text().strip()
        if not task_id:
            QMessageBox.warning(self, "提示", "请输入任务 ID")
            return
        reply = QMessageBox.question(
            self, "确认删除", f"确定要删除任务 {task_id} 吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        rows, msg = delete_task(self.user_id, task_id)
        self.history_msg.setText(msg)
        self._populate_table(rows)
        self.delete_input.clear()

    def _populate_table(self, rows: list[list]):
        self.history_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self.history_table.setItem(r, c, QTableWidgetItem(str(val)))
        self.history_table.setColumnHidden(7, True)

    # ── View Report Section ──────────────────────────────

    def _build_view_section(self, cl):
        g = QGroupBox("查看报告")
        layout = QVBoxLayout(g)

        bar = QHBoxLayout()
        self.view_input = QLineEdit()
        self.view_input.setPlaceholderText("输入任务 ID 查看")
        self.view_btn = QPushButton("🔍 查看报告")
        bar.addWidget(self.view_input, 1)
        bar.addWidget(self.view_btn)
        layout.addLayout(bar)

        self.report_display = QTextEdit()
        self.report_display.setReadOnly(True)
        self.report_display.setMinimumHeight(400)
        self.report_display.setPlaceholderText("报告将在此显示...")
        layout.addWidget(self.report_display)

        cl.addWidget(g)

        self.view_btn.clicked.connect(self._view)
        # Double-click a row to view
        self.history_table.cellDoubleClicked.connect(self._on_row_double_click)

    def _view(self):
        task_id = self.view_input.text().strip()
        if not task_id:
            QMessageBox.warning(self, "提示", "请输入任务 ID")
            return
        html, status = view_task(task_id)
        self.report_display.setHtml(html)
        self.history_msg.setText(f"状态: {status}")

    def _on_row_double_click(self, row, col):
        item = self.history_table.item(row, 0)
        if item:
            task_id = item.text()
            self.view_input.setText(task_id)
            self._view()

    # ── Public ──────────────────────────────────────────

    def refresh_all(self):
        self._refresh()
