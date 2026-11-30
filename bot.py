import os
import threading
from flask import Flask
import telebot
import requests
import pandas as pd
import time
from datetime import datetime, timedelta
import traceback
import re

BOT_TOKEN = os.environ.get('BOT_TOKEN')
ODDS_API_KEY = os.environ.get('ODDS_API_KEY') # Ключ The Odds API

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

# --- 1. ПОЛУЧАЕМ МАТЧИ ИЗ THE ODDS API ---
def get_todays_events_from_odds_api():
    if not ODDS_API_KEY:
        return None, "Не задан ODDS_API_KEY в переменных окружения Render"
    
    # Берем популярные футбольные лиги (можно расширить)
    sport_keys = [
        "soccer_epl", "soccer_spain_la_liga", "soccer_italy_serie_a",
        "soccer_germany_bundesliga", "soccer_france_ligue_one",
        "soccer_uefa_champs_league", "soccer_uefa_europa_league"
    ]
    
    today_str = datetime.utcnow().strftime('%Y-%m-%d')
    all_api_events = []
    
    for sport in sport_keys:
        url = f"https://api.the-odds-api.com/v4/sports/{sport}/events"
        params = {
            "apiKey": ODDS_API_KEY,
            "dateFormat": "iso",
            "commenceTimeFrom": f"{today_str}T00:00:00Z",
            "commenceTimeTo": f"{today_str}T23:59:59Z"
        }
        try:
            response = requests.get(url, params=params, timeout=10)
            if response.status_code == 200:
                events = response.json()
                for ev in events:
                    all_api_events.append({
                        "home": ev.get('home_team', ''),
                        "away": ev.get('away_team', ''),
                        "commence_time": ev.get('commence_time', ''),
                        "sport": sport
                    })
        except Exception:
            continue
        time.sleep(0.2)
    
    return all_api_events, None

# --- 2. ИЩЕМ ЭТИ МАТЧИ В ODDSMATH ---
def normalize_name(name):
    """Приводим названия к нижнему регистру и убираем лишнее для сравнения"""
    if not name:
        return ""
    name = name.lower()
    # Убираем общие слова, которые могут отличаться
    name = re.sub(r'\b(fc|cf|sc|ac|afc|united|city|town|club)\b', '', name)
    name = re.sub(r'[^a-z0-9\s]', '', name)
    return name.strip()

def find_event_in_oddsmath(home_team, away_team, oddsmath_leagues):
    """Ищет матч в OddsMath по названиям команд"""
    home_norm = normalize_name(home_team)
    away_norm = normalize_name(away_team)
    
    # Проходим по первым 50 лигам (можно увеличить)
    for league in oddsmath_leagues[:50]:
        league_id = league.get('id')
        if not league_id:
            continue
        
        events = get_events_for_league(league_id, "GB")
        for ev in events:
            ev_home = normalize_name(ev.get('hometeam_name', ''))
            ev_away = normalize_name(ev.get('awayteam_name', ''))
            
            # Проверяем совпадение (хотя бы одно слово)
            home_match = home_norm in ev_home or ev_home in home_norm
            away_match = away_norm in ev_away or ev_away in away_norm
            
            if home_match and away_match:
                return {
                    "id": ev.get('id') or ev.get('event_id'),
                    "league": league.get('name'),
                    "home": ev.get('hometeam_name'),
                    "away": ev.get('awayteam_name'),
                    "time": ev.get('time') or ev.get('_group_time') or 'Неизвестно'
                }
        time.sleep(0.1)
    
    return None

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ИЗ СТАРОГО КОДА ---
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
                        "name": league_info.get('name'),
                        "event_count": league_info.get('event_count', 0)
                    })
        all_leagues.sort(key=lambda x: x['event_count'], reverse=True)
        return all_leagues
    except Exception:
        return []

def find_events_recursively(obj, events_list, current_group_time=None):
    if isinstance(obj, dict):
        if 'time' in obj and 'events' in obj:
            current_group_time = obj['time']
        has_id = 'id' in obj or 'event_id' in obj
        if has_id:
            val = obj.get('id') or obj.get('event_id')
            if isinstance(val, int) or (isinstance(val, str) and '-' not in val):
                if 'time' not in obj and current_group_time:
                    obj['_group_time'] = current_group_time
                events_list.append(obj)
                return
        for value in obj.values():
            find_events_recursively(value, events_list, current_group_time)
    elif isinstance(obj, list):
        for item in obj:
            find_events_recursively(item, events_list, current_group_time)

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

# --- ОСНОВНАЯ ЛОГИКА ---
def run_parser(message):
    try:
        if not ODDS_API_KEY:
            bot.send_message(message.chat.id, "❌ Не задан ODDS_API_KEY. Добавь его в переменные окружения Render.")
            return
        
        bot.send_message(message.chat.id, "⏳ Шаг 1: Получаю матчи на сегодня из The Odds API...")
        api_events, error = get_todays_events_from_odds_api()
        
        if error:
            bot.send_message(message.chat.id, f"❌ Ошибка The Odds API: {error}")
            return
        
        if not api_events:
            bot.send_message(message.chat.id, "❌ The Odds API не вернул матчей на сегодня. Возможно, нет игр в выбранных лигах.")
            return
        
        bot.send_message(message.chat.id, f"✅ The Odds API: {len(api_events)} матчей на сегодня. Ищу их в OddsMath...")
        
        # Получаем лиги OddsMath
        bot.send_message(message.chat.id, "⏳ Шаг 2: Загружаю лиги OddsMath...")
        oddsmath_leagues = get_all_leagues()
        
        if not oddsmath_leagues:
            bot.send_message(message.chat.id, "❌ Не удалось загрузить лиги OddsMath.")
            return
        
        # Ищем каждый матч в OddsMath
        matched_events = []
        status_msg = bot.send_message(message.chat.id, "🔍 Ищу совпадения...")
        
        for idx, api_ev in enumerate(api_events):
            if idx % 3 == 0:
                try:
                    bot.edit_message_text(f"🔍 Ищу: {api_ev['home']} vs {api_ev['away']} ({idx+1}/{len(api_events)})",
                                          chat_id=message.chat.id, message_id=status_msg.message_id)
                except:
                    pass
            
            found = find_event_in_oddsmath(api_ev['home'], api_ev['away'], oddsmath_leagues)
            if found:
                matched_events.append(found)
        
        try:
            bot.delete_message(message.chat.id, status_msg.message_id)
        except:
            pass
        
        if not matched_events:
            bot.send_message(message.chat.id, "❌ Не удалось найти совпадения в OddsMath. Возможно, названия команд сильно отличаются.")
            return
        
        bot.send_message(message.chat.id, f"✅ Найдено {len(matched_events)} совпадений. Собираю коэффициенты...")
        
        # Собираем кэфы
        final_data = []
        for ev in matched_events:
            odds_data = get_odds_details_for_event(ev['id'])
            
            if odds_data and 'data' in odds_data:
                bookies = odds_data['data']
                if isinstance(bookies, dict):
                    for bookie_key, bookie in bookies.items():
                        try:
                            opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                            live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                            if not opening: continue
                            
                            final_data.append({
                                "Лига": ev['league'],
                                "Время": ev['time'],
                                "Матч": f"{ev['home']} vs {ev['away']}",
                                "Букмекер": bookie.get('name') or bookie_key,
                                "Открытие П1": opening.get('1'),
                                "Открытие X": opening.get('X'),
                                "Открытие П2": opening.get('2'),
                                "Текущий П1": live.get('1'),
                                "Текущий X": live.get('X'),
                                "Текущий П2": live.get('2')
                            })
                        except: continue
            time.sleep(0.2)
        
        if final_data:
            df = pd.DataFrame(final_data)
            df = df.sort_values(by=["Время", "Лига"])
            today_str = datetime.utcnow().strftime('%Y-%m-%d')
            filename = f"Кэфы_Гибрид_{today_str}.xlsx"
            df.to_excel(filename, index=False)
            with open(filename, 'rb') as file:
                bot.send_document(message.chat.id, file, caption=f"✅ Сбор завершен! Матчи на {today_str}")
            os.remove(filename)
        else:
            bot.send_message(message.chat.id, "❌ Матчи нашли, но кэфы не спарсились.")
            
    except Exception as e:
        error_text = traceback.format_exc()
        bot.send_message(message.chat.id, f"⚠️ ОШИБКА:\n\n`{error_text}`", parse_mode='Markdown')

@bot.message_handler(commands=['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Привет! Напиши /get_odds для гибридного сбора (The Odds API + OddsMath).")

@bot.message_handler(commands=['get_odds'])
def get_odds(message):
    threading.Thread(target=run_parser, args=(message,)).start()

if __name__ == '__main__':
    threading.Thread(target=run_flask).start()
    bot.infinity_polling()
