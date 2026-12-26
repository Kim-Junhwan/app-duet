"""task 진행 관리. scenarios/<요청>.md 가 내용의 정본이고, beads 는 순서와 상태만 가진다.

사용: scripts/task.sh <명령>
  status                                      진행 중인 요청과 다음 할 일
  sync   <요청>                               scenarios/<요청>.md 의 T 와 의존을 beads 에 반영
  start  <요청> T<n>                          시작. 앞 task 가 안 닫혔거나 다른 task 가 진행 중이면 거부
  result <요청> T<n> <ios|android> <pass|fail|blocked> [--evidence <파일>] [--note <내용>]
                                              판정 기록. pass 는 --evidence, 나머지는 --note 필수
  close  <요청> T<n>                          완료. 두 OS 가 모두 pass 가 아니면 거부
  hold   <요청> T<n> <질문>                   사용자 결정 대기로 막음
  unhold <요청> T<n> <결정>                   결정을 기록하고 풂
  reopen <요청> T<n> <이유>                   닫힌 task 를 다시 열고 판정을 초기화. 진행 중이던 task 는 멈춤
  drop   <요청> T<n> <이유>                   문서에서 지운 task 를 제외 처리
  finish <요청>                               모든 task 가 닫힌 요청을 마침

<요청>은 scenarios/ 아래 파일 이름에서 .md 를 뺀 것이다.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BEADS = ROOT / ".beads"
OSES = ("ios", "android")
RESULTS = ("pass", "fail", "blocked")


def fail(msg):
    sys.exit("[task] " + msg)


def bd(*args):
    env = dict(os.environ, BEADS_DIR=str(BEADS), DO_NOT_TRACK="1")
    p = subprocess.run(["bd", *args], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
    if p.returncode:
        fail("beads 오류: " + (p.stderr or p.stdout).strip())
    return p.stdout


def initialized():
    return (BEADS / "metadata.json").exists()


def init_db():
    # stealth: 커밋하지 않고 훅, AGENTS.md 등 다른 파일도 만들지 않는다
    bd("init", "--prefix", "task", "--stealth", "--skip-agents", "--skip-hooks",
       "--non-interactive", "--quiet")
    print("[task] beads 를 초기화했습니다(.beads/, git 제외).")


def load():
    return json.loads(bd("list", "--all", "--limit", "0", "--json") or "[]")


def ready_ids():
    return {i["id"] for i in json.loads(bd("ready", "--limit", "0", "--json") or "[]")}


def ref(req, t=None):
    return "scenarios/%s.md" % req + ("#" + t if t else "")


def tnum(issue):
    return int(issue["external_ref"].rsplit("#T", 1)[1])


def tname(issue):
    return "T%d" % tnum(issue)


def tasks_of(issues, req):
    head = ref(req) + "#T"
    return sorted((i for i in issues if i.get("external_ref", "").startswith(head)), key=tnum)


def blockers(issue):
    return [d["depends_on_id"] for d in issue.get("dependencies", []) if d["type"] == "blocks"]


def result_of(issue, os_name):
    for label in issue.get("labels", []):
        if label.startswith(os_name + ":"):
            return label.split(":", 1)[1]
    return "pending"


def results_text(issue):
    return ", ".join("%s %s" % (o, result_of(issue, o)) for o in OSES)


def set_result(issue, os_name, value, *extra):
    args = ["update", issue["id"], *extra]
    for label in issue.get("labels", []):
        if label.startswith(os_name + ":") and label != "%s:%s" % (os_name, value):
            args += ["--remove-label", label]
    bd(*args, "--add-label", "%s:%s" % (os_name, value))


def find(req, t):
    issues = load()
    for i in issues:
        if i.get("external_ref") == ref(req, t):
            return issues, i
    fail("%s %s 가 없습니다. scripts/task.sh sync %s 를 먼저 실행하세요." % (req, t, req))


def parse(req):
    """T 블록을 읽어 {번호: (제목, [의존 번호])} 로 돌려준다."""
    path = ROOT / ref(req)
    if not path.is_file():
        fail("%s 가 없습니다. defining-user-tasks 스킬로 먼저 작성하세요." % ref(req))
    text = path.read_text(encoding="utf-8")
    tasks, errors = {}, []
    for block in re.split(r"^### ", text, flags=re.M)[1:]:
        m = re.match(r"T(\d+)\.\s*(.+)", block)
        if not m:
            continue
        n, title = int(m.group(1)), m.group(2).strip()
        dep = re.search(r"^- 의존:[ \t]*(.*)$", block, re.M)
        value = dep.group(1).strip() if dep else ""
        if n in tasks:
            errors.append("T%d 가 두 번 나옵니다" % n)
        if value.startswith("없음"):
            deps = []
        elif re.fullmatch(r"T\d+(\s*,\s*T\d+)*", value):
            deps = sorted({int(x) for x in re.findall(r"\d+", value)})
        else:
            deps = []
            errors.append("T%d 의 의존을 읽을 수 없습니다('%s'). '없음' 또는 'T1, T2' 로 적으세요" % (n, value))
        tasks[n] = (title, deps)
    if not tasks:
        errors.append("'### T<n>. 제목' 형식의 task 가 없습니다")
    for n, (_, deps) in tasks.items():
        errors += ["T%d 가 없는 T%d 에 의존합니다" % (n, d) for d in deps if d not in tasks]
    if not errors:
        left = {n: set(d) for n, (_, d) in tasks.items()}
        while left:
            free = [n for n, d in left.items() if not d & left.keys()]
            if not free:
                errors.append("의존이 순환합니다: " + ", ".join("T%d" % n for n in sorted(left)))
                break
            for n in free:
                del left[n]
    if errors:
        fail("%s:\n  - %s" % (ref(req), "\n  - ".join(errors)))
    heading = re.search(r"^# (.+)$", text, re.M)
    return (heading.group(1).strip() if heading else req), tasks


def cmd_sync(a):
    title, tasks = parse(a.req)
    if not initialized():
        init_db()
    issues = load()
    epic = next((i for i in issues if i.get("external_ref") == ref(a.req)), None)
    epic_id = epic["id"] if epic else bd(
        "create", title, "-t", "epic", "--external-ref", ref(a.req), "--silent").strip()
    if epic and epic["status"] == "closed":
        bd("reopen", epic_id)
    known = {tnum(i): i for i in tasks_of(issues, a.req)}
    ids = {n: i["id"] for n, i in known.items()}
    created = 0
    for n in sorted(tasks):
        name = "T%d %s" % (n, tasks[n][0])
        if n not in known:
            ids[n] = bd("create", name, "-t", "task", "--parent", epic_id,
                        "--external-ref", ref(a.req, "T%d" % n),
                        "-l", ",".join(o + ":pending" for o in OSES), "--silent").strip()
            created += 1
        elif known[n]["title"] != name:
            bd("update", ids[n], "--title", name)
    # 의존은 지울 것부터 지운다. 방향이 바뀐 의존을 먼저 더하면 순환으로 거부된다.
    want = {n: {ids[d] for d in deps} for n, (_, deps) in tasks.items()}
    have = {n: set(blockers(known[n])) if n in known else set() for n in tasks}
    for n in sorted(tasks):
        for d in have[n] - want[n]:
            bd("dep", "remove", ids[n], d)
    for n in sorted(tasks):
        for d in want[n] - have[n]:
            bd("dep", "add", ids[n], d)
    print("[task] %s: task %d개 (새로 만든 것 %d개)" % (a.req, len(tasks), created))
    gone = sorted(n for n in set(known) - set(tasks) if known[n]["status"] != "closed")
    if gone:
        print("[task] 경고: 문서에서 사라졌지만 beads 에 남은 task: "
              + ", ".join("T%d" % n for n in gone) + ". 사용자에게 확인하고 drop 하세요.")


def cmd_start(a):
    issues, i = find(a.req, a.t)
    if i["status"] == "in_progress":
        print("[task] %s 는 이미 진행 중입니다 (%s)." % (a.t, results_text(i)))
        return
    if i["status"] == "closed":
        fail("%s 는 이미 닫혔습니다. 다시 하려면 reopen 을 쓰세요." % a.t)
    if i["status"] == "blocked":
        fail("%s 는 사용자 결정 대기입니다. 결정을 받은 뒤 unhold 하세요." % a.t)
    if i["id"] not in ready_ids():
        by_id = {x["id"]: x for x in issues}
        waits = ["%s(%s)" % (tname(by_id[d]), results_text(by_id[d]))
                 for d in blockers(i) if by_id[d]["status"] != "closed"]
        fail("%s 를 시작할 수 없습니다. 먼저 닫아야 할 task: %s" % (a.t, ", ".join(waits) or "bd blocked 로 확인"))
    active = [x for x in tasks_of(issues, a.req) if x["status"] == "in_progress"]
    if active:
        fail("%s 가 진행 중입니다. 두 OS 는 task 하나씩 함께 나아갑니다." % tname(active[0]))
    bd("update", i["id"], "--status", "in_progress")
    print("[task] %s 시작: %s\n[task] 두 OS 워커에게 이 task 만 지시하세요. 내용: %s"
          % (a.t, i["title"], ref(a.req)))


def cmd_result(a):
    _, i = find(a.req, a.t)
    if i["status"] != "in_progress":
        fail("%s 는 진행 중이 아닙니다(%s). start 한 task 만 판정합니다." % (a.t, i["status"]))
    note = a.note or ""
    if a.result == "pass":
        if not a.evidence:
            fail("pass 는 직접 실행한 결과 파일이 필요합니다: --evidence <보고서나 스크린샷>")
        path = Path(a.evidence).resolve()
        if not path.is_file():
            fail("증거 파일이 없습니다: %s" % a.evidence)
        note = ("%s 증거: %s" % (note, os.path.relpath(str(path), str(ROOT)))).strip()
    elif not note:
        fail("%s 는 무엇을 봤는지 적어야 합니다: --note <내용>" % a.result)
    set_result(i, a.os, a.result, "--append-notes", "[%s %s] %s" % (a.os, a.result, note))
    _, i = find(a.req, a.t)
    print("[task] %s: %s" % (a.t, results_text(i)))
    if all(result_of(i, o) == "pass" for o in OSES):
        print("[task] 두 OS 통과. 다음: scripts/task.sh close %s %s" % (a.req, a.t))


def cmd_close(a):
    _, i = find(a.req, a.t)
    if i["status"] != "in_progress":
        fail("%s 는 진행 중이 아닙니다(%s)." % (a.t, i["status"]))
    if any(result_of(i, o) != "pass" for o in OSES):
        fail("%s 를 닫을 수 없습니다. 두 OS 가 모두 pass 여야 합니다(현재 %s)." % (a.t, results_text(i)))
    bd("close", i["id"], "--reason", "ios pass, android pass")
    print("[task] %s 완료." % a.t)
    show([a.req])


def cmd_hold(a):
    _, i = find(a.req, a.t)
    if i["status"] == "closed":
        fail("%s 는 이미 닫혔습니다." % a.t)
    bd("update", i["id"], "--status", "blocked", "--append-notes", "[결정 대기] " + a.text)
    print("[task] %s 를 사용자 결정 대기로 막았습니다." % a.t)


def cmd_unhold(a):
    _, i = find(a.req, a.t)
    if i["status"] != "blocked":
        fail("%s 는 결정 대기가 아닙니다(%s)." % (a.t, i["status"]))
    bd("update", i["id"], "--status", "open", "--append-notes", "[결정] " + a.text)
    print("[task] %s 를 풀었습니다. 결정을 %s 에도 반영하세요." % (a.t, ref(a.req)))


def cmd_reopen(a):
    issues, i = find(a.req, a.t)
    if i["status"] != "closed":
        fail("%s 는 닫혀 있지 않습니다(%s)." % (a.t, i["status"]))
    bd("reopen", i["id"])
    set_result(i, OSES[0], "pending", "--append-notes", "[다시 엶] " + a.text)
    set_result(i, OSES[1], "pending")
    print("[task] %s 를 다시 열고 판정을 초기화했습니다." % a.t)
    # 진행 중인 task 를 두면 다시 연 task 를 시작할 수 없어 서로 막힌다
    for x in tasks_of(issues, a.req):
        if x["status"] == "in_progress":
            set_result(x, OSES[0], "pending", "--status", "open",
                       "--append-notes", "[멈춤] %s 를 다시 열어서" % a.t)
            set_result(x, OSES[1], "pending")
            print("[task] 진행 중이던 %s 를 멈추고 판정을 초기화했습니다." % tname(x))
    after = [tname(x) for x in tasks_of(issues, a.req)
             if i["id"] in blockers(x) and x["status"] == "closed"]
    if after:
        print("[task] 이 task 에 의존하는, 이미 닫힌 %s 도 영향을 받는지 확인하세요." % ", ".join(after))


def cmd_drop(a):
    _, i = find(a.req, a.t)
    if tnum(i) in parse(a.req)[1]:
        fail("%s 는 아직 문서에 있습니다. 사용자가 빼기로 했으면 %s 에서 먼저 지우세요." % (a.t, ref(a.req)))
    if i["status"] == "closed":
        fail("%s 는 이미 닫혔습니다." % a.t)
    bd("close", i["id"], "--force", "--reason", "[제외] " + a.text)
    print("[task] %s 를 제외했습니다." % a.t)


def cmd_finish(a):
    issues = load()
    epic = next((i for i in issues if i.get("external_ref") == ref(a.req)), None)
    if not epic:
        fail("%s 요청이 없습니다." % a.req)
    left = [tname(i) for i in tasks_of(issues, a.req) if i["status"] != "closed"]
    if left:
        fail("아직 닫히지 않은 task: " + ", ".join(left))
    bd("close", epic["id"], "--reason", "모든 task 완료")
    print("[task] %s 요청을 마쳤습니다." % a.req)


def show(only=None):
    issues = load()
    ready = ready_ids()
    epics = [i for i in issues if i["issue_type"] == "epic" and i["status"] != "closed"
             and i.get("external_ref", "").startswith("scenarios/")]
    if not epics:
        print("진행 중인 요청이 없습니다.")
    for e in epics:
        req = e["external_ref"][len("scenarios/"):-len(".md")]
        if only and req not in only:
            continue
        ts = tasks_of(issues, req)
        done = sum(i["status"] == "closed" for i in ts)
        print("요청 %s: %d/%d 완료" % (req, done, len(ts)))
        active = [i for i in ts if i["status"] == "in_progress"]
        held = [i for i in ts if i["status"] == "blocked"]
        for i in active:
            print("  진행 중: %s [%s]" % (i["title"], results_text(i)))
        nexts = [i for i in ts if i["status"] == "open" and i["id"] in ready]
        if nexts and not active:
            print("  다음: %s" % nexts[0]["title"])
            if len(nexts) > 1:
                print("  그 밖에 시작 가능: " + ", ".join(tname(i) for i in nexts[1:]))
        if held:
            print("  사용자 결정 대기: " + ", ".join(i["title"] for i in held))
        if ts and done == len(ts):
            print("  모두 닫힘. 다음: scripts/task.sh finish %s" % req)


def cmd_status(a):
    if not initialized():
        print("등록된 task 가 없습니다. scenarios/<요청>.md 를 쓴 뒤 scripts/task.sh sync <요청> 을 실행하세요.")
        return
    show()


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("help", "-h", "--help"):
        print(__doc__.strip())
        return
    p = argparse.ArgumentParser(prog="scripts/task.sh")
    sub = p.add_subparsers(dest="cmd", required=True)

    def req(s):
        if not re.fullmatch(r"[A-Za-z0-9가-힣._-]+", s) or s.endswith(".md"):
            raise argparse.ArgumentTypeError("scenarios/ 아래 파일 이름에서 .md 를 뺀 값을 주세요: " + s)
        return s

    def task(s):
        if not re.fullmatch(r"T[1-9]\d*", s):
            raise argparse.ArgumentTypeError("T1 형식으로 주세요: " + s)
        return s

    sub.add_parser("status").set_defaults(fn=cmd_status)
    for name, fn in (("sync", cmd_sync), ("finish", cmd_finish)):
        c = sub.add_parser(name)
        c.add_argument("req", type=req)
        c.set_defaults(fn=fn)
    for name, fn, text in (("start", cmd_start, 0), ("close", cmd_close, 0), ("result", cmd_result, 0),
                           ("hold", cmd_hold, 1), ("unhold", cmd_unhold, 1), ("reopen", cmd_reopen, 1),
                           ("drop", cmd_drop, 1)):
        c = sub.add_parser(name)
        c.add_argument("req", type=req)
        c.add_argument("t", type=task)
        if text:
            c.add_argument("text")
        if name == "result":
            c.add_argument("os", choices=OSES)
            c.add_argument("result", choices=RESULTS)
            c.add_argument("--evidence")
            c.add_argument("--note")
        c.set_defaults(fn=fn)
    a = p.parse_args()
    if not shutil.which("bd"):
        fail("beads(bd)가 없습니다. scripts/init.sh --install 로 설치하세요.")
    if a.cmd not in ("status", "sync") and not initialized():
        fail("등록된 task 가 없습니다. sync 를 먼저 실행하세요.")
    a.fn(a)


main()
