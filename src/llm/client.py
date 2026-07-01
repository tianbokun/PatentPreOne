import asyncio
import logging
import re
import traceback
from typing import TYPE_CHECKING, AsyncIterator, Callable, Optional

import httpx
from openai import AsyncOpenAI, APIError, APITimeoutError

from .config_manager import APIConfig

if TYPE_CHECKING:
    from .provider_registry import ProviderRegistry

logger = logging.getLogger(__name__)


def _sanitize_url(raw: str) -> str:
    """清洗 URL：去掉不可见字符，补协议前缀"""
    cleaned = re.sub(r'[^\x20-\x7E]', '', raw).strip()
    if not cleaned.startswith(('http://', 'https://')):
        cleaned = 'http://' + cleaned
    return cleaned


class LLMClient:
    def __init__(self, config: APIConfig):
        self.config = config
        base_url = _sanitize_url(config.base_url).rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        read_timeout = config.timeout if config.timeout and config.timeout > 0 else 1800
        if read_timeout < 300:
            logger.warning("config.timeout=%ds 过短, 提升至 1800s (CPU 推理较慢)", read_timeout)
            read_timeout = 1800
        self.client = AsyncOpenAI(
            base_url=base_url,
            api_key=config.api_key or "sk-placeholder",
            timeout=httpx.Timeout(connect=30, read=read_timeout, write=30, pool=30),
        )

    async def chat(
        self,
        messages: list[dict],
        temperature: float = 0.3,
        max_tokens: int = 4096,
        response_format: Optional[dict] = None,
    ) -> str:
        kwargs = dict(
            model=self.config.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        if response_format:
            kwargs["response_format"] = response_format

        try:
            resp = await self.client.chat.completions.create(**kwargs)
            return resp.choices[0].message.content or ""
        except APITimeoutError:
            raise RuntimeError(f"API 请求超时 (>{self.config.timeout}s)")
        except APIError as e:
            raise RuntimeError(f"API 错误 ({e.status_code}): {e.message}")
        except Exception as e:
            raise RuntimeError(f"LLM 调用失败: {str(e)}")

    async def chat_stream(
        self,
        messages: list[dict],
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        try:
            resp = await self.client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in resp:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta and delta.content:
                    yield delta.content
        except APITimeoutError:
            logger.exception("LLM stream timed out")
            raise RuntimeError(f"API 请求超时 (>{self.config.timeout}s)")
        except APIError as e:
            logger.exception(f"LLM stream API error: {e.status_code} {e.message}")
            raise RuntimeError(f"API 错误 ({e.status_code}): {e.message}")
        except Exception as e:
            logger.exception("LLM stream failed unexpectedly")
            exc_type = type(e).__name__
            exc_msg = str(e) or f"{exc_type}（未收到数据）"
            timeout_info = f" [模型={self.config.model} read={self.config.timeout}s]"
            raise RuntimeError(f"LLM 流式调用失败 [{exc_type}]: {exc_msg}{timeout_info}")

    async def chat_stream_with_callback(
        self,
        messages: list[dict],
        on_token: Callable[[str], None],
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> str:
        full = ""
        async for token in self.chat_stream(messages, temperature, max_tokens):
            full += token
            on_token(token)
        return full

    async def test_connection(self) -> str:
        try:
            resp = await self.client.chat.completions.create(
                model=self.config.model,
                messages=[{"role": "user", "content": "回复 OK"}],
                max_tokens=10,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            raise RuntimeError(f"连接测试失败: {str(e)}")

    async def fetch_models(self) -> list[str]:
        try:
            resp = await self.client.models.list()
            return [m.id for m in resp.data]
        except Exception:
            raise RuntimeError(
                "该 API 不支持自动获取模型列表，请手动输入模型名称。"
            )

    @staticmethod
    async def test_config(config: APIConfig) -> str:
        client = LLMClient(config)
        return await client.test_connection()

    @staticmethod
    async def test_and_fetch_models(config: APIConfig) -> tuple[str, list[str]]:
        client = LLMClient(config)
        try:
            models = await client.fetch_models()
        except RuntimeError:
            models = []
        if models:
            config.model = models[0]
            client = LLMClient(config)
        try:
            result = await client.test_connection()
            return result, models
        except RuntimeError as e:
            if models:
                raise
            raise RuntimeError(
                f"连接测试失败且无法获取模型列表: {e}\n"
                "请确认 URL 和 API Key 正确，并在添加后手动输入模型名称。"
            )


class LLMManager:
    def __init__(
        self,
        configs: list[APIConfig],
        provider_registry: Optional["ProviderRegistry"] = None,
    ):
        self.configs = configs
        self._client_cache: dict[str, LLMClient] = {}
        self.provider_registry = provider_registry

    def get_client(self, name: Optional[str] = None) -> LLMClient:
        if name:
            config = next((c for c in self.configs if c.name == name), None)
            if not config:
                raise ValueError(f"API配置 '{name}' 不存在")
        else:
            config = next((c for c in self.configs if c.is_active), None)
            if not config:
                raise ValueError("没有可用的API配置")

        if config.name not in self._client_cache:
            self._client_cache[config.name] = LLMClient(config)
        return self._client_cache[config.name]

    async def chat(
        self,
        messages: list[dict],
        model_name: Optional[str] = None,
        **kwargs,
    ) -> str:
        client = self.get_client(model_name)
        return await client.chat(messages, **kwargs)

    async def chat_stream(
        self,
        messages: list[dict],
        on_token: Optional[Callable[[str], None]] = None,
        model_name: Optional[str] = None,
        **kwargs,
    ) -> str:
        client = self.get_client(model_name)
        if on_token:
            return await client.chat_stream_with_callback(messages, on_token, **kwargs)
        return await client.chat(messages, **kwargs)

    async def chat_with_fallback(
        self,
        messages: list[dict],
        on_token: Optional[Callable[[str], None]] = None,
        **kwargs,
    ) -> str:
        errors: list[str] = []

        # Try user-configured providers first
        for config in self.configs:
            if not config.is_active:
                continue
            try:
                client = self.get_client(config.name)
                logger.info(f"LLM: trying user config '{config.name}'")
                if on_token:
                    return await client.chat_stream_with_callback(
                        messages, on_token, **kwargs
                    )
                return await client.chat(messages, **kwargs)
            except Exception as e:
                msg = f"{config.name}: {str(e)[:60]}"
                logger.warning(f"LLM: user config failed - {msg}")
                errors.append(msg)

        # Fall through system providers from registry
        if self.provider_registry:
            sorted_providers = self.provider_registry.get_sorted()
            for provider in sorted_providers:
                api_config = self.provider_registry.to_api_config(provider)
                try:
                    client = LLMClient(api_config)
                    logger.info(f"LLM: trying system provider '{provider.name}'")
                    if on_token:
                        return await client.chat_stream_with_callback(
                            messages, on_token, **kwargs
                        )
                    return await client.chat(messages, **kwargs)
                except Exception as e:
                    msg = f"{provider.name}: {str(e)[:60]}"
                    logger.warning(f"LLM: system provider failed - {msg}")
                    errors.append(msg)

        raise RuntimeError(
            f"所有 API 均不可用:\n" + "\n".join(f"  - {e}" for e in errors)
        )
