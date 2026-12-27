"""앱의 목 빌드(목 서버만 보는 빌드)와, 목 빌드가 부르면 안 되는 실제 서버를 config.local.json 에 정한다. scripts/init.sh 가 부른다.

  mock_build.py status              '<상태>\\t<내용>\\t<할 일>' 한 줄씩. 상태는 ok, wait(프로젝트가 아직 없음), need(사람이 정해야 함)
  mock_build.py ask                 정해지지 않은 것을 터미널에서 묻는다
  mock_build.py set <키>=<값> ...   저장한다. 키는 KEYS 참고

이름만 보고 목 빌드라고 추측하지 않는다. 잘못 고르면 테스트가 운영 서버를 부를 수 있다.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app_id  # noqa: E402
import config  # noqa: E402

KEYS = {"ios.project", "ios.scheme", "ios.configuration", "ios.mock_build",
        "android.module", "android.variant", "android.mock_build", "real_servers"}
MAIN = {"ios": "configuration", "android": "variant"}   # 이 값이 있으면 목 빌드가 정해진 것이다
ADD = "add"   # mock_build 값. 목 빌드가 없어 워커가 만들기로 했다


def candidates(cfg, os_name, root):
    """{키: [이름]}. 프로젝트가 없으면 app_id.Wait"""
    if os_name == "android":
        return {"variant": app_id.android_variants(app_id.android_build_file(root, cfg["android"]))}
    project = app_id.xcode_project(root, cfg["ios"]["project"])
    flag = "-workspace" if project.suffix == ".xcworkspace" else "-project"
    info = app_id.xcodebuild("-list", flag, str(project))
    out = {"scheme": (info.get("workspace") or info.get("project") or {}).get("schemes", [])}
    out["configuration"] = app_id.ios_configurations(project)
    return out


def state(cfg, os_name, *roots):
    """(상태, 후보). 상태: ok, add, wait, need"""
    c = cfg[os_name]
    found = {}
    if not c[MAIN[os_name]] or (os_name == "ios" and not c["scheme"]):
        for root in roots:
            try:
                found = candidates(cfg, os_name, root)
                break
            except app_id.Wait:
                continue
        else:
            return ("ok" if c[MAIN[os_name]] else "wait"), {}
    if c[MAIN[os_name]] and (os_name == "android" or c["scheme"] or len(found["scheme"]) == 1):
        return "ok", found
    return ("add" if c["mock_build"] == ADD else "need"), found


def describe(cfg, os_name):
    c = cfg[os_name]
    if os_name == "ios":
        return "스킴 %s, 구성 %s" % (c["scheme"] or "(하나뿐인 스킴)", c["configuration"])
    return "모듈 %s, 빌드 변형 %s" % (c["module"], c["variant"])


def how(os_name):
    if os_name == "ios":
        return 'scripts/init.sh --set ios.scheme="<스킴>" --set ios.configuration=<구성>'
    return "scripts/init.sh --set android.variant=<빌드 변형>"


def listing(found):
    names = {"scheme": "스킴", "configuration": "구성", "variant": "빌드 변형"}
    return " / ".join("%s: %s" % (names[k], ", ".join(v) or "읽지 못함") for k, v in found.items())


def servers(text):
    """'https://api.example.com:443/v1, 10.0.0.1' → ['api.example.com', '10.0.0.1']. 'none' 은 []"""
    if text.strip().lower() == "none":
        return []
    out = []
    for x in re.split(r"[,\s]+", text.strip()):
        host = re.sub(r"^\w+://", "", x).split("/")[0].rsplit("@", 1)[-1].split(":")[0]
        if not re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", host):
            raise ValueError("도메인이나 IP 로 읽을 수 없습니다: '%s'" % x)
        out.append(host.lower())
    return list(dict.fromkeys(out))


def save_servers(hosts):
    raw = json.loads(config.FILE.read_text(encoding="utf-8"))
    raw["real_servers"] = hosts
    config.FILE.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save(values):
    """values: {'ios.scheme': 'App Mock'}"""
    raw = json.loads(config.FILE.read_text(encoding="utf-8"))
    changed = set()
    for key, value in values.items():
        o, k = key.split(".")
        if raw[o].get(k, "") != value:
            raw[o][k] = value
            changed.add(o)
        if k == MAIN[o] and value:
            raw[o].pop("mock_build", None)
    for o in changed:
        raw[o]["app_id"] = ""   # 목 빌드는 앱 ID 가 다를 수 있어 다시 읽는다
    config.FILE.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cfg = config.load(need_repos=False)
    app_id.fill(cfg)
    return cfg


def cmd_status(cfg):
    for o in config.OSES:
        name = app_id.NAMES[o]
        try:
            s, found = state(cfg, o, cfg[o]["repo"])
        except app_id.Need as e:
            print("need\t%s 목 빌드: %s\tconfig.local.json 을 고치세요." % (name, e))
            continue
        if s == "ok":
            print("ok\t%s 목 빌드: %s\t" % (name, describe(cfg, o)))
        elif s == "wait":
            print("wait\t%s 목 빌드: 프로젝트가 아직 없습니다. 첫 task 의 워커가 프로젝트와 함께 만듭니다.\t" % name)
        elif s == "add":
            print("wait\t%s 목 빌드: 첫 task 의 워커가 추가합니다. 보고받은 이름을 저장하세요: %s\t" % (name, how(o)))
        else:
            print("need\t%s 목 빌드가 정해지지 않았습니다 (%s)\t목 빌드가 있으면: %s | 없어서 워커가 추가하게 하려면: "
                  "scripts/init.sh --set %s.mock_build=add" % (name, listing(found), how(o), o))
    if cfg["real_servers"] is None:
        print("need\t앱이 실제로 통신하는 서버의 주소를 정하지 않았습니다. 테스트 중 앱이 여기에 연결하면 실패로 봅니다\t"
              "예: scripts/init.sh --set real_servers=api.example.com,dev-api.example.com (아직 서버가 없으면 none)")
    else:
        print("ok\t실제 서버 목록: %s\t" % ("%d개" % len(cfg["real_servers"]) if cfg["real_servers"] else "없음"))


def choose(title, names):
    print("  %s" % title)
    for n, x in enumerate(names, 1):
        print("    %d) %s" % (n, x))
    while True:
        try:
            answer = input("  번호 (Enter: 나중에): ").strip()
        except EOFError:
            return None
        if not answer:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            return names[int(answer) - 1]
        print("  1 부터 %d 사이의 번호를 적으세요." % len(names))


def cmd_ask(cfg):
    none = "목 빌드가 없음. 첫 task 의 워커가 추가하게 한다"
    for o in config.OSES:
        try:
            s, found = state(cfg, o, cfg[o]["repo"])
        except app_id.Need:
            continue
        if s != "need":
            continue
        print("\n%s 앱에서 목 서버만 보는 빌드를 골라 주세요. 운영이나 개발 서버를 보는 빌드를 고르면 안 됩니다." % app_id.NAMES[o])
        values = {}
        for key, title in (("scheme", "스킴"), ("configuration", "구성")) if o == "ios" else (("variant", "빌드 변형"),):
            names = found.get(key, [])
            if cfg[o][key]:
                continue
            if key == "scheme" and len(names) == 1:
                values[key] = names[0]
                continue
            got = choose(title, names + [none])
            if got == none:
                values = {"mock_build": ADD}
                break
            if got is None:
                values = {}
                break
            values[key] = got
        if values:
            cfg = save({"%s.%s" % (o, k): v for k, v in values.items()})
            print("  저장했습니다: " + (describe(cfg, o) if cfg[o][MAIN[o]] else none))


    while cfg["real_servers"] is None:
        print("\n앱이 실제로 통신하는 서버(실제 사용자가 쓰는 운영 서버, 개발팀이 쓰는 개발 서버)의 주소를 적어 주세요."
              "\n테스트는 가짜 응답을 주는 목 서버만 써야 해서, 앱이 여기에 연결하면 실패로 봅니다. 예: api.example.com, dev-api.example.com")
        try:
            answer = input("  쉼표로 구분 (아직 서버가 없으면 none, Enter: 나중에): ").strip()
            if not answer:
                return
            save_servers(servers(answer))
            print("  저장했습니다.")
            return
        except EOFError:
            return
        except ValueError as e:
            print("  %s" % e)


def cmd_set(cfg, pairs):
    values, hosts = {}, None
    for p in pairs:
        key, eq, value = p.partition("=")
        if key not in KEYS or not eq:
            sys.exit("--set 은 <키>=<값> 으로 줍니다. 키: " + ", ".join(sorted(KEYS)))
        if key.endswith(".mock_build") and value not in (ADD, ""):
            sys.exit("%s 에는 add 만 쓸 수 있습니다." % key)
        if key == "real_servers":
            try:
                hosts = servers(value)
            except ValueError as e:
                sys.exit(str(e))
            continue
        values[key] = value.strip()
    for o in config.OSES:
        mine = {k.split(".")[1]: v for k, v in values.items() if k.startswith(o + ".")}
        if not mine:
            continue
        trial = dict(cfg, **{o: dict(cfg[o], **mine)})
        try:
            found = candidates(trial, o, cfg[o]["repo"])
        except app_id.Wait:
            found = {}
        except app_id.Need as e:
            sys.exit(str(e))
        for k, names in found.items():
            if mine.get(k) and names and mine[k] not in names:
                # Gradle 파일은 글자로 읽은 것이라 빠진 변형이 있을 수 있다. 막지 않고 알린다
                text = "%s.%s 에 '%s' 이(가) 없습니다. 있는 것: %s" % (o, k, mine[k], ", ".join(names))
                # 워커가 만든 목 빌드는 합치기 전까지 워커 작업 폴더에만 있다
                if o == "ios" and cfg[o]["mock_build"] != ADD:
                    sys.exit(text)
                print("경고: " + text)
    if hosts is not None:
        save_servers(hosts)
        print("실제 서버 목록 저장: " + (", ".join(hosts) or "없음"))
    if not values:
        return
    cfg = save(values)
    for o in config.OSES:
        if any(k.startswith(o + ".") for k in values):
            print("%s 저장: %s" % (app_id.NAMES[o], describe(cfg, o) if cfg[o][MAIN[o]] else "목 빌드는 워커가 추가"))


def main():
    try:
        cfg = config.load(need_repos=False)
    except config.ConfigError as e:
        sys.exit(str(e))
    command = sys.argv[1]
    if command == "set":
        cmd_set(cfg, sys.argv[2:])
    else:
        {"status": cmd_status, "ask": cmd_ask}[command](cfg)


if __name__ == "__main__":
    main()
