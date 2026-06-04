class BaseParser:
    @staticmethod
    def extract_text(filepath: str, ext: str) -> str:
        if ext == ".pdf":
            return BaseParser._extract_pdf(filepath)
        elif ext == ".docx":
            return BaseParser._extract_docx(filepath)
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
    def _extract_txt(filepath: str) -> str:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
