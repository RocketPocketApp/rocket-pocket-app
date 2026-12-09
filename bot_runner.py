import html
import json
import logging
import sys
import time
from typing import Optional
import httpx2

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from config import ADMIN_CHAT_ID, BOT_TOKEN, WEB_APP_URL
from security_utils import install_secret_redaction
import database

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
install_secret_redaction()
logger = logging.getLogger("tg_bot")


class TelegramBotClient:
    def __init__(self, token: str, web_app_url: str):
        self.token = token
        self.web_app_url = web_app_url
        self.api_base = f"https://api.telegram.org/bot{token}"
        self.client = httpx2.Client(timeout=30.0)

    def set_menu_button(self, url: str) -> bool:
        """Sets the Menu Button (left bottom corner) to open Mini App."""
        try:
            payload = {
                "menu_button": {
                    "type": "web_app",
                    "text": "Играть 🚀",
                    "web_app": {"url": url},
                }
            }
            res = self.client.post(f"{self.api_base}/setChatMenuButton", json=payload)
            data = res.json()
            logger.info(f"Set Menu Button result: {data}")
            return data.get("ok", False)
        except Exception as e:
            logger.error(f"Error setting menu button: {e}")
            return False

    def send_message(self, chat_id: int, text: str, reply_markup=None):
        try:
            payload = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
            }
            if reply_markup:
                payload["reply_markup"] = reply_markup
            res = self.client.post(f"{self.api_base}/sendMessage", json=payload)
            return res.json()
        except Exception as e:
            logger.error(f"Error sending message: {e}")
            return None

    def answer_callback_query(self, callback_query_id: str, text: str = ""):
        try:
            self.client.post(
                f"{self.api_base}/answerCallbackQuery",
                json={"callback_query_id": callback_query_id, "text": text},
            )
        except Exception as e:
            logger.error(f"Error answering callback: {e}")

    def create_invoice_link(
        self, title: str, description: str, payload: str, stars: int
    ) -> Optional[str]:
        """Creates a native Telegram Stars invoice link."""
        try:
            res = self.client.post(
                f"{self.api_base}/createInvoiceLink",
                json={
                    "title": title,
                    "description": description,
                    "payload": payload,
                    "currency": "XTR",
                    "prices": [{"label": title, "amount": stars}],
                },
            )
            data = res.json()
            if data.get("ok"):
                return data["result"]
            logger.error(f"createInvoiceLink failed: {data}")
            return None
        except Exception as e:
            logger.error(f"Error creating invoice link: {e}")
            return None

    def handle_update(self, update: dict):
        # 1. Pre-checkout Query (Telegram Stars Validation)
        if "pre_checkout_query" in update:
            pcq = update["pre_checkout_query"]
            pcq_id = pcq["id"]
            user = pcq.get("from", {})
            total_amount = pcq.get("total_amount", 0)
            payload = pcq.get("invoice_payload", "")

            item_id = None
            if payload.startswith("item:"):
                parts = payload.split(":")
                if len(parts) >= 2:
                    item_id = parts[1]

            item = database.STARS_CATALOG.get(item_id)
            is_valid = bool(item and total_amount == item["stars"])
            logger.info(
                f"pre_checkout_query {pcq_id}: user={user.get('id')} item={item_id} amount={total_amount} valid={is_valid}"
            )
            try:
                body = {"pre_checkout_query_id": pcq_id, "ok": is_valid}
                if not is_valid:
                    body["error_message"] = "Некорректный товар или сумма платежа."
                self.client.post(f"{self.api_base}/answerPreCheckoutQuery", json=body)
            except Exception as e:
                logger.error(f"Error answering pre_checkout_query: {e}")
            return

        # 2. Message update
        if "message" in update:
            msg = update["message"]
            chat_id = msg["chat"]["id"]
            user = msg.get("from", {})
            first_name = user.get("first_name", "Пилот")
            safe_name = html.escape(first_name)
            username = user.get("username", "")

            # A. Successful Payment Handler
            if "successful_payment" in msg:
                sp = msg["successful_payment"]
                total_stars = sp.get("total_amount", 0)
                charge_id = sp.get("telegram_payment_charge_id", "")
                payload = sp.get("invoice_payload", "")

                item_id = None
                if payload.startswith("item:"):
                    parts = payload.split(":")
                    if len(parts) >= 2:
                        item_id = parts[1]

                item_info = database.STARS_CATALOG.get(item_id) if item_id else None
                if not item_info or total_stars != item_info["stars"] or not charge_id:
                    logger.warning(
                        "Rejected successful_payment from %s: item=%r amount=%r has_charge_id=%s",
                        chat_id,
                        item_id,
                        total_stars,
                        bool(charge_id),
                    )
                    return

                result = database.process_stars_purchase(chat_id, charge_id, item_id, total_stars)
                item_title = html.escape(item_info.get("title", "Космический набор"))

                logger.info("Processed Stars payment from %s: %s", chat_id, result)

                congrats = (
                    f"🌟 <b>ОПЛАТА УСПЕШНО ЗАВЕРШЕНА!</b>\n\n"
                    f"Приобретено: <b>{item_title}</b>\n"
                    f"Списано: <b>{total_stars} Telegram Stars ⭐️</b>\n"
                    f"Код транзакции: <code>{html.escape(charge_id)}</code>\n\n"
                    f"🚀 <i>Все бонусы уже начислены на твой корабль! Открой приложение и зацени обновление.</i>"
                )
                self.send_message(chat_id, congrats)
                return

            # B. Web App Data
            if "web_app_data" in msg:
                raw_data = msg["web_app_data"].get("data", "{}")
                logger.info(f"Received web_app_data from {chat_id}")
                try:
                    data = json.loads(raw_data)
                    score = data.get("score", 0)
                    taps = data.get("taps", 0)
                    response_text = (
                        f"🎉 <b>Бортовой журнал обновлен, {safe_name}!</b>\n\n"
                        f"⚡ Баланс энергии: <b>{score}</b>\n"
                        f"🎯 Тапов: <b>{taps}</b>\n\n"
                        f"✅ <i>Синхронизация завершена успешно!</i>"
                    )
                except Exception:
                    response_text = f"✅ Данные приняты: <code>{html.escape(raw_data)}</code>"

                self.send_message(chat_id, response_text)
                return

            # C. Text commands
            text = (msg.get("text") or "").strip()
            sender_id = (msg.get("from") or {}).get("id")

            referrer_id = None
            if text.startswith("/start ref_"):
                try:
                    ref_part = text.split("ref_")[1].strip()
                    referrer_id = int(ref_part)
                except Exception:
                    referrer_id = None

            db_user = database.get_or_create_user(chat_id, first_name, username, referrer_id)
            user_rank = database.get_user_rank(chat_id)

            if text.startswith("/start"):
                welcome_text = (
                    f"👋 Салют, Пилот <b>{safe_name}</b>!\n\n"
                    f"Добро пожаловать на борт <b>RocketPocket</b>! 🚀\n\n"
                    f"📊 <b>Твой статус:</b>\n"
                    f"⚡ Баланс: <b>{db_user['balance']:,}</b>\n"
                    f"🏆 Место в галактическом рейтинге: <b>#{user_rank}</b>\n"
                    f"👥 Экипаж: <b>{db_user['referrals_count']} пилотов</b>\n\n"
                    f"✨ <i>Собирай космическую энергию, прокачивай ракету и соревнуйся с друзьями!</i>"
                )
                markup = {
                    "inline_keyboard": [
                        [{"text": "🚀 Запустить RocketPocket", "web_app": {"url": self.web_app_url}}],
                        [
                            {"text": "⭐️ Магазин Stars", "callback_data": "stars_shop"},
                            {"text": "🏆 Топ Пилотов", "callback_data": "leaderboard"},
                        ],
                    ]
                }
                self.send_message(chat_id, welcome_text, reply_markup=markup)

            elif text.startswith("/stars") or text.startswith("/shop"):
                self.send_stars_shop(chat_id)

            elif text.startswith("/top") or text.startswith("/leaderboard"):
                self.send_leaderboard(chat_id)

            elif text.startswith("/stats") and self._is_admin(chat_id, sender_id):
                self.send_admin_stats(chat_id)

            elif text.startswith("/help"):
                help_text = (
                    "ℹ️ <b>Управление RocketPocket:</b>\n\n"
                    "• <b>/start</b> — Главное меню и запуск Mini App\n"
                    "• <b>/shop</b> — Звездный магазин улучшений за Telegram Stars\n"
                    "• <b>/top</b> — Галактический рейтинг пилотов\n"
                    "• Магазин Stars и Топ лидеров также доступны прямо внутри игры!"
                )
                if self._is_admin(chat_id, sender_id):
                    help_text += "\n• <b>/stats</b> — Сводка по игрокам (админ)"
                self.send_message(chat_id, help_text)

        # 3. Callback queries
        elif "callback_query" in update:
            cb = update["callback_query"]
            cb_id = cb["id"]
            chat_id = cb["message"]["chat"]["id"]
            data = cb.get("data", "")

            if data == "stars_shop":
                self.answer_callback_query(cb_id)
                self.send_stars_shop(chat_id)

            elif data == "leaderboard":
                self.answer_callback_query(cb_id)
                self.send_leaderboard(chat_id)

            elif data.startswith("buy_stars:"):
                self.answer_callback_query(cb_id, "Генерирую инвойс...")
                item_id = data.split(":")[1]
                item = database.STARS_CATALOG.get(item_id)
                if item:
                    payload = f"item:{item_id}:user:{chat_id}:time:{int(time.time())}"
                    invoice_link = self.create_invoice_link(
                        title=item["title"],
                        description=item["description"],
                        payload=payload,
                        stars=item["stars"],
                    )
                    if invoice_link:
                        markup = {
                            "inline_keyboard": [
                                [{"text": f"⭐️ Оплатить {item['stars']} Stars", "url": invoice_link}]
                            ]
                        }
                        self.send_message(
                            chat_id,
                            f"🚀 <b>Счет на оплату сформирован:</b>\n\n"
                            f"<b>{html.escape(item['title'])}</b>\n"
                            f"{html.escape(item['description'])}\n\n"
                            f"Стоимость: <b>{item['stars']} Telegram Stars ⭐️</b>\n"
                            f"<i>Нажми кнопку ниже для мгновенной оплаты через Telegram:</i>",
                            reply_markup=markup,
                        )

    def send_stars_shop(self, chat_id: int):
        items = list(database.STARS_CATALOG.values())
        lines = [
            "⭐️ <b>КОСМИЧЕСКИЙ АНГАР: TELEGRAM STARS</b> ⭐️\n",
            "Улучши свой корабль и получи преимущество в гонке пилотов:\n",
        ]
        buttons = []
        for idx, item in enumerate(items, 1):
            lines.append(
                f"{idx}. <b>{html.escape(item['title'])}</b> ({item['stars']} ⭐️)\n"
                f"   • {html.escape(item['description'])}\n"
            )
            buttons.append(
                [
                    {
                        "text": f"{item['short_title']} ({item['stars']} ⭐️)",
                        "callback_data": f"buy_stars:{item['id']}",
                    }
                ]
            )
        lines.append("👇 <i>Выбери набор (или открой магазин прямо внутри Mini App):</i>")
        self.send_message(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": buttons})

    def send_leaderboard(self, chat_id: int):
        top_pilots = database.get_leaderboard(10)
        user_rank = database.get_user_rank(chat_id)

        lb_text = "🏆 <b>ТОП-10 ПИЛОТОВ ГАЛАКТИКИ ROCKETPOCKET</b>\n\n"
        medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]

        for idx, pilot in enumerate(top_pilots):
            badge = "👑 " if pilot.get("has_gold_skin") else ""
            medal = medals[idx] if idx < len(medals) else f"#{idx + 1}"
            safe_display = html.escape(pilot["display_name"])
            lb_text += f"{medal} {badge}<b>{safe_display}</b>: {pilot['balance']:,} ⚡\n"

        lb_text += f"\n━━━━━━━━━━━━━━━\n📍 <b>Твое текущее место:</b> #{user_rank}\n"
        lb_text += "🚀 <i>Тапай и прокачивай модули, чтобы подняться на вершину!</i>"

        markup = {
            "inline_keyboard": [[{"text": "🚀 Играть сейчас", "web_app": {"url": self.web_app_url}}]]
        }
        self.send_message(chat_id, lb_text, reply_markup=markup)

    @staticmethod
    def _is_admin(chat_id: int, sender_id: Optional[int]) -> bool:
        admin_id = str(ADMIN_CHAT_ID or "").strip()
        if not admin_id:
            return False
        return str(chat_id) == admin_id and str(sender_id or "") == admin_id

    def send_admin_stats(self, chat_id: int):
        stats = database.get_admin_stats()
        planet_lines = [
            f"  • {html.escape(p['name'])}: <b>{p['count']}</b>"
            for p in stats["planets"]
        ] or ["  • Пока нет данных"]

        top_lines = []
        for idx, p in enumerate(stats["top_pilots"], 1):
            uname = f" (@{html.escape(p['username'])})" if p["username"] else ""
            top_lines.append(
                f"  {idx}. <b>{html.escape(p['name'])}</b>{uname} — {p['balance']:,} ⚡ ({html.escape(p['planet'])})"
            )
        if not top_lines:
            top_lines = ["  • Пока нет пилотов"]

        lines = [
            "📊 <b>СВОДКА ROCKETPOCKET (АДМИН)</b>",
            "",
            f"👥 Всего пилотов: <b>{stats['total_users']:,}</b>",
            f"🆕 Новых за 24ч: <b>{stats['new_24h']:,}</b>",
            f"🟢 Активных за 24ч: <b>{stats['active_24h']:,}</b>",
            f"🤝 Пришли по рефералке: <b>{stats['referred_users']:,}</b>",
            f"🔥 Стрик 2+ дней: <b>{stats['streak_2plus']:,}</b>",
            "",
            f"⚡ Всего тапов: <b>{stats['total_taps']:,}</b>",
            f"💰 Суммарный баланс: <b>{stats['total_balance']:,} ⚡</b>",
            f"⭐️ Покупок Stars: <b>{stats['orders_count']}</b> на <b>{stats['total_stars']:,} ⭐️</b>",
            "",
            "🪐 <b>Распределение по планетам:</b>",
            *planet_lines,
            "",
            "🏆 <b>Топ-5 пилотов:</b>",
            *top_lines,
        ]
        self.send_message(chat_id, "\n".join(lines))

    def start_polling(self):
        logger.info("Bot polling loop started...")
        offset = 0
        while True:
            try:
                res = self.client.get(
                    f"{self.api_base}/getUpdates",
                    params={"offset": offset, "timeout": 20},
                    timeout=25.0,
                )
                if res.status_code == 200:
                    data = res.json()
                    if data.get("ok"):
                        updates = data.get("result", [])
                        for update in updates:
                            offset = max(offset, update["update_id"] + 1)
                            try:
                                self.handle_update(update)
                            except Exception as update_err:
                                logger.error(f"Failed to process update {update.get('update_id')}: {update_err}")
                time.sleep(0.2)
            except Exception as e:
                logger.error(f"Polling error: {e}")
                time.sleep(2)


if __name__ == "__main__":
    bot = TelegramBotClient(BOT_TOKEN, WEB_APP_URL)
    bot.start_polling()
