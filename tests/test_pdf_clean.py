"""PDF 提取清理：页眉带去重 / 页脚页码裁剪 / CJK-ASCII 排版空格规则。"""
from __future__ import annotations

import os
import tempfile

import pytest

from src.consistency.engine import run_consistency_check
from src.parser.base_parser import BaseParser

reportlab = pytest.importorskip("reportlab")
pdfplumber = pytest.importorskip("pdfplumber")

TITLE = "一种参数检测装置及其方法"

PAGE1_LINES = [
    TITLE,                     # 页眉（重复，两页同 y 带）
    "摘要",
    "本发明公开了一种参数检测装置及其方法。",
    "[0001] 本发明涉及检测技术领域，尤其涉及一种参数检测装置。",
    "[0002] 背景技术：现有装置检测精度不足，亟待改进。",
    "[0003] 发明内容：本发明提供一种装置，能够提高检测精度。",
    "权利要求书",
    "权利要求 1. 一种参数检测装置，其特征在于，包括：采集模块与处理模块。",
    "权利要求 2. 根据权利要求 1 所述的装置，其特征在于，所述采集模块用于采集信号。",
]

PAGE2_LINES = [
    TITLE,                     # 页眉（重复 → 应被去重，仅保留第 1 页的）
    "说明书",
    "[0001] 本发明涉及检测技术领域，尤其涉及一种参数检测装置。",
    "[0002] 背景技术：现有装置检测精度不足，亟待改进。",
]

# 干净参照（等价于 docx 侧）：页眉仅出现一次，无页码
REF_TEXT = "\n".join(PAGE1_LINES + PAGE2_LINES[1:])


def _make_pdf(path: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    c = canvas.Canvas(path, pagesize=A4)

    def page(lines, footer):
        # showPage() 会重置字体状态，必须在每页重新 setFont
        c.setFont("STSong-Light", 12)
        y = 790
        for line in lines:
            c.drawString(60, y, line)
            y -= 18
        c.drawString(60, 30, footer)   # 页脚页码
        c.showPage()

    page(PAGE1_LINES, "1")
    page(PAGE2_LINES, "2")
    c.save()


def _extract(pdf: str) -> str:
    return BaseParser.extract_text(pdf, ".pdf")


@pytest.fixture()
def pdf_pair():
    with tempfile.TemporaryDirectory() as tmp:
        pdf = os.path.join(tmp, "c.pdf")
        txt = os.path.join(tmp, "c.txt")
        _make_pdf(pdf)
        with open(txt, "w", encoding="utf-8") as f:
            f.write(REF_TEXT)
        yield pdf, txt


class TestPdfClean:

    def test_repeated_header_deduped(self, pdf_pair):
        pdf, _ = pdf_pair
        text = _extract(pdf)
        title_lines = [ln for ln in text.split("\n") if ln == TITLE]
        assert len(title_lines) == 1, "页眉（标题）应去重后仅保留 1 次整行"

    def test_footer_page_numbers_removed(self, pdf_pair):
        pdf, _ = pdf_pair
        text = _extract(pdf)
        footers = [ln for ln in text.split("\n")
                   if ln.strip() in ("1", "2")]
        assert footers == [], f"页脚页码应被裁剪: {footers}"

    def test_cjk_ascii_spacing_preserved(self, pdf_pair):
        pdf, _ = pdf_pair
        text = _extract(pdf)
        assert "权利要求 1. 一种参数检测装置" in text, "CJK-数字排版空格应原样保留"

    def test_body_lines_kept(self, pdf_pair):
        pdf, _ = pdf_pair
        text = _extract(pdf)
        assert "采集信号" in text
        assert "背景技术" in text

    def test_end_to_end_zero_diff(self, pdf_pair):
        pdf, txt = pdf_pair
        rep = run_consistency_check(pdf, txt)
        assert rep.total_diffs == 0, [b for sd in rep.sections.values()
                                      for b in sd.blocks]
