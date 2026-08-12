"""Tests for src.parser.base_parser._remove_isolated_cjk (且 连词回归)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.parser.base_parser import _remove_isolated_cjk  # noqa: E402


def test_isolated_cjk_with_marker_on_both_sides_is_kept():
    text = "68.若 (R2-R1)/R1>20% 且 (R3-R2)/R2>20%，且 R3>1.5"
    out = _remove_isolated_cjk(text)
    assert "若" in out
    assert "且" in out
    assert out == text


def test_binary_junk_isolated_cjk_removed():
    text = "佨 摧 开"
    out = _remove_isolated_cjk(text)
    assert "佨" not in out
    assert "摧" not in out
    assert out.strip() == ""


def test_isolated_cjk_marker_on_one_side_only_removed():
    text = "20% 且"
    assert "且" not in _remove_isolated_cjk(text)


def test_non_isolated_cjk_always_kept():
    text = "结构简单且成本低"
    assert _remove_isolated_cjk(text) == text
