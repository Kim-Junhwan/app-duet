#!/usr/bin/env bash
# task 상태를 바꾸는 유일한 통로. 사용법: scripts/task.sh help
exec python3 -I "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/task.py" "$@"
