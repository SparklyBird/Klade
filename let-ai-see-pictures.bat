@echo off
rem Lets the local model see pictures in the chat. Downloads one small file (122 MB) next to the model. Run it once.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start Klade.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.tools.get_vision
pause
