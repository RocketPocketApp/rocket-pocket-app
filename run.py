import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import uvicorn
from bot_runner import TelegramBotClient, BOT_TOKEN
from security_utils import install_secret_redaction

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

PORT = 8000
tunnel_url = None

def run_fastapi():
    from server import app
    config = uvicorn.Config(app=app, host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    server.run()

def start_tunnel():
    """Starts Pinggy tunnel via SSH and continuously drains stdout to prevent pipe deadlock"""
    global tunnel_url
    print("[*] Подключаем защищенный HTTPS туннель через Pinggy...", flush=True)
    cmd = [
        "ssh",
        "-p", "443",
        "-R0:127.0.0.1:8000",
        "-o", "StrictHostKeyChecking=no",
        "-o", "ServerAliveInterval=30",
        "a.pinggy.io"
    ]

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace"
    )

    pattern = re.compile(r"https://[a-zA-Z0-9-]+\.free\.pinggy\.net")

    def drain():
        global tunnel_url
        for line in proc.stdout:
            match = pattern.search(line)
            if match and not tunnel_url:
                tunnel_url = match.group(0)

    drain_thread = threading.Thread(target=drain, daemon=True)
    drain_thread.start()

    start_time = time.time()
    while not tunnel_url and time.time() - start_time < 25:
        time.sleep(0.2)

    if not tunnel_url:
        print("[!] Не удалось получить URL туннеля.", flush=True)
        return proc, None

    print(f"[+] Туннель активен: {tunnel_url}", flush=True)
    return proc, tunnel_url

def main():
    install_secret_redaction()
    # 1. Start FastAPI backend
    server_thread = threading.Thread(target=run_fastapi, daemon=True)
    server_thread.start()
    time.sleep(1)

    # 2. Start SSH Tunnel
    proc, url = start_tunnel()
    if not url:
        print("Ошибка запуска туннеля. Завершение.", flush=True)
        if proc:
            proc.terminate()
        return

    # 3. Configure Telegram Bot Menu Button
    bot_client = TelegramBotClient(token=BOT_TOKEN, web_app_url=url)
    bot_client.set_menu_button(url)

    # 4. Ready Status Banner
    print("\n" + "="*62, flush=True)
    print("🚀 ВСЕ СИСТЕМЫ ЗАПУЩЕНЫ И РАБОТАЮТ!", flush=True)
    print(f"🤖 Твой бот: https://t.me/TestAppHUAYUBot (@TestAppHUAYUBot)", flush=True)
    print(f"🌐 Ссылка на Mini App: {url}", flush=True)
    print("="*62 + "\n", flush=True)
    print("💡 Ты можешь прямо сейчас:", flush=True)
    print("1. Отправить эту ссылку в @BotFather (если он все еще ждет ответ на /setmenubutton):", flush=True)
    print(f"   {url}", flush=True)
    print("2. Открыть бота @TestAppHUAYUBot в Telegram и нажать /start или кнопку «Открыть App» в меню слева внизу!\n", flush=True)

    # 5. Start long polling
    try:
        bot_client.start_polling()
    finally:
        if proc:
            proc.terminate()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nОстановка приложения...", flush=True)
