"""
myAISky — AI Weather & Agent Monitoring Dashboard (1교시: 백엔드 + 기본 환경)

실행:
    pip install -r requirements.txt
    uvicorn app:app --reload --host 127.0.0.1 --port 8000      # 로컬
    uvicorn app:app --host 0.0.0.0 --port 8000                 # 샌드박스/컨테이너

날씨 데이터 소스 (우선순위):
    1) 기상청 단기예보 API (초단기실황) — 환경변수 KMA_SERVICE_KEY 가 있을 때
    2) Open-Meteo (API 키 불필요)       — 기본값
    3) 내장 샘플 데이터                  — 네트워크가 막힌 샌드박스용 폴백
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import requests
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# 기본 설정
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
IMAGES_DIR = BASE_DIR / "images"
KST = timezone(timedelta(hours=9))

CITY_NAME = os.getenv("MYAISKY_CITY", "Seoul")
LATITUDE = float(os.getenv("MYAISKY_LAT", "37.5665"))
LONGITUDE = float(os.getenv("MYAISKY_LON", "126.9780"))
# 기상청 격자 좌표 (서울 종로구 기준 nx=60, ny=127)
KMA_NX = int(os.getenv("MYAISKY_KMA_NX", "60"))
KMA_NY = int(os.getenv("MYAISKY_KMA_NY", "127"))
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY")  # 공공데이터포털 인증키 (Decoding 키)

HTTP_TIMEOUT = 5

app = FastAPI(title="myAISky", description="AI Weather & Agent Monitoring Dashboard", version="0.1.0")

# /images/sky.jpg 로 배경 이미지를 서빙 (실행 위치와 무관하게 절대경로 사용)
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


# ---------------------------------------------------------------------------
# 데이터 모델
# ---------------------------------------------------------------------------
class HourlyPoint(BaseModel):
    time: str
    temperature: float


class WeatherResponse(BaseModel):
    city: str
    source: str
    observed_at: str
    temperature: float
    feels_like: Optional[float] = None
    humidity: Optional[float] = None
    wind_speed: Optional[float] = None  # m/s
    condition: str
    condition_icon: str
    hourly: List[HourlyPoint] = []


class ReportResponse(BaseModel):
    generated_at: str
    summary: str
    weather: WeatherResponse


# ---------------------------------------------------------------------------
# 날씨 상태 매핑
# ---------------------------------------------------------------------------
# WMO weather code (Open-Meteo)
WMO_CODES = {
    0: ("맑음", "☀️"), 1: ("대체로 맑음", "🌤️"), 2: ("구름 조금", "⛅"), 3: ("흐림", "☁️"),
    45: ("안개", "🌫️"), 48: ("서리 안개", "🌫️"),
    51: ("약한 이슬비", "🌦️"), 53: ("이슬비", "🌦️"), 55: ("강한 이슬비", "🌧️"),
    61: ("약한 비", "🌦️"), 63: ("비", "🌧️"), 65: ("강한 비", "🌧️"),
    66: ("어는 비", "🌧️"), 67: ("강한 어는 비", "🌧️"),
    71: ("약한 눈", "🌨️"), 73: ("눈", "🌨️"), 75: ("폭설", "❄️"), 77: ("싸락눈", "🌨️"),
    80: ("소나기", "🌦️"), 81: ("소나기", "🌧️"), 82: ("강한 소나기", "⛈️"),
    85: ("눈 소나기", "🌨️"), 86: ("강한 눈 소나기", "❄️"),
    95: ("뇌우", "⛈️"), 96: ("우박 동반 뇌우", "⛈️"), 99: ("강한 우박 뇌우", "⛈️"),
}

# 기상청 강수형태(PTY) 코드
KMA_PTY = {
    "0": ("강수 없음", "🌤️"), "1": ("비", "🌧️"), "2": ("비/눈", "🌨️"), "3": ("눈", "❄️"),
    "5": ("빗방울", "🌦️"), "6": ("빗방울/눈날림", "🌨️"), "7": ("눈날림", "🌨️"),
}


# ---------------------------------------------------------------------------
# 날씨 수집 함수
# ---------------------------------------------------------------------------
def fetch_kma_weather() -> WeatherResponse:
    """기상청 초단기실황(getUltraSrtNcst) 조회 — 초안.

    - 매시 정각 자료가 약 40분 이후 제공되므로, 40분 이전이면 한 시간 전 자료를 요청.
    - 카테고리: T1H(기온), REH(습도), WSD(풍속), PTY(강수형태)
    """
    if not KMA_SERVICE_KEY:
        raise RuntimeError("KMA_SERVICE_KEY not set")

    now = datetime.now(KST)
    base = now - timedelta(hours=1) if now.minute < 40 else now
    params = {
        "serviceKey": KMA_SERVICE_KEY,
        "pageNo": 1,
        "numOfRows": 100,
        "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"),
        "base_time": base.strftime("%H00"),
        "nx": KMA_NX,
        "ny": KMA_NY,
    }
    url = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
    res = requests.get(url, params=params, timeout=HTTP_TIMEOUT)
    res.raise_for_status()
    body = res.json()["response"]
    if body["header"]["resultCode"] != "00":
        raise RuntimeError(f"KMA error: {body['header']['resultMsg']}")

    values = {item["category"]: item["obsrValue"] for item in body["body"]["items"]["item"]}
    condition, icon = KMA_PTY.get(str(values.get("PTY", "0")), ("알 수 없음", "🌡️"))

    return WeatherResponse(
        city=CITY_NAME,
        source="KMA (기상청 초단기실황)",
        observed_at=base.strftime("%Y-%m-%d %H:00"),
        temperature=float(values["T1H"]),
        humidity=float(values["REH"]) if "REH" in values else None,
        wind_speed=float(values["WSD"]) if "WSD" in values else None,
        condition=condition,
        condition_icon=icon,
        hourly=_fetch_open_meteo_hourly_safe(),  # 트렌드 그래프용 시간별 데이터는 Open-Meteo로 보강
    )


def fetch_open_meteo_weather() -> WeatherResponse:
    """Open-Meteo 공개 API (키 불필요)로 현재 날씨 + 오늘 시간별 기온 조회."""
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "hourly": "temperature_2m",
        "wind_speed_unit": "ms",
        "forecast_days": 1,
        "timezone": "Asia/Seoul",
    }
    res = requests.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=HTTP_TIMEOUT)
    res.raise_for_status()
    data = res.json()
    cur = data["current"]
    condition, icon = WMO_CODES.get(int(cur["weather_code"]), ("알 수 없음", "🌡️"))

    return WeatherResponse(
        city=CITY_NAME,
        source="Open-Meteo",
        observed_at=cur["time"].replace("T", " "),
        temperature=cur["temperature_2m"],
        feels_like=cur.get("apparent_temperature"),
        humidity=cur.get("relative_humidity_2m"),
        wind_speed=cur.get("wind_speed_10m"),
        condition=condition,
        condition_icon=icon,
        hourly=_parse_hourly(data),
    )


def _parse_hourly(data: dict) -> List[HourlyPoint]:
    hourly = data.get("hourly", {})
    return [
        HourlyPoint(time=t[-5:], temperature=v)
        for t, v in zip(hourly.get("time", []), hourly.get("temperature_2m", []))
        if v is not None
    ]


def _fetch_open_meteo_hourly_safe() -> List[HourlyPoint]:
    try:
        return fetch_open_meteo_weather().hourly
    except Exception:
        return []


def sample_weather() -> WeatherResponse:
    """네트워크가 차단된 샌드박스에서도 화면이 동작하도록 하는 샘플 데이터."""
    temps = [3.1, 2.6, 2.2, 1.9, 1.7, 1.6, 1.9, 2.8, 4.2, 5.6, 6.9, 7.8,
             8.4, 8.7, 8.5, 7.9, 6.8, 5.9, 5.1, 4.6, 4.1, 3.7, 3.4, 3.1]
    return WeatherResponse(
        city=CITY_NAME,
        source="Sample (offline)",
        observed_at=datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        temperature=temps[datetime.now(KST).hour],
        feels_like=temps[datetime.now(KST).hour] - 2.0,
        humidity=55,
        wind_speed=2.4,
        condition="구름 조금",
        condition_icon="⛅",
        hourly=[HourlyPoint(time=f"{h:02d}:00", temperature=t) for h, t in enumerate(temps)],
    )


def get_current_weather() -> WeatherResponse:
    """기상청 → Open-Meteo → 샘플 순서로 시도."""
    for fetcher in (fetch_kma_weather, fetch_open_meteo_weather):
        try:
            return fetcher()
        except Exception as exc:  # noqa: BLE001 — 다음 소스로 폴백
            print(f"[myAISky] {fetcher.__name__} failed: {exc}")
    return sample_weather()


# ---------------------------------------------------------------------------
# API 엔드포인트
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


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "time": datetime.now(KST).isoformat()}


# ---------------------------------------------------------------------------
# 대시보드 HTML
# ---------------------------------------------------------------------------
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>myAISky — AI Weather & Agent Monitoring Dashboard</title>
<style>
  :root {
    --cream: #F8F5EE;
    --cream-2: #EFEADF;
    --ink: #2B2A27;
    --muted: #7A746A;
    --accent: #C9824A;
    --accent-2: #5B8BA8;
    --charcoal: #24262A;
    --charcoal-2: #2E3136;
    --ok: #4FAF7A;
    --radius: 20px;
    --shadow: 0 10px 40px rgba(30, 25, 15, 0.18), 0 2px 8px rgba(30, 25, 15, 0.08);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "Pretendard", "Apple SD Gothic Neo", "Noto Sans KR", "Segoe UI", system-ui, sans-serif;
    color: var(--ink);
    min-height: 100vh;
    background-image: url('/images/sky.jpg');
    background-size: cover;
    background-position: center;
    background-attachment: fixed;
    background-color: #9db8cc;
    padding: 40px 20px;
  }
  .container {
    max-width: 1200px;
    margin: 0 auto;
    background: rgba(248, 245, 238, 0.92);
    backdrop-filter: blur(6px);
    border-radius: 28px;
    box-shadow: var(--shadow);
    padding: 32px 36px 36px;
  }

  /* Header */
  header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 28px; }
  .brand h1 { font-size: 2.2rem; font-weight: 800; letter-spacing: -0.03em; }
  .brand h1 span { color: var(--accent-2); }
  .brand p { color: var(--muted); font-size: 0.95rem; margin-top: 4px; letter-spacing: 0.02em; }
  .badge {
    display: inline-flex; align-items: center; gap: 8px; white-space: nowrap;
    background: #fff; border: 1px solid var(--cream-2);
    padding: 8px 14px; border-radius: 999px; font-size: 0.85rem; font-weight: 600;
    box-shadow: 0 2px 8px rgba(0,0,0,0.05);
  }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--ok); box-shadow: 0 0 0 0 rgba(79,175,122,0.6); animation: pulse 2s infinite; }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(79,175,122,0.55); } 70% { box-shadow: 0 0 0 9px rgba(79,175,122,0); } 100% { box-shadow: 0 0 0 0 rgba(79,175,122,0); } }

  /* Cards */
  .card { background: #fff; border-radius: var(--radius); padding: 22px; box-shadow: 0 4px 18px rgba(30,25,15,0.06); border: 1px solid rgba(0,0,0,0.03); }
  .card h2 { font-size: 1rem; font-weight: 700; margin-bottom: 14px; display: flex; align-items: center; justify-content: space-between; }
  .card h2 small { font-weight: 500; color: var(--muted); font-size: 0.78rem; }

  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 20px; }
  .stat .label { color: var(--muted); font-size: 0.8rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; }
  .stat .value { font-size: 1.9rem; font-weight: 800; margin-top: 8px; letter-spacing: -0.02em; }
  .stat .sub { color: var(--muted); font-size: 0.82rem; margin-top: 4px; }

  .main { display: grid; grid-template-columns: 1.55fr 1fr; gap: 20px; margin-bottom: 20px; }
  .left { display: flex; flex-direction: column; gap: 20px; }

  .now { display: flex; align-items: center; gap: 22px; }
  .now .icon { font-size: 3.6rem; line-height: 1; }
  .now .temp { font-size: 3.2rem; font-weight: 800; letter-spacing: -0.04em; }
  .now .cond { font-size: 1.05rem; font-weight: 600; }
  .now .meta { color: var(--muted); font-size: 0.85rem; margin-top: 4px; }
  .analysis { margin-top: 16px; padding: 14px 16px; background: var(--cream); border-radius: 14px; font-size: 0.9rem; line-height: 1.6; color: #4a463f; }

  #trend { width: 100%; height: 200px; display: block; }
  #trend .axis { fill: var(--muted); font-size: 10px; }

  /* Log panel */
  .log-panel { background: var(--charcoal); color: #D9D6CE; border-radius: var(--radius); padding: 22px; display: flex; flex-direction: column; box-shadow: 0 8px 26px rgba(0,0,0,0.25); min-height: 100%; }
  .log-panel h2 { color: #fff; font-size: 1rem; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center; }
  .log-panel h2 small { color: #8c8a85; font-weight: 500; font-size: 0.75rem; }
  #logs { flex: 1; background: var(--charcoal-2); border-radius: 12px; padding: 14px; overflow-y: auto; max-height: 470px;
          font-family: "JetBrains Mono", "Consolas", "SFMono-Regular", monospace; font-size: 0.78rem; line-height: 1.7; }
  .log-line .t { color: #7d7b76; margin-right: 8px; }
  .log-line .lv-info { color: #7FB6D5; }
  .log-line .lv-ok { color: #7ED3A1; }
  .log-line .lv-warn { color: #E8B86A; }
  .log-line .lv-agent { color: #D39BE0; }

  /* Control panel */
  .controls { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; }
  .controls .desc { color: var(--muted); font-size: 0.88rem; }
  .btns { display: flex; gap: 12px; flex-wrap: wrap; }
  button {
    font: inherit; font-weight: 700; font-size: 0.9rem; cursor: pointer; border: none;
    padding: 12px 20px; border-radius: 12px; transition: transform .12s ease, box-shadow .12s ease, opacity .12s;
  }
  button:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(0,0,0,0.12); }
  button:disabled { opacity: .55; cursor: progress; transform: none; }
  .btn-primary { background: var(--accent-2); color: #fff; }
  .btn-secondary { background: var(--cream); color: var(--ink); border: 1px solid var(--cream-2); }
  #report-out { margin-top: 14px; font-size: 0.9rem; line-height: 1.6; display: none; padding: 14px 16px; background: var(--cream); border-radius: 14px; }

  footer { text-align: center; color: var(--muted); font-size: 0.78rem; margin-top: 22px; }

  @media (max-width: 900px) {
    .stats { grid-template-columns: repeat(2, 1fr); }
    .main { grid-template-columns: 1fr; }
    header { flex-direction: column; }
  }
</style>
</head>
<body>
<div class="container">
  <header>
    <div class="brand">
      <h1>my<span>AI</span>Sky</h1>
      <p>AI Weather &amp; Agent Monitoring Dashboard</p>
    </div>
    <div class="badge"><span class="dot"></span> 24/7 Sandbox Active</div>
  </header>

  <!-- 상단 통계 카드 -->
  <section class="stats">
    <div class="card stat"><div class="label">Temperature</div><div class="value" id="s-temp">--</div><div class="sub" id="s-feels">체감 --</div></div>
    <div class="card stat"><div class="label">Humidity</div><div class="value" id="s-hum">--</div><div class="sub">상대 습도</div></div>
    <div class="card stat"><div class="label">Wind</div><div class="value" id="s-wind">--</div><div class="sub">풍속 (m/s)</div></div>
    <div class="card stat"><div class="label">Today Range</div><div class="value" id="s-range">--</div><div class="sub">최저 / 최고</div></div>
  </section>

  <!-- 메인 2분할 -->
  <section class="main">
    <div class="left">
      <div class="card">
        <h2>실시간 기상 데이터 분석 <small id="src">source: --</small></h2>
        <div class="now">
          <div class="icon" id="w-icon">🌡️</div>
          <div>
            <div class="temp" id="w-temp">--°</div>
          </div>
          <div>
            <div class="cond" id="w-cond">불러오는 중…</div>
            <div class="meta" id="w-meta">--</div>
          </div>
        </div>
        <div class="analysis" id="w-analysis">데이터를 동기화하는 중입니다.</div>
      </div>
      <div class="card">
        <h2>온도 트렌드 <small>오늘 시간별 (°C)</small></h2>
        <svg id="trend" viewBox="0 0 640 200" preserveAspectRatio="none"></svg>
      </div>
    </div>

    <aside class="log-panel">
      <h2>🤖 AI 에이전트 실시간 로그 <small id="log-count">0 events</small></h2>
      <div id="logs"></div>
    </aside>
  </section>

  <!-- 하단 수동 제어 패널 -->
  <section class="card">
    <h2>Manual Control Panel <small id="last-sync">last sync: --</small></h2>
    <div class="controls">
      <div class="desc">기상 데이터를 즉시 동기화하거나, 현재 상태 기반 요약 리포트를 생성합니다.</div>
      <div class="btns">
        <button class="btn-primary" id="btn-sync">⟳ 데이터 동기화</button>
        <button class="btn-secondary" id="btn-report">📝 리포트 생성</button>
      </div>
    </div>
    <div id="report-out"></div>
  </section>

  <footer>myAISky · FastAPI mini backend · <a href="/docs" style="color:inherit">API Docs</a></footer>
</div>

<script>
  const $ = (id) => document.getElementById(id);
  let logCount = 0;

  function log(level, msg) {
    const now = new Date().toLocaleTimeString('ko-KR', { hour12: false });
    const line = document.createElement('div');
    line.className = 'log-line';
    line.innerHTML = `<span class="t">${now}</span><span class="lv-${level}">[${level.toUpperCase()}]</span> `;
    line.appendChild(document.createTextNode(msg));
    const box = $('logs');
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
    $('log-count').textContent = `${++logCount} events`;
  }

  function fmt(v, unit = '', digits = 1) {
    return (v === null || v === undefined) ? '--' : `${Number(v).toFixed(digits)}${unit}`;
  }

  function drawTrend(points) {
    const svg = $('trend');
    svg.innerHTML = '';
    if (!points.length) return;
    const W = 640, H = 200, pad = { l: 30, r: 10, t: 16, b: 24 };
    const temps = points.map(p => p.temperature);
    const min = Math.floor(Math.min(...temps) - 1), max = Math.ceil(Math.max(...temps) + 1);
    const x = (i) => pad.l + (i / Math.max(points.length - 1, 1)) * (W - pad.l - pad.r);
    const y = (t) => pad.t + (1 - (t - min) / (max - min || 1)) * (H - pad.t - pad.b);
    const ns = 'http://www.w3.org/2000/svg';
    const el = (tag, attrs) => { const e = document.createElementNS(ns, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); svg.appendChild(e); return e; };

    // grid + y labels
    [min, (min + max) / 2, max].forEach(t => {
      el('line', { x1: pad.l, x2: W - pad.r, y1: y(t), y2: y(t), stroke: '#EFEADF', 'stroke-width': 1 });
      el('text', { x: 2, y: y(t) + 3, class: 'axis' }).textContent = t.toFixed(0) + '°';
    });
    // x labels
    points.forEach((p, i) => { if (i % 3 === 0) el('text', { x: x(i) - 12, y: H - 6, class: 'axis' }).textContent = p.time; });

    const line = points.map((p, i) => `${x(i)},${y(p.temperature)}`).join(' ');
    const defs = el('defs', {});
    defs.innerHTML = '<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#5B8BA8" stop-opacity="0.35"/><stop offset="100%" stop-color="#5B8BA8" stop-opacity="0"/></linearGradient>';
    el('polygon', { points: `${x(0)},${H - pad.b} ${line} ${x(points.length - 1)},${H - pad.b}`, fill: 'url(#g)' });
    el('polyline', { points: line, fill: 'none', stroke: '#5B8BA8', 'stroke-width': 2.5, 'stroke-linejoin': 'round' });

    // 현재 시각 마커
    const hour = new Date().getHours();
    const idx = points.findIndex(p => parseInt(p.time) === hour);
    if (idx >= 0) {
      el('circle', { cx: x(idx), cy: y(points[idx].temperature), r: 5, fill: '#C9824A', stroke: '#fff', 'stroke-width': 2 });
    }
  }

  function analyze(w) {
    const temps = w.hourly.map(p => p.temperature);
    const parts = [`${w.city}의 현재 상태는 <b>${w.condition}</b>이며 기온은 <b>${fmt(w.temperature, '°C')}</b>입니다.`];
    if (temps.length) {
      const min = Math.min(...temps), max = Math.max(...temps);
      parts.push(`오늘 일교차는 <b>${(max - min).toFixed(1)}°C</b> (최저 ${min.toFixed(1)}° / 최고 ${max.toFixed(1)}°)로 예상됩니다.`);
      if (max - min >= 10) parts.push('일교차가 크니 겉옷을 챙기세요.');
    }
    if (w.temperature <= 0) parts.push('영하권 기온입니다. 빙판길에 유의하세요.');
    else if (w.temperature >= 30) parts.push('고온 상태입니다. 수분 섭취에 유의하세요.');
    if (w.humidity !== null && w.humidity >= 80) parts.push('습도가 높습니다.');
    return parts.join(' ');
  }

  async function syncWeather() {
    const btn = $('btn-sync');
    btn.disabled = true;
    log('agent', 'WeatherAgent: 기상 데이터 동기화 요청');
    try {
      const res = await fetch('/api/weather');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const w = await res.json();

      $('s-temp').textContent = fmt(w.temperature, '°');
      $('s-feels').textContent = `체감 ${fmt(w.feels_like, '°')}`;
      $('s-hum').textContent = fmt(w.humidity, '%', 0);
      $('s-wind').textContent = fmt(w.wind_speed, '', 1);
      const temps = w.hourly.map(p => p.temperature);
      $('s-range').textContent = temps.length ? `${Math.min(...temps).toFixed(0)}° / ${Math.max(...temps).toFixed(0)}°` : '--';

      $('w-icon').textContent = w.condition_icon;
      $('w-temp').textContent = fmt(w.temperature, '°');
      $('w-cond').textContent = w.condition;
      $('w-meta').textContent = `${w.city} · 관측 ${w.observed_at}`;
      $('src').textContent = `source: ${w.source}`;
      $('w-analysis').innerHTML = analyze(w);
      $('last-sync').textContent = `last sync: ${new Date().toLocaleTimeString('ko-KR', { hour12: false })}`;
      drawTrend(w.hourly);

      log('ok', `동기화 완료 — ${w.source} · ${w.temperature}°C ${w.condition}`);
      if (w.source.startsWith('Sample')) log('warn', '외부 API 접근 불가: 샘플 데이터로 표시 중');
      log('info', `AnalysisAgent: 시간별 ${w.hourly.length}개 포인트 트렌드 분석 완료`);
    } catch (e) {
      log('warn', `동기화 실패: ${e.message}`);
    } finally {
      btn.disabled = false;
    }
  }

  async function generateReport() {
    const btn = $('btn-report');
    btn.disabled = true;
    log('agent', 'ReportAgent: 리포트 생성 시작');
    try {
      const res = await fetch('/api/report', { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const r = await res.json();
      const out = $('report-out');
      out.style.display = 'block';
      out.innerHTML = `<b>📄 Report · ${r.generated_at}</b><br>`;
      out.appendChild(document.createTextNode(r.summary));
      log('ok', 'ReportAgent: 리포트 생성 완료');
    } catch (e) {
      log('warn', `리포트 생성 실패: ${e.message}`);
    } finally {
      btn.disabled = false;
    }
  }

  $('btn-sync').addEventListener('click', syncWeather);
  $('btn-report').addEventListener('click', generateReport);

  log('info', 'myAISky 대시보드 부팅 — Sandbox 24/7 모드');
  log('info', 'Agent 레지스트리: WeatherAgent, AnalysisAgent, ReportAgent');
  syncWeather();
  setInterval(syncWeather, 10 * 60 * 1000); // 10분마다 자동 동기화
  setInterval(() => log('info', 'Heartbeat: 모든 에이전트 정상'), 60 * 1000);
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    """배경 이미지(images/sky.jpg)가 적용된 대시보드 HTML 반환."""
    return HTMLResponse(DASHBOARD_HTML)


# ---------------------------------------------------------------------------
# 실행 안내
# ---------------------------------------------------------------------------
RUN_GUIDE = """
==================================================================
 myAISky — 서버 실행 안내
------------------------------------------------------------------
 1) 의존성 설치
      pip install -r requirements.txt

 2) 로컬 실행 (코드 변경 시 자동 재시작)
      uvicorn app:app --reload --host 127.0.0.1 --port 8000
      → http://127.0.0.1:8000

 3) 샌드박스 / 컨테이너 / 원격 환경 (외부 접속 허용)
      uvicorn app:app --host 0.0.0.0 --port 8000

 4) (선택) 기상청 API 사용
      PowerShell : $env:KMA_SERVICE_KEY="발급받은_인증키"
      bash       : export KMA_SERVICE_KEY="발급받은_인증키"

 엔드포인트:  /  (대시보드)   /api/weather   /api/report   /docs
==================================================================
"""

if __name__ == "__main__":
    import uvicorn

    print(RUN_GUIDE)
    uvicorn.run("app:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), reload=False)
