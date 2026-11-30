"""
Тестовый скрипт для проверки интеграции T-Investments
"""
import logging
import os
import sys

from dotenv import load_dotenv
from tinkoff_portfolio import TinkoffAPI


def main():
    if sys.platform == "win32":
        import codecs

        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.buffer, "strict")
        sys.stderr = codecs.getwriter("utf-8")(sys.stderr.buffer, "strict")

    logging.basicConfig(level=logging.INFO)
    load_dotenv()
    token = os.getenv("TINKOFF_TOKEN")
    if not token:
        print("❌ TINKOFF_TOKEN не найден в .env файле")
        return 1

    print("✅ TINKOFF_TOKEN настроен")

    try:
        api = TinkoffAPI(token)
        print("\nПолучение счетов...")
        accounts = api.get_accounts()
        print(f"Найдено счетов: {len(accounts)}")

        for account in accounts:
            print(f"  ID: {account.get('id')}, Статус: {account.get('status')}")

        print("\nПолучение портфеля...")
        portfolio = api.get_portfolio_data()
        if not portfolio:
            print("❌ Не удалось получить портфель")
            return 1

        print("✅ Портфель получен:")
        print(f"  Общая стоимость: {portfolio.total_value:.2f} ₽")
        print(f"  Общая прибыль: {portfolio.total_profit:+.2f} ₽")
        print(f"  Доступно средств: {portfolio.available_cash:.2f} ₽")
        print(f"  Позиций: {len(portfolio.positions)}")
        print("\nТекущие позиции:")
        for position in portfolio.positions:
            print(
                f"  {position.ticker}: {position.current_value:.2f} ₽ "
                f"({position.profit_pct:+.1f}%)"
            )
        return 0
    except Exception as error:
        print(f"❌ Ошибка: {error}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())