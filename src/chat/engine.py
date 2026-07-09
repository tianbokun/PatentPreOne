import logging
from typing import AsyncGenerator, Optional

from src.llm.client import LLMManager
from src.chat.interfaces import ChatHook

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = "你是一个专利审查领域的AI助手。你可以回答专利相关的问题，帮助分析专利文件，解释专利法律法规等。"


class ChatEngine:
    def __init__(self, llm_manager: LLMManager, model_name: Optional[str] = None):
        self.llm_manager = llm_manager
        self.model_name = model_name
        self.system_prompt = DEFAULT_SYSTEM_PROMPT
        self.hooks: list[ChatHook] = []

    def register_hook(self, hook: ChatHook) -> None:
        self.hooks.append(hook)

    def unregister_hook(self, hook: ChatHook) -> None:
        if hook in self.hooks:
            self.hooks.remove(hook)

    def _build_system_prompt(self) -> str:
        contexts = [h.get_context() for h in self.hooks]
        contexts = [c for c in contexts if c]
        if contexts:
            return self.system_prompt + "\n\n" + "\n".join(contexts)
        return self.system_prompt

    def _convert_history(self, history: list[dict]) -> list[dict]:
        messages = [{"role": "system", "content": self._build_system_prompt()}]
        for msg in history:
            role = msg.get("role", "")
            content = msg.get("content", "")
            if role in ("user", "assistant"):
                messages.append({"role": role, "content": content})
        return messages

    async def chat(
        self,
        history: list[dict],
        model_name: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> str:
        messages = self._convert_history(history)
        return await self.llm_manager.chat(
            messages,
            model_name=model_name or self.model_name,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def chat_stream(
        self,
        history: list[dict],
        model_name: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncGenerator[str, None]:
        messages = self._convert_history(history)
        client = self.llm_manager.get_client(model_name or self.model_name)
        async for token in client.chat_stream(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
        ):
            yield token
