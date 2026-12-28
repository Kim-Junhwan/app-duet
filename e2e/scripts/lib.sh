# shellcheck shell=bash
# test-ios.sh 와 test-android.sh 의 공용 함수. 직접 실행하지 않는다.
# 흐름: e2e_begin(대상, 설정) → 기기 준비(각 스크립트) → start_mock → run_tests → finish
set -euo pipefail

E2E_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="$(cd "$E2E_DIR/.." && pwd)"
RUNS="$ROOT/reports/runs"
LOCKS="${TMPDIR:-/tmp}"; LOCKS="${LOCKS%/}/app-duet-e2e"
APP_MOCK_PORT=18080                 # Android 앱이 보는 포트. adb reverse 로 실제 목 서버에 잇는다
export MOBILEWRIGHT_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1
HELD=()
MOCK_STARTED=""
TEST_PID=""
LOG_PID=""
NET_PID=""
RUN_DIR=""
# 사용자가 주는 값은 옵션으로만 받는다. 셸에 남은 같은 이름의 환경변수가 조용히 적용되지 않게 비운다
APP_DIR="" DEVICE="" MOCK_PORT="" BUILD=1 WINDOW=1 WAIT=1800 ALL_SERVICES=0 SERVICES_OFF=0 BOOT_SERVICES=()
export RETRY=0
unset MOCK_ROOT ANDROID_SERIAL

log()  { echo "[e2e $PLATFORM] $*"; }
warn() { log "경고: $*" >&2; }
# 종료 코드 2 는 앱 판정이 아니라 환경 문제라는 뜻이다. 테스트 실패는 1 이다.
fail() {
  log "환경 오류: $*" >&2
  # 테스트까지 가지 못한 실행도 결과 폴더에 이유를 남긴다
  [[ -z "$RUN_DIR" || ! -d "$RUN_DIR" ]] || printf '환경 오류(앱 판정 아님): %s\n' "$*" >"$RUN_DIR/summary.md"
  exit 2
}
prop() { sed -n "s/^$1=//p" "$E2E_DIR/versions.properties" | head -1; }
report() { python3 -I "$E2E_DIR/scripts/report.py" "$@"; }

# --- 잠금 ---
# mkdir 은 있는지 검사와 만들기가 한 번에 일어난다. 주인의 pid 와 시작 시각을 적어, 죽은 실행이 남긴 잠금을 가려낸다.
started_at() { ps -o lstart= -p "$1" 2>/dev/null | xargs || true; }
try_lock() {
  local lock="$LOCKS/$1.lock" pid at
  mkdir -p "$LOCKS"
  if ! mkdir "$lock" 2>/dev/null; then
    pid="$(cat "$lock/pid" 2>/dev/null || true)"; at="$(cat "$lock/at" 2>/dev/null || true)"
    if [[ -n "$pid" ]]; then
      [[ -z "$at" || "$(started_at "$pid")" != "$at" ]] || return 1
    else
      # pid 를 적기 전에 죽은 실행이 남긴 잠금. 막 만드는 중일 수 있어 10초는 기다린다
      (( $(date +%s) - $(stat -f %m "$lock" 2>/dev/null || date +%s) > 10 )) || return 1
    fi
    rm -rf "$lock"
    mkdir "$lock" 2>/dev/null || return 1
  fi
  started_at $$ >"$lock/at"; echo $$ >"$lock/pid"
  HELD+=("$lock")
}
unlock() {
  local l keep=()
  for l in ${HELD[@]+"${HELD[@]}"}; do
    if [[ "$l" == "$LOCKS/$1.lock" ]]; then rm -rf "$l"; else keep+=("$l"); fi
  done
  HELD=(${keep[@]+"${keep[@]}"})
}
unlock_all() { local l; for l in ${HELD[@]+"${HELD[@]}"}; do rm -rf "$l"; done; HELD=(); }

# 같은 기기를 쓰는 실행은 차례로 돈다. 기다리는 최대 초는 --wait.
lock_device() {
  local limit="$WAIT" waited=0
  until try_lock "device-$1"; do
    (( waited == 0 )) && log "$1 을 다른 실행이 쓰고 있어 기다립니다(최대 ${limit}초)."
    (( waited < limit )) || fail "$1 을 다른 실행이 계속 쓰고 있습니다."
    sleep 3; waited=$((waited + 3))
  done
}

listening() { nc -z 127.0.0.1 "$1" >/dev/null 2>&1; }
# 비어 있는 포트를 골라 잠그고 PORT 에 채운다. 인자: 시작, 끝
pick_port() {
  for ((PORT = $1; PORT <= $2; PORT++)); do
    ! listening "$PORT" && try_lock "port-$PORT" && return 0
  done
  fail "$1-$2 에 빈 포트가 없습니다."
}

# --- 대상과 설정 ---
usage() { sed -n '2,/^source/p' "$0" | grep '^#' | sed 's/^# \{0,1\}//'; }

# 가장 최근 실행에서 실패한 파일
last_failed() {
  local last
  last="$(find "$RUNS" -mindepth 2 -maxdepth 2 -path "*-$PLATFORM/report.json" 2>/dev/null | sort | tail -1)"
  [[ -n "$last" ]] || fail "지난 $PLATFORM 실행 결과가 없습니다."
  report failed "$last"
}

resolve() {
  local t="$1" found
  case "$t" in
    all)
      found="$(find "$E2E_DIR" \( -name node_modules -o -path "$E2E_DIR/example" \) -prune -o -name '*.test.ts' -print | sort)"
      [[ -n "$found" ]] || fail "아직 테스트가 없습니다. 환경만 확인하려면 example 을 쓰세요."
      echo "$found"; return ;;
    last-failed) last_failed; return ;;
    T[0-9]*) found="$(find "$E2E_DIR" -path '*/node_modules' -prune -o -name "$t.test.ts" -print)" ;;
    *) for found in "$E2E_DIR/$t" "$E2E_DIR/$t.test.ts" "$ROOT/$t" ""; do [[ -n "$found" && -e "$found" ]] && break; done ;;
  esac
  [[ -n "$found" ]] || fail "테스트가 없습니다: $t"
  [[ "$found" != *$'\n'* ]] || fail "$t 테스트가 여러 개입니다. T 번호는 하나뿐이어야 합니다: $found"
  echo "$found"
}

number() { [[ "$2" =~ ^[0-9]+$ ]] || fail "$1 에는 0 이상의 숫자를 주세요: $2"; }

# 옵션을 읽고 대상만 TARGET_ARGS 에 남긴다.
parse_args() {
  local opt
  TARGET_ARGS=()
  while [[ $# -gt 0 ]]; do
    opt="$1"; shift
    case "$opt" in
      -h|--help) usage; exit 0 ;;
      --no-build) BUILD=0; continue ;;
      --no-window) [[ "$PLATFORM" == android ]] || fail "--no-window 는 Android 에서만 씁니다."; WINDOW=0; continue ;;
      --all-services) [[ "$PLATFORM" == ios ]] || fail "--all-services 는 iOS 에서만 씁니다."; ALL_SERVICES=1; continue ;;
      --app-dir|--device|--mock-port|--retry|--wait) ;;
      -*) fail "모르는 옵션입니다: $opt (--help)" ;;
      *) TARGET_ARGS+=("$opt"); continue ;;
    esac
    # 값을 받는 옵션
    [[ $# -gt 0 && -n "$1" && "$1" != -* ]] || fail "$opt 뒤에 값을 주세요."
    case "$opt" in
      --app-dir) [[ -d "$1" ]] || fail "앱 폴더가 없습니다: $1"; APP_DIR="$(cd "$1" && pwd)" ;;
      --device) DEVICE="$1" ;;
      --mock-port) number "$opt" "$1"; MOCK_PORT="$1" ;;
      --retry) number "$opt" "$1"; RETRY="$1" ;;
      --wait) number "$opt" "$1"; WAIT="$1" ;;
    esac
    shift
  done
  [[ ${#TARGET_ARGS[@]} -gt 0 ]] || { usage; exit 2; }
}

# 인자를 읽어 TESTS 와 앱 설정을 채운다.
e2e_begin() {
  local t line resolved example="" vars
  parse_args "$@"
  TARGETS="${TARGET_ARGS[*]}"; TESTS=()
  for t in "${TARGET_ARGS[@]}"; do
    resolved="$(resolve "$t")" || exit 2
    while IFS= read -r line; do [[ -n "$line" ]] && TESTS+=("${line%/}"); done <<<"$resolved"
  done
  [[ ${#TESTS[@]} -gt 0 ]] || { log "다시 돌릴 실패가 없습니다."; exit 0; }
  for t in "${TESTS[@]}"; do [[ "$t" == "$E2E_DIR/example"* ]] && example=1; done
  if [[ -n "$example" ]]; then
    for t in "${TESTS[@]}"; do [[ "$t" == "$E2E_DIR/example"* ]] || fail "예제는 다른 테스트와 함께 돌릴 수 없습니다."; done
    [[ -z "$APP_DIR" ]] || fail "예제에는 --app-dir 을 쓰지 않습니다."
    export MOCK_ROOT="$ROOT/examples/wiremock"
  fi
  [[ -x "$E2E_DIR/node_modules/.bin/mobilewright" ]] || fail "Mobilewright 가 없습니다. scripts/init.sh --install 을 실행하세요."
  vars="$(APP_DIR="$APP_DIR" python3 -I "$E2E_DIR/scripts/settings.py" "$PLATFORM" ${example:+--example} 2>&1)" || fail "$vars"
  eval "$vars"
  mkdir -p "$RUNS"
  # 같은 초에 시작한 다른 실행과 이름이 겹치면 다음 초의 이름을 쓴다
  until RUN_DIR="$RUNS/$(date +%Y%m%d-%H%M%S)-$PLATFORM"; mkdir "$RUN_DIR" 2>/dev/null; do
    [[ -d "$RUN_DIR" ]] || fail "결과 폴더를 만들지 못했습니다: $RUN_DIR"
    sleep 1
  done
  trap on_exit EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM HUP
  check_tests
}

# 테스트에 적은 목 서버 상태와 iOS 서비스 이름이 있는지 빌드하기 전에 본다
check_tests() {
  local out line
  out="$(node "$E2E_DIR/scripts/check-tests.mjs" "${MOCK_ROOT:-$ROOT/mock-server/wiremock}" "${TESTS[@]}" 2>&1)" || fail "$out"
  while IFS= read -r line; do
    case "$line" in "") ;; "boot: "*) BOOT_SERVICES+=("${line#boot: }") ;; *) warn "$line" ;; esac
  done <<<"$out"
}

on_exit() {
  local code=$?
  set +e
  # 테스트가 도는 중에 멈췄으면 함께 끝낸다
  [[ -z "$TEST_PID" ]] || { kill "$TEST_PID" && wait "$TEST_PID"; } 2>/dev/null
  stop_app_log; stop_net_watch
  declare -F device_cleanup >/dev/null && device_cleanup
  [[ -z "$MOCK_STARTED" ]] || "$ROOT/mock-server/mock.sh" --port "$MOCK_PORT" down 2>/dev/null
  unlock_all
  exit "$code"
}

# --- 목 서버와 실행 ---
# --mock-port 를 주면 그 포트를 쓰고, 이미 떠 있던 서버면 끝나도 남긴다. 없으면 빈 포트에 새로 띄우고 끝나면 내린다.
# 28080 은 사람이 직접 띄울 때, 28081 과 28082 는 워커가 쓴다.
start_mock() {
  if [[ -n "$MOCK_PORT" ]]; then
    try_lock "port-$MOCK_PORT" || fail "목 서버 포트 $MOCK_PORT 를 다른 실행이 쓰고 있습니다."
    listening "$MOCK_PORT" || MOCK_STARTED=1
  else
    pick_port 28090 28119; MOCK_PORT=$PORT; MOCK_STARTED=1
  fi
  export MOCK_PORT MOCK_ADMIN_URL="http://127.0.0.1:$MOCK_PORT/__admin"
  "$ROOT/mock-server/mock.sh" --port "$MOCK_PORT" up || fail "목 서버를 띄우지 못했습니다."
}

# 무엇을 어디서 돌렸는지 남긴다. 인자: 기기 설명
write_meta() {
  {
    echo "시각: $(date '+%Y-%m-%d %H:%M:%S %z')"
    echo "대상: $TARGETS"
    echo "앱: $APP_ID"
    echo "앱 코드: $(git -C "$APP_DIR" rev-parse --short HEAD 2>/dev/null || echo '커밋 없음')$([[ -z "$(git -C "$APP_DIR" status --porcelain -- . 2>/dev/null)" ]] || echo ' + 커밋 안 된 변경')"
    echo "빌드: $([[ $BUILD == 0 ]] && echo '하지 않음(--no-build). 앱 코드와 다를 수 있음' || echo '이번 실행에서 빌드')"
    echo "기기: $1"
    [[ "$PLATFORM" != ios ]] || echo "iOS 서비스: $([[ $SERVICES_OFF == 1 ]] && echo '기본 끔. 테스트의 services 에 적은 것만 켬' || echo '모두 켬')"
    echo "도구: Mobilewright $(node -p 'require(process.argv[1]).version' "$E2E_DIR/node_modules/mobilewright/package.json"), Node $(node -v)"
  } >"$RUN_DIR/meta.txt"
}

# 앱 로그는 나중에 읽으면 Debug, Info 가 빠져 있어 실행하는 동안 받아 둔다. 받는 방법(start_app_log)은 각 스크립트에 있다.
stop_app_log() {
  [[ -n "$LOG_PID" ]] || return 0
  { kill "$LOG_PID" && wait "$LOG_PID"; } 2>/dev/null || true
  LOG_PID=""
  [[ -s "$RUN_DIR/logcat-error.log" ]] || rm -f "$RUN_DIR/logcat-error.log"
}

not_mock() {
  fail "실행하려는 앱($APP_ID)이 목 빌드가 아닙니다. 앱에 목 빌드 표시 E2EMockBuild 가 없습니다. 목 빌드를 잘못 골랐으면 scripts/init.sh --set 으로 고치고, 맞는 빌드면 표시를 넣으세요(docs/app-requirements.md 의 0번)."
}

# 앱이 목 서버 말고 어디에 연결하는지 기록한다. 인자: 기기, iOS 는 X.app 이름, Android 는 앱 ID
start_net_watch() {
  python3 -I "$E2E_DIR/scripts/netwatch.py" "$PLATFORM" "$1" "$2" "$RUN_DIR/connections.jsonl" >"$RUN_DIR/netwatch-error.log" 2>&1 &
  NET_PID=$!
}
stop_net_watch() {
  [[ -n "$NET_PID" ]] || return 0
  { kill "$NET_PID" && wait "$NET_PID"; } 2>/dev/null || true
  NET_PID=""
  [[ -s "$RUN_DIR/netwatch-error.log" ]] || rm -f "$RUN_DIR/netwatch-error.log"
}

# 테스트를 돌리고 결과를 정리한 뒤 끝낸다. 종료 코드: 0 통과, 1 테스트 실패, 2 환경 오류
run_and_finish() {
  local code=0 t line rel=() started traffic logs=0 app
  pick_port 12100 12199
  # 인자는 절대 경로에 대한 정규식이다. T1 이 T10 을 부르지 않게 끝을 맞춘다
  for t in "${TESTS[@]}"; do
    line="$(sed 's/[][\\.*^$+?(){}|]/\\&/g' <<<"$t")"
    if [[ -d "$t" ]]; then rel+=("^$line/"); else rel+=("^$line\$"); fi
  done
  started="$(date +%s)"
  if declare -F start_app_log >/dev/null; then start_app_log; fi
  if [[ "$PLATFORM" == ios ]]; then
    app="$(basename "$(xcrun simctl get_app_container "$DEVICE_ID" "$APP_ID" app 2>/dev/null)")"
    start_net_watch "$DEVICE_ID" "$app"
  else start_net_watch "$ANDROID_SERIAL" "$APP_ID"; fi
  log "실행: $TARGETS (앱 $APP_ID, 목 서버 $MOCK_PORT)"
  # 뒤에서 돌리고 기다려야 중단 신호를 바로 받는다
  (cd "$E2E_DIR" && PLATFORM="$PLATFORM" DEVICE_ID="$DEVICE_ID" APP_ID="$APP_ID" MOBILECLI_PORT="$PORT" E2E_OUTPUT_DIR="$RUN_DIR" \
    exec node_modules/.bin/mobilewright test "${rel[@]}") >"$RUN_DIR/console.log" 2>&1 &
  TEST_PID=$!
  wait "$TEST_PID" || code=1
  TEST_PID=""
  stop_app_log; stop_net_watch
  # 기록을 모으지 못해도 판정은 그대로 한다
  traffic="$(python3 -I "$E2E_DIR/scripts/logs.py" "$RUN_DIR" "$PLATFORM" "$APP_ID" "$DEVICE_ID" "$started" "$MOCK_ADMIN_URL" "$REAL_SERVERS" 2>"$RUN_DIR/logs-error.log")" || logs=$?
  # 3: 앱이 운영이나 개발 서버에 연결했다. 테스트가 통과했어도 실패다
  if [[ $logs == 3 ]]; then code=1
  elif [[ $logs != 0 ]]; then warn "기록을 모으지 못했습니다(${RUN_DIR#"$ROOT"/}/logs-error.log)."; fi
  [[ -s "$RUN_DIR/logs-error.log" ]] || rm -f "$RUN_DIR/logs-error.log"
  {
    sed 's/^/- /' "$RUN_DIR/meta.txt"
    echo
    report summary "$RUN_DIR/report.json" 2>&1 || code=2   # 테스트가 돌지 못했거나 기기 통신 오류
    echo
    echo "$traffic"
    [[ $code != 1 || $SERVICES_OFF == 0 ]] || echo "꺼진 iOS 서비스: 푸시, 사진, 연락처처럼 시스템 기능을 쓰는 화면이면 테스트의 services 에 적었는지 확인하세요. --all-services 로 다시 돌려 통과하면 앱 문제가 아닙니다."
    [[ ! -f "$RUN_DIR/timeline.log" ]] || echo "시간순 기록: timeline.log (앱 로그만 app.log, 통신 본문 network.log)"
  } >"$RUN_DIR/summary.md"
  if [[ $code == 2 ]]; then tail -n 15 "$RUN_DIR/console.log" >>"$RUN_DIR/summary.md"; fi
  echo; cat "$RUN_DIR/summary.md"; echo
  case $code in 0) log "통과" ;; 1) log "실패" ;; *) log "환경 오류" ;; esac
  log "결과 폴더: ${RUN_DIR#"$ROOT"/}"
  exit "$code"
}
