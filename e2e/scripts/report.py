"""Mobilewright 결과(report.json)를 읽는다.

  report.py summary <report.json>   통과, 실패와 이유, 사람이 볼 항목. 테스트가 돌지 못했거나 통신 오류뿐이면 종료 코드 2
  report.py failed <report.json>    실패한 테스트 파일의 절대 경로
"""
import json
import re
import sys
from pathlib import Path

# 앱이 아니라 기기 조작 도구와의 통신이 끊긴 오류. 앱 실패로 기록하지 않는다
TOOL_ERROR = re.compile(r"^(RpcError|Error: WebSocket|Error: HTTP \d{3}: )|WebSocket connection closed")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def tests(data):
    root = Path(data["config"]["rootDir"])

    def walk(suite):
        for sub in suite.get("suites", []):
            yield from walk(sub)
        for spec in suite.get("specs", []):
            for t in spec["tests"]:
                yield root / spec["file"], spec["title"], t

    for suite in data.get("suites", []):
        yield from walk(suite)


def first_lines(error, n):
    lines = [x.rstrip() for x in ANSI.sub("", error.get("message", "")).splitlines() if x.strip()]
    return lines[:n]


def tool_error(t):
    errors = t["results"][-1].get("errors", []) if t["results"] else []
    return any(TOOL_ERROR.search((first_lines(e, 1) or [""])[0]) for e in errors)


def main():
    command, path = sys.argv[1], Path(sys.argv[2])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit("결과 파일이 없습니다. 테스트가 시작하기 전에 멈췄습니다.")
    found = list(tests(data))
    if command == "failed":
        for f in sorted({f for f, _, t in found if t["status"] == "unexpected"}):
            print(f)
        return
    names = {"expected": "통과", "unexpected": "실패", "flaky": "불안정(재시도로 통과)", "skipped": "건너뜀"}
    count = {k: sum(t["status"] == k for _, _, t in found) for k in names}
    broken = [t for _, _, t in found if t["status"] == "unexpected" and tool_error(t)]
    shown = [(names[k], n - (len(broken) if k == "unexpected" else 0)) for k, n in count.items()] + [("환경 오류", len(broken))]
    print("테스트 %d개: %s" % (len(found), ", ".join("%s %d" % x for x in shown if x[1]) or "없음"))
    for f, title, t in found:
        seconds = sum(r.get("duration", 0) for r in t["results"]) / 1000
        print("- [%s] %s (%s, %.0f초)" % ("환경 오류" if t in broken else names[t["status"]], title, f.name, seconds))
        if t["status"] == "unexpected" and t["results"]:
            for e in t["results"][-1].get("errors", [])[:2]:
                for line in first_lines(e, 5):
                    print("    " + line)
        for a in t.get("annotations", []):
            if a["type"] == "manual":
                print("    눈으로 확인: " + a["description"])
    for e in data.get("errors", []):
        print("실행 오류: " + " / ".join(first_lines(e, 3)))
    if broken:
        print("환경 오류는 기기 조작 도구와의 통신 문제입니다. 앱 판정으로 기록하지 말고 다시 실행하세요.")
    # 진짜 실패가 하나라도 있으면 실패로 끝낸다
    if not found or data.get("errors") or (broken and len(broken) == count["unexpected"]):
        sys.exit(2)


main()
