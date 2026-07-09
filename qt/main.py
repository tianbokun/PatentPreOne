import sys
import os
import platform

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _setup_ime():
    """Set input method module for Chinese IME on Linux."""
    if platform.system() == "Linux":
        detected = os.environ.get("QT_IM_MODULE", "")
        if not detected or detected == "xim":
            for candidate in ("fcitx", "ibus"):
                path = f"/usr/lib/x86_64-linux-gnu/qt5/plugins/platforminputcontexts/lib{candidate}platforminputcontextplugin.so"
                if os.path.exists(path):
                    os.environ.setdefault("QT_IM_MODULE", candidate)
                    break


_setup_ime()

from PyQt5.QtWidgets import QApplication
from qt.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("IP预审智能系统")
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
