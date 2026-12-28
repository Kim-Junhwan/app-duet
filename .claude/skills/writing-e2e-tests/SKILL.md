---
name: writing-e2e-tests
description: Use when writing or changing an e2e test under e2e/ for a task — before starting workers on a T, when a test needs a mock server state or an iOS system service (push, photos, contacts), when a run stops because a scenario or service name does not exist, or when a test fails for reasons other than the app.
---

# e2e 테스트 쓰기

task 하나는 `e2e/<요청>/T<n>.test.ts` 하나이고 두 OS 가 같은 파일을 실행한다. 워커를 시작하기 전에 쓴다.
목 서버를 띄우고 내리기, 빌드, 설치, 기기 준비는 실행 스크립트가 한다. 테스트에는 **어떤 상태에서 무엇을 하면 무엇이 보이는지**만 쓴다.

## 순서

1. **task 를 읽는다**: `scenarios/<요청>.md` 의 전제, 입력, 기대 결과, 화면. 기대 결과가 `미정`이면 쓰지 않고 사용자에게 묻는다.
2. **목 응답을 갖춘다**: 전제의 서버 응답마다 시나리오와 상태가 있는지 본다. 없으면 `managing-mock-server` 스킬로 추가하고 `curl` 로 확인한다. 이미 있는 이름을 쓰고 비슷한 것을 새로 만들지 않는다.
3. **iOS 서비스를 정한다**: 아래 표. 필요하면 task 의 전제에도 `iOS 서비스: push` 처럼 적는다. 워커가 그것을 보고 자기 시뮬레이터에서 켠다.
4. **식별자를 확인한다**: `specs/app/screens.md` 에 있는 것만 쓴다. 없으면 `writing-specs` 스킬로 먼저 정한다.
5. **테스트를 쓴다**: 아래 양식.
6. **이름과 타입을 검사한다**: `node e2e/scripts/check-tests.mjs mock-server/wiremock e2e/<요청>/T<n>.test.ts` 와 `npm --prefix e2e run typecheck`. 실행 스크립트도 빌드하기 전에 이름을 다시 검사한다.
7. **실행한다**: 이미 있는 동작이면 두 OS 에서 돌려 본다. 아직 구현하지 않은 동작은 실패하는 것이 정상이고, 구현 뒤 `scripts/task.sh verify T<n>` 으로 판정한다.

## 양식

```ts
import { test, expect } from '../_common/fixtures.js';

test.use({ services: ['photos'] });   // 필요할 때만. 없으면 이 줄을 쓰지 않는다

test('A 목록이 비어 있으면 안내가 보인다', async ({ screen, launch }) => {
  await launch({ 'a-list': 'empty' });                              // 전제
  await expect(screen.getByTestId('aList:screen')).toBeVisible();   // 화면 확인
  await expect(screen.getByTestId('aList:message')).toHaveText('항목이 없습니다');
});
```

| 하고 싶은 것 | 쓰는 것 |
|---|---|
| 서버 응답 정하기 | `launch({ '<시나리오>': '<상태>' })`. 적지 않은 시나리오는 처음 상태다. 이름은 변수로 만들지 않는다(미리 검사할 수 없다) |
| 로그인된 상태로 시작 | `launch({}, { login: true })` |
| 앱을 껐다 켜도 남는지 | `launch({}, { keepData: true })` |
| 실행 중에 응답 바꾸기 | `mock.set('<시나리오>', '<상태>')` |
| 요청이 나갔는지, 안 나갔는지 | `expectRequest({ method, path }, 동작, 횟수)` |
| 코드로 볼 수 없는 결과(색, 모양) | `manual('…')` |

그 밖의 규칙(요소 고르는 순서, `sleep` 금지, OS 분기)은 `CLAUDE.md` 의 e2e 절을 따른다.

## iOS 서비스

메모리를 줄이려고 전용 시뮬레이터의 백그라운드 서비스를 모두 꺼 둔다. 테스트에 적은 것만 그 테스트 동안 켜진다. Android 는 무시한다.

| 화면이 쓰는 것 | 이름 |
|---|---|
| 푸시 알림 | `push` |
| 유니버설 링크 | `universal-links` |
| 인앱 결제 / Apple Pay, 지갑 | `storekit` / `wallet` |
| 사진 / 연락처 / 캘린더 / 미리 알림 | `photos` / `contacts` / `calendar` / `reminders` |
| 파일 선택 화면의 최근 항목 | `files-recents` |
| 위젯, 라이브 액티비티 / 단축어 | `widgets` / `app-intents` |
| Apple 로그인 / iCloud | `apple-sign-in` / `icloud` |

전체 목록은 `e2e/_common/ios-services.json`. 일반 화면, 네트워크, 웹뷰만 쓰는 테스트에는 적지 않는다.
어떤 서비스가 필요한지 모르겠으면 `--all-services` 로 돌려 본다. 그때만 통과하면 서비스가 빠진 것이다.
목록에 없는 기능이면 `features` 에 이름과 서비스를 추가하고, 끄지 말아야 할 서비스면 `off` 에서 뺀다.

## 앱 말고 다른 이유로 실패할 때

| 보이는 것 | 할 일 |
|---|---|
| `테스트에 적은 이름이 맞지 않아 빌드하지 않았습니다` | 오타면 테스트를 고친다. 목 응답이 없으면 2번부터 |
| `변수로 적어 미리 확인하지 못했습니다` | 이름을 글자로 직접 적는다 |
| `매칭 안 된 요청` | 앱이 부른 주소가 사양과 같으면 목 응답을 추가한다 |
| `꺼진 iOS 서비스` 안내가 있고 시스템 기능을 쓰는 화면이다 | `--all-services` 로 다시 돌린다. 통과하면 `services` 에 적고, 그래도 실패하면 앱 문제다 |

테스트를 고치면 두 OS 모두 다시 실행한다.
