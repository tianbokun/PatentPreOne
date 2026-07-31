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
_RE_CLAIM_NUM = re.compile(r"^(\d{1,3})\s*[.、．]\s*", re.M)


def normalize(text: str, normalize_punct: bool = True,
              strip_para_nums: bool = True) -> tuple[str, list[int]]:
    """归一化文本，返回 (norm_text, index_map)。

    index_map[j] = 原文中 norm_text[j] 对应的字符偏移。
    归一化规则：空白（含换行）压缩为单个空格；可选标点统一为半角；
    可选剔除段落编号 [0001] 与行首权利要求编号。
    """
    if not text:
        return "", []

    skip: set[int] = set()
    if strip_para_nums:
        for pat in (_RE_PARA_NUM, _RE_BARE_PARA_NUM, _RE_CLAIM_NUM):
            for m in pat.finditer(text):
                skip.update(range(m.start(), m.end()))

    norm_chars: list[str] = []
    index_map: list[int] = []
    space_pending = False
    for idx, ch in enumerate(text):
        if idx in skip:
            continue
        c = ch
        if c.isspace():
            if not space_pending:
                norm_chars.append(" ")
                index_map.append(idx)
            space_pending = True
            continue
        space_pending = False
        if normalize_punct:
            c = _PUNCT_MAP.get(c, c)
            o = ord(c)
            if 0xFF01 <= o <= 0xFF5E:  # 全角字母数字/标点 → 半角
                c = chr(o - 0xFEE0)
        norm_chars.append(c)
        index_map.append(idx)

    return "".join(norm_chars), index_map
