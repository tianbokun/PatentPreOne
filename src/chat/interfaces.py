class ChatHook:
    """其他模块实现此接口并注册到 ChatEngine 以扩展对话行为。

    用法（在其他模块中）::

        from src.chat.engine import chat_engine
        from src.chat.interfaces import ChatHook

        class MyHook(ChatHook):
            def get_context(self) -> str:
                return "当前审查状态: ..."

        chat_engine.register_hook(MyHook())
    """

    def get_context(self) -> str:
        """返回要追加到 system prompt 末尾的上下文文本。"""
        return ""

    def on_user_message(self, message: str) -> str:
        """预处理用户消息。返回修改后的消息（为空则跳过 LLM）。"""
        return message

    def on_ai_response(self, user_message: str, ai_response: str) -> None:
        """AI 回复后的回调（日志 / 统计 / 联动）。"""
