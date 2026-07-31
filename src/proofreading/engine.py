# src/proofreading/engine.py
#
# 校对调度器
#
# 运行流程:
#   1. 接收 patent (PatentApplication) 和 request (RequestForm)
#   2. 对每个包含文本的章节 (说明书/权利要求书/摘要):
#      a. 规则引擎: bracket → boundary (reflow后) → typos
#      b. MacBERT 深度扫描 (CSC 模型)
#      c. (可选) LLM 深度校对
#   3. ASCII 过滤 (丢弃纯字母/数字改动)
#   4. 合并结果, 排序, 输出 ProofreadingReport
#
# 调用:
#   from src.proofreading.engine import run_proofreading
#   report = run_proofreading(patent)

from __future__ import annotations
from .models import ProofreadingReport
from .rules.bracket import check_brackets
from .rules.boundary import check_boundary
from .rules.typos import check_typos
from .reflow import reflow_paragraphs
from .merge import merge_results
from .deep import check_deep

# Layer 4 (LLM) 可选导入
try:
    from .csc_llm import check_llm as check_llm
    LLM_AVAILABLE = True
except ImportError:
    LLM_AVAILABLE = False


def _filter_ascii_only_issues(issues: list) -> list:
    """丢弃原文↔建议差异仅涉 ASCII 字母/数字的 issue。"""
    filtered = []
    for iss in issues:
        orig = getattr(iss, 'original', '') or ''
        sug = getattr(iss, 'suggested', '') or ''
        diff_chars = set()
        for a, b in zip(orig, sug):
            if a != b:
                diff_chars.add(a)
                diff_chars.add(b)
        if len(orig) != len(sug):
            for c in orig[len(sug):]:
                diff_chars.add(c)
            for c in sug[len(orig):]:
                diff_chars.add(c)
        if diff_chars and all(c.isascii() and (c.isalnum() or c == '_') for c in diff_chars):
            continue
        filtered.append(iss)
    return filtered


def run_proofreading(
    patent,
    sections: list[str] | None = None,
    use_csc: bool = True,
    use_deep: bool = False,
) -> ProofreadingReport:
    """
    对专利文本进行多层校对。

    参数:
      patent: PatentApplication 对象 (来自 formality 系统)
      sections: 要检查的章节列表, 默认 ["description", "claims", "abstract"]
      use_csc: 是否启用 MacBERT 深度扫描 (约 1-2分钟/篇 CPU)
      use_deep: 是否启用 LLM 深度校对 (需 LLM 服务)

    返回:
      ProofreadingReport 对象
    """
    if sections is None:
        sections = ["description", "claims", "abstract"]

    report = ProofreadingReport()
    report.patent_title = _guess_title(patent)

    has_any_text = any(patent.get(sec_id) for sec_id in sections if patent.get(sec_id))
    if not has_any_text and patent.get("full_text"):
        sections = ["full_text"]

    all_issues = []

    for sec_id in sections:
        sec = patent.sections.get(sec_id)
        if not sec or not sec.text:
            continue
        text = sec.text
        page = sec.page_range[0] if sec.page_range else 1
        report.section_chars[sec_id] = len(text.strip())

        all_issues.extend(check_brackets(text, section=sec_id, page=page))
        all_issues.extend(check_boundary(reflow_paragraphs(text), section=sec_id, page=page))
        all_issues.extend(check_typos(text, section=sec_id, page=page))

        if use_csc:
            try:
                all_issues.extend(check_deep(text, section=sec_id, page=page))
            except Exception as e:
                report.warnings.append(f"MacBERT 扫描 {sec_id} 失败: {e}")

        if use_deep:
            try:
                all_issues.extend(check_llm(text, section=sec_id, page=page))
            except Exception as e:
                report.warnings.append(f"LLM 校对 {sec_id} 失败: {e}")

    all_issues = _filter_ascii_only_issues(all_issues)
    report.issues = merge_results(all_issues)
    report.total_issues = len(report.issues)

    if report.total_issues > 0:
        lc = {}
        for iss in report.issues:
            lc[iss.layer] = lc.get(iss.layer, 0) + 1
        layer_info = []
        layer_info.append(f"规则引擎: {lc.get('rule', 0)} 项")
        layer_info.append(f"深度扫描: {lc.get('deep', 0)} 项")
        report.warnings.insert(0, " | ".join(layer_info))

    return report


def _guess_title(patent) -> str:
    for sec_id in ("abstract", "description", "claims"):
        text = patent.get(sec_id)
        if text:
            lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
            if lines:
                return lines[0][:50]
    return "（未识别）"
