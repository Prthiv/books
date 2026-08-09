@echo off
echo ====================================================
echo             Atlas Publishing OS Setup
echo ====================================================
echo.

:: Check Python installation
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python was not found in your path. Please install Python 3.10+
    pause
    exit /b 1
)

:: Create Virtual Environment
echo [*] Creating virtual environment...
python -m venv venv
if %errorlevel% neq 0 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)

:: Activate and install dependencies
echo [*] Activating virtual environment...
call venv\Scripts\activate

echo [*] Installing package dependencies from requirements.txt...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [WARNING] Failed to install some requirements. Continuing package setup...
)

echo [*] Installing Atlas CLI package in editable developer mode...
pip install -e .
if %errorlevel% neq 0 (
    echo [ERROR] Package setup failed.
    pause
    exit /b 1
)

echo.
echo ====================================================
echo [✓] SUCCESS: Setup Completed!
echo ====================================================
echo.
echo To begin:
echo 1. Ensure Ollama is running and qwen3:30b-a3b is loaded.
echo 2. Run 'venv\Scripts\activate' to enter virtual environment.
echo 3. Run 'atlas init FitnessBook' to initialize.
echo.
pause
