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
        mgr.add(APIConfig(name=name, base_url=base_url, api_key=api_key, model=model_name))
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


async def diagnose_connection(raw_url: str, api_key: str) -> str:
    """详细诊断 API 连接，返回完整异常链"""
    import httpx as _httpx
    from openai import AsyncOpenAI as _AsyncOpenAI
    import openai as _openai

    parts = []
    def log(msg: str) -> None:
        parts.append(msg)

    log("=" * 50)
    log("🔬 API 连接诊断")
    log("=" * 50)
    log(f"Python:          {__import__('sys').version}")
    log(f"openai:          {_openai.__version__}")
    log(f"httpx:           {_httpx.__version__}")
    log("")
    log(f"[原始 URL] repr: {raw_url!r}")
    log(f"[原始 URL] bytes: {raw_url.encode('utf-8')!r}")
    log(f"[原始 URL] 长度:  {len(raw_url)} 字符")
    _cleaned_display = _RE_NONPRINT.sub('', raw_url).strip()
    log(f"[清洗后 URL]:     {_cleaned_display!r}")
    log("")

    # httpx 直连测试 (原始 URL 清洗后)
    cleaned = _RE_NONPRINT.sub('', raw_url).strip()
    if not cleaned.startswith(('http://', 'https://')):
        cleaned = 'http://' + cleaned
    test_urls = [cleaned.rstrip("/") + "/v1"]
    if 'localhost' in cleaned:
        test_urls.append(cleaned.replace('localhost', '127.0.0.1').rstrip("/") + "/v1")

    for label, url in [("localhost", test_urls[0])] + ([("127.0.0.1", test_urls[1])] if len(test_urls) > 1 else []):
        log(f"[httpx 直连] {label}: {url}")
        try:
            async with _httpx.AsyncClient(timeout=5) as c:
                resp = await c.get(url + "/models", timeout=5)
                log(f"  [OK] GET /v1/models → {resp.status_code}")
                log(f"  响应: {resp.text[:200]}")
        except Exception as e:
            log(f"  [FAIL] {type(e).__name__}: {e}")
            _walk_cause(e, log, "  ")
        log("")

    # AsyncOpenAI 测试 (localhost)
    from src.llm.client import LLMClient, _sanitize_url
    from src.llm.config_manager import APIConfig

    log("[AsyncOpenAI] 使用清洗后 URL 测试")
    safe_url = _sanitize_url(raw_url)
    log(f"  _sanitize_url 输出: {safe_url!r}")
    config = APIConfig(name="诊断", base_url=safe_url, api_key=api_key, model="test")
    try:
        client = LLMClient(config)
        log("  [OK] 客户端初始化成功")
    except Exception as e:
        log(f"  [FAIL] 初始化失败: {type(e).__name__}: {e}")
        _walk_cause(e, log, "  ")
        log("")
        return "\n".join(parts)

    try:
        models = await client.client.models.list()
        model_ids = [m.id for m in models.data]
        log(f"  [OK] models.list() → {model_ids}")
    except Exception as e:
        log(f"  [FAIL] models.list() → {type(e).__name__}: {e}")
        _walk_cause(e, log, "  ")
        model_ids = []

    if model_ids:
        config2 = APIConfig(name="诊断2", base_url=safe_url, api_key=api_key, model=model_ids[0])
        try:
            client2 = LLMClient(config2)
            resp = await client2.client.chat.completions.create(
                model=model_ids[0], messages=[{"role":"user","content":"OK"}], max_tokens=5
            )
            log(f"  [OK] chat 测试 → {resp.choices[0].message.content}")
        except Exception as e:
            log(f"  [FAIL] chat 测试 → {type(e).__name__}: {e}")
            _walk_cause(e, log, "  ")

    log("")
    log("=" * 50)
    return "\n".join(parts)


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
