"""Tests for _filter_ascii_only_issues — discards purely ASCII letter/digit changes."""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.proofreading.engine import _filter_ascii_only_issues
from src.proofreading.models import ProofreadingIssue


def _make(original, suggested, issue_type="疑似错字 (深度)", layer="deep"):
    return ProofreadingIssue(
        section="description",
        page=1,
        position=0,
        original=original,
        suggested=suggested,
        issue_type=issue_type,
        layer=layer,
        confidence=0.85,
        detail="test",
    )


class TestAsciiFilter:

    def test_discards_case_change(self):
        issues = [_make("同相分量I）和虚部", "同相分量i）和虚部")]
        assert len(_filter_ascii_only_issues(issues)) == 0

    def test_discards_letter_to_digit(self):
        issues = [_make("变量A的值", "变量1的值")]
        assert len(_filter_ascii_only_issues(issues)) == 0

    def test_keeps_real_chinese_typo(self):
        issues = [_make("让坐", "让座")]
        assert len(_filter_ascii_only_issues(issues)) == 1

    def test_keeps_chinese_mixed_ascii(self):
        issues = [_make("检测Q值变化", "检测q值变化")]
        assert len(_filter_ascii_only_issues(issues)) == 0

    def test_empty_list(self):
        assert _filter_ascii_only_issues([]) == []

    def test_keeps_multiple_typos(self):
        issues = [
            _make("让坐", "让座"),
            _make("已已", "己己"),
            _make("同相分量I）和虚部", "同相分量i）和虚部"),
        ]
        filtered = _filter_ascii_only_issues(issues)
        assert len(filtered) == 2
