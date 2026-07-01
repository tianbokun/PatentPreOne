import asyncio
import logging
import os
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
from src.pipeline.state import PipelineState
from src.reporter.generator import generate_html_report, generate_markdown_report

from src.domain import ApplicationFileSet, FILE_TYPE_DEFINITIONS, FILE_TYPE_KEYS, FILE_TYPE_DISPLAY

from app.settings import storage, user_manager, app_manager, knowledge_base, _USER_CACHE, get_api_manager, ensure_api_configs
from app.application.report_service import load_history, view_task, delete_task
from app.application.api_config_service import list_configs as list_api_configs
from app.application.api_config_service import add_config as add_api_config
from app.application.api_config_service import remove_config as remove_api_config
from app.application.api_config_service import update_config as update_api_config
from app.application.api_config_service import test_connection, diagnose_connection, get_choices as get_api_choices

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

ALL_STEPS = ["权利要求解析", "说明书压缩", "保护客体", "实用性", "充分公开", "清楚/支持", "新颖性", "创造性"]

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


async def _run_exam_core(patent, references, model_name, user_id, task_id, progress=gr.Progress()):
    mgr = get_api_manager(user_id)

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

    async def run_pipeline():
        nonlocal pipeline_state
        try:
            pipeline_state = await pipeline.run(
                patent=patent,
                references=references,
                model_name=model_name if model_name and model_name != "默认" else None,
                llm_timeout=llm_timeout,
            )
            await event_queue.put(("done", pipeline_state))

            # 持久化：即使页面刷新也保存结果
            try:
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
                if (now - last_yield > 0.3) or ("\n" in token):
                    display = ''.join(c for c in token if c.isprintable() or c in '\n\r\t')
                    display = display.replace('\u200b', '').replace('\ufeff', '')
                    display = display.replace("\n", "\n  ")
                    live_lines.append(f"📝 `{display}`")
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


async def run_examination(patent_file, ref_file, model_name, user_id: str, progress=gr.Progress()):
    if session.patent is None:
        yield "请先上传并解析专利文件", "等待开始...", None, None, render_step_timeline("", set())
        return

    # 有文件暂存但未点击"添加"
    if ref_file is not None:
        fpath = _file_path(ref_file)
        fname = os.path.basename(fpath) if fpath else "未知文件"
        msg = f"⚠️ 对比文件「{fname}」已上传，请先点击「添加对比文件」按钮"
        yield msg, msg, None, None, render_step_timeline("", set())
        return

    # 没有任何已添加的对比文件
    if not session.references:
        msg = "⚠️ 请先上传并添加至少一份对比文件"
        yield msg, msg, None, None, render_step_timeline("", set())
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

        async for val in _run_exam_core(session.patent, session.references, model_name, user_id, task_id, progress):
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

            # ========== Tab 2: 申请管理 ==========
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
                start_btn = gr.Button("▶️ 开始审查", variant="primary", size="lg")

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

    async def _run_exam(patent_file, ref_file, model_name, state, progress=gr.Progress()):
        uid = _user_id(state)
        logger.info("_run_exam 触发 | patent_file=%s model=%s uid=%s session.patent=%s",
                     patent_file, model_name, uid, session.patent is not None)
        try:
            async for val in run_examination(patent_file, ref_file, model_name, uid, progress=progress):
                yield val
        except Exception as e:
            tb = traceback.format_exc()
            err_msg = f"❌ 未知错误: {str(e)}\n\n```\n{tb}\n```"
            yield err_msg, err_msg, None, None, render_step_timeline("", set())

    patent_filter_input.change(fn=_filter_patent_apps, inputs=[patent_filter_input, user_state], outputs=patent_app_dropdown)
    patent_app_dropdown.select(fn=_load_patent_app, inputs=[patent_app_dropdown, user_state], outputs=app_load_result)
    parse_btn.click(fn=parse_patent_file, inputs=patent_file, outputs=parse_result)
    ref_add_btn.click(fn=add_reference_file, inputs=[ref_file, ref_novelty, ref_inventive], outputs=ref_result).then(fn=get_reference_table, outputs=ref_table).then(fn=lambda: gr.update(value=None), outputs=ref_file)
    ref_clear_btn.click(fn=clear_references, outputs=ref_result).then(fn=lambda: [], outputs=ref_table)
    start_btn.click(fn=_run_exam, inputs=[patent_file, ref_file, model_selector, user_state], outputs=[progress_info, live_output, report_download, report_display, step_timeline], show_progress="hidden")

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
    app.queue(default_concurrency_limit=5)
    app.launch(server_name="0.0.0.0", server_port=7860, theme=gr.themes.Soft(), share=False, css=CUSTOM_CSS)
