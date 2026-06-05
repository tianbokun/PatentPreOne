import os
import shutil
import sqlite3
import uuid
from datetime import datetime
from typing import Optional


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
                    created_at TEXT NOT NULL,
                    updated_at TEXT DEFAULT '',
                    FOREIGN KEY (user_id) REFERENCES users(user_id)
                )
            """)

    def create(
        self,
        user_id: str,
        applicant_name: str = "",
        patent_title: str = "",
        source_filepath: Optional[str] = None,
    ) -> str:
        app_id = uuid.uuid4().hex[:12]
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        filename = ""
        file_path = ""
        if source_filepath and os.path.isfile(source_filepath):
            dest_dir = os.path.join(self.apps_dir, user_id, app_id)
            os.makedirs(dest_dir, exist_ok=True)
            ext = os.path.splitext(source_filepath)[1]
            filename = os.path.basename(source_filepath)
            dest_file = os.path.join(dest_dir, f"patent{ext}")
            shutil.copy2(source_filepath, dest_file)
            file_path = dest_file

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO applications
                   (app_id, user_id, applicant_name, patent_title, patent_filename, patent_file_path, created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (app_id, user_id, applicant_name, patent_title, filename, file_path, now),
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
            return dict(row) if row else None

    def list_by_user(self, user_id: str, limit: int = 100) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM applications WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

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
            return [dict(r) for r in rows]

    def delete(self, app_id: str):
        app = self.get(app_id)
        if app is None:
            return
        file_path = app.get("patent_file_path", "")
        if file_path and os.path.isfile(file_path):
            os.remove(file_path)
        parent = os.path.dirname(file_path) if file_path else ""
        if parent and os.path.isdir(parent):
            try:
                os.rmdir(parent)
            except OSError:
                pass
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM applications WHERE app_id=?", (app_id,))
