from __future__ import annotations

import os
import shutil
import subprocess
import urllib.parse

from PyQt5.QtCore import QObject, pyqtSlot, QEventLoop, QByteArray
from PyQt5.QtWidgets import QFileDialog

try:
    from PyQt5.QtDBus import (
        QDBusInterface, QDBusConnection, QDBusMessage, QDBusArgument,
    )
    _HAS_DBUS = True
except ImportError:
    # Windows 无 QtDBus 模块；portal 不可用时自动降级
    _HAS_DBUS = False
    QDBusMessage = object
    QDBusArgument = object

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
FC_IFACE = "org.freedesktop.portal.FileChooser"


def _parent_handle(parent):
    if parent is not None:
        wid = parent.effectiveWinId() if hasattr(parent, "effectiveWinId") else None
        if wid:
            return f"x11:{int(wid)}"
    return ""


class _PortalChooser(QObject):
    def __init__(self, want_dir: bool = False):
        super().__init__()
        self._loop = None
        self._result: list[str] = []
        self._want_dir = want_dir

    @pyqtSlot(QDBusMessage)
    def _on_response(self, message):
        args = message.arguments()
        code = int(args[0])
        results = args[1]
        if code == 0:
            self._result = self._extract_uris(results)
        if self._loop:
            self._loop.quit()

    def _extract_uris(self, arg):
        try:
            d = dict(arg) if isinstance(arg, QDBusArgument) else (arg or {})
        except Exception:
            d = {}
        uris = []
        try:
            raw = d.get("uris") if isinstance(d, dict) else []
            if isinstance(raw, QDBusArgument):
                raw = list(raw)
            for u in (raw or []):
                if isinstance(u, QByteArray):
                    u = bytes(u).decode()
                elif isinstance(u, bytes):
                    u = u.decode()
                else:
                    u = str(u)
                if u.startswith("file://"):
                    u = u[7:]
                u = urllib.parse.unquote(u)
                uris.append(u)
        except Exception:
            pass
        if not uris and self._want_dir:
            try:
                cf = d.get("current_folder") if isinstance(d, dict) else None
                if cf is not None:
                    if isinstance(cf, QDBusArgument):
                        cf = bytes(cf.asByteArray())
                    if isinstance(cf, QByteArray):
                        cf = bytes(cf)
                    if isinstance(cf, bytes):
                        cf = cf.decode(errors="replace")
                    if isinstance(cf, str):
                        if cf.startswith("file://"):
                            cf = cf[7:]
                        uris.append(urllib.parse.unquote(cf))
            except Exception:
                pass
        return uris


def _call_portal(kind: str, parent, title: str, options: dict = None):
    if not _HAS_DBUS:
        return None
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    iface = QDBusInterface(PORTAL, PORTAL_PATH, FC_IFACE, bus)
    if not iface.isValid():
        return None

    method = {
        "open": "OpenFile", "openmulti": "OpenFile",
        "save": "SaveFile", "dir": "OpenFile",
    }[kind]
    opts = {"modal": True}
    if options:
        opts.update(options)
    if kind == "openmulti":
        opts["multiple"] = True
    if kind == "dir":
        opts["directory"] = True

    handle = _parent_handle(parent)
    title = title or "选择文件"
    chooser = _PortalChooser(want_dir=(kind == "dir"))

    connected = bus.connect(
        PORTAL, "", "org.freedesktop.portal.Request",
        "Response", chooser._on_response,
    )

    reply = iface.call(method, handle, title, opts)
    if reply.type() != QDBusMessage.ReplyMessage:
        return None
    args = reply.arguments()
    if not args:
        return None
    req_path = args[0]
    chooser._req_path = req_path

    if connected:
        from PyQt5.QtCore import QTimer
        loop = QEventLoop()
        chooser._loop = loop
        QTimer.singleShot(120000, loop.quit)
        loop.exec_()
        bus.disconnect(
            PORTAL, "", "org.freedesktop.portal.Request",
            "Response", chooser._on_response,
        )

    return chooser._result


# ── Public wrappers ──────────────────────────────────────


def _zenity_filter_args(filter_str: str) -> list[str]:
    """把 Qt 风格过滤器（"名 (*.doc *.wps);;所有文件 (*)"）转成 zenity --file-filter 参数。"""
    if not filter_str:
        return []
    args = []
    for seg in filter_str.split(";;"):
        seg = seg.strip()
        lp = seg.find("(")
        rp = seg.find(")")
        if lp == -1 or rp == -1 or rp <= lp:
            continue
        label = seg[:lp].strip() or "文件"
        globs = seg[lp + 1:rp].strip()
        if not globs:
            continue
        args.append("--file-filter")
        args.append(f"{label} {globs}")
    if not args:
        args += ["--file-filter", "所有文件 *"]
    return args


def _call_zenity(kind: str, title: str, filter_str: str = "",
                 initial: str = "") -> list[str] | None:
    """GTK 原生文件对话框（能看到麒麟 GVFS 挂载的 U 盘）。失败返回 None，取消返回 []。"""
    zenity = shutil.which("zenity")
    if not zenity:
        return None
    cmd = [zenity, "--file-selection", "--title", title or "选择文件"]
    if kind == "openmulti":
        cmd.append("--multiple")
        cmd += ["--separator", "\n"]
    elif kind == "dir":
        cmd.append("--directory")
    elif kind == "save":
        cmd.append("--save")
    if kind in ("open", "openmulti", "save"):
        cmd += _zenity_filter_args(filter_str)
    if initial:
        cmd += ["--filename", initial]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except Exception:
        return None
    if proc.returncode != 0:
        return []
    out = proc.stdout or ""
    paths = [line.strip() for line in out.split("\n") if line.strip()]
    return paths or []


def _dlg_options():
    if _HAS_DBUS:
        return QFileDialog.DontUseNativeDialog
    return QFileDialog.Options()


def get_existing_directory(parent, title="选择目录", initial="") -> str:
    res = _call_portal("dir", parent, title)
    if res is not None:
        if not res:
            return ""
        p = res[0]
        if os.path.isfile(p):
            p = os.path.dirname(p)
        return p
    res = _call_zenity("dir", title, initial=initial)
    if res is not None:
        if not res:
            return ""
        p = res[0]
        if os.path.isfile(p):
            p = os.path.dirname(p)
        return p
    opts = _dlg_options() | QFileDialog.ShowDirsOnly
    return QFileDialog.getExistingDirectory(
        parent, title, initial or "", opts,
    )


def get_open_file_name(parent, title="选择文件", initial="",
                       filter_str="所有文件 (*)") -> str:
    res = _call_portal("open", parent, title)
    if res is not None:
        return res[0] if res else ""
    res = _call_zenity("open", title, filter_str=filter_str, initial=initial)
    if res is not None:
        return res[0] if res else ""
    opts = _dlg_options()
    fp, _ = QFileDialog.getOpenFileName(parent, title, "", filter_str, options=opts)
    return fp


def get_open_file_names(parent, title="选择文件", initial="",
                        filter_str="所有文件 (*)") -> list[str]:
    res = _call_portal("openmulti", parent, title)
    if res is not None:
        return res
    res = _call_zenity("openmulti", title, filter_str=filter_str,
                       initial=initial)
    if res is not None:
        return res
    opts = _dlg_options()
    fps, _ = QFileDialog.getOpenFileNames(parent, title, "", filter_str,
                                           options=opts)
    return fps


def get_save_file_name(parent, title="保存文件", initial="",
                       filter_str="所有文件 (*)") -> str:
    opts = {}
    if initial:
        opts["current_name"] = os.path.basename(initial)
    res = _call_portal("save", parent, title, opts)
    if res is not None:
        return res[0] if res else ""
    res = _call_zenity("save", title, filter_str=filter_str, initial=initial)
    if res is not None:
        return res[0] if res else ""
    dlg_opts = _dlg_options()
    fp, _ = QFileDialog.getSaveFileName(parent, title, initial,
                                                 filter_str, options=dlg_opts)
    return fp
