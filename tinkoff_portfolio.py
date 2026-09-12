"""
Модуль для работы с T-Investments API
T-Investments API Integration Module
"""

import requests
import urllib3
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from dataclasses import dataclass

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

@dataclass
class TinkoffPosition:
    """Позиция в портфеле"""
    ticker: str
    name: str
    quantity: float
    current_price: float
    current_value: float
    expected_yield: float
    profit_pct: float
    instrument_type: str
    figi: str

@dataclass
class TinkoffPortfolio:
    """Полный портфель T-Investments"""
    positions: List[TinkoffPosition]
    total_value: float
    total_profit: float
    available_cash: float
    account_id: str

class TinkoffAPI:
    """Класс для работы с T-Investments API"""
    
    def __init__(self, token: str):
        self.token = token
        self.base_url = "https://invest-public-api.tinkoff.ru/rest/tinkoff.public.invest.api.contract.v1"
    
    def get_headers(self):
        """Заголовки для API запросов"""
        return {
            'Authorization': f'Bearer {self.token}',
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        }
    
    def parse_money(self, money_dict) -> float:
        """Преобразование банковского формата в float"""
        if not money_dict:
            return 0.0
        try:
            units = int(money_dict.get('units', 0))
            nano = int(money_dict.get('nano', 0))
            return units + (nano / 1_000_000_000)
        except (ValueError, TypeError):
            return 0.0
    
    def get_accounts(self) -> List[Dict]:
        """Получение списка счетов"""
        url = f"{self.base_url}/UsersService/GetAccounts"
        try:
            resp = requests.post(url, headers=self.get_headers(), json={}, verify=False, timeout=10)
            if resp.status_code == 200:
                return resp.json().get('accounts', [])
            else:
                logger.error(f"Ошибка API при получении счетов: {resp.status_code} - {resp.text}")
                return []
        except Exception as e:
            logger.error(f"Ошибка при получении счетов: {e}")
            return []
    
    def get_portfolio(self, account_id: str) -> Dict:
        """Получение портфеля по ID счета"""
        url = f"{self.base_url}/OperationsService/GetPortfolio"
        try:
            resp = requests.post(url, headers=self.get_headers(), 
                               json={"accountId": account_id}, verify=False, timeout=10)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"Ошибка при получении портфеля: {e}")
            return {}
    
    def get_instrument_info(self, figi: str) -> tuple:
        """Получение информации об инструменте"""
        url = f"{self.base_url}/InstrumentsService/GetInstrumentBy"
        try:
            resp = requests.post(url, headers=self.get_headers(), 
                               json={"idType": "INSTRUMENT_ID_TYPE_FIGI", "id": figi, "classCode": ""}, 
                               verify=False, timeout=10)
            if resp.status_code == 200:
                inst = resp.json().get('instrument', {})
                return inst.get('ticker', figi), inst.get('name', 'Неизвестно'), inst.get('figi', figi)
        except Exception as e:
            logger.warning(f"Ошибка при получении информации об инструменте {figi}: {e}")
        return figi, "Неизвестно", figi
    
    def get_candles(self, figi: str, days_back: int = 30) -> List[Dict]:
        """Получение исторических свечей"""
        url = f"{self.base_url}/MarketDataService/GetCandles"
        now = datetime.now(timezone.utc)
        past = now - timedelta(days=days_back)
        payload = {
            "figi": figi,
            "from": past.strftime('%Y-%m-%dT%H:%M:%SZ'),
            "to": now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            "interval": "CANDLE_INTERVAL_DAY"
        }
        try:
            resp = requests.post(url, headers=self.get_headers(), json=payload, verify=False, timeout=10)
            if resp.status_code == 200:
                return resp.json().get('candles', [])
        except Exception as e:
            logger.error(f"Ошибка при получении свечей для {figi}: {e}")
        return []
    
    def get_portfolio_data(self) -> Optional[TinkoffPortfolio]:
        """Получение полных данных портфеля"""
        accounts = self.get_accounts()
        if not accounts:
            logger.error("Не удалось получить счета")
            return None
        
        # Находим активный счет
        account_id = next((acc.get('id') for acc in accounts if acc.get('status') == 'ACCOUNT_STATUS_OPEN'), None)
        if not account_id:
            logger.error("Активный счет не найден")
            return None
        
        logger.info(f"Используем счет: {account_id}")
        
        # Получаем портфель
        portfolio_data = self.get_portfolio(account_id)
        if not portfolio_data:
            logger.error("Не удалось получить портфель")
            return None
        
        positions_data = portfolio_data.get('positions', [])
        positions = []
        total_value = 0.0
        total_profit = 0.0
        
        # Сначала считаем общую стоимость для расчета долей
        for pos in positions_data:
            if pos.get('instrumentType') in ['share', 'etf', 'bond', 'currency']:
                qty = self.parse_money(pos.get('quantity'))
                price = self.parse_money(pos.get('currentPrice'))
                total_value += (qty * price)
        
        # Затем собираем детальную информацию
        for pos in positions_data:
            if pos.get('instrumentType') in ['share', 'etf', 'bond', 'currency']:
                figi = pos.get('figi')
                ticker, name, figi_real = self.get_instrument_info(figi)
                
                quantity = self.parse_money(pos.get('quantity'))
                current_price = self.parse_money(pos.get('currentPrice'))
                expected_yield = self.parse_money(pos.get('expectedYield'))
                current_value = current_price * quantity
                
                # Расчет процентной прибыли
                invested_value = current_value - expected_yield
                profit_pct = (expected_yield / invested_value * 100) if invested_value > 0 else 0
                
                total_profit += expected_yield
                
                position = TinkoffPosition(
                    ticker=ticker,
                    name=name,
                    quantity=quantity,
                    current_price=current_price,
                    current_value=current_value,
                    expected_yield=expected_yield,
                    profit_pct=profit_pct,
                    instrument_type=pos.get('instrumentType'),
                    figi=figi
                )
                positions.append(position)
        
        # Получаем доступные средства
        try:
            url = f"{self.base_url}/OperationsService/GetWithdrawMargins"
            resp = requests.post(url, headers=self.get_headers(), 
                                   json={"accountId": account_id}, verify=False, timeout=10)
            if resp.status_code == 200:
                margins = resp.json()
                available_cash = self.parse_money(margins.get('money', {}).get('available', {}))
            else:
                available_cash = 0.0
        except:
            available_cash = 0.0
        
        logger.info(f"Портфель: {len(positions)} позиций, общая стоимость: {total_value:.2f}, доступно: {available_cash:.2f}")
        
        return TinkoffPortfolio(
            positions=positions,
            total_value=total_value,
            total_profit=total_profit,
            available_cash=available_cash,
            account_id=account_id
        )
    
    def get_market_data_for_optimization(self, portfolio: TinkoffPortfolio) -> Dict:
        """Получение рыночных данных для оптимизации"""
        market_data = {}
        
        for position in portfolio.positions:
            try:
                # Получаем исторические данные
                candles = self.get_candles(position.figi, days_back=90)
                
                if len(candles) < 10:
                    logger.warning(f"Недостаточно данных для {position.ticker}: {len(candles)} свечей")
                    continue
                
                # Расчет доходности
                closes = [self.parse_money(c.get('close')) for c in candles]
                returns = []
                for i in range(1, len(closes)):
                    if closes[i-1] != 0:
                        returns.append((closes[i] - closes[i-1]) / closes[i-1])
                
                # Фильтрация экстремальных значений
                returns = [r for r in returns if abs(r) < 0.3]
                
                if len(returns) < 5:
                    logger.warning(f"Недостаточно данных для расчета доходности {position.ticker}")
                    continue
                
                market_data[position.ticker] = {
                    'name': position.name,
                    'returns': returns,
                    'current_price': position.current_price,
                    'current_quantity': position.quantity,
                    'current_value': position.current_value,
                    'current_weight': position.current_value / portfolio.total_value if portfolio.total_value > 0 else 0
                }
                
                logger.info(f"Получены данные для {position.ticker}: {len(returns)} точек")
                
            except Exception as e:
                logger.error(f"Ошибка при получении рыночных данных для {position.ticker}: {e}")
        
        return market_data