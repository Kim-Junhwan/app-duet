"""앱 프로젝트에서 앱 ID 를 읽어 config.local.json 의 app_id 에 저장한다.

사용: python3 scripts/app_id.py [--save]
  (없음)   찾은 값을 보여 주기만 한다
  --save   비어 있는 app_id 를 채운다. 이미 적힌 값은 바꾸지 않고 다르면 알린다
출력: '<상태>\\t<내용>' 한 줄씩. 상태는 ok, found(저장 안 됨), wait(프로젝트가 아직 없음), need(사람이 정해야 함)
확실하지 않으면 추측하지 않고 need 로 알린다.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

NAMES = {"ios": "iOS", "android": "Android"}
SKIP = {"Pods", "Carthage", "DerivedData", "build", "node_modules"}


class Wait(Exception):
    """프로젝트가 아직 없다."""


class Need(Exception):
    """사람이 정해야 한다."""


def xcode_project(root, chosen):
    if chosen:
        if not (root / chosen).exists():
            raise Wait("%s 가 아직 없습니다" % chosen)
        return root / chosen
    for level in (root.glob("*"), root.glob("*/*")):
        found = [p for p in level if p.suffix in (".xcworkspace", ".xcodeproj")
                 and not any(x in SKIP or x.startswith(".") or x.endswith(".xcodeproj")
                             for x in p.relative_to(root).parts[:-1])]
        spaces = [p for p in found if p.suffix == ".xcworkspace"] or found
        if len(spaces) == 1:
            return spaces[0]
        if spaces:
            raise Need("Xcode 프로젝트가 여러 개입니다. ios.project 에 하나를 적으세요: "
                       + ", ".join(sorted(str(p.relative_to(root)) for p in spaces)))
    raise Wait("Xcode 프로젝트가 아직 없습니다")


def xcodebuild(*args):
    try:
        p = subprocess.run(["xcodebuild", *args, "-json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, encoding="utf-8", timeout=300)
        # 앞에 경고 줄이 붙을 수 있어 JSON 이 시작하는 줄부터 읽는다
        m = re.search(r"^[\[{]", p.stdout, re.M)
        if p.returncode == 0 and m:
            return json.loads(p.stdout[m.start():])
        reason = (p.stderr or p.stdout).strip().splitlines()[-1:] or ["알 수 없는 오류"]
    except FileNotFoundError:
        reason = ["Xcode 가 없습니다"]
    except (subprocess.TimeoutExpired, ValueError) as e:
        reason = [str(e)]
    raise Need("xcodebuild 로 읽지 못했습니다: " + reason[0])


def ios_target(root, cfg):
    """(xcodebuild 의 프로젝트 인자, 스킴)"""
    project = xcode_project(root, cfg["project"])
    where = ["-workspace" if project.suffix == ".xcworkspace" else "-project", str(project)]
    scheme = cfg["scheme"]
    if not scheme:
        info = xcodebuild("-list", *where)
        schemes = (info.get("workspace") or info.get("project") or {}).get("schemes", [])
        if len(schemes) != 1:
            raise Need("ios.scheme 에 목 빌드 스킴을 적으세요. 있는 스킴: " + (", ".join(schemes) or "없음"))
        scheme = schemes[0]
    return where, scheme


def find_ios(root, cfg):
    where, scheme = ios_target(root, cfg)
    ids = {x["buildSettings"].get("PRODUCT_BUNDLE_IDENTIFIER")
           for x in xcodebuild("-showBuildSettings", *where, "-scheme", scheme,
                               "-configuration", cfg["configuration"], "-sdk", "iphonesimulator")
           if x["buildSettings"].get("PRODUCT_TYPE") == "com.apple.product-type.application"}
    ids.discard(None)
    ids.discard("")
    if len(ids) != 1:
        raise Need("스킴 %s 에서 앱 ID 를 하나로 정할 수 없습니다(%s). ios.app_id 에 직접 적으세요"
                   % (scheme, ", ".join(sorted(ids)) or "앱 타깃 없음"))
    return ids.pop()


def find_android(root, cfg):
    module = root / cfg["module"].strip(":").replace(":", "/")
    files = [module / n for n in ("build.gradle.kts", "build.gradle") if (module / n).is_file()]
    if not files:
        if any((root / n).is_file() for n in ("settings.gradle.kts", "settings.gradle")):
            raise Need("모듈 %s 이 없습니다. android.module 에 앱 모듈을 적으세요" % cfg["module"])
        raise Wait("Gradle 프로젝트가 아직 없습니다")
    # 한 번이라도 빌드했으면 결과물에 변형별로 확정된 값이 있다
    for meta in module.glob("build/outputs/apk/**/output-metadata.json"):
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if data.get("variantName") == cfg["variant"] and data.get("applicationId"):
            return data["applicationId"]
    text = re.sub(r"/\*.*?\*/|^\s*//.*$", "", files[0].read_text(encoding="utf-8"), flags=re.S | re.M)
    ids = re.findall(r"\bapplicationId\s*(?:=|\s)\s*[\"']([\w.]+)[\"']", text)
    if len(ids) == 1 and not re.search(r"applicationIdSuffix|productFlavors", text):
        return ids[0]
    raise Need("빌드 변형 %s 의 앱 ID 는 빌드해야 확정됩니다. 한 번 빌드한 뒤 다시 실행하거나 "
               "android.app_id 에 직접 적으세요" % cfg["variant"])


FIND = {"ios": find_ios, "android": find_android}


def detect(cfg, os_name, *roots):
    """먼저 찾은 프로젝트의 앱 ID. 앞에 준 경로(워커 worktree)를 먼저 본다."""
    waits = []
    for root in roots:
        if not root.is_dir():
            waits.append("앱 저장소가 아직 없습니다(%s)" % root)
            continue
        try:
            return FIND[os_name](root, cfg[os_name])
        except Wait as e:
            waits.append(str(e))
    raise Wait(waits[-1])


def save(os_name, app_id):
    raw = json.loads(config.FILE.read_text(encoding="utf-8"))
    raw[os_name]["app_id"] = app_id
    config.FILE.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fill(cfg, extra=None):
    """비어 있는 app_id 를 채운다. 결과를 (os, 상태, 내용) 으로 돌려준다."""
    out = []
    for o in config.OSES:
        if cfg[o]["app_id"]:
            continue
        try:
            value = detect(cfg, o, *(extra or {}).get(o, []), cfg[o]["repo"])
            save(o, value)
            cfg[o]["app_id"] = value
            out.append((o, "ok", value))
        except Wait as e:
            out.append((o, "wait", str(e)))
        except Need as e:
            out.append((o, "need", str(e)))
    return out


def main():
    try:
        cfg = config.load(need_repos=False)
    except config.ConfigError as e:
        sys.exit("[app_id] %s" % e)
    if "--save" in sys.argv[1:]:
        fill(cfg)
    for o in config.OSES:
        saved = cfg[o]["app_id"]
        try:
            value = detect(cfg, o, cfg[o]["repo"])
        except Wait as e:
            print("%s\t%s 앱 ID: %s" % (("ok", NAMES[o], saved) if saved else ("wait", NAMES[o], e)))
            continue
        except Need as e:
            print("%s\t%s 앱 ID: %s" % (("ok", NAMES[o], saved) if saved else ("need", NAMES[o], e)))
            continue
        if not saved:
            print("found\t%s 앱 ID: %s" % (NAMES[o], value))
        elif saved == value:
            print("ok\t%s 앱 ID: %s" % (NAMES[o], saved))
        else:
            print("need\t%s 앱 ID 가 다릅니다. 설정: %s, 프로젝트: %s. 맞는 값을 %s.app_id 에 적으세요"
                  % (NAMES[o], saved, value, o))


if __name__ == "__main__":
    main()
