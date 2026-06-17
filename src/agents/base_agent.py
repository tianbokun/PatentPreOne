import json
import os
import time
from typing import Callable, Optional

from src.llm.client import LLMManager
from src.llm.token_budget import truncate_to_budget, estimate_tokens
from src.pipeline.state import PipelineState, ExamResult
from src.parser.patent_parser import PatentDocument, ReferenceDocument
from src.rag.knowledge_base import KnowledgeBase
from src.agents.logger import get_agent_logger

PROMPT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "config", "prompts")


class BaseExaminerAgent:
    agent_name: str = ""
    article: str = ""
    examination_scope: str = ""
    prompt_file: str = ""

    def __init__(self, llm_manager: LLMManager, knowledge_base: KnowledgeBase):
        self.llm = llm_manager
        self.kb = knowledge_base
        self._system_prompt: Optional[str] = None
        self.logger = get_agent_logger(self.agent_name)

    def load_system_prompt(self) -> str:
        if self._system_prompt:
            return self._system_prompt

        prompt_path = os.path.join(PROMPT_DIR, self.prompt_file)
        if os.path.exists(prompt_path):
            with open(prompt_path, "r", encoding="utf-8") as f:
                self._system_prompt = f.read()
        else:
            self._system_prompt = f"你是一名中国专利审查员。请根据《专利审查指南》审查{self.agent_name}。"

        return self._system_prompt

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
    ) -> str:
        raise NotImplementedError

    def parse_response(self, response: str) -> ExamResult:
        try:
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
                cleaned = cleaned.rsplit("\n", 1)[0]
                cleaned = cleaned.strip()
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3]
            data = json.loads(cleaned)
            return ExamResult(
                article=data.get("article", self.article),
                status=data.get("status", "存疑"),
                reason=data.get("reason", ""),
                cited_section=data.get("cited_section", ""),
                cited_example=data.get("cited_example", ""),
                suggestions=data.get("suggestions", []),
                confidence=data.get("confidence", 0.5),
                reference_used=data.get("reference_used", []),
                examination_scope=self.examination_scope,
            )
        except (json.JSONDecodeError, Exception):
            return self._parse_response_fallback(response)

    def _parse_response_fallback(self, response: str) -> ExamResult:
        status = "存疑"
        if "合规" in response:
            status = "合规"
        elif "违规" in response:
            status = "违规"
        return ExamResult(
            article=self.article,
            status=status,
            reason=response[:500],
            confidence=0.3,
            examination_scope=self.examination_scope,
        )

    @staticmethod
    def _parse_claim_json(response: str, article: str = "", scope: str = "") -> tuple[ExamResult, dict[str, ExamResult]]:
        try:
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
                cleaned = cleaned.rsplit("\n", 1)[0]
                cleaned = cleaned.strip()
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3]
            data = json.loads(cleaned)
            per_claim_data = data.get("per_claim", {})
            per_claim_results: dict[str, ExamResult] = {}
            for claim_key, cd in per_claim_data.items():
                if isinstance(cd, dict):
                    per_claim_results[claim_key] = ExamResult(
                        status=cd.get("status", "存疑"),
                        reason=cd.get("reason", ""),
                        confidence=cd.get("confidence", 0.5),
                        suggestions=cd.get("suggestions", []),
                        cited_section=cd.get("cited_section", ""),
                        cited_example=cd.get("cited_example", ""),
                    )
            if per_claim_results:
                aggregated = ExamResult.aggregate_from_claims(per_claim_results, article=article, examination_scope=scope)
                return aggregated, per_claim_results
        except (json.JSONDecodeError, Exception):
            pass
        return ExamResult(article=article, status="存疑", examination_scope=scope), {}

    def get_references_for_agent(
        self, references: list[ReferenceDocument]
    ) -> list[ReferenceDocument]:
        return references

    def _build_previous_summary(self, state: PipelineState) -> str:
        if not state:
            return ""
        parts = []
        for name, result in state.all_results():
            if result.status != "待审查" and result.status != "跳过":
                parts.append(f"- **{name}**: {result.status}")
                if result.reason:
                    parts.append(f"  - 理由摘要: {result.reason[:150]}")
        if not parts:
            return ""
        return "\n".join(parts) + "\n"

    def retrieve_guidelines(self, query: str) -> str:
        chunks = self.kb.search(query, top_k=5)
        if not chunks:
            return ""
        parts = []
        for c in chunks:
            header = ""
            if c.chapter:
                header += f"[{c.chapter}]"
            if c.article:
                header += f"({c.article})"
            parts.append(f"{header}\n{c.text[:500]}")
        return "\n\n---\n\n".join(parts)

    def _build_messages(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        force_json: bool = False,
    ) -> list[dict]:
        system_prompt = self.load_system_prompt()

        if force_json:
            system_prompt = (
                "你必须严格输出JSON格式，不要包含任何其他文字。\n" + system_prompt
            )

        user_message = self.build_user_message(patent, references, state)

        refs_for_agent = self.get_references_for_agent(references)
        ref_text = ""
        for r in refs_for_agent:
            raw = truncate_to_budget(r.raw_text, max_chars=3000)
            ref_text += f"\n--- 对比文件: {r.filename} ---\n{raw}\n"

        context = self.retrieve_guidelines(self.agent_name)

        truncated_user = truncate_to_budget(user_message)
        truncated_context = truncate_to_budget(context)

        # 追加前序审查结果摘要（避免矛盾结论）
        previous_results = self._build_previous_summary(state)
        if previous_results:
            truncated_user += f"\n\n## 前序审查结果\n{previous_results}"

        self.logger.info(
            "tokens | user=%d context=%d refs=%d",
            estimate_tokens(truncated_user),
            estimate_tokens(truncated_context),
            estimate_tokens(ref_text),
        )

        return [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"""## 审查指南相关条款
{truncated_context}

## 专利文件
{truncated_user}

## 对比文件
{ref_text if ref_text else "无"}

请严格按照JSON格式输出审查结果。""",
            },
        ]

    async def examine(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> ExamResult:
        t0 = time.time()
        messages = self._build_messages(patent, references, state)

        for attempt in range(2):
            try:
                response = await self.llm.chat_stream(
                    messages=messages,
                    model_name=model_name,
                    on_token=on_token,
                    temperature=0.2,
                )
                result = self.parse_response(response)
                elapsed = time.time() - t0
                self.logger.info(
                    "attempt=%d status=%s confidence=%.2f elapsed=%.1fs",
                    attempt + 1, result.status, result.confidence, elapsed,
                )

                if attempt == 0 and result.status == "存疑" and result.confidence < 0.3:
                    self.logger.warning("low confidence, retrying with JSON constraint")
                    messages = self._build_messages(
                        patent, references, state, force_json=True
                    )
                    continue

                return result
            except Exception as e:
                elapsed = time.time() - t0
                self.logger.error("attempt=%d failed: %s (%.1fs)", attempt + 1, e, elapsed)
                if attempt == 0:
                    messages = self._build_messages(
                        patent, references, state, force_json=True
                    )
                    continue
                return ExamResult(
                    article=self.article,
                    status="存疑",
                    reason=f"审查过程出错: {str(e)}",
                    confidence=0.0,
                )
