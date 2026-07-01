import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from src.llm.client import LLMManager
from src.parser.patent_parser import PatentDocument
from .logger import get_agent_logger

PROMPT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "config", "prompts")

logger = get_agent_logger("claim_parser")


@dataclass
class Claim:
    number: int
    text: str
    type: str = ""
    depends_on: list[int] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"claim_{self.number}"


@dataclass
class ParsedClaims:
    technical_field: str = ""
    independent_claims: list[str] = field(default_factory=list)
    dependent_claims: list[str] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    technical_features: list[str] = field(default_factory=list)
    terminology: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "technical_field": self.technical_field,
            "independent_claims": self.independent_claims,
            "dependent_claims": self.dependent_claims,
            "claims": [{"number": c.number, "text": c.text, "type": c.type, "depends_on": c.depends_on} for c in self.claims],
            "technical_features": self.technical_features,
            "terminology": self.terminology,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ParsedClaims":
        claims = []
        raw_claims = d.get("claims", [])
        if raw_claims:
            for c in raw_claims:
                if isinstance(c, dict):
                    claims.append(Claim(
                        number=c.get("number", 0),
                        text=c.get("text", ""),
                        type=c.get("type", ""),
                        depends_on=c.get("depends_on", []),
                    ))
        result = cls(
            technical_field=d.get("technical_field", ""),
            independent_claims=d.get("independent_claims", []),
            dependent_claims=d.get("dependent_claims", []),
            claims=claims,
            technical_features=d.get("technical_features", []),
            terminology=d.get("terminology", {}),
        )
        if not claims and result.independent_claims:
            result.claims = cls._legacy_claims(result.independent_claims, result.dependent_claims)
        return result

    @staticmethod
    def _legacy_claims(independent: list[str], dependent: list[str]) -> list[Claim]:
        claims: list[Claim] = []
        for i, text in enumerate(independent):
            n = i + 1
            claims.append(Claim(number=n, text=text, type="independent"))
        for i, text in enumerate(dependent):
            n = len(independent) + i + 1
            claims.append(Claim(number=n, text=text, type="dependent"))
        return claims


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

    async def parse(
        self,
        patent: PatentDocument,
        on_token: Optional[Callable[[str], None]] = None,
        on_phase: Optional[Callable[[str, str], None]] = None,
        timeout: int = 1800,
    ) -> ParsedClaims:
        system_prompt = self.load_system_prompt()
        user_message = self._build_user_message(patent)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        claims_len = len(patent.claims or "")
        desc_len = len(patent.description or "")
        abstract_len = len(patent.abstract or "")
        logger.info(
            "开始解析权利要求 | claims=%dchars desc=%dchars abstract=%dchars",
            claims_len, desc_len, abstract_len,
        )
        t0 = time.time()

        if on_phase:
            on_phase("权利要求解析", "正在调用 LLM（预填充中...）")

        if on_phase:
            async def heartbeat():
                hb_start = time.time()
                while True:
                    await asyncio.sleep(30)
                    on_phase("权利要求解析", f"⏳ LLM 调用中（已等待 {time.time()-hb_start:.0f}s）...")
            hb_task = asyncio.create_task(heartbeat())
        else:
            hb_task = None

        try:
            response = await asyncio.wait_for(
                self.llm.chat_stream(
                    messages=messages,
                    temperature=0.2,
                    on_token=on_token,
                ),
                timeout=timeout,
            )
        except (asyncio.TimeoutError, RuntimeError) as e:
            elapsed = time.time() - t0
            logger.error("LLM 调用失败 | 耗时=%.1fs 错误=%s", elapsed, e)
            if on_phase:
                on_phase("权利要求解析", f"⚠️ LLM 调用失败 [{type(e).__name__}]: {e} ({elapsed:.0f}s)")
            return ParsedClaims(
                technical_field="",
                independent_claims=[],
                dependent_claims=[],
                technical_features=[],
                terminology={},
            )
        finally:
            if hb_task:
                hb_task.cancel()
                try:
                    await hb_task
                except asyncio.CancelledError:
                    pass

        elapsed = time.time() - t0

        if on_phase:
            on_phase("权利要求解析", "正在解析 LLM 响应...")

        if not response or not response.strip():
            logger.warning("LLM 返回空响应 | 耗时=%.1fs", elapsed)
            return ParsedClaims(
                technical_field="",
                independent_claims=[],
                dependent_claims=[],
                technical_features=[],
                terminology={},
            )

        try:
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
                cleaned = cleaned.rsplit("\n", 1)[0]
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3].strip()

            data = json.loads(cleaned)
            result = ParsedClaims.from_dict(data)
            logger.info(
                "解析完成 | claims=%d 独立=%d 从属=%d",
                len(result.claims),
                len(result.independent_claims),
                len(result.dependent_claims),
            )
            if on_phase:
                on_phase("权利要求解析", "解析完成")
            return result
        except json.JSONDecodeError as e:
            logger.error(
                "JSON 解析失败 | 耗时=%.1fs 错误=%s 原始响应(前200字)=%s",
                time.time() - t0, e, response[:200],
            )
            return ParsedClaims(
                technical_field="",
                independent_claims=[],
                dependent_claims=[],
                technical_features=[],
                terminology={},
            )
        except Exception as e:
            logger.error(
                "解析异常 | 耗时=%.1fs 错误=%s", time.time() - t0, e,
            )
            return ParsedClaims(
                technical_field="",
                independent_claims=[],
                dependent_claims=[],
                technical_features=[],
                terminology={},
            )
