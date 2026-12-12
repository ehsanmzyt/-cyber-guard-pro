
import os
import re
import html
import base64
import hashlib
import sqlite3
import asyncio
import logging
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# =========================================================
# CONFIGURATION
# =========================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
DB_PATH = os.getenv("DB_PATH", "cyber_guard.sqlite3")
PORT = int(os.getenv("PORT", "10000"))

BOT_NAME = "Cyber Guard Pro"
VERSION = "2.0.0"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("cyber-guard")

# =========================================================
# DATABASE
# =========================================================

@contextmanager
def database():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_database():
    with database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            joined_at TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            points INTEGER DEFAULT 0,
            lessons_completed INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS quiz_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            score INTEGER,
            total INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS lesson_progress (
            user_id INTEGER,
            lesson_id TEXT,
            completed_at TEXT NOT NULL,
            PRIMARY KEY (user_id, lesson_id)
        );
        """)


def now():
    return datetime.now(timezone.utc).isoformat()


def register_user(user):
    if not user:
        return

    with database() as db:
        db.execute("""
        INSERT INTO users (
            user_id, username, first_name,
            joined_at, last_seen, points
        )
        VALUES (?, ?, ?, ?, ?, 0)
        ON CONFLICT(user_id) DO UPDATE SET
            username=excluded.username,
            first_name=excluded.first_name,
            last_seen=excluded.last_seen
        """, (
            user.id,
            user.username or "",
            user.first_name or "",
            now(),
            now(),
        ))


def log_activity(user_id, action):
    with database() as db:
        db.execute(
            "INSERT INTO activity(user_id, action, created_at) VALUES (?, ?, ?)",
            (user_id, action, now()),
        )


def add_points(user_id, amount):
    with database() as db:
        db.execute(
            "UPDATE users SET points = points + ? WHERE user_id = ?",
            (amount, user_id),
        )


def complete_lesson(user_id, lesson_id):
    with database() as db:
        cursor = db.execute("""
        INSERT OR IGNORE INTO lesson_progress
        (user_id, lesson_id, completed_at)
        VALUES (?, ?, ?)
        """, (user_id, lesson_id, now()))

        if cursor.rowcount:
            db.execute("""
            UPDATE users
            SET lessons_completed = lessons_completed + 1,
                points = points + 10
            WHERE user_id = ?
            """, (user_id,))
            return True

    return False


def get_profile(user_id):
    with database() as db:
        return db.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()


def get_user_count():
    with database() as db:
        return db.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get_leaderboard():
    with database() as db:
        return db.execute("""
        SELECT first_name, username, points, lessons_completed
        FROM users
        ORDER BY points DESC
        LIMIT 10
        """).fetchall()


def get_all_user_ids():
    with database() as db:
        return [
            row["user_id"]
            for row in db.execute("SELECT user_id FROM users").fetchall()
        ]


def save_quiz_result(user_id, score, total):
    with database() as db:
        db.execute("""
        INSERT INTO quiz_results(user_id, score, total, created_at)
        VALUES (?, ?, ?, ?)
        """, (user_id, score, total, now()))


# =========================================================
# LESSON CONTENT
# =========================================================

LESSONS = {
    "network": {
        "title": "مبانی شبکه",
        "category": "شبکه",
        "content": """
<b>درس: مبانی شبکه</b>

شبکه مجموعه‌ای از دستگاه‌هاست که برای تبادل اطلاعات به هم متصل هستند.

<b>مفاهیم اصلی:</b>

1. IP Address:
آدرس منطقی دستگاه در شبکه.

2. MAC Address:
شناسه سخت‌افزاری رابط شبکه.

3. DNS:
تبدیل نام دامنه به آدرس IP.

4. Router:
هدایت بسته‌ها بین شبکه‌ها.

5. Port:
شماره‌ای برای شناسایی سرویس‌های شبکه.

<b>تمرین:</b>
تفاوت IP و MAC را با زبان خودت توضیح بده.
"""
    },

    "http": {
        "title": "HTTP و HTTPS",
        "category": "وب",
        "content": """
<b>درس: HTTP و HTTPS</b>

HTTP پروتکل ارتباطی بین مرورگر و سرور وب است.

HTTPS نسخه امن HTTP است که از TLS برای محافظت از ارتباط استفاده می‌کند.

<b>کدهای وضعیت مهم:</b>

200: درخواست موفق
301: انتقال دائمی
400: درخواست نامعتبر
401: احراز هویت لازم است
403: دسترسی مجاز نیست
404: صفحه پیدا نشد
500: خطای داخلی سرور

<b>تمرین:</b>
تفاوت 401 و 403 را توضیح بده.
"""
    },

    "crypto": {
        "title": "مبانی رمزنگاری",
        "category": "رمزنگاری",
        "content": """
<b>درس: رمزنگاری</b>

رمزنگاری به محافظت از اطلاعات در برابر دسترسی غیرمجاز کمک می‌کند.

<b>مفاهیم:</b>

Hash:
تبدیل داده به یک خروجی با طول مشخص.

Encryption:
رمزگذاری اطلاعات با امکان بازگردانی توسط کلید مناسب.

Symmetric:
استفاده از یک کلید مشترک.

Asymmetric:
استفاده از کلید عمومی و خصوصی.

SHA-256 یک تابع هش رمزنگاری است.

نکته:
هش با رمزگذاری تفاوت دارد و معمولاً برگشت‌پذیر نیست.
"""
    },

    "linux": {
        "title": "مبانی لینوکس",
        "category": "سیستم‌عامل",
        "content": """
<b>درس: لینوکس</b>

لینوکس یک خانواده از سیستم‌عامل‌های مبتنی بر هسته Linux است.

<b>دستورهای پایه:</b>

pwd: نمایش مسیر فعلی
ls: نمایش فایل‌ها
cd: تغییر پوشه
mkdir: ساخت پوشه
cat: نمایش محتوای فایل
whoami: نمایش کاربر فعلی

<b>تمرین:</b>
تفاوت مسیر مطلق و نسبی را توضیح بده.
"""
    },

    "python": {
        "title": "پایتون برای امنیت",
        "category": "برنامه‌نویسی",
        "content": """
<b>درس: پایتون در امنیت</b>

پایتون برای خودکارسازی کارهای دفاعی و تحلیل داده کاربرد دارد.

کاربردهای امن:

- تحلیل فایل‌های گزارش
- محاسبه هش فایل
- بررسی ساختار داده‌ها
- پردازش JSON
- تحلیل رخدادهای امنیتی

<b>تمرین:</b>
برنامه‌ای بنویس که متن را دریافت و SHA-256 آن را محاسبه کند.
"""
    },

    "websecurity": {
        "title": "امنیت وب",
        "category": "امنیت وب",
        "content": """
<b>درس: امنیت وب</b>

امنیت وب یعنی محافظت از برنامه‌ها و داده‌های وب در برابر آسیب‌پذیری‌ها.

<b>موضوعات مهم:</b>

- اعتبارسنجی ورودی
- مدیریت نشست
- کنترل دسترسی
- مدیریت امن رمز عبور
- محافظت در برابر XSS
- استفاده صحیح از Queryها
- تنظیمات امنیتی Cookie

<b>تمرین:</b>
چرا اعتبارسنجی ورودی باید در سمت سرور هم انجام شود؟
"""
    },

    "forensics": {
        "title": "جرم‌شناسی دیجیتال",
        "category": "تحلیل دیجیتال",
        "content": """
<b>درس: جرم‌شناسی دیجیتال</b>

Digital Forensics به جمع‌آوری و تحلیل شواهد دیجیتال کمک می‌کند.

<b>مراحل اصلی:</b>

1. شناسایی شواهد
2. حفظ یکپارچگی
3. تهیه نسخه قابل بررسی
4. تحلیل
5. مستندسازی

هش می‌تواند برای بررسی تغییر نکردن فایل استفاده شود.

<b>تمرین:</b>
چرا باید قبل از تحلیل، از شواهد نسخه محافظت‌شده تهیه کرد؟
"""
    },

    "authentication": {
        "title": "احراز هویت",
        "category": "امنیت حساب",
        "content": """
<b>درس: احراز هویت</b>

Authentication یعنی بررسی اینکه کاربر واقعاً چه کسی است.

روش‌ها:

- رمز عبور
- کلید امنیتی
- کد یک‌بارمصرف
- احراز هویت چندمرحله‌ای

Authorization با Authentication متفاوت است.

Authentication هویت را بررسی می‌کند.
Authorization سطح دسترسی را مشخص می‌کند.

<b>تمرین:</b>
یک مثال برای تفاوت این دو مفهوم بنویس.
"""
    },

    "logs": {
        "title": "تحلیل لاگ",
        "category": "دفاع سایبری",
        "content": """
<b>درس: تحلیل لاگ</b>

Log فایل یا رکوردی از رویدادهای سیستم است.

موارد مهم:

- زمان رخداد
- نام کاربر
- آدرس مبدأ
- نوع رویداد
- نتیجه عملیات

تحلیل لاگ می‌تواند در شناسایی فعالیت غیرعادی کمک کند.

<b>تمرین:</b>
چرا هماهنگ بودن ساعت سیستم‌ها در تحلیل رخداد اهمیت دارد؟
"""
    },

    "securecoding": {
        "title": "برنامه‌نویسی امن",
        "category": "توسعه امن",
        "content": """
<b>درس: برنامه‌نویسی امن</b>

Secure Coding یعنی نوشتن کدی که خطاهای امنیتی رایج را کاهش دهد.

اصول مهم:

- اعتبارسنجی ورودی
- محدود کردن سطح دسترسی
- عدم ذخیره رمز عبور به‌صورت خام
- مدیریت خطا بدون افشای اطلاعات
- استفاده از کتابخانه‌های معتبر
- به‌روزرسانی وابستگی‌ها

<b>تمرین:</b>
چرا ذخیره رمز عبور به‌صورت متن ساده خطرناک است؟
"""
    },
}


# =========================================================
# QUIZ
# =========================================================

QUIZ = [
    {
        "question": "DNS چه کاری انجام می‌دهد؟",
        "options": [
            "تبدیل نام دامنه به IP",
            "رمزگذاری فایل",
            "مدیریت حافظه",
            "ساخت حساب کاربری",
        ],
        "answer": 0,
        "explanation": "DNS نام دامنه را به آدرس IP تبدیل می‌کند.",
    },
    {
        "question": "کدام مورد تابع هش است؟",
        "options": [
            "HTTP",
            "SHA-256",
            "FTP",
            "DNS",
        ],
        "answer": 1,
        "explanation": "SHA-256 یک تابع هش رمزنگاری است.",
    },
    {
        "question": "HTTPS از چه چیزی برای محافظت ارتباط استفاده می‌کند؟",
        "options": [
            "TLS",
            "DNS",
            "HTML",
            "SQLite",
        ],
        "answer": 0,
        "explanation": "HTTPS از TLS برای محافظت از ارتباط استفاده می‌کند.",
    },
    {
        "question": "Authentication یعنی چه؟",
        "options": [
            "احراز هویت",
            "مدیریت فایل",
            "رمزگذاری دیسک",
            "تحلیل شبکه",
        ],
        "answer": 0,
        "explanation": "Authentication هویت کاربر را بررسی می‌کند.",
    },
    {
        "question": "کدام مورد برای ذخیره رمز عبور مناسب‌تر است؟",
        "options": [
            "متن ساده",
            "فایل عمومی",
            "هش مخصوص رمز عبور با Salt",
            "نام کاربری",
        ],
        "answer": 2,
        "explanation": "برای رمز عبور باید از الگوریتم‌های مخصوص مانند Argon2 یا bcrypt استفاده شود.",
    },
]


# =========================================================
# KEYBOARDS
# =========================================================

def main_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📚 آموزش‌ها", callback_data="menu:lessons"),
            InlineKeyboardButton("🧠 آزمون", callback_data="menu:quiz"),
        ],
        [
            InlineKeyboardButton("🛠 ابزارها", callback_data="menu:tools"),
            InlineKeyboardButton("👤 پروفایل", callback_data="menu:profile"),
        ],
        [
            InlineKeyboardButton("🏆 رتبه‌بندی", callback_data="menu:rank"),
            InlineKeyboardButton("ℹ️ درباره ربات", callback_data="menu:about"),
        ],
        [
            InlineKeyboardButton("🛡 قوانین و ایمنی", callback_data="menu:safety"),
        ],
    ])


def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="menu:home")]
    ])


def lesson_keyboard():
    rows = []

    for lesson_id, lesson in LESSONS.items():
        rows.append([
            InlineKeyboardButton(
                lesson["title"],
                callback_data=f"lesson:{lesson_id}",
            )
        ])

    rows.append([
        InlineKeyboardButton("🔙 بازگشت", callback_data="menu:home")
    ])

    return InlineKeyboardMarkup(rows)


# =========================================================
# HELPERS
# =========================================================

async def safe_reply(update, text, **kwargs):
    message = update.effective_message
    if message:
        await message.reply_text(text, **kwargs)


async def safe_edit(query, text, **kwargs):
    try:
        await query.edit_message_text(text, **kwargs)
    except Exception:
        await query.message.reply_text(text, **kwargs)


def is_admin(user_id):
    return ADMIN_ID != 0 and user_id == ADMIN_ID


# =========================================================
# START AND COMMANDS
# =========================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)
    log_activity(user.id, "start")

    text = (
        "🛡 <b>به Cyber Guard Pro خوش آمدی!</b>\n\n"
        "مرکز آموزش و تمرین امنیت سایبری.\n\n"
        "📚 آموزش\n"
        "🧠 آزمون\n"
        "🛠 ابزارهای آفلاین\n"
        "🏆 امتیاز و رتبه‌بندی\n\n"
        "از منوی زیر استفاده کن:"
    )

    await safe_reply(
        update,
        text,
        parse_mode="HTML",
        reply_markup=main_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "<b>راهنمای دستورات</b>\n\n"
        "/start - شروع ربات\n"
        "/help - راهنما\n"
        "/profile - پروفایل\n"
        "/lessons - فهرست آموزش‌ها\n"
        "/quiz - شروع آزمون\n"
        "/hash متن - محاسبه SHA-256\n"
        "/b64e متن - تبدیل Base64\n"
        "/b64d متن - بازکردن Base64\n"
        "/admin - پنل مدیر\n"
    )

    await safe_reply(update, text, parse_mode="HTML")


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)

    profile = get_profile(user.id)

    text = (
        "<b>👤 پروفایل کاربری</b>\n\n"
        f"نام: {html.escape(user.first_name or 'نامشخص')}\n"
        f"شناسه: <code>{user.id}</code>\n"
        f"امتیاز: {profile['points']}\n"
        f"درس‌های تکمیل‌شده: {profile['lessons_completed']}\n"
    )

    await safe_reply(
        update,
        text,
        parse_mode="HTML",
        reply_markup=back_keyboard(),
    )


async def lessons_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await safe_reply(
        update,
        "📚 <b>فهرست آموزش‌ها</b>\nیک درس را انتخاب کن:",
        parse_mode="HTML",
        reply_markup=lesson_keyboard(),
    )


async def quiz_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_quiz(update, context)


# =========================================================
# OFFLINE TOOLS
# =========================================================

async def hash_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await safe_reply(update, "استفاده:\n/hash متن")
        return

    value = " ".join(context.args)
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()

    await safe_reply(
        update,
        f"🔐 <b>SHA-256</b>\n\n<code>{digest}</code>",
        parse_mode="HTML",
    )


async def base64_encode_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not context.args:
        await safe_reply(update, "استفاده:\n/b64e متن")
        return

    value = " ".join(context.args)
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")

    await safe_reply(
        update,
        f"📦 <b>Base64</b>\n\n<code>{encoded}</code>",
        parse_mode="HTML",
    )


async def base64_decode_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not context.args:
        await safe_reply(update, "استفاده:\n/b64d متن")
        return

    value = " ".join(context.args)

    try:
        decoded = base64.b64decode(
            value,
            validate=True,
        ).decode("utf-8")

        await safe_reply(
            update,
            "📦 <b>نتیجه:</b>\n\n" + html.escape(decoded),
            parse_mode="HTML",
        )
    except Exception:
        await safe_reply(update, "❌ ورودی Base64 معتبر نیست.")


# =========================================================
# QUIZ ENGINE
# =========================================================

async def start_quiz(update, context):
    user_id = update.effective_user.id
    register_user(update.effective_user)

    context.user_data["quiz_index"] = 0
    context.user_data["quiz_score"] = 0

    await send_quiz_question(update, context)


async def send_quiz_question(update, context):
    index = context.user_data.get("quiz_index", 0)

    if index >= len(QUIZ):
        score = context.user_data.get("quiz_score", 0)
        user_id = update.effective_user.id

        save_quiz_result(user_id, score, len(QUIZ))
        add_points(user_id, score * 5)

        text = (
            "🏁 <b>آزمون تمام شد!</b>\n\n"
            f"امتیاز: {score} از {len(QUIZ)}\n"
            f"امتیاز دریافتی: {score * 5}\n\n"
            "برای آزمون دوباره /quiz را بزن."
        )

        if update.callback_query:
            await safe_edit(
                update.callback_query,
                text,
                parse_mode="HTML",
                reply_markup=back_keyboard(),
            )
        else:
            await safe_reply(
                update,
                text,
                parse_mode="HTML",
                reply_markup=back_keyboard(),
            )

        return

    question = QUIZ[index]

    buttons = []

    for i, option in enumerate(question["options"]):
        buttons.append([
            InlineKeyboardButton(
                option,
                callback_data=f"quiz:{i}",
            )
        ])

    keyboard = InlineKeyboardMarkup(buttons)

    text = (
        f"🧠 <b>سؤال {index + 1} از {len(QUIZ)}</b>\n\n"
        f"{question['question']}"
    )

    if update.callback_query:
        await safe_edit(
            update.callback_query,
            text,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
    else:
        await safe_reply(
            update,
            text,
            parse_mode="HTML",
            reply_markup=keyboard,
        )


async def answer_quiz(update, context):
    query = update.callback_query
    await query.answer()

    if "quiz_index" not in context.user_data:
        await safe_edit(
            query,
            "آزمون فعال نیست. دوباره /quiz را بزن.",
        )
        return

    index = context.user_data["quiz_index"]

    if index >= len(QUIZ):
        return

    try:
        selected = int(query.data.split(":")[1])
    except (ValueError, IndexError):
        return

    question = QUIZ[index]

    if selected == question["answer"]:
        context.user_data["quiz_score"] += 1
        result = "✅ پاسخ درست بود!"
    else:
        result = (
            "❌ پاسخ درست نبود.\n"
            f"پاسخ صحیح: {question['options'][question['answer']]}"
        )

    result += "\n\n" + question["explanation"]

    context.user_data["quiz_index"] += 1

    await safe_edit(query, result)

    await asyncio.sleep(1.5)
    await send_quiz_question(update, context)


# =========================================================
# ADMIN PANEL
# =========================================================

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    if not is_admin(user_id):
        await safe_reply(update, "⛔ دسترسی مدیر لازم است.")
        return

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 آمار", callback_data="admin:stats"),
        ],
        [
            InlineKeyboardButton("👥 تعداد کاربران", callback_data="admin:users"),
        ],
        [
            InlineKeyboardButton("📢 راهنمای اطلاعیه", callback_data="admin:broadcast"),
        ],
        [
            InlineKeyboardButton("🔙 منوی اصلی", callback_data="menu:home"),
        ],
    ])

    await safe_reply(
        update,
        "⚙️ <b>پنل مدیریت Cyber Guard Pro</b>",
        parse_mode="HTML",
        reply_markup=keyboard,
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await safe_reply(update, "⛔ دسترسی غیرمجاز.")
        return

    users = get_user_count()

    with database() as db:
        lessons = db.execute(
            "SELECT COUNT(*) FROM lesson_progress"
        ).fetchone()[0]

        quizzes = db.execute(
            "SELECT COUNT(*) FROM quiz_results"
        ).fetchone()[0]

        activities = db.execute(
            "SELECT COUNT(*) FROM activity"
        ).fetchone()[0]

    text = (
        "📊 <b>آمار ربات</b>\n\n"
        f"👥 کاربران: {users}\n"
        f"📚 درس‌های تکمیل‌شده: {lessons}\n"
        f"🧠 آزمون‌های ثبت‌شده: {quizzes}\n"
        f"📌 رویدادها: {activities}"
    )

    await safe_reply(update, text, parse_mode="HTML")


async def broadcast_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not is_admin(update.effective_user.id):
        await safe_reply(update, "⛔ دسترسی غیرمجاز.")
        return

    if not context.args:
        await safe_reply(
            update,
            "استفاده:\n/broadcast متن اطلاعیه",
        )
        return

    message = " ".join(context.args)
    user_ids = get_all_user_ids()

    sent = 0
    failed = 0

    status = await update.effective_message.reply_text(
        "⏳ ارسال اطلاعیه شروع شد..."
    )

    for user_id in user_ids:
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=message,
            )
            sent += 1
            await asyncio.sleep(0.08)
        except Exception as error:
            logger.warning(
                "Broadcast failed for %s: %s",
                user_id,
                error,
            )
            failed += 1

    await status.edit_text(
        f"📢 ارسال تمام شد.\nموفق: {sent}\nناموفق: {failed}"
    )


# =========================================================
# CALLBACK ROUTER
# =========================================================

async def callback_router(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    data = query.data or ""

    if data.startswith("quiz:"):
        await answer_quiz(update, context)
        return

    await query.answer()

    if data == "menu:home":
        await safe_edit(
            query,
            "🛡 <b>Cyber Guard Pro</b>\n\nاز منوی زیر استفاده کن:",
            parse_mode="HTML",
            reply_markup=main_keyboard(),
        )

    elif data == "menu:lessons":
        await safe_edit(
            query,
            "📚 <b>آموزش‌ها</b>\nیک درس انتخاب کن:",
            parse_mode="HTML",
            reply_markup=lesson_keyboard(),
        )

    elif data == "menu:quiz":
        await start_quiz(update, context)

    elif data == "menu:tools":
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🔐 SHA-256",
                    callback_data="tool:hash",
                )
            ],
            [
                InlineKeyboardButton(
                    "📦 Base64 Encode",
                    callback_data="tool:encode",
                )
            ],
            [
                InlineKeyboardButton(
                    "📦 Base64 Decode",
                    callback_data="tool:decode",
                )
            ],
            [
                InlineKeyboardButton(
                    "🔙 بازگشت",
                    callback_data="menu:home",
                )
            ],
        ])

        await safe_edit(
            query,
            "🛠 <b>ابزارهای آفلاین</b>\n\n"
            "این ابزارها فقط روی متنی که خودت ارسال می‌کنی کار می‌کنند.\n\n"
            "/hash متن\n"
            "/b64e متن\n"
            "/b64d متن",
            parse_mode="HTML",
            reply_markup=keyboard,
        )

    elif data == "menu:profile":
        profile = get_profile(update.effective_user.id)

        if not profile:
            register_user(update.effective_user)
            profile = get_profile(update.effective_user.id)

        text = (
            "👤 <b>پروفایل</b>\n\n"
            f"نام: {html.escape(update.effective_user.first_name or '')}\n"
            f"شناسه: <code>{update.effective_user.id}</code>\n"
            f"امتیاز: {profile['points']}\n"
            f"درس‌های تکمیل‌شده: {profile['lessons_completed']}"
        )

        await safe_edit(
            query,
            text,
            parse_mode="HTML",
            reply_markup=back_keyboard(),
        )

    elif data == "menu:rank":
        users = get_leaderboard()

        lines = ["🏆 <b>رتبه‌بندی کاربران</b>\n"]

        if not users:
            lines.append("هنوز کاربری ثبت نشده است.")
        else:
            for index, user in enumerate(users, start=1):
                name = html.escape(
                    user["first_name"] or user["username"] or "کاربر"
                )
                lines.append(
                    f"{index}. {name} — {user['points']} امتیاز"
                )

        await safe_edit(
            query,
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=back_keyboard(),
        )

    elif data == "menu:about":
        await safe_edit(
            query,
            f"<b>{BOT_NAME}</b>\nنسخه {VERSION}\n\n"
            "سامانه آموزشی امنیت سایبری و تمرین دفاعی.",
            parse_mode="HTML",
            reply_markup=back_keyboard(),
        )

    elif data == "menu:safety":
        await safe_edit(
            query,
            "🛡 <b>قوانین استفاده</b>\n\n"
            "این ربات برای آموزش و دفاع سایبری است.\n"
            "تمرین‌ها باید در محیط محلی یا آزمایشگاهی انجام شوند.\n"
            "بدون اجازه روشن و مشخص، سیستم‌ها و حساب‌های دیگران را آزمایش نکن.\n"
            "این ربات قابلیت حمله به اهداف واقعی یا دسترسی غیرمجاز ندارد.",
            parse_mode="HTML",
            reply_markup=back_keyboard(),
        )

    elif data.startswith("lesson:"):
        lesson_id = data.split(":", 1)[1]
        lesson = LESSONS.get(lesson_id)

        if not lesson:
            await safe_edit(query, "این درس پیدا نشد.")
            return

        user_id = update.effective_user.id
        completed = complete_lesson(user_id, lesson_id)

        suffix = (
            "\n\n🎉 ۱۰ امتیاز دریافت کردی!"
            if completed
            else "\n\nاین درس قبلاً تکمیل شده است."
        )

        await safe_edit(
            query,
            lesson["content"] + suffix,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "📚 فهرست درس‌ها",
                        callback_data="menu:lessons",
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🏠 منوی اصلی",
                        callback_data="menu:home",
                    )
                ],
            ]),
        )

    elif data.startswith("tool:"):
        tool = data.split(":", 1)[1]

        commands = {
            "hash": "/hash متن",
            "encode": "/b64e متن",
            "decode": "/b64d متن",
        }

        await safe_edit(
            query,
            "برای استفاده از ابزار، این دستور را در چت ارسال کن:\n\n"
            f"<code>{commands.get(tool, '/help')}</code>",
            parse_mode="HTML",
            reply_markup=back_keyboard(),
        )

    elif data.startswith("admin:"):
        if not is_admin(update.effective_user.id):
            await safe_edit(query, "⛔ دسترسی مدیر لازم است.")
            return

        if data == "admin:stats":
            users = get_user_count()
            await safe_edit(
                query,
                f"📊 تعداد کاربران ثبت‌شده: {users}",
                reply_markup=back_keyboard(),
            )

        elif data == "admin:users":
            await safe_edit(
                query,
                f"👥 تعداد کاربران: {get_user_count()}",
                reply_markup=back_keyboard(),
            )

        elif data == "admin:broadcast":
            await safe_edit(
                query,
                "برای ارسال اطلاعیه از دستور زیر استفاده کن:\n\n"
                "/broadcast متن اطلاعیه",
                reply_markup=back_keyboard(),
            )


# =========================================================
# UNKNOWN MESSAGE
# =========================================================

async def unknown_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if update.effective_user:
        register_user(update.effective_user)

    await safe_reply(
        update,
        "دستور را متوجه نشدم.\nبرای مشاهده راهنما /help را بزن.",
    )


# =========================================================
# HEALTH SERVER
# =========================================================

class HealthHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        if self.path not in ("/", "/health"):
            self.send_response(404)
            self.end_headers()
            return

        body = b"Cyber Guard Pro is running"

        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        if self.path not in ("/", "/health"):
            self.send_response(404)
            self.end_headers()
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "27")
        self.end_headers()

    def log_message(self, format, *args):
        logger.info("health: " + format, *args)


def start_health_server():
    server = HTTPServer(("0.0.0.0", PORT), HealthHandler)

    thread = threading.Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()
    logger.info("Health server listening on port %s", PORT)

    return server


# =========================================================
# APPLICATION
# =========================================================

async def run_bot():
    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("profile", profile_command))
    application.add_handler(CommandHandler("lessons", lessons_command))
    application.add_handler(CommandHandler("quiz", quiz_command))

    application.add_handler(CommandHandler("hash", hash_command))
    application.add_handler(CommandHandler("b64e", base64_encode_command))
    application.add_handler(CommandHandler("b64d", base64_decode_command))

    application.add_handler(CommandHandler("admin", admin_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("broadcast", broadcast_command))

    application.add_handler(CallbackQueryHandler(callback_router))

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            unknown_message,
        )
    )

    await application.initialize()
    await application.start()

    if application.updater is None:
        raise RuntimeError("Telegram updater is unavailable")

    # Polling is used; remove any old webhook configuration.
    await application.bot.delete_webhook(drop_pending_updates=True)

    await application.updater.start_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )

    logger.info("%s started successfully", BOT_NAME)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    try:
        import signal

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except (NotImplementedError, RuntimeError):
                pass
    except Exception:
        pass

    try:
        await stop_event.wait()
    finally:
        logger.info("Stopping bot...")

        if application.updater.running:
            await application.updater.stop()

        await application.stop()
        await application.shutdown()


# =========================================================
# MAIN
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Set it in Render Environment."
        )

    init_database()
    start_health_server()

    logger.info("Starting %s v%s", BOT_NAME, VERSION)

    asyncio.run(run_bot())


if __name__ == "__main__":
    main()
