from __future__ import annotations
import re
from typing import Optional

from .models import PatentApplication, SectionText, ExtractedImage, RequestForm, ApplicantInfo

SECTION_HEADERS = {
    "request_form": [
        "发明专利请求书",
        "发 明 专 利 请 求 书",
    ],
    "exam_request": [
        "实质审查请求书",
        "实 质 审 查 请 求 书",
    ],
    "abstract": [
        "说明书摘要",
        "摘  要",
    ],
    "claims": [
        "权利要求书",
        "权 利 要 求 书",
    ],
    "drawings": [
        "说明书附图",
        "说 明 书 附 图",
    ],
    "description": [
        "说  明  书",
        "说明书",
    ],
}
SECTION_ORDER = ["request_form", "description", "claims", "abstract", "drawings", "exam_request"]


def extract_from_pdf(pdf_path: str) -> PatentApplication:
    import fitz
    doc = fitz.open(pdf_path)
    patent = PatentApplication()
    pages_text = []
    for page_num, page in enumerate(doc):
        text = page.get_text("text").strip()
        pages_text.append((page_num, text))
    patent.raw_text = "\n".join(t for _, t in pages_text)
    patent._pages_text = pages_text
    _split_sections(patent, pages_text)
    _extract_images(patent, doc)
    doc.close()
    return patent


def _normalize_ws(s: str) -> str:
    return re.sub(r'\s+', '', s)


def _identify_page_section(page_text: str) -> Optional[str]:
    """Check the first few lines of a page against known section headers."""
    for line in page_text.split("\n")[:3]:
        line_flat = _normalize_ws(line.strip())
        if not line_flat:
            continue
        for sec_id, headers in SECTION_HEADERS.items():
            for h in headers:
                if _normalize_ws(h) == line_flat:
                    return sec_id
    return None


def _find_matched_header(page_text: str, sec_id: str) -> str:
    """Return the exact header string that was matched for this section."""
    for line in page_text.split("\n")[:3]:
        line_flat = _normalize_ws(line.strip())
        if not line_flat:
            continue
        for h in SECTION_HEADERS.get(sec_id, []):
            if _normalize_ws(h) == line_flat:
                return h
    return SECTION_HEADERS[sec_id][0]


def _split_sections(patent: PatentApplication, pages_text: list[tuple[int, str]]):
    full_text = "\n".join(t for _, t in pages_text)

    # Step 1: Identify section for each page by its header line
    page_secs = []
    for page_num, text in pages_text:
        sec_id = _identify_page_section(text)
        page_secs.append(sec_id)

    recognized = sum(1 for s in page_secs if s is not None)
    # Fallback if too few pages have recognizable headers
    if recognized < max(2, len(pages_text) * 0.3):
        _split_sections_fallback(patent, pages_text, full_text)
        return

    # Step 2: Fill unrecognized pages with the last known section
    last_sec = None
    for i in range(len(page_secs)):
        if page_secs[i] is not None:
            last_sec = page_secs[i]
        else:
            page_secs[i] = last_sec

    # Step 3: Group consecutive pages into sections
    sections_data = []
    i = 0
    while i < len(page_secs):
        sec_id = page_secs[i]
        if sec_id is None:
            i += 1
            continue
        start = i
        while i < len(page_secs) and page_secs[i] == sec_id:
            i += 1
        end = i - 1
        sections_data.append((sec_id, start, end))

    # Step 4: Build SectionText for each section
    for sec_id, start_p, end_p in sections_data:
        header = _find_matched_header(pages_text[start_p][1], sec_id)
        texts = [t for _, t in pages_text[start_p:end_p + 1]]
        section_text = "\n".join(texts).strip()
        patent.sections[sec_id] = SectionText(header, section_text, (start_p, end_p))


def _split_sections_fallback(patent: PatentApplication, pages_text: list[tuple[int, str]], full_text: str):
    """Fallback: search for section headers in the full text (old algorithm)."""
    # Build character-to-page mapping
    char_to_page = []
    for page_num, text in pages_text:
        char_to_page.extend([page_num] * (len(text) + 1))

    all_headers = [h for hs in SECTION_HEADERS.values() for h in hs]
    boundaries = []
    for sec_id, headers in SECTION_HEADERS.items():
        for h in headers:
            longer = [ah for ah in all_headers if ah != h and len(ah) > len(h)]
            idx = _find_header_in_text(full_text, h, longer)
            if idx >= 0:
                boundaries.append((idx, sec_id, h))
                break
    if not boundaries:
        patent.sections["full_text"] = SectionText("全文", full_text, (0, len(pages_text) - 1))
        return
    boundaries.sort()
    for i, (char_idx, sec_id, header) in enumerate(boundaries):
        next_char = boundaries[i + 1][0] if i + 1 < len(boundaries) else len(full_text)
        section_text = full_text[char_idx + len(header):next_char].strip()
        start_page = char_to_page[char_idx] if char_idx < len(char_to_page) else 0
        end_page = char_to_page[next_char - 1] if next_char - 1 < len(char_to_page) and next_char > 0 else len(pages_text) - 1
        patent.sections[sec_id] = SectionText(header, section_text, (start_page, end_page))


def _find_header_in_text(full_text: str, header: str, longer_headers: list[str]) -> int:
    idx = 0
    while True:
        idx = full_text.find(header, idx)
        if idx < 0:
            return -1
        for lh in longer_headers:
            if full_text[idx:idx + len(lh)] == lh:
                idx += len(header)
                break
        else:
            return idx


def _extract_images(patent: PatentApplication, doc):
    drawings_sec = patent.sections.get("drawings")
    drawings_page_range = drawings_sec.page_range if drawings_sec else (0, len(doc) - 1)
    for page_num in range(drawings_page_range[0], drawings_page_range[1] + 1):
        page = doc[page_num]
        for img_idx, img_info in enumerate(page.get_images(full=True)):
            xref = img_info[0]
            base = doc.extract_image(xref)
            if base:
                w, h = base["width"], base["height"]
                patent.images.append(ExtractedImage(
                    page=page_num,
                    index=img_idx,
                    width=w,
                    height=h,
                    data=base["image"],
                    label=f"图{len(patent.images) + 1}",
                ))


def parse_request_form(text: str) -> RequestForm:
    form = RequestForm()
    if not text:
        return form
    form.invention_title = _extract_field(text, ["发明名称", "发明创造名称"])
    form.inventors = _extract_inventors(text)
    form.contact_person = _extract_field(text, ["联系人姓名"])
    form.contact_address = _extract_field(text, ["联系地址", "联系人地址"])
    form.has_agent = bool(_extract_field(text, ["专利代理机构", "代理机构名称"]))
    form.agent_name = _extract_field(text, ["专利代理机构", "代理机构名称"])
    form.agent_code = _extract_field(text, ["代理机构代码", "机构代码"])
    form.agent_doc_no = _extract_field(text, ["代理师资格证号", "资格证号", "代理人资格证号"])
    form.abstract_drawing_fig = _extract_fig_field(text, ["摘要附图", "指定摘要附图"])
    form.novelty_grace_period = bool(re.search(r'(不丧失新颖性宽限期|宽限期).*?[✓✔☑勾选]', text))
    app_name = _extract_field(text, ["申请人名称", "申请人姓名"])
    app_addr = _extract_field(text, ["申请人地址", "地址"])
    app_zip = _extract_field(text, ["申请人邮编", "邮政编码", "邮编"])
    app_ccode = _extract_field(text, ["统一社会信用代码", "社会信用代码", "组织机构代码"])
    form.applicant = ApplicantInfo(
        name=app_name or "",
        address=app_addr or "",
        zip_code=app_zip or "",
        credit_code=app_ccode or "",
    )
    return form


def _extract_field(text: str, labels: list[str]) -> str:
    for label in labels:
        patterns = [
            rf'{re.escape(label)}\s*[:：]\s*([^\n\r]+)',
            rf'{re.escape(label)}\s+([^\n\r]+)',
            rf'{re.escape(label)}[：:\s]*([^\n\r]{{2,80}})',
        ]
        for pat in patterns:
            m = re.search(pat, text)
            if m:
                val = m.group(1).strip()
                val = re.sub(r'\s+', '', val)
                if len(val) >= 1:
                    return val
    return ""


def _extract_fig_field(text: str, labels: list[str]) -> str:
    """Extract figure number from a descriptive field like '指定图2为摘要附图'."""
    val = _extract_field(text, labels)
    if not val:
        return val
    m = re.search(r'图\s*(\d+[a-zA-Z]?)', val)
    if m:
        return "图" + m.group(1)
    return val


def _extract_inventors(text: str) -> list[dict]:
    inventors = []
    lines = text.split("\n")
    in_section = False
    for i, line in enumerate(lines):
        if re.search(r'发明(人|者)', line):
            in_section = True
        if in_section:
            stripped = line.strip()
            m = re.search(r'(\d+)[.、．]\s*(.+?)(?:\s+(\d{17}[\dXx]))?$', stripped)
            if m:
                inv = {"name": m.group(2).strip(), "id_number": m.group(3) or ""}
                inventors.append(inv)
                continue
            if re.match(r'^\s*\d+\s', stripped):
                inv = {"name": stripped, "id_number": ""}
                inventors.append(inv)
                continue
            if inventors and stripped and not re.search(r'(申请(人|者)|代理|联系|地址|邮编|电话)', stripped):
                inv = {"name": stripped, "id_number": ""}
                inventors.append(inv)
            if re.search(r'申请(人|者)', line):
                break
    if not inventors:
        names = re.findall(r'发明(?:人|者)[：:\s]*([^\n\r]{2,30}?)[；;]', text)
        for n in names:
            inventors.append({"name": n.strip(), "id_number": ""})
    return inventors


ZIP_PROVINCE_MAP = {
    "10": "北京市", "11": "北京市", "200": "上海市", "201": "上海市",
    "30": "天津市", "31": "天津市", "40": "重庆市", "41": "重庆市",
    "500": "重庆市", "51": "广东省", "52": "广东省",
    "710": "陕西省", "712": "陕西省",
    "100": "北京市", "102": "北京市",
    "200001": "上海市", "200040": "上海市",
}


def parse_drawing_labels(text: str) -> list[str]:
    figs = re.findall(r'图\s*(\d+[a-zA-Z]?(?:\s*[-—]\s*\d+[a-zA-Z]?)?)', text)
    seen = set()
    result = []
    for f in figs:
        f_clean = f.replace(" ", "")
        if f_clean not in seen:
            seen.add(f_clean)
            result.append(f_clean)
    return result


def extract_figure_refs(text: str) -> set[str]:
    """Extract all figure references like 图1, 图2a, 图1-3 etc from text."""
    refs = set()
    for m in re.finditer(r'图\s*(\d+[a-zA-Z]?(?:\s*[-—~]\s*\d+[a-zA-Z]?)?)', text):
        raw = m.group(1).replace(" ", "")
        if "-" in raw or "—" in raw or "~" in raw:
            parts = re.split(r'[-—~]', raw)
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                start, end = int(parts[0]), int(parts[1])
                for n in range(start, end + 1):
                    refs.add(f"图{n}")
        else:
            refs.add(f"图{raw}")
    return refs


def extract_table_refs(text: str) -> set[str]:
    refs = set()
    for m in re.finditer(r'表\s*(\d+[a-zA-Z]?)', text):
        refs.add(f"表{m.group(1)}")
    return refs


def render_pdf_pages_html(pdf_path: str, scale: float = 1.5, issues: list[dict] = None) -> str:
    """Render PDF pages as images in HTML for side-by-side viewer.
    If issues (list of dicts with 'page' and 'original') is given,
    draw semi-transparent yellow highlight on matched text.
    """
    import fitz, base64, io
    doc = fitz.open(pdf_path)

    # Group issue text by page number
    page_texts = {}
    if issues:
        for iss in issues:
            p = iss.get("page", 1)
            text = iss.get("original", "")
            if text:
                page_texts.setdefault(p, []).append(text)

    parts = ["<div style='display:flex;flex-direction:column;gap:8px;padding:8px;'>"]
    for page_num in range(len(doc)):
        page = doc[page_num]
        page_no = page_num + 1

        # Add semi-transparent highlight annotations before rendering
        annots_to_remove = []
        if page_no in page_texts:
            for text in page_texts[page_no]:
                rects = page.search_for(text)
                for rect in rects:
                    annot = page.add_highlight_annot(rect)
                    annots_to_remove.append(annot)

        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat)

        # Remove temp annotations (don't modify original PDF)
        for a in annots_to_remove:
            page.delete_annot(a)

        img_bytes = pix.tobytes("png")
        b64 = base64.b64encode(img_bytes).decode("utf-8")
        parts.append(
            f"<div id='formality-page-{page_no}' data-page='{page_no}' "
            f"style='margin-bottom:8px;box-shadow:0 2px 8px rgba(0,0,0,0.15);border-radius:4px;'>"
            f"<div style='text-align:center;font-size:12px;color:#666;padding:4px;background:#f5f5f5;'>"
            f"第 {page_no} 页</div>"
            f"<img src='data:image/png;base64,{b64}' style='width:100%;display:block;'/>"
            f"</div>"
        )
    parts.append("</div>")
    doc.close()
    return "\n".join(parts)
