import os
import threading
from flask import Flask
import telebot
import requests
import pandas as pd
import time
from datetime import datetime
import traceback

BOT_TOKEN = os.environ.get('BOT_TOKEN')
bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# Добавил больше заголовков, чтобы сайт нас не блокировал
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

# --- УМНАЯ ФУНКЦИЯ ЛИГ (С ДЕБАГОМ) ---
def get_all_leagues(message):
    url = "https://www.oddsmath.com/api/v1/menu-leagues.json/"
    params = {"language": "en"}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        
        if response.status_code != 200:
            bot.send_message(message.chat.id, f"❌ Сервер вернул код: {response.status_code}")
            return []
            
        data = response.json()
        all_leagues = []

        # Пытаемся найти лиги (на случай разных структур)
        if isinstance(data, list):
            all_leagues = data
        elif isinstance(data, dict):
            if 'data' in data and isinstance(data['data'], list):
                all_leagues = data['data']
            elif 'leagues' in data and isinstance(data['leagues'], list):
                all_leagues = data['leagues']
            else:
                # Если структура сложная (страны -> лиги)
                for key, value in data.items():
                    if isinstance(value, list) and len(value) > 0:
                        if isinstance(value[0], dict) and 'id' in value[0]:
                            all_leagues.extend(value)
                    elif isinstance(value, dict):
                        for sub_value in value.values():
                            if isinstance(sub_value, list) and len(sub_value) > 0:
                                if isinstance(sub_value[0], dict) and 'id' in sub_value[0]:
                                    all_leagues.extend(sub_value)

        # Если лиги не нашлись - отправляем сырой ответ в Телеграм
        if not all_leagues:
            debug_text = str(data)[:1500] # Берем первые 1500 символов
            bot.send_message(message.chat.id, f"⚠️ Не смог разобрать лиги. Вот что ответил сайт:\n\n`{debug_text}`", parse_mode='Markdown')
            return []
            
        return all_leagues
    except Exception as e:
        bot.send_message(message.chat.id, f"⚠️ Ошибка запроса лиг: {e}")
        return []

def get_events_for_league(league_id):
    url = "https://www.oddsmath.com/api/v1/events-by-league.json/"
    params = {"language": "en", "league_id": league_id}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data = response.json()
        if isinstance(data, dict):
            return data.get('events', data.get('data', []))
        return data if isinstance(data, list) else []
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
    try:
        bot.send_message(message.chat.id, "⏳ Начинаю сбор данных. Пожалуйста, подожди...")
        
        # Передаем message, чтобы бот мог прислать отчет об ошибке
        leagues = get_all_leagues(message)
        if not leagues:
            return # Ошибка уже отправлена выше

        all_events = []
        # Берем первые 3 лиги для теста
        for league in leagues[:3]: 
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
            bot.send_message(message.chat.id, "Матчей сегодня не найдено (или API скрывает их).")
            return

        bot.send_message(message.chat.id, f"Найдено {len(all_events)} матчей. Собираю коэффициенты...")
        
        final_data = []
        
        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])
            
            if odds_data and 'data' in odds_data:
                bookies = odds_data['data']
                if isinstance(bookies, dict):
                    bookies = list(bookies.values())
                    
                for bookie in bookies:
                    try:
                        opening = bookie.get('opening', {})
                        live = bookie.get('live', {})
                        
                        if not opening: continue

                        final_data.append({
                            "Лига": ev['league'],
                            "Матч": f"{ev['home']} vs {ev['away']}",
                            "Букмекер": bookie.get('name', 'Unknown'),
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
            bot.send_message(message.chat.id, "❌ Данные собрались пустыми.")
            
    except Exception as e:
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
