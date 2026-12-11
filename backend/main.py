"""
myAISky — AI Weather & Agent Monitoring Dashboard

실행 (프로젝트 루트에서):
    run.bat
    또는  uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

날씨 데이터 소스 (우선순위):
    1) 기상청 단기예보 API (초단기실황) — 환경변수 KMA_SERVICE_KEY 가 있을 때
    2) Open-Meteo (API 키 불필요)       — 기본값
    3) 내장 샘플 데이터                  — 네트워크가 막힌 샌드박스용 폴백
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from typing import List

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import database
from .config import COLLECT_INTERVAL, DB_PATH, INDEX_HTML, KMA_SERVICE_KEY, KST, STATIC_DIR
from .schemas import ReportResponse, WeatherLog, WeatherLogCreate, WeatherResponse
from .weather import get_current_weather


def fetch_and_store() -> WeatherResponse:
    """기상청(→ 폴백) 데이터를 가져와 weather_logs 에 자동 적재 (관측 시각 기준 중복 방지)."""
    w = get_current_weather()
    if w.source.startswith("Sample"):
        return w  # 가짜 데이터는 DB에 넣지 않는다
    observed = datetime.strptime(w.observed_at, "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    log, created = database.save_observation(w.temperature, w.condition, observed)
    w.log_id, w.log_saved = log.id, created
    if created:
        print(f"[myAISky] stored log #{log.id}: {w.temperature}°C {w.condition} @ {log.timestamp} ({w.source})")
    return w


async def collect_forever(interval: int) -> None:
    """브라우저가 열려 있지 않아도 주기적으로 수집/적재."""
    while True:
        try:
            await run_in_threadpool(fetch_and_store)
        except Exception as exc:  # noqa: BLE001 — 수집 실패가 서버를 멈추지 않게
            print(f"[myAISky] background collect failed: {exc}")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()  # weather_logs.db 및 테이블 자동 생성
    print(f"[myAISky] SQLite DB ready: {DB_PATH}")
    print(f"[myAISky] KMA service key: {'loaded' if KMA_SERVICE_KEY else 'NOT SET (Open-Meteo fallback)'}")
    task = asyncio.create_task(collect_forever(COLLECT_INTERVAL)) if COLLECT_INTERVAL > 0 else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    version="0.2.0",
    lifespan=lifespan,
)

# frontend/static → /static (CSS, JS, 이미지). 실행 위치와 무관하게 절대경로 사용
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------------------
# 대시보드
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    """frontend/index.html 대시보드 반환."""
    return FileResponse(INDEX_HTML, media_type="text/html")


# ---------------------------------------------------------------------------
# 날씨 API
# ---------------------------------------------------------------------------
@app.get("/api/weather", response_model=WeatherResponse)
def api_weather() -> WeatherResponse:
    """기상청 실시간 데이터를 JSON으로 반환하고, 동시에 SQLite에 적재."""
    return fetch_and_store()


@app.post("/api/report", response_model=ReportResponse)
def api_report() -> ReportResponse:
    """수동 제어 패널의 '리포트 생성' — 현재 데이터 기반 간단 요약 (AI 에이전트 연동 전 초안)."""
    w = get_current_weather()
    temps = [p.temperature for p in w.hourly]
    trend = f" 오늘 최저 {min(temps):.1f}°C / 최고 {max(temps):.1f}°C." if temps else ""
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
    """현재 기상 데이터를 받아와서 weather_logs 테이블에 적재 (이미 있으면 기존 행 반환)."""
    w = fetch_and_store()
    if w.log_id is None:
        raise HTTPException(status_code=503, detail="live weather unavailable (sample data is not stored)")
    log = database.get_log(w.log_id)
    assert log is not None
    return log


@app.post("/api/logs", response_model=WeatherLog, status_code=201)
def create_log(payload: WeatherLogCreate) -> WeatherLog:
    """기온/상태를 직접 받아 적재 (입력값은 Pydantic으로 검증)."""
    return database.insert_log(payload.temperature, payload.condition.strip())


@app.get("/api/logs", response_model=List[WeatherLog])
def read_logs(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> List[WeatherLog]:
    """적재된 로그를 최신순으로 조회."""
    return database.list_logs(limit=limit, offset=offset)


@app.get("/api/logs/{log_id}", response_model=WeatherLog)
def read_log(log_id: int) -> WeatherLog:
    log = database.get_log(log_id)
    if log is None:
        raise HTTPException(status_code=404, detail="log not found")
    return log


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "time": datetime.now(KST).isoformat()}


if __name__ == "__main__":
    import uvicorn

    print("myAISky: http://127.0.0.1:8000  (프로젝트 루트에서 run.bat 실행을 권장)")
    uvicorn.run(
        "backend.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )
