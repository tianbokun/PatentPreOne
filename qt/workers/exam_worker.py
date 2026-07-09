from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
from typing import Optional

from PyQt5.QtCore import QThread, pyqtSignal

from app.settings import get_api_manager, knowledge_base, storage
from src.llm.client import LLMManager
from src.pipeline.orchestrator import PatentExamPipeline
from src.pipeline.state import PipelineState
from src.reporter.generator import generate_html_report, generate_markdown_report

logger = logging.getLogger(__name__)


class ExamWorker(QThread):
    progress_signal = pyqtSignal(str, float, float)
    phase_signal = pyqtSignal(str, str)
    token_signal = pyqtSignal(str, str)
    done_signal = pyqtSignal(str, str)
    error_signal = pyqtSignal(str)
    report_ready = pyqtSignal(str, str)

    def __init__(
        self,
        patent,
        references,
        model_name: str,
        user_id: str,
        step_selection: set[str],
        task_id: str,
        saved_state: Optional[PipelineState] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.patent = patent
        self.references = references
        self.model_name = model_name
        self.user_id = user_id
        self.step_selection = step_selection
        self.task_id = task_id
        self.saved_state = saved_state
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._run_pipeline())
        except Exception as e:
            tb = traceback.format_exc()
            self.error_signal.emit(f"{type(e).__name__}: {e}\n{tb}")
        finally:
            loop.close()

    async def _run_pipeline(self):
        mgr = get_api_manager(self.user_id)
        active = mgr.get_active()
        if not active:
            self.error_signal.emit("没有可用的 API 配置，请在 API 管理中添加并启用")
            return

        cfg = active[0]
        llm_timeout = cfg.timeout

        # LLM health check
        try:
            from openai import AsyncOpenAI
            import httpx
            client = AsyncOpenAI(
                base_url=cfg.base_url.rstrip("/") + "/v1",
                api_key=cfg.api_key,
                timeout=httpx.Timeout(connect=10, read=llm_timeout, write=10, pool=10),
            )
            await client.models.list()
        except Exception as e:
            self.error_signal.emit(f"LLM 连接测试失败: {e}\n请检查 API 配置")
            return

        llm_manager = LLMManager(user_id=self.user_id)
        pipeline = PatentExamPipeline(llm_manager, knowledge_base)

        # Setup callbacks
        def on_progress(step_name, pct, elapsed):
            self.progress_signal.emit(step_name, pct, elapsed)

        def on_phase(step_name, message):
            self.phase_signal.emit(step_name, message)

        def on_token(agent_name, token):
            self.token_signal.emit(agent_name, token)

        def on_state_save(state):
            storage.save_pipeline_state(self.task_id, json.dumps(state.to_dict(), ensure_ascii=False))

        pipeline.on_progress = on_progress
        pipeline.on_phase = on_phase
        pipeline.on_token = on_token
        pipeline.on_state_save = on_state_save

        model = self.model_name or cfg.model
        try:
            state = await pipeline.run(
                patent=self.patent,
                references=self.references,
                model_name=model,
                llm_timeout=llm_timeout,
                saved_state=self.saved_state,
                step_selection=self.step_selection,
            )
        except Exception as e:
            tb = traceback.format_exc()
            storage.fail_task(self.task_id, str(e))
            self.error_signal.emit(f"审查执行失败: {e}\n{tb}")
            return

        # Generate reports
        try:
            html = generate_html_report(state)
            md = generate_markdown_report(state)
            storage.complete_task(self.task_id, state.to_dict().get("results", []), html, md)
            self.report_ready.emit(html, md)
        except Exception as e:
            self.error_signal.emit(f"报告生成失败: {e}")
