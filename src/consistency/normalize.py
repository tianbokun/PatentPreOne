from __future__ import annotations

import re

_PUNCT_MAP = {
    "，": ",", "。": ".", "；": ";", "：": ":",
    "（": "(", "）": ")", "！": "!", "？": "?",
    "【": "[", "】": "]", "、": ",", "《": "<", "》": ">",
    "“": '"', "”": '"', "‘": "'", "’": "'",
}

# 段落起始编号：[0001] / 裸 0001. / 权利要求编号 1. 1、 1．
_RE_PARA_NUM = re.compile(r"^\[\d{4}\]\s*", re.M)
_RE_BARE_PARA_NUM = re.compile(r"^\d{4}\s*[.、．]\s*", re.M)
# 权利要求编号后必须紧跟中文或行尾，避免误删行首小数（如 PDF 折行产生的
# "0.3。" → "0."，若剥离会破坏 0.3 的数字）。
_RE_CLAIM_NUM = re.compile(r"^(\d{1,3})\s*[.、．]\s*(?=[\u4e00-\u9fff]|$)", re.M)
# 段落编号+权利要求编号复合：0022.1、 0022.10.（单次剥离两者）
_RE_COMPOUND_NUM = re.compile(r"^\d{4}\s*[.、．]\s*\d{1,3}\s*[.、．]\s*", re.M)


def normalize(text: str, normalize_punct: bool = True,
              strip_para_nums: bool = True) -> tuple[str, list[int]]:
    """归一化文本，返回 (norm_text, index_map)。

    index_map[j] = 原文中 norm_text[j] 对应的字符偏移。
    归一化规则：空白仅保留 ASCII 字母/数字之间的单个空格（英文单词分隔），
    其余空白一律忽略；可选标点统一为半角；
    可选剔除段落编号 [0001] 与行首权利要求编号。
    """
    if not text:
        return "", []

    # 编号格式统一：1、1、 → 1.1.（两侧文档编号格式不同时归一化对齐）
    text = re.sub(r'(\d+)[、．](\d+)[、．]', r'\1.\2.', text)

    skip: set[int] = set()
    if strip_para_nums:
        for pat in (_RE_PARA_NUM, _RE_BARE_PARA_NUM, _RE_CLAIM_NUM,
                    _RE_COMPOUND_NUM):
            for m in pat.finditer(text):
                skip.update(range(m.start(), m.end()))

    norm_chars: list[str] = []
    index_map: list[int] = []
    space_pending = False
    space_off = None
    for idx, ch in enumerate(text):
        if idx in skip:
            continue
        if ch.isspace():
            if not space_pending:
                space_off = idx
            space_pending = True
            continue
        if space_pending:
            # 空格仅在两侧均为 ASCII 字母/数字时保留（英文单词分隔符）。
            # 其余一律丢弃：CJK 与数字/英文之间的排版间距（如 PDF 的
            # "权利要求 1 所述"）、折行伪影（"窗 口"）、布局空格。
            prev = norm_chars[-1] if norm_chars else ""
            if (prev and prev.isascii() and prev.isalnum()
                    and ch.isascii() and ch.isalnum()):
                norm_chars.append(" ")
                index_map.append(space_off)
            space_pending = False
        c = ch
        if normalize_punct:
            c = _PUNCT_MAP.get(c, c)
            o = ord(c)
            if 0xFF01 <= o <= 0xFF5E:  # 全角字母数字/标点 → 半角
                c = chr(o - 0xFEE0)
        norm_chars.append(c)
        index_map.append(idx)

    norm_text = "".join(norm_chars)
    # 过滤 Word 图片字段代码（INCLUDEPICTURE "url" \* MERGEFORMATINET）
    norm_text = re.sub(
        r'INCLUDEPICTURE\s*"[^"]*"\s*' + re.escape('\\*') + r'\s*MERGEFORMATINET',
        '', norm_text)
    return norm_text, index_map
