@echo off
REM ===================================================================
REM  TawfikTunnel - FREE PUBLIC LINK (one click)
REM
REM  Double-click this file to get a public HTTPS link for a local port,
REM  with a QR code you can scan from your phone. No account, no VPS,
REM  no cost. The link works on every device, including mobile data.
REM
REM  It uses a free third-party relay (localhost.run / serveo). Your
REM  traffic passes through that relay - read PRIVACY.md before sharing
REM  anything sensitive.
REM
REM  Developed by Dr. Mohammed Tawfik
REM ===================================================================

REM Show the QR block characters correctly.
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

setlocal
cd /d "%~dp0python"

where ssh >nul 2>nul
if not %errorlevel%==0 (
    echo.
    echo   Windows needs the built-in "OpenSSH Client" for free relay mode.
    echo   Turn it on:  Settings ^> System ^> Optional features ^> Add a feature
    echo                ^> OpenSSH Client ^> Install
    echo   Then run this file again.
    echo.
    pause
    exit /b 1
)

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

REM Arguments given? Pass them straight through (e.g. --port 3000).
if not "%~1"=="" (
    python -m tawfiktunnel relay %*
    echo.
    pause
    exit /b 0
)

REM No arguments: ask which local port to share.
set "PORT="
set /p PORT=Which local port do you want to share on the internet? [8000]:
if "%PORT%"=="" set "PORT=8000"

echo.
echo   Opening a free public link for localhost:%PORT% ...
echo   (Keep this window open. Press Ctrl+C to stop sharing.)
echo.

python -m tawfiktunnel relay --port %PORT%

echo.
pause
