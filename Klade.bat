@echo off
rem Starts Klade in its own window. The first start installs what it needs, see app\desktop.py.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creating Python environment ...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from python.org, then run this again.
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" -m app.desktop
if errorlevel 1 pause
