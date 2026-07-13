from __future__ import annotations

import asyncio
import json
import time
import traceback
from typing import Optional

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QTextEdit, QComboBox, QGroupBox, QMessageBox,
    QSplitter,
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont

from app.settings import DB_PATH, get_api_manager, knowledge_base
from src.llm.client import LLMManager
from src.llm.config_manager import APIConfigManager
from src.agents.quick_compare import (
    QuickNoveltyAgent, QuickInventiveStepAgent,
    _format_quick_result,
)
from src.storage.user_manager import UserManager


class QuickCompareWorker(QThread):
    status_signal = pyqtSignal(str)
    result_signal = pyqtSignal(str)
    done_signal = pyqtSignal()
    error_signal = pyqtSignal(str)

    def __init__(self, claims_text, ref_text, model_name, mode, user_id, parent=None):
        super().__init__(parent)
        self.claims_text = claims_text
        self.ref_text = ref_text
        self.model_name = model_name
        self.mode = mode  # "novelty", "inventive", "both"
        self.user_id = user_id

    def run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._run())
        except Exception as e:
            self.error_signal.emit(f"{type(e).__name__}: {e}")
        finally:
            loop.close()

    async def _run(self):
        mgr = get_api_manager(self.user_id)
        active = mgr.get_active()
        if not active:
            self.error_signal.emit("没有可用的 API 配置")
            return

        llm = LLMManager(active)
        model_name = self.model_name or active[0].model
        live_lines = []
        result_lines = []
        novelty_result = None

        if self.mode in ("novelty", "both"):
            self.status_signal.emit("⏳ 新颖性审查中...")
            live_lines.append("**📄 新颖性审查**")
            try:
                agent = QuickNoveltyAgent(llm, knowledge_base)
                container = []
                async for status, display in self._run_agent_stream(
                    agent, claims_text=self.claims_text, ref_text=self.ref_text,
                    model_name=model_name, container=container,
                    live_lines=live_lines,
                ):
                    self.status_signal.emit(status)
                    self.result_signal.emit(display)
                novelty_result = container[0]
                result_lines.append(_format_quick_result("新颖性审查结果", novelty_result))
                self.status_signal.emit(f"✅ 新颖性完成（{novelty_result.elapsed_seconds:.0f}s）")
            except Exception as e:
                result_lines.append(f"### 新颖性审查结果\n❌ 失败: {e}")
                self.status_signal.emit(f"❌ 新颖性失败: {e}")
                if self.mode == "novelty":
                    self.done_signal.emit()
                    return

        all_novelty_violated = (
            self.mode == "both" and novelty_result is not None
            and novelty_result.status == "违规"
            and novelty_result.per_claim_results
            and len(novelty_result.violating_claims) == len(novelty_result.per_claim_results)
        )

        if self.mode == "inventive" or (self.mode == "both" and not all_novelty_violated):
            live_lines.append("**💡 创造性审查**")
            self.status_signal.emit("⏳ 创造性审查中...")
            container = []
            try:
                agent = QuickInventiveStepAgent(llm, knowledge_base)
                async for status, display in self._run_agent_stream(
                    agent, claims_text=self.claims_text, ref_text=self.ref_text,
                    model_name=model_name, container=container,
                    live_lines=live_lines,
                    novelty_result=novelty_result if self.mode == "both" else None,
                ):
                    self.status_signal.emit(status)
                    self.result_signal.emit(display)
                inventive_result = container[0]
                result_lines.append(_format_quick_result("创造性审查结果", inventive_result))
                tag = "全部" if self.mode == "both" else "创造性"
                self.status_signal.emit(f"✅ {tag}审查完成（{inventive_result.elapsed_seconds:.0f}s）")
            except Exception as e:
                result_lines.append(f"### 创造性审查结果\n❌ 失败: {e}")
                self.status_signal.emit(f"❌ 创造性失败: {e}")
                self.done_signal.emit()
                return

        elif self.mode == "both" and all_novelty_violated:
            result_lines.append("### 创造性审查结果\n**状态**: 跳过（全部权利要求不具备新颖性）")
            self.status_signal.emit("✅ 全部完成（创造性已跳过）")

        full = "\n\n".join(live_lines + result_lines)
        self.result_signal.emit(full)
        self.done_signal.emit()

    async def _run_agent_stream(self, agent, container, live_lines, **kwargs):
        class QueueProxy:
            def __init__(self):
                self.queue = asyncio.Queue()
            async def __aenter__(self):
                return self.queue
            async def __aexit__(self, *args):
                pass

        # We don't stream tokens in PyQt for simplicity - just run and get result
        result = await agent.compare(**kwargs)
        container.append(result)
        yield f"✅ 完成", "\n\n".join(live_lines + [_format_quick_result(agent.__class__.__name__, result)])


class QuickCompareTab(QWidget):
    """Tab 7: 快速比对 - quick novelty/inventive comparison."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.user_id = self._get_default_user_id()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setSpacing(12)
        cl.setContentsMargins(12, 12, 12, 12)

        self._build_input_section(cl)
        self._build_controls(cl)
        self._build_output(cl)
        cl.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _get_default_user_id(self):
        um = UserManager(DB_PATH)
        return um.get_or_create_default_user()["user_id"]

    def _build_input_section(self, cl):
        g = QGroupBox("比对文本")
        splitter = QSplitter(Qt.Horizontal)

        w1 = QWidget()
        l1 = QVBoxLayout(w1)
        l1.addWidget(QLabel("申请文件的权利要求:"))
        self.claims_input = QTextEdit()
        self.claims_input.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.claims_input.setPlaceholderText("粘贴申请文件的权利要求书文本...")
        self.claims_input.setMinimumHeight(200)
        l1.addWidget(self.claims_input)

        w2 = QWidget()
        l2 = QVBoxLayout(w2)
        l2.addWidget(QLabel("对比文件的权利要求:"))
        self.ref_input = QTextEdit()
        self.ref_input.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.ref_input.setPlaceholderText("粘贴对比文件的权利要求书文本...")
        self.ref_input.setMinimumHeight(200)
        l2.addWidget(self.ref_input)

        splitter.addWidget(w1)
        splitter.addWidget(w2)
        g_layout = QVBoxLayout(g)
        g_layout.addWidget(splitter)
        cl.addWidget(g)

    def _build_controls(self, cl):
        g = QGroupBox("审查选项")
        layout = QVBoxLayout(g)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("模型:"))
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(250)
        row1.addWidget(self.model_combo, 1)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.novelty_btn = QPushButton("📄 新颖性审查")
        self.inventive_btn = QPushButton("💡 创造性审查")
        self.both_btn = QPushButton("⚡ 全部审查")
        row2.addWidget(self.novelty_btn)
        row2.addWidget(self.inventive_btn)
        row2.addWidget(self.both_btn)
        row2.addStretch()
        layout.addLayout(row2)

        self.status_display = QLabel("等待开始...")
        self.status_display.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.status_display)

        cl.addWidget(g)

        self.novelty_btn.clicked.connect(lambda: self._start("novelty"))
        self.inventive_btn.clicked.connect(lambda: self._start("inventive"))
        self.both_btn.clicked.connect(lambda: self._start("both"))

    def _build_output(self, cl):
        g = QGroupBox("审查结果")
        layout = QVBoxLayout(g)
        self.result_output = QTextEdit()
        self.result_output.setReadOnly(True)
        self.result_output.setMinimumHeight(300)
        self.result_output.setFont(QFont("Courier New", 10))
        layout.addWidget(self.result_output)
        cl.addWidget(g)

    def _start(self, mode):
        claims = self.claims_input.toPlainText().strip()
        ref = self.ref_input.toPlainText().strip()
        if not claims:
            QMessageBox.warning(self, "提示", "请输入申请文件的权利要求")
            return
        if not ref:
            QMessageBox.warning(self, "提示", "请输入对比文件的权利要求")
            return

        model = self.model_combo.currentText()
        self._set_buttons_enabled(False)
        self.status_display.setText("⏳ 开始审查...")
        self.result_output.clear()

        self._worker = QuickCompareWorker(claims, ref, model, mode, self.user_id)
        self._worker.status_signal.connect(lambda s: self.status_display.setText(s))
        self._worker.result_signal.connect(lambda r: self.result_output.setPlainText(r))
        self._worker.done_signal.connect(lambda: self._set_buttons_enabled(True))
        self._worker.error_signal.connect(lambda e: self.status_display.setText(f"❌ {e}"))
        self._worker.start()

    def _set_buttons_enabled(self, enabled):
        self.novelty_btn.setEnabled(enabled)
        self.inventive_btn.setEnabled(enabled)
        self.both_btn.setEnabled(enabled)

    def refresh_all(self):
        self.model_combo.clear()
        mgr = APIConfigManager(user_id=self.user_id)
        for c in mgr.get_all():
            self.model_combo.addItem(f"{c.name} ({c.model})")
