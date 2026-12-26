#!/usr/bin/env bash
# 이 저장소를 쓰기 위한 환경을 점검하고, 원하면 설치한다.
#
# 사용: scripts/init.sh [--install [-y]]
#   (없음)      점검만 한다. 아무것도 바꾸지 않는다.
#   --install   빠진 것 중 자동 설치가 되는 것을 Homebrew 로 설치한다. 실행 전에 목록을 보이고 묻는다.
#   -y          묻지 않고 설치한다(--install 과 함께).
#
# 자동 설치하지 않는 것(Xcode, Android SDK, Orca, Homebrew)은 방법만 안내한다.
# 셸 설정 파일(~/.zshrc 등)은 고치지 않는다.
# 종료 코드: 0 필수 항목 모두 준비됨, 1 필수 항목이 빠짐, 2 사용법 오류.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL=0 YES=0
for a in "$@"; do
  case "$a" in
    --install) INSTALL=1 ;;
    -y) YES=1 ;;
    -h|--help) sed -n '2,/^set -uo/p' "${BASH_SOURCE[0]}" | grep '^#' | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "알 수 없는 옵션: $a (--help)" >&2; exit 2 ;;
  esac
done

MISSING=0
FORMULAE=()
CASKS=()

ok()   { printf '  [ OK ] %s\n' "$*"; }
miss() { printf '  [필수] %s\n' "$1"; printf '         → %s\n' "$2"; MISSING=$((MISSING + 1)); }
opt()  { printf '  [선택] %s\n' "$1"; printf '         → %s\n' "$2"; }
has()  { command -v "$1" >/dev/null 2>&1; }
major() { sed -nE 's/^[^0-9]*([0-9]+).*/\1/p' | head -1; }

check() {
  MISSING=0; FORMULAE=(); CASKS=()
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

  echo "iOS"
  if v="$(xcodebuild -version 2>/dev/null | head -1)"; then
    ok "$v"
    xcrun simctl list runtimes 2>/dev/null | grep -q '^iOS' && ok "iOS 시뮬레이터 런타임" \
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
  else
    miss "Android SDK" "Android Studio 를 설치하고 처음 실행해 SDK 를 받으세요. 다른 위치면 ANDROID_HOME 을 지정하세요."
  fi

  echo "task 관리"
  if has bd; then ok "beads"; else miss "beads(bd)" "brew install beads"; FORMULAE+=(beads); fi

  echo "워커 실행 (도입 여부 미정)"
  if has orca; then ok "Orca"; else opt "Orca" "Orca 앱을 설치하세요."; fi
}

check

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
  # 저장소 안(.tools/)에만 받는 파일
  if (( declined == 0 )); then
    echo
    "$ROOT/mock-server/mock.sh" fetch || MISSING=$((MISSING + 1))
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
