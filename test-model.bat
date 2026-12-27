@echo off
rem Drag a .gguf file onto this file, or run it to test the model saved in Settings.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install-local-model.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.tools.test_model %*
pause
