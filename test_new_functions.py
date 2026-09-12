"""
Test script for new portfolio functions.
"""

import asyncio
import sys
import logging
from telegram_bot import portfolio_config, log_action, format_portfolio_report

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_config_loading():
    """Test configuration loading"""
    logger.info("Testing configuration loading...")
    
    if portfolio_config:
        logger.info(f"Config loaded successfully")
        logger.info(f"Rebalance threshold: {portfolio_config.get('rebalance_threshold')}")
        logger.info(f"Daily report time: {portfolio_config.get('daily_report_time')}")
        logger.info(f"Timezone: {portfolio_config.get('timezone')}")
        return True
    else:
        logger.error("Failed to load config")
        return False

def test_action_logging():
    """Test action logging"""
    logger.info("Testing action logging...")
    
    try:
        log_action("test_action", {"test_data": "test_value"}, user_id=12345)
        
        # Check if log file was created
        import os
        if os.path.exists("actions.log"):
            logger.info("Action log file created successfully")
            with open("actions.log", "r", encoding="utf-8") as f:
                last_line = f.readlines()[-1]
                logger.info(f"Last log entry: {last_line.strip()}")
            return True
        else:
            logger.error("Action log file not created")
            return False
    except Exception as e:
        logger.error(f"Action logging test failed: {e}")
        return False

def test_portfolio_report_formatting():
    """Test portfolio report formatting with mock data"""
    logger.info("Testing portfolio report formatting...")
    
    try:
        # Create mock portfolio data
        class MockPosition:
            def __init__(self, ticker, current_value, profit_pct):
                self.ticker = ticker
                self.current_value = current_value
                self.profit_pct = profit_pct
        
        class MockPortfolio:
            def __init__(self):
                self.total_value = 1000000
                self.total_profit = 150000
                self.available_cash = 50000
                self.positions = [
                    MockPosition("SBER", 250000, 15.5),
                    MockPosition("LKOH", 200000, 8.2),
                    MockPosition("YDEX", 150000, 22.1),
                    MockPosition("GAZP", 100000, -5.3),
                    MockPosition("GMKN", 75000, 12.8),
                    MockPosition("LQDT", 100000, 3.2),
                    MockPosition("TGLD", 75000, 2.1),
                ]
        
        mock_portfolio = MockPortfolio()
        report = format_portfolio_report(mock_portfolio)
        
        logger.info("Portfolio report generated successfully")
        logger.info(f"Report length: {len(report)} characters")
        
        # Check if key elements are in report
        if "МОЙ ПОРТФЕЛЬ" in report and "ТОП-5 ПОЗИЦИЙ" in report:
            logger.info("Report contains expected sections")
            return True
        else:
            logger.error("Report missing expected sections")
            return False
            
    except Exception as e:
        logger.error(f"Portfolio report formatting test failed: {e}")
        return False

def main():
    logger.info("=== New Functions Test Suite ===\n")
    
    tests = [
        ("Config Loading", test_config_loading),
        ("Action Logging", test_action_logging),
        ("Portfolio Report Formatting", test_portfolio_report_formatting),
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
        logger.info("\nAll tests passed!")
        return 0
    else:
        logger.error("\nSome tests failed.")
        return 1

if __name__ == "__main__":
    sys.exit(main())