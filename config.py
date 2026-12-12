import os

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip()
DB_PATH = os.getenv("DB_PATH", "cyber_guard.sqlite3")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
