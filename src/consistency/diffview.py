from __future__ import annotations

import html

from src.consistency.models import ConsistencyReport

_ORDER = ("abstract", "claims", "description")
_LABELS = {"abstract": "摘要", "claims": "权利要求书", "description": "说明书"}

_DEL_STYLE = "background:#fdd;text-decoration:line-through;color:#a33"
_INS_STYLE = "background:#dfd;text-decoration:underline;color:#070"
_MAX_FRAG = 400


def _esc(text: str) -> str:
    return html.escape(text)


def _span(style: str, text: str) -> str:
    lines = _trunc(text).split("\n")
    inner = "<br>".join(_esc(ln) for ln in lines)
    return f'<span style="{style}">{inner}</span>'


def _trunc(text: str) -> str:
    if len(text) > _MAX_FRAG:
        return text[:_MAX_FRAG] + "…"
    return text


def _markup(kind: str, a_text: str, b_text: str) -> str:
    if kind == "insert":
        return _span(_INS_STYLE, b_text)
    if kind == "delete":
        return _span(_DEL_STYLE, a_text)
    return _span(_DEL_STYLE, a_text) + _span(_INS_STYLE, b_text)


def _split_paragraphs(text: str) -> list[tuple[int, str]]:
    """按换行切分，返回 [(起始偏移, 段落文本), ...]。"""
    paras = []
    start = 0
    for line in text.split("\n"):
        paras.append((start, line))
        start += len(line) + 1
    return paras


def _find_para(paras: list[tuple[int, str]], off: int) -> int:
    idx = 0
    for k, (start, _text) in enumerate(paras):
        if start <= off:
            idx = k
        else:
            break
    return idx


def _render_paragraph(para, blocks: list) -> str:
    pstart, ptext = para
    if not blocks:
        return (f'<div style="color:#999;margin:2px 0;">'
                f'{_esc(ptext)}</div>')
    anchor = blocks[0].a_anchor or blocks[0].b_anchor or ""
    parts = []
    pos = 0
    for blk in blocks:
        rel = blk.a_off - pstart
        rel = max(0, min(rel, len(ptext)))
        parts.append(_esc(ptext[pos:rel]))
        parts.append(_markup(blk.kind, blk.a_text, blk.b_text))
        pos = rel + len(blk.a_text)
    if pos < len(ptext):
        parts.append(_esc(ptext[pos:]))
    head = (f'<div style="color:#666;font-style:italic;'
            f'font-size:0.9em;">⚑ {_esc(anchor)}</div>')
    body = f'<div style="margin:2px 0;">{"".join(parts)}</div>'
    return (f'<div style="background:#fbfbfb;border-left:3px solid #e88;'
            f'padding:4px 8px;margin:6px 0;">{head}{body}</div>')


def _render_section(sd, context: int) -> str:
    paras = _split_paragraphs(sd.a_text)
    blocks = sorted(sd.blocks, key=lambda b: (b.a_off, b.kind))

    shown: set[int] = set()
    skip: set[int] = set()
    blocks_by_para: dict[int, list] = {}
    n = len(paras)
    for blk in blocks:
        long = "\n" in blk.a_text or "\n" in blk.b_text
        start_p = _find_para(paras, blk.a_off)
        end_p = _find_para(paras, blk.a_off + max(len(blk.a_text), 1))
        if long:
            for k in range(start_p + 1, min(n, end_p + 1)):
                skip.add(k)
            shown.update(range(max(0, start_p - context),
                               min(n, end_p + context + 1)))
        else:
            shown.update(range(max(0, start_p - context),
                               min(n, start_p + context + 1)))
        blocks_by_para.setdefault(start_p, []).append(blk)
    shown -= skip

    out = []
    i = 0
    while i < n:
        if i in skip:
            i += 1
            continue
        if i in shown:
            out.append(_render_paragraph(paras[i], blocks_by_para.get(i, [])))
            i += 1
        else:
            j = i
            while j < n and j not in shown and j not in skip:
                j += 1
            out.append(
                f'<div style="color:#aaa;font-style:italic;'
                f'text-align:center;margin:4px 0;">… 省略 {j - i} 段 …</div>')
            i = j
    return "\n".join(out)


def render_inline_html(report: ConsistencyReport, context: int = 3) -> str:
    """生成修订模式（单栏行内差异）HTML。

    - 删除：红色删除线（<del> 风格）
    - 插入：绿色下划线（<ins> 风格）
    - 仅显示差异段落及其 ±context 段上下文，其余以省略号折叠
    """
    parts = ["<h3>一致性检查结果（修订模式）</h3>"]
    if report.a_name:
        parts.append(
            f'<p style="color:#888;font-size:0.9em;">'
            f'A：{_esc(report.a_name)}　B：{_esc(report.b_name)}</p>')
    if report.all_same:
        parts.append('<p><b style="color:#1a7f37">✔ 三个章节完全一致</b></p>')
    else:
        parts.append(f'<p>共 <b>{report.total_diffs}</b> 处差异</p>')
    if report.warnings:
        for w in report.warnings:
            parts.append(f'<p style="color:#b25000">⚠ {_esc(w)}</p>')
    if report.total_diffs:
        parts.append(
            f'<p style="color:#666"><span style="{_DEL_STYLE}">删除</span> '
            f'<span style="{_INS_STYLE}">插入</span> '
            f'<span style="color:#999">灰色为上下文，省略号表示折叠段落。</span></p>')
        for name in _ORDER:
            sd = report.sections.get(name)
            if not sd:
                continue
            parts.append(f'<h4>【{_LABELS[name]}】</h4>')
            if sd.is_same:
                parts.append('<p style="color:#1a7f37">✔ 完全一致</p>')
                continue
            parts.append(_render_section(sd, context))
    parts.append('<p style="color:#999">·</p>')
    return "\n".join(parts)
