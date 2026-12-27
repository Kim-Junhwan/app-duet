#!/usr/bin/env bash
# Android 에뮬레이터 한 대에서 e2e 테스트를 돌린다. 앱 빌드와 설치, 목 서버까지 맡는다.
#
# 사용: e2e/scripts/test-android.sh <대상>... [옵션]
# 대상
#   T4             task 하나
#   <요청>          그 요청 폴더 전부
#   <요청>/T4, 파일  파일 하나
#   all            모든 요청(예제 제외)
#   last-failed    지난 실행에서 실패한 파일
#   example        환경 확인용 예제 앱
# 옵션
#   --app-dir <폴더>   빌드할 앱 폴더(워커 worktree). 기본은 config.local.json 의 android.repo
#   --no-build        빌드와 설치를 건너뛴다. 기본은 매번 빌드해 지금 코드로 판정한다
#   --device <시리얼> 쓸 기기. 기본은 전용 에뮬레이터 E2E_<기기>_API<레벨>(없으면 만들고, 꺼져 있으면 켠다)
#   --retry <횟수>     실패한 테스트를 다시 돌리는 횟수(기본 0)
#   --mock-port <포트> 목 서버 포트. 기본은 빈 포트에 새로 띄우고 끝나면 내린다
#   --wait <초>        기기를 다른 실행이 쓸 때 기다리는 최대 시간(기본 1800, 0 이면 바로 멈춤)
#   --no-window       에뮬레이터를 창 없이 켠다
# 켠 에뮬레이터는 끝나도 켜 둔다. 끄기: adb -s <시리얼> emu kill
# 종료 코드: 0 통과, 1 테스트 실패, 2 환경 오류(앱 판정 아님)
# 결과: reports/runs/<시각>-android/ (summary.md 부터 본다)
PLATFORM=android
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
API="$(prop android.api)"
AVD="E2E_$(prop android.device)_API$API"
sh_() { adb -s "$ANDROID_SERIAL" shell "$@" </dev/null | tr -d '\r'; }

# 켜져 있는 에뮬레이터 중 이 AVD 인 것의 시리얼. adb emu avd name 은 멈출 때가 있어 프로세스 인자로 찾는다.
avd_serial() {
  ps -axo command= | awk -v avd="$1" '/qemu-system/ {
    a = p = ""
    for (i = 1; i < NF; i++) { if ($i == "-avd") a = $(i + 1); if ($i == "-port") p = $(i + 1) }
    if (a == avd && p != "") found = "emulator-" p } END { print found }'
}
serial_avd() {
  ps -axo command= | awk -v port="${1#emulator-}" '/qemu-system/ {
    a = p = ""
    for (i = 1; i < NF; i++) { if ($i == "-avd") a = $(i + 1); if ($i == "-port") p = $(i + 1) }
    if (p == port) found = a } END { print found }'
}

create_avd() {
  local abi=x86_64 image tools="$ANDROID_HOME/cmdline-tools/latest/bin"
  # Rosetta 터미널에서도 실제 칩을 본다
  [[ "$(sysctl -n hw.optional.arm64 2>/dev/null)" != 1 ]] || abi=arm64-v8a
  image="system-images;android-$API;$(prop android.image);$abi"
  [[ -x "$tools/avdmanager" ]] || fail "avdmanager 가 없습니다. Android Studio → SDK Manager → SDK Tools → Command-line Tools 를 설치하세요."
  [[ -d "$ANDROID_HOME/${image//;//}" ]] || fail "에뮬레이터 이미지가 없습니다. 설치: \"$tools/sdkmanager\" \"$image\""
  echo no | "$tools/avdmanager" create avd -n "$AVD" -k "$image" -d "$(prop android.device)" >"$RUN_DIR/avd.log" 2>&1 \
    || fail "에뮬레이터를 만들지 못했습니다(${RUN_DIR#"$ROOT"/}/avd.log)."
  log "전용 에뮬레이터 $AVD 를 만들었습니다."
}

start_emulator() {
  local port devices avds pid waited=0 opts=(-no-snapshot -no-audio -no-boot-anim)
  [[ -x "$ANDROID_HOME/emulator/emulator" ]] || fail "Android 에뮬레이터가 없습니다. Android Studio → SDK Manager 에서 설치하세요."
  avds="$("$ANDROID_HOME/emulator/emulator" -list-avds 2>/dev/null)"
  grep -qx "$AVD" <<<"$avds" || create_avd
  [[ $WINDOW == 1 ]] || opts+=(-no-window)
  devices="$(adb devices)"
  for ((port = 5554; port <= 5680; port += 2)); do
    ! grep -q "^emulator-$port" <<<"$devices" && ! listening "$port" && ! listening $((port + 1)) && break
  done
  ANDROID_SERIAL="emulator-$port"
  log "에뮬레이터 $AVD 를 켭니다($ANDROID_SERIAL)."
  # 새 세션으로 띄워 Ctrl+C 나 터미널 종료에 함께 꺼지지 않게 한다
  python3 -I -c 'import os, sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' \
    "$ANDROID_HOME/emulator/emulator" -avd "$AVD" -port "$port" "${opts[@]}" </dev/null >"$RUN_DIR/boot.log" 2>&1 &
  pid=$!
  until [[ "$(adb -s "$ANDROID_SERIAL" shell getprop sys.boot_completed 2>/dev/null </dev/null | tr -d '\r')" == 1 ]]; do
    kill -0 "$pid" 2>/dev/null || fail "에뮬레이터가 시작하지 못했습니다(${RUN_DIR#"$ROOT"/}/boot.log)."
    (( waited < 300 )) || fail "에뮬레이터 부팅이 300초 안에 끝나지 않았습니다."
    sleep 2; waited=$((waited + 2))
  done
}

# 화면이 실행마다 같고 애니메이션, 화면 꺼짐, 시스템 오류 창이 테스트를 방해하지 않게 한다. 전용 에뮬레이터에만 하고 되돌리지 않는다.
prepare_device() {
  local s
  for s in "global window_animation_scale 0" "global transition_animation_scale 0" "global animator_duration_scale 0" \
           "global stay_on_while_plugged_in 7" "global hide_error_dialogs 1" "system accelerometer_rotation 0" \
           "system user_rotation 0" "system font_scale 1.0" "global package_verifier_enable 0"; do
    # shellcheck disable=SC2086
    sh_ settings put $s
  done
  sh_ cmd uimode night no >/dev/null || true
  sh_ input keyevent KEYCODE_WAKEUP; sh_ wm dismiss-keyguard
}

# 앱이 남기는 로그를 실행하는 동안 받는다. 지금부터의 것만 받고, 앱의 사용자 번호(uid)로 거른다.
start_app_log() {
  local uid
  uid="$(sh_ pm list packages -U "$APP_ID" | sed -n "s/^package:$APP_ID uid:\([0-9]*\).*/\1/p")"
  [[ -n "$uid" ]] || { warn "앱의 uid 를 몰라 앱 로그를 받지 않습니다."; return 0; }
  adb -s "$ANDROID_SERIAL" logcat -b main,crash -v epoch -v printable --uid="$uid" -T "$(sh_ date +%s.%N | cut -c1-14)" \
    </dev/null >"$RUN_DIR/app.logcat" 2>"$RUN_DIR/logcat-error.log" &
  LOG_PID=$!
  sleep 0.5
  if kill -0 "$LOG_PID" 2>/dev/null; then return 0; fi
  warn "앱 로그를 받지 못하고 있습니다(${RUN_DIR#"$ROOT"/}/logcat-error.log). 테스트는 계속합니다."
}

# 고른 이름이 아니라 실제로 실행할 앱을 본다. 인자: APK
require_mock_build() {
  local tool="$ANDROID_HOME/cmdline-tools/latest/bin/apkanalyzer" manifest
  [[ -x "$tool" ]] || fail "apkanalyzer 가 없습니다. Android Studio → SDK Manager → SDK Tools → Command-line Tools 를 설치하세요."
  manifest="$("$tool" manifest print "$1" 2>"$RUN_DIR/apkanalyzer.log")" || fail "앱의 매니페스트를 읽지 못했습니다(${RUN_DIR#"$ROOT"/}/apkanalyzer.log)."
  rm -f "$RUN_DIR/apkanalyzer.log"
  python3 -I -c '
import sys, xml.etree.ElementTree as E
a = "{http://schemas.android.com/apk/res/android}"
ok = any(m.get(a + "name") == "E2EMockBuild" and m.get(a + "value") == "true" for m in E.fromstring(sys.stdin.read()).findall("application/meta-data"))
sys.exit(0 if ok else 1)' <<<"$manifest" || not_mock
}

build_and_install() {
  local task meta apk id
  # debug → Debug, freeMock → FreeMock
  task=":$ANDROID_MODULE:assemble$(tr '[:lower:]' '[:upper:]' <<<"${ANDROID_VARIANT:0:1}")${ANDROID_VARIANT:1}"
  log "빌드: $task"
  (cd "$APP_DIR" && ./gradlew "$task") >"$RUN_DIR/build.log" 2>&1 \
    || { grep -E '^e: |^FAILURE|What went wrong|error:' -A3 "$RUN_DIR/build.log" | tail -n 25 >&2; fail "앱 빌드 실패(${RUN_DIR#"$ROOT"/}/build.log)."; }
  meta="$(python3 -I - "$APP_DIR/${ANDROID_MODULE//:/\/}/build/outputs/apk" "$ANDROID_VARIANT" <<'P'
import json, sys
from pathlib import Path
for f in Path(sys.argv[1]).glob("**/output-metadata.json"):
    d = json.loads(f.read_text(encoding="utf-8"))
    if d.get("variantName") == sys.argv[2]:
        # ABI 별로 나눈 빌드면 모든 기기에 맞는 것(필터 없음)을 고른다
        e = next((e for e in d["elements"] if not e.get("filters")), None)
        if e:
            print(d["applicationId"], f.parent / e["outputFile"], sep="\t")
            break
P
)"
  IFS=$'\t' read -r id apk <<<"$meta"
  [[ -n "$apk" ]] || fail "빌드 변형 $ANDROID_VARIANT 의 APK 를 찾지 못했습니다. config.local.json 의 android.module, android.variant 를 확인하세요."
  [[ -z "$APP_ID" || "$APP_ID" == "$id" ]] || fail "빌드한 앱 ID($id)가 설정($APP_ID)과 다릅니다. config.local.json 을 확인하세요."
  APP_ID="$id"
  require_mock_build "$apk"
  adb -s "$ANDROID_SERIAL" install -r "$apk" >"$RUN_DIR/install.log" 2>&1 || fail "앱을 설치하지 못했습니다: $(tail -n 1 "$RUN_DIR/install.log")"
}

e2e_begin "$@"
command -v adb >/dev/null || fail "adb 가 없습니다. Android SDK 를 설치하거나 ANDROID_HOME 을 지정하세요."
dedicated=""
ANDROID_SERIAL="$DEVICE"
if [[ -z "$ANDROID_SERIAL" ]]; then
  dedicated=1
  lock_device "$AVD"
  ANDROID_SERIAL="$(avd_serial "$AVD")"
  [[ -n "$ANDROID_SERIAL" ]] || start_emulator
fi
export ANDROID_SERIAL
lock_device "$ANDROID_SERIAL"
[[ "$(adb -s "$ANDROID_SERIAL" get-state 2>/dev/null)" == device ]] || fail "기기 $ANDROID_SERIAL 에 연결할 수 없습니다."
# mobilecli 는 에뮬레이터를 AVD 이름으로 부른다
DEVICE_ID="$ANDROID_SERIAL"
if [[ "$ANDROID_SERIAL" == emulator-* ]]; then
  DEVICE_ID="$(serial_avd "$ANDROID_SERIAL")"
  [[ -n "$DEVICE_ID" ]] || fail "$ANDROID_SERIAL 의 AVD 이름을 알 수 없습니다."
fi
[[ -z "$dedicated" ]] || prepare_device
if [[ $BUILD == 1 ]]; then build_and_install
else
  [[ -n "$APP_ID" ]] || fail "config.local.json 의 android.app_id 가 비어 있습니다. --no-build 를 빼면 빌드해서 알아냅니다."
  installed="$(sh_ pm path "$APP_ID" | sed -n 's/^package://p' | sed -n '/base.apk$/p')"
  [[ -n "$installed" ]] || fail "$APP_ID 가 설치돼 있지 않습니다. --no-build 를 빼세요."
  adb -s "$ANDROID_SERIAL" pull "$installed" "$RUN_DIR/installed.apk" >/dev/null 2>&1 || fail "설치된 앱을 읽지 못했습니다."
  require_mock_build "$RUN_DIR/installed.apk"
  rm -f "$RUN_DIR/installed.apk"
fi
start_mock
adb -s "$ANDROID_SERIAL" reverse "tcp:$APP_MOCK_PORT" "tcp:$MOCK_PORT" >/dev/null || fail "기기와 목 서버를 잇지 못했습니다(adb reverse)."
device_cleanup() {
  sh_ am force-stop "$APP_ID"
  adb -s "$ANDROID_SERIAL" reverse --remove "tcp:$APP_MOCK_PORT"
} >/dev/null 2>&1
write_meta "$DEVICE_ID, Android $(sh_ getprop ro.build.version.release) (API $(sh_ getprop ro.build.version.sdk))"
run_and_finish
