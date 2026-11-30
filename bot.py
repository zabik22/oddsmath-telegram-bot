import os
import threading
from flask import Flask
import telebot
import requests
import pandas as pd
import time
from datetime import datetime
import traceback
import json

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

def get_all_leagues():
    url = "https://www.oddsmath.com/api/v1/menu-leagues.json/"
    params = {"language": "en"}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data = response.json()
        all_leagues = []
        for country_id, country_data in data.items():
            if 'leagues' in country_data and isinstance(country_data['leagues'], dict):
                for league_id, league_info in country_data['leagues'].items():
                    all_leagues.append({
                        "id": league_info.get('id'),
                        "name": league_info.get('name')
                    })
        return all_leagues
    except Exception as e:
        return []

def get_events_for_league(league_id, country_code, message):
    url = "https://www.oddsmath.com/api/v1/events-by-league.json/"
    params = {"language": "en", "league_id": league_id, "country_code": country_code}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data = response.json()
        
        flat_events = []
        if isinstance(data, dict) and 'data' in data:
            events_data = data['data']
            
            # Функция для распаковки вложенных структур (группы по времени)
            def extract_events(item):
                if isinstance(item, dict):
                    if 'events' in item and isinstance(item['events'], list):
                        flat_events.extend(item['events'])
                    elif 'id' in item or 'event_id' in item:
                        flat_events.append(item)
                elif isinstance(item, list):
                    for sub_item in item:
                        extract_events(sub_item)
            
            extract_events(events_data)
                
        return flat_events
    except Exception as e:
        return []

def get_odds_details_for_event(event_id):
    url = "https://www.oddsmath.com/api/v1/live-odds.json/"
    params = {
        "event_id": str(event_id), # Приводим к строке на всякий случай
        "cat_id": 0,
        "include_exchanges": 1,
        "language": "en",
        "country_code": "GB" # Жестко передаем валидный код
    }
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        return response.json()
    except Exception:
        return None

def run_parser(message):
    try:
        bot.send_message(message.chat.id, "⏳ Начинаю сбор данных. Ищу актуальные матчи...")
        
        leagues = get_all_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ Не удалось получить список лиг.")
            return

        all_events = []
        for league in leagues[:10]:
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            
            events = get_events_for_league(league_id, "GB", message)
            if events:
                for ev in events[:2]: # Берем по 2 матча с лиги
                    # Надежно вытаскиваем ID
                    event_id = ev.get('id')
                    if event_id is None:
                        event_id = ev.get('event_id')
                    if event_id is None:
                        event_id = ev.get('eventId')
                    
                    if not event_id:
                        continue
                        
                    all_events.append({
                        "id": event_id,
                        "home": ev.get('home', ev.get('team1', 'Home')),
                        "away": ev.get('away', ev.get('team2', 'Away')),
                        "league": league_name
                    })
            time.sleep(0.5)

        if not all_events:
            bot.send_message(message.chat.id, "❌ Актуальных матчей сейчас не найдено.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей. Собираю коэффициенты...")
        
        final_data = []
        
        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])
            
            # Дебаг только для первого матча, если данные не пришли
            if i == 0 and (not odds_data or 'data' not in odds_data or not odds_data['data']):
                debug_text = json.dumps(odds_data, indent=2)[:1000]
                bot.send_message(message.chat.id, f"🔍 Дебаг кэфов для {ev['home']} (ID: {ev['id']}):\n\n`{debug_text}`", parse_mode='Markdown')

            if odds_data and 'data' in odds_data:
                bookies = odds_data['data']
                if isinstance(bookies, dict):
                    bookies = list(bookies.values())
                    
                for bookie in bookies:
                    try:
                        # Пытаемся найти стартовые кэфы
                        opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                        live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                        
                        if not opening or not isinstance(opening, dict): continue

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
                    except Exception:
                        continue
            time.sleep(0.3)

        if final_data:
            df = pd.DataFrame(final_data)
            filename = f"Кэфы_1X2_{datetime.now().strftime('%d_%m_%Y_%H_%M')}.xlsx"
            df.to_excel(filename, index=False)
            
            with open(filename, 'rb') as file:
                bot.send_document(message.chat.id, file, caption="✅ Сбор завершен! Твои коэффициенты.")
            
            os.remove(filename)
        else:
            bot.send_message(message.chat.id, "❌ Матчи нашел, но кэфы (opening odds) не спарсились. Посмотри дебаг выше ⬆️")
            
    except Exception as e:
        error_text = traceback.format_exc()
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
