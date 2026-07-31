"""Standalone PDF annotation tool for creating training data.

Usage: python qt/annotation_tool/main.py
"""

import json
import os
from PyQt5.QtCore import Qt, QRect, QSize, QThread, pyqtSignal
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QComboBox, QLineEdit, QTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QScrollArea,
    QSplitter, QFileDialog, QMessageBox, QRubberBand, QTextBrowser,
)
from PyQt5.QtGui import QPixmap

import fitz

from qt.file_dialogs import get_open_file_name
from src.annotation.pdf_db import PdfAnnotationRepo, DB_DIR
from src.annotation.db import ISSUE_TYPE_PREFIXED


class _CheckWorker(QThread):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self):
        try:
            from src.formality.pipeline import run_full_check
            result = run_full_check(self.path, use_csc=True, use_deep=True)
            fr = result["formality_report"]
            s = fr.summary
            summary_text = f"共检查 {s.total_checks} 项，通过 {s.passed} 项，发现 {s.failed} 项问题"
            if result["proof_report"].total_issues > 0:
                summary_text += f"（含 {result['proof_report'].total_issues} 项文本校对）"
            self.done.emit({
                "summary": summary_text,
                "issues": result["unified_issues"],
                "total_checks": s.total_checks,
                "passed": s.passed,
                "failed": s.failed,
                "proof_total": result["proof_report"].total_issues,
            })
        except Exception as e:
            self.failed.emit(f"检查失败：{e}")


class PageLabel(QLabel):
    selection_changed = pyqtSignal(int, int, int, int, int)

    def __init__(self, page_index, scale, parent=None):
        super().__init__(parent)
        self.page_index = page_index
        self.scale = scale
        self._origin = None
        self._band = QRubberBand(QRubberBand.Rectangle, self)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.pixmap():
            self._origin = event.pos()
            self._band.setGeometry(QRect(self._origin, QSize()))
            self._band.show()

    def mouseMoveEvent(self, event):
        if self._origin and self._band.isVisible():
            r = QRect(self._origin, event.pos()).normalized()
            self._band.setGeometry(r)

    def mouseReleaseEvent(self, event):
        if self._origin and event.button() == Qt.LeftButton and self._band.isVisible():
            r = QRect(self._origin, event.pos()).normalized()
            self._band.hide()
            self.selection_changed.emit(
                self.page_index, r.x(), r.y(), r.width(), r.height()
            )
            self._origin = None


class AnnotationToolWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF 标注工具（开发测试用）")
        self.resize(1400, 900)
        self.repo = PdfAnnotationRepo()
        self.doc = None
        self.current_path = ""
        self.sel_page_index = 0
        self.page_scales = []
        self.page_labels = []
        self.current_rect = None
        self.current_text = ""
        self._init_ui()
        self._init_signals()

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        splitter = QSplitter(Qt.Horizontal)

        # --- Left panel: annotation list + formality check ---
        left_w = QWidget()
        left_lay = QVBoxLayout(left_w)
        left_lay.setContentsMargins(4, 4, 4, 4)

        left_splitter = QSplitter(Qt.Vertical)

        # Top: annotation list
        ann_w = QWidget()
        ann_lay = QVBoxLayout(ann_w)
        ann_lay.setContentsMargins(0, 0, 0, 0)
        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("标注列表"))
        hdr.addStretch()
        self.export_btn = QPushButton("导出JSON")
        self.del_btn = QPushButton("删除选中")
        hdr.addWidget(self.export_btn)
        hdr.addWidget(self.del_btn)
        ann_lay.addLayout(hdr)
        self.ann_table = QTableWidget(0, 5)
        self.ann_table.setHorizontalHeaderLabels(["页", "类型", "原文", "备注", "ID"])
        self.ann_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.ann_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.ann_table.setColumnHidden(4, True)
        self.ann_table.horizontalHeader().setStretchLastSection(True)
        ann_lay.addWidget(self.ann_table, 1)
        left_splitter.addWidget(ann_w)

        # Bottom: formality check
        check_w = QWidget()
        check_lay = QVBoxLayout(check_w)
        check_lay.setContentsMargins(0, 0, 0, 0)
        self.check_btn = QPushButton("🔍 形式检查当前PDF")
        self.check_status = QLabel("")
        self.check_result = QTextBrowser()
        self.check_result.setReadOnly(True)
        self.check_result.setOpenExternalLinks(False)
        check_lay.addWidget(self.check_btn)
        check_lay.addWidget(self.check_status)
        check_lay.addWidget(self.check_result, 1)
        left_splitter.addWidget(check_w)

        left_splitter.setSizes([400, 300])
        left_lay.addWidget(left_splitter)
        splitter.addWidget(left_w)

        # --- Right panel ---
        right_w = QWidget()
        right_lay = QVBoxLayout(right_w)
        right_lay.setContentsMargins(4, 4, 4, 4)

        # Toolbar: open, page count, jump-to
        tb = QHBoxLayout()
        self.open_btn = QPushButton("打开PDF")
        self.page_label = QLabel("共 0 页")
        self.jump_input = QLineEdit()
        self.jump_input.setPlaceholderText("跳转到页")
        self.jump_input.setFixedWidth(80)
        self.jump_btn = QPushButton("跳转")
        tb.addWidget(self.open_btn)
        tb.addSpacing(20)
        tb.addWidget(self.page_label)
        tb.addStretch()
        tb.addWidget(self.jump_input)
        tb.addWidget(self.jump_btn)
        right_lay.addLayout(tb)

        # Scroll area — pages stack vertically
        self.scroll = QScrollArea()
        self.pages_container = QWidget()
        self.pages_layout = QVBoxLayout(self.pages_container)
        self.pages_layout.setAlignment(Qt.AlignCenter)
        self.scroll.setWidget(self.pages_container)
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setStyleSheet("background-color: #d0d0d0;")
        right_lay.addWidget(self.scroll, 1)

        # Controls: rect info, issue type, note, save
        ctrl = QHBoxLayout()
        self.rect_label = QLabel("选区: --")
        self.combo = QComboBox()
        for item in ISSUE_TYPE_PREFIXED:
            self.combo.addItem(item)
        self.combo.setMinimumWidth(280)
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("备注")
        self.save_btn = QPushButton("保存标注")
        ctrl.addWidget(self.rect_label)
        ctrl.addWidget(self.combo)
        ctrl.addWidget(self.note_edit)
        ctrl.addWidget(self.save_btn)
        right_lay.addLayout(ctrl)

        self.text_preview = QTextEdit()
        self.text_preview.setReadOnly(True)
        self.text_preview.setMaximumHeight(60)
        self.text_preview.setPlaceholderText("选区文字将显示在这里...")
        right_lay.addWidget(self.text_preview)

        splitter.addWidget(right_w)
        splitter.setSizes([300, 1100])
        main_layout.addWidget(splitter)

        self.save_btn.setEnabled(False)

    def _init_signals(self):
        self.open_btn.clicked.connect(self._open_pdf)
        self.save_btn.clicked.connect(self._save_ann)
        self.del_btn.clicked.connect(self._delete_selected)
        self.export_btn.clicked.connect(self._export)
        self.jump_btn.clicked.connect(self._jump_to_page)
        self.jump_input.returnPressed.connect(self._jump_to_page)
        self.check_btn.clicked.connect(self._run_formality_check)

    def _open_pdf(self):
        path = get_open_file_name(
            self, "选择PDF文件", filter_str="PDF 文件 (*.pdf)")
        if not path:
            return
        if self.doc:
            self.doc.close()
        self.doc = fitz.open(path)
        self.current_path = path
        self.sel_page_index = 0
        self.current_rect = None
        self.current_text = ""
        self._render_all_pages()
        self._refresh_list()
        self.setWindowTitle(f"PDF 标注工具 — {os.path.basename(path)}")

    def _render_all_pages(self):
        while self.pages_layout.count():
            item = self.pages_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        self.page_scales = []
        self.page_labels = []
        for i in range(len(self.doc)):
            page = self.doc[i]
            pw = page.rect.width
            scale = min(1200.0 / pw, 2.0)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
            data = pix.tobytes("ppm")
            pm = QPixmap()
            pm.loadFromData(data, "PPM")

            hdr = QLabel(f"— 第 {i + 1} 页 —")
            hdr.setAlignment(Qt.AlignCenter)
            self.pages_layout.addWidget(hdr)

            label = PageLabel(i, scale)
            label.setPixmap(pm)
            label.setFixedSize(pm.size())
            label.setAlignment(Qt.AlignCenter)
            label.selection_changed.connect(self._on_selection)
            self.pages_layout.addWidget(label)
            self.page_labels.append(label)
            self.page_scales.append(scale)

        self.page_label.setText(f"共 {len(self.doc)} 页")

    def _jump_to_page(self):
        text = self.jump_input.text().strip()
        if not text.isdigit():
            return
        n = int(text) - 1
        if n < 0 or n >= len(self.page_labels):
            return
        self.scroll.ensureWidgetVisible(self.page_labels[n], 0, 0)

    def _on_selection(self, page_idx, x, y, w, h):
        if not self.doc:
            return
        self.sel_page_index = page_idx
        self.current_rect = [x, y, w, h]
        self.rect_label.setText(
            f"第{page_idx + 1}页 选区: ({x},{y}) {w}x{h}"
        )

        scale = self.page_scales[page_idx]
        page = self.doc[page_idx]
        r = fitz.Rect(
            x / scale, y / scale,
            (x + w) / scale, (y + h) / scale,
        )
        text = page.get_text("text", clip=r)
        self.current_text = text.strip()
        if self.current_text:
            self.text_preview.setPlainText(
                f"文字 ({len(self.current_text)}字):\n{self.current_text[:300]}"
            )
        else:
            self.text_preview.setPlainText("图片区域（框内无文字）")
        self.save_btn.setEnabled(True)

    def _save_ann(self):
        if not self.doc or not self.current_rect:
            return
        full = self.combo.currentText()
        if "]" in full:
            group = full.split("]")[0][1:]
            issue_type = full.split("] ", 1)[1]
        else:
            group = ""
            issue_type = full
        x, y, w, h = self.current_rect
        page_idx = self.sel_page_index
        scale = self.page_scales[page_idx]

        image_clip_path = ""
        if not self.current_text:
            page = self.doc[page_idx]
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
            sub = fitz.Pixmap(pix, fitz.IRect(x, y, x + w, y + h))
            clip_dir = os.path.join(DB_DIR, "ann_clips")
            os.makedirs(clip_dir, exist_ok=True)
            pdf_base = os.path.splitext(os.path.basename(self.current_path))[0]
            clip_name = (
                f"{pdf_base}_p{page_idx + 1}_"
                f"{int(1000 * (x + y))}.png"
            )
            image_clip_path = os.path.join(clip_dir, clip_name)
            sub.save(image_clip_path)

        self.repo.save(
            pdf_name=os.path.basename(self.current_path),
            pdf_path=self.current_path,
            page=page_idx + 1,
            rect=json.dumps(self.current_rect),
            coord_system=f"image@{scale:.4f}",
            extracted_text=self.current_text,
            image_clip_path=image_clip_path,
            issue_group=group,
            issue_type=issue_type,
            note=self.note_edit.text(),
        )
        self.note_edit.clear()
        self._refresh_list()

    def _refresh_list(self):
        self.ann_table.setRowCount(0)
        for a in self._get_current_anns():
            row = self.ann_table.rowCount()
            self.ann_table.insertRow(row)
            self.ann_table.setItem(
                row, 0, QTableWidgetItem(str(a["page"]))
            )
            self.ann_table.setItem(
                row, 1, QTableWidgetItem(a["issue_type"])
            )
            txt = (a.get("extracted_text", "") or "")[:40]
            self.ann_table.setItem(row, 2, QTableWidgetItem(txt))
            nm = a.get("note", "") or ""
            self.ann_table.setItem(row, 3, QTableWidgetItem(nm))
            self.ann_table.setItem(
                row, 4, QTableWidgetItem(str(a["id"]))
            )

    def _get_current_anns(self) -> list:
        if not self.current_path:
            return []
        return self.repo.get(os.path.basename(self.current_path))

    def _delete_selected(self):
        row = self.ann_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "提示", "请先选中一行")
            return
        item = self.ann_table.item(row, 4)
        if not item:
            return
        ann_id = int(item.text())
        self.repo.delete(ann_id)
        self._refresh_list()

    def _export(self):
        if not self.current_path:
            return
        pdf_name = os.path.basename(self.current_path)
        json_str = self.repo.export_json(pdf_name)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出标注JSON",
            pdf_name.replace(".pdf", "_ann.json"),
            "JSON (*.json)",
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(json_str)
            count = len(json.loads(json_str))
            QMessageBox.information(
                self, "导出完成", f"已导出 {count} 条标注"
            )

    def _run_formality_check(self):
        if not self.current_path:
            QMessageBox.information(self, "提示", "请先打开PDF文件")
            return
        self.check_btn.setEnabled(False)
        self.check_status.setText("⏳ 检查中…（首次可能加载模型，需 1-2 分钟）")
        self.check_result.setPlainText("")
        self._check_worker = _CheckWorker(self.current_path)
        self._check_worker.done.connect(self._on_check_done)
        self._check_worker.failed.connect(self._on_check_failed)
        self._check_worker.start()

    def _on_check_done(self, result):
        self.check_btn.setEnabled(True)
        self.check_status.setText(f"✅ {result['summary']}")

        issues = result["issues"]
        if not issues:
            self.check_result.setHtml(
                "<p style='color:green;font-size:14px;'>✅ 未发现问题</p>"
            )
            return

        groups = {}
        order = []
        for iss in issues:
            sec = iss.get("section", "其他")
            if sec not in groups:
                groups[sec] = []
                order.append(sec)
            groups[sec].append(iss)

        html_parts = [
            "<p style='font-size:13px;'>共 %d 项检查，发现 "
            "<b style='color:#e74c3c;'>%d</b> 项问题"
            "（含 %d 项文本校对）</p>"
            "" % (result["total_checks"], result["failed"], result["proof_total"]),
            "<hr>",
        ]

        for sec in order:
            html_parts.append(
                "<h4 style='margin:12px 0 4px;font-size:14px;'>%s</h4>" % sec
            )
            for iss in groups[sec]:
                sev = iss.get("severity", "warning")
                icon = {"error": "🔴", "warning": "🟡", "info": "🔵"}.get(sev, "⚪")
                detail = iss.get("detail", "")
                original = iss.get("original", "")
                suggested = iss.get("suggested", "")
                page = iss.get("page")
                page_str = " 第%d页" % page if page and page > 0 else ""

                card = (
                    "<div style='border:1px solid #e0e0e0;border-radius:4px;"
                    "padding:6px 10px;margin:4px 0;border-left:3px solid #e74c3c;"
                    "font-size:13px;'>"
                    "<b>%s %s</b>%s<br>"
                    "<span style='color:#555;'>%s</span>"
                ) % (icon, iss.get("issue_type", ""), page_str, detail)
                if original:
                    card += (
                        "<div style='background:#f8f8f8;padding:2px 6px;"
                        "margin-top:2px;border-radius:3px;font-size:12px;'>"
                        "原文: %s</div>"
                    ) % original[:120]
                if suggested:
                    card += (
                        "<div style='color:#2e7d32;font-size:12px;'>"
                        "建议: %s</div>"
                    ) % suggested[:120]
                card += "</div>"
                html_parts.append(card)

        self.check_result.setHtml("\n".join(html_parts))

    def _on_check_failed(self, error_msg):
        self.check_btn.setEnabled(True)
        self.check_status.setText("❌ 检查失败")
        self.check_result.setPlainText(error_msg)

    def closeEvent(self, event):
        if self.doc:
            self.doc.close()
        super().closeEvent(event)
