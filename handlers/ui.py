
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu():
    keyboard = [
        [
            InlineKeyboardButton("🎓 آکادمی", callback_data="academy"),
            InlineKeyboardButton("🧪 آزمایشگاه", callback_data="labs"),
        ],
        [
            InlineKeyboardButton(
                "🚧 دستیار هوشمند | در دست احداث",
                callback_data="ai"
            ),
        ],
        [
            InlineKeyboardButton("👤 پروفایل", callback_data="profile"),
            InlineKeyboardButton("🏆 رتبه‌بندی", callback_data="leaderboard"),
        ],
        [
            InlineKeyboardButton("📊 آمار", callback_data="stats"),
            InlineKeyboardButton("⚙️ تنظیمات", callback_data="settings"),
        ],
        [
            InlineKeyboardButton("❓ راهنما", callback_data="help"),
        ],
    ]

    return InlineKeyboardMarkup(keyboard)


def back_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ بازگشت به منوی اصلی", callback_data="home")]
    ])


def progress_bar(done, total, width=12):
    if total <= 0:
        return "░" * width

    done = max(0, min(done, total))
    filled = round(width * done / total)

    return "🟥" * filled + "⬛" * (width - filled)
