import os
import threading
from flask import Flask
import telebot
import requests
import pandas as pd
import time
from datetime import datetime, timedelta
import traceback
import statistics

BOT_TOKEN = os.environ.get('BOT_TOKEN')
bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.oddsmath.com/",
    "Origin": "https://www.oddsmath.com"
}

# --- ПОЛНЫЙ СПИСОК ЛИГ (ОСТАВЛЯЕМ КАК ЕСТЬ) ---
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
    "England - Professional Development League", "India - Super League", 
    "Russia - 1st Division", "Russia - Premier League",
    "Qatar - Q League", "Kuwait - Premier League", "Cameroon - Elite One",
    "Georgia - Umaglesi Liga", "Czech Republic - FNL", "Turkey - Super League",
    "Poland - Division 1", "Cyprus - 1st Division",
    "Israel - Liga Leumit", "Italy - Serie A", "Denmark - Superliga",
    "Israel - Premier League", "Norway - Tippeligaen", "Poland - Ekstraklasa",
    "Portugal - Liga de Honra", "Romania - Superliga", "Israel - Liga Bet North / South",
    "Belgium - Beloften Pro League U21", "England - Premier League 2", "England - Premier League U21",
    "Hungary - NB 2", "Italy - Lega Pro", "Italy - Serie B",
    "Spain - Segunda Division", "England - Isthmian Premier League", "England - Ryman Division One",
    "Morocco - Botola Pro GNF 1", "Spain - Primera Division", "Portugal - Primeira Liga",
    "Ecuador - Serie A",
    "Brazil - Fares Lopes Cup", "Jamaica - Premier League", "Brazil - Campeonato Paulista U20",
    "Uruguay - Cup", "Bangladesh - Federation Cup", "Vietnam - V-League 2",
    "Italy - Primavera Cup", "AFC - Champions League", "Azerbaijan - Cup",
    "Turkey - Cup", "Iraq - Premier League", "Macedonia - Prva Liga", "Poland - Cup",
    "Netherlands - Eredivisie U19", "Serbia - Prva Liga", "Algeria - Ligue 2",
    "Uganda - Super League", "South Africa - Cup", "FIFA - World Cup Women",
    "International - Friendlies Women U20", "Bosnia-Herzegovina - Premier Liga",
    "Germany - DFB Cup", "Romania - Cup", "Netherlands - KNVB Beker Cup",
    "Egypt - League Cup", "Spain - Copa del Rey", "Switzerland - Cup",
    "Africa - CAF - Confederations Cup", "Denmark - DBU Pokalen",
    "England - League 1", "England - Premier League 2 - Cup",
    "International - Club Friendlies U21", "International - Premier League International Cup U23",
    "Wales - Welsh Division One", "England - Conference North",
    "England - League 2", "England - Northern Division One",
    "England - Northern Premier Division", "England - Southern Division One",
    "England - Southern Premier Division", "Northern Ireland - Premiership",
    "Scotland - Championship", "Italy - Cup", "San Marino - Campionato Sammarinese",
    "Oman - Professional League", "Kuwait - Division 1", "Saudi Arabia - Pro League",
    "United Arab Emirates - Premier League", "Qatar - Stars League", "Bahrain - Premier League",
    "Israel - Liga Alef North / South", "Slovenia - Prva Liga", "Hungary - NB 1",
    "Croatia - 1. HNL", "Egypt - 2nd Division", "Jordan - 1st Division",
    "Lebanon - Premier League", "El Salvador - Segunda Division",
    "CONCACAF - Championship Women", "Chile - Cup", "Chile - Primera B",
    "Trinidad and Tobago - TT Pro League", "Argentina - Cup", "Argentina - Primera B Nacional",
    "Nicaragua - Primera Division", "USA - Major League Soccer",
    "CONCACAF - Copa Centroamericana", "Honduras - Liga Nacional",
    "Guatemala - Liga Nacional", "Jordan - Shield Cup", "Sweden - Allsvenskan",
    "France - Championnat National", "AFC - Asian Cup Clubs", "Uzbekistan - PFL",
    "Wales - Welsh Division One", "England - Conference Premier", "England - FA Cup",
    "Ireland - Leinster Senior League", "Northern Ireland - Championship IFA",
    "Scotland - League Two", "Wales - Premier League", "Belgium - Beker van Belgie",
    "England - Championship", "Gibraltar - Premier Division", "Portugal - Liga 3",
    "Spain - Segunda Division B", "Netherlands - Eerste Divisie", "Switzerland - Challenge League",
    "Austria - Erste Liga", "Germany - Bundesliga", "Netherlands - Topklasse Saturday",
    "South Africa - Premier League", "Denmark - 1st Division", "Germany - Bundesliga 3",
    "Germany - Regionalliga North East", "Germany - Regionalliga West", "Austria - Bundesliga",
    "Belgium - 2nd Division", "France - Ligue 2", "Malta - Premier League",
    "Tanzania - Premier League", "South Africa - National First League", "Belarus - Cup",
    "Italy - Campionato Primavera", "Burkina Faso - Premier League", "Cyprus - 2nd Division",
    "Germany - Bundesliga 2", "Croatia - 2. HNL", "Croatia - 3. HNL",
    "Romania - Liga 3", "Thailand - Premier League", "Oman - First Division",
    "United Arab Emirates - Division 1", "Malaysia - Super League", "Australia - Championship",
    "Bangladesh - Premier League", "Japan - J League", "Argentina - Primera Division Reserves"
]

@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)

def escape_markdown(text):
    if not text:
        return ""
    return str(text).replace('_', ' ').replace('*', '').replace('`', '').replace('[', '').replace(']', '')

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
                    name = league_info.get('name', '')
                    if name in TARGET_LEAGUES:
                        all_leagues.append({"id": league_info.get('id'), "name": name})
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
    params = {"event_id": str(event_id), "cat_id": 0, "include_exchanges": 1, "language": "en", "country_code": "GB"}
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        return response.json()
    except Exception:
        return None

def convert_to_msk(utc_time_str):
    if not utc_time_str or ':' not in utc_time_str:
        return utc_time_str
    try:
        time_parts = utc_time_str.split(' ')
        time_only = time_parts[-1]
        h, m = map(int, time_only.split(':')[:2])
        dt = datetime(2000, 1, 1, h, m) + timedelta(hours=3)
        return dt.strftime('%H:%M')
    except:
        return utc_time_str

# --- ЛОГИКА АРХЕТИПОВ ПО ТВОИМ ПРАВИЛАМ ---
def get_archetype(bookies_list):
    """Вычисляет средние кэфы и определяет архетип по правилам"""
    p1_list, x_list, p2_list = [], [], []
    for b in bookies_list:
        try:
            if b['p1']: p1_list.append(float(b['p1']))
            if b['x']: x_list.append(float(b['x']))
            if b['p2']: p2_list.append(float(b['p2']))
        except:
            continue
    
    if not p1_list or not x_list or not p2_list:
        return None
    
    # Берем медиану (устойчивее к выбросам)
    avg_p1 = statistics.median(p1_list)
    avg_x = statistics.median(x_list)
    avg_p2 = statistics.median(p2_list)
    
    # Проверяем, что П1 в диапазоне 1.0 - 2.99
    if not (1.0 <= avg_p1 <= 2.99):
        return None
    
    # Округляем X и П2 до целых для сравнения
    r_x = round(avg_x)
    r_p2 = round(avg_p2)
    
    # Формируем архетип
    # Основной шаблон: П1 в диапазоне 1-2.99, а дальше смотрим на X и П2
    if r_x == r_p2:
        # Одинаковые (например, 3/3 или 5/5)
        return f"1-2.99 / {r_x} / {r_p2} (Равные)"
    elif r_x < r_p2:
        # Ничья меньше аутсайдера
        return f"1-2.99 / {r_x} / {r_p2} (Ничья < Аутсайдер)"
    else:
        # Аутсайдер меньше ничьей
        return f"1-2.99 / {r_x} / {r_p2} (Аутсайдер < Ничья)"

def run_archetype_parser(message):
    try:
        msk_now = datetime.utcnow() + timedelta(hours=3)
        today_str = msk_now.strftime('%Y-%m-%d')
        
        bot.send_message(message.chat.id, f"⏳ Группирую матчи по архетипам (1.0-2.99) на {today_str}...")
        
        leagues = get_filtered_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ В списке нужных лиг сегодня нет матчей.")
            return

        total_leagues = len(leagues)
        status_msg = bot.send_message(message.chat.id, f"🔍 Проверяю {total_leagues} лиг...")
        
        all_events = []
        seen_event_ids = set()
        
        for idx, league in enumerate(leagues):
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            
            if idx % 5 == 0:
                try:
                    bot.edit_message_text(f"🔍 Проверяю лиги... {idx}/{total_leagues}", chat_id=message.chat.id, message_id=status_msg.message_id)
                except: pass
            
            events = get_events_for_league(league_id, "GB")
            if events:
                for ev in events:
                    event_id = ev.get('id') or ev.get('event_id')
                    if not event_id: continue
                    if event_id in seen_event_ids: continue
                    seen_event_ids.add(event_id)
                    
                    ev_time_raw = ev.get('time') or ev.get('_group_time') or ''
                    ev_time_msk = convert_to_msk(ev_time_raw)
                    
                    if today_str in str(ev_time_raw) or today_str in str(ev_time_msk):
                        all_events.append({
                            "id": event_id, "league": league_name, 
                            "home": ev.get('hometeam_name') or ev.get('home') or 'Home',
                            "away": ev.get('awayteam_name') or ev.get('away') or 'Away',
                            "time": ev_time_msk
                        })
            time.sleep(0.1)

        try: bot.delete_message(message.chat.id, status_msg.message_id)
        except: pass

        if not all_events:
            bot.send_message(message.chat.id, f"❌ Матчей на {today_str} не найдено.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей. Считаю архетипы...")
        
        archetype_groups = {}
        
        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])
            if not odds_data or 'data' not in odds_data:
                continue
                
            bookies = odds_data['data']
            bookies_list = []
            seen_bookies = set()
            
            if isinstance(bookies, dict):
                for bookie_key, bookie in bookies.items():
                    try:
                        name = bookie.get('name') or bookie_key
                        if name in seen_bookies: continue
                        seen_bookies.add(name)
                        opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                        if not opening: continue
                        bookies_list.append({"bookie": name, "p1": opening.get('1'), "x": opening.get('X'), "p2": opening.get('2')})
                    except: continue
            elif isinstance(bookies, list):
                for bookie in bookies:
                    try:
                        name = bookie.get('name', 'Unknown')
                        if name in seen_bookies: continue
                        seen_bookies.add(name)
                        opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                        if not opening: continue
                        bookies_list.append({"bookie": name, "p1": opening.get('1'), "x": opening.get('X'), "p2": opening.get('2')})
                    except: continue
            
            if not bookies_list:
                continue

            archetype = get_archetype(bookies_list)
            if not archetype:
                continue

            if archetype not in archetype_groups:
                archetype_groups[archetype] = []
            
            archetype_groups[archetype].append({
                "league": escape_markdown(ev['league']),
                "match": f"{escape_markdown(ev['home'])} vs {escape_markdown(ev['away'])}",
                "time": ev['time']
            })
            time.sleep(0.2)

        if not archetype_groups:
            bot.send_message(message.chat.id, "❌ Не удалось сформировать архетипы (возможно, мало данных).")
            return

        # Сортируем архетипы по количеству матчей (по убыванию)
        sorted_archetypes = dict(sorted(archetype_groups.items(), key=lambda item: len(item[1]), reverse=True))

        bot.send_message(message.chat.id, f"📊 Найдено {len(sorted_archetypes)} архетипов. Вот они (от самых популярных):")

        for archetype, matches in sorted_archetypes.items():
            msg = f"🎯 **{archetype}** ({len(matches)} матчей)\n\n"
            for m in matches:
                msg += f"⚽ {m['match']} — {m['league']} ({m['time']} МСК)\n"
            
            if len(msg) > 4000:
                for j in range(0, len(msg), 4000):
                    bot.send_message(message.chat.id, msg[j:j+4000], parse_mode='Markdown')
            else:
                bot.send_message(message.chat.id, msg, parse_mode='Markdown')
            time.sleep(0.5)

    except Exception as e:
        error_text = traceback.format_exc()
        bot.send_message(message.chat.id, f"⚠️ ОШИБКА:\n\n`{error_text}`", parse_mode='Markdown')

@bot.message_handler(commands=['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Привет! Используй команды:\n/live — лайв\n/get_odds — все матчи\n/finished — завершенные (из базы)\n/archetypes — группировка матчей по архетипам")

@bot.message_handler(commands=['get_odds'])
def get_odds(message):
    threading.Thread(target=run_parser, args=(message, "all")).start()

@bot.message_handler(commands=['live'])
def get_live(message):
    threading.Thread(target=run_parser, args=(message, "live")).start()

@bot.message_handler(commands=['archetypes'])
def get_archetypes(message):
    threading.Thread(target=run_archetype_parser, args=(message,)).start()

if __name__ == '__main__':
    threading.Thread(target=run_flask).start()
    bot.infinity_polling()
