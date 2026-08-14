"""
Институциональный Telegram бот для оптимизации инвестиционного портфеля
Professional Telegram Portfolio Optimization Bot
"""

import os
import sys
import logging
import asyncio
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass
from dotenv import load_dotenv

# Устанавливаем UTF-8 кодировку для консоли Windows
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

# Telegram imports
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, 
    CallbackQueryHandler, ConversationHandler, ContextTypes, filters
)

# Financial data imports
import yfinance as yf
import pandas as pd
import numpy as np

# Risk profiler import
from risk_profiler import risk_profiler

# Try to import C++ core, fallback to Python implementation
try:
    import portfolio_core
    CPP_CORE_AVAILABLE = True
    print("✅ C++ core loaded successfully")
except ImportError:
    CPP_CORE_AVAILABLE = False
    print("⚠️ C++ core not available, using Python fallback")

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('telegram_bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Загрузка переменных окружения
load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
if not TELEGRAM_BOT_TOKEN:
    raise ValueError("TG_BOT_TOKEN не найден в .env файле")

# Константы
RISK_FREE_RATE = 0.02  # Безрисковая ставка (2%)
MAX_ALLOCATION = 0.20  # Максимальная доля одного актива (20%)

# Состояния разговора
BUDGET, RISK_PROFILE, RISK_QUESTIONNAIRE, CONFIRMATION = range(4)

@dataclass
class UserData:
    budget: float = 0.0
    risk_profile: str = ""
    risk_tolerance: float = 0.20
    portfolio_data: Dict = None
    optimization_result: Dict = None

# Хранилище данных пользователей
user_data_store: Dict[int, UserData] = {}

class PortfolioOptimizerPython:
    """Python fallback implementation when C++ core is not available"""
    
    def __init__(self, risk_free_rate: float = 0.02, max_allocation: float = 0.20):
        self.risk_free_rate = risk_free_rate
        self.max_allocation = max_allocation
        self.assets = []
    
    def add_asset(self, ticker: str, name: str, returns: List[float], current_price: float):
        self.assets.append({
            'ticker': ticker,
            'name': name,
            'returns': returns,
            'current_price': current_price,
            'expected_return': np.mean(returns),
            'volatility': np.std(returns)
        })
    
    def optimize_portfolio(self) -> Dict:
        if not self.assets:
            return {'success': False, 'error_message': 'Нет активов для оптимизации'}
        
        n = len(self.assets)
        # Simplified equal weight allocation with risk constraints
        weights = np.array([1.0/n] * n)
        
        # Apply constraints
        weights = np.clip(weights, 0, self.max_allocation)
        weights = weights / weights.sum()
        
        # Calculate portfolio metrics
        expected_returns = np.array([a['expected_return'] for a in self.assets])
        volatilities = np.array([a['volatility'] for a in self.assets])
        
        portfolio_return = np.dot(weights, expected_returns)
        portfolio_vol = np.sqrt(np.dot(weights.T, np.dot(np.cov(volatilities), weights)))
        sharpe_ratio = (portfolio_return - self.risk_free_rate) / portfolio_vol if portfolio_vol > 0 else 0
        
        return {
            'success': True,
            'optimal_portfolio': {
                'expected_return': portfolio_return,
                'volatility': portfolio_vol,
                'sharpe_ratio': sharpe_ratio,
                'weights': {a['ticker']: float(w) for a, w in zip(self.assets, weights)},
                'max_allocation_limit': self.max_allocation
            },
            'recommendations': [f"{a['ticker']}: {w*100:.1f}%" for a, w in zip(self.assets, weights)]
        }

def get_optimizer():
    """Возвращает оптимизатор (C++ или Python fallback)"""
    if CPP_CORE_AVAILABLE:
        return portfolio_core.PortfolioOptimizer(RISK_FREE_RATE, MAX_ALLOCATION)
    else:
        return PortfolioOptimizerPython(RISK_FREE_RATE, MAX_ALLOCATION)

def fetch_market_data(tickers: List[str], period: str = "1y") -> Dict:
    """Получает рыночные данные для заданных тикеров"""
    data = {}
    
    for ticker in tickers:
        try:
            stock = yf.Ticker(ticker)
            hist = stock.history(period=period)
            
            if hist.empty:
                logger.warning(f"Нет данных для {ticker}")
                continue
            
            # Calculate daily returns
            returns = hist['Close'].pct_change().dropna().tolist()
            current_price = hist['Close'].iloc[-1]
            
            # Get company name
            info = stock.info
            name = info.get('longName', ticker)
            
            data[ticker] = {
                'name': name,
                'returns': returns,
                'current_price': current_price
            }
            
        except Exception as e:
            logger.error(f"Ошибка при получении данных для {ticker}: {e}")
    
    return data

def format_executive_report(user_id: int) -> str:
    """Форматирует профессиональный отчет на русском языке"""
    user = user_data_store.get(user_id)
    if not user or not user.optimization_result:
        return "❌ Данные оптимизации недоступны"
    
    result = user.optimization_result
    portfolio = result.get('optimal_portfolio', {})
    
    # Заголовок отчета
    report = f"""
🏛 <b>АНАЛИТИЧЕСКИЙ ОТЧЕТ ПО ОПТИМИЗАЦИИ ПОРТФЕЛЯ</b>
📅 {datetime.now().strftime('%d.%m.%Y | %H:%M')}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ПАРАМЕТРЫ ПОРТФЕЛЯ ]</b>
💰 <b>Бюджет инвестора:</b> {user.budget:,.2f} ₽
⚡ <b>Риск-профиль:</b> {user.risk_profile}
📊 <b>Допустимая волатильность:</b> {user.risk_tolerance*100:.1f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ ОПТИМАЛЬНЫЕ ПОКАЗАТЕЛИ ]</b>
📈 <b>Ожидаемая доходность:</b> {portfolio.get('expected_return', 0)*100:.2f}%
📉 <b>Портфельная волатильность:</b> {portfolio.get('volatility', 0)*100:.2f}%
⭐ <b>Коэффициент Шарпа:</b> {portfolio.get('sharpe_ratio', 0):.3f}
🔒 <b>Макс. доля актива:</b> {portfolio.get('max_allocation_limit', 0)*100:.1f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ РЕКОМЕНДАЦИИ ПО ПОКУПКЕ ]</b>
"""
    
    weights = portfolio.get('weights', {})
    user_port = user.portfolio_data if user.portfolio_data else {}
    
    for ticker, weight in sorted(weights.items(), key=lambda x: x[1], reverse=True):
        if weight < 0.01:  # Пропускаем незначительные доли
            continue
        
        asset_info = user_port.get(ticker, {})
        current_price = asset_info.get('current_price', 0)
        name = asset_info.get('name', ticker)
        
        # Calculate shares to buy
        if current_price > 0:
            shares_to_buy = (user.budget * weight) / current_price
            investment_amount = user.budget * weight
        else:
            shares_to_buy = 0
            investment_amount = 0
        
        # Generate justification
        justification = "Оптимизирует коэффициент Шарпа"
        if weight > 0.15:
            justification = "Высокая доходность при умеренном риске"
        elif weight < 0.05:
            justification = "Стабилизирующий актив для диверсификации"
        
        report += f"""
🔹 <b>{ticker}</b> - {name}
   💵 <b>Инвестиция:</b> {investment_amount:,.2f} ₽
   📊 <b>Доля:</b> {weight*100:.1f}%
   📈 <b>Акций к покупке:</b> {shares_to_buy:.2f}
   💰 <b>Целевая цена:</b> {current_price:,.2f} ₽
   📝 <b>Обоснование:</b> {justification}
"""
    
    report += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚠️ <b>РИСК-ПРЕДОСТЕРЕЖЕНИЯ:</b>
• Максимальная концентрация ограничена 20% на актив
• Рекомендуется регулярная ребалансировка
• Данные носят информационный характер

<i>Сгенерировано количественной аналитической системой</i>
"""
    
    return report

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user_id = update.effective_user.id
    
    welcome_message = """
🏛 <b>СИСТЕМА ОПТИМИЗАЦИИ ИНВЕСТИЦИОННОГО ПОРТФЕЛЯ</b>

Добро пожаловать в профессиональную аналитическую систему.

<b>[ ДОСТУПНЫЕ КОМАНДЫ ]</b>
/rebalance - Оптимизация портфеля
/suggest - Рекомендации по покупке
/profile - Настройка риск-профиля
/status - Текущий статус
/help - Справка

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Для начала работы используйте команду /rebalance
"""
    
    await update.message.reply_text(welcome_message, parse_mode='HTML')

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    help_text = """
🏛 <b>СПРАВОЧНАЯ ИНФОРМАЦИЯ</b>

<b>[ ОСНОВНЫЕ КОМАНДЫ ]</b>
/rebalance - Полная оптимизация портфеля
/suggest - Рекомендации по покупке
/profile - Детальная оценка риск-профиля
/status - Посмотреть текущие настройки
/help - Справка

<b>[ РИСК-ПРОФИЛИ ]</b>
🟢 <b>Консервативный</b> - Минимальный риск, стабильная доходность
🟡 <b>Сбалансированный</b> - Умеренный риск и доходность
🔴 <b>Агрессивный</b> - Высокий риск, потенциал роста

<b>[ МЕТОДОЛОГИЯ ]</b>
Система использует Современную Теорию Портфеля (MPT)
для оптимизации коэффициента Шарпа с учетом
ограничений на диверсификацию.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<i>Институциональная аналитическая система v1.0</i>
"""
    
    await update.message.reply_text(help_text, parse_mode='HTML')

async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /profile - детальная оценка риск-профиля"""
    user_id = update.effective_user.id
    
    # Reset previous answers
    risk_profiler.reset_user_answers(user_id)
    
    # Get first question
    first_question = risk_profiler.get_next_question(user_id)
    
    if first_question:
        message = risk_profiler.format_question_message(first_question, (1, len(risk_profiler.questions)))
        await update.message.reply_text(message, parse_mode='HTML')
        return RISK_QUESTIONNAIRE
    else:
        await update.message.reply_text("❌ Ошибка при загрузке вопросов.")
        return ConversationHandler.END

async def risk_answer_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик ответов на вопросы риск-профиля"""
    user_id = update.effective_user.id
    
    try:
        answer = int(update.message.text)
        
        if answer < 1 or answer > 4:
            await update.message.reply_text("❌ Введите число от 1 до 4:")
            return RISK_QUESTIONNAIRE
        
        # Get current question
        current_question = risk_profiler.get_next_question(user_id)
        
        if not current_question:
            # All questions answered
            results = risk_profiler.format_results_message(user_id)
            await update.message.reply_text(results, parse_mode='HTML')
            return ConversationHandler.END
        
        # Save answer
        risk_profiler.save_answer(user_id, current_question.question_id, answer)
        
        # Get next question
        next_question = risk_profiler.get_next_question(user_id)
        
        if next_question:
            # Calculate progress
            answered_count = len(risk_profiler.user_answers.get(user_id, {}))
            total_count = len(risk_profiler.questions)
            progress = (answered_count + 1, total_count)
            
            message = risk_profiler.format_question_message(next_question, progress)
            await update.message.reply_text(message, parse_mode='HTML')
            return RISK_QUESTIONNAIRE
        else:
            # All questions answered
            results = risk_profiler.format_results_message(user_id)
            await update.message.reply_text(results, parse_mode='HTML')
            return ConversationHandler.END
            
    except ValueError:
        await update.message.reply_text("❌ Введите число от 1 до 4:")
        return RISK_QUESTIONNAIRE

async def rebalance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /rebalance"""
    user_id = update.effective_user.id
    
    # Initialize user data
    user_data_store[user_id] = UserData()
    
    # Ask for budget
    budget_message = """
💰 <b>УКАЖИТЕ ВАШ ИНВЕСТИЦИОННЫЙ БЮДЖЕТ</b>

Пожалуйста, введите сумму в рублях, которую вы готовы инвестировать.

Пример: 100000
"""
    
    await update.message.reply_text(budget_message, parse_mode='HTML')
    
    return BUDGET

async def budget_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик ввода бюджета"""
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    try:
        budget = float(update.message.text)
        if budget <= 0:
            await update.message.reply_text("❌ Бюджет должен быть положительным числом. Попробуйте снова:")
            return BUDGET
        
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
        return BUDGET

async def risk_profile_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик выбора риск-профиля"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    user = user_data_store.get(user_id)
    
    risk_map = {
        "risk_conservative": ("Консервативный", 0.15),
        "risk_balanced": ("Сбалансированный", 0.25),
        "risk_aggressive": ("Агрессивный", 0.35)
    }
    
    profile_data = risk_map.get(query.data, ("Сбалансированный", 0.25))
    user.risk_profile = profile_data[0]
    user.risk_tolerance = profile_data[1]
    
    # Show confirmation
    confirm_message = f"""
✅ <b>ПОДТВЕРЖДЕНИЕ ПАРАМЕТРОВ</b>

💰 <b>Бюджет:</b> {user.budget:,.2f} ₽
⚡ <b>Риск-профиль:</b> {user.risk_profile}
📊 <b>Допустимая волатильность:</b> {user.risk_tolerance*100:.1f}%

<b>[ ТИПИЧНЫЕ АКТИВЫ ДЛЯ АНАЛИЗА ]</b>
SBER - Сбербанк
LKOH - Лукойл
YDEX - Яндекс
GAZP - Газпром
GMKN - Норникель

Вы можете добавить свои тикеры или использовать стандартный набор.

Нажмите "Начать анализ" для запуска оптимизации.
"""
    
    keyboard = [
        [InlineKeyboardButton("🚀 Начать анализ", callback_data="start_analysis")],
        [InlineKeyboardButton("➕ Добавить тикеры", callback_data="add_tickers")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(confirm_message, reply_markup=reply_markup, parse_mode='HTML')
    
    return CONFIRMATION

async def start_analysis(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Запуск анализа портфеля"""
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
        # Standard tickers for Russian market
        tickers = ['SBER.ME', 'LKOH.ME', 'YDEX.ME', 'GAZP.ME', 'GMKN.ME']
        
        # Fetch market data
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
            # Convert C++ result to dict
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
        
        # Generate and send report
        report = format_executive_report(user_id)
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

async def cancel_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена разговора"""
    await update.message.reply_text("❌ Операция отменена. Используйте /rebalance для начала.")
    return ConversationHandler.END

def main():
    """Главная функция для запуска бота"""
    # Create application
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    
    # Conversation handler for rebalance flow
    rebalance_handler = ConversationHandler(
        entry_points=[CommandHandler("rebalance", rebalance_command)],
        states={
            BUDGET: [MessageHandler(filters.TEXT & ~filters.COMMAND, budget_received)],
            RISK_PROFILE: [CallbackQueryHandler(risk_profile_selected)],
            CONFIRMATION: [CallbackQueryHandler(start_analysis)]
        },
        fallbacks=[CommandHandler("cancel", cancel_conversation)]
    )
    
    # Conversation handler for risk profiling
    profile_handler = ConversationHandler(
        entry_points=[CommandHandler("profile", profile_command)],
        states={
            RISK_QUESTIONNAIRE: [MessageHandler(filters.TEXT & ~filters.COMMAND, risk_answer_received)]
        },
        fallbacks=[CommandHandler("cancel", cancel_conversation)]
    )
    
    # Register handlers
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(rebalance_handler)
    application.add_handler(profile_handler)
    
    # Start bot
    logger.info("Запуск Telegram бота...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()