# myAISky ☁️

**AI Weather & Agent Monitoring Dashboard**

실시간 기상 데이터를 받아와 감성적이고 모던한 대시보드로 보여주는 FastAPI 미니 백엔드입니다.

## 주요 기능

- **대시보드 (`/`)**: `frontend/images/sky.jpg` 하늘 배경 위에 크림색 카드 UI
  - 상단 헤더: 타이틀, 부제, `24/7 Sandbox Active` 상태 배지
  - 통계 카드: 기온(체감), 습도, 풍속, 오늘 최저/최고
  - 좌측: 실시간 기상 데이터 분석 + 시간별 온도 트렌드 그래프
  - 우측: 다크 차콜 톤의 AI 에이전트 실시간 로그 패널
  - 하단: 데이터 동기화 / DB 저장 / 리포트 생성 수동 제어 패널
- **날씨 API (`/api/weather`)**: 현재 기상 데이터를 JSON으로 반환
- **리포트 API (`/api/report`)**: 현재 데이터 기반 요약 리포트 생성
- **기상 로그 DB (`/api/logs`)**: SQLite(`backend/weather_logs.db`)에 기온·날씨 상태를 적재하고 조회
- 페이지가 10분마다 데이터를 자동으로 동기화

## 데이터 소스

아래 순서로 시도하고, 실패하면 다음 소스를 씁니다.

1. **기상청 초단기실황 API**: 환경변수 `KMA_SERVICE_KEY`가 설정된 경우 (초안, 키 없이는 미검증)
2. **Open-Meteo**: API 키가 필요 없는 기본 소스
3. **샘플 데이터**: 외부 네트워크가 막힌 샌드박스에서도 화면이 동작하도록 하는 폴백

## 실행 방법

```bash
pip install -r requirements.txt
```

**Windows**: 프로젝트 루트의 `run.bat`을 더블클릭하거나 터미널에서 실행합니다. (`.venv`가 있으면 자동 활성화)

```bat
run.bat
```

**macOS / Linux / Codespaces** (프로젝트 루트에서):

```bash
# 로컬 실행 (코드 변경 시 자동 재시작)
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# 샌드박스 / 컨테이너 (외부 접속 허용)
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

브라우저에서 http://127.0.0.1:8000 을 열면 대시보드가 표시됩니다.
서버가 처음 시작될 때 `backend/weather_logs.db`가 자동으로 생성됩니다.

## 환경변수 (선택)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `KMA_SERVICE_KEY` | 없음 | 공공데이터포털 기상청 API 인증키 (Decoding 키) |
| `MYAISKY_CITY` | `Seoul` | 화면에 표시할 도시 이름 |
| `MYAISKY_LAT` / `MYAISKY_LON` | `37.5665` / `126.9780` | Open-Meteo 조회 좌표 |
| `MYAISKY_KMA_NX` / `MYAISKY_KMA_NY` | `60` / `127` | 기상청 격자 좌표 |
| `MYAISKY_DB_PATH` | `backend/weather_logs.db` | SQLite DB 파일 경로 |

```powershell
# PowerShell
$env:KMA_SERVICE_KEY="발급받은_인증키"
```
```bash
# bash
export KMA_SERVICE_KEY="발급받은_인증키"
```

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/` | 대시보드 HTML |
| GET | `/api/weather` | 현재 기상 데이터 (JSON) |
| POST | `/api/report` | 요약 리포트 생성 |
| POST | `/api/logs/collect` | 현재 날씨를 받아와 DB에 1건 적재 |
| POST | `/api/logs` | 직접 입력한 기상 데이터 적재 (`temperature`, `condition`, `timestamp`(선택)) |
| GET | `/api/logs?limit=50&offset=0` | 적재된 로그 최신순 조회 |
| GET | `/api/logs/{id}` | 로그 단건 조회 |
| GET | `/health` | 서버 상태 확인 |
| GET | `/docs` | Swagger API 문서 |

`/api/weather` 응답 예시:

```json
{
  "city": "Seoul",
  "source": "Open-Meteo",
  "observed_at": "2026-12-11 10:00",
  "temperature": 3.1,
  "feels_like": 1.0,
  "humidity": 94.0,
  "wind_speed": 0.64,
  "condition": "구름 조금",
  "condition_icon": "⛅",
  "hourly": [{ "time": "00:00", "temperature": 3.0 }]
}
```

### SQLite 테이블 `weather_logs`

| 컬럼 | 타입 | 설명 |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | 로그 번호 |
| `temperature` | REAL | 기온 (°C) |
| `condition` | TEXT | 날씨 상태 (예: 맑음) |
| `timestamp` | TEXT | 저장 시각 (ISO 8601, KST) |

```bash
curl -X POST http://127.0.0.1:8000/api/logs/collect
curl -X POST http://127.0.0.1:8000/api/logs -H "Content-Type: application/json" \
     -d '{"temperature": -3.5, "condition": "눈"}'
curl "http://127.0.0.1:8000/api/logs?limit=10"
```

모든 쿼리는 파라미터 바인딩을 사용하고, 입력값은 Pydantic으로 검증합니다 (기온 -100~100°C, 상태 1~50자).
DB 파일은 `.gitignore`에 포함되어 저장소에 올라가지 않습니다.

## 프로젝트 구조

```
myAISky/
├── run.bat                  # Windows 실행 스크립트 (uvicorn backend.main:app --reload)
├── requirements.txt         # fastapi, uvicorn, requests, pydantic, jinja2
├── backend/
│   ├── main.py              # FastAPI 앱 · 라우트 · 템플릿/정적 파일 연결
│   ├── weather.py           # 날씨 수집 (기상청 → Open-Meteo → 샘플)
│   ├── database.py          # SQLite 저장소 (weather_logs.db 자동 생성)
│   └── weather_logs.db      # 실행 시 생성 (git 제외)
└── frontend/
    ├── templates/index.html # 대시보드 HTML (Jinja2)
    ├── static/css/style.css
    ├── static/js/app.js
    └── images/sky.jpg       # 대시보드 배경 이미지
```
