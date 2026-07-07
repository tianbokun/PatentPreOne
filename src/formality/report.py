from __future__ import annotations
import json, os, datetime
from .models import FormalityReport, ExaminationReport, CheckResult


def save_report(report: FormalityReport, pdf_path: str, output_dir: str = "") -> str:
    """Save full report (rules + check process + results) as JSON + Markdown."""
    if not output_dir:
        output_dir = os.path.dirname(pdf_path) if pdf_path else "."
    base = os.path.splitext(os.path.basename(pdf_path))[0] if pdf_path else "formality_report"
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = os.path.join(output_dir, f"{base}_{timestamp}.json")
    md_path = os.path.join(output_dir, f"{base}_{timestamp}.md")

    data = {
        "report_type": "发明专利初审形式缺陷检查报告",
        "patent_title": report.patent_title,
        "check_time": timestamp,
        "summary": {
            "total": report.summary.total_checks,
            "passed": report.summary.passed,
            "failed": report.summary.failed,
        },
        "warnings": report.warnings,
        "categories": {},
    }

    for cat, cat_report in report.category_reports.items():
        cat_data = {
            "total": cat_report.total_checks,
            "passed": cat_report.passed,
            "failed": cat_report.failed,
            "checks": [],
        }
        for r in cat_report.results:
            cat_data["checks"].append({
                "rule_id": r.rule_id,
                "title": r.title,
                "passed": r.passed,
                "severity": r.severity,
                "detail": r.detail,
                "suggestion": r.suggestion,
                "location": r.location,
            })
        data["categories"][cat] = cat_data

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    md = format_report(report)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    return json_path


def format_report(report: FormalityReport) -> str:
    lines = []
    lines.append("# 发明初审形式缺陷检查报告")
    lines.append("")
    if report.patent_title:
        lines.append(f"**申请文件**: {report.patent_title}")
    total = report.summary
    lines.append(f"**检查概况**: 共检查 {total.total_checks} 项，通过 {total.passed} 项，发现问题 {total.failed} 项")
    lines.append("")

    if report.warnings:
        for w in report.warnings:
            lines.append(f"> ⚠️ {w}")
        lines.append("")

    if total.failed == 0:
        lines.append("✅ **未发现形式缺陷**")
        return "\n".join(lines)

    for category, cat_report in report.category_reports.items():
        if cat_report.failed == 0:
            continue
        lines.append(f"---")
        lines.append(f"## {category}")
        lines.append(f"**{cat_report.failed} 项问题**（通过 {cat_report.passed}/{cat_report.total_checks}）")
        lines.append("")

        for result in cat_report.results:
            if result.passed:
                continue
            lines.append(_format_check_result(result))

    return "\n".join(lines)


def _format_check_result(r: CheckResult) -> str:
    severity_icon = {"error": "❌", "warning": "⚠️"}.get(r.severity, "❓")
    lines = [f"### {severity_icon} {r.title}  `{r.rule_id}`"]
    if r.detail:
        lines.append(f"**详情**: {r.detail}")
    if r.suggestion:
        lines.append(f"**修改建议**: {r.suggestion}")
    if r.location:
        lines.append(f"**位置**: {r.location}")
    return "\n".join(lines)


def format_summary(report: FormalityReport) -> str:
    s = report.summary
    if s.failed == 0:
        return f"✅ 全部 {s.total_checks} 项检查通过"
    parts = [f"❌ 发现 {s.failed} 项问题（共 {s.total_checks} 项）"]
    for cat, cr in report.category_reports.items():
        if cr.failed > 0:
            parts.append(f"  - {cat}: {cr.failed} 项问题")
    return "\n".join(parts)
