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
- **验证闸门**（脚本内置，任一失败即终止）：PE 架构 0x14c；`scripts/verify_exe.py` 逐个 md5 比对 24 个 UCRT；SmokeCheck.exe 跑 smoke_test（SMOKE_OK + QI_PRESENT + total_diffs==1）；GUI 在 wine 下 offscreen 存活。
- **wine 调用铁律**：wine 命令的 stdout 只能走**管道**（`| tee` / `$(...)` / `| cat > file`），直接重定向到文件会触发 python `init_sys_streams: WinError 6` 假死（仅 wine 环境问题，真机无影响）。
- **rsync 铁律**：同步 `qt/`、`src/` 时**禁用 `--delete`**（会误删 build_src 里的 testdata/smoke_test/spec）。先 `rm -rf $BS/src $BS/qt` 再 `rsync -a`。
- **testdata**：`~/.wine8xp/drive_c/build_src/testdata/{a.docx,b.docx,claims.doc,sample.wps}`（勿删；丢了可从 `~/.wine/drive_c/build_src/testdata/` 恢复）。
- **回归单测**：`tests/test_isolated_cjk.py` 覆盖 `_remove_isolated_cjk` 的 `且` 保留/二进制乱码剔除。
