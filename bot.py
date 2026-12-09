import asyncio
import json
import logging
import os
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    WebAppInfo,
)

from security_utils import install_secret_redaction

logging.basicConfig(level=logging.INFO)
install_secret_redaction()
logger = logging.getLogger(__name__)

from config import BOT_TOKEN, WEB_APP_URL

dp = Dispatcher()

def get_start_keyboard(web_app_url: str):
    if not web_app_url:
        return None
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚀 Запустить Mini App",
                    web_app=WebAppInfo(url=web_app_url),
                )
            ],
            [
                InlineKeyboardButton(
                    text="ℹ️ О проекте",
                    callback_data="about"
                )
            ]
        ]
    )
    return kb

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    url = os.getenv("WEB_APP_URL", WEB_APP_URL)
    user_name = message.from_user.first_name if message.from_user else "друг"
    text = (
        f"👋 Привет, <b>{user_name}</b>!\n\n"
        f"Это твое первое тестовое <b>Telegram Mini App</b> приложение!\n\n"
        f"🎯 <b>Что внутри:</b>\n"
        f"• Кликер с виброоткликом (Haptic Feedback)\n"
        f"• Интеграция с Telegram Theme & User API\n"
        f"• Нативные кнопки MainButton и BackButton\n"
        f"• Двусторонняя синхронизация данных с бэкендом\n\n"
        f"👇 Нажми на кнопку ниже или используй кнопку меню в левом нижнем углу:"
    )
    kb = get_start_keyboard(url)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")

@dp.callback_query(F.data == "about")
async def cb_about(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer(
        "🛠 <b>Стек приложения:</b>\n"
        "• Frontend: HTML5 / CSS3 / Vanilla JS + Telegram WebApp SDK\n"
        "• Backend: FastAPI (Python 3.11)\n"
        "• Bot: aiogram 3.x\n"
        "• Тоннель: Cloudflare Tunnel (HTTPS)\n\n"
        "Создано в рамках практического обучения разработке Mini Apps!",
        parse_mode="HTML"
    )

@dp.message(F.web_app_data)
async def handle_web_app_data(message: types.Message):
    """Handle data sent back from Telegram WebApp via tg.sendData(...)"""
    raw_data = message.web_app_data.data
    logger.info(f"Received web_app_data: {raw_data}")
    try:
        data = json.loads(raw_data)
        score = data.get("score", 0)
        taps = data.get("taps", 0)
        user_name = message.from_user.first_name if message.from_user else "Пилот"
        await message.answer(
            f"🎉 <b>Отличная работа, {user_name}!</b>\n\n"
            f"📊 <b>Результаты сессии:</b>\n"
            f"⚡ Заработано энергии: <b>{score}</b>\n"
            f"🎯 Сделано тапов: <b>{taps}</b>\n\n"
            f"✅ Данные успешно получены ботом через <code>Telegram.WebApp.sendData()</code>!",
            parse_mode="HTML"
        )
    except Exception as e:
        await message.answer(f"Получены данные из Mini App: {raw_data}")

async def set_bot_menu_button(bot: Bot, web_app_url: str):
    """Set the native Menu Button in the chat to open Mini App directly"""
    if web_app_url:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="Открыть App",
                    web_app=WebAppInfo(url=web_app_url)
                )
            )
            logger.info(f"Menu Button set successfully to {web_app_url}")
        except Exception as e:
            logger.error(f"Failed to set menu button: {e}")

async def main():
    bot = Bot(token=BOT_TOKEN)
    url = os.getenv("WEB_APP_URL", WEB_APP_URL)
    if url:
        await set_bot_menu_button(bot, url)
    print("Bot polling starting...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
