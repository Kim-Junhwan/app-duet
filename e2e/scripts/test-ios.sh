#!/usr/bin/env bash
# iOS 시뮬레이터 한 대에서 e2e 테스트를 돌린다. 앱 빌드와 설치, 목 서버까지 맡는다.
#
# 사용: e2e/scripts/test-ios.sh <대상>... [옵션]
# 대상
#   T4             task 하나
#   <요청>          그 요청 폴더 전부
#   <요청>/T4, 파일  파일 하나
#   all            모든 요청(예제 제외)
#   last-failed    지난 실행에서 실패한 파일
#   example        환경 확인용 예제 앱
# 옵션
#   --app-dir <폴더>   빌드할 앱 폴더(워커 worktree). 기본은 config.local.json 의 ios.repo
#   --no-build        빌드와 설치를 건너뛴다. 기본은 매번 빌드해 지금 코드로 판정한다
#   --device <udid> 쓸 시뮬레이터. 기본은 전용 시뮬레이터 "E2E <기기>"(없으면 만든다)
#   --all-services   iOS 서비스를 모두 켜고 돌린다. 꺼진 서비스 때문에 실패했는지 볼 때 쓴다
#   --retry <횟수>     실패한 테스트를 다시 돌리는 횟수(기본 0)
#   --mock-port <포트> 목 서버 포트. 기본은 빈 포트에 새로 띄우고 끝나면 내린다
#   --wait <초>        기기를 다른 실행이 쓸 때 기다리는 최대 시간(기본 1800, 0 이면 바로 멈춤)
# 종료 코드: 0 통과, 1 테스트 실패, 2 환경 오류(앱 판정 아님)
# 결과: reports/runs/<시각>-ios/ (summary.md 부터 본다)
PLATFORM=ios
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

# 전용 시뮬레이터를 찾거나 만들어 DEVICE_ID 에 채운다. 개인이 쓰는 시뮬레이터는 건드리지 않는다.
find_simulator() {
  local type name
  type="$(prop ios.device)"; name="E2E $type"
  DEVICE_ID="$(xcrun simctl list -j devices available | python3 -I -c '
import json, sys
print(next((d["udid"] for v in json.load(sys.stdin)["devices"].values() for d in v if d["name"] == sys.argv[1]), ""))' "$name")"
  [[ -z "$DEVICE_ID" ]] || return 0
  # 런타임을 주지 않으면 이 기기를 지원하는 가장 새 런타임을 쓴다
  DEVICE_ID="$(xcrun simctl create "$name" "$type")" || fail "시뮬레이터 $name 을 만들지 못했습니다. iOS 런타임을 확인하세요."
  log "전용 시뮬레이터 $name 을 만들었습니다($DEVICE_ID)."
}

boot() {
  xcrun simctl bootstatus "$DEVICE_ID" -b >"$RUN_DIR/boot.log" 2>&1 || fail "시뮬레이터를 켜지 못했습니다(${RUN_DIR#"$ROOT"/}/boot.log)."
}

# 전용 시뮬레이터의 백그라운드 서비스를 꺼 메모리를 줄인다. --device 로 준 시뮬레이터는 바꾸지 않는다.
# 테스트에 필요한 것은 _common/fixtures.ts 가 테스트마다 켠다. 부팅할 때부터 켜야 하는 것(BOOT_SERVICES)만 여기서 켜 둔다.
set_services() {
  local arg=(${BOOT_SERVICES[@]+"${BOOT_SERVICES[@]}"}) out
  [[ $ALL_SERVICES == 0 ]] || arg=(--all)
  if out="$(python3 -I "$E2E_DIR/scripts/ios_services.py" prepare "$DEVICE_ID" ${arg[@]+"${arg[@]}"} 2>&1)"; then
    log "$(tail -n 1 <<<"$out")"
    [[ $ALL_SERVICES == 1 ]] || SERVICES_OFF=1
  else fail "$out"; fi
}

# 앱이 볼 목 서버 주소. 시뮬레이터 전역 설정이라 앱 데이터를 지워도 남는다.
set_mock_url() { xcrun simctl spawn "$DEVICE_ID" defaults write -g MockServerURL -string "http://localhost:$MOCK_PORT" 2>/dev/null; }

# 앱 자신의 로그(Logger, os_log), NSLog, Swift 오류 문구, 시스템 오류만 받는다. 전부 받으면 10초에 5MB 쯤 쌓인다. print 는 잡히지 않는다.
start_app_log() {
  local app _
  app="$(basename "$(xcrun simctl get_app_container "$DEVICE_ID" "$APP_ID" app 2>/dev/null)")"
  xcrun simctl spawn "$DEVICE_ID" log stream --style ndjson --level debug --predicate "processImagePath CONTAINS \"/$app/\" AND (senderImagePath CONTAINS \"/$app/\" OR messageType == error OR messageType == fault OR (subsystem == \"\" AND senderImagePath ENDSWITH \"/Foundation\") OR senderImagePath ENDSWITH \"/libswiftCore.dylib\")" \
    >"$RUN_DIR/app.ndjson" 2>&1 &
  LOG_PID=$!
  # 안내 줄이 나오면 받기 시작한 것이다
  for _ in $(seq 50); do [[ ! -s "$RUN_DIR/app.ndjson" ]] || return 0; sleep 0.2; done
  warn "앱 로그를 받지 못하고 있습니다. 테스트는 계속합니다."
}

# 고른 이름이 아니라 실제로 실행할 앱을 본다. 인자: .app 폴더
require_mock_build() {
  [[ "$(/usr/libexec/PlistBuddy -c 'Print :E2EMockBuild' "$1/Info.plist" 2>/dev/null)" =~ ^(YES|true)$ ]] || not_mock
}

build_and_install() {
  local out app="" a
  out="$ROOT/.work/build/ios-$(shasum <<<"$APP_DIR" | cut -c1-8)"
  log "빌드: 스킴 $IOS_SCHEME, 구성 $IOS_CONFIGURATION"
  xcodebuild "$IOS_PROJECT_FLAG" "$IOS_PROJECT" -scheme "$IOS_SCHEME" -configuration "$IOS_CONFIGURATION" \
    -destination "id=$DEVICE_ID" -derivedDataPath "$out" build >"$RUN_DIR/build.log" 2>&1 \
    || { grep -E 'error:|BUILD FAILED' "$RUN_DIR/build.log" | tail -n 20 >&2; fail "앱 빌드 실패(${RUN_DIR#"$ROOT"/}/build.log)."; }
  for a in "$out/Build/Products/$IOS_CONFIGURATION-iphonesimulator"/*.app; do
    [[ "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$a/Info.plist" 2>/dev/null)" == "$APP_ID" ]] && app="$a"
  done
  [[ -n "$app" ]] || fail "빌드 결과에 $APP_ID 앱이 없습니다. config.local.json 의 ios.app_id 와 스킴을 확인하세요."
  require_mock_build "$app"
  xcrun simctl install "$DEVICE_ID" "$app" || fail "앱을 설치하지 못했습니다."
}

e2e_begin "$@"
if [[ -n "$DEVICE" ]]; then DEVICE_ID="$DEVICE"
else
  # 두 실행이 동시에 같은 이름의 시뮬레이터를 만들지 않게 한다
  until try_lock create-simulator; do sleep 1; done
  find_simulator
  unlock create-simulator
fi
lock_device "$DEVICE_ID"
boot
if [[ -z "$DEVICE" ]]; then set_services
elif [[ $ALL_SERVICES == 1 ]]; then fail "--all-services 는 전용 시뮬레이터에서만 씁니다(--device 와 함께 쓸 수 없습니다)."; fi
if [[ $BUILD == 1 ]]; then build_and_install
else
  installed="$(xcrun simctl get_app_container "$DEVICE_ID" "$APP_ID" app 2>/dev/null)" || fail "$APP_ID 가 설치돼 있지 않습니다. --no-build 를 빼세요."
  require_mock_build "$installed"
fi
start_mock
if ! set_mock_url; then
  # 설정 데몬(cfprefsd)이 고장 나면 앱 설정도 저장되지 않는다. 재부팅하면 돌아온다
  warn "시뮬레이터가 설정을 저장하지 못해 재부팅합니다."
  xcrun simctl shutdown "$DEVICE_ID" || true
  boot
  set_mock_url || fail "재부팅해도 설정이 저장되지 않습니다. xcrun simctl erase $DEVICE_ID 후 다시 실행하세요."
fi
if [[ -z "$DEVICE" ]]; then
  # 화면 모양이 실행마다 같게 한다. 전용 시뮬레이터라 되돌리지 않는다
  xcrun simctl ui "$DEVICE_ID" appearance light || true
  xcrun simctl ui "$DEVICE_ID" content_size large || true
fi
device_cleanup() { xcrun simctl terminate "$DEVICE_ID" "$APP_ID" >/dev/null 2>&1; }
write_meta "$(xcrun simctl list -j devices | python3 -I -c '
import json, sys
print(next("%s, %s" % (d["name"], r.rsplit(".", 1)[-1]) for r, v in json.load(sys.stdin)["devices"].items() for d in v if d["udid"] == sys.argv[1]))' "$DEVICE_ID")"
run_and_finish
