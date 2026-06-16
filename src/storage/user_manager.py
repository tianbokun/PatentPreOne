import hashlib
import os
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Optional


class UserManager:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id)
                )
            """)

    def register(self, username: str, password: str) -> str:
        with sqlite3.connect(self.db_path) as conn:
            existing = conn.execute(
                "SELECT 1 FROM users WHERE username=?", (username,)
            ).fetchone()
            if existing:
                raise ValueError(f"用户名 '{username}' 已被注册")
            user_id = uuid.uuid4().hex[:12]
            password_hash = hashlib.sha256(password.encode()).hexdigest()
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "INSERT INTO users (user_id, username, password_hash, created_at) VALUES (?,?,?,?)",
                (user_id, username, password_hash, now),
            )
        return user_id

    def login(self, username: str, password: str) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
            if row is None:
                return None
            user = dict(row)
            pw_hash = hashlib.sha256(password.encode()).hexdigest()
            if user["password_hash"] != pw_hash:
                return None
            return {"user_id": user["user_id"], "username": user["username"]}

    def create_session(self, user_id: str, days: int = 30) -> str:
        session_token = uuid.uuid4().hex
        now = datetime.now()
        expires_at = now + timedelta(days=days)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO sessions (session_token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                (session_token, user_id, now.strftime("%Y-%m-%d %H:%M:%S"), expires_at.strftime("%Y-%m-%d %H:%M:%S")),
            )
        return session_token

    def validate_session(self, token: str) -> Optional[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """SELECT u.user_id, u.username FROM sessions s
                   JOIN users u ON s.user_id = u.user_id
                   WHERE s.session_token = ? AND s.expires_at > datetime('now')""",
                (token,),
            ).fetchone()
            return dict(row) if row else None

    def delete_session(self, token: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE session_token=?", (token,))

    def get_or_create_default_user(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT user_id, username FROM users WHERE username='default'"
            ).fetchone()
            if row:
                return dict(row)
            user_id = uuid.uuid4().hex[:12]
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "INSERT INTO users (user_id, username, password_hash, created_at) VALUES (?,?,?,?)",
                (user_id, "default", "", now),
            )
            return {"user_id": user_id, "username": "default"}
