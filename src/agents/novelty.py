from typing import Callable, Optional
from src.agents.base_agent import BaseExaminerAgent
from src.pipeline.state import PipelineState, ExamResult
from src.parser.patent_parser import PatentDocument, ReferenceDocument


class NoveltyAgent(BaseExaminerAgent):
    agent_name = "新颖性"
    article = "专利法第22条第2款"
    examination_scope = "权利要求书"
    prompt_file = "05_novelty.txt"

    async def examine(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> ExamResult:
        if state and state.parsed_claims and state.parsed_claims.claims:
            return await self._examine_claims_batched(
                patent, references, state, model_name, on_token
            )
        return await super().examine(patent, references, state, model_name, on_token)

    def get_references_for_agent(
        self, references: list[ReferenceDocument]
    ) -> list[ReferenceDocument]:
        return [r for r in references if r.for_novelty]

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        claim_keys: Optional[list[str]] = None,
        **kwargs,
    ) -> str:
        claims_text = self._get_filtered_claims_text(patent, state, claim_keys)
        return f"""请审查以下专利申请是否具备新颖性。

发明名称: {patent.title}

权利要求书:
{claims_text}

对比文件已提供。请严格按照单独对比原则，将权利要求与每份对比文件逐一比较。

重要提示：
- 采用单独对比原则：一项权利要求与一份对比文件单独比较
- 判断是否为同样的发明创造：技术领域、技术问题、技术方案、预期效果实质上相同？
- 注意数值范围的4种情形
- 注意上位/下位概念的关系
- 注意惯用手段的直接置换
"""
