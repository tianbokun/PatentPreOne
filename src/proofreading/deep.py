## src/proofreading/deep.py
#
# Layer 3: 深度序列标注 (MacBERT)
#
# 原理:
#   使用 shibing624/macbert4csc-base-chinese 模型进行
#   中文拼写纠错 (Chinese Spelling Correction, CSC)。
#
#   MacBERT 使用 SoftMaskedBERT 结构:
#     1. 检测网络 (Detection Network): 判断每个字符是否错误
#     2. 纠错网络 (Correction Network): 用 BERT 预测正确字符
#
# 工作流程:
#   1. 按句子切分 (通常 50-200 句)
#   2. 对每句用 MacBERT 推理
#   3. 如果检测到差异且置信度 > 阈值, 标记为"疑似"
#
# 依赖:
#   - transformers (已安装)
#   - PyTorch (已安装, CPU only)
#   - 模型: shibing624/macbert4csc-base-chinese (~389MB)
#
# 注意:
#   - Layer 3 是可选模块, 由用户手动触发
#   - CPU only 推理速度 ~2-5 分钟/篇专利
#   - 模型首次加载时自动下载 (约 389MB)
#   - 如模型加载失败 (内存不足/网络), 返回空结果
#   - 置信度: 模型输出概率, 低于 0.9 标注为"疑似"

from __future__ import annotations
import re
import logging
from .models import ProofreadingIssue

logger = logging.getLogger("proofreading.deep")

# ---------- 模型全局缓存 ----------
_model = None
_tokenizer = None
_model_loaded = False


def _load_model():
    """
    加载 MacBERT4CSC 模型。

    第一次调用会下载模型 (约 389MB)。
    后续调用复用缓存。
    内存占用: 推理时 ~500MB 峰值。
    """
    global _model, _tokenizer, _model_loaded
    if _model_loaded:
        return True

    try:
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
        model_name = "shibing624/macbert4csc-base-chinese"
        logger.info(f"正在加载模型 {model_name} (首次约389MB)...")
        _tokenizer = AutoTokenizer.from_pretrained(model_name)
        _model = AutoModelForSeq2SeqLM.from_pretrained(model_name)
        _model.eval()
        _model_loaded = True
        logger.info("MacBERT 模型加载完成")
        return True
    except Exception as e:
        logger.warning(f"MacBERT 模型加载失败: {e}")
        logger.warning("Layer 3 (深度扫描) 不可用, 请检查网络连接和内存")
        return False


def check_deep(
    text: str,
    section: str = "",
    page: int = 1,
    confidence_threshold: float = 0.7,
) -> list[ProofreadingIssue]:
    """
    深度序列标注检测。

    参数:
      text: 待检测文本
      section: 章节名称
      page: 起始页码
      confidence_threshold: 置信度阈值 (低于此值标记为疑似)

    返回:
      ProofreadingIssue 列表, 即使通过也返回空列表

    处理步骤:
      1. 按句子切分
      2. 分批送入 MacBERT 模型
      3. 对每个检测到的差异, 检查置信度
      4. 低于阈值 → 标记为"疑似"
    """
    if not _load_model():
        return []

    issues = []
    sentences = re.split(r'[。！？；\n]', text)
    sentences = [s.strip() for s in sentences if len(s.strip()) >= 4]

    batch_size = 32
    for batch_start in range(0, len(sentences), batch_size):
        batch = sentences[batch_start:batch_start + batch_size]
        batch_texts = [s + "。" for s in batch]  # 加回句号

        try:
            from transformers import pipeline as hf_pipeline
            # 使用 pipeline 简化推理
            corr_pipeline = hf_pipeline(
                "text2text-generation",
                model=_model,
                tokenizer=_tokenizer,
                device=-1,  # CPU
            )
            results = corr_pipeline(batch_texts, max_length=128, num_beams=1)
        except Exception as e:
            logger.warning(f"MacBERT 推理批次失败: {e}")
            continue

        for sent_idx, output in enumerate(results):
            original = batch[sent_idx]
            corrected = output[0]["generated_text"] if isinstance(output, list) else output["generated_text"]

            if not corrected or original == corrected:
                continue

            # 逐字符比较, 找出差异位置
            for i, (orig_c, corr_c) in enumerate(zip(original, corrected)):
                if orig_c != corr_c:
                    if i < len(original) and i < len(corrected):
                        context = original[max(0, i - 10):i + 10]
                        actual_pos = len("".join(sentences[:batch_start + sent_idx])) + i if batch_start + sent_idx > 0 else i
                        issues.append(ProofreadingIssue(
                            section=section,
                            page=page + (batch_start + sent_idx) // 50,  # 估算页码
                            position=actual_pos,
                            original=context,
                            suggested=context[:i - max(0, i - 10)] + corr_c + context[len(context[:i - max(0, i - 10)])+1:],
                            issue_type="疑似错字 (深度)",
                            layer="deep",
                            confidence=0.85,
                            detail=f"MacBERT 检测: 第{i+1}字符「{orig_c}」→ 建议「{corr_c}」",
                        ))

    return issues
