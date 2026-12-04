"""Offline tests for portfolio comparison CLI adapters and reporting."""

import io
import math
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import bench_optimizer as bench


def sample_report(backend: str = "Pure Python", **overrides: float) -> bench.BackendReport:
    """Create a hand-checked report with independently chosen metric values."""
    values = {
        "expected_return": 0.01,
        "volatility": 0.10,
        "sharpe_ratio": 0.50,
        "weight_sum": 1.0,
        "max_weight": 0.40,
        "mean_ms": 1.25,
        "p95_ms": 2.0,
        "target_error": None,
    }
    values.update(overrides)
    return bench.BackendReport(backend=backend, **values)


class AssetSpecificationTests(unittest.TestCase):
    def test_generation_is_deterministic_finite_and_uniquely_labelled(self) -> None:
        first = bench.build_asset_specs(25, 12, seed=7)
        second = bench.build_asset_specs(25, 12, seed=7)

        self.assertEqual(first, second)
        self.assertEqual(len(first), 25)
        self.assertEqual(len({spec.ticker for spec in first}), 25)
        self.assertEqual(first[20].ticker, "SBER_1")
        for spec in first:
            self.assertEqual(len(spec.returns), 12)
            self.assertTrue(math.isfinite(spec.price))
            self.assertTrue(all(math.isfinite(value) for value in spec.returns))

    def test_different_seeds_change_the_return_series(self) -> None:
        first = bench.build_asset_specs(3, 12, seed=7)
        second = bench.build_asset_specs(3, 12, seed=8)

        self.assertNotEqual(first[0].returns, second[0].returns)


class ValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.values = {
            "assets": 5,
            "returns": 20,
            "iters": 2,
            "risk_free_rate": 0.02,
            "max_weight": 0.40,
            "mode": "sharpe",
            "target_return": None,
            "target_volatility": None,
        }

    def validate(self, **changes: object) -> None:
        values = self.values | changes
        bench.validate_parameters(**values)

    def test_valid_sharpe_and_target_modes_are_accepted(self) -> None:
        self.validate()
        self.validate(mode="return", target_return=0.001)
        self.validate(mode="volatility", target_volatility=0.0)

    def test_counts_and_iterations_are_strictly_validated(self) -> None:
        for changes in (
            {"assets": 0},
            {"assets": -1},
            {"assets": True},
            {"returns": 1},
            {"returns": 2.5},
            {"iters": 0},
            {"iters": -2},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.validate(**changes)

    def test_rates_weights_and_targets_must_be_finite(self) -> None:
        for changes in (
            {"risk_free_rate": float("nan")},
            {"risk_free_rate": float("inf")},
            {"max_weight": float("nan")},
            {"mode": "return", "target_return": float("inf")},
            {"mode": "volatility", "target_volatility": float("nan")},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.validate(**changes)

    def test_maximum_weight_bounds_and_feasibility_are_enforced(self) -> None:
        for weight in (0.0, -0.1, 1.1):
            with self.subTest(weight=weight), self.assertRaises(ValueError):
                self.validate(max_weight=weight)
        with self.assertRaisesRegex(ValueError, "feasible"):
            self.validate(max_weight=0.10)

    def test_target_mode_contracts_are_enforced(self) -> None:
        cases = (
            {"mode": "unknown"},
            {"mode": "return"},
            {"mode": "volatility"},
            {"mode": "sharpe", "target_return": 0.01},
            {"mode": "return", "target_return": 0.01, "target_volatility": 0.02},
            {"mode": "volatility", "target_volatility": -0.01},
        )
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.validate(**changes)

    def test_target_flags_resolve_to_one_scriptable_mode(self) -> None:
        self.assertEqual(bench.resolve_mode(None, None), "sharpe")
        self.assertEqual(bench.resolve_mode(0.01, None), "return")
        self.assertEqual(bench.resolve_mode(None, 0.02), "volatility")
        with self.assertRaises(ValueError):
            bench.resolve_mode(0.01, 0.02)


class BackendAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.specs = bench.build_asset_specs(2, 5, seed=11)

    def test_python_and_native_builders_receive_identical_asset_data(self) -> None:
        class FakeNative:
            def __init__(self, risk_free_rate: float, max_allocation: float) -> None:
                self.risk_free_rate = risk_free_rate
                self.max_allocation = max_allocation
                self.assets = []

            def add_asset(self, ticker, name, returns, current_price) -> None:
                self.assets.append((ticker, name, tuple(returns), current_price))

        module = SimpleNamespace(PortfolioOptimizer=FakeNative)
        python = bench.build_optimizer(self.specs, "python", 0.01, 0.60)
        native = bench.build_optimizer(self.specs, "native", 0.01, 0.60, cpp_module=module)

        python_assets = [
            (asset["ticker"], asset["name"], tuple(asset["returns"]), asset["current_price"])
            for asset in python.assets
        ]
        expected = [(spec.ticker, spec.name, spec.returns, spec.price) for spec in self.specs]
        self.assertEqual(python_assets, expected)
        self.assertEqual(native.assets, expected)
        self.assertEqual(python.risk_free_rate, native.risk_free_rate)
        self.assertEqual(python.max_allocation, native.max_allocation)

    def test_unknown_and_unavailable_backends_are_explicit(self) -> None:
        with self.assertRaises(ValueError):
            bench.build_optimizer(self.specs, "unknown", 0.01, 0.60)
        with patch.object(bench, "load_cpp_module", return_value=None):
            with self.assertRaises(bench.BackendUnavailable):
                bench.build_optimizer(self.specs, "native", 0.01, 0.60)

    def test_mapping_and_native_results_normalize_to_builtin_numbers(self) -> None:
        mapping = {
            "success": True,
            "optimal_portfolio": {
                "expected_return": np.float64(0.02),
                "volatility": np.float64(0.10),
                "sharpe_ratio": np.float64(0.30),
                "weights": {"A": np.float64(0.60), "B": np.float64(0.40)},
            },
        }
        native = SimpleNamespace(
            success=True,
            error_message="",
            optimal_portfolio=SimpleNamespace(
                expected_return=0.03,
                volatility=0.20,
                sharpe_ratio=0.40,
                weights={"A": 0.25, "B": 0.75},
            ),
        )

        python_result = bench.normalize_result(mapping)
        native_result = bench.normalize_result(native)

        self.assertEqual(python_result["weights"], {"A": 0.60, "B": 0.40})
        self.assertEqual(python_result["weight_sum"], 1.0)
        self.assertEqual(python_result["max_weight"], 0.60)
        self.assertEqual(native_result["weights"], {"A": 0.25, "B": 0.75})
        for result in (python_result, native_result):
            for key in ("expected_return", "volatility", "sharpe_ratio", "weight_sum", "max_weight"):
                self.assertIs(type(result[key]), float)
            self.assertTrue(all(type(weight) is float for weight in result["weights"].values()))

    def test_failed_results_remain_failures(self) -> None:
        result = bench.normalize_result({"success": False, "error_message": "infeasible target"})

        self.assertFalse(result["success"])
        self.assertEqual(result["error_message"], "infeasible target")
        self.assertNotIn("weights", result)

    def test_non_finite_or_unbalanced_success_results_are_rejected(self) -> None:
        base = {
            "success": True,
            "optimal_portfolio": {
                "expected_return": 0.01,
                "volatility": 0.10,
                "sharpe_ratio": 0.2,
                "weights": {"A": 0.40, "B": 0.40},
            },
        }
        with self.assertRaisesRegex(ValueError, "sum to 1"):
            bench.normalize_result(base)
        base["optimal_portfolio"]["weights"] = {"A": float("nan"), "B": 1.0}
        with self.assertRaisesRegex(ValueError, "finite"):
            bench.normalize_result(base)

    def test_run_case_dispatches_each_optimization_mode(self) -> None:
        class FakeOptimizer:
            def optimize_portfolio(self):
                return {"mode": "sharpe"}

            def optimize_for_target_return(self, target):
                return {"mode": "return", "target": target}

            def optimize_for_target_volatility(self, target):
                return {"mode": "volatility", "target": target}

        optimizer = FakeOptimizer()
        self.assertEqual(bench.run_case(optimizer, "sharpe", None, None)["mode"], "sharpe")
        self.assertEqual(
            bench.run_case(optimizer, "return", 0.01, None),
            {"mode": "return", "target": 0.01},
        )
        self.assertEqual(
            bench.run_case(optimizer, "volatility", None, 0.02),
            {"mode": "volatility", "target": 0.02},
        )
        with self.assertRaises(ValueError):
            bench.run_case(optimizer, "invalid", None, None)

    def test_measure_backend_rejects_optimizer_failure(self) -> None:
        class FailedOptimizer:
            def optimize_portfolio(self):
                return {"success": False, "error_message": "no feasible portfolio"}

        with patch.object(bench, "bench", side_effect=lambda fn, iters: (fn(), 1.0, 2.0)[1:]):
            with self.assertRaisesRegex(bench.OptimizationError, "no feasible portfolio"):
                bench.measure_backend(FailedOptimizer(), "Pure Python", "sharpe", None, None, 2)


class ComparisonFormattingTests(unittest.TestCase):
    def test_table_places_python_and_native_metrics_side_by_side(self) -> None:
        reports = [
            sample_report(target_error=0.001),
            sample_report(
                "Native C++",
                expected_return=0.012,
                volatility=0.11,
                sharpe_ratio=0.60,
                max_weight=0.35,
                mean_ms=0.75,
                p95_ms=1.0,
            ),
        ]

        output = bench.format_comparison(reports)

        self.assertIn("Metric", output)
        self.assertIn("Pure Python", output)
        self.assertIn("Native C++", output)
        self.assertIn("Expected return", output)
        self.assertIn("Volatility", output)
        self.assertIn("Sharpe ratio", output)
        self.assertIn("Mean runtime (ms)", output)
        self.assertIn("0.012000", output)
        self.assertIn("0.600000", output)
        self.assertIn("0.75", output)
        self.assertIn("0.001000", output)

    def test_python_only_table_does_not_fabricate_native_metrics(self) -> None:
        output = bench.format_comparison([sample_report()])

        self.assertIn("Pure Python", output)
        self.assertNotIn("Native C++", output)
        self.assertNotIn("nan", output.casefold())


class CliTests(unittest.TestCase):
    def invoke(
        self,
        argv: list[str],
        *,
        stdin: str = "",
        reports: list[bench.BackendReport] | None = None,
        notices: list[str] | None = None,
    ) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        selected_reports = reports if reports is not None else [sample_report(), sample_report("Native C++")]
        with (
            patch("sys.stdin", io.StringIO(stdin)),
            patch.object(bench, "run_comparison", return_value=(selected_reports, notices or [])),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            result = bench.main(argv)
        return result, stdout.getvalue(), stderr.getvalue()

    def test_scriptable_sharpe_comparison_prints_configuration_and_table(self) -> None:
        result, stdout, stderr = self.invoke(
            [
                "--assets",
                "5",
                "--returns",
                "20",
                "--iters",
                "1",
                "--max-weight",
                "0.4",
                "--risk-free-rate",
                "0.01",
            ]
        )

        self.assertEqual(result, 0)
        self.assertIn("Mode: maximum Sharpe", stdout)
        self.assertIn("Assets: 5", stdout)
        self.assertIn("Risk-free rate: 0.010000", stdout)
        self.assertIn("Maximum weight: 0.400000", stdout)
        self.assertIn("Native C++", stdout)
        self.assertIn("Check the reported weights and target error", stdout)
        self.assertEqual(stderr, "")

    def test_target_return_flag_selects_target_mode(self) -> None:
        result, stdout, _ = self.invoke(
            ["--assets", "5", "--max-weight", "0.4", "--target-return", "0.001"]
        )

        self.assertEqual(result, 0)
        self.assertIn("Mode: target return", stdout)
        self.assertIn("Target return: 0.001000", stdout)

    def test_target_volatility_flag_selects_target_mode(self) -> None:
        result, stdout, _ = self.invoke(
            ["--assets", "5", "--max-weight", "0.4", "--target-volatility", "0.02"]
        )

        self.assertEqual(result, 0)
        self.assertIn("Mode: target volatility", stdout)
        self.assertIn("Target volatility: 0.020000", stdout)

    def test_missing_native_extension_prints_graceful_notice(self) -> None:
        notice = (
            "Native C++ comparison unavailable: portfolio_core is not built or could not be "
            "imported. Showing pure Python results only."
        )

        result, stdout, stderr = self.invoke(
            ["--assets", "5", "--max-weight", "0.4"],
            reports=[sample_report()],
            notices=[notice],
        )

        self.assertEqual(result, 0)
        self.assertIn(notice, stdout)
        self.assertNotIn("Native C++\n", stdout)
        self.assertEqual(stderr, "")

    def test_invalid_flags_return_two_before_comparison(self) -> None:
        cases = [
            ["--assets", "0"],
            ["--returns", "1"],
            ["--iters", "0"],
            ["--risk-free-rate", "nan"],
            ["--max-weight", "0"],
            ["--assets", "5", "--max-weight", "0.1"],
            ["--target-return", "0.01", "--target-volatility", "0.02"],
            ["--target-volatility", "-0.01"],
            ["--unknown"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                result, _, stderr = self.invoke(argv)
                self.assertEqual(result, 2)
                self.assertNotEqual(stderr, "")

    def test_scripted_interactive_defaults_run_comparison(self) -> None:
        result, stdout, stderr = self.invoke(
            ["--interactive", "--assets", "5", "--returns", "20", "--iters", "1", "--max-weight", "0.4"],
            stdin="\n" * 7,
        )

        self.assertEqual(result, 0)
        self.assertIn("Interactive portfolio comparison", stdout)
        self.assertIn("Mode: maximum Sharpe", stdout)
        self.assertIn("Pure Python", stdout)
        self.assertEqual(stderr, "")

    def test_scripted_interactive_target_mode_uses_prompted_value(self) -> None:
        result, stdout, _ = self.invoke(
            ["--interactive", "--assets", "5", "--returns", "20", "--iters", "1", "--max-weight", "0.4"],
            stdin="\n" * 6 + "return\n0.001\n",
        )

        self.assertEqual(result, 0)
        self.assertIn("Mode: target return", stdout)
        self.assertIn("Target return: 0.001000", stdout)

    def test_interactive_volatility_default_matches_demo_scale(self) -> None:
        result, stdout, _ = self.invoke(
            ["--interactive", "--assets", "5", "--returns", "20", "--iters", "1", "--max-weight", "0.4"],
            stdin="\n" * 6 + "volatility\n\n",
        )

        self.assertEqual(result, 0)
        self.assertIn("Mode: target volatility", stdout)
        self.assertIn("Target volatility: 0.009000", stdout)

    def test_interactive_rejects_invalid_input_without_hanging(self) -> None:
        result, stdout, _ = self.invoke(
            ["--interactive", "--assets", "5", "--returns", "20", "--iters", "1"],
            stdin="\n" * 4 + "nan\n0.02\n0.4\nsharpe\n",
        )

        self.assertEqual(result, 0)
        self.assertIn("Error:", stdout)
        self.assertIn("Mode: maximum Sharpe", stdout)

    def test_interactive_eof_cancels_cleanly(self) -> None:
        result, stdout, stderr = self.invoke(["--interactive"], stdin="")

        self.assertEqual(result, 0)
        self.assertIn("Interactive input cancelled.", stdout)
        self.assertEqual(stderr, "")


if __name__ == "__main__":
    unittest.main()
