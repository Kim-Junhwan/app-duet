// 앱을 띄운 직후처럼 화면 요소가 하나도 없으면 mobilecli 응답에 elements 가 없고, 드라이버(1.1.0)는 TypeError 를 던져
// 대기 시간이 남아도 바로 실패한다. 빈 화면으로 돌려줘 계속 기다리게 한다. 드라이버가 고쳐지면 지운다.
import { MobilecliDriver } from '@mobilewright/driver-mobilecli';

export class SafeMobilecliDriver extends MobilecliDriver {
  override async getViewHierarchy(): ReturnType<MobilecliDriver['getViewHierarchy']> {
    try {
      return await super.getViewHierarchy();
    } catch (e) {
      if (e instanceof TypeError && e.message.includes("reading 'map'")) return [];
      throw e;
    }
  }
}
