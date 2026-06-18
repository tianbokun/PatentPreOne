from src.agents.base_agent import BaseExaminerAgent
from src.pipeline.state import PipelineState
from src.parser.patent_parser import PatentDocument, ReferenceDocument


class ClaritySupportAgent(BaseExaminerAgent):
    agent_name = "清楚/支持"
    article = "专利法第26条第4款"
    examination_scope = "权利要求书（结合说明书）"
    prompt_file = "04_clarity_support.txt"

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        **kwargs,
    ) -> str:
        return f"""请审查以下专利申请的权利要求书是否满足清楚、支持的要求。

发明名称: {patent.title}

说明书相关部分:
{patent.description}

权利要求书:
{patent.claims}

请重点判断：
1. 权利要求是否以说明书为依据（支持）？
   - 能否从说明书公开的内容中得到或概括得出？
   - 是否存在功能性限定，是否得到支持？
2. 权利要求是否清楚？
   - 每项权利要求的类型是否清楚？
   - 保护范围是否清楚？
   - 是否存在"厚""薄""强""弱""约""接近""等"等不确定用语？
   - 是否存在"例如""最好是""尤其是"等用语？
3. 权利要求是否简要？
"""
