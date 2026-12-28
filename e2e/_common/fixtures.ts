// 모든 테스트는 여기서 test 와 expect 를 가져온다.
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { test as base, expect } from '@mobilewright/test';
import { afterLaunch } from './app.js';
import { disableServices, enableServices, isRunning, prepareApp, type IosService, type Os } from './device.js';
import { WireMock, type RequestQuery } from './wiremock.js';

const APP_ID = process.env.APP_ID!;

export type LaunchOptions = {
  /** 로그인된 상태로 시작한다. 목 빌드가 로그인 표시 파일을 지원해야 한다. */
  login?: boolean;
  /** 앱 데이터를 지우지 않고 다시 띄운다. 저장된 값이 유지되는지 볼 때 쓴다. */
  keepData?: boolean;
};

type Fixtures = {
  /** 이 테스트에 필요한 iOS 서비스. 기본은 모두 꺼져 있다. 파일이나 describe 맨 위에 쓴다: test.use({ services: ['push'] }). Android 는 무시한다. */
  services: IosService[];
  iosServices: void;
  os: Os;
  mock: WireMock;
  /** 전제를 만든다: 목 시나리오 상태를 맞추고 앱을 새로 띄운다. 예: launch({ 'a-list': 'empty' }) */
  launch: (states?: Record<string, string>, options?: LaunchOptions) => Promise<void>;
  /** 화면을 결과 폴더의 screen/<이름>.png 로 남긴다. */
  shot: (name: string) => Promise<void>;
  /** 코드로 확인할 수 없는 기대 결과. 지금 화면을 찍고 리더가 볼 항목으로 남긴다. */
  manual: (expected: string) => Promise<void>;
  /** action 때문에 요청이 나갔는지(times 회, 기본 1회 이상) 확인한다. "반응 없음"은 times 0. */
  expectRequest: (query: RequestQuery, action: () => Promise<void>, times?: number) => Promise<void>;
};

export const test = base.extend<Fixtures>({
  os: async ({}, use) => use(process.env.PLATFORM as Os),

  services: [[], { option: true }],

  iosServices: [
    async ({ os, services }, use, testInfo) => {
      if (os !== 'ios' || !services.length) return use();
      const udid = process.env.DEVICE_ID!;
      const started = await enableServices(udid, services);
      testInfo.annotations.push({ type: 'ios-services', description: services.join(', ') });
      await use();
      await disableServices(udid, started);
    },
    { auto: true },
  ],

  mock: [
    async ({}, use) => {
      const mock = new WireMock(process.env.MOCK_ADMIN_URL!);
      await mock.reset();
      await use(mock);
    },
    { auto: true },
  ],

  launch: async ({ os, mock, device, screen }, use, testInfo) => {
    let launched = false;
    // 확인하지 못한 것(기기 통신 오류)은 꺼진 것으로 보지 않는다
    const noteIfGone = async () => {
      if (launched && !(await isRunning(os, device.id, APP_ID).catch(() => true))) {
        testInfo.annotations.push({ type: 'app-gone', description: String(Date.now()) });
      }
    };
    await use((states = {}, { login = false, keepData = false } = {}) =>
      test.step('앱 띄우기', async () => {
        await noteIfGone();
        await mock.reset();
        for (const [scenario, state] of Object.entries(states)) await mock.set(scenario, state);
        if (keepData) await device.terminateApp(APP_ID).catch(() => undefined);
        else await prepareApp(os, device.id, APP_ID, login);
        await device.launchApp(APP_ID);
        launched = true;
        await afterLaunch(screen, os);
      }));
    await noteIfGone();
  },

  shot: async ({ screen }, use) => {
    await use(async (name) => {
      const dir = join(process.env.E2E_OUTPUT_DIR!, 'screen');
      await mkdir(dir, { recursive: true });
      await writeFile(join(dir, `${name}.png`), await screen.screenshot());
    });
  },

  manual: async ({ shot }, use, testInfo) => {
    let n = 0;
    await use(async (expected) => {
      const name = `${testInfo.title.replace(/[^\p{L}\p{N}]+/gu, '-')}-manual-${++n}`;
      await shot(name);
      testInfo.annotations.push({ type: 'manual', description: `${expected} (screen/${name}.png)` });
    });
  },

  expectRequest: async ({ mock }, use) => {
    await use(async (query, action, times) => {
      const before = await mock.count(query);
      await action();
      const sent = async () => (await mock.count(query)) - before;
      const what = `${query.method ?? 'ANY'} ${query.path}`;
      if (times === undefined) await expect.poll(sent, { message: `요청이 나가야 한다: ${what}` }).toBeGreaterThan(0);
      else {
        await expect.poll(sent, { message: `요청 횟수: ${what}` }).toBe(times);
        // 기다릴 대상이 없는 "더 나가지 않음"은 짧게 지켜보는 방법뿐이다.
        await new Promise((r) => setTimeout(r, 1_000));
        expect(await sent(), `요청 횟수: ${what}`).toBe(times);
      }
    });
  },
});

export { expect };
