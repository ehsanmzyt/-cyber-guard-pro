
import html

from database import touch_user, get_user
from handlers.ui import main_menu


async def start(update, context):
    user = update.effective_user

    touch_user(user)

    row = get_user(user.id)
    name = html.escape(user.first_name or "کاربر")
    xp = row["xp"] if row else 0

    text = (
        "🔴 <b>CYBER GUARD PRO</b>\n"
        "<i>🛡️ SECURITY OPERATIONS CENTER</i>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        "🔓 <b>ACCESS GRANTED</b>\n\n"

        f"👋 سلام {name}!\n"
        "به محیط تخصصی امنیت سایبری خوش آمدید.\n\n"

        "🚀 اینجا مرکز یادگیری، تحلیل و تمرین امنیت سایبری است.\n\n"

        "🎓 آموزش تخصصی و مرحله‌ای\n"
        "🧪 آزمایشگاه‌های آموزشی\n"
        "🔐 رمزنگاری و تحلیل امنیتی\n"
        "🛡️ تمرین‌های دفاع سایبری\n"
        "📊 پیشرفت و ارتقای مهارت‌ها\n\n"

        "━━━━━━━━━━━━━━━━━━\n"
        f"⭐ امتیاز فعلی: <b>{xp}</b>\n\n"

        "<i>⚡ LEARN • ANALYZE • DEFEND ⚡</i>"
    )

    await update.message.reply_text(
        text,
        reply_markup=main_menu(),
        parse_mode="HTML"
    )
