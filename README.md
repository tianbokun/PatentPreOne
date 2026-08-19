<div align="center">
  <h1>🧾 PatentPreOne</h1>
  <p><strong>LLM-Powered Patent Preliminary Examination (预审) Assistant</strong></p>
  <p>按《专利审查指南(2023)》逐条筛查 · 自动出具结构化报告 · Gradio Web UI + PyQt5 本地桌面端</p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.10+-blue" alt="Python">
    <img src="https://img.shields.io/badge/Gradio-6.x-red" alt="Gradio">
    <img src="https://img.shields.io/badge/LLM-OpenAI%20Compatible-green" alt="LLM">
    <img src="https://img.shields.io/badge/RAG-BGE--M3-orange" alt="RAG">
    <img src="https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-blue" alt="License">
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

### 双端架构

```
┌─────────────────────────────────────────────────────────────────────┐
│                     业务逻辑层 src/                                │
│  ┌─────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ ┌─────────────┐ │
│  │ 解析器   │ │ 审查 Agent│ │ Pipeline│ │ RAG    │ │ 报告生成器   │ │
│  │(parser/)│ │(agents/) │ │(pipeline/)│ │(rag/) │ │(reporter/)  │ │
│  └─────────┘ └──────────┘ └──────────┘ └────────┘ └─────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
                              │
          ┌───────────────────┴──────────────────────┐
          ▼                                          ▼
┌─────────────────────┐              ┌──────────────────────────┐
│   Web 端 (Gradio)   │              │  桌面端 (PyQt5)          │
│                     │              │                          │
│  app.py             │              │  qt/main.py              │
│  9 个 Gradio Tab    │              │  9 个 PyQt5 Tab          │
│  浏览器访问 :7860   │              │  本地窗口启动             │
└─────────────────────┘              └──────────────────────────┘
```

### Web 端审查流程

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

### 使用流程（Web 端）

1. **🔌 API 管理** → 添加你的 LLM 配置（名称、接口地址、API Key、模型名）
2. **📄 专利审查** → 上传专利申请文件（PDF/DOCX/TXT），可选上传对比文件并标记用途
3. **▶️ 开始审查** → 系统执行 6 项审查，实时显示 LLM 推理进度
4. **📊 查看报告** → 查看 / 下载 HTML 或 Markdown 格式报告

---

### 📺 本地桌面端（PyQt5）

除 Web 端外，项目还提供基于 **PyQt5** 的本地桌面应用，无需浏览器即可运行，支持离线操作和本地文件管理。

#### 环境要求

- Python 3.10+
- PyQt5
- conda 环境 `swift`（推荐）

#### 安装

```bash
# 使用 conda 环境（推荐）
conda activate swift
pip install PyQt5 mammoth PyMuPDF

# 或手动指定路径
export PATH=/home/user/miniconda3/envs/swift/bin:$PATH
```

#### 运行

```bash
cd PatentPreOne
python3 qt/main.py
```

支持无图形界面环境（CI/远程服务器）的 offscreen 模式：

```bash
cd PatentPreOne && QT_QPA_PLATFORM=offscreen python3 qt/main.py
```

#### 桌面端功能（9 个标签页）

| # | 标签页 | 功能 |
|---|--------|------|
| 1 | 📋 预审案件管理 | 案件 CRUD、文件附加（选择/打开/预览/清除）、Word/PDF 预览 |
| 2 | 🔌 API 管理 | LLM 配置增删改查、连接测试、故障诊断、本地 API 启停 |
| 3 | 📁 申请管理 | 创建申请记录、6 类文件槽位、文件对话框选择 |
| 4 | 📄 专利审查 | 加载专利文件、管理对比文件、分步检查、异步 Pipeline 执行 |
| 5 | 📊 审查报告 | 历史任务查询、报告 HTML 查看 |
| 6 | 📖 使用帮助 | 静态帮助文档 |
| 7 | ⚡ 快速比对 | 新颖性/创造性权利要求快速比对（无需完整文件） |
| 8 | 🔍 形式检查+校对 | PDF 形式缺陷检查 + 三层文本质量校对 + 置信度阈值滑块 |
| 9 | 💬 AI 对话 | 流式聊天、模型选择、对话历史 |

#### 架构说明

桌面端与 Web 端共用 `src/` 业务逻辑层（解析器、审查 Agent、LLM 客户端、报告生成器等），UI 层独立。

```
qt/
├── main.py              # 入口
├── main_window.py       # 主窗口（QTabWidget + 9 个标签页）
├── tabs/                # 各标签页实现
│   ├── case_manager.py  #   案件管理（自定义 QDialog 支持中文输入法）
│   ├── api_manage.py    #   API 配置管理
│   ├── application.py   #   申请管理
│   ├── patent_exam.py   #   专利审查
│   ├── report.py        #   审查报告
│   ├── help.py          #   使用帮助
│   ├── quick_compare.py #   快速比对
│   ├── formality.py     #   形式检查 + 校对
│   └── chat.py          #   AI 对话
├── widgets/             # 可复用组件
│   ├── preview_panel.py #   文件预览面板（PDF/Word）
│   └── file_row.py      #   文件行组件（选择/打开/预览/清除）
├── workers/             # QThread 工作线程
│   ├── base_worker.py   #   通用异步/同步/流式 Worker
│   ├── exam_worker.py   #   专利审查 Pipeline Worker
│   └── chat_worker.py   #   AI 对话流式 Worker
└── dialogs/             # 自定义对话框（预留）
```

#### 输入法支持

桌面端已预设 Linux 中文输入法（fcitx/ibus）的自动检测与加载。如遇到无法切换中文输入法，可手动设置：

```bash
export QT_IM_MODULE=fcitx
python3 qt/main.py
```

---

### 💾 文件管理

桌面端提供完整的预审案件文件管理功能：

- **案件 CRUD**：创建/编辑/删除案件记录，数据持久化至 `data/cases.db`
- **文件槽位**：每个案件可关联多个文件类型（申请 PDF、申请 Word、答复 OA 等），通过 `QFileDialog` 选择本地路径（不复制文件）
- **文件预览**：Word 文件通过 mammoth 转为 HTML 预览，PDF 通过 PyMuPDF 渲染为图片预览
- **直接打开**：通过 `QDesktopServices.openUrl` 调用系统默认编辑器打开文件
- **路径管理**：仅存储文件原始路径，不产生冗余副本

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
├── qt/                          # PyQt5 桌面端（9 个标签页）
│   ├── main.py                  #   入口（IME 自动检测）
│   ├── main_window.py           #   主窗口
│   ├── tabs/                    #   标签页实现
│   ├── widgets/                 #   可复用组件（预览面板、文件行）
│   └── workers/                 #   QThread 工作线程
├── config/
│   └── prompts/                 # 6 个 Agent + 权利要求解析的系统提示词
├── data/                        # 运行时数据（自动创建）
│   └── tasks/                   #   审查任务数据库 & HTML 报告
├── tests/
│   └── test_qt_imports.py       #   Qt 模块导入烟雾测试
└── manual_test_cases/           # 手动测试用例
```

---

## ⚙️ 技术栈 | Tech Stack

| 组件 | 选型 |
|------|------|
| Web UI | [Gradio](https://gradio.app/) 6.x |
| 桌面端 | [PyQt5](https://pypi.org/project/PyQt5/) 5.15 |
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

CC BY-NC-SA 4.0 — 详见 [LICENSE](LICENSE) 文件。

作者：城砖 | B站：城砖 | 微信公众号：城砖

---

## ⭐ Star & Share

如果这个项目对你有帮助，欢迎点亮右上角的 Star！你的支持是持续改进的动力。

[![Star History Chart](https://api.star-history.com/svg?repos=your-username/PatentPreOne&type=Date)](https://star-history.com/#your-username/PatentPreOne&Date)
