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
                is_blocked INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS lesson_progress (
                user_id INTEGER NOT NULL,
                lesson_id TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                PRIMARY KEY (user_id, lesson_id),
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            );
            CREATE TABLE IF NOT EXISTS quiz_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                quiz_id TEXT NOT NULL,
                answer_index INTEGER NOT NULL,
                is_correct INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            );
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                event TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_activity_user ON activity(user_id);
            CREATE INDEX IF NOT EXISTS idx_activity_time ON activity(created_at);
            """)

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def upsert_user(self, user):
        now = self.now()
        with self.lock, self.connect() as con:
            con.execute("""
                INSERT INTO users(user_id, username, first_name, joined_at, last_seen)
                VALUES(?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username=excluded.username,
                    first_name=excluded.first_name,
                    last_seen=excluded.last_seen
            """, (
                user.id, user.username or "", user.first_name or "", now, now
            ))
            con.execute(
                "INSERT INTO activity(user_id,event,details,created_at) VALUES(?,?,?,?)",
                (user.id, "interaction", "user activity", now),
            )

    def user(self, user_id: int):
        with self.connect() as con:
            return con.execute(
                "SELECT * FROM users WHERE user_id=?", (user_id,)
            ).fetchone()

    def add_points(self, user_id: int, amount: int):
        with self.lock, self.connect() as con:
            con.execute(
                "UPDATE users SET points=MAX(0,points+?) WHERE user_id=?",
                (amount, user_id),
            )

    def complete_lesson(self, user_id: int, lesson_id: str):
        now = self.now()
        with self.lock, self.connect() as con:
            cur = con.execute("""
                INSERT OR IGNORE INTO lesson_progress(user_id,lesson_id,completed_at)
                VALUES(?,?,?)
            """, (user_id, lesson_id, now))
            if cur.rowcount:
                con.execute("""
                    UPDATE users
                    SET points=points+10, completed_lessons=completed_lessons+1
                    WHERE user_id=?
                """, (user_id,))
                return True
            return False

    def save_quiz(self, user_id: int, quiz_id: str, answer: int, correct: bool):
        with self.lock, self.connect() as con:
            con.execute("""
                INSERT INTO quiz_results(user_id,quiz_id,answer_index,is_correct,created_at)
                VALUES(?,?,?,?,?)
            """, (user_id, quiz_id, answer, int(correct), self.now()))
            con.execute("""
                UPDATE users SET quiz_attempts=quiz_attempts+1,
                    quiz_correct=quiz_correct+? WHERE user_id=?
            """, (int(correct), user_id))
            if correct:
                con.execute("UPDATE users SET points=points+5 WHERE user_id=?", (user_id,))

    def log(self, user_id: Optional[int], event: str, details: str = ""):
        with self.lock, self.connect() as con:
            con.execute(
                "INSERT INTO activity(user_id,event,details,created_at) VALUES(?,?,?,?)",
                (user_id, event[:80], details[:500], self.now()),
            )

    def stats(self):
        with self.connect() as con:
            total = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            today = con.execute(
                "SELECT COUNT(*) FROM users WHERE date(joined_at)=date('now')"
            ).fetchone()[0]
            active = con.execute(
                "SELECT COUNT(*) FROM users WHERE last_seen >= datetime('now','-7 days')"
            ).fetchone()[0]
            starts = con.execute(
                "SELECT COUNT(*) FROM activity WHERE event='start'"
            ).fetchone()[0]
            attempts = con.execute("SELECT COUNT(*) FROM quiz_results").fetchone()[0]
            return {
                "users": total, "joined_today": today, "active_7d": active,
                "starts": starts, "quiz_attempts": attempts,
            }

    def leaderboard(self, limit=10):
        with self.connect() as con:
            return con.execute("""
                SELECT first_name, username, points, completed_lessons
                FROM users WHERE is_blocked=0
                ORDER BY points DESC, completed_lessons DESC LIMIT ?
            """, (limit,)).fetchall()

    def all_user_ids(self):
        with self.connect() as con:
            return [r[0] for r in con.execute(
                "SELECT user_id FROM users WHERE is_blocked=0"
            ).fetchall()]

    def set_blocked(self, user_id: int, blocked: bool):
        with self.lock, self.connect() as con:
            con.execute(
                "UPDATE users SET is_blocked=? WHERE user_id=?",
                (int(blocked), user_id),
            )

    def recent_activity(self, limit=15):
        with self.connect() as con:
            return con.execute("""
                SELECT user_id,event,details,created_at FROM activity
                ORDER BY id DESC LIMIT ?
            """, (limit,)).fetchall()


DB = Database(DB_PATH)


# ---------------------------------------------------------------------------
# Learning content: structured lessons and quizzes
# --------------------------------------------------------------------------------------

LESSONS = [
    {
        "id": "crypto_01", "category": "رمزنگاری", "title": "Encoding، Encryption و Hashing",
        "body": (
            "این سه مفهوم شبیه هم به نظر می‌رسند اما هدف متفاوتی دارند.\n\n"
            "• Encoding برای تبدیل قالب داده است؛ مثل تبدیل متن به Base64. معمولاً رازدار نیست.\n"
            "• Encryption برای محرمانگی است و با کلید مناسب می‌توان متن را رمزگشایی کرد.\n"
            "• Hashing داده را به اثرانگشت با طول ثابت تبدیل می‌کند و برای بررسی یکپارچگی کاربرد دارد.\n\n"
            "مثال: Base64 رمزنگاری نیست؛ هرکسی می‌تواند آن را Decode کند. SHA-256 یک هش است و راه برگشت مستقیم ندارد.\n"
            "در طراحی امن، برای رمز عبور از الگوریتم‌های مخصوص ذخیره رمز مثل Argon2 یا bcrypt استفاده می‌شود، نه هش سریع ساده."
        ),
        "task": "تمرین: عبارت `Cyber Guard` را با Base64 کدگذاری کن و توضیح بده چرا این کار محرمانگی ایجاد نمی‌کند."
    },
    {
        "id": "crypto_02", "category": "رمزنگاری", "title": "رمزنگاری متقارن و نامتقارن",
        "body": (
            "در رمزنگاری متقارن، یک کلید مشترک برای رمزگذاری و رمزگشایی استفاده می‌شود؛ مدیریت امن کلید اهمیت زیادی دارد.\n"
            "در رمزنگاری نامتقارن، یک جفت کلید عمومی و خصوصی وجود دارد. کلید عمومی قابل انتشار است و کلید خصوصی باید محرمانه بماند.\n"
            "AES نمونه‌ای شناخته‌شده از رمزنگاری متقارن است. RSA و خانواده ECC در کاربردهای نامتقارن دیده می‌شوند.\n"
            "در ارتباط امن، معمولاً از رمزنگاری نامتقارن یا تبادل کلید برای ایجاد کلید نشست استفاده می‌شود و سپس داده با الگوریتم متقارن محافظت می‌شود.\n"
            "گواهی دیجیتال کمک می‌کند هویت سرویس به کلید عمومی پیوند داده شود.\n"
            "هیچ الگوریتمی به‌تنهایی همه مشکلات امنیتی را حل نمی‌کند؛ پیاده‌سازی و مدیریت کلید هم مهم‌اند."
        ),
        "task": "تمرین: در یک پیام‌رسان امن، چرا استفاده از یک کلید متقارن برای همه کاربران انتخاب مناسبی نیست؟"
    },
    {
        "id": "crypto_03", "category": "رمزنگاری", "title": "Base64 و Hex",
        "body": (
            "Base64 و Hex دو روش نمایش داده باینری به شکل متنی هستند.\n"
            "Base64 معمولاً حجم داده را حدود یک‌سوم افزایش می‌دهد و در انتقال داده‌های باینری در قالب متنی کاربرد دارد.\n"
            "Hex هر بایت را با دو رقم شانزده‌شانزدهی نمایش می‌دهد؛ برای دیدن بایت‌های فایل و هش‌ها مفید است.\n"
            "این دو روش امنیت ایجاد نمی‌کنند و نباید برای پنهان‌کردن رمز یا اطلاعات حساس استفاده شوند.\n"
            "در بررسی شواهد دیجیتال، تبدیل Hex می‌تواند به تشخیص امضای فایل و ساختار باینری کمک کند.\n"
            "همیشه هنگام Decode کردن ورودی ناشناس، اندازه داده را محدود کن."
        ),
        "task": "تمرین: عبارت ساده‌ای را Base64 کن و سپس آن را برگردان؛ نتیجه را با متن اصلی مقایسه کن."
    },
    {
        "id": "crypto_04", "category": "رمزنگاری", "title": "هش و یکپارچگی فایل",
        "body": (
            "هش رمزنگارانه برای ساخت اثرانگشت داده استفاده می‌شود.\n"
            "SHA-256 خروجی ۲۵۶ بیتی تولید می‌کند. تغییر کوچک در ورودی معمولاً خروجی کاملاً متفاوتی می‌سازد.\n"
            "برای بررسی اینکه فایل هنگام انتقال تغییر نکرده، هش فایل را در دو سمت مقایسه می‌کنند.\n"
            "برابر بودن هش با احتمال بسیار بالا نشان می‌دهد محتوای فایل یکسان است؛ اما منشأ یا بی‌خطر بودن فایل را ثابت نمی‌کند.\n"
            "MD5 و SHA-1 برای کاربردهای امنیتی جدید مناسب نیستند، چون ضعف برخورد دارند.\n"
            "برای ذخیره گذرواژه، از password hashing کند و دارای salt استفاده می‌شود."
        ),
        "task": "تمرین: دو متن با تفاوت یک حرف بساز و هش SHA-256 آن‌ها را با ابزار آموزشی بات مقایسه کن."
    },
    {
        "id": "forensics_01", "category": "جرم‌یابی دیجیتال", "title": "زنجیره نگهداری شواهد",
        "body": (
            "Chain of Custody مستند می‌کند که یک مدرک از زمان جمع‌آوری تا بررسی در اختیار چه کسی بوده است.\n"
            "ثبت زمان، فرد تحویل‌دهنده، فرد تحویل‌گیرنده، هدف دسترسی و هر تغییر احتمالی ضروری است.\n"
            "برای حفظ یکپارچگی، از نسخه کاری استفاده می‌شود و اصل مدرک تا حد امکان دست‌نخورده می‌ماند.\n"
            "هش قبل و بعد از انتقال می‌تواند تغییر ناخواسته را آشکار کند.\n"
            "زمان سیستم باید با منبع زمانی معتبر مقایسه شود و منطقه زمانی ثبت گردد.\n"
            "مستندسازی ضعیف ممکن است اعتبار نتیجه فنی را زیر سؤال ببرد."
        ),
        "task": "تمرین: برای یک فایل آزمایشی، فرم ساده‌ای شامل نام مدرک، زمان، هش و تحویل‌گیرنده طراحی کن."
    },
    {
        "id": "forensics_02", "category": "جرم‌یابی دیجیتال", "title": "Metadata و Timeline",
        "body": (
            "Metadata داده‌ای درباره داده است؛ برای مثال زمان ایجاد، نوع فایل، ابعاد تصویر یا نرم‌افزار سازنده.\n"
            "فراداده به‌تنهایی حقیقت قطعی نیست و ممکن است هنگام کپی، ویرایش یا تبدیل تغییر کند.\n"
            "Timeline رویدادها را بر اساس زمان مرتب می‌کند تا ارتباط میان رخدادها بهتر دیده شود.\n"
            "در تحلیل زمانی باید تفاوت UTC و زمان محلی و تغییر ساعت تابستانی را در نظر گرفت.\n"
            "نتیجه‌گیری باید بین واقعیت مشاهده‌شده و فرضیه تحلیل‌گر تفاوت بگذارد.\n"
            "برای تمرین، از فایل‌های نمونه و ساختگی استفاده کن و اطلاعات خصوصی دیگران را بررسی نکن."
        ),
        "task": "تمرین: سه رویداد فرضی بساز و آن‌ها را با زمان UTC مرتب کن."
    },
    {
        "id": "network_01", "category": "امنیت شبکه", "title": "مدل OSI و TCP/IP",
        "body": (
            "مدل OSI شبکه را به هفت لایه مفهومی تقسیم می‌کند؛ از لایه فیزیکی تا کاربرد.\n"
            "مدل TCP/IP ساده‌تر است و معمولاً از لایه دسترسی شبکه، اینترنت، انتقال و کاربرد صحبت می‌کند.\n"
            "IP برای آدرس‌دهی و مسیریابی بسته‌ها به کار می‌رود؛ TCP ارتباط قابل‌اعتماد و مرتب فراهم می‌کند.\n"
            "UDP سربار کمتری دارد و تحویل یا ترتیب بسته‌ها را تضمین نمی‌کند.\n"
            "DNS نام دامنه را به رکوردهای قابل استفاده برای شبکه تبدیل می‌کند.\n"
            "شناخت لایه‌ها کمک می‌کند مشکل اتصال را مرحله‌به‌مرحله محدود کنی."
        ),
        "task": "تمرین: برای DNS، TCP و HTTP لایه تقریبی آن‌ها را در مدل TCP/IP مشخص کن."
    },
    {
        "id": "network_02", "category": "امنیت شبکه", "title": "HTTP و هدرهای امنیتی",
        "body": (
            "HTTP پروتکل درخواست و پاسخ وب است. HTTPS با TLS ارتباط را رمزگذاری و اصالت سرور را بررسی می‌کند.\n"
            "هدرها اطلاعاتی درباره درخواست، پاسخ، کش و سیاست‌های امنیتی منتقل می‌کنند.\n"
            "Content-Security-Policy می‌تواند منابع مجاز صفحه را محدود کند.\n"
            "Strict-Transport-Security مرورگر را به استفاده از HTTPS در بازه تعیین‌شده راهنمایی می‌کند.\n"
            "X-Content-Type-Options با مقدار nosniff از حدس‌زدن نوع محتوا جلوگیری می‌کند.\n"
            "نبود یک هدر به‌تنهایی اثبات آسیب‌پذیری نیست؛ باید با معماری برنامه سنجیده شود."
        ),
        "task": "تمرین: یک پاسخ HTTP ساختگی را بخوان و توضیح بده هر هدر چه کاربردی دارد."
    },
    {
        "id": "reverse_01", "category": "مهندسی معکوس", "title": "Static و Dynamic Analysis",
        "body": (
            "تحلیل ایستا یعنی بررسی فایل بدون اجرای آن؛ مانند خواندن رشته‌ها، ساختار فایل و وابستگی‌ها.\n"
            "تحلیل پویا رفتار برنامه را هنگام اجرا در محیط کنترل‌شده مشاهده می‌کند.\n"
            "هر دو روش محدودیت دارند: تحلیل ایستا ممکن است رفتار زمان اجرا را نبیند و تحلیل پویا ممکن است همه مسیرها را فعال نکند.\n"
            "فایل ناشناس را روی سیستم اصلی اجرا نکن؛ از نمونه‌های آموزشی و محیط ایزوله استفاده کن.\n"
            "ابزارهایی مانند Ghidra برای مطالعه برنامه‌های مجاز و آموزشی کاربرد دارند.\n"
            "هدف تحلیل دفاعی، فهم رفتار و ارزیابی ریسک است، نه دور زدن کنترل‌های نرم‌افزار دیگران."
        ),
        "task": "تمرین: تفاوت مشاهده رشته‌های فایل با مشاهده رفتار برنامه در زمان اجرا را بنویس."
    },
    {
        "id": "secure_01", "category": "برنامه‌نویسی امن", "title": "اعتبارسنجی ورودی",
        "body": (
            "ورودی کاربر را قابل اعتماد فرض نکن؛ حتی اگر از فرم یا بات دریافت شده باشد.\n"
            "نوع، طول، محدوده و قالب داده را در سمت سرور اعتبارسنجی کن.\n"
            "برای کوئری SQL از پارامتر استفاده کن و رشته ورودی را با چسباندن مستقیم وارد دستور نکن.\n"
            "برای خروجی HTML، داده را متناسب با context کدگذاری کن تا به‌عنوان markup اجرا نشود.\n"
            "اعتبارسنجی سمت کاربر برای تجربه بهتر است، اما جای اعتبارسنجی سمت سرور را نمی‌گیرد.\n"
            "پیام خطا نباید اطلاعات حساس یا جزئیات داخلی سامانه را افشا کند."
        ),
        "task": "تمرین: برای فیلد سن، نوع داده و بازه مجاز تعریف کن و ورودی نامعتبر را رد کن."
    },
    {
        "id": "secure_02", "category": "برنامه‌نویسی امن", "title": "مدیریت اسرار و توکن‌ها",
        "body": (
            "توکن ربات، کلید API و گذرواژه نباید در کد یا مخزن عمومی قرار بگیرند.\n"
            "از متغیر محیطی یا secret manager استفاده کن و دسترسی را به حداقل لازم محدود کن.\n"
            "اگر توکنی افشا شد، آن را فوراً باطل و جایگزین کن؛ حذف از آخرین commit به‌تنهایی کافی نیست.\n"
            "در لاگ‌ها مقدار توکن، گذرواژه یا داده شخصی را ثبت نکن.\n"
            "برای سرویس‌های مختلف از اسرار جداگانه استفاده کن.\n"
            "دسترسی ادمین را با شناسه عددی کنترل کن و هیچ‌وقت از نام کاربری به‌تنهایی برای مجوزدهی استفاده نکن."
        ),
        "task": "تمرین: فهرستی از سه secret پروژه خود تهیه کن و محل امن نگهداری هرکدام را مشخص کن؛ مقدار واقعی را ارسال نکن."
    },
]

QUIZZES = [
    {
        "id": "q_crypto_1", "question": "کدام گزینه برای تبدیل متن به قالب قابل انتقال است و محرمانگی ایجاد نمی‌کند؟",
        "options": ["AES", "Base64", "SHA-256", "RSA"], "answer": 1,
        "explain": "Base64 یک روش Encoding است، نه رمزنگاری."
    },
    {
        "id": "q_crypto_2", "question": "برای بررسی تغییر نکردن فایل، کدام مفهوم مناسب است؟",
        "options": ["Hash", "DNS", "NAT", "HTML"], "answer": 0,
        "explain": "هش اثرانگشت داده را برای مقایسه یکپارچگی فراهم می‌کند."
    },
    {
        "id": "q_net_1", "question": "کدام پروتکل نام دامنه را به اطلاعات آدرس‌دهی تبدیل می‌کند؟",
        "options": ["SSH", "DNS", "SMTP", "NTP"], "answer": 1,
        "explain": "DNS برای نام‌یابی دامنه استفاده می‌شود."
    },
    {
        "id": "q_forensics_1", "question": "هدف اصلی Chain of Custody چیست؟",
        "options": ["افزایش سرعت شبکه", "ثبت مسیر نگهداری مدرک", "رمزگذاری فایل", "فشرده‌سازی داده"], "answer": 1,
        "explain": "این فرایند تاریخچه تحویل، دسترسی و نگهداری مدرک را ثبت می‌کند."
    },
    {
        "id": "q_secure_1", "question": "توکن ربات بهتر است کجا نگهداری شود؟",
        "options": ["کد عمومی GitHub", "پیام گروه", "متغیر محیطی امن", "نام فایل"], "answer": 2,
        "explain": "توکن باید خارج از کد و با دسترسی محدود نگهداری شود."
    },
]

CATEGORIES = sorted({item["category"] for item in LESSONS})


# ---------------------------------------------------------------------------
# Safe educational utilities (offline only)
# ---------------------------------------------------------------------------

def caesar_encode(text: str, shift: int) -> str:
    """Educational Caesar cipher; preserves non-English characters."""
    shift %= 26
    out = []
    for ch in text:
        if "a" <= ch <= "z":
            out.append(chr((ord(ch) - 97 + shift) % 26 + 97))
        elif "A" <= ch <= "Z":
            out.append(chr((ord(ch) - 65 + shift) % 26 + 65))
        else:
            out.append(ch)
    return "".join(out)


def safe_base64_encode(value: str) -> str:
    raw = value.encode("utf-8")
    if len(raw) > MAX_INPUT:
        raise ValueError("متن بیش از حد طولانی است.")
    return base64.b64encode(raw).decode("ascii")


def safe_base64_decode(value: str) -> str:
    if len(value) > MAX_INPUT * 2:
        raise ValueError("ورودی بیش از حد طولانی است.")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
        return raw.decode("utf-8", errors="replace")
    except Exception as exc:
        raise ValueError("Base64 معتبر نیست.") from exc


def sha256_text(value: str) -> str:
    if len(value) > MAX_INPUT:
        raise ValueError("متن بیش از حد طولانی است.")
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def classify_encoding(value: str) -> str:
    """A simple educational hint, not a malware or secret detector."""
    if not value:
        return "ورودی خالی است."
    compact = value.strip()
    if re.fullmatch(r"[A-Fa-f0-9]{16,}", compact) and len(compact) % 2 == 0:
        return "این رشته می‌تواند نمایش Hex باشد؛ قطعی نیست."
    if re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", compact) and len(compact) % 4 == 0:
        return "این رشته از نظر ظاهری می‌تواند Base64 باشد؛ قطعی نیست."
    return "قالب مشخصی تشخیص داده نشد؛ ظاهر متن برای شناسایی قطعی کافی نیست."


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------

def main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 آموزش‌ها", callback_data="categories")],
        [InlineKeyboardButton("🧪 ابزارهای آموزشی آفلاین", callback_data="tools")],
        [InlineKeyboardButton("📝 آزمون", callback_data="quiz")],
        [InlineKeyboardButton("👤 پروفایل من", callback_data="profile")],
        [InlineKeyboardButton("🏆 رتبه‌بندی", callback_data="leaderboard")],
        [InlineKeyboardButton("ℹ️ راهنما", callback_data="help")],
    ])


def back_keyboard(target="home"):
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ بازگشت", callback_data=target)]])


def is_admin(user_id: int) -> bool:
    return bool(ADMIN_ID and user_id == ADMIN_ID)


def user_is_blocked(user_id: int) -> bool:
    row = DB.user(user_id)
    return bool(row and row["is_blocked"])


def escape(value) -> str:
    return html.escape(str(value or ""))


async def safe_answer(update: Update, text: str, **kwargs):
    if update.callback_query:
        await update.callback_query.answer(text, **kwargs)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
    DB.upsert_user(user)
    DB.log(user.id, "start", "command /start")
    if user_is_blocked(user.id):
        await update.effective_message.reply_text("دسترسی این حساب محدود شده است.")
        return
    name = escape(user.first_name)
    await update.effective_message.reply_text(
        f"سلام {name} 👋\n\n"
        f"به <b>{BOT_NAME}</b> خوش آمدی.\n"
        "اینجا امنیت سایبری را با درس، تمرین، آزمون و ابزارهای آموزشی آفلاین یاد می‌گیری.\n\n"
        "تمرین‌ها برای یادگیری و محیط‌های مجاز طراحی شده‌اند.",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "راهنمای دستورات:\n"
        "/start - شروع و منوی اصلی\n"
        "/profile - مشاهده پیشرفت\n"
        "/lessons - فهرست درس‌ها\n"
        "/quiz - شروع آزمون\n"
        "/tools - ابزارهای آموزشی\n"
        "/help - راهنما\n"
    )
    if update.effective_user and is_admin(update.effective_user.id):
        text += (
            "\nدستورات مدیر:\n"
            "/admin - پنل مدیریت\n"
            "/stats - آمار کلی\n"
            "/broadcast متن - ارسال پیام همگانی\n"
        )
    await update.effective_message.reply_text(text, reply_markup=main_keyboard())


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_profile(update, update.effective_user.id)


async def lessons_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_categories(update)


async def quiz_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_quiz(update, context)


async def tools_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_tools(update)


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not is_admin(update.effective_user.id):
        await update.effective_message.reply_text("این بخش مخصوص مدیر است.")
        return
    await update.effective_message.reply_text(
        "🛠 پنل مدیریت\nاز گزینه‌ها استفاده کن.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📊 آمار", callback_data="admin_stats")],
            [InlineKeyboardButton("🕒 فعالیت اخیر", callback_data="admin_activity")],
            [InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")],
        ]),
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not is_admin(update.effective_user.id):
        await update.effective_message.reply_text("اجازه دسترسی نداری.")
        return
    await send_stats(update)


async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not is_admin(update.effective_user.id):
        await update.effective_message.reply_text("اجازه دسترسی نداری.")
        return
    body = " ".join(context.args).strip()
    if not body:
        await update.effective_message.reply_text("نمونه: /broadcast اطلاعیه جدید")
        return
    if len(body) > 3000:
        await update.effective_message.reply_text("متن پیام بیش از حد طولانی است.")
        return
    ids = DB.all_user_ids()
    sent = 0
    failed = 0
    status = await update.effective_message.reply_text(
        f"ارسال پیام به {len(ids)} کاربر شروع شد..."
    )
    for uid in ids:
        try:
            await context.bot.send_message(chat_id=uid, text=body)
            sent += 1
        except Exception:
            failed += 1
        await asyncio_sleep_brief()
    DB.log(update.effective_user.id, "broadcast", f"sent={sent}, failed={failed}")
    await status.edit_text(f"پایان ارسال\nموفق: {sent}\nناموفق: {failed}")


async def asyncio_sleep_brief():
    # Avoid hammering Telegram's API during an admin broadcast.
    import asyncio
    await asyncio.sleep(0.05)


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------

async def show_categories(update: Update):
    rows = []
    for category in CATEGORIES:
        count = sum(1 for x in LESSONS if x["category"] == category)
        rows.append([InlineKeyboardButton(
            f"{category} ({count})", callback_data="cat:" + str(CATEGORIES.index(category))
        )])
    rows.append([InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")])
    text = "📚 <b>دسته‌بندی آموزش‌ها</b>\nیک موضوع را انتخاب کن:"
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows)
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows)
        )


async def show_category(update: Update, index: int):
    if index < 0 or index >= len(CATEGORIES):
        await safe_answer(update, "دسته‌بندی نامعتبر است.")
        return
    category = CATEGORIES[index]
    items = [x for x in LESSONS if x["category"] == category]
    rows = [[InlineKeyboardButton(
        f"📖 {item['title']}", callback_data="lesson:" + item["id"]
    )] for item in items]
    rows.append([InlineKeyboardButton("⬅️ دسته‌بندی‌ها", callback_data="categories")])
    await update.callback_query.edit_message_text(
        f"📚 <b>{escape(category)}</b>\nدرس موردنظر را انتخاب کن:",
        parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows),
    )


async def show_lesson(update: Update, lesson_id: str):
    item = next((x for x in LESSONS if x["id"] == lesson_id), None)
    if not item:
        await safe_answer(update, "درس پیدا نشد.")
        return
    text = (
        f"📖 <b>{escape(item['title'])}</b>\n"
        f"دسته: {escape(item['category'])}\n\n"
        f"{escape(item['body'])}\n\n"
        f"🧩 <b>تمرین:</b>\n{escape(item['task'])}\n\n"
        "پس از مطالعه، درس را تکمیل کن تا امتیاز بگیری."
    )
    await update.callback_query.edit_message_text(
        text, parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ تکمیل درس (+10)", callback_data="done:" + lesson_id)],
            [InlineKeyboardButton("⬅️ درس‌ها", callback_data="categories")],
        ]),
    )


async def show_tools(update: Update):
    text = (
        "🧪 <b>ابزارهای آموزشی آفلاین</b>\n\n"
        "1) Base64 Encode / Decode\n"
        "2) SHA-256 برای مقایسه یکپارچگی متن\n"
        "3) Caesar Cipher برای فهم رمزهای کلاسیک\n"
        "4) تشخیص احتمالی قالب Hex یا Base64\n\n"
        "برای استفاده، دکمه را بزن و متن آزمایشی را ارسال کن.\n"
        "این ابزارها روی متن ورودی کار می‌کنند و به هیچ میزبان یا سایتی متصل نمی‌شوند."
    )
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("Base64 Encode", callback_data="tool:b64e"),
             InlineKeyboardButton("Base64 Decode", callback_data="tool:b64d")],
            [InlineKeyboardButton("SHA-256", callback_data="tool:sha")],
            [InlineKeyboardButton("Caesar +3", callback_data="tool:caesar")],
            [InlineKeyboardButton("تشخیص قالب", callback_data="tool:classify")],
            [InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")],
        ]),
    )


async def show_profile(update: Update, user_id: int):
    row = DB.user(user_id)
    if not row:
        text = "پروفایل هنوز ساخته نشده؛ /start را بزن."
    else:
        points = row["points"]
        level = "تازه‌کار" if points < 50 else "کارآموز" if points < 150 else "تحلیل‌گر" if points < 350 else "متخصص"
        rate = 0 if row["quiz_attempts"] == 0 else round(
            row["quiz_correct"] * 100 / row["quiz_attempts"]
        )
        text = (
            "👤 <b>پروفایل من</b>\n\n"
            f"⭐ امتیاز: {points}\n"
            f"🎖 سطح: {level}\n"
            f"📚 درس‌های تکمیل‌شده: {row['completed_lessons']}\n"
            f"📝 آزمون‌ها: {row['quiz_attempts']}\n"
            f"✅ پاسخ درست: {row['quiz_correct']}\n"
            f"📈 درصد پاسخ صحیح: {rate}%"
        )
    markup = back_keyboard("home")
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )


async def show_leaderboard(update: Update):
    rows = DB.leaderboard()
    if not rows:
        text = "هنوز امتیازی ثبت نشده است."
    else:
        lines = ["🏆 <b>رتبه‌بندی کاربران</b>\n"]
        for i, row in enumerate(rows, 1):
            name = escape(row["first_name"] or row["username"] or "کاربر")
            lines.append(f"{i}. {name} — ⭐ {row['points']} | 📚 {row['completed_lessons']}")
        text = "\n".join(lines)
    await update.callback_query.edit_message_text(
        text, parse_mode=ParseMode.HTML, reply_markup=back_keyboard("home")
    )


async def send_stats(update: Update):
    s = DB.stats()
    text = (
        "📊 <b>آمار Cyber Guard</b>\n\n"
        f"👥 کاربران یکتا: {s['users']}\n"
        f"🆕 عضویت امروز: {s['joined_today']}\n"
        f"🟢 فعال در ۷ روز اخیر: {s['active_7d']}\n"
        f"▶️ دفعات اجرای /start: {s['starts']}\n"
        f"📝 تلاش‌های آزمون: {s['quiz_attempts']}\n\n"
        "توجه: فعال بودن یعنی ثبت تعامل در هفت روز اخیر؛ این عدد الزاماً تعداد کاربران هم‌زمان نیست."
    )
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=back_keyboard("admin")
        )
    else:
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


# ---------------------------------------------------------------------------
# Quiz engine
# ---------------------------------------------------------------------------

def pick_quiz(context: ContextTypes.DEFAULT_TYPE):
    index = context.user_data.get("quiz_index", 0)
    item = QUIZZES[index % len(QUIZZES)]
    context.user_data["quiz_index"] = index + 1
    return item


async def send_quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    item = pick_quiz(context)
    context.user_data["current_quiz"] = item["id"]
    context.user_data["current_quiz_answer"] = item["answer"]
    context.user_data["current_quiz_explain"] = item["explain"]
    rows = []
    for i, option in enumerate(item["options"]):
        rows.append([InlineKeyboardButton(
            f"{i+1}) {option}", callback_data=f"answer:{item['id']}:{i}"
        )])
    rows.append([InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")])
    text = f"📝 <b>آزمون</b>\n\n{escape(item['question'])}"
    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows)
        )
    else:
        await update.effective_message.reply_text(
            text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows)
        )


async def handle_answer(update: Update, context: ContextTypes.DEFAULT_TYPE, quiz_id: str, answer: int):
    current = context.user_data.get("current_quiz")
    if current != quiz_id:
        await safe_answer(update, "این سؤال منقضی شده؛ آزمون جدید بگیر.")
        return
    correct_answer = context.user_data.get("current_quiz_answer")
    correct = answer == correct_answer
    DB.save_quiz(update.effective_user.id, quiz_id, answer, correct)
    explanation = context.user_data.get("current_quiz_explain", "")
    result = "✅ پاسخ درست! ۵ امتیاز گرفتی." if correct else "❌ پاسخ درست نبود."
    await update.callback_query.edit_message_text(
        f"{result}\n\n💡 {escape(explanation)}",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("سؤال بعدی", callback_data="quiz")],
            [InlineKeyboardButton("پروفایل", callback_data="profile")],
            [InlineKeyboardButton("منوی اصلی", callback_data="home")],
        ]),
    )
    context.user_data.pop("current_quiz", None)


# ---------------------------------------------------------------------------
# Callback router
# ---------------------------------------------------------------------------

async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    if not user:
        return
    DB.upsert_user(user)
    if user_is_blocked(user.id):
        await query.answer("دسترسی محدود شده است.", show_alert=True)
        return
    data = query.data or ""
    await query.answer()

    if data == "home":
        await query.edit_message_text(
            f"🛡 <b>{BOT_NAME}</b>\nاز منوی زیر استفاده کن.",
            parse_mode=ParseMode.HTML, reply_markup=main_keyboard(),
        )
    elif data == "categories":
        await show_categories(update)
    elif data.startswith("cat:"):
        try:
            await show_category(update, int(data.split(":", 1)[1]))
        except ValueError:
            await query.edit_message_text("دسته‌بندی نامعتبر است.", reply_markup=back_keyboard())
    elif data.startswith("lesson:"):
        await show_lesson(update, data.split(":", 1)[1])
    elif data.startswith("done:"):
        lesson_id = data.split(":", 1)[1]
        if not any(x["id"] == lesson_id for x in LESSONS):
            await query.edit_message_text("درس پیدا نشد.")
            return
        added = DB.complete_lesson(user.id, lesson_id)
        msg = "درس تکمیل شد؛ ۱۰ امتیاز گرفتی. 🎉" if added else "این درس قبلاً تکمیل شده است."
        await query.edit_message_text(
            msg, reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("درس بعدی", callback_data="categories")],
                [InlineKeyboardButton("پروفایل", callback_data="profile")],
            ]),
        )
    elif data == "tools":
        await show_tools(update)
    elif data.startswith("tool:"):
        tool = data.split(":", 1)[1]
        names = {
            "b64e": "b64e", "b64d": "b64d", "sha": "sha",
            "caesar": "caesar", "classify": "classify",
        }
        if tool not in names:
            await query.edit_message_text("ابزار نامعتبر است.")
            return
        context.user_data["pending_tool"] = names[tool]
        await query.edit_message_text(
            "متن آزمایشی را در پیام بعدی بفرست.\n"
            "حداکثر طول ورودی ۳۵۰۰ نویسه است. اطلاعات محرمانه ارسال نکن.",
            reply_markup=back_keyboard("tools"),
        )
    elif data == "quiz":
        await send_quiz(update, context)
    elif data.startswith("answer:"):
        parts = data.split(":")
        if len(parts) != 3:
            return
        try:
            await handle_answer(update, context, parts[1], int(parts[2]))
        except ValueError:
            await query.edit_message_text("پاسخ نامعتبر است.")
    elif data == "profile":
        await show_profile(update, user.id)
    elif data == "leaderboard":
        await show_leaderboard(update)
    elif data == "help":
        await query.edit_message_text(
            "از /start برای منوی اصلی استفاده کن.\n"
            "تمرین‌های این بات آفلاین و آموزشی هستند.",
            reply_markup=back_keyboard("home"),
        )
    elif data == "admin":
        if not is_admin(user.id):
            await query.edit_message_text("اجازه دسترسی نداری.")
            return
        await query.edit_message_text(
            "🛠 پنل مدیریت",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📊 آمار", callback_data="admin_stats")],
                [InlineKeyboardButton("🕒 فعالیت اخیر", callback_data="admin_activity")],
                [InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")],
            ]),
        )
    elif data == "admin_stats":
        if is_admin(user.id):
            await send_stats(update)
        else:
            await query.edit_message_text("اجازه دسترسی نداری.")
    elif data == "admin_activity":
        if not is_admin(user.id):
            await query.edit_message_text("اجازه دسترسی نداری.")
            return
        rows = DB.recent_activity()
        lines = ["🕒 <b>فعالیت اخیر</b>"]
        for row in rows:
            lines.append(
                f"\n{escape(row['created_at'])} | {escape(row['user_id'])} | "
                f"{escape(row['event'])}"
            )
        await query.edit_message_text(
            "\n".join(lines), parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard("admin"),
        )
    else:
        await query.edit_message_text("گزینه ناشناخته است.", reply_markup=back_keyboard())


# ---------------------------------------------------------------------------
# Incoming text for offline tools
# ---------------------------------------------------------------------------

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
    DB.upsert_user(user)
    if user_is_blocked(user.id):
        return
    value = update.effective_message.text or ""
    if len(value) > MAX_INPUT:
        await update.effective_message.reply_text("متن خیلی طولانی است؛ کوتاه‌تر ارسال کن.")
        return
    tool = context.user_data.pop("pending_tool", None)
    if not tool:
        await update.effective_message.reply_text(
            "برای استفاده از امکانات، /start را بزن.",
            reply_markup=main_keyboard(),
        )
        return
    try:
        if tool == "b64e":
            result = safe_base64_encode(value)
            title = "Base64 Encode"
        elif tool == "b64d":
            result = safe_base64_decode(value)
            title = "Base64 Decode"
        elif tool == "sha":
            result = sha256_text(value)
            title = "SHA-256"
        elif tool == "caesar":
            result = caesar_encode(value, 3)
            title = "Caesar +3"
        elif tool == "classify":
            result = classify_encoding(value)
            title = "بررسی قالب"
        else:
            result = "ابزار ناشناخته است."
            title = "خطا"
        DB.log(user.id, "tool_used", tool)
        await update.effective_message.reply_text(
            f"🧪 {title}\n\n<code>{escape(result)}</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("ابزارهای دیگر", callback_data="tools")],
                [InlineKeyboardButton("منوی اصلی", callback_data="home")],
            ]),
        )
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc), reply_markup=back_keyboard("tools"))


# ---------------------------------------------------------------------------
# Health endpoint for hosting platforms
# ---------------------------------------------------------------------------

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/health", "/healthz"):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
            return
        payload = json.dumps({
            "status": "ok",
            "service": "cyber-guard-pro",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt, *args):
        log.info("health: " + fmt, *args)


def start_health_server():
    server = HTTPServer(("0.0.0.0", PORT), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    log.info("Health server listening on port %s", PORT)
    return server


# ---------------------------------------------------------------------------
# Error handling and lifecycle
# ---------------------------------------------------------------------------

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Unhandled bot error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "یک خطای داخلی رخ داد. کمی بعد دوباره تلاش کن."
            )
        except Exception:
            pass


async def post_init(application: Application):
    log.info("Bot initialized")


async def post_shutdown(application: Application):
    log.info("Bot shutdown")


def build_application() -> Application:
    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("profile", profile_command))
    app.add_handler(CommandHandler("lessons", lessons_command))
    app.add_handler(CommandHandler("quiz", quiz_command))
    app.add_handler(CommandHandler("tools", tools_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CallbackQueryHandler(callback_router))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_error_handler(error_handler)
    return app


def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add it in Render Environment; never put it in GitHub."
        )
    start_health_server()
    application = build_application()
    log.info("Starting %s", BOT_NAME)
    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
        close_loop=False,
    )


if __name__ == "__main__":
    main()
