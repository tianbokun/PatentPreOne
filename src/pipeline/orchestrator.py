import asyncio
from typing import Callable, Optional

from src.llm.client import LLMManager
from src.pipeline.state import PipelineState, ExamResult
from src.parser.patent_parser import PatentDocument, ReferenceDocument
from src.rag.knowledge_base import KnowledgeBase

from src.agents.protected_subject import ProtectedSubjectAgent
from src.agents.utility import UtilityAgent
from src.agents.sufficiency import SufficiencyAgent
from src.agents.clarity_support import ClaritySupportAgent
from src.agents.novelty import NoveltyAgent
from src.agents.inventive_step import InventiveStepAgent
from src.agents.claim_parser import ClaimParserAgent
from src.radar.risk_radar import RiskRadar
from src.llm.text_compressor import PatentTextCompressor


class PatentExamPipeline:
    def __init__(self, llm_manager: LLMManager, knowledge_base: KnowledgeBase):
        self.llm = llm_manager
        self.kb = knowledge_base
        self.on_progress: Optional[Callable[[str, float], None]] = None
        self.on_phase: Optional[Callable[[str, str], None]] = None
        self.on_token: Optional[Callable[[str, str], None]] = None
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    async def run(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        model_name: Optional[str] = None,
    ) -> PipelineState:
        self._cancelled = False
        state = PipelineState(patent=patent, references=references)

        # Parse claims first
        if self.on_progress:
            self.on_progress("权利要求解析", 0)
        if self.on_phase:
            self.on_phase("权利要求解析", "解析权利要求书")
        claim_parser = ClaimParserAgent(self.llm)
        state.parsed_claims = await claim_parser.parse(patent)
        if self.on_phase:
            self.on_phase("权利要求解析", "解析完成")
        if self.on_progress:
            self.on_progress("权利要求解析", 100)

        # Compress long description via chunked summarization
        if self.on_phase:
            self.on_phase("权利要求解析", "压缩说明书文本")
        try:
            compressor = PatentTextCompressor(self.llm)
            state.compressed_description = await compressor.compress(
                patent.description_full or "",
                model_name=model_name,
            )
        except Exception as e:
            state.compressed_description = patent.description_full or ""
            import logging
            logging.getLogger(__name__).warning(f"Description compression failed, using full text: {e}")

        agents = [
            ("保护客体", ProtectedSubjectAgent(self.llm, self.kb), "protected_subject"),
            ("实用性", UtilityAgent(self.llm, self.kb), "utility"),
            ("充分公开", SufficiencyAgent(self.llm, self.kb), "sufficiency"),
            ("清楚/支持", ClaritySupportAgent(self.llm, self.kb), "clarity_support"),
            ("新颖性", NoveltyAgent(self.llm, self.kb), "novelty"),
            ("创造性", InventiveStepAgent(self.llm, self.kb), "inventive_step"),
        ]

        for i, (name, agent, attr_name) in enumerate(agents):
            if self._cancelled:
                break

            if self.on_progress:
                self.on_progress(name, 0)

            if self.on_phase:
                self.on_phase(name, "构建查询")
            if self.on_phase:
                self.on_phase(name, "检索审查指南")

            # Build token callback for this agent
            def _make_token_cb(agent_name: str = name):
                def _cb(token: str):
                    if self.on_token:
                        self.on_token(agent_name, token)
                return _cb

            token_cb = _make_token_cb()

            if self.on_phase:
                self.on_phase(name, "调用 LLM")

            result = await agent.examine(
                patent=patent,
                references=references,
                state=state,
                model_name=model_name,
                on_token=token_cb,
            )

            if self.on_phase:
                self.on_phase(name, f"审查完成: {result.status}")

            setattr(state, attr_name, result)

            if self.on_progress:
                self.on_progress(name, 100)

            if name == "新颖性":
                violating = result.violating_claims
                total_claims = len(result.per_claim_results)
                if result.status == "违规" and total_claims > 0 and len(violating) < total_claims:
                    pass
                elif result.status == "违规":
                    state.inventive_step.status = "跳过"
                    state.inventive_step.reason = "全部权利要求不具备新颖性，无需评价创造性"
                    break

        # RiskRadar aggregation
        radar = RiskRadar()
        state.radar_result = radar.analyze(state).to_dict()

        return state
