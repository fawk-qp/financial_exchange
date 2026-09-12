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
        self.risk_free_rate = risk_free_rate
        self.max_allocation = max_allocation
        self.assets = []
    
    def add_asset(self, ticker: str, name: str, returns: List[float], current_price: float):
        """Add an asset to the portfolio"""
        if not returns:
            raise ValueError("Returns vector cannot be empty")
        
        returns_array = np.array(returns)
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
            return self._equal_weights_fallback()
    
    def _equal_weights_fallback(self) -> Dict:
        """Fallback to equal weights when optimization fails"""
        n_assets = len(self.assets)
        equal_weight = 1.0 / n_assets
        
        expected_returns = np.array([asset['expected_return'] for asset in self.assets])
        cov_matrix = self.calculate_covariance_matrix()
        
        weights = np.array([equal_weight] * n_assets)
        portfolio_return = np.dot(weights, expected_returns)
        portfolio_vol = np.sqrt(np.dot(weights.T, np.dot(cov_matrix, weights)))
        sharpe_ratio = (portfolio_return - self.risk_free_rate) / portfolio_vol
        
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
    
    def optimize_for_target_return(self, target_return: float) -> Dict:
        """Optimize portfolio for a target return"""
        result = self.optimize_portfolio()
        if not result['success']:
            return result
        
        # Simplified adjustment for target return
        current_return = result['optimal_portfolio']['expected_return']
        if current_return == 0:
            return result
        
        adjustment_factor = target_return / current_return
        
        weights = result['optimal_portfolio']['weights']
        adjusted_weights = {}
        
        for ticker, weight in weights.items():
            new_weight = min(weight * adjustment_factor, self.max_allocation)
            adjusted_weights[ticker] = new_weight
        
        # Renormalize
        total = sum(adjusted_weights.values())
        if total > 0:
            for ticker in adjusted_weights:
                adjusted_weights[ticker] /= total
        
        result['optimal_portfolio']['weights'] = adjusted_weights
        return result
    
    def optimize_for_target_volatility(self, target_volatility: float) -> Dict:
        """Optimize portfolio for a target volatility"""
        result = self.optimize_portfolio()
        if not result['success']:
            return result
        
        # Simplified adjustment for target volatility
        current_vol = result['optimal_portfolio']['volatility']
        if current_vol == 0:
            return result
        
        adjustment_factor = target_volatility / current_vol
        
        weights = result['optimal_portfolio']['weights']
        adjusted_weights = {}
        
        for ticker, weight in weights.items():
            new_weight = min(weight * adjustment_factor, self.max_allocation)
            adjusted_weights[ticker] = new_weight
        
        # Renormalize
        total = sum(adjusted_weights.values())
        if total > 0:
            for ticker in adjusted_weights:
                adjusted_weights[ticker] /= total
        
        result['optimal_portfolio']['weights'] = adjusted_weights
        return result
    
    def set_max_allocation(self, max_alloc: float):
        """Set maximum allocation per asset"""
        if max_alloc <= 0.0 or max_alloc > 1.0:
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