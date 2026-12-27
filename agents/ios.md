## iOS

- 목 빌드 구성으로 시뮬레이터에서 확인한다. 실기기에는 설치하지 않는다.
- 앱이 이 워커의 목 서버를 보게 한다: `xcrun simctl spawn <udid> defaults write -g MockServerURL -string "http://localhost:{{PORT}}"`. 이름이 `E2E` 로 시작하는 시뮬레이터는 리더의 것이라 쓰지 않는다.
- 식별자는 `accessibilityIdentifier` 로 붙인다.
