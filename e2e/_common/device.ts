// Mobilewright 에 없는 기기 조작(앱 데이터 삭제, 권한, 로그인 표시)을 simctl 과 adb 로 한다.
import { execFile } from 'node:child_process';
import { mkdir, readdir, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

export type Os = 'ios' | 'android';
/** 이름과 실제 서비스는 ios-services.json 에 있다. */
export type IosService = keyof typeof import('./ios-services.json', { with: { type: 'json' } })['features'];

/** 목 빌드가 시작할 때 이 파일이 있으면 지우고 로그인된 상태로 시작한다(docs/app-requirements.md). */
const LOGIN_MARKER = 'e2e-login';

const run = async (cmd: string, ...args: string[]) => (await promisify(execFile)(cmd, args, { maxBuffer: 16 * 1024 * 1024 })).stdout;
const simctl = (...args: string[]) => run('xcrun', 'simctl', ...args);
// mobilecli 는 에뮬레이터를 AVD 이름으로, adb 는 시리얼로 부른다.
const adb = (...args: string[]) => run('adb', '-s', process.env.ANDROID_SERIAL!, ...args);
const list = (dir: string) => readdir(dir).catch(() => [] as string[]);

const SERVICES = fileURLToPath(new URL('../scripts/ios_services.py', import.meta.url));
const iosServices = (...args: string[]) =>
  run('python3', '-I', SERVICES, ...args).catch((e) => {
    // report.py 가 이 문구를 보고 앱 실패가 아니라 환경 오류로 적는다
    throw new Error(`iOS 서비스 준비 실패: ${String(e.stderr || e.message).trim()}`);
  });

/** 재부팅 없이 켜고, 꺼져 있다가 새로 켠 것만 돌려준다. */
export async function enableServices(udid: string, names: IosService[]): Promise<string[]> {
  return JSON.parse(await iosServices('on', udid, ...names));
}

export async function disableServices(udid: string, labels: string[]): Promise<void> {
  if (labels.length) await iosServices('off', udid, ...labels);
}

/** 앱이 떠 있는지. 테스트가 끄지 않았는데 꺼졌으면 크래시다. */
export async function isRunning(os: Os, udid: string, app: string): Promise<boolean> {
  if (os === 'android') return (await adb('shell', 'pidof', app).catch(() => '')).trim() !== '';
  return (await simctl('spawn', udid, 'launchctl', 'list')).split('\n').some((l) => /^\d/.test(l) && l.includes(`UIKitApplication:${app}[`));
}

/** 앱을 끄고 데이터를 지운 뒤 권한을 허용한다. 앱은 띄우지 않는다. */
export async function prepareApp(os: Os, udid: string, app: string, login: boolean): Promise<void> {
  if (os === 'ios') await prepareIos(udid, app, login);
  else await prepareAndroid(app, login);
}

async function prepareAndroid(app: string, login: boolean): Promise<void> {
  await adb('shell', 'pm', 'clear', app);
  const dump = await adb('shell', 'dumpsys', 'package', app);
  const section = dump.split('requested permissions:')[1]?.split(/install permissions:|runtime permissions:|User \d+:/)[0] ?? '';
  const permissions = section.split('\n').map((l) => l.trim().split(':')[0]).filter((p) => /^[a-z]+(\.\w+)+$/i.test(p));
  // 런타임 권한이 아닌 것은 grant 가 실패하므로 무시한다.
  if (permissions.length) await adb('shell', permissions.map((p) => `pm grant ${app} ${p} >/dev/null 2>&1`).join('; ') + '; true');
  if (login) await adb('shell', `run-as ${app} sh -c 'mkdir -p files && touch files/${LOGIN_MARKER}'`);
}

// mobilecli 의 clearData 는 설정 데몬(cfprefsd)을 죽여 화면 읽기가 깨지고, 재설치를 반복하면 시뮬레이터가 설정을 저장하지 못한다.
// 그래서 설정은 defaults 로 지우고(데몬 캐시까지 비워진다) 나머지 파일을 직접 지운다. 키체인은 남는다.
async function prepareIos(udid: string, app: string, login: boolean): Promise<void> {
  await simctl('terminate', udid, app).catch(() => '');
  // 끝나는 중인 앱이 설정을 다시 쓰지 않게 프로세스가 사라질 때까지 기다린다.
  for (let i = 0; i < 50; i++) {
    if (!(await simctl('spawn', udid, 'launchctl', 'list')).includes(`UIKitApplication:${app}[`)) break;
    await new Promise((r) => setTimeout(r, 100));
  }
  const data = (await simctl('get_app_container', udid, app, 'data')).trim();
  // 출력은 '<그룹 ID>\t<경로>' 줄이다. 그룹이 없으면 비어 있다.
  const groups = (await simctl('get_app_container', udid, app, 'groups').catch(() => ''))
    .split('\n').map((l) => l.split('\t')[1]?.trim()).filter((p): p is string => !!p);
  await Promise.all([data, ...groups].map(async (root) => {
    const prefs = join(root, 'Library', 'Preferences');
    await Promise.all((await list(prefs)).filter((n) => n.endsWith('.plist')).map(async (n) => {
      await simctl('spawn', udid, 'defaults', 'delete', join(prefs, n.slice(0, -'.plist'.length))).catch(() => '');
      await rm(join(prefs, n), { force: true });
    }));
    for (const n of await list(root)) {
      if (n !== 'Library' && !n.startsWith('.')) await rm(join(root, n), { recursive: true, force: true });
    }
    for (const n of await list(join(root, 'Library'))) {
      if (n !== 'Preferences') await rm(join(root, 'Library', n), { recursive: true, force: true });
    }
  }));
  await simctl('privacy', udid, 'grant', 'all', app);
  // iOS 27.3 에서는 all 이 아래 권한을 허용하지 않아 하나씩 다시 허용한다
  for (const p of ['calendar', 'contacts', 'photos', 'reminders']) await simctl('privacy', udid, 'grant', p, app).catch(() => '');
  if (login) {
    await mkdir(join(data, 'Documents'), { recursive: true });
    await writeFile(join(data, 'Documents', LOGIN_MARKER), '');
  }
}
