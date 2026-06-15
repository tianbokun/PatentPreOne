import logging

logger = logging.getLogger(__name__)

CHARS_PER_TOKEN = 1.5
MAX_TOKENS = 3000
MAX_CHARS = int(MAX_TOKENS * CHARS_PER_TOKEN)


def truncate_to_budget(text: str, max_chars: int = MAX_CHARS) -> str:
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + "\n\n...[中间内容已截断]...\n\n" + text[-half:]


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN)


def budget_summary(sections: dict[str, str]) -> dict[str, int]:
    return {k: estimate_tokens(v) for k, v in sections.items()}
