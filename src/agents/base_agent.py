import json
import os
from typing import Callable, Optional

from src.llm.client import LLMManager
from src.pipeline.state import PipelineState, ExamResult
from src.parser.patent_parser import PatentDocument, ReferenceDocument
from src.rag.knowledge_base import KnowledgeBase

PROMPT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "config", "prompts")


class BaseExaminerAgent:
    agent_name: str = ""
    article: str = ""
    prompt_file: str = ""

    def __init__(self, llm_manager: LLMManager, knowledge_base: KnowledgeBase):
        self.llm = llm_manager
        self.kb = knowledge_base
        self._system_prompt: Optional[str] = None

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
            )
        except (json.JSONDecodeError, Exception):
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
            )

    def get_references_for_agent(
        self, references: list[ReferenceDocument]
    ) -> list[ReferenceDocument]:
        return references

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

    async def examine(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> ExamResult:
        system_prompt = self.load_system_prompt()
        user_message = self.build_user_message(patent, references, state)

        refs_for_agent = self.get_references_for_agent(references)
        ref_text = ""
        for r in refs_for_agent:
            ref_text += f"\n--- 对比文件: {r.filename} ---\n{r.raw_text[:3000]}\n"

        context = self.retrieve_guidelines(self.agent_name)

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"""## 审查指南相关条款
{context}

## 专利文件
{user_message}

## 对比文件
{ref_text if ref_text else "无"}

请严格按照JSON格式输出审查结果。""",
            },
        ]

        try:
            response = await self.llm.chat_stream(
                messages=messages,
                model_name=model_name,
                on_token=on_token,
                temperature=0.2,
            )
            return self.parse_response(response)
        except Exception as e:
            return ExamResult(
                article=self.article,
                status="存疑",
                reason=f"审查过程出错: {str(e)}",
                confidence=0.0,
            )
