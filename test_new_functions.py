import base64
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet

import telegram_bot
import portfolio
from portfolio_optimizer import PortfolioOptimizer
from risk_profiler import RiskProfiler
from secure_storage import SecureTokenStorage
from tinkoff_portfolio import TinkoffPortfolio, TinkoffPosition


class TestNewFunctions(unittest.TestCase):
    def test_config_loading(self):
        config = telegram_bot.load_portfolio_config()
        self.assertIn("rebalance_threshold", config)
        self.assertIn("daily_report_time", config)
        self.assertIn("timezone", config)

    def test_action_logging(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "actions.log"
            with patch.object(telegram_bot, "ACTION_LOG_PATH", log_path):
                telegram_bot.log_action(
                    "test_action",
                    {"test_data": "test_value"},
                    user_id=12345,
                )

            entry = json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1])

        self.assertEqual(entry["action"], "test_action")
        self.assertEqual(entry["user_id"], 12345)
        self.assertEqual(entry["details"]["test_data"], "test_value")

    def test_portfolio_report_formatting(self):
        positions = [
            TinkoffPosition(
                ticker="SBER",
                name="Sberbank",
                quantity=10,
                current_price=100,
                current_value=1000,
                expected_yield=100,
                profit_pct=10,
                instrument_type="share",
                figi="figi",
            )
        ]
        portfolio = TinkoffPortfolio(
            positions=positions,
            total_value=1000,
            total_profit=100,
            available_cash=50,
            account_id="account",
        )

        report = telegram_bot.format_portfolio_report(portfolio)

        self.assertIn("МОЙ ПОРТФЕЛЬ", report)
        self.assertIn("ТОП-5 ПОЗИЦИЙ", report)
        self.assertIn("SBER", report)

    def test_empty_portfolio_report(self):
        portfolio = TinkoffPortfolio(
            positions=[],
            total_value=0,
            total_profit=0,
            available_cash=0,
            account_id="account",
        )

        report = telegram_bot.format_portfolio_report(portfolio)

        self.assertIn("МОЙ ПОРТФЕЛЬ", report)
        self.assertIn("+0.0%", report)

    def test_risk_profiler_flow(self):
        profiler = RiskProfiler()
        user_id = 123

        for question in profiler.questions:
            profiler.save_answer(user_id, question.question_id, question.options[0][1])

        result = profiler.calculate_risk_profile(user_id)
        self.assertEqual(result["profile"], "Консервативный")
        self.assertEqual(len(result["detailed_scores"]), len(profiler.questions))
        self.assertIsNone(profiler.get_next_question(user_id))

    def test_legacy_token_storage_migrates_without_plaintext_key(self):
        legacy_key = Fernet.generate_key()
        legacy_cipher = Fernet(legacy_key)
        legacy_data = {
            "key": legacy_key.decode(),
            "tokens": {
                "TEST_TOKEN": base64.b64encode(
                    legacy_cipher.encrypt(b"secret")
                ).decode()
            },
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tokens.json"
            path.write_text(json.dumps(legacy_data), encoding="utf-8")
            with patch.dict(
                os.environ,
                {"TOKEN_STORAGE_KEY": Fernet.generate_key().decode()},
            ):
                storage = SecureTokenStorage(path)
                self.assertEqual(storage.get_token("TEST_TOKEN"), "secret")

            migrated = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("key", migrated)
            if os.name == "nt":
                self.assertIn("protected_key", migrated)

    def test_optimizer_rejects_impossible_allocation_limit(self):
        optimizer = PortfolioOptimizer(max_allocation=0.20)
        for ticker in ("A", "B", "C"):
            optimizer.add_asset(ticker, ticker, [0.01, -0.01], 10.0)

        result = optimizer.optimize_portfolio()

        self.assertFalse(result["success"])
        self.assertIn("too low", result["error_message"])

    def test_target_volatility_reaches_requested_value(self):
        optimizer = PortfolioOptimizer(max_allocation=0.50)
        returns = (
            [0.01, -0.01, 0.02],
            [-0.02, 0.04, -0.01],
            [0.03, -0.02, 0.01],
        )
        for index, asset_returns in enumerate(returns):
            optimizer.add_asset(str(index), str(index), asset_returns, 10.0)

        initial_weights = [1 / 3] * 3
        initial_result = {
            "success": True,
            "optimal_portfolio": {
                "expected_return": 0.0,
                "volatility": 0.0,
                "sharpe_ratio": 0.0,
                "weights": dict(zip(("0", "1", "2"), initial_weights)),
            },
            "recommendations": [],
        }
        endpoint = [0.50, 0.25, 0.25]
        midpoint = [
            (initial + target) / 2
            for initial, target in zip(initial_weights, endpoint)
        ]
        covariance = optimizer.calculate_covariance_matrix()
        variance = sum(
            midpoint[i] * covariance[i][j] * midpoint[j]
            for i in range(len(midpoint))
            for j in range(len(midpoint))
        )
        target_volatility = variance ** 0.5

        with patch.object(optimizer, "optimize_portfolio", return_value=initial_result):
            result = optimizer.optimize_for_target_volatility(target_volatility)

        self.assertTrue(result["success"], result.get("error_message"))
        self.assertAlmostEqual(
            result["optimal_portfolio"]["volatility"],
            target_volatility,
            places=8,
        )

    def test_optimizer_rejects_non_finite_targets(self):
        optimizer = PortfolioOptimizer()

        self.assertFalse(optimizer.optimize_for_target_return(float("nan"))["success"])
        self.assertFalse(
            optimizer.optimize_for_target_volatility(float("inf"))["success"]
        )

    def test_target_return_refreshes_metrics_after_reweighting(self):
        optimizer = PortfolioOptimizer(max_allocation=0.20)
        for index in range(7):
            returns = [0.01 + index * 0.001, -0.01 + index * 0.001, 0.02 + index * 0.001]
            optimizer.add_asset(str(index), str(index), returns, 10.0)

        original_weights = {
            str(index): (0.20 if 1 <= index <= 5 else 0.0)
            for index in range(7)
        }
        original_return = sum(
            weight * asset["expected_return"]
            for weight, asset in zip(original_weights.values(), optimizer.assets)
        )
        mock_result = {
            "success": True,
            "optimal_portfolio": {
                "expected_return": original_return,
                "volatility": -1.0,
                "sharpe_ratio": -1.0,
                "weights": original_weights,
                "max_allocation_limit": 0.20,
            },
            "recommendations": [],
        }

        with patch.object(optimizer, "optimize_portfolio", return_value=mock_result):
            result = optimizer.optimize_for_target_return(0.009)

        weights = result["optimal_portfolio"]["weights"]
        expected_return = sum(
            weight * asset["expected_return"]
            for weight, asset in zip(weights.values(), optimizer.assets)
        )
        self.assertAlmostEqual(expected_return, 0.009)
        self.assertAlmostEqual(result["optimal_portfolio"]["expected_return"], expected_return)
        self.assertAlmostEqual(sum(weights.values()), 1.0)
        self.assertTrue(all(weight <= 0.20 for weight in weights.values()))

    def test_comparison_report_calculates_trade_deltas(self):
        user_id = 456
        position = TinkoffPosition(
            ticker="SBER",
            name="Sberbank",
            quantity=4,
            current_price=100,
            current_value=400,
            expected_yield=0,
            profit_pct=0,
            instrument_type="share",
            figi="figi",
        )
        user = telegram_bot.UserData(
            budget=1000,
            portfolio_data={
                "SBER": {"name": "Sberbank", "current_price": 100},
                "LKOH": {"name": "Lukoil", "current_price": 100},
            },
            tinkoff_portfolio=TinkoffPortfolio(
                positions=[position],
                total_value=1000,
                total_profit=0,
                available_cash=0,
                account_id="account",
            ),
            optimization_result={
                "optimal_portfolio": {
                    "expected_return": 0.1,
                    "volatility": 0.2,
                    "sharpe_ratio": 0.5,
                    "max_allocation_limit": 1.0,
                    "weights": {"SBER": 0.0, "LKOH": 1.0},
                }
            },
        )
        telegram_bot.user_data_store[user_id] = user
        self.addCleanup(telegram_bot.user_data_store.pop, user_id, None)

        report = telegram_bot.format_comparison_report(user_id)

        self.assertIn("SBER", report)
        self.assertIn("ПРОДАВАТЬ", report)
        self.assertIn("4.00", report)
        self.assertIn("LKOH", report)
        self.assertIn("ПОКУПАТЬ", report)

    def test_risk_profile_command_uses_profiler_api(self):
        user_id = 789
        message = SimpleNamespace(text=None, replies=[])

        async def reply_text(text, **kwargs):
            message.replies.append((text, kwargs))

        message.reply_text = reply_text
        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=user_id),
            message=message,
        )
        self.addCleanup(telegram_bot.user_data_store.pop, user_id, None)
        self.addCleanup(telegram_bot.risk_profiler.reset_user_answers, user_id)

        state = asyncio.run(telegram_bot.risk_profile_command(update, None))
        self.assertEqual(state, telegram_bot.RISK_PROFILE)

        for _ in telegram_bot.risk_profiler.questions:
            answer_message = SimpleNamespace(text="1", replies=[])
            answer_message.reply_text = reply_text
            answer_update = SimpleNamespace(
                effective_user=SimpleNamespace(id=user_id),
                message=answer_message,
            )
            state = asyncio.run(
                telegram_bot.risk_answer_received(answer_update, None)
            )

        self.assertEqual(state, telegram_bot.ConversationHandler.END)
        self.assertEqual(
            telegram_bot.user_data_store[user_id].risk_profile,
            "Консервативный",
        )

    def test_risk_metrics_use_market_returns_and_report_missing_data(self):
        risk_report = portfolio.RiskManager.assess_portfolio_risk(
            [{"ticker": "A", "weight": 100, "returns": [-0.1, 0.0, 0.02]}],
            1000,
        )
        self.assertAlmostEqual(risk_report["risk_metrics"]["portfolio_var_95"], 0.09)
        self.assertAlmostEqual(risk_report["risk_metrics"]["max_potential_loss"], 90)

        missing_report = portfolio.RiskManager.assess_portfolio_risk(
            [{"ticker": "A", "weight": 100, "returns": []}],
            1000,
        )
        self.assertIsNone(missing_report["risk_metrics"]["portfolio_var_95"])


if __name__ == "__main__":
    unittest.main()
