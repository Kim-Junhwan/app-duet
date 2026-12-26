#!/usr/bin/env bash
# SessionStart 훅: 새 세션, 이어받기, /clear, 압축 직후에 task 상태를 컨텍스트에 넣는다.
# 실패해도 세션을 막지 않는다.
echo "[task 현재 상태] beads 에서 읽은 값이다. 대화 기억보다 이것을 믿는다."
"$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/task.sh" status 2>&1
echo "상태 변경은 scripts/task.sh 로만 한다(start → result → close). 절차: tracking-task-beads 스킬."
exit 0
