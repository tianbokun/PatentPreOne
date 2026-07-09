"""Smoke test: all Qt tab/worker modules import cleanly."""
import importlib

MODULES = [
    "qt.tabs.case_manager",
    "qt.tabs.api_manage",
    "qt.tabs.application",
    "qt.tabs.patent_exam",
    "qt.tabs.report",
    "qt.tabs.help",
    "qt.tabs.quick_compare",
    "qt.tabs.formality",
    "qt.tabs.chat",
    "qt.workers.base_worker",
    "qt.workers.exam_worker",
    "qt.workers.chat_worker",
    "qt.main_window",
]


def test_all_qt_modules_import():
    for mod in MODULES:
        importlib.import_module(mod)


def test_format_quick_result_exists():
    from src.agents.quick_compare import _format_quick_result, QuickNoveltyAgent, QuickInventiveStepAgent
    assert callable(_format_quick_result)
    assert issubclass(QuickNoveltyAgent, object)
    assert issubclass(QuickInventiveStepAgent, object)


def test_format_quick_result_output():
    from src.pipeline.state import ExamResult
    from src.agents.quick_compare import _format_quick_result
    r = ExamResult(status="合规", confidence=0.95, article="专利法第22条第2款")
    out = _format_quick_result("新颖性审查结果", r)
    assert "新颖性审查结果" in out
    assert "合规" in out
    assert "0.95" in out
