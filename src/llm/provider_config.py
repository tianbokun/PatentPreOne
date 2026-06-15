from dataclasses import dataclass
from typing import Optional


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    api_key_env: str
    default_model: str
    priority: int = 10

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "default_model": self.default_model,
            "priority": self.priority,
        }


BUILTIN_PROVIDERS: list[ProviderConfig] = [
    ProviderConfig(
        name="siliconflow",
        base_url="https://api.siliconflow.cn",
        api_key_env="SILICONFLOW_API_KEY",
        default_model="Qwen/Qwen2.5-7B-Instruct",
        priority=10,
    ),
    ProviderConfig(
        name="bailian",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key_env="BAILIAN_API_KEY",
        default_model="qwen2.5-7b-instruct",
        priority=20,
    ),
    ProviderConfig(
        name="zhipu",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        api_key_env="ZHIPU_API_KEY",
        default_model="glm-4-flash",
        priority=30,
    ),
    ProviderConfig(
        name="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        default_model="qwen/qwen-2.5-7b-instruct",
        priority=40,
    ),
    ProviderConfig(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        default_model="qwen-2.5-32b",
        priority=50,
    ),
]
