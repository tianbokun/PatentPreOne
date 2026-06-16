import asyncio
from typing import Optional

from src.llm.client import LLMManager

CHUNK_SIZE = 2500
OVERLAP = 200
MAX_CHARS = 6000


def _split_with_overlap(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[str]:
    if len(text) <= chunk_size:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end >= len(text):
            chunks.append(text[start:])
            break
        chunks.append(text[start:end])
        start = end - overlap
    return chunks


class PatentTextCompressor:
    def __init__(self, llm: LLMManager):
        self.llm = llm

    async def compress(self, text: str, max_chars: int = MAX_CHARS, model_name: Optional[str] = None) -> str:
        if not text:
            return ""
        if len(text) <= max_chars:
            return text

        chunks = _split_with_overlap(text)
        tasks = [self._summarize_chunk(c, i + 1, len(chunks), model_name) for i, c in enumerate(chunks)]
        summaries = await asyncio.gather(*tasks)

        combined = "\n".join(summaries)
        if len(combined) > max_chars:
            half = max_chars // 2
            combined = combined[:half] + "\n\n...[摘要合并截断]...\n\n" + combined[-half:]
        return combined

    async def _summarize_chunk(self, chunk: str, idx: int, total: int, model_name: Optional[str] = None) -> str:
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个专利文本压缩助手。请从以下段落中提取核心技术内容，"
                    "包括技术问题、技术手段、技术效果。保持技术细节的准确性和完整性，"
                    "去除冗余表述。仅输出压缩后的文本，不要添加解释。"
                ),
            },
            {
                "role": "user",
                "content": f"（第{idx}/{total}段）\n{chunk}",
            },
        ]
        result = await self.llm.chat(messages=messages, model_name=model_name, temperature=0.1)
        return result.strip()
