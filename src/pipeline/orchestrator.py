import asyncio
import json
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
from src.parser.claim_splitter import split_claims
from src.radar.risk_radar import RiskRadar
from src.llm.text_compressor import PatentTextCompressor


# Step definitions: (step_key, display_name, [agent_classes], attr_names)
STEP_GROUPS = [
    {
        "key": "claim_parse",
        "name": "权利要求解析",
        "agents": [],  # special handling
        "required": True,
    },
    {
        "key": "compress",
        "name": "说明书压缩",
        "agents": [],  # special handling
        "required": True,
    },
    {
        "key": "contrast",
        "name": "对比审查",
        "steps": [
            ("新颖性", NoveltyAgent, "novelty"),
            ("创造性", InventiveStepAgent, "inventive_step"),
        ],
    },
    {
        "key": "sufficiency",
        "name": "充分公开",
        "steps": [
            ("充分公开", SufficiencyAgent, "sufficiency"),
        ],
    },
    {
        "key": "subject_utility",
        "name": "客体与实用性",
        "steps": [
            ("保护客体", ProtectedSubjectAgent, "protected_subject"),
            ("实用性", UtilityAgent, "utility"),
        ],
    },
    {
        "key": "clarity",
        "name": "清楚/支持",
        "steps": [
            ("清楚/支持", ClaritySupportAgent, "clarity_support"),
        ],
    },
]

ALL_STEP_KEYS = [g["key"] for g in STEP_GROUPS]


def _is_step_completed(state: PipelineState, step_key: str) -> bool:
    """Check if a step has already been completed in saved_state."""
    if step_key == "claim_parse":
        return bool(state.parsed_claims and (state.parsed_claims.claims or state.parsed_claims.independent_claims or state.parsed_claims.technical_field))
    if step_key == "compress":
        return bool(state.compressed_description)
    for group in STEP_GROUPS:
        if group["key"] != step_key:
            continue
        for _, _, attr_name in group.get("steps", []):
            result = getattr(state, attr_name, None)
            if result and result.status != "待审查":
                return True
        return False
    return False


class PatentExamPipeline:
    def __init__(self, llm_manager: LLMManager, knowledge_base: KnowledgeBase):
        self.llm = llm_manager
        self.kb = knowledge_base
        self.on_progress: Optional[Callable[[str, float, float], None]] = None
        self.on_phase: Optional[Callable[[str, str], None]] = None
        self.on_token: Optional[Callable[[str, str], None]] = None
        self.on_state_save: Optional[Callable[[PipelineState], None]] = None
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    async def run(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        model_name: Optional[str] = None,
        llm_timeout: int = 1800,
        saved_state: Optional[PipelineState] = None,
        step_selection: Optional[set[str]] = None,
    ) -> PipelineState:
        self._cancelled = False
        state = saved_state if saved_state else PipelineState(patent=patent, references=references)
        if not saved_state:
            state = PipelineState(patent=patent, references=references)
        else:
            state.patent = patent
            state.references = references
        pipeline_start = time.time()

        selected = step_selection if step_selection else set(ALL_STEP_KEYS)
        selected.add("claim_parse")
        selected.add("compress")

        def _save():
            if self.on_state_save:
                self.on_state_save(state)

        def _make_token_cb(agent_name: str):
            def _cb(token: str):
                if self.on_token:
                    self.on_token(agent_name, token)
            return _cb

        # ========================================================
        # Step 0: 权利要求解析（纯规则，不调用 LLM）
        # ========================================================
        if not _is_step_completed(state, "claim_parse") and "claim_parse" in selected:
            t0 = time.time()
            if self.on_progress:
                self.on_progress("权利要求解析", 0, 0)
            if self.on_phase:
                self.on_phase("权利要求解析", "按编号拆分权利要求...")
            try:
                state.parsed_claims = split_claims(patent)
                n = len(state.parsed_claims.claims)
                indep = len(state.parsed_claims.independent_claims)
                dep = len(state.parsed_claims.dependent_claims)
                tf = state.parsed_claims.technical_field
                if n > 0:
                    logger.info("权利要求拆分完成 | claims=%d 独立=%d 从属=%d 技术领域=%s", n, indep, dep, tf)
                    if self.on_phase:
                        self.on_phase("权利要求解析", f"解析完成: {n} 条权利要求（独立={indep} 从属={dep}）")
                else:
                    logger.warning("权利要求拆分结果为空: %s", state.parsed_claims._error)
                    if self.on_phase:
                        self.on_phase("权利要求解析", f"⚠️ {state.parsed_claims._error}")
            except Exception as e:
                import traceback
                tb = traceback.format_exc()
                logger.exception("权利要求拆分抛出异常: %s", e)
                from src.agents.claim_parser import ParsedClaims
                state.parsed_claims = ParsedClaims(
                    _error=f"[{type(e).__name__}] {e}\n{tb}",
                )
                if self.on_phase:
                    self.on_phase("权利要求解析", f"⚠️ 拆分异常 [{type(e).__name__}]: {e}")
            elapsed = time.time() - t0
            state.step_timings["权利要求解析"] = elapsed
            if self.on_progress:
                self.on_progress("权利要求解析", 100, time.time() - pipeline_start)
            _save()

        # 权利要求解析失败 → 跳过所有审查步骤
        has_claims = bool(state.parsed_claims
                          and (state.parsed_claims.claims
                               or state.parsed_claims.independent_claims
                               or state.parsed_claims.technical_field))
        if state.parsed_claims and state.parsed_claims._error:
            claim_error = state.parsed_claims._error
        elif not has_claims:
            claim_error = "未知错误（parse() 返回了空结果但未设置 _error）"
        else:
            claim_error = ""
        if not has_claims:
            logger.error("权利要求解析失败：%s，终止后续审查", claim_error)
            state.compressed_description = patent.description_full or ""
            state.step_timings["说明书压缩"] = 0.0
            skip_agents = [
                ("保护客体", "protected_subject"),
                ("实用性", "utility"),
                ("充分公开", "sufficiency"),
                ("清楚/支持", "clarity_support"),
                ("新颖性", "novelty"),
                ("创造性", "inventive_step"),
            ]
            for name, attr_name in skip_agents:
                if getattr(state, attr_name, None) and getattr(state, attr_name).status != "待审查":
                    continue
                setattr(state, attr_name, ExamResult(
                    status="跳过",
                    reason=f"权利要求解析失败，本步骤已跳过。原因: {claim_error}",
                    confidence=0.0,
                ))
                state.step_timings[name] = 0.0
                if self.on_phase:
                    self.on_phase(name, f"已跳过（权利要求解析失败: {claim_error[:120]}）")
            return state

        # ========================================================
        # Step 1: 说明书压缩
        # ========================================================
        if not _is_step_completed(state, "compress") and "compress" in selected:
            t0 = time.time()
            if self.on_phase:
                self.on_phase("说明书压缩", "压缩说明书文本")
            try:
                compressor = PatentTextCompressor(self.llm)
                state.compressed_description = await compressor.compress(
                    patent.description_full or "",
                    model_name=model_name,
                    on_token=_make_token_cb("说明书压缩"),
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
            _save()

        # ========================================================
        # Exam groups
        # ========================================================
        async def _run_agent(name: str, agent_cls, attr_name: str, start_time: float):
            if self._cancelled:
                return
            # Skip if already completed
            existing = getattr(state, attr_name, None)
            if existing and existing.status != "待审查":
                return

            if self.on_progress:
                self.on_progress(name, 0, time.time() - start_time)
            if self.on_phase:
                self.on_phase(name, "检索审查指南")
            agent = agent_cls(self.llm, self.kb)
            token_cb = _make_token_cb(name)
            if self.on_phase:
                self.on_phase(name, "调用 LLM")

            t0 = time.time()
            try:
                result = agent.examine(
                    patent=patent,
                    references=references,
                    state=state,
                    model_name=model_name,
                    on_token=token_cb,
                )
                if asyncio.iscoroutine(result):
                    result = await result
            except Exception as e:
                result = ExamResult(
                    status="存疑",
                    reason=f"审查过程出错: {type(e).__name__}: {str(e)}",
                    confidence=0.0,
                )
                logger.error(f"Agent [{name}] failed: {e}")

            elapsed = time.time() - t0
            state.step_timings[name] = elapsed
            setattr(state, attr_name, result)

            if self.on_phase:
                self.on_phase(name, f"审查完成: {result.status}")
            if self.on_progress:
                self.on_progress(name, 100, time.time() - pipeline_start)

        for group in STEP_GROUPS:
            if self._cancelled:
                break
            if group["key"] in ("claim_parse", "compress"):
                continue
            if group["key"] not in selected:
                # Skip unselected group
                for name, _, attr_name in group.get("steps", []):
                    existing = getattr(state, attr_name, None)
                    if existing and existing.status != "待审查":
                        continue
                    setattr(state, attr_name, ExamResult(
                        status="跳过",
                        reason="用户未选择本步骤",
                        confidence=0.0,
                    ))
                    state.step_timings[name] = 0.0
                    if self.on_phase:
                        self.on_phase(name, "已跳过（用户未选择）")
                continue

            for name, agent_cls, attr_name in group.get("steps", []):
                if self._cancelled:
                    break
                await _run_agent(name, agent_cls, attr_name, pipeline_start)
                _save()

                # Novelty → Inventive skip logic
                if attr_name == "novelty":
                    result = getattr(state, attr_name)
                    if result and result.status == "违规" and result.per_claim_results:
                        total = len(result.per_claim_results)
                        violating = len(result.violating_claims)
                        if violating == total:
                            inv = getattr(state, "inventive_step", None)
                            if inv and inv.status == "待审查":
                                state.inventive_step = ExamResult(
                                    status="跳过",
                                    reason="全部权利要求不具备新颖性，无需评价创造性",
                                    confidence=0.0,
                                )
                                state.step_timings["创造性"] = 0.0
                                if self.on_phase:
                                    self.on_phase("创造性", "已跳过（全部不具备新颖性）")
                                _save()
                                break  # skip rest of group

        # RiskRadar aggregation (always run)
        if not self._cancelled:
            try:
                radar = RiskRadar()
                state.radar_result = radar.analyze(state).to_dict()
            except Exception as e:
                logger.error(f"RiskRadar failed: {e}")
                state.radar_result = {"error": str(e)}

        return state
