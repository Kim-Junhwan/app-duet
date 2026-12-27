// 테스트의 시작, 단계, 실패를 시각과 함께 events.jsonl 로 남긴다. scripts/logs.py 가 앱 로그, 통신과 합쳐 timeline.log 를 만든다.
import { appendFileSync, readFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import type { Reporter, TestCase, TestResult, TestStep } from '@playwright/test/reporter';

const FILE = join(process.env.E2E_OUTPUT_DIR!, 'events.jsonl');
const ANSI = /\x1b\[[0-9;]*m/g;
const firstLine = (s = '') => s.replace(ANSI, '').split('\n').find((l) => l.trim())?.trim() ?? '';

/** 테스트 파일에서 부른 단계는 이름(expect.toHaveText())보다 그 줄이 알아보기 쉽다. */
function describe(step: TestStep): string {
  const { file, line } = step.location ?? {};
  if (!file?.endsWith('.test.ts') || !line) return step.title;
  const source = readFileSync(file, 'utf8').split('\n')[line - 1]?.trim().replace(/^await /, '').replace(/;$/, '');
  return source ? `${source} (${basename(file)}:${line})` : step.title;
}

export default class EventsReporter implements Reporter {
  private write(at: number, kind: string, test: TestCase, text: string) {
    appendFileSync(FILE, JSON.stringify({ at, kind, file: test.location.file, title: test.title, text }) + '\n');
  }

  onTestBegin(test: TestCase, result: TestResult) {
    this.write(result.startTime.getTime(), 'begin', test, result.retry ? `재시도 ${result.retry}` : '');
  }

  onStepBegin(test: TestCase, _: TestResult, step: TestStep) {
    if (step.category === 'test.step' || step.category === 'expect') this.write(step.startTime.getTime(), 'step', test, describe(step));
  }

  onTestEnd(test: TestCase, result: TestResult) {
    const end = result.startTime.getTime() + result.duration;
    // 앱이 스스로 꺼진 것은 fixtures.ts 가 남긴다
    for (const a of result.annotations) if (a.type === 'app-gone') this.write(Number(a.description), 'gone', test, '앱이 꺼져 있다');
    for (const e of result.errors) this.write(end, 'fail', test, firstLine(e.message));
    this.write(end, 'end', test, result.status);
  }
}
