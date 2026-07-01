import asyncio
import logging
import time
from typing import Callable, Optional

from src.llm.client import LLMManager
from src.pipeline.state import PipelineState, ExamResult

logger = logging.getLogger(__name__)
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
        self.on_progress: Optional[Callable[[str, float, float], None]] = None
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
        llm_timeout: int = 1800,
    ) -> PipelineState:
        self._cancelled = False
        state = PipelineState(patent=patent, references=references)
        pipeline_start = time.time()

        def _report(name: str, elapsed: float):
            if self.on_progress:
                self.on_progress(name, 100, elapsed)

        # Parse claims first
        t0 = time.time()
        if self.on_progress:
            self.on_progress("权利要求解析", 0, 0)
        if self.on_phase:
            self.on_phase("权利要求解析", "解析权利要求书")
        claim_parser = ClaimParserAgent(self.llm)
        state.parsed_claims = await claim_parser.parse(
            patent,
            on_token=lambda t: self.on_token("权利要求解析", t) if self.on_token else None,
            on_phase=self.on_phase,
            timeout=llm_timeout,
        )
        elapsed = time.time() - t0
        state.step_timings["权利要求解析"] = elapsed
        if self.on_phase:
            self.on_phase("权利要求解析", "解析完成")
        if self.on_progress:
            self.on_progress("权利要求解析", 100, time.time() - pipeline_start)

        # 权利要求解析失败（LLM 超时/错误）→ 跳过剩余所有步骤
        has_claims = bool(state.parsed_claims.claims
                          or state.parsed_claims.independent_claims
                          or state.parsed_claims.technical_field)
        if not has_claims:
            logger.error("权利要求解析失败（LLM 不可用），终止后续审查")
            state.compressed_description = patent.description_full or ""
            state.step_timings["说明书压缩"] = 0.0
            agents = [
                ("保护客体", None, "protected_subject"),
                ("实用性", None, "utility"),
                ("充分公开", None, "sufficiency"),
                ("清楚/支持", None, "clarity_support"),
                ("新颖性", None, "novelty"),
                ("创造性", None, "inventive_step"),
            ]
            for name, _, attr_name in agents:
                setattr(state, attr_name, ExamResult(
                    status="跳过",
                    reason="因权利要求解析失败（LLM 不可用），本步骤已跳过",
                    confidence=0.0,
                ))
                state.step_timings[name] = 0.0
                if self.on_phase:
                    self.on_phase(name, "已跳过（权利要求解析失败）")
            return state

        # Compress long description via chunked summarization
        t0 = time.time()
        if self.on_phase:
            self.on_phase("说明书压缩", "压缩说明书文本")
        try:
            compressor = PatentTextCompressor(self.llm)
            state.compressed_description = await compressor.compress(
                patent.description_full or "",
                model_name=model_name,
                on_token=self.on_token,
                on_phase=self.on_phase,
            )
        except Exception as e:
            state.compressed_description = patent.description_full or ""
            logger.warning(f"Description compression failed, using full text: {e}")
        elapsed = time.time() - t0
        state.step_timings["说明书压缩"] = elapsed
        if self.on_phase:
            self.on_phase("说明书压缩", "压缩完成")
        if self.on_progress:
            self.on_progress("说明书压缩", 100, time.time() - pipeline_start)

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

            t0 = time.time()
            if self.on_progress:
                self.on_progress(name, 0, time.time() - pipeline_start)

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

            elapsed = time.time() - t0
            state.step_timings[name] = elapsed

            if self.on_phase:
                self.on_phase(name, f"审查完成: {result.status}")

            setattr(state, attr_name, result)

            if self.on_progress:
                self.on_progress(name, 100, time.time() - pipeline_start)

            # LLM 调用失败 → 立即中止，跳过所有后续步骤
            if result.reason and "审查过程出错" in result.reason:
                logger.error(f"LLM 调用失败，终止剩余审查 [{name}]: {result.reason}")
                for skip_name, _, skip_attr in agents[i + 1:]:
                    skip_result = ExamResult(
                        status="跳过",
                        reason=f"因 LLM 调用失败（{name}），本步骤已跳过",
                        confidence=0.0,
                    )
                    setattr(state, skip_attr, skip_result)
                    state.step_timings[skip_name] = 0.0
                    if self.on_phase:
                        self.on_phase(skip_name, "已跳过（LLM 不可用）")
                break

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
