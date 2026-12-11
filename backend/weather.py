"""날씨 데이터 수집 모듈.

데이터 소스 (우선순위):
    1) 기상청 단기예보 API (초단기실황) — 환경변수 KMA_SERVICE_KEY 가 있을 때
    2) Open-Meteo (API 키 불필요)       — 기본값
    3) 내장 샘플 데이터                  — 네트워크가 막힌 샌드박스용 폴백
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import requests
from pydantic import BaseModel

KST = timezone(timedelta(hours=9))

CITY_NAME = os.getenv("MYAISKY_CITY", "Seoul")
LATITUDE = float(os.getenv("MYAISKY_LAT", "37.5665"))
LONGITUDE = float(os.getenv("MYAISKY_LON", "126.9780"))
# 기상청 격자 좌표 (서울 종로구 기준 nx=60, ny=127)
KMA_NX = int(os.getenv("MYAISKY_KMA_NX", "60"))
KMA_NY = int(os.getenv("MYAISKY_KMA_NY", "127"))
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY")  # 공공데이터포털 인증키 (Decoding 키)

HTTP_TIMEOUT = 5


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
