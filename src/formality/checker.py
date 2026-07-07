from __future__ import annotations
from typing import Optional

from .models import PatentApplication, RequestForm, ExaminationReport, FormalityReport
from .pdf_extractor import extract_from_pdf, parse_request_form

from .rules.bibliographic import BIBLIOGRAPHIC_RULES
from .rules.description import DESCRIPTION_RULES
from .rules.claims import CLAIMS_RULES
from .rules.drawings import DRAWINGS_RULES
from .rules.misc import MISC_RULES

ALL_RULE_GROUPS = {
    "著录项目": BIBLIOGRAPHIC_RULES,
    "说明书": DESCRIPTION_RULES,
    "权利要求书": CLAIMS_RULES,
    "说明书附图": DRAWINGS_RULES,
    "其他/意识形态/摘要附图": MISC_RULES,
}


def check_patent(pdf_path: str) -> FormalityReport:
    """Main entry point: extract PDF, parse form, run all formality checks."""
    patent = extract_from_pdf(pdf_path)
    request_text = patent.get("request_form") or ""
    request = parse_request_form(request_text)

    report = FormalityReport()
    report.patent_title = request.invention_title or _guess_title(patent)

    for category, rules in ALL_RULE_GROUPS.items():
        cat_report = ExaminationReport()
        for rule in rules:
            try:
                result = rule.check(patent, request)
            except Exception as e:
                result = CheckResult(
                    rule_id=rule.rule_id,
                    title=rule.title,
                    passed=False,
                    severity="error",
                    detail=f"检查过程异常：{e}",
                    suggestion="请人工核实",
                )
            cat_report.results.append(result)
            cat_report.total_checks += 1
            if result.passed:
                cat_report.passed += 1
            else:
                cat_report.failed += 1
            report.summary.total_checks += 1
            if result.passed:
                report.summary.passed += 1
            else:
                report.summary.failed += 1
        report.category_reports[category] = cat_report

    if not patent.get("request_form"):
        report.warnings.append("未找到「发明专利请求书」节，著录项目检查可能不完整")
    if not patent.get("drawings"):
        report.warnings.append("未找到「说明书附图」节，附图相关检查跳过")
    if not patent.get("description"):
        report.warnings.append("未找到「说明书」节，说明书相关检查跳过")

    return report


def _guess_title(patent: PatentApplication) -> str:
    for sec_id in ("abstract", "description", "claims"):
        text = patent.get(sec_id)
        if text:
            lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
            if lines:
                return lines[0][:50]
    return "（未识别）"


from .models import CheckResult
