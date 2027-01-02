@echo off
rem Every job of Klade with your own files: real model, real window, real Word and Excel. Nobody has to sit here.
rem Double-click: the files beside the folder of Klade. Or drop files or a folder onto this file.
rem Your files are only read, and nothing is sent anywhere. The report is my-files-report.zip, it holds texts and pictures of your files.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start Klade.bat first.
  pause
  exit /b 1
)
echo Close Klade first, the model needs the graphics memory.
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt playwright
".venv\Scripts\python.exe" tests\own_files.py %*
pause
