import os
import requests
import time
import urllib3
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==============================================================================
# АРХИТЕКТУРНЫЙ БЛОК: ИНИЦИАЛИЗАЦИЯ ОКРУЖЕНИЯ
# ------------------------------------------------------------------------------
# АНАЛИТИКА: Использование dotenv реализует методологию 12-Factor App 
# (Конфигурация через переменные среды). Это обеспечивает изоляцию секретов 
# от бизнес-логики (Security by Design). Алгоритм готов к контейнеризации (Docker).
# ==============================================================================
load_dotenv()

TINKOFF_TOKEN = os.getenv("TINKOFF_TOKEN")
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
TG_CHAT_ID = os.getenv("TG_CHAT_ID")

if not TINKOFF_TOKEN or not TG_BOT_TOKEN or not TG_CHAT_ID:
    raise ValueError("КРИТИЧЕСКАЯ ОШИБКА: Проверь наличие файла .env и всех ключей в нем!")

# ==============================================================================
# МАТРИЦА РИСК-МЕНЕДЖМЕНТА
# ------------------------------------------------------------------------------
# АНАЛИТИКА: Целевые веса (Target Weights). Алгоритм использует эту матрицу 
# для вычисления дельты (weight_diff), чтобы минимизировать дисперсию портфеля
# и ребалансировать активы, продавая переоцененные и покупая недооцененные.
# ==============================================================================
TARGET_ALLOCATION = {
    'SBER': 25.0,  # Высокая бета (двигатель роста)
    'LKOH': 20.0,  # Дивидендный якорь
    'YDEX': 15.0,  # Технологический сектор (волатильность)
    'TGLD': 15.0,  # Хедж от инфляции (обратная корреляция с рынком)
    'LQDT': 25.0   # Безрисковая ликвидность (сухой порох для просадок)
}

# ==============================================================================
# БЛОК ИНТЕГРАЦИИ (TELEGRAM)
# ==============================================================================
def send_telegram_message(text):
    """
    Отправка метрик по API Telegram.
    АНАЛИТИКА: Изолированный I/O модуль. Используется timeout=10 для предотвращения
    Deadlock-ситуаций (зависания потока выполнения), если сервер TG не отвечает.
    """
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TG_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        print("✅ Отчет успешно отправлен в Telegram!")
    except Exception as e:
        print(f"❌ Ошибка сетевого уровня (Telegram API): {e}")

def format_tg_report(portfolio_data, total_value, total_profit):
    """
    Форматирование данных (Presentation Layer).
    АНАЛИТИКА: Парсинг raw-данных в mobile-friendly формат. 
    Используется строгая типизация вывода (F-strings с ограничителями знаков).
    """
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    report = f"📊 <b>Сводка портфеля на {now}</b>\n\n"
    
    for item in portfolio_data:
        status_emoji = "🟢" if item['profit_pct'] > 0 else "🔴"
        name = item['name'].replace('<', '').replace('>', '') # XSS/HTML защита
        
        report += f"<b>{item['ticker']}</b> ({name})\n"
        report += f"├ Доля: {item['weight']:.1f}% <i>(Цель: {item['target']:.1f}%)</i>\n"
        report += f"├ Рост: {status_emoji} {item['profit_pct']:+.1f}%\n"
        report += f"└ <b>Сигнал:</b> {item['decision']}\n\n"
    
    total_emoji = "🟢" if total_profit > 0 else "🔴"
    report += "➖➖➖➖➖➖➖➖➖➖\n"
    report += f"💰 <b>Баланс:</b> {total_value:,.0f} ₽\n".replace(',', ' ')
    report += f"📈 <b>Рез-т:</b> {total_emoji} {total_profit:+,.0f} ₽\n".replace(',', ' ')
    
    return report

# ==============================================================================
# БЛОК РАБОТЫ С БИРЖЕЙ (TINKOFF INVEST API)
# ==============================================================================
def get_headers():
    return {'Authorization': f'Bearer {TINKOFF_TOKEN}', 'Accept': 'application/json', 'Content-Type': 'application/json'}

def parse_money(money_dict):
    """
    АНАЛИТИКА: Преобразование банковского формата (Quotation) в Float. 
    Брокер хранит деньги как 'целые + нано-единицы', чтобы избежать проблем 
    с плавающей точкой (IEEE 754) при финансовых операциях.
    """
    if not money_dict: return 0.0
    return int(money_dict.get('units', 0)) + (int(money_dict.get('nano', 0)) / 1_000_000_000)

def get_instrument_info(figi):
    url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.InstrumentsService/GetInstrumentBy"
    try:
        resp = requests.post(url, headers=get_headers(), json={"idType": "INSTRUMENT_ID_TYPE_FIGI", "id": figi, "classCode": ""}, verify=False) 
        if resp.status_code == 200:
            inst = resp.json().get('instrument', {})
            return inst.get('ticker', figi), inst.get('name', 'Неизвестно')
    except: pass
    return figi, "Неизвестно"

def get_historical_candles(figi, days_back=30):
    url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.MarketDataService/GetCandles"
    now = datetime.now(timezone.utc)
    past = now - timedelta(days=days_back)
    payload = {
        "figi": figi,
        "from": past.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "to": now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "interval": "CANDLE_INTERVAL_DAY"
    }
    try:
        resp = requests.post(url, headers=get_headers(), json=payload, verify=False)
        if resp.status_code == 200:
            return resp.json().get('candles', [])
    except: pass
    return []

# ==============================================================================
# ЯДРО АНАЛИТИКИ И ПРИНЯТИЯ РЕШЕНИЙ (DECISION ENGINE)
# ==============================================================================
def get_smart_decision(ticker, current_weight, profit_pct, candles):
    """
    АНАЛИТИКА АЛГОРИТМА: Мультифакторная модель.
    1. Расчет отклонения портфеля (Ребалансировка).
    2. Определение вектора тренда через кроссовер скользящих средних (SMA).
       SMA работает как низкочастотный фильтр (Low-pass filter), отсекающий рыночный шум.
    3. Оценка маржинальности позиции (Take-profit / Stop-loss).
    Сложность вычислений в этом блоке O(N), где N — количество исторических свечей.
    """
    clean_ticker = ticker.replace('@', '')
    target_weight = TARGET_ALLOCATION.get(clean_ticker, 0.0)
    weight_diff = current_weight - target_weight
    
    # 1. ТРЕНД-АНАЛИЗ (Техническая компонента)
    trend = "FLAT"
    if len(candles) >= 14:
        closes = [parse_money(c.get('close')) for c in candles]
        short_sma = sum(closes[-5:]) / 5   # Вектор краткосрочного импульса (5 дней)
        long_sma = sum(closes[-14:]) / 14  # Вектор среднесрочного импульса (14 дней)
        current_price = closes[-1]
        
        # Кроссовер-анализ: текущая цена выше короткой, а короткая выше длинной = бычий тренд
        if short_sma > long_sma and current_price > short_sma: 
            trend = "UP"
        elif short_sma < long_sma and current_price < short_sma: 
            trend = "DOWN"

    # 2. ПАССИВНЫЕ ИНСТРУМЕНТЫ (Математика ребалансировки фондов)
    if clean_ticker in ['LQDT', 'TGLD']:
        if weight_diff < -5.0: return "🛒 ДОКУПИТЬ (Ребаланс)"
        elif weight_diff > 5.0: return "⚖️ ПРОДАТЬ (Перевес)"
        return "⏸ ДЕРЖАТЬ"

    # 3. АГРЕССИВНЫЕ ИНСТРУМЕНТЫ (Акции)
    # Блок управления рисками (Risk/Reward Management)
    if profit_pct >= 15.0: return "💰 ПРОДАТЬ (Take-Profit)"
    if profit_pct <= -10.0 and trend == "DOWN": return "🩸 ПРОДАТЬ (Stop-Loss)"
        
    # Блок тактической закупки
    if weight_diff < -4.0:
        if trend == "DOWN": return "⏳ ЖДАТЬ (Тренд падающий)"
        else: return "🛒 ДОКУПИТЬ (Разворот тренда)"
            
    if profit_pct < -3.0 and trend == "UP": return "📈 ДОКУПИТЬ (Усреднение)"
        
    return "⏸ ДЕРЖАТЬ"

# ==============================================================================
# MAIN EVENT LOOP
# ==============================================================================
def main():
    print("Инициализация алгоритма. Установка соединения с API...\n")
    
    # 1. АВТОРИЗАЦИЯ
    try:
        resp = requests.post("https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.UsersService/GetAccounts", headers=get_headers(), json={}, verify=False)
        accounts = resp.json().get('accounts', [])
    except Exception as e: 
        print(f"I/O Ошибка при запросе счетов: {e}")
        return
        
    account_id = next((acc.get('id') for acc in accounts if acc.get('status') == 'ACCOUNT_STATUS_OPEN'), None)
    if not account_id: 
        print("Активный счет не обнаружен. Проверьте права токена.")
        return

    # 2. ПОЛУЧЕНИЕ СЛЕПКА ПОРТФЕЛЯ
    try:
        resp = requests.post("https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.OperationsService/GetPortfolio", headers=get_headers(), json={"accountId": account_id}, verify=False)
        data = resp.json()
    except Exception as e: 
        print(f"I/O Ошибка при запросе портфеля: {e}")
        return

    positions = data.get('positions', [])
    portfolio_data = []
    total_portfolio_value = 0.0
    total_profit_rub = 0.0

    # АНАЛИТИКА: Двухпроходной алгоритм (O(N) * 2). 
    # Первый проход: вычисление AUM (Assets Under Management) для определения долей.
    for pos in positions:
        if pos.get('instrumentType') in ['share', 'etf']:
            qty = parse_money(pos.get('quantity'))
            price = parse_money(pos.get('currentPrice'))
            total_portfolio_value += (qty * price)

    # Второй проход: сбор метрик и вызов логики принятия решений.
    for pos in positions:
        if pos.get('instrumentType') not in ['share', 'etf']: continue
            
        figi = pos.get('figi')
        ticker, name = get_instrument_info(figi)
        clean_ticker = ticker.replace('@', '')
        
        quantity = parse_money(pos.get('quantity'))
        current_price = parse_money(pos.get('currentPrice'))
        expected_yield = parse_money(pos.get('expectedYield'))
        current_value = current_price * quantity
        
        # АНАЛИТИКА: Вычисление базы себестоимости с защитой от деления на ноль.
        invested_value = current_value - expected_yield
        profit_pct = (expected_yield / invested_value * 100) if invested_value > 0 else 0
        current_weight = (current_value / total_portfolio_value * 100) if total_portfolio_value > 0 else 0
        
        total_profit_rub += expected_yield
        
        candles = get_historical_candles(figi, days_back=30)
        decision = get_smart_decision(clean_ticker, current_weight, profit_pct, candles)
        
        portfolio_data.append({
            'ticker': clean_ticker,
            'name': name[:12],
            'weight': current_weight,
            'target': TARGET_ALLOCATION.get(clean_ticker, 0),
            'profit_pct': profit_pct,
            'decision': decision
        })
        time.sleep(0.1) # Rate-limiting защита от 429 Too Many Requests

    # Сортировка по весу актива (по убыванию)
    portfolio_data.sort(key=lambda x: x['weight'], reverse=True)

    print("Расчеты завершены. Отправка payload-сигнала в Telegram...")
    tg_text = format_tg_report(portfolio_data, total_portfolio_value, total_profit_rub)
    send_telegram_message(tg_text)

if __name__ == "__main__":
    main()