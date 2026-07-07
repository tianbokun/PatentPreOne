import json
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Optional

DB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data", "tasks")
DB_PATH = os.path.join(DB_DIR, "tasks.db")
REPORTS_DIR = os.path.join(DB_DIR, "reports")


class TaskManager:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.reports_dir = REPORTS_DIR
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        os.makedirs(self.reports_dir, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    patent_name TEXT NOT NULL,
                    patent_filename TEXT DEFAULT '',
                    model_name TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    completed_at TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'running',
                    results_json TEXT DEFAULT '',
                    error_message TEXT DEFAULT '',
                    live_output TEXT DEFAULT ''
                )
            """)
            # Migrations for old schema
            for col in ("live_output", "user_id", "app_id", "references_json", "report_html", "pipeline_state_json"):
                try:
                    conn.execute(f"ALTER TABLE tasks ADD COLUMN {col} TEXT DEFAULT ''")
                except sqlite3.OperationalError:
                    pass

    # ---- CRUD ----

    def create_task(self, patent_name: str, patent_filename: str = "", model_name: str = "", user_id: str = "", app_id: str = "", references_json: str = "") -> str:
        task_id = uuid.uuid4().hex[:12]
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO tasks (task_id, patent_name, patent_filename, model_name, created_at, status, user_id, app_id, references_json) VALUES (?,?,?,?,?,?,?,?,?)",
                (task_id, patent_name, patent_filename, model_name, now, "running", user_id, app_id, references_json),
            )
        return task_id

    def complete_task(self, task_id: str, results: list[dict], report_html: str, report_md: str):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        results_json = json.dumps(results, ensure_ascii=False)

        # Save HTML report to file
        report_file = os.path.join(self.reports_dir, f"{task_id}.html")
        with open(report_file, "w", encoding="utf-8") as f:
            f.write(report_html)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE tasks SET status=?, completed_at=?, results_json=?, report_html=? WHERE task_id=?",
                ("completed", now, results_json, report_file, task_id),
            )

    def fail_task(self, task_id: str, error: str):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE tasks SET status=?, completed_at=?, error_message=? WHERE task_id=?",
                ("failed", now, error[:500], task_id),
            )

    def get_task(self, task_id: str) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                return None
            return dict(row)

    def list_tasks(self, limit: int = 50) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def list_tasks_by_user(self, user_id: str, limit: int = 100) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM tasks WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_task(self, task_id: str):
        report_file = os.path.join(self.reports_dir, f"{task_id}.html")
        if os.path.exists(report_file):
            os.remove(report_file)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM tasks WHERE task_id=?", (task_id,))

    def get_report_html(self, task_id: str) -> str:
        """Read HTML report from the saved file."""
        report_file = os.path.join(self.reports_dir, f"{task_id}.html")
        if os.path.exists(report_file):
            with open(report_file, "r", encoding="utf-8") as f:
                return f.read()
        return "<p style='color:gray;'>报告文件未找到</p>"

    def update_live_output(self, task_id: str, text: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE tasks SET live_output=? WHERE task_id=?",
                (text[:5000], task_id),
            )

    # ---- Checkpoint / Resume ----

    def save_pipeline_state(self, task_id: str, state_json: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE tasks SET pipeline_state_json=? WHERE task_id=?",
                (state_json, task_id),
            )

    def load_pipeline_state(self, task_id: str) -> Optional[str]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT pipeline_state_json FROM tasks WHERE task_id=?", (task_id,)
            ).fetchone()
            if row and row[0]:
                return row[0]
            return None

    def get_incomplete_task(self, patent_name: str, user_id: str) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM tasks WHERE patent_name=? AND user_id=? AND status='running' ORDER BY created_at DESC LIMIT 1",
                (patent_name, user_id),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    @staticmethod
    def summarize_results(results: list[dict]) -> str:
        counts = {}
        for r in results:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        parts = [f"{v}{k}" for k, v in sorted(counts.items())]
        return " / ".join(parts) if parts else "无结果"
