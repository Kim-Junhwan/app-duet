## iOS

- 목 빌드 구성으로 시뮬레이터에서 확인한다. 실기기에는 설치하지 않는다.
- 앱이 이 워커의 목 서버를 보게 한다: `xcrun simctl spawn <udid> defaults write -g MockServerURL -string "http://localhost:{{PORT}}"`.
- 시뮬레이터는 이름이 `Worker iOS` 인 것만 쓴다. 없으면 `xcrun simctl create "Worker iOS" "iPhone 17"` 로 만들고, 확인이 끝나면 끈다(지우지는 않는다). 켜져 있더라도 다른 시뮬레이터는 쓰지 않는다. 사용자나 리더(`E2E …`)의 것이다.
- 메모리를 줄이기 위해 백그라운드 서비스를 끄고 쓴다. 시뮬레이터를 쓰기 전에 한 번 실행한다(필요하면 켜고 다시 부팅한다): `{{SERVICES}} prepare <udid>`. task 의 전제에 `iOS 서비스: push` 처럼 적혀 있으면 이름을 뒤에 붙인다: `… prepare <udid> push`.
- 푸시, 사진, 연락처 같은 시스템 기능이 안 되면 코드를 고치기 전에 `… prepare <udid> --all` 로 모두 켜고 다시 본다. 켰을 때만 되면 필요한 서비스가 전제에 빠진 것이니 보고에 적는다.
- 식별자는 `accessibilityIdentifier` 로 붙인다.
