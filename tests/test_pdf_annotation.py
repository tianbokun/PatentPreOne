"""Tests for PdfAnnotationRepo and PDF annotation viewer."""

import json
import os
import sqlite3
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.annotation.pdf_db import PdfAnnotationRepo


# ================================================================
# PdfAnnotationRepo unit tests (no GUI dependency)
# ================================================================

@pytest.fixture
def repo():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    r = PdfAnnotationRepo(db_path)
    yield r
    os.unlink(db_path)


class TestPdfAnnotationRepo:

    def test_init_creates_table(self, repo):
        with sqlite3.connect(repo.db_path) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name='pdf_annotations'"
            ).fetchall()
        assert len(tables) == 1
        assert tables[0][0] == "pdf_annotations"

    def test_save_and_get(self, repo):
        ann_id = repo.save(
            pdf_name="test.pdf", pdf_path="/tmp/test.pdf", page=1,
            rect="[10,20,100,50]", coord_system="image@1.0",
            extracted_text="测试文字", image_clip_path="",
            issue_group="说明书",
            issue_type="发明名称与请求书中不一致",
            note="test note",
        )
        assert ann_id > 0
        anns = repo.get("test.pdf")
        assert len(anns) == 1
        a = anns[0]
        assert a["pdf_name"] == "test.pdf"
        assert a["page"] == 1
        assert a["issue_type"] == "发明名称与请求书中不一致"
        assert a["note"] == "test note"
        assert a["extracted_text"] == "测试文字"

    def test_get_empty(self, repo):
        assert repo.get("nonexistent.pdf") == []

    def test_get_all(self, repo):
        repo.save(pdf_name="a.pdf", pdf_path="", page=1, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T1", note="")
        repo.save(pdf_name="b.pdf", pdf_path="", page=1, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T2", note="")
        all_anns = repo.get()
        assert len(all_anns) == 2

    def test_delete(self, repo):
        ann_id = repo.save(
            pdf_name="test.pdf", pdf_path="", page=1, rect="[]",
            coord_system="", extracted_text="", image_clip_path="",
            issue_group="", issue_type="测试", note="",
        )
        assert repo.delete(ann_id) is True
        assert repo.get("test.pdf") == []

    def test_delete_nonexistent(self, repo):
        assert repo.delete(99999) is False

    def test_delete_by_pdf(self, repo):
        repo.save(pdf_name="a.pdf", pdf_path="", page=1, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T1", note="")
        repo.save(pdf_name="b.pdf", pdf_path="", page=1, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T2", note="")
        assert repo.delete_by_pdf("a.pdf") == 1
        assert repo.get("a.pdf") == []
        assert len(repo.get("b.pdf")) == 1

    def test_export_json(self, repo):
        repo.save(pdf_name="test.pdf", pdf_path="", page=1,
                  rect="[0,0,50,50]", coord_system="image@1.0",
                  extracted_text="text1", image_clip_path="",
                  issue_group="著录项目",
                  issue_type="发明人姓名填写不规范（含外文）", note="n1")
        repo.save(pdf_name="test.pdf", pdf_path="", page=2,
                  rect="[10,10,30,30]", coord_system="image@1.0",
                  extracted_text="text2", image_clip_path="",
                  issue_group="", issue_type="权项编号明显有误", note="n2")
        json_str = repo.export_json("test.pdf")
        data = json.loads(json_str)
        assert len(data) == 2
        assert data[0]["issue_type"] == "发明人姓名填写不规范（含外文）"
        assert data[1]["page"] == 2

    def test_get_stats(self, repo):
        assert repo.get_stats() == {"pdfs": 0, "total": 0}
        repo.save(pdf_name="a.pdf", pdf_path="", page=1, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T", note="")
        repo.save(pdf_name="a.pdf", pdf_path="", page=2, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T", note="")
        repo.save(pdf_name="b.pdf", pdf_path="", page=1, rect="",
                  coord_system="", extracted_text="", image_clip_path="",
                  issue_group="", issue_type="T", note="")
        stats = repo.get_stats()
        assert stats["pdfs"] == 2
        assert stats["total"] == 3


# ================================================================
# Fitz text extraction test (no GUI dependency)
# ================================================================

class TestFitzExtraction:
    def test_text_extraction_from_rect(self):
        pytest.importorskip("fitz")
        import fitz

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            pdf_path = f.name
        try:
            doc = fitz.open()
            page = doc.new_page(width=595, height=842)
            rect = fitz.Rect(100, 72, 400, 150)
            page.insert_textbox(
                rect, "Formality Check Test 123",
                fontname="helv", fontsize=14,
            )
            doc.save(pdf_path)
            doc.close()

            doc = fitz.open(pdf_path)
            page = doc[0]
            text = page.get_text(
                "text", clip=fitz.Rect(90, 60, 410, 160)
            ).strip()
            assert "Formality Check Test 123" in text

            text2 = page.get_text(
                "text", clip=fitz.Rect(0, 0, 50, 50)
            ).strip()
            assert text2 == ""
            doc.close()
        finally:
            if os.path.exists(pdf_path):
                os.unlink(pdf_path)


# ================================================================
# Viewer / import tests (require offscreen QPA)
# ================================================================

class TestImports:
    def test_viewer_imports(self):
        from qt.annotation_tool.viewer import AnnotationToolWindow, PageLabel
        assert AnnotationToolWindow.__name__ == "AnnotationToolWindow"
        assert PageLabel.__name__ == "PageLabel"

    def test_main_imports(self):
        import qt.annotation_tool.main
        assert hasattr(qt.annotation_tool.main, "main")


class TestMultiPageRender:
    def test_render_all_pages(self):
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from qt.annotation_tool.viewer import AnnotationToolWindow, PageLabel

        import fitz
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            pdf_path = f.name
        try:
            doc = fitz.open()
            for i in range(3):
                page = doc.new_page(width=595, height=842)
                page.insert_textbox(
                    fitz.Rect(100, 72, 400, 150),
                    f"Page {i + 1}", fontname="helv", fontsize=14,
                )
            doc.save(pdf_path)
            doc.close()

            w = AnnotationToolWindow()
            w.doc = fitz.open(pdf_path)
            w._render_all_pages()

            assert len(w.page_labels) == 3
            for i, label in enumerate(w.page_labels):
                assert isinstance(label, PageLabel)
                assert label.page_index == i
                assert label.scale > 0
            assert w.page_label.text() == "共 3 页"

            w.doc.close()
        finally:
            if os.path.exists(pdf_path):
                os.unlink(pdf_path)


class TestSubjectMatterInTitleRule:
    def test_detects_missing_subject(self):
        from src.formality.rules.description import SubjectMatterInTitleRule
        from src.formality.models import PatentApplication, RequestForm
        rule = SubjectMatterInTitleRule()
        patent = PatentApplication()
        patent.sections["description"] = type("Sec", (), {"text": "一种检测方法", "page_range": (0, 0)})()
        patent.sections["claims"] = type("Sec", (), {
            "text": "1. 一种检测方法，其特征在于...\n2. 如权利要求1所述的方法\n10. 一种电子设备，其特征在于...",
            "page_range": (0, 0),
        })()
        patent._pages_text = [(0, "一种检测方法")]
        patent.raw_text = "一种检测方法"
        request = RequestForm(invention_title="一种检测方法")
        result = rule.check(patent, request)
        assert not result.passed
        assert "电子设备" in result.detail
        assert "设备" in result.detail

    def test_passes_when_all_covered(self):
        from src.formality.rules.description import SubjectMatterInTitleRule
        from src.formality.models import PatentApplication, RequestForm
        rule = SubjectMatterInTitleRule()
        patent = PatentApplication()
        patent.sections["description"] = type("Sec", (), {"text": "一种检测方法及系统", "page_range": (0, 0)})()
        patent.sections["claims"] = type("Sec", (), {
            "text": "1. 一种检测方法，其特征在于...\n9. 一种检测系统，其特征在于...",
            "page_range": (0, 0),
        })()
        patent._pages_text = [(0, "一种检测方法及系统")]
        patent.raw_text = "一种检测方法及系统"
        request = RequestForm(invention_title="一种检测方法及系统")
        result = rule.check(patent, request)
        assert result.passed

    def test_passes_no_claims(self):
        from src.formality.rules.description import SubjectMatterInTitleRule
        from src.formality.models import PatentApplication, RequestForm
        rule = SubjectMatterInTitleRule()
        patent = PatentApplication()
        patent.sections["claims"] = type("Sec", (), {"text": "", "page_range": (0, 0)})()
        request = RequestForm(invention_title="一种检测方法")
        result = rule.check(patent, request)
        assert result.passed
