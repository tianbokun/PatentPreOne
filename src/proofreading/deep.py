from __future__ import annotations
import logging

from .models import ProofreadingIssue

logger = logging.getLogger("proofreading.deep")

_model = None


def _load_model() -> bool:
    global _model
    if _model is not None:
        return True
    try:
        import os
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from pycorrector import MacBertCorrector
            _model = MacBertCorrector("shibing624/macbert4csc-base-chinese")
        logger.info("MacBERT4CSC model loaded")
        return True
    except Exception as e:
        logger.warning(f"MacBERT model load failed (will skip CSC): {e}")
        return False


def check_deep(
    text: str,
    section: str = "",
    page: int = 1,
    confidence_threshold: float = 0.75,
) -> list[ProofreadingIssue]:
    if not text.strip():
        return []
    if not _load_model():
        return []

    issues: list[ProofreadingIssue] = []
    for line in text.split("\n"):
        line = line.strip()
        if len(line) < 6:
            continue
        try:
            result = _model.correct(line)
        except Exception as e:
            logger.debug(f"MacBERT correct error: {e}")
            continue

        target = result.get("target") if isinstance(result, dict) else None
        errors = result.get("errors") if isinstance(result, dict) else None
        if not target or not errors:
            continue
        if target == line:
            continue

        for err in errors:
            idx, orig_c, corr_c, prob = None, None, None, None
            if isinstance(err, (list, tuple)) and len(err) >= 3:
                orig_c = str(err[0])
                corr_c = str(err[1])
                idx = int(err[2]) if len(err) > 2 and isinstance(err[2], (int, float)) else None
                prob = float(err[3]) if len(err) > 3 else 0.85
            else:
                continue

            if prob < confidence_threshold:
                continue
            if idx is None:
                continue

            start = max(0, idx - 10)
            end = min(len(line), idx + 11)
            context = line[start:end]

            char_offset = len("".join(text.split(line)[0])) if line in text else 0
            pos_in_section = char_offset + idx

            issues.append(ProofreadingIssue(
                section=section,
                page=page,
                position=pos_in_section,
                original=context,
                suggested=context[:idx - start] + corr_c + context[idx - start + 1:],
                issue_type="疑似错字 (深度)",
                layer="deep",
                confidence=round(prob, 2),
                detail=f"MacBERT 检测: 第{idx + 1}字符「{orig_c}」建议改为「{corr_c}」",
            ))

    return issues
