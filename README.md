<div align="center">
  <h1>🧾 PatentPreOne</h1>
  <p><strong>LLM-Powered Patent Preliminary Examination (预审) Assistant</strong></p>
  <p>按《专利审查指南(2023)》逐条筛查 · 自动出具结构化报告 · 全 Gradio Web UI</p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.10+-blue" alt="Python">
    <img src="https://img.shields.io/badge/Gradio-6.x-red" alt="Gradio">
    <img src="https://img.shields.io/badge/LLM-OpenAI%20Compatible-green" alt="LLM">
    <img src="https://img.shields.io/badge/RAG-BGE--M3-orange" alt="RAG">
    <img src="https://img.shields.io/badge/License-MIT-yellow" alt="License">
  </p>
</div>

---

## 🌟 简介 | Introduction

**PatentPreOne** 是一个基于 LLM 的中国专利 **预审（Preliminary Examination）** 辅助系统。在正式向国知局提交专利申请之前，帮助代理机构快速筛查形式缺陷与明显实质性缺陷，提升申请质量、加速审查流程。

> 预审 ≠ 实审：预审是正式提交前的快速筛查通道（由地方知识产权保护中心执行，1-30 个工作日），通过后可进入国知局快速审查通道；实审是提交后由国知局进行的正式法定审查程序，直接决定授权与否。PatentPreOne 服务于 **预审** 阶段。

> 如果你在专利行业工作（预审员、代理人、申请人），或者对 LLM + 法律 AI 应用感兴趣，欢迎试用并提出宝贵意见！

### 6 项预审检查项

| # | 审查项 | 对应法条 | Agent 职责 |
|---|--------|----------|-----------|
| 1 | 🛡️ 保护客体 | 专利法第 2、5、25 条 | 判断是否属于技术方案，排除不授权主题 |
| 2 | ⚙️ 实用性 | 专利法第 22 条第 4 款 | 判断是否能在产业上制造或使用 |
| 3 | 📖 充分公开 | 专利法第 26 条第 3 款 | 判断说明书是否清楚、完整、能实现 |
| 4 | ✏️ 清楚/支持 | 专利法第 26 条第 4 款 | 判断权利要求是否清楚、以说明书为依据 |
| 5 | 🔍 新颖性 | 专利法第 22 条第 2 款 | 单独对比原则，逐权利要求比对 |
| 6 | 💡 创造性 | 专利法第 22 条第 3 款 | 三步法分析，含对比文件组合评价 |

### 预审 vs 实审

| 对比维度 | 预审（PatentPreOne 适用场景） | 实审 |
|---------|----------------------------|------|
| **阶段** | 正式提交 **前** | 正式提交 **后**（3 年内请求） |
| **执行机构** | 地方知识产权保护中心 | 国家知识产权局（CNIPA） |
| **审查性质** | 前置快速筛查，非正式程序 | 正式法定审查程序 |
| **审查内容** | 形式缺陷 + 明显实质性缺陷 + 初步三性判断 | 全面实质审查（新颖性/创造性/实用性等） |
| **法律效力** | 不产生授权效力，通过后进入快速通道 | 直接决定授权或驳回 |
| **审查周期** | 1-30 个工作日 | 发明 24-36 个月（快速通道 3-6 个月） |

---

## ✨ 核心特性 | Features

### 🔬 审查能力

| 特性 | 说明 |
|------|------|
| **全流程自动化** | 上传专利 → 自动解析 → 6 项顺序审查 → 生成结构化报告 |
| **逐权利要求审查** | 新颖性、创造性按每项权利要求独立评价，给出 status + reason + confidence |
| **RAG 增强** | 每个 Agent 自动检索审查指南相关条款，输出附带证据链 |
| **自动跳过** | 新颖性全部不通过时自动跳过创造性，模拟真实审查流程 |
| **可信度评分** | 每条结论附带 0-100% 置信度，基于证据充分程度 |

### 🗂️ 多文件管理

| 特性 | 说明 |
|------|------|
| **专利文件解析** | 支持 PDF / DOC / DOCX / TXT，自动提取标题、摘要、权利要求、说明书 |
| **对比文件管理** | 上传多份对比文件，分别标记用途（新颖性单独对比 / 创造性三步法） |
| **申请库管理** | 可创建专利申请记录并关联文件，支持按名称/申请人筛选 |
| **审查历史** | 所有任务持久化，支持回看报告、重新审查 |

### 🔌 模型与 API

| 特性 | 说明 |
|------|------|
| **多 API 管理** | UI 中直接添加 / 编辑 / 删除 API 配置（base\_url + api\_key + model） |
| **兼容任意 OpenAI 接口** | DeepSeek / GPT / Qwen / GLM / 本地 ollama 等 |
| **流式输出** | 实时展示 LLM 推理过程，审查进度一目了然 |
| **自动重试** | 低置信度时自动强制 JSON 模式重试，提高成功率 |

### 📊 报告输出

| 特性 | 说明 |
|------|------|
| **HTML 报告** | 彩色状态卡片（合规/违规/存疑/跳过），含法条依据、理由、修改建议 |
| **Markdown 报告** | 适合复制、粘贴到其他文档系统 |
| **风险雷达** | 6 项审查结果综合雷达图，含通过概率和风险分类 |
| **逐权利要求详情** | 可展开表格，展示每项权利要求的独立评价和证据链 |

---

## 🏗️ 系统架构 | Architecture

```
用户 (Gradio UI)
      │
      ▼
┌─────────────────┐     ┌──────────────────┐
│  申请管理 Service │────▶│  审查管道 Pipeline │
└─────────────────┘     └────────┬─────────┘
                                 │
          ┌──────────────────────┼──────────────────────┐
          ▼                      ▼                      ▼
┌─────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│  6 个审查 Agent  │──▶│  RAG 知识库       │   │  LLM 客户端       │
│  (顺序执行)      │   │  (BGE-M3 向量检索) │   │  (OpenAI 兼容)    │
└────────┬────────┘   └──────────────────┘   └──────────────────┘
         │
         ▼
┌─────────────────┐
│  报告生成器      │
│  (HTML/Markdown)│
└─────────────────┘
```

**审查流程图**：专利文档 + 对比文件 → 解析 → 权利要求解析 → 说明书压缩 → 顺序执行 6 个 Agent（每个 Agent 查询 RAG → 调用 LLM → 解析 JSON 结果）→ 风险雷达聚合 → 生成报告

---

## 🚀 快速开始 | Quick Start

### 环境要求

- Python 3.10+
- pip

### 安装

```bash
git clone https://github.com/<your-username>/patent-exam-agent.git
cd patent-exam-agent
pip install -r requirements.txt
```

> 首次启动时会自动加载审查指南并构建向量知识库，耗时约 10-15 秒。

### 运行

```bash
python3 app.py
```

浏览器访问 `http://localhost:7860`

### 使用流程

1. **🔌 API 管理** → 添加你的 LLM 配置（名称、接口地址、API Key、模型名）
2. **📄 专利审查** → 上传专利申请文件（PDF/DOCX/TXT），可选上传对比文件并标记用途
3. **▶️ 开始审查** → 系统执行 6 项审查，实时显示 LLM 推理进度
4. **📊 查看报告** → 查看 / 下载 HTML 或 Markdown 格式报告

---

## 📁 项目结构 | Project Structure

```
PatentPreOne/
├── app.py                       # Gradio 主入口（UI + 事件处理）
├── app/
│   ├── settings.py              # 应用配置 & 依赖注入
│   └── application/
│       ├── api_config_service.py # API 配置管理 CRUD
│       └── report_service.py    # 历史报告查询 & 渲染
├── src/
│   ├── llm/                     # LLM 客户端层
│   │   ├── client.py            #   AsyncOpenAI 封装（流式 + 重试 + 回退）
│   │   ├── config_manager.py    #   多 API 配置管理
│   │   ├── token_budget.py      #   Token 预算控制 & 文本截断
│   │   └── text_compressor.py   #   说明书分段摘要压缩
│   ├── parser/                  # 文档解析层
│   │   └── patent_parser.py     #   PDF/DOCX/TXT 解析 + 结构化提取
│   ├── agents/                  # 审查 Agent 层
│   │   ├── base_agent.py        #   基类（RAG 检索、消息构建、JSON 解析、分批处理）
│   │   ├── claim_parser.py      #   权利要求解析器（提取独立/从属、技术特征）
│   │   ├── novelty.py           #   新颖性 Agent
│   │   ├── inventive_step.py    #   创造性 Agent
│   │   └── ...                  #   其他 4 个 Agent
│   ├── pipeline/                # 审查管道层
│   │   ├── orchestrator.py      #   顺序编排 6 个 Agent + 状态管理
│   │   └── state.py             #   PipelineState & ExamResult 数据模型
│   ├── rag/                     # 知识库层
│   │   └── knowledge_base.py    #   审查指南向量检索（BGE-M3, chunk 管理）
│   ├── reporter/                # 报告生成层
│   │   └── generator.py         #   HTML & Markdown 报告模板
│   ├── radar/                   # 风险分析
│   │   └── risk_radar.py        #   综合通过概率 & 风险分类
│   └── storage/                 # 持久化层
│       ├── manager.py           #   SQLite + 文件系统（任务 CRUD）
│       ├── user_manager.py      #   用户管理
│       └── app_manager.py       #   应用/组织管理
├── config/
│   └── prompts/                 # 6 个 Agent + 权利要求解析的系统提示词
├── data/                        # 运行时数据（自动创建）
│   └── tasks/                   #   审查任务数据库 & HTML 报告
└── manual_test_cases/           # 手动测试用例
```

---

## ⚙️ 技术栈 | Tech Stack

| 组件 | 选型 |
|------|------|
| Web UI | [Gradio](https://gradio.app/) 6.x |
| LLM SDK | [OpenAI Python SDK](https://github.com/openai/openai-python)（兼容任意 API） |
| 向量模型 | [BGE-M3](https://github.com/FlagOpen/FlagEmbedding) (sentence-transformers) |
| 文档解析 | pdfplumber, python-docx |
| 数据存储 | SQLite + 文件系统 |
| 异步框架 | asyncio |
| 流式处理 | SSE (Gradio 原生) |

---

## 🤝 贡献指南 | How to Contribute

**任何形式的贡献都欢迎！** 无论你是专利从业者、AI 工程师、还是普通用户，你的反馈都对这个项目非常重要。

### 💬 我可以从哪些方面提意见？

以下是特别希望得到反馈的方向：

| 方向 | 说明 |
|------|------|
| **🔍 审查精度** | LLM 的预审结论是否准确？筛查标准是否符合保护中心实务？有没有遗漏关键法条？ |
| **📝 提示词工程** | 6 个 Agent 的系统提示词在 `config/prompts/` 下，欢迎优化 prompt 措辞 |
| **⚖️ 审查流程** | 审查顺序是否合理？是否需要增加或合并审查项？ |
| **🌐 多语言** | 是否有需求支持英文 / 日文 / 韩文专利申请？ |
| **📄 文件解析** | PDF/DOCX 解析出错？缺少某些专利文献格式支持？ |
| **🖥️ UI 体验** | 页面布局、交互流程、报告展示是否可以改进？ |
| **🚀 性能** | 审查速度慢？大文件解析卡顿？ |
| **🧪 测试用例** | 你有真实的专利案例（公开/已授权）可以分享用于测试吗？ |
| **🏛️ 预审实务** | 你是预审员或代理机构用户吗？预审流程、审查尺度、报告格式是否符合实际工作习惯？ |

### 如何贡献

1. **提 Issue**：Bug 报告、功能请求、审查结果反馈
2. **提 Discussion**：使用疑问、设计讨论、改进建议
3. **提 PR**：代码贡献（请先开 Issue 讨论）
4. **分享案例**：将测试用的专利文件分享到 `manual_test_cases/`

### 快速上手开发

```bash
git clone https://github.com/<your-username>/patent-exam-agent.git
cd patent-exam-agent
pip install -r requirements.txt
# 修改代码后直接运行
python3 app.py
```

---

## ⚠️ 免责声明 | Disclaimer

**仅限个人学习交流。** 本项目是一个开源的个人实验项目，旨在探索 LLM 在专利预审场景中的应用可能性，**不构成任何法律建议或正式审查意见**。

- **非官方立场**：本项目与**国家知识产权局（CNIPA）**无任何隶属、合作或背书关系，系统输出的所有审查结论仅供参考，不代表官方观点，不具备法律效力。
- **数据安全提醒**：预审文件属于**尚未公开的技术文件**，请注意保密。本系统支持接入本地大模型 API 和商业 API，作者**建议仅使用本地大模型**处理涉密文件，但不限制用户自行选择。如选择使用商业 API，相关文件内容将经由第三方服务商处理，由此导致的信息泄露风险由用户自行承担。

---

## 📄 License

MIT License — 详见 [LICENSE](LICENSE) 文件。

---

## ⭐ Star & Share

如果这个项目对你有帮助，欢迎点亮右上角的 Star！你的支持是持续改进的动力。

[![Star History Chart](https://api.star-history.com/svg?repos=your-username/PatentPreOne&type=Date)](https://star-history.com/#your-username/PatentPreOne&Date)
