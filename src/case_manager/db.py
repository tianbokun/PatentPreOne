from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
from typing import Optional

from .models import Case, CaseFile, FILE_TYPES, MULTI_FILE_TYPES

DB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
DB_PATH = os.path.join(DB_DIR, "cases.db")

DEFAULT_TEMPLATE_ITEMS = [
    {"file_type": "applicant_pdf", "display": "申请人合并 PDF", "extensions": ".pdf", "required": True, "multi": False, "visible": True},
    {"file_type": "applicant_word", "display": "申请人形式检查 Word", "extensions": ".doc,.docx,.wps,.txt,.pdf", "required": True, "multi": False, "visible": True},
    {"file_type": "first_response", "display": "预审员第一次答复 Word", "extensions": ".doc,.docx,.wps,.txt,.pdf", "required": False, "multi": False, "visible": True},
    {"file_type": "rebuttal_pdf", "display": "申请人对于答复的反驳 PDF", "extensions": ".pdf", "required": False, "multi": False, "visible": True},
    {"file_type": "revised_application_pdf", "display": "申请人对于答复的修改申请文件 PDF", "extensions": ".doc,.docx,.wps,.txt,.pdf", "required": False, "multi": False, "visible": True},
    {"file_type": "second_response", "display": "预审员二次答复 Word", "extensions": ".doc,.docx,.wps,.txt,.pdf", "required": False, "multi": False, "visible": True},
    {"file_type": "search_report", "display": "检索报告", "extensions": ".doc,.docx,.wps,.txt,.pdf", "required": False, "multi": False, "visible": True},
    {"file_type": "comparison_files", "display": "检索得到的对比文件", "extensions": ".doc,.docx,.wps,.pdf", "required": False, "multi": True, "visible": True},
]


class CaseRepo:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        d = os.path.dirname(db_path)
        if d:
            os.makedirs(d, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY,
                    case_name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT '进行中',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    pinned_at TEXT NOT NULL DEFAULT '',
                    is_closed INTEGER NOT NULL DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS case_files (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    file_name TEXT DEFAULT '',
                    file_path TEXT DEFAULT '',
                    file_size INTEGER DEFAULT 0,
                    added_at TEXT NOT NULL,
                    display_label TEXT NOT NULL DEFAULT '',
                    is_multi INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS file_templates (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    items_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("PRAGMA foreign_keys = ON")
            self._migrate(conn)
            self._init_templates(conn)

    def _migrate(self, conn):
        cursor = conn.execute("PRAGMA table_info(cases)")
        cols = {row[1] for row in cursor.fetchall()}
        if "is_pinned" not in cols:
            conn.execute("ALTER TABLE cases ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0")
        if "pinned_at" not in cols:
            conn.execute("ALTER TABLE cases ADD COLUMN pinned_at TEXT NOT NULL DEFAULT ''")
        if "is_closed" not in cols:
            conn.execute("ALTER TABLE cases ADD COLUMN is_closed INTEGER NOT NULL DEFAULT 0")

        cursor2 = conn.execute("PRAGMA table_info(case_files)")
        cf_cols = {row[1] for row in cursor2.fetchall()}
        if "display_label" not in cf_cols:
            conn.execute("ALTER TABLE case_files ADD COLUMN display_label TEXT NOT NULL DEFAULT ''")
        if "is_multi" not in cf_cols:
            conn.execute("ALTER TABLE case_files ADD COLUMN is_multi INTEGER NOT NULL DEFAULT 0")

    def _init_templates(self, conn):
        count = conn.execute("SELECT COUNT(*) FROM file_templates").fetchone()[0]
        if count > 0:
            return
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        tid = Case.new_id()
        conn.execute(
            "INSERT INTO file_templates (id, name, is_default, items_json, created_at) VALUES (?, ?, 1, ?, ?)",
            (tid, "标准预审案件", json.dumps(DEFAULT_TEMPLATE_ITEMS, ensure_ascii=False), now),
        )

    # ---- Cases ----

    def create_case(self, case_name: str) -> Case:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        c = Case(id=Case.new_id(), case_name=case_name, created_at=now, updated_at=now)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO cases (id, case_name, status, created_at, updated_at, is_pinned, pinned_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (c.id, c.case_name, c.status, c.created_at, c.updated_at, False, ""),
            )
        return c

    def get_case(self, case_id: str) -> Optional[Case]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT id, case_name, status, created_at, updated_at, is_pinned, pinned_at FROM cases WHERE id = ?",
                (case_id,),
            ).fetchone()
            if not row:
                return None
            c = Case(**dict(row))
            c.files = self._load_files(conn, case_id)
            return c

    def list_cases(self, sort_by: str = "updated_at", sort_dir: str = "DESC",
                   is_closed: Optional[bool] = None) -> list[Case]:
        allowed_sort = {"created_at", "updated_at", "case_name"}
        if sort_by not in allowed_sort:
            sort_by = "updated_at"
        dir_sql = "DESC" if sort_dir.upper() == "DESC" else "ASC"
        where = ""
        params: list = []
        if is_closed is not None:
            where = "WHERE is_closed = ?"
            params = [1 if is_closed else 0]
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT id, case_name, status, created_at, updated_at, "
                f"is_pinned, pinned_at, is_closed FROM cases "
                f"{where} ORDER BY is_pinned DESC, {sort_by} {dir_sql}",
                params,
            ).fetchall()
            cases = []
            for row in rows:
                c = Case(**dict(row))
                c.files = self._load_files(conn, c.id)
                cases.append(c)
            return cases

    def update_case(self, case_id: str, case_name: Optional[str] = None, status: Optional[str] = None) -> bool:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        updates = ["updated_at = ?"]
        params = [now]
        if case_name is not None:
            updates.append("case_name = ?")
            params.append(case_name)
        if status is not None:
            updates.append("status = ?")
            params.append(status)
        params.append(case_id)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                f"UPDATE cases SET {', '.join(updates)} WHERE id = ?", params,
            )
            return conn.total_changes > 0

    def set_pinned(self, case_id: str, pinned: bool) -> bool:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        pinned_at = now if pinned else ""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE cases SET is_pinned = ?, pinned_at = ?, updated_at = ? WHERE id = ?",
                (1 if pinned else 0, pinned_at, now, case_id),
            )
            return conn.total_changes > 0

    def set_closed(self, case_id: str, closed: bool) -> bool:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE cases SET is_closed = ?, updated_at = ? WHERE id = ?",
                (1 if closed else 0, now, case_id),
            )
            return conn.total_changes > 0

    def delete_case(self, case_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM case_files WHERE case_id = ?", (case_id,))
            conn.execute("DELETE FROM cases WHERE id = ?", (case_id,))
            return conn.total_changes > 0

    # ---- Files ----

    def set_file_path(self, case_id: str, file_type: str, file_path: str,
                      display_label: str = "") -> Optional[CaseFile]:
        if not file_type:
            return None
        if not os.path.exists(file_path):
            return None
        if file_type in MULTI_FILE_TYPES:
            return self.add_file(case_id, file_type, file_path, display_label=display_label)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        file_name = os.path.basename(file_path)
        file_size = os.path.getsize(file_path)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            existing = conn.execute(
                "SELECT id FROM case_files WHERE case_id = ? AND file_type = ?",
                (case_id, file_type),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE case_files SET file_name = ?, file_path = ?, file_size = ?, added_at = ?, display_label = ? WHERE id = ?",
                    (file_name, file_path, file_size, now, display_label, existing[0]),
                )
                file_id = existing[0]
            else:
                file_id = Case.new_id()
                conn.execute(
                    "INSERT INTO case_files (id, case_id, file_type, file_name, file_path, file_size, added_at, display_label) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (file_id, case_id, file_type, file_name, file_path, file_size, now, display_label),
                )
            self._touch_case(conn, case_id)
            return CaseFile(
                id=file_id, case_id=case_id, file_type=file_type,
                file_name=file_name, file_path=file_path,
                file_size=file_size, added_at=now, is_multi=False,
                display_label=display_label,
            )

    def add_file(self, case_id: str, file_type: str, file_path: str,
                 display_label: str = "") -> Optional[CaseFile]:
        if not file_type:
            return None
        if not os.path.exists(file_path):
            return None
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        file_name = os.path.basename(file_path)
        file_size = os.path.getsize(file_path)
        file_id = Case.new_id()
        is_multi = 1 if file_type in MULTI_FILE_TYPES else 0
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(
                "INSERT INTO case_files (id, case_id, file_type, file_name, file_path, file_size, added_at, display_label, is_multi) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (file_id, case_id, file_type, file_name, file_path, file_size, now, display_label, is_multi),
            )
            self._touch_case(conn, case_id)
        return CaseFile(
            id=file_id, case_id=case_id, file_type=file_type,
            file_name=file_name, file_path=file_path,
            file_size=file_size, added_at=now,
            display_label=display_label, is_multi=bool(is_multi),
        )

    def get_files(self, case_id: str, file_type: str) -> list[CaseFile]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM case_files WHERE case_id = ? AND file_type = ? ORDER BY added_at ASC",
                (case_id, file_type),
            ).fetchall()
            return [CaseFile(**dict(r)) for r in rows]

    def remove_file(self, case_id: str, file_type: str, file_id: Optional[str] = None) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            if file_id:
                conn.execute(
                    "DELETE FROM case_files WHERE case_id = ? AND file_type = ? AND id = ?",
                    (case_id, file_type, file_id),
                )
            else:
                conn.execute(
                    "DELETE FROM case_files WHERE case_id = ? AND file_type = ?",
                    (case_id, file_type),
                )
            if conn.total_changes > 0:
                self._touch_case(conn, case_id)
                return True
            return False

    def copy_case_files(self, case_id: str, dest_dir: str) -> tuple[int, int]:
        import zipfile
        from collections import OrderedDict

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT file_type, file_name, file_path "
                "FROM case_files WHERE case_id = ? ORDER BY file_type, added_at ASC",
                (case_id,),
            ).fetchall()
        os.makedirs(dest_dir, exist_ok=True)

        # 按 file_type 分组，保持插入顺序
        groups = OrderedDict()  # type -> list[(name, path)]
        for row in rows:
            ft = row["file_type"]
            groups.setdefault(ft, []).append(
                (row["file_name"] or os.path.basename(row["file_path"]),
                 row["file_path"])
            )

        copied = 0
        skipped = 0

        # 普通类型：直接复制文件
        for ft, files in groups.items():
            if ft in MULTI_FILE_TYPES:
                continue
            for name, src in files:
                if not src or not os.path.isfile(src):
                    skipped += 1
                    continue
                dest = os.path.join(dest_dir, name)
                if os.path.exists(dest):
                    base, ext = os.path.splitext(name)
                    counter = 1
                    while os.path.exists(dest):
                        dest = os.path.join(dest_dir, f"{base}({counter}){ext}")
                        counter += 1
                try:
                    shutil.copy2(src, dest)
                    copied += 1
                except Exception:
                    skipped += 1

        # 多文件类型：每个类型打一个 ZIP
        for ft, files in groups.items():
            if ft not in MULTI_FILE_TYPES:
                continue
            display = FILE_TYPES.get(ft, ft)
            zip_name = display + ".zip"
            zip_path = os.path.join(dest_dir, zip_name)
            # 避免覆盖已有 ZIP
            if os.path.exists(zip_path):
                base, ext = os.path.splitext(zip_name)
                counter = 1
                while os.path.exists(zip_path):
                    zip_path = os.path.join(dest_dir, f"{base}({counter}){ext}")
                    counter += 1
            type_copied = 0
            type_skipped = 0
            # 跟踪 ZIP 内已用文件名，处理重名
            used_names = set()
            try:
                with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for name, src in files:
                        if not src or not os.path.isfile(src):
                            type_skipped += 1
                            continue
                        arc_name = name
                        if arc_name in used_names:
                            b, e = os.path.splitext(arc_name)
                            c = 1
                            while arc_name in used_names:
                                arc_name = f"{b}({c}){e}"
                                c += 1
                        used_names.add(arc_name)
                        zf.write(src, arc_name)
                        type_copied += 1
            except Exception:
                type_skipped += len(files) - type_copied
            copied += type_copied
            skipped += type_skipped

        return copied, skipped

    # ---- Template CRUD ----

    def list_templates(self) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, name, is_default, items_json, created_at FROM file_templates ORDER BY is_default DESC, created_at DESC"
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["items"] = json.loads(d.get("items_json", "[]"))
                result.append(d)
            return result

    def get_template(self, template_id: str) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            r = conn.execute(
                "SELECT id, name, is_default, items_json, created_at FROM file_templates WHERE id = ?",
                (template_id,),
            ).fetchone()
            if not r:
                return None
            d = dict(r)
            d["items"] = json.loads(d.get("items_json", "[]"))
            return d

    def get_default_template(self) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            r = conn.execute(
                "SELECT id, name, is_default, items_json, created_at FROM file_templates WHERE is_default = 1 LIMIT 1"
            ).fetchone()
            if not r:
                return None
            d = dict(r)
            d["items"] = json.loads(d.get("items_json", "[]"))
            return d

    def save_template(self, name: str, items: list[dict], set_default: bool = False) -> str:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        tid = Case.new_id()
        items_json = json.dumps(items, ensure_ascii=False)
        with sqlite3.connect(self.db_path) as conn:
            if set_default:
                conn.execute("UPDATE file_templates SET is_default = 0 WHERE is_default = 1")
            conn.execute(
                "INSERT INTO file_templates (id, name, is_default, items_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (tid, name, 1 if set_default else 0, items_json, now),
            )
        return tid

    def update_template(self, template_id: str, name: str, items: list[dict],
                        set_default: bool = False) -> bool:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        items_json = json.dumps(items, ensure_ascii=False)
        with sqlite3.connect(self.db_path) as conn:
            if set_default:
                conn.execute("UPDATE file_templates SET is_default = 0 WHERE is_default = 1")
            conn.execute(
                "UPDATE file_templates SET name = ?, items_json = ?, is_default = ?, created_at = ? WHERE id = ?",
                (name, items_json, 1 if set_default else 0, now, template_id),
            )
            return conn.total_changes > 0

    def delete_template(self, template_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            tmpl = conn.execute(
                "SELECT is_default FROM file_templates WHERE id = ?", (template_id,)
            ).fetchone()
            if not tmpl:
                return False
            conn.execute("DELETE FROM file_templates WHERE id = ?", (template_id,))
            if tmpl[0] == 1:
                remaining = conn.execute(
                    "SELECT id FROM file_templates LIMIT 1"
                ).fetchone()
                if remaining:
                    conn.execute(
                        "UPDATE file_templates SET is_default = 1 WHERE id = ?",
                        (remaining[0],),
                    )
            return True

    def set_default_template(self, template_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("UPDATE file_templates SET is_default = 0 WHERE is_default = 1")
            conn.execute(
                "UPDATE file_templates SET is_default = 1 WHERE id = ?", (template_id,),
            )
            return conn.total_changes > 0

    # ---- Internal ----

    def _load_files(self, conn, case_id: str) -> dict[str, list[CaseFile]]:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM case_files WHERE case_id = ? ORDER BY file_type, added_at ASC",
            (case_id,),
        ).fetchall()
        files: dict[str, list[CaseFile]] = {}
        for row in rows:
            d = dict(row)
            ft = d["file_type"]
            cf = CaseFile(**d)
            cf.is_multi = bool(cf.is_multi)
            files.setdefault(ft, []).append(cf)
        return files

    def _touch_case(self, conn, case_id: str):
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (now, case_id))
