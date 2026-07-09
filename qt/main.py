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
from PyQt5.QtGui import QFontDatabase
from qt.main_window import MainWindow


def _load_emoji_font():
    paths = [
        os.path.expanduser("~/.fonts/NotoColorEmoji.ttf"),
        "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            fid = QFontDatabase.addApplicationFont(p)
            if fid >= 0:
                families = QFontDatabase.applicationFontFamilies(fid)
                return families
    return []


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("IP预审智能系统")
    _load_emoji_font()
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
