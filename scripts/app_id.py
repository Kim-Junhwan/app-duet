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


def ios_configurations(project):
    """빌드 구성 이름. 워크스페이스 목록에는 없어 같은 이름의 프로젝트에서 읽는다. 읽지 못하면 []"""
    inner = project.with_suffix(".xcodeproj")
    info = xcodebuild("-list", "-project", str(inner)) if inner.exists() else {}
    return (info.get("project") or {}).get("configurations", [])


def find_ios(root, cfg):
    if not cfg["configuration"]:
        raise Wait("목 빌드를 먼저 정해야 합니다")
    # 없는 구성을 주면 xcodebuild 가 다른 구성의 값을 돌려줄 수 있다
    names = ios_configurations(xcode_project(root, cfg["project"]))
    if names and cfg["configuration"] not in names:
        raise Wait("구성 %s 가 아직 없습니다" % cfg["configuration"])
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


def android_build_file(root, cfg):
    module = root / cfg["module"].strip(":").replace(":", "/")
    files = [module / n for n in ("build.gradle.kts", "build.gradle") if (module / n).is_file()]
    if not files:
        if any((root / n).is_file() for n in ("settings.gradle.kts", "settings.gradle")):
            raise Need("모듈 %s 이 없습니다. android.module 에 앱 모듈을 적으세요" % cfg["module"])
        raise Wait("Gradle 프로젝트가 아직 없습니다")
    return files[0]


def gradle_block(text, name):
    """이름 { … } 의 안쪽. 없으면 빈 문자열"""
    m = re.search(r"\b%s\s*\{" % name, text)
    if not m:
        return ""
    depth = 1
    for i in range(m.end(), len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if not depth:
            return text[m.end():i]
    return ""


def gradle_items(block):
    """블록 바로 안의 항목 {이름: 내용}. create("mock") { … }, debug { … } 두 모양을 읽는다"""
    out, i = {}, 0
    pattern = re.compile(r"""(?:(?:create|register|getByName|named|maybeCreate)\s*\(\s*["'](\w+)["'][^)]*\)|\b(\w+))\s*\{""")
    while True:
        m = pattern.search(block, i)
        if not m:
            return out
        depth, end = 1, m.end()
        while end < len(block) and depth:
            depth += {"{": 1, "}": -1}.get(block[end], 0)
            end += 1
        out[m.group(1) or m.group(2)] = block[m.end():end - 1]
        i = end


def gradle_text(path):
    return re.sub(r"/\*.*?\*/|^\s*//.*$", "", path.read_text(encoding="utf-8"), flags=re.S | re.M)


def android_variants(path):
    """빌드 파일을 글자로 읽은 빌드 변형 후보. 스크립트로 만든 변형은 빠질 수 있다."""
    text = gradle_text(path)
    types = list(dict.fromkeys(["debug", "release", *gradle_items(gradle_block(text, "buildTypes"))]))
    flavors = list(gradle_items(gradle_block(text, "productFlavors")))
    return [f + t[0].upper() + t[1:] for f in flavors for t in types] if flavors else types


def find_android(root, cfg):
    path = android_build_file(root, cfg)
    module = path.parent
    if not cfg["variant"]:
        raise Wait("목 빌드를 먼저 정해야 합니다")
    # 한 번이라도 빌드했으면 결과물에 변형별로 확정된 값이 있다
    for meta in module.glob("build/outputs/apk/**/output-metadata.json"):
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if data.get("variantName") == cfg["variant"] and data.get("applicationId"):
            return data["applicationId"]
    if cfg["variant"] not in android_variants(path):
        raise Wait("빌드 변형 %s 가 아직 없습니다" % cfg["variant"])
    text = gradle_text(path)
    ids = re.findall(r"\bapplicationId\s*(?:=|\s)\s*[\"']([\w.]+)[\"']", text)
    if len(ids) == 1 and not re.search(r"applicationIdSuffix|productFlavors", text):
        return ids[0]
    kind = gradle_items(gradle_block(text, "buildTypes")).get(cfg["variant"], "")
    suffix = re.findall(r"\bapplicationIdSuffix\s*(?:=|\s)\s*[\"']([\w.]+)[\"']", kind)
    if len(ids) == 1 and len(suffix) == 1 and "productFlavors" not in text:
        return ids[0] + suffix[0]
    raise Wait("빌드 변형 %s 의 앱 ID 는 빌드해야 확정됩니다. 테스트를 한 번 돌리면 정해집니다" % cfg["variant"])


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
