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

        # Fallback: olefile-based extraction via UTF-16LE text-run scanning
        olefile_succeeded = False
        try:
            import olefile
            ole = olefile.OleFileIO(filepath)
            if ole.exists("WordDocument"):
                data = ole.openstream("WordDocument").read()
                text_runs = []
                i = 0
                while i < len(data) - 1:
                    lo = data[i]
                    hi = data[i + 1]
                    if lo == 0 and hi == 0:
                        i += 2
                        continue
                    is_chinese = 0x4E00 <= (hi << 8 | lo) <= 0x9FFF
                    is_ascii = 0x20 <= lo <= 0x7E and hi == 0x00
                    is_cjk_punct = 0x3000 <= (hi << 8 | lo) <= 0x303F or \
                                    0xFF00 <= (hi << 8 | lo) <= 0xFFEF
                    if is_chinese or is_ascii or is_cjk_punct:
                        start = i
                        while i < len(data) - 1:
                            lo2 = data[i]
                            hi2 = data[i + 1]
                            c = hi2 << 8 | lo2
                            valid = 0x4E00 <= c <= 0x9FFF or \
                                    0x20 <= lo2 <= 0x7E and hi2 == 0x00 or \
                                    0x3000 <= c <= 0x303F or \
                                    0xFF00 <= c <= 0xFFEF or \
                                    c in (0x0D, 0x0A, 0x09)
                            if not valid:
                                break
                            i += 2
                        run_len = (i - start) // 2
                        if run_len >= 3:
                            raw = data[start:i]
                            try:
                                text = raw.decode("utf-16-le")
                                text_runs.append(text)
                            except Exception:
                                pass
                        continue
                    i += 2
                clean_runs = []
                for run in text_runs:
                    ascii_alpha = sum(1 for c in run if 'A' <= c <= 'Z' or 'a' <= c <= 'z')
                    cjk_count = sum(1 for c in run if '\u4e00' <= c <= '\u9fff')
                    total = len(run)
                    if total > 0 and cjk_count > 0 and ascii_alpha / cjk_count > 0.3:
                        continue
                    clean_runs.append(run)
                if clean_runs:
                    result = "".join(clean_runs).strip()
                    chars = list(result)
                    cleaned = []
                    for i, ch in enumerate(chars):
                        if '\u4e00' <= ch <= '\u9fff':
                            prev_cjk = i > 0 and (
                                '\u4e00' <= chars[i-1] <= '\u9fff' or
                                '\u3000' <= chars[i-1] <= '\u303f' or
                                '\uff00' <= chars[i-1] <= '\uffef'
                            )
                            next_cjk = i < len(chars)-1 and (
                                '\u4e00' <= chars[i+1] <= '\u9fff' or
                                '\u3000' <= chars[i+1] <= '\u303f' or
                                '\uff00' <= chars[i+1] <= '\uffef'
                            )
                            next_digit = i < len(chars)-1 and chars[i+1].isdigit()
                            if not prev_cjk and not next_cjk and not next_digit:
                                continue
                        cleaned.append(ch)
                    result = ''.join(cleaned).strip()
                    cjk_ratio = sum(1 for c in result if '\u4e00' <= c <= '\u9fff') / max(len(result), 1)
                    olefile_succeeded = True
                    if len(result) >= 10 and cjk_ratio > 0.1:
                        pieces.append(result)
            ole.close()
            if pieces:
                return "\n".join(pieces)
        except Exception:
            pass

        # Last resort: scan file for printable sequences with encoding detection
        if olefile_succeeded:
            raise ValueError(
                f"无法提取 .doc 文件内容: {os.path.basename(filepath)}。"
                f"请安装 antiword (apt install antiword) 或将文件另存为 .docx。"
            )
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
