"""Compare pure Python and optional native portfolio optimization offline.

Examples:
    python bench_optimizer.py --assets 5 --iters 3 --returns 100 --max-weight 0.4
    python bench_optimizer.py --target-return 0.001 --max-weight 0.4
    python bench_optimizer.py --target-volatility 0.02 --max-weight 0.4
    python bench_optimizer.py --interactive

Synthetic assets are generated once and passed unchanged to both backends. The
native comparison is skipped with an explicit notice when portfolio_core is not
built or cannot be imported. No market data, credentials, or network is used.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import math
import statistics
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import numpy as np

from portfolio_optimizer import PortfolioOptimizer

logging.disable(logging.CRITICAL)

TICKERS = [
    "SBER", "LKOH", "YDEX", "GAZP", "MGNT", "NVTK", "ROSN", "CHMF", "TATN", "VTBR",
    "MOEX", "PLZL", "GMKN", "ALRS", "SNGS", "AFKS", "HYDR", "RUAL", "MTSS", "PHOR",
]
PROJECT_ROOT = Path(__file__).resolve().parent
NATIVE_IMPORT_PATHS = (
    PROJECT_ROOT / "cpp_core" / "build",
    PROJECT_ROOT / "cpp_core" / "build" / "Release",
)


class BackendUnavailable(RuntimeError):
    """Raised when a requested optimization backend cannot be constructed."""


class OptimizationError(RuntimeError):
    """Raised when a backend reports an unsuccessful optimization."""


@dataclass(frozen=True, slots=True)
class AssetSpec:
    """Immutable synthetic asset data shared by every backend."""

    ticker: str
    name: str
    returns: tuple[float, ...]
    price: float


@dataclass(frozen=True, slots=True)
class BackendReport:
    """Normalized metrics and deterministic timing fields for table output."""

    backend: str
    expected_return: float
    volatility: float
    sharpe_ratio: float
    weight_sum: float
    max_weight: float
    mean_ms: float
    p95_ms: float
    target_error: float | None = None


def build_asset_specs(n_assets: int, n_returns: int, seed: int = 42) -> list[AssetSpec]:
    """Generate a reproducible synthetic dataset with unique ticker labels."""
    _validate_integer("Asset count", n_assets, minimum=1)
    _validate_integer("Return observations", n_returns, minimum=2)
    _validate_integer("Random seed", seed, minimum=0)

    rng = np.random.default_rng(seed)
    specs = []
    for index in range(n_assets):
        ticker = TICKERS[index % len(TICKERS)]
        if index >= len(TICKERS):
            ticker += f"_{index // len(TICKERS)}"
        returns = tuple(float(value) for value in rng.normal(0.0004, 0.02, n_returns))
        specs.append(AssetSpec(ticker, ticker, returns, float(100 + index)))
    return specs


def resolve_mode(target_return: float | None, target_volatility: float | None) -> str:
    """Infer one optimization mode from the mutually exclusive target flags."""
    if target_return is not None and target_volatility is not None:
        raise ValueError("Specify only one of target return or target volatility.")
    if target_return is not None:
        return "return"
    if target_volatility is not None:
        return "volatility"
    return "sharpe"


def validate_parameters(
    assets: int,
    returns: int,
    iters: int,
    risk_free_rate: float,
    max_weight: float,
    mode: str,
    target_return: float | None,
    target_volatility: float | None,
) -> None:
    """Validate counts, finite values, target contracts, and allocation feasibility."""
    _validate_integer("Asset count", assets, minimum=1)
    _validate_integer("Return observations", returns, minimum=2)
    _validate_integer("Iterations", iters, minimum=1)
    risk_free_rate = _finite_number("Risk-free rate", risk_free_rate)
    max_weight = _finite_number("Maximum weight", max_weight)
    if not 0.0 < max_weight <= 1.0:
        raise ValueError("Maximum weight must be greater than 0 and at most 1.")
    if assets * max_weight < 1.0 - 1e-12:
        raise ValueError(
            f"Maximum weight {max_weight:.6g} is infeasible for {assets} assets; "
            "asset count times maximum weight must be at least 1."
        )
    if mode not in {"sharpe", "return", "volatility"}:
        raise ValueError("Mode must be sharpe, return, or volatility.")
    if target_return is not None and target_volatility is not None:
        raise ValueError("Target return and target volatility are mutually exclusive.")
    if mode == "sharpe" and (target_return is not None or target_volatility is not None):
        raise ValueError("Sharpe mode does not accept a target.")
    if mode == "return":
        if target_return is None:
            raise ValueError("Target-return mode requires a target return.")
        _finite_number("Target return", target_return)
    if mode == "volatility":
        if target_volatility is None:
            raise ValueError("Target-volatility mode requires a target volatility.")
        target_volatility = _finite_number("Target volatility", target_volatility)
        if target_volatility < 0:
            raise ValueError("Target volatility must be nonnegative.")


def load_cpp_module() -> Any | None:
    """Import portfolio_core from standard build locations, or return None."""
    for path in NATIVE_IMPORT_PATHS:
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))
    try:
        return importlib.import_module("portfolio_core")
    except ImportError:
        return None


def build_optimizer(
    specs: list[AssetSpec],
    backend: str,
    risk_free_rate: float,
    max_weight: float,
    *,
    cpp_module: Any | None = None,
) -> Any:
    """Construct one backend and populate it with the shared immutable assets."""
    if backend == "python":
        if find_spec("scipy") is None:
            raise BackendUnavailable(
                "SciPy is required for an honest SLSQP benchmark; equal-weight fallback is disabled."
            )
        optimizer = PortfolioOptimizer(risk_free_rate, max_weight)
    elif backend == "native":
        module = cpp_module if cpp_module is not None else load_cpp_module()
        if module is None:
            raise BackendUnavailable("portfolio_core is not built or could not be imported")
        optimizer = module.PortfolioOptimizer(risk_free_rate, max_weight)
    else:
        raise ValueError(f"Unknown backend: {backend}")

    for spec in specs:
        optimizer.add_asset(spec.ticker, spec.name, list(spec.returns), spec.price)
    return optimizer


def make_optimizer(n_assets: int, n_returns: int, seed: int = 42) -> PortfolioOptimizer:
    """Preserve the original Python-only factory for existing callers."""
    return build_optimizer(build_asset_specs(n_assets, n_returns, seed), "python", 0.02, 0.20)


def normalize_result(result: Mapping[str, Any] | object) -> dict[str, Any]:
    """Normalize Python mappings and native result objects to finite built-in values."""
    if isinstance(result, Mapping):
        success = bool(result.get("success", False))
        error_message = str(result.get("error_message", ""))
        portfolio = result.get("optimal_portfolio")
    else:
        success = bool(getattr(result, "success", False))
        error_message = str(getattr(result, "error_message", ""))
        portfolio = getattr(result, "optimal_portfolio", None)

    if not success:
        return {"success": False, "error_message": error_message or "Optimization failed."}
    if portfolio is None:
        raise ValueError("Successful backend result is missing optimal_portfolio.")

    if isinstance(portfolio, Mapping):
        raw_weights = portfolio.get("weights")
    else:
        raw_weights = getattr(portfolio, "weights", None)
    if raw_weights is None:
        raise ValueError("Successful backend result is missing portfolio weights.")

    def metric(name: str) -> float:
        value = portfolio.get(name) if isinstance(portfolio, Mapping) else getattr(portfolio, name)
        return _finite_number(f"Portfolio {name}", value)

    try:
        weights = {str(ticker): _finite_number(f"Weight for {ticker}", weight)
                   for ticker, weight in dict(raw_weights).items()}
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("Weight for", "Portfolio")):
            raise
        raise ValueError("Portfolio weights must be a numeric mapping.") from exc
    if not weights:
        raise ValueError("Portfolio weights must not be empty.")
    if any(weight < -1e-9 or weight > 1.0 + 1e-6 for weight in weights.values()):
        raise ValueError("Portfolio weights must be between 0 and 1.")
    weights = {ticker: max(0.0, weight) for ticker, weight in weights.items()}
    weight_sum = float(math.fsum(weights.values()))
    if not math.isclose(weight_sum, 1.0, rel_tol=0.0, abs_tol=1e-6):
        raise ValueError(f"Portfolio weights must sum to 1; received {weight_sum:.8f}.")
    volatility = metric("volatility")
    if volatility < 0:
        raise ValueError("Portfolio volatility must be nonnegative.")

    return {
        "success": True,
        "error_message": "",
        "expected_return": metric("expected_return"),
        "volatility": volatility,
        "sharpe_ratio": metric("sharpe_ratio"),
        "weights": weights,
        "weight_sum": weight_sum,
        "max_weight": float(max(weights.values())),
    }


def run_case(
    optimizer: Any,
    mode: str,
    target_return: float | None,
    target_volatility: float | None,
) -> Any:
    """Dispatch one normalized optimization request to a backend."""
    if mode == "sharpe":
        return optimizer.optimize_portfolio()
    if mode == "return" and target_return is not None:
        return optimizer.optimize_for_target_return(target_return)
    if mode == "volatility" and target_volatility is not None:
        return optimizer.optimize_for_target_volatility(target_volatility)
    raise ValueError(f"Invalid optimization request for mode {mode!r}.")


def bench(fn: Any, iters: int) -> tuple[float, float]:
    """Return mean and nearest-rank p95 milliseconds after one warmup call."""
    _validate_integer("Iterations", iters, minimum=1)
    fn()
    times = []
    for _ in range(iters):
        started = time.perf_counter()
        fn()
        times.append((time.perf_counter() - started) * 1000.0)
    return statistics.mean(times), sorted(times)[math.ceil(len(times) * 0.95) - 1]


def measure_backend(
    optimizer: Any,
    backend: str,
    mode: str,
    target_return: float | None,
    target_volatility: float | None,
    iters: int,
) -> BackendReport:
    """Benchmark one backend and normalize its last successful result."""
    latest: dict[str, Any] = {}

    def invoke() -> None:
        normalized = normalize_result(run_case(optimizer, mode, target_return, target_volatility))
        if not normalized["success"]:
            raise OptimizationError(f"{backend}: {normalized['error_message']}")
        latest.update(normalized)

    mean_ms, p95_ms = bench(invoke, iters)
    target = target_return if mode == "return" else target_volatility
    target_error = None
    if target is not None:
        actual = latest["expected_return"] if mode == "return" else latest["volatility"]
        target_error = float(abs(actual - target))
    return BackendReport(
        backend=backend,
        expected_return=latest["expected_return"],
        volatility=latest["volatility"],
        sharpe_ratio=latest["sharpe_ratio"],
        weight_sum=latest["weight_sum"],
        max_weight=latest["max_weight"],
        mean_ms=float(mean_ms),
        p95_ms=float(p95_ms),
        target_error=target_error,
    )


def run_comparison(
    specs: list[AssetSpec],
    risk_free_rate: float,
    max_weight: float,
    mode: str,
    target_return: float | None,
    target_volatility: float | None,
    iters: int,
) -> tuple[list[BackendReport], list[str]]:
    """Run Python and, when available, native C++ against identical asset data."""
    python = build_optimizer(specs, "python", risk_free_rate, max_weight)
    reports = [measure_backend(python, "Pure Python", mode, target_return, target_volatility, iters)]
    notices = []
    try:
        native = build_optimizer(specs, "native", risk_free_rate, max_weight)
    except BackendUnavailable:
        notices.append(
            "Native C++ comparison unavailable: portfolio_core is not built or could not be "
            "imported. Showing pure Python results only."
        )
    else:
        reports.append(
            measure_backend(native, "Native C++", mode, target_return, target_volatility, iters)
        )
    return reports, notices


def format_comparison(reports: list[BackendReport]) -> str:
    """Render normalized backend reports as a compact side-by-side table."""
    if not reports:
        raise ValueError("At least one backend report is required.")
    rows = [
        ("Expected return", lambda report: f"{report.expected_return:.6f}"),
        ("Volatility", lambda report: f"{report.volatility:.6f}"),
        ("Sharpe ratio", lambda report: f"{report.sharpe_ratio:.6f}"),
        ("Weight sum", lambda report: f"{report.weight_sum:.6f}"),
        ("Maximum weight", lambda report: f"{report.max_weight:.6f}"),
        ("Target error", lambda report: "-" if report.target_error is None else f"{report.target_error:.6f}"),
        ("Mean runtime (ms)", lambda report: f"{report.mean_ms:.2f}"),
        ("p95 runtime (ms)", lambda report: f"{report.p95_ms:.2f}"),
    ]
    metric_width = max(len("Metric"), *(len(label) for label, _ in rows))
    value_width = max(15, *(len(report.backend) + 2 for report in reports))
    header = f"{'Metric':<{metric_width}} " + " ".join(
        f"{report.backend:>{value_width}}" for report in reports
    )
    separator = "-" * len(header)
    lines = [header, separator]
    for label, formatter in rows:
        lines.append(
            f"{label:<{metric_width}} " + " ".join(
                f"{formatter(report):>{value_width}}" for report in reports
            )
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Run the scriptable or interactive offline comparison CLI."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    try:
        mode = resolve_mode(args.target_return, args.target_volatility)
        if args.interactive:
            print("Interactive portfolio comparison. Press Enter to accept each default.")
            parameters = _interactive_parameters(args, mode)
        else:
            parameters = {
                "assets": args.assets,
                "returns": args.returns,
                "iters": args.iters,
                "seed": args.seed,
                "risk_free_rate": args.risk_free_rate,
                "max_weight": args.max_weight,
                "mode": mode,
                "target_return": args.target_return,
                "target_volatility": args.target_volatility,
            }
        validation_parameters = parameters.copy()
        validation_parameters.pop("seed")
        validate_parameters(**validation_parameters)
        specs = build_asset_specs(parameters["assets"], parameters["returns"], parameters["seed"])
    except (EOFError, KeyboardInterrupt):
        print("\nInteractive input cancelled.")
        return 0
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    _print_configuration(parameters)
    try:
        reports, notices = run_comparison(
            specs,
            parameters["risk_free_rate"],
            parameters["max_weight"],
            parameters["mode"],
            parameters["target_return"],
            parameters["target_volatility"],
            parameters["iters"],
        )
    except (BackendUnavailable, OptimizationError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(format_comparison(reports))
    for notice in notices:
        print(f"\n{notice}")
    print(
        "\nNote: SLSQP and native stochastic optimization use different covariance conventions "
        "and can produce different valid weights and metrics."
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--assets", type=int, default=10, help="synthetic asset count (default: 10)")
    parser.add_argument("--returns", type=int, default=250, help="return observations per asset (default: 250)")
    parser.add_argument("--iters", type=int, default=20, help="timed iterations after warmup (default: 20)")
    parser.add_argument("--seed", type=int, default=42, help="nonnegative random seed (default: 42)")
    parser.add_argument("--risk-free-rate", type=float, default=0.02, help="finite periodic risk-free rate (default: 0.02)")
    parser.add_argument("--max-weight", type=float, default=0.20, help="maximum allocation per asset (default: 0.20)")
    parser.add_argument("--target-return", type=float, help="optimize for this finite expected return")
    parser.add_argument("--target-volatility", type=float, help="optimize for this nonnegative finite volatility")
    parser.add_argument("--interactive", action="store_true", help="prompt for parameters, using flags as defaults")
    return parser


def _interactive_parameters(args: argparse.Namespace, initial_mode: str) -> dict[str, Any]:
    """Prompt for validated individual values; EOF is handled by the caller."""
    assets = _prompt_value("Asset count", args.assets, lambda value: _parse_integer(value, 1))
    returns = _prompt_value("Return observations", args.returns, lambda value: _parse_integer(value, 2))
    iters = _prompt_value("Iterations", args.iters, lambda value: _parse_integer(value, 1))
    seed = _prompt_value("Random seed", args.seed, lambda value: _parse_integer(value, 0))
    risk_free_rate = _prompt_value("Risk-free rate", args.risk_free_rate, _parse_finite)
    max_weight = _prompt_value("Maximum weight", args.max_weight, _parse_finite)
    mode = _prompt_value("Mode (sharpe/return/volatility)", initial_mode, _parse_mode)
    target_return = None
    target_volatility = None
    if mode == "return":
        default = args.target_return if initial_mode == "return" and args.target_return is not None else 0.0005
        target_return = _prompt_value("Target return", default, _parse_finite)
    elif mode == "volatility":
        default = (
            args.target_volatility
            if initial_mode == "volatility" and args.target_volatility is not None
            else 0.009
        )
        target_volatility = _prompt_value("Target volatility", default, _parse_finite)
    return {
        "assets": assets,
        "returns": returns,
        "iters": iters,
        "seed": seed,
        "risk_free_rate": risk_free_rate,
        "max_weight": max_weight,
        "mode": mode,
        "target_return": target_return,
        "target_volatility": target_volatility,
    }


def _prompt_value(label: str, default: Any, converter: Any) -> Any:
    while True:
        raw = input(f"{label} [{default}]: ").strip()
        if not raw:
            return default
        try:
            return converter(raw)
        except ValueError as exc:
            print(f"Error: {exc}")


def _parse_integer(value: str, minimum: int) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"Enter an integer greater than or equal to {minimum}.") from exc
    if parsed < minimum:
        raise ValueError(f"Enter an integer greater than or equal to {minimum}.")
    return parsed


def _parse_finite(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError("Enter a finite number.") from exc
    if not math.isfinite(parsed):
        raise ValueError("Enter a finite number.")
    return parsed


def _parse_mode(value: str) -> str:
    mode = value.strip().casefold()
    if mode not in {"sharpe", "return", "volatility"}:
        raise ValueError("Enter sharpe, return, or volatility.")
    return mode


def _print_configuration(parameters: dict[str, Any]) -> None:
    mode_labels = {
        "sharpe": "maximum Sharpe",
        "return": "target return",
        "volatility": "target volatility",
    }
    print(
        f"Assets: {parameters['assets']} | Returns per asset: {parameters['returns']} | "
        f"Iterations: {parameters['iters']} | Seed: {parameters['seed']}"
    )
    print(f"Mode: {mode_labels[parameters['mode']]}")
    print(f"Risk-free rate: {parameters['risk_free_rate']:.6f}")
    print(f"Maximum weight: {parameters['max_weight']:.6f}")
    if parameters["target_return"] is not None:
        print(f"Target return: {parameters['target_return']:.6f}")
    if parameters["target_volatility"] is not None:
        print(f"Target volatility: {parameters['target_volatility']:.6f}")
    print()


def _validate_integer(name: str, value: int, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer greater than or equal to {minimum}.")


def _finite_number(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        raise ValueError(f"{name} must be a finite number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number.")
    return number


if __name__ == "__main__":
    sys.exit(main())
