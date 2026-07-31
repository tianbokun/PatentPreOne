from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DiffBlock:
    """单处内容差异。"""
    section: str       # abstract / claims / description
    kind: str          # replace / delete / insert
    a_anchor: str      # A 侧定位锚点（[0003] / 权利要求2 / 摘要）
    b_anchor: str      # B 侧定位锚点
    a_text: str        # A 原文差异片段（含上下文）
    b_text: str        # B 对比片段
    a_off: int         # A 原文字符偏移
    b_off: int         # B 原文字符偏移


@dataclass
class SectionDiff:
    """单章节比对结果。"""
    section: str
    a_text: str = ""   # 归一化前的 A 章节原文
    b_text: str = ""   # 归一化前的 B 章节原文
    blocks: list[DiffBlock] = field(default_factory=list)

    @property
    def is_same(self) -> bool:
        return not self.blocks

    @property
    def block_count(self) -> int:
        return len(self.blocks)


@dataclass
class ConsistencyReport:
    a_name: str = ""
    b_name: str = ""
    sections: dict[str, SectionDiff] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_diffs(self) -> int:
        return sum(s.block_count for s in self.sections.values())

    @property
    def all_same(self) -> bool:
        same = all(s.is_same for s in self.sections.values())
        return same and not self.sections_missing

    @property
    def sections_missing(self) -> list[str]:
        names = ("abstract", "claims", "description")
        return [name for name in names if name not in self.sections]
