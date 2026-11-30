"""Benchmark: Python PortfolioOptimizer vs optional C++ core (portfolio_core).

Usage:
    python bench_optimizer.py [--assets 10] [--iters 20] [--returns 250]

Requires only numpy (already in requirements.txt). The C++ comparison runs
only if `portfolio_core` is built and importable; otherwise Python-only timings
are reported.
"""

import argparse
import importlib
import logging
import statistics
import sys
import time

import numpy as np

from portfolio_optimizer import PortfolioOptimizer

logging.disable(logging.CRITICAL)

TICKERS = ["SBER", "LKOH", "YDEX", "GAZP", "MGNT", "NVTK", "ROSN", "CHMF", "TATN", "VTBR",
           "MOEX", "PLZL", "GMKN", "ALRS", "SNGS", "AFKS", "HYDR", "RUAL", "MTSS", "PHOR"]


def make_optimizer(n_assets: int, n_returns: int, seed: int = 42) -> PortfolioOptimizer:
    rng = np.random.default_rng(seed)
    opt = PortfolioOptimizer(risk_free_rate=0.02, max_allocation=0.20)
    for i in range(n_assets):
        ticker = TICKERS[i % len(TICKERS)] + (f"_{i // len(TICKERS)}" if i >= len(TICKERS) else "")
        rets = rng.normal(0.0004, 0.02, n_returns).tolist()
        opt.add_asset(ticker, ticker, rets, 100.0 + i)
    return opt


def bench(fn, iters: int) -> tuple[float, float]:
    """Return (mean_ms, p95_ms). First call is a warmup (lazy imports)."""
    fn()
    times = []
    for _ in range(iters):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    return statistics.mean(times), sorted(times)[int(len(times) * 0.95) - 1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", type=int, default=10)
    ap.add_argument("--iters", type=int, default=20)
    ap.add_argument("--returns", type=int, default=250)
    args = ap.parse_args()

    opt = make_optimizer(args.assets, args.returns)

    print(f"Assets: {args.assets} | Returns/asset: {args.returns} | Iterations: {args.iters}\n")

    mean_ms, p95_ms = bench(lambda: opt.optimize_portfolio(), args.iters)
    print(f"Python PortfolioOptimizer.optimize_portfolio: mean {mean_ms:.2f} ms, p95 {p95_ms:.2f} ms")

    try:
        cpp = importlib.import_module("portfolio_core")
    except ImportError:
        print("\nportfolio_core (C++) not built — skipped. Build with: build_cpp.bat / cmake .. && make")
        return 0

    print(f"\nportfolio_core imported: {cpp.__file__}")
    names = [n for n in dir(cpp) if not n.startswith("_")]
    print("Available bindings:", ", ".join(names) or "(none)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
