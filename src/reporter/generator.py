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


def _render_per_claim_html(per_claim_results: dict) -> str:
    items = "".join(
        f"""<tr><td style="font-weight:bold;white-space:nowrap;width:1%;">{k}</td>
        <td style="width:1%;white-space:nowrap;"><span class="status-badge" style="background-color:{STATUS_COLOR.get(v['status'],'gray')}20;color:{STATUS_COLOR.get(v['status'],'gray')};border:1px solid {STATUS_COLOR.get(v['status'],'gray')};font-size:12px;padding:2px 8px;">{STATUS_EMOJI.get(v['status'],'❓')} {v['status']}</span></td>
        <td style="word-break:break-word;white-space:pre-wrap;overflow:visible;text-overflow:clip;">{v['reason']}</td>
        <td style="text-align:center;width:1%;white-space:nowrap;">{int(v['confidence']*100)}%</td></tr>"""
        for k, v in per_claim_results.items()
    )
    return f"""<details class="per-claim-details" style="margin-top:12px;padding-top:12px;border-top:1px dashed #ddd;">
    <summary style="cursor:pointer;font-weight:bold;color:#555;font-size:14px;">📋 逐权利要求详情（{len(per_claim_results)}项）</summary>
    <table class="per-claim-table" style="width:100%;border-collapse:collapse;margin-top:8px;font-size:13px;">
        <tr style="background:#f5f5f5;"><th style="padding:6px 8px;text-align:left;border-bottom:2px solid #ddd;">权利要求</th><th style="padding:6px 8px;text-align:left;border-bottom:2px solid #ddd;">结论</th><th style="padding:6px 8px;text-align:left;border-bottom:2px solid #ddd;">理由</th><th style="padding:6px 8px;text-align:center;border-bottom:2px solid #ddd;width:60px;">可信度</th></tr>
        {items}
    </table>
</details>"""


def _render_per_claim_markdown(per_claim_results: dict) -> list[str]:
    lines = [f"\n### 📋 逐权利要求详情（{len(per_claim_results)}项）\n"]
    for k, v in per_claim_results.items():
        p_emoji = STATUS_EMOJI.get(v["status"], "❓")
        lines.append(f"**{k}** {p_emoji} {v['status']}")
        lines.append(f"  - 理由: {v['reason']}")
        lines.append(f"  - 可信度: {int(v['confidence']*100)}%")
        lines.append("")
    return lines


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

        scope_html = f'<p><strong>审查范围:</strong> {r["examination_scope"]}</p>' if r.get("examination_scope") else ""

        per_claim_html = _render_per_claim_html(r["per_claim_results"]) if r.get("per_claim_results") else ""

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
            {scope_html}
            <p><strong>理由:</strong> {r['reason']}</p>
            <p><strong>依据:</strong> {r['cited_section']}</p>
            {example}
            {refs}
            {suggestions}
            {per_claim_html}
        </div>
        """

    radar = results.get("radar", {})
    pass_prob = radar.get("pass_probability", 0)
    risk_bd = radar.get("risk_breakdown", {})
    suggestions = radar.get("suggestions", [])

    radar_html = ""
    if radar:
        bar_fill = int(pass_prob * 100)
        risk_dots = "".join(
            f'<span class="risk-dot risk-{v}">{k.replace("_risk","")}</span> '
            for k, v in sorted(risk_bd.items())
        )
        suggestion_lines = "".join(f"<li>{s}</li>" for s in suggestions[:5])
        radar_html = f"""
        <div class="radar-card">
            <h2>🎯 风险雷达</h2>
            <div class="pass-bar">
                <span class="pass-label">综合通过概率</span>
                <div class="bar-track">
                    <div class="bar-fill" style="width:{bar_fill}%;"></div>
                </div>
                <span class="pass-value">{bar_fill}%</span>
            </div>
            <div class="risk-breakdown">{risk_dots}</div>
            {"<ul class='suggestions'>" + suggestion_lines + "</ul>" if suggestion_lines else ""}
        </div>
        """

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>专利审查报告</title>
<style>
    body {{ font-family: -apple-system, 'Microsoft YaHei', sans-serif; margin: 0; background: #f5f5f5; }}
    .report-container {{ max-width: 900px; margin: 0 auto; padding: 20px; min-height: 100vh; }}
    h1 {{ color: #333; border-bottom: 2px solid #1a73e8; padding-bottom: 10px; }}
    h2 {{ color: #333; margin: 0 0 12px 0; }}
    .header {{ background: white; border-radius: 8px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
    .header p {{ margin: 5px 0; color: #555; }}
    .radar-card {{ background: white; border-radius: 8px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-left: 4px solid #1a73e8; }}
    .pass-bar {{ display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }}
    .pass-label {{ font-size: 14px; color: #555; white-space: nowrap; }}
    .bar-track {{ flex: 1; height: 20px; background: #e0e0e0; border-radius: 10px; overflow: hidden; }}
    .bar-fill {{ height: 100%; background: linear-gradient(90deg, #f44336, #ff9800, #4caf50); border-radius: 10px; transition: width 0.5s; }}
    .pass-value {{ font-size: 18px; font-weight: bold; color: #333; white-space: nowrap; }}
    .risk-breakdown {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }}
    .risk-dot {{ padding: 4px 10px; border-radius: 12px; font-size: 13px; font-weight: bold; }}
    .risk-high {{ background: #ffebee; color: #c62828; border: 1px solid #ef9a9a; }}
    .risk-medium {{ background: #fff3e0; color: #e65100; border: 1px solid #ffcc80; }}
    .risk-low {{ background: #e8f5e9; color: #2e7d32; border: 1px solid #a5d6a7; }}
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
    .suggestions {{ margin-top: 8px; padding-top: 8px; border-top: 1px solid #e0e0e0; }}
    .per-claim-table td {{ word-break: break-word; white-space: pre-wrap; overflow: visible; vertical-align: top; }}
</style>
</head>
<body>
    <div class="report-container">
    <h1>🧾 专利审查报告</h1>
    <div class="header">
        <p><strong>专利名称:</strong> {results['patent_title'] or '未知'}</p>
        <p><strong>文件:</strong> {results['patent_filename'] or '未知'}</p>
        <p><strong>审查日期:</strong> {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}</p>
    </div>
    {radar_html}
    {rows}
    </div>
</body>
</html>"""
    return html


def _risk_label(level: str) -> str:
    return {"high": "🔴 高", "medium": "🟡 中", "low": "🟢 低"}.get(level, level)

def generate_markdown_report(state: PipelineState) -> str:
    r = state.to_report_dict()
    lines = []
    lines.append("# 🧾 专利审查报告\n")
    lines.append(f"**专利名称**: {r['patent_title'] or '未知'}")
    lines.append(f"**文件**: {r['patent_filename'] or '未知'}")
    lines.append(f"**审查日期**: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}\n")

    radar = r.get("radar", {})
    if radar:
        prob = int(radar.get("pass_probability", 0) * 100)
        lines.append("## 🎯 风险雷达\n")
        lines.append(f"**综合通过概率**: {prob}%\n")
        risk_bd = radar.get("risk_breakdown", {})
        if risk_bd:
            lines.append("| 风险类别 | 等级 |")
            lines.append("|---------|------|")
            for k, v in sorted(risk_bd.items()):
                label = {"inventive_risk": "创造性风险", "support_risk": "支持风险",
                         "clarity_risk": "清楚性风险", "unity_risk": "单一性风险",
                         "scope_risk": "范围风险"}.get(k, k)
                lines.append(f"| {label} | {_risk_label(v)} |")
            lines.append("")
        suggestions = radar.get("suggestions", [])
        if suggestions:
            lines.append("**建议**:")
            for s in suggestions[:5]:
                lines.append(f"- {s}")
            lines.append("")

    lines.append("---\n")
    for result in r["results"]:
        emoji = STATUS_EMOJI.get(result["status"], "❓")
        lines.append(f"## {emoji} {result['name']}  [{result['status']}]\n")
        lines.append(f"- **法条**: {result['article']}")
        if result.get("examination_scope"):
            lines.append(f"- **审查范围**: {result['examination_scope']}")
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
        if result.get("per_claim_results"):
            lines.extend(_render_per_claim_markdown(result["per_claim_results"]))
        lines.append("")

    return "\n".join(lines)
