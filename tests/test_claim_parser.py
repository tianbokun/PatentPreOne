import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agents.claim_parser import ClaimParserAgent, ParsedClaims
from src.parser.patent_parser import PatentDocument


@pytest.mark.asyncio
async def test_parse_success(mock_llm_manager, sample_patent):
    agent = ClaimParserAgent(mock_llm_manager)
    result = await agent.parse(sample_patent)
    assert isinstance(result, ParsedClaims)
    assert result.technical_field == "图像处理"
    assert len(result.independent_claims) == 1
    assert result.independent_claims[0] == "权利要求1"


@pytest.mark.asyncio
async def test_parse_with_json_codeblock(mock_llm_manager, sample_patent):
    mock_llm_manager.chat_stream = AsyncMock(
        return_value="```json\n{\"technical_field\": \"图像处理\", \"independent_claims\": [\"权利要求1\"], \"dependent_claims\": [], \"technical_features\": [\"特征A\"], \"terminology\": {}}\n```"
    )
    agent = ClaimParserAgent(mock_llm_manager)
    result = await agent.parse(sample_patent)
    assert result.technical_field == "图像处理"
    assert "特征A" in result.technical_features


@pytest.mark.asyncio
async def test_parse_json_error_fallback(mock_llm_manager, sample_patent):
    mock_llm_manager.chat_stream = AsyncMock(return_value="invalid json")
    agent = ClaimParserAgent(mock_llm_manager)
    result = await agent.parse(sample_patent)
    assert isinstance(result, ParsedClaims)
    assert result.technical_field == ""
    assert result.independent_claims == []


@pytest.mark.asyncio
async def test_parse_empty_patent(mock_llm_manager):
    empty_patent = PatentDocument(filename="empty.txt")
    agent = ClaimParserAgent(mock_llm_manager)
    result = await agent.parse(empty_patent)
    assert isinstance(result, ParsedClaims)


def test_parsed_claims_to_dict(parsed_claims):
    d = parsed_claims.to_dict()
    assert d["technical_field"] == "图像处理技术领域"
    assert len(d["independent_claims"]) == 1
    assert len(d["terminology"]) == 1


def test_parsed_claims_from_dict():
    data = {
        "technical_field": "AI",
        "independent_claims": ["claim 1"],
        "dependent_claims": ["claim 2"],
        "technical_features": ["feature"],
        "terminology": {"term": "def"},
    }
    pc = ParsedClaims.from_dict(data)
    assert pc.technical_field == "AI"
    assert pc.independent_claims == ["claim 1"]
    assert pc.dependent_claims == ["claim 2"]
    assert pc.technical_features == ["feature"]
    assert pc.terminology == {"term": "def"}


def test_parsed_claims_from_dict_empty():
    pc = ParsedClaims.from_dict({})
    assert pc.technical_field == ""
    assert pc.independent_claims == []
    assert pc.terminology == {}
