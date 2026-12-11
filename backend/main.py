"""
myAISky — AI Weather & Agent Monitoring Dashboard (FastAPI 백엔드)

실행 (프로젝트 루트에서):
    run.bat                                                   # Windows
    uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
    uvicorn backend.main:app --host 0.0.0.0 --port 8000       # 샌드박스/컨테이너

구조:
    backend/weather.py   날씨 데이터 수집 (기상청 → Open-Meteo → 샘플)
    backend/database.py  SQLite 기상 로그 저장소 (backend/weather_logs.db)
    frontend/            대시보드 템플릿 · CSS/JS · 이미지
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import database
from .database import WeatherLog
from .weather import KST, WeatherResponse, get_current_weather

# ---------------------------------------------------------------------------
# 경로 설정 (실행 위치와 무관하게 절대경로 사용)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
STATIC_DIR = FRONTEND_DIR / "static"
IMAGES_DIR = FRONTEND_DIR / "images"


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()  # 서버 시작 시 weather_logs.db 및 테이블 자동 생성
    yield


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    version="0.2.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def now_kst() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 응답/요청 모델
# ---------------------------------------------------------------------------
class ReportResponse(BaseModel):
    generated_at: str
    summary: str
    weather: WeatherResponse


class WeatherLogCreate(BaseModel):
    temperature: float = Field(..., ge=-100, le=100, description="기온 (°C)")
    condition: str = Field(..., min_length=1, max_length=50, description="날씨 상태 (예: 맑음)")
    timestamp: Optional[datetime] = Field(None, description="관측 시각 (생략 시 현재 KST)")


class WeatherLogList(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[WeatherLog]


# ---------------------------------------------------------------------------
# 날씨 API
# ---------------------------------------------------------------------------
@app.get("/api/weather", response_model=WeatherResponse)
def api_weather() -> WeatherResponse:
    """현재 기상 데이터를 JSON으로 반환."""
    return get_current_weather()


@app.post("/api/report", response_model=ReportResponse)
def api_report() -> ReportResponse:
    """수동 제어 패널의 '리포트 생성' — 현재 데이터 기반 간단 요약 (AI 에이전트 연동 전 초안)."""
    w = get_current_weather()
    temps = [p.temperature for p in w.hourly]
    trend = ""
    if temps:
        trend = f" 오늘 최저 {min(temps):.1f}°C / 최고 {max(temps):.1f}°C."
    summary = (
        f"{w.city} 현재 {w.condition} {w.condition_icon}, 기온 {w.temperature:.1f}°C"
        + (f" (체감 {w.feels_like:.1f}°C)" if w.feels_like is not None else "")
        + (f", 습도 {w.humidity:.0f}%" if w.humidity is not None else "")
        + (f", 풍속 {w.wind_speed:.1f}m/s" if w.wind_speed is not None else "")
        + "." + trend
    )
    return ReportResponse(generated_at=datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"), summary=summary, weather=w)


# ---------------------------------------------------------------------------
# SQLite 기상 로그 API
# ---------------------------------------------------------------------------
@app.post("/api/logs/collect", response_model=WeatherLog, status_code=201)
def collect_log() -> WeatherLog:
    """현재 기상 데이터를 받아와서 DB에 한 건 적재."""
    w = get_current_weather()
    return database.insert_log(temperature=w.temperature, condition=w.condition, timestamp=now_kst())


@app.post("/api/logs", response_model=WeatherLog, status_code=201)
def create_log(payload: WeatherLogCreate) -> WeatherLog:
    """기상 데이터를 직접 입력해 DB에 적재 (외부 수집기·테스트용)."""
    ts = payload.timestamp.isoformat(timespec="seconds") if payload.timestamp else now_kst()
    return database.insert_log(temperature=payload.temperature, condition=payload.condition.strip(), timestamp=ts)


@app.get("/api/logs", response_model=WeatherLogList)
def read_logs(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> WeatherLogList:
    """적재된 로그를 최신순으로 조회."""
    return WeatherLogList(
        total=database.count_logs(),
        limit=limit,
        offset=offset,
        items=database.list_logs(limit=limit, offset=offset),
    )


@app.get("/api/logs/{log_id}", response_model=WeatherLog)
def read_log(log_id: int) -> WeatherLog:
    log = database.get_log(log_id)
    if log is None:
        raise HTTPException(status_code=404, detail=f"log {log_id} not found")
    return log


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "time": datetime.now(KST).isoformat()}


# ---------------------------------------------------------------------------
# 대시보드 (frontend/templates/index.html 렌더링)
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html")
