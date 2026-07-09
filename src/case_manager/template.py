"""
预留：语段模板管理 — 全局共享的文本模板，辅助答复文件生成。
当前为桩代码，返回占位信息。后续实现：
  - 模板 CRUD（列表/新增/编辑/删除）
  - 模板变量替换 ({case_name}, {applicant}, {claims}...)
  - 模板分类与搜索
"""

from __future__ import annotations


class TemplateManager:
    def __init__(self):
        self._templates: list[dict] = []

    def list_templates(self) -> list[dict]:
        return self._templates

    def get_template(self, template_id: str) -> str:
        return ""

    def save_template(self, name: str, content: str) -> str:
        return ""

    def delete_template(self, template_id: str) -> bool:
        return False

    def render(self, template: str, context: dict) -> str:
        return template
