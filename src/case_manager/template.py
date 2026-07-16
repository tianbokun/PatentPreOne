from __future__ import annotations

from .db import CaseRepo, DEFAULT_TEMPLATE_ITEMS


class TemplateManager:
    """文件清单模板管理 — 全局共享的文件类型模板配置。"""

    def __init__(self):
        self._repo = CaseRepo()

    def list_templates(self) -> list[dict]:
        return self._repo.list_templates()

    def get_template(self, template_id: str) -> dict:
        return self._repo.get_template(template_id)

    def save_template(self, name: str, items: list[dict], set_default: bool = False) -> str:
        return self._repo.save_template(name, items, set_default)

    def update_template(self, template_id: str, name: str, items: list[dict],
                        set_default: bool = False) -> bool:
        return self._repo.update_template(template_id, name, items, set_default)

    def delete_template(self, template_id: str) -> bool:
        return self._repo.delete_template(template_id)

    def get_default_template(self) -> dict:
        return self._repo.get_default_template()

    def set_default_template(self, template_id: str) -> bool:
        return self._repo.set_default_template(template_id)

    def get_default_items(self) -> list[dict]:
        tmpl = self._repo.get_default_template()
        if tmpl:
            return tmpl["items"]
        return list(DEFAULT_TEMPLATE_ITEMS)

    def render(self, template: str, context: dict) -> str:
        return template
