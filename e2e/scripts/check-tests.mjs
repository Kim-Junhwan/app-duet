// 테스트에 적은 목 서버 상태와 iOS 서비스 이름이 실제로 있는지 본다. 앱을 빌드하기 전에 lib.sh 가 부른다.
// 사용: node check-tests.mjs <목 서버 폴더> <테스트 파일이나 폴더>...
// 부팅할 때부터 켜 둘 서비스(ios-services.json 의 atBoot)가 테스트에 있으면 'boot: <이름>' 줄을 낸다. 켜자마자 앱을 띄우면 준비되기 전이라 가끔 실패하는 것들이다.
// 없는 이름이 있으면 종료 코드 1. 변수로 적어 읽을 수 없는 것은 알리기만 한다.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const E2E = join(dirname(fileURLToPath(import.meta.url)), '..');
const [mockRoot, ...targets] = process.argv.slice(2);
const errors = [];
const notes = [];
const walk = (path) => (statSync(path).isDirectory()
  ? readdirSync(path).filter((n) => n !== 'node_modules').flatMap((n) => walk(join(path, n))) : [path]);

// 시나리오별로 있는 상태
const scenarios = new Map();
for (const file of walk(join(mockRoot, 'mappings')).filter((f) => f.endsWith('.json'))) {
  let data;
  try {
    data = JSON.parse(readFileSync(file, 'utf8'));
  } catch (e) {
    errors.push(`목 응답 파일을 읽을 수 없습니다: ${relative(mockRoot, file)} (${e.message})`);
    continue;
  }
  for (const m of data.mappings ?? [data]) {
    if (!m.scenarioName) continue;
    const states = scenarios.get(m.scenarioName) ?? new Set(['Started']);
    for (const s of [m.requiredScenarioState, m.newScenarioState]) if (s) states.add(s);
    scenarios.set(m.scenarioName, states);
  }
}
const catalog = JSON.parse(readFileSync(join(E2E, '_common', 'ios-services.json'), 'utf8'));
const services = Object.keys(catalog.features);
const boot = new Set();

const text = (node) => (node && ts.isStringLiteralLike(node) ? node.text : undefined);
const unwrap = (node) => {
  while (node && (ts.isAsExpression(node) || ts.isSatisfiesExpression(node) || ts.isParenthesizedExpression(node))) node = node.expression;
  return node;
};

function checkFile(file) {
  const source = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true);
  const at = (node) => `${relative(E2E, file)}:${source.getLineAndCharacterOfPosition(node.getStart()).line + 1}`;
  const unread = (node, what) => notes.push(`${at(node)} ${what} 이름을 변수로 적어 미리 확인하지 못했습니다.`);

  const checkState = (node, scenario, state) => {
    if (scenario === undefined || state === undefined) return unread(node, '목 서버 상태');
    const states = scenarios.get(scenario);
    if (!states) errors.push(`${at(node)} 목 서버에 '${scenario}' 시나리오가 없습니다(있는 것: ${[...scenarios.keys()].join(', ') || '없음'}).`);
    else if (!states.has(state)) errors.push(`${at(node)} '${scenario}' 에 '${state}' 상태가 없습니다(있는 것: ${[...states].join(', ')}).`);
  };
  const checkServices = (node) => {
    const list = unwrap(node);
    if (!list || !ts.isArrayLiteralExpression(list)) return unread(node, 'services');
    for (const item of list.elements) {
      const name = text(item);
      if (name === undefined) unread(item, 'services');
      else if (!services.includes(name)) errors.push(`${at(item)} '${name}' 서비스가 없습니다(있는 것: ${services.join(', ')}).`);
      else if (catalog.atBoot.includes(name)) boot.add(name);
    }
  };

  const visit = (node) => {
    if (ts.isCallExpression(node)) {
      const callee = node.expression.getText(source);
      const first = unwrap(node.arguments[0]);
      if (callee === 'launch' && first) {
        if (!ts.isObjectLiteralExpression(first)) unread(first, '목 서버 상태');
        else for (const p of first.properties) {
          const named = ts.isPropertyAssignment(p) && !ts.isComputedPropertyName(p.name);
          checkState(p, named ? p.name.text : undefined, named ? text(unwrap(p.initializer)) : undefined);
        }
      } else if (callee === 'mock.set') checkState(node, text(first), text(unwrap(node.arguments[1])));
      else if (callee === 'test.use' && first && ts.isObjectLiteralExpression(first)) {
        for (const p of first.properties) if (p.name?.getText(source) === 'services') checkServices(p.initializer ?? p);
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
}

// 테스트가 함께 쓰는 같은 폴더의 .ts 도 본다
const files = new Set();
for (const f of targets.flatMap(walk).filter((n) => n.endsWith('.test.ts'))) {
  files.add(f);
  for (const n of readdirSync(dirname(f))) if (n.endsWith('.ts') && !n.endsWith('.test.ts')) files.add(join(dirname(f), n));
}
for (const f of files) checkFile(f);

if (errors.length) {
  console.log(`테스트에 적은 이름이 맞지 않아 빌드하지 않았습니다.\n  ${errors.join('\n  ')}`);
  process.exitCode = 1;
} else {
  for (const n of notes) console.log(n);
  for (const b of boot) console.log(`boot: ${b}`);
}
