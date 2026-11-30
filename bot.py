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
                        "event_count": league_info.get('event_count', 0) # берем количество матчей
                    })
        # Сортируем по количеству матчей (сначала самые популярные)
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

def run_parser(message):
    try:
        msk_now = datetime.utcnow() + timedelta(hours=3)
        today_str = msk_now.strftime('%Y-%m-%d')
        
        bot.send_message(message.chat.id, f"⏳ Начинаю сбор данных на {today_str} (МСК). Это займет пару минут...")
        leagues = get_all_leagues()
        if not leagues:
            bot.send_message(message.chat.id, "❌ Не удалось получить список лиг.")
            return

        # Берем ТОП-50 лиг по количеству матчей (самые популярные)
        top_leagues = leagues[:50]
        
        status_msg = bot.send_message(message.chat.id, f"🔍 Проверяю {len(top_leagues)} популярных лиг...")
        
        all_events = []
        for idx, league in enumerate(top_leagues):
            league_id = league.get('id')
            league_name = league.get('name')
            if not league_id: continue
            
            # Обновляем статус каждые 10 лиг
            if idx % 10 == 0:
                try:
                    bot.edit_message_text(f"🔍 Проверяю лиги... {idx}/{len(top_leagues)} ({league_name})", 
                                          chat_id=message.chat.id, message_id=status_msg.message_id)
                except:
                    pass
            
            events = get_events_for_league(league_id, "GB")
            if events:
                for ev in events:
                    event_id = ev.get('id') or ev.get('event_id')
                    if not event_id: continue
                    
                    ev_time = ev.get('time') or ev.get('_group_time') or ''
                    
                    # Проверяем, что дата матча сегодня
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
            bot.send_message(message.chat.id, f"❌ Матчей на {today_str} не найдено в топ-50 лигах.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(all_events)} матчей на сегодня. Собираю коэффициенты...")
        final_data = []

        for i, ev in enumerate(all_events):
            odds_data = get_odds_details_for_event(ev['id'])

            if odds_data and 'data' in odds_data:
                bookies = odds_data['data']
                
                if isinstance(bookies, list):
                    for bookie in bookies:
                        try:
                            opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                            live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                            if not opening: continue
                            
                            final_data.append({
                                "Лига": ev['league'],
                                "Время (МСК)": ev['time'],
                                "Матч": f"{ev['home']} vs {ev['away']}",
                                "Букмекер": bookie.get('name', 'Unknown'),
                                "Открытие П1": opening.get('1'),
                                "Открытие X": opening.get('X'),
                                "Открытие П2": opening.get('2'),
                                "Текущий П1": live.get('1'),
                                "Текущий X": live.get('X'),
                                "Текущий П2": live.get('2')
                            })
                        except: continue
                
                elif isinstance(bookies, dict):
                    for bookie_key, bookie in bookies.items():
                        try:
                            opening = bookie.get('opening') or bookie.get('opening_odds') or bookie.get('history', [{}])[-1]
                            live = bookie.get('live') or bookie.get('odds') or bookie.get('live_odds', {})
                            if not opening: continue
                            
                            final_data.append({
                                "Лига": ev['league'],
                                "Время (МСК)": ev['time'],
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
            time.sleep(0.1)

        if final_data:
            df = pd.DataFrame(final_data)
            df = df.sort_values(by=["Время (МСК)", "Лига"])
            filename = f"Кэфы_1X2_{today_str}.xlsx"
            df.to_excel(filename, index=False)
            with open(filename, 'rb') as file:
                bot.send_document(message.chat.id, file, caption=f"✅ Сбор завершен! Матчи на {today_str} (МСК)")
            os.remove(filename)
        else:
            bot.send_message(message.chat.id, "❌ Кэфы не спарсились. Возможно, API не отдает opening odds.")
            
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
