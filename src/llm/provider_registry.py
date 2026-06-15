import os
import logging
from typing import Optional

from openai import AsyncOpenAI, APIError, APITimeoutError

from src.llm.provider_config import ProviderConfig, BUILTIN_PROVIDERS
from src.llm.config_manager import APIConfig

logger = logging.getLogger(__name__)


class ProviderRegistry:
    def __init__(self, providers: Optional[list[ProviderConfig]] = None):
        self._providers = providers or BUILTIN_PROVIDERS
        self._cache: dict[str, AsyncOpenAI] = {}

    @classmethod
    def from_env(cls) -> "ProviderRegistry":
        return cls()

    def get_all(self) -> list[ProviderConfig]:
        return list(self._providers)

    def get_active(self) -> list[ProviderConfig]:
        active = []
        for p in self._providers:
            key = os.environ.get(p.api_key_env, "")
            if key and not key.startswith("sk-your"):
                active.append(p)
        return active

    def get_sorted(self) -> list[ProviderConfig]:
        return sorted(self.get_active(), key=lambda p: p.priority)

    def get_by_name(self, name: str) -> Optional[ProviderConfig]:
        for p in self._providers:
            if p.name == name:
                return p
        return None

    def to_api_config(self, provider: ProviderConfig) -> APIConfig:
        return APIConfig(
            name=provider.name,
            base_url=provider.base_url,
            api_key=os.environ.get(provider.api_key_env, ""),
            model=os.environ.get(
                f"{provider.api_key_env.rsplit('_', 2)[0]}_MODEL",
                provider.default_model,
            ),
            is_active=True,
            timeout=120,
        )

    async def test_provider(self, provider: ProviderConfig) -> tuple[bool, str]:
        api_key = os.environ.get(provider.api_key_env, "")
        if not api_key:
            return False, "未配置 API Key"

        model = os.environ.get(
            f"{provider.api_key_env.rsplit('_', 2)[0]}_MODEL",
            provider.default_model,
        )

        try:
            client = AsyncOpenAI(
                base_url=provider.base_url.rstrip("/") + "/v1",
                api_key=api_key,
                timeout=30,
            )
            resp = await client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "回复 OK"}],
                max_tokens=10,
            )
            content = resp.choices[0].message.content or ""
            return True, content
        except APITimeoutError:
            return False, "连接超时"
        except APIError as e:
            return False, f"API 错误 ({e.status_code}): {e.message}"
        except Exception as e:
            return False, f"错误: {str(e)[:80]}"


_registry: Optional[ProviderRegistry] = None


def get_provider_registry() -> ProviderRegistry:
    global _registry
    if _registry is None:
        _registry = ProviderRegistry.from_env()
    return _registry


def reset_provider_registry():
    global _registry
    _registry = None
