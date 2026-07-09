from typing import Callable, Optional

from src.agents.novelty import NoveltyAgent
from src.pipeline.state import ExamResult
from src.agents.inventive_step import InventiveStepAgent
from src.parser.patent_parser import PatentDocument, ReferenceDocument
from src.parser.claim_splitter import split_claims
from src.pipeline.state import PipelineState, ExamResult


def _make_patent(claims_text: str) -> PatentDocument:
    return PatentDocument(
        filename="申请文件",
        title="（快速比对）",
        claims=claims_text,
        description="",
        description_full="",
        abstract="",
    )


_NOVELTY_PROMPT = """请对以下权利要求进行逐特征的详细新颖性对比分析。

## 申请文件权利要求
{claims}

## 逐特征对比分析要求
你必须对每条权利要求按以下步骤分析：

### 第1步：提取技术特征
逐条列出本条权利要求的全部技术特征，编号标注。

### 第2步：逐特征比对
对每个技术特征，与对比文件进行逐特征比对：
- ✅ **共同特征**：对比文件公开了该特征，指出对比文件中的对应内容
- ❌ **区别特征**：对比文件未公开该特征，明确指出该特征为区别技术特征

### 第3步：综合判断
- 根据单独对比原则，判断是否属于同样的发明创造
- 引用审查指南具体条款作为依据
- 如果所有特征均被公开 → 不具备新颖性
- 如果存在区别特征 → 具备新颖性

## JSON 输出格式
```json
{{
  "per_claim": {{
    "claim_1": {{
      "status": "合规/违规",
      "reason": "### 逐特征对比分析\\n\\n**技术特征列表**:\\n1. 特征A：...\\n2. 特征B：...\\n3. 特征C：...\\n\\n**逐特征比对**:\\n- ✅ 特征A：对比文件公开了...（相同）\\n- ✅ 特征B：对比文件公开了...（相同）\\n- ❌ 特征C：对比文件未公开...（区别特征）\\n\\n**结论**: 权利要求1具备新颖性，对比文件未公开特征C",
      "confidence": 0.95,
      "cited_section": "专利法第22条第2款",
      "suggestions": []
    }}
  }}
}}
```
"""


_INVENTIVE_PROMPT = """请对以下权利要求进行三步法详细创造性分析。

## 申请文件权利要求
{claims}

## 三步法分析要求
你必须对每条权利要求按以下步骤进行完整的三步法分析：

### 步骤1：确定最接近的现有技术
- 分析对比文件，选择与发明技术领域最接近、公开特征最多的文件
- 说明选择理由

### 步骤2：确定区别特征和实际解决的技术问题
- 列出全部区别技术特征（发明与最接近现有技术相比）
- 根据区别特征在发明中达到的技术效果，确定实际解决的技术问题

### 步骤3：判断是否显而易见
- （i）区别特征是否为公知常识/惯用手段？
- （ii）同一对比文件是否存在技术启示？
- （iii）其他对比文件是否存在技术启示？
- 综合三步法分析结论

## 输出要求
- 每条权利要求必须包含完整的三步法分析过程
- 避免事后诸葛亮
- 对技术方案整体进行评价

## JSON 输出格式
```json
{{
  "per_claim": {{
    "claim_1": {{
      "status": "合规/违规",
      "reason": "### 三步法分析\\n\\n**步骤1：最接近的现有技术**\\n选定对比文件1，因为...\\n\\n**步骤2：区别特征和实际解决的技术问题**\\n区别特征：...\\n实际解决的技术问题：...\\n\\n**步骤3：是否显而易见**\\n- 公知常识：...\\n- 同一对比文件启示：...\\n- 其他对比文件启示：...\\n\\n**结论**: 权利要求1具备创造性，因为...",
      "confidence": 0.9,
      "cited_section": "专利法第22条第3款",
      "suggestions": []
    }}
  }}
}}
```
"""


def _get_filtered_claims(state: PipelineState, claim_keys: Optional[list[str]] = None) -> str:
    if not state or not state.parsed_claims or not state.parsed_claims.claims:
        return ""
    claims = state.parsed_claims.claims
    if claim_keys is not None:
        claim_set = set(claim_keys)
        claims = [c for c in claims if c.key in claim_set]
    return "\n\n".join(f"{c.key} ({c.type}): {c.text}" for c in claims)


class QuickNoveltyAgent(NoveltyAgent):
    async def compare(
        self,
        claims_text: str,
        ref_text: str,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> ExamResult:
        patent = _make_patent(claims_text)
        parsed = split_claims(patent)
        state = PipelineState(parsed_claims=parsed)
        ref = ReferenceDocument(
            filename="对比文件",
            raw_text=ref_text,
            for_novelty=True,
            for_inventive=True,
        )
        return await self._examine_claims_batched(
            patent=patent,
            references=[ref],
            state=state,
            model_name=model_name,
            on_token=on_token,
        )

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        claim_keys: Optional[list[str]] = None,
        **kwargs,
    ) -> str:
        claims_text = _get_filtered_claims(state, claim_keys)
        return _NOVELTY_PROMPT.format(claims=claims_text or patent.claims or "")

    async def _examine_claims_batched(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
        batch_size: int = 3,
        claim_keys: Optional[list[str]] = None,
    ) -> ExamResult:
        if not state or not state.parsed_claims or not state.parsed_claims.claims:
            raise ValueError("No parsed claims available for batch processing")

        if claim_keys is None:
            claim_keys = [c.key for c in state.parsed_claims.claims]
        batches = [claim_keys[i:i + batch_size] for i in range(0, len(claim_keys), batch_size)]

        all_per_claim: dict[str, ExamResult] = {}

        for batch_keys in batches:
            for attempt in range(2):
                try:
                    messages = self._build_messages(
                        patent, references, state,
                        force_json=(attempt > 0),
                        claim_keys=batch_keys,
                    )
                    response = await self.llm.chat_stream(
                        messages=messages,
                        model_name=model_name,
                        on_token=on_token,
                        temperature=0.5,
                    )
                    _, per_claim = self._parse_claim_json(
                        response, self.article, self.examination_scope
                    )
                    if per_claim:
                        all_per_claim.update(per_claim)
                        break
                except Exception:
                    if attempt == 0:
                        continue
                    import logging
                    logging.getLogger(__name__).warning(
                        "%s: batch %s failed, skipping",
                        self.agent_name, batch_keys,
                    )

        if not all_per_claim:
            return ExamResult(
                article=self.article,
                status="存疑",
                reason="所有批次的审查均失败",
                confidence=0.0,
                examination_scope=self.examination_scope,
            )
        aggregated = ExamResult.aggregate_from_claims(
            all_per_claim,
            article=self.article,
            examination_scope=self.examination_scope,
        )
        return aggregated


class QuickInventiveStepAgent(InventiveStepAgent):
    async def compare(
        self,
        claims_text: str,
        ref_text: str,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
        novelty_result: Optional[ExamResult] = None,
    ) -> ExamResult:
        patent = _make_patent(claims_text)
        parsed = split_claims(patent)
        state = PipelineState(
            parsed_claims=parsed,
            novelty=novelty_result or ExamResult(),
        )
        ref = ReferenceDocument(
            filename="对比文件",
            raw_text=ref_text,
            for_novelty=True,
            for_inventive=True,
        )
        return await self._examine_claims_batched(
            patent=patent,
            references=[ref],
            state=state,
            model_name=model_name,
            on_token=on_token,
        )

    def build_user_message(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        claim_keys: Optional[list[str]] = None,
        **kwargs,
    ) -> str:
        claims_text = _get_filtered_claims(state, claim_keys)
        msg = _INVENTIVE_PROMPT.format(claims=claims_text or patent.claims or "")

        news = ""
        if state and state.novelty and state.novelty.per_claim_results:
            violating = state.novelty.violating_claims
            if violating:
                news = (
                    f"\n\n### 跳过权利要求\n"
                    f"以下权利要求已被新颖性审查认定为不具备新颖性，"
                    f"请跳过其创造性评价（直接输出 status=\"跳过\"）：\n"
                    + "\n".join(f"- {v}" for v in violating)
                )
        return msg + news

    async def _examine_claims_batched(
        self,
        patent: PatentDocument,
        references: list[ReferenceDocument],
        state: PipelineState,
        model_name: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
        batch_size: int = 3,
        claim_keys: Optional[list[str]] = None,
    ) -> ExamResult:
        if not state or not state.parsed_claims or not state.parsed_claims.claims:
            raise ValueError("No parsed claims available for batch processing")

        if claim_keys is None:
            claim_keys = [c.key for c in state.parsed_claims.claims]

        skip_set: set[str] = set()
        if state.novelty and state.novelty.per_claim_results:
            skip_set = set(state.novelty.violating_claims)
        remaining = [k for k in claim_keys if k not in skip_set]

        per_claim_results: dict[str, ExamResult] = {}
        for ck in skip_set:
            per_claim_results[ck] = ExamResult(
                status="跳过",
                reason="前序审查已判定不具备新颖性，跳过创造性评价",
                confidence=1.0,
            )

        if remaining:
            batches = [remaining[i:i + batch_size] for i in range(0, len(remaining), batch_size)]
            for batch_keys in batches:
                for attempt in range(2):
                    try:
                        messages = self._build_messages(
                            patent, references, state,
                            force_json=(attempt > 0),
                            claim_keys=batch_keys,
                        )
                        response = await self.llm.chat_stream(
                            messages=messages,
                            model_name=model_name,
                            on_token=on_token,
                            temperature=0.5,
                        )
                        _, per_claim = self._parse_claim_json(
                            response, self.article, self.examination_scope
                        )
                        if per_claim:
                            per_claim_results.update(per_claim)
                            break
                    except Exception:
                        if attempt == 0:
                            continue
                        import logging
                        logging.getLogger(__name__).warning(
                            "%s: batch %s failed, skipping",
                            self.agent_name, batch_keys,
                        )

        if not per_claim_results:
            return ExamResult(
                article=self.article,
                status="存疑",
                reason="所有批次的审查均失败",
                confidence=0.0,
                examination_scope=self.examination_scope,
            )
        return ExamResult.aggregate_from_claims(
            per_claim_results,
            article=self.article,
            examination_scope=self.examination_scope,
        )


def _format_quick_result(label: str, result: ExamResult) -> str:
    if not result or not result.status:
        return f"### {label}\n未执行\n"
    lines = [f"### {label}", f"**状态**: {result.status}"]
    if result.confidence:
        lines.append(f"**置信度**: {result.confidence:.2f}")
    if result.article:
        lines.append(f"**法条**: {result.article}")
    if result.reason:
        lines.append(f"**理由**:\n{result.reason}")
    if result.suggestions:
        suggestions = "\n".join(f"- {s}" for s in result.suggestions)
        lines.append(f"**建议**:\n{suggestions}")
    if result.per_claim_results:
        lines.append("\n---\n## 逐权利要求分析\n")
        for ck, cr in result.per_claim_results.items():
            status_icon = {"合规": "✅", "违规": "❌", "存疑": "⚠️", "跳过": "⏭️"}.get(cr.status, "❓")
            lines.append(f"### {status_icon} {ck}")
            lines.append(f"**结论**: {cr.status} (置信度 {cr.confidence:.2f})")
            if cr.reason:
                lines.append(f"\n{cr.reason}")
            if cr.suggestions:
                sug_text = "\n".join(f"- {s}" for s in cr.suggestions)
                lines.append(f"\n**建议**:\n{sug_text}")
            lines.append("")
    if result.elapsed_seconds:
        lines.append(f"\n⏱ 耗时: {result.elapsed_seconds:.1f}s")
    return "\n\n".join(lines)
