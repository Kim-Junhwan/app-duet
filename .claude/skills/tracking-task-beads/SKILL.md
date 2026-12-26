---
name: tracking-task-beads
description: Use when tasks already exist in scenarios/ — registering them, starting the next task, handing one to iOS/Android workers, recording a judgment, asking for progress, resuming a session, or when a task is blocked by an unfinished one.
---

# task 진행 관리

## 핵심

- 내용의 정본은 `scenarios/<요청>.md`, 순서와 상태의 정본은 beads 다.
- 상태는 **`scripts/task.sh` 로만** 바꾼다. `bd` 로 직접 고치는 명령은 권한과 훅이 막는다. 조회(`bd show`, `bd list`, `bd history`)는 된다.
- T 하나는 두 OS 가 모두 `pass` 일 때만 닫힌다. 앞 T 가 닫히기 전에는 어느 OS 도 다음 T 로 가지 않는다.
- beads 는 이 컴퓨터에만 있다(git 제외). 리더만 쓴다.

task 를 새로 정의하거나 고치는 일은 `defining-user-tasks` 스킬을 따른다.

## 순서

```bash
scripts/task.sh status                       # 세션을 시작하거나 이어받을 때
scripts/task.sh sync a-feature               # scenarios/a-feature.md 를 쓰거나 고친 뒤
scripts/task.sh start a-feature T1
scripts/task.sh result a-feature T1 ios pass --evidence reports/a-feature/ios-T1.png
scripts/task.sh result a-feature T1 android fail --note "B 버튼을 눌러도 C 화면이 열리지 않음"
scripts/task.sh close a-feature T1
scripts/task.sh finish a-feature             # 모든 T 가 닫힌 뒤
```

1. **start** 한 뒤 두 OS 워커에게 같은 T 를 함께 지시한다.
2. 워커가 보고하면 리더가 **직접 앱을 실행해** 판정하고 OS 별로 **result** 를 기록한다. 판정할 때마다 바로 기록한다.
3. `fail` 이면 그 OS 워커에게 기대 결과, 실제로 본 것, 증거 경로만 돌려준다. `pass` 인 OS 는 기다린다. 그사이 기다리던 OS 의 빌드가 바뀌면 다시 판정한다.
4. 두 OS 가 `pass` 면 **close** 한다. 이어서 다음 T 가 출력된다.
5. T 를 닫으면 상태는 모두 beads 에 있으므로 `/clear` 해도 된다. 대화가 길면 사용자에게 권한다.

## 워커 프롬프트

워커는 이 저장소의 문서를 읽지 못한다. 다음을 모두 넣는다.

- 지금 구현할 T 블록(전제·입력·기대 결과), 사양 내용, 범위 밖인 것
- "지시받은 T 만 구현하고 멈춘다. 기대 결과를 임의로 정하지 않는다. 목 응답이 없으면 만들지 말고 요청한다. 끝나면 보고한다."

코드 위치, 원인 추정, 구현 방법은 넣지 않는다.

## 판정 값

| 값 | 언제 | 필요한 것 |
|---|---|---|
| `pass` | 직접 실행한 결과가 기대 결과와 같다 | `--evidence` 결과 파일 |
| `fail` | 앱 동작이 기대 결과와 다르다 | `--note` 본 것 |
| `blocked` | 전제를 만들 수 없다(목 응답, 계정) | `--note` 없는 것 |

테스트 자체의 결함으로 실패했으면 기록하지 않고 테스트를 고쳐 두 OS 모두 다시 실행한다.

## 막혔을 때

| 상황 | 할 일 |
|---|---|
| 사용자 결정이 필요하다 | `hold` 로 질문을 남기고 묻는다. 답을 받으면 문서에 반영하고 `unhold` |
| `start` 가 앞 task 때문에 거부된다 | 앞 T 를 통과시킨다. 진행하려고 문서의 의존을 지우지 않는다 |
| `close` 가 거부된다 | 빠진 OS 를 판정한다. 보지 않은 결과를 `pass` 로 적지 않는다 |
| 닫힌 T 에서 문제가 나왔다 | `reopen` 으로 이유를 남긴다. 진행 중이던 T 는 멈춘다 |
| 문서에서 T 를 지웠다 | 사용자가 정한 것만 `drop` 으로 제외한다 |
| 직접 `bd` 명령이 막혔다 | 안내된 `task.sh` 명령을 쓴다. 다른 방법으로 우회하지 않는다 |
