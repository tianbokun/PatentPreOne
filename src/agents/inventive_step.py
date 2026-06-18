from typing import Callable, Optional
from src.agents.base_agent import BaseExaminerAgent
from src.pipeline.state import PipelineState, ExamResult
from src.parser.patent_parser import PatentDocument, ReferenceDocument


class InventiveStepAgent(BaseExaminerAgent):
    agent_name = "创造性"
    article = "专利法第22条第3款"
    examination_scope = "权利要求书（结合说明书）"
    prompt_file = "06_inventive_step.txt"

    async def examine(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> ExamResult:
        if not state or not state.parsed_claims or not state.parsed_claims.claims:
            return await super().examine(patent, references, state, model_name, on_token)

        all_claim_keys = [c.key for c in state.parsed_claims.claims]

        skip_set: set[str] = set()
        if state.novelty and state.novelty.per_claim_results:
            skip_set = set(state.novelty.violating_claims)

        per_claim_results: dict[str, ExamResult] = {}
        for c in state.parsed_claims.claims:
            if c.key in skip_set:
                per_claim_results[c.key] = ExamResult(
                    status="跳过",
                    reason="前序审查已判定不具备新颖性，跳过创造性评价",
                    confidence=1.0,
                )

        remaining = [k for k in all_claim_keys if k not in skip_set]
        if remaining:
            result = await self._examine_claims_batched(
                patent, references, state, model_name, on_token,
                claim_keys=remaining,
            )
            if result.per_claim_results:
                per_claim_results.update(result.per_claim_results)

        return ExamResult.aggregate_from_claims(
            per_claim_results,
            article=self.article,
            examination_scope=self.examination_scope,
        )

    def get_references_for_agent(
        self, references: list[ReferenceDocument]
    ) -> list[ReferenceDocument]:
        return [r for r in references if r.for_inventive]

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        claim_keys: Optional[list[str]] = None,
        **kwargs,
    ) -> str:
        claims_text = self._get_filtered_claims_text(patent, state, claim_keys)

        novelty_skip = ""
        if state and state.novelty and state.novelty.per_claim_results:
            violating = state.novelty.violating_claims
            if violating:
                novelty_skip = (
                    f"\n\n### 跳过权利要求\n"
                    f"以下权利要求已被新颖性审查认定为不具备新颖性，"
                    f"请跳过其创造性评价（直接输出 status=\"跳过\"）：\n"
                    + "\n".join(f"- {v}" for v in violating)
                )

        return f"""请审查以下专利申请是否具备创造性。

发明名称: {patent.title}

权利要求书:
{claims_text}

说明书（含技术问题、有益效果）:
{patent.description}

对比文件已提供。请严格按照三步法进行分析。{novelty_skip}

### 三步法分析要求：

**步骤1：确定最接近的现有技术**
- 与发明技术领域相同、技术问题最接近、公开特征最多的对比文件
- 说明选择的理由

**步骤2：确定区别特征和实际解决的技术问题**
- 列出发明与最接近现有技术的全部区别特征
- 根据区别特征的技术效果确定实际解决的技术问题
- 注意：技术问题不应包含对区别特征的指引或暗示

**步骤3：判断是否显而易见**
- 现有技术整体上是否存在技术启示？
- (i) 区别特征是否为公知常识？
- (ii) 同一对比文件其他部分是否有启示？
- (iii) 另一份对比文件是否有启示？作用是否相同？

### 其他需考虑的因素：
- 是否取得了预料不到的技术效果？
- 是否解决了长期渴望解决的技术难题？
- 是否克服了技术偏见？
- 是否在商业上获得成功（由于技术特征直接导致）？

### 注意事项：
- 避免事后诸葛亮
- 对技术方案整体进行评价
- 发明途径（偶然还是艰辛）不影响创造性评价
"""
