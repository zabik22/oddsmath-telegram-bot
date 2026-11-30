import os
import threading
from flask import Flask
import telebot
import requests
import pandas as pd
import time
from datetime import datetime
import traceback # Добавили для вывода ошибок

BOT_TOKEN = os.environ.get('BOT_TOKEN')
bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)

def get_all_leagues():
    url = "https://www.oddsmath.com/api/v1/menu-leagues.json/"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        return response.json()
    except Exception as e:
        print(f"Ошибка лиг: {e}")
        return []

def get_events_for_league(league_id):
    url = "https://www.oddsmath.com/api/v1/events-by-league.json/"
    params = {"language": "en", "league_id": league_id}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        return response.json()
    except Exception:
        return []

def get_odds_details_for_event(event_id):
    url = "https://www.oddsmath.com/api/v1/live-odds.json/"
    params = {
        "event_id": event_id,
        "cat_id": 0,
        "include_exchanges": 1,
        "language": "en"
    }
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        return response.json()
    except Exception:
        return None

def run_parser(message):
    try: # <--- Оборачиваем всё в try-except
        bot.send_message(message.chat.id, "⏳ Начинаю сбор данных. Это займет несколько минут. Пожалуйста, подожди...")
        
        leagues = get_all_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ Не удалось получить список лиг.")
            return

        all_events = []
        # Оставил 5 лиг для быстрого теста! 
        for league in leagues[:5]: 
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            
            events = get_events_for_league(league_id)
            if events:
                for ev in events:
                    all_events.append({
                        "id": ev.get('id'),
                        "home": ev.get('home'),
                        "away": ev.get('away'),
                        "league": league_name
                    })
            time.sleep(0.5)

        if not all_events:
            bot.send_message(message.chat.id, "Матчей сегодня не найдено.")
            return

        bot.send_message(message.chat.id, f"Найдено {len(all_events)} матчей. Собираю коэффициенты...")
        
        final_data = []
        
        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])
            
            if odds_data and 'data' in odds_data:
                for bookie in odds_data['data']:
                    try:
                        opening = bookie.get('opening', {})
                        live = bookie.get('live', {})
                        
                        if not opening: continue

                        final_data.append({
                            "Лига": ev['league'],
                            "Матч": f"{ev['home']} vs {ev['away']}",
                            "Букмекер": bookie.get('name'),
                            "Открытие П1": opening.get('1'),
                            "Открытие X": opening.get('X'),
                            "Открытие П2": opening.get('2'),
                            "Текущий П1": live.get('1'),
                            "Текущий X": live.get('X'),
                            "Текущий П2": live.get('2')
                        })
                    except:
                        continue
            time.sleep(0.3)

        if final_data:
            df = pd.DataFrame(final_data)
            filename = f"Кэфы_1X2_{datetime.now().strftime('%d_%m_%Y')}.xlsx"
            df.to_excel(filename, index=False)
            
            with open(filename, 'rb') as file:
                bot.send_document(message.chat.id, file, caption="✅ Сбор завершен! Твои коэффициенты.")
            
            os.remove(filename)
        else:
            bot.send_message(message.chat.id, "❌ Не удалось собрать данные (пустой список). Возможно, изменилась структура API.")
            
    except Exception as e:
        # Если произошла ошибка, бот пришлет её текст прямо в Телеграм
        error_text = traceback.format_exc()
        print(error_text)
        bot.send_message(message.chat.id, f"⚠️ ОШИБКА:\n\n`{error_text}`", parse_mode='Markdown')

@bot.message_handler(commands=['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Привет! Напиши /get_odds, чтобы запустить сбор.")

@bot.message_handler(commands=['get_odds'])
def get_odds(message):
    threading.Thread(target=run_parser, args=(message,)).start()

if __name__ == '__main__':
    threading.Thread(target=run_flask).start()
    bot.infinity_polling()
