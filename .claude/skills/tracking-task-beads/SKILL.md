---
name: tracking-task-beads
description: Use when tasks already exist in scenarios/ — registering them, starting the next task, handing one to iOS/Android workers, a worker asks or reports, recording a judgment, asking for progress, resuming a session, or when a task is blocked by an unfinished one.
---

# task 진행 관리

## 핵심

- 내용의 정본은 `scenarios/<요청>.md`, 순서와 상태의 정본은 beads 다.
- 상태 변경과 워커 시작은 **`scripts/task.sh` 로만** 한다. `bd` 수정 명령과 `orca orchestration worker-start` 는 권한과 훅이 막는다. 조회도 `status` 와 `show` 로 한다.
- T 하나는 두 OS 가 모두 `pass` 일 때만 닫힌다. 앞 T 가 닫히기 전에는 어느 OS 도 다음 T 로 가지 않는다.
- beads 는 이 컴퓨터에만 있다(git 제외). 리더만 쓴다.

task 를 새로 정의하거나 고치는 일은 `defining-user-tasks` 스킬을 따른다.

## 순서

```bash
scripts/task.sh status                    # 세션을 시작하거나 이어받을 때
scripts/task.sh show T1                   # 판정 이유, 증거, 워커 ID, 워커 작업 폴더
scripts/task.sh sync a-feature            # scenarios/a-feature.md 를 쓰거나 고친 뒤
scripts/task.sh start T1                  # 지시서를 만들어 두 OS 워커에게 보낸다
scripts/task.sh verify T1                 # 워커의 앱을 빌드해 T1 테스트를 돌리고 두 OS 를 기록한다
scripts/task.sh confirm T1 ios --note "설명 글자가 파란색"   # '확인 대기' 를 스크린샷으로 확인한 뒤
scripts/task.sh result T1 android fail --note "B 버튼을 눌러도 C 화면이 열리지 않음"
scripts/task.sh close T1
scripts/task.sh finish a-feature          # 모든 T 가 닫힌 뒤
```

1. **start** 하기 전에 그 T 의 테스트와 목 응답이 있어야 한다(`writing-e2e-tests` 스킬). start 한 뒤 턴을 끝낸다. 워커를 지켜보거나 주기적으로 조회하지 않는다. 보고나 질문이 오면 Orca 가 깨운다.
2. 두 워커가 모두 보고하면 **verify** 한다. 스크립트가 워커의 앱을 찾아 빌드하고 테스트해 결과를 적는다. 워커의 보고나 빌드 성공은 판정이 아니다. 몇 분 걸리므로 백그라운드로 돌리거나 OS 하나씩 돌린다. 통과가 아니면 "판정 값"을 따른다.
3. `fail` 은 그 OS 워커에게 기대 결과와 본 것이 자동으로 전달된다. `pass` 인 OS 는 기다린다. 그사이 기다리던 OS 의 빌드가 바뀌면 다시 판정한다.
4. 두 OS 가 `pass` 면 **close** 한다. 다음 T 는 같은 worktree 에서 새 워커가 이어 간다.
5. 상태는 모두 beads 에 있으므로 T 를 닫은 뒤 `/clear` 해도 된다. 대화가 길면 사용자에게 권한다.

리더가 관찰만 하는 task(버그 재현, OS 비교, 동작 설명)는 `start T<n> --observe` 로 시작한다. 워커를 띄우지 않는다. 기대한 관찰을 두 OS 에서 마치면 `result … pass --evidence <스크린샷>` 으로 기록한다.

## 워커의 메시지

| 메시지 | 할 일 |
|---|---|
| 기대 결과를 묻는다 | 사양에 답이 있으면 `orca orchestration reply --id <메시지> --body "<답>"`. 없으면 정하지 말고 사용자에게 묻는다 |
| `[목 응답 요청]` | `managing-mock-server` 스킬로 추가하고 확인한 뒤 `reply`. 다른 OS 워커에게도 `orca orchestration send --to dispatch:<id>` 로 알린다 |
| 구현 방법을 묻는다 | 앱 저장소의 규칙을 따르라고 답한다. 코드 위치나 방법을 정해 주지 않는다 |
| 권한 승인 대기 | 사람만 허용할 수 있다. 사용자에게 알린다 |
| 완료 보고 | 다른 OS 도 보고했는지 보고, 모두 왔으면 판정한다 |

워커 ID 는 `scripts/task.sh show T<n>` 에 나온다.

## 판정 값

| 값 | 언제 | 필요한 것 |
|---|---|---|
| `pass` | `verify` 가 통과로 기록하거나 `confirm` 으로 확정한다. 직접 적을 수 없다 | 관찰만 하는 T 는 `result … pass --evidence` |
| 확인 대기 | 테스트는 통과했지만 눈으로 볼 것(`manual`), 크래시, 건너뛴 테스트가 있다 | 결과 폴더의 `screen/` 을 보고 `confirm … --note <본 것>`. 기대와 다르면 `fail` |
| 실패(원인 확인 전) | 테스트가 실패했다. 워커에게 아직 알리지 않았다 | 아래 표로 원인을 가른다 |
| `fail` | 앱 동작이 기대 결과와 다르다 | `--note` 본 것. 원인 추정은 적지 않는다 |
| `blocked` | 전제를 만들 수 없거나(목 응답, 계정) 그 OS 를 실행할 수 없다(에뮬레이터 없음, 종료 코드 2) | `--note` 없는 것과 필요한 것 |

실패하면 기록하기 전에 `summary.md` 와 `timeline.log` 에서 어느 쪽인지 가른다.

| 보이는 것 | 할 일 |
|---|---|
| `앱 크래시` | `fail`. `--note` 에 무엇을 하다 꺼졌는지와 크래시 줄을 그대로 적는다 |
| `앱 멈춤` | `fail`. 화면이 5초 넘게 입력에 답하지 않은 것이다(Android). `--note` 에 그때 누른 것과 멈춘 위치를 적는다 |
| 통과했는데 `앱 크래시` | 기대 결과를 본 뒤 꺼진 것이다. `pass` 로 적지 않고 `fail` 로 알린다 |
| `매칭 안 된 요청` | 목 응답이 없는 것일 수 있다. 앱이 부른 주소가 사양과 같으면 `managing-mock-server` 로 응답을 추가하고 다시 실행한다. 다르면 `fail` |
| `실제 서버 연결` | `fail`. `--note` 에 서버와 처음 본 시각, 그때 하던 동작(`timeline.log`)을 적는다 |
| `외부 연결` | 실패가 아니다. 처음 보는 주소면 앱이 쓰는 운영, 개발 서버인지 사용자에게 묻고, 맞으면 `scripts/init.sh --set real_servers=…` 에 기존 목록과 함께 넣는다 |
| `목 빌드가 아닙니다` | 저장한 목 빌드 이름이 맞는지 본다. 맞으면 앱에 표시가 없는 것이니 `result … fail` 로 그 워커에게 표시를 넣게 한다 |
| `꺼진 iOS 서비스` 안내가 있고 푸시, 사진처럼 시스템 기능을 쓰는 화면이다 | `test-ios.sh T<n> --app-dir <워커 폴더> --all-services` 로 다시 본다. 통과하면 테스트의 `services` 에 빠진 것이니 고치고 두 OS 를 다시 `verify` 한다 |
| `환경 오류` | 판정하지 않고 다시 실행한다. 되풀이되면 `blocked` |

테스트 자체의 결함으로 실패했으면 기록하지 않고 테스트를 고쳐 두 OS 모두 다시 실행한다.

## 막혔을 때

| 상황 | 할 일 |
|---|---|
| 사용자 결정이 필요하다 | `hold` 로 질문을 남기고 묻는다. 답을 받으면 문서에 반영하고 `unhold`. 이어서 `start` 하면 새 워커가 고친 내용으로 시작한다 |
| `start` 가 앞 task 때문에 거부된다 | 앞 T 를 통과시킨다. 진행하려고 문서의 의존을 지우지 않는다 |
| `start` 가 목 빌드 때문에 거부된다 | 목 빌드가 무엇인지(운영, 개발 서버 대신 가짜 응답만 주는 서버를 보는 빌드) 한 줄로 설명하고 `scripts/init.sh` 의 후보를 보여 주며 어느 것이 목 서버만 보는 빌드인지 사용자에게 묻는다. 답을 `scripts/init.sh --set …` 으로 저장한다. 없다고 하면 워커가 추가해도 되는지 묻고 `--set <os>.mock_build=add` |
| 워커가 목 빌드를 만들었다고 보고했다 | 보고한 이름을 `scripts/init.sh --set` 으로 저장한 뒤 판정한다 |
| 워커 시작에 실패했거나 워커가 죽었다 | 출력에서 원인을 확인하고 `restart T<n> <os>`. 세 번 실패하면 멈추고 사용자에게 알린다. 응답이 없다는 것만으로 죽었다고 보지 않는다 |
| 한 OS 를 실행할 수 없다 | 되는 OS 만 판정하고, 안 되는 OS 는 `blocked` 로 남긴 뒤 필요한 설치를 사용자에게 알린다. T 는 진행 중으로 두고 다음 T 로 가지 않는다. 환경이 갖춰지면 `verify T<n> <os>` 를 다시 한다. `start` 를 다시 할 필요는 없다 |
| `close` 가 "바뀌었습니다" 로 거부된다 | 통과한 뒤 앱이나 테스트가 달라졌다. 그 OS 를 다시 `verify` 한다 |
| `close` 가 거부된다 | 빠진 OS 를 판정한다. 보지 않은 결과를 `pass` 로 적지 않는다 |
| 닫힌 T 에서 문제가 나왔다 | `reopen` 으로 이유를 남긴다. 진행 중이던 T 는 멈춘다 |
| 문서에서 T 를 지웠다 | 사용자가 정한 것만 `drop` 으로 제외한다 |
| 직접 명령이 막혔다 | 안내된 `task.sh` 명령을 쓴다. 다른 방법으로 우회하지 않는다 |
