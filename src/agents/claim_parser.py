import json
import os
from dataclasses import dataclass, field
from typing import Optional

from src.llm.client import LLMManager
from src.parser.patent_parser import PatentDocument


PROMPT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "config", "prompts")


@dataclass
class ParsedClaims:
    technical_field: str = ""
    independent_claims: list[str] = field(default_factory=list)
    dependent_claims: list[str] = field(default_factory=list)
    technical_features: list[str] = field(default_factory=list)
    terminology: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "technical_field": self.technical_field,
            "independent_claims": self.independent_claims,
            "dependent_claims": self.dependent_claims,
            "technical_features": self.technical_features,
            "terminology": self.terminology,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ParsedClaims":
        return cls(
            technical_field=d.get("technical_field", ""),
            independent_claims=d.get("independent_claims", []),
            dependent_claims=d.get("dependent_claims", []),
            technical_features=d.get("technical_features", []),
            terminology=d.get("terminology", {}),
        )


class ClaimParserAgent:
    def __init__(self, llm_manager: LLMManager):
        self.llm = llm_manager
        self._system_prompt: Optional[str] = None

    def load_system_prompt(self) -> str:
        if self._system_prompt:
            return self._system_prompt
        prompt_path = os.path.join(PROMPT_DIR, "00_claim_parser.txt")
        if os.path.exists(prompt_path):
            with open(prompt_path, "r", encoding="utf-8") as f:
                self._system_prompt = f.read()
        else:
            self._system_prompt = "请解析专利权利要求书，提取结构化信息。"
        return self._system_prompt

    def _build_user_message(self, patent: PatentDocument) -> str:
        return f"""## 专利文件
发明名称: {patent.title or '未知'}

### 摘要
{patent.abstract[:1000]}

### 权利要求书
{patent.claims[:4000]}

### 说明书摘要
{patent.description[:2000]}

请严格按照JSON格式输出解析结果。"""

    async def parse(self, patent: PatentDocument) -> ParsedClaims:
        system_prompt = self.load_system_prompt()
        user_message = self._build_user_message(patent)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        try:
            response = await self.llm.chat_stream(
                messages=messages,
                temperature=0.2,
            )
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
                cleaned = cleaned.rsplit("\n", 1)[0]
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3].strip()
            data = json.loads(cleaned)
            return ParsedClaims.from_dict(data)
        except (json.JSONDecodeError, Exception) as e:
            return ParsedClaims(
                technical_field="",
                independent_claims=[],
                dependent_claims=[],
                technical_features=[],
                terminology={},
            )
