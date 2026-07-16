from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QPushButton, QLineEdit, QComboBox, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QCheckBox, QGroupBox,
    QMessageBox, QSizePolicy,
)
from PyQt5.QtCore import Qt

from src.case_manager.db import CaseRepo


HELP_TEXT = """
<h1>使用说明</h1>

<h3>工作流程</h3>
<ol>
<li><b>注册/登录</b> - 创建账号后使用系统</li>
<li><b>API 管理</b> - 配置 LLM API（支持 DeepSeek/GPT/Qwen 等任何 OpenAI 兼容接口）</li>
<li><b>申请管理</b> - (可选) 创建专利申请记录，上传文件</li>
<li><b>专利审查</b> - 从申请库选择或手动上传专利文件，开始审查</li>
<li><b>查看报告</b> - 历史审查记录可随时查看</li>
</ol>

<h3>审查顺序</h3>
<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;width:100%;">
<tr style="background:#f0f0f0;"><th>序号</th><th>审查项</th><th>法条</th></tr>
<tr><td>1</td><td>保护客体</td><td>专利法第2/5/25条</td></tr>
<tr><td>2</td><td>实用性</td><td>专利法第22条第4款</td></tr>
<tr><td>3</td><td>充分公开</td><td>专利法第26条第3款</td></tr>
<tr><td>4</td><td>清楚/支持</td><td>专利法第26条第4款</td></tr>
<tr><td>5</td><td>新颖性</td><td>专利法第22条第2款</td></tr>
<tr><td>6</td><td>创造性</td><td>专利法第22条第3款</td></tr>
</table>

<h3>对比文件标注</h3>
<ul>
<li><b>用于新颖性</b>：采用单独对比原则，一份对比文件与权利要求逐一比较</li>
<li><b>用于创造性</b>：采用三步法，可多份文件组合对比</li>
</ul>

<h3>注意事项</h3>
<ul>
<li>若新颖性不通过，创造性将被跳过（符合审查实践）</li>
<li>审查指南知识库基于《专利审查指南（2023）》全文构建</li>
</ul>
"""

TEMPLATE_ITEM_HEADERS = ["显示名", "类型标识", "扩展名", "必填", "多文件", "显示"]


class HelpTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.repo = CaseRepo()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Horizontal)

        # -- Sidebar --
        self.sidebar = QWidget()
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(4, 4, 4, 4)
        self.nav_btn_help = QPushButton("📖 使用说明")
        self.nav_btn_help.setCheckable(True)
        self.nav_btn_help.setChecked(True)
        self.nav_btn_template = QPushButton("📋 文件清单模板")
        self.nav_btn_template.setCheckable(True)
        side_layout.addWidget(self.nav_btn_help)
        side_layout.addWidget(self.nav_btn_template)
        side_layout.addStretch()
        splitter.addWidget(self.sidebar)

        # -- Content stack --
        self.stack = QWidget()
        stack_layout = QVBoxLayout(self.stack)
        stack_layout.setContentsMargins(8, 8, 8, 8)

        # Page 1: Help text
        self.help_page = QWidget()
        hp_layout = QVBoxLayout(self.help_page)
        from PyQt5.QtWidgets import QTextEdit
        self.help_text = QTextEdit()
        self.help_text.setReadOnly(True)
        self.help_text.setHtml(HELP_TEXT)
        self.help_text.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        hp_layout.addWidget(self.help_text)

        # Page 2: Template management
        self.template_page = self._build_template_page()

        stack_layout.addWidget(self.help_page)
        stack_layout.addWidget(self.template_page)
        self.template_page.hide()

        splitter.addWidget(self.stack)
        splitter.setSizes([180, 700])
        layout.addWidget(splitter)

        # -- Signal connections --
        self.nav_btn_help.clicked.connect(lambda: self._show_page(0))
        self.nav_btn_template.clicked.connect(lambda: self._show_page(1))

    def _show_page(self, idx):
        self.nav_btn_help.setChecked(idx == 0)
        self.nav_btn_template.setChecked(idx == 1)
        self.help_page.setVisible(idx == 0)
        self.template_page.setVisible(idx == 1)
        if idx == 1:
            self._refresh_template_list()

    # ── Template management page ──────────────────────────

    def _build_template_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("当前模板:"))
        self.tmpl_combo = QComboBox()
        self.tmpl_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.tmpl_combo.currentIndexChanged.connect(self._on_template_selected)
        top_row.addWidget(self.tmpl_combo, 1)
        self.tmpl_new_btn = QPushButton("新建")
        self.tmpl_default_btn = QPushButton("设为默认")
        top_row.addWidget(self.tmpl_new_btn)
        top_row.addWidget(self.tmpl_default_btn)
        layout.addLayout(top_row)

        form_row = QHBoxLayout()
        form_row.addWidget(QLabel("模板名称:"))
        self.tmpl_name_edit = QLineEdit()
        self.tmpl_name_edit.setPlaceholderText("输入模板名称")
        form_row.addWidget(self.tmpl_name_edit, 1)
        layout.addLayout(form_row)

        layout.addWidget(QLabel("模板项（清单类型）:"))
        self.tmpl_table = QTableWidget(0, 6)
        self.tmpl_table.setHorizontalHeaderLabels(TEMPLATE_ITEM_HEADERS)
        self.tmpl_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tmpl_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tmpl_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tmpl_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tmpl_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tmpl_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.tmpl_table.setSelectionBehavior(QHeaderView.SelectRows)
        self.tmpl_table.setMaximumHeight(300)
        layout.addWidget(self.tmpl_table)

        add_group = QGroupBox("添加清单项")
        add_layout = QHBoxLayout(add_group)
        self.add_display_edit = QLineEdit()
        self.add_display_edit.setPlaceholderText("显示名（如 检索得到的对比文件）")
        self.add_type_edit = QLineEdit()
        self.add_type_edit.setPlaceholderText("类型标识（如 comparison_files）")
        self.add_ext_edit = QLineEdit()
        self.add_ext_edit.setPlaceholderText("扩展名（如 .pdf,.doc）")
        self.add_required_cb = QCheckBox("必填")
        self.add_multi_cb = QCheckBox("多文件")
        self.add_item_btn = QPushButton("添加")
        add_layout.addWidget(self.add_display_edit, 2)
        add_layout.addWidget(self.add_type_edit, 1)
        add_layout.addWidget(self.add_ext_edit, 1)
        add_layout.addWidget(self.add_required_cb)
        add_layout.addWidget(self.add_multi_cb)
        add_layout.addWidget(self.add_item_btn)
        layout.addWidget(add_group)

        btn_row = QHBoxLayout()
        self.tmpl_save_btn = QPushButton("保存模板")
        self.tmpl_save_btn.clicked.connect(self._save_template)
        btn_row.addStretch()
        btn_row.addWidget(self.tmpl_save_btn)
        layout.addLayout(btn_row)
        layout.addStretch()

        self.tmpl_new_btn.clicked.connect(self._new_template)
        self.tmpl_default_btn.clicked.connect(self._set_default_template)
        self.add_item_btn.clicked.connect(self._add_template_item)

        return page

    def _refresh_template_list(self):
        self.tmpl_combo.blockSignals(True)
        self.tmpl_combo.clear()
        templates = self.repo.list_templates()
        for t in templates:
            label = t["name"]
            if t["is_default"]:
                label += " (默认)"
            self.tmpl_combo.addItem(label, t["id"])
        self.tmpl_combo.blockSignals(False)
        if templates:
            self._on_template_selected(0)

    def _on_template_selected(self, idx):
        if idx < 0:
            return
        tid = self.tmpl_combo.itemData(idx)
        if not tid:
            return
        tmpl = self.repo.get_template(tid)
        if not tmpl:
            return
        self.tmpl_name_edit.setText(tmpl["name"])
        self.tmpl_name_edit.setProperty("template_id", tid)
        self.tmpl_table.setRowCount(0)
        for item in tmpl["items"]:
            self._append_item_row(item)

    def _append_item_row(self, item: dict):
        row = self.tmpl_table.rowCount()
        self.tmpl_table.insertRow(row)
        self.tmpl_table.setItem(row, 0, QTableWidgetItem(item.get("display", "")))
        self.tmpl_table.setItem(row, 1, QTableWidgetItem(item.get("file_type", "")))
        ext = item.get("extensions", "")
        if isinstance(ext, (list, tuple)):
            ext = ",".join(ext)
        self.tmpl_table.setItem(row, 2, QTableWidgetItem(ext))
        self.tmpl_table.setCellWidget(row, 3, self._make_check(item.get("required", False)))
        self.tmpl_table.setCellWidget(row, 4, self._make_check(item.get("multi", False)))
        self.tmpl_table.setCellWidget(row, 5, self._make_visible_check(item.get("visible", True)))

    def _make_check(self, checked: bool) -> QCheckBox:
        cb = QCheckBox()
        cb.setChecked(bool(checked))
        cb.setEnabled(False)
        return cb

    def _make_visible_check(self, visible: bool) -> QCheckBox:
        cb = QCheckBox()
        cb.setChecked(bool(visible))
        return cb

    def _add_template_item(self):
        display = self.add_display_edit.text().strip()
        if not display:
            QMessageBox.warning(self, "提示", "请填写显示名")
            return
        ft = self.add_type_edit.text().strip()
        if not ft:
            ft = self._auto_generate_file_type()
        ext = self.add_ext_edit.text().strip()
        required = self.add_required_cb.isChecked()
        multi = self.add_multi_cb.isChecked()
        item = {"display": display, "file_type": ft, "extensions": ext,
                "required": required, "multi": multi, "visible": True}
        self._append_item_row(item)
        self.add_display_edit.clear()
        self.add_type_edit.clear()
        self.add_ext_edit.clear()
        self.add_required_cb.setChecked(False)
        self.add_multi_cb.setChecked(False)

    def _auto_generate_file_type(self) -> str:
        existing = set()
        for row in range(self.tmpl_table.rowCount()):
            item = self.tmpl_table.item(row, 1)
            if item and item.text():
                existing.add(item.text())
        n = 1
        while f"custom_{n}" in existing:
            n += 1
        return f"custom_{n}"

    def _collect_items_from_table(self) -> list[dict]:
        items = []
        for row in range(self.tmpl_table.rowCount()):
            display = self.tmpl_table.item(row, 0).text() if self.tmpl_table.item(row, 0) else ""
            ft = self.tmpl_table.item(row, 1).text() if self.tmpl_table.item(row, 1) else ""
            ext = self.tmpl_table.item(row, 2).text() if self.tmpl_table.item(row, 2) else ""
            req_w = self.tmpl_table.cellWidget(row, 3)
            multi_w = self.tmpl_table.cellWidget(row, 4)
            vis_w = self.tmpl_table.cellWidget(row, 5)
            required = req_w.isChecked() if isinstance(req_w, QCheckBox) else False
            multi = multi_w.isChecked() if isinstance(multi_w, QCheckBox) else False
            visible = vis_w.isChecked() if isinstance(vis_w, QCheckBox) else True
            items.append({
                "display": display, "file_type": ft,
                "extensions": ext, "required": required, "multi": multi,
                "visible": visible,
            })
        return items

    def _new_template(self):
        self.tmpl_name_edit.clear()
        self.tmpl_name_edit.setProperty("template_id", None)
        self.tmpl_table.setRowCount(0)
        self.tmpl_combo.setCurrentIndex(-1)

    def _set_default_template(self):
        tid = self.tmpl_name_edit.property("template_id")
        if not tid:
            QMessageBox.warning(self, "提示", "请先选择一个模板")
            return
        self.repo.set_default_template(tid)
        self._refresh_template_list()

    def _save_template(self):
        name = self.tmpl_name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "请输入模板名称")
            return
        items = self._collect_items_from_table()
        if not items:
            QMessageBox.warning(self, "提示", "模板至少需要一个清单项")
            return
        tid = self.tmpl_name_edit.property("template_id")
        if tid:
            is_default = QMessageBox.question(
                self, "设为默认", "是否将此模板设为默认？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
            ) == QMessageBox.Yes
            self.repo.update_template(tid, name, items, set_default=is_default)
        else:
            is_default = QMessageBox.question(
                self, "设为默认", "是否将此模板设为默认？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
            ) == QMessageBox.Yes
            self.repo.save_template(name, items, set_default=is_default)
        self._refresh_template_list()
