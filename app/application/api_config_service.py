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


def get_choices(user_id: str) -> list[tuple[str, str]]:
    configs = get_api_manager(user_id).get_all()
    return [(f"{c.name} ({c.model})", c.name) for c in configs]
