from __future__ import annotations
import json
from dataclasses import dataclass, field


@dataclass
class Claim:
    number: int
    text: str
    type: str = ""
    depends_on: list[int] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"claim_{self.number}"


@dataclass
class ParsedClaims:
    technical_field: str = ""
    independent_claims: list[str] = field(default_factory=list)
    dependent_claims: list[str] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    technical_features: list[str] = field(default_factory=list)
    terminology: dict[str, str] = field(default_factory=dict)
    _error: str = ""
    _raw_response: str = ""

    def to_dict(self) -> dict:
        d = {
            "technical_field": self.technical_field,
            "independent_claims": self.independent_claims,
            "dependent_claims": self.dependent_claims,
            "claims": [{"number": c.number, "text": c.text, "type": c.type, "depends_on": c.depends_on} for c in self.claims],
            "technical_features": self.technical_features,
            "terminology": self.terminology,
            "_error": self._error,
            "_raw_response": self._raw_response,
        }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "ParsedClaims":
        claims = []
        raw_claims = d.get("claims", [])
        if raw_claims:
            for c in raw_claims:
                if isinstance(c, dict):
                    claims.append(Claim(
                        number=c.get("number", 0),
                        text=c.get("text", ""),
                        type=c.get("type", ""),
                        depends_on=c.get("depends_on", []),
                    ))
        result = cls(
            technical_field=d.get("technical_field", ""),
            independent_claims=d.get("independent_claims", []),
            dependent_claims=d.get("dependent_claims", []),
            claims=claims,
            technical_features=d.get("technical_features", []),
            terminology=d.get("terminology", {}),
            _error=d.get("_error", ""),
            _raw_response=d.get("_raw_response", ""),
        )
        if not claims and result.independent_claims:
            result.claims = cls._legacy_claims(result.independent_claims, result.dependent_claims)
        return result

    @staticmethod
    def _legacy_claims(independent: list[str], dependent: list[str]) -> list[Claim]:
        claims: list[Claim] = []
        for i, text in enumerate(independent):
            n = i + 1
            claims.append(Claim(number=n, text=text, type="independent"))
        for i, text in enumerate(dependent):
            n = len(independent) + i + 1
            claims.append(Claim(number=n, text=text, type="dependent"))
        return claims

    @staticmethod
    def _reparse_from_raw(raw_response: str) -> "ParsedClaims":
        """从缓存的 LLM 原始响应中重试 JSON 解析，不调用 LLM。"""
        if not raw_response or not raw_response.strip():
            return ParsedClaims(_error="缓存原始响应为空")
        cleaned = raw_response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1]
            cleaned = cleaned.rsplit("\n", 1)[0]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3].strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            data = json.loads(cleaned, strict=False)
        result = ParsedClaims.from_dict(data)
        result._raw_response = raw_response
        if not result.claims and not result.independent_claims and not result.technical_field:
            result._error = f"重解析仍为空，原始响应: {raw_response[:200]}"
        return result
