# PatentPreOne - Project Context for AI Agents

## Environment
- **Python**: 3.10 in conda env `swift`
- **LLM**: Qwen2.5-1.5B-Instruct via **llama.cpp** (port 8000, OpenAI-compatible)
- **PM2**: Manages `patentpreone` (port 7860, Gradio) + `swift-api` (port 8000)
- **OS**: KylinOS, no sudo, nosuid filesystem, 7.8GB RAM, no GPU, KYSEC security module
- **Working dir**: `/home/user/公共的/dutianbo/PatentPreOne`
- **llama.cpp**: compiled from source at `/home/user/公共的/dutianbo/llama.cpp/build/`

## GGUF Models
- 0.5B Q4_K_M: `/home/user/公共的/dutianbo/models/Qwen2.5-0.5B-Instruct/qwen0.5b-Q4_K_M.gguf` (380MB)
- 1.5B Q4_K_M: `/home/user/公共的/dutianbo/models/Qwen2.5-1.5B-Instruct/qwen1.5b-Q4_K_M.gguf` (941MB)

**Switch model**: edit `ecosystem.config.js` swift-api `args`, change the `-m` path, then `pm2 restart swift-api`.

## Key Commands
```bash
# 打包 32 位 Windows exe（唯一入口，勿用临时命令行）
bash scripts/build_x86_exe.sh   # 产物: dist/一致性检查.exe + dist/一致性检查_x86.exe

# 验证 32 位 exe（构建脚本内部已自动执行，也可单独跑）
~/miniconda3/envs/swift/bin/python scripts/verify_exe.py \
  ~/.wine8xp/drive_c/build_src/dist/ConsistencyCheck.exe \
  ~/.wine8xp/drive_c/Python37/ucrt

# Restart both services
find /home/user/公共的/dutianbo/PatentPreOne -name '*.pyc' -delete 2>/dev/null
pm2 restart patentpreone
pm2 restart swift-api
pm2 save

# Run tests
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python3 -m pytest tests/ -v

# Run lint
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python3 -m flake8 src/ app/

# Quick parser test
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python3 -c "
from src.parser.base_parser import BaseParser
import os
base = 'data/applications/7ba44c96cd4f/4c4eddd2b69e'
for f in sorted(os.listdir(base)):
    if f.endswith('.doc'):
        text = BaseParser.extract_text(os.path.join(base, f), '.doc')
        cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
        print(f'{f:25s} {len(text):5d} chars CJK={cjk:4d} ratio={cjk/max(len(text),1):.2f}')
"

# Check PM2 status & logs
pm2 list
pm2 logs patentpreone --lines 20
pm2 logs swift-api --lines 20

# Monitoring (llama.cpp version)
bash /home/user/公共的/dutianbo/monitor_llm.sh watch

# Clear Python cache
find /home/user/公共的/dutianbo/PatentPreOne -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null
```

## New Module: 预审案件管理 (case_manager)
- Path-based file management (no file copy). Added as Tab 1.
- DB: `data/cases.db` — tables `cases`, `case_files`
- `src/case_manager/models.py` — `Case`, `CaseFile` dataclasses
- `src/case_manager/db.py` — `CaseRepo` (CRUD, sort by name/date, file path registration)
- `src/case_manager/preview.py` — Word (mammoth for .docx, olefile for .doc) / PDF preview
- `src/case_manager/template.py` — Stub `TemplateManager` (预留语段模板)
- `src/case_manager/ai_interface.py` — Stub `AIAssist` (预留AI辅助)
- Requirements: `mammoth>=1.6.0`

## Key Files
- `src/parser/base_parser.py` - File parsing (PDF, .doc, .docx, .txt). .doc uses olefile UTF-16LE block extraction.
- `src/parser/han_chars.py` - **生成文件**：jieba dict.txt 词频前 4000 常用汉字静态集（运行期零依赖）。重生成：`~/miniconda3/envs/swift/bin/python scripts/gen_han_chars.py`（脚本在 `scripts/`）。
- `src/parser/patent_parser.py` - Patent document structure parsing
- `src/llm/client.py` - LLM API client with URL sanitization & diagnostic
- `app/application/api_config_service.py` - API config & connection diagnostic
- `app.py` - Gradio UI (port 7860)
- `ecosystem.config.js` - PM2 configuration
- `src/rag/embedder.py` - Embedding model: bge-base-zh-v1.5
- `.env` - API keys (placeholder "xxx")
- `ecosystem.config.js` - PM2 config with direct llama-server arguments and `LD_LIBRARY_PATH` in `env` (change `-m` arg to switch model)

## PDF Annotation Dev Tool (`qt/annotation_tool/`)
- Standalone PyQt5 tool for creating training data by annotating PDF regions
- Independent from production Gradio app; no changes to `app.py` or `main_window.py`
- DB table `pdf_annotations` in `data/cases.db` (centralized, shared with Gradio's `annotations` table)
- Issue types reuse `ISSUE_TYPE_GROUPS` from `src/annotation/db.py`

### Launch
```bash
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python3 qt/annotation_tool/main.py
```

### New Rules & Engines
- **DESC-11** (`src/formality/rules/description.py: SubjectMatterInTitleRule`): 检查发明名称是否覆盖权利要求保护的客体类别（方法/系统/设备/介质...）。对 `递交合并文档.pdf` 能检出"设备"未在名称中。
- **48 issue types** (原47，新增`发明名称未包含权利要求书保护的客体`)：`src/annotation/db.py`
- **Proofreading engine** (`src/proofreading/engine.py`): 4 layers (rule → statistical → MacBERT → LLM). MacBERT (`--csc`) 和 LLM (`--llm`) 默认关闭，因 CPU 推理较慢。LLM 不可用时静默降级。
- **MacBERT**(`src/proofreading/deep.py`): 通过 hf-mirror.com 缓存 `shibing624/macbert4csc-base-chinese` (~389MB)。PyCorrector MacBertCorrector 封装，懒加载，缺模型返回空结果。支持等长错字检测（不支待漏字/变长错误）。
- **LLM 校对**(`src/proofreading/csc_llm.py`): 调本地 `http://127.0.0.1:8000/v1/chat/completions`, 15s 超时，不可用时返回空结果。
- **DESC-10** `HasTypoRule` 已移除固定词典，仅保留可疑字符检测。错别字检测由 proofreading 引擎承担。

### Batch Eval Tool (`src/annotation/eval.py`)
```bash
# 最小可用版: 只跑 formality + proofreading rule/statistical (快)
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python -m src.annotation.eval

# 启用 MacBERT 深度扫描 (较慢, ~1-2分钟/篇)
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python -m src.annotation.eval --csc

# 启用 LLM 深度校对 (需 LLM 服务)
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. python -m src.annotation.eval --llm
```
输出每个 PDF 的标注 vs 检出命中/漏报清单+汇总覆盖率。

### Tests
```bash
cd /home/user/公共的/dutianbo/PatentPreOne && PYTHONPATH=. ~/miniconda3/envs/swift/bin/python -m pytest tests/test_pdf_annotation.py -v
```

### Notes
- Requires Python 3.10+ (`swift` conda env) for `list[dict]` type hint syntax
- The DB table `pdf_annotations` coexists independently with Gradio's `annotations` table in `data/cases.db`
- Image clips (for image-only selections) stored in `data/ann_clips/`
- MacBERT model downloads via `HF_ENDPOINT=https://hf-mirror.com` (HF blocked in China)

### Workflow
1. Open a PDF → page renders via fitz
2. Drag a rectangle on the page → text in that rect is extracted (if any)
3. Select issue type from dropdown (reuses 48-type taxonomy from Gradio)
4. Save → annotation stored in `pdf_annotations` table
5. Left panel lists all annotations for current PDF → delete / export per PDF
6. Run `python -m src.annotation.eval` to check formality coverage

## Important Notes
- **.doc file parsing**: Uses olefile to extract WordDocument stream as UTF-16LE, then finds CJK-rich blocks (>=20% CJK ratio). No antiword/catdoc needed.
- **drawings.doc**: Binary-only file with no text. Will raise ValueError which is caught gracefully by the app.
- **API URL issues**: Gradio may inject invisible/zero-width characters. `_sanitize_url()` in `client.py` strips non-printable chars and adds `http://` prefix.
- **Memory limit**: ~2-3GB free. Keep only essential services running.
- **Cache**: Chunks cache at `data/chunks.db`. Delete to force re-indexing.
- **llama.cpp**: Compiled from source (conda g++ 15.2.0). The llama-server needs `LD_LIBRARY_PATH` set to find `libgomp.so.1` (conda lib). Using Q4_K_M quantization (~380MB for 0.5B, ~941MB for 1.5B).
- **Speed**: Qwen2.5-1.5B Q4_K_M with SIMD rebuild (AVX+SSE4.2+F16C+BMI2) + 6 threads = **5.6 tok/s** (2.5× faster than the 2.2 tok/s without SIMD). Build with `-DGGML_AVX=ON -DGGML_SSE42=ON -DGGML_F16C=ON -DGGML_BMI2=ON`.
- **0.5B model also available**: Change `-m` path in `ecosystem.config.js` to use the 0.5B model. Would run at ~10 tok/s with the new SIMD build.
- **Old ms-swift backend**: Still available in `swift` conda env if needed, but deprecated.
- **KYSEC**: KylinOS security module blocks some `execvp` calls. Workaround: use system `ar`/`ranlib` for build, and `LIBRARY_PATH` for linking. Also: don't run wrapper scripts with `exec` through PM2 when `cwd` is `/tmp`; run the server binary directly in PM2 config with `LD_LIBRARY_PATH` in `env`.

## 32 位 Windows exe 打包（一致性检查）

**一律用脚本，禁止临时命令行**：`bash scripts/build_x86_exe.sh`。

- **目标机**：Windows 7（无 GetSystemTimePreciseAsFileTime、无 api-ms-win-core-path apiset）。
- **运行时**：wine8 WoW64 前缀 `~/.wine8xp` 里的 **Python 3.7**（`C:\Python37`，PyInstaller 5.13.2 + PyQt5 5.15.9）。
  - 为什么 3.7：python37.dll 不导入 `api-ms-win-core-path-l1-1-0.dll`，Win7 免垫片。python39/310 都导入 path dll，Win7 无法加载（真机报“无法定位程序输入点”/“不能运行”）。
  - 代码必须在 3.7 可跑：不得新增 3.8+ 语法（`list[str]` 注解需配 `from __future__ import annotations`，`match`、`: =`、f-string `=` 禁用）。exe 只打包 `consistency_app.py` + `qt/` + `src/`。
- **UCRT**：打包 `C:\Python37\ucrt\*.dll`（24 个正版 Win7 UCRT）。**严禁**用 wine 自带的 `system32/ucrtbase.dll`（Win10 版，导入 GetSystemTimePreciseAsFileTime）或 mingw 垫片（`~/.wine8xp/drive_c/mingw/`，无效 PE）。
- **验证闸门**（脚本内置，任一失败即终止）：PE 架构 0x14c；`scripts/verify_exe.py` 逐个 md5 比对 24 个 UCRT + **Win8+ 导入扫描**（解包 onefile，解析每个 `.pyd/.dll` 的 PE 导入表，`WaitOnAddress`/`WakeByAddressAll`/`WakeByAddressSingle`/`GetSystemTimePreciseAsFileTime` 及 `api-ms-win-core-path-l1-1-0.dll` 命中即失败——这些都是 Win8+ 接口，Win7 加载报“找不到指定的程序”）；SmokeCheck.exe 跑 smoke_test（SMOKE_OK + QI_PRESENT + total_diffs==1 + **PDF 用例 `pdf total_diffs: 0` 且 `pdf cjk>0`**）；GUI 在 wine 下 offscreen 存活（用 FIFO 管道，勿文件重定向）。
- **PDF 页眉/页脚清理机制**（`_extract_pdf`）：
  - **页眉带**：顶部区域内（top<0.3h）**跨页重复且 y 坐标一致**（±2pt）的整行文本视为页眉带（如 `权利要求书`/`说明书`/`说明书附图`/文档标题，CNIPA 实测固定 top=45.0 bottom=61.0）。只对**页眉带内**的重复行去重、保留首个。**严禁**用“顶部 30% 内重复整行保首个”的全局规则——会误删页首重复正文（P03 权利要求与 P10 说明书有 6 行同文本，y=81.5~263.5，不在页眉带内）。
  - **页脚**：页下端极端带（top>0.8h 或 bottom>0.92h）的独立数字行（页码）整体裁剪，以最靠上的一行 top 为界。
  - 实测 CNIPA PDF（40 页 A4）修复后 total_diffs：541 → 8 → 5 → **0**（`鹨顮漀…摧溞` 乱码簇已由 `_remove_binary_cjk_clusters` 修复，见下）。中途 5 处的 `0.`/`6.` 碎片实为 A 侧 `_RE_CLAIM_NUM` 误删行首小数（见下），已修；标题 2 处为章节位置差异，由 `strip_invention_title` 修。
- **normalize 空格规则**：仅 ASCII 字母/数字**之间**的单个空格保留（英文分隔）；**CJK↔ASCII 空格一律丢弃**（PDF 排版空格 `权利要求 1` == docx `权利要求1`，丢弃后对齐）；CJK↔CJK 空格为折行伪影丢弃。
- **权利要求编号剥离**（`_RE_CLAIM_NUM`）：编号后必须紧跟中文或行尾 `(?=[\u4e00-\u9fff]|$)`，**严禁**去掉该 lookahead——PDF 折行会把小数拆到行首（`0.3。`/`6.5。`），无约束时 `0.`/`6.` 被误当编号剥离导致 `0.3`→`3` 的假 diff。
- **发明名称章节位置**（`extractor.strip_invention_title`）：发明名称两侧章节归属可能不同（PDF 说明书正文以名称开头、CNIPA 规范；docx/.doc 可能落在权利要求书末尾）。以摘要首行 `^本发明(?:公开了|提供了|提供|涉及)?(一种[^，。；;：:]{2,60})` 提取名称，剥离开放在 description 首行 / claims 末行的同名行。识别失败或章节缺失时原样返回。
- **B 侧 .doc 内嵌二进制乱码簇**（`_remove_binary_cjk_clusters`）：olefile fcMin..fcMac 区间混入内嵌对象二进制，UTF-16LE 解码后部分字节恰好落在 CJK 区（`鹨顮溞漀嬀` 等生僻字，jieba 词频排名 7000+）。真实中文**没有词间空格**，故"被空格隔开的 token 内生僻字占比≥40% 且合并后长度≥10、存在重复≥2 次二元组"的连续 token 簇即二进制残余，整体删除。参照集 `COMMON_HAN`=前 4000 常用字；真实正文覆盖 99.8%、0 误删（实测 A 侧 PDF 26831 字 0 命中，乱码簇 54 字符精确清除）。**勿删除/替换 han_chars.py**，改阈值需先跑 `scripts/gen_han_chars.py` 与全量回归。
- **WPS 兼容包（docm 内容类型）**：WPS 保存的文件可能把 `[Content_Types].xml` 的 `/word/document.xml` 声明为 `application/vnd.ms-word.document.macroEnabled.main+xml`（.docm）而非标准 docx 类型，python-docx 直接拒绝（`ValueError: ... is not a Word file`），且此类文件在 Word/Win7 上"无法打开"。`_extract_docx` 捕获后经 `_repair_docx_bytes` 修正内容类型→内存重建→`Document(BytesIO)` 解析（无临时文件）；`BaseParser.repair_docx(src,dst)` 生成可被 Word 打开的规范副本。`extract_text` **先按魔数路由**（`PK\x03\x04`→docx、`\xD0\xCF\x11\xE0`→doc、`%PDF`→pdf）再按扩展名兜底——WPS 文件被改名成 `.doc`/`.docx` 均能正确解析（同名"副本.doc"与".docx"字节完全相同）。`_extract_docx` 输出会剥离 `\ufeff` BOM 伪影。
- **实测**：A=CNIPA PDF vs B=`新建 Microsoft Word 文档.doc` → **total_diffs 0**（乱码修复后归零）；A vs WPS `形式检查报告….docx` → 2 处均为真实内容差（`图 1/2/3` 图注 + BOM 已剥离），非解析问题。
- **回归**：`tests/test_wps_docm.py`（macroEnabled 解析/魔数路由/repair_docx/BOM/乱码簇清除 7 例）；乱码簇真实数据样本见该测试 `JUNK`。
- **PDF 比对**：exe 支持 `.pdf`（`_extract_pdf` 用 pdfplumber）。`C:\Python37` 已装 `pdfplumber 0.9.0` + `pdfminer.six 20221105` + `Pillow 9.5.0` + **`cryptography 3.4.8`（钉死，勿升级）**，均有 cp37-win32 wheel。**cryptography 为什么钉 3.4.8**：pdfminer 的 `pdfdocument.py` 在模块顶层 `import cryptography`，`import pdfplumber` 即触发加载其编译后端；cryptography≥35 改用 Rust 后，`_rust.pyd` 从 `api-ms-win-core-synch-l1-2-0.dll` 导入 `WaitOnAddress`/`WakeByAddressAll`/`WakeByAddressSingle`（**仅 Win8+**），Win7 真机比对 PDF 报 `ImportError: DLL load failed: 找不到指定的程序`。3.4.8 是最后一个纯 CFFI+OpenSSL 后端且带 win32 cp37 wheel 的版本（`_openssl.pyd` 静态链接 OpenSSL 1.1.1，无独立 libcrypto DLL，无 `_rust.pyd`）。升级 cryptography 后**必须**重跑 `scripts/build_x86_exe.sh`，其内置 Win8+ 导入扫描会拦截此类回归。**excludes 只留 `['fitz','PyQt5.QtDBus']`**（build_x86_exe.sh 两处 spec、`一致性检查.spec`、`build_windows.bat` 已同步，勿再把 pdfplumber/pdfminer/PIL 加回）。
- **PDF 测试数据**：构建脚本第 2 步用 swift 环境 reportlab（`UnicodeCIDFont('STSong-Light')`）生成 `$BS/testdata/{c.pdf,c.txt}`（**2 页**：重复页眉标题+页码页脚+`权利要求 1.` 空格；c.txt 为去页眉/页码后的干净参照，smoke 断言 total_diffs==0 且 cjk>0）。**注意**：`showPage()` 会重置字体状态，每页必须重新 `setFont`（否则第 2 页会落到 `/F3 ZapfDingbats` 输出乱码）。reportlab 是 Linux 端工具依赖，勿装入 wine python37。
- **wine 调用铁律**：wine 命令的 stdout 只能走**管道**（`| tee` / `$(...)` / `| cat > file`），直接重定向到文件会触发 python `init_sys_streams: WinError 6` 假死（仅 wine 环境问题，真机无影响）。后台存活类测试用 FIFO：`mkfifo f; cat f > log &` 再让 wine `> f 2>&1 &`，`kill -0` 判活。
- **rsync 铁律**：同步 `qt/`、`src/` 时**禁用 `--delete`**（会误删 build_src 里的 testdata/smoke_test/spec）。先 `rm -rf $BS/src $BS/qt` 再 `rsync -a`。
- **testdata**：`~/.wine8xp/drive_c/build_src/testdata/{a.docx,b.docx,claims.doc,sample.wps,c.pdf,c.txt}`（勿删；c.pdf/c.txt 由构建脚本自动生成，a/b/claims/sample 丢了可从 `~/.wine/drive_c/build_src/testdata/` 恢复）。
- **回归单测**：`tests/test_isolated_cjk.py` 覆盖 `_remove_isolated_cjk` 的 `且` 保留/二进制乱码剔除；`tests/test_pdf_clean.py` 覆盖页眉带去重/页码裁剪/空格规则/端到端 total_diffs==0（reportlab 生成 2 页 PDF）。
