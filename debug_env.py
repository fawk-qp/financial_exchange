import os
from dotenv import load_dotenv

load_dotenv()

print("Checking environment variables:")
print(f"TELEGRAM_BOT_TOKEN: {os.getenv('TELEGRAM_BOT_TOKEN')}")
print(f"TG_BOT_TOKEN: {os.getenv('TG_BOT_TOKEN')}")
print(f"TINKOFF_TOKEN: {os.getenv('TINKOFF_TOKEN')}")

# Try both
telegram_token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN")
print(f"Selected token: {telegram_token}")
print(f"Token length: {len(telegram_token) if telegram_token else 0}")