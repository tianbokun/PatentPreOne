from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QComboBox, QListWidget,
    QListWidgetItem, QSplitter, QSizePolicy, QMessageBox,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from app.settings import DB_PATH, get_api_manager
from src.llm.config_manager import APIConfigManager
from src.chat.engine import ChatEngine
from src.storage.user_manager import UserManager
from src.llm.client import LLMManager
from qt.workers.chat_worker import ChatWorker


class ChatBubble(QWidget):
    """A single chat message bubble."""

    def __init__(self, role: str, content: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)

        label = QLabel(content)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setWordWrap(True)
        label.setTextFormat(Qt.RichText)
        label.setMinimumWidth(200)
        label.setMaximumWidth(600)

        if role == "user":
            label.setStyleSheet(
                "background:#d1e7ff;padding:10px 14px;border-radius:12px;"
                "font-size:14px;color:#1a1a1a;"
            )
            layout.setAlignment(Qt.AlignRight)
        else:
            label.setStyleSheet(
                "background:#f0f0f0;padding:10px 14px;border-radius:12px;"
                "font-size:14px;color:#1a1a1a;"
            )
            layout.setAlignment(Qt.AlignLeft)

        layout.addWidget(label)


class ChatTab(QWidget):
    """Tab 9: AI 对话."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.user_id = self._get_default_user_id()
        self.history = []
        self._worker = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        # Model selector
        top = QHBoxLayout()
        top.addWidget(QLabel("模型:"))
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(250)
        top.addWidget(self.model_combo, 1)
        top.addStretch()
        layout.addLayout(top)

        # Chat display
        self.chat_list = QListWidget()
        self.chat_list.setStyleSheet("background:white;border:1px solid #ddd;border-radius:8px;")
        layout.addWidget(self.chat_list, 1)

        # Input area
        input_layout = QHBoxLayout()
        self.input_edit = QTextEdit()
        self.input_edit.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.input_edit.setPlaceholderText("输入你的问题...")
        self.input_edit.setMaximumHeight(80)
        self.input_edit.setAcceptRichText(False)
        input_layout.addWidget(self.input_edit, 1)

        btn_layout = QVBoxLayout()
        self.send_btn = QPushButton("发送")
        self.send_btn.setMinimumHeight(36)
        self.stop_btn = QPushButton("⏹ 停止")
        self.stop_btn.setEnabled(False)
        self.clear_btn = QPushButton("清空")
        btn_layout.addWidget(self.send_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addWidget(self.clear_btn)
        input_layout.addLayout(btn_layout)

        layout.addLayout(input_layout)
        layout.addWidget(QLabel("等待输入..."))

        self.send_btn.clicked.connect(self._send)
        self.stop_btn.clicked.connect(self._stop)
        self.clear_btn.clicked.connect(self._clear)

    def _get_default_user_id(self):
        um = UserManager(DB_PATH)
        return um.get_or_create_default_user()["user_id"]

    def _send(self):
        text = self.input_edit.toPlainText().strip()
        if not text:
            return

        self._add_message("user", text)
        self.input_edit.clear()

        # Create empty assistant bubble
        self._add_message("assistant", "⏳ 思考中...")

        configs = self._get_configs()
        if not configs:
            self._update_last("❌ 没有可用的 API 配置")
            return

        model = self.model_combo.currentText()
        msg_history = [{"role": m["role"], "content": m["content"]}
                       for m in self.history[:-1]]

        self.send_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)

        self._worker = ChatWorker(text, msg_history, configs, model)
        self._worker.token_signal.connect(self._on_token)
        self._worker.status_signal.connect(lambda s: ...)
        self._worker.done_signal.connect(self._on_done)
        self._worker.error_signal.connect(lambda e: self._update_last(f"❌ 错误: {e}"))
        self._worker.start()

    def _on_token(self, full_response):
        self._update_last(full_response)

    def _on_done(self):
        self.send_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)

    def _stop(self):
        if self._worker:
            self._worker.cancel()
        self._update_last(self.history[-1]["content"] + "\n\n⏹ 已停止")
        self.send_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)

    def _clear(self):
        self.history.clear()
        self.chat_list.clear()

    def _add_message(self, role, content):
        self.history.append({"role": role, "content": content})
        item = QListWidgetItem()
        bubble = ChatBubble(role, content)
        item.setSizeHint(bubble.sizeHint())
        self.chat_list.addItem(item)
        self.chat_list.setItemWidget(item, bubble)
        self.chat_list.scrollToBottom()

    def _update_last(self, content):
        if self.history:
            self.history[-1]["content"] = content
            last_row = self.chat_list.count() - 1
            if last_row >= 0:
                item = self.chat_list.item(last_row)
                bubble = ChatBubble(self.history[-1]["role"], content)
                item.setSizeHint(bubble.sizeHint())
                self.chat_list.setItemWidget(item, bubble)
                self.chat_list.scrollToBottom()

    def _get_configs(self):
        mgr = get_api_manager(self.user_id)
        configs = mgr.get_active()
        if configs:
            return configs
        return mgr.get_all()

    def refresh_all(self):
        self.model_combo.clear()
        mgr = APIConfigManager(user_id=self.user_id)
        for c in mgr.get_all():
            self.model_combo.addItem(c.name)
