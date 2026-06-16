from dataclasses import dataclass, field
from typing import Optional

from src.agents.claim_parser import ParsedClaims
from src.parser.patent_parser import PatentDocument, ReferenceDocument


@dataclass
class ExamResult:
    article: str = ""
    status: str = "待审查"  # 合规 / 存疑 / 违规 / 跳过
    reason: str = ""
    cited_section: str = ""
    cited_example: str = ""
    suggestions: list[str] = field(default_factory=list)
    confidence: float = 0.0
    reference_used: list[str] = field(default_factory=list)
    examination_scope: str = ""  # 审查范围（固定值）


@dataclass
class PipelineState:
    patent: Optional[PatentDocument] = None
    references: list[ReferenceDocument] = field(default_factory=list)

    # 权利要求解析结果
    parsed_claims: Optional[ParsedClaims] = None

    # 风险雷达结果
    radar_result: Optional[dict] = None

    # 压缩后的说明书全文（分段摘要生成）
    compressed_description: str = ""

    # 各审查项结果
    protected_subject: ExamResult = field(default_factory=ExamResult)
    utility: ExamResult = field(default_factory=ExamResult)
    sufficiency: ExamResult = field(default_factory=ExamResult)
    clarity_support: ExamResult = field(default_factory=ExamResult)
    novelty: ExamResult = field(default_factory=ExamResult)
    inventive_step: ExamResult = field(default_factory=ExamResult)

    def all_results(self) -> list[tuple[str, ExamResult]]:
        return [
            ("保护客体", self.protected_subject),
            ("实用性", self.utility),
            ("充分公开", self.sufficiency),
            ("清楚/支持", self.clarity_support),
            ("新颖性", self.novelty),
            ("创造性", self.inventive_step),
        ]

    def to_report_dict(self) -> dict:
        return {
            "patent_title": self.patent.title if self.patent else "",
            "patent_filename": self.patent.filename if self.patent else "",
            "parsed_claims": self.parsed_claims.to_dict() if self.parsed_claims else {},
            "radar": self.radar_result or {},
            "results": [
                {
                    "name": name,
                    "article": r.article,
                    "status": r.status,
                    "reason": r.reason,
                    "cited_section": r.cited_section,
                    "cited_example": r.cited_example,
                    "suggestions": r.suggestions,
                    "confidence": r.confidence,
                    "reference_used": r.reference_used,
                    "examination_scope": r.examination_scope,
                }
                for name, r in self.all_results()
            ],
        }
