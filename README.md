<p align="center">
  <img src="./assets/banner.svg" alt="Financial Exchange — Hybrid C++17 & Python Portfolio Optimizer" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/fawk-qp/financial_exchange/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fawk-qp/financial_exchange/ci.yml?branch=main&style=flat-square&label=CI&labelColor=0D1117&color=161B22" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-242933?style=flat-square&labelColor=0D1117&logo=python&logoColor=F2F4F8" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/C%2B%2B17-pybind11-242933?style=flat-square&labelColor=0D1117&logo=cplusplus&logoColor=F2F4F8" alt="C++17 + pybind11" />
  <img src="https://img.shields.io/badge/SciPy-SLSQP-161B22?style=flat-square&labelColor=0D1117" alt="SciPy SLSQP" />
  <img src="https://img.shields.io/badge/Tests-30%20Pytest%20%2B%20C%2B%2B%20CI-242933?style=flat-square&labelColor=0D1117" alt="30 Pytest + C++ CI" />
  <img src="https://img.shields.io/badge/License-MIT-161B22?style=flat-square&labelColor=0D1117" alt="MIT License" />
</p>

<p align="center">
  Markowitz mean-variance portfolio optimizer pairing a <strong>pure Python (<code>SciPy SLSQP</code>)</strong> backend with an optional <strong>C++17 <code>pybind11</code> native core</strong>, a deterministic offline comparison CLI, and a Russian-language Telegram interface.
</p>

> **Disclaimer:** Engineering and educational software only — not investment advice. Synthetic benchmark metrics are deterministic demonstrations, not market forecasts.

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Visual Proof & Benchmarks

### Constrained Efficient Frontier (`seed=42`, `max_weight=0.40`)

<p align="center">
  <img src="./assets/efficient-frontier.png" alt="Markowitz Efficient Frontier on synthetic dataset (seed=42)" width="100%" />
</p>

### Backend Latency & Sharpe Comparison (`Pure Python SLSQP` vs `C++17 portfolio_core`)

<p align="center">
  <img src="./assets/backend-benchmark.png" alt="SciPy SLSQP vs C++17 portfolio_core benchmark chart" width="100%" />
</p>

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Architecture

```mermaid
flowchart LR
    CLI["bench_optimizer.py CLI / API"] --> GEN["AssetSpec Sequence (seed, returns, prices)"]
    BOT["telegram_bot.py / portfolio.py"] --> GEN
    GEN --> PY["Pure Python (SciPy SLSQP · sample cov)"]
    GEN --> CPP["C++17 pybind11 portfolio_core (Simulated Annealing · pop cov)"]
    PY --> NORM["Normalized Finite Metrics (return, vol, Sharpe, weights, p95 ms)"]
    CPP -. "optional native module" .-> NORM
    NORM --> OUT["Comparison Table / Telegram Recommendations"]
```

- `bench_optimizer.py` constructs identical `AssetSpec` inputs once, detects `portfolio_core` dynamically (`cpp_core/build` or Python import path), rejects non-finite outputs, and explicitly reports when the local host runs pure-Python fallback only.
- Python (`SLSQP`) and C++17 (`portfolio_core` simulated annealing) use different algorithms and covariance conventions (`ddof=1` vs population), so valid portfolios naturally differ slightly in weights and Sharpe ratio.

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Deep-Dives

<details>
<summary><strong>Captured Comparison Tables (Local Pure-Python Fallback vs Ubuntu CI Native C++17)</strong></summary>

### Local host (`Pure Python` fallback, Windows)

```text
$ python bench_optimizer.py --assets 5 --iters 3 --returns 100 --risk-free-rate 0.0002 --max-weight 0.4
Metric                Pure Python
---------------------------------
Expected return          0.000954
Volatility               0.010545
Sharpe ratio             0.071486
Weight sum               1.000000
Maximum weight           0.400000
Target error                    -
Mean runtime (ms)            6.83
p95 runtime (ms)             7.52

Native C++ comparison unavailable: portfolio_core is not built or could not be imported. Showing pure Python results only.
```

### Ubuntu CI native build (`Pure Python` vs `Native C++17 portfolio_core`)

| Mode (`assets=5, returns=100, seed=42`) | Backend | Expected Return | Volatility | Sharpe Ratio | Max Weight | Target Error | Mean / p95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Max Sharpe** | Pure Python (SLSQP) | `0.000954` | `0.010545` | `0.071486` | `0.400000` | `-` | `3.51` / `3.60` |
| **Max Sharpe** | Native C++ (`portfolio_core`) | `0.000990` | `0.010691` | `0.073943` | `0.409680` | `-` | `15.79` / `15.83` |
| **Target Return (`0.0004`)** | Pure Python (SLSQP) | `0.000400` | `0.008424` | `0.023741` | `0.264445` | `0.000000` | `3.44` / `3.55` |
| **Target Return (`0.0004`)** | Native C++ (`portfolio_core`) | `0.000400` | `0.008399` | `0.023813` | `0.264913` | `0.000000` | `15.53` / `15.57` |
| **Target Volatility (`0.0090`)** | Pure Python (SLSQP) | `0.000613` | `0.009000` | `0.045869` | `0.316459` | `0.000000` | `3.79` / `3.84` |
| **Target Volatility (`0.0090`)** | Native C++ (`portfolio_core`) | `0.000623` | `0.009000` | `0.047053` | `0.319479` | `0.000000` | `15.61` / `15.62` |

</details>

<details>
<summary><strong>CLI Flags, Target Modes &amp; Exit Status Reference</strong></summary>

| Option | Default | Behavior |
| --- | ---: | --- |
| `--assets N` | `10` | Generate `N` synthetic assets; must be positive. |
| `--returns N` | `250` | Generate `N` return observations per asset; minimum `2`. |
| `--iters N` | `20` | Run `N` timed iterations after one warmup; must be positive. |
| `--seed N` | `42` | Set a nonnegative deterministic random seed. |
| `--risk-free-rate RATE` | `0.02` | Set the finite periodic risk-free rate used in Sharpe calculations. |
| `--max-weight WEIGHT` | `0.20` | Cap each allocation in `(0, 1]`; `assets * max-weight >= 1`. |
| `--target-return VALUE` | none | Optimize for a finite expected return instead of maximum Sharpe. |
| `--target-volatility VALUE` | none | Optimize for a nonnegative finite volatility instead of maximum Sharpe. |
| `--interactive` | off | Prompt for every parameter, using supplied CLI flags as defaults. |

- `--target-return` and `--target-volatility` are mutually exclusive.
- Exit status `2` indicates invalid arguments or infeasible constraints; exit status `1` indicates an optimizer failure (such as an unreachable target). Native absence alone is never an error when Python succeeds.

```bash
python bench_optimizer.py --assets 5 --iters 2 --returns 100 --max-weight 0.4 --target-return 0.0004
python bench_optimizer.py --assets 5 --iters 2 --returns 100 --max-weight 0.4 --target-volatility 0.009
```

</details>

<details>
<summary><strong>Interactive CLI Mode &amp; Telegram Bot Commands</strong></summary>

### Interactive CLI transcript

```console
$ python bench_optimizer.py --interactive --assets 5 --returns 100 --iters 2 --max-weight 0.4
Asset count [5]:
Return observations per asset [100]:
Benchmark iterations [2]:
Random seed [42]:
Periodic risk-free rate [0.02]: 0.0002
Maximum weight per asset [0.4]:
Optimization mode (sharpe/return/volatility) [sharpe]: sharpe
```

Press Enter to accept any shown default. EOF or `Ctrl+C` prints `Interactive input cancelled.` and exits cleanly without hanging.

### Telegram application (`telegram_bot.py` &amp; `portfolio.py`)

Requires `requirements.txt` dependencies and local `.env` credentials (`TG_BOT_TOKEN`, `TINKOFF_TOKEN`, `TG_CHAT_ID`, and optional `TOKEN_STORAGE_KEY` on non-DPAPI platforms). The bot UI remains in Russian; start with `python telegram_bot.py`.

| Command | Handler Behavior |
| --- | --- |
| `/start`, `/help` | Show introduction and command overview. |
| `/rebalance` | Guided portfolio-optimization conversation. |
| `/risk_profile` | Interactive risk-tolerance questionnaire. |
| `/profile` | Fetch and display current T-Investments holdings. |
| `/suggest` | Generate allocation suggestions under active constraints. |
| `/status` | Report backend and integration health. |
| `/what_to_do` | Next-step portfolio guidance. |
| `/cancel` | Abort the active conversation flow. |

</details>

<details>
<summary><strong>Native C++17 Build &amp; Verification Suite</strong></summary>

### Build `portfolio_core` (Windows &amp; Linux/macOS)

```bat
:: Windows (inside project venv with MSVC + CMake + pybind11)
build_cpp.bat
```

```bash
# Linux / macOS
python -m pip install pybind11 cmake
cmake -S cpp_core -B cpp_core/build \
  -DCMAKE_BUILD_TYPE=Release \
  -DPython3_EXECUTABLE="$(which python)" \
  -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build cpp_core/build --config Release --parallel 2
python -c "from bench_optimizer import load_cpp_module; assert load_cpp_module() is not None"
```

### Offline &amp; full test verification

```bash
python -m pytest test_system.py tests/test_bench_optimizer.py -q
python -m compileall -q portfolio_optimizer.py secure_storage.py risk_profiler.py bench_optimizer.py
```

`test_yfinance.py` and `test_tinkoff_integration.py` are manual network scripts requiring live credentials. Never commit `.env`, `.secure_tokens.json`, tokens, or virtual environments.

</details>

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Quick Start

```bash
python -m pip install "numpy>=1.24" "scipy>=1.11"
python bench_optimizer.py --assets 5 --iters 3 --returns 100 --risk-free-rate 0.0002 --max-weight 0.4
```

MIT License · See [`LICENSE`](LICENSE) · Author: **Radim** ([`@fawk-qp`](https://github.com/fawk-qp))
