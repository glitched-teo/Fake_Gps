@echo off
rem Double-click to open the Fake GPS map on Windows.
rem Keep this window open while you use the map: closing it, or unplugging the iPhone,
rem shows your real location again.
setlocal
cd /d "%~dp0"
title Fake GPS

if exist ".venv\Scripts\pymobiledevice3.exe" goto run

echo Setting up Fake GPS - only the first time. This takes a minute or two...
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Python isn't installed. Install it from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" in the installer. Then double-click this file again.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install pymobiledevice3
if errorlevel 1 (
    echo.
    echo Installing pymobiledevice3 failed. Check the internet connection, then double-click this file again.
    pause
    exit /b 1
)

:run
".venv\Scripts\python.exe" -u server.py
pause
