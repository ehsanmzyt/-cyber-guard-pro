
import asyncio
import logging

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

from config import BOT_TOKEN
from database import init_db
from handlers.start import start
from handlers.menus import callback_router, text_router


# ==============================
# LOGGING
# ==============================

logging.basicConfig(
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# ==============================
# BOT APPLICATION
# ==============================

async def main():

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. "
            "Add it in hosting Environment Variables."
        )

    # Initialize database
    init_db()

    # Build application
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    # Register handlers
    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CallbackQueryHandler(callback_router)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text_router
        )
    )

    logger.info("Cyber Guard Pro is starting...")

    # Async lifecycle
    await app.initialize()

    try:
        await app.start()

        if app.updater is None:
            raise RuntimeError("Telegram updater is unavailable.")

        await app.updater.start_polling(
            drop_pending_updates=True
        )

        logger.info("Cyber Guard Pro is running.")

        # Keep the application alive
        await asyncio.Event().wait()

    finally:
        if app.updater and app.updater.running:
            await app.updater.stop()

        if app.running:
            await app.stop()

        await app.shutdown()


# ==============================
# ENTRY POINT
# ==============================

if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        logger.info("Cyber Guard Pro stopped.")

    except Exception:
        logger.exception("Cyber Guard Pro crashed.")
        raise
