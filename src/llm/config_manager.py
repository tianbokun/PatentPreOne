import json
import os
from typing import Optional
from dataclasses import dataclass, field, asdict


@dataclass
class APIConfig:
    name: str
    base_url: str
    api_key: str
    model: str
    is_active: bool = True
    timeout: int = 120

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "APIConfig":
        return cls(**d)


DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "config", "api_config.json"
)


class APIConfigManager:
    def __init__(self, config_path: str = DEFAULT_CONFIG_PATH):
        self.config_path = config_path
        self.configs: list[APIConfig] = []
        self._load()

    def _load(self):
        if os.path.exists(self.config_path):
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.configs = [APIConfig.from_dict(item) for item in data]
        else:
            self.configs = [
                APIConfig(
                    name="默认",
                    base_url="https://api.deepseek.com",
                    api_key="",
                    model="deepseek-chat",
                )
            ]
            self._save()

    def _save(self):
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump([c.to_dict() for c in self.configs], f, ensure_ascii=False, indent=2)

    def get_all(self) -> list[APIConfig]:
        return self.configs

    def get_active(self) -> list[APIConfig]:
        return [c for c in self.configs if c.is_active]

    def get_by_name(self, name: str) -> Optional[APIConfig]:
        for c in self.configs:
            if c.name == name:
                return c
        return None

    def get_first_active(self) -> Optional[APIConfig]:
        active = self.get_active()
        return active[0] if active else None

    def add(self, config: APIConfig):
        if self.get_by_name(config.name):
            raise ValueError(f"API配置名称 '{config.name}' 已存在")
        self.configs.append(config)
        self._save()

    def remove(self, name: str):
        self.configs = [c for c in self.configs if c.name != name]
        self._save()

    def update(self, name: str, config: APIConfig):
        for i, c in enumerate(self.configs):
            if c.name == name:
                self.configs[i] = config
                self._save()
                return
        raise ValueError(f"API配置 '{name}' 不存在")
