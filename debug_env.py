import os
from dotenv import load_dotenv


def main():
    load_dotenv()
    print("Environment variables:")
    print(f"TELEGRAM_BOT_TOKEN: {'configured' if os.getenv('TELEGRAM_BOT_TOKEN') else 'missing'}")
    print(f"TG_BOT_TOKEN: {'configured' if os.getenv('TG_BOT_TOKEN') else 'missing'}")
    print(f"TINKOFF_TOKEN: {'configured' if os.getenv('TINKOFF_TOKEN') else 'missing'}")


if __name__ == "__main__":
    main()