## src/proofreading/merge.py
#
# 结果合并与归一化
#
# 功能:
#   1. 按问题类型分类
#   2. 按置信度降序排列
#   3. 去重: 同一位置同一类型的只取置信度最高的
#   4. 三层结果统一标注"疑似"前缀

from __future__ import annotations
from .models import ProofreadingIssue


def merge_results(*issue_lists: list[ProofreadingIssue]) -> list[ProofreadingIssue]:
    """
    合并多层检测结果。

    去重策略:
      以 (position, issue_type) 为 key, 只保留置信度最高的一个
    排序:
      按置信度降序 (最确信的排最前面)
    输出:
      所有结果标注"疑似"前缀 (除非 confidence >= 0.95)
    """
    seen = {}
    for issues in issue_lists:
        for issue in issues:
            key = (issue.position, issue.issue_type)
            if key not in seen or issue.confidence > seen[key].confidence:
                seen[key] = issue

    result = sorted(seen.values(), key=lambda x: -x.confidence)

    # 置信度低于 0.95 的标注为"疑似"
    for issue in result:
        if issue.confidence < 0.95 and not issue.issue_type.startswith("疑似"):
            issue.issue_type = "疑似" + issue.issue_type

    return result
