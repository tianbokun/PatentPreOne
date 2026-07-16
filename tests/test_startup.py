"""Verify all 9 tabs import and instantiate without errors."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5.QtWidgets import QApplication, QTextBrowser
from PyQt5.QtCore import Qt

app = QApplication(sys.argv)

errors = []

def check_import(module_path, cls_name, tab_name):
    try:
        mod = __import__(module_path, fromlist=[cls_name])
        cls = getattr(mod, cls_name)
        w = cls()
        w.deleteLater()
        print(f"  ✓ {tab_name}")
    except Exception as e:
        msg = f"  ✗ {tab_name}: {e}"
        print(msg)
        errors.append(msg)

print("=== 启动测试 ===")
print(f"Python: {sys.version}")

# All 9 tabs
tabs = [
    ("qt.tabs.case_manager", "CaseManagerTab", "预审案件"),
    ("qt.tabs.api_manage", "ApiManageTab", "API管理"),
    ("qt.tabs.application", "ApplicationTab", "申请管理"),
    ("qt.tabs.patent_exam", "PatentExamTab", "专利审查"),
    ("qt.tabs.report", "ReportTab", "审查报告"),
    ("qt.tabs.help", "HelpTab", "使用帮助"),
    ("qt.tabs.quick_compare", "QuickCompareTab", "快速比对"),
    ("qt.tabs.formality", "FormalityTab", "形式检查"),
    ("qt.tabs.chat", "ChatTab", "AI对话"),
]

for mod, cls, name in tabs:
    check_import(mod, cls, name)

# Verify FormalityTab proof_display is QTextBrowser
try:
    from qt.tabs.formality import FormalityTab
    ft = FormalityTab()
    if isinstance(ft.proof_display, QTextBrowser):
        print("  ✓ formality.proof_display is QTextBrowser")
        # Verify signal is connectable
        ft.proof_display.anchorClicked.connect(lambda url: None)
        print("  ✓ anchorClicked signal connectable")
    else:
        msg = f"  ✗ proof_display is {type(ft.proof_display)}, not QTextBrowser"
        print(msg)
        errors.append(msg)
    ft.deleteLater()
except Exception as e:
    msg = f"  ✗ FormalityTab advance check: {e}"
    print(msg)
    errors.append(msg)

print()
if errors:
    print(f"❌ {len(errors)} 个错误:")
    for e in errors:
        print(f"  {e}")
    sys.exit(1)
else:
    print("✅ 全部通过，应用可正常启动")
    sys.exit(0)
