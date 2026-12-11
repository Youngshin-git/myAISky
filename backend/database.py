"""SQLite 기상 로그 저장소.

- DB 파일: backend/weather_logs.db (서버 시작 시 자동 생성, git에는 올리지 않음)
- 테이블: weather_logs(id, temperature, condition, timestamp)
- 모든 쿼리는 파라미터 바인딩(?)을 사용해 SQL 인젝션을 막고,
  요청마다 새 연결을 열고 닫아 스레드 간 연결 공유 문제를 피한다.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional

from pydantic import BaseModel

DB_PATH = Path(os.getenv("MYAISKY_DB_PATH", Path(__file__).resolve().parent / "weather_logs.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    temperature REAL    NOT NULL,
    condition   TEXT    NOT NULL,
    timestamp   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_weather_logs_timestamp ON weather_logs (timestamp);
"""


class WeatherLog(BaseModel):
    id: int
    temperature: float
    condition: str
    timestamp: str


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """연결을 열고, 블록이 정상 종료되면 commit / 예외 시 rollback 후 닫는다."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:  # 트랜잭션: 성공 시 commit, 예외 시 rollback
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    """DB 파일과 테이블이 없으면 생성한다 (여러 번 호출해도 안전)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.executescript(SCHEMA)


def insert_log(temperature: float, condition: str, timestamp: str) -> WeatherLog:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO weather_logs (temperature, condition, timestamp) VALUES (?, ?, ?)",
            (temperature, condition, timestamp),
        )
        new_id = cur.lastrowid
    return WeatherLog(id=new_id, temperature=temperature, condition=condition, timestamp=timestamp)


def list_logs(limit: int = 50, offset: int = 0) -> List[WeatherLog]:
    """최신순으로 로그를 조회한다."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [WeatherLog(**dict(r)) for r in rows]


def get_log(log_id: int) -> Optional[WeatherLog]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs WHERE id = ?",
            (log_id,),
        ).fetchone()
    return WeatherLog(**dict(row)) if row else None


def count_logs() -> int:
    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM weather_logs").fetchone()[0]
