"""Shared pipeline: formality check + proofreading.

Both the production FormalityTab and the annotation tool call
run_full_check() to get identical results.
"""

from __future__ import annotations

from .pdf_extractor import extract_from_pdf, parse_request_form
from .checker import ALL_RULE_GROUPS, _guess_title
from .models import FormalityReport, ExaminationReport, CheckResult
from src.proofreading.engine import run_proofreading

SECTION_MAP = {
    "description": "说明书",
    "claims": "权利要求书",
    "abstract": "说明书摘要",
    "request_form": "发明专利请求书",
    "full_text": "全文",
}


def run_full_check(path: str, use_csc: bool = True, use_deep: bool = True) -> dict:
    """Run formality rules + proofreading (all layers).

    Returns:
        dict with keys:
          formality_report  – FormalityReport
          proof_report      – ProofreadingReport
          patent            – PatentApplication
          unified_issues    – list[dict]
          warnings          – list[str]
    """
    patent = extract_from_pdf(path)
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
                    detail=f"检查异常：{e}", suggestion="请人工核实",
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

    warnings = []
    if not patent.get("request_form"):
        warnings.append("未找到「发明专利请求书」节")
    if not patent.get("drawings"):
        warnings.append("未找到「说明书附图」节")
    if not patent.get("description"):
        warnings.append("未找到「说明书」节")

    proof_report = run_proofreading(patent, use_csc=use_csc, use_deep=use_deep)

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
                "page": p,
                "original": r.matched_text or "",
                "detail": f"{r.title}: {r.detail}",
                "suggested": r.suggestion or "",
                "issue_type": r.title,
                "layer": "formality",
                "confidence": 1.0,
                "section": cat,
                "severity": r.severity or "warning",
            })

    for i in proof_report.issues:
        conf = getattr(i, 'confidence', 1.0)
        sev = "error" if conf >= 0.8 else "warning" if conf >= 0.6 else "info"
        sec = SECTION_MAP.get(getattr(i, 'section', ''), getattr(i, 'section', ''))
        p = max(getattr(i, 'page', None) or 0, 0) + 1
        unified_issues.append({
            "page": p,
            "original": getattr(i, 'original', '') or '',
            "detail": getattr(i, 'detail', '') or '',
            "suggested": getattr(i, 'suggested', '') or '',
            "issue_type": getattr(i, 'issue_type', '') or '',
            "layer": getattr(i, 'layer', 'formality'),
            "confidence": conf,
            "section": sec,
            "severity": sev,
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

    return {
        "formality_report": formality_report,
        "proof_report": proof_report,
        "patent": patent,
        "unified_issues": unified_issues,
        "warnings": warnings,
    }
