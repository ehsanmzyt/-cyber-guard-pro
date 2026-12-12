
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
        "<i>━━━━━━━━━━━━━━━━━━</i>\n"
        "⚡ <b>NEXT GENERATION CYBER SECURITY</b>\n\n"
        f"سلام {name}! خوش اومدی 👋\n\n"
        "🌐 به مرکز آموزش و تمرین امنیت سایبری خوش اومدی.\n\n"
        "🎓 یادگیری تخصصی\n"
        "🧪 آزمایشگاه‌های آموزشی\n"
        "🔐 رمزنگاری و تحلیل امنیتی\n"
        "🛡️ تمرین‌های دفاع سایبری\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"⭐ امتیاز فعلی: <b>{xp}</b>\n"
        "🚀 آماده‌ای مهارت‌هات رو ارتقا بدی؟\n\n"
        "<i>LEARN • ANALYZE • DEFEND</i>"
    )

    await update.message.reply_text(
        text,
        reply_markup=main_menu(),
        parse_mode="HTML"
    )
