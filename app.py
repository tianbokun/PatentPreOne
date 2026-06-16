import asyncio
import os
import tempfile
import json
import time
import uuid
import traceback
import html
from typing import Optional

import gradio as gr

from src.llm.client import LLMManager, LLMClient
from src.llm.config_manager import APIConfigManager, APIConfig
from src.llm.provider_registry import ProviderRegistry
from src.parser.patent_parser import PatentParser, PatentDocument, ReferenceDocument
from src.rag.knowledge_base import KnowledgeBase
from src.pipeline.orchestrator import PatentExamPipeline
from src.pipeline.state import PipelineState
from src.reporter.generator import generate_html_report, generate_markdown_report
from src.storage.manager import TaskManager
from src.storage.user_manager import UserManager
from src.storage.app_manager import AppManager

# Paths
DB_PATH = os.path.join(
    os.path.dirname(__file__), "data", "app.db"
)
APPS_DIR = os.path.join(
    os.path.dirname(__file__), "data", "applications"
)
TASKS_DB_DIR = os.path.join(
    os.path.dirname(__file__), "data", "tasks"
)

# Global instances
knowledge_base = KnowledgeBase()

# Try to load cached KB chunks (fast, no model download)
try:
    knowledge_base.build()
except Exception as e:
    print(f"KB init warning (lazy): {e}")

storage = TaskManager()
user_manager = UserManager(DB_PATH)
app_manager = AppManager(DB_PATH, APPS_DIR)

_USER_CACHE: dict[str, dict] = {}  # user_id -> {user_id, username}


def get_api_manager(user_id: str) -> APIConfigManager:
    return APIConfigManager(user_id=user_id, db_path=DB_PATH)


def _ensure_api_configs(user_id: str):
    """Import legacy JSON configs on first access if DB is empty."""
    mgr = get_api_manager(user_id)
    if not mgr.get_all():
        legacy = APIConfigManager()
        for c in legacy.get_all():
            try:
                mgr.add(c)
            except ValueError:
                pass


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
    _ensure_api_configs(user["user_id"])
    api_list = refresh_api_list_fn(user["user_id"])
    history = load_history_fn(user["user_id"])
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
    _ensure_api_configs(user["user_id"])
    api_list = refresh_api_list_fn(user["user_id"])
    history = load_history_fn(user["user_id"])
    app_list = load_app_list_fn(user["user_id"])
    all_apps = app_manager.list_by_user(user["user_id"])
    app_choices = [f"{a['app_id']} | {a['patent_title'] or '无标题'} | {a['applicant_name'] or '-'}" for a in all_apps]
    return (
        gr.update(value=api_list),
        gr.update(value=history),
        gr.update(value=app_list),
        gr.update(choices=app_choices, value=None),
        user,
        {"is_logged_in": True, "token": token, "username": user["username"]},
    )


# ============================================================
# Tab 1: API 管理
# ============================================================
def refresh_api_list_fn(user_id: str) -> list[list]:
    mgr = get_api_manager(user_id)
    configs = mgr.get_all()
    rows = []
    for c in configs:
        status = "✓ 可用" if c.is_active else "✗ 禁用"
        rows.append([c.name, c.base_url, c.model, status])
    return rows


def add_api_config_fn(user_id: str, name, base_url, api_key, model, model_fallback):
    mgr = get_api_manager(user_id)
    model_name = model if model and model != "(无可用模型)" else model_fallback
    if not name or not base_url or not api_key or not model_name:
        return "请填写所有字段", refresh_api_list_fn(user_id)
    try:
        mgr.add(APIConfig(name=name, base_url=base_url, api_key=api_key, model=model_name))
        return f"✅ 已添加: {name}", refresh_api_list_fn(user_id)
    except ValueError as e:
        return f"❌ {e}", refresh_api_list_fn(user_id)


def remove_api_config_fn(user_id: str, name):
    mgr = get_api_manager(user_id)
    mgr.remove(name)
    return refresh_api_list_fn(user_id)


def update_api_config_fn(user_id: str, name: str, new_model: str):
    mgr = get_api_manager(user_id)
    config = mgr.get_by_name(name)
    if not config:
        return "❌ 未找到配置", refresh_api_list_fn(user_id)
    if not new_model:
        return "❌ 请输入新模型名称", refresh_api_list_fn(user_id)
    updated = APIConfig(
        name=config.name, base_url=config.base_url, api_key=config.api_key,
        model=new_model, is_active=config.is_active, timeout=config.timeout,
    )
    mgr.update(name, updated)
    return f"✅ 已更新: {name} → 模型 {new_model}", refresh_api_list_fn(user_id)


async def test_and_fetch_models(name, base_url, api_key):
    if not name or not base_url or not api_key:
        return "请填写名称、Base URL 和 API Key", [], gr.update(visible=False), gr.update(visible=True, value="")

    config = APIConfig(name=name, base_url=base_url, api_key=api_key, model="test")
    try:
        result, models = await LLMClient.test_and_fetch_models(config)
        if models:
            models.sort()
            msg = f"✅ 连接成功！可用模型 ({len(models)} 个)：请从下拉列表选择"
            return (
                msg,
                models,
                gr.update(choices=models, value=models[0], interactive=True, visible=True),
                gr.update(visible=False),
            )
        else:
            msg = f"✅ 连接成功: {result}\n⚠️ 该 API 不支持自动获取模型列表，请在下方手动输入模型名称"
            return (
                msg,
                [],
                gr.update(visible=False),
                gr.update(visible=True, value=""),
            )
    except Exception as e:
        return (
            f"❌ 连接失败: {str(e)}",
            [],
            gr.update(visible=False),
            gr.update(visible=True, value=""),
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
        rows.append([
            a["app_id"][:8] + "...",
            a["patent_title"] or "-",
            a["applicant_name"] or "-",
            a["patent_filename"] or "-",
            a["created_at"],
        ])
    return rows


def search_apps_fn(user_id: str, keyword: str) -> list[list]:
    apps = app_manager.search(user_id, keyword) if keyword.strip() else app_manager.list_by_user(user_id)
    rows = []
    for a in apps:
        rows.append([
            a["app_id"],
            a["patent_title"] or "-",
            a["applicant_name"] or "-",
            a["patent_filename"] or "-",
            a["created_at"],
        ])
    return rows


def create_app_fn(user_id: str, applicant_name: str, patent_title: str, file_obj) -> str:
    filepath = file_obj.name if file_obj else None
    try:
        app_id = app_manager.create(
            user_id=user_id,
            applicant_name=applicant_name,
            patent_title=patent_title,
            source_filepath=filepath,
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
    return [f"{a['app_id']} | {a['patent_title'] or '无标题'} | {a['applicant_name'] or '-'}" for a in apps]


# ============================================================
# Tab 3 / Tab 4 helpers (reports / history)

def load_history_fn(user_id: str) -> list[list]:
    tasks = storage.list_tasks_by_user(user_id, 100)
    rows = []
    for t in tasks:
        results = json.loads(t["results_json"]) if t["results_json"] else []
        summary = TaskManager.summarize_results(results) if results else ""
        refs_data = json.loads(t.get("references_json") or "[]")
        ref_summary = f"{len(refs_data)}份" if refs_data else "无"
        rows.append([
            t["task_id"],
            t["patent_name"],
            t["model_name"],
            t["created_at"],
            t["completed_at"],
            {"running": "⏳ 进行中", "completed": "✅ 完成", "failed": "❌ 失败"}.get(t["status"], t["status"]),
            summary,
            "🔄",
            ref_summary,
        ])
    return rows


def view_task_fn(task_id: str) -> tuple[str, str]:
    task = storage.get_task(task_id)
    if task is None:
        return "<p style='color:red;'>任务不存在</p>", "❌ 任务不存在"

    status_map = {"running": "⏳ 进行中", "completed": "✅ 完成", "failed": "❌ 失败"}
    status_icon = status_map.get(task["status"], task["status"])

    # References
    refs_data = json.loads(task.get("references_json") or "[]")
    refs_lines = []
    for r in refs_data:
        flags = []
        if r.get("for_novelty"):
            flags.append("新颖性")
        if r.get("for_inventive"):
            flags.append("创造性")
        flag_str = f" ({', '.join(flags)})" if flags else ""
        refs_lines.append(f"<li>{html.escape(r.get('filename', '-'))}{flag_str}</li>")
    refs_html = f"""<tr><td style="padding:4px 8px;font-weight:bold;color:#555;">对比文件</td><td>{'无' if not refs_lines else f'<ul style="margin:4px 0;padding-left:20px;">{"".join(refs_lines)}</ul>'}</td></tr>"""

    # Input Info
    input_html = f"""
    <div style="border:1px solid #d0d0d0;border-radius:8px;padding:16px;margin-bottom:16px;background:#fafafa;">
        <h4 style="margin:0 0 12px 0;">📋 输入信息</h4>
        <table style="width:100%;border-collapse:collapse;font-size:14px;">
            <tr><td style="padding:4px 8px;font-weight:bold;width:120px;color:#555;">专利名称</td><td>{task['patent_name'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">文件名</td><td>{task['patent_filename'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">模型</td><td>{task['model_name'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">开始时间</td><td>{task['created_at'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">完成时间</td><td>{task['completed_at'] or '进行中...'}</td></tr>
            {refs_html}
        </table>
    </div>
    """

    # Process Info
    live = (task.get("live_output") or "").strip()
    if live:
        escaped = html.escape(live)
        process_html = f"""
        <div style="border:1px solid #d0d0d0;border-radius:8px;padding:16px;margin-bottom:16px;background:#fafafa;">
            <h4 style="margin:0 0 12px 0;">🔄 过程信息</h4>
            <pre style="background:#f0f0f0;padding:12px;border-radius:4px;max-height:400px;overflow:auto;white-space:pre-wrap;font-size:13px;line-height:1.5;margin:0;">{escaped}</pre>
        </div>
        """
    else:
        hint = "⏳ 审查进行中，尚无过程记录" if task["status"] == "running" else "无过程记录"
        process_html = f"""
        <div style="border:1px solid #d0d0d0;border-radius:8px;padding:16px;margin-bottom:16px;background:#fafafa;">
            <h4 style="margin:0 0 12px 0;">🔄 过程信息</h4>
            <p style="color:gray;margin:0;">{hint}</p>
        </div>
        """

    # Result Info
    if task["status"] == "completed":
        results = json.loads(task["results_json"]) if task["results_json"] else []
        count_total = len(results)
        count_pass = sum(1 for r in results if r.get("passed"))
        count_fail = count_total - count_pass
        summary_line = f"共计 {count_total} 项审查 | ✅ 通过 {count_pass} | ❌ 不通过 {count_fail}"
        report_content = storage.get_report_html(task_id)
        result_html = f"""
        <div style="border:1px solid #c3e6cb;border-radius:8px;padding:16px;margin-bottom:16px;background:#f6fff6;">
            <h4 style="margin:0 0 12px 0;color:#155724;">✅ 结果信息</h4>
            <p style="margin:0 0 8px 0;font-weight:bold;">{summary_line}</p>
            <div style="border-top:1px solid #c3e6cb;padding-top:12px;">
                {report_content}
            </div>
        </div>
        """
    elif task["status"] == "failed":
        error = html.escape(task.get("error_message") or "未知错误")
        result_html = f"""
        <div style="border:1px solid #f5c6cb;border-radius:8px;padding:16px;margin-bottom:16px;background:#fff6f6;">
            <h4 style="margin:0 0 12px 0;color:#721c24;">❌ 结果信息</h4>
            <pre style="background:#ffe8e8;padding:12px;border-radius:4px;white-space:pre-wrap;color:#721c24;font-size:13px;margin:0;overflow:auto;">{error}</pre>
        </div>
        """
    else:
        result_html = """
        <div style="border:1px solid #ffeeba;border-radius:8px;padding:16px;margin-bottom:16px;background:#fffef5;">
            <h4 style="margin:0 0 12px 0;color:#856404;">⏳ 结果信息</h4>
            <p style="margin:0;color:#856404;">审查正在进行中，请稍后刷新查看。</p>
        </div>
        """

    full_html = f"""
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:960px;margin:0 auto;">
        {input_html}
        {process_html}
        {result_html}
    </div>
    """
    return full_html, status_icon


def on_row_select_fn(evt: gr.SelectData, user_id: str):
    tasks = storage.list_tasks_by_user(user_id, 100)
    row_idx = evt.index[0]
    if row_idx < len(tasks):
        task_id = tasks[row_idx]["task_id"]
        html_render, status = view_task_fn(task_id)
        return html_render, status, task_id
    return "<p style='color:red;'>无效选择</p>", "❌ 无效选择", ""


def delete_task_handler_fn(user_id: str, task_id: str) -> tuple[list[list], str]:
    if not task_id:
        return load_history_fn(user_id), "请输入任务 ID"
    task = storage.get_task(task_id)
    if task and task.get("user_id", "") not in ("", user_id):
        return load_history_fn(user_id), "❌ 无权删除此任务"
    storage.delete_task(task_id)
    return load_history_fn(user_id), f"✅ 已删除: {task_id}"

# ============================================================
# Examination session
# ============================================================
def parse_patent_file(file_obj) -> str:
    if file_obj is None:
        return "请上传专利文件"
    try:
        session.patent = PatentParser.parse(file_obj.name)
        return f"✅ 解析成功\n{session.patent.summary()}"
    except Exception as e:
        return f"❌ 解析失败: {str(e)}"


def add_reference_file(file_obj, for_novelty, for_inventive) -> str:
    if file_obj is None:
        return "请选择对比文件"
    try:
        doc = PatentParser.parse_reference(file_obj.name)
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


async def run_examination(patent_file, model_name, user_id: str, progress=gr.Progress()):
    if session.patent is None:
        yield "请先上传并解析专利文件", "等待开始...", None, None
        return

    try:
        refs_json = json.dumps([
            {"filename": r.filename, "raw_text": r.raw_text, "title": r.title,
             "for_novelty": r.for_novelty, "for_inventive": r.for_inventive}
            for r in session.references
        ], ensure_ascii=False)

        task_id = storage.create_task(
            patent_name=session.patent.title or session.patent.filename,
            patent_filename=session.patent.filename,
            model_name=model_name,
            user_id=user_id,
            app_id=session.app_id,
            references_json=refs_json,
        )

        mgr = get_api_manager(user_id)
        llm_manager = LLMManager(mgr.get_active())
        pipeline = PatentExamPipeline(llm_manager, knowledge_base)
        session.pipeline = pipeline

        names = ["保护客体", "实用性", "充分公开", "清楚/支持", "新颖性", "创造性"]
        event_queue: asyncio.Queue = asyncio.Queue()

        def on_progress(name, percent):
            idx = names.index(name) if name in names else 0
            progress((idx + 1) / len(names), desc=f"正在审查: {name}")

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
        last_yield = 0.0

        def flush_live() -> str:
            return "\n".join(live_lines[-40:])

        async def run_pipeline():
            try:
                state = await pipeline.run(
                    patent=session.patent,
                    references=session.references,
                    model_name=model_name if model_name and model_name != "默认" else None,
                )
                session.state = state
                await event_queue.put(("done", state))
            except Exception as e:
                tb = traceback.format_exc()
                await event_queue.put(("error", f"{str(e)}\n\n```\n{tb}\n```"))

        pipeline_task = asyncio.create_task(run_pipeline())

        while True:
            item = await event_queue.get()

            if item[0] == "phase":
                _, name, phase = item
                if name != current_name:
                    current_name = name
                    live_lines.append(f"---\n## 🔍 审查: {name}")
                live_lines.append(f"- ⏳ {phase}")
                now = time.time()
                if now - last_yield > 0.15 or "审查完成" in phase:
                    yield f"⏳ 正在审查: {name}", flush_live(), None, None
                    last_yield = now

            elif item[0] == "token":
                _, name, token = item
                token_buffer += token
                if current_name != name:
                    current_name = name
                    live_lines.append(f"---\n## 🔍 审查: {name}")
                now = time.time()
                if (now - last_yield > 0.3) or ("\n" in token):
                    display = token_buffer.replace("\n", "\n  ")
                    live_lines.append(f"📝 `{display}`")
                    token_buffer = ""
                    yield f"⏳ LLM 响应中... ({name})", flush_live(), None, ""
                    last_yield = now

            elif item[0] == "done":
                _, state = item
                if token_buffer.strip():
                    live_lines.append(f"📝 `{token_buffer}`")
                token_buffer = ""
                full_log = "\n".join(live_lines[-200:])
                storage.update_live_output(task_id, full_log)

                try:
                    html_report = generate_html_report(state)
                    md_report = generate_markdown_report(state)
                    report_path = os.path.join(tempfile.gettempdir(), "patent_exam_report.html")
                    with open(report_path, "w", encoding="utf-8") as f:
                        f.write(html_report)
                    results_dict = state.to_report_dict()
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
                    yield "✅ 审查完成!", flush_live(), report_path, html_report
                except Exception as e:
                    tb = traceback.format_exc()
                    storage.fail_task(task_id, f"{str(e)}\n{tb}")
                    yield f"❌ 报告生成失败: {str(e)}", flush_live(), None, ""
                break

            elif item[0] == "error":
                _, msg = item
                if token_buffer.strip():
                    live_lines.append(f"📝 `{token_buffer}`")
                live_lines.append(f"❌ **错误**: {msg}")
                full_log = "\n".join(live_lines[-200:])
                storage.update_live_output(task_id, full_log)
                storage.fail_task(task_id, msg)
                yield f"❌ 审查失败: {msg}", flush_live(), None, ""
                break

    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"❌ 启动失败: {str(e)}\n\n```\n{tb}\n```"
        yield err_msg, err_msg, None, ""


# ============================================================
# Retry / Re-examine (from Reports tab)
# ============================================================
async def retry_task_fn(task_id: str, model_name: str, user_id: str, progress=gr.Progress()):
    if not task_id or not model_name:
        yield "请选择任务和模型", ""
        return

    task = storage.get_task(task_id)
    if task is None:
        yield "❌ 任务不存在", ""
        return

    # Find patent file path
    filepath = ""
    app_id = task.get("app_id", "") or ""
    if app_id:
        app = app_manager.get(app_id)
        if app:
            filepath = app.get("patent_file_path", "") or ""

    if not filepath or not os.path.isfile(filepath):
        yield "❌ 无法找到原始专利文件。请前往「专利审查」标签页手动上传后重新审查。", ""
        return

    if task["user_id"] != user_id:
        yield "❌ 无权操作此任务", ""
        return

    try:
        patent = PatentParser.parse(filepath)
    except Exception as e:
        yield f"❌ 专利文件重新解析失败: {str(e)}", ""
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

        mgr = get_api_manager(user_id)
        llm_manager = LLMManager(mgr.get_active())
        pipeline = PatentExamPipeline(llm_manager, knowledge_base)

        names = ["保护客体", "实用性", "充分公开", "清楚/支持", "新颖性", "创造性"]
        event_queue: asyncio.Queue = asyncio.Queue()

        def on_progress(name, percent):
            idx = names.index(name) if name in names else 0
            progress((idx + 1) / len(names), desc=f"正在审查: {name}")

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
        last_yield = 0.0
        progress_msg = ""

        def flush_live():
            return "\n".join(live_lines[-40:])

        async def run_pipeline():
            try:
                state = await pipeline.run(
                    patent=patent,
                    references=references,
                    model_name=model_name if model_name and model_name != "默认" else None,
                )
                await event_queue.put(("done", state))
            except Exception as e:
                tb = traceback.format_exc()
                await event_queue.put(("error", f"{str(e)}\n\n```\n{tb}\n```"))

        pipeline_task = asyncio.create_task(run_pipeline())

        while True:
            item = await event_queue.get()

            if item[0] == "phase":
                _, name, phase = item
                if name != current_name:
                    current_name = name
                    live_lines.append(f"---\n## 🔍 审查: {name}")
                live_lines.append(f"- ⏳ {phase}")
                progress_msg = f"⏳ 正在审查: {name}"
                now = time.time()
                if now - last_yield > 0.15 or "审查完成" in phase:
                    yield progress_msg, flush_live()
                    last_yield = now

            elif item[0] == "token":
                _, name, token = item
                token_buffer += token
                if current_name != name:
                    current_name = name
                    live_lines.append(f"---\n## 🔍 审查: {name}")
                now = time.time()
                if (now - last_yield > 0.3) or ("\n" in token):
                    display = token_buffer.replace("\n", "\n  ")
                    live_lines.append(f"📝 `{display}`")
                    token_buffer = ""
                    progress_msg = f"⏳ LLM 响应中... ({name})"
                    yield progress_msg, flush_live()
                    last_yield = now

            elif item[0] == "done":
                _, state = item
                if token_buffer.strip():
                    live_lines.append(f"📝 `{token_buffer}`")
                token_buffer = ""
                full_log = "\n".join(live_lines[-200:])
                storage.update_live_output(new_task_id, full_log)

                try:
                    html_report = generate_html_report(state)
                    md_report = generate_markdown_report(state)
                    report_path = os.path.join(tempfile.gettempdir(), "patent_exam_retry_report.html")
                    with open(report_path, "w", encoding="utf-8") as f:
                        f.write(html_report)
                    results_dict = state.to_report_dict()
                    results_list = [
                        {
                            "name": r["name"],
                            "status": r["status"],
                            "passed": r["status"] == "合规",
                            "summary": f"{r['status']}: {r['reason'][:100]}" if r["reason"] else r["status"],
                        }
                        for r in results_dict["results"]
                    ]
                    storage.complete_task(new_task_id, results_list, html_report, md_report)
                    yield "✅ 重新审查完成!", html_report
                except Exception as e:
                    tb = traceback.format_exc()
                    storage.fail_task(new_task_id, f"{str(e)}\n{tb}")
                    yield f"❌ 报告生成失败: {str(e)}", ""
                break

            elif item[0] == "error":
                _, msg = item
                if token_buffer.strip():
                    live_lines.append(f"📝 `{token_buffer}`")
                live_lines.append(f"❌ **错误**: {msg}")
                full_log = "\n".join(live_lines[-200:])
                storage.update_live_output(new_task_id, full_log)
                storage.fail_task(new_task_id, msg)
                yield f"❌ 审查失败: {msg}", ""
                break

    except Exception as e:
        tb = traceback.format_exc()
        yield f"❌ 启动失败: {str(e)}\n\n```\n{tb}\n```", ""


# ============================================================
# Build Gradio Interface
# ============================================================
with gr.Blocks(title="专利审查智能体") as app:
    gr.Markdown("# 📋 基于大模型的专利审查智能体")

    # ---- State ----
    user_state = gr.State()

    # ========== Login Section (保留下层组件结构，但默认隐藏) ==========
    with gr.Column(visible=False, elem_id="login_section") as login_section:
        gr.HTML("""<div class="login-brand">
            <h1>📋 基于大模型的专利审查智能体</h1>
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
            gr.Markdown("### 专利审查智能体")
            logout_btn = gr.Button("🚪 退出登录", variant="stop", scale=0, min_width=120, visible=False)
        user_greeting = gr.Markdown("", visible=False)

        with gr.Tabs():
            # ========== Tab 1: API 管理 ==========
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

                gr.Markdown("---\n### 编辑 API 配置")
                with gr.Row():
                    api_edit_dropdown = gr.Dropdown(label="选择配置", choices=[], scale=1)
                    api_edit_model = gr.Textbox(label="新模型名称", placeholder="deepseek-chat", scale=2)
                    api_edit_btn = gr.Button("🔄 更新模型", variant="secondary", scale=1)
                api_edit_msg = gr.Textbox(label="操作结果", interactive=False)

                gr.Markdown("---\n### 🏭 系统提供商状态")
                gr.Markdown("系统内置的 LLM 提供商（通过环境变量配置）：")
                provider_table = gr.HTML(value="<p style='color:gray;'>点击下方按钮测试提供商</p>")
                with gr.Row():
                    refresh_providers_btn = gr.Button("🔄 测试所有提供商", variant="secondary", scale=1)

            # ========== Tab 2: 申请管理 ==========
            with gr.TabItem("📁 申请管理"):
                gr.Markdown("### 创建新申请")
                with gr.Row():
                    app_title = gr.Textbox(label="专利名称", scale=2)
                    app_applicant = gr.Textbox(label="申请人", scale=1)
                with gr.Row():
                    app_file = gr.File(label="上传专利文件 (PDF/DOC/DOCX/TXT)", file_types=[".pdf", ".doc", ".docx", ".txt"], scale=2)
                    create_app_btn = gr.Button("📦 创建申请", variant="primary", scale=1)
                app_create_msg = gr.Textbox(label="操作结果", interactive=False)
                gr.Markdown("---\n### 我的申请列表")
                with gr.Row():
                    app_search_t2_input = gr.Textbox(label="搜索（专利名/申请人）", placeholder="输入关键词后点击搜索", scale=2)
                    app_search_t2_btn = gr.Button("🔍 搜索", variant="secondary", scale=1)
                    refresh_app_btn = gr.Button("🔄 刷新", variant="secondary", scale=1)
                app_table = gr.Dataframe(
                    headers=["ID", "专利名称", "申请人", "文件名", "创建时间"],
                    value=[],
                    label="申请列表",
                    interactive=False,
                    wrap=True,
                )
                with gr.Row():
                    app_delete_input = gr.Textbox(label="输入 ID 删除", placeholder="粘贴要删除的 ID", scale=2)
                    delete_app_btn = gr.Button("🗑️ 删除", variant="stop", scale=1)
                app_msg = gr.Textbox(label="操作结果", interactive=False)

            # ========== Tab 3: 专利审查 ==========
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
                    file_types=[".pdf", ".doc", ".docx", ".txt"],
                )
                parse_btn = gr.Button("📖 解析专利文件", variant="primary")
                parse_result = gr.Textbox(label="解析结果", interactive=False)

                gr.Markdown("### 步骤 2: 上传对比文件（可选）")
                with gr.Row():
                    ref_file = gr.File(label="选择对比文件", file_types=[".pdf", ".doc", ".docx", ".txt"], scale=2)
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
                start_btn = gr.Button("▶️ 开始审查", variant="primary", size="lg")

                gr.Markdown("**审查状态**：当前审查进度和阶段信息")
                progress_info = gr.Markdown("等待开始...")
                gr.Markdown("---")
                gr.Markdown("**审查实况**：LLM 推理过程的实时输出（可拖拽右下角调整大小）")
                live_output = gr.Markdown("等待开始...", height=600, elem_id="live_output")
                gr.Markdown("---")
                gr.Markdown("**审查报告**：所有审查项完成后的完整报告（可拖拽调整大小）")
                report_download = gr.File(label="下载 HTML 报告", visible=False)
                report_display = gr.HTML(label="审查报告", value="<p style='color:gray;'>审查完成后将在此显示报告。</p>", height=600, elem_id="report_display")

            # ========== Tab 4: 报告 ==========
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
                with gr.Row():
                    retry_btn = gr.Button("🔄 重新审查", variant="primary", scale=1)
                retry_msg = gr.Textbox(label="审查进度", interactive=False)

            # ========== Tab 5: 使用说明 ==========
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
        return refresh_api_list_fn(uid)

    def _add_api(state, name, url, key, model, fallback):
        uid = _user_id(state)
        return add_api_config_fn(uid, name, url, key, model, fallback)

    def _remove_api(state, name):
        uid = _user_id(state)
        return remove_api_config_fn(uid, name)

    def _edit_api(state, name, new_model):
        uid = _user_id(state)
        return update_api_config_fn(uid, name, new_model)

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

    refresh_btn.click(fn=_refresh_api, inputs=[user_state], outputs=api_table).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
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
    )
    api_delete_btn.click(fn=_remove_api, inputs=[user_state, api_delete_name], outputs=api_table).then(
        fn=_refresh_model_selector, inputs=[user_state], outputs=model_selector,
    ).then(
        fn=_refresh_edit_dropdown, inputs=[user_state], outputs=api_edit_dropdown,
    ).then(
        fn=_refresh_retry_model_dropdown, inputs=[user_state], outputs=retry_model_dropdown,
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
    )
    test_fetch_btn.click(
        fn=lambda n, u, k: asyncio.run(test_and_fetch_models(n, u, k)),
        inputs=[api_name, api_url, api_key],
        outputs=[test_result, api_model_dropdown, api_model_dropdown, api_model_fallback],
    )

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
    def _create_app(state, title, applicant, file_obj):
        uid = _user_id(state)
        msg = create_app_fn(uid, applicant, title, file_obj)
        return msg, load_app_list_fn(uid)

    def _delete_app(state, app_id):
        uid = _user_id(state)
        return delete_app_fn(uid, app_id)

    def _search_apps_t2(state, keyword):
        uid = _user_id(state)
        return search_apps_fn(uid, keyword)

    def _refresh_apps(state):
        uid = _user_id(state)
        return load_app_list_fn(uid)

    create_app_btn.click(
        fn=_create_app,
        inputs=[user_state, app_title, app_applicant, app_file],
        outputs=[app_create_msg, app_table],
    )
    delete_app_btn.click(fn=_delete_app, inputs=[user_state, app_delete_input], outputs=[app_table, app_msg])
    app_search_t2_btn.click(fn=_search_apps_t2, inputs=[user_state, app_search_t2_input], outputs=app_table)
    refresh_app_btn.click(fn=_refresh_apps, inputs=[user_state], outputs=app_table)

    # ---- Patent Examination (Tab 3) ----
    def _filter_patent_apps(keyword, state):
        uid = _user_id(state)
        if not uid:
            return gr.update(choices=[])
        if not keyword.strip():
            apps = app_manager.list_by_user(uid)
        else:
            apps = app_manager.search(uid, keyword.strip(), limit=100)
        choices = [f"{a['app_id']} | {a['patent_title'] or '无标题'} | {a['applicant_name'] or '-'}" for a in apps]
        return gr.update(choices=choices, value=None)

    def _load_patent_app(app_choice, state):
        uid = _user_id(state)
        if not app_choice or not uid:
            return "请先选择申请"
        app_id = app_choice.split(" | ")[0].strip()
        return set_patent_from_app(app_id, uid)

    async def _run_exam(patent_file, model_name, state, progress=gr.Progress()):
        uid = _user_id(state)
        async for val in run_examination(patent_file, model_name, uid, progress=progress):
            yield val

    patent_filter_input.change(fn=_filter_patent_apps, inputs=[patent_filter_input, user_state], outputs=patent_app_dropdown)
    patent_app_dropdown.select(fn=_load_patent_app, inputs=[patent_app_dropdown, user_state], outputs=app_load_result)
    parse_btn.click(fn=parse_patent_file, inputs=patent_file, outputs=parse_result)
    ref_add_btn.click(fn=add_reference_file, inputs=[ref_file, ref_novelty, ref_inventive], outputs=ref_result).then(fn=get_reference_table, outputs=ref_table)
    ref_clear_btn.click(fn=clear_references, outputs=ref_result).then(fn=lambda: [], outputs=ref_table)
    start_btn.click(fn=_run_exam, inputs=[patent_file, model_selector, user_state], outputs=[progress_info, live_output, report_download, report_display], show_progress="hidden")

    # ---- Reports (Tab 4) ----
    def _refresh_history(state):
        uid = _user_id(state)
        return load_history_fn(uid)

    def _delete_task(state, task_id):
        uid = _user_id(state)
        return delete_task_handler_fn(uid, task_id)

    def _view_task(task_id):
        return view_task_fn(task_id)

    async def _on_row_select(evt: gr.SelectData, state):
        uid = _user_id(state)
        if not uid:
            yield gr.update(), gr.update(), "", "", gr.update(), ""
            return
        tasks = storage.list_tasks_by_user(uid, 100)
        row_idx = evt.index[0]
        col_idx = evt.index[1]
        if row_idx >= len(tasks):
            yield gr.update(), gr.update(), "", "", gr.update(), ""
            return
        task_id = tasks[row_idx]["task_id"]
        if col_idx == 7:
            configs = get_api_manager(uid).get_all()
            model_name = configs[0].name if configs else ""
            if not model_name:
                yield gr.update(), gr.update(), "", task_id, gr.update(), "❌ 没有可用模型"
                return
            async for msg, html in retry_task_fn(task_id, model_name, uid):
                yield html if html else gr.update(), gr.update(), "", task_id, model_name, msg
        else:
            html_render, status = view_task_fn(task_id)
            yield html_render, status, task_id, "", gr.update(), ""

    refresh_history_btn.click(fn=_refresh_history, inputs=[user_state], outputs=history_table)
    delete_task_btn.click(fn=_delete_task, inputs=[user_state, task_id_to_delete], outputs=[history_table, history_msg])
    view_task_btn.click(fn=_view_task, inputs=task_id_view, outputs=[report_preview, history_status])
    history_table.select(fn=_on_row_select, inputs=[user_state], outputs=[report_preview, history_status, task_id_view, retry_task_id, retry_model_dropdown, retry_msg])

    async def _on_retry(task_id, model_name, state):
        uid = _user_id(state)
        if not uid:
            yield "请先登录", ""
            return
        async for msg, html in retry_task_fn(task_id, model_name, uid):
            yield msg, html

    retry_btn.click(
        fn=_on_retry,
        inputs=[retry_task_id, retry_model_dropdown, user_state],
        outputs=[retry_msg, report_preview],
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
    )


if __name__ == "__main__":
    app.launch(server_name="0.0.0.0", server_port=7860, theme=gr.themes.Soft(), share=False, css=CUSTOM_CSS,
        js="""
function() {
    setInterval(function() {
        document.querySelectorAll('[class*="progress"], [class*="runtime"], .loading, [class*="Processing"], [class*="processing"]')
            .forEach(function(el) { el.style.display = 'none'; });
        document.querySelectorAll('span, div').forEach(function(el) {
            if (el.textContent.includes('processing') || el.textContent.match(/\\d+\\.\\d+s/)) {
                el.style.display = 'none';
            }
        });
    }, 200);
}
"""  )
