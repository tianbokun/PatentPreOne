import pytest

from src.llm.token_budget import estimate_tokens, truncate_to_budget


class TestEstimateTokens:
    def test_estimate_short_text(self):
        text = "Hello, world!"
        count = estimate_tokens(text)
        assert count > 0
        assert count < 10

    def test_estimate_chinese_text(self):
        text = "一种基于人工智能的图像识别方法及系统"
        count = estimate_tokens(text)
        assert count > 0

    def test_estimate_empty_text(self):
        assert estimate_tokens("") == 0

    def test_estimate_long_text(self):
        text = "test " * 1000
        count = estimate_tokens(text)
        assert count > 500


class TestTruncateToBudget:
    def test_truncate_within_budget(self):
        text = "short text"
        result = truncate_to_budget(text, max_chars=1000)
        assert result == text

    def test_truncate_over_budget(self):
        text = "word " * 2000
        result = truncate_to_budget(text, max_chars=100)
        # result = 50 chars prefix + 27 char marker + 50 chars suffix = 127
        assert len(result) < len(text)
        assert "已截断" in result

    def test_truncate_empty(self):
        assert truncate_to_budget("", max_chars=100) == ""

    def test_truncate_middle_removed(self):
        text = "BEGIN. " + "middle " * 200 + "END."
        result = truncate_to_budget(text, max_chars=100)
        assert "BEGIN" in result
        assert "END" in result
        assert "已截断" in result
        assert len(result) < len(text)

    def test_truncate_very_small_budget(self):
        text = "hello world foo bar baz"
        result = truncate_to_budget(text, max_chars=2)
        assert len(result) < len(text)
