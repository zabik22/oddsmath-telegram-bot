import os
import threading
from flask import Flask
import telebot
import requests
import time
from datetime import datetime, timedelta
import traceback

BOT_TOKEN = os.environ.get('BOT_TOKEN')
ODDS_API_KEY = os.environ.get('ODDS_API_KEY') # Ключ The Odds API

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# Нам больше не нужен OddsMath для вчерашнего дня, но оставим Flask для Render
@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)

# --- ФУНКЦИИ ДЛЯ THE ODDS API ---
def get_yesterday_scores():
    """Получает завершенные матчи за последние 3 дня (включая вчера)"""
    if not ODDS_API_KEY:
        return None, "Не задан ODDS_API_KEY"
    
    # Получаем список всех футбольных лиг, чтобы запросить по ним результаты
    url_sports = "https://api.the-odds-api.com/v4/sports"
    params_sports = {"apiKey": ODDS_API_KEY}
    
    try:
        resp = requests.get(url_sports, params=params_sports, timeout=10)
        resp.raise_for_status()
        sports = resp.json()
    except Exception as e:
        return None, f"Ошибка получения лиг: {e}"

    # Фильтруем только футбол
    soccer_keys = [s['key'] for s in sports if 'soccer' in s['key'].lower()]
    
    all_scores = []
    # Запрашиваем результаты по каждой лиге (days_from=3 включает вчера)
    for sport_key in soccer_keys:
        url_scores = f"https://api.the-odds-api.com/v4/sports/{sport_key}/scores"
        params_scores = {
            "apiKey": ODDS_API_KEY,
            "daysFrom": 3, # Важно: 1-3 дня
            "dateFormat": "iso"
        }
        try:
            resp = requests.get(url_scores, params=params_scores, timeout=10)
            if resp.status_code == 200:
                events = resp.json()
                for ev in events:
                    if ev.get('completed') and ev.get('scores'):
                        all_scores.append(ev)
        except Exception:
            continue
        time.sleep(0.1) # Пауза, чтобы не спамить
    
    return all_scores, None

def get_historical_odds(sport_key, event_id, commence_time):
    """Получает исторические кэфы для события (только для платных ключей)"""
    url = f"https://api.the-odds-api.com/v4/historical/sports/{sport_key}/events/{event_id}/odds"
    params = {
        "apiKey": ODDS_API_KEY,
        "regions": "eu", # Европейские букмекеры (Pinnacle, 1xBet и т.д.)
        "markets": "h2h", # 1X2
        "oddsFormat": "decimal",
        "dateFormat": "iso",
        "date": commence_time # Берем время начала матча (или чуть раньше)
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        if resp.status_code == 200:
            return resp.json()
        else:
            return None # Скорее всего, бесплатный тариф
    except Exception:
        return None

# --- ОСНОВНАЯ ЛОГИКА ---
def run_yesterday_parser(message):
    try:
        if not ODDS_API_KEY:
            bot.send_message(message.chat.id, "❌ Не задан ODDS_API_KEY. Добавь его в Render.")
            return

        # Вычисляем вчерашнюю дату по МСК
        msk_now = datetime.utcnow() + timedelta(hours=3)
        yesterday_dt = msk_now - timedelta(days=1)
        yesterday_str = yesterday_dt.strftime('%Y-%m-%d')
        
        bot.send_message(message.chat.id, f"⏳ Собираю результаты и кэфы за {yesterday_str}...")

        # 1. Получаем результаты
        scores, error = get_yesterday_scores()
        if error:
            bot.send_message(message.chat.id, f"❌ {error}")
            return
        
        if not scores:
            bot.send_message(message.chat.id, f"❌ Вчера ({yesterday_str}) не было завершенных матчей или API их не отдал.")
            return

        # Фильтруем только вчерашние (по дате commence_time)
        yesterday_events = []
        for ev in scores:
            try:
                # commence_time в ISO формате, парсим
                ev_time = datetime.fromisoformat(ev['commence_time'].replace('Z', '+00:00'))
                # Переводим в МСК для сравнения
                ev_time_msk = ev_time + timedelta(hours=3)
                if ev_time_msk.strftime('%Y-%m-%d') == yesterday_str:
                    yesterday_events.append(ev)
            except:
                continue
        
        if not yesterday_events:
            bot.send_message(message.chat.id, f"❌ За {yesterday_str} (МСК) завершенных матчей не найдено.")
            return

        bot.send_message(message.chat.id, f"✅ Найдено {len(yesterday_events)} матчей. Собираю кэфы...")

        # 2. Для каждого матча пытаемся получить исторические кэфы
        final_data = []
        for i, ev in enumerate(yesterday_events):
            # Обновляем статус
            if i % 5 == 0:
                try:
                    bot.edit_message_text(f"🔍 Собираю кэфы... {i+1}/{len(yesterday_events)}", 
                                          chat_id=message.chat.id, message_id=message.message_id + 1) # +1 т.к. это второе сообщение
                except:
                    pass

            # Формируем счет
            home_score = "?"
            away_score = "?"
            for s in ev.get('scores', []):
                if s['name'] == ev['home_team']:
                    home_score = s['score']
                elif s['name'] == ev['away_team']:
                    away_score = s['score']
            score_str = f"{home_score} - {away_score}"

            # Пытаемся получить кэфы
            odds_data = get_historical_odds(ev['sport_key'], ev['id'], ev['commence_time'])
            
            odds_str = "Кэфы недоступны (нужен платный тариф)"
            if odds_data and 'data' in odds_data:
                # Парсим кэфы из ответа
                try:
                    bookmakers = odds_data['data'].get('bookmakers', [])
                    if bookmakers:
                        # Берем первого букмекера для примера
                        bookie = bookmakers[0]
                        outcomes = bookie['markets'][0]['outcomes']
                        p1 = next((o['price'] for o in outcomes if o['name'] == ev['home_team']), '?')
                        x = next((o['price'] for o in outcomes if o['name'] == 'Draw'), '?')
                        p2 = next((o['price'] for o in outcomes if o['name'] == ev['away_team']), '?')
                        odds_str = f"П1: {p1} / X: {x} / П2: {p2} (от {bookie['title']})"
                except:
                    pass

            final_data.append({
                "league": ev.get('sport_title', 'Unknown'),
                "match": f"{ev['home_team']} vs {ev['away_team']}",
                "score": score_str,
                "odds": odds_str
            })
            time.sleep(0.3) # Пауза, чтобы не спамить API

        # 3. Отправка результата
        for item in final_data:
            msg = f"🏆 **{item['league']}**\n"
            msg += f"⚽ {item['match']}\n"
            msg += f"🏁 Счёт: **{item['score']}**\n"
            msg += f"📊 {item['odds']}\n"
            bot.send_message(message.chat.id, msg, parse_mode='Markdown')
            time.sleep(0.3)

    except Exception as e:
        error_text = traceback.format_exc()
        bot.send_message(message.chat.id, f"⚠️ ОШИБКА:\n\n`{error_text}`", parse_mode='Markdown')

@bot.message_handler(commands=['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Привет! Напиши /yesterday, чтобы получить результаты и кэфы за вчерашний день (The Odds API).")

@bot.message_handler(commands=['yesterday'])
def get_yesterday(message):
    threading.Thread(target=run_yesterday_parser, args=(message,)).start()

if __name__ == '__main__':
    threading.Thread(target=run_flask).start()
    bot.infinity_polling()
