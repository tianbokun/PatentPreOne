from __future__ import annotations
import re

from .base import FormalityRule
from ..models import PatentApplication, RequestForm
from ..pdf_extractor import extract_figure_refs, extract_table_refs, parse_drawing_labels


class NonTechnicalLanguageRule(FormalityRule):
    rule_id = "MISC-01"
    title = "申请文件中含有非技术用语"
    severity = "error"

    SENSITIVE_WORDS = [
        "粉丝", "网红", "爆款", "畅销",
        "武汉新冠", "济南新冠",
    ]

    GEOGRAPHICAL_TERMS = {
        "广西省": "广西壮族自治区",
        "宁夏省": "宁夏回族自治区",
        "新疆省": "新疆维吾尔自治区",
        "西藏省": "西藏自治区",
        "内蒙古省": "内蒙古自治区",
    }

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description") or ""
        claims = patent.get("claims") or ""
        combined = desc + "\n" + claims
        issues = []
        matched = ""

        for word in self.SENSITIVE_WORDS:
            count = len(re.findall(re.escape(word), combined))
            if count > 0:
                issues.append(f"出现非技术用语「{word}」{count}次")
                if not matched:
                    matched = word

        for wrong, correct in self.GEOGRAPHICAL_TERMS.items():
            if wrong in combined:
                issues.append(f"出现不规范地理名称「{wrong}」，应为「{correct}」")
                if not matched:
                    matched = wrong

        if issues:
            return self.failed(
                detail="；".join(issues[:8]),
                suggestion="删除非技术性描述，使用客观、中性的技术语言；更正地理名称",
                location="说明书 / 权利要求书",
                page=_page,
                matched_text=matched,
            )
        return self.passed("未发现非技术用语")


class ForeignTextInApplicationRule(FormalityRule):
    rule_id = "MISC-02"
    title = "申请文件中包含外文"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        combined = ""
        for sec_id in ("description", "claims", "abstract"):
            text = patent.get(sec_id)
            if text:
                combined += text + "\n"
        if not combined:
            return self.passed("未提取到内容")
        foreign_blocks = []
        for line in combined.split("\n"):
            line = line.strip()
            if not line:
                continue
            cjk = sum(1 for c in line if '\u4e00' <= c <= '\u9fff')
            latin = sum(1 for c in line if 'a' <= c <= 'z' or 'A' <= c <= 'Z')
            if latin > 5 and cjk < latin and len(line) > 20:
                foreign_blocks.append(line[:80])
        if foreign_blocks:
            return self.failed(
                detail="发现以下外文内容：\n" + "\n".join(foreign_blocks[:5]),
                suggestion="将外文内容替换为中文译文",
                location="说明书 / 权利要求书",
                page=_page,
                matched_text=foreign_blocks[0],
            )
        return self.passed("未发现大段外文")


class GarbledTextRule(FormalityRule):
    rule_id = "MISC-03"
    title = "申请文件中包含乱码"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        combined = ""
        for sec_id in ("description", "claims", "abstract"):
            text = patent.get(sec_id)
            if text:
                combined += text + "\n"
        if not combined:
            return self.passed("未提取到内容")
        issues = []
        replacement = ['\ufffd', '□', '▯', '�']
        for ch in replacement:
            count = combined.count(ch)
            if count > 0:
                issues.append(f"发现{count}个替换字符「{repr(ch)}」")

        suspicious_chars = set()
        for c in combined:
            cp = ord(c)
            if cp in (0xFFFD, 0xFEFF, 0xFFFE):
                suspicious_chars.add(f'U+{cp:04X}')
            elif 0xD800 <= cp <= 0xDFFF:
                suspicious_chars.add(f'U+{cp:04X}')
            elif 0xFFF0 <= cp <= 0xFFFF:
                suspicious_chars.add(f'U+{cp:04X}')

        if suspicious_chars:
            issues.append(f"发现异常Unicode字符：{' '.join(suspicious_chars)}")

        illegal_seq = re.findall(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', combined)
        if illegal_seq:
            issues.append(f"发现{len(illegal_seq)}个控制字符")

        first_garbled = ""
        for c in combined:
            if c in ('\ufffd', '□', '▯', '�'):
                first_garbled = c
                break
        if issues:
            return self.failed(
                detail="；".join(issues),
                suggestion="检查并修复乱码，删除或替换异常字符",
                location="说明书 / 权利要求书",
                page=_page,
                matched_text=first_garbled,
            )
        return self.passed("文档编码正常")


class ViolatesArticle5Rule(FormalityRule):
    rule_id = "MISC-04"
    title = "违反专利法第五条（涉及违法/妨害公共秩序内容）"
    severity = "error"

    ILLEGAL_PATTERNS = [
        "赌博", "吸毒", "制毒", "传销",
        "伪造货币", "假币",
        "窃听", "偷拍",
        "器官买卖",
    ]

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        combined = ""
        for sec_id in ("description", "claims", "abstract"):
            text = patent.get(sec_id)
            if text:
                combined += text + "\n"
        if not combined:
            return self.passed("未提取到内容")
        found = []
        for pattern in self.ILLEGAL_PATTERNS:
            if pattern in combined:
                found.append(pattern)
        if found:
            return self.failed(
                detail=f"申请文件涉及可能违法内容：{', '.join(found)}",
                suggestion="删除或修改相关描述，确保不违反专利法第五条",
                location="说明书",
                page=_page,
                matched_text=found[0],
            )
        return self.passed("未发现明显违法内容")


class AbstractDrawingNotFromDrawingsRule(FormalityRule):
    rule_id = "DRAW-06"
    title = "摘要附图不是说明书附图中的一幅"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        fig_ref = request.abstract_drawing_fig
        if not fig_ref:
            return self.passed("未指定摘要附图，跳过检查")
        fig_clean = re.sub(r'\s+', '', fig_ref)
        exists = any(fig_clean in img.label for img in patent.images)
        if not exists:
            existing = [img.label for img in patent.images if img.label]
            return self.failed(
                detail=f"请求书中指定摘要附图为「{fig_ref}」，但说明书附图中不存在该图（现有附图：{', '.join(existing[:10])}）",
                suggestion="修改摘要附图指定，选择说明书附图中存在的图号",
                location="发明专利请求书 - 摘要附图指定栏",
                page=_page,
                matched_text=fig_ref,
            )
        return self.passed("摘要附图是说明书附图中的一幅")


class AbstractDrawingIsPriorArtRule(FormalityRule):
    rule_id = "DRAW-07"
    title = "摘要附图是现有技术"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description") or ""
        if re.search(r'(摘要)?附图[是为表示].*?(现有技术|背景技术)', desc):
            return self.failed(
                detail="摘要附图可能是现有技术图",
                suggestion="摘要附图应选自说明书附图，选用代表本发明的图，而非背景技术图",
                location="摘要附图",
                page=_page,
            )
        return self.passed("未发现摘要附图是现有技术")


class FormulaOrTableDisplayIssueRule(FormalityRule):
    rule_id = "MISC-05"
    title = "申请文件中公式、表格、附图等显示不完整或重叠"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        combined = ""
        for sec_id in ("description", "claims"):
            text = patent.get(sec_id)
            if text:
                combined += text + "\n"
        issues = []
        for img in patent.images:
            if img.width < 100 or img.height < 100:
                issues.append(f"{img.label}尺寸过小（{img.width}x{img.height}），可能显示不完整")
        has_formula_ref = bool(re.search(r'公式|算式|方程式', combined))
        if has_formula_ref:
            if _has_missing_formula_indicators(combined):
                issues.append("文中提及公式但可能存在公式显示不完整")
        if issues:
            return self.failed(
                detail="；".join(issues[:5]),
                suggestion="检查公式、表格、附图的显示完整性，调整格式确保清晰可读",
                location="说明书 / 权利要求书",
                page=_page,
            )
        return self.passed("未发现明显显示问题")


class IdeologicalMapIssueRule(FormalityRule):
    rule_id = "MISC-06"
    title = "地图绘制不规范"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        return self.passed("地图检测需要专业图像分析，当前版本跳过（请人工检查）")


class IdeologicalExpressionIssueRule(FormalityRule):
    rule_id = "MISC-07"
    title = "表述不规范（意识形态相关）"
    severity = "error"

    SENSITIVE_EXPRESSIONS = [
        "中国大陆", "台湾",
        "港独", "台独", "藏独", "疆独",
        "一中一台", "两个中国",
    ]

    WRONG_TERRITORIAL = {
        "藏南": "藏南地区（中国领土）",
        "阿克赛钦": "阿克赛钦地区（中国领土）",
        "钓鱼岛": "钓鱼岛（中国领土）",
        "南海": "南海（中国海域）",
    }

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        combined = ""
        for sec_id in ("description", "claims", "abstract"):
            text = patent.get(sec_id)
            if text:
                combined += text + "\n"
        if not combined:
            return self.passed("未提取到内容")
        issues = []
        matched = ""
        for expr in self.SENSITIVE_EXPRESSIONS:
            if expr in combined:
                issues.append(f"出现不当表述「{expr}」")
                if not matched:
                    matched = expr
        if issues:
            return self.failed(
                detail="；".join(issues),
                suggestion="修正相关表述，确保符合国家法律法规",
                location="说明书",
                page=_page,
                matched_text=matched,
            )
        return self.passed("未发现明显意识形态表述问题")


def _has_missing_formula_indicators(text: str) -> bool:
    patterns = [
        r'公式\s*\d+\s*[：:]\s*$',
        r'如下[：:]\s*$',
        r'见图[示表]',
    ]
    return any(re.search(p, text) for p in patterns)


MISC_RULES = [
    NonTechnicalLanguageRule(),
    ForeignTextInApplicationRule(),
    GarbledTextRule(),
    ViolatesArticle5Rule(),
    FormulaOrTableDisplayIssueRule(),
    AbstractDrawingNotFromDrawingsRule(),
    AbstractDrawingIsPriorArtRule(),
    IdeologicalMapIssueRule(),
    IdeologicalExpressionIssueRule(),
]
