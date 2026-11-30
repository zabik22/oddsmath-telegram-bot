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

# --- СПИСОК НУЖНЫХ ЛИГ (ИЗ ТВОИХ СКРИНШОТОВ) ---
TARGET_LEAGUES = [
    "Chile - Primera Division", "Guatemala - Liga Nacional Women", "Guatemala - Primera Division",
    "Bolivia - Primera Division", "Brazil - Serie A", "Chile - Segunda Division",
    "Costa Rica - Liga de Ascenso", "Venezuela - Primera Division", "Argentina - Torneo Federal A",
    "Paraguay - Primera Division", "International - Friendlies Women", "Argentina - Liga Profesional",
    "Colombia - Liga Postobon", "Mexico - Primera Division", "Indonesia - Super League",
    "UEFA - European Championship U19 Women", "Myanmar - National League", "Georgia - Pirveli Liga",
    "Kenya - Premier League", "Ukraine - First League", "Ethiopia - Premier League",
    "India - I-League", "Armenia - Premier League", "Ukraine - Premier League",
    "Iran - Division 1", "Kosovo - Superliga", "Montenegro - First League",
    "Thailand - Division 1", "Saudi Arabia - Division 1", "Bulgaria - B PFG",
    "FIFA - World Cup U17", "Romania - Liga 2", "Iran - Pro League",
    "Algeria - Ligue 1", "Greece - Super League 2", "Serbia - Super Liga",
    "Tunisia - League 2", "International - Friendlies Women U23", "Bulgaria - A PFG",
    "England - Professional Development League", "India - Super League", "Russia - 1st Division",
    "Qatar - Q League", "Kuwait - Premier League", "Cameroon - Elite One",
    "Georgia - Umaglesi Liga", "Czech Republic - FNL", "Turkey - Super League",
    "Poland - Division 1", "Russia - Premier League", "Cyprus - 1st Division",
    "Israel - Liga Leumit", "Italy - Serie A", "Denmark - Superliga",
    "Israel - Premier League", "Norway - Tippeligaen", "Poland - Ekstraklasa",
    "Portugal - Liga de Honra", "Romania - Superliga", "Israel - Liga Bet North / South",
    "Belgium - Beloften Pro League U21", "England - Premier League 2", "England - Premier League U21",
    "Hungary - NB 2", "Italy - Lega Pro", "Italy - Serie B",
    "Spain - Segunda Division", "England - Isthmian Premier League", "England - Ryman Division One",
    "Morocco - Botola Pro GNF 1", "Spain - Primera Division", "Portugal - Primeira Liga",
    "Ecuador - Serie A"
]

@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)

def get_filtered_leagues():
    url = "https://www.oddsmath.com/api/v1/menu-leagues.json/"
    params = {"language": "en"}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        data = response.json()
        all_leagues = []
        for country_id, country_data in data.items():
            if 'leagues' in country_data and isinstance(country_data['leagues'], dict):
                for league_id, league_info in country_data['leagues'].items():
                    name = league_info.get('name')
                    # Оставляем только те лиги, которые есть в нашем списке
                    if name in TARGET_LEAGUES:
                        all_leagues.append({
                            "id": league_info.get('id'),
                            "name": name
                        })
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

def run_parser(message):
    try:
        # Берем сегодняшнюю дату по Москве
        msk_now = datetime.utcnow() + timedelta(hours=3)
        today_str = msk_now.strftime('%Y-%m-%d')
        
        bot.send_message(message.chat.id, f"⏳ Начинаю сбор данных на {today_str} (МСК). Проверяю только нужные лиги...")
        
        # Получаем только отфильтрованные лиги
        leagues = get_filtered_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ В списке нужных лиг сегодня нет матчей (или названия не совпали).")
            return

        total_leagues = len(leagues)
        status_msg = bot.send_message(message.chat.id, f"🔍 Проверяю {total_leagues} лиг из списка...")
        
        all_events = []
        for idx, league in enumerate(leagues):
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            
            if idx % 5 == 0:
                try:
                    bot.edit_message_text(f"🔍 Проверяю лиги... {idx}/{total_leagues} ({league_name})", 
                                          chat_id=message.chat.id, message_id=status_msg.message_id)
                except:
                    pass
            
            events = get_events_for_league(league_id, "GB")
            if events:
                for ev in events:
                    event_id = ev.get('id') or ev.get('event_id')
                    if not event_id: continue
                    
                    ev_time = ev.get('time') or ev.get('_group_time') or ''
                    if today_str in str(ev_time):
                        all_events.append({
                            "id": event_id,
                            "league": league_name,
                            "home": ev.get('hometeam_name') or ev.get('home') or 'Home',
                            "away": ev.get('awayteam_name') or ev.get('away') or 'Away',
                            "time": ev_time
                        })
            time.sleep(0.1)

        try:
            bot.delete_message(message.chat.id, status_msg.message_id)
        except:
            pass

        if not all_events:
            bot.send_message(message.chat.id, f"❌ Матчей на {today_str} в выбранных лигах не найдено.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей. Собираю коэффициенты...")
        
        grouped_data = {}
        
        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])
            if not odds_data or 'data' not in odds_data:
                continue
                
            bookies = odds_data['data']
            league_name = ev['league']
            match_name = f"{ev['home']} vs {ev['away']}"
            match_time = ev['time']
            
            if league_name not in grouped_data:
                grouped_data[league_name] = []
            
            match_odds = []
            if isinstance(bookies, dict):
                for bookie_key, bookie in bookies.items():
                    try:
                        opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                        live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                        if not opening: continue
                        match_odds.append({
                            "bookie": bookie.get('name') or bookie_key,
                            "p1": opening.get('1'),
                            "x": opening.get('X'),
                            "p2": opening.get('2'),
                            "t_p1": live.get('1'),
                            "t_x": live.get('X'),
                            "t_p2": live.get('2')
                        })
                    except: continue
            elif isinstance(bookies, list):
                for bookie in bookies:
                    try:
                        opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                        live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                        if not opening: continue
                        match_odds.append({
                            "bookie": bookie.get('name', 'Unknown'),
                            "p1": opening.get('1'),
                            "x": opening.get('X'),
                            "p2": opening.get('2'),
                            "t_p1": live.get('1'),
                            "t_x": live.get('X'),
                            "t_p2": live.get('2')
                        })
                    except: continue
            
            if match_odds:
                grouped_data[league_name].append({
                    "match": match_name,
                    "time": match_time,
                    "odds": match_odds
                })
            time.sleep(0.2)

        if not grouped_data:
            bot.send_message(message.chat.id, "❌ Кэфы не спарсились.")
            return

        # --- ОТПРАВКА В ТЕЛЕГРАМ ---
        for league_name, matches in grouped_data.items():
            msg = f"🏆 **{league_name}**\n\n"
            for m in matches:
                msg += f"⚽ {m['match']} ({m['time']})\n"
                for o in m['odds'][:3]:
                    msg += f"  • {o['bookie']}: {o['p1']} / {o['x']} / {o['p2']}\n"
                msg += "\n"
            
            if len(msg) > 4000:
                for i in range(0, len(msg), 4000):
                    bot.send_message(message.chat.id, msg[i:i+4000], parse_mode='Markdown')
            else:
                bot.send_message(message.chat.id, msg, parse_mode='Markdown')
            time.sleep(0.5)

        # --- EXCEL ФАЙЛ ---
        final_data = []
        for league_name, matches in grouped_data.items():
            for m in matches:
                for o in m['odds']:
                    final_data.append({
                        "Лига": league_name,
                        "Время": m['time'],
                        "Матч": m['match'],
                        "Букмекер": o['bookie'],
                        "Открытие П1": o['p1'],
                        "Открытие X": o['x'],
                        "Открытие П2": o['p2'],
                        "Текущий П1": o['t_p1'],
                        "Текущий X": o['t_x'],
                        "Текущий П2": o['t_p2']
                    })
        
        if final_data:
            df = pd.DataFrame(final_data)
            df = df.sort_values(by=["Время", "Лига"])
            filename = f"Кэфы_1X2_{today_str}.xlsx"
            df.to_excel(filename, index=False)
            with open(filename, 'rb') as file:
                bot.send_document(message.chat.id, file, caption="📊 Excel-файл со всеми кэфами")
            os.remove(filename)

    except Exception as e:
        error_text = traceback.format_exc()
        bot.send_message(message.chat.id, f"⚠️ ОШИБКА:\n\n`{error_text}`", parse_mode='Markdown')

@bot.message_handler(commands=['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Привет! Напиши /get_odds для сбора коэффициентов.")

@bot.message_handler(commands=['get_odds'])
def get_odds(message):
    threading.Thread(target=run_parser, args=(message,)).start()

if __name__ == '__main__':
    threading.Thread(target=run_flask).start()
    bot.infinity_polling()
