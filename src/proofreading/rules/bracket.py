## src/proofreading/rules/bracket.py
#
# 括号配对检查 (对应 formality 中的 DESC-11)
#
# 原理: 栈式扫描, 对以下几种括号配对校验:
#   ()  （） []  【】  {}  《》  「」
# 同时检测:
#   - 多余的关闭括号 (没有对应的开启括号)
#   - 未关闭的括号 (开启了但没有关闭)
#
# 注意:
#   - 中英文引号 " " " " ' ' 也在括号范畴内
#   - 因中文文本中引号可能跨段落, 引号检查不跨换行
#   - 置信度固定设为 0.6 (规则引擎保守)
#   - 结果均为"疑似", 供人工核验
#
# TODO:
#   - 考虑括号嵌套层级异常 (如3层以上括号嵌套可能需要简化)

from __future__ import annotations
import re
from ..models import ProofreadingIssue


def check_brackets(text: str, section: str = "说明书", page: int = 1) -> list[ProofreadingIssue]:
    """
    栈式括号配对扫描。

    pairs: 开启→关闭 映射
    遍历每个字符:
      遇到开启括号 → 入栈
      遇到关闭括号 → 检查栈顶是否匹配; 不匹配则记录"多余的关闭括号"
    遍历结束后栈中剩余的 → 记录"未关闭的括号"
    """
    pairs = {
        '(': ')', '（': '）',
        '[': ']', '【': '】',
        '{': '}', '《': '》',
        '"': '"', '"': '"',
        "'": "'", "'": "'",
        '「': '」',
    }
    close_to_open = {v: k for k, v in pairs.items()}

    stack: list[tuple[str, int]] = []  # (char, position)
    issues = []

    for i, ch in enumerate(text):
        if ch in pairs:
            stack.append((ch, i))
        elif ch in close_to_open:
            expected_open = close_to_open[ch]
            if stack and stack[-1][0] == expected_open:
                stack.pop()
            else:
                context = text[max(0, i - 15):i + 15]
                if stack:
                    top_char, top_pos = stack[-1]
                    issues.append(ProofreadingIssue(
                        section=section,
                        page=page,
                        position=i,
                        original=context,
                        suggested=context[:i - max(0, i - 15)] + pairs[expected_open] + context[len(context[:i - max(0, i - 15)]):],
                        issue_type="括号不匹配",
                        layer="rule",
                        confidence=0.6,
                        detail=f"第{i+1}字符处有关闭括号「{ch}」, 但最近的开启括号是「{top_char}」(位置{top_pos+1}), 不匹配",
                    ))
                else:
                    issues.append(ProofreadingIssue(
                        section=section,
                        page=page,
                        position=i,
                        original=context,
                        suggested=context[:i - max(0, i - 15)] + context[len(context[:i - max(0, i - 15)]):],
                        issue_type="多余的关闭括号",
                        layer="rule",
                        confidence=0.6,
                        detail=f"第{i+1}字符处有多余的关闭括号「{ch}」, 没有对应的开启括号",
                    ))

    for ch, pos in stack:
        context = text[max(0, pos - 15):pos + 15]
        issues.append(ProofreadingIssue(
            section=section,
            page=page,
            position=pos,
            original=context,
            suggested=context + pairs[ch],
            issue_type="未关闭的括号",
            layer="rule",
            confidence=0.6,
            detail=f"第{pos+1}字符处开启了括号「{ch}」但未关闭",
        ))

    return issues
