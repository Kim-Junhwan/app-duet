"""Mobilewright 결과(report.json)를 읽는다.

  report.py summary <report.json>   실패한 순간의 화면을 screen/ 에 꺼내고, 사람이 볼 것을 check.json 에 남긴다(task.sh verify 가 읽는다). 통과, 실패와 이유, 사람이 볼 항목. 테스트가 돌지 못했거나 통신 오류뿐이면 종료 코드 2
  report.py failed <report.json>    실패한 테스트 파일의 절대 경로
"""
import base64
import json
import re
import sys
from pathlib import Path

# 앱이 아니라 기기 조작 도구, 목 서버, iOS 서비스 준비에서 난 오류. 앱 실패로 기록하지 않는다
TOOL_ERROR = re.compile(r"^(RpcError|Error: WebSocket|Error: HTTP \d{3}: |Error: iOS 서비스 준비 실패|Error: 목 서버 )|WebSocket connection closed")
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


def save_screens(t, title, folder):
    """실패한 순간의 화면. Mobilewright 는 report.json 안에 넣어 두어 바로 볼 수 없다."""
    name = re.sub(r"[^\w]+", "-", title).strip("-")
    images = [a for a in t["results"][-1].get("attachments", [])
              if a.get("contentType", "").startswith("image/") and (a.get("body") or a.get("path"))]
    for n, a in enumerate(images, 1):
        try:
            data = base64.b64decode(a["body"]) if a.get("body") else Path(a["path"]).read_bytes()
        except (OSError, ValueError):
            continue
        folder.mkdir(exist_ok=True)
        out = folder / ("%s-실패%s.png" % (name, "" if n == 1 else "-%d" % n))
        out.write_bytes(data)
        yield "%s/%s" % (folder.name, out.name)


def load_logs(folder):
    """logs.py 가 모은 테스트별 기록. {(파일, 제목): [시도마다 하나]}"""
    out = {}
    try:
        for t in json.loads((folder / "logs.json").read_text(encoding="utf-8")):
            out.setdefault((t["file"], t["title"]), []).append(t)
    except (OSError, ValueError):
        pass
    return out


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
    logs = load_logs(path.parent)
    # 앱이 크래시하면 기기 통신도 끊길 수 있다. 그때는 환경 오류가 아니라 앱 실패다
    broken = [t for f, title, t in found if t["status"] == "unexpected" and tool_error(t)
              and not any(x["crashes"] for x in logs.get((str(f), title), []))]
    shown = [(names[k], n - (len(broken) if k == "unexpected" else 0)) for k, n in count.items()] + [("환경 오류", len(broken))]
    check = ["건너뛴 테스트: " + title for _, title, t in found if t["status"] == "skipped"]
    print("테스트 %d개: %s" % (len(found), ", ".join("%s %d" % x for x in shown if x[1]) or "없음"))
    for f, title, t in found:
        seconds = sum(r.get("duration", 0) for r in t["results"]) / 1000
        print("- [%s] %s (%s, %.0f초)" % ("환경 오류" if t in broken else names[t["status"]], title, f.name, seconds))
        if t["status"] == "unexpected" and t["results"]:
            for e in t["results"][-1].get("errors", [])[:2]:
                for line in first_lines(e, 5):
                    print("    " + line)
            for image in save_screens(t, title, path.parent / "screen"):
                print("    실패한 화면: " + image)
        tries = logs.get((str(f), title), [])
        for x in tries:
            for c in x["crashes"]:
                if t["status"] == "expected":
                    check.append("통과했지만 앱 문제: " + c)
                print("    %s%s: %s" % ("앱 멈춤" if c.startswith("응답 없음") else "앱 크래시", "(테스트는 통과했지만 확인이 필요합니다)" if t["status"] == "expected" else "", c))
            if x["gone"] and not x["crashes"]:
                print("    앱이 스스로 꺼졌습니다. 크래시 보고서는 찾지 못했습니다.")
                if t["status"] == "expected":
                    check.append("통과했지만 앱이 스스로 꺼짐: " + title)
        if t["status"] == "unexpected" and tries and tries[-1]["tail"]:
            print("    마지막 기록:")
            for line in tries[-1]["tail"]:
                print("      " + line)
        for a in t.get("annotations", []):
            if a["type"] == "ios-services":
                print("    켠 iOS 서비스: " + a["description"])
            if a["type"] == "manual":
                print("    눈으로 확인: " + a["description"])
                check.append("눈으로 확인: " + a["description"])
    (path.parent / "check.json").write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    for e in data.get("errors", []):
        print("실행 오류: " + " / ".join(first_lines(e, 3)))
    if broken:
        print("환경 오류는 앱이 아니라 기기 조작 도구, 목 서버, iOS 서비스 준비의 문제입니다. 앱 판정으로 기록하지 말고 다시 실행하세요.")
    # 진짜 실패가 하나라도 있으면 실패로 끝낸다
    if not found or data.get("errors") or (broken and len(broken) == count["unexpected"]):
        sys.exit(2)


main()
