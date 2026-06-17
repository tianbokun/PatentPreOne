import json
import html

from app.settings import storage
from src.storage.manager import TaskManager


def load_history(user_id: str) -> list[list]:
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


def view_task(task_id: str) -> tuple[str, str]:
    task = storage.get_task(task_id)
    if task is None:
        return "<p style='color:red;'>任务不存在</p>", "❌ 任务不存在"

    status_map = {"running": "⏳ 进行中", "completed": "✅ 完成", "failed": "❌ 失败"}
    status_icon = status_map.get(task["status"], task["status"])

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


def delete_task(user_id: str, task_id: str) -> tuple[list[list], str]:
    if not task_id:
        return load_history(user_id), "请输入任务 ID"
    task = storage.get_task(task_id)
    if task and task.get("user_id", "") not in ("", user_id):
        return load_history(user_id), "❌ 无权删除此任务"
    storage.delete_task(task_id)
    return load_history(user_id), f"✅ 已删除: {task_id}"
