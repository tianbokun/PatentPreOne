from __future__ import annotations

import html
import os

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QLineEdit, QGroupBox, QMessageBox, QTextBrowser,
    QCheckBox, QSpinBox, QTextEdit, QSplitter,
)

from qt.file_dialogs import get_open_file_name
from src.consistency.engine import run_consistency_check
from src.consistency.diffview import render_inline_html
from qt.workers.base_worker import SyncWorker

_FILE_FILTER = "文档文件 (*.doc *.docx *.txt *.pdf *.wps);;所有文件 (*)"
_LABELS = {"abstract": "摘要", "claims": "权利要求书", "description": "说明书"}


class ConsistencyTab(QWidget):
    """一致性检查：比对两份专利文档的 摘要/权利要求书/说明书 差异。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setSpacing(12)
        cl.setContentsMargins(12, 12, 12, 12)

        self._build_file_section(cl)
        self._build_text_section(cl)
        self._build_options(cl)
        self._build_result(cl)
        cl.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _build_file_section(self, cl):
        g = QGroupBox("文件选择（A 侧：预审系统导出，B 侧：专利系统复制）")
        layout = QVBoxLayout(g)
        for side, label in (("A", "预审系统导出"), ("B", "专利系统复制")):
            row = QHBoxLayout()
            row.addWidget(QLabel(f"{label}:"))
            edit = QLineEdit()
            edit.setReadOnly(True)
            edit.setPlaceholderText("选择 .doc / .docx / .txt / .pdf 文件...")
            btn = QPushButton("浏览...")
            setattr(self, f"_path_{side.lower()}", edit)
            btn.clicked.connect(
                lambda _, s=side: self._pick_file(s))
            row.addWidget(edit, 1)
            row.addWidget(btn)
            layout.addLayout(row)
        cl.addWidget(g)

    def _build_text_section(self, cl):
        g = QGroupBox("B 侧文本粘贴（可选，填入后优先于文件）")
        layout = QVBoxLayout(g)
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(6)
        self._b_text_edits = {}
        for key, label in _LABELS.items():
            w = QWidget()
            wl = QVBoxLayout(w)
            wl.setContentsMargins(4, 4, 4, 4)
            wl.addWidget(QLabel(label))
            edit = QTextEdit()
            edit.setPlaceholderText(f"粘贴{label}...")
            edit.setMinimumHeight(180)
            wl.addWidget(edit)
            self._b_text_edits[key] = edit
            splitter.addWidget(w)
        splitter.setSizes([300, 300, 300])
        layout.addWidget(splitter)
        cl.addWidget(g)

    def _build_options(self, cl):
        g = QGroupBox("比对选项")
        layout = QHBoxLayout(g)
        self._cb_punct = QCheckBox("忽略标点差异")
        self._cb_punct.setChecked(True)
        self._cb_paranum = QCheckBox("忽略段落编号差异")
        self._cb_paranum.setChecked(True)
        layout.addWidget(self._cb_punct)
        layout.addWidget(self._cb_paranum)
        layout.addWidget(QLabel("上下文±"))
        self._sp_ctx = QSpinBox()
        self._sp_ctx.setRange(0, 10)
        self._sp_ctx.setValue(3)
        self._sp_ctx.setToolTip("每个差异点周围显示的未变更段落数")
        layout.addWidget(self._sp_ctx)
        layout.addWidget(QLabel("段"))
        self._cb_simple = QCheckBox("简化视图")
        self._cb_simple.setToolTip("勾选后按旧版整块红/绿显示差异片段")
        layout.addWidget(self._cb_simple)
        self._run_btn = QPushButton("▶ 开始比对")
        self._run_btn.setMinimumWidth(140)
        self._status = QLabel("等待开始...")
        self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self._run_btn)
        layout.addWidget(self._status, 1)
        cl.addWidget(g)
        self._run_btn.clicked.connect(self._start)

    def _build_result(self, cl):
        g = QGroupBox("比对结果")
        layout = QVBoxLayout(g)
        self._result = QTextBrowser()
        self._result.setMinimumHeight(320)
        layout.addWidget(self._result)
        cl.addWidget(g)

    def _pick_file(self, side):
        path = get_open_file_name(
            self, f"选择{side}侧文件", filter_str=_FILE_FILTER)
        if path:
            getattr(self, f"_path_{side.lower()}").setText(path)

    def _start(self):
        path_a = self._path_a.text().strip()
        path_b = self._path_b.text().strip()
        b_texts = {}
        for key, edit in self._b_text_edits.items():
            txt = edit.toPlainText().strip()
            if txt:
                b_texts[key] = txt
        if not path_a:
            QMessageBox.warning(self, "提示", "请先选择 A 侧文件")
            return
        if not os.path.isfile(path_a):
            QMessageBox.warning(self, "提示", f"A 侧文件不存在：{path_a}")
            return
        if not b_texts and not path_b:
            QMessageBox.warning(self, "提示", "请选择 B 侧文件或粘贴 B 侧文本")
            return
        if not b_texts and not os.path.isfile(path_b):
            QMessageBox.warning(self, "提示", f"B 侧文件不存在：{path_b}")
            return
        self._run_btn.setEnabled(False)
        self._status.setText("⏳ 比对中...")
        self._result.clear()
        self._worker = SyncWorker(
            run_consistency_check, path_a, path_b or None,
            b_texts or None,
            self._cb_punct.isChecked(), self._cb_paranum.isChecked())
        self._worker.result_ready.connect(self._on_result)
        self._worker.error_occurred.connect(self._on_error)
        self._worker.start()

    def _on_result(self, report):
        self._result.setHtml(self._render(report))
        self._run_btn.setEnabled(True)
        if report.all_same:
            self._status.setText("✅ 三个章节完全一致")
        else:
            self._status.setText(f"完成，共 {report.total_diffs} 处差异")

    def _on_error(self, message):
        self._run_btn.setEnabled(True)
        self._status.setText("❌ 比对失败")
        self._result.setPlainText(f"比对失败：{message}")

    @staticmethod
    def _esc(text):
        return html.escape(text).replace("\n", "<br>")

    def _render(self, report):
        if self._cb_simple.isChecked():
            return self._render_simple(report)
        return render_inline_html(report, context=self._sp_ctx.value())

    def _render_simple(self, report):
        parts = ["<h3>一致性检查结果</h3>"]
        if report.all_same:
            parts.append('<p><b style="color:#1a7f37">✔ 三个章节完全一致</b></p>')
        else:
            parts.append(f'<p>共 <b>{report.total_diffs}</b> 处差异</p>')
        if report.warnings:
            for w in report.warnings:
                parts.append(f'<p style="color:#b25000">⚠ {self._esc(w)}</p>')
        if report.total_diffs:
            parts.append(
                '<p style="color:#666">红色 = A 侧原文，绿色 = B 侧对比文件。</p>')
            for name in ("abstract", "claims", "description"):
                sd = report.sections.get(name)
                if not sd:
                    continue
                parts.append(f'<h4>【{_LABELS[name]}】</h4>')
                for blk in sd.blocks:
                    anchor = blk.a_anchor or blk.b_anchor or ""
                    a_txt = self._esc(blk.a_text) or "（无）"
                    b_txt = self._esc(blk.b_text) or "（无）"
                    parts.append(
                        f'<p><b>{self._esc(anchor)}</b></p>'
                        f'<p><span style="background:#fdd">'
                        f'A: {a_txt}</span></p>'
                        f'<p><span style="background:#dfd">'
                        f'B: {b_txt}</span></p>')
        parts.append('<p style="color:#999">·</p>')
        return "\n".join(parts)

    def refresh_all(self):
        pass
