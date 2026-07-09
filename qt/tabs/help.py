from PyQt5.QtWidgets import QWidget, QVBoxLayout, QTextEdit
from PyQt5.QtCore import Qt


HELP_TEXT = """
<h1>使用说明</h1>

<h3>工作流程</h3>
<ol>
<li><b>注册/登录</b> - 创建账号后使用系统</li>
<li><b>API 管理</b> - 配置 LLM API（支持 DeepSeek/GPT/Qwen 等任何 OpenAI 兼容接口）</li>
<li><b>申请管理</b> - (可选) 创建专利申请记录，上传文件</li>
<li><b>专利审查</b> - 从申请库选择或手动上传专利文件，开始审查</li>
<li><b>查看报告</b> - 历史审查记录可随时查看</li>
</ol>

<h3>审查顺序</h3>
<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;width:100%;">
<tr style="background:#f0f0f0;"><th>序号</th><th>审查项</th><th>法条</th></tr>
<tr><td>1</td><td>保护客体</td><td>专利法第2/5/25条</td></tr>
<tr><td>2</td><td>实用性</td><td>专利法第22条第4款</td></tr>
<tr><td>3</td><td>充分公开</td><td>专利法第26条第3款</td></tr>
<tr><td>4</td><td>清楚/支持</td><td>专利法第26条第4款</td></tr>
<tr><td>5</td><td>新颖性</td><td>专利法第22条第2款</td></tr>
<tr><td>6</td><td>创造性</td><td>专利法第22条第3款</td></tr>
</table>

<h3>对比文件标注</h3>
<ul>
<li><b>用于新颖性</b>：采用单独对比原则，一份对比文件与权利要求逐一比较</li>
<li><b>用于创造性</b>：采用三步法，可多份文件组合对比</li>
</ul>

<h3>注意事项</h3>
<ul>
<li>若新颖性不通过，创造性将被跳过（符合审查实践）</li>
<li>审查指南知识库基于《专利审查指南（2023）》全文构建</li>
</ul>
"""


class HelpTab(QWidget):
    """Tab 6: 使用帮助 - static documentation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setHtml(HELP_TEXT)
        text.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        layout.addWidget(text)
