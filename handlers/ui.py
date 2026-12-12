from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎓 آکادمی احسان", callback_data="academy"),
         InlineKeyboardButton("🧪 آزمایشگاه امن", callback_data="labs")],
        [InlineKeyboardButton("🤖 دستیار DeepSeek", callback_data="ai"),
         InlineKeyboardButton("📊 پروفایل من", callback_data="profile")],
        [InlineKeyboardButton("🏆 جدول برترین‌ها", callback_data="leaderboard"),
         InlineKeyboardButton("ℹ️ راهنما", callback_data="help")]
    ])

def back_menu():
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ منوی اصلی", callback_data="home")]])

def progress_bar(done, total, width=10):
    if total <= 0:
        return "░" * width
    filled = round(width * done / total)
    return "█" * filled + "░" * (width - filled)
