from __future__ import annotations
import json
import logging

from .models import ProofreadingIssue

logger = logging.getLogger("proofreading.csc_llm")

LLM_API_URL = "http://127.0.0.1:8000/v1/chat/completions"
LLM_TIMEOUT = 15


def check_llm(
    text: str,
    section: str = "",
    page: int = 1,
    api_url: str = LLM_API_URL,
    timeout: int = LLM_TIMEOUT,
) -> list[ProofreadingIssue]:
    if not text.strip():
        return []

    prompt = f"""你是一个专利文档校对助手。请检查以下文本中的错别字、多字、漏字、语法问题。

要求：
1. 只输出 JSON 格式结果，不要其他文字
2. 如果没发现问题，输出 {{"issues": []}}
3. 如果发现问题，输出 {{"issues": [{{"position": 字符偏移, "original": "原文片段(前后各10字)", "suggested": "修正后片段", "issue_type": "错字/多字/漏字/语法", "detail": "说明"}}]}}
4. position 是问题字符在原文本中的偏移量（从0开始）
5. 只返回置信度高的问题，宁缺毋滥

文本：
{text[:4000]}
"""

    headers = {"Content-Type": "application/json"}
    body = {
        "model": "qwen2.5",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 2000,
    }

    try:
        import urllib.request
        import ssl

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        req = urllib.request.Request(
            api_url,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            resp_data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        logger.debug(f"LLM API call failed (graceful degrade): {e}")
        return []

    try:
        content = resp_data["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        raw_issues = parsed.get("issues", [])
    except (KeyError, IndexError, json.JSONDecodeError, TypeError) as e:
        logger.debug(f"LLM response parse failed: {e}")
        return []

    issues: list[ProofreadingIssue] = []
    for iss in raw_issues:
        pos = iss.get("position", 0)
        orig = iss.get("original", "")
        suggested = iss.get("suggested", "")
        issue_type = iss.get("issue_type", "疑似错字")
        detail = iss.get("detail", "")

        if not orig or not suggested:
            continue

        issues.append(ProofreadingIssue(
            section=section,
            page=page,
            position=pos,
            original=orig,
            suggested=suggested,
            issue_type=f"疑似{issue_type}",
            layer="deep",
            confidence=0.85,
            detail=detail or f"LLM 校对: {orig} → {suggested}",
        ))

    return issues
