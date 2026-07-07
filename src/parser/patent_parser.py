from __future__ import annotations
import os
import re
from dataclasses import dataclass, field
from typing import Optional

from .base_parser import BaseParser


@dataclass
class PatentDocument:
    filename: str
    title: str = ""
    abstract: str = ""
    claims: str = ""
    description: str = ""
    description_full: str = ""
    raw_text: str = ""

    def summary(self) -> str:
        parts = []
        if self.title:
            parts.append(f"发明名称: {self.title}")
        if self.abstract:
            parts.append(f"摘要: {self.abstract[:200]}")
        if self.claims:
            parts.append(f"权利要求书 ({len(self.claims)}字)")
        if self.description:
            parts.append(f"说明书 ({len(self.description)}字)")
        return "\n".join(parts)


@dataclass
class ReferenceDocument:
    filename: str
    raw_text: str
    title: str = ""
    for_novelty: bool = False
    for_inventive: bool = False


class PatentParser:
    SECTIONS = {
        "abstract": ["摘要", "ABSTRACT"],
        "claims": ["权利要求书", "权利要求", "CLAIMS"],
        "description": ["说明书", "DESCRIPTION"],
    }

    @classmethod
    def parse(cls, filepath: str) -> PatentDocument:
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"文件不存在: {filepath}")

        ext = os.path.splitext(filepath)[1].lower()
        raw_text = BaseParser.extract_text(filepath, ext)

        filename = os.path.basename(filepath)

        doc = PatentDocument(filename=filename, raw_text=raw_text)
        doc.title = cls._extract_title(raw_text)
        doc.abstract = cls._extract_section(raw_text, cls.SECTIONS["abstract"])
        doc.claims = cls._extract_section(raw_text, cls.SECTIONS["claims"])
        doc.description = cls._extract_section(raw_text, cls.SECTIONS["description"])
        doc.description_full = raw_text

        if not doc.claims and not doc.description and doc.raw_text.strip():
            doc.description = doc.raw_text

        return doc

    @classmethod
    def parse_reference(cls, filepath: str) -> ReferenceDocument:
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"文件不存在: {filepath}")

        ext = os.path.splitext(filepath)[1].lower()
        raw_text = BaseParser.extract_text(filepath, ext)
        filename = os.path.basename(filepath)

        title = cls._extract_title(raw_text)

        return ReferenceDocument(
            filename=filename,
            raw_text=raw_text,
            title=title,
        )

    FILE_TYPE_FIELD_MAP = {
        "claims": "claims",
        "description": "description",
        "abstract": "abstract",
        "request_form": None,
        "drawings": None,
        "exam_request": None,
    }

    @classmethod
    def parse_fileset(cls, files: dict[str, str]) -> PatentDocument:
        if not files:
            raise ValueError("No files provided for parse_fileset")

        doc = PatentDocument(filename="")

        for type_key, filepath in files.items():
            if not os.path.exists(filepath):
                continue
            ext = os.path.splitext(filepath)[1].lower()
            try:
                text = BaseParser.extract_text(filepath, ext)
            except Exception:
                continue
            name = os.path.basename(filepath)

            if not doc.filename:
                doc.filename = name

            if type_key == "claims":
                doc.claims = text
                doc.raw_text += f"\n\n=== 权利要求书 ===\n\n{text}"
            elif type_key == "description":
                doc.description = text
                doc.description_full = text
                if not doc.title:
                    first_line = text.split("\n")[0].strip()
                    if first_line and len(first_line) > 2:
                        doc.title = first_line
                doc.raw_text += f"\n\n=== 说明书 ===\n\n{text}"
            elif type_key == "abstract":
                doc.abstract = text
                doc.raw_text += f"\n\n=== 说明书摘要 ===\n\n{text}"
            elif type_key == "request_form":
                title = cls._extract_title(text)
                if title:
                    doc.title = title
                doc.raw_text += f"\n\n=== 发明专利请求书 ===\n\n{text}"
            elif type_key == "drawings":
                doc.raw_text += f"\n\n=== 说明书附图 ===\n\n{text}"
            elif type_key == "exam_request":
                doc.raw_text += f"\n\n=== 实质审查请求书 ===\n\n{text}"

        doc.raw_text = doc.raw_text.strip()

        if not doc.title:
            doc.title = cls._extract_title(doc.raw_text)
        if not doc.claims and not doc.description and doc.raw_text.strip():
            doc.description = doc.raw_text

        return doc

    @staticmethod
    def _extract_title(text: str) -> str:
        patterns = [
            r"(?:发明|实用新型)\s*(?:名称)?\s*[：:]\s*(.+?)(?:[\n\r]|$)",
            r"（\d{2}）\s*(.+?)(?:[\n\r]|$)",
        ]
        for pat in patterns:
            m = re.search(pat, text[:2000])
            if m:
                return m.group(1).strip()
        lines = [l.strip() for l in re.split(r"[\n\r]+", text) if l.strip() and len(l.strip()) > 5]
        for line in lines[:50]:
            if line.startswith("===") or line.startswith("---"):
                continue
            if len(line) < 60 and not re.search(r"[＝=<>+\-*/]", line):
                return line
        first = next((l.strip() for l in re.split(r"[\n\r]+", text) if l.strip()), "")
        return first[:80] if first else ""

    @staticmethod
    def _extract_section(text: str, keywords: list[str]) -> str:
        lines = text.split("\n")

        def _matches(line: str, kw_list: list[str]) -> bool:
            raw = line.strip()
            for kw in kw_list:
                if kw in raw:
                    return True
            stripped = re.sub(r"\s+", "", raw)
            for kw in kw_list:
                if kw in stripped:
                    return True
            return False

        start_idx = -1
        for i, line in enumerate(lines):
            if _matches(line, keywords):
                start_idx = i + 1
                break

        if start_idx < 0:
            return ""

        end_keywords = ["权利要求书", "说明书", "摘要", "附图说明", "具体实施方式"]
        end_idx = len(lines)
        for i in range(start_idx, len(lines)):
            raw = lines[i].strip()
            stripped = re.sub(r"\s+", "", raw)
            for kw in end_keywords:
                if kw not in keywords[0]:
                    if kw in raw or kw in stripped:
                        end_idx = i
                        break
            if end_idx < len(lines):
                break

        section = "\n".join(lines[start_idx:end_idx]).strip()
        return section
