@echo off
REM myAISky - start the FastAPI backend (backend/main.py) with auto-reload
cd /d "%~dp0"
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
