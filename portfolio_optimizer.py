"""
Python fallback for portfolio optimization when C++ core is not available.
Implements basic MPT optimization using numpy.
"""

import numpy as np
import logging
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

class PortfolioOptimizer:
    """
    Python implementation of portfolio optimization using Modern Portfolio Theory.
    Fallback when C++ core is not available.
    """
    
    def __init__(self, risk_free_rate: float = 0.02, max_allocation: float = 0.20):
        if not np.isfinite(max_allocation) or not 0.0 < max_allocation <= 1.0:
            raise ValueError("Max allocation must be between 0 and 1")
        if not np.isfinite(risk_free_rate):
            raise ValueError("Risk-free rate must be finite")
        self.risk_free_rate = risk_free_rate
        self.max_allocation = max_allocation
        self.assets = []
    
    def add_asset(self, ticker: str, name: str, returns: List[float], current_price: float):
        """Add an asset to the portfolio"""
        returns_array = np.asarray(returns, dtype=float)
        if returns_array.size == 0:
            raise ValueError("Returns vector cannot be empty")
        if returns_array.ndim != 1 or not np.isfinite(returns_array).all():
            raise ValueError("Returns must be a one-dimensional sequence of finite numbers")
        if self.assets and returns_array.size != self.assets[0]['returns'].size:
            raise ValueError("All assets must have the same number of return observations")
        if not np.isfinite(current_price) or current_price <= 0:
            raise ValueError("Current price must be a positive finite number")

        expected_return = np.mean(returns_array)
        volatility = np.std(returns_array)
        
        self.assets.append({
            'ticker': ticker,
            'name': name,
            'returns': returns_array,
            'expected_return': expected_return,
            'volatility': volatility,
            'current_price': current_price
        })
        
        logger.info(f"Added asset {ticker}: expected_return={expected_return:.4f}, volatility={volatility:.4f}")
    
    def calculate_covariance_matrix(self) -> np.ndarray:
        """Calculate covariance matrix of asset returns"""
        if len(self.assets) < 2:
            return np.array([[asset['volatility']**2 for asset in self.assets]])
        
        returns_matrix = np.array([asset['returns'] for asset in self.assets])
        return np.cov(returns_matrix)
    
    def optimize_portfolio(self) -> Dict:
        """
        Optimize portfolio for maximum Sharpe ratio using mean-variance optimization.
        Returns dictionary with optimization results.
        """
        if not self.assets:
            return {
                'success': False,
                'error_message': 'No assets added for optimization'
            }
        
        n_assets = len(self.assets)
        if n_assets * self.max_allocation < 1.0 - 1e-12:
            return {
                'success': False,
                'error_message': (
                    f"Maximum allocation of {self.max_allocation:.2%} is too low "
                    f"for {n_assets} assets."
                )
            }
        
        # Calculate expected returns and covariance matrix
        expected_returns = np.array([asset['expected_return'] for asset in self.assets])
        cov_matrix = self.calculate_covariance_matrix()
        
        # Simple optimization: equal weights with constraints
        # For a more sophisticated approach, use scipy.optimize
        try:
            from scipy.optimize import minimize
            
            # Objective function: negative Sharpe ratio
            def objective(weights):
                portfolio_return = np.dot(weights, expected_returns)
                portfolio_vol = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
                if portfolio_vol <= np.finfo(float).eps:
                    return 0.0
                sharpe = (portfolio_return - self.risk_free_rate) / portfolio_vol
                return -sharpe
            
            # Constraints: weights sum to 1, no short selling, max allocation
            constraints = [
                {'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}  # weights sum to 1
            ]
            
            bounds = [(0, self.max_allocation) for _ in range(n_assets)]
            
            # Initial guess: equal weights
            initial_weights = np.array([1.0 / n_assets] * n_assets)
            
            # Optimize
            result = minimize(
                objective,
                initial_weights,
                method='SLSQP',
                bounds=bounds,
                constraints=constraints,
                options={'maxiter': 1000}
            )
            
            if result.success:
                optimal_weights = result.x
                
                # Calculate portfolio metrics
                portfolio_return = np.dot(optimal_weights, expected_returns)
                portfolio_vol = np.sqrt(np.dot(optimal_weights.T, np.dot(cov_matrix, optimal_weights)))
                sharpe_ratio = (portfolio_return - self.risk_free_rate) / portfolio_vol
                
                # Build result dictionary
                weights_dict = {self.assets[i]['ticker']: optimal_weights[i] for i in range(n_assets)}
                
                recommendations = []
                for i, weight in enumerate(optimal_weights):
                    if weight > 0.01:  # Only meaningful allocations
                        ticker = self.assets[i]['ticker']
                        recommendations.append(f"{ticker}: {weight*100:.1f}% allocation")
                
                return {
                    'success': True,
                    'optimal_portfolio': {
                        'expected_return': portfolio_return,
                        'volatility': portfolio_vol,
                        'sharpe_ratio': sharpe_ratio,
                        'weights': weights_dict,
                        'max_allocation_limit': self.max_allocation
                    },
                    'recommendations': recommendations
                }
            else:
                logger.warning(f"Optimization failed: {result.message}")
                # Fallback to equal weights
                return self._equal_weights_fallback()
                
        except ImportError:
            logger.warning("scipy not available, using equal weights fallback")
            return self._equal_weights_fallback()
        except Exception as e:
            logger.error(f"Optimization error: {e}")
            return {
                'success': False,
                'error_message': f"Optimization error: {e}"
            }
    
    def _equal_weights_fallback(self) -> Dict:
        """Fallback to equal weights when optimization fails"""
        n_assets = len(self.assets)
        equal_weight = 1.0 / n_assets
        
        expected_returns = np.array([asset['expected_return'] for asset in self.assets])
        cov_matrix = self.calculate_covariance_matrix()
        
        weights = np.array([equal_weight] * n_assets)
        portfolio_return = np.dot(weights, expected_returns)
        portfolio_vol = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
        sharpe_ratio = (
            (portfolio_return - self.risk_free_rate) / portfolio_vol
            if portfolio_vol > np.finfo(float).eps else 0.0
        )
        
        weights_dict = {self.assets[i]['ticker']: weights[i] for i in range(n_assets)}
        
        return {
            'success': True,
            'optimal_portfolio': {
                'expected_return': portfolio_return,
                'volatility': portfolio_vol,
                'sharpe_ratio': sharpe_ratio,
                'weights': weights_dict,
                'max_allocation_limit': self.max_allocation
            },
            'recommendations': [f"{asset['ticker']}: {equal_weight*100:.1f}% allocation" for asset in self.assets]
        }

    def _normalize_weights(self, weights):
        weights = np.maximum(np.asarray(weights, dtype=float), 0.0)
        if (
            weights.size == 0
            or weights.sum() <= np.finfo(float).eps
            or weights.size * self.max_allocation < 1.0 - 1e-12
        ):
            return None

        normalized = np.zeros_like(weights)
        active = np.ones(weights.size, dtype=bool)
        remaining = 1.0

        while active.any():
            active_weights = weights[active]
            if active_weights.sum() == 0:
                return None
            allocations = active_weights / active_weights.sum() * remaining

            capped = allocations > self.max_allocation
            active_indices = np.flatnonzero(active)
            if not capped.any():
                normalized[active_indices] = allocations
                break

            capped_indices = active_indices[capped]
            normalized[capped_indices] = self.max_allocation
            active[capped_indices] = False
            remaining = 1.0 - normalized.sum()

        return normalized

    def _refresh_result(self, result, weights):
        expected_returns = np.array([asset['expected_return'] for asset in self.assets])
        covariance = self.calculate_covariance_matrix()
        portfolio_return = float(np.dot(weights, expected_returns))
        variance = float(np.dot(weights.T, np.dot(covariance, weights)))
        portfolio_volatility = float(np.sqrt(max(variance, 0.0)))
        sharpe_ratio = (
            (portfolio_return - self.risk_free_rate) / portfolio_volatility
            if portfolio_volatility > np.finfo(float).eps else 0.0
        )
        weights_by_ticker = {
            asset['ticker']: float(weight)
            for asset, weight in zip(self.assets, weights)
        }

        result['optimal_portfolio'].update({
            'expected_return': portfolio_return,
            'volatility': portfolio_volatility,
            'sharpe_ratio': sharpe_ratio,
            'weights': weights_by_ticker,
        })
        result['recommendations'] = [
            f"{ticker}: {weight * 100:.1f}% allocation"
            for ticker, weight in weights_by_ticker.items()
            if weight > 0.01
        ]

    def _extreme_return_weights(self, expected_returns, maximize):
        order = np.argsort(expected_returns)
        if maximize:
            order = order[::-1]

        weights = np.zeros(len(self.assets))
        remaining = 1.0
        for index in order:
            allocation = min(self.max_allocation, remaining)
            weights[index] = allocation
            remaining -= allocation
            if remaining <= 1e-12:
                break
        return weights
    
    def optimize_for_target_return(self, target_return: float) -> Dict:
        """Optimize portfolio for a target return"""
        if not np.isfinite(target_return):
            return {
                'success': False,
                'error_message': "Target return must be finite."
            }

        result = self.optimize_portfolio()
        if not result['success']:
            return result
        
        expected_returns = np.array([asset['expected_return'] for asset in self.assets])
        weights = np.array([
            result['optimal_portfolio']['weights'][asset['ticker']]
            for asset in self.assets
        ])
        current_return = float(np.dot(weights, expected_returns))
        min_weights = self._extreme_return_weights(expected_returns, maximize=False)
        max_weights = self._extreme_return_weights(expected_returns, maximize=True)
        min_return = float(np.dot(min_weights, expected_returns))
        max_return = float(np.dot(max_weights, expected_returns))

        if not min_return - 1e-12 <= target_return <= max_return + 1e-12:
            result['success'] = False
            result['error_message'] = (
                f"Target return is outside the feasible range "
                f"({min_return:.6g} to {max_return:.6g})."
            )
            return result

        if abs(target_return - current_return) <= 1e-12:
            adjusted_weights = weights
        else:
            endpoint = max_weights if target_return > current_return else min_weights
            endpoint_return = max_return if target_return > current_return else min_return
            if abs(endpoint_return - current_return) <= 1e-12:
                result['success'] = False
                result['error_message'] = "Target return cannot be reached."
                return result
            factor = (target_return - current_return) / (endpoint_return - current_return)
            adjusted_weights = weights + factor * (endpoint - weights)

        self._refresh_result(result, adjusted_weights)
        return result
    
    def optimize_for_target_volatility(self, target_volatility: float) -> Dict:
        """Optimize portfolio for a target volatility"""
        if not np.isfinite(target_volatility):
            return {
                'success': False,
                'error_message': "Target volatility must be finite."
            }

        result = self.optimize_portfolio()
        if not result['success']:
            return result

        if target_volatility < 0:
            result['success'] = False
            result['error_message'] = "Target volatility cannot be negative."
            return result

        weights = np.array([
            result['optimal_portfolio']['weights'][asset['ticker']]
            for asset in self.assets
        ])
        covariance = self.calculate_covariance_matrix()

        def volatility(candidate):
            variance = float(np.dot(candidate.T, np.dot(covariance, candidate)))
            return float(np.sqrt(max(variance, 0.0)))

        current_volatility = volatility(weights)
        if abs(current_volatility - target_volatility) <= 1e-8:
            return result

        candidates = [np.full(len(self.assets), 1.0 / len(self.assets))]
        if len(self.assets) > 1:
            for index in range(len(self.assets)):
                candidate = np.full(
                    len(self.assets),
                    (1.0 - self.max_allocation) / (len(self.assets) - 1),
                )
                candidate[index] = self.max_allocation
                candidates.append(candidate)

        adjusted_weights = None
        for endpoint in candidates:
            previous_alpha = 0.0
            previous_difference = current_volatility - target_volatility
            for step in range(1, 101):
                alpha = step / 100.0
                candidate = weights + alpha * (endpoint - weights)
                difference = volatility(candidate) - target_volatility
                if previous_difference * difference <= 0:
                    low, high = previous_alpha, alpha
                    for _ in range(50):
                        middle = (low + high) / 2.0
                        middle_weights = weights + middle * (endpoint - weights)
                        middle_difference = volatility(middle_weights) - target_volatility
                        if previous_difference * middle_difference <= 0:
                            high = middle
                            difference = middle_difference
                        else:
                            low = middle
                            previous_difference = middle_difference
                    adjusted_weights = weights + ((low + high) / 2.0) * (endpoint - weights)
                    break
                previous_alpha = alpha
                previous_difference = difference
            if adjusted_weights is not None:
                break

        if adjusted_weights is None:
            result['success'] = False
            result['error_message'] = "Target volatility is outside the searched feasible range."
            return result

        self._refresh_result(result, adjusted_weights)
        return result
    
    def set_max_allocation(self, max_alloc: float):
        """Set maximum allocation per asset"""
        if not np.isfinite(max_alloc) or max_alloc <= 0.0 or max_alloc > 1.0:
            raise ValueError("Max allocation must be between 0 and 1")
        self.max_allocation = max_alloc
    
    @staticmethod
    def determine_risk_profile(answers: Dict[str, int]) -> str:
        """Determine risk profile from questionnaire answers"""
        score = sum(answers.values())
        
        if score <= 3:
            return "Консервативный"
        elif score <= 6:
            return "Сбалансированный"
        else:
            return "Агрессивный"
    
    @staticmethod
    def get_risk_tolerance(profile: str) -> float:
        """Get risk tolerance for given profile"""
        tolerance_map = {
            "Консервативный": 0.15,  # 15% max vol
            "Сбалансированный": 0.25,  # 25% max vol
            "Агрессивный": 0.35  # 35% max vol
        }
        return tolerance_map.get(profile, 0.20)  # Default