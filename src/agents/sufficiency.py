from src.agents.base_agent import BaseExaminerAgent
from src.pipeline.state import PipelineState
from src.parser.patent_parser import PatentDocument, ReferenceDocument


class SufficiencyAgent(BaseExaminerAgent):
    agent_name = "充分公开"
    article = "专利法第26条第3款"
    examination_scope = "说明书"
    prompt_file = "03_sufficiency.txt"

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        **kwargs,
    ) -> str:
        compressed = state.compressed_description or patent.description_full
        return f"""请审查以下专利申请的说明书是否满足充分公开的要求。

发明名称: {patent.title}

说明书全文（压缩版）:
{compressed}

请重点判断：
1. 说明书是否清楚（主题明确、表述准确）？
2. 说明书是否完整（包含理解、实现所需的全部内容）？
3. 所属技术领域的技术人员是否能够实现？
4. 是否存在以下五种无法实现的情形：
   (1) 只给出任务和/或设想，未给出技术手段
   (2) 技术手段含糊不清，无法具体实施
   (3) 技术手段不能解决技术问题
   (4) 多个技术手段中有一个无法实现
   (5) 必须依赖实验证据而未给出
"""
