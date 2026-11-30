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
    except Exception:
        return []

def find_events_recursively(obj, events_list):
    if isinstance(obj, dict):
        has_id = 'id' in obj or 'event_id' in obj
        if has_id:
            val = obj.get('id') or obj.get('event_id')
            if isinstance(val, int) or (isinstance(val, str) and '-' not in val):
                events_list.append(obj)
                return
        for value in obj.values():
            find_events_recursively(value, events_list)
    elif isinstance(obj, list):
        for item in obj:
            find_events_recursively(item, events_list)

def get_events_for_league(league_id, country_code):
    url = "https://www.oddsmath.com/api/v1/events-by-league.json/"
    params = {"language": "en", "league_id": league_id, "country_code": country_code}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data = response.json()
        events = []
        if isinstance(data, dict) and 'data' in data:
            find_events_recursively(data['data'], events)
        return events
    except Exception:
        return []

def get_odds_details_for_event(event_id):
    url = "https://www.oddsmath.com/api/v1/live-odds.json/"
    params = {
        "event_id": str(event_id),
        "cat_id": 0,
        "include_exchanges": 1,
        "language": "en",
        "country_code": "GB"
    }
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        return response.json()
    except Exception:
        return None

def run_parser(message):
    try:
        bot.send_message(message.chat.id, "⏳ Начинаю сбор данных...")
        leagues = get_all_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ Не удалось получить список лиг.")
            return

        # --- ФИЛЬТР ПО ДАТЕ ---
        # Получаем сегодняшнюю дату в формате YYYY-MM-DD
        today_str = datetime.now().strftime('%Y-%m-%d')
        today_dt = datetime.now().date()

        all_events = []
        # Берем первые 15 лиг для теста (чтобы быстрее)
        for league in leagues[:15]:
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            events = get_events_for_league(league_id, "GB")
            if events:
                for ev in events:
                    event_id = ev.get('id') or ev.get('event_id')
                    if not event_id: continue
                    
                    # Извлекаем время матча (поле 'time' или 'date')
                    ev_time_str = ev.get('time') or ev.get('date') or ev.get('start_time')
                    if not ev_time_str:
                        continue
                    
                    # Проверяем, что матч на сегодня
                    # Если время в формате '2026-11-30 20:00:00' или '2026-11-30'
                    if today_str in str(ev_time_str):
                        all_events.append({
                            "id": event_id,
                            "league": league_name,
                            "home": ev.get('hometeam_name') or ev.get('home') or 'Home',
                            "away": ev.get('awayteam_name') or ev.get('away') or 'Away',
                            "time": ev_time_str
                        })
            time.sleep(0.3)

        if not all_events:
            bot.send_message(message.chat.id, f"❌ Матчей на {today_str} не найдено. Возможно, на сегодня нет игр в выбранных лигах.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей на сегодня. Собираю коэффициенты...")
        final_data = []

        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])

            if odds_data and 'data' in odds_data:
                bookies = odds_data['data']
                if isinstance(bookies, dict):
                    bookies = list(bookies.values())
                for bookie in bookies:
                    try:
                        opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                        live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                        
                        if not opening or not isinstance(opening, dict): continue

                        final_data.append({
                            "Лига": ev['league'],
                            "Время": ev['time'],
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
            time.sleep(0.2)

        if final_data:
            df = pd.DataFrame(final_data)
            # Сортируем по времени и лиге
            df = df.sort_values(by=["Время", "Лига"])
            filename = f"Кэфы_1X2_{datetime.now().strftime('%d_%m_%Y_%H_%M')}.xlsx"
            df.to_excel(filename, index=False)
            with open(filename, 'rb') as file:
                bot.send_document(message.chat.id, file, caption=f"✅ Сбор завершен! Матчи на {today_str}")
            os.remove(filename)
        else:
            bot.send_message(message.chat.id, "❌ Кэфы не спарсились (матчи были, но данные пустые).")
            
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
