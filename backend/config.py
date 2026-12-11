"""경로 및 환경변수 설정."""

from __future__ import annotations

import os
from datetime import timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent


def _load_dotenv(path: Path) -> None:
    """프로젝트 루트의 .env 를 읽어 환경변수로 등록 (이미 설정된 값은 덮어쓰지 않음)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(PROJECT_ROOT / ".env")

FRONTEND_DIR = PROJECT_ROOT / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
INDEX_HTML = FRONTEND_DIR / "index.html"

# SQLite DB 파일 (기본: backend/weather_logs.db)
DB_PATH = Path(os.getenv("MYAISKY_DB_PATH", BACKEND_DIR / "weather_logs.db"))

KST = timezone(timedelta(hours=9))

CITY_NAME = os.getenv("MYAISKY_CITY", "Seoul")
LATITUDE = float(os.getenv("MYAISKY_LAT", "37.5665"))
LONGITUDE = float(os.getenv("MYAISKY_LON", "126.9780"))
# 기상청 격자 좌표 (서울 nx=55, ny=127)
KMA_NX = int(os.getenv("MYAISKY_KMA_NX", "55"))
KMA_NY = int(os.getenv("MYAISKY_KMA_NY", "127"))
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY") or None  # 공공데이터포털 인증키 (.env 또는 환경변수)

HTTP_TIMEOUT = 8

# 서버 백그라운드 자동 수집 주기(초). 0 이면 끔.
COLLECT_INTERVAL = int(os.getenv("MYAISKY_COLLECT_INTERVAL", "600"))
