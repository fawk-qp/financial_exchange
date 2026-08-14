@echo off
echo Building C++ Portfolio Optimizer Core...
echo.

REM Check if venv exists
if not exist "venv\Scripts\activate.bat" (
    echo Error: Virtual environment not found. Please create it first.
    pause
    exit /b 1
)

REM Activate virtual environment
call venv\Scripts\activate.bat

REM Install pybind11 if not already installed
pip show pybind11 >nul 2>&1
if %errorlevel% neq 0 (
    echo Installing pybind11...
    pip install pybind11
)

REM Install cmake if not already installed
pip show cmake >nul 2>&1
if %errorlevel% neq 0 (
    echo Installing cmake...
    pip install cmake
)

REM Create build directory
if not exist "cpp_core\build" mkdir cpp_core\build
cd cpp_core\build

REM Configure with CMake
echo Configuring with CMake...
cmake .. -DCMAKE_BUILD_TYPE=Release

if %errorlevel% neq 0 (
    echo CMake configuration failed!
    cd ..\..
    pause
    exit /b 1
)

REM Build the project
echo Building project...
cmake --build . --config Release

if %errorlevel% neq 0 (
    echo Build failed!
    cd ..\..
    pause
    exit /b 1
)

cd ..\..

echo.
echo Build completed successfully!
echo The portfolio_core module is ready to use.
pause