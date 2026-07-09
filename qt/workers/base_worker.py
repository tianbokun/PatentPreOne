from __future__ import annotations

import asyncio
import traceback
from PyQt5.QtCore import QThread, pyqtSignal


class AsyncWorker(QThread):
    """Run an async function in a thread, emit result when done."""
    result_ready = pyqtSignal(object)
    error_occurred = pyqtSignal(str)

    def __init__(self, async_fn, *args, **kwargs):
        super().__init__()
        self.async_fn = async_fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            result = asyncio.run(self.async_fn(*self.args, **self.kwargs))
            self.result_ready.emit(result)
        except Exception as e:
            self.error_occurred.emit(f"{type(e).__name__}: {e}")


class StreamWorker(QThread):
    """Run an async generator, emit chunks progressively."""
    chunk_ready = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, async_gen_fn, *args, **kwargs):
        super().__init__()
        self.async_gen_fn = async_gen_fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:

            async def _run():
                async for text in self.async_gen_fn(*self.args, **self.kwargs):
                    self.chunk_ready.emit(text)
                self.finished.emit()

            asyncio.run(_run())
        except Exception as e:
            self.chunk_ready.emit(f"\n❌ 错误: {type(e).__name__}: {e}")
            self.finished.emit()


class SyncWorker(QThread):
    """Run a sync function in a thread, emit result when done."""
    result_ready = pyqtSignal(object)
    error_occurred = pyqtSignal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
            self.result_ready.emit(result)
        except Exception as e:
            self.error_occurred.emit(f"{type(e).__name__}: {e}")
