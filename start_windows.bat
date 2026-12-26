@echo off
setlocal
cd /d "%~dp0"
title IO Dev Agent Studio

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m io_dev_agent.cli gui --port 8765
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    python -m io_dev_agent.cli gui --port 8765
    goto :done
)

echo.
echo [ERROR] Python 3 was not found on this computer.
echo Please install Python 3.9+ from https://www.python.org/downloads/
echo (Be sure to check "Add Python to PATH" during installation.)
echo.
pause
exit /b 1

:done
if %errorlevel% neq 0 pause
