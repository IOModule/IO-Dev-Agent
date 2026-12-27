@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title IO Dev Agent Studio (v1.2.0) — Windows Setup

echo ================================================================
echo       IO DEV AGENT STUDIO (v1.2.0) — WINDOWS SETUP
echo ================================================================
echo.

REM 1. Detect Python 3
set "PYCMD="
where py >nul 2>nul
if %errorlevel%==0 set "PYCMD=py -3"
if not defined PYCMD (
    where python >nul 2>nul
    if %errorlevel%==0 set "PYCMD=python"
)

if not defined PYCMD (
    echo [!] Python 3.9+ was not found on this PC.
    where winget >nul 2>nul
    if %errorlevel%==0 (
        set /p INSTPY="Install Python 3.12 now via winget? [Y/N]: "
        if /I "!INSTPY!"=="Y" (
            winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
            echo.
            echo [IMPORTANT] Python installed. Close this window, open a new PowerShell/CMD,
            echo and run setup_windows.bat again so Windows refreshes PATH.
            pause
            exit /b 0
        )
    )
    echo Please install Python 3.9+ from https://www.python.org/downloads/
    echo (Check "Add Python to PATH" during installation.)
    pause
    exit /b 1
)

for /f "delims=" %%v in ('%PYCMD% --version') do echo [OK] %%v detected (zero pip packages required).

echo.
echo ----------------------------------------------------------------
echo   OPTIONAL: Local AI via Ollama (Runs beside Internet)
echo ----------------------------------------------------------------
echo IO Dev Agent already works using Dev/ cache + Internet datasheets.
echo Adding Local Ollama lets you also synthesize pinouts for rare
echo components offline/free, and you can toggle it ON/OFF anytime on
echo the main page.
echo.
set "USE_OLLAMA=false"
set "SELECTED_MODEL="
set /p USEAI="Do you want to install/configure Local Ollama AI? [y/N]: "

if /I "%USEAI%"=="Y" (
    set "USE_OLLAMA=true"
    where ollama >nul 2>nul
    if %errorlevel% neq 0 (
        echo [*] Installing Ollama via winget...
        where winget >nul 2>nul
        if %errorlevel%==0 (
            winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
        ) else (
            echo [!] winget not found. Download Ollama from: https://ollama.com/download/windows
            pause
            exit /b 1
        )
    ) else (
        echo [OK] Ollama is already installed.
    )

    REM Refresh PATH in case Ollama was just installed in %LOCALAPPDATA%\Programs\Ollama
    set "PATH=%LOCALAPPDATA%\Programs\Ollama;%PATH%"

    REM Start Ollama server if not listening
    powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:11434/api/tags | Out-Null; exit 0 } catch { exit 1 }"
    if %errorlevel% neq 0 (
        echo [*] Starting local Ollama server...
        start "" /B ollama serve
        timeout /t 4 /nobreak >nul
    )

    echo.
    echo Choose a suitable local LLM model for your Windows PC:
    echo   1^) llama3.2:3b         ^(~2.0 GB^) — Recommended ^(Fast, 8-16 GB RAM laptops^)
    echo   2^) qwen2.5-coder:3b    ^(~1.9 GB^) — Lightweight Coding ^& Electronics ^(8 GB RAM^)
    echo   3^) qwen2.5-coder:7b    ^(~4.7 GB^) — Best Quality for Electronics/Code ^(16 GB+ RAM / GPU^)
    echo   4^) Both llama3.2:3b + qwen2.5-coder:7b ^(~6.7 GB^) — Fast daily + Smart coding
    echo   5^) Skip download ^(keep models already installed in Ollama^)
    echo.
    set "MCHOICE=1"
    set /p MCHOICE="Select option [1-5] (default 1): "

    if "!MCHOICE!"=="1" (
        ollama pull llama3.2:3b
        set "SELECTED_MODEL=llama3.2:3b"
    ) else if "!MCHOICE!"=="2" (
        ollama pull qwen2.5-coder:3b
        set "SELECTED_MODEL=qwen2.5-coder:3b"
    ) else if "!MCHOICE!"=="3" (
        ollama pull qwen2.5-coder:7b
        set "SELECTED_MODEL=qwen2.5-coder:7b"
    ) else if "!MCHOICE!"=="4" (
        ollama pull llama3.2:3b
        ollama pull qwen2.5-coder:7b
        set "SELECTED_MODEL=llama3.2:3b"
    ) else (
        echo [*] Keeping existing Ollama models.
    )
)

REM Save Local AI preference into local_settings.json
%PYCMD% -c "from io_dev_agent.models import save_local_settings; s = save_local_settings({'use_ollama': '%USE_OLLAMA%'=='true', 'ollama_model': '%SELECTED_MODEL%'}); print(f'[OK] Saved Local AI setting: use_ollama={s[\"use_ollama\"]}, model={s[\"ollama_model\"] or \"auto\"}')"

echo.
echo Setup complete! Next time, double-click start_windows.bat to launch.
set /p RUNNOW="Launch IO Dev Agent Studio now? [Y/n]: "
if /I not "%RUNNOW%"=="N" (
    call "%~dp0start_windows.bat"
)
endlocal
