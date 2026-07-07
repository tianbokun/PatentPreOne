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
        elif ext == ".xml":
            return BaseParser._extract_xml(filepath)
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
                return r.stdout.replace('\r\n', '\n').replace('\r', '\n')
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
                return r.stdout.replace('\r\n', '\n').replace('\r', '\n')
        except Exception:
            pass

        # Fallback: olefile-based UTF-16LE block extraction
        try:
            import olefile
            ole = olefile.OleFileIO(filepath)
            if ole.exists("WordDocument"):
                data = ole.openstream("WordDocument").read()
                decoded = data.decode('utf-16-le', errors='replace')
                blocks = []
                current = []
                for ch in decoded:
                    cp = ord(ch)
                    valid = (0x4E00 <= cp <= 0x9FFF or 0x3000 <= cp <= 0x303F or
                             0xFF00 <= cp <= 0xFFEF or 0x20 <= cp <= 0x7E or
                             cp in (0x0D, 0x0A, 0x09, 0x00A0) or ch.isdigit())
                    if valid:
                        current.append(ch)
                    else:
                        if len(current) >= 20:
                            blocks.append(''.join(current))
                        current = []
                if len(current) >= 20:
                    blocks.append(''.join(current))
                for b in blocks:
                    cjk = sum(1 for c in b if '\u4e00' <= c <= '\u9fff')
                    if cjk / max(len(b), 1) >= 0.2 and len(b) >= 10:
                        pieces.append(b)
            ole.close()
            if pieces:
                return "\n".join(pieces).replace('\r\n', '\n').replace('\r', '\n')
        except Exception:
            pass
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
            cjk = sum(1 for c in best_text if '\u4e00' <= c <= '\u9fff')
            if cjk / max(len(best_text), 1) > 0.01:
                return best_text.replace('\r\n', '\n').replace('\r', '\n')

        raise ValueError(
            f"无法提取 .doc 文件内容: {os.path.basename(filepath)}。"
            f"请安装 antiword (apt install antiword) 或将文件另存为 .docx。"
        )

    @staticmethod
    def _extract_txt(filepath: str) -> str:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    @staticmethod
    def _extract_xml(filepath: str) -> str:
        import xml.etree.ElementTree as ET
        tree = ET.parse(filepath)
        root = tree.getroot()

        # Check if this is a claims XML with <claim num="N"> elements
        claims = root.findall('.//claim')
        if claims:
            numbered = []
            for claim in claims:
                num = claim.get('num', '')
                texts = []
                for ct in claim.iter('claim-text'):
                    if ct.text and ct.text.strip():
                        texts.append(ct.text.strip())
                if texts:
                    numbered.append(f"{num}. {' '.join(texts)}")
            if numbered:
                return '\n'.join(numbered)

        texts = []
        for elem in root.iter():
            if elem.text and elem.text.strip():
                texts.append(elem.text.strip())
            if elem.tail and elem.tail.strip():
                texts.append(elem.tail.strip())
        return "\n".join(texts)
