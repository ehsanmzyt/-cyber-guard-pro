from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from database import (get_user, completed_ids, complete_lesson, add_xp,
                      save_quiz, leaderboard)
from courses.content import COURSES, all_lessons
from handlers.ui import main_menu, back_menu, progress_bar
from core.tools import caesar, sha256_text, base64_encode, base64_decode, analyze_logs, simulate_rate_limit
from core.deepseek import ask_deepseek

QUIZZES = {
 "crypto": [
   ("کدام گزینه رمزنگاری نیست؟", ["AES", "Base64", "RSA"], 1,
    "Base64 فقط کدگذاری است و محرمانگی ایجاد نمی‌کند."),
   ("خروجی SHA-256 چه ویژگی‌ای دارد؟", ["طول ثابت", "همیشه قابل بازگشت", "نیازمند کلید خصوصی"], 0,
    "SHA-256 خروجی با طول ثابت تولید می‌کند.")
 ],
 "network": [
   ("کدام پروتکل اتصال‌گراست؟", ["UDP", "TCP", "DNS"], 1,
    "TCP اتصال‌گراست؛ UDP اتصال‌گرا نیست.")
 ]
}

async def edit(q, text, markup=None):
    await q.edit_message_text(text, reply_markup=markup, parse_mode="HTML")

async def callback_router(update, context):
    q = update.callback_query
    await q.answer()
    data = q.data
    uid = q.from_user.id

    if data == "home":
        await edit(q, "🔴 <b>CYBER GUARD PRO</b>\nمرکز فرماندهی آموزش و تحلیل امنیتی", main_menu())
    elif data == "academy":
        rows = []
        for cid, course in COURSES.items():
            rows.append([InlineKeyboardButton(f"📘 {course['title']}", callback_data=f"course:{cid}")])
        rows.append([InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")])
        await edit(q, "🎓 <b>آکادمی احسان</b>\nیک مسیر را انتخاب کن:", InlineKeyboardMarkup(rows))
    elif data.startswith("course:"):
        cid = data.split(":", 1)[1]
        course = COURSES.get(cid)
        if not course:
            return
        done = completed_ids(uid)
        total = len(course["lessons"])
        finished = sum(1 for lesson in course["lessons"] if lesson[0] in done)
        rows = [[InlineKeyboardButton(
            f"{'✅' if lesson[0] in done else '📖'} {lesson[1]}",
            callback_data=f"lesson:{cid}:{lesson[0]}")] for lesson in course["lessons"]]
        rows.append([InlineKeyboardButton("📝 آزمون این بخش", callback_data=f"quiz:{cid}")])
        rows.append([InlineKeyboardButton("⬅️ دوره‌ها", callback_data="academy")])
        text = f"📘 <b>{course['title']}</b>\nپیشرفت: {finished}/{total}\n<code>{progress_bar(finished,total)}</code>"
        await edit(q, text, InlineKeyboardMarkup(rows))
    elif data.startswith("lesson:"):
        _, cid, lid = data.split(":")
        course = COURSES.get(cid)
        lesson = next((x for x in course["lessons"] if x[0] == lid), None) if course else None
        if not lesson:
            return
        done = lid in completed_ids(uid)
        rows = []
        if not done:
            rows.append([InlineKeyboardButton("✅ درس را کامل کردم (+20 XP)", callback_data=f"done:{cid}:{lid}")])
        rows.append([InlineKeyboardButton("⬅️ بازگشت به دوره", callback_data=f"course:{cid}")])
        text = f"🎓 <b>{lesson[1]}</b>\n\n{lesson[2]}\n\n💡 <b>نکته:</b> {lesson[3]}\n\n" + ("وضعیت: تکمیل‌شده ✅" if done else "پس از مطالعه، دکمه تکمیل را بزن.")
        await edit(q, text, InlineKeyboardMarkup(rows))
    elif data.startswith("done:"):
        _, cid, lid = data.split(":")
        newly = complete_lesson(uid, lid)
        await edit(q, ("🎉 درس ثبت شد؛ ۲۰ امتیاز گرفتی." if newly else "این درس قبلاً ثبت شده است."),
                   InlineKeyboardMarkup([[InlineKeyboardButton("بازگشت به دوره", callback_data=f"course:{cid}")],
                                         [InlineKeyboardButton("منوی اصلی", callback_data="home")]]))
    elif data == "labs":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔐 رمز سزار", callback_data="lab:caesar"),
             InlineKeyboardButton("#️⃣ هش SHA-256", callback_data="lab:hash")],
            [InlineKeyboardButton("🔡 Base64", callback_data="lab:base64"),
             InlineKeyboardButton("📄 تحلیل لاگ", callback_data="lab:logs")],
            [InlineKeyboardButton("🛡️ شبیه‌ساز Rate Limit", callback_data="lab:rate")],
            [InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")]
        ])
        await edit(q, "🧪 <b>آزمایشگاه امن</b>\nابزارهای زیر محلی‌اند و به هیچ هدفی ترافیک ارسال نمی‌کنند.\n\nبرای شروع یکی را انتخاب کن:", kb)
    elif data.startswith("lab:"):
        lab = data.split(":")[1]
        context.user_data["lab"] = lab
        prompts = {
          "caesar": "متن و عدد شیفت را با این قالب بفرست:\n<code>HELLO | 3</code>",
          "hash": "متن موردنظر را بفرست تا SHA-256 آن محاسبه شود.",
          "base64": "برای کدگذاری بنویس <code>enc متن</code> یا برای بازگشایی <code>dec SGVsbG8=</code>",
          "logs": "چند خط لاگ آزمایشی بفرست؛ تعداد خطاها و IPهای دیده‌شده بررسی می‌شوند.",
          "rate": "دو عدد با قالب <code>درخواست‌ها | سقف مجاز</code> بفرست؛ شبیه‌سازی کاملاً آفلاین است."
        }
        await edit(q, "🧪 <b>ورودی آزمایشگاه</b>\n" + prompts.get(lab, "ورودی را ارسال کن.") + "\n\nبرای لغو /start را بزن.", back_menu())
    elif data.startswith("quiz:"):
        cid = data.split(":")[1]
        if cid not in QUIZZES:
            await edit(q, "فعلاً آزمون این دوره آماده نشده.", back_menu())
            return
        context.user_data["quiz"] = {"topic": cid, "index": 0, "score": 0}
        await send_question(q, context)
    elif data.startswith("answer:"):
        _, chosen = data.split(":")
        state = context.user_data.get("quiz")
        if not state:
            await edit(q, "آزمون منقضی شده؛ دوباره شروع کن.", back_menu())
            return
        questions = QUIZZES[state["topic"]]
        item = questions[state["index"]]
        correct = int(chosen) == item[2]
        if correct:
            state["score"] += 1
        await edit(q, ("✅ درست!" if correct else "❌ پاسخ درست نبود.") + "\n" + item[3])
        state["index"] += 1
        if state["index"] >= len(questions):
            score, total, topic = state["score"], len(questions), state["topic"]
            save_quiz(uid, topic, score, total)
            add_xp(uid, score * 10)
            context.user_data.pop("quiz", None)
            await q.message.reply_text(f"🏁 آزمون تمام شد: {score}/{total}\n⭐ امتیاز دریافتی: {score*10}", reply_markup=back_menu())
        else:
            await send_question(q, context)
    elif data == "profile":
        row = get_user(uid)
        done = len(completed_ids(uid))
        xp = row["xp"] if row else 0
        level = xp // 100 + 1
        await edit(q, f"👤 <b>پروفایل</b>\n⭐ XP: <b>{xp}</b>\n🏅 سطح: <b>{level}</b>\n📚 درس‌های تکمیل‌شده: <b>{done}</b>\n<code>{progress_bar(xp%100,100)}</code> تا سطح بعدی", back_menu())
    elif data == "leaderboard":
        rows = leaderboard()
        text = "🏆 <b>برترین‌های Cyber Guard Pro</b>\n\n"
        text += "\n".join(f"{i}. {r['first_name'] or r['username'] or 'کاربر'} — ⭐ {r['xp']}" for i, r in enumerate(rows, 1)) or "هنوز امتیازی ثبت نشده."
        await edit(q, text, back_menu())
    elif data == "help":
        await edit(q, "ℹ️ <b>راهنما</b>\nاز آکادمی درس بخوان، در آزمایشگاه‌های محلی تمرین کن و با آزمون XP بگیر.\nاین بات ابزار حمله، بمبر یا ارسال سیل درخواست ندارد؛ تمرین‌ها آموزشی و دفاعی‌اند.", back_menu())
    elif data == "ai":
        context.user_data["await_ai"] = True
        await edit(q, "🤖 پرسشت درباره امنیت سایبری را بفرست. دستیار روی آموزش دفاعی و محیط‌های مجاز تمرکز دارد.", back_menu())

async def send_question(q, context):
    state = context.user_data["quiz"]
    item = QUIZZES[state["topic"]][state["index"]]
    rows = [[InlineKeyboardButton(choice, callback_data=f"answer:{i}")]
            for i, choice in enumerate(item[1])]
    await q.message.reply_text(f"📝 <b>سؤال {state['index']+1}</b>\n{item[0]}",
                               reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML")

async def text_router(update, context):
    uid = update.effective_user.id
    text = update.message.text.strip()
    lab = context.user_data.pop("lab", None)
    if lab:
        try:
            if lab == "caesar":
                raw, shift = text.rsplit("|", 1)
                result = caesar(raw.strip(), int(shift.strip()))
            elif lab == "hash":
                result = sha256_text(text)
            elif lab == "base64":
                mode, raw = text.split(" ", 1)
                result = base64_encode(raw) if mode.lower() == "enc" else base64_decode(raw)
            elif lab == "logs":
                result_data = analyze_logs(text)
                result = (f"خطوط: {result_data['lines']}\nموارد failed/denied: {result_data['failed']}\n"
                          f"خطاها: {result_data['errors']}\nIPهای پرتکرار: {result_data['ips'] or 'یافت نشد'}")
            elif lab == "rate":
                requests, limit = [int(x.strip()) for x in text.split("|", 1)]
                if requests < 0 or limit < 0 or requests > 1000000 or limit > 1000000:
                    raise ValueError("عددها باید بین صفر تا یک میلیون باشند.")
                allowed, blocked = simulate_rate_limit(requests, limit)
                result = f"درخواست‌های پذیرفته‌شده در شبیه‌سازی: {allowed}\nدرخواست‌های ردشده: {blocked}\n(هیچ درخواستی به شبکه ارسال نشد.)"
            else:
                result = "آزمایشگاه ناشناخته است."
            await update.message.reply_text(f"🧪 <b>نتیجه</b>\n<pre>{result[:3500]}</pre>",
                                            parse_mode="HTML", reply_markup=back_menu())
        except Exception as exc:
            await update.message.reply_text(f"ورودی نامعتبر است: {str(exc)[:250]}\nدوباره از منوی آزمایشگاه شروع کن.")
        return
    if context.user_data.pop("await_ai", False):
        answer = await ask_deepseek(text)
        await update.message.reply_text(answer)
        return
    await update.message.reply_text("از دکمه‌های منو استفاده کن یا /start را بزن.", reply_markup=main_menu())
