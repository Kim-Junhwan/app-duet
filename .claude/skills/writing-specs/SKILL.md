---
name: writing-specs
description: Use when a request changes how the app behaves and specs/<feature>/spec.md does not cover it yet, when the user answers a spec question or changes a requirement, or when a screen or element identifier (testTag, accessibilityIdentifier) must be added to or looked up in specs/app/screens.md.
---

# 사양과 화면 식별자 쓰기

## 핵심

| 정본 | 담는 것 | 단위 |
|---|---|---|
| `specs/<기능>/spec.md` | 무엇이 어떻게 보여야 하는가(FR) | 기능 |
| `specs/app/screens.md` | 화면 ID 와 요소 식별자 | 앱 전체에 하나 |

- 한 가지는 한 곳에만 적는다. 사양과 task 는 화면 ID 와 FR 번호로 가리키고 내용을 복사하지 않는다.
- **모르는 것을 추측으로 채우지 않는다.** `[확인 필요: …]` 로 남기고 사용자에게 묻는다. 개수 제한은 없다.
- 구현 방법(파일, 구조, 라이브러리)은 적지 않는다.

## 순서

1. 같은 기능의 `specs/` 가 있는지 본다. 있으면 새로 만들지 않고 고친다.
2. 이 폴더의 `spec-template.md` 로 `specs/<기능>/spec.md` 를 쓴다. 사용자가 말한 것과 준 자료만 근거로 한다.
3. 쓰는 화면을 `specs/app/screens.md` 에서 찾고, 없으면 등록한다(아래).
4. `[확인 필요]` 를 하나씩 묻는다. 결과를 크게 바꾸는 것부터 묻고, 보기와 추천안, 이유를 함께 준다. 앞 답에 따라 다음 질문이 달라질 수 있다.
5. 답을 받을 때마다 FR 을 고치고 표시를 지운 뒤 "질문과 답"에 남긴다.
6. `defining-user-tasks` 로 task 를 쓴다. 답을 기다리는 FR 의 task 는 `hold` 한다. 표시가 남은 FR 을 쓰는 task 는 `start` 가 거부한다.

나중에 동작이 바뀌면 `spec.md` 를 먼저 고치고 task 를 맞춘다. FR 번호는 바꾸거나 다시 쓰지 않는다.

## 화면 등록

등록 전에 기존 목록의 "들어가는 길"과 "구분되는 특징"을 비교한다. 이름만 다르고 같은 화면인지는 스크립트가 알 수 없다. 애매하면 사용자에게 묻는다.

| 상황 | 규칙 | 예 |
|---|---|---|
| 비슷한 화면이 있다 | `detail`, `list` 처럼 흔한 말만 쓰지 않고 기능 이름을 붙인다 | `aDetail`, `bDetail` |
| 같은 화면에 들어가는 길이 여럿이다 | 화면 ID 는 하나. 길을 모두 적는다 | `aDetail` |
| 상태만 다르다(빈 목록, 오류) | 같은 화면의 요소로 나눈다 | `aList:empty` |
| 반복되는 항목 | 순서가 아니라 데이터 ID 를 붙인다 | `aList:item-<id>` |
| 여러 화면에 함께 나온다 | 공통 항목을 하나 만든다 | `nav:home` |

- 화면마다 `<화면>:screen` 을 둔다. 테스트가 어느 화면인지 먼저 확인한다.
- 테스트가 누르거나 확인하는 요소만 적는다.
- T 번호나 요청 이름을 식별자에 넣지 않는다. 요청이 끝나도 화면은 남는다.
- 앱에 이미 식별자가 있으면 그 이름을 쓴다. 리더는 코드를 볼 수 없으므로 앱을 실행해 화면 요소 정보로 확인하거나 워커에게 묻는다. 두 OS 의 이름이 다르면 사용자에게 묻는다.
- 등록한 뒤 `scripts/task.sh screens` 로 검사한다. 이미 쓰는 식별자를 바꾸면 그 이름을 쓰는 테스트와 task 도 함께 고친다.
