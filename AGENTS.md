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
