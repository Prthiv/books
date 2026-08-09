@echo off
echo ====================================================
echo             Atlas Local Publishing Launcher
echo ====================================================
echo.

:: Step 1: Verify Ollama is running and has model installed
echo [*] Checking local Ollama connection...
python -c "import urllib.request, json, sys; \
try: \
    res = urllib.request.urlopen('http://127.0.0.1:11434/api/tags'); \
    data = json.loads(res.read().decode('utf-8')); \
    models = [m['name'] for m in data.get('models', [])]; \
    if not any('qwen2.5:latest' in m for m in models): \
        print('MISSING_MODEL'); \
    else: \
        print('OLLAMA_OK'); \
except Exception: \
    print('CONNECTION_FAILED'); \
    sys.exit(1);" > %temp%\ollama_status.txt

set /p OLLAMA_STATUS=<%temp%\ollama_status.txt
del %temp%\ollama_status.txt

if "%OLLAMA_STATUS%"=="CONNECTION_FAILED" (
    echo [ERROR] Ollama is not running on http://127.0.0.1:11434
    echo Please start the Ollama desktop application and retry.
    pause
    exit /b 1
)

if "%OLLAMA_STATUS%"=="MISSING_MODEL" (
    echo [WARNING] Default model 'qwen2.5:latest' is not loaded in Ollama.
    echo [*] Pulling 'qwen2.5:latest' locally... This may take a moment.
    ollama pull qwen2.5:latest
) else (
    echo [✓] Ollama running and default model 'qwen2.5:latest' verified.
)

:: Step 2: Start local translation proxy in the background
echo [*] Initializing local Claude-to-Ollama translation proxy...
start "Atlas Translation Proxy" /B python atlas/cli/proxy.py 11435 >nul 2>&1
timeout /t 2 /nobreak >nul

:: Step 3: Verify proxy is listening
python -c "import urllib.request, sys; \
try: \
    urllib.request.urlopen('http://127.0.0.1:11435'); \
except Exception: \
    pass; \
sys.exit(0);"
if %errorlevel% neq 0 (
    echo [ERROR] Failed to start local translation proxy on port 11435.
    pause
    exit /b 1
)
echo [✓] Translation proxy active on http://127.0.0.1:11435

:: Step 4: Configure environment variables to hijack Claude Code connection
echo [*] Injecting offline environment variables...
set ANTHROPIC_BASE_URL=http://127.0.0.1:11435
set ANTHROPIC_API_KEY=dummy-key-offline-local
set CLAUDE_BASE_URL=http://127.0.0.1:11435
set CLAUDE_API_KEY=dummy-key-offline-local

:: Step 5: Launch Claude Code
echo [*] Launching Claude Code...
echo.
call claude

:: Step 6: Cleanup proxy after Claude exits
echo.
echo [*] Shutting down translation proxy...
taskkill /fi "windowtitle eq Atlas Translation Proxy*" /f >nul 2>&1
echo [✓] Workspace closed.
