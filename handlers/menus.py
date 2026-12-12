
import html
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from database import (
    connect,
    get_user,
    completed_ids,
    complete_lesson,
    add_xp,
    save_quiz,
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


# ==============================
# QUIZZES
# ==============================

QUIZZES = {
    "crypto": [
        (
            "کدام گزینه رمزنگاری نیست؟",
            ["AES", "Base64", "RSA"],
            1,
            "Base64 فقط کدگذاری است و محرمانگی ایجاد نمی‌کند.",
        ),
        (
            "خروجی SHA-256 چه ویژگی‌ای دارد؟",
            ["طول ثابت", "همیشه قابل بازگشت", "نیازمند کلید خصوصی"],
            0,
            "SHA-256 خروجی با طول ثابت تولید می‌کند.",
        ),
    ],
    "network": [
        (
            "کدام پروتکل اتصال‌گراست؟",
            ["UDP", "TCP", "DNS"],
            1,
            "TCP اتصال‌گراست؛ UDP اتصال‌گرا نیست.",
        ),
    ],
}


# ==============================
# HELPERS
# ==============================

async def edit(query, text, markup=None):
    await query.edit_message_text(
        text,
        reply_markup=markup,
        parse_mode="HTML",
    )


def safe(value):
    return html.escape(str(value))


def quiz_reward_available(user_id, topic):
    """Check whether this user has already received XP for this quiz."""
    with connect() as db:
        result = db.execute(
            """
            SELECT 1
            FROM quiz_results
            WHERE user_id = ? AND topic = ?
            LIMIT 1
            """,
            (user_id, topic),
        ).fetchone()

    return result is None


# ==============================
# CALLBACK ROUTER
# ==============================

async def callback_router(update, context):

    query = update.callback_query
    await query.answer()

    data = query.data or ""
    uid = query.from_user.id

    # HOME
    if data == "home":

        context.user_data.pop("lab", None)
        context.user_data.pop("quiz", None)
        context.user_data.pop("await_ai", None)

        await edit(
            query,
            "🔴 <b>CYBER GUARD PRO</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "⚡ مرکز آموزش و تحلیل امنیت سایبری\n\n"
            "LEARN • ANALYZE • DEFEND",
            main_menu(),
        )

    # ACADEMY
    elif data == "academy":

        rows = []

        for cid, course in COURSES.items():
            rows.append([
                InlineKeyboardButton(
                    f"📘 {course['title']}",
                    callback_data=f"course:{cid}",
                )
            ])

        rows.append([
            InlineKeyboardButton(
                "⬅️ منوی اصلی",
                callback_data="home",
            )
        ])

        await edit(
            query,
            "🎓 <b>آکادمی Cyber Guard Pro</b>\n\n"
            "یک مسیر آموزشی را انتخاب کن:",
            InlineKeyboardMarkup(rows),
        )

    # COURSE
    elif data.startswith("course:"):

        cid = data.split(":", 1)[1]
        course = COURSES.get(cid)

        if not course:
            await edit(query, "این دوره پیدا نشد.", back_menu())
            return

        done = completed_ids(uid)
        lessons = course["lessons"]

        total = len(lessons)
        finished = sum(
            1 for lesson in lessons
            if lesson[0] in done
        )

        rows = []

        for lesson in lessons:
            rows.append([
                InlineKeyboardButton(
                    f"{'✅' if lesson[0] in done else '📖'} {lesson[1]}",
                    callback_data=f"lesson:{cid}:{lesson[0]}",
                )
            ])

        if cid in QUIZZES:
            rows.append([
                InlineKeyboardButton(
                    "📝 آزمون این بخش",
                    callback_data=f"quiz:{cid}",
                )
            ])

        rows.append([
            InlineKeyboardButton(
                "⬅️ بازگشت به آکادمی",
                callback_data="academy",
            )
        ])

        text = (
            f"📘 <b>{safe(course['title'])}</b>\n\n"
            f"📚 پیشرفت: {finished}/{total}\n"
            f"<code>{progress_bar(finished, total)}</code>"
        )

        await edit(query, text, InlineKeyboardMarkup(rows))

    # LESSON
    elif data.startswith("lesson:"):

        parts = data.split(":", 2)

        if len(parts) != 3:
            return

        _, cid, lid = parts
        course = COURSES.get(cid)

        if not course:
            await edit(query, "دوره پیدا نشد.", back_menu())
            return

        lesson = next(
            (item for item in course["lessons"] if item[0] == lid),
            None,
        )

        if not lesson:
            await edit(query, "درس پیدا نشد.", back_menu())
            return

        done = lid in completed_ids(uid)
        rows = []

        if not done:
            rows.append([
                InlineKeyboardButton(
                    "✅ تکمیل درس (+20 XP)",
                    callback_data=f"done:{cid}:{lid}",
                )
            ])

        rows.append([
            InlineKeyboardButton(
                "⬅️ بازگشت به دوره",
                callback_data=f"course:{cid}",
            )
        ])

        text = (
            f"🎓 <b>{safe(lesson[1])}</b>\n\n"
            f"{safe(lesson[2])}\n\n"
            f"💡 <b>نکته:</b> {safe(lesson[3])}\n\n"
            + (
                "وضعیت: تکمیل‌شده ✅"
                if done
                else "پس از مطالعه، دکمه تکمیل را بزن."
            )
        )

        await edit(query, text, InlineKeyboardMarkup(rows))

    # COMPLETE LESSON
    elif data.startswith("done:"):

        parts = data.split(":", 2)

        if len(parts) != 3:
            return

        _, cid, lid = parts
        course = COURSES.get(cid)

        if not course or not any(
            item[0] == lid for item in course["lessons"]
        ):
            await edit(query, "درس معتبر نیست.", back_menu())
            return

        newly = complete_lesson(uid, lid)

        message = (
            "🎉 درس با موفقیت ثبت شد؛ ۲۰ امتیاز گرفتی."
            if newly
            else "این درس قبلاً ثبت شده است."
        )

        await edit(
            query,
            message,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "📘 بازگشت به دوره",
                        callback_data=f"course:{cid}",
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🏠 منوی اصلی",
                        callback_data="home",
                    )
                ],
            ]),
        )

    # ==============================
    # LABS
    # ==============================

    elif data == "labs":

        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🔐 رمز سزار",
                    callback_data="lab:caesar",
                ),
                InlineKeyboardButton(
                    "#️⃣ هش SHA-256",
                    callback_data="lab:hash",
                ),
            ],
            [
                InlineKeyboardButton(
                    "🔡 Base64",
                    callback_data="lab:base64",
                ),
                InlineKeyboardButton(
                    "📄 تحلیل لاگ",
                    callback_data="lab:logs",
                ),
            ],
            [
                InlineKeyboardButton(
                    "🛡️ شبیه‌ساز Rate Limit",
                    callback_data="lab:rate",
                )
            ],
            [
                InlineKeyboardButton(
                    "⬅️ منوی اصلی",
                    callback_data="home",
                )
            ],
        ])

        await edit(
            query,
            "🧪 <b>آزمایشگاه امن</b>\n\n"
            "ابزارهای آموزشی و محلی برای تمرین امنیت سایبری.\n"
            "هیچ ترافیک آزمایشی به هدف خارجی ارسال نمی‌شود.\n\n"
            "یک ابزار را انتخاب کن:",
            kb,
        )

    elif data.startswith("lab:"):

        lab = data.split(":", 1)[1]

        prompts = {
            "caesar": (
                "متن و عدد شیفت را با این قالب بفرست:\n"
                "<code>HELLO | 3</code>"
            ),
            "hash": (
                "متن موردنظر را بفرست تا SHA-256 آن محاسبه شود."
            ),
            "base64": (
                "برای کدگذاری بنویس <code>enc متن</code>\n"
                "برای بازگشایی بنویس <code>dec SGVsbG8=</code>"
            ),
            "logs": (
                "چند خط لاگ آزمایشی بفرست تا بررسی شوند."
            ),
            "rate": (
                "دو عدد با قالب <code>درخواست‌ها | سقف مجاز</code> بفرست.\n"
                "این شبیه‌سازی کاملاً آفلاین است."
            ),
        }

        if lab not in prompts:
            await edit(query, "آزمایشگاه ناشناخته است.", back_menu())
            return

        context.user_data["lab"] = lab

        await edit(
            query,
            "🧪 <b>ورودی آزمایشگاه</b>\n\n"
            + prompts[lab]
            + "\n\nبرای لغو، منوی اصلی را باز کن.",
            back_menu(),
        )

    # ==============================
    # QUIZZES
    # ==============================

    elif data.startswith("quiz:"):

        cid = data.split(":", 1)[1]

        if cid not in QUIZZES:
            await edit(
                query,
                "فعلاً آزمون این دوره آماده نشده.",
                back_menu(),
            )
            return

        context.user_data["quiz"] = {
            "topic": cid,
            "index": 0,
            "score": 0,
        }

        await send_question(query, context)

    elif data.startswith("answer:"):

        parts = data.split(":")

        if len(parts) != 3:
            return

        try:
            question_index = int(parts[1])
            chosen = int(parts[2])
        except ValueError:
            await edit(query, "پاسخ نامعتبر است.", back_menu())
            return

        state = context.user_data.get("quiz")

        if not state:
            await edit(
                query,
                "آزمون منقضی شده؛ دوباره شروع کن.",
                back_menu(),
            )
            return

        questions = QUIZZES.get(state["topic"], [])

        if (
            question_index != state["index"]
            or question_index >= len(questions)
        ):
            await edit(
                query,
                "این سؤال قبلاً پاسخ داده شده است.",
                back_menu(),
            )
            return

        item = questions[question_index]

        if chosen < 0 or chosen >= len(item[1]):
            await edit(query, "گزینه معتبر نیست.", back_menu())
            return

        correct = chosen == item[2]

        if correct:
            state["score"] += 1

        await edit(
            query,
            ("✅ پاسخ درست بود!" if correct else "❌ پاسخ درست نبود.")
            + "\n\n"
            + safe(item[3]),
        )

        state["index"] += 1

        if state["index"] >= len(questions):

            score = state["score"]
            total = len(questions)
            topic = state["topic"]

            reward = 0

            try:
                first_attempt = quiz_reward_available(uid, topic)

                save_quiz(uid, topic, score, total)

                if first_attempt:
                    reward = score * 10
                    if reward:
                        add_xp(uid, reward)

            except Exception:
                logger.exception("Quiz result save failed")

            context.user_data.pop("quiz", None)

            reward_text = (
                f"⭐ امتیاز دریافتی: {reward}"
                if reward
                else "ℹ️ امتیاز این آزمون قبلاً دریافت شده یا امتیازی کسب نکردی."
            )

            await query.message.reply_text(
                f"🏁 <b>آزمون تمام شد</b>\n\n"
                f"نتیجه: {score}/{total}\n"
                f"{reward_text}",
                reply_markup=back_menu(),
                parse_mode="HTML",
            )

        else:
            await send_question(query, context)

    # ==============================
    # PROFILE
    # ==============================

    elif data == "profile":

        row = get_user(uid)
        done = len(completed_ids(uid))
        xp = row["xp"] if row else 0
        level = xp // 100 + 1

        await edit(
            query,
            "👤 <b>پروفایل کاربری</b>\n\n"
            f"⭐ امتیاز: <b>{xp}</b>\n"
            f"🏅 سطح: <b>{level}</b>\n"
            f"📚 درس‌های تکمیل‌شده: <b>{done}</b>\n\n"
            f"<code>{progress_bar(xp % 100, 100)}</code>\n"
            "پیشرفت تا سطح بعدی",
            back_menu(),
        )

    # ==============================
    # LEADERBOARD
    # ==============================

    elif data == "leaderboard":

        rows = leaderboard()

        text = "🏆 <b>برترین‌های Cyber Guard Pro</b>\n\n"

        text += "\n".join(
            f"{i}. {safe(r['first_name'] or r['username'] or 'کاربر')} "
            f"— ⭐ {r['xp']}"
            for i, r in enumerate(rows, 1)
        ) or "هنوز امتیازی ثبت نشده است."

        await edit(query, text, back_menu())

    # ==============================
    # STATS
    # ==============================

    elif data == "stats":

        row = get_user(uid)
        xp = row["xp"] if row else 0
        done = len(completed_ids(uid))
        level = xp // 100 + 1

        await edit(
            query,
            "📊 <b>آمار فعالیت شما</b>\n\n"
            f"⭐ مجموع امتیاز: {xp}\n"
            f"📚 درس‌های تکمیل‌شده: {done}\n"
            f"🏅 سطح فعلی: {level}\n"
            f"📈 پیشرفت سطح:\n"
            f"<code>{progress_bar(xp % 100, 100)}</code>",
            back_menu(),
        )

    # ==============================
    # SETTINGS
    # ==============================

    elif data == "settings":

        await edit(
            query,
            "⚙️ <b>تنظیمات</b>\n\n"
            "🌐 زبان: فارسی\n"
            "🎨 پوسته: Cyber Dark\n"
            "🔔 اعلان‌ها: تنظیم نشده\n\n"
            "تنظیمات بیشتر در نسخه‌های بعدی اضافه می‌شوند.",
            back_menu(),
        )

    # ==============================
    # HELP
    # ==============================

    elif data == "help":

        await edit(
            query,
            "ℹ️ <b>راهنمای Cyber Guard Pro</b>\n\n"
            "🎓 از آکادمی برای یادگیری استفاده کن.\n"
            "🧪 در آزمایشگاه‌های محلی تمرین کن.\n"
            "📝 در آزمون‌ها شرکت کن و XP بگیر.\n"
            "👤 وضعیت پیشرفتت را در پروفایل ببین.\n\n"
            "این ربات برای آموزش و دفاع سایبری طراحی شده "
            "و قابلیت حمله یا ارسال سیل درخواست ندارد.",
            back_menu(),
        )

    # ==============================
    # DEEPSEEK - UNDER CONSTRUCTION
    # ==============================

    elif data == "ai":

        context.user_data.pop("await_ai", None)

        await edit(
            query,
            "🤖 <b>دستیار هوشمند</b>\n\n"
            "🚧 <b>در دست احداث</b>\n\n"
            "این قابلیت در حال توسعه و آماده‌سازی است.\n"
            "به‌زودی فعال خواهد شد.",
            back_menu(),
        )

    else:

        await edit(
            query,
            "این گزینه هنوز فعال نشده است.",
            back_menu(),
        )


# ==============================
# SEND QUIZ QUESTION
# ==============================

async def send_question(query, context):

    state = context.user_data.get("quiz")

    if not state:
        return

    questions = QUIZZES.get(state["topic"], [])
    index = state["index"]

    if index >= len(questions):
        return

    item = questions[index]

    rows = [
        [
            InlineKeyboardButton(
                choice,
                callback_data=f"answer:{index}:{i}",
            )
        ]
        for i, choice in enumerate(item[1])
    ]

    await query.message.reply_text(
        f"📝 <b>سؤال {index + 1}</b>\n\n"
        f"{safe(item[0])}",
        reply_markup=InlineKeyboardMarkup(rows),
        parse_mode="HTML",
    )


# ==============================
# TEXT ROUTER
# ==============================

async def text_router(update, context):

    uid = update.effective_user.id
    text = (update.message.text or "").strip()

    if not text:
        return

    lab = context.user_data.get("lab")

    if lab:

        try:

            if lab == "caesar":

                raw, shift = text.rsplit("|", 1)

                result = caesar(
                    raw.strip(),
                    int(shift.strip()),
                )

            elif lab == "hash":

                result = sha256_text(text)

            elif lab == "base64":

                parts = text.split(" ", 1)

                if len(parts) != 2:
                    raise ValueError(
                        "قالب ورودی باید enc متن یا dec متن باشد."
                    )

                mode, raw = parts

                if mode.lower() == "enc":
                    result = base64_encode(raw)

                elif mode.lower() == "dec":
                    result = base64_decode(raw)

                else:
                    raise ValueError(
                        "حالت باید enc یا dec باشد."
                    )

            elif lab == "logs":

                result_data = analyze_logs(text)

                result = (
                    f"خطوط: {result_data['lines']}\n"
                    f"موارد failed/denied: {result_data['failed']}\n"
                    f"خطاها: {result_data['errors']}\n"
                    f"IPهای پرتکرار: "
                    f"{result_data['ips'] or 'یافت نشد'}"
                )

            elif lab == "rate":

                parts = text.split("|", 1)

                if len(parts) != 2:
                    raise ValueError(
                        "قالب ورودی باید عدد | عدد باشد."
                    )

                requests, limit = [
                    int(x.strip()) for x in parts
                ]

                if (
                    requests < 0
                    or limit < 0
                    or requests > 1000000
                    or limit > 1000000
                ):
                    raise ValueError(
                        "عددها باید بین صفر تا یک میلیون باشند."
                    )

                allowed, blocked = simulate_rate_limit(
                    requests,
                    limit,
                )

                result = (
                    f"درخواست‌های پذیرفته‌شده: {allowed}\n"
                    f"درخواست‌های ردشده: {blocked}\n"
                    "هیچ درخواستی به شبکه ارسال نشد."
                )

            else:
                raise ValueError("آزمایشگاه ناشناخته است.")

            await update.message.reply_text(
                "🧪 <b>نتیجه آزمایشگاه</b>\n\n"
                f"<pre>{safe(result[:3500])}</pre>",
                parse_mode="HTML",
                reply_markup=back_menu(),
            )

            context.user_data.pop("lab", None)

        except Exception as exc:

            logger.warning("Lab input error: %s", exc)

            await update.message.reply_text(
                f"ورودی نامعتبر است: {safe(str(exc)[:250])}\n"
                "لطفاً دوباره امتحان کن.",
                parse_mode="HTML",
            )

        return

    await update.message.reply_text(
        "از دکمه‌های منو استفاده کن یا /start را بزن.",
        reply_markup=main_menu(),
    )
