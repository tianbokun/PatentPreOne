from __future__ import annotations
import re

# 章节标题集合（独立成段，不合并到上一段）
SECTION_TITLES = frozenset({
    "技术领域", "背景技术", "发明内容", "附图说明",
    "具体实施方式", "权利要求书", "说明书摘要", "说明书",
})

# 页眉噪声行：纯数字、日期、单字符
_HEADER_NUM = re.compile(r'^\d+$')
_HEADER_DATE = re.compile(r'^\d{4}\.\d{2}$')
_HEADER_SINGLE = re.compile(r'^[\d\s.、．]+$')

# 段落起始标记
_RE_PARAGRAPH_NUM = re.compile(r'^\[\d{4}\]')       # [0001]
_RE_CLAIM_NUM = re.compile(r'^\d+\s*[.、．]')        # 1.  1、 1．
_RE_TITLE = re.compile(r'^(技术领域|背景技术|发明内容|附图说明|具体实施方式|权利要求书|说明书摘要|说明书)')


def reflow_paragraphs(text: str) -> str:
    lines = text.split('\n')
    paragraphs: list[str] = []
    current: list[str] = []

    def _flush():
        if current:
            para = ''.join(current).strip()
            if para:
                paragraphs.append(para)
            current.clear()

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            _flush()
            continue

        # 剔除页眉噪声行
        if _HEADER_NUM.match(line) or _HEADER_DATE.match(line) or _HEADER_SINGLE.match(line):
            _flush()
            continue

        # 段落起始标记 → 新段落
        if _RE_PARAGRAPH_NUM.match(line) or _RE_CLAIM_NUM.match(line) or _RE_TITLE.match(line):
            _flush()

        current.append(line)

    _flush()
    return '\n'.join(paragraphs)
