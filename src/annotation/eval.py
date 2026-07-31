#!/usr/bin/env python3
"""
批量评估工具: 用 pdf_annotations 中的标注数据, 对照跑 formality + proofreading,
输出漏报/覆盖情况。

用法:
  PYTHONPATH=. python -m src.annotation.eval
"""
from __future__ import annotations
import os
import sys

ISSUE_TYPE_TO_RULE = {
    # 说明书 → formality rules
    "发明名称与请求书中不一致": "DESC-01",
    "缺少附图说明": "DESC-02",
    "提及附图但缺少附图": "DESC-03",
    "提及表格但缺少表格": "DESC-04",
    "小标题【发明内容】重复": "DESC-05",
    '包含"见附件"等不规范用语': "DESC-06",
    "说明书结尾缺少句号": "DESC-07",
    "说明书中含有插图": "DESC-08",
    "附图说明与附图明显不对应": "DESC-09",
    "发明名称未包含权利要求书保护的客体": "DESC-11",
    # 权利要求书 → formality rules
    "权项编号明显有误": "CLAIM-01",
    "一项权利要求中包含多项权利要求内容": "CLAIM-02",
    "权利要求书中包含外文": "CLAIM-03",
    "权利要求书中包含乱码": "CLAIM-04",
    # 说明书附图 → formality rules
    "说明书附图未按顺序连续编号": "DRAW-01",
    "说明书附图包含外文": "DRAW-02",
    "说明书附图不清晰": "DRAW-03",
    "说明书附图包含二维码图片": "DRAW-04",
    "说明书附图包含清晰人脸": "DRAW-05",
    # 其他 → formality rules
    "申请文件中含有非技术用语": "MISC-01",
    "申请文件中包含外文": "MISC-02",
    "申请文件中包含乱码": "MISC-03",
    "违反专利法第五条（涉及违法/妨害公共秩序内容）": "MISC-04",
    "申请文件中公式、表格、附图等显示不完整或重叠": "MISC-05",
    "摘要附图不是说明书附图中的一幅": "DRAW-06",
    "摘要附图是现有技术": "DRAW-07",
    "地图绘制不规范": "MISC-06",
    "表述不规范（意识形态相关）": "MISC-07",
    # 文本校对-规则 → proofreading rules
    "疑似括号不匹配": "proofreading.bracket",
    "疑似多余的关闭括号": "proofreading.bracket",
    "疑似未关闭的括号": "proofreading.bracket",
    "疑似段落截断": "proofreading.boundary",
    "疑似段落起始异常": "proofreading.boundary",
    "疑似末句不完整": "proofreading.boundary",
    "疑似截断": "proofreading.boundary",
    "疑似错字": "proofreading.typos",
    # 文本校对-AI → proofreading deep
    "疑似错字 (统计)": "proofreading.statistical",
    "疑似错字 (深度)": "proofreading.deep",
    # 说明书 → proofreading (错字/漏字/多字走 MacBERT)
    "含有错别字": "proofreading.deep",
}

PROOFREADING_ISSUE_TYPES = {
    "proofreading.bracket", "proofreading.boundary", "proofreading.typos",
    "proofreading.statistical", "proofreading.deep",
}


def _check_matchers(formality_rules: list, proofreading_issues: list,
                    page: int, extracted_text: str, issue_type: str) -> list[str]:
    matched = []
    for res in formality_rules:
        if res.passed:
            continue
        if ISSUE_TYPE_TO_RULE.get(issue_type) == res.rule_id:
            matched.append(f"formality.{res.rule_id}")
            continue
        if extracted_text and res.matched_text:
            if res.matched_text in extracted_text or extracted_text in res.matched_text:
                if res.page is None or res.page == page:
                    matched.append(f"formality.{res.rule_id}")

    for iss in proofreading_issues:
        expected_layer = ISSUE_TYPE_TO_RULE.get(issue_type, "")
        if expected_layer in PROOFREADING_ISSUE_TYPES:
            layer_map = {
                "proofreading.bracket": "rule",
                "proofreading.boundary": "rule",
                "proofreading.typos": "rule",
                "proofreading.statistical": "statistical",
                "proofreading.deep": "deep",
            }
            if layer_map.get(expected_layer) != iss.layer:
                continue
        if extracted_text and iss.original:
            orig_clean = extracted_text.replace(" ", "").replace("\n", "")
            iss_clean = iss.original.replace(" ", "").replace("\n", "")
            if iss_clean in orig_clean or orig_clean in iss_clean:
                matched.append(f"{iss.layer}.{iss.issue_type}")
                continue
            from difflib import SequenceMatcher
            if SequenceMatcher(None, orig_clean, iss_clean).ratio() > 0.6:
                matched.append(f"{iss.layer}.{iss.issue_type}")

    return matched


def run_eval(use_csc: bool = False, use_deep: bool = False):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

    from src.annotation.pdf_db import PdfAnnotationRepo
    from src.formality.checker import check_patent as formality_check
    from src.proofreading.engine import run_proofreading as proofreading_run

    repo = PdfAnnotationRepo()
    all_anns = repo.get()
    if not all_anns:
        print("⚠️  pdf_annotations 表中无标注数据, 请先用标注工具标注 PDF")
        return

    by_pdf: dict[str, list[dict]] = {}
    for a in all_anns:
        by_pdf.setdefault(a["pdf_name"], []).append(a)

    total_anns = len(all_anns)
    total_matched = 0
    total_missed = 0

    print("=" * 60)
    print(f"  PDF 标注覆盖率评估 (共 {total_anns} 条标注, {len(by_pdf)} 个 PDF)")
    print("=" * 60)
    print()

    pdf_missed = []
    pdf_not_found = []

    for pdf_name, anns in sorted(by_pdf.items()):
        pdf_path = anns[0].get("pdf_path") or ""
        print(f"\n{'─'*50}")
        print(f"  📄 {pdf_name}")
        print(f"    路径: {pdf_path}")
        print(f"    标注数: {len(anns)}")

        if not pdf_path or not os.path.exists(pdf_path):
            print("    ⚠️   PDF 文件不存在, 跳过检查")
            pdf_not_found.append(pdf_name)
            continue

        formality_results = []
        proofreading_issues = []
        try:
            report = formality_check(pdf_path)
            for cat_rep in report.category_reports.values():
                formality_results.extend(cat_rep.results)
        except Exception as e:
            print(f"    ⚠️  formality 检查失败: {e}")

        try:
            from src.formality.pdf_extractor import extract_from_pdf
            patent = extract_from_pdf(pdf_path)
            proof_report = proofreading_run(patent, use_csc=use_csc, use_deep=use_deep)
            proofreading_issues = proof_report.issues
        except Exception as e:
            print(f"    ⚠️  proofreading 检查失败: {e}")

        pdf_hits = 0
        for a in anns:
            issue_type = a.get("issue_type", "")
            page = a.get("page", 0)
            extracted_text = a.get("extracted_text", "") or ""

            matched = _check_matchers(
                formality_results, proofreading_issues,
                page, extracted_text, issue_type,
            )
            if matched:
                pdf_hits += 1
                total_matched += 1
                print(f"    ✅ P{a['page']} {issue_type[:25]:<25s} → {', '.join(matched)}")
            else:
                total_missed += 1
                snippet = (extracted_text or "")[:40].replace("\n", " ")
                print(f"    ❌ P{a['page']} {issue_type[:25]:<25s} 漏报 (原文: {snippet})")
                pdf_missed.append((pdf_name, a["page"], issue_type, extracted_text[:80]))

    print(f"\n{'='*60}")
    print("  汇总")
    print("=" * 60)
    total = total_matched + total_missed
    rate = total_matched / total * 100 if total else 0
    print(f"  总标注: {total}")
    print(f"  命中:   {total_matched} ({rate:.0f}%)")
    print(f"  漏报:   {total_missed}")
    if pdf_missed:
        print("\n  漏报明细:")
        for name, p, t, txt in pdf_missed:
            print(f"    - {name} P{p} [{t}] {txt[:50]}")
    if pdf_not_found:
        print(f"\n  未找到的 PDF: {', '.join(pdf_not_found)}")
    print()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="PDF 标注覆盖率评估")
    parser.add_argument("--csc", action="store_true",
                        help="启用 MacBERT 深度扫描 (较慢, 约1-2分钟/篇)")
    parser.add_argument("--llm", action="store_true",
                        help="启用 LLM 深度校对 (需 LLM 服务)")
    args = parser.parse_args()
    run_eval(use_csc=args.csc, use_deep=args.llm)
