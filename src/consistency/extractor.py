from __future__ import annotations

import re

# 章节标题 → 统一 key；"摘要附图"/"说明书附图" 仅作章节截断点，不开启新章节
_TITLES = {
    "说明书摘要": "abstract",
    "摘要": "abstract",
    "权利要求书": "claims",
    "说明书": "description",
}
_CUT_ONLY = frozenset({"摘要附图", "说明书附图"})

_ZERO_WIDTH = "\u200b\u200c\u200d\ufeff"

# 结构兜底：说明书的子标题（章节标题缺失时定位说明书正文起点）
_DESC_HEADS = ("技术领域", "背景技术", "发明内容", "附图说明", "具体实施方式")
# 权利要求起始：行首 "1." / "1、" / "1．"
_RE_CLAIM_START = re.compile(r"^\d{1,3}\s*[.、．]\s*\S")


def _clean(line: str) -> str:
    """剔除零宽字符与空白后返回，用于标题精确匹配。"""
    for ch in _ZERO_WIDTH:
        line = line.replace(ch, "")
    return line.strip()


def _classify(line: str):
    """返回 (is_title, key)。is_title=False 表示纯截断点。"""
    t = _clean(line)
    if t in _TITLES:
        return True, _TITLES[t]
    if t in _CUT_ONLY:
        return False, None
    return None, None


def _by_titles(lines: list[str]) -> dict[str, tuple[str, int]]:
    """按精确标题行切分。标题在流末尾导致内容为空时丢弃。

    返回 {key: (content, 开启该章节的标题行下标)}。
    """
    sections: dict[str, tuple[str, int]] = {}
    cur: str | None = None
    start = -1
    last_title = -1

    def flush(end: int):
        nonlocal cur, start
        if cur is not None and start < end:
            content = "\n".join(lines[start:end]).strip()
            if content:
                if cur not in sections:
                    sections[cur] = (content, last_title)
                else:
                    prev_content, _ = sections[cur]
                    sections[cur] = (prev_content + "\n" + content, last_title)
        cur = None
        start = -1

    for i, raw in enumerate(lines):
        kind, key = _classify(raw)
        if kind is None:
            continue
        if not kind:
            # 纯截断点：结束当前章节
            flush(i)
            continue
        if cur is None or cur != key:
            flush(i)
            cur = key
            last_title = i
            start = i + 1
        # 同标题连续出现（页眉重复）→ 继续累积

    flush(len(lines))
    return sections


def _fallback(lines: list[str]) -> dict[str, str]:
    """精确标题缺失时的结构兜底。仅补充由标题未识别出的章节。"""
    desc_start = None
    for i, ln in enumerate(lines):
        if any(ln.strip().startswith(h) for h in _DESC_HEADS):
            desc_start = i
            break

    claims_start = None
    for i, ln in enumerate(lines):
        if _RE_CLAIM_START.match(ln.strip()):
            claims_start = i
            break

    secs: dict[str, str] = {}
    if desc_start is not None:
        secs["description"] = "\n".join(lines[desc_start:]).strip()
    if claims_start is not None:
        if desc_start is not None and claims_start > desc_start:
            claims_start = None
        else:
            end = desc_start if desc_start is not None else len(lines)
            secs["claims"] = "\n".join(lines[claims_start:end]).strip()
    if claims_start is not None and claims_start > 0:
        pre = lines[:claims_start]
        j = 0
        while j < len(pre) and not pre[j].strip():
            j += 1
        k = j
        while k < len(pre) and pre[k].strip():
            k += 1
        if k > j:
            secs["abstract"] = "\n".join(pre[j:k]).strip()
    return secs


def extract_sections(text: str) -> dict[str, str]:
    """按章节标题切分专利文本。

    优先使用精确标题行（说明书摘要/摘要、权利要求书、说明书）。
    标题缺失时启用结构兜底：说明书由子标题（技术领域等）定位，
    权利要求由行首编号定位，摘要取权利要求之前的连续段落。
    返回 {"abstract": ..., "claims": ..., "description": ...}，
    未识别到的章节不出现。
    """
    lines = text.split("\n")
    by_title = _by_titles(lines)
    last_nonempty = max(
        (i for i, ln in enumerate(lines) if ln.strip()), default=-1)
    secs: dict[str, str] = {}
    for key, (content, _ti) in by_title.items():
        secs[key] = content
    for key, value in _fallback(lines).items():
        if key not in secs:
            secs[key] = value
        else:
            content, ti = by_title[key]
            if len(content) < 50 and ti >= last_nonempty - 3:
                # 标题行落在流末尾（olefile 乱序伪影）时内容几乎为空，
                # 用结构兜底结果覆盖
                secs[key] = value
    return secs


# 摘要首行中发明名称的常见前缀（"本发明公开了一种…，涉及…"）
_RE_TITLE_HEAD = re.compile(
    r"^本发明(?:公开了|提供了|提供|涉及)?"
    r"(一种[^，。；;：:]{2,60})")


def strip_invention_title(secs: dict[str, str]) -> dict[str, str]:
    """剥离章节边界上重复的发明名称行。

    发明名称在两侧文档中的章节位置可能不同：PDF 侧说明书正文以发明名称
    开头（CNIPA 规范），docx/.doc 侧可能把它放在权利要求书末尾。同一名称
    于是被报为 description 与 claims 各一处差异。这里以摘要首行为准提取
    发明名称，再剥离开放在章节边界上的同名行。

    识别失败或章节缺失时原样返回（安全降级，不误删）。
    """
    abstract = secs.get("abstract", "").lstrip("\n")
    first = abstract.split("\n", 1)[0].strip()
    m = _RE_TITLE_HEAD.match(first)
    if not m:
        return secs
    title = m.group(1).strip()
    if not title:
        return secs

    def _strip_desc(desc: str) -> str:
        if desc.lstrip("\n").split("\n", 1)[0].strip() == title:
            return "\n".join(desc.split("\n")[1:]).strip("\n")
        return desc

    def _strip_claims(claims: str) -> str:
        lines = [ln for ln in claims.rstrip("\n").split("\n")]
        if lines and lines[-1].strip() == title:
            return "\n".join(lines[:-1]).strip("\n")
        return claims

    out = dict(secs)
    if "description" in out:
        out["description"] = _strip_desc(out["description"])
    if "claims" in out:
        out["claims"] = _strip_claims(out["claims"])
    return out
