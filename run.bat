@echo off
REM myAISky - start the FastAPI backend (backend/main.py) with auto-reload
cd /d "%~dp0"
chcp 65001 >nul

if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

echo [myAISky] http://127.0.0.1:8000  (Ctrl+C to stop)
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
pause
