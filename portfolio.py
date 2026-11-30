import os
import sys
import requests
import time
import logging
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

from logging.handlers import RotatingFileHandler


logger = logging.getLogger(__name__)
TINKOFF_TOKEN = None
TG_BOT_TOKEN = None
TG_CHAT_ID = None


def setup_logging():
    """Настройка улучшенного логирования с ротацией"""
    # Создаем formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # File handler с ротацией (максимум 5MB, храним 3 файла)
    file_handler = RotatingFileHandler(
        'portfolio_monitor.log',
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

def load_credentials():
    global TINKOFF_TOKEN, TG_BOT_TOKEN, TG_CHAT_ID

    load_dotenv()
    try:
        from secure_storage import init_tokens_from_env, get_token
        init_tokens_from_env()
        TINKOFF_TOKEN = get_token("TINKOFF_TOKEN")
        TG_BOT_TOKEN = get_token("TELEGRAM_BOT_TOKEN")
        TG_CHAT_ID = get_token("TG_CHAT_ID")
    except ImportError:
        logger.warning("Secure storage not available, using environment variables")

    TINKOFF_TOKEN = TINKOFF_TOKEN or os.getenv("TINKOFF_TOKEN")
    TG_BOT_TOKEN = TG_BOT_TOKEN or os.getenv("TG_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
    TG_CHAT_ID = TG_CHAT_ID or os.getenv("TG_CHAT_ID")

# ==============================================================================
# МАТРИЦА РИСК-МЕНЕДЖМЕНТА
# ------------------------------------------------------------------------------
# АНАЛИТИКА: Целевые веса (Target Weights). Алгоритм использует эту матрицу 
# для вычисления дельты (weight_diff), чтобы минимизировать дисперсию портфеля
# и ребалансировать активы, продавая переоцененные и покупая недооцененные.
# ==============================================================================
TARGET_ALLOCATION = {
    'SBER': 25.0,  # Высокая бета (двигатель роста)
    'LKOH': 20.0,  # Дивидендный якорь
    'YDEX': 15.0,  # Технологический сектор (волатильность)
    'TGLD': 15.0,  # Хедж от инфляции (обратная корреляция с рынком)
    'LQDT': 25.0   # Безрисковая ликвидность (сухой порох для просадок)
}

# ==============================================================================
# БЛОК ИНТЕГРАЦИИ (TELEGRAM)
# ==============================================================================
def send_telegram_message(text):
    """
    Отправка метрик по API Telegram.
    АНАЛИТИКА: Изолированный I/O модуль. Используется timeout=10 для предотвращения
    Deadlock-ситуаций (зависания потока выполнения), если сервер TG не отвечает.
    """
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TG_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        logger.info("[OK] Отчет успешно отправлен в Telegram!")
    except requests.exceptions.Timeout:
        logger.error("[ERROR] Таймаут при отправке в Telegram")
    except requests.exceptions.RequestException as e:
        logger.error(f"[ERROR] Ошибка сетевого уровня (Telegram API): {e}")
    except Exception as e:
        logger.error(f"[ERROR] Неожиданная ошибка при отправке в Telegram: {e}")

def send_telegram_photo(image_bytes, caption=""):
    """
    Отправка изображения в Telegram.
    """
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto"
    
    files = {
        'photo': ('graph.png', image_bytes, 'image/png')
    }
    
    data = {
        "chat_id": TG_CHAT_ID,
        "caption": caption,
        "parse_mode": "HTML"
    }
    
    try:
        resp = requests.post(url, files=files, data=data, timeout=30)
        resp.raise_for_status()
        logger.info("[OK] График успешно отправлен в Telegram!")
        return True
    except requests.exceptions.Timeout:
        logger.error("[ERROR] Таймаут при отправке графика в Telegram")
        return False
    except requests.exceptions.RequestException as e:
        logger.error(f"[ERROR] Ошибка сетевого уровня при отправке графика: {e}")
        return False
    except Exception as e:
        logger.error(f"[ERROR] Неожиданная ошибка при отправке графика: {e}")
        return False

def format_tg_report(portfolio_data, total_value, total_profit, risk_report=None):
    """
    ГЛУБОКАЯ АНАЛИТИКА ФОРМАТИРОВАНИЯ (UI/UX РЕДИЗАЙН):
    1. Использование тегов <code> создает моноширинный шрифт (как в терминале), 
       чтобы цифры не "прыгали" по ширине экрана.
    2. Разделение на логические блоки: Executive Metrics (сводка) и Allocation.
    3. Агрегация сигналов: алгоритм сам собирает блок 'ACTION REQUIRED', 
       чтобы трейдеру не нужно было вчитываться в каждую строчку, если везде HOLD.
    4. Строгое выравнивание нулей (например, 05.1f%), чтобы проценты стояли ровно друг под другом.
    """
    now = datetime.now().strftime("%d.%m.%Y | %H:%M UTC")
    
    # Шапка отчета на русском
    report = f"🏛 <b>ОТЧЕТ ПОРТФЕЛЯ</b>\n"
    report += f"⏱ <code>{now}</code>\n\n"
    
    # Блок общих метрик
    total_emoji = "🟩" if total_profit > 0 else "🟥"
    report += "<b>[ ОСНОВНЫЕ ПОКАЗАТЕЛИ ]</b>\n"
    report += f"🔹 <b>Стоимость</b>: <code>{total_value:,.2f} ₽</code>\n".replace(',', ' ')
    report += f"🔹 <b>Прибыль</b>: {total_emoji} <code>{total_profit:+,.2f} ₽</code>\n".replace(',', ' ')
    
    # Добавляем метрики риска если доступны
    if risk_report:
        risk_metrics = risk_report['risk_metrics']
        var_95 = risk_metrics['portfolio_var_95']
        max_loss = risk_metrics['max_potential_loss']
        if var_95 is None or max_loss is None:
            report += "🔹 <b>Риск:</b> недостаточно исторических данных\n"
        else:
            risk_emoji = "🟡" if var_95 > 0.05 else "🟢"
            report += f"🔹 <b>VaR (95%)</b>: {risk_emoji} <code>{var_95:.2%}</code>\n"
            report += f"🔹 <b>Макс. убыток</b>: <code>{max_loss:,.2f} ₽</code>\n".replace(',', ' ')
    
    report += "\n"
    
    # Блок позиций
    report += "<b>[ РАСПРЕДЕЛЕНИЕ ПОРТФЕЛЯ ]</b>\n"
    
    alerts = [] # Стек активных ордеров
    
    for item in portfolio_data:
        pnl_emoji = "🟩" if item['profit_pct'] > 0 else ("🟥" if item['profit_pct'] < 0 else "⬜")
        name = item['name'].replace('<', '').replace('>', '') 
        
        # Вычисление дельты (отклонения от идеального портфеля)
        delta = item['weight'] - item['target']
        delta_str = f"{delta:+.1f}%"
        
        # Перевод решений на русский
        decision_ru = item['decision']
        if "BUY" in decision_ru:
            decision_ru = decision_ru.replace("BUY", "ПОКУПАТЬ")
        elif "SELL" in decision_ru:
            decision_ru = decision_ru.replace("SELL", "ПРОДАВАТЬ")
        elif "HOLD" in decision_ru:
            decision_ru = "ДЕРЖАТЬ"
        elif "WAIT" in decision_ru:
            decision_ru = "ОЖИДАТЬ"
        elif "TAKE PROFIT" in decision_ru:
            decision_ru = "ЗАБРАТЬ ПРИБЫЛЬ"
        elif "STOP LOSS" in decision_ru:
            decision_ru = "СТОП-ЛОСС"
        elif "REBALANCE" in decision_ru:
            decision_ru = decision_ru.replace("REBALANCE", "РЕБАЛАНС")
        
        # Сборка карточки актива
        report += f"<b>{item['ticker']}</b> <i>({name})</i>\n"
        report += f"├ ⚖️ Доля: <code>{item['weight']:04.1f}%</code> (Цель: <code>{item['target']:04.1f}%</code> | Δ <code>{delta_str}</code>)\n"
        report += f"├ 📊 P&L: {pnl_emoji} <code>{item['profit_pct']:+05.1f}%</code>\n"
        report += f"└ ⚡️ Решение: <b>{decision_ru}</b>\n\n"
        
        # Если сигнал требует вмешательства, закидываем в массив алертов
        if item['decision'] not in ["HOLD", "WAIT (BEAR TREND)"]:
            alerts.append(f"⚠️ <b>{item['ticker']}</b>: {decision_ru}")
            
    # Блок выжимки действий (Attention Routing)
    if alerts:
        report += "<b>[ ТРЕБУЕТСЯ ДЕЙСТВИЕ ]</b>\n"
        report += "\n".join(alerts)
    else:
        report += "<b>[ СТАТУС СИСТЕМЫ ]</b>\n"
        report += "✅ Все показатели в норме."
    
    # Добавляем рекомендации по рискам
    if risk_report and risk_report.get('recommendations'):
        # Перевод рекомендаций на русский
        ru_recommendations = []
        for rec in risk_report['recommendations']:
            if "diversification" in rec.lower():
                ru_recommendations.append("⚠️ Высокий уровень риска - рассмотрите диверсификацию")
            elif "volatility" in rec.lower():
                ru_recommendations.append("⚠️ Высокая волатильность - возможно, стоит увеличить долю защитных активов")
            else:
                ru_recommendations.append(rec)
        
        report += "\n\n<b>[ РИСК-АЛЕРТЫ ]</b>\n"
        report += "\n".join(ru_recommendations)
        
    return report

# ==============================================================================
# БЛОК РАБОТЫ С БИРЖЕЙ (TINKOFF INVEST API)
# ==============================================================================
def get_headers():
    return {'Authorization': f'Bearer {TINKOFF_TOKEN}', 'Accept': 'application/json', 'Content-Type': 'application/json'}

def parse_money(money_dict):
    """
    АНАЛИТИКА: Преобразование банковского формата (Quotation) в Float. 
    Брокер хранит деньги как 'целые + нано-единицы', чтобы избежать проблем 
    с плавающей точкой (IEEE 754) при финансовых операциях.
    """
    if not money_dict:
        return 0.0
    try:
        units = int(money_dict.get('units', 0))
        nano = int(money_dict.get('nano', 0))
        return units + (nano / 1_000_000_000)
    except (ValueError, TypeError) as e:
        logger.warning(f"Ошибка парсинга денежного значения: {e}")
        return 0.0

def get_instrument_info(figi):
    url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.InstrumentsService/GetInstrumentBy"
    try:
        resp = requests.post(url, headers=get_headers(), json={"idType": "INSTRUMENT_ID_TYPE_FIGI", "id": figi, "classCode": ""}, timeout=10)
        resp.raise_for_status()
        if resp.status_code == 200:
            inst = resp.json().get('instrument', {})
            return inst.get('ticker', figi), inst.get('name', 'Неизвестно')
    except requests.exceptions.Timeout:
        logger.warning(f"Таймаут при получении информации об инструменте {figi}")
    except requests.exceptions.RequestException as e:
        logger.warning(f"Ошибка сети при получении информации об инструменте {figi}: {e}")
    except Exception as e:
        logger.warning(f"Неожиданная ошибка при получении информации об инструменте {figi}: {e}")
    return figi, "Неизвестно"

def get_historical_candles(figi, days_back=30):
    url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.MarketDataService/GetCandles"
    now = datetime.now(timezone.utc)
    past = now - timedelta(days=days_back)
    payload = {
        "figi": figi,
        "from": past.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "to": now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "interval": "CANDLE_INTERVAL_DAY"
    }
    try:
        resp = requests.post(url, headers=get_headers(), json=payload, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('candles', [])
    except Exception as e:
        logger.error(f"Ошибка получения свечей для {figi}: {e}")
    return []

# ==============================================================================
# МОДУЛЬ ТЕХНИЧЕСКОГО АНАЛИЗА (УПРОЩЕННЫЙ)
# ==============================================================================
class TechnicalIndicators:
    """
    Упрощенный модуль технического анализа для базовых сигналов.
    Только базовые индикаторы для ребалансировки, без ML-прогнозов.
    """
    
    @staticmethod
    def calculate_rsi(prices, period=14):
        """
        Индекс относительной силы (RSI) - базовый индикатор
        """
        if len(prices) < period + 1:
            return 50  # Нейтральное значение
        
        deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
        gains = [d for d in deltas if d > 0]
        losses = [-d for d in deltas if d < 0]
        
        if not gains or not losses:
            return 50
        
        avg_gain = sum(gains[-period:]) / period
        avg_loss = sum(losses[-period:]) / period
        
        if avg_loss == 0:
            return 100
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        return rsi

# ==============================================================================
# МОДУЛЬ ВИЗУАЛИЗАЦИИ
# ==============================================================================
class PortfolioVisualizer:
    """
    Модуль для визуализации данных портфеля и технических индикаторов.
    Генерирует графики для анализа и принятия решений.
    """
    
    @staticmethod
    def setup_charts_style():
        """Настройка стиля графиков для финансовой отчетности"""
        plt.style.use('seaborn-v0_8-darkgrid')
        plt.rcParams['figure.figsize'] = (12, 8)
        plt.rcParams['font.size'] = 10
        plt.rcParams['axes.labelsize'] = 12
        plt.rcParams['axes.titlesize'] = 14
        plt.rcParams['xtick.labelsize'] = 10
        plt.rcParams['ytick.labelsize'] = 10
    
    @staticmethod
    def plot_portfolio_allocation(portfolio_data, total_value):
        """
        Круговая диаграмма распределения портфеля
        Возвращает байты изображения для отправки в Telegram
        """
        try:
            labels = [f"{item['ticker']} ({item['weight']:.1f}%)" for item in portfolio_data]
            sizes = [item['weight'] for item in portfolio_data]
            colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd']
            
            fig, ax = plt.subplots(figsize=(10, 8))
            wedges, texts, autotexts = ax.pie(sizes, labels=labels, colors=colors[:len(sizes)], 
                                              autopct='%1.1f%%', startangle=90)
            
            ax.set_title(f'Распределение портфеля\nВсего: {total_value:,.2f} ₽'.replace(',', ' '), 
                        fontsize=16, fontweight='bold')
            
            # Добавляем легенду с целевыми весами
            legend_labels = [f"{item['ticker']}: Цель {item['target']}%" for item in portfolio_data]
            ax.legend(wedges, legend_labels, title="Целевые веса", loc="center left", bbox_to_anchor=(1, 0, 0.5, 1))
            
            plt.tight_layout()
            
            # Сохраняем в буфер вместо файла
            from io import BytesIO
            buf = BytesIO()
            plt.savefig(buf, format='png', dpi=300, bbox_inches='tight')
            buf.seek(0)
            plt.close()
            
            logger.info("График распределения создан для отправки")
            return buf.getvalue()
        except Exception as e:
            logger.error(f"Ошибка при создании графика распределения: {e}")
            return None
    

    
    @staticmethod
    def plot_performance_chart(portfolio_data):
        """
        График производительности портфеля (PnL по активам)
        Возвращает байты изображения для отправки в Telegram
        """
        try:
            tickers = [item['ticker'] for item in portfolio_data]
            profits = [item['profit_pct'] for item in portfolio_data]
            
            colors = ['green' if p > 0 else 'red' for p in profits]
            
            fig, ax = plt.subplots(figsize=(12, 6))
            bars = ax.bar(tickers, profits, color=colors, alpha=0.7, edgecolor='black')
            
            ax.set_title('Производительность портфеля по активам', fontsize=14, fontweight='bold')
            ax.set_ylabel('Прибыль/Убыток (%)')
            ax.set_xlabel('Тикер')
            ax.axhline(y=0, color='black', linestyle='-', linewidth=0.5)
            ax.grid(True, alpha=0.3, axis='y')
            
            # Добавляем значения над столбцами
            for bar in bars:
                height = bar.get_height()
                ax.text(bar.get_x() + bar.get_width()/2., height,
                       f'{height:+.1f}%',
                       ha='center', va='bottom' if height > 0 else 'top')
            
            plt.xticks(rotation=45)
            plt.tight_layout()
            
            # Сохраняем в буфер вместо файла
            from io import BytesIO
            buf = BytesIO()
            plt.savefig(buf, format='png', dpi=300, bbox_inches='tight')
            buf.seek(0)
            plt.close()
            
            logger.info("График производительности создан для отправки")
            return buf.getvalue()
        except Exception as e:
            logger.error(f"Ошибка при создании графика производительности: {e}")
            return None

# ==============================================================================
# МОДУЛЬ УПРАВЛЕНИЯ РИСКАМИ
# ==============================================================================
class RiskManager:
    """
    Модуль для оценки финансовых рисков портфеля.
    Включает VaR (Value at Risk) и другие метрики риска.
    """
    
    @staticmethod
    def calculate_returns(prices):
        """Расчет доходности для временного ряда"""
        if len(prices) < 2:
            return []
        returns = []
        for i in range(1, len(prices)):
            if prices[i - 1] != 0 and np.isfinite(prices[i - 1]) and np.isfinite(prices[i]):
                returns.append((prices[i] - prices[i-1]) / prices[i-1])
        return returns
    
    @staticmethod
    def calculate_var(returns, confidence_level=0.95):
        """
        Value at Risk (VaR) - мера риска потерь портфеля.
        Показывает максимальный убыток при заданном уровне доверия.
        """
        if not returns:
            return 0.0
        if not 0 < confidence_level < 1:
            raise ValueError("Confidence level must be between 0 and 1")
        
        returns_array = np.array(returns)
        if not np.isfinite(returns_array).all():
            raise ValueError("Returns must contain only finite values")
        var = np.percentile(returns_array, (1 - confidence_level) * 100)
        return max(0.0, -float(var))
    
    @staticmethod
    def calculate_cvar(returns, confidence_level=0.95):
        """
        Conditional VaR (Expected Shortfall) - средний убыток при превышении VaR.
        Более консервативная метрика риска.
        """
        if not returns:
            return 0.0
        if not 0 < confidence_level < 1:
            raise ValueError("Confidence level must be between 0 and 1")
        
        returns_array = np.array(returns)
        if not np.isfinite(returns_array).all():
            raise ValueError("Returns must contain only finite values")
        var = np.percentile(returns_array, (1 - confidence_level) * 100)
        cvar = returns_array[returns_array <= var].mean()
        return max(0.0, -float(cvar))
    
    @staticmethod
    def calculate_volatility(returns):
        """Стандартное отклонение доходности (волатильность)"""
        if not returns:
            return 0.0
        return np.std(returns) * np.sqrt(252)  # Годовая волатильность
    
    @staticmethod
    def assess_portfolio_risk(portfolio_data, total_value):
        """
        Комплексная оценка риска портфеля
        """
        risk_report = {
            "total_value": total_value,
            "risk_metrics": {},
            "asset_risks": {},
            "recommendations": []
        }
        
        available_returns = []
        
        for asset in portfolio_data:
            ticker = asset['ticker']
            weight = asset['weight'] / 100  # Конвертация в долю
            returns = asset.get('returns', [])
            if not returns:
                risk_report["asset_risks"][ticker] = {
                    "weight": weight,
                    "var_95": None,
                    "volatility": None,
                    "risk_level": "UNKNOWN",
                }
                continue

            var = RiskManager.calculate_var(returns)
            volatility = RiskManager.calculate_volatility(returns)
            available_returns.append((weight, returns))
            risk_report["asset_risks"][ticker] = {
                "weight": weight,
                "var_95": var,
                "volatility": volatility,
                "risk_level": "HIGH" if var > 0.05 else ("MEDIUM" if var > 0.02 else "LOW")
            }

        total_weight = sum(weight for weight, _ in available_returns)
        missing_weight = sum(
            asset['weight'] / 100
            for asset in portfolio_data
            if not asset.get('returns') and asset['weight'] > 0
        )
        if not available_returns or total_weight <= 0 or missing_weight > 1e-12:
            risk_report["risk_metrics"] = {
                "portfolio_var_95": None,
                "portfolio_volatility": None,
                "max_potential_loss": None,
                "risk_score": None,
            }
            risk_report["recommendations"].append(
                "Недостаточно исторических данных для оценки риска."
            )
            return risk_report

        observation_count = min(len(returns) for _, returns in available_returns)
        portfolio_returns = [
            sum(
                weight / total_weight * returns[-observation_count + index]
                for weight, returns in available_returns
            )
            for index in range(observation_count)
        ]
        portfolio_var = RiskManager.calculate_var(portfolio_returns)
        portfolio_volatility = RiskManager.calculate_volatility(portfolio_returns)
        risk_report["risk_metrics"] = {
            "portfolio_var_95": portfolio_var,
            "portfolio_volatility": portfolio_volatility,
            "max_potential_loss": total_value * portfolio_var,
            "risk_score": min(100, portfolio_volatility * 100),
        }
        
        # Рекомендации по управлению рисками
        if portfolio_var > 0.05:
            risk_report["recommendations"].append("⚠️ Высокий уровень риска - рассмотрите диверсификацию")
        if portfolio_volatility > 0.3:
            risk_report["recommendations"].append("⚠️ Высокая волатильность - возможно, стоит увеличить долю защитных активов")
        
        return risk_report

# ==============================================================================
# ЯДРО АНАЛИТИКИ И ПРИНЯТИЯ РЕШЕНИЙ (DECISION ENGINE)
# ==============================================================================
def get_smart_decision(ticker, current_weight, profit_pct, candles):
    """
    Упрощенная логика принятия решений на основе ребалансировки и базовых сигналов.
    Без ML-прогнозов, только классические подходы.
    """
    clean_ticker = ticker.replace('@', '')
    target_weight = TARGET_ALLOCATION.get(clean_ticker, 0.0)
    weight_diff = current_weight - target_weight
    
    # Базовый RSI для простых сигналов
    rsi = 50
    if len(candles) >= 15:
        closes = [parse_money(c.get('close')) for c in candles]
        rsi = TechnicalIndicators.calculate_rsi(closes)
    
    logger.info(f"{clean_ticker} - RSI: {rsi:.1f}, Weight diff: {weight_diff:+.1f}%")

    # ПАССИВНЫЕ ИНСТРУМЕНТЫ (Фонды) - только ребалансировка
    if clean_ticker in ['LQDT', 'TGLD']:
        if weight_diff < -5.0: return "REBALANCE (BUY)"
        elif weight_diff > 5.0: return "REBALANCE (SELL)"
        return "HOLD"

    # АГРЕССИВНЫЕ ИНСТРУМЕНТЫ (Акции) - базовая логика
    if profit_pct >= 15.0: 
        return "TAKE PROFIT (SELL)"
    
    if profit_pct <= -10.0: 
        return "STOP LOSS (SELL)"
    
    # Ребалансировка
    if weight_diff < -4.0:
        return "BUY (REBALANCE)"
    elif weight_diff > 4.0:
        return "SELL (REBALANCE)"
    
    # Базовые RSI сигналы
    if rsi < 30:
        return "BUY (OVERSOLD)"
    elif rsi > 70:
        return "SELL (OVERBOUGHT)"
        
    return "HOLD"

# ==============================================================================
# MAIN EVENT LOOP
# ==============================================================================
def main():
    global logger
    logger = setup_logging()
    if sys.platform == 'win32':
        import codecs

        sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
        sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

    load_credentials()
    if not TINKOFF_TOKEN or not TG_BOT_TOKEN or not TG_CHAT_ID:
        logger.error("Ключи TINKOFF_TOKEN, TG_BOT_TOKEN и TG_CHAT_ID должны быть настроены.")
        return

    logger.info("Инициализация алгоритма. Установка соединения с API...")
    
    # 1. АВТОРИЗАЦИЯ
    try:
        resp = requests.post("https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.UsersService/GetAccounts", headers=get_headers(), json={}, timeout=10)
        resp.raise_for_status()
        accounts = resp.json().get('accounts', [])
        logger.info(f"Получено {len(accounts)} счетов")
    except requests.exceptions.RequestException as e:
        logger.error(f"Ошибка сети при запросе счетов: {e}")
        return
    except Exception as e: 
        logger.error(f"Неожиданная ошибка при запросе счетов: {e}")
        return
        
    account_id = next((acc.get('id') for acc in accounts if acc.get('status') == 'ACCOUNT_STATUS_OPEN'), None)
    if not account_id: 
        logger.error("Активный счет не обнаружен. Проверьте права токена.")
        return
    
    logger.info(f"Используется счет: {account_id}")

    # 2. ПОЛУЧЕНИЕ СЛЕПКА ПОРТФЕЛЯ
    try:
        resp = requests.post("https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.OperationsService/GetPortfolio", headers=get_headers(), json={"accountId": account_id}, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.RequestException as e:
        logger.error(f"Ошибка сети при запросе портфеля: {e}")
        return
    except Exception as e: 
        logger.error(f"Неожиданная ошибка при запросе портфеля: {e}")
        return

    positions = data.get('positions', [])
    logger.info(f"Найдено {len(positions)} позиций в портфеле")
    
    portfolio_data = []
    total_portfolio_value = 0.0
    total_profit_rub = 0.0

    # АНАЛИТИКА: Двухпроходной алгоритм (O(N) * 2). 
    # Первый проход: вычисление AUM (Assets Under Management) для определения долей.
    for pos in positions:
        if pos.get('instrumentType') in ['share', 'etf']:
            qty = parse_money(pos.get('quantity'))
            price = parse_money(pos.get('currentPrice'))
            total_portfolio_value += (qty * price)

    logger.info(f"Общая стоимость портфеля: {total_portfolio_value:,.2f} RUB")

    # Второй проход: сбор метрик и вызов логики принятия решений.
    for pos in positions:
        if pos.get('instrumentType') not in ['share', 'etf']: continue
            
        figi = pos.get('figi')
        ticker, name = get_instrument_info(figi)
        clean_ticker = ticker.replace('@', '')
        
        quantity = parse_money(pos.get('quantity'))
        current_price = parse_money(pos.get('currentPrice'))
        expected_yield = parse_money(pos.get('expectedYield'))
        current_value = current_price * quantity
        
        # АНАЛИТИКА: Вычисление базы себестоимости с защитой от деления на ноль.
        invested_value = current_value - expected_yield
        profit_pct = (expected_yield / invested_value * 100) if invested_value > 0 else 0
        current_weight = (current_value / total_portfolio_value * 100) if total_portfolio_value > 0 else 0
        
        total_profit_rub += expected_yield
        
        candles = get_historical_candles(figi, days_back=30)
        closes = [parse_money(candle.get('close')) for candle in candles]
        returns = RiskManager.calculate_returns(closes)
        decision = get_smart_decision(clean_ticker, current_weight, profit_pct, candles)
        
        portfolio_data.append({
            'ticker': clean_ticker,
            'name': name[:12],
            'weight': current_weight,
            'target': TARGET_ALLOCATION.get(clean_ticker, 0),
            'profit_pct': profit_pct,
            'returns': returns,
            'decision': decision
        })
        time.sleep(0.1) # Rate-limiting защита от 429 Too Many Requests

    # Сортировка по весу актива (по убыванию)
    portfolio_data.sort(key=lambda x: x['weight'], reverse=True)

    # Расчет рисков портфеля
    risk_report = RiskManager.assess_portfolio_risk(portfolio_data, total_portfolio_value)
    var_95 = risk_report['risk_metrics']['portfolio_var_95']
    max_loss = risk_report['risk_metrics']['max_potential_loss']
    if var_95 is None or max_loss is None:
        logger.warning("Недостаточно исторических данных для оценки риска портфеля")
    else:
        logger.info(f"VaR (95%): {var_95:.2%}")
        logger.info(f"Потенциальный макс. убыток: {max_loss:,.2f} RUB")

    logger.info("Расчеты завершены. Отправка payload-сигнала в Telegram...")
    tg_text = format_tg_report(portfolio_data, total_portfolio_value, total_profit_rub, risk_report)
    send_telegram_message(tg_text)
    
    # Создание и отправка графиков в Telegram
    try:
        PortfolioVisualizer.setup_charts_style()
        
        # График распределения портфеля
        allocation_chart = PortfolioVisualizer.plot_portfolio_allocation(portfolio_data, total_portfolio_value)
        if allocation_chart:
            send_telegram_photo(allocation_chart, "📊 <b>Распределение портфеля</b>")
        
        # График производительности
        performance_chart = PortfolioVisualizer.plot_performance_chart(portfolio_data)
        if performance_chart:
            send_telegram_photo(performance_chart, "📈 <b>Производительность по активам</b>")
        
        logger.info("Графики успешно отправлены в Telegram")
    except ImportError:
        logger.warning("Matplotlib не установлен. Пропуск создания графиков.")
    except Exception as e:
        logger.error(f"Ошибка при создании или отправке графиков: {e}")

if __name__ == "__main__":
    main()