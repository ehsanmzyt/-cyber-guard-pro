"""
CYBER GUARD PRO
Telegram cybersecurity learning bot.
Safe-by-design: offline simulations, defensive education, and analysis of
user-submitted text. No remote exploitation, credential collection, DoS,
stealth, persistence, or arbitrary target scanning.

Runtime: Python 3.10+
Library: python-telegram-bot 21.x
Required environment variables:
  BOT_TOKEN
Optional:
  ADMIN_ID       Telegram numeric user ID
  DB_PATH        SQLite database path (default: cyber_guard.sqlite3)
  PORT           health-check HTTP port (default: 10000)
"""
from __future__ import annotations

import os
import re
import json
import html
import time
import math
import base64
import hashlib
import logging
import sqlite3
import threading
import socket
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse
from typing import Optional, Iterable

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters,
)

# ---------------------------------------------------------------------------
# Configuration and logging
# ---------------------------------------------------------------------------

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.isdigit() else 0
DB_PATH = os.getenv("DB_PATH", "cyber_guard.sqlite3")
PORT = int(os.getenv("PORT", "10000"))
BOT_NAME = "Cyber Guard Pro"
PAGE_SIZE = 8
MAX_INPUT = 3500

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("cyber-guard")


# ---------------------------------------------------------------------------
# SQLite storage
# ---------------------------------------------------------------------------

class Database:
    """Small SQLite data layer with parameterized queries and safe commits."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self._initialize()

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _initialize(self):
        with self.lock, self.connect() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT NOT NULL DEFAULT '',
                first_name TEXT NOT NULL DEFAULT '',
                joined_at TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                points INTEGER NOT NULL DEFAULT 0,
                completed_lessons INTEGER NOT NULL DEFAULT 0,
                quiz_attempts INTEGER NOT NULL DEFAULT 0,
                quiz_correct INTEGER NOT NULL DEFAULT 0,
