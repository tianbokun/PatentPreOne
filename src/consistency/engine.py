from __future__ import annotations

import os
import re
from difflib import SequenceMatcher

from src.consistency.models import ConsistencyReport, DiffBlock, SectionDiff
from src.consistency.extractor import extract_sections, strip_invention_title
from src.consistency.normalize import normalize
from src.parser.base_parser import BaseParser

_SECTION_ORDER = ("abstract", "claims", "description")
_SECTION_LABELS = {"abstract": "摘要", "claims": "权利要求书", "description": "说明书"}

_RE_PARA_NUM = re.compile(r"\[\d{4}\]")
_RE_CLAIM_NUM = re.compile(r"^\s*(\d+)\s*[.、．]", re.M)
_RE_DESC_HEAD = re.compile(r"^(技术领域|背景技术|发明内容|附图说明|具体实施方式)")


def _nearest_anchor(text: str, off: int, section: str) -> str:
    if section == "abstract":
        return "摘要"
    prefix = text[:off]
    if section == "claims":
        cands = list(_RE_CLAIM_NUM.finditer(prefix))
        if cands:
            return "权利要求" + cands[-1].group(1)
        return "权利要求书"
    cands = list(_RE_PARA_NUM.finditer(prefix))
    if cands:
        return cands[-1].group(0)
    heads = list(_RE_DESC_HEAD.finditer(prefix, re.M))
    if heads:
        return heads[-1].group(0)
    return "说明书"


def _diff_section(name, a_text, b_text, normalize_punct, strip_para_nums):
    sd = SectionDiff(section=name, a_text=a_text, b_text=b_text)
    norm_a, map_a = normalize(a_text, normalize_punct, strip_para_nums)
    norm_b, map_b = normalize(b_text, normalize_punct, strip_para_nums)
    matcher = SequenceMatcher(None, norm_a, norm_b, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        a_off = map_a[i1] if i1 < len(map_a) else len(a_text)
        b_off = map_b[j1] if j1 < len(map_b) else len(b_text)
        a_frag = a_text[a_off:map_a[i2 - 1] + 1] if i1 < i2 else ""
        b_frag = b_text[b_off:map_b[j2 - 1] + 1] if j1 < j2 else ""
        sd.blocks.append(DiffBlock(
            section=name,
            kind=tag,
            a_anchor=_nearest_anchor(a_text, a_off, name),
            b_anchor=_nearest_anchor(b_text, b_off, name),
            a_text=a_frag,
            b_text=b_frag,
            a_off=a_off,
            b_off=b_off,
        ))
    return sd


def run_consistency_check(path_a: str, path_b: str = None,
                          b_section_texts: dict[str, str] | None = None,
                          normalize_punct: bool = True,
                          strip_para_nums: bool = True) -> ConsistencyReport:
    """比对两个专利文档的 摘要/权利要求书/说明书 三章节。

    b_section_texts: 可选，直接传入 B 侧各章节文本（跳过文件解析）。
        格式 {"abstract": "...", "claims": "...", "description": "..."}
    """
    ext_a = os.path.splitext(path_a)[1].lower()
    text_a = BaseParser.extract_text(path_a, ext_a)
    sec_a = strip_invention_title(extract_sections(text_a))

    if b_section_texts:
        sec_b = {k: v for k, v in b_section_texts.items() if v}
        b_name = "(粘贴文本)"
    else:
        ext_b = os.path.splitext(path_b)[1].lower()
        text_b = BaseParser.extract_text(path_b, ext_b)
        sec_b = strip_invention_title(extract_sections(text_b))
        b_name = os.path.basename(path_b)

    report = ConsistencyReport(
        a_name=os.path.basename(path_a),
        b_name=b_name,
    )
    for name in _SECTION_ORDER:
        a_txt = sec_a.get(name, "")
        b_txt = sec_b.get(name, "")
        if not a_txt and not b_txt:
            report.warnings.append(f"两个文件均未识别到「{_SECTION_LABELS[name]}」章节")
            continue
        if not a_txt:
            label = _SECTION_LABELS[name]
            report.warnings.append(f"A 侧（{report.a_name}）缺少「{label}」章节")
            continue
        if not b_txt:
            label = _SECTION_LABELS[name]
            report.warnings.append(f"B 侧（{report.b_name}）缺少「{label}」章节")
            continue
        report.sections[name] = _diff_section(
            name, a_txt, b_txt, normalize_punct, strip_para_nums)

    if not report.sections:
        report.warnings.append("未识别到任何可比的章节标题（摘要/权利要求书/说明书）")
    return report
