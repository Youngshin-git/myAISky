"""
myAISky — AI Weather & Agent Monitoring Dashboard

실행 (프로젝트 루트에서):
    run.bat
    또는  uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

날씨 데이터 소스:
    Korea Meteorological Administration (KMA) — 기상청 초단기실황 getUltraSrtNcst (서울 nx=55, ny=127)
      · 인증키: 환경변수 / .env 의 KMA_SERVICE_KEY
      · 실패 시 내장 샘플 데이터로 화면만 유지 (DB 에는 적재하지 않음)
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from typing import List

import requests
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import database
from .config import (
    CITY_NAME,
    COLLECT_INTERVAL,
    DB_PATH,
    HTTP_TIMEOUT,
    INDEX_HTML,
    KMA_NX,
    KMA_NY,
    KMA_SERVICE_KEY,
    KST,
    STATIC_DIR,
)
from .schemas import HourlyPoint, ReportResponse, WeatherLog, WeatherLogCreate, WeatherResponse


# ---------------------------------------------------------------------------
# 기상청(KMA) 초단기실황 API 연동
# ---------------------------------------------------------------------------
# 기상청 강수형태(PTY) 코드
KMA_PTY = {
    "0": ("강수 없음", "🌤️"), "1": ("비", "🌧️"), "2": ("비/눈", "🌨️"), "3": ("눈", "❄️"),
    "5": ("빗방울", "🌦️"), "6": ("빗방울/눈날림", "🌨️"), "7": ("눈날림", "🌨️"),
}


# 기상청 하늘상태(SKY) 코드 — 초단기예보에서 제공
KMA_SKY = {"1": ("맑음", "☀️"), "3": ("구름많음", "⛅"), "4": ("흐림", "☁️")}

KMA_BASE_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"
KMA_SOURCE = "Korea Meteorological Administration (KMA)"


class KMAError(RuntimeError):
    pass


def _kma_request(operation: str, base: datetime, base_time: str) -> list:
    """기상청 API 호출. 오류 메시지에 인증키가 노출되지 않도록 요청 URL은 감춘다."""
    if not KMA_SERVICE_KEY:
        raise KMAError("KMA_SERVICE_KEY not set")
    params = {
        "serviceKey": KMA_SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": 100,
        "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"),
        "base_time": base_time,
        "nx": KMA_NX,
        "ny": KMA_NY,
    }
    try:
        res = requests.get(f"{KMA_BASE_URL}/{operation}", params=params, timeout=HTTP_TIMEOUT)
    except requests.RequestException as exc:
        raise KMAError(f"{operation}: network error ({type(exc).__name__})") from None
    if res.status_code != 200:
        raise KMAError(f"{operation}: HTTP {res.status_code}")
    try:
        body = res.json()["response"]
    except ValueError:
        # 인증키 오류 등은 JSON 대신 XML 로 응답한다
        raise KMAError(f"{operation}: non-JSON response (check service key)") from None
    header = body["header"]
    if header["resultCode"] != "00":
        raise KMAError(f"{operation}: {header['resultCode']} {header['resultMsg']}")
    return body["body"]["items"]["item"]


def _fetch_ncst(now: datetime) -> tuple[datetime, dict]:
    """초단기실황: 매시 정각 자료가 약 40분 후 제공. 자료가 아직 없으면 한 시간 전으로 재시도."""
    base = now - timedelta(hours=1) if now.minute < 40 else now
    try:
        items = _kma_request("getUltraSrtNcst", base, base.strftime("%H00"))
    except KMAError as exc:
        if "NO_DATA" not in str(exc) and " 03 " not in str(exc):
            raise
        base -= timedelta(hours=1)
        items = _kma_request("getUltraSrtNcst", base, base.strftime("%H00"))
    return base.replace(minute=0, second=0, microsecond=0), {i["category"]: i["obsrValue"] for i in items}


def _fetch_fcst(now: datetime) -> tuple[str | None, List[HourlyPoint]]:
    """초단기예보(getUltraSrtFcst): 현재 시각에 가장 가까운 하늘상태(SKY) + 향후 6시간 기온(T1H).

    매시 30분 발표, 약 45분 후 제공. 실패해도 예외 없이 (None, []) 반환.
    """
    base = now - timedelta(hours=1) if now.minute < 45 else now
    try:
        items = _kma_request("getUltraSrtFcst", base, base.strftime("%H30"))
    except KMAError as exc:
        print(f"[myAISky] KMA forecast lookup skipped: {exc}")
        return None, []
    sky = sorted((i["fcstDate"] + i["fcstTime"], i["fcstValue"]) for i in items if i["category"] == "SKY")
    t1h = sorted((i["fcstDate"] + i["fcstTime"], i["fcstValue"]) for i in items if i["category"] == "T1H")
    forecast = [
        HourlyPoint(time=f"{key[8:10]}:{key[10:12]}", temperature=float(v))
        for key, v in t1h
        if key[:8] == now.strftime("%Y%m%d")  # 오늘 트렌드 그래프에 들어갈 것만
    ]
    return (sky[0][1] if sky else None), forecast


def wind_chill(temp_c: float, wind_ms: float | None) -> float | None:
    """기상청 체감온도(겨울철) 공식. 기온 10°C 이하, 풍속 1.3m/s 이상에서만 적용."""
    if wind_ms is None or temp_c > 10 or wind_ms < 1.3:
        return None
    v = (wind_ms * 3.6) ** 0.16
    return round(13.12 + 0.6215 * temp_c - 11.37 * v + 0.3965 * temp_c * v, 1)


def fetch_kma_weather() -> WeatherResponse:
    """기상청 초단기실황(getUltraSrtNcst, 서울 nx=55 ny=127)으로 현재 날씨 구성.

    - 실황 카테고리: T1H(기온), REH(습도), WSD(풍속), PTY(강수형태)
    - 강수가 없을 때(PTY=0)는 초단기예보의 SKY(맑음/구름많음/흐림)로 상태 표시
    - hourly: 현재 관측값 + 초단기예보 T1H (오늘 남은 시간). 과거 시간대는 main 에서 DB 로그로 채운다.
    """
    now = datetime.now(KST)
    observed, values = _fetch_ncst(now)
    if "T1H" not in values:
        raise KMAError("getUltraSrtNcst: T1H missing")

    sky, forecast = _fetch_fcst(now)
    pty = str(values.get("PTY", "0"))
    if pty != "0":
        condition, icon = KMA_PTY.get(pty, ("알 수 없음", "🌡️"))
    else:
        condition, icon = KMA_SKY.get(sky or "", ("강수 없음", "🌤️"))

    temperature = float(values["T1H"])
    wind = float(values["WSD"]) if "WSD" in values else None
    chill = wind_chill(temperature, wind)
    obs_point = HourlyPoint(time=observed.strftime("%H:00"), temperature=temperature)
    return WeatherResponse(
        city=CITY_NAME,
        source=KMA_SOURCE,
        observed_at=observed.strftime("%Y-%m-%d %H:%M"),
        temperature=temperature,
        feels_like=chill if chill is not None else temperature,
        humidity=float(values["REH"]) if "REH" in values else None,
        wind_speed=wind,
        condition=condition,
        condition_icon=icon,
        hourly=[obs_point] + [p for p in forecast if p.time > obs_point.time],
    )


def sample_weather() -> WeatherResponse:
    """네트워크가 차단된 샌드박스에서도 화면이 동작하도록 하는 샘플 데이터."""
    temps = [3.1, 2.6, 2.2, 1.9, 1.7, 1.6, 1.9, 2.8, 4.2, 5.6, 6.9, 7.8,
             8.4, 8.7, 8.5, 7.9, 6.8, 5.9, 5.1, 4.6, 4.1, 3.7, 3.4, 3.1]
    now = datetime.now(KST)
    return WeatherResponse(
        city=CITY_NAME,
        source="Sample (offline)",
        observed_at=now.strftime("%Y-%m-%d %H:%M"),
        temperature=temps[now.hour],
        feels_like=temps[now.hour] - 2.0,
        humidity=55,
        wind_speed=2.4,
        condition="구름 조금",
        condition_icon="⛅",
        hourly=[HourlyPoint(time=f"{h:02d}:00", temperature=t) for h, t in enumerate(temps)],
    )


def get_current_weather() -> WeatherResponse:
    """기상청(KMA) 실황 조회. 실패하면 샘플 데이터 (DB 에는 적재되지 않음)."""
    try:
        return fetch_kma_weather()
    except Exception as exc:  # noqa: BLE001 — 네트워크/인증 실패 시 화면만 유지
        print(f"[myAISky] KMA fetch failed: {exc}")
        return sample_weather()


def with_today_history(w: WeatherResponse, observed: datetime) -> WeatherResponse:
    """트렌드 그래프: 오늘 DB 에 적재된 기상청 실황 + (현재 관측 + 초단기예보)."""
    day_start = observed.replace(hour=0, minute=0, second=0, microsecond=0)
    past = {
        log.timestamp[11:13] + ":00": HourlyPoint(time=log.timestamp[11:13] + ":00", temperature=log.temperature)
        for log in database.list_logs_between(day_start, day_start + timedelta(days=1))
    }
    past.update({p.time: p for p in w.hourly})  # 최신 관측/예보가 우선
    w.hourly = sorted(past.values(), key=lambda p: p.time)
    return w


def fetch_and_store() -> WeatherResponse:
    """기상청(KMA) 실황을 가져와 weather_logs 에 자동 적재 (관측 시각 기준 중복 방지)."""
    w = get_current_weather()
    if w.source.startswith("Sample"):
        return w  # 가짜 데이터는 DB에 넣지 않는다
    observed = datetime.strptime(w.observed_at, "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    log, created = database.save_observation(w.temperature, w.condition, observed)
    w.log_id, w.log_saved = log.id, created
    if created:
        print(f"[myAISky] stored log #{log.id}: {w.temperature}°C {w.condition} @ {log.timestamp} ({w.source})")
    return with_today_history(w, observed)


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
    print(f"[myAISky] KMA service key: {'loaded' if KMA_SERVICE_KEY else 'NOT SET (sample data only)'}")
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
    w = fetch_and_store()
    temps = [p.temperature for p in w.hourly]
    trend = f" 오늘 최저 {min(temps):.1f}°C / 최고 {max(temps):.1f}°C." if temps else ""
    summary = (
        f"{w.city} 현재 {w.condition} {w.condition_icon}, 기온 {w.temperature:.1f}°C"
        + (f" (체감 {w.feels_like:.1f}°C)" if w.feels_like is not None else "")
        + (f", 습도 {w.humidity:.0f}%" if w.humidity is not None else "")
        + (f", 풍속 {w.wind_speed:.1f}m/s" if w.wind_speed is not None else "")
        + "." + trend
        + f" (출처: {w.source})"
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
    response: Response,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> List[WeatherLog]:
    """적재된 로그를 최신순으로 조회. 전체 건수는 X-Total-Count 헤더로 알려준다."""
    response.headers["X-Total-Count"] = str(database.count_logs())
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
