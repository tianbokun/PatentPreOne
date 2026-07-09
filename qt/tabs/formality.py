from __future__ import annotations

import json
import os
import traceback

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QTextEdit, QGroupBox, QFileDialog, QMessageBox,
    QSlider, QSplitter, QTabWidget, QSizePolicy,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from src.formality.pdf_extractor import extract_from_pdf, parse_request_form, render_pdf_pages_html
from src.formality.checker import ALL_RULE_GROUPS
from src.formality.models import FormalityReport, ExaminationReport, CheckResult
from src.formality.report import format_summary, save_report
from src.proofreading.engine import run_proofreading
from src.proofreading.report import serialize_report as serialize_proofreading_report
from qt.workers.base_worker import SyncWorker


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
        self.file_path.setStyleSheet("color:#999;")
        self.browse_btn = QPushButton("选择 PDF 文件")
        self.check_btn = QPushButton("🔍 开始检查")
        self.check_btn.setEnabled(False)
        row.addWidget(self.file_path, 1)
        row.addWidget(self.browse_btn)
        row.addWidget(self.check_btn)
        layout.addLayout(row)

        self.status_label = QLabel("等待上传...")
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
        slider_row.addWidget(self.conf_label)
        rl.addLayout(slider_row)

        self.proof_display = QTextEdit()
        self.proof_display.setReadOnly(True)
        self.proof_display.setMaximumHeight(200)
        rl.addWidget(QLabel("文本质量检查"))
        rl.addWidget(self.proof_display)

        splitter.addWidget(right)
        splitter.setSizes([500, 500])

        cl.addWidget(splitter)

        self._state_json = "[]"

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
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
        worker = SyncWorker(self._do_check, path)
        worker.result_ready.connect(self._on_check_done)
        worker.error_occurred.connect(lambda e: self.status_label.setText(f"❌ {e}"))
        worker.finished.connect(lambda: self.check_btn.setEnabled(True))
        worker.start()

    def _do_check(self, path: str) -> dict:
        patent = extract_from_pdf(path)
        request_text = patent.get("request_form") or ""
        request = parse_request_form(request_text)

        from src.formality.checker import _guess_title
        formality_report = FormalityReport()
        formality_report.patent_title = request.invention_title or _guess_title(patent)

        for category, rules in ALL_RULE_GROUPS.items():
            cat_report = ExaminationReport()
            for rule in rules:
                try:
                    result = rule.check(patent, request)
                except Exception as e:
                    result = CheckResult(
                        rule_id=rule.rule_id, title=rule.title,
                        passed=False, severity="error",
                        detail=f"检查异常：{e}", suggestion="请人工核实",
                    )
                cat_report.results.append(result)
                cat_report.total_checks += 1
                if result.passed:
                    cat_report.passed += 1
                else:
                    cat_report.failed += 1
                formality_report.summary.total_checks += 1
                if result.passed:
                    formality_report.summary.passed += 1
                else:
                    formality_report.summary.failed += 1
            formality_report.category_reports[category] = cat_report

        if not patent.get("request_form"):
            formality_report.warnings.append("未找到「发明专利请求书」节")
        if not patent.get("drawings"):
            formality_report.warnings.append("未找到「说明书附图」节")
        if not patent.get("description"):
            formality_report.warnings.append("未找到「说明书」节")

        proof_report = run_proofreading(patent)
        state_json = serialize_proofreading_report(proof_report)

        pdf_html = render_pdf_pages_html(path, scale=1.2)

        cat_order = ["著录项目", "说明书", "权利要求书", "说明书附图", "其他"]
        cat_htmls = {}
        for cat in cat_order:
            cr = formality_report.category_reports.get(cat)
            if cr is None:
                cat_htmls[cat] = "<p style='color:#999;'>未检查</p>"
                continue
            cat_htmls[cat] = self._format_category_results(cat, cr)

        return {
            "status": f"✅ 检查完成：{formality_report.summary.failed} 项问题（共 {formality_report.summary.total_checks} 项）",
            "pdf_html": pdf_html,
            "summary": format_summary(formality_report),
            "cat_htmls": cat_htmls,
            "state_json": state_json,
            "proof_diag": self._make_diag_md(proof_report),
        }

    def _on_check_done(self, result: dict):
        self.status_label.setText(result["status"])
        self.pdf_viewer.setHtml(result["pdf_html"])
        self.summary_display.setHtml(result["summary"])
        for cat, html in result["cat_htmls"].items():
            if cat in self.tab_widgets:
                self.tab_widgets[cat].setHtml(html)
        self._state_json = result["state_json"]
        self.proof_display.setPlainText(result["proof_diag"])
        self.conf_slider.setValue(0)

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

    def _make_diag_md(self, report) -> str:
        lines = []
        if hasattr(report, 'section_chars'):
            for k, v in report.section_chars.items():
                lines.append(f"{k}: {v} 字")
        if hasattr(report, 'warnings') and report.warnings:
            lines.append("警告: " + "; ".join(report.warnings))
        if hasattr(report, 'issues'):
            for issue in report.issues:
                lines.append(f"  - {issue.description} (置信度: {issue.confidence:.2f})")
        return "\n".join(lines) if lines else "未发现文本质量问题"

    def _filter_proofreading(self):
        thresh = self.conf_slider.value() / 100.0
        self.conf_label.setText(f"{thresh:.2f}")
        try:
            data = json.loads(self._state_json)
        except (json.JSONDecodeError, TypeError):
            return
        section_chars = data.get("section_chars", {})
        warnings = data.get("warnings", [])
        issues = data.get("issues", [])

        section_labels = {"description": "说明书", "claims": "权利要求书", "abstract": "摘要", "full_text": "全文"}
        chars_info = " | ".join(
            f"{section_labels.get(k, k)} {v}字" for k, v in section_chars.items()
        )
        diag = f"📊 检查了 {len(section_chars)} 个章节: {chars_info}" if chars_info else ""
        if warnings:
            diag += "\n" + " | ".join(warnings[:3])

        if not issues:
            self.proof_display.setPlainText(diag or "_当前阈值下无匹配问题_")
            return

        layer_map = {"rule": "规则", "statistical": "统计", "deep": "深度"}
        rows = ["| 置信度 | 类型 | 章节 | 页码 | 原文节选 | 建议 |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |"]
        for i in issues:
            if i.get("confidence", 0) < thresh:
                continue
            pct = f"{i['confidence']*100:.0f}%"
            layer_label = layer_map.get(i.get("layer", ""), "未知")
            issue_label = f"{layer_label}-疑似{i.get('issue_type', '')}"
            orig = i.get("original", "").replace("\n", " ")[:60]
            sugg = i.get("suggested", "").replace("\n", " ")[:60]
            rows.append(f"| {pct} | {issue_label} | {i.get('section', '')} | {i.get('page', 1)} | {orig} | {sugg} |")
        table = "\n".join(rows)
        self.proof_display.setPlainText(diag + "\n\n" + table if diag else table)

    def refresh_all(self):
        pass
