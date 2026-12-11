@echo off
REM myAISky - FastAPI backend launcher (Windows)
REM Usage: double-click run.bat or run it from a terminal in the project root.
cd /d "%~dp0"
chcp 65001 >nul

if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

echo [myAISky] http://127.0.0.1:8000  (Ctrl+C to stop)
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
pause
