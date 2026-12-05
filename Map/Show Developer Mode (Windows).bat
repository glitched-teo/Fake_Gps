@echo off
rem Double-click to make the iPhone show its Developer Mode switch
rem (Settings > Privacy & Security > Developer Mode). Needed once, on a phone that
rem has never been connected to a developer tool. It doesn't change anything else.
setlocal
cd /d "%~dp0"
title Fake GPS - Developer Mode

if not exist ".venv\Scripts\pymobiledevice3.exe" (
    echo First double-click "Open Fake GPS (Windows).bat" once, so it can set itself up.
    echo Then close its window and double-click this file again.
    pause
    exit /b 1
)
echo Plug in the iPhone with the cable and unlock it...
".venv\Scripts\pymobiledevice3.exe" amfi reveal-developer-mode
if errorlevel 1 (
    echo.
    echo That didn't work. Check that the iPhone is plugged in, unlocked and trusts this PC, then try again.
    pause
    exit /b 1
)
echo.
echo Done. On the iPhone, open Settings - Privacy ^& Security - Developer Mode and turn it on.
echo The iPhone restarts; when it's back on, confirm by tapping Turn On.
pause
