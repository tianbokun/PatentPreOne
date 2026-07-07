## src/proofreading/rules/boundary.py
#
# 段落边界完整性检查 (对应 formality 中的 DESC-12)
#
# 原理:
#   PDF 文本层在段落/章节边界处可能丢字, 表现为:
#   - 某段末尾不是完整的句子结束 (。！？）」】 等)
#   - 某段开头不是句子起始 (首字非大写/中文非正常起始)
#   - 末尾连续几字在专利语料中出现频率极低 (如"最大功率总"中的"总"可能是"总和"的截断)
#
# 启发式方法:
#   1. 末字符检查: 段落末尾是否为句子结束符
#   2. 末句完整性: 提取最后一句 (按。！？切分), 检查是否完整
#   3. 首字符检查: 段落首字是否为标点/连接词等不合理的起始
#   4. 截断检测: 末位 CJK 加常见后缀能否形成有效 n-gram
#
# 注意:
#   检查结果均为"疑似", 置信度 0.5 (规则引擎, 保守)
#   无法判断专利原文是否本身就不完整, 仅标记边界异常

from __future__ import annotations
import re
from ..models import ProofreadingIssue
from ..statistical import load_ngram_model

SENTENCE_END = set("。！？；）】」》\"\"''")
COMMON_SUFFIXES = "的和了着在等与或及以及之其该个种类型式方法装置系统结构组件的"


def check_boundary(text: str, section: str = "说明书", page: int = 1) -> list[ProofreadingIssue]:
    issues = []
    paragraphs = text.split("\n")

    for para_idx, para in enumerate(paragraphs):
        para = para.strip()
        if len(para) < 3:
            continue
        if re.match(r'^[\d\s.、．]+$', para):
            continue

        last_char = para[-1]
        first_char = para[0]

        is_cjk = '\u4e00' <= last_char <= '\u9fff'

        # 1. 末字符检查
        if is_cjk and last_char not in SENTENCE_END:
            context = para[-20:] if len(para) >= 20 else para
            issues.append(ProofreadingIssue(
                section=section,
                page=page,
                position=max(0, len(text[:text.find(para) + len(para)]) - 1),
                original=context,
                suggested=context,
                issue_type="疑似段落截断",
                layer="rule",
                confidence=0.5,
                detail=f"段落以中文字符「{last_char}」结尾, 缺少句号等结束符, 可能被截断",
            ))

        # 2. 首字符检查
        if first_char in ("。", "，", "、", "；", "：", "？", "！", "。"):
            context = para[:30] if len(para) >= 30 else para
            issues.append(ProofreadingIssue(
                section=section,
                page=page,
                position=text.find(para),
                original=context,
                suggested=context,
                issue_type="疑似段落起始异常",
                layer="rule",
                confidence=0.5,
                detail=f"段落以标点符号「{first_char}」开头, 可能与前段合并/截断异常",
            ))

        # 3. 末句完整性
        sentences = re.split(r'[。！？；]', para)
        if sentences:
            last_sentence = sentences[-1].strip()
            if 0 < len(last_sentence) < 4 and not re.match(r'^[如图见参依根]', last_sentence):
                context = para[-30:] if len(para) >= 30 else para
                issues.append(ProofreadingIssue(
                    section=section,
                    page=page,
                    position=max(0, text.find(para) + len(para) - len(last_sentence)),
                    original=context,
                    suggested=context,
                    issue_type="疑似末句不完整",
                    layer="rule",
                    confidence=0.5,
                    detail=f"段落最后一句「{last_sentence}」过短({len(last_sentence)}字), 可能不完整",
                ))

        # 4. 截断检测: 末位 CJK 加常见后缀能否形成有效 trigram
        if is_cjk and last_char not in SENTENCE_END:
            _check_truncation(text, para, para_idx, issues, section, page)

    return issues


def _check_truncation(full_text, para, para_idx, issues, section, page):
    cjk_tail = re.search(r'([\u4e00-\u9fff]+)$', para.strip())
    if not cjk_tail:
        return
    tail = cjk_tail.group(1)
    if len(tail) < 2:
        return

    try:
        ngram = load_ngram_model()
    except Exception:
        return
    if not ngram or not ngram.get("bigram"):
        return

    bigram_freq = ngram["bigram"]
    trigram_freq = ngram.get("trigram", {})

    for length in range(2, min(len(tail), 4) + 1):
        chunk = tail[-length:]
        for suffix in COMMON_SUFFIXES:
            candidate = chunk + suffix
            all_ok = all(bigram_freq.get(candidate[j:j + 2], 0) > 0 for j in range(len(candidate) - 1))
            if not all_ok:
                continue
            trig_ok = all(trigram_freq.get(candidate[j:j + 3], 0) > 0 for j in range(len(candidate) - 2)) if len(candidate) >= 3 else True
            if trig_ok:
                pos = full_text.find(para)
                if pos >= 0:
                    context = para[-20:] if len(para) >= 20 else para
                    issues.append(ProofreadingIssue(
                        section=section,
                        page=page,
                        position=pos + len(para) - len(tail),
                        original=context,
                        suggested=para + suffix,
                        issue_type="疑似截断",
                        layer="rule",
                        confidence=0.55,
                        detail=f"段落末尾「{chunk}」可能被截断, 候选补全: 「{candidate}」",
                    ))
                return
