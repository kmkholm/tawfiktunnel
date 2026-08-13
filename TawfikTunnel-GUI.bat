@echo off
REM ===================================================================
REM  TawfikTunnel - DESKTOP (GUI) VERSION
REM  Double-click this file to open the app window.
REM  Developed by Dr. Mohammed Tawfik
REM ===================================================================

cd /d "%~dp0python"

REM Prefer pythonw.exe so no black console window sits behind the app.
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw -m tawfiktunnel gui
    exit /b 0
)

where python >nul 2>nul
if %errorlevel%==0 (
    start "" python -m tawfiktunnel gui
    exit /b 0
)

echo.
echo   Python was not found on this computer.
echo   Install it from https://www.python.org/downloads/
echo   (tick "Add python.exe to PATH" during setup), then run this file again.
echo.
pause
