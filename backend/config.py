"""경로 및 환경변수 설정."""

from __future__ import annotations

import os
from datetime import timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
INDEX_HTML = FRONTEND_DIR / "index.html"

# SQLite DB 파일 (기본: backend/weather_logs.db)
DB_PATH = Path(os.getenv("MYAISKY_DB_PATH", BACKEND_DIR / "weather_logs.db"))

KST = timezone(timedelta(hours=9))

CITY_NAME = os.getenv("MYAISKY_CITY", "Seoul")
LATITUDE = float(os.getenv("MYAISKY_LAT", "37.5665"))
LONGITUDE = float(os.getenv("MYAISKY_LON", "126.9780"))
# 기상청 격자 좌표 (서울 종로구 기준 nx=60, ny=127)
KMA_NX = int(os.getenv("MYAISKY_KMA_NX", "60"))
KMA_NY = int(os.getenv("MYAISKY_KMA_NY", "127"))
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY")  # 공공데이터포털 인증키 (Decoding 키)

HTTP_TIMEOUT = 5
