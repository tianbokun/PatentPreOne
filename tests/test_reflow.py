"""Tests for reflow_paragraphs — PDF visual line → logical paragraph merging."""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.proofreading.reflow import reflow_paragraphs


class TestReflowParagraphs:

    def test_merges_multi_line_paragraph(self):
        text = "[0006] 于本发明一实施例中，根据脉冲信号计算天线阵列中\n至少一个天线对在各个采样时刻的瞬时相位差，得到天线对的\n差分相位变化序列。"
        result = reflow_paragraphs(text)
        assert "\n" not in result.strip()
        assert result.endswith("。")

    def test_header_lines_removed(self):
        text = "100001\n2023.03\n[0001] 一种空间手势的识别方法。"
        result = reflow_paragraphs(text)
        assert "100001" not in result
        assert "2023.03" not in result
        assert result.startswith("[0001]")

    def test_single_char_line_removed(self):
        text = "1\n100001\n[0001] 正文开始。"
        result = reflow_paragraphs(text)
        assert result == "[0001] 正文开始。"

    def test_title_standalone(self):
        text = "技术领域\n[0001] 本发明涉及手势识别。"
        result = reflow_paragraphs(text)
        assert "技术领域" in result
        assert "[0001]" in result

    def test_claim_segments(self):
        text = "1. 一种空间手势的识别方法，其特征在于，所述方法包括：\n通过第一电子设备的天线阵列获取第二电子设备发送的脉冲信号；\n对所述差分相位变化序列进行空间手势匹配，确定空间手势的手势类别。\n2. 如权利要求1所述的方法。"
        result = reflow_paragraphs(text)
        lines = result.split("\n")
        assert len(lines) == 2
        assert lines[0].startswith("1.")
        assert lines[1].startswith("2.")

    def test_empty_text(self):
        assert reflow_paragraphs("") == ""
        assert reflow_paragraphs("   ") == ""
        assert reflow_paragraphs("\n\n\n") == ""

    def test_no_markers_preserved(self):
        text = "这是一段普通文本\n它被PDF切成两行\n合并后应该是一段。"
        result = reflow_paragraphs(text)
        assert "\n" not in result
        assert "普通文本它被PDF" in result
        assert result.endswith("。")

    def test_mixed_content(self):
        text = "技术领域\n100001\n2023.03\n[0001] 本发明涉及\n手势识别技术。\n背景技术\n[0002] 现有技术中。"
        result = reflow_paragraphs(text)
        assert "100001" not in result
        assert "2023.03" not in result
        paragraphs = result.split("\n")
        assert len(paragraphs) == 4
        assert paragraphs[0] == "技术领域"
        assert paragraphs[1].startswith("[0001]")
        assert paragraphs[2] == "背景技术"
        assert paragraphs[3].startswith("[0002]")
