"""
预留：AI 辅助答复生成接口。
当前为桩代码。后续实现：
  - 根据案件上下文 + 模板 + 用户指令 → 流式生成答复文本
  - 对已有文本进行修改/扩写/缩写
  - 对接现有 ChatEngine / LLMManager
"""

from __future__ import annotations

from typing import AsyncGenerator


class AIAssist:
    async def generate_response(
        self, case_context: str, template: str, instruction: str,
    ) -> AsyncGenerator[str, None]:
        yield "（AI 辅助生成功能开发中，敬请期待）"

    async def revise_text(self, text: str, instruction: str) -> AsyncGenerator[str, None]:
        yield "（AI 文本修改功能开发中，敬请期待）"
