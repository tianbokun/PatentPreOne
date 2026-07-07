from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any

from ..models import CheckResult, PatentApplication, RequestForm


class FormalityRule(ABC):
    rule_id: str = ""
    title: str = ""
    severity: str = "warning"

    @abstractmethod
    def check(
        self,
        patent: PatentApplication,
        request: RequestForm,
    ) -> CheckResult:
        ...

    def result(self, passed: bool, detail: str = "", suggestion: str = "", location: str = "") -> CheckResult:
        return CheckResult(
            rule_id=self.rule_id,
            title=self.title,
            passed=passed,
            severity=self.severity,
            detail=detail,
            suggestion=suggestion,
            location=location,
        )

    def passed(self, detail: str = "") -> CheckResult:
        return self.result(True, detail=detail)

    def failed(self, detail: str = "", suggestion: str = "", location: str = "") -> CheckResult:
        return self.result(False, detail=detail, suggestion=suggestion, location=location)
