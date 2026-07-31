"""PdfAnnotationRepo — centralized PDF region annotation store."""

import json
import os
import sqlite3
from typing import Optional


DB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data")
DB_PATH = os.path.join(DB_DIR, "cases.db")


class PdfAnnotationRepo:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        d = os.path.dirname(db_path)
        if d:
            os.makedirs(d, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pdf_annotations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pdf_name TEXT NOT NULL,
                    pdf_path TEXT,
                    page INTEGER NOT NULL,
                    rect TEXT,
                    coord_system TEXT,
                    extracted_text TEXT,
                    image_clip_path TEXT,
                    issue_group TEXT,
                    issue_type TEXT NOT NULL,
                    note TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_pa_pdf_name
                ON pdf_annotations(pdf_name)
            """)

    def save(self, pdf_name: str, pdf_path: str, page: int,
             rect: str, coord_system: str, extracted_text: str,
             image_clip_path: str, issue_group: str,
             issue_type: str, note: str) -> int:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO pdf_annotations "
                "(pdf_name, pdf_path, page, rect, coord_system, "
                "extracted_text, image_clip_path, issue_group, "
                "issue_type, note) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pdf_name, pdf_path, page, rect, coord_system,
                 extracted_text, image_clip_path, issue_group,
                 issue_type, note),
            )
            return cur.lastrowid

    def get(self, pdf_name: Optional[str] = None) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            if pdf_name:
                rows = conn.execute(
                    "SELECT * FROM pdf_annotations WHERE pdf_name = ? "
                    "ORDER BY page, id", (pdf_name,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pdf_annotations "
                    "ORDER BY pdf_name, page, id"
                ).fetchall()
            return [dict(r) for r in rows]

    def delete(self, ann_id: int) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM pdf_annotations WHERE id = ?", (ann_id,))
            return conn.total_changes > 0

    def delete_by_pdf(self, pdf_name: str) -> int:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "DELETE FROM pdf_annotations WHERE pdf_name = ?",
                (pdf_name,),
            )
            return conn.total_changes

    def get_stats(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            pdfs = conn.execute(
                "SELECT COUNT(DISTINCT pdf_name) FROM pdf_annotations"
            ).fetchone()[0]
            total = conn.execute(
                "SELECT COUNT(*) FROM pdf_annotations"
            ).fetchone()[0]
            return {"pdfs": pdfs, "total": total}

    def export_json(self, pdf_name: str) -> str:
        anns = self.get(pdf_name)
        return json.dumps(anns, ensure_ascii=False, indent=2, default=str)
