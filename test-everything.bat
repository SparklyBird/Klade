@echo off
rem The big test: real model, real Word, Excel and PowerPoint, and every page of the window. About an hour, nobody has to sit here.
rem Only invented files are used. The report is test-report.zip, nothing is sent anywhere.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start Klade.bat first.
  pause
  exit /b 1
)
echo Close Klade first, the model needs the graphics memory.
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt pytest playwright
".venv\Scripts\python.exe" tests\everything.py %*
pause
