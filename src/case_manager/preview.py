from __future__ import annotations

import os
from typing import Optional

from src.parser.base_parser import BaseParser

_WORD_EXTENSIONS = {".doc", ".docx", ".wps"}


def preview_doc(file_path: str) -> Optional[str]:
    """将 Word 文件转换为 HTML 预览。"""
    if not os.path.exists(file_path):
        return f"<p style='color:red'>文件不存在: {file_path}</p>"
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".docx":
        return _preview_docx(file_path)
    elif ext in (".doc", ".wps"):
        return _preview_doc(file_path, ext)
    else:
        return f"<p style='color:red'>不支持的 Word 格式: {ext}</p>"


def _preview_docx(file_path: str) -> str:
    try:
        import mammoth
        with open(file_path, "rb") as f:
            result = mammoth.convert_to_html(f)
            html = result.value
            if not html.strip():
                return "<p><em>（文档为空）</em></p>"
            return f'<div class="docx-preview" style="padding:12px;font-family:sans-serif;line-height:1.6">{html}</div>'
    except ImportError:
        return "<p style='color:orange'>⚠️ 需要安装 mammoth 库：pip install mammoth</p>"
    except Exception as e:
        return f"<p style='color:red'>预览出错: {e}</p>"


def _preview_doc(file_path: str, ext: str = ".doc") -> str:
    try:
        text = BaseParser.extract_text(file_path, ext)
        if not text.strip():
            return "<p><em>（文档为空）</em></p>"
        escaped = (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        return f'<pre style="white-space:pre-wrap;word-wrap:break-word;max-height:600px;overflow-y:auto;padding:12px;background:#f5f5f5;border:1px solid #ddd;border-radius:4px;font-size:14px">{escaped}</pre>'
    except Exception as e:
        return f"<p style='color:red'>预览 {ext} 出错: {e}</p>"


def preview_pdf(file_path: str) -> str:
    """将 PDF 文件转换为 HTML 预览（复用现有渲染函数）。"""
    if not os.path.exists(file_path):
        return f"<p style='color:red'>文件不存在: {file_path}</p>"
    try:
        from src.formality.pdf_extractor import render_pdf_pages_html
        return render_pdf_pages_html(file_path)
    except ImportError:
        return "<p style='color:orange'>⚠️ PDF 渲染模块不可用</p>"
    except Exception as e:
        return f"<p style='color:red'>预览 PDF 出错: {e}</p>"
