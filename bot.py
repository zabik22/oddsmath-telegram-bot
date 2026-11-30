import os
import threading
from flask import Flask
import telebot
import requests
import pandas as pd
import time
from datetime import datetime, timedelta
import traceback

BOT_TOKEN = os.environ.get('BOT_TOKEN')
bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.oddsmath.com/",
    "Origin": "https://www.oddsmath.com"
}

@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)

def run_parser(message):
    try:
        # Дата по Москве
        msk_now = datetime.utcnow() + timedelta(hours=3)
        today_str = msk_now.strftime('%Y-%m-%d')
        
        bot.send_message(message.chat.id, f"⏳ Ищу матчи на {today_str} (МСК). Пробую разные эндпоинты...")

        # Список возможных эндпоинтов для поиска матчей по дате
        endpoints = [
            "https://www.oddsmath.com/api/v1/matches-by-date.json/",
            "https://www.oddsmath.com/api/v1/events-by-date.json/",
            "https://www.oddsmath.com/api/v1/schedule.json/",
            "https://www.oddsmath.com/api/v1/matches.json/"
        ]

        working_url = None
        working_data = None

        for url in endpoints:
            params = {
                "sport_type": "soccer",
                "date": today_str,
                "language": "en",
                "country_code": "GB"
            }
            try:
                response = requests.get(url, params=params, headers=HEADERS, timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    # Проверяем, что в ответе есть какие-то данные, а не ошибка
                    if isinstance(data, dict) and 'error' not in data:
                        # Если есть поле 'data' и оно не пустое, или это список
                        if ('data' in data and data['data']) or (isinstance(data, list) and data):
                            working_url = url
                            working_data = data
                            bot.send_message(message.chat.id, f"✅ Найден рабочий эндпоинт: {url}")
                            break
            except Exception:
                continue

        if not working_url:
            bot.send_message(message.chat.id, "❌ Не удалось найти эндпоинт для матчей по дате. Возможно, API изменилось.")
            return

        # Дебаг: показываем структуру ответа (первые 500 символов)
        debug_text = str(working_data)[:500]
        bot.send_message(message.chat.id, f"🔍 Структура ответа:\n`{debug_text}`", parse_mode='Markdown')

    except Exception as e:
        error_text = traceback.format_exc()
        bot.send_message(message.chat.id, f"⚠️ ОШИБКА:\n\n`{error_text}`", parse_mode='Markdown')

@bot.message_handler(commands=['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Привет! Напиши /get_odds.")

@bot.message_handler(commands=['get_odds'])
def get_odds(message):
    threading.Thread(target=run_parser, args=(message,)).start()

if __name__ == '__main__':
    threading.Thread(target=run_flask).start()
    bot.infinity_polling()
