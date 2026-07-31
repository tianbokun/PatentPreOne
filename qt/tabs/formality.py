from __future__ import annotations

import json
import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QTextEdit, QTextBrowser, QGroupBox, QMessageBox,
    QSlider, QSplitter, QTabWidget,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QTextCursor

from qt.file_dialogs import get_open_file_name

from src.formality.pdf_extractor import render_pdf_pages_html
from src.formality.report import format_summary
from qt.workers.base_worker import SyncWorker


def _build_card_html(issue: dict, index: int) -> str:
    sev = issue.get("severity", "warning")
    border_color = {"error": "#e74c3c", "warning": "#f39c12", "info": "#1a73e8"}.get(sev, "#999")
    icon = {"error": "🔴", "warning": "🟡", "info": "🔵"}.get(sev, "⚪")

    page_num = issue.get("page")
    orig = (issue.get("original", "") or "").replace("\n", " ")[:60]
    sugg = (issue.get("suggested", "") or "").replace("\n", " ")[:60]
    detail = issue.get("detail", "")
    issue_type = issue.get("issue_type", "")
    section = issue.get("section", "")
    confidence = issue.get("confidence", 1.0)

    page_str = ""
    if page_num and page_num > 0:
        page_str = f"第{page_num}页"

    title = f"{icon} {issue_type}"
    if confidence < 1.0:
        pct = f"{confidence*100:.0f}%"
        title += f" <span style='font-size:12px;color:#999;'>置信度 {pct}</span>"

    inner = (
        f"<div style='border:1px solid #e0e0e0;border-radius:6px;padding:10px;margin:8px 0;"
        f"border-left:4px solid {border_color};'>"
        f"<div style='font-weight:bold;font-size:14px;'>{title}</div>"
        f"<div style='margin-top:4px;font-size:12px;color:#666;'>"
        f"[{section}] {page_str}</div>"
    )
    if detail:
        inner += f"<div style='margin-top:4px;font-size:13px;color:#333;'>{detail}</div>"
    if orig:
        inner += (f"<div style='margin-top:4px;font-size:13px;padding:4px 8px;background:#f8f8f8;"
                  f"border-radius:4px;'>原文: {orig}</div>")
    if sugg:
        inner += f"<div style='margin-top:2px;font-size:13px;color:#2e7d32;'>建议: {sugg}</div>"
    inner += "</div>"
    return f"<a href='highlight:{index}' style='text-decoration:none;color:inherit;display:block;'>{inner}</a>"


class FormalityTab(QWidget):
    """Tab 8: 形式缺陷检查 + 校对."""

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

        self._build_upload(cl)
        self._build_results(cl)
        cl.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _build_upload(self, cl):
        g = QGroupBox("发明初审形式缺陷检查")
        layout = QVBoxLayout(g)

        row = QHBoxLayout()
        self.file_path = QLabel("未选择文件")
        self.file_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.file_path.setStyleSheet("color:#999;")
        self.browse_btn = QPushButton("选择 PDF 文件")
        self.check_btn = QPushButton("🔍 开始检查")
        self.check_btn.setEnabled(False)
        row.addWidget(self.file_path, 1)
        row.addWidget(self.browse_btn)
        row.addWidget(self.check_btn)
        layout.addLayout(row)

        self.status_label = QLabel("等待上传...")
        self.status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        cl.addWidget(g)

        self.browse_btn.clicked.connect(self._browse)
        self.check_btn.clicked.connect(self._check)

    def _build_results(self, cl):
        # PDF Preview + Results side by side
        splitter = QSplitter(Qt.Horizontal)

        # Left: PDF preview
        left = QWidget()
        ll = QVBoxLayout(left)

        self.pdf_viewer = QTextEdit()
        self.pdf_viewer.setReadOnly(True)
        self.pdf_viewer.setPlaceholderText("PDF 预览将在此显示...")
        ll.addWidget(QLabel("PDF 预览"))
        ll.addWidget(self.pdf_viewer)

        splitter.addWidget(left)

        # Right: tabs for results
        right = QWidget()
        rl = QVBoxLayout(right)

        self.summary_display = QTextEdit()
        self.summary_display.setReadOnly(True)
        self.summary_display.setMaximumHeight(120)
        rl.addWidget(QLabel("检查摘要"))
        rl.addWidget(self.summary_display)

        self.result_tabs = QTabWidget()
        self.tab_widgets = {}
        for cat_name in ["著录项目", "说明书", "权利要求书", "说明书附图", "其他"]:
            w = QTextEdit()
            w.setReadOnly(True)
            self.result_tabs.addTab(w, cat_name)
            self.tab_widgets[cat_name] = w
        rl.addWidget(self.result_tabs, 1)

        # Proofreading slider
        slider_row = QHBoxLayout()
        slider_row.addWidget(QLabel("置信度阈值:"))
        self.conf_slider = QSlider(Qt.Horizontal)
        self.conf_slider.setRange(0, 100)
        self.conf_slider.setValue(0)
        self.conf_slider.valueChanged.connect(self._filter_proofreading)
        slider_row.addWidget(self.conf_slider, 1)
        self.conf_label = QLabel("0.00")
        self.conf_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        slider_row.addWidget(self.conf_label)
        rl.addLayout(slider_row)

        self.proof_display = QTextBrowser()
        self.proof_display.setReadOnly(True)
        self.proof_display.setMaximumHeight(400)
        self.proof_display.setOpenLinks(False)
        self.proof_display.anchorClicked.connect(self._on_anchor_click)
        rl.addWidget(QLabel("问题列表 (点击卡片定位高亮)"))
        rl.addWidget(self.proof_display, 1)

        splitter.addWidget(right)
        splitter.setSizes([500, 500])

        cl.addWidget(splitter)

        self._state_json = "[]"
        self._pdf_path = None
        self._all_issues: list[dict] = []
        self._initial_pdf_html = ""

    def _browse(self):
        path = get_open_file_name(
            self, "选择专利申请 PDF", "", "PDF 文件 (*.pdf)"
        )
        if path:
            self.file_path.setText(path)
            self.file_path.setStyleSheet("")
            self.check_btn.setEnabled(True)

    def _check(self):
        path = self.file_path.text()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "提示", "请选择有效的 PDF 文件")
            return

        self.check_btn.setEnabled(False)
        self.status_label.setText("⏳ 检查中...")
        self._worker = SyncWorker(self._do_check, path)
        self._worker.result_ready.connect(self._on_check_done)
        self._worker.error_occurred.connect(lambda e: self.status_label.setText(f"❌ {e}"))
        self._worker.finished.connect(lambda: self.check_btn.setEnabled(True))
        self._worker.start()

    def _do_check(self, path: str) -> dict:
        from src.formality.pipeline import run_full_check
        result = run_full_check(path, use_csc=True, use_deep=True)
        formality_report = result["formality_report"]
        proof_report = result["proof_report"]
        unified_issues = result["unified_issues"]

        pdf_html = render_pdf_pages_html(path, scale=1.2, issues=[])

        cat_htmls = {}
        for cat in ["著录项目", "说明书", "权利要求书", "说明书附图", "其他"]:
            cr = formality_report.category_reports.get(cat)
            if cr is None:
                cat_htmls[cat] = "<p style='color:#999;'>未检查</p>"
                continue
            cat_htmls[cat] = self._format_category_results(cat, cr)

        state_json = json.dumps(unified_issues, ensure_ascii=False)
        return {
            "status": f"✅ 检查完成：{formality_report.summary.failed} 项形式问题 + {proof_report.total_issues} 项文本问题",
            "pdf_html": pdf_html,
            "summary": format_summary(formality_report),
            "cat_htmls": cat_htmls,
            "state_json": state_json,
        }

    def _on_check_done(self, result: dict):
        self.status_label.setText(result["status"])
        self._pdf_path = self.file_path.text()
        self._initial_pdf_html = result["pdf_html"]
        self._all_issues = json.loads(result["state_json"])
        self.pdf_viewer.setHtml(result["pdf_html"])
        self.summary_display.setHtml(result["summary"])
        for cat, html in result["cat_htmls"].items():
            if cat in self.tab_widgets:
                self.tab_widgets[cat].setHtml(html)
        self._state_json = result["state_json"]
        self._filter_proofreading()
        self.conf_slider.setValue(0)

    def _on_anchor_click(self, url):
        scheme = url.scheme()
        path = url.path()
        if scheme == "highlight":
            try:
                idx = int(path)
            except (ValueError, TypeError):
                return
            try:
                self._highlight_issue(idx)
            except Exception:
                import traceback
                self.status_label.setText("❌ " + traceback.format_exc())
        elif scheme == "page":
            try:
                page = int(path)
            except (ValueError, TypeError):
                return
            self._scroll_to_page_num(page)

    def _scroll_to_page_num(self, page: int):
        doc = self.pdf_viewer.document()
        cursor = QTextCursor(doc)
        cursor.movePosition(QTextCursor.Start)
        found = doc.find(f"第 {page} 页", cursor)
        if not found.isNull():
            self.pdf_viewer.setTextCursor(found)
            self.pdf_viewer.ensureCursorVisible()

    def _format_category_results(self, category: str, cat_report) -> str:
        parts = [f"<h4>{category}</h4><ul>"]
        for r in cat_report.results:
            if r.passed:
                continue
            sev = r.severity or "warning"
            icon = {"error": "🔴", "warning": "🟡", "info": "🔵"}.get(sev, "⚪")
            parts.append(f"<li>{icon} <b>{r.title}</b><br>"
                         f"<span style='color:#666;font-size:13px;'>{r.detail}</span>"
                         f"{'<br><i>建议: ' + r.suggestion + '</i>' if r.suggestion else ''}</li>")
        parts.append("</ul>")
        return "".join(parts)

    def _filter_proofreading(self):
        thresh = self.conf_slider.value() / 100.0
        self.conf_label.setText(f"{thresh:.2f}")

        # Reset PDF preview to no highlights on filter change
        if self._initial_pdf_html:
            self.pdf_viewer.setHtml(self._initial_pdf_html)

        try:
            data = json.loads(self._state_json)
        except (json.JSONDecodeError, TypeError):
            return

        if not isinstance(data, list):
            self.proof_display.setPlainText("")
            return

        issues = data
        total = len(issues)
        filtered = [(idx, i) for idx, i in enumerate(issues) if i.get("confidence", 0) >= thresh]

        parts = []
        parts.append(
            f"<div style='padding:8px 12px;background:#f0f7ff;border-radius:6px;margin-bottom:8px;"
            f"font-size:13px;color:#1a73e8;border:1px solid #cce5ff;'>"
            f"📋 共发现 {total} 项问题"
            f"{' | 阈值 ≥ ' + str(int(thresh*100)) + '%' if thresh > 0 else ''}</div>"
        )

        if not filtered:
            self.proof_display.setHtml(
                "".join(parts) + "<p style='color:#999;font-size:14px;'>当前阈值下无问题</p>"
            )
            return

        parts.append("<h4 style='color:#333;margin:12px 0 4px;'>问题列表</h4>")
        for idx, i in filtered:
            parts.append(_build_card_html(i, idx))

        self.proof_display.setHtml("\n".join(parts))

    def _highlight_issue(self, idx: int):
        if idx < 0 or idx >= len(self._all_issues):
            return
        target = self._all_issues[idx]
        orig = target.get("original", "") or ""
        page = target.get("page")
        if not orig or not page:
            return
        try:
            pdf_html = render_pdf_pages_html(self._pdf_path, scale=1.2, issues=[
                {"page": page, "original": orig},
            ])
        except Exception:
            import traceback
            self.status_label.setText("❌ 高亮渲染失败: " + traceback.format_exc())
            return
        self.pdf_viewer.setHtml(pdf_html)
        self._scroll_to_page_num(page)

    def refresh_all(self):
        pass
