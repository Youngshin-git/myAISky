"""SQLite 적재 허브: weather_logs 테이블 생성/적재/조회.

- DB 파일은 서버 시작 시 자동 생성된다 (기본 backend/weather_logs.db).
- 모든 쿼리는 파라미터 바인딩(?)을 사용해 SQL 인젝션을 막는다.
- 요청마다 새 연결을 열고 닫아 스레드 간 연결 공유 문제를 피한다.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator, List, Optional

from .config import DB_PATH, KST
from .schemas import WeatherLog

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    temperature REAL    NOT NULL,
    condition   TEXT    NOT NULL,
    timestamp   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_weather_logs_timestamp ON weather_logs (timestamp);
"""


@contextmanager
def get_connection(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA)


def save_observation(
    temperature: float, condition: str, observed_at: datetime, db_path: Path = DB_PATH
) -> tuple[WeatherLog, bool]:
    """관측 데이터 자동 적재. 같은 관측 시각(timestamp)이 이미 있으면 새로 넣지 않는다.

    Returns: (로그, 새로 저장했는지 여부)
    """
    timestamp = observed_at.isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs WHERE timestamp = ?",
            (timestamp,),
        ).fetchone()
    if row:
        return WeatherLog(**dict(row)), False
    return insert_log(temperature, condition, db_path=db_path, timestamp=timestamp), True


def insert_log(
    temperature: float, condition: str, db_path: Path = DB_PATH, timestamp: Optional[str] = None
) -> WeatherLog:
    timestamp = timestamp or datetime.now(KST).isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO weather_logs (temperature, condition, timestamp) VALUES (?, ?, ?)",
            (float(temperature), condition, timestamp),
        )
        log_id = cur.lastrowid
    return WeatherLog(id=log_id, temperature=temperature, condition=condition, timestamp=timestamp)


def list_logs(limit: int = 50, offset: int = 0, db_path: Path = DB_PATH) -> List[WeatherLog]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [WeatherLog(**dict(r)) for r in rows]


def count_logs(db_path: Path = DB_PATH) -> int:
    with get_connection(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM weather_logs").fetchone()[0]


def list_logs_between(start: datetime, end: datetime, db_path: Path = DB_PATH) -> List[WeatherLog]:
    """[start, end) 구간의 로그를 시간순으로 조회 (트렌드 그래프용)."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs "
            "WHERE timestamp >= ? AND timestamp < ? ORDER BY timestamp ASC",
            (start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")),
        ).fetchall()
    return [WeatherLog(**dict(r)) for r in rows]


def get_log(log_id: int, db_path: Path = DB_PATH) -> Optional[WeatherLog]:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs WHERE id = ?",
            (log_id,),
        ).fetchone()
    return WeatherLog(**dict(row)) if row else None
