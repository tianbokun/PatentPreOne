## src/proofreading/report.py
#
# 报告生成
#
# 支持格式:
#   - Markdown (与 formality 报告风格一致)
#   - HTML (带锚点跳转, 供 Tab 7 使用)
#   - JSON (序列化, 供 gr.State 持久化)

from __future__ import annotations
import json
from .models import ProofreadingIssue, ProofreadingReport


def format_report(report: ProofreadingReport) -> str:
    """
    生成 Markdown 格式报告。

    结构:
      1. 概况: 总问题数 + 各层分布
      2. 问题列表: 按置信度降序, 每项含原文/建议/类型/层
      3. 建议: 提醒人工核验
    """
    lines = []
    lines.append("# 📝 文本质量检查报告")
    if report.patent_title:
        lines.append(f"\n**申请文件**: {report.patent_title}")
    lines.append(f"\n**检查概况**: 发现 {report.total_issues} 项疑似问题")
    lines.append("")

    if report.warnings:
        for w in report.warnings:
            lines.append(f"> ⚠️ {w}")
        lines.append("")

    if report.total_issues == 0:
        lines.append("✅ **未发现疑似问题** (规则引擎深度有限, 建议人工核查)")
        return "\n".join(lines)

    # 按层统计
    layer_counts = {}
    for issue in report.issues:
        layer_counts[issue.layer] = layer_counts.get(issue.layer, 0) + 1
    lines.append(f"> 规则引擎: {layer_counts.get('rule', 0)} 项  |  统计模型: {layer_counts.get('statistical', 0)} 项  |  深度扫描: {layer_counts.get('deep', 0)} 项")
    lines.append("")

    # 按置信度分组
    high_conf = [i for i in report.issues if i.confidence >= 0.8]
    mid_conf = [i for i in report.issues if 0.6 <= i.confidence < 0.8]
    low_conf = [i for i in report.issues if i.confidence < 0.6]

    if high_conf:
        lines.append("### 🟡 较高置信度 (≥80%)")
        for issue in high_conf:
            lines.append(issue.to_markdown())
        lines.append("")

    if mid_conf:
        lines.append("### 🟠 中等置信度 (60-80%)")
        for issue in mid_conf:
            lines.append(issue.to_markdown())
        lines.append("")

    if low_conf:
        lines.append("### 🔴 低置信度 (<60%)")
        for issue in low_conf:
            lines.append(issue.to_markdown())
        lines.append("")

    lines.append("---")
    lines.append("> ⚠️ **以上所有结果均为疑似问题, 请人工核实后决定是否修改**")
    lines.append("> Layer 1 (规则引擎) 由硬编码模式触发, 可能有误报")
    lines.append("> Layer 2 (统计模型) 基于专利语料频率, 低频不一定是错误")
    lines.append("> Layer 3 (深度扫描) 需要手动触发, 结果仅供参考")

    return "\n".join(lines)


def _issue_to_dict(issue: ProofreadingIssue) -> dict:
    return dict(
        section=issue.section,
        page=issue.page,
        position=issue.position,
        original=issue.original,
        suggested=issue.suggested,
        issue_type=issue.issue_type,
        layer=issue.layer,
        confidence=issue.confidence,
        detail=issue.detail,
    )


def serialize_report(report: ProofreadingReport) -> str:
    data = dict(
        patent_title=report.patent_title,
        total_issues=report.total_issues,
        warnings=report.warnings,
        section_chars=report.section_chars,
        issues=[_issue_to_dict(i) for i in report.issues],
    )
    return json.dumps(data, ensure_ascii=False)


def format_report_html(report: ProofreadingReport, threshold: float = 0.0) -> str:
    parts = []

    # 诊断头部
    section_labels = {"description": "说明书", "claims": "权利要求书", "abstract": "摘要", "full_text": "全文"}
    if report.section_chars:
        chars_info = []
        for sec_id, count in report.section_chars.items():
            label = section_labels.get(sec_id, sec_id)
            chars_info.append(f"{label} {count} 字")
        parts.append(
            f"<div style='padding:8px 12px;background:#f0f7ff;border-radius:6px;margin-bottom:8px;"
            f"font-size:13px;color:#1a73e8;border:1px solid #cce5ff;'>"
            f"📊 检查了 {len(report.section_chars)} 个章节: {' | '.join(chars_info)}"
        )
        if report.warnings:
            parts.append(f"<div style='margin-top:4px;font-size:12px;color:#666;'>{' | '.join(report.warnings)}</div>")
        parts.append("</div>")

    if report.total_issues == 0:
        parts.append("<p style='color:#4caf50;font-size:16px;'>✅ 未发现疑似问题</p>")
        return "\n".join(parts)

    filtered = [i for i in report.issues if i.confidence >= threshold]
    if not filtered:
        parts.append(f"<p style='color:#999;font-size:14px;'>置信度 ≥ {threshold*100:.0f}% 的疑似问题不存在 (原始 {report.total_issues} 项被阈值过滤)</p>")
        return "\n".join(parts)

    high = [i for i in filtered if i.confidence >= 0.8]
    mid = [i for i in filtered if 0.6 <= i.confidence < 0.8]
    low = [i for i in filtered if i.confidence < 0.6]

    parts.append(f"<p style='color:#333;font-weight:bold;font-size:14px;'>发现 {len(filtered)} 项疑似问题 (共 {report.total_issues} 项原始, 阈值 ≥ {threshold*100:.0f}%)</p>")

    def _card(issue: ProofreadingIssue) -> str:
        pct = f"{issue.confidence*100:.0f}%"
        if issue.confidence >= 0.8:
            border = "#e74c3c"
        elif issue.confidence >= 0.6:
            border = "#f39c12"
        else:
            border = "#999"
        icon = {"rule": "⚡", "statistical": "📊", "deep": "🧠"}.get(issue.layer, "❓")
        page = issue.page or 1
        return (
            f"<div onclick='scrollLeftToPage({page})' class='formality-proof-link' "
            f"style='cursor:pointer;border:1px solid #e0e0e0;border-radius:6px;padding:10px;margin:8px 0;"
            f"border-left:4px solid {border};'>"
            f"<div style='font-weight:bold;font-size:14px;'>{icon} 疑似{issue.issue_type} "
            f"<span style='font-size:12px;color:#999;'>置信度 {pct}</span></div>"
            f"<div style='margin-top:4px;font-size:12px;color:#666;'>"
            f"[{issue.section}] 第{page}页</div>"
            f"<div style='margin-top:4px;font-size:13px;padding:4px 8px;background:#f8f8f8;"
            f"border-radius:4px;'>原文: {issue.original}</div>"
            f"<div style='margin-top:2px;font-size:13px;color:#2e7d32;'>建议: {issue.suggested}</div>"
            f"</div>"
        )

    if high:
        parts.append("<h4 style='color:#e74c3c;margin:12px 0 4px;'>较高置信度 (≥80%)</h4>")
        for i in high:
            parts.append(_card(i))
    if mid:
        parts.append("<h4 style='color:#f39c12;margin:12px 0 4px;'>中等置信度 (60-80%)</h4>")
        for i in mid:
            parts.append(_card(i))
    if low:
        parts.append("<h4 style='color:#999;margin:12px 0 4px;'>低置信度 (&lt;60%)</h4>")
        for i in low:
            parts.append(_card(i))

    parts.append(
        "<div style='margin-top:16px;padding:8px 12px;background:#fff8e1;border-radius:6px;"
        "font-size:12px;color:#856404;border:1px solid #ffc107;'>"
        "⚠️ 以上所有结果均为疑似问题，请人工核实后决定是否修改。<br>"
        "规则引擎由硬编码模式触发，统计模型基于专利语料频率，低频不一定是错误。"
        "</div>"
    )
    return "\n".join(parts)
