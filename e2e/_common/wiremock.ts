// 목 서버(WireMock) 관리 API.

export interface RequestQuery {
  /** 기본 ANY */
  method?: string;
  /** 쿼리를 뺀 경로. 정규식이면 전체가 맞아야 한다. */
  path: string | RegExp;
  /** 본문 JSON 에 이 값이 들어 있는 요청만 센다. */
  body?: Record<string, unknown>;
}

export class WireMock {
  constructor(private readonly adminUrl: string) {}

  private async call(method: string, path: string, body?: unknown): Promise<Response> {
    const res = await fetch(this.adminUrl + path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`목 서버 ${method} ${path} 실패(${res.status}): ${await res.text()}`);
    return res;
  }

  /** 모든 시나리오를 처음 상태로 되돌린다. */
  async reset(): Promise<void> {
    await this.call('POST', '/scenarios/reset');
  }

  /** 시나리오 상태를 바꾼다. 매핑에 없는 시나리오나 상태면 실패한다. */
  async set(scenario: string, state: string): Promise<void> {
    // Started 는 본문 없이 보내야 한다(WireMock 이 본문으로 준 Started 를 거부하는 경우가 있다).
    await this.call('PUT', `/scenarios/${encodeURIComponent(scenario)}/state`, state === 'Started' ? undefined : { state });
  }

  /** 지금까지 받은 요청 수. */
  async count(q: RequestQuery): Promise<number> {
    const res = await this.call('POST', '/requests/count', {
      method: q.method ?? 'ANY',
      ...(typeof q.path === 'string' ? { urlPath: q.path } : { urlPathPattern: q.path.source }),
      ...(q.body && { bodyPatterns: [{ equalToJson: JSON.stringify(q.body), ignoreExtraElements: true }] }),
    });
    return ((await res.json()) as { count: number }).count;
  }
}
