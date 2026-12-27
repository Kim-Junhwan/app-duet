// 환경 확인용. 예제 앱(examples/)으로 실행 환경이 정상인지 본다. task 테스트가 아니라 T 번호가 없다.
import { test, expect } from '../_common/fixtures.js';

test('목록이 보이고 항목을 누르면 상세가 열린다', async ({ screen, launch, expectRequest, manual }) => {
  await launch();
  await expect(screen.getByTestId('list:screen')).toBeVisible();
  await expect(screen.getByText('첫 번째 항목')).toBeVisible();
  await expect(screen.getByTestId('list:login')).toHaveText('로그인 안 됨');
  await expectRequest({ method: 'GET', path: '/items/1' }, () => screen.getByTestId('list:item-1').tap(), 1);
  await expect(screen.getByTestId('detail:screen')).toBeVisible();
  await expect(screen.getByTestId('list:screen')).toBeHidden();
  await expect(screen.getByTestId('detail:body')).toHaveText('첫 번째 항목의 설명');
  await manual('설명 글자가 파란색이다');
});

test('목록이 비어 있으면 안내가 보인다', async ({ screen, launch }) => {
  await launch({ 'example-list': 'empty' });
  await expect(screen.getByTestId('list:message')).toHaveText('항목이 없습니다');
  await expect(screen.getByText('첫 번째 항목')).toBeHidden();
});

test('서버 오류면 오류 안내가 보인다', async ({ screen, launch }) => {
  await launch({ 'example-list': 'error' });
  await expect(screen.getByTestId('list:message')).toHaveText('불러오지 못했습니다');
});

test('로그인은 다시 띄워도 유지되고 데이터를 지우면 풀린다', async ({ screen, launch }) => {
  const login = screen.getByTestId('list:login');
  await launch({}, { login: true });
  await expect(login).toHaveText('로그인됨');
  await launch({}, { keepData: true });
  await expect(login).toHaveText('로그인됨');
  await launch();
  await expect(login).toHaveText('로그인 안 됨');
});
