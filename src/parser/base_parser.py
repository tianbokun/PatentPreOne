import os
import re
import struct


def _is_utf8_as_cp_mojibake(text: str) -> bool:
    """检测 UTF-8 字节被误按 cp1251/cp1252 解码产生的乱码。

    catdoc 对非 OLE2 文件可能以 rc=0 返回乱码（西里尔/拉丁扩展
    字符密集且几乎不含中文）。此类文本不可信，交给后续提取链。
    """
    if not text:
        return False
    bad = sum(
        1 for c in text
        if 0x0400 <= ord(c) <= 0x04FF or 0x00C0 <= ord(c) <= 0x00FF)
    cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    return bad > 0 and bad > cjk


def _remove_isolated_cjk(text: str, window: int = 3) -> str:
    """删除两侧为空格、且两侧邻近都没有标记字符的孤立 CJK 字符。

    内嵌二进制（图片/OLE）的字节解码后常产生被空格隔开的孤立 CJK 字符
    （如 "佨 佨 开 摧"）。真实混合中英文正文里的单 CJK 连词两侧通常
    紧邻标记字符（ASCII 数字/符号或中文标点），如 "20% 且 (R3" 的 "且"、
    "，且 R3" 的 "且"，需要保留。因此仅当孤立 CJK 两侧 window 内都有
    标记字符时才保留，否则按内嵌二进制残余剔除。标记字符指非空格、
    非换行、非 CJK 字（\u4e00-\u9fff）的字符。
    """
    chars = list(text)
    n = len(chars)

    def has_marker(j_range) -> bool:
        for j in j_range:
            cj = chars[j]
            if cj not in ' \n\t' and not ('\u4e00' <= cj <= '\u9fff'):
                return True
        return False

    keep = [True] * n
    for i, c in enumerate(chars):
        if not ('\u4e00' <= c <= '\u9fff'):
            continue
        if i > 0 and chars[i - 1] != ' ':
            continue
        if i + 1 < n and chars[i + 1] != ' ':
            continue
        left_ok = has_marker(range(max(0, i - window), i))
        right_ok = has_marker(range(i + 1, min(n, i + window + 1)))
        if not (left_ok and right_ok):
            keep[i] = False
    return ''.join(c for c, k in zip(chars, keep) if k)


def _sanitize_doc_text(text: str) -> str:
    """清洗 catdoc 等外部工具的输出。

    删除西里尔/拉丁扩展乱码字符（catdoc 对 .doc 二进制数据的误译），
    并丢弃无中文的乱码行（如 "я·ѓЦS(u7b;NВ‰" 整行）。
    """
    text = ''.join(
        c for c in text
        if not (0x0400 <= ord(c) <= 0x04FF or 0x00C0 <= ord(c) <= 0x00FF))
    lines = []
    for ln in text.split('\n'):
        s = ln.strip()
        if not s:
            lines.append('')
            continue
        cjk = sum(1 for c in s if '\u4e00' <= c <= '\u9fff')
        if cjk or len(s) <= 3:
            lines.append(ln)
    return '\n'.join(lines)


class BaseParser:
    @staticmethod
    def extract_text(filepath: str, ext: str) -> str:
        if ext == ".pdf":
            return BaseParser._extract_pdf(filepath)
        elif ext == ".docx":
            return BaseParser._extract_docx(filepath)
        elif ext == ".doc" or ext == ".wps":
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
        # Try antiword (command-line tool, best quality)
        try:
            import subprocess
            r = subprocess.run(
                ["antiword", filepath],
                capture_output=True, text=True, timeout=30,
            )
            if r.returncode == 0 and r.stdout.strip():
                out = r.stdout.replace('\r\n', '\n').replace('\r', '\n')
                if not _is_utf8_as_cp_mojibake(out):
                    return out
        except Exception:
            pass

        # olefile-based extraction.
        # WordDocument 流中正文从 FIB 头 fcMin 偏移开始、到 fcMac 结束（Word 97-2003
        # .doc 的固定布局）。直接按该字节区间解码 UTF-16LE 得到完整正文。区间内仍可能
        # 混入内嵌对象（图片/OLE）的二进制数据，其字节解码后多为异体文字（阿拉伯文、
        # 天城文、泰米尔文、埃塞俄比亚文、私用区等）或孤立的生僻 CJK 字符（被空格
        # 隔开），而真实正文是连续的中文/英文。据此做两层清洗：
        #   1) 字符过滤：只保留 CJK/ASCII/常用中文标点，其余替换为空格；
        #   2) 孤立 CJK 剔除：删除两侧为空格、且两侧邻近均无标记字符的孤立
        #      CJK 字符（内嵌二进制残余，如 "佨 佨 开 摧"），保留两侧有标记
        #      字符的合法单字连词（如 "20% 且 (R3" 中的 "且"）。
        # 注意：该路径是 Windows exe（无 antiword/catdoc）的唯一提取途径，
        # 故优先于 catdoc，保证各平台提取结果一致。
        try:
            import olefile
            ole = olefile.OleFileIO(filepath)
            if ole.exists("WordDocument"):
                data = ole.openstream("WordDocument").read()
                if len(data) >= 0x20:
                    fc_min = struct.unpack('<I', data[0x18:0x1C])[0]
                    fc_mac = struct.unpack('<I', data[0x1C:0x20])[0]
                    fc_mac = min(fc_mac, len(data))
                    if 0 < fc_min < fc_mac:
                        dec = data[fc_min:fc_mac].decode(
                            'utf-16-le', errors='replace')
                        chars = []
                        for c in dec:
                            o = ord(c)
                            if c == '\n' or c == '\r':
                                chars.append('\n')
                            elif '\u4e00' <= c <= '\u9fff':
                                chars.append(c)
                            elif 32 <= o < 127:
                                chars.append(c)
                            elif (c in '，。；：？！、（）【】《》“”‘’—…·％×≈≤≥\xa0'
                                  or c in 'μ℃±−×÷№'
                                  or 0xFF01 <= o <= 0xFF60):
                                chars.append(c)
                            else:
                                chars.append(' ')
                        text = ''.join(chars)
                        text = text.replace('\x00', '').replace('\r', '\n')
                        text = re.sub(r'[ \t]+', ' ', text)
                        text = _remove_isolated_cjk(text)
                        text = re.sub(r'[ \t]+', ' ', text)
                        text = re.sub(r' *\n *', '\n', text)
                        text = re.sub(r'\n{3,}', '\n\n', text).strip()
                        if text:
                            return text
            ole.close()
        except Exception:
            pass

        # Try catdoc (quality varies; used as a later fallback)
        try:
            import subprocess
            r = subprocess.run(
                ["catdoc", filepath],
                capture_output=True, text=True, timeout=30,
            )
            if r.returncode == 0 and r.stdout.strip():
                out = r.stdout.replace('\r\n', '\n').replace('\r', '\n')
                if not _is_utf8_as_cp_mojibake(out):
                    return _sanitize_doc_text(out)
        except Exception:
            pass
        import chardet
        with open(filepath, "rb") as f:
            raw = f.read()
        # 只剔除无害控制字节：保留 \n 与 UTF-8 多字节序列的续字节(0x80-0xBF)
        printable = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", b"", raw)
        detected = chardet.detect(printable)
        priority = [detected.get("encoding"), "gbk", "gb18030", "utf-8",
                    "latin-1"]
        seen = set()
        best_text, best_score = "", -1.0
        for enc in priority:
            if not enc or enc in seen:
                continue
            seen.add(enc)
            try:
                text = printable.decode(enc, errors="replace")
                text = text.replace('\r\n', '\n').replace('\r', '\n')
                text = re.sub(r"[ \t\f\v]+", " ", text)
                text = re.sub(r"\n{3,}", "\n\n", text).strip()
                repl = text.count("\ufffd")
                if len(text) < 10:
                    continue
                cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
                # 私用区字符(Gb18030 错解 UTF-8 的特征)重罚
                pua = sum(1 for c in text if 0xE000 <= ord(c) <= 0xF8FF)
                score = cjk - 2 * repl - 10 * pua
                if score > best_score:
                    best_score, best_text = score, text
            except Exception:
                pass
        if best_text:
            cjk = sum(1 for c in best_text if '\u4e00' <= c <= '\u9fff')
            if cjk / max(len(best_text), 1) > 0.01:
                return best_text

        raise ValueError(
            f"无法提取 .doc/.wps 文件内容: {os.path.basename(filepath)}。"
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
