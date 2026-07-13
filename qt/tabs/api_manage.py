from __future__ import annotations

import os
import subprocess
import time

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QLabel,
    QPushButton, QLineEdit, QTableWidget, QTableWidgetItem,
    QComboBox, QSpinBox, QTextEdit, QGroupBox, QGridLayout,
    QHeaderView, QMessageBox, QSizePolicy,
)
from PyQt5.QtCore import Qt, pyqtSignal

from app.settings import DB_PATH, get_api_manager
from app.application.api_config_service import (
    list_configs, add_config, remove_config, update_config,
    test_connection, diagnose_connection, get_choices,
)
from src.llm.config_manager import APIConfig
from src.llm.provider_registry import ProviderRegistry
from src.storage.user_manager import UserManager
from qt.workers.base_worker import AsyncWorker, StreamWorker, SyncWorker


class ApiManageTab(QWidget):
    """Tab 2: API 管理 - manage LLM API configurations."""

    configs_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.user_id = self._get_default_user_id()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setSpacing(12)
        self._content_layout.setContentsMargins(12, 12, 12, 12)

        self._build_sections()
        self._content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _get_default_user_id(self) -> str:
        user_mgr = UserManager(DB_PATH)
        return user_mgr.get_or_create_default_user()["user_id"]

    # ── Section builders ─────────────────────────────────

    def _build_sections(self):
        self._build_config_table()
        self._build_add_config()
        self._build_edit_config()
        self._build_delete_config()
        self._build_timeout_setting()
        self._build_diagnosis()
        self._build_local_api()
        self._build_provider_status()

    # ── Section 1: Config Table ──────────────────────────

    def _build_config_table(self):
        g = QGroupBox("API 配置列表")
        layout = QVBoxLayout(g)

        bar = QHBoxLayout()
        bar.addStretch()
        self.refresh_btn = QPushButton("🔄 刷新列表")
        bar.addWidget(self.refresh_btn)
        layout.addLayout(bar)

        self.api_table = QTableWidget(0, 4)
        self.api_table.setHorizontalHeaderLabels(["名称", "Base URL", "模型", "状态"])
        self.api_table.horizontalHeader().setStretchLastSection(True)
        self.api_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.api_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.api_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.api_table.setAlternatingRowColors(True)
        layout.addWidget(self.api_table)

        self._content_layout.addWidget(g)
        self.refresh_btn.clicked.connect(self._refresh_table)

    def _refresh_table(self):
        rows = list_configs(self.user_id)
        self.api_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self.api_table.setItem(r, c, QTableWidgetItem(str(val)))
        self.configs_changed.emit()

    # ── Section 2: Add Config ────────────────────────────

    def _build_add_config(self):
        g = QGroupBox("添加 API 配置")
        layout = QGridLayout(g)

        layout.addWidget(QLabel("名称:"), 0, 0)
        self.add_name = QLineEdit()
        self.add_name.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.add_name.setPlaceholderText("例如: DeepSeek 主用")
        layout.addWidget(self.add_name, 0, 1)

        layout.addWidget(QLabel("Base URL:"), 0, 2)
        self.add_url = QLineEdit()
        self.add_url.setPlaceholderText("https://api.deepseek.com")
        layout.addWidget(self.add_url, 0, 3)

        layout.addWidget(QLabel("API Key:"), 1, 0)
        self.add_key = QLineEdit()
        self.add_key.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.add_key, 1, 1, 1, 3)

        self.test_btn = QPushButton("🔍 测试连接并获取模型列表")
        layout.addWidget(self.test_btn, 2, 0, 1, 2)

        self.test_result = QLineEdit()
        self.test_result.setReadOnly(True)
        layout.addWidget(self.test_result, 2, 2, 1, 2)

        layout.addWidget(QLabel("选择模型:"), 3, 0)
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(200)
        layout.addWidget(self.model_combo, 3, 1)

        self.add_btn = QPushButton("➕ 添加配置")
        layout.addWidget(self.add_btn, 3, 2)

        self._content_layout.addWidget(g)

        self.test_btn.clicked.connect(self._test_connection)
        self.add_btn.clicked.connect(self._add_config)

    def _test_connection(self):
        name = self.add_name.text().strip()
        url = self.add_url.text().strip()
        key = self.add_key.text().strip()
        if not name or not url or not key:
            self.test_result.setText("请填写名称、URL 和 API Key")
            return
        self.test_btn.setEnabled(False)
        self.test_result.setText("⏳ 测试中...")
        self.model_combo.clear()
        self._worker = AsyncWorker(test_connection, name, url, key)
        self._worker.result_ready.connect(self._on_test_done)
        self._worker.error_occurred.connect(lambda e: self.test_result.setText(f"❌ {e}"))
        self._worker.finished.connect(lambda: self.test_btn.setEnabled(True))
        self._worker.start()

    def _on_test_done(self, result):
        msg, models = result
        self.test_result.setText(msg)
        self.model_combo.clear()
        if models:
            self.model_combo.addItems(models)
        else:
            self.model_combo.setEditable(True)
            self.model_combo.setPlaceholderText("手动输入模型名称")

    def _add_config(self):
        name = self.add_name.text().strip()
        url = self.add_url.text().strip()
        key = self.add_key.text().strip()
        model = self.model_combo.currentText().strip()
        if not model:
            model = self.model_combo.currentText().strip()
        msg, _ = add_config(self.user_id, name, url, key, model, model)
        QMessageBox.information(self, "操作结果", msg)
        self._refresh_table()

    # ── Section 3: Edit Config ───────────────────────────

    def _build_edit_config(self):
        g = QGroupBox("编辑 API 配置")
        layout = QGridLayout(g)

        layout.addWidget(QLabel("选择配置:"), 0, 0)
        self.edit_combo = QComboBox()
        layout.addWidget(self.edit_combo, 0, 1)

        layout.addWidget(QLabel("新模型名称:"), 0, 2)
        self.edit_model = QLineEdit()
        self.edit_model.setPlaceholderText("deepseek-chat")
        layout.addWidget(self.edit_model, 0, 3)

        self.edit_btn = QPushButton("🔄 更新模型")
        layout.addWidget(self.edit_btn, 1, 0)

        self.toggle_btn = QPushButton("🔁 切换启用/禁用")
        layout.addWidget(self.toggle_btn, 1, 1)

        self._content_layout.addWidget(g)

        self.edit_btn.clicked.connect(self._edit_config)
        self.toggle_btn.clicked.connect(self._toggle_config)

    def _refresh_edit_combo(self):
        self.edit_combo.clear()
        for label, name in get_choices(self.user_id):
            self.edit_combo.addItem(label, name)

    def _edit_config(self):
        name = self.edit_combo.currentData()
        new_model = self.edit_model.text().strip()
        if not name or not new_model:
            QMessageBox.warning(self, "提示", "请选择配置并输入新模型名称")
            return
        msg, _ = update_config(self.user_id, name, new_model)
        QMessageBox.information(self, "操作结果", msg)
        self._refresh_table()

    def _toggle_config(self):
        name = self.edit_combo.currentData()
        if not name:
            QMessageBox.warning(self, "提示", "请选择配置")
            return
        from app.application.api_config_service import (
            _toggle_api_active as toggle_api_active,
        )
        try:
            from app.settings import get_api_manager
            mgr = get_api_manager(self.user_id)
            cfg = mgr.get_by_name(name)
            if not cfg:
                QMessageBox.warning(self, "提示", "未找到配置")
                return
            new_active = not cfg.is_active
            updated = APIConfig(
                name=cfg.name, base_url=cfg.base_url, api_key=cfg.api_key,
                model=cfg.model, is_active=new_active, timeout=cfg.timeout,
            )
            mgr.update(name, updated)
            status = "启用" if new_active else "禁用"
            QMessageBox.information(self, "操作结果", f"✅ 已{status}: {name}")
            self._refresh_table()
        except Exception as e:
            QMessageBox.warning(self, "错误", str(e))

    # ── Section 4: Delete Config ─────────────────────────

    def _build_delete_config(self):
        g = QGroupBox("删除配置")
        layout = QHBoxLayout(g)
        self.delete_name = QLineEdit()
        self.delete_name.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.delete_name.setPlaceholderText("输入要删除的配置名称")
        self.delete_btn = QPushButton("🗑️ 删除")
        layout.addWidget(self.delete_name, 1)
        layout.addWidget(self.delete_btn)
        self._content_layout.addWidget(g)

        self.delete_btn.clicked.connect(self._delete_config)

    def _delete_config(self):
        name = self.delete_name.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "请输入要删除的配置名称")
            return
        reply = QMessageBox.question(
            self, "确认删除", f"确定要删除配置「{name}」吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        remove_config(self.user_id, name)
        self._refresh_table()
        self.delete_name.clear()

    # ── Section 5: Timeout Setting ───────────────────────

    def _build_timeout_setting(self):
        g = QGroupBox("LLM 超时设置")
        layout = QHBoxLayout(g)
        layout.addWidget(QLabel("单次 LLM 调用最大等待时间（秒）:"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(300, 7200)
        self.timeout_spin.setValue(1800)
        self.timeout_spin.setSingleStep(60)
        layout.addWidget(self.timeout_spin)
        self.save_timeout_btn = QPushButton("💾 保存超时")
        layout.addWidget(self.save_timeout_btn)
        layout.addStretch()
        self._content_layout.addWidget(g)

        self.save_timeout_btn.clicked.connect(self._save_timeout)

    def _save_timeout(self):
        try:
            mgr = get_api_manager(self.user_id)
            active = mgr.get_active()
            if not active:
                QMessageBox.warning(self, "提示", "没有可用的 API 配置")
                return
            cfg = active[0]
            timeout = self.timeout_spin.value()
            updated = APIConfig(
                name=cfg.name, base_url=cfg.base_url, api_key=cfg.api_key,
                model=cfg.model, is_active=cfg.is_active, timeout=timeout,
            )
            mgr.update(cfg.name, updated)
            QMessageBox.information(self, "操作结果", f"✅ 超时已设为 {timeout} 秒")
        except Exception as e:
            QMessageBox.warning(self, "错误", str(e))

    # ── Section 6: Connection Diagnosis ──────────────────

    def _build_diagnosis(self):
        g = QGroupBox("连接诊断")
        layout = QGridLayout(g)

        layout.addWidget(QLabel("诊断 URL:"), 0, 0)
        self.diag_url = QLineEdit()
        self.diag_url.setPlaceholderText("http://localhost:8000")
        layout.addWidget(self.diag_url, 0, 1)

        layout.addWidget(QLabel("API Key:"), 0, 2)
        self.diag_key = QLineEdit()
        self.diag_key.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.diag_key, 0, 3)

        self.diag_btn = QPushButton("🔬 开始诊断")
        layout.addWidget(self.diag_btn, 1, 0, 1, 4)

        self.diag_output = QTextEdit()
        self.diag_output.setReadOnly(True)
        self.diag_output.setMinimumHeight(200)
        layout.addWidget(self.diag_output, 2, 0, 1, 4)

        self._content_layout.addWidget(g)

        self.diag_btn.clicked.connect(self._run_diagnosis)

    def _run_diagnosis(self):
        url = self.diag_url.text().strip()
        key = self.diag_key.text().strip()
        if not url:
            QMessageBox.warning(self, "提示", "请输入诊断 URL")
            return
        self.diag_output.clear()
        self.diag_btn.setEnabled(False)
        self.diag_btn.setText("⏳ 诊断中...")
        worker = StreamWorker(diagnose_connection, url, key)
        worker.chunk_ready.connect(lambda t: self.diag_output.append(t))
        worker.finished.connect(lambda: self._diag_done())
        worker.start()
        self._current_diag_worker = worker

    def _diag_done(self):
        self.diag_btn.setEnabled(True)
        self.diag_btn.setText("🔬 开始诊断")

    # ── Section 7: Local API Management ──────────────────

    def _build_local_api(self):
        g = QGroupBox("本地大模型 API")
        layout = QHBoxLayout(g)
        self.start_api_btn = QPushButton("▶️ 启动 / 重启大模型 API")
        self.api_status_btn = QPushButton("🔍 检查 API 状态")
        layout.addWidget(self.start_api_btn)
        layout.addWidget(self.api_status_btn)
        layout.addStretch()
        self._content_layout.addWidget(g)

        self.api_control_msg = QTextEdit()
        self.api_control_msg.setReadOnly(True)
        self.api_control_msg.setMaximumHeight(120)
        self._content_layout.addWidget(self.api_control_msg)

        self.start_api_btn.clicked.connect(self._start_api)
        self.api_status_btn.clicked.connect(self._check_api)

    def _start_api(self):
        self._worker = SyncWorker(self._do_start_api)
        self._worker.result_ready.connect(lambda msg: self.api_control_msg.setText(msg))
        self._worker.error_occurred.connect(lambda e: self.api_control_msg.setText(f"❌ {e}"))
        self.api_control_msg.setText("⏳ 执行中...")
        self._worker.start()

    def _do_start_api(self) -> str:
        pm2 = "/home/user/miniconda3/envs/swift/bin/pm2"
        cwd = "/home/user/公共的/dutianbo/PatentPreOne"
        lines = []
        try:
            r = subprocess.run([pm2, "list"], capture_output=True, text=True, timeout=10)
            if "swift-api" in r.stdout and "online" in r.stdout:
                r2 = subprocess.run([pm2, "restart", "swift-api"], capture_output=True, text=True, timeout=30)
                if r2.returncode != 0:
                    lines.append(f"⚠️ PM2 restart failed:\n{r2.stderr}")
                else:
                    lines.append("✅ Swift API 已重启")
            else:
                lines.append("🔄 正在启动 Swift API...")
                subprocess.run([pm2, "delete", "swift-api"], capture_output=True, text=True, timeout=10)
                subprocess.Popen(
                    [pm2, "start", "ecosystem.config.js", "--only", "swift-api"],
                    cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                lines.append("⏳ 等待模型加载...")
                time.sleep(3)
            deadline = time.time() + 120
            while time.time() < deadline:
                try:
                    r = subprocess.run(
                        ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                         "http://127.0.0.1:8000/v1/models"],
                        capture_output=True, text=True, timeout=5,
                    )
                    if r.stdout.strip() == "200":
                        lines.append("✅ API 就绪 (port 8000)")
                        break
                except Exception:
                    pass
                time.sleep(3)
            else:
                lines.append("❌ API 未在 120 秒内就绪")
            return "\n".join(lines)
        except Exception as e:
            return f"❌ 执行出错: {str(e)}"

    def _check_api(self):
        self._worker = SyncWorker(self._do_check_api)
        self._worker.result_ready.connect(lambda msg: self.api_control_msg.setText(msg))
        self._worker.error_occurred.connect(lambda e: self.api_control_msg.setText(f"❌ {e}"))
        self.api_control_msg.setText("⏳ 检查中...")
        self._worker.start()

    def _do_check_api(self) -> str:
        pm2 = "/home/user/miniconda3/envs/swift/bin/pm2"
        lines = []
        try:
            r = subprocess.run([pm2, "list"], capture_output=True, text=True, timeout=10)
            if "swift-api" in r.stdout:
                if "online" in r.stdout:
                    lines.append("✅ PM2 中 Swift API 状态: online")
                elif "stopped" in r.stdout:
                    lines.append("⛔ PM2 中 Swift API 状态: stopped")
                else:
                    lines.append(f"⚠️ Swift API 状态未知:\n{r.stdout}")
            else:
                lines.append("❌ PM2 中未找到 swift-api")
            r2 = subprocess.run(
                ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                 "http://127.0.0.1:8000/v1/models"],
                capture_output=True, text=True, timeout=5,
            )
            if r2.stdout.strip() == "200":
                lines.append("✅ HTTP 端口 8000 响应正常")
            else:
                lines.append(f"❌ HTTP 端口 8000 无响应 (HTTP {r2.stdout})")
            return "\n".join(lines)
        except Exception as e:
            return f"❌ 检查出错: {str(e)}"

    # ── Section 8: Provider Status ───────────────────────

    def _build_provider_status(self):
        g = QGroupBox("系统提供商状态")
        layout = QVBoxLayout(g)

        bar = QHBoxLayout()
        self.test_providers_btn = QPushButton("🔄 测试所有提供商")
        bar.addWidget(self.test_providers_btn)
        bar.addStretch()
        layout.addLayout(bar)

        self.provider_output = QTextEdit()
        self.provider_output.setReadOnly(True)
        self.provider_output.setMinimumHeight(150)
        layout.addWidget(self.provider_output)

        self._content_layout.addWidget(g)

        self.test_providers_btn.clicked.connect(self._test_providers)

    def _test_providers(self):
        self._worker = SyncWorker(self._do_test_providers)
        self._worker.result_ready.connect(lambda msg: self.provider_output.setHtml(msg))
        self._worker.error_occurred.connect(lambda e: self.provider_output.setPlainText(f"❌ {e}"))
        self.test_providers_btn.setText("⏳ 测试中...")
        self.test_providers_btn.setEnabled(False)
        self._worker.finished.connect(lambda: self._provider_done())
        self._worker.start()

    def _provider_done(self):
        self.test_providers_btn.setText("🔄 测试所有提供商")
        self.test_providers_btn.setEnabled(True)

    def _do_test_providers(self) -> str:
        import asyncio
        registry = ProviderRegistry.from_env()
        providers = registry.get_all()
        rows_html = ""
        for p in providers:
            ok, msg = asyncio.run(registry.test_provider(p))
            icon = "✅" if ok else "❌"
            color = "green" if ok else "red"
            model = p.default_model
            rows_html += f"<tr><td style='padding:4px 8px;border:1px solid #ddd;'>{p.name}</td>" \
                         f"<td style='padding:4px 8px;border:1px solid #ddd;color:{color}'>{icon} {msg[:60]}</td>" \
                         f"<td style='padding:4px 8px;border:1px solid #ddd;'>{model}</td></tr>"
        if not rows_html:
            return "<p style='color:gray;'>未检测到提供商</p>"
        return f"""
        <table style="width:100%;border-collapse:collapse;font-size:14px;font-family:sans-serif;">
        <tr style="background:#f5f5f5;font-weight:bold;">
            <td style="padding:6px 8px;border:1px solid #ddd;">提供商</td>
            <td style="padding:6px 8px;border:1px solid #ddd;">状态</td>
            <td style="padding:6px 8px;border:1px solid #ddd;">模型</td>
        </tr>
        {rows_html}
        </table>
        """

    # ── Public refresh helper ────────────────────────────

    def refresh_all(self):
        self._refresh_table()
        self._refresh_edit_combo()
