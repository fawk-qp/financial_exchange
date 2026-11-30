"""
Тестовый скрипт для проверки Tinkoff API
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from telegram_bot import fetch_market_data
from dotenv import load_dotenv
import logging

logging.basicConfig(level=logging.INFO)
load_dotenv()

def main():
    print("Тестирование обновленной функции получения данных...")
    mixed_tickers = ['AAPL', 'SBER', 'MSFT', 'LKOH']
    print(f"Запрашиваем данные для: {mixed_tickers}")

    try:
        data = fetch_market_data(mixed_tickers)
        print(f"\nПолучены данные для {len(data)} активов:")

        for ticker, info in data.items():
            print(
                f"  {ticker}: {info['name']}, цена: "
                f"{info['current_price']:.2f}, {len(info['returns'])} точек данных"
            )

        if data:
            print("\n✅ Тест пройден успешно!")
        else:
            print("❌ Не удалось получить данные")
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()