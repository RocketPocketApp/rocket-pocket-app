import logging
import os
import threading
import uvicorn

from bot_runner import TelegramBotClient
from config import BOT_TOKEN, WEB_APP_URL
from security_utils import install_secret_redaction
import database

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
install_secret_redaction()
logger = logging.getLogger("entrypoint")


def run_bot():
    bot = TelegramBotClient(BOT_TOKEN, WEB_APP_URL)
    bot.start_polling()


def main():
    database.init_db()
    port = int(os.getenv("PORT", "8000"))

    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()
    logger.info("Started TelegramBotClient polling thread")

    from server import app

    logger.info(f"Starting FastAPI backend on 0.0.0.0:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":
    main()
