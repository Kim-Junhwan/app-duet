# app-duet

iOS 와 Android 에 **같은 기능을 함께** 만들기 위한 AI 오케스트레이션 저장소입니다.

리더(Claude)가 요청을 화면에서 확인할 수 있는 작은 task 로 나누고, OS 별 워커(Claude)가 각자의 앱 저장소에서 구현합니다. 구현이 끝나면 스크립트가 두 앱을 실제로 실행해 판정하고, **두 OS 가 모두 통과해야** 다음 task 로 넘어갑니다.

앱 코드는 이 저장소에 두지 않습니다.

## 동작 방식

```
요청      사용자가 기능을 요청한다
  ↓
사양      리더가 사양과 화면 식별자를 적는다. 모르는 것은 추측하지 않고 묻는다
  ↓
task      화면에서 확인할 동작 단위로 나눈다 (T1, T2, T3 …)
  ↓
준비      두 OS 가 함께 쓸 목 응답과 테스트를 만든다
  ↓
구현      iOS, Android 워커가 task 하나만 구현하고 보고한다          ←┐
  ↓                                                                  │ 실패하면
판정      워커의 앱을 빌드해 시뮬레이터와 에뮬레이터에서 테스트한다  ─┘ 그 OS 워커에게
  ↓
완료      두 OS 가 모두 통과하면 닫고 다음 task 로 간다
```

- 리더는 앱 코드를 읽지도 고치지도 못합니다. 코드가 아니라 실행 결과로 판정하기 위해서입니다.
- 순서, 판정, 상태 변경은 스크립트가 지킵니다. 통과는 리더가 직접 적을 수 없습니다.
- 테스트는 가짜 응답을 주는 목 서버만 씁니다. 등록한 운영, 개발 서버에 연결한 것이 보이면 실패로 처리합니다.

## 필요한 것

macOS 에서만 씁니다. 빠진 것은 `scripts/init.sh` 가 알려 줍니다.

| 용도 | 도구 | 자동 설치 |
|---|---|---|
| 리더, 워커 | [Claude Code](https://claude.com/claude-code) | |
| 워커 실행 | Orca (앱과 CLI) | |
| iOS | Xcode, iOS 시뮬레이터 런타임 | |
| Android | Android SDK, 에뮬레이터, Command-line Tools, 에뮬레이터 이미지 | |
| 목 서버 | JDK 17 이상 | O |
| 테스트 | Node.js 20 이상, Mobilewright | O |
| task 상태 | beads | O |

## 시작하기

### 1. 폴더 배치

앱 저장소를 이 저장소의 형제 폴더로 둡니다.

```
<작업 폴더>/
├── app-duet/       ← 이 저장소 (폴더 이름은 자유)
├── <ios-app>/
└── <android-app>/
```

### 2. 도구 설치

JDK 를 설치할 때 관리자 비밀번호를 묻습니다. Claude Code 안이 아니라 **터미널 앱**에서 실행하세요.

```bash
scripts/init.sh             # 빠진 것 확인
scripts/init.sh --install   # 자동으로 설치할 수 있는 것 설치
```

에뮬레이터 이미지는 약관 동의가 필요해 자동으로 받지 않습니다. `init.sh` 가 알려 주는 명령을 직접 실행합니다.

### 3. 환경 확인

앱을 연결하기 전에 예제 앱으로 테스트가 도는지 봅니다. 전용 시뮬레이터와 에뮬레이터는 없으면 만듭니다.

```bash
e2e/scripts/test-ios.sh example
e2e/scripts/test-android.sh example
```

### 4. 앱 연결

```bash
cp config.example.json config.local.json    # 앱 저장소 경로를 적는다
python3 scripts/configure.py                # 리더의 앱 코드 접근을 막는다
orca repo add --path <앱 저장소 경로>         # iOS, Android 각각
scripts/init.sh                             # 목 빌드와 실제 서버 주소를 묻고 저장한다
```

`config.local.json` 은 사람마다 다르고 git 에 올라가지 않습니다.

앱에는 **목 서버만 보는 목 빌드**와 그 표시(`E2EMockBuild`)가 필요합니다. 없으면 첫 task 에서 워커가 만들게 할 수 있습니다. 조건은 [docs/app-requirements.md](docs/app-requirements.md), 구현 예는 [examples/](examples/) 에 있습니다.

## 사용하기

Orca 의 터미널에서, 이 저장소 폴더에 Claude Code 를 열고 요청합니다.

> A 화면에 B 버튼을 만들어 줘. 누르면 서버에서 C 를 받아서 보여 줘.

리더가 [CLAUDE.md](CLAUDE.md) 와 스킬을 읽고 진행합니다. 정해지지 않은 문구나 동작은 물어봅니다. 워커가 보고하면 Orca 가 리더를 깨웁니다.

### 진행 상황 보기

```bash
scripts/task.sh status    # 진행 중인 task, 다음 할 일, 시작할 수 없는 이유
scripts/task.sh show T1   # 판정 기록, 워커, 작업 폴더
```

상태는 대화가 아니라 파일에 있어서, 새 세션에서도 이어서 할 수 있습니다.

### task 의 흐름

아래는 리더가 쓰는 명령입니다. 전체는 `scripts/task.sh help` 로 봅니다.

| 명령 | 하는 일 |
|---|---|
| `task.sh sync <요청>` | `scenarios/<요청>.md` 의 task 를 등록 |
| `task.sh start T1` | 지시서를 만들어 두 OS 워커를 시작 |
| `task.sh verify T1` | 워커의 앱을 빌드해 테스트하고 결과를 기록 |
| `task.sh confirm T1 ios --note …` | 스크린샷으로 확인할 것을 보고 확정 |
| `task.sh result T1 android fail --note …` | 실패를 기록하고 그 워커에게 전달 |
| `task.sh close T1` | 두 OS 가 모두 통과했을 때만 완료 |

### 테스트만 실행하기

판정을 기록하지 않고 테스트만 돌립니다. 옵션은 `--help` 로 봅니다.

```bash
e2e/scripts/test-ios.sh T1                       # task 하나
e2e/scripts/test-android.sh <요청>                # 요청 전체
e2e/scripts/test-ios.sh last-failed              # 지난번에 실패한 것
e2e/scripts/test-ios.sh T1 --app-dir <앱 폴더>    # 다른 폴더의 앱
e2e/scripts/test-ios.sh T1 --all-services        # iOS 서비스를 모두 켜고
```

| 종료 코드 | 뜻 |
|---|---|
| 0 | 통과 |
| 1 | 테스트 실패, 또는 실제 서버에 연결함 |
| 2 | 환경 오류. 앱 판정이 아님 |

결과는 `reports/runs/<시각>-<os>/` 에 남습니다. `summary.md` 부터 보고, 원인은 `timeline.log`(테스트 단계, 앱 로그, 통신, 크래시를 시간순으로 합친 것)에서 찾습니다. 통신 본문이 그대로 들어 있으니 다른 사람에게 줄 때는 내용을 확인하세요.

## 폴더 구조

| 경로 | 내용 |
|---|---|
| `CLAUDE.md` | 리더의 역할과 규칙 |
| `.claude/skills/` | 리더의 작업 방법: 사양 작성, task 나누기, 테스트 작성, 진행과 판정, 목 서버 |
| `agents/` | 워커에게 보내는 지시서의 원본 |
| `specs/` | 기능 사양과 화면 식별자(`specs/app/screens.md`) |
| `scenarios/` | 요청별 task 정의 |
| `mock-server/` | 두 OS 가 함께 쓰는 목 서버(WireMock)와 응답 |
| `e2e/` | 두 OS 가 함께 쓰는 테스트(Mobilewright)와 실행 스크립트 |
| `scripts/` | 환경 점검, 설정, task 관리 |
| `examples/` | 환경 확인용 예제 앱 |
| `docs/` | 앱이 갖춰야 할 조건 |

테스트 기기는 `e2e/versions.properties`, 목 서버 버전은 `mock-server/versions.properties` 에 고정되어 있습니다.

## 알아 둘 점

- 시뮬레이터와 에뮬레이터에서만 테스트합니다. 실제 기기는 지원하지 않습니다.
- 메모리를 줄이려고 전용 시뮬레이터(`E2E …`, `Worker iOS`)의 백그라운드 서비스(Siri, 위젯, iCloud 등)를 끕니다. 푸시나 사진처럼 필요한 것은 테스트에 `test.use({ services: ['push'] })` 로 적으면 켜집니다. 다른 시뮬레이터는 바꾸지 않습니다. iOS 18.5 이상이 필요합니다.
- OS 마다 기기 한 대에서 차례로 실행합니다. 여러 대로 나눠 돌리는 기능은 없습니다.
- 실제 서버 연결은 짧은 간격으로 확인하므로 아주 짧은 연결은 놓칠 수 있습니다. "외부 연결: 없음"이 완전한 보장은 아닙니다.
- task 상태(beads)는 컴퓨터마다 따로 있고 git 에 올라가지 않습니다. 다른 사람과 진행 상태를 공유하지 않습니다.

## 라이선스

[MIT](LICENSE)

끌 iOS 서비스 목록과 방식은 [simslim](https://github.com/MobAI-App/simslim)(MIT, copyright Interlap)에서 가져왔습니다.
