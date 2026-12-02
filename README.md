<p align="center">
  <img src="./assets/banner.svg" alt="Financial Exchange — Hybrid C++17 & Python Portfolio Optimizer" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/fawk-qp/financial_exchange/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fawk-qp/financial_exchange/ci.yml?branch=main&style=flat-square&label=CI&labelColor=090B10&color=34D399" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-090B10?style=flat-square&labelColor=00F0FF&logo=python&logoColor=090B10" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/C%2B%2B17-pybind11-090B10?style=flat-square&labelColor=C026D3&logo=cplusplus&logoColor=FFFFFF" alt="C++17 + pybind11" />
  <img src="https://img.shields.io/badge/SciPy-SLSQP-090B10?style=flat-square&labelColor=8B5CF6" alt="SciPy SLSQP" />
  <img src="https://img.shields.io/badge/Tests-30%20Pytest%20%2B%20C%2B%2B%20CI-090B10?style=flat-square&labelColor=FF2A85" alt="30 Pytest + C++ CI" />
  <img src="https://img.shields.io/badge/License-MIT-090B10?style=flat-square&labelColor=34D399" alt="MIT License" />
</p>

<p align="center">
  Experimental Markowitz portfolio-optimization toolkit with a pure Python (<code>SciPy SLSQP</code>) backend, an optional C++17 native backend exposed through <code>pybind11</code>, a deterministic offline interactive comparison CLI, and a Russian-language Telegram interface.
</p>

> **Disclaimer:** This project is for engineering and educational use only. It does not provide investment advice. Synthetic benchmark results are not forecasts or trading recommendations.

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Offline portfolio comparison

Install the two numerical dependencies and run a comparison from the repository root:

```bash
python -m pip install "numpy>=1.24" "scipy>=1.11"
python bench_optimizer.py --assets 5 --iters 3 --returns 100 --risk-free-rate 0.0002 --max-weight 0.4
```

The following output was captured on a host without the native extension. Runtime values naturally vary by machine; all financial metrics came from the real SciPy SLSQP optimizer using seed `42`.

```text
Metric                Pure Python
---------------------------------
Expected return          0.000954
Volatility               0.010545
Sharpe ratio             0.071486
Weight sum               1.000000
Maximum weight           0.400000
Target error                    -
Mean runtime (ms)            5.26
p95 runtime (ms)             6.40

Native C++ comparison unavailable: portfolio_core is not built or could not be imported. Showing pure Python results only.
```

When `portfolio_core` is available, the same table gains a `Native C++` column. Missing native code is always reported explicitly; the CLI never fabricates a native result.

### Scriptable options

| Option | Default | Behavior |
| --- | ---: | --- |
| `--assets N` | `10` | Generate `N` synthetic assets; must be positive. |
| `--returns N` | `250` | Generate `N` return observations per asset; minimum `2`. |
| `--iters N` | `20` | Run `N` timed iterations after one warmup; must be positive. |
| `--seed N` | `42` | Set a nonnegative deterministic random seed. |
| `--risk-free-rate RATE` | `0.02` | Set the finite periodic risk-free rate used in Sharpe calculations. |
| `--max-weight WEIGHT` | `0.20` | Cap each allocation in `(0, 1]`; `assets * max-weight` must be at least `1`. |
| `--target-return VALUE` | none | Optimize for a finite expected return instead of maximum Sharpe. |
| `--target-volatility VALUE` | none | Optimize for a nonnegative finite volatility instead of maximum Sharpe. |
| `--interactive` | off | Prompt for every parameter, using supplied flags as defaults. |

The two target flags are mutually exclusive. With neither target, the CLI maximizes the Sharpe ratio. In target modes, `Target error` is the absolute difference between the requested target and the final reported metric; it is `-` in Sharpe mode.

Examples:

```bash
python bench_optimizer.py --assets 5 --iters 2 --returns 100 --max-weight 0.4 --target-return 0.0004
python bench_optimizer.py --assets 5 --iters 2 --returns 100 --max-weight 0.4 --target-volatility 0.009
```

Exit status `2` indicates invalid arguments or infeasible allocation constraints. Exit status `1` indicates that an optimizer was available but could not produce a valid portfolio, such as a target outside its feasible range. Native absence alone is not an error when the Python result succeeds.

### Interactive mode

```bash
python bench_optimizer.py --interactive --assets 5 --returns 100 --iters 2 --max-weight 0.4
```

Press Enter to accept each displayed default, or enter a new value. The prompts cover asset count, observations, iterations, seed, risk-free rate, maximum weight, optimization mode, and the relevant target. Invalid values are explained and prompted again. EOF or Ctrl+C prints `Interactive input cancelled.` and exits without starting an optimization, so scripted runs cannot hang waiting for more input.

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Backend architecture

```text
Deterministic AssetSpec sequence (same seed, returns, prices)
                         |
             +-----------+-----------+
             |                       |
     Pure Python               Native C++ (optional)
     SciPy SLSQP             portfolio_core / pybind11
     sample covariance       population covariance
             |                       |
             +-----------+-----------+
                         |
              Normalized finite metrics
       return / volatility / Sharpe / weights / timing
```

- `portfolio_optimizer.py` provides the Python implementation. The comparison CLI requires SciPy so a missing dependency cannot be misreported as an SLSQP benchmark through the optimizer's equal-weight fallback.
- `cpp_core/portfolio_optimizer.h` and `cpp_core/r4tn.cpp` implement the native optimizer, including stochastic simulated annealing and target adjustments. `cpp_core/bindings.cpp` exposes it as `portfolio_core`.
- `bench_optimizer.py` generates each synthetic asset once, passes identical returns and prices to both constructors, normalizes Python dictionaries/native objects, rejects failed or non-finite results, and measures mean and nearest-rank p95 runtime after warmup.
- Python and C++ use different optimization algorithms and covariance conventions. Different valid weights and metrics are expected; identical outputs are not a correctness requirement. Native simulated annealing is stochastic, so its timings and selected weights can vary between runs.

The CLI searches for `portfolio_core` on the normal Python import path, `cpp_core/build`, and `cpp_core/build/Release`.

## Build the native extension

A C++17 compiler, CMake, Python development headers, and pybind11 are required.

### Windows

Create the expected `venv` environment, install the requirements, then run:

```bat
build_cpp.bat
```

### Linux or macOS

```bash
python -m pip install pybind11 cmake
cmake -S cpp_core -B cpp_core/build \
  -DCMAKE_BUILD_TYPE=Release \
  -DPython3_EXECUTABLE="$(which python)" \
  -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build cpp_core/build --config Release --parallel 2
python -c "from bench_optimizer import load_cpp_module; assert load_cpp_module() is not None"
```

GitHub Actions performs this native build and runs Sharpe, target-return, and target-volatility comparison smoke tests on Ubuntu. Local Python-only output remains supported when no compiler or extension is available.

## Telegram application

The offline CLI does not import the Telegram bot. The interactive application additionally uses the dependencies in `requirements.txt`, market-data access, and credentials configured through a local `.env` file:

- `TG_BOT_TOKEN` for the Telegram bot;
- `TINKOFF_TOKEN` for T-Investments integration;
- `TG_CHAT_ID` for the original portfolio workflow;
- `TOKEN_STORAGE_KEY` on platforms without Windows DPAPI.

After installing and configuring the application dependencies, start the bot with `python telegram_bot.py`. Its user interface remains Russian; this documentation is English.

| Command | Current handler behavior |
| --- | --- |
| `/start`, `/help` | Show the introduction or command help. |
| `/rebalance` | Start the guided portfolio-optimization conversation. |
| `/risk_profile` | Run the risk-tolerance questionnaire. |
| `/profile` | Retrieve and display the current T-Investments portfolio. |
| `/suggest` | Generate recommendations using current settings. |
| `/status` | Show system and backend status. |
| `/what_to_do` | Show the next-action guidance. |
| `/cancel` | Cancel an active guided conversation. |

The original Tinkoff workflow is started separately with `python portfolio.py`.

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Verification

Run the complete unit suite and CLI checks (with the application dependencies installed):

```bash
python -m pytest -q
python -m compileall -q portfolio_optimizer.py secure_storage.py risk_profiler.py bench_optimizer.py
python bench_optimizer.py --assets 5 --iters 3 --returns 100 --max-weight 0.4
```

For the minimal offline CI dependency set, the equivalent test selection is `python -m pytest test_system.py tests/test_bench_optimizer.py -q`.

`test_yfinance.py` and `test_tinkoff_integration.py` are manual network/integration scripts, not offline unit tests; they require their respective external services and credentials. Never commit `.env`, `.secure_tokens.json`, tokens, virtual environments, logs, build output, or generated credentials.

## License

MIT License. See `LICENSE`.
