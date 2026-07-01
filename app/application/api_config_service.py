import re
import traceback as tb_module
import httpx
from openai import APIConnectionError, APIError

_RE_NONPRINT = re.compile(r'[^\x20-\x7E]')

from app.settings import get_api_manager
from src.llm.config_manager import APIConfig
from src.llm.client import LLMClient


def list_configs(user_id: str) -> list[list]:
    mgr = get_api_manager(user_id)
    configs = mgr.get_all()
    rows = []
    for c in configs:
        status = "✓ 可用" if c.is_active else "✗ 禁用"
        rows.append([c.name, c.base_url, c.model, status])
    return rows


def add_config(user_id: str, name, base_url, api_key, model, model_fallback) -> tuple[str, list[list]]:
    mgr = get_api_manager(user_id)
    model_name = model if model and model != "(无可用模型)" else model_fallback
    if not name or not base_url or not api_key or not model_name:
        return "请填写所有字段", list_configs(user_id)
    try:
        mgr.add(APIConfig(name=name, base_url=base_url, api_key=api_key, model=model_name, timeout=1800))
        return f"✅ 已添加: {name}", list_configs(user_id)
    except ValueError as e:
        return f"❌ {e}", list_configs(user_id)


def remove_config(user_id: str, name) -> list[list]:
    mgr = get_api_manager(user_id)
    mgr.remove(name)
    return list_configs(user_id)


def update_config(user_id: str, name: str, new_model: str) -> tuple[str, list[list]]:
    mgr = get_api_manager(user_id)
    config = mgr.get_by_name(name)
    if not config:
        return "❌ 未找到配置", list_configs(user_id)
    if not new_model:
        return "❌ 请输入新模型名称", list_configs(user_id)
    updated = APIConfig(
        name=config.name, base_url=config.base_url, api_key=config.api_key,
        model=new_model, is_active=config.is_active, timeout=config.timeout,
    )
    mgr.update(name, updated)
    return f"✅ 已更新: {name} → 模型 {new_model}", list_configs(user_id)


async def test_connection(name, base_url, api_key) -> tuple[str, list[str]]:
    config = APIConfig(name=name, base_url=base_url, api_key=api_key, model="test")
    try:
        result, models = await LLMClient.test_and_fetch_models(config)
        if models:
            models.sort()
            msg = f"✅ 连接成功！可用模型 ({len(models)} 个)"
        else:
            msg = f"✅ 连接成功: {result}\n⚠️ 不支持自动获取模型列表，请手动输入"
        return msg, models
    except Exception as e:
        return f"❌ 连接失败: {str(e)}", []


async def diagnose_connection(raw_url: str, api_key: str):
    """详细诊断 API 连接，逐步 yield 结果"""
    import httpx as _httpx
    from openai import AsyncOpenAI as _AsyncOpenAI
    import openai as _openai

    parts = []
    def emit(msg: str) -> None:
        parts.append(msg)

    def flush():
        return "\n".join(parts)

    emit("=" * 50)
    emit("🔬 API 连接诊断")
    emit("=" * 50)
    emit(f"Python:          {__import__('sys').version}")
    emit(f"openai:          {_openai.__version__}")
    emit(f"httpx:           {_httpx.__version__}")
    emit("")
    emit(f"[原始 URL] repr: {raw_url!r}")
    yield flush()

    # 统一 URL 规范化
    cleaned = _RE_NONPRINT.sub('', raw_url).strip()
    if not cleaned.startswith(('http://', 'https://')):
        cleaned = 'http://' + cleaned
    models_endpoint = cleaned.rstrip("/")
    if not models_endpoint.endswith("/v1"):
        models_endpoint += "/v1"

    # ====== 步骤 1: httpx 直连 ======
    emit("")
    emit("=" * 40)
    emit("📡 步骤 1: httpx 直连测试")
    emit("=" * 40)
    test_urls = [models_endpoint]
    if 'localhost' in models_endpoint:
        test_urls.append(models_endpoint.replace('localhost', '127.0.0.1'))

    for label, url in [("localhost", test_urls[0])] + ([("127.0.0.1", test_urls[1])] if len(test_urls) > 1 else []):
        emit(f"[httpx 直连] {label}: {url}")
        try:
            async with _httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(url + "/models", timeout=10)
                emit(f"  [OK] GET /v1/models → {resp.status_code}")
                emit(f"  响应: {resp.text[:200]}")
        except Exception as e:
            emit(f"  [FAIL] {type(e).__name__}: {e}")
            _walk_cause(e, emit, "  ")
        emit("")
    yield flush()

    # ====== 步骤 2: AsyncOpenAI 初始化 & models.list ======
    emit("=" * 40)
    emit("🔌 步骤 2: AsyncOpenAI 客户端测试")
    emit("=" * 40)
    emit(f"  规范化 URL: {models_endpoint!r}")
    try:
        diag_client = _AsyncOpenAI(
            base_url=models_endpoint,
            api_key=api_key or "sk-placeholder",
            timeout=_httpx.Timeout(connect=10, read=600, write=10, pool=10),
        )
        emit("  [OK] 客户端初始化成功")
    except Exception as e:
        emit(f"  [FAIL] 初始化失败: {type(e).__name__}: {e}")
        _walk_cause(e, emit, "  ")
        emit("")
        yield flush()
        return
    yield flush()

    try:
        models = await diag_client.models.list()
        model_ids = [m.id for m in models.data]
        emit(f"  [OK] models.list() → {model_ids}")
    except Exception as e:
        emit(f"  [FAIL] models.list() → {type(e).__name__}: {e}")
        _walk_cause(e, emit, "  ")
        model_ids = []
    yield flush()

    # ====== 步骤 3: 完整对话测试 ======
    if model_ids:
        emit("")
        emit("=" * 40)
        emit("💬 步骤 3: 完整对话测试")
        emit("=" * 40)
        import time as _time
        t0 = _time.time()

        messages = [
            {"role": "user", "content": "请用一句话介绍你自己。"},
        ]
        emit("")
        emit("[INPUT] messages:")
        for m in messages:
            emit(f"  {m['role']}: {m['content'][:80]}")
        emit("---")
        yield flush()

        try:
            resp = await diag_client.chat.completions.create(
                model=model_ids[0],
                messages=messages,
                max_tokens=100,
                temperature=0.3,
            )
            elapsed = _time.time() - t0
            content = resp.choices[0].message.content or ""
            usage = resp.usage
            tokens_out = usage.completion_tokens if usage else 0
            tokens_in = usage.prompt_tokens if usage else 0
            speed = tokens_out / elapsed if elapsed > 0 else 0

            emit("")
            emit(f"[OUTPUT] {content}")
            emit(f"[耗时] {elapsed:.1f}s (输入 {tokens_in} tok / 输出 {tokens_out} tok / {speed:.1f} tok/s)")
        except Exception as e:
            emit(f"  [FAIL] 对话测试 → {type(e).__name__}: {e}")
            _walk_cause(e, emit, "  ")
        yield flush()
    else:
        emit("")
        emit("⚠️ 跳过对话测试：未获取到可用模型")
        yield flush()

    emit("")
    emit("=" * 50)
    yield flush()


def _walk_cause(exc: Exception, log, indent: str = "") -> None:
    """递归打印异常链（__cause__ / __context__）"""
    seen = {id(exc)}
    current = exc
    while True:
        cause = getattr(current, '__cause__', None) or getattr(current, '__context__', None)
        if cause is None or id(cause) in seen:
            break
        seen.add(id(cause))
        log(f"{indent}╚═> {type(cause).__name__}: {cause}")
        current = cause


def get_choices(user_id: str) -> list[tuple[str, str]]:
    configs = get_api_manager(user_id).get_all()
    return [(f"{c.name} ({c.model})", c.name) for c in configs]
