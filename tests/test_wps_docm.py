# -*- coding: utf-8 -*-
"""WPS 兼容包（macroEnabled 内容类型）解析、魔数路由、修复副本与
.doc 内嵌二进制生僻字簇清理的回归测试。"""
import os
import re
import zipfile

from src.parser.base_parser import (  # noqa: E402
    BaseParser,
    _remove_binary_cjk_clusters,
)

_CT_DOCX = b"application/vnd.openxmlformats-officedocument." \
           b"wordprocessingml.document.main+xml"
_CT_MACRO = b"application/vnd.ms-word.document.macroEnabled.main+xml"


def _make_docx_bytes(text, content_type=_CT_DOCX):
    from docx import Document
    import io
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    # 改写 [Content_Types].xml 的 /word/document.xml 内容类型
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as src:
        entries = {}
        for n in src.namelist():
            data = src.read(n)
            if n == "[Content_Types].xml":
                data = data.replace(_CT_DOCX, content_type)
            entries[n] = data
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for n, d in entries.items():
            dst.writestr(n, d)
    out.seek(0)
    return out.getvalue()


def _write(tmp_path, name, data):
    p = os.path.join(str(tmp_path), name)
    with open(p, "wb") as f:
        f.write(data)
    return p


class TestWpsMacroEnabled:
    def test_macro_enabled_docx_extracts(self, tmp_path):
        p = _write(tmp_path, "报告.docx",
                   _make_docx_bytes("一种基于自然语言处理的方法",
                                    content_type=_CT_MACRO))
        assert BaseParser.extract_text(p, ".docx") == \
            "一种基于自然语言处理的方法"

    def test_zip_renamed_doc_routes_via_magic(self, tmp_path):
        p = _write(tmp_path, "报告.doc",
                   _make_docx_bytes("一种基于自然语言处理的方法",
                                    content_type=_CT_MACRO))
        # 魔数嗅探应路由到 docx 解析，而非当作 OLE .doc
        assert BaseParser.extract_text(p, ".doc") == \
            "一种基于自然语言处理的方法"

    def test_bom_stripped(self, tmp_path):
        p = _write(tmp_path, "报告.docx", _make_docx_bytes("\ufeff标题"))
        assert BaseParser.extract_text(p, ".docx") == "标题"

    def test_repair_docx_output(self, tmp_path):
        p = _write(tmp_path, "报告.docx",
                   _make_docx_bytes("一种基于自然语言处理的方法",
                                    content_type=_CT_MACRO))
        dst = os.path.join(str(tmp_path), "报告_修复.docx")
        BaseParser.repair_docx(p, dst)
        from docx import Document
        doc = Document(dst)
        assert doc.paragraphs[0].text == "一种基于自然语言处理的方法"
        with zipfile.ZipFile(dst) as z:
            ct = z.read("[Content_Types].xml")
        assert _CT_DOCX in ct
        assert _CT_MACRO not in ct


class TestBinaryCjkClusterRemoval:
    JUNK = ("鹨顮漀 鹨顮 鹨顮 鹨顮 鹨顮嬀 摧溞 摧溞 ÷ 摧溞 摧溞 摧溞 摧溞 摧溞 "
            "鹨顮 鹨顮怀嬔 摧溞 摧溞")

    def test_cluster_removed_real_text_kept(self):
        text = ("0066. " + self.JUNK
                + " 根据策略逻辑有向图中的数据流转边，进行作用域绑定。")
        out = _remove_binary_cjk_clusters(text)
        assert "鹨顮漀" not in out
        assert "根据策略逻辑有向图中的数据流转边，进行作用域绑定。" in out
        assert re.search(r"0066\.\s+根据", out)

    def test_normal_text_untouched(self):
        text = ("根据所述合格量化交易策略得到实盘交易执行指令，"
                "根据实盘交易执行指令控制实盘交易账户执行自动化交易")
        assert _remove_binary_cjk_clusters(text) == text

    def test_technical_prose_untouched(self):
        text = ("通过上述三维映射控制逻辑流图中的每个逻辑节点均获得"
                "一个由横坐标纵坐标和竖坐标组成的目标空间坐标")
        assert _remove_binary_cjk_clusters(text) == text
