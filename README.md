# Telegram Mini App & Bot Project

Тестовое интерактивное Telegram Mini App (TMA) приложение и Telegram-бот на Python (FastAPI + Bot API + Pinggy Tunnel).

## 🚀 Быстрый запуск

```bash
python run.py
```

Скрипт автоматически:
1. Запускает локальный бэкенд FastAPI на порту 8000.
2. Пробрасывает безопасный HTTPS-туннель.
3. Настраивает меню-кнопку бота через Telegram Bot API (`setChatMenuButton`).
4. Запускает polling для приёма команд `/start`, квестов и данных из WebApp.

---

## 📁 Структура проекта

```
.
├── static/
│   ├── index.html     # Структура Mini App с табами и компонентами
│   ├── style.css      # Стили Apple Design / Unslop UI + цвета Telegram
│   └── app.js         # Telegram WebApp SDK, виброотклик, тапы, MainButton
├── bot_runner.py      # Клиент Telegram Bot API (polling, обработка кнопок и sendData)
├── server.py          # FastAPI сервер и валидация initData
├── run.py             # Главная точка входа (оркестрация всех сервисов)
├── .env               # Конфигурация и токен бота
└── README.md
```

---

## 🎯 Что реализовано в Mini App

1. **Telegram WebApp SDK:**
   - Чтение профиля (`initDataUnsafe`): имя, фамилия, юзернейм, ID.
   - Адаптация темы под цвета Telegram клиента (`themeParams`).
   - Настоящий виброотклик (`Telegram.WebApp.HapticFeedback`).
   - Нативные кнопки `MainButton` и `BackButton`.
   - Нативные модальные окна `showAlert` и `showConfirm`.
   - Двусторонняя отправка данных из приложения в чат с ботом (`Telegram.WebApp.sendData`).

2. **Игровая механика кликера:**
   - Всплывающие цифры `+1` при тапе.
   - Шкала энергии с авто-восстановлением.
   - Квесты с получением наград.
