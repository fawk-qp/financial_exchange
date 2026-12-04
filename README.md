<p align="center">
  <img src="./assets/banner.svg" alt="Financial Exchange — Hybrid C++17 and Python Markowitz Portfolio Optimizer" width="100%" />
</p>

# Financial Exchange

A Markowitz portfolio optimizer with a SciPy SLSQP backend, an optional C++17 extension built with pybind11, and an offline CLI that compares them on the same inputs.

<p align="center">
  <a href="https://github.com/fawk-qp/financial_exchange/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fawk-qp/financial_exchange/ci.yml?branch=main&style=flat-square&label=CI&labelColor=0B0E14&color=141A24" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-141A24?style=flat-square&labelColor=0B0E14&logo=python&logoColor=F2F4F8" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/C%2B%2B17-pybind11-141A24?style=flat-square&labelColor=0B0E14&logo=cplusplus&logoColor=F2F4F8" alt="C++17 pybind11" />
  <img src="https://img.shields.io/badge/SciPy-SLSQP-141A24?style=flat-square&labelColor=0B0E14" alt="SciPy SLSQP" />
  <img src="https://img.shields.io/badge/Tests-30%2F30%20Pass-141A24?style=flat-square&labelColor=0B0E14" alt="30/30 Offline Pytest" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-141A24?style=flat-square&labelColor=0B0E14" alt="MIT license" /></a>
</p>

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Quickstart

```sh
python -m pip install numpy scipy cryptography pytest
python -m pytest -q --tb=short test_system.py tests/test_bench_optimizer.py
```

Run from the repository root with Python 3.11. Output captured on Windows:

```text
30 passed, 30 subtests passed in 1.65s
```

## Architecture

- [`portfolio_optimizer.py`](portfolio_optimizer.py) uses SciPy SLSQP and sample covariance.
- [`cpp_core/`](cpp_core/) builds `portfolio_core`, which uses simulated annealing and population covariance.
- [`bench_optimizer.py`](bench_optimizer.py) gives both backends the same synthetic returns and reports results for whichever backends are available.

## Verification

The offline pytest suite checks the Python optimizer, storage, risk profiling, and the CLI's input validation, backend adapters, and reporting. Comparator tests that use stubs do not exercise the compiled extension.

The [CI workflow](.github/workflows/ci.yml) builds and imports the extension on Ubuntu, runs the CLI in all three modes, and runs the offline pytest suite. CMake does not register any CTest tests.

A local Windows Release build with Clang 23.1.7 and pybind11 3.1.0 loaded `portfolio_core` and completed the same three CLI smoke runs. They check that the native path executes, not that it satisfies every constraint. The local maximum-Sharpe run reported a native maximum weight of `0.409901` against a requested cap of `0.4`.

The other test files are outside the command above. Some integration scripts require market-data access or local credentials.

### Build the native extension

Use the same Python environment for the build and import. Install CMake and pybind11:

```sh
python -m pip install cmake pybind11
```

On Linux or macOS with a C++17 compiler and Python development headers:

```sh
cmake -S cpp_core -B cpp_core/build \
  -DCMAKE_BUILD_TYPE=Release \
  -DPython3_EXECUTABLE="$(command -v python)" \
  -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
```

On Windows with MSVC and the Windows SDK, from PowerShell:

```powershell
cmake -S cpp_core -B cpp_core/build `
  -DCMAKE_BUILD_TYPE=Release `
  "-DPython3_EXECUTABLE=$(python -c 'import sys; print(sys.executable)')" `
  "-Dpybind11_DIR=$(python -m pybind11 --cmakedir)"
```

Then build and check that Python can load the module from the repository root:

```sh
cmake --build cpp_core/build --config Release
python -c "from bench_optimizer import load_cpp_module; assert load_cpp_module()"
```

For LLVM-MinGW builds, add the toolchain's runtime DLL directory with `os.add_dll_directory` before importing. Without the extension, the CLI reports Python results only.

<p align="center">
  <img src="./assets/divider.svg" alt="" width="100%" />
</p>

## Benchmark

To compare runtimes, build the Release extension first and run this workload from the repository root:

```sh
python bench_optimizer.py
```

The defaults are maximum Sharpe mode, 10 synthetic assets with 250 observations each, seed `42`, a periodic risk-free rate of `0.02`, and a weight cap of `0.20`. Each backend gets 20 timed calls after one warm-up. The timer includes optimization and result normalization, not asset generation or backend setup. The seed fixes the inputs, not the native solver's randomness.

Compare mean and p95 on the same machine and record the CPU, OS, compiler and build type, and Python, NumPy, and SciPy versions with any timings. Check the reported weights and target error before comparing latency: the solvers differ, and a faster result is not useful if it misses the constraints. No speedup is claimed.

See the [synthetic efficient-frontier plot](assets/efficient-frontier.png) for an illustration of the return and volatility trade-off, not a timing result or a market forecast. This project is not investment advice.

## Other CLI modes

- `--target-return VALUE` and `--target-volatility VALUE` select a target instead of maximum Sharpe. Use only one.
- `--interactive` prompts for settings; Enter accepts a default, and EOF or Ctrl+C cancels.
- `--help` lists the defaults and options. Exit `2` means invalid input; exit `1` means optimization failed.

## Telegram bot

Install `requirements.txt` and set `TG_BOT_TOKEN`, `TINKOFF_TOKEN`, and `TG_CHAT_ID` in a local `.env`. On platforms without Windows DPAPI, you can also set `TOKEN_STORAGE_KEY`. Keep credentials out of Git.

Start the Russian-language bot with `python telegram_bot.py`. Use `/help` for commands, `/profile` for holdings, `/risk_profile` for the questionnaire, and `/rebalance` for allocation suggestions.

[MIT license](LICENSE) · Radim ([`fawk-qp`](https://github.com/fawk-qp))
