from dataclasses import dataclass, field
from typing import Optional

from src.pipeline.state import PipelineState


STATUS_SCORE = {"合规": 1.0, "存疑": 0.5, "违规": 0.0, "跳过": None, "待审查": None}


@dataclass
class RadarResult:
    pass_probability: float = 0.0
    risk_breakdown: dict[str, str] = field(default_factory=dict)
    high_risk_items: list[dict] = field(default_factory=list)
    medium_risk_items: list[dict] = field(default_factory=list)
    low_risk_items: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "pass_probability": self.pass_probability,
            "risk_breakdown": self.risk_breakdown,
            "high_risk_items": self.high_risk_items,
            "medium_risk_items": self.medium_risk_items,
            "low_risk_items": self.low_risk_items,
            "suggestions": self.suggestions,
        }


AGENT_WEIGHTS = {
    "保护客体": 0.1,
    "实用性": 0.1,
    "充分公开": 0.125,
    "清楚/支持": 0.125,
    "新颖性": 0.2,
    "创造性": 0.35,
}

RISK_MAP = {
    "创造性": "inventive_risk",
    "新颖性": "inventive_risk",
    "充分公开": "support_risk",
    "清楚/支持": "support_risk",
    "保护客体": "unity_risk",
}


class RiskRadar:
    def analyze(self, state: PipelineState) -> RadarResult:
        results = state.all_results()

        pass_prob = self._compute_pass_probability(results)
        risk_bd = self._compute_risk_breakdown(results)
        high, medium, low = self._categorize_risks(results)
        suggestions = self._generate_suggestions(high, medium, state)

        return RadarResult(
            pass_probability=pass_prob,
            risk_breakdown=risk_bd,
            high_risk_items=high,
            medium_risk_items=medium,
            low_risk_items=low,
            suggestions=suggestions,
        )

    def _compute_pass_probability(self, results: list[tuple[str, object]]) -> float:
        total_weight = 0.0
        weighted_sum = 0.0
        for name, r in results:
            weight = AGENT_WEIGHTS.get(name, 0.1)
            score = STATUS_SCORE.get(r.status)
            if score is None:
                continue
            weighted_sum += score * r.confidence * weight
            total_weight += weight
        if total_weight == 0:
            return 0.0
        return round(weighted_sum / total_weight, 2)

    def _compute_risk_breakdown(self, results: list[tuple[str, object]]) -> dict[str, str]:
        buckets: dict[str, list[float]] = {}
        for name, r in results:
            category = RISK_MAP.get(name)
            if category is None:
                continue
            if category not in buckets:
                buckets[category] = []
            score = STATUS_SCORE.get(r.status)
            if score is not None:
                buckets[category].append(score)

        breakdown = {}
        for cat, scores in buckets.items():
            if not scores:
                continue
            avg = sum(scores) / len(scores)
            if avg >= 0.8:
                breakdown[cat] = "low"
            elif avg >= 0.4:
                breakdown[cat] = "medium"
            else:
                breakdown[cat] = "high"
        return breakdown

    def _categorize_risks(
        self, results: list[tuple[str, object]]
    ) -> tuple[list[dict], list[dict], list[dict]]:
        high, medium, low = [], [], []
        for name, r in results:
            entry = {
                "name": name,
                "status": r.status,
                "confidence": r.confidence,
                "reason": r.reason[:200] if r.reason else "",
            }
            if r.status == "违规":
                if r.confidence >= 0.7:
                    high.append(entry)
                else:
                    medium.append(entry)
            elif r.status == "存疑":
                medium.append(entry)
            elif r.status == "合规" and r.confidence < 0.9:
                low.append(entry)
        return high, medium, low

    def _generate_suggestions(
        self,
        high: list[dict],
        medium: list[dict],
        state: PipelineState,
    ) -> list[str]:
        suggestions = []
        for item in high:
            suggestions.append(
                f"【高风险】{item['name']}审查未通过（可信度{item['confidence']:.0%}），需重点关注"
            )
        for item in medium:
            suggestions.append(
                f"【中风险】{item['name']}审查存疑，建议补充证据或修改申请文件"
            )
        if state.patent and not state.patent.claims:
            suggestions.append("未检测到权利要求书，请确认专利文件是否完整")
        return suggestions
