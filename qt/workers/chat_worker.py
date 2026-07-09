from __future__ import annotations

import asyncio
import time
import traceback

from PyQt5.QtCore import QThread, pyqtSignal

from src.llm.client import LLMManager
from src.chat.engine import ChatEngine


class ChatWorker(QThread):
    token_signal = pyqtSignal(str)
    status_signal = pyqtSignal(str)
    done_signal = pyqtSignal()
    error_signal = pyqtSignal(str)

    def __init__(self, message, history, configs, model_name, parent=None):
        super().__init__(parent)
        self.message = message
        self.history = history
        self.configs = configs
        self.model_name = model_name
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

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
        llm_manager = LLMManager(self.configs)
        engine = ChatEngine(llm_manager)

        # Build history in OpenAI format
        full_response = ""
        t0 = time.time()

        try:
            async for chunk in engine.chat_stream(self.history, model_name=self.model_name):
                if self._cancelled:
                    self.status_signal.emit("⏹ 已停止")
                    self.done_signal.emit()
                    return
                if chunk:
                    full_response += chunk
                    self.token_signal.emit(full_response)
                    elapsed = time.time() - t0
                    if int(elapsed) % 2 == 0:
                        self.status_signal.emit(f"⏳ 思考中（{elapsed:.0f}s）")
            self.status_signal.emit(f"✅ 完成（{time.time() - t0:.0f}s）")
            self.done_signal.emit()
        except Exception as e:
            tb = traceback.format_exc()
            self.error_signal.emit(f"{type(e).__name__}: {e}\n{tb}")
