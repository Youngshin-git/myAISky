# myAISky ☁️

**AI Weather & Agent Monitoring Dashboard**

실시간 기상 데이터를 받아와 감성적이고 모던한 대시보드로 보여주는 FastAPI 미니 백엔드입니다.

## 주요 기능

- **대시보드 (`/`)**: `images/sky.jpg` 하늘 배경 위에 크림색 카드 UI
  - 상단 헤더: 타이틀, 부제, `24/7 Sandbox Active` 상태 배지
  - 통계 카드: 기온(체감), 습도, 풍속, 오늘 최저/최고
  - 좌측: 실시간 기상 데이터 분석 + 시간별 온도 트렌드 그래프
  - 우측: 다크 차콜 톤의 AI 에이전트 실시간 로그 패널
  - 하단: 데이터 동기화 / 리포트 생성 수동 제어 패널
- **날씨 API (`/api/weather`)**: 현재 기상 데이터를 JSON으로 반환
- **리포트 API (`/api/report`)**: 현재 데이터 기반 요약 리포트 생성
- **SQLite 적재 허브 (`/api/logs`)**: `id, temperature, condition, timestamp` 로그 적재/조회
  - `/api/weather` 호출 시와 서버 백그라운드(기본 10분 주기)에서 자동 적재, 같은 관측 시각은 한 번만 저장
  - 샘플(오프라인) 데이터는 적재하지 않음
- 페이지가 10분마다 데이터를 자동으로 동기화

## 데이터 소스

**Korea Meteorological Administration (KMA)** — 기상청 단기예보 API (서울 격자 `nx=55, ny=127`)

- **초단기실황** (`getUltraSrtNcst`): 기온·습도·풍속·강수형태. 이 값이 SQLite에 적재됩니다
- **초단기예보** (`getUltraSrtFcst`): 강수가 없을 때 하늘상태(맑음/구름많음/흐림), 그리고 향후 6시간 기온
- **온도 트렌드 그래프**: 오늘 DB에 적재된 실황 기록 + 현재 관측 + 초단기예보
- 인증키(`KMA_SERVICE_KEY`)가 없거나 API 호출이 실패하면 **샘플 데이터**로 화면만 유지합니다 (DB에는 적재하지 않음)

## 실행 방법

```bash
pip install -r requirements.txt

# Windows: 프로젝트 루트에서 더블클릭 또는
run.bat

# 직접 실행 (코드 변경 시 자동 재시작)
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# 샌드박스 / 컨테이너 (외부 접속 허용)
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

브라우저에서 http://127.0.0.1:8000 을 열면 대시보드가 표시됩니다.
서버가 시작되면 `backend/weather_logs.db` SQLite 파일이 자동 생성됩니다.

## 환경변수 (선택)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `KMA_SERVICE_KEY` | 없음 | 공공데이터포털 기상청 API 인증키 |
| `MYAISKY_COLLECT_INTERVAL` | `600` | 서버 자동 수집·DB 적재 주기(초), 0이면 끔 |
| `MYAISKY_CITY` | `Seoul` | 화면에 표시할 도시 이름 |
| `MYAISKY_KMA_NX` / `MYAISKY_KMA_NY` | `55` / `127` | 기상청 격자 좌표 (서울) |
| `MYAISKY_DB_PATH` | `backend/weather_logs.db` | SQLite DB 파일 경로 |

인증키는 프로젝트 루트의 `.env` 파일에 넣으면 서버가 자동으로 읽습니다 (`.env`는 git에서 제외됨).

```bash
copy .env.example .env   # 그 다음 KMA_SERVICE_KEY= 뒤에 키 입력
```

또는 환경변수로 직접 설정:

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
| GET | `/api/weather` | 현재 기상 데이터 (JSON) + DB 자동 적재 (`log_id`, `log_saved`) |
| POST | `/api/report` | 요약 리포트 생성 |
| POST | `/api/logs/collect` | 현재 기상 데이터를 받아와 DB에 적재 |
| POST | `/api/logs` | `{temperature, condition}` 직접 적재 |
| GET | `/api/logs?limit=50&offset=0` | 적재 로그 최신순 조회 |
| GET | `/api/logs/{id}` | 단건 조회 |
| GET | `/health` | 서버 상태 확인 |
| GET | `/docs` | Swagger API 문서 |

`/api/weather` 응답 예시:

```json
{
  "city": "Seoul",
  "source": "Korea Meteorological Administration (KMA)",
  "observed_at": "2026-12-11 10:00",
  "temperature": 3.1,
  "feels_like": 1.0,
  "humidity": 94.0,
  "wind_speed": 0.6,
  "condition": "구름많음",
  "condition_icon": "⛅",
  "hourly": [{ "time": "09:00", "temperature": 2.4 }, { "time": "10:00", "temperature": 3.1 }],
  "log_id": 12,
  "log_saved": true
}
```

## 프로젝트 구조

```
myAISky/
├── run.bat               # 서버 실행 (uvicorn backend.main:app --reload)
├── requirements.txt
├── backend/
│   ├── main.py           # FastAPI 앱 + 라우트
│   ├── config.py         # 경로 / 환경변수
│   ├── schemas.py        # Pydantic 모델
│   ├── weather.py        # 기상청(KMA) 수집 / 샘플 폴백
│   ├── database.py       # SQLite (weather_logs) 생성·적재·조회
│   └── weather_logs.db   # 실행 시 자동 생성 (git 제외)
└── frontend/
    ├── index.html        # 대시보드
    └── static/
        ├── css/style.css
        ├── js/app.js
        └── images/sky.jpg
```
