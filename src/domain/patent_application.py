import json
from dataclasses import dataclass, field

FILE_TYPE_DEFINITIONS: list[tuple[str, str]] = [
    ("claims", "权利要求书"),
    ("description", "说明书"),
    ("abstract", "说明书摘要"),
    ("drawings", "说明书附图"),
    ("request_form", "发明专利请求书"),
    ("exam_request", "实质审查请求书"),
]

FILE_TYPE_KEYS: list[str] = [k for k, _ in FILE_TYPE_DEFINITIONS]
FILE_TYPE_DISPLAY: dict[str, str] = {k: v for k, v in FILE_TYPE_DEFINITIONS}


@dataclass
class FileInfo:
    original_name: str
    file_path: str


@dataclass
class ApplicationFileSet:
    files: dict[str, FileInfo] = field(default_factory=dict)

    def add_file(self, type_key: str, file_path: str, original_name: str) -> None:
        if type_key not in FILE_TYPE_KEYS:
            raise ValueError(f"Unknown file type key: {type_key}")
        self.files[type_key] = FileInfo(original_name=original_name, file_path=file_path)

    @property
    def available_types(self) -> list[str]:
        return [k for k in FILE_TYPE_KEYS if k in self.files]

    @property
    def available_display_names(self) -> list[str]:
        return [FILE_TYPE_DISPLAY[k] for k in self.available_types]

    def get_file_paths(self, selected_types: list[str] | None = None) -> dict[str, str]:
        if selected_types is None:
            selected_types = self.available_types
        return {k: self.files[k].file_path for k in selected_types if k in self.files}

    def filter(self, selected_types: list[str]) -> "ApplicationFileSet":
        result = ApplicationFileSet()
        for k in selected_types:
            if k in self.files:
                result.files[k] = self.files[k]
        return result

    def to_json(self) -> str:
        return json.dumps(
            {
                k: {"original_name": v.original_name, "file_path": v.file_path}
                for k, v in self.files.items()
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, json_str: str) -> "ApplicationFileSet":
        if not json_str or json_str.strip() in ("", "{}"):
            return cls()
        data = json.loads(json_str)
        result = cls()
        for k, v in data.items():
            result.files[k] = FileInfo(original_name=v["original_name"], file_path=v["file_path"])
        return result

    @property
    def first_file_path(self) -> str:
        for k in FILE_TYPE_KEYS:
            if k in self.files:
                return self.files[k].file_path
        return ""

    @property
    def first_file_name(self) -> str:
        for k in FILE_TYPE_KEYS:
            if k in self.files:
                return self.files[k].original_name
        return ""

    @property
    def file_count(self) -> int:
        return len(self.files)

    def display_summary(self) -> str:
        names = self.available_display_names
        return ", ".join(names) if names else "无"
