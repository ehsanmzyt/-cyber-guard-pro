
import html

from database import touch_user, get_user
from handlers.ui import main_menu


async def start(update, context):
    user = update.effective_user

    touch_user(user)
    row = get_user(user.id)

    first_name = html.escape(user.first_name or "کاربر")
    xp = row["xp"] if row else 0

    text = (
        "🔴 <b>CYBER GUARD PRO</b>\n"
        "<i>Learn • Analyze • Defend</i>\n\n"
        f"سلام {first_name}! خوش اومدی.\n"
        "اینجا یک محیط آموزشی و تمرینی امنیت سایبریه.\n\n"
        f"⭐ امتیاز فعلی: <b>{xp}</b>\n"
        "🎓 بخش آموزشی: <b>آکادمی احسان</b>\n\n"
        "⚠️ تمرین‌ها برای یادگیری، تحلیل و محیط‌های مجاز طراحی شده‌اند."
    )

    await update.message.reply_text(
        text,
        reply_markup=main_menu(),
        parse_mode="HTML"
    )
