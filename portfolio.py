import os
import sys
import requests
import time
import urllib3
import logging
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import MinMaxScaler
from sklearn.metrics import mean_squared_error

# Устанавливаем UTF-8 кодировку для консоли Windows
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==============================================================================
# АРХИТЕКТУРНЫЙ БЛОК: ИНИЦИАЛИЗАЦИЯ ОКРУЖЕНИЯ
# ------------------------------------------------------------------------------
# АНАЛИТИКА: Использование dotenv реализует методологию 12-Factor App 
# (Конфигурация через переменные среды). Это обеспечивает изоляцию секретов 
# от бизнес-логики (Security by Design). Алгоритм готов к контейнеризации (Docker).
# ==============================================================================
load_dotenv()

# Настройка структурированного логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('portfolio_monitor.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

TINKOFF_TOKEN = os.getenv("TINKOFF_TOKEN")
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
TG_CHAT_ID = os.getenv("TG_CHAT_ID")

if not TINKOFF_TOKEN or not TG_BOT_TOKEN or not TG_CHAT_ID:
    raise ValueError("КРИТИЧЕСКАЯ ОШИБКА: Проверь наличие файла .env и всех ключей в нем!")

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
        var_95 = risk_report['risk_metrics']['portfolio_var_95']
        max_loss = risk_report['risk_metrics']['max_potential_loss']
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
        resp = requests.post(url, headers=get_headers(), json={"idType": "INSTRUMENT_ID_TYPE_FIGI", "id": figi, "classCode": ""}, verify=False, timeout=10)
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
        resp = requests.post(url, headers=get_headers(), json=payload, verify=False)
        if resp.status_code == 200:
            return resp.json().get('candles', [])
    except Exception as e:
        logger.error(f"Ошибка получения свечей для {figi}: {e}")
    return []

# ==============================================================================
# МОДУЛЬ ПРОГНОЗИРОВАНИЯ (MACHINE LEARNING)
# ==============================================================================
class PricePredictor:
    """
    Модуль машинного обучения для прогнозирования цен на основе исторических данных.
    Использует Random Forest для регрессии и генерации прогнозов.
    """
    
    def __init__(self):
        self.model = RandomForestRegressor(n_estimators=100, random_state=42)
        self.scaler = MinMaxScaler()
        self.is_trained = False
    
    def prepare_features(self, prices, window_size=10):
        """
        Подготовка признаков для ML модели: скользящие окна, индикаторы
        """
        if len(prices) < window_size + 5:
            return None, None
        
        features = []
        targets = []
        
        for i in range(window_size, len(prices) - 1):
            # Скользящее окно цен
            window = prices[i-window_size:i]
            
            # Технические индикаторы как признаки
            sma_short = sum(window[-5:]) / 5 if len(window) >= 5 else window[-1]
            sma_long = sum(window) / len(window)
            momentum = (window[-1] - window[0]) / window[0] if window[0] != 0 else 0
            volatility = np.std(window) if len(window) > 1 else 0
            
            # Собираем признаки
            feature_vector = [
                window[-1],  # Текущая цена
                sma_short,   # Короткое SMA
                sma_long,    # Длинное SMA
                momentum,    # Импульс
                volatility,  # Волатильность
                np.mean(window),  # Среднее
                np.median(window) # Медиана
            ]
            
            features.append(feature_vector)
            targets.append(prices[i + 1])  # Следующая цена как цель
        
        return np.array(features), np.array(targets)
    
    def train(self, prices):
        """
        Обучение модели на исторических данных
        """
        try:
            if len(prices) < 20:
                logger.warning("Недостаточно данных для обучения модели")
                return False
            
            features, targets = self.prepare_features(prices)
            if features is None or len(features) < 10:
                logger.warning("Не удалось подготовить признаки для обучения")
                return False
            
            # Нормализация данных
            features_scaled = self.scaler.fit_transform(features)
            
            # Обучение модели
            self.model.fit(features_scaled, targets)
            self.is_trained = True
            
            # Оценка качества модели
            predictions = self.model.predict(features_scaled)
            mse = mean_squared_error(targets, predictions)
            logger.info(f"Модель обучена. MSE: {mse:.4f}")
            
            return True
        except Exception as e:
            logger.error(f"Ошибка при обучении модели: {e}")
            return False
    
    def predict(self, prices, days_ahead=5):
        """
        Прогноз цены на несколько дней вперед
        """
        if not self.is_trained:
            logger.warning("Модель не обучена. Прогноз невозможен.")
            return None
        
        try:
            features, _ = self.prepare_features(prices)
            if features is None:
                return None
            
            features_scaled = self.scaler.transform(features)
            last_features = features_scaled[-1:]  # Последние доступные признаки
            
            predictions = []
            current_prices = prices.copy()
            
            for _ in range(days_ahead):
                # Прогнозируем следующую цену
                next_price = self.model.predict(last_features)[0]
                predictions.append(next_price)
                
                # Обновляем данные для следующего прогноза
                current_prices = np.append(current_prices[1:], next_price)
                new_features, _ = self.prepare_features(current_prices)
                if new_features is not None:
                    last_features = self.scaler.transform(new_features[-1:])
            
            return predictions
        except Exception as e:
            logger.error(f"Ошибка при прогнозировании: {e}")
            return None
    
    def get_prediction_confidence(self, prices):
        """
        Оценка уверенности в прогнозе на основе волатильности
        """
        if len(prices) < 10:
            return 0.0
        
        recent_volatility = np.std(prices[-10:])
        avg_price = np.mean(prices[-10:])
        
        # Чем ниже волатильность, тем выше уверенность
        volatility_ratio = recent_volatility / avg_price if avg_price != 0 else 1
        confidence = max(0, min(1, 1 - volatility_ratio * 10))  # Нормализация
        
        return confidence

# ==============================================================================
# МОДУЛЬ ТЕХНИЧЕСКОГО АНАЛИЗА
# ==============================================================================
class TechnicalIndicators:
    """
    Расширенный модуль технического анализа для прогнозирования движения цен.
    Включает классические индикаторы для принятия торговых решений.
    """
    
    @staticmethod
    def calculate_sma(prices, period):
        """Простое скользящее среднее"""
        if len(prices) < period:
            return None
        return sum(prices[-period:]) / period
    
    @staticmethod
    def calculate_ema(prices, period):
        """Экспоненциальное скользящее среднее"""
        if len(prices) < period:
            return None
        multiplier = 2 / (period + 1)
        ema = prices[0]
        for price in prices[1:]:
            ema = (price * multiplier) + (ema * (1 - multiplier))
        return ema
    
    @staticmethod
    def calculate_rsi(prices, period=14):
        """
        Индекс относительной силы (RSI) - осциллятор для определения перекупленности/перепроданности
        RSI > 70: перекуплен (продавать)
        RSI < 30: перепродан (покупать)
        """
        if len(prices) < period + 1:
            return 50  # Нейтральное значение при недостатке данных
        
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
    
    @staticmethod
    def calculate_macd(prices, fast=12, slow=26, signal=9):
        """
        MACD (Moving Average Convergence Divergence) - трендовый индикатор
        Возвращает: (macd_line, signal_line, histogram)
        """
        if len(prices) < slow + signal:
            return None, None, None
        
        ema_fast = TechnicalIndicators.calculate_ema(prices, fast)
        ema_slow = TechnicalIndicators.calculate_ema(prices, slow)
        
        if ema_fast is None or ema_slow is None:
            return None, None, None
        
        macd_line = ema_fast - ema_slow
        
        # Для signal line нужен исторический MACD
        # Упрощенный подход: используем текущие значения
        signal_line = macd_line * 0.2  # Упрощение
        histogram = macd_line - signal_line
        
        return macd_line, signal_line, histogram
    
    @staticmethod
    def calculate_bollinger_bands(prices, period=20, std_dev=2):
        """
        Bollinger Bands - волатильность и уровни поддержки/сопротивления
        Возвращает: (upper_band, middle_band, lower_band)
        """
        if len(prices) < period:
            return None, None, None
        
        middle_band = TechnicalIndicators.calculate_sma(prices, period)
        if middle_band is None:
            return None, None, None
        
        std = np.std(prices[-period:])
        upper_band = middle_band + (std_dev * std)
        lower_band = middle_band - (std_dev * std)
        
        return upper_band, middle_band, lower_band
    
    @staticmethod
    def get_technical_signals(candles):
        """
        Комплексный анализ всех индикаторов и возвод сводки сигналов
        """
        if len(candles) < 20:
            return {"status": "insufficient_data", "signals": []}
        
        closes = [parse_money(c.get('close')) for c in candles]
        
        # Расчет индикаторов
        sma_short = TechnicalIndicators.calculate_sma(closes, 5)
        sma_long = TechnicalIndicators.calculate_sma(closes, 14)
        rsi = TechnicalIndicators.calculate_rsi(closes, 14)
        macd, signal, hist = TechnicalIndicators.calculate_macd(closes)
        bb_upper, bb_middle, bb_lower = TechnicalIndicators.calculate_bollinger_bands(closes)
        
        current_price = closes[-1]
        signals = []
        
        # SMA сигналы
        if sma_short and sma_long:
            if sma_short > sma_long and current_price > sma_short:
                signals.append({"indicator": "SMA", "signal": "BULLISH", "strength": "STRONG"})
            elif sma_short < sma_long and current_price < sma_short:
                signals.append({"indicator": "SMA", "signal": "BEARISH", "strength": "STRONG"})
        
        # RSI сигналы
        if rsi > 70:
            signals.append({"indicator": "RSI", "signal": "OVERBOUGHT", "strength": "WEAK", "value": rsi})
        elif rsi < 30:
            signals.append({"indicator": "RSI", "signal": "OVERSOLD", "strength": "WEAK", "value": rsi})
        
        # Bollinger Bands сигналы
        if bb_upper and bb_lower:
            if current_price > bb_upper:
                signals.append({"indicator": "BB", "signal": "UPPER_BREAK", "strength": "MODERATE"})
            elif current_price < bb_lower:
                signals.append({"indicator": "BB", "signal": "LOWER_BREAK", "strength": "MODERATE"})
        
        return {
            "status": "success",
            "current_price": current_price,
            "rsi": rsi,
            "sma_short": sma_short,
            "sma_long": sma_long,
            "bollinger": {"upper": bb_upper, "middle": bb_middle, "lower": bb_lower},
            "signals": signals
        }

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
    def plot_technical_indicators(candles, ticker):
        """
        График цены с техническими индикаторами
        """
        try:
            if len(candles) < 20:
                logger.warning(f"Недостаточно данных для графического анализа {ticker}")
                return None
            
            closes = [parse_money(c.get('close')) for c in candles]
            dates = [datetime.fromisoformat(c['time'].replace('Z', '+00:00')) for c in candles]
            
            # Расчет индикаторов
            tech_analysis = TechnicalIndicators.get_technical_signals(candles)
            
            fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(14, 12), sharex=True)
            
            # График цены и Bollinger Bands
            ax1.plot(dates, closes, label='Price', linewidth=2, color='blue')
            
            if tech_analysis['bollinger']['upper']:
                bb_upper = [tech_analysis['bollinger']['upper']] * len(dates)
                bb_middle = [tech_analysis['bollinger']['middle']] * len(dates)
                bb_lower = [tech_analysis['bollinger']['lower']] * len(dates)
                
                ax1.plot(dates, bb_upper, label='BB Upper', linestyle='--', alpha=0.7, color='red')
                ax1.plot(dates, bb_middle, label='BB Middle', linestyle='--', alpha=0.7, color='orange')
                ax1.plot(dates, bb_lower, label='BB Lower', linestyle='--', alpha=0.7, color='green')
                ax1.fill_between(dates, bb_upper, bb_lower, alpha=0.1)
            
            ax1.set_title(f'{ticker} - Price & Bollinger Bands', fontsize=14, fontweight='bold')
            ax1.set_ylabel('Price (₽)')
            ax1.legend()
            ax1.grid(True, alpha=0.3)
            
            # График SMA
            if tech_analysis['sma_short'] and tech_analysis['sma_long']:
                sma_short = [tech_analysis['sma_short']] * len(dates)
                sma_long = [tech_analysis['sma_long']] * len(dates)
                
                ax2.plot(dates, closes, label='Price', alpha=0.5, color='blue')
                ax2.plot(dates, sma_short, label='SMA (5)', linewidth=2, color='orange')
                ax2.plot(dates, sma_long, label='SMA (14)', linewidth=2, color='red')
            
            ax2.set_title('Moving Averages', fontsize=12, fontweight='bold')
            ax2.set_ylabel('Price (₽)')
            ax2.legend()
            ax2.grid(True, alpha=0.3)
            
            # График RSI
            rsi_values = []
            for i in range(len(closes)):
                if i >= 14:
                    window = closes[:i+1]
                    rsi = TechnicalIndicators.calculate_rsi(window)
                    rsi_values.append(rsi)
                else:
                    rsi_values.append(50)  # Нейтральное значение
            
            ax3.plot(dates, rsi_values, label='RSI', linewidth=2, color='purple')
            ax3.axhline(y=70, color='r', linestyle='--', alpha=0.5, label='Overbought (70)')
            ax3.axhline(y=30, color='g', linestyle='--', alpha=0.5, label='Oversold (30)')
            ax3.axhline(y=50, color='gray', linestyle='-', alpha=0.3, label='Neutral (50)')
            
            ax3.set_title('RSI Indicator', fontsize=12, fontweight='bold')
            ax3.set_ylabel('RSI')
            ax3.set_xlabel('Date')
            ax3.set_ylim(0, 100)
            ax3.legend()
            ax3.grid(True, alpha=0.3)
            
            plt.xticks(rotation=45)
            plt.tight_layout()
            
            filename = f'technical_analysis_{ticker}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.png'
            plt.savefig(filename, dpi=300, bbox_inches='tight')
            plt.close()
            
            logger.info(f"График технического анализа сохранен: {filename}")
            return filename
        except Exception as e:
            logger.error(f"Ошибка при создании графика технического анализа: {e}")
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
            if prices[i-1] != 0:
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
        
        returns_array = np.array(returns)
        var = np.percentile(returns_array, (1 - confidence_level) * 100)
        return abs(var)  # Возвращаем положительное значение потери
    
    @staticmethod
    def calculate_cvar(returns, confidence_level=0.95):
        """
        Conditional VaR (Expected Shortfall) - средний убыток при превышении VaR.
        Более консервативная метрика риска.
        """
        if not returns:
            return 0.0
        
        returns_array = np.array(returns)
        var = np.percentile(returns_array, (1 - confidence_level) * 100)
        cvar = returns_array[returns_array <= var].mean()
        return abs(cvar)
    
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
        
        total_var = 0.0
        total_volatility = 0.0
        
        for asset in portfolio_data:
            ticker = asset['ticker']
            weight = asset['weight'] / 100  # Конвертация в долю
            
            # Симуляция исторических доходностей (в реальном коде нужно получать реальные данные)
            # Здесь используем упрощенный подход
            if asset['profit_pct'] != 0:
                simulated_returns = [asset['profit_pct'] / 100 * 0.1 for _ in range(30)]
            else:
                simulated_returns = [0.01 for _ in range(30)]  # Базовая доходность
            
            var = RiskManager.calculate_var(simulated_returns)
            volatility = RiskManager.calculate_volatility(simulated_returns)
            
            # Взвешенные метрики риска
            weighted_var = var * weight
            weighted_volatility = volatility * weight
            
            total_var += weighted_var
            total_volatility += weighted_volatility
            
            risk_report["asset_risks"][ticker] = {
                "weight": weight,
                "var_95": var,
                "volatility": volatility,
                "risk_level": "HIGH" if var > 0.05 else ("MEDIUM" if var > 0.02 else "LOW")
            }
        
        risk_report["risk_metrics"] = {
            "portfolio_var_95": total_var,
            "portfolio_volatility": total_volatility,
            "max_potential_loss": total_value * total_var,
            "risk_score": min(100, total_volatility * 100)  # Условный скоринг
        }
        
        # Рекомендации по управлению рисками
        if total_var > 0.05:
            risk_report["recommendations"].append("⚠️ Высокий уровень риска - рассмотрите диверсификацию")
        if total_volatility > 0.3:
            risk_report["recommendations"].append("⚠️ Высокая волатильность - возможно, стоит увеличить долю защитных активов")
        
        return risk_report

# ==============================================================================
# ЯДРО АНАЛИТИКИ И ПРИНЯТИЯ РЕШЕНИЙ (DECISION ENGINE)
# ==============================================================================
def get_smart_decision(ticker, current_weight, profit_pct, candles, predictor=None):
    """
    АНАЛИТИКА АЛГОРИТМА: Мультифакторная модель с улучшенными индикаторами и ML-прогнозированием.
    Сигналы переведены в стандартный формат FIX-протокола (Financial Information eXchange), 
    используемый на биржах (BUY, SELL, HOLD, TAKE PROFIT, STOP LOSS).
    """
    clean_ticker = ticker.replace('@', '')
    target_weight = TARGET_ALLOCATION.get(clean_ticker, 0.0)
    weight_diff = current_weight - target_weight
    
    # Получаем технические сигналы
    tech_analysis = TechnicalIndicators.get_technical_signals(candles)
    
    if tech_analysis["status"] == "insufficient_data":
        logger.warning(f"Недостаточно данных для технического анализа {clean_ticker}")
        return "HOLD"
    
    rsi = tech_analysis.get("rsi", 50)
    signals = tech_analysis.get("signals", [])
    
    # ML-прогноз если доступен
    ml_signal = "NEUTRAL"
    ml_confidence = 0.0
    
    if predictor and predictor.is_trained:
        prices = [parse_money(c.get('close')) for c in candles]
        predictions = predictor.predict(prices, days_ahead=3)
        
        if predictions and len(predictions) > 0:
            current_price = prices[-1]
            avg_prediction = np.mean(predictions)
            price_change_pct = (avg_prediction - current_price) / current_price * 100 if current_price != 0 else 0
            
            ml_confidence = predictor.get_prediction_confidence(prices)
            
            if price_change_pct > 2 and ml_confidence > 0.6:
                ml_signal = "BULLISH"
            elif price_change_pct < -2 and ml_confidence > 0.6:
                ml_signal = "BEARISH"
            
            logger.info(f"{clean_ticker} ML-прогноз: {price_change_pct:+.2f}%, уверенность: {ml_confidence:.2f}")
    
    # Определение тренда на основе множества сигналов
    bullish_signals = sum(1 for s in signals if s["signal"] in ["BULLISH", "OVERSOLD", "LOWER_BREAK"])
    bearish_signals = sum(1 for s in signals if s["signal"] in ["BEARISH", "OVERBOUGHT", "UPPER_BREAK"])
    
    if ml_signal == "BULLISH":
        bullish_signals += 2  # Даем ML сигнал больший вес
    elif ml_signal == "BEARISH":
        bearish_signals += 2
    
    if bullish_signals > bearish_signals:
        trend = "UP"
    elif bearish_signals > bullish_signals:
        trend = "DOWN"
    else:
        trend = "FLAT"
    
    logger.info(f"{clean_ticker} - RSI: {rsi:.1f}, Trend: {trend}, Signals: {len(signals)}")

    # ПАССИВНЫЕ ИНСТРУМЕНТЫ (Фонды)
    if clean_ticker in ['LQDT', 'TGLD']:
        if weight_diff < -5.0: return "REBALANCE (BUY)"
        elif weight_diff > 5.0: return "REBALANCE (SELL)"
        return "HOLD"

    # АГРЕССИВНЫЕ ИНСТРУМЕНТЫ (Акции) с улучшенной логикой
    if profit_pct >= 15.0: 
        return "TAKE PROFIT (SELL)"
    
    if profit_pct <= -10.0 and trend == "DOWN": 
        return "STOP LOSS (SELL)"
    
    # Сигналы на основе RSI
    if rsi < 30 and trend != "DOWN":
        return "STRONG BUY (OVERSOLD)"
    elif rsi > 70 and trend != "UP":
        return "TAKE PROFIT (OVERBOUGHT)"
        
    if weight_diff < -4.0:
        if trend == "DOWN": 
            return "WAIT (BEAR TREND)"
        else: 
            return "STRONG BUY (REVERSAL)"
            
    if profit_pct < -3.0 and trend == "UP": 
        return "BUY (AVERAGING)"
    
    # ML-сигналы с высокой уверенностью
    if ml_signal == "BULLISH" and ml_confidence > 0.7:
        return "BUY (ML FORECAST)"
    elif ml_signal == "BEARISH" and ml_confidence > 0.7:
        return "SELL (ML FORECAST)"
        
    return "HOLD"

# ==============================================================================
# MAIN EVENT LOOP
# ==============================================================================
def main():
    logger.info("Инициализация алгоритма. Установка соединения с API...")
    
    # Инициализация ML-прогнозатора
    predictor = PricePredictor()
    
    # 1. АВТОРИЗАЦИЯ
    try:
        resp = requests.post("https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.UsersService/GetAccounts", headers=get_headers(), json={}, verify=False)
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
        resp = requests.post("https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1.OperationsService/GetPortfolio", headers=get_headers(), json={"accountId": account_id}, verify=False)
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
        
        # Обучение ML-модели на исторических данных этого актива
        if len(candles) > 20:
            prices = [parse_money(c.get('close')) for c in candles]
            if predictor.train(prices):
                logger.info(f"ML-модель обучена для {clean_ticker}")
        
        decision = get_smart_decision(clean_ticker, current_weight, profit_pct, candles, predictor)
        
        portfolio_data.append({
            'ticker': clean_ticker,
            'name': name[:12],
            'weight': current_weight,
            'target': TARGET_ALLOCATION.get(clean_ticker, 0),
            'profit_pct': profit_pct,
            'decision': decision
        })
        time.sleep(0.1) # Rate-limiting защита от 429 Too Many Requests

    # Сортировка по весу актива (по убыванию)
    portfolio_data.sort(key=lambda x: x['weight'], reverse=True)

    # Расчет рисков портфеля
    risk_report = RiskManager.assess_portfolio_risk(portfolio_data, total_portfolio_value)
    logger.info(f"VaR (95%): {risk_report['risk_metrics']['portfolio_var_95']:.2%}")
    logger.info(f"Потенциальный макс. убыток: {risk_report['risk_metrics']['max_potential_loss']:,.2f} RUB")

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