import re
from typing import Optional

from src.agents.claim_parser import ParsedClaims, Claim
from src.parser.patent_parser import PatentDocument


def _extract_technical_field(patent: PatentDocument) -> str:
    """从专利说明书或摘要中正则提取技术领域。"""
    text = patent.description or patent.abstract or ""
    patterns = [
        r'(?:本发明|本实用新型|本(\w+)?发明|本技术)?(?:涉及|属于)(.+?)(?:尤其|具体|具体涉及|具体地|其特征在于|，|；|\.)',
        r'技术领域[：:]\s*(.+?)(?:[。；\n]|$)',
        r'技术领域\s*(.+?)(?:\n{2,}|$)',
    ]
    for pat in patterns:
        m = re.search(pat, text[:2000])
        if m:
            result = m.group(1) if m.lastindex == 1 else m.group(0)
            result = re.sub(r'^(?:本发明|实用新型|本(\w+)?发明|本技术)?(?:涉及|属于)\s*', '', result, flags=re.DOTALL)
            result = result.strip().rstrip('，；。,;')
            if result and len(result) < 200:
                return result
    if patent.title:
        return patent.title
    return ""


def split_claims(patent: PatentDocument) -> ParsedClaims:
    """纯规则解析权利要求，不调用 LLM，1ms 级完成。

    返回值中的独立/从属判断基于文本前缀：包含"如权利要求"或"根据权利要求"者为从属。
    """
    raw = patent.claims or ""

    # 归一化换行
    raw = raw.replace('\r\n', '\n').replace('\r', '\n')

    # 按编号拆分
    parts = re.split(r'^\d+[、.．]\s*', raw, flags=re.MULTILINE)
    parts = [p.strip() for p in parts if p.strip()]

    if not parts:
        return ParsedClaims(
            technical_field=_extract_technical_field(patent),
            _error="权利要求文本为空或无法按编号拆分",
        )

    claims = []
    for i, text in enumerate(parts):
        number = i + 1
        # 去掉末尾的章节标题残留（如"权利要求书"、"说明书"等）
        text = re.sub(r'\s*(?:权利要求书|说明书|附图说明|具体实施方式|摘要)\s*$', '', text)
        is_dep = bool(re.search(r'^如权利要求|^根据权利要求', text))
        claim_type = "dependent" if is_dep else "independent"
        claims.append(Claim(number=number, text=text, type=claim_type))

    independent = [c.text for c in claims if c.type == "independent"]
    dependent = [c.text for c in claims if c.type == "dependent"]

    result = ParsedClaims(
        technical_field=_extract_technical_field(patent),
        independent_claims=independent,
        dependent_claims=dependent,
        claims=claims,
    )

    if not result.claims and not result.independent_claims and not result.technical_field:
        result._error = "解析结果为空，无法提取任何权利要求"
    return result
