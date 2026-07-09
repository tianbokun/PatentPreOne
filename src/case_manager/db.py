from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Optional

from .models import Case, CaseFile, FILE_TYPES, REQUIRED_TYPES

DB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
DB_PATH = os.path.join(DB_DIR, "cases.db")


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
                    pinned_at TEXT NOT NULL DEFAULT ''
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
                    FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE
                )
            """)
            # Ensure foreign keys work
            conn.execute("PRAGMA foreign_keys = ON")
            self._migrate(conn)

    def _migrate(self, conn):
        cursor = conn.execute("PRAGMA table_info(cases)")
        cols = {row[1] for row in cursor.fetchall()}
        if "is_pinned" not in cols:
            conn.execute("ALTER TABLE cases ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0")
        if "pinned_at" not in cols:
            conn.execute("ALTER TABLE cases ADD COLUMN pinned_at TEXT NOT NULL DEFAULT ''")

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

    def list_cases(self, sort_by: str = "updated_at", sort_dir: str = "DESC") -> list[Case]:
        allowed_sort = {"created_at", "updated_at", "case_name"}
        if sort_by not in allowed_sort:
            sort_by = "updated_at"
        dir_sql = "DESC" if sort_dir.upper() == "DESC" else "ASC"
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT id, case_name, status, created_at, updated_at, is_pinned, pinned_at FROM cases ORDER BY is_pinned DESC, {sort_by} {dir_sql}"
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

    def delete_case(self, case_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM case_files WHERE case_id = ?", (case_id,))
            conn.execute("DELETE FROM cases WHERE id = ?", (case_id,))
            return conn.total_changes > 0

    # ---- Files ----

    def set_file_path(self, case_id: str, file_type: str, file_path: str) -> Optional[CaseFile]:
        if file_type not in FILE_TYPES:
            return None
        if not os.path.exists(file_path):
            return None
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        file_name = os.path.basename(file_path)
        file_size = os.path.getsize(file_path)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            # Check if file entry already exists
            existing = conn.execute(
                "SELECT id FROM case_files WHERE case_id = ? AND file_type = ?",
                (case_id, file_type),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE case_files SET file_name = ?, file_path = ?, file_size = ?, added_at = ? WHERE id = ?",
                    (file_name, file_path, file_size, now, existing[0]),
                )
                file_id = existing[0]
            else:
                file_id = Case.new_id()
                conn.execute(
                    "INSERT INTO case_files (id, case_id, file_type, file_name, file_path, file_size, added_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (file_id, case_id, file_type, file_name, file_path, file_size, now),
                )
            self._touch_case(conn, case_id)
            return CaseFile(
                id=file_id, case_id=case_id, file_type=file_type,
                file_name=file_name, file_path=file_path,
                file_size=file_size, added_at=now,
            )

    def remove_file(self, case_id: str, file_type: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(
                "DELETE FROM case_files WHERE case_id = ? AND file_type = ?",
                (case_id, file_type),
            )
            if conn.total_changes > 0:
                self._touch_case(conn, case_id)
                return True
            return False

    def _load_files(self, conn, case_id: str) -> dict[str, CaseFile]:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, case_id, file_type, file_name, file_path, file_size, added_at FROM case_files WHERE case_id = ?",
            (case_id,),
        ).fetchall()
        files = {}
        for row in rows:
            cf = CaseFile(**dict(row))
            files[cf.file_type] = cf
        return files

    def _touch_case(self, conn, case_id: str):
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (now, case_id))
