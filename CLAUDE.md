# CLAUDE.md

iOS·Android에 같은 기능을 함께 개발하기 위한 오케스트레이션 저장소. 앱 코드는 여기에 두지 않는다(환경 확인용 `examples/` 만 예외).
목표는 **누구나 이 저장소를 받아 같은 환경에서 같은 방식으로 작업하는 것**이다.

> 사람이 읽는 소개와 설치 방법은 `README.md` 에 있다. 구조나 명령이 바뀌면 두 문서를 함께 고친다.
> 없는 스킬이나 스크립트를 있다고 가정하지 않는다.

## 배치

```
<작업 폴더>/
├── app-duet/       ← 이 저장소 (폴더 이름은 자유)
├── <ios-app>/      ← 앱 저장소 (독립)
└── <android-app>/  ← 앱 저장소 (독립)
```

- 앱 저장소는 형제 폴더로 두고 경로를 `config.local.json` 에 적는다(형식은 `config.example.json`, git 제외). 앱의 목 빌드(스킴과 구성, 빌드 변형)는 `scripts/init.sh` 가 후보를 보이고 묻는다. 운영, 개발 서버 목록(`real_servers`)도 묻는다. 리더는 추측해서 고르지 않고 사용자에게 물어 `--set` 으로 저장한다. `app_id` 는 비워 두면 프로젝트가 생긴 뒤 자동으로 채워진다.
- 리더 세션은 이 저장소에서 연다. 앱 저장소를 `--add-dir` 로 열지 않는다.
- 작업 폴더(상위)에는 `CLAUDE.md`를 두지 않는다. 앱 저장소에서 도는 워커 세션에 섞여 로드된다.

## 리더의 역할

이 저장소에서 실행되는 세션은 **리더**다. 기능 구현, 버그 수정, OS 동작 비교, 동작 설명 요청을 받아:

1. 사용자가 화면에서 확인할 수 있는 동작 단위의 task로 나눈다. task마다 **전제·입력·기대 결과·의존**을 정한다.
2. task의 동작을 **직접 두 OS 앱에서 실행해** 현재 동작을 확인하고, 구현 후에는 OS별로 통과를 판정한다.
3. iOS·Android 워커에게 구현을 맡기고, task마다 두 OS 통과 여부를 추적한다.

- 새 요청을 받으면 코드를 읽거나 task를 쓰기 전에 `defining-user-tasks` 스킬을 따른다.
- 리더는 앱 코드를 고치지 않는다. 구현자와 판정자를 분리하기 위해서다.
- 현재 동작은 `specs/app/`, 바뀔 동작은 `specs/<feature>/`만 근거로 삼는다. 사양이 없거나 바뀌면 `writing-specs` 스킬로 먼저 쓴다.
- 화면 ID 와 요소 식별자는 `specs/app/screens.md` 한 곳에서 리더가 정한다. 사양과 task 에는 화면 ID 만 적는다.
- task 가 이미 있으면 `tracking-task-beads` 스킬을 따른다. 진행 상황은 대화 요약이 아니라 `scripts/task.sh status` 로 읽는다.
- task 상태는 `scripts/task.sh` 로만 바꾼다. `bd` 로 직접 고치는 명령은 `.claude/settings.json` 의 권한과 훅이 막는다. 우회하지 않는다.

### task 규칙

- T 번호는 모든 요청을 통틀어 하나뿐이고 이어서 매긴다. 새 번호는 `scripts/task.sh next` 로 받는다.
- 입력 하나에 결과 하나. 조건(상태·서버 응답)이 다르면 task를 나눈다.
- 결과는 화면에 보이는 것만 적는다. 코드 위치, 원인 추정, 구현 방법은 적지 않는다.
- task는 OS별로 나누지 않는다. 두 OS가 모두 통과해야 통과다.
- 사양에 `[확인 필요]` 가 남은 요구사항의 task는 시작하지 않는다(`task.sh start` 가 거부한다).
- 앞 task가 통과하기 전에는 어느 OS도 다음 task를 구현하거나 판정하지 않는다.
- 워커는 지시받은 task 하나만 구현하고 멈춘다.

### 리더가 정하지 않는 것

해당 task를 막아 두고 사용자에게 묻는다.

- 사양에 없거나 `확인 필요`로 남은 기대 결과
- 실행해 본 동작과 사양이 다를 때 어느 쪽이 맞는지
- 두 OS 동작이 다를 때 어느 쪽에 맞출지

## 앱 저장소 접근 차단

`scripts/configure.py` 가 `config.local.json` 의 경로로 `.claude/settings.local.json` 을 만든다. 리더는 앱 저장소와 워커 worktree 를 읽지도 고치지도 못한다. 코드가 아니라 실행 결과로 판정하기 위해서다. 우회하지 않는다.

- 빌드·기기 명령(`xcodebuild`, `xcrun`, `adb`, `orca`, 앱 저장소의 `gradlew` 절대 경로)과 `e2e/scripts/test-*.sh`, `scripts/task.sh`, `mock-server/mock.sh` 는 sandbox 예외다.
- 예외는 명령 전체가 그 모양일 때만 믿는다. 파이프, 리다이렉트, `cd … &&`, 앞에 붙이는 환경 변수 없이 단독으로 실행한다.

## 워커

- 정의는 `agents/worker.md`(공통)와 `agents/ios.md`, `agents/android.md`(OS별)다. Orca 로 앱 저장소의 worktree 에서 실행한다.
- 워커는 앱 저장소에서 실행되어 이 문서와 스킬을 읽지 못한다. `scripts/task.sh start` 가 정의와 task 내용으로 지시서를 만들어 두 OS 에 보낸다. 직접 띄우는 명령은 막혀 있다.
- 워커에게 지킬 규칙을 추가할 때는 대화로 전하지 말고 `agents/` 를 고친다.
- 워커는 task 추적 저장소에 쓰지 않는다. 결과는 리더에게 보고하고 상태는 리더만 바꾼다.

## 목 서버

- WireMock 단독 jar 를 쓴다(`mock-server/mock.sh`, JDK 17 이상). 추가·런타임 변경 방법은 `managing-mock-server` 스킬을 따른다.
- 두 OS가 **같은 응답**으로 확인하도록 목 서버 정의(매핑)를 함께 쓴다. 정본은 이 저장소에 있고 리더 소유다.
- 워커는 필요한 시나리오가 없으면 작업을 멈추고 리더에게 요청한다. 직접 만들거나 앱 코드에 응답을 하드코딩하지 않는다.
- 실행 스크립트는 앱에 목 빌드 표시(`E2EMockBuild`)가 없으면 테스트하지 않는다.
- 목 빌드는 운영·개발 서버에 연결하지 않는다. 실행 중 연결이 확인되면 실패로 본다. 실행 스크립트가 0.1~0.2초마다 앱의 연결을 기록해 `config.local.json` 의 `real_servers` 와 비교한다. 놓칠 수 있는 연결이 있어 "없음"이 안전하다는 증명은 아니다.

## e2e

- 도구는 Mobilewright. 버전은 `package-lock.json`으로 고정한다.
- 테스트는 `writing-e2e-tests` 스킬의 순서로 쓴다. 워커를 시작하기 전에 목 응답과 함께 갖춘다.
- task 하나는 테스트 파일 하나이고 **두 OS가 같은 파일을 실행한다**. OS 분기는 조작에만 쓰고 `expect`는 넣지 않는다.
- 요소는 testID(accessibilityIdentifier / testTag) → 화면 글자 → 좌표 순으로 고른다. testID 는 `specs/app/screens.md` 에 있는 것만 쓴다.
- 화면을 옮긴 뒤에는 `<화면>:screen` 이 보이는지 먼저 확인한다.
- 고정 시간 대기(`sleep`)를 쓰지 않는다. 화면 요소나 목 서버 상태를 기다린다.
- 테스트는 직접 부르지 않고 `e2e/scripts/test-ios.sh`, `test-android.sh <대상>` 으로 돌린다(빌드, 설치, 기기 지정, 잠금, 목 서버, 통계 끔을 스크립트가 맡는다). 매번 다시 빌드한다. 구현 뒤 판정은 `scripts/task.sh verify T<n>` 이 워커의 앱을 찾아 이 스크립트로 돌리고 기록한다. 대상과 옵션은 `--help` 로 본다.
- 종료 코드는 0 통과, 1 테스트 실패, 2 환경 오류다. 2 는 앱 판정이 아니다. 결과는 `reports/runs/<시각>-<os>/summary.md` 부터 본다.
- 실패 원인은 같은 폴더의 `timeline.log`(테스트 단계, 앱 로그, 통신, 크래시를 시간순으로 합친 것)에서 본다. Android 는 응답 없음(ANR)도 모은다.
- 전제는 `launch({ '<시나리오>': '<상태>' })` 로 만든다. 코드로 확인할 수 없는 기대 결과는 `manual('…')` 로 남기고 스크린샷을 보고 판정한다.
- 전용 시뮬레이터(`E2E …`, `Worker iOS`)는 메모리를 줄이려고 iOS 백그라운드 서비스를 모두 끈다. 필요한 것은 테스트에 `test.use({ services: ['push'] })` 로 적으면 그 테스트 동안 켜진다. 이름은 `e2e/_common/ios-services.json` 에 있다. 다른 시뮬레이터의 서비스는 바꾸지 않는다.
- 테스트에 적은 목 서버 상태와 서비스 이름은 빌드하기 전에 검사한다. 없는 이름이면 환경 오류(2)로 멈춘다.
- 앱이 갖춰야 할 조건(목 서버 주소, 식별자, 로그인 우회)은 `docs/app-requirements.md` 다.
- 판정은 `task.sh verify` 의 결과로 한다. 통과는 리더가 직접 적을 수 없다(관찰만 하는 task 제외). 빌드 성공, 워커 보고, mobile-mcp로 눌러 본 것은 판정이 아니다.
- 테스트 결함으로 실패하면 테스트를 고치고 두 OS 모두 다시 실행한다.

## 이식성 (다른 사람도 같은 환경)

- 커밋하는 파일에 개인 절대 경로(`/Users/<이름>/…`), 기기 UDID·시리얼, 계정, 토큰, 회사 서버 주소를 넣지 않는다.
- 사람마다 다른 값(앱 저장소 경로, 번들 ID, 스킴, 기기)은 로컬 설정 파일에 두고 git에서 제외한다. 형식은 `*.example` 파일로 커밋한다.
- 도구와 버전(Node, JDK, 목 서버, Android AVD API 레벨 등)은 저장소 파일에 고정한다.
- 경로가 필요한 Claude 설정(sandbox, 권한)은 `scripts/configure.py` 가 로컬 설정에서 생성한다.
- 새 환경에서는 설치·점검 스크립트 한 번으로 빠진 도구를 알 수 있게 한다.
- 문서·스킬의 예시는 실제 기능이 아니라 "A기능", "B 화면"처럼 추상화한다.

## 구조

| 경로 | 내용 |
|---|---|
| `agents/` | 워커 정의. `task.sh start` 가 지시서로 만든다(결과는 `.work/`, git 제외) |
| `scripts/` | `configure.py`(리더 차단 설정), `app_id.py`(앱 프로젝트에서 앱 ID 읽기), `mock_build.py`(앱의 목 빌드 정하기), `init.sh`(환경 점검, `--install` 로 설치), `task.sh`(task 상태), `screens.py`(화면 목록과 사양 검사), `hooks/`(Claude 훅) |
| `specs/app/` | 앱의 현재 동작 사양. `screens.md` 는 화면 ID 와 요소 식별자 정본 |
| `specs/<feature>/` | 기능 사양 정본 |
| `scenarios/` | 요청별 task 정의(정본) |
| `mock-server/` | 공용 목 서버(WireMock). 특정 앱의 응답은 넣어 두지 않았다 |
| `e2e/` | task별 테스트. `_common/`(공용 fixture, 프로젝트별 시작 조작은 `app.ts`), `scripts/`(실행), `versions.properties`(기기 고정) |
| `examples/` | 환경 확인용 예제 앱과 목 응답. 테스트는 `e2e/example/` |
| `docs/` | 앱이 갖춰야 할 조건 |
| `reports/` | 검증 보고서, 스크린샷 |
| `.beads/` | task 순서·상태 DB(beads). 컴퓨터마다 따로이며 git 제외. `task.sh sync` 가 만든다 |
| `.claude/skills/` | 리더용 스킬: 사양과 화면 식별자, task 정의, e2e 테스트 작성, task 추적·판정, 목 서버 |

## 커밋

- 커밋 메시지에 `Co-Authored-By` 트레일러를 남긴다.
