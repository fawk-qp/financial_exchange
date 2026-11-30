from dotenv import load_dotenv
from secure_storage import store_token
import os


def main():
    load_dotenv()
    tinkoff_token = os.getenv('TINKOFF_TOKEN')
    if tinkoff_token:
        if store_token('TINKOFF_TOKEN', tinkoff_token):
            print('Tinkoff token stored successfully')
        else:
            print('Failed to store Tinkoff token')
    else:
        print('No TINKOFF_TOKEN found in environment')


if __name__ == "__main__":
    main()