import os

from src.llm.config_manager import APIConfigManager
from src.rag.knowledge_base import KnowledgeBase
from src.reporter.generator import generate_html_report, generate_markdown_report
from src.storage.manager import TaskManager
from src.storage.user_manager import UserManager
from src.storage.app_manager import AppManager

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "app.db")
APPS_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "applications")

knowledge_base = KnowledgeBase()
try:
    knowledge_base.build()
except Exception as e:
    print(f"KB init warning (lazy): {e}")

storage = TaskManager()
user_manager = UserManager(DB_PATH)
app_manager = AppManager(DB_PATH, APPS_DIR)

_USER_CACHE: dict[str, dict] = {}


def get_api_manager(user_id: str) -> APIConfigManager:
    return APIConfigManager(user_id=user_id, db_path=DB_PATH)


def ensure_api_configs(user_id: str):
    mgr = get_api_manager(user_id)
    if not mgr.get_all():
        legacy = APIConfigManager()
        for c in legacy.get_all():
            try:
                mgr.add(c)
            except ValueError:
                pass
