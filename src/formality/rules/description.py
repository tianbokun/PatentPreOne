from __future__ import annotations
import re

from .base import FormalityRule
from ..models import PatentApplication, RequestForm
from ..pdf_extractor import extract_figure_refs, extract_table_refs


class TitleConsistencyRule(FormalityRule):
    rule_id = "DESC-01"
    title = "发明名称与请求书中不一致"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        req_title = request.invention_title
        if not req_title:
            return self.passed("请求书中未提取到发明名称，跳过检查")
        issues = []
        for sec_id in ("description", "claims", "abstract"):
            text = patent.get(sec_id)
            if text:
                title_in_doc = _extract_first_title(text)
                if title_in_doc and title_in_doc != req_title:
                    diff = _diff_text(title_in_doc, req_title)
                    issues.append(f"「{_section_label(sec_id)}」中发明名称为「{title_in_doc}」，与请求书中「{req_title}」不一致（差异：{diff}）")
        if issues:
            return self.failed(
                detail="\n".join(issues),
                suggestion="将各文档中的发明名称修改为与请求书一致",
                location="说明书 / 权利要求书 / 摘要",
                page=_page,
                matched_text=req_title,
            )
        return self.passed("各文档发明名称与请求书一致")


class MissingDrawingDescriptionRule(FormalityRule):
    rule_id = "DESC-02"
    title = "缺少附图说明"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description")
        if not desc:
            return self.passed("未提取到说明书")
        has_fig_ref = bool(re.search(r'图\s*\d+', desc))
        has_drawing_section = bool(re.search(r'【?附图说明】?|附图说明|【?图面说明】?', desc))
        if has_fig_ref and not has_drawing_section:
            return self.failed(
                detail="说明书中提及了附图但缺少【附图说明】章节",
                suggestion="补充【附图说明】章节，简要说明各附图的内容",
                location="说明书",
                page=_page,
            )
        return self.passed("附图说明完整")


class MissingFigureFromRefRule(FormalityRule):
    rule_id = "DESC-03"
    title = "提及附图但缺少附图"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description")
        if not desc:
            return self.passed("未提取到说明书")
        text_refs = extract_figure_refs(desc)
        if not text_refs:
            return self.passed("说明书中未提及附图")

        drawing_labels: set[str] = set()
        for img in patent.images:
            label = img.label.strip()
            if label:
                drawing_labels.add(label)
        drawings_text = patent.get("drawings") or ""
        if drawings_text:
            drawing_labels.update(extract_figure_refs(drawings_text))

        first_ref = sorted(text_refs, key=_fig_sort_key)[0] if text_refs else ""
        if not drawing_labels:
            return self.failed(
                detail=f"说明书中提及了以下附图：{', '.join(sorted(text_refs, key=_fig_sort_key))}，但说明书附图中没有任何图片或图号标签",
                suggestion="补充缺少的附图，或删除说明书中对缺失附图的引用",
                location="说明书 / 说明书附图",
                page=_page,
                matched_text=first_ref,
            )

        missing = set()
        for ref in sorted(text_refs, key=_fig_sort_key):
            found = any(_fig_match(ref, dl) for dl in drawing_labels)
            if not found:
                missing.add(ref)

        if missing:
            valid_refs = sorted(missing, key=_fig_sort_key)
            return self.failed(
                detail=f"说明书中提及了以下附图，但附图中未找到：{', '.join(valid_refs)}",
                suggestion="补充缺少的附图，或修改说明书中对附图的引用",
                location="说明书 / 说明书附图",
                page=_page,
                matched_text=valid_refs[0],
            )
        return self.passed("说明书中提及的附图均在附图中存在")


class MissingTableRefRule(FormalityRule):
    rule_id = "DESC-04"
    title = "提及表格但缺少表格"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description")
        if not desc:
            return self.passed("未提取到说明书")
        table_refs = extract_table_refs(desc)
        if not table_refs:
            return self.passed("说明书中未提及表格")
        has_table_text = bool(re.search(r'表\s*\d+', desc))
        first_table_ref = sorted(table_refs, key=_fig_sort_key)[0] if table_refs else ""
        if has_table_text:
            return self.failed(
                detail=f"说明书中提及了以下表格：{', '.join(sorted(table_refs, key=_fig_sort_key))}，但未能确认存在对应表格（说明书附图中未见表格图片）",
                suggestion="检查说明书中是否确实包含对应表格，如无则应修改描述",
                location="说明书",
                page=_page,
                matched_text=first_table_ref,
            )
        return self.passed("无异常")


class DuplicateContentHeadingRule(FormalityRule):
    rule_id = "DESC-05"
    title = "小标题【发明内容】重复"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description")
        if not desc:
            return self.passed("未提取到说明书")
        matches = re.findall(r'【?发明内容】?', desc)
        if len(matches) > 1:
            return self.failed(
                detail=f"说明书中出现{len(matches)}次「发明内容」标题",
                suggestion="删除重复的【发明内容】标题",
                location="说明书",
                page=_page,
                matched_text="发明内容",
            )
        return self.passed("发明内容标题无重复")


class ContainsSeeAttachmentRule(FormalityRule):
    rule_id = "DESC-06"
    title = '包含"见附件"等不规范用语'
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description") or ""
        claims = patent.get("claims") or ""
        combined = desc + "\n" + claims
        pattern = re.compile(r'见附件|见附图|see\s+attachment|如图\s*所[示不]|如下表\s*所[示不]', re.IGNORECASE)
        matches = pattern.findall(combined)
        if matches:
            return self.failed(
                detail=f"申请文件中出现不规范引用用语：{', '.join(matches[:5])}",
                suggestion='将"见附件""见附图"等修改为具体的附图/表格编号引用',
                location="说明书 / 权利要求书",
                page=_page,
                matched_text=matches[0],
            )
        return self.passed("未发现不规范用语")


class MissingPeriodEndRule(FormalityRule):
    rule_id = "DESC-07"
    title = "说明书结尾缺少句号"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description")
        if not desc:
            return self.passed("未提取到说明书")
        text_clean = desc.rstrip()
        if text_clean and not text_clean.endswith("。"):
            return self.failed(
                detail="说明书正文结尾缺少句号",
                suggestion="在说明书末尾补充句号",
                location="说明书结尾",
                page=_page,
            )
        return self.passed("说明书结尾有句号")


class ContainsIllustrationImageRule(FormalityRule):
    rule_id = "DESC-08"
    title = "说明书中含有插图"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        desc_sec = patent.sections.get("description")
        if not desc_sec:
            return self.passed("未提取到说明书")
        desc_page_range = desc_sec.page_range
        has_embedded_image = False
        for img in patent.images:
            if img.width < 100 or img.height < 100:
                continue
            if desc_page_range[0] <= img.page <= desc_page_range[1]:
                has_embedded_image = True
                break
        if has_embedded_image:
            return self.failed(
                detail="说明书中含有嵌入式插图（图片不应出现在说明书文字部分）",
                suggestion="将说明书中的插图移至【说明书附图】部分",
                location="说明书",
                page=desc_page_range[0],
            )
        return self.passed("说明书中未发现嵌入式插图")


class DrawingDescriptionMismatchRule(FormalityRule):
    rule_id = "DESC-09"
    title = "附图说明与附图明显不对应"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description")
        if not desc:
            return self.passed("未提取到说明书")
        drawing_section = _extract_section(desc, "附图说明", "具体实施方式")
        if not drawing_section:
            return self.passed("未找到附图说明章节")
        described_refs = extract_figure_refs(drawing_section)
        has_dup_description = _find_duplicate_descriptions(drawing_section)
        issues = []
        if has_dup_description:
            issues.append(f"附图说明中对图{has_dup_description}的描述重复出现")
        if issues:
            return self.failed(
                detail="；".join(issues),
                suggestion="修正附图说明，确保与附图一一对应",
                location="说明书 - 附图说明",
                page=_page,
                matched_text=f"图{has_dup_description}" if has_dup_description else "",
            )
        return self.passed("附图说明正常")


class HasTypoRule(FormalityRule):
    rule_id = "DESC-10"
    title = "含有错别字"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        desc = patent.get("description") or ""
        claims = patent.get("claims") or ""
        abstract = patent.get("abstract") or ""
        combined = desc + "\n" + claims + "\n" + abstract
        issues = []
        matched = ""

        suspicious = re.findall(r'[^\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\u0020-\u007e\u2010-\u206f\u00a0-\u00ff\d\[\]\s]', combined)
        if suspicious:
            unique_suspicious = set(suspicious)
            if unique_suspicious:
                issues.append(f"发现可疑字符：{' '.join(unique_suspicious)}")
                if not matched:
                    matched = next(iter(unique_suspicious))

        if issues:
            return self.failed(
                detail="；".join(issues),
                suggestion="核对并修正可疑字符",
                location="说明书 / 权利要求书",
                page=_page,
                matched_text=matched,
            )
        return self.passed("未发现明显异常字符")


def _extract_first_title(text: str) -> str:
    lines = text.strip().split("\n")
    for line in lines:
        line = line.strip()
        if not line or len(line) < 4:
            continue
        if line.startswith(("【", "[", "（", "(", "权", "说", "摘", "图", "1", "2", "3", "4", "5", "6", "7", "8", "9")):
            continue
        if re.match(r'^\d+[.、．]', line):
            continue
        if '技术领域' in line or '背景技术' in line or '发明内容' in line or '附图说明' in line or '具体实施方式' in line:
            continue
        return line
    return ""


def _section_label(sec_id: str) -> str:
    return {"description": "说明书", "claims": "权利要求书", "abstract": "摘要"}.get(sec_id, sec_id)


def _diff_text(a: str, b: str) -> str:
    a_clean = re.sub(r'\s+', '', a)
    b_clean = re.sub(r'\s+', '', b)
    if a_clean == b_clean:
        return "仅空格/格式差异"
    for i, (ca, cb) in enumerate(zip(a_clean, b_clean)):
        if ca != cb:
            return f"第{i+1}字不同：「{ca}」vs「{cb}」"
    return f"长度不同：{len(a_clean)} vs {len(b_clean)}"


def _fig_sort_key(fig: str) -> tuple:
    nums = re.findall(r'\d+', fig)
    return (int(nums[0]) if nums else 0, fig)


def _fig_match(ref: str, label: str) -> bool:
    r_clean = re.sub(r'\s', '', ref).lower()
    l_clean = re.sub(r'\s', '', label).lower()
    if r_clean == l_clean:
        return True
    r_num = re.sub(r'\D', '', r_clean)
    l_num = re.sub(r'\D', '', l_clean)
    if r_num and r_num == l_num:
        return True
    return False


def _extract_section(text: str, start: str, end: str) -> str:
    idx = text.find(start)
    if idx < 0:
        return ""
    end_idx = text.find(end, idx + len(start))
    if end_idx < 0:
        return text[idx:]
    return text[idx:end_idx]


def _find_duplicate_descriptions(text: str) -> str:
    refs = re.findall(r'图\s*(\d+)', text)
    from collections import Counter
    dupes = [k for k, v in Counter(refs).items() if v > 1]
    return dupes[0] if dupes else ""


class SubjectMatterInTitleRule(FormalityRule):
    rule_id = "DESC-11"
    title = "发明名称未包含权利要求书保护的客体"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "description")
        claims = patent.get("claims")
        if not claims:
            return self.passed("未提取到权利要求书")

        req_title = request.invention_title
        if not req_title:
            req_title = _extract_first_title(patent.get("description") or "")
        if not req_title:
            return self.passed("未提取到发明名称，跳过检查")

        subjects = set()
        claim_nums = []
        for m in re.finditer(r'(\d+)[.、．]\s*(一种[^\n，。；]{2,50})', claims):
            num = int(m.group(1))
            subject = m.group(2).strip()
            subjects.add(subject)
            claim_nums.append((num, subject))

        INVENTIVE_SUBJECT_TYPES = {
            "方法", "系统", "装置", "设备", "介质", "产品", "程序",
            "模块", "电路", "芯片", "组合物", "化合物", "传感器",
            "模型", "结构", "组件", "终端", "服务器", "网络",
        }

        uncovered = []
        for num, subject in sorted(claim_nums):
            tail_word = ""
            for candidate in sorted(INVENTIVE_SUBJECT_TYPES, key=len, reverse=True):
                if subject.endswith(candidate):
                    tail_word = candidate
                    break
            if not tail_word:
                continue
            if tail_word not in req_title:
                uncovered.append((num, subject, tail_word))

        if uncovered:
            details = []
            for num, subject, tail in uncovered:
                details.append(
                    f"权利要求{num}保护「{subject}」，"
                    f"但发明名称「{req_title}」未包含该客体类别「{tail}」"
                )
            first_subject = uncovered[0][1]
            return self.failed(
                detail="；".join(details),
                suggestion="在发明名称中补充权利要求所保护客体的类别名称",
                location="说明书首页 - 发明名称",
                page=_page,
                matched_text=first_subject,
            )
        return self.passed("发明名称已覆盖权利要求保护的全部客体类别")


DESCRIPTION_RULES = [
    TitleConsistencyRule(),
    MissingDrawingDescriptionRule(),
    MissingFigureFromRefRule(),
    MissingTableRefRule(),
    DuplicateContentHeadingRule(),
    ContainsSeeAttachmentRule(),
    MissingPeriodEndRule(),
    ContainsIllustrationImageRule(),
    DrawingDescriptionMismatchRule(),
    HasTypoRule(),
    SubjectMatterInTitleRule(),
]
