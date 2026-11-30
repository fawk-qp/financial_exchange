"""
Тестовый скрипт для проверки работы бота без Telegram
"""
import sys
import os

# Добавляем текущую директорию в путь
sys.path.insert(0, os.path.dirname(__file__))

from telegram_bot import fetch_market_data, get_optimizer

def main():
    print("Тестирование получения рыночных данных...")
    tickers = ['AAPL', 'MSFT', 'GOOGL']
    print(f"Запрашиваем данные для: {tickers}")

    try:
        data = fetch_market_data(tickers)
        print(f"Получены данные для {len(data)} активов:")

        for ticker, info in data.items():
            print(
                f"  {ticker}: {info['name']}, цена: "
                f"{info['current_price']:.2f}, {len(info['returns'])} точек данных"
            )

        if not data:
            print("❌ Не удалось получить данные")
            return

        print("\n✅ Тест пройден успешно!")
        print("\nТестирование оптимизатора...")
        optimizer = get_optimizer()

        for ticker, info in data.items():
            optimizer.add_asset(
                ticker=ticker,
                name=info['name'],
                returns=info['returns'],
                current_price=info['current_price'],
            )

        print(f"Результат оптимизации: {optimizer.optimize_portfolio()}")
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()