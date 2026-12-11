"""API 요청/응답 모델."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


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
    # SQLite 적재 결과 (샘플 데이터는 적재하지 않음)
    log_id: Optional[int] = None
    log_saved: bool = False  # True: 이번 요청에서 새로 저장 / False: 이미 저장된 관측 시각


class ReportResponse(BaseModel):
    generated_at: str
    summary: str
    weather: WeatherResponse


class WeatherLogCreate(BaseModel):
    """수동 적재용 입력. 값 범위를 검증해 잘못된 데이터가 들어가지 않게 한다."""

    temperature: float = Field(..., ge=-90, le=60, description="섭씨 기온")
    condition: str = Field(..., min_length=1, max_length=50, description="날씨 상태 (예: 맑음)")


class WeatherLog(BaseModel):
    id: int
    temperature: float
    condition: str
    timestamp: str  # ISO 8601 (KST)
