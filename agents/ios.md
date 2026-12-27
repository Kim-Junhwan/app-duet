## iOS

- 목 빌드 구성으로 시뮬레이터에서 확인한다. 실기기에는 설치하지 않는다.
- 앱이 이 워커의 목 서버를 보게 한다: `xcrun simctl spawn <udid> defaults write -g MockServerURL -string "http://localhost:{{PORT}}"`.
- 시뮬레이터는 이름이 `Worker iOS` 인 것만 쓴다. 없으면 `xcrun simctl create "Worker iOS" "iPhone 17"` 로 만들고, 확인이 끝나면 끈다(지우지는 않는다). 켜져 있더라도 다른 시뮬레이터는 쓰지 않는다. 사용자나 리더(`E2E …`)의 것이다.
- 식별자는 `accessibilityIdentifier` 로 붙인다.
