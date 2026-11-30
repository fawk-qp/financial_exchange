"""
Test script to verify the system functionality.
"""

import sys
import logging
import os
import tempfile
from unittest.mock import patch
from portfolio_optimizer import PortfolioOptimizer
from cryptography.fernet import Fernet

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_optimizer():
    """Test the portfolio optimizer"""
    logger.info("Testing Portfolio Optimizer...")
    
    # Create optimizer
    optimizer = PortfolioOptimizer(risk_free_rate=0.02, max_allocation=0.34)
    
    # Add some test assets with simulated returns
    test_assets = [
        ("SBER", "Sberbank", [0.01, -0.02, 0.03, 0.01, -0.01, 0.02, 0.04, -0.03, 0.02, 0.01], 250.0),
        ("LKOH", "Lukoil", [0.005, 0.01, -0.01, 0.02, 0.003, -0.005, 0.01, 0.005, -0.01, 0.002], 7000.0),
        ("YDEX", "Yandex", [0.03, -0.05, 0.02, 0.04, -0.02, 0.05, -0.03, 0.02, 0.01, 0.03], 3500.0),
    ]
    
    for ticker, name, returns, price in test_assets:
        optimizer.add_asset(ticker, name, returns, price)
    
    # Test optimization
    result = optimizer.optimize_portfolio()
    
    if result['success']:
        logger.info("Optimization successful!")
        logger.info(f"Expected return: {result['optimal_portfolio']['expected_return']:.4f}")
        logger.info(f"Volatility: {result['optimal_portfolio']['volatility']:.4f}")
        logger.info(f"Sharpe ratio: {result['optimal_portfolio']['sharpe_ratio']:.4f}")
        logger.info(f"Weights: {result['optimal_portfolio']['weights']}")
        logger.info(f"Recommendations: {result['recommendations']}")
        return True
    else:
        logger.error(f"Optimization failed: {result['error_message']}")
        return False

def test_secure_storage():
    """Test secure token storage"""
    logger.info("Testing Secure Token Storage...")
    
    try:
        from secure_storage import SecureTokenStorage
        
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "tokens.json")
            with patch.dict(
                os.environ,
                {"TOKEN_STORAGE_KEY": Fernet.generate_key().decode()},
            ):
                storage = SecureTokenStorage(path)
                test_token = "test_token_12345"
                if not storage.store_token("TEST_TOKEN", test_token):
                    logger.error("Failed to store test token")
                    return False
                if storage.get_token("TEST_TOKEN") != test_token:
                    logger.error("Retrieved token doesn't match")
                    return False

        logger.info("Secure storage test passed!")
        return True
    except Exception as e:
        logger.error(f"Secure storage test failed: {e}")
        return False

def test_risk_profiling():
    """Test risk profiling"""
    logger.info("Testing Risk Profiling...")
    
    try:
        from portfolio_optimizer import PortfolioOptimizer
        
        # Test different answer combinations
        test_cases = [
            ({'q1': 1, 'q2': 1, 'q3': 1}, "Консервативный"),
            ({'q1': 2, 'q2': 2, 'q3': 2}, "Сбалансированный"),
            ({'q1': 3, 'q2': 3, 'q3': 3}, "Агрессивный"),
        ]
        
        for answers, expected_profile in test_cases:
            profile = PortfolioOptimizer.determine_risk_profile(answers)
            tolerance = PortfolioOptimizer.get_risk_tolerance(profile)
            
            if profile == expected_profile:
                logger.info(f"Risk profile test passed: {profile} (tolerance: {tolerance})")
            else:
                logger.error(f"Risk profile test failed: expected {expected_profile}, got {profile}")
                return False
        
        return True
    except Exception as e:
        logger.error(f"Risk profiling test failed: {e}")
        return False

def main():
    logger.info("=== System Test Suite ===\n")
    
    tests = [
        ("Secure Storage", test_secure_storage),
        ("Portfolio Optimizer", test_optimizer),
        ("Risk Profiling", test_risk_profiling),
    ]
    
    results = []
    for test_name, test_func in tests:
        logger.info(f"\n--- Running {test_name} Test ---")
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            logger.error(f"{test_name} test crashed: {e}")
            results.append((test_name, False))
    
    # Summary
    logger.info("\n=== Test Summary ===")
    for test_name, result in results:
        status = "PASSED" if result else "FAILED"
        logger.info(f"{test_name}: {status}")
    
    all_passed = all(result for _, result in results)
    if all_passed:
        logger.info("\nAll tests passed! System is ready.")
        return 0
    else:
        logger.error("\nSome tests failed. Please check the logs.")
        return 1

if __name__ == "__main__":
    sys.exit(main())