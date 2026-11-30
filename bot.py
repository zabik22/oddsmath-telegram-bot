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

# --- ИСПРАВЛЕННАЯ ФУНКЦИЯ ПОИСКА МАТЧЕЙ ---
def find_events_recursively(obj, events_list):
    """Ищет матчи, проверяя наличие ID и названий команд."""
    if isinstance(obj, dict):
        # Проверяем, что это именно матч (есть ID и есть поле home/team1)
        has_id = 'id' in obj or 'event_id' in obj
        has_teams = 'home' in obj or 'team1' in obj or 'home_name' in obj
        
        if has_id and has_teams:
            events_list.append(obj)
        else:
            # Если это просто группа (например, по дате), лезем внутрь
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
        bot.send_message(message.chat.id, "⏳ Начинаю сбор данных. Ищу актуальные матчи...")
        
        leagues = get_all_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ Не удалось получить список лиг.")
            return

        all_events = []
        for league in leagues[:10]: # Берем первые 10 лиг
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            
            events = get_events_for_league(league_id, "GB")
            if events:
                for ev in events[:2]: # Берем по 2 матча
                    event_id = ev.get('id') or ev.get('event_id')
                    if not event_id: continue
                    
                    # Извлекаем названия команд, поддерживая разные варианты
                    home = ev.get('home') or ev.get('team1') or ev.get('home_name') or 'Home'
                    away = ev.get('away') or ev.get('team2') or ev.get('away_name') or 'Away'
                    
                    all_events.append({
                        "id": event_id,
                        "home": home,
                        "away": away,
                        "league": league_name
                    })
            time.sleep(0.3)

        if not all_events:
            bot.send_message(message.chat.id, "❌ Актуальных матчей сейчас не найдено.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей. Собираю коэффициенты...")
        
        final_data = []
        
        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])
            
            # Дебаг для первого матча
            if i == 0 and (not odds_data or 'data' not in odds_data or not odds_data['data']):
                debug_text = json.dumps(odds_data, indent=2)[:600]
                ev_json = json.dumps(ev, indent=2, ensure_ascii=False)
                bot.send_message(message.chat.id, f"🔍 Дебаг для {ev['home']}\n\nМатч: `{ev_json}`\n\nОтвет API: `{debug_text}`", parse_mode='Markdown')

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
