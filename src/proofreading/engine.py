## src/proofreading/engine.py
#
# 三层校对调度器
#
# 运行流程:
#   1. 接收 patent (PatentApplication) 和 request (RequestForm)
#   2. 对每个包含文本的章节 (说明书/权利要求书/摘要):
#      a. Layer 1: 规则引擎 (bracket → boundary → typos)
#      b. Layer 2: 统计模型 (混淆集 + n-gram 频率)
#      c. Layer 3: (可选) 深度扫描
#   3. 合并结果, 排序, 输出 ProofreadingReport
#
# 调用:
#   from src.proofreading.engine import run_proofreading
#   report = run_proofreading(patent)

from __future__ import annotations
from .models import ProofreadingIssue, ProofreadingReport
from .rules.bracket import check_brackets
from .rules.boundary import check_boundary
from .rules.typos import check_typos
from .statistical import check_statistical, load_ngram_model
from .merge import merge_results
from .report import format_report

# Layer 3 (deep) 可选导入
try:
    from .deep import check_deep
    DEEP_AVAILABLE = True
except ImportError:
    DEEP_AVAILABLE = False


def run_proofreading(
    patent,
    sections: list[str] | None = None,
    use_deep: bool = False,
) -> ProofreadingReport:
    """
    对专利文本进行三层校对。

    参数:
      patent: PatentApplication 对象 (来自 formality 系统)
      sections: 要检查的章节列表, 默认 ["description", "claims", "abstract"]
      use_deep: 是否启用 Layer 3 深度扫描 (较慢)

    返回:
      ProofreadingReport 对象
    """
    if sections is None:
        sections = ["description", "claims", "abstract"]

    report = ProofreadingReport()
    report.patent_title = _guess_title(patent)

    # 如果标准章节都为空, 尝试 full_text
    has_any_text = any(patent.get(sec_id) for sec_id in sections if patent.get(sec_id))
    if not has_any_text and patent.get("full_text"):
        sections = ["full_text"]

    # 加载 n-gram 模型 (Layer 2 需要)
    ngram_model = None
    try:
        ngram_model = load_ngram_model()
    except Exception:
        pass

    all_issues = []

    for sec_id in sections:
        sec = patent.sections.get(sec_id)
        if not sec or not sec.text:
            continue
        text = sec.text
        page = sec.page_range[0] if sec.page_range else 1
        report.section_chars[sec_id] = len(text.strip())

        # --- Layer 1: 规则引擎 ---
        all_issues.extend(check_brackets(text, section=sec_id, page=page))
        all_issues.extend(check_boundary(text, section=sec_id, page=page))
        all_issues.extend(check_typos(text, section=sec_id, page=page))

        # --- Layer 2: 统计模型 ---
        all_issues.extend(check_statistical(
            text, section=sec_id, page=page, ngram_model=ngram_model,
        ))

        # --- Layer 3: 深度扫描 (可选) ---
        if use_deep and DEEP_AVAILABLE:
            try:
                all_issues.extend(check_deep(text, section=sec_id, page=page))
            except Exception as e:
                report.warnings.append(f"深度扫描 {sec_id} 失败: {e}")

    # 合并去重
    report.issues = merge_results(all_issues)
    report.total_issues = len(report.issues)

    # 按层统计（放入警告列表前段供报告使用）
    if report.total_issues > 0:
        lc = {}
        for iss in report.issues:
            lc[iss.layer] = lc.get(iss.layer, 0) + 1
        layer_info = []
        layer_info.append(f"规则引擎: {lc.get('rule', 0)} 项")
        layer_info.append(f"统计模型: {lc.get('statistical', 0)} 项")
        layer_info.append(f"深度扫描: {lc.get('deep', 0)} 项")
        report.warnings.insert(0, " | ".join(layer_info))

    if not ngram_model or not ngram_model.get("unigram"):
        report.warnings.append("专利领域 n-gram 模型未加载, Layer 2 (统计) 精度受限")

    return report


def _guess_title(patent) -> str:
    """尝试从专利中提取标题。"""
    for sec_id in ("abstract", "description", "claims"):
        text = patent.get(sec_id)
        if text:
            lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
            if lines:
                return lines[0][:50]
    return "（未识别）"
