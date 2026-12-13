
import asyncio
import logging
import html
import os

from aiohttp import web

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from config import BOT_TOKEN, ADMIN_ID
from database import (
    init_db,
    count_users,
    count_new_users,
    count_completed_lessons,
    count_quiz_attempts,
    leaderboard,
)
from handlers.start import start, rules, about
from handlers.menus import callback_router, text_router


# ==========================================
# LOGGING
# ==========================================

logging.basicConfig(
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# ==========================================
# COMMENT KEYBOARDS
# ==========================================

def comment_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "❌ لغو ثبت نظر",
                callback_data="comment:cancel"
            )
        ]
    ])


def comment_success_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "💬 ثبت نظر جدید",
                callback_data="comment:again"
            )
        ]
    ])


# ==========================================
# COMMENT SYSTEM
# ==========================================

async def comment_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    context.user_data["waiting_comment"] = True

    await update.effective_message.reply_text(
        "╭━━━━━━━━━━━━━━━━━━╮\n"
        "       💬 ثبت نظر و پیشنهاد\n"
        "╰━━━━━━━━━━━━━━━━━━╯\n\n"
        "پیام یا پیشنهادت رو ارسال کن.\n"
        "پیامت مستقیماً برای مدیریت ربات فرستاده می‌شه.\n\n"
        "برای لغو، دکمه زیر رو بزن.",
        reply_markup=comment_keyboard()
    )


async def cancel_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    context.user_data.pop("waiting_comment", None)

    await update.effective_message.reply_text(
        "❌ عملیات لغو شد."
    )


async def comment_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()

    if query.data == "comment:cancel":
        context.user_data.pop("waiting_comment", None)

        await query.edit_message_text(
            "❌ ثبت نظر لغو شد."
        )

    elif query.data == "comment:again":
        context.user_data["waiting_comment"] = True

        await query.edit_message_text(
            "💬 پیام یا پیشنهادت رو ارسال کن:",
            reply_markup=comment_keyboard()
        )


async def receive_comment(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    message = update.effective_message

    if not context.user_data.get("waiting_comment"):
        return False

    if not message or not message.text:
        if message:
            await message.reply_text(
                "لطفاً نظر خود را به صورت متن ارسال کن."
            )
        return True

    comment = message.text.strip()

    if len(comment) < 3:
        await message.reply_text(
            "⚠️ نظر خیلی کوتاه است. کمی بیشتر توضیح بده."
        )
        return True

    if len(comment) > 3000:
        await message.reply_text(
            "⚠️ حداکثر طول پیام ۳۰۰۰ کاراکتر است."
        )
        return True

    safe_name = html.escape(user.first_name or "نامشخص")
    safe_username = html.escape(user.username or "ندارد")
    safe_comment = html.escape(comment)

    admin_text = (
        "📩 <b>نظر جدید کاربر</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 نام: {safe_name}\n"
        f"🆔 شناسه: <code>{user.id}</code>\n"
        f"🔗 نام کاربری: @{safe_username}\n\n"
        "💬 <b>متن نظر:</b>\n"
        f"{safe_comment}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "برای پاسخ به کاربر:\n"
        f"<code>/reply {user.id} متن پاسخ</code>"
    )

    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=admin_text,
            parse_mode="HTML"
        )

    except Exception:
        logger.exception("Could not send user comment to admin.")

        await message.reply_text(
            "❌ ارسال نظر ناموفق بود. لطفاً بعداً دوباره تلاش کن."
        )
        return True

    context.user_data.pop("waiting_comment", None)

    await message.reply_text(
        "╭━━━━━━━━━━━━━━━━━━╮\n"
        "       ✅ نظر ثبت شد\n"
        "╰━━━━━━━━━━━━━━━━━━╯\n\n"
        "ممنون که به بهتر شدن Cyber Guard Pro کمک می‌کنی.",
        reply_markup=comment_success_keyboard()
    )

    return True


# ==========================================
# ADMIN REPLY
# ==========================================

async def reply_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if update.effective_user.id != ADMIN_ID:
        await update.effective_message.reply_text(
            "⛔ این دستور فقط برای مدیر ربات فعال است."
        )
        return

    if len(context.args) < 2:
        await update.effective_message.reply_text(
            "📌 قالب صحیح:\n\n"
            "/reply USER_ID متن پاسخ\n\n"
            "مثال:\n"
            "/reply 123456789 سلام، پیشنهادت بررسی شد."
        )
        return

    try:
        user_id = int(context.args[0])

        if user_id <= 0:
            raise ValueError

    except ValueError:
        await update.effective_message.reply_text(
            "❌ شناسه کاربر معتبر نیست."
        )
        return

    reply_text = " ".join(context.args[1:]).strip()

    if not reply_text:
        await update.effective_message.reply_text(
            "متن پاسخ نمی‌تواند خالی باشد."
        )
        return

    if len(reply_text) > 4000:
        await update.effective_message.reply_text(
            "حداکثر طول پاسخ ۴۰۰۰ کاراکتر است."
        )
        return

    safe_reply = html.escape(reply_text)

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=(
                "📬 <b>پاسخ مدیریت Cyber Guard Pro</b>\n"
                "━━━━━━━━━━━━━━━━━━\n\n"
                f"{safe_reply}"
            ),
            parse_mode="HTML"
        )

        await update.effective_message.reply_text(
            "✅ پاسخ با موفقیت برای کاربر ارسال شد."
        )

    except Exception:
        logger.exception("Admin reply failed.")

        await update.effective_message.reply_text(
            "❌ ارسال پاسخ انجام نشد.\n"
            "ممکن است کاربر ربات را شروع نکرده یا دسترسی ربات را مسدود کرده باشد."
        )


# ==========================================
# ADMIN PANEL
# ==========================================

def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔄 بروزرسانی آمار",
                callback_data="admin:refresh"
            )
        ],
        [
            InlineKeyboardButton(
                "🏆 کاربران برتر",
                callback_data="admin:top"
            )
        ],
    ])


def admin_stats_text():
    users = count_users()
    new_users = count_new_users(7)
    lessons = count_completed_lessons()
    quizzes = count_quiz_attempts()

    return (
        "╭━━━━━━━━━━━━━━━━━━━━╮\n"
        "       🖥 CYBER GUARD PRO\n"
        "          ADMIN PANEL\n"
        "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
        f"👥 کل کاربران: <b>{users}</b>\n"
        f"🆕 کاربران ۷ روز اخیر: <b>{new_users}</b>\n"
        f"📚 درس‌های تکمیل‌شده: <b>{lessons}</b>\n"
        f"📝 تعداد آزمون‌ها: <b>{quizzes}</b>\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🟢 وضعیت برنامه: فعال\n"
        "⚡ LEARN • ANALYZE • DEFEND"
    )


async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    if update.effective_user.id != ADMIN_ID:
        await update.effective_message.reply_text(
            "⛔ شما اجازه دسترسی به پنل مدیریت را ندارید."
        )
        return

    await update.effective_message.reply_text(
        admin_stats_text(),
        parse_mode="HTML",
        reply_markup=admin_keyboard()
    )


async def admin_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer(
            "⛔ دسترسی غیرمجاز",
            show_alert=True
        )
        return

    await query.answer()

    if query.data == "admin:refresh":
        await query.edit_message_text(
            admin_stats_text(),
            parse_mode="HTML",
            reply_markup=admin_keyboard()
        )

    elif query.data == "admin:top":
        rows = leaderboard(10)

        text = (
            "╭━━━━━━━━━━━━━━━━━━━━╮\n"
            "          🏆 کاربران برتر\n"
            "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
        )

        if not rows:
            text += "هنوز کاربری در جدول وجود ندارد."
        else:
            medals = ["🥇", "🥈", "🥉"]

            for index, row in enumerate(rows):
                name = html.escape(
                    row["first_name"] or "بدون نام"
                )
                xp = row["xp"]

                medal = (
                    medals[index]
                    if index < 3
                    else f"{index + 1}."
                )

                text += f"{medal} {name} — ⭐ {xp} XP\n"

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "⬅️ بازگشت به پنل",
                    callback_data="admin:refresh"
                )
            ]
        ])

        await query.edit_message_text(
            text,
            parse_mode="HTML",
            reply_markup=keyboard
        )


# ==========================================
# COMBINED TEXT ROUTER
# ==========================================

async def combined_text_router(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    handled = await receive_comment(update, context)

    if handled:
        return

    await text_router(update, context)


# ==========================================
# RENDER WEB SERVER
# ==========================================

async def health(request):
    return web.json_response({
        "service": "Cyber Guard Pro",
        "status": "online"
    })


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()

    port = int(os.environ.get("PORT", "10000"))

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        port
    )

    await site.start()

    logger.info("Web server started on port %s", port)

    return runner


# ==========================================
# ERROR HANDLER
# ==========================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):
    logger.error(
        "Telegram update error:",
        exc_info=context.error
    )


# ==========================================
# MAIN APPLICATION
# ==========================================

async def main():

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Set it in Environment Variables."
        )

    if not ADMIN_ID:
        raise RuntimeError(
            "ADMIN_ID is missing. Set it in Environment Variables."
        )

    init_db()

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    # COMMAND HANDLERS

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("about", about))
    app.add_handler(CommandHandler("comment", comment_command))
    app.add_handler(CommandHandler("cancel", cancel_command))
    app.add_handler(CommandHandler("reply", reply_command))
    app.add_handler(CommandHandler("admin", admin_command))

    # CALLBACK HANDLERS
    # Specific callbacks must come before the general course router.

    app.add_handler(
        CallbackQueryHandler(
            admin_callback,
            pattern=r"^admin:"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            comment_callback,
            pattern=r"^comment:"
        )
    )

    app.add_handler(
        CallbackQueryHandler(callback_router)
    )

    # TEXT HANDLER

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            combined_text_router
        )
    )

    app.add_error_handler(error_handler)

    logger.info("Cyber Guard Pro is initializing...")

    await app.initialize()

    runner = None

    try:
        await app.start()

        if app.updater is None:
            raise RuntimeError(
                "Telegram updater is unavailable."
            )

        await app.updater.start_polling(
            drop_pending_updates=True
        )

        runner = await start_web_server()

        logger.info("CYBER GUARD PRO READY")

        await asyncio.Event().wait()

    finally:
        if runner:
            await runner.cleanup()

        if app.updater and app.updater.running:
            await app.updater.stop()

        if app.running:
            await app.stop()

        await app.shutdown()


# ==========================================
# ENTRY POINT
# ==========================================

if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        logger.info("Cyber Guard Pro stopped.")

    except Exception:
        logger.exception("Cyber Guard Pro crashed.")
        raise
