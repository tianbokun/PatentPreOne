from typing import Optional
from src.agents.base_agent import BaseExaminerAgent
from src.pipeline.state import PipelineState
from src.parser.patent_parser import PatentDocument, ReferenceDocument


class ProtectedSubjectAgent(BaseExaminerAgent):
    agent_name = "保护客体"
    article = "专利法第2条第2款、第25条"
    examination_scope = "权利要求书、说明书"
    prompt_file = "01_protected_subject.txt"

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        **kwargs,
    ) -> str:
        compressed = state.compressed_description or patent.description_full
        return f"""请审查以下专利申请是否符合专利法关于保护客体的规定。

发明名称: {patent.title}

说明书摘要:
{patent.abstract}

说明书全文（压缩版）:
{compressed}

权利要求书:
{patent.claims}

请重点判断：
1. 是否属于技术方案（专利法第2条第2款）？
2. 是否属于不授予专利权的主题（专利法第5条、第25条）？
"""
