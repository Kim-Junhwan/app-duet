"""task 진행 관리. scenarios/<요청>.md 가 내용의 정본이고, beads 는 순서와 상태만 가진다.

사용: scripts/task.sh <명령>
  status                          진행 중인 요청과 다음 할 일
  show   T<n>                     기록 전부: 판정 이유, 증거, 워커 ID, 워커 작업 폴더
  screens                         specs/app/screens.md 의 화면 ID 와 식별자 검사
  next                            새 task 에 쓸 번호. 번호는 모든 요청을 통틀어 하나뿐이다
  sync   <요청>                   scenarios/<요청>.md 의 T 와 의존을 beads 에 반영
  brief  T<n>                     워커 지시서만 만들어 본다(시작하지 않음)
  start  T<n> [--observe]         시작하고 두 OS 워커에게 지시서를 보낸다.
                                  앞 task 가 안 닫혔거나 다른 task 가 진행 중이면 거부
                                  --observe: 문서에 '- 종류: 관찰' 이 있는 task. 리더가 직접 보고 워커를 띄우지 않는다
  restart T<n> <ios|android>      시작에 실패했거나 죽은 워커를 다시 띄운다
  verify T<n> [ios|android] [--no-window]
                                  워커의 앱을 빌드해 그 T 의 테스트를 돌리고 결과를 기록한다. OS 를 안 주면 둘 다
  confirm T<n> <ios|android> --note <본 것>
                                  verify 가 '확인 대기' 로 남긴 것을 눈으로 보고 통과로 확정
  result T<n> <ios|android> <fail|blocked|pass> [--note <내용>] [--evidence <파일>]
                                  판정 기록. --note 필수. pass 는 --observe 로 시작한 T 만 되고 --evidence 필수
                                  fail 이면 그 OS 워커에게 자동으로 전달한다
  resend T<n> <ios|android>       마지막 fail 내용을 워커에게 다시 전달
  close  T<n>                     완료. 두 OS 가 모두 pass 가 아니거나, 통과한 뒤 앱이나 테스트가 바뀌었으면 거부
  hold   T<n> <질문>              사용자 결정 대기로 막음
  unhold T<n> <결정>              결정을 기록하고 풂
  reopen T<n> <이유>              닫힌 task 를 다시 열고 판정을 초기화. 진행 중이던 task 는 멈춤
  drop   T<n> <이유>              문서에서 지운 task 를 제외 처리
  finish <요청>                   모든 task 가 닫힌 요청을 마침

<요청>은 scenarios/ 아래 파일 이름에서 .md 를 뺀 것이다.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app_id  # noqa: E402
import config  # noqa: E402
import mock_build  # noqa: E402
import screens  # noqa: E402

ROOT = config.ROOT
BEADS = ROOT / ".beads"
WORK = ROOT / ".work"
OSES = config.OSES
OS_NAMES = {"ios": "iOS", "android": "Android"}
RESULTS = ("pass", "fail", "blocked")
# verify 만 남기는 값. 통과로 치지 않는다
WAITING = {"confirm": "확인 대기", "review": "실패(원인 확인 전)"}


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
    return ", ".join("%s %s" % (o, WAITING.get(result_of(issue, o), result_of(issue, o))) for o in OSES)


def set_result(issue, os_name, value, *extra):
    args = ["update", issue["id"], *extra]
    for label in issue.get("labels", []):
        if label.startswith(os_name + ":") and label != "%s:%s" % (os_name, value):
            args += ["--remove-label", label]
    bd(*args, "--add-label", "%s:%s" % (os_name, value))


def req_of(issue):
    return issue["external_ref"][len("scenarios/"):].rsplit(".md", 1)[0]


def is_task(issue):
    return re.fullmatch(r"scenarios/.+\.md#T\d+", issue.get("external_ref", "")) is not None


def find(t):
    issues = load()
    for i in issues:
        if is_task(i) and tname(i) == t:
            return issues, i
    fail("%s 가 등록되지 않았습니다. 문서에 적은 뒤 scripts/task.sh sync <요청> 을 실행하세요." % t)


def epic_of(issues, req):
    return next((i for i in issues if i.get("external_ref") == ref(req)), None)


def read_doc(req):
    """문서를 (앞부분, [(번호, 제목, 블록)]) 으로 나눈다."""
    text = (ROOT / ref(req)).read_text(encoding="utf-8")
    parts = re.split(r"^(?=### T\d+\.)", text, flags=re.M)
    blocks = []
    for part in parts[1:]:
        m = re.match(r"### T(\d+)\.[ \t]*(.*)", part)
        # 다음 큰 제목(#, ##)부터는 이 task 의 내용이 아니다
        body = re.split(r"^#{1,2} ", part, flags=re.M)[0].strip()
        blocks.append((int(m.group(1)), m.group(2).strip(), body))
    return parts[0].strip(), blocks


def all_docs():
    return {p.stem: read_doc(p.stem) for p in sorted((ROOT / "scenarios").glob("*.md"))}


def parse(req):
    """T 블록을 읽어 (제목, {번호: (제목, [의존 번호])}) 로 돌려준다."""
    if not (ROOT / ref(req)).is_file():
        fail("%s 가 없습니다. defining-user-tasks 스킬로 먼저 작성하세요." % ref(req))
    docs, errors, owner, graph = all_docs(), [], {}, {}
    known, bad = screens.load()
    errors += ["%s: %s" % (screens.NAME, e) for e in bad]
    tasks = {}
    for name, (_, blocks) in docs.items():
        for n, title, body in blocks:
            if n in owner:
                if req in (name, owner[n]):
                    errors.append("T%d 가 %s.md 와 %s.md 에 겹칩니다. 번호는 모든 요청에서 하나뿐이어야 합니다. "
                                  "새 번호는 scripts/task.sh next 로 받으세요" % (n, owner[n], name))
                continue
            owner[n] = name
            dep = re.search(r"^- 의존:[ \t]*(.*)$", body, re.M)
            value = dep.group(1).strip() if dep else ""
            deps = []
            if re.fullmatch(r"T\d+(\s*,\s*T\d+)*", value):
                deps = sorted({int(x) for x in re.findall(r"\d+", value)})
            elif not value.startswith("없음") and name == req:
                errors.append("T%d 의 의존을 읽을 수 없습니다('%s'). '없음' 또는 'T1, T2' 로 적으세요" % (n, value))
            graph[n] = deps
            if name == req:
                if not title:
                    errors.append("T%d 의 제목이 비었습니다" % n)
                tasks[n] = (title, deps)
                errors += ["T%d: %s" % (n, e) for e in screens.check_task(body, known)]
    if not tasks:
        errors.append("'### T<n>. 제목' 형식의 task 가 없습니다")
    for n, (_, deps) in tasks.items():
        errors += ["T%d 가 없는 T%d 에 의존합니다" % (n, d) for d in deps if d not in owner]
    if not errors:
        left = {n: set(d) for n, d in graph.items()}
        while left:
            free = [n for n, d in left.items() if not d & left.keys()]
            if not free:
                errors.append("의존이 순환합니다: " + ", ".join("T%d" % n for n in sorted(left)))
                break
            for n in free:
                del left[n]
    if errors:
        fail("%s:\n  - %s" % (ref(req), "\n  - ".join(errors)))
    heading = re.search(r"^# (.+)$", docs[req][0], re.M)
    return (heading.group(1).strip() if heading else req), tasks


def cmd_next(a):
    used = [n for _, blocks in all_docs().values() for n, _, _ in blocks]
    if initialized() and shutil.which("bd"):  # 문서에서 지운 번호도 다시 쓰지 않는다
        used += [tnum(i) for i in load() if is_task(i)]
    print("T%d" % (max(used, default=0) + 1))


# ---- 워커(Orca) ----

def orca(*args):
    if not shutil.which("orca"):
        fail("Orca CLI 가 없습니다. Orca 앱을 설치하고 CLI 를 켜세요(scripts/init.sh 로 확인).")
    p = subprocess.run(["orca", "orchestration", *args, "--json"], cwd=str(ROOT), stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
    try:
        data = json.loads(p.stdout)
    except ValueError:
        data = {}
    return p.returncode == 0 and data.get("ok", False), data, (p.stdout + p.stderr).strip()


def note(issue, text):
    bd("update", issue["id"], "--append-notes", " ".join(text.split()))


def workers(issue):
    """기록에서 지금 유효한 워커를 읽는다. {os: dispatch id}. 다시 열거나 멈추면 무효가 된다."""
    out = {}
    for line in issue.get("notes", "").splitlines():
        if line.startswith(("[다시 엶]", "[멈춤]", "[결정 대기]")):
            out = {}
        m = re.match(r"\[워커 (ios|android)\] (\S+)", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def observing(issue):
    """워커 없이 리더가 관찰만 하는 task 인지."""
    on = False
    for line in issue.get("notes", "").splitlines():
        if line.startswith(("[다시 엶]", "[멈춤]", "[결정 대기]", "[워커 ")):
            on = False
        on = on or line.startswith("[관찰]")
    return on


def worktree(epic, os_name):
    found = re.findall(r"^\[worktree %s\] (.+)$" % os_name, epic.get("notes", ""), re.M)
    return found[-1] if found else None


def tree_path(epic, os_name):
    """워커 worktree 의 폴더. verify 가 이 앱을 빌드한다."""
    tree = worktree(epic, os_name) if epic else None
    return tree.split("::", 1)[1] if tree and "::" in tree else None


def last_note(issue, os_name):
    """지금 판정값의 이유나 증거."""
    head = "[%s %s] " % (os_name, result_of(issue, os_name))
    found = [x[len(head):] for x in issue.get("notes", "").splitlines() if x.startswith(head)]
    return found[-1] if found else ""


def tell(issue, os_name, subject, body):
    d = workers(issue).get(os_name)
    if not d:
        return True
    ok, _, raw = orca("send", "--to", "dispatch:" + d, "--subject", subject, "--body", body)
    if not ok:
        print("[task] 경고: %s 워커(%s)에게 전달하지 못했습니다: %s" % (OS_NAMES[os_name], d, raw[:500]))
    return ok


NO_MOCK_BUILD = """**이 앱에는 아직 목 빌드가 없다.** 이 task 에서 0번 조건대로 만들고, 정한 이름을 보고한다. 이름을 보고해야 리더가 판정할 수 있다.

"""


def mock_states(cfg, epic):
    """{os: ok, add, wait, need}. 워커가 이미 만들었을 수 있어 worktree 를 먼저 본다"""
    out = {}
    for o in OSES:
        roots = [Path(t) for t in [tree_path(epic, o)] if t]
        try:
            out[o] = mock_build.state(cfg, o, *roots, cfg[o]["repo"])[0]
        except app_id.Need:
            out[o] = "need"
    return out


def write_briefs(cfg, issue, mock):
    req, t = req_of(issue), tname(issue)
    intro, blocks = read_doc(req)
    body = next((b for n, _, b in blocks if n == tnum(issue)), None)
    if body is None:
        fail("%s 에 %s 가 없습니다." % (ref(req), t))
    others = "\n".join("- T%d. %s%s" % (n, title, " ← 지금 구현할 task" if "T%d" % n == t else "")
                       for n, title, _ in blocks)
    names = dict.fromkeys(re.findall(r"specs/[^\s`),]+\.md", body + "\n" + intro))
    specs = [str(ROOT / x) for x in names if (ROOT / x).is_file()]
    known, _ = screens.load()
    parts = [known[n]["text"].replace("## ", "### ", 1) for n in screens.used(body)[0] if n in known]
    needs = (ROOT / "docs" / "app-requirements.md").read_text(encoding="utf-8")
    needs = re.split(r"^## 확인", needs.split("\n", 1)[1], flags=re.M)[0].strip()
    needs = needs.replace("`examples/", "`%s/examples/" % ROOT)  # 워커는 앱 저장소에서 읽는다
    WORK.mkdir(exist_ok=True)
    out = {}
    for o in OSES:
        values = {"OS_NAME": OS_NAMES[o], "T": t, "TITLE": issue["title"], "TASK": body,
                  "CONTEXT": intro + "\n\n### 이 요청의 task 목록\n\n" + others,
                  "SPECS": ", ".join(specs) or "없음(위 내용이 전부다)",
                  "SCREENS": "\n\n".join(parts) or "이 task 가 쓰는 화면으로 적힌 것이 없다.",
                  "MOCK_BUILD": NO_MOCK_BUILD if mock[o] in ("add", "wait") else
                  "" if mock[o] == "need" else "이 앱의 목 빌드: %s\n\n" % mock_build.describe(cfg, o),
                  "REQUIREMENTS": re.sub(r"^## ", "### ", needs, flags=re.M),
                  "BASE_BRANCH": cfg[o]["base_branch"], "PORT": str(cfg[o]["port"]),
                  "MOCK": '"%s"' % (ROOT / "mock-server" / "mock.sh"),
                  "SERVICES": 'python3 -I "%s"' % (ROOT / "e2e" / "scripts" / "ios_services.py")}

        def fill(text):
            return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m.group(1)], text)
        values["OS_RULES"] = fill((ROOT / "agents" / (o + ".md")).read_text(encoding="utf-8")).strip()
        path = WORK / ("%s-%s.md" % (t, o))
        path.write_text(fill((ROOT / "agents" / "worker.md").read_text(encoding="utf-8")), encoding="utf-8")
        out[o] = path
    return out


def worker_info(dispatch):
    """(작업 폴더 '<저장소 ID>::<경로>', Orca 의 task ID, 원문). 모르면 None"""
    ok, data, raw = orca("worker-show", "--dispatch", dispatch)
    r = (data.get("result") or {}) if ok else {}
    return r.get("workspace"), r.get("taskId"), raw


def record_trees(issues, issue):
    """시작할 때 기록하지 못한 작업 폴더를 채운다."""
    epic, missing = epic_of(issues, req_of(issue)), False
    for o, d in workers(issue).items():
        if not worktree(epic, o):
            tree, _, raw = worker_info(d)
            if tree:
                note(epic, "[worktree %s] %s" % (o, tree))
                missing = True
            else:
                print("[task] 경고: %s 워커(%s)의 작업 폴더를 알 수 없습니다: %s" % (OS_NAMES[o], d, raw[:300]))
    return load() if missing else issues


def launch(cfg, issue, epic, os_name, *source):
    """워커 하나를 띄우고 기록한다. 같은 요청의 다음 task 는 같은 worktree 에서 새 워커로 이어 간다."""
    c, req, t = cfg[os_name], req_of(issue), tname(issue)
    place = worktree(epic, os_name)
    if place:
        where = ["--worktree", "id:" + place]
    else:
        where = ["--worktree", "new-top-level", "--repo", "path:%s" % c["repo"],
                 "--name", "%s-%s" % (req, os_name), "--base-branch", c["base_branch"]]
    ok, data, raw = orca("worker-start", *source, "--agent", cfg["worker_agent"], *where)
    m = re.search(r"\bctx_[0-9A-Za-z]+", json.dumps(data) if data else raw)
    if m:
        note(issue, "[워커 %s] %s" % (os_name, m.group(0)))
        tree, _, shown = worker_info(m.group(0))
        if tree and not place:
            note(epic, "[worktree %s] %s" % (os_name, tree))
        elif not tree:
            print("[task] 경고: %s 워커의 작업 폴더를 기록하지 못했습니다. verify 때 다시 확인합니다: %s" % (OS_NAMES[os_name], shown[:300]))
    if ok and m:
        print("[task] %s 워커 시작: %s" % (OS_NAMES[os_name], m.group(0)))
        return True
    print("[task] %s 워커를 시작하지 못했습니다.\n%s" % (OS_NAMES[os_name], raw[:1500]))
    print("[task] 원인을 확인한 뒤 scripts/task.sh %s 를 실행하세요."
          % ("restart %s %s" % (t, os_name) if m else "start " + t))
    return False


def need_config():
    try:
        return config.load()
    except config.ConfigError as e:
        fail(str(e))


def fill_app_ids(cfg, epic):
    """프로젝트가 나중에 만들어지는 경우를 위해, 비어 있는 앱 ID 를 워커 worktree 와 앱 저장소에서 찾는다."""
    trees = {o: [Path(t)] for o in OSES for t in [tree_path(epic, o)] if t}
    for o, state, text in app_id.fill(cfg, trees):
        if state == "ok":
            print("[task] %s 앱 ID 를 찾아 저장했습니다: %s" % (OS_NAMES[o], text))
        elif state == "need":
            print("[task] %s 앱 ID: %s" % (OS_NAMES[o], text))


def cmd_brief(a):
    issues, i = find(a.t)
    cfg = need_config()
    for path in write_briefs(cfg, i, mock_states(cfg, epic_of(issues, req_of(i)))).values():
        print(path)


def cmd_restart(a):
    issues, i = find(a.t)
    old = workers(i).get(a.os)
    if i["status"] != "in_progress" or not old:
        fail("%s 에 다시 띄울 %s 워커가 없습니다. start 를 쓰세요." % (a.t, OS_NAMES[a.os]))
    _, task_id, raw = worker_info(old)
    if not task_id:
        fail("이전 워커를 확인할 수 없습니다: " + raw[:500])
    if not launch(need_config(), i, epic_of(issues, req_of(i)), a.os, "--task", task_id, "--retry-of", old):
        sys.exit(1)


def cmd_resend(a):
    _, i = find(a.t)
    if i["status"] != "in_progress" or not workers(i).get(a.os):
        fail("%s 에 전달할 %s 워커가 없습니다." % (a.t, OS_NAMES[a.os]))
    if not send_fail(i, a.os):
        sys.exit(1)


def send_fail(issue, os_name):
    found = re.findall(r"^\[%s fail\] (.+)$" % os_name, issue.get("notes", ""), re.M)
    if not found:
        fail("전달할 fail 기록이 없습니다.")
    expected = ""
    for n, _, body in read_doc(req_of(issue))[1]:
        if n == tnum(issue):
            m = re.search(r"^- 기대 결과:.*(?:\n(?!- ).*)*", body, re.M)
            expected = m.group(0) if m else body
    return tell(issue, os_name, "%s 판정 실패" % tname(issue),
                "%s\n- 실제로 본 것: %s\n\n차이를 고치고 같은 형식으로 다시 보고한다." % (expected, found[-1]))


def cmd_sync(a):
    title, tasks = parse(a.req)
    if not initialized():
        init_db()
    issues = load()
    others = {tnum(i): i for i in issues if is_task(i) and req_of(i) != a.req}
    for n in tasks:
        if n in others:
            fail("T%d 는 %s 요청에서 이미 쓴 번호입니다. 새 번호는 scripts/task.sh next 로 받으세요."
                 % (n, req_of(others[n])))
    for n, (_, deps) in tasks.items():
        for d in deps:
            if d not in tasks and d not in others:
                fail("T%d 가 의존하는 T%d 가 아직 등록되지 않았습니다. 그 요청을 먼저 sync 하세요." % (n, d))
    epic = epic_of(issues, a.req)
    epic_id = epic["id"] if epic else bd(
        "create", title, "-t", "epic", "--external-ref", ref(a.req), "--silent").strip()
    if epic and epic["status"] == "closed":
        bd("reopen", epic_id)
    known = {tnum(i): i for i in tasks_of(issues, a.req)}
    ids = {n: i["id"] for n, i in list(others.items()) + list(known.items())}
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
    issues, i = find(a.t)
    if i["status"] == "closed":
        fail("%s 는 이미 닫혔습니다. 다시 하려면 reopen 을 쓰세요." % a.t)
    if i["status"] == "blocked":
        fail("%s 는 사용자 결정 대기입니다. 결정을 받은 뒤 unhold 하세요." % a.t)
    if i["status"] != "in_progress":
        if i["id"] not in ready_ids():
            by_id = {x["id"]: x for x in issues}
            waits = ["%s(%s)" % (tname(by_id[d]), results_text(by_id[d]))
                     for d in blockers(i) if by_id[d]["status"] != "closed"]
            fail("%s 를 시작할 수 없습니다. 먼저 닫아야 할 task: %s"
                 % (a.t, ", ".join(waits) or "bd blocked 로 확인"))
        active = [x for x in issues if is_task(x) and x["status"] == "in_progress"]
        if active:
            fail("%s 가 진행 중입니다. 두 OS 는 task 하나씩 함께 나아갑니다." % tname(active[0]))
    body = next((b for n, _, b in read_doc(req_of(i))[1] if n == tnum(i)), "")
    watch = screens.field(body, "종류") == "관찰"
    if a.observe != watch:
        fail("%s 는 문서에 '- 종류: 관찰' 이 %s. %s" % (a.t, "없습니다" if a.observe else "있습니다",
             "구현할 task 는 --observe 없이 시작하세요" if a.observe else "--observe 로 시작하세요"))
    if a.observe:
        bd("update", i["id"], "--status", "in_progress", "--append-notes", "[관찰] 리더가 직접 본다")
        print("[task] %s 관찰 시작: %s\n[task] 리더가 두 OS 에서 직접 실행해 result 로 기록하세요." % (a.t, i["title"]))
        return
    # 상태를 바꾸기 전에 문서, 설정, 지시서를 먼저 확인한다
    parse(req_of(i))
    open_items = screens.undecided(body)
    if open_items:
        fail("%s 의 사양에 '확인 필요' 가 남아 있습니다: %s\n사용자에게 묻고 사양에 반영한 뒤 시작하세요. 기다리는 동안은 hold 로 막습니다."
             % (a.t, ", ".join(open_items)))
    cfg = need_config()
    mock = mock_states(cfg, epic_of(issues, req_of(i)))
    unset = [OS_NAMES[o] for o in OSES if mock[o] == "need"]
    if unset:
        fail("%s 목 빌드가 정해지지 않았습니다. scripts/init.sh 로 후보를 보고 사용자에게 물어 저장한 뒤 시작하세요." % ", ".join(unset))
    fill_app_ids(cfg, epic_of(issues, req_of(i)))
    briefs = write_briefs(cfg, i, mock)
    todo = [o for o in OSES if o not in workers(i)]
    if not todo:
        print("[task] %s 는 이미 두 워커에게 지시했습니다 (%s)." % (a.t, results_text(i)))
        return
    if not shutil.which("orca"):
        fail("Orca CLI 가 없습니다. scripts/init.sh 로 확인하세요.")
    absent = config.not_in_orca(cfg)
    if absent:
        fail("앱 저장소가 Orca 에 등록되지 않았습니다. 등록한 뒤 시작하세요:\n  "
             + "\n  ".join('orca repo add --path "%s"' % p for p in absent))
    bd("update", i["id"], "--status", "in_progress")
    print("[task] %s 시작: %s" % (a.t, i["title"]))
    done = [launch(cfg, i, epic_of(issues, req_of(i)), o, "--spec-file", str(briefs[o]),
                   "--task-title", "%s %s" % (a.t, OS_NAMES[o])) for o in todo]
    if not all(done):
        sys.exit(1)
    print("[task] 턴을 끝내세요. 워커가 보고하면 Orca 가 깨웁니다.")


def git(tree, *args):
    p = subprocess.run(["git", "-C", tree, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, encoding="utf-8")
    if p.returncode:
        fail("워커 작업 폴더의 git 을 읽지 못했습니다(%s): %s" % (tree, p.stderr.strip()))
    return p.stdout.strip()


def app_version(tree):
    """(커밋, 커밋하지 않은 파일)"""
    return git(tree, "rev-parse", "--short=12", "HEAD"), git(tree, "status", "--porcelain").splitlines()


def test_version(t):
    """그 T 의 테스트와 함께 쓰는 코드의 지문. 통과한 뒤 테스트를 고쳤는지 본다. 테스트가 없으면 None"""
    e2e = ROOT / "e2e"
    found = [p for p in e2e.glob("*/%s.test.ts" % t) if p.parent.name != "node_modules"]
    if not found:
        return None
    shared = [p for d in {f.parent for f in found} | {e2e / "_common"} for p in d.glob("*.ts") if not p.name.endswith(".test.ts")]
    shared.append(e2e / "_common" / "ios-services.json")
    h = hashlib.sha256()
    for p in sorted(found + shared):
        h.update(str(p.relative_to(e2e)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:8]


def verified(issue, os_name):
    """마지막 판정 때의 (커밋, 테스트 지문). verify 가 남긴 것이 아니면 None"""
    m = re.match(r"앱 (\w+), 테스트 (\w+)", last_note(issue, os_name))
    return m.groups() if m else None


def changed(issue, epic, os_name):
    """verify 한 뒤 달라진 것. 없으면 None"""
    was, tree = verified(issue, os_name), tree_path(epic, os_name)
    if not was:
        return "verify 로 확인한 기록이 없습니다"
    if test_version(tname(issue)) != was[1]:
        return "테스트가 바뀌었습니다"
    if not tree or not Path(tree).is_dir():
        return "워커 작업 폴더가 없어 앱이 그대로인지 알 수 없습니다"
    commit, dirty = app_version(tree)
    if commit != was[0]:
        return "앱이 바뀌었습니다(%s → %s)" % (was[0], commit)
    return "커밋하지 않은 변경이 있습니다" if dirty else None


def run_test(t, os_name, tree, extra):
    """테스트를 돌려 (종료 코드, 결과 폴더). 출력은 그대로 보인다"""
    p = subprocess.Popen([str(ROOT / "e2e" / "scripts" / ("test-%s.sh" % os_name)), t, "--app-dir", tree, *extra],
                         cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         encoding="utf-8", errors="replace")
    folder = None
    try:
        for line in p.stdout:
            print(line, end="", flush=True)
            m = re.search(r"결과 폴더: (\S+)", line)
            folder = m.group(1) if m else folder
        return p.wait(), folder
    except BaseException:   # 중단하면 테스트도 정리하고 끝나게 한다
        p.terminate()
        p.wait()
        raise


def verify_one(t, os_name, extra):
    """한 OS 를 확인하고 기록한다. 통과했으면 True"""
    issues, i = find(t)
    epic, name = epic_of(issues, req_of(i)), OS_NAMES[os_name]
    tree, test = tree_path(epic, os_name), test_version(t)
    if not tree or not Path(tree).is_dir():
        print("[task] %s 워커 작업 폴더가 없습니다(%s)." % (name, tree or "기록 없음"))
        return False
    commit, dirty = app_version(tree)
    if dirty:
        print("[task] %s 앱에 커밋하지 않은 변경이 있어 확인하지 않습니다. 워커에게 커밋하게 하세요:\n  %s"
              % (name, "\n  ".join(dirty[:10])))
        return False
    print("[task] %s 확인: 앱 %s (%s)" % (name, commit, tree))
    code, folder = run_test(t, os_name, tree, extra)
    if code not in (0, 1) or not folder:
        print("[task] %s 는 환경 문제로 판정하지 않았습니다. 고치고 다시 verify 하세요. 고칠 수 없으면 result %s %s blocked"
              % (name, t, os_name))
        return False
    if app_version(tree)[0] != commit or test_version(t) != test:
        print("[task] %s 확인하는 동안 앱이나 테스트가 바뀌었습니다. 다시 verify 하세요." % name)
        return False
    head = "앱 %s, 테스트 %s, 결과 %s/summary.md" % (commit, test, folder)
    if code == 1:
        value, todo = "review", "앱 문제면 result %s %s fail --note, 테스트나 목 응답 문제면 고치고 다시 verify" % (t, os_name)
    else:
        try:
            check = json.loads((ROOT / folder / "check.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            check = ["결과를 읽지 못함"]
        value = "confirm" if check else "pass"
        head += "".join(" | " + c for c in check)
        todo = "%s 를 보고 confirm %s %s --note <본 것>. 기대와 다르면 result %s %s fail" % (folder, t, os_name, t, os_name)
    # 실행하는 동안 바뀌었을 수 있어 상태를 다시 읽는다
    _, i = find(t)
    if i["status"] != "in_progress":
        print("[task] 확인하는 동안 %s 가 멈춰 기록하지 않았습니다(%s)." % (t, i["status"]))
        return False
    set_result(i, os_name, value, "--append-notes", "[%s %s] %s" % (os_name, value, " ".join(head.split())))
    print("[task] %s %s: %s%s" % (t, name, WAITING.get(value, "통과"), "" if value == "pass" else "\n[task] 다음: " + todo))
    return value == "pass"


def cmd_verify(a):
    issues, i = find(a.t)
    if i["status"] != "in_progress":
        fail("%s 는 진행 중이 아닙니다(%s). start 한 task 만 확인합니다." % (a.t, i["status"]))
    if observing(i):
        fail("%s 는 관찰만 하는 task 입니다. 직접 보고 result 로 기록하세요." % a.t)
    if not test_version(a.t):
        fail("%s 의 테스트가 없습니다. e2e/%s/%s.test.ts 를 먼저 쓰세요." % (a.t, req_of(i), a.t))
    issues = record_trees(issues, i)
    fill_app_ids(need_config(), epic_of(issues, req_of(i)))
    done = [verify_one(a.t, o, ["--no-window"] if a.no_window and o == "android" else [])
            for o in ([a.os] if a.os else OSES)]
    _, i = find(a.t)
    print("[task] %s: %s" % (a.t, results_text(i)))
    if all(result_of(i, o) == "pass" for o in OSES):
        print("[task] 두 OS 통과. 다음: scripts/task.sh close %s" % a.t)
    if not all(done):
        sys.exit(1)


def cmd_confirm(a):
    issues, i = find(a.t)
    if i["status"] != "in_progress" or result_of(i, a.os) != "confirm":
        fail("%s %s 는 확인 대기가 아닙니다(%s)." % (a.t, a.os, results_text(i)))
    if not (a.note or "").strip():
        fail("무엇을 봤는지 적어야 합니다: --note <내용>")
    why = changed(i, epic_of(issues, req_of(i)), a.os)
    if why:
        fail("%s 다시 verify 하세요: %s" % (OS_NAMES[a.os], why))
    was = last_note(i, a.os).split(" | ")[0]
    set_result(i, a.os, "pass", "--append-notes", "[%s pass] %s | 직접 확인: %s" % (a.os, was, " ".join(a.note.split())))
    _, i = find(a.t)
    print("[task] %s: %s" % (a.t, results_text(i)))


def cmd_result(a):
    _, i = find(a.t)
    if i["status"] != "in_progress":
        fail("%s 는 진행 중이 아닙니다(%s). start 한 task 만 판정합니다." % (a.t, i["status"]))
    if a.result == "pass" and not observing(i):
        fail("통과는 직접 적을 수 없습니다. scripts/task.sh verify %s %s 로 확인하세요." % (a.t, a.os))
    memo = a.note or ""
    if a.result == "pass":
        if not a.evidence:
            fail("pass 는 직접 실행한 결과 파일이 필요합니다: --evidence <보고서나 스크린샷>")
        path = Path(a.evidence).resolve()
        if not path.is_file():
            fail("증거 파일이 없습니다: %s" % a.evidence)
        memo = ("%s 증거: %s" % (memo, os.path.relpath(str(path), str(ROOT)))).strip()
    elif not memo:
        fail("%s 는 무엇을 봤는지 적어야 합니다: --note <내용>" % a.result)
    set_result(i, a.os, a.result, "--append-notes", "[%s %s] %s" % (a.os, a.result, " ".join(memo.split())))
    issues, i = find(a.t)
    print("[task] %s: %s" % (a.t, results_text(i)))
    if config.FILE.is_file():
        fill_app_ids(need_config(), epic_of(issues, req_of(i)))
    if all(result_of(i, o) == "pass" for o in OSES):
        print("[task] 두 OS 통과. 다음: scripts/task.sh close %s" % a.t)
    if a.result == "fail" and workers(i).get(a.os):
        if not send_fail(i, a.os):
            sys.exit("[task] 기록은 됐습니다. 원인을 확인한 뒤 scripts/task.sh resend %s %s" % (a.t, a.os))
        print("[task] %s 워커에게 판정 실패를 전달했습니다." % OS_NAMES[a.os])


def cmd_close(a):
    issues, i = find(a.t)
    if i["status"] != "in_progress":
        fail("%s 는 진행 중이 아닙니다(%s)." % (a.t, i["status"]))
    if any(result_of(i, o) != "pass" for o in OSES):
        fail("%s 를 닫을 수 없습니다. 두 OS 가 모두 pass 여야 합니다(현재 %s)." % (a.t, results_text(i)))
    if not observing(i):
        epic = epic_of(issues, req_of(i))
        stale = ["%s: %s" % (OS_NAMES[o], why) for o in OSES for why in [changed(i, epic, o)] if why]
        if stale:
            fail("%s 를 닫을 수 없습니다. 다시 verify 하세요.\n  %s" % (a.t, "\n  ".join(stale)))
    bd("close", i["id"], "--reason", "ios pass, android pass")
    print("[task] %s 완료." % a.t)
    for o in workers(i):   # 워커가 띄우고 내리지 않은 목 서버
        subprocess.run([str(ROOT / "mock-server" / "mock.sh"), "--port", str(need_config()[o]["port"]), "down"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for o, d in workers(i).items():  # 다음 task 는 새 워커가 같은 worktree 에서 이어 간다
        ok, _, raw = orca("worker-release", "--dispatch", d)
        if not ok:
            print("[task] 알림: %s 워커 터미널을 정리하지 못했습니다(%s): %s" % (OS_NAMES[o], d, raw[:300]))
    show([req_of(i)])


def stop_workers(issue, why):
    for o in workers(issue) if issue["status"] == "in_progress" else ():
        tell(issue, o, "%s 중단" % tname(issue), "작업을 멈추고 더 고치지 않는다. 이유: %s" % why)


def cmd_hold(a):
    _, i = find(a.t)
    if i["status"] == "closed":
        fail("%s 는 이미 닫혔습니다." % a.t)
    stop_workers(i, "사용자 결정을 기다린다")
    bd("update", i["id"], "--status", "blocked", "--append-notes", "[결정 대기] " + " ".join(a.text.split()))
    print("[task] %s 를 사용자 결정 대기로 막았습니다." % a.t)


def cmd_unhold(a):
    _, i = find(a.t)
    if i["status"] != "blocked":
        fail("%s 는 결정 대기가 아닙니다(%s)." % (a.t, i["status"]))
    bd("update", i["id"], "--status", "open", "--append-notes", "[결정] " + " ".join(a.text.split()))
    print("[task] %s 를 풀었습니다. 결정을 %s 에도 반영하세요." % (a.t, ref(req_of(i))))


def cmd_reopen(a):
    issues, i = find(a.t)
    if i["status"] != "closed":
        fail("%s 는 닫혀 있지 않습니다(%s)." % (a.t, i["status"]))
    bd("reopen", i["id"])
    set_result(i, OSES[0], "pending", "--append-notes", "[다시 엶] " + " ".join(a.text.split()))
    set_result(i, OSES[1], "pending")
    print("[task] %s 를 다시 열고 판정을 초기화했습니다." % a.t)
    # 진행 중인 task 를 두면 다시 연 task 를 시작할 수 없어 서로 막힌다
    for x in issues:
        if is_task(x) and x["status"] == "in_progress":
            stop_workers(x, "%s 를 다시 확인한다" % a.t)
            set_result(x, OSES[0], "pending", "--status", "open",
                       "--append-notes", "[멈춤] %s 를 다시 열어서" % a.t)
            set_result(x, OSES[1], "pending")
            print("[task] 진행 중이던 %s 를 멈추고 판정을 초기화했습니다." % tname(x))
    after = [tname(x) for x in issues
             if is_task(x) and i["id"] in blockers(x) and x["status"] == "closed"]
    if after:
        print("[task] 이 task 에 의존하는, 이미 닫힌 %s 도 영향을 받는지 확인하세요." % ", ".join(after))


def cmd_drop(a):
    _, i = find(a.t)
    if any(tnum(i) == n for _, blocks in all_docs().values() for n, _, _ in blocks):
        fail("%s 는 아직 문서에 있습니다. 사용자가 빼기로 했으면 %s 에서 먼저 지우세요." % (a.t, ref(req_of(i))))
    if i["status"] == "closed":
        fail("%s 는 이미 닫혔습니다." % a.t)
    bd("close", i["id"], "--force", "--reason", "[제외] " + a.text)
    print("[task] %s 를 제외했습니다." % a.t)


def cmd_finish(a):
    issues = load()
    epic = epic_of(issues, a.req)
    if not epic:
        fail("%s 요청이 없습니다." % a.req)
    left = [tname(i) for i in tasks_of(issues, a.req) if i["status"] != "closed"]
    if left:
        fail("아직 닫히지 않은 task: " + ", ".join(left))
    bd("close", epic["id"], "--reason", "모든 task 완료")
    print("[task] %s 요청을 마쳤습니다." % a.req)


def start_blockers(epic, issue):
    """start 가 거부할 이유 중 사람이 답해야 풀리는 것. 새 세션이 왜 멈췄는지 알 수 있게 status 에 보인다"""
    out = []
    try:
        cfg = config.load()
        mock = mock_states(cfg, epic)
        unset = [OS_NAMES[o] for o in OSES if mock[o] == "need"]
        if unset:
            out.append("%s 목 빌드를 사용자에게 물어야 합니다(scripts/init.sh 에 후보)" % ", ".join(unset))
    except config.ConfigError as e:
        out.append(str(e))
    path = ROOT / ref(req_of(issue))
    body = next((b for n, _, b in read_doc(req_of(issue))[1] if n == tnum(issue)), "") if path.is_file() else ""
    return out + ["사양에 확인 필요가 남음: " + x for x in screens.undecided(body)]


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
            for o in OSES:
                text = last_note(i, o)
                if text:
                    print("    %s %s: %s" % (o, WAITING.get(result_of(i, o), result_of(i, o)), text[:300]))
            if not observing(i):
                print("    워커가 보고했으면: scripts/task.sh verify %s" % tname(i))
            print("    자세히: scripts/task.sh show %s" % tname(i))
        nexts = [i for i in ts if i["status"] == "open" and i["id"] in ready]
        if nexts and not active:
            print("  다음: %s" % nexts[0]["title"])
            for text in start_blockers(e, nexts[0]):
                print("    아직 시작할 수 없음: " + text)
            if len(nexts) > 1:
                print("  그 밖에 시작 가능: " + ", ".join(tname(i) for i in nexts[1:]))
        if held:
            print("  사용자 결정 대기: " + ", ".join(i["title"] for i in held))
        if ts and done == len(ts):
            print("  모두 닫힘. 다음: scripts/task.sh finish %s" % req)


def cmd_show(a):
    issues, i = find(a.t)
    epic = epic_of(issues, req_of(i))
    print("%s\n상태: %s [%s]\n문서: %s" % (i["title"], i["status"], results_text(i), ref(req_of(i))))
    for o in OSES:
        print("%s: 워커 %s, 작업 폴더 %s" % (OS_NAMES[o], workers(i).get(o, "없음"), tree_path(epic, o) or "없음"))
    print("기록:\n" + (i.get("notes") or "없음").strip())


def cmd_screens(a):
    known, errors = screens.load()
    if errors:
        fail("%s:\n  - %s" % (screens.NAME, "\n  - ".join(errors)))
    print("화면 %d개, 식별자 %d개. 겹침 없음." % (len(known), sum(len(s["ids"]) for s in known.values())))
    for name, s in known.items():
        print("- %s: %s | %s | %s" % (name, *(screens.field(s["text"], f) for f in screens.FIELDS)))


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
    sub.add_parser("next").set_defaults(fn=cmd_next)
    sub.add_parser("screens").set_defaults(fn=cmd_screens)
    for name, fn, text in (("start", cmd_start, 0), ("show", cmd_show, 0), ("close", cmd_close, 0), ("result", cmd_result, 0),
                           ("verify", cmd_verify, 0), ("confirm", cmd_confirm, 0), ("brief", cmd_brief, 0), ("restart", cmd_restart, 0), ("resend", cmd_resend, 0),
                           ("hold", cmd_hold, 1), ("unhold", cmd_unhold, 1), ("reopen", cmd_reopen, 1),
                           ("drop", cmd_drop, 1)):
        c = sub.add_parser(name)
        c.add_argument("t", type=task)
        if text:
            c.add_argument("text")
        if name == "start":
            c.add_argument("--observe", action="store_true")
        if name == "verify":
            c.add_argument("os", choices=OSES, nargs="?")
            c.add_argument("--no-window", action="store_true")
        if name == "confirm":
            c.add_argument("os", choices=OSES)
            c.add_argument("--note")
        if name in ("result", "restart", "resend"):
            c.add_argument("os", choices=OSES)
        if name == "result":
            c.add_argument("result", choices=RESULTS)
            c.add_argument("--evidence")
            c.add_argument("--note")
        c.set_defaults(fn=fn)
    a = p.parse_args()
    if a.cmd not in ("next", "screens") and not shutil.which("bd"):
        fail("beads(bd)가 없습니다. scripts/init.sh --install 로 설치하세요.")
    if a.cmd not in ("status", "sync", "next", "screens") and not initialized():
        fail("등록된 task 가 없습니다. sync 를 먼저 실행하세요.")
    a.fn(a)


main()
