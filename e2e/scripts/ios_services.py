"""iOS 시뮬레이터의 백그라운드 서비스를 끄고 켠다. 시뮬레이터 한 대의 메모리를 줄이기 위해서다.

  ios_services.py prepare <udid> [기능...]   목록의 서비스를 모두 끄고, 적은 기능의 것만 켜 둔다. 바뀌면 다시 부팅한다
  ios_services.py prepare <udid> --all       모두 켠다
  ios_services.py on <udid> <기능...>         켜진 시뮬레이터에서 재부팅 없이 켠다. 새로 켠 서비스를 JSON 으로 낸다
  ios_services.py off <udid> <서비스...>      on 이 켠 것을 다시 끈다

끄는 목록과 기능 이름은 e2e/_common/ios-services.json. 설정은 그 시뮬레이터에만 저장되고 재부팅해도 남는다(iOS 18.5 이상).
목록과 방식은 simslim(https://github.com/MobAI-App/simslim, MIT, copyright Interlap)에서 가져왔다.
"""
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CATALOG = json.loads((Path(__file__).resolve().parents[1] / "_common" / "ios-services.json").read_text(encoding="utf-8"))
OFF, FEATURES = CATALOG["off"], CATALOG["features"]
# 개인이 쓰는 시뮬레이터의 서비스를 끄지 않는다
OURS = re.compile(r"^(E2E .+|Worker iOS)$")


class Problem(Exception):
    pass


def simctl(*args, check=True):
    p = subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True)
    if check and p.returncode:
        raise Problem("simctl %s 실패: %s" % (" ".join(args[:4]), (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def launchctl(udid, *args, check=True):
    return simctl("spawn", udid, "launchctl", *args, check=check)


def each(work, items):
    """simctl 은 한 번에 서비스 하나만 받는다. 차례로 하면 전부에 30초쯤 걸려 나눠서 한다"""
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(work, items))


def disabled(udid):
    return set(re.findall(r'"([^"]+)" => (?:disabled|true)', launchctl(udid, "print-disabled", "system")))


def loaded(udid):
    return {line.split()[-1] for line in launchctl(udid, "list").splitlines()[1:] if line.strip()}


def labels_of(features):
    unknown = [f for f in features if f not in FEATURES]
    if unknown:
        raise Problem("모르는 서비스 이름: %s (가능: %s)" % (", ".join(unknown), ", ".join(FEATURES)))
    return list(dict.fromkeys(label for f in features for label in FEATURES[f]))


def device(udid):
    for runtime, found in json.loads(simctl("list", "-j", "devices"))["devices"].items():
        for d in found:
            if d["udid"] == udid:
                return d, runtime
    raise Problem("시뮬레이터가 없습니다: %s" % udid)


def boot(udid):
    simctl("bootstatus", udid, "-b")


def prepare(udid, wanted_off):
    d, _ = device(udid)
    if not OURS.match(d["name"]):
        raise Problem('전용 시뮬레이터("E2E …", "Worker iOS")에서만 씁니다: %s' % d["name"])
    boot(udid)
    now = disabled(udid)
    stop, start = sorted(wanted_off - now), sorted((set(OFF) - wanted_off) & now)
    if stop or start:
        print("서비스 %d개를 끄고 %d개를 켠 뒤 다시 부팅합니다." % (len(stop), len(start)), flush=True)
        each(lambda x: launchctl(udid, "disable", "system/" + x), stop)
        each(lambda x: launchctl(udid, "enable", "system/" + x), start)
        simctl("shutdown", udid)
        boot(udid)
        now = disabled(udid)
        if now & set(OFF) != wanted_off:
            raise Problem("재부팅하니 설정이 사라졌습니다. iOS 18.5 이상이어야 합니다.")
    print("iOS 서비스: %d개 끔" % len(wanted_off))


def on(udid, features):
    labels = labels_of(features)
    off = disabled(udid)
    labels = [x for x in labels if x in off]
    if labels:
        _, runtime = device(udid)
        root = next(Path(r["runtimeRoot"]) for r in json.loads(simctl("list", "-j", "runtimes"))["runtimes"] if r["identifier"] == runtime)

        def start(label):
            launchctl(udid, "enable", "system/" + label)
            for folder in ("LaunchDaemons", "LaunchAgents"):
                job = root / "System/Library" / folder / (label + ".plist")
                if job.is_file():
                    launchctl(udid, "bootstrap", "system", str(job), check=False)
        each(start, labels)
        missing = sorted(set(labels) - loaded(udid))
        if missing:
            off_again(udid, labels)
            raise Problem("켜지지 않은 서비스: " + ", ".join(missing))
    print(json.dumps(labels))


def off_again(udid, labels):
    def stop(label):
        launchctl(udid, "disable", "system/" + label)
        launchctl(udid, "bootout", "system/" + label, check=False)   # 이미 내려가 있으면 실패한다
    each(stop, labels)


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("prepare", "on", "off"):
        sys.exit(__doc__)
    command, udid, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    try:
        if command == "prepare":
            prepare(udid, set() if rest == ["--all"] else set(OFF) - set(labels_of(rest)))
        elif command == "on":
            on(udid, rest)
        else:
            off_again(udid, [x for x in rest if x in OFF])
    except Problem as e:
        sys.exit("iOS 서비스를 바꾸지 못했습니다: %s" % e)


if __name__ == "__main__":
    main()
