from __future__ import annotations

import json
import os
import sqlite3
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
DB_PATH_DEFAULT = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "app.db"
)


class APIConfigManager:
    def __init__(
        self,
        config_path: str = DEFAULT_CONFIG_PATH,
        user_id: Optional[str] = None,
        db_path: Optional[str] = None,
    ):
        self.config_path = config_path
        self.configs: list[APIConfig] = []
        self._user_id = user_id
        self._db_path = db_path or DB_PATH_DEFAULT
        if user_id:
            self._init_db()
        self._load()

    def _init_db(self):
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS api_configs (
                    user_id    TEXT NOT NULL,
                    name       TEXT NOT NULL,
                    base_url   TEXT NOT NULL,
                    api_key    TEXT DEFAULT '',
                    model      TEXT DEFAULT '',
                    is_active  INTEGER DEFAULT 1,
                    timeout    INTEGER DEFAULT 120,
                    PRIMARY KEY (user_id, name)
                )
            """)

    def _load(self):
        if self._user_id:
            self._load_from_db()
            return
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

    def _load_from_db(self):
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM api_configs WHERE user_id=? ORDER BY name",
                (self._user_id,),
            ).fetchall()
            self.configs = []
            for r in rows:
                self.configs.append(APIConfig(
                    name=r["name"],
                    base_url=r["base_url"],
                    api_key=r["api_key"],
                    model=r["model"],
                    is_active=bool(r["is_active"]),
                    timeout=r["timeout"],
                ))

    def _save(self):
        if self._user_id:
            self._save_to_db()
            return
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump([c.to_dict() for c in self.configs], f, ensure_ascii=False, indent=2)

    def _save_to_db(self):
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("DELETE FROM api_configs WHERE user_id=?", (self._user_id,))
            for c in self.configs:
                conn.execute(
                    "INSERT INTO api_configs (user_id, name, base_url, api_key, model, is_active, timeout) VALUES (?,?,?,?,?,?,?)",
                    (self._user_id, c.name, c.base_url, c.api_key, c.model, 1 if c.is_active else 0, c.timeout),
                )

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
