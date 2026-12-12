
import asyncio
import logging
import html

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from config import BOT_TOKEN, ADMIN_ID
from database import init_db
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
# COMMENT SYSTEM
# ==========================================

async def comment_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    context.user_data["waiting_comment"] = True

    await update.message.reply_text(
        "💬 <b>ثبت نظر و پیشنهاد</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "پیام یا پیشنهادت رو ارسال کن.\n"
        "پیامت مستقیماً برای مدیریت ربات فرستاده می‌شه.\n\n"
        "برای لغو: /cancel",
        parse_mode="HTML"
    )


async def cancel_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    context.user_data.pop("waiting_comment", None)

    await update.message.reply_text(
        "❌ عملیات لغو شد."
    )


async def receive_comment(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    message = update.message

    if not context.user_data.get("waiting_comment"):
        return False

    if not message or not message.text:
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
        logger.exception(
            "Could not send user comment to admin."
        )

        await message.reply_text(
            "❌ ارسال نظر ناموفق بود. لطفاً بعداً دوباره تلاش کن."
        )
        return True

    context.user_data.pop("waiting_comment", None)

    await message.reply_text(
        "✅ نظر تو با موفقیت ارسال شد.\n\n"
        "ممنون که به بهتر شدن Cyber Guard Pro کمک می‌کنی."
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
        await update.message.reply_text(
            "⛔ این دستور فقط برای مدیر ربات فعال است."
        )
        return

    if len(context.args) < 2:
        await update.message.reply_text(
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
        await update.message.reply_text(
            "❌ شناسه کاربر معتبر نیست."
        )
        return

    reply_text = " ".join(context.args[1:]).strip()

    if not reply_text:
        await update.message.reply_text(
            "متن پاسخ نمی‌تواند خالی باشد."
        )
        return

    if len(reply_text) > 4000:
        await update.message.reply_text(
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

        await update.message.reply_text(
            "✅ پاسخ با موفقیت برای کاربر ارسال شد."
        )

    except Exception:
        logger.exception(
            "Admin reply failed."
        )

        await update.message.reply_text(
            "❌ ارسال پاسخ انجام نشد.\n"
            "ممکن است کاربر ربات را شروع نکرده یا دسترسی ربات را مسدود کرده باشد."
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
            "ADMIN_ID is missing. Set it in config.py or Environment Variables."
        )

    init_db()

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    # ------------------------------
    # COMMAND HANDLERS
    # ------------------------------

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("rules", rules)
    )

    app.add_handler(
        CommandHandler("about", about)
    )

    app.add_handler(
        CommandHandler("comment", comment_command)
    )

    app.add_handler(
        CommandHandler("cancel", cancel_command)
    )

    app.add_handler(
        CommandHandler("reply", reply_command)
    )

    # ------------------------------
    # CALLBACK HANDLER
    # ------------------------------

    app.add_handler(
        CallbackQueryHandler(callback_router)
    )

    # ------------------------------
    # TEXT HANDLER
    # ------------------------------

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            combined_text_router
        )
    )

    # ------------------------------
    # ERROR HANDLER
    # ------------------------------

    app.add_error_handler(error_handler)

    logger.info(
        "Cyber Guard Pro is initializing..."
    )

    await app.initialize()

    try:

        await app.start()

        if app.updater is None:
            raise RuntimeError(
                "Telegram updater is unavailable."
            )

        await app.updater.start_polling(
            drop_pending_updates=True
        )

        logger.info(
            "CYBER GUARD PRO READY"
        )

        await asyncio.Event().wait()

    finally:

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
        logger.info(
            "Cyber Guard Pro stopped."
        )

    except Exception:
        logger.exception(
            "Cyber Guard Pro crashed."
        )
        raise
