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
    per_claim_results: dict[str, 'ExamResult'] = field(default_factory=dict)

    @property
    def compliant_claims(self) -> list[str]:
        return [k for k, v in self.per_claim_results.items() if v.status == "合规"]

    @property
    def violating_claims(self) -> list[str]:
        return [k for k, v in self.per_claim_results.items() if v.status == "违规"]

    @property
    def skipped_claims(self) -> list[str]:
        return [k for k, v in self.per_claim_results.items() if v.status == "跳过"]

    @staticmethod
    def aggregate_from_claims(
        per_claim: dict[str, 'ExamResult'],
        article: str = "",
        examination_scope: str = "",
    ) -> 'ExamResult':
        if not per_claim:
            return ExamResult(article=article, status="待审查", examination_scope=examination_scope)
        statuses = [v.status for v in per_claim.values()]
        all_compliant = all(s == "合规" for s in statuses)
        all_violation = all(s == "违规" for s in statuses)
        all_skip = all(s == "跳过" for s in statuses)
        if all_compliant:
            status = "合规"
        elif all_violation:
            status = "违规"
        elif all_skip:
            status = "跳过"
        else:
            status = "存疑"
        confidence = sum(v.confidence for v in per_claim.values()) / max(len(per_claim), 1)
        reasons = []
        if any(v.status == "违规" for v in per_claim.values()):
            violators = [k for k, v in per_claim.items() if v.status == "违规"]
            reasons.append(f"以下权利要求不具备新颖性: {', '.join(violators)}")
        if any(v.status == "存疑" for v in per_claim.values()):
            doubtfuls = [k for k, v in per_claim.items() if v.status == "存疑"]
            reasons.append(f"以下权利要求新颖性存疑: {', '.join(doubtfuls)}")
        if all(v.status == "合规" for v in per_claim.values()):
            reasons.append("全部权利要求具备新颖性")
        result = ExamResult(
            article=article,
            status=status,
            reason="；".join(reasons),
            confidence=round(confidence, 2),
            examination_scope=examination_scope,
            per_claim_results=per_claim,
        )
        return result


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

    @staticmethod
    def _exam_result_to_dict(name: str, r: ExamResult) -> dict:
        d = {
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
        if r.per_claim_results:
            d["per_claim_results"] = {
                k: {
                    "status": v.status,
                    "reason": v.reason,
                    "confidence": v.confidence,
                    "suggestions": v.suggestions,
                }
                for k, v in r.per_claim_results.items()
            }
        return d

    def to_report_dict(self) -> dict:
        return {
            "patent_title": self.patent.title if self.patent else "",
            "patent_filename": self.patent.filename if self.patent else "",
            "parsed_claims": self.parsed_claims.to_dict() if self.parsed_claims else {},
            "radar": self.radar_result or {},
            "results": [
                self._exam_result_to_dict(name, r) for name, r in self.all_results()
            ],
        }
