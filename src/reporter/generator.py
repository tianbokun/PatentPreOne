import json
from typing import Optional

from src.pipeline.state import PipelineState

STATUS_EMOJI = {
    "合规": "✅",
    "存疑": "⚠️",
    "违规": "❌",
    "跳过": "⏭️",
    "待审查": "⏳",
}

STATUS_COLOR = {
    "合规": "green",
    "存疑": "orange",
    "违规": "red",
    "跳过": "gray",
    "待审查": "gray",
}


def generate_html_report(state: PipelineState) -> str:
    results = state.to_report_dict()

    rows = ""
    for r in results["results"]:
        emoji = STATUS_EMOJI.get(r["status"], "❓")
        color = STATUS_COLOR.get(r["status"], "gray")

        refs = ""
        if r["reference_used"]:
            refs = f'<p><strong>使用的对比文件:</strong> {", ".join(r["reference_used"])}</p>'

        suggestions = ""
        if r["suggestions"]:
            items = "".join(
                f"<li>{s}</li>" for s in r["suggestions"]
            )
            suggestions = f"<p><strong>修改建议:</strong></p><ul>{items}</ul>"

        example = ""
        if r["cited_example"]:
            example = f'<p><strong>参考案例:</strong> {r["cited_example"]}</p>'

        confidence_bar = int(r["confidence"] * 100)

        rows += f"""
        <div class="result-card status-{r['status']}">
            <div class="result-header">
                <span class="status-badge" style="background-color: {color}20; color: {color}; border: 1px solid {color};">
                    {emoji} {r['status']}
                </span>
                <span class="confidence">可信度: {confidence_bar}%</span>
            </div>
            <h3>{emoji} {r['name']}</h3>
            <p><strong>法条:</strong> {r['article']}</p>
            <p><strong>理由:</strong> {r['reason']}</p>
            <p><strong>依据:</strong> {r['cited_section']}</p>
            {example}
            {refs}
            {suggestions}
        </div>
        """

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>专利审查报告</title>
<style>
    body {{ font-family: -apple-system, 'Microsoft YaHei', sans-serif; max-width: 900px; margin: 0 auto; padding: 20px; background: #f5f5f5; }}
    h1 {{ color: #333; border-bottom: 2px solid #1a73e8; padding-bottom: 10px; }}
    .header {{ background: white; border-radius: 8px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
    .header p {{ margin: 5px 0; color: #555; }}
    .result-card {{ background: white; border-radius: 8px; padding: 20px; margin-bottom: 15px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
    .result-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }}
    .status-badge {{ padding: 4px 12px; border-radius: 12px; font-size: 14px; font-weight: bold; }}
    .confidence {{ color: #888; font-size: 13px; }}
    .status-合规 {{ border-left: 4px solid green; }}
    .status-存疑 {{ border-left: 4px solid orange; }}
    .status-违规 {{ border-left: 4px solid red; }}
    .status-跳过 {{ border-left: 4px solid gray; }}
    h3 {{ margin: 10px 0; color: #333; }}
    p {{ margin: 8px 0; line-height: 1.6; color: #444; }}
    ul {{ margin: 5px 0; padding-left: 20px; }}
    li {{ margin: 3px 0; color: #555; }}
    strong {{ color: #222; }}
</style>
</head>
<body>
    <h1>🧾 专利审查报告</h1>
    <div class="header">
        <p><strong>专利名称:</strong> {results['patent_title'] or '未知'}</p>
        <p><strong>文件:</strong> {results['patent_filename'] or '未知'}</p>
        <p><strong>审查日期:</strong> {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}</p>
    </div>
    {rows}
</body>
</html>"""
    return html


def generate_markdown_report(state: PipelineState) -> str:
    r = state.to_report_dict()
    lines = []
    lines.append("# 🧾 专利审查报告\n")
    lines.append(f"**专利名称**: {r['patent_title'] or '未知'}")
    lines.append(f"**文件**: {r['patent_filename'] or '未知'}")
    lines.append(f"**审查日期**: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    lines.append("---\n")

    for result in r["results"]:
        emoji = STATUS_EMOJI.get(result["status"], "❓")
        lines.append(f"## {emoji} {result['name']}  [{result['status']}]\n")
        lines.append(f"- **法条**: {result['article']}")
        lines.append(f"- **理由**: {result['reason']}")
        lines.append(f"- **依据**: {result['cited_section']}")
        if result["cited_example"]:
            lines.append(f"- **参考案例**: {result['cited_example']}")
        if result["reference_used"]:
            lines.append(f"- **使用对比文件**: {', '.join(result['reference_used'])}")
        if result["suggestions"]:
            lines.append("- **修改建议**:")
            for s in result["suggestions"]:
                lines.append(f"  - {s}")
        lines.append("")

    return "\n".join(lines)
