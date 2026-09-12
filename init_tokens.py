"""
Initial script to setup secure token storage.
Run this once to migrate tokens from .env to secure encrypted storage.
"""

import os
from dotenv import load_dotenv
from secure_storage import store_token, get_secure_storage

def main():
    print("=== Initial Token Storage Setup ===\n")
    
    load_dotenv()
    
    storage = get_secure_storage()
    
    # Check existing tokens
    existing_tokens = storage.list_tokens()
    if existing_tokens:
        print(f"Found existing tokens: {existing_tokens}")
        response = input("Do you want to reset storage? This will delete existing tokens. (y/N): ")
        if response.lower() != 'y':
            print("Setup cancelled.")
            return
    
    # Get tokens from environment or user input
    tokens = {}
    
    # Telegram Bot Token
    tg_token = os.getenv('TELEGRAM_BOT_TOKEN') or os.getenv('TG_BOT_TOKEN')
    if not tg_token:
        tg_token = input("Enter Telegram Bot Token: ").strip()
    if tg_token:
        tokens['TELEGRAM_BOT_TOKEN'] = tg_token
    
    # Tinkoff Token
    tinkoff_token = os.getenv('TINKOFF_TOKEN') or os.getenv('T_INVEST_TOKEN')
    if not tinkoff_token:
        tinkoff_token = input("Enter Tinkoff API Token: ").strip()
    if tinkoff_token:
        tokens['TINKOFF_TOKEN'] = tinkoff_token
    
    # Telegram Chat ID
    chat_id = os.getenv('TG_CHAT_ID')
    if not chat_id:
        chat_id = input("Enter Telegram Chat ID: ").strip()
    if chat_id:
        tokens['TG_CHAT_ID'] = chat_id
    
    # Store tokens
    print("\nStoring tokens securely...")
    for name, value in tokens.items():
        if store_token(name, value):
            print(f"[OK] {name} stored successfully")
        else:
            print(f"[FAIL] Failed to store {name}")
    
    print("\n=== Setup Complete ===")
    print("Your tokens are now encrypted and stored in .secure_tokens.json")
    print("You can delete the token values from your .env file for extra security.")

if __name__ == "__main__":
    main()