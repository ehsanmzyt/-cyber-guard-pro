

import os
import re
import json
import io
import socket
import ssl
import ipaddress
import asyncio
import requests

from urllib.parse import urlparse, urljoin
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = 7401772501

DB_FILE = "cyber_users.json"
MAX_REDIRECTS = 8
TIMEOUT = 10

# ---------------- DATABASE ----------------

def load_db():
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

db = load_db()

def save_db():
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

def get_user(uid):
    key = str(uid)
    if key not in db:
        db[key] = {
            "points": 0,
            "lessons": [],
            "quizzes": 0,
            "correct": 0
        }
        save_db()
    return db[key]

def add_points(uid, amount):
    user = get_user(uid)
    user["points"] += amount
    save_db()

def level(points):
    levels = [
        (0, "تازه‌کار 🐣"),
        (50, "کارآموز 🔰"),
        (150, "متخصص 🛡️"),
        (350, "هکر اخلاقی 💻"),
        (700, "استاد سایبری 👑")
    ]
    result = levels[0][1]
    for score, name in levels:
        if points >= score:
            result = name
    return result

# ---------------- MENU ----------------

def button(text, data):
    return InlineKeyboardButton(text, callback_data=data)

def back():
    return InlineKeyboardMarkup([
        [button("⬅️ بازگشت به منوی اصلی", "home")]
    ])

def main_menu():
    keyboard = [
        [button("🔍 اسکن هوشمند لینک", "scan")],
        [button("🌐 ابزارهای شبکه", "tools")],
        [button("🐣 آکادمی مبتدی", "beginner")],
        [button("💀 آکادمی حرفه‌ای", "advanced")],
        [button("📝 آزمون و چالش", "quiz")],
        [button("🏆 پروفایل و امتیاز من", "profile")],
        [button("👤 درباره CYBER GUARD", "about")]
    ]
    return InlineKeyboardMarkup(keyboard)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    get_user(uid)
    context.user_data.clear()

    await update.message.reply_text(
        "╔════════════════════╗\n"
        "       ⚡ CYBER GUARD ⚡\n"
        "╚════════════════════╝\n\n"
        "💜 به مرکز فرماندهی امنیت سایبری خوش آمدی!\n\n"
        "🎓 آموزش از صفر تا پیشرفته\n"
        "🔍 تحلیل و بررسی لینک‌ها\n"
        "🌐 ابزارهای شبکه\n"
        "🏆 کسب امتیاز و ارتقای سطح\n\n"
        "یکی از بخش‌ها را انتخاب کن:",
        reply_markup=main_menu()
    )

# ---------------- COURSES ----------------

COURSES = {
    "beginner": {
        "linux": {
            "title": "🐧 مبانی لینوکس",
            "lessons": [
                ("آشنایی با لینوکس",
                 "لینوکس یک سیستم‌عامل متن‌باز است.\n"
                 "توزیع‌های معروف آن شامل Ubuntu، Debian و Kali Linux هستند.\n\n"
                 "تمرین: نام دو توزیع لینوکس را بنویس."),

                ("دستور pwd",
                 "دستور pwd مسیر پوشه فعلی را نمایش می‌دهد.\n\n"
                 "مثال:\n"
                 "pwd\n\n"
                 "تمرین: این دستور را در ترمینال اجرا کن."),

                ("دستور ls",
                 "برای مشاهده فایل‌ها و پوشه‌ها استفاده می‌شود.\n\n"
                 "مثال‌ها:\n"
                 "ls\n"
                 "ls -la\n"
                 "ls -lh\n\n"
                 "تمرین: فایل‌های مخفی را پیدا کن."),

                ("دستور cd",
                 "برای تغییر مسیر پوشه استفاده می‌شود.\n\n"
                 "مثال:\n"
                 "cd Downloads\n"
                 "cd ..\n"
                 "cd ~"),

                ("ساخت پوشه و فایل",
                 "ساخت پوشه:\nmkdir test\n\n"
                 "ساخت فایل:\ntouch file.txt\n\n"
                 "نمایش محتوا:\ncat file.txt"),

                ("کپی و انتقال",
                 "کپی:\ncp a.txt b.txt\n\n"
                 "انتقال یا تغییر نام:\nmv old.txt new.txt"),

                ("جست‌وجوی فایل",
                 "دستور find برای پیدا کردن فایل‌ها است.\n\n"
                 "مثال:\nfind . -name 'test.txt'\n\n"
                 "دستور grep برای جست‌وجوی متن است:\ngrep 'hello' file.txt"),

                ("مجوزهای فایل",
                 "دستور chmod مجوزهای دسترسی را تغییر می‌دهد.\n\n"
                 "مثال:\nchmod 755 script.sh\n\n"
                 "مجوزهای 755 شامل دسترسی کامل مالک و خواندن و اجرا برای دیگران است.")
            ]
        },
        "network": {
            "title": "🌐 مبانی شبکه",
            "lessons": [
                ("IP چیست؟",
                 "IP آدرس شناسایی یک دستگاه در شبکه است.\n"
                 "دو نوع رایج آن IPv4 و IPv6 هستند.\n\n"
                 "مثال IPv4: 192.0.2.10"),

                ("DNS چیست؟",
                 "DNS نام دامنه را به آدرس IP تبدیل می‌کند.\n"
                 "برای مثال مرورگر با کمک DNS آدرس سرور یک سایت را پیدا می‌کند."),

                ("HTTP و HTTPS",
                 "HTTP پروتکل انتقال اطلاعات وب است.\n"
                 "HTTPS با استفاده از TLS ارتباط را رمزنگاری می‌کند."),

                ("پورت چیست؟",
                 "پورت راهی برای شناسایی سرویس‌های شبکه است.\n\n"
                 "نمونه‌ها:\n"
                 "80: HTTP\n443: HTTPS\n22: SSH")
            ]
        },
        "security": {
            "title": "🛡️ امنیت پایه",
            "lessons": [
                ("رمز عبور امن",
                 "رمز طولانی، منحصربه‌فرد و غیرقابل حدس انتخاب کن.\n"
                 "برای حساب‌های مختلف رمز متفاوت داشته باش."),

                ("فیشینگ",
                 "فیشینگ تلاش برای فریب کاربران و سرقت اطلاعات است.\n"
                 "دامنه، فرستنده و نشانی لینک را بررسی کن."),

                ("احراز هویت دومرحله‌ای",
                 "با فعال‌سازی احراز هویت دومرحله‌ای، ورود به حساب "
                 "علاوه بر رمز به عامل تأیید دیگری نیاز دارد."),

                ("نسخه پشتیبان",
                 "از اطلاعات مهم نسخه پشتیبان تهیه کن و "
                 "بازیابی آن را آزمایش کن.")
            ]
        }
    },
    "advanced": {
        "linux": {
            "title": "💻 لینوکس پیشرفته",
            "lessons": [
                ("دستور grep پیشرفته",
                 "جست‌وجوی بدون حساسیت به حروف:\ngrep -i 'error' log.txt\n\n"
                 "نمایش شماره خطوط:\ngrep -n 'error' log.txt"),

                ("دستور find پیشرفته",
                 "پیدا کردن فایل‌های با پسوند مشخص:\n"
                 "find . -type f -name '*.log'\n\n"
                 "پیدا کردن فایل‌های بزرگ:\n"
                 "find . -type f -size +100M"),

                ("دستور head و tail",
                 "ابتدای فایل:\nhead -n 10 log.txt\n\n"
                 "انتهای فایل:\ntail -n 20 log.txt\n\n"
                 "مشاهده زنده گزارش:\ntail -f log.txt"),

                ("مدیریت فرایندها",
                 "نمایش فرایندها:\nps aux\n\n"
                 "نمایش منابع سیستم:\ntop\n\n"
                 "قبل از متوقف کردن هر فرایند، هویت و کاربرد آن را بررسی کن."),

                ("مدیریت مجوزها",
                 "بررسی مجوز:\nls -l\n\n"
                 "تغییر مالک فایل:\nsudo chown user file.txt\n\n"
                 "تغییر مجوز:\nchmod 640 file.txt")
            ]
        },
        "network": {
            "title": "🌐 تحلیل شبکه",
            "lessons": [
                ("تحلیل DNS",
                 "برای مشاهده اطلاعات DNS از دستورهای زیر استفاده کن:\n"
                 "nslookup example.com\n"
                 "dig example.com"),

                ("بررسی مسیر شبکه",
                 "traceroute example.com\n\n"
                 "این دستور مسیر تقریبی بسته‌ها تا مقصد را نشان می‌دهد."),

                ("تحلیل ترافیک",
                 "Wireshark ابزار تحلیل بسته‌های شبکه است.\n"
                 "فقط ترافیکی را بررسی کن که اجازه مشاهده آن را داری."),

                ("مفاهیم TCP و UDP",
                 "TCP ارتباط قابل‌اعتماد و مبتنی بر اتصال ایجاد می‌کند.\n"
                 "UDP ارتباط بدون تضمین تحویل و با سربار کمتر فراهم می‌کند.")
            ]
        },
        "web": {
            "title": "🌍 امنیت وب",
            "lessons": [
                ("هدرهای امنیتی",
                 "هدرهایی مانند Content-Security-Policy، "
                 "X-Content-Type-Options و Strict-Transport-Security "
                 "به افزایش امنیت وب کمک می‌کنند."),

                ("مفهوم XSS",
                 "XSS نوعی آسیب‌پذیری است که امکان اجرای اسکریپت "
                 "ناخواسته در مرورگر کاربر را ایجاد می‌کند.\n"
                 "برای پیشگیری، خروجی را متناسب با زمینه کدگذاری کن."),

                ("مفهوم SQL Injection",
                 "این آسیب‌پذیری از ترکیب ناامن ورودی کاربر با "
                 "دستور SQL ایجاد می‌شود.\n"
                 "از کوئری پارامتری استفاده کن."),

                ("مدیریت نشست",
                 "کوکی‌های نشست باید با تنظیمات Secure، HttpOnly و "
                 "در صورت نیاز SameSite محافظت شوند.")
            ]
        },
        "tools": {
            "title": "🧰 ابزارهای امنیتی",
            "lessons": [
                ("آشنایی با Nmap",
                 "Nmap برای کشف میزبان و بررسی سرویس‌ها در شبکه "
                 "مجاز استفاده می‌شود.\n"
                 "فقط شبکه‌هایی را بررسی کن که اجازه داری."),

                ("آشنایی با WPScan",
                 "WPScan برای ارزیابی امنیت نصب وردپرس استفاده می‌شود.\n"
                 "آزمایش را فقط روی سایت متعلق به خودت یا با مجوز انجام بده."),

                ("آشنایی با Wapiti",
                 "Wapiti یک ابزار ارزیابی امنیت وب است.\n"
                 "از آن فقط در محیط آزمایشگاهی یا هدف مجاز استفاده کن."),

                ("آشنایی با OWASP ZAP",
                 "ابزاری برای تحلیل امنیت برنامه‌های وب و پیدا کردن "
                 "برخی آسیب‌پذیری‌ها در محیط مجاز است.")
            ]
        }
    }
}

def course_menu(level_name):
    modules = COURSES[level_name]
    keyboard = []
    for key, module in modules.items():
        keyboard.append([
            button(module["title"], f"module:{level_name}:{key}")
        ])
    keyboard.append([button("⬅️ بازگشت", "home")])
    return InlineKeyboardMarkup(keyboard)

async def show_module(query, context, level_name, module_name):
    module = COURSES[level_name][module_name]
    keyboard = []

    for i, lesson in enumerate(module["lessons"]):
        keyboard.append([
            button(f"📖 درس {i+1}: {lesson[0]}",
                   f"lesson:{level_name}:{module_name}:{i}")
        ])

    keyboard.append([button("⬅️ بازگشت", level_name)])
    await query.edit_message_text(
        f"📚 {module['title']}\n\nیک درس انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def show_lesson(query, context, level_name, module_name, index):
    module = COURSES[level_name][module_name]
    title, content = module["lessons"][index]

    keyboard = [
        [button("✅ پایان درس و دریافت امتیاز", f"done:{level_name}:{module_name}:{index}")],
        [button("⬅️ فهرست درس‌ها", f"module:{level_name}:{module_name}")]
    ]

    await query.edit_message_text(
        f"⚡ CYBER GUARD ACADEMY\n\n"
        f"📖 {title}\n\n{content}\n\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"🎯 پس از مطالعه، درس را تکمیل کن.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ---------------- SAFE URL ANALYSIS ----------------

def validate_public_url(url):
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("فقط لینک HTTP و HTTPS مجاز است.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("ساختار لینک معتبر نیست.")

    try:
        port = parsed.port
    except ValueError:
        raise ValueError("شماره پورت معتبر نیست.")

    if port not in (None, 80, 443):
        raise ValueError("این شماره پورت مجاز نیست.")

    host = parsed.hostname.rstrip(".").lower()

    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("دسترسی به آدرس محلی مجاز نیست.")

    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            records = socket.getaddrinfo(
                host, port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM
            )
            addresses = list({
                ipaddress.ip_address(record[4][0])
                for record in records
            })
        except Exception:
            raise ValueError("دامنه قابل شناسایی نیست.")

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("آدرس خصوصی یا غیرعمومی مجاز نیست.")

    return parsed

def scan_redirects(url):
    chain = []
    current = url
    session = requests.Session()
    session.trust_env = False

    try:
        for i in range(MAX_REDIRECTS + 1):
            parsed = validate_public_url(current)
            chain.append(current)

            response = session.get(
                current,
                allow_redirects=False,
                timeout=TIMEOUT,
                stream=True,
                headers={"User-Agent": "CyberGuard-Link-Analyzer/1.0"}
            )

            status = response.status_code
            location = response.headers.get("Location")
            response.close()

            if status not in (301, 302, 303, 307, 308) or not location:
                return chain, status, "تحلیل مسیر پایان یافت."

            if i == MAX_REDIRECTS:
                return chain, status, "به سقف تغییر مسیر رسیدیم."

            current = urljoin(current, location)

        return chain, None, "پایان تحلیل"

    finally:
        session.close()

def urlhaus_check(url):
    response = requests.post(
        "https://urlhaus-api.abuse.ch/v1/url/",
        data={"url": url},
        timeout=TIMEOUT
    )
    response.raise_for_status()
    return response.json()

async def scan_url(url):
    try:
        chain, status, note = await asyncio.to_thread(
            scan_redirects, url
        )

        try:
            threat = await asyncio.to_thread(urlhaus_check, url)
            threat_status = threat.get("query_status", "unknown")
        except Exception:
            threat_status = "unavailable"

        report = "🔍 گزارش اسکن CYBER GUARD\n\n"
        report += "🔗 زنجیره تغییر مسیر:\n\n"

        for i, item in enumerate(chain):
            report += f"{i+1}. {item}\n\n"

        report += f"📊 تعداد آدرس‌ها: {len(chain)}\n"
        report += f"🌐 وضعیت HTTP نهایی: {status}\n"
        report += f"📝 توضیح: {note}\n"

        if threat_status == "ok":
            report += "\n🚨 هشدار: URL در پایگاه URLhaus ثبت شده است."
        elif threat_status == "no_results":
            report += "\n🟡 در URLhaus موردی پیدا نشد؛ این به معنی امن بودن قطعی نیست."
        else:
            report += "\n⚪ پایگاه تشخیص تهدید در دسترس نبود."

        return report

    except Exception as e:
        return f"⚠️ اسکن کامل نشد:\n{str(e)}"

# ---------------- NETWORK TOOLS ----------------

def ip_lookup(ip):
    address = ipaddress.ip_address(ip)
    if not address.is_global:
        return "این IP خصوصی یا رزروشده است."

    response = requests.get(
        "https://ipwho.is/" + str(address),
        timeout=TIMEOUT
    )
    data = response.json()

    if not data.get("success"):
        return "اطلاعات IP دریافت نشد."

    return (
        "🌐 گزارش IP\n\n"
        f"IP: {data.get('ip')}\n"
        f"کشور: {data.get('country')}\n"
        f"شهر تقریبی: {data.get('city')}\n"
        f"ارائه‌دهنده: {data.get('connection', {}).get('isp')}\n"
        "\n⚠️ موقعیت جغرافیایی تقریبی است."
    )

def dns_lookup(domain):
    host = domain.strip().lower()
    if not re.fullmatch(r"[a-z0-9.-]+", host):
        return "نام دامنه معتبر نیست."

    records = socket.getaddrinfo(host, None)
    ips = sorted({r[4][0] for r in records})
    return "📡 نتیجه DNS\n\n" + "\n".join(ips)

def ssl_lookup(domain):
    host = domain.strip().lower()

    if not re.fullmatch(r"[a-z0-9.-]+", host):
        return "نام دامنه معتبر نیست."

    context = ssl.create_default_context()

    with socket.create_connection((host, 443), timeout=TIMEOUT) as sock:
        with context.wrap_socket(sock, server_hostname=host) as secure:
            cert = secure.getpeercert()

    issuer = dict(x[0] for x in cert.get("issuer", []))
    subject = dict(x[0] for x in cert.get("subject", []))

    return (
        "🔐 گزارش گواهی SSL\n\n"
        f"دامنه: {subject.get('commonName', host)}\n"
        f"صادرکننده: {issuer.get('commonName', 'نامشخص')}\n"
        f"اعتبار تا: {cert.get('notAfter', 'نامشخص')}"
    )

def header_lookup(domain):
    host = domain.strip()
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", host):
        return "نام دامنه معتبر نیست."

    response = requests.get(
        "https://" + host,
        timeout=TIMEOUT,
        allow_redirects=False
    )

    report = "🧾 هدرهای پاسخ\n\n"
    for key, value in response.headers.items():
        report += f"{key}: {value}\n"

    return report[:3800]

# ---------------- QUIZ ----------------

QUIZZES = [
    ("کدام دستور مسیر فعلی را نشان می‌دهد؟",
     ["ls", "pwd", "mkdir", "cat"], 1),

    ("DNS چه کاری انجام می‌دهد؟",
     ["رمزنگاری فایل", "تبدیل نام دامنه به IP",
      "حذف پوشه", "تغییر رمز"], 1),

    ("کدام گزینه رمز امن‌تری است؟",
     ["123456", "تاریخ تولد", "رمز طولانی و یکتا",
      "نام کوچک"], 2),

    ("کدام پروتکل ارتباط وب را با TLS محافظت می‌کند؟",
     ["FTP", "HTTP", "HTTPS", "Telnet"], 2)
]

async def send_quiz(query, context):
    index = context.user_data.get("quiz_index", 0)
    question, options, correct = QUIZZES[index]

    keyboard = [
        [button(f"{i+1}. {option}", f"answer:{i}")]
        for i, option in enumerate(options)
    ]

    await query.edit_message_text(
        f"📝 آزمون {index+1} از {len(QUIZZES)}\n\n{question}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ---------------- ADMIN ----------------

async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ دسترسی غیرمجاز")
        return

    keyboard = [
        [button("📊 آمار کاربران", "stats")],
        [button("⬅️ منوی اصلی", "home")]
    ]

    await update.message.reply_text(
        "👑 پنل مدیریت CYBER GUARD",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ---------------- CALLBACKS ----------------

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    uid = query.from_user.id
    get_user(uid)
    data = query.data

    if data == "home":
        context.user_data.clear()
        await query.edit_message_text(
            "⚡ CYBER GUARD\n\nمرکز فرماندهی امنیت سایبری",
            reply_markup=main_menu()
        )

    elif data in ("beginner", "advanced"):
        context.user_data.clear()
        name = "آکادمی مبتدی" if data == "beginner" else "آکادمی حرفه‌ای"
        await query.edit_message_text(
            f"🎓 {name}\n\nیک دوره را انتخاب کن:",
            reply_markup=course_menu(data)
        )

    elif data.startswith("module:"):
        _, lev, mod = data.split(":")
        await show_module(query, context, lev, mod)

    elif data.startswith("lesson:"):
        _, lev, mod, index = data.split(":")
        await show_lesson(query, context, lev, mod, int(index))

    elif data.startswith("done:"):
        _, lev, mod, index = data.split(":")
        user = get_user(uid)
        key = f"{lev}:{mod}:{index}"

        if key not in user["lessons"]:
            user["lessons"].append(key)
            add_points(uid, 10)

        await query.edit_message_text(
            "✅ درس تکمیل شد!\n\n"
            "⭐ ۱۰ امتیاز دریافت کردی.\n"
            f"🏆 سطح فعلی: {level(get_user(uid)['points'])}",
            reply_markup=back()
        )

    elif data == "scan":
        context.user_data["mode"] = "scan"
        await query.edit_message_text(
            "🔍 لینک کامل را ارسال کن.\n\n"
            "ربات زنجیره تغییر مسیر و وضعیت تهدید را بررسی می‌کند.",
            reply_markup=back()
        )

    elif data == "tools":
        keyboard = [
            [button("🌐 بررسی IP", "ip")],
            [button("📡 بررسی DNS", "dns")],
            [button("🔐 بررسی SSL", "ssl")],
            [button("🧾 هدرهای سایت", "headers")],
            [button("⬅️ بازگشت", "home")]
        ]
        await query.edit_message_text(
            "🧰 ابزارهای شبکه\n\nیک ابزار انتخاب کن:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data in ("ip", "dns", "ssl", "headers"):
        context.user_data["mode"] = data
        await query.edit_message_text(
            "اطلاعات موردنظر را ارسال کن:",
            reply_markup=back()
        )

    elif data == "profile":
        user = get_user(uid)
        await query.edit_message_text(
            "🏆 پروفایل کاربری\n\n"
            f"⭐ امتیاز: {user['points']}\n"
            f"🎖 سطح: {level(user['points'])}\n"
            f"📚 درس‌های تکمیل‌شده: {len(user['lessons'])}\n"
            f"📝 آزمون‌ها: {user['quizzes']}\n"
            f"✅ پاسخ‌های درست: {user['correct']}",
            reply_markup=back()
        )

    elif data == "quiz":
        context.user_data["quiz_index"] = 0
        context.user_data["quiz_score"] = 0
        await send_quiz(query, context)

    elif data.startswith("answer:"):
        index = int(data.split(":")[1])
        qindex = context.user_data.get("quiz_index", 0)
        question, options, correct = QUIZZES[qindex]

        if index == correct:
            context.user_data["quiz_score"] += 1
            await query.answer("آفرین! پاسخ درست بود ⭐")
        else:
            await query.answer("پاسخ درست نبود.")

        qindex += 1
        context.user_data["quiz_index"] = qindex

        if qindex < len(QUIZZES):
            await send_quiz(query, context)
        else:
            score = context.user_data["quiz_score"]
            get_user(uid)["quizzes"] += 1
            get_user(uid)["correct"] += score
            add_points(uid, score * 10)

            await query.edit_message_text(
                "🏁 آزمون به پایان رسید!\n\n"
                f"امتیاز پاسخ درست: {score} از {len(QUIZZES)}\n"
                f"⭐ امتیاز جدید: {get_user(uid)['points']}\n"
                f"🎖 سطح: {level(get_user(uid)['points'])}",
                reply_markup=back()
            )

    elif data == "stats":
        if uid != ADMIN_ID:
            return
        await query.edit_message_text(
            f"📊 تعداد کاربران: {len(db)}",
            reply_markup=back()
        )

    elif data == "about":
        await query.edit_message_text(
            "💜 CYBER GUARD ULTIMATE\n\n"
            "آکادمی آموزش امنیت سایبری فارسی\n"
            "ابزارهای تحلیل شبکه و لینک\n"
            "سیستم امتیاز و سطح کاربری",
            reply_markup=back()
        )

# ---------------- MESSAGE HANDLER ----------------

async def receive_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mode = context.user_data.get("mode")
    text = update.message.text.strip()

    if not mode:
        await update.message.reply_text(
            "از منوی اصلی یک گزینه انتخاب کن.",
            reply_markup=main_menu()
        )
        return

    context.user_data["mode"] = None
    await update.message.reply_text("⏳ در حال بررسی...")

    try:
        if mode == "scan":
            result = await scan_url(text)
        elif mode == "ip":
            result = await asyncio.to_thread(ip_lookup, text)
        elif mode == "dns":
            result = await asyncio.to_thread(dns_lookup, text)
        elif mode == "ssl":
            result = await asyncio.to_thread(ssl_lookup, text)
        elif mode == "headers":
            result = await asyncio.to_thread(header_lookup, text)
        else:
            result = "گزینه نامعتبر است."

    except Exception as e:
        result = f"❌ خطا در بررسی:\n{str(e)}"

    # Telegram message limit
    for start in range(0, len(result), 3800):
        await update.message.reply_text(
            result[start:start+3800],
            reply_markup=back() if start == 0 else None
        )




# ---------------- ADMIN DATABASE IMPORT ----------------

async def import_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ دسترسی غیرمجاز")
        return

    doc = update.message.document

    if not doc or not (doc.file_name or "").lower().endswith(".json"):
        await update.message.reply_text("فقط فایل JSON ارسال کن.")
        return

    if doc.file_size and doc.file_size > 1024 * 1024:
        await update.message.reply_text("حجم فایل نباید بیشتر از ۱ مگابایت باشد.")
        return

    try:
        tg_file = await doc.get_file()
        buffer = io.BytesIO()
        await tg_file.download_to_memory(out=buffer)
        incoming = json.loads(buffer.getvalue().decode("utf-8"))

        if not isinstance(incoming, dict) or not incoming:
            raise ValueError("ساختار فایل معتبر نیست.")

        for uid, user in incoming.items():
            if not str(uid).isdigit() or not isinstance(user, dict):
                raise ValueError("اطلاعات یکی از کاربران نامعتبر است.")
            if not all(k in user for k in ("points", "lessons", "quizzes", "correct")):
                raise ValueError("ساختار اطلاعات کاربران کامل نیست.")
            if not isinstance(user["lessons"], list):
                raise ValueError("فهرست درس‌ها نامعتبر است.")

        added = 0
        merged = 0

        for uid, user in incoming.items():
            uid = str(uid)

            if uid not in db:
                db[uid] = user.copy()
                added += 1
            else:
                old = db[uid]
                old["points"] = max(old.get("points", 0), user["points"])
                old["quizzes"] = max(old.get("quizzes", 0), user["quizzes"])
                old["correct"] = max(old.get("correct", 0), user["correct"])

                old_lessons = old.get("lessons", [])
                old["lessons"] = list(dict.fromkeys(old_lessons + user["lessons"]))
                merged += 1

        save_db()

        await update.message.reply_text(
            "✅ انتقال اطلاعات انجام شد.\n\n"
            f"کاربران جدید: {added}\n"
            f"کاربران ادغام‌شده: {merged}\n"
            f"مجموع کاربران: {len(db)}"
        )

    except Exception as e:
        await update.message.reply_text(
            f"❌ انتقال انجام نشد: {str(e)}"
        )


# ---------------- RUN ----------------

def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")

    webhook_url = os.getenv("WEBHOOK_URL", "").rstrip("/")
    webhook_path = os.getenv("WEBHOOK_PATH", "").strip("/")
    webhook_secret = os.getenv("WEBHOOK_SECRET", "")

    if not webhook_url or not webhook_path or not webhook_secret:
        raise RuntimeError("تنظیمات Webhook کامل نیست.")

    app = (
        Application.builder()
        .token(TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, receive_message)
    )
    app.add_handler(
        MessageHandler(filters.Document.ALL, import_users)
    )

    print("CYBER GUARD PRO is running with Webhook...")

    app.run_webhook(
        listen="0.0.0.0",
        port=int(os.environ.get("PORT", "10000")),
        url_path=webhook_path,
        webhook_url=f"{webhook_url}/{webhook_path}",
        secret_token=webhook_secret,
        allowed_updates=Update.ALL_TYPES,
    )

if __name__ == "__main__":
    main()
