from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ProofreadingIssue:
    """
    统一的数据模型，三层检测结果都转换为此格式。

    layer: 'rule' | 'statistical' | 'deep'
    issue_type: '括号不匹配' | '段落截断' | '疑似错字' | '疑似多字' | '疑似缺字' | ...
    confidence: 0.0 ~ 1.0 (规则规则固定 0.6, 统计 0.7-0.9, 深度 0.8-0.99)
    """
    section: str                    # 来源章节: 说明书/权利要求书/摘要
    page: int                       # 页码
    position: int                   # 在章节文本中的字符偏移
    original: str                   # 原文片段 (上下文20字)
    suggested: str                  # 修正建议
    issue_type: str                 # 问题类型
    layer: str                      # rule/statistical/deep
    confidence: float               # 置信度 0-1
    detail: str                     # 详细说明

    def to_markdown(self) -> str:
        icon = {"rule": "⚡", "statistical": "📊", "deep": "🧠"}.get(self.layer, "❓")
        level = "疑似" if self.confidence < 0.9 else "建议修正"
        return (
            f"{icon} **{level}** {self.issue_type} "
            f"(置信度: {self.confidence:.0%}, {self.layer})  "
            f"[{self.section} P{self.page}]\n\n"
            f"> **原文**: {self.original}\n"
            f"> **建议**: {self.suggested}\n"
            f"> **说明**: {self.detail}\n"
        )


@dataclass
class ProofreadingReport:
    patent_title: str = ""
    total_issues: int = 0
    issues: list[ProofreadingIssue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    section_chars: dict[str, int] = field(default_factory=dict)

    def add(self, issue: ProofreadingIssue):
        self.issues.append(issue)
        self.total_issues += 1
