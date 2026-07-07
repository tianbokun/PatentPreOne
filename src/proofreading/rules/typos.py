## src/proofreading/rules/typos.py
#
# 错字词典扩充
#
# 原理:
#   硬编码常见专利错别字/不规范用语表
#   来源: CNIPA 初审 55 条常见缺陷 + 实际案例积累
#
# 词典结构:
#   { "错误写法": "正确写法" }
#
# 检测方法:
#   全文扫描, 对每个错误写法做 re.findall
#   匹配到的结果均标记为"疑似"
#
# 注意:
#   - 词典仅覆盖高频确定错误
#   - 低覆盖率由 Layer 2 (统计模型) 和 Layer 3 (深度) 弥补
#   - 置信度 0.7 (规则+频率确信度)

from __future__ import annotations
import re
from ..models import ProofreadingIssue

# 专利领域高频错字表
# 格式: "错误写法": "正确写法"
# 来源: 初审常见缺陷 + 专利文献常见错误 (截止2026年)
COMMON_TYPOS = {
    # 权利要求相关
    "权利要术": "权利要求",
    "权力要求": "权利要求",
    "权利要球": "权利要求",
    "权力要求书": "权利要求书",

    # 实施例相关
    "实施实例": "实施例",
    "实施列": "实施例",
    "实施方法例": "实施例",
    "实施例子": "实施例",
    "实施例1-": "实施例1",

    # 发明相关
    "发明内空": "发明内容",
    "发明内蓉": "发明内容",
    "所属技术领域": "技术领域",

    # 附图相关
    "图1所是": "图1所示",
    "如图所是": "如图所示",
    "如图1所是": "如图1所示",
    "图面说明": "附图说明",

    # 其他常见错字
    "其特怔在于": "其特征在于",
    "其特正在于": "其特征在于",
    "其特征在子": "其特征在于",
    "其特在在于": "其特征在于",
    "技术方安": "技术方案",
    "技术方按": "技术方案",
    "有益效果": "有益效果",  # 正确, 保留以防误报
    "发明保扩": "发明保护",
    "保护范圈": "保护范围",
    "保护范国": "保护范围",
    "所属领城": "领域",
    "背景汶术": "背景技术",

    # 单位/标点异常 (PDF 文本层常见)
    "．": ".",     # 全角句点 (在数字中使用)
    "ｍ": "m",     # 全角字母
    "ｃ": "c",
    "ｋ": "k",
    "ｇ": "g",
    "ｗ": "w",
    "ｈ": "h",
    "ｚ": "z",
    "ｎ": "n",
}


def check_typos(text: str, section: str, page: int = 1) -> list[ProofreadingIssue]:
    """
    扫描全文, 匹配已知错字表。

    对每个匹配记录:
      - 原文 = 匹配到的错误写法
      - 建议 = 词典中的正确写法
      - 位置 = 字符偏移
      - 置信度 = 0.7 (因为词典是确定的)
    """
    issues = []
    for wrong, correct in COMMON_TYPOS.items():
        if wrong == correct:
            continue
        for m in re.finditer(re.escape(wrong), text):
            context = text[max(0, m.start() - 10):m.end() + 10]
            pos = m.start()
            issues.append(ProofreadingIssue(
                section=section,
                page=page,
                position=pos,
                original=context,
                suggested=context.replace(wrong, correct),
                issue_type="疑似错字",
                layer="rule",
                confidence=0.7,
                detail=f"「{wrong}」应为「{correct}」",
            ))
    return issues
