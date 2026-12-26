// 프로젝트마다 채우는 곳. 앱을 띄운 직후 항상 해야 하는 조작을 여기에 둔다.
// 예: 첫 실행 안내 닫기, 알림 권한 팝업 허용. 기대 결과를 확인하는 expect 는 넣지 않는다.
import type { Screen } from '@mobilewright/core';
import type { Os } from './device.js';

export async function afterLaunch(_screen: Screen, _os: Os): Promise<void> {}
