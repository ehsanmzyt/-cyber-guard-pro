
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from database import touch_user, get_user
from handlers.ui import main_menu


async def start(update, context):

    user = update.effective_user

    touch_user(user)

    profile = get_user(user.id)
    xp = profile["xp"] if profile else 0

    text = (
        "<code>"
        "$ sudo start cyber-guard-pro\n"
        "&gt; initializing...\n"
        "&gt; loading security modules...\n"
        "&gt; access granted ✔️\n"
        "\n"
        "┌─────────────────────────────┐\n"
        "│    🖥 CYBER GUARD PRO       │\n"
        "│    نسخه ۱.۰ — آماده اجرا   │\n"
        "└─────────────────────────────┘"
        "</code>\n\n"

        "خوش اومدی به دنیای امنیت سایبری! 🕶️\n\n"

        "من اینجام تا از پایه تا سطح پیشرفته، "
        "مفاهیم امنیت اطلاعات و دفاع سایبری رو "
        "با آموزش مرحله‌ای و تمرین‌های عملی یاد بگیری.\n\n"

        "📚 /start — شروع و منوی اصلی\n"
        "🛡 /rules — قوانین استفاده\n"
        "ℹ️ /about — درباره ربات\n\n"

        "━━━━━━━━━━━━━━━━━━\n"
        f"⭐ امتیاز فعلی: {xp} XP\n"
        "⚡ LEARN • ANALYZE • DEFEND"
    )

    await update.message.reply_text(
        text,
        reply_markup=main_menu(),
        parse_mode="HTML"
    )


async def rules(update, context):

    text = (
        "🛡 <b>قوانین Cyber Guard Pro</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "1️⃣ فقط در محیط‌های مجاز تمرین کن.\n"
        "2️⃣ به سیستم‌ها و حساب‌های دیگران دسترسی غیرمجاز نداشته باش.\n"
        "3️⃣ از ابزارها برای یادگیری و دفاع استفاده کن.\n"
        "4️⃣ حریم خصوصی دیگران را رعایت کن.\n"
        "5️⃣ تمرین‌های عملی را در آزمایشگاه امن انجام بده.\n\n"
        "⚡ امنیت یعنی مسئولیت‌پذیری."
    )

    await update.message.reply_text(text, parse_mode="HTML")


async def about(update, context):

    text = (
        "🖥 <b>CYBER GUARD PRO</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "یک آکادمی آموزشی برای یادگیری امنیت سایبری.\n\n"
        "🎓 آموزش مفاهیم امنیت\n"
        "🔐 رمزنگاری و تحلیل اطلاعات\n"
        "🌐 مبانی امنیت شبکه\n"
        "🧪 آزمایشگاه‌های آموزشی\n"
        "📊 سیستم پیشرفت و امتیازدهی\n\n"
        "نسخه: 1.0\n"
        "وضعیت: در حال توسعه\n\n"
        "⚡ LEARN • ANALYZE • DEFEND"
    )

    await update.message.reply_text(text, parse_mode="HTML")
