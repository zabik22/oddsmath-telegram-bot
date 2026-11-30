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
                    # Вытаскиваем код страны из ссылки (url)
                    # Ссылка выглядит так: /football/international/uefa-champions-league-1245/
                    # Нам нужен кусок 'international'
                    url_parts = league_info.get('url', '').split('/')
                    country_code = url_parts[2] if len(url_parts) > 2 else 'international'
                    
                    all_leagues.append({
                        "id": league_info.get('id'),
                        "name": league_info.get('name'),
                        "country_code": country_code # <-- Добавили код страны
                    })
        return all_leagues
    except Exception as e:
        print(f"Ошибка лиг: {e}")
        return []

# --- ОБНОВЛЕННАЯ ФУНКЦИЯ ЗАПРОСА МАТЧЕЙ ---
def get_events_for_league(league_id, country_code, league_name, message):
    url = "https://www.oddsmath.com/api/v1/events-by-league.json/"
    today = datetime.now().strftime('%Y-%m-%d')
    
    params = {
        "language": "en", 
        "league_id": league_id,
        "country_code": country_code, # <-- Передаем код страны
        "date": today 
    }
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data = response.json()
        
        events = []
        if isinstance(data, dict):
            events_data = data.get('events', data.get('data', {}))
            if isinstance(events_data, dict):
                for ev_id, ev_info in events_data.items():
                    events.append(ev_info)
            elif isinstance(events_data, list):
                events = events_data
        elif isinstance(data, list):
            events = data
            
        # Если опять пусто, присылаем ответ для дебага
        if not events:
            debug_text = str(data)[:300]
            bot.send_message(message.chat.id, f"🔍 Лига: {league_name}\nОтвет: `{debug_text}`", parse_mode='Markdown')
            
        return events
    except Exception as e:
        print(f"Ошибка в лиге {league_name}: {e}")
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
        bot.send_message(message.chat.id, "⏳ Начинаю сбор данных. Ищу матчи на сегодня...")
        
        leagues = get_all_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ Не удалось получить список лиг.")
            return

        all_events = []
        # Берем первые 3 лиги для теста
        for league in leagues[:3]: 
            league_id = league.get('id')
            league_name = league.get('name')
            country_code = league.get('country_code')
            
            if not league_id or not country_code: continue
            
            events = get_events_for_league(league_id, country_code, league_name, message)
            
            if events:
                # Берем по 5 матчей на лигу для теста
                for ev in events[:5]:
                    all_events.append({
                        "id": ev.get('id'),
                        "home": ev.get('home', 'Home'),
                        "away": ev.get('away', 'Away'),
                        "league": league_name
                    })
            time.sleep(1)

        if not all_events:
            bot.send_message(message.chat.id, "❌ Матчей на сегодня не найдено. Посмотри ответы API выше ⬆️")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей. Собираю коэффициенты...")
        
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
            bot.send_message(message.chat.id, "❌ Матчи нашел, но кэфы (opening odds) не спарсились.")
            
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
