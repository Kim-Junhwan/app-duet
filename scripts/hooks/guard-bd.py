"""PreToolUse(Bash) 훅: beads 를 직접 고치는 명령을 막고 scripts/task.sh 를 안내한다.

조회 명령만 통과시킨다. 잊어버리고 옛 방식으로 하는 것을 막는 장치이지 보안 경계가 아니다.
"""
import json
import re
import shlex
import sys

READ = {"list", "show", "ready", "blocked", "history", "search", "query", "count", "status", "stats",
        "graph", "children", "comments", "where", "info", "version", "help", "statuses", "types"}
READ_SUB = {("dep", "tree"), ("dep", "list"), ("label", "list")}
HINT = {
    "close": "scripts/task.sh close <요청> T<n>",
    "create": "scenarios/<요청>.md 에 T 를 적고 scripts/task.sh sync <요청>",
    "q": "scenarios/<요청>.md 에 T 를 적고 scripts/task.sh sync <요청>",
    "dep": "scenarios/<요청>.md 의 '의존' 을 고치고 scripts/task.sh sync <요청>",
    "label": "scripts/task.sh result <요청> T<n> <ios|android> <pass|fail|blocked>",
    "update": "시작은 scripts/task.sh start, 판정은 result, 결정 대기는 hold",
    "reopen": "scripts/task.sh reopen <요청> T<n> <이유>",
    "init": "scripts/task.sh sync <요청> (필요하면 스스로 초기화한다)",
}
WRAPPERS = {"command", "env", "exec", "nohup", "sudo", "time", "xargs"}


def commands(text):
    """셸 문자열을 단순 명령(토큰 목록)으로 나눈다."""
    lex = shlex.shlex(text.replace("\\\n", " "), posix=True, punctuation_chars=";|&()\n")
    lex.whitespace, lex.commenters, lex.whitespace_split = " \t\r", "", True
    out = [[]]
    try:
        for tok in lex:
            if tok and set(tok) <= set(";|&()\n"):
                out.append([])
            else:
                out[-1].append(tok)
    except ValueError:  # 따옴표가 맞지 않으면 줄 단위로 거칠게 본다
        return [part.split() for part in re.split(r"[;|&()\n]+", text)]
    return out


def blocked(tokens):
    while tokens and (tokens[0] in WRAPPERS or re.match(r"[A-Za-z_]\w*=", tokens[0])):
        tokens = tokens[1:]
    if not tokens or tokens[0].rsplit("/", 1)[-1] != "bd":
        return None
    if "--help" in tokens or "-h" in tokens:
        return None
    words = [t for t in tokens[1:] if not t.startswith("-")]
    if not words or words[0] in READ or tuple(words[:2]) in READ_SUB:
        return None
    return words[0]


def main():
    try:
        command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    except ValueError:
        return
    for tokens in commands(command):
        name = blocked(tokens)
        if name:
            reason = ("bd %s 는 직접 쓰지 않는다. 대신: %s. 막힌 이유를 확인하고 우회하지 않는다."
                      % (name, HINT.get(name, "scripts/task.sh help 에서 맞는 명령을 찾는다")))
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason}}, ensure_ascii=False))
            return


main()
