#!/usr/bin/env bash
# 이 저장소를 쓰기 위한 환경을 점검하고, 원하면 설치한다.
#
# 사용: scripts/init.sh [--install [-y]]
#       scripts/init.sh --set <키>=<값> [--set …]
#   (없음)      점검한다. 앱의 목 빌드나 실제 서버 목록이 정해지지 않았고 터미널이면 물어서 저장한다. 그 밖에는 바꾸지 않는다.
#   --set       앱의 목 빌드를 config.local.json 에 저장한다. 키: ios.scheme, ios.configuration, android.variant
#               real_servers(목 빌드가 부르면 안 되는 운영, 개발 서버. 쉼표로 구분, 없으면 none)
#               (프로젝트나 모듈이 여럿이면 ios.project, android.module). 목 빌드가 없어 워커가 만들게 하려면 ios.mock_build=add
#   --install   빠진 것 중 자동 설치가 되는 것을 Homebrew 로 설치한다. 실행 전에 목록을 보이고 묻는다.
#   -y          묻지 않고 설치한다(--install 과 함께).
#
# 자동 설치하지 않는 것(Xcode, Android SDK, Orca, Homebrew)은 방법만 안내한다.
# 앱 ID 는 앱 프로젝트에서 읽는다. --install 이면 config.local.json 에 저장하고,
# 프로젝트가 아직 없으면 [대기] 로 두었다가 다음 init 이나 task.sh start, result 때 가져온다.
# 셸 설정 파일(~/.zshrc 등)은 고치지 않는다.
# 종료 코드: 0 필수 항목 모두 준비됨, 1 필수 항목이 빠짐, 2 사용법 오류.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL=0 YES=0 SET=()
while [[ $# -gt 0 ]]; do
  a="$1"; shift
  case "$a" in
    --set) [[ $# -gt 0 ]] || { echo "--set 뒤에 <키>=<값> 을 주세요" >&2; exit 2; }; SET+=("$1"); shift ;;
    --install) INSTALL=1 ;;
    -y) YES=1 ;;
    -h|--help) sed -n '2,/^set -uo/p' "${BASH_SOURCE[0]}" | grep '^#' | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "알 수 없는 옵션: $a (--help)" >&2; exit 2 ;;
  esac
done

if (( ${#SET[@]} )); then
  [[ $INSTALL == 0 ]] || { echo "--set 과 --install 은 따로 실행하세요" >&2; exit 2; }
  python3 "$ROOT/scripts/mock_build.py" set "${SET[@]}" || exit 2
  exit 0
fi

MISSING=0
UNSET=0   # 목 빌드나 실제 서버 목록을 정하지 않았다
FORMULAE=()
CASKS=()

ok()   { printf '  [ OK ] %s\n' "$*"; }
miss() { printf '  [필수] %s\n' "$1"; printf '         → %s\n' "$2"; MISSING=$((MISSING + 1)); }
wait_() { printf '  [대기] %s\n' "$1"; }
opt()  { printf '  [선택] %s\n' "$1"; printf '         → %s\n' "$2"; }
has()  { command -v "$1" >/dev/null 2>&1; }
# package.json 에 고정한 버전이 모두 설치돼 있는지
e2e_ready() { (cd "$ROOT/e2e" && npm ls) >/dev/null 2>&1; }
major() { sed -nE 's/^[^0-9]*([0-9]+).*/\1/p' | head -1; }

check() {
  MISSING=0; UNSET=0; FORMULAE=(); CASKS=()
  local v

  echo "공통"
  has git  && ok "git" || miss "git" "xcode-select --install"
  has curl && ok "curl" || miss "curl" "macOS 기본 도구입니다. PATH 를 확인하세요."
  python3 -c '' >/dev/null 2>&1 && ok "python3" || miss "python3" "xcode-select --install"
  has claude && ok "Claude Code" || miss "Claude Code" "https://claude.com/claude-code"

  echo "목 서버"
  v="$(java -version 2>&1 | sed -nE 's/.*version "([0-9]+).*/\1/p' | head -1)"
  if [[ -n "$v" && "$v" -ge 17 ]]; then ok "Java $v"
  else miss "JDK 17 이상" "brew install --cask temurin@17"; CASKS+=(temurin@17); fi

  echo "e2e"
  v="$(node -v 2>/dev/null | major)"
  if [[ -n "$v" && "$v" -ge 20 ]]; then ok "Node.js $v"
  else miss "Node.js 20 이상" "brew install node"; FORMULAE+=(node); fi
  if e2e_ready; then ok "Mobilewright"
  else miss "Mobilewright" "scripts/init.sh --install (또는 cd e2e && npm ci)"; fi

  echo "iOS"
  # 파이프로 앞부분만 읽으면 앞 명령이 SIGPIPE 로 실패한 것처럼 보일 때가 있어, 출력을 다 받은 뒤 본다
  if v="$(xcodebuild -version 2>/dev/null)"; then
    ok "${v%%$'\n'*}"
    v="$(xcrun simctl list runtimes 2>/dev/null)"
    grep -q '^iOS' <<<"$v" && ok "iOS 시뮬레이터 런타임" \
      || miss "iOS 시뮬레이터 런타임" "xcodebuild -downloadPlatform iOS"
  else
    miss "Xcode" "App Store 에서 설치 후: sudo xcode-select -s /Applications/Xcode.app"
  fi

  echo "Android"
  local sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
  if [[ -x "$sdk/platform-tools/adb" ]]; then
    ok "Android SDK ($sdk)"
    has adb || opt "adb 가 PATH 에 없음" "export PATH=\"$sdk/platform-tools:\$PATH\""
    [[ -x "$sdk/emulator/emulator" ]] && ok "Android 에뮬레이터" \
      || miss "Android 에뮬레이터" "Android Studio → SDK Manager → Android Emulator"
    local tools="$sdk/cmdline-tools/latest/bin" abi=x86_64 image
    [[ "$(sysctl -n hw.optional.arm64 2>/dev/null)" != 1 ]] || abi=arm64-v8a
    image="system-images;android-$(sed -n 's/^android.api=//p' "$ROOT/e2e/versions.properties");$(sed -n 's/^android.image=//p' "$ROOT/e2e/versions.properties");$abi"
    [[ -x "$tools/avdmanager" ]] && ok "Android Command-line Tools" \
      || miss "Android Command-line Tools" "Android Studio → SDK Manager → SDK Tools → Command-line Tools (latest)"
    # 약관 동의가 필요해 자동으로 받지 않는다
    [[ -d "$sdk/${image//;//}" ]] && ok "에뮬레이터 이미지" \
      || miss "에뮬레이터 이미지 $image" "\"$tools/sdkmanager\" \"$image\""
  else
    miss "Android SDK" "Android Studio 를 설치하고 처음 실행해 SDK 를 받으세요. 다른 위치면 ANDROID_HOME 을 지정하세요."
  fi

  echo "task 관리"
  if has bd; then ok "beads"; else miss "beads(bd)" "brew install beads"; FORMULAE+=(beads); fi

  echo "워커 실행"
  if has orca; then ok "Orca"; else miss "Orca CLI" "Orca 앱을 설치하고 앱 설정에서 CLI 를 켜세요."; fi
  if [[ ! -f "$ROOT/config.local.json" ]]; then
    miss "config.local.json" "cp config.example.json config.local.json 후 앱 저장소 경로를 적으세요."
  elif python3 "$ROOT/scripts/configure.py" --check >/dev/null 2>&1; then
    ok "앱 저장소 설정, 리더 차단 설정"
  else
    miss "리더 차단 설정" "python3 scripts/configure.py"
  fi

  if [[ -f "$ROOT/config.local.json" ]] && has orca; then
    while IFS= read -r v; do
      [[ -z "$v" ]] || miss "Orca 에 등록되지 않은 앱 저장소: $v" "orca repo add --path \"$v\""
    done < <(python3 "$ROOT/scripts/config.py")
  fi

  if [[ -f "$ROOT/config.local.json" ]]; then
    echo "앱의 목 빌드"
    local state text todo
    while IFS=$'\t' read -r state text todo; do
      case "$state" in
        ok) ok "$text" ;;
        wait) wait_ "$text" ;;
        *) miss "$text" "${todo:-config.local.json 을 고치세요.}"; UNSET=1 ;;
      esac
    done < <(python3 "$ROOT/scripts/mock_build.py" status 2>&1)
    echo "앱 ID"
    while IFS=$'\t' read -r state text; do
      case "$state" in
        ok) ok "$text" ;;
        found) opt "$text (아직 저장 안 됨)" "task.sh start 때 자동으로 저장. 지금 저장하려면 scripts/init.sh --install" ;;
        wait) wait_ "$text. 준비되면 자동으로 가져옵니다." ;;
        *) miss "${text:-앱 ID 를 읽지 못함}" "config.local.json 을 고치세요." ;;
      esac
    done < <(python3 "$ROOT/scripts/app_id.py" $([[ $INSTALL == 1 ]] && echo --save) 2>&1)
  fi
}

check
if [[ $UNSET == 1 && -t 0 && -t 1 ]]; then
  python3 "$ROOT/scripts/mock_build.py" ask
  printf '\n다시 점검합니다.\n'
  check
fi

if [[ $INSTALL == 1 ]]; then
  count=$(( ${#FORMULAE[@]} + ${#CASKS[@]} ))
  declined=0
  echo
  if (( count == 0 )); then
    echo "자동 설치할 것이 없습니다."
  elif ! has brew; then
    echo "Homebrew 가 없어 설치할 수 없습니다. https://brew.sh 에서 먼저 설치하세요."
  else
    echo "설치할 항목: ${FORMULAE[*]-} ${CASKS[*]-}"
    answer=y
    if [[ $YES == 0 ]]; then read -r -p "설치할까요? [y/N] " answer || answer=n; fi
    if [[ "$answer" == [yY] ]]; then
      (( ${#FORMULAE[@]} )) && brew install "${FORMULAE[@]}"
      (( ${#CASKS[@]} )) && brew install --cask "${CASKS[@]}"
      hash -r
      printf '\n다시 점검합니다.\n'
      check
    else
      echo "설치하지 않았습니다."
      declined=1
    fi
  fi
  # 저장소 안(.tools/, e2e/node_modules/)에만 받는 파일
  if (( declined == 0 )); then
    echo
    "$ROOT/mock-server/mock.sh" fetch || MISSING=$((MISSING + 1))
    if has npm && ! e2e_ready; then
      (cd "$ROOT/e2e" && npm ci --no-audit --no-fund) && MISSING=$((MISSING - 1))
    fi
    if [[ -f "$ROOT/config.local.json" ]] && ! python3 "$ROOT/scripts/configure.py" --check >/dev/null 2>&1; then
      python3 "$ROOT/scripts/configure.py" && MISSING=$((MISSING - 1))
    fi
  fi
fi

echo
if (( MISSING == 0 )); then
  echo "필수 항목이 모두 준비됐습니다."
else
  echo "필수 항목 ${MISSING}개가 빠졌습니다."
  [[ $INSTALL == 0 ]] && echo "자동 설치: scripts/init.sh --install"
  exit 1
fi
