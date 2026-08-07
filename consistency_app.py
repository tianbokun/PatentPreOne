# -*- coding: utf-8 -*-
"""一致性检查 独立启动入口（可打包为单文件 exe）。

用法:
    python consistency_app.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")

import qt.tabs.consistency as cons_mod  # noqa: E402

if sys.platform == "win32":
    from PyQt5.QtWidgets import QFileDialog  # noqa: E402

    def _win_open_file(parent, title, filter_str=""):
        fp, _ = QFileDialog.getOpenFileName(parent, title, "", filter_str)
        return fp or None

    cons_mod.get_open_file_name = _win_open_file
    cons_mod._FILE_FILTER = "文档文件 (*.doc *.docx *.txt *.wps);;所有文件 (*)"

from PyQt5.QtWidgets import QApplication  # noqa: E402

from qt.tabs.consistency import ConsistencyTab  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("一致性检查")
    win = ConsistencyTab()
    win.setWindowTitle("一致性检查")
    win.resize(980, 760)
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
