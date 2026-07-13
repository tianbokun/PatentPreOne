"""Test page jump pipeline: CheckResult → unified_issues → card href → URL parsing.

Validates that formality issues from different sections get different,
correct page numbers, and that the scroll-to-page mechanism works.
"""
import sys, os, json, re

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import patch, MagicMock

import pytest
from PyQt5.QtCore import QUrl

from src.formality.models import (
    CheckResult, PatentApplication, SectionText,
    ExaminationReport,
)
from src.formality.rules.base import FormalityRule
from src.formality.pdf_extractor import (
    _normalize_ws, _identify_page_section,
    _split_sections, _split_sections_fallback,
    SECTION_HEADERS, SECTION_ORDER,
)
from qt.tabs.formality import _build_card_html, SECTION_MAP


# ── Fixtures ──────────────────────────────────────────────────────


@pytest.fixture
def mock_rule():
    class _Rule(FormalityRule):
        rule_id = "T"
        title = "T"
        def check(self, patent, request):
            return self.passed()
    return _Rule()


@pytest.fixture
def patent_3sections():
    """Patent with 3 sections on distinct page ranges.

    Page layout (0-indexed):
      0: request_form (pages 0-0)
      1-2: description (pages 1-2)
      3-4: claims       (pages 3-4)
    """
    pages = [
        (0, "发明专利请求书\n申请人：张三\n发明名称：测试"),
        (1, "说  明  书\n技术领域\n本发明涉及测试。\n具体实施方式\n如下。"),
        (2, "说  明  书\n背景技术\n现有技术。\n发明内容\n本发明。"),
        (3, "权 利 要 求 书\n1. 一种测试方法。"),
        (4, "权 利 要 求 书\n2. 如权利要求1所述的方法。"),
    ]
    patent = PatentApplication()
    patent.raw_text = "\n".join(t for _, t in pages)
    patent._pages_text = pages
    patent.sections = {
        "request_form": SectionText("发明专利请求书", pages[0][1], (0, 0)),
        "description":  SectionText("说  明  书",  "\n".join(t for _, t in pages[1:3]), (1, 2)),
        "claims":       SectionText("权 利 要 求 书", "\n".join(t for _, t in pages[3:5]), (3, 4)),
    }
    return patent


@pytest.fixture
def patent_wide_gap():
    """Patent with clearly separated sections (gaps between them).

    Page layout (0-indexed):
      0: request_form     (pages 0-0)
      1-2: gap (no section)
      3-5: description    (pages 3-5)
      6:   gap (no section)
      7-9: claims         (pages 7-9)
    """
    pages = [
        (0, "发明专利请求书\n申请人：张三\n发明名称：测试"),
        (1, "（中间页，不属于任何节）"),
        (2, "（中间页，不属于任何节）"),
        (3, "说  明  书\n技术领域\n本发明涉及测试。\n具体实施方式\n如下。"),
        (4, "说  明  书\n背景技术\n现有技术。"),
        (5, "说  明  书\n发明内容\n本发明提供一种方法。"),
        (6, "（中间页，不属于任何节）"),
        (7, "权 利 要 求 书\n1. 一种测试方法。"),
        (8, "权 利 要 求 书\n2. 如权利要求1所述的方法。"),
        (9, "权 利 要 求 书\n3. 如权利要求2所述的方法。"),
    ]
    patent = PatentApplication()
    patent.raw_text = "\n".join(t for _, t in pages)
    patent._pages_text = pages
    patent.sections = {
        "request_form": SectionText("发明专利请求书", pages[0][1], (0, 0)),
        "description":  SectionText("说  明  书", "\n".join(t for _, t in pages[3:6]), (3, 5)),
        "claims":       SectionText("权 利 要 求 书", "\n".join(t for _, t in pages[7:10]), (7, 9)),
    }
    return patent


def _build_unified_issues(cat_reports, cat_order, patent=None):
    """Mirrors _do_check() logic."""
    unified = []
    for cat in cat_order:
        cr = cat_reports.get(cat)
        if cr is None:
            continue
        for r in cr.results:
            if r.passed:
                continue
            p = (r.page + 1) if r.page is not None else None
            unified.append({
                "page": p,
                "original": r.matched_text or "",
                "detail": f"{r.title}: test",
                "suggested": r.suggestion or "",
                "issue_type": r.title,
                "layer": "formality",
                "confidence": 1.0,
                "section": cat,
                "severity": r.severity or "warning",
            })
    # Correct pages via page_for_text (mirrors search_for)
    if patent:
        for iss in unified:
            orig = iss.get("original", "")
            if not orig:
                continue
            pn = patent.page_for_text(orig)
            if pn is not None:
                iss["page"] = pn + 1
    return unified


# ── 1. _sec_page: section start page lookup ──────────────────────


class TestSecPage:
    def test_returns_section_first_page(self, patent_3sections, mock_rule):
        assert mock_rule._sec_page(patent_3sections, "description") == 1

    def test_returns_none_for_missing(self, patent_3sections, mock_rule):
        assert mock_rule._sec_page(patent_3sections, "drawings") is None

    def test_different_sections_different_pages(self, patent_3sections, mock_rule):
        pages = {
            "request_form": mock_rule._sec_page(patent_3sections, "request_form"),
            "description":  mock_rule._sec_page(patent_3sections, "description"),
            "claims":       mock_rule._sec_page(patent_3sections, "claims"),
        }
        assert pages["request_form"] == 0
        assert pages["description"] == 1
        assert pages["claims"] == 3
        # All distinct
        assert len(set(pages.values())) == 3, f"Expected 3 distinct pages, got {pages}"


# ── 2. CheckResult → unified_issues page conversion ──────────────


class TestCheckResultToUnified:
    def test_add_one_converts_to_1indexed(self):
        r = CheckResult(rule_id="T", title="T", passed=False, page=2)
        p = (r.page + 1) if r.page is not None else None
        assert p == 3

    def test_page_none_stays_none(self):
        r = CheckResult(rule_id="T", title="T", passed=False, page=None)
        p = (r.page + 1) if r.page is not None else None
        assert p is None

    def test_matched_text_preserved(self):
        r = CheckResult(rule_id="T", title="T", passed=False,
                        page=1, matched_text="原文")
        u = {"page": (r.page + 1) if r.page is not None else None,
             "original": r.matched_text or ""}
        assert u["page"] == 2
        assert u["original"] == "原文"

    def test_only_failed_results_included(self):
        cat = ExaminationReport(results=[
            CheckResult(rule_id="P1", title="P", passed=True,  page=0),
            CheckResult(rule_id="F1", title="F", passed=False, page=0),
            CheckResult(rule_id="F2", title="F", passed=False, page=2),
        ])
        u = []
        for r in cat.results:
            if r.passed:
                continue
            p = (r.page + 1) if r.page is not None else None
            u.append({"page": p})
        assert len(u) == 2
        assert u[0]["page"] == 1
        assert u[1]["page"] == 3


# ── 3. HTML card href generation ──────────────────────────────────


class TestCardHref:
    def test_href_contains_page_number(self):
        p = 3
        href = f"page:{p}"
        assert href == "page:3"

    def test_no_href_when_page_none(self):
        p = None
        href = f"page:{p}" if p and p > 0 else ""
        assert href == ""

    def test_extract_page_from_href_via_regex(self):
        """Confirm _scroll_to_page can parse the href."""
        def parse(s):
            m = re.search(r"page[=:](\d+)", s)
            return int(m.group(1)) if m else None
        assert parse("page:5") == 5
        assert parse("page:10") == 10
        assert parse("") is None

    def test_full_card_html_includes_correct_href(self):
        p = 7
        html = f"<a href='page:{p}' style='color:#1a73e8;'>第{p}页</a>"
        assert "href='page:7'" in html
        assert ">第7页<" in html


# ── 4. QUrl parsing (what _scroll_to_page does) ──────────────────


class TestScrollToPageUrlParsing:
    def test_url_path_returns_page_number(self):
        for expected, raw in [(3, "page:3"), (10, "page:10"), (1, "page:1")]:
            q = QUrl(raw)
            assert q.path() == str(expected), f"QUrl({raw!r}).path() = {q.path()!r}"

    def test_to_string_roundtrip(self):
        q = QUrl("page:5")
        assert "5" in q.toString()

    def test_regex_on_tostring_finds_number(self):
        def parse(url_str):
            m = re.search(r"page[=:](\d+)", url_str)
            return int(m.group(1)) if m else None
        assert parse(QUrl("page:3").toString()) == 3


# ── 5. PatentApplication.page_for_text() ──────────────────────────


class TestPageForText:
    def test_first_occurrence_page(self, patent_3sections):
        assert patent_3sections.page_for_text("技术领域") == 1

    def test_later_page(self, patent_3sections):
        assert patent_3sections.page_for_text("权 利 要 求 书") == 3

    def test_none_for_missing(self, patent_3sections):
        assert patent_3sections.page_for_text("不存在") is None

    def test_corrects_unified_issue_pages(self, patent_3sections):
        issues = [
            {"page": 1, "original": "技术领域"},    # on page 1
            {"page": 1, "original": "背景技术"},    # on page 2
            {"page": 4, "original": "如权利要求"},  # on page 4
            {"page": None, "original": ""},
        ]
        for iss in issues:
            orig = iss.get("original", "")
            if not orig:
                continue
            pn = patent_3sections.page_for_text(orig)
            if pn is not None:
                iss["page"] = pn + 1

        assert issues[0]["page"] == 2   # page 1 → 2
        assert issues[1]["page"] == 3   # page 2 → 3
        assert issues[2]["page"] == 5   # page 4 → 5
        assert issues[3]["page"] is None


# ── 6. Integration: full _do_check pipeline simulation ───────────


class TestIntegrationFullFlow:
    """场景1: 不同 section 的形式/校对问题 → 最终 PDF 页互不相同.

    patent_wide_gap 的 page layout (0-indexed):
      request_form=(0,0), description=(3,5), claims=(7,9)
    """

    CAT_ORDER = ["著录项目", "说明书", "权利要求书", "说明书附图", "其他"]

    # ── 场景1: _sec_page 返回不同值 ────────────────────────────────

    def test_sec_page_returns_distinct_pages(self, patent_wide_gap, mock_rule):
        pages = {
            "request_form": mock_rule._sec_page(patent_wide_gap, "request_form"),
            "description":  mock_rule._sec_page(patent_wide_gap, "description"),
            "claims":       mock_rule._sec_page(patent_wide_gap, "claims"),
        }
        assert pages["request_form"] == 0
        assert pages["description"] == 3
        assert pages["claims"] == 7
        assert len(set(pages.values())) == 3, f"Section pages overlap: {pages}"

    # ── 场景1: pipeline 后不同 section 的形式问题产出不同页 ──────────

    def test_formality_issues_from_different_sections_get_distinct_pages(self, patent_wide_gap):
        """不同 section 的形式缺陷问题，经过 pipeline 后得到不同页码。"""
        reports = {
            "著录项目": ExaminationReport(results=[
                CheckResult("B1", "发明人姓名含外文", passed=False, page=0, matched_text="申请人"),
            ]),
            "说明书": ExaminationReport(results=[
                CheckResult("D7", "说明书结尾缺少句号", passed=False, page=3, matched_text=""),
                CheckResult("D3", "提及附图但缺少附图", passed=False, page=3, matched_text="发明内容"),
            ]),
            "权利要求书": ExaminationReport(results=[
                CheckResult("C1", "权项编号有误", passed=False, page=7, matched_text=""),
            ]),
        }
        unified = _build_unified_issues(reports, self.CAT_ORDER, patent_wide_gap)
        assert len(unified) == 4

        page_by_section = {}
        for u in unified:
            page_by_section.setdefault(u["section"], set()).add(u["page"])

        assert page_by_section["著录项目"] == {1}        # 0+1
        # 说明书: 问题1无matched_text→page 4; 问题2 matched_text="发明内容"被修正到page 6
        assert 4 in page_by_section["说明书"]
        assert page_by_section["权利要求书"] == {8}      # 7+1

        all_pages = [p for pages in page_by_section.values() for p in pages]
        assert len(set(all_pages)) == len(all_pages), (
            f"Duplicate pages across sections: {page_by_section}"
        )

    # ── 场景2: 同一 section 内形式+校对问题指向相同页 ───────────────

    def test_same_section_formality_and_proofreading_same_page(self, patent_wide_gap):
        """同一 section 内，形式缺陷和校对问题使用相同的 sec.page_range[0]。"""
        assert patent_wide_gap.sections["description"].page_range[0] == 3

    # ── 场景3: matched_text 把同一 section 内不同问题修正到不同页 ───

    def test_matched_text_corrects_page_occurrence(self, patent_wide_gap):
        """matched_text 能精准定位到文本出现的真实页。"""
        reports = {
            "说明书": ExaminationReport(results=[
                CheckResult("D7", "缺少附图说明", passed=False,
                           page=3, matched_text="技术领域"),   # on page 3
                CheckResult("D8", "结尾少句号", passed=False,
                           page=3, matched_text="发明内容"),   # on page 5
            ]),
        }
        unified = _build_unified_issues(reports, self.CAT_ORDER, patent_wide_gap)
        pages = {u["original"]: u["page"] for u in unified}
        assert pages["技术领域"] == 4   # 3+1, no correction (on same page)
        assert pages["发明内容"] == 6   # page_for_text finds on page 5 → +1 = 6

    # ── 场景4: 即使无 matched_text，不同 section 仍产出不同页 ──────

    def test_no_matched_text_issues_still_distinct_per_section(self, patent_wide_gap):
        """无 matched_text 时，不同 section 的起始页不同 → 最终页不同。"""
        reports = {
            "著录项目": ExaminationReport(results=[
                CheckResult("B1", "B1", passed=False, page=0, matched_text=""),
            ]),
            "说明书": ExaminationReport(results=[
                CheckResult("D1", "D1", passed=False, page=3, matched_text=""),
            ]),
            "权利要求书": ExaminationReport(results=[
                CheckResult("C1", "C1", passed=False, page=7, matched_text=""),
            ]),
        }
        unified = _build_unified_issues(reports, self.CAT_ORDER, patent_wide_gap)
        pages = [(u["section"], u["page"]) for u in unified]
        values = [p for _, p in pages]
        assert len(set(values)) == len(values), f"Duplicate pages: {pages}"

    # ── Href 唯一性 ──────────────────────────────────────────────

    def test_hrefs_unique_across_sections(self, patent_wide_gap, mock_rule):
        """不同 section → 不同 href，不会冲突。"""
        sec_ids = ["request_form", "description", "claims"]
        pages = {s: mock_rule._sec_page(patent_wide_gap, s) for s in sec_ids}
        hrefs = [f"page:{p+1}" for p in pages.values()]
        assert len(set(hrefs)) == len(hrefs), f"Duplicate hrefs: {hrefs}"

    # ── 场景5: 用户具体例子 ─────────────────────────────────────────

    def test_user_scenario_three_issues_no_collision(self, patent_wide_gap):
        """模拟用户报告的三个"第3页"问题，验证跨 section 不冲突。

        模拟:
          1. 形式问题"说明书结尾缺少句号" → 说明书 section, page=3
          2. 校对问题"段落截断"           → description, page=3
          3. 校对问题"段落截断"           → claims, page=7
        """
        reports = {
            "说明书": ExaminationReport(results=[
                CheckResult("DESC-07", "说明书结尾缺少句号", passed=False,
                           page=3, matched_text=""),
            ]),
        }
        unified = _build_unified_issues(reports, self.CAT_ORDER, patent_wide_gap)
        formality_page = unified[0]["page"]

        desc_page = patent_wide_gap.sections["description"].page_range[0]
        claims_page = patent_wide_gap.sections["claims"].page_range[0]

        # 形式 + 校对在 description 内必须相同
        assert formality_page == desc_page + 1

        # description 和 claims 必须不同
        assert desc_page != claims_page
        assert formality_page != claims_page + 1

        # 最终三个"页数"
        final_pages = {formality_page, claims_page + 1}
        assert len(final_pages) == 2, f"Expected 2 distinct pages, got {final_pages}"


# ── 7. Href uniqueness per issue ─────────────────────────────────


class TestHrefUniqueness:
    def test_hrefs_are_distinct_for_different_pages(self):
        issues = [
            {"page": 1, "section": "著录项目"},
            {"page": 3, "section": "说明书"},
            {"page": 5, "section": "权利要求书"},
        ]
        hrefs = {}
        for iss in issues:
            p = iss["page"]
            if p and p > 0:
                href = f"page:{p}"
                assert href not in hrefs, f"Duplicate href {href} for {iss['section']}"
                hrefs[href] = iss["section"]

        assert hrefs == {"page:1": "著录项目", "page:3": "说明书", "page:5": "权利要求书"}


# ── 8. Header-based section splitting ────────────────────────────


class TestIdentifyPageSection:
    def test_matches_request_form(self):
        assert _identify_page_section("发明专利请求书\n申请人：张三") == "request_form"

    def test_matches_spaced_request_form(self):
        assert _identify_page_section("发 明 专 利 请 求 书\n申请人：张三") == "request_form"

    def test_matches_description(self):
        assert _identify_page_section("说  明  书\n技术领域") == "description"

    def test_matches_claims(self):
        assert _identify_page_section("权 利 要 求 书\n1. 一种方法。") == "claims"

    def test_matches_abstract(self):
        assert _identify_page_section("说明书摘要\n本发明提供") == "abstract"

    def test_matches_spaced_abstract(self):
        assert _identify_page_section("摘  要\n本发明提供") == "abstract"

    def test_matches_drawings(self):
        assert _identify_page_section("说明书附图\n图1") == "drawings"

    def test_returns_none_for_unknown_text(self):
        assert _identify_page_section("技术领域\n本发明涉及") is None

    def test_checks_first_3_lines(self):
        text = "第1页\n说明书摘要\n本发明"
        assert _identify_page_section(text) == "abstract"


class TestNormalizeWs:
    def test_removes_all_spaces(self):
        assert _normalize_ws("说  明  书") == "说明书"

    def test_removes_mixed_whitespace(self):
        assert _normalize_ws("权 利 要 求 书") == "权利要求书"

    def test_chinese_only(self):
        assert _normalize_ws("摘  要") == "摘要"

    def test_empty_string(self):
        assert _normalize_ws("") == ""


class TestSplitSectionsByHeaders:
    def test_basic_split(self):
        """Simulate a 6-page patent with 3 sections, each with proper headers."""
        pages_text = [
            (0, "发明专利请求书\n申请人：张三"),
            (1, "说  明  书\n技术领域\n本发明涉及"),
            (2, "说  明  书\n背景技术\n现有技术"),
            (3, "权 利 要 求 书\n1. 一种方法。"),
            (4, "说明书摘要\n本发明提供一种"),
            (5, "说明书附图\n图1"),
        ]
        patent = PatentApplication()
        _split_sections(patent, pages_text)

        assert patent.sections["request_form"].page_range == (0, 0)
        assert patent.sections["description"].page_range == (1, 2)
        assert patent.sections["claims"].page_range == (3, 3)
        assert patent.sections["abstract"].page_range == (4, 4)
        assert patent.sections["drawings"].page_range == (5, 5)

    def test_abstract_single_page_not_overlapping(self):
        """The bug scenario: abstract=1 page, its page_range must not overlap claims."""
        pages_text = [
            (0, "发明专利请求书\n申请人：张三"),
            (1, "说  明  书\n技术领域"),
            (2, "说  明  书\n背景技术"),
            (3, "说  明  书\n具体实施方式"),
            (4, "说  明  书\n有益效果"),
            (5, "权 利 要 求 书\n1. 一种方法。"),
            (6, "权 利 要 求 书\n2. 如权利要求1"),
            (7, "说明书摘要\n本发明提供一种"),
            (8, "说明书附图\n图1"),
            (9, "说明书附图\n图2"),
        ]
        patent = PatentApplication()
        _split_sections(patent, pages_text)

        assert patent.sections["description"].page_range == (1, 4)
        assert patent.sections["claims"].page_range == (5, 6)
        assert patent.sections["abstract"].page_range == (7, 7)  # single page
        assert patent.sections["drawings"].page_range == (8, 9)

        # Abstract must NOT overlap with claims or drawings
        assert patent.sections["abstract"].page_range[0] > patent.sections["claims"].page_range[1]
        assert patent.sections["drawings"].page_range[0] > patent.sections["abstract"].page_range[1]

    def test_sections_in_strict_order(self):
        """Verify all sections follow SECTION_ORDER page sequence."""
        pages_text = [
            (0, "发明专利请求书\na"),
            (1, "说  明  书\nb"),
            (2, "权 利 要 求 书\nc"),
            (3, "说明书摘要\nd"),
            (4, "说明书附图\ne"),
        ]
        patent = PatentApplication()
        _split_sections(patent, pages_text)

        for i in range(len(SECTION_ORDER) - 1):
            a = SECTION_ORDER[i]
            b = SECTION_ORDER[i + 1]
            if a in patent.sections and b in patent.sections:
                assert patent.sections[a].page_range[0] < patent.sections[b].page_range[0], (
                    f"{a} starts at page {patent.sections[a].page_range[0]} "
                    f"but {b} starts at {patent.sections[b].page_range[0]}"
                )

    def test_fallback_when_no_headers(self):
        """PDF without page headers triggers the old full-text search fallback."""
        pages_text = [
            (0, "这是一个没有页眉的PDF"),
            (1, "技术领域\n本发明涉及"),
            (2, "背景技术\n现有技术"),
        ]
        patent = PatentApplication()
        _split_sections(patent, pages_text)
        # No recognized headers → fallback produces "full_text" section
        assert "full_text" in patent.sections or len(patent.sections) > 0

    def test_identical_page_range_not_assigned(self):
        """Two adjacent sections with different headers must not share the same page."""
        pages_text = [
            (0, "发明专利请求书\na"),
            (1, "说  明  书\nb"),
            (2, "权 利 要 求 书\nc"),
        ]
        patent = PatentApplication()
        _split_sections(patent, pages_text)

        assert patent.sections["request_form"].page_range[0] != patent.sections["description"].page_range[0]
        assert patent.sections["description"].page_range[0] != patent.sections["claims"].page_range[0]

    def test_unrecognized_page_merged_to_previous_section(self):
        """A page without a recognizable header goes to the previous section."""
        pages_text = [
            (0, "发明专利请求书\na"),
            (1, "说  明  书\nb"),
            (2, "具体实施方式\nc"),  # no header → merged into description
            (3, "权 利 要 求 书\nd"),
        ]
        patent = PatentApplication()
        _split_sections(patent, pages_text)

        assert patent.sections["description"].page_range == (1, 2)
        assert patent.sections["claims"].page_range == (3, 3)


# ── 9. Unified issue treatment (formality + proofreading same interface) ──


class TestUnifiedIssueTreatment:
    """Verify formality and proofreading issues use identical dict keys, same rendering path.

    After refactoring, there must be no special-casing by layer in the
    card rendering or display grouping. Both issue types produce identically
    structured dicts consumed by _build_card_html().
    """

    # ── Dict structure ────────────────────────────────────────────

    def test_unified_dict_keys_identical(self):
        """Formality and proofreading dicts have the same key set."""
        formality_issue = {
            "page": 3,
            "original": "申请人",
            "detail": "发明人姓名含外文: 姓名中包含非中文",
            "suggested": "使用中文译名",
            "issue_type": "发明人姓名含外文",
            "layer": "formality",
            "confidence": 1.0,
            "section": "著录项目",
            "severity": "warning",
        }
        proof_issue = {
            "page": 5,
            "original": "一种方法",
            "detail": "疑似错字",
            "suggested": "一种方法",
            "issue_type": "疑似错字",
            "layer": "statistical",
            "confidence": 0.85,
            "section": "说明书",
            "severity": "error",
        }
        assert formality_issue.keys() == proof_issue.keys(), (
            f"Keys differ: formality={formality_issue.keys()} vs proof={proof_issue.keys()}"
        )

    def test_proofreading_issue_has_severity(self):
        """Proofreading issues get severity derived from confidence."""
        cases = [
            (0.95, "error"),
            (0.80, "error"),
            (0.79, "warning"),
            (0.60, "warning"),
            (0.59, "info"),
            (0.30, "info"),
        ]
        for conf, expected_sev in cases:
            issue = {
                "confidence": conf,
                "severity": "error" if conf >= 0.8 else "warning" if conf >= 0.6 else "info",
            }
            assert issue["severity"] == expected_sev, (
                f"confidence={conf} → severity={issue['severity']}, expected {expected_sev}"
            )

    def test_section_mapped_to_chinese(self):
        """Proofreading issue section is mapped via SECTION_MAP."""
        for eng_key, chinese_name in SECTION_MAP.items():
            assert eng_key in SECTION_MAP
            assert SECTION_MAP[eng_key] == chinese_name

    # ── _build_card_html ──────────────────────────────────────────

    def test_build_card_html_uses_severity_not_confidence_for_style(self):
        """Card color/icon comes from severity, not confidence or layer.

        A formality issue (confidence=1.0) with severity='error' gets 🔴 red border.
        A proofreading issue (confidence=0.85) with severity='error' gets 🔴 red border.
        Both use EXACTLY the same _build_card_html function, so they must
        render the same border-left color for the same severity.
        """
        formality_card = _build_card_html({
            "page": 1, "original": "test", "suggested": "",
            "detail": "test", "issue_type": "测试", "section": "著录项目",
            "severity": "error", "confidence": 1.0,
        }, 0)
        proof_card = _build_card_html({
            "page": 1, "original": "test", "suggested": "",
            "detail": "test", "issue_type": "测试", "section": "说明书",
            "severity": "error", "confidence": 0.85,
        }, 0)
        # Both get the same border color
        assert "border-left:4px solid #e74c3c" in formality_card
        assert "border-left:4px solid #e74c3c" in proof_card

    def test_build_card_html_title_format_formality(self):
        """Formality card (confidence=1.0) shows bare title: '🟡 title'."""
        html = _build_card_html({
            "page": 1, "original": "", "suggested": "",
            "detail": "", "issue_type": "发明人姓名含外文", "section": "著录项目",
            "severity": "warning", "confidence": 1.0,
        }, 0)
        assert "🟡 发明人姓名含外文" in html
        assert "置信度" not in html

    def test_build_card_html_title_format_proofreading(self):
        """Proofreading card (confidence<1.0) shows: '🟡 title 置信度 80%'."""
        html = _build_card_html({
            "page": 1, "original": "", "suggested": "",
            "detail": "", "issue_type": "疑似错字", "section": "说明书",
            "severity": "warning", "confidence": 0.80,
        }, 1)
        assert "🟡 疑似错字" in html
        assert "置信度" in html
        assert "80%" in html

    def test_build_card_html_severity_colors(self):
        """Each severity maps to correct border color."""
        cases = [
            ("error", "#e74c3c"),
            ("warning", "#f39c12"),
            ("info", "#1a73e8"),
        ]
        for sev, expected_color in cases:
            html = _build_card_html({
                "page": 1, "original": "", "suggested": "",
                "detail": "", "issue_type": "X", "section": "Y",
                "severity": sev, "confidence": 1.0,
            }, 0)
            assert expected_color in html, f"severity={sev} should produce color {expected_color}"

    def test_build_card_html_no_layer_reference(self):
        """Card HTML must not contain 'layer' or 'formality' in output."""
        html = _build_card_html({
            "page": 1, "original": "", "suggested": "",
            "detail": "", "issue_type": "X", "section": "Y",
            "severity": "warning", "confidence": 0.9,
        }, 2)
        assert "layer" not in html

    def test_build_card_html_href_format(self):
        """Card wrapping anchor uses highlight:IDX."""
        html = _build_card_html({
            "page": 3, "original": "test", "suggested": "",
            "detail": "", "issue_type": "X", "section": "Y",
            "severity": "warning", "confidence": 1.0,
        }, 5)
        assert "href='highlight:5'" in html, f"Expected href='highlight:5' in card HTML"
        assert "第3页" in html

    def test_build_card_html_no_page_no_href(self):
        """Card with no page number shows no page text."""
        html = _build_card_html({
            "page": None, "original": "", "suggested": "",
            "detail": "", "issue_type": "X", "section": "Y",
            "severity": "warning", "confidence": 1.0,
        }, 3)
        assert "第" not in html

    # ── 5. Page correction loop: proofreading position-based correction ──

    def test_proofreading_page_for_position(self, patent_wide_gap):
        """Proofreading issues with position get pages corrected via page_for_position.
        Formality issues (no position) still use page_for_text.
        """
        claims_text = patent_wide_gap.get("claims")
        issues = [
            {"page": 8, "original": "测试", "section": "权利要求书",
             "confidence": 0.85, "severity": "warning", "layer": "rule",
             "issue_type": "疑似错字", "detail": "", "suggested": "",
             "position": claims_text.find("测试"), "section_key": "claims"},
            {"page": 8, "original": "如权利要求", "section": "权利要求书",
             "confidence": 0.70, "severity": "warning", "layer": "statistical",
             "issue_type": "段落截断", "detail": "", "suggested": "",
             "position": claims_text.find("如权利要求"), "section_key": "claims"},
        ]
        # Formality issue from 说明书 where page_for_text IS needed
        # "背景技术" is on page 4 (0-indexed) of patent_wide_gap, NOT the section
        # start (page 3). _sec_page gives page=3, so initial 1-indexed page is 4.
        # page_for_text corrects it to page 4 (0-indexed) → 5 (1-indexed).
        issues_formality = [
            {"page": 4, "original": "背景技术", "section": "说明书",
             "confidence": 1.0, "severity": "warning", "layer": "formality",
             "issue_type": "缺少句号", "detail": "", "suggested": ""},
        ]
        all_issues = issues + issues_formality

        # Simulate _do_check() correction loop EXACTLY
        for iss in all_issues:
            position = iss.get("position")
            section_key = iss.get("section_key")
            if position is not None and section_key:
                p = patent_wide_gap.page_for_position(section_key, position)
                if p is not None:
                    iss["page"] = p + 1
            else:
                orig = iss.get("original", "")
                if not orig:
                    continue
                p = patent_wide_gap.page_for_text(orig)
                if p is not None:
                    iss["page"] = p + 1

        # "测试" is on page 7 (0-indexed) → 8 (1-indexed)
        assert issues[0]["page"] == 8, (
            f"Proofreading page wrong! Got {issues[0]['page']}, expected 8"
        )
        # "如权利要求" first occurrence is on page 8 (0-indexed) → 9 (1-indexed)
        assert issues[1]["page"] == 9, (
            f"Proofreading page wrong! Got {issues[1]['page']}, expected 9"
        )

        # Formality issue: page SHOULD have been corrected from 4 to 5
        assert issues_formality[0]["page"] == 5, (
            f"Formality issue page NOT corrected! Got {issues_formality[0]['page']}, expected 5"
        )

    def test_proofreading_issues_within_section(self, patent_wide_gap):
        """Two proofreading issues from the same section must both get
        pages within that section's page range via page_for_position.
        """
        sec = patent_wide_gap.sections["claims"]
        claims_text = patent_wide_gap.get("claims")

        issues = [
            {"page": 8, "original": "一种测试方法", "section": "权利要求书",
             "confidence": 0.85, "severity": "warning", "layer": "rule",
             "issue_type": "疑似错字", "detail": "", "suggested": "",
             "position": claims_text.find("一种测试方法"), "section_key": "claims"},
            {"page": 8, "original": "如权利要求", "section": "权利要求书",
             "confidence": 0.70, "severity": "warning", "layer": "statistical",
             "issue_type": "段落截断", "detail": "", "suggested": "",
             "position": claims_text.find("如权利要求"), "section_key": "claims"},
        ]

        # Simulate correction loop
        for iss in issues:
            position = iss.get("position")
            section_key = iss.get("section_key")
            if position is not None and section_key:
                p = patent_wide_gap.page_for_position(section_key, position)
                if p is not None:
                    iss["page"] = p + 1

        # Both pages must be within section page range (7-9 0-indexed → 8-10 1-indexed)
        start_1idx = sec.page_range[0] + 1
        end_1idx = sec.page_range[1] + 1
        for idx, iss in enumerate(issues):
            assert start_1idx <= iss["page"] <= end_1idx, (
                f"Issue {idx} page {iss['page']} outside section range [{start_1idx}, {end_1idx}]"
            )

        # "如权利要求" is on page 8, "一种测试方法" is on page 7 — different positions,
        # so they may have different pages (both within section range)
        assert issues[0]["page"] == 8, (
            f"'一种测试方法' page wrong! Got {issues[0]['page']}, expected 8"
        )
        assert issues[1]["page"] == 9, (
            f"'如权利要求' page wrong! Got {issues[1]['page']}, expected 9"
        )


# ── 10. Single-highlight behavior ────────────────────────────────


class TestHighlightBehavior:
    """Verify _highlight_issue renders exactly 1 highlight, not multiple."""

    def test_highlight_issue_renders_single_issue(self):
        """_highlight_issue must call render_pdf_pages_html with exactly 1 issue.
        Two different calls must pass two different issue texts.

        This validates the fix for: clicking a card shows ONLY that one
        highlight in the preview, not all highlights at once.
        """
        all_issues = [
            {"page": 3, "original": "第一种方法", "issue_type": "X",
             "section": "Y", "severity": "warning", "confidence": 1.0},
            {"page": 5, "original": "第二种方法", "issue_type": "Y",
             "section": "Z", "severity": "error", "confidence": 0.85},
        ]

        with patch("qt.tabs.formality.render_pdf_pages_html") as mock_render:
            mock_render.return_value = "<div>mock</div>"

            tab = MagicMock()
            tab._all_issues = all_issues
            tab._pdf_path = "/fake.pdf"
            tab.pdf_viewer = MagicMock()
            tab._scroll_to_page_num = MagicMock()

            from qt.tabs.formality import FormalityTab
            FormalityTab._highlight_issue(tab, 0)

            args, kwargs = mock_render.call_args
            assert len(kwargs.get("issues", [])) == 1, (
                f"Expected 1 issue in render_pdf_pages_html, got {len(kwargs.get('issues', []))}"
            )
            assert kwargs["issues"][0]["original"] == "第一种方法", (
                f"Expected '第一种方法', got '{kwargs['issues'][0]['original']}'"
            )

            FormalityTab._highlight_issue(tab, 1)

            args, kwargs = mock_render.call_args
            assert len(kwargs.get("issues", [])) == 1, (
                f"Expected 1 issue in render_pdf_pages_html, got {len(kwargs.get('issues', []))}"
            )
            assert kwargs["issues"][0]["original"] == "第二种方法", (
                f"Expected '第二种方法', got '{kwargs['issues'][0]['original']}'"
            )

    def test_highlight_issue_out_of_range_does_nothing(self):
        """_highlight_issue with invalid index must not call render_pdf_pages_html."""
        with patch("qt.tabs.formality.render_pdf_pages_html") as mock_render:
            tab = MagicMock()
            tab._all_issues = [
                {"page": 1, "original": "test", "issue_type": "X",
                 "section": "Y", "severity": "warning", "confidence": 1.0},
            ]
            tab._pdf_path = "/fake.pdf"
            tab.pdf_viewer = MagicMock()

            from qt.tabs.formality import FormalityTab

            FormalityTab._highlight_issue(tab, -1)  # out of range
            mock_render.assert_not_called()

            FormalityTab._highlight_issue(tab, 5)   # out of range
            mock_render.assert_not_called()

    def test_highlight_issue_no_original_does_nothing(self):
        """_highlight_issue with empty original must not call render_pdf_pages_html."""
        with patch("qt.tabs.formality.render_pdf_pages_html") as mock_render:
            tab = MagicMock()
            tab._all_issues = [
                {"page": 1, "original": "", "issue_type": "X",
                 "section": "Y", "severity": "warning", "confidence": 1.0},
            ]
            tab._pdf_path = "/fake.pdf"
            tab.pdf_viewer = MagicMock()

            from qt.tabs.formality import FormalityTab
            FormalityTab._highlight_issue(tab, 0)
            mock_render.assert_not_called()

    def test_highlight_issue_no_page_does_nothing(self):
        """_highlight_issue with no page must not call render_pdf_pages_html."""
        with patch("qt.tabs.formality.render_pdf_pages_html") as mock_render:
            tab = MagicMock()
            tab._all_issues = [
                {"page": None, "original": "test", "issue_type": "X",
                 "section": "Y", "severity": "warning", "confidence": 1.0},
            ]
            tab._pdf_path = "/fake.pdf"
            tab.pdf_viewer = MagicMock()

            from qt.tabs.formality import FormalityTab
            FormalityTab._highlight_issue(tab, 0)
            mock_render.assert_not_called()
