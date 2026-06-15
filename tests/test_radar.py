import pytest

from src.radar.risk_radar import RiskRadar, RadarResult
from src.pipeline.state import ExamResult


class TestRiskRadar:
    def test_analyze_complete(self, pipeline_state_complete):
        radar = RiskRadar()
        result = radar.analyze(pipeline_state_complete)
        assert isinstance(result, RadarResult)
        assert 0 <= result.pass_probability <= 1
        assert len(result.risk_breakdown) > 0
        assert len(result.high_risk_items) > 0 or len(result.medium_risk_items) > 0

    def test_analyze_empty_state(self, pipeline_state):
        radar = RiskRadar()
        result = radar.analyze(pipeline_state)
        assert result.pass_probability == 0.0
        assert result.risk_breakdown == {}

    def test_pass_probability_all_compliant(self, pipeline_state):
        state = pipeline_state
        for attr in ["protected_subject", "utility", "sufficiency", "clarity_support", "novelty", "inventive_step"]:
            setattr(state, attr, ExamResult(status="合规", confidence=1.0))
        radar = RiskRadar()
        result = radar.analyze(state)
        assert result.pass_probability == 1.0

    def test_pass_probability_all_violation(self, pipeline_state):
        state = pipeline_state
        for attr in ["protected_subject", "utility", "sufficiency", "clarity_support", "novelty", "inventive_step"]:
            setattr(state, attr, ExamResult(status="违规", confidence=1.0))
        radar = RiskRadar()
        result = radar.analyze(state)
        assert result.pass_probability == 0.0

    def test_risk_categorization(self, pipeline_state):
        state = pipeline_state
        state.protected_subject = ExamResult(status="违规", confidence=0.9, reason="高风险违规")
        state.utility = ExamResult(status="存疑", confidence=0.6, reason="中风险存疑")
        state.novelty = ExamResult(status="合规", confidence=0.8, reason="低风险合规")
        radar = RiskRadar()
        result = radar.analyze(state)
        assert len(result.high_risk_items) == 1
        assert result.high_risk_items[0]["name"] == "保护客体"
        assert len(result.medium_risk_items) >= 1
        assert any(item["name"] == "实用性" for item in result.medium_risk_items)

    def test_radar_result_to_dict(self):
        rr = RadarResult(
            pass_probability=0.75,
            risk_breakdown={"inventive_risk": "medium"},
            high_risk_items=[{"name": "创造性", "status": "违规", "confidence": 0.9}],
            medium_risk_items=[],
            low_risk_items=[],
            suggestions=["test"],
        )
        d = rr.to_dict()
        assert d["pass_probability"] == 0.75
        assert d["risk_breakdown"]["inventive_risk"] == "medium"
        assert len(d["high_risk_items"]) == 1
        assert d["suggestions"] == ["test"]

    def test_suggestions_for_missing_claims(self, pipeline_state):
        pipeline_state.patent.claims = ""
        radar = RiskRadar()
        result = radar.analyze(pipeline_state)
        assert any("未检测到权利要求书" in s for s in result.suggestions)
