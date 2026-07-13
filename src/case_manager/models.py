from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

FILE_TYPES = {
    "applicant_pdf": "申请人合并 PDF",
    "applicant_word": "申请人形式检查 Word",
    "first_response": "预审员第一次答复 Word",
    "rebuttal_pdf": "申请人对于答复的反驳 PDF",
    "revised_application_pdf": "申请人对于答复的修改申请文件 PDF",
    "second_response": "预审员二次答复 Word",
    "search_report": "检索报告",
}

REQUIRED_TYPES = {"applicant_pdf", "applicant_word"}

SUPPORTED_EXTENSIONS = {
    "applicant_pdf": ".pdf",
    "applicant_word": (".doc", ".docx", ".wps", ".txt", ".pdf"),
    "first_response": (".doc", ".docx", ".wps", ".txt", ".pdf"),
    "rebuttal_pdf": ".pdf",
    "revised_application_pdf": (".doc", ".docx", ".wps", ".txt", ".pdf"),
    "second_response": (".doc", ".docx", ".wps", ".txt", ".pdf"),
    "search_report": (".doc", ".docx", ".wps", ".txt", ".pdf"),
}


@dataclass
class CaseFile:
    id: str = ""
    case_id: str = ""
    file_type: str = ""
    file_name: str = ""
    file_path: str = ""
    file_size: int = 0
    added_at: str = ""

    @property
    def display_name(self) -> str:
        return FILE_TYPES.get(self.file_type, self.file_type)

    @property
    def is_word(self) -> bool:
        return self.file_path.lower().endswith((".doc", ".docx"))

    @property
    def is_pdf(self) -> bool:
        return self.file_path.lower().endswith(".pdf")


@dataclass
class Case:
    id: str = ""
    case_name: str = ""
    status: str = "进行中"
    created_at: str = ""
    updated_at: str = ""
    is_pinned: bool = False
    pinned_at: str = ""
    files: dict[str, CaseFile] = field(default_factory=dict)

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex[:12]

    def get_file(self, file_type: str) -> Optional[CaseFile]:
        return self.files.get(file_type)

    @property
    def has_required_files(self) -> bool:
        return all(ft in self.files for ft in REQUIRED_TYPES)
