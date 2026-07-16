from __future__ import annotations

import json
import os
from typing import Optional

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QLineEdit, QComboBox, QCheckBox, QTextEdit,
    QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QSplitter, QSizePolicy,
)
from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QFont

from qt.file_dialogs import get_open_file_name, get_save_file_name

from app.settings import DB_PATH, app_manager, storage
from src.parser.patent_parser import PatentParser
from src.storage.user_manager import UserManager
from src.llm.config_manager import APIConfigManager
from src.pipeline.state import PipelineState
from qt.workers.base_worker import SyncWorker
from qt.workers.exam_worker import ExamWorker


class PatentExamTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.user_id = self._get_default_user_id()

        # Session state
        self.patent = None
        self.references = []
        self.app_id = ""
        self._exam_worker = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setSpacing(12)
        self._content_layout.setContentsMargins(12, 12, 12, 12)

        self._build_step1()
        self._build_step2()
        self._build_step3()
        self._build_progress()
        self._build_report()
        self._content_layout.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _get_default_user_id(self) -> str:
        um = UserManager(DB_PATH)
        return um.get_or_create_default_user()["user_id"]

    # ── Step 1: Select/Upload Patent ─────────────────────

    def _build_step1(self):
        g = QGroupBox("步骤 1: 选择或上传专利文件")
        layout = QVBoxLayout(g)

        layout.addWidget(QLabel("从申请库选择："))
        row1 = QHBoxLayout()
        self.filter_input = QLineEdit()
        self.filter_input.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.filter_input.setPlaceholderText("筛选申请（输入专利名或申请人）")
        self.filter_btn = QPushButton("筛选")
        row1.addWidget(self.filter_input, 1)
        row1.addWidget(self.filter_btn)
        layout.addLayout(row1)

        self.app_dropdown = QComboBox()
        self.app_dropdown.setMinimumWidth(400)
        layout.addWidget(self.app_dropdown)

        self.load_result = QLineEdit()
        self.load_result.setReadOnly(True)
        layout.addWidget(self.load_result)

        layout.addWidget(QLabel("--- 或者手动上传 ---"))
        row2 = QHBoxLayout()
        self.file_path_display = QLineEdit()
        self.file_path_display.setReadOnly(True)
        self.file_path_display.setPlaceholderText("选择专利文件")
        self.file_browse_btn = QPushButton("选择文件")
        self.parse_btn = QPushButton("📖 解析专利文件")
        row2.addWidget(self.file_path_display, 2)
        row2.addWidget(self.file_browse_btn)
        row2.addWidget(self.parse_btn)
        layout.addLayout(row2)

        self.parse_result = QLineEdit()
        self.parse_result.setReadOnly(True)
        layout.addWidget(self.parse_result)

        self._content_layout.addWidget(g)

        self.filter_btn.clicked.connect(self._filter_apps)
        self.app_dropdown.currentIndexChanged.connect(self._on_app_selected)
        self.file_browse_btn.clicked.connect(self._browse_patent)
        self.parse_btn.clicked.connect(self._parse_patent)

    def _filter_apps(self):
        keyword = self.filter_input.text().strip()
        if keyword:
            apps = app_manager.search(self.user_id, keyword, limit=100)
        else:
            apps = app_manager.list_by_user(self.user_id)
        self.app_dropdown.blockSignals(True)
        self.app_dropdown.clear()
        for a in apps:
            fs = a.get("file_set")
            if fs and fs.files:
                label = f"{a['app_id'][:8]} | {a.get('patent_title', '-')} [{fs.display_summary()}]"
                self.app_dropdown.addItem(label, a["app_id"])
            elif a.get("patent_file_path") and os.path.isfile(a["patent_file_path"]):
                label = f"{a['app_id'][:8]} | {a.get('patent_title', '-')}"
                self.app_dropdown.addItem(label, a["app_id"])
        self.app_dropdown.blockSignals(False)

    def _on_app_selected(self, index):
        if index < 0:
            return
        app_id = self.app_dropdown.itemData(index)
        if not app_id:
            return
        self._worker = SyncWorker(self._load_patent_from_app, app_id)
        self._worker.result_ready.connect(lambda msg: self.load_result.setText(msg))
        self._worker.error_occurred.connect(lambda e: self.load_result.setText(f"❌ {e}"))
        self._worker.start()

    def _load_patent_from_app(self, app_id: str) -> str:
        app = app_manager.get(app_id)
        if app is None:
            return "❌ 申请不存在"
        fs = app.get("file_set")
        if fs and fs.files:
            file_paths = fs.get_file_paths()
            self.patent = PatentParser.parse_fileset(file_paths)
            self.app_id = app_id
            return f"✅ 已加载 ({len(file_paths)} 文件): {self.patent.summary() if hasattr(self.patent, 'summary') else 'OK'}"
        fp = app.get("patent_file_path", "")
        if fp and os.path.isfile(fp):
            self.patent = PatentParser.parse(fp)
            self.app_id = app_id
            return f"✅ 已加载: {self.patent.summary() if hasattr(self.patent, 'summary') else 'OK'}"
        return "❌ 申请无关联文件"

    def _browse_patent(self):
        path = get_open_file_name(
            self, "选择专利文件", "", "支持文件 (*.pdf *.doc *.docx *.txt *.xml);;所有文件 (*)"
        )
        if path:
            self.file_path_display.setText(path)

    def _parse_patent(self):
        path = self.file_path_display.text().strip()
        if not path:
            QMessageBox.warning(self, "提示", "请先选择或上传专利文件")
            return
        if not os.path.exists(path):
            QMessageBox.warning(self, "提示", "文件不存在")
            return
        self.parse_btn.setEnabled(False)
        self.parse_result.setText("⏳ 解析中...")
        self._worker = SyncWorker(self._do_parse, path)
        self._worker.result_ready.connect(self._on_parse_done)
        self._worker.error_occurred.connect(lambda e: self.parse_result.setText(f"❌ {e}"))
        self._worker.finished.connect(lambda: self.parse_btn.setEnabled(True))
        self._worker.start()

    def _do_parse(self, path: str) -> str:
        self.patent = PatentParser.parse(path)
        n_refs = len(self.references)
        return f"✅ 解析成功 ({n_refs} 个对比文件已加载)"

    def _on_parse_done(self, msg: str):
        self.parse_result.setText(msg)

    # ── Step 2: Reference Files ──────────────────────────

    def _build_step2(self):
        g = QGroupBox("步骤 2: 上传对比文件（可选）")
        layout = QVBoxLayout(g)

        row1 = QHBoxLayout()
        self.ref_path_display = QLineEdit()
        self.ref_path_display.setReadOnly(True)
        self.ref_path_display.setPlaceholderText("选择对比文件")
        self.ref_browse_btn = QPushButton("选择文件")
        row1.addWidget(self.ref_path_display, 2)
        row1.addWidget(self.ref_browse_btn)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.ref_novelty = QCheckBox("用于新颖性")
        self.ref_novelty.setChecked(True)
        self.ref_inventive = QCheckBox("用于创造性")
        self.ref_add_btn = QPushButton("➕ 添加对比文件")
        self.ref_clear_btn = QPushButton("🗑️ 清空全部")
        row2.addWidget(self.ref_novelty)
        row2.addWidget(self.ref_inventive)
        row2.addStretch()
        row2.addWidget(self.ref_add_btn)
        row2.addWidget(self.ref_clear_btn)
        layout.addLayout(row2)

        self.ref_result = QLineEdit()
        self.ref_result.setReadOnly(True)
        layout.addWidget(self.ref_result)

        self.ref_table = QTableWidget(0, 3)
        self.ref_table.setHorizontalHeaderLabels(["文件名", "新颖性", "创造性"])
        self.ref_table.horizontalHeader().setStretchLastSection(True)
        self.ref_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.ref_table.setMaximumHeight(150)
        layout.addWidget(self.ref_table)

        self._content_layout.addWidget(g)

        self.ref_browse_btn.clicked.connect(self._browse_ref)
        self.ref_add_btn.clicked.connect(self._add_ref)
        self.ref_clear_btn.clicked.connect(self._clear_refs)

    def _browse_ref(self):
        path = get_open_file_name(
            self, "选择对比文件", "", "支持文件 (*.pdf *.doc *.docx *.txt *.xml);;所有文件 (*)"
        )
        if path:
            self.ref_path_display.setText(path)

    def _add_ref(self):
        path = self.ref_path_display.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "提示", "请选择有效的对比文件")
            return
        self.ref_add_btn.setEnabled(False)
        self.ref_result.setText("⏳ 解析中...")
        self._worker = SyncWorker(
            self._do_add_ref, path,
            self.ref_novelty.isChecked(),
            self.ref_inventive.isChecked(),
        )
        self._worker.result_ready.connect(self._on_add_ref_done)
        self._worker.error_occurred.connect(lambda e: self.ref_result.setText(f"❌ {e}"))
        self._worker.finished.connect(lambda: self.ref_add_btn.setEnabled(True))
        self._worker.start()

    def _do_add_ref(self, path: str, for_novelty: bool, for_inventive: bool) -> str:
        doc = PatentParser.parse_reference(path)
        doc.for_novelty = for_novelty
        doc.for_inventive = for_inventive
        self.references.append(doc)
        return f"✅ 已添加: {doc.filename}"

    def _on_add_ref_done(self, msg: str):
        self.ref_result.setText(msg)
        self.ref_path_display.clear()
        self._refresh_ref_table()

    def _clear_refs(self):
        self.references.clear()
        self.ref_result.setText("✅ 已清空所有对比文件")
        self._refresh_ref_table()

    def _refresh_ref_table(self):
        self.ref_table.setRowCount(len(self.references))
        for r, doc in enumerate(self.references):
            self.ref_table.setItem(r, 0, QTableWidgetItem(doc.filename))
            self.ref_table.setItem(r, 1, QTableWidgetItem("✓" if doc.for_novelty else ""))
            self.ref_table.setItem(r, 2, QTableWidgetItem("✓" if doc.for_inventive else ""))

    # ── Step 3: Model + Steps + Start ────────────────────

    def _build_step3(self):
        g = QGroupBox("步骤 3: 选择模型并开始审查")
        layout = QVBoxLayout(g)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("LLM 模型:"))
        self.model_selector = QComboBox()
        self.model_selector.setMinimumWidth(300)
        row1.addWidget(self.model_selector, 1)
        layout.addLayout(row1)

        layout.addWidget(QLabel("审查项目（取消勾选可跳过对应步骤）:"))
        row2 = QHBoxLayout()
        self.step_contrast = QCheckBox("对比审查（新颖性+创造性）")
        self.step_contrast.setChecked(True)
        self.step_sufficiency = QCheckBox("充分公开")
        self.step_sufficiency.setChecked(True)
        self.step_subject_utility = QCheckBox("客体与实用性")
        self.step_subject_utility.setChecked(True)
        self.step_clarity = QCheckBox("清楚/支持")
        self.step_clarity.setChecked(True)
        row2.addWidget(self.step_contrast)
        row2.addWidget(self.step_sufficiency)
        row2.addWidget(self.step_subject_utility)
        row2.addWidget(self.step_clarity)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        self.start_btn = QPushButton("▶️ 开始审查")
        self.start_btn.setMinimumHeight(40)
        self.resume_btn = QPushButton("↩️ 继续上次审查")
        self.resume_btn.setMinimumHeight(40)
        self.resume_btn.setVisible(False)
        row3.addWidget(self.start_btn)
        row3.addWidget(self.resume_btn)
        row3.addStretch()
        layout.addLayout(row3)

        self._content_layout.addWidget(g)

        self.start_btn.clicked.connect(self._start_exam)
        self.resume_btn.clicked.connect(self._resume_exam)

    def _refresh_model_selector(self):
        self.model_selector.clear()
        mgr = APIConfigManager(user_id=self.user_id)
        for c in mgr.get_all():
            self.model_selector.addItem(f"{c.name} ({c.model})", c.name)

    # ── Progress Area ────────────────────────────────────

    def _build_progress(self):
        g = QGroupBox("审查进度")
        layout = QVBoxLayout(g)

        self.progress_info = QLabel("等待开始...")
        self.progress_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.progress_info.setWordWrap(True)
        layout.addWidget(self.progress_info)

        self.live_output = QTextEdit()
        self.live_output.setReadOnly(True)
        self.live_output.setFont(QFont("Courier New", 10))
        self.live_output.setMinimumHeight(200)
        self.live_output.setPlaceholderText("审查实况将在此显示...")
        layout.addWidget(self.live_output)

        self._content_layout.addWidget(g)

    # ── Report Area ──────────────────────────────────────

    def _build_report(self):
        g = QGroupBox("审查报告")
        layout = QVBoxLayout(g)

        bar = QHBoxLayout()
        self.download_btn = QPushButton("💾 下载 HTML 报告")
        self.download_btn.setVisible(False)
        bar.addWidget(self.download_btn)
        bar.addStretch()
        layout.addLayout(bar)

        self.report_display = QTextEdit()
        self.report_display.setReadOnly(True)
        self.report_display.setMinimumHeight(300)
        self.report_display.setPlaceholderText("审查完成后将在此显示报告...")
        layout.addWidget(self.report_display)

        self._content_layout.addWidget(g)

        self.download_btn.clicked.connect(self._download_report)

    def _download_report(self):
        if not self._last_report_html:
            return
        path = get_save_file_name(
            self, "保存 HTML 报告", "审查报告.html", "HTML 文件 (*.html)"
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self._last_report_html)

    # ── Examination Logic ────────────────────────────────

    def _get_step_selection(self) -> set[str]:
        selected = set()
        if self.step_contrast.isChecked():
            selected.add("contrast")
        if self.step_sufficiency.isChecked():
            selected.add("sufficiency")
        if self.step_subject_utility.isChecked():
            selected.add("subject_utility")
        if self.step_clarity.isChecked():
            selected.add("clarity")
        return selected

    def _check_can_start(self) -> bool:
        if self.patent is None:
            QMessageBox.warning(self, "提示", "请先上传并解析专利文件")
            return False
        if not self.references:
            QMessageBox.warning(self, "提示", "请至少添加一份对比文件")
            return False
        model = self.model_selector.currentData()
        if not model:
            mgr = APIConfigManager(user_id=self.user_id)
            if not mgr.get_all():
                QMessageBox.warning(self, "提示", "请先在 API 管理中配置并启用 API")
                return False
        return True

    def _start_exam(self):
        if not self._check_can_start():
            return

        model_name = self.model_selector.currentText()
        step_selection = self._get_step_selection()

        # Create task
        patent_name = getattr(self.patent, "title", None) or getattr(self.patent, "filename", "未知")
        task_id = storage.create_task(
            patent_name=patent_name,
            patent_filename=getattr(self.patent, "filename", ""),
            model_name=model_name,
            user_id=self.user_id,
            app_id=self.app_id,
        )

        self._run_worker(task_id, model_name, step_selection)

    def _resume_exam(self):
        if self.patent is None:
            QMessageBox.warning(self, "提示", "请先加载专利文件")
            return
        patent_name = getattr(self.patent, "title", None) or getattr(self.patent, "filename", "未知")
        task = storage.get_incomplete_task(patent_name, self.user_id)
        if task is None:
            QMessageBox.warning(self, "提示", "没有未完成的审查任务")
            return

        state_json = storage.load_pipeline_state(task["task_id"])
        if not state_json:
            QMessageBox.warning(self, "提示", "找不到之前保存的审查进度")
            return

        try:
            saved_state = PipelineState.from_dict(
                json.loads(state_json),
                patent=self.patent,
                references=self.references,
            )
        except Exception as e:
            QMessageBox.warning(self, "提示", f"恢复进度失败: {e}")
            return

        model_name = task.get("model_name", "")
        step_selection = self._get_step_selection()
        self._run_worker(task["task_id"], model_name, step_selection, saved_state)

    def _run_worker(self, task_id: str, model_name: str, step_selection: set[str],
                    saved_state=None):
        self._clear_output()
        self._last_report_html = None
        self.start_btn.setEnabled(False)
        self.resume_btn.setEnabled(False)

        self._exam_worker = ExamWorker(
            patent=self.patent,
            references=self.references,
            model_name=model_name,
            user_id=self.user_id,
            step_selection=step_selection,
            task_id=task_id,
            saved_state=saved_state,
        )
        self._exam_worker.progress_signal.connect(self._on_progress)
        self._exam_worker.phase_signal.connect(self._on_phase)
        self._exam_worker.token_signal.connect(self._on_token)
        self._exam_worker.report_ready.connect(self._on_report_ready)
        self._exam_worker.error_signal.connect(self._on_exam_error)
        self._exam_worker.finished.connect(self._on_exam_finished)
        self._exam_worker.start()

    def _clear_output(self):
        self.progress_info.setText("审查进行中...")
        self.live_output.clear()
        self.report_display.clear()
        self.download_btn.setVisible(False)

    def _on_progress(self, step_name: str, pct: float, elapsed: float):
        self.progress_info.setText(f"步骤: {step_name} ({pct:.0f}%) 耗时: {elapsed:.1f}s")

    def _on_phase(self, step_name: str, message: str):
        self.live_output.append(f"\n【{step_name}】{message}")

    def _on_token(self, agent_name: str, token: str):
        self.live_output.moveCursor(self.live_output.textCursor().End)
        self.live_output.insertPlainText(token)

    def _on_report_ready(self, html: str, md: str):
        self._last_report_html = html
        self.report_display.setHtml(html)
        self.download_btn.setVisible(True)
        self.progress_info.setText("✅ 审查完成")

    def _on_exam_error(self, error: str):
        self.live_output.append(f"\n❌ 错误:\n{error}")
        self.progress_info.setText("❌ 审查失败")

    def _on_exam_finished(self):
        self.start_btn.setEnabled(True)
        self.resume_btn.setEnabled(True)

    # ── Public ──────────────────────────────────────────

    def refresh_all(self):
        self._refresh_model_selector()
        if self.patent is None:
            self._filter_apps()
