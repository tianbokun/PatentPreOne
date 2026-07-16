from __future__ import annotations
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.parser.patent_parser import PatentDocument, ReferenceDocument
from src.pipeline.state import PipelineState, ExamResult
from src.agents.claim_parser import ParsedClaims


SAMPLE_PATENT_PATH = os.path.join(os.path.dirname(__file__), "data", "sample_patent.txt")


@pytest.fixture
def sample_patent() -> PatentDocument:
    return PatentDocument(
        filename="sample_patent.txt",
        title="一种基于人工智能的图像识别方法及系统",
        abstract="本发明公开了一种基于人工智能的图像识别方法及系统，涉及图像处理技术领域。",
        claims="1. 一种基于人工智能的图像识别方法，其特征在于，包括以下步骤：\n获取待识别图像；\n通过特征提取网络提取所述待识别图像的多尺度特征。",
        description="技术领域\n本发明涉及图像处理技术领域。\n背景技术\n随着人工智能技术的发展。",
        raw_text="",
    )


@pytest.fixture
def sample_references() -> list[ReferenceDocument]:
    return [
        ReferenceDocument(
            filename="ref1.pdf",
            raw_text="对比文件1：一种图像识别方法",
            title="对比文件1",
            for_novelty=True,
            for_inventive=True,
        )
    ]


@pytest.fixture
def parsed_claims() -> ParsedClaims:
    return ParsedClaims(
        technical_field="图像处理技术领域",
        independent_claims=["权利要求1: 一种基于人工智能的图像识别方法..."],
        dependent_claims=["权利要求2: 如权利要求1所述的方法..."],
        technical_features=["多尺度特征提取", "注意力加权融合"],
        terminology={"注意力机制": "一种加权特征融合方法"},
    )


@pytest.fixture
def exam_result_compliant() -> ExamResult:
    return ExamResult(
        article="A2.2",
        status="合规",
        reason="权利要求1-6的技术方案具有技术属性，属于专利保护客体。",
        cited_section="专利法第2条第2款",
        cited_example="",
        suggestions=[],
        confidence=0.92,
        reference_used=[],
    )


@pytest.fixture
def exam_result_violation() -> ExamResult:
    return ExamResult(
        article="A22.2",
        status="违规",
        reason="权利要求1已被对比文件1公开，不具备新颖性。",
        cited_section="专利法第22条第2款",
        cited_example="",
        suggestions=["修改权利要求1，增加区别技术特征"],
        confidence=0.85,
        reference_used=["对比文件1"],
    )


@pytest.fixture
def exam_result_doubtful() -> ExamResult:
    return ExamResult(
        article="A26.4",
        status="存疑",
        reason="权利要求1的保护范围不清楚。",
        cited_section="专利法第26条第4款",
        cited_example="",
        suggestions=["进一步限定技术特征"],
        confidence=0.65,
        reference_used=[],
    )


@pytest.fixture
def pipeline_state(sample_patent, sample_references) -> PipelineState:
    return PipelineState(patent=sample_patent, references=sample_references)


@pytest.fixture
def pipeline_state_complete(
    pipeline_state,
    exam_result_compliant,
    exam_result_violation,
    exam_result_doubtful,
    parsed_claims,
) -> PipelineState:
    state = pipeline_state
    state.parsed_claims = parsed_claims
    state.protected_subject = ExamResult(
        article="A2.2", status="合规", reason="技术方案属于专利保护客体。", confidence=0.92
    )
    state.utility = ExamResult(
        article="A22.4", status="合规", reason="具有实用性。", confidence=0.90
    )
    state.sufficiency = ExamResult(
        article="A26.3", status="合规", reason="说明书公开充分。", confidence=0.88
    )
    state.clarity_support = exam_result_doubtful
    state.novelty = exam_result_violation
    state.inventive_step = ExamResult(
        article="A22.3", status="存疑", reason="创造性有待论证。", confidence=0.60
    )
    return state


class MockLLMManager:
    def __init__(self):
        self.chat_stream = AsyncMock(return_value='{"technical_field": "图像处理", "independent_claims": ["权利要求1"], "dependent_claims": [], "technical_features": [], "terminology": {}}')


@pytest.fixture
def mock_llm_manager() -> MockLLMManager:
    return MockLLMManager()


@pytest.fixture
def mock_knowledge_base():
    kb = MagicMock()
    kb.search = MagicMock(return_value=[])
    return kb
