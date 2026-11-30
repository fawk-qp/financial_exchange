"""
Telegram Portfolio Optimization Bot with T-Investments Integration
Professional Russian Interface + C++/Python Hybrid Architecture
"""

from dotenv import load_dotenv

import asyncio
import math
import os
import logging
import json
import sys
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Dict, List
from dataclasses import dataclass
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
TELEGRAM_BOT_TOKEN = None
TINKOFF_TOKEN = None


def load_credentials():
    global TELEGRAM_BOT_TOKEN, TINKOFF_TOKEN

    load_dotenv()
    try:
        from secure_storage import init_tokens_from_env, get_token
        init_tokens_from_env()
        TELEGRAM_BOT_TOKEN = get_token("TELEGRAM_BOT_TOKEN")
        TINKOFF_TOKEN = get_token("TINKOFF_TOKEN")
    except ImportError:
        logger.warning("Secure storage not available, using environment variables")

    if not TELEGRAM_BOT_TOKEN:
        TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN")
    if not TINKOFF_TOKEN:
        TINKOFF_TOKEN = os.getenv("TINKOFF_TOKEN") or os.getenv("T_INVEST_TOKEN")


# Telegram imports
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ConversationHandler, ContextTypes, filters
)

# Scheduler imports
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

# Financial data imports
import yfinance as yf
import pandas as pd
import numpy as np
import requests
import time

# Risk profiler import
from risk_profiler import risk_profiler

# Configure logging with rotation
from logging.handlers import RotatingFileHandler

def setup_logging():
    """Настройка улучшенного логирования с ротацией"""
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # File handler с ротацией
    file_handler = RotatingFileHandler(
        'telegram_bot.log',
        maxBytes=5*1024*1024,  # 5MB
        backupCount=3,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)
    
    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    
    return logging.getLogger(__name__)

# Tinkoff API integration
from tinkoff_portfolio import TinkoffAPI, TinkoffPortfolio, TinkoffPosition

# C++ Core integration
CPP_BUILD_DIR = Path(__file__).parent / "cpp_core" / "build"
if CPP_BUILD_DIR.is_dir() and str(CPP_BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(CPP_BUILD_DIR))

try:
    import portfolio_core as cpp_core
    CPP_CORE_AVAILABLE = True
    logger.info("C++ core loaded successfully")
except ImportError:
    CPP_CORE_AVAILABLE = False
    logger.warning("C++ core not available, using Python fallback")

# Python fallback optimizer
from portfolio_optimizer import PortfolioOptimizer as PythonPortfolioOptimizer

# Load portfolio configuration
def load_portfolio_config():
    """Загружает конфигурацию портфеля из JSON файла"""
    config_path = Path(__file__).with_name("portfolio_config.json")
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning(f"Config file {config_path} not found, using defaults")
        return {
            "rebalance_threshold": 5.0,
            "timezone": "Europe/Moscow",
            "daily_report_time": "08:00",
            "risk_profile": "balanced",
            "optimization_settings": {
                "risk_free_rate": 0.02,
                "max_allocation": 0.20,
                "min_allocation": 0.05,
                "optimization_frequency_days": 7
            },
            "notification_settings": {
                "send_daily_report": True,
                "send_on_significant_deviation": True,
                "deviation_threshold": 10.0
            }
        }
    except json.JSONDecodeError as e:
        logger.error(f"Error parsing config file: {e}")
        return {}

portfolio_config = load_portfolio_config()
ACTION_LOG_PATH = Path(__file__).with_name("actions.log")

# Action logger
def log_action(action: str, details: dict, user_id: int = None):
    """Логирует действия пользователя в отдельный файл"""
    try:
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "user_id": user_id,
            "details": details
        }
        
        with open(ACTION_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
            
        logger.info(f"Action logged: {action} for user {user_id}")
    except Exception as e:
        logger.error(f"Failed to log action: {e}")

# User data storage
user_data_store: Dict[int, 'UserData'] = {}
portfolio_optimization_cache = {}  # Cache for MPT optimization results

# Состояния разговора
BUDGET_TYPE, BUDGET_AMOUNT, RISK_PROFILE, CONFIRMATION = range(4)

@dataclass
class UserData:
    budget: float = 0.0
    risk_profile: str = ""
    risk_tolerance: float = 0.20
    portfolio_data: Dict = None
    optimization_result: Dict = None
    tinkoff_portfolio: TinkoffPortfolio = None
    use_existing_cash: bool = False  # Использовать доступные средства со счета

def get_optimizer():
    """Получает оптимизатор (C++ или Python fallback)"""
    if CPP_CORE_AVAILABLE:
        return cpp_core.PortfolioOptimizer()
    else:
        return PythonPortfolioOptimizer()

def format_comparison_report(user_id: int) -> str:
    """Форматирует отчет сравнения текущего и оптимального портфеля"""
    user = user_data_store.get(user_id)
    if not user or not user.optimization_result:
        return "❌ Данные оптимизации недоступны"
    
    result = user.optimization_result
    portfolio = result.get('optimal_portfolio', {})
    
    # Заголовок отчета
    report = f"""
🏛 <b>ОТЧЕТ ОПТИМИЗАЦИИ ПОРТФЕЛЯ</b>
📅 {datetime.now().strftime('%d.%m.%Y | %H:%M')}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ТЕКУЩИЙ ПОРТФЕЛЬ ]</b>
"""
    
    # Если есть данные T-Investments, показываем текущий портфель
    if user.tinkoff_portfolio:
        report += f"💰 <b>Стоимость:</b> {user.tinkoff_portfolio.total_value:,.2f} ₽\n"
        report += f"📈 <b>Прибыль:</b> {user.tinkoff_portfolio.total_profit:+,.2f} ₽\n"
        report += f"💵 <b>Доступно:</b> {user.tinkoff_portfolio.available_cash:,.2f} ₽\n"
        report += f"🔹 <b>Позиций:</b> {len(user.tinkoff_portfolio.positions)}\n\n"
        
        report += "<b>[ ТЕКУЩИЕ ПОЗИЦИИ ]</b>\n"
        for pos in user.tinkoff_portfolio.positions:
            weight = (pos.current_value / user.tinkoff_portfolio.total_value * 100) if user.tinkoff_portfolio.total_value > 0 else 0
            pnl_emoji = "🟩" if pos.profit_pct > 0 else ("🟥" if pos.profit_pct < 0 else "⬜")
            report += f"• {pos.ticker}: {pos.current_value:,.2f} ₽ ({weight:.1f}%) {pnl_emoji} {pos.profit_pct:+.1f}%\n"
    else:
        report += f"💰 <b>Бюджет:</b> {user.budget:,.2f} ₽\n\n"
    
    report += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ОПТИМАЛЬНЫЕ ПОКАЗАТЕЛИ ]</b>
"""
    
    total_emoji = "🟩" if portfolio.get('expected_return', 0) > 0 else "🟥"
    report += f"📈 <b>Ожидаемая доходность:</b> {total_emoji} {portfolio.get('expected_return', 0)*100:.2f}%\n"
    report += f"📉 <b>Волатильность:</b> {portfolio.get('volatility', 0)*100:.2f}%\n"
    report += f"⭐ <b>Коэффициент Шарпа:</b> {portfolio.get('sharpe_ratio', 0):.3f}\n"
    report += f"🔒 <b>Макс. доля актива:</b> {portfolio.get('max_allocation_limit', 0)*100:.1f}%\n\n"
    
    report += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ РЕКОМЕНДАЦИИ ПО ПОКУПКЕ/ПРОДАЖЕ ]</b>
"""
    
    weights = portfolio.get('weights', {})
    user_port = user.portfolio_data if user.portfolio_data else {}

    current_positions = {}
    if user.tinkoff_portfolio:
        current_positions = {
            position.ticker: position
            for position in user.tinkoff_portfolio.positions
        }

    tickers = set(weights) | set(current_positions)
    for ticker in sorted(tickers, key=lambda item: weights.get(item, 0), reverse=True):
        weight = weights.get(ticker, 0.0)
        current_position = current_positions.get(ticker)
        if weight < 0.01 and current_position is None:
            continue
        
        asset_info = user_port.get(ticker, {})
        current_price = asset_info.get('current_price', 0)
        if not current_price and current_position:
            current_price = current_position.current_price
        name = asset_info.get('name', ticker)

        target_value = user.budget * weight
        current_value = current_position.current_value if current_position else 0.0
        trade_value = target_value - current_value
        shares_to_trade = trade_value / current_price if current_price > 0 else 0.0
        investment_amount = abs(trade_value)

        justification = "Оптимизирует коэффициент Шарпа"
        if weight > 0.15:
            justification = "Высокая доходность при умеренном риске"
        elif weight < 0.05:
            justification = "Стабилизирующий актив для диверсификации"

        if trade_value < -0.01:
            action = "ПРОДАВАТЬ"
            justification = "Снижает концентрацию риска"
        elif trade_value > 0.01:
            action = "ПОКУПАТЬ"
        else:
            action = "ДЕРЖАТЬ"
        
        report += f"""
🔹 <b>{escape(str(ticker))}</b> - {escape(str(name))}
   💵 <b>Сумма:</b> {investment_amount:,.2f} ₽
   📊 <b>Оптимальная доля:</b> {weight*100:.1f}%
   📈 <b>Акций:</b> {abs(shares_to_trade):.2f}
   💰 <b>Цена:</b> {current_price:,.2f} ₽
   📝 <b>Обоснование:</b> {justification}
   ⚡️ <b>Действие:</b> {action}
"""
    
    report += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚠️ <b>РИСК-ПРЕДОСТЕРЕЖЕНИЯ:</b>
• Максимальная концентрация ограничена 20% на актив
• Рекомендуется регулярная ребалансировка
• Данные носят информационный характер

<i>Сгенерировано на основе данных Т-Инвестиций и MPT-оптимизации</i>
"""
    
    return report

def get_tinkoff_headers():
    """Заголовки для Tinkoff API"""
    return {'Authorization': f'Bearer {TINKOFF_TOKEN}', 'Accept': 'application/json', 'Content-Type': 'application/json'}

def parse_money(money_dict):
    """Преобразование формата Tinkoff в float"""
    if not money_dict: return 0.0
    try:
        units = int(money_dict.get('units', 0))
        nano = int(money_dict.get('nano', 0))
        return units + (nano / 1_000_000_000)
    except (ValueError, TypeError):
        return 0.0

def fetch_tinkoff_data(figi, days_back=30):
    """Получение свечей из Tinkoff API"""
    url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.MarketDataService/GetCandles"
    from datetime import datetime, timedelta, timezone
    
    now = datetime.now(timezone.utc)
    past = now - timedelta(days=days_back)
    payload = {
        "figi": figi,
        "from": past.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "to": now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "interval": "CANDLE_INTERVAL_DAY"
    }
    
    try:
        resp = requests.post(url, headers=get_tinkoff_headers(), json=payload, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('candles', [])
    except Exception as e:
        logger.error(f"Ошибка получения свечей для {figi}: {e}")
    return []

def get_tinkoff_instrument_info(figi):
    """Получение информации об инструменте из Tinkoff API"""
    url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.InstrumentsService/GetInstrumentBy"
    try:
        resp = requests.post(url, headers=get_tinkoff_headers(), json={"idType": "INSTRUMENT_ID_TYPE_FIGI", "id": figi, "classCode": ""}, timeout=10)
        if resp.status_code == 200:
            inst = resp.json().get('instrument', {})
            return inst.get('ticker', figi), inst.get('name', 'Неизвестно'), inst.get('figi', figi)
    except Exception as e:
        logger.error(f"Ошибка получения информации об инструменте {figi}: {e}")
    return figi, "Неизвестно", figi

def fetch_market_data(tickers: List[str], period: str = "1y") -> Dict:
    """Получает рыночные данные для заданных тикеров через yfinance или Tinkoff API"""
    data = {}
    
    logger.info(f"Начинаем получение данных для тикеров: {tickers}")
    
    # Определяем российские тикеры для использования Tinkoff API
    russian_tickers = {'SBER', 'LKOH', 'YDEX', 'GAZP', 'GMKN'}
    
    # Mapping of tickers to FIGI (Tinkoff instrument identifiers)
    ticker_to_figi = {
        'SBER': 'BBG004730N88',
        'LKOH': 'BBG004731354', 
        'YDEX': 'BBG006L8G4H1',
        'GAZP': 'BBG0047315Y5',
        'GMKN': 'BBG004731034'
    }
    
    for ticker in tickers:
        try:
            # Если это российский тикер и есть Tinkoff токен, используем Tinkoff API
            if ticker in russian_tickers:
                if not TINKOFF_TOKEN:
                    logger.warning(f"TINKOFF_TOKEN не найден, пропускаем {ticker}")
                    continue
                    
                logger.info(f"Используем Tinkoff API для {ticker}")
                
                figi = ticker_to_figi.get(ticker)
                if not figi:
                    logger.warning(f"FIGI не найден для тикера {ticker}")
                    continue
                
                # Get instrument info
                ticker_rus, name, figi_real = get_tinkoff_instrument_info(figi)
                
                # Get historical candles
                candles = fetch_tinkoff_data(figi_real, days_back=90)
                
                if len(candles) < 10:
                    logger.warning(f"Недостаточно данных для {ticker}: {len(candles)} свечей")
                    continue
                
                # Calculate returns
                closes = [parse_money(c.get('close')) for c in candles]
                returns = []
                for i in range(1, len(closes)):
                    if closes[i-1] != 0:
                        returns.append((closes[i] - closes[i-1]) / closes[i-1])
                
                # Filter extreme values
                returns = [r for r in returns if abs(r) < 0.3]  # Remove returns > 30%
                
                if len(returns) < 5:
                    logger.warning(f"Недостаточно данных для расчета доходности {ticker}")
                    continue
                
                current_price = closes[-1]
                
                data[ticker] = {
                    'name': name,
                    'returns': returns,
                    'current_price': current_price
                }
                
                logger.info(f"✅ Успешно получены данные для {ticker} через Tinkoff: {len(returns)} точек, цена {current_price:.2f}")
                
                time.sleep(0.1)  # Rate limiting
                
            else:
                # Для международных акций используем yfinance
                logger.info(f"Используем yfinance для {ticker}")
                stock = yf.Ticker(ticker)
                
                # Пробуем только короткий период для скорости
                hist = stock.history(period='1mo', interval='1d')
                
                if hist is None or hist.empty:
                    logger.warning(f"Нет данных для {ticker} через yfinance")
                    continue
                
                # Calculate daily returns
                returns = hist['Close'].pct_change().dropna().tolist()
                
                # Filter out extreme values
                returns = [r for r in returns if abs(r) < 0.5]  # Remove returns > 50%
                
                if len(returns) < 5:  # Need minimum data
                    logger.warning(f"Недостаточно данных для {ticker}: {len(returns)} точек")
                    continue
                
                current_price = hist['Close'].iloc[-1]
                
                # Get company name with fallback
                try:
                    info = stock.info
                    name = info.get('longName', info.get('shortName', ticker))
                except Exception as e:
                    logger.warning(f"Не удалось получить название для {ticker}: {e}")
                    name = ticker
                
                data[ticker] = {
                    'name': name,
                    'returns': returns,
                    'current_price': current_price
                }
                
                logger.info(f"✅ Успешно получены данные для {ticker}: {len(returns)} точек, цена {current_price:.2f}")
            
        except Exception as e:
            logger.error(f"❌ Ошибка при получении данных для {ticker}: {e}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
    
    logger.info(f"Итого получены данные для {len(data)} активов из {len(tickers)} запрошенных")
    
    if len(data) == 0:
        logger.error("Не удалось получить данные ни для одного актива!")
    
    return data

async def start_command(update: Update, context: ContextTypes):
    """Обработчик команды /start"""
    welcome_message = """
🏛 <b>ПРИВЕТСТВУЕМ В СИСТЕМЕ ОПТИМИЗАЦИИ ПОРТФЕЛЯ</b>

Добро пожаловать! Я помогу вам оптимизировать инвестиционный портфель
с использованием методов современной портфельной теории (MPT).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ДОСТУПНЫЕ КОМАНДЫ ]</b>

/rebalance - Оптимизация портфеля
/profile - Оценка риск-профиля
/suggest - Быстрые рекомендации
/status - Текущий статус системы
/help - Справка

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<i>Система интегрирована с Т-Инвестициями для получения
реальных данных вашего портфеля</i>
"""
    
    await update.message.reply_text(welcome_message, parse_mode='HTML')

async def help_command(update: Update, context: ContextTypes):
    """Обработчик команды /help"""
    help_text = """
📚 <b>СПРАВКА ПО ИСПОЛЬЗОВАНИЮ</b>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ОПТИМИЗАЦИЯ ПОРТФЕЛЯ ]</b>

/rebalance - Запуск процесса оптимизации
• Выберите источник средств (Т-Инвестиции или ручной ввод)
• Укажите риск-профиль
• Получите рекомендации по покупке/продаже

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ РИСК-ПРОФИЛЬ ]</b>

/profile - Оценка вашей толерантности к риску
• Ответьте на 5 вопросов
• Получите персонализированные рекомендации

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ БЫСТРЫЕ РЕКОМЕНДАЦИИ ]</b>

/suggest - Получить рекомендации без полного анализа
• Использует ваши текущие настройки
• Быстрая генерация отчета

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ТЕХНИЧЕСКАЯ ИНФОРМАЦИЯ ]</b>

/status - Проверить статус системы
• Проверка C++ ядра
• Текущие настройки пользователя

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<i>Система использует гибридную архитектуру C++/Python
и интегрирована с Т-Инвестициями API</i>
"""
    
    await update.message.reply_text(help_text, parse_mode='HTML')

async def rebalance_command(update: Update, context: ContextTypes):
    """Обработчик команды /rebalance"""
    user_id = update.effective_user.id
    
    # Initialize user data
    user_data_store[user_id] = UserData()
    
    # Ask for budget type
    keyboard = [
        [InlineKeyboardButton("💰 Использовать доступные средства", callback_data="budget_existing")],
        [InlineKeyboardButton("➕ Добавить дополнительный бюджет", callback_data="budget_additional")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    budget_message = """
💰 <b>ИСТОЧНИК СРЕДСТВ</b>

Выберите вариант финансирования для оптимизации:

• <b>Использовать доступные средства</b> - оптимизация на основе текущего доступного баланса на брокерском счете
• <b>Добавить дополнительный бюджет</b> - укажите дополнительную сумму для инвестирования
"""
    
    await update.message.reply_text(budget_message, reply_markup=reply_markup, parse_mode='HTML')
    
    return BUDGET_TYPE

async def budget_type_selected(update: Update, context: ContextTypes):
    """Обработчик выбора типа бюджета"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    if query.data == "budget_existing":
        user.use_existing_cash = True
        
        # Получаем портфель из T-Investments
        loading_message = """
⏳ <b>ПОЛУЧЕНИЕ ДАННЫХ Т-ИНВЕСТИЙ...</b>

Загрузка портфеля...
Получение баланса...

Пожалуйста, подождите.
"""
        await query.edit_message_text(loading_message, parse_mode='HTML')
        
        try:
            if not TINKOFF_TOKEN:
                error_message = """
❌ <b>ОШИБКА КОНФИГУРАЦИИ</b>

TINKOFF_TOKEN не найден в .env файле.
Пожалуйста, добавьте токен для работы с Т-Инвестициями.

Используйте "Добавить дополнительный бюджет" для оптимизации без интеграции с брокером.
"""
                await query.edit_message_text(error_message, parse_mode='HTML')
                return ConversationHandler.END
            
            tinkoff_api = TinkoffAPI(TINKOFF_TOKEN)
            user.tinkoff_portfolio = tinkoff_api.get_portfolio_data()
            
            if not user.tinkoff_portfolio or user.tinkoff_portfolio.total_value == 0:
                logger.warning("Не удалось получить портфель или портфель пуст, используем fallback")
                # Fallback на стандартный подход
                user.use_existing_cash = False
                budget_input_message = """
⚠️ <b>НЕ УДАЛОСЬ ПОЛУЧИТЬ ДАННЫЕ Т-ИНВЕСТИЙ</b>

Возможно, токен истек или нет прав доступа.
Пожалуйста, укажите бюджет вручную:

Пример: 100000
"""
                await query.edit_message_text(budget_input_message, parse_mode='HTML')
                return BUDGET_AMOUNT
            
            user.budget = user.tinkoff_portfolio.available_cash + user.tinkoff_portfolio.total_value
            
            cash_message = f"""
✅ <b>ДАННЫЕ ПОРТФЕЛЯ ПОЛУЧЕНЫ</b>

💰 <b>Доступные средства:</b> {user.tinkoff_portfolio.available_cash:,.2f} ₽
📊 <b>Стоимость портфеля:</b> {user.tinkoff_portfolio.total_value:,.2f} ₽
📈 <b>Общий бюджет:</b> {user.budget:,.2f} ₽
🔹 <b>Позиций:</b> {len(user.tinkoff_portfolio.positions)}

Далее выберите риск-профиль для оптимизации.
"""
            
            # Ask for risk profile
            keyboard = [
                [InlineKeyboardButton("🟢 Консервативный", callback_data="risk_conservative")],
                [InlineKeyboardButton("🟡 Сбалансированный", callback_data="risk_balanced")],
                [InlineKeyboardButton("🔴 Агрессивный", callback_data="risk_aggressive")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            risk_message = """
⚡ <b>ВЫБЕРИТЕ ВАШ РИСК-ПРОФИЛЬ</b>

Определите вашу толерантность к риску для получения
оптимизированных рекомендаций.
"""
            
            await query.edit_message_text(cash_message + risk_message, reply_markup=reply_markup, parse_mode='HTML')
            
            return RISK_PROFILE
            
        except Exception as e:
            logger.error(f"Ошибка при получении портфеля: {e}")
            error_message = f"""
❌ <b>ОШИБКА ПРИ ПОЛУЧЕНИИ ПОРТФЕЛЯ</b>

{str(e)}

Используйте "Добавить дополнительный бюджет" для альтернативного варианта.
"""
            await query.edit_message_text(error_message, parse_mode='HTML')
            return ConversationHandler.END
    
    else:  # budget_additional
        user.use_existing_cash = False
        
        budget_input_message = """
💰 <b>УКАЖИТЕ ДОПОЛНИТЕЛЬНЫЙ БЮДЖЕТ</b>

Пожалуйста, введите сумму в рублях, которую вы хотите добавить к текущему портфелю.

Пример: 100000
"""
        
        await query.edit_message_text(budget_input_message, parse_mode='HTML')
        
        return BUDGET_AMOUNT

async def budget_amount_received(update: Update, context: ContextTypes):
    """Обработчик ввода дополнительного бюджета"""
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    try:
        budget = float(update.message.text)
        if not math.isfinite(budget) or budget <= 0:
            await update.message.reply_text("❌ Бюджет должен быть положительным числом. Попробуйте снова:")
            return BUDGET_AMOUNT
        
        user.budget = budget
        
        # Ask for risk profile
        keyboard = [
            [InlineKeyboardButton("🟢 Консервативный", callback_data="risk_conservative")],
            [InlineKeyboardButton("🟡 Сбалансированный", callback_data="risk_balanced")],
            [InlineKeyboardButton("🔴 Агрессивный", callback_data="risk_aggressive")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        risk_message = """
⚡ <b>ВЫБЕРИТЕ ВАШ РИСК-ПРОФИЛЬ</b>

Определите вашу толерантность к риску для получения
оптимизированных рекомендаций.
"""
        
        await update.message.reply_text(risk_message, reply_markup=reply_markup, parse_mode='HTML')
        
        return RISK_PROFILE
        
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. Введите число (например: 100000):")
        return BUDGET_AMOUNT

async def risk_profile_selected(update: Update, context: ContextTypes):
    """Обработчик выбора риск-профиля"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    risk_mapping = {
        'risk_conservative': ('Консервативный', 0.10),
        'risk_balanced': ('Сбалансированный', 0.20),
        'risk_aggressive': ('Агрессивный', 0.30)
    }
    
    user.risk_profile, user.risk_tolerance = risk_mapping.get(query.data, ('Сбалансированный', 0.20))
    
    # Show confirmation message
    confirm_message = f"""
✅ <b>НАСТРОЙКИ ОПТИМИЗАЦИИ</b>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💰 <b>Бюджет:</b> {user.budget:,.2f} ₽
⚡ <b>Риск-профиль:</b> {user.risk_profile}
📊 <b>Волатильность:</b> {user.risk_tolerance*100:.1f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Готовы запустить анализ портфеля?
"""
    
    keyboard = [
        [InlineKeyboardButton("🚀 Начать анализ", callback_data="start_analysis")],
        [InlineKeyboardButton("❌ Отмена", callback_data="cancel")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(confirm_message, reply_markup=reply_markup, parse_mode='HTML')
    
    return CONFIRMATION

async def start_analysis(update: Update, context: ContextTypes):
    """Запуск анализа портфеля с реальными данными T-Investments"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    # Show loading message
    loading_message = """
⏳ <b>ВЫПОЛНЕНИЕ АНАЛИЗА...</b>

Получение рыночных данных...
Расчет коэффициентов...
Оптимизация портфеля...

Пожалуйста, подождите.
"""
    
    await query.edit_message_text(loading_message, parse_mode='HTML')
    
    try:
        market_data = {}
        
        # Если есть портфель T-Investments, используем его данные
        if user.tinkoff_portfolio:
            logger.info("Используем данные портфеля T-Investments")
            tinkoff_api = TinkoffAPI(TINKOFF_TOKEN)
            market_data = tinkoff_api.get_market_data_for_optimization(user.tinkoff_portfolio)
        else:
            # Fallback на международные акции
            logger.info("Используем международные акции (fallback)")
            tickers = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA']
            market_data = fetch_market_data(tickers)
        
        if not market_data:
            error_message = """
❌ <b>ОШИБКА ПОЛУЧЕНИЯ ДАННЫХ</b>

Не удалось получить рыночные данные.
Проверьте подключение к интернету и попробуйте позже.

Используйте /rebalance для повторной попытки.
"""
            await query.edit_message_text(error_message, parse_mode='HTML')
            return ConversationHandler.END
        
        logger.info(f"Получены данные для {len(market_data)} активов")
        
        # Store portfolio data
        user.portfolio_data = market_data
        
        # Initialize optimizer
        optimizer = get_optimizer()
        
        # Add assets to optimizer
        for ticker, data in market_data.items():
            optimizer.add_asset(
                ticker=ticker,
                name=data['name'],
                returns=data['returns'],
                current_price=data['current_price']
            )
        
        # Run optimization
        if CPP_CORE_AVAILABLE:
            result = optimizer.optimize_portfolio()
            user.optimization_result = {
                'success': result.success,
                'error_message': result.error_message,
                'optimal_portfolio': {
                    'expected_return': result.optimal_portfolio.expected_return,
                    'volatility': result.optimal_portfolio.volatility,
                    'sharpe_ratio': result.optimal_portfolio.sharpe_ratio,
                    'weights': dict(result.optimal_portfolio.weights),
                    'max_allocation_limit': result.optimal_portfolio.max_allocation_limit
                },
                'recommendations': result.recommendations
            }
        else:
            user.optimization_result = optimizer.optimize_portfolio()
        
        # Generate comparison report
        report = format_comparison_report(user_id)
        await query.edit_message_text(report, parse_mode='HTML')
        
    except Exception as e:
        logger.error(f"Ошибка при анализе: {e}")
        error_message = f"""
❌ <b>ОШИБКА АНАЛИЗА</b>

Произошла ошибка при выполнении анализа:
{str(e)}

Пожалуйста, попробуйте позже или обратитесь к поддержке.
"""
        await query.edit_message_text(error_message, parse_mode='HTML')
    
    return ConversationHandler.END

async def cancel_conversation(update: Update, context: ContextTypes):
    """Отмена разговора"""
    await update.message.reply_text("❌ Операция отменена. Используйте /rebalance для начала.")
    return ConversationHandler.END


async def cancel_analysis(update: Update, context: ContextTypes):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("❌ Анализ отменён. Используйте /rebalance для начала.")
    return ConversationHandler.END


async def status_command(update: Update, context: ContextTypes):
    """Обработчик команды /status"""
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    core_status = "✅ C++ (высокопроизводительное)" if CPP_CORE_AVAILABLE else "⚠️ Python (резервный режим)"
    
    if user:
        risk_status = user.risk_profile if user.risk_profile else "Не установлен"
        budget_status = f"{user.budget:,.2f} ₽" if user.budget > 0 else "Не указан"
    else:
        risk_status = "Не установлен"
        budget_status = "Не указан"
    
    status_text = f"""
📊 <b>ТЕКУЩИЙ СТАТУС СИСТЕМЫ</b>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🏛 <b>Ядро системы:</b> {core_status}
⚡ <b>Риск-профиль:</b> {risk_status}
💰 <b>Бюджет:</b> {budget_status}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ДОСТУПНЫЕ КОМАНДЫ ]</b>
/rebalance - Оптимизация портфеля
/profile - Оценка риск-профиля
/suggest - Быстрые рекомендации
/help - Справка
"""
    
    await update.message.reply_text(status_text, parse_mode='HTML')

async def what_to_do_command(update: Update, context: ContextTypes):
    """Обработчик команды /what_to_do - рекомендации по ребалансировке"""
    user_id = update.effective_user.id
    
    try:
        # Получаем портфель из Т-Инвестиций
        if not TINKOFF_TOKEN:
            await update.message.reply_text("❌ TINKOFF_TOKEN не настроен")
            log_action("what_to_do_command", {"error": "no_tinkoff_token"}, user_id)
            return
        
        tinkoff_api = TinkoffAPI(TINKOFF_TOKEN)
        portfolio = tinkoff_api.get_portfolio_data()
        
        if not portfolio or portfolio.total_value == 0:
            await update.message.reply_text("❌ Не удалось получить портфель или портфель пуст")
            log_action("what_to_do_command", {"error": "empty_portfolio"}, user_id)
            return
        
        # Получаем рыночные данные для MPT-оптимизации
        tickers = [pos.ticker for pos in portfolio.positions]
        market_data = fetch_market_data(tickers)
        
        if not market_data:
            await update.message.reply_text("❌ Не удалось получить рыночные данные для оптимизации")
            log_action("what_to_do_command", {"error": "no_market_data"}, user_id)
            return
        
        # Запускаем MPT-оптимизацию
        optimizer = get_optimizer()
        opt_settings = portfolio_config.get("optimization_settings", {})
        
        for ticker, data in market_data.items():
            optimizer.add_asset(
                ticker, 
                data['name'], 
                data['returns'], 
                data['current_price']
            )
        
        # Настраиваем оптимизатор
        optimizer.set_max_allocation(opt_settings.get("max_allocation", 0.20))
        
        # Запускаем оптимизацию
        raw_result = optimizer.optimize_portfolio()
        if CPP_CORE_AVAILABLE:
            optimization_result = {
                'success': raw_result.success,
                'error_message': raw_result.error_message,
                'optimal_portfolio': {
                    'expected_return': raw_result.optimal_portfolio.expected_return,
                    'volatility': raw_result.optimal_portfolio.volatility,
                    'sharpe_ratio': raw_result.optimal_portfolio.sharpe_ratio,
                    'weights': dict(raw_result.optimal_portfolio.weights),
                    'max_allocation_limit': raw_result.optimal_portfolio.max_allocation_limit
                },
                'recommendations': raw_result.recommendations
            }
        else:
            optimization_result = raw_result
        
        if not optimization_result['success']:
            await update.message.reply_text(f"❌ Ошибка оптимизации: {optimization_result['error_message']}")
            log_action("what_to_do_command", {"error": optimization_result['error_message']}, user_id)
            return
        
        # Кэшируем результат оптимизации
        portfolio_optimization_cache['last_result'] = optimization_result
        portfolio_optimization_cache['timestamp'] = datetime.now()
        
        # Формируем рекомендации
        recommendations = generate_recommendations(portfolio, optimization_result, portfolio_config)
        
        # Отправляем отчёт
        report = format_what_to_do_report(portfolio, optimization_result, recommendations)
        await update.message.reply_text(report, parse_mode='HTML')
        
        log_action("what_to_do_command", {
            "total_value": portfolio.total_value,
            "optimization_success": True,
            "recommendations_count": len(recommendations)
        }, user_id)
        
    except Exception as e:
        logger.error(f"Error in what_to_do_command: {e}")
        await update.message.reply_text("❌ Ошибка при анализе портфеля")
        log_action("what_to_do_command", {"error": str(e)}, user_id)

def generate_recommendations(portfolio: TinkoffPortfolio, optimization_result: dict, config: dict) -> list:
    """Генерирует рекомендации на основе сравнения текущих и оптимальных долей"""
    threshold = config.get("rebalance_threshold", 5.0) / 100  # Convert to decimal
    optimal_weights = optimization_result['optimal_portfolio']['weights']
    
    recommendations = []
    
    for pos in portfolio.positions:
        current_weight = (pos.current_value / portfolio.total_value) if portfolio.total_value > 0 else 0
        target_weight = optimal_weights.get(pos.ticker, 0)
        
        diff = current_weight - target_weight
        diff_pct = diff * 100
        
        if abs(diff_pct) >= config.get("rebalance_threshold", 5.0):
            if diff > 0:
                action = "ПРОДАТЬ"
                reason = f"Позиция перевешена на {abs(diff_pct):.1f}%"
            else:
                action = "ДОКУПАТЬ"
                reason = f"Позиция недовес на {abs(diff_pct):.1f}%"
            
            recommendations.append({
                'ticker': pos.ticker,
                'action': action,
                'current_weight': current_weight * 100,
                'target_weight': target_weight * 100,
                'diff': diff_pct,
                'reason': reason
            })
        else:
            recommendations.append({
                'ticker': pos.ticker,
                'action': "ДЕРЖАТЬ",
                'current_weight': current_weight * 100,
                'target_weight': target_weight * 100,
                'diff': diff_pct,
                'reason': "В рамках целевой доли"
            })
    
    return recommendations

def format_what_to_do_report(portfolio: TinkoffPortfolio, optimization_result: dict, recommendations: list) -> str:
    """Форматирует отчёт с рекомендациями"""
    now = datetime.now().strftime("%d.%m.%Y | %H:%M")
    opt_metrics = optimization_result['optimal_portfolio']
    
    report = f"""
⚡ <b>ЧТО ДЕЛАТЬ С ПОРТФЕЛЕМ</b>
📅 {now}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>ОПТИМАЛЬНЫЕ ПОКАЗАТЕЛИ:</b>
📈 Ожидаемая доходность: {opt_metrics['expected_return']*100:.2f}%
📉 Волатильность: {opt_metrics['volatility']*100:.2f}%
⭐ Коэффициент Шарпа: {opt_metrics['sharpe_ratio']:.3f}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>РЕКОМЕНДАЦИИ ПО АКТИВАМ:</b>
"""
    
    # Создаём таблицу рекомендаций
    report += "<code>"
    report += f"{'АКТИВ':<8} {'ТЕКУЩАЯ':>10} {'ЦЕЛЕВАЯ':>10} {'РАЗНИЦА':>10} {'ДЕЙСТВИЕ':>12}\n"
    report += "─" * 65 + "\n"
    
    for rec in recommendations:
        ticker = rec['ticker'][:7]  # Ограничиваем длину
        current = f"{rec['current_weight']:>6.1f}%"
        target = f"{rec['target_weight']:>6.1f}%"
        diff = f"{rec['diff']:>+6.1f}%"
        action = rec['action'][:10]
        
        report += f"{ticker:<8} {current:>10} {target:>10} {diff:>10} {action:>12}\n"
    
    report += "</code>"
    
    # Добавляем сводку действий
    buy_actions = [r for r in recommendations if r['action'] == "ДОКУПАТЬ"]
    sell_actions = [r for r in recommendations if r['action'] == "ПРОДАТЬ"]
    
    report += "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    report += f"<b>СВОДКА ДЕЙСТВИЙ:</b>\n"
    report += f"📈 ДОКУПАТЬ: {len(buy_actions)} активов\n"
    report += f"📉 ПРОДАТЬ: {len(sell_actions)} активов\n"
    report += f"✋ ДЕРЖАТЬ: {len(recommendations) - len(buy_actions) - len(sell_actions)} активов\n"
    
    if buy_actions or sell_actions:
        report += "\n⚠️ <b>ТРЕБУЕТСЯ РЕБАЛАНСИРОВКА</b>"
    else:
        report += "\n✅ <b>ПОРТФЕЛЬ В РАВНОВЕСИИ</b>"
    
    return report

# Global application reference for scheduler
bot_application = None

async def daily_report_job():
    """Ежедневная задача для отправки отчёта о портфеле"""
    global bot_application
    
    try:
        # Получаем все user_id из хранилища (для личного использования - только один пользователь)
        for user_id in user_data_store.keys():
            try:
                # Получаем портфель из Т-Инвестиций
                if not TINKOFF_TOKEN:
                    logger.warning("TINKOFF_TOKEN not configured for daily report")
                    continue
                
                tinkoff_api = TinkoffAPI(TINKOFF_TOKEN)
                portfolio = tinkoff_api.get_portfolio_data()
                
                if not portfolio or portfolio.total_value == 0:
                    logger.warning(f"Empty portfolio for daily report, user {user_id}")
                    continue
                
                # Формируем и отправляем отчёт
                report = format_portfolio_report(portfolio)
                
                # Отправляем через глобальное приложение
                if bot_application:
                    await bot_application.bot.send_message(
                        chat_id=user_id,
                        text=report,
                        parse_mode='HTML'
                    )
                
                log_action("daily_report", {
                    "total_value": portfolio.total_value,
                    "total_profit": portfolio.total_profit
                }, user_id)
                
                logger.info(f"Daily report sent successfully to user {user_id}")
                
            except Exception as e:
                logger.error(f"Error sending daily report to user {user_id}: {e}")
                log_action("daily_report", {"error": str(e)}, user_id)
                
    except Exception as e:
        logger.error(f"Error in daily_report_job: {e}")

async def suggest_command(update: Update, context: ContextTypes):
    """Обработчик команды /suggest - быстрые рекомендации"""
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    if not user or user.budget == 0:
        await update.message.reply_text("""
💰 <b>НЕОБХОДИМО УКАЗАТЬ БЮДЖЕТ</b>

Сначала выполните команду /rebalance для настройки системы.
""")
        return
    
    # Show loading message
    loading_message = "⏳ Генерация рекомендаций..."
    await update.message.reply_text(loading_message)
    
    try:
        # Use same tickers as rebalance - больше надежных международных акций
        tickers = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA']
        
        # Fetch market data
        market_data = fetch_market_data(tickers)
        
        if not market_data:
            await update.message.reply_text("❌ Не удалось получить рыночные данные")
            return
        
        # Initialize optimizer
        optimizer = get_optimizer()
        
        # Add assets to optimizer
        for ticker, data in market_data.items():
            optimizer.add_asset(
                ticker=ticker,
                name=data['name'],
                returns=data['returns'],
                current_price=data['current_price']
            )
        
        # Run optimization
        if CPP_CORE_AVAILABLE:
            result = optimizer.optimize_portfolio()
            user.optimization_result = {
                'success': result.success,
                'error_message': result.error_message,
                'optimal_portfolio': {
                    'expected_return': result.optimal_portfolio.expected_return,
                    'volatility': result.optimal_portfolio.volatility,
                    'sharpe_ratio': result.optimal_portfolio.sharpe_ratio,
                    'weights': dict(result.optimal_portfolio.weights),
                    'max_allocation_limit': result.optimal_portfolio.max_allocation_limit
                },
                'recommendations': result.recommendations
            }
        else:
            user.optimization_result = optimizer.optimize_portfolio()
        
        # Generate report
        report = format_comparison_report(user_id)
        await update.message.reply_text(report, parse_mode='HTML')
        
    except Exception as e:
        logger.error(f"Ошибка при генерации рекомендаций: {e}")
        await update.message.reply_text(f"❌ Ошибка: {str(e)}")

async def profile_command(update: Update, context: ContextTypes):
    """Обработчик команды /profile - показать текущий портфель"""
    user_id = update.effective_user.id
    
    try:
        # Получаем портфель из Т-Инвестиций
        if not TINKOFF_TOKEN:
            await update.message.reply_text("❌ TINKOFF_TOKEN не настроен")
            log_action("profile_command", {"error": "no_tinkoff_token"}, user_id)
            return
        
        tinkoff_api = TinkoffAPI(TINKOFF_TOKEN)
        portfolio = tinkoff_api.get_portfolio_data()
        
        if not portfolio or portfolio.total_value == 0:
            await update.message.reply_text("❌ Не удалось получить портфель или портфель пуст")
            log_action("profile_command", {"error": "empty_portfolio"}, user_id)
            return
        
        # Формируем отчёт
        report = format_portfolio_report(portfolio)
        await update.message.reply_text(report, parse_mode='HTML')
        
        log_action("profile_command", {
            "total_value": portfolio.total_value,
            "total_profit": portfolio.total_profit,
            "positions_count": len(portfolio.positions)
        }, user_id)
        
    except Exception as e:
        logger.error(f"Error in profile_command: {e}")
        await update.message.reply_text("❌ Ошибка при получении данных портфеля")
        log_action("profile_command", {"error": str(e)}, user_id)

def format_portfolio_report(portfolio: TinkoffPortfolio) -> str:
    """Форматирует отчёт о портфеле"""
    now = datetime.now().strftime("%d.%m.%Y | %H:%M")
    profit_pct = (
        portfolio.total_profit / portfolio.total_value * 100
        if portfolio.total_value > 0 else 0
    )
    
    report = f"""
📊 <b>МОЙ ПОРТФЕЛЬ</b>
📅 {now}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💰 <b>СТОИМОСТЬ:</b> {portfolio.total_value:,.2f} ₽
📈 <b>ПРИБЫЛЬ:</b> {portfolio.total_profit:+,.2f} ₽ ({profit_pct:+.1f}%)
💵 <b>СВОБОДНЫЕ СРЕДСТВА:</b> {portfolio.available_cash:,.2f} ₽
🔹 <b>ПОЗИЦИЙ:</b> {len(portfolio.positions)}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>ТОП-5 ПОЗИЦИЙ ПО ВЕСУ:</b>
"""
    
    # Сортируем позиции по весу
    sorted_positions = sorted(
        portfolio.positions, 
        key=lambda x: (x.current_value / portfolio.total_value if portfolio.total_value > 0 else 0), 
        reverse=True
    )
    
    for i, pos in enumerate(sorted_positions[:5], 1):
        weight = (pos.current_value / portfolio.total_value * 100) if portfolio.total_value > 0 else 0
        pnl_emoji = "🟩" if pos.profit_pct > 0 else ("🟥" if pos.profit_pct < 0 else "⬜")
        
        report += f"{i}. <b>{pos.ticker}</b> — {weight:.1f}% ({pos.current_value:,.2f} ₽) {pnl_emoji} {pos.profit_pct:+.1f}%\n"
    
    report += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>РАСПРЕДЕЛЕНИЕ ПО АКТИВАМ:</b>
"""
    
    # Показываем все позиции с долями
    for pos in sorted_positions:
        weight = (pos.current_value / portfolio.total_value * 100) if portfolio.total_value > 0 else 0
        if weight >= 1.0:  # Только позиции >= 1%
            report += f"• {pos.ticker}: {weight:.1f}%\n"
    
    report += f"• Кэш: {(portfolio.available_cash / portfolio.total_value * 100) if portfolio.total_value > 0 else 0:.1f}%\n"
    
    return report

async def risk_profile_command(update: Update, context: ContextTypes):
    """Обработчик команды /risk_profile - детальная оценка риска"""
    user_id = update.effective_user.id
    
    # Initialize user data if needed
    if user_id not in user_data_store:
        user_data_store[user_id] = UserData()
    
    user = user_data_store[user_id]
    
    # Reset risk profiling
    risk_profiler.reset_user_answers(user_id)
    
    # Get first question
    question = risk_profiler.get_next_question(user_id)
    
    if question:
        question_text = risk_profiler.format_question_message(
            question, (1, len(risk_profiler.questions))
        )
        await update.message.reply_text(question_text, parse_mode='HTML')
        return RISK_PROFILE
    else:
        await update.message.reply_text("❌ Ошибка при загрузке вопросов")
        return ConversationHandler.END

async def risk_answer_received(update: Update, context: ContextTypes):
    """Обработчик ответов на вопросы риск-профиля"""
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    question = risk_profiler.get_next_question(user_id)

    if question is None or user is None:
        await update.message.reply_text("Опрос завершён. Используйте /risk_profile, чтобы пройти его снова.")
        return ConversationHandler.END
    
    try:
        answer = int(update.message.text)
        if not 1 <= answer <= len(question.options):
            await update.message.reply_text(
                f"❌ Введите число от 1 до {len(question.options)}:"
            )
            return RISK_PROFILE
        
        score = question.options[answer - 1][1]
        risk_profiler.save_answer(user_id, question.question_id, score)
        
        # Get next question or result
        next_question = risk_profiler.get_next_question(user_id)
        
        if next_question:
            question_number = len(risk_profiler.user_answers[user_id]) + 1
            question_text = risk_profiler.format_question_message(
                next_question,
                (question_number, len(risk_profiler.questions)),
            )
            await update.message.reply_text(question_text, parse_mode='HTML')
            return RISK_PROFILE
        else:
            result = risk_profiler.calculate_risk_profile(user_id)
            user.risk_profile = result['profile']
            user.risk_tolerance = result['risk_tolerance']
            await update.message.reply_text(
                risk_profiler.format_results_message(user_id),
                parse_mode='HTML',
            )
            return ConversationHandler.END
                
    except ValueError:
        await update.message.reply_text(
            f"❌ Введите число от 1 до {len(question.options)}:"
        )
        return RISK_PROFILE

def main():
    """Главная функция для запуска бота"""
    global bot_application, logger
    logger = setup_logging()
    load_credentials()
    
    # Check token
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN не найден в переменных окружения")
        return
    
    logger.info("Telegram bot token is configured")
    
    # Create application with error handling
    try:
        application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
        bot_application = application  # Set global reference for scheduler
        
        # Add error handler for conflicts
        async def error_handler(update, context):
            logger.error(f"Ошибка: {context.error}")
            if "Conflict" in str(context.error):
                logger.warning("Конфликт с другим экземпляром бота. Попробуйте остановить другие процессы.")
        
        application.add_error_handler(error_handler)
        
    except Exception as e:
        logger.error(f"Ошибка при инициализации приложения: {e}")
        return
    
    # Register handlers
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("suggest", suggest_command))
    application.add_handler(CommandHandler("profile", profile_command))
    application.add_handler(CommandHandler("what_to_do", what_to_do_command))
    
    # Conversation handler for rebalance flow
    rebalance_handler = ConversationHandler(
        entry_points=[CommandHandler("rebalance", rebalance_command)],
        states={
            BUDGET_TYPE: [CallbackQueryHandler(budget_type_selected)],
            BUDGET_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, budget_amount_received)],
            RISK_PROFILE: [CallbackQueryHandler(risk_profile_selected)],
            CONFIRMATION: [
                CallbackQueryHandler(start_analysis, pattern="^start_analysis$"),
                CallbackQueryHandler(cancel_analysis, pattern="^cancel$"),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_conversation)]
    )
    
    # Conversation handler for risk profiling
    risk_profile_handler = ConversationHandler(
        entry_points=[CommandHandler("risk_profile", risk_profile_command)],
        states={
            RISK_PROFILE: [MessageHandler(filters.TEXT & ~filters.COMMAND, risk_answer_received)]
        },
        fallbacks=[CommandHandler("cancel", cancel_conversation)]
    )
    
    application.add_handler(rebalance_handler)
    application.add_handler(risk_profile_handler)
    
    # Setup scheduler for daily reports
    scheduler = AsyncIOScheduler()
    
    # Parse daily report time from config
    daily_time = portfolio_config.get("daily_report_time", "08:00")
    hour, minute = map(int, daily_time.split(":"))
    timezone_str = portfolio_config.get("timezone", "Europe/Moscow")
    
    # Add daily job
    if portfolio_config.get("notification_settings", {}).get("send_daily_report", True):
        scheduler.add_job(
            daily_report_job,
            trigger=CronTrigger(hour=hour, minute=minute, timezone=timezone_str),
            id='daily_portfolio_report',
            replace_existing=True
        )
        logger.info(f"Scheduled daily report at {daily_time} {timezone_str}")
    
    try:
        scheduler.start()
        logger.info("Scheduler started")
        logger.info("Starting bot...")
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception:
        logger.exception("Ошибка при запуске бота")
    finally:
        if scheduler.running:
            scheduler.shutdown()
            logger.info("Scheduler shutdown")

if __name__ == '__main__':
    main()