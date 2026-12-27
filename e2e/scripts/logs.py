"""한 실행의 기록을 모아 시간순으로 합친다.

  logs.py <결과 폴더> <ios|android> <앱 ID> <기기 ID> <시작 시각(초)> <목 서버 관리 주소> <실제 서버 목록>

읽는 것: events.jsonl(테스트 단계), app.ndjson(iOS 앱 로그), app.logcat(Android 앱 로그), connections.jsonl(앱이 연결한 주소), 목 서버 요청 기록,
        크래시 보고서(iOS 는 macOS, Android 는 기기의 dropbox)
만드는 것: timeline.log(모두 합친 것), app.log, network.log, crash/, logs.json(report.py 가 읽는다)
실제 서버 목록: 빈칸으로 나눈 도메인이나 IP. 정하지 않았으면 "-"
출력: summary.md 에 넣을 통신 요약. 앱이 실제 서버에 연결했으면 종료 코드 3
시각은 모두 이 Mac 의 시계다.
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import android_logs  # noqa: E402
import netwatch  # noqa: E402

REPORTS = Path.home() / "Library" / "Logs" / "DiagnosticReports"
CRASH_WAIT = 20   # 보고서는 크래시 뒤 몇 초 지나서 생긴다
BODY = 2000       # network.log 에 남길 본문 길이
TAIL = 15         # 실패한 테스트마다 summary.md 에 보일 줄 수
LEVELS = {"Error": "오류", "Fault": "심각"}


def clock(ms):
    return datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S.%f")[:-3]


def one_line(text, n=300):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def json_lines(path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue   # log stream 의 안내 줄, 중단으로 잘린 줄
        if isinstance(data, dict):
            yield data


def ios_logs(run):
    """app.ndjson → app.log. timeline 에는 앱이 직접 남긴 것과 통신 실패만 넣는다. 시스템 오류는 앱과 상관없는 것이 많다."""
    raw, items = run / "app.ndjson", []
    if not raw.is_file():
        return items
    with open(run / "app.log", "w", encoding="utf-8") as out:
        for d in json_lines(raw):
            message = d.get("eventMessage")
            # Xcode 가 디버그 빌드에 넣는 미리보기 준비 로그는 앱의 것이 아니다
            if not message or not d.get("timestamp") or d.get("category") == "PreviewsAgentExecutorLibrary":
                continue
            at = datetime.strptime(d["timestamp"], "%Y-%m-%d %H:%M:%S.%f%z").timestamp() * 1000
            sender = (d.get("senderImagePath") or "").rsplit("/", 1)[-1]
            level = LEVELS.get(d.get("messageType"), "")
            own = ".app/" in (d.get("senderImagePath") or "")
            label = d.get("category") if own else sender
            out.write("%s %s[%s] %s\n" % (clock(at), level + " " if level else "", label, message))
            if own or sender in ("Foundation", "libswiftCore.dylib") or (sender == "CFNetwork" and "finished with error" in message):
                items.append((at, "앱", "%s[%s] %s" % (level + " " if level else "", label, one_line(message))))
    raw.unlink()
    return items


def android_app_logs(run, app, ahead):
    """app.logcat → app.log. (timeline 항목, 읽은 로그)"""
    raw = run / "app.logcat"
    if not raw.is_file():
        return [], []
    found = android_logs.app_log(raw, app, ahead)
    with open(run / "app.log", "w", encoding="utf-8") as out:
        for at, level, tag, text, _, _ in found:
            out.write("%s %s[%s] %s\n" % (clock(at), level, tag, text))
    raw.unlink()
    return [(at, "앱", "%s[%s] %s" % (level, tag, one_line(text))) for at, level, tag, text, _, own in found if own], found


def network(run, admin, since):
    try:
        with urllib.request.urlopen(admin + "/requests", timeout=10) as r:
            found = json.load(r)["requests"]
    except (OSError, ValueError, KeyError):
        print("목 서버의 요청 기록을 읽지 못했습니다.")
        return []
    found = sorted((r for r in found if r["request"]["loggedDate"] >= since), key=lambda r: r["request"]["loggedDate"])
    items, missed = [], []
    with open(run / "network.log", "w", encoding="utf-8") as out:
        for r in found:
            q, a = r["request"], r.get("response") or {}
            m = r.get("stubMapping") or {}
            stub = m.get("name") or (m.get("scenarioName") and "%s=%s" % (m["scenarioName"], m.get("requiredScenarioState", "모든 상태")))
            matched = r.get("wasMatched") and stub != "fallback-undefined"
            line = "%s %s → %s (%s)" % (q["method"], q["url"], a.get("status", "?"), (stub or "이름 없는 매핑") if matched else "매칭 없음")
            out.write("%s %s\n" % (clock(q["loggedDate"]), line))
            for name, body in (("요청", q.get("body")), ("응답", a.get("body"))):
                if body:
                    out.write("    %s: %s\n" % (name, body[:BODY].replace("\n", "\n    ") + ("…" if len(body) > BODY else "")))
            items.append((q["loggedDate"], "통신", line))
            if not matched:
                missed.append("%s %s" % (q["method"], q["url"]))
    print("목 서버가 받은 요청: %d건" % len(found))
    if not found:
        print("경고: 앱이 목 서버를 부르지 않았습니다. 요청이 없는 화면이 아니라면 앱이 다른 서버를 보고 있을 수 있습니다.")
    for line in dict.fromkeys(missed):
        print("매칭 안 된 요청: %s (응답이 정의되지 않았습니다. network.log 참고)" % line)
    return items


def connections(run, servers):
    """목 서버 말고 연결한 곳. (timeline 항목, 실제 서버에 연결했는지)"""
    raw = run / "connections.jsonl"
    rows = list(json_lines(raw))
    if raw.is_file():
        raw.unlink()
    if not rows:
        print("외부 연결: 확인하지 못했습니다(앱의 연결이 하나도 기록되지 않음).")
        return [], False
    hosts = [] if servers == "-" else servers.split()
    found, missing = netwatch.classify(rows, hosts)
    items, real, other = [], {}, {}
    for c in found:
        where = "%s:%d (%s, %s)" % (c["ip"], c["port"], c["proto"], c["who"])
        items.append((c["at"], "연결", ("실제 서버 %s " % c["host"] if c["host"] else "외부 ") + where))
        (real if c["host"] else other).setdefault((c["host"] or "") + " " + where, clock(c["at"]))
    for text, at in real.items():
        print("실제 서버 연결: %s, 처음 본 시각 %s" % (text, at))
    if real:
        print("목 빌드가 운영이나 개발 서버를 불렀습니다. 테스트가 통과했어도 실패입니다.")
    for text, at in list(other.items())[:10]:
        print("외부 연결:%s, 처음 본 시각 %s" % (text, at))
    if len(other) > 10:
        print("외부 연결: 그 밖에 %d곳(timeline.log)" % (len(other) - 10))
    if other:
        print("지도나 푸시 같은 외부 라이브러리일 수 있습니다." + (
            " 실제 서버 목록이 없어 구분하지 못했습니다: scripts/init.sh --set real_servers=<도메인>" if servers == "-" else ""))
    if not found:
        print("외부 연결: 없음. 목 서버에만 연결했습니다.")
    if missing:
        print("주의: 실제 서버 목록의 %s 를 IP 로 바꾸지 못해 비교하지 못했습니다." % ", ".join(missing))
    return items, bool(real)


def ios_crashes(app, device, since):
    """이 실행 동안 이 시뮬레이터에서 난 이 앱의 크래시. [(시각, 설명, 파일 이름, 보고서 원문)]"""
    out = []
    for path in REPORTS.glob("*.ips"):
        try:
            if path.stat().st_mtime * 1000 < since:
                continue
            text = path.read_text(encoding="utf-8")
            head, body = text.split("\n", 1)
            if json.loads(head).get("bundleID") != app:
                continue
            data = json.loads(body)
            at = datetime.strptime(data["captureTime"], "%Y-%m-%d %H:%M:%S.%f %z").timestamp() * 1000
        except (OSError, ValueError, KeyError):
            continue   # 쓰는 중이거나 형식이 다른 보고서
        if device in data.get("procPath", "") and at >= since:
            out.append((at, describe(data), path.name, text))
    return sorted(out, key=lambda x: x[0])


def describe(data):
    """예외 종류와, 앱 코드에서 가장 가까운 위치."""
    text = (data.get("exception") or {}).get("type") or (data.get("termination") or {}).get("indicator") or "알 수 없음"
    images, threads = data.get("usedImages", []), data.get("threads", [])
    n = data.get("faultingThread", 0)
    for f in threads[n].get("frames", []) if n < len(threads) else []:
        i = f.get("imageIndex", -1)
        if 0 <= i < len(images) and ".app/" in images[i].get("path", ""):
            where = " (%s:%s)" % (f["sourceFile"].rsplit("/", 1)[-1], f["sourceLine"]) if f.get("sourceLine") else ""
            return "%s, %s%s" % (text, f.get("symbol", "위치 모름"), where)
    return text


def main():
    run, platform, app, device, since, admin = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]) * 1000, sys.argv[6]
    servers = sys.argv[7]
    events = list(json_lines(run / "events.jsonl"))
    if platform == "android":
        ahead, zone = android_logs.device_clock()
        items, log = android_app_logs(run, app, ahead)
    else:
        items = ios_logs(run)

    def crash_reports():
        if platform == "ios":
            return ios_crashes(app, device, since)
        return [(at, android_logs.describe(tag, body, app), "%s-%s.txt" % (tag.replace("data_app_", ""), clock(at).replace(":", "")), body)
                for at, tag, body in android_logs.reports(app, since, ahead, zone, log)]

    items += network(run, admin, since)
    outside, real = connections(run, servers)
    items += outside
    gone = sum(e["kind"] == "gone" for e in events)
    limit = time.time() + CRASH_WAIT
    while True:
        crashes = crash_reports()
        if len(crashes) >= gone or time.time() > limit:
            break
        time.sleep(1)
    tests, now = [], None
    for e in events:
        if e["kind"] == "begin":
            now = {"file": e["file"], "title": e["title"], "from": e["at"], "to": None, "status": "", "crashes": [], "gone": False}
            tests.append(now)
            items.append((e["at"], "", "=== %s%s" % (e["title"], " (%s)" % e["text"] if e["text"] else "")))
        elif e["kind"] == "end":
            now["to"], now["status"] = e["at"], e["text"]
        else:
            items.append((e["at"], "테스트", ("실패: " if e["kind"] == "fail" else "") + e["text"]))
            now["gone"] = now["gone"] or e["kind"] == "gone"
    for at, text, name, report in crashes:
        (run / "crash").mkdir(exist_ok=True)
        (run / "crash" / name).write_text(report, encoding="utf-8")
        items.append((at, "크래시", text))
        owner = [t for t in tests if t["from"] <= at]
        if owner:
            owner[-1]["crashes"].append("%s [crash/%s]" % (text, name))
    # 같은 시각이면 테스트 제목이 먼저, 실패가 마지막이다
    items.sort(key=lambda x: (x[0], 0 if not x[1] else 2 if x[2].startswith("실패: ") else 1))
    line = lambda i: "%s %s %s" % (clock(i[0]), i[1], i[2]) if i[1] else "\n" + i[2]
    (run / "timeline.log").write_text("\n".join(map(line, items)).lstrip() + "\n", encoding="utf-8")
    for n, t in enumerate(tests):
        end = tests[n + 1]["from"] if n + 1 < len(tests) else float("inf")
        mine = [i for i in items if i[1] and t["from"] <= i[0] < end]
        t["tail"] = [line(i) for i in mine[-TAIL:]] if t["status"] not in ("passed", "skipped") else []
    (run / "logs.json").write_text(json.dumps(tests, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(3 if real else 0)


main()
