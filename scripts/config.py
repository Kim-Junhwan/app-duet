"""config.local.json 읽기. 형식은 config.example.json. 상대 경로는 이 저장소 기준이다."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "config.local.json"
OSES = ("ios", "android")


class ConfigError(Exception):
    pass


# 비워 둘 수 있는 앱 프로젝트 값과 기본값. app_id 는 scripts/app_id.py 가 채운다.
# 목 빌드(scheme, configuration, variant)는 기본값을 두지 않는다. 추측한 빌드가 운영 서버를 볼 수 있다(scripts/mock_build.py)
APP = {"ios": {"project": "", "scheme": "", "configuration": "", "mock_build": "", "app_id": ""},
       "android": {"module": "app", "variant": "", "mock_build": "", "app_id": ""}}


def load(need_repos=True, file=FILE):
    """need_repos=False 는 앱 저장소를 만들기 전에도 읽을 수 있게 한다."""
    if not file.is_file():
        raise ConfigError("config.local.json 이 없습니다. config.example.json 을 복사해 앱 저장소 경로를 적으세요.")
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
        out = {"worker_agent": raw["worker_agent"],
               "worktree_root": Path(os.path.expanduser(raw["worktree_root"])).resolve()}
        # 목 빌드가 부르면 안 되는 운영, 개발 서버의 도메인이나 IP. None 은 아직 묻지 않은 것, [] 는 없다고 답한 것
        out["real_servers"] = None if raw.get("real_servers") is None else [str(x) for x in raw["real_servers"]]
        for o in OSES:
            c = raw[o]
            repo = (ROOT / os.path.expanduser(c["repo"])).resolve()
            out[o] = {"repo": repo, "base_branch": c["base_branch"], "port": int(c["worker_mock_port"])}
            out[o].update({k: str(c.get(k, v)) for k, v in APP[o].items()})
            if need_repos and not (repo / ".git").exists():
                raise ConfigError("config.local.json 의 %s.repo 가 git 저장소가 아닙니다: %s" % (o, repo))
    except (ValueError, KeyError, TypeError) as e:
        raise ConfigError("config.local.json 형식이 잘못됐습니다(%s). config.example.json 과 비교하세요." % e)
    return out
