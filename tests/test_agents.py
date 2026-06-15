from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.pipeline.state import ExamResult


class TestExamResult:
    def test_default_values(self):
        r = ExamResult()
        assert r.status == "待审查"
        assert r.confidence == 0.0
        assert r.suggestions == []
        assert r.reference_used == []

    def test_compliant_result(self, exam_result_compliant):
        assert exam_result_compliant.status == "合规"
        assert exam_result_compliant.confidence > 0.8

    def test_violation_result(self, exam_result_violation):
        assert exam_result_violation.status == "违规"
        assert len(exam_result_violation.suggestions) > 0

    def test_doubtful_result(self, exam_result_doubtful):
        assert exam_result_doubtful.status == "存疑"
        assert 0 < exam_result_doubtful.confidence < 0.8


class TestPipelineState:
    def test_all_results_order(self, pipeline_state):
        results = pipeline_state.all_results()
        names = [n for n, _ in results]
        assert names == ["保护客体", "实用性", "充分公开", "清楚/支持", "新颖性", "创造性"]

    def test_all_results_defaults(self, pipeline_state):
        results = pipeline_state.all_results()
        for _, r in results:
            assert isinstance(r, ExamResult)
            assert r.status == "待审查"

    def test_to_report_dict(self, pipeline_state_complete):
        r = pipeline_state_complete.to_report_dict()
        assert r["patent_title"] == "一种基于人工智能的图像识别方法及系统"
        assert len(r["results"]) == 6
        assert r["parsed_claims"]["technical_field"] == "图像处理技术领域"
        assert "radar" in r

    def test_parsed_claims_in_report(self, pipeline_state, parsed_claims):
        pipeline_state.parsed_claims = parsed_claims
        r = pipeline_state.to_report_dict()
        assert r["parsed_claims"]["technical_field"] == "图像处理技术领域"
        assert len(r["parsed_claims"]["independent_claims"]) == 1

    def test_parsed_claims_none_in_report(self, pipeline_state):
        r = pipeline_state.to_report_dict()
        assert r["parsed_claims"] == {}
