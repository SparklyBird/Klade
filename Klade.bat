@echo off
rem Starts Klade in its own window. The first start installs what it needs.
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

fc /b requirements.txt ".venv\installed.txt" >nul 2>nul
if errorlevel 1 (
  echo Installing packages ...
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo Package install failed. See the message above.
    pause
    exit /b 1
  )
  copy /y requirements.txt ".venv\installed.txt" >nul
)

".venv\Scripts\python.exe" -m app.desktop
if errorlevel 1 pause
