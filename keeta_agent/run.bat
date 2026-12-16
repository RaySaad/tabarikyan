@echo off
rem Keeta agent on Windows: the first run prepares everything, then opens the interface.
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
  py -3 -m venv venv || (echo Install Python 3.10+ from python.org first & pause & exit /b 1)
)
venv\Scripts\python -m pip install -q -r requirements.txt || (pause & exit /b 1)
venv\Scripts\python -m playwright install chromium || (pause & exit /b 1)
venv\Scripts\python -m agent --open
if errorlevel 1 pause
