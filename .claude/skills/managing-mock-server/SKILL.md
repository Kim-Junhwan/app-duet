---
name: managing-mock-server
description: Use when adding or changing a mock server API path, response or scenario, switching mock server state or responses at runtime, running several mock servers on different ports, or debugging an unmatched mock request.
---

# 목 서버 다루기 (WireMock 단독 jar)

jar 는 고치지 않는다. 동작은 JSON 매핑 파일이나 관리 API(`/__admin`)로 추가한다.
명령은 저장소 루트에서 실행한다. 포트는 `--port`(기본 28080)로 준다.

## 먼저 고를 것

| 원하는 것 | 방법 | 남는가 |
|---|---|---|
| 새 API, 새 상태를 모두가 쓰게 | 매핑 파일 → `reset` → 커밋 | 남는다 |
| 있는 상태로 전환 | `mock.sh set` | `reset` 전까지 |
| 테스트 하나에서만 쓰는 임시 응답 | 관리 API 로 런타임 등록 | `reset`, `down` 하면 사라진다 |

공용으로 쓸 응답은 반드시 파일로 만든다.

## 폴더와 우선순위

`mock-server/wiremock/` 아래. **priority 는 숫자가 작을수록 우선**이다.

| 경로 | priority | 내용 |
|---|---|---|
| `mappings/curated/base/` | 10 | API 의 기본 응답 |
| `mappings/curated/<영역>/` | 1~9 | 상태별 응답 |
| `mappings/generated/` | 50 | 생성기 결과(생성기는 프로젝트가 추가). 손으로 고치지 않는다 |
| `mappings/fallback/` | 1000 | 매칭 실패 → 404 |
| `__files/` | | 큰 응답 본문, 이미지, HTML |

## API 추가

`mappings/curated/base/a-list.json`:

```json
{
  "name": "base-a-list",
  "priority": 10,
  "request": { "method": "GET", "urlPath": "/a/list" },
  "response": {
    "status": 200,
    "headers": { "Content-Type": "application/json" },
    "jsonBody": { "items": [ { "id": 1 } ] }
  }
}
```

## 상태(시나리오) 추가

`mappings/curated/<영역>/a-list-empty.json`:

```json
{
  "name": "a-list-empty",
  "priority": 5,
  "scenarioName": "a-list",
  "requiredScenarioState": "empty",
  "request": { "method": "GET", "urlPath": "/a/list" },
  "response": {
    "status": 200,
    "headers": { "Content-Type": "application/json" },
    "jsonBody": { "items": [] }
  }
}
```

- `scenarioName` 이 없는 매핑은 모든 상태에서 매칭된다. 그래서 상태별 매핑의 priority 가 더 작아야 한다.
- 처음 상태는 `Started` 다. 이름은 상태가 드러나게 짓는다.
- 호출할 때마다 상태가 넘어가게 하려면 `newScenarioState` 를 쓴다.

## 자주 쓰는 조건과 응답

| 목적 | 넣는 곳 |
|---|---|
| 쿼리 값으로 구분 | `request.queryParameters`: `{ "page": { "equalTo": "2" } }` |
| 본문 값으로 구분 | `request.bodyPatterns`: `[ { "matchesJsonPath": "$[?(@.type == 'b')]" } ]` |
| 응답 지연 | `response.fixedDelayMilliseconds`: `1500` |
| 연결 끊김 | `response.fault`: `"CONNECTION_RESET_BY_PEER"` |
| 파일로 응답 | `response.bodyFileName`: `"a/large.json"` (`__files/` 기준) |
| 요청 값을 응답에 사용 | `response.transformers`: `["response-template"]` 와 `{{request.baseUrl}}` 등 |

## 적용과 확인

```bash
mock-server/mock.sh up          # 이미 떠 있으면 파일을 다시 읽는다
mock-server/mock.sh reset       # 파일을 고친 뒤
mock-server/mock.sh scenarios   # 상태 이름 확인
mock-server/mock.sh set a-list empty
curl -s http://127.0.0.1:28080/a/list
mock-server/mock.sh requests    # !! 는 매칭 실패
```

`reset` 은 상태를 `Started` 로 되돌리므로 `set` 은 `reset` 뒤에 한다.
추가한 응답은 `curl` 로 확인한 뒤 커밋한다.

## 런타임 변경

```bash
# 등록 (응답의 "id" 를 기억한다)
curl -s -X POST http://127.0.0.1:28080/__admin/mappings -d '{
  "priority": 1,
  "request":  { "method": "GET", "urlPath": "/a/list" },
  "response": { "status": 500, "jsonBody": { "message": "서버 오류" } }
}'

# 하나만 삭제
curl -s -X DELETE http://127.0.0.1:28080/__admin/mappings/<id>

# 전부 파일 상태로 되돌리기
mock-server/mock.sh reset
```

## 여러 개 띄우기

```bash
mock-server/mock.sh --port 28081 up
mock-server/mock.sh --port 28081 set a-list empty   # 이 서버만 바뀐다
mock-server/mock.sh down --all
```

파일은 함께 읽고, 상태·런타임 매핑·요청 기록은 서버마다 따로다. 명령마다 같은 `--port` 를 준다. 명령 앞에 환경 변수를 붙이면 리더 sandbox 예외가 적용되지 않을 수 있다.
워커는 `config.local.json` 의 `worker_mock_port` 를 쓴다. 리더는 그 포트를 쓰지 않는다.
Android 는 `adb -s <serial> reverse tcp:<앱 포트> tcp:<목 서버 포트>` 로 연결한다. iOS 시뮬레이터는 호스트 주소를 그대로 쓰므로 앱이 서버 주소를 설정에서 받아야 한다.

## 규칙

- 다른 실행이 쓰는 서버에는 `reset`, `set`, `down` 을 하지 않는다.
- 실제 서버 주소, 토큰, 개인정보를 매핑에 넣지 않는다.
- 워커는 매핑을 고치지 않고 리더에게 `[목 응답 요청]` 을 보낸다. 리더는 매핑을 추가해 `curl` 로 확인하고, 두 OS 워커에게 시나리오 이름을 알린다.
