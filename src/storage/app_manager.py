import json
import os
import shutil
import sqlite3
import uuid
from datetime import datetime
from typing import Optional

from src.domain.patent_application import ApplicationFileSet


class AppManager:
    def __init__(self, db_path: str, apps_storage_dir: str):
        self.db_path = db_path
        self.apps_dir = apps_storage_dir
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        os.makedirs(apps_storage_dir, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS applications (
                    app_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    applicant_name TEXT DEFAULT '',
                    patent_title TEXT DEFAULT '',
                    patent_filename TEXT DEFAULT '',
                    patent_file_path TEXT DEFAULT '',
                    files_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT DEFAULT '',
                    FOREIGN KEY (user_id) REFERENCES users(user_id)
                )
            """)
            self._migrate_add_column(conn, "applications", "files_json", "TEXT DEFAULT '{}'")

    @staticmethod
    def _migrate_add_column(conn: sqlite3.Connection, table: str, column: str, col_def: str):
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")
        except sqlite3.OperationalError:
            pass

    def create(
        self,
        user_id: str,
        applicant_name: str = "",
        patent_title: str = "",
        source_filepath: Optional[str] = None,
        files: Optional[dict[str, str]] = None,
    ) -> str:
        if not files and not source_filepath:
            raise ValueError("至少需要上传一个文件才能创建申请")

        app_id = uuid.uuid4().hex[:12]
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dest_dir = os.path.join(self.apps_dir, user_id, app_id)

        filename = ""
        file_path = ""
        file_set = ApplicationFileSet()

        if files:
            os.makedirs(dest_dir, exist_ok=True)
            for type_key, src_path in files.items():
                if not src_path or not os.path.isfile(src_path):
                    continue
                orig_name = os.path.basename(src_path)
                ext = os.path.splitext(src_path)[1]
                dest_file = os.path.join(dest_dir, f"{type_key}{ext}")
                shutil.copy2(src_path, dest_file)
                file_set.add_file(type_key, dest_file, orig_name)
                if not filename:
                    filename = orig_name
                    file_path = dest_file

        if source_filepath and os.path.isfile(source_filepath) and not file_set.files:
            os.makedirs(dest_dir, exist_ok=True)
            ext = os.path.splitext(source_filepath)[1]
            filename = os.path.basename(source_filepath)
            dest_file = os.path.join(dest_dir, f"patent{ext}")
            shutil.copy2(source_filepath, dest_file)
            file_path = dest_file
            file_set.add_file("claims", dest_file, filename)

        if not file_set.files:
            raise ValueError("上传的文件无效或不存在，无法创建申请")

        files_json = file_set.to_json()

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO applications
                   (app_id, user_id, applicant_name, patent_title, patent_filename, patent_file_path, files_json, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (app_id, user_id, applicant_name, patent_title, filename, file_path, files_json, now),
            )
        return app_id

    def update(
        self,
        app_id: str,
        applicant_name: Optional[str] = None,
        patent_title: Optional[str] = None,
    ):
        sets = []
        params = []
        if applicant_name is not None:
            sets.append("applicant_name=?")
            params.append(applicant_name)
        if patent_title is not None:
            sets.append("patent_title=?")
            params.append(patent_title)
        if not sets:
            return
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sets.append("updated_at=?")
        params.append(now)
        params.append(app_id)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                f"UPDATE applications SET {', '.join(sets)} WHERE app_id=?", params
            )

    def get(self, app_id: str) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM applications WHERE app_id=?", (app_id,)
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["file_set"] = ApplicationFileSet.from_json(result.get("files_json") or "{}")
            return result

    def get_file_set(self, app_id: str) -> ApplicationFileSet:
        app = self.get(app_id)
        if app is None:
            return ApplicationFileSet()
        return app.get("file_set", ApplicationFileSet())

    def list_by_user(self, user_id: str, limit: int = 100) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM applications WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["file_set"] = ApplicationFileSet.from_json(d.get("files_json") or "{}")
                result.append(d)
            return result

    def search(
        self, user_id: str, keyword: str, limit: int = 20
    ) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """SELECT * FROM applications
                   WHERE user_id=? AND (patent_title LIKE ? OR applicant_name LIKE ?)
                   ORDER BY created_at DESC LIMIT ?""",
                (user_id, f"%{keyword}%", f"%{keyword}%", limit),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["file_set"] = ApplicationFileSet.from_json(d.get("files_json") or "{}")
                result.append(d)
            return result

    def _delete_file(self, file_path: str) -> None:
        if file_path and os.path.isfile(file_path):
            os.remove(file_path)

    def _delete_directory(self, dir_path: str) -> None:
        if dir_path and os.path.isdir(dir_path):
            try:
                remaining = os.listdir(dir_path)
                for fname in remaining:
                    fpath = os.path.join(dir_path, fname)
                    if os.path.isfile(fpath):
                        os.remove(fpath)
                    elif os.path.isdir(fpath):
                        shutil.rmtree(fpath)
                os.rmdir(dir_path)
            except OSError:
                pass

    def delete(self, app_id: str):
        app = self.get(app_id)
        if app is None:
            return

        file_set = app.get("file_set", ApplicationFileSet())
        for finfo in file_set.files.values():
            self._delete_file(finfo.file_path)

        file_path = app.get("patent_file_path", "")
        if file_path and os.path.isfile(file_path) and file_path not in {finfo.file_path for finfo in file_set.files.values()}:
            self._delete_file(file_path)

        parent = os.path.dirname(file_path) if file_path else ""
        if parent and os.path.isdir(parent):
            try:
                remaining = [f for f in os.listdir(parent) if f != "__pycache__"]
                if not remaining:
                    os.rmdir(parent)
            except OSError:
                pass

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM applications WHERE app_id=?", (app_id,))
