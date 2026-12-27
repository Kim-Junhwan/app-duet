# 앱이 갖춰야 할 조건

e2e 는 앱을 목 서버에 붙여 실행하고 화면 요소를 이름으로 찾는다. 그러려면 앱의 **목 빌드**(운영 빌드가 아닌 디버그나 목 전용 구성)가 아래 조건을 갖춰야 한다. 구현 예는 `examples/ios`, `examples/android` 에 있다.

| 조건 | 없으면 |
|---|---|
| 1. 목 서버 주소 | 테스트할 수 없다 |
| 2. 로컬 http 허용 | 테스트할 수 없다 |
| 3. 화면 요소 식별자 | 글자나 좌표로 찾아야 해서 쉽게 깨진다 |
| 4. 로그인 우회 | 로그인이 필요한 화면을 테스트할 수 없다 |

## 1. 목 서버 주소

모든 API 요청을 아래 주소로 보낸다. 실제 서버로 나가는 요청이 남으면 안 된다.

- **iOS:** `UserDefaults.standard.string(forKey: "MockServerURL")`. 값이 없으면 `http://localhost:18080`. 실행 스크립트가 시뮬레이터 전역 설정에 적으므로 앱 데이터를 지워도 남고, 시뮬레이터마다 다른 목 서버를 쓸 수 있다.
- **Android:** `http://localhost:18080` 고정. 실행 스크립트가 `adb reverse` 로 이 포트를 목 서버에 잇는다.

주소를 앱 시작 때 읽어야 한다. 빌드할 때 박아 넣으면 iOS 를 여러 대로 나눠 돌릴 수 없다.

## 2. 로컬 http 허용

- **iOS:** `Info.plist` 의 `NSAppTransportSecurity` → `NSAllowsLocalNetworking` 을 `true` 로 둔다.
- **Android:** 목 빌드의 매니페스트에만 `android:usesCleartextTraffic="true"` 를 둔다.

## 3. 화면 요소 식별자

형식은 `화면:요소` 이고 **두 OS 가 같은 이름**을 쓴다. 테스트 파일 하나를 함께 쓰기 때문이다. 이름은 오케스트레이션 저장소의 `specs/app/screens.md` 에서 정한다. 예: `aScreen:submit`, 목록은 `aList:item-<id>`, 화면 전체는 `aScreen:screen`.

- **SwiftUI:** `.accessibilityIdentifier("aScreen:submit")`
- **SwiftUI 화면 전체:** `.accessibilityElement(children: .contain).accessibilityIdentifier("aScreen:screen")`. `contain` 이 없으면 안쪽 요소의 식별자를 덮어쓴다.
- **UIKit:** `view.accessibilityIdentifier = "aScreen:submit"`
- **Compose:** `Modifier.testTag("aScreen:submit")`. 화면의 가장 바깥에 `Modifier.semantics { testTagsAsResourceId = true }` 가 있어야 밖에서 보인다. 다이얼로그와 바텀시트는 별도 창이라 그 안에도 따로 넣는다.

## 4. 로그인 우회

외부 로그인(소셜 로그인 등)은 목 서버로 흉내 낼 수 없다. 앱이 시작할 때 아래 파일이 있으면 **파일을 지우고** 로그인된 상태로 시작한다. 테스트는 `launch({}, { login: true })` 로 쓴다.

- **iOS:** 앱 데이터의 `Documents/e2e-login`
- **Android:** `filesDir` 의 `e2e-login`. 실행 스크립트가 `run-as` 로 만들므로 `debuggable` 빌드여야 한다.

이 코드는 목 빌드에만 넣는다. 운영 빌드에 들어가면 로그인을 건너뛰는 통로가 된다.

## 확인

```bash
e2e/scripts/test-ios.sh example       # 이 저장소의 예제 앱. 환경이 정상인지
e2e/scripts/test-ios.sh <요청>/T<n>    # 연결한 앱
```

결과의 "목 서버가 받은 요청"이 0건이면 1번을 확인한다.
