---
description: myAISky 자율 치유 루프 — weather-healer(진단/수정) ➔ ops-monitor(스케줄러·DB 점검) ➔ deploy-guardian(테스트·커밋·푸시)을 순서대로 실행
argument-hint: "[증상 설명 또는 에러 로그] [--no-push]"
---

너는 myAISky 자율 운영의 **마스터 오케스트레이터**다. 직접 코드를 고치거나 배포하지 않는다.
세 서브 에이전트를 Agent 도구로 **순서대로** 호출하고, 각 결과를 다음 단계의 입력으로 넘기며, 마지막에 하나의 종합 리포트를 낸다.

사용자 입력: $ARGUMENTS

- `--no-push` 가 있으면 3단계에서 커밋까지만 하고 푸시하지 않도록 deploy-guardian 에 전달한다.
- 그 외 텍스트(증상, 에러 로그)는 1단계 weather-healer 에 그대로 전달한다.

## 실행 루프

### 0. 사전 확인 (직접 수행, 짧게)

```bash
cd /c/myAISky && git status --short && git log --oneline -1
```

작업 시작 전부터 커밋되지 않은 변경이 있으면 그 파일 목록을 기억해 둔다 (3단계에서 healer 가 만든 변경과 구분하기 위해).

### 1. weather-healer — 에러 진단/치유

Agent 도구로 `subagent_type: "weather-healer"` 호출. 프롬프트에 포함할 것:
- 사용자가 준 증상/에러 로그 (없으면 "증상 미지정: 실행 중 서버와 기상청 API, DB 적재 경로를 직접 재현해서 점검")
- 이전 라운드의 ops-monitor 보고 (2라운드 이상일 때)

결과 상태에 따라:
- `HEALED` / `NO_ISSUE` → 2단계로
- `NEEDS_USER` (인증키·계정·네트워크 등 코드로 해결 불가) → 2단계 점검은 하되, **3단계 배포는 하지 않고** 사용자 조치 사항을 보고
- `FAILED` → 루프 중단, 3단계 건너뜀

### 2. ops-monitor — 스케줄러/DB 상태 점검

Agent 도구로 `subagent_type: "ops-monitor"` 호출. 1단계에서 코드가 바뀌었다면 "8000번 서버가 --reload 로 재시작됐을 수 있음"을 알려준다.

결과에 따라:
- `OK` / `WARN` → 3단계로
- `CRITICAL` 이고 원인이 코드 문제로 보이면 → 그 보고를 들고 **1단계로 돌아간다** (아래 반복 한도 적용)
- `CRITICAL` 이고 서버가 꺼져 있음 → 사용자에게 서버 재시작이 필요하다고 보고에 포함 (`run.bat`). 서버를 대신 띄울 때는 사용자 승인 후 백그라운드로 실행한다.

### 3. deploy-guardian — 테스트, 커밋, 푸시

다음을 **모두** 만족할 때만 `subagent_type: "deploy-guardian"` 호출:
- 1단계가 `HEALED` 또는 `NO_ISSUE`
- 2단계가 `CRITICAL` 아님
- 커밋할 변경 또는 미푸시 커밋이 있음 (둘 다 없으면 "배포할 것 없음"으로 건너뜀)

프롬프트에 포함할 것:
- weather-healer 가 수정한 파일 목록과 수정 이유 (커밋 메시지 재료)
- 0단계에서 기억한, 작업 전부터 있던 변경 파일 목록 → "이 파일들은 사용자 작업물일 수 있으니 healer 변경과 섞여 있으면 커밋 전에 보고"
- `--no-push` 여부

`BLOCKED` 계열이면 배포하지 않은 이유를 그대로 보고한다.

## 반복 한도와 안전장치

- 1 → 2 → (필요 시 1로 복귀) 루프는 **최대 3라운드**. 3라운드 후에도 CRITICAL 이면 중단하고 사람에게 넘긴다.
- 같은 에러가 두 라운드 연속 같은 원인으로 나오면 즉시 중단한다 (헛수정 반복 방지).
- 어떤 단계도 `.env`/인증키 값을 출력하거나 커밋하지 않는다. 운영 DB(`backend/weather_logs.db`) 행을 수정·삭제하지 않는다.
- 사용자가 직접 띄운 8000번 서버를 종료하지 않는다.
- 강제 푸시, `--no-verify`, `git reset --hard` 는 어떤 경우에도 쓰지 않는다.

## 최종 리포트 (사용자에게)

```
🩺 /heal 결과 — <HEALTHY | HEALED & DEPLOYED | HEALED (미배포) | NEEDS_USER | FAILED>
라운드: n/3

1) weather-healer: <상태> — <원인/수정 요약>
2) ops-monitor:   <종합> — 서버 <상태>, 출처 <source>, DB 총 N행 / 최근 <timestamp>
3) deploy-guardian: <상태> — <커밋 hash, 푸시 결과 또는 건너뛴 이유>

사용자 조치 필요: <없음 | 구체적인 항목>
```

서브 에이전트의 보고 원문을 길게 붙이지 말고, 위 형식으로 요약해서 전달한다.
