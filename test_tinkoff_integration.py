"""
Тестовый скрипт для проверки интеграции T-Investments
"""
import sys
import os
import codecs

# Устанавливаем UTF-8 кодировку для консоли Windows
if sys.platform == 'win32':
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
from tinkoff_portfolio import TinkoffAPI
import logging

logging.basicConfig(level=logging.INFO)
load_dotenv()

print("Тестирование интеграции T-Investments...")

TINKOFF_TOKEN = os.getenv("TINKOFF_TOKEN")

if not TINKOFF_TOKEN:
    print("❌ TINKOFF_TOKEN не найден в .env файле")
else:
    print(f"✅ TINKOFF_TOKEN загружен (первые 4 символа: {TINKOFF_TOKEN[:4]}...)")

try:
    api = TinkoffAPI(TINKOFF_TOKEN)
    
    print("\nПолучение счетов...")
    accounts = api.get_accounts()
    print(f"Найдено счетов: {len(accounts)}")
    
    if accounts:
        for acc in accounts:
            print(f"  ID: {acc.get('id')}, Статус: {acc.get('status')}")
    
    print("\nПолучение портфеля...")
    portfolio = api.get_portfolio_data()
    
    if portfolio:
        print(f"✅ Портфель получен:")
        print(f"  Общая стоимость: {portfolio.total_value:.2f} ₽")
        print(f"  Общая прибыль: {portfolio.total_profit:+.2f} ₽")
        print(f"  Доступно средств: {portfolio.available_cash:.2f} ₽")
        print(f"  Позиций: {len(portfolio.positions)}")
        
        print("\nТекущие позиции:")
        for pos in portfolio.positions:
            print(f"  {pos.ticker}: {pos.current_value:.2f} ₽ ({pos.profit_pct:+.1f}%)")
        
        print("\n✅ Интеграция T-Investments работает успешно!")
    else:
        print("❌ Не удалось получить портфель")
        
except Exception as e:
    print(f"❌ Ошибка: {e}")
    import traceback
    traceback.print_exc()