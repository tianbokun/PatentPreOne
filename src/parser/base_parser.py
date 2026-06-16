import os
import re


class BaseParser:
    @staticmethod
    def extract_text(filepath: str, ext: str) -> str:
        if ext == ".pdf":
            return BaseParser._extract_pdf(filepath)
        elif ext == ".docx":
            return BaseParser._extract_docx(filepath)
        elif ext == ".doc":
            return BaseParser._extract_doc(filepath)
        elif ext == ".txt":
            return BaseParser._extract_txt(filepath)
        else:
            raise ValueError(f"不支持的文件格式: {ext}")

    @staticmethod
    def _extract_pdf(filepath: str) -> str:
        import pdfplumber
        texts = []
        with pdfplumber.open(filepath) as pdf:
            for page in pdf.pages:
                t = page.extract_text()
                if t and t.strip():
                    texts.append(t.strip())
        return "\n".join(texts)

    @staticmethod
    def _extract_docx(filepath: str) -> str:
        from docx import Document
        doc = Document(filepath)
        return "\n".join(p.text for p in doc.paragraphs)

    @staticmethod
    def _extract_doc(filepath: str) -> str:
        pieces = []

        # Try antiword (command-line tool, best quality)
        try:
            import subprocess
            r = subprocess.run(
                ["antiword", filepath],
                capture_output=True, text=True, timeout=30,
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout
        except Exception:
            pass

        # Try catdoc
        try:
            import subprocess
            r = subprocess.run(
                ["catdoc", filepath],
                capture_output=True, text=True, timeout=30,
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout
        except Exception:
            pass

        # Fallback: olefile-based extraction for Word Binary Format
        try:
            import olefile
            import chardet
            ole = olefile.OleFileIO(filepath)
            if ole.exists("WordDocument"):
                data = ole.openstream("WordDocument").read()
                detected = chardet.detect(data)
                priority = ["utf-16-le", detected.get("encoding"), "gbk", "gb18030", "utf-8"]
                seen = set()
                best_text, best_repl = "", float("inf")
                for enc in priority:
                    if not enc or enc in seen:
                        continue
                    seen.add(enc)
                    try:
                        text = data.decode(enc, errors="replace")
                        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
                        text = re.sub(r"\s+", " ", text).strip()
                        repl = text.count("\ufffd")
                        if repl < best_repl and len(text) > 50:
                            best_text, best_repl = text, repl
                    except Exception:
                        pass
                if best_text:
                    pieces.append(best_text)
            ole.close()
            if pieces:
                return "\n".join(pieces)
        except Exception:
            pass

        # Last resort: scan file for printable sequences with encoding detection
        import chardet
        with open(filepath, "rb") as f:
            raw = f.read()
        printable = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", b"", raw)
        detected = chardet.detect(printable)
        priority = [detected.get("encoding"), "gbk", "gb18030", "utf-8", "latin-1"]
        seen = set()
        best_text, best_repl = "", float("inf")
        for enc in priority:
            if not enc or enc in seen:
                continue
            seen.add(enc)
            try:
                text = printable.decode(enc, errors="replace")
                text = re.sub(r"\s+", " ", text).strip()
                repl = text.count("\ufffd")
                if repl < best_repl and len(text) > 50:
                    best_text, best_repl = text, repl
            except Exception:
                pass
        if best_text:
            return best_text

        raise ValueError(
            f"无法提取 .doc 文件内容: {os.path.basename(filepath)}。"
            f"请安装 antiword (apt install antiword) 或将文件另存为 .docx。"
        )

    @staticmethod
    def _extract_txt(filepath: str) -> str:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
