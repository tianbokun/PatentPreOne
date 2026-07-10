from __future__ import annotations
import re
from collections import Counter

from .base import FormalityRule
from ..models import PatentApplication, RequestForm


class ClaimNumberingRule(FormalityRule):
    rule_id = "CLAIM-01"
    title = "权项编号明显有误"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "claims")
        claims_text = patent.get("claims")
        if not claims_text:
            return self.passed("未提取到权利要求书")
        numbers = _extract_claim_numbers(claims_text)
        if not numbers:
            return self.passed("未找到权项编号")
        nums = [int(n) for n in numbers]
        issues = []

        if nums[0] != 1:
            issues.append(f"第一项权利要求编号为「{nums[0]}」，应为「1」")
        for i in range(len(nums) - 1):
            expected = nums[i] + 1
            if nums[i + 1] != expected and nums[i + 1] != nums[i]:
                issues.append(f"权利要求{nums[i]}之后为权利要求{nums[i+1]}，预期为{expected}，编号不连续")

        duplicates = [k for k, v in Counter(nums).items() if v > 1]
        if duplicates:
            issues.append(f"存在重复编号：{', '.join(str(d) for d in duplicates)}")

        if issues:
            return self.failed(
                detail="；".join(issues[:5]),
                suggestion="调整权利要求编号，确保从1开始连续编号且无重复",
                location="权利要求书",
                page=_page,
                matched_text=f"权利要求{nums[0]}" if nums else "",
            )
        return self.passed("权利要求编号正确")


class MultipleClaimsInOneRule(FormalityRule):
    rule_id = "CLAIM-02"
    title = "一项权利要求中包含多项权利要求内容"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "claims")
        claims_text = patent.get("claims")
        if not claims_text:
            return self.passed("未提取到权利要求书")
        issues = []
        for m in re.finditer(r'(\d+)[.、．]\s*([^\n]+(?:\n(?!\d+[.、．])[^\n]*)*)', claims_text):
            claim_num = m.group(1)
            claim_body = m.group(2)
            sub_numbers = re.findall(r'(?:^|\s)(\d+)\s*[.、．](?:\s*如权利要求|\s*根据)', claim_body)
            if sub_numbers:
                issues.append(f"权利要求{claim_num}中包含多个子项（引用权利要求{', '.join(sub_numbers)}），疑似多项内容合并为一项")
        first_claim_num = ""
        m = re.search(r'权利要求(\d+)', issues[0]) if issues else None
        if m:
            first_claim_num = f"权利要求{m.group(1)}"
        if issues:
            return self.failed(
                detail="；".join(issues),
                suggestion="将一项权利要求拆分为多项，每项只包含一个技术方案",
                location="权利要求书",
                page=_page,
                matched_text=first_claim_num,
            )
        return self.passed("各权利要求内容独立")


class ClaimForeignTextRule(FormalityRule):
    rule_id = "CLAIM-03"
    title = "权利要求书中包含外文"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "claims")
        claims_text = patent.get("claims")
        if not claims_text:
            return self.passed("未提取到权利要求书")
        foreign_blocks = _find_foreign_text_blocks(claims_text)
        if foreign_blocks:
            return self.failed(
                detail=f"权利要求书中发现外文内容：{', '.join(foreign_blocks[:5])}",
                suggestion="将外文内容替换为中文译文",
                location="权利要求书",
                page=_page,
                matched_text=foreign_blocks[0],
            )
        return self.passed("权利要求书未发现外文")


class ClaimGarbledTextRule(FormalityRule):
    rule_id = "CLAIM-04"
    title = "权利要求书中包含乱码"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "claims")
        claims_text = patent.get("claims")
        if not claims_text:
            return self.passed("未提取到权利要求书")
        garbled = _find_garbled_text(claims_text)
        if garbled:
            return self.failed(
                detail="发现乱码字符：" + "、".join(garbled[:5]),
                suggestion="检查并修正乱码字符，确保文本可正常显示",
                location="权利要求书",
                page=_page,
                matched_text=claims_text[:20] if claims_text else "",
            )
        return self.passed("权利要求书无乱码")


def _extract_claim_numbers(text: str) -> list[str]:
    """Extract claim numbers that appear at line start followed by delimiter."""
    matches = re.findall(r'^(\d+)[.、．]\s', text, re.MULTILINE)
    return matches


def _find_foreign_text_blocks(text: str) -> list[str]:
    blocks = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        cjk_count = sum(1 for c in line if '\u4e00' <= c <= '\u9fff')
        latin_count = sum(1 for c in line if 'a' <= c <= 'z' or 'A' <= c <= 'Z')
        if latin_count > 10 and cjk_count < latin_count and latin_count > 20:
            preview = line[:60].strip()
            if preview:
                blocks.append(preview)
    return blocks[:5]


def _find_garbled_text(text: str) -> list[str]:
    suspicious = []
    for ch in set(text):
        if ord(ch) in (0xFFFD, 0xFEFF, 0xFFFE) or ch in ('\ufffd', '□', '▯', '�'):
            suspicious.append(repr(ch))
        elif '\uD800' <= ch <= '\uDFFF':
            suspicious.append(repr(ch))
        elif ord(ch) > 0x2FA1F and ord(ch) < 0xF0000:
            suspicious.append(f'U+{ord(ch):04X}')
    return suspicious


CLAIMS_RULES = [
    ClaimNumberingRule(),
    MultipleClaimsInOneRule(),
    ClaimForeignTextRule(),
    ClaimGarbledTextRule(),
]
