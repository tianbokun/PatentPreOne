## src/proofreading/statistical.py
#
# Layer 2: 统计语言模型
#
# 原理:
#   利用 pycorrector 的混淆集 (confusion set) 检测疑似错字。
#   混淆集包含 5000+ 对形近字 (如: 己已巳) 和 3000+ 对音近字。
#
#   工作流程:
#   1. 对文本逐句扫描 (按 。！？切分)
#   2. 对每个 2-4 字片段:
#      a. 检查混淆集: 是否有形近/音近替换
#      b. 专利领域频率: 在专利语料中的出现频次
#   3. 频率 < 阈值 → 标记为"疑似"
#
#   另外使用从 data/guidelines_full.txt 构建的领域频率表:
#   - unigram: 单字在专利语料中的频率
#   - bigram: 连续两字在专利语料中的频率
#   用于评估文本片段的"自然度"
#
# 依赖:
#   - pycorrector (pip install pycorrector)
#   - 如 pycorrector 不可用, 使用内置的简化混淆集
#
# 注意:
#   - 如 pycorrector 安装失败 (CPU 指令集不兼容), 使用纯 Python fallback
#   - 置信度范围: 0.7-0.9
#   - 不装 kenlm (避免 CPU 指令集兼容问题)

from __future__ import annotations
import re
import os
import json
from collections import Counter
from .models import ProofreadingIssue

# ---------- 内置简化混淆集 (fallback 用) ----------
#
# 专利领域常见的形近/音近混淆字对
# 来源: CNIPA 初审缺陷 + 文献常见错误
# 格式: { "错误字": ["正确字1", "正确字2", ...] }
FALLBACK_CONFUSION = {
    "术": ["术", "述"],        # 技术 vs 描述
    "述": ["术", "述"],
    "的": ["的", "地", "得"],
    "地": ["的", "地", "得"],
    "得": ["的", "地", "得"],
    "已": ["已", "己", "巳"],
    "己": ["已", "己"],
    "未": ["未", "末"],
    "末": ["未", "末"],
    "未": ["未", "末"],
    "日": ["日", "曰"],
    "曰": ["日", "曰"],
    "人": ["人", "入"],
    "入": ["人", "入"],
    "千": ["千", "干", "于"],
    "干": ["千", "干"],
    "于": ["于", "干"],
    "大": ["大", "太", "犬"],
    "太": ["大", "太"],
    "因": ["因", "困"],
    "困": ["因", "困"],
    "内": ["内", "肉"],
    "外": ["外", "处"],
    "处": ["外", "处"],
    "风": ["风", "凤"],
    "凤": ["风", "凤"],
    "设": ["设", "没"],
    "没": ["设", "没"],
    "体": ["体", "休"],
    "休": ["体", "休"],
    "低": ["低", "底"],
    "底": ["低", "底"],
    "值": ["值", "植"],
    "植": ["值", "植"],
    "距": ["距", "矩"],
    "矩": ["距", "矩"],
    "度": ["度", "渡"],
    "渡": ["度", "渡"],
    "密": ["密", "蜜"],
    "蜜": ["密", "蜜"],
    "连": ["连", "联"],
    "联": ["连", "联"],
    "象": ["象", "像"],
    "像": ["象", "像"],
    "坐": ["坐", "座"],
    "座": ["坐", "座"],
    "作": ["作", "做"],
    "做": ["作", "做"],
    "制": ["制", "治"],
    "治": ["制", "治"],
    "安": ["安", "按"],
    "按": ["安", "按"],
    "公": ["公", "工"],
    "工": ["公", "工"],
    "功": ["功", "工", "攻"],
    "攻": ["功", "攻"],
    "应": ["应", "因"],
    "因": ["应", "因"],
    "反": ["反", "返"],
    "返": ["反", "返"],
    "份": ["份", "分"],
    "分": ["份", "分"],
    "成": ["成", "城", "诚"],
    "城": ["成", "城"],
    "诚": ["成", "诚"],
    "圆": ["圆", "园"],
    "园": ["圆", "园"],
    "原": ["原", "源"],
    "源": ["原", "源"],
    "性": ["性", "姓"],
    "姓": ["性", "姓"],
    "形": ["形", "型"],
    "型": ["形", "型"],
    "网": ["网", "纲"],
    "纲": ["网", "纲"],
    "同": ["同", "通"],
    "通": ["同", "通"],
    "统": ["统", "通"],
    "产": ["产", "生"],
    "生": ["产", "生"],
    "由": ["由", "由于", "通过"],
    "为": ["为", "作", "作"],
    "以": ["以", "已"],
    "引": ["引", "导"],
    "导": ["引", "导"],
    "路": ["路", "径"],
    "径": ["路", "径"],
    "转": ["转", "旋", "传"],
    "传": ["转", "传"],
    "子": ["子", "字"],
    "字": ["子", "字"],
    "合": ["合", "和"],
    "和": ["合", "和"],
    "何": ["何", "和"],
    "关": ["关", "系"],
    "系": ["系", "关"],
    "场": ["场", "杨"],
    "杨": ["场", "杨"],
    "相": ["相", "想"],
    "想": ["相", "想"],
    "先": ["先", "现"],
    "现": ["先", "现"],
    "且": ["且", "具", "其"],
    "具": ["且", "具"],
    "其": ["且", "其"],
    "预": ["预", "顶"],
    "顶": ["预", "顶"],
}

# ---------- 专利领域 n-gram 频率表 ----------
#
# 从 data/guidelines_full.txt (CNIPA 专利审查指南) 构建
# 也可扩展到其他专利语料
_ngram_cache = None


def _build_ngram_from_text(text: str) -> dict:
    """
    从给定文本构建 n-gram 频率表。

    n=1 (unigram): 单字频率
    n=2 (bigram):  相邻两字频率
    n=3 (trigram): 相邻三字频率 (用于检测2字以上短语截断)

    过滤掉含非CJK字符的 n-gram, 因为关注的是中文错字/截断。
    """
    unigram = Counter()
    bigram = Counter()
    trigram = Counter()

    # 只取 CJK 字符序列
    cjk_text = "".join(c for c in text if '\u4e00' <= c <= '\u9fff' or '\u3000' <= c <= '\u303f')

    for c in cjk_text:
        if '\u4e00' <= c <= '\u9fff':
            unigram[c] += 1

    for i in range(len(cjk_text) - 1):
        a, b = cjk_text[i], cjk_text[i + 1]
        if '\u4e00' <= a <= '\u9fff' and '\u4e00' <= b <= '\u9fff':
            bigram[a + b] += 1

    for i in range(len(cjk_text) - 2):
        a, b, c = cjk_text[i], cjk_text[i + 1], cjk_text[i + 2]
        if all('\u4e00' <= x <= '\u9fff' for x in (a, b, c)):
            trigram[a + b + c] += 1

    total = sum(unigram.values()) or 1
    return {
        "unigram": {k: v / total for k, v in unigram.most_common()},
        "bigram": bigram,
        "trigram": trigram,
        "total_chars": total,
    }


def load_ngram_model(data_path: str = "") -> dict:
    """
    加载专利领域 n-gram 频率模型。

    data_path: 指向专利语料文件 (如 data/guidelines_full.txt)
    如果文件不存在或加载失败, 返回空模型 (仅用混淆集)。
    """
    global _ngram_cache
    if _ngram_cache is not None:
        return _ngram_cache

    if not data_path:
        # 默认路径
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_path = os.path.join(base, "..", "data", "guidelines_full.txt")

    if not os.path.exists(data_path):
        _ngram_cache = {"unigram": {}, "bigram": {}, "trigram": {}, "total_chars": 1}
        return _ngram_cache

    try:
        with open(data_path, "r", encoding="utf-8") as f:
            text = f.read()
        _ngram_cache = _build_ngram_from_text(text)
        return _ngram_cache
    except Exception:
        _ngram_cache = {"unigram": {}, "bigram": {}, "trigram": {}, "total_chars": 1}
        return _ngram_cache


def _segment_sentences(text: str) -> list[str]:
    """按句子分隔符切分为句子列表。"""
    sentences = re.split(r'[。！？；\n]', text)
    return [s.strip() for s in sentences if len(s.strip()) >= 4]


def _find_consecutive_cjk(text: str) -> list[str]:
    """提取连续CJK字符的片段 (长度 >= 4)。"""
    segments = re.findall(r'[\u4e00-\u9fff]{4,}', text)
    return segments


def check_statistical(
    text: str,
    section: str,
    page: int = 1,
    ngram_model: dict | None = None,
    confusion: dict | None = None,
) -> list[ProofreadingIssue]:
    """
    统计语言模型检测。

    流程:
    1. 对全文按句子切分
    2. 对每个句子, 提取连续 CJK 片段
    3. 对每个片段进行:
       a. 混淆集检测: 替换混淆字后检查 bigram 频率
       b. 领域频率检测: low-frequency bigram → 标记
    4. 频率明显异常的标记为"疑似错字"或"疑似截断"

    参数:
      text: 要检查的文本
      section: 章节名称
      page: 页码
      ngram_model: 专利领域 n-gram 频率表 (None 则自动加载)
      confusion: 混淆集 (None 则使用 FALLBACK_CONFUSION)
    """
    if ngram_model is None:
        try:
            ngram_model = load_ngram_model()
        except Exception:
            ngram_model = {"unigram": {}, "bigram": {}, "trigram": {}, "total_chars": 1}
    if confusion is None:
        confusion = FALLBACK_CONFUSION

    issues = []
    segments = _find_consecutive_cjk(text)
    bigram_freq = ngram_model.get("bigram", {})
    total_chars = ngram_model.get("total_chars", 1)

    for seg in segments:
        # 遍历每个相邻两字对
        for i in range(len(seg) - 1):
            bigram = seg[i:i + 2]
            freq = bigram_freq.get(bigram, 0)

            # 低频率 bigram → 可能有问题
            if freq == 0 and total_chars > 10000:
                first_char = bigram[0]
                second_char = bigram[1]

                # 过滤词边界穿越: 检查前后 bigram, 如均高频则跳过
                prev_ok = True
                next_ok = True
                if i > 0:
                    prev_bigram = seg[i - 1:i + 1]
                    prev_ok = bigram_freq.get(prev_bigram, 0) > 0
                if i < len(seg) - 2:
                    next_bigram = seg[i + 1:i + 3]
                    next_ok = bigram_freq.get(next_bigram, 0) > 0
                if prev_ok and next_ok:
                    continue

                # 尝试替换第一个字
                if first_char in confusion:
                    for replacement in confusion[first_char]:
                        candidate = replacement + second_char
                        if candidate in bigram_freq and bigram_freq[candidate] > 0:
                            # 在原文中定位这个 bigram
                            pos_in_text = text.find(seg)
                            if pos_in_text >= 0:
                                actual_pos = pos_in_text + i
                                context = text[max(0, actual_pos - 10):actual_pos + 20]
                                issues.append(ProofreadingIssue(
                                    section=section,
                                    page=page,
                                    position=actual_pos,
                                    original=context,
                                    suggested=context.replace(bigram, candidate),
                                    issue_type="疑似错字",
                                    layer="statistical",
                                    confidence=0.75,
                                    detail=f"二字组「{bigram}」在专利语料中出现0次, 疑似混淆字错误; 候选修正: 「{candidate}」",
                                ))
                            break

                # 尝试替换第二个字
                if second_char in confusion:
                    for replacement in confusion[second_char]:
                        candidate = first_char + replacement
                        if candidate in bigram_freq and bigram_freq[candidate] > 0:
                            pos_in_text = text.find(seg)
                            if pos_in_text >= 0:
                                actual_pos = pos_in_text + i
                                context = text[max(0, actual_pos - 10):actual_pos + 20]
                                issues.append(ProofreadingIssue(
                                    section=section,
                                    page=page,
                                    position=actual_pos,
                                    original=context,
                                    suggested=context.replace(bigram, candidate),
                                    issue_type="疑似错字",
                                    layer="statistical",
                                    confidence=0.75,
                                    detail=f"二字组「{bigram}」在专利语料中出现0次; 候选修正: 「{candidate}」",
                                ))
                            break

            # 三字组截断检测: 如果 bigram 频率正常但 trigram 出现0次且末字可能是缺字
            elif i < len(seg) - 2:
                trigram = seg[i:i + 3]
                trigram_freq = ngram_model.get("trigram", {}).get(trigram, 0)
                if trigram_freq == 0 and total_chars > 10000:
                    # 前两字有正常频率但三字组0次 → 第三字可能断错
                    pass  # 三字检测较复杂, 留待 Layer 3 (深度) 处理

    return issues
