from src.agents.base_agent import BaseExaminerAgent
from src.pipeline.state import PipelineState
from src.parser.patent_parser import PatentDocument, ReferenceDocument


class UtilityAgent(BaseExaminerAgent):
    agent_name = "实用性"
    article = "专利法第22条第4款"
    examination_scope = "说明书、权利要求书"
    prompt_file = "02_utility.txt"

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        **kwargs,
    ) -> str:
        compressed = state.compressed_description or patent.description_full
        return f"""请审查以下专利申请是否具备实用性。

发明名称: {patent.title}

说明书全文（压缩版）:
{compressed}

权利要求书:
{patent.claims}

请重点判断：
1. 是否能够在产业上制造或使用？
2. 是否能够产生积极效果？
3. 是否存在以下不具备实用性的情形：
   - 无再现性（依赖随机因素）
   - 违背自然规律（如永动机）
   - 利用独一无二自然条件的产品
   - 非治疗目的的外科手术方法
   - 测量人体极限生理参数的方法
   - 无积极效果
"""
