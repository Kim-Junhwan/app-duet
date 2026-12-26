# 예제 앱

앱 저장소를 연결하기 전에 e2e 환경이 정상인지 확인하는 작은 앱이다. `docs/app-requirements.md` 의 조건을 구현한 참고 예제이기도 하다.

```bash
e2e/scripts/test-ios.sh example
e2e/scripts/test-android.sh example
```

- 화면은 목록과 상세 두 개다. 두 OS 의 문구와 식별자가 같고, 테스트는 `e2e/example/example.test.ts` 하나를 함께 쓴다.
- 목 응답은 `wiremock/` 에 있고 `mock-server/` 의 정본과 섞이지 않는다.
- 실제 기능 개발에는 쓰지 않는다.
- 실행 뒤 `mobilecli daemon` 이 남는 것은 정상이다. 여러 실행이 함께 쓴다. 끄기: `e2e/node_modules/.bin/mobilecli daemon stop`
