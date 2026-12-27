"""실행 스크립트가 쓸 앱 설정을 셸 변수로 낸다. lib.sh 가 부른다.

사용: settings.py <ios|android> [--example]
환경변수 APP_DIR 이 있으면 설정의 앱 저장소 대신 그 폴더(워커 worktree)를 빌드한다.
"""
import os
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import app_id  # noqa: E402
import config  # noqa: E402
import mock_build  # noqa: E402


def main():
    os_name, example = sys.argv[1], "--example" in sys.argv[2:]
    try:
        cfg = config.load(need_repos=False, file=ROOT / "examples" / "config.json" if example else config.FILE)
        app = cfg[os_name]
        given = "" if example else os.environ.get("APP_DIR", "")
        root = Path(os.path.expanduser(given)).resolve() if given else app["repo"]
        if not root.is_dir():
            raise app_id.Wait("앱 폴더가 없습니다: %s" % root)
        state, found = mock_build.state(cfg, os_name, root)
        if state == "wait":
            raise app_id.Wait("앱 프로젝트가 아직 없습니다: %s" % root)
        if state != "ok":
            raise app_id.Need("%s 목 빌드가 정해지지 않아 실행하지 않습니다(%s). %s"
                              % (app_id.NAMES[os_name], mock_build.listing(found), mock_build.how(os_name)))
        out = {"APP_DIR": root}
        if os_name == "ios":
            where, scheme = app_id.ios_target(root, app)
            out.update(IOS_PROJECT_FLAG=where[0], IOS_PROJECT=where[1], IOS_SCHEME=scheme,
                       IOS_CONFIGURATION=app["configuration"],
                       APP_ID=app["app_id"] or app_id.find_ios(root, dict(app, scheme=scheme)))
        else:
            # 앱 ID 가 비어 있으면 빌드한 뒤 결과물에서 읽는다
            out.update(ANDROID_MODULE=app["module"].strip(":"), ANDROID_VARIANT=app["variant"], APP_ID=app["app_id"])
        servers = cfg["real_servers"]
        out["REAL_SERVERS"] = "-" if servers is None else " ".join(servers)
    except (config.ConfigError, app_id.Wait, app_id.Need) as e:
        sys.exit(str(e))
    for k, v in out.items():
        print("%s=%s" % (k, shlex.quote(str(v))))


main()
