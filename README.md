# 专利审查辅助系统 (Patent Exam Agent)

基于 LLM 的中国专利实质审查辅助系统。按《专利审查指南(2023)》逐条审查专利申请，自动出具结构化审查报告。

## 功能

- **6项实质审查**：保护客体、实用性、充分公开、清楚/支持、新颖性、创造性
- **多 API 管理**：Gradio UI 中管理多个 LLM 配置 (base\_url + api\_key + model)，兼容任意 OpenAI 接口
- **RAG 知识库**：内置审查指南全文向量检索，Agent 自动引用相关章节
- **自动跳过**：新颖性不通过时自动跳过创造性审查，模拟真实审查流程
- **对比文件管理**：上传 PDF/DOCX/TXT 并标记用途（单独对比 / 三步法）
- **HTML/Markdown 报告**：彩色状态卡片，含法条依据、理由、修改建议、可信度
- **全 Gradio UI**：3 个标签页（API 管理 / 专利审查 / 报告）

## 架构

```
patent-exam-agent/
├── app.py                     # Gradio 入口
├── src/
│   ├── llm/                   # LLM 客户端 & 多 API 配置管理
│   ├── parser/                # 专利 & 对比文件解析 (PDF/DOCX/TXT)
│   ├── pipeline/              # 审查管道编排 & 状态管理
│   ├── agents/                # 6 个审查 Agent + 基类
│   ├── rag/                   # 审查指南向量知识库 (BGE-M3)
│   └── reporter/              # HTML & Markdown 报告生成
├── config/
│   └── prompts/               # 6 个 Agent 的系统提示词
└── manual_test_cases/         # 测试用例
```

**审查流程**：专利文档 + 对比文件 → 解析 → 顺序执行 6 个 Agent（每个 Agent 查询 RAG → 调用 LLM → 解析 JSON 结果）→ 生成报告

## 快速开始

### 环境要求

- Python 3.10+
- pip

### 安装

```bash
git clone <your-repo-url>
cd patent-exam-agent
pip install -r requirements.txt
```

首次启动时会自动加载审查指南并构建向量知识库，耗时约 10-15 秒。

### 运行

```bash
python3 app.py
```

浏览器访问 `http://localhost:7860`

### 使用流程

1. **API 管理** → 添加你的 LLM 配置（名称、接口地址、API Key、模型名）
2. **专利审查** → 上传专利申请文件（PDF/DOCX/TXT），可选上传对比文件并标记用途
3. **开始审查** → 系统执行 6 项审查，实时显示进度
4. **报告** → 查看 / 下载 HTML 或 Markdown 格式报告

## 技术栈

| 组件 | 选型 |
|------|------|
| UI 框架 | Gradio 6.x |
| LLM SDK | OpenAI Python SDK |
| 向量模型 | BGE-M3 (sentence-transformers) |
| 文档解析 | pdfplumber, python-docx |
| 配置文件 | JSON (多 API 配置) |

## 审查项详情

| # | 审查项 | 对应法条 |
|---|--------|----------|
| 1 | 保护客体 | 专利法第 2、5、25 条 |
| 2 | 实用性 | 专利法第 22 条第 4 款 |
| 3 | 充分公开 | 专利法第 26 条第 3 款 |
| 4 | 清楚/支持 | 专利法第 26 条第 4 款 |
| 5 | 新颖性 | 专利法第 22 条第 2 款 |
| 6 | 创造性 | 专利法第 22 条第 3 款 |

## License

MIT
