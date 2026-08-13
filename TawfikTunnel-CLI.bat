@echo off
REM ===================================================================
REM  TawfikTunnel - TERMINAL (COMMAND LINE) VERSION
REM  Double-click to get a free public link for a local port, or run
REM  it from a terminal with your own options, e.g.
REM      TawfikTunnel-CLI.bat --port 3000 --subdomain myapp
REM  Developed by Dr. Mohammed Tawfik
REM ===================================================================

setlocal
cd /d "%~dp0python"

where python >nul 2>nul
if not %errorlevel%==0 (
    echo.
    echo   Python was not found on this computer.
    echo   Install it from https://www.python.org/downloads/
    echo   (tick "Add python.exe to PATH" during setup), then run this file again.
    echo.
    pause
    exit /b 1
)

REM Arguments given? Pass them straight through.
if not "%~1"=="" (
    python -m tawfiktunnel share %*
    echo.
    pause
    exit /b 0
)

REM No arguments: ask which port to share.
set "PORT="
set /p PORT=Which local port do you want to share? [8000]:
if "%PORT%"=="" set "PORT=8000"

python -m tawfiktunnel share --port %PORT%
echo.
pause
