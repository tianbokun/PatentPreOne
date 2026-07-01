# PatentPreOne - Project Context for AI Agents

## Environment
- **Python**: 3.10 in conda env `swift`
- **LLM**: Qwen2.5-0.5B-Instruct via **llama.cpp** (port 8000, OpenAI-compatible)
- **PM2**: Manages `patentpreone` (port 7860, Gradio) + `swift-api` (port 8000)
- **OS**: KylinOS, no sudo, nosuid filesystem, 7.8GB RAM, no GPU, KYSEC security module
- **Working dir**: `/home/user/公共的/dutianbo/PatentPreOne`
- **llama.cpp**: compiled from source at `/home/user/公共的/dutianbo/llama.cpp/build/`

## GGUF Models
- 0.5B Q4_K_M: `/home/user/公共的/dutianbo/models/Qwen2.5-0.5B-Instruct/qwen0.5b-Q4_K_M.gguf` (380MB)
- 1.5B Q4_K_M: `/home/user/公共的/dutianbo/models/Qwen2.5-1.5B-Instruct/qwen1.5b-Q4_K_M.gguf` (941MB)

**Switch model**: edit `/home/user/公共的/dutianbo/llama.cpp/run-llama-server.sh`, change the `-m` path, then `pm2 restart swift-api`.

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

## Key Files
- `src/parser/base_parser.py` - File parsing (PDF, .doc, .docx, .txt). .doc uses olefile UTF-16LE block extraction.
- `src/parser/patent_parser.py` - Patent document structure parsing
- `src/llm/client.py` - LLM API client with URL sanitization & diagnostic
- `app/application/api_config_service.py` - API config & connection diagnostic
- `app.py` - Gradio UI (port 7860)
- `ecosystem.config.js` - PM2 configuration
- `src/rag/embedder.py` - Embedding model: bge-base-zh-v1.5
- `.env` - API keys (placeholder "xxx")
- `/home/user/公共的/dutianbo/llama.cpp/run-llama-server.sh` - Wrapper script for llama.cpp server (change `-m` to switch model)

## Important Notes
- **.doc file parsing**: Uses olefile to extract WordDocument stream as UTF-16LE, then finds CJK-rich blocks (>=20% CJK ratio). No antiword/catdoc needed.
- **drawings.doc**: Binary-only file with no text. Will raise ValueError which is caught gracefully by the app.
- **API URL issues**: Gradio may inject invisible/zero-width characters. `_sanitize_url()` in `client.py` strips non-printable chars and adds `http://` prefix.
- **Memory limit**: ~2-3GB free. Keep only essential services running.
- **Cache**: Chunks cache at `data/chunks.db`. Delete to force re-indexing.
- **llama.cpp**: Compiled from source (conda g++ 15.2.0). The llama-server needs `LD_LIBRARY_PATH` set to find `libgomp.so.1` (conda lib). Using Q4_K_M quantization (~380MB for 0.5B, ~941MB for 1.5B).
- **Speed**: ~5 tok/s on this CPU with Qwen2.5-0.5B-Instruct Q4_K_M (4 threads). ~2x faster than the old PyTorch/ms-swift backend.
- **1.5B model available**: Can be switched in `run-llama-server.sh`. Expected ~2-3 tok/s with better quality.
- **Old ms-swift backend**: Still available in `swift` conda env if needed. Run `pm2 delete swift-api && pm2 start ecosystem.config.js --only swift-api` with old config.
- **KYSEC**: KylinOS security module blocks some `execvp` calls. Workaround: use system `ar`/`ranlib` for build, and `LIBRARY_PATH` for linking.
