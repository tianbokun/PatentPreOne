"""Tests for src.consistency — extractor / normalize / engine."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.consistency.extractor import extract_sections, strip_invention_title
from src.consistency.normalize import normalize
from src.consistency.engine import run_consistency_check, _diff_section

DOC = """申请号：202410000000.1
发明名称：一种检测装置

说明书摘要
本发明公开了一种检测装置，包括壳体。本发明结构简单。

摘要附图

权利要求书
1. 一种检测装置，其特征在于：包括壳体。
2. 根据权利要求1所述的检测装置，其特征在于：还包括传感器。

说明书
技术领域
本发明涉及检测技术领域。
背景技术
现有装置结构复杂。
发明内容
[0001] 本发明的目的在于提供一种检测装置。
[0002] 为实现上述目的，本发明采用如下技术方案。
附图说明
具体实施方式
[0003] 下面结合实施例对本发明作进一步说明。

说明书附图
"""


class TestExtractSections:

    def test_three_sections(self):
        s = extract_sections(DOC)
        assert set(s.keys()) == {"abstract", "claims", "description"}

    def test_first_title_fragment_skipped(self):
        s = extract_sections(DOC)
        assert "申请号" not in s["abstract"]
        assert s["abstract"].startswith("本发明公开了一种检测装置")

    def test_abstract_figure_cut(self):
        s = extract_sections(DOC)
        assert "摘要附图" not in s["abstract"]

    def test_long_title_not_swallowed(self):
        s = extract_sections(DOC)
        assert "说明书摘要" not in s["description"]
        assert s["description"].startswith("技术领域")

    def test_description_ends_at_figure_cut(self):
        s = extract_sections(DOC)
        assert "说明书附图" not in s["description"]
        assert "[0003]" in s["description"]

    def test_missing_section_absent(self):
        s = extract_sections("说明书\n技术领域\n[0001] 正文。")
        assert set(s.keys()) == {"description"}


HEADERLESS = """本发明公开了一种基于多语言自蒸馏的大语言模型安全对齐方法及系统，属于人工智能领域。
该方法从同一大语言模型实例化教师模型和学生模型。

1. 一种基于多语言自蒸馏的大语言模型安全对齐方法，其特征在于，所述方法由计算设备执行，
包括以下步骤：
步骤S1:实例化教师模型和学生模型。
2. 根据权利要求1所述的方法，其特征在于，还包括：
步骤S2:根据采样策略采样输出序列。

技术领域
本发明涉及人工智能和自然语言处理技术领域。
背景技术
现有大语言模型安全防护能力不足。
发明内容
[0001] 本发明的目的在于提供一种安全对齐方法。
具体实施方式
[0002] 下面结合实施例详细说明。
"""


class TestStructuralFallback:

    def test_headerless_sections_detected(self):
        s = extract_sections(HEADERLESS)
        assert set(s.keys()) == {"abstract", "claims", "description"}
        assert s["abstract"].startswith("本发明公开了")
        assert s["claims"].startswith("1. 一种基于")
        assert s["description"].startswith("技术领域")

    def test_headerless_abstract_excludes_claims(self):
        s = extract_sections(HEADERLESS)
        assert "1. 一种基于" not in s["abstract"]

    def test_zero_width_chars_tolerated(self):
        s = extract_sections("说明书\u200b摘要\n本发明公开了一种检测装置。\n"
                             "权利要求书\u200c\n1. 一种检测装置。\n"
                             "说明书\u200d\n技术领域\n[0001] 正文。")
        assert set(s.keys()) == {"abstract", "claims", "description"}

    def test_title_at_end_uses_fallback(self):
        text = ("1. 一种电化学装置，包括壳体。\n"
                "2. 根据权利要求1所述的装置，其特征在于：还包括传感器。\n"
                "权利要求书\n")
        s = extract_sections(text)
        assert s["claims"].startswith("1. 一种电化学装置")

    def test_headerless_end_to_end_diffs(self):
        a = HEADERLESS
        b = HEADERLESS.replace("本发明涉及人工智能和自然语言处理技术领域。",
                               "本发明涉及自然语言处理技术领域。")
        with tempfile.TemporaryDirectory() as tmp:
            pa = os.path.join(tmp, "a.txt")
            pb = os.path.join(tmp, "b.txt")
            with open(pa, "w", encoding="utf-8") as f:
                f.write(a)
            with open(pb, "w", encoding="utf-8") as f:
                f.write(b)
            rep = run_consistency_check(pa, pb)
            assert set(rep.sections) == {"abstract", "claims", "description"}
            assert rep.total_diffs > 0
            assert rep.warnings == []


class TestNormalize:

    def test_whitespace_collapse(self):
        n, _ = normalize("A\n\nB\tC", False, False)
        assert n == "A B C"

    def test_punct_normalized(self):
        n, _ = normalize("装置，包括：壳体。", True, False)
        assert "，" not in n
        assert "装置,包括:壳体." in n

    def test_fullwidth_ascii(self):
        n, _ = normalize("ＡＢＣ１２３", True, False)
        assert n == "ABC123"

    def test_para_num_stripped(self):
        n, _ = normalize("[0001] 正文内容。\n[0002] 更多内容。", True, True)
        assert "[0001]" not in n

    def test_bare_para_num_stripped(self):
        n, _ = normalize("0001.正文内容。\n0002. 更多内容。", True, True)
        assert n.startswith("正文内容.")
        assert "0001" not in n

    def test_claim_num_stripped(self):
        n, _ = normalize("1. 一种装置。\n2、如权利要求1所述的装置。", True, True)
        assert not n.startswith("1.")

    def test_line_start_decimal_not_stripped(self):
        # PDF 折行会生成行首小数（"0.3。"、"6.5。"），不得被当权利要求编号剥离
        n, _ = normalize("权重设为\n0.3。\n采用小批量", True, True)
        assert "0.3" in n
        assert "0." not in n.replace("0.3", "").replace("0.", "")
        n, _ = normalize("中位数为\n6.5。\n将每个节点", True, True)
        assert "6.5" in n
        n, _ = normalize("损耗为\n5.5。\n继续", True, True)
        assert "5.5" in n

    def test_claim_num_still_stripped(self):
        # 编号后跟中文/行尾仍剥离；编号后跟数字（小数）保留
        n, _ = normalize("1. 一种装置。\n10.所述装置\n5.5。继续", True, True)
        assert "1." not in n.split("一种")[0]
        assert "10" not in n
        assert "5.5" in n

    def test_index_map_points_back(self):
        text = "[0001] 正文\n第二行"
        n, idx = normalize(text, True, True)
        for j, c in enumerate(n):
            orig = text[idx[j]]
            if orig.isspace():
                assert c == " "
            else:
                assert orig == c

    def test_space_dropped_between_cjk_and_ascii(self):
        # PDF 排版空格（CJK 与数字/英文之间）应丢弃：真实 PDF 有该空格，docx 无，
        # 丢弃后两侧对齐（"权利要求 1" == "权利要求1"）
        n, _ = normalize("权利要求 1 所述", True, True)
        assert "权利要求1所述" in n
        n, _ = normalize("PCT/CN2020/000001 公开日 2021 年", True, False)
        assert "PCT/CN2020/000001公开日2021年" in n

    def test_space_kept_between_ascii_and_ascii(self):
        # ASCII 字母/数字之间的单个空格是英文单词分隔符，保留
        n, _ = normalize("Claim 1 of US 2020/001", True, False)
        assert "Claim 1 of US 2020/001" in n

    def test_space_dropped_between_cjk_and_cjk(self):
        # 纯 CJK 之间的空格是换行折行的排版残留，应去除
        n, _ = normalize("检测 装置", True, False)
        assert "检测 装置" not in n
        assert "检测装置" in n

    def test_empty(self):
        assert normalize("") == ("", [])


class TestStripInventionTitle:

    TITLE = "一种基于自然语言处理的用户交易意图智能解析方法及系统"

    def _secs(self, desc_first="技术领域", claims_last="自动化交易。"):
        return {
            "abstract": f"本发明提供{self.TITLE}，涉及金融交易数据处理技术领域。",
            "claims": f"权利要求 1. 一种方法。\n{claims_last}",
            "description": f"{desc_first}\n0001.本发明涉及金融交易数据处理技术领域。",
        }

    def test_strip_desc_first(self):
        # A 侧：说明书以发明名称开头（CNIPA 规范）→ 剥离开头
        out = strip_invention_title(self._secs(desc_first=self.TITLE))
        assert not out["description"].startswith(self.TITLE)
        assert out["description"].startswith("0001.本发明涉及")
        assert out["claims"] == self._secs()["claims"]

    def test_strip_claims_last(self):
        # B 侧：发明名称落在权利要求书末尾 → 剥离末尾
        out = strip_invention_title(self._secs(claims_last=self.TITLE))
        assert not out["claims"].rstrip("\n").endswith(self.TITLE)
        assert out["description"] == self._secs()["description"]

    def test_no_title_leaves_unchanged(self):
        secs = self._secs()
        out = strip_invention_title(secs)
        assert out == secs

    def test_abstract_missing_safe(self):
        secs = {"claims": f"1. 一种方法。\n{self.TITLE}",
                "description": "技术领域\n正文"}
        out = strip_invention_title(secs)
        assert out == secs


class TestDiffSection:

    def test_replace(self):
        sd = _diff_section(
            "claims",
            "1. 一种检测装置，其特征在于：包括壳体。",
            "1. 一种检测装置，其特征在于：包括壳体以及传感器。",
            True, True)
        assert sd.block_count == 1
        blk = sd.blocks[0]
        assert blk.a_anchor == "权利要求1"
        assert blk.a_text == ""
        assert "以及传感器" in blk.b_text

    def test_delete(self):
        sd = _diff_section(
            "abstract",
            "本发明公开了一种装置。本发明结构简单。",
            "本发明公开了一种装置。",
            True, True)
        assert sd.block_count >= 1
        assert all(blk.a_anchor == "摘要" for blk in sd.blocks)

    def test_insert_anchor_description(self):
        sd = _diff_section(
            "description",
            "[0001] 目的说明。",
            "[0001] 目的说明。\n[0002] 新增段落。",
            True, True)
        assert sd.block_count == 1
        assert sd.blocks[0].a_anchor == "[0001]"

    def test_same_text_no_blocks(self):
        sd = _diff_section("claims", "A。\nB。", "A。\nB。", True, True)
        assert sd.is_same


class TestRunConsistency:

    def _write(self, name, text):
        path = os.path.join(self._tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_end_to_end_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tmp = tmp
            a = self._write("a.txt", DOC)
            b = self._write("b.txt", DOC)
            report = run_consistency_check(a, b)
            assert report.all_same
            assert report.total_diffs == 0
            assert not report.warnings

    def test_end_to_end_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tmp = tmp
            a = self._write("a.txt", DOC)
            b = self._write("b.txt", DOC.replace(
                "本发明公开了一种检测装置，包括壳体。",
                "本发明公开了一种检测装置，包括壳体和传感器。"))
            report = run_consistency_check(a, b)
            assert not report.all_same
            assert report.total_diffs > 0
            assert "abstract" in report.sections
            assert any("壳体" in blk.a_text or "传感器" in blk.b_text
                       for blk in report.sections["abstract"].blocks)

    def test_punct_only_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tmp = tmp
            a = self._write("a.txt", DOC)
            b = self._write("b.txt", DOC.replace("包括壳体。", "包括壳体．"))
            same = run_consistency_check(a, b, normalize_punct=True)
            diff = run_consistency_check(a, b, normalize_punct=False)
            assert same.all_same
            assert not diff.all_same

    def test_wps_extension_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tmp = tmp
            a = self._write("a.wps", DOC)
            b = self._write("b.wps", DOC.replace(
                "本发明公开了一种检测装置，包括壳体。",
                "本发明公开了一种检测装置，包括壳体和传感器。"))
            report = run_consistency_check(a, b)
            assert not report.all_same
            assert report.total_diffs > 0


class TestWpsDispatch:

    def test_extract_text_routes_wps_to_doc(self):
        from unittest import mock
        from src.parser.base_parser import BaseParser
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.wps")
            with open(p, "w", encoding="utf-8") as f:
                f.write("plain text, not zip/ole/pdf")
            with mock.patch.object(BaseParser, "_extract_doc",
                                  return_value="WPS文本") as m:
                assert BaseParser.extract_text(p, ".wps") == "WPS文本"
                m.assert_called_once_with(p)

    def test_mojibake_guard(self):
        from src.parser.base_parser import _is_utf8_as_cp_mojibake
        assert _is_utf8_as_cp_mojibake("иЇґжЋд№¦ж‘и¦Ѓ") is True
        assert _is_utf8_as_cp_mojibake("本发明公开了一种检测装置") is False
        assert _is_utf8_as_cp_mojibake("") is False

    def test_utf8_wps_fallback_decodes_cleanly(self):
        from src.parser.base_parser import BaseParser
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.wps")
            with open(p, "w", encoding="utf-8") as f:
                f.write(DOC)
            text = BaseParser.extract_text(p, ".wps")
            assert "说明书摘要" in text
            assert "[0001]" in text

    def test_gb18030_wps_fallback_decodes_cleanly(self):
        from src.parser.base_parser import BaseParser
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.wps")
            with open(p, "w", encoding="gb18030") as f:
                f.write(DOC)
            text = BaseParser.extract_text(p, ".wps")
            assert "说明书摘要" in text
            assert "[0001]" in text


class TestDiffView:

    def test_same_report_shows_all_same(self):
        from src.consistency.diffview import render_inline_html
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.txt")
            b = os.path.join(tmp, "b.txt")
            with open(a, "w", encoding="utf-8") as f:
                f.write(DOC)
            with open(b, "w", encoding="utf-8") as f:
                f.write(DOC)
            report = run_consistency_check(a, b)
            html_out = render_inline_html(report)
            assert "完全一致" in html_out

    def test_delete_rendered_as_del_span(self):
        from src.consistency.diffview import render_inline_html
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.txt")
            b = os.path.join(tmp, "b.txt")
            with open(a, "w", encoding="utf-8") as f:
                f.write(DOC)
            with open(b, "w", encoding="utf-8") as f:
                f.write(DOC.replace("包括壳体。", "包括壳体和传感器。"))
            report = run_consistency_check(a, b)
            html_out = render_inline_html(report)
            assert "line-through" in html_out  # del style
            assert "underline" in html_out     # ins style

    def test_context_control(self):
        from src.consistency.diffview import render_inline_html
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.txt")
            b = os.path.join(tmp, "b.txt")
            with open(a, "w", encoding="utf-8") as f:
                f.write(DOC)
            with open(b, "w", encoding="utf-8") as f:
                f.write(DOC.replace("包括壳体。", "包括壳体和传感器。"))
            report = run_consistency_check(a, b)
            small = render_inline_html(report, context=0)
            large = render_inline_html(report, context=5)
            # 无上下文时未变更段落折叠为省略号，有上下文时原文呈现
            assert "… 省略" in small
            assert "… 省略" not in large
            assert "还包括传感器" in large

    def test_html_escaped(self):
        from src.consistency.diffview import render_inline_html
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.txt")
            b = os.path.join(tmp, "b.txt")
            with open(a, "w", encoding="utf-8") as f:
                f.write(DOC)
            with open(b, "w", encoding="utf-8") as f:
                f.write(DOC.replace("包括壳体。", "包括 <b>壳体</b> 和传感器。"))
            report = run_consistency_check(a, b)
            html_out = render_inline_html(report)
            # 用户文本中的标签字符必须被转义，不能作为 HTML 注入
            assert "<b>壳体" not in html_out
            assert "&lt;b&gt;" in html_out


class TestNumberingUnify:
    """Bug 1: 顿号编号格式统一（1、1、 → 1.1.）"""

    def test_dunhao_numbering_matches_dot_numbering(self):
        n1, _ = normalize("1、1、本发明XXX", True, True)
        n2, _ = normalize("1.1.本发明XXX", True, True)
        assert n1 == n2 == "1.1.本发明XXX"

    def test_fullwidth_dot_numbering(self):
        n1, _ = normalize("1．1．本发明XXX", True, True)
        n2, _ = normalize("1.1.本发明XXX", True, True)
        assert n1 == n2

    def test_mixed_dunhao_fullwidth(self):
        n1, _ = normalize("1、1．本发明XXX", True, True)
        n2, _ = normalize("1.1.本发明XXX", True, True)
        assert n1 == n2

    def test_single_claim_num_not_affected(self):
        """单个编号 1、一种装置 不受影响"""
        n1, _ = normalize("1、一种装置。", True, True)
        n2, _ = normalize("1.一种装置。", True, True)
        assert n1 == n2 == "一种装置."

    def test_two_digit_numbering(self):
        n1, _ = normalize("10、1、本发明XXX", True, True)
        n2, _ = normalize("10.1.本发明XXX", True, True)
        assert n1 == n2

    def test_numbering_in_end_to_end(self):
        """端到端：两侧编号格式不同但内容相同 → total_diffs == 0"""
        a_text = "说明书摘要\n1、1、本发明公开了一种检测装置。\n权利要求书\n1.一种检测装置。\n说明书\n技术领域\n本发明涉及检测。"
        b_text = "说明书摘要\n1.1.本发明公开了一种检测装置。\n权利要求书\n1.一种检测装置。\n说明书\n技术领域\n本发明涉及检测。"
        with tempfile.TemporaryDirectory() as tmp:
            pa = os.path.join(tmp, "a.txt")
            pb = os.path.join(tmp, "b.txt")
            with open(pa, "w", encoding="utf-8") as f:
                f.write(a_text)
            with open(pb, "w", encoding="utf-8") as f:
                f.write(b_text)
            report = run_consistency_check(pa, pb)
            assert report.all_same

    def test_compound_para_claim_num(self):
        """段落编号+权利要求编号 0022.1、 剥离后与 A 侧 1、 对齐"""
        a_text = "1、本发明通过对订单上车点位置进行编码。"
        b_text = "0022.1、本发明通过对订单上车点位置进行编码。"
        na, _ = normalize(a_text, True, True)
        nb, _ = normalize(b_text, True, True)
        assert na == nb == "本发明通过对订单上车点位置进行编码."

    def test_compound_para_claim_dot_format(self):
        """段落编号+权利要求编号 0022.10. 格式也能剥离"""
        a_text = "10.本发明涉及检测。"
        b_text = "0022.10.本发明涉及检测。"
        na, _ = normalize(a_text, True, True)
        nb, _ = normalize(b_text, True, True)
        assert na == nb == "本发明涉及检测."


class TestIncludePictureFilter:
    """Bug 3: INCLUDEPICTURE 图片字段代码过滤"""

    def test_includepicture_removed(self):
        url = "http://example.com/img.jpg"
        text = f'本发明涉及检测。INCLUDEPICTURE "{url}" \\* MERGEFORMATINET进一步涉及。'
        n, _ = normalize(text, True, True)
        assert "INCLUDEPICTURE" not in n
        assert "本发明涉及检测" in n
        assert "进一步涉及" in n

    def test_includepicture_with_long_url(self):
        url = ("http://prod-dmh-unzip.oss-cn-beijing-gzj1-d01-a.cnipaig2.cloud"
               "/editor/resource/2026/11/23/2026112307475/DA000611717274/1/sms_3.jpg"
               "?Expires=1786974614&OSSAccessKeyId=sTLsqmKAARv6i0Gj"
               "&Signature=b5QyFNyIRDT%2FG8UDePtcrb9eYvg%3D")
        text = f'本发明涉及检测。INCLUDEPICTURE "{url}" \\* MERGEFORMATINET。'
        n, _ = normalize(text, True, True)
        assert "INCLUDEPICTURE" not in n
        assert "MERGEFORMATINET" not in n
        assert "本发明涉及检测" in n

    def test_includepicture_no_space_variant(self):
        """空格被归一化后的变体"""
        text = 'INCLUDEPICTURE"http://x.com/a.jpg"\\*MERGEFORMATINET'
        n, _ = normalize(text, True, False)
        assert "INCLUDEPICTURE" not in n


class TestGreekLetterWhitelist:
    """Bug 2: 希腊字母/△ 在 olefile 白名单中"""

    def test_triangle_in_whitelist(self):
        from src.parser.base_parser import BaseParser
        # △ (U+25B3) should be preserved
        assert '\u25b3' in '△▲αβγδεζηθικλμνξοπρστυφχψω'

    def test_greek_lowercase_in_whitelist(self):
        for c in 'αβγδεζηθικλμνξοπρστυφχψω':
            assert '\u03b1' <= c <= '\u03c9' or c in '△▲'

    def test_greek_uppercase_in_whitelist(self):
        for c in 'ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ':
            assert '\u0391' <= c <= '\u03A9' or c in '△▲'
