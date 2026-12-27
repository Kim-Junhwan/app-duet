"""Android 앱 로그(logcat)와 크래시, 응답 없음(ANR) 보고서를 읽는다. logs.py 가 부른다.

기기 시계는 Mac 과 조금 다르다. 모두 Mac 시각(ms)으로 바꿔 돌려준다.
"""
import os
import re
import subprocess
import time
from datetime import datetime

LINE = re.compile(r"^\s*(\d+\.\d+)\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(.*?)\s*: (.*)$")
LEVELS = {"W": "경고 ", "E": "오류 ", "F": "심각 "}
# 앱 프로세스 안에서 Android 가 남기는 것. app.log 에는 남기고 timeline 에서만 뺀다. 크래시는 보고서로 따로 넣는다
SYSTEM_TAGS = re.compile(
    r"^(AndroidRuntime|DEBUG|libc|Process|System|art|ziparchive|nativeloader|linker|CompatibilityChangeReporter|GraphicsEnvironment"
    r"|OpenGLRenderer|HWUI|skia|Gralloc\w*|EGL_emulation|libEGL|eglCodecCommon|HostConnection|goldfish.*|TrafficStats|Choreographer|ViewRootImpl.*"
    r"|VRI\[.*|InsetsController|InsetsSourceConsumer|InputMethodManager|ImeTracker|WindowOnBackDispatcher|WindowManager|Surface\w*"
    r"|BufferQueue.*|BLASTBufferQueue.*|ProfileInstaller|ApplicationLoaders|LoadedApk|NetworkSecurityConfig|WebViewFactory|cr_.*"
    r"|devicekit|JsonRpcSocketServer"  # 앱 안에 들어가는 기기 조작 도구(mobilecli)
    r"|StudioAgent|AutofillManager|ActivityThread|DisplayManager|Compose Focus)$")
CRASH_TAGS = ("data_app_crash", "data_app_native_crash", "data_app_anr")
LIBRARY = re.compile(r"^(android|androidx|java|javax|kotlin|kotlinx|dalvik|sun|libcore|com\.android|com\.google\.android)\.")


def shell(command):
    p = subprocess.run(["adb", "-s", os.environ["ANDROID_SERIAL"], "shell", command], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=30)
    return p.stdout.replace("\r", "")


def device_clock():
    """(기기 시계가 앞선 ms, 시간대 '+0900')"""
    before = time.time()
    try:
        now, zone = shell("date '+%s.%N %z'").split()
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0, time.strftime("%z")
    return (float(now) - (before + time.time()) / 2) * 1000, zone


def app_log(path, app, ahead):
    """[(시각, 등급, 태그, 내용, pid, 앱이 직접 남긴 것인지)]. 여러 줄짜리 기록은 하나로 합친다"""
    out, last = [], None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = LINE.match(line)
        if not m:
            continue
        at, pid, tid, level, tag, text = m.groups()
        key = (at, pid, tid, level, tag)
        if key == last:
            out[-1][3] += "\n" + text
            continue
        last = key
        # 실행 환경(ART)은 프로세스 이름의 끝 15자를 태그로 쓴다
        own = not SYSTEM_TAGS.match(tag) and tag != app[-15:]
        out.append([float(at) * 1000 - ahead, LEVELS.get(level, ""), tag, text, pid, own])
    return out


def reports(app, since, ahead, zone, log):
    """이 실행 동안 난 이 앱의 크래시와 ANR. [(시각, 종류, 본문)]"""
    out = []
    for tag in CRASH_TAGS:
        try:
            text = shell("dumpsys dropbox --print " + tag)
        except (OSError, subprocess.SubprocessError):
            continue
        for part in re.split(r"^={20,}\n", text, flags=re.M)[1:]:
            head, _, body = part.partition("\n")
            m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) " + tag + r"\b", head)
            who = re.search(r"^Process: (\S+)", body, re.M)
            if not m or not who or who.group(1).split(":")[0] != app:
                continue
            at = datetime.strptime(m.group(1) + zone, "%Y-%m-%d %H:%M:%S%z").timestamp() * 1000 - ahead
            if at + 1000 < since:
                continue
            # 보고서 시각은 초 단위다. 그 1초 안에 앱이 남긴 마지막 로그 시각으로 맞춘다
            pid = re.search(r"^PID: (\d+)", body, re.M)
            near = [r[0] for r in log if pid and r[4] == pid.group(1) and at <= r[0] < at + 1000]
            out.append((max(near) if near else at + 999, tag, body))
    return sorted(out, key=lambda x: x[0])


def app_frame(lines, app):
    """앱 코드에서 가장 가까운 줄. 'MainActivity.onCreate (MainActivity.kt:57)'"""
    frames = [m.groups() for m in (re.match(r"\s*at ([\w.$]+)\(([^)]*)\)", x) for x in lines) if m]
    mine = ".".join(app.split(".")[:2]) + "."
    found = [f for f in frames if f[0].startswith(mine)] or [f for f in frames if not LIBRARY.match(f[0])]
    return ", %s (%s)" % (".".join(found[0][0].split(".")[-2:]), found[0][1]) if found else ""


def describe(tag, body, app):
    if tag == "data_app_native_crash":
        m = re.search(r"signal \d+ \((\w+)\)", body)
        why = re.search(r"^Abort message: (.*)$", body, re.M)
        frames = re.findall(r"^\s*#\d+ pc \w+\s+(.*?)(?: \(BuildId.*)?$", body, re.M)
        mine = [f for f in frames if "/data/app/" in f] or frames
        return "네이티브 크래시 %s%s%s" % (m.group(1) if m else "", ", " + why.group(1) if why else "", ", " + mine[0] if mine else "")
    if tag == "data_app_anr":
        m = re.search(r"^Subject: (.*)$", body, re.M)
        main = re.search(r'^"main" .*?(?=^\s*$)', body, re.M | re.S)
        # 괄호 안은 창 이름과 입력 좌표라 길기만 하다. 전체는 crash/ 의 보고서에 있다
        waited = re.search(r"Waited \d+ms", m.group(1)) if m else None
        why = m.group(1).split(" (")[0] + (", " + waited.group(0) if waited else "") if m else ""
        return "응답 없음(ANR)%s%s" % (": " + why if why else "", app_frame(main.group(0).splitlines(), app) if main else "")
    stack = body.partition("\n\n")[2].strip()
    first = stack.splitlines()[0] if stack else "알 수 없는 오류"
    # 감싼 예외면 맨 안쪽이 원인이다
    cause = re.split(r"^Caused by: ", stack, flags=re.M)
    where = app_frame(cause[-1].splitlines(), app) or app_frame(stack.splitlines(), app)
    return first + (" ← " + cause[-1].splitlines()[0] if len(cause) > 1 else "") + where
