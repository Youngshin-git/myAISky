"""기상 데이터 수집: 기상청 → Open-Meteo → 샘플 순서로 폴백."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import List

import requests

from .config import (
    CITY_NAME,
    HTTP_TIMEOUT,
    KMA_NX,
    KMA_NY,
    KMA_SERVICE_KEY,
    KST,
    LATITUDE,
    LONGITUDE,
)
from .schemas import HourlyPoint, WeatherResponse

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


# 기상청 하늘상태(SKY) 코드 — 초단기예보에서 제공
KMA_SKY = {"1": ("맑음", "☀️"), "3": ("구름많음", "⛅"), "4": ("흐림", "☁️")}

KMA_BASE_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"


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


def _fetch_sky(now: datetime) -> str | None:
    """초단기예보에서 현재 시각에 가장 가까운 하늘상태(SKY) 코드. 실패해도 None 만 반환."""
    base = now - timedelta(hours=1) if now.minute < 45 else now
    try:
        items = _kma_request("getUltraSrtFcst", base, base.strftime("%H30"))
    except KMAError as exc:
        print(f"[myAISky] KMA SKY lookup skipped: {exc}")
        return None
    sky = sorted(
        (i["fcstDate"] + i["fcstTime"], i["fcstValue"]) for i in items if i["category"] == "SKY"
    )
    return sky[0][1] if sky else None


def wind_chill(temp_c: float, wind_ms: float | None) -> float | None:
    """기상청 체감온도(겨울철) 공식. 기온 10°C 이하, 풍속 1.3m/s 이상에서만 적용."""
    if wind_ms is None or temp_c > 10 or wind_ms < 1.3:
        return None
    v = (wind_ms * 3.6) ** 0.16
    return round(13.12 + 0.6215 * temp_c - 11.37 * v + 0.3965 * temp_c * v, 1)


def fetch_kma_weather() -> WeatherResponse:
    """기상청 초단기실황(getUltraSrtNcst) + 초단기예보 SKY 로 현재 날씨 구성.

    - 실황 카테고리: T1H(기온), REH(습도), WSD(풍속), PTY(강수형태)
    - 강수가 없을 때(PTY=0)는 초단기예보의 SKY(맑음/구름많음/흐림)로 상태 표시
    """
    now = datetime.now(KST)
    observed, values = _fetch_ncst(now)
    if "T1H" not in values:
        raise KMAError("getUltraSrtNcst: T1H missing")

    pty = str(values.get("PTY", "0"))
    if pty != "0":
        condition, icon = KMA_PTY.get(pty, ("알 수 없음", "🌡️"))
    else:
        condition, icon = KMA_SKY.get(_fetch_sky(now) or "", ("강수 없음", "🌤️"))

    temperature = float(values["T1H"])
    wind = float(values["WSD"]) if "WSD" in values else None
    chill = wind_chill(temperature, wind)
    return WeatherResponse(
        city=CITY_NAME,
        source="KMA (기상청 초단기실황)",
        observed_at=observed.strftime("%Y-%m-%d %H:%M"),
        temperature=temperature,
        feels_like=chill if chill is not None else temperature,
        humidity=float(values["REH"]) if "REH" in values else None,
        wind_speed=wind,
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
    """기상청 → Open-Meteo → 샘플 순서로 시도."""
    for fetcher in (fetch_kma_weather, fetch_open_meteo_weather):
        try:
            return fetcher()
        except Exception as exc:  # noqa: BLE001 — 다음 소스로 폴백
            print(f"[myAISky] {fetcher.__name__} failed: {exc}")
    return sample_weather()
