"""Smoke test: all Qt tab/worker modules import cleanly."""
import importlib

MODULES = [
    "qt.file_dialogs",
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


def test_file_dialogs_bus_connect_api():
    """Verify bus.connect accepts PYQT_SLOT with QDBusMessage (catches _call_portal TypeError)."""
    from PyQt5.QtCore import QObject, pyqtSlot
    from PyQt5.QtDBus import QDBusConnection, QDBusMessage

    class Dummy(QObject):
        @pyqtSlot(QDBusMessage)
        def slot(self, msg):
            pass

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return  # skip on headless

    d = Dummy()
    # 5-arg form: connect(service, path, interface, name, PYQT_SLOT)
    # QDBusMessage slot is the ONLY signature that connects on PyQt5 5.15.11
    try:
        ok = bus.connect("org.freedesktop.portal.Desktop", "",
                          "org.freedesktop.portal.Request",
                          "Response", d.slot)
        if ok:
            bus.disconnect("org.freedesktop.portal.Desktop", "",
                           "org.freedesktop.portal.Request",
                           "Response", d.slot)
    except TypeError as e:
        raise AssertionError(f"bus.connect(QDBusMessage) API broken: {e}") from e


def test_get_existing_directory_uses_qfiledialog():
    """Verify get_existing_directory calls _call_portal("dir") first, falls back to QFileDialog only when portal fails."""
    from qt.file_dialogs import get_existing_directory
    import qt.file_dialogs as fd
    from PyQt5.QtWidgets import QFileDialog
    import unittest.mock as mock

    # Case 1: portal returns a path → QFileDialog NOT called
    with mock.patch.object(fd, "_call_portal", return_value=["/portal/path"]) as portal_mock:
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value="/qt/path") as qt_mock:
            result = get_existing_directory(None, "test")
            assert result == "/portal/path"
            portal_mock.assert_called_once()
            qt_mock.assert_not_called()

    # Case 2: portal fails (None) → QFileDialog fallback called
    with mock.patch.object(fd, "_call_portal", return_value=None) as portal_mock:
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value="/qt/path") as qt_mock:
            result = get_existing_directory(None, "test")
            assert result == "/qt/path"
            portal_mock.assert_called_once()
            qt_mock.assert_called_once()
