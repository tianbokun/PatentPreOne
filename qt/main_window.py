from PyQt5.QtWidgets import QMainWindow, QTabWidget, QStatusBar


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("IP预审智能系统")
        self.resize(1400, 900)

        self.tab_widget = QTabWidget()
        self.setCentralWidget(self.tab_widget)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪")

        self._init_tabs()

    def _init_tabs(self):
        from qt.tabs.case_manager import CaseManagerTab
        from qt.tabs.api_manage import ApiManageTab
        from qt.tabs.application import ApplicationTab
        from qt.tabs.patent_exam import PatentExamTab
        from qt.tabs.report import ReportTab
        from qt.tabs.help import HelpTab
        from qt.tabs.quick_compare import QuickCompareTab
        from qt.tabs.consistency import ConsistencyTab
        from qt.tabs.formality import FormalityTab
        from qt.tabs.chat import ChatTab
        self.tab_case_manager = CaseManagerTab(self)
        self.tab_api_manage = ApiManageTab(self)
        self.tab_application = ApplicationTab(self)
        self.tab_patent_exam = PatentExamTab(self)
        self.tab_report = ReportTab(self)
        self.tab_help = HelpTab(self)
        self.tab_quick_compare = QuickCompareTab(self)
        self.tab_consistency = ConsistencyTab(self)
        self.tab_formality = FormalityTab(self)
        self.tab_chat = ChatTab(self)
        self.tab_widget.addTab(self.tab_case_manager, "📋 预审案件")
        self.tab_widget.addTab(self.tab_api_manage, "🔌 API 管理")
        self.tab_widget.addTab(self.tab_application, "📁 申请管理")
        self.tab_widget.addTab(self.tab_patent_exam, "📄 专利审查")
        self.tab_widget.addTab(self.tab_report, "📊 审查报告")
        self.tab_widget.addTab(self.tab_help, "📖 使用帮助")
        self.tab_widget.addTab(self.tab_quick_compare, "⚡ 快速比对")
        self.tab_widget.addTab(self.tab_consistency, "🔁 一致性检查")
        self.tab_widget.addTab(self.tab_formality, "🔍 形式检查")
        self.tab_widget.addTab(self.tab_chat, "💬 AI 对话")
        self.tab_widget.currentChanged.connect(self._on_tab_changed)

    def _on_tab_changed(self, index):
        if index == 1:
            self.tab_api_manage.refresh_all()
        elif index == 2:
            self.tab_application.refresh_all()
        elif index == 3:
            self.tab_patent_exam.refresh_all()
        elif index == 4:
            self.tab_report.refresh_all()
        elif index == 6:
            self.tab_quick_compare.refresh_all()
        elif index == 7:
            self.tab_consistency.refresh_all()
        elif index == 8:
            self.tab_formality.refresh_all()
        elif index == 9:
            self.tab_chat.refresh_all()
        self.status_bar.showMessage(f"Tab {index + 1}")
