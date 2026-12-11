@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1

if not exist .venv (
  echo [1/3] Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo ERROR: Python not found. Install Python 3.10+ from https://python.org.
    pause
    exit /b 1
  )
)

call .venv\Scripts\activate.bat

echo [2/3] Checking dependencies...
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet
if errorlevel 1 (
  echo ERROR: Could not install dependencies. Check your internet connection.
  pause
  exit /b 1
)

echo [3/3] Starting Basvuru Radar...
python run.py
pause
