"""config.local.json 의 앱 저장소 경로로 리더 차단 설정(.claude/settings.local.json)을 만든다.

사용: python3 scripts/configure.py [--check]
리더 세션은 앱 저장소와 워커 worktree 를 읽거나 고칠 수 없게 된다. 기존 개인 설정은 유지한다.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

TARGET = config.ROOT / ".claude" / "settings.local.json"
# sandbox 밖에서 돌아야 하는 빌드, 기기, 도구 명령. 명령 전체가 이 모양일 때만 적용된다.
EXCLUDED = ["xcodebuild *", "xcrun *", "adb *", "orca *", "scripts/task.sh *", "scripts/init.sh", "scripts/init.sh *", "mock-server/mock.sh *",
            "e2e/scripts/test-ios.sh *", "e2e/scripts/test-android.sh *"]


def add(target, key, values):
    items = target.setdefault(key, [])
    items += [v for v in values if v not in items]


def build(cfg, current):
    s = json.loads(json.dumps(current))
    home = Path.home().resolve()
    blocked = []
    for o in config.OSES:
        repo = cfg[o]["repo"]
        if repo == config.ROOT or repo in config.ROOT.parents:
            raise config.ConfigError("%s.repo 는 이 저장소의 바깥 형제 폴더여야 합니다: %s" % (o, repo))
        blocked += [repo, cfg["worktree_root"] / repo.name]
    rules, reads = [], []
    for p in blocked:
        in_home = home in p.parents
        short = "~/" + str(p.relative_to(home)) if in_home else str(p)
        # 권한 규칙의 절대 경로는 // 로 시작한다. 한 개면 설정 파일 기준 경로가 된다.
        rule = short if in_home else "/" + short
        rules += ["Read(%s/**)" % rule, "Edit(%s/**)" % rule]
        reads.append(short)
    android = cfg["android"]["repo"]
    gradle = ["%s/gradlew *" % android, "%s/%s/*/gradlew *" % (cfg["worktree_root"], android.name)]
    add(s.setdefault("permissions", {}), "deny", rules)
    box = s.setdefault("sandbox", {})
    box["enabled"] = True
    box["allowUnsandboxedCommands"] = False
    add(box.setdefault("filesystem", {}), "denyRead", reads)
    add(box, "excludedCommands", EXCLUDED + gradle)
    box.setdefault("network", {})["allowLocalBinding"] = True
    return s


def main():
    try:
        current = json.loads(TARGET.read_text(encoding="utf-8")) if TARGET.exists() else {}
        wanted = build(config.load(need_repos=False), current)
    except config.ConfigError as e:
        sys.exit("[configure] %s" % e)
    except ValueError as e:
        sys.exit("[configure] %s 를 읽을 수 없습니다: %s" % (TARGET, e))
    if wanted == current:
        print("[configure] 리더 차단 설정이 최신입니다.")
    elif "--check" in sys.argv[1:]:
        sys.exit("[configure] 리더 차단 설정이 없거나 오래됐습니다. python3 scripts/configure.py 를 실행하세요.")
    else:
        TARGET.write_text(json.dumps(wanted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("[configure] %s 를 갱신했습니다. Claude 세션을 다시 시작하세요." % TARGET.relative_to(config.ROOT))


main()
