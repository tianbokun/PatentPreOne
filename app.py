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
from src.parser.patent_parser import PatentParser, PatentDocument, ReferenceDocument
from src.rag.knowledge_base import KnowledgeBase
from src.pipeline.orchestrator import PatentExamPipeline
from src.pipeline.state import PipelineState
from src.reporter.generator import generate_html_report, generate_markdown_report
from src.storage.manager import TaskManager

# Global instances
api_manager = APIConfigManager()
knowledge_base = KnowledgeBase()

# Try to load cached KB chunks (fast, no model download)
try:
    knowledge_base.build()
except Exception as e:
    print(f"KB init warning (lazy): {e}")

storage = TaskManager()


# ============================================================
# Tab 1: API 管理
# ============================================================
def refresh_api_list() -> list[list]:
    configs = api_manager.get_all()
    rows = []
    for c in configs:
        status = "✓ 可用" if c.is_active else "✗ 禁用"
        rows.append([c.name, c.base_url, c.model, status])
    return rows


def add_api_config(name, base_url, api_key, model, model_fallback):
    model_name = model if model and model != "(无可用模型)" else model_fallback
    if not name or not base_url or not api_key or not model_name:
        return "请填写所有字段", refresh_api_list()
    try:
        api_manager.add(APIConfig(name=name, base_url=base_url, api_key=api_key, model=model_name))
        return f"✅ 已添加: {name}", refresh_api_list()
    except ValueError as e:
        return f"❌ {e}", refresh_api_list()


def remove_api_config(name):
    api_manager.remove(name)
    return refresh_api_list()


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


session = ExamSession()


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


async def run_examination(
    patent_file,
    model_name,
    progress=gr.Progress(),
):
    if session.patent is None:
        yield "请先上传并解析专利文件", "等待开始...", None, ""
        return

    # Create persistent task
    task_id = storage.create_task(
        patent_name=session.patent.title or session.patent.filename,
        patent_filename=session.patent.filename,
        model_name=model_name,
    )

    llm_manager = LLMManager(api_manager.get_active())
    pipeline = PatentExamPipeline(llm_manager, knowledge_base)
    session.pipeline = pipeline

    names = ["保护客体", "实用性", "充分公开", "清楚/支持", "新颖性", "创造性"]

    # Streaming event queue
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

    # Live output buffer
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
                yield f"⏳ 正在审查: {name}", flush_live(), None, ""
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
            # Flush remaining tokens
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

                # Persist to SQLite
                results_list = [
                    {"name": r.name, "status": r.status, "passed": r.passed, "summary": r.summary}
                    for r in state.results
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


# ============================================================
# Tab 3: 报告 / 历史记录
# ============================================================
def load_history() -> list[list]:
    tasks = storage.list_tasks(100)
    rows = []
    for t in tasks:
        results = json.loads(t["results_json"]) if t["results_json"] else []
        summary = TaskManager.summarize_results(results) if results else ""
        rows.append([
            t["task_id"],
            t["patent_name"],
            t["model_name"],
            t["created_at"],
            t["completed_at"],
            {"running": "⏳ 进行中", "completed": "✅ 完成", "failed": "❌ 失败"}.get(t["status"], t["status"]),
            summary,
        ])
    return rows


def view_task(task_id: str) -> tuple[str, str]:
    """View a task report with input/process/result sections. Returns (html, status_display)."""
    task = storage.get_task(task_id)
    if task is None:
        return "<p style='color:red;'>任务不存在</p>", "❌ 任务不存在"

    status_map = {"running": "⏳ 进行中", "completed": "✅ 完成", "failed": "❌ 失败"}
    status_icon = status_map.get(task["status"], task["status"])

    # --- Input Info ---
    input_html = f"""
    <div style="border:1px solid #d0d0d0;border-radius:8px;padding:16px;margin-bottom:16px;background:#fafafa;">
        <h4 style="margin:0 0 12px 0;">📋 输入信息</h4>
        <table style="width:100%;border-collapse:collapse;font-size:14px;">
            <tr><td style="padding:4px 8px;font-weight:bold;width:120px;color:#555;">专利名称</td><td>{task['patent_name'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">文件名</td><td>{task['patent_filename'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">模型</td><td>{task['model_name'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">开始时间</td><td>{task['created_at'] or '-'}</td></tr>
            <tr><td style="padding:4px 8px;font-weight:bold;color:#555;">完成时间</td><td>{task['completed_at'] or '进行中...'}</td></tr>
        </table>
    </div>
    """

    # --- Process Info ---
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

    # --- Result Info ---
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
        error = (task.get("error_message") or "未知错误")
        result_html = f"""
        <div style="border:1px solid #f5c6cb;border-radius:8px;padding:16px;margin-bottom:16px;background:#fff6f6;">
            <h4 style="margin:0 0 12px 0;color:#721c24;">❌ 结果信息</h4>
            <pre style="background:#ffe8e8;padding:12px;border-radius:4px;white-space:pre-wrap;color:#721c24;font-size:13px;margin:0;overflow:auto;">{html.escape(error)}</pre>
        </div>
        """
    else:
        result_html = f"""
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


def delete_task_handler(task_id: str) -> tuple[list[list], str]:
    if not task_id:
        return load_history(), "请输入任务 ID"
    storage.delete_task(task_id)
    return load_history(), f"✅ 已删除: {task_id}"


def on_row_select(evt: gr.SelectData):
    tasks = storage.list_tasks(100)
    row_idx = evt.index[0]
    if row_idx < len(tasks):
        task_id = tasks[row_idx]["task_id"]
        html, status = view_task(task_id)
        return html, status, task_id
    return "<p style='color:red;'>无效选择</p>", "❌ 无效选择", ""


# ============================================================
# Build Gradio Interface
# ============================================================
with gr.Blocks(title="专利审查智能体") as app:
    gr.Markdown("# 📋 基于大模型的专利审查智能体")
    gr.Markdown("上传专利文件，系统将按照《专利审查指南（2023）》自动进行逐项审查。")

    with gr.Tabs():
        # ========== Tab 1: API 管理 ==========
        with gr.TabItem("🔌 API 管理"):
            gr.Markdown("### 管理 LLM API 配置")
            gr.Markdown("支持任意兼容 OpenAI SDK 格式的 API（DeepSeek / GPT / Qwen / 本地部署等）。")

            with gr.Row():
                api_table = gr.Dataframe(
                    headers=["名称", "Base URL", "模型", "状态"],
                    value=refresh_api_list(),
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
                api_model_dropdown = gr.Dropdown(
                    label="选择模型",
                    choices=[],
                    value=None,
                    interactive=False,
                    visible=False,
                    scale=2,
                )
                api_model_fallback = gr.Textbox(
                    label="手动输入模型名称",
                    placeholder="deepseek-chat",
                    visible=True,
                    scale=2,
                )
            with gr.Row():
                api_add_btn = gr.Button("➕ 添加配置", variant="primary", scale=1)
                api_delete_name = gr.Textbox(label="删除配置名称", scale=1, placeholder="输入要删除的名称")
                api_delete_btn = gr.Button("🗑️ 删除", variant="stop", scale=1)
            api_add_msg = gr.Textbox(label="操作结果", interactive=False)

            # Events
            refresh_btn.click(fn=refresh_api_list, outputs=api_table)
            api_add_btn.click(
                fn=add_api_config,
                inputs=[api_name, api_url, api_key, api_model_dropdown, api_model_fallback],
                outputs=[api_add_msg, api_table],
            )
            api_delete_btn.click(
                fn=remove_api_config,
                inputs=api_delete_name,
                outputs=api_table,
            )
            test_fetch_btn.click(
                fn=lambda n, u, k: asyncio.run(test_and_fetch_models(n, u, k)),
                inputs=[api_name, api_url, api_key],
                outputs=[test_result, api_model_dropdown, api_model_dropdown, api_model_fallback],
            )

        # ========== Tab 2: 专利审查 ==========
        with gr.TabItem("📄 专利审查"):
            gr.Markdown("### 步骤 1: 上传专利文件")
            patent_file = gr.File(
                label="上传专利文件 (PDF/DOC/DOCX/TXT)",
                file_types=[".pdf", ".doc", ".docx", ".txt"],
            )
            parse_btn = gr.Button("📖 解析专利文件", variant="primary")
            parse_result = gr.Textbox(label="解析结果", interactive=False)

            gr.Markdown("### 步骤 2: 上传对比文件（可选）")
            with gr.Row():
                ref_file = gr.File(
                    label="选择对比文件",
                    file_types=[".pdf", ".doc", ".docx", ".txt"],
                    scale=2,
                )
                with gr.Column(scale=1):
                    ref_novelty = gr.Checkbox(label="用于新颖性", value=True)
                    ref_inventive = gr.Checkbox(label="用于创造性", value=False)
            with gr.Row():
                ref_add_btn = gr.Button("➕ 添加对比文件", variant="secondary")
                ref_clear_btn = gr.Button("🗑️ 清空全部", variant="stop")
            ref_result = gr.Textbox(label="操作结果", interactive=False)
            ref_table = gr.Dataframe(
                headers=["文件名", "用于新颖性", "用于创造性"],
                value=[],
                label="已添加的对比文件",
                interactive=False,

            )

            gr.Markdown("### 步骤 3: 选择模型并开始审查")
            api_names = [c.name for c in api_manager.get_all()]
            model_selector = gr.Dropdown(
                choices=api_names if api_names else ["默认"],
                value=api_names[0] if api_names else "默认",
                label="LLM 模型",
            )
            start_btn = gr.Button("▶️ 开始审查", variant="primary", size="lg")

            # ---- Output area ----
            progress_info = gr.Markdown("等待开始...")
            gr.Markdown("### 审查实况")
            live_output = gr.Markdown(
                "等待开始...",
                height=400,
                elem_id="live_output",
            )
            gr.Markdown("---")
            gr.Markdown("### 审查报告")
            report_download = gr.File(label="下载 HTML 报告", visible=False)
            report_display = gr.HTML(
                label="审查报告",
                value="<p style='color:gray;'>审查完成后将在此显示报告。</p>",
                height=500,
            )

            # Events
            parse_btn.click(fn=parse_patent_file, inputs=patent_file, outputs=parse_result)
            ref_add_btn.click(
                fn=add_reference_file,
                inputs=[ref_file, ref_novelty, ref_inventive],
                outputs=ref_result,
            ).then(fn=get_reference_table, outputs=ref_table)
            ref_clear_btn.click(
                fn=clear_references,
                outputs=ref_result,
            ).then(fn=lambda: [], outputs=ref_table)

            start_btn.click(
                fn=run_examination,
                inputs=[patent_file, model_selector],
                outputs=[
                    progress_info,
                    live_output,
                    report_download,
                    report_display,
                ],
            )

        # ========== Tab 3: 报告 / 历史记录 ==========
        with gr.TabItem("📊 报告"):
            gr.Markdown("### 📋 历史审查记录")
            with gr.Row():
                refresh_history_btn = gr.Button("🔄 刷新列表", variant="secondary", scale=1)
                task_id_to_delete = gr.Textbox(label="输入任务 ID 删除", placeholder="task_id", scale=2)
                delete_task_btn = gr.Button("🗑️ 删除", variant="stop", scale=1)
            history_table = gr.Dataframe(
                headers=["任务ID", "专利名称", "模型", "创建时间", "完成时间", "状态", "结果摘要"],
                value=load_history(),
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
            report_display = gr.HTML(
                label="审查报告",
                value="<p style='color:gray;'>请先查看一个报告。</p>",
            )

        # ========== Tab 4: 使用说明 ==========
        with gr.TabItem("📖 使用说明"):
            gr.Markdown("""
            ## 使用说明

            ### 工作流程
            1. **API 管理** - 配置 LLM API（支持 DeepSeek/GPT/Qwen 等任何 OpenAI 兼容接口）
            2. **上传专利** - 上传需要审查的专利文件（PDF/DOCX/TXT）
            3. **上传对比文件** - (可选) 上传用于新颖性和创造性判断的对比文件
            4. **开始审查** - 系统按顺序执行 6 项审查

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

    # ========== Tab 3 Events ==========
    refresh_history_btn.click(fn=lambda: load_history(), outputs=history_table)
    delete_task_btn.click(
        fn=delete_task_handler,
        inputs=task_id_to_delete,
        outputs=[history_table, history_msg],
    )
    view_task_btn.click(
        fn=view_task,
        inputs=task_id_view,
        outputs=[report_display, history_status],
    )
    history_table.select(
        fn=on_row_select,
        outputs=[report_display, history_status, task_id_view],
    )

    # Refresh API list on tab change
    app.load(fn=refresh_api_list, outputs=api_table)


if __name__ == "__main__":
    app.launch(server_name="0.0.0.0", server_port=7860, theme=gr.themes.Soft(), share=False)
