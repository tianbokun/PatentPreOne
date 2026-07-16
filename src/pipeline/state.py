from __future__ import annotations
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
    elapsed_seconds: float = 0.0

    def to_dict(self) -> dict:
        d = {
            "article": self.article,
            "status": self.status,
            "reason": self.reason,
            "cited_section": self.cited_section,
            "cited_example": self.cited_example,
            "suggestions": self.suggestions,
            "confidence": self.confidence,
            "reference_used": self.reference_used,
            "examination_scope": self.examination_scope,
            "elapsed_seconds": self.elapsed_seconds,
        }
        if self.per_claim_results:
            d["per_claim_results"] = {
                k: v.to_dict() for k, v in self.per_claim_results.items()
            }
        return d

    @staticmethod
    def from_dict(d: dict) -> 'ExamResult':
        per_claim = {}
        for k, v in d.get("per_claim_results", {}).items():
            per_claim[k] = ExamResult.from_dict(v) if isinstance(v, dict) else ExamResult(**v)
        return ExamResult(
            article=d.get("article", ""),
            status=d.get("status", "待审查"),
            reason=d.get("reason", ""),
            cited_section=d.get("cited_section", ""),
            cited_example=d.get("cited_example", ""),
            suggestions=d.get("suggestions", []),
            confidence=d.get("confidence", 0.0),
            reference_used=d.get("reference_used", []),
            examination_scope=d.get("examination_scope", ""),
            per_claim_results=per_claim,
            elapsed_seconds=d.get("elapsed_seconds", 0.0),
        )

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
    def _examination_labels(article: str) -> tuple[str, str, str]:
        if "第2款" in article:
            return "不具备新颖性", "新颖性存疑", "全部权利要求具备新颖性"
        if "第3款" in article:
            return "不具备创造性", "创造性存疑", "全部权利要求具备创造性"
        if "第1款" in article or "第4款" in article:
            return "不符合要求", "存疑", "全部权利要求符合要求"
        if "第3款" in article and "第26条" in article:
            return "公开不充分", "公开充分性存疑", "全部权利要求充分公开"
        return "不符合要求", "存疑", "全部权利要求符合要求"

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
        violations, doubtfuls, compliant = [], [], []
        for k, v in per_claim.items():
            if v.status == "违规":
                violations.append(k)
            elif v.status == "存疑":
                doubtfuls.append(k)
            elif v.status == "合规":
                compliant.append(k)
        v_label, d_label, c_label = ExamResult._examination_labels(article)
        reasons = []
        if violations:
            reasons.append(f"以下权利要求{v_label}: {', '.join(violations)}")
        if doubtfuls:
            reasons.append(f"以下权利要求{d_label}: {', '.join(doubtfuls)}")
        if all_compliant:
            reasons.append(c_label)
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

    # 步骤耗时记录（秒）
    step_timings: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "parsed_claims": self.parsed_claims.to_dict() if self.parsed_claims else None,
            "radar_result": self.radar_result or None,
            "compressed_description": self.compressed_description,
            "protected_subject": self.protected_subject.to_dict(),
            "utility": self.utility.to_dict(),
            "sufficiency": self.sufficiency.to_dict(),
            "clarity_support": self.clarity_support.to_dict(),
            "novelty": self.novelty.to_dict(),
            "inventive_step": self.inventive_step.to_dict(),
            "step_timings": dict(self.step_timings),
        }

    @staticmethod
    def from_dict(d: dict, patent=None, references=None) -> 'PipelineState':
        from src.agents.claim_parser import ParsedClaims
        state = PipelineState(patent=patent, references=references or [])
        pc = d.get("parsed_claims")
        if pc:
            state.parsed_claims = ParsedClaims.from_dict(pc)
        state.radar_result = d.get("radar_result")
        state.compressed_description = d.get("compressed_description", "")
        state.protected_subject = ExamResult.from_dict(d.get("protected_subject", {}))
        state.utility = ExamResult.from_dict(d.get("utility", {}))
        state.sufficiency = ExamResult.from_dict(d.get("sufficiency", {}))
        state.clarity_support = ExamResult.from_dict(d.get("clarity_support", {}))
        state.novelty = ExamResult.from_dict(d.get("novelty", {}))
        state.inventive_step = ExamResult.from_dict(d.get("inventive_step", {}))
        state.step_timings = dict(d.get("step_timings", {}))
        return state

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
