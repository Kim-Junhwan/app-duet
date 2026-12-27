#!/usr/bin/env bash
# 목서버(WireMock 단독 jar)를 띄우고 다룬다.
#
# 사용: mock-server/mock.sh [--port <포트>] <명령>
#   up                      띄운다. 이미 떠 있으면 매핑 파일을 다시 읽고 초기화한다.
#   down [--all]            이 포트의 서버를 내린다. --all 은 이 도구로 띄운 서버 전부.
#   reset                   매핑 파일 다시 읽기 + 시나리오 상태 초기화 + 요청 기록 삭제.
#                           런타임에 등록한 매핑은 사라진다.
#   set <시나리오> <상태>    시나리오 상태를 바꾼다. 상태 Started 는 처음 상태.
#   scenarios               시나리오, 현재 상태, 가능한 상태.
#   requests                최근 요청(N=개수, 기본 30). !! 는 매칭되지 않은 요청.
#   logs [-f]               서버 로그.
#   fetch                   jar 만 받아 검증한다(띄우지 않음).
#
# 포트: --port 또는 환경변수 MOCK_PORT (기본 28080). 127.0.0.1 에만 열린다. 포트마다 서버 하나.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="${MOCK_ROOT:-$DIR/wiremock}"   # MOCK_ROOT 는 e2e 스크립트가 예제 앱의 매핑을 쓸 때만 준다
VERSIONS_FILE="$DIR/versions.properties"
TOOLS_DIR="$DIR/../.tools/wiremock"
RUN_BASE="${TMPDIR:-/tmp}"
RUN_BASE="${RUN_BASE%/}/app-duet-wiremock"
PORT="${MOCK_PORT:-28080}"
if [[ "${1:-}" == --port ]]; then
  [[ $# -ge 2 ]] || { echo "[mock] --port 뒤에 포트를 주세요" >&2; exit 1; }
  PORT="$2"; shift 2
fi

log() { echo "[mock] $*" >&2; }
fail() { log "$*"; exit 1; }

[[ "$PORT" =~ ^[0-9]+$ ]] || fail "포트는 숫자여야 합니다: $PORT"
ADMIN="http://127.0.0.1:$PORT/__admin"
RUN_DIR="$RUN_BASE/$PORT"

prop() { sed -n "s/^$1=//p" "$VERSIONS_FILE" | head -1; }
healthy() { curl -sf "$ADMIN/health" >/dev/null 2>&1; }

# 이 포트로 띄운 우리 서버의 PID. PID 파일이 오래돼 다른 프로세스를 가리키면 없는 것으로 본다.
server_pid() {
  local pid
  pid="$(cat "$RUN_DIR/pid" 2>/dev/null)" || return 1
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  [[ "$(ps -p "$pid" -o command= 2>/dev/null)" == *wiremock*"--port $PORT "* ]] || return 1
  echo "$pid"
}

require_server() {
  server_pid >/dev/null && healthy || fail "포트 $PORT 에 목서버가 없습니다. mock.sh up 을 먼저 실행하세요."
}

require_java() {
  java -version >/dev/null 2>&1 || fail "Java 가 없습니다. JDK 17 이상을 설치하세요."
  local major
  major="$(java -version 2>&1 | sed -nE 's/.*version "([0-9]+).*/\1/p' | head -1)"
  [[ "$major" =~ ^[0-9]+$ && "$major" -ge 17 ]] || fail "Java 17 이상이 필요합니다(현재 ${major:-알 수 없음})."
}

checksum() { shasum -a 256 "$1" | awk '{print $1}'; }

# 고정 버전 jar 를 받아 sha256 을 검증하고 경로를 JAR 에 채운다.
ensure_jar() {
  local version sha url tmp
  version="$(prop wiremock.version)"
  sha="$(prop wiremock.sha256)"
  [[ -n "$version" && -n "$sha" ]] || fail "$VERSIONS_FILE 에 wiremock.version, wiremock.sha256 이 필요합니다."
  JAR="$TOOLS_DIR/$version/wiremock-standalone-$version.jar"
  if [[ ! -f "$JAR" ]]; then
    url="https://repo1.maven.org/maven2/org/wiremock/wiremock-standalone/$version/wiremock-standalone-$version.jar"
    mkdir -p "$TOOLS_DIR/$version"
    tmp="$(mktemp "$TOOLS_DIR/$version/.download.XXXXXX")"
    log "WireMock $version 을 내려받습니다(Maven Central)."
    curl -fsSL --retry 3 -o "$tmp" "$url" || { rm -f "$tmp"; fail "내려받기 실패: $url"; }
    [[ "$(checksum "$tmp")" == "$sha" ]] || { rm -f "$tmp"; fail "내려받은 jar 의 체크섬이 다릅니다."; }
    mv -f "$tmp" "$JAR"
  fi
  [[ "$(checksum "$JAR")" == "$sha" ]] || fail "캐시된 jar 의 체크섬이 다릅니다($JAR). 지우고 다시 실행하세요."
}

do_reset() {
  curl -sf -X POST "$ADMIN/mappings/reset" >/dev/null || fail "매핑 다시 읽기 실패. JSON 형식과 로그(mock.sh logs)를 확인하세요."
  curl -sf -X POST "$ADMIN/scenarios/reset" >/dev/null || fail "시나리오 초기화 실패"
  curl -sf -X DELETE "$ADMIN/requests" >/dev/null || fail "요청 기록 삭제 실패"
}

up() {
  if server_pid >/dev/null && healthy; then
    local other
    other="$(cat "$RUN_DIR/root-dir" 2>/dev/null || true)"
    [[ "$other" == "$ROOT_DIR" ]] || fail "포트 $PORT 는 다른 작업 폴더의 목서버가 씁니다($other). 다른 --port 를 주세요."
    do_reset
    log "이미 실행 중이라 초기화만 했습니다: http://127.0.0.1:$PORT"
    return
  fi
  require_java
  ensure_jar
  server_pid >/dev/null && down_one
  ! lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1 || fail "포트 $PORT 를 다른 프로그램이 쓰고 있습니다. 다른 --port 를 주세요."
  mkdir -p "$RUN_DIR"
  # 시간대와 인코딩을 고정해 호스트 설정과 상관없이 같은 응답이 나오게 한다.
  nohup java -Duser.timezone=UTC -Dfile.encoding=UTF-8 -cp "$JAR" wiremock.Run \
    --port "$PORT" --bind-address 127.0.0.1 --root-dir "$ROOT_DIR" --disable-banner \
    </dev/null >"$RUN_DIR/wiremock.log" 2>&1 &
  local pid=$!
  echo "$pid" >"$RUN_DIR/pid"
  echo "$ROOT_DIR" >"$RUN_DIR/root-dir"
  local _
  for _ in $(seq 120); do
    if healthy; then log "준비 완료: http://127.0.0.1:$PORT"; return; fi
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.5
  done
  tail -n 20 "$RUN_DIR/wiremock.log" >&2
  kill "$pid" 2>/dev/null || true
  rm -f "$RUN_DIR/pid"
  fail "목서버가 시작하지 못했습니다(로그: $RUN_DIR/wiremock.log)."
}

down_one() {
  local pid _
  if ! pid="$(server_pid)"; then
    log "포트 $PORT 에 내릴 목서버가 없습니다."
    return 0
  fi
  kill "$pid"
  for _ in $(seq 40); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
  kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null
  rm -f "$RUN_DIR/pid" "$RUN_DIR/root-dir"
  log "포트 $PORT 의 목서버를 내렸습니다."
}

case "${1:-}" in
  up) up ;;
  fetch) ensure_jar; log "준비됨: $JAR" ;;
  down)
    if [[ "${2:-}" == --all ]]; then
      for d in "$RUN_BASE"/*/; do
        [[ -f "$d/pid" ]] || continue
        MOCK_PORT="$(basename "$d")" "$DIR/mock.sh" down
      done
    else
      down_one
    fi ;;
  reset) require_server; do_reset; log "초기화 완료" ;;
  set)
    [[ $# -eq 3 ]] || fail "사용: mock.sh set <시나리오> <상태>"
    [[ "$2$3" =~ ^[A-Za-z0-9._-]+$ ]] || fail "이름과 상태는 영문, 숫자, . _ - 만 씁니다."
    require_server
    # WireMock 은 본문으로 준 Started 를 거부하는 경우가 있다. 본문 없이 보내면 처음 상태가 된다
    body=(-d "{\"state\":\"$3\"}")
    [[ "$3" != Started ]] || body=()
    curl -sf -X PUT "$ADMIN/scenarios/$2/state" ${body[@]+"${body[@]}"} >/dev/null \
      || fail "상태를 바꾸지 못했습니다. mock.sh scenarios 로 이름과 상태를 확인하세요."
    log "$2 → $3" ;;
  scenarios)
    require_server
    curl -sf "$ADMIN/scenarios" | python3 -I -c '
import json, sys
for s in json.load(sys.stdin)["scenarios"]:
    print("%s: %s (가능: %s)" % (s["name"], s["state"], ", ".join(s.get("possibleStates", []))))
' ;;
  requests)
    require_server
    curl -sf "$ADMIN/requests?limit=${N:-30}" | python3 -I -c '
import json, sys
for r in json.load(sys.stdin)["requests"]:
    ok = r.get("wasMatched", False)
    stub = r.get("stubMapping") or {}
    name = stub.get("name") or stub.get("id", "")
    if stub.get("name") == "fallback-undefined":
        ok = False
    print("%s %-6s %s -> %s" % ("  " if ok else "!!", r["request"]["method"], r["request"]["url"], name if ok else "(매칭 없음)"))
' ;;
  logs)
    [[ -f "$RUN_DIR/wiremock.log" ]] || fail "로그가 없습니다($RUN_DIR/wiremock.log)."
    if [[ "${2:-}" == -f ]]; then tail -n 100 -f "$RUN_DIR/wiremock.log"; else tail -n 100 "$RUN_DIR/wiremock.log"; fi ;;
  ""|-h|--help|help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | grep '^#' | sed 's/^# \{0,1\}//' ;;
  *) fail "알 수 없는 명령: $1 (mock.sh help)" ;;
esac
