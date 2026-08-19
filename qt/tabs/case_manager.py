from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTableView,
    QPushButton, QLineEdit, QComboBox, QFormLayout, QLabel,
    QHeaderView, QMessageBox, QAbstractItemView, QStyle,
    QDialog,
)
from PyQt5.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PyQt5.QtGui import QFont

from src.case_manager.models import FILE_TYPES, MULTI_FILE_TYPES, REQUIRED_TYPES
from src.case_manager.db import CaseRepo, DEFAULT_TEMPLATE_ITEMS
from qt.file_dialogs import get_existing_directory
from qt.widgets.preview_panel import PreviewPanel
from qt.widgets.file_row import FileRow
from qt.widgets.multi_file_row import MultiFileRow


PinRole = Qt.UserRole + 1


class CaseTableModel(QAbstractTableModel):
    COLUMNS = ["案件名称", "状态", "创建时间", "更新时间"]
    COL_KEYS = ["case_name", "status", "created_at", "updated_at"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cases = []

    def _display_name(self, case):
        name = case.case_name or ""
        if case.is_pinned:
            name = "📌 " + name
        return name

    def rowCount(self, parent=QModelIndex()):
        return len(self.cases)

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.cases):
            return None
        case = self.cases[index.row()]
        col = index.column()
        key = self.COL_KEYS[col]
        if role == Qt.DisplayRole:
            if col == 0:
                return self._display_name(case)
            return getattr(case, key, "")
        if role == Qt.UserRole:
            return case.id
        if role == PinRole:
            return case.is_pinned
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.COLUMNS[section]
        return None

    def sort(self, column, order=Qt.AscendingOrder):
        self.layoutAboutToBeChanged.emit()
        key = self.COL_KEYS[column]
        reverse = order == Qt.DescendingOrder
        self.cases.sort(key=lambda c: (getattr(c, key) or ""), reverse=reverse)
        self.layoutChanged.emit()

    def refresh(self, cases):
        self.beginResetModel()
        self.cases = cases
        self.endResetModel()

    def get_case(self, row: int):
        if 0 <= row < len(self.cases):
            return self.cases[row]
        return None


class PinAwareSortProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._sort_order = Qt.AscendingOrder

    def sort(self, column, order=Qt.AscendingOrder):
        self._sort_order = order
        super().sort(column, order)

    def lessThan(self, left, right):
        left_pinned = left.data(PinRole)
        right_pinned = right.data(PinRole)
        if left_pinned != right_pinned:
            if self._sort_order == Qt.AscendingOrder:
                return left_pinned and not right_pinned
            return right_pinned and not left_pinned
        return super().lessThan(left, right)


class NewCaseDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新建案件")
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.setModal(True)
        self.resize(400, 130)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("请输入案件名称:"))

        self.name_edit = QLineEdit()
        self.name_edit.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.name_edit.setPlaceholderText("输入案件名称（支持中文）")
        layout.addWidget(self.name_edit)

        btn_layout = QHBoxLayout()
        self.ok_btn = QPushButton("确定")
        self.cancel_btn = QPushButton("取消")
        btn_layout.addStretch()
        btn_layout.addWidget(self.ok_btn)
        btn_layout.addWidget(self.cancel_btn)
        layout.addLayout(btn_layout)

        self.ok_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        self.name_edit.returnPressed.connect(self.accept)

    def case_name(self) -> str:
        return self.name_edit.text().strip()


class CaseManagerTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.repo = CaseRepo()
        self.current_case_id = None
        self._updating_form = False
        self._show_closed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        self._build_toolbar(layout)
        self._build_content(layout)
        self._connect_signals()
        self._refresh()

    # ── Toolbar ──────────────────────────────────────────

    def _build_toolbar(self, parent_layout):
        bar = QHBoxLayout()
        self.history_btn = QPushButton("📂 已结案")
        bar.addWidget(self.history_btn)
        bar.addStretch()
        self.new_btn = QPushButton("新建案件")
        self.pin_btn = QPushButton("置顶")
        self.pin_btn.setEnabled(False)
        self.complete_btn = QPushButton("✅ 结案")
        self.complete_btn.setEnabled(False)
        self.refresh_btn = QPushButton("刷新")
        refresh_icon = self.style().standardIcon(QStyle.SP_BrowserReload)
        self.refresh_btn.setIcon(refresh_icon)
        self.delete_btn = QPushButton("删除案件")
        delete_icon = self.style().standardIcon(QStyle.SP_TrashIcon)
        self.delete_btn.setIcon(delete_icon)
        self.delete_btn.setEnabled(False)
        bar.addWidget(self.new_btn)
        bar.addWidget(self.pin_btn)
        bar.addWidget(self.complete_btn)
        bar.addWidget(self.delete_btn)
        bar.addWidget(self.refresh_btn)
        parent_layout.addLayout(bar)

    # ── Content area ─────────────────────────────────────

    def _build_content(self, parent_layout):
        splitter = QSplitter(Qt.Vertical)
        splitter.setHandleWidth(8)

        # Top: table
        table_container = QWidget()
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)

        self.case_model = CaseTableModel()
        self.sort_proxy = PinAwareSortProxy()
        self.sort_proxy.setSourceModel(self.case_model)
        self.sort_proxy.setSortRole(Qt.DisplayRole)

        self.case_table = QTableView()
        self.case_table.setMinimumHeight(120)
        self.case_table.setModel(self.sort_proxy)
        self.case_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.case_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.case_table.setSortingEnabled(True)
        self.case_table.horizontalHeader().setStretchLastSection(True)
        self.case_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.case_table.verticalHeader().hide()
        self.case_table.setAlternatingRowColors(True)
        table_layout.addWidget(self.case_table)
        splitter.addWidget(table_container)

        # Bottom: left/right split
        bottom = QSplitter(Qt.Horizontal)
        bottom.setMinimumHeight(260)

        # ── Left panel: form + file rows ──
        self.left_panel = QWidget()
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(8, 8, 8, 8)

        self._build_form(left_layout)
        self._build_file_rows(left_layout)
        left_layout.addStretch()
        bottom.addWidget(self.left_panel)

        # ── Right panel: preview ──
        self.preview_panel = PreviewPanel()
        bottom.addWidget(self.preview_panel)

        bottom.setSizes([500, 400])
        splitter.addWidget(bottom)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([220, 480])
        parent_layout.addWidget(splitter, 1)

    def _build_form(self, parent_layout):
        title = QLabel("案件详情")
        title.setFont(QFont("", 11, QFont.Bold))
        parent_layout.addWidget(title)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.name_edit.setPlaceholderText("输入案件名称")
        self.status_combo = QComboBox()
        self.status_combo.addItems(["进行中", "已完成", "已驳回", "已授权"])
        self.save_btn = QPushButton("保存修改")
        self.save_btn.setEnabled(False)
        form.addRow("案件名称:", self.name_edit)
        form.addRow("状态:", self.status_combo)
        form.addRow("", self.save_btn)
        parent_layout.addLayout(form)

    def _build_file_rows(self, parent_layout):
        self._file_rows_container = QWidget()
        self._file_rows_layout = QVBoxLayout(self._file_rows_container)
        self._file_rows_layout.setContentsMargins(0, 0, 0, 0)
        self.file_rows = {}
        self._file_type_display = {}
        self._rebuild_file_rows_from_template()
        parent_layout.addWidget(self._file_rows_container)

        parent_layout.addWidget(QLabel(""))
        self.export_btn = QPushButton("📦 导出案件文件")
        self.export_btn.clicked.connect(self._export_case)
        self.export_btn.setEnabled(False)
        self.export_status = QLabel("")
        self.export_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        parent_layout.addWidget(self.export_btn)
        parent_layout.addWidget(self.export_status)

    def _rebuild_file_rows_from_template(self):
        layout = self._file_rows_layout
        for i in reversed(range(layout.count())):
            item = layout.takeAt(i)
            if item.widget():
                item.widget().deleteLater()
        self.file_rows.clear()
        self._file_type_display.clear()

        tmpl = self.repo.get_default_template()
        items = tmpl["items"] if tmpl else DEFAULT_TEMPLATE_ITEMS
        visible_items = [i for i in items if i.get("visible", True)]

        layout.addWidget(QLabel("文件清单:"))
        for item in visible_items:
            ft = item["file_type"]
            label = item.get("display", ft)
            required = item.get("required", ft in REQUIRED_TYPES)
            multi = item.get("multi", ft in MULTI_FILE_TYPES)
            self._file_type_display[ft] = label
            extensions = item.get("extensions", "")
            if multi:
                row = MultiFileRow(ft, label, extensions=extensions)
                row.files_changed.connect(self._on_multi_file_changed)
                row.list_requested.connect(self._show_multi_preview)
            else:
                row = FileRow(ft, label, required=required,
                              extensions=extensions)
                row.file_selected.connect(self._on_file_selected)
                row.file_removed.connect(self._on_file_removed)
                row.preview_requested.connect(self._on_preview)
            self.file_rows[ft] = row
            layout.addWidget(row)

    def _ensure_file_rows(self):
        tmpl = self.repo.get_default_template()
        items = tmpl["items"] if tmpl else DEFAULT_TEMPLATE_ITEMS
        desired = {i["file_type"] for i in items if i.get("visible", True)}
        current = set(self.file_rows.keys())
        if desired != current:
            self._rebuild_file_rows_from_template()

    def _show_multi_preview(self, file_type: str):
        if not self.current_case_id:
            return
        label = self._file_type_display.get(file_type, file_type)
        files = self.repo.get_files(self.current_case_id, file_type)
        self.preview_panel.show_file_list(label, files)

    # ── Signal connections ───────────────────────────────

    def _connect_signals(self):
        self.new_btn.clicked.connect(self._new_case)
        self.pin_btn.clicked.connect(self._toggle_pin)
        self.refresh_btn.clicked.connect(self._refresh)
        self.delete_btn.clicked.connect(self._delete_case)
        self.save_btn.clicked.connect(self._save_case)
        self.complete_btn.clicked.connect(self._on_complete_btn)
        self.history_btn.clicked.connect(self._toggle_history)
        self.case_table.selectionModel().selectionChanged.connect(
            self._on_selection_changed
        )

    # ── Data operations ──────────────────────────────────

    def _refresh(self):
        cases = self.repo.list_cases(
            sort_by="updated_at", sort_dir="DESC",
            is_closed=self._show_closed,
        )
        self.case_model.refresh(cases)
        if not cases:
            self._clear_form()
        elif self.current_case_id:
            self._select_case_by_id(self.current_case_id)

    def _new_case(self):
        dlg = NewCaseDialog(self)
        if dlg.exec_() != QDialog.Accepted:
            return
        name = dlg.case_name()
        if not name:
            return
        case = self.repo.create_case(name)
        self._refresh()
        self._select_case_by_id(case.id)

    def _delete_case(self):
        if not self.current_case_id:
            return
        reply = QMessageBox.question(
            self, "确认删除", "确定要删除当前案件吗？\n此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self.repo.delete_case(self.current_case_id)
        self.current_case_id = None
        self._refresh()

    def _save_case(self):
        if not self.current_case_id:
            return
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "案件名称不能为空")
            return
        self.repo.update_case(
            self.current_case_id,
            case_name=name,
            status=self.status_combo.currentText(),
        )
        self._refresh()

    def _toggle_pin(self):
        if not self.current_case_id:
            return
        case = self.repo.get_case(self.current_case_id)
        if not case:
            return
        new_pinned = not case.is_pinned
        self.repo.set_pinned(self.current_case_id, new_pinned)
        self._refresh()

    def _on_complete_btn(self):
        if self._show_closed:
            self._restore_case()
        else:
            self._close_case()

    def _close_case(self):
        if not self.current_case_id:
            return
        self.repo.set_closed(self.current_case_id, True)
        self.current_case_id = None
        self._refresh()

    def _restore_case(self):
        if not self.current_case_id:
            return
        self.repo.set_closed(self.current_case_id, False)
        self.current_case_id = None
        self._refresh()

    def _toggle_history(self):
        self._show_closed = not self._show_closed
        self.history_btn.setText("📂 进行中" if self._show_closed else "📂 已结案")
        self.current_case_id = None
        self._refresh()
        self._clear_form()

    def _on_selection_changed(self, selected, _deselected):
        if self._updating_form:
            return
        indexes = selected.indexes()
        if not indexes:
            self._clear_form()
            return
        proxy_index = indexes[0]
        source_index = self.sort_proxy.mapToSource(proxy_index)
        case = self.case_model.get_case(source_index.row())
        if case:
            self._load_case(case)

    def _select_case_by_id(self, case_id: str):
        for row, case in enumerate(self.case_model.cases):
            if case.id == case_id:
                src_index = self.case_model.index(row, 0)
                proxy_index = self.sort_proxy.mapFromSource(src_index)
                self._updating_form = True
                self.case_table.selectRow(proxy_index.row())
                self._updating_form = False
                self._load_case(case)
                return

    # ── Form population ──────────────────────────────────

    def _load_case(self, case):
        self.current_case_id = case.id
        self._ensure_file_rows()
        self._updating_form = True
        self.name_edit.setText(case.case_name)
        idx = self.status_combo.findText(case.status)
        if idx >= 0:
            self.status_combo.setCurrentIndex(idx)
        self.save_btn.setEnabled(True)
        self.delete_btn.setEnabled(True)
        self.pin_btn.setEnabled(True)
        self.pin_btn.setText("取消置顶" if case.is_pinned else "置顶")
        self.export_btn.setEnabled(True)
        self.complete_btn.setEnabled(True)
        if self._show_closed:
            self.complete_btn.setText("↩ 恢复")
        else:
            self.complete_btn.setText("✅ 结案")
        for ft, row in self.file_rows.items():
            if isinstance(row, MultiFileRow):
                row.set_files(case.get_files(ft))
            else:
                cf = case.get_file(ft)
                row.set_path(cf.file_path if cf else "")
        self._updating_form = False
        self.preview_panel.clear()

    def _clear_form(self):
        self.current_case_id = None
        self._ensure_file_rows()
        self._updating_form = True
        self.name_edit.clear()
        self.status_combo.setCurrentIndex(0)
        self.save_btn.setEnabled(False)
        self.delete_btn.setEnabled(False)
        self.pin_btn.setEnabled(False)
        self.pin_btn.setText("置顶")
        self.complete_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.export_status.setText("")
        for ft, row in self.file_rows.items():
            if isinstance(row, MultiFileRow):
                row.set_files([])
            else:
                row.set_path("")
        self._updating_form = False
        self.preview_panel.clear()

    def _on_file_selected(self, file_type: str, file_path: str):
        if not self.current_case_id:
            return
        label = self._file_type_display.get(file_type, "")
        self.repo.set_file_path(self.current_case_id, file_type, file_path, display_label=label)
        self._refresh()

    def _on_file_removed(self, file_type: str):
        if not self.current_case_id:
            return
        self.repo.remove_file(self.current_case_id, file_type)
        self._refresh()

    def _on_multi_file_changed(self, file_type: str):
        if not self.current_case_id:
            return
        row = self.file_rows.get(file_type)
        if not row or not isinstance(row, MultiFileRow):
            return
        label = self._file_type_display.get(file_type, "")
        self.repo.remove_file(self.current_case_id, file_type)
        for path in row.get_selected_paths():
            self.repo.add_file(self.current_case_id, file_type, path, display_label=label)
        self._refresh()
        self._show_multi_preview(file_type)

    def _on_preview(self, file_path: str):
        self.preview_panel.preview(file_path)

    def _export_case(self):
        if not self.current_case_id:
            return
        dest = get_existing_directory(self, "选择导出目录")
        if not dest:
            self.export_status.setText("⚠️ 未选择导出目录")
            return
        try:
            copied, skipped = self.repo.copy_case_files(self.current_case_id, dest)
        except Exception as e:
            self.export_status.setText(f"❌ 导出失败: {e}")
            return
        n = copied + skipped
        parts = [f"已导出 {copied}/{n} 个文件"]
        if skipped:
            parts.append(f"({skipped} 个跳过)")
        parts.append(f"到 {dest}")
        self.export_status.setText("✅ " + " ".join(parts))
