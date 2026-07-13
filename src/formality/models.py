from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CheckResult:
    rule_id: str
    title: str
    passed: bool
    severity: str = "warning"
    detail: str = ""
    suggestion: str = ""
    location: str = ""
    page: Optional[int] = None
    matched_text: str = ""


@dataclass
class SectionText:
    name: str
    text: str
    page_range: tuple[int, int] = (0, 0)


@dataclass
class PatentApplication:
    sections: dict[str, SectionText] = field(default_factory=dict)
    images: list[ExtractedImage] = field(default_factory=list)
    raw_text: str = ""
    _pages_text: list[tuple[int, str]] = field(default_factory=list, repr=False)

    def get(self, key: str) -> Optional[str]:
        s = self.sections.get(key)
        return s.text if s else None

    def page_for_text(self, needle: str) -> Optional[int]:
        offset = self.raw_text.find(needle)
        if offset < 0:
            return None
        pos = 0
        for page_num, text in self._pages_text:
            pos += len(text) + 1
            if pos > offset:
                return page_num
        return None

    def page_for_position(self, section_key: str, position: int) -> Optional[int]:
        sec = self.sections.get(section_key)
        if not sec:
            return None
        start, end = sec.page_range
        cumulative = 0
        for page_num, text in self._pages_text[start:end + 1]:
            if position < cumulative + len(text):
                return page_num
            cumulative += len(text) + 1
        return None


@dataclass
class ExtractedImage:
    page: int
    index: int
    width: int
    height: int
    data: bytes
    label: str = ""


@dataclass
class ApplicantInfo:
    name: str = ""
    address: str = ""
    zip_code: str = ""
    credit_code: str = ""


@dataclass
class RequestForm:
    invention_title: str = ""
    inventors: list[dict] = field(default_factory=list)
    applicant: ApplicantInfo = field(default_factory=ApplicantInfo)
    contact_person: str = ""
    contact_address: str = ""
    has_agent: bool = False
    agent_name: str = ""
    agent_code: str = ""
    agent_doc_no: str = ""
    abstract_drawing_fig: str = ""
    novelty_grace_period: bool = False


@dataclass
class ExaminationReport:
    total_checks: int = 0
    passed: int = 0
    failed: int = 0
    results: list[CheckResult] = field(default_factory=list)


@dataclass
class FormalityReport:
    patent_title: str = ""
    summary: ExaminationReport = field(default_factory=ExaminationReport)
    category_reports: dict[str, ExaminationReport] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
