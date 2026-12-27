// 값은 모두 실행 스크립트(e2e/scripts/test-*.sh)가 환경변수로 넘긴다.
import { defineConfig } from 'mobilewright';
import { SafeMobilecliDriver } from './_common/driver.js';

process.env.MOBILEWRIGHT_DISABLE_TELEMETRY = '1';
process.env.DO_NOT_TRACK = '1';

const { PLATFORM, DEVICE_ID, APP_ID, MOBILECLI_PORT, E2E_OUTPUT_DIR } = process.env;
// 기기를 지정하지 않으면 Mobilewright 는 연결된 아무 기기(개인 실기기 포함)나 고른다.
if (!PLATFORM || !DEVICE_ID || !APP_ID || !MOBILECLI_PORT || !E2E_OUTPUT_DIR) {
  throw new Error('직접 실행하지 않습니다. e2e/scripts/test-ios.sh 또는 test-android.sh 를 쓰세요.');
}

export default defineConfig({
  platform: PLATFORM as 'ios' | 'android',
  // 두 OS 가 같은 mobilecli 포트를 쓰면 먼저 끝난 쪽이 다른 쪽의 연결을 끊는다. 포트는 실행마다 다르다.
  driver: new SafeMobilecliDriver({ url: `ws://localhost:${MOBILECLI_PORT}/ws` }),
  deviceId: DEVICE_ID,
  bundleId: APP_ID,
  autoAppLaunch: false,
  testDir: '.',
  testMatch: '**/*.test.ts',
  outputDir: `${E2E_OUTPUT_DIR}/test-results`,
  timeout: 240_000,
  retries: Number(process.env.RETRY ?? 0),
  workers: 1,
  viewTree: 'on-failure',
  reporter: [
    ['list'],
    ['./_common/events-reporter.ts'],
    ['json', { outputFile: `${E2E_OUTPUT_DIR}/report.json` }],
    ['junit', { outputFile: `${E2E_OUTPUT_DIR}/report.xml` }],
  ],
  expect: { timeout: 17_000 },
  use: { actionTimeout: 17_000, screenshot: 'only-on-failure' },
});
