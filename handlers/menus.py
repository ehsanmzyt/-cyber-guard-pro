
import html
import logging
import os
import aiohttp

from config import DEEPSEEK_API_KEY, DEEPSEEK_MODEL

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from database import (
    connect,
    get_user,
    completed_ids,
    complete_lesson,
    add_xp,
    save_quiz_once,
    leaderboard,
)

from courses.content import COURSES

from handlers.ui import main_menu, back_menu, progress_bar

from core.tools import (
    caesar,
    sha256_text,
    base64_encode,
    base64_decode,
    analyze_logs,
    simulate_rate_limit,
)

logger = logging.getLogger(__name__)

# ==========================================
# AI CONFIGURATION
# ==========================================

DAHL_API_KEY = os.getenv("DAHL_API_KEY", "").strip()
DAHL_BASE_URL = os.getenv(
    "DAHL_BASE_URL",
    "https://inference.dahl.global/v1"
).strip().rstrip("/")

DAHL_MODEL = os.getenv(
    "DAHL_MODEL",
    "MiniMaxAI/MiniMax-M2.7"
).strip()

# تاریخچه گفت‌وگوی هوش مصنوعی
ai_history = {}


# ==========================================
# AI HELPERS
# ==========================================

SYSTEM_PROMPT = (
    "تو دستیار آموزشی ربات Cyber Guard Pro هستی. "
    "به زبان فارسی، دقیق و قابل فهم پاسخ بده. "
    "در زمینه امنیت سایبری فقط آموزش امن، دفاعی و مجاز ارائه کن. "
    "برای کاربران مبتدی، مفاهیم را مرحله‌به‌مرحله توضیح بده."
)


async def request_ai_api(url, api_key, model, user_id, user_text, provider):
    """
    ارسال درخواست به API سازگار با قالب OpenAI.
    تاریخچه فقط پس از دریافت پاسخ موفق ذخیره می‌شود.
    """

    if not api_key:
        return None

    history = ai_history.setdefault(user_id, [])

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        }
    ]

    messages.extend(history[-10:])

    messages.append({
        "role": "user",
        "content": user_text
    })

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 1500
    }

    try:
        timeout = aiohttp.ClientTimeout(total=120)

        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                url,
                headers=headers,
                json=payload
            ) as response:

                try:
                    result = await response.json(content_type=None)
                except Exception:
                    result = {}

                if response.status != 200:
                    logger.error(
                        "%s API returned status %s",
                        provider,
                        response.status
                    )
                    return None

                answer = (
                    result.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content")
                )

                if not answer or not isinstance(answer, str):
                    logger.error("%s returned an invalid response", provider)
                    return None

        history.extend([
            {
                "role": "user",
                "content": user_text
            },
            {
                "role": "assistant",
                "content": answer
            }
        ])

        ai_history[user_id] = history[-10:]

        return answer

    except Exception:
        logger.exception("%s connection error", provider)
        return None


# ==========================================
# DAHL AI
# ==========================================

async def ask_dahl(user_id, user_text):

    if not DAHL_API_KEY:
        return None

    url = f"{DAHL_BASE_URL}/chat/completions"

    return await request_ai_api(
        url=url,
        api_key=DAHL_API_KEY,
        model=DAHL_MODEL,
        user_id=user_id,
        user_text=user_text,
        provider="Dahl"
    )


# ==========================================
# DEEPSEEK AI
# ==========================================

async def ask_deepseek(user_id, user_text):

    if not DEEPSEEK_API_KEY:
        return None

    url = "https://api.deepseek.com/chat/completions"

    return await request_ai_api(
        url=url,
        api_key=DEEPSEEK_API_KEY,
        model=DEEPSEEK_MODEL,
        user_id=user_id,
        user_text=user_text,
        provider="DeepSeek"
    )


# ==========================================
# AI ROUTER: DAHL + DEEPSEEK
# ==========================================

async def ask_ai(user_id, user_text):

    # اولویت اول: Dahl
    if DAHL_API_KEY:
        answer = await ask_dahl(user_id, user_text)

        if answer:
            return answer

        logger.warning("Dahl failed; trying DeepSeek fallback.")

    # اولویت دوم: DeepSeek
    if DEEPSEEK_API_KEY:
        answer = await ask_deepseek(user_id, user_text)

        if answer:
            return answer

    return (
        "❌ در حال حاضر هیچ‌کدام از سرویس‌های هوش مصنوعی پاسخ ندادند.\n\n"
        "لطفاً تنظیمات API و اعتبار حساب‌ها را بررسی کن و دوباره تلاش کن."
    )


# ==========================================
# QUIZ DATABASE
# ==========================================

QUIZZES = {

    "crypto": {
        "title": "رمزنگاری و امنیت اطلاعات",
        "questions": [
            {
                "question": "هدف اصلی رمزنگاری چیست؟",
                "options": [
                    "افزایش سرعت اینترنت",
                    "حفظ محرمانگی اطلاعات",
                    "حذف فایل‌ها",
                    "افزایش حافظه"
                ],
                "answer": 1,
                "explanation": "رمزنگاری برای محافظت از محرمانگی اطلاعات استفاده می‌شود."
            },
            {
                "question": "کدام الگوریتم رمزنگاری متقارن است؟",
                "options": ["RSA", "AES", "ECC", "DSA"],
                "answer": 1,
                "explanation": "AES از یک کلید مشترک برای رمزگذاری و رمزگشایی استفاده می‌کند."
            },
            {
                "question": "Base64 چیست؟",
                "options": [
                    "رمزنگاری پیشرفته",
                    "تابع هش",
                    "روش کدگذاری",
                    "فایروال"
                ],
                "answer": 2,
                "explanation": "Base64 فقط داده را به قالب متنی تبدیل می‌کند و امنیت رمزنگاری ندارد."
            },
            {
                "question": "ویژگی مهم SHA-256 چیست؟",
                "options": [
                    "خروجی با طول ثابت",
                    "قابلیت رمزگشایی",
                    "نیاز به کلید خصوصی",
                    "فشرده‌سازی فایل"
                ],
                "answer": 0,
                "explanation": "SHA-256 یک تابع هش است و خروجی آن ۲۵۶ بیت طول دارد."
            },
            {
                "question": "در رمزنگاری نامتقارن از چه چیزی استفاده می‌شود؟",
                "options": [
                    "فقط یک کلید مشترک",
                    "کلید عمومی و خصوصی",
                    "بدون کلید",
                    "فقط رمز عبور"
                ],
                "answer": 1,
                "explanation": "در رمزنگاری نامتقارن یک جفت کلید عمومی و خصوصی وجود دارد."
            }
        ]
    },

    "reverse": {
        "title": "مهندسی معکوس",
        "questions": [
            {
                "question": "هدف مهندسی معکوس نرم‌افزار چیست؟",
                "options": [
                    "فهم ساختار و رفتار برنامه",
                    "افزایش سرعت اینترنت",
                    "حذف سیستم‌عامل",
                    "ساخت حساب کاربری"
                ],
                "answer": 0,
                "explanation": "مهندسی معکوس به بررسی ساختار و رفتار یک نرم‌افزار کمک می‌کند."
            },
            {
                "question": "فایل اجرایی ویندوز معمولاً چه پسوندی دارد؟",
                "options": [".jpg", ".mp3", ".exe", ".txt"],
                "answer": 2,
                "explanation": "پسوند EXE معمولاً برای فایل‌های اجرایی ویندوز استفاده می‌شود."
            },
            {
                "question": "Disassembler چه کاری انجام می‌دهد؟",
                "options": [
                    "نمایش کد اسمبلی از دستورهای ماشین",
                    "تغییر IP",
                    "ساخت رمز عبور",
                    "حذف ویروس"
                ],
                "answer": 0,
                "explanation": "Disassembler دستورهای ماشین را به نمایش اسمبلی تبدیل می‌کند."
            },
            {
                "question": "Static Analysis چیست؟",
                "options": [
                    "بررسی برنامه بدون اجرای آن",
                    "اجرای برنامه روی اینترنت",
                    "حذف فایل‌ها",
                    "تغییر شبکه"
                ],
                "answer": 0,
                "explanation": "تحلیل ایستا بدون اجرای برنامه، ساختار و کد آن را بررسی می‌کند."
            }
        ]
    },

    "forensics": {
        "title": "جرم‌شناسی دیجیتال",
        "questions": [
            {
                "question": "هدف اصلی Digital Forensics چیست؟",
                "options": [
                    "بررسی شواهد دیجیتال",
                    "افزایش سرعت پردازنده",
                    "ساخت بازی",
                    "تغییر رمز وای‌فای"
                ],
                "answer": 0,
                "explanation": "جرم‌شناسی دیجیتال برای جمع‌آوری و تحلیل شواهد دیجیتال استفاده می‌شود."
            },
            {
                "question": "Hash در بررسی شواهد چه کاربردی دارد؟",
                "options": [
                    "تغییر محتوای فایل",
                    "بررسی یکپارچگی فایل",
                    "افزایش حجم فایل",
                    "اجرای فایل"
                ],
                "answer": 1,
                "explanation": "هش می‌تواند برای بررسی تغییر نکردن محتوای فایل استفاده شود."
            },
            {
                "question": "Metadata چیست؟",
                "options": [
                    "اطلاعات درباره اطلاعات",
                    "نوعی ویروس",
                    "یک سیستم‌عامل",
                    "رمز عبور شبکه"
                ],
                "answer": 0,
                "explanation": "فراداده شامل اطلاعاتی درباره فایل مانند زمان ایجاد و نوع آن است."
            },
            {
                "question": "Chain of Custody به چه معناست؟",
                "options": [
                    "زنجیره نگهداری و ثبت جابه‌جایی شواهد",
                    "رمزگذاری شبکه",
                    "ساخت فایل اجرایی",
                    "افزایش سرعت سیستم"
                ],
                "answer": 0,
                "explanation": "این فرایند مشخص می‌کند شواهد چگونه جمع‌آوری، نگهداری و منتقل شده‌اند."
            }
        ]
    },

    "network": {
        "title": "امنیت شبکه",
        "questions": [
            {
                "question": "کدام پروتکل اتصال‌گرا است؟",
                "options": ["UDP", "TCP", "DNS", "ICMP"],
                "answer": 1,
                "explanation": "TCP قبل از انتقال داده ارتباط ایجاد می‌کند."
            },
            {
                "question": "DNS چه کاری انجام می‌دهد؟",
                "options": [
                    "تبدیل نام دامنه به IP",
                    "رمزگذاری فایل",
                    "حذف بدافزار",
                    "ساخت رمز عبور"
                ],
                "answer": 0,
                "explanation": "DNS نام دامنه را به آدرس IP مربوط به آن تبدیل می‌کند."
            },
            {
                "question": "فایروال چه وظیفه‌ای دارد؟",
                "options": [
                    "کنترل ترافیک شبکه",
                    "افزایش حافظه",
                    "ساخت وب‌سایت",
                    "تغییر زبان سیستم"
                ],
                "answer": 0,
                "explanation": "فایروال ترافیک ورودی و خروجی را بر اساس قوانین کنترل می‌کند."
            },
            {
                "question": "پورت پیش‌فرض HTTPS چیست؟",
                "options": ["21", "22", "80", "443"],
                "answer": 3,
                "explanation": "HTTPS به طور پیش‌فرض از پورت 443 استفاده می‌کند."
            },
            {
                "question": "کدام مورد برای مشاهده آدرس IP سیستم استفاده می‌شود؟",
                "options": ["ipconfig", "mkdir", "del", "copy"],
                "answer": 0,
                "explanation": "در ویندوز دستور ipconfig اطلاعات پیکربندی شبکه را نمایش می‌دهد."
            }
        ]
    }
}


# ==========================================
# HELPERS
# ==========================================

async def edit(query, text, markup=None):
    await query.edit_message_text(
        text=text,
        reply_markup=markup,
        parse_mode="HTML"
    )


def safe(value):
    return html.escape(str(value))


def course_title(course_id):
    course = QUIZZES.get(course_id)
    return course["title"] if course else course_id


def get_course_progress(user_id, course_id):
    done = completed_ids(user_id)
    lessons = COURSES.get(course_id, {}).get("lessons", [])

    if not lessons:
        return 0, 0

    count = sum(
        1 for lesson in lessons
        if lesson[0] in done
    )

    return count, len(lessons)


# ==========================================
# QUIZ SYSTEM
# ==========================================

async def send_question(query, context):

    quiz = context.user_data.get("quiz")

    if not quiz:
        await edit(query, "❌ آزمونی فعال نیست.")
        return

    topic = quiz["topic"]
    index = quiz["index"]

    questions = QUIZZES[topic]["questions"]

    if index >= len(questions):
        await finish_quiz(query, context)
        return

    question = questions[index]

    keyboard = []

    for i, option in enumerate(question["options"]):
        keyboard.append([
            InlineKeyboardButton(
                f"{chr(65+i)}) {option}",
                callback_data=f"answer:{index}:{i}"
            )
        ])

    keyboard.append([
        InlineKeyboardButton("❌ لغو آزمون", callback_data="quiz_cancel")
    ])

    text = (
        "🎓 <b>CYBER GUARD PRO | QUIZ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📚 {safe(course_title(topic))}\n"
        f"❓ سؤال {index + 1} از {len(questions)}\n\n"
        f"<b>{safe(question['question'])}</b>\n\n"
        "یکی از گزینه‌ها را انتخاب کن."
    )

    await edit(query, text, InlineKeyboardMarkup(keyboard))


async def finish_quiz(query, context):

    quiz = context.user_data.get("quiz")

    if not quiz:
        await edit(query, "❌ آزمون پیدا نشد.")
        return

    topic = quiz["topic"]
    score = quiz["score"]
    total = len(QUIZZES[topic]["questions"])

    first_attempt = save_quiz_once(
        query.from_user.id,
        topic,
        score,
        total
    )

    percentage = round((score / total) * 100) if total else 0

    if first_attempt:
        reward = score * 10
        reward_text = f"⭐ {reward} XP دریافت کردی."
    else:
        reward_text = "ℹ️ جایزه این آزمون قبلاً دریافت شده است."

    if percentage >= 80:
        status = "🏆 عالی! تسلط بسیار خوبی داری."
    elif percentage >= 60:
        status = "🟢 خوب بود؛ کمی بیشتر تمرین کن."
    elif percentage >= 40:
        status = "🟡 قابل قبول؛ مرور درس‌ها پیشنهاد می‌شود."
    else:
        status = "🔴 نیاز به تمرین بیشتر داری."

    context.user_data.pop("quiz", None)

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🎓 بازگشت به دوره‌ها", callback_data="academy")],
        [InlineKeyboardButton("🏠 منوی اصلی", callback_data="home")]
    ])

    text = (
        "📊 <b>نتیجه آزمون</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📚 دوره: {safe(course_title(topic))}\n"
        f"✅ پاسخ صحیح: {score} از {total}\n"
        f"📈 درصد: {percentage}%\n\n"
        f"{status}\n\n"
        f"{reward_text}\n\n"
        "⚡ LEARN • ANALYZE • DEFEND"
    )

    await edit(query, text, keyboard)


# ==========================================
# MAIN CALLBACK ROUTER
# ==========================================

async def callback_router(update, context):

    query = update.callback_query
    await query.answer()

    data = query.data or ""
    uid = query.from_user.id

    # HOME
    if data == "home":

        context.user_data.pop("quiz", None)
        context.user_data.pop("lab", None)
        context.user_data.pop("ai_chat", None)

        user = get_user(uid)
        xp = user["xp"] if user else 0

        text = (
            "🔴 <b>CYBER GUARD PRO</b>\n"
            "🛡️ SECURITY OPERATIONS CENTER\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            "🔓 ACCESS GRANTED\n\n"
            f"👋 سلام {safe(query.from_user.first_name or 'کاربر')}!\n"
            "به محیط تخصصی امنیت سایبری خوش آمدید.\n\n"
            "🚀 یادگیری، تحلیل و تمرین امنیت سایبری\n\n"
            "🎓 آموزش تخصصی\n"
            "🧪 آزمایشگاه آموزشی\n"
            "🔐 رمزنگاری و تحلیل امنیتی\n"
            "🛡️ تمرین‌های دفاع سایبری\n"
            "📊 پیشرفت و ارتقای مهارت‌ها\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"⭐ امتیاز فعلی: {xp}\n\n"
            "⚡ LEARN • ANALYZE • DEFEND"
        )

        await edit(query, text, main_menu())
        return

    # ACADEMY
    if data == "academy":

        keyboard = []

        for cid, course in COURSES.items():
            title = course.get("title", cid)
            keyboard.append([
                InlineKeyboardButton(
                    title,
                    callback_data=f"course:{cid}"
                )
            ])

        keyboard.append([
            InlineKeyboardButton("🔙 بازگشت", callback_data="home")
        ])

        await edit(
            query,
            "🎓 <b>آکادمی امنیت سایبری</b>\n\n"
            "یک دوره را برای یادگیری انتخاب کن:",
            InlineKeyboardMarkup(keyboard)
        )
        return

    # COURSE
    if data.startswith("course:"):

        cid = data.split(":", 1)[1]

        if cid not in COURSES:
            await edit(query, "❌ دوره پیدا نشد.")
            return

        course = COURSES[cid]
        done, total = get_course_progress(uid, cid)

        keyboard = []

        for lesson in course["lessons"]:
            lid, title = lesson[0], lesson[1]
            status = "✅" if lid in completed_ids(uid) else "📘"

            keyboard.append([
                InlineKeyboardButton(
                    f"{status} {title}",
                    callback_data=f"lesson:{lid}"
                )
            ])

        if cid in QUIZZES:
            keyboard.append([
                InlineKeyboardButton(
                    "📝 آزمون دوره",
                    callback_data=f"quiz:{cid}"
                )
            ])

        keyboard.append([
            InlineKeyboardButton("🔙 دوره‌ها", callback_data="academy")
        ])

        await edit(
            query,
            f"🎓 <b>{safe(course.get('title', cid))}</b>\n\n"
            f"📊 پیشرفت: {done}/{total}\n"
            f"{progress_bar(done, total)}\n\n"
            "برای مطالعه، یک درس را انتخاب کن.",
            InlineKeyboardMarkup(keyboard)
        )
        return

    # LESSON
    if data.startswith("lesson:"):

        lid = data.split(":", 1)[1]

        lesson = None
        course_id = None

        for cid, course in COURSES.items():
            for item in course["lessons"]:
                if item[0] == lid:
                    lesson = item
                    course_id = cid
                    break

        if not lesson:
            await edit(query, "❌ درس پیدا نشد.")
            return

        text = (
            f"📘 <b>{safe(lesson[1])}</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"{safe(lesson[2])}"
        )

        if len(lesson) > 3 and lesson[3]:
            text += f"\n\n💡 <b>نکته:</b>\n{safe(lesson[3])}"

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "✅ تکمیل درس",
                    callback_data=f"done:{lid}"
                )
            ],
            [
                InlineKeyboardButton(
                    "🔙 بازگشت به دوره",
                    callback_data=f"course:{course_id}"
                )
            ]
        ])

        if len(text) > 4000:
            text = text[:3900] + "\n\nادامه درس در نسخه بعدی اضافه می‌شود."

        await edit(query, text, keyboard)
        return

    # COMPLETE LESSON
    if data.startswith("done:"):

        lid = data.split(":", 1)[1]

        result = complete_lesson(uid, lid)

        if result:
            message = "🎉 درس تکمیل شد و ۲۰ XP گرفتی."
        else:
            message = "این درس قبلاً تکمیل شده است."

        await edit(
            query,
            message,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🎓 آکادمی", callback_data="academy")],
                [InlineKeyboardButton("🏠 منوی اصلی", callback_data="home")]
            ])
        )
        return

    # START QUIZ
    if data.startswith("quiz:"):

        cid = data.split(":", 1)[1]

        if cid not in QUIZZES:
            await edit(query, "❌ آزمون این دوره هنوز آماده نیست.")
            return

        context.user_data["quiz"] = {
            "topic": cid,
            "index": 0,
            "score": 0
        }

        await send_question(query, context)
        return

    # CANCEL QUIZ
    if data == "quiz_cancel":

        context.user_data.pop("quiz", None)

        await edit(
            query,
            "❌ آزمون لغو شد.",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🎓 آکادمی", callback_data="academy")],
                [InlineKeyboardButton("🏠 منوی اصلی", callback_data="home")]
            ])
        )
        return

    # ANSWER
    if data.startswith("answer:"):

        quiz = context.user_data.get("quiz")

        if not quiz:
            await edit(query, "❌ این آزمون فعال نیست.")
            return

        try:
            _, question_index, choice = data.split(":")
            question_index = int(question_index)
            choice = int(choice)
        except (ValueError, TypeError):
            await edit(query, "❌ پاسخ نامعتبر است.")
            return

        if question_index != quiz["index"]:
            await query.answer(
                "این سؤال قبلاً پاسخ داده شده است.",
                show_alert=True
            )
            return

        topic = quiz["topic"]
        question = QUIZZES[topic]["questions"][question_index]

        if not 0 <= choice < len(question["options"]):
            await edit(query, "❌ گزینه نامعتبر است.")
            return

        correct = question["answer"]

        if choice == correct:
            quiz["score"] += 1
            result = "✅ <b>پاسخ درست بود!</b>"
        else:
            result = (
                "❌ <b>پاسخ اشتباه بود.</b>\n"
                f"پاسخ صحیح: {safe(question['options'][correct])}"
            )

        explanation = safe(question["explanation"])

        quiz["index"] += 1

        text = (
            f"{result}\n\n"
            f"💡 <b>توضیح آموزشی:</b>\n{explanation}"
        )

        if quiz["index"] >= len(QUIZZES[topic]["questions"]):
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "📊 مشاهده نتیجه",
                    callback_data="quiz_finish"
                )]
            ])
        else:
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "➡️ سؤال بعدی",
                    callback_data="quiz_next"
                )]
            ])

        await edit(query, text, keyboard)
        return

    # NEXT QUESTION
    if data == "quiz_next":
        await send_question(query, context)
        return

    # FINISH QUIZ
    if data == "quiz_finish":
        await finish_quiz(query, context)
        return

    # LABS
    if data == "labs":

        keyboard = [
            [InlineKeyboardButton("🔤 Caesar Cipher", callback_data="lab:caesar")],
            [InlineKeyboardButton("🔐 SHA-256", callback_data="lab:sha256")],
            [InlineKeyboardButton("📦 Base64 Encode", callback_data="lab:base64")],
            [InlineKeyboardButton("📂 Log Analysis", callback_data="lab:logs")],
            [InlineKeyboardButton("🧪 Rate Limit Simulator", callback_data="lab:ratelimit")],
            [InlineKeyboardButton("🔙 بازگشت", callback_data="home")]
        ]

        await edit(
            query,
            "🧪 <b>آزمایشگاه آموزشی</b>\n\n"
            "ابزارها برای تمرین امن و آفلاین طراحی شده‌اند.",
            InlineKeyboardMarkup(keyboard)
        )
        return

    # LAB SELECTION
    if data.startswith("lab:"):

        lab = data.split(":", 1)[1]

        prompts = {
            "caesar": "متن خود را برای رمز سزار ارسال کن:",
            "sha256": "متن موردنظر برای محاسبه SHA-256 را ارسال کن:",
            "base64": "متن موردنظر برای Base64 را ارسال کن:",
            "logs": "متن لاگ آموزشی را ارسال کن:",
            "ratelimit": (
                "تعداد درخواست و محدودیت مجاز را با قالب زیر ارسال کن:\n"
                "requests,limit"
            )
        }

        if lab not in prompts:
            await edit(query, "❌ ابزار نامعتبر است.")
            return

        context.user_data["lab"] = lab

        await edit(
            query,
            f"🧪 <b>{lab.upper()}</b>\n\n{prompts[lab]}",
            InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ لغو", callback_data="labs")]
            ])
        )
        return

    # PROFILE
    if data == "profile":

        user = get_user(uid)
        xp = user["xp"] if user else 0
        done = len(completed_ids(uid))

        level = (xp // 100) + 1

        await edit(
            query,
            "👤 <b>پروفایل کاربری</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"⭐ XP: {xp}\n"
            f"📘 درس‌های تکمیل‌شده: {done}\n"
            f"🏆 سطح: {level}\n",
            back_menu()
        )
        return

    # LEADERBOARD
    if data == "leaderboard":

        rows = leaderboard(10)

        text = (
            "🏆 <b>جدول برترین کاربران</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
        )

        if not rows:
            text += "هنوز کاربری ثبت نشده است."
        else:
            for index, row in enumerate(rows, 1):
                name = row["first_name"] or row["username"] or "کاربر"
                text += f"{index}. {safe(name)} — ⭐ {row['xp']} XP\n"

        await edit(query, text, back_menu())
        return

    # SETTINGS
    if data == "settings":

        await edit(
            query,
            "⚙️ <b>تنظیمات</b>\n\n"
            "تنظیمات بیشتر در نسخه‌های بعدی اضافه می‌شوند.",
            back_menu()
        )
        return

    # HELP
    if data == "help":

        await edit(
            query,
            "ℹ️ <b>راهنمای Cyber Guard Pro</b>\n\n"
            "🎓 آکادمی: مطالعه دوره‌ها\n"
            "🧪 آزمایشگاه: تمرین ابزارهای آموزشی\n"
            "👤 پروفایل: مشاهده امتیاز و سطح\n"
            "🏆 رتبه‌بندی: مشاهده کاربران برتر\n"
            "🤖 دستیار هوشمند: پرسش و پاسخ آموزشی\n\n"
            "این ربات برای آموزش و دفاع سایبری طراحی شده است.",
            back_menu()
        )
        return

    # AI
    if data == "ai":

        context.user_data["ai_chat"] = True
        ai_history.setdefault(uid, [])

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🔴 خروج از دستیار",
                    callback_data="ai_off"
                )
            ],
            [
                InlineKeyboardButton(
                    "🏠 منوی اصلی",
                    callback_data="home"
                )
            ]
        ])

        providers = []

        if DAHL_API_KEY:
            providers.append("Dahl")

        if DEEPSEEK_API_KEY:
            providers.append("DeepSeek")

        provider_text = " + ".join(providers) if providers else "تنظیم نشده"

        await edit(
            query,
            "🤖 <b>دستیار هوشمند Cyber Guard Pro</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            "🟢 دستیار فعال شد!\n\n"
            "سؤالت رو بفرست تا پاسخ بدم.\n\n"
            f"⚙️ سرویس‌های تنظیم‌شده: {safe(provider_text)}\n"
            "🔄 اولویت پاسخ‌گویی: Dahl، سپس DeepSeek\n\n"
            "⚡ CYBER GUARD PRO",
            keyboard
        )
        return

    # AI OFF
    if data == "ai_off":

        context.user_data.pop("ai_chat", None)

        await edit(
            query,
            "🔴 دستیار هوشمند غیرفعال شد.",
            back_menu()
        )
        return

    await edit(query, "گزینه ناشناخته است.", back_menu())


# ==========================================
# TEXT ROUTER
# ==========================================

async def text_router(update, context):

    if not update.message or not update.message.text:
        return

    text = update.message.text

    # AI CHAT
    if context.user_data.get("ai_chat"):

        waiting = await update.message.reply_text(
            "⏳ در حال دریافت پاسخ از دستیار هوشمند..."
        )

        answer = await ask_ai(
            update.effective_user.id,
            text
        )

        answer = safe(answer)

        # جلوگیری از عبور از محدودیت طول پیام تلگرام
        if len(answer) > 4000:
            answer = answer[:4000] + "\n\n... ادامه پاسخ کوتاه شد."

        await waiting.edit_text(
            answer,
            parse_mode="HTML"
        )
        return

    # LAB
    lab = context.user_data.get("lab")

    if not lab:
        return

    context.user_data.pop("lab", None)

    try:

        if lab == "caesar":
            result = caesar(text)

        elif lab == "sha256":
            result = sha256_text(text)

        elif lab == "base64":
            result = base64_encode(text)

        elif lab == "logs":
            result = analyze_logs(text)

        elif lab == "ratelimit":

            parts = text.replace(" ", "").split(",")

            if len(parts) != 2:
                raise ValueError(
                    "قالب ورودی باید requests,limit باشد."
                )

            requests_count = int(parts[0])
            limit = int(parts[1])

            if not (0 <= requests_count <= 1000000):
                raise ValueError(
                    "تعداد درخواست باید بین صفر تا یک میلیون باشد."
                )

            if not (1 <= limit <= 1000000):
                raise ValueError(
                    "محدودیت باید بین ۱ تا یک میلیون باشد."
                )

            result = simulate_rate_limit(
                requests_count,
                limit
            )

        else:
            result = "ابزار ناشناخته است."

        result = safe(result)

        if len(result) > 3500:
            result = result[:3500] + "\n... خروجی کوتاه شد."

        await update.message.reply_text(
            "🧪 <b>نتیجه آزمایشگاه</b>\n\n"
            f"<code>{result}</code>",
            parse_mode="HTML"
        )

    except Exception as exc:

        logger.exception("Lab error")

        await update.message.reply_text(
            f"❌ خطا: {safe(exc)}",
            parse_mode="HTML"
        )
