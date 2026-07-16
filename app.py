import asyncio
import logging
import os
import re
import shutil
import tempfile
import json
import time
import traceback
from typing import Optional

logger = logging.getLogger("app.exam")

import gradio as gr

from src.llm.client import LLMManager
from src.llm.config_manager import APIConfig
from src.llm.provider_registry import ProviderRegistry
from src.parser.patent_parser import PatentParser, PatentDocument, ReferenceDocument
from src.pipeline.orchestrator import PatentExamPipeline
from src.pipeline.state import PipelineState, ExamResult
from src.formality.checker import check_patent as check_formality
from src.formality.report import format_report as format_formality_report
from src.formality.report import format_summary as format_formality_summary
from src.formality.report import save_report as save_formality_report
from src.formality.pdf_extractor import render_pdf_pages_html
from src.proofreading.engine import run_proofreading
from src.proofreading.report import serialize_report as serialize_proofreading_report
from src.agents.quick_compare import QuickNoveltyAgent, QuickInventiveStepAgent
from src.chat.engine import ChatEngine
from src.case_manager.db import CaseRepo
from src.case_manager.preview import preview_doc, preview_pdf
from src.annotation.db import AnnotationRepo, ISSUE_TYPE_PREFIXED, ISSUE_TYPE_GROUPS

from src.domain import ApplicationFileSet, FILE_TYPE_DEFINITIONS, FILE_TYPE_KEYS, FILE_TYPE_DISPLAY

from app.settings import storage, user_manager, app_manager, knowledge_base, _USER_CACHE, get_api_manager, ensure_api_configs
from app.application.report_service import load_history, view_task, delete_task
from app.application.api_config_service import list_configs as list_api_configs
from app.application.api_config_service import add_config as add_api_config
from app.application.api_config_service import remove_config as remove_api_config
from app.application.api_config_service import update_config as update_api_config
from app.application.api_config_service import test_connection, diagnose_connection, get_choices as get_api_choices

# AI 对话取消事件（模块级别，跨事件通信用）
_chat_cancel_event: asyncio.Event | None = None

def _chat_stop():
    global _chat_cancel_event
    if _chat_cancel_event and not _chat_cancel_event.is_set():
        _chat_cancel_event.set()

# Mark orphaned running tasks as failed (server restart)
try:
    import sqlite3
    with sqlite3.connect(storage.db_path) as conn:
        rows = conn.execute("SELECT task_id FROM tasks WHERE status='running'").fetchall()
        for (task_id,) in rows:
            storage.fail_task(task_id, "❌ 服务器重启导致审查中断")
        if rows:
            print(f"Startup: marked {len(rows)} orphaned running task(s) as failed")
except Exception as e:
    print(f"Startup task cleanup error: {e}")


# ============================================================
# Step Timeline Helper

ALL_STEPS = ["权利要求解析", "说明书压缩", "新颖性", "创造性", "充分公开", "保护客体", "实用性", "清楚/支持"]

def render_step_timeline(current: str, completed: set, step_timings: dict[str, float] | None = None) -> str:
    nodes = ""
    for i, step in enumerate(ALL_STEPS):
        if step in completed:
            cls, icon = "completed", "✓"
        elif step == current:
            cls, icon = "active", "●"
        else:
            cls, icon = "pending", "○"
        duration = ""
        if step_timings and step in step_timings:
            t = step_timings[step]
            duration = f"""<span class="tl-duration">{t:.1f}s</span>"""
        nodes += f"""<div class="tl-node {cls}"><div class="tl-circle">{icon}</div><div class="tl-label">{step}{duration}</div></div>"""
        if i < len(ALL_STEPS) - 1:
            nodes += """<div class="tl-connector"></div>"""
    return f"""<div class="tl-wrap">{nodes}</div>"""


# ============================================================
# Custom CSS

CUSTOM_CSS = """
#login_section {
    max-width: 420px !important;
    margin: 60px auto !important;
    background: white !important;
    border-radius: 12px !important;
    box-shadow: 0 2px 20px rgba(0,0,0,0.08) !important;
    padding: 32px 28px !important;
}
.login-brand {
    text-align: center;
    margin-bottom: 8px;
}
.login-brand h1 {
    font-size: 22px !important;
    margin: 0 0 4px 0 !important;
}
.login-brand .login-subtitle {
    color: #888;
    font-size: 14px;
    margin: 0;
}
#login_section .tabs {
    display: flex !important;
    justify-content: center;
    margin-bottom: 16px;
}
#login_section .tabs label {
    flex: 1;
    text-align: center;
    padding: 8px !important;
    border-radius: 6px !important;
    cursor: pointer;
}
.social-divider {
    text-align: center;
    color: #aaa;
    margin: 16px 0;
    font-size: 13px;
}
#live_output {
    resize: vertical;
    overflow: auto;
    min-height: 200px;
}
#report_display {
    resize: vertical;
    overflow: auto;
    min-height: 200px;
}

/* Remove blue borders from main content area */
#main_content, #main_content > div, #main_content .block, #main_content .tabitem {
    border: none !important;
    box-shadow: none !important;
    outline: none !important;
}

/* 隐藏 Gradio 全局 processing 指示器 */
[class*="progress"],
[class*="runtime"],
[class*="processing"],
.loading {
    display: none !important;
}

/* 步骤进度轴 */
.tl-wrap {
    display: flex; align-items: center; justify-content: space-between;
    padding: 16px 8px; margin: 8px 0;
    background: #f8f9fa; border-radius: 8px;
    border: 1px solid #e9ecef; overflow-x: auto;
}
.tl-node {
    display: flex; flex-direction: column; align-items: center;
    min-width: 70px; flex-shrink: 0;
}
.tl-circle {
    width: 32px; height: 32px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 14px; font-weight: bold; margin-bottom: 4px;
    transition: all 0.3s ease;
}
.tl-node.completed .tl-circle {
    background: #28a745; color: white; box-shadow: 0 0 0 2px #28a74540;
}
.tl-node.active .tl-circle {
    background: #1a73e8; color: white;
    box-shadow: 0 0 0 4px #1a73e840;
    animation: tl-pulse 1.5s ease-in-out infinite;
}
.tl-node.pending .tl-circle {
    background: #e9ecef; color: #adb5bd;
}
.tl-label {
    font-size: 11px; color: #495057; text-align: center;
    white-space: nowrap; line-height: 1.2;
}
.tl-duration {
    display: block; font-size: 9px; color: #6c757d;
    font-weight: 400; margin-top: 1px;
}
.tl-node.completed .tl-label { color: #28a745; font-weight: 600; }
.tl-node.active .tl-label { color: #1a73e8; font-weight: 600; }
.tl-connector {
    height: 2px; flex: 1; min-width: 12px;
    background: #dee2e6; margin: 0 2px; align-self: flex-start; margin-top: 15px;
}
.tl-node.completed + .tl-connector { background: #28a745; }
@keyframes tl-pulse {
    0%, 100% { box-shadow: 0 0 0 4px #1a73e840; }
    50% { box-shadow: 0 0 0 8px #1a73e820; }
}
#formality-pdf-viewer {
    border: 1px solid #e0e0e0;
    border-radius: 8px;
    background: #fafafa;
}
#formality-left-col, #formality-right-col {
    height: calc(100vh - 260px) !important;
    overflow-y: auto !important;
}
#formality-left-col {
    overflow-x: hidden;
}
.formality-proof-link:hover {
    opacity: 0.85;
}
#formality-pdf-viewer [id^="formality-page-"]:target {
    box-shadow: 0 0 0 4px #ff9800;
    border-radius: 4px;
    transition: box-shadow 0.3s;
}
#formality-proof-table {
    min-height: 200px;
}
#formality-proof-table table {
    font-size: 13px;
}
#formality-proof-table td, #formality-proof-table th {
    white-space: normal !important;
    word-break: break-word;
}
#formality-right-col {
    flex-wrap: nowrap !important;
}
#formality-diag {
    margin: 8px 0;
    padding: 8px 12px;
    background: #f0f7ff;
    border-radius: 6px;
    border: 1px solid #cce5ff;
    font-size: 13px;
    color: #1a73e8;
    width: 100%;
    box-sizing: border-box;
}

#chat-tab .chatbot-container {
    min-height: 400px;
}
#chat-tab textarea {
    min-height: 60px;
}
"""


# ============================================================
# Login / Register

def do_login(username: str, password: str, remember_me: bool):
    user = user_manager.login(username, password)
    if user is None:
        return (
            gr.update(),
            gr.update(),
            "❌ 用户名或密码错误",
            gr.update(value=[]),
            gr.update(value=[]),
            gr.update(value=[]),
            gr.update(choices=[], value=None),
            None,
            "",
        )
    _USER_CACHE[user["user_id"]] = user
    ensure_api_configs(user["user_id"])
    api_list = list_api_configs(user["user_id"])
    history = load_history(user["user_id"])
    app_list = load_app_list_fn(user["user_id"])
    all_apps = app_manager.list_by_user(user["user_id"])
    app_choices = [f"{a['app_id']} | {a['patent_title'] or '无标题'} | {a['applicant_name'] or '-'}" for a in all_apps]
    days = 30 if remember_me else 1
    session_token = user_manager.create_session(user["user_id"], days=days)
    _USER_CACHE[user["user_id"]] = {**user, "_session_token": session_token}
    return (
        gr.update(visible=False),
        gr.update(visible=True),
        f"✅ 欢迎, {user['username']}!",
        gr.update(value=api_list),
        gr.update(value=history),
        gr.update(value=app_list),
        gr.update(choices=app_choices, value=None),
        user,
        {"is_logged_in": True, "token": session_token, "username": user["username"]},
    )


def do_register(username: str, password: str, confirm: str):
    if not username or not password:
        return "❌ 用户名和密码不能为空"
    if password != confirm:
        return "❌ 两次密码输入不一致"
    try:
        user_manager.register(username, password)
        return "✅ 注册成功，请登录"
    except ValueError as e:
        return f"❌ {e}"


def do_logout(user_id_state: str):
    cached = _USER_CACHE.pop(user_id_state, None)
    if cached and isinstance(cached, dict):
        token = cached.get("_session_token")
        if token:
            user_manager.delete_session(token)
    return (
        gr.update(visible=True),
        gr.update(visible=False),
        "",
        gr.update(value=[]),
        gr.update(value=[]),
        gr.update(value=[]),
        gr.update(choices=[], value=None),
        "",
        "等待开始...",
    )


def _app_has_files(a: dict) -> bool:
    file_set = a.get("file_set", ApplicationFileSet())
    if file_set.files:
        return True
    filepath = a.get("patent_file_path", "")
    if filepath and os.path.isfile(filepath):
        return True
    return False


def _app_choice_str(a: dict) -> str:
    file_set = a.get("file_set", ApplicationFileSet())
    if file_set.files:
        f_summary = file_set.display_summary()
    else:
        f_path = a.get("patent_file_path", "")
        f_summary = os.path.basename(f_path) if f_path else "无文件"
    return f"{a['app_id']} | {a['patent_title'] or '无标题'} | {a['applicant_name'] or '-'} [{f_summary}]"


def auto_login_fn(browser_data):
    user = None
    token = None
    if browser_data and browser_data.get("token"):
        user = user_manager.validate_session(browser_data["token"])
        token = browser_data["token"]
    if not user:
        user = user_manager.get_or_create_default_user()
        token = user_manager.create_session(user["user_id"], days=365)
    _USER_CACHE[user["user_id"]] = {**user, "_session_token": token}
    ensure_api_configs(user["user_id"])
    api_list = list_api_configs(user["user_id"])
    history = load_history(user["user_id"])
    app_list = load_app_list_fn(user["user_id"])
    all_apps = app_manager.list_by_user(user["user_id"])
    app_choices = [_app_choice_str(a) for a in all_apps if _app_has_files(a)]
    return (
        gr.update(value=api_list),
        gr.update(value=history),
        gr.update(value=app_list),
        gr.update(choices=app_choices, value=None),
        user,
        {"is_logged_in": True, "token": token, "username": user["username"]},
    )


# ============================================================
# Tab 2: 专利审查
# ============================================================
class ExamSession:
    def __init__(self):
        self.pipeline: Optional[PatentExamPipeline] = None
        self.state: Optional[PipelineState] = None
        self.patent: Optional[PatentDocument] = None
        self.references: list[ReferenceDocument] = []
        self.temp_files: list[str] = []
        self.app_id: str = ""


session = ExamSession()


# ============================================================
# Application Management helpers

def load_app_list_fn(user_id: str) -> list[list]:
    apps = app_manager.list_by_user(user_id)
    rows = []
    for a in apps:
        if not _app_has_files(a):
            continue
        file_set = a.get("file_set", ApplicationFileSet())
        file_summary = file_set.display_summary() if file_set.files else (a["patent_filename"] or "-")
        rows.append([
            a["app_id"][:8] + "...",
            a["patent_title"] or "-",
            a["applicant_name"] or "-",
            file_summary,
            a["created_at"],
        ])
    return rows


def search_apps_fn(user_id: str, keyword: str) -> list[list]:
    apps = app_manager.search(user_id, keyword) if keyword.strip() else app_manager.list_by_user(user_id)
    rows = []
    for a in apps:
        if not _app_has_files(a):
            continue
        file_set = a.get("file_set", ApplicationFileSet())
        file_summary = file_set.display_summary() if file_set.files else (a["patent_filename"] or "-")
        rows.append([
            a["app_id"],
            a["patent_title"] or "-",
            a["applicant_name"] or "-",
            file_summary,
            a["created_at"],
        ])
    return rows


def create_app_fn(user_id: str, applicant_name: str, patent_title: str, **file_kwargs) -> str:
    from src.domain import FILE_TYPE_KEYS
    files = {}
    for type_key in FILE_TYPE_KEYS:
        fpath = _file_path(file_kwargs.get(type_key))
        if fpath is not None:
            files[type_key] = fpath
    if not files:
        return "❌ 请至少上传一个文件"
    try:
        app_id = app_manager.create(
            user_id=user_id,
            applicant_name=applicant_name,
            patent_title=patent_title,
            files=files,
        )
        return f"✅ 申请已创建 (ID: {app_id[:8]}...)"
    except Exception as e:
        return f"❌ 创建失败: {str(e)}"


def delete_app_fn(user_id: str, app_id_full: str):
    app_id = app_id_full.split("...")[0] if "..." in app_id_full else app_id_full
    app = app_manager.get(app_id)
    if app is None or app["user_id"] != user_id:
        return load_app_list_fn(user_id), "❌ 申请不存在或无权操作"
    app_manager.delete(app_id)
    return load_app_list_fn(user_id), f"✅ 已删除: {app_id[:8]}..."


# ============================================================
# Examination helpers (select patent from app library)

def set_patent_from_app(app_id: str, user_id: str) -> str:
    app = app_manager.get(app_id)
    if app is None:
        return "❌ 申请不存在"

    file_set = app.get("file_set", ApplicationFileSet())
    if file_set.files:
        file_paths = file_set.get_file_paths()
        try:
            session.patent = PatentParser.parse_fileset(file_paths)
            session.app_id = app_id
            types_display = file_set.display_summary()
            return f"✅ 已加载 ({len(file_paths)} 个文件): [{types_display}]\n{session.patent.summary()}"
        except Exception as e:
            return f"❌ 解析失败: {str(e)}"

    filepath = app.get("patent_file_path", "")
    if not filepath or not os.path.isfile(filepath):
        return "❌ 申请关联文件不存在"
    try:
        session.patent = PatentParser.parse(filepath)
        session.app_id = app_id
        return f"✅ 已加载: {session.patent.summary()}"
    except Exception as e:
        return f"❌ 解析失败: {str(e)}"


def get_app_search_choices(user_id: str) -> list[str]:
    apps = app_manager.list_by_user(user_id, limit=50)
    return [_app_choice_str(a) for a in apps if _app_has_files(a)]


# ============================================================
# Examination session
# ============================================================
def _file_path(file_obj) -> str | None:
    if file_obj is None:
        return None
    if isinstance(file_obj, str):
        return file_obj
    return getattr(file_obj, "name", None) or str(file_obj)


def parse_patent_file(file_obj) -> str:
    fpath = _file_path(file_obj)
    if fpath is None:
        return "请上传专利文件"
    try:
        session.patent = PatentParser.parse(fpath)
        return f"✅ 解析成功\n{session.patent.summary()}"
    except Exception as e:
        return f"❌ 解析失败: {str(e)}"


def add_reference_file(file_obj, for_novelty, for_inventive) -> str:
    fpath = _file_path(file_obj)
    if fpath is None:
        return "请选择对比文件"
    try:
        doc = PatentParser.parse_reference(fpath)
        doc.for_novelty = for_novelty
        doc.for_inventive = for_inventive
        session.references.append(doc)
        return (
            f"✅ 已添加: {doc.filename}\n"
            f"   新颖性: {'✓' if for_novelty else '✗'}, "
            f"创造性: {'✓' if for_inventive else '✗'}"
        )
    except Exception as e:
        return f"❌ 解析失败: {str(e)}"


def get_reference_table() -> list[list]:
    rows = []
    for r in session.references:
        rows.append([
            r.filename,
            "✓" if r.for_novelty else "",
            "✓" if r.for_inventive else "",
        ])
    return rows


def clear_references() -> str:
    session.references.clear()
    return "✅ 已清空所有对比文件"


async def _run_exam_core(patent, references, model_name, user_id, task_id,
                         step_selection: Optional[set[str]] = None,
                         saved_state: Optional[PipelineState] = None,
                         progress=gr.Progress()):
    mgr = get_api_manager(user_id)
    step_selection = step_selection or {"contrast", "sufficiency", "subject_utility", "clarity"}

    # LLM 健康检查：快速试探模型是否可用，避免无谓等待
    health_msg = "⏳ 正在检测 LLM 模型状态..."
    yield health_msg, health_msg, None, None, render_step_timeline("", set())
    import httpx
    from openai import AsyncOpenAI
    configs = mgr.get_active()
    if configs:
        cfg = configs[0]
        base_url = cfg.base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        probe = AsyncOpenAI(
            base_url=base_url,
            api_key=cfg.api_key or "sk-placeholder",
            timeout=httpx.Timeout(connect=10, read=60, write=10, pool=10),
        )
        try:
            await asyncio.wait_for(
                probe.chat.completions.create(
                    model=cfg.model,
                    messages=[{"role": "user", "content": "OK"}],
                    max_tokens=5,
                ),
                timeout=60,
            )
            ok_msg = "✅ LLM 模型状态正常"
            yield ok_msg, ok_msg, None, None, render_step_timeline("", set())
        except asyncio.TimeoutError:
            msg = "❌ 模型健康检查失败（60s 无响应），请前往「API 管理」重启大模型 API"
            yield msg, msg, None, None, render_step_timeline("", set())
            return
        except Exception as e:
            tb = traceback.format_exc()
            msg = f"❌ 模型不可用，请检查 API 状态:\n\n{tb}"
            yield msg, msg, None, None, render_step_timeline("", set())
            return

    active_configs = mgr.get_active()
    llm_timeout = active_configs[0].timeout if active_configs else 1800
    llm_manager = LLMManager(active_configs)
    pipeline = PatentExamPipeline(llm_manager, knowledge_base)

    event_queue: asyncio.Queue = asyncio.Queue()

    def on_progress(name, percent, elapsed):
        all_step_names = ALL_STEPS
        idx = all_step_names.index(name) if name in all_step_names else 0
        total = len(all_step_names)
        completed_count = idx
        if completed_count > 0:
            avg = elapsed / completed_count
            remaining = avg * (total - idx - 1)
            desc = f"正在审查: {name} ({elapsed:.0f}s 已用, 预估剩余 ~{remaining:.0f}s)"
        else:
            desc = f"正在审查: {name} ({elapsed:.0f}s 已用)"
        progress((idx + 1) / total, desc=desc)

    def on_phase(name, phase):
        event_queue.put_nowait(("phase", name, phase))

    def on_token(name, token):
        event_queue.put_nowait(("token", name, token))

    pipeline.on_progress = on_progress
    pipeline.on_phase = on_phase
    pipeline.on_token = on_token

    live_lines = []
    token_buffer = ""
    current_name = ""
    completed_steps = set()
    last_yield = 0.0
    pipeline_state = None

    def flush_live() -> str:
        return "\n".join(live_lines[-40:])

    def _tl():
        timings = pipeline_state.step_timings if pipeline_state else None
        return render_step_timeline(current_name, completed_steps, timings)

    def _on_state_save(state: PipelineState):
        try:
            storage.save_pipeline_state(task_id, json.dumps(state.to_dict(), ensure_ascii=False))
        except Exception as e:
            logger.error("Failed to save pipeline state: %s", e)
    pipeline.on_state_save = _on_state_save

    async def run_pipeline():
        nonlocal pipeline_state
        try:
            pipeline_state = await pipeline.run(
                patent=patent,
                references=references,
                model_name=model_name if model_name and model_name != "默认" else None,
                llm_timeout=llm_timeout,
                step_selection=step_selection,
                saved_state=saved_state,
            )
            await event_queue.put(("done", pipeline_state))

            # 持久化：即使页面刷新也保存结果
            try:
                # Save final state
                _on_state_save(pipeline_state)

                html_report = generate_html_report(pipeline_state)
                md_report = generate_markdown_report(pipeline_state)
                report_path = os.path.join(tempfile.gettempdir(), "patent_exam_report.html")
                with open(report_path, "w", encoding="utf-8") as f:
                    f.write(html_report)
                results_dict = pipeline_state.to_report_dict()
                results_list = [
                    {
                        "name": r["name"],
                        "status": r["status"],
                        "passed": r["status"] == "合规",
                        "summary": f"{r['status']}: {r['reason'][:100]}" if r["reason"] else r["status"],
                    }
                    for r in results_dict["results"]
                ]
                storage.complete_task(task_id, results_list, html_report, md_report)
            except Exception as e:
                tb = traceback.format_exc()
                storage.fail_task(task_id, f"{str(e)}\n{tb}")

        except Exception as e:
            tb = traceback.format_exc()
            await event_queue.put(("error", f"{str(e)}\n\n```\n{tb}\n```"))
            storage.fail_task(task_id, str(e))

    pipeline_task = asyncio.create_task(run_pipeline())
    pipeline_start = time.time()

    async def heartbeat_loop():
        try:
            while not pipeline_task.done():
                await asyncio.sleep(5)
                await event_queue.put(("elapsed",))
        except asyncio.CancelledError:
            pass

    heartbeat_task = asyncio.create_task(heartbeat_loop())

    try:
        while True:
            item = await event_queue.get()

            if item[0] == "phase":
                _, name, phase = item
                if name != current_name:
                    if current_name:
                        completed_steps.add(current_name)
                    current_name = name
                    live_lines.append(f"---\n## 🔍 审查: {name}")
                live_lines.append(f"- ⏳ {phase}")
                now = time.time()
                if "审查完成" in phase:
                    completed_steps.add(name)
                if now - last_yield > 0.15 or "审查完成" in phase:
                    elapsed = time.time() - pipeline_start
                    yield f"⏳ 正在审查: {name}（已运行 {elapsed:.0f}s）", flush_live(), None, None, _tl()
                    last_yield = now

            elif item[0] == "token":
                _, name, token = item
                token_buffer += token
                if current_name != name:
                    if current_name:
                        completed_steps.add(current_name)
                    current_name = name
                    live_lines.append(f"---\n## 🔍 审查: {name}")
                now = time.time()
                # Batch tokens: flush on newline, or >=20 chars, or every 2s with >=3 chars
                if "\n" in token_buffer or len(token_buffer) >= 20 or (now - last_yield > 2.0 and len(token_buffer) >= 3):
                    display = ''.join(c for c in token_buffer if c.isprintable() or c in '\n\r\t')
                    display = display.replace('\u200b', '').replace('\ufeff', '')
                    display = display.replace("\n", "\n  ")
                    live_lines.append(f"📝 {display}")
                    token_buffer = ""
                    elapsed = time.time() - pipeline_start
                    yield f"⏳ LLM 响应中... {name}（已运行 {elapsed:.0f}s）", flush_live(), None, None, _tl()
                    last_yield = now

            elif item[0] == "elapsed":
                if current_name:
                    elapsed = time.time() - pipeline_start
                    yield f"⏳ 正在审查: {current_name}（已运行 {elapsed:.0f}s）", flush_live(), None, None, _tl()

            elif item[0] == "done":
                _, state = item
                if current_name:
                    completed_steps.add(current_name)
                if token_buffer.strip():
                    live_lines.append(f"📝 `{token_buffer}`")
                token_buffer = ""

                # 生成时序摘要
                timings = state.step_timings
                if timings:
                    live_lines.append("---\n## ⏱ 审查耗时")
                    total = 0
                    for step in ALL_STEPS:
                        t = timings.get(step)
                        if t is not None:
                            total += t
                            live_lines.append(f"- {step}: {t:.1f}s")
                        else:
                            live_lines.append(f"- {step}: —")
                    live_lines.append(f"**总耗时: {total:.1f}s**")

                full_log = "\n".join(live_lines[-200:])
                storage.update_live_output(task_id, full_log)

                report_path = os.path.join(tempfile.gettempdir(), "patent_exam_report.html")
                if os.path.exists(report_path):
                    yield "✅ 审查完成!", flush_live(), report_path, None, _tl()
                else:
                    yield "✅ 审查完成!", flush_live(), None, None, _tl()
                break

            elif item[0] == "error":
                _, msg = item
                if current_name:
                    completed_steps.add(current_name)
                if token_buffer.strip():
                    live_lines.append(f"📝 `{token_buffer}`")
                err_elapsed = time.time() - pipeline_start
                suggestions = (
                    "\n\n💡 排查建议：\n"
                    "   1. 查看监控: bash monitor_llm.sh watch\n"
                    "   2. 重启模型: pm2 restart swift-api\n"
                    "   3. 查看日志: pm2 logs swift-api --lines 20\n"
                    "   4. 在「API 管理」标签页点击「重启大模型 API」按钮"
                )
                display_msg = f"❌ 审查失败（已运行 {err_elapsed:.0f}s）:\n{msg}{suggestions}"
                live_lines.append(display_msg)
                full_log = "\n".join(live_lines[-200:])
                storage.update_live_output(task_id, full_log)
                yield f"❌ 审查失败: {display_msg}", flush_live(), None, None, _tl()
                break
    finally:
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass


async def run_examination(patent_file, ref_file, model_name, user_id: str,
                          step_selection: Optional[set[str]] = None,
                          saved_state: Optional[PipelineState] = None,
                          task_id: Optional[str] = None,
                          progress=gr.Progress()):
    if session.patent is None:
        yield "请先上传并解析专利文件", "等待开始...", None, None, render_step_timeline("", set())
        return

    # Only check references/patent_file for new runs, not resume
    if saved_state is None:
        if ref_file is not None:
            fpath = _file_path(ref_file)
            fname = os.path.basename(fpath) if fpath else "未知文件"
            msg = f"⚠️ 对比文件「{fname}」已上传，请先点击「添加对比文件」按钮"
            yield msg, msg, None, None, render_step_timeline("", set())
            return

        if not session.references:
            msg = "⚠️ 请先上传并添加至少一份对比文件"
            yield msg, msg, None, None, render_step_timeline("", set())
            return

    try:
        if task_id is None:
            task_id = storage.create_task(
                patent_name=session.patent.title or session.patent.filename,
                patent_filename=session.patent.filename,
                model_name=model_name or "",
                user_id=user_id,
                app_id=session.app_id,
            )

        async for val in _run_exam_core(session.patent, session.references, model_name, user_id,
                                         task_id, step_selection=step_selection,
                                         saved_state=saved_state, progress=progress):
            yield val

    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"❌ 启动失败: {str(e)}\n\n```\n{tb}\n```"
        yield err_msg, err_msg, None, None, render_step_timeline("", set())


# ============================================================
# Retry / Re-examine (from Reports tab)
# ============================================================
async def retry_task_fn(task_id: str, model_name: str, user_id: str,
                        selected_types: Optional[list[str]] = None,
                        progress=gr.Progress()):
    if not task_id or not model_name:
        yield "请选择任务和模型", "", None, None, render_step_timeline("", set())
        return

    task = storage.get_task(task_id)
    if task is None:
        yield "❌ 任务不存在", "", None, None, render_step_timeline("", set())
        return

    if task["user_id"] != user_id:
        yield "❌ 无权操作此任务", "", None, None, render_step_timeline("", set())
        return

    # Find patent file path from application
    app_id = task.get("app_id", "") or ""
    patent = None

    if app_id:
        app = app_manager.get(app_id)
        if app:
            file_set = app.get("file_set", ApplicationFileSet())
            if file_set.files:
                if selected_types:
                    file_set = file_set.filter(selected_types)
                file_paths = file_set.get_file_paths()
                if file_paths:
                    try:
                        patent = PatentParser.parse_fileset(file_paths)
                    except Exception as e:
                        yield f"❌ 文件解析失败: {str(e)}", "", None, None, render_step_timeline("", set())
                        return
            else:
                filepath = app.get("patent_file_path", "") or ""
                if filepath and os.path.isfile(filepath):
                    try:
                        patent = PatentParser.parse(filepath)
                    except Exception as e:
                        yield f"❌ 文件解析失败: {str(e)}", "", None, None, render_step_timeline("", set())
                        return

    if patent is None:
        yield "❌ 无法找到原始专利文件。请前往「专利审查」标签页手动上传后重新审查。", "", None, None, render_step_timeline("", set())
        return

    # Load saved references
    refs_data = json.loads(task.get("references_json") or "[]")
    references = [
        ReferenceDocument(
            filename=r["filename"], raw_text=r["raw_text"],
            title=r.get("title", ""),
            for_novelty=r.get("for_novelty", False),
            for_inventive=r.get("for_inventive", False),
        )
        for r in refs_data
    ]

    try:
        new_task_id = storage.create_task(
            patent_name=patent.title or patent.filename,
            patent_filename=patent.filename,
            model_name=model_name,
            user_id=user_id,
            app_id=app_id,
        )

        async for val in _run_exam_core(patent, references, model_name, user_id, new_task_id, progress):
            yield val

    except Exception as e:
        tb = traceback.format_exc()
        yield f"❌ 启动失败: {str(e)}\n\n```\n{tb}\n```", "", None, None, render_step_timeline("", set())


def _format_quick_result(label: str, result: ExamResult) -> str:
    if not result or not result.status:
        return f"### {label}\n未执行\n"
    lines = [f"### {label}", f"**状态**: {result.status}"]
    if result.confidence:
        lines.append(f"**置信度**: {result.confidence:.2f}")
    if result.article:
        lines.append(f"**法条**: {result.article}")
    if result.reason:
        lines.append(f"**理由**:\n{result.reason}")
    if result.suggestions:
        suggestions = "\n".join(f"- {s}" for s in result.suggestions)
        lines.append(f"**建议**:\n{suggestions}")
    if result.per_claim_results:
        lines.append("\n---\n## 逐权利要求分析\n")
        for ck, cr in result.per_claim_results.items():
            status_icon = {"合规": "✅", "违规": "❌", "存疑": "⚠️", "跳过": "⏭️"}.get(cr.status, "❓")
            lines.append(f"### {status_icon} {ck}")
            lines.append(f"**结论**: {cr.status} (置信度 {cr.confidence:.2f})")
            if cr.reason:
                lines.append(f"\n{cr.reason}")
            if cr.suggestions:
                sug_text = "\n".join(f"- {s}" for s in cr.suggestions)
                lines.append(f"\n**建议**:\n{sug_text}")
            lines.append("")
    if result.elapsed_seconds:
        lines.append(f"\n⏱ 耗时: {result.elapsed_seconds:.1f}s")
    return "\n\n".join(lines)


def _flush_token_buf(buf: list[str], token_buffer: list[str]) -> None:
    tb = token_buffer[0]
    if not tb.strip():
        token_buffer[0] = ""
        return
    clean = ''.join(c for c in tb if c.isprintable() or c in '\n\r\t')
    clean = clean.replace('\u200b', '').replace('\ufeff', '')
    if clean.strip():
        clean = clean.replace("\n", "\n  ")
        buf.append(f"📝 {clean}")
    token_buffer[0] = ""


async def _run_agent_and_stream(
    agent,
    compare_kwargs: dict,
    live_lines: list[str],
    token_buffer: list[str],
    last_yield: list[float],
    result_container: list,
):
    """Run agent.compare() with streaming + heartbeat. yields (status_msg, display_text).
    Stores result in result_container[0] on completion.
    """
    queue: asyncio.Queue = asyncio.Queue()
    name = agent.agent_name
    t0 = time.time()
    done = False

    def _on_token(tok: str):
        queue.put_nowait(("token", tok))

    compare_kwargs["on_token"] = _on_token

    async def _runner():
        try:
            r = await agent.compare(**compare_kwargs)
            await queue.put(("done", r))
        except Exception as e:
            await queue.put(("error", e))

    asyncio.create_task(_runner())
    display = "\n\n".join(live_lines)
    yield f"⏳ 等待 LLM 响应... {name}", display

    while not done:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=3.0)
        except asyncio.TimeoutError:
            elapsed = time.time() - t0
            display = "\n\n".join(live_lines)
            yield f"⏳ LLM 响应中... {name}（已运行 {elapsed:.0f}s）", display
            continue

        if item[0] == "done":
            result = item[1]
            result.elapsed_seconds = time.time() - t0
            _flush_token_buf(live_lines, token_buffer)
            result_container.append(result)
            done = True
        elif item[0] == "error":
            raise item[1]
        elif item[0] == "token":
            token_buffer[0] += item[1]
            now = time.time()
            if "\n" in token_buffer[0] or len(token_buffer[0]) >= 10 or (now - last_yield[0] > 1.0 and len(token_buffer[0]) >= 3):
                _flush_token_buf(live_lines, token_buffer)
                last_yield[0] = now
                display = "\n\n".join(live_lines)
                yield f"⏳ LLM 响应中... {name}（已运行 {time.time() - t0:.0f}s）", display


async def quick_compare(
    claims_text: str,
    ref_text: str,
    model_choice: str,
    mode: str,
):
    if not claims_text.strip():
        yield "❌ 请输入申请文件的权利要求", ""
        return
    if not ref_text.strip():
        yield "❌ 请输入对比文件的权利要求", ""
        return

    llm = LLMManager(get_api_manager("").get_active())
    model_name = model_choice or None
    novelty_result = None
    live_lines: list[str] = []
    token_buffer: list[str] = [""]
    last_yield: list[float] = [time.time()]
    result_lines: list[str] = []

    if mode in ("novelty", "both"):
        yield "⏳ 新颖性审查中...", ""
        live_lines.append("**📄 新颖性审查**")
        novelty_container: list = []
        try:
            agent_n = QuickNoveltyAgent(llm, knowledge_base)
            async for status_msg, display in _run_agent_and_stream(
                agent_n,
                dict(claims_text=claims_text, ref_text=ref_text, model_name=model_name),
                live_lines, token_buffer, last_yield, novelty_container,
            ):
                yield status_msg, display
            novelty_result = novelty_container[0]
            result_lines.append(_format_quick_result("新颖性审查结果", novelty_result))
            yield f"✅ 新颖性审查完成（{novelty_result.elapsed_seconds:.0f}s）", "\n\n".join(live_lines + result_lines)
        except Exception as e:
            result_lines.append(f"### 新颖性审查结果\n❌ 审查失败: {e}")
            yield f"❌ 新颖性审查失败: {e}", "\n\n".join(live_lines + result_lines)
            if mode == "novelty":
                return

    # Check if all claims lack novelty → skip inventive
    all_novelty_violated = (
        mode == "both" and novelty_result is not None
        and novelty_result.status == "违规"
        and novelty_result.per_claim_results
        and len(novelty_result.violating_claims) == len(novelty_result.per_claim_results)
    )

    if mode == "inventive" or (mode == "both" and not all_novelty_violated):
        live_lines.append("**💡 创造性审查**")
        if mode == "both" and novelty_result and novelty_result.status == "违规":
            yield "⏳ 创造性审查中（跳过已无新颖性的权利要求）...", "\n\n".join(live_lines + result_lines)
        else:
            yield "⏳ 创造性审查中...", "\n\n".join(live_lines + result_lines)
        inventive_container: list = []
        try:
            agent_i = QuickInventiveStepAgent(llm, knowledge_base)
            async for status_msg, display in _run_agent_and_stream(
                agent_i,
                dict(
                    claims_text=claims_text, ref_text=ref_text,
                    model_name=model_name,
                    novelty_result=novelty_result if mode == "both" else None,
                ),
                live_lines, token_buffer, last_yield, inventive_container,
            ):
                yield status_msg, display
            inventive_result = inventive_container[0]
            result_lines.append(_format_quick_result("创造性审查结果", inventive_result))
            status = "✅ 全部审查完成" if mode == "both" else f"✅ 创造性审查完成（{inventive_result.elapsed_seconds:.0f}s）"
            yield status, "\n\n".join(live_lines + result_lines)
        except Exception as e:
            result_lines.append(f"### 创造性审查结果\n❌ 审查失败: {e}")
            yield f"❌ 创造性审查失败: {e}", "\n\n".join(live_lines + result_lines)

    elif mode == "both" and all_novelty_violated:
        result_lines.append("### 创造性审查结果\n**状态**: 跳过\n**理由**: 全部权利要求不具备新颖性，无需评价创造性")
        yield "✅ 全部审查完成（创造性已跳过）", "\n\n".join(live_lines + result_lines)

    if not result_lines:
        yield "❌ 未执行任何审查", ""


# ============================================================
# Build Gradio Interface
# ============================================================
with gr.Blocks(title="IP预审智能系统") as app:
    gr.Markdown("# 📋 IP预审智能系统")

    # ---- State ----
    user_state = gr.State()

    # ========== Login Section (保留下层组件结构，但默认隐藏) ==========
    with gr.Column(visible=False, elem_id="login_section") as login_section:
        gr.HTML("""<div class="login-brand">
            <h1>📋 IP预审智能系统</h1>
            <p class="login-subtitle">登录以开始使用</p>
        </div>""")
        login_mode = gr.Radio(["登录", "注册"], value="登录", label="", elem_id="login_tabs")
        with gr.Column(visible=True) as login_form:
            login_username = gr.Textbox(label="用户名 / 邮箱", placeholder="请输入用户名", elem_id="login_username")
            login_password = gr.Textbox(label="密码", type="password", placeholder="请输入密码")
            remember_me = gr.Checkbox(label="记住密码", value=True)
            login_btn = gr.Button("🔑 登录", variant="primary", size="lg")
        with gr.Column(visible=False) as register_form:
            reg_username = gr.Textbox(label="用户名", placeholder="请设置用户名")
            reg_password = gr.Textbox(label="密码", type="password", placeholder="请设置密码")
            reg_confirm = gr.Textbox(label="确认密码", type="password", placeholder="再次输入密码")
            register_btn = gr.Button("📝 注册", variant="primary", size="lg")
        login_msg = gr.Markdown("")
        gr.HTML("""<div class="social-divider"><span>─── 或使用以下方式 ───</span></div>""")
        with gr.Row():
            google_btn = gr.Button("🇬 Google", variant="secondary", size="sm")
            github_btn = gr.Button("🐙 GitHub", variant="secondary", size="sm")
        with gr.Row():
            wechat_btn = gr.Button("💬 微信", variant="secondary", size="sm")
            qq_btn = gr.Button("🐧 QQ", variant="secondary", size="sm")

    # ---- Session persistence (BrowserState) ----
    browser_session = gr.BrowserState(
        default_value={"is_logged_in": False, "username": "", "token": ""},
        storage_key="patent-session",
    )



    # ========== Main Content ==========
    with gr.Column(visible=True, elem_id="main_content") as main_content:
        with gr.Row():
            gr.Markdown("### IP预审智能系统")
            logout_btn = gr.Button("🚪 退出登录", variant="stop", scale=0, min_width=120, visible=False)
        user_greeting = gr.Markdown("", visible=False)

        with gr.Tabs():
            # ========== Tab 1: 预审案件管理 ==========
            with gr.TabItem("📋 预审案件"):
                gr.Markdown("### 预审案件管理")
                case_msg = gr.Markdown("")
                with gr.Row():
                    new_case_name_input = gr.Textbox(
                        label="新建案件", placeholder="输入案件名称...", scale=3,
                    )
                    create_case_btn = gr.Button("📁 新建", variant="primary", scale=1)
                    delete_case_btn = gr.Button("🗑 删除", variant="stop", scale=1)
                    refresh_btn = gr.Button("🔄 刷新", scale=1)
                    case_sort = gr.Dropdown(
                        choices=["修改日期↓", "修改日期↑", "创建日期↓", "创建日期↑", "名称↑", "名称↓"],
                        value="修改日期↓", label="排序", scale=1,
                    )
                case_list = gr.Dataframe(
                    headers=["案件名称", "状态", "创建日期", "修改日期"],
                    value=[], interactive=False, label="点击行选择案件",
                    elem_id="case-list",
                )
                case_list_ids = gr.State([])
                selected_case_id = gr.State("")
                with gr.Accordion("📂 案件详情", open=True):
                    with gr.Row(equal_height=False):
                        with gr.Column(scale=1):
                            detail_case_name = gr.Textbox(label="案件名称")
                            detail_status = gr.Dropdown(
                                choices=["进行中", "已完成", "已结案"],
                                value="进行中", label="状态",
                            )
                            save_detail_btn = gr.Button("💾 保存修改", variant="primary")
                        with gr.Column(scale=2):
                            gr.Markdown("**📎 必备文件**")
                            gr.Markdown("**申请人合并 PDF**")
                            with gr.Row():
                                pdf_path = gr.Textbox(label="路径", scale=4, interactive=False)
                                pdf_upload = gr.UploadButton("📂 选择文件", scale=1, size="sm", file_types=[".pdf"], file_count="single")
                                pdf_prev_btn = gr.Button("预览", scale=1, size="sm")
                                pdf_del_btn = gr.Button("移除", scale=1, size="sm")
                            gr.Markdown("**申请人形式检查 Word**")
                            with gr.Row():
                                word_path = gr.Textbox(label="路径", scale=4, interactive=False)
                                word_upload = gr.UploadButton("📂 选择文件", scale=1, size="sm", file_types=[".doc", ".docx"], file_count="single")
                                word_prev_btn = gr.Button("预览", scale=1, size="sm")
                                word_del_btn = gr.Button("移除", scale=1, size="sm")
                            gr.Markdown("---\n**📎 可选文件**")
                            gr.Markdown("**预审员第一次答复 Word**")
                            with gr.Row():
                                fr_path = gr.Textbox(label="路径", scale=4, interactive=False)
                                fr_upload = gr.UploadButton("📂 选择文件", scale=1, size="sm", file_types=[".docx"], file_count="single")
                                fr_prev_btn = gr.Button("预览", scale=1, size="sm")
                                fr_del_btn = gr.Button("移除", scale=1, size="sm")
                            gr.Markdown("**申请人对于答复的反驳 PDF**")
                            with gr.Row():
                                rebuttal_path = gr.Textbox(label="路径", scale=4, interactive=False)
                                rebuttal_upload = gr.UploadButton("📂 选择文件", scale=1, size="sm", file_types=[".pdf"], file_count="single")
                                rebuttal_prev_btn = gr.Button("预览", scale=1, size="sm")
                                rebuttal_del_btn = gr.Button("移除", scale=1, size="sm")
                            gr.Markdown("**预审员二次答复 Word**")
                            with gr.Row():
                                sr_path = gr.Textbox(label="路径", scale=4, interactive=False)
                                sr_upload = gr.UploadButton("📂 选择文件", scale=1, size="sm", file_types=[".docx"], file_count="single")
                                sr_prev_btn = gr.Button("预览", scale=1, size="sm")
                                sr_del_btn = gr.Button("移除", scale=1, size="sm")
                            gr.Markdown("**检索报告**")
                            with gr.Row():
                                report_path = gr.Textbox(label="路径", scale=4, interactive=False)
                                report_upload = gr.UploadButton("📂 选择文件", scale=1, size="sm", file_types=[".doc", ".docx", ".wps", ".txt", ".pdf"], file_count="single")
                                report_prev_btn = gr.Button("预览", scale=1, size="sm")
                                report_del_btn = gr.Button("移除", scale=1, size="sm")
                with gr.Accordion("🔍 文件预览", open=False):
                    case_preview = gr.HTML("请选择一个文件进行预览")
                with gr.Accordion("🧩 语段模板 / AI 辅助（开发中）", open=False):
                    gr.Markdown("功能开发中，敬请期待")

            # ========== Tab 2: API 管理 ==========
            with gr.TabItem("🔌 API 管理"):
                gr.Markdown("### 管理 LLM API 配置")
                gr.Markdown("支持任意兼容 OpenAI SDK 格式的 API（DeepSeek / GPT / Qwen / 本地部署等）。")
                with gr.Row():
                    api_table = gr.Dataframe(
                        headers=["名称", "Base URL", "模型", "状态"],
                        value=[],
                        label="当前 API 配置",
                        interactive=False,
                    )
                with gr.Row():
                    refresh_btn = gr.Button("🔄 刷新列表", variant="secondary")
                gr.Markdown("---\n### 添加 API 配置")
                with gr.Row():
                    api_name = gr.Textbox(label="名称", scale=1, placeholder="例如: DeepSeek 主用")
                    api_url = gr.Textbox(label="Base URL", scale=2, placeholder="https://api.deepseek.com")
                with gr.Row():
                    api_key = gr.Textbox(label="API Key", type="password", scale=2)
                with gr.Row():
                    test_fetch_btn = gr.Button("🔍 测试连接并获取模型列表", variant="primary", scale=1)
                test_result = gr.Textbox(label="测试结果", interactive=False)
                with gr.Row():
                    api_model_dropdown = gr.Dropdown(label="选择模型", choices=[], value=None, interactive=False, visible=False, scale=2)
                    api_model_fallback = gr.Textbox(label="手动输入模型名称", placeholder="deepseek-chat", visible=True, scale=2)
                with gr.Row():
                    api_add_btn = gr.Button("➕ 添加配置", variant="primary", scale=1)
                    api_delete_name = gr.Textbox(label="删除配置名称", scale=1, placeholder="输入要删除的名称")
                    api_delete_btn = gr.Button("🗑️ 删除", variant="stop", scale=1)
                api_add_msg = gr.Textbox(label="操作结果", interactive=False)

                gr.Markdown("---\n#### 🔬 连接诊断")
                with gr.Row():
                    diag_url = gr.Textbox(label="诊断 URL", scale=2, placeholder="http://localhost:8000")
                    diag_key = gr.Textbox(label="诊断 API Key", type="password", scale=1)
                with gr.Row():
                    diag_btn = gr.Button("🔬 开始诊断", variant="secondary", scale=1)
                diag_output = gr.Textbox(label="诊断报告", interactive=False, lines=15, max_lines=30)

                gr.Markdown("---\n### 编辑 API 配置")
                with gr.Row():
                    api_edit_dropdown = gr.Dropdown(label="选择配置", choices=[], scale=1)
                    api_edit_model = gr.Textbox(label="新模型名称", placeholder="deepseek-chat", scale=2)
                    api_edit_btn = gr.Button("🔄 更新模型", variant="secondary", scale=1)
                api_edit_msg = gr.Textbox(label="操作结果", interactive=False)
                with gr.Row():
                    api_toggle_btn = gr.Button("🔁 切换启用/禁用", variant="secondary", scale=1)
                api_toggle_msg = gr.Textbox(label="操作结果", interactive=False)

                gr.Markdown("---\n#### ⏱ LLM 超时设置")
                with gr.Row():
                    llm_timeout_input = gr.Number(value=1800, label="单次 LLM 调用最大等待时间（秒）", minimum=300, maximum=7200, step=60)
                    save_timeout_btn = gr.Button("💾 保存超时", variant="secondary", scale=1)
                save_timeout_msg = gr.Textbox(label="操作结果", interactive=False)

                gr.Markdown("---\n#### 🚀 本地大模型 API")
                with gr.Row():
                    start_api_btn = gr.Button("▶️ 启动 / 重启大模型 API", variant="primary", scale=1)
                    api_status_btn = gr.Button("🔍 检查 API 状态", variant="secondary", scale=1)
                api_control_msg = gr.Textbox(label="操作结果", interactive=False, lines=5, max_lines=15)

                gr.Markdown("---\n### 🏭 系统提供商状态")
                gr.Markdown("系统内置的 LLM 提供商（通过环境变量配置）：")
                provider_table = gr.HTML(value="<p style='color:gray;'>点击下方按钮测试提供商</p>")
                with gr.Row():
                    refresh_providers_btn = gr.Button("🔄 测试所有提供商", variant="secondary", scale=1)

            # ========== Tab 3: 申请管理 ==========
            with gr.TabItem("📁 申请管理"):
                gr.Markdown("### 创建新申请")
                with gr.Row():
                    app_title = gr.Textbox(label="专利名称", scale=2)
                    app_applicant = gr.Textbox(label="申请人", scale=1)
                gr.Markdown("#### 上传文件（按类型上传，至少上传一个）")
                with gr.Row():
                    file_claims = gr.File(label="权利要求书", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=1)
                    file_description = gr.File(label="说明书", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=1)
                with gr.Row():
                    file_abstract = gr.File(label="说明书摘要", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=1)
                    file_drawings = gr.File(label="说明书附图", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=1)
                with gr.Row():
                    file_request_form = gr.File(label="发明专利请求书", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=1)
                    file_exam_request = gr.File(label="实质审查请求书", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=1)
                with gr.Row():
                    create_app_btn = gr.Button("📦 创建申请", variant="primary", scale=1)
                app_create_msg = gr.Textbox(label="操作结果", interactive=False)
                gr.Markdown("---\n### 我的申请列表")
                with gr.Row():
                    app_search_t2_input = gr.Textbox(label="搜索（专利名/申请人）", placeholder="输入关键词后点击搜索", scale=2)
                    app_search_t2_btn = gr.Button("🔍 搜索", variant="secondary", scale=1)
                    refresh_app_btn = gr.Button("🔄 刷新", variant="secondary", scale=1)
                app_table = gr.Dataframe(
                    headers=["ID", "专利名称", "申请人", "已上传文件", "创建时间"],
                    value=[],
                    label="申请列表",
                    interactive=False,
                    wrap=True,
                )
                with gr.Row():
                    app_delete_input = gr.Textbox(label="输入 ID 删除", placeholder="粘贴要删除的 ID", scale=2)
                    delete_app_btn = gr.Button("🗑️ 删除", variant="stop", scale=1)
                app_msg = gr.Textbox(label="操作结果", interactive=False)

            # ========== Tab 4: 专利审查 ==========
            with gr.TabItem("📄 专利审查"):
                gr.Markdown("### 步骤 1: 选择或上传专利文件")
                gr.Markdown("从申请库选择（可选下方筛选）：")
                patent_filter_input = gr.Textbox(
                    label="筛选申请",
                    placeholder="输入专利名或申请人关键词筛选...（可选）",
                    scale=2,
                )
                patent_app_dropdown = gr.Dropdown(
                    label="选择申请（点击后自动加载）",
                    choices=[],
                    value=None,
                    interactive=True,
                )
                app_load_result = gr.Textbox(label="加载结果", interactive=False)
                gr.Markdown("---\n或者手动上传：")
                patent_file = gr.File(
                    label="上传专利文件 (PDF/DOC/DOCX/TXT)",
                    file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"],
                )
                parse_btn = gr.Button("📖 解析专利文件", variant="primary")
                parse_result = gr.Textbox(label="解析结果", interactive=False)

                gr.Markdown("### 步骤 2: 上传对比文件（可选）")
                with gr.Row():
                    ref_file = gr.File(label="选择对比文件", file_types=[".pdf", ".doc", ".docx", ".txt", ".xml"], scale=2)
                    with gr.Column(scale=1):
                        ref_novelty = gr.Checkbox(label="用于新颖性", value=True)
                        ref_inventive = gr.Checkbox(label="用于创造性", value=False)
                with gr.Row():
                    ref_add_btn = gr.Button("➕ 添加对比文件", variant="secondary")
                    ref_clear_btn = gr.Button("🗑️ 清空全部", variant="stop")
                ref_result = gr.Textbox(label="操作结果", interactive=False)
                ref_table = gr.Dataframe(headers=["文件名", "用于新颖性", "用于创造性"], value=[], label="已添加的对比文件", interactive=False)

                gr.Markdown("### 步骤 3: 选择模型并开始审查")
                model_selector = gr.Dropdown(choices=[], value=None, label="LLM 模型")
                gr.Markdown("#### 审查项目（取消勾选可跳过对应步骤）")
                with gr.Row():
                    step_contrast = gr.Checkbox(label="对比审查（新颖性+创造性）", value=True)
                    step_sufficiency = gr.Checkbox(label="充分公开", value=True)
                with gr.Row():
                    step_subject_utility = gr.Checkbox(label="客体与实用性", value=True)
                    step_clarity = gr.Checkbox(label="清楚/支持", value=True)
                with gr.Row():
                    start_btn = gr.Button("▶️ 开始审查", variant="primary", size="lg", scale=2)
                    resume_btn = gr.Button("↩️ 继续上次审查", variant="secondary", size="lg", visible=False, scale=1)

                gr.Markdown("**审查状态**：当前审查进度和阶段信息")
                progress_info = gr.Markdown("等待开始...")
                step_timeline = gr.HTML(value=render_step_timeline("", set()))
                gr.Markdown("---")
                gr.Markdown("**审查实况**：LLM 推理过程的实时输出（可拖拽右下角调整大小）")
                live_output = gr.Markdown("等待开始...", height=600, elem_id="live_output")
                gr.Markdown("---")
                gr.Markdown("**审查报告**：所有审查项完成后的完整报告（可拖拽调整大小）")
                report_download = gr.File(label="下载 HTML 报告", visible=False)
                report_display = gr.HTML(label="审查报告", value="<p style='color:gray;'>审查完成后将在此显示报告。</p>", height=600, elem_id="report_display")

            # ========== Tab 5: 报告 ==========
            with gr.TabItem("📊 报告"):
                gr.Markdown("### 📋 历史审查记录")
                with gr.Row():
                    refresh_history_btn = gr.Button("🔄 刷新列表", variant="secondary", scale=1)
                    task_id_to_delete = gr.Textbox(label="输入任务 ID 删除", placeholder="task_id", scale=2)
                    delete_task_btn = gr.Button("🗑️ 删除", variant="stop", scale=1)
                history_table = gr.Dataframe(
                    headers=["任务ID", "专利名称", "模型", "创建时间", "完成时间", "状态", "结果摘要", "操作", "对比文件"],
                    value=[["", "", "", "", "", "", "", "", ""]],
                    label="审查任务列表",
                    interactive=False,
                    wrap=True,
                )
                history_msg = gr.Textbox(label="操作结果", interactive=False)
                gr.Markdown("---")
                gr.Markdown("### 📖 查看报告")
                task_id_view = gr.Textbox(label="输入任务 ID 查看", placeholder="粘贴任务 ID")
                view_task_btn = gr.Button("🔍 查看报告", variant="primary")
                history_status = gr.Markdown("等待查看...")
                report_preview = gr.HTML(label="审查报告", value="<p style='color:gray;'>请先查看一个报告。</p>")

                gr.Markdown("---\n### 🔄 重新审查")
                gr.Markdown("选择历史任务，更换模型重新执行审查。仅支持从申请库加载的任务。")
                with gr.Row():
                    retry_task_id = gr.Textbox(label="任务 ID", scale=1, interactive=False)
                    retry_model_dropdown = gr.Dropdown(label="选择模型", choices=[], scale=2)
                retry_file_select = gr.CheckboxGroup(
                    label="选择审查文件（默认全选，取消勾选可排除部分文件）",
                    choices=[],
                    value=[],
                )
                with gr.Row():
                    retry_btn = gr.Button("🔄 重新审查", variant="primary", scale=1)
                retry_msg = gr.Markdown("等待开始...")
                retry_step_timeline = gr.HTML(value=render_step_timeline("", set()))
                retry_live_output = gr.Markdown("等待开始...", height=400, elem_id="live_output")
                retry_report_download = gr.File(label="下载 HTML 报告", visible=False)

            # ========== Tab 6: 使用说明 ==========
            with gr.TabItem("📖 使用说明"):
                gr.Markdown("""
                ## 使用说明
                ### 工作流程
                1. **注册/登录** - 创建账号后使用系统
                2. **API 管理** - 配置 LLM API（支持 DeepSeek/GPT/Qwen 等任何 OpenAI 兼容接口）
                3. **申请管理** - (可选) 创建专利申请记录，上传文件
                4. **专利审查** - 从申请库选择或手动上传专利文件，开始审查
                5. **查看报告** - 历史审查记录可随时查看
                ### 审查顺序
                | 序号 | 审查项 | 法条 |
                |------|--------|------|
                | 1 | 保护客体 | 专利法第2/5/25条 |
                | 2 | 实用性 | 专利法第22条第4款 |
                | 3 | 充分公开 | 专利法第26条第3款 |
                | 4 | 清楚/支持 | 专利法第26条第4款 |
                | 5 | 新颖性 | 专利法第22条第2款 |
                | 6 | 创造性 | 专利法第22条第3款 |
                ### 对比文件标注
                - **用于新颖性**：采用单独对比原则，一份对比文件与权利要求逐一比较
                - **用于创造性**：采用三步法，可多份文件组合对比
                ### 注意事项
                - 若新颖性不通过，创造性将被跳过（符合审查实践）
                - 审查指南知识库基于《专利审查指南（2023）》全文构建
                """)

            # ========== Tab 7: 快速比对 ==========
            with gr.TabItem("⚡ 快速比对"):
                gr.Markdown("### 快速新颖性/创造性比对\n直接粘贴权利要求文本进行比对，无需上传完整专利文件。")
                with gr.Row():
                    with gr.Column():
                        claims_input = gr.Textbox(
                            label="申请文件的权利要求",
                            placeholder="粘贴申请文件的权利要求书文本...",
                            lines=15,
                        )
                    with gr.Column():
                        ref_input = gr.Textbox(
                            label="对比文件的权利要求",
                            placeholder="粘贴对比文件的权利要求书文本...",
                            lines=15,
                        )
                with gr.Row():
                    quick_model = gr.Dropdown(
                        label="模型",
                        choices=[],
                        value="",
                        scale=1,
                    )
                with gr.Row():
                    novelty_only_btn = gr.Button("📄 新颖性审查", variant="primary", scale=1)
                    inventive_only_btn = gr.Button("💡 创造性审查", variant="secondary", scale=1)
                    both_btn = gr.Button("⚡ 全部审查", variant="primary", scale=1)
                with gr.Row():
                    quick_status = gr.Textbox(label="审查进度", value="等待开始...", interactive=False)
                with gr.Row():
                    quick_result = gr.Markdown("等待开始...", height=400)

                quick_novelty_mode = gr.State("novelty")
                quick_inventive_mode = gr.State("inventive")
                quick_both_mode = gr.State("both")

            with gr.TabItem("🔍 形式缺陷检查"):
                gr.Markdown("### 发明初审形式缺陷检查\n上传完整的专利申请 PDF，自动检查 37 项形式缺陷。")
                with gr.Row():
                    formality_pdf = gr.File(
                        label="上传专利申请 PDF",
                        file_types=[".pdf"],
                    )
                    formality_btn = gr.Button("🔍 开始检查", variant="primary", scale=0)
                with gr.Row():
                    formality_status = gr.Textbox(label="状态", value="等待上传...", interactive=False)
                with gr.Row(equal_height=False):
                    with gr.Column(scale=55, min_width=400, elem_id="formality-left-col"):
                        formality_pdf_viewer = gr.HTML("", label="PDF 预览", elem_id="formality-pdf-viewer")
                    with gr.Column(scale=45, min_width=350, elem_id="formality-right-col"):
                        formality_summary = gr.Markdown("")
                        formality_conf_slider = gr.Slider(0.0, 1.0, 0.0, 0.05,
                            label="置信度阈值", info="拖动滑块过滤低置信度疑似问题")
                        formality_diag = gr.Markdown("", elem_id="formality-diag")
                        with gr.Tabs():
                            with gr.TabItem("著录项目"):
                                formality_r1 = gr.HTML("", label="著录项目检查结果", elem_id="formality-r1")
                            with gr.TabItem("说明书"):
                                formality_r2 = gr.HTML("", label="说明书检查结果", elem_id="formality-r2")
                            with gr.TabItem("权利要求书"):
                                formality_r3 = gr.HTML("", label="权利要求书检查结果", elem_id="formality-r3")
                            with gr.TabItem("说明书附图"):
                                formality_r4 = gr.HTML("", label="附图检查结果", elem_id="formality-r4")
                            with gr.TabItem("其他"):
                                formality_r5 = gr.HTML("", label="其他检查结果", elem_id="formality-r5")
                with gr.Row():
                    formality_save_btn = gr.Button("💾 保存审查报告", variant="secondary", visible=False)
                    formality_save_status = gr.Textbox(label="", visible=False, interactive=False)
                    formality_json_path = gr.State("")
                    formality_state = gr.State()

            with gr.TabItem("🏷 标注管理"):
                gr.Markdown("### 标注管理 — 收集 FP/FN 数据用于优化规则和模型")
                with gr.Row():
                    with gr.Column(scale=1):
                        ann_case_id = gr.Textbox(label="案件编号", info="用于区分不同专利", placeholder="如 CN202310123456")
                        load_btn = gr.Button("📂 从最新检查结果加载", variant="primary")
                        ann_upload = gr.File(label="或上传 JSON 文件", file_types=[".json"])
                        ann_status = gr.Textbox(label="状态", interactive=False)
                        fn_issue_type = gr.Dropdown(
                            label="添加遗漏问题 (FN) — 问题类型",
                            choices=ISSUE_TYPE_PREFIXED, scale=1,
                        )
                        with gr.Row():
                            fn_page = gr.Number(label="页码", precision=0, minimum=1, scale=1)
                            fn_confidence = gr.Slider(0.0, 1.0, 1.0, 0.05, label="置信度", scale=2)
                        fn_original = gr.Textbox(label="原文")
                        fn_suggested = gr.Textbox(label="建议")
                        fn_note = gr.Textbox(label="备注")
                        add_fn_btn = gr.Button("➕ 添加遗漏问题 (FN)")
                        with gr.Row():
                            save_ann_btn = gr.Button("💾 保存标注到数据库", variant="primary")
                            export_ann_btn = gr.Button("📤 导出标注 JSON")
                    with gr.Column(scale=2):
                        ann_df = gr.Dataframe(
                            label="问题列表（双击编辑「判断」列：fp=误报，fn=遗漏）",
                            headers=["页码", "原文", "问题类型", "章节", "置信度", "严重度", "判断", "备注"],
                            datatype=["str", "str", "str", "str", "str", "str", "str", "str"],
                            interactive=True,
                            wrap=True,
                        )
                        ann_stats = gr.Markdown("")

            with gr.TabItem("💬 AI 对话", elem_id="chat-tab"):
                gr.Markdown("### 与 AI 自由对话")
                chatbot = gr.Chatbot(value=[], label="对话记录", height=500)
                with gr.Row():
                    chat_input = gr.Textbox(label="输入消息", placeholder="输入你的问题...", scale=8)
                    chat_send_btn = gr.Button("发送", variant="primary", scale=1)
                    chat_stop_btn = gr.Button("⏹ 停止", variant="stop", scale=1)
                    chat_clear_btn = gr.Button("清空", variant="secondary", scale=1)
                with gr.Row():
                    chat_model_selector = gr.Dropdown(label="模型", scale=2)
                    chat_status = gr.Markdown("等待输入...", scale=3)

    # ================================================================
    # Event Handlers
    # ================================================================

    def _user_id(state):
        return state.get("user_id", "") if state else ""

    # ---- Login / Register (保留供将来启用) ----
    # def _coming_soon(name):
    #     gr.Info(f"🔜 {name} 登录即将开放，敬请期待")
    #     return ""
    # login_btn.click(
    #     fn=do_login,
    #     inputs=[login_username, login_password, remember_me],
    #     outputs=[login_section, main_content, login_msg, api_table, history_table, app_table, patent_app_dropdown, user_state, browser_session],
    #     show_progress="hidden",
    # ).success(
    #     fn=lambda state: gr.update(choices=[c.name for c in get_api_manager(state["user_id"]).get_all()]) if state else gr.update(),
    #     inputs=[user_state],
    #     outputs=model_selector,
    #     show_progress="hidden",
    # )
    # register_btn.click(fn=do_register, inputs=[reg_username, reg_password, reg_confirm], outputs=login_msg)
    # login_mode.change(
    #     fn=lambda mode: (gr.update(visible=(mode == "登录")), gr.update(visible=(mode == "注册"))),
    #     inputs=login_mode,
    #     outputs=[login_form, register_form],
    # )
    # google_btn.click(fn=lambda: _coming_soon("Google"), outputs=login_msg)
    # github_btn.click(fn=lambda: _coming_soon("GitHub"), outputs=login_msg)
    # wechat_btn.click(fn=lambda: _coming_soon("微信"), outputs=login_msg)
    # qq_btn.click(fn=lambda: _coming_soon("QQ"), outputs=login_msg)
    # def _logout_wrapper(state):
    #     result = list(do_logout(state.get("user_id", "") if state else ""))
    #     result.append(None)
    #     result.append(None)
    #     return tuple(result)
    # logout_btn.click(
    #     fn=_logout_wrapper,
    #     inputs=[user_state],
    #     outputs=[login_section, main_content, login_msg, api_table, history_table, app_table, patent_app_dropdown, user_greeting, live_output, user_state, browser_session],
    # )

    def _safe_update_model_selector(state):
        try:
            if not state or "user_id" not in state:
                return gr.update()
            configs = get_api_manager(state["user_id"]).get_all()
            choices = [(f"{c.name} ({c.model})", c.name) for c in configs]
            return gr.update(choices=choices, value=choices[0][1] if choices else None)
        except Exception:
            return gr.update()

    # ---- API Management (Tab 1) ----
    def _refresh_api(state):
        uid = _user_id(state)
        return list_api_configs(uid)

    def _add_api(state, name, url, key, model, fallback):
        uid = _user_id(state)
        return add_api_config(uid, name, url, key, model, fallback)

    def _remove_api(state, name):
        uid = _user_id(state)
        return remove_api_config(uid, name)

    def _edit_api(state, name, new_model):
        uid = _user_id(state)
        return update_api_config(uid, name, new_model)

    def _save_timeout(state, timeout_val):
        uid = _user_id(state)
        mgr = get_api_manager(uid)
        configs = mgr.get_active()
        if not configs:
            return "❌ 没有活跃的 API 配置"
        cfg = configs[0]
        timeout_val = int(timeout_val)
        updated = APIConfig(
            name=cfg.name, base_url=cfg.base_url, api_key=cfg.api_key,
            model=cfg.model, is_active=cfg.is_active, timeout=timeout_val,
        )
        mgr.update(cfg.name, updated)
        return f"✅ 超时已设为 {timeout_val}s"

    def _load_timeout(state):
        uid = _user_id(state)
        mgr = get_api_manager(uid)
        configs = mgr.get_active()
        if configs:
            return configs[0].timeout
        return 1800

    def _refresh_model_selector(state):
        try:
            uid = _user_id(state)
            mgr = get_api_manager(uid)
            configs = mgr.get_all()
            choices = [(f"{c.name} ({c.model})", c.name) for c in configs]
            return gr.update(choices=choices, value=choices[0][1] if choices else None)
        except Exception:
            return gr.update()

    def _refresh_edit_dropdown(state):
        try:
            uid = _user_id(state)
            configs = get_api_manager(uid).get_all()
            choices = [(f"{c.name} ({c.model})", c.name) for c in configs]
            return gr.update(choices=choices, value=None)
        except Exception:
            return gr.update()

    def _refresh_retry_model_dropdown(state):
        try:
            uid = _user_id(state)
            configs = get_api_manager(uid).get_all()
            choices = [(f"{c.name} ({c.model})", c.name) for c in configs]
            return gr.update(choices=choices, value=choices[0][1] if choices else None)
        except Exception:
            return gr.update()

    def _refresh_chat_model(state):
        uid = _user_id(state)
        if not uid:
            return gr.update(choices=[], value=None)
        configs = get_api_manager(uid).get_all()
        choices = [c.name for c in configs]
        return gr.update(choices=choices, value=choices[0] if choices else None)

    def _toggle_api_active(state, name):
        uid = _user_id(state)
        if not name:
            return "❌ 请选择配置", list_configs(uid)
        mgr = get_api_manager(uid)
        cfg = mgr.get_by_name(name)
        if not cfg:
            return "❌ 未找到配置", list_configs(uid)
        updated = APIConfig(
            name=cfg.name, base_url=cfg.base_url, api_key=cfg.api_key,
            model=cfg.model, is_active=not cfg.is_active, timeout=cfg.timeout,
        )
        mgr.update(name, updated)
        status = "启用" if updated.is_active else "禁用"
        return f"✅ {name} → {status}", list_configs(uid)

    refresh_btn.click(fn=_refresh_api, inputs=[user_state], outputs=api_table).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
    ).then(
        fn=_refresh_chat_model, inputs=[user_state], outputs=chat_model_selector,
    )
    api_add_btn.click(
        fn=_add_api,
        inputs=[user_state, api_name, api_url, api_key, api_model_dropdown, api_model_fallback],
        outputs=[api_add_msg, api_table],
    ).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
    ).then(
        fn=_refresh_chat_model, inputs=[user_state], outputs=chat_model_selector,
    )
    api_delete_btn.click(fn=_remove_api, inputs=[user_state, api_delete_name], outputs=api_table).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
    ).then(
        fn=_refresh_chat_model, inputs=[user_state], outputs=chat_model_selector,
    )
    api_edit_btn.click(
        fn=_edit_api,
        inputs=[user_state, api_edit_dropdown, api_edit_model],
        outputs=[api_edit_msg, api_table],
    ).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
    ).then(
        fn=_refresh_chat_model, inputs=[user_state], outputs=chat_model_selector,
    )
    api_toggle_btn.click(
        fn=_toggle_api_active,
        inputs=[user_state, api_edit_dropdown],
        outputs=[api_toggle_msg, api_table],
    ).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
    ).then(
        fn=_refresh_chat_model, inputs=[user_state], outputs=chat_model_selector,
    )
    async def _test_and_fetch(name, url, key):
        msg, models = await test_connection(name, url, key)
        if models:
            return (
                msg,
                gr.update(choices=models, value=models[0], interactive=True, visible=True),
                gr.update(visible=False),
            )
        else:
            return (
                msg,
                gr.update(visible=False),
                gr.update(visible=True, value=""),
            )

    test_fetch_btn.click(
        fn=_test_and_fetch,
        inputs=[api_name, api_url, api_key],
        outputs=[test_result, api_model_dropdown, api_model_fallback],
    )

    async def _run_diagnose(url, key):
        async for partial in diagnose_connection(url, key):
            yield partial

    diag_btn.click(
        fn=_run_diagnose,
        inputs=[diag_url, diag_key],
        outputs=diag_output,
    )

    save_timeout_btn.click(
        fn=_save_timeout,
        inputs=[user_state, llm_timeout_input],
        outputs=save_timeout_msg,
    ).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    )

    # 页面加载时读取当前超时值
    app.load(
        fn=_load_timeout,
        inputs=[user_state],
        outputs=llm_timeout_input,
    )

    # ---- Local LLM API Management ----
    async def _start_swift_api():
        import subprocess, time
        pm2 = "/home/user/miniconda3/envs/swift/bin/pm2"
        models_dir = "/home/user/公共的/dutianbo/models/Qwen2.5-0.5B-Instruct"
        swift_bin = "/home/user/miniconda3/envs/swift/bin/swift"
        lines = []
        try:
            # Check if already running
            r = subprocess.run([pm2, "list"], capture_output=True, text=True, timeout=10)
            if "swift-api" in r.stdout and "online" in r.stdout:
                r2 = subprocess.run([pm2, "restart", "swift-api"], capture_output=True, text=True, timeout=30)
                if r2.returncode != 0:
                    lines.append(f"⚠️ PM2 restart failed:\n{r2.stderr}")
                else:
                    lines.append("✅ Swift API 已重启")
                lines.append(f"⏳ 等待模型加载...")
                time.sleep(2)
            else:
                lines.append("🔄 正在启动 Swift API...")
                subprocess.run(
                    [pm2, "delete", "swift-api"], capture_output=True, text=True, timeout=10,
                )
                subprocess.Popen(
                    [pm2, "start", "ecosystem.config.js", "--only", "swift-api"],
                    cwd="/home/user/公共的/dutianbo/PatentPreOne",
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                lines.append("⏳ 等待模型加载（约 30-60 秒）...")
                time.sleep(3)
            # Wait for API to be ready
            deadline = time.time() + 120
            while time.time() < deadline:
                try:
                    r = subprocess.run(
                        ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://127.0.0.1:8000/v1/models"],
                        capture_output=True, text=True, timeout=5,
                    )
                    if r.stdout.strip() == "200":
                        lines.append("✅ API 就绪 (port 8000)")
                        break
                except Exception:
                    pass
                time.sleep(3)
            else:
                lines.append("❌ API 未在 120 秒内就绪，请查看日志")
            return "\n".join(lines)
        except Exception as e:
            return f"❌ 执行出错: {str(e)}"

    async def _check_api_status():
        import subprocess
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
            # Check HTTP
            r2 = subprocess.run(
                ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://127.0.0.1:8000/v1/models"],
                capture_output=True, text=True, timeout=5,
            )
            if r2.stdout.strip() == "200":
                lines.append("✅ HTTP 端口 8000 响应正常")
            else:
                lines.append(f"❌ HTTP 端口 8000 无响应 (HTTP {r2.stdout})")
            return "\n".join(lines)
        except Exception as e:
            return f"❌ 检查出错: {str(e)}"

    start_api_btn.click(fn=_start_swift_api, inputs=[], outputs=api_control_msg)
    api_status_btn.click(fn=_check_api_status, inputs=[], outputs=api_control_msg)

    # ---- System Provider Status ----
    def _refresh_providers():
        import asyncio
        registry = ProviderRegistry.from_env()
        providers = registry.get_all()
        rows_html = ""
        for p in providers:
            ok, msg = asyncio.run(registry.test_provider(p))
            icon = "✅" if ok else "❌"
            color = "green" if ok else "red"
            model = p.default_model
            rows_html += f"<tr><td>{p.name}</td><td style='color:{color}'>{icon} {msg[:60]}</td><td>{model}</td></tr>"
        if not rows_html:
            return "<p style='color:gray;'>未检测到提供商</p>"
        return f"""<table style="width:100%;border-collapse:collapse;font-size:14px;">
<tr style="background:#f5f5f5;font-weight:bold;"><td style="padding:6px 8px;border:1px solid #ddd;">提供商</td><td style="padding:6px 8px;border:1px solid #ddd;">状态</td><td style="padding:6px 8px;border:1px solid #ddd;">模型</td></tr>
{rows_html}
</table>"""

    refresh_providers_btn.click(
        fn=_refresh_providers,
        inputs=[],
        outputs=provider_table,
    )

    # ---- Application Management (Tab 2) ----
    def _create_app(state, title, applicant,
                    file_claims, file_description, file_abstract,
                    file_drawings, file_request_form, file_exam_request):
        uid = _user_id(state)
        msg = create_app_fn(uid, applicant, title,
                            claims=file_claims, description=file_description,
                            abstract=file_abstract, drawings=file_drawings,
                            request_form=file_request_form, exam_request=file_exam_request)
        app_list = load_app_list_fn(uid)
        all_apps = app_manager.list_by_user(uid)
        app_choices = [_app_choice_str(a) for a in all_apps if _app_has_files(a)]
        return msg, app_list, gr.update(choices=app_choices, value=None)

    def _delete_app(state, app_id):
        uid = _user_id(state)
        app_list, msg = delete_app_fn(uid, app_id)
        all_apps = app_manager.list_by_user(uid)
        app_choices = [_app_choice_str(a) for a in all_apps if _app_has_files(a)]
        return app_list, msg, gr.update(choices=app_choices, value=None)

    def _search_apps_t2(state, keyword):
        uid = _user_id(state)
        return search_apps_fn(uid, keyword)

    def _refresh_apps(state):
        uid = _user_id(state)
        app_list = load_app_list_fn(uid)
        all_apps = app_manager.list_by_user(uid)
        app_choices = [_app_choice_str(a) for a in all_apps if _app_has_files(a)]
        return app_list, gr.update(choices=app_choices, value=None)

    create_app_btn.click(
        fn=_create_app,
        inputs=[user_state, app_title, app_applicant,
                file_claims, file_description, file_abstract,
                file_drawings, file_request_form, file_exam_request],
        outputs=[app_create_msg, app_table, patent_app_dropdown],
    )
    delete_app_btn.click(fn=_delete_app, inputs=[user_state, app_delete_input], outputs=[app_table, app_msg, patent_app_dropdown])
    app_search_t2_btn.click(fn=_search_apps_t2, inputs=[user_state, app_search_t2_input], outputs=app_table)
    refresh_app_btn.click(fn=_refresh_apps, inputs=[user_state], outputs=[app_table, patent_app_dropdown])

    # ---- Patent Examination (Tab 3) ----
    def _filter_patent_apps(keyword, state):
        uid = _user_id(state)
        if not uid:
            return gr.update(choices=[])
        if not keyword.strip():
            apps = app_manager.list_by_user(uid)
        else:
            apps = app_manager.search(uid, keyword.strip(), limit=100)
        choices = [_app_choice_str(a) for a in apps if _app_has_files(a)]
        return gr.update(choices=choices, value=None)

    def _load_patent_app(app_choice, state):
        uid = _user_id(state)
        if not app_choice or not uid:
            return "请先选择申请"
        app_id = app_choice.split(" | ")[0].strip()
        return set_patent_from_app(app_id, uid)

    async def _run_exam(patent_file, ref_file, model_name, state,
                        step_contrast, step_sufficiency, step_subject_utility, step_clarity,
                        progress=gr.Progress()):
        uid = _user_id(state)
        logger.info("_run_exam 触发 | patent_file=%s model=%s uid=%s session.patent=%s",
                     patent_file, model_name, uid, session.patent is not None)
        step_selection = set()
        if step_contrast: step_selection.add("contrast")
        if step_sufficiency: step_selection.add("sufficiency")
        if step_subject_utility: step_selection.add("subject_utility")
        if step_clarity: step_selection.add("clarity")
        try:
            async for val in run_examination(patent_file, ref_file, model_name, uid,
                                              step_selection=step_selection, progress=progress):
                yield val
        except Exception as e:
            tb = traceback.format_exc()
            err_msg = f"❌ 未知错误: {str(e)}\n\n```\n{tb}\n```"
            yield err_msg, err_msg, None, None, render_step_timeline("", set())

    async def _resume_exam(state, progress=gr.Progress()):
        uid = _user_id(state)
        if not uid or session.patent is None:
            yield "请先加载专利文件", "等待开始...", None, None, render_step_timeline("", set())
            return
        patent_name = session.patent.title or session.patent.filename
        task = storage.get_incomplete_task(patent_name, uid)
        if task is None:
            yield "没有未完成的审查任务", "等待开始...", None, None, render_step_timeline("", set())
            return
        state_json = storage.load_pipeline_state(task["task_id"])
        if not state_json:
            yield "找不到之前保存的审查进度", "等待开始...", None, None, render_step_timeline("", set())
            return
        try:
            saved_state = PipelineState.from_dict(
                json.loads(state_json),
                patent=session.patent,
                references=session.references,
            )
        except Exception as e:
            yield f"恢复进度失败: {e}", "等待开始...", None, None, render_step_timeline("", set())
            return

        model_name = task.get("model_name", "") or None
        async for val in run_examination(None, None, model_name, uid,
                                          saved_state=saved_state, task_id=task["task_id"],
                                          progress=progress):
            yield val

    patent_filter_input.change(fn=_filter_patent_apps, inputs=[patent_filter_input, user_state], outputs=patent_app_dropdown)
    patent_app_dropdown.select(fn=_load_patent_app, inputs=[patent_app_dropdown, user_state], outputs=app_load_result)
    parse_btn.click(fn=parse_patent_file, inputs=patent_file, outputs=parse_result)
    ref_add_btn.click(fn=add_reference_file, inputs=[ref_file, ref_novelty, ref_inventive], outputs=ref_result).then(fn=get_reference_table, outputs=ref_table).then(fn=lambda: gr.update(value=None), outputs=ref_file)
    ref_clear_btn.click(fn=clear_references, outputs=ref_result).then(fn=lambda: [], outputs=ref_table)
    start_btn.click(fn=_run_exam, inputs=[patent_file, ref_file, model_selector, user_state,
                                          step_contrast, step_sufficiency, step_subject_utility, step_clarity],
                    outputs=[progress_info, live_output, report_download, report_display, step_timeline],
                    show_progress="hidden")
    resume_btn.click(fn=_resume_exam, inputs=[user_state],
                     outputs=[progress_info, live_output, report_download, report_display, step_timeline],
                     show_progress="hidden")

    # ---- Reports (Tab 4) ----
    def _refresh_history(state):
        uid = _user_id(state)
        return load_history(uid)

    def _delete_task(state, task_id):
        uid = _user_id(state)
        return delete_task(uid, task_id)

    def _view_task(task_id):
        return view_task(task_id)

    async def _on_row_select(evt: gr.SelectData, state):
        uid = _user_id(state)
        if not uid:
            yield gr.update(), gr.update(), "", "", gr.update(), "", gr.update()
            return
        tasks = storage.list_tasks_by_user(uid, 100)
        row_idx = evt.index[0]
        col_idx = evt.index[1]
        if row_idx >= len(tasks):
            yield gr.update(), gr.update(), "", "", gr.update(), "", gr.update()
            return
        task_id = tasks[row_idx]["task_id"]
        task_app_id = tasks[row_idx].get("app_id", "") or ""
        if col_idx == 7:
            configs = get_api_manager(uid).get_all()
            model_name = configs[0].name if configs else ""
            if not model_name:
                yield gr.update(), gr.update(), "", task_id, gr.update(), "❌ 没有可用模型", gr.update()
                return
            file_choices = []
            file_values = []
            if task_app_id:
                file_set = app_manager.get_file_set(task_app_id)
                file_choices = [(FILE_TYPE_DISPLAY.get(k, k), k) for k in file_set.available_types]
                file_values = [k for k in file_set.available_types]
            yield (
                gr.update(), gr.update(), "", task_id, model_name,
                "🔄 已填充，点击下方「重新审查」按钮开始",
                gr.update(choices=file_choices, value=file_values),
            )
        else:
            html_render, status = view_task(task_id)
            yield html_render, status, task_id, task_id, gr.update(), "", gr.update()

    refresh_history_btn.click(fn=_refresh_history, inputs=[user_state], outputs=history_table)
    delete_task_btn.click(fn=_delete_task, inputs=[user_state, task_id_to_delete], outputs=[history_table, history_msg])
    view_task_btn.click(fn=_view_task, inputs=task_id_view, outputs=[report_preview, history_status])
    history_table.select(fn=_on_row_select, inputs=[user_state], outputs=[report_preview, history_status, task_id_view, retry_task_id, retry_model_dropdown, retry_msg, retry_file_select])

    async def _on_retry(task_id, model_name, state, selected_types):
        uid = _user_id(state)
        if not uid:
            yield "请先登录", "", None, gr.update(), gr.update()
            return
        async for val in retry_task_fn(task_id, model_name, uid, selected_types=selected_types):
            yield val

    retry_btn.click(
        fn=_on_retry,
        inputs=[retry_task_id, retry_model_dropdown, user_state, retry_file_select],
        outputs=[retry_msg, retry_live_output, retry_report_download, report_preview, retry_step_timeline],
        show_progress="hidden",
    )

    # ---- Resume check: show/hide resume button based on patent loaded ----
    def _check_resume(state):
        uid = _user_id(state)
        if not uid or session.patent is None:
            return gr.update(visible=False)
        patent_name = session.patent.title or session.patent.filename
        task = storage.get_incomplete_task(patent_name, uid)
        if task is not None:
            return gr.update(visible=True, value=f"↩️ 继续上次审查（{task['task_id'][:8]}...）")
        return gr.update(visible=False)

    parse_btn.click(fn=_check_resume, inputs=[user_state], outputs=resume_btn)
    ref_add_btn.click(fn=_check_resume, inputs=[user_state], outputs=resume_btn)
    ref_clear_btn.click(fn=_check_resume, inputs=[user_state], outputs=resume_btn)

    # ---- Quick Compare (Tab 6) ----
    def _refresh_quick_model(state):
        uid = _user_id(state)
        if not uid:
            return gr.update(choices=[], value="")
        configs = get_api_manager(uid).get_all()
        choices = [c.name for c in configs]
        val = configs[0].name if configs else ""
        return gr.update(choices=choices, value=val)

    app.load(fn=_refresh_quick_model, inputs=[user_state], outputs=quick_model)

    novelty_only_btn.click(
        fn=quick_compare,
        inputs=[claims_input, ref_input, quick_model, quick_novelty_mode],
        outputs=[quick_status, quick_result],
        show_progress="hidden",
    )
    inventive_only_btn.click(
        fn=quick_compare,
        inputs=[claims_input, ref_input, quick_model, quick_inventive_mode],
        outputs=[quick_status, quick_result],
        show_progress="hidden",
    )
    both_btn.click(
        fn=quick_compare,
        inputs=[claims_input, ref_input, quick_model, quick_both_mode],
        outputs=[quick_status, quick_result],
        show_progress="hidden",
    )

    # ================================================================
    # Formality Check Handler
    # ================================================================

    def _make_diag_md(report):
        """从 ProofreadingReport 生成诊断 Markdown。"""
        section_labels = {"description": "说明书", "claims": "权利要求书", "abstract": "摘要", "full_text": "全文"}
        if not report.section_chars:
            return ""
        chars = [f"{section_labels.get(k,k)} {v}字" for k,v in report.section_chars.items()]
        parts = [f"📊 检查了 {len(report.section_chars)} 个章节: {' | '.join(chars)}"]
        if report.warnings:
            parts.append(f"*{' | '.join(report.warnings[:3])}*")
        return "\n\n".join(parts)

    def _issues_to_md(issues, threshold=0.0):
        """将过滤后的 ProofreadingIssue 列表转为 Markdown 表格字符串。"""
        layer_map = {"rule": "规则", "statistical": "统计", "deep": "深度"}
        filtered = [i for i in issues if i.confidence >= threshold]
        if not filtered:
            return "_当前阈值下无匹配问题_"
        rows = ["| 置信度 | 类型 | 章节 | 页码 | 原文节选 | 建议 |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |"]
        for i in filtered:
            pct = f"{i.confidence*100:.0f}%"
            layer_label = layer_map.get(i.layer, "未知")
            issue_label = f"{layer_label}-疑似{i.issue_type}"
            orig = i.original.replace("\n", " ")[:60]
            sugg = i.suggested.replace("\n", " ")[:60]
            rows.append(f"| {pct} | {issue_label} | {i.section} | {i.page} | {orig} | {sugg} |")
        return "\n".join(rows)

    def _run_formality_check(pdf_file):
        if pdf_file is None:
            return "请先上传 PDF 文件", "", "", "", "", "", "", "", "", False, "", "", "[]"
        path = pdf_file.name if hasattr(pdf_file, 'name') else pdf_file
        try:
            from src.formality.pdf_extractor import extract_from_pdf
            patent = extract_from_pdf(path)

            # ---- 形式缺陷检查 (原系统) ----
            from src.formality.pdf_extractor import parse_request_form
            from src.formality.checker import ALL_RULE_GROUPS, _guess_title
            from src.formality.models import FormalityReport, ExaminationReport, CheckResult
            request_text = patent.get("request_form") or ""
            request = parse_request_form(request_text)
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
                            detail=f"检查过程异常：{e}", suggestion="请人工核实",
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
                formality_report.warnings.append("未找到「发明专利请求书」节，著录项目检查可能不完整")
            if not patent.get("drawings"):
                formality_report.warnings.append("未找到「说明书附图」节，附图相关检查跳过")
            if not patent.get("description"):
                formality_report.warnings.append("未找到「说明书」节，说明书相关检查跳过")

            summary = format_formality_summary(formality_report)
            status = f"✅ 检查完成：发现 {formality_report.summary.failed} 项问题（共 {formality_report.summary.total_checks} 项）" if formality_report.summary.failed else f"✅ 检查完成：全部 {formality_report.summary.total_checks} 项通过"
            pdf_html = render_pdf_pages_html(path, scale=1.2)

            cat_order = ["著录项目", "说明书", "权利要求书", "说明书附图", "其他/意识形态/摘要附图"]
            cat_outputs = []
            for cat in cat_order:
                cr = formality_report.category_reports.get(cat)
                if cr is None:
                    cat_outputs.append("<p style='color:#999;'>未检查</p>")
                    continue
                cat_outputs.append(_format_category_results(cat, cr))

            # ---- 文本质量检查 (新系统) ----
            proof_report = run_proofreading(patent)
            state_json = serialize_proofreading_report(proof_report)
            diag_md = _make_diag_md(proof_report)
            proof_md = _issues_to_md(proof_report.issues, threshold=0.0)
            combined_md = diag_md + "\n\n" + proof_md if proof_md else diag_md

            with open("/tmp/proof_debug.json", "w", encoding="utf-8") as _f:
                _f.write(state_json)

            # ---- Build unified issues list for annotation ----
            unify_map = {
                "description": "说明书", "claims": "权利要求书",
                "abstract": "说明书摘要", "request_form": "发明专利请求书",
                "full_text": "全文",
            }
            unified_issues = []
            cat_order = ["著录项目", "说明书", "权利要求书", "说明书附图", "其他"]
            for cat in cat_order:
                cr = formality_report.category_reports.get(cat)
                if cr is None:
                    continue
                for r in cr.results:
                    if r.passed:
                        continue
                    p = (r.page + 1) if r.page is not None else None
                    unified_issues.append({
                        "page": p, "original": r.matched_text or "",
                        "detail": f"{r.title}: {r.detail}",
                        "suggested": r.suggestion or "",
                        "issue_type": r.title, "layer": "formality",
                        "confidence": 1.0, "section": cat,
                        "severity": r.severity or "warning",
                    })
            for i in proof_report.issues:
                conf = getattr(i, 'confidence', 1.0)
                sev = "error" if conf >= 0.8 else "warning" if conf >= 0.6 else "info"
                sec = unify_map.get(getattr(i, 'section', ''), getattr(i, 'section', ''))
                p = max(getattr(i, 'page', None) or 0, 0) + 1
                unified_issues.append({
                    "page": p, "original": getattr(i, 'original', '') or '',
                    "detail": getattr(i, 'detail', '') or '',
                    "suggested": getattr(i, 'suggested', '') or '',
                    "issue_type": getattr(i, 'issue_type', '') or '',
                    "layer": getattr(i, 'layer', 'formality'),
                    "confidence": conf, "section": sec, "severity": sev,
                    "position": getattr(i, 'position'),
                    "section_key": getattr(i, 'section', ''),
                })
            for iss in unified_issues:
                position = iss.get("position")
                section_key = iss.get("section_key")
                if position is not None and section_key:
                    p = patent.page_for_position(section_key, position)
                    if p is not None:
                        iss["page"] = p + 1
                else:
                    orig = iss.get("original", "")
                    if not orig:
                        continue
                    p = patent.page_for_text(orig)
                    if p is not None:
                        iss["page"] = p + 1
            annotation_data = json.dumps({
                "patent_title": formality_report.patent_title,
                "issues": unified_issues,
            }, ensure_ascii=False)
            with open("/tmp/annotation_ready.json", "w", encoding="utf-8") as _f:
                _f.write(annotation_data)

            json_path = save_formality_report(formality_report, path)
            return (status, pdf_html, summary,
                    cat_outputs[0], cat_outputs[1], cat_outputs[2], cat_outputs[3], cat_outputs[4],
                    combined_md, True, f"💾 报告已保存至 {os.path.basename(json_path)}", json_path, state_json)
        except Exception as e:
            tb = traceback.format_exc()
            with open("/tmp/formality_error.log", "w", encoding="utf-8") as _ef:
                _ef.write(tb)
            return (f"❌ 检查失败：{e}", "", "", "", "", "", "", "", "", False, "", "", "[]")

    def _format_category_results(category: str, cat_report) -> str:
        if cat_report.failed == 0:
            return "<p style='color:#4caf50;font-size:16px;'>✅ 全部通过</p>"
        parts = [f"<p style='color:#e74c3c;font-weight:bold;'>发现 {cat_report.failed} 项问题</p>"]
        for r in cat_report.results:
            if r.passed:
                continue
            severity_icon = {"error": "❌", "warning": "⚠️"}.get(r.severity, "❓")
            sev_color = {"error": "#e74c3c", "warning": "#f39c12"}.get(r.severity, "#999")
            page_match = re.search(r'第\s*(\d+)\s*页', r.location)
            if page_match:
                page = page_match.group(1)
                onclick = f" onclick='scrollLeftToPage({page})'"
                cursor = "pointer"
                page_hint = f"<div style='margin-top:4px;font-size:11px;color:#1a73e8;'>📄 点击跳转到第{page}页</div>"
            else:
                onclick = ""
                cursor = "default"
                page_hint = ""
            parts.append(
                f"<div{onclick} class='formality-proof-link' "
                f"style='cursor:{cursor};border:1px solid #e0e0e0;border-radius:6px;padding:10px;margin:8px 0;"
                f"border-left:4px solid {sev_color};'>"
                f"<div style='font-weight:bold;font-size:14px;'>{severity_icon} {r.title} "
                f"<span style='font-size:12px;color:#999;'>{r.rule_id}</span></div>"
                f"<div style='margin-top:6px;font-size:13px;'><b>详情</b>: {r.detail}</div>"
                f"<div style='margin-top:4px;font-size:13px;'><b>修改建议</b>: {r.suggestion}</div>"
                f"<div style='margin-top:4px;font-size:12px;color:#666;'><b>位置</b>: {r.location}</div>"
                f"{page_hint}"
                f"</div>"
            )
        return "\n".join(parts)

    def _build_diag_md(section_chars: dict, warnings: list) -> str:
        """从 state_json 中提取诊断 Markdown。"""
        section_labels = {"description": "说明书", "claims": "权利要求书", "abstract": "摘要", "full_text": "全文"}
        if not section_chars:
            return ""
        chars = [f"{section_labels.get(k,k)} {v}字" for k,v in section_chars.items()]
        parts = [f"📊 检查了 {len(section_chars)} 个章节: {' | '.join(chars)}"]
        if warnings:
            parts.append(f"*{' | '.join(warnings[:3])}*")
        return "\n\n".join(parts)

    def _filter_proofreading(threshold, state_json):
        if not state_json or state_json == "[]":
            return ""
        try:
            data = json.loads(state_json)
            diag = _build_diag_md(data.get("section_chars", {}), data.get("warnings", []))
            issues = data.get("issues", [])
            if not issues:
                return diag + "\n\n_当前阈值下无匹配问题_" if diag else "_当前阈值下无匹配问题_"
            layer_map = {"rule": "规则", "statistical": "统计", "deep": "深度"}
            rows = ["| 置信度 | 类型 | 章节 | 页码 | 原文节选 | 建议 |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- |"]
            for i in issues:
                if i.get("confidence", 0) < threshold:
                    continue
                pct = f"{i['confidence']*100:.0f}%"
                layer_label = layer_map.get(i.get("layer",""), "未知")
                issue_label = f"{layer_label}-疑似{i.get('issue_type','')}"
                orig = i.get("original","").replace("\n", " ")[:60]
                sugg = i.get("suggested","").replace("\n", " ")[:60]
                rows.append(f"| {pct} | {issue_label} | {i.get('section','')} | {i.get('page',1)} | {orig} | {sugg} |")
            table = "\n".join(rows)
            return diag + "\n\n" + table if diag else table
        except Exception as e:
            return f"❌ 过滤出错: {e}"

    async def _chat_respond(message, history, state, model_name):
        if not message or not message.strip():
            yield history, gr.update(value=""), "等待输入..."
            return
        uid = _user_id(state)
        if not uid:
            history.append({"role": "assistant", "content": "请先登录。"})
            yield history, gr.update(value=""), ""
            return
        mgr = get_api_manager(uid)
        if model_name:
            cfg = mgr.get_by_name(model_name)
            if not cfg:
                history.append({"role": "assistant", "content": f"❌ 模型 '{model_name}' 不存在，请重新选择。"})
                yield history, gr.update(value=""), ""
                return
            configs = [cfg]
        else:
            configs = mgr.get_active()
        if not configs:
            history.append({"role": "assistant", "content": "❌ 没有可用的 API 配置，请先前往「API 管理」添加。"})
            yield history, gr.update(value=""), ""
            return

        llm_manager = LLMManager(configs)
        engine = ChatEngine(llm_manager)

        processed = message
        for hook in engine.hooks:
            processed = hook.on_user_message(processed)
        if not processed:
            yield history, gr.update(value=""), ""
            return

        history.append({"role": "user", "content": processed})
        history.append({"role": "assistant", "content": ""})
        yield history, gr.update(value=""), "⏳ 思考中（0s）"

        global _chat_cancel_event
        _chat_cancel_event = asyncio.Event()

        queue: asyncio.Queue = asyncio.Queue()
        t0 = time.time()
        done = False
        full = ""

        async def stream_task():
            nonlocal full
            try:
                async for token in engine.chat_stream(history):
                    if _chat_cancel_event and _chat_cancel_event.is_set():
                        await queue.put(("cancel",))
                        return
                    full += token
                    history[-1]["content"] = full
                    await queue.put(("token",))
                await queue.put(("done",))
            except Exception:
                tb = traceback.format_exc()
                with open("/tmp/chat_error.log", "w", encoding="utf-8") as f:
                    f.write(tb)
                await queue.put(("error", tb))

        async def heartbeat():
            while not done:
                await asyncio.sleep(1)
                await queue.put(("elapsed",))

        stream = asyncio.create_task(stream_task())
        hb = asyncio.create_task(heartbeat())

        try:
            while True:
                item = await queue.get()
                typ = item[0]
                if typ == "token":
                    yield history, gr.update(value=""), f"⏳ 思考中（{time.time()-t0:.0f}s）"
                elif typ == "elapsed":
                    yield history, gr.update(value=""), f"⏳ 思考中（{time.time()-t0:.0f}s）"
                elif typ == "cancel":
                    history[-1]["content"] = f"{full}\n\n⏹ 已停止" if full else "⏹ 已停止"
                    yield history, gr.update(value=""), "⏹ 已停止"
                    break
                elif typ == "done":
                    yield history, gr.update(value=""), f"✅ 回复完成（{time.time()-t0:.0f}s）"
                    break
                elif typ == "error":
                    tb = item[1]
                    history[-1]["content"] = f"❌ 对话出错:\n```\n{tb}\n```"
                    yield history, gr.update(value=""), "❌ 出错"
                    break
        finally:
            done = True
            hb.cancel()
            stream.cancel()

        for hook in engine.hooks:
            hook.on_ai_response(processed, full)

    formality_btn.click(
        fn=_run_formality_check,
        inputs=[formality_pdf],
        outputs=[
            formality_status, formality_pdf_viewer, formality_summary,
            formality_r1, formality_r2, formality_r3, formality_r4, formality_r5,
            formality_diag,
            formality_save_btn, formality_save_status, formality_json_path, formality_state,
        ],
        show_progress="hidden",
    )

    formality_conf_slider.input(
        fn=_filter_proofreading,
        inputs=[formality_conf_slider, formality_state],
        outputs=[formality_diag],
        show_progress="hidden",
    )

    # ---- 标注管理 ----
    ann_repo = AnnotationRepo()

    def _ann_load_issues(path) -> tuple[list, str, str]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            return [], f"❌ 加载失败: {e}", ""
        if isinstance(data, list):
            issues = data
            title = ""
        else:
            issues = data.get("issues", [])
            title = data.get("patent_title", "")
        df = []
        for iss in issues:
            p = str(iss.get("page", "") or "")
            orig = (iss.get("original", "") or "").replace("\n", " ")[:80]
            itype = iss.get("issue_type", "")
            sec = iss.get("section", "")
            conf = f"{iss.get('confidence', 1.0)*100:.0f}%"
            sev = iss.get("severity", "")
            df.append([p, orig, itype, sec, conf, sev, "", ""])
        cnt = len(issues)
        stats = f"- **待标注问题**: {cnt} 个\n- **案件**: {title}"
        return df, f"✅ 已加载 {cnt} 个问题", stats

    def _refresh_ann_stats(df_data):
        total = len(df_data)
        fp = sum(1 for r in df_data if len(r) >= 7 and r[6] == "fp")
        fn = sum(1 for r in df_data if len(r) >= 7 and r[6] == "fn")
        return f"- **总计**: {total} | **误报(FP)**: {fp} | **遗漏(FN)**: {fn}"

    load_btn.click(
        fn=lambda: _ann_load_issues("/tmp/annotation_ready.json"),
        outputs=[ann_df, ann_status, ann_stats],
        show_progress="hidden",
    )

    ann_upload.change(
        fn=lambda f: _ann_load_issues(f.name if hasattr(f, 'name') else f) if f else ([], "", "请上传 JSON 文件"),
        inputs=[ann_upload],
        outputs=[ann_df, ann_status, ann_stats],
        show_progress="hidden",
    )

    add_fn_btn.click(
        fn=lambda case_id, itype, page, conf, orig, sugg, note, df_data: (
            _ann_append_fn(df_data, case_id, itype, page, conf, orig, sugg, note)
        ),
        inputs=[ann_case_id, fn_issue_type, fn_page, fn_confidence,
                fn_original, fn_suggested, fn_note, ann_df],
        outputs=[ann_df, fn_issue_type, fn_page, fn_original, fn_suggested, fn_note, ann_status],
        show_progress="hidden",
    )

    def _ann_append_fn(df_data, case_id, itype, page, conf, orig, sugg, note):
        full_type = itype
        group_label = ""
        for grp_label, types in ISSUE_TYPE_GROUPS:
            if full_type.startswith(f"[{grp_label}] "):
                group_label = grp_label
                full_type = full_type[len(grp_label) + 3:]
                break
        if not full_type:
            full_type = itype
        page_str = str(int(page)) if page else ""
        conf_str = f"{conf*100:.0f}%" if conf else "100%"
        orig_trim = (orig or "").replace("\n", " ")[:80]
        sugg_trim = (sugg or "").replace("\n", " ")[:80]
        if df_data is None:
            df_data = []
        df_data.append([page_str, orig_trim, full_type, group_label, conf_str, "fn", "fn", note or ""])
        status = f"✅ 已添加 FN: {full_type}"
        return df_data, "", None, "", "", "", status

    save_ann_btn.click(
        fn=lambda case_id, df_data: _ann_save(ann_repo, case_id, df_data),
        inputs=[ann_case_id, ann_df],
        outputs=[ann_status, ann_stats],
        show_progress="hidden",
    )

    def _ann_save(repo, case_id, df_data):
        if not case_id.strip():
            return "⚠️ 请输入案件编号", ""
        if not df_data:
            return "⚠️ 没有可保存的数据", ""
        annotations = []
        for r in df_data:
            if len(r) < 7:
                continue
            action = r[6].strip().lower() if r[6] else ""
            if action not in ("fp", "fn"):
                continue
            note = r[7] if len(r) >= 8 else ""
            annotations.append({
                "action": action,
                "page": int(r[0]) if r[0].strip().isdigit() else None,
                "original": r[1],
                "issue_type": r[2],
                "section": r[3],
                "confidence": float(r[4].replace("%", "")) / 100.0 if r[4] else None,
                "note": note,
            })
        if not annotations:
            return "⚠️ 未找到标注数据（请在「判断」列填写 fp 或 fn）", ""
        count = repo.save_annotations_batch(case_id, case_id, annotations)
        stats = _refresh_ann_stats(df_data)
        return f"✅ 已保存 {count} 条标注", stats

    export_ann_btn.click(
        fn=lambda case_id: _ann_export(ann_repo, case_id),
        inputs=[ann_case_id],
        outputs=[ann_status],
        show_progress="hidden",
    )

    def _ann_export(repo, case_id):
        if not case_id.strip():
            return "⚠️ 请输入案件编号"
        try:
            json_str = repo.export_json(case_id)
            path = f"/tmp/annotation_export_{case_id}.json"
            with open(path, "w", encoding="utf-8") as f:
                f.write(json_str)
            return f"✅ 已导出 {path}"
        except Exception as e:
            return f"❌ 导出失败: {e}"

    # ---- AI Chat (Tab 8) ----
    chat_send_btn.click(
        fn=_chat_respond,
        inputs=[chat_input, chatbot, user_state, chat_model_selector],
        outputs=[chatbot, chat_input, chat_status],
        show_progress="hidden",
    )
    chat_stop_btn.click(fn=_chat_stop, inputs=[], outputs=[])
    chat_clear_btn.click(
        fn=lambda: ([], "", "等待输入..."),
        outputs=[chatbot, chat_input, chat_status],
    )
    chat_input.submit(
        fn=_chat_respond,
        inputs=[chat_input, chatbot, user_state, chat_model_selector],
        outputs=[chatbot, chat_input, chat_status],
        show_progress="hidden",
    )

    # ---- Auto-login (page load) ----
    app.load(
        fn=auto_login_fn,
        inputs=[browser_session],
        outputs=[api_table, history_table, app_table, patent_app_dropdown, user_state, browser_session],
        show_progress="hidden",
    ).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
    ).then(
        fn=_check_resume, inputs=[user_state], outputs=resume_btn,
    ).then(
        fn=_refresh_quick_model, inputs=[user_state], outputs=quick_model,
    ).then(
        fn=_refresh_chat_model, inputs=[user_state], outputs=chat_model_selector,
    )

    # ================================================================
    # 预审案件管理事件
    # ================================================================
    case_repo = CaseRepo()

    _SORT_MAP = {
        "修改日期↓": ("updated_at", "DESC"),
        "修改日期↑": ("updated_at", "ASC"),
        "创建日期↓": ("created_at", "DESC"),
        "创建日期↑": ("created_at", "ASC"),
        "名称↑": ("case_name", "ASC"),
        "名称↓": ("case_name", "DESC"),
    }

    def _refresh_case_list(sort_val):
        sort_by, sort_dir = _SORT_MAP.get(sort_val, ("updated_at", "DESC"))
        cases = case_repo.list_cases(sort_by, sort_dir)
        ids = [c.id for c in cases]
        rows = [[c.case_name, c.status, c.created_at, c.updated_at] for c in cases]
        return ids, rows

    _detail_empty = ("", "", "进行中", "", "", "", "", "", "")

    def _clear_detail():
        return _detail_empty + ("请选择一个文件进行预览", "")

    def _fill_detail(case_id):
        c = case_repo.get_case(case_id)
        if not c:
            return _clear_detail()
        return (
            c.id, c.case_name, c.status,
            c.get_file("applicant_pdf").file_path if c.get_file("applicant_pdf") else "",
            c.get_file("applicant_word").file_path if c.get_file("applicant_word") else "",
            c.get_file("first_response").file_path if c.get_file("first_response") else "",
            c.get_file("rebuttal_pdf").file_path if c.get_file("rebuttal_pdf") else "",
            c.get_file("second_response").file_path if c.get_file("second_response") else "",
            c.get_file("search_report").file_path if c.get_file("search_report") else "",
            "请选择一个文件进行预览",
            "",
        )

    _detail_outputs = [
        selected_case_id, detail_case_name, detail_status,
        pdf_path, word_path, fr_path, rebuttal_path, sr_path, report_path,
        case_preview, case_msg,
    ]

    # 初始加载
    app.load(
        fn=lambda: _refresh_case_list("修改日期↓"),
        outputs=[case_list_ids, case_list],
    ).then(
        fn=lambda: "",
        outputs=[case_msg],
    )

    # 创建案件
    def _create_case(name, sort_val):
        ids, rows = _refresh_case_list(sort_val)
        if not name.strip():
            return "", ids, rows, "⚠️ 请输入案件名称"
        c = case_repo.create_case(name.strip())
        ids, rows = _refresh_case_list(sort_val)
        return "", ids, rows, f"✅ 已创建「{c.case_name}」"

    create_case_btn.click(
        fn=_create_case,
        inputs=[new_case_name_input, case_sort],
        outputs=[new_case_name_input, case_list_ids, case_list, case_msg],
    )

    # 删除案件
    def _delete_case(sort_val, sel_id):
        ids, rows = _refresh_case_list(sort_val)
        if not sel_id:
            return ids, rows, *_detail_empty + ("请选择一个文件进行预览", "⚠️ 请先选择案件")
        case_repo.delete_case(sel_id)
        ids, rows = _refresh_case_list(sort_val)
        return ids, rows, *_detail_empty + ("请选择一个文件进行预览", "✅ 已删除")

    delete_case_btn.click(
        fn=_delete_case,
        inputs=[case_sort, selected_case_id],
        outputs=[case_list_ids, case_list] + _detail_outputs,
    )

    # 刷新列表
    def _do_refresh(sort_val):
        ids, rows = _refresh_case_list(sort_val)
        return ids, rows, ""

    refresh_btn.click(
        fn=_do_refresh,
        inputs=[case_sort],
        outputs=[case_list_ids, case_list, case_msg],
    )

    # 选择案件（点击 Dataframe 行）
    def _select_case_data(evt: gr.SelectData, id_list):
        if not evt.index or not id_list:
            return _clear_detail()
        row_idx = evt.index[0]
        if row_idx >= len(id_list):
            return _clear_detail()
        return _fill_detail(id_list[row_idx])

    case_list.select(
        fn=_select_case_data,
        inputs=[case_list_ids],
        outputs=_detail_outputs,
    )

    # 保存修改
    def _save_detail(case_id, name, status, sort_val):
        ids, rows = _refresh_case_list(sort_val)
        if not case_id:
            return "⚠️ 请先选择案件", ids, rows
        case_repo.update_case(case_id, name.strip(), status)
        ids, rows = _refresh_case_list(sort_val)
        return "✅ 已保存", ids, rows

    save_detail_btn.click(
        fn=_save_detail,
        inputs=[selected_case_id, detail_case_name, detail_status, case_sort],
        outputs=[case_msg, case_list_ids, case_list],
    )

    # 排序切换
    case_sort.change(
        fn=_do_refresh,
        inputs=[case_sort],
        outputs=[case_list_ids, case_list, case_msg],
    )

    # ---- 文件上传 / 预览 / 移除 ----
    _UPLOAD_CFG = [
        ("applicant_pdf", pdf_upload, pdf_prev_btn, pdf_del_btn, pdf_path),
        ("applicant_word", word_upload, word_prev_btn, word_del_btn, word_path),
        ("first_response", fr_upload, fr_prev_btn, fr_del_btn, fr_path),
        ("rebuttal_pdf", rebuttal_upload, rebuttal_prev_btn, rebuttal_del_btn, rebuttal_path),
        ("second_response", sr_upload, sr_prev_btn, sr_del_btn, sr_path),
        ("search_report", report_upload, report_prev_btn, report_del_btn, report_path),
    ]

    def _handle_upload(file_data, case_id, file_type):
        if file_data is None or not case_id:
            return *_clear_detail(), "⚠️ 请先选择案件"
        if isinstance(file_data, dict):
            orig_name = file_data.get("name", "file")
            temp_path = file_data.get("path", "")
        else:
            orig_name = getattr(file_data, "name", "file")
            temp_path = str(file_data)
        if not temp_path or not os.path.isfile(temp_path):
            return *_clear_detail(), "❌ 上传文件无效"
        dest_dir = os.path.join("data", "case_files", case_id, file_type)
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, orig_name)
        base, ext = os.path.splitext(orig_name)
        counter = 1
        while os.path.exists(dest):
            dest = os.path.join(dest_dir, f"{base}_{counter}{ext}")
            counter += 1
        shutil.copy(temp_path, dest)
        case_repo.set_file_path(case_id, file_type, dest)
        return *_fill_detail(case_id), f"✅ 已上传: {orig_name}"

    def _preview_file(case_id, file_type):
        if not case_id:
            return "⚠️ 请先选择案件"
        c = case_repo.get_case(case_id)
        if not c:
            return "⚠️ 案件不存在"
        f = c.get_file(file_type)
        if not f or not f.file_path:
            return "⚠️ 该文件尚未注册"
        if f.is_word:
            return preview_doc(f.file_path)
        elif f.is_pdf:
            return preview_pdf(f.file_path)
        return "⚠️ 不支持的文件格式"

    def _remove_file(case_id, file_type):
        if not case_id:
            return "⚠️ 请先选择案件"
        if case_repo.remove_file(case_id, file_type):
            return "✅ 已移除文件注册"
        return "⚠️ 文件尚未注册"

    for ft, up_btn, prev_btn, del_btn, _ in _UPLOAD_CFG:
        up_btn.upload(
            fn=lambda file, case_id, ft=ft: _handle_upload(file, case_id, ft),
            inputs=[up_btn, selected_case_id],
            outputs=_detail_outputs + [case_msg],
        )
        prev_btn.click(
            fn=lambda case_id, ft=ft: _preview_file(case_id, ft),
            inputs=[selected_case_id],
            outputs=[case_preview],
        )
        del_btn.click(
            fn=lambda case_id, ft=ft: _remove_file(case_id, ft),
            inputs=[selected_case_id],
            outputs=[case_msg],
        )


if __name__ == "__main__":
    app.queue(default_concurrency_limit=5)
    app.launch(server_name="0.0.0.0", server_port=7860, theme=gr.themes.Soft(), share=False, css=CUSTOM_CSS,
               js="""
function scrollLeftToPage(p) {
    const col = document.querySelector('#formality-left-col');
    const el = document.getElementById('formality-page-' + p);
    if (!col || !el) return;
    col.scrollTop = el.offsetTop - 10;
    el.style.transition = 'box-shadow 0.5s';
    el.style.boxShadow = '0 0 0 4px #ff9800';
    setTimeout(function() { el.style.boxShadow = 'none'; }, 2000);
}
""")
